#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic read-only fixture; never access any host data or external services."""
import base64
import hmac
import json
import os
import sys
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

ROOT = {"/": None, "/Nested/": None, "/Nested/Grüße #1.txt": b"fixture\n",
        "/large.bin": b"x" * 131072}
TOKEN = sys.stdin.readline().strip()
if len(TOKEN) < 32 or not os.path.isfile("/.flatpak-info"):
    raise SystemExit("fixture must receive a generated token over stdin inside Flatpak")
AUTH = "Basic " + base64.b64encode(("test:" + TOKEN).encode()).decode()

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Never log request paths, headers, or secrets. Only method and status.
        pass

    def send(self, status, data=b"", headers=None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def serve(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send(400)
        if not hmac.compare_digest(self.headers.get("Authorization", ""), AUTH):
            return self.send(401, headers={"WWW-Authenticate": 'Basic realm="Synthetic Drive"'})
        if self.command not in ("OPTIONS", "PROPFIND", "HEAD", "GET"):
            return self.send(405, headers={"Allow": "OPTIONS, PROPFIND, HEAD, GET"})
        parsed = urlsplit(self.path)
        p = unquote(parsed.path)
        if (parsed.scheme or parsed.netloc or parsed.query or
                any(i in (".", "..") for i in p.split("/")) or
                "\\" in p or "\0" in p or "%" in p):
            return self.send(400)
        if p not in ROOT and p + "/" in ROOT:
            p += "/"
        if p not in ROOT:
            return self.send(404)
        if self.command == "OPTIONS":
            return self.send(200, headers={"Allow": "OPTIONS, PROPFIND, HEAD, GET", "DAV": "1"})
        if self.command == "PROPFIND":
            depth = self.headers.get("Depth", "infinity")
            if depth not in ("0", "1"):
                return self.send(403)
            names = [p]
            if depth == "1" and ROOT[p] is None:
                names.extend(x for x in ROOT if x != p and x.startswith(p)
                             and "/" not in x[len(p):].rstrip("/"))
            ns = "{DAV:}"
            doc = ET.Element(ns + "multistatus")
            for x in names:
                response = ET.SubElement(doc, ns + "response")
                ET.SubElement(response, ns + "href").text = quote(x, safe="/")
                ps = ET.SubElement(response, ns + "propstat")
                prop = ET.SubElement(ps, ns + "prop")
                ET.SubElement(prop, ns + "displayname").text = x.rstrip("/").split("/")[-1] or "/"
                rt = ET.SubElement(prop, ns + "resourcetype")
                if ROOT[x] is None:
                    ET.SubElement(rt, ns + "collection")
                else:
                    ET.SubElement(prop, ns + "getcontentlength").text = str(len(ROOT[x]))
                    ET.SubElement(prop, ns + "getcontenttype").text = "application/octet-stream"
                ET.SubElement(prop, ns + "getlastmodified").text = "Fri, 01 Jan 2027 00:00:00 GMT"
                ET.SubElement(ps, ns + "status").text = "HTTP/1.1 200 OK"
            return self.send(207, ET.tostring(doc, encoding="utf-8"), {"Content-Type": "application/xml"})
        data = ROOT[p]
        if data is None:
            return self.send(405)
        hdr = {"Accept-Ranges": "bytes", "Content-Type": "application/octet-stream"}
        if rng := self.headers.get("Range"):
            try:
                a, b = rng.removeprefix("bytes=").split("-")
                a = int(a)
                b = int(b) if b else len(data)-1
                if a < 0 or b < a or a >= len(data):
                    raise ValueError()
                b = min(b, len(data)-1)
                hdr["Content-Range"] = f"bytes {a}-{b}/{len(data)}"
                return self.send(206, data[a:b+1], hdr)
            except ValueError:
                return self.send(416)
        return self.send(200, data, hdr)

    do_OPTIONS = do_PROPFIND = do_HEAD = do_GET = serve
    do_PUT = do_DELETE = do_MOVE = do_MKCOL = do_COPY = serve

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
print(json.dumps({"host": server.socket.getsockname()[0], "port": server.server_port,
                  "mnt": os.readlink("/proc/self/ns/mnt"), "net": os.readlink("/proc/self/ns/net"),
                  "flatpak": True}), flush=True)
server.serve_forever()
