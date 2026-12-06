# 项目冗余审查报告

> 审查日期：2026-11-26 · 基线提交：`84c6747`
> 方法：静态导入图（从 `interact.py` / `verify_*.py` / 运维脚本 / `tests/` 四个入口做可达性分析）+ 全仓引用计数 + 文档路径校验 + 数据目录实测

## 一、结论

项目当前 `src/` 共 133 个文件 / 33,746 行。其中 **5,749 行（17%）在任何入口下都不可达**，属于历史分叉留下的死代码；另有 5,075 行一次性脚本、约 2,300 行冻结在 7 月的文档、1.8G 过期缓存。

按下面的 P0 清单执行，`src/` 体积减少约 17%，`scripts/` 减少约 70%，文档目录减少约一半，磁盘回收约 2.1G，且**不需要改任何一行生产逻辑**。

---

## 二、分级清单

| 等级 | 内容 | 规模 | 处置 |
|---|---|---|---|
| P0 | `src/agent/` 整目录 | 17 文件 / 3,836 行 | 删 |
| P0 | `src/analysis/llm/` 整目录 | 5 文件 / 1,913 行 | 删 |
| P0 | 4 个死模块（见 3.2） | 647 行 | 删 |
| P0 | 22 个 07-29 的一次性脚本 | 5,075 行 | 删 |
| P1 | `src/llm/claude_client.py` / `qwen_client.py` | 226 行 | 待决策 |
| P1 | `src/application/chat_engine.py`（StockChatEngine） | — | 待决策 |
| P2 | 7 份 7 月冻结文档 + `UPGRADE_PLAN.md` | ~2,300 行 | 归档，不删 |
| P2 | `CHANGELOG.md` / `README.md` / `USAGE.md` | — | 重写或补更，不删 |
| P3 | `data/cache/` 过期缓存 | 1.8G / 214,202 文件 | 清 |
| P3 | `stock.duckdb.bak-20261124` | 310M | 清 |
| P3 | 其它产物（见 3.5） | ~60K | 清 + 补 .gitignore |
| P4 | `requirements.txt` 13 个无用依赖 | — | 删 |

---

## 三、逐项证据

### 3.1 P0：两个整目录级死代码

**`src/agent/`（17 文件 / 3,836 行）** — `src/conversation/` 的过期分叉，不是简单副本：

| 文件 | 与 `src/conversation/` 对比 |
|---|---|
| `agent.py` | 漂移 368 行（**已分叉**，不是副本） |
| `tools/screen_tool.py` | 漂移 292 行 |
| `tools/multi_agent_analyze_tool.py` | 漂移 100 行 |
| `utils/stock_resolver.py` | 漂移 61 行 |
| `context.py`、`utils/formatter.py` | 完全相同（纯冗余） |

全仓 import `src.agent` 的只有 3 个一次性脚本：`scripts/test_agent.py`、`scripts/demo_agent.py`、`scripts/test_agent_interactive.py`。生产链路（`interact.py` → `conversation/`）零引用。

> 危险点不是占空间，而是**会改错文件**：它比新实现落后 368 行却长得一模一样，此前已经出现过"改死代码副本"的记录。

**`src/analysis/llm/`（5 文件 / 1,913 行）** — 已确认死代码。它的 `__init__.py` 自己写着"该模块已迁移至 `src.application`"，并保留了一个 `DeprecationWarning` 垫片。全仓无任何 import。

---

### 3.2 P0：零引用的死模块 / 死类

| 文件 | 行数 | 证据 |
|---|---|---|
| `src/agents/types.py` | 77 | 全仓 0 处 import；且写法本身已失效（`@TypedDict` 当装饰器用，Python 里 TypedDict 只能类继承）。同一职责已由 `agents/schemas.py` 的 `PortfolioRating`（7 档）承担，此处还留着旧的 `DecisionType`（5 档），是评级口径分裂的源头之一 |
| `src/utils/helpers.py` | 235 | 只被 `src/utils/__init__.py` 再导出，**没有任何调用点**（`format_number` 等函数全仓无引用） |
| `src/report/__init__.py` | 269 | 内置 `ReportGenerator`（v1 时代的字符串拼报告），只有 `examples/` 和 `src/__init__.py` 引用。当前报告走 `src/agents/utils/reports.py` + orchestrator，功能已被完全取代 |
| `src/data/storage/akshare_storage.py` | 66 | `AkShareStorage` 只被 `src/data/__init__.py` / `storage/__init__.py` 导出，无实例化，数据落库走 `warehouse/upsert.py` |
| `src/conversation/utils/formatter.py` 中的 `ResultFormatter` | 119 | 类本身无调用点，仅被 `utils/__init__.py` 导出（`StockResolver` 是同文件里有用的部分，需保留） |

一并注意：`src/analysis/stock.py:844` 有一个 `raise` 掉的废弃方法（`generate_llm_report`，提示改用 `src.application.LLMReportGenerator`），属于活文件里的死方法，可顺手删。

---

### 3.3 P0：22 个一次性脚本（`scripts/` 的一半）

`scripts/` 共 32 个文件，其中 **22 个停留在 2026-07-29**（v2.2 之前），共 5,075 行：

```
demo_agent.py            demo_analysis_depth.py    demo_chat_engine.py
test_agent.py            test_agent_interactive.py test_akshare_data.py
test_akshare_stability.py test_analysis.py          test_analysis_modules.py
test_analyst_team.py     test_analyst_team_v2.py   test_baostock_conn.py
test_enhanced_akshare.py test_indicator_apis.py     test_llm_analysis.py
test_llm_connection.py   test_multi_agent_llm.py    test_unified_data_source.py
integrate_csmar_data.py  process_data.py            init_warehouse.py   pull_valuation.py
```

判据：

- `test_*` 这些**不是 pytest 用例**（不被 `tests/` 收集），是当时的临时手工验证；同职责现在由 `tests/`（4,239 行）+ `verify_*.py` 覆盖。
- `test_analyst_team.py:20` 引用 `src.data.adapter.enhanced_adapter` —— **这个模块已经不存在**，脚本已跑不通。
- `test_agent.py` / `demo_agent.py` / `test_agent_interactive.py` 引用的是 3.1 的死目录。
- `process_data.py` 操作 `data/raw|processed|merged` —— 这三个目录已不存在，现在是 `warehouse/` + `cache/`。
- `integrate_csmar_data.py`（420 行）是 CSMAR 导入流程，当前数据主路径是 DuckDB 本地仓，CSMAR 只在 `unified_data_source.py` 留了降级分支。

**必须保留**的 6 个（11 月仍在维护，是验收基线）：`verify_units.py`、`verify_contracts.py`、`verify_trend.py`、`verify_data.py`、`verify_offline.py`、`verify_review_fixes.py`；加上运维三件套 `daily_update.py`、`backfill_financials.py`、`backfill_industry.py`、`backfill_valuation.py`。

---

### 3.4 P2：文档

| 文件 | 状态 | 证据 |
|---|---|---|
| `UPGRADE_PLAN.md` | 废弃 | 1,692 行，标注"2026-03-23 / 状态：规划中"，内容早已全部落地，连描述的文件结构都是 v1 的 |
| `docs/UPGRADE_PROGRESS.md` | 废弃 | 2026-03-24，仍在写"`src/agent/`(旧) 和 `src/agents/`(新) 并存 → 待迁移"，与 3.1 同源，是同一个未勾选的 TODO |
| `docs/QUICK_REFERENCE.md` | 过期 | 07-29 的目录树，把 `src/agents/types.py`（3.2 判死）作为"类型定义"正典 |
| `docs/ARCHITECTURE.md` | 过期 | "最后更新 2026-07-26 (v2.1.0)"；无 `orchestrator/`、无 facts 契约、无 `news_events`；仍保留"`from src.agent import ...` 旧路径可用但废弃"的迁移表 |
| `docs/LLM_CONFIG.md` | 过期 | 示例代码是 `from src.analysis.llm import LLMStockAnalyzer`（死路径），且未提 quick/deep 双层与 `thinking` 开关 |
| `docs/data_enhancement_plan.md` | 废弃 | 877 行，2026-03-24 的方案书；引用不存在的 `analyst_tools.py` 位置 |
| `docs/data_source_architecture.md` | 过期 | 2026-07-20，"CSMAR 仅作可选回退"；引用不存在的 `src/data/adapter/integrated_adapter.py` |
| `docs/network_stability_solution.md` | 过期 | 引用不存在的 `src/data/adapter/enhanced_adapter.py` |
| `docs/news_sentiment_optimization.md` | **已被取代** | 2026-07-27"设计完成，待实施"，方案是「AKShare 为主 + Tavily 补充 + 微博情绪」；11-25 已整体换成 DeepSeek Search，微博被移除。整份方案作废 |
| `docs/deep_analysis_issues_2026-11-24.md` | 半过期 | 284 行问题清单，3.1 已标"✅ 2026-11-25 修复"，3.3 微博接口已随新闻改造删除；作为执行记录有价值，但不应再当"待办清单"读 |
| `docs/intent_stats.md` | 基本有效 | 功能仍在（`interact.py` 的 `get_intent_stats`），仅需核对输出字段 |
| `CHANGELOG.md` | **停更** | 最后一条 v2.3.0 = 2026-08-14；之后 3.5 个月（含 facts 契约、新闻重构、事件区块）零记录 |
| `README.md` | 部分过期 | 架构图仍画 `data/raw`、`data/processed`、`data/merged`（已不存在），`data/stock.duckdb`（实际在 `data/warehouse/`）；script 只列 2 个；更新日志同样停在 v2.3.0 |
| `USAGE.md` | 过期 | 07-29，与 README「使用指南」大段重复 |
| `DEEP_RESEARCH_TradingAgents_架构解析.md` | 位置不当 | 56KB 是**另一个开源项目**的研究笔记，放在根目录和项目文档混在一起 |
| `memory/MEMORY.md` | 过期且易混 | 2026-03-25，写「日K/股票信息：CSMAR 本地 > AKShare」+ 引用不存在的 `integrated_adapter.py`，与当前 DuckDB 主路径矛盾；同名文件在 `.workbuddy/memory/MEMORY.md`，极易改错 |

**建议**：新建 `docs/archive/`，把 P2 里"废弃/被取代"的整份移进去（保留 git 历史即可，不必删）。`ARCHITECTURE.md` / `README.md` 不建议归档——它们是入口文档，应该**按当前实现重写**，而不是留着错误版本。

---

### 3.5 P3：数据与运行产物

| 项 | 规模 | 证据与安全性 |
|---|---|---|
| `data/cache/akshare/*.parquet` | **1.8G / 219,406 个文件** | `collectors/base.py:98` 用 `mtime` 判过期（默认 TTL 4 小时），**过期文件只跳过不删除**，所以缓存只增不减。实测只有 5,204 个在 4 小时内、214,202 个已过期 —— 过期文件永远不会再被读取，删除零风险 |
| `data/warehouse/stock.duckdb.bak-20261124` | 310M | 11-24 手工备份，代码里无任何引用；确认不需要回滚 11-24 之后的数据即可删 |
| `data/warehouse/.bootstrap_checkpoint.json` | 51K | 2026-07-29 的 bootstrap 断点；`bootstrap_pipeline.py:102` 只在全量重建时读，当前仓库已建成，属陈旧断点 |
| `data/memory/test_memory.json` | 8.7K | 测试残留（测试应写 tmp 目录，这个文件说明某次跑测试没传 `storage_path`） |
| `intent_stats_report.json`（根目录，**已被 git 跟踪**） | 391B | `conversation/agent.py:89` 每次退出时重写；不该入库，应加 `.gitignore` |
| `akshare_stability_report.json`（根目录，**已被 git 跟踪**） | 4.8K | `test_akshare_stability.py:221` 生成，随该脚本一起删 |
| `practice/` | 空目录 | 无内容、无引用 |
| `__pycache__/`（根目录） | 8K | 已在 `.gitignore`，只是本地残留 |
| `.zcode/plans/` | 1 文件 | 已 gitignore，可选删 |

---

### 3.6 P4：`requirements.txt` 冗余依赖

实际 import 统计（`src/` + `scripts/` + `tests/` + `examples/`）：

**可删（13 个，全仓 0 引用）**：`tushare`、`aiohttp`、`pandas-ta`、`langchain`、`langchain-openai`、`sqlalchemy`、`matplotlib`、`plotly`、`fastapi`、`uvicorn`、`streamlit`、`apscheduler`、`tqdm`

（`tushare` 仅在 `src/config.py:137` 读了一下 `TUSHARE_TOKEN` 环境变量，没有采集器；`sqlalchemy` 未被使用，duckdb 走原生 `duckdb.connect`。）

**看着冗余但必须留**：`pyarrow` —— python 代码里零 import，但 `pandas.to_parquet/read_parquet`（`collectors/base.py`、`storage/akshare_storage.py`）依赖它，删了缓存直接崩。

**随 3.2 一起删**：若删 `src/llm/claude_client.py`，`anthropic` 也可移出。

---

### 3.7 其它一致性问题

- `src/__init__.py:18` `__version__ = "2.3.0"`，与 8 月之后的所有改动不一致。
- `src/__init__.py` 是 v2.3 时代的聚合门面，把 `AkShareStorage`、`MarketAnalyzer`、`ReportGenerator` 等全部急切导入；3.2 清理后需要同步改这个文件，否则 `import src` 会 `ImportError`。
- 仓内没有 `pytest.ini` / `pyproject.toml` / CI 配置，测试命令靠 `.workbuddy/memory` 口口相传（`--basetemp` 这类关键参数没有落到代码里）。

---

## 四、建议执行顺序

每步独立可回滚，跑完对应验收再进下一步。

**第 1 步 · 删死代码（P0，不改逻辑）**
1. `git rm -r src/agent src/analysis/llm`
2. `git rm src/agents/types.py src/utils/helpers.py src/report/__init__.py src/data/storage/akshare_storage.py`
3. 同步删 `src/conversation/utils/formatter.py` 里的 `ResultFormatter`、`src/analysis/stock.py:844` 的废弃方法
4. 改 `src/__init__.py`：去掉 `AkShareStorage` / `ReportGenerator` 导出；`src/utils/__init__.py`、`src/data/__init__.py`、`src/data/storage/` 同步去引用（`storage/` 可整目录删）
5. 验收：`python -c "import src"` + 六个 `verify_*.py` 全部串行跑 + pytest 基线不变差

**第 2 步 · 删一次性脚本（P0）**
1. 删 3.3 列表里 22 个文件（含 `test_akshare_stability.py` → 连带删根目录 `akshare_stability_report.json`）
2. 验收：`ls scripts/` 只剩 10 个（6 个 verify + 4 个运维）

**第 3 步 · 清数据（P3）**
```bash
# 只删过期的：TTL 是 4 小时，更旧的文件永不复用
find data/cache -type f -mmin +240 -delete
rm data/warehouse/stock.duckdb.bak-20261124
rm data/warehouse/.bootstrap_checkpoint.json
rm data/memory/test_memory.json
rmdir practice
```
验收：`ls data/cache | wc -l` 应在几千量级；跑一次 `verify_offline.py` 确认不受影响。

> 建议顺手给 `_read_cache` 补一行过期即删（`cache_file.unlink(missing_ok=True)`），否则一个月后又会涨回 1.8G。

**第 4 步 · 依赖瘦身（P4）**
删 13 个包（保留 `pyarrow`）→ 在干净环境 `pip install -r requirements.txt` + `import src` 验证。

**第 5 步 · 文档（P2）**
1. `mkdir docs/archive`，移入 `UPGRADE_PLAN.md`、`docs/UPGRADE_PROGRESS.md`、`docs/QUICK_REFERENCE.md`、`docs/data_enhancement_plan.md`、`docs/data_source_architecture.md`、`docs/network_stability_solution.md`、`docs/news_sentiment_optimization.md`、`docs/deep_analysis_issues_2026-11-24.md`
2. `DEEP_RESEARCH_*.md` 移到 `docs/reference/`
3. `memory/MEMORY.md` 删除（已被 `.workbuddy/memory/MEMORY.md` 取代）
4. 重写 `docs/ARCHITECTURE.md`（当前实现：conversation → orchestrator → 5 阶段 + facts 契约 + events 区块）、修 README 架构图、`CHANGELOG.md` 补 8 月至今
5. `intent_stats_report.json` 进 `.gitignore` 并 `git rm --cached`

---

## 五、看起来冗余、但建议保留

| 项 | 为什么不删 |
|---|---|
| `interact_simple.py` | 与 `interact.py` 功能重叠，但它是唯一支持"一句话即走"的入口，`.env` 里没有交互也能用；`USAGE.md` 仍在引用。若要减，应合并进 `interact.py --once`，而不是直接删 |
| `docs/superpowers/plans/*`（4 份，1,715 行） | 是 11 月三次重构的**执行记录**（含决策理由与验收数字），有追溯价值。建议移到 `docs/archive/plans/`，不要删（2026-12-02 已按公开要求从 HEAD 移除） |
| `src/agent/` 之外那 12 处 `data/` 判断 | README 里的 `data/raw|processed|merged` 是文档过期，不代表有代码残留 |
| `tests/test_debate_live.py` / `test_workflow.py` | 既有的 `14 failed / 12 errors` 基线里包含它们，属于已知问题，清理动作不应顺手改测试基线 |
| `docs/intent_stats.md` | 功能仍活（意图统计 + `export_report`），只需核对，不必归档 |
| `examples/` | 虽然引用 `src.report`、`src.analysis.market`，但这是"最小可运行示例"的合理用法；若按 3.2 删 `src/report`，这两个示例需要同步改写或一并删除 |

---

## 六、需要你决定的事

1. **`src/report/` 删不删？** 删了最干净，但 `examples/basic_usage.py`、`examples/position_review.py` 要跟着改（或一起删）。
2. **多 provider 支持留不留？** 现在配置固定 `custom` + DeepSeek，`claude_client.py` / `qwen_client.py`（226 行）从未被调用；留着是"以后换模型方便"，删了是"减 226 行 + 少一个 `anthropic` 依赖"。
3. **`StockChatEngine`（`application/chat_engine.py`）** 只有 `scripts/demo_chat_engine.py`（一次性脚本）在用，生产链路走 `conversation/agent.py`，是否一并删。
4. **`stock.duckdb.bak-20261124`（310M）** 是否还需要回滚能力？不需要就删。

确认后我可以按第四节的顺序执行，每步跑完验收再进下一步。


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
