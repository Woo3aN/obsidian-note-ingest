"""No server, network, or personal notes required."""
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import hybrid as h
from core import vectors as v


def fake(port, path, payload=None):
    if path == "/api/tags":
        return {"models":[{"name":v.MODEL, "digest":"a"*64}]}
    return {"embeddings":[[1.,0.]+[0.]*1022 if "树" in t else [0.,1.]+[0.]*1022
                          for t in payload["input"]]}


class Hybrid(unittest.TestCase):
    def test_model_selection(self):
        with patch.dict("os.environ", OBSIDIAN_NOTE_EMBED_MODEL="nomic-embed-text"):
            self.assertEqual(v.model_name(), "nomic-embed-text:latest")
            self.assertEqual(v.model_name(v.MODEL), v.MODEL)
        with self.assertRaises(ValueError):
            v.model_name("https://example.invalid")

    def test_other_dimension(self):
        with patch.object(v, "identify", return_value="local"), patch.object(
                v, "request", return_value={"embeddings": [[1, 0, 0]]}) as req:
            _, _, stats = v.vectors(1, ["doc"], ["query"], None, "nomic-embed-text")
            self.assertEqual(stats["dimension"], 3)
            self.assertEqual([call.args[2]["input"][0] for call in req.call_args_list],
                             ["search_query: query", "search_document: doc"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.note = Path(tmp.name)/"note.md"
        self.note.write_text("# 树\n平衡二叉树\n# 字典\n[[散列表|哈希表]]", encoding="utf8")
        self.cache = self.note.with_suffix(".db")

    def test_offline(self):
        with patch.object(v,"request",side_effect=AssertionError):
            self.assertEqual(h.run(self.note,["散列表"])["mode"],"basic")

    def test_alias(self):
        result = h.run(self.note,["哈希表"])
        self.assertIn("散列表",result["items"][0]["hits"][0]["matched"])

    def test_synonym(self):
        result = h.run(self.note,["hash"],synonyms=["字典"])
        self.assertEqual(result["items"][0]["hits"][0]["line"],3)

    def test_no_fallback_strict(self):
        with patch.object(v,"request",return_value={}):
            with self.assertRaises(v.Unavailable):
                h.run(self.note,["树"],mode="hybrid")

    def test_auto(self):
        with patch.object(v,"request",return_value={}):
            result=h.run(self.note,["树"],mode="auto")
            self.assertIn("fallback",result)
            self.assertEqual(result["mode"],"basic")

    def test_semantic(self):
        with patch.object(v,"request",fake):
            self.assertEqual(h.run(self.note,["树形结构"],mode="hybrid")["items"][0]["hits"][0]["line"],1)

    def test_long(self):
        self.assertTrue(any("末尾" in b for _,_,b in h.chunks("# 长文\n"+"字"*1200+"末尾")))

    def test_move(self):
        with patch.object(v,"request",fake):
            v.vectors(1,["A","B"],["q"],self.cache)
            self.assertEqual(v.vectors(1,["B","A"],["q"],self.cache)[2]["encoded"],0)

    def test_delta(self):
        with patch.object(v,"request",fake):
            v.vectors(1,["A","B"],["q"],self.cache)
            self.assertEqual(v.vectors(1,["A","C"],["q"],self.cache)[2]["encoded"],1)

    def test_switch(self):
        with patch.object(v,"request",fake):
            v.vectors(1,["A"],["q"],self.cache)
            with patch.object(v,"identify",return_value="new"):
                self.assertEqual(v.vectors(1,["A"],["q"],self.cache)[2]["encoded"],1)

    def test_repair(self):
        from contextlib import closing
        import sqlite3
        with patch.object(v,"request",fake):
            v.vectors(1,["A","B"],["q"],self.cache)
            with closing(sqlite3.connect(self.cache)) as db, db:
                db.execute("UPDATE vectors SET checksum='bad' WHERE rowid=1")
            self.assertEqual(v.vectors(1,["A","B"],["q"],self.cache)[2]["encoded"],1)

    def test_supplement(self):
        candidate=dict(title="树",similarity=.65,flags=[])
        item=dict(action="review",title="树",candidates=[candidate])
        self.assertEqual(h.classify(item,[]),"supplement")

    def test_weak_lead(self):
        hits=[dict(matched=[],cosine=x) for x in (.60,.59)]
        self.assertEqual(h.classify(dict(action="review",candidates=[]),hits),"new")

    def test_clear(self):
        with patch.object(v,"request",fake):
            v.vectors(1,["A"],["q"],self.cache)
        self.assertTrue(v.clear(self.cache))
        self.assertFalse(v.clear(self.cache))

    def test_protect(self):
        self.cache.touch()
        with self.assertRaises(ValueError):
            v.clear(self.cache)
        self.assertTrue(self.cache.exists())

    def test_invalid_vectors(self):
        for vec in [[1],[0]*1024,[math.nan]*1024,[math.inf]*1024]:
            with self.assertRaises(v.Unavailable):
                v.normalize(vec)

    def test_missing_vector(self):
        with patch.object(v,"request",return_value={"embeddings":[]}):
            with self.assertRaises(v.Unavailable):
                v.embed(1,["x"])

    def test_exact(self):
        draft=self.note.with_name("draft.md")
        draft.write_text("# 树\n平衡二叉树",encoding="utf8")
        self.assertEqual(h.run(self.note,None,draft)["suggestions"],{"duplicate":1})

    def test_ambiguous(self):
        self.assertEqual(h.classify(dict(action="review",candidates=[]),[dict(matched=["a"],cosine=.98)]),"uncertain")

    def test_conflict(self):
        draft=self.note.with_name("draft.md")
        self.note.write_text("# 树\n这棵二叉树共有100个结点。",encoding="utf8")
        draft.write_text("# 树\n这棵二叉树共有101个结点。",encoding="utf8")
        self.assertEqual(h.run(self.note,None,draft)["suggestions"],{"conflict":1})


if __name__ == "__main__":
    unittest.main()
