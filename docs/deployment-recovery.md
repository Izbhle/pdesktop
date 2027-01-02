# One-shot first-store deployment recovery

Only the existing signed v0.1.1 application source 43ad6489f9dea1af8dcd4235114b0223cde2dfc4 and prior accepted publication run 53227803096 are eligible. Original signing, source and tag remain unchanged. Actual prior Pages artifact omitted .nojekyll; the recovery independently verifies the three original ZIP hashes and every signed byte, allowing only that packaging correction. It verifies the new upload ZIP and inner tar before deployment. Uses the official GitHub REST Actions artifact ZIP endpoint (GET /repos/{owner}/{repo}/actions/artifacts/{artifact_id}/zip), requires 302 signed HTTPS URL and never forwards the GitHub token, requires the full ZIP SHA-256 before extraction. No rebuild or secret.

After independently reviewed exact main CI, owner Pages settings confirmation and separately assessed recovery control ready pin, Closer may create one fresh exact owner top-level comment on merged PR25 Conversation (ID7441821814). Grammar, no trailing newline:

```text
PDesktop test deployment recovery request v1
Control: <exact merged recovery control SHA>
Head: <exact reviewed recovery PR head SHA>
Review: <exact independent review ID>
Ordinary: <exact control main ordinary run>
Security: <exact control main Security run>
Signed-proof: <exact control main signed-local run>
Release-validation: <exact control main validation run>
PR-Ordinary: <exact reviewed head ordinary run>
PR-Security: <exact reviewed head Security run>
PR-Signed-proof: <exact reviewed head signed-local run>
PR-Release-validation: <exact reviewed head validation run>
Tag: v0.1.1
Source: 43ad6489f9dea1af8dcd4235114b0223cde2dfc4
Tag-object: e960c479c9ec7f96fb1c1c695015622aabfe18e9
Publication-run: 53227803096
Publication-request: 8295465583
Failed-deployment: 9015524792
Pages-artifact: 18436497790
Signed-artifact: 18435589435
Admission-artifact: 18435743887
```

Actual previous deployment history must remain precisely the known failed entry, no live store or conflicting publication. Missing or expired artifact, mismatch or any further attempt stops for assessment. No release/update/production scope. CI proof is read-only and no real deployment is authorized by source alone.

The earlier reviewed control PR24 merged at `73a434a52ca8b03c4112ee4cdb01f48d90995d13` but failed its required legacy main readiness lookup; it was never operationally ready. This corrective control directly extends that exact previous merge, with the original immutable application source unchanged. The historical PR lookup uses the existing scoped read-only token; no validation gate is waived.
