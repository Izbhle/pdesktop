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
test -z "$(git status --porcelain --untracked-files=all)"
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
export XDG_DATA_HOME="$tmp/build-data"
mkdir "$XDG_DATA_HOME"
flatpak remote-add --user flathub https://flathub.org/repo/flathub.flatpakrepo
declare -A upstream
for r in "$runtime" "$sdk"; do
  info="$(flatpak remote-info --user flathub "$r")"; printf '%s\n' "$info"
  test "$(awk '/^[[:space:]]*Ref:/ {print $2}' <<<"$info")" = "$r"
  upstream["$r"]="$(awk '/^[[:space:]]*Commit:/ {print $2}' <<<"$info")"
  [[ "${upstream[$r]}" =~ ^[0-9a-f]{64}$ ]]
  if grep -qiE 'End-of-life:|End of life:|EOL:' <<<"$info"; then exit 1; fi
done
# Source-only build, no local app install, no second compilation per commit.
flatpak-builder --user --install-deps-from=flathub --force-clean --state-dir="$tmp/builder-state" --default-branch=test "$tmp/build" "$app.json"
for r in "$runtime" "$sdk"; do
  test "$(flatpak info --user --show-origin "$r")" = flathub
  test "$(flatpak info --user --show-commit "$r")" = "${upstream[$r]}"
done
python3 - "$XDG_DATA_HOME/flatpak/repo/config" <<'PY'
import configparser,sys
c=configparser.ConfigParser(interpolation=None)
assert c.read(sys.argv[1])
assert c['remote "flathub"'].getboolean("gpg-verify")
PY
desktop-file-validate "$tmp/build/files/share/applications/$app.desktop"
appstreamcli validate --no-net "$tmp/build/files/share/metainfo/$app.metainfo.xml"
test -s "$tmp/build/files/share/icons/hicolor/128x128/apps/$app.png"
cmp LICENSE "$tmp/build/files/share/doc/pdesktop/LICENSE"
cmp NOTICE.md "$tmp/build/files/share/doc/pdesktop/NOTICE.md"
# Finalized primary app payload only: no runtime or debug ref is published.
web="$tmp/web"
mkdir "$web"
prior="$tmp/prior"
candidate="$tmp/candidate"
# Exercise the exact future first-store transfer allowlist against REAL
# archive-z2 output of the same finalized payload, with no second build,
# durable key or publication. This is only disposable local proof.
flatpak build-export --exclude='/lib/debug/*' "$tmp/unsigned-shape" "$tmp/build" test
flatpak build-update-repo "$tmp/unsigned-shape"
cp -a --no-preserve=links "$tmp/unsigned-shape" "$tmp/unsigned-shape-regular"
python3 release/test_store_artifact.py normalize-local-repo "$tmp/unsigned-shape-regular"
python3 - "$tmp/unsigned-shape-regular" <<'PY'
import sys
sys.path.insert(0,"release")
from test_store_artifact import validate_repo,archive,extract,inventory
from pathlib import Path
root=Path(sys.argv[1])
commit=validate_repo(root,False)
print("Actual unsigned first-store transfer structure verified:",commit)
archive_path=root.parent/"unsigned-shape.tar.gz"
destination=root.parent/"unsigned-shape-extracted"
assert extract(archive_path,destination,archive(root,archive_path))==inventory(root)
assert validate_repo(destination,False)==commit
print("Actual unsigned archive round trip verified:",commit)
PY
python3 release/test_store_artifact.py restore-local-repo-dirs "$tmp/unsigned-shape-extracted"
ostree --repo="$tmp/unsigned-shape-extracted" fsck
ostree --repo="$tmp/unsigned-shape-regular" fsck
ostree --repo="$tmp/unsigned-shape-regular" prune --refs-only --no-prune >"$tmp/shape-prune.log"
cat "$tmp/shape-prune.log"
grep -E 'No unreachable objects|Unreachable objects: 0' "$tmp/shape-prune.log"
rm -rf "$tmp/unsigned-shape" "$tmp/unsigned-shape-regular"
flatpak build-export --subject="PDesktop ephemeral proof source $source_sha" --exclude='/lib/debug/*' --gpg-sign="$fpr" --gpg-homedir="$gpg_home" "$prior" "$tmp/build" test
flatpak build-update-repo --gpg-sign="$fpr" --gpg-homedir="$gpg_home" "$prior"
old="$(ostree --repo="$prior" rev-parse "$ref")"
test "$(ostree --repo="$prior" config get core.mode)" = archive-z2
! ostree --repo="$prior" refs | grep -q "^runtime/"
test -s "$prior/summary" && test -s "$prior/summary.sig"
ostree --repo="$prior" checkout --user-mode "$old" "$tmp/old-tree"
python3 scripts/signed-local-evidence.py payload "$tmp/old-tree" >"$tmp/payload.json"
cmp "$tmp/build/files/bin/pdesktop" "$tmp/old-tree/files/bin/pdesktop"
cat "$tmp/payload.json"
printf 'Prior signed app commit: %s\n' "$old"
printf 'Prior no-delta bytes: '; python3 scripts/signed-local-evidence.py size "$prior"
cp -a "$prior" "$candidate"
# Same immutable payload and branch, new signed commit for transport proof.
flatpak build-commit-from --force --timestamp=NOW --gpg-sign="$fpr" --gpg-homedir="$gpg_home" --src-repo="$prior" --src-ref="$ref" "$candidate" "$ref"
flatpak build-update-repo --gpg-sign="$fpr" --gpg-homedir="$gpg_home" "$candidate"
new="$(ostree --repo="$candidate" rev-parse "$ref")"
test "$new" != "$old"
ostree --repo="$candidate" checkout --user-mode "$new" "$tmp/new-tree"
python3 scripts/signed-local-evidence.py payload "$tmp/new-tree" >"$tmp/new-payload.json"
cmp "$tmp/payload.json" "$tmp/new-payload.json"
printf 'Candidate signed app commit: %s, identical app payload\n' "$new"
printf 'Candidate no-delta bytes: '; python3 scripts/signed-local-evidence.py size "$candidate"
cp -a "$candidate" "$tmp/no-delta"
flatpak build-update-repo --generate-static-deltas --static-delta-jobs=2 --gpg-sign="$fpr" --gpg-homedir="$gpg_home" "$candidate"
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
rm -rf "$tmp/build" "$tmp/builder-state" "$tmp/build-data"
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
  cmp "$tmp/payload.json" "$tmp/installed-payload.json"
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
echo 'Signed local proof passed: exact payload, update, independent key/signature/corruption failures and installed full regression.'
