"""章节定位与文本插入，保持旧版行号约定。"""
import re

from _common import Fence

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
# 「占位 / 预告」类色块：块内往往列满了还没写的术语，算进正文会让查重虚高
# 普通 info 块也会包含定义，只有标题明确表示导航或未完成时才排除块内正文。
PLACEHOLDER_CALLOUT = re.compile(
    r"^\s*>\s*\[!(?:todo\]|info\][+-]?\s*(?:$|.*(?:预告|待学|待补|待整理|未讲|"
    r"尚未|未覆盖|下次课|下节课|笔记范围|本章范围|课程范围|目录|导航|相关链接)))", re.I
)
# 文末导航段：是进度说明，不是知识内容
LINK_SECTION = re.compile(r"^#{1,6}\s*相关链接\s*$")


def parse_headings(text: str) -> list[dict]:
    """解析标题，跳过代码块内的 # 。返回 [{line, level, title, raw}]。line 从 0 开始。"""
    heads: list[dict] = []
    fence = Fence()
    for i, line in enumerate(text.splitlines()):
        if fence.skip(line, i):
            continue
        m = HEADING.match(line)
        if m:
            title = re.sub(r"\s*#+\s*$", "", m.group(2)).strip()
            heads.append({"line": i, "level": len(m.group(1)), "title": title, "raw": line})
    return heads


def frontmatter_span(text: str) -> tuple[int, int]:
    """返回 frontmatter 占用的行区间 [start, end)，无则 (0, 0)。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return (0, 0)
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return (0, i + 1)
    return (0, 0)


def section_bounds(text: str, target: str, mode: str = "end-of-section") -> tuple[int, int] | None:
    """定位标题所在章节的行区间。返回 (插入行号, 章节结束行号)。"""
    heads = parse_headings(text)
    lines = text.splitlines()
    if not heads:
        return None

    candidates = [i for i, h in enumerate(heads)
                  if target.strip() in (h["raw"].strip(), h["title"])]
    if not candidates and target.strip():
        candidates = [i for i, h in enumerate(heads) if target.strip() in h["title"]]
    if len(candidates) > 1:
        raise ValueError("锚点不唯一，请使用含井号的完整标题，或改用 patch")
    if not candidates:
        return None
    idx = candidates[0]
    cur = heads[idx]
    if mode == "after-heading":
        return (cur["line"] + 1, cur["line"] + 1)

    end = len(lines)
    for h in heads[idx + 1:]:
        if h["level"] <= cur["level"]:
            end = h["line"]
            break
    return (cur["line"] + 1, end)


def insert_text(text: str, at: int, content: str) -> str:
    lines = text.splitlines()
    content = content.strip("\n")
    block = content.splitlines()
    # 保证与上下文有空行分隔
    before = at > 0 and lines[at - 1].strip() != ""
    pad_before = [""] if before else []
    after_needed = at < len(lines) and lines[at].strip() != ""
    pad_after = [""] if after_needed else []
    new = lines[:at] + pad_before + block + pad_after + lines[at:]
    return "\n".join(new).rstrip("\n") + "\n"


def sections(text):
    """正文直接归属最近标题。记下完整子树边界，避免重复索引子章节。"""
    lines = text.splitlines()
    start = frontmatter_span(text)[1]
    heads = parse_headings("\n".join(lines[start:]))
    stack, rows = [], []
    if not heads or heads[0]["line"] > 0:
        end = start + heads[0]["line"] if heads else len(lines)
        if any(x.strip() for x in lines[start:end]):
            rows.append(dict(title="", trail=[], line=start + 1, end=end, tree_end=end,
                             body="\n".join(lines[start:end])))
    for idx, h in enumerate(heads):
        pos = h["line"] + start
        while stack and stack[-1][0] >= h["level"]:
            stack.pop()[1]["tree_end"] = pos
        end = start + heads[idx + 1]["line"] if idx + 1 < len(heads) else len(lines)
        row = dict(title=h["title"], trail=[r["title"] for _, r in stack],
                   line=pos + 1, end=end, tree_end=len(lines), body="\n".join(lines[pos+1:end]))
        stack.append((h["level"], row))
        rows.append(row)
    return rows
