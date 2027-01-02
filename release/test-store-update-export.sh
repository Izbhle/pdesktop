#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Shared forward export: one finalized payload, exact preserved old repository.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 LC_ALL=C
old_repo="$1";build="$2";candidate="$3";subject="$4"
app=io.github.izbhle.pdesktop.Dev
ref="app/$app/x86_64/test"
test ! -e "$candidate"
old="$(cat "$old_repo/refs/heads/$ref")"
[[ "$old" =~ ^[0-9a-f]{64}$ ]]
python3 release/test_store_update_artifact.py copy "$old_repo" "$candidate"
python3 release/test_store_artifact.py restore-local-repo-dirs "$candidate"
# Summary/ref are mutable. Existing immutable commit/index signatures are
# retained exactly; discard only the old current mutable summary signatures
# in this private unsigned copy, never in the accepted original snapshot.
rm -f "$candidate/summary.sig" "$candidate/summary.idx.sig"
flatpak build-export --subject="$subject" --exclude='/lib/debug/*' "$candidate" "$build" test
flatpak build-update-repo "$candidate"
new="$(ostree --repo="$candidate" rev-parse "$ref")"
test "$new" != "$old"
# Require a direct parent (not merely a newer timestamp or same ref).
test "$(ostree --repo="$candidate" rev-parse "$ref^")" = "$old"
echo "Verified direct forward app commit parent: $old"
while read -r r; do case "$r" in "$ref"|appstream/x86_64|appstream2/x86_64) ;; *) echo "Unexpected exported ref"; exit 1 ;; esac; done < <(ostree --repo="$candidate" refs)
ostree --repo="$candidate" fsck
cp -a --no-preserve=links "$candidate" "$candidate.regular"
mv "$candidate" "$candidate.raw"
mv "$candidate.regular" "$candidate"
rm -rf "$candidate.raw"
python3 release/test_store_artifact.py normalize-local-repo "$candidate"
python3 release/test_store_update_artifact.py retain "$old_repo" "$candidate"
python3 release/test_store_update_artifact.py validate "$old_repo" "$candidate"
printf '%s\n' "$new" >"$candidate.commit"
