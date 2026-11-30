# Offline and air-gapped architecture

Offline-first is a design target; air-gapped compatibility is **unverified and must not be claimed** until the release artifact passes the stated test.

## Modes

- **Connected provisioning:** user may explicitly download installers, models, parser assets and optional engines from configured sources. Show source, version, checksum, license and storage requirement.
- **Offline operation:** runtime uses only installed assets and local database/storage. Network is not required for core conversations, local models, local files and available local capabilities.
- **Air-gapped deployment:** provisioning occurs through a controlled signed bundle/media process; machine has no route to public networks. This requires dependency closure, license review, update/revocation procedure and target-specific test evidence.

## Dependency closure

Release manifest must enumerate Tauri/WebView assumptions, Rust/Node build outputs, Python wheels, PostgreSQL and pgvector binaries, Ollama installer/runtime, model weights/tokenizers, embedding/speech/image assets, PDF/parser dependencies, fonts/codecs, GPU libraries and licenses. Optional heavyweight PyTorch/scientific packages are separate capability packs; core startup must not import them. Provide offline install and integrity verification without reaching registries. Do not silently fetch missing models or phone home.

## Runtime behavior

Provider registry starts with local adapters only. External adapters are absent/disabled until explicitly configured. Health state differentiates unavailable runtime, missing model, unsupported capability and blocked network. User can inspect downloads and initiate updates. Local model discovery may query configured Ollama endpoint; operation must remain useful if Ollama is stopped, with clear capability state.

## Acceptance gate for an air-gap claim

On every declared OS/CPU profile (and GPU profile separately): install from prepared media into clean machine; disconnect or firewall all external traffic; verify checksums; start app/database/runtime; exercise chat, thread persistence, supported image/voice, ingestion, retrieval, backup/restore and selected execution paths; capture denied egress; verify no customer-data egress; reboot and repeat. Record versions, hardware, logs, test results, known gaps and license manifest. A feature unavailable without download should be marked unavailable, not simulated.

## Trade-offs and limits

Bundled weights and engines increase installer size and complicate license/security updates. Prefer user-selected local assets and capability packs. Local inference is not equivalent across devices: capability, speed and memory depend on model and hardware. Network-disabled test is necessary but not sufficient for secure air-gapping; deployment network topology and update custody also matter.
