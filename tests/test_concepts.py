"""Isolated incremental index, related search and conflict checks."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import knowledge as k
from core.concepts import conflicts, related


class ConceptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.note = Path(tmp.name).resolve() / "note.md"
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.update("# 索引\n[[散列表|哈希表]]\n# 散列表\n冲突处理")

    def update(self, text):
        self.note.write_text(text, encoding="utf8")
        return k.sync(self.db, self.note, verify=True)

    def test_alias(self):
        self.assertIn("散列表", [x["title"] for x in related(self.db, "哈希表", [], 5)])

    def test_synonym(self):
        self.assertTrue(related(self.db, "树结构", ["冲突处理"], 1))

    def test_empty(self):
        with self.assertRaises(ValueError):
            related(self.db, "  ", [], 3)

    def test_ambiguous(self):
        self.update("# 甲\n[[第一种|简称]]和[[第二种|简称]]\n# 第一种\n内容")
        self.assertEqual(len(related(self.db, "简称", [], 5)), 1)

    def test_move(self):
        old = self.db.execute("SELECT id FROM parts WHERE title='散列表'").fetchone()
        stats = self.update("# 新增\n介绍\n# 索引\n[[散列表|哈希表]]\n# 散列表\n冲突处理")
        self.assertEqual((stats["indexed_sections"], stats["reused_sections"]), (1, 2))
        self.assertEqual(self.db.execute("SELECT id,line FROM parts WHERE title='散列表'").fetchone(),
                         (old[0], 5))

    def test_replace(self):
        self.update("# 散列表\n新内容")
        self.assertFalse(k.search(self.db, "冲突处理", 1))
        self.assertTrue(k.search(self.db, "新内容", 1))

    def test_duplicate(self):
        self.update("# 同名\n正文\n# 同名\n正文")
        self.assertEqual(self.update("# 同名\n正文")["reused_sections"], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM parts").fetchone()[0], 1)

    def compare(self, a, b, title="乙"):
        return conflicts(f"# 甲\n{a}\n# {title}\n{b}", k.sections, k.changed_facts, 10)

    def test_number(self):
        item = self.compare("默认容量是16", "默认容量是32")[0]
        self.assertEqual((item["first"]["line"], item["second"]["line"]), (2, 4))
        self.assertIn("numbers", item["flags"])

    def test_conditions(self):
        self.assertTrue(self.compare("该算法允许重复键", "该算法禁止重复键"))

    def test_negative(self):
        self.assertTrue(self.compare("该算法稳定性好", "该算法稳定性不好"))

    def test_complexity(self):
        a, b = "时间复杂度为 $O(n)$。", "时间复杂度为 $O(1)$。"
        self.assertFalse(self.compare(a, b))
        self.assertTrue(self.compare(a, b, "甲"))

    def test_formula(self):
        self.assertIn("math", self.compare("时间复杂度为 $n$", "时间复杂度为 $m$")[0]["flags"])

    def test_navigation(self):
        self.assertFalse(self.compare("默认容量是16", "默认容量是32", "相关链接"))

    def test_same(self):
        self.assertFalse(self.compare("默认容量是16", "默认容量是16"))

    def test_code(self):
        self.assertFalse(self.compare("~~~\n默认容量是16\n~~~", "默认容量是32"))


if __name__ == "__main__":
    unittest.main()
