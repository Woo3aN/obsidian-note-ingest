"""Query-only lexical evidence, hybrid reranking and optional compact JSON."""
import math
import re
from collections import Counter


def fragments(query):
    query = query[:160].casefold()
    terms = re.findall(r"(?=([\u3400-\u9fff]{2}))", query)
    terms += re.findall(r"[a-z][a-z0-9_+#-]+", query)
    return sorted(set(terms))


def rerank(rows, query, primary, limit, trails):
    """Keep the existing vector/literal score, then add normalized local evidence."""
    terms = fragments(query)
    title_weight = 1.7 if any(h["cosine"] is not None for h in primary) else 2
    counts = Counter()
    found = []
    for line,title,body in rows:
        head, content = title.casefold(), body.casefold()
        overlap = [t for t in terms if t in head or t in content]
        if not overlap:
            continue
        counts.update(overlap)
        found.append((line,title,body,overlap))
    weights = {t: math.log1p(len(rows)/n) for t,n in counts.items()}
    total = sum(weights.values()) or 1
    evidence = {}
    for line,title,body,overlap in found:
        head = title.casefold()
        strong = any(t.isascii() and t in head for t in overlap)
        if len(overlap)<2 and not strong:
            continue
        boost = sum(weights[t]*(title_weight if t in head else 1) for t in overlap)/total
        if line not in evidence or boost > evidence[line][0]:
            evidence[line] = (boost, title, body, overlap)
    hits = {h["line"]:dict(h) for h in primary}
    for line,(boost,title,body,overlap) in evidence.items():
        if line not in hits:
            hits[line] = dict(line=line,title=title,matched=[],cosine=None,score=0)
        item = hits[line]
        if not item["matched"] and item["cosine"] is None:
            pos = max(0,min((body.casefold().find(t) for t in overlap if t in body.casefold()),default=0)-40)
            item["excerpt"] = body[pos:pos+160]
            item["fragments"] = overlap
        item["score"] = round(item["score"] + .105*boost,6)
    for line,h in hits.items():
        h["trail"] = trails.get(line,[])
        if re.search(r"小结|本章要点|相关链接|章 要点",h["title"]) and not h["matched"]:
            h["score"] = round(h["score"]-.065,6)
    return sorted(hits.values(),key=lambda h:(-h["score"],h["line"]))[:limit]


def compact(result):
    """Drop excerpts and repeated metadata, keeping hashes, evidence lines and flags."""
    def brief(hit):
        return {k:hit[k] for k in ("line","end","heading","title","score","flags","similarity","comparable")
                if k in hit}
    items = []
    for item in result["items"]:
        row = {k:v for k,v in item.items() if k not in ("excerpt","related","candidates","hits")}
        for key in ("hits","candidates","related"):
            if key in item:
                row[key] = [brief(h) for h in item[key]]
        items.append(row)
    return dict(result,items=items,compact=True)
