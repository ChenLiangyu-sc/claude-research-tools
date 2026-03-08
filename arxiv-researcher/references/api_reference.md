# arXiv API Reference

## Overview

The arXiv API provides programmatic access to the arXiv paper database. This reference covers the essential endpoints and parameters for paper search and retrieval.

## Base URL

```
http://export.arxiv.org/api/query
```

**Note**: Use `export.arxiv.org` for API access, not the main `arxiv.org` domain.

## Rate Limits

- Minimum 3 seconds between requests
- Bulk access available via AWS S3 for large-scale harvesting
- Be respectful of the service - it's provided free of charge

## Search Parameters

### query (required)

The search query string with field prefixes:

| Prefix | Description | Example |
|--------|-------------|---------|
| `ti:` | Title | `ti:transformer` |
| `au:` | Author | `au:Vaswani` |
| `abs:` | Abstract | `abs:attention mechanism` |
| `cat:` | Category | `cat:cs.CL` |
| `all:` | All fields | `all:language model` |
| `id:` | Paper ID | `id:2301.07041` |

### Boolean Operators

- `AND` - Both conditions must match
- `OR` - Either condition must match
- `ANDNOT` - First must match, second must not

**Examples:**
```
ti:transformer AND cat:cs.CL
au:LeCun OR au:Hinton
ti:neural ANDNOT cat:q-bio
```

### max_results

Maximum number of results to return (default: 10, max: 30000 per query)

### start

Offset for pagination (0-indexed)

### sortBy

Sort method for results:

| Value | Description |
|-------|-------------|
| `relevance` | Sort by relevance to query |
| `lastUpdatedDate` | Sort by last update time |
| `submittedDate` | Sort by submission date |

### sortOrder

Sort direction:

| Value | Description |
|-------|-------------|
| `ascending` | Oldest/least relevant first |
| `descending` | Newest/most relevant first |

## Response Format

The API returns Atom XML with the following structure:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"
      xmlns:arxiv="http://arxiv.org/schemas/atom">
  <totalResults>100</totalResults>
  <startIndex>0</startIndex>
  <itemsPerPage>10</itemsPerPage>

  <entry>
    <id>http://arxiv.org/abs/2301.07041v1</id>
    <updated>2023-01-17T12:00:00Z</updated>
    <published>2023-01-17T12:00:00Z</published>
    <title>Paper Title</title>
    <summary>Abstract text...</summary>
    <author>
      <name>Author Name</name>
    </author>
    <category term="cs.CL" scheme="http://arxiv.org/schemas/atom"/>
    <link href="http://arxiv.org/abs/2301.07041v1" rel="alternate"/>
    <link href="http://arxiv.org/pdf/2301.07041v1" rel="related"/>
    <arxiv:primary_category term="cs.CL"/>
    <arxiv:doi>10.1234/example</arxiv:doi>
    <arxiv:journal_ref>Conference 2023</arxiv:journal_ref>
  </entry>
</feed>
```

## Common Categories

### Computer Science

| Code | Description |
|------|-------------|
| cs.AI | Artificial Intelligence |
| cs.CL | Computation and Language (NLP) |
| cs.CV | Computer Vision |
| cs.LG | Machine Learning |
| cs.NE | Neural and Evolutionary Computing |
| cs.RO | Robotics |
| cs.SE | Software Engineering |
| cs.DS | Data Structures and Algorithms |
| cs.IR | Information Retrieval |

### Statistics

| Code | Description |
|------|-------------|
| stat.ML | Machine Learning |
| stat.CO | Computation |
| stat.TH | Theory |

### Mathematics

| Code | Description |
|------|-------------|
| math.OC | Optimization and Control |
| math.ST | Statistics Theory |

### Physics

| Code | Description |
|------|-------------|
| physics.comp-ph | Computational Physics |
| physics.data-an | Data Analysis |

## Example Queries

### Basic Search
```
http://export.arxiv.org/api/query?search_query=all:transformer&max_results=10
```

### Category Filter
```
http://export.arxiv.org/api/query?search_query=ti:attention+AND+cat:cs.CL&max_results=20
```

### Author Search
```
http://export.arxiv.org/api/query?search_query=au:Vaswani&max_results=5
```

### Recent Papers
```
http://export.arxiv.org/api/query?search_query=cat:cs.LG&sortBy=submittedDate&sortOrder=descending&max_results=10
```

## Semantic Scholar API (Optional)

For citation counts, use the Semantic Scholar API:

```
https://api.semanticscholar.org/graph/v1/paper/arXiv:2301.07041?fields=citationCount
```

**Response:**
```json
{
  "paperId": "...",
  "citationCount": 150
}
```

Rate limit: 100 requests per 5 minutes (unauthenticated)

## Error Handling

- HTTP 200: Success
- HTTP 400: Bad request (check query syntax)
- HTTP 500: Server error (retry with backoff)

## Best Practices

1. **Caching**: Cache results locally to minimize API calls
2. **Rate Limiting**: Implement 3+ second delays between requests
3. **User Agent**: Set a descriptive User-Agent header
4. **Error Recovery**: Implement retry logic with exponential backoff
5. **Bulk Access**: For large-scale harvesting, use the S3 bucket instead

## Additional Resources

- Official Documentation: https://arxiv.org/help/api/
- Bulk Access: https://arxiv.org/help/bulk_data
- Category Taxonomy: https://arxiv.org/category_taxonomy
