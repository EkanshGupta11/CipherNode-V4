"""Repeatable small P1.1.1 baseline; not a performance target."""
from __future__ import annotations

import json
import math
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
from pathlib import Path

from cipherdb import CipherDB, Field, Schema

N = int(sys.argv[1]) if len(sys.argv) > 1 else 500
RUNS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
if N < 20 or RUNS < 1:
    raise SystemExit("usage: bench.py [records>=20] [runs>=1]")


def percentile(values: list[float], q: float) -> float:
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)]


def run_once(run_number: int) -> dict[str, float | int | str]:
    with tempfile.TemporaryDirectory(prefix=f"cipherdb-p1-1-1-{run_number}-") as temp:
        root = Path(temp)
        directory = root / "db"
        schema = Schema("items", {"id": Field("str"), "email": Field("str"),
            "value": Field("int"), "active": Field("bool")}, "id", ("email",))
        db = CipherDB(directory)
        db.register_schema(schema)
        session = CipherDB.authenticated_session(db, "bench", "org", "ws", lambda *_: True)
        tracemalloc.start()

        insert_latencies: list[float] = []
        start = time.perf_counter()
        for i in range(N):
            tick = time.perf_counter()
            tx = session.begin()
            tx.insert("items", {"id": str(i), "email": f"{i}@example.test", "value": i, "active": True})
            tx.commit()
            insert_latencies.append((time.perf_counter() - tick) * 1000)
        insert_seconds = time.perf_counter() - start

        start = time.perf_counter()
        for i in range(N):
            session.begin().get("items", str(i))
        read_seconds = time.perf_counter() - start

        start = time.perf_counter()
        update_latencies: list[float] = []
        for i in range(N):
            key = session._prefix("items") + json.dumps(str(i))
            tx = session.begin()
            tx.update("items", str(i), db.rows[key][1], {"value": i + 1})
            tick = time.perf_counter()
            tx.commit()
            update_latencies.append((time.perf_counter() - tick) * 1000)
        update_seconds = time.perf_counter() - start

        concurrent_counts: list[int] = []
        def writer(worker: int, count: int) -> None:
            client = CipherDB.authenticated_session(db, f"worker-{worker}", "org", "ws", lambda *_: True)
            for j in range(count):
                key = f"c{worker}-{j}"
                tx = client.begin()
                tx.insert("items", {"id": key, "email": f"{key}@example.test", "value": j, "active": False})
                tx.commit()
            concurrent_counts.append(count)
        count_per_worker = max(1, N // 4)
        threads = [threading.Thread(target=writer, args=(worker, count_per_worker)) for worker in range(4)]
        start = time.perf_counter()
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        thread_seconds = time.perf_counter() - start

        contention_code = ("import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
            "from cipherdb import *;\ntry: CipherDB(Path(sys.argv[2]))\n"
            "except DatabaseBusy: print('BUSY')\nelse: print('UNEXPECTED')")
        tick = time.perf_counter()
        contention = subprocess.run([sys.executable, "-c", contention_code,
            str(Path(__file__).resolve().parent), str(directory)], capture_output=True, text=True, timeout=20)
        exclusion_ms = (time.perf_counter() - tick) * 1000
        if contention.returncode != 0 or contention.stdout.strip() != "BUSY":
            raise RuntimeError(f"cross-process exclusion probe failed: {contention.stdout} {contention.stderr}")

        schema_v2 = Schema("items", {**schema.fields, "tier": Field("str")},
            "id", schema.unique, version=2)
        tick = time.perf_counter()
        db.migrate_schema(schema_v2, f"bench-migration-{run_number}", {"tier": "base"})
        migration_seconds = time.perf_counter() - tick

        tick = time.perf_counter()
        db.rebuild_indexes()
        rebuild_seconds = time.perf_counter() - tick
        integrity = db.check_integrity()

        journal_size = (directory / "cipherdb.wal").stat().st_size
        tick = time.perf_counter()
        snapshot_path = root / "backup.cdbsnap"
        db.snapshot(snapshot_path)
        snapshot_seconds = time.perf_counter() - tick
        db.close()

        tick = time.perf_counter()
        reopened = CipherDB(directory)
        startup_replay_seconds = time.perf_counter() - tick
        if reopened.catalog_version != 2 or not reopened.check_integrity()["ok"]:
            raise RuntimeError("reopen/catalog/integrity verification failed")
        reopened.close()

        tick = time.perf_counter()
        restored = CipherDB.restore(snapshot_path, root / "restored")
        restore_seconds = time.perf_counter() - tick
        if restored.catalog_version != 2 or not restored.check_integrity()["ok"]:
            raise RuntimeError("restored catalog/index verification failed")
        restored.close()

        current_mem, peak_mem = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        logical_record_changes = N * 2 + sum(concurrent_counts) + N + sum(concurrent_counts)
        return {
            "insert_ops_per_second": N / insert_seconds,
            "primary_read_ops_per_second": N / read_seconds,
            "update_ops_per_second": N / update_seconds,
            "thread_writes_per_second": sum(concurrent_counts) / thread_seconds,
            "cross_process_exclusion_probe_ms": exclusion_ms,
            "cross_process_second_writer_rejected": 1,
            "insert_tx_p50_ms": statistics.median(insert_latencies),
            "insert_tx_p95_ms": percentile(insert_latencies, .95),
            "update_commit_p50_ms": statistics.median(update_latencies),
            "update_commit_p95_ms": percentile(update_latencies, .95),
            "startup_catalog_load_and_replay_seconds": startup_replay_seconds,
            "migration_seconds": migration_seconds,
            "index_rebuild_seconds": rebuild_seconds,
            "snapshot_seconds": snapshot_seconds,
            "restore_seconds": restore_seconds,
            "journal_bytes": journal_size,
            "approx_bytes_per_record_change": journal_size / logical_record_changes,
            "tracemalloc_current_bytes": current_mem,
            "tracemalloc_peak_bytes": peak_mem,
            "records_after_restore": integrity["records"],
        }


samples = [run_once(i) for i in range(RUNS)]
summary = {}
for name in samples[0]:
    values = [sample[name] for sample in samples]
    summary[name] = ({"median": statistics.median(values), "min": min(values), "max": max(values)}
                     if isinstance(values[0], (int, float)) else values[0])
print(json.dumps({"records_per_run": N, "runs": RUNS,
    "summary_median_and_spread": summary}, indent=2))
