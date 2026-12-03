# CipherDB P1.1 / P1.1.1 prototype

**Experimental and disposable. Not production software, not integrated into CipherNode, and not a supported database format.** This isolated prototype owns its append-only journal and uses no third-party database. P1.1.1 writes physical format version 2; P1.1 format version 1 is rejected with an explicit message and is not silently reinterpreted.

From the repository root, run:

```text
python -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
python -m py_compile prototypes/cipherdb-p1-1/cipherdb.py prototypes/cipherdb-p1-1/bench.py prototypes/cipherdb-p1-1/tests/test_cipherdb.py
python prototypes/cipherdb-p1-1/bench.py 500 3
```

Schemas/catalog and additive migrations are durable WAL transactions. A single process owns a database directory via an OS lock; a second writer fails fast. Equality queries use conservative tenant/table epoch validation to detect phantoms. Snapshots use one checksummed envelope and fresh-destination restore. Tests use isolated temporary directories, deterministic fault injection and subprocess termination; these are not machine power-loss tests. The benchmark runs the requested number of independent temporary-database samples and reports median/min/max; it is a synthetic baseline, not a target. See `docs/architecture/cipherdb-p1-1-1-hardening-design.md` and `docs/architecture/cipherdb-p1-1-1-test-report.md` for the contract, evidence and limitations.
