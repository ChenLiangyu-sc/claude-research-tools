# Obsidian Markdown Guide

## Overview

Obsidian is a knowledge management tool that uses plain Markdown files with some special extensions. This guide covers the formatting conventions used in paper notes.

## YAML Frontmatter

Every note starts with YAML metadata between `---` markers:

```yaml
---
title: "Paper Title"
arxiv_id: 2301.07041
authors: ["Author 1", "Author 2"]
published: 2023-01-15
categories: [cs.CL, cs.AI]
tags: [paper, research, cs-cl]
pdf_url: https://arxiv.org/pdf/2301.07041.pdf
created: 2024-01-20
status: reading
---
```

### Common Fields

| Field | Description |
|-------|-------------|
| `title` | Paper title |
| `arxiv_id` | arXiv identifier |
| `authors` | List of author names |
| `published` | Publication date |
| `categories` | arXiv categories |
| `tags` | Tags for organization |
| `pdf_url` | Link to PDF |
| `created` | Note creation date |
| `status` | Reading status |

### Status Values

- `reading` - Currently reading
- `done` - Finished reading
- `reference` - Saved for reference

## Wikilinks

Link to other notes using double brackets:

```markdown
[[Note Name]]
[[Note Name|Display Text]]
```

### Linking Papers

```markdown
See [[Vaswani2023attention]] for the original transformer paper.
```

### Linking Concepts

```markdown
This relates to [[attention mechanism]] and [[transformer architecture]].
```

## Callouts

Obsidian supports callout boxes with special formatting:

### Info Callout
```markdown
> [!info] Paper Information
> - **arXiv**: [2301.07041](https://arxiv.org/abs/2301.07041)
> - **Authors**: Author Name
```

### Note Callout
```markdown
> [!note] Key Insight
> The main contribution is...
```

### Tip Callout
```markdown
> [!tip] Implementation Note
> Use PyTorch for easier implementation
```

### Warning Callout
```markdown
> [!warning] Limitations
> This method doesn't work well with...
```

### Summary Callout
```markdown
> [!summary] Quick Summary
> One-line summary of the paper
```

### Question Callout
```markdown
> [!question] Open Questions
> - How does this scale to larger models?
```

## Callout Types

| Type | Use Case |
|------|----------|
| `note` | General notes |
| `info` | Information |
| `tip` | Helpful tips |
| `success` | Achievements |
| `warning` | Warnings |
| `failure` | Errors/failures |
| `danger` | Critical warnings |
| `bug` | Known issues |
| `example` | Examples |
| `quote` | Quotations |
| `summary` | Summaries |
| `question` | Questions |
| `abstract` | Abstract-like content |

## Code Blocks

### With Language Highlighting
```markdown
```python
def attention(query, key, value):
    return softmax(query @ key.T) @ value
\```
```

### BibTeX
```markdown
```bibtex
@misc{vaswani2023attention,
  author={Vaswani, Ashish and others},
  title={Attention Is All You Need},
  year={2023},
  eprint={2301.07041}
}
\```
```

## Tables

```markdown
| Method | Accuracy | F1 Score |
|--------|----------|----------|
| This Paper | 95.2% | 0.94 |
| Baseline | 90.1% | 0.88 |
```

## Tags

Add inline tags anywhere in the note:

```markdown
This paper introduces a new #attention-mechanism for #NLP tasks.
```

## Embedding

Embed content from other notes:

```markdown
![[Another Note]]
![[Another Note#Section]]
![[Another Note^block-id]]
```

## Search Queries

Add Dataview queries for dynamic content:

```markdown
\`\`\`dataview
LIST
FROM #paper
WHERE status = "reading"
SORT created DESC
\`\`\`
```

## Folder Structure Recommendation

```
Papers/
├── _templates/
│   └── paper_template.md
├── _indexes/
│   └── by_topic.md
├── ai/
│   ├── transformer/
│   └── llm/
├── nlp/
│   └── ner/
└── cv/
    └── segmentation/
```

## Properties (Obsidian 1.4+)

Use the properties editor for structured metadata:

```yaml
---
type: paper
status: reading
priority: high
related:
  - "[[Related Paper 1]]"
  - "[[Related Paper 2]]"
---
```

## Graph View Tags

Control how notes appear in the graph:

```yaml
---
cssclass: paper-note
---
```

## Canvas Integration

Create visual paper connections:

1. Create a `.canvas` file
2. Drag paper notes onto canvas
3. Draw connections between related papers
4. Group by topic or methodology

## Templates

Use Templater plugin for dynamic templates:

```markdown
<%*
let title = tp.file.title;
let date = tp.date.now("YYYY-MM-DD");
tR += `---
created: ${date}
---`;
%>
```

## Recommended Plugins

- **Dataview**: Query and display notes
- **Templater**: Dynamic templates
- **Citations**: Manage BibTeX
- **Zotero Integration**: Sync with Zotero
- **PDF Annotator**: Read and annotate PDFs
- **Excalidraw**: Draw diagrams
- **Graph Analysis**: Analyze note connections

## Best Practices

1. **Consistent Naming**: Use `AuthorYearKeyword` format
2. **Atomic Notes**: One concept per note
3. **Link Generously**: Connect related ideas
4. **Regular Review**: Use spaced repetition
5. **Index Notes**: Create hub notes for topics
6. **Tag Sparingly**: Use tags for broad categories
7. **Status Tracking**: Keep reading status updated
