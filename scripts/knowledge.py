"""按文件或目录建立库外索引，搜索章节，按需读取原文。"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

from core.markdown import sections
from core.planning import changed_facts, comparable, grams, passages, plan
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


def execute(args):
    scope = args.scope.expanduser().resolve()
    if args.cmd == "plan":
        return plan(scope, args.draft.expanduser(), args.limit, getattr(args, "image_hashes", False))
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
            cmd.add_argument("--image-hashes", action="store_true", help="读取笔记目录内的相对路径图片并比对 SHA-256")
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
