# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Web 序列化层契约测试（Task 2）

保障两件事：
1. 浏览器 JSON.parse 不会遇到 NaN / Infinity / numpy 标量
2. 界面上表格单元格与 CLI 的 render_facts 逐字相同
"""

import json

import numpy as np
import pandas as pd

from src.agents.utils.facts import fact_rows, render_facts
from src.conversation.tools.base import ToolResult
from src.web.serialize import (
    deep_result_payload,
    kline_payload,
    split_rounds,
    to_jsonable,
    tool_result_payload,
)


def test_to_jsonable_is_strict_json():
    raw = {"a": float("nan"), "b": float("inf"), "c": np.float32(1.5),
           "d": pd.DataFrame({"x": [1.0, None]}), "e": pd.Timestamp("2026-11-27"), "f": {"g": np.int64(3)}}
    text = json.dumps(to_jsonable(raw), ensure_ascii=False)
    assert "NaN" not in text and "Infinity" not in text
    data = json.loads(text)
    assert data["a"] is None and data["b"] is None and data["c"] == 1.5
    assert data["d"] == {"columns": ["x"], "rows": [[1.0], [None]]}
    assert data["e"] == "2026-11-27T00:00:00" and data["f"] == {"g": 3}


def test_fact_rows_match_render_facts_cells():
    facts = {"close": 1538.0, "pe": None, "trend_short": "上升", "bogus": 1}
    rows = fact_rows(facts)
    # 行序即 facts._LABELS 的顺序（趋势/价位 在 估值与财务 之前），
    # 与 render_facts 共用同一顺序，界面的指标表不会和 CLI 报告错位
    assert [r["key"] for r in rows] == ["close", "trend_short", "pe"]
    assert rows[0] == {"key": "close", "label": "收盘价", "value": "1538.00", "raw": 1538.0, "missing": False}
    assert rows[2]["value"] == "数据不足" and rows[2]["missing"] is True and rows[2]["raw"] is None
    cells = [line.split("|")[2].strip() for line in render_facts(facts).splitlines()[2:]]
    assert cells == [r["value"] for r in rows]


def test_split_rounds():
    history = "\n[Round 1]\nBull Analyst: 甲\n\n[Round 2]\nBull Analyst: 乙\n"
    assert split_rounds(history) == [{"round": 1, "text": "甲"}, {"round": 2, "text": "乙"}]
    assert split_rounds("") == []
    assert split_rounds("没有标记") == [{"round": 1, "text": "没有标记"}]


def test_deep_result_payload_shape():
    state = {
        "stock_code": "600519", "stock_name": "贵州茅台", "analysis_date": "2026-11-27",
        "technical_report": {"content": "技术正文", "facts": {"close": 10.0}},
        "debate_state": {"bull_history": "\n[Round 1]\nBull Analyst: 多\n",
                         "bear_history": "\n[Round 1]\nBear Analyst: 空\n",
                         "judge_decision": "持有", "investment_plan": "计划",
                         "round_count": 2, "decision": "hold", "confidence": 0.6},
        "risk_state": {"aggressive_history": "\n[Round 1]\nAggressive Analyst: 进\n",
                       "conservative_history": "", "neutral_history": "",
                       "judge_decision": "稳", "rating": "持有", "round_count": 3},
        "trade_decision": "交易计划", "final_decision": "决策",
        "final_rating": "增持", "final_action": "buy", "confidence": 0.72,
    }
    p = deep_result_payload(state, text="原文")
    assert p["kind"] == "deep" and p["stock"] == {"code": "600519", "name": "贵州茅台"}
    assert p["rating"] == {"label": "增持", "action": "买入", "confidence": 0.72}
    assert p["debate"]["bull"] == [{"round": 1, "text": "多"}] and p["debate"]["rounds"] == 1
    assert p["analysts"][0]["title"] == "技术分析" and p["analysts"][0]["facts"][0]["value"] == "10.00"
    assert p["final"] == {"decision": "决策"} and p["text"] == "原文"
    assert p["risk"]["aggressive"] == [{"round": 1, "text": "进"}] and p["risk"]["rating"] == "持有"


def test_tool_result_payload_dispatch():
    screen = pd.DataFrame({"code": ["000001"], "name": ["平安银行"], "close": [11.86]})
    p = tool_result_payload("screen_stocks", ToolResult(success=True, data=screen, display_text="T"))
    assert p["kind"] == "screen" and p["columns"] == ["code", "name", "close"]
    assert p["rows"] == [["000001", "平安银行", 11.86]] and p["text"] == "T"
    p = tool_result_payload("get_market_overview", ToolResult(success=True, data={"statistics": {"up_count": 1}}))
    assert p["kind"] == "generic" and p["raw"] == {"statistics": {"up_count": 1}}
    p = tool_result_payload("analyze_stock", ToolResult(success=False, message="boom"))
    assert p["success"] is False and p["message"] == "boom"


def test_kline_payload_sorts_and_caps():
    df = pd.DataFrame({"date": pd.to_datetime(["2026-11-27", "2026-11-25", "2026-11-26"]),
                       "open": [1, 2, 3], "high": [2, 3, 4], "low": [0.5, 1.5, 2.5],
                       "close": [1.5, 2.5, 3.5], "volume": [10, 20, 30], "pct_change": [1.0, 2.0, 3.0]})
    p = kline_payload(df, "000001", "平安银行", bars=2)
    assert [b["date"] for b in p["bars"]] == ["2026-11-26", "2026-11-27"]
    assert p["bars"][1]["close"] == 1.5 and p["name"] == "平安银行"
