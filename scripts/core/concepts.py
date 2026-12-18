"""Local concept lookup and evidence pairs for manual verification."""
from collections import defaultdict
import re

from core.review import prose


def related(db, query, synonyms, limit):
    """Use explicit alternatives and unambiguous wiki display names."""
    terms = {t.strip().casefold() for t in [query, *synonyms] if t.strip()}
    if not query.strip() or any("\x00" in term for term in terms):
        raise ValueError("关键词不能为空或含空字符")
    names = defaultdict(set)
    for body, in db.execute("SELECT body FROM parts WHERE instr(body,'[[')"):
        for ref, label in re.findall(r"\[\[([^\]|]+)\|([^\]|]+)\]\]", body):
            key = ref.split("/")[-1].removesuffix(".md").split("#")[-1].strip().casefold()
            if key and label.strip():
                names[label.strip().casefold()].add(key)
    expanded = set(terms)
    for label, keys in names.items():
        if len(keys) == 1 and (label in terms or keys & terms):
            expanded.update(keys | {label})
    result = []
    for path, line, title, body, sha in db.execute(
            "SELECT p.path,line,title,body,sha FROM parts p JOIN files f ON p.path=f.path"):
        head, content = title.casefold(), body.casefold()
        matches = sorted(t for t in expanded if t in head or t in content)
        if not matches:
            continue
        score = sum((4 if t in head else 1) + int(t in terms) for t in matches)
        start = max(0, min((content.index(t) for t in matches if t in content), default=0)-40)
        result.append(dict(path=path, line=line, title=title, sha256=sha,
                           matched=matches, score=score, snippet=body[start:start+160]))
    return sorted(result, key=lambda x: (-x["score"], x["path"], x["line"]))[:limit]


FACT = re.compile(r"\d+(?:\.\d+)?|至少|至多|允许|禁止|必须|不得|可以|不能|不|[<>≤≥]")


def conflicts(text, sections, changed_facts, limit):
    """Compare statements only when their surrounding words are identical."""
    groups = defaultdict(dict)
    result = []
    lines = text.splitlines()
    rows = iter(sections(text))
    following = next(rows, None)
    current = None
    for n, _, _ in prose(text):
        while following and following["line"] <= n:
            current, following = following, next(rows, None)
        if not current or "相关链接" in current["trail"] + [current["title"]]:
            continue
        raw = lines[n-1]
        if not raw or "`" in raw or "[[" in raw or "|" in raw:
            continue
        sentence = re.sub(r"^\s*(?:[-*>]|\d+[.)、])\s*", "", raw).strip()
        key = re.sub(r"[\s，。,:：；;*]", "", FACT.sub("", re.sub(r"\$[^$]+\$", "", sentence)))
        if len(key) < 5:
            continue
        item = dict(line=n, heading=current["line"], title=current["title"], excerpt=sentence[:200])
        group = groups[key]
        for old, prior in group.items():
            if prior["heading"] == item["heading"]:
                continue
            # A bare Big-O statement depends on the operation named by the heading.
            if (key in {"时间复杂度为", "空间复杂度为", "时间复杂度", "空间复杂度"}
                    and all(re.search(r"\$\s*O\s*\(", value) for value in (old, sentence))
                    and re.sub(r"^[\d.\s]+", "", prior["title"]) != re.sub(r"^[\d.\s]+", "", item["title"])):
                continue
            flags = changed_facts(old, sentence)
            if re.findall(r"允许|禁止|必须|不得|可以|不能|至少|至多", old) != re.findall(
                    r"允许|禁止|必须|不得|可以|不能|至少|至多", sentence) and "conditions" not in flags:
                flags.append("conditions")
            if flags:
                result.append(dict(first=prior, second=item, flags=flags))
                if len(result) == limit:
                    return result
                break
        group[sentence] = item
    return result
