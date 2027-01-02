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
import re
import configparser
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
        need(not any(part.startswith(".") and part!=".nojekyll" for part in PurePosixPath(name).parts),"hidden file forbidden: "+name)
        need(not any(part.lower() in ("private-keys-v1.d","secring.gpg","gnupg","passphrase") for part in PurePosixPath(name).parts),"private material path forbidden")
        need("PRIVATE KEY BLOCK" not in name.upper(),"private key path forbidden")
        if name in exclude: continue
        size=path.stat().st_size
        total+=size
        need(total<=MAX_BYTES,"first-store size bound exceeded")
        result[name]={"size":size,"sha256":digest(path)}
    need(result,"empty tree")
    return result
APP_REF="app/io.github.izbhle.pdesktop.Dev/x86_64/test"
REPO_PATHS=(
    re.compile(r"objects/[0-9a-f]{2}/[0-9a-f]{62}\.(?:filez|commit|commitmeta|dirtree|dirmeta|tombstone-commit)"),
    re.compile(r"refs/heads/(?:app/io\.github\.izbhle\.pdesktop\.Dev/x86_64/test|appstream2?/x86_64)"),
    re.compile(r"summaries/[0-9a-f]{64}(?:-[0-9a-f]{64})?\.(?:gz|idx\.sig|delta)"),
    re.compile(r"deltas/[A-Za-z0-9+_=-]{2}/[A-Za-z0-9+_=-]+/(?:superblock|[0-9]+)"),
    re.compile(r"delta-indexes/[A-Za-z0-9+_=-]{2}/[A-Za-z0-9+_=-]+\.index"),
)
REPO_FIXED={"config","summary","summary.sig","summary.idx","summary.idx.sig"}
def normalize_local_repo(root):
    # Only the fresh private copy of an idle OSTree repository can have its
    # zero-byte local advisory lock removed. It is not served metadata.
    # The computed uncompressed cache is local-only, never served. Reject any
    # unexpected entry before removing it from the fresh idle copy.
    root=Path(root)
    lock=root/".lock"
    if lock.exists() or lock.is_symlink():
        need(not lock.is_symlink() and lock.is_file() and lock.stat().st_size==0 and lock.stat().st_nlink==1,"unexpected local OSTree .lock")
        lock.unlink()
        print("Excluded exact empty local OSTree advisory lock (.lock).")
    cache=root/"uncompressed-objects-cache"
    if cache.exists() or cache.is_symlink():
        need(not cache.is_symlink() and cache.is_dir(),"unexpected local OSTree cache")
        dirs=[];files=[]
        for prefix in cache.iterdir():
            need(not prefix.is_symlink() and prefix.is_dir() and re.fullmatch(r"[0-9a-f]{2}",prefix.name),"unexpected local OSTree cache prefix")
            dirs.append(prefix)
            for entry in prefix.iterdir():
                need(not entry.is_symlink() and entry.is_file() and entry.stat().st_nlink==1 and re.fullmatch(r"[0-9a-f]{62}\.file",entry.name),"unexpected local OSTree cache object")
                files.append(entry)
        for entry in files: entry.unlink()
        for prefix in dirs: prefix.rmdir()
        cache.rmdir()
        print("Excluded validated local OSTree cache objects:",len(files))

def restore_local_repo_dirs(root):
    # Regular-file-only transport deliberately omits empty operational dirs.
    # OSTree 2024.1 ostree-repo.c defines these exact state dirs at init.
    # Restore only absent or empty local dirs, never a remote ref or object.
    root=Path(root)
    need(root.is_dir() and not root.is_symlink(),"invalid repository root")
    for name in ("tmp","extensions","state","refs/remotes","refs/mirrors"):
        target=root/name
        need(target.parent.is_dir() and not target.parent.is_symlink(),"invalid state parent")
        if target.exists() or target.is_symlink():
            need(target.is_dir() and not target.is_symlink() and not any(target.iterdir()),"unexpected local repository state")
        else: target.mkdir()

def validate_repo(root, signed):
    root=Path(root)
    listing=inventory(root)
    for name in listing:
        need(name in REPO_FIXED or any(pattern.fullmatch(name) for pattern in REPO_PATHS),"unexpected repository file: "+name)
    need({"config","summary","summary.idx","refs/heads/"+APP_REF} <= set(listing),"missing required repository file")
    cfg=configparser.ConfigParser(interpolation=None)
    need(cfg.read(root/"config") and set(cfg.sections())=={"core"},"unexpected repository configuration sections")
    core=cfg["core"]
    need(core.get("mode")=="archive-z2" and core.get("repo_version")=="1","unexpected OSTree repository format")
    allowed={"mode","repo_version","min-free-space-percent","min-free-space-size","indexed-deltas"}
    need(set(core) <= allowed,"unexpected repository configuration keys: "+",".join(sorted(set(core)-allowed)))
    if "indexed-deltas" in core: need(core.getboolean("indexed-deltas"),"unexpected indexed-deltas configuration")
    commit=(root/"refs/heads"/APP_REF).read_text().strip()
    need(re.fullmatch(r"[0-9a-f]{64}",commit),"invalid app ref")
    object_base="objects/"+commit[:2]+"/"+commit[2:]
    need(object_base+".commit" in listing,"missing referenced app commit")
    if signed is True:
        idx=digest(root/"summary.idx")
        need({"summary.sig",object_base+".commitmeta","summaries/"+idx+".idx.sig"} <= set(listing),"missing signed summary/index/commit")
    elif signed is False:
        need("summary.sig" not in listing and "summary.idx.sig" not in listing and not any(name.endswith(".idx.sig") or name.endswith(".commitmeta") for name in listing),"unsigned transfer unexpectedly contains trust metadata")
    return commit

def validate_shape(root, kind, signed_receipt=True):
    root=Path(root)
    listing=inventory(root)
    top={PurePosixPath(name).parts[0] for name in listing}
    if kind=="transfer":
        need(top=={"repo","payload.json","build.json"},"unsigned transfer paths differ")
        commit=validate_repo(root/"repo",False)
    elif kind=="site":
        expected={"repo","payload.json",".nojekyll","pdesktop-test.flatpakrepo","pdesktop-test.flatpakref","pdesktop-test-public.asc"}
        if signed_receipt: expected|={"release-receipt.json","release-receipt.json.sig"}
        need(top==expected,"signed site paths differ")
        commit=validate_repo(root/"repo",True)
    else:
        raise ValueError("invalid shape")
    for name in top-{"repo"}:
        need((root/name).is_file(),"unexpected directory instead of file")
    return commit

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
    if mode=="normalize-local-repo": normalize_local_repo(sys.argv[2])
    elif mode=="restore-local-repo-dirs": restore_local_repo_dirs(sys.argv[2])
    elif mode=="validate-transfer": print(validate_shape(sys.argv[2],"transfer"))
    elif mode=="validate-site": print(validate_shape(sys.argv[2],"site"))
    elif mode=="inventory": print(json.dumps(inventory(sys.argv[2]),sort_keys=True))
    elif mode=="archive": print(archive(sys.argv[2],sys.argv[3]))
    elif mode=="extract": print(json.dumps(extract(sys.argv[2],sys.argv[3],sys.argv[4]),sort_keys=True))
    else: raise SystemExit("unknown mode")
