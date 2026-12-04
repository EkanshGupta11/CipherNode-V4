# CipherDB P1.1.1 macOS ARM64 and Linux test runbook

**Status: NOT RUN.** No Apple Silicon machine is connected to this session. The repository has no existing Actions workflow. `gh auth status` reports an invalid GitHub CLI token and the network request to GitHub was blocked, so the repository's plan-specific hosted runner availability could not be verified. Do not treat a generic macOS or Intel runner label as ARM64 evidence. No workflow is added without verified ARM64 runner availability.

Run on an actual Apple Silicon Mac mini/Mac Studio and on each intended Linux server architecture from clean checkouts. A Linux run does not establish macOS ARM64 compatibility and vice versa. On macOS, `uname -m` must report `arm64`; record whether the shell runs natively or under translation. On Linux, record distribution/kernel and `uname -m`.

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

For Linux, replace `sw_vers` with `cat /etc/os-release` and use the same `uname`, Python, filesystem, suite, compile and benchmark commands. On macOS/Linux also run a deployment smoke test only after the headless host exists; P1.1.2 has no service executable to install yet.

Capture the commit hash, OS release/version, `uname -m`, Python version, machine model, memory, filesystem/volume, every command result and benchmark JSON. Confirm the suite exercises the OS lock path, file/directory `fsync` where supported, hard-link snapshot publication, no-replace restore publication, crash/fault injection and cross-process tests. Any failure is a stop condition for that run; do not change assertions to make it pass. These commands test process crashes and injected failures, not machine power loss.
