# Claude Research Tools

Claude Code 技能包：学术研究、GitHub 项目发现、网络数据获取工具集。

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

### 2. github-scout

智能 GitHub 项目发现和分析工具 - 搜索、fork 评分、仓库对比、相关项目发现。

**功能：**
- 多轮搜索策略（短语、关键词、topics、README），自动降级
- Fork 质量分析和评分
- 仓库对比（代码差异、依赖变更）
- 相关项目发现（多策略：topics、语言、依赖、提及）
- Obsidian 集成（输出 Markdown 笔记）
- SQLite 去重缓存

**使用：**
```bash
# 安装
cd github-scout && pip install -e .

# 搜索项目
github-tracker search "mcp"
github-tracker search "ai agent" --min-stars 500 --verbose

# 发现本周新项目
github-tracker discover --window 7d

# 深度分析
github-tracker inspect owner/repo
github-tracker forks owner/repo --limit 20
github-tracker compare owner/repo other/repo
github-tracker related owner/repo --limit 20

# Obsidian 输出
github-tracker search "mcp" --obsidian
```

**配置：**
```bash
# 设置 GitHub Token（可选，提高 API 限制）
export GITHUB_TOKEN=your_token_here
```

### 3. opencli

将网站和桌面应用变成 CLI 命令 - 60+ 站点、391 个命令、零 LLM 成本。

**功能：**
- 热榜/热门：HackerNews、知乎、微博、Twitter、B站、Reddit
- 搜索：Twitter、arXiv、知乎、小红书
- 阅读：网页全文、Twitter 线程、知乎问答
- 桌面控制：Cursor、ChatGPT、Notion、Discord
- 复用 Chrome 登录态，无需额外配置凭证

**使用：**
```bash
# 发现可用站点
opencli list

# 热榜（无需浏览器）
opencli hackernews top --limit 10
opencli arxiv search "RAG" --limit 10

# 热榜（需要 Chrome 登录）
opencli zhihu hot --limit 10
opencli twitter trending --limit 10

# 搜索
opencli twitter search "MCP" --filter top --limit 10
opencli xiaohongshu search "AI工具"
```

## 安装（同步到另一台电脑）

将此仓库克隆到本地，然后创建符号链接到 Claude Code skills 目录：

```bash
# 克隆仓库
git clone git@github.com:ChenLiangyu-sc/claude-research-tools.git ~/github/claude-research-tools

# 创建符号链接
ln -s ~/github/claude-research-tools/arxiv-researcher ~/.claude/skills/standard/arxiv-researcher
ln -s ~/github/claude-research-tools/github-scout ~/.claude/skills/standard/github-scout
ln -s ~/github/claude-research-tools/opencli ~/.claude/skills/standard/opencli

# 安装 github-scout 依赖
cd ~/github/claude-research-tools/github-scout && pip install -e .

# 安装 arxiv-researcher 依赖
pip install arxiv requests anthropic
```

## 依赖

```bash
# arxiv-researcher
pip install arxiv requests anthropic

# github-scout
pip install requests urllib3 charset-normalizer
# 或 cd github-scout && pip install -e .
```

## 许可证

MIT License
