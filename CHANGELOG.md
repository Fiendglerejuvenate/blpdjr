# 股票分析 Agent 更新日志

---

## [v2.5.0] - 2026-11-28 Web 对话工作台

### 新增
- **Web 工作台**（`serve.py`，默认 `http://127.0.0.1:8765`）：三栏布局——左侧历史与模型状态、
  中间对话流（意图芯片 + 五阶段任务行 + 评级摘要卡）、右侧结果工作区（评级卡 / K 线 /
  多空辩论 / 关键事件 / 确定性指标 / 原文）。深度分析在后台线程执行，刷新页面只是重连事件流，
  不会重跑；完成后写入 `data/runs/`，可在侧栏历史回看。
- **Web 层**（`src/web/`）：`server.py`（标准库 `http.server` + SSE，Host/Origin 双校验）、
  `service.py`（对话 / K 线 / 健康状态门面）、`runs.py`（事件缓存 + 订阅去重 + 落盘）、
  `serialize.py`（工具输出 → 严格 JSON）、`static/`（零构建、零外链的前端）。
- `Agent.chat_with_trace()` / `ChatOutcome`：对话过程可按事件外送；事件通道故障（浏览器断连）
  只记 warning，不影响分析结果。
- `facts.fact_rows()`：确定性指标的「行」级输出，Web 表格与 CLI 报告共用同一套格式化。
- `AnalyzeContext.to_dict()`；`llm/health.py::probe_llm()`（启动探测模型连通性，不打印）。

### 修复
- **流式深度分析补齐与 `run()` 的三处分叉**：辩论/风控历史写回 state（第 2 轮能看到第 1 轮）、
  `deep_llm` 接线（研究经理与组合经理真正用思考模式）、补算量化风险指标。
- **风险评估摘要兼容字符串历史**：激进/保守两段此前是空白（按列表取 `[-1]` 只拿到换行），
  并补上此前从未渲染的中性观点。
- **服务重启后遗留的 running** 在启动时标为 failed，避免前端永久卡在「分析中」、输入框禁用。
- Markdown 渲染先转义再解析（模型输出不会变成可执行 HTML），另有 CSP 兜底；
  结果区的决策枚举显示为中文（hold → 持有）。

### 变更
- 深度分析报告（CLI）从此包含完整的看涨/看跌与风险三方观点；经理角色改用 deep 模型。

## [v2.4.0] - 2026-11-27 项目瘦身与规范化

### 删除
- `src/agent/`（3,836 行）与 `src/analysis/llm/`（1,913 行）两份死代码
  （`src/agent/agent.py` 与 `src/conversation/agent.py` 已漂移 368 行，属于过期分叉而非副本）
- `src/report/`、`src/analysis/market.py`、`src/agents/types.py`、`src/utils/helpers.py`、
  `src/data/storage/`、`src/conversation/utils/formatter.py`
- `StockChatEngine`、`ClaudeClient`、`QwenClient` 及其影子工厂 `prompt_manager.create_llm_client`
- `scripts/` 下 20 个 2026-07-29 的一次性脚本（`scripts/` 32 → 12）
- `requirements.txt` 中 13 个零引用依赖（tushare / aiohttp / pandas-ta / langchain /
  sqlalchemy / matplotlib / plotly / fastapi / uvicorn / streamlit / apscheduler / tqdm / anthropic）

### 修复
- 文件缓存过期后不再被复用、却也不会被删除，4 个月累积 219,406 个文件 / 1.8G。
  现在 `_read_cache` 过期即 `unlink`，`daily_update.py` 启动时按 TTL 再清扫一次。
- `UnifiedDataSource` 的 `enable_legacy_csmar` 参数与 `csmar` 字段实际是空实现（CSMAR 适配器早已删除），
  一并移除，降级链从"三级（含 CSMAR）"订正为"两级（DuckDB → AKShare）"。

### 规范化
- `pyproject.toml` 统一 pytest 配置：`--basetemp=./.pytest_tmp`、`-m 'not live'`；
  两个实盘测试由 `--ignore` 改为 `pytestmark = pytest.mark.live`
- 新增 `tests/test_project_layout.py`：守卫已删模块不复活、`src/` 不 import 已移除依赖、
  缓存清理语义、provider 收敛
- 依赖清单收敛到 17 个（保留 `pyarrow`：无 import 但 pandas parquet IO 必需）
- `intent_stats_report.json` 每次退出重写，移出 git 索引
- 文档：`docs/ARCHITECTURE.md` 按当前实现重写（5 阶段 / facts 契约 / 事件区块 / 双层 LLM）；
  12 份冻结在 3–7 月的文档移入 `docs/archive/`，外部研究笔记移入 `docs/reference/`

---

## [v2.3.0] - 2026-08-14 双层LLM架构与结构化决策输出升级

### 双层 LLM 架构（quick / deep）

**背景**：系统统一使用单一 LLM，无法区分高频调用角色（分析师、辩论者）与关键决策角色（研究经理、投资组合经理）的成本与质量，限时任务（如选股过滤）易受慢模型拖累

**改进方案**：
- 新增 `create_llm_pair()`，同时构建 quick / deep 两个客户端
- quick（快速/便宜模型）：分析师团队、多空辩论、交易员、风险团队
- deep（强模型）：研究经理、投资组合经理、反思系统等关键决策角色
- 配置支持 `llm.quick` / `llm.deep` 分组，环境变量 `LLM_QUICK_MODEL/BASE_URL/API_KEY`、`LLM_DEEP_MODEL/BASE_URL/API_KEY`
- 未配置 quick/deep 时自动回退到单一 `llm` 配置（向后兼容），`create_workflow()` / 入口均可缺省使用

**涉及文件**：
- `src/llm/__init__.py`（新增 `create_llm_pair()`）
- `src/orchestrator/workflow.py`（quick/deep 角色分配）
- `config/config.yaml.example`、`src/config.py`、`interact.py`、`src/conversation/agent.py`、`src/conversation/tools/multi_agent_analyze_tool.py`

### 结构化 LLM 输出

**背景**：研究计划/交易提案/组合决策均为自由文本输出，靠正则解析，格式漂移时易误判

**改进方案**：
- 新增 `src/agents/schemas.py`：Pydantic 结构化输出 Schema（ResearchPlan / TraderProposal / PortfolioDecision），字段中文描述即 LLM 指令
- `BaseLLMClient` 新增 `chat_with_system_structured()` 抽象，OpenAIClient 实现 JSON mode + Schema 校验，取消防火墙后输出 Markdown（`render_research_plan` / `render_trader_proposal` / `render_pm_decision`）
- 三个决策智能体优先走结构化路径，失败时回退原有正则解析（双保险）

### 反幻觉数据快照

**背景**：LLM 可能捏造价格/指标数据，交易员与投资组合经理的决策缺乏确定性数据支撑

**改进方案**：
- 新增 `build_verified_snapshot()`（`src/agents/utils/analyst_tools.py`），从技术指标数据构建确定性行情快照（OHLCV、MA/MACD/KDJ/RSI/BOLL、趋势、支撑阻力位）
- 快照注入交易员与投资组合经理的 prompt，并声明为行情唯一数据来源，禁止模型自行编造

### 评级体系升级

- 投资评级从 5 档扩展为 **7 档**：强烈买入 / 买入 / 增持 / 持有 / 减持 / 卖出 / 强烈卖出
- 组合经理输出结构化 `PortfolioDecision`，`_rating_to_action()` 映射评级 → 买卖持有动作

### 新闻分析报告渲染

- 新增 `render_news_report()`：将结构化新闻 JSON（情绪、维度评分、关键事件、风险因素、催化剂）渲染为可读的中文 Markdown 报告
- 新闻分析师报告直接输出渲染文本，原始 JSON 保留在 metadata 供解析/评分使用

### Bug 修复

- `scripts/pull_valuation.py`：估值写入仅保留目标表存在的列（`code, pe, pb`），修复 schema 不匹配导致的写入失败
- `src/conversation/utils/stock_resolver.py`：股票名称精确/模糊匹配返回 `code` 列，修复引用不存在的 `symbol` 列

### 其他改进

- 默认存储从 sqlite 切换为 **DuckDB**（`./data/warehouse/stock.duckdb`）

---

## [v2.2.0] - 2026-07-28 数据仓库与智能解析升级

### DuckDB 数据仓库

**背景**：原系统依赖 CSMAR parquet 文件和 AKShare 网络请求，查询慢且不稳定

**改进方案**：
- 引入 DuckDB 本地列式数据仓库，支持离线高速查询
- 数据源三级降级：DuckDB → AKShare → CSMAR（自动切换）
- 每日增量更新管道（`daily_update_pipeline`），支持 `--workers` 并发参数

**新增模块**：
- `src/data/warehouse/`：DuckDB 连接管理、表Schema定义、Upsert逻辑
- `src/data/pipelines/`：Bootstrap全量加载 + 每日增量更新
- `src/data/collectors/tencent_kline.py`：腾讯K线数据采集器

### PE/PB 估值数据集成

**背景**：DuckDB适配器原返回 `NULL AS pe, NULL AS pb`，基本面分析/选股/LLM分析均受影响

**修复**：
- 新增 `fact_stock_valuation` 表（trade_date, code, pe, pb, 市值, 换手率）
- Tencent API 批量拉取（主源）+ AKShare 实时快照（备源）
- `get_stock_info()` 和 `get_market_daily()` 均查询真实估值数据
- 每日更新管道自动刷新估值数据

### LLM-First 意图解析重构

**背景**：股票名称不在硬编码映射中时（如"华胜天成"），系统抛出 ValueError 崩溃

**修复**：
- 意图解析改为 LLM-first 架构：规则快速路径仅处理确定性case，其余由单次LLM调用完成意图+参数+代码解析
- StockResolver 三级解析：硬编码映射 → 数据源搜索 → LLM智能解析
- 新增 `_validate_and_fix_code()` 验证门：确保code为6位数字，否则友好报错

**涉及文件**：
- `src/conversation/agent.py`（+275行重构）
- `src/conversation/utils/stock_resolver.py`（+57行）

### 决策解析增强

**背景**：原 `_parse_decision()` 使用简单子串匹配，首个匹配即返回，易误判

**修复**：
- 正则提取结构化声明（如"评级：卖出"、"投资建议：买入"）
- 取末尾匹配（结论通常在文末）
- 7级评级映射（强烈买入 → 强烈卖出）
- 兜底：仅在最后500字符内做子串匹配

**涉及文件**：
- `src/agents/portfolio/portfolio_manager.py`
- `src/agents/researchers/research_manager.py`
- `src/agents/risk/risk_manager.py`

### 新闻分析多源增强

**改进**：
- 新闻分析师重写（487行），支持 AKShare + Tavily 多源聚合
- 新增 `analyst_tools.py` 共享工具库（+386行）
- 结构化情绪评分，按来源加权

### 其他改进

- 风险量化增强：三方辩论增加量化指标支撑
- 持仓风险指标：最大回撤、波动率、夏普比率（`position.py` +105行）
- 组合分析工具：新增 `portfolio_tool.py`
- 工作流增强：`workflow.py` +104行
- 联网搜索：Tavily API 集成，支持新闻/公告检索
- 多策略选股：价值/趋势/成长/综合策略，支持板块筛选

---

## [v2.1.0] - 2026-03-25 数据源优化与编码修复

### 数据源架构优化

**背景**：AKShare网络数据源不稳定，部分接口频繁失败

**改进方案**：
- **CSMAR本地数据**：日K、股票信息、PE/PB（稳定可靠，优先使用）
- **AKShare网络数据**：资金流向、北向持股（动态更新，辅助使用）
- **移除实时行情**：非股票分析核心需求，减少不必要依赖

**新增模块**：
- `UnifiedDataSource`：统一数据源管理器，自动选择最优数据源
- `EnhancedAkShareCollector`：增强版AKShare采集器，支持重试、缓存、分时段策略
- `AkShareStorage`：AKShare数据持久化层

### 编码兼容性修复

**问题**：Windows系统GBK编码无法显示emoji字符，导致`UnicodeEncodeError`

**修复方案**：将所有emoji替换为ASCII字符
| 原emoji | 替换后 |
|---------|--------|
| 📊 | [ANALYSIS] |
| 📈 | [UP] |
| 📉 | [DOWN] |
| ⚠️ | [WARNING] |
| 🤖 | [AGENT] |

**涉及文件**：
- `src/agent/tools/*.py`
- `src/agent/utils/formatter.py`
- `src/analysis/llm/stock_analyzer.py`
- `src/orchestrator/*.py`
- `scripts/demo_*.py`

### 股票名称解析优化

**问题**：股票名称被错误分割，如"华胜天成"被识别为"华胜"+"天成"

**修复**：
- 正则匹配范围从2-4字扩展到2-6字
- 按长度降序优先匹配长名称
- 从数据文件中智能搜索（支持5500+只股票）

### 测试验证

| 测试项 | 结果 |
|--------|------|
| 单元测试 | 19 passed |
| 多智能体分析 | 通过（华胜天成，耗时9分钟） |
| 编码兼容性 | Windows GBK环境下正常运行 |
| 股票名称识别 | 支持任意A股名称 |

---

## [v2.0.0] - 2026-03-24 多智能体架构升级

### 重大变更

将项目从单一 Agent 架构升级为多智能体协作架构，实现辩论式决策和经验学习。

### 新增功能

#### 1. 智能体团队体系
- **分析师团队** (`src/agents/analysts/`)
  - TechnicalAnalyst: 技术分析
  - FundamentalAnalyst: 基本面分析
  - NewsAnalyst: 新闻分析
  - SentimentAnalyst: 资金面分析
  - AnalystTeam: 并行协调器

- **研究员团队** (`src/agents/researchers/`)
  - BullResearcher: 看涨论点构建
  - BearResearcher: 看跌论点构建
  - ResearchManager: 辩论评判
  - DebateCoordinator: 辩论协调器

- **风险团队** (`src/agents/risk/`)
  - AggressiveAnalyst: 激进观点
  - ConservativeAnalyst: 保守观点
  - NeutralAnalyst: 中性观点
  - RiskManager: 风险评估
  - RiskDebateCoordinator: 风险辩论协调

- **决策层**
  - Trader: 交易计划制定 (`src/agents/trader/`)
  - PortfolioManager: 最终决策 (`src/agents/portfolio/`)

#### 2. 记忆与学习系统 (`src/memory/`)
- ExperienceMemory: BM25 经验存储与检索
- ReflectionSystem: 决策反思与学习

#### 3. 工作流编排 (`src/orchestrator/`)
- AnalysisWorkflow: 完整分析流程编排
- StreamingWorkflow: 流式输出支持
- WorkflowConfig: 配置管理

#### 4. 基础设施
- 错误处理 (`src/utils/error_handler.py`): 重试、降级、断路器
- 缓存系统 (`src/utils/cache.py`): 内存缓存、文件缓存、分析缓存
- 流式输出 (`src/orchestrator/streaming.py`): 实时进度反馈

#### 5. 五档评级体系
| 评级 | 含义 | 建议仓位 |
|------|------|----------|
| 强烈买入 | 高确定性机会 | 80-100% |
| 买入 | 看好后市 | 50-80% |
| 持有 | 观望等待 | 30-50% |
| 减持 | 风险大于机会 | 10-30% |
| 卖出 | 看空后市 | 0-10% |

### 测试覆盖
- 新增测试用例: 81个
- 总测试用例: 166个
- 测试通过率: 100%

### 使用示例

```python
from src.llm import create_llm_client
from src.orchestrator import AnalysisWorkflow, WorkflowConfig

llm = create_llm_client()
config = WorkflowConfig(max_debate_rounds=2, enable_memory=True)
workflow = AnalysisWorkflow(llm, config)

result = workflow.run("000001", "平安银行")
print(result["final_rating"])    # 评级
print(result["final_decision"])  # 详细决策
```

### 已知问题
1. 新旧代码并存 (`src/agent/` vs `src/agents/`)
2. 缺少端到端真实数据测试
3. 记忆学习循环未深度激活

### 升级指南
详见 `docs/archive/UPGRADE_PROGRESS.md`（历史文档，已归档）

---

## [2026-03-21] 股票名称解析修复

### 问题描述
用户输入股票名称（如"分析华胜天成"、"分析宁波建工"）时无法生成报告，但使用股票代码（如"分析 600410"）可以正常工作。

### 根本原因
1. 规则匹配提取股票名称时，只查找硬编码的 `COMMON_STOCKS` 映射表
2. "华胜天成"和"宁波建工"不在硬编码映射中
3. 虽然 LLM 能正确识别股票代码，但验证逻辑导致 LLM 返回的代码被忽略

### 修复内容

**文件**: `src/agent/agent.py`

1. **增强 `_extract_stock_code` 方法**:
   - 添加从数据适配器搜索股票名称的逻辑
   - 提取 2-4 个中文字符作为潜在股票名称进行搜索

2. **改进 `_parse_intent` 方法**:
   - 添加 LLM 验证机制
   - 当规则匹配提取到代码但 LLM 返回不同代码时，优先使用 LLM 的结果
   - 记录 LLM 纠正股票代码的日志

**文件**: `interact_simple.py`

- 修复数据文件路径：`./data/integrated/` → `./data/merged/`

### 验证结果

| 检查项 | 状态 |
|--------|------|
| "分析华胜天成" 正常工作 | ✅ |
| "分析宁波建工" 正常工作 | ✅ |
| LLM 纠正错误代码 | ✅ (301571 → 600410) |
| 股票代码输入仍正常 | ✅ |

---

## [2026-03-21] System Prompt 改进

### 背景
基于用户对招商银行（600036）分析报告的验证反馈，发现以下问题：
1. 技术指标数值与第三方平台存在差异
2. 概率评估缺乏量化依据说明
3. 数据来源和计算周期未明确声明
4. 用户可能误将报告数值当作实时交易数据

### 修改内容

**文件**: `src/analysis/llm/stock_analyzer.py`

1. **SYSTEM_PROMPT 增加重要声明**:
   - 技术指标数值可能因计算周期不同而存在差异
   - 概率评估基于历史数据统计，仅供参考
   - 以实时交易软件数据为准

2. **ANALYSIS_TEMPLATE 增加数据说明**:
   - 数据来源：CSMAR 数据库
   - 最新数据日期
   - 技术指标计算周期

### 影响范围
- 所有 LLM 生成的分析报告更加专业严谨
- 用户预期更清晰
- 免责声明更完善

---

## [2026-03-21] 交互入口统一

### 背景
项目存在两个功能重复的交互式入口文件（`main.py` 和 `interact.py`）

### 修改内容
1. **更新 `interact.py`**:
   - 更新数据路径
   - 新增 `help` 命令支持
   - 新增 `stats` 命令支持

2. **删除 `main.py`**:
   - 功能与 `interact.py` 重复，予以删除

### 修改后用法
```bash
python interact.py
```

支持的命令：
- `help` - 显示帮助信息
- `stats` - 显示数据统计
- `q` / `quit` - 退出系统

---

## [2026-03-20] 数据管理重构

### 背景
原有数据管理方式过于随意，需要建立规范化的数据更新流程

### 新数据目录结构
```
data/
├── raw/                    # CSMAR 原始数据（手动放入）
├── processed/              # 按年度处理的数据
│   ├── stock_daily_2024.parquet
│   ├── stock_daily_2025.parquet
│   ├── stock_daily_2026.parquet
│   └── ...
└── merged/                 # 合并数据（供分析使用）
    ├── stock_daily_integrated.parquet
    └── stock_recent.parquet
```

### 数据规格
| 项目 | 数值 |
|------|------|
| 总记录数 | ~3,130,904 条 |
| 股票数量 | ~5,575 只 |
| 日期范围 | 2024-01-01 至最新交易日 |

---

## [2026-03-20] Bug 修复：新股分析失败

### 问题描述
用户尝试分析新股「新恒泰 (920028)」时报错：
```
'str' object has no attribute 'get'
```

### 根本原因
1. 新股数据不足（只有 1 天交易数据）
2. 量价分析返回简化结果
3. 代码访问错误导致 AttributeError

### 修复内容
**文件**: `src/analysis/stock.py`

修复 `_analyze_volume_price` 方法，正确处理简化结果。

### 验证结果
| 检查项 | 状态 |
|--------|------|
| 新股分析不再报错 | ✅ |
| 数据不足时返回合理评分 | ✅ (50 分中性评分) |
| 错误处理更健壮 | ✅ |

---

## 历史版本

### [初始版本] - 2026-03-xx

- 完成核心分析模块
- 完成 Agent 模块
- 完成数据模块
- 完成 LLM 集成

---

*最后更新：2026-08-14*


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
