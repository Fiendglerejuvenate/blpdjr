# 系统架构

> 最后更新：2026-11-28（v2.5.0 加入 Web 工作台）
> 本文是架构正典。历史方案见 `docs/archive/`，不要按归档文档实施。

## 一、分层结构

```
interact.py / interact_simple.py        # 入口：读 .env → create_llm_pair() → StockAnalysisAgent
serve.py                                # Web 入口：同一套 Agent + RunManager + SSE
└── src/conversation/                   # 对话层（唯一实现）
    ├── agent.py                        # 意图识别（规则优先，LLM 兜底）+ 工具分发 + 追问
    ├── context.py                      # 会话上下文
    ├── tools/                          # 8 个工具，见下表
    └── utils/stock_resolver.py         # 三级股票名称解析（代码 / 名称 / 模糊）
        ↓
src/orchestrator/                       # 编排层（仅深度分析使用）
├── workflow.py                         # 5 阶段串行流程 + facts/events 注入
├── streaming.py                        # 流式版本（阶段回调）
├── progress_display.py                 # Rich 进度条
└── states.py                           # AnalysisState / WorkflowConfig
        ↓
src/agents/                             # 智能体层
├── analysts/                           # 4 分析师并行（技术/基本面/新闻/情绪）
├── researchers/                        # 多空辩论 + 研究经理
├── trader/                             # 交易员
├── risk/                               # 三方风险辩论 + 风险经理
├── portfolio/                          # 投资组合经理（最终决策）
└── utils/                              # facts 契约 / 报告渲染 / 事件区块 / 分析工具
        ↓
src/analysis/                           # 纯量化（不依赖 LLM）
├── stock.py indicators.py patterns.py volume_price.py position.py
└── strategies/                         # 价值 / 趋势 / 成长 + 选股器
        ↓
src/data/                               # 数据层（DuckDB 主路径，AKShare 补缺）
├── unified_data_source.py              # 统一入口（get_data_source 单例）
├── warehouse/                          # DuckDB 客户端 / schema / upsert
├── collectors/                         # AKShare / 腾讯 K 线 / BaoStock + 文件缓存
├── pipelines/                          # bootstrap / daily_update
└── processors/                         # 清洗与转换

src/llm/                                # LLM 层：只有 OpenAI 兼容实现
src/application/                        # 应用编排：LLMStockAnalyzer / LLMReportGenerator / AnalysisPipeline
src/memory/                             # 经验记忆（BM25 检索）+ 反思
src/report/  src/agent/  src/analysis/llm/  # 已于 v2.4.0 删除，勿再引入
```

## 二、对话层：工具分发

`src/conversation/agent.py` 先按规则匹配意图，匹配不到才让 LLM 分类；命中后调用对应工具。

| 工具 | 入口 | 走哪条链路 |
|---|---|---|
| `AnalyzeStockTool` | `analyze_tool.py` | 标准分析：`application.LLMStockAnalyzer`（单模型，快） |
| `MultiAgentAnalyzeTool` | `multi_agent_analyze_tool.py` | 深度分析：`orchestrator.AnalysisWorkflow`（5 阶段） |
| `ScreenStocksTool` | `screen_tool.py` | `analysis.strategies` 选股器 |
| `CompareStocksTool` | `compare_tool.py` | 多标的并行标准分析 + 对比 |
| `MarketOverviewTool` | `market_tool.py` | 指数行情 + 资金面概览 |
| `WebSearchTool` | `search_tool.py` | Tavily 联网搜索 |
| `PortfolioTool` | `portfolio_tool.py` | `analysis.position.PositionAnalyzer` 持仓复盘 |
| `StockInfoTool` | `info_tool.py` | 基础信息 / 行情快照 |

## 三、深度分析：5 阶段

`src/orchestrator/workflow.py: run()` 串行执行，任一阶段抛异常则中断并写 `state["error"]`：

1. **分析师团队**（`_run_analysts`）— 技术 / 基本面 / 新闻 / 情绪四路并行，各自产出 `AgentResult`，确定性数值放进 `metadata["facts"]`。
2. **研究员辩论**（`_run_debate`）— 多头 vs 空头多轮，研究经理出 `investment_plan`。
3. **交易员** — 结合辩论结论给出交易计划。
4. **风险辩论**（`_run_risk_assessment`）— 激进 / 保守 / 中性三方 + 风险经理；进入前先算量化风险指标（波动率、最大回撤）。
5. **投资组合经理** — 产出最终评级 `state["final_rating"]`、动作 `final_action`、置信度 `confidence`。

## 四、数值契约（facts）：数字不经过 LLM

这是本项目最重要的一条约定，起因是模型会把 MACD 读反、凭空算出 VWAP、用 ROE 反推 EPS。

```
分析师算数 → AgentResult.metadata["facts"]
          → 编排层原样写入 state["technical_report"]["facts"]（不重算、不改写）
          → reports.format_analyst_reports() 用 _LABELS 渲染成「确定性指标快照」
          → 注入所有下游 agent 的 prompt + 最终报告
```

- 所有被下游引用的指标数值必须走 `src/agents/utils/facts.py`：`extract_technical_facts` /
  `extract_flow_facts` / `extract_fundamental_facts` / `extract_news_facts`，由 `merge_facts` 合并。
- 缺数据一律渲染 `数据不足`，不允许出现 `nan` / `None`；`analyst_tools.to_float` 是唯一转换入口。
- 新增 agent 或指标时**扩展 `facts.py` 与 `_LABELS`**，不要在手写 prompt 里拼数字。

## 五、事件区块：新闻/风险的单一通道

事件、风险点、催化剂不再写进分析师正文，统一走 `reports.events_block(state)`：

```
news_events.collect_evidence(multi_data)   # 从新闻/公告/研报里取原文证据
        ↓
news_events.attach_evidence(key_events)    # 给模型给出的事件回填标题/日期/来源
        ↓                          # 匹配用「最长公共片段 ≥ 6 字」，改写标题也能溯源
reports.events_block()                     # 渲染成区块，标注哪些事件未匹配到原文
        ↓
注入 9 个下游 agent prompt + 最终报告
```

`facts.extract_news_facts` 负责新闻侧的确定性数字（条数、日期区间、公告/研报评级分布）。

## 六、数据层

- **主路径是 DuckDB 本地仓**（`data/warehouse/stock.duckdb`），AKShare 只补缺失的实时/资金面。
- 入口固定 `from src.data import get_data_source`，返回 `UnifiedDataSource` 单例。
- 采集器带**文件缓存**（默认 `~/.cache/stock_analysis/akshare/*.parquet`，TTL 4 小时，
  可用 `SA_CACHE_DIR` 覆盖）：读缓存时按 mtime 判过期，过期即 `unlink`；`scripts/daily_update.py`
  启动时再按 TTL 全量清扫一次。
  历史教训一：只判过期不删除，4 个月累积了 219,406 个文件 / 1.8G。
  历史教训二：缓存放在工作区里时，清扫一次要删几千个文件，会撞上工作区的批量删除保护
  （单轮 50 个），整条更新跟着失败；因此缓存根目录固定在 `~/.cache`，不要写回 `data/`。
- 运维脚本：`init_warehouse.py`（全量建仓）、`daily_update.py`（每日增量：个股日K + 指数日K）、
  `backfill_financials.py` / `backfill_industry.py` / `backfill_valuation.py`（历史回补）。
- **估值（PE/PB）单独一条链路**：`fact_stock_valuation` 里的历史与当日数据全部来自
  `scripts/backfill_valuation.py`（百度股市通，`source = baidu_ttm`）。
  `scripts/pull_valuation.py` 走腾讯快照，但腾讯的批量接口已对高频请求返回 403，
  且表里没有任何腾讯来源的行——**实际维护估值的是 backfill，不是 pull**。
- 指数日K只由 `daily_update.py` 末尾的 `_update_indexes()` 维护（补最近 5 天，按 (code,date) 幂等）；
  历史上它只写在 bootstrap 里，导致 2026-07-30 之后指数再没更新过。

## 七、LLM 层

- 只有 **OpenAI 兼容**一种实现（`OpenAIClient`），DeepSeek / 千问 / Kimi / MiniMax 都靠改 `base_url` 接入。
  `create_llm_client(provider="claude"|"qwen")` 会直接抛 `ValueError`。
- **双层模型** `create_llm_pair()` 读 `config/config.yaml` 的 `llm.quick` / `llm.deep`：
  - quick：分析师、辩论者、交易员、风控（高频，关思考求速度）
  - deep：研究经理、投资组合经理（关键决策，开思考求稳）
- DeepSeek 的思考模式**默认开启**，quick 层必须显式写 `thinking: false` 才会真正下发 disabled。
  思考模式下 `temperature` 不生效，`max_tokens` 由思维链与正文共用。
- 新闻检索走独立的 DeepSeek Search API（`src/agents/utils/news_sources.py`），与对话模型分开配置。

## 八、验收与测试

```bash
# 六个验收脚本必须串行、逐个跑（共用 DuckDB 单进程锁，并行会假失败）
for s in verify_units verify_contracts verify_trend verify_data verify_offline verify_review_fixes; do
  <conda-env>/bin/python scripts/$s.py
done

# pytest 配置在 pyproject.toml（--basetemp 不能省；live 标记默认跳过）
<conda-env>/bin/python -m pytest
<conda-env>/bin/python -m pytest -m live   # 实盘测试，需要真实 LLM
```

`tests/test_project_layout.py` 是布局守卫：已删除的模块不得复活、`src/` 不得 import 已移除的依赖。

## 九、写代码前需要知道的约定

- 用 `<conda-env>/bin/python`，系统默认 python 没有 pandas。
- prompt 里不要出现英文枚举（`up` / `down` / `above` / `inflow`），中英混排会被模型重述错。
- 改 prompt 或渲染逻辑后必须真跑一次（`python interact.py` → 深度分析），只有真跑才看得见
  「同一篇文章被拆成两条事件」「数字被改写」这类问题。

## 十、Web 层（v2.5.0）

单进程、只绑 `127.0.0.1`、单会话：全局一个 `StockAnalysisAgent`，同一时刻只允许一个 run。

```
浏览器 ──HTTP──> server.py（标准库 http.server）
                   ├── 静态：/、/static/<name>（白名单 + resolve 校验）
                   ├── JSON：/api/health、/api/runs、/api/runs/{id}、/api/kline/{code}
                   ├── 对话：POST /api/chat → 202 + run（后台线程执行，不阻塞请求）
                   └── 事件：GET /api/runs/{id}/events（SSE：snapshot → event* → done）
                                  ↑
                        runs.py：事件带单调 seq、订阅按 seq 去重、run 落盘 data/runs/*.json
                                  ↑
                   service.py：chat_with_trace 的 sink → RunManager；工具输出经 serialize 转严格 JSON
```

**为什么用标准库**：`tests/test_project_layout.py` 禁止 `src/` 引入 fastapi/uvicorn/streamlit，
本地单人场景 `http.server` + SSE 足够，也保证离线可用、零新依赖。

**SSE 契约**：帧格式 `id: <seq>\nevent: <type>\ndata: <json>\n\n`，只有 `event` 帧带 `id`；
15 秒无事件写 `: ping` 注释行；`done` 之后服务端断连，前端必须 `close()`，否则浏览器每 3 秒重连一次。

**刷新恢复**：`RunManager` 在内存里保留事件，`subscribe` 先回放 snapshot 再推增量
（同一把锁内完成，按 `seq` 去重），所以刷新页面只是重连事件流，分析不会重跑。
落盘里 `queued/running` 的 run 在启动时被标成 failed（`服务重启，运行中断`），
否则前端会把它当成仍在进行、永久禁用输入框。

**安全基线**：只绑本机；`Host` / `Origin` 必须指向 `127.0.0.1` 或 `localhost`（否则 403）；
请求体上限 1 MiB、单条消息上限 32,000 字符；错误响应只回异常类型名，不回堆栈；
模型输出在前端一律先转义再渲染 Markdown（`md.js`），`index.html` 另有 CSP 兜底。

**前端**：零构建、零外链，`window.SA` 命名空间下 `md.js`（Markdown）/
`kline.js`（手写 SVG K 线）/ `result.js`（结果工作区）/ `app.js`（对话流与 SSE）。
行情色只出现在结果区（涨红跌绿），状态色只出现在对话流。


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
