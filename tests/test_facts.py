# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""确定性指标 facts 契约测试（问题 3.1）

覆盖三件事：
1. 指标提取与信号判断在缺数据（NaN / 列缺失 / 历史过短）时不给误导性结论
2. facts 的提取、合并、渲染口径
3. facts 从分析师 → 编排层 → 全部下游 agent → 最终报告的传递链路
"""

import json

import pandas as pd
import pytest

from src.agents.utils import analyst_tools as at
from src.agents.utils import facts
from tests.fakes import FakeAdapter

TECH = {
    "price": {"close": 417.0, "pct_change": -0.05},
    "indicators": {
        "ma": {"ma5": 406.42, "ma10": 435.12, "ma20": 477.52, "ma60": None},
        "macd": {"dif": -71.9912, "dea": -76.42, "macd": 8.86, "signal": "多头运行"},
    },
    "trend": {"short": "up", "medium": "down", "long": "down", "strength": 20},
    "levels": {"support": 336.16, "resistance": None},
}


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
    assert at._get_macd_signal(
        pd.Series({"DIF": 1.0, "DEA": 0.9}), pd.Series({"DIF": 0.8, "DEA": 0.9})
    ) == "金叉"
    assert at._get_macd_signal(
        pd.Series({"DIF": 1.0, "DEA": 0.9}), pd.Series({"DIF": 1.1, "DEA": 0.9})
    ) == "多头运行"


def test_rsi_kdj_status_on_nan_is_insufficient():
    assert at._get_rsi_status(float("nan")) == "数据不足"
    assert at._get_kdj_status(pd.Series({"K": float("nan"), "J": float("nan")})) == "数据不足"


def test_short_history_has_no_nan_in_result():
    df = pd.DataFrame({
        "open": [10.0] * 30,
        "high": [10.5] * 30,
        "low": [9.5] * 30,
        "close": [10.0 + 0.1 * i for i in range(30)],
        "volume": [1000.0] * 30,
        "amount": [10000.0] * 30,
    })
    result = at.get_technical_indicators(_Adapter(df), "000001")
    assert result["success"] is True
    assert result["indicators"]["ma"]["ma60"] is None
    assert result["bars"] == 30
    text = json.dumps(result, ensure_ascii=False, default=str)
    assert "NaN" not in text and "nan" not in text
    assert result["trend"]["long"] == "unknown"   # 现状：MA60 为 NaN 时被判成 sideways


class _Adapter:
    """只实现 get_stock_daily 的最小 adapter"""

    def __init__(self, df):
        self.df = df

    def get_stock_daily(self, code, start_date=None, end_date=None):
        return self.df


# ==================== Task 2: facts 提取与渲染 ====================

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


# ==================== Task 3: 分析师接入 facts ====================

from src.agents.analysts.technical_analyst import TechnicalAnalyst
from src.agents.analysts.sentiment_analyst import SentimentAnalyst
from src.agents.analysts.fundamental_analyst import FundamentalAnalyst
from tests.fakes import CapturingLLM

SWAPPED = "DIF -44.64 < DEA -40.04，空头；VWAP 482.56，跌破；隐含 ROE 约 27%"


def _facts_case(agent_cls):
    """喂一个故意把数值写反的 LLM，断言它拿到的 prompt 与留下的 facts 都是真值"""
    llm, adapter = CapturingLLM(SWAPPED), FakeAdapter()
    result = agent_cls("x", llm, adapter).execute({"stock_code": "000001"})
    rendered = facts.render_facts(result.metadata["facts"])
    assert rendered and rendered in llm.prompts[0]  # prompt 与 facts 逐字相同
    assert "nan" not in llm.prompts[0].lower()
    assert result.content == SWAPPED               # 自由文本里模型爱怎么写怎么写
    return result


def test_technical_analyst_prompt_and_facts_use_same_rendering():
    result = _facts_case(TechnicalAnalyst)
    truth = at.get_technical_indicators(FakeAdapter(), "000001")
    assert result.metadata["facts"]["dif"] == pytest.approx(truth["indicators"]["macd"]["dif"])


def test_sentiment_analyst_facts_have_chinese_vwap_position():
    result = _facts_case(SentimentAnalyst)
    assert result.metadata["facts"]["vwap_position"] in ("上方", "下方", "附近")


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


def test_trend_description_is_chinese():
    llm = CapturingLLM()
    TechnicalAnalyst("x", llm, FakeAdapter()).execute({"stock_code": "000001"})
    assert "短期上升" in llm.prompts[0] or "短期下降" in llm.prompts[0]


# ==================== Task 4: 下游 agent 统一看到事实块 ====================

from src.agents.utils.reports import format_analyst_reports
from src.agents.researchers import BullResearcher, BearResearcher, ResearchManager
from src.agents.trader.trader import Trader
from src.agents.portfolio.portfolio_manager import PortfolioManager
from src.agents.risk import AggressiveAnalyst, ConservativeAnalyst, NeutralAnalyst, RiskManager

DOWNSTREAM = [
    BullResearcher, BearResearcher, ResearchManager,
    Trader, PortfolioManager,
    AggressiveAnalyst, ConservativeAnalyst, NeutralAnalyst, RiskManager,
]


def test_reports_without_facts_unchanged():
    assert format_analyst_reports({"technical_report": {"content": "技术分析"}}) == \
        "### 技术分析\n技术分析"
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


# ==================== Task 5: 编排层保留 facts ====================

from unittest.mock import patch

from src.orchestrator.workflow import AnalysisWorkflow
from src.orchestrator.states import WorkflowConfig
from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool

SELECTED = ["technical", "fundamental", "sentiment"]


def _workflow(bars=300, llm=None):
    cfg = WorkflowConfig(
        max_debate_rounds=1,
        max_risk_rounds=1,
        enable_memory=False,
        enable_reflection=False,
        selected_analysts=SELECTED,
    )
    return AnalysisWorkflow(llm_client=llm or CapturingLLM(SWAPPED), config=cfg, adapter=FakeAdapter(bars))


def test_run_analysts_keeps_facts_and_respects_selection():
    wf = _workflow()
    out = wf._run_analysts({"stock_code": "000001", "stock_name": "测试股份", "analysis_date": None})
    # 修好前：selected 被当成 stock_name 传进去，四个分析师全跑
    assert set(out) == {"technical_report", "fundamental_report", "sentiment_report"}
    truth = at.get_technical_indicators(FakeAdapter(), "000001")
    assert out["technical_report"]["facts"]["dif"] == pytest.approx(truth["indicators"]["macd"]["dif"])
    assert out["fundamental_report"]["facts"]["roe"] == 23.57


def test_analyze_called_with_keyword_args():
    wf = _workflow()
    with patch.object(wf.analyst_team, "analyze", return_value={}) as spy:
        wf._run_analysts({"stock_code": "000001", "stock_name": "测试股份", "analysis_date": "2026-11-24"})
        spy.assert_called_once_with(
            "000001",
            stock_name="测试股份",
            selected_analysts=SELECTED,
            analysis_date="2026-11-24",
        )


def test_facts_survive_failed_analyst():
    wf = _workflow(bars=5)   # 数据不足，也不能崩
    out = wf._run_analysts({"stock_code": "000001", "stock_name": "测试股份", "analysis_date": None})
    for report in out.values():
        assert isinstance(report.get("facts", {}), dict)


def test_downstream_debate_prompt_carries_true_macd():
    wf = _workflow()
    state = {"stock_code": "000001", "stock_name": "测试股份", "debate_state": {}}
    state.update(wf._run_analysts(state))
    assert state["technical_report"]["content"] == SWAPPED      # 模型确实写反了
    wf.bull_researcher.execute(state)
    prompt = wf.bull_researcher.llm.prompts[-1]
    assert "| DIF |" in prompt and "唯一真相源" in prompt


def test_final_report_shows_snapshot():
    tool = MultiAgentAnalyzeTool(CapturingLLM(), FakeAdapter())
    result = {
        "stock_code": "000001",
        "technical_report": {"content": "c", "facts": facts.extract_technical_facts(TECH)},
    }
    assert "| DIF | -71.9912 |" in tool._format_result(result, 1.0)


@pytest.mark.parametrize("raw,zh", [
    ("increasing", "放量"),
    ("decreasing", "缩量"),
    ("stable", "平稳"),
    ("unknown", "未知"),
])
def test_volume_trend_mapping(raw, zh):
    """成交量趋势是另一套枚举（increasing/decreasing/stable），不能漏映射"""
    f = facts.extract_flow_facts({"volume_trend": raw, "money_flow": {}})
    assert f["volume_trend"] == zh
