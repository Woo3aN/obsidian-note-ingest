"""只读检查安装元数据与各功能依赖，不枚举用户笔记库。"""
import argparse
import importlib
import importlib.metadata
import json
import platform
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = {"python-pptx": "pptx", "python-docx": "docx", "Pillow": "PIL",
           "PyYAML": "yaml", "markdown-it-py": "markdown_it"}
FEATURES = {
    "查重": ["jieba"], "强调检查": ["markdown-it-py"], "新建与属性": ["PyYAML"], "收录清单": ["PyYAML"],
    "PDF 文本": ["pypdf"], "PDF 图像": ["pymupdf", "Pillow", "numpy"],
    "课件": ["python-pptx"], "Word": ["python-docx"],
}


def inspect_install():
    meta = (ROOT / "SKILL.md").read_text(encoding="utf-8-sig").split("---", 2)[1]
    version = re.search(r"^version:\s*(\S+)", meta, re.M)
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
    return dict(version=version[1] if version else None, version_source="SKILL.md",
                python=platform.python_version(), interpreter=Path(sys.executable).name,
                dependencies=deps, features=features)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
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
