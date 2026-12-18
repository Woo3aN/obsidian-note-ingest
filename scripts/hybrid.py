"""Read-only hybrid search and draft triage for a single Markdown note."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

from core import vectors
from core.retrieval import compact, rerank
from core.media import searchable
from knowledge import cache_file, decoded, passages, plan, sections


def chunks(text):
    for row in sections(text):
        title, body = row["title"], searchable(row["body"]).strip()
        if not body or "相关链接" in row["trail"]+[title]:
            continue
        for start in range(0, len(body), 480):
            yield (row["line"], title, body[start:start+540])
            if start+540 >= len(body):
                break


def terms_for(text, query, synonyms):
    terms = {s.casefold().strip() for s in [query, *synonyms] if s.strip()}
    aliases = {}
    for ref, label in re.findall(r"\[\[([^|\]\n]+)\|([^\]\n]+)\]\]", text):
        target = ref.split("/")[-1].split("#")[-1].removesuffix(".md").strip().casefold()
        if target and label.strip():
            aliases.setdefault(label.strip().casefold(), set()).add(target)
    expanded = set(terms)
    for label, targets in aliases.items():
        if len(targets) == 1 and (label in terms or terms & targets):
            expanded.update(targets | {label})
    return sorted(expanded)


def partial(rows, query, limit):
    return rerank(rows,query,[],limit,{})


def rank(rows, terms, matrix, question, limit):
    best = {}
    for idx, (line, title, body) in enumerate(rows):
        head, content = title.casefold(), body.casefold()
        hit = [t for t in terms if t in head or t in content]
        literal = max((1 if t in head else .45 for t in hit), default=0)
        cosine = sum(a*b for a,b in zip(matrix[idx], question)) if matrix else None
        if not hit and cosine is None:
            continue
        score = (cosine or 0) + .28*literal
        if line in best and best[line]["score"] >= score:
            continue
        pos = max(0, min((content.index(t) for t in hit if t in content), default=0)-40)
        best[line] = dict(line=line, title=title, matched=hit, score=round(score, 6),
                          cosine=round(cosine, 5) if cosine is not None else None,
                          excerpt=body[pos:pos+160])
    return sorted(best.values(), key=lambda x: (-x["score"], x["line"]))[:limit]


def classify(item, hits):
    if item["action"] == "exact":
        return "duplicate"
    if item.get("image_only"):
        return "new" if item["action"] == "new_candidate" else "uncertain"
    top = next(iter(item["candidates"]), None)
    if top and top["similarity"] == 1 and not top["flags"]:
        return "uncertain"
    if top and top["similarity"] >= .55 and top["flags"] and top.get("comparable", True):
        return "conflict"
    if top and not top["flags"] and top["similarity"] >= .55 and top["title"] == item["title"]:
        return "supplement"
    # Generic topics score well against many passages. Require a clear lead.
    scores = sorted((h["cosine"] for h in hits if h["cosine"] is not None), reverse=True)
    close = bool(scores and scores[0] >= .55 and (len(scores) == 1 or scores[0]-scores[1] >= .05))
    if (not top or top["similarity"] < .25) and not close and not any(h["matched"] for h in hits):
        return "new"
    return "uncertain"


def run(note, queries, draft=None, synonyms=(), mode="basic", port=11434, cache=False, limit=3, image_hashes=False, model=None):
    raw = note.read_bytes()
    text = decoded(raw)
    sha = hashlib.sha256(raw).hexdigest()
    rows = list(chunks(text))
    if not rows and not draft:
        raise ValueError("笔记没有正文")
    result = dict(note_sha256=sha, mode="basic", items=[])
    if draft:
        result.update(plan(note, draft, limit, image_hashes))
        incoming = draft.read_bytes()
        if sha != result["note_sha256"] or hashlib.sha256(incoming).hexdigest() != result["draft_sha256"]:
            raise ValueError("笔记或整理稿已变化，请重新执行")
        queries = [searchable(p["text"])[:540] for p in passages(decoded(incoming))]
        for i, item in enumerate(result["items"]):
            if item.get("image_only"):
                queries[i] = None
    if not queries or any(not q.strip() for q in queries if q is not None):
        raise ValueError("查询不能为空")
    matrix = None
    questions = [None]*len(queries)
    active = [i for i, q in enumerate(queries) if q is not None]
    if mode != "basic" and active and rows:
        path = cache_file(note).with_name("vectors.db") if cache else None
        try:
            matrix, encoded, stats = vectors.vectors(
                port, [title[:128]+" "+body for _,title,body in rows], [queries[i] for i in active], path, model)
            for i, vec in zip(active, encoded):
                questions[i] = vec
            result.update(mode="hybrid", vectors=stats)
        except vectors.Unavailable as exc:
            if mode != "auto":
                raise
            result.update(fallback=str(exc))
    trails = {} if draft else {row["line"]: row["trail"] for row in sections(text)}
    for idx, (q, question) in enumerate(zip(queries, questions)):
        if q is None:
            item = result["items"][idx]
            item.update(suggestion=classify(item, []), related=[])
            continue
        terms = [q.casefold()] if draft else terms_for(text, q, synonyms)
        hits = rank(rows, terms, matrix, question, max(limit, 2) if draft else len(rows))
        if draft:
            item = result["items"][idx]
            item.update(suggestion=classify(item, hits), related=hits[:limit])
        else:
            hits = rerank(rows, q, hits, limit, trails)
            result["items"].append(dict(query=q, hits=hits))
    if draft:
        result["suggestions"] = dict(Counter(x["suggestion"] for x in result["items"]))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("note", type=Path)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--query", action="append")
    action.add_argument("--draft", type=Path)
    action.add_argument("--clear-cache", action="store_true")
    cli.add_argument("--synonym", action="append", default=[])
    cli.add_argument("--mode", choices=["basic","auto","hybrid"], default="basic")
    cli.add_argument("--model", help="本机 Ollama 向量模型名，优先于 OBSIDIAN_NOTE_EMBED_MODEL")
    cli.add_argument("--port", type=int, default=11434)
    cli.add_argument("--image-hashes", action="store_true", help="仅在草稿比对时核对本地图片字节")
    cli.add_argument("--compact", action="store_true", help="省略原文摘录，保留位置和差异标记")
    cli.add_argument("--cache", action="store_true")
    cli.add_argument("--limit", type=int, default=3)
    args = cli.parse_args()
    note = args.note.expanduser().resolve()
    if not 1 <= args.limit <= 100 or not 1 <= args.port <= 65535:
        cli.error("limit 应为 1–100，port 应为 1–65535")
    if args.model and args.mode == "basic":
        cli.error("--model 需要 --mode hybrid 或 auto")
    if args.image_hashes and not args.draft:
        cli.error("--image-hashes 需要 --draft")
    if args.synonym and len(args.query or []) != 1:
        cli.error("同义词仅适用于单条查询")
    if args.cache and args.mode == "basic":
        cli.error("向量缓存需要 auto 或 hybrid 模式")
    if args.clear_cache:
        data = dict(cleared=vectors.clear(cache_file(note).with_name("vectors.db")))
    else:
        if note.suffix.lower() != ".md" or not note.is_file():
            cli.error("请选择单篇 Markdown 笔记")
        data = run(note, args.query, args.draft, args.synonym, args.mode, args.port, args.cache, args.limit, args.image_hashes, args.model)
    if args.compact and not args.clear_cache:
        data = compact(data)
    print(json.dumps(data, ensure_ascii=False, separators=(",",":") if args.compact else None))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        raise SystemExit(2)
