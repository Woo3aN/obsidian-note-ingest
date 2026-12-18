"""Read-only review and legacy entry points, synthetic data only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(S))
from core import markdown
from core.review import audit, links, structure
import knowledge
import vaultio


def codes(text):
    return [item["code"] for item in audit(text)]


class Audit(unittest.TestCase):
    def test_power(self):
        self.assertIn("power", codes("2^10 = 1000"))

    def test_correct_power(self):
        self.assertNotIn("power", codes("2^10 = 1024"))

    def test_unit(self):
        self.assertIn("bytes", codes("1 MiB = 1000 KiB"))

    def test_correct_unit(self):
        self.assertNotIn("bytes", codes("1 GiB = 1024 MiB"))

    def test_decimal(self):
        self.assertNotIn("bytes", codes("1 KB = 1000 B"))

    def test_repeat(self):
        self.assertIn("repeat", codes(("复习笔记"*10+"\n")*2))

    def test_distinct_math(self):
        prefix = "重复的上下文" * 8
        self.assertNotIn("repeat", codes(prefix + "$x$\n" + prefix + "$y$"))

    def test_chinese_prefix(self):
        self.assertIn("power", codes("计算结果为2^10 = 1000"))

    def test_expression(self):
        self.assertNotIn("power", codes("2^10 = 1000 + 24"))

    def test_unit_expression(self):
        self.assertNotIn("bytes", codes("1 KiB = 1000 B + 24 B"))

    def test_relative(self):
        self.assertIn("relative_date", codes("今年已经更新。"))

    def test_exclusions(self):
        text = "---\ntitle: 今年\n---\n~~~\n今年\n~~~\n`今年`\n> [!todo]\n> 今年"
        self.assertNotIn("relative_date", codes(text))

    def test_formula(self):
        self.assertIn("lint", codes(r"错误 `$\langle v, w\rangle$`"))

    def test_legacy(self):
        self.assertIs(knowledge.sections, markdown.sections)
        self.assertIs(vaultio.section_bounds, markdown.section_bounds)
        self.assertEqual(vaultio.section_bounds("# 标题\n内容", "标题"), (1, 2))


class Links(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.note = self.write("主笔记.md", "测试平衡二叉树和哈希表")
        self.write("算法/哈希表.md", "# 哈希表\n## 平衡二叉树")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf8")
        return path

    def suggest(self, text, limit=10):
        return links(text, knowledge.scan(self.root), self.note, limit)

    def test_structure(self):
        note = "---\nupdated: 2026-12-16\n---\n> [!info] 本笔记范围\n> - 10/27 修订\n"
        body = "##### 小结\n##### 1.2 定义\n```\n##### 示例\n```"
        self.assertEqual([x["code"] for x in structure(note + body)], ["deep_heading", "scope_date"])
        self.assertFalse(structure(note + "> - 12/16 补充\n"))

    def test_generic_heading(self):
        self.write("编程.md", "## 输入输出\n## 形式化定义")
        self.assertFalse(self.suggest("输入输出与形式化定义"))

    def test_heading(self):
        result = self.suggest("# 测试\n平衡二叉树")[0]
        self.assertEqual(result["line"], 2)
        self.assertEqual(result["wiki"], "[[算法/哈希表#平衡二叉树|平衡二叉树]]")

    def test_file(self):
        self.assertEqual(self.suggest("哈希表")[0]["target"], "算法/哈希表")

    def test_alias(self):
        self.assertFalse(self.suggest("[[哈希表|散列]] 和哈希表"))

    def test_ambiguous(self):
        self.write("其他.md", "# 平衡二叉树")
        self.assertFalse(self.suggest("平衡二叉树"))

    def test_self(self):
        self.assertFalse(self.suggest("主笔记"))

    def test_hidden(self):
        self.write(".private/隐藏记录.md", "")
        self.assertFalse(self.suggest("隐藏记录"))

    def test_code(self):
        self.assertFalse(self.suggest("`哈希表`\n~~~\n平衡二叉树\n~~~"))

    def test_heading_alias(self):
        self.assertFalse(self.suggest("[[算法/哈希表.md#平衡二叉树|树]] 和平衡二叉树"))

    def test_yaml_list(self):
        self.write("树.md", "---\naliases:\n  - 二叉搜索树\n---")
        self.assertEqual(self.suggest("二叉搜索树")[0]["wiki"], "[[树|二叉搜索树]]")

    def test_legacy_alias(self):
        self.write("树.md", "---\nalias: 二叉搜索树\n---")
        self.assertEqual(len(self.suggest("二叉搜索树")), 1)

    def test_alias_conflict(self):
        self.write("树.md", "---\naliases: [哈希表]\n---")
        self.assertFalse(self.suggest("哈希表"))

    def test_yaml_error(self):
        self.write("搜索树.md", "---\naliases: [\n---")
        self.assertEqual(len(self.suggest("搜索树")), 1)

    def test_one_target(self):
        self.write("搜索树.md", "---\naliases: [查找树, 查找树]\n---")
        self.assertEqual(len(self.suggest("查找树和搜索树")), 1)

    def test_overlap(self):
        self.write("二叉树.md", "")
        self.assertEqual(len(self.suggest("平衡二叉树")), 1)

    def test_independent_occurrence(self):
        self.write("二叉树.md", "")
        self.assertEqual(len(self.suggest("平衡二叉树和二叉树")), 2)

    def test_repeated_heading(self):
        self.write("树.md", "# 查找树\n# 查找树")
        self.assertFalse(self.suggest("查找树"))

    def test_alias_existing(self):
        self.write("搜索树.md", "---\naliases: [查找树]\n---")
        self.assertFalse(self.suggest("[[搜索树]]和查找树"))

    def test_limit(self):
        self.assertEqual(len(self.suggest("哈希表和平衡二叉树", 1)), 1)

    def test_duplicate(self):
        self.assertEqual(len(self.suggest("哈希表\n哈希表")), 1)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(S / "review.py"), *args],
                              capture_output=True, encoding="utf8")

    def test_scope_required(self):
        self.assertEqual(self.cli("links", self.note).returncode, 2)

    def test_scope_escape(self):
        self.assertEqual(self.cli("links", self.note, "--vault", self.root / "算法").returncode, 2)

    def test_read_only(self):
        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = snapshot()
        for args in [("audit", self.note), ("links", self.note, "--vault", self.root)]:
            result = self.cli(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("items", json.loads(result.stdout))
        self.assertEqual(snapshot(), before)


if __name__ == "__main__":
    unittest.main()
