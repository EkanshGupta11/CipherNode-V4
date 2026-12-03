# CipherDB P1.1 prototype

**Experimental and disposable. Not production software, not integrated into CipherNode, and not a supported database format.** This folder contains the isolated engineering proof required by P1.1. It owns its append-only journal and uses no third-party database.

From the repository root, run:

```text
python -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
python prototypes/cipherdb-p1-1/bench.py 500
```

The test suite uses temporary directories and subprocess crash injection. The benchmark also writes only to a temporary directory and prints its path. It is a microbenchmark, not a performance target. See `docs/architecture/cipherdb-p1-1-engine-design.md` for the proposal and `docs/architecture/cipherdb-p1-1-test-report.md` for executed evidence and gaps.
