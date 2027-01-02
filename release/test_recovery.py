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
    def test_historical_readiness_lookup_uses_scoped_token_and_skips_unrelated_main(self):
        import json,os
        from unittest.mock import patch
        import test_store_absence
        prior={"number":23,"user":{"id":5260595},"base":{"ref":"main","repo":{"id":1520474093}},"head":{"repo":{"id":1520474093}},"merged":True,"merge_commit_sha":"a"*40}
        with tempfile.TemporaryDirectory() as tmp:
            event=Path(tmp)/"event.json";event.write_text("{}")
            env={"GITHUB_REPOSITORY_ID":"1520474093","GITHUB_REPOSITORY_OWNER_ID":"5260595","GITHUB_EVENT_NAME":"push","GITHUB_REF":"refs/heads/main","GITHUB_SHA":"b"*40,"GITHUB_EVENT_PATH":str(event),"GH_TOKEN":"synthetic-read-only"}
            with patch.dict(os.environ,env,clear=True),patch.object(test_store_absence,"fetch",return_value=json.dumps(prior).encode()) as call:
                test_store_absence.main()
                call.assert_called_once_with(test_store_absence.API+"/pulls/23","synthetic-read-only")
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
