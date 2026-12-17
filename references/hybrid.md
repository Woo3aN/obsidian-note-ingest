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
- `hybrid` 要求本机 Ollama 已在运行，且已有 `qwen3-embedding:0.6b`。需要安装时由用户自行选择是否运行 `ollama pull qwen3-embedding:0.6b`。命令不启动服务、不下载模型。服务不可用时退出码为 2。
- `auto` 主动检查同一服务，缺少模型或推理失败时返回基础结果，原因见 `fallback`。路径和缓存错误仍会报错。
- 两种增强模式会把笔记片段和查询或整理稿片段发送到 `127.0.0.1` 的 Ollama 接口，默认端口 11434，可用 `--port` 更改。仅连接自己信任的本机服务。客户端不使用代理，不跟随重定向。日志和 JSON 可能包含笔记摘录，请勿公开。

## 结果如何使用

检索按标题和正文切分，每片正文最多 540 字符，相邻片重叠 60 字符。按余弦相似度加字面命中权重排序，标题加 0.28，正文加 0.126。同一标题行只取最佳片段。`score` 不是概率。`line` 是标题行，`excerpt` 是摘要。使用 `--limit` 控制候选数，默认 3。按 `note_sha256` 和行号回读原文。

整理稿保留 `action` 和 `candidates`，另列 `related` 和 `suggestion`。只把唯一且上下文相符的原文精确命中标成 `duplicate`。相近段落有数字、公式或条件变化时提示 `conflict`，同标题相似且无这类差异时提示 `supplement`。证据弱时提示 `new`，其余为 `uncertain`。检索使用每段前 540 字符，原有逐段比较使用全文。阈值是启发式规则，可能漏掉改写、表格和否定条件。核对原文和材料后再决定是否写入，不能按分数自动合并或跳过。

## 库外缓存

默认只在内存中计算。显式开启 `--cache` 才在 `knowledge.py` 同范围的库外缓存目录创建独立 `vectors.db`，不需要预先 build。记录模型摘要、片段摘要、向量和校验值，不保存正文或查询。向量仍可能泄露语义。相同标题与片段移动后可复用，模型摘要变化时重新编码，旧片段在下一次成功同步时移除。单条校验失败自动重算。整库损坏或归属不明时停止，检查后可指定新的库外 `OBSIDIAN_NOTE_INDEX_DIR`。`--clear-cache` 只清除此笔记的向量缓存，`knowledge.py clear` 只清除原有文本索引。
