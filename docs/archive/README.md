# 归档文档

这些文档描述的是**已经不存在或已被取代**的实现，仅作追溯用途。**不要按此实施。**

当前有效的文档只有三份：`docs/ARCHITECTURE.md`（架构正典）、`README.md`（上手与功能）、
`CHANGELOG.md`（版本记录）。`docs/redundancy_audit_2026-11-26.md` 是 2026-11-26 的冗余审查记录。

| 文件 | 冻结于 | 被什么取代 |
|---|---|---|
| `UPGRADE_PLAN.md` | 2026-03 | 实际实现（v2.0–v2.3） |
| `UPGRADE_PROGRESS.md` | 2026-03 | `docs/ARCHITECTURE.md` |
| `QUICK_REFERENCE.md` | 2026-07 | `docs/ARCHITECTURE.md`（原文档还列着已删除的 `agents/types.py`） |
| `USAGE.md` | 2026-07 | `README.md` 的使用指南（原文档的命令指向已删除的 `process_data.py` / `test_analysis.py`，且基于 CSMAR 导入流程） |
| `LLM_CONFIG.md` | 2026-07 | `docs/ARCHITECTURE.md` 的 LLM 章节（原示例 `from src.analysis.llm import ...` 已不存在） |
| `data_enhancement_plan.md` | 2026-03 | DuckDB 本地仓主路径 |
| `data_source_architecture.md` | 2026-07 | `src/data/unified_data_source.py`（原文档描述的 `adapter/integrated_adapter.py` 已不存在） |
| `network_stability_solution.md` | 2026-07 | `src/data/collectors/base.py` 的重试与缓存（原文档的 `adapter/enhanced_adapter.py` 已不存在） |
| `news_sentiment_optimization.md` | 2026-07 | DeepSeek Search（2026-11-25），原方案 AKShare + Tavily + 微博已整体废弃 |
| `deep_analysis_issues_2026-11-24.md` | 2026-11 | facts 契约与事件区块（问题 3.1 已修，3.3 微博已随新闻改造删除） |
| `2026-11-24-analyst-facts-contract.md` | 2026-11 | 已执行完毕的实施计划 |
| `2026-11-25-news-search-deepseek.md` | 2026-11 | 已执行完毕的实施计划 |
| `2026-11-26-news-role-in-report.md` | 2026-11 | 已执行完毕的实施计划 |
| `2026-11-26-remove-news-relevance.md` | 2026-11 | 已执行完毕的实施计划 |

`docs/reference/DEEP_RESEARCH_TradingAgents_架构解析.md` 是外部开源项目（TradingAgents）的研究笔记，
不是本项目文档，从根目录移入 reference，避免和项目文档混在一起。
