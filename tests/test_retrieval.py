"""Offline ranking, output budget and personal profile isolation."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from core.retrieval import compact, fragments, rerank
import doctor
import hybrid


class Retrieval(unittest.TestCase):
    def test_english(self):
        self.assertIn("c++",fragments("C++ 核心语言"))

    def test_short(self):
        self.assertFalse(fragments("甲"))

    def test_single_term(self):
        self.assertFalse(rerank([(1,"对象","")],"对象的创建",[],2,{}))

    def test_identifier(self):
        hits=rerank([(1,"FFT","内容")],"FFT 计算过程",[],2,{1:["信号"]})
        self.assertEqual(hits[0]["trail"],["信号"])

    def test_semantic(self):
        rows=[(1,"序列","任意"),(2,"线性代数","正文")]
        primary=[dict(line=i,title=t,score=.55,cosine=.55,matched=[]) for i,t,_ in rows]
        self.assertEqual(rerank(rows,"线性代数基础",primary,1,{})[0]["line"],2)

    def test_compact(self):
        hit=dict(excerpt="private",line=45,flags=["math"],title="例子")
        data=dict(note_sha256="hash",items=[dict(action="review",excerpt="draft",related=[hit])])
        short=compact(data)
        self.assertNotIn("private",str(short))
        self.assertEqual(short["items"][0]["related"][0]["flags"],["math"])
        self.assertEqual(short["note_sha256"],"hash")
        self.assertIn("excerpt",hit)

    def test_context(self):
        with tempfile.TemporaryDirectory() as t:
            note=Path(t)/"n.md"
            note.write_text("# 课程\n## 小节\n正文",encoding="utf8")
            self.assertEqual(hybrid.run(note,["正文"])["items"][0]["hits"][0]["trail"],["课程"])

    def test_case(self):
        self.assertIn("get_value",fragments("Get_Value 如何调用"))

    def test_limit(self):
        rows=[(i,"测试词","测试词") for i in range(10)]
        self.assertEqual(len(rerank(rows,"测试词",[],3,{})),3)


class Profile(unittest.TestCase):
    def test_external(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"private.md"
            p.write_text("secret",encoding="utf8")
            with patch.dict(os.environ,OBSIDIAN_NOTE_PROFILE=str(p)):
                self.assertTrue(doctor.profile_info()["exists"])
                self.assertNotIn("secret",str(doctor.profile_info()))

    def test_template(self):
        with patch.dict(os.environ,OBSIDIAN_NOTE_PROFILE=str(doctor.ROOT/"references/vault-profile.md")):
            with self.assertRaises(ValueError):
                doctor.profile_info()

    def test_relative(self):
        with patch.dict(os.environ,OBSIDIAN_NOTE_PROFILE="private.md"):
            with self.assertRaises(ValueError):
                doctor.profile_info()

    def test_default(self):
        with patch.dict(os.environ,OBSIDIAN_NOTE_PROFILE=""):
            self.assertFalse(Path(doctor.profile_info()["path"]).is_relative_to(doctor.ROOT))


if __name__ == "__main__":
    unittest.main()
