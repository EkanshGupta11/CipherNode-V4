"""Experimental, disposable CipherDB P1.1 journal proof. Not production software."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import threading
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAGIC = b"CDB1"
VERSION = 1
HEADER = struct.Struct(">4sBBQI")  # magic, version, kind, sequence, payload length
CRC = struct.Struct(">I")
MAX_FRAME = 4 * 1024 * 1024
OPS, COMMIT = 1, 2


class CipherDBError(Exception):
    """Base class for typed prototype failures."""


class CorruptStore(CipherDBError):
    pass


class Conflict(CipherDBError):
    pass


class ConstraintViolation(CipherDBError):
    pass


class InvalidRecord(CipherDBError):
    pass


@dataclass(frozen=True)
class Field:
    kind: str
    nullable: bool = False


@dataclass(frozen=True)
class Schema:
    name: str
    fields: dict[str, Field]
    primary: str
    unique: tuple[str, ...] = ()
    version: int = 1

    def validate(self, value: dict[str, Any]) -> None:
        if not isinstance(value, dict) or set(value) != set(self.fields):
            raise InvalidRecord("record fields do not match catalog")
        types = {"str": str, "int": int, "bool": bool, "float": (int, float)}
        for name, field in self.fields.items():
            item = value[name]
            if item is None and field.nullable:
                continue
            expected = types.get(field.kind)
            if (expected is None or not isinstance(item, expected)
                    or (field.kind in ("int", "float") and isinstance(item, bool))):
                raise InvalidRecord(f"field {name!r} must be {field.kind}")


class Session:
    def __init__(self, db: "CipherDB", organization: str, workspace: str, principal: str):
        if any(not part or "\x1f" in part for part in (organization, workspace, principal)):
            raise PermissionError("invalid authenticated scope")
        self.db, self.organization, self.workspace, self.principal = db, organization, workspace, principal

    def begin(self, idempotency_key: str | None = None) -> "Transaction":
        return Transaction(self, idempotency_key)

    def _prefix(self, table: str) -> str:
        return f"{self.organization}\x1f{self.workspace}\x1f{table}\x1f"


class Transaction:
    def __init__(self, session: Session, idem: str | None):
        self.s, self.idem = session, idem
        self.base_revision = session.db.revision
        self.reads: dict[str, int | None] = {}
        self.writes: dict[str, dict[str, Any] | None] = {}
        self.closed = False

    def _key(self, table: str, key: Any) -> str:
        if not isinstance(key, (str, int)) or isinstance(key, bool):
            raise InvalidRecord("primary key must be string or integer")
        return self.s._prefix(table) + json.dumps(key, ensure_ascii=False, separators=(",", ":"))

    def get(self, table: str, key: Any) -> dict[str, Any] | None:
        physical = self._key(table, key)
        if physical in self.writes:
            return self.writes[physical]
        with self.s.db.lock:
            item = self.s.db.rows.get(physical)
            self.reads.setdefault(physical, item[1] if item else None)
            return dict(item[0]) if item else None

    def insert(self, table: str, record: dict[str, Any]) -> None:
        schema = self.s.db.schema(table)
        schema.validate(record)
        key = record[schema.primary]
        physical = self._key(table, key)
        if self.idem and self.idem in self.s.db.idempotency:
            self.reads[physical] = None
            self.writes[physical] = dict(record)
            return
        if self.get(table, key) is not None:
            raise ConstraintViolation("primary key already exists")
        self.writes[physical] = dict(record)

    def update(self, table: str, key: Any, expected_revision: int, patch: dict[str, Any]) -> None:
        schema = self.s.db.schema(table)
        old = self.get(table, key)
        physical = self._key(table, key)
        item = self.s.db.rows.get(physical)
        if old is None or item is None or item[1] != expected_revision:
            raise Conflict("missing record or stale revision")
        if set(patch) - set(schema.fields) or schema.primary in patch:
            raise InvalidRecord("patch contains an unknown or primary-key field")
        old.update(patch)
        schema.validate(old)
        self.writes[physical] = old

    def delete(self, table: str, key: Any, expected_revision: int) -> None:
        physical = self._key(table, key)
        item = self.s.db.rows.get(physical)
        if item is None or item[1] != expected_revision:
            raise Conflict("missing record or stale revision")
        self.reads.setdefault(physical, item[1])
        self.writes[physical] = None

    def query(self, table: str, field: str, value: Any, limit: int = 100) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000:
            raise InvalidRecord("query limit must be 1..1000")
        schema = self.s.db.schema(table)
        if field not in schema.fields:
            raise InvalidRecord("query field is not declared")
        prefix = self.s._prefix(table)
        with self.s.db.lock:
            if field in schema.unique:
                index_key = (prefix, field, _canonical(value))
                keys = self.s.db.secondary.get(index_key, set())
                rows = {key: self.s.db.rows[key][0] for key in keys if key in self.s.db.rows}
            else:
                rows = {key: record for key, (record, _) in self.s.db.rows.items() if key.startswith(prefix)}
        for key, record in self.writes.items():
            if key.startswith(prefix):
                if record is None:
                    rows.pop(key, None)
                else:
                    rows[key] = record
        return [dict(row) for row in rows.values() if row[field] == value][:limit]

    def commit(self) -> dict[str, Any]:
        if self.closed:
            raise CipherDBError("transaction is closed")
        db = self.s.db
        digest = hashlib.sha256(_canonical(self.writes)).hexdigest()
        with db.lock:
            if self.idem and self.idem in db.idempotency:
                prior_digest, receipt = db.idempotency[self.idem]
                if prior_digest != digest:
                    raise ConstraintViolation("idempotency key reused with different operation")
                self.closed = True
                return dict(receipt)
            for key, revision in self.reads.items():
                now = db.rows.get(key)
                if (now[1] if now else None) != revision:
                    self.closed = True
                    raise Conflict("transaction snapshot changed")
            self._check_unique()
            txid = db.next_txid
            seq = db.sequence + 1
            ops = {"txid": txid, "operations": self.writes, "idempotency": self.idem, "digest": digest}
            db._append(OPS, seq, ops, "ops_append")
            db._flush("ops_flush")
            commit = {"txid": txid, "ops_sequence": seq}
            db._append(COMMIT, seq + 1, commit, "commit_append")
            db._flush("commit_flush")
            db._apply(self.writes, seq + 1)
            db.sequence, db.next_txid = seq + 1, txid + 1
            db.revision += 1
            receipt = {"sequence": db.sequence, "durability": "fsync-completed"}
            if self.idem:
                db.idempotency[self.idem] = (digest, receipt)
            self.closed = True
            return receipt

    def _check_unique(self) -> None:
        db = self.s.db
        changed = set(self.writes)
        for table, schema in db.schemas.items():
            prefix = self.s._prefix(table)
            for field in schema.unique:
                seen: dict[str, str] = {}
                records = {key: item[0] for key, item in db.rows.items() if key.startswith(prefix)}
                for key in changed:
                    if key.startswith(prefix):
                        value = self.writes[key]
                        if value is None:
                            records.pop(key, None)
                        else:
                            records[key] = value
                for key, row in records.items():
                    value = row[field]
                    marker = json.dumps(value, sort_keys=True, separators=(",", ":"))
                    if marker in seen:
                        raise ConstraintViolation(f"unique field {field!r} conflict")
                    seen[marker] = key

    def abort(self) -> None:
        self.closed = True
        self.writes.clear()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class CipherDB:
    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "cipherdb.wal"
        self.lock = threading.RLock()
        self.schemas: dict[str, Schema] = {}
        self.rows: dict[str, tuple[dict[str, Any], int]] = {}
        self.secondary: dict[tuple[str, str, bytes], set[str]] = {}
        self.sequence = 0
        self.revision = 0
        self.next_txid = 1
        self.idempotency: dict[str, tuple[str, dict[str, Any]]] = {}
        if not self.path.exists():
            with self.path.open("xb") as f:
                f.write(b"CIPHERDB\x00\x01")
                f.flush()
                os.fsync(f.fileno())
        self._recover()

    def register_schema(self, schema: Schema) -> None:
        self.schemas[schema.name] = schema
        self.rebuild_indexes(schema.name)

    def schema(self, name: str) -> Schema:
        try:
            return self.schemas[name]
        except KeyError as exc:
            raise InvalidRecord(f"unknown schema {name!r}") from exc

    @classmethod
    def authenticated_session(cls, db: "CipherDB", principal: str, org: str, workspace: str,
                              membership_resolver) -> Session:
        """Only the server-side resolver can bind caller identity to tenant scope."""
        if not principal or not membership_resolver(principal, org, workspace):
            raise PermissionError("authenticated membership required")
        return Session(db, org, workspace, principal)

    def _append(self, kind: int, sequence: int, payload: dict[str, Any], point: str) -> None:
        data = _canonical(payload)
        header = HEADER.pack(MAGIC, VERSION, kind, sequence, len(data))
        frame = header + data + CRC.pack(zlib.crc32(header + data))
        with self.path.open("ab", buffering=0) as f:
            f.write(frame)
        self._inject(point)

    def _flush(self, point: str) -> None:
        with self.path.open("ab") as f:
            f.flush()
            os.fsync(f.fileno())
        self._inject(point)

    @staticmethod
    def _inject(point: str) -> None:
        if os.environ.get("CIPHERDB_CRASH_AT") == point:
            os._exit(71)

    def _recover(self) -> None:
        raw = self.path.read_bytes()
        if not raw.startswith(b"CIPHERDB\x00\x01"):
            raise CorruptStore("invalid catalog/header magic or format version")
        offset, pending, last_seq = 10, {}, 0
        while offset < len(raw):
            start = offset
            if len(raw) - offset < HEADER.size:
                raise CorruptStore(f"truncated frame header at byte {start}")
            magic, version, kind, seq, size = HEADER.unpack_from(raw, offset)
            offset += HEADER.size
            if magic != MAGIC or version != VERSION or size > MAX_FRAME:
                raise CorruptStore(f"invalid frame header at byte {start}")
            if len(raw) - offset < size + CRC.size:
                raise CorruptStore(f"truncated frame payload/checksum at byte {start}")
            payload = raw[offset:offset + size]
            offset += size
            expected, = CRC.unpack_from(raw, offset)
            offset += CRC.size
            if zlib.crc32(raw[start:start + HEADER.size] + payload) != expected:
                raise CorruptStore(f"checksum mismatch at byte {start}")
            if seq != last_seq + 1:
                raise CorruptStore(f"sequence discontinuity at {start}: expected {last_seq + 1}, got {seq}")
            try:
                value = json.loads(payload)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise CorruptStore(f"invalid payload at byte {start}") from exc
            last_seq = seq
            if kind == OPS:
                pending[value["txid"]] = (seq, value)
            elif kind == COMMIT:
                txid = value.get("txid")
                if txid not in pending or pending[txid][0] != value.get("ops_sequence"):
                    raise CorruptStore(f"orphan commit marker at byte {start}")
                _, transaction = pending.pop(txid)
                self._apply(transaction["operations"], seq)
                if transaction.get("idempotency"):
                    self.idempotency[transaction["idempotency"]] = (transaction["digest"],
                        {"sequence": seq, "durability": "recovered-commit"})
                self.next_txid = max(self.next_txid, txid + 1)
                self.revision += 1
            else:
                raise CorruptStore(f"unknown frame type {kind} at byte {start}")
            self.sequence = seq
        # Complete but uncommitted operation frames are intentionally invisible.

    def _apply(self, operations: dict[str, dict[str, Any] | None], revision: int) -> None:
        for key, value in operations.items():
            old = self.rows.get(key)
            parts = key.split("\x1f", 3)
            schema = self.schemas.get(parts[2]) if len(parts) == 4 else None
            prefix = "\x1f".join(parts[:3]) + "\x1f" if len(parts) == 4 else ""
            if old and schema:
                for field in schema.unique:
                    index_key = (prefix, field, _canonical(old[0][field]))
                    self.secondary.get(index_key, set()).discard(key)
            if value is None:
                self.rows.pop(key, None)
            else:
                self.rows[key] = (dict(value), revision)
                if schema:
                    for field in schema.unique:
                        self.secondary.setdefault((prefix, field, _canonical(value[field])), set()).add(key)

    def rebuild_indexes(self, table: str | None = None) -> None:
        """Rebuild candidate unique secondary indexes from canonical committed rows."""
        targets = {table: self.schema(table)} if table else self.schemas
        for name, schema in targets.items():
            for index_key in [key for key in self.secondary if key[0].split("\x1f")[2] == name]:
                del self.secondary[index_key]
            for physical, (record, _) in self.rows.items():
                parts = physical.split("\x1f", 3)
                if len(parts) != 4 or parts[2] != name:
                    continue
                prefix = "\x1f".join(parts[:3]) + "\x1f"
                for field in schema.unique:
                    self.secondary.setdefault((prefix, field, _canonical(record[field])), set()).add(physical)

    def check_integrity(self) -> dict[str, Any]:
        # Reopening reparses every frame; validate typed records and unique indexes.
        for key, (record, _) in self.rows.items():
            parts = key.split("\x1f", 3)
            schema = self.schema(parts[2])
            schema.validate(record)
        expected: dict[tuple[str, str, bytes], set[str]] = {}
        for schema in self.schemas.values():
            for field in schema.unique:
                values = set()
                for key, (record, _) in self.rows.items():
                    if key.split("\x1f", 3)[2] != schema.name:
                        continue
                    value = _canonical(record[field])
                    if value in values:
                        raise CorruptStore(f"duplicate unique index value for {schema.name}.{field}")
                    values.add(value)
                    prefix = "\x1f".join(key.split("\x1f", 3)[:3]) + "\x1f"
                    expected.setdefault((prefix, field, value), set()).add(key)
        actual = {key: val for key, val in self.secondary.items() if val}
        if actual != expected:
            raise CorruptStore("secondary index differs from canonical records; rebuild required")
        return {"ok": True, "records": len(self.rows), "sequence": self.sequence}

    def snapshot(self, destination: Path) -> dict[str, Any]:
        with self.lock:
            data = self.path.read_bytes()
            manifest = {"format": VERSION, "sequence": self.sequence, "length": len(data),
                        "sha256": hashlib.sha256(data).hexdigest()}
            temp = destination.with_suffix(destination.suffix + ".tmp")
            temp.write_bytes(data)
            temp.replace(destination)
            destination.with_suffix(destination.suffix + ".manifest.json").write_bytes(_canonical(manifest))
            return manifest

    @classmethod
    def restore(cls, snapshot: Path, destination: Path) -> "CipherDB":
        manifest_path = snapshot.with_suffix(snapshot.suffix + ".manifest.json")
        manifest = json.loads(manifest_path.read_text("utf-8"))
        data = snapshot.read_bytes()
        if len(data) != manifest["length"] or hashlib.sha256(data).hexdigest() != manifest["sha256"]:
            raise CorruptStore("snapshot checksum/length mismatch")
        destination.mkdir(parents=True, exist_ok=False)
        (destination / "cipherdb.wal").write_bytes(data)
        return cls(destination)
