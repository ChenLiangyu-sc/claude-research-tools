#!/usr/bin/env python3
"""
arXiv Paper Search Tool - Optimized Version

Enhanced search with:
- Multi-round fallback strategy
- Keyword expansion (abbreviations, synonyms)
- Local reranking (topical + code + recency + category)
- Search logging

Default: Search for papers with open source code.
"""

import sys
import os
import argparse
import json
import time
import re
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from typing import Optional, List, Dict, Any, Tuple, Set
from datetime import datetime, timedelta
from pathlib import Path

# arXiv API base URL
ARXIV_API_URL = "http://export.arxiv.org/api/query"

# Semantic Scholar API (optional, for citation counts)
SEMANTIC_SCHOLAR_API = "https://api.semanticscholar.org/graph/v1/paper/arXiv:{}"

# Log file path
LOG_FILE = Path.home() / ".claude/skills/standard/arxiv-researcher/logs/search_history.jsonl"

# Code-related keywords for filtering papers with open source code
CODE_KEYWORDS = [
    # URL patterns
    "github.com",
    "gitlab.com",
    "bitbucket.org",
    "huggingface.co",
    "modelscope.cn",
    # Code availability phrases
    "code is available",
    "code available at",
    "code available",
    "source code is available",
    "source code available",
    "source code",
    "open source",
    "open-sourced",
    "implementation available",
    "code at",
    "our code",
    "code repository",
    "anonymous github",
    "anonymous code",
    "supplementary material",
    "project page",
    "project website",
]

# Regex patterns to extract code URLs from abstract
CODE_URL_PATTERNS = [
    r'https?://github\.com/[\w\-]+/[\w\-\.]+',
    r'https?://gitlab\.com/[\w\-]+/[\w\-\.]+',
    r'https?://bitbucket\.org/[\w\-]+/[\w\-\.]+',
    r'https?://huggingface\.co/[\w\-]+/[\w\-\.]+',
    r'https?://modelscope\.cn/[\w\-]+/[\w\-\.]+',
    r'github\.com/[\w\-]+/[\w\-\.]+',
    r'gitlab\.com/[\w\-]+/[\w\-\.]+',
]


class KeywordExpander:
    """Expand search keywords with abbreviations and synonyms."""

    # Abbreviation to full term mapping
    ABBREVIATION_MAP = {
        # AI/ML common abbreviations
        "RAG": ["retrieval augmented generation", "retrieval-augmented generation"],
        "LLM": ["large language model", "large language models"],
        "LM": ["language model", "language models"],
        "MoE": ["mixture of experts", "mixture-of-experts"],
        "CoT": ["chain of thought", "chain-of-thought reasoning"],
        "ToT": ["tree of thought", "tree-of-thought"],
        "GoT": ["graph of thought", "graph-of-thought"],
        "PE": ["parameter-efficient", "parameter efficient"],
        "PEFT": ["parameter-efficient fine-tuning", "parameter efficient finetuning"],
        "LoRA": ["low-rank adaptation", "low rank adaptation"],
        "QLoRA": ["quantized low-rank adaptation"],
        "RLHF": ["reinforcement learning from human feedback"],
        "RLAIF": ["reinforcement learning from ai feedback"],
        "SFT": ["supervised fine-tuning", "supervised finetuning"],
        "VLM": ["vision language model", "vision-language model"],
        "VQA": ["visual question answering"],
        "NER": ["named entity recognition"],
        "NLI": ["natural language inference"],
        "MMLU": ["massive multitask language understanding"],
        "ICL": ["in-context learning", "incontext learning"],
        "ZSL": ["zero-shot learning"],
        "FSL": ["few-shot learning"],
        "CLIP": ["contrastive language-image pre-training"],
        "BERT": ["bidirectional encoder representations from transformers"],
        "GPT": ["generative pre-trained transformer", "generative pretrained transformer"],
        "ViT": ["vision transformer"],
        "SAM": ["segment anything model"],
        "YOLO": ["you only look once"],
        "GAN": ["generative adversarial network"],
        "VAE": ["variational autoencoder"],
        "Diffusion": ["diffusion model", "score-based generative model"],
        "T5": ["text-to-text transfer transformer"],
        "BART": ["bidirectional and auto-regressive transformers"],
        "OPT": ["open pre-trained transformer"],
        "LLaMA": ["large language model meta ai"],
        "MPT": ["mosaic pretrained transformer"],
        "Falcon": ["falcon language model"],
        "Mistral": ["mistral ai"],
        "SGLang": ["structured generation language"],
        "vLLM": ["virtual large language model", "efficient llm serving"],
        "DeepSpeed": ["deep speed", "microsoft deepspeed"],
        "FlashAttention": ["flash attention", "fast attention"],
        "KV Cache": ["key-value cache", "kv-cache"],
        "Speculative Decoding": ["speculative inference", "draft model"],
    }

    # Proximity concepts for fallback expansion (C layer)
    PROXIMITY_MAP = {
        "RAG": ["grounded generation", "retriever-generator", "knowledge retrieval",
                "retrieval-based", "external knowledge", "memory-augmented"],
        "LLM": ["foundation model", "pretrained model", "language model",
                "generative model", "text generation"],
        "MoE": ["sparse model", "expert model", "conditional computation"],
        "CoT": ["reasoning", "step-by-step", "decomposition", "planning"],
        "RLHF": ["alignment", "preference learning", "human feedback", "reward model"],
        "PEFT": ["adapter", "prompt tuning", "prefix tuning", "lightweight tuning"],
        "Diffusion": ["score matching", "denoising", "generative model"],
    }

    def __init__(self, enable_expansion: bool = True):
        self.enable_expansion = enable_expansion

    def expand(self, query: str, level: str = "B") -> Tuple[List[str], List[str], List[str]]:
        """
        Expand query into layered terms.

        Args:
            query: Original search query
            level: Expansion level - "A" (exact), "B" (standard), "C" (proximity)

        Returns:
            Tuple of (A_terms, B_terms, C_terms)
        """
        if not self.enable_expansion:
            return [query], [], []

        # A layer: exact terms (original + abbreviation expansions)
        a_terms = [query]

        # Check if query matches any abbreviation
        query_upper = query.upper()
        if query_upper in self.ABBREVIATION_MAP:
            a_terms.extend(self.ABBREVIATION_MAP[query_upper])
        if query in self.ABBREVIATION_MAP:
            a_terms.extend(self.ABBREVIATION_MAP[query])

        # Remove duplicates while preserving order
        a_terms = list(dict.fromkeys(a_terms))

        # B layer: standard synonyms (same as A for now, used in queries)
        b_terms = a_terms.copy()

        # C layer: proximity concepts (for fallback)
        c_terms = []
        for key in [query, query_upper]:
            if key in self.PROXIMITY_MAP:
                c_terms.extend(self.PROXIMITY_MAP[key])

        return a_terms, b_terms, c_terms

    def get_search_terms(self, query: str, expansion_level: str = "B") -> List[str]:
        """
        Get search terms for a specific expansion level.

        Args:
            query: Original search query
            expansion_level: "A", "B", "C", or "all"

        Returns:
            List of terms to search
        """
        a_terms, b_terms, c_terms = self.expand(query)

        if expansion_level == "A":
            return a_terms
        elif expansion_level == "B":
            return b_terms if b_terms else a_terms
        elif expansion_level == "C":
            return c_terms
        elif expansion_level == "all":
            return list(dict.fromkeys(a_terms + b_terms + c_terms))

        return b_terms if b_terms else a_terms


class PaperReranker:
    """Rerank papers based on multiple scoring dimensions."""

    # Core categories that should be prioritized
    CORE_CATEGORIES = {"cs.CL", "cs.AI", "cs.LG", "cs.CV", "cs.NE", "stat.ML"}

    def __init__(
        self,
        topical_weight: float = 0.40,
        code_weight: float = 0.30,
        recency_weight: float = 0.15,
        category_weight: float = 0.15
    ):
        self.weights = {
            "topical": topical_weight,
            "code": code_weight,
            "recency": recency_weight,
            "category": category_weight
        }

    def score(
        self,
        paper: Dict[str, Any],
        query: str,
        expanded_terms: List[str]
    ) -> float:
        """
        Calculate overall reranking score for a paper.

        Args:
            paper: Paper dictionary
            query: Original search query
            expanded_terms: Expanded search terms

        Returns:
            Overall score (0-1)
        """
        return (
            self.weights["topical"] * self._topical_score(paper, query, expanded_terms) +
            self.weights["code"] * self._code_score(paper) +
            self.weights["recency"] * self._recency_score(paper) +
            self.weights["category"] * self._category_score(paper)
        )

    def _topical_score(
        self,
        paper: Dict[str, Any],
        query: str,
        expanded_terms: List[str]
    ) -> float:
        """
        Calculate topical relevance score.
        Title matches are weighted higher than abstract matches.
        """
        title = paper.get("title", "").lower()
        abstract = paper.get("abstract", "").lower()
        query_lower = query.lower()

        score = 0.0

        # Title exact match (highest weight)
        if query_lower in title:
            score += 0.5

        # Title partial match with expanded terms
        for term in expanded_terms:
            if term.lower() in title:
                score += 0.2
                break

        # Abstract match
        if query_lower in abstract:
            score += 0.2

        # Abstract match with expanded terms
        for term in expanded_terms:
            if term.lower() in abstract:
                score += 0.1
                break

        return min(score, 1.0)

    def _code_score(self, paper: Dict[str, Any]) -> float:
        """
        Calculate code availability score.
        Has explicit URL > Mentions code > No code
        """
        code_urls = paper.get("code_urls", [])
        has_code = paper.get("has_code", False)

        if code_urls:
            # Has explicit code URL
            return 1.0
        elif has_code:
            # Mentions code in abstract
            return 0.5
        else:
            # No code mention
            return 0.0

    def _recency_score(self, paper: Dict[str, Any]) -> float:
        """
        Calculate recency score.
        Newer papers score higher.
        """
        published = paper.get("published", "")
        if not published:
            return 0.5

        try:
            pub_date = datetime.strptime(published, "%Y-%m-%d")
            days_ago = (datetime.now() - pub_date).days

            # Score decays over time
            # 0 days -> 1.0, 365 days -> 0.5, 730 days -> 0.25
            score = 1.0 / (1.0 + days_ago / 365.0)
            return score
        except ValueError:
            return 0.5

    def _category_score(self, paper: Dict[str, Any]) -> float:
        """
        Calculate category relevance score.
        Core AI/ML categories score higher.
        """
        categories = paper.get("categories", [])
        primary_category = paper.get("primary_category", "")

        score = 0.0

        # Check primary category
        if primary_category in self.CORE_CATEGORIES:
            score += 0.5

        # Check all categories
        core_matches = sum(1 for cat in categories if cat in self.CORE_CATEGORIES)
        score += min(core_matches * 0.25, 0.5)

        return min(score, 1.0)

    def rerank(
        self,
        papers: List[Dict[str, Any]],
        query: str,
        expanded_terms: List[str],
        top_k: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Rerank papers and return top_k.

        Args:
            papers: List of paper dictionaries
            query: Original search query
            expanded_terms: Expanded search terms
            top_k: Number of papers to return

        Returns:
            Reranked list of papers with scores
        """
        scored_papers = []
        for paper in papers:
            score = self.score(paper, query, expanded_terms)
            paper_with_score = paper.copy()
            paper_with_score["rerank_score"] = round(score, 3)
            scored_papers.append(paper_with_score)

        # Sort by score descending
        scored_papers.sort(key=lambda x: x["rerank_score"], reverse=True)

        return scored_papers[:top_k]


class SearchLogger:
    """Log search sessions for debugging and analysis."""

    def __init__(self, log_file: Optional[Path] = None):
        self.log_file = log_file or LOG_FILE
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def log(self, state: Dict[str, Any]) -> None:
        """
        Append a search state to the log file.

        Args:
            state: Search state dictionary
        """
        state["timestamp"] = datetime.now().isoformat()

        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(state, ensure_ascii=False) + "\n")

    def create_state(
        self,
        original_query: str,
        expanded_terms: List[str],
        round_no: int,
        arxiv_total: int,
        retrieved: int,
        returned: int,
        fallback_triggered: bool = False,
        round_config: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Create a search state dictionary."""
        return {
            "original_query": original_query,
            "expanded_terms": expanded_terms,
            "round_no": round_no,
            "round_config": round_config or {},
            "arxiv_total": arxiv_total,
            "retrieved": retrieved,
            "returned": returned,
            "fallback_triggered": fallback_triggered
        }


class MultiRoundSearcher:
    """Multi-round search with fallback strategy."""

    # Fallback round configurations
    ROUNDS = [
        # Round 1: Default - 6 months, core categories, A+B expansion
        {
            "months": 6,
            "categories": ["cs.CL", "cs.AI", "cs.LG"],
            "expansion": "A+B",
            "min_candidates": 15,
            "fetch_count": 50
        },
        # Round 2: Extend to 12 months
        {
            "months": 12,
            "categories": ["cs.CL", "cs.AI", "cs.LG"],
            "expansion": "A+B",
            "min_candidates": 25,
            "fetch_count": 50
        },
        # Round 3: Expand categories
        {
            "months": 12,
            "categories": ["cs.CL", "cs.AI", "cs.LG", "cs.IR", "cs.CV", "cs.NE"],
            "expansion": "A+B",
            "min_candidates": 40,
            "fetch_count": 50
        },
        # Round 4: Add proximity terms (C layer)
        {
            "months": 12,
            "categories": None,  # No category filter
            "expansion": "A+B+C",
            "min_candidates": 50,
            "fetch_count": 50
        },
        # Round 5: No restrictions
        {
            "months": None,
            "categories": None,
            "expansion": "all",
            "min_candidates": float("inf"),  # Always last resort
            "fetch_count": 30
        }
    ]

    def __init__(
        self,
        searcher: "ArxivSearcher",
        expander: KeywordExpander,
        reranker: PaperReranker,
        logger: Optional[SearchLogger] = None
    ):
        self.searcher = searcher
        self.expander = expander
        self.reranker = reranker
        self.logger = logger or SearchLogger()

    def search(
        self,
        query: str,
        max_results: int = 10,
        with_code: bool = True
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Execute multi-round search with fallback.

        Args:
            query: Search query
            max_results: Maximum number of results to return
            with_code: Whether to prefer papers with code

        Returns:
            Tuple of (papers, search_metadata)
        """
        all_papers = []
        seen_ids: Set[str] = set()
        expanded_terms = self.expander.get_search_terms(query, "B")

        search_metadata = {
            "original_query": query,
            "expanded_terms": expanded_terms,
            "rounds_executed": 0,
            "fallback_triggered": False,
            "final_round": 0
        }

        for round_no, config in enumerate(self.ROUNDS, 1):
            search_metadata["rounds_executed"] = round_no

            # Build query for this round
            round_query = self._build_round_query(
                query,
                config["expansion"],
                config["categories"],
                with_code and round_no <= 2  # Only strict code filter in early rounds
            )

            # Set date range
            date_from = None
            date_to = None
            if config["months"]:
                date_from, date_to = self.searcher.get_default_time_range(config["months"])

            # Execute search
            print(f"Round {round_no}: 搜索中... (时间范围: {config['months'] or '无限制'}个月)", file=sys.stderr)

            papers = self.searcher.search(
                query=round_query,
                max_results=config["fetch_count"],
                sort_by="relevance",
                sort_order="descending",
                require_code=False,  # Never require code at API level
                date_from=date_from,
                date_to=date_to
            )

            # Add new papers (deduplicate)
            new_papers = []
            for paper in papers:
                if paper["arxiv_id"] not in seen_ids:
                    seen_ids.add(paper["arxiv_id"])
                    new_papers.append(paper)

            all_papers.extend(new_papers)

            # Log this round
            state = self.logger.create_state(
                original_query=query,
                expanded_terms=expanded_terms,
                round_no=round_no,
                round_config=config,
                arxiv_total=len(papers),
                retrieved=len(new_papers),
                returned=0,  # Will be updated later
                fallback_triggered=round_no > 1
            )
            self.logger.log(state)

            # Check if we have enough candidates
            if len(all_papers) >= config["min_candidates"]:
                print(f"Round {round_no}: 找到 {len(all_papers)} 篇候选论文，停止搜索", file=sys.stderr)
                break

            if round_no > 1:
                search_metadata["fallback_triggered"] = True
                print(f"Round {round_no}: 候选不足 ({len(all_papers)} < {config['min_candidates']})，继续扩展搜索", file=sys.stderr)

        search_metadata["final_round"] = round_no
        search_metadata["total_candidates"] = len(all_papers)

        # Rerank all collected papers
        print(f"正在重排 {len(all_papers)} 篇论文...", file=sys.stderr)
        reranked = self.reranker.rerank(
            all_papers,
            query,
            expanded_terms,
            top_k=max_results
        )

        search_metadata["returned"] = len(reranked)

        # Update the last log entry with final returned count
        state["returned"] = len(reranked)
        self.logger.log(state)

        return reranked, search_metadata

    def _build_round_query(
        self,
        query: str,
        expansion_level: str,
        categories: Optional[List[str]],
        with_code: bool
    ) -> str:
        """Build arXiv API query for a specific round."""
        parts = []

        # Get expanded terms
        terms = self.expander.get_search_terms(query, expansion_level)

        # Build main query (OR between terms)
        if len(terms) == 1:
            parts.append(f"all:{terms[0]}")
        else:
            term_queries = [f"all:{term}" for term in terms[:3]]  # Limit to 3 terms
            parts.append(f"({' OR '.join(term_queries)})")

        # Add category filters
        if categories:
            cat_parts = [f"cat:{cat}" for cat in categories]
            if len(cat_parts) == 1:
                parts.append(cat_parts[0])
            else:
                parts.append(f"({' OR '.join(cat_parts)})")

        # Add code filter (soft, in early rounds)
        if with_code:
            code_terms = ['github.com', 'code available', 'source code']
            code_query = ' OR '.join([f'abs:"{term}"' for term in code_terms])
            parts.append(f"({code_query})")

        return ' AND '.join(parts)


class ArxivSearcher:
    """Search arXiv papers with filters and sorting."""

    # Common arXiv categories
    CATEGORIES = {
        'cs.AI': '人工智能',
        'cs.CL': '计算语言学 (NLP)',
        'cs.CV': '计算机视觉',
        'cs.LG': '机器学习',
        'cs.NE': '神经与进化计算',
        'cs.RO': '机器人',
        'cs.SE': '软件工程',
        'cs.IR': '信息检索',
        'cs.DS': '数据结构与算法',
        'stat.ML': '统计机器学习',
        'math.OC': '优化与控制',
    }

    def __init__(self, delay: float = 3.0, max_retries: int = 3):
        """
        Initialize searcher.

        Args:
            delay: Delay between API requests (arXiv recommends 3+ seconds)
            max_retries: Maximum number of retries on API failure
        """
        self.delay = delay
        self.last_request = 0
        self.year_from = None
        self.year_to = None
        self.date_from = None  # Precise date filtering
        self.date_to = None
        self.max_retries = max_retries

    def get_default_time_range(self, months: int = 6) -> Tuple[datetime, datetime]:
        """
        Get default time range (last N months).

        Args:
            months: Number of months to look back

        Returns:
            Tuple of (date_from, date_to)
        """
        now = datetime.now()
        date_to = now
        date_from = now - timedelta(days=months * 30)
        return date_from, date_to

    def build_query(
        self,
        query: str,
        categories: Optional[List[str]] = None,
        author: Optional[str] = None,
        title_only: bool = False,
        with_code: bool = False  # Changed default to False
    ) -> str:
        """
        Build arXiv API query string.
        """
        parts = []

        # Add field prefix if title-only search
        if title_only:
            parts.append(f"ti:{query}")
        else:
            parts.append(f"all:{query}")

        # Add category filters
        if categories:
            cat_parts = [f"cat:{cat}" for cat in categories]
            if len(cat_parts) == 1:
                parts.append(cat_parts[0])
            else:
                parts.append(f"({' OR '.join(cat_parts)})")

        # Add author filter
        if author:
            parts.append(f"au:{author}")

        # Add code keywords filter (optional, search in abstract)
        if with_code:
            code_terms = ['github.com', 'code available', 'source code', 'implementation']
            code_query = ' OR '.join([f'abs:"{term}"' for term in code_terms])
            parts.append(f"({code_query})")

        # Combine with AND
        full_query = ' AND '.join(parts)
        return full_query

    def search(
        self,
        query: str,
        max_results: int = 10,
        sort_by: str = "relevance",
        sort_order: str = "descending",
        require_code: bool = False,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None
    ) -> List[Dict[str, Any]]:
        """
        Execute search on arXiv API with retry logic.
        """
        self.date_from = date_from
        self.date_to = date_to

        # Rate limiting
        elapsed = time.time() - self.last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        # Build URL parameters
        fetch_count = max_results * 2 if (require_code or date_from) else max_results
        params = {
            'search_query': query,
            'max_results': fetch_count,
            'sortBy': sort_by,
            'sortOrder': sort_order
        }

        url = f"{ARXIV_API_URL}?{urllib.parse.urlencode(params)}"

        # Retry logic
        for attempt in range(self.max_retries):
            try:
                self.last_request = time.time()
                with urllib.request.urlopen(url, timeout=30) as response:
                    xml_data = response.read().decode('utf-8')

                # Parse XML response
                papers = self._parse_response(xml_data)

                # Apply precise date filtering
                if date_from or date_to:
                    papers = self._filter_by_date(papers)

                # Filter for code availability if required
                if require_code:
                    papers = self._filter_by_code(papers)

                return papers[:max_results]

            except urllib.error.URLError as e:
                wait_time = (attempt + 1) * 5  # Exponential backoff
                print(f"API 请求失败 (尝试 {attempt + 1}/{self.max_retries}): {e}", file=sys.stderr)
                if attempt < self.max_retries - 1:
                    print(f"等待 {wait_time} 秒后重试...", file=sys.stderr)
                    time.sleep(wait_time)
                else:
                    print(f"达到最大重试次数，搜索失败", file=sys.stderr)
                    return []
            except Exception as e:
                print(f"解析响应时出错: {e}", file=sys.stderr)
                return []

        return []

    def _parse_response(self, xml_data: str) -> List[Dict[str, Any]]:
        """Parse arXiv API XML response."""
        papers = []

        ns = {
            'atom': 'http://www.w3.org/2005/Atom',
            'arxiv': 'http://arxiv.org/schemas/atom'
        }

        try:
            root = ET.fromstring(xml_data)

            # Get total results
            total = root.findtext('atom:openSearch:totalResults',
                                  default='0',
                                  namespaces={'atom': 'http://www.w3.org/2005/Atom',
                                             'openSearch': 'http://a9.com/-/spec/opensearch/1.1/'})
            print(f"arXiv 返回 {total} 条结果", file=sys.stderr)

            for entry in root.findall('atom:entry', ns):
                paper = self._parse_entry(entry, ns)
                if paper:
                    papers.append(paper)

        except ET.ParseError as e:
            print(f"XML 解析错误: {e}", file=sys.stderr)

        return papers

    def _parse_entry(self, entry: ET.Element, ns: Dict[str, str]) -> Optional[Dict[str, Any]]:
        """Parse a single entry from arXiv response."""
        try:
            id_url = entry.findtext('atom:id', '', ns)
            arxiv_id = id_url.split('/abs/')[-1] if '/abs/' in id_url else ''

            title = entry.findtext('atom:title', '', ns).strip().replace('\n', ' ')
            summary = entry.findtext('atom:summary', '', ns).strip().replace('\n', ' ')

            authors = []
            for author in entry.findall('atom:author', ns):
                name = author.findtext('atom:name', '', ns)
                if name:
                    authors.append(name)

            categories = []
            for cat in entry.findall('atom:category', ns):
                term = cat.get('term')
                if term:
                    categories.append(term)

            published = entry.findtext('atom:published', '', ns)
            updated = entry.findtext('atom:updated', '', ns)

            doi = entry.findtext('arxiv:doi', '', ns)
            journal_ref = entry.findtext('arxiv:journal_ref', '', ns)
            comment = entry.findtext('arxiv:comment', '', ns)

            primary_cat = entry.find('arxiv:primary_category', ns)
            primary_category = primary_cat.get('term', '') if primary_cat is not None else ''

            # Extract code URLs from abstract
            code_urls = self._extract_code_urls(summary)
            has_code = self._check_code_mention(summary)

            return {
                'arxiv_id': arxiv_id,
                'title': title,
                'authors': authors,
                'abstract': summary,
                'categories': categories,
                'primary_category': primary_category,
                'published': published[:10] if published else '',
                'updated': updated[:10] if updated else '',
                'doi': doi,
                'journal_ref': journal_ref,
                'comment': comment,
                'pdf_url': f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                'abs_url': f"https://arxiv.org/abs/{arxiv_id}",
                'has_code': has_code,
                'code_urls': code_urls
            }

        except Exception as e:
            print(f"解析条目时出错: {e}", file=sys.stderr)
            return None

    def _extract_code_urls(self, text: str) -> List[str]:
        """Extract code repository URLs from text."""
        urls = []
        for pattern in CODE_URL_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                if not match.startswith('http'):
                    match = f'https://{match}'
                if match not in urls:
                    urls.append(match)
        return urls

    def _check_code_mention(self, text: str) -> bool:
        """Check if text mentions code availability."""
        text_lower = text.lower()
        for keyword in CODE_KEYWORDS:
            if keyword.lower() in text_lower:
                return True
        return False

    def _filter_by_date(self, papers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filter papers by precise date."""
        filtered = []
        for paper in papers:
            try:
                pub_date = datetime.strptime(paper['published'], '%Y-%m-%d')
                if self.date_from and pub_date < self.date_from:
                    continue
                if self.date_to and pub_date > self.date_to:
                    continue
                filtered.append(paper)
            except ValueError:
                continue
        return filtered

    def _filter_by_code(self, papers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filter papers to only include those with code mentions."""
        return [p for p in papers if p.get('has_code') or p.get('code_urls')]

    def add_citations(self, papers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Add citation counts from Semantic Scholar."""
        print("获取引用数...", file=sys.stderr)

        for paper in papers:
            arxiv_id = paper.get('arxiv_id', '')
            if not arxiv_id:
                paper['citation_count'] = 0
                continue

            try:
                time.sleep(1.0)
                url = SEMANTIC_SCHOLAR_API.format(arxiv_id)
                req = urllib.request.Request(url)
                req.add_header('User-Agent', 'arxiv-researcher/1.0')

                with urllib.request.urlopen(req, timeout=10) as response:
                    data = json.loads(response.read().decode('utf-8'))
                    paper['citation_count'] = data.get('citationCount', 0)

            except Exception:
                paper['citation_count'] = 0

        return papers


def print_summary(papers: List[Dict[str, Any]], query: str, metadata: Optional[Dict] = None):
    """Print a concise Chinese summary of results."""
    print(f"\n{'='*60}")
    print(f"搜索: {query}")
    if metadata and metadata.get("expanded_terms"):
        expanded = metadata["expanded_terms"][:3]
        print(f"扩展词: {', '.join(expanded)}")
    print(f"找到 {len(papers)} 篇论文")
    if metadata:
        print(f"搜索轮次: {metadata.get('final_round', 1)}")
        if metadata.get('fallback_triggered'):
            print("回退机制: 已触发")
    print(f"{'='*60}\n")

    for i, paper in enumerate(papers, 1):
        print(f"【{i}】{paper['title']}")
        print(f"    arXiv: {paper['arxiv_id']}")
        authors = paper.get('authors', [])
        if authors:
            author_str = ', '.join(authors[:3])
            if len(authors) > 3:
                author_str += f" 等 {len(authors)} 人"
            print(f"    作者: {author_str}")
        print(f"    发布: {paper.get('published', 'N/A')}")

        # Show rerank score if available
        if paper.get('rerank_score'):
            print(f"    评分: {paper['rerank_score']:.3f}")

        code_urls = paper.get('code_urls', [])
        if code_urls:
            print(f"    代码: {code_urls[0]}")
        elif paper.get('has_code'):
            print(f"    代码: 摘要提及（链接待确认）")

        # Short abstract preview
        abstract = paper.get('abstract', '')
        if abstract:
            preview = abstract[:150] + '...' if len(abstract) > 150 else abstract
            print(f"    摘要: {preview}")
        print()


def main():
    """Command-line interface."""
    parser = argparse.ArgumentParser(
        description='搜索 arXiv 论文（支持多轮回退、关键词扩展、本地重排）',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例:
  # 搜索论文（默认启用多轮回退和重排）
  python search_papers.py "retrieval augmented generation"

  # 指定数量
  python search_papers.py "LLM" -m 10

  # 禁用关键词扩展
  python search_papers.py "RAG" --no-expand

  # 不过滤代码
  python search_papers.py "transformer" --no-code-filter

  # JSON 输出（用于后续处理）
  python search_papers.py "RAG" --json

  # 查看搜索日志
  cat ~/.claude/skills/standard/arxiv-researcher/logs/search_history.jsonl
        '''
    )

    parser.add_argument('query', help='搜索关键词')
    parser.add_argument('--categories', '-c', nargs='+', metavar='CAT',
                        help='类别过滤 (如 cs.CL cs.AI)')
    parser.add_argument('--year-from', type=int, metavar='YEAR',
                        help='最早年份')
    parser.add_argument('--year-to', type=int, metavar='YEAR',
                        help='最晚年份')
    parser.add_argument('--author', '-a', metavar='NAME',
                        help='作者过滤')
    parser.add_argument('--title-only', '-t', action='store_true',
                        help='只搜索标题')
    parser.add_argument('--sort', '-s', choices=['relevance', 'submitted', 'updated'],
                        default='relevance', help='排序方式')
    parser.add_argument('-m', '--max-results', type=int, default=10,
                        help='最大结果数 (默认: 10)')
    parser.add_argument('-o', '--output', metavar='FILE',
                        help='输出 JSON 文件')
    parser.add_argument('--json', action='store_true',
                        help='输出完整 JSON（否则输出简洁摘要）')
    parser.add_argument('--citations', action='store_true',
                        help='获取引用数')
    parser.add_argument('--no-code-filter', action='store_true',
                        help='禁用代码过滤')
    parser.add_argument('--require-code', action='store_true',
                        help='严格模式：只返回有代码链接的')
    parser.add_argument('--no-expand', action='store_true',
                        help='禁用关键词扩展')
    parser.add_argument('--no-rerank', action='store_true',
                        help='禁用本地重排')
    parser.add_argument('--single-round', action='store_true',
                        help='禁用多轮回退（只搜索一次）')
    parser.add_argument('--log-file', metavar='FILE',
                        help='自定义日志文件路径')
    parser.add_argument('--list-categories', action='store_true',
                        help='列出常用类别')

    # Obsidian integration options
    parser.add_argument('--obsidian', action='store_true',
                        help='生成 Obsidian 笔记并写入 Vault')
    parser.add_argument('--vault', metavar='PATH',
                        help='Obsidian Vault 路径')
    parser.add_argument('--project', metavar='NAME', default='',
                        help='关联的项目名称')
    parser.add_argument('--note-relevance', dest='note_relevance',
                        choices=['auto', 'high', 'medium', 'low'], default='auto',
                        help='笔记相关性评估（默认: auto）')

    # Report generation options
    parser.add_argument('--report', action='store_true',
                        help='生成详细研究报告')
    parser.add_argument('--top-n', type=int, metavar='N',
                        help='自动选择 Top N 论文生成笔记（配合 --mode）')
    parser.add_argument('--mode', choices=['quick', 'deep', 'both'],
                        help='笔记生成模式（配合 --top-n）')

    args = parser.parse_args()

    # List categories
    if args.list_categories:
        print("常用 arXiv 类别:")
        print("-" * 40)
        for cat, desc in ArxivSearcher.CATEGORIES.items():
            print(f"  {cat:12} {desc}")
        return

    # Initialize components
    searcher = ArxivSearcher()
    expander = KeywordExpander(enable_expansion=not args.no_expand)
    reranker = PaperReranker()
    logger = SearchLogger(log_file=Path(args.log_file) if args.log_file else None)

    # Determine if using multi-round search
    use_multi_round = not args.single_round and not args.categories and not args.author

    if use_multi_round:
        # Multi-round search with fallback
        print(f"启用多轮回退搜索", file=sys.stderr)
        if not args.no_expand:
            expanded = expander.get_search_terms(args.query, "B")
            print(f"关键词扩展: {', '.join(expanded[:3])}", file=sys.stderr)

        multi_searcher = MultiRoundSearcher(searcher, expander, reranker, logger)
        papers, metadata = multi_searcher.search(
            query=args.query,
            max_results=args.max_results,
            with_code=not args.no_code_filter
        )

        # Apply strict code filter if requested
        if args.require_code:
            papers = [p for p in papers if p.get('code_urls')]
            metadata['returned'] = len(papers)

    else:
        # Single search (legacy mode)
        metadata = {
            "original_query": args.query,
            "expanded_terms": expander.get_search_terms(args.query, "B"),
            "rounds_executed": 1,
            "fallback_triggered": False
        }

        # Set date range
        date_from = None
        date_to = None
        if args.year_from or args.year_to:
            date_from = datetime(args.year_from or 2000, 1, 1) if args.year_from else None
            date_to = datetime(args.year_to or datetime.now().year, 12, 31) if args.year_to else None
        else:
            # Default: last 6 months
            date_from, date_to = searcher.get_default_time_range(6)
            print(f"默认时间范围: {date_from.strftime('%Y-%m-%d')} ~ {date_to.strftime('%Y-%m-%d')}", file=sys.stderr)

        # Build query
        query = searcher.build_query(
            query=args.query,
            categories=args.categories,
            author=args.author,
            title_only=args.title_only,
            with_code=not args.no_code_filter
        )

        print(f"查询: {query}", file=sys.stderr)

        # Map sort option
        sort_map = {
            'relevance': 'relevance',
            'submitted': 'submittedDate',
            'updated': 'lastUpdatedDate'
        }

        # Execute search
        papers = searcher.search(
            query=query,
            max_results=args.max_results,
            sort_by=sort_map[args.sort],
            sort_order='descending',
            require_code=args.require_code,
            date_from=date_from,
            date_to=date_to
        )

        # Rerank if enabled
        if not args.no_rerank:
            expanded_terms = expander.get_search_terms(args.query, "B")
            papers = reranker.rerank(papers, args.query, expanded_terms, args.max_results)

    # Add citation counts if requested
    if args.citations:
        papers = searcher.add_citations(papers)

    # Output
    if args.output:
        # Save to file
        output = {
            'query': args.query,
            'total': len(papers),
            'metadata': metadata,
            'results': papers
        }
        with open(args.output, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"结果已保存到 {args.output}", file=sys.stderr)
    elif args.json:
        # Full JSON output
        output = {
            'query': args.query,
            'total': len(papers),
            'metadata': metadata,
            'results': papers
        }
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        # Concise summary (default)
        print_summary(papers, args.query, metadata)

    # Summary stats
    papers_with_code = sum(1 for p in papers if p.get('has_code') or p.get('code_urls'))
    print(f"统计: {len(papers)} 篇论文，{papers_with_code} 篇有代码", file=sys.stderr)

    # Generate report if requested
    if args.report:
        from generate_report import generate_report, save_report

        report = generate_report(papers, args.query, metadata, args.top_n or 3)

        if args.vault:
            vault_path = Path(args.vault)
            output_path = save_report(report, args.query, vault_path, args.project)
            print(f"\n研究报告已保存到: {output_path}", file=sys.stderr)
        else:
            # Print to stdout
            print("\n" + "=" * 60)
            print(report)

    # Auto-generate notes for top-N papers if requested
    if args.top_n and args.mode and args.vault:
        import subprocess

        vault_path = Path(args.vault)
        paper_to_obsidian = Path.home() / ".claude/skills/standard/paper-to-obsidian/scripts/generate_notes.py"

        if not paper_to_obsidian.exists():
            print(f"警告: paper-to-obsidian 未安装: {paper_to_obsidian}", file=sys.stderr)
        else:
            # Select top N papers
            top_papers = papers[:args.top_n]
            top_ids = [p['arxiv_id'] for p in top_papers]
            ids_str = ','.join(top_ids)

            print(f"\n为 Top {args.top_n} 论文生成 {args.mode} 笔记...", file=sys.stderr)

            cmd = [
                sys.executable,
                str(paper_to_obsidian),
                '--arxiv', ids_str,
                '--mode', args.mode,
                '--vault', str(vault_path),
            ]
            if args.project:
                cmd.extend(['--project', args.project])

            try:
                subprocess.run(cmd, check=True)
            except subprocess.CalledProcessError as e:
                print(f"生成笔记失败: {e}", file=sys.stderr)

    # Obsidian integration: write notes to vault
    if args.obsidian and args.vault:
        from generate_note import ObsidianNoteGenerator, calculate_relevance

        vault_path = Path(args.vault)
        output_dir = vault_path / "Papers" / "_inbox"
        output_dir.mkdir(parents=True, exist_ok=True)

        generator = ObsidianNoteGenerator()
        generated_count = 0

        print(f"\n写入 Obsidian Vault: {output_dir}", file=sys.stderr)

        for paper in papers:
            # Generate note
            note = generator.generate(
                paper,
                status="to-read",
                relevance=args.note_relevance,
                related_project=args.project
            )

            # Determine filename
            arxiv_id = paper.get('arxiv_id', 'unknown')
            filename = f"{arxiv_id}.md"
            output_path = output_dir / filename

            # Write note
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(note)

            generated_count += 1

        print(f"已生成 {generated_count} 篇笔记到 Papers/_inbox/", file=sys.stderr)
        if args.project:
            print(f"关联项目: {args.project}", file=sys.stderr)


if __name__ == '__main__':
    main()
