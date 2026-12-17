"""Image checks use isolated fixtures, no network, model or external notes."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hybrid
from knowledge import plan
from core.media import fingerprint, split_images, searchable


class Media(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.note = self.base/"old.md"
        self.draft = self.base/"draft.md"
        (self.base/"a.png").write_bytes(b"content A")
        (self.base/"b.png").write_bytes(b"content B")
        (self.base/"copy.png").write_bytes(b"content A")

    def compare(self, old, new, enabled=True):
        self.note.write_text(old, encoding="utf8")
        self.draft.write_text(new, encoding="utf8")
        return plan(self.note,self.draft,image_hashes=enabled)["items"][0]

    def test_related_paths(self):
        row = self.compare("![甲](img/figure1.png)", "![乙](img/figure2.png)")
        self.assertEqual(row["action"],"review")
        self.assertFalse(row["candidates"])

    def test_cross_chapter_caption(self):
        row = self.compare("# 甲章\n## 示意图\n![图](a.png)", "# 乙章\n## 示意图\n![图](copy.png)")
        self.assertEqual(row["action"], "review")
        self.assertEqual(row["candidates"][0]["trail"], ["甲章"])

    def test_rename(self):
        self.assertEqual(self.compare("![图](a.png)","![图](copy.png)")["action"],"exact")

    def test_changed_caption(self):
        self.assertEqual(self.compare("![甲](a.png)","![乙](copy.png)")["action"],"review")

    def test_changed_context(self):
        self.assertEqual(self.compare("# 一\n![](a.png)","# 二\n![](copy.png)")["action"],"review")

    def test_same_path_different_roots(self):
        sub=self.base/"new"
        sub.mkdir()
        self.draft=sub/"draft.md"
        (sub/"a.png").write_bytes(b"different")
        self.assertEqual(self.compare("![](a.png)","![](a.png)")["image_status"],"unmatched")

    def test_default_no_image_read(self):
        with patch("core.media.fingerprint",side_effect=AssertionError):
            row=self.compare("![](a.png)","![](a.png)",False)
        self.assertEqual(row["image_status"],"unverified")

    def test_wiki_resize(self):
        self.assertEqual(self.compare("![[a.png|300]]","![[copy.png]]")["action"],"exact")

    def test_quote(self):
        self.assertTrue(self.compare("> ![](a.png)","> ![](b.png)")["image_only"])

    def test_inline_facts(self):
        row=self.compare("# 甲\n容量为16个单元 ![](a.png)","# 甲\n容量为32个单元 ![](b.png)")
        self.assertEqual(row["action"],"verify_changes")

    def test_no_filename_numbers(self):
        row=self.compare("说明文字 ![](img1.png)","说明文字 ![](img2.png)")
        self.assertEqual(row["candidates"][0]["flags"],[])

    def test_external(self):
        self.assertIsNone(fingerprint(self.base,"https://example.org/test.png",{}))

    def test_traversal(self):
        self.assertIsNone(fingerprint(self.base,"%2e%2e/a.png",{}))

    def test_hidden(self):
        (self.base/".private.png").write_bytes(b"A")
        self.assertIsNone(fingerprint(self.base,".private.png",{}))

    def test_symlink(self):
        with patch.object(Path, "resolve", return_value=self.base/"other.png"):
            self.assertIsNone(fingerprint(self.base,"a.png",{}))

    def test_hardlink(self):
        from types import SimpleNamespace
        with patch.object(Path,"is_file",return_value=True), patch.object(
                Path,"stat",return_value=SimpleNamespace(st_nlink=2)):
            self.assertIsNone(fingerprint(self.base,"a.png",{}))

    def test_partial(self):
        hits=hybrid.partial([(1,"二叉树","结点有两个孩子")],"二叉树有几个孩子",1)
        self.assertEqual(hits[0]["line"],1)
        self.assertFalse(hits[0]["matched"])
        self.assertIn("二叉",hits[0]["fragments"])

    def test_no_single_fragment(self):
        self.assertFalse(hybrid.partial([(1,"元素","")],"集合元素",1))

    def test_no_model_for_images(self):
        self.compare("![](a.png)","![](b.png)")
        with patch("hybrid.vectors.vectors",side_effect=AssertionError):
            r=hybrid.run(self.note,None,self.draft,mode="hybrid",image_hashes=True)
        self.assertEqual(r["suggestions"],{"new":1})

    def test_no_paths_in_embeddings(self):
        self.assertNotIn("example.org",searchable("测试 ![题](https://example.org/1.png)"))

    def test_code(self):
        for text in ("~~~\n![](a.png)\n~~~","`![](a.png)`"):
            self.assertEqual(split_images(text),(text,[]))

    def test_embedded_note(self):
        self.assertFalse(split_images("![[笔记#标题]]")[1])

    def test_multi(self):
        row=self.compare("![](a.png) ![](b.png)","![](b.png) ![](a.png)")
        self.assertNotEqual(row["action"],"exact")


if __name__ == "__main__":
    unittest.main()
