#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Strict prior-object retention checks for a forward-only unsigned transfer."""
import sys,shutil,re,json
from pathlib import Path
from test_store_artifact import inventory,validate_repo,digest
from test_store_gate import need
IMMUTABLE_PREFIX=("objects/","deltas/","summaries/","delta-indexes/")
def immutable(root):
    return {name:value for name,value in inventory(root).items() if name.startswith(IMMUTABLE_PREFIX)}
def retain(old,new):
    old,new=Path(old),Path(new)
    before=immutable(old)
    after=inventory(new)
    for name,value in before.items():
        target=new/name
        if name not in after:
            target.parent.mkdir(parents=True,exist_ok=True)
            with (old/name).open("rb") as src,target.open("xb") as dst: shutil.copyfileobj(src,dst)
        else:
            need(after[name]==value,"immutable prior repo byte changed: "+name)
    final=inventory(new)
    need(all(final.get(name)==value for name,value in before.items()),"prior immutable inventory differs")
    print("Retained exact prior immutable repository inventory:",len(before),"files")
    return before
def validate_unsigned(old,new):
    old,new=Path(old),Path(new)
    previous=validate_repo(old,True)
    candidate=validate_repo(new,None)
    need(candidate!=previous,"forward commit did not change")
    listing=inventory(new);before=immutable(old)
    need(all(listing.get(name)==value for name,value in before.items()),"prior immutable objects not preserved")
    commitmeta="objects/"+candidate[:2]+"/"+candidate[2:]+".commitmeta"
    need(commitmeta not in listing,"new commit is unexpectedly signed")
    need("summary.sig" not in listing and "summary.idx.sig" not in listing,"unsigned current summary contains stale signature")
    # Old immutable commit/index signatures may remain; no new signature
    # artifact may enter the secret-free transfer.
    need(all(name in before for name in listing if name.endswith((".commitmeta",".idx.sig"))),"unexpected new signature")
    print("Verified unsigned forward candidate with exact retained signed history:",previous,candidate)
    return candidate
if __name__=="__main__":
    if sys.argv[1]=="copy":
        src,dest=map(Path,sys.argv[2:4]);dest.mkdir(exist_ok=False)
        for name in inventory(src):
            target=dest/name;target.parent.mkdir(parents=True,exist_ok=True)
            with (src/name).open("rb") as a,target.open("xb") as b: shutil.copyfileobj(a,b)
    elif sys.argv[1]=="retain": retain(sys.argv[2],sys.argv[3])
    elif sys.argv[1]=="validate": print(validate_unsigned(sys.argv[2],sys.argv[3]))
    else: raise SystemExit("unknown mode")
