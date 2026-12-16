"""各命令共享的输入检查、页码解析和 Markdown 围栏状态。"""
from pathlib import Path
import re
import sys


def protect_inputs(output, *inputs):
    """禁止把输出写回原件，包含符号链接和硬链接。"""
    if output:
        dest = Path(output).expanduser()
        for src in inputs:
            original = Path(src).expanduser()
            if dest.resolve() == original.resolve() or (
                dest.exists() and original.exists() and dest.samefile(original)
            ):
                raise SystemExit("[错误] 输出与原材料指向同一文件，请另选输出路径")


def parse_pages(spec: str, total: int) -> list[int]:
    """支持 2,4-6 和 [2, 4]，按首次出现顺序去重，先裁到有效范围再展开。"""
    pages = {}
    for item in spec.strip().strip("[](){}").split(","):
        item = item.strip()
        if not item:
            continue
        match = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", item)
        if not match:
            raise SystemExit(f"[错误] 页码 {item!r} 无效，请用 1,3-5 或 [1, 3]")
        lo, hi = sorted((int(match[1]), int(match[2] or match[1])))
        if lo < 1 or hi > total:
            print(f"[警告] {item} 超出 1–{total} 的部分已忽略", file=sys.stderr)
        pages.update(dict.fromkeys(range(max(1, lo), min(total, hi) + 1)))
    if not pages:
        raise SystemExit("[错误] 没有合法页码")
    return list(pages)


_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


class Fence:
    """逐行消费，区分不同围栏的类型与长度。编号使用调用方的行号。"""
    def __init__(self):
        self.marker = ""
        self.start = None

    def boundary(self, line, number):
        m = _FENCE.match(line)
        if not m:
            return False
        if not self.marker:
            self.marker, self.start = m[1], number
        elif m[1].startswith(self.marker) and not m[2].strip():
            self.marker, self.start = "", None
        else:
            return False
        return True

    def skip(self, line, number):
        return self.boundary(line, number) or bool(self.marker)

def skill_version():
    """读取安装包元数据，避免生成记录时另存一份版本常量。"""
    path = Path(__file__).resolve().parents[1] / "SKILL.md"
    if not path.is_file():
        return None
    parts = path.read_text(encoding="utf-8-sig").split("---", 2)
    if len(parts) != 3:
        return None
    match = re.search(r"^version:\s*(\S+)", parts[1], re.M)
    return match[1] if match else None
