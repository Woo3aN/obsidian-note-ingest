"""1.1.0 回归测试。只操作临时目录。"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

S = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(S))
import vaultio as v


class Reliability(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.note = self.root / "集合.md"
        self.note.write_bytes(b"\xef\xbb\xbf# A\r\n")
        self.draft = self.root / "draft.txt"
        self.draft.write_bytes(b"## B\n\nbody")
        self.original = self.note.read_bytes()

    def cli(self, *args, script="vaultio", expect=0, bare=False):
        cmd = [sys.executable] + (["-S"] if bare else [])
        result = subprocess.run([*cmd, str(S / (script + ".py")), *map(str, args)],
                                capture_output=True, encoding="utf-8",
                                env=dict(os.environ, PYTHONUTF8="1"))
        self.assertEqual(result.returncode, expect, (result.stdout, result.stderr))
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def test_read_commands(self):
        self.assertIn("# A", self.cli("outline", self.note))
        self.assertIn("# A", self.cli("read", self.note))
        self.assertIn("集合", self.cli("find", self.root, "集合"))

    def test_weak(self):
        words = "等价关系 商集 传递性 自反性 对称性 集合 运算"
        self.note.write_text("# T\n\n## 相关链接\n\n" + words, encoding="utf8")
        self.draft.write_text(words, encoding="utf8")
        r = json.loads(self.cli("check", self.note, "--content-file", self.draft, "--json"))
        self.assertEqual((len(r["weak"]), r["raw_coverage"], r["coverage"], r["exit_code"]),
                         (7, 1, 0, 0))

    def test_mixed(self):
        self.note.write_text("# 甲\n\n乙\n\n> [!todo] 丙\n> 丁\n", encoding="utf8")
        with patch.object(v, "keywords", return_value=list("甲乙丙丁")):
            r = v.check_duplicate(self.note, "甲乙丙丁")
        self.assertEqual(r["coverage"], .25)

    def test_boundaries(self):
        for x, y, z in [(.49, 1, 0), (.5, 1, 11), (.799, .6, 11), (.8, .59, 10), (.8, .6, 13)]:
            self.assertEqual(v.decision(x, y), z)

    def test_repeated_and_renamed(self):
        body = "由定义可知集合的元素满足映射关系，这一步不需要额外证明。\n\n" * 6
        self.note.write_text("# 原章\n\n" + body, encoding="utf8")
        for heading in ("原章", "新章"):
            r = v.check_duplicate(self.note, "# " + heading + "\n\n" + body)
            self.assertEqual(v.decision(r["coverage"], r["dup_ratio"]), 13)

    def test_review(self):
        for bare, data in ((False, "$$x+y$$"), (True, "集合映射"), (False, "")):
            self.draft.write_text(data, encoding="utf8")
            result = self.cli("check", self.note, "--content-file", self.draft, "--json", bare=bare)
            self.assertTrue(json.loads(result)["requires_review"])

    def test_preview_conflict(self):
        args = ("append", self.note, "--content-file", self.draft)
        digest = hashlib.sha256(self.original).hexdigest()
        self.assertIn(digest, self.cli(*args, "--dry-run"))
        self.assertEqual(len(list(self.root.iterdir())), 2)
        self.note.write_bytes(b"external")
        self.cli(*args, "--expect-sha256", digest, expect=2)
        self.assertEqual(self.note.read_bytes(), b"external")

    def test_failure_cleanup(self):
        for target in ("vaultio.backup", "vaultio.os.replace", "vaultio.os.fsync"):
            with patch(target, side_effect=OSError("simulated")), self.assertRaises(OSError):
                v.commit_bytes(self.note, self.original, b"new")
            self.assertEqual(self.note.read_bytes(), self.original)
            self.assertFalse(list(self.root.glob(".*ingest*")))

    def test_mutation_during_backup(self):
        def change(*args):
            self.note.write_bytes(b"external")
            return None, "same"
        with patch.object(v, "backup", change), self.assertRaises(ValueError):
            v.commit_bytes(self.note, self.original, b"new")
        self.assertEqual(self.note.read_bytes(), b"external")

    def test_exclusive_create(self):
        p = self.root / "new.md"
        method = "rename" if os.name == "nt" else "link"
        publish = getattr(os, method)

        def race(src, dest):
            p.write_bytes(b"external")
            publish(src, dest)

        with patch.object(os, method, race), self.assertRaises(OSError):
            v.commit_bytes(p, None, b"ours")
        self.assertEqual(p.read_bytes(), b"external")

    def test_lock_and_noop(self):
        lock = self.root / ".集合.md.ingest.lock"
        lock.touch()
        with self.assertRaises(ValueError):
            v.commit_bytes(self.note, self.original, b"x")
        self.assertTrue(lock.exists())
        lock.unlink()
        v._apply_change(self.note, self.original, "# A\n", "", False)
        self.assertEqual(self.note.read_bytes(), self.original)
        self.assertFalse((self.root / v.BACKUP_DIRNAME).exists())

    def test_lint_delta(self):
        self.note.write_bytes(b"[[#missing]]\n")
        args = ("append", self.note, "--content-file", self.draft)
        self.cli(*args)
        old = self.note.read_bytes()
        self.draft.write_bytes(b"~~~\noops")
        self.cli(*args, expect=2)
        self.assertEqual(self.note.read_bytes(), old)

    def test_replace_preview(self):
        args = ("replace", self.note, "--anchor", "# A", "--content-file", self.draft)
        digest = hashlib.sha256(self.original).hexdigest()
        preview = self.cli(*args, "--dry-run")
        self.assertIn(digest, preview)
        self.assertIn("+## B", preview)
        self.assertEqual(self.note.read_bytes(), self.original)
        self.cli(*args, "--expect-sha256", digest)
        self.assertIn("## B", self.note.read_text(encoding="utf8"))

    def test_restore_bytes(self):
        self.cli("append", self.note, "--content-file", self.draft)
        self.cli("restore", self.note)
        self.assertEqual(self.note.read_bytes(), self.original)

    def test_flatten(self):
        self.note.write_bytes(b"> [!note] Heading\n> content\n")
        args = (self.note, "--kinds", "note")
        digest = hashlib.sha256(self.note.read_bytes()).hexdigest()
        self.assertIn(digest, self.cli(*args, "--dry-run", script="flatten_callouts"))
        self.cli(*args, "--expect-sha256", digest, script="flatten_callouts")
        self.assertIn(b"**Heading**", self.note.read_bytes())

    def test_package_flow(self):
        title = '中文: Sets # "A"'
        p = self.root / "new.md"
        self.cli("new", p, "--title", title, "--tags", "yes,#hash", "--source", "yes")
        raw = p.read_bytes()
        fm = yaml.safe_load(raw.decode().split("\n---\n")[0][4:])
        self.assertEqual((fm["title"], fm["tags"], fm["source"]), (title, ["yes", "#hash"], "yes"))
        self.cli("check", p, "--content-file", self.draft)
        args = ("append", p, "--content-file", self.draft)
        self.cli(*args, "--dry-run")
        self.cli(*args, "--expect-sha256", hashlib.sha256(raw).hexdigest())
        self.cli(p, script="obsidian_lint")
        self.cli("restore", p)
        self.assertEqual(p.read_bytes(), raw)

    def test_input_protection(self):
        self.cli(self.note, "--out", self.note, script="extract", expect=1)
        self.cli(self.note, self.draft, "--out", self.draft, script="pdfdiff", expect=1)
        self.assertEqual(self.note.read_bytes(), self.original)
        self.assertEqual(self.draft.read_bytes(), b"## B\n\nbody")

    def test_page_ranges(self):
        from _common import parse_pages
        self.assertEqual(parse_pages("[3-1, 2, 4]", 4), [1, 2, 3, 4])
        with self.assertRaises(SystemExit):
            parse_pages("x", 5)

    def test_nested_fences_and_anchors(self):
        fences = "~~~~md\n~~~\n## Sample\n> [!note] Hidden\n~~~\n~~~~\n"
        text = "## Start\n" + fences + "## Actual\nhello\n"
        self.note.write_bytes(text.encode())
        self.assertNotIn("Sample", self.cli("outline", self.note))
        self.assertNotIn("Hidden", self.cli(self.note, "--list", script="flatten_callouts"))
        self.cli(self.note, script="obsidian_lint")
        self.cli("insert", self.note, "--anchor", "Act", "--content-file", self.draft, "--dry-run")
        with self.assertRaises(ValueError):
            v.section_bounds(text + "## Activity\n", "Act")
        self.cli("replace", self.note, "--anchor", "## Sample", "--content-file", self.draft, expect=1)
        self.assertEqual(self.note.read_bytes(), text.encode())
        self.cli("replace", self.note, "--anchor", "## Start", "--content-file", self.draft, "--no-diff")
        self.assertNotIn("## Sample", self.note.read_text())
        self.assertIn("## Actual", self.note.read_text())

    def test_adjacent_callouts(self):
        self.note.write_bytes(b"> [!note] A\n> Keep\n> [!tip] B\n> Next\n")
        self.cli(self.note, "--kinds", "note", script="flatten_callouts")
        self.assertIn(b"> [!tip] B\n> Next", self.note.read_bytes())

    def test_pdf_cli_ranges(self):
        import pymupdf
        pdf = self.root / "example.pdf"
        with pymupdf.open() as doc:
            doc.new_page()
            doc.save(pdf)
        for name, flag in (("pdf_layout", "--pages"), ("pdf_panels", "--probe"), ("renderpages", "--pages")):
            extra = ["--out", self.root] if name == "renderpages" else []
            self.cli(pdf, flag, "[1, 1]", *extra, script=name)
            self.cli(pdf, flag, "0", *extra, script=name, expect=1)

    def test_math_code_delimiters(self):
        line = r"边 `$\langle i,j\rangle$` 和 `$ (i,j)$`。"
        self.note.write_bytes(line.encode())
        out = json.loads(self.cli(self.note, "--math-report", "--strict", script="obsidian_lint", expect=1))
        self.assertEqual(out["count"], 2)
        self.assertEqual([r["suggestion"] for r in out["issues"]], [r"$\langle i,j\rangle$", "$(i,j)$"])
        self.assertEqual(self.note.read_bytes(), line.encode())
        self.assertIn("公式被行内代码包裹", self.cli(self.note, script="obsidian_lint"))

    def test_math_code_examples(self):
        data = "---\ntitle: '`$x$`'\n---\n`$` `$HOME` `echo $x`\n~~~\n`$x$`\n~~~\n> ~~~\n> `$y$`\n> ~~~\n$z$"
        self.note.write_bytes(data.encode())
        out = json.loads(self.cli(self.note, "--math-report", script="obsidian_lint"))
        self.assertEqual((out["count"], out["formulas"]), (0, 1))

    def test_math_spacing(self):
        self.note.write_bytes(b"\\$5, $ x+1 $ and $z$\n$$\n x + y\n$$")
        out = json.loads(self.cli(self.note, "--math-report", script="obsidian_lint"))
        self.assertEqual(out["count"], 1)
        self.assertEqual(out["issues"][0]["suggestion"], "$x+1$")

    def test_math_following_dollar(self):
        self.note.write_bytes(b"`$` and `$$x^2$$`\n$\\nsubset$\n")
        self.assertIn("nsubset", self.cli(self.note, script="obsidian_lint"))

    def test_doctor(self):
        for bare, code in [(False, 0), (True, 2)]:
            report = self.cli("--json", script="doctor", bare=bare, expect=code)
            self.assertNotIn(str(Path.home()), report)
            self.assertEqual(json.loads(report)["features"]["查重"], "降级" if bare else "可用")


if __name__ == "__main__":
    unittest.main()
