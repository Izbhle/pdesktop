#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Deterministic regular-file inventories and safe archive transfer."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import os
import stat
import sys
import tarfile
from test_store_gate import need

MAX_BYTES=100_000_000  # conservative first-store published tree bound
def digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()
def inventory(root, exclude=()):
    root=Path(root)
    result={}
    total=0
    for path in sorted(root.rglob("*")):
        name=path.relative_to(root).as_posix()
        need(not path.is_symlink(),"symlink forbidden: "+name)
        if path.is_dir(): continue
        need(path.is_file() and path.stat().st_nlink==1,"non-regular/hard-linked file: "+name)
        need(not any(part.startswith(".") and part!=".nojekyll" for part in PurePosixPath(name).parts),"hidden file forbidden")
        need(not any(part.lower() in ("private-keys-v1.d","secring.gpg","gnupg","passphrase") for part in PurePosixPath(name).parts),"private material path forbidden")
        need("PRIVATE KEY BLOCK" not in name.upper(),"private key path forbidden")
        if name in exclude: continue
        size=path.stat().st_size
        total+=size
        need(total<=MAX_BYTES,"first-store size bound exceeded")
        result[name]={"size":size,"sha256":digest(path)}
    need(result,"empty tree")
    return result
def archive(root, out):
    listing=inventory(root)
    with tarfile.open(out,"w:gz",dereference=True) as tar:
        for name in sorted(listing):
            tar.add(Path(root)/name,arcname=name,recursive=False)
    return digest(out)
def extract(archive_path, destination, expected):
    need(digest(archive_path)==expected,"archive digest mismatch")
    root=Path(destination)
    root.mkdir(exist_ok=False)
    total=0;seen=set()
    with tarfile.open(archive_path,"r:gz") as tar:
        for member in tar:
            path=PurePosixPath(member.name)
            need(member.isfile() and not path.is_absolute() and ".." not in path.parts and member.name not in seen and path.parts,"unsafe archive member")
            seen.add(member.name)
            total+=member.size
            need(total<=MAX_BYTES,"archive expands beyond bound")
            target=root.joinpath(*path.parts)
            target.parent.mkdir(parents=True,exist_ok=True)
            with tar.extractfile(member) as source, target.open("xb") as dest:
                while chunk:=source.read(1024*1024): dest.write(chunk)
            target.chmod(0o644)
    return inventory(root)

if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="inventory": print(json.dumps(inventory(sys.argv[2]),sort_keys=True))
    elif mode=="archive": print(archive(sys.argv[2],sys.argv[3]))
    elif mode=="extract": print(json.dumps(extract(sys.argv[2],sys.argv[3],sys.argv[4]),sort_keys=True))
    else: raise SystemExit("unknown mode")
