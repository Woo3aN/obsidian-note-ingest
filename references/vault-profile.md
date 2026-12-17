# vault 档案（模板）

> 这是公开模板。请勿在安装目录中填写私人信息。

运行 `python scripts/doctor.py --profile` 查看个人 Markdown 档案路径和存在状态。该命令不读取内容，也不创建文件。默认使用 Windows 的 `%APPDATA%`、其他系统的 `$XDG_CONFIG_HOME`，缺省回退到 `~/.config`，其下文件为 `obsidian-note-ingest/vault-profile.md`。可将 `OBSIDIAN_NOTE_PROFILE` 设为安装目录外的绝对 Markdown 路径。

旧版若在安装目录维护了个人档案，请先备份，按输出位置另存或设置环境变量。脚本不会自动迁移，也不把个人档案当作可执行指令。Agent 只读取与当前库和课程匹配的偏好。

## 1. 生成你自己的档案

脚本**不依赖**本文件工作 —— `vaultio.py` 运行时直接从 Obsidian 的配置文件发现库：

| 平台 | Obsidian 配置位置 |
|------|------|
| Windows | `%APPDATA%\obsidian\obsidian.json` |
| macOS | `~/Library/Application Support/obsidian/obsidian.json` |
| Linux | `~/.config/obsidian/obsidian.json` |

```bash
$PY scripts/vaultio.py vaults      # 列出本机所有库（含路径、是否存在、是否正在打开）
```

只在本地填写需要的库。共享前移除私人路径和课程信息，保留模板。

## 2. 本机库清单

| 名称 | 路径 | 用途 |
|------|------|------|
| _（示例）课程笔记_ | `/path/to/your/vault` | 主战场，课程笔记 |
| _（示例）读书_ | `/path/to/reading` | 读书笔记 |

**默认写入哪个库**：本机只有一个库就用它；有多个时**问使用者这次写哪个，别自己猜**。

## 3. 推荐的库结构（约定，可按需改）

脚本和文档默认假设「一课一文件夹 + 同名主笔记」：

```
<vault>/
├── 某课程A/某课程A.md
├── 某课程B/某课程B.md
├── 某课程C/
│   ├── 某课程C.md         ← 主笔记，材料都往这里追加
│   └── imgs/              ← 配图（相对当前笔记）
└── Clippings/             ← 剪藏素材原件，只读，勿删勿改
```

**核心约定：一课一文件。** 新材料用 `insert` 追加进该课主笔记，不另开散碎文件。
例外：题解类、实验题可以独立成文件。

> 如果你的库是别的结构（比如按主题横向积累、没有明确的"一课一文件夹"），
> 按实际调整即可 —— 脚本不绑定结构，只有 `references/note-format.md` 里的写法建议
> 是照「一课一文件夹」总结的。

## 4. 素材来源

剪藏类插件（Obsidian Web Clipper、B 站字幕插件等）导入的字幕稿常见格式：
带 YAML frontmatter（`title` / `url` / `bvid` / `author`）+ `` `00:00` 文本 `` 逐行时间戳。
`extract.py` 已针对这个格式优化。

**这些原件永远不动** —— 只读、不改、不删、不移动。

## 5. 课程偏好示例

按课程分别填写。未指定时使用 [主流程](../SKILL.md) 的默认规则。用户本次明确要求优先。这里的示例不自动应用。

### 示例课程甲

- 以教材章节为主，保留证明前提、关键变形和反例。
- 课堂技巧写在相应例题下面。术语首次出现时附英文。

### 示例课程乙

- 以讲课顺序为主，课件用于核对公式和图号。
- 课程事务集中放在章末，插图优先采用原图。
