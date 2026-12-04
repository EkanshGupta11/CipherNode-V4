"""Experimental CipherDB P1.1.1 / P1.2.1 prototype.

Disposable and experimental; not production software.
Python in-process encapsulation prevents accidental scope selection by modular
repositories and route handlers, but is NOT a security boundary against
arbitrary code execution in the same Python process.
"""
from __future__ import annotations

import errno
import ctypes
import hashlib
import hmac
import json
import math
import os
import platform
import secrets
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
CONTRACT_VERSION = 1
DEFAULT_MAX_IDEMPOTENCY_ENTRIES = 10_000
ALLOWED_CLIENT_OPERATIONS = frozenset({"get", "query", "insert", "update", "delete"})
READ_ONLY_OPERATIONS = frozenset({"get", "query"})
READ_WRITE_OPERATIONS = ALLOWED_CLIENT_OPERATIONS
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


class DeadlineExceeded(CipherDBError):
    """A transaction or context monotonic deadline expired before WAL commit."""


class TransactionCancelled(CipherDBError):
    """A transaction was cooperatively cancelled before WAL commit."""


class InvalidAccessContext(CipherDBError, PermissionError):
    """Access context is missing, forged, malformed, or unverified."""


class ScopeViolation(CipherDBError, PermissionError):
    """Operation or table is outside the verified access context scope."""


class UnsupportedContract(CipherDBError):
    """Requested client contract version is unsupported."""


class IdempotencyExpired(Conflict):
    """Idempotency key left the bounded retention window; inspect state."""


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

    def _validate_field_value(self, name: str, field: Field, item: Any) -> None:
        types = {"str": str, "int": int, "bool": bool, "float": (int, float)}
        if item is None and field.nullable:
            return
        expected = types[field.kind]
        if (not isinstance(item, expected)
                or (field.kind in {"int", "float"} and isinstance(item, bool))):
            raise InvalidRecord(f"field {name!r} must be {field.kind}")

    def validate(self, value: dict[str, Any]) -> None:
        if not isinstance(value, dict) or set(value) != set(self.fields):
            raise InvalidRecord("record fields do not match catalog")
        for name, field in self.fields.items():
            self._validate_field_value(name, field, value[name])

    def validate_patch(self, patch: dict[str, Any]) -> None:
        if not isinstance(patch, dict) or set(patch) - set(self.fields) or self.primary in patch:
            raise InvalidRecord("patch contains an unknown or primary-key field")
        for name, item in patch.items():
            self._validate_field_value(name, self.fields[name], item)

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


def _valid_operation_type(value: str) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 128 and all(ch.isalnum() or ch in "_-." for ch in value)


def _valid_scope_part(value: str) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 128 and "\x1f" not in value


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


@dataclass(frozen=True)
class IdempotencyScope:
    """Scoped idempotency key bound to tenant, workspace, principal, and op."""

    organization: str
    workspace: str
    principal: str
    operation_type: str
    key: str

    def __post_init__(self) -> None:
        if not (_valid_scope_part(self.organization) and _valid_scope_part(self.workspace)
                and _valid_scope_part(self.principal)):
            raise InvalidRecord("idempotency scope requires valid organization, workspace, and principal")
        if not _valid_operation_type(self.operation_type):
            raise InvalidRecord("idempotency operation_type must be a bounded identifier")
        if not isinstance(self.key, str) or not 1 <= len(self.key) <= 256 or "\x1f" in self.key:
            raise InvalidRecord("idempotency key must contain 1..256 valid characters")

    def as_tuple(self) -> tuple[str, str, str, str, str]:
        return (self.organization, self.workspace, self.principal, self.operation_type, self.key)

    def to_wal_string(self) -> str:
        return _canonical({
            "v": 1,
            "org": self.organization,
            "ws": self.workspace,
            "principal": self.principal,
            "op": self.operation_type,
            "key": self.key,
        }).decode("utf-8")

    @classmethod
    def from_wal_string(cls, raw: str) -> "IdempotencyScope":
        try:
            data = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise CorruptStore("malformed durable idempotency scope") from exc
        if (not isinstance(data, dict)
                or set(data) != {"v", "org", "ws", "principal", "op", "key"}
                or data.get("v") != 1):
            raise CorruptStore("malformed durable idempotency scope fields")
        try:
            return cls(
                organization=data["org"],
                workspace=data["ws"],
                principal=data["principal"],
                operation_type=data["op"],
                key=data["key"],
            )
        except InvalidRecord as exc:
            raise CorruptStore("invalid durable idempotency scope values") from exc


class CancellationToken:
    """Thread-safe cooperative cancellation signal checked before durable commit."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled = False
        self._reason: str | None = None

    def cancel(self, reason: str = "transaction cancelled") -> None:
        if not isinstance(reason, str) or not reason:
            reason = "transaction cancelled"
        with self._lock:
            if not self._cancelled:
                self._cancelled = True
                self._reason = reason

    @property
    def is_cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    @property
    def reason(self) -> str | None:
        with self._lock:
            return self._reason

    def check(self) -> None:
        with self._lock:
            if self._cancelled:
                raise TransactionCancelled(self._reason or "transaction cancelled")


@dataclass(frozen=True)
class DbAccessContext:
    """Server-minted immutable database access context for one tenant scope."""

    principal: str
    session_id: str
    organization: str
    workspace: str
    membership_revision: int
    allowed_operations: frozenset[str]
    allowed_tables: frozenset[str] | None
    correlation_id: str
    deadline_monotonic: float
    cancellation: CancellationToken | None
    _issuer_id: str
    _seal: bytes


class TrustedContextIssuer:
    """Mints and verifies DbAccessContext instances within the central platform.

    Python in-process encapsulation prevents accidental scope selection by
    modular repositories and route handlers, but is NOT a security boundary
    against arbitrary code execution in the same Python process.
    """

    def __init__(self) -> None:
        self._issuer_id = secrets.token_hex(16)
        self._secret = secrets.token_bytes(32)

    @staticmethod
    def _validate_inputs(
        *,
        principal: str,
        session_id: str,
        organization: str,
        workspace: str,
        membership_revision: int,
        allowed_operations: frozenset[str],
        allowed_tables: frozenset[str] | None,
        correlation_id: str,
        deadline_monotonic: float,
        cancellation: CancellationToken | None,
    ) -> None:
        for label, value in (
            ("principal", principal),
            ("session_id", session_id),
            ("organization", organization),
            ("workspace", workspace),
            ("correlation_id", correlation_id),
        ):
            if not _valid_scope_part(value):
                raise InvalidAccessContext(f"{label} must be a non-empty bounded identifier")
        if type(membership_revision) is not int or membership_revision < 1:
            raise InvalidAccessContext("membership_revision must be a positive integer")
        if (not isinstance(allowed_operations, frozenset) or not allowed_operations
                or not allowed_operations.issubset(ALLOWED_CLIENT_OPERATIONS)):
            raise InvalidAccessContext("allowed_operations must be a non-empty subset of client operations")
        if allowed_tables is not None:
            if (not isinstance(allowed_tables, frozenset) or not allowed_tables
                    or any(not _valid_name(name) for name in allowed_tables)):
                raise InvalidAccessContext("allowed_tables must be None or a non-empty frozenset of valid table names")
        if (isinstance(deadline_monotonic, bool)
                or not isinstance(deadline_monotonic, (int, float))
                or not math.isfinite(float(deadline_monotonic))):
            raise InvalidAccessContext("deadline_monotonic must be a finite monotonic timestamp")
        if cancellation is not None and not isinstance(cancellation, CancellationToken):
            raise InvalidAccessContext("cancellation must be a CancellationToken or None")

    def _compute_seal(self, context_fields: dict[str, Any]) -> bytes:
        payload = _canonical({"issuer": self._issuer_id, "fields": context_fields})
        return hmac.new(self._secret, payload, hashlib.sha256).digest()

    @staticmethod
    def _canonical_fields(
        *,
        principal: str,
        session_id: str,
        organization: str,
        workspace: str,
        membership_revision: int,
        allowed_operations: frozenset[str],
        allowed_tables: frozenset[str] | None,
        correlation_id: str,
        deadline_monotonic: float,
        cancellation: CancellationToken | None,
    ) -> dict[str, Any]:
        return {
            "principal": principal,
            "session_id": session_id,
            "organization": organization,
            "workspace": workspace,
            "membership_revision": membership_revision,
            "allowed_operations": sorted(allowed_operations),
            "allowed_tables": sorted(allowed_tables) if allowed_tables is not None else None,
            "correlation_id": correlation_id,
            "deadline_monotonic": float(deadline_monotonic),
            "cancellation_id": id(cancellation) if cancellation is not None else None,
        }

    def mint(
        self,
        *,
        principal: str,
        session_id: str,
        organization: str,
        workspace: str,
        membership_revision: int,
        correlation_id: str,
        deadline_monotonic: float,
        allowed_operations: frozenset[str] = READ_WRITE_OPERATIONS,
        allowed_tables: frozenset[str] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> DbAccessContext:
        ops = frozenset(allowed_operations)
        tables = frozenset(allowed_tables) if allowed_tables is not None else None
        self._validate_inputs(
            principal=principal,
            session_id=session_id,
            organization=organization,
            workspace=workspace,
            membership_revision=membership_revision,
            allowed_operations=ops,
            allowed_tables=tables,
            correlation_id=correlation_id,
            deadline_monotonic=deadline_monotonic,
            cancellation=cancellation,
        )
        fields = self._canonical_fields(
            principal=principal,
            session_id=session_id,
            organization=organization,
            workspace=workspace,
            membership_revision=membership_revision,
            allowed_operations=ops,
            allowed_tables=tables,
            correlation_id=correlation_id,
            deadline_monotonic=deadline_monotonic,
            cancellation=cancellation,
        )
        seal = self._compute_seal(fields)
        return DbAccessContext(
            principal=principal,
            session_id=session_id,
            organization=organization,
            workspace=workspace,
            membership_revision=membership_revision,
            allowed_operations=ops,
            allowed_tables=tables,
            correlation_id=correlation_id,
            deadline_monotonic=float(deadline_monotonic),
            cancellation=cancellation,
            _issuer_id=self._issuer_id,
            _seal=seal,
        )

    def verify(self, context: DbAccessContext) -> bool:
        if not isinstance(context, DbAccessContext):
            return False
        if context._issuer_id != self._issuer_id or not isinstance(context._seal, bytes):
            return False
        try:
            self._validate_inputs(
                principal=context.principal,
                session_id=context.session_id,
                organization=context.organization,
                workspace=context.workspace,
                membership_revision=context.membership_revision,
                allowed_operations=context.allowed_operations,
                allowed_tables=context.allowed_tables,
                correlation_id=context.correlation_id,
                deadline_monotonic=context.deadline_monotonic,
                cancellation=context.cancellation,
            )
            expected = self._compute_seal(self._canonical_fields(
                principal=context.principal,
                session_id=context.session_id,
                organization=context.organization,
                workspace=context.workspace,
                membership_revision=context.membership_revision,
                allowed_operations=context.allowed_operations,
                allowed_tables=context.allowed_tables,
                correlation_id=context.correlation_id,
                deadline_monotonic=context.deadline_monotonic,
                cancellation=context.cancellation,
            ))
        except (InvalidAccessContext, InvalidRecord, TypeError):
            return False
        return hmac.compare_digest(context._seal, expected)


class Session:
    """Legacy P1.1 test-only session; use CipherDBClient + ScopedSession in application code."""

    def __init__(self, db: "CipherDB", organization: str, workspace: str, principal: str):
        if any(not _valid_scope_part(part) for part in (organization, workspace, principal)):
            raise PermissionError("invalid authenticated scope")
        self.db, self.organization, self.workspace, self.principal = db, organization, workspace, principal

    def begin(
        self,
        idempotency_key: str | None = None,
        *,
        operation_type: str = "legacy_test_op",
        deadline_monotonic: float | None = None,
        cancellation: CancellationToken | None = None,
        _pre_commit_verifier: Callable[[], None] | None = None,
    ) -> "Transaction":
        self.db._ensure_open()
        scoped_idem: IdempotencyScope | None = None
        if idempotency_key is not None:
            scoped_idem = IdempotencyScope(
                organization=self.organization,
                workspace=self.workspace,
                principal=self.principal,
                operation_type=operation_type,
                key=idempotency_key,
            )
            self.db._ensure_idempotency_not_expired(scoped_idem)
        if deadline_monotonic is not None:
            if (isinstance(deadline_monotonic, bool)
                    or not isinstance(deadline_monotonic, (int, float))
                    or not math.isfinite(float(deadline_monotonic))):
                raise InvalidRecord("deadline_monotonic must be a finite number")
            if time.monotonic() >= float(deadline_monotonic):
                raise DeadlineExceeded("transaction deadline expired before begin")
        if cancellation is not None:
            if not isinstance(cancellation, CancellationToken):
                raise InvalidRecord("cancellation must be a CancellationToken or None")
            cancellation.check()
        return Transaction(
            self,
            scoped_idem,
            deadline_monotonic=float(deadline_monotonic) if deadline_monotonic is not None else None,
            cancellation=cancellation,
            _pre_commit_verifier=_pre_commit_verifier,
        )

    def _prefix(self, table: str) -> str:
        return _scope_prefix(self.organization, self.workspace, table)


class Transaction:
    def __init__(
        self,
        session: Session,
        idem: IdempotencyScope | None,
        *,
        deadline_monotonic: float | None = None,
        cancellation: CancellationToken | None = None,
        _pre_commit_verifier: Callable[[], None] | None = None,
    ):
        self.s, self.scoped_idem = session, idem
        self.idem = idem.key if idem is not None else None
        self.deadline_monotonic = deadline_monotonic
        self.cancellation = cancellation
        self._pre_commit_verifier = _pre_commit_verifier
        self.catalog_version = session.db.catalog_version
        self.reads: dict[str, int | None] = {}
        self.table_reads: dict[str, int] = {}
        self.writes: dict[str, dict[str, Any] | None] = {}
        self.intended_ops: list[list[Any]] = []
        self.closed = False

    def _check_budget(self) -> None:
        if self.cancellation is not None and self.cancellation.is_cancelled:
            self.closed = True
            self.writes.clear()
            raise TransactionCancelled(self.cancellation.reason or "transaction cancelled")
        if self.deadline_monotonic is not None and time.monotonic() >= self.deadline_monotonic:
            self.closed = True
            self.writes.clear()
            raise DeadlineExceeded("transaction monotonic deadline exceeded")

    def _active(self) -> None:
        if self.closed:
            raise CipherDBError("transaction is closed")
        self.s.db._ensure_open()
        self._check_budget()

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

    def insert(self, table: str, record: dict[str, Any]) -> Any:
        self._active()
        schema = self.s.db.schema(table)
        schema.validate(record)
        pk = record[schema.primary]
        physical = self._key(table, pk)
        op = ["insert", table, dict(record)]
        if self.scoped_idem is not None and self.s.db._is_idempotency_known(self.scoped_idem):
            self.writes[physical] = dict(record)
            self.intended_ops.append(op)
            return pk
        if self.get(table, pk) is not None:
            raise ConstraintViolation("primary key already exists")
        self.writes[physical] = dict(record)
        self.intended_ops.append(op)
        return pk

    def update(self, table: str, key: Any, expected_revision: int, patch: dict[str, Any]) -> None:
        self._active()
        if type(expected_revision) is not int or expected_revision < 0:
            raise InvalidRecord("expected_revision must be a non-negative integer")
        schema = self.s.db.schema(table)
        physical = self._key(table, key)
        schema.validate_patch(patch)
        op = ["update", table, key, expected_revision, dict(patch)]
        if self.scoped_idem is not None and self.s.db._is_idempotency_known(self.scoped_idem):
            self.intended_ops.append(op)
            return
        old = self.get(table, key)
        with self.s.db.lock:
            item = self.s.db.rows.get(physical)
            pending_insert = physical in self.writes and self.reads.get(physical) is None
            if (old is None or (pending_insert and expected_revision != 0)
                    or (not pending_insert and (item is None or item[1] != expected_revision))):
                raise Conflict("missing record or stale revision")
            old.update(patch)
            schema.validate(old)
            self.writes[physical] = old
            self.intended_ops.append(op)

    def delete(self, table: str, key: Any, expected_revision: int) -> None:
        self._active()
        if type(expected_revision) is not int or expected_revision < 0:
            raise InvalidRecord("expected_revision must be a non-negative integer")
        self.s.db.schema(table)
        physical = self._key(table, key)
        op = ["delete", table, key, expected_revision]
        if self.scoped_idem is not None and self.s.db._is_idempotency_known(self.scoped_idem):
            self.intended_ops.append(op)
            return
        with self.s.db.lock:
            if physical in self.writes:
                if self.writes[physical] is None:
                    raise Conflict("record is already deleted in this transaction")
                if self.reads.get(physical) is None:
                    self.writes.pop(physical)  # insert then delete has no persistent effect
                    self.intended_ops.append(op)
                    return
            item = self.s.db.rows.get(physical)
            if item is None or item[1] != expected_revision:
                raise Conflict("missing record or stale revision")
            self.reads.setdefault(physical, item[1])
            self.writes[physical] = None
            self.intended_ops.append(op)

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
        if self.closed:
            raise CipherDBError("transaction is closed")
        self.s.db._ensure_open()
        self.closed = True
        self.writes.clear()


class _CombinedCancellation(CancellationToken):
    """Links a context cancellation token and an optional per-tx token."""

    def __init__(self, primary: CancellationToken | None, secondary: CancellationToken | None) -> None:
        super().__init__()
        self._primary = primary
        self._secondary = secondary

    @property
    def is_cancelled(self) -> bool:
        return ((self._primary is not None and self._primary.is_cancelled)
                or (self._secondary is not None and self._secondary.is_cancelled)
                or super().is_cancelled)

    @property
    def reason(self) -> str | None:
        if self._primary is not None and self._primary.is_cancelled:
            return self._primary.reason
        if self._secondary is not None and self._secondary.is_cancelled:
            return self._secondary.reason
        return super().reason

    def check(self) -> None:
        if self._primary is not None:
            self._primary.check()
        if self._secondary is not None:
            self._secondary.check()
        super().check()


class ScopedTransaction:
    """Application-facing transaction bound to a verified DbAccessContext."""

    def __init__(self, session: "ScopedSession", tx: Transaction) -> None:
        self._session = session
        self._tx = tx

    def _authorize_op(self, operation: str, table: str) -> None:
        ctx = self._session.context
        if operation not in ctx.allowed_operations:
            raise ScopeViolation(f"operation {operation!r} is not permitted by access context")
        if ctx.allowed_tables is not None and table not in ctx.allowed_tables:
            raise ScopeViolation(f"table {table!r} is outside access context table scope")

    def get(self, table: str, key: Any) -> dict[str, Any] | None:
        self._authorize_op("get", table)
        return self._tx.get(table, key)

    def insert(self, table: str, record: dict[str, Any]) -> Any:
        self._authorize_op("insert", table)
        return self._tx.insert(table, record)

    def update(self, table: str, key: Any, expected_revision: int, patch: dict[str, Any]) -> None:
        self._authorize_op("update", table)
        self._tx.update(table, key, expected_revision, patch)

    def delete(self, table: str, key: Any, expected_revision: int) -> None:
        self._authorize_op("delete", table)
        self._tx.delete(table, key, expected_revision)

    def query(self, table: str, field: str, value: Any, limit: int = 100) -> list[dict[str, Any]]:
        self._authorize_op("query", table)
        return self._tx.query(table, field, value, limit)

    def commit(self) -> dict[str, Any]:
        return self._tx.commit()

    def abort(self) -> None:
        self._tx.abort()


class ScopedSession:
    """Application-facing session pinned to one verified organization and workspace."""

    def __init__(self, client: "CipherDBClient", context: DbAccessContext, inner: Session) -> None:
        self._client = client
        self._context = context
        self._inner = inner

    @property
    def context(self) -> DbAccessContext:
        return self._context

    def begin(
        self,
        *,
        deadline_monotonic: float | None = None,
        cancellation: CancellationToken | None = None,
        idempotency_key: str | None = None,
        operation_type: str | None = None,
    ) -> ScopedTransaction:
        self._client._verify_context_runtime(self._context)
        if idempotency_key is not None and operation_type is None:
            raise InvalidRecord("operation_type is required when idempotency_key is provided")
        if operation_type is not None and idempotency_key is None:
            raise InvalidRecord("idempotency_key is required when operation_type is provided")
        effective_deadline = self._context.deadline_monotonic
        if deadline_monotonic is not None:
            if (isinstance(deadline_monotonic, bool)
                    or not isinstance(deadline_monotonic, (int, float))
                    or not math.isfinite(float(deadline_monotonic))):
                raise InvalidRecord("deadline_monotonic must be a finite number")
            effective_deadline = min(effective_deadline, float(deadline_monotonic))
        if cancellation is not None and not isinstance(cancellation, CancellationToken):
            raise InvalidRecord("cancellation must be a CancellationToken or None")
        combined_cancel = _CombinedCancellation(self._context.cancellation, cancellation)
        tx = self._inner.begin(
            idempotency_key=idempotency_key,
            operation_type=operation_type or "unkeyed_op",
            deadline_monotonic=effective_deadline,
            cancellation=combined_cancel,
            _pre_commit_verifier=lambda: self._client._verify_membership(self._context),
        )
        return ScopedTransaction(self, tx)


class CipherDBClient:
    """Narrow application-facing client boundary over one owned CipherDB instance.

    Repositories and route handlers receive this client (or an already-opened
    ScopedSession) rather than the raw CipherDB engine or TrustedContextIssuer.
    Python in-process encapsulation is not a boundary against arbitrary code
    execution in the same interpreter process.
    """

    def __init__(
        self,
        db: "CipherDB",
        issuer: TrustedContextIssuer,
        *,
        membership_verifier: Callable[[DbAccessContext], bool] | None = None,
    ) -> None:
        if not isinstance(db, CipherDB):
            raise TypeError("db must be a CipherDB owner instance")
        if not isinstance(issuer, TrustedContextIssuer):
            raise TypeError("issuer must be a TrustedContextIssuer")
        self._db = db
        self._issuer = issuer
        self._membership_verifier = membership_verifier

    def _verify_membership(self, context: DbAccessContext) -> None:
        if self._membership_verifier is not None and not self._membership_verifier(context):
            raise ScopeViolation("membership or authorization context is no longer valid")

    def _verify_context_runtime(self, context: DbAccessContext) -> None:
        if not self._issuer.verify(context):
            raise InvalidAccessContext("unverified or tampered DbAccessContext")
        self._db._ensure_open()
        if context.cancellation is not None:
            context.cancellation.check()
        if time.monotonic() >= context.deadline_monotonic:
            raise DeadlineExceeded("access context deadline expired")
        self._verify_membership(context)

    def open(self, context: DbAccessContext, contract_version: int = CONTRACT_VERSION) -> ScopedSession:
        if type(contract_version) is not int or contract_version != CONTRACT_VERSION:
            raise UnsupportedContract(f"unsupported client contract version {contract_version!r}")
        self._verify_context_runtime(context)
        inner = Session(self._db, context.organization, context.workspace, context.principal)
        return ScopedSession(self, context, inner)

    def health_state(self) -> dict[str, Any]:
        """Safe readiness metadata; never exposes paths, credentials, or tenant rows."""
        return {
            "open": self._db.state == "open",
            "state": self._db.state,
            "catalog_version": self._db.catalog_version,
            "sequence": self._db.sequence,
            "owner_mode": "single-writable-owner",
            "contract_version": CONTRACT_VERSION,
            "idempotency_retention": self._db.idempotency_state,
        }


class CipherDB:
    def __init__(
        self,
        directory: Path,
        *,
        faults: FaultInjector | None = None,
        max_idempotency_entries: int = DEFAULT_MAX_IDEMPOTENCY_ENTRIES,
    ):
        if type(max_idempotency_entries) is not int or max_idempotency_entries < 1:
            raise InvalidRecord("max_idempotency_entries must be a positive integer")
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "cipherdb.wal"
        self.lock_path = self.directory / "cipherdb.lock"
        self.faults = faults
        self.max_idempotency_entries = max_idempotency_entries
        self._max_idempotency_tombstones = max(max_idempotency_entries * 4, 64)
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
        self.idempotency: dict[tuple[str, str, str, str, str], tuple[str, dict[str, Any], int]] = {}
        self._idempotency_tombstones: dict[bytes, int] = {}
        self.idempotency_evicted_before_sequence = 0
        self.idempotency_evicted_count = 0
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

    @property
    def idempotency_state(self) -> dict[str, int]:
        with self.lock:
            return {
                "max_entries": self.max_idempotency_entries,
                "retained_entries": len(self.idempotency),
                "evicted_count": self.idempotency_evicted_count,
                "evicted_before_sequence": self.idempotency_evicted_before_sequence,
                "tombstone_entries": len(self._idempotency_tombstones),
                "tombstone_capacity": self._max_idempotency_tombstones,
            }

    @staticmethod
    def _tombstone_key(scope: IdempotencyScope) -> bytes:
        return hashlib.sha256(_canonical(list(scope.as_tuple()))).digest()

    def _is_idempotency_known(self, scope: IdempotencyScope) -> bool:
        with self.lock:
            return scope.as_tuple() in self.idempotency

    def _ensure_idempotency_not_expired(self, scope: IdempotencyScope) -> None:
        with self.lock:
            tkey = self._tombstone_key(scope)
            if scope.as_tuple() not in self.idempotency and tkey in self._idempotency_tombstones:
                raise IdempotencyExpired(
                    "idempotency key is outside the bounded retention window; inspect state before retrying"
                )

    def _record_idempotency(
        self, scope: IdempotencyScope, digest: str, receipt: dict[str, Any]
    ) -> None:
        scope_key = scope.as_tuple()
        tkey = self._tombstone_key(scope)
        self._idempotency_tombstones.pop(tkey, None)
        self.idempotency[scope_key] = (digest, dict(receipt), int(receipt["sequence"]))
        while len(self.idempotency) > self.max_idempotency_entries:
            oldest_key = next(iter(self.idempotency))
            _, _, evicted_seq = self.idempotency.pop(oldest_key)
            self.idempotency_evicted_before_sequence = max(
                self.idempotency_evicted_before_sequence, evicted_seq
            )
            self.idempotency_evicted_count += 1
            evicted_tkey = hashlib.sha256(_canonical(list(oldest_key))).digest()
            self._idempotency_tombstones[evicted_tkey] = evicted_seq
            while len(self._idempotency_tombstones) > self._max_idempotency_tombstones:
                self._idempotency_tombstones.pop(next(iter(self._idempotency_tombstones)))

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
        """TEST-ONLY P1.1 HOOK: do not call from application repositories or route handlers.

        Production application code must mint a DbAccessContext via TrustedContextIssuer
        after server-side authentication/authorization and open a ScopedSession via
        CipherDBClient.open(context, CONTRACT_VERSION).
        """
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
        tx._check_budget()
        digest = (
            hashlib.sha256(_canonical({"op": tx.scoped_idem.operation_type, "ops": tx.intended_ops})).hexdigest()
            if tx.scoped_idem is not None
            else None
        )
        with self.lock:
            tx._check_budget()
            if tx._pre_commit_verifier is not None:
                try:
                    tx._pre_commit_verifier()
                except BaseException:
                    tx.closed = True
                    tx.writes.clear()
                    raise
            if tx.scoped_idem is not None:
                self._ensure_idempotency_not_expired(tx.scoped_idem)
                scope_key = tx.scoped_idem.as_tuple()
                if scope_key in self.idempotency:
                    old_digest, receipt, _ = self.idempotency[scope_key]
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
            receipt = self._commit_internal_locked(tx.writes, None, "transaction", tx.scoped_idem, digest)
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
                         idempotency_scope: IdempotencyScope | None = None,
                         digest: str | None = None) -> dict[str, Any]:
        with self.lock:
            return self._commit_internal_locked(operations, catalog, label, idempotency_scope, digest)

    def _commit_internal_locked(self, operations: dict[str, dict[str, Any] | None],
                         catalog: dict[str, Any] | None, label: str,
                         idempotency_scope: IdempotencyScope | None = None,
                         digest: str | None = None) -> dict[str, Any]:
        self._ensure_open()
        txid, ops_seq = self.next_txid, self.sequence + 1
        idem_wal = idempotency_scope.to_wal_string() if idempotency_scope is not None else None
        payload = {"txid": txid, "operations": operations, "catalog": catalog,
                   "idempotency": idem_wal, "digest": digest}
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
        if idempotency_scope is not None:
            self._record_idempotency(idempotency_scope, digest or "", receipt)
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
                parsed_scope = (IdempotencyScope.from_wal_string(value["idempotency"])
                                if value["idempotency"] is not None else None)
                pending[txid] = (seq, value, parsed_scope, start)
                last_txid = txid
                self.next_txid = max(self.next_txid, txid + 1)
            elif kind == COMMIT:
                if not isinstance(value, dict) or set(value) != {"txid", "ops_sequence"}:
                    raise CorruptStore(f"malformed commit marker at byte {start}")
                txid = value.get("txid")
                if txid not in pending or pending[txid][0] != value.get("ops_sequence"):
                    raise CorruptStore(f"orphan commit marker at byte {start}")
                _, transaction, parsed_scope, _ = pending.pop(txid)
                catalog = transaction.get("catalog")
                if catalog is not None:
                    if (not isinstance(catalog, dict) or type(catalog.get("catalog_version")) is not int
                            or catalog["catalog_version"] != self.catalog_version + 1):
                        raise CorruptStore("catalog version is not contiguous")
                    self._apply_catalog(catalog)
                self._apply(transaction["operations"], seq)
                receipt = {"sequence": seq, "durability": "fsync-completed",
                           "catalog_version": self.catalog_version}
                if parsed_scope is not None:
                    self._record_idempotency(parsed_scope, transaction["digest"], receipt)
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
                faults: FaultInjector | None = None,
                max_idempotency_entries: int = DEFAULT_MAX_IDEMPOTENCY_ENTRIES) -> "CipherDB":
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
            verified = cls(stage, max_idempotency_entries=max_idempotency_entries)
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
            return cls(destination, max_idempotency_entries=max_idempotency_entries)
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
