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
    sql = "SELECT * FROM repos"
    params: Tuple[Any, ...] = ()
    if args.status:
        sql += " WHERE tracker_status = ?"
        params = (args.status,)
    sql += " ORDER BY last_seen_at DESC, stars DESC"
    rows = conn.execute(sql, params).fetchall()
    mode, verbose, fields = choose_mode(args)
    emit_output(rows, mode, "list", verbose=verbose, fields=fields)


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

    sp = sub.add_parser("report")
    sp.add_argument("kind", choices=["weekly"])
    return p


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
        elif args.command == "report" and args.kind == "weekly":
            run_report_weekly(config, conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
