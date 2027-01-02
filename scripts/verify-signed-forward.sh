#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Disposable CI-only proof. Never use these keys or repository for distribution.
set -euo pipefail
umask 077
export LC_ALL=C
# Keep the exact checkout immutable even when importing release validators.
export PYTHONDONTWRITEBYTECODE=1
test "$(id -u)" != 0
test -z "${QTWEBENGINE_DISABLE_SANDBOX:-}${QTWEBENGINE_CHROMIUM_FLAGS:-}${QTWEBENGINE_REMOTE_DEBUGGING:-}"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo"
source_sha="$(git rev-parse HEAD)"
test "$source_sha" = "${EXPECTED_SOURCE:?exact source required}"
if [[ -n "$(git status --porcelain --untracked-files=all)" ]]; then git status --porcelain --untracked-files=all; echo "Forward proof checkout not clean" >&2; exit 1; fi
printf 'Exact checked-out source: %s\n' "$source_sha"
app=io.github.izbhle.pdesktop.Dev
ref=app/$app/x86_64/test
runtime=runtime/org.kde.Platform/x86_64/6.12
sdk=runtime/org.kde.Sdk/x86_64/6.12
tmp="$(mktemp -d)"
gpg_home="$tmp/sign"
offline_home="$tmp/offline"
wrong_home="$tmp/wrong"
verify_home="$tmp/verify"
mkdir -m 700 "$gpg_home" "$offline_home" "$wrong_home" "$verify_home"
cleanup() {
  if [[ -n "${server_pid:-}" ]]; then kill "$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; fi
  for home in "$gpg_home" "$offline_home" "$wrong_home" "$verify_home"; do
    if [[ -d "$home" ]]; then GNUPGHOME="$home" gpgconf --kill all || true; fi
  done
  rm -rf "$tmp"
}
trap cleanup EXIT
export GNUPGHOME="$gpg_home"
# Equivalent to later protected signing-subkey custody, but entirely
# ephemeral. No private material or passphrase is logged or put in argv.
head -c 32 /dev/urandom | base64 -w0 >"$tmp/passphrase"
printf '\n' >>"$tmp/passphrase"
gpg --homedir "$offline_home" --batch --pinentry-mode loopback --passphrase-fd 0 --quick-generate-key 'PDesktop ephemeral local proof' rsa3072 cert 1d <"$tmp/passphrase"
fpr="$(gpg --homedir "$offline_home" --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr"{print $10;exit}')"
gpg --homedir "$offline_home" --batch --pinentry-mode loopback --passphrase-fd 0 --quick-add-key "$fpr" rsa3072 sign 1d <"$tmp/passphrase"
gpg --homedir "$offline_home" --batch --export "$fpr" >"$tmp/public.gpg"
gpg --homedir "$offline_home" --batch --pinentry-mode loopback --passphrase-fd 0 --export-secret-subkeys "$fpr" <"$tmp/passphrase" >"$tmp/signing-subkey.gpg"
printf 'allow-preset-passphrase\n' >"$gpg_home/gpg-agent.conf"
gpg --batch --pinentry-mode loopback --passphrase-fd 0 --import "$tmp/signing-subkey.gpg" <"$tmp/passphrase"
rm "$tmp/signing-subkey.gpg"
GNUPGHOME="$offline_home" gpgconf --kill all
rm -rf "$offline_home"
# The imported primary is a stub; only the signing subkey is usable.
gpg --batch --list-secret-keys --with-colons "$fpr" | awk -F: '$1=="sec"{if($15!="#") exit 1; primary=1} END{if(!primary) exit 1}'
signing_grip="$(gpg --batch --with-colons --with-keygrip --list-secret-keys "$fpr" | awk -F: '$1=="ssb"{subkey=1} $1=="grp"&&subkey{print $10;subkey=0}')"
[[ "$signing_grip" =~ ^[0-9A-F]{40}$ ]]
gpgconf --launch gpg-agent
preset="$(gpgconf --list-dirs libexecdir)/gpg-preset-passphrase"
test -x "$preset"
"$preset" --preset "$signing_grip" <"$tmp/passphrase"
rm "$tmp/passphrase"
gpg --homedir "$wrong_home" --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'Unrelated ephemeral negative key' rsa2048 sign 1d
wrong="$(gpg --homedir "$wrong_home" --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr"{print $10;exit}')"
[[ "$fpr" =~ ^[A-F0-9]{40}$ && "$wrong" =~ ^[A-F0-9]{40}$ && "$fpr" != "$wrong" ]]
gpg --homedir "$wrong_home" --batch --export "$wrong" >"$tmp/wrong.gpg"
fingerprint() { gpg --homedir "$verify_home" --batch --with-colons --show-keys "$1" | awk -F: '$1=="pub"{primary=1} $1=="fpr"&&primary{print $10;primary=0}'; }
test "$(fingerprint "$tmp/public.gpg")" = "$fpr"
test "$(fingerprint "$tmp/wrong.gpg")" = "$wrong"
printf 'Ephemeral expected public fingerprint (never reuse/trust later): %s\n' "$fpr"
flatpak --version
flatpak-builder --version
ostree --version
gpg --version | head -n 1
# Fetch and verify the actual currently published signed v0.1.1 baseline,
# including all immutable bytes, without touching any owner secret.
python3 release/test_store_update_baseline.py "$tmp/live-baseline"
baseline_commit="$(python3 -c 'import json;print(json.load(open("release/test-store-update-baseline.json"))["commit"])')"
gpg --batch --dearmor <"$tmp/live-baseline/pdesktop-test-public.asc" >"$tmp/live-public.gpg"
ostree --repo="$tmp/baseline-client" init --mode=archive-z2
ostree --repo="$tmp/baseline-client" remote add --gpg-import="$tmp/live-public.gpg" --set=gpg-verify=true --set=gpg-verify-summary=true baseline https://izbhle.github.io/pdesktop/repo/
ostree --repo="$tmp/baseline-client" remote refs --revision baseline >"$tmp/live-refs.log"
grep -F "$ref" "$tmp/live-refs.log" | grep -F "$baseline_commit"
ostree --repo="$tmp/baseline-client" pull baseline "$ref"
ostree --repo="$tmp/baseline-client" show --gpg-verify-remote=baseline "$baseline_commit" >"$tmp/live-signature.log"
grep -q 'Good signature' "$tmp/live-signature.log"
echo "Verified actual prior signed summary and app commit using original public key: $baseline_commit"
python3 release/test_store_artifact.py restore-local-repo-dirs "$tmp/live-baseline/repo"
ostree --repo="$tmp/live-baseline/repo" fsck
python3 release/test_store_artifact.py normalize-local-repo "$tmp/live-baseline/repo"
# Build corrected source once, using the exact shared publisher tool path.
bash release/test-store-build-payload.sh "$tmp/source-build" "$tmp/unsigned.tar.gz"
digest="$(cat "$tmp/source-build/transfer-digest")"
python3 release/test_store_artifact.py extract "$tmp/unsigned.tar.gz" "$tmp/unsigned-extracted" "$digest" >/dev/null
commit="$(python3 release/test_store_artifact.py validate-transfer "$tmp/unsigned-extracted")"
test "$commit" = "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' "$tmp/unsigned-extracted/build.json")"
python3 - "$tmp/source-build/regular" "$tmp/unsigned-extracted" <<'PY'
import sys
sys.path.insert(0,"release")
from test_store_artifact import inventory
assert inventory(sys.argv[1])==inventory(sys.argv[2])
PY
echo "Actual publisher unsigned archive round trip verified: $commit"
# Prove the exact production baseline extends forward with no mutation of any
# old signed object or receipt. This copy stays unsigned and unpublished.
bash release/test-store-update-export.sh "$tmp/live-baseline/repo" "$tmp/source-build/build" "$tmp/live-forward" "PDesktop test source $source_sha"
forward="$(cat "$tmp/live-forward.commit")"
ostree --repo="$tmp/live-forward" checkout --user-mode "$forward" "$tmp/forward-tree"
python3 scripts/signed-local-evidence.py payload "$tmp/forward-tree" >"$tmp/forward-payload.json"
cmp "$tmp/unsigned-extracted/payload.json" "$tmp/forward-payload.json"
echo "Actual live signed baseline extended to exact corrected unsigned payload: $forward"
declare -A upstream
upstream["$runtime"]="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["platform"])' "$tmp/unsigned-extracted/build.json")"
upstream["$sdk"]="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sdk"])' "$tmp/unsigned-extracted/build.json")"
web="$tmp/web"
mkdir "$web"
prior="$tmp/prior"
candidate="$tmp/candidate"
# Disposable fixture only: create a NEW commit from exact old payload, signed
# by ephemeral key. Never sign or modify original accepted commit.
ostree --repo="$prior" init --mode=archive-z2
flatpak build-commit-from --force --src-repo="$tmp/live-baseline/repo" --src-ref="$ref" "$prior" "$ref"
old="$(ostree --repo="$prior" rev-parse "$ref")"
test "$old" != "$baseline_commit"
flatpak build-sign --gpg-sign="$fpr" --gpg-homedir="$gpg_home" "$prior" "$app" test
flatpak build-update-repo --gpg-sign="$fpr" --gpg-homedir="$gpg_home" "$prior"
ostree --repo="$prior" checkout --user-mode "$old" "$tmp/old-tree"
python3 scripts/signed-local-evidence.py payload "$tmp/old-tree" >"$tmp/payload-old.json"
cmp "$tmp/live-baseline/payload.json" "$tmp/payload-old.json"
cp -a --no-preserve=links "$prior" "$tmp/prior-regular"
python3 release/test_store_artifact.py normalize-local-repo "$tmp/prior-regular"
printf 'Disposable prior commit with exact live baseline app payload: %s\n' "$old"
# Same shared forward export helper, same finalized corrected payload,
# disposable signature applied only to the new commit.
bash release/test-store-update-export.sh "$tmp/prior-regular" "$tmp/source-build/build" "$candidate" "PDesktop test source $source_sha"
new="$(cat "$candidate.commit")"
bash release/test-store-update-sign-repo.sh "$tmp/prior-regular" "$candidate" "$fpr" "$gpg_home" sign
test "$(ostree --repo="$candidate" rev-parse "$ref")" = "$new"
test "$(ostree --repo="$candidate" rev-parse "$ref^")" = "$old"
ostree --repo="$candidate" checkout --user-mode "$new" "$tmp/new-tree"
python3 scripts/signed-local-evidence.py payload "$tmp/new-tree" >"$tmp/payload.json"
cmp "$tmp/unsigned-extracted/payload.json" "$tmp/payload.json"
if cmp -s "$tmp/payload-old.json" "$tmp/payload.json"; then echo 'Expected corrected app payload differs from live baseline'; exit 1;fi
echo "Actual publisher forward unsigned commit signed without modification: $new"
printf 'Candidate no-delta bytes: '; python3 scripts/signed-local-evidence.py size "$candidate"
cp -a "$candidate" "$tmp/no-delta"
bash release/test-store-update-sign-repo.sh "$tmp/prior-regular" "$candidate" "$fpr" "$gpg_home" deltas
test -d "$candidate/deltas"
test -s "$candidate/summary.sig"
cp -a --no-preserve=links "$candidate" "$tmp/signed-shape-regular"
python3 release/test_store_artifact.py normalize-local-repo "$tmp/signed-shape-regular"
python3 - "$tmp/signed-shape-regular" <<'PY'
import sys
sys.path.insert(0,"release")
from test_store_artifact import validate_repo
print("Actual signed first-store repository structure verified:",validate_repo(sys.argv[1],True))
PY
rm -rf "$tmp/signed-shape-regular"
printf 'Candidate with deltas: '; python3 scripts/signed-local-evidence.py size "$candidate"
ostree --repo="$candidate" summary --view
sha256sum "$prior/summary" "$prior/summary.sig" "$candidate/summary" "$candidate/summary.sig" "$tmp/payload.json"
test "$(ostree --repo="$candidate" rev-parse "$ref")" = "$new"
# Free the build SDK/cache before actual independent clients.
rm -rf "$tmp/source-build" "$tmp/unsigned-extracted"
cp -a "$prior" "$web/repo"
python3 scripts/signed-local-evidence.py serve "$web" "$tmp/port" >"$tmp/http.log" 2>&1 &
server_pid=$!
for _ in $(seq 1 50); do [[ -s "$tmp/port" ]] && break; sleep .1; done
test -s "$tmp/port"
base="http://127.0.0.1:$(cat "$tmp/port")"
url="$base/repo"
key64="$(base64 -w0 "$tmp/public.gpg")"
cat >"$web/proof.flatpakrepo" <<EOF
[Flatpak Repo]
Version=1
Title=PDesktop local proof
Url=$url
DefaultBranch=test
GPGKey=$key64
EOF
cat >"$web/proof.flatpakref" <<EOF
[Flatpak Ref]
Version=1
Title=PDesktop local proof
Name=$app
Branch=test
Url=$url
IsRuntime=false
SuggestRemoteName=proof
RuntimeRepo=https://flathub.org/repo/flathub.flatpakrepo
GPGKey=$key64
EOF
touch "$web/.nojekyll"
for kind in repo ref; do
  curl --fail --silent --show-error "$base/proof.flatpak$kind" >"$tmp/download.flatpak$kind"
  python3 scripts/signed-local-evidence.py descriptor "$tmp/download.flatpak$kind" "$tmp/public.gpg" "$url" "$kind"
done
test "$(fingerprint "$tmp/public.gpg")" = "$fpr"
# A descriptor containing a different signed key is not trusted.
sed "s|^GPGKey=.*|GPGKey=$(base64 -w0 "$tmp/wrong.gpg")|" "$web/proof.flatpakrepo" >"$tmp/wrong.flatpakrepo"
if python3 scripts/signed-local-evidence.py descriptor "$tmp/wrong.flatpakrepo" "$tmp/public.gpg" "$url" repo; then exit 1; fi
echo 'Wrong descriptor key rejected independently of its embedded key.'
# Keep each remote/cache in its own new user-data root; normal user profile is
# never used. The CI account is disposable, and only this app's private
# synthetic fixture profile is used.
client() {
  export HOME="$tmp/client-$1/home"
  export XDG_DATA_HOME="$tmp/client-$1/data" XDG_CACHE_HOME="$tmp/client-$1/cache" XDG_CONFIG_HOME="$tmp/client-$1/config"
  mkdir -p "$HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME" "$XDG_CONFIG_HOME"
}
verify_remote() {
  python3 scripts/signed-local-evidence.py remote "$XDG_DATA_HOME/flatpak/repo/config" "$1" "$2"
  test "$(fingerprint "$XDG_DATA_HOME/flatpak/repo/$1.trustedkeys.gpg")" = "$fpr"
}
verify_app() {
  local expected="$1" origin="$2" where
  test "$(flatpak info --user --show-ref "$ref")" = "$ref"
  test "$(flatpak info --user --show-origin "$ref")" = "$origin"
  test "$(flatpak info --user --show-commit "$ref")" = "$expected"
  ostree --repo="$XDG_DATA_HOME/flatpak/repo" show --gpg-verify-remote="$origin" "$expected" >"$tmp/signature.log"
  cat "$tmp/signature.log"
  grep -q 'Good signature' "$tmp/signature.log"
  where="$(flatpak info --user --show-location "$ref")"
  python3 scripts/signed-local-evidence.py payload "$where" >"$tmp/installed-payload.json"
  if [[ "$expected" == "$old" ]]; then cmp "$tmp/payload-old.json" "$tmp/installed-payload.json"; else cmp "$tmp/payload.json" "$tmp/installed-payload.json"; fi
  printf 'Actual HTTP-installed app commit and payload matched: %s\n' "$expected"
}
fail_with() {
  local pattern="$1"; shift
  if "$@" >"$tmp/failure.log" 2>&1; then cat "$tmp/failure.log"; echo 'Unexpected success'; exit 1; fi
  cat "$tmp/failure.log"
  grep -Ei "$pattern" "$tmp/failure.log"
}
client primary
flatpak remote-add --user flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak remote-add --user --from proof "$base/proof.flatpakrepo"
verify_remote proof "$url"
flatpak install --user --noninteractive -y proof "$ref"
verify_app "$old" proof
test "$(flatpak info --user --show-commit "$runtime")" = "${upstream[$runtime]}"
nonce="$(tr -d '-' </proc/sys/kernel/random/uuid)"
dbus-run-session -- bash scripts/verify-installed.sh --fixture-write "$nonce"
test -d "$HOME/.var/app/$app"
echo 'Prior signed install fixture profile written in isolated client session.'
# Negative copies, never alter the source repositories. Use the no-delta
# signed candidate for deterministic required commit/object verification.
cp -a "$tmp/no-delta" "$web/wrong"
cp -a "$tmp/no-delta" "$web/unsigned"
cp -a "$tmp/no-delta" "$web/altered"
commitfile="objects/${new:0:2}/${new:2}.commit"
sigfile="objects/${new:0:2}/${new:2}.commitmeta"
test -s "$web/unsigned/$sigfile"
rm "$web/unsigned/$sigfile"
# Flatpak 1.14 prefers signed indexed summaries; tampering only with
# the legacy summary does not exercise the metadata actually consumed.
# Substitute structurally valid but DIFFERENT metadata while retaining the
# candidate signatures on both routes (including the digest-named index
# signature). The valid original repos stay untouched.
test -s "$prior/summary.idx" && test -s "$tmp/no-delta/summary.idx"
if cmp -s "$prior/summary" "$tmp/no-delta/summary" || cmp -s "$prior/summary.idx" "$tmp/no-delta/summary.idx"; then exit 1; fi
idx_old="$(sha256sum "$prior/summary.idx" | cut -d' ' -f1)"
idx_new="$(sha256sum "$tmp/no-delta/summary.idx" | cut -d' ' -f1)"
test -s "$tmp/no-delta/summaries/$idx_new.idx.sig"
cp "$prior/summary" "$web/altered/summary"
cp "$prior/summary.idx" "$web/altered/summary.idx"
cp "$tmp/no-delta/summaries/$idx_new.idx.sig" "$web/altered/summaries/$idx_old.idx.sig"
if [[ -f "$web/altered/summary.idx.sig" ]]; then
  cp "$tmp/no-delta/summaries/$idx_new.idx.sig" "$web/altered/summary.idx.sig"
fi
echo 'Altered legacy and indexed summary metadata with mismatched candidate signatures.'
for case in wrong unsigned altered; do
  client "$case"
  import="$tmp/public.gpg"; [[ "$case" != wrong ]] || import="$tmp/wrong.gpg"
  # remote-add may refuse the signed summary before install; both routes
  # must fail for a specific signature/key cause, never a missing runtime.
  if flatpak --verbose remote-add --user --gpg-import="$import" "proof-$case" "$base/$case" >"$tmp/add.log" 2>&1; then
    fail_with 'GPG verification enabled, but no signatures|bad signature|cannot check signature|can.t check signature|public key not found|signature verification failed|invalid signature|no signatures found' flatpak --verbose install --user --noninteractive -y --no-deps "proof-$case" "$ref"
  else
    cat "$tmp/add.log"; grep -Ei 'GPG verification enabled, but no signatures|bad signature|cannot check signature|can.t check signature|public key not found|signature verification failed|invalid signature|no signatures found' "$tmp/add.log"
  fi
  if flatpak info --user "$ref" >/dev/null 2>&1; then exit 1; fi
  printf 'Verified negative signature case: %s\n' "$case"
  if [[ "$case" == altered ]]; then grep -E 'GET /altered/(summary|summaries/)' "$tmp/http.log"; fi
done
# Rejected update must retain verified prior commit. Switch completed copy
# at the exact same HTTP URL only when clients are idle.
client primary
test "$(flatpak info --user --show-commit "$ref")" = "$old"
if ostree --repo="$XDG_DATA_HOME/flatpak/repo" show "$new" >/dev/null 2>&1; then echo 'Candidate unexpectedly cached'; exit 1; fi
cp -a "$tmp/no-delta" "$tmp/corrupt"
test -s "$tmp/corrupt/$commitfile"
printf 'corrupt required commit' >"$tmp/corrupt/$commitfile"
mv "$web/repo" "$tmp/served-prior"
mv "$tmp/corrupt" "$web/repo"
# The summary is valid and advertises the exact candidate; remote-info
# also fetches the commit itself and must reject its malformed bytes.
# Inspect the signed summary separately so a correct refusal cannot
# prematurely abort the actual update test.
mkdir "$tmp/metadata-cache"
ostree --repo="$XDG_DATA_HOME/flatpak/repo" remote refs --revision --cache-dir="$tmp/metadata-cache" proof >"$tmp/advertised.log"
cat "$tmp/advertised.log"
grep -F "$ref" "$tmp/advertised.log" | grep -F "$new"
corruption='checksum|corrupt|invalid|GVariant|malformed|not a valid|not normal form'
fail_with "$corruption" flatpak --verbose remote-info --user --show-commit proof "$ref"
before="$(grep -Fc "GET /repo/$commitfile" "$tmp/http.log" || true)"
update_status=0
flatpak --verbose update --user --noninteractive -y --no-deps "$ref" >"$tmp/update-refusal.log" 2>&1 || update_status=$?
cat "$tmp/update-refusal.log"
grep -Ei "$corruption" "$tmp/update-refusal.log"
after="$(grep -Fc "GET /repo/$commitfile" "$tmp/http.log" || true)"
test "$after" -gt "$before"
verify_app "$old" proof
printf 'Rejected corrupt update retained the verified prior commit (CLI status %s).\n' "$update_status"
mv "$web/repo" "$tmp/served-corrupt"
cp -a "$candidate" "$web/repo"
test "$(flatpak remote-info --user --show-commit proof "$ref")" = "$new"
flatpak update --user --noninteractive -y --no-deps "$ref"
verify_app "$new" proof
verify_remote proof "$url"
test "$(flatpak info --user --show-commit "$runtime")" = "${upstream[$runtime]}"
dbus-run-session -- bash scripts/verify-installed.sh --fixture-read "$nonce"
echo 'Verified same-ref signed update and the prior synthetic profile.'
dbus-run-session -- bash scripts/verify-installed.sh
# Clean client using second entry route without importing from a local folder.
# No runtime duplicate is needed for this artifact-only entry-route check;
# the primary client has an actual full runtime installation.
client ref
flatpak install --user --noninteractive -y --no-deps --from "$base/proof.flatpakref"
ref_origin="$(flatpak info --user --show-origin "$ref")"
verify_remote "$ref_origin" "$url"
verify_app "$new" "$ref_origin"
grep -E 'GET /repo/deltas/.*" 200' "$tmp/http.log"
# Correct completed tree only, no negative copies or key homes in size receipt.
rm -rf "$web/wrong" "$web/unsigned" "$web/altered"
printf 'Final published-tree simulation: '; python3 scripts/signed-local-evidence.py size "$web"
tar -czf "$tmp/site.tar.gz" -C "$web" .
printf 'Compressed archive bytes: '; stat -c %s "$tmp/site.tar.gz"
grep -E 'GET /(repo/(summary|summary.sig|objects/|deltas/)|proof.flatpak)' "$tmp/http.log" | tail -n 30
if [[ -n "$(git status --porcelain --untracked-files=all)" ]]; then
  git status --porcelain --untracked-files=all
  echo 'Signed-local proof modified exact source checkout.' >&2
  exit 1
fi
echo 'Signed local proof passed: exact live baseline, retained immutable history, actual distinct corrected payload update, independent key/signature/corruption failures and installed full regression.'
