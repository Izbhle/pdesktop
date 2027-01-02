# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only synthetic CLI adapter. No real CLI executable can be selected."""
import hashlib
import json
import os
import re
import selectors
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

MAX_BYTES = 1024 * 1024
MAX_LIST = 256
UID = re.compile(r"[A-Za-z0-9_-]{1,128}~[A-Za-z0-9_-]{1,128}\Z")
FIXTURE = Path(__file__).with_name("fake_cli.py")
class Rejected(Exception):
    pass

def require(condition):
    if not condition:
        raise Rejected("unsupported or invalid fixture result")

def valid_name(value):
    return (isinstance(value, str) and 0 < len(value.encode("utf-8")) <= 255
            and value not in (".", "..") and not any(c in value for c in "/\\%")
            and not any(ord(c) < 32 or ord(c) == 127 for c in value))

def parse_item(obj):
    require(isinstance(obj, dict))
    uid, parent, name, kind = (obj.get(k) for k in ("uid","parentUid","name","type"))
    require(isinstance(uid,str) and UID.fullmatch(uid) and isinstance(parent,str) and UID.fullmatch(parent))
    require(isinstance(name,dict) and name.get("ok") is True and valid_name(name.get("value")))
    require(kind in ("file","folder"))
    revision = obj.get("activeRevision")
    if kind == "file":
        require(obj.get("mediaType") == "application/octet-stream")
        require(isinstance(revision,dict) and type(revision.get("claimedSize")) is int
                and 0 <= revision["claimedSize"] <= MAX_BYTES)
        digests = revision.get("claimedDigests")
        require(isinstance(digests,dict) and isinstance(digests.get("sha1"),str)
                and re.fullmatch(r"[a-f0-9]{40}",digests["sha1"]) and digests.get("sha1Verified") is True)
    return {"uid":uid,"parent":parent,"name":name["value"],"type":kind,"revision":revision}

class Adapter:
    def __init__(self, mode="normal"):
        require(mode in ("normal","bad-json","duplicate","bad-name","unknown-size","doc","bad-uid",
                         "revision-change","revision-change-after","symlink","hardlink","multiple","skipped","failed","oversize","bad-bytes","large-output"))
        self.mode=mode

    def _invoke(self, op, path, destination=None):
        require(op in ("list","info","download"))
        require(path == "/my-files" or (path.startswith("/my-files/") and
                all(UID.fullmatch(v) for v in path.split("/")[2:])))
        require((op == "download") == (destination is not None))
        args=[sys.executable,str(FIXTURE),self.mode,"filesystem",op,path]
        if destination is not None:
            args.append(str(destination))
        args.append("--json")
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                           env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"})
        data=bytearray()
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(p.stdout,selectors.EVENT_READ)
                deadline=time.monotonic()+5
                while True:
                    remain=deadline-time.monotonic()
                    require(remain>0 and sel.select(remain))
                    chunk=os.read(p.stdout.fileno(),min(65536,MAX_BYTES+1-len(data)))
                    if not chunk: break
                    data.extend(chunk)
                    require(len(data)<=MAX_BYTES)
            require(p.wait(timeout=max(.01,deadline-time.monotonic()))==0)
            def unique(pairs):
                result={}
                for k,v in pairs:
                    require(k not in result)
                    result[k]=v
                return result
            return json.loads(data,object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(Rejected("nonfinite JSON")))
        except (ValueError,TypeError,subprocess.TimeoutExpired,OSError) as exc:
            raise Rejected("fixture command failed") from None
        finally:
            if p.poll() is None: p.kill()
            p.wait()
            p.stdout.close()

    def list(self, path, parent):
        result=self._invoke("list",path)
        require(isinstance(result,list) and len(result)<=MAX_LIST)
        out=[parse_item(x) for x in result]
        names=set(); uids=set()
        for item in out:
            key=unicodedata.normalize("NFC",item["name"]).casefold()
            require(item["parent"]==parent and key not in names and item["uid"] not in uids)
            names.add(key); uids.add(item["uid"])
        return out

    def resolve(self, display_path):
        require(isinstance(display_path,str) and display_path.startswith("/") and len(display_path)<=2048)
        parts=[] if display_path=="/" else display_path.strip("/").split("/")
        require(len(parts)<=12 and all(valid_name(v) for v in parts))
        path="/my-files"; parent="vol~root"
        item={"uid":parent,"parent":None,"name":"/","type":"folder","revision":None}
        for name in parts:
            require(item["type"]=="folder")
            hits=[v for v in self.list(path,parent) if v["name"]==name]
            if not hits: raise FileNotFoundError
            item=hits[0]; parent=item["uid"]; path+="/"+parent
        require(not display_path.endswith("/") or item["type"]=="folder")
        return path,item

    def info(self,path,item):
        if path=="/my-files": return item
        actual=parse_item(self._invoke("info",path))
        require(actual==item)
        return actual

    def download(self,path,item):
        require(item["type"]=="file")
        before=self.info(path,item)
        size=before["revision"]["claimedSize"]
        # Private fresh dir, no persistent offline cache or output exposed until verified.
        with tempfile.TemporaryDirectory(prefix="drive-readiness-",ignore_cleanup_errors=False) as d:
            os.chmod(d,0o700)
            target=Path(d)/"download"
            target.mkdir(mode=0o700)
            summary=self._invoke("download",path,target)
            require(isinstance(summary,dict) and all(type(summary.get(k)) is int for k in
                ("transferredItems","transferredBytes","skippedItems","failedItems")))
            require(summary["transferredItems"]==1 and summary["transferredBytes"]==size
                    and summary["skippedItems"]==0 and summary["failedItems"]==0 and summary.get("failures")==[])
            entries=list(os.scandir(target))
            require(len(entries)==1 and entries[0].name==before["name"])
            try:
                fd=os.open(entries[0].path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            except OSError:
                raise Rejected("unsafe fixture output") from None
            try:
                ident=os.fstat(fd)
                require(stat.S_ISREG(ident.st_mode) and ident.st_nlink==1 and ident.st_size==size)
                with os.fdopen(fd,"rb",closefd=False) as stream:
                    data=stream.read(MAX_BYTES+1)
                require(len(data)==size and hashlib.sha1(data).hexdigest()==before["revision"]["claimedDigests"]["sha1"])
            finally:
                os.close(fd)
            if self.mode=="revision-change": self.mode="revision-change-after"
            require(self.info(path,item)==before)
            return data
