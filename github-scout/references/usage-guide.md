# GitHub Scout — Detailed Usage Guide

## All Commands

### discover — 按创建时间发现新项目

```bash
github-tracker discover --window 7d          # 最近 7 天新建的热门项目
github-tracker discover --window 30d         # 最近 30 天
github-tracker discover --language python    # 按语言过滤
```

### search — 按关键词搜索（不限创建时间）

```bash
github-tracker search "mcp"
github-tracker search "ai agent" --min-stars 500
github-tracker search "crawler" --verbose    # 含 topics
github-tracker search "mcp" --explain        # 调试搜索策略
github-tracker search "mcp" --obsidian       # Obsidian 格式输出
github-tracker search "mcp" --json           # JSON 输出
```

参数：`--min-stars N` `--updated-within TIME` `--fields name,stars,topics`

### inspect / forks / compare / related — Seed Repo 深度分析

```bash
github-tracker inspect owner/repo                    # 缓存仓库快照
github-tracker forks owner/repo --limit 20           # 枚举并评分 fork
github-tracker compare owner/repo fork/repo          # 比较两个仓库差异
github-tracker related owner/repo --limit 20         # 多策略找相关项目
```

结果语义：
- `classification`: mirror / meaningful_fork / adjacent_project
- `verification`: verified / likely / weak
- `provenance` (related): topic_search / mention_search

### clone / list / report

```bash
github-tracker clone owner/repo          # 克隆项目
github-tracker list                      # 列出已追踪项目
github-tracker report weekly             # 生成周报
```

## 搜索策略（自动执行）

| 轮次 | 策略 | 说明 |
|------|------|------|
| 1 | phrase | 精确短语匹配 |
| 2 | tokens | 分词 + 同义词 |
| 3 | topics | topic 匹配 |
| 4 | readme | README 搜索 |

自动降级：stars 200→100→50, pushed 30d→90d→无限制

## Obsidian 集成

写入路径：
- 独立搜索 → `Sources/GitHub/{owner}__{repo}.md`
- 周报 → `System_Files/gh-tracker/GitHub周报_YYYY-Www.md`

YAML Frontmatter：
```yaml
---
type: github
title: "项目名"
tags: [标签]
status: to-review
github_url: https://github.com/owner/repo
stars: 1000
language: Python
tracker_status: NEW
first_seen: YYYY-MM-DD
---
```

## vs gh CLI

| 场景 | 用 github-scout | 用 gh |
|------|-----------------|-------|
| 发现/搜索项目 | `search` / `discover`（多轮策略） | `gh search repos`（单次） |
| 分析 fork 质量 | `forks`（自动评分） | 需手动脚本 |
| 比较仓库差异 | `compare`（结构化输出） | `gh repo view` |
| 找相关项目 | `related`（多策略） | 无 |
| 管理 issue/PR | 无 | `gh issue` / `gh pr` |
| 克隆仓库 | `clone` | `gh repo clone` |

## 配置

| 文件 | 路径 |
|------|------|
| 配置 | `~/.config/gh-tracker/config.json` |
| 数据库 | `~/.local/share/gh-tracker/tracker.db` |

注意：设置 `GITHUB_TOKEN` 可将 API 限制提升到 5000 次/小时。
