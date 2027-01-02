# SPDX-License-Identifier: GPL-3.0-or-later
"""Deterministic independent baseline/retention path rejection."""
import tempfile,unittest
from pathlib import Path
from test_store_gate import Denied
from test_store_update_baseline import validate_path
from test_store_update_artifact import retain
class UpdateTests(unittest.TestCase):
    def test_baseline_paths(self):
        for path in (".nojekyll","repo/summary","repo/objects/aa/"+("b"*62)+".commitmeta","pdesktop-test-public.asc"):
            self.assertEqual(validate_path(path).as_posix(),path)
        for path in ("../escape","/absolute","repo/../secret","repo/config/other","repo/refs/remotes/foreign","repo/private-keys-v1.d/key","index.html","repo//summary","unexpected"):
            with self.assertRaises(Denied): validate_path(path)
    def test_immutable_retention_and_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);old=root/"old";new=root/"new";old.mkdir();new.mkdir()
            oldfile=old/"objects/aa/old.commitmeta";oldfile.parent.mkdir(parents=True);oldfile.write_bytes(b"synthetic immutable old signature")
            (old/"summary").write_bytes(b"old mutable")
            (new/"summary").write_bytes(b"new mutable")
            retain(old,new)
            target=new/"objects/aa/old.commitmeta"
            self.assertEqual(target.read_bytes(),oldfile.read_bytes())
            self.assertEqual((new/"summary").read_bytes(),b"new mutable")
            target.write_bytes(b"changed")
            with self.assertRaises(Denied): retain(old,new)
if __name__=="__main__":unittest.main()
