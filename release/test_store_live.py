#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Future exact live HTTPS verification; never mutate the remote."""
import hashlib
import json
import os
from pathlib import Path,PurePosixPath
import tempfile
from urllib.parse import quote
from test_store_gate import require_enabled, need
from test_store_admit import fetch
from test_store_public import verify_signature
trust=json.load(open("release/test-store-trust.json"))
require_enabled(trust)
base=trust["expected_test_url"]
data=fetch(base+"release-receipt.json")
sig=fetch(base+"release-receipt.json.sig")
need(hashlib.sha256(data).hexdigest()==os.environ["EXPECTED_RECEIPT_DIGEST"],"live receipt differs")
need(hashlib.sha256(sig).hexdigest()==os.environ["EXPECTED_SIGNATURE_DIGEST"],"live receipt signature differs")
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/"receipt"; p.write_bytes(data)
    s=Path(tmp)/"signature"; s.write_bytes(sig)
    verify_signature(trust,Path(trust["public_certificate"]),s,p)
public=fetch(base+"pdesktop-test-public.asc")
need(public==Path(trust["public_certificate"]).read_bytes(),"served OpenPGP certificate mismatch")
receipt=json.loads(data)
need(receipt["environment"]=="test" and receipt["source"]==os.environ["EXPECTED_SOURCE"],"live revision mismatch")
for name, entry in receipt["files"].items():
    path=PurePosixPath(name)
    need(not path.is_absolute() and ".." not in path.parts,"unsafe receipt path")
    url=base+"/".join(quote(part,safe="") for part in path.parts)
    payload=fetch(url,limit=entry["size"])
    need(len(payload)==entry["size"] and hashlib.sha256(payload).hexdigest()==entry["sha256"],"live file mismatch")
print("Every signed receipt path matched exact tested bytes over HTTPS:",len(receipt["files"]))
