#!/usr/bin/env python3
"""
arXiv PDF Download Tool

Download PDF files and metadata from arXiv.
"""

import sys
import os
import argparse
import json
import time
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Optional, Dict, Any
from pathlib import Path


# arXiv API base URL
ARXIV_API_URL = "http://export.arxiv.org/api/query"
ARXIV_PDF_URL = "https://arxiv.org/pdf/{}.pdf"


class ArxivDownloader:
    """Download papers from arXiv."""

    def __init__(self, output_dir: str = "./papers", delay: float = 3.0):
        """
        Initialize downloader.

        Args:
            output_dir: Directory to save PDFs
            delay: Delay between API requests
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.delay = delay
        self.last_request = 0

    def download(
        self,
        arxiv_id: str,
        download_pdf: bool = True
    ) -> Optional[Dict[str, Any]]:
        """
        Download paper metadata and optionally PDF.

        Args:
            arxiv_id: arXiv paper ID (e.g., 2301.07041 or 2301.07041v2)
            download_pdf: Whether to download the PDF file

        Returns:
            Dictionary with paper metadata and paths
        """
        # Clean arxiv ID
        arxiv_id = self._clean_id(arxiv_id)

        # Get metadata first
        print(f"Fetching metadata for {arxiv_id}...", file=sys.stderr)
        metadata = self._fetch_metadata(arxiv_id)

        if not metadata:
            print(f"Error: Could not fetch metadata for {arxiv_id}", file=sys.stderr)
            return None

        # Download PDF if requested
        pdf_path = None
        if download_pdf:
            print(f"Downloading PDF for {arxiv_id}...", file=sys.stderr)
            pdf_path = self._download_pdf(arxiv_id)

            if pdf_path:
                metadata['pdf_path'] = str(pdf_path)
                print(f"PDF saved to: {pdf_path}", file=sys.stderr)
            else:
                print(f"Warning: Could not download PDF", file=sys.stderr)

        # Generate BibTeX
        metadata['bibtex'] = self._generate_bibtex(metadata)

        # Save metadata
        meta_path = self.output_dir / f"{arxiv_id}_meta.json"
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)
        metadata['meta_path'] = str(meta_path)
        print(f"Metadata saved to: {meta_path}", file=sys.stderr)

        return metadata

    def _clean_id(self, arxiv_id: str) -> str:
        """Clean and normalize arXiv ID."""
        # Remove arXiv: prefix if present
        arxiv_id = re.sub(r'^arXiv:', '', arxiv_id, flags=re.IGNORECASE)
        # Remove URL prefix if present
        arxiv_id = re.sub(r'.*/abs/', '', arxiv_id)
        # Remove .pdf suffix
        arxiv_id = re.sub(r'\.pdf$', '', arxiv_id)
        return arxiv_id.strip()

    def _fetch_metadata(self, arxiv_id: str) -> Optional[Dict[str, Any]]:
        """Fetch paper metadata from arXiv API."""
        # Rate limiting
        elapsed = time.time() - self.last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        url = f"{ARXIV_API_URL}?id_list={arxiv_id}&max_results=1"

        try:
            self.last_request = time.time()
            with urllib.request.urlopen(url, timeout=30) as response:
                xml_data = response.read().decode('utf-8')

            return self._parse_metadata(xml_data, arxiv_id)

        except urllib.error.URLError as e:
            print(f"Error fetching metadata: {e}", file=sys.stderr)
            return None
        except Exception as e:
            print(f"Error parsing metadata: {e}", file=sys.stderr)
            return None

    def _parse_metadata(self, xml_data: str, arxiv_id: str) -> Optional[Dict[str, Any]]:
        """Parse arXiv API XML response."""
        ns = {
            'atom': 'http://www.w3.org/2005/Atom',
            'arxiv': 'http://arxiv.org/schemas/atom'
        }

        try:
            root = ET.fromstring(xml_data)
            entry = root.find('atom:entry', ns)

            if entry is None:
                return None

            # Get basic metadata
            title = entry.findtext('atom:title', '', ns).strip().replace('\n', ' ')
            summary = entry.findtext('atom:summary', '', ns).strip().replace('\n', ' ')

            # Get authors
            authors = []
            for author in entry.findall('atom:author', ns):
                name = author.findtext('atom:name', '', ns)
                if name:
                    authors.append(name)

            # Get categories
            categories = []
            primary_category = ''
            for cat in entry.findall('atom:category', ns):
                term = cat.get('term')
                if term:
                    categories.append(term)

            primary_cat = entry.find('arxiv:primary_category', ns)
            if primary_cat is not None:
                primary_category = primary_cat.get('term', '')

            # Get dates
            published = entry.findtext('atom:published', '', ns)
            updated = entry.findtext('atom:updated', '', ns)

            # Get optional fields
            doi = entry.findtext('arxiv:doi', '', ns)
            journal_ref = entry.findtext('arxiv:journal_ref', '', ns)
            comment = entry.findtext('arxiv:comment', '', ns)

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
                'pdf_url': ARXIV_PDF_URL.format(arxiv_id),
                'abs_url': f"https://arxiv.org/abs/{arxiv_id}"
            }

        except ET.ParseError as e:
            print(f"XML parsing error: {e}", file=sys.stderr)
            return None

    def _download_pdf(self, arxiv_id: str) -> Optional[Path]:
        """Download PDF file from arXiv."""
        url = ARXIV_PDF_URL.format(arxiv_id)
        pdf_path = self.output_dir / f"{arxiv_id}.pdf"

        try:
            # Rate limiting
            elapsed = time.time() - self.last_request
            if elapsed < self.delay:
                time.sleep(self.delay - elapsed)

            self.last_request = time.time()

            req = urllib.request.Request(url)
            req.add_header('User-Agent', 'arxiv-researcher/1.0')

            with urllib.request.urlopen(req, timeout=60) as response:
                pdf_data = response.read()

            with open(pdf_path, 'wb') as f:
                f.write(pdf_data)

            return pdf_path

        except urllib.error.URLError as e:
            print(f"Error downloading PDF: {e}", file=sys.stderr)
            return None
        except Exception as e:
            print(f"Error saving PDF: {e}", file=sys.stderr)
            return None

    def _generate_bibtex(self, metadata: Dict[str, Any]) -> str:
        """Generate BibTeX citation."""
        # Generate citation key
        authors = metadata.get('authors', [])
        if authors:
            first_author = authors[0].split()[-1].lower()
            first_author = re.sub(r'[^a-z]', '', first_author)
        else:
            first_author = 'unknown'

        year = metadata.get('published', '')[:4] or 'xxxx'
        title_words = re.findall(r'\b[a-zA-Z]{4,}\b', metadata.get('title', ''))
        keyword = title_words[0].lower() if title_words else 'paper'

        citation_key = f"{first_author}{year}{keyword}"

        # Build BibTeX
        lines = [f"@misc{{{citation_key},"]

        # Title
        title = metadata.get('title', '')
        title = self._protect_title(title)
        lines.append(f"  title={{{title}}},")

        # Authors
        if authors:
            author_str = ' and '.join(authors)
            lines.append(f"  author={{{author_str}}},")

        # Year
        if year:
            lines.append(f"  year={{{year}}},")

        # Eprint
        lines.append(f"  eprint={{{metadata.get('arxiv_id', '')}}},")
        lines.append(f"  archiveprefix={{arXiv}},")

        # DOI if available
        if metadata.get('doi'):
            lines.append(f"  doi={{{metadata['doi']}}},")

        # Remove trailing comma
        if lines[-1].endswith(','):
            lines[-1] = lines[-1][:-1]

        lines.append('}')

        return '\n'.join(lines)

    def _protect_title(self, title: str) -> str:
        """Protect capitalization in title for BibTeX."""
        protected_words = [
            'DNA', 'RNA', 'CRISPR', 'COVID', 'HIV', 'AIDS', 'AlphaFold',
            'Python', 'AI', 'ML', 'GPU', 'CPU', 'USA', 'UK', 'EU',
            'BERT', 'GPT', 'LLM', 'NLP', 'CNN', 'RNN', 'LSTM',
            'Transformer', 'Attention', 'BERT', 'RoBERTa', 'T5', 'BART'
        ]

        for word in protected_words:
            title = re.sub(rf'\b{word}\b', f'{{{word}}}', title, flags=re.IGNORECASE)

        return title


def main():
    """Command-line interface."""
    parser = argparse.ArgumentParser(
        description='Download PDF and metadata from arXiv',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  # Download paper with PDF
  python download_pdf.py 2301.07041

  # Download to specific directory
  python download_pdf.py 2301.07041 --output ~/Research/papers

  # Get metadata only
  python download_pdf.py 2301.07041 --meta-only
        '''
    )

    parser.add_argument('arxiv_id', help='arXiv paper ID (e.g., 2301.07041)')
    parser.add_argument('--output', '-o', default='./papers',
                        help='Output directory (default: ./papers)')
    parser.add_argument('--no-pdf', '--meta-only', action='store_true',
                        help='Skip PDF download, only get metadata')

    args = parser.parse_args()

    # Download paper
    downloader = ArxivDownloader(output_dir=args.output)
    result = downloader.download(
        arxiv_id=args.arxiv_id,
        download_pdf=not args.no_pdf
    )

    if result:
        # Print summary
        print("\n" + "=" * 60, file=sys.stderr)
        print(f"Title: {result.get('title', 'N/A')}", file=sys.stderr)
        print(f"Authors: {', '.join(result.get('authors', []))}", file=sys.stderr)
        print(f"Published: {result.get('published', 'N/A')}", file=sys.stderr)
        print(f"Categories: {', '.join(result.get('categories', []))}", file=sys.stderr)
        if result.get('pdf_path'):
            print(f"PDF: {result['pdf_path']}", file=sys.stderr)
        print("=" * 60, file=sys.stderr)

        # Output JSON
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        sys.exit(1)


if __name__ == '__main__':
    main()
