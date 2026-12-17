"""只读检查安装元数据与各功能依赖，不枚举用户笔记库。"""
import argparse
import importlib
import importlib.metadata
import json
import os
import platform
import re
import sys
from pathlib import Path

from _common import skill_version

ROOT = Path(__file__).resolve().parents[1]
MODULES = {"python-pptx": "pptx", "python-docx": "docx", "Pillow": "PIL",
           "PyYAML": "yaml", "markdown-it-py": "markdown_it"}
FEATURES = {
    "查重": ["jieba"], "强调检查": ["markdown-it-py"], "新建与属性": ["PyYAML"], "收录清单": ["PyYAML"],
    "PDF 文本": ["pypdf"], "PDF 图像": ["pymupdf", "Pillow", "numpy"],
    "课件": ["python-pptx"], "Word": ["python-docx"],
}


def inspect_install():
    deps = {}
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        match = re.match(r"([\w-]+)>=(\d+(?:\.\d+)*)", line)
        if not match:
            continue
        name, minimum = match.groups()
        try:
            module = MODULES.get(name, name)
            importlib.import_module(module)
            if name == "jieba":
                importlib.import_module("jieba.analyse")
            installed = importlib.metadata.version(name)
            parts = tuple(map(int, re.findall(r"\d+", installed)))
            required = tuple(map(int, minimum.split(".")))
            ok = parts + (0,) * len(required) >= required
            deps[name] = installed if ok else None
        except Exception:
            deps[name] = None
    features = {}
    for name, packages in FEATURES.items():
        available = all(deps.get(pkg) for pkg in packages)
        features[name] = "可用" if available else ("降级" if name in ("查重", "强调检查") else "不可用")
    return dict(version=skill_version(), version_source="SKILL.md",
                python=platform.python_version(), interpreter=Path(sys.executable).name,
                dependencies=deps, features=features)


def profile_info():
    """Return a location, never the contents. Personal rules stay outside the package."""
    env = os.getenv("OBSIDIAN_NOTE_PROFILE")
    if env:
        path = Path(env).expanduser()
        if not path.is_absolute():
            raise ValueError("OBSIDIAN_NOTE_PROFILE 需要绝对路径")
    else:
        base = os.getenv("APPDATA") if sys.platform == "win32" else os.getenv("XDG_CONFIG_HOME")
        if not base or not Path(base).is_absolute():
            base = Path.home() / ".config"
        path = Path(base) / "obsidian-note-ingest" / "vault-profile.md"
    path = path.resolve()
    if path.is_relative_to(ROOT) or path.suffix.lower() != ".md":
        raise ValueError("个人档案必须是 Skill 目录外的 Markdown 文件")
    if path.exists() and not path.is_file():
        raise ValueError("档案路径不是文件")
    return dict(path=str(path), exists=path.is_file(), source="environment" if env else "default")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--profile", action="store_true", help="仅显示本地个人档案位置，不读取内容")
    args = parser.parse_args()
    if args.profile:
        try:
            data = profile_info()
        except (OSError, ValueError, RuntimeError) as exc:
            parser.error(str(exc))
        print(json.dumps(data, ensure_ascii=False))
        return 0
    info = inspect_install()
    if args.json:
        print(json.dumps(info, ensure_ascii=False))
    else:
        print(f"Skill {info['version']} (SKILL.md) | {info['interpreter']} {info['python']}")
        for name, status in info["features"].items():
            print(f"[{status}] {name}")
        for name, ver in info["dependencies"].items():
            if not ver:
                print(f"[检查] {name} 缺失、版本过低或无法载入")
    if not info["version"] or "不可用" in info["features"].values():
        return 2
    return int("降级" in info["features"].values())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
