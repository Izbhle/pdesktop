# SPDX-License-Identifier: GPL-3.0-or-later
import io, tarfile, tempfile, unittest
from pathlib import Path
from test_store_recovery import unpack_pages
from test_store_gate import Denied
class RecoveryTests(unittest.TestCase):
    def test_strict_pages_tar(self):
        for kind,name in (("normal","./.nojekyll"),("normal","./repo/file"),("symlink","link"),("hardlink","link"),("normal","../escape"),("normal","/absolute"),("duplicate","file")):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp); archive=root/"test.tar"
                with tarfile.open(archive,"w") as tar:
                    item=tarfile.TarInfo(name)
                    if kind=="symlink": item.type=tarfile.SYMTYPE;item.linkname="other";tar.addfile(item)
                    elif kind=="hardlink": item.type=tarfile.LNKTYPE;item.linkname="other";tar.addfile(item)
                    else:
                        item.size=1;tar.addfile(item,io.BytesIO(b"x"))
                        if kind=="duplicate": tar.addfile(item,io.BytesIO(b"x"))
                if kind=="normal" and name.startswith("./"):
                    self.assertEqual(len(unpack_pages(archive,root/"out")),1)
                else:
                    with self.assertRaises((Denied,FileExistsError)): unpack_pages(archive,root/"out")
    def test_control_workflow_is_deployment_only(self):
        w=Path(".github/workflows/test-store-recovery.yml").read_text()
        for bad in ("pull_request_target","workflow_dispatch:","push:","pull_request:","secrets.","contents: write","pdesktop-test-signing","build-sign","flatpak-builder"):
            self.assertNotIn(bad,w)
        self.assertIn("issue_comment:\n    types: [created]",w)
        self.assertEqual(w.count("pages: write"),1)
        self.assertEqual(w.count("id-token: write"),1)
        self.assertIn("needs: [verify, revalidate]",w)
        self.assertIn("name: github-pages",w)
if __name__=="__main__": unittest.main()
