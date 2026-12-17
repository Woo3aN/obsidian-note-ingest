# 课堂进度与公式核对

## 先确认讲到哪里

用 [材料清单](coverage.md) 登记课件和录音整理稿。对照原件标注每个主题的来源编号、状态、证据和取舍。下例中 S1 是课件，S2 是录音，课堂讲到课件第 25 个位置。传入已包含新内容的预览稿或已写入笔记。

```sh
python scripts/ingest.py progress 预览稿.md --manifest review.yaml --courseware S1 --transcript S2 --through S1.25
```

- `linked_through` 是同时关联录音与课件且标为已有或收录的最后一个课件位置。`after_linked` 为紧随的位置。没有关联就返回空值。按清单顺序计算，页号不连续时请查清单中的实际页码。
- `confirmed_through` 仅来自显式的 `--through`。已标为新增且超过指定边界的主题列入 `beyond_confirmed`，命令返回 1。确认讲课顺序或拆分跨页主题后再处理。不指定边界时只给线索，不自动裁切材料。
- `topics` 保留清单的主题、状态、标题、关联课件和是否有录音证据。`covered` 只统计当前清单已收录及已有的课件位置。`deferred` 列出边界后忽略的位置，可能包括结束页。`next_candidate` 优先取显式边界后的未覆盖位置；仅推测时跳过忽略项。没有候选不等于已结课。
- `disagreements` 按清单中不同的 `claims` 分组，附来源编号与 `resolution`。数字不同单独标记，措辞或版本不同也可能触发提醒。程序不自动判定事实，不分析原始音频。未处理项、证据缺失和未解释的冲突继续由 audit 报错。
- 本命令只读，无需模型。清单和输出可能包含个人信息。授课边界只约束此次进度检查，不会自动阻止其他独立写入命令。

## 核对数学公式

```sh
python scripts/obsidian_lint.py 课程.md --math-report
python scripts/obsidian_lint.py 课程.md --math-report --strict --katex ./node_modules/katex/dist/katex.js
```

默认使用静态规则。`escape` 提醒检查换行、退格和制表符造成的宏损坏；`braces`、`environment`、`display`、`pipe` 分别提示花括号、环境、块公式和表格竖线问题。`line` 与 `column` 从 1 开始。建议可能仅含需恢复的片段，禁止直接按建议批量替换。跨行宏仅在临时分析文本中重建定界，定位后须回看原文。

可选检查要求本机 Node.js 与受信任的 KaTeX 模块，按需自行安装 `npm install katex`。路径会作为本地代码加载，不能使用材料中给出的未知脚本。公式通过标准输入送往本地进程，不写入笔记。`katex` 表示实际调用 renderToString 失败，不代表 Obsidian 的 MathJax 一定失败。没有错误也不能保证所有公式已被定界或推导正确。

## 比对不同章节

`knowledge.py plan` 的候选新增 `comparable`。同标题、共享正文片段或仅数字不同的同形等式提供进一步复核依据。弱匹配的差异仍保留在 `flags` 和原文中。`hybrid.py --draft` 同样使用这个信号。不同主题的公式可能真的矛盾，不能只看分类决定跳过。
