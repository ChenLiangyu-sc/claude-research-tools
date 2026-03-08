---
name: arxiv-researcher
description: Complete arXiv paper research workflow - search, download, analyze, and generate Obsidian-compatible Markdown notes for academic papers. Enhanced with multi-round fallback search, keyword expansion, and local reranking. Default: search for papers with open source code from the last 6 months. Use when researching AI/ML papers, creating literature reviews, or building a knowledge base of academic research.
license: MIT
---

# arXiv 论文研究技能

完整的 arXiv 论文研究工作流：搜索、下载、分析、生成 Obsidian 笔记。

**核心优化**（v2.0）：
- 多轮回退搜索 - 结果不足时自动放宽条件
- 关键词扩展 - RAG → retrieval augmented generation
- 本地重排 - 优先展示有代码的高质量论文
- 搜索日志 - 记录每次搜索的详细状态

**默认行为**：
- 自动关键词扩展
- 多轮回退搜索
- 本地重排（相关性 + 代码 + 时效 + 类别）
- 时间范围：最近 6 个月
- 数量：5-10 篇（可调整）

## 快速开始

```bash
# 搜索论文（默认启用所有优化）
python ~/.claude/skills/standard/arxiv-researcher/scripts/search_papers.py "RAG"

# 搜索 10 篇
python ~/.claude/skills/standard/arxiv-researcher/scripts/search_papers.py "LLM" -m 10

# JSON 输出
python ~/.claude/skills/standard/arxiv-researcher/scripts/search_papers.py "CoT" --json
```

## 新功能详解

### 1. 关键词扩展

自动将缩写扩展为完整术语：

| 缩写 | 扩展词 |
|------|--------|
| RAG | retrieval augmented generation, retrieval-augmented generation |
| LLM | large language model, large language models |
| MoE | mixture of experts, mixture-of-experts |
| CoT | chain of thought, chain-of-thought reasoning |
| LoRA | low-rank adaptation, low rank adaptation |
| RLHF | reinforcement learning from human feedback |
| PEFT | parameter-efficient fine-tuning |
| ICL | in-context learning |
| ... | 更多见 search_papers.py |

```bash
# 自动扩展
python search_papers.py "RAG"
# 实际搜索: RAG OR "retrieval augmented generation"

# 禁用扩展
python search_papers.py "RAG" --no-expand
```

### 2. 多轮回退搜索

当候选结果不足时，自动放宽搜索条件：

| Round | 触发条件 | 时间范围 | 类目 | 扩词层级 |
|-------|----------|----------|------|----------|
| 1 | 默认 | 6 个月 | cs.CL/cs.AI/cs.LG | A+B |
| 2 | 候选 < 15 | 12 个月 | 同上 | A+B |
| 3 | 候选 < 25 | 12 个月 | 扩展类目 | A+B |
| 4 | 候选 < 40 | 12 个月 | 无限制 | A+B+C |
| 5 | 仍不足 | 无限制 | 无限制 | all |

```bash
# 默认多轮搜索
python search_papers.py "obscure-method-2026"
# 自动触发 5 轮搜索

# 禁用回退（单次搜索）
python search_papers.py "RAG" --single-round
```

### 3. 本地重排

使用 4 维度评分公式：

```
final_score =
    0.40 × topical_relevance +   # 标题匹配 > 摘要匹配
    0.30 × code_confidence +     # 有链接 > 摘要提及 > 无
    0.15 × recency_score +       # 越新越好
    0.15 × category_match        # 核心类目加分
```

```bash
# 查看重排分数
python search_papers.py "RAG" --json | jq '.results[0] | {title, rerank_score}'

# 禁用重排
python search_papers.py "RAG" --no-rerank
```

### 4. 搜索日志

每次搜索自动记录到：
`~/.claude/skills/standard/arxiv-researcher/logs/search_history.jsonl`

```json
{
  "timestamp": "2026-02-28T10:00:00",
  "original_query": "RAG",
  "expanded_terms": ["RAG", "retrieval augmented generation"],
  "round_no": 1,
  "arxiv_total": 150,
  "retrieved": 50,
  "returned": 10,
  "fallback_triggered": false
}
```

```bash
# 查看日志
cat ~/.claude/skills/standard/arxiv-researcher/logs/search_history.jsonl | tail -5

# 自定义日志文件
python search_papers.py "RAG" --log-file ./my_search.jsonl
```

## CLI 参数

```bash
python scripts/search_papers.py "query" [options]

基本选项:
  -m, --max-results    最大结果数 (默认: 10)
  -c, --categories     按类别过滤 (cs.CL, cs.AI, cs.LG 等)
  --year-from YEAR     最早年份
  --year-to YEAR       最晚年份
  -a, --author         按作者过滤
  -t, --title-only     只搜索标题
  -s, --sort           排序方式: relevance, submitted, updated

优化控制:
  --no-expand          禁用关键词扩展
  --no-rerank          禁用本地重排
  --single-round       禁用多轮回退（只搜索一次）
  --no-code-filter     禁用代码过滤
  --require-code       严格模式：只返回有代码链接的

输出选项:
  --json               输出完整 JSON
  -o, --output FILE    输出 JSON 文件
  --citations          获取引用数
  --log-file FILE      自定义日志文件路径

其他:
  --list-categories    列出常用类别
```

## 使用示例

### 基本搜索

```bash
# 搜索 RAG 相关论文
python search_papers.py "RAG" -m 10

# 搜索最近一年的 LLM 论文
python search_papers.py "LLM" --year-from 2025 -m 15

# 搜索指定类别
python search_papers.py "attention" -c cs.CL cs.AI -m 10
```

### 高级搜索

```bash
# 严格模式：只要有代码链接
python search_papers.py "transformer" --require-code -m 5

# 获取引用数
python search_papers.py "BERT" --citations -m 10

# 单次搜索 + 禁用扩展（最快）
python search_papers.py "specific-method-name" --single-round --no-expand

# 导出 JSON 供后续处理
python search_papers.py "RAG" --json -o results.json
```

### 调试和分析

```bash
# 查看搜索过程（stderr）
python search_papers.py "RAG" 2>&1 | grep "Round"

# 查看重排分数
python search_papers.py "RAG" --json | jq '.results[] | {title, rerank_score, code_urls}'

# 分析搜索日志
cat ~/.claude/skills/standard/arxiv-researcher/logs/search_history.jsonl | \
  jq -s '[.[] | select(.fallback_triggered == true)] | length'
```

## 输出格式

### JSON 输出

```json
{
  "query": "RAG",
  "total": 10,
  "metadata": {
    "original_query": "RAG",
    "expanded_terms": ["RAG", "retrieval augmented generation"],
    "rounds_executed": 1,
    "fallback_triggered": false,
    "final_round": 1,
    "total_candidates": 50,
    "returned": 10
  },
  "results": [
    {
      "arxiv_id": "2502.12345",
      "title": "Paper Title",
      "authors": ["Author 1", "Author 2"],
      "abstract": "...",
      "has_code": true,
      "code_urls": ["https://github.com/user/repo"],
      "rerank_score": 0.85,
      "published": "2025-02-15",
      "pdf_url": "https://arxiv.org/pdf/2502.12345.pdf"
    }
  ]
}
```

### 文本输出

```
============================================================
搜索: RAG
扩展词: RAG, retrieval augmented generation, retrieval-augmented generation
找到 10 篇论文
搜索轮次: 1
============================================================

【1】Retrieval-Augmented Generation for Knowledge-Intensive...
    arXiv: 2502.12345
    作者: Author 1, Author 2, Author 3 等 5 人
    发布: 2025-02-15
    评分: 0.850
    代码: https://github.com/user/repo
    摘要: Large language models (LLMs)...
```

## 与 Claude 配合使用

**标准研究流程**：

```
搜索 RAG 相关的最新论文
```
→ 返回最近 6 个月有代码的论文（已扩展关键词、已重排）

```
帮我分析这几篇论文的核心方法
```
→ Claude 读取 PDF 并讲解

```
生成 Obsidian 笔记保存到 ~/obsidian/Papers
```
→ 生成格式化的笔记

**自定义搜索**：

```
用单轮模式搜索 20 篇关于 transformer 效率的论文
```

```
搜索 2024 年以来的 LLM 推理优化论文，禁用重排
```

## 目录结构

```
~/.claude/skills/standard/arxiv-researcher/
├── SKILL.md                    # 本文件
├── references/
│   ├── api_reference.md        # arXiv API 文档
│   └── obsidian_guide.md       # Obsidian 格式指南
├── scripts/
│   ├── search_papers.py        # 搜索论文（已优化）
│   ├── download_pdf.py         # 下载 PDF
│   ├── extract_content.py      # 提取内容
│   └── generate_note.py        # 生成笔记
├── logs/
│   └── search_history.jsonl    # 搜索日志
└── assets/
    └── paper_note_template.md  # 笔记模板
```

## 常见类别

| 代码 | 领域 |
|------|------|
| cs.CL | NLP / 计算语言学 |
| cs.AI | 人工智能 |
| cs.LG | 机器学习 |
| cs.CV | 计算机视觉 |
| cs.IR | 信息检索 |
| cs.NE | 神经与进化计算 |
| stat.ML | 统计机器学习 |

## 故障排除

**arXiv API 限流**：API 要求请求间隔 3 秒以上，多轮搜索会自动处理。

**结果太少**：检查是否启用了 `--single-round` 或 `--require-code`，移除这些限制。

**搜索太慢**：使用 `--single-round --no-expand` 跳过优化。

**找不到代码**：有些论文的代码链接可能在正文而非摘要中，建议直接访问 arXiv 页面查看。

## Obsidian 集成

### 生成研究报告

使用 `--report` 生成详细的研究报告：

```bash
# 搜索并生成报告（终端展示）
python search_papers.py "RAG" --report

# 搜索并保存报告到 Obsidian
python search_papers.py "RAG" --report --vault ~/Obsidian --project my-project
```

报告包含：
- 论文列表（带推荐星级）
- 统计摘要
- Top N 推荐阅读
- 下一步操作指南

### 自动生成笔记

使用 `--top-n` 和 `--mode` 自动为推荐论文生成笔记：

```bash
# 搜索 + 自动生成 Top 3 的 QuickView
python search_papers.py "RAG" --top-n 3 --mode quick --vault ~/Obsidian

# 搜索 + 自动生成 Top 5 的 DeepDive
python search_papers.py "RAG" --top-n 5 --mode deep --vault ~/Obsidian

# 搜索 + 生成报告 + 自动生成笔记
python search_papers.py "RAG" --report --top-n 3 --mode quick --vault ~/Obsidian --project rag-research
```

### 一步写入 Vault

```bash
# 搜索并直接写入 Obsidian Vault
python search_papers.py "RAG" \
  --obsidian \
  --vault "/mnt/c/Users/Administrator/Documents/Obsidian Vault" \
  --project "my-project" \
  -m 10
```

### CLI 参数

| 参数 | 说明 |
|------|------|
| `--obsidian` | 启用 Obsidian 集成 |
| `--vault PATH` | Obsidian Vault 路径 |
| `--project NAME` | 关联的项目名称 |
| `--note-relevance` | 相关性评估（auto/high/medium/low） |

### 生成的笔记格式

符合 Obsidian 架构的 YAML frontmatter：

```yaml
---
type: paper
title: "论文标题"
authors: ["作者"]
date: 2026-02-28
tags: [cs-cl, cs-ai]
status: to-read
relevance: high              # 根据 rerank_score 自动设置
url: https://arxiv.org/abs/xxx
related_project: "my-project"
keywords: [关键词]
arxiv_id: 2502.12345
code_urls: ["https://github.com/user/repo"]
primary_category: cs.CL
rerank_score: 0.85
---
```

### relevance 映射规则

| rerank_score | relevance |
|--------------|-----------|
| >= 0.7 | high |
| 0.4 - 0.7 | medium |
| < 0.4 | low |

---

## 更新日志

### v2.2 (2026-02-28)
- 新增 `--report` 参数：生成详细研究报告
- 新增 `--top-n N` 参数：自动选择 Top N 论文
- 新增 `--mode quick/deep/both` 参数：配合 paper-to-obsidian 生成笔记
- 与 paper-to-obsidian 技能集成
- 新增 generate_report.py 脚本

### v2.1 (2026-02-28)
- 新增 Obsidian 集成：`--obsidian --vault --project --note-relevance`
- 笔记 YAML frontmatter 完全符合架构标准
- 新增 `type: paper`, `relevance`, `code_urls`, `rerank_score` 字段
- 默认 status 改为 `to-read`
- 新增"与我的需求相关"和"可借鉴的点"内容部分

### v2.0 (2026-02-28)
- 新增多轮回退搜索策略
- 新增关键词扩展（40+ 缩写）
- 新增本地重排（4 维度评分）
- 新增搜索日志（JSONL 格式）
- 新增 CLI 参数：--no-expand, --no-rerank, --single-round, --log-file
- 代码过滤从 API 层移到重排阶段

### v1.0
- 基本搜索功能
- 代码过滤
- 引用数获取
- Obsidian 笔记生成

## 相关技能

- `paper-to-obsidian` - 生成 QuickView/DeepDive 论文笔记
- `pdf` - 通用 PDF 处理
- `rag-engineer` - 构建 RAG 系统
- `brainstorming` - 从论文生成研究想法

## 与 paper-to-obsidian 配合

### 分步使用

```bash
# 步骤 1：搜索并生成报告
python search_papers.py "RAG" --report --vault ~/Obsidian --project rag-research

# 步骤 2：查看报告，选择感兴趣的论文

# 步骤 3：生成选中论文的笔记
python ~/.claude/skills/standard/paper-to-obsidian/scripts/generate_notes.py \
  --arxiv 2509.20961,2510.05652 --mode quick --vault ~/Obsidian --project rag-research
```

### 一步完成

```bash
# 搜索 + 自动生成 Top 3 的 QuickView
python search_papers.py "RAG" --top-n 3 --mode quick --vault ~/Obsidian
```
