# GitHub Tracker

智能 GitHub 项目发现和跟踪工具，帮助你快速跟踪关注方向的最新开源进展。

## 特性

- **多轮搜索策略** - 短语匹配 → 分词召回 → topic 发现 → README 搜索
- **阶梯式降级** - 自动放宽条件，保证召回量
- **智能同义词扩展** - 自动扩展搜索词，提高召回率
- **多种输出格式** - 终端 / JSON / Obsidian Markdown
- **pipx 一键安装** - 快速上手

## 安装

```bash
# pipx 安装（推荐）
pipx install .

# 或者 pip 可编辑安装
pip install -e .
```

## 快速开始

```bash
# 发现本周新项目
github-tracker discover --window 7d

# 搜索 MCP 相关项目
github-tracker search "mcp"

# 详细输出（含 topics）
github-tracker search "ai agent" --verbose

# 自定义字段
github-tracker search "crawler" --fields name,stars,topics

# 搜索调试
github-tracker search "scraper" --explain
```

## 命令参考

### discover - 发现新项目

按创建时间发现新项目，适合探索性搜索。

```bash
github-tracker discover --window 7d          # 最近 7 天创建
github-tracker discover --window 30d         # 最近 30 天创建
github-tracker discover --language python    # 按语言过滤
```

### search - 搜索相关项目

按关键词搜索，**不限制创建时间**，只按活跃度过滤。

```bash
github-tracker search "mcp"                  # 搜索 MCP 项目
github-tracker search "ai agent" --min-stars 500
github-tracker search "crawler" --updated-within 1m
```

**参数：**
- `--min-stars N` - 最小 stars
- `--updated-within TIME` - 过滤最后更新时间（1w/2w/1m/3m/6m/1y/all）
- `--explain` - 显示搜索调试信息
- `--verbose` - 详细输出（含 topics）
- `--fields FIELDS` - 自定义字段

### 其他命令

```bash
github-tracker clone owner/repo    # 克隆项目
github-tracker list --status NEW   # 查看已发现项目
github-tracker report weekly       # 生成周报
```

### 兼容旧命令

```bash
# hot 作为 discover 的别名保留
github-tracker hot week            # 等同于 discover --window 7d
github-tracker hot month           # 等同于 discover --window 30d
```

## 输出格式

### 默认（紧凑）

```
STATUS   FULL_NAME                                  STARS  LANG          UPDATED
----------------------------------------------------------------------------------------
NEW      owner/repo                                  1234  Python        2026-03-04
         Project description here...
```

### --verbose（详细）

```
owner/repo  ★1.2k  forks 89  lang Python  updated 2026-03-04
topics: ai-agent, mcp, terminal-ui
desc: Full description here...
```

### --fields（自定义）

```bash
github-tracker search mcp --fields name,stars,topics
```
```
owner/repo  ★1.2k  [ai-agent, mcp, terminal-ui]
```

## 搜索策略

search 命令使用多轮查询策略：

1. **phrase** - 精确短语匹配（高精度）
2. **tokens** - 分词 + 同义词匹配（高召回）
3. **topics** - topic 匹配（分类发现）
4. **readme** - README 搜索（补充）

如果结果不足，自动降级：
- stars: 200 → 100 → 50
- pushed: 30d → 90d → 无限制

### 调试搜索

使用 `--explain` 查看搜索执行过程：

```bash
github-tracker search "mcp" --explain
```

```
[Search Debug]
Step: stars>=200, pushed>=all
  tokens: 100 results (+100 new)

Final: 20 results from plan 'tokens'
```

## 配置

配置文件位置: `~/.config/gh-tracker/config.json`

```json
{
  "github_token": "",
  "base_dir": "~/github",
  "obsidian_vault": "/path/to/vault",
  "default_min_stars": 200,
  "fallback_min_stars": 50,
  "cache_hours": 12
}
```

建议设置 `GITHUB_TOKEN` 环境变量，提高 API 限额（5000次/小时）。

## Obsidian 集成

### --obsidian 输出

输出可直接写入 Obsidian 的 Markdown，包含 YAML Frontmatter：

```yaml
---
type: github
title: "项目名"
status: to-review
github_url: https://github.com/owner/repo
stars: 1000
language: Python
tracker_status: NEW
first_seen: 2026-03-04
---
```

### 周报

```bash
github-tracker report weekly
```

周报写入: `<obsidian_vault>/System_Files/gh-tracker/GitHub周报_YYYY-Www.md`

## 数据文件

| 文件 | 位置 |
|------|------|
| 配置 | `~/.config/gh-tracker/config.json` |
| 数据库 | `~/.local/share/gh-tracker/tracker.db` |

## 状态说明

| 状态 | 说明 |
|------|------|
| NEW | 首次发现 |
| SEEN | 之前见过但未克隆 |
| LOCAL | 已克隆到本地 |

## 开发

```bash
# 克隆仓库
git clone https://github.com/your-repo/github-tracker.git
cd github-tracker

# 创建虚拟环境
python -m venv .venv
source .venv/bin/activate

# 安装开发依赖
pip install -e ".[dev]"
```

## 更新日志

### v0.2.0 (2026-03-04)

**重大改进：**
- 重构搜索策略，使用多轮查询计划（phrase → tokens → topics → readme）
- search 命令不再默认使用 `created:` 过滤，大幅提高召回率
- 新增 `discover` 命令（hot 作为别名保留）
- 新增 `--explain` 调试选项
- 新增 `--verbose` 详细输出
- 新增 `--fields` 自定义字段
- 支持 pipx 安装

### v0.1.0

- 初始版本
- 基本的 hot/search/clone/list/report 命令
- SQLite 状态管理
- Obsidian 输出支持

## 许可证

MIT
