"""知识点清单、候选笔记检查和本地收录记录。"""
from __future__ import annotations

import argparse
from _common import Fence, skill_version
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def locations(text):
    """沿用 extract.py 输出的页码与时间标记。无标记时使用提取稿行号。"""
    pages, times, paragraphs = [], [], []
    clean = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    start = True
    for n, line in enumerate(clean.splitlines(), 1):
        if start and line.strip():
            paragraphs.append(f"L{n}")
        start = not line.strip()
    raw_cues = []
    for n, line in enumerate(text.splitlines(), 1):
        page = re.match(r"^<!-- (?:slide (\d+)|第 (\d+) 页)", line)
        ts = re.match(r"^\[(\d{1,3}:\d\d(?::\d\d)?)\]", line)
        cue = re.match(r"^\s*((?:\d{1,3}:)?\d\d:\d\d[.,]\d{1,3})\s*-->", line)
        if cue:
            raw_cues.append(f"{cue[1]} L{n}")
        if page:
            pages.append("slide " + page[1] if page[1] else "p." + page[2])
        elif ts:
            times.append((n, ts[1]))
    if pages:
        return pages
    if raw_cues:
        return raw_cues
    if times:
        prefix = [p for p in paragraphs if int(p[1:]) < times[0][0]]
        return prefix + [f"{ts} L{n}" for n, ts in times]
    return paragraphs or ["全文或图像"]


def describe(source, extract):
    source, extract = Path(source).resolve(), Path(extract).resolve()
    data = extract.read_bytes()
    return dict(path=str(source), extract=str(extract), sha256=file_hash(source),
                extract_sha256=digest(data), locations=locations(data.decode("utf-8-sig")))


def units(sources):
    return {f"S{i}.{j}": loc for i, src in enumerate(sources, 1)
            for j, loc in enumerate(src["locations"], 1)}


def initialize(pairs, out):
    import yaml
    sources = [describe(*pair) for pair in pairs]
    if len({s["sha256"] for s in sources}) != len(sources):
        raise ValueError("同一份材料重复传入，请去重")
    points = [dict(topic="", refs=[key], status="pending", section="", evidence="")
              for key in units(sources)]
    with out.open("x", encoding="utf8", newline="\n") as f:
        yaml.safe_dump(dict(schema=1, sources=sources, points=points), f,
                       allow_unicode=True, sort_keys=False, width=120)
    return {"locations": units(sources), "pending": len(points)}


def load_manifest(path, note):
    import yaml

    class UniqueLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            mapping = super().construct_mapping(node, deep=deep)
            if len(mapping) != len(node.value):
                raise ValueError(f"清单有重复键，请检查第 {node.start_mark.line + 1} 行附近")
            return mapping

    try:
        doc = yaml.load(path.read_text(encoding="utf-8-sig"), Loader=UniqueLoader)
    except yaml.YAMLError as e:
        raise ValueError(f"清单 YAML 格式错误：{e}") from e
    if not isinstance(doc, dict) or doc.get("schema") != 1:
        raise ValueError("需要 schema 1 的清单")
    for key in ("sources", "points"):
        rows = doc.get(key)
        if not isinstance(rows, list) or not rows or not all(isinstance(x, dict) for x in rows):
            raise ValueError(f"{key} 必须是非空对象列表")
    if note == path.resolve():
        raise ValueError("清单不能兼作目标笔记")
    seen = set()
    for i, src in enumerate(doc["sources"], 1):
        if not all(isinstance(src.get(k), str) and src[k] for k in ("path", "extract")):
            raise ValueError(f"S{i} 缺少材料或提取稿路径")
        if note in (Path(src["path"]).resolve(), Path(src["extract"]).resolve()):
            raise ValueError("原材料和提取稿不能兼作目标笔记")
        if describe(src["path"], src["extract"]) != src:
            raise ValueError(f"S{i} 材料、提取稿或定位信息有变化，请重新生成清单")
        if src["sha256"] in seen:
            raise ValueError(f"S{i} 材料重复")
        seen.add(src["sha256"])
    return doc


def sections(text):
    """保留公式和代码，排除元数据、注释、预告、标题及相关链接。"""
    from vaultio import parse_headings, frontmatter_span, PLACEHOLDER_CALLOUT, LINK_SECTION
    lines = text.splitlines()[frontmatter_span(text)[1]:]
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", "\n".join(lines), flags=re.S)
    heads = {h["line"]: h for h in parse_headings(text)}
    result = {}
    active = []
    skip_level = None
    placeholder = False
    fence = Fence()
    for i, line in enumerate(text.splitlines()):
        if i in heads:
            h = heads[i]
            placeholder = False
            if skip_level and h["level"] <= skip_level:
                skip_level = None
            if LINK_SECTION.match(line):
                skip_level = h["level"]
            active = [(level, buf) for level, buf in active if level < h["level"]]
            buf = []
            result.setdefault(h["raw"].strip(), []).append(buf)
            active.append((h["level"], buf))
            continue
        if skip_level:
            continue
        if fence.boundary(line, i):
            continue
        if not fence.marker:
            if re.match(r"^\s*>\s*\[!", line):
                placeholder = bool(PLACEHOLDER_CALLOUT.match(line))
                continue
            if not line.lstrip().startswith(">"):
                placeholder = False
            if placeholder:
                continue
        for _, buf in active:
            buf.append(line.strip())
    return result


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def matches(index, section, quote):
    entries = index.get(section, [])
    return len(entries) == 1 and any(quote in line for line in entries[0])


def audit(doc, candidate, previous=None):
    locs = units(doc["sources"])
    current = sections(candidate)
    old = sections(previous) if previous is not None else None
    issues, topics, used, counts = [], set(), set(), Counter()
    conflicts = 0
    for i, point in enumerate(doc["points"], 1):
        extra = set(point) - {"topic", "refs", "status", "section", "evidence",
                              "claims", "resolution", "reason"}
        if extra:
            issues.append(f"#{i} 未知字段 {extra}")
        topic = point.get("topic")
        label = f"#{i}"
        if not nonempty(topic):
            issues.append(f"{label} 缺少知识点名称")
        elif topic.strip() in topics:
            issues.append(f"{label} 同一主题请合并来源，或细分不同条件")
        else:
            topics.add(topic.strip())
            label += " " + topic
        refs = point.get("refs")
        if (not isinstance(refs, list) or not refs or not all(nonempty(k) and k in locs for k in refs)
                or len(set(refs)) != len(refs)):
            issues.append(f"{label} 来源编号缺失、重复或无效")
            continue
        used.update(refs)
        status = point.get("status")
        if status not in ("included", "existing", "ignored"):
            issues.append(f"{label} 尚未处理")
            continue
        counts[status] += 1
        claims = point.get("claims", {})
        if "claims" in point or "resolution" in point or len({r.split(".")[0] for r in refs}) > 1:
            if (not isinstance(claims, dict) or set(claims) != set(refs)
                    or not all(nonempty(v) for v in claims.values())):
                issues.append(f"{label} 请为每个来源位置填写 claims")
            elif len({v.strip() for v in claims.values()}) > 1:
                conflicts += 1
                if not nonempty(point.get("resolution")):
                    issues.append(f"{label} 来源说法不同，缺少核对依据和取舍结论")
        if status == "ignored":
            if not nonempty(point.get("reason")):
                issues.append(f"{label} 缺少忽略理由")
            continue
        sec, quote = point.get("section"), point.get("evidence")
        if not nonempty(sec) or not nonempty(quote) or not matches(current, sec, quote.strip()):
            issues.append(f"{label} 标题不唯一或正文证据缺失")
        elif status == "existing" and old is not None and not matches(old, sec, quote.strip()):
            issues.append(f"{label} 原笔记中找不到已有证据")
    if not counts["included"] and not counts["existing"]:
        issues.append("没有可核对的正文知识点，全部忽略时无需写入")
    missing = sorted(set(locs) - used)
    if missing:
        issues.append("遗漏材料位置 " + ", ".join(missing))
    return dict(ok=not issues, locations=len(locs), points=len(doc["points"]),
                counts=dict(counts), conflicts=conflicts, issues=issues)


def prepare(manifest, note, text, previous=None):
    doc = load_manifest(Path(manifest), note)
    report = audit(doc, text, previous)
    if not report["ok"]:
        raise ValueError("覆盖检查未通过：" + "；".join(report["issues"]))
    print("[覆盖检查] " + json.dumps(report, ensure_ascii=False))
    return doc


def folder(note):
    key = digest(os.path.normcase(note.name).encode("utf8"))
    return note.parent / ".note-ingest" / key


def index_key(payload):
    fields = ("schema", "target", "note_sha256", "sources", "points")
    return digest(json.dumps({k: payload.get(k) for k in fields}, sort_keys=True).encode())


def read_index(path):
    data = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(data, dict) or data.get("id") != path.stem or index_key(data) != path.stem:
        raise ValueError(f"记录校验失败：{path.name}")
    return data


def record(note, doc, expected):
    """只持久化索引，文件名由内容确定，补登记可安全重试。"""
    raw = note.read_bytes()
    if digest(raw) != expected:
        raise ValueError("笔记已变化，请重新检查覆盖")
    index = sections(raw.decode("utf-8-sig"))
    sources = [{"name": Path(s["path"]).name, "sha256": s["sha256"],
                "locations": s["locations"]} for s in doc["sources"]]
    points = []
    for p in doc["points"]:
        item = {k: p[k] for k in ("topic", "refs", "status")}
        if p["status"] != "ignored":
            item["section"] = p["section"]
            line = next(line for line in index[p["section"]][0] if p["evidence"].strip() in line)
            item["line_sha256"] = digest(line.encode())
        if p.get("resolution"):
            item["resolved"] = True
        points.append(item)
    payload = dict(schema=1, target=note.name, note_sha256=expected, sources=sources, points=points)
    key = index_key(payload)
    root = folder(note)
    dest = root / (key + ".json")
    if dest.exists():
        read_index(dest)
        return key
    root.mkdir(parents=True, exist_ok=True)
    payload.update(id=key, recorded_at=datetime.now(timezone.utc).isoformat(), version=skill_version())
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(json.dumps(payload, ensure_ascii=False, indent=2).encode())
            f.flush()
            os.fsync(f.fileno())
        except OSError:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if file_hash(note) != expected:
            raise ValueError("笔记已变化，请重新检查覆盖")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return key


def history(note, source=None, topic=None):
    wanted = file_hash(source) if source else None
    raw = note.read_bytes() if note.exists() else None
    now = digest(raw) if raw is not None else None
    index = sections(raw.decode("utf-8-sig")) if raw else {}
    line_hashes = {title: {digest(line.encode()) for line in blocks[0]}
                   for title, blocks in index.items() if len(blocks) == 1}
    results = []
    for path in folder(note).glob("*.json"):
        item = read_index(path)
        if item.get("schema") != 1:
            raise ValueError("不支持的索引格式")
        sources = item["sources"]
        exact = {i for i, s in enumerate(sources, 1) if s["sha256"] == wanted}
        named = {i for i, s in enumerate(sources, 1) if source and s["name"] == source.name}
        if source and not (exact or named):
            continue
        points = []
        locs = units(sources)
        for p in item["points"]:
            if topic and topic.casefold() not in p["topic"].casefold():
                continue
            refs = {r: sources[int(r.split(".")[0][1:]) - 1]["name"] + " " + locs[r]
                    for r in p["refs"] if not source or int(r.split(".")[0][1:]) in (exact or named)}
            if refs:
                match = None
                if "line_sha256" in p:
                    match = p["line_sha256"] in line_hashes.get(p["section"], set())
                points.append(dict(p, refs=refs, evidence_matches=match))
        if points:
            results.append(dict(id=item["id"], recorded_at=item["recorded_at"],
                                note_matches=now == item["note_sha256"],
                                source_match=("exact" if exact else "same_name_changed") if source else None,
                                points=points))
    return {"records": sorted(results, key=lambda x: x["recorded_at"], reverse=True)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    commands = ap.add_subparsers(dest="cmd", required=True)
    init = commands.add_parser("init", help="从材料和对应提取稿生成待核对清单")
    init.add_argument("--source", nargs=2, action="append", required=True, metavar=("材料", "提取稿"))
    init.add_argument("--out", type=Path, required=True)
    for cmd in ("audit", "record", "history", "progress"):
        parser = commands.add_parser(cmd)
        parser.add_argument("note", type=Path)
        if cmd == "history":
            parser.add_argument("--source", type=Path)
            parser.add_argument("--topic")
        else:
            parser.add_argument("--manifest", type=Path, required=True)
            if cmd == "progress":
                parser.add_argument("--courseware", default="S1")
                parser.add_argument("--transcript", default="S2")
                parser.add_argument("--through", help="已确认的课件截止编号，例如 S1.25")
            if cmd == "record":
                parser.add_argument("--expect-sha256", required=True)
    args = ap.parse_args()
    if args.cmd == "init":
        result = initialize(args.source, args.out)
    else:
        note = args.note.resolve()
        if args.cmd == "history":
            result = history(note, args.source, args.topic)
        else:
            doc = load_manifest(args.manifest, note)
            raw = note.read_bytes()
            result = audit(doc, raw.decode("utf-8-sig"))
            result["sha256"] = digest(raw)
            if args.cmd == "progress":
                from core.course import progress
                data = progress(doc, units(doc["sources"]), args.courseware, args.transcript, args.through)
                result["progress"] = data
                if data["beyond_confirmed"]:
                    result["issues"].append("存在超过已确认授课范围的新增主题，请核实")
                    result["ok"] = False
            if args.cmd == "record" and result["ok"]:
                result["id"] = record(note, doc, args.expect_sha256)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        raise SystemExit(main())
    except (OSError, ValueError, ImportError, KeyError, TypeError, IndexError, AttributeError) as e:
        print(f"[错误] {e}", file=sys.stderr)
        raise SystemExit(2)
