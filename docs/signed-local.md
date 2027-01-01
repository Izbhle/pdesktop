# Disposable signed local Flatpak proof

The `Signed local Flatpak proof` CI is internal and development-only. It uses
a disposable, non-root shared-runner environment, exact source revision,
official signed Flathub KDE 6.12 platform/SDK, and a single finalized app
payload. It never uploads artifacts or configures GitHub Pages. Do not install
the proof repo on a real machine or trust its ephemeral signing fingerprint.

The provisional app ID `io.github.izbhle.pdesktop.Dev`, x86_64 branch `test`,
minimal independent icon/desktop/AppStream metadata and permissions are not a
public release. The proof exports and signs a prior commit, copies the exact
payload into a distinct signed candidate commit, and exercises actual same-ref
HTTP installation/update with separate clean temporary remote/keyring/cache
roots. This tests update transport, not new behavior from identical bytes. The
full installed fixture and genuine unauthenticated Mail/Calendar/Lumo smoke is
the existing ordinary regression harness, called without rebuilding in a fresh D-Bus session inheriting the exact isolated client installation and profile paths. Each real app launch has a bounded host timeout. A separate
fixture write/read across update verifies persistence without real account data.

The proof uses an offline ephemeral cert-only primary and protected
signing-only RSA subkey, imports only the protected signing subkey into an
isolated GnuPG home, primes its agent through stdin, and signs app commits and
summary with the official Flatpak commands. Separate wrong-key, unsigned
commit, altered legacy plus indexed summary with mismatched signatures and corrupted required commit tests must fail, including
a rejected update retaining the verified previous commit. The corrupt commit may be refused even by remote-info; the test separately checks signed summary advertisement, actual update request/refusal, and unchanged installed bytes. No private-key data
or passphrase appears in the served tree, logs, artifacts or enduring storage.

The first real test-store release requires separate owner-approved setup: owner
generates a dedicated key locally, retains the offline primary and supplies
only the public key/full fingerprint to the workflow repository. The protected
signing-subkey export and separate passphrase are placed by the owner directly
into scoped GitHub CI Secrets, not sent in chat. Sign and test the exact
exported commit and publish the same bytes only after acceptance; never rebuild
after acceptance. No durable key is generated here and the local proof is not
a deploy script.

## Static Pages suitability

The local tree mirrors a potential static layout: `.nojekyll`, a signed
`repo/` in archive-z2 format (objects, refs, summary and summary.sig and
optional deltas), `proof.flatpakref` and `proof.flatpakrepo`. The real
descriptor URLs and pinned owner public key would change only at the separately
authorized release setup. Official Flathub supplies runtime/SDK; do not mirror
them. No collection ID is deployed, so the proof demands both commit and
summary signatures. The CI prints actual full tree bytes/file count, maximum
file size, compressed archive size, size before/after static delta generation
and prior/current same-payload retention. From-empty deltas add hosting bytes
but may reduce requests; incremental deltas can improve real updates. This
same-payload proof underestimates future distinct-version retention: budget
conservatively at least the sum of each retained full payload plus measured
delta/summary overhead, keep a tested bounded retention policy, and check
actual current published size before each deployment. GitHub Pages limits
published sites to 1 GB, soft bandwidth 100 GB/month, and deployment time 10
minutes ([official limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)).
Require no symlinks or private material, complete signed repo objects/summary,
and verified live HTTPS serving after a separately authorized deployment.
No actual Pages availability, real Plasma, SSO, notification delivery, Lumo
conversation, attachment/download workflow or production readiness is claimed.
