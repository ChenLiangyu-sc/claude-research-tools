#!/usr/bin/env python3
"""
Obsidian Note Generator - Updated for Obsidian Architecture Integration

Generate Obsidian-compatible Markdown notes from arXiv papers.
Supports the Claude Code + Obsidian collaboration architecture.
"""

import sys
import os
import argparse
import json
import re
from typing import Optional, Dict, Any, List
from pathlib import Path
from datetime import datetime

# Import from download_pdf for metadata fetching
try:
    from download_pdf import ArxivDownloader
except ImportError:
    # If running from different directory
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from download_pdf import ArxivDownloader
    except ImportError:
        ArxivDownloader = None


def calculate_relevance(rerank_score: Optional[float]) -> str:
    """
    Calculate relevance from rerank_score.

    Mapping:
    - rerank_score >= 0.7 -> high
    - 0.4 <= rerank_score < 0.7 -> medium
    - rerank_score < 0.4 -> low
    """
    if rerank_score is None:
        return "medium"
    if rerank_score >= 0.7:
        return "high"
    elif rerank_score >= 0.4:
        return "medium"
    else:
        return "low"


class ObsidianNoteGenerator:
    """Generate Obsidian-compatible notes from paper metadata."""

    def __init__(self, template_path: Optional[str] = None):
        """
        Initialize generator.

        Args:
            template_path: Path to custom template file
        """
        self.template_path = template_path
        self.template = None

        if template_path and os.path.exists(template_path):
            with open(template_path, 'r', encoding='utf-8') as f:
                self.template = f.read()

    def generate(
        self,
        metadata: Dict[str, Any],
        content: Optional[Dict[str, Any]] = None,
        status: str = "to-read",
        relevance: str = "auto",
        related_project: str = ""
    ) -> str:
        """
        Generate Obsidian note from paper metadata.

        Args:
            metadata: Paper metadata dictionary
            content: Optional extracted content
            status: Paper reading status (to-read/reading/done/archived)
            relevance: relevance level (auto/high/medium/low)
            related_project: Related project name

        Returns:
            Markdown formatted note
        """
        # Calculate relevance if auto
        if relevance == "auto":
            relevance = calculate_relevance(metadata.get('rerank_score'))

        if self.template:
            return self._fill_template(metadata, content, status, relevance, related_project)
        else:
            return self._generate_default(metadata, content, status, relevance, related_project)

    def _generate_default(
        self,
        metadata: Dict[str, Any],
        content: Optional[Dict[str, Any]],
        status: str,
        relevance: str,
        related_project: str
    ) -> str:
        """Generate note using default template."""
        # Build frontmatter
        frontmatter = self._build_frontmatter(metadata, status, relevance, related_project)

        # Build title
        title = metadata.get('title', 'Untitled Paper')

        # Build info callout
        info_callout = self._build_info_callout(metadata)

        # Build abstract section
        abstract = metadata.get('abstract', 'No abstract available.')
        if content and content.get('abstract'):
            abstract = content['abstract']

        # Build sections based on extracted content
        sections = []
        if content and content.get('sections'):
            sections = self._build_content_sections(content)

        # Build BibTeX
        bibtex = metadata.get('bibtex', self._generate_bibtex(metadata))

        # Assemble note
        note_parts = [
            frontmatter,
            f"# {title}",
            "",
            info_callout,
            "",
            "## 核心贡献",
            "",
            "> [!abstract] 摘要",
            f"> {abstract}",
            "",
        ]

        # Add "与我的需求相关" section (important for project workflow)
        note_parts.extend([
            "## 与我的需求相关",
            "",
            "> [!important] 为什么这篇论文对我有用",
            "> *待分析*",
            "",
        ])

        # Add "可借鉴的点" section
        note_parts.extend([
            "## 可借鉴的点",
            "",
            "1. *待补充*",
            "2. *待补充*",
            "3. *待补充*",
            "",
        ])

        # Add code resources section if available
        code_urls = metadata.get('code_urls', [])
        if code_urls:
            note_parts.extend([
                "## 代码资源",
                "",
                "> [!tip] 代码链接",
            ])
            for url in code_urls:
                note_parts.append(f"> - [{url}]({url})")
            note_parts.append("")

        # Add content sections if available
        if sections:
            note_parts.extend([
                "## 关键内容",
                "",
                "### 方法",
                "",
                "> [!note] 方法概述",
                "> *阅读后填写*",
                "",
                "### 实验",
                "",
                "*实验结果*",
                "",
            ])

        # Add experiment section placeholder
        note_parts.extend([
            "## 实验结果",
            "",
            "### 数据集",
            "*待填写*",
            "",
            "### 主要结果",
            "",
            "| Method | Metric 1 | Metric 2 |",
            "|--------|----------|----------|",
            "| This Paper | - | - |",
            "",
        ])

        # Add personal notes section
        note_parts.extend([
            "## 个人笔记",
            "",
            "### 优点",
            "- ",
            "",
            "### 局限",
            "- ",
            "",
            "### 洞察",
            "- ",
            "",
        ])

        # Add related papers section
        note_parts.extend([
            "## 相关论文",
            "",
            "- [[相关论文1]]",
            "- [[相关论文2]]",
            "",
        ])

        # Add BibTeX
        note_parts.extend([
            "## BibTeX",
            "",
            "```bibtex",
            bibtex,
            "```"
        ])

        return '\n'.join(note_parts)

    def _build_frontmatter(
        self,
        metadata: Dict[str, Any],
        status: str,
        relevance: str,
        related_project: str
    ) -> str:
        """Build YAML frontmatter according to Obsidian architecture."""
        # Build tags from categories
        tags = []
        categories = metadata.get('categories', [])
        for cat in categories[:3]:  # Limit to 3 categories
            tags.append(cat.lower().replace('.', '-'))

        # Build keywords (same as tags for now)
        keywords = tags.copy()

        # Build authors list
        authors = metadata.get('authors', [])
        if isinstance(authors, list):
            authors_str = json.dumps(authors, ensure_ascii=False)
        else:
            authors_str = f'["{authors}"]'

        # Get code_urls
        code_urls = metadata.get('code_urls', [])
        code_urls_str = json.dumps(code_urls, ensure_ascii=False) if code_urls else "[]"

        # Get primary_category
        primary_category = metadata.get('primary_category', '')

        # Get rerank_score
        rerank_score = metadata.get('rerank_score')

        # Build URL (use abs_url if available, otherwise construct from arxiv_id)
        arxiv_id = metadata.get('arxiv_id', '')
        if metadata.get('abs_url'):
            url = metadata['abs_url']
        elif arxiv_id:
            url = f"https://arxiv.org/abs/{arxiv_id}"
        else:
            url = metadata.get('pdf_url', '')

        lines = [
            '---',
            'type: paper',
            f'title: "{self._escape_yaml(metadata.get("title", ""))}"',
            f'authors: {authors_str}',
            f'date: {datetime.now().strftime("%Y-%m-%d")}',
            f'tags: {json.dumps(tags, ensure_ascii=False)}',
            f'status: {status}',
            f'relevance: {relevance}',
            f'url: {url}',
            f'related_project: "{related_project}"',
            f'keywords: {json.dumps(keywords, ensure_ascii=False)}',
        ]

        # Add extended fields
        if arxiv_id:
            lines.append(f'arxiv_id: {arxiv_id}')
        if code_urls:
            lines.append(f'code_urls: {code_urls_str}')
        if primary_category:
            lines.append(f'primary_category: {primary_category}')
        if rerank_score is not None:
            lines.append(f'rerank_score: {rerank_score}')

        lines.extend([
            '---',
            ''
        ])

        return '\n'.join(lines)

    def _escape_yaml(self, text: str) -> str:
        """Escape special characters for YAML."""
        if not text:
            return ""
        # Escape quotes and backslashes
        text = text.replace('\\', '\\\\').replace('"', '\\"')
        return text

    def _build_info_callout(self, metadata: Dict[str, Any]) -> str:
        """Build info callout with paper details."""
        lines = ['> [!info] 论文信息']

        # arXiv link
        arxiv_id = metadata.get('arxiv_id', '')
        if arxiv_id:
            lines.append(f'> - **arXiv**: [{arxiv_id}](https://arxiv.org/abs/{arxiv_id})')

        # PDF link
        if metadata.get('pdf_url'):
            lines.append(f'> - **PDF**: [下载]({metadata["pdf_url"]})')

        # Authors
        authors = metadata.get('authors', [])
        if authors:
            if isinstance(authors, list):
                author_str = ', '.join(authors[:5])
                if len(authors) > 5:
                    author_str += f' 等 ({len(authors)} 人)'
            else:
                author_str = authors
            lines.append(f'> - **作者**: {author_str}')

        # Publication date
        if metadata.get('published'):
            lines.append(f'> - **发布时间**: {metadata["published"]}')

        # Primary category
        if metadata.get('primary_category'):
            lines.append(f'> - **主要类别**: {metadata["primary_category"]}')

        # DOI if available
        if metadata.get('doi'):
            lines.append(f'> - **DOI**: [{metadata["doi"]}](https://doi.org/{metadata["doi"]})')

        # Journal reference if available
        if metadata.get('journal_ref'):
            lines.append(f'> - **期刊**: {metadata["journal_ref"]}')

        return '\n'.join(lines)

    def _build_content_sections(self, content: Dict[str, Any]) -> List[str]:
        """Build sections from extracted content."""
        sections = []

        if content.get('sections'):
            for section_name, section_content in content['sections'].items():
                # Skip references and acknowledgments
                if section_name.lower() in ['references', 'acknowledgments']:
                    continue

                sections.append(f"### {section_name}")
                sections.append("")
                # Truncate long sections
                if len(section_content) > 500:
                    section_content = section_content[:500] + "..."
                sections.append(section_content)
                sections.append("")

        return sections

    def _generate_bibtex(self, metadata: Dict[str, Any]) -> str:
        """Generate BibTeX entry."""
        # Generate citation key
        authors = metadata.get('authors', [])
        if authors:
            if isinstance(authors, list):
                first_author = authors[0].split()[-1].lower()
            else:
                first_author = authors.split()[-1].lower()
            first_author = re.sub(r'[^a-z]', '', first_author)
        else:
            first_author = 'unknown'

        year = metadata.get('published', '')[:4] or 'xxxx'
        title_words = re.findall(r'\b[a-zA-Z]{4,}\b', metadata.get('title', ''))
        keyword = title_words[0].lower() if title_words else 'paper'

        citation_key = f"{first_author}{year}{keyword}"

        # Build BibTeX
        lines = [f"@misc{{{citation_key},"]

        if isinstance(authors, list):
            author_str = ' and '.join(authors)
        else:
            author_str = authors
        lines.append(f"  author={{{author_str}}},")

        lines.append(f"  title={{{metadata.get('title', '')}}},")
        lines.append(f"  year={{{year}}},")
        lines.append(f"  eprint={{{metadata.get('arxiv_id', '')}}},")
        lines.append(f"  archiveprefix={{arXiv}}")

        lines.append('}')

        return '\n'.join(lines)

    def _fill_template(
        self,
        metadata: Dict[str, Any],
        content: Optional[Dict[str, Any]],
        status: str,
        relevance: str,
        related_project: str
    ) -> str:
        """Fill custom template with paper data."""
        template = self.template

        # Calculate relevance if auto
        if relevance == "auto":
            relevance = calculate_relevance(metadata.get('rerank_score'))

        # Replace placeholders
        replacements = {
            '{{title}}': metadata.get('title', ''),
            '{{arxiv_id}}': metadata.get('arxiv_id', ''),
            '{{authors}}': ', '.join(metadata.get('authors', [])),
            '{{authors_json}}': json.dumps(metadata.get('authors', []), ensure_ascii=False),
            '{{abstract}}': metadata.get('abstract', ''),
            '{{published}}': metadata.get('published', ''),
            '{{pdf_url}}': metadata.get('pdf_url', ''),
            '{{abs_url}}': metadata.get('abs_url', f"https://arxiv.org/abs/{metadata.get('arxiv_id', '')}"),
            '{{url}}': metadata.get('abs_url', f"https://arxiv.org/abs/{metadata.get('arxiv_id', '')}"),
            '{{status}}': status,
            '{{relevance}}': relevance,
            '{{related_project}}': related_project,
            '{{date}}': datetime.now().strftime('%Y-%m-%d'),
            '{{created}}': datetime.now().strftime('%Y-%m-%d'),
            '{{bibtex}}': metadata.get('bibtex', self._generate_bibtex(metadata)),
            '{{code_urls}}': json.dumps(metadata.get('code_urls', []), ensure_ascii=False),
            '{{primary_category}}': metadata.get('primary_category', ''),
            '{{rerank_score}}': str(metadata.get('rerank_score', '')),
        }

        for placeholder, value in replacements.items():
            template = template.replace(placeholder, value)

        return template


def main():
    """Command-line interface."""
    parser = argparse.ArgumentParser(
        description='生成符合 Obsidian 架构的论文笔记',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例:
  # 从 arXiv ID 生成笔记
  python generate_note.py --arxiv-id 2301.07041 --output ~/obsidian/Papers/_inbox

  # 从搜索结果 JSON 生成（一步到位）
  python generate_note.py --meta search_results.json --obsidian --vault ~/obsidian

  # 指定项目和相关性
  python generate_note.py --meta paper.json --project "rag-system" --relevance high

  # 批量生成（配合 search_papers.py）
  python search_papers.py "RAG" --json | python generate_note.py --stdin --obsidian --vault ~/obsidian
        '''
    )

    # Input options
    input_group = parser.add_argument_group('输入选项')
    input_group.add_argument('--arxiv-id', metavar='ID',
                             help='arXiv 论文 ID')
    input_group.add_argument('--meta', metavar='FILE',
                             help='元数据 JSON 文件（来自 search_papers.py 或 download_pdf.py）')
    input_group.add_argument('--content', metavar='FILE',
                             help='内容 JSON 文件（来自 extract_content.py）')
    input_group.add_argument('--stdin', action='store_true',
                             help='从 stdin 读取 JSON（支持批量）')

    # Obsidian integration options
    obsidian_group = parser.add_argument_group('Obsidian 集成')
    obsidian_group.add_argument('--obsidian', action='store_true',
                                help='生成符合 Obsidian 架构的笔记')
    obsidian_group.add_argument('--vault', metavar='PATH',
                                help='Obsidian Vault 路径')
    obsidian_group.add_argument('--project', metavar='NAME', default='',
                                help='关联的项目名称')
    obsidian_group.add_argument('--relevance', choices=['auto', 'high', 'medium', 'low'],
                                default='auto',
                                help='相关性评估（默认: auto，根据 rerank_score 自动）')

    # Output options
    output_group = parser.add_argument_group('输出选项')
    output_group.add_argument('--output', '-o', metavar='DIR',
                              help='输出目录（默认: 当前目录或 Vault/Papers/_inbox）')
    output_group.add_argument('--template', metavar='FILE',
                              help='自定义模板文件')
    output_group.add_argument('--status', choices=['to-read', 'reading', 'done', 'archived'],
                              default='to-read',
                              help='阅读状态（默认: to-read）')
    output_group.add_argument('--filename', metavar='NAME',
                              help='自定义文件名')

    args = parser.parse_args()

    # Validate input
    if not args.arxiv_id and not args.meta and not args.stdin:
        parser.error("需要 --arxiv-id、--meta 或 --stdin")

    # Determine output directory
    if args.vault:
        vault_path = Path(args.vault)
        output_dir = vault_path / "Papers" / "_inbox"
    elif args.output:
        output_dir = Path(args.output)
    else:
        output_dir = Path(".")

    output_dir.mkdir(parents=True, exist_ok=True)

    # Get metadata list (support batch)
    metadata_list = []

    if args.stdin:
        # Read from stdin
        try:
            stdin_data = json.load(sys.stdin)
            # Handle both single paper and search results
            if isinstance(stdin_data, list):
                metadata_list = stdin_data
            elif isinstance(stdin_data, dict):
                if 'results' in stdin_data:
                    metadata_list = stdin_data['results']
                else:
                    metadata_list = [stdin_data]
        except json.JSONDecodeError as e:
            print(f"JSON 解析错误: {e}", file=sys.stderr)
            sys.exit(1)

    elif args.meta:
        try:
            with open(args.meta, 'r', encoding='utf-8') as f:
                meta_data = json.load(f)
            if isinstance(meta_data, list):
                metadata_list = meta_data
            elif isinstance(meta_data, dict) and 'results' in meta_data:
                metadata_list = meta_data['results']
            else:
                metadata_list = [meta_data]
        except Exception as e:
            print(f"读取元数据文件错误: {e}", file=sys.stderr)
            sys.exit(1)

    elif args.arxiv_id and ArxivDownloader:
        print(f"获取 {args.arxiv_id} 的元数据...", file=sys.stderr)
        downloader = ArxivDownloader()
        metadata = downloader._fetch_metadata(args.arxiv_id)
        if not metadata:
            print(f"错误: 无法获取 {args.arxiv_id} 的元数据", file=sys.stderr)
            sys.exit(1)
        metadata_list = [metadata]

    elif args.arxiv_id:
        print("错误: download_pdf 模块不可用，请使用 --meta", file=sys.stderr)
        sys.exit(1)

    # Get content
    content = None
    if args.content:
        try:
            with open(args.content, 'r', encoding='utf-8') as f:
                content = json.load(f)
        except Exception as e:
            print(f"读取内容文件错误: {e}", file=sys.stderr)

    # Generate notes
    generator = ObsidianNoteGenerator(template_path=args.template)
    generated_files = []

    for metadata in metadata_list:
        note = generator.generate(
            metadata,
            content=content,
            status=args.status,
            relevance=args.relevance,
            related_project=args.project
        )

        # Determine output filename
        if args.filename and len(metadata_list) == 1:
            filename = args.filename
        else:
            # Use arxiv_id as filename
            arxiv_id = metadata.get('arxiv_id', 'unknown')
            # Clean for filename
            filename = f"{arxiv_id}.md"

        output_path = output_dir / filename

        # Write note
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(note)

        generated_files.append(str(output_path))
        print(f"生成: {output_path}", file=sys.stderr)

    # Summary
    print(f"\n完成: 生成 {len(generated_files)} 篇笔记", file=sys.stderr)
    if args.project:
        print(f"关联项目: {args.project}", file=sys.stderr)


if __name__ == '__main__':
    main()
