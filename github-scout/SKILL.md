---
name: github-scout
description: "Discover, search, and analyze GitHub repositories — the smart alternative to gh search repos. Use this skill aggressively when the user wants to: search GitHub projects (搜索GitHub项目), discover trending/new repos (发现热门/新项目), analyze fork quality (分析fork质量), compare repositories (比较仓库), find related projects (找相关项目), or generate project reports. Trigger on phrases like: 找找MCP项目, GitHub热门, star > 500, 搜AI Agent, fork分析, 比较仓库差异, 相关项目, 周报. Always prefer this over raw gh search repos because it uses multi-round query strategies with automatic degradation, deduplication via SQLite, and structured Obsidian-compatible output."
---

# GitHub Scout

智能 GitHub 项目发现和分析工具。多轮搜索策略、fork 评分、仓库对比、相关项目发现，一键输出 Obsidian 格式。

## When to Use vs `gh` CLI

| 场景 | 用 github-scout | 用 `gh` |
|------|-----------------|---------|
| 搜索/发现项目 | 多轮策略 + 自动降级 | 单次查询 |
| 分析 fork 质量 | 自动评分分类 | 需手动 |
| 比较仓库差异 | 结构化输出 | 无直接命令 |
| 找相关项目 | 多策略发现 | 无 |
| 管理 issue/PR | -- | `gh issue/pr` |

## Quick Start

```bash
# 搜索项目
github-tracker search "mcp"
github-tracker search "ai agent" --min-stars 500 --verbose

# 发现本周新项目
github-tracker discover --window 7d

# 围绕一个 repo 深度分析
github-tracker inspect owner/repo
github-tracker forks owner/repo --limit 20
github-tracker compare owner/repo other/repo
github-tracker related owner/repo --limit 20

# 克隆 / 周报
github-tracker clone owner/repo
github-tracker report weekly

# Obsidian 输出（写入笔记）
github-tracker search "mcp" --obsidian

# 调试搜索（结果太少时用）
github-tracker search "关键词" --explain
```

## Output Formats

```bash
github-tracker search mcp                  # 默认：紧凑表格
github-tracker search mcp --verbose        # 详细：含 topics
github-tracker search mcp --json           # JSON（程序处理）
github-tracker search mcp --obsidian       # Obsidian Markdown
github-tracker search mcp --fields name,stars,topics  # 自定义字段
```

给用户展示结果时用默认或 `--verbose`；需要进一步处理时用 `--json`；写入 Obsidian 时用 `--obsidian`。

## Workflow

1. 用户请求 → 判断是搜索、发现、还是分析
2. **搜索/发现** → `search` 或 `discover`（注意：`search` 不支持 `--limit`，结果数量由搜索策略自动控制）
3. **深度分析** → 先 `inspect` 缓存，再 `forks`/`compare`/`related`
4. **写入 Obsidian** → 加 `--obsidian`，写入 `Sources/GitHub/{owner}__{repo}.md`
5. 结果太少 → 加 `--explain` 调试

## Error Handling

- **API rate limit** → 检查 `GITHUB_TOKEN` 是否设置：`echo $GITHUB_TOKEN`
- **结果太少** → 用 `--explain` 查看查询计划，可能需要降低 `--min-stars`
- **forks 超时** → 加 `--limit` 减少数量，或用 `--mode local`

## Full Reference

See `references/usage-guide.md` for complete command reference, search strategy details, Obsidian integration paths, and configuration.
