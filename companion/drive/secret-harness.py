# SPDX-License-Identifier: GPL-3.0-or-later
import os,secrets,subprocess
from pathlib import Path
APP="io.github.izbhle.pdesktop.DriveReadiness"
OTHER=APP+".Other"
token=secrets.token_urlsafe(48)
def operation(app,op,provided=False,denied=False):
    cmd="bun" if backend=="bun" else "libsecret-probe"
    args=["flatpak","run","--user","--unshare=network","--command="+cmd]
    if denied:args.append("--no-talk-name=org.freedesktop.portal.Desktop")
    args.append(app)
    if backend=="bun": args.append("/app/share/drive-readiness/secret-probe.ts")
    args.append(op)
    try:
        p=subprocess.run(args,input=((token+"\n").encode() if provided else b""),capture_output=True,timeout=20)
    except subprocess.TimeoutExpired as e:
        if token.encode() in (e.stdout or b"")+(e.stderr or b""):raise RuntimeError("secret output leakage")
        return "timeout"
    if token.encode() in p.stdout+p.stderr: raise RuntimeError("secret output leakage")
    if p.returncode==0 and p.stdout.strip()==b"SECRET_OK": return "ok"
    if p.returncode==3 and p.stdout.strip()==b"SECRET_BLOCKED":return "api-blocked"
    raise RuntimeError("unexpected Flatpak/secret probe failure (not credential evidence)")
def plaintext():
    count=0; needle=token.encode()
    for app in (APP,OTHER):
        root=Path.home()/".var"/"app"/app
        if not root.exists(): continue
        for p in root.rglob("*"):
            if p.is_file() and not p.is_symlink():
                count+=1
                with p.open("rb") as stream:
                    tail=b""
                    while chunk:=stream.read(65536):
                        buf=tail+chunk
                        if needle in buf:raise RuntimeError("synthetic secret plaintext leakage")
                        tail=buf[-len(needle)+1:]
    return count
for backend in ("libsecret","bun"):
    token=secrets.token_urlsafe(48)
    try:
        first=operation(APP,"set",True)
        if first!="ok":
            count=plaintext()
            print("BLOCKED actual installed "+backend+" keychain storage: "+first+"; real login disabled; no fallback")
            print("Fixture files scanned for literal token: "+str(count))
        else:
            if operation(APP,"equal",True)!="ok":raise RuntimeError("secret restart did not verify")
            print("PASS synthetic "+backend+" secret survives process restart")
            if operation(OTHER,"absent")!="ok":raise RuntimeError("other app isolation unverified")
            print("PASS different app ID cannot access synthetic "+backend+" secret")
            if operation(APP,"equal",True,denied=True)!="api-blocked":raise RuntimeError("portal denial did not produce exact API failure")
            print("PASS denied portal access fails closed for "+backend)
            count=plaintext()
            if count==0:raise RuntimeError("fixture data scan vacuous")
            print("PASS no literal token in "+str(count)+" scanned regular fixture app files for "+backend)
            if operation(APP,"delete")!="ok" or operation(APP,"absent")!="ok":raise RuntimeError("secret deletion unverified")
            print("PASS deletion verified in fresh process for "+backend)
            print("RESULT synthetic installed "+backend+" keychain path verified; real CLI auth and physical KDE storage not verified")
    finally:
        operation(APP,"delete");operation(OTHER,"delete")
