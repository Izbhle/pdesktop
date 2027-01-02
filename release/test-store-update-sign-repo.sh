#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Shared detached signing operations, caller supplies approved isolated key.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 LC_ALL=C
old_repo="$1";candidate="$2";primary="$3";home="$4";mode="$5"
app=io.github.izbhle.pdesktop.Dev
ref="app/$app/x86_64/test"
[[ "$primary" =~ ^[0-9A-F]{40}$ ]]
old="$(cat "$old_repo/refs/heads/$ref")"
new="$(ostree --repo="$candidate" rev-parse "$ref")"
test "$new" != "$old"
test "$(ostree --repo="$candidate" rev-parse "$ref^")" = "$old"
if [[ "$mode" == sign ]]; then
  python3 release/test_store_update_artifact.py validate "$old_repo" "$candidate"
  flatpak build-sign --gpg-sign="$primary" --gpg-homedir="$home" "$candidate" "$app" test
  flatpak build-update-repo --gpg-sign="$primary" --gpg-homedir="$home" "$candidate"
elif [[ "$mode" == deltas ]]; then
  prefix="$(printf '%s' "$new"|cut -c1-2)"
  rest="$(printf '%s' "$new"|cut -c3-)"
  test -s "$candidate/objects/$prefix/$rest.commitmeta"
  flatpak build-update-repo --generate-static-deltas --static-delta-jobs=2 --gpg-sign="$primary" --gpg-homedir="$home" "$candidate"
else exit 1
fi
test "$(ostree --repo="$candidate" rev-parse "$ref")" = "$new"
test "$(ostree --repo="$candidate" rev-parse "$ref^")" = "$old"
cp -a --no-preserve=links "$candidate" "$candidate.regular"
mv "$candidate" "$candidate.raw"
mv "$candidate.regular" "$candidate"
rm -rf "$candidate.raw"
python3 release/test_store_artifact.py normalize-local-repo "$candidate"
python3 release/test_store_update_artifact.py retain "$old_repo" "$candidate"
python3 - "$candidate" "$new" <<'PY'
import sys
sys.path.insert(0,"release")
from test_store_artifact import validate_repo
assert validate_repo(sys.argv[1],True)==sys.argv[2]
PY
