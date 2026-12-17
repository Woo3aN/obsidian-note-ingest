# obsidian-note-ingest

把课件、讲义、课堂转写和字幕整理成 Obsidian 课程笔记。Agent 负责阅读材料、组织知识点和判断增量，Python 脚本负责提取、查重、写入和校验。也可以单独使用命令行工具。

[下载最新稳定版](https://github.com/Woo3aN/obsidian-note-ingest/releases/latest) · [更新记录](CHANGELOG.md) · [Agent 工作流](SKILL.md) · [故障排查](references/pitfalls.md)

> **第一次使用**建议先在测试库中试写。原始材料只读。修改已有笔记前先预览，脚本会在实际改写前备份。新建笔记没有旧版本可恢复。

| 想做什么 | 从哪里开始 |
|---|---|
| 第一次使用 | 按下方三步完成安装、自检和试写 |
| 已有笔记需要更新 | [查重与安全写入](#手动操作示例) |
| 整理整讲、课件与录音 | [按来源建立知识点清单](references/coverage.md) |
| 核对某个知识点或恢复旧笔记 | [查询来源](references/coverage.md) · [恢复备份](references/pitfalls.md) |

## 2.0.0-rc.1 试用

独立图片不再按附件路径比对正文。`knowledge.py plan` 和 `hybrid.py --draft` 可加 `--image-hashes` 验证本地图片内容。基础检索在整句未命中时可返回中文片段候选。见[使用说明和升级方法](references/hybrid.md)。

`obsidian_lint.py --math-report` 增加损坏转义、花括号、环境和表格公式检查，可选本机 KaTeX。`ingest.py progress` 按已核对的材料清单报告课程进度、超出范围的主题和来源差异。见[命令示例与适用范围](references/quality.md)。

单篇笔记可直接运行 `python scripts/hybrid.py 笔记.md --query "二分查找" --synonym "折半查找"`。默认离线匹配关键词和别名。选择 `--mode hybrid` 后增加本机 Ollama 的 Qwen3 向量检索，`--draft 整理稿.md` 可生成分段查重建议。详见[混合检索与缓存](references/hybrid.md)。

请独立解压，保留 1.5.0 环境。`python scripts/review.py conflicts 笔记.md` 可只读核对跨章节差异。已启用库外索引时可使用 `python scripts/knowledge.py related 笔记.md 散列表 --synonym 哈希表`。更新仅重建变化的章节，详见[使用范围和限制](references/knowledge.md)。

## 只读审查

解压到独立目录，沿用 1.4 的依赖，在解压后的 Skill 目录执行。保留稳定版和个人库档案。

```bash
python scripts/review.py audit "课程/主笔记.md"
python scripts/review.py links "课程/主笔记.md" --vault "课程" --limit 5
```

第一条只检查指定笔记。第二条递归读取指定库的 Markdown，按文件名、别名和标题推荐链接。两者均输出 JSON，不写入笔记或索引。[规则、限制和迁移说明](references/review.md)

## 快速开始


### 1. 安装 Skill

任选一种方式。需要直接使用命令行工具时，解压发布包即可。

| 方式 | 操作 |
|---|---|
| [GitHub Release](https://github.com/Woo3aN/obsidian-note-ingest/releases/latest) | 下载附件 `obsidian-note-ingest-<版本>.zip`，将解压出的完整目录放到 Agent 的技能目录 |
| Skills CLI | `npx skills add Woo3aN/obsidian-note-ingest`，用户级安装加 `-g` |
| Git | 在目标父目录运行 `git clone https://github.com/Woo3aN/obsidian-note-ingest.git`，默认获取主分支 |

例如，WorkBuddy 用户可以将目录放在 `~/.workbuddy/skills/obsidian-note-ingest/`，Claude Code 用户可以放在 `~/.claude/skills/obsidian-note-ingest/`。其他环境按各自的技能目录约定安装。确保目录内能直接看到 `SKILL.md` 和 `scripts/`。

### 2. 安装依赖并检查环境

进入包含 `requirements.txt` 的目录，使用 **Python 3.10 或更高版本**。以下命令可在 PowerShell 或 Bash 运行。若 Agent 使用托管环境，请使用同一解释器替换 `python`。

```sh
python -m pip install -r requirements.txt
python scripts/doctor.py
python scripts/vaultio.py vaults
```

`doctor.py` 显示安装版本和各项功能状态。退出码 0 表示全部可用，1 表示部分功能降级，2 表示存在不可用功能。通过 `--json` 获取机器可读结果。

`vaults` 从 Obsidian 配置中寻找笔记库。若使用便携版，可将 `OBSIDIAN_CONFIG_DIR` 设为包含 `obsidian.json` 的目录。

| 环境 | 设置示例 |
|---|---|
| Windows PowerShell | `$env:OBSIDIAN_CONFIG_DIR = "D:\ObsidianConfig"` |
| macOS / Linux | `export OBSIDIAN_CONFIG_DIR="$HOME/obsidian-config"` |

### 3. 让 Agent 整理第一份材料

附上材料，指出目标笔记和允许的改动范围。例如：

> 把这份课件和课堂转写整理进「离散数学」笔记。保留证明和易错点，先检查已有内容。需要修改原文时，先给我看差异。

库名、课程和写作偏好可以记录在本地的 [库档案](references/vault-profile.md) 中。仓库只提供模板。**升级前备份个人档案和自定义规则，升级后按需合并**，请勿把个人配置提交到公开仓库。

## 选择提取工具

| 材料 | 做法 |
|---|---|
| PPTX 课件 | 用 `extract.py` 提取正文，再用 `pptx_deep.py` 核对表格、图片和 OMML 公式 |
| 旧版 PPT 或 OLE 公式 | 先转换为 PPTX 或 PDF，按[提取指南](references/extraction.md)核对原页 |
| 公式密集的 PDF | 用 `pdf_layout.py` 重建版面，文本层异常时用 `renderpages.py` 渲染对照 |
| 课件插图或截图 | 用 `pdf_panels.py` 定位 PDF 面板，独立截图交给具备视觉能力的模型阅读，详见[配图指南](references/figures.md) |
| DOCX、TXT、SRT、VTT | 用 `extract.py` 提取，按[转写整理规则](references/transcripts.md)归并到知识点。音频需先转写 |
| 同一 PDF 的两个版本 | 用 `pdfdiff.py` 定位改动页，再核对答案和公式 |

## 长笔记按章节读取

已知标题时直接阅读，无需创建缓存。需要频繁检索时，明确选择单篇笔记或目录，按需构建本机索引。

```sh
python scripts/knowledge.py read "课程.md" --title "补码" --children
python scripts/knowledge.py build "课程.md"
python scripts/knowledge.py search "课程.md" "补码"
```

后两条命令可选。索引保存可读正文，默认放在系统本地缓存目录，不向 Markdown 添加字段。仅阅读时只用第一条。详见[分页、增量更新和缓存清理](references/knowledge.md)。

## 增量核对与公式检查

```sh
python scripts/knowledge.py plan "课程.md" --draft "整理稿.md"
python scripts/obsidian_lint.py "课程.md" --math-report
```

两条命令均只读。前者列出相似段落、位置和需核对的变化，供 Agent 判断哪些内容值得合并。后者定位被行内代码包裹的公式和多余的定界空格。审阅示例代码后再决定是否改写。详见[增量核对规则](references/knowledge.md)和[笔记格式](references/note-format.md)。

## 追踪来源和检查遗漏

整讲课件或录音与课件合并时，可以用 [知识点清单](references/coverage.md) 逐页核对定义、条件和例题。转写提取时加 `--keep-ts`。例如查询已有记录，再用一份课件及对应提取稿建立临时清单。

```sh
python scripts/ingest.py history "课程.md" --source "课件.pdf"
python scripts/ingest.py init --source "课件.pdf" "课件提取.md" --out review.yaml
```

阅读材料并补齐 `points`，在预览和正式写入时加 `--manifest review.yaml`。未处理的位置、缺失的正文证据和未说明取舍的冲突会阻止写入。成功后可用 `history "课程.md" --topic "幂集"` 查看来源及证据行是否变化。

临时清单含本机路径。持久索引位于笔记旁的 `.note-ingest/`，含文件名、主题、章节及摘要。共享库请先确认同步范围。不带清单的原命令不会创建索引。

## 手动操作示例

以下命令假设当前目录是 Skill 根目录。请将材料和笔记路径替换为实际路径。保留原文件，将中间稿放在独立工作目录。

### 提取和查重

```sh
python scripts/extract.py "第3章.pptx" --stats --out "提取稿.md"
python scripts/pptx_deep.py "第3章.pptx" "课件详情"
python scripts/vaultio.py outline "课程/离散数学.md"
```

阅读提取稿和课件详情，按[笔记规范](references/note-format.md)整理成 `整理稿.md`，再进行检查。新增章节也需要查重。

```sh
python scripts/obsidian_lint.py "整理稿.md"
python scripts/vaultio.py check "课程/离散数学.md" --content-file "整理稿.md" --json
```

先看 **`requires_review`**。为真时，先核对原文，尤其是纯公式、缺少关键词或分词降级的情况。`raw_coverage` 包含仅在标题、预告等位置出现的弱命中，`coverage` 只统计正文。以下退出码表示查重结果。

| 退出码 | 判断 | 建议操作 |
|---|---|---|
| 0 | 目标不存在或正文覆盖率低于 50% | 检查目标、重复标题和复核标志 |
| 11 | 正文覆盖率达到 50% 且低于 80% | 逐段核对，只补增量 |
| 10 | 正文覆盖率达到 80%，近重复率低于 60% | 核对新条件、解法和口述补充 |
| 13 | 正文覆盖率达到 80%，近重复率达到 60% | 可能是重复提交或修订版，先比对差异，无变化就跳过 |

### 预览、写入和恢复

下面的 `insert` 在已有小节末尾新增内容。请使用笔记中唯一的标题作为锚点。替换整节用 `replace`，多处修改用 `patch`，详见 [SKILL.md](SKILL.md)。

```sh
python scripts/vaultio.py insert "课程/离散数学.md" --anchor "## 集合" --content-file "整理稿.md" --dry-run
```

确认差异后，将下方占位符替换为预览返回的摘要。若笔记在预览后发生变化，重新阅读并预览。

```sh
python scripts/vaultio.py insert "课程/离散数学.md" --anchor "## 集合" --content-file "整理稿.md" --expect-sha256 "<预览摘要>"
python scripts/obsidian_lint.py "课程/离散数学.md"
```

要回滚时，先列出备份并预览指定版本。确认后将最后一条命令的 `--dry-run` 换成 `--expect-sha256 "<恢复预览摘要>"`，保留原时间戳。

```sh
python scripts/vaultio.py backups "课程/离散数学.md"
python scripts/vaultio.py restore "课程/离散数学.md" --stamp "<备份时间戳>" --dry-run
```

锚点优先匹配完整标题，也可用唯一标题片段。修改代码块本身时用带上下文的 `patch`。脚本会在写入前复核原始字节。外部编辑器和同步服务不会遵守脚本锁，请尽量避免同时修改同一篇笔记。

## 目录结构

以下为源码仓库中的主要文件。Release 附件省略 Git 配置和工作流。

```text
obsidian-note-ingest/
├── SKILL.md               ★ 主干：硬规则 + 环境 + 七步工作流 + 任务导航
├── README.md              本文件：安装 / 换机 / 命令行用法
├── CHANGELOG.md           变更记录
├── requirements.txt       依赖清单
├── LICENSE                MIT
├── .gitattributes         强制 LF
├── .gitignore
├── references/            细节文档，按需阅读
│   ├── review.md          只读审查和链接建议
│   ├── quality.md         课堂边界与公式检查
│   ├── hybrid.md          可选本机模型和分段复核
│   ├── knowledge.md       章节检索、读取和库外缓存
│   ├── coverage.md        来源、冲突和覆盖检查
│   ├── extraction.md      提取：两条路线（文本提取 / 从 PDF 重建）
│   ├── figures.md         配图：截取还是重画
│   ├── transcripts.md     录音稿 / 字幕稿
│   ├── pitfalls.md        故障排查（写入的坑 / 绕路方案 / 行尾 / 围栏 / 多章）
│   ├── note-format.md     笔记格式规范（frontmatter / 标题层级 / callout 上限 / 收尾三件套）
│   ├── vault-profile.md   库档案模板（首次使用请先生成你自己的）
│   ├── katex_commands.json KaTeX 支持的宏 / 环境白名单（lint 查公式用）
│   └── symbol_map.json    Adobe Symbol 字体私有区码位表（公式重建用）
├── scripts/               独立命令行工具（核心能力都在这，可不依赖 Agent 直接跑）
│   ├── _common.py         文件保护、页码和代码围栏处理
│   ├── core/              章节解析与审查规则
│   ├── review.py          审查和链接建议
│   ├── hybrid.py          单篇混合检索与查重建议
│   ├── knowledge.py       局部读取、索引和检索
│   ├── ingest.py          生成清单、审查正文和追溯材料
│   ├── doctor.py          依赖诊断和安装版本检查
│   ├── vaultio.py         ★ 核心：库发现 / 定位 / 查重 / 插入替换 / 备份回滚
│   ├── extract.py         材料统一提取（pptx / docx / pdf / srt / vtt / txt → Markdown）
│   ├── pptx_deep.py       PPTX 深层提取：表格 + OMML 公式 + 形状 + 按页编号图片
│   ├── renderpages.py     PDF 整页渲染成 PNG（看图核对用）
│   ├── pdfdiff.py         两份同源 PDF 逐页比，指出改了哪几页
│   ├── pdf_layout.py      版面几何重建公式 + 定位插图区域
│   ├── pdf_panels.py      按纯色面板裁课件插图
│   ├── obsidian_lint.py   笔记体检（死链 / 围栏 / 色块密度 / 表格列数 / 锚点 / LaTeX 宏）
│   ├── flatten_callouts.py 色块降级收口
│   └── gen_katex_allowlist.py 重新生成 katex_commands.json（KaTeX 升级后跑，需 Node）
└── tests/
    ├── test_media.py      图片比对和中文查询测试
    ├── test_quality.py    课堂边界、公式和差异测试
    ├── test_hybrid.py     检索、缓存和降级测试
    ├── test_review.py       兼容性和只读审查测试
    ├── test_knowledge.py  章节检索和缓存测试
    ├── test_ingest.py     来源与知识点覆盖回归测试
    ├── smoke.py           冒烟测试
    ├── test_reliability.py 查重、并发写入、回滚等回归测试
    └── verify_release.py  校验发布包并在解压目录运行测试
```

## 开发与验证

```sh
python tests/smoke.py
python tests/test_reliability.py
python tests/test_ingest.py
python tests/test_knowledge.py
python tests/test_review.py
python tests/test_concepts.py
python tests/test_hybrid.py
python tests/test_quality.py
python tests/test_media.py
```

测试使用临时目录。CI 在 Linux 和 Windows 上运行。发布流程会检查标签、版本元数据、更新日志和 ZIP 文件清单，再解压运行测试。

## 常见问题

- **Agent 报未知字段**。查看报错中指明的字段，在本地副本中按该环境要求调整 `SKILL.md` 的元数据，保留名称和描述。
- **旧版 PPT 无法提取**。安装 LibreOffice 后用 `soffice --headless --convert-to pptx --outdir "输出目录" "材料.ppt"` 转换。Windows 也可使用 PowerPoint，详见[提取指南](references/extraction.md)。
- **重画的图显示方框**。选用已安装的中文字体，如 Microsoft YaHei、PingFang SC 或 Noto Sans CJK SC，并检查渲染结果。
- **需要更新 Git 安装**。先备份本地改动，再在工作区干净时运行 `git pull --ff-only`，重新检查依赖和个人档案。

## 贡献与许可

欢迎通过 [Issues](https://github.com/Woo3aN/obsidian-note-ingest/issues) 或 Pull Request 提交问题和改进。复现材料请使用脱敏示例。

[MIT License](LICENSE) © Woo3aN
