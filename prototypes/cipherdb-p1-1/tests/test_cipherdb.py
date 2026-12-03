import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cipherdb import (CipherDB, Conflict, ConstraintViolation, CorruptStore, Field,
                      InvalidRecord, Schema)


def make_db(path):
    db = CipherDB(path)
    db.register_schema(Schema("users", {"id": Field("str"), "email": Field("str"),
        "age": Field("int"), "active": Field("bool")}, "id", ("email",)))
    return db


def session(db, org="org-a", ws="space-a", principal="alice"):
    return CipherDB.authenticated_session(db, principal, org, ws,
        lambda p, o, w: p == "alice" and o in ("org-a", "org-b") and w.startswith("space-"))


def insert(sess, ident="u1", email="a@example.test"):
    tx = sess.begin()
    tx.insert("users", {"id": ident, "email": email, "age": 31, "active": True})
    return tx.commit()


class CipherDBTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "db"
        self.db = make_db(self.path)
        self.s = session(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_typed_roundtrip_crud_and_index_rebuild(self):
        insert(self.s)
        tx = self.s.begin()
        row = tx.get("users", "u1")
        self.assertEqual(row["age"], 31)
        tx.abort()
        tx = self.s.begin()
        tx.update("users", "u1", 2, {"age": 32})
        tx.commit()
        self.assertEqual(self.s.begin().get("users", "u1")["age"], 32)
        self.assertTrue(self.db.check_integrity()["ok"])
        reopened = make_db(self.path)
        self.assertEqual(session(reopened).begin().get("users", "u1")["email"], "a@example.test")
        self.assertEqual(session(reopened).begin().query("users", "email", "a@example.test"),
                         [{"id": "u1", "email": "a@example.test", "age": 32, "active": True}])
        reopened.secondary.clear()
        with self.assertRaises(CorruptStore): reopened.check_integrity()
        reopened.rebuild_indexes("users")
        self.assertTrue(reopened.check_integrity()["ok"])
        tx = session(reopened).begin()
        tx.delete("users", "u1", 4)
        tx.commit()
        self.assertIsNone(session(reopened).begin().get("users", "u1"))

    def test_invalid_types_primary_and_unique_constraints(self):
        tx = self.s.begin()
        with self.assertRaises(InvalidRecord):
            tx.insert("users", {"id": "x", "email": "x", "age": True, "active": True})
        tx.abort()
        insert(self.s)
        with self.assertRaises(ConstraintViolation):
            insert(self.s)
        with self.assertRaises(ConstraintViolation):
            insert(self.s, "u2", "a@example.test")

    def test_abort_is_atomic_and_stale_write_conflicts(self):
        tx = self.s.begin()
        tx.insert("users", {"id": "x", "email": "x@e.test", "age": 1, "active": True})
        tx.abort()
        self.assertIsNone(self.s.begin().get("users", "x"))
        insert(self.s)
        left, right = self.s.begin(), self.s.begin()
        left.get("users", "u1"); right.get("users", "u1")
        left.update("users", "u1", 2, {"age": 40})
        right.update("users", "u1", 2, {"age": 41})
        left.commit()
        with self.assertRaises(Conflict):
            right.commit()

    def test_idempotency(self):
        tx = self.s.begin("request-1")
        tx.insert("users", {"id": "x", "email": "x@e.test", "age": 1, "active": True})
        receipt = tx.commit()
        retry = self.s.begin("request-1")
        retry.insert("users", {"id": "x", "email": "x@e.test", "age": 1, "active": True})
        self.assertEqual(retry.commit(), receipt)

    def test_two_tenant_same_key_isolation_and_spoof_denial(self):
        insert(self.s)
        other = session(self.db, "org-b", "space-b", "alice")
        self.assertIsNone(other.begin().get("users", "u1"))
        insert(other)
        self.assertEqual(other.begin().get("users", "u1")["id"], "u1")
        with self.assertRaises(PermissionError):
            CipherDB.authenticated_session(self.db, "alice", "org-b", "space-b", lambda *_: False)

    def test_concurrent_unique_key_race(self):
        barrier = threading.Barrier(2)
        outcomes = []
        def writer(ident):
            tx = self.s.begin()
            tx.insert("users", {"id": ident, "email": "same@e.test", "age": 1, "active": True})
            barrier.wait()
            try:
                tx.commit(); outcomes.append("committed")
            except ConstraintViolation:
                outcomes.append("unique-rejected")
        threads = [threading.Thread(target=writer, args=(str(i),)) for i in range(2)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertCountEqual(outcomes, ["committed", "unique-rejected"])

    def test_uncommitted_ops_are_invisible_after_process_crash(self):
        code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); d.register_schema(Schema('users',{'id':Field('str'),'email':Field('str'),'age':Field('int'),'active':Field('bool')},'id',('email',))); s=CipherDB.authenticated_session(d,'a','org-a','space-a',lambda *_:True); t=s.begin(); t.insert('users',{'id':'x','email':'x@e.test','age':1,'active':True}); t.commit()"""
        env = dict(os.environ, CIPHERDB_CRASH_AT="ops_flush")
        result = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[1]), str(self.path)], env=env)
        self.assertEqual(result.returncode, 71)
        reopened = make_db(self.path)
        self.assertIsNone(session(reopened).begin().get("users", "x"))

    def test_crash_at_commit_flush_recovers_durable_record(self):
        code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); d.register_schema(Schema('users',{'id':Field('str'),'email':Field('str'),'age':Field('int'),'active':Field('bool')},'id',('email',))); s=CipherDB.authenticated_session(d,'a','org-a','space-a',lambda *_:True); t=s.begin(); t.insert('users',{'id':'x','email':'x@e.test','age':1,'active':True}); t.commit()"""
        env = dict(os.environ, CIPHERDB_CRASH_AT="commit_flush")
        result = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[1]), str(self.path)], env=env)
        self.assertEqual(result.returncode, 71)
        reopened = make_db(self.path)
        self.assertEqual(session(reopened).begin().get("users", "x")["id"], "x")

    def test_crash_matrix_append_and_commit_boundaries(self):
        code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); d.register_schema(Schema('users',{'id':Field('str'),'email':Field('str'),'age':Field('int'),'active':Field('bool')},'id',('email',))); s=CipherDB.authenticated_session(d,'a','org-a','space-a',lambda *_:True); t=s.begin(); t.insert('users',{'id':'x','email':'x@e.test','age':1,'active':True}); t.commit()"""
        for point in ("ops_append", "ops_flush", "commit_append", "commit_flush"):
            with self.subTest(point=point):
                target = Path(self.temp.name) / point
                env = dict(os.environ, CIPHERDB_CRASH_AT=point)
                result = subprocess.run([sys.executable, "-c", code,
                    str(Path(__file__).resolve().parents[1]), str(target)], env=env)
                self.assertEqual(result.returncode, 71)
                reopened = make_db(target)
                recovered = session(reopened).begin().get("users", "x")
                if point in ("ops_append", "ops_flush"):
                    self.assertIsNone(recovered)
                else:  # unacknowledged after marker append is explicitly indeterminate
                    self.assertIn(recovered, (None, {"id": "x", "email": "x@e.test", "age": 1, "active": True}))

    def test_truncated_and_corrupt_journal_detected(self):
        insert(self.s)
        with (self.path / "cipherdb.wal").open("ab") as f: f.write(b"CDB")
        with self.assertRaises(CorruptStore): CipherDB(self.path)
        clean = Path(self.temp.name) / "bad"
        db = make_db(clean); insert(session(db))
        data = bytearray((clean / "cipherdb.wal").read_bytes()); data[-5] ^= 0x20
        (clean / "cipherdb.wal").write_bytes(data)
        with self.assertRaises(CorruptStore): CipherDB(clean)

    def test_snapshot_restore_and_checksum(self):
        insert(self.s)
        snap = Path(self.temp.name) / "backup.bin"
        self.db.snapshot(snap)
        restored = CipherDB.restore(snap, Path(self.temp.name) / "restored")
        restored.register_schema(self.db.schemas["users"])
        self.assertEqual(session(restored).begin().get("users", "u1")["id"], "u1")
        damaged = Path(self.temp.name) / "bad.bin"
        damaged.write_bytes(snap.read_bytes() + b"x")
        damaged.with_suffix(".bin.manifest.json").write_bytes(snap.with_suffix(".bin.manifest.json").read_bytes())
        with self.assertRaises(CorruptStore): CipherDB.restore(damaged, Path(self.temp.name) / "bad-restore")


if __name__ == "__main__":
    unittest.main()
