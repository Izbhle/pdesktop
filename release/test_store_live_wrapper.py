#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the independently pinned static hosting entry, separate from receipt."""
import hashlib,json
from pathlib import Path
from test_store_admit import fetch
from test_store_gate import need
p=json.loads(Path("release/deployment-recovery.json").read_text())
t=json.loads(Path("release/test-store-trust.json").read_text())
expected=Path("release/first-store-index.html").read_bytes()
need(len(expected)==p["index_size"] and hashlib.sha256(expected).hexdigest()==p["index_sha256"],"entry source pin differs")
need(fetch(t["expected_test_url"]+"index.html",limit=len(expected))==expected,"live entry wrapper differs")
need(fetch(t["expected_test_url"],limit=len(expected))==expected,"live root wrapper differs")
print("Live root and index matched independently pinned static hosting wrapper.")
