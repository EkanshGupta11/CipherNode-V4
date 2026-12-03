"""Small repeatable baseline; not a target or a comparative benchmark."""
import json
import statistics
import sys
import tempfile
import threading
import time
import tracemalloc
from pathlib import Path

from cipherdb import CipherDB, Field, Schema

N = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
ROOT = Path(tempfile.mkdtemp(prefix="cipherdb-p1-1-bench-"))
DBDIR = ROOT / "db"
schema = Schema("items", {"id": Field("str"), "email": Field("str"),
    "value": Field("int"), "active": Field("bool")}, "id", ("email",))
db = CipherDB(DBDIR); db.register_schema(schema)
session = CipherDB.authenticated_session(db, "bench", "org", "ws", lambda *_: True)
latencies = []
tracemalloc.start()
start = time.perf_counter()
for i in range(N):
    t0 = time.perf_counter()
    tx = session.begin()
    tx.insert("items", {"id": str(i), "email": f"{i}@example.test", "value": i, "active": True})
    tx.commit()
    latencies.append((time.perf_counter() - t0) * 1000)
insert_seconds = time.perf_counter() - start

t0 = time.perf_counter()
for i in range(N): session.begin().get("items", str(i))
read_seconds = time.perf_counter() - t0

update_latencies = []
t0 = time.perf_counter()
for i in range(N):
    physical = session._prefix("items") + json.dumps(str(i), separators=(",", ":"))
    revision = db.rows[physical][1]
    tx = session.begin(); tx.update("items", str(i), revision, {"value": i + 1});
    u0 = time.perf_counter(); tx.commit(); update_latencies.append((time.perf_counter() - u0) * 1000)
update_seconds = time.perf_counter() - t0

concurrent_done = []
def writer(worker, count):
    s = CipherDB.authenticated_session(db, f"w{worker}", "org", "ws", lambda *_: True)
    for j in range(count):
        k = f"c{worker}-{j}"
        tx = s.begin(); tx.insert("items", {"id": k, "email": f"{k}@example.test", "value": j, "active": True}); tx.commit()
    concurrent_done.append(count)
threads = [threading.Thread(target=writer, args=(w, max(1, N // 4))) for w in range(4)]
t0 = time.perf_counter()
for thread in threads: thread.start()
for thread in threads: thread.join()
concurrent_seconds = time.perf_counter() - t0

size = (DBDIR / "cipherdb.wal").stat().st_size
current_mem, peak_mem = tracemalloc.get_traced_memory()
t0 = time.perf_counter(); check = db.check_integrity(); rebuild_seconds = time.perf_counter() - t0
t0 = time.perf_counter(); reopened = CipherDB(DBDIR); startup_seconds = time.perf_counter() - t0
reopened.register_schema(schema)
recover_seconds = startup_seconds
tracemalloc.stop()
def pct(values, p): return sorted(values)[min(len(values)-1, int((len(values)-1)*p))]
print(json.dumps({"rows_initial": N, "insert_ops_per_s": N/insert_seconds,
    "read_ops_per_s": N/read_seconds, "update_ops_per_s": N/update_seconds,
    "transaction_ms_p50": statistics.median(latencies), "transaction_ms_p95": pct(latencies,.95),
    "update_commit_ms_p50": statistics.median(update_latencies), "update_commit_ms_p95": pct(update_latencies,.95),
    "concurrent_clients": 4, "concurrent_writes": sum(concurrent_done),
    "concurrent_ops_per_s": sum(concurrent_done)/concurrent_seconds,
    "journal_bytes": size, "bytes_per_insert_plus_update": size/(2*N),
    "tracemalloc_current_bytes": current_mem, "tracemalloc_peak_bytes": peak_mem,
    "startup_and_recovery_seconds": startup_seconds, "integrity_index_rebuild_seconds": rebuild_seconds,
    "integrity": check, "temp_directory": str(ROOT)}, indent=2))
