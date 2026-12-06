# 深度分析实测问题清单（2026-11-24）

> 来源：模型切换到 DeepSeek `deepseek-flash` 后，对**中际旭创（300308）**跑两轮深度分析
> （多智能体全流程）暴露出的问题。
> 本文档供后续对话接手修改使用。
> 相关日志：`/tmp/deep_300308.log`（第一轮）、`/tmp/deep_300308_v2.log`（第二轮，均已清理或可能失效，复现方式见文末）

---

## 一、两轮结果对比（问题有多严重）

| | 第一轮 | 第二轮（修了窗口后） | 真实值 |
|---|---|---|---|
| 耗时 | 240.8s | 206.8s | — |
| 最终评级 | **减持**（仓位 10%） | **持有**（仓位 30%） | — |
| MACD 论述 | "DIF -44.64 < DEA -40.04，空头，柱 -9.21" | "零轴下金叉，柱 +8.86" | DIF **-71.99** > DEA **-76.42**，柱 **+8.86**（金叉） |
| MA60 | prompt 里是 `nan` | 693.60 | 693.60 |
| VWAP 论述 | — | "价格 417.00 **跌破** VWAP **482.56**" | 30 日口径 VWAP **482.56**（价格在**下方**）；372.92 是 700 根全量口径，见 3.1 更正 |
| 隐含 ROE | — | "约 27%" | **23.57**（2026-09-30 报告期） |

**第一轮的"减持"结论建立在一个被读反的 MACD 上**，方向与实际相反。
第二轮修正后评级从"减持"翻转为"持有"——同一只股票、同一天数据，只因指标窗口不同。

---

## 二、已修复（本轮已改，供核对）

### ✅ 1. 技术分析师取数窗口过短（根因）

**文件**：`src/agents/analysts/technical_analyst.py:118-124`、`src/agents/utils/analyst_tools.py:417`

**问题**：`get_technical_indicators(..., look_back_days=60)`，该参数是**自然日**，
60 自然日 ≈ 41 根 K 线。

后果：
- `MA60` 需要 60 根 → 直接是 `NaN`
- `MACD` 的 EMA(12/26/9) 远未收敛 → DIF 算成 **-66.88**，真实 **-71.99**

**已改**：两处调用 `60 → 250`（≈170 根 K 线，与趋势策略回溯窗口一致）；
`get_technical_indicators` 的默认值也改为 250，并在 docstring 里写明"是自然日不是交易日"。

**验证**：
```bash
python -c "
from src.data.unified_data_source import UnifiedDataSource
from src.agents.analysts.technical_analyst import TechnicalAnalyst
class C:
    model='x'
    def chat_with_system(self, system_prompt='', user_message='', **k):
        self.prompt=user_message; return '占位'
    def chat(self,*a,**k): return '占位'
ds=UnifiedDataSource(); c=C()
TechnicalAnalyst('技术分析师', c, ds).execute({'stock_code':'300308'})
print(c.prompt[c.prompt.find('MA60'):][:200])
"
# 期望：MA60：693.604  /  DIF：-71.99  /  信号：多头运行
```

### ✅ 2. SYSTEM_PROMPT 缺少数值引用约束

**文件**：`src/agents/analysts/technical_analyst.py:60-66`

**问题**：第一轮 prompt 里明确给了 `DIF -66.88 / DEA -69.26 / 信号：多头运行`，
模型却写成 `-44.64 / -40.04 / 空头`，把金叉读成死叉。

**已改**：在 `TECHNICAL_ANALYST.SYSTEM_PROMPT` 增加【数值引用规则】——
原样引用、禁止自行计算或改写、MACD 必须按 DIF 与 DEA 大小关系判断金叉死叉、
缺失值写"数据不足"不许推测填充。

**效果**：第二轮 MACD/均线/布林/KDJ/PE 全部与数据库一致。但**不能根治**（见 3.1）。

---

## 三、未修复

### 🔴 3.1 模型会改写乃至编造指标数值（最高优先级）

**现象**（两轮各出现一次，同一类问题）：

| 指标 | prompt 提供的值 | 报告里写的值 | 性质 |
|---|---|---|---|
| MACD DIF/DEA | -66.88 / -69.26 | -44.64 / -40.04 | 改写 |
| VWAP | 482.56，位置 "below"（30 日口径） | 482.56，"跌破" | 实为**口径误判**，模型读对了 —— 见下方更正 |
| ROE | 23.57 | "约 27%" | 自行推算 |

**为什么危险**：这些数字不是装饰，是决策依据。第一轮正是因为 MACD 被读反，
最终评级从"持有"降为"减持"。

> **更正（2026-11-25 实跑复核）**：VWAP 这一条是误判，模型没有编造。
> 深研路径的情绪分析师用 `get_money_flow_data(look_back_days=30)`：30 自然日
> （22 根）VWAP = **482.56**、价格在**下方**，模型写"跌破 482.56"是**读对了**。
> 原表里的 372.92/"上方"来自 700 根全量的 `VolumePriceAnalyzer.vwap`（标准分析
> 路径），两种口径相差 110 元、方向相反（实测：120 日 725.86、250 日 854.61）。
> 真正的问题是 3.6 的窗口语义没标注，而不是幻觉。
> 教训：看起来像幻觉的数字，先确认 prompt 里到底是什么口径——否则会把口径差异
> 当成编造去治，反而放过了真正该改的地方。

**涉及位置**：
- 技术分析师：`src/agents/analysts/technical_analyst.py`（数值来自 `_format_indicators`）
- 多空辩论 / 研究经理 / 交易员 / 组合经理：`src/agents/researchers/*`、`src/agents/trader/trader.py`、`src/agents/portfolio/portfolio_manager.py`
  —— 都在转述前面 agent 的数字，误差会被逐层放大

**建议方案**（按成本递增）：
1. **输出校验（推荐）**：分析完成后，把 prompt 里的关键指标（MA5/10/20/60、DIF、DEA、MACD柱、K/D/J、RSI、VWAP、PE、PB）与报告文本比对，命中不一致则：
   - 记 warning 并在报告末尾标注"存在数值偏差"
   - 或触发一次重试（temperature 更低）
2. **强制结构化**：让技术分析师先用 `chat_with_system_structured` 输出
   `{trend, macd_signal, key_levels, ...}`，数值字段由程序回填而非模型生成，
   模型只负责解读方向。
3. **提示层收敛**：在最终决策的 prompt 里再次强调"只允许引用给定快照中的数值"。

> 注：`src/conversation/tools/multi_agent_analyze_tool.py` 的多智能体路径与
> `src/analysis/llm/`（死代码）各有一份 context 实现，改的时候别改错副本。

### ✅ 3.1 已修复（2026-11-25）

按方案 2 的收窄版落地——**数值不经过 LLM**，改由程序生成 facts 并注入所有下游 prompt，
不依赖 LLM 结构化输出。

提交：`fc5ce81` NaN 安全 → `9b2fa54` facts 模块 → `4659f69` 三个分析师接入
→ `3b0e631` 9 处报告格式化统一、删 `build_verified_snapshot`
→ `28d04dc` 编排层保留 facts、修 `analyze` 传参

- 新增 `src/agents/utils/facts.py`（extract / merge / render）与 `src/agents/utils/reports.py`
- 链路：分析师 `metadata["facts"]` → `state["xxx_report"]["facts"]` → 统一渲染成
  "确定性指标快照"注入 9 个下游 agent，最终报告展示同一份快照
- 缺数据一律 `数据不足`；英文枚举（above/up/stable/inflow）就地映射中文；
  `_get_macd_signal` 等信号函数不再把 NaN 说成"空头运行"
- 契约测试 `tests/test_facts.py` 29 个，含"喂一个故意把数字写反的 LLM"的场景

**实跑验证**（2026-11-25 收盘 300308，161.7s，评级卖出/仓位 0%）：
报告里出现的全部行情与财务数字（MA5/10/20/60、DIF/DEA/MACD柱、K/D/J、RSI、BOLL、
VWAP、PE/PB/ROE、净利率、增速）100% 与同一份报告内的快照一致，未再出现"金叉/死叉"
误述，MACD 用词为"MACD柱+11.55 … 弱势修复"。唯一无法溯源的是叙述里的"-54% 跌幅"
（快照不含 52 周高点；近 40/60 日高点对应 -58%）——属于"派生数字未标基准"，
可作为方案 1 是否实施时的样本。

### 🟡 3.2 K 线形态识别窗口仅 30 自然日

**文件**：`src/agents/analysts/technical_analyst.py:191`

```python
start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
```

30 自然日 ≈ 20 根 K 线。形态识别（早晨之星、吞没、头肩等）通常需要更多历史来确认，
且"黄昏之星"这类组合形态在 20 根里可识别范围很窄。

**建议**：改为 90~120 自然日；或与指标窗口统一走同一个取数函数，避免两套窗口。

### 🟡 3.3 微博舆情接口报错

**文件**：`src/agents/utils/analyst_tools.py:1199`（`get_weibo_sentiment` 的 except 分支）

日志原文：
```
ERROR | src.agents.utils.analyst_tools:get_weibo_sentiment:1199 - 获取微博舆情失败: ('Lengths must match to compare', (50,), (4,))
```

`(50,)` 与 `(4,)` 是 pandas/numpy 的比较长度不匹配——某处拿 50 行的序列和 4 个元素的
阈值/列表做比较。属于该函数内部实现问题，报错被 catch 掉，导致情绪分析缺少微博维度。

**建议**：定位到具体比较语句（大概率是 `df['score'] > [阈值列表]` 或日期切片错位），
修好后情绪分析师能拿到更完整的输入。

> **2026-11-25**：整个微博源已移除。该接口只覆盖约 50 只热门股，对绝大多数股票返回
> "不在覆盖范围"，在 `data_completeness` 里长期是 0 分却占着分母，性价比不足。

### 🟡 3.4 东方财富接口代理失败

日志原文：
```
WARNING | 获取 300308 信息失败: HTTPSConnectionPool(host='push2.eastmoney.com', port=443):
Max retries exceeded ... (Caused by ProxyError('Unable to connect to proxy', RemoteDisconnected(...)))
```

不影响主流程（DuckDB 有数据），但说明环境的 HTTP 代理配置对 eastmoney 不通。
**建议**：确认 `.env` / 系统代理设置，或给 akshare 调用加 `trust_env=False`。

> **2026-11-25 复核**：东方财富的搜索接口与公告接口在当前环境都可达（HTTP 200、带日期），
> 上面这条是推流接口（`push2`）与沙箱代理的问题，不是新闻获取失败的原因。
> 真正原因见下：akshare 1.18.81 的 `stock_news_em` 里 `str.replace(r"\u3000", regex=True)`
> 在 pandas 3.0.5（pyarrow 字符串后端）下必抛 `ArrowInvalid: invalid escape sequence: \u`，
> 发生在联网之后、清洗阶段——所以每次深度分析的新闻段都是空的。
> 已改为 DeepSeek Search API（`src/agents/utils/news_sources.py`），并删除该函数。

### 🟡 3.5 `look_back_days` 语义容易踩坑

**文件**：`src/agents/utils/analyst_tools.py` 内多个函数（22、77、309、386 行附近）
都以"自然日"为单位，但名字看起来像"K 线根数"。

本次 bug 就是因此产生。虽然已把默认值调到 250，但只要有人再传小值就会重现。

**建议**：改名为 `look_back_calendar_days`，或改成按**交易日条数**取数
（`LIMIT n` 而非 `date >= now - n days`），从接口层面消除歧义。

### 🟢 3.6 VWAP 的计算窗口语义

**文件**：`src/analysis/volume_price.py:197`（`VolumePriceAnalyzer.vwap`）

当前用**全量历史**（700 根，约 2 年 10 个月）算成交量加权均价，得 372.92。
VWAP 通常指日内或某一段持仓周期的均价，用它判断"当前价在上方/下方"意义偏弱，
且报告转述时不会说明窗口，读者无从判断。

**建议**：明确口径（如近 20/60 日），并在指标名或文案里体现窗口。

> 2026-11-25 复核：这正是 3.1 里 VWAP"编造"误判的来源——全量 700 根 = 372.92/上方，
> 30 自然日 = 482.56/下方，120 日 = 725.86，250 日 = 854.61。窗口不同，结论方向相反。
> 现状：facts 快照已带上"VWAP计算窗口(自然日)"一行，口径对读者可见；口径本身仍待定。

---

## 四、本轮已完成的其他改动（背景，非问题）

- 模型切到 DeepSeek `deepseek-flash`：`config/config.yaml`、`.env`
- 修复"DeepSeek 思考模式默认开启"导致 quick 层实际仍在思考的问题
  （`src/llm/openai_client.py:_thinking_kwargs`，三态 None/True/False）
- `max_tokens` 按官方默认调整：quick 8192、deep 65536
- `create_llm_pair` 透传 temperature/max_tokens/timeout/thinking；去掉 `"gpt-4"` 硬编码兜底
- 新增 `src/utils/llm_error.py` 统一 401/402/403/429/网络的分类与文案

---

## 五、复现方式

```bash
# 单只股票的深度分析（约 3.5 分钟，10+ 次 LLM 调用）
python -c "
from src.data.unified_data_source import UnifiedDataSource
from src.conversation.agent import StockAnalysisAgent
from src.llm import create_llm_pair
q, d = create_llm_pair()
agent = StockAnalysisAgent(llm_client=q, adapter=UnifiedDataSource(), deep_llm=d)
print(agent.chat('深度分析 300308'))
"

# 只看技术分析师拿到的指标（不花钱，秒级）
python -c "
from src.data.unified_data_source import UnifiedDataSource
from src.agents.analysts.technical_analyst import TechnicalAnalyst
class C:
    model='x'
    def chat_with_system(self, system_prompt='', user_message='', **k):
        self.prompt=user_message; return '占位'
    def chat(self,*a,**k): return '占位'
ds=UnifiedDataSource(); c=C()
TechnicalAnalyst('技术分析师', c, ds).execute({'stock_code':'300308'})
print(c.prompt)
"
```

**参照基准**（2026-11-24 收盘，300308）：

```
收盘 417.00  涨跌 -0.05%  成交额 285.83亿
MA5 406.42  MA10 435.12  MA20 477.52  MA60 693.60
DIF -71.99  DEA -76.42  MACD 8.86（金叉，DIF>DEA）
K 17.16  D 17.00  J 17.48   RSI 34.81
BOLL 上 618.89 / 中 477.52 / 下 336.16
VWAP 372.92（700 根全量口径，价格在上方）；30 自然日口径为 482.56（价格在下方）
PE 18.97  PB 5.21   ROE 23.57（2026-09-30）
```

---

## 六、验证与回归基线

改动后请跑：

```bash
python scripts/verify_units.py        # 期望 14 通过 / 0 失败
python scripts/verify_contracts.py    # 期望  8 通过 / 0 失败
python scripts/verify_trend.py        # 期望  7 通过 / 0 失败
python scripts/verify_data.py         # 期望  8 通过 / 0 失败
python scripts/verify_offline.py      # 期望 14 通过 / 0 失败
python scripts/verify_review_fixes.py # 期望  8 通过 / 0 失败

python -m pytest tests/ -q --no-header \
  --ignore=tests/test_debate_live.py --ignore=tests/test_workflow.py
# 期望：14 failed / 89 passed / 12 errors（已知基线，不要因修复而增加失败数）
```

> pytest 的 14 个失败与 12 个 error 是**既有问题**（如 `MockLLMClient` 缺
> `chat_with_system_structured`、collectors 的网络用例），与本次改动无关。


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
