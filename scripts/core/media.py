"""Image references in Markdown. Never fetch URLs or scan a vault for attachments."""
import hashlib
from pathlib import Path, PureWindowsPath
import re
from urllib.parse import unquote

from _common import Fence

TOKEN = re.compile(
    r"(`+)[^\n]*?\1"
    r"|!\[([^\]\n]*)\]\(\s*(<[^>\n]+>|(?:[^\s()\n]|\([^()\n]*\))+)(?:\s+['\"][^'\"]*['\"])?\s*\)"
    r"|!\[\[([^\]\n|]+)(?:\|([^\]\n]*))?\]\]"
)
EXTENSIONS = {".jpg",".jpeg",".png",".webp",".gif",".svg",".bmp",".avif"}
MAX_BYTES = 32 * 1024 * 1024


def split_images(text):
    if "![" not in text:
        return text, []
    refs = []
    fence = Fence()
    lines = []

    def replace(match):
        if match[1]:
            return match[0]
        path = (match[3] or match[4]).strip("<> ")
        if match[4] and Path(path).suffix.lower() not in EXTENSIONS:
            return match[0]
        alt = (match[2] or match[5] or "").strip()
        if match[4] and re.fullmatch(r"\d+(?:x\d+)?",alt):
            alt = ""
        refs.append((path,alt))
        return " "

    for i,line in enumerate(text.split("\n")):
        if fence.skip(re.sub(r"^\s*(?:>\s*)+", "", line), i):
            lines.append(line)
        else:
            lines.append(TOKEN.sub(replace,line))
    return "\n".join(lines),refs


def searchable(text):
    body, refs = split_images(text)
    return body if not refs else body+" "+" ".join(alt for _,alt in refs)


def fingerprint(root, ref, cache):
    """Hash only ordinary, bounded files under the individual note directory."""
    name = unquote(ref).replace("\\","/")
    if (not name or any(c in name for c in ":\0?#") or name.startswith("/")
            or PureWindowsPath(name).drive or any(x.startswith(".") for x in name.split("/"))):
        return None
    path = root / name
    if path.suffix.lower() not in EXTENSIONS:
        return None
    if path in cache:
        return cache[path]
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            return None
        stat = path.stat()
        if stat.st_nlink != 1 or not 0 < stat.st_size <= MAX_BYTES:
            return None
        digest = hashlib.sha256()
        remaining = stat.st_size
        with path.open("rb") as stream:
            while remaining:
                chunk = stream.read(min(remaining,65536))
                if not chunk:
                    return None
                digest.update(chunk)
                remaining -= len(chunk)
        now = path.stat()
        if (stat.st_size,stat.st_mtime_ns,stat.st_ino) != (now.st_size,now.st_mtime_ns,now.st_ino):
            return None
        cache[path] = digest.hexdigest()
        return cache[path]
    except (OSError, ValueError, RuntimeError):
        return None


def describe(part, root, cache):
    body, refs = split_images(part["text"])
    if refs:
        plain = re.sub(r"(?m)^\s*(?:>\s*)*(?:[-+*]\s+)?", "", body).strip()
        hashes = tuple(fingerprint(root,ref,cache) if cache is not None else None for ref,_ in refs)
        part.update(media=hashes, standalone=not plain, prose=plain, alt=[a for _,a in refs])
    else:
        part.update(media=(), standalone=False, prose=body, alt=[])
    return part
