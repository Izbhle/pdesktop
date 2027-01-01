#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Future signing-only job. Never execute the candidate or expose private data.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
umask 077
export LC_ALL=C
test "${GITHUB_ACTIONS:-}" = true
test "${GITHUB_EVENT_NAME:-}" = issue_comment
python3 - <<'PY'
import sys,json
sys.path.insert(0,"release")
from test_store_gate import require_enabled
require_enabled(json.load(open("release/test-store-trust.json")))
PY
test "$(git rev-parse HEAD)" = "$CONTROL_SHA"
tmp="$(mktemp -d)"
export GNUPGHOME="$tmp/keyring"
mkdir -m 700 "$GNUPGHOME"
cleanup() { gpgconf --kill all || true; rm -rf "$tmp"; }
trap cleanup EXIT
python3 release/test_store_artifact.py extract "$TRANSFER_ARCHIVE" "$tmp/input" "$TRANSFER_DIGEST" >/dev/null
python3 - "$tmp/input/build.json" "$ADMISSION_RECEIPT" <<'PY'
import json,sys
from pathlib import Path
build,admitted=[json.loads(Path(p).read_text()) for p in sys.argv[1:]]
assert build["source"]==admitted["source"]
assert admitted["prior"]=="none"
PY
cert=release/pdesktop-test-public.asc
primary="$(python3 -c 'import json;print(json.load(open("release/test-store-trust.json"))["primary_fingerprint"])')"
subkey="$(python3 -c 'import json;print(json.load(open("release/test-store-trust.json"))["signing_subkey_fingerprint"])')"
# Check public-only cert and full fingerprints before using the protected
# secret, which is available only in the separately scoped future job.
python3 release/test_store_public.py
: "${PDESKTOP_TEST_SIGNING_SUBKEY:?missing signing subkey}" "${PDESKTOP_TEST_SIGNING_PASSPHRASE:?missing passphrase}"
printf '%s\n' "$PDESKTOP_TEST_SIGNING_SUBKEY" >"$tmp/subkey.asc"
grep -q '^-----BEGIN PGP PRIVATE KEY BLOCK-----$' "$tmp/subkey.asc"
# Require a protected secret-subkey packet; do not print packet contents.
gpg --batch --list-packets "$tmp/subkey.asc" >"$tmp/packets" 2>/dev/null
python3 - "$tmp/packets" <<'PY'
import re,sys
text=open(sys.argv[1]).read()
blocks=re.split(r"(?m)^(?=:[a-z ]+ packet:)",text)
primary=[b for b in blocks if b.startswith(":secret key packet:")]
sub=[b for b in blocks if b.startswith(":secret sub key packet:")]
assert len(primary)==len(sub)==1
assert "gnu-dummy" in primary[0].lower()
assert re.search(r"iter\+salt S2K|protect count|protected",sub[0],re.I) and "gnu-dummy" not in sub[0].lower()
PY
rm "$tmp/packets"
printf 'allow-preset-passphrase\n' >"$GNUPGHOME/gpg-agent.conf"
gpg --batch --pinentry-mode loopback --passphrase-fd 3 --import "$tmp/subkey.asc" 3<<<"$PDESKTOP_TEST_SIGNING_PASSPHRASE"
rm "$tmp/subkey.asc"
gpg --batch --with-colons --with-keygrip --list-secret-keys >"$tmp/keys"
python3 - "$tmp/keys" "$primary" "$subkey" <<'PY'
import sys
rows=[line.split(":") for line in open(sys.argv[1]).read().splitlines()]
sec=[r for r in rows if r[0]=="sec"]
ssb=[r for r in rows if r[0]=="ssb"]
fpr=[r[9] for r in rows if r[0]=="fpr"]
assert len(sec)==len(ssb)==1 and sec[0][14]=="#" and ssb[0][14]=="+"
assert fpr==sys.argv[2:]
PY
grip="$(awk -F: '$1=="ssb"{subkey=1} $1=="grp"&&subkey{print $10;subkey=0}' "$tmp/keys")"
[[ "$grip" =~ ^[0-9A-F]{40}$ ]]
gpgconf --launch gpg-agent
preset="$(gpgconf --list-dirs libexecdir)/gpg-preset-passphrase"
test -x "$preset"
"$preset" --preset "$grip" <<<"$PDESKTOP_TEST_SIGNING_PASSPHRASE"
unset PDESKTOP_TEST_SIGNING_SUBKEY PDESKTOP_TEST_SIGNING_PASSPHRASE
rm "$tmp/keys"
# Only public trust leaves this process, no candidate execution.
gpg --batch --dearmor <"$cert" >"$tmp/public.gpg"
app=io.github.izbhle.pdesktop.Dev
ref="app/$app/x86_64/test"
commit="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' "$tmp/input/build.json")"
test "$(python3 release/test_store_artifact.py validate-transfer "$tmp/input")" = "$commit"
python3 release/test_store_artifact.py restore-local-repo-dirs "$tmp/input/repo"
ostree --repo="$tmp/input/repo" fsck
ostree --repo="$tmp/input/repo" prune --refs-only --no-prune >"$tmp/prune.log"
grep -E 'No unreachable objects|Unreachable objects: 0' "$tmp/prune.log"
test "$(ostree --repo="$tmp/input/repo" rev-parse "$ref")" = "$commit"
while read -r r; do case "$r" in "$ref"|appstream/x86_64|appstream2/x86_64) ;; *) echo "Unexpected unsigned artifact ref"; exit 1 ;; esac; done < <(ostree --repo="$tmp/input/repo" refs)
# Detached signature does not change the immutable app commit.
flatpak build-sign --gpg-sign="$primary" --gpg-homedir="$GNUPGHOME" "$tmp/input/repo" "$app" test
flatpak build-update-repo --generate-static-deltas --static-delta-jobs=2 --gpg-sign="$primary" --gpg-homedir="$GNUPGHOME" "$tmp/input/repo"
test "$(ostree --repo="$tmp/input/repo" rev-parse "$ref")" = "$commit"
test -s "$tmp/input/repo/summary.sig" && test -s "$tmp/input/repo/summary.idx"
idx="$(sha256sum "$tmp/input/repo/summary.idx"|cut -d' ' -f1)"
test -s "$tmp/input/repo/summaries/$idx.idx.sig"
mkdir "$tmp/site"
cp -a --no-preserve=links "$tmp/input/repo" "$tmp/site/repo"
python3 release/test_store_artifact.py normalize-local-repo "$tmp/site/repo"
cp "$tmp/input/payload.json" "$tmp/site/payload.json"
cp "$cert" "$tmp/site/pdesktop-test-public.asc"
touch "$tmp/site/.nojekyll"
url=https://izbhle.github.io/pdesktop/repo/
key="$(base64 -w0 "$tmp/public.gpg")"
cat >"$tmp/site/pdesktop-test.flatpakrepo" <<EOF
[Flatpak Repo]
Version=1
Title=PDesktop test (independent)
Url=$url
DefaultBranch=test
GPGKey=$key
EOF
cat >"$tmp/site/pdesktop-test.flatpakref" <<EOF
[Flatpak Ref]
Version=1
Title=PDesktop test (independent)
Name=$app
Branch=test
Url=$url
IsRuntime=false
SuggestRemoteName=pdesktop-test
RuntimeRepo=https://flathub.org/repo/flathub.flatpakrepo
GPGKey=$key
EOF
python3 - "$tmp/site" "$tmp/input/build.json" "$ADMISSION_RECEIPT" <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,"release")
from test_store_artifact import inventory,digest,validate_shape
site=Path(sys.argv[1])
build,admitted=[json.loads(Path(p).read_text()) for p in sys.argv[2:]]
assert validate_shape(site,"site",signed_receipt=False)==build["commit"]
receipt={"schema":1,"environment":"test","repository_id":1520474093,
         **admitted,**build,"payload_digest":digest(site/"payload.json"),"files":inventory(site)}
(site/"release-receipt.json").write_text(json.dumps(receipt,sort_keys=True)+"\n")
PY
gpg --batch --local-user "$subkey!" --detach-sign --output "$tmp/site/release-receipt.json.sig" "$tmp/site/release-receipt.json"
python3 - "$tmp/site" <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,"release")
from test_store_public import verify_signature
site=Path(sys.argv[1]); trust=json.load(open("release/test-store-trust.json"))
verify_signature(trust,Path(trust["public_certificate"]),site/"release-receipt.json.sig",site/"release-receipt.json")
PY
test "$(python3 release/test_store_artifact.py validate-site "$tmp/site")" = "$commit"
digest="$(python3 release/test_store_artifact.py archive "$tmp/site" "$SIGNED_ARCHIVE")"
printf 'digest=%s\n' "$digest" >>"$GITHUB_OUTPUT"
echo "Exact signed app commit: $commit; signed site transfer digest: $digest"
