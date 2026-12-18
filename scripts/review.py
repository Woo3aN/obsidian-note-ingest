"""Read-only Obsidian review CLI."""
import argparse
import json
from pathlib import Path

from core.review import audit, links, structure
from knowledge import scan, sections, changed_facts
from core.concepts import conflicts


def main():
    parser = argparse.ArgumentParser(description="只读审查和跨笔记链接建议")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("audit", "structure", "links", "conflicts"):
        command = commands.add_parser(name)
        command.add_argument("note", type=Path)
        if name == "links":
            command.add_argument("--vault", type=Path, required=True)
        if name in ("links", "conflicts"):
            command.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    try:
        note = args.note.resolve(strict=True)
        if note.suffix.lower() != ".md" or not note.is_file():
            parser.error("需要 Markdown 文件")
        if args.command in ("links", "conflicts") and not 1 <= args.limit <= 100:
            parser.error("limit 范围为 1–100")
        if args.command == "conflicts":
            items = conflicts(note.read_text(encoding="utf-8-sig"), sections, changed_facts, args.limit)
        elif args.command == "links":
            vault = args.vault.resolve(strict=True)
            if not vault.is_dir() or not note.is_relative_to(vault):
                parser.error("笔记必须位于指定库内")
            items = links(note.read_text(encoding="utf-8-sig"), scan(vault), note, args.limit)
        else:
            check = structure if args.command == "structure" else audit
            items = check(note.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(command=args.command, count=len(items), items=items), ensure_ascii=False))


if __name__ == "__main__":
    main()
