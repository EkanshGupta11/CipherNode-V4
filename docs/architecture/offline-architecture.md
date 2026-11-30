# Offline and air-gapped architecture

Offline-first remains a product goal. Air-gapped compatibility is unverified and must not be claimed until complete dependency closure and network-disabled acceptance pass for a declared deployment profile.

## Hosted and self-hosted offline profiles

Hosted central platform still needs network for browser access, tenant policy, pairing, central persistence and coordination. Device Node may remain connected to local model/files while the browser session is online. Whether it can continue autonomously through central disconnection is an unresolved synchronization and grant-lifetime decision.

Self-hosted deployment places central platform and integrated CipherDB under organization control. Device Nodes make authenticated outbound connections to that deployment. Air-gapped self-hosting requires all binaries, models, updates, certificates, licenses, browser dependencies and admin tooling to be transferred through controlled offline media. Device Node local inference can remain local; cross-device and central persistence still require the self-hosted server network unless offline queue semantics are approved.

## Offline state and synchronization

No safe offline multi-user write/sync behavior has been approved. Provisional safe design: tenant membership and current policy must be checked online for shared writes; a Device Node may perform local-only inference under an unexpired, narrowly scoped grant; queueing central writes is disabled until conflict, replay, revocation, retention and encryption rules are defined. Offline operation cannot imply eventual consistency or merge behavior without tests. Open decisions are listed in data-flow and PD register.

## Dependency closure

Inventory central platform/runtime, CipherDB and recovery tools, Device Node binaries for Windows/macOS/Linux, browser support matrix, Python/native assets, Ollama runtime, models/tokenizers, parser and media packs, certificates, fonts/codecs, optional GPU stacks, licenses, signing and update process. Heavy GPU/scientific packs remain optional. No silent fetch/phone-home. Verify hash/signature before install and disclose source/license/size.

## Air-gap acceptance gate

For each declared hosted/self-hosted topology and every claimed OS/browser/device profile: install from prepared media into clean environment; block all external egress; enroll two orgs and multiple users/devices; exercise browser login, role/tenant isolation, real local model workflow where topology allows, CipherDB transactions/recovery, files/knowledge/media selected for release, backup/restore, revoke and reboot; inspect network captures; verify no customer data egress; repeat after restart and update procedure. Record full versions, licenses, hardware, topology, logs and gaps. Hosted profile cannot itself be air-gapped unless customer operates the central service inside their isolated network.

## Limitations and trade-offs

Central control plane provides shared authorization and durable records but reduces availability when offline. Longer-lived device grants improve local continuity but increase revocation risk. Bundling models/engines increases storage and supply-chain responsibility. Device-local data and central data have distinct retention and backup policies. No air-gap or broad offline synchronization claim is made.
