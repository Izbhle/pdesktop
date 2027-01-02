#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Secret-free exact source build only. Requires assessed operational activation.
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
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
bash release/test-store-build-payload.sh "$tmp/work" "$TRANSFER_ARCHIVE"
digest="$(cat "$tmp/work/transfer-digest")"
[[ "$digest" =~ ^[0-9a-f]{64}$ ]]
printf 'digest=%s\n' "$digest" >>"$GITHUB_OUTPUT"
