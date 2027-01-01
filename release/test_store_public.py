#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the independently supplied public certificate and signature."""
import datetime as dt
import os
from pathlib import Path
import subprocess
import tempfile
from test_store_gate import Denied, need

def run(home, *args):
    return subprocess.run(["gpg","--homedir",str(home),"--batch",*args],
                          check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True).stdout

def validate_public(trust, cert, home):
    data=Path(cert).read_bytes()
    need(data.startswith(b"-----BEGIN PGP PUBLIC KEY BLOCK-----"), "public certificate required")
    need(data.count(b"-----BEGIN PGP PUBLIC KEY BLOCK-----")==1, "one public certificate required")
    need(b"PRIVATE KEY" not in data and b"SECRET KEY" not in data, "private material rejected")
    packets=run(home,"--list-packets",str(cert))
    need("secret key packet" not in packets.lower() and "secret sub key packet" not in packets.lower(), "private key packet rejected")
    run(home,"--import",str(cert))
    records=[line.split(":") for line in run(home,"--with-colons","--list-keys").splitlines()]
    keys=[]
    current=None
    for row in records:
        if row[0] in ("pub","sub"):
            current={"type":row[0],"validity":row[1],"expires":row[6],"capabilities":row[11]}
            keys.append(current)
        elif row[0]=="fpr" and current is not None and "fingerprint" not in current:
            current["fingerprint"]=row[9]
    need(len(keys)==2 and keys[0]["type"]=="pub" and keys[1]["type"]=="sub", "exact primary and one signing subkey required")
    now=int(dt.datetime.now(dt.timezone.utc).timestamp())
    for key in keys:
        need(key["validity"] not in ("r","e","d","i") and key["expires"].isdigit() and int(key["expires"])>now, "certificate revoked/disabled/expired or unbounded")
    need(keys[0]["fingerprint"]==trust["primary_fingerprint"] and keys[1]["fingerprint"]==trust["signing_subkey_fingerprint"],"public fingerprints mismatch")
    need("c" in keys[0]["capabilities"] and not any(c in keys[0]["capabilities"] for c in "sea"), "primary must be cert-only")
    need("s" in keys[1]["capabilities"] and not any(c in keys[1]["capabilities"] for c in "cea"), "subkey must be signing-only")
    need(not any(line.startswith(("sec:","ssb:")) for line in run(home,"--with-colons","--list-secret-keys").splitlines()),"unexpected secret key")
    return keys

def verify_signature(trust, cert, signature, message):
    with tempfile.TemporaryDirectory() as home:
        os.chmod(home,0o700)
        validate_public(trust,cert,home)
        status=run(home,"--status-fd","1","--verify",str(signature),str(message))
        valid=[line.split() for line in status.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
        need(len(valid)==1 and valid[0][2]==trust["signing_subkey_fingerprint"] and valid[0][-1]==trust["primary_fingerprint"],"signature not from pinned signing subkey")

if __name__=="__main__":
    import json
    trust=json.loads(Path("release/test-store-trust.json").read_text())
    with tempfile.TemporaryDirectory() as home:
        keys=validate_public(trust,Path(trust["public_certificate"]),home)
        print("Verified exact public-only cert and signing subkey:", keys[0]["fingerprint"],keys[1]["fingerprint"])
