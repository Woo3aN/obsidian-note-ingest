"""Read-only review of prose and unambiguous wiki link targets."""
from collections import defaultdict
import re

from _common import Fence
from core.markdown import HEADING, PLACEHOLDER_CALLOUT, frontmatter_span, sections
from obsidian_lint import Report, lint_text

WIKI = re.compile(r"!?\[\[([^\]\n|]+)(?:\|[^\]\n]*)?\]\]")
INLINE = re.compile(r"(`+).*?\1|!?\[[^\]]*\]\([^)]*\)|https?://\S+|\$[^$\n]+\$")
POWER = re.compile(r"(?<![a-zA-Z0-9_.+*/^−-])2\s*\^\s*(\d{1,2})\s*[=＝]\s*(\d{1,21})(?![\d.,]|\s*[+\-*/^×÷%])")
UNITS = re.compile(r"(?<![a-zA-Z0-9_.+*/−-])(\d{1,12})\s*(B|KiB|MiB|GiB|TiB)\s*[=＝]\s*"
                   r"(\d{1,16})\s*(B|KiB|MiB|GiB|TiB)(?![a-zA-Z0-9]|\s*[+\-*/^×÷%])")
SCALE = {unit: 1024**i for i, unit in enumerate(("B", "KiB", "MiB", "GiB", "TiB"))}


def prose(text):
    lines = text.splitlines()
    start = frontmatter_span(text)[1]
    fence = Fence()
    placeholder = math = False
    for n, line in enumerate(lines[start:], start + 1):
        if fence.skip(line, n):
            continue
        if line.strip().startswith("$$"):
            math ^= line.count("$$") % 2 == 1
            continue
        if math or HEADING.match(line):
            continue
        if PLACEHOLDER_CALLOUT.match(line):
            placeholder = True
        if placeholder and line.lstrip().startswith(">"):
            continue
        placeholder = False
        clean = INLINE.sub(" ", line)
        yield n, WIKI.sub(" ", clean).strip(), WIKI.findall(clean)


def audit(text):
    report = Report()
    lint_text(text, report)
    findings = []

    def add(line, code, message, level="review"):
        findings.append(dict(line=line, code=code, message=message, level=level))

    for line, msg in report.errors:
        add(line, "lint", msg, "error")
    for line, msg in report.warns:
        add(line, "lint", msg)
    lines = text.splitlines()
    seen = {}
    for n, body, _ in prose(text):
        if re.search(r"截至目前|现阶段|目前最新|当今|今年|去年|明年", body):
            add(n, "relative_date", "核对来源日期，必要时注明年份或版本。")
        original = lines[n-1].strip()
        if len(body) >= 30 and "|" not in original:
            if original in seen:
                add(n, "repeat", f"与第 {seen[original]} 行正文相同，请核对是否有意复述。")
            seen.setdefault(original, n)
        for power, value in POWER.findall(body):
            if 2**int(power) != int(value):
                add(n, "power", f"请核对 2^{power}，计算值为 {2**int(power)}。")
        for x, u, y, v in UNITS.findall(body):
            if int(x)*SCALE[u] != int(y)*SCALE[v]:
                add(n, "bytes", f"请核对 {x} {u} 和 {y} {v} 的二进制换算。")
    return sorted(findings, key=lambda item: item["line"])


def targets(files, source, body):
    """Group by literal phrase, treating same-name targets as ambiguous."""
    candidates = defaultdict(list)
    for relative, path in files:
        base = relative[:-3]
        if re.search(r"[#|\[\]^\n]", base):
            continue
        candidates[path.stem].append((path, base, ""))
        for section in sections(path.read_text(encoding="utf-8-sig")):
            title = section["title"]
            if title and title != path.stem and not re.search(r"[#|\[\]^`*$]", title):
                candidates[title].append((path, base, title))
    for term, entries in candidates.items():
        if term not in body or len(entries) != 1 or not 3 <= len(term) <= 48 or term.isdigit():
            continue
        path, base, heading = entries[0]
        if path != source and term not in {"相关链接", "本章小结", "参考资料", "参考文献"}:
            yield term, base, heading


def links(text, files, source, limit):
    rows = list(prose(text))
    linked = {ref.strip().replace(".md#", "#").removesuffix(".md").casefold()
              for _, _, refs in rows for ref in refs}
    result = []
    for term, base, heading in targets(files, source, "\n".join(body for _, body, _ in rows)):
        suffix = "#" + heading if heading else ""
        if any((name + suffix).casefold() in linked
               for name in (base, base.split("/")[-1])):
            continue
        boundary = r"[a-zA-Z0-9_]"
        pattern = re.compile(r"(?<!" + boundary + ")" + re.escape(term) + "(?!" + boundary + ")")
        for n, body, _ in rows:
            if pattern.search(body):
                ref = base + suffix
                result.append(dict(line=n, term=term, target=ref, wiki=f"[[{ref}|{term}]]"))
                break
    return sorted(result, key=lambda x: (x["line"], -len(x["term"]), x["target"]))[:limit]
