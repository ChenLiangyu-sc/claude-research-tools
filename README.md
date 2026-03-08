# Claude Research Tools

Claude Code 技能包：学术研究与 GitHub 项目追踪工具集。

## 包含技能

### 1. arxiv-researcher

完整的 arXiv 论文研究工作流 - 搜索、下载和分析学术论文。

**功能：**
- 多轮回退搜索
- 关键词扩展和本地重排
- PDF 下载和内容提取
- 自动生成论文笔记（QuickView / DeepDive）
- Obsidian 集成

**使用：**
```bash
# 搜索论文
python arxiv-researcher/scripts/search_papers.py "RAG retrieval augmented" -m 10

# 下载 PDF
python arxiv-researcher/scripts/download_pdf.py 2301.12345

# 生成笔记
python arxiv-researcher/scripts/generate_note.py --arxiv 2301.12345
```

### 2. github-tracker

GitHub 项目追踪器 - 发现新项目、跟踪更新、生成周报。

**功能：**
- 多策略搜索（短语、关键词、topics、README）
- 项目热度评分
- 活跃度分析
- 生成发现报告

**使用：**
```bash
# 安装依赖
pip install -r github-tracker/requirements.txt

# 追踪项目
python github-tracker/tracker.py "LLM agent" --min-stars 100

# 或使用可执行文件
./github-tracker/gh-tracker "RAG vector database"
```

**配置：**
```bash
# 设置 GitHub Token（可选，提高 API 限制）
export GITHUB_TOKEN=your_token_here
```

## 安装

将此仓库克隆到 Claude Code skills 目录：

```bash
# 克隆仓库
git clone https://github.com/ChenLiangyu-sc/claude-research-tools.git

# 创建符号链接到 Claude skills 目录
ln -s $(pwd)/claude-research-tools/arxiv-researcher ~/.claude/skills/standard/
ln -s $(pwd)/claude-research-tools/github-tracker ~/.claude/skills/standard/
```

## 依赖

```bash
# arxiv-researcher
pip install arxiv requests anthropic

# github-tracker
pip install requests rich
```

## 许可证

MIT License
