#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把指定的 Obsidian 提示块转为正文。先 --list 选行，再 --dry-run 核对。

默认保留标题。--plain 删除首行标题及其文字，只保留块内正文。
详细用法见 SKILL.md §3.6。
"""
from __future__ import annotations

from _common import Fence
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vaultio import _apply_change, decoded, snapshot

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

CO_RE = re.compile(r"^> \[!([A-Za-z-]+)\]([+-]?)\s*(.*)$")
HEAD_RE = re.compile(r"^(#{2,4})\s+(.*?)\s*$")


def looks_like_title(s: str) -> bool:
    """callout 首行后面那段文字，是标题还是正文？"""
    return bool(s) and len(s) <= 30 and "。" not in s


def flatten_block(lines: list[str], i: int, plain: bool) -> tuple[list[str], int]:
    """把 lines[i] 起的 callout 块转成正文行，返回 (新行, 块结束行号)。"""
    m = CO_RE.match(lines[i])
    title = m.group(3).strip()
    j, body = i + 1, []
    while j < len(lines) and lines[j].startswith(">") and not CO_RE.match(lines[j]):
        body.append(re.sub(r"^>\s?", "", lines[j]))
        j += 1
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    out: list[str] = []
    if title and not plain:
        out.append(f"**{title}**" if looks_like_title(title) else title)
    out.extend(body)
    return out, j


def cmd_list(lines: list[str]) -> int:
    cur2 = cur3 = ""
    n = 0
    for i, l in enumerate(lines, 1):
        h = HEAD_RE.match(l)
        if h:
            lv, t = len(h.group(1)), h.group(2)
            if lv == 2:
                cur2, cur3 = t, ""
            else:
                cur3 = t
            continue
        m = CO_RE.match(l)
        if m:
            n += 1
            print(f"{i:>5}  [{m.group(1):<10}] {m.group(3).strip()[:46]:<48} ← {cur2[:16]}"
                  f"{' › ' + cur3[:22] if cur3 else ''}")
    print(f"\n共 {n} 个色块。用 --kinds 整类降级，或 --lines 挑行号精确降级。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="把过量的 callout 降级为正文")
    ap.add_argument("note")
    ap.add_argument("--kinds", help="整类降级的类型，逗号分隔，如 example,note")
    ap.add_argument("--lines", help="按行号降级，逗号分隔（原始文件行号，取自 --list）")
    ap.add_argument("--list", action="store_true", help="列出所有色块后退出")
    ap.add_argument("--plain", action="store_true", help="连标题一起去掉")
    ap.add_argument("--dry-run", action="store_true", help="只预览，不落盘")
    ap.add_argument("--expect-sha256")
    args = ap.parse_args()

    p = Path(args.note).expanduser().resolve()
    if not p.exists():
        print(f"[错误] 笔记不存在: {p}", file=sys.stderr)
        return 1
    before = snapshot(p, args)
    if before is None:
        raise ValueError("找不到笔记")
    text = decoded(before)
    lines = text.split("\n")

    fence = Fence()
    visible = ["" if fence.skip(line, i) else line for i, line in enumerate(lines)]
    if args.list:
        return cmd_list(visible)

    targets: set[int] = set()
    if args.kinds:
        kinds = {k.strip().lower() for k in args.kinds.split(",") if k.strip()}
        for i, l in enumerate(visible):
            m = CO_RE.match(l)
            if m and m.group(1).lower() in kinds:
                targets.add(i)
    if args.lines:
        for s in args.lines.split(","):
            s = s.strip()
            if not s:
                continue
            i = int(s) - 1
            ok = 0 <= i < len(lines) and CO_RE.match(visible[i])
            if not ok:
                print(f"[错误] 第 {s} 行不是 callout 起始行："
                      f"{(lines[i] if 0 <= i < len(lines) else '(越界)')!r}", file=sys.stderr)
                return 1
            targets.add(i)

    if not targets:
        print("[错误] 没指定目标：用 --kinds 或 --lines（先用 --list 看看有哪些）", file=sys.stderr)
        return 1

    new = list(lines)
    preview: list[tuple[int, str]] = []
    for i in sorted(targets, reverse=True):   # 从后往前改，避免行号漂移
        first = lines[i].strip()
        out, j = flatten_block(new, i, args.plain)
        preview.append((i + 1, first + "   →   " + (out[0] if out else "(整块去掉)")))
        new[i:j] = out
    preview.sort()          # 打印时按行号正序，读起来顺

    result = "\n".join(new)
    print(f"将降级 {len(targets)} 个色块 | {len(text)} -> {len(result)} 字符")
    if args.dry_run:
        for ln, msg in preview:
            print(f"  第 {ln} 行: {msg}")
    return _apply_change(p, before, result, "色块降级", False, args.dry_run)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as e:
        print(f"[错误] {e}", file=sys.stderr)
        raise SystemExit(2)
