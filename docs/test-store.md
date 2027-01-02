# First PDesktop secured test store source

Version 0.1.1 is the planned first published development test version. The immutable 0.1.0 tag remains unchanged after its secret-free build failed before signing; it was never published. The expected GitHub Pages project URL is
`https://izbhle.github.io/pdesktop/` (not activated or verified live). The
existing development app ref is `app/io.github.izbhle.pdesktop.Dev/x86_64/test`.
No official Flathub catalog submission, production deployment, or runtime
mirroring. The genuine Mail, Calendar and Lumo baseline remains unchanged.

## Source activation and authority boundary

The first-store trust configuration pins the actual owner public-only
certificate and full primary/signing-subkey fingerprints. The owner attested
direct configuration of the GitHub Pages Actions source and selected-main-only
signing and Pages environments, with protected-subkey and passphrase secrets.
The source cannot independently inspect those settings or secret values; no
credential handling or publication occurs in source-validation CI. Owner
settings must actually permit the protected isolated signer and deployment jobs.

The exact activation review and subsequent separate assessed ready registry
are required before any operational request. The workflow accepts only an
owner-created exact merged activation PR Conversation trigger; no tag/push/PR
executable-context release trigger. The read-only source-validation workflow
executes deterministic rejection tests on PR/main and verifies complete initial
absence just on the exact activation PR and merge, with contents:read and
deployments:read only. It checks eight exact HTTPS 404 paths and empty
deployment history without signing or mutation.

Owner-supplied public cert SHA-256:
`b63670fa33773399f412c4cf67ba959e8db268528d4757a36b43844cf8d6e5bf`.
RSA3072 primary (certification-only, two-year validity from creation):
`61F60A6E95915ED10A9650EF2B2125B4B8495028`.
RSA3072 signing-only subkey (one-year validity from creation):
`F0E8E343C278D1BD69DED7A8B18A082D09238292`.
Actual public-only packet shape, self/binding signatures and current expiry
are checked. No fake or reusable proof key.

Source activation is not a tag or deployment. Actual tag creation is distinct
from deployment and must never move/overwrite a tag. Use one immutable
regular version tag. The first store accepts only a verified absent receipt
and exactly v0.1.1 with the verified prior failed pre-signing attempt; it refuses an existing store, even with a valid prior receipt,
until a separately assessed retention/update publication path is prepared.

## Future request and proof

A canonical unedited owner-authored top-level comment on the specifically pinned, merged activation PR #23 Conversation (REST issue ID 7439711408) supplies the exact grammar (one line per field, without a
trailing newline):

```text
PDesktop test tag request v1
Tag: v0.1.1
Source: <exact merged source SHA>
PR: <source pull request number>
Review: <exact independent review anchor ID>
Head: <exact reviewed PR head SHA>
Ordinary: <exact main Verify development baseline run ID>
Security: <exact main Security run ID>
Signed-proof: <exact main Signed local Flatpak proof run ID>
Release-validation: <exact main Test-store source validation run ID>
PR-Ordinary: <exact reviewed-head PR Verify development baseline run ID>
PR-Security: <exact reviewed-head PR Security run ID>
PR-Signed-proof: <exact reviewed-head PR Signed local Flatpak proof run ID>
PR-Release-validation: <exact reviewed-head PR Test-store source validation run ID>
Prior-receipt: none
```

The source review anchor must be exactly the following two lines (the actual independent Reviewer verdict is separately confirmed):

```text
PDesktop independent verdict: APPROVE
Head: <exact reviewed PR head SHA>
```

The separate later publication request begins `PDesktop test publication request v1`, repeats all exact evidence, and adds `Tag-request: <tag-only comment ID>` and `Tag-run: <successful tag-only run ID>`. The tag-only workflow uses only contents:write for creating one immutable annotated ref after independent read-only admission. No sign/publish jobs on that workflow. Publication checks exact tag annotation, tag-only actual successful mutation job and prior owner request. A created Conversation event uses its exact comment ID and corroborates server-side immutable body/actor/parent. Admission verifies owner/repository
numeric identity and parent/author, grammar, unedited chronology, immutable annotated tag
resolution, exact reviewed merge and tree, independent review anchor, four
successful exact reviewed-head PR CI runs predating merge and four exact main CI runs predating request, selected source equal to the exact current independently reviewed control main and app version. A fresh exact owner-created Conversation first-attempt workflow run with matching owner ID, workflow path, control SHA and request-specific title is required; any duplicate request run is refused.
The coordinator verifies independent Reviewer evidence and actual applicable
authority; a GitHub COMMENT alone does not establish a separate human reviewer.
Request, tag, source and signed prior receipt are revalidated before publish,
with a shared serialized release concurrency group only for the corresponding owner/PR/operation prefilter; unrelated comments and the nonmatching workflow use unique run groups and stale/replay/duplicate
rejection. A missing/nonverified prior state is not accepted except verified
404 on the receipt/signature, root, descriptors, public cert and repository metadata plus no Pages deployment history and independently assessed initial absence.

## Future separate jobs

1. Secret-free build: exact source, official signed Flathub runtime/SDK refs
   and commits, build once and immutable app commit/payload receipt. Separate
   digest-verified regular-file transfer, no runtime mirroring.
2. Signing-only, trusted control checkout: protected signing-only subkey
   imported into isolated GnuPG home, exact primary/subkey fingerprints and
   unavailable primary verified, agent passphrase via stdin, no candidate
   execution. Owner creates the cert-only primary and protected signing subkey
   locally. Owner retains primary and supplies only public cert/fingerprints;
   in the separately authorized setup owner uploads armored protected subkey
   to `PDESKTOP_TEST_SIGNING_SUBKEY` and passphrase separately to
   `PDESKTOP_TEST_SIGNING_PASSPHRASE` in `pdesktop-test-signing`.
   No private material in chat, logs, repo, artifacts or served tree.
   Sign exact existing app commit (detached, no rebuild), signed summary/index
   and signed release receipt. Delete temp keyring/agent.
3. Secret-free test: exact signed archive, pinned receipt signature, complete
   regular-file digests, descriptors, verified local HTTP install with
   independent expected public key, app commit/runtime/payload, actual independent wrong-signer/tampered metadata refusal, installed
   permissions, renderer and every existing fixture and three-service smoke.
   Transfer only the unchanged accepted tree to the later Pages job.
4. Read-only revalidation then separately authorized Pages deploy job with
   scoped pages:write/id-token:write, no signing secret, no rebuild. Live
   HTTPS verification compares signed receipt/signature and every exact
   accepted path's size/digest. No automatic production promotion or bypass.
   An actual failure is not acceptance, and rollback/revocation require
   separately assessed authority.

All staged release actions are pinned to full official upstream tag commits,
including checkout v7.0.1, upload-artifact v7.0.2, download-artifact v8.0.2,
upload-pages-artifact v5.0.1 and deploy-pages v5.0.1. Source validation is
contents:read, no private secret. The first-store size bound is 100 MB,
conservative relative to GitHub Pages documented 1 GB published site,
100 GB soft monthly bandwidth, and 10 minute deployment timeout.
Static layout `.nojekyll`, `pdesktop-test.flatpakrepo`,
`pdesktop-test.flatpakref`, `pdesktop-test-public.asc`, `repo/`, payload/receipt/signature. Served OpenPGP certificate over HTTPS is separately compared to the owner-pinned fingerprint and exact public cert; it is not the HTTPS transport TLS certificate. A test-only Closer terminal route must never be treated as a production baseline. Tag-only connector feasibility and activation are separately assessed. The
actual local proof #16 measured sub-megabyte repository and real delta fetch;
its ephemeral keys never become real trust. Real updated-version retention
must include exact previous signed objects, bounded history/prune/delta
evidence and a tested rejected-update/rollback path. No symlinks/hardlinks
or private files, no rebuild after acceptance. See [local signed proof](signed-local.md)
and [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits).

This source-stage work does not establish actual GitHub Pages availability,
durable signing secret setup, real Plasma/Discover, owner-device/login/SSO,
real notification delivery, Lumo conversation or attachments.
