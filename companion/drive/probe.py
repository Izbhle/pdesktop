#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Host harness; only synthetic fixtures, no tokens in output or arguments."""
import base64
import http.client
import json
import os
import secrets
import select
import socket
import subprocess
import sys
import xml.etree.ElementTree as ET
from urllib.parse import quote

app = "io.github.izbhle.pdesktop.DriveReadiness"
token = secrets.token_urlsafe(32)
auth = "Basic " + base64.b64encode(("test:" + token).encode()).decode()
p = subprocess.Popen(["flatpak", "run", "--user", app], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
def check(name, flag):
    if not flag:
        raise RuntimeError("FAIL " + name)
    print("PASS " + name, flush=True)

try:
    p.stdin.write(token + "\n")
    p.stdin.flush()
    if not select.select([p.stdout], [], [], 30)[0]:
        raise RuntimeError("fixture startup timeout")
    try:
        info = json.loads(p.stdout.readline())
    except (ValueError, TypeError):
        raise RuntimeError("fixture startup did not return expected metadata") from None
    port = info["port"]
    check("actual listener IPv4 loopback only", info["host"] == "127.0.0.1")
    check("actual Flatpak private mount/shared network", info["flatpak"] and
          info["mnt"] != os.readlink("/proc/self/ns/mnt") and
          info["net"] == os.readlink("/proc/self/ns/net"))
    def req(method, path="/", credential=auth, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        h = dict(headers or {})
        if credential:
            h["Authorization"] = credential
        try:
            c.request(method, path, headers=h)
            r = c.getresponse()
            return r.status, dict(r.getheaders()), r.read()
        finally:
            c.close()
    check("no auth denied", req("GET", credential=None)[0] == 401)
    check("wrong auth denied", req("PROPFIND", credential="Basic wrong")[0] == 401)
    check("OPTIONS authenticated", req("OPTIONS")[0] == 200)
    check("Depth 0 root", len(ET.fromstring(req("PROPFIND", headers={"Depth":"0"})[2])) == 1)
    check("Depth 1 root listing", len(ET.fromstring(req("PROPFIND", headers={"Depth":"1"})[2])) == 3)
    nested = req("PROPFIND", "/Nested/", headers={"Depth":"1"})
    check("nested Unicode listing", nested[0] == 207 and "Grüße #1.txt" in nested[2].decode())
    check("Depth infinity denied", req("PROPFIND")[0] == 403)
    path = "/Nested/" + quote("Grüße #1.txt")
    check("HEAD content length", req("HEAD", path)[1]["Content-Length"] == "8")
    check("GET payload", req("GET", path)[2] == b"fixture\n")
    check("large GET exact bytes", req("GET", "/large.bin")[2] == b"x"*131072)
    check("range GET", req("GET", "/large.bin", headers={"Range":"bytes=10-19"})[2] == b"x"*10)
    for malformed in ("0-1","bytes=0-1,2-3","bytes=9-1","bytes=-3"):
        check("unsupported range rejected", req("GET","/large.bin",headers={"Range":malformed})[0]==416)
    check("missing path denied", req("GET", "/notfound")[0] == 404)
    for attack in ("/../large.bin", "/Nested/%2e%2e/large.bin", "/Nested/%252e%252e/large.bin",
                   "/Nested/%5C..", "/large.bin?secret=x"):
        check("invalid path " + attack, req("GET", attack)[0] == 400)
    for method in ("PUT","DELETE","MOVE","MKCOL","COPY"):
        check(method + " denied", req(method, path)[0] == 405)
    check("unexpected Host denied", req("GET", path, headers={"Host":"evil.example"})[0] == 400)
    check("fixture unchanged", req("GET", path)[2] == b"fixture\n" and
          len(ET.fromstring(req("PROPFIND", headers={"Depth":"1"})[2])) == 3)
    # KIO receives only benign local URL via argv and synthetic token via private stdin.
    # Do not echo arbitrary subprocess output, even on failure.
    try:
        kio = subprocess.run([sys.argv[1], f"webdav://127.0.0.1:{port}/", sys.argv[2]],
                             input=token+"\n", text=True, capture_output=True, timeout=45,
                             env={**os.environ, "QT_QPA_PLATFORM":"offscreen"})
        markers = ("PASS authenticated host KIO list nested Unicode fixture",
                   "PASS authenticated host KIO stat exact size",
                   "PASS authenticated host KIO copy exact fixture bytes")
        check("no token in KIO output", token not in kio.stdout+kio.stderr and auth not in kio.stdout+kio.stderr)
        for marker in markers:
            if marker in kio.stdout.splitlines():
                print(marker)
        if kio.returncode != 0 or not all(m in kio.stdout.splitlines() for m in markers):
            raise RuntimeError("authenticated KIO not verified; exit stage=" + str(kio.returncode) + "; no credential downgrade")
    except subprocess.TimeoutExpired:
        raise RuntimeError("authenticated KIO timed out; no credential downgrade") from None
finally:
    subprocess.run(["flatpak", "kill", app], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    try:
        out, err = p.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
        out, err = p.communicate(timeout=5)
    check("ephemeral token absent from gateway output", token not in out+err and auth not in out+err)
    if "port" in locals():
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
        except ConnectionRefusedError:
            print("PASS stopped gateway revoked access")
        else:
            raise RuntimeError("gateway still accepting connections after stop")
print("RESULT: installed synthetic companion CLI adapter and authenticated host KIO verified; real Proton, Dolphin GUI/physical Plasma not tested.")
