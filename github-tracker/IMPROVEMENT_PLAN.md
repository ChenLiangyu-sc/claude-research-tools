# GitHub Tracker 改进方案

> 版本: 2026-03-04
> 状态: 待讨论

---

## 一、现状分析

### 1.1 代码结构

```
github-tracker/
├── tracker.py          # 核心逻辑 (~710 行)
├── gh-tracker          # Bash 版本 (旧)
├── SKILL.md            # Skill 说明
├── README.md           # 用户文档
└── requirements.txt    # 依赖
```

### 1.2 核心函数

| 函数 | 位置 | 职责 |
|------|------|------|
| `build_search_query()` | L227-233 | 构建搜索查询字符串 |
| `run_search()` | L511-529 | 执行搜索，含简单降级 |
| `run_hot()` | L485-508 | 热门发现（week/month） |
| `upsert_repo()` | L272-341 | 更新/插入仓库记录 |
| `print_terminal()` | L449-463 | 终端输出 |

### 1.3 当前搜索策略

```python
# build_search_query() 当前实现
def build_search_query(terms, min_stars, created_since, sort_mode, pushed_since=None):
    term_expr = " OR ".join(f'"{t}"' if " " in t else t for t in terms)
    q = f"({term_expr}) stars:>={min_stars} fork:false archived:false created:>={created_since}"
    if pushed_since:
        q += f" pushed:>={pushed_since}"
    return q
```

**问题：**
1. 带空格的词组一律加引号 → 召回率低
2. `created_since` 默认使用 `overlap_start(state)` (72小时前) → 排除成熟项目
3. 只有一次降级（stars 200→50），无多轮策略

---

## 二、问题详细说明

### 问题 1：搜索词敏感度过高

**现象：** 搜索 "information aggregator" 时，查询变成 `"information aggregator" in:name,description`，只能匹配精确短语。

**原因：** `build_search_query()` 第 229 行：
```python
term_expr = " OR ".join(f'"{t}"' if " " in t else t for t in terms)
```

**影响：**
- "web scraper" 找不到 "web-scraping-toolkit"
- "data collection" 找不到 "dataset-builder"

### 问题 2：搜索结果不稳定

**现象：** 同一查询在不同时间返回结果差异巨大，有时只有 0-2 个结果。

**原因：** `run_search()` 第 514 行：
```python
created_since = overlap_start(state)  # 72小时前
```

三个过滤条件叠加：
- `created:>=72h前`
- `pushed:>=1周前`
- `stars>=200`

**影响：**
- 大量成熟项目被排除
- 新项目如果 72h 内没更新就找不到

### 问题 3：缺乏搜索建议

**现象：** 用户不知道用什么关键词搜索效果好。

**影响：**
- 试错成本高
- 可能错过好的搜索词

### 问题 4：输出信息密度不足

**现象：**
- 终端输出只有基本信息
- 没有 topics 显示
- 描述截断 100 字符，无 --verbose 选项

**当前输出：**
```
STATUS  FULL_NAME                                  STARS  LANG          UPDATED
----------------------------------------------------------------------------------------
NEW     owner/repo                                  1234  Python        2026-03-01
         This is a description that gets truncated at 100 characters...
```

**期望输出（--verbose）：**
```
owner/repo  ★1.2k  forks 89  lang Python  updated 2026-03-01
topics: ai-agent, mcp, terminal-ui
desc: Full description here without truncation...
last commit: feat: add workspace sync
```

### 问题 5：首次使用门槛高

**现象：**
```bash
# 当前流程
cd ~/github/ai-coding-agents/my-claude-skills/github-tracker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python tracker.py hot week
```

**期望流程：**
```bash
pipx install github-tracker
github-tracker discover --window 7d
```

### 问题 6：缺少可视化

**现象：** 无法看到 star 增长趋势、语言分布等。

---

## 三、改进方案

### 3.1 核心改动：多轮查询计划

#### 3.1.1 新增数据结构

```python
from dataclasses import dataclass

@dataclass
class SearchPlan:
    """单轮搜索计划"""
    name: str           # 计划名称: phrase, tokens, topics, readme
    q: str              # GitHub 搜索查询字符串
    min_stars: int      # 最小 stars
    pushed_since: str | None = None  # 推送时间过滤
    priority: int = 0   # 优先级（用于排序）

@dataclass
class SearchResult:
    """搜索结果"""
    items: List[Dict]
    plan_name: str
    total_count: int
    exhausted: bool = False  # 是否用完所有计划
```

#### 3.1.2 同义词扩展词典

```python
ALIASES = {
    "crawler": ["scraper", "spider", "web-scraping"],
    "information aggregator": ["aggregator", "news", "rss", "feed"],
    "data collection": ["dataset", "scraper", "etl", "ingestion"],
    "ai agent": ["ai-agent", "llm-agent", "autonomous-agent"],
    "mcp": ["mcp-server", "model-context-protocol"],
}

STOPWORDS = {"the", "a", "an", "of", "for", "to", "and", "in", "on", "with"}
```

#### 3.1.3 查询计划生成

```python
def expand_terms(raw: str) -> dict:
    """扩展搜索词"""
    q = normalize_query(raw)
    toks = split_tokens(q)
    aliases = ALIASES.get(q, [])
    topic_candidates = ["-".join(toks[:2])] if len(toks) >= 2 else toks[:1]
    return {
        "phrase": q,
        "tokens": toks[:4],
        "aliases": aliases[:3],
        "topics": topic_candidates[:3],
    }

def build_search_plans(raw_query: str, min_stars: int, pushed_since: str | None) -> List[SearchPlan]:
    """构建多轮搜索计划"""
    ex = expand_terms(raw_query)
    plans = []

    # 1) 精确短语：高精度
    if " " in ex["phrase"]:
        plans.append(SearchPlan(
            name="phrase",
            q=f'"{ex["phrase"]}" in:name,description stars:>={min_stars} fork:false archived:false',
            min_stars=min_stars,
            pushed_since=pushed_since,
            priority=1,
        ))

    # 2) 分词召回：高召回
    token_expr = " OR ".join(ex["tokens"] + ex["aliases"])
    if token_expr:
        plans.append(SearchPlan(
            name="tokens",
            q=f'({token_expr}) in:name,description,topics stars:>={min_stars} fork:false archived:false',
            min_stars=min_stars,
            pushed_since=pushed_since,
            priority=2,
        ))

    # 3) topic 召回：补充分类
    if ex["topics"]:
        topic_expr = " OR ".join(f'topic:{t}' for t in ex["topics"])
        plans.append(SearchPlan(
            name="topics",
            q=f'({topic_expr}) stars:>={min_stars} fork:false archived:false',
            min_stars=min_stars,
            pushed_since=None,  # topic 搜索不过滤时间
            priority=3,
        ))

    # 4) README 补召回
    if ex["tokens"]:
        readme_expr = " OR ".join(ex["tokens"][:3])
        plans.append(SearchPlan(
            name="readme",
            q=f'({readme_expr}) in:readme stars:>={max(50, min_stars // 2)} fork:false archived:false',
            min_stars=max(50, min_stars // 2),
            pushed_since=None,
            priority=4,
        ))

    return sorted(plans, key=lambda p: p.priority)
```

#### 3.1.4 阶梯式降级策略

```python
FALLBACK_STEPS = [
    {"stars": 200, "pushed_days": 30},
    {"stars": 100, "pushed_days": 90},
    {"stars": 50,  "pushed_days": None},
]

def run_search_with_fallback(config, conn, raw_query, target_results=20):
    """执行搜索，自动降级"""
    all_items = []
    seen_full_names = set()

    for step in FALLBACK_STEPS:
        pushed_since = days_ago(step["pushed_days"]) if step["pushed_days"] else None
        plans = build_search_plans(raw_query, step["stars"], pushed_since)

        for plan in plans:
            result = execute_plan(config, conn, plan)
            new_items = [i for i in result.items if i["full_name"] not in seen_full_names]
            all_items.extend(new_items)
            seen_full_names.update(i["full_name"] for i in new_items)

            if len(all_items) >= target_results:
                return SearchResult(
                    items=all_items[:target_results],
                    plan_name=plan.name,
                    total_count=len(all_items),
                    exhausted=False,
                )

    return SearchResult(
        items=all_items,
        plan_name="exhausted",
        total_count=len(all_items),
        exhausted=True,
    )
```

### 3.2 discover 与 search 分离

#### 3.2.1 语义区分

| 命令 | 目的 | 核心过滤 | 时间过滤 |
|------|------|----------|----------|
| `discover` | 发现新项目 | `created:>=N天前` | 可选 `pushed:` |
| `search` | 找相关项目 | 关键词匹配 | 只用 `pushed:`，**不用** `created:` |

#### 3.2.2 命令设计

```bash
# discover: 发现新项目
github-tracker discover --window 7d          # 最近 7 天创建
github-tracker discover --window 30d         # 最近 30 天创建
github-tracker discover --window 7d --language python

# search: 搜索相关项目
github-tracker search "crawler"              # 不限制创建时间
github-tracker search "ai agent" --min-stars 500
github-tracker search "mcp" --updated-within 1m
```

### 3.3 输出层重构

#### 3.3.1 统一视图模型

```python
@dataclass
class RepoViewModel:
    """统一的仓库视图模型"""
    full_name: str
    stars: int
    language: str | None
    status: str              # NEW / SEEN / LOCAL
    description: str
    topics: List[str]
    forks: int
    pushed_at: str | None
    latest_commit_message: str | None  # 仅 --verbose 时填充
    score: float | None      # 相关性分数（可选）
    query_plan: str | None   # 使用的查询计划
```

#### 3.3.2 输出格式

**默认（紧凑）：**
```
owner/repo  ★1.2k  Python  pushed 2d ago  [NEW]
Short description here...
```

**--verbose（详细）：**
```
owner/repo  ★1.2k  forks 89  lang Python  updated 2026-03-01
topics: ai-agent, mcp, terminal-ui, automation
desc: Full description without truncation...
last commit: feat: add workspace sync and retry backoff
```

**--fields（自定义）：**
```bash
github-tracker search mcp --fields full_name,stars,topics
```
```
owner/repo  ★1.2k  [ai-agent, mcp, terminal-ui]
another/repo  ★856  [mcp, server]
```

### 3.4 状态管理改进

#### 3.4.1 当前实现

```sql
CREATE TABLE repos (
  ...
  tracker_status TEXT DEFAULT 'NEW',  -- 枚举: NEW/SEEN/LOCAL
  local_path TEXT,
  ...
);
```

#### 3.4.2 改进方案（待讨论）

**方案 A：派生状态**
- 删除 `tracker_status` 列
- 状态由 `first_seen_at`, `last_seen_at`, `local_path` 运行时计算
- 优点：状态永不冲突
- 缺点：查询需要计算，复杂度增加

**方案 B：保留枚举 + 触发器保证一致性**
- 保留 `tracker_status` 列
- 通过应用层逻辑或触发器保证状态正确
- 优点：查询简单
- 缺点：需要保证写入逻辑正确

**方案 C：混合模式**
- 保留 `tracker_status` 列用于查询
- 新增 `is_local` 布尔列，派生自 `local_path IS NOT NULL`
- 状态定义：
  - `LOCAL` = `is_local = True`
  - `NEW` = `is_local = False AND first_seen_at = last_seen_at`
  - `SEEN` = 其他

### 3.5 安装方式改进

#### 3.5.1 新增 pyproject.toml

```toml
[project]
name = "github-tracker"
version = "0.2.0"
description = "Personal GitHub project discovery and tracking CLI"
requires-python = ">=3.10"
dependencies = [
    "requests>=2.32",
]

[project.scripts]
github-tracker = "github_tracker.cli:main"
gh-tracker = "github_tracker.cli:main"  # 别名

[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"
```

#### 3.5.2 目录结构调整

```
github-tracker/
├── src/
│   └── github_tracker/
│       ├── __init__.py
│       ├── cli.py           # 命令行入口
│       ├── search.py        # 搜索逻辑
│       ├── models.py        # 数据模型
│       ├── output.py        # 输出格式化
│       └── db.py            # 数据库操作
├── pyproject.toml
├── README.md
└── SKILL.md
```

### 3.6 新增功能（P2）

#### 3.6.1 suggest 命令

```bash
github-tracker suggest "crawler"
github-tracker suggest --from-history
github-tracker suggest --topic ai-agent
```

输出：
```
你可以尝试:
- scraper
- web-scraping
- rss
- feed-reader
- topic:web-crawler
- topic:data-ingestion
```

#### 3.6.2 快照与可视化

**新表：**
```sql
CREATE TABLE repo_snapshots (
  repo_id INTEGER NOT NULL,
  captured_at TEXT NOT NULL,
  stars INTEGER NOT NULL,
  forks INTEGER NOT NULL,
  open_issues INTEGER,
  watchers INTEGER,
  language TEXT,
  pushed_at TEXT,
  PRIMARY KEY (repo_id, captured_at)
);
```

**命令：**
```bash
github-tracker chart --metric stars --days 90
github-tracker chart --metric languages --since 30d
```

---

## 四、待讨论的决策点

### D1: 命令重命名

**选项：**
- A: 直接改名 `hot` → `discover`，不保留旧命令
- B: 保留 `hot` 作为 `discover` 的别名
- C: 保持现状 `hot week` / `hot month`

**倾向：** B（保留别名，过渡期后可移除）

---

### D2: 状态管理方案

**选项：**
- A: 派生状态（删除 `tracker_status` 列）
- B: 保留枚举 + 触发器
- C: 混合模式（保留列 + `is_local` 布尔列）

**倾向：** C（查询简单 + 逻辑清晰）

---

### D3: 多轮查询的 API 调用策略

**选项：**
- A: 每轮都调用，直到满足目标数量
- B: 设置最大调用次数（如 3 次），之后停止
- C: 用户可配置 `--max-api-calls`

**倾向：** B（平衡效果和配额消耗）

---

### D4: 数据库迁移

**选项：**
- A: 写迁移脚本，保留现有数据
- B: 直接重新初始化数据库
- C: 检测版本，首次运行时自动迁移

**倾向：** C（用户无感升级）

---

### D5: suggest 和 chart 的优先级

**选项：**
- A: P2，先完成核心搜索改进
- B: P1，与输出改进同时做
- C: 暂不做，后续版本

**倾向：** A（先保证搜索结果质量）

---

### D6: README 搜索是否启用

**选项：**
- A: 默认启用，作为第 4 轮 fallback
- B: 通过 `--search-readme` 显式启用
- C: 不启用，GitHub `in:readme` 限制太多

**倾向：** A（作为 fallback，效果不好也没损失）

---

## 五、实施计划

### Phase 1: 核心搜索改进（P0）

| 任务 | 改动量 | 说明 |
|------|--------|------|
| search 去掉 created_since | 1 行 | 立即生效 |
| 新增 SearchPlan 数据结构 | ~20 行 | 新文件 models.py |
| 实现 build_search_plans() | ~60 行 | 新文件 search.py |
| 实现阶梯式 fallback | ~40 行 | search.py |
| 修改 run_search() 使用新逻辑 | ~30 行 | cli.py |

### Phase 2: 输出与安装（P1）

| 任务 | 改动量 | 说明 |
|------|--------|------|
| RepoViewModel 数据结构 | ~20 行 | models.py |
| --verbose / --fields 支持 | ~50 行 | output.py |
| pyproject.toml | 新文件 | |
| 目录结构重组 | - | 移动文件 |

### Phase 3: 功能增强（P2）

| 任务 | 改动量 | 说明 |
|------|--------|------|
| suggest 命令 | ~80 行 | 新文件 suggest.py |
| search_runs / term_aliases 表 | SQL | 数据库迁移 |
| repo_snapshots 表 | SQL | 数据库迁移 |
| chart 命令 | ~100 行 | 新文件 chart.py |

---

## 六、风险评估

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|----------|
| 多轮查询消耗 API 配额 | 中 | 高 | 设置最大调用次数，缓存结果 |
| 新查询策略效果不如预期 | 低 | 中 | 保留旧逻辑作为 `--legacy` 选项 |
| 数据库迁移失败 | 低 | 高 | 备份 + 回滚脚本 |
| 目录重组影响现有用户 | 中 | 低 | 保留兼容性，更新文档 |

---

## 七、附录

### A. GitHub 搜索限制

- 查询长度: 最大 256 字符
- 逻辑操作符: 最多 5 个 AND/OR/NOT
- 结果: 每页最多 100 条，最多 1000 条
- 频率: 认证用户 30 次/分钟，未认证 10 次/分钟

### B. 相关文档

- [GitHub Search Syntax](https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories)
- [GitHub API Rate Limits](https://docs.github.com/en/rest/rate-limit)
- [GitHub Topics](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/classifying-your-repository-with-topics)
