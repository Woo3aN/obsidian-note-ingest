"""Read-only review of prose and unambiguous wiki link targets."""
from collections import defaultdict
import re

import yaml

from _common import Fence
from core.markdown import HEADING, PLACEHOLDER_CALLOUT, frontmatter_span, parse_headings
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


def aliases(header):
    try:
        fields = yaml.safe_load(header)
    except (yaml.YAMLError, ValueError, RecursionError):
        return
    if isinstance(fields, dict):
        for key in ("aliases", "alias"):
            values = fields.get(key, [])
            for value in values if isinstance(values, list) else [values]:
                if isinstance(value, str):
                    yield value.strip()


def targets(files, source, body):
    """Only keep phrases present in the source. Still check the entire scope for ambiguity."""
    candidates = defaultdict(list)

    def register(term, heading=""):
        if (3 <= len(term) <= 48 and not term.isdigit()
                and term in body and not re.search(r"[#|\[\]^`*$\r\n]", term)
                and not (heading and term in {"形式化定义", "输入输出", "输入与输出", "基本概念", "基本定义"})
                and term not in {"相关链接", "本章小结", "参考资料", "参考文献"}):
            candidates[term].append((path, base, heading))

    for relative, path in files:
        base = relative[:-3]
        if re.search(r"[#|\[\]^\n]", base):
            continue
        text = path.read_text(encoding="utf-8-sig")
        names = {path.stem}
        if text.startswith("---"):
            end = frontmatter_span(text)[1]
            if end:
                lines = text.splitlines()
                names.update(aliases("\n".join(lines[1:end-1])))
                text = "\n".join(lines[end:])
        for name in names:
            register(name)
        for heading in parse_headings(text):
            title = heading["title"]
            if title not in names:
                register(title, title)
    for term, entries in candidates.items():
        if len(entries) == 1 and entries[0][0] != source:
            yield term, *entries[0][1:]


def links(text, files, source, limit):
    rows = list(prose(text))
    linked = {ref.strip().replace(".md#", "#").removesuffix(".md").casefold()
              for _, _, refs in rows for ref in refs}
    patterns = []
    body = "\n".join(line for _, line, _ in rows)
    for term, base, heading in targets(files, source, body):
        suffix = "#" + heading if heading else ""
        if any((name + suffix).casefold() in linked
               for name in (base, base.split("/")[-1])):
            continue
        pattern = re.compile(r"(?<![a-zA-Z0-9_])" + re.escape(term) + r"(?![a-zA-Z0-9_])")
        patterns.append((term, base + suffix, pattern))
    patterns.sort(key=lambda item: (-len(item[0]), item[0]))
    result, seen = [], set()
    for n, line, _ in rows:
        occupied = set()
        for term, ref, pattern in patterns:
            if term not in line:
                continue
            for match in pattern.finditer(line):
                span = range(*match.span())
                if not occupied.isdisjoint(span):
                    continue
                occupied.update(span)
                if ref in seen:
                    continue
                seen.add(ref)
                result.append(dict(line=n, term=term, target=ref, wiki=f"[[{ref}|{term}]]"))
                if len(result) == limit:
                    return result
    return result


def structure(text):
    """Return optional editorial checks without rewriting headings or dates."""
    lines = text.splitlines()
    end = frontmatter_span(text)[1]
    result = []
    scope = False
    dates = []
    fence = Fence()
    comment = False
    for n, line in enumerate(lines[end:], end + 1):
        if fence.skip(line, n):
            continue
        if comment or "<!--" in line:
            comment = line.rfind("<!--") > line.rfind("-->") if "<!--" in line else "-->" not in line
            continue
        h = HEADING.match(line)
        if h and len(h[1]) >= 5 and not re.match(r"(?:\d+(?:\.\d+)*[、.）)\s]|第.+?[章节])", h[2].strip()):
            result.append(dict(code="deep_heading", line=n, title=h[2].strip()))
        if not line.startswith(">"):
            scope = False
        elif re.match(r"^>\s*\[!", line):
            scope = "本笔记范围" in line
        elif scope:
            for m in re.finditer(r"(?:^>\s*-\s*|[；;]\s*)(\d{1,2})/(\d{1,2})(?=\s|$)", line):
                dates.append((int(m[1]), int(m[2]), n))
    stamp = re.search(r"""(?m)^updated:\s*['"]?(\d{4})-(\d\d)-(\d\d)""", "\n".join(lines[:end]))
    if stamp and dates and not any((m, d) == (int(stamp[2]), int(stamp[3])) for m, d, _ in dates):
        m, d, n = dates[-1]
        result.append(dict(code="scope_date", line=n, last=f"{m}/{d}", updated="-".join(stamp.groups())))
    return result
