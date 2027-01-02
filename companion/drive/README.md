# Drive companion readiness (development only)

This distinct Flatpak fixture is not a distributable companion or a real Proton client. It cannot authenticate to Proton or serve real files through its gateway. The current Mail/Calendar/Lumo signed store and its build/release configuration are unchanged.

## Dependencies and provenance

- Official Proton Drive CLI 0.9.0 x86-64 binary: [download and SHA-512](https://proton.me/download/drive/cli/index.html), pinned in run.sh. It is installed only into a disposable CI fixture; help commands run with network unshared, never login or real filesystem operations. Verify the installed byte digest, not only the downloaded archive.
- Independent public source inspection: [Proton SDK snapshot 3b26083d5e174956e3ea5936c6d601513caa3162](https://github.com/ProtonDriveApps/sdk/tree/3b26083d5e174956e3ea5936c6d601513caa3162), [MIT source license](https://github.com/ProtonDriveApps/sdk/blob/3b26083d5e174956e3ea5936c6d601513caa3162/LICENSE.md), copyright Proton AG 2025–2026; its CLI uses Bun.secrets get/set/delete. No independently verified release mapping from that source snapshot to the 0.9.0 binary, reproducible build or full bundled dependency/license audit yet. These remain pre-distribution gates. Upstream SDK is not currently supported for commercial or production third-party integration; service use is distinct from source license. No direct SDK integration or private API calls.
- Bun 1.4.5 x86-64 binary: upstream [release asset digest](https://github.com/oven-sh/bun/releases/expanded_assets/bun-v1.4.5), pinned in run.sh; same documented storage API. The fixture uses an unrelated synthetic service/name and input over stdin, never the official CLI credential slot. Freedesktop Platform/SDK 25.08; actual runtime commit and host tool package versions recorded by CI.

## Capability matrix (readiness only)

| Operation | Backend contract | Local outcome |
|---|---|---|
| Browse/list | Official `filesystem list --json`, verified fixture command shape | Read-only synthetic DAV PROPFIND depth 0/1 |
| Metadata | Official `filesystem info --json`, current claimed revision size (not encrypted storage total) | Synthetic list/stat/HEAD, unknown or invalid fields rejected |
| Read/download | Official `filesystem download PATH LOCALFOLDER --json` | Synthetic CLI-shaped single file to private temporary directory; byte/hash/revision/summary verification before GET, range only from fully validated bytes |
| Docs/Sheets, malformed names, ambiguous duplicates | Downloads may skip Docs/Sheets; identity via UID | Unsupported synthetic cases fail closed, no false listing or invented size |
| Upload/write/move/delete/lock/sync/offline | No joint safe real account/KIO proof | Disabled; no local offline cache or secondary encryption |

Official [CLI paths](https://developer.proton.me/drive-cli/reference/paths), [JSON output](https://developer.proton.me/drive-cli/guides/scripting), [download semantics](https://developer.proton.me/drive-cli/reference/filesystem-download). The fixture uses a deliberately conservative synthetic schema and fixed fake executable, not an actual official CLI data adapter. Real revision identity and field compatibility remain unverified.

## Authentication and threat model

Official [browser login](https://developer.proton.me/drive-cli/reference/auth-login) creates a distinct CLI-managed session; no documented supported web-session/token transfer or selectable read-only scopes found. Do not copy browser cookies, access/refresh tokens, keys or session data. The owner must use the official browser login later, after storage and gateway safety gates. [Logout](https://developer.proton.me/drive-cli/reference/auth-logout) clears CLI credentials/cache; own future cache and gateway must also be stopped/cleaned. No real login, owner account, token or network account operations in this fixture.

Synthetic storage probe uses the exact Bun.secrets API documented by upstream, under separate installed Flatpak IDs, no direct host secret-service permission or plaintext fallback. It must either report verified persistence/isolation/deletion/denial or concretely report storage unavailable; actual CLI session persistence and physical KDE Secret Portal still need separate acceptance. No custom secondary file encryption; normal OS/app-private cache protections only, future explicit offline retention/deletion policy.

The loopback-only gateway reproduces #10 for synthetic data with fixed file limits, serial request processing, ephemeral independent authentication via stdin, no request logging/query/userinfo/output credentials, stopped endpoint revocation. Local HTTP synthetic success is not a production security proof: real data requires separate trusted local authentication/transport threat assessment, no LAN binding, explicit owner opt-in, no global plaintext erasure promise (KIOFuse and host viewers can cache opened data). No POSIX mount or actual Dolphin GUI/physical Plasma claim.

Run the fixture only on a disposable GitHub runner using the independent readiness workflow. No release, signing, public artifact or store publication.

Headless portal follow-up: private Weston Wayland display is activated before the GNOME portal frontend, with explicit desktop-specific Secret backend selection. Interface availability and actual Bun secret operation results are distinct; a frontend/backend or API failure remains a blocker, not credential readiness. Physical KDE/KWallet and real CLI login remain unverified.

Independent libsecret public API control uses a distinct synthetic service/name, exact installed Flatpak and equivalent stdin/deny/isolation/delete checks. If this succeeds but Bun is blocked, the result narrows the issue to Bun's call path rather than demonstrating a general portal failure. No credential migration or custom credential-store workaround is implemented.

Observed PR32 initial libsecret control stored and retrieved the synthetic secret across processes and a different app ID could not retrieve it, but a talk-name override did not produce the expected exact denial; frontend/backend textual introspection also reported unavailable. This is not a storage-readiness pass or proof of selected backend. Follow-up observes the override result rather than treating it as equivalent to a missing portal, explicitly tests a fresh synthetic child with an unreachable session-bus address, probes frontend version from the actual sandbox, and checks only public direct Secret Service peer ping (no secret access). No real login or credential fallback.
