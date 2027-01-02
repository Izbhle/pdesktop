#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Exact secret-free source build and unsigned publisher transfer, also used
# by the disposable signed proof. No signing or deployment authority.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 LC_ALL=C
test "$(git rev-parse HEAD)" = "$EXPECTED_SOURCE"
test -z "$(git status --porcelain --untracked-files=all)"
test "$(id -u)" != 0
app=io.github.izbhle.pdesktop.Dev
flatpak --version
flatpak-builder --version
ostree --version
tmp="${1:?private build work directory required}"
TRANSFER_ARCHIVE="${2:?absolute transfer archive required}"
[[ "$tmp" = /* && "$TRANSFER_ARCHIVE" = /* ]]
mkdir -m 700 "$tmp"
command -v eu-strip >/dev/null || { echo "Missing required build dependency: elfutils (eu-strip)" >&2; exit 1; }
export XDG_DATA_HOME="$tmp/data"
mkdir "$XDG_DATA_HOME"
flatpak remote-add --user flathub https://flathub.org/repo/flathub.flatpakrepo
declare -A commits
for name in org.kde.Platform org.kde.Sdk; do
  ref="runtime/$name/x86_64/6.12"
  info="$(LC_ALL=C flatpak remote-info --user flathub "$ref")"
  printf '%s\n' "$info"
  test "$(awk '/^[[:space:]]*Ref:/ {print $2}' <<<"$info")" = "$ref"
  commit="$(awk '/^[[:space:]]*Commit:/ {print $2}' <<<"$info")"
  [[ "$commit" =~ ^[0-9a-f]{64}$ ]]
  if grep -qiE 'End-of-life:|End of life:|EOL:' <<<"$info"; then exit 1; fi
  commits["$ref"]="$commit"
done
flatpak-builder --user --install-deps-from=flathub --force-clean --state-dir="$tmp/state" --default-branch=test "$tmp/build" "$app.json"
for ref in "${!commits[@]}"; do
  test "$(flatpak info --user --show-origin "$ref")" = flathub
  test "$(flatpak info --user --show-commit "$ref")" = "${commits[$ref]}"
done
python3 - "$XDG_DATA_HOME/flatpak/repo/config" <<'PY'
import configparser,sys
c=configparser.ConfigParser(interpolation=None)
assert c.read(sys.argv[1])
assert c['remote "flathub"'].getboolean("gpg-verify")
PY
desktop-file-validate "$tmp/build/files/share/applications/$app.desktop"
test -s "$tmp/build/files/share/icons/hicolor/128x128/apps/$app.png"
appstreamcli validate --no-net "$tmp/build/files/share/metainfo/$app.metainfo.xml"
cmp LICENSE "$tmp/build/files/share/doc/pdesktop/LICENSE"
cmp NOTICE.md "$tmp/build/files/share/doc/pdesktop/NOTICE.md"
# Export a single unsigned app commit; the signer adds detached signatures
# to this exact commit, not a second compilation. No upstream runtime mirrored.
mkdir "$tmp/transfer"
flatpak build-export --subject="PDesktop test source $EXPECTED_SOURCE" --exclude='/lib/debug/*' "$tmp/transfer/repo" "$tmp/build" test
flatpak build-update-repo "$tmp/transfer/repo"
commit="$(ostree --repo="$tmp/transfer/repo" rev-parse "app/$app/x86_64/test")"
while read -r r; do case "$r" in "app/$app/x86_64/test"|appstream/x86_64|appstream2/x86_64) ;; *) echo "Unexpected exported ref"; exit 1 ;; esac; done < <(ostree --repo="$tmp/transfer/repo" refs)
ostree --repo="$tmp/transfer/repo" checkout --user-mode "$commit" "$tmp/payload"
python3 scripts/signed-local-evidence.py payload "$tmp/payload" >"$tmp/transfer/payload.json"
# Normalize publisher transfer to regular independent files, not hardlinks.
cp -a --no-preserve=links "$tmp/transfer" "$tmp/regular"
python3 - "$tmp/regular/build.json" "$EXPECTED_SOURCE" "$commit" "${commits[runtime/org.kde.Platform/x86_64/6.12]}" "${commits[runtime/org.kde.Sdk/x86_64/6.12]}" <<'PY'
import json,sys
from pathlib import Path
out,sha,commit,platform,sdk=sys.argv[1:]
Path(out).write_text(json.dumps({"source":sha,"commit":commit,"platform":platform,"sdk":sdk},sort_keys=True)+"\n")
PY
python3 release/test_store_artifact.py normalize-local-repo "$tmp/regular/repo"
test "$(python3 release/test_store_artifact.py validate-transfer "$tmp/regular")" = "$commit"
ostree --repo="$tmp/regular/repo" fsck
python3 release/test_store_artifact.py normalize-local-repo "$tmp/regular/repo"
digest="$(python3 release/test_store_artifact.py archive "$tmp/regular" "$TRANSFER_ARCHIVE")"
printf '%s\n' "$digest" >"$tmp/transfer-digest"
test -z "$(git status --porcelain --untracked-files=all)"
echo "Exact app source: $EXPECTED_SOURCE; unsigned commit: $commit; transfer digest: $digest"
