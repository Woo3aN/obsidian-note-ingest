"""Paragraph alignment and evidence for read-only draft review."""
from collections import Counter, defaultdict
import hashlib
import re

from _common import Fence
from core.markdown import PLACEHOLDER_CALLOUT, sections
from core.media import describe
from vaultio import decoded


def passages(text):
    """以空行或标题为界。围栏、表格与展示公式作为整体保留。"""
    for section in sections(text):
        if "相关链接" in section["trail"] + [section["title"]]:
            continue
        fence = Fence()
        pending = display = False
        block = []
        offset = section["line"] + bool(section["title"])
        for num, line in enumerate(section["body"].splitlines() + [""], offset):
            protected = fence.skip(line, num)
            if not protected:
                if re.match(r"^\s*>\s*\[!", line):
                    pending = bool(PLACEHOLDER_CALLOUT.match(line))
                    line = ""
                elif not line.lstrip().startswith(">"):
                    pending = False
                if pending:
                    continue
                if line.count("$$") % 2:
                    display = not display
            if line.strip() or protected or display:
                if not block:
                    start = num
                block.append(line)
            elif block:
                content = "\n".join(block).strip()
                if content not in ("---", "***", "___", ">"):
                    yield dict(line=start, heading=section["line"], title=section["title"], trail=section["trail"],
                               end=num-1, text=content)
                block = []
        if block:
            raise ValueError(f"第 {start} 行附近的代码或公式围栏未闭合")


def grams(text):
    s = re.sub(r"[\s，。；、：*#]", "", text.casefold())
    return {s[i:i+2] for i in range(len(s)-1)} or {s}


def changed_facts(old, new):
    """只做差异提示，不裁决事实。"""
    number = r"\d+(?:\.\d+)?"
    flags = []
    if re.findall(number, old) != re.findall(number, new):
        flags.append("numbers")
    if re.findall(r"\$[^$]+\$", old) != re.findall(r"\$[^$]+\$", new):
        flags.append("math")
    if re.findall(r"不|无|否|禁止|允许|必须|至多|至少|[<>≤≥]", old) != re.findall(
            r"不|无|否|禁止|允许|必须|至多|至少|[<>≤≥]", new):
        flags.append("conditions")
    return flags


def comparable(old, new):
    """Shared TeX commands alone do not establish a common claim."""
    def prose(text):
        return re.sub(r"[^a-zA-Z\u3400-\u9fff]", "", re.sub(r"\$\$.*?\$\$|\$[^$\n]*\$", "", text, flags=re.S))

    a, b = prose(old), prose(new)
    if min(len(a), len(b)) >= 3:
        return bool(grams(a) & grams(b))

    def shape(text):
        return re.sub(r"\s+|\$|\\(?:quad|qquad|,|;)", "", re.sub(r"\d+(?:\.\d+)?", "N", text))
    return bool(shape(old)) and shape(old) == shape(new)


def same_context(old, new):
    """A partial draft may omit outer headings, but named parents must agree."""
    trail = new["trail"]
    return (old["title"] == new["title"] and
            (not trail or old["trail"][-len(trail):] == trail))


def plan(note, draft, limit=3, image_hashes=False):
    """全文只在本地内存中比对。给 Agent 返回短摘录和位置，不自动写入。"""
    if note == draft.resolve() or note.samefile(draft):
        raise ValueError("目标笔记与整理稿不能为同一文件")
    raw, incoming = note.read_bytes(), draft.read_bytes()
    cache = {} if image_hashes else None
    old_root, new_root = note.resolve().parent, draft.resolve().parent
    prior = [describe(p, old_root, cache) for p in passages(decoded(raw))]
    images = defaultdict(list)
    index, titles, exact = defaultdict(list), defaultdict(list), defaultdict(list)
    sizes = []
    for idx, para in enumerate(prior):
        if para["media"] and all(para["media"]):
            images[para["media"]].append(idx)
        if para["standalone"]:
            sizes.append(0)
            continue
        features = grams(para["prose"])
        sizes.append(len(features))
        for feature in features:
            index[feature].append(idx)
        if para["title"]:
            titles[para["title"]].append(idx)
        exact[para["text"]].append(idx)
    result = []
    for part in passages(decoded(incoming)):
        describe(part, new_root, cache)
        text = part["text"]
        media = part["media"]
        identical = images.get(media, [])
        if part["standalone"]:
            matches = [prior[i] for i in identical if prior[i]["standalone"]]
            # Reusing an illustration in another context is not a duplicate paragraph.
            exact_image = (len(matches) == 1 and same_context(matches[0], part)
                           and matches[0]["alt"]==part["alt"])
            candidates = [dict(title=p["title"], trail=p["trail"], line=p["line"], end=p["end"], heading=p["heading"],
                               excerpt=p["text"][:180], similarity=1., flags=[], comparable=False)
                          for p in matches[:limit]]
            action = "exact" if exact_image else "review" if matches or not all(media) else "new_candidate"
            result.append(dict(action=action, title=part["title"], line=part["line"], end=part["end"],
                               excerpt=text[:180], candidates=candidates, image_only=True,
                               image_status="same_bytes" if matches else "unverified" if not all(media) else "unmatched"))
            continue
        features = grams(part["prose"])
        same = exact.get(text, [])
        if media:
            same = [idx for idx in same if idx in identical]
        matching_titles = set(titles.get(part["title"], []))
        hits = Counter(idx for token in features for idx in index.get(token, ()))
        ids = set(same) if same else set(hits) | matching_titles
        ranked = []
        for idx in ids:
            old = prior[idx]
            score = 2 * hits[idx] / (len(features) + sizes[idx])
            if score < .15 and idx not in matching_titles:
                continue
            ranked.append((score + .12 * (idx in matching_titles), idx, score))
        ranked.sort(key=lambda x: (-x[0], x[1]))
        candidates = []
        for _, idx, score in ranked[:limit]:
            old = prior[idx]
            candidates.append(dict(title=old["title"], trail=old["trail"], line=old["line"], end=old["end"],
                                   heading=old["heading"], excerpt=old["text"][:180],
                                   similarity=round(score, 4), flags=changed_facts(old["prose"], part["prose"]),
                                   comparable=bool(old["title"] and old["title"] == part["title"])
                                   or comparable(old["prose"], part["prose"])))
        if same:
            action = "exact" if len(same) == 1 and (not part["title"] or same_context(prior[same[0]], part)) else "review"
        elif not candidates:
            action = "new_candidate" if all(media) else "review"
        elif candidates[0]["comparable"] and candidates[0]["flags"] and candidates[0]["similarity"] >= .4:
            action = "verify_changes"
        else:
            action = "review"
        result.append(dict(action=action, title=part["title"], line=part["line"],
                           end=part["end"], excerpt=text[:180], candidates=candidates))
    if not result:
        raise ValueError("整理稿没有可比对的正文")
    return dict(note_sha256=hashlib.sha256(raw).hexdigest(),
                draft_sha256=hashlib.sha256(incoming).hexdigest(),
                counts=dict(Counter(p["action"] for p in result)), items=result)
