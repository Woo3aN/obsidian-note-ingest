"""按文件或目录建立库外索引，搜索章节，按需读取原文。"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

from _common import Fence
from core.markdown import PLACEHOLDER_CALLOUT, sections
from vaultio import decoded, list_vaults

SCHEMA = 1
APP_ID = 0x4F4E494B


def cache_file(scope):
    override = os.getenv("OBSIDIAN_NOTE_INDEX_DIR")
    if override:
        base = Path(override).expanduser()
        if not base.is_absolute():
            raise ValueError("OBSIDIAN_NOTE_INDEX_DIR 必须是绝对路径")
    elif sys.platform == "win32":
        base = Path(os.environ["LOCALAPPDATA"]) / "obsidian-note-ingest"
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Caches/obsidian-note-ingest"
    else:
        base = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache") / "obsidian-note-ingest"
    key = hashlib.sha256(os.path.normcase(str(scope)).encode()).hexdigest()
    dest = base / "indexes" / key / "knowledge.db"
    root = scope.parent if scope.is_file() else scope
    protected = [root] + [Path(v["path"]).resolve() for v in list_vaults() if v["exists"]]
    if dest.is_symlink() or (dest.exists() and dest.stat().st_nlink > 1):
        raise ValueError("索引文件不能使用链接")
    target = dest.resolve()
    if not target.is_relative_to(base.resolve()):
        raise ValueError("索引路径不能通过链接跳出缓存根目录")
    if any(target.is_relative_to(p) for p in protected) or any(
            (p / ".obsidian").exists() for p in target.parents):
        raise ValueError("索引位置在笔记目录或 Obsidian 库内，请改用库外目录")
    return target


def read_section(note, line, title, children, offset, limit, expected):
    raw = note.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if expected and sha != expected:
        raise ValueError("笔记已变化，请重新定位章节")
    text = decoded(raw)
    found = [r for r in sections(text) if r["line"] == line or r["title"] == title]
    if len(found) != 1:
        raise ValueError("标题未找到或重名，请用 outline 或 search 返回的 --line 定位")
    row = found[0]
    end = row["tree_end" if children else "end"]
    data = "\n".join(text.splitlines()[row["line"]-1:end])
    if offset > len(data):
        raise ValueError("偏移量超出章节范围")
    stop = offset + limit
    return dict(title=row["title"], trail=row["trail"], line=row["line"], end=end, sha256=sha,
                text=data[offset:stop], next_offset=stop if stop < len(data) else None)


def scan(scope):
    if scope.is_file():
        yield scope.name, scope
        return

    def fail(error):
        raise error

    for parent, dirs, files in os.walk(scope, onerror=fail):
        root = Path(parent)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and
                         (root / d).resolve() == root / d)
        for name in sorted(files):
            path = root / name
            if name.startswith(".") or path.suffix.lower() != ".md" or path.is_symlink():
                continue
            if path.is_file() and path.resolve().is_relative_to(scope):
                yield path.relative_to(scope).as_posix(), path


def setup(db):
    db.execute("CREATE TABLE files(path TEXT PRIMARY KEY, stamp TEXT, sha TEXT)")
    db.execute("""CREATE TABLE parts(id INTEGER PRIMARY KEY, path TEXT, line INTEGER,
                  last INTEGER, tree_end INTEGER, title TEXT, trail TEXT, body TEXT)""")
    db.execute("CREATE INDEX by_path ON parts(path)")
    try:
        db.execute("CREATE VIRTUAL TABLE terms USING fts5(title,body,content='parts',content_rowid='id',tokenize='trigram')")
    except sqlite3.OperationalError as exc:
        if not any(msg in str(exc).lower() for msg in ("no such module", "tokenizer")):
            raise
    else:
        db.execute("""CREATE TRIGGER add_term AFTER INSERT ON parts BEGIN
            INSERT INTO terms(rowid,title,body) VALUES(new.id,new.title,new.body); END""")
        db.execute("""CREATE TRIGGER del_term AFTER DELETE ON parts BEGIN
            INSERT INTO terms(terms,rowid,title,body) VALUES('delete',old.id,old.title,old.body); END""")
    db.execute(f"PRAGMA application_id={APP_ID}")
    db.execute(f"PRAGMA user_version={SCHEMA}")


def has_fts(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='terms'").fetchone())


def stamp(path):
    stat = path.stat()
    return f"{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}:{stat.st_ino}"


def sync(db, scope, rebuild=False, verify=False):
    db.execute("BEGIN IMMEDIATE")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, SCHEMA):
        raise ValueError("索引版本不兼容，请先清除该缓存")
    if rebuild:
        for table in ("terms", "parts", "files"):
            db.execute("DROP TABLE IF EXISTS " + table)
    if not version or rebuild:
        setup(db)
    cached = {r[0]: r[1:] for r in db.execute("SELECT path, stamp, sha FROM files")}
    changed = skipped = indexed = reused = 0
    for key, path in scan(scope):
        old = cached.pop(key, None)
        mark = stamp(path)
        if old and old[0] == mark and not verify:
            skipped += 1
            continue
        raw = path.read_bytes()
        if stamp(path) != mark:
            raise ValueError(f"扫描期间文件变化，请重试：{key}")
        sha = hashlib.sha256(raw).hexdigest()
        if old and old[1] == sha:
            db.execute("UPDATE files SET stamp=? WHERE path=?", (mark, key))
            skipped += 1
            continue
        try:
            rows = sections(decoded(raw))
        except UnicodeError as exc:
            raise ValueError(f"文件不是 UTF-8，未提交本次更新：{key}") from exc
        # Reuse identical sections, including after insertion or reordering.
        existing = defaultdict(list)
        for ident, title, trail, body, line, last, end in db.execute(
                "SELECT id,title,trail,body,line,last,tree_end FROM parts WHERE path=? ORDER BY id DESC", (key,)):
            existing[title, trail, body].append((ident, (line, last, end)))
        db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (key, mark, sha))
        for row in rows:
            identity = row["title"], json.dumps(row["trail"]), row["body"]
            position = row["line"], row["end"], row["tree_end"]
            if existing[identity]:
                ident, before = existing[identity].pop()
                if position != before:
                    db.execute("UPDATE parts SET line=?,last=?,tree_end=? WHERE id=?", (*position, ident))
                reused += 1
            else:
                db.execute("INSERT INTO parts(path,line,last,tree_end,title,trail,body) VALUES(?,?,?,?,?,?,?)",
                           (key, *position, *identity))
                indexed += 1
        db.executemany("DELETE FROM parts WHERE id=?",
                       ((ident,) for group in existing.values() for ident, _ in group))
        changed += 1
    for key in cached:
        db.execute("DELETE FROM parts WHERE path=?", (key,))
        db.execute("DELETE FROM files WHERE path=?", (key,))
    db.commit()
    return dict(updated=changed, unchanged=skipped, removed=len(cached),
                indexed_sections=indexed, reused_sections=reused)


def search(db, query, limit):
    query = query.strip()
    if not query or "\x00" in query:
        raise ValueError("关键词不能为空")
    fast = len(query) >= 3 and has_fts(db)
    source = "terms JOIN parts p ON p.id=terms.rowid" if fast else "parts p"
    where = "terms MATCH :phrase" if fast else "instr(lower(p.title),:q) OR instr(lower(p.body),:q)"
    order = "bm25(terms, 6, 1)," if fast else ""
    sql = f"""SELECT p.path,p.line,p.last,p.tree_end,p.title,p.trail,p.body,f.sha
              FROM {source} JOIN files f ON f.path=p.path WHERE {where}
              ORDER BY lower(p.title)=:q DESC, instr(lower(p.title),:q)>0 DESC,
              {order} p.path,p.line LIMIT :limit"""
    params = dict(q=query.lower(), phrase='"' + query.replace('"', '""') + '"', limit=limit)
    hits = []
    for path, line, last, end, title, trail, body, sha in db.execute(sql, params):
        start = max(body.lower().find(query.lower()) - 45, 0)
        hits.append(dict(path=path, line=line, end=last, tree_end=end, title=title,
                         trail=json.loads(trail), snippet=body[start:start+160].strip(), sha256=sha))
    return hits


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
                    yield dict(line=start, heading=section["line"], title=section["title"],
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


def plan(note, draft, limit=3):
    """全文只在本地内存中比对。给 Agent 返回短摘录和位置，不自动写入。"""
    if note == draft.resolve() or note.samefile(draft):
        raise ValueError("目标笔记与整理稿不能为同一文件")
    raw, incoming = note.read_bytes(), draft.read_bytes()
    prior = list(passages(decoded(raw)))
    index, titles, exact = defaultdict(list), defaultdict(list), defaultdict(list)
    sizes = []
    for idx, para in enumerate(prior):
        features = grams(para["text"])
        sizes.append(len(features))
        for feature in features:
            index[feature].append(idx)
        if para["title"]:
            titles[para["title"]].append(idx)
        exact[para["text"]].append(idx)
    result = []
    for part in passages(decoded(incoming)):
        text = part["text"]
        features = grams(text)
        same = exact.get(text, [])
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
            candidates.append(dict(title=old["title"], line=old["line"], end=old["end"],
                                   heading=old["heading"], excerpt=old["text"][:180],
                                   similarity=round(score, 4), flags=changed_facts(old["text"], text),
                                   comparable=bool(old["title"] and old["title"] == part["title"])
                                   or comparable(old["text"], text)))
        if same:
            action = "exact" if len(same) == 1 and (not part["title"] or same[0] in matching_titles) else "review"
        elif not candidates:
            action = "new_candidate"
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


def execute(args):
    scope = args.scope.expanduser().resolve()
    if args.cmd == "plan":
        return plan(scope, args.draft.expanduser(), args.limit)
    if args.cmd == "read":
        if not scope.is_file() or scope.suffix.lower() != ".md":
            raise ValueError("read 需要 Markdown 文件")
        return read_section(scope, args.line, args.title, args.children, args.offset,
                            args.limit, args.expect_sha256)
    dest = cache_file(scope)
    if dest.exists() and not dest.stat().st_size and args.cmd == "clear":
        raise ValueError("空文件无法确认归属，未清除")
    if dest.exists() and dest.stat().st_size:
        with closing(sqlite3.connect(dest.as_uri() + "?mode=ro", uri=True)) as check:
            if check.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise ValueError("目标不是本工具的索引，已停止操作")
    if args.cmd == "clear":
        if not args.yes:
            raise ValueError("仅清除所选范围的本机索引，确认请加 --yes")
        existed = dest.exists()
        dest.unlink(missing_ok=True)
        return dict(cleared=existed)
    if not dest.exists() and args.cmd != "build":
        if args.cmd == "status":
            return {"enabled": False}
        raise ValueError("此范围尚未启用索引，请先执行 build")
    if not (scope.is_dir() or scope.is_file() and scope.suffix.lower() == ".md"):
        raise ValueError("请选择存在的目录或 .md 文件")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    except PermissionError as exc:
        raise ValueError("缓存目录不可写，请将 OBSIDIAN_NOTE_INDEX_DIR 设为可写的库外绝对路径") from exc
    with closing(sqlite3.connect(dest, timeout=10)) as db:
        if os.name != "nt":
            dest.chmod(0o600)
        if args.cmd == "status" and not db.execute("PRAGMA user_version").fetchone()[0]:
            return {"enabled": False}
        result = {}
        if args.cmd != "status":
            result.update(sync(db, scope, getattr(args, "rebuild", False), args.verify))
        result.update(enabled=True, engine="fts5-trigram" if has_fts(db) else "sqlite-scan",
                      files=db.execute("SELECT count(*) FROM files").fetchone()[0],
                      sections=db.execute("SELECT count(*) FROM parts").fetchone()[0])
        if args.cmd == "related":
            from core.concepts import related
            result["hits"] = related(db, args.query, args.synonym, args.limit)
        if args.cmd == "search":
            result["hits"] = search(db, args.query, args.limit)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="cmd")
    for name, help_text in (("related", "按同义词和双链别名查找相关章节"), ("plan", "比较目标笔记与整理稿，生成只读增量计划"),
                            ("build", "增量建立库外索引"), ("search", "更新索引并搜索原文"),
                            ("read", "直接读取一个章节，不建索引"), ("status", "查看本机索引状态"),
                            ("clear", "移除指定范围的索引")):
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("scope", type=Path, help="Markdown 文件或目录路径")
        if name in ("build", "search", "related"):
            cmd.add_argument("--verify", action="store_true", help="逐文件核对内容哈希")
        if name == "plan":
            cmd.add_argument("--draft", type=Path, required=True)
            cmd.add_argument("--limit", type=int, default=3, help="每段最多返回几个候选")
        elif name == "build":
            cmd.add_argument("--rebuild", action="store_true", help="重建索引")
        elif name in ("search", "related"):
            if name == "related":
                cmd.add_argument("--synonym", action="append", default=[])
            cmd.add_argument("query", help="关键词或连续短语")
            cmd.add_argument("--limit", type=int, default=6)
        elif name == "read":
            pick = cmd.add_mutually_exclusive_group(required=True)
            pick.add_argument("--title", help="完整标题，不带井号")
            pick.add_argument("--line", type=int, help="标题所在行号，从 1 开始")
            cmd.add_argument("--children", action="store_true", help="包含下级小节")
            cmd.add_argument("--offset", type=int, default=0)
            cmd.add_argument("--limit", type=int, default=4000)
            cmd.add_argument("--expect-sha256")
        elif name == "clear":
            cmd.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if getattr(args, "limit", 1) < 1 or getattr(args, "offset", 0) < 0:
        parser.error("limit 必须为正，offset 不能为负")
    print(json.dumps(execute(args), ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, KeyError) as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        raise SystemExit(2)
