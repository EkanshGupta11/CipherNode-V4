import os
import errno
import subprocess
import sys
import tempfile
import threading
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cipherdb import (CipherDB, Conflict, ConstraintViolation, CorruptStore, Field,
                      InvalidRecord, Schema, CatalogError, DatabaseBusy,
                      UnsupportedFormat, StorageFailure, CommitIndeterminate,
                      RecoveryRequired, FaultInjector)
from cipherdb import (DB_MAGIC, FRAME_MAGIC, FRAME_VERSION, HEADER, CRC,
                      _canonical, _rename_directory_noreplace)


def make_db(path):
    db = CipherDB(path)
    db.register_schema(Schema("users", {"id": Field("str"), "email": Field("str"),
        "age": Field("int"), "active": Field("bool")}, "id", ("email",)))
    return db


def session(db, org="org-a", ws="space-a", principal="alice"):
    return CipherDB.authenticated_session(db, principal, org, ws,
        lambda p, o, w: p in ("alice", "bob") and o in ("org-a", "org-b") and w.startswith("space-"))


def insert(sess, ident="u1", email="a@example.test"):
    tx = sess.begin()
    tx.insert("users", {"id": ident, "email": email, "age": 31, "active": True})
    return tx.commit()


def revision(db, sess, ident):
    return db.rows[sess._prefix("users") + __import__("json").dumps(ident)][1]


def child(code, *args, crash_at=None):
    env = dict(os.environ)
    env.pop("CIPHERDB_CRASH_AT", None)
    if crash_at:
        env["CIPHERDB_CRASH_AT"] = crash_at
    return subprocess.run([sys.executable, "-c", code,
        str(Path(__file__).resolve().parents[1]), *map(str, args)],
        env=env, capture_output=True, text=True, timeout=20)


class CipherDBTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "db"
        self.db = make_db(self.path)
        self.s = session(self.db)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_typed_roundtrip_crud_and_index_rebuild(self):
        insert(self.s)
        tx = self.s.begin()
        row = tx.get("users", "u1")
        self.assertEqual(row["age"], 31)
        tx.abort()
        tx = self.s.begin()
        key = self.s._prefix("users") + '"u1"'
        tx.update("users", "u1", self.db.rows[key][1], {"age": 32})
        tx.commit()
        self.assertEqual(self.s.begin().get("users", "u1")["age"], 32)
        self.assertTrue(self.db.check_integrity()["ok"])
        self.db.close()
        reopened = make_db(self.path)
        self.assertEqual(session(reopened).begin().get("users", "u1")["email"], "a@example.test")
        self.assertEqual(session(reopened).begin().query("users", "email", "a@example.test"),
                         [{"id": "u1", "email": "a@example.test", "age": 32, "active": True}])
        reopened.secondary.clear()
        with self.assertRaises(CorruptStore): reopened.check_integrity()
        reopened.rebuild_indexes("users")
        self.assertTrue(reopened.check_integrity()["ok"])
        tx = session(reopened).begin()
        tx.delete("users", "u1", reopened.rows[key][1])
        tx.commit()
        self.assertIsNone(session(reopened).begin().get("users", "u1"))
        reopened.close()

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
        key = self.s._prefix("users") + '"u1"'
        revision = self.db.rows[key][1]
        left.update("users", "u1", revision, {"age": 40})
        right.update("users", "u1", revision, {"age": 41})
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
        self.db.close()
        reopened = CipherDB(self.path)
        retry = session(reopened).begin("request-1")
        retry.insert("users", {"id": "x", "email": "x@e.test", "age": 1, "active": True})
        self.assertEqual(retry.commit(), receipt)
        self.assertEqual(len(reopened.rows), 1)
        reopened.close()

    def test_two_tenant_same_key_isolation_and_spoof_denial(self):
        insert(self.s)
        other = session(self.db, "org-b", "space-b", "alice")
        self.assertIsNone(other.begin().get("users", "u1"))
        insert(other)
        self.assertEqual(other.begin().get("users", "u1")["id"], "u1")
        with self.assertRaises(PermissionError):
            CipherDB.authenticated_session(self.db, "alice", "org-b", "space-b", lambda *_: False)

    def test_multiple_tenant_sessions_share_one_owner_under_concurrent_requests(self):
        sessions = [self.s, session(self.db, "org-b", "space-b", "bob")]
        barrier = threading.Barrier(4)
        failures = []

        def writer(client_id):
            tenant_session = sessions[client_id // 2]
            barrier.wait(timeout=5)
            try:
                for row_id in range(20):
                    ident = f"shared-{client_id % 2}-{row_id}"
                    tx = tenant_session.begin(f"request-{client_id}-{row_id}")
                    tx.insert("users", {"id": ident,
                        "email": f"{tenant_session.organization}-{client_id}-{row_id}@e.test",
                        "age": row_id, "active": True})
                    tx.commit()
            except Exception as exc:
                failures.append(exc)

        threads = [threading.Thread(target=writer, args=(client_id,)) for client_id in range(4)]
        owner = self.db
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        self.assertFalse([thread for thread in threads if thread.is_alive()], "concurrent writers did not finish")
        self.assertEqual(failures, [])
        self.assertIs(self.db, owner)
        for tenant_session in sessions:
            rows = tenant_session.begin().query("users", "active", True, limit=1000)
            self.assertEqual(len(rows), 40)
            self.assertEqual(len({row["id"] for row in rows}), 40)
            self.assertIsNone(tenant_session.begin().get("users", "u1" if tenant_session.organization == "org-b" else "missing"))
        self.assertEqual(self.db.owner_state["mode"], "single-writable-owner")
        self.assertTrue(self.db.check_integrity()["ok"])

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
        self.db.close()
        env = dict(os.environ, CIPHERDB_CRASH_AT="ops_flush")
        result = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[1]), str(self.path)], env=env)
        self.assertEqual(result.returncode, 71)
        reopened = make_db(self.path)
        self.assertIsNone(session(reopened).begin().get("users", "x"))
        reopened.close()

    def test_crash_at_commit_flush_recovers_durable_record(self):
        code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); d.register_schema(Schema('users',{'id':Field('str'),'email':Field('str'),'age':Field('int'),'active':Field('bool')},'id',('email',))); s=CipherDB.authenticated_session(d,'a','org-a','space-a',lambda *_:True); t=s.begin(); t.insert('users',{'id':'x','email':'x@e.test','age':1,'active':True}); t.commit()"""
        self.db.close()
        env = dict(os.environ, CIPHERDB_CRASH_AT="commit_flush")
        result = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[1]), str(self.path)], env=env)
        self.assertEqual(result.returncode, 71)
        reopened = make_db(self.path)
        self.assertEqual(session(reopened).begin().get("users", "x")["id"], "x")
        reopened.close()

    def test_crash_matrix_append_and_commit_boundaries(self):
        code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); d.register_schema(Schema('users',{'id':Field('str'),'email':Field('str'),'age':Field('int'),'active':Field('bool')},'id',('email',))); s=CipherDB.authenticated_session(d,'a','org-a','space-a',lambda *_:True); t=s.begin(); t.insert('users',{'id':'x','email':'x@e.test','age':1,'active':True}); t.commit()"""
        for point in ("journal_created", "journal_frame_created", "ops_append", "ops_flush", "commit_append", "commit_flush"):
            with self.subTest(point=point):
                target = Path(self.temp.name) / point
                env = dict(os.environ, CIPHERDB_CRASH_AT=point)
                result = subprocess.run([sys.executable, "-c", code,
                    str(Path(__file__).resolve().parents[1]), str(target)], env=env)
                self.assertEqual(result.returncode, 71)
                reopened = make_db(target)
                recovered = session(reopened).begin().get("users", "x")
                if point in ("journal_created", "journal_frame_created", "ops_append", "ops_flush"):
                    self.assertIsNone(recovered)
                else:  # unacknowledged after marker append is explicitly indeterminate
                    self.assertIn(recovered, (None, {"id": "x", "email": "x@e.test", "age": 1, "active": True}))
                reopened.close()

    def test_truncated_and_corrupt_journal_detected(self):
        insert(self.s)
        self.db.close()
        with (self.path / "cipherdb.wal").open("ab") as f: f.write(b"CDB")
        recovered = CipherDB(self.path)
        self.assertTrue(recovered.recovery_actions)
        self.assertEqual(session(recovered).begin().get("users", "u1")["id"], "u1")
        recovered.close()
        clean = Path(self.temp.name) / "bad"
        db = make_db(clean); insert(session(db))
        db.close()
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
        restored.close()
        damaged = Path(self.temp.name) / "bad.bin"
        damaged.write_bytes(snap.read_bytes() + b"x")
        with self.assertRaises(CorruptStore): CipherDB.restore(damaged, Path(self.temp.name) / "bad-restore")

    def test_catalog_survives_restart_and_incompatible_registration_is_rejected(self):
        insert(self.s)
        expected = self.db.schemas["users"]
        self.db.close()
        reopened = CipherDB(self.path)
        self.assertEqual(reopened.schema("users"), expected)
        self.assertEqual(reopened.catalog_version, 1)
        self.assertEqual(session(reopened).begin().get("users", "u1")["id"], "u1")
        changed = Schema("users", {**expected.fields, "tier": Field("str", nullable=True)},
                         "id", expected.unique, version=2)
        with self.assertRaises(CatalogError):
            reopened.register_schema(changed)
        reopened.close()

    def test_multiple_schemas_have_independent_unique_indexes(self):
        insert(self.s)
        teams = Schema("teams", {"key": Field("str"), "slug": Field("str")},
                       "key", ("slug",))
        self.db.register_schema(teams)
        tx = self.s.begin()
        tx.insert("teams", {"key": "t1", "slug": "research"})
        tx.commit()
        self.assertTrue(self.db.check_integrity()["ok"])
        self.db.close()
        reopened = CipherDB(self.path)
        self.assertEqual(reopened.schema("teams"), teams)
        self.assertTrue(reopened.check_integrity()["ok"])
        reopened.close()

    def test_additive_migration_is_durable_and_preserves_records(self):
        insert(self.s)
        old_count = len(self.db.rows)
        migrated = Schema("users", {**self.db.schemas["users"].fields,
            "tier": Field("str")}, "id", ("email",), version=2)
        receipt = self.db.migrate_schema(migrated, "add-tier-v2", {"tier": "standard"})
        self.assertEqual(receipt["records_migrated"], old_count)
        self.assertEqual(session(self.db).begin().get("users", "u1")["tier"], "standard")
        self.db.close()
        reopened = CipherDB(self.path)
        self.assertEqual(reopened.schema("users"), migrated)
        self.assertEqual(reopened.catalog_version, 2)
        self.assertEqual(reopened.migration_history[0]["id"], "add-tier-v2")
        self.assertEqual(session(reopened).begin().get("users", "u1")["email"], "a@example.test")
        self.assertTrue(reopened.check_integrity()["ok"])
        reopened.close()

    def test_migration_rejects_destructive_or_invalid_change(self):
        insert(self.s)
        old = self.db.schema("users")
        removed = Schema("users", {k: v for k, v in old.fields.items() if k != "age"},
                         "id", old.unique, version=2)
        with self.assertRaises(CatalogError):
            self.db.migrate_schema(removed, "drop-age", {})
        nonnull = Schema("users", {**old.fields, "tier": Field("str")},
                         "id", old.unique, version=2)
        with self.assertRaises(CatalogError):
            self.db.migrate_schema(nonnull, "missing-default", {})

    def test_migration_can_add_validated_unique_secondary(self):
        insert(self.s)
        old = self.db.schema("users")
        newer = Schema("users", {**old.fields, "handle": Field("str")},
                       "id", (*old.unique, "handle"), version=2)
        self.db.migrate_schema(newer, "add-handle-index", {"handle": "alice"})
        self.assertEqual(self.s.begin().query("users", "handle", "alice")[0]["id"], "u1")
        self.assertTrue(self.db.check_integrity()["ok"])

    def test_p1_1_format_is_explicitly_rejected(self):
        path = Path(self.temp.name) / "legacy"
        path.mkdir()
        (path / "cipherdb.wal").write_bytes(b"CIPHERDB\x00\x01")
        with self.assertRaisesRegex(UnsupportedFormat, "not auto-upgraded"):
            CipherDB(path)

    def test_malformed_committed_catalog_fails_closed(self):
        path = Path(self.temp.name) / "malformed-catalog"
        path.mkdir()
        catalog = {"catalog_version": 1, "schemas": {"users": {
            "name": "users", "fields": {"id": {"kind": "mystery", "nullable": False}},
            "primary": "id", "unique": [], "version": 1}}, "migration_history": []}
        frames = bytearray(DB_MAGIC)
        for kind, seq, payload in ((1, 1, {"txid": 1, "operations": {}, "catalog": catalog,
                                              "idempotency": None, "digest": None}),
                                   (2, 2, {"txid": 1, "ops_sequence": 1})):
            encoded = _canonical(payload)
            header = HEADER.pack(FRAME_MAGIC, FRAME_VERSION, kind, seq, len(encoded))
            frames.extend(header + encoded + CRC.pack(zlib.crc32(header + encoded)))
        (path / "cipherdb.wal").write_bytes(frames)
        with self.assertRaises(CorruptStore):
            CipherDB(path)

    def test_single_owner_blocks_second_process_and_releases_after_close_or_kill(self):
        code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); print('OWNED',flush=True); sys.stdin.readline()"""
        self.assertEqual(self.db.owner_state["mode"], "single-writable-owner")
        with self.assertRaises(DatabaseBusy):
            CipherDB(self.path)
        self.db.close()
        process = subprocess.Popen([sys.executable, "-c", code,
            str(Path(__file__).resolve().parents[1]), str(self.path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(process.stdout.readline().strip(), "OWNED")
        contender = child("import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *;\ntry: CipherDB(Path(sys.argv[2]))\nexcept DatabaseBusy: print('BUSY')\nelse: print('UNEXPECTED')", self.path)
        self.assertIn("BUSY", contender.stdout)
        process.stdin.write("close\n"); process.stdin.flush()
        self.assertEqual(process.wait(timeout=10), 0)
        process.stdin.close(); process.stdout.close(); process.stderr.close()
        clean = CipherDB(self.path); clean.close()
        process = subprocess.Popen([sys.executable, "-c", code.replace("print('OWNED',flush=True); sys.stdin.readline()", "print('OWNED',flush=True); os._exit(0)"),
            str(Path(__file__).resolve().parents[1]), str(self.path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(process.stdout.readline().strip(), "OWNED")
        self.assertEqual(process.wait(timeout=10), 0)
        process.stdout.close(); process.stderr.close()
        after_kill = CipherDB(self.path)
        self.assertEqual(after_kill.schema("users").name, "users")
        after_kill.close()

    def test_equality_query_phantoms_insert_delete_and_update(self):
        insert(self.s, "one", "one@example.test")
        key = self.s._prefix("users") + '"one"'
        cases = ("insert", "delete", "update_in", "update_out")
        for case in cases:
            with self.subTest(case=case):
                reader = self.s.begin()
                matching = reader.query("users", "active", True)
                self.assertTrue(matching or case == "insert")
                if case == "insert":
                    writer = self.s.begin()
                    writer.insert("users", {"id": "phantom", "email": "p@example.test", "age": 2, "active": True})
                elif case == "delete":
                    writer = self.s.begin(); writer.delete("users", "one", self.db.rows[key][1])
                elif case == "update_in":
                    writer = self.s.begin(); writer.update("users", "one", self.db.rows[key][1], {"active": False}); writer.commit()
                    reader.abort()
                    reader = self.s.begin(); reader.query("users", "active", True)
                    writer = self.s.begin(); writer.update("users", "one", self.db.rows[key][1], {"active": True})
                else:
                    current = self.db.rows.get(key)
                    if current is None:
                        seed = self.s.begin(); seed.insert("users", {"id": "one", "email": "one@example.test", "age": 31, "active": True}); seed.commit()
                    writer = self.s.begin(); writer.update("users", "one", self.db.rows[key][1], {"active": False})
                writer.commit()
                with self.assertRaises(Conflict):
                    reader.commit()
                if case == "delete":
                    tx = self.s.begin(); tx.insert("users", {"id": "one", "email": "one@example.test", "age": 31, "active": True}); tx.commit()
                elif case == "insert":
                    tx = self.s.begin(); tx.delete("users", "phantom", self.db.rows[self.s._prefix("users") + '"phantom"'][1]); tx.commit()

    def test_read_your_writes_and_independent_point_transactions(self):
        tx = self.s.begin()
        tx.insert("users", {"id": "new", "email": "new@example.test", "age": 1, "active": True})
        self.assertEqual(tx.get("users", "new")["id"], "new")
        self.assertEqual(len(tx.query("users", "active", True)), 1)
        tx.update("users", "new", 0, {"age": 2})
        tx.commit()
        self.assertEqual(self.s.begin().get("users", "new")["age"], 2)
        insert(self.s, "other", "other@example.test")
        first, second = self.s.begin(), self.s.begin()
        first.get("users", "new")
        second.insert("users", {"id": "independent", "email": "i@example.test", "age": 1, "active": False})
        second.commit()
        first.commit()

    def test_acknowledged_commit_survives_parent_terminated_child_repeatedly(self):
        self.db.close()
        code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); s=CipherDB.authenticated_session(d,'a','org-a','space-a',lambda *_:True); t=s.begin(); t.insert('users',{'id':sys.argv[3],'email':sys.argv[3]+'@e.test','age':1,'active':True}); receipt=t.commit(); print('ACK:'+str(receipt['sequence']),flush=True); sys.stdin.readline()"""
        for n in range(3):
            with self.subTest(iteration=n):
                process = subprocess.Popen([sys.executable, "-c", code,
                    str(Path(__file__).resolve().parents[1]), str(self.path), f"ack-{n}"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                self.assertRegex(process.stdout.readline(), r"^ACK:\d+\s*$")
                process.terminate()
                process.wait(timeout=10)
                process.stdin.close(); process.stdout.close(); process.stderr.close()
                reopened = CipherDB(self.path)
                self.assertEqual(session(reopened).begin().get("users", f"ack-{n}")["id"], f"ack-{n}")
                reopened.close()

    def test_migration_crashes_before_and_after_commit_recover_deterministically(self):
        old = self.db.schema("users")
        insert(self.s)
        newer = Schema("users", {**old.fields, "tier": Field("str")}, "id", old.unique, version=2)
        code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); s=Schema('users',{'id':Field('str'),'email':Field('str'),'age':Field('int'),'active':Field('bool'),'tier':Field('str')},'id',('email',),2); d.migrate_schema(s,'migration-crash',{'tier':'gold'})"""
        self.db.close()
        before = child(code, self.path, crash_at="migration_before_commit")
        self.assertEqual(before.returncode, 71, before.stderr)
        reopened = CipherDB(self.path)
        self.assertEqual(reopened.schema("users").version, 1)
        self.assertNotIn("tier", session(reopened).begin().get("users", "u1"))
        reopened.close()
        after = child(code, self.path, crash_at="migration_committed")
        self.assertEqual(after.returncode, 71, after.stderr)
        reopened = CipherDB(self.path)
        self.assertEqual(reopened.schema("users").version, 2)
        self.assertEqual(session(reopened).begin().get("users", "u1")["tier"], "gold")
        reopened.close()

    def test_operation_and_commit_write_failures_require_reopen(self):
        for point, mode, error in (("operation_write", "error", errno.ENOSPC),
                                   ("operation_write", "partial", errno.ENOSPC),
                                   ("operation_flush", "error", errno.EIO),
                                   ("operation_write", "error", errno.EACCES),
                                   ("commit_marker_write", "partial", errno.ENOSPC),
                                   ("commit_marker_flush", "error", errno.EIO)):
            with self.subTest(point=point, mode=mode, error=error):
                path = Path(self.temp.name) / f"fault-{point}-{mode}-{error}"
                db = make_db(path); sess = session(db)
                insert(sess, "stable", "stable@example.test")
                db.faults = FaultInjector(point, mode, error)
                tx = sess.begin(); tx.insert("users", {"id": "f", "email": "f@example.test", "age": 1, "active": True})
                with self.assertRaises((StorageFailure, CommitIndeterminate)):
                    tx.commit()
                with self.assertRaises(RecoveryRequired):
                    sess.begin()
                db.close()
                reopened = CipherDB(path)
                # Any old acknowledged records survive; the new operation is either
                # absent or present only when a complete marker was left indeterminate.
                self.assertTrue(reopened.check_integrity()["ok"])
                self.assertEqual(session(reopened).begin().get("users", "stable")["id"], "stable")
                self.assertIn(session(reopened).begin().get("users", "f"), (None,
                    {"id": "f", "email": "f@example.test", "age": 1, "active": True}))
                reopened.close()

    def test_snapshot_failures_do_not_publish_partial_artifacts(self):
        insert(self.s)
        for point in ("snapshot_write", "snapshot_fsync", "snapshot_publish"):
            destination = Path(self.temp.name) / f"fault-{point}.snap"
            self.db.faults = FaultInjector(point, "partial" if point == "snapshot_write" else "error")
            with self.assertRaises(StorageFailure):
                self.db.snapshot(destination)
            self.assertFalse(destination.exists())
        self.db.faults = None

    def test_restore_publication_failure_leaves_destination_absent(self):
        insert(self.s)
        snapshot = Path(self.temp.name) / "restore-fault.snap"
        self.db.snapshot(snapshot)
        with self.assertRaises(FileExistsError):
            self.db.snapshot(snapshot)
        destination = Path(self.temp.name) / "restore-fault-target"
        with self.assertRaises(StorageFailure):
            CipherDB.restore(snapshot, destination, faults=FaultInjector("restore_publish"))
        self.assertFalse(destination.exists())
        restored = CipherDB.restore(snapshot, destination)
        self.assertTrue(restored.check_integrity()["ok"])
        restored.close()

    def test_restore_publication_never_replaces_racing_destination(self):
        source = Path(self.temp.name) / "staged-restore"
        destination = Path(self.temp.name) / "racing-destination"
        source.mkdir()
        (source / "candidate").write_text("new", encoding="utf-8")
        destination.mkdir()
        (destination / "owner-marker").write_text("preserve", encoding="utf-8")
        with self.assertRaises(OSError):
            _rename_directory_noreplace(source, destination)
        self.assertEqual((destination / "owner-marker").read_text(encoding="utf-8"), "preserve")
        self.assertTrue((source / "candidate").exists())

    def test_snapshot_and_restore_process_crash_boundaries(self):
        insert(self.s)
        self.db.close()
        snapshot_code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); d.snapshot(Path(sys.argv[3]))"""
        for point in ("snapshot_created", "snapshot_fsynced", "snapshot_published"):
            snap = Path(self.temp.name) / f"{point}.snap"
            result = child(snapshot_code, self.path, snap, crash_at=point)
            self.assertEqual(result.returncode, 71, result.stderr)
            if point == "snapshot_published":
                restored = CipherDB.restore(snap, Path(self.temp.name) / f"restored-{point}")
                self.assertEqual(session(restored).begin().get("users", "u1")["id"], "u1")
                restored.close()
            else:
                self.assertFalse(snap.exists())
        good_snap = Path(self.temp.name) / "snapshot_published.snap"
        restore_code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; CipherDB.restore(Path(sys.argv[2]),Path(sys.argv[3]))"""
        for point, exists in (("restore_written", False), ("restore_published", True)):
            dest = Path(self.temp.name) / f"restore-{point}"
            result = child(restore_code, good_snap, dest, crash_at=point)
            self.assertEqual(result.returncode, 71, result.stderr)
            self.assertEqual(dest.exists(), exists)
            if exists:
                restored = CipherDB(dest)
                self.assertEqual(restored.schema("users").name, "users")
                restored.close()

    def test_catalog_crash_and_index_rebuild_replay(self):
        path = Path(self.temp.name) / "catalog-crash"
        schema_code = """import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; d=CipherDB(Path(sys.argv[2])); d.register_schema(Schema('users',{'id':Field('str')},'id'))"""
        before = child(schema_code, path, crash_at="catalog_create_before_write")
        self.assertEqual(before.returncode, 71, before.stderr)
        empty = CipherDB(path)
        self.assertEqual(empty.catalog_version, 0)
        empty.close()
        after = child(schema_code, path, crash_at="catalog_committed")
        self.assertEqual(after.returncode, 71, after.stderr)
        reopened = CipherDB(path)
        self.assertIn("users", reopened.schemas)
        reopened.close()
        self.db.close()
        rebuilt = child("import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from cipherdb import *; CipherDB(Path(sys.argv[2]))",
                        self.path, crash_at="index_rebuild_complete")
        self.assertEqual(rebuilt.returncode, 71, rebuilt.stderr)
        reopened = CipherDB(self.path)
        self.assertTrue(reopened.check_integrity()["ok"])
        reopened.close()

    def test_binary_frame_bytes_survive_lf_and_sequence_growth(self):
        for index in range(12):
            tx = self.s.begin()
            tx.insert("users", {"id": f"line-{index}", "email": f"line\n{index}@example.test",
                "age": index, "active": index % 2 == 0})
            tx.commit()
        count = len(self.db.rows)
        self.db.close()
        reopened = CipherDB(self.path)
        self.assertEqual(len(reopened.rows), count)
        self.assertEqual(session(reopened).begin().query("users", "email", "line\n7@example.test")[0]["id"], "line-7")
        reopened.close()

    def test_schema_change_conflicts_with_preexisting_transaction(self):
        tx = self.s.begin()
        old = self.db.schema("users")
        newer = Schema("users", {**old.fields, "tier": Field("str", nullable=True)},
                       "id", old.unique, version=2)
        self.db.migrate_schema(newer, "catalog-conflict", {})
        with self.assertRaises(Conflict):
            tx.commit()


if __name__ == "__main__":
    unittest.main()
