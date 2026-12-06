# 分析师数值契约（问题 3.1）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 让深度分析里所有被下游引用的指标数值由程序生成并原样传递，LLM 只负责解读，从根上消除"MACD 读反 / VWAP 编造 / ROE 推算"这类会改变评级的数值漂移。

**Architecture:** 把方案 2 收窄为"数值不经过 LLM"：分析师算出的确定性数值存进 `AgentResult.metadata["facts"]`，编排层原样保留，再由一个统一的 `render_facts` 渲染成表格，注入**每一个**下游 agent 的 prompt（分析师自己的 prompt 也用同一个渲染函数，保证上游下游看到的数字逐字相同）。不依赖 LLM 结构化输出。同时修掉"缺数据时程序自己给出看空信号"的确定性 bug。

**Tech Stack:** Python 3 / pandas / pytest。无新增依赖。

**Spec:** `docs/deep_analysis_issues_2026-11-24.md` 第三节 3.1（三个方案中的方案 2），以及 2026-11-24 的代码审查结论（见 `.workbuddy/memory/2026-11-24.md`）。

## Global Constraints

- 解释器固定用 conda 环境：`<conda-env>/bin/python`（下文记作 `$PY`；系统默认 python 没有 pandas）。所有命令在项目根目录 `<repo-root>` 下执行。
- **开工前先处理工作区**：当前有约 30 个文件未提交（含本计划要改的 `technical_analyst.py`、`analyst_tools.py`）。请先由用户决定是否把现状提交为一个基线提交；之后每个任务只 `git add` 该任务列出的文件，不要 `git add -A`。
- 回归基线（任何任务结束后不得变差）：
  - `scripts/verify_units.py` 14 通过、`verify_contracts.py` 8、`verify_trend.py` 7、`verify_data.py` 8、`verify_offline.py` 14、`verify_review_fixes.py` 8，均 0 失败
  - `$PY -m pytest tests/ -q --no-header -p no:cacheprovider --basetemp=./.pytest_tmp --ignore=tests/test_debate_live.py --ignore=tests/test_workflow.py` → `14 failed / 89 passed / 12 errors`（既有问题，failed/errors 数不得增加）
  - **`--basetemp` 不能省**：在受限沙箱里 `/tmp/pytest-of-*` 的 `mkdir` 会被拦（`FileExistsError`），所有用 `tmp_path` 的测试会额外报 error（实测 11 个），看起来像回归。指到工作区后与基线一致。
- 不改 `src/analysis/llm/`（死代码副本）；不改指标算法本身（`src/analysis/indicators.py`、`src/analysis/volume_price.py`）。
- 缺失/非有限数值一律渲染为 `数据不足`，任何 prompt 中不得出现 `nan`、`None`、`NaN`。
- 不在本计划范围（另行处理）：3.2 K 线窗口、3.3 微博接口、3.4 代理、3.5 `look_back_days` 改名、3.6 VWAP 口径调整、流式路径的辩论 history、方案 1 的输出校验器。方案 1 的去留见文末"后续"。

## Review Focus

这些是 spec 没写、但真实数据里一定会遇到的情况；每条都已被对应任务的测试钉住：

1. 上市不足 60 个交易日的次新股：MA60 为 NaN → 必须输出 `数据不足`，prompt 里不能有 `nan`（Task 1）。
2. 指标列缺失或为 NaN（停牌、数据缺口）：MACD/RSI/KDJ 信号不得落到"空头运行/偏弱"，必须是 `数据不足`（Task 1）。
3. state 里的分析师报告是外部预置的 `{"content": ...}`（现有全部测试夹具都如此，无 facts）：`format_analyst_reports` 必须照常工作且不输出事实块（Task 4）。
4. 分析师取数失败（`success=False`，metadata 无 facts）：编排层不崩溃，facts 落为 `{}`（Task 5）。
5. 财务数据缺失（adapter 无 `get_latest_financial` 或返回空）：基本面 prompt 不诱导推算，ROE 显示 `数据不足`（Task 2、Task 3）。

---

### Task 1: 指标提取与信号的 NaN 安全

**Files:**
- Modify: `src/agents/utils/analyst_tools.py:120-176`（`get_technical_indicators` 的提取段）、`:531-572`（`_get_macd_signal`、`_get_kdj_status`、`_get_rsi_status`）、`:595-659`（`_determine_trend`）
- Test: `tests/test_facts.py`

**Interfaces:**
- Produces: `to_float(value: Any) -> Optional[float]`（模块级公开函数，`analyst_tools.py`）：值为 None、NaN、inf 或无法转 float 时返回 `None`，否则返回 float。**注意与现状的差异：`0` 现在返回 `None`，改后返回 `0.0`。**
- Produces: `_get_macd_signal` 返回值集合变为 `{金叉, 死叉, 多头运行, 空头运行, 中性, 数据不足}`；`_get_rsi_status` 与 `_get_kdj_status` 在输入非有限时返回 `数据不足`。

- [x] **Step 1: 写失败测试**（新建 `tests/test_facts.py`）

```python
import json
import math
import pandas as pd
import pytest

from src.agents.utils import analyst_tools as at


def test_to_float_rejects_non_finite():
    assert at.to_float(float("nan")) is None
    assert at.to_float(None) is None
    assert at.to_float(float("inf")) is None
    assert at.to_float("abc") is None
    assert at.to_float(0) == 0.0
    assert at.to_float(pd.Series([1.5]).iloc[0]) == 1.5


def test_macd_signal_never_bearish_on_missing_data():
    nan = float("nan")
    both_nan = pd.Series({"DIF": nan, "DEA": nan})
    assert at._get_macd_signal(both_nan, both_nan) == "数据不足"
    assert at._get_macd_signal(pd.Series(), pd.Series()) == "数据不足"  # 列缺失
    flat = pd.Series({"DIF": 0.0, "DEA": 0.0})
    assert at._get_macd_signal(flat, flat) == "中性"
    assert at._get_macd_signal(pd.Series({"DIF": 1.0, "DEA": 0.9}), pd.Series({"DIF": 0.8, "DEA": 0.9})) == "金叉"
    assert at._get_macd_signal(pd.Series({"DIF": 1.0, "DEA": 0.9}), pd.Series({"DIF": 1.1, "DEA": 0.9})) == "多头运行"


def test_rsi_kdj_status_on_nan_is_insufficient():
    assert at._get_rsi_status(float("nan")) == "数据不足"
    assert at._get_kdj_status(pd.Series({"K": float("nan"), "J": float("nan")})) == "数据不足"


def test_short_history_has_no_nan_in_result():
    df = pd.DataFrame({
        "open": [10.0] * 30, "high": [10.5] * 30, "low": [9.5] * 30,
        "close": [10.0 + 0.1 * i for i in range(30)],
        "volume": [1000.0] * 30, "amount": [10000.0] * 30,
    })
    result = at.get_technical_indicators(_Adapter(df), "000001")
    assert result["success"] is True
    assert result["indicators"]["ma"]["ma60"] is None
    text = json.dumps(result, ensure_ascii=False, default=str)
    assert "NaN" not in text and "nan" not in text
    assert result["trend"]["long"] == "unknown"   # 现状：MA60 为 NaN 时被判成 sideways


class _Adapter:
    def __init__(self, df): self.df = df
    def get_stock_daily(self, code, start_date=None, end_date=None): return self.df
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: FAIL（`to_float` 不存在；`_get_macd_signal` 返回 `空头运行`；`_get_rsi_status` 返回 `偏弱`；`ma60` 是 nan）

- [x] **Step 3: 实现**

- 在 `analyst_tools.py` 顶部模块级加 `to_float`。
- `get_technical_indicators` 120-176 行：所有 `float(latest.get(X, 0)) if latest.get(X) else None` 改为 `to_float(latest.get(X))`（`atr` 同理）。
- `_get_macd_signal`：`dif`/`dea` 任一非有限 → `数据不足`；原有金叉/死叉判断保留；末尾 `dif > dea` → `多头运行`，`dif < dea` → `空头运行`，否则 → `中性`。`prev` 的值照旧用 `to_float` 取，为 `None` 时两个穿越比较自然为假，落到状态判断。
- `_get_rsi_status`：入参经 `to_float` 为 `None` → `数据不足`。`_get_kdj_status`：`k` 或 `j` 经 `to_float` 为 `None` → `数据不足`。
- `_determine_trend`：`ma5/ma10/ma20/ma60` 改用 `to_float` 读取；`ma5/ma10/ma20` 任一为 `None` 时返回与"不足 20 根"相同的 unknown 字典；`ma60` 为 `None` 时长期趋势为 `unknown`。
- `get_technical_indicators` 返回值新增 `"bars": len(df_with_indicators)`（实际参与计算的 K 线条数，Task 2 用）。

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 4 passed

- [x] **Step 5: 回归 + 提交**

Run: 全局约束里的 6 个 verify 脚本与 pytest 命令，结果等于基线。
Commit: `git add src/agents/utils/analyst_tools.py tests/test_facts.py && git commit -m "fix: 指标提取与信号判断对 NaN 安全，缺数据不再输出看空信号"`

---

### Task 2: facts 模块 + 取数函数补齐字段

**Files:**
- Create: `src/agents/utils/facts.py`
- Modify: `src/agents/utils/analyst_tools.py:194-248`（`get_fundamental_data`）、`:305-365`（`get_money_flow_data`）
- Create: `tests/fakes.py`（后续所有任务共用的假 adapter / 假 LLM）
- Test: `tests/test_facts.py`（追加）

**Interfaces:**
- Consumes: `to_float`（Task 1）。
- Produces（`facts.py`，全部为纯函数）:
  - `extract_technical_facts(tech_data: Dict[str, Any]) -> Dict[str, Any]`
  - `extract_flow_facts(money_flow_data: Dict[str, Any]) -> Dict[str, Any]`
  - `extract_fundamental_facts(fund_data: Dict[str, Any]) -> Dict[str, Any]`
  - `merge_facts(*fact_dicts: Dict[str, Any]) -> Dict[str, Any]`（后面的覆盖前面的同名键）
  - `render_facts(facts: Dict[str, Any]) -> str`（空 dict 返回 `""`）
- Produces（`analyst_tools.py`）: `get_money_flow_data` 返回值新增 `close: Optional[float]`、`vwap_window_days: int`；`get_fundamental_data` 返回值新增 `financial: Dict[str, Any]`（adapter 无 `get_latest_financial`、调用异常或返回空时为 `{}`）。

事实键与渲染口径（键名 → 中文名 → 格式）：

| 键 | 中文名 | 格式 |
|---|---|---|
| close / ma5 / ma10 / ma20 / ma60 / support / resistance / boll_upper / boll_mid / boll_lower | 收盘价 / MA5 … / 支撑位 / 压力位 / 布林上轨 / 中轨 / 下轨 | 2 位小数 |
| bars | K线条数 | 整数 |
| pct_change | 涨跌幅 | 2 位小数 + `%` |
| dif / dea / macd_hist | DIF / DEA / MACD柱 | 4 位小数 |
| macd_signal | MACD信号 | 原样字符串 |
| k / d / j | K / D / J | 2 位小数 |
| kdj_status / rsi_status / boll_position | KDJ状态 / RSI状态 / 布林位置 | 原样 |
| rsi | RSI | 2 位小数 |
| trend_short / trend_medium / trend_long | 短期趋势 / 中期趋势 / 长期趋势 | 原样 |
| trend_strength | 趋势强度(0-100) | 整数 |
| vwap / vwap_window_days | VWAP / VWAP计算窗口(自然日) | 2 位小数 / 整数 |
| vwap_position | 价格相对VWAP | `above→上方`、`below→下方`、`near→附近` |
| obv_trend | OBV趋势 | `up→上升`、`down→下降`、`sideways→横盘` |
| volume_trend | 成交量趋势 | 同上映射 |
| volume_price_relation | 量价关系 | 原样 |
| money_flow_status | 资金流向 | `inflow→流入`、`outflow→流出`、`balanced→平衡` |
| pe / pb | PE / PB | 2 位小数 |
| evaluation | 估值评估 | 原样 |
| roe / net_margin / revenue_growth / profit_growth / debt_ratio | ROE / 净利率 / 营收增速 / 利润增速 / 资产负债率 | 2 位小数 + `%` |
| report_date | 财报报告期 | 原样 |

`render_facts` 输出一张 Markdown 表 `| 指标 | 数值 |`，按上表顺序输出**存在的键**，值为 `None` 时写 `数据不足`。

- [x] **Step 1: 新建 `tests/fakes.py`**

```python
import math
import pandas as pd

FINANCIAL = {"roe": 23.57, "net_margin": 20.11, "revenue_growth": 12.5,
             "profit_growth": 30.2, "debt_ratio": 40.3, "report_date": "2026-09-30"}


def make_daily(bars: int = 300) -> pd.DataFrame:
    rows = []
    for i in range(bars):
        close = 100 + 0.5 * i + 5 * math.sin(i / 7)
        rows.append({"open": close - 0.5, "high": close + 1.0, "low": close - 1.2, "close": close,
                     "volume": 1_000_000 + 10_000 * (i % 13)})
    df = pd.DataFrame(rows)
    df["date"] = pd.date_range("2025-01-01", periods=bars, freq="D")
    df["pct_change"] = df["close"].pct_change() * 100
    df["amount"] = df["close"] * df["volume"]
    return df


class FakeAdapter:
    """确定性 adapter：不依赖 DuckDB 与网络"""
    def __init__(self, bars: int = 300, with_financial: bool = True):
        self.daily, self.with_financial = make_daily(bars), with_financial
    def get_stock_daily(self, code, start_date=None, end_date=None): return self.daily.copy()
    def get_stock_info(self, code, date_=None):
        return {"code": str(code).zfill(6), "name": "测试股份", "pe": 18.97, "pb": 5.21, "circ_share": 1.1e9}
    def get_market_statistics(self, end_date=None): return {}
    def get_latest_financial(self, code, as_of=None):
        return dict(FINANCIAL) if self.with_financial else {}


class CapturingLLM:
    model = "fake"
    def __init__(self, reply: str = "占位"):
        self.prompts, self.reply = [], reply
    def chat_with_system(self, system_prompt="", user_message="", **kwargs):
        self.prompts.append(user_message); return self.reply
    def chat(self, *a, **k): return self.reply
    def chat_with_system_structured(self, **k): return None
```

- [x] **Step 2: 写失败测试**（追加到 `tests/test_facts.py`）

```python
from tests.fakes import FakeAdapter
from src.agents.utils import facts

TECH = {"price": {"close": 417.0, "pct_change": -0.05},
        "indicators": {"ma": {"ma5": 406.42, "ma10": 435.12, "ma20": 477.52, "ma60": None},
                       "macd": {"dif": -71.9912, "dea": -76.42, "macd": 8.86, "signal": "多头运行"}},
        "trend": {"short": "up", "medium": "down", "long": "down", "strength": 20},
        "levels": {"support": 336.16, "resistance": None}}


def test_extract_and_render_technical_facts():
    f = facts.extract_technical_facts(TECH)
    assert f["ma60"] is None and f["macd_signal"] == "多头运行"
    text = facts.render_facts(f)
    assert "| DIF | -71.9912 |" in text and "| MA60 | 数据不足 |" in text
    assert "nan" not in text.lower()


def test_render_facts_empty_is_empty_string():
    assert facts.render_facts({}) == ""


def test_flow_facts_carry_chinese_position_and_window():
    data = at.get_money_flow_data(FakeAdapter(), "000001")
    assert data["vwap_window_days"] == 30 and data["close"] is not None
    f = facts.extract_flow_facts(data)
    assert f["vwap_position"] in ("上方", "下方", "附近")
    assert "| VWAP计算窗口(自然日) | 30 |" in facts.render_facts(f)


def test_fundamental_financial_missing_is_empty():
    class NoFin(FakeAdapter):
        pass  # 故意不提供 get_latest_financial
    NoFin.get_latest_financial = None
    data = at.get_fundamental_data(NoFin(), "000001")
    assert data["financial"] == {} and data["pe"] == 18.97
    f = facts.extract_fundamental_facts(data)
    assert f["roe"] is None and "| ROE | 数据不足 |" in facts.render_facts(f)


def test_fundamental_financial_present():
    data = at.get_fundamental_data(FakeAdapter(), "000001")
    f = facts.extract_fundamental_facts(data)
    assert f["roe"] == 23.57 and f["report_date"] == "2026-09-30"
    assert "| ROE | 23.57% |" in facts.render_facts(f)


def test_merge_facts_later_wins():
    assert facts.merge_facts({"a": 1, "b": 1}, {"b": 2}) == {"a": 1, "b": 2}
```

- [x] **Step 3: 跑测试确认失败**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 新增 6 个中除 `test_render_facts_empty_is_empty_string` 外全部 FAIL（`ModuleNotFoundError: facts`）

- [x] **Step 4: 实现**

- **先确认单位**：跑 `$PY -c "from src.data.unified_data_source import UnifiedDataSource as U; print(U().get_latest_financial('300308'))"`，确认 `roe / net_margin / revenue_growth / profit_growth / debt_ratio` 是百分数（如 `23.57` 表示 23.57%）。若不是百分数，在 `_LABELS` 里改格式并在提交信息里注明。
- 新建 `facts.py`：三个 `extract_*`、`merge_facts`、`render_facts`，口径按上表。中文映射写在模块级常量里，不要散在函数体中。
- `get_money_flow_data`：返回值加 `"close": to_float(latest.get("close"))`、`"vwap_window_days": look_back_days`。
- `get_fundamental_data`：`getter = getattr(adapter, "get_latest_financial", None)`，可调用时 `getter(code, end_date) or {}`，异常只 `logger.warning` 并取 `{}`；返回值加 `"financial"`。

- [x] **Step 5: 跑测试确认通过**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 10 passed

- [x] **Step 6: 回归 + 提交**

Commit: `git add src/agents/utils/facts.py src/agents/utils/analyst_tools.py tests/fakes.py tests/test_facts.py && git commit -m "feat: 新增确定性指标 facts 模块（提取/合并/渲染）"`

---

### Task 3: 三个分析师接入 facts

**Files:**
- Modify: `src/agents/analysts/technical_analyst.py:60-64`（SYSTEM_PROMPT 规则）、`:213-316`（`_build_analysis_prompt`）、`:165-171`（metadata）
- Modify: `src/agents/analysts/sentiment_analyst.py:157-164`、`:185-263`
- Modify: `src/agents/analysts/fundamental_analyst.py:37-65`（SYSTEM_PROMPT）、`:160-167`、`:179-228`
- Test: `tests/test_facts.py`（追加）

**Interfaces:**
- Consumes: `facts.extract_*`、`facts.render_facts`（Task 2）。
- Produces: 三个分析师的 `AgentResult.metadata` 新增 `facts: Dict[str, Any]`。`technical_report` 的 facts = `extract_technical_facts(tech_data)`；`sentiment_report` = `extract_flow_facts(money_flow_data)`；`fundamental_report` = `extract_fundamental_facts(fund_data)`。

- [x] **Step 1: 写失败测试**（追加）

```python
from tests.fakes import CapturingLLM
from src.agents.analysts.technical_analyst import TechnicalAnalyst
from src.agents.analysts.sentiment_analyst import SentimentAnalyst
from src.agents.analysts.fundamental_analyst import FundamentalAnalyst

SWAPPED = "DIF -44.64 < DEA -40.04，空头；VWAP 482.56，跌破；隐含 ROE 约 27%"


def _facts_case(agent_cls):
    """喂一个故意把数值写反的 LLM，断言它拿到的 prompt 与留下的 facts 都是真值"""
    llm, adapter = CapturingLLM(SWAPPED), FakeAdapter()
    result = agent_cls("x", llm, adapter).execute({"stock_code": "000001"})
    rendered = facts.render_facts(result.metadata["facts"])
    assert rendered and rendered in llm.prompts[0]  # prompt 里的数字与 facts 逐字相同
    assert "nan" not in llm.prompts[0].lower()


def test_technical_analyst_prompt_and_facts_use_same_rendering():
    result = _facts_case(TechnicalAnalyst)
    truth = at.get_technical_indicators(FakeAdapter(), "000001")
    assert result.metadata["facts"]["dif"] == pytest.approx(truth["indicators"]["macd"]["dif"])


def test_sentiment_analyst_facts_have_chinese_vwap_position():
    result = _facts_case(SentimentAnalyst)
    assert "above" not in result.metadata["facts"]["vwap_position"]


def test_fundamental_analyst_gets_real_roe():
    result = _facts_case(FundamentalAnalyst)
    assert result.metadata["facts"]["roe"] == 23.57


def test_fundamental_without_financial_says_insufficient():
    llm, adapter = CapturingLLM(), FakeAdapter(with_financial=False)
    result = FundamentalAnalyst("x", llm, adapter).execute({"stock_code": "000001"})
    assert result.metadata["facts"]["roe"] is None
    assert "| ROE | 数据不足 |" in llm.prompts[0]


def test_prompt_rules_no_longer_conflict_with_data():
    assert '以数据中的"MACD信号"字段为准' in TechnicalAnalyst.SYSTEM_PROMPT
    assert "数据边界" in FundamentalAnalyst.SYSTEM_PROMPT
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 新增 5 个 FAIL（`metadata` 无 `facts` 键 → KeyError）

- [x] **Step 3: 实现**

- 三个分析师：metadata 加 `"facts": facts.extract_xxx(...)`。
- 三个 `_build_analysis_prompt`：把手写的指标段（技术面的"## 技术指标"全部小节、资金面的"### VWAP分析"、基本面的"## 估值指标"）替换为 `render_facts(...)` 的输出，其余段落（股票信息、形态、市场统计、输出要求）不动。基本面在事实表上方加一行 `- ROE 等财务指标报告期：{report_date}`（无数据时写 `数据不足`）。
- `TechnicalAnalyst.SYSTEM_PROMPT` 第 62-63 行"引用 MACD 时同时给出…不要只凭趋势方向下结论"替换为：
  `- 信号名称以数据中的"MACD信号"字段为准（金叉/死叉/多头运行/空头运行/中性/数据不足），不要自行改称或推断穿越。`
- `FundamentalAnalyst.SYSTEM_PROMPT` 的"分析要点"之前插入：
  `【数据边界】只分析下方数据中给出的指标。需要但未给出的指标（现金流、行业对比、估值历史分位等）直接写"数据不足"，禁止用 PB/PE 等已有数值推算其他指标。`

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 15 passed

- [x] **Step 5: 回归 + 提交**

Commit: `git add src/agents/analysts/technical_analyst.py src/agents/analysts/sentiment_analyst.py src/agents/analysts/fundamental_analyst.py tests/test_facts.py && git commit -m "feat: 技术/情绪/基本面分析师输出确定性 facts，prompt 改用统一渲染"`

---

### Task 4: 统一下游报告格式化，事实块注入所有下游 agent

**Files:**
- Create: `src/agents/utils/reports.py`
- Modify（把 `_get_analyst_reports` 的方法体换成一行委托）: `src/agents/researchers/bull_researcher.py`、`bear_researcher.py`、`research_manager.py`、`src/agents/trader/trader.py`、`src/agents/portfolio/portfolio_manager.py`、`src/agents/risk/aggressive_analyst.py`、`conservative_analyst.py`、`neutral_analyst.py`、`risk_manager.py`
- Modify（删除快照注入）: `src/agents/trader/trader.py:105-122、172-189`、`src/agents/portfolio/portfolio_manager.py:122-129、206-224`
- Delete: `src/agents/utils/analyst_tools.py:382-513`（`build_verified_snapshot`）
- Test: `tests/test_facts.py`（追加）

**Interfaces:**
- Consumes: `facts.merge_facts`、`facts.render_facts`（Task 2）；报告 dict 的 `facts` 键（Task 3）。
- Produces: `format_analyst_reports(state: Dict[str, Any], max_chars: Optional[int] = None) -> str`（`reports.py`）。行为：
  1. 四个键 `technical_report / fundamental_report / news_report / sentiment_report` 按此顺序各输出 `### {标题}\n{content}`；`max_chars` 给定时截断为 `content[:max_chars]...`。值为 `None`、缺失、或 content 为空时跳过。四项都没有时返回 `暂无分析师报告`。
  2. 之后把各报告 dict 的 `facts` 按 `sentiment → fundamental → technical` 顺序 `merge_facts`，非空则追加事实块（见 Step 3 的固定文案）。**事实块不参与截断。**

- [x] **Step 1: 写失败测试**（追加）

```python
from src.agents.utils.reports import format_analyst_reports
from src.agents.researchers import BullResearcher, BearResearcher, ResearchManager
from src.agents.trader.trader import Trader
from src.agents.portfolio.portfolio_manager import PortfolioManager
from src.agents.risk import AggressiveAnalyst, ConservativeAnalyst, NeutralAnalyst, RiskManager
from src.agents.utils import analyst_tools as at

DOWNSTREAM = [BullResearcher, BearResearcher, ResearchManager, Trader, PortfolioManager,
              AggressiveAnalyst, ConservativeAnalyst, NeutralAnalyst, RiskManager]


def test_reports_without_facts_unchanged():
    state = {"technical_report": {"content": "技术分析"}}
    assert format_analyst_reports(state) == "### 技术分析\n技术分析"
    assert format_analyst_reports({}) == "暂无分析师报告"


def test_facts_block_appended_not_truncated():
    state = {"technical_report": {"content": "甲" * 800, "facts": facts.extract_technical_facts(TECH)}}
    text = format_analyst_reports(state, max_chars=500)
    assert text.startswith("### 技术分析\n" + "甲" * 500 + "...")
    assert "| DIF | -71.9912 |" in text and "唯一真相源" in text


def test_every_downstream_agent_sees_facts():
    state = {"technical_report": {"content": "DIF -44.64 空头", "facts": facts.extract_technical_facts(TECH)}}
    for cls in DOWNSTREAM:
        agent = cls(CapturingLLM())
        assert "| DIF | -71.9912 |" in agent._get_analyst_reports(state), cls.__name__


def test_verified_snapshot_removed():
    assert not hasattr(at, "build_verified_snapshot")
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 新增 4 个 FAIL（`ModuleNotFoundError: reports`）

- [x] **Step 3: 实现**

- 新建 `reports.py::format_analyst_reports`，行为按 Interfaces。事实块固定文案（原文照抄）：

```
## 确定性指标快照（程序计算，唯一真相源）
{render_facts(merged)}
以上数值由程序计算。分析师报告或辩论内容中的数值若与此冲突，以此为准；不得引用未在此出现的指标数值。
```

- 9 个 agent 的 `_get_analyst_reports` 改为 `return format_analyst_reports(state)`；`PortfolioManager` 用 `max_chars=500`（保持现有截断行为）。方法名与调用处不动。
- `Trader`、`PortfolioManager`：删掉 `snapshot = build_verified_snapshot(...)` 段、`_build_prompt` 的 `snapshot` 形参与两行注入。构造函数签名不动。
- 删除 `build_verified_snapshot`（含其未被使用的 `look_back_days` 形参）。

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 19 passed

- [x] **Step 5: 回归 + 提交**

Commit（只加这 12 个文件）: `git add src/agents/utils/reports.py src/agents/utils/analyst_tools.py src/agents/researchers/bull_researcher.py src/agents/researchers/bear_researcher.py src/agents/researchers/research_manager.py src/agents/trader/trader.py src/agents/portfolio/portfolio_manager.py src/agents/risk/aggressive_analyst.py src/agents/risk/conservative_analyst.py src/agents/risk/neutral_analyst.py src/agents/risk/risk_manager.py tests/test_facts.py && git commit -m "refactor: 统一分析师报告格式化，确定性事实块注入全部下游 agent，移除重复快照"`

---

### Task 5: 编排层保留 facts + 修 `analyze()` 传参 + 最终报告展示快照

**Files:**
- Modify: `src/orchestrator/workflow.py:248-292`（`_run_analysts`）
- Modify: `src/conversation/tools/multi_agent_analyze_tool.py:531-557`（`_format_result` 的分析师汇总段）
- Modify: `src/agents/utils/reports.py`（新增 `facts_block`）
- Test: `tests/test_facts.py`（追加）

**Interfaces:**
- Consumes: Task 3 的 `metadata["facts"]`、Task 4 的 `format_analyst_reports`。
- Produces: `facts_block(state: Dict[str, Any]) -> str`（`reports.py`）：只生成事实块，无 facts 时返回 `""`；`format_analyst_reports` 改为调用它。
- Produces: `state["technical_report"]` 等四个键的值变为 `{"content": str, "facts": Dict[str, Any]}`（取数失败时 `facts` 为 `{}`）。阻塞路径与流式路径都经过 `_run_analysts`，一并生效。

- [x] **Step 1: 写失败测试**（追加）

```python
from unittest.mock import patch
from src.orchestrator.workflow import AnalysisWorkflow
from src.orchestrator.states import WorkflowConfig
from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool


def _workflow(bars=300, llm=None):
    cfg = WorkflowConfig(max_debate_rounds=1, max_risk_rounds=1, enable_memory=False,
                         enable_reflection=False, selected_analysts=["technical", "fundamental", "sentiment"])
    return AnalysisWorkflow(llm_client=llm or CapturingLLM(SWAPPED), config=cfg, adapter=FakeAdapter(bars))


def test_run_analysts_keeps_facts_and_respects_selection():
    wf = _workflow()
    out = wf._run_analysts({"stock_code": "000001", "stock_name": "测试股份", "analysis_date": None})
    assert set(out) == {"technical_report", "fundamental_report", "sentiment_report"}  # 修好前会多出 news_report
    truth = at.get_technical_indicators(FakeAdapter(), "000001")
    assert out["technical_report"]["facts"]["dif"] == pytest.approx(truth["indicators"]["macd"]["dif"])
    assert out["fundamental_report"]["facts"]["roe"] == 23.57


def test_analyze_called_with_keyword_args():
    wf = _workflow()
    with patch.object(wf.analyst_team, "analyze", return_value={}) as spy:
        wf._run_analysts({"stock_code": "000001", "stock_name": "测试股份", "analysis_date": "2026-11-24"})
        spy.assert_called_once_with("000001", stock_name="测试股份",
                                    selected_analysts=["technical", "fundamental", "sentiment"],
                                    analysis_date="2026-11-24")


def test_facts_survive_failed_analyst():
    wf = _workflow(bars=5)   # 数据不足，不崩溃
    out = wf._run_analysts({"stock_code": "000001", "stock_name": "测试股份", "analysis_date": None})
    for report in out.values():
        assert isinstance(report.get("facts", {}), dict)


def test_downstream_debate_prompt_carries_true_macd():
    wf = _workflow()
    state = {"stock_code": "000001", "stock_name": "测试股份", "debate_state": {}}
    state.update(wf._run_analysts(state))
    assert state["technical_report"]["content"] == SWAPPED      # 模型确实写反了
    wf.bull_researcher.execute(state)
    assert "| DIF |" in wf.bull_researcher.llm.prompts[-1] and "唯一真相源" in wf.bull_researcher.llm.prompts[-1]


def test_final_report_shows_snapshot():
    tool = MultiAgentAnalyzeTool(CapturingLLM(), FakeAdapter())
    result = {"stock_code": "000001", "technical_report": {"content": "c", "facts": facts.extract_technical_facts(TECH)}}
    assert "| DIF | -71.9912 |" in tool._format_result(result, 1.0)
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 新增 5 个 FAIL（`set(out)` 含 `news_report`；`facts` 键缺失；`assert_called_once_with` 不匹配；最终报告无快照）

- [x] **Step 3: 实现**

- `workflow.py:274` 改为 `self.analyst_team.analyze(stock_code, stock_name=state.get("stock_name", ""), selected_analysts=selected, analysis_date=state.get("analysis_date"))`。
- `workflow.py:288` 改为 `output[state_key] = {"content": result.content, "facts": dict(result.metadata.get("facts") or {})}`。
- `multi_agent_analyze_tool._format_result`：在"分析师观点汇总"之后、"投资计划"之前，`block = facts_block(result)`，非空则原样输出（标题已含在块内）。

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_facts.py -q --no-header`
Expected: 24 passed

- [x] **Step 5: 全量回归**

Run: 6 个 verify 脚本 + pytest 基线命令。
Expected: verify 脚本各数字不变；pytest `failed ≤ 14 且 errors ≤ 12`，passed 增加且至少为 `89 + 24`。

- [x] **Step 6: 真实数据验收（不调 LLM）**

Run:
```bash
$PY -c "
from src.data.unified_data_source import UnifiedDataSource
from src.agents.analysts.technical_analyst import TechnicalAnalyst
from tests.fakes import CapturingLLM
c = CapturingLLM()
r = TechnicalAnalyst('t', c, UnifiedDataSource()).execute({'stock_code': '300308'})
print(c.prompts[0][-900:])
"
```
Expected: 表格中出现 `MA60` 行为 `693.60`、`DIF` 行以 `-71.99` 开头、`DEA` 以 `-76.42` 开头、`MACD柱` 以 `8.86` 开头、`MACD信号` 为 `多头运行`；全文无 `nan`。（基准来自 spec 文档第五节，2026-11-24 收盘；若数据库已更新，以 `get_technical_indicators` 的输出自比对。）

- [x] **Step 7: 提交**

Commit: `git add src/orchestrator/workflow.py src/conversation/tools/multi_agent_analyze_tool.py src/agents/utils/reports.py tests/test_facts.py && git commit -m "fix: 编排层保留分析师 facts，修正 AnalystTeam.analyze 传参，最终报告展示确定性快照"`

---

## 后续（本计划不做，完成后决定）

- **真实 LLM 复现**：按 spec 第五节跑 2–3 次"深度分析 300308"（每次约 3.5 分钟）。若辩论/决策文本里仍出现与快照不一致的数值，再单独立项做方案 1 的输出校验器；若没有，就不做。
- **上市不足 60 个交易日的股票**：本计划让 MA60、长期趋势正确显示为 `数据不足/unknown`，但 MACD 的 EMA 在这种情况下数值上存在、实际上未收敛，信号仍会给出方向。facts 里已带 `K线条数` 供判断；是否在条数不足时把 MACD 信号也置为 `数据不足`、阈值取多少，与 3.5（窗口语义）一并决定。
- 流式路径的辩论 `history` 从不累加、量化风险指标只在阻塞路径计算——与 3.1 无关，但会让流式报告缺内容，建议下一个计划处理。


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
