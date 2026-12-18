# 单篇混合检索与分段查重

在 Skill 根目录运行。只读输入文件，输出 JSON。先用基础模式检查目标笔记，需要时再启用本机服务。

```sh
python scripts/hybrid.py "课程.md" --query "二分查找" --synonym "折半查找"
python scripts/hybrid.py "课程.md" --query "binary search" --query "BFS" --mode hybrid --cache
python scripts/hybrid.py "课程.md" --draft "整理稿.md" --mode auto --cache
python scripts/hybrid.py "课程.md" --clear-cache
```

## 模式和隐私

- `basic` 为默认模式，不连接服务。查询匹配字面词、显式同义词和双链显示名。`--synonym` 仅用于单条查询，可重复指定。草稿沿用原有字符片段匹配。
- `hybrid` 要求本机 Ollama 已在运行，且已安装所选本地向量模型。优先使用 `--model`，其次为 `OBSIDIAN_NOTE_EMBED_MODEL`，默认 `qwen3-embedding:0.6b`。例如 `--mode hybrid --model nomic-embed-text:latest`。需要安装时由用户自行选择是否运行 `ollama pull qwen3-embedding:0.6b`。命令不启动服务、不下载模型。服务不可用时退出码为 2。
- Qwen3 使用查询指令，Nomic 使用 `search_query: ` 和 `search_document: ` 前缀，其他模型使用原文。向量维度从查询结果读取。缓存按模型名称和摘要核对，成功切换后只保留当前模型的数据。
- `auto` 主动检查同一服务，缺少模型或推理失败时返回基础结果，原因见 `fallback`。路径和缓存错误仍会报错。
- 两种增强模式会把笔记片段和查询或整理稿片段发送到 `127.0.0.1` 的 Ollama 接口，默认端口 11434，可用 `--port` 更改。仅连接自己信任的本机服务。客户端不使用代理，不跟随重定向。日志和 JSON 可能包含笔记摘录，请勿公开。

## 结果如何使用

检索按标题和正文切分，每片正文最多 540 字符，相邻片重叠 60 字符。按余弦相似度加字面命中权重排序，标题加 0.28，正文加 0.126。同一标题行只取最佳片段。`score` 不是概率。`line` 是标题行，`excerpt` 是摘要。使用 `--limit` 控制候选数，默认 3。按 `note_sha256` 和行号回读原文。

整理稿保留 `action` 和 `candidates`，另列 `related` 和 `suggestion`。只把唯一且上下文相符的原文精确命中标成 `duplicate`。相近段落有数字、公式或条件变化时提示 `conflict`，同标题相似且无这类差异时提示 `supplement`。证据弱时提示 `new`，其余为 `uncertain`。检索使用每段前 540 字符，原有逐段比较使用全文。阈值是启发式规则，可能漏掉改写、表格和否定条件。核对原文和材料后再决定是否写入，不能按分数自动合并或跳过。

## 库外缓存

默认只在内存中计算。显式开启 `--cache` 才在 `knowledge.py` 同范围的库外缓存目录创建独立 `vectors.db`，不需要预先 build。记录模型摘要、片段摘要、向量和校验值，不保存正文或查询。向量仍可能泄露语义。相同标题与片段移动后可复用，模型摘要变化时重新编码，旧片段在下一次成功同步时移除。单条校验失败自动重算。整库损坏或归属不明时停止，检查后可指定新的库外 `OBSIDIAN_NOTE_INDEX_DIR`。`--clear-cache` 只清除此笔记的向量缓存，`knowledge.py clear` 只清除原有文本索引。

## 图片查重

```sh
python scripts/knowledge.py plan 课程.md --draft 整理稿.md --image-hashes
python scripts/hybrid.py 课程.md --draft 整理稿.md --mode hybrid --image-hashes
```

将正文和附件保持原来的相对位置。默认只分析 Markdown，配图路径不参与正文查重。独立图片不调用向量模型。打开 `--image-hashes` 后，分别以原笔记和草稿所在目录为根读取本地相对路径，逐块计算 SHA-256，仅本次命令复用结果。不会联网下载图片，也不会搜索库内其他目录。

- `same_bytes` 表示独立图片的文件字节按原顺序一致。只有唯一匹配且所给标题路径和图注也一致时才标为 `exact`。不同上下文仍需复核。
- `unmatched` 表示本次没有匹配的独立图片。重新压缩、裁剪或更改元数据都会改变摘要，不能据此判断图像含义不同。
- `unverified` 表示未启用或无法核验。缺图、远程链接、绝对路径、上级目录、隐藏文件、链接文件和超过 32 MiB 的图片都不参与文件比对。

支持常用 Markdown 行内图片和带图片扩展名的 Obsidian 嵌入。引用式图片、复杂嵌套和跨目录附件请人工核对。混排正文仍检查数字、条件和公式。文件摘要不代表图像识别或 OCR。

## 基础检索补充与回退

查询时同时考虑完整命中、前 160 字符中的中文双字片段和英文标识符。稀有片段和标题命中获得额外权重，泛化小结在未完整命中时降权。基础模式的片段候选在 `fragments` 中列出重合部分。分值只用于当前检索的排序。此策略不改变整理稿的查重阈值。

默认查询结果的 `trail` 给出父标题。使用 `--compact` 时省略摘录、父标题和匹配细节，保留排序、行号、文档哈希、分类与差异标记。可据此先筛选，再回读少量原文。精简模式仍包含用户查询和标题，不能当作脱敏工具。

```sh
python scripts/hybrid.py 课程.md --query "怎样判断两图同构" --compact
python scripts/knowledge.py read 课程.md --line 42 --expect-sha256 "<note_sha256>"
```

把示例行号和摘要替换为同一次查询返回的值。草稿比对中 `candidates` 使用 `heading` 指向标题，`related` 和查询命中使用 `line`。

独立解压，保留原目录及个人档案。升级无需更改笔记或重建文本索引。如需回退，切回旧版目录即可。正文分片去除图片路径后，相应向量下次同步时会按内容重新计算。
