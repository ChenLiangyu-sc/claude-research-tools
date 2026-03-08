# Findings & Decisions

## Requirements
- 搜索词敏感度过高：带空格词组一律加引号，降低召回率
- 搜索结果不稳定：created_since + pushed_since + stars 三重过滤导致结果塌缩
- 输出信息密度不足：缺少 topics、verbose 模式
- 安装门槛高：需要手动创建 venv

## Research Findings

### GitHub API 限制
- 认证用户：5000 次/小时普通请求，30 次/分钟搜索
- 未认证：60 次/小时，10 次/分钟搜索
- 查询长度：最大 256 字符
- 逻辑操作符：最多 5 个 AND/OR/NOT

### 当前代码问题
- `build_search_query()` L229: 带空格词组一律加引号
- `run_search()` L514: 默认使用 `overlap_start(state)` (72h前)
- 只有 stars 200→50 一级降级

## Technical Decisions

| Decision | Rationale |
|----------|-----------|
| 多轮查询计划 | phrase → tokens → topics → readme，逐步放宽条件 |
| 同义词扩展词典 | 手工维护 ALIASES 字典，覆盖常见领域 |
| 阶梯式降级 | stars 200→100→50, pushed 30d→90d→None |
| 独立缓存每轮查询 | 按查询字符串 hash 缓存，降级时强制刷新 |
| 跳过失败轮次 | API 失败时继续下一轮，返回已获取结果 |

## Issues Encountered
| Issue | Resolution |
|-------|------------|
| (none yet) | - |

## Resources
- GitHub Search API: https://docs.github.com/en/rest/search/search
- GitHub Search Syntax: https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories
- 当前代码: tracker.py (710 行)

## Visual/Browser Findings
- (none)
