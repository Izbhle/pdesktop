#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local-only HTTP server, payload/descriptor/size receipts."""
import base64
import configparser
import hashlib
import http.server
import json
from pathlib import Path
import sys

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

mode = sys.argv[1]
if mode == "serve":
    root, portfile = map(Path, sys.argv[2:])
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        portfile.write_text(str(server.server_port))
        server.serve_forever()
elif mode == "payload":
    root = Path(sys.argv[2])
    items = {}
    for p in sorted((root / "files").rglob("*")):
        name = str(p.relative_to(root))
        if name == "files/.ref":  # Flatpak's own deployment lock, not app payload.
            continue
        if p.is_symlink():
            items[name] = {"symlink": str(p.readlink())}
        elif p.is_file():
            items[name] = {"sha256": digest(p), "size": p.stat().st_size}
    items["metadata"] = {"sha256": digest(root / "metadata")}
    assert "files/bin/pdesktop" in items
    assert "files/share/doc/pdesktop/LICENSE" in items
    assert "files/share/doc/pdesktop/NOTICE.md" in items
    assert "files/share/metainfo/io.github.izbhle.pdesktop.Dev.metainfo.xml" in items
    assert "files/share/icons/hicolor/128x128/apps/io.github.izbhle.pdesktop.Dev.png" in items
    print(json.dumps(items, sort_keys=True))
elif mode == "size":
    root = Path(sys.argv[2])
    files = [p for p in root.rglob("*") if p.is_file()]
    assert all(not p.is_symlink() for p in root.rglob("*")), "No symlinks in served tree"
    delta = [p for p in files if "deltas" in p.relative_to(root).parts]
    print(json.dumps({"files": len(files), "bytes": sum(p.stat().st_size for p in files),
                      "maxFile": max(p.stat().st_size for p in files),
                      "deltaFiles": len(delta), "deltaBytes": sum(p.stat().st_size for p in delta)}, sort_keys=True))
elif mode == "descriptor":
    path, keyfile = map(Path, sys.argv[2:4])
    url = sys.argv[4]
    kind = sys.argv[5]
    config = configparser.ConfigParser(interpolation=None)
    assert config.read(path)
    section = "Flatpak Repo" if kind == "repo" else "Flatpak Ref"
    fields = config[section]
    assert fields["Url"] == url and fields["Title"] == "PDesktop local proof"
    assert fields.get("DefaultBranch", fields.get("Branch")) == "test"
    assert not any(key in fields for key in ("CollectionID", "DeployCollectionID", "DeploySideloadCollectionID"))
    if kind == "ref":
        assert fields["Name"] == "io.github.izbhle.pdesktop.Dev"
        assert not fields.getboolean("IsRuntime")
        assert fields["RuntimeRepo"] == "https://flathub.org/repo/flathub.flatpakrepo"
    assert base64.b64decode(fields["GPGKey"], validate=True) == keyfile.read_bytes(), "Unexpected descriptor public key"
    print("Descriptor metadata and trusted public-key bytes match:", kind)
elif mode == "remote":
    config = configparser.ConfigParser(interpolation=None)
    assert config.read(sys.argv[2])
    fields = config['remote "' + sys.argv[3] + '"']
    assert fields.getboolean("gpg-verify") and fields.getboolean("gpg-verify-summary")
    assert not fields.get("collection-id")
    assert fields["url"] == sys.argv[4]
    print("Client exact signed remote URL and commit/summary GPG verification enabled.")
else:
    raise SystemExit("Unknown evidence mode")
