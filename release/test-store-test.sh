#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Future secret-free verification of the signed tree; no rebuild.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
test "${GITHUB_ACTIONS:-}" = true
test "${GITHUB_EVENT_NAME:-}" = issue_comment
python3 - <<'PY'
import sys,json
sys.path.insert(0,"release")
from test_store_gate import require_enabled
require_enabled(json.load(open("release/test-store-trust.json")))
PY
test "$(git rev-parse HEAD)" = "$EXPECTED_SOURCE"
tmp="$(mktemp -d)"
trap 'if [[ -n "${server_pid:-}" ]]; then kill "$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; fi; if [[ -d "$tmp/wrong-key" ]]; then GNUPGHOME="$tmp/wrong-key" gpgconf --kill all || true; fi; rm -rf "$tmp"' EXIT
site="$ACCEPTED_SITE"
python3 release/test_store_artifact.py extract "$SIGNED_ARCHIVE" "$site" "$SIGNED_DIGEST" >/dev/null
python3 - "$site" "$ADMISSION_RECEIPT" <<'PY'
import json,sys,base64,configparser,tempfile,subprocess
from pathlib import Path
sys.path.insert(0,"release")
from test_store_artifact import inventory,digest,validate_shape
from test_store_public import verify_signature
site=Path(sys.argv[1]); admitted=json.load(open(sys.argv[2])); trust=json.load(open("release/test-store-trust.json"))
receipt=json.load(open(site/"release-receipt.json"))
verify_signature(trust,Path(trust["public_certificate"]),site/"release-receipt.json.sig",site/"release-receipt.json")
assert all(receipt[key]==value for key,value in admitted.items())
assert receipt["files"]==inventory(site,("release-receipt.json","release-receipt.json.sig"))
assert validate_shape(site,"site")==receipt["commit"]
assert receipt["payload_digest"]==digest(site/"payload.json")
assert (site/"pdesktop-test-public.asc").read_bytes()==Path(trust["public_certificate"]).read_bytes()
public=subprocess.run(["gpg","--batch","--dearmor"],input=Path(trust["public_certificate"]).read_bytes(),stdout=subprocess.PIPE,check=True).stdout
for kind,section in (("repo","Flatpak Repo"),("ref","Flatpak Ref")):
    c=configparser.ConfigParser(interpolation=None); assert c.read(site/("pdesktop-test.flatpak"+kind))
    fields=c[section]
    assert fields["Url"]==trust["expected_test_url"]+"repo/"
    assert base64.b64decode(fields["GPGKey"],validate=True)==public
    assert fields.get("DefaultBranch",fields.get("Branch"))=="test"
    assert not any(key in fields for key in ("CollectionID","DeployCollectionID","DeploySideloadCollectionID"))
    if kind=="ref":
        assert fields["Name"]=="io.github.izbhle.pdesktop.Dev" and not fields.getboolean("IsRuntime")
        assert fields["RuntimeRepo"]=="https://flathub.org/repo/flathub.flatpakrepo"
PY
# Serve copies with local descriptor URL, never mutate the accepted site bytes.
mkdir "$tmp/serve"
cp -a "$site/repo" "$tmp/serve/repo"
python3 scripts/signed-local-evidence.py serve "$tmp/serve" "$tmp/port" >"$tmp/http.log" 2>&1 &
server_pid=$!
for _ in $(seq 1 50); do [[ -s "$tmp/port" ]] && break; sleep .1; done
test -s "$tmp/port"
base="http://127.0.0.1:$(cat "$tmp/port")"
sed "s|^Url=https://izbhle.github.io/pdesktop/repo/$|Url=$base/repo|" "$site/pdesktop-test.flatpakrepo" >"$tmp/serve/pdesktop-test.flatpakrepo"
sed "s|^Url=https://izbhle.github.io/pdesktop/repo/$|Url=$base/repo|" "$site/pdesktop-test.flatpakref" >"$tmp/serve/pdesktop-test.flatpakref"
# Verify a fresh independent local client, exact trusted key and commit.
export HOME="$tmp/client/home" XDG_DATA_HOME="$tmp/client/data" XDG_CACHE_HOME="$tmp/client/cache" XDG_CONFIG_HOME="$tmp/client/config"
mkdir -p "$HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME" "$XDG_CONFIG_HOME"
flatpak remote-add --user flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak remote-add --user --from pdesktop-test "$base/pdesktop-test.flatpakrepo"
app=io.github.izbhle.pdesktop.Dev
ref="app/$app/x86_64/test"
flatpak install --user --noninteractive -y pdesktop-test "$ref"
expected="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' "$site/release-receipt.json")"
test "$(flatpak info --user --show-ref "$ref")" = "$ref"
test "$(flatpak info --user --show-origin "$ref")" = pdesktop-test
test "$(flatpak info --user --show-commit "$ref")" = "$expected"
where="$(flatpak info --user --show-location "$ref")"
python3 scripts/signed-local-evidence.py payload "$where" >"$tmp/installed-payload.json"
cmp "$site/payload.json" "$tmp/installed-payload.json"
expected_runtime="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["platform"])' "$site/release-receipt.json")"
test "$(flatpak info --user --show-commit runtime/org.kde.Platform/x86_64/6.12)" = "$expected_runtime"
python3 scripts/signed-local-evidence.py remote "$XDG_DATA_HOME/flatpak/repo/config" pdesktop-test "$base/repo"
ostree --repo="$XDG_DATA_HOME/flatpak/repo" show --gpg-verify-remote=pdesktop-test "$expected" >"$tmp/signature.log"
grep -q 'Good signature' "$tmp/signature.log"
cat "$tmp/signature.log"
# The held public certificate is checked independently of descriptor content.
primary="$(python3 -c 'import json;print(json.load(open("release/test-store-trust.json"))["primary_fingerprint"])')"
mkdir -m 700 "$tmp/public-verify"
actual="$(gpg --homedir "$tmp/public-verify" --batch --with-colons --show-keys "$XDG_DATA_HOME/flatpak/repo/pdesktop-test.trustedkeys.gpg" | awk -F: '$1=="pub"{p=1} $1=="fpr"&&p{print $10;p=0}')"
test "$actual" = "$primary"
dbus-run-session -- bash scripts/verify-installed.sh
# Real accepted candidate negative trust cases in fresh independent clients.
# No candidate byte is modified in the accepted site.
mkdir -m 700 "$tmp/wrong-key"
gpg --homedir "$tmp/wrong-key" --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'Unrelated local refusal fixture' rsa2048 sign 1d
gpg --homedir "$tmp/wrong-key" --batch --export >"$tmp/wrong.gpg"
gpg --batch --dearmor <release/pdesktop-test-public.asc >"$tmp/pinned.gpg"
cp -a "$site/repo" "$tmp/serve/wrong"
cp -a "$site/repo" "$tmp/serve/tampered"
idx="$(sha256sum "$site/repo/summary.idx"|cut -d' ' -f1)"
test -s "$site/repo/summaries/$idx.idx.sig"
printf 'tampered' >>"$tmp/serve/tampered/summary"
printf 'tampered' >>"$tmp/serve/tampered/summary.idx"
badidx="$(sha256sum "$tmp/serve/tampered/summary.idx"|cut -d' ' -f1)"
test "$badidx" != "$idx"
cp "$site/repo/summaries/$idx.idx.sig" "$tmp/serve/tampered/summaries/$badidx.idx.sig"
for case in wrong tampered; do
  export HOME="$tmp/$case/home" XDG_DATA_HOME="$tmp/$case/data" XDG_CACHE_HOME="$tmp/$case/cache" XDG_CONFIG_HOME="$tmp/$case/config"
  mkdir -p "$HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME" "$XDG_CONFIG_HOME"
  key="$tmp/pinned.gpg"; [[ "$case" != wrong ]] || key="$tmp/wrong.gpg"
  if flatpak --verbose remote-add --user --gpg-import="$key" "negative-$case" "$base/$case" >"$tmp/refusal.log" 2>&1; then
    if flatpak --verbose install --user --noninteractive -y --no-deps "negative-$case" "$ref" >>"$tmp/refusal.log" 2>&1; then echo 'Unexpected signature/tamper acceptance'; exit 1; fi
  fi
  cat "$tmp/refusal.log"
  grep -Ei 'bad signature|public key not found|can.t check signature|signature verification failed|invalid signature|not normal form|invalid summary' "$tmp/refusal.log"
  grep -E "GET /$case/(summary|summaries/)" "$tmp/http.log"
  if flatpak info --user "$ref" >/dev/null 2>&1; then exit 1; fi
  echo "Actual wrong signer/tampered summary refusal: $case"
done
# Non-mutating verification of the exact accepted tree after installed tests.
python3 - "$site" <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,"release")
from test_store_artifact import inventory,digest,validate_shape
site=Path(sys.argv[1]); receipt=json.load(open(site/"release-receipt.json"))
assert receipt["files"]==inventory(site,("release-receipt.json","release-receipt.json.sig"))
print("Verified exact tested signed tree", len(receipt["files"]), "files")
PY
test "$(sha256sum "$SIGNED_ARCHIVE" | cut -d' ' -f1)" = "$SIGNED_DIGEST"
printf 'receipt_digest=%s\n' "$(sha256sum "$site/release-receipt.json"|cut -d' ' -f1)" >>"$GITHUB_OUTPUT"
printf 'signature_digest=%s\n' "$(sha256sum "$site/release-receipt.json.sig"|cut -d' ' -f1)" >>"$GITHUB_OUTPUT"
echo "Exact signed commit installed and all existing fixture/smoke checks passed: $expected"
