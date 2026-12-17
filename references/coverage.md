# 材料溯源与知识点覆盖

适用于整讲课件、含多页公式的讲义、转写与课件合并，以及后续修订。示例从 Skill 根目录执行，工作文件应放在独立临时目录。下文使用相对路径便于演示。

| 阶段 | 命令 | 是否写入 |
|---|---|---|
| 追溯 | `history` | 只读 |
| 列清单 | `init` | 只创建临时 YAML |
| 核对候选 | `vaultio.py` 写入命令加 `--manifest` 和 `--dry-run` | 只读 |
| 收录 | 同一命令去掉预览参数并带上摘要 | 写笔记及本地索引 |
| 复核或补登记 | `audit` 或 `record` | 前者只读，后者仅写索引 |

## 1. 查历史，选课程规则


```sh
python scripts/ingest.py history "课程.md" --source "课件.pdf"
python scripts/ingest.py history "课程.md" --topic "幂集"
```

按目标笔记分别查询。`exact` 表示原文件字节相同，改名也能识别。`same_name_changed` 表示文件名相同而内容不同，只提示比对。`note_matches` 表示整篇笔记是否仍与登记时一致。`evidence_matches` 表示原来的证据行仍在同一唯一标题下，忽略项为 null。即使只改了排版也可能失配。先查最新记录，核对已忽略项和本次范围，再决定是否跳过、补充或修订。没有记录时照常查重。

按本次用户要求、[独立个人档案](vault-profile.md)中的对应课程偏好、通用规则的优先顺序选择组织方式。课程不匹配时不继承其他课程的约定。

## 2. 生成临时清单

```sh
python scripts/extract.py "课件.pdf" --out "课件提取.md"
python scripts/extract.py "课堂.srt" --keep-ts --out "课堂提取.md"
python scripts/ingest.py init --source "课件.pdf" "课件提取.md" --source "课堂.srt" "课堂提取.md" --out "review.yaml"
```

每个 `--source` 接原文件与其 UTF-8 提取稿。课件另按提取指南检查图片、表格和公式。原图可配对应的文本描述稿。源文件和提取稿必须保持不变。`init` 不覆盖已有清单。

清单的 `sources` 包含文件绝对路径、内容摘要和位置。保留这一段，只编辑 `points`。`S1.2` 表示第一份材料的第二个位置，具体页码或时间看 `locations`。脚本按提取稿中出现的页、幻灯片、时间戳或段落建立待处理项。对照原文件检查总页数和扫描页；没有被提取出来的内容需要人工补查。临时清单含私人路径和原文片段，不放进共享仓库。

## 3. 阅读后逐点标注

同一位置可拆成多个主题。同一结论来自多个位置时合并 `refs`。不同前提下的同名结论用具体标题区分。每个来源位置至少出现一次。以下示例假设两页课件和一段转写。

```yaml
points:
  - topic: 幂集的元素个数
    refs: [S1.1]
    status: existing
    section: "## 幂集"
    evidence: '幂集有 $2^n$ 个元素'
  - topic: 三元集例题
    refs: [S1.2, S2.1]
    status: included
    section: "## 幂集"
    evidence: "三元集有 8 个子集"
    claims:
      S1.2: "8"
      S2.1: "6"
    resolution: "固定三个不同元素，逐个决定取舍，共 2 的三次方种，采用课件的 8。"
  - topic: 课堂寒暄
    refs: [S2.1]
    status: ignored
    reason: 与课程内容无关
```

- `included` 表示本次收录，`existing` 表示原笔记已有。新建时不要将新内容标成已有。`ignored` 必须填写理由。`pending` 会阻止带清单的写入。
- `section` 必须完整匹配含井号的唯一标题。小节重名时用唯一父标题并选有辨识度的正文。`evidence` 逐字摘录目标笔记中同一行的实质内容，保留公式语法。标题、预告块、相关链接和 HTML 注释不能充当证据。
- 多份材料合并到同一点时，按每个编号填写 `claims`，用相同单位及条件概括各自结论，数字加引号。同份材料内部矛盾也要主动填写。字符串不一致必须写 `resolution`，说明验算、采用哪一说法和依据。未能解决时保持 `pending`，列出矛盾交用户判断。
- 反向核对定义和前提、证明关键步、例题各解法、例外、作业和考试信息。逐页查看遗漏，标明额外推导的依据。程序不会从原文自动识别所有知识点，也不会判断结论真假。

## 4. 验证候选结果并写入

旧版查重和语法检查仍然适用。`new`、`append`、`insert`、`replace`、`patch` 支持 `--manifest`。对同一收录任务尽量一次提交，清单只覆盖这次需要核对的范围。

```sh
python scripts/vaultio.py check "课程.md" --content-file "整理稿.md" --json
python scripts/vaultio.py insert "课程.md" --anchor "## 幂集" --content-file "整理稿.md" --manifest review.yaml --dry-run
python scripts/vaultio.py insert "课程.md" --anchor "## 幂集" --content-file "整理稿.md" --manifest review.yaml --expect-sha256 "<预览摘要>"
python scripts/obsidian_lint.py "课程.md"
python scripts/ingest.py audit "课程.md" --manifest review.yaml
```

预览检查的是合成后的完整笔记，并将 `existing` 与原始笔记对照。确认后保持整理稿和清单不变。命令行摘要仅锁定目标笔记。`audit` 检查磁盘上的当前内容，无法单独证明某段在上次写入前就存在。返回 0 表示清单通过，1 表示存在未处理项，2 表示文件或输入异常。

## 5. 记录与恢复

带清单写入成功后，笔记同目录的 `.note-ingest/<笔记名摘要>/` 保存 JSON 索引，包括文件名、摘要、位置、主题、状态、章节及证据行摘要。不会复制笔记正文、材料绝对路径或争议原文。文件名、主题和章节仍可能敏感；同步盘可能同步隐藏目录。用户要求不留索引时，不加 `--manifest`，先手工核对，再对结果执行 `audit`。移动或改名笔记不会自动迁移索引。

若写入命令退出码为 3，说明笔记已处理但索引登记失败。不要再次插入。排除目录权限或空间问题，先审阅 `audit` 结果，再使用原提示中的摘要补登记。已有内容无需修改时，也可用审核后的 `audit` 摘要登记。

```sh
python scripts/ingest.py record "课程.md" --manifest review.yaml --expect-sha256 "<笔记摘要>"
```

重复登记同一结果只保留一份。恢复笔记不会抹去历史记录，查询时根据内容重新判断匹配。完成核验后按当地隐私要求处理临时稿，原材料始终保留。
