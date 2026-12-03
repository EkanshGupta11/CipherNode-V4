"""Experimental CipherDB P1.1.1 proof. Disposable; not production software."""
from __future__ import annotations

import errno
import ctypes
import hashlib
import json
import os
import platform
import struct
import sys
import tempfile
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

FORMAT_VERSION = 2
CATALOG_VERSION = 1
DB_MAGIC = b"CIPHERDB\x00\x02"
FRAME_MAGIC = b"CDB2"
FRAME_VERSION = 2
SNAP_MAGIC = b"CDBSNAP2"
HEADER = struct.Struct(">4sBBQI")
CRC = struct.Struct(">I")
SNAP_HEADER = struct.Struct(">8sQ")
MAX_FRAME = 4 * 1024 * 1024
OPS, COMMIT = 1, 2


class CipherDBError(Exception):
    """Base class for experimental engine failures."""


class CorruptStore(CipherDBError):
    pass


class Conflict(CipherDBError):
    pass


class ConstraintViolation(CipherDBError):
    pass


class InvalidRecord(CipherDBError):
    pass


class CatalogError(CipherDBError):
    pass


class UnsupportedFormat(CipherDBError):
    pass


class DatabaseBusy(CipherDBError):
    pass


class RecoveryRequired(CipherDBError):
    pass


class StorageFailure(CipherDBError):
    pass


class CommitIndeterminate(StorageFailure):
    """A marker may have persisted; reopen and inspect before retrying."""


class PublicationIndeterminate(StorageFailure):
    """An artifact may already be atomically visible; inspect before retrying."""


class FaultInjector:
    """One-shot deterministic filesystem fault. Never evidence of real disk failure."""

    def __init__(self, point: str, mode: str = "error", error_number: int | None = None):
        if mode not in {"error", "partial"}:
            raise ValueError("fault mode must be 'error' or 'partial'")
        self.point, self.mode, self.used, self.error_number = point, mode, False, error_number

    def hit(self, point: str, fd: int | None = None) -> None:
        if self.used or point != self.point:
            return
        self.used = True
        if self.mode == "partial" and fd is not None:
            os.write(fd, b"partial")
        number = self.error_number
        if number is None:
            number = errno.ENOSPC if point in {"operation_write", "commit_marker_write", "snapshot_write", "restore_write"} else errno.EIO
        raise OSError(number, f"injected {self.mode} failure at {point}")


@dataclass(frozen=True)
class Field:
    kind: str
    nullable: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or self.kind not in {"str", "int", "bool", "float"}:
            raise CatalogError(f"unsupported field type {self.kind!r}")


@dataclass(frozen=True)
class Schema:
    name: str
    fields: dict[str, Field]
    primary: str
    unique: tuple[str, ...] = ()
    version: int = 1

    def validate_definition(self) -> None:
        if not _valid_name(self.name) or not isinstance(self.fields, dict) or not self.fields:
            raise CatalogError("schema name and fields must be nonempty bounded identifiers")
        if type(self.version) is not int or self.version < 1:
            raise CatalogError("schema version must be positive")
        if not isinstance(self.unique, tuple) or any(not isinstance(name, str) for name in self.unique):
            raise CatalogError("unique constraints must be a tuple of field names")
        if len(set(self.unique)) != len(self.unique):
            raise CatalogError("duplicate unique constraint")
        if self.primary not in self.fields or self.fields[self.primary].nullable:
            raise CatalogError("primary key must name a non-nullable field")
        for name, field in self.fields.items():
            if (not _valid_name(name) or not isinstance(field, Field)
                    or type(field.nullable) is not bool):
                raise CatalogError("invalid schema field definition")
        if any(name not in self.fields for name in self.unique):
            raise CatalogError("unique constraint refers to an unknown field")
        if self.primary in self.unique:
            raise CatalogError("primary key must not be repeated as a unique constraint")

    def validate(self, value: dict[str, Any]) -> None:
        if not isinstance(value, dict) or set(value) != set(self.fields):
            raise InvalidRecord("record fields do not match catalog")
        types = {"str": str, "int": int, "bool": bool, "float": (int, float)}
        for name, field in self.fields.items():
            item = value[name]
            if item is None and field.nullable:
                continue
            expected = types[field.kind]
            if (not isinstance(item, expected)
                    or (field.kind in {"int", "float"} and isinstance(item, bool))):
                raise InvalidRecord(f"field {name!r} must be {field.kind}")

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name,
                "fields": {name: {"kind": field.kind, "nullable": field.nullable}
                           for name, field in sorted(self.fields.items())},
                "primary": self.primary, "unique": list(self.unique), "version": self.version}

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Schema":
        try:
            if not isinstance(value, dict) or not isinstance(value["fields"], dict):
                raise CorruptStore("malformed durable schema definition")
            for spec in value["fields"].values():
                if not isinstance(spec, dict) or type(spec.get("nullable")) is not bool:
                    raise CorruptStore("malformed durable field definition")
            if not isinstance(value["unique"], list) or any(not isinstance(item, str) for item in value["unique"]):
                raise CorruptStore("malformed durable unique constraint")
            if type(value["version"]) is not int:
                raise CorruptStore("malformed application schema version")
            schema = cls(value["name"],
                {name: Field(spec["kind"], spec["nullable"]) for name, spec in value["fields"].items()},
                value["primary"], tuple(value["unique"]), value["version"])
            schema.validate_definition()
            return schema
        except (KeyError, TypeError, AttributeError, CatalogError) as exc:
            raise CorruptStore("malformed durable schema definition") from exc


def _valid_name(value: str) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 128 and all(ch.isalnum() or ch in "_-" for ch in value)


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise InvalidRecord("record contains a non-canonical value") from exc


def _scope_prefix(organization: str, workspace: str, table: str) -> str:
    return f"{organization}\x1f{workspace}\x1f{table}\x1f"


class _OwnerLock:
    """OS-held advisory exclusive lock; PID text is diagnostic only."""
    _guard = threading.Lock()
    _held_paths: set[str] = set()

    def __init__(self, path: Path):
        self.path = path
        self.fd: int | None = None
        self.key = os.path.normcase(str(path.resolve()))
        with self._guard:
            if self.key in self._held_paths:
                raise DatabaseBusy("database already has a writable owner in this process")
            self._held_paths.add(self.key)
        try:
            self.fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0), 0o600)
            if os.fstat(self.fd).st_size == 0:
                os.write(self.fd, b"\x00")
                os.fsync(self.fd)
            os.lseek(self.fd, 0, os.SEEK_SET)
            if os.name == "nt":
                import msvcrt
                try:
                    msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    raise DatabaseBusy(f"database is owned by another process ({path})") from exc
            else:
                import fcntl
                try:
                    fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise DatabaseBusy(f"database is owned by another process ({path})") from exc
            metadata = _canonical({"pid": os.getpid(), "host": os.environ.get("COMPUTERNAME") or platform.node(),
                                   "acquired_at": time.time()})
            os.lseek(self.fd, 0, os.SEEK_SET)
            os.ftruncate(self.fd, 0)
            os.write(self.fd, metadata)
            os.fsync(self.fd)
        except BaseException:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            with self._guard:
                self._held_paths.discard(self.key)
            raise

    def close(self) -> None:
        if self.fd is None:
            return
        fd, self.fd = self.fd, None
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
            with self._guard:
                self._held_paths.discard(self.key)


class Session:
    def __init__(self, db: "CipherDB", organization: str, workspace: str, principal: str):
        if any(not part or "\x1f" in part for part in (organization, workspace, principal)):
            raise PermissionError("invalid authenticated scope")
        self.db, self.organization, self.workspace, self.principal = db, organization, workspace, principal

    def begin(self, idempotency_key: str | None = None) -> "Transaction":
        self.db._ensure_open()
        if idempotency_key is not None and (not idempotency_key or len(idempotency_key) > 256):
            raise InvalidRecord("idempotency key must contain 1..256 characters")
        return Transaction(self, idempotency_key)

    def _prefix(self, table: str) -> str:
        return _scope_prefix(self.organization, self.workspace, table)


class Transaction:
    def __init__(self, session: Session, idem: str | None):
        self.s, self.idem = session, idem
        self.catalog_version = session.db.catalog_version
        self.reads: dict[str, int | None] = {}
        self.table_reads: dict[str, int] = {}
        self.writes: dict[str, dict[str, Any] | None] = {}
        self.closed = False

    def _active(self) -> None:
        if self.closed:
            raise CipherDBError("transaction is closed")
        self.s.db._ensure_open()

    def _key(self, table: str, key: Any) -> str:
        if not _valid_name(table) or not isinstance(key, (str, int)) or isinstance(key, bool):
            raise InvalidRecord("table and primary key are invalid")
        return self.s._prefix(table) + json.dumps(key, ensure_ascii=False, separators=(",", ":"))

    def get(self, table: str, key: Any) -> dict[str, Any] | None:
        self._active()
        physical = self._key(table, key)
        if physical in self.writes:
            value = self.writes[physical]
            return dict(value) if value is not None else None
        with self.s.db.lock:
            item = self.s.db.rows.get(physical)
            self.reads.setdefault(physical, item[1] if item else None)
            return dict(item[0]) if item else None

    def insert(self, table: str, record: dict[str, Any]) -> None:
        self._active()
        schema = self.s.db.schema(table)
        schema.validate(record)
        physical = self._key(table, record[schema.primary])
        if self.idem and self.idem in self.s.db.idempotency:
            self.writes[physical] = dict(record)
            return
        if self.get(table, record[schema.primary]) is not None:
            raise ConstraintViolation("primary key already exists")
        self.writes[physical] = dict(record)

    def update(self, table: str, key: Any, expected_revision: int, patch: dict[str, Any]) -> None:
        self._active()
        schema = self.s.db.schema(table)
        physical = self._key(table, key)
        old = self.get(table, key)
        with self.s.db.lock:
            item = self.s.db.rows.get(physical)
            pending_insert = physical in self.writes and self.reads.get(physical) is None
            if (old is None or (pending_insert and expected_revision != 0)
                    or (not pending_insert and (item is None or item[1] != expected_revision))):
                raise Conflict("missing record or stale revision")
            if set(patch) - set(schema.fields) or schema.primary in patch:
                raise InvalidRecord("patch contains an unknown or primary-key field")
            old.update(patch)
            schema.validate(old)
            self.writes[physical] = old

    def delete(self, table: str, key: Any, expected_revision: int) -> None:
        self._active()
        physical = self._key(table, key)
        with self.s.db.lock:
            if physical in self.writes:
                if self.writes[physical] is None:
                    raise Conflict("record is already deleted in this transaction")
                if self.reads.get(physical) is None:
                    self.writes.pop(physical)  # insert then delete has no persistent effect
                    return
            item = self.s.db.rows.get(physical)
            if item is None or item[1] != expected_revision:
                raise Conflict("missing record or stale revision")
            self.reads.setdefault(physical, item[1])
            self.writes[physical] = None

    def query(self, table: str, field: str, value: Any, limit: int = 100) -> list[dict[str, Any]]:
        self._active()
        if not 1 <= limit <= 1000:
            raise InvalidRecord("query limit must be 1..1000")
        schema = self.s.db.schema(table)
        if field not in schema.fields:
            raise InvalidRecord("query field is not declared")
        prefix = self.s._prefix(table)
        with self.s.db.lock:
            epoch = self.s.db.table_epochs.get(prefix, 0)
            self.table_reads.setdefault(prefix, epoch)
            if field in schema.unique:
                index_key = (prefix, field, _canonical(value))
                keys = self.s.db.secondary.get(index_key, set())
                rows = {key: self.s.db.rows[key][0] for key in keys if key in self.s.db.rows}
            else:
                rows = {key: row for key, (row, _) in self.s.db.rows.items() if key.startswith(prefix)}
        for key, record in self.writes.items():
            if key.startswith(prefix):
                rows.pop(key, None)
                if record is not None and record[field] == value:
                    rows[key] = record
        return [dict(row) for row in rows.values() if row[field] == value][:limit]

    def commit(self) -> dict[str, Any]:
        self._active()
        return self.s.db._commit(self)

    def abort(self) -> None:
        self._active()
        self.closed = True
        self.writes.clear()


class CipherDB:
    def __init__(self, directory: Path, *, faults: FaultInjector | None = None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "cipherdb.wal"
        self.lock_path = self.directory / "cipherdb.lock"
        self.faults = faults
        self.lock = threading.RLock()
        self.schemas: dict[str, Schema] = {}
        self.rows: dict[str, tuple[dict[str, Any], int]] = {}
        self.secondary: dict[tuple[str, str, bytes], set[str]] = {}
        self.table_epochs: dict[str, int] = {}
        self.catalog_version = 0
        self.migration_history: list[dict[str, Any]] = []
        self.sequence = 0
        self.revision = 0
        self.next_txid = 1
        self.idempotency: dict[str, tuple[str, dict[str, Any]]] = {}
        self.recovery_actions: list[str] = []
        self.state = "opening"
        self._owner = _OwnerLock(self.lock_path)
        try:
            if not self.path.exists():
                self._create_journal()
            self._recover()
            self._validate_recovered_state()
            self.state = "open"
        except BaseException:
            self._owner.close()
            raise

    def _ensure_open(self) -> None:
        if self.state == "recovery_required":
            raise RecoveryRequired("database requires close and deterministic reopen/recovery")
        if self.state != "open":
            raise CipherDBError(f"database is not open (state={self.state})")

    @property
    def owner_state(self) -> dict[str, Any]:
        return {"pid": os.getpid(), "lock_path": str(self.lock_path), "mode": "single-writable-owner",
                "state": self.state}

    def __enter__(self) -> "CipherDB":
        self._ensure_open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        with self.lock:
            if self.state == "closed":
                return
            self._crash("database_close")
            self.state = "closed"
            self._owner.close()

    @classmethod
    def authenticated_session(cls, db: "CipherDB", principal: str, org: str, workspace: str,
                              membership_resolver: Callable[[str, str, str], bool]) -> Session:
        db._ensure_open()
        if not principal or not membership_resolver(principal, org, workspace):
            raise PermissionError("authenticated membership required")
        return Session(db, org, workspace, principal)

    def schema(self, name: str) -> Schema:
        try:
            return self.schemas[name]
        except KeyError as exc:
            raise CatalogError(f"unknown table {name!r}; create its schema first") from exc

    def register_schema(self, schema: Schema) -> None:
        """Compatibility helper: durably create, or require explicit migration."""
        with self.lock:
            self._register_schema(schema)

    def _register_schema(self, schema: Schema) -> None:
        self._ensure_open()
        schema.validate_definition()
        existing = self.schemas.get(schema.name)
        if existing == schema:
            return
        if existing is not None:
            raise CatalogError(f"schema {schema.name!r} differs from durable catalog; use migrate_schema")
        if any(key.split("\x1f", 3)[2] == schema.name for key in self.rows):
            raise CorruptStore(f"records exist for uncatalogued table {schema.name!r}")
        catalog = self._catalog_payload()
        catalog["catalog_version"] += 1
        catalog["schemas"][schema.name] = schema.as_dict()
        self._commit_internal({}, catalog, "catalog_create")

    def _catalog_payload(self) -> dict[str, Any]:
        return {"catalog_version": self.catalog_version,
                "schemas": {name: schema.as_dict() for name, schema in sorted(self.schemas.items())},
                "migration_history": list(self.migration_history)}

    def _apply_catalog(self, payload: dict[str, Any]) -> None:
        try:
            if set(payload) != {"catalog_version", "schemas", "migration_history"}:
                raise CorruptStore("catalog has unknown or missing fields")
            version = payload["catalog_version"]
            if type(version) is not int or version < 1 or not isinstance(payload["schemas"], dict):
                raise CorruptStore("invalid catalog version or schema map")
            schemas = {name: Schema.from_dict(spec) for name, spec in payload["schemas"].items()}
            if any(name != schema.name for name, schema in schemas.items()):
                raise CorruptStore("catalog key does not match schema name")
            history = payload["migration_history"]
            if not isinstance(history, list) or any(not isinstance(item, dict)
                    or not isinstance(item.get("id"), str) for item in history):
                raise CorruptStore("invalid migration history")
            seen_ids: set[str] = set()
            last_versions: dict[str, int] = {}
            for item in history:
                if set(item) != {"id", "table", "from_version", "to_version", "record_count"}:
                    raise CorruptStore("malformed migration history entry")
                migration_id, table = item["id"], item["table"]
                source, target, count = item["from_version"], item["to_version"], item["record_count"]
                if (migration_id in seen_ids or not _valid_name(migration_id)
                        or not isinstance(table, str) or not _valid_name(table) or table not in schemas
                        or type(source) is not int or type(target) is not int or target != source + 1
                        or type(count) is not int or count < 0
                        or (table in last_versions and source != last_versions[table])):
                    raise CorruptStore("inconsistent migration history entry")
                seen_ids.add(migration_id)
                last_versions[table] = target
            if any(version > schemas[table].version for table, version in last_versions.items()):
                raise CorruptStore("migration history is ahead of the catalog schema")
            self.schemas, self.catalog_version, self.migration_history = schemas, version, history
        except (KeyError, TypeError, AttributeError) as exc:
            raise CorruptStore("malformed catalog payload") from exc

    def migrate_schema(self, schema: Schema, migration_id: str,
                       add_defaults: dict[str, Any] | None = None) -> dict[str, Any]:
        self._ensure_open()
        schema.validate_definition()
        if not _valid_name(migration_id):
            raise CatalogError("migration ID must be a bounded identifier")
        with self.lock:
            old = self.schema(schema.name)
            if any(item.get("id") == migration_id for item in self.migration_history):
                if old == schema:
                    return {"migration_id": migration_id, "already_applied": True,
                            "catalog_version": self.catalog_version}
                raise CatalogError("migration ID was already used for a different schema")
            defaults = dict(add_defaults or {})
            if schema.version != old.version + 1:
                raise CatalogError("migration must advance exactly one application schema version")
            if schema.primary != old.primary or any(schema.fields.get(name) != field for name, field in old.fields.items()):
                raise CatalogError("migration cannot remove or alter existing fields or primary key")
            if not set(old.unique).issubset(schema.unique):
                raise CatalogError("migration cannot remove existing unique constraints")
            new_fields = set(schema.fields) - set(old.fields)
            if set(defaults) - new_fields:
                raise CatalogError("defaults may be supplied only for newly added fields")
            for name in new_fields:
                field = schema.fields[name]
                if name not in defaults and not field.nullable:
                    raise CatalogError(f"non-null field {name!r} requires a migration default")
            writes: dict[str, dict[str, Any] | None] = {}
            for key, (old_record, _) in self.rows.items():
                if key.split("\x1f", 3)[2] != schema.name:
                    continue
                new_record = dict(old_record)
                for name in new_fields:
                    new_record[name] = defaults.get(name)
                schema.validate(new_record)
                writes[key] = new_record
            self._validate_unique(schema, writes)
            catalog = self._catalog_payload()
            catalog["catalog_version"] += 1
            catalog["schemas"][schema.name] = schema.as_dict()
            catalog["migration_history"].append({"id": migration_id, "table": schema.name,
                "from_version": old.version, "to_version": schema.version, "record_count": len(writes)})
            self._crash("migration_before_commit")
            receipt = self._commit_internal(writes, catalog, "migration")
            self._crash("migration_committed")
            return {"migration_id": migration_id, "catalog_version": self.catalog_version,
                    "sequence": receipt["sequence"], "records_migrated": len(writes)}

    def _validate_unique(self, schema: Schema,
                         writes: dict[str, dict[str, Any] | None]) -> None:
        for unique_field in schema.unique:
            prefixes: set[str] = set()
            for collection in (self.rows, writes):
                for key in collection:
                    parts = key.split("\x1f", 3)
                    if len(parts) == 4 and parts[2] == schema.name:
                        prefixes.add("\x1f".join(parts[:3]) + "\x1f")
            for prefix in prefixes:
                values: dict[bytes, str] = {}
                records = {key: row for key, (row, _) in self.rows.items() if key.startswith(prefix)}
                for key, record in writes.items():
                    if key.startswith(prefix):
                        if record is None:
                            records.pop(key, None)
                        else:
                            records[key] = record
                for key, row in records.items():
                    marker = _canonical(row[unique_field])
                    if marker in values and values[marker] != key:
                        raise ConstraintViolation(f"unique field {unique_field!r} conflict")
                    values[marker] = key

    def _commit(self, tx: Transaction) -> dict[str, Any]:
        self._ensure_open()
        digest = hashlib.sha256(_canonical(tx.writes)).hexdigest()
        with self.lock:
            if tx.idem and tx.idem in self.idempotency:
                old_digest, receipt = self.idempotency[tx.idem]
                if old_digest != digest:
                    raise ConstraintViolation("idempotency key reused with different operation")
                tx.closed = True
                return dict(receipt)
            self._validate_reads(tx)
            for key, value in tx.writes.items():
                if value is not None:
                    table = key.split("\x1f", 3)[2]
                    self.schema(table).validate(value)
            for schema in self.schemas.values():
                self._validate_unique(schema, {key: value for key, value in tx.writes.items()
                    if key.split("\x1f", 3)[2] == schema.name})
            receipt = self._commit_internal(tx.writes, None, "transaction", tx.idem, digest)
            tx.closed = True
            return receipt

    def _validate_reads(self, tx: Transaction) -> None:
        if tx.catalog_version != self.catalog_version:
            tx.closed = True
            raise Conflict("catalog changed since transaction began")
        for key, revision in tx.reads.items():
            current = self.rows.get(key)
            if (current[1] if current else None) != revision:
                tx.closed = True
                raise Conflict("point read changed since it was observed")
        for prefix, epoch in tx.table_reads.items():
            if self.table_epochs.get(prefix, 0) != epoch:
                tx.closed = True
                raise Conflict("equality query table changed since it was observed")

    def _commit_internal(self, operations: dict[str, dict[str, Any] | None],
                         catalog: dict[str, Any] | None, label: str,
                         idempotency_key: str | None = None,
                         digest: str | None = None) -> dict[str, Any]:
        with self.lock:
            return self._commit_internal_locked(operations, catalog, label, idempotency_key, digest)

    def _commit_internal_locked(self, operations: dict[str, dict[str, Any] | None],
                         catalog: dict[str, Any] | None, label: str,
                         idempotency_key: str | None = None,
                         digest: str | None = None) -> dict[str, Any]:
        self._ensure_open()
        txid, ops_seq = self.next_txid, self.sequence + 1
        payload = {"txid": txid, "operations": operations, "catalog": catalog,
                   "idempotency": idempotency_key, "digest": digest}
        self._crash(f"{label}_before_write")
        try:
            self._append(OPS, ops_seq, payload, "operation_write")
            self._flush("operation_flush")
        except OSError as exc:
            self.state = "recovery_required"
            raise StorageFailure(f"{label} operation frame failed; reopen required: {exc}") from exc
        self._crash(f"{label}_before_commit")
        marker = {"txid": txid, "ops_sequence": ops_seq}
        try:
            self._append(COMMIT, ops_seq + 1, marker, "commit_marker_write")
        except OSError as exc:
            self.state = "recovery_required"
            raise CommitIndeterminate(f"{label} commit marker may be partial; reopen required: {exc}") from exc
        try:
            self._flush("commit_marker_flush")
        except OSError as exc:
            self.state = "recovery_required"
            raise CommitIndeterminate(f"{label} commit marker durability is indeterminate; reopen required: {exc}") from exc
        try:
            if catalog is not None:
                self._apply_catalog(catalog)
            self._apply(operations, ops_seq + 1)
        except Exception as exc:
            self.state = "recovery_required"
            raise CommitIndeterminate(f"commit is durable but in-memory apply failed; reopen required: {exc}") from exc
        self.sequence, self.next_txid = ops_seq + 1, txid + 1
        self.revision += 1
        receipt = {"sequence": self.sequence, "durability": "fsync-completed",
                   "catalog_version": self.catalog_version}
        if idempotency_key:
            self.idempotency[idempotency_key] = (digest or "", receipt)
        if label == "catalog_create":
            self._crash("catalog_committed")
        return receipt

    def _append(self, kind: int, sequence: int, payload: dict[str, Any], point: str) -> None:
        data = _canonical(payload)
        if len(data) > MAX_FRAME:
            raise StorageFailure("journal payload exceeds frame limit")
        header = HEADER.pack(FRAME_MAGIC, FRAME_VERSION, kind, sequence, len(data))
        frame = header + data + CRC.pack(zlib.crc32(header + data))
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0))
        try:
            self._injector_hit(point, fd)
            view = memoryview(frame)
            while view:
                count = os.write(fd, view)
                if count <= 0:
                    raise OSError(errno.EIO, "short journal write")
                view = view[count:]
            self._crash("journal_frame_created")
            self._crash(point)
        finally:
            os.close(fd)

    def _flush(self, point: str) -> None:
        fd = os.open(self.path, os.O_RDWR | getattr(os, "O_BINARY", 0))
        try:
            self._injector_hit(point, fd)
            os.fsync(fd)
        finally:
            os.close(fd)
        self._crash("commit_marker_flushed" if point == "commit_marker_flush" else point)

    def _injector_hit(self, point: str, fd: int | None = None) -> None:
        if self.faults:
            self.faults.hit(point, fd)

    @staticmethod
    def _crash(point: str) -> None:
        aliases = {"ops_append": "operation_write", "ops_flush": "operation_flush",
                   "commit_append": "commit_marker_write", "commit_flush": "commit_marker_flushed"}
        wanted = os.environ.get("CIPHERDB_CRASH_AT")
        if wanted is not None and (wanted == point or aliases.get(wanted) == point):
            os._exit(71)

    def _create_journal(self) -> None:
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
        try:
            self._injector_hit("journal_create", fd)
            os.write(fd, DB_MAGIC)
            os.fsync(fd)
        except OSError as exc:
            self.state = "recovery_required"
            raise StorageFailure(f"cannot initialize journal: {exc}") from exc
        finally:
            os.close(fd)
        self._fsync_directory(self.directory)
        self._crash("journal_created")

    def _recover(self) -> None:
        raw = self.path.read_bytes()
        if raw.startswith(b"CIPHERDB\x00\x01"):
            raise UnsupportedFormat("P1.1 journal format 1 is not auto-upgraded; export records with P1.1 tooling and create a fresh format-2 proof database")
        if not raw.startswith(DB_MAGIC):
            raise CorruptStore("invalid or unsupported database format header")
        offset, pending, last_seq, committed_offset, last_txid = len(DB_MAGIC), {}, 0, len(DB_MAGIC), 0
        partial_tail = False
        while offset < len(raw):
            start = offset
            if len(raw) - offset < HEADER.size:
                partial_tail = True
                break
            magic, version, kind, seq, size = HEADER.unpack_from(raw, offset)
            offset += HEADER.size
            if magic != FRAME_MAGIC or version != FRAME_VERSION or size > MAX_FRAME:
                raise CorruptStore(f"invalid frame header at byte {start}")
            if len(raw) - offset < size + CRC.size:
                partial_tail = True
                break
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
                if not isinstance(value, dict) or set(value) != {"txid", "operations", "catalog", "idempotency", "digest"}:
                    raise CorruptStore(f"malformed operation frame at byte {start}")
                txid = value.get("txid")
                operations = value["operations"]
                if (type(txid) is not int or txid <= last_txid or txid in pending
                        or not isinstance(operations, dict)
                        or any(not isinstance(key, str) or (item is not None and not isinstance(item, dict))
                               for key, item in operations.items())
                        or (value["catalog"] is not None and not isinstance(value["catalog"], dict))
                        or (value["idempotency"] is not None and not isinstance(value["idempotency"], str))
                        or (value["digest"] is not None and not isinstance(value["digest"], str))
                        or (value["idempotency"] is not None and value["digest"] is None)
                        or (value["digest"] is not None and (len(value["digest"]) != 64
                            or any(ch not in "0123456789abcdef" for ch in value["digest"])) )):
                    raise CorruptStore(f"invalid or duplicate operation transaction at byte {start}")
                pending[txid] = (seq, value, start)
                last_txid = txid
                self.next_txid = max(self.next_txid, txid + 1)
            elif kind == COMMIT:
                if not isinstance(value, dict) or set(value) != {"txid", "ops_sequence"}:
                    raise CorruptStore(f"malformed commit marker at byte {start}")
                txid = value.get("txid")
                if txid not in pending or pending[txid][0] != value.get("ops_sequence"):
                    raise CorruptStore(f"orphan commit marker at byte {start}")
                _, transaction, _ = pending.pop(txid)
                catalog = transaction.get("catalog")
                if catalog is not None:
                    if (not isinstance(catalog, dict) or type(catalog.get("catalog_version")) is not int
                            or catalog["catalog_version"] != self.catalog_version + 1):
                        raise CorruptStore("catalog version is not contiguous")
                    self._apply_catalog(catalog)
                self._apply(transaction["operations"], seq)
                idem = transaction.get("idempotency")
                if idem:
                    self.idempotency[idem] = (transaction["digest"],
                        {"sequence": seq, "durability": "fsync-completed",
                         "catalog_version": self.catalog_version})
                self.revision += 1
                self.sequence = seq
                self.next_txid = max(self.next_txid, txid + 1)
                committed_offset = offset
            else:
                raise CorruptStore(f"unknown frame type {kind} at byte {start}")
        if partial_tail or pending:
            # Only a final incomplete/uncommitted transaction is discarded. A complete
            # checksum failure or malformed middle frame always fails closed above.
            self._truncate_journal(committed_offset)
            self.recovery_actions.append("discarded incomplete or uncommitted journal tail")
            self.sequence = self._last_committed_sequence()

    def _last_committed_sequence(self) -> int:
        return self.sequence

    def _truncate_journal(self, offset: int) -> None:
        try:
            with self.path.open("r+b") as stream:
                stream.truncate(offset)
                stream.flush()
                os.fsync(stream.fileno())
        except OSError as exc:
            raise RecoveryRequired(f"cannot safely truncate uncommitted tail at byte {offset}: {exc}") from exc

    def _validate_recovered_state(self) -> None:
        for key, (record, _) in self.rows.items():
            parts = key.split("\x1f", 3)
            if len(parts) != 4 or parts[2] not in self.schemas:
                raise CorruptStore("record references an uncatalogued table or malformed key")
            self.schemas[parts[2]].validate(record)
        for schema in self.schemas.values():
            self._validate_unique(schema, {})
        self.rebuild_indexes()

    def _apply(self, operations: dict[str, dict[str, Any] | None], revision: int) -> None:
        changed_prefixes: set[str] = set()
        for key, value in operations.items():
            parts = key.split("\x1f", 3)
            if len(parts) != 4:
                raise CorruptStore("malformed record key")
            prefix = "\x1f".join(parts[:3]) + "\x1f"
            changed_prefixes.add(prefix)
            old = self.rows.get(key)
            schema = self.schemas.get(parts[2])
            if old and schema:
                for field in schema.unique:
                    if field in old[0]:  # additive migration may introduce a new unique field
                        self.secondary.get((prefix, field, _canonical(old[0][field])), set()).discard(key)
            if value is None:
                self.rows.pop(key, None)
            else:
                self.rows[key] = (dict(value), revision)
                if schema:
                    for field in schema.unique:
                        self.secondary.setdefault((prefix, field, _canonical(value[field])), set()).add(key)
        for prefix in changed_prefixes:
            self.table_epochs[prefix] = revision

    def rebuild_indexes(self, table: str | None = None) -> None:
        with self.lock:
            self._rebuild_indexes(table)

    def _rebuild_indexes(self, table: str | None = None) -> None:
        targets = {table: self.schema(table)} if table else self.schemas
        self._crash("index_rebuild_start")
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
        self._crash("index_rebuild_complete")

    def check_integrity(self) -> dict[str, Any]:
        with self.lock:
            return self._check_integrity()

    def _check_integrity(self) -> dict[str, Any]:
        self._ensure_open()
        for key, (record, _) in self.rows.items():
            parts = key.split("\x1f", 3)
            if len(parts) != 4:
                raise CorruptStore("malformed physical key")
            self.schema(parts[2]).validate(record)
        expected: dict[tuple[str, str, bytes], set[str]] = {}
        for schema in self.schemas.values():
            for field in schema.unique:
                values: set[tuple[str, bytes]] = set()
                for key, (record, _) in self.rows.items():
                    parts = key.split("\x1f", 3)
                    if parts[2] != schema.name:
                        continue
                    prefix = "\x1f".join(parts[:3]) + "\x1f"
                    value = _canonical(record[field])
                    if (prefix, value) in values:
                        raise CorruptStore(f"duplicate unique index value for {schema.name}.{field}")
                    values.add((prefix, value))
                    expected.setdefault((prefix, field, value), set()).add(key)
        if {key: value for key, value in self.secondary.items() if value} != expected:
            raise CorruptStore("secondary index differs from canonical records; rebuild required")
        return {"ok": True, "records": len(self.rows), "sequence": self.sequence,
                "catalog_version": self.catalog_version}

    def snapshot(self, destination: Path) -> dict[str, Any]:
        self._ensure_open()
        destination = Path(destination)
        if destination.exists():
            raise FileExistsError(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self._flush("journal_snapshot_flush")
            payload = self.path.read_bytes()
            manifest = {"format_version": FORMAT_VERSION, "catalog_version": self.catalog_version,
                        "sequence": self.sequence, "schemas": self._catalog_payload()["schemas"],
                        "migration_history": self.migration_history, "payload_length": len(payload),
                        "sha256": hashlib.sha256(payload).hexdigest(),
                        "directory_sync": "unsupported-by-portable-python" if os.name == "nt" else "fsync-at-publication"}
            manifest_bytes = _canonical(manifest)
            artifact = SNAP_HEADER.pack(SNAP_MAGIC, len(manifest_bytes)) + manifest_bytes + payload
            fd, temp_name = tempfile.mkstemp(prefix=".cipherdb-snapshot-", dir=destination.parent)
            temp = Path(temp_name)
            try:
                self._injector_hit("snapshot_write", fd)
                _write_all(fd, artifact)
                self._crash("snapshot_created")
                self._injector_hit("snapshot_fsync", fd)
                os.fsync(fd)
                self._crash("snapshot_fsynced")
                os.close(fd)
                fd = -1
                self._injector_hit("snapshot_publish")
                os.link(temp, destination)  # atomic and no-overwrite on one filesystem
                self._crash("snapshot_published")
                temp.unlink()
                self._fsync_directory(destination.parent)
            except BaseException as exc:
                if fd >= 0:
                    os.close(fd)
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass
                if isinstance(exc, OSError):
                    if destination.exists():
                        raise PublicationIndeterminate(
                            f"snapshot was published but final directory sync/cleanup failed; inspect {destination}: {exc}") from exc
                    raise StorageFailure(f"snapshot publication failed: {exc}") from exc
                raise
            return manifest

    @classmethod
    def restore(cls, snapshot: Path, destination: Path, *,
                faults: FaultInjector | None = None) -> "CipherDB":
        snapshot, destination = Path(snapshot), Path(destination)
        if destination.exists():
            raise FileExistsError(destination)
        raw = snapshot.read_bytes()
        if len(raw) < SNAP_HEADER.size:
            raise CorruptStore("truncated snapshot envelope")
        magic, manifest_size = SNAP_HEADER.unpack_from(raw)
        if magic != SNAP_MAGIC or manifest_size > MAX_FRAME or len(raw) < SNAP_HEADER.size + manifest_size:
            raise CorruptStore("invalid snapshot envelope")
        manifest_start = SNAP_HEADER.size
        try:
            manifest = json.loads(raw[manifest_start:manifest_start + manifest_size])
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CorruptStore("invalid snapshot manifest") from exc
        payload = raw[manifest_start + manifest_size:]
        required_manifest = {"format_version", "catalog_version", "sequence", "schemas",
                             "migration_history", "payload_length", "sha256", "directory_sync"}
        if (not isinstance(manifest, dict) or set(manifest) != required_manifest
                or type(manifest.get("format_version")) is not int
                or type(manifest.get("catalog_version")) is not int
                or type(manifest.get("sequence")) is not int
                or type(manifest.get("payload_length")) is not int
                or not isinstance(manifest.get("schemas"), dict)
                or not isinstance(manifest.get("migration_history"), list)
                or not isinstance(manifest.get("sha256"), str)
                or len(manifest.get("sha256", "")) != 64
                or manifest.get("format_version") != FORMAT_VERSION
                or manifest.get("payload_length") != len(payload)
                or manifest.get("sha256") != hashlib.sha256(payload).hexdigest()):
            raise CorruptStore("snapshot format, length, or checksum mismatch")
        destination.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".cipherdb-restore-", dir=destination.parent))
        try:
            fd = os.open(stage / "cipherdb.wal", os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
            try:
                if faults:
                    faults.hit("restore_write", fd)
                _write_all(fd, payload)
                cls._crash("restore_written")
                if faults:
                    faults.hit("restore_fsync", fd)
                os.fsync(fd)
            finally:
                os.close(fd)
            cls._fsync_directory(stage)
            verified = cls(stage)
            try:
                if (verified.sequence != manifest.get("sequence")
                        or verified.catalog_version != manifest.get("catalog_version")
                        or verified._catalog_payload()["schemas"] != manifest.get("schemas")
                        or verified.migration_history != manifest.get("migration_history")):
                    raise CorruptStore("snapshot manifest does not match replayed database state")
                verified.check_integrity()
            finally:
                verified.close()
            if faults:
                faults.hit("restore_publish")
            cls._crash("restore_before_publish")
            _rename_directory_noreplace(stage, destination)
            cls._crash("restore_published")
            try:
                cls._fsync_directory(destination.parent)
            except OSError as exc:
                raise PublicationIndeterminate(f"restore is published but parent directory sync failed: {exc}") from exc
            return cls(destination)
        except BaseException as exc:
            # A hard process exit leaves a clearly named staging directory. Normal
            # failures remove it; it is never mistaken for the requested destination.
            if stage.exists():
                import shutil
                shutil.rmtree(stage, ignore_errors=True)
            if isinstance(exc, OSError):
                raise StorageFailure(f"restore failed before confirmed publication: {exc}") from exc
            raise

    @staticmethod
    def _fsync_directory(path: Path) -> str:
        if os.name == "nt":
            return "not-supported-by-portable-python"
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return "fsync-completed"


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        count = os.write(fd, view)
        if count <= 0:
            raise OSError(errno.EIO, "short write")
        view = view[count:]


def _rename_directory_noreplace(source: Path, destination: Path) -> None:
    """Atomically publish a directory without replacing a concurrent target."""
    if os.name == "nt":
        # Python's Windows rename does not replace an existing destination.
        os.rename(source, destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux"):
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            raise OSError(errno.ENOTSUP, "renameat2(RENAME_NOREPLACE) is unavailable")
        renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                              ctypes.c_char_p, ctypes.c_uint]
        renameat2.restype = ctypes.c_int
        result = renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    elif sys.platform == "darwin":
        renamex_np = getattr(libc, "renamex_np", None)
        if renamex_np is None:
            raise OSError(errno.ENOTSUP, "renamex_np(RENAME_EXCL) is unavailable")
        renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        renamex_np.restype = ctypes.c_int
        result = renamex_np(os.fsencode(source), os.fsencode(destination), 0x00000004)
    else:
        raise OSError(errno.ENOTSUP, f"atomic no-replace directory publication is unsupported on {sys.platform}")
    if result != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, os.strerror(error_number), os.fspath(destination))
