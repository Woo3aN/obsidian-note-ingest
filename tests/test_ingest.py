"""用合成材料评测漏项、冲突、追溯、失败恢复和原命令兼容性。"""
import json
import io
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

S = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(S))
import ingest as ing
import vaultio as v

BODY = "## 幂集\n\n若集合有 $n$ 个元素，则幂集有 $2^n$ 个元素。\n\n例题：三元集有 8 个子集。\n"
QUOTE = "幂集有 $2^n$ 个元素"


class Coverage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = self.root / "第 3 章.pdf"
        self.src.write_bytes(b"synthetic-pdf-v1")
        self.raw = self.root / "extracted.md"
        self.raw.write_text("<!-- 第 1 页 -->\n幂集\n<!-- 第 2 页：无文本层 -->\n例题", encoding="utf8")
        self.note = self.root / "课程.md"
        self.draft = self.root / "draft.md"
        self.draft.write_text(BODY, encoding="utf8")
        self.m = self.root / "review.yaml"
        ing.initialize([(self.src, self.raw)], self.m)
        self.doc = ing.load_manifest(self.m, self.note)
        self.a, self.b = self.doc["points"]
        self.a.update(topic="幂集大小", status="included", section="## 幂集", evidence=QUOTE)
        self.b.update(topic="三元集例题", status="included", section="## 幂集", evidence="8 个子集")
        self.save()
        self.create = ["new", self.note, "--body-file", self.draft, "--manifest", self.m]

    def save(self):
        self.m.write_text(yaml.safe_dump(self.doc, allow_unicode=True), encoding="utf8")

    def run_cli(self, *args, script="vaultio", exit_code=0):
        r = subprocess.run([sys.executable, str(S / (script + ".py")), *map(str, args)],
                           capture_output=True, encoding="utf8", cwd=self.root)
        self.assertEqual(r.returncode, exit_code, (r.stdout, r.stderr))
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout

    def test_locations_and_init(self):
        self.assertEqual(ing.locations("<!-- slide 2 -->\n## 课件"), ["slide 2"])
        self.assertEqual(ing.locations("引言\n\n[00:02:01] 条件\n[00:03:05] 例题"),
                         ["L1", "00:02:01 L3", "00:03:05 L4"])
        self.assertEqual(ing.locations("<!-- 来源: A -->\n\n甲\n\n乙"), ["L3", "L5"])
        self.assertEqual(ing.locations("WEBVTT\n\n00:01.300 --> 00:02.100\n例题"), ["00:01.300 L3"])
        self.assertEqual(ing.locations(""), ["全文或图像"])
        self.assertEqual(ing.units(self.doc["sources"]), {"S1.1": "p.1", "S1.2": "p.2"})
        self.run_cli("init", "--source", self.src, self.raw, "--out", self.m,
                     script="ingest", exit_code=2)
        self.assertEqual(ing.load_manifest(self.m, self.note), self.doc)

    def test_missing_location_or_example(self):
        self.assertTrue(ing.audit(self.doc, BODY)["ok"])
        self.assertFalse(ing.audit(self.doc, BODY.split("例题")[0])["ok"])
        self.doc["points"].pop()
        self.assertIn("S1.2", " ".join(ing.audit(self.doc, BODY)["issues"]))

    def test_ignored_needs_reason(self):
        self.b.update(status="ignored")
        self.assertFalse(ing.audit(self.doc, BODY)["ok"])
        self.b["reason"] = "同题重复"
        self.assertEqual(ing.audit(self.doc, BODY)["counts"]["ignored"], 1)
        self.assertTrue(ing.audit(self.doc, BODY)["ok"])

    def test_info_body_distinguished_from_preview(self):
        text = ("# A\n> [!info] 本笔记范围\n> 未来计划\n\n"
                "> [!info]- 下次课预告\n> 暂缺证明\n"
                "> [!info] 术语说明\n> 具体推导过程\n")
        body = v.body_text(text)
        index = ing.sections(text)
        for phrase, present in [("未来计划", False), ("暂缺证明", False), ("具体推导过程", True)]:
            self.assertEqual(phrase in body, present)
            self.assertEqual(ing.matches(index, "# A", phrase), present)

    def test_index_matches_reference(self):
        units = ["abcdefgh1", "abcdefgh2", "另一个完整段落", "", "abcdefgh1", "!!!"]
        drafts = ["abcdefgh3", "abcdefgh1", "段落", "", "完全不同", "另一个完整段落"]
        for items in (units, [], list(reversed(units))):
            for cu, score, match in v._best_matches(items, drafts):
                expected = (0.0, "")
                a = v._shingles(cu)
                for old in items:
                    b = v._shingles(old)
                    value = len(a & b) / len(a | b) if a and b else 0
                    if value > expected[0]:
                        expected = (value, old)
                self.assertEqual((score, match), expected)

    def test_weak_evidence_and_ambiguity(self):
        for prefix in ["### ", "> [!todo] 待学\n> ", "<!-- ", "## 相关链接\n", "## 其他\n"]:
            text = "## 幂集\n8 个子集\n" + prefix + QUOTE
            self.assertFalse(ing.audit(self.doc, text)["ok"], prefix)
        self.assertFalse(ing.audit(self.doc, BODY + "\n## 幂集\n")["ok"])

    def test_existing_requires_original(self):
        self.a.update(status="existing")
        self.assertFalse(ing.audit(self.doc, BODY, "# 只有标题")["ok"])
        self.assertTrue(ing.audit(self.doc, BODY, BODY)["ok"])

    def test_conflicting_claims(self):
        transcript = self.root / "lecture.txt"
        transcript.write_text("[00:03:25] 三元集有 6 个子集", encoding="utf8")
        self.doc["sources"].append(ing.describe(transcript, transcript))
        self.b["refs"].append("S2.1")
        self.assertFalse(ing.audit(self.doc, BODY)["ok"])
        self.b["claims"] = {"S1.2": "8", "S2.1": "6"}
        self.assertFalse(ing.audit(self.doc, BODY)["ok"])
        self.b["resolution"] = "按定义独立枚举，2 的三次方等于 8，采用课件。"
        report = ing.audit(self.doc, BODY)
        self.assertTrue(report["ok"])
        self.assertEqual(report["conflicts"], 1)
        self.save()
        self.run_cli(*self.create)
        refs = ing.history(self.note, topic="例题")["records"][0]["points"][0]["refs"]
        self.assertIn("00:03:25", refs["S2.1"])

    def test_preview_and_pending(self):
        self.run_cli(*self.create, "--dry-run")
        self.a["status"] = "pending"
        self.save()
        self.run_cli(*self.create, exit_code=2)
        self.assertFalse(self.note.exists())
        self.assertFalse(ing.folder(self.note).exists())
        self.assertFalse((self.root / v.BACKUP_DIRNAME).exists())

    def test_source_change(self):
        for f in (self.src, self.raw):
            before = f.read_bytes()
            f.write_bytes(before + b"changed")
            self.run_cli(*self.create, exit_code=2)
            self.assertFalse(self.note.exists())
            f.write_bytes(before)
        with self.assertRaises(ValueError):
            ing.load_manifest(self.m, self.src)

    def test_history_rename_and_revision(self):
        self.run_cli(*self.create)
        copy = self.root / "renamed.pdf"
        copy.write_bytes(self.src.read_bytes())
        exact = ing.history(self.note, source=copy)["records"][0]
        self.assertEqual(exact["source_match"], "exact")
        self.assertTrue(exact["note_matches"])
        self.src.write_bytes(b"revision")
        self.assertEqual(ing.history(self.note, self.src)["records"][0]["source_match"], "same_name_changed")
        self.assertFalse(ing.history(self.root / "另一门课.md")["records"])
        self.assertFalse(ing.history(self.note, topic="微积分")["records"])

    def test_restore_and_stale(self):
        self.run_cli(*self.create)
        self.draft.write_bytes(b"other")
        self.run_cli("append", self.note, "--content-file", self.draft)
        self.assertFalse(ing.history(self.note)["records"][0]["note_matches"])
        self.run_cli("restore", self.note)
        self.assertTrue(ing.history(self.note)["records"][0]["note_matches"])

    def test_recovery_privacy_and_retry(self):
        log = io.StringIO()
        with patch.object(ing, "record", side_effect=OSError("disk")), redirect_stderr(log), redirect_stdout(log):
            rc = v._apply_change(self.note, None, BODY, "test", False, manifest=self.m)
        self.assertEqual(rc, 3)
        self.assertIn("待补登记", log.getvalue())
        self.assertFalse(ing.folder(self.note).exists())
        args = [self.note, "--manifest", self.m]
        report = json.loads(self.run_cli("audit", *args, script="ingest"))
        self.run_cli("record", *args, "--expect-sha256", "stale", script="ingest", exit_code=2)
        for _ in range(2):
            self.run_cli("record", *args, "--expect-sha256", report["sha256"], script="ingest")
        records = list(ing.folder(self.note).glob("*.json"))
        self.assertEqual(len(records), 1)
        text = records[0].read_text(encoding="utf8")
        self.assertNotIn(self.root.name, text)
        self.assertNotIn(QUOTE, text)
        self.assertNotIn("extract_sha256", text)
        self.assertEqual(self.note.read_bytes(), BODY.encode())

    def test_changed_evidence_is_localized(self):
        self.run_cli(*self.create)
        self.note.write_text(BODY.replace("8 个子集", "6 个子集"), encoding="utf8")
        points = ing.history(self.note)["records"][0]["points"]
        self.assertEqual([p["evidence_matches"] for p in points], [True, False])

    def test_duplicate_yaml_key(self):
        with self.m.open("a", encoding="utf8") as f:
            f.write("schema: 1\n")
        self.run_cli(*self.create, exit_code=2)
        self.assertFalse(self.note.exists())

    def test_real_slide_and_srt(self):
        from pptx import Presentation
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        slide.shapes.title.text = "幂集"
        ppt = self.root / "课件.pptx"
        deck.save(ppt)
        captions = self.root / "课堂.srt"
        captions.write_text("1\n00:00:04,000 --> 00:00:06,000\n幂集有八个元素。\n", encoding="utf8")
        args = ["init"]
        for original in (ppt, captions):
            extracted = original.with_suffix(".md")
            self.run_cli(original, "--keep-ts", "--out", extracted, script="extract")
            args.extend(["--source", original, extracted])
        m = self.root / "auto.yaml"
        report = json.loads(self.run_cli(*args, "--out", m, script="ingest"))
        self.assertEqual(report["locations"]["S1.1"], "slide 1")
        self.assertIn("00:00:04", report["locations"]["S2.1"])

    def test_duplicate_and_invalid_refs(self):
        self.b.update(topic="幂集大小")
        self.assertFalse(ing.audit(self.doc, BODY)["ok"])
        self.b.update(topic="例题", refs=["S9.1"])
        self.assertFalse(ing.audit(self.doc, BODY)["ok"])

    def test_edit_commands(self):
        edits = self.root / "edit.txt"
        edits.write_text("<<<<<<< OLD\n待学\n=======\n" + BODY + ">>>>>>> NEW\n", encoding="utf8")
        for cmd, args in [
            ("append", ["--content-file", self.draft]),
            ("insert", ["--anchor", "# 课程", "--content-file", self.draft]),
            ("replace", ["--anchor", "待学", "--content-file", self.draft]),
            ("patch", ["--edits-file", edits]),
        ]:
            with self.subTest(cmd=cmd):
                target = self.root / (cmd + ".md")
                target.write_text("# 课程\n\n待学\n", encoding="utf8")
                before = ing.file_hash(target)
                invoke = [cmd, target, *args, "--manifest", self.m]
                self.run_cli(*invoke, "--dry-run")
                self.assertFalse(ing.folder(target).exists())
                self.run_cli(*invoke, "--expect-sha256", before)
                history = json.loads(self.run_cli("history", target, "--topic", "幂集", script="ingest"))
                self.assertTrue(history["records"][0]["points"][0]["evidence_matches"])

    def test_lint_failure_creates_no_record(self):
        self.draft.write_text(BODY + "\n~~~\n未关闭", encoding="utf8")
        self.run_cli(*self.create, exit_code=2)
        self.assertFalse(self.note.exists())
        self.assertFalse(ing.folder(self.note).exists())

    def test_bad_index_is_not_silently_accepted(self):
        self.run_cli(*self.create)
        path = next(ing.folder(self.note).glob("*.json"))
        data = json.loads(path.read_text(encoding="utf8"))
        data["points"][0]["topic"] = "误改"
        path.write_text(json.dumps(data), encoding="utf8")
        self.run_cli("history", self.note, script="ingest", exit_code=2)

    def test_cli_disabled_by_default(self):
        self.run_cli("new", self.note, "--body-file", self.draft)
        self.assertFalse(ing.folder(self.note).exists())
        self.assertEqual(json.loads(self.run_cli("history", self.note, script="ingest"))["records"], [])


if __name__ == "__main__":
    unittest.main()
