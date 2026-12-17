"""索引测试仅使用隔离的合成笔记和缓存。"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

S = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(S))
import knowledge as k

NOTE = """---
title: 不应索引的元数据
---
# 运算
## 补码
符号位与数值位。
### 例题
加法器
## 数据库系统
SQL 查询
~~~~
## 伪标题
~~~~
"""


class Knowledge(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "课程 空格"
        self.root.mkdir()
        self.file = self.root / "样本.md"
        self.file.write_bytes(NOTE.encode())
        self.cache = self.base / "cache"
        env = patch.dict(os.environ, OBSIDIAN_NOTE_INDEX_DIR=str(self.cache))
        env.start()
        self.addCleanup(env.stop)

    def cli(self, cmd, *args, scope=None, code=0):
        r = subprocess.run([sys.executable, S / "knowledge.py", cmd, scope or self.root, *map(str, args)],
                           capture_output=True, encoding="utf8")
        self.assertEqual(r.returncode, code, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return json.loads(r.stdout) if code == 0 else r.stderr

    def test_plan_read_only(self):
        draft = self.base / "new.md"
        draft.write_text("## 补码\n符号位与数值位。\n\n通信协议的历史沿革", encoding="utf8")
        out = self.cli("plan", "--draft", draft, scope=self.file)
        self.assertEqual(out["counts"], {"exact": 1, "review": 1})
        self.assertEqual(out["items"][0]["candidates"][0]["line"], 6)
        self.assertFalse(self.cache.exists())
        self.assertEqual(self.file.read_bytes(), NOTE.encode())

    def test_plan_changes(self):
        draft = self.base / "draft.md"
        old = "一棵树的每个结点至少有 2 个孩子，代价为 $x+y$。"
        self.file.write_text(old, encoding="utf8")
        draft.write_text(old.replace("至少有 2", "至多有 3").replace("+", "-"), encoding="utf8")
        result = k.plan(self.file, draft)["items"][0]
        self.assertEqual(result["action"], "verify_changes")
        self.assertEqual(result["candidates"][0]["flags"], ["numbers", "math", "conditions"])

    def test_plan_weak_hits(self):
        draft = self.base / "draft.md"
        self.file.write_text("# 相关链接\n新主题\n# 章节\n> [!todo] 待学\n> 新主题", encoding="utf8")
        draft.write_text("新主题", encoding="utf8")
        self.assertEqual(k.plan(self.file, draft)["counts"], {"new_candidate": 1})

    def test_plan_preserves_blocks(self):
        s = "## 例题\n~~~\n甲\n\n乙\n~~~\n\n$$\na\n\nb\n$$"
        parts = list(k.passages(s))
        self.assertEqual(len(parts), 2)
        self.assertIn("甲\n\n乙", parts[0]["text"])
        with self.assertRaises(ValueError):
            list(k.passages("## 章节\n~~~\n内容"))

    def test_plan_parent_mismatch(self):
        draft = self.base / "draft.md"
        self.file.write_text("# 第一章\n## 概述\n### 定义\n相同正文", encoding="utf8")
        draft.write_text("# 第二章\n## 概述\n### 定义\n相同正文", encoding="utf8")
        self.assertEqual(k.plan(self.file, draft)["items"][0]["action"], "review")

    def test_plan_partial_trail(self):
        draft = self.base / "draft.md"
        self.file.write_text("# 第一章\n## 概述\n### 定义\n相同正文", encoding="utf8")
        draft.write_text("## 概述\n### 定义\n相同正文", encoding="utf8")
        self.assertEqual(k.plan(self.file, draft)["items"][0]["action"], "exact")

    def test_plan_ambiguous(self):
        self.file.write_text("# A\n相同内容\n# B\n相同内容", encoding="utf8")
        draft = self.base / "test.md"
        draft.write_text("相同内容", encoding="utf8")
        report = k.plan(self.file, draft, 1)["items"][0]
        self.assertEqual(report["action"], "review")
        self.assertEqual(len(report["candidates"]), 1)
        with self.assertRaises(ValueError):
            k.plan(self.file, self.file)

    def test_opt_in(self):
        self.assertFalse(self.cli("status")["enabled"])
        self.cli("search", "补码", code=2)
        self.assertFalse(self.cache.exists())

    def test_no_vault_writes(self):
        info = self.cli("build")
        self.assertEqual((info["updated"], info["sections"]), (1, 4))
        self.assertTrue(k.cache_file(self.root).is_file())
        self.assertEqual(list(self.root.iterdir()), [self.file])
        self.assertEqual(self.file.read_bytes(), NOTE.encode())

    def test_forbid_internal_cache(self):
        for path in (self.root, self.root / "内置"):
            with patch.dict(os.environ, OBSIDIAN_NOTE_INDEX_DIR=str(path)):
                self.cli("build", code=2)
        self.assertFalse((self.root / "内置").exists())

    def test_mixed_queries(self):
        self.cli("build")
        for query in ("补码", "数据库系统", "sql", "加", "符号位"):
            self.assertEqual(len(self.cli("search", query)["hits"]), 1)
        for query in ("元数据", '" OR *'):
            self.assertEqual(self.cli("search", query)["hits"], [])

    def test_read_without_index(self):
        r = self.cli("read", "--title", "补码", scope=self.file)
        self.assertEqual(r["trail"], ["运算"])
        self.assertEqual(r["line"], 5)
        self.assertNotIn("加法器", r["text"])
        self.assertIn("加法器", self.cli("read", "--line", 5, "--children", scope=self.file)["text"])
        self.assertFalse(self.cache.exists())

    def test_pagination_and_stale_read(self):
        args = ("read", "--line", 5)
        r = self.cli(*args, "--limit", 4, scope=self.file)
        tail = self.cli(*args, "--offset", r["next_offset"], scope=self.file)
        self.assertEqual(r["text"] + tail["text"], self.cli(*args, scope=self.file)["text"])
        self.file.write_bytes(b"# Changed")
        self.cli(*args, "--expect-sha256", r["sha256"], scope=self.file, code=2)

    def test_ambiguous_title(self):
        self.file.write_bytes((NOTE + "\n## 补码\n另一段").encode())
        self.cli("read", "--title", "补码", scope=self.file, code=2)

    def test_incremental(self):
        other = self.root / "extra.md"
        other.write_bytes(b"standalone")
        self.cli("build")
        self.assertEqual(self.cli("build")["unchanged"], 2)
        other.write_bytes(b"# completely different")
        r = self.cli("search", "standalone")
        self.assertEqual((r["updated"], r["unchanged"], r["hits"]), (1, 1, []))
        other.rename(self.root / "new.md")
        self.assertEqual(self.cli("search", "different")["hits"][0]["path"], "new.md")
        (self.root / "new.md").unlink()
        self.assertEqual(self.cli("build")["removed"], 1)

    def test_content_hash(self):
        self.cli("build")
        st = self.file.stat()
        self.file.write_bytes(NOTE.replace("SQL", "ABC").encode())
        os.utime(self.file, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(len(self.cli("search", "ABC", "--verify")["hits"]), 1)

    def test_hidden_and_isolated(self):
        hidden = self.root / ".obsidian-note-backups"
        hidden.mkdir()
        (hidden / "old.md").write_bytes(b"hidden")
        self.assertEqual(self.cli("build")["files"], 1)
        self.assertFalse(self.cli("status", scope=self.file)["enabled"])

    def test_rebuild_and_clear(self):
        self.cli("build")
        self.assertEqual(self.cli("build", "--rebuild")["updated"], 1)
        self.cli("clear", code=2)
        self.assertTrue(self.cli("clear", "--yes")["cleared"])
        self.assertFalse(self.cli("status")["enabled"])
        self.assertEqual(self.file.read_bytes(), NOTE.encode())

    def test_failure_rollback(self):
        self.cli("build")
        self.file.write_bytes(b"changed")
        (self.root / "bad.md").write_bytes(b"\xfe")
        self.cli("build", code=2)
        with closing(sqlite3.connect(k.cache_file(self.root))) as db:
            self.assertEqual(db.execute("SELECT sha FROM files").fetchone()[0],
                             hashlib.sha256(NOTE.encode()).hexdigest())

    def test_fallback(self):
        with closing(sqlite3.connect(":memory:")) as db:
            k.sync(db, self.root)
            with patch.object(k, "has_fts", return_value=False):
                self.assertEqual(k.search(db, "数据库系统", 1)[0]["line"], 9)

    def test_foreign_db(self):
        dest = k.cache_file(self.root)
        dest.parent.mkdir(parents=True)
        with closing(sqlite3.connect(dest)) as db:
            db.execute("CREATE TABLE keep(x)")
        self.cli("clear", "--yes", code=2)
        self.assertTrue(dest.is_file())


if __name__ == "__main__":
    unittest.main()
