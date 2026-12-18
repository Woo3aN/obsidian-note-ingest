---
name: obsidian-note-ingest
display_name: Obsidian 笔记收录
display_name_en: Obsidian Note Ingest
description: 将课件、讲义、转写稿、字幕、截图或 Clippings 素材整理为 Obsidian 笔记。适用于记笔记、归档学习材料、更新课程主笔记、核对修订版、查重、追溯来源、审查笔记和推荐跨笔记链接。
description_zh: 把课件、PDF、录音稿、字幕等学习材料整理成 Obsidian 笔记，查重后追加进课程主笔记。
description_en: 'Turn lecture slides (PPT/PPTX), PDFs, Word/DOCX, transcripts, subtitles, or screenshots into Obsidian-formatted notes: extract, dedupe, and append into a course note or create a new one. Use when the user says "take notes", "organize this into notes", "write into Obsidian", "archive this", or sends courseware, handouts, transcripts, subtitles, or lecture screenshots to be organized.'
category: writing
version: 2.1.0-beta.1
author: Woo3aN
agent_created: true
---

# Obsidian 笔记收录

把学习材料整理成便于复习、能核对出处的笔记。脚本处理格式、比对和文件读写，Agent 阅读原件、判断知识点并解释取舍。

| 当前任务 | 入口 |
|---|---|
| 初次安装、换电脑、找不到库 | [README](README.md) 和 §2 |
| 整理材料或修订现有笔记 | 按 §3.1–3.7 执行 |
| 只检查旧笔记 | 运行 §3.6 的只读检查，列出位置、依据和建议。没有原件时不推断遗漏 |
| 追溯来源、合并多份材料、核对遗漏 | [清单与来源](references/coverage.md) |
| 处理转写、插图或异常 | §4 和 §5 |

## 1. 操作边界

- **原材料只读**，包括 Clippings。提取稿、清单和图片使用独立工作目录，输出不能指向原件。
- **先确认目标。** 目标不明确时列出候选。没有对应笔记且用户未指定新建时，先确认名称和位置。
- **区分追加与改写。** 仅追加且不动原文时可直接执行。修改、删除、重排、替换占位块或恢复旧版时，先预览，一次列明范围和变化，确认后执行。用户只要求审阅时不写入。
- **按任务使用个人信息。** 仅加载当前库和课程的偏好。共享文件不得包含私人路径、原始清单或真实笔记样本。

## 2. 环境

从 Skill 根目录运行示例。`python` 指任务所用的 Python 3.10+ 解释器。WorkBuddy 优先使用托管环境，Windows 通常位于 `%USERPROFILE%\.workbuddy\binaries\python\envs\default\Scripts\python.exe`，其他平台通常位于 `~/.workbuddy/binaries/python/envs/default/bin/python`。参考文档中的 `$PY` 和 `$S` 分别指解释器和脚本目录。

```sh
python scripts/doctor.py --json
python scripts/vaultio.py vaults
```

诊断退出码 0 表示可用，1 表示部分降级，2 表示有功能不可用。先检查当前任务涉及的功能。安装依赖和自定义 `OBSIDIAN_CONFIG_DIR` 的方法见 README。

## 3. 收录流程

- 仅审查或推荐链接时，运行 [review.py](references/review.md) 的 `audit`、`structure`、`conflicts` 或 `links`。仅在明确范围内推荐链接，核对后返回结果。
- 多来源续写时，按[课堂进度与公式核对](references/quality.md)检查授课边界和来源差异。最后关联页仅供定位。
- 长笔记可先用 [hybrid.py --compact](references/hybrid.md) 获取位置，再按摘要回读。仅在已启用索引的范围用 `knowledge.py related`。检索命中须核对原文。

### 3.1 定位笔记

```sh
python scripts/vaultio.py find "库名" "课程关键词"
python scripts/vaultio.py outline "课程.md"
python scripts/ingest.py history "课程.md" --source "材料.pdf"
```

长笔记先按 [局部读取指南](references/knowledge.md) 用 `knowledge.py read` 读取相关章节。已启用索引时用 `search` 检索，按返回的文件、行号与摘要读取原文。未启用时沿用 `outline`，未经用户同意不创建持久索引。命中不足时扩大检索范围，仍需完整处理新材料。

查看目标小节、标题层级、文末导航和待整理块。运行 `doctor.py --profile` 定位[个人档案](references/vault-profile.md)，仅加载匹配课程的偏好。用户本次要求优先，模板不代表用户偏好。

整讲、多来源和修订任务逐份查历史。原文件相同也要看笔记和证据行是否变动。没有记录仍须查重。无旧笔记时跳过 `outline`。

### 3.2 提取与列清单

```sh
python scripts/extract.py "材料.pdf" --stats --out "提取稿.md"
python scripts/ingest.py init --source "材料.pdf" "提取稿.md" --out review.yaml
```

1. 按[提取指南](references/extraction.md)选路线。PPTX 课件加跑 `pptx_deep.py` 核对表格、公式和图片。扫描页或字体异常时渲染原页。字幕加 `--keep-ts`。
2. 核对页数与首尾内容，通读提取稿。对照原页检查公式、图例和例题。无法读取的部分标明范围。
3. 整讲、多来源和修订任务使用第二条命令。每对原件与提取稿传一次 `--source`。按[清单示例](references/coverage.md)拆出知识点、前提、推导、例题、易错点与课程事务。短片段按需启用清单。

### 3.3 整理正文

先读[笔记格式](references/note-format.md)，沿用原笔记的层级、编号和术语。优先用材料原题，保留跳号。完整章节用节号，零散补充不强行编号。默认使用 Obsidian 大纲。

- 每节围绕一个问题写清定义、条件、方法和例子。去掉寒暄、重复和跑题内容，保留帮助理解的类比。作业、考试范围和时间集中放在对应章节末尾。
- 核心定义、公式、结论和易错点可用提示块。普通推导和例题用正文。每个四级小节超过五个提示块时检查能否合并或降级。
- 数值例题独立验算，先核变量、方向、单位和数量级。区别材料原话、推导和额外解释。发现笔误时保留核对依据，提醒用户。
- 对同一结论合并来源，记录不同主张与取舍理由。无法核实时保留 `pending`。成篇后反查每个知识点的标题和证据行。忽略项写明理由。

### 3.4 写入前查重

```sh
python scripts/obsidian_lint.py "整理稿.md"
python scripts/vaultio.py check "课程.md" --content-file "整理稿.md" --json
```

已有笔记再运行 `python scripts/knowledge.py plan "课程.md" --draft "整理稿.md"`。用户已选择本机向量检索时可改用 [hybrid.py --draft](references/hybrid.md)，保留原有逐段比对并增加相关章节。建议分类不直接决定写入或跳过。按[增量核对规则](references/knowledge.md)逐段比较条件、公式与结论，区分重复、互补、修订和冲突。先列出需要修改的章节，保护个人批注，勿自动改写命中段落。

独立配图跳过正文比对。若用户允许读取两篇笔记目录下的配图，可加 `--image-hashes`，见[图片查重](references/hybrid.md)。图像未核实时保留人工复核。

新章也要查重。先看 `requires_review`。缺少有效关键词、分词降级或纯公式时，逐段核对材料，不能仅凭退出码决定写入或跳过。

| 退出码 | 正文覆盖率 | 动作 |
|---|---|---|
| 0 | 低于 50% 或目标不存在 | 检查重复标题和已有段落 |
| 11 | 50% 至不足 80% | 找出实质增量，按小节补充 |
| 10 | 至少 80%，近重复低于 60% | 复核新条件、解法、结论和口述补充 |
| 13 | 至少 80%，近重复至少 60% | 比对版本。完全相同则跳过，只更新确有变化的部分 |

`coverage` 表示正文覆盖率。`raw_coverage` 还计入标题、预告和导航中的弱命中。普通 info 块的正文可以作证据。修订版 PDF 用 `pdfdiff.py` 筛选改动页，再核对原图。文本相似不能排除图片变化。

### 3.5 预览与写入

| 场景 | 命令与范围 |
|---|---|
| 目标不存在 | `new --title "标题" --body-file 整理稿.md` 自动生成属性与一级标题，正文不要重复 |
| 目标为零字节 | `append --content-file 整理稿.md` 写完整笔记，包含属性和标题 |
| 直接追加到文末 | `append`。有文末导航时改用章节插入或批量修改 |
| 补充某节 | `insert --anchor "## 标题"` 默认插在该节末尾。紧跟标题时加 `--at after-heading` |
| 替换整节或单行 | `replace` 默认到下一同级或更高级标题前。单行须同时指定 `--anchor` 和 `--until`，后者按子串匹配并包含该行 |
| 多处修改或重排 | `patch --edits-file edits.txt`。从现文复制唯一且互不重叠的 OLD，见[批量修改格式](references/pitfalls.md) |

优先使用完整标题。仅当片段唯一时可简写。确实需要同名小节时，核对锚点后使用 `--allow-duplicate`。写入后可用 `--no-diff` 省略差异输出。

用清单时，预览与正式命令均加 `--manifest review.yaml`。不使用清单时去掉此参数。用户要求不留索引时按清单指南的无索引流程处理。

```sh
python scripts/vaultio.py insert "课程.md" --anchor "## 标题" --content-file "整理稿.md" --manifest review.yaml --dry-run
python scripts/vaultio.py insert "课程.md" --anchor "## 标题" --content-file "整理稿.md" --manifest review.yaml --expect-sha256 "<预览摘要>"
```

预览后保持整理稿与清单不变。摘要不符要重新读取和预览。清理已完成的待学块时，同步检查范围说明、相关链接和 `updated`，合并为一次修改。不要删除仍未解决的事项。

### 3.6 校验

```sh
python scripts/obsidian_lint.py "课程.md"
python scripts/review.py structure "课程.md"
python scripts/ingest.py audit "课程.md" --manifest review.yaml
```

第二条仅用于清单任务。检查新增错误，单列旧问题，按需处理警告。插图或调整围栏后对比标题数和表格数，异常下降时检查代码块。片段稿不要用独立的 `---` 起头，以免被解释为属性区。

公式直接用美元符号定界，定界符内侧不留空格，不要再套反引号。发现公式原样显示时用 `obsidian_lint.py "课程.md" --math-report` 定位，逐处区分代码示例与误包公式。

提示块过密时先用 `flatten_callouts.py "课程.md" --list`，再按行号或类型预览。`--plain` 会删除首行文字。清单通过仅说明所列证据存在，仍需核对实际教学内容。

### 3.7 汇报

说明文件、实际增量、未解决问题、备份和回滚方式。有清单时附新增、已有、忽略和冲突数量。无变化时说明跳过依据。不要在汇报里粘贴完整私人清单。

## 4. 其他材料类型

- [录音与字幕](references/transcripts.md) 按知识点融入对应小节，保留口述独有的解题方法。
- [配图](references/figures.md) 优先裁取原图，必要时重画。图与对应公式或推导相邻。

## 5. 故障排查

写入返回 3 表示笔记已处理但来源登记失败。不要重复追加，按[补登记步骤](references/coverage.md)处理。其他异常先查[故障排查](references/pitfalls.md)。

恢复时先运行 `vaultio.py backups "课程.md"`，选定时间戳后用 `restore "课程.md" --stamp "<时间戳>" --dry-run`。确认后保留时间戳，用 `--expect-sha256 "<预览摘要>"` 替换 `--dry-run`。恢复不会删除来源历史。
