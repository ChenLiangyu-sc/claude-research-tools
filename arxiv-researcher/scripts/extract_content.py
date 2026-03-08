#!/usr/bin/env python3
"""
PDF Content Extraction Tool

Extract text, sections, and tables from PDF files.
"""

import sys
import os
import argparse
import json
import re
from typing import Optional, List, Dict, Any, Tuple
from pathlib import Path

# Try to import PDF libraries
try:
    import pdfplumber
    HAS_PDFPLUMBER = True
except ImportError:
    HAS_PDFPLUMBER = False
    print("Warning: pdfplumber not installed. Install with: pip install pdfplumber", file=sys.stderr)

try:
    from pypdf import PdfReader
    HAS_PYPDF = True
except ImportError:
    HAS_PYPDF = False
    print("Warning: pypdf not installed. Install with: pip install pypdf", file=sys.stderr)


class PDFExtractor:
    """Extract content from PDF files."""

    # Common section headers in academic papers
    SECTION_PATTERNS = [
        r'^abstract\s*$',
        r'^introduction\s*$',
        r'^related\s+work\s*$',
        r'^background\s*$',
        r'^preliminaries\s*$',
        r'^method(s)?\s*$',
        r'^approach\s*$',
        r'^methodology\s*$',
        r'^model\s*$',
        r'^architecture\s*$',
        r'^framework\s*$',
        r'^experiments?\s*$',
        r'^experimental\s+setup\s*$',
        r'^results\s*$',
        r'^evaluation\s*$',
        r'^discussion\s*$',
        r'^analysis\s*$',
        r'^conclusion(s)?\s*$',
        r'^future\s+work\s*$',
        r'^limitations\s*$',
        r'^acknowledgments?\s*$',
        r'^references\s*$',
        r'^appendix\s*$',
        r'^supplementary\s*$',
    ]

    def __init__(self, pdf_path: str):
        """
        Initialize extractor.

        Args:
            pdf_path: Path to PDF file
        """
        self.pdf_path = Path(pdf_path)
        if not self.pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

    def extract(
        self,
        pages: Optional[Tuple[int, int]] = None,
        extract_tables: bool = False
    ) -> Dict[str, Any]:
        """
        Extract content from PDF.

        Args:
            pages: Page range as (start, end), 1-indexed
            extract_tables: Whether to extract tables

        Returns:
            Dictionary with extracted content
        """
        if not HAS_PDFPLUMBER:
            raise ImportError("pdfplumber is required for extraction")

        content = {
            'source': str(self.pdf_path),
            'metadata': {},
            'pages': [],
            'full_text': '',
            'sections': {},
            'abstract': '',
            'tables': []
        }

        with pdfplumber.open(self.pdf_path) as pdf:
            # Extract metadata
            content['metadata'] = self._extract_metadata(pdf)

            # Determine page range
            total_pages = len(pdf.pages)
            start_page = (pages[0] - 1) if pages else 0
            end_page = pages[1] if pages else total_pages

            # Extract content from each page
            all_text = []
            for i, page in enumerate(pdf.pages[start_page:end_page], start=pages[0] if pages else 1):
                page_content = self._extract_page(page, i, extract_tables)
                content['pages'].append(page_content)
                all_text.append(page_content['text'])

                if extract_tables and page_content.get('tables'):
                    content['tables'].extend(page_content['tables'])

            content['full_text'] = '\n\n'.join(all_text)

            # Try to detect sections
            content['sections'] = self._detect_sections(content['full_text'])

            # Try to extract abstract
            content['abstract'] = self._extract_abstract(content['full_text'])

        return content

    def _extract_metadata(self, pdf) -> Dict[str, Any]:
        """Extract PDF metadata."""
        metadata = {
            'total_pages': len(pdf.pages),
            'title': '',
            'author': '',
            'subject': '',
            'creator': ''
        }

        # Try pdfplumber metadata
        if hasattr(pdf, 'metadata') and pdf.metadata:
            meta = pdf.metadata
            metadata['title'] = meta.get('Title', '')
            metadata['author'] = meta.get('Author', '')
            metadata['subject'] = meta.get('Subject', '')
            metadata['creator'] = meta.get('Creator', '')

        return metadata

    def _extract_page(
        self,
        page,
        page_num: int,
        extract_tables: bool
    ) -> Dict[str, Any]:
        """Extract content from a single page."""
        page_content = {
            'page': page_num,
            'text': '',
            'tables': []
        }

        # Extract text
        text = page.extract_text() or ''
        page_content['text'] = text

        # Extract tables if requested
        if extract_tables:
            tables = page.extract_tables()
            if tables:
                for j, table in enumerate(tables):
                    if table:
                        page_content['tables'].append({
                            'page': page_num,
                            'table_num': j + 1,
                            'data': table
                        })

        return page_content

    def _detect_sections(self, text: str) -> Dict[str, str]:
        """Detect and extract sections from text."""
        sections = {}

        # Split into lines
        lines = text.split('\n')

        current_section = None
        current_content = []

        for line in lines:
            stripped = line.strip().lower()

            # Check if this line is a section header
            is_header = False
            for pattern in self.SECTION_PATTERNS:
                if re.match(pattern, stripped, re.IGNORECASE):
                    # Save previous section
                    if current_section and current_content:
                        sections[current_section] = '\n'.join(current_content).strip()

                    current_section = stripped.title()
                    current_content = []
                    is_header = True
                    break

            if not is_header and current_section:
                current_content.append(line)

        # Save last section
        if current_section and current_content:
            sections[current_section] = '\n'.join(current_content).strip()

        return sections

    def _extract_abstract(self, text: str) -> str:
        """Extract abstract from text."""
        # Look for abstract section
        abstract_match = re.search(
            r'abstract\s*[\n\r]+(.+?)(?=\n\s*(?:introduction|keywords|1\s|1\.)|\Z)',
            text,
            re.IGNORECASE | re.DOTALL
        )

        if abstract_match:
            abstract = abstract_match.group(1).strip()
            # Clean up abstract
            abstract = re.sub(r'\s+', ' ', abstract)
            return abstract

        return ''


def main():
    """Command-line interface."""
    parser = argparse.ArgumentParser(
        description='Extract text and tables from PDF files',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  # Extract all content
  python extract_content.py paper.pdf

  # Extract specific pages
  python extract_content.py paper.pdf --pages 1-5

  # Extract with tables
  python extract_content.py paper.pdf --tables -o ./content

  # Output as plain text
  python extract_content.py paper.pdf --format txt
        '''
    )

    parser.add_argument('pdf_path', help='Path to PDF file')
    parser.add_argument('--output', '-o', metavar='DIR',
                        help='Output directory')
    parser.add_argument('--format', '-f', choices=['json', 'txt', 'md'],
                        default='json', help='Output format (default: json)')
    parser.add_argument('--pages', '-p', metavar='START-END',
                        help='Page range to extract (e.g., 1-10)')
    parser.add_argument('--tables', '-t', action='store_true',
                        help='Extract tables')

    args = parser.parse_args()

    # Parse page range
    pages = None
    if args.pages:
        try:
            start, end = map(int, args.pages.split('-'))
            pages = (start, end)
        except ValueError:
            print(f"Error: Invalid page range format: {args.pages}", file=sys.stderr)
            sys.exit(1)

    # Extract content
    try:
        extractor = PDFExtractor(args.pdf_path)
        content = extractor.extract(pages=pages, extract_tables=args.tables)
    except Exception as e:
        print(f"Error extracting content: {e}", file=sys.stderr)
        sys.exit(1)

    # Determine output
    if args.output:
        output_dir = Path(args.output)
        output_dir.mkdir(parents=True, exist_ok=True)

        # Generate base filename
        base_name = Path(args.pdf_path).stem

        if args.format == 'json':
            output_path = output_dir / f"{base_name}.json"
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(content, f, indent=2, ensure_ascii=False)
            print(f"Content saved to: {output_path}", file=sys.stderr)

        elif args.format == 'txt':
            output_path = output_dir / f"{base_name}.txt"
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(content['full_text'])
            print(f"Text saved to: {output_path}", file=sys.stderr)

        elif args.format == 'md':
            output_path = output_dir / f"{base_name}.md"
            md_content = format_as_markdown(content)
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(md_content)
            print(f"Markdown saved to: {output_path}", file=sys.stderr)

        # Save tables separately if extracted
        if content.get('tables'):
            tables_path = output_dir / f"{base_name}_tables.json"
            with open(tables_path, 'w', encoding='utf-8') as f:
                json.dump(content['tables'], f, indent=2, ensure_ascii=False)
            print(f"Tables saved to: {tables_path}", file=sys.stderr)

    else:
        # Output to stdout
        if args.format == 'json':
            print(json.dumps(content, indent=2, ensure_ascii=False))
        elif args.format == 'txt':
            print(content['full_text'])
        elif args.format == 'md':
            print(format_as_markdown(content))

    # Summary
    print(f"\nExtracted {len(content['pages'])} pages", file=sys.stderr)
    if content.get('abstract'):
        print(f"Abstract: {content['abstract'][:100]}...", file=sys.stderr)
    if content.get('tables'):
        print(f"Tables found: {len(content['tables'])}", file=sys.stderr)


def format_as_markdown(content: Dict[str, Any]) -> str:
    """Format extracted content as Markdown."""
    lines = []

    # Title
    if content.get('metadata', {}).get('title'):
        lines.append(f"# {content['metadata']['title']}\n")
    else:
        lines.append("# Extracted Content\n")

    # Metadata
    meta = content.get('metadata', {})
    if meta.get('author'):
        lines.append(f"**Author(s):** {meta['author']}\n")
    lines.append(f"**Pages:** {meta.get('total_pages', 'N/A')}\n")

    # Abstract
    if content.get('abstract'):
        lines.append("## Abstract\n")
        lines.append(content['abstract'] + "\n")

    # Sections
    if content.get('sections'):
        lines.append("## Sections\n")
        for section_name, section_content in content['sections'].items():
            lines.append(f"### {section_name}\n")
            lines.append(section_content + "\n")

    # Full text
    lines.append("## Full Text\n")
    lines.append(content['full_text'])

    return '\n'.join(lines)


if __name__ == '__main__':
    main()
