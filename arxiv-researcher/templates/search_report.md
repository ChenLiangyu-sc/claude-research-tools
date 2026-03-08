# {{query}} 领域论文搜索报告

**搜索时间**: {{date}}
**搜索关键词**: {{keywords}}
**搜索范围**: {{time_range}}
**搜索轮次**: {{rounds}}
**找到论文**: {{total}} 篇

---

## 论文列表

{{#papers}}
### {{index}}. {{title}} {{#recommended}}(⭐⭐⭐ 强烈推荐){{/recommended}}{{^recommended}}{{#has_code}}(⭐⭐ 推荐){{/has_code}}{{/recommended}}

- **arXiv**: [{{arxiv_id}}](https://arxiv.org/abs/{{arxiv_id}})
- **作者**: {{authors}}
- **发布**: {{published}}
- **评分**: {{rerank_score}}
{{#has_code}}
- **代码**: {{code_url}}
{{/has_code}}
- **核心贡献**: *待分析*
- **摘要**: {{abstract_preview}}...

{{/papers}}

---

## 统计摘要

- 有代码论文: {{code_count}}/{{total}}
- 平均评分: {{avg_score}}
- 主要类别: {{category_stats}}

## 推荐阅读

根据相关性评分，推荐优先阅读：

{{#top_papers}}
{{index}}. 论文 {{paper_index}} ({{score}}) - {{title}}
{{/top_papers}}

---

## 下一步操作

### 生成 QuickView 笔记

```bash
# 生成选中论文的 QuickView
python ~/.claude/skills/standard/paper-to-obsidian/scripts/generate_notes.py \
  --arxiv {{top_arxiv_ids}} --mode quick --vault ~/Obsidian
```

### 生成 DeepDive 笔记

```bash
# 生成深度笔记
python ~/.claude/skills/standard/paper-to-obsidian/scripts/generate_notes.py \
  --arxiv {{arxiv_id}} --mode deep --vault ~/Obsidian
```

---

*报告由 arxiv-researcher 生成*
