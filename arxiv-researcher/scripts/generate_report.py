#!/usr/bin/env python3
"""
Search Report Generator

Generate detailed research reports from arXiv search results.
"""

import sys
import os
import argparse
import json
from typing import Dict, Any, List, Optional
from pathlib import Path
from datetime import datetime


SCRIPT_DIR = Path(__file__).parent
TEMPLATES_DIR = SCRIPT_DIR.parent / "templates"


def load_template() -> str:
    """Load report template."""
    template_path = TEMPLATES_DIR / "search_report.md"
    if template_path.exists():
        with open(template_path, 'r', encoding='utf-8') as f:
            return f.read()
    return ""


def generate_report(
    papers: List[Dict[str, Any]],
    query: str,
    metadata: Dict[str, Any],
    top_n: int = 3
) -> str:
    """
    Generate a detailed research report.

    Args:
        papers: List of paper dictionaries
        query: Original search query
        metadata: Search metadata
        top_n: Number of top papers to highlight

    Returns:
        Markdown formatted report
    """
    lines = []

    # Header
    date = datetime.now().strftime('%Y-%m-%d %H:%M')
    keywords = metadata.get('expanded_terms', [query])[:5]
    keywords_str = ', '.join(keywords) if keywords else query

    time_range = "最近 6 个月"
    if metadata.get('final_round', 1) > 1:
        time_range = f"扩展搜索 (Round {metadata['final_round']})"

    lines.extend([
        f"# {query} 领域论文搜索报告",
        "",
        f"**搜索时间**: {date}",
        f"**搜索关键词**: {keywords_str}",
        f"**搜索范围**: {time_range}",
        f"**搜索轮次**: {metadata.get('final_round', 1)}",
        f"**找到论文**: {len(papers)} 篇",
        "",
        "---",
        "",
        "## 论文列表",
        "",
    ])

    # Papers list
    for i, paper in enumerate(papers, 1):
        score = paper.get('rerank_score', 0)
        recommended = score >= 0.7

        # Title with recommendation marker
        if recommended:
            title_line = f"### {i}. {paper['title']} (⭐⭐⭐ 强烈推荐)"
        elif paper.get('code_urls'):
            title_line = f"### {i}. {paper['title']} (⭐⭐ 推荐)"
        else:
            title_line = f"### {i}. {paper['title']}"

        lines.append(title_line)

        # Paper info
        arxiv_id = paper.get('arxiv_id', '')
        lines.append(f"- **arXiv**: [{arxiv_id}](https://arxiv.org/abs/{arxiv_id})")

        # Authors
        authors = paper.get('authors', [])
        if authors:
            author_str = ', '.join(authors[:3])
            if len(authors) > 3:
                author_str += f" 等 ({len(authors)} 人)"
            lines.append(f"- **作者**: {author_str}")

        lines.append(f"- **发布**: {paper.get('published', 'N/A')}")
        lines.append(f"- **评分**: {score:.3f}")

        # Code
        code_urls = paper.get('code_urls', [])
        if code_urls:
            lines.append(f"- **代码**: {code_urls[0]}")

        # Core contribution placeholder
        lines.append("- **核心贡献**: *待分析*")

        # Abstract preview
        abstract = paper.get('abstract', '')
        preview = abstract[:200] + '...' if len(abstract) > 200 else abstract
        lines.append(f"- **摘要**: {preview}")
        lines.append("")

    # Statistics
    lines.extend([
        "---",
        "",
        "## 统计摘要",
        "",
    ])

    code_count = sum(1 for p in papers if p.get('code_urls'))
    scores = [p.get('rerank_score', 0) for p in papers]
    avg_score = sum(scores) / len(scores) if scores else 0

    # Category stats
    from collections import Counter
    categories = []
    for p in papers:
        categories.extend(p.get('categories', []))
    cat_counts = Counter(categories)
    cat_stats = ', '.join([f"{cat} ({count})" for cat, count in cat_counts.most_common(5)])

    lines.append(f"- 有代码论文: {code_count}/{len(papers)}")
    lines.append(f"- 平均评分: {avg_score:.3f}")
    lines.append(f"- 主要类别: {cat_stats}")
    lines.append("")

    # Top recommendations
    lines.extend([
        "## 推荐阅读",
        "",
        "根据相关性评分，推荐优先阅读：",
        "",
    ])

    top_papers = sorted(papers, key=lambda x: x.get('rerank_score', 0), reverse=True)[:top_n]
    for i, paper in enumerate(top_papers, 1):
        score = paper.get('rerank_score', 0)
        title = paper['title'][:50] + '...' if len(paper['title']) > 50 else paper['title']
        idx = papers.index(paper) + 1
        lines.append(f"{i}. 论文 {idx} ({score:.2f}) - {title}")

    lines.append("")

    # Next steps
    top_ids = [p['arxiv_id'] for p in top_papers]
    top_ids_str = ','.join(top_ids)

    lines.extend([
        "---",
        "",
        "## 下一步操作",
        "",
        "### 生成 QuickView 笔记",
        "",
        "```bash",
        f"# 生成 Top {top_n} 的 QuickView",
        f"python ~/.claude/skills/standard/paper-to-obsidian/scripts/generate_notes.py \\",
        f"  --arxiv {top_ids_str} --mode quick --vault ~/Obsidian",
        "```",
        "",
        "### 生成 DeepDive 笔记",
        "",
        "```bash",
        "# 生成深度笔记",
        "python ~/.claude/skills/standard/paper-to-obsidian/scripts/generate_notes.py \\",
        f"  --arxiv {top_ids_str} --mode deep --vault ~/Obsidian",
        "```",
        "",
        "### 选择特定论文",
        "",
        "```bash",
        "# 替换为感兴趣的论文 arXiv ID",
        "python ~/.claude/skills/standard/paper-to-obsidian/scripts/generate_notes.py \\",
        "  --arxiv 2509.20961,2510.05652 --mode quick --vault ~/Obsidian",
        "```",
        "",
        "---",
        "",
        f"*报告由 arxiv-researcher 生成于 {date}*",
    ])

    return '\n'.join(lines)


def save_report(
    content: str,
    query: str,
    vault_path: Optional[Path] = None,
    project: Optional[str] = None
) -> Path:
    """Save report to file."""
    date_str = datetime.now().strftime('%Y-%m-%d')
    query_slug = query.lower().replace(' ', '-').replace('/', '-')[:30]
    filename = f"{date_str}-{query_slug}-search-report.md"

    if vault_path:
        if project:
            output_dir = vault_path / "Projects" / project / "研究报告"
        else:
            output_dir = vault_path / "System_Files" / "research-reports"
        output_dir.mkdir(parents=True, exist_ok=True)
    else:
        output_dir = Path(".")

    output_path = output_dir / filename

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(content)

    return output_path


def main():
    """Command-line interface."""
    parser = argparse.ArgumentParser(
        description='生成论文搜索报告',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例:
  # 从 JSON 文件生成报告
  python generate_report.py results.json

  # 从 stdin 读取
  python search_papers.py "RAG" --json | python generate_report.py --stdin

  # 保存到 Obsidian
  python generate_report.py results.json --vault ~/Obsidian --project my-project
        '''
    )

    parser.add_argument('json_file', nargs='?', help='搜索结果 JSON 文件')
    parser.add_argument('--stdin', action='store_true', help='从 stdin 读取 JSON')
    parser.add_argument('--top-n', type=int, default=3, help='推荐论文数量 (默认: 3)')
    parser.add_argument('--vault', metavar='PATH', help='Obsidian Vault 路径')
    parser.add_argument('--project', metavar='NAME', help='关联项目名称')
    parser.add_argument('--output', '-o', metavar='FILE', help='输出文件路径')

    args = parser.parse_args()

    # Read data
    if args.stdin:
        try:
            data = json.load(sys.stdin)
        except json.JSONDecodeError as e:
            print(f"JSON 解析错误: {e}", file=sys.stderr)
            sys.exit(1)
    elif args.json_file:
        with open(args.json_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
    else:
        parser.error("需要 JSON 文件或 --stdin")

    # Extract papers and metadata
    if isinstance(data, dict):
        papers = data.get('results', [])
        query = data.get('query', 'unknown')
        metadata = data.get('metadata', {})
    else:
        papers = data
        query = 'search'
        metadata = {}

    if not papers:
        print("没有找到论文", file=sys.stderr)
        sys.exit(1)

    # Generate report
    report = generate_report(papers, query, metadata, args.top_n)

    # Output
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(report)
        print(f"报告已保存到: {output_path}", file=sys.stderr)
    elif args.vault:
        vault_path = Path(args.vault)
        output_path = save_report(report, query, vault_path, args.project)
        print(f"报告已保存到: {output_path}", file=sys.stderr)
    else:
        print(report)


if __name__ == '__main__':
    main()
