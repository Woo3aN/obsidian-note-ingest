"""Optional local Ollama client and content-addressed vector cache."""
from contextlib import closing
import hashlib
import http.client
import json
import math
import os
import re
import sqlite3
import struct

APP = 0x56454331
MODEL = "qwen3-embedding:0.6b"
PROMPT = "Instruct: Given a query, retrieve relevant passages from Chinese course notes.\nQuery: "


class Unavailable(ValueError):
    pass


def request(port, path, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120 if payload else 5)
    try:
        conn.request("POST" if payload else "GET", path, json.dumps(payload) if payload else None,
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise Unavailable(f"Ollama HTTP {response.status}")
        data = json.loads(response.read())
        if not isinstance(data, dict):
            raise Unavailable("Ollama 返回格式异常")
        return data
    except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError) as exc:
        raise Unavailable("本机 Ollama 未就绪或响应异常") from exc
    finally:
        conn.close()


def identify(port):
    models = request(port, "/api/tags").get("models")
    if isinstance(models, list):
        for item in models:
            if isinstance(item, dict) and item.get("name") == MODEL:
                digest = item.get("digest")
                if isinstance(digest, str) and re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", digest):
                    return MODEL + ":" + digest
    raise Unavailable("本机没有可验证的 " + MODEL)


def normalize(vec):
    if not isinstance(vec, (list, tuple)) or len(vec) != 1024:
        raise Unavailable("向量维度错误")
    try:
        length = math.sqrt(sum(x*x for x in vec))
    except (TypeError, OverflowError) as exc:
        raise Unavailable("向量不是有效数字") from exc
    if not length or not math.isfinite(length):
        raise Unavailable("无效向量")
    return tuple(x/length for x in vec)


def embed(port, texts):
    result = []
    for i in range(0, len(texts), 12):
        batch = texts[i:i+12]
        rows = request(port, "/api/embed", dict(model=MODEL, input=batch, truncate=False)).get("embeddings")
        if not isinstance(rows, list) or len(rows) != len(batch):
            raise Unavailable("向量数量不匹配")
        result.extend(normalize(row) for row in rows)
    return result


def check_path(path):
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink > 1)):
        raise ValueError("向量缓存路径不安全")
    if path.exists():
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != APP:
                raise ValueError("未知缓存文件，已停止")


def clear(path):
    check_path(path)
    if path.exists():
        path.unlink()
        return True
    return False


def vectors(port, docs, queries, path=None):
    model = identify(port)
    keys = [hashlib.sha256(x.encode()).hexdigest() for x in docs]
    unique = dict(zip(keys, docs))
    known = {}
    if path:
        check_path(path)
        if path.exists():
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
                for key, blob, checksum in db.execute("SELECT key,vec,checksum FROM vectors WHERE model=?", (model,)):
                    if key in unique and isinstance(blob, bytes) and hashlib.sha256(blob).hexdigest() == checksum:
                        try:
                            known[key] = normalize(struct.unpack("<1024f", blob))
                        except (Unavailable, struct.error, TypeError):
                            pass
    missing = [k for k in unique if k not in known]
    known.update(zip(missing, embed(port, [unique[k] for k in missing])))
    questions = embed(port, [PROMPT+q for q in queries])
    if identify(port) != model:
        raise Unavailable("模型已切换，请重新检索")
    if path:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        check_path(path)
        with closing(sqlite3.connect(path)) as db, db:
            if os.name != "nt":
                path.chmod(0o600)
            db.execute(f"PRAGMA application_id={APP}")
            db.execute("CREATE TABLE IF NOT EXISTS vectors(model TEXT,key TEXT PRIMARY KEY,vec BLOB,checksum TEXT)")
            db.execute("DELETE FROM vectors WHERE model<>?", (model,))
            for key, in db.execute("SELECT key FROM vectors").fetchall():
                if key not in unique:
                    db.execute("DELETE FROM vectors WHERE key=?", (key,))
            for key in missing:
                blob = struct.pack("<1024f", *known[key])
                db.execute("INSERT OR REPLACE INTO vectors VALUES(?,?,?,?)",
                           (model, key, blob, hashlib.sha256(blob).hexdigest()))
    return [known[k] for k in keys], questions, dict(model=model, encoded=len(missing),
                                                    reused=len(unique)-len(missing))
