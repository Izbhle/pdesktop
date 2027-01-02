# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from adapter import Adapter,Rejected
class Tests(unittest.TestCase):
    def test_exact(self):
        a=Adapter();path,item=a.resolve("/Nested/Grüße #1.txt")
        self.assertEqual(item["uid"],"vol~file");self.assertEqual(a.download(path,item),b"fixture\n")
    def test_invalid(self):
        for mode in ("bad-json","duplicate","bad-name","bad-uid","unknown-size","doc","large-output"):
            with self.subTest(mode=mode),self.assertRaises(Rejected):
                Adapter(mode).resolve("/Nested/Grüße #1.txt")
    def test_transfer(self):
        for mode in ("revision-change","symlink","hardlink","multiple","skipped","failed","oversize","bad-bytes"):
            with self.subTest(mode=mode),self.assertRaises((Rejected,OSError)):
                a=Adapter(mode);p,i=a.resolve("/Nested/Grüße #1.txt");a.download(p,i)
    def test_path(self):
        for p in ("/../Nested","/Nested/%2e%2e","/Nested/\\x","/Nested//Grüße #1.txt"):
            with self.subTest(path=p),self.assertRaises(Rejected):Adapter().resolve(p)
        with self.assertRaises(FileNotFoundError):Adapter().resolve("/Nested/GRÜßE #1.txt")
if __name__=="__main__":unittest.main()
