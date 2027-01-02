# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic CLI-shaped process, never contacts any service."""
import hashlib,json,os,resource,sys
from pathlib import Path
mode, group, op, path, *args=sys.argv[1:]
assert group=="filesystem" and op in ("list","info","download") and args[-1]=="--json"
resource.setrlimit(resource.RLIMIT_FSIZE,(1024*1024,1024*1024))
def item(uid,parent,name,kind,data=None):
    v={"uid":uid,"parentUid":parent,"name":{"ok":True,"value":name},"type":kind}
    if data is not None:
        v.update(mediaType="application/octet-stream",activeRevision={"claimedSize":len(data),
                 "claimedDigests":{"sha1":hashlib.sha1(data).hexdigest(),"sha1Verified":True}})
    return v
root="/my-files"; nested=root+"/vol~nested"; child=nested+"/vol~file"; large=root+"/vol~large"
nodes={nested:item("vol~nested","vol~root","Nested","folder"),
       child:item("vol~file","vol~nested","Grüße #1.txt","file",b"fixture\n"),
       large:item("vol~large","vol~root","large.bin","file",b"x"*131072)}
data={child:b"fixture\n",large:b"x"*131072}
if mode=="bad-json": print("{");sys.exit()
if mode=="large-output": print("x"*(1024*1024+1));sys.exit()
if op=="list":
    rows=[v for k,v in nodes.items() if k.rsplit("/",1)[0]==path]
    if mode=="duplicate" and rows: rows.append(rows[0].copy())
    if mode=="bad-name" and rows: rows[0]["name"]={"ok":True,"value":"../escape"}
    if mode=="bad-uid" and rows: rows[0]["uid"]="--bad"
    if mode=="unknown-size" and path==nested: rows[0]["activeRevision"].pop("claimedSize")
    if mode=="doc" and path==nested: rows[0]["mediaType"]="application/vnd.proton.doc"
    print(json.dumps(rows,ensure_ascii=False))
elif op=="info":
    if mode=="revision-change-after": nodes[path]["activeRevision"]["claimedModificationTime"]="changed"
    print(json.dumps(nodes[path],ensure_ascii=False))
else:
    target=Path(args[0])/nodes[path]["name"]["value"]
    payload=data[path]
    if mode=="symlink": target.symlink_to("/dev/null")
    elif mode=="hardlink":
        sibling=target.parent.parent/"fixture-backing";sibling.write_bytes(payload);os.link(sibling,target)
    else:
        target.write_bytes(b"badbytes" if mode=="bad-bytes" else (payload+b"x" if mode=="oversize" else payload))
        if mode=="multiple": target.with_name("extra").write_bytes(b"x")
    print(json.dumps({"transferredItems":1,"transferredBytes":len(payload),"skippedItems":1 if mode=="skipped" else 0,
                      "failedItems":1 if mode=="failed" else 0,"failures":[]}))
