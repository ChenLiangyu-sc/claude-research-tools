# Task Plan: GitHub Tracker 核心搜索改进

## Goal
重构 github-tracker 的搜索策略，解决召回率低和结果不稳定的问题，并改进安装方式。

## Current Phase
完成

## Phases

### Phase 1: 核心搜索逻辑重构 (P0)
- [x] 1.1 search 命令去掉 `created_since` 过滤
- [x] 1.2 新增 `SearchPlan` 数据结构
- [x] 1.3 实现 `expand_terms()` 同义词扩展
- [x] 1.4 实现 `build_search_plans()` 多轮查询计划
- [x] 1.5 实现 `run_search_with_fallback()` 阶梯式降级
- [x] 1.6 修改 `run_search()` 使用新逻辑
- [x] 1.7 测试验证
- **Status:** complete

### Phase 2: 命令别名与 discover 命令 (P0)
- [x] 2.1 新增 `discover` 命令（替代 hot）
- [x] 2.2 保留 `hot` 作为别名
- [x] 2.3 更新 CLI 参数解析
- **Status:** complete

### Phase 3: 输出层改进 (P1)
- [x] 3.1 新增 `RepoViewModel` 数据结构
- [x] 3.2 实现 `--verbose` 详细输出
- [x] 3.3 实现 `--fields` 自定义字段
- [x] 3.4 重构输出渲染器
- **Status:** complete

### Phase 4: 安装方式改进 (P1)
- [x] 4.1 创建 `pyproject.toml`
- [x] 4.2 目录结构重组（src/github_tracker/）
- [x] 4.3 测试 pip 安装（pipx 不可用，用 pip -e 测试通过）
- **Status:** complete

### Phase 5: 文档更新
- [x] 5.1 更新 README.md
- [x] 5.2 更新 SKILL.md
- **Status:** complete

## Key Questions
1. ~~命令重命名：hot → discover？~~ → 已决定：保留别名
2. ~~状态管理：派生 vs 枚举？~~ → 已决定：混合模式
3. ~~数据库迁移？~~ → 已决定：重新初始化
4. ~~suggest/chart 优先级？~~ → 已决定：P2 后续做

## Decisions Made

| Decision | Rationale |
|----------|-----------|
| D1: 保留 hot 别名 | 向后兼容，过渡期后可移除 |
| D2: 混合模式状态管理 | 保留 tracker_status 列 + is_local 布尔列，查询简单 |
| D3: 每轮都调 API | 配额足够（5000次/小时），不过度担忧 |
| D4: 重新初始化数据库 | 数据不重要，简化实现 |
| D5: suggest/chart 为 P2 | 先保证核心搜索质量 |
| D6: README 搜索默认启用 | 作为 fallback，效果不好也没损失 |
| 缓存策略 | 每轮查询独立缓存，降级时强制刷新 |
| 错误处理 | 跳过失败轮次，返回已获取结果 |
| 结果排序 | 按 stars 降序 |
| 去重逻辑 | 按 full_name 去重 |

## Errors Encountered
| Error | Attempt | Resolution |
|-------|---------|------------|
| (none yet) | - | - |

## Notes
- 详细方案见 IMPROVEMENT_PLAN.md
- 多轮查询顺序：phrase → tokens → topics → readme
- 降级阶梯：stars 200→100→50, pushed 30d→90d→None
