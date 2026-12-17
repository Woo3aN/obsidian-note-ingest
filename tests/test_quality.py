"""Synthetic math diagnostics, claim context and course boundaries."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from core.course import progress
from obsidian_lint import math_source
from knowledge import comparable
from hybrid import classify


def issues(text):
    return math_source(text.splitlines())[2]


class Math(unittest.TestCase):
    def test_split_frac(self):
        self.assertEqual([x["kind"] for x in issues("$\nrac{x}{y}$ 与 $z$")],["escape"])

    def test_tab(self):
        self.assertEqual(issues("$A\to B$")[0]["suggestion"],r"\to")

    def test_times(self):
        self.assertEqual(issues("$a\times b$")[0]["column"],3)

    def test_backspace(self):
        self.assertEqual(issues("$\beta$")[0]["suggestion"],r"\beta")

    def test_correct(self):
        self.assertFalse(issues(r"$A\to B$ 和 $\frac{x}{y}$"))

    def test_code(self):
        self.assertFalse(issues("~~~\n$A\to B$\n~~~"))

    def test_prose(self):
        self.assertFalse(issues("A\to B"))

    def test_yaml(self):
        self.assertFalse(issues("---\nx: $a\to b$\n---"))

    def test_unbalanced(self):
        self.assertEqual(issues(r"$\frac{a}{b$")[0]["kind"],"braces")

    def test_escaped(self):
        self.assertFalse(issues(r"$\{x$"))

    def test_environment(self):
        self.assertEqual(issues(r"$$\begin{matrix}x\end{aligned}$$")[0]["kind"],"environment")

    def test_nested(self):
        self.assertFalse(issues(r"$$\begin{aligned}\begin{matrix}x\end{matrix}\end{aligned}$$"))

    def test_missing_end(self):
        self.assertEqual(issues(r"$$\begin{matrix}x$$")[0]["kind"],"environment")

    def test_pipe(self):
        self.assertEqual(issues("> | $a|b$ |")[0]["kind"],"pipe")

    def test_non_table(self):
        self.assertFalse(issues("$|x|$"))

    def test_display(self):
        self.assertEqual(issues("$$\nx")[0]["kind"],"display")


class Course(unittest.TestCase):
    def setUp(self):
        self.locations={"S1.1":"p.1","S1.2":"p.2","S1.3":"p.3","S2.1":"L1"}
        self.row=dict(topic="定义",refs=["S1.2","S2.1"],status="included",
                      claims={"S1.2":"共5个","S2.1":"共6个"})
        self.doc=dict(points=[self.row])

    def report(self,through=None):
        return progress(self.doc,self.locations,"S1","S2",through)

    def test_boundary(self):
        self.assertEqual(self.report()["linked_through"],"S1.2")

    def test_next(self):
        self.assertEqual(self.report()["next_candidate"],"S1.3")

    def test_unknown(self):
        self.row["refs"]=["S1.2"]
        self.assertIsNone(self.report()["linked_through"])

    def test_confirm(self):
        self.assertEqual(self.report("S1.1")["beyond_confirmed"],["定义"])

    def test_end(self):
        self.assertIsNone(self.report("S1.3")["next_candidate"])

    def test_bad_ref(self):
        with self.assertRaises(ValueError):
            self.report("S2.1")

    def test_conflict(self):
        self.assertTrue(self.report()["disagreements"][0]["numeric_difference"])

    def test_resolved(self):
        self.row["resolution"]="逐一枚举"
        self.assertTrue(self.report()["disagreements"][0]["resolved"])

    def test_pending(self):
        self.row["status"]="pending"
        self.assertEqual(self.report()["covered"],0)

    def test_prior(self):
        self.row["status"]="existing"
        self.assertFalse(self.report("S1.1")["beyond_confirmed"])


class Context(unittest.TestCase):
    def test_formula(self):
        self.assertFalse(comparable(r"$$a\circ b=c$$",r"$$A\cup B=C$$"))

    def test_changed_number(self):
        self.assertTrue(comparable("$x=13$","$x=15$"))

    def test_changed_condition(self):
        self.assertTrue(comparable("最少需要3个元素","最多需要4个元素"))

    def test_no_automatic_skip(self):
        candidate=dict(flags=["math"],similarity=.85,comparable=False)
        self.assertEqual(classify(dict(action="review",candidates=[candidate]),[]),"uncertain")


if __name__=="__main__":
    unittest.main()
