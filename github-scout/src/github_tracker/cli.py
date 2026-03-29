#!/usr/bin/env python3
import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

# =============================================================================
# 搜索策略相关常量和数据结构
# =============================================================================

# 同义词扩展词典
ALIASES: Dict[str, List[str]] = {
    "crawler": ["scraper", "spider", "web-scraping"],
    "information aggregator": ["aggregator", "news", "rss", "feed"],
    "data collection": ["dataset", "scraper", "etl", "ingestion"],
    "ai agent": ["ai-agent", "llm-agent", "autonomous-agent"],
    "mcp": ["mcp-server", "model-context-protocol"],
    "claude code": ["claude-code"],
}

# 停用词
STOPWORDS = {"the", "a", "an", "of", "for", "to", "and", "in", "on", "with", "by", "is", "are"}

# 阶梯式降级配置
FALLBACK_STEPS = [
    {"stars": 200, "pushed_days": 30},
    {"stars": 100, "pushed_days": 90},
    {"stars": 50, "pushed_days": None},
]


@dataclass
class SearchPlan:
    """单轮搜索计划"""
    name: str           # 计划名称: phrase, tokens, topics, readme
    q: str              # GitHub 搜索查询字符串
    min_stars: int      # 最小 stars
    pushed_since: Optional[str] = None  # 推送时间过滤
    priority: int = 0   # 优先级（用于排序）


@dataclass
class SearchResult:
    """搜索结果"""
    items: List[Dict[str, Any]] = field(default_factory=list)
    plan_name: str = ""
    total_count: int = 0
    exhausted: bool = False  # 是否用完所有计划
    debug_info: List[str] = field(default_factory=list)  # 调试信息


@dataclass
class SeedProfile:
    """Seed repo 的标准化配置"""
    full_name: str
    default_branch: str
    description: str
    readme_excerpt: str
    topics: List[str]
    language: str
    license: str
    archived: bool
    is_fork: bool
    parent_full_name: Optional[str]
    source_full_name: Optional[str]
    stars: int
    forks: int
    pushed_at: str
    snapshot_at: str


@dataclass
class ForkCandidate:
    """Fork 候选"""
    full_name: str
    stars: int
    forks: int
    pushed_at: str
    description: str
    owner: str
    created_at: str
    # 以下字段在验证后填充
    ahead_by: Optional[int] = None
    behind_by: Optional[int] = None
    changed_files: Optional[int] = None
    src_changed: bool = False
    deps_changed: bool = False
    readme_changed: bool = False
    score: float = 0.0
    classification: str = "unknown"
    verification: str = "weak"
    why: str = ""


@dataclass
class ComparisonResult:
    """仓库比较结果"""
    base_full_name: str
    head_full_name: str
    same_network: bool
    ahead_by: int
    behind_by: int
    changed_files: List[Dict[str, str]]
    src_changed: bool
    tests_changed: bool
    docs_changed: bool
    deps_changed: bool
    workflows_changed: bool
    readme_changed: bool
    summary: str
    compare_mode: str


@dataclass
class RelatedCandidate:
    """Related 候选"""
    full_name: str
    stars: int
    forks: int
    pushed_at: str
    description: str
    language: str
    topics: List[str]
    is_fork: bool = False  # 真实的 fork 标志
    # 来源策略（支持多个）
    provenance: List[str] = field(default_factory=list)  # ["topic_search", "mention_search"]
    # 评分和分类
    score: float = 0.0
    classification: str = "adjacent_project"
    verification: str = "weak"
    why: str = ""


CONFIG_DIR = Path.home() / ".config" / "gh-tracker"
CONFIG_PATH = CONFIG_DIR / "config.json"
STATE_DIR = Path.home() / ".local" / "share" / "gh-tracker"
DB_PATH = STATE_DIR / "tracker.db"
GITHUB_API = "https://api.github.com"
DEFAULT_CONFIG = {
    "github_token": "",
    "base_dir": "/home/lychen/github/ai-coding-agents",
    "obsidian_vault": "/mnt/c/Users/Administrator/Documents/Obsidian Vault",
    "cache_hours": 12,
    "default_min_stars": 200,
    "fallback_min_stars": 50,
    "topics": {
        "ai-agent": ["ai-agent", "llm-agent", "autonomous-agent"],
        "claude-code": ["claude-code"],
        "mcp": ["mcp-server", "model-context-protocol"],
        "skill": ["skill", "skills"],
        "openclaw": ["openclaw", "computer-use"],
    },
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS repos (
  repo_id         INTEGER PRIMARY KEY,
  full_name       TEXT UNIQUE NOT NULL,
  title           TEXT,
  description     TEXT,
  html_url        TEXT,
  clone_url       TEXT,
  language        TEXT,
  stars           INTEGER,
  forks           INTEGER,
  created_at      TEXT,
  updated_at      TEXT,
  pushed_at       TEXT,
  topics_json     TEXT,
  license         TEXT,
  first_seen_at   TEXT,
  last_seen_at    TEXT,
  tracker_status  TEXT DEFAULT 'NEW',
  local_path      TEXT,
  obsidian_path   TEXT
);
CREATE TABLE IF NOT EXISTS query_state (
  query_tag       TEXT PRIMARY KEY,
  query_text      TEXT,
  last_checked_at TEXT,
  min_stars       INTEGER,
  etag            TEXT,
  cached_json     TEXT
);
CREATE TABLE IF NOT EXISTS daily_reports (
  date            TEXT PRIMARY KEY,
  new_count       INTEGER,
  seen_count      INTEGER,
  local_count     INTEGER,
  report_path     TEXT
);
CREATE TABLE IF NOT EXISTS repo_snapshots (
  full_name       TEXT PRIMARY KEY,
  default_branch  TEXT,
  description     TEXT,
  readme_sha      TEXT,
  readme_excerpt  TEXT,
  topics_json     TEXT,
  language        TEXT,
  license         TEXT,
  archived        INTEGER DEFAULT 0,
  is_fork         INTEGER DEFAULT 0,
  parent_full_name TEXT,
  source_full_name TEXT,
  stars           INTEGER,
  forks           INTEGER,
  pushed_at       TEXT,
  snapshot_at     TEXT
);
CREATE TABLE IF NOT EXISTS repo_relations (
  seed_full_name   TEXT,
  target_full_name TEXT,
  relation_type    TEXT,
  provenance_json  TEXT,
  score            REAL,
  classification   TEXT,
  verification     TEXT,
  confidence       REAL,
  why_json         TEXT,
  analyzed_at      TEXT,
  PRIMARY KEY (seed_full_name, target_full_name, relation_type)
);
CREATE TABLE IF NOT EXISTS repo_comparisons (
  base_full_name   TEXT,
  head_full_name   TEXT,
  compare_mode     TEXT,
  same_network     INTEGER DEFAULT 0,
  ahead_by         INTEGER,
  behind_by        INTEGER,
  changed_files    INTEGER,
  src_changed      INTEGER DEFAULT 0,
  tests_changed    INTEGER DEFAULT 0,
  docs_changed     INTEGER DEFAULT 0,
  deps_changed     INTEGER DEFAULT 0,
  workflows_changed INTEGER DEFAULT 0,
  readme_changed   INTEGER DEFAULT 0,
  summary_json     TEXT,
  compared_at      TEXT,
  PRIMARY KEY (base_full_name, head_full_name, compare_mode)
);

-- 分析状态表：记录最近一次分析状态（用于 stale 提示）
CREATE TABLE IF NOT EXISTS analysis_status (
  seed_full_name   TEXT,
  relation_type    TEXT,
  status           TEXT,  -- success | failed | partial
  error_message    TEXT,
  analyzed_at      TEXT,
  candidates_count INTEGER DEFAULT 0,
  PRIMARY KEY (seed_full_name, relation_type)
);
"""


@dataclass
class Result:
    query_tag: str
    query_text: str
    min_stars: int
    items: List[Dict[str, Any]]
    source: str  # fresh | cache | not-modified


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def date_only(s: Optional[str]) -> str:
    if not s:
        return ""
    return s[:10]


def ensure_config() -> Dict[str, Any]:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        cfg = json.load(f)
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    merged["topics"] = dict(DEFAULT_CONFIG["topics"], **cfg.get("topics", {}))
    return merged


def ensure_db() -> sqlite3.Connection:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def gh_headers(config: Dict[str, Any], extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    token = config.get("github_token") or os.environ.get("GITHUB_TOKEN", "")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "gh-tracker",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if extra:
        headers.update(extra)
    return headers


def get_query_state(conn: sqlite3.Connection, query_tag: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM query_state WHERE query_tag = ?", (query_tag,)).fetchone()


def set_query_state(conn: sqlite3.Connection, query_tag: str, query_text: str, min_stars: int,
                    checked_at: str, etag: str, items: List[Dict[str, Any]]) -> None:
    conn.execute(
        """
        INSERT INTO query_state(query_tag, query_text, last_checked_at, min_stars, etag, cached_json)
        VALUES(?, ?, ?, ?, ?, ?)
        ON CONFLICT(query_tag) DO UPDATE SET
          query_text=excluded.query_text,
          last_checked_at=excluded.last_checked_at,
          min_stars=excluded.min_stars,
          etag=excluded.etag,
          cached_json=excluded.cached_json
        """,
        (query_tag, query_text, checked_at, min_stars, etag or "", json.dumps(items, ensure_ascii=False)),
    )
    conn.commit()


def query_cache_valid(state: sqlite3.Row, cache_hours: int) -> bool:
    if not state or not state["last_checked_at"]:
        return False
    checked = datetime.fromisoformat(state["last_checked_at"].replace("Z", "+00:00"))
    return now_utc() - checked < timedelta(hours=cache_hours)


def overlap_start(state: Optional[sqlite3.Row], fallback_days: int = 30) -> str:
    if state and state["last_checked_at"]:
        last = datetime.fromisoformat(state["last_checked_at"].replace("Z", "+00:00"))
        return date_only(utc_iso(last - timedelta(hours=72)))
    return date_only(utc_iso(now_utc() - timedelta(days=fallback_days)))


def resolve_search_terms(config: Dict[str, Any], query: str) -> Tuple[str, List[str]]:
    topics = config.get("topics", {})
    if query in topics:
        return query, topics[query]
    return slugify(query), [query]


def slugify(s: str) -> str:
    s = s.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-") or "query"


def parse_updated_within(value: str) -> Optional[str]:
    """Parse --updated-within argument to GitHub pushed:>= date.

    Args:
        value: "1w" (1 week), "1m" (1 month), "1y" (1 year), "all" (no filter)

    Returns:
        Date string in YYYY-MM-DD format, or None for "all"
    """
    if value == "all":
        return None
    elif value == "1w":
        days = 7
    elif value == "2w":
        days = 14
    elif value == "1m":
        days = 30
    elif value == "3m":
        days = 90
    elif value == "6m":
        days = 180
    elif value == "1y":
        days = 365
    else:
        # 尝试解析数字+单位格式
        match = re.match(r"(\d+)([wdmy])", value)
        if match:
            num = int(match.group(1))
            unit = match.group(2)
            if unit == "w":
                days = num * 7
            elif unit == "d":
                days = num
            elif unit == "m":
                days = num * 30
            elif unit == "y":
                days = num * 365
            else:
                return None
        else:
            return None
    return date_only(utc_iso(now_utc() - timedelta(days=days)))


# =============================================================================
# 搜索策略辅助函数
# =============================================================================

def normalize_query(raw: str) -> str:
    """规范化查询字符串"""
    return re.sub(r"\s+", " ", raw.strip().lower())


def split_tokens(raw: str) -> List[str]:
    """分词，过滤停用词和短词"""
    toks = re.split(r"[\s/_-]+", normalize_query(raw))
    return [t for t in toks if len(t) >= 3 and t not in STOPWORDS]


def expand_terms(raw: str) -> Dict[str, Any]:
    """扩展搜索词，返回短语、tokens、同义词、topics"""
    q = normalize_query(raw)
    toks = split_tokens(q)

    # 查找同义词
    aliases = []
    for key in ALIASES:
        if key in q or q in key:
            aliases.extend(ALIASES[key])

    # 生成 topic 候选（取前两个词组合）
    topic_candidates = []
    if len(toks) >= 2:
        topic_candidates.append("-".join(toks[:2]))
    elif toks:
        topic_candidates.append(toks[0])

    return {
        "phrase": q,
        "tokens": toks[:4],  # 最多 4 个 token
        "aliases": aliases[:3],  # 最多 3 个同义词
        "topics": topic_candidates[:3],  # 最多 3 个 topic
    }


def build_search_plans(raw_query: str, min_stars: int, pushed_since: Optional[str]) -> List[SearchPlan]:
    """构建多轮搜索计划

    查询顺序：
    1. 精确短语匹配（高精度）
    2. 分词 + 同义词匹配（高召回）
    3. topic 匹配（分类发现）
    4. README 搜索（补充）
    """
    ex = expand_terms(raw_query)
    plans = []

    # 1) 精确短语：高精度
    if " " in ex["phrase"]:
        q = f'"{ex["phrase"]}" in:name,description stars:>={min_stars} fork:false archived:false'
        plans.append(SearchPlan(
            name="phrase",
            q=q,
            min_stars=min_stars,
            pushed_since=pushed_since,
            priority=1,
        ))

    # 2) 分词召回：高召回
    all_terms = ex["tokens"] + ex["aliases"]
    if all_terms:
        token_expr = " OR ".join(all_terms)
        q = f'({token_expr}) in:name,description,topics stars:>={min_stars} fork:false archived:false'
        plans.append(SearchPlan(
            name="tokens",
            q=q,
            min_stars=min_stars,
            pushed_since=pushed_since,
            priority=2,
        ))

    # 3) topic 召回：补充分类
    if ex["topics"]:
        topic_expr = " OR ".join(f'topic:{t}' for t in ex["topics"])
        q = f'({topic_expr}) stars:>={min_stars} fork:false archived:false'
        plans.append(SearchPlan(
            name="topics",
            q=q,
            min_stars=min_stars,
            pushed_since=None,  # topic 搜索不过滤时间
            priority=3,
        ))

    # 4) README 补召回
    if ex["tokens"]:
        readme_expr = " OR ".join(ex["tokens"][:3])
        readme_stars = max(50, min_stars // 2)
        q = f'({readme_expr}) in:readme stars:>={readme_stars} fork:false archived:false'
        plans.append(SearchPlan(
            name="readme",
            q=q,
            min_stars=readme_stars,
            pushed_since=None,
            priority=4,
        ))

    return sorted(plans, key=lambda p: p.priority)


def execute_search_plan(
    config: Dict[str, Any],
    conn: sqlite3.Connection,
    plan: SearchPlan,
    max_items: int = 100
) -> Tuple[List[Dict[str, Any]], str]:
    """执行单个搜索计划

    Returns:
        (items, error_msg) - 结果列表和错误信息（如果有）
    """
    headers = gh_headers(config)
    q = plan.q
    if plan.pushed_since:
        q += f" pushed:>={plan.pushed_since}"

    params = {
        "q": q,
        "sort": "updated",
        "order": "desc",
        "per_page": min(max_items, 100),
        "page": 1,
    }

    try:
        resp = requests.get(
            f"{GITHUB_API}/search/repositories",
            headers=headers,
            params=params,
            timeout=30
        )

        if resp.status_code in (403, 429):
            return [], f"Rate limited: {resp.status_code}"

        if resp.status_code != 200:
            return [], f"API error: {resp.status_code}"

        payload = resp.json()
        items = payload.get("items", [])[:max_items]
        return items, ""

    except requests.RequestException as e:
        return [], f"Request failed: {e}"


def run_search_with_fallback(
    config: Dict[str, Any],
    conn: sqlite3.Connection,
    raw_query: str,
    target_results: int = 20,
    min_stars: Optional[int] = None,
    pushed_days: Optional[int] = None,
) -> SearchResult:
    """执行多轮搜索，自动降级

    Args:
        raw_query: 原始查询字符串
        target_results: 目标结果数量
        min_stars: 最小 stars（None 则使用配置默认值）
        pushed_days: 推送时间过滤天数（None 则不过滤）

    Returns:
        SearchResult 包含结果和调试信息
    """
    default_stars = int(config.get("default_min_stars", 200))
    all_items: List[Dict[str, Any]] = []
    seen_full_names: set = set()
    debug_info: List[str] = []

    # 确定初始参数
    current_stars = min_stars if min_stars is not None else default_stars
    current_pushed_days = pushed_days

    # 如果用户指定了参数，只用这组参数搜索
    if min_stars is not None or pushed_days is not None:
        pushed_since = days_ago(current_pushed_days) if current_pushed_days else None
        plans = build_search_plans(raw_query, current_stars, pushed_since)

        for plan in plans:
            items, error = execute_search_plan(config, conn, plan)
            if error:
                debug_info.append(f"  {plan.name}: {error}")
                continue

            new_items = [i for i in items if i["full_name"] not in seen_full_names]
            all_items.extend(new_items)
            seen_full_names.update(i["full_name"] for i in new_items)
            debug_info.append(f"  {plan.name}: {len(items)} results (+{len(new_items)} new)")

            if len(all_items) >= target_results:
                return SearchResult(
                    items=all_items[:target_results],
                    plan_name=plan.name,
                    total_count=len(all_items),
                    exhausted=False,
                    debug_info=debug_info,
                )

        return SearchResult(
            items=all_items,
            plan_name="exhausted",
            total_count=len(all_items),
            exhausted=True,
            debug_info=debug_info,
        )

    # 自动降级模式
    for step in FALLBACK_STEPS:
        step_stars = step["stars"]
        step_pushed_days = step["pushed_days"]

        # 如果初始 stars 已经低于当前 step，跳过
        if current_stars > step_stars:
            current_stars = step_stars
            current_pushed_days = step_pushed_days

        pushed_since = days_ago(current_pushed_days) if current_pushed_days else None
        plans = build_search_plans(raw_query, current_stars, pushed_since)

        debug_info.append(f"Step: stars>={current_stars}, pushed>={current_pushed_days or 'all'}")

        for plan in plans:
            items, error = execute_search_plan(config, conn, plan)
            if error:
                debug_info.append(f"  {plan.name}: {error}")
                continue

            new_items = [i for i in items if i["full_name"] not in seen_full_names]
            all_items.extend(new_items)
            seen_full_names.update(i["full_name"] for i in new_items)
            debug_info.append(f"  {plan.name}: {len(items)} results (+{len(new_items)} new)")

            if len(all_items) >= target_results:
                return SearchResult(
                    items=all_items[:target_results],
                    plan_name=plan.name,
                    total_count=len(all_items),
                    exhausted=False,
                    debug_info=debug_info,
                )

    return SearchResult(
        items=all_items,
        plan_name="exhausted",
        total_count=len(all_items),
        exhausted=True,
        debug_info=debug_info,
    )


def days_ago(days: Optional[int]) -> Optional[str]:
    """返回 N 天前的日期字符串"""
    if days is None:
        return None
    return date_only(utc_iso(now_utc() - timedelta(days=days)))


# =============================================================================
# Related 搜索策略
# =============================================================================

def extract_core_phrases(readme_excerpt: str, max_phrases: int = 5) -> List[str]:
    """从 README 摘要中提取核心短语

    简单实现：提取长度 3-30 的有意义的短语
    """
    if not readme_excerpt:
        return []

    phrases = []
    # 简单分句
    sentences = re.split(r'[.!?。！？\n]', readme_excerpt)

    for s in sentences:
        s = s.strip()
        # 过滤太短或太长的句子
        if len(s) >= 10 and len(s) <= 100:
            # 过滤掉代码片段、URL、纯数字等
            if not s.startswith(('```', 'http', '#', '-', '*')):
                phrases.append(s)
                if len(phrases) >= max_phrases:
                    break

    return phrases


def generate_name_variants(repo_name: str) -> List[str]:
    """生成仓库名称变体

    例如: anthropic-sdk-python -> [
        "anthropic-sdk",
        "anthropic",
        "anthropic-sdk-python"
    ]
    """
    # 提取 repo 名称（不含 owner）
    name = repo_name.split('/')[-1] if '/' in repo_name else repo_name

    variants = [name]

    # 常见后缀模式
    suffixes = ['-rs', '-go', '-py', '-js', '-ts', '-java', '-cpp', '-ruby',
                '-next', '-react', '-vue', '-svelte', '-swift', '-kt']

    base_name = name
    for suffix in suffixes:
        if name.endswith(suffix):
            base_name = name[:-len(suffix)]
            variants.append(base_name)
            break

    # 如果名字包含连字符，尝试各种组合
    if '-' in name:
        parts = name.split('-')
        # 添加前缀形式
        if len(parts) >= 2:
            variants.append('-'.join(parts[:2]))  # 前两部分

    # awesome-xxx 模式
    if name.startswith('awesome-'):
        variants.append(name[8:])  # 去掉 awesome- 前缀
    else:
        variants.append(f'awesome-{name}')  # 添加 awesome- 前缀

    # 去重
    return list(set(variants))


def search_by_topics(config: Dict[str, Any], topics: List[str], seed_name: str,
                     limit: int = 20, include_forks: bool = False) -> List[Dict[str, Any]]:
    """通过 topics 搜索相关仓库"""
    if not topics:
        return []

    # 构建查询：topic:xxx OR topic:yyy
    topic_expr = " OR ".join(f'topic:{t}' for t in topics[:5])  # 最多 5 个 topic
    fork_filter = "" if include_forks else " fork:false"
    q = f'({topic_expr}){fork_filter} archived:false'

    headers = gh_headers(config)
    params = {
        "q": q,
        "sort": "stars",
        "order": "desc",
        "per_page": min(limit * 2, 100),  # 获取更多结果，后面过滤
    }

    try:
        resp = requests.get(
            f"{GITHUB_API}/search/repositories",
            headers=headers,
            params=params,
            timeout=30
        )
        if resp.status_code != 200:
            return []

        items = resp.json().get("items", [])
        # 过滤掉 seed 仓库本身
        return [i for i in items if i.get("full_name") != seed_name][:limit]
    except:
        return []


def search_by_readme_phrases(config: Dict[str, Any], phrases: List[str], seed_name: str,
                             limit: int = 20, include_forks: bool = False) -> List[Dict[str, Any]]:
    """通过 README 短语搜索相关仓库"""
    if not phrases:
        return []

    all_items = []
    seen = set()
    fork_filter = "" if include_forks else " fork:false"

    for phrase in phrases[:3]:  # 最多用 3 个短语
        # 用短语在 README 中搜索
        # 注意：GitHub 搜索有长度限制，截断过长的短语
        search_term = phrase[:50] if len(phrase) > 50 else phrase
        q = f'"{search_term}" in:readme{fork_filter} archived:false stars:>=50'

        headers = gh_headers(config)
        params = {
            "q": q,
            "sort": "stars",
            "order": "desc",
            "per_page": min(limit, 30),
        }

        try:
            resp = requests.get(
                f"{GITHUB_API}/search/repositories",
                headers=headers,
                params=params,
                timeout=30
            )
            if resp.status_code != 200:
                continue

            items = resp.json().get("items", [])
            for i in items:
                fn = i.get("full_name")
                if fn and fn != seed_name and fn not in seen:
                    all_items.append(i)
                    seen.add(fn)
        except:
            continue

        if len(all_items) >= limit:
            break

    return all_items[:limit]


def search_by_mention(config: Dict[str, Any], seed_full_name: str,
                      limit: int = 20, include_forks: bool = False) -> List[Dict[str, Any]]:
    """搜索 README/描述中提到 seed repo 的仓库"""
    fork_filter = "" if include_forks else " fork:false"
    q = f'"{seed_full_name}" in:readme,description{fork_filter} archived:false stars:>=10'

    headers = gh_headers(config)
    params = {
        "q": q,
        "sort": "stars",
        "order": "desc",
        "per_page": min(limit, 50),
    }

    try:
        resp = requests.get(
            f"{GITHUB_API}/search/repositories",
            headers=headers,
            params=params,
            timeout=30
        )
        if resp.status_code != 200:
            return []

        items = resp.json().get("items", [])
        return [i for i in items if i.get("full_name") != seed_full_name][:limit]
    except:
        return []


def search_by_name_pattern(config: Dict[str, Any], variants: List[str], seed_name: str,
                           limit: int = 20, include_forks: bool = False) -> List[Dict[str, Any]]:
    """通过名称模式搜索相关仓库"""
    if not variants:
        return []

    all_items = []
    seen = set()
    fork_filter = "" if include_forks else " fork:false"

    for variant in variants[:5]:  # 最多用 5 个变体
        q = f'{variant} in:name{fork_filter} archived:false stars:>=10'

        headers = gh_headers(config)
        params = {
            "q": q,
            "sort": "stars",
            "order": "desc",
            "per_page": min(limit, 30),
        }

        try:
            resp = requests.get(
                f"{GITHUB_API}/search/repositories",
                headers=headers,
                params=params,
                timeout=30
            )
            if resp.status_code != 200:
                continue

            items = resp.json().get("items", [])
            for i in items:
                fn = i.get("full_name")
                if fn and fn != seed_name and fn not in seen:
                    all_items.append(i)
                    seen.add(fn)
        except:
            continue

        if len(all_items) >= limit:
            break

    return all_items[:limit]


def calculate_related_score(candidate: RelatedCandidate) -> float:
    """计算 related 候选的评分

    评分维度：
    - provenance strength (30%): 来源策略的可信度（按最强 provenance 计分）
    - multi-provenance bonus (0-10): 多个 provenance 时的小幅加成
    - adoption (30%): stars 越高越好
    - freshness (20%): 最近更新的更好
    - topic overlap (20%): topic 重叠度
    """
    score = 0.0

    # Provenance strength (0-30) - 按最强 provenance 计分
    provenance_scores = {
        "mention_search": 30,  # 明确提到 seed
        "topic_search": 20,    # topic 匹配
        "readme_search": 15,   # README 内容相似
        "name_pattern": 10,    # 名称模式匹配
    }

    # 获取最强 provenance 的分数
    if candidate.provenance:
        strongest_prov = candidate.provenance[0]  # 已按优先级排序，第一个是最强
        score += provenance_scores.get(strongest_prov, 5)

        # 多 provenance 加成（每个额外 provenance +2，最多 +10）
        if len(candidate.provenance) > 1:
            bonus = min((len(candidate.provenance) - 1) * 2, 10)
            score += bonus
    else:
        score += 5  # 无 provenance 的基础分

    # Adoption (0-30)
    if candidate.stars >= 1000:
        score += 30
    elif candidate.stars >= 500:
        score += 25
    elif candidate.stars >= 100:
        score += 20
    elif candidate.stars >= 50:
        score += 15
    elif candidate.stars >= 10:
        score += 10

    # Freshness (0-20)
    if candidate.pushed_at:
        try:
            pushed = datetime.fromisoformat(candidate.pushed_at.replace("Z", "+00:00"))
            days_ago = (datetime.now(timezone.utc) - pushed).days
            if days_ago < 30:
                score += 20
            elif days_ago < 90:
                score += 15
            elif days_ago < 180:
                score += 10
            elif days_ago < 365:
                score += 5
        except:
            pass

    # Topic overlap (0-20) - 简化实现：只要有 topics 就给基础分
    if candidate.topics:
        score += min(len(candidate.topics) * 5, 20)

    return score


# =============================================================================
# Related 分类辅助函数
# =============================================================================

# 强信号词：表明项目可能是变体/重新实现
VARIANT_SIGNALS = [
    "fork", "variant", "alternative", "compatible", "wrapper",
    "sdk", "port", "rewrite", "reimplementation", "mirror",
    "clone", "copy", "based on", "derived from", "fork of"
]

# 弱信号词：表明项目只是引用/推荐/使用
REFERENCE_SIGNALS = [
    "awesome", "list of", "list", "resources", "examples",
    "using", "integrates with", "integrated with", "powered by",
    "built with", "made with", "curated", "collection", "directory"
]


def analyze_mention_context(description: str) -> Tuple[str, List[str]]:
    """分析 mention 上下文，判断信号强度

    Returns:
        (signal_type, matched_keywords)
        - signal_type: "variant" | "reference" | "neutral"
        - matched_keywords: 匹配到的关键词列表
    """
    if not description:
        return "neutral", []

    desc_lower = description.lower()
    matched_variant = []
    matched_reference = []

    for kw in VARIANT_SIGNALS:
        if kw in desc_lower:
            matched_variant.append(kw)

    for kw in REFERENCE_SIGNALS:
        if kw in desc_lower:
            matched_reference.append(kw)

    # 优先识别强信号
    if matched_variant:
        return "variant", matched_variant
    if matched_reference:
        return "reference", matched_reference
    return "neutral", []


def calculate_name_similarity(name1: str, name2: str) -> Tuple[float, str]:
    """计算两个 repo name 的相似度

    Args:
        name1, name2: 仓库全名或仅名称部分

    Returns:
        (similarity_score, match_type)
        - similarity_score: 0.0 - 1.0
        - match_type: "exact" | "high" | "medium" | "low"
    """
    # 提取名称部分（去掉 owner）
    def extract_name(full_name: str) -> str:
        if "/" in full_name:
            return full_name.split("/")[-1].lower()
        return full_name.lower()

    n1 = extract_name(name1)
    n2 = extract_name(name2)

    # 完全匹配
    if n1 == n2:
        return 1.0, "exact"

    # 简单 token overlap
    tokens1 = set(re.split(r'[-_\.]', n1))
    tokens2 = set(re.split(r'[-_\.]', n2))

    # 过滤掉单字符 token
    tokens1 = {t for t in tokens1 if len(t) > 1}
    tokens2 = {t for t in tokens2 if len(t) > 1}

    if not tokens1 or not tokens2:
        return 0.0, "low"

    overlap = tokens1 & tokens2
    union = tokens1 | tokens2

    if not overlap:
        return 0.0, "low"

    jaccard = len(overlap) / len(union)

    # 检查是否一个名字包含另一个
    if n1 in n2 or n2 in n1:
        return max(jaccard, 0.7), "high"

    if jaccard >= 0.5:
        return jaccard, "high"
    if jaccard >= 0.3:
        return jaccard, "medium"
    return jaccard, "low"


def classify_related(candidate: RelatedCandidate, seed_name: str = "") -> Tuple[str, str, str]:
    """分类 related 候选

    Args:
        candidate: 候选对象
        seed_name: seed repo 的 full_name（用于名称相似度计算）

    Returns:
        (classification, verification, why)

    Classification 枚举：
    - declared_variant: 明确声明的变体（需要强信号：名称高度相似 + mention + 变体关键词）
    - independent_reimplementation: 独立重新实现（topic/name 匹配但不是 fork）
    - adjacent_project: 相邻项目（一般相关性，如使用该 SDK、在 README 提到）
    """
    why_parts = []

    # 获取 provenance 集合用于检查
    prov_set = set(candidate.provenance) if candidate.provenance else set()
    strongest_prov = candidate.provenance[0] if candidate.provenance else ""

    # 辅助函数：检查是否包含某个 provenance
    def has_prov(prov: str) -> bool:
        return prov in prov_set

    # 多 provenance 说明
    def add_multi_prov_note(main_prov: str):
        if len(prov_set) > 1:
            others = [p for p in candidate.provenance if p != main_prov]
            if others:
                why_parts.append(f"also via {', '.join(others)}")

    # ===== 步骤 1：分析 mention 上下文 =====
    mention_signal, mention_keywords = analyze_mention_context(candidate.description)
    name_sim, name_match_type = calculate_name_similarity(candidate.full_name, seed_name) if seed_name else (0.0, "low")

    # ===== 步骤 2：基于多维度信号分类 =====

    # 情况 A：强信号组合 → declared_variant
    # 需要：mention_search + 名称高度相似 + description 有变体关键词
    if has_prov("mention_search") and name_match_type in ("exact", "high") and mention_signal == "variant":
        why_parts.append(f"mentions seed repo with variant signal ({', '.join(mention_keywords[:2])})")
        why_parts.append(f"name similarity ({name_match_type})")
        add_multi_prov_note("mention_search")
        if candidate.stars >= 100:
            return "declared_variant", "likely", ", ".join(why_parts)
        return "declared_variant", "weak", ", ".join(why_parts)

    # 情况 B：多 provenance + 高分 → independent_reimplementation
    if len(prov_set) >= 3 and candidate.score >= 50:
        why_parts.append(f"multiple signals ({', '.join(candidate.provenance)})")
        if candidate.stars >= 100:
            return "independent_reimplementation", "likely", ", ".join(why_parts)
        return "adjacent_project", "likely", ", ".join(why_parts)

    # 情况 C：mention_search + 名称相似（但无变体关键词）→ adjacent_project
    if has_prov("mention_search"):
        # 分析 mention 上下文
        if mention_signal == "reference":
            why_parts.append(f"mentions seed repo (reference context: {', '.join(mention_keywords[:2])})")
        else:
            why_parts.append("mentions seed repo")

        # 名称相似度加成
        if name_match_type in ("exact", "high"):
            why_parts.append(f"name similarity ({name_match_type})")
            add_multi_prov_note("mention_search")
            # 名称很相似 + 提到 → 可能是变体，但仍保守
            if candidate.stars >= 200 and mention_signal != "reference":
                return "declared_variant", "weak", ", ".join(why_parts)
            return "adjacent_project", "likely", ", ".join(why_parts)

        # 有 name_pattern provenance
        if has_prov("name_pattern"):
            why_parts.append("name pattern match")
            add_multi_prov_note("mention_search")
            if candidate.stars >= 100 and mention_signal != "reference":
                return "adjacent_project", "likely", ", ".join(why_parts)
            return "adjacent_project", "weak", ", ".join(why_parts)

        add_multi_prov_note("mention_search")
        # 默认：只是提到，归为 adjacent_project
        if mention_signal == "reference":
            return "adjacent_project", "weak", ", ".join(why_parts)
        if candidate.score >= 40:
            return "adjacent_project", "likely", ", ".join(why_parts)
        return "adjacent_project", "weak", ", ".join(why_parts)

    # 情况 D：topic_search
    if has_prov("topic_search"):
        why_parts.append("topic overlap")
        add_multi_prov_note("topic_search")
        # 名称相似度加成
        if name_match_type in ("exact", "high"):
            why_parts.append(f"name similarity ({name_match_type})")
        if candidate.score >= 60 and len(prov_set) >= 2:
            return "independent_reimplementation", "likely", ", ".join(why_parts)
        if candidate.score >= 50:
            return "adjacent_project", "likely", ", ".join(why_parts)
        return "adjacent_project", "weak", ", ".join(why_parts)

    # 情况 E：readme_search
    if has_prov("readme_search"):
        why_parts.append("readme similarity")
        add_multi_prov_note("readme_search")
        return "adjacent_project", "weak", ", ".join(why_parts)

    # 情况 F：name_pattern
    if has_prov("name_pattern"):
        why_parts.append(f"name similarity ({name_match_type})")
        add_multi_prov_note("name_pattern")
        if candidate.score >= 60 and name_match_type in ("exact", "high"):
            return "independent_reimplementation", "weak", ", ".join(why_parts)
        return "adjacent_project", "weak", ", ".join(why_parts)

    # 默认
    why_parts.append("low evidence")
    return "adjacent_project", "weak", ", ".join(why_parts)


def upsert_analysis_status(conn: sqlite3.Connection, seed: str, relation_type: str,
                            status: str, error_message: str = None,
                            candidates_count: int = 0) -> None:
    """保存分析状态

    Args:
        seed: seed repo full name
        relation_type: 关系类型 (fork, related, etc.)
        status: success | failed | partial
        error_message: 失败时的错误信息
        candidates_count: 成功时找到的候选数量
    """
    conn.execute("""
        INSERT INTO analysis_status (seed_full_name, relation_type, status, error_message, analyzed_at, candidates_count)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(seed_full_name, relation_type) DO UPDATE SET
            status=excluded.status,
            error_message=excluded.error_message,
            analyzed_at=excluded.analyzed_at,
            candidates_count=excluded.candidates_count
    """, (seed, relation_type, status, error_message, utc_iso(now_utc()), candidates_count))
    conn.commit()


def get_analysis_status(conn: sqlite3.Connection, seed: str, relation_type: str) -> Optional[Dict[str, Any]]:
    """获取最近一次分析状态

    Returns:
        {"status": str, "error_message": str, "analyzed_at": str, "candidates_count": int} or None
    """
    row = conn.execute(
        "SELECT status, error_message, analyzed_at, candidates_count FROM analysis_status WHERE seed_full_name = ? AND relation_type = ?",
        (seed, relation_type)
    ).fetchone()
    if row:
        return {
            "status": row["status"],
            "error_message": row["error_message"],
            "analyzed_at": row["analyzed_at"],
            "candidates_count": row["candidates_count"]
        }
    return None


def upsert_related_relation(conn: sqlite3.Connection, seed: str, candidate: RelatedCandidate) -> None:
    """保存 related 关系"""
    conn.execute("""
        INSERT INTO repo_relations (
            seed_full_name, target_full_name, relation_type,
            provenance_json, score, classification, verification, confidence, why_json, analyzed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(seed_full_name, target_full_name, relation_type) DO UPDATE SET
            provenance_json=excluded.provenance_json,
            score=excluded.score,
            classification=excluded.classification,
            verification=excluded.verification,
            confidence=excluded.confidence,
            why_json=excluded.why_json,
            analyzed_at=excluded.analyzed_at
    """, (
        seed, candidate.full_name, "related",
        json.dumps({
            "provenance": candidate.provenance,  # 列表形式：["topic_search", "mention_search"]
            "is_fork": candidate.is_fork,
            "stars": candidate.stars,
            "pushed_at": candidate.pushed_at,
            "language": candidate.language,
            "topics": candidate.topics
        }),
        candidate.score, candidate.classification, candidate.verification,
        candidate.score / 100.0,  # confidence = score / 100
        json.dumps({"why": candidate.why}),
        utc_iso(now_utc())
    ))
    conn.commit()


# =============================================================================
# 本地 Git 比较函数
# =============================================================================

# 临时目录用于 shallow clone
TEMP_CLONE_DIR = Path.home() / ".cache" / "gh-tracker-clones"


def ensure_clone_dir() -> Path:
    """确保克隆目录存在"""
    TEMP_CLONE_DIR.mkdir(parents=True, exist_ok=True)
    return TEMP_CLONE_DIR


def get_default_branch_via_git(full_name: str) -> str:
    """使用 git ls-remote --symref 获取默认分支，不依赖 GitHub REST API

    这样即使 GitHub API rate limit，也能正常工作。
    """
    try:
        result = subprocess.run(
            ["git", "ls-remote", "--symref", f"https://github.com/{full_name}.git", "HEAD"],
            capture_output=True,
            timeout=30
        )
        output = result.stdout.decode()

        # 解析输出: ref: refs/heads/main    HEAD
        # 或者 HEAD branch: main
        for line in output.split("\n"):
            if "HEAD branch:" in line:
                return line.split(":")[1].strip()
            elif line.startswith("ref: refs/heads/"):
                # 格式: ref: refs/heads/main    HEAD
                parts = line.split()
                if len(parts) >= 2:
                    ref = parts[0].replace("ref: ", "")
                    if ref.startswith("refs/heads/"):
                        return ref.replace("refs/heads/", "")

        # 回退：尝试常见分支名
        for branch in ["main", "master", "dev", "develop", "development"]:
            try:
                result = subprocess.run(
                    ["git", "ls-remote", f"https://github.com/{full_name}.git", f"refs/heads/{branch}"],
                    capture_output=True,
                    timeout=15
                )
                if result.returncode == 0 and result.stdout:
                    return branch
            except:
                continue

        return "main"  # 默认
    except subprocess.TimeoutExpired:
        print(f"Warning: git ls-remote timeout for {full_name}", file=sys.stderr)
        return "main"
    except Exception as e:
        print(f"Warning: git ls-remote failed for {full_name}: {e}", file=sys.stderr)
        return "main"


def shallow_clone(config: Dict[str, Any], full_name: str, branch: str = "main") -> Optional[Path]:
    """Shallow clone 一个仓库

    Args:
        full_name: 仓库全名 (owner/repo)
        branch: 分支名称

    Returns:
        克隆路径或 None（失败时）
    """
    clone_dir = ensure_clone_dir() / full_name.replace("/", "_")

    # 如果已存在，直接返回
    if clone_dir.exists():
        # 尝试 fetch 最新
        try:
            subprocess.run(
                ["git", "fetch", "--depth=1", "origin", branch],
                cwd=clone_dir,
                capture_output=True,
                timeout=60
            )
        except:
            pass
        return clone_dir

    # Shallow clone
    clone_url = f"https://github.com/{full_name}.git"
    try:
        result = subprocess.run(
            ["git", "clone", "--depth=1", "--branch", branch, clone_url, str(clone_dir)],
            capture_output=True,
            timeout=120
        )
        if result.returncode == 0:
            return clone_dir
        else:
            print(f"Warning: Failed to clone {full_name}: {result.stderr.decode()}", file=sys.stderr)
            return None
    except subprocess.TimeoutExpired:
        print(f"Warning: Clone timeout for {full_name}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Warning: Clone error for {full_name}: {e}", file=sys.stderr)
        return None


def analyze_path_bucket(filename: str) -> str:
    """分析文件路径属于哪个 bucket

    Returns:
        bucket 名称: src, tests, docs, deps, workflows, readme, other
    """
    fn_lower = filename.lower()

    # workflows
    if ".github/workflows" in fn_lower:
        return "workflows"

    # tests
    if "test" in fn_lower or fn_lower.endswith(("_test.py", ".test.js", "_test.go", ".spec.js", ".spec.ts")):
        return "tests"

    # docs
    if fn_lower.endswith((".md", ".rst", ".txt")):
        if "readme" in fn_lower:
            return "readme"
        return "docs"

    # deps
    if fn_lower in ("requirements.txt", "package.json", "cargo.toml", "go.mod",
                    "pyproject.toml", "setup.py", "gemfile", "composer.json"):
        return "deps"

    # source code
    if fn_lower.endswith((".py", ".js", ".ts", ".java", ".go", ".rs", ".c", ".cpp", ".h",
                          ".jsx", ".tsx", ".vue", ".svelte", ".swift", ".kt", ".rb")):
        return "src"

    return "other"


def compare_repos_local(config: Dict[str, Any], base: str, head: str) -> Optional[ComparisonResult]:
    """通过本地 git 比较两个仓库

    策略：
    1. 使用 git ls-remote --symref 获取默认分支（不依赖 API）
    2. Shallow clone 两个仓库
    3. 使用 git diff --stat 比较文件差异
    4. 分析文件变化的 bucket

    注意：本地比较无法获取 ahead/behind，因为不同 fork network
    """
    print(f"  [local] Comparing {base} and {head}...", file=sys.stderr)

    # 使用 git ls-remote --symref 获取默认分支（不依赖 API）
    base_branch = get_default_branch_via_git(base)
    head_branch = get_default_branch_via_git(head)

    # Shallow clone
    base_path = shallow_clone(config, base, base_branch)
    head_path = shallow_clone(config, head, head_branch)

    if not base_path or not head_path:
        print(f"Warning: Failed to clone repositories for local comparison", file=sys.stderr)
        return None

    # 使用 git diff --stat 比较
    try:
        result = subprocess.run(
            ["git", "diff", "--stat", "--no-index", str(base_path), str(head_path)],
            capture_output=True,
            timeout=60
        )

        # git diff 返回 0 表示无差异，1 表示有差异，其他值表示错误
        output = result.stdout.decode() + result.stderr.decode()

        # 解析 diff 输出
        changed_files = []
        buckets = {"src": 0, "tests": 0, "docs": 0, "deps": 0, "workflows": 0, "readme": 0, "other": 0}

        for line in output.split("\n"):
            # 匹配文件行: " path/to/file | 10 +++++-----"
            match = re.match(r"\s*(.+?)\s*\|", line)
            if match:
                filename = match.group(1).strip()
                # 去掉路径前缀
                if "/" in filename:
                    # 移除克隆目录前缀
                    parts = filename.split("/")
                    # 找到仓库名后的相对路径
                    if len(parts) > 1:
                        filename = "/".join(parts[1:])

                changed_files.append({"filename": filename, "status": "changed"})
                bucket = analyze_path_bucket(filename)
                buckets[bucket] += 1

        # 生成摘要
        if not changed_files:
            summary = "No differences found (identical at shallow level)"
        else:
            bucket_summary = ", ".join(f"{k}:{v}" for k, v in buckets.items() if v > 0 and k != "other")
            summary = f"Local diff: {len(changed_files)} files changed ({bucket_summary})"

        return ComparisonResult(
            base_full_name=base,
            head_full_name=head,
            same_network=False,  # 本地比较无法确定
            ahead_by=0,  # 本地比较无法获取
            behind_by=0,  # 本地比较无法获取
            changed_files=changed_files,
            src_changed=buckets["src"] > 0,
            tests_changed=buckets["tests"] > 0,
            docs_changed=buckets["docs"] > 0,
            deps_changed=buckets["deps"] > 0,
            workflows_changed=buckets["workflows"] > 0,
            readme_changed=buckets["readme"] > 0,
            summary=summary,
            compare_mode="local"
        )

    except subprocess.TimeoutExpired:
        print(f"Warning: Local comparison timeout", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Warning: Local comparison error: {e}", file=sys.stderr)
        return None


def cleanup_clone_cache(max_age_days: int = 7) -> None:
    """清理过期的克隆缓存"""
    if not TEMP_CLONE_DIR.exists():
        return

    now = datetime.now()
    for item in TEMP_CLONE_DIR.iterdir():
        if item.is_dir():
            # 检查目录修改时间
            mtime = datetime.fromtimestamp(item.stat().st_mtime)
            if (now - mtime).days > max_age_days:
                try:
                    subprocess.run(["rm", "-rf", str(item)], timeout=30)
                except:
                    pass


# =============================================================================
# 旧版搜索函数（保留用于 hot 命令）
# =============================================================================

def build_search_query(terms: List[str], min_stars: int, created_since: str, sort_mode: str,
                       pushed_since: Optional[str] = None) -> str:
    """构建搜索查询（旧版，用于 hot/discover 命令）"""
    term_expr = " OR ".join(f'"{t}"' if " " in t else t for t in terms)
    q = f"({term_expr}) stars:>={min_stars} fork:false archived:false created:>={created_since}"
    if pushed_since:
        q += f" pushed:>={pushed_since}"
    return q


def search_repositories(config: Dict[str, Any], conn: sqlite3.Connection, *, query_tag: str,
                        query_text: str, min_stars: int, sort_mode: str,
                        use_cache: bool = True, max_items: int = 20) -> Result:
    state = get_query_state(conn, query_tag)
    if use_cache and state and query_cache_valid(state, int(config.get("cache_hours", 12))) and state["cached_json"]:
        return Result(query_tag, query_text, min_stars, json.loads(state["cached_json"]), "cache")

    headers = gh_headers(config)
    if state and state["etag"]:
        headers["If-None-Match"] = state["etag"]

    params = {
        "q": query_text,
        "sort": sort_mode,
        "order": "desc",
        "per_page": min(max_items, 100),
        "page": 1,
    }
    resp = requests.get(f"{GITHUB_API}/search/repositories", headers=headers, params=params, timeout=30)

    if resp.status_code == 304 and state and state["cached_json"]:
        items = json.loads(state["cached_json"])
        set_query_state(conn, query_tag, query_text, min_stars, utc_iso(now_utc()), state["etag"], items)
        return Result(query_tag, query_text, min_stars, items, "not-modified")

    if resp.status_code in (403, 429):
        msg = resp.text
        raise SystemExit(f"GitHub API rate limited: {msg}")
    resp.raise_for_status()
    payload = resp.json()
    items = payload.get("items", [])[:max_items]
    etag = resp.headers.get("ETag", "")
    set_query_state(conn, query_tag, query_text, min_stars, utc_iso(now_utc()), etag, items)
    return Result(query_tag, query_text, min_stars, items, "fresh")


def upsert_repo(conn: sqlite3.Connection, item: Dict[str, Any], query_tag: str) -> str:
    repo_id = item["id"]
    full_name = item["full_name"]
    existing = conn.execute("SELECT tracker_status, local_path, first_seen_at FROM repos WHERE repo_id = ? OR full_name = ?",
                            (repo_id, full_name)).fetchone()
    now = date_only(utc_iso(now_utc()))
    local_path = existing["local_path"] if existing else None
    if local_path:
        status = "LOCAL"
    elif existing:
        status = "SEEN"
    else:
        status = "NEW"
    first_seen = existing["first_seen_at"] if existing and existing["first_seen_at"] else now
    topics = item.get("topics", [])
    license_name = (item.get("license") or {}).get("spdx_id") if item.get("license") else None
    conn.execute(
        """
        INSERT INTO repos(
          repo_id, full_name, title, description, html_url, clone_url, language, stars, forks,
          created_at, updated_at, pushed_at, topics_json, license, first_seen_at, last_seen_at,
          tracker_status, local_path, obsidian_path
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(repo_id) DO UPDATE SET
          full_name=excluded.full_name,
          title=excluded.title,
          description=excluded.description,
          html_url=excluded.html_url,
          clone_url=excluded.clone_url,
          language=excluded.language,
          stars=excluded.stars,
          forks=excluded.forks,
          created_at=excluded.created_at,
          updated_at=excluded.updated_at,
          pushed_at=excluded.pushed_at,
          topics_json=excluded.topics_json,
          license=excluded.license,
          last_seen_at=excluded.last_seen_at,
          tracker_status=CASE
              WHEN repos.local_path IS NOT NULL AND repos.local_path != '' THEN 'LOCAL'
              WHEN repos.repo_id IS NOT NULL THEN 'SEEN'
              ELSE excluded.tracker_status
          END
        """,
        (
            repo_id,
            full_name,
            full_name.split("/")[-1],
            item.get("description") or "",
            item.get("html_url") or "",
            item.get("clone_url") or "",
            item.get("language") or "",
            item.get("stargazers_count") or 0,
            item.get("forks_count") or 0,
            item.get("created_at") or "",
            item.get("updated_at") or "",
            item.get("pushed_at") or "",
            json.dumps(topics, ensure_ascii=False),
            license_name or "",
            first_seen,
            now,
            status,
            local_path or "",
            "",
        ),
    )
    conn.execute("UPDATE repos SET tracker_status = 'LOCAL' WHERE full_name = ? AND local_path IS NOT NULL AND local_path != ''", (full_name,))
    conn.commit()
    row = conn.execute("SELECT tracker_status FROM repos WHERE full_name = ?", (full_name,)).fetchone()
    return row["tracker_status"]


def repo_rows_for_items(conn: sqlite3.Connection, items: List[Dict[str, Any]]) -> List[sqlite3.Row]:
    rows = []
    for item in items:
        row = conn.execute("SELECT * FROM repos WHERE repo_id = ? OR full_name = ?", (item["id"], item["full_name"])).fetchone()
        if row:
            rows.append(row)
    return rows


def process_result(conn: sqlite3.Connection, result: Result) -> List[sqlite3.Row]:
    for item in result.items:
        upsert_repo(conn, item, result.query_tag)
    return repo_rows_for_items(conn, result.items)


def fetch_repo(config: Dict[str, Any], full_name: str) -> Dict[str, Any]:
    resp = requests.get(f"{GITHUB_API}/repos/{full_name}", headers=gh_headers(config), timeout=30)
    if resp.status_code == 404:
        raise SystemExit(f"Repository not found: {full_name}")
    if resp.status_code in (403, 429):
        raise SystemExit(f"GitHub API rate limited: {resp.text}")
    resp.raise_for_status()
    return resp.json()


def fetch_repo_readme(config: Dict[str, Any], full_name: str) -> Tuple[str, str]:
    """获取仓库 README 内容

    Returns:
        (readme_sha, readme_excerpt) - SHA 和摘要（前 500 字符）
    """
    try:
        # 获取 README 的 metadata
        resp = requests.get(
            f"{GITHUB_API}/repos/{full_name}/readme",
            headers=gh_headers(config, {"Accept": "application/vnd.github.raw"}),
            timeout=30
        )
        if resp.status_code == 404:
            return "", ""
        if resp.status_code in (403, 429):
            print(f"Warning: Rate limited while fetching README for {full_name}", file=sys.stderr)
            return "", ""
        resp.raise_for_status()

        # 获取内容
        content = resp.text
        # 获取 SHA（需要再次调用 API 获取 metadata）
        meta_resp = requests.get(
            f"{GITHUB_API}/repos/{full_name}/readme",
            headers=gh_headers(config),
            timeout=30
        )
        sha = ""
        if meta_resp.status_code == 200:
            sha = meta_resp.json().get("sha", "")

        # 截取摘要
        excerpt = content[:500] if content else ""
        return sha, excerpt
    except Exception as e:
        print(f"Warning: Failed to fetch README for {full_name}: {e}", file=sys.stderr)
        return "", ""


def list_forks(config: Dict[str, Any], full_name: str, limit: int = 30, sort: str = "score") -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """列出仓库的所有 fork

    Args:
        full_name: 仓库全名 (owner/repo)
        limit: 最大返回数量
        sort: 排序方式 (score|stars|recent)

    Returns:
        (Fork 列表, 错误信息或None)
        - 成功: (forks, None)
        - 失败: ([], error_message)
        - 无fork: ([], None)
    """
    # GitHub API 排序选项: newest, oldest, stargazers
    # 我们先获取所有 fork，然后自己排序
    all_forks = []
    page = 1
    per_page = 100  # GitHub API 最大值
    error = None

    while len(all_forks) < limit:
        resp = requests.get(
            f"{GITHUB_API}/repos/{full_name}/forks",
            headers=gh_headers(config),
            params={"per_page": per_page, "page": page},
            timeout=30
        )
        if resp.status_code == 404:
            error = "repository not found"
            print(f"Repository not found: {full_name}", file=sys.stderr)
            break
        if resp.status_code in (403, 429):
            error = "rate limited"
            print(f"Warning: Rate limited while fetching forks for {full_name}", file=sys.stderr)
            break
        if resp.status_code >= 500:
            error = f"GitHub API error ({resp.status_code})"
            print(f"Warning: GitHub API error {resp.status_code} while fetching forks for {full_name}", file=sys.stderr)
            break
        try:
            resp.raise_for_status()
        except Exception as e:
            error = f"API request failed: {e}"
            print(f"Warning: Failed to fetch forks for {full_name}: {e}", file=sys.stderr)
            break

        forks = resp.json()
        if not forks:
            break
        all_forks.extend(forks)
        if len(forks) < per_page:
            break
        page += 1

    # 排序
    if all_forks:
        if sort == "stars":
            all_forks.sort(key=lambda x: x.get("stargazers_count", 0), reverse=True)
        elif sort == "recent":
            all_forks.sort(key=lambda x: x.get("pushed_at", "") or "", reverse=True)
        else:  # score - 默认按 stars + recency 组合
            def score_fork(f: Dict) -> float:
                stars = f.get("stargazers_count", 0)
                pushed = f.get("pushed_at", "")
                if pushed:
                    try:
                        pushed_date = datetime.fromisoformat(pushed.replace("Z", "+00:00"))
                        days_ago = (datetime.now(timezone.utc) - pushed_date).days
                        freshness = max(0, 365 - days_ago) / 365 * 20  # 最多 20 分
                    except:
                        freshness = 0
                else:
                    freshness = 0
                return stars + freshness
            all_forks.sort(key=score_fork, reverse=True)

    return all_forks[:limit], error


def compare_repos_api(config: Dict[str, Any], base: str, head: str) -> Optional[ComparisonResult]:
    """通过 GitHub API 比较两个仓库

    Args:
        base: 基准仓库 (owner/repo)
        head: 目标仓库 (owner/repo)

    Returns:
        ComparisonResult 或 None（如果 API 不可用）

    same_network 判定逻辑：
    1. head 是 fork，且 head.parent == base（直接 fork）
    2. head 是 fork，且 head.source == base.source（同源 fork network）
    3. base 是 fork，且 base.source == head.source（同源 fork network）
    4. head 是 fork，且 head.source == base（base 是 fork network 的源头）
    """
    # 首先获取两个仓库的信息
    try:
        base_repo = fetch_repo(config, base)
        head_repo = fetch_repo(config, head)
    except SystemExit:
        return None

    base_branch = base_repo.get("default_branch", "main")
    head_branch = head_repo.get("default_branch", "main")

    # 检查是否在同一个 fork network
    # 判定逻辑（按优先级）：
    # 1. head 是 fork，且 head.parent == base（直接 fork）
    # 2. head 是 fork，且 head.source == base（base 是 fork network 的源头）
    # 3. 两者都有相同的 source（同源 fork network）
    same_network = False
    compare_base = base  # 实际用于比较的 base repo
    compare_base_branch = base_branch  # 与 compare_base 对齐的分支

    head_is_fork = head_repo.get("fork", False)
    base_is_fork = base_repo.get("fork", False)
    head_parent = (head_repo.get("parent") or {}).get("full_name")
    head_source = (head_repo.get("source") or {}).get("full_name")
    base_source = (base_repo.get("source") or {}).get("full_name")

    if head_is_fork:
        # 情况 1：head 是 base 的直接 fork
        if head_parent == base:
            same_network = True
        # 情况 2：base 是 head 所在 fork network 的源头
        elif head_source == base:
            same_network = True
        # 情况 3：两者同源（同一个 source）
        elif head_source and base_source and head_source == base_source:
            same_network = True
            # 使用共同的 source 作为比较基准
            compare_base = head_source
            # 使用 source repo 的默认分支（可能与 base fork 不同）
            compare_base_branch = (head_repo.get("source") or {}).get("default_branch", base_branch)
        # 情况 4：base 不是 fork，但 head 的 source 是 base（base 是源头）
        elif not base_is_fork and head_source == base:
            same_network = True
    elif base_is_fork and head_source and base_source and head_source == base_source:
        # base 是 fork，head 不是 fork 但有相同 source
        same_network = True
        compare_base = head_source
        # 使用 source repo 的默认分支
        compare_base_branch = (base_repo.get("source") or {}).get("default_branch", base_branch)

    # 尝试使用 GitHub compare API
    if same_network:
        # 格式: base...head (其中 head 是 owner:branch)
        # 注意：使用 compare_base_branch 而非 base_branch，确保与 compare_base 对齐
        compare_url = f"{GITHUB_API}/repos/{compare_base}/compare/{compare_base_branch}...{head.split('/')[0]}:{head_branch}"
        try:
            resp = requests.get(compare_url, headers=gh_headers(config), timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                return _parse_compare_response(base, head, data, "api", same_network)
            # 404 表示无法比较（可能分支不存在或其他原因）
            if resp.status_code == 404:
                print(f"Warning: Compare API returned 404 for {compare_base}...{head}", file=sys.stderr)
        except Exception as e:
            print(f"Warning: Compare API failed: {e}", file=sys.stderr)

    # 对于不同 network 或 API 失败的情况，返回基本结果
    return ComparisonResult(
        base_full_name=base,
        head_full_name=head,
        same_network=same_network,
        ahead_by=0,
        behind_by=0,
        changed_files=[],
        src_changed=False,
        tests_changed=False,
        docs_changed=False,
        deps_changed=False,
        workflows_changed=False,
        readme_changed=False,
        summary="Cannot compare: repositories are not in the same fork network" if not same_network else "Compare API unavailable",
        compare_mode="api"
    )


def _parse_compare_response(base: str, head: str, data: Dict, mode: str, same_network: bool) -> ComparisonResult:
    """解析 GitHub compare API 响应"""
    ahead_by = data.get("ahead_by", 0)
    behind_by = data.get("behind_by", 0)

    # 分析文件变化
    files = data.get("files", [])
    changed_files = [{"filename": f.get("filename", ""), "status": f.get("status", "")} for f in files]

    # 分类文件变化
    src_changed = any(
        f.get("filename", "").endswith((".py", ".js", ".ts", ".java", ".go", ".rs", ".c", ".cpp", ".h"))
        for f in files
    )
    tests_changed = any(
        "test" in f.get("filename", "").lower() or f.get("filename", "").endswith(("_test.py", ".test.js", "_test.go"))
        for f in files
    )
    docs_changed = any(
        f.get("filename", "").endswith((".md", ".rst", ".txt")) and "README" not in f.get("filename", "").upper()
        for f in files
    )
    deps_changed = any(
        f.get("filename", "") in ("requirements.txt", "package.json", "Cargo.toml", "go.mod", "pyproject.toml")
        for f in files
    )
    workflows_changed = any(
        ".github/workflows" in f.get("filename", "")
        for f in files
    )
    readme_changed = any(
        "README" in f.get("filename", "").upper()
        for f in files
    )

    # 生成摘要
    summary_parts = []
    if ahead_by == 0:
        summary_parts.append("no divergence")
    else:
        summary_parts.append(f"+{ahead_by} commits")
    if behind_by > 0:
        summary_parts.append(f"-{behind_by} commits behind")
    if src_changed:
        summary_parts.append("src")
    if deps_changed:
        summary_parts.append("deps")
    if readme_changed:
        summary_parts.append("readme")
    if tests_changed:
        summary_parts.append("tests")

    summary = ", ".join(summary_parts) if summary_parts else "identical"

    return ComparisonResult(
        base_full_name=base,
        head_full_name=head,
        same_network=same_network,
        ahead_by=ahead_by,
        behind_by=behind_by,
        changed_files=changed_files,
        src_changed=src_changed,
        tests_changed=tests_changed,
        docs_changed=docs_changed,
        deps_changed=deps_changed,
        workflows_changed=workflows_changed,
        readme_changed=readme_changed,
        summary=summary,
        compare_mode=mode
    )


def normalize_note_name(full_name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", full_name) + ".md"


def obsidian_status(tracker_status: str) -> str:
    return "adopted" if tracker_status == "LOCAL" else "to-review"


def build_obsidian_markdown(row: sqlite3.Row, query_tag: str = "github") -> str:
    title = row["title"] or row["full_name"].split("/")[-1]
    tags = []
    if query_tag and query_tag not in ("hot-week", "hot-month", "list"):
        tags.append(query_tag)
    if row["language"]:
        tags.append(slugify(row["language"]))
    if not tags:
        tags = ["github"]
    fm = {
        "type": "github",
        "title": title,
        "date": date_only(utc_iso(now_utc())),
        "tags": tags,
        "status": obsidian_status(row["tracker_status"]),
        "relevance": "high",
        "github_url": row["html_url"] or "",
        "related_project": "",
        "stars": row["stars"] or 0,
        "language": row["language"] or "",
        "last_updated": date_only(row["updated_at"]),
        "tracker_status": row["tracker_status"],
        "first_seen": row["first_seen_at"] or "",
        "local_path": row["local_path"] or "",
    }
    frontmatter = "---\n" + "\n".join([
        f'type: {fm["type"]}',
        f'title: "{fm["title"].replace(chr(34), chr(39))}"',
        f'date: {fm["date"]}',
        f'tags: [{", ".join(tags)}]',
        f'status: {fm["status"]}',
        f'relevance: {fm["relevance"]}',
        f'github_url: {fm["github_url"]}',
        f'related_project: "{fm["related_project"]}"',
        f'stars: {fm["stars"]}',
        f'language: {fm["language"]}',
        f'last_updated: {fm["last_updated"]}',
        f'tracker_status: {fm["tracker_status"]}',
        f'first_seen: {fm["first_seen"]}',
        f'local_path: "{fm["local_path"]}"',
    ]) + "\n---\n"
    body = f"""
# {title}

{row['description'] or ''}

## 基本信息

| 字段 | 值 |
|------|-----|
| Stars | {row['stars'] or 0} |
| Language | {row['language'] or ''} |
| Created | {date_only(row['created_at'])} |
| Updated | {date_only(row['updated_at'])} |

## 描述

{row['description'] or ''}

## 链接

- GitHub: {row['html_url'] or ''}
- Clone: {row['clone_url'] or ''}
""".strip()
    return frontmatter + "\n" + body + "\n"


def rows_to_json(rows: List[sqlite3.Row]) -> str:
    data = [dict(r) for r in rows]
    return json.dumps(data, ensure_ascii=False, indent=2)


@dataclass
class RepoViewModel:
    """统一的仓库视图模型"""
    full_name: str
    stars: int
    language: Optional[str]
    status: str              # NEW / SEEN / LOCAL
    description: str
    topics: List[str]
    forks: int
    pushed_at: Optional[str]
    html_url: str
    local_path: Optional[str] = None
    created_at: Optional[str] = None
    first_seen: Optional[str] = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "RepoViewModel":
        """从数据库行创建视图模型"""
        topics = []
        if row["topics_json"]:
            try:
                topics = json.loads(row["topics_json"])
            except json.JSONDecodeError:
                pass
        return cls(
            full_name=row["full_name"] or "",
            stars=row["stars"] or 0,
            language=row["language"],
            status=row["tracker_status"] or "NEW",
            description=row["description"] or "",
            topics=topics,
            forks=row["forks"] or 0,
            pushed_at=row["pushed_at"],
            html_url=row["html_url"] or "",
            local_path=row["local_path"],
            created_at=row["created_at"],
            first_seen=row["first_seen_at"],
        )


def format_stars(stars: int) -> str:
    """格式化 stars 数量"""
    if stars >= 1000:
        return f"{stars / 1000:.1f}k"
    return str(stars)


def format_time_ago(date_str: Optional[str]) -> str:
    """格式化时间为 'X days ago'"""
    if not date_str:
        return ""
    try:
        dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - dt
        days = delta.days
        if days == 0:
            return "today"
        elif days == 1:
            return "1d ago"
        elif days < 7:
            return f"{days}d ago"
        elif days < 30:
            return f"{days // 7}w ago"
        elif days < 365:
            return f"{days // 30}mo ago"
        else:
            return f"{days // 365}y ago"
    except (ValueError, TypeError):
        return date_str[:10] if date_str else ""


def print_terminal(rows: List[sqlite3.Row], verbose: bool = False, fields: Optional[str] = None) -> None:
    """打印终端输出

    Args:
        rows: 数据库行
        verbose: 是否显示详细信息
        fields: 自定义字段列表（逗号分隔）
    """
    if not rows:
        print("No results.")
        return

    # 自定义字段模式
    if fields:
        field_list = [f.strip().lower() for f in fields.split(",")]
        for r in rows:
            vm = RepoViewModel.from_row(r)
            parts = []
            for f in field_list:
                if f in ("full_name", "name", "repo"):
                    parts.append(vm.full_name)
                elif f in ("stars", "star"):
                    parts.append(f"★{format_stars(vm.stars)}")
                elif f in ("language", "lang"):
                    parts.append(vm.language or "")
                elif f in ("topics", "tags"):
                    if vm.topics:
                        parts.append(f"[{', '.join(vm.topics[:5])}]")
                elif f in ("description", "desc"):
                    parts.append(vm.description[:80])
                elif f in ("status",):
                    parts.append(f"[{vm.status}]")
                elif f in ("url", "link"):
                    parts.append(vm.html_url)
                elif f in ("updated", "pushed"):
                    parts.append(format_time_ago(vm.pushed_at))
            print("  ".join(parts))
        return

    # Verbose 模式
    if verbose:
        for r in rows:
            vm = RepoViewModel.from_row(r)
            # 第一行：基本信息
            print(f"{vm.full_name}  ★{format_stars(vm.stars)}  forks {vm.forks}  lang {vm.language or 'N/A'}  updated {date_only(vm.pushed_at or '')}")
            # 第二行：topics
            if vm.topics:
                print(f"topics: {', '.join(vm.topics[:6])}")
            # 第三行：描述
            if vm.description:
                print(f"desc: {vm.description}")
            # 额外信息
            if vm.local_path:
                print(f"local: {vm.local_path}")
            print()
        return

    # 默认紧凑模式
    print(f"{'STATUS':<7}  {'FULL_NAME':<40} {'STARS':>7}  {'LANG':<12}  UPDATED")
    print("-" * 88)
    for r in rows:
        full_name = (r["full_name"] or "")[:40]
        lang = (r["language"] or "")[:12]
        print(f"{r['tracker_status']:<7}  {full_name:<40} {r['stars'] or 0:>7}  {lang:<12}  {date_only(r['updated_at'])}")
        desc = (r["description"] or "").replace("\n", " ")
        if desc:
            print(f"         {desc[:100]}")
        if r["local_path"]:
            print(f"         local: {r['local_path']}")


def emit_output(rows: List[sqlite3.Row], mode: str, query_tag: str, verbose: bool = False, fields: Optional[str] = None) -> None:
    """输出结果

    Args:
        rows: 数据库行
        mode: 输出模式 (json/obsidian/terminal)
        query_tag: 查询标签
        verbose: 是否显示详细信息
        fields: 自定义字段
    """
    if mode == "json":
        print(rows_to_json(rows))
        return
    if mode == "obsidian":
        notes = [build_obsidian_markdown(r, query_tag=query_tag) for r in rows]
        print("\n%% gh-tracker-note-separator %%\n".join(notes))
        return
    print_terminal(rows, verbose=verbose, fields=fields)


def choose_mode(args: argparse.Namespace) -> Tuple[str, bool, Optional[str]]:
    """解析输出模式

    Returns:
        (mode, verbose, fields)
    """
    if getattr(args, 'json', False):
        return "json", False, None
    if getattr(args, 'obsidian', False):
        return "obsidian", False, None
    verbose = getattr(args, 'verbose', False)
    fields = getattr(args, 'fields', None)
    return "terminal", verbose, fields


def run_hot(args: argparse.Namespace, config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    days = 7 if args.period == "week" else 30
    created_since = date_only(utc_iso(now_utc() - timedelta(days=days)))
    tag = f"hot-{args.period}"
    min_stars = int(config.get("default_min_stars", 200))

    # 解析 --updated-within 参数，默认 1 周
    pushed_since = parse_updated_within(args.updated_within)

    query = f"stars:>={min_stars} fork:false archived:false created:>={created_since}"
    if pushed_since:
        query += f" pushed:>={pushed_since}"

    result = search_repositories(config, conn, query_tag=tag, query_text=query, min_stars=min_stars,
                                 sort_mode="stars", max_items=20)
    if len(result.items) < 10 and min_stars > int(config.get("fallback_min_stars", 50)):
        min_stars = int(config.get("fallback_min_stars", 50))
        query = f"stars:>={min_stars} fork:false archived:false created:>={created_since}"
        if pushed_since:
            query += f" pushed:>={pushed_since}"
        result = search_repositories(config, conn, query_tag=tag, query_text=query, min_stars=min_stars,
                                     sort_mode="stars", use_cache=False, max_items=20)
    rows = process_result(conn, result)
    mode, verbose, fields = choose_mode(args)
    emit_output(rows, mode, tag, verbose=verbose, fields=fields)


def run_search(args: argparse.Namespace, config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    """执行搜索命令（使用新的多轮查询策略）"""
    query_tag, _ = resolve_search_terms(config, args.query)

    # 解析参数
    min_stars = args.min_stars
    pushed_days = None
    if args.updated_within:
        pushed_since = parse_updated_within(args.updated_within)
        if pushed_since:
            # 计算天数
            pushed_date = datetime.strptime(pushed_since, "%Y-%m-%d")
            pushed_days = (datetime.now() - pushed_date).days

    # 使用新的多轮搜索
    search_result = run_search_with_fallback(
        config=config,
        conn=conn,
        raw_query=args.query,
        target_results=20,
        min_stars=min_stars,
        pushed_days=pushed_days,
    )

    # 如果有 --explain 参数，显示调试信息
    if getattr(args, 'explain', False):
        print("\n[Search Debug]")
        for info in search_result.debug_info:
            print(info)
        print(f"\nFinal: {len(search_result.items)} results from plan '{search_result.plan_name}'")
        if search_result.exhausted:
            print("(All fallback steps exhausted)")
        print()

    # 保存结果到数据库
    for item in search_result.items:
        upsert_repo(conn, item, query_tag)

    # 获取数据库行并输出
    rows = repo_rows_for_items(conn, search_result.items)
    mode, verbose, fields = choose_mode(args)
    emit_output(rows, mode, query_tag, verbose=verbose, fields=fields)


def ensure_repo_row(conn: sqlite3.Connection, item: Dict[str, Any], full_name: str) -> sqlite3.Row:
    if "id" not in item:
        item = {
            "id": item["id"],
            "full_name": full_name,
            "description": item.get("description"),
            "html_url": item.get("html_url"),
            "clone_url": item.get("clone_url"),
            "language": item.get("language"),
            "stargazers_count": item.get("stargazers_count"),
            "forks_count": item.get("forks_count"),
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
            "pushed_at": item.get("pushed_at"),
            "topics": item.get("topics") or [],
            "license": item.get("license"),
        }
    upsert_repo(conn, item, "clone")
    return conn.execute("SELECT * FROM repos WHERE full_name = ?", (full_name,)).fetchone()


def run_clone(args: argparse.Namespace, config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    full_name = args.full_name.strip()
    row = conn.execute("SELECT * FROM repos WHERE full_name = ?", (full_name,)).fetchone()
    if row and row["local_path"] and Path(row["local_path"]).exists():
        print(row["local_path"])
        return

    if not row:
        item = fetch_repo(config, full_name)
        row = ensure_repo_row(conn, item, full_name)

    owner, repo = full_name.split("/", 1)
    target = Path(config["base_dir"]).expanduser() / f"{owner}__{repo}"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and (target / ".git").exists():
        conn.execute("UPDATE repos SET local_path = ?, tracker_status = 'LOCAL' WHERE full_name = ?", (str(target), full_name))
        conn.commit()
        print(str(target))
        return

    clone_url = row["clone_url"] or f"https://github.com/{full_name}.git"
    subprocess.run(["git", "clone", "--depth", "1", clone_url, str(target)], check=True)
    conn.execute("UPDATE repos SET local_path = ?, tracker_status = 'LOCAL' WHERE full_name = ?", (str(target), full_name))
    conn.commit()
    print(str(target))


def run_list(args: argparse.Namespace, conn: sqlite3.Connection) -> None:
    """执行 list 命令

    支持三种视图：
    1. 默认：列出 repos 表中的仓库
    2. --relations：列出 repo_relations 表中的关系
    3. --comparisons：列出 repo_comparisons 表中的比较结果
    """
    # 检查是否要查看关系
    if getattr(args, 'relations', False):
        run_list_relations(args, conn)
        return

    # 检查是否要查看比较结果
    if getattr(args, 'comparisons', False):
        run_list_comparisons(args, conn)
        return

    # 默认：列出仓库
    sql = "SELECT * FROM repos"
    params: Tuple[Any, ...] = ()
    if args.status:
        sql += " WHERE tracker_status = ?"
        params = (args.status,)
    sql += " ORDER BY last_seen_at DESC, stars DESC"
    rows = conn.execute(sql, params).fetchall()
    mode, verbose, fields = choose_mode(args)
    emit_output(rows, mode, "list", verbose=verbose, fields=fields)


def run_list_relations(args: argparse.Namespace, conn: sqlite3.Connection) -> None:
    """列出 repo_relations 表中的关系"""
    sql = "SELECT * FROM repo_relations WHERE 1=1"
    params: List[Any] = []

    # 过滤 seed
    if getattr(args, 'seed', None):
        sql += " AND seed_full_name = ?"
        params.append(args.seed)

    # 过滤 relation_type
    if getattr(args, 'relation_type', None):
        sql += " AND relation_type = ?"
        params.append(args.relation_type)

    # 过滤 verified
    if getattr(args, 'verified_only', False):
        sql += " AND verification = 'verified'"

    # 过滤 score
    if getattr(args, 'score_min', None):
        sql += " AND score >= ?"
        params.append(args.score_min)

    sql += " ORDER BY score DESC, analyzed_at DESC"

    if getattr(args, 'seed', None):
        sql += f" LIMIT {getattr(args, 'limit', 100)}"
    else:
        sql += " LIMIT 100"

    rows = conn.execute(sql, params).fetchall()

    # 检查是否有 stale 数据（仅当指定 seed 时）
    analysis_warning = None
    if getattr(args, 'seed', None) and getattr(args, 'relation_type', None):
        status = get_analysis_status(conn, args.seed, args.relation_type)
        if status and status["status"] == "failed":
            analysis_warning = {
                "status": "stale",
                "reason": f"Last {args.relation_type} analysis failed",
                "error": status["error_message"],
                "analyzed_at": status["analyzed_at"]
            }
            print(f"Warning: Last {args.relation_type} analysis for {args.seed} failed: {status['error_message']}", file=sys.stderr)

    if getattr(args, 'json', False):
        output = {
            "view": "relations",
            "count": len(rows),
            "relations": [
                {
                    "seed": r["seed_full_name"],
                    "target": r["target_full_name"],
                    "relation_type": r["relation_type"],
                    "score": r["score"],
                    "classification": r["classification"],
                    "verification": r["verification"],
                    "analyzed_at": r["analyzed_at"]
                }
                for r in rows
            ]
        }
        if analysis_warning:
            output["warning"] = analysis_warning
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        if analysis_warning:
            print(f"\n⚠️  STALE DATA WARNING: {analysis_warning['reason']}")
            print(f"   Error: {analysis_warning['error']}")
            print(f"   Time: {analysis_warning['analyzed_at']}\n")
        print(f"\nRepo Relations ({len(rows)} total)")
        print("-" * 130)
        print(f"{'SEED':<35} {'TARGET':<35} {'TYPE':<8} {'SCORE':>6} {'CLASS':<25} {'VERIF':<8}")
        print("-" * 130)
        for r in rows:
            seed = (r["seed_full_name"] or "")[:35]
            target = (r["target_full_name"] or "")[:35]
            print(f"{seed:<35} {target:<35} {r['relation_type']:<8} {r['score'] or 0:>6.0f} {r['classification']:<25} {r['verification']:<8}")


def run_list_comparisons(args: argparse.Namespace, conn: sqlite3.Connection) -> None:
    """列出 repo_comparisons 表中的比较结果"""
    sql = "SELECT * FROM repo_comparisons ORDER BY compared_at DESC LIMIT 100"
    rows = conn.execute(sql).fetchall()

    if getattr(args, 'json', False):
        output = {
            "view": "comparisons",
            "count": len(rows),
            "comparisons": [
                {
                    "base": r["base_full_name"],
                    "head": r["head_full_name"],
                    "mode": r["compare_mode"],
                    "same_network": bool(r["same_network"]),
                    "ahead_by": r["ahead_by"],
                    "behind_by": r["behind_by"],
                    "changed_files": r["changed_files"],
                    "compared_at": r["compared_at"]
                }
                for r in rows
            ]
        }
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        print(f"\nRepo Comparisons ({len(rows)} total)")
        print("-" * 120)
        print(f"{'BASE':<35} {'HEAD':<35} {'MODE':<6} {'SAME':<5} {'AHEAD':>6} {'FILES':>6} {'AT'}")
        print("-" * 120)
        for r in rows:
            base = (r["base_full_name"] or "")[:35]
            head = (r["head_full_name"] or "")[:35]
            same = "Y" if r["same_network"] else "N"
            compared = (r["compared_at"] or "")[:10]
            print(f"{base:<35} {head:<35} {r['compare_mode']:<6} {same:<5} {r['ahead_by'] or 0:>6} {r['changed_files'] or 0:>6} {compared}")


def iso_week_filename(today: date) -> str:
    iso_year, iso_week, _ = today.isocalendar()
    return f"GitHub周报_{iso_year}-W{iso_week:02d}.md"


def run_report_weekly(config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    today = date.today()
    iso_year, iso_week, iso_weekday = today.isocalendar()
    monday = today - timedelta(days=iso_weekday - 1)
    sunday = monday + timedelta(days=6)

    rows = conn.execute(
        "SELECT * FROM repos WHERE first_seen_at >= ? AND first_seen_at <= ? ORDER BY first_seen_at ASC, stars DESC",
        (monday.isoformat(), sunday.isoformat()),
    ).fetchall()

    grouped: Dict[str, List[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(row["first_seen_at"], []).append(row)

    lines = [
        f"# GitHub 周报 {iso_year}-W{iso_week:02d}",
        "",
        f"- 周期: {monday.isoformat()} ~ {sunday.isoformat()}",
        f"- 项目总数: {len(rows)}",
        "",
    ]
    for d in sorted(grouped.keys()):
        lines.append(f"## {d}")
        lines.append("")
        for r in grouped[d]:
            lines.append(f"- **{r['full_name']}** | ★ {r['stars'] or 0} | {r['language'] or ''} | {r['tracker_status']}")
            if r["description"]:
                lines.append(f"  - {r['description']}")
            if r["html_url"]:
                lines.append(f"  - {r['html_url']}")
        lines.append("")

    report_dir = Path(config.get("obsidian_vault", "")).expanduser() / "System_Files" / "gh-tracker"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / iso_week_filename(today)
    report_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")

    for d, items in grouped.items():
        counts = {"NEW": 0, "SEEN": 0, "LOCAL": 0}
        for r in items:
            counts[r["tracker_status"]] = counts.get(r["tracker_status"], 0) + 1
        conn.execute(
            """
            INSERT INTO daily_reports(date, new_count, seen_count, local_count, report_path)
            VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
              new_count=excluded.new_count,
              seen_count=excluded.seen_count,
              local_count=excluded.local_count,
              report_path=excluded.report_path
            """,
            (d, counts.get("NEW", 0), counts.get("SEEN", 0), counts.get("LOCAL", 0), str(report_path)),
        )
    conn.commit()
    print(str(report_path))


def run_report_relations(args: argparse.Namespace, conn: sqlite3.Connection) -> None:
    """生成关系分析报告

    支持按 seed、relation_type、verification、score 过滤
    """
    sql = "SELECT * FROM repo_relations WHERE 1=1"
    params: List[Any] = []

    # 过滤 seed
    if getattr(args, 'seed', None):
        sql += " AND seed_full_name = ?"
        params.append(args.seed)

    # 过滤 relation_type
    if getattr(args, 'relation_type', None):
        sql += " AND relation_type = ?"
        params.append(args.relation_type)

    # 过滤 verified
    if getattr(args, 'verified_only', False):
        sql += " AND verification = 'verified'"

    # 过滤 score
    if getattr(args, 'score_min', None):
        sql += " AND score >= ?"
        params.append(args.score_min)

    sql += " ORDER BY score DESC, analyzed_at DESC"

    limit = getattr(args, 'limit', 50)
    sql += f" LIMIT {limit}"

    rows = conn.execute(sql, params).fetchall()

    # 检查是否有 stale 数据（仅当指定 seed 和 relation_type 时）
    analysis_warning = None
    if getattr(args, 'seed', None) and getattr(args, 'relation_type', None):
        status = get_analysis_status(conn, args.seed, args.relation_type)
        if status and status["status"] == "failed":
            analysis_warning = {
                "status": "stale",
                "reason": f"Last {args.relation_type} analysis failed",
                "error": status["error_message"],
                "analyzed_at": status["analyzed_at"]
            }
            print(f"Warning: Last {args.relation_type} analysis for {args.seed} failed: {status['error_message']}", file=sys.stderr)

    # 生成报告
    lines = [
        "# GitHub Repo Relations Report",
        "",
        f"- Generated: {utc_iso(now_utc())}",
        f"- Filters: seed={getattr(args, 'seed', 'all')}, type={getattr(args, 'relation_type', 'all')}, verified={getattr(args, 'verified_only', False)}, score_min={getattr(args, 'score_min', 0)}",
        f"- Total: {len(rows)}",
        "",
    ]

    # 添加 stale 数据警告
    if analysis_warning:
        lines.append("## ⚠️ Stale Data Warning")
        lines.append("")
        lines.append(f"- **Reason**: {analysis_warning['reason']}")
        lines.append(f"- **Error**: {analysis_warning['error']}")
        lines.append(f"- **Last Analysis**: {analysis_warning['analyzed_at']}")
        lines.append("")
        lines.append("> This report is based on previously cached results. The most recent analysis failed.")
        lines.append("")

    # 按 seed 分组
    grouped: Dict[str, List[sqlite3.Row]] = {}
    for r in rows:
        grouped.setdefault(r["seed_full_name"], []).append(r)

    for seed, rels in grouped.items():
        lines.append(f"## {seed}")
        lines.append("")
        for r in rels:
            why_json = json.loads(r["why_json"] or "{}")
            why = why_json.get("why", "")
            lines.append(f"- **{r['target_full_name']}**")
            lines.append(f"  - Type: {r['relation_type']} | Score: {r['score']:.0f} | Verification: {r['verification']}")
            lines.append(f"  - Classification: {r['classification']}")
            if why:
                lines.append(f"  - Why: {why}")
        lines.append("")

    # 写入文件
    report_dir = Path.home() / ".local" / "share" / "gh-tracker" / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    timestamp = now_utc().strftime("%Y%m%d_%H%M%S")
    report_path = report_dir / f"relations_{timestamp}.md"
    report_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")

    print(str(report_path))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Personal GitHub tracker with Obsidian-friendly output")
    sub = p.add_subparsers(dest="command", required=True)

    # discover 命令（新版）
    sp = sub.add_parser("discover", help="Discover new projects by creation time")
    sp.add_argument("--window", type=str, default="7d",
                    help="Time window: 7d (week), 30d (month) (default: 7d)")
    sp.add_argument("--min-stars", type=int, default=None)
    sp.add_argument("--language", type=str, default=None,
                    help="Filter by programming language")
    sp.add_argument("--updated-within", type=str, default="1w",
                    help="Filter by last push time: 1w/2w/1m/3m/6m/1y/all (default: 1w)")
    sp.add_argument("--verbose", action="store_true",
                    help="Show detailed output with topics")
    sp.add_argument("--fields", type=str, default=None,
                    help="Custom fields: name,stars,lang,topics,desc,status,url,updated")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--obsidian", action="store_true")

    # hot 命令（别名，兼容旧版）
    sp = sub.add_parser("hot")
    sp.add_argument("period", choices=["week", "month"])
    sp.add_argument("--updated-within", type=str, default="1w",
                    help="Filter by last push time: 1w/2w/1m/3m/6m/1y/all (default: 1w)")
    sp.add_argument("--verbose", action="store_true")
    sp.add_argument("--fields", type=str, default=None)
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--obsidian", action="store_true")

    # search 命令
    sp = sub.add_parser("search")
    sp.add_argument("query")
    sp.add_argument("--min-stars", type=int, default=None)
    sp.add_argument("--updated-within", type=str, default=None,
                    help="Filter by last push time: 1w/2w/1m/3m/6m/1y/all (default: auto)")
    sp.add_argument("--explain", action="store_true",
                    help="Show search plan debug info")
    sp.add_argument("--verbose", action="store_true",
                    help="Show detailed output with topics")
    sp.add_argument("--fields", type=str, default=None,
                    help="Custom fields: name,stars,lang,topics,desc,status,url,updated")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--obsidian", action="store_true")

    sp = sub.add_parser("clone")
    sp.add_argument("full_name")

    sp = sub.add_parser("list")
    sp.add_argument("--status", choices=["NEW", "SEEN", "LOCAL"], default=None)
    sp.add_argument("--verbose", action="store_true")
    sp.add_argument("--fields", type=str, default=None)
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--obsidian", action="store_true")
    # 新增：查看分析结果
    sp.add_argument("--relations", action="store_true",
                    help="List repo_relations instead of repos")
    sp.add_argument("--comparisons", action="store_true",
                    help="List repo_comparisons instead of repos")
    sp.add_argument("--seed", type=str, default=None,
                    help="Filter by seed repo (owner/repo)")
    sp.add_argument("--relation-type", choices=["fork", "related"], default=None,
                    help="Filter by relation type")
    sp.add_argument("--verified-only", action="store_true",
                    help="Only show verified relations")
    sp.add_argument("--score-min", type=float, default=None,
                    help="Minimum score filter")

    sp = sub.add_parser("report")
    sp.add_argument("kind", nargs="?", choices=["weekly", "relations"], default="weekly",
                    help="Report type: weekly (default) or relations")
    # 关系报告过滤参数
    sp.add_argument("--seed", type=str, default=None,
                    help="Filter by seed repo (owner/repo)")
    sp.add_argument("--relation-type", choices=["fork", "related"], default=None,
                    help="Filter by relation type")
    sp.add_argument("--verified-only", action="store_true",
                    help="Only show verified relations")
    sp.add_argument("--score-min", type=float, default=None,
                    help="Minimum score filter")
    sp.add_argument("--limit", type=int, default=50,
                    help="Maximum results to include (default: 50)")

    # inspect 命令
    sp = sub.add_parser("inspect", help="Inspect a seed repository and cache its snapshot")
    sp.add_argument("full_name", help="Repository full name (owner/repo)")
    sp.add_argument("--verbose", action="store_true", help="Show detailed output")
    sp.add_argument("--json", action="store_true", help="Output as JSON")

    # compare 命令
    sp = sub.add_parser("compare", help="Compare two repositories")
    sp.add_argument("base", help="Base repository (owner/repo)")
    sp.add_argument("head", help="Head repository (owner/repo)")
    sp.add_argument("--mode", choices=["api", "local"], default="api",
                    help="Comparison mode: api (default) or local")
    sp.add_argument("--verbose", action="store_true", help="Show detailed output")
    sp.add_argument("--json", action="store_true", help="Output as JSON")

    # forks 命令
    sp = sub.add_parser("forks", help="List and analyze forks of a repository")
    sp.add_argument("full_name", help="Repository full name (owner/repo)")
    sp.add_argument("--limit", type=int, default=30, help="Maximum forks to list (default: 30)")
    sp.add_argument("--sort", choices=["score", "stars", "recent"], default="score",
                    help="Sort by: score (default), stars, or recent")
    sp.add_argument("--verify-top", type=int, default=8,
                    help="Number of top candidates to verify with compare API (default: 8)")
    sp.add_argument("--mode", choices=["api", "auto", "local"], default="api",
                    help="Comparison mode: api (default), auto, or local")
    sp.add_argument("--verbose", action="store_true", help="Show detailed output")
    sp.add_argument("--json", action="store_true", help="Output as JSON")

    # related 命令
    sp = sub.add_parser("related", help="Find related repositories using multiple strategies")
    sp.add_argument("full_name", help="Repository full name (owner/repo)")
    sp.add_argument("--limit", type=int, default=30, help="Maximum candidates to return (default: 30)")
    sp.add_argument("--strategies", type=str, default="topic,readme,mention,name",
                    help="Search strategies: topic,readme,mention,name (comma-separated, default: all)")
    sp.add_argument("--include-forks", action="store_true",
                    help="Include fork repositories in results")
    sp.add_argument("--verbose", action="store_true", help="Show detailed output")
    sp.add_argument("--json", action="store_true", help="Output as JSON")

    return p


# =============================================================================
# 数据库操作函数（新增表）
# =============================================================================

def upsert_snapshot(conn: sqlite3.Connection, profile: SeedProfile) -> None:
    """保存仓库快照"""
    conn.execute("""
        INSERT INTO repo_snapshots (
            full_name, default_branch, description, readme_sha, readme_excerpt,
            topics_json, language, license, archived, is_fork,
            parent_full_name, source_full_name, stars, forks, pushed_at, snapshot_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(full_name) DO UPDATE SET
            default_branch=excluded.default_branch,
            description=excluded.description,
            readme_sha=excluded.readme_sha,
            readme_excerpt=excluded.readme_excerpt,
            topics_json=excluded.topics_json,
            language=excluded.language,
            license=excluded.license,
            archived=excluded.archived,
            is_fork=excluded.is_fork,
            parent_full_name=excluded.parent_full_name,
            source_full_name=excluded.source_full_name,
            stars=excluded.stars,
            forks=excluded.forks,
            pushed_at=excluded.pushed_at,
            snapshot_at=excluded.snapshot_at
    """, (
        profile.full_name, profile.default_branch, profile.description,
        profile.readme_excerpt[:100] if profile.readme_excerpt else "",  # readme_sha 暂存 excerpt 前 100 字符
        profile.readme_excerpt,
        json.dumps(profile.topics), profile.language, profile.license,
        1 if profile.archived else 0, 1 if profile.is_fork else 0,
        profile.parent_full_name, profile.source_full_name,
        profile.stars, profile.forks, profile.pushed_at, profile.snapshot_at
    ))
    conn.commit()


def upsert_comparison(conn: sqlite3.Connection, result: ComparisonResult) -> None:
    """保存比较结果"""
    conn.execute("""
        INSERT INTO repo_comparisons (
            base_full_name, head_full_name, compare_mode, same_network,
            ahead_by, behind_by, changed_files,
            src_changed, tests_changed, docs_changed, deps_changed, workflows_changed, readme_changed,
            summary_json, compared_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(base_full_name, head_full_name, compare_mode) DO UPDATE SET
            same_network=excluded.same_network,
            ahead_by=excluded.ahead_by,
            behind_by=excluded.behind_by,
            changed_files=excluded.changed_files,
            src_changed=excluded.src_changed,
            tests_changed=excluded.tests_changed,
            docs_changed=excluded.docs_changed,
            deps_changed=excluded.deps_changed,
            workflows_changed=excluded.workflows_changed,
            readme_changed=excluded.readme_changed,
            summary_json=excluded.summary_json,
            compared_at=excluded.compared_at
    """, (
        result.base_full_name, result.head_full_name, result.compare_mode,
        1 if result.same_network else 0,
        result.ahead_by, result.behind_by, len(result.changed_files),
        1 if result.src_changed else 0,
        1 if result.tests_changed else 0,
        1 if result.docs_changed else 0,
        1 if result.deps_changed else 0,
        1 if result.workflows_changed else 0,
        1 if result.readme_changed else 0,
        json.dumps({"summary": result.summary, "files": result.changed_files}),
        utc_iso(now_utc())
    ))
    conn.commit()


def upsert_relation(conn: sqlite3.Connection, seed: str, candidate: ForkCandidate) -> None:
    """保存仓库关系"""
    conn.execute("""
        INSERT INTO repo_relations (
            seed_full_name, target_full_name, relation_type,
            provenance_json, score, classification, verification, confidence, why_json, analyzed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(seed_full_name, target_full_name, relation_type) DO UPDATE SET
            provenance_json=excluded.provenance_json,
            score=excluded.score,
            classification=excluded.classification,
            verification=excluded.verification,
            confidence=excluded.confidence,
            why_json=excluded.why_json,
            analyzed_at=excluded.analyzed_at
    """, (
        seed, candidate.full_name, "fork",
        json.dumps({"stars": candidate.stars, "pushed_at": candidate.pushed_at}),
        candidate.score, candidate.classification, candidate.verification,
        candidate.score / 100.0,  # confidence = score / 100
        json.dumps({"why": candidate.why}),
        utc_iso(now_utc())
    ))
    conn.commit()


# =============================================================================
# 评分与分类函数
# =============================================================================

def calculate_fork_score(candidate: ForkCandidate) -> float:
    """计算 fork 候选的评分

    评分维度：
    - divergence (40%): ahead_by 越高越好
    - freshness (20%): 最近更新的更好
    - adoption (20%): stars 越高越好
    - intent (20%): 有意义的改动（src/deps 变化）
    """
    score = 0.0

    # Divergence (0-40)
    if candidate.ahead_by is not None:
        if candidate.ahead_by == 0:
            score += 0  # mirror
        elif candidate.ahead_by < 5:
            score += 10
        elif candidate.ahead_by < 20:
            score += 25
        else:
            score += 40

    # Freshness (0-20)
    if candidate.pushed_at:
        try:
            pushed = datetime.fromisoformat(candidate.pushed_at.replace("Z", "+00:00"))
            days_ago = (datetime.now(timezone.utc) - pushed).days
            if days_ago < 30:
                score += 20
            elif days_ago < 90:
                score += 15
            elif days_ago < 180:
                score += 10
            elif days_ago < 365:
                score += 5
        except:
            pass

    # Adoption (0-20)
    if candidate.stars >= 100:
        score += 20
    elif candidate.stars >= 50:
        score += 15
    elif candidate.stars >= 10:
        score += 10
    elif candidate.stars >= 1:
        score += 5

    # Intent (0-20)
    if candidate.src_changed:
        score += 10
    if candidate.deps_changed:
        score += 5
    if candidate.readme_changed:
        score += 5

    return score


def classify_fork(candidate: ForkCandidate, is_verified: bool = True) -> Tuple[str, str, str]:
    """分类 fork 候选

    Args:
        candidate: Fork 候选对象
        is_verified: 是否已完成 compare 验证

    Returns:
        (classification, verification, why)

    Classification 枚举（设计定义）：
    - mirror: 无差异
    - lightly_modified_fork: 轻微修改（仅 docs/config）
    - meaningful_fork: 有意义的修改（src/deps 变化）
    - active_variant_fork: 活跃变体（meaningful + 近期活跃 + 有 stars）

    Verification 枚举：
    - verified: 已通过 compare API 验证
    - likely: 基于部分证据推断
    - weak: 未验证或证据不足
    """
    why_parts = []

    # 未验证的候选：无法确定 divergence，给保守分类
    if not is_verified or candidate.ahead_by is None:
        # 基于 stars 和 freshness 做粗略推断
        if candidate.stars >= 10:
            return "meaningful_fork", "weak", "not verified, but has adoption"
        elif candidate.stars >= 1:
            return "lightly_modified_fork", "weak", "not verified, low adoption"
        else:
            return "mirror", "weak", "not verified, no adoption signal"

    if candidate.ahead_by == 0:
        why_parts.append("no divergence")
        return "mirror", "verified", ", ".join(why_parts)

    if candidate.src_changed or candidate.deps_changed:
        why_parts.append("src+deps" if (candidate.src_changed and candidate.deps_changed) else
                         ("src" if candidate.src_changed else "deps"))
        if candidate.readme_changed:
            why_parts.append("readme")

        # 判断是否为活跃变体
        is_active = False
        if candidate.pushed_at:
            try:
                pushed = datetime.fromisoformat(candidate.pushed_at.replace("Z", "+00:00"))
                days_ago = (datetime.now(timezone.utc) - pushed).days
                is_active = days_ago < 90
            except:
                pass

        if is_active and candidate.stars >= 10:
            return "active_variant_fork", "verified", ", ".join(why_parts)
        return "meaningful_fork", "verified", ", ".join(why_parts)

    # 只有 docs/config 变化
    if candidate.readme_changed or candidate.docs_changed:
        why_parts.append("docs only")
        return "lightly_modified_fork", "likely", ", ".join(why_parts)

    why_parts.append(f"+{candidate.ahead_by} commits")
    return "lightly_modified_fork", "likely", ", ".join(why_parts)


# =============================================================================
# 命令处理函数
# =============================================================================

def run_inspect(args: argparse.Namespace, config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    """执行 inspect 命令"""
    full_name = args.full_name

    # 获取仓库信息
    try:
        repo_data = fetch_repo(config, full_name)
    except SystemExit as e:
        print(f"Error: {e}", file=sys.stderr)
        return

    # 获取 README
    readme_sha, readme_excerpt = fetch_repo_readme(config, full_name)

    # 构建 SeedProfile
    profile = SeedProfile(
        full_name=repo_data.get("full_name", full_name),
        default_branch=repo_data.get("default_branch", "main"),
        description=repo_data.get("description", "") or "",
        readme_excerpt=readme_excerpt,
        topics=repo_data.get("topics", []),
        language=repo_data.get("language", "") or "",
        license=(repo_data.get("license") or {}).get("spdx_id", "") or "",
        archived=repo_data.get("archived", False),
        is_fork=repo_data.get("fork", False),
        parent_full_name=(repo_data.get("parent") or {}).get("full_name"),
        source_full_name=(repo_data.get("source") or {}).get("full_name"),
        stars=repo_data.get("stargazers_count", 0),
        forks=repo_data.get("forks_count", 0),
        pushed_at=repo_data.get("pushed_at", "") or "",
        snapshot_at=utc_iso(now_utc())
    )

    # 保存快照
    upsert_snapshot(conn, profile)

    # 输出
    if args.json:
        output = {
            "full_name": profile.full_name,
            "default_branch": profile.default_branch,
            "description": profile.description,
            "readme_excerpt": profile.readme_excerpt[:200] if profile.readme_excerpt else "",
            "topics": profile.topics,
            "language": profile.language,
            "license": profile.license,
            "archived": profile.archived,
            "is_fork": profile.is_fork,
            "parent_full_name": profile.parent_full_name,
            "source_full_name": profile.source_full_name,
            "stars": profile.stars,
            "forks": profile.forks,
            "pushed_at": profile.pushed_at,
            "snapshot_at": profile.snapshot_at
        }
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        print(f"Repository: {profile.full_name}")
        print(f"Branch: {profile.default_branch}")
        print(f"Stars: {profile.stars}  Forks: {profile.forks}")
        print(f"Language: {profile.language or 'N/A'}  License: {profile.license or 'N/A'}")
        print(f"Archived: {profile.archived}  Fork: {profile.is_fork}")
        if profile.parent_full_name:
            print(f"Parent: {profile.parent_full_name}")
        print(f"\nDescription: {profile.description or 'N/A'}")
        if profile.topics:
            print(f"Topics: {', '.join(profile.topics)}")
        if profile.readme_excerpt:
            print(f"\nREADME (excerpt):\n{profile.readme_excerpt[:300]}...")
        print(f"\nSnapshot saved at: {profile.snapshot_at}")


def run_compare(args: argparse.Namespace, config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    """执行 compare 命令"""
    base = args.base
    head = args.head
    mode = args.mode
    error_detail = None  # 记录错误详情

    # 执行比较
    if mode == "api":
        result = compare_repos_api(config, base, head)
        if result is None:
            error_detail = "API request failed (rate limit, network error, or repos not accessible)"
    elif mode == "local":
        result = compare_repos_local(config, base, head)
        if result is None:
            error_detail = "Local comparison failed (clone failed or git not available)"
    else:
        result = compare_repos_api(config, base, head)

    if result is None:
        print(f"Error: Failed to compare {base} and {head}", file=sys.stderr)
        if error_detail:
            print(f"  Reason: {error_detail}", file=sys.stderr)
        if mode == "api":
            print(f"  Tip: Try --mode local for local diff comparison", file=sys.stderr)
        return

    # 保存结果
    upsert_comparison(conn, result)

    # 输出
    if args.json:
        output = {
            "base": result.base_full_name,
            "head": result.head_full_name,
            "same_network": result.same_network,
            "ahead_by": result.ahead_by,
            "behind_by": result.behind_by,
            "changed_files": len(result.changed_files),
            "src_changed": result.src_changed,
            "tests_changed": result.tests_changed,
            "docs_changed": result.docs_changed,
            "deps_changed": result.deps_changed,
            "workflows_changed": result.workflows_changed,
            "readme_changed": result.readme_changed,
            "summary": result.summary,
            "compare_mode": result.compare_mode
        }
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        print(f"Comparing: {base} ... {head}")
        print(f"Same network: {result.same_network}")
        print(f"Ahead by: {result.ahead_by}  Behind by: {result.behind_by}")
        print(f"Changed files: {len(result.changed_files)}")
        print(f"Changes: src={result.src_changed}, deps={result.deps_changed}, readme={result.readme_changed}, "
              f"tests={result.tests_changed}, docs={result.docs_changed}, workflows={result.workflows_changed}")
        print(f"Mode: {result.compare_mode}")
        print(f"Summary: {result.summary}")
        if args.verbose and result.changed_files:
            print("\nChanged files:")
            for f in result.changed_files[:20]:
                print(f"  [{f['status']}] {f['filename']}")


def run_forks(args: argparse.Namespace, config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    """执行 forks 命令"""
    full_name = args.full_name
    limit = args.limit
    sort = args.sort
    verify_top = args.verify_top
    mode = args.mode

    print(f"Fetching forks for {full_name}...", file=sys.stderr)

    # 获取 forks 列表
    forks_data, fetch_error = list_forks(config, full_name, limit=limit, sort=sort)

    # 区分"无fork"和"获取失败"
    if fetch_error:
        # API 失败的情况
        print(f"Error: Failed to fetch forks for {full_name}: {fetch_error}", file=sys.stderr)
        if args.json:
            print(json.dumps({
                "seed": full_name,
                "candidates": [],
                "summary": {"total": 0, "status": "error", "error": fetch_error},
                "error": fetch_error
            }, indent=2))
        return

    if not forks_data:
        # 真的没有 forks
        print(f"No forks found for {full_name}", file=sys.stderr)
        if args.json:
            print(json.dumps({"seed": full_name, "candidates": [], "summary": {"total": 0, "status": "success"}}, indent=2))
        return

    print(f"Found {len(forks_data)} forks, verifying top {verify_top} with mode={mode}...", file=sys.stderr)

    # 构建候选列表
    candidates: List[ForkCandidate] = []
    for f in forks_data:
        candidate = ForkCandidate(
            full_name=f.get("full_name", ""),
            stars=f.get("stargazers_count", 0),
            forks=f.get("forks_count", 0),
            pushed_at=f.get("pushed_at", "") or "",
            description=f.get("description", "") or "",
            owner=f.get("owner", {}).get("login", ""),
            created_at=f.get("created_at", "") or ""
        )
        candidates.append(candidate)

    # 选择比较函数
    def get_compare_func(m: str):
        if m == "local":
            return compare_repos_local
        elif m == "auto":
            # auto: 先 API，失败则 local
            def auto_compare(cfg, base, head):
                result = compare_repos_api(cfg, base, head)
                if result is None or (not result.same_network and not result.changed_files):
                    return compare_repos_local(cfg, base, head)
                return result
            return auto_compare
        else:
            return compare_repos_api

    compare_func = get_compare_func(mode)

    # 对 top-K 进行比较验证
    for i, candidate in enumerate(candidates[:verify_top]):
        print(f"  [{i+1}/{verify_top}] Comparing with {candidate.full_name}...", file=sys.stderr)
        result = compare_func(config, full_name, candidate.full_name)
        if result:
            candidate.ahead_by = result.ahead_by
            candidate.behind_by = result.behind_by
            candidate.changed_files = len(result.changed_files)
            candidate.src_changed = result.src_changed
            candidate.deps_changed = result.deps_changed
            candidate.readme_changed = result.readme_changed

            # 保存比较结果
            upsert_comparison(conn, result)

        # 计算评分和分类
        candidate.score = calculate_fork_score(candidate)
        candidate.classification, candidate.verification, candidate.why = classify_fork(candidate)

        # 保存关系
        upsert_relation(conn, full_name, candidate)

    # 对未验证的候选也进行粗略评分和分类，并保存关系
    # 注意：这些候选的 ahead_by 为 None，classify_fork 会用 is_verified=False 处理
    for candidate in candidates[verify_top:]:
        candidate.score = calculate_fork_score(candidate)
        candidate.classification, candidate.verification, candidate.why = classify_fork(candidate, is_verified=False)
        # 保存关系（未验证的也要落库）
        upsert_relation(conn, full_name, candidate)

    # 按分数重新排序
    candidates.sort(key=lambda c: c.score, reverse=True)

    # 输出
    if args.json:
        output = {
            "seed": full_name,
            "query": {"limit": limit, "sort": sort, "verify_top": verify_top, "mode": mode},
            "summary": {
                "total": len(candidates),
                "verified": len([c for c in candidates if c.verification == "verified"]),
                "meaningful": len([c for c in candidates if c.classification in ("meaningful_fork", "active_variant_fork")])
            },
            "candidates": [
                {
                    "repo": {
                        "full_name": c.full_name,
                        "stars": c.stars,
                        "pushed_at": c.pushed_at,
                        "description": c.description
                    },
                    "relation": {
                        "type": "fork",
                        "score": c.score,
                        "classification": c.classification,
                        "verification": c.verification
                    },
                    "compare": {
                        "ahead_by": c.ahead_by,
                        "behind_by": c.behind_by,
                        "changed_files": c.changed_files,
                        "src_changed": c.src_changed,
                        "deps_changed": c.deps_changed,
                        "readme_changed": c.readme_changed
                    },
                    "why": c.why
                }
                for c in candidates
            ]
        }
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        # 终端表格输出
        print(f"\nForks of {full_name} (sorted by {sort}, top {verify_top} verified)")
        print("-" * 120)
        print(f"{'RANK':<5} {'REPO':<40} {'SCORE':>6} {'CLASS':<22} {'STARS':>6} {'PUSHED':>12} {'AHEAD':>6} {'FILES':>6} {'WHY'}")
        print("-" * 120)
        for i, c in enumerate(candidates, 1):
            pushed = date_only(c.pushed_at) if c.pushed_at else "N/A"
            ahead = str(c.ahead_by) if c.ahead_by is not None else "-"
            files = str(c.changed_files) if c.changed_files is not None else "-"
            print(f"{i:<5} {c.full_name:<40} {c.score:>6.0f} {c.classification:<22} {c.stars:>6} {pushed:>12} {ahead:>6} {files:>6} {c.why}")
        print("-" * 120)
        print(f"Total: {len(candidates)} | Verified: {len([c for c in candidates if c.verification == 'verified'])} | "
              f"Meaningful: {len([c for c in candidates if c.classification in ('meaningful_fork', 'active_variant_fork')])}")

    # 清理过期的 clone cache（如果使用了 local 模式）
    if mode in ("local", "auto"):
        try:
            cleanup_clone_cache(max_age_days=7)
        except Exception as e:
            print(f"Warning: Failed to cleanup clone cache: {e}", file=sys.stderr)


def run_related(args: argparse.Namespace, config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    """执行 related 命令"""
    full_name = args.full_name
    limit = getattr(args, 'limit', 30)
    strategies_str = getattr(args, 'strategies', 'topic,readme,mention,name')
    include_forks = getattr(args, 'include_forks', False)

    # 解析策略
    strategies = [s.strip() for s in strategies_str.split(',')]

    print(f"Finding related repos for {full_name}...", file=sys.stderr)
    print(f"Strategies: {strategies}, include_forks={include_forks}", file=sys.stderr)

    # 首先获取 seed repo 的快照（如果没有则创建）
    try:
        repo_data = fetch_repo(config, full_name)
    except SystemExit as e:
        error_msg = str(e)
        print(f"Error: {error_msg}", file=sys.stderr)
        # 记录分析失败状态
        upsert_analysis_status(conn, full_name, "related", "failed", error_message=error_msg)
        return

    # 获取 seed repo 的信息
    topics = repo_data.get("topics", [])
    description = repo_data.get("description", "") or ""
    _, readme_excerpt = fetch_repo_readme(config, full_name)

    # 保存快照
    profile = SeedProfile(
        full_name=repo_data.get("full_name", full_name),
        default_branch=repo_data.get("default_branch", "main"),
        description=description,
        readme_excerpt=readme_excerpt,
        topics=topics,
        language=repo_data.get("language", "") or "",
        license=(repo_data.get("license") or {}).get("spdx_id", "") or "",
        archived=repo_data.get("archived", False),
        is_fork=repo_data.get("fork", False),
        parent_full_name=(repo_data.get("parent") or {}).get("full_name"),
        source_full_name=(repo_data.get("source") or {}).get("full_name"),
        stars=repo_data.get("stargazers_count", 0),
        forks=repo_data.get("forks_count", 0),
        pushed_at=repo_data.get("pushed_at", "") or "",
        snapshot_at=utc_iso(now_utc())
    )
    upsert_snapshot(conn, profile)

    # provenance 强度顺序（从强到弱）
    PROVENANCE_PRIORITY = {
        "mention_search": 4,
        "topic_search": 3,
        "readme_search": 2,
        "name_pattern": 1,
    }

    def provenance_strength(prov: str) -> int:
        return PROVENANCE_PRIORITY.get(prov, 0)

    def merge_candidate(existing: RelatedCandidate, new_prov: str, new_item: Dict) -> RelatedCandidate:
        """合并候选：添加新 provenance，可能升级分类"""
        # 检查是否是新 provenance
        if new_prov not in existing.provenance:
            # 记录添加前最强的 provenance
            old_strongest = existing.provenance[0] if existing.provenance else ""

            # 添加新 provenance 并排序
            existing.provenance.append(new_prov)
            existing.provenance.sort(key=provenance_strength, reverse=True)

            # 新的最强 provenance
            new_strongest = existing.provenance[0]

            # 只要 provenance 集合变化，就统一重算（推荐方案）
            # 这样最稳，不容易漏掉组合效应
            existing.score = calculate_related_score(existing)
            existing.classification, existing.verification, existing.why = classify_related(existing, seed_name=full_name)

        return existing

    # 收集候选
    all_candidates: Dict[str, RelatedCandidate] = {}  # full_name -> RelatedCandidate

    # 策略 1: topic_search
    if "topic" in strategies and topics:
        print(f"  [topic_search] Searching by topics: {topics[:5]}...", file=sys.stderr)
        items = search_by_topics(config, topics, full_name, limit=limit, include_forks=include_forks)
        for item in items:
            fn = item.get("full_name")
            if fn and fn != full_name:
                is_fork = item.get("fork", False)
                # 如果不包含 fork 且是 fork，跳过
                if not include_forks and is_fork:
                    continue
                if fn not in all_candidates:
                    candidate = RelatedCandidate(
                        full_name=fn,
                        stars=item.get("stargazers_count", 0),
                        forks=item.get("forks_count", 0),
                        pushed_at=item.get("pushed_at", "") or "",
                        description=item.get("description", "") or "",
                        language=item.get("language", "") or "",
                        topics=item.get("topics", []),
                        is_fork=is_fork,
                        provenance=["topic_search"]
                    )
                    candidate.score = calculate_related_score(candidate)
                    candidate.classification, candidate.verification, candidate.why = classify_related(candidate, seed_name=full_name)
                    all_candidates[fn] = candidate
                else:
                    # 合并 provenance
                    all_candidates[fn] = merge_candidate(all_candidates[fn], "topic_search", item)

    # 策略 2: readme_search
    if "readme" in strategies and readme_excerpt:
        phrases = extract_core_phrases(readme_excerpt, max_phrases=3)
        if phrases:
            print(f"  [readme_search] Searching by phrases: {phrases[:2]}...", file=sys.stderr)
            items = search_by_readme_phrases(config, phrases, full_name, limit=limit, include_forks=include_forks)
            for item in items:
                fn = item.get("full_name")
                if fn and fn != full_name:
                    is_fork = item.get("fork", False)
                    if not include_forks and is_fork:
                        continue
                    if fn not in all_candidates:
                        candidate = RelatedCandidate(
                            full_name=fn,
                            stars=item.get("stargazers_count", 0),
                            forks=item.get("forks_count", 0),
                            pushed_at=item.get("pushed_at", "") or "",
                            description=item.get("description", "") or "",
                            language=item.get("language", "") or "",
                            topics=item.get("topics", []),
                            is_fork=is_fork,
                            provenance=["readme_search"]
                        )
                        candidate.score = calculate_related_score(candidate)
                        candidate.classification, candidate.verification, candidate.why = classify_related(candidate, seed_name=full_name)
                        all_candidates[fn] = candidate
                    else:
                        all_candidates[fn] = merge_candidate(all_candidates[fn], "readme_search", item)

    # 策略 3: mention_search
    if "mention" in strategies:
        print(f"  [mention_search] Searching for mentions of {full_name}...", file=sys.stderr)
        items = search_by_mention(config, full_name, limit=limit, include_forks=include_forks)
        for item in items:
            fn = item.get("full_name")
            if fn and fn != full_name:
                is_fork = item.get("fork", False)
                if not include_forks and is_fork:
                    continue
                if fn not in all_candidates:
                    candidate = RelatedCandidate(
                        full_name=fn,
                        stars=item.get("stargazers_count", 0),
                        forks=item.get("forks_count", 0),
                        pushed_at=item.get("pushed_at", "") or "",
                        description=item.get("description", "") or "",
                        language=item.get("language", "") or "",
                        topics=item.get("topics", []),
                        is_fork=is_fork,
                        provenance=["mention_search"]
                    )
                    candidate.score = calculate_related_score(candidate)
                    candidate.classification, candidate.verification, candidate.why = classify_related(candidate, seed_name=full_name)
                    all_candidates[fn] = candidate
                else:
                    all_candidates[fn] = merge_candidate(all_candidates[fn], "mention_search", item)

    # 策略 4: name_pattern
    if "name" in strategies:
        variants = generate_name_variants(full_name)
        if variants:
            print(f"  [name_pattern] Searching by name variants: {variants[:3]}...", file=sys.stderr)
            items = search_by_name_pattern(config, variants, full_name, limit=limit, include_forks=include_forks)
            for item in items:
                fn = item.get("full_name")
                if fn and fn != full_name:
                    is_fork = item.get("fork", False)
                    if not include_forks and is_fork:
                        continue
                    if fn not in all_candidates:
                        candidate = RelatedCandidate(
                            full_name=fn,
                            stars=item.get("stargazers_count", 0),
                            forks=item.get("forks_count", 0),
                            pushed_at=item.get("pushed_at", "") or "",
                            description=item.get("description", "") or "",
                            language=item.get("language", "") or "",
                            topics=item.get("topics", []),
                            is_fork=is_fork,
                            provenance=["name_pattern"]
                        )
                        candidate.score = calculate_related_score(candidate)
                        candidate.classification, candidate.verification, candidate.why = classify_related(candidate, seed_name=full_name)
                        all_candidates[fn] = candidate
                    else:
                        all_candidates[fn] = merge_candidate(all_candidates[fn], "name_pattern", item)

    # 排序并截断
    candidates = sorted(all_candidates.values(), key=lambda c: c.score, reverse=True)[:limit]

    # 保存关系到数据库
    for candidate in candidates:
        upsert_related_relation(conn, full_name, candidate)

    # 记录分析状态为成功
    upsert_analysis_status(conn, full_name, "related", "success", candidates_count=len(candidates))

    print(f"Found {len(candidates)} related candidates", file=sys.stderr)

    # 输出
    if getattr(args, 'json', False):
        output = {
            "seed": full_name,
            "query": {"limit": limit, "strategies": strategies, "include_forks": include_forks},
            "summary": {
                "total": len(candidates),
                "by_provenance": {},
                "by_classification": {}
            },
            "candidates": [
                {
                    "repo": {
                        "full_name": c.full_name,
                        "stars": c.stars,
                        "pushed_at": c.pushed_at,
                        "description": c.description,
                        "language": c.language,
                        "is_fork": c.is_fork
                    },
                    "relation": {
                        "type": "related",
                        "score": c.score,
                        "classification": c.classification,
                        "verification": c.verification,
                        "provenance": c.provenance  # 现在是列表
                    },
                    "why": c.why
                }
                for c in candidates
            ]
        }
        # 统计（provenance 现在是列表）
        for c in candidates:
            for prov in c.provenance:
                output["summary"]["by_provenance"][prov] = output["summary"]["by_provenance"].get(prov, 0) + 1
            output["summary"]["by_classification"][c.classification] = output["summary"]["by_classification"].get(c.classification, 0) + 1

        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        # 终端表格输出
        print(f"\nRelated repos for {full_name}")
        print("-" * 140)
        print(f"{'RANK':<5} {'REPO':<40} {'SCORE':>6} {'CLASS':<28} {'STARS':>6} {'LANG':<10} {'PROVENANCE':<25} {'WHY'}")
        print("-" * 140)
        for i, c in enumerate(candidates, 1):
            pushed = date_only(c.pushed_at) if c.pushed_at else "N/A"
            lang = (c.language or "N/A")[:10]
            prov_str = ",".join(c.provenance[:2]) if c.provenance else ""
            fork_mark = " [F]" if c.is_fork else ""
            print(f"{i:<5} {c.full_name + fork_mark:<40} {c.score:>6.0f} {c.classification:<28} {c.stars:>6} {lang:<10} {prov_str:<25} {c.why}")
        print("-" * 130)
        print(f"Total: {len(candidates)}")

    # 清理过期的 clone cache
    try:
        cleanup_clone_cache(max_age_days=7)
    except Exception as e:
        print(f"Warning: Failed to cleanup clone cache: {e}", file=sys.stderr)


def run_discover(args: argparse.Namespace, config: Dict[str, Any], conn: sqlite3.Connection) -> None:
    """执行 discover 命令"""
    # 解析 window 参数
    window = args.window
    if window == "7d" or window == "week":
        days = 7
    elif window == "30d" or window == "month":
        days = 30
    else:
        # 尝试解析数字
        match = re.match(r"(\d+)", window)
        if match:
            days = int(match.group(1))
        else:
            days = 7

    created_since = date_only(utc_iso(now_utc() - timedelta(days=days)))
    tag = f"discover-{days}d"
    min_stars = args.min_stars if args.min_stars else int(config.get("default_min_stars", 200))

    # 解析 --updated-within 参数
    pushed_since = parse_updated_within(args.updated_within)

    # 构建查询
    query = f"stars:>={min_stars} fork:false archived:false created:>={created_since}"
    if args.language:
        query += f" language:{args.language}"
    if pushed_since:
        query += f" pushed:>={pushed_since}"

    result = search_repositories(config, conn, query_tag=tag, query_text=query, min_stars=min_stars,
                                 sort_mode="stars", max_items=20)

    # 降级
    if len(result.items) < 10 and not args.min_stars and min_stars > int(config.get("fallback_min_stars", 50)):
        min_stars = int(config.get("fallback_min_stars", 50))
        query = f"stars:>={min_stars} fork:false archived:false created:>={created_since}"
        if args.language:
            query += f" language:{args.language}"
        if pushed_since:
            query += f" pushed:>={pushed_since}"
        result = search_repositories(config, conn, query_tag=tag, query_text=query, min_stars=min_stars,
                                     sort_mode="stars", use_cache=False, max_items=20)

    rows = process_result(conn, result)
    mode, verbose, fields = choose_mode(args)
    emit_output(rows, mode, tag, verbose=verbose, fields=fields)


def main() -> None:
    args = build_parser().parse_args()
    config = ensure_config()
    conn = ensure_db()

    try:
        if args.command == "discover":
            run_discover(args, config, conn)
        elif args.command == "hot":
            # hot 作为 discover 的别名
            class HotArgs:
                def __init__(self, hot_args):
                    self.window = "7d" if hot_args.period == "week" else "30d"
                    self.min_stars = None
                    self.language = None
                    self.updated_within = hot_args.updated_within
                    self.json = hot_args.json
                    self.obsidian = hot_args.obsidian
            run_discover(HotArgs(args), config, conn)
        elif args.command == "search":
            run_search(args, config, conn)
        elif args.command == "clone":
            run_clone(args, config, conn)
        elif args.command == "list":
            run_list(args, conn)
        elif args.command == "report":
            if args.kind == "relations":
                run_report_relations(args, conn)
            else:
                run_report_weekly(config, conn)
        elif args.command == "inspect":
            run_inspect(args, config, conn)
        elif args.command == "compare":
            run_compare(args, config, conn)
        elif args.command == "forks":
            run_forks(args, config, conn)
        elif args.command == "related":
            run_related(args, config, conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
