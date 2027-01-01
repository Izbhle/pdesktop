# Source security and dependency provenance

Development only; no release or deployment credentials, artifact distribution, or
account access. The ordinary [installed build verification](development.md) is
unchanged and remains required.

## Security CI

The [Security workflow](../.github/workflows/security.yml) runs on exact PR
heads, main pushes and weekly on the default branch. The reusable native job uses
the [supported Ubuntu 26.04 runner](https://github.com/actions/runner-images/issues/14747)
and signed Ubuntu distribution packages (host Qt 6.10 family, exact installed
versions in each log). CodeQL traces a fresh manual C++ build of the application,
navigation library, navigation test and icon renderer. It checks first-party
function extraction from all project's C++ translation units, verifies actual evaluated security query result files and reports
SARIF finding counts/severity (rule descriptors may be absent with zero findings), and waits for GitHub processing. PR
upload uses GitHub's documented
[pull_request exception](https://docs.github.com/en/code-security/reference/code-scanning/workflow-configuration-options)
with contents:read; main/weekly only adds security-events:write. No
checkout credentials persist or CodeQL databases upload. This is host-source
analysis, not analysis of the shipped KDE runtime, Qt or Chromium binaries.
A zero-finding report is not proof of security. Findings require review and
documented remediation or justified disposition; never suppress just to pass.

Dependency review is PR-only and blocks moderate or greater known vulnerable
changes in runtime/development/unknown scopes; review its actual dependency
graph warnings and result. The GitHub Actions Dependabot weekly limit is three
open PRs; review and retain full SHA pins, never auto-merge. Official first-party
pins were resolved from released tags:
[checkout v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1),
[CodeQL v4.39.7](https://github.com/github/codeql-action/releases/tag/v4.39.7),
[dependency review v5.0.1](https://github.com/actions/dependency-review-action/releases/tag/v5.0.1).
CMake, apt, Flatpak and embedded Chromium dependencies are not automatically
covered by GitHub Dependabot/dependency graph. No SBOM claim.

## Runtime provenance and follow-up

The manifest selects the official Flathub x86_64 KDE Platform and SDK 6.12.
Ordinary source-first Flatpak build and install log
[53164099275](https://github.com/Izbhle/pdesktop/actions/runs/53164099275)
at source `61cbd9148c0635589fa90df23d1bad4df12a7971` resolved:
- `runtime/org.kde.Platform/x86_64/6.12` commit `03b61ebf8fe621defc8368c736a75a8f2690f9b9e251080a9e33a39ff4783dd7`
- `runtime/org.kde.Sdk/x86_64/6.12` commit `5cf4fed44bfcc5ee8ad6c23b9668011c8fabf072fe49d15fa3293a5d539220d7`

The first security provenance job [164635608946](https://github.com/Izbhle/pdesktop/actions/runs/53165542166/job/164635608946) resolved the same two commits and measured Qt 6.12.1, WebEngine 6.140.1, Chromium 140.0.7339.264 and merged security level 158.0.8127.89, SDK CMake 4.4.5. The ordinary build used Flatpak 1.14.6 and SDK GNU C++ 16.2.0; it tested the actual
installed permissions, renderer isolation and all three services, not native
physical Plasma/GPU or logged-in accounts. Runtime refs roll forward; each
Security provenance log records exact checkout, fresh isolated official signed remote metadata and
exact installed origin/ref/commit matches, support status, SDK CMake/Ninja/compiler, Qt/WebEngine and
Chromium/merged security level via a version-only SDK probe. Compare actual
ordinary installed build log's refs with that receipt; if they differ, do not
infer that the probe describes the other runtime. No EOL status is accepted.

Before a release, and when weekly scans or maintenance indicate a change, review
the resolved versions against [runtime support](https://docs.flatpak.org/en/latest/available-runtimes.html),
[Qt advisories](https://www.qt.io/security-advisories) and
[WebEngine/Chromium version mapping](https://wiki.qt.io/QtWebEngine/ChromiumVersions).
Qt WebEngine versions can differ from Qt versions; use the actual merged
Chromium security level and applicable vendor advisories, including backports.
Track specific unresolved affected dependencies in the repository work ledger;
rebuild and rerun installed permissions and renderer tests on updates. A signed
upstream runtime and lack of EOL metadata do not establish absence of
vulnerabilities. No repository admin configuration or branch-rule enforcement
is inferred from an ordinary workflow success.
