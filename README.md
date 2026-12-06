> 🚀 **free trading signals — daily picks** — [start here](https://194-242-56-10.sslip.io/m/gh)

# A 股智能分析 Agent

本地运行的 A 股分析系统：用自然语言提需求，量化引擎算指标，多智能体 LLM 做研判，结果同时从命令行和浏览器工作台输出。

[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](#环境要求)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **免责声明**：本项目仅供学习与研究，不构成任何投资建议。行情数据来自公开渠道，可能延迟或缺失；LLM 生成的评级和结论可能出错。股市有风险，决策请自行判断。

---

## 目录

- [它是什么](#它是什么)
- [功能与示例](#功能与示例)
- [多智能体深度分析](#多智能体深度分析)
- [快速开始](#快速开始)
- [Web 工作台](#web-工作台)
- [项目结构](#项目结构)
- [数据说明](#数据说明)
- [配置参考](#配置参考)
- [测试与验收](#测试与验收)
- [已知限制](#已知限制)
- [常见问题](#常见问题)
- [许可证](#许可证)

---

## 它是什么

- **本地优先**：行情落在单个 DuckDB 文件（`data/warehouse/stock.duckdb`），不依赖数据库服务；Web 端只绑 `127.0.0.1`。
- **量化打底**：技术指标、K 线形态、量价、持仓风险、选股策略都是确定性 Python 代码；LLM 服务不可达时，这些功能仍能正常运行。
- **多智能体研判**：4 个分析师并行 → 多空辩论 → 交易员提案 → 三方风险辩论 → 投资组合经理终裁，输出七档评级。
- **数字不经过模型**：核心数值由代码计算后作为「确定性指标快照」注入各环节 prompt，避免模型编造价格与指标（实现见 `src/agents/utils/facts.py`）。
- **零前端构建**：Web 前端是原生 HTML/CSS/JS，无 npm、无 CDN、无外链。

---

## 功能与示例

| 功能 | 说明 | 示例输入 |
|------|------|----------|
| 个股分析 | 技术面 + 基本面综合评分与解读；LLM 不可用时退回纯量化结论 | `分析 000001`、`分析平安银行` |
| 多智能体深度分析 | 完整五阶段流程，生成投资决策报告（数分钟） | `深度分析 600519`、`全面分析平安银行` |
| 选股筛选 | 价值 / 低 PE / 低 PB / 趋势 / 均线 / MACD / 成长 / 综合，支持板块 | `找几只低估值的银行股` |
| 股票对比 | 多只股票横向对比 | `对比平安银行和招商银行` |
| 市场概览 | 涨跌家数、涨停跌停、成交量与市场情绪 | `今天大盘怎么样` |
| 个股信息 | 价格、涨跌幅、PE/PB、成交量、换手率快照 | `000001 股价多少`、`万科的 PE 是多少` |
| 持仓复盘 | 组合最大回撤、波动率、夏普比率，对比沪深 300 | `分析我的持仓：000001 1000股 成本10.5，600519 100股 成本1800` |
| 连续追问 | 基于当前上下文继续问 | `适合长期持有吗？`、`止损位设在哪里？` |

命令行内置命令：`help`（帮助）、`stats`（本地数据统计）、`quit` / `exit` / `退出`。

**股票名称识别**：支持代码、名称、名称片段混合输入，按「本地映射 → 数据源检索 → LLM 兜底」三级解析（`src/conversation/utils/stock_resolver.py`）。

---

## 多智能体深度分析

```
用户输入
   │
   ▼
意图识别（规则优先，LLM 兜底）
   │
   ▼
分析师团队（4 个并行，quick 模型）
   技术面 / 基本面 / 新闻面 / 情绪面
   │
   ▼
多空辩论（默认 2 轮，quick 模型）
   Bull ↔ Bear，研究经理汇总（deep 模型）
   │
   ▼
交易员提案（quick 模型，注入确定性行情快照）
   入场 / 出场 / 止损 / 止盈
   │
   ▼
风险评估（默认 1 轮三方辩论）
   激进 / 保守 / 中性 → 风险经理汇总
   │
   ▼
投资组合经理终裁（deep 模型）
   七档评级：强烈买入 / 买入 / 增持 / 持有 / 减持 / 卖出 / 强烈卖出
   建议仓位 + 执行策略 + 置信度
```

关键实现：

- 工作流：`src/orchestrator/workflow.py`；流式事件：`src/orchestrator/streaming.py`。
- 分析师只负责产出报告与 `metadata["facts"]`；编排层把 facts 原样写入 state，再由 `src/agents/utils/reports.py` 统一渲染，下游 prompt 与 CLI/Web 报告共用同一份数字。
- 缺数据时渲染为「数据不足」，不会出现 `nan` / `None`。
- 新闻事件单独走 `news_events`，带 `grounded` 标记表示是否溯源到原文。

架构细节见 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)。

---

## 快速开始

### 环境要求

- Python **3.11+**（开发与验证环境为 Python 3.12）
- 可访问公网（AKShare / 东方财富 / 腾讯 / 百度股市通 / DeepSeek）
- 一个 OpenAI 兼容协议的 LLM API Key。**Key 不能为空**，否则初始化阶段就会失败；Key 无效或服务不可达时程序仍会启动，只是深度分析、追问、新闻解读不可用

### 1. 获取代码

```bash
git clone https://github.com/yxsu000/RoundtableAlpha.git
cd stock_analysis
```

### 2. 安装依赖

```bash
conda create -n stock_analysis python=3.12 -y
conda activate stock_analysis
pip install -r requirements.txt -c constraints.txt
```

依赖清单（`requirements.txt`）：`akshare`、`requests`、`pandas`、`numpy`、`pyarrow`、`duckdb`、`openai`、`tavily-python`、`pyyaml`、`python-dotenv`、`loguru`、`pydantic`、`rich`、`rank-bm25`、`pytest`。

> `pyarrow` 代码里没有直接 import，但 pandas 读写 parquet 缓存依赖它，不能删。

### 3. 配置

`.env` 和 `config/config.yaml` 都不入库，需要自己创建。

**方式 A：只配 `.env`（最简，quick / deep 共用一个模型）**

```bash
cp .env.example .env
```

```dotenv
LLM_API_KEY=sk-your-key
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash

# 可选：新闻搜索（DeepSeek Search API，5 元 / 1000 次成功请求）
# 留空则复用 LLM_API_KEY
DEEPSEEK_API_KEY=

# 可选：Tavily 通用联网搜索
TAVILY_API_KEY=
```

> 这种方式没有 `thinking` 开关：DeepSeek 会按服务端默认开启思考，速度更慢、费用更高。想关掉思考（意图识别、分析师等高频环节），用下面的方式 B 显式写 `thinking: false`。

**方式 B：再配 `config/config.yaml`（推荐，可分别设置 quick / deep 与思考模式）**

```bash
cp config/config.yaml.example config/config.yaml
```

`config.yaml` 里的 `llm.quick` 用于意图识别、分析师、辩论、交易员、风控；`llm.deep` 用于研究经理与组合经理。`api_key` 留空时从 `.env` 读取，环境变量 `LLM_QUICK_*` / `LLM_DEEP_*` 会覆盖 yaml。

> DeepSeek 的思考模式**默认开启**：要关必须显式写 `thinking: false`。思考模式下 `temperature` 不生效，且思维链与正文共用 `max_tokens`。`deepseek-chat` / `deepseek-reasoner` 已于 2026-07-24 废弃，请使用当前可用模型名（本仓库示例为 `deepseek-flash`）。

> `create_llm_client(provider=...)` 的预设提供商（`openai` / `deepseek` / `kimi` / `minimax`）只提供端点与密钥环境变量，**不内置默认模型名**——必须显式传 `model` 或设置 `LLM_MODEL`，否则直接报错，不会拿一个过期型号去撞端点。

### 4. 初始化数据仓（必做，仓库不含数据）

```bash
# 全量建仓：股票列表 + 个股日 K + 指数日 K
python scripts/init_warehouse.py --start-date 2024-01-01

# 先小批量验证网络与写库
python scripts/init_warehouse.py --start-date 2024-01-01 --limit 20 --skip-index

# 中断后从检查点续跑
python scripts/init_warehouse.py --start-date 2024-01-01 --resume
```

建仓走公开数据源，全市场历史行情约 360 万行，耗时从数十分钟到数小时不等，取决于网络与数据源限流。

日常维护：

```bash
# 每日增量（默认 8 线程，只补最近几天）
python scripts/daily_update.py --workers 8

# 指定日期 / 指定股票
python scripts/daily_update.py --trade-date 2026-12-01 --stocks 000001,600519

# 估值（PE/PB）历史回补，走百度股市通 TTM，可中断续传
python scripts/backfill_valuation.py --start 2024-01-01

# 财务指标 / 行业归属回补
python scripts/backfill_financials.py --start-year 2023 --workers 4
python scripts/backfill_industry.py
```

### 5. 运行

两个交互入口，共用同一套分析与数据：

```bash
python interact.py            # 命令行，适合连续追问
python serve.py               # Web 工作台 http://127.0.0.1:8765
python serve.py --port 9000   # 换端口
```

另有一个单次查询入口（不保留会话，适合脚本调用）：

```bash
python interact_simple.py "分析平安银行"
```

> **CLI 与 Web 不要同时开**：两者共用同一个 DuckDB 文件锁，同时启动会报 `Could not set lock`。
> Web 服务是单进程、只绑 `127.0.0.1`、同一时刻只允许一个分析任务。

---

## Web 工作台

入口：`serve.py`，默认 `http://127.0.0.1:8765`。

- **三栏布局**：左侧历史与模型状态（Quick / Deep 是否可用、数据截至日期），中间对话流，右侧结果工作区。
- **进度可见**：一次深度分析拆成「分析师 → 多空辩论 → 交易员 → 风控 → 终裁」五个阶段，逐个子任务推送事件。
- **后台执行**：深度分析在线程里跑，刷新页面只是重连 SSE，不会重跑；完成后写入 `data/runs/`，可在侧栏历史回看。
- **结果区**：评级卡、日 K 线（手写 SVG）、多空辩论原文、关键事件、确定性指标表、完整报告。
- **前端零构建**：`src/web/static/` 下原生 JS/CSS，无外链；Markdown 先转义再渲染，页面内置 CSP。

HTTP 接口（便于二次开发）：

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/health` | 模型与数据状态 |
| POST | `/api/chat` | 发起对话 / 分析 |
| GET | `/api/runs` | 历史运行列表 |
| GET | `/api/runs/{id}` | 单次运行详情 |
| GET | `/api/runs/{id}/events` | SSE 事件流 |
| GET | `/api/kline/{code}` | K 线数据 |
| POST | `/api/session/reset` | 重置会话 |

安全边界：校验 `Host` 与 `Origin`、限制请求体与消息长度、静态目录防路径穿越。**没有登录与鉴权，仅用于本机，不要暴露到公网。**

---

## 项目结构

```
stock_analysis/
├── interact.py                  # CLI 主入口
├── interact_simple.py           # 单次查询入口
├── serve.py                     # Web 工作台入口（只绑 127.0.0.1）
├── config/
│   ├── config.yaml.example      # 配置样例（复制为 config.yaml）
│   └── config.yaml              # 本地配置，gitignore
├── src/
│   ├── config.py                # 配置加载（yaml + 环境变量覆盖）
│   ├── conversation/            # 对话层：意图识别 + 工具分发
│   │   ├── agent.py             # 规则优先 + LLM 兜底，事件外送
│   │   ├── context.py           # 会话上下文
│   │   ├── tools/               # 8 个工具：分析 / 深度分析 / 选股 / 对比 /
│   │   │                        #   大盘 / 联网搜索 / 持仓 / 个股信息
│   │   └── utils/stock_resolver.py
│   ├── agents/                  # 多智能体
│   │   ├── analysts/            # 技术 / 基本面 / 新闻 / 情绪 + 团队调度
│   │   ├── researchers/         # Bull / Bear / 辩论协调 / 研究经理
│   │   ├── trader/
│   │   ├── risk/                # 激进 / 保守 / 中性 / 协调 / 风险经理
│   │   ├── portfolio/           # 投资组合经理
│   │   ├── schemas.py           # 结构化输出校验
│   │   └── utils/               # facts 契约 / 报告渲染 / 新闻事件与来源
│   ├── orchestrator/            # 五阶段工作流、流式执行、状态定义、进度显示
│   ├── analysis/                # 纯量化引擎（不依赖 LLM）
│   │   ├── stock.py             # 技术分析核心
│   │   ├── indicators.py        # MA / MACD / KDJ / RSI / BOLL
│   │   ├── patterns.py          # K 线形态
│   │   ├── volume_price.py      # 量价
│   │   ├── position.py          # 持仓风险（回撤 / 波动率 / 夏普）
│   │   └── strategies/          # 价值 / 趋势 / 成长 / 综合选股
│   ├── application/             # 应用编排（LLM 分析、报告、管道）
│   ├── data/                    # 数据层
│   │   ├── unified_data_source.py  # DuckDB 优先，在线源补缺
│   │   ├── warehouse/           # DuckDB 客户端、schema、upsert
│   │   ├── adapter/             # 数据适配器
│   │   ├── collectors/          # AKShare / 东方财富 / 腾讯 / BaoStock
│   │   ├── pipelines/           # 建仓 / 每日更新
│   │   └── processors/          # 清洗、转换
│   ├── llm/                     # OpenAI 兼容客户端、双层模型工厂、连通性探测
│   ├── memory/                  # 经验记忆 + 反思
│   ├── web/                     # Web 层（标准库 http.server + SSE）
│   │   ├── server.py            # 路由 / SSE / 静态文件 / Host·Origin 校验
│   │   ├── service.py           # 对话、K 线、健康状态门面
│   │   ├── runs.py              # 后台执行、事件缓存、data/runs 落盘
│   │   ├── serialize.py         # 工具输出 → 严格 JSON
│   │   └── static/              # 原生前端（index / app / result / kline / md / css）
│   └── utils/                   # 日志、缓存、路径、错误处理
├── scripts/                     # 12 个脚本：建仓、每日更新、回补、6 个验收脚本
├── tests/                       # pytest 用例（25 个测试模块）
├── docs/                        # 架构、设计、计划；archive/ 为历史方案
└── examples/                    # 三个调用示例
```

---

## 数据说明

### 本地仓库

DuckDB 单文件，schema 见 `src/data/warehouse/schemas.py`。截至 **2026-12-02** 本机快照：

| 表 | 内容 | 行数 |
|----|------|------|
| `dim_stock` | 股票维度 | 5,534 |
| `fact_stock_daily` | 个股日 K | 3,598,161 |
| `fact_index_daily` | 指数日 K | 4,230 |
| `fact_stock_valuation` | PE / PB 估值 | 4,094,416 |
| `fact_financial_indicator` | 财务指标 | 82,362 |
| `source_watermarks` | 各数据源更新水位 | 5 |

行情覆盖 2024-01-02 至 2026-12-01，共 705 个交易日；估值覆盖 2024-01-01 至 2026-11-27。**这些数字会随建仓时间与数据源变化，你的本地仓库不会与上表完全一致。**

### 数据来源

| 来源 | 用途 | 说明 |
|------|------|------|
| DuckDB 本地仓库 | 日 K、股票信息、估值 | 主查询路径，离线可用 |
| AKShare | 公告、研报、资金流向、北向持股、龙虎榜、融资融券、财务 | DuckDB 缺数据时补缺 |
| 东方财富 / 腾讯 | 行情、K 线、估值批量拉取 | 建仓与每日更新管道 |
| 百度股市通（baidu_ttm） | PE / PB 历史 | `fact_stock_valuation` 的实际来源 |
| DeepSeek Search API | 个股新闻、行业动态 | 新闻分析师专用；未配 key 时只剩 AKShare 公告 |
| Tavily | 通用联网搜索 | 可选，未配 key 自动跳过 |

AKShare 采集缓存放在 `~/.cache/stock_analysis/akshare`，不随工作区增长；需要改位置时设环境变量 `SA_CACHE_DIR`。

### 数据注意

- **仓库不包含数据**，必须自己跑建仓脚本。数据源都是公开非官方接口，可能限流、改字段或临时失效。
- 数据版权归各原始来源，商用或再分发前请自行确认其条款。
- 不提供实时行情与分钟线；最新数据取决于你最后一次 `daily_update.py`。
- 财务指标与估值是历史回补结果，缺失的股票不会编造，分析中显示「数据不足」。

---

## 配置参考

### 环境变量

| 变量 | 必需 | 作用 |
|------|------|------|
| `LLM_API_KEY` | 是（LLM 功能） | 通用 API Key，quick / deep 的兜底 |
| `LLM_BASE_URL` | 是（LLM 功能） | OpenAI 兼容端点，如 `https://api.deepseek.com` |
| `LLM_MODEL` | 是（LLM 功能） | 模型名，如 `deepseek-flash` |
| `LLM_QUICK_MODEL` / `LLM_QUICK_BASE_URL` / `LLM_QUICK_API_KEY` | 否 | 覆盖 quick 层 |
| `LLM_DEEP_MODEL` / `LLM_DEEP_BASE_URL` / `LLM_DEEP_API_KEY` | 否 | 覆盖 deep 层 |
| `DEEPSEEK_API_KEY` | 否 | 新闻搜索；留空复用 `LLM_API_KEY` |
| `TAVILY_API_KEY` | 否 | 通用联网搜索 |
| `SA_CACHE_DIR` | 否 | AKShare 缓存目录 |
| `LOGURU_LEVEL` | 否 | 日志级别，入口默认 `WARNING` |

优先级（高到低）：`LLM_QUICK_*` / `LLM_DEEP_*` 环境变量 → `config.yaml` 的 `llm.quick/deep` → 通用 `LLM_*`。两层都没配模型名时回退为单一模型；仍缺模型名会直接报错，不会硬编码 `gpt-4` 去撞别家端点。

### 路径

| 路径 | 内容 | 是否入库 |
|------|------|----------|
| `data/warehouse/stock.duckdb` | 行情仓库 | 否 |
| `data/runs/` | Web 每次运行的事件与结果 JSON（最多保留最近 50 条） | 否 |
| `data/memory/` | 辩论 / 风控经验记忆 | 否 |
| `logs/` | 日志 | 否 |
| `intent_stats_report.json` | 意图识别统计（退出时重写） | 否 |

---

## 测试与验收

```bash
# 默认跳过 live 用例（需要真实 LLM / 网络），--basetemp 也已写在 pyproject 里
python -m pytest tests/ -q

# 需要真实模型的用例（会产生 API 费用）
python -m pytest tests/ -m live
```

**当前状态（2026-12-02 实测）**：默认命令 **0 个失败**；`live` 用例默认跳过，其中包含需要真实网络的采集器集成测试。项目尚未接入 CI，改动时请确保默认套件保持全绿。

另有 6 个验收脚本，覆盖数值单位、契约、趋势、数据、离线与历史修复点：

```bash
python scripts/verify_units.py          # 数值单位与格式
python scripts/verify_contracts.py      # 接口签名与列名契约
python scripts/verify_trend.py          # 趋势类选股策略
python scripts/verify_data.py           # 仓库数据完整性
python scripts/verify_offline.py        # 无网络/无 LLM 降级
python scripts/verify_review_fixes.py   # 历史修复点回归
```

它们**必须串行、逐个运行**：共用 DuckDB 单进程锁，并行会报 `Could not set lock` 的假失败。`verify_trend.py` 需要 90 秒以上；`verify_offline.py` 会重写 `intent_stats_report.json`，不要提交该文件。

---

## 已知限制

- **单进程**：DuckDB 文件锁决定了 CLI 与 Web 不能同时开，Web 同一时刻也只能跑一个分析。
- **仅限本机**：Web 无鉴权、无 TLS、无多用户隔离，只绑 `127.0.0.1`。
- **成本与耗时**：一次深度分析要跑十几个智能体回合，通常数分钟；模型越强越慢、越贵。
- **数据非官方**：依赖公开接口，字段变化或限流会导致建仓失败，需要看日志重试。
- **LLM 会犯错**：评级、仓位、叙事由模型生成，可能误读或幻觉；确定性数字有契约保护，定性判断没有。
- **平台验证有限**：主要在 macOS + Python 3.12 上验证；Linux 未系统测试，Windows 只有控制台 UTF-8 兼容处理。
- **不是交易系统**：没有下单、没有回测框架、没有组合账本。
- **个人项目**：更新节奏不固定，Issue 会看，但不保证响应时间。

---

## 常见问题

**启动报 `Could not set lock`**
另一个进程正占用 DuckDB。关掉另一个 `interact.py` / `serve.py`，或检查是否有残留的 Python 进程。

**启动提示 Quick / Deep 模型不可用**
先确认模型名在账号下可用，再确认 `LLM_BASE_URL` 与端点匹配：DeepSeek 官方端点用 `https://api.deepseek.com`（不要加 `/v1`），DashScope 兼容端点则要带 `/compatible-mode/v1`。`401` 多为 key 错，`403 Access to model denied` 多为把 OpenAI 模型名发到了别家端点。

**新闻面总是「数据不足」**
新闻与行业动态走 DeepSeek Search，需要 `DEEPSEEK_API_KEY`（留空时复用 `LLM_API_KEY`，但该 key 必须能访问 DeepSeek）。没有 key 时只能拿到 AKShare 的公告/研报，新闻面会明显变薄。新闻搜索是独立接口，与对话模型分开计费。

**建仓很慢 / 大量失败**
公开接口限流。先用 `--limit 20` 小批量验证，失败清单会写到文件；之后用 `--resume` 从检查点续跑。

**Web 页面打开是空白**
确认从 `serve.py` 启动，而不是直接双击 `index.html`（`file://` 下没有 `/api/*`，CSP 也会拦下脚本）。

---

## 参与贡献

欢迎提 Issue 与 PR。提交前请：

1. 跑一遍 [`测试与验收`](#测试与验收) 里的命令，确认失败数没有增加。
2. 不要提交 `.env`、`config/config.yaml`、`data/`、`logs/`、`output/` 与任何密钥。
3. 新增指标或 agent 时，数值统一走 `src/agents/utils/facts.py`，不要在 prompt 里手拼数字。

代码风格：类型标注 + 中文注释优先解释「为什么」；新增依赖前先确认 `tests/test_project_layout.py` 的依赖守卫。

---

## 许可证

[MIT](LICENSE) © 2026 Su

深度分析的多智能体分工参考了 [TradingAgents](https://github.com/TauricResearch/TradingAgents) 的公开设计；本项目的数据源、量化引擎与实现均为独立编写。


---

### 📡 Follow

free trading signals — daily picks → https://194-242-56-10.sslip.io/m/gh
