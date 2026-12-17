"""校验发布包的文件清单、公开档案、版本及解压后的运行结果。"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile

import yaml

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "obsidian-note-ingest/"
FILES = set("""SKILL.md README.md CHANGELOG.md LICENSE requirements.txt
scripts/core/retrieval.py tests/test_retrieval.py
scripts/core/media.py scripts/core/planning.py tests/test_media.py
scripts/core/course.py scripts/core/formulas.py tests/test_quality.py references/quality.md
scripts/hybrid.py scripts/core/vectors.py tests/test_hybrid.py references/hybrid.md
scripts/core/concepts.py tests/test_concepts.py
references/review.md scripts/review.py scripts/core/__init__.py scripts/core/markdown.py scripts/core/review.py tests/test_review.py
references/knowledge.md references/coverage.md references/extraction.md references/figures.md references/katex_commands.json
references/note-format.md references/pitfalls.md references/symbol_map.json
references/transcripts.md references/vault-profile.md
scripts/knowledge.py scripts/_common.py scripts/ingest.py scripts/doctor.py scripts/extract.py scripts/flatten_callouts.py scripts/gen_katex_allowlist.py
scripts/obsidian_lint.py scripts/pdf_layout.py scripts/pdf_panels.py scripts/pdfdiff.py
scripts/pptx_deep.py scripts/renderpages.py scripts/vaultio.py
tests/test_knowledge.py tests/test_ingest.py tests/smoke.py tests/test_reliability.py tests/verify_release.py""".split())


def validate(tag, archive):
    if not re.fullmatch(r"v\d+\.\d+\.\d+(?:-beta(?:\.[1-9]\d*)?|-rc\.[1-9]\d*)?", tag):
        raise ValueError("无效版本标签")
    version = tag[1:]
    if Path(archive.filename).name != f"obsidian-note-ingest-{version}.zip":
        raise ValueError("ZIP 文件名与标签不一致")
    names = [f.filename for f in archive.infolist() if not f.is_dir()]
    if sorted(names) != sorted(PREFIX + name for name in FILES):
        raise ValueError("发布清单不符，请检查新增、缺失或重复文件")
    for name in FILES:
        text = archive.read(PREFIX + name).decode("utf8").replace("\r\n", "\n")
        if text != (ROOT / name).read_text(encoding="utf8"):
            raise ValueError(f"{name} 与源码不一致")
        if re.search(r"(?i)(?:[a-z]:[\\/]+users[\\/]+|/(?:home|users)/)[\w.-]+[\\/]", text):
            raise ValueError(f"{name} 可能有私人用户路径")
        if name == "references/vault-profile.md" and not text.startswith("# vault 档案（模板）"):
            raise ValueError("仅允许发布模板档案")
        if name == "SKILL.md" and yaml.safe_load(text.split("---", 2)[1])["version"] != version:
            raise ValueError("Skill 版本不匹配")
        if name == "CHANGELOG.md":
            headings = [line for line in text.splitlines() if line.startswith("## [")]
            for line in headings:
                if not re.fullmatch(r"## \[\d+\.\d+\.\d+(?:-beta(?:\.[1-9]\d*)?|-rc\.[1-9]\d*)?\] - \d{4}-\d{2}-\d{2}", line):
                    raise ValueError(f"版本标题和日期须在同一行：{line}")
            if sum(line.startswith(f"## [{version}] - ") for line in headings) != 1:
                raise ValueError("对应版本日志缺失或重复")


def main(tag, path):
    with tempfile.TemporaryDirectory() as tmp:
        with ZipFile(path) as archive:
            validate(tag, archive)
            archive.extractall(tmp)
        env = dict(os.environ, INGEST_STRICT_TESTS="1", PYTHONUTF8="1")
        for script in ("scripts/doctor.py", "tests/smoke.py", "tests/test_reliability.py", "tests/test_ingest.py", "tests/test_knowledge.py", "tests/test_review.py", "tests/test_concepts.py", "tests/test_hybrid.py", "tests/test_quality.py", "tests/test_media.py", "tests/test_retrieval.py"):
            subprocess.run([sys.executable, script], cwd=Path(tmp) / PREFIX, env=env, check=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
