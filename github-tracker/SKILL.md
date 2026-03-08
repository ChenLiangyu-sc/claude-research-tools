---
name: github-tracker
description: Track GitHub project activity, discover new repositories, and generate weekly reports. Use when user wants to find GitHub projects, track repository updates, discover trending repos, search for projects by topic, or generate GitHub activity reports. Activates on phrases like "discover GitHub projects", "track repo", "GitHub trending", "search GitHub", "what's hot on GitHub".
---

# GitHub 项目跟踪器 (github-tracker)

智能 GitHub 项目发现和跟踪工具，帮助你快速跟踪关注方向的最新开源进展。

## 版本

**v0.2.0** - 重构搜索策略，支持 pipx 安装

## 核心功能

1. **智能搜索** - 多轮查询计划，阶梯式降级
2. **发现新项目** - 按创建时间发现热门项目
3. **重复检测** - SQLite 记录已发现项目
4. **三种输出** - 终端 / JSON / Obsidian Markdown
5. **pipx 安装** - 一键安装，全局可用

---

## 快速开始

### 安装

```bash
# 进入目录
cd ~/github/ai-coding-agents/my-claude-skills/github-tracker

# pip 安装（推荐）
source .venv/bin/activate
pip install -e .

# 之后可以直接使用
github-tracker search mcp
```

### 常用命令

```bash
# 发现本周新项目
github-tracker discover --window 7d

# 搜索（不限制创建时间）
github-tracker search "mcp"
github-tracker search "ai agent" --min-stars 500

# 详细输出
github-tracker search "crawler" --verbose

# 自定义字段
github-tracker search "scraper" --fields name,stars,topics

# 调试搜索
github-tracker search "mcp" --explain

# JSON 输出
github-tracker search mcp --json

# Obsidian 输出
github-tracker search mcp --obsidian

# 克隆项目
github-tracker clone owner/repo

# 生成周报
github-tracker report weekly
```

---

## 命令参考

### discover - 发现新项目

按创建时间发现新项目，适合探索性搜索。

```bash
github-tracker discover --window 7d          # 最近 7 天
github-tracker discover --window 30d         # 最近 30 天
github-tracker discover --language python    # 按语言过滤
```

### search - 搜索相关项目

**重要：search 不限制创建时间**，只按活跃度过滤。

```bash
github-tracker search "mcp"
github-tracker search "ai agent" --min-stars 500
github-tracker search "crawler" --updated-within 1m
```

**参数：**
- `--min-stars N` - 最小 stars
- `--updated-within TIME` - 过滤最后更新时间
- `--explain` - 显示搜索调试信息
- `--verbose` - 详细输出（含 topics）
- `--fields FIELDS` - 自定义字段

### 兼容旧命令

```bash
# hot 作为 discover 的别名保留
github-tracker hot week
github-tracker hot month
```

---

## 搜索策略（v0.2.0 新增）

search 命令使用多轮查询策略：

| 轮次 | 策略 | 说明 |
|------|------|------|
| 1 | phrase | 精确短语匹配（高精度） |
| 2 | tokens | 分词 + 同义词匹配（高召回） |
| 3 | topics | topic 匹配（分类发现） |
| 4 | readme | README 搜索（补充） |

自动降级：stars 200→100→50, pushed 30d→90d→无限制

---

## 输出格式

### 默认（紧凑）

```
STATUS   FULL_NAME                                  STARS  LANG          UPDATED
----------------------------------------------------------------------------------------
NEW      owner/repo                                  1234  Python        2026-03-04
         Project description...
```

### --verbose（详细）

```
owner/repo  ★1.2k  forks 89  lang Python  updated 2026-03-04
topics: ai-agent, mcp, terminal-ui
desc: Full description...
```

### --fields（自定义）

```bash
github-tracker search mcp --fields name,stars,topics
```
```
owner/repo  ★1.2k  [ai-agent, mcp]
```

---

## Obsidian 集成

### 写入路径

| 场景 | 目录 | 文件命名 |
|------|------|----------|
| 独立搜索/热门发现 | `Sources/GitHub/` | `{owner}__{repo}.md` |
| 项目相关 | `Projects/{项目名}/GitHub参考/` | `{repo}.md` |
| 周报 | `System_Files/gh-tracker/` | `GitHub周报_YYYY-Www.md` |

### YAML Frontmatter 标准

```yaml
---
type: github
title: "项目名"
date: YYYY-MM-DD
tags: [标签]
status: to-review           # to-review / adopted
github_url: https://github.com/owner/repo
stars: 1000
language: Python
tracker_status: NEW         # NEW / SEEN / LOCAL
first_seen: YYYY-MM-DD
local_path: ""
---
```

### 写入 Obsidian 的步骤

1. 搜索并获取 Obsidian 格式：
```bash
github-tracker search mcp --obsidian
```

2. 解析输出（多条用 `%% gh-tracker-note-separator %%` 分隔）

3. 写入文件：`Sources/GitHub/{owner}__{repo}.md`

---

## AI 助手使用指南

### 触发关键词

- "帮我看看本周热门项目"
- "找找 MCP 相关项目"
- "搜索 star > 500 的 AI Agent 项目"
- "克隆 xxx/yyy 项目"
- "生成周报"
- "写入 Obsidian"

### 工作流程

```
1. 用户请求搜索 GitHub 项目
2. 调用 github-tracker search <topic> --obsidian
3. 解析输出（多条用分隔符分开）
4. 写入到 Obsidian Vault/Sources/GitHub/{owner}__{repo}.md
5. 告知用户写入结果
```

### 调试搜索

如果用户说"搜不到"或"结果太少"：

```bash
github-tracker search "关键词" --explain
```

输出会显示：
- 执行了哪些查询计划
- 每个计划返回多少结果
- 是否触发了降级

---

## 数据文件

| 文件 | 位置 |
|------|------|
| 配置 | `~/.config/gh-tracker/config.json` |
| 数据库 | `~/.local/share/gh-tracker/tracker.db` |

---

## 状态说明

| 状态 | 说明 | Obsidian 映射 |
|------|------|---------------|
| NEW | 首次发现 | to-review |
| SEEN | 之前见过 | to-review |
| LOCAL | 已克隆到本地 | adopted |

---

## 注意事项

1. **设置 GITHUB_TOKEN** - 提高请求限制到 5000次/小时
2. **缓存** - 默认 12 小时，避免重复请求
3. **search 不限制创建时间** - 只用 pushed 过滤活跃度
4. **discover 限制创建时间** - 用于发现真正的新项目
