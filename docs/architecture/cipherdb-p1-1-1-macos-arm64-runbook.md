# CipherDB P1.1.1 macOS ARM64 test runbook

**Status: NOT RUN.** No Apple Silicon machine is connected to this session. The repository has no existing Actions workflow. `gh auth status` reports an invalid GitHub CLI token and the network request to GitHub was blocked, so the repository's plan-specific hosted runner availability could not be verified. Do not treat a generic macOS or Intel runner label as ARM64 evidence. No workflow is added without verified ARM64 runner availability.

Run on an actual Apple Silicon Mac mini or Mac Studio from a clean checkout of the hardening changes:

```text
sw_vers
uname -m
python3 --version
python3 -c 'import platform,sys; print(platform.platform()); print(platform.machine()); print(sys.version)'
df -h .
python3 -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
python3 -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
python3 -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
python3 -m py_compile prototypes/cipherdb-p1-1/cipherdb.py prototypes/cipherdb-p1-1/bench.py prototypes/cipherdb-p1-1/tests/test_cipherdb.py
python3 prototypes/cipherdb-p1-1/bench.py 500 3
```

Capture the commit hash, exact `sw_vers` output, `uname -m` (`arm64` required), Python version, machine model, memory, filesystem/volume, every command result and benchmark JSON. Confirm the suite exercises `fcntl.flock`, file and directory `fsync`, hard-link snapshot publication, rename restore publication, crash/fault injection and all cross-process tests. Any failure is a stop condition for that run; do not change assertions to make it pass. These commands test process crashes and injected failures, not machine power loss.
