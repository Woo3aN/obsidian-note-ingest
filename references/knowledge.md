# 章节检索与局部读取

索引是可删除的本机缓存。Markdown 始终是正文依据。脚本在本机执行，无需在线服务。命令默认输出 JSON，成功返回 0，输入或环境错误返回 2。

## 直接阅读，不建索引

已知道笔记路径时，先看标题树，按标题或行号读取原文件。无需缓存或任何新增依赖。

```sh
python scripts/vaultio.py outline "课程.md"
python scripts/knowledge.py read "课程.md" --title "补码"
python scripts/knowledge.py read "课程.md" --line 42 --children --limit 2000
```

- `--title` 使用不含井号的完整标题。重名时用 `--line` 指定标题所在行，从 1 开始。
- 默认从当前标题读到下一个标题之前。若只得到标题或需要上下文，使用 `--children` 连同下级小节读取。
- 单次默认返回最多 4000 个字符。`next_offset` 非空时传入 `--offset` 继续，配合 `--expect-sha256` 校验笔记在两次读取之间未变化。索引返回的摘要也可用于首次读取。
- 读取结果会规范化换行。不要依据局部片段推断整篇笔记缺失某一主题。

## 按需启用缓存

先让用户确认要索引的范围。可选一篇 Markdown 或一个目录。以下示例均针对同一个目录。

```sh
python scripts/knowledge.py status "课程目录"
python scripts/knowledge.py build "课程目录"
python scripts/knowledge.py search "课程目录" "数据库管理系统" --limit 5
python scripts/knowledge.py read "课程目录/导论.md" --line 42 --expect-sha256 "<命中项的 sha256>"
```

搜索结果中的 `path` 是相对目录的路径；单文件模式直接用原笔记路径。`trail` 为父级标题，`line` 为起始行，`end` 为直接正文末行，`tree_end` 为含子章节的末行。摘要片段最长 160 字符，默认最多 6 条。命中来自标题或直接正文，父标题不会重复收录子节全文。没有标题时按连续正文处理，跳过文件开头的 YAML 属性和代码围栏中的伪标题。

按连续短语检索，优先标题匹配。SQLite 支持 FTS5 trigram 时用于至少 3 个字符的查询。短词或不支持该功能的环境使用 SQLite 子串检索。汉字按字面查找，英文建议使用 ASCII 字符。没有同义推理。无命中时尝试术语别名、英文原词和相邻章，再决定是否补充。

每次 `build` 和已启用范围的 `search` 会检查新增、改名、修改及删除。默认按文件大小、修改时间等筛选变化，再核对内容摘要。同步工具保留时间戳时加 `--verify` 逐份核对。`status` 仅读取上次统计。扫描失败则回滚本次数据库事务。目录模式跳过点号开头的文件与目录、链接以及非 Markdown 文件。非 UTF-8 笔记需先核实编码，原件不会自动改写。

## 隐私与清理

缓存含可读的正文、相对路径、章节标题和内容摘要，未加密。不要把缓存加入同步目录、Git 或共享文件。按绝对路径区分作用范围，单文件和父目录的索引相互独立。

| 平台 | 默认根目录 |
|---|---|
| Windows | `%LOCALAPPDATA%\obsidian-note-ingest` |
| macOS | `~/Library/Caches/obsidian-note-ingest` |
| Linux | `$XDG_CACHE_HOME/obsidian-note-ingest` 或 `~/.cache/obsidian-note-ingest` |

实际位置为根目录下的 `indexes/<范围摘要>/knowledge.db`。可通过 `OBSIDIAN_NOTE_INDEX_DIR` 指定可写的库外绝对路径。脚本会拒绝目标范围内、已知 Obsidian 库内以及带有 `.obsidian` 标记的祖先目录下的缓存路径。切换目录前先清理旧位置。

```sh
python scripts/knowledge.py build "课程目录" --rebuild
python scripts/knowledge.py clear "课程目录" --yes
```

两条命令分别用于重建和停用，按需二选一。清理前退出该范围的并发索引任务。清理不触碰 Markdown，也不影响 1.2.0 的来源记录。旧的 `.note-ingest/` 只在带清单写入或主动登记时使用，本版不迁移它。

## 已有笔记的增量整理

```sh
python scripts/knowledge.py plan "课程.md" --draft "整理稿.md" --limit 3
```

只读单篇目标与整理稿，在内存中使用章节和连续字符片段找到候选。无需预先建库，不写缓存。先通过 `check` 看整体覆盖，再用 `plan` 检查不同段落。多个笔记之间选目标时可先用 `search`。

| action | 脚本观察到的情况 | Agent 复核 |
|---|---|---|
| exact | 原文唯一匹配，草稿中给出的标题路径与原文末级路径一致 | 核标题、版本和上下文，通常跳过 |
| new_candidate | 未找到相近正文 | 用别名、英文原词和上位概念再查，确认后新增 |
| review | 同题不同表述、位置不唯一或相似 | 比对定义、适用条件和解法。语义重复则跳过，互补则并入对应小节 |
| verify_changes | 相近段落中的数值、公式或条件发生变化 | 对照来源核实。修订要预览，无法解决的冲突保留 pending |

输出中 `line/end` 是段落位置，`heading` 是候选所属标题行，`similarity` 是字符重合度。摘录只显示开头 180 字，查看完整候选时用 `read --line <heading> --expect-sha256 <note_sha256>`。无标题正文使用起始行。候选数量由 `--limit` 控制。

**判断意义要读原文。** 同一术语可能有不同前提，不同措辞也可能表达同一结论。公式、数据和条件差异只是复核信号。保留个人推导、例题和批注。不要把修订覆盖到不相关的同名小节。多处变化合并为一次 `patch --dry-run`，预览摘要应与计划一致。原文、整理稿或材料有变时重新比对。写后再查重并检查实际差异。

## 关联检索与跨章核对

- `python scripts/review.py conflicts 笔记.md --limit 10` 只读单篇，返回两处行号、摘录和差异类型。比较去除数值、行内公式、部分条件词后相同的正文行，忽略代码围栏、表格等。示例参数不同可能误报，改写或跨行可能漏报。先核对上下文和课件，再决定是否修改。
- `python scripts/knowledge.py related 笔记.md 散列表 --synonym 哈希表` 沿用已启用的索引范围，可重复提供 `--synonym`。该命令与 `search` 一样先同步缓存，随后扫描索引，用 `[[目标|显示名]]` 扩展一层词项。`matched` 显示命中词，标题和显式查询词权重更高。显示名可能只在特定上下文成立。此功能不调用模型，不理解任意释义。
- 同步时仍读取并解析改动的整篇文件。`indexed_sections` 和 `reused_sections` 仅统计实际重读且内容变化的文件及新文件。标题、父标题链和正文完全相同的章节保留原索引记录，必要时更新行号。无需更改 Markdown 或迁移数据库。可使用独立的库外缓存目录。
