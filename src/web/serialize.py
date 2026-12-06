# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""工具输出 → 严格 JSON

浏览器 `JSON.parse` 遇到 `NaN` / `Infinity` 直接抛错，整块结果区会白屏且没有任何提示。
工具输出里带着 pandas / numpy（NaN、np.int64、Timestamp）和 `AnalysisContext`，
因此在写进响应体之前一律经过这里的转换。

数值口径不在这里决定：指标表的 `value` 来自 `facts.fact_rows`，与 CLI 的
`render_facts` 逐字相同。
"""

import math
import re
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Dict, List

import numpy as np
import pandas as pd

from src.agents.utils.facts import fact_rows, merge_facts
from src.agents.utils.reports import _FACTS_ORDER, _REPORT_KEYS, _report_content

if TYPE_CHECKING:  # 只用于类型标注：真导入会把整个 tools 包（含配置加载）拉起来
    from src.conversation.tools.base import ToolResult

ACTION_LABELS = {
    "strong_buy": "强烈买入",
    "buy": "买入",
    "hold": "持有",
    "sell": "卖出",
    "strong_sell": "强烈卖出",
}

_KLINE_COLUMNS = ("open", "high", "low", "close", "volume", "pct_change")

_ROUND_MARKER = re.compile(r"\[Round\s+(\d+)\]", re.IGNORECASE)
_SPEAKER_PREFIX = re.compile(r"^[A-Za-z][A-Za-z .]*?Analyst:\s*")


def to_jsonable(value: Any) -> Any:
    """递归转成 `json.dumps` 能严格输出的结构

    - pandas DataFrame → `{"columns": [...], "rows": [[...], ...]}`
    - date / datetime / Timestamp → ISO 字符串
    - numpy 标量 → Python 标量
    - 带 `to_dict()` 的对象 → 递归其返回值
    - NaN / ±Inf → None
    """
    if value is None:
        return None
    if value is pd.NA or value is pd.NaT:  # 可空 dtype 的缺失值 / 空时间戳
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, np.generic):
        item = value.item()
        # np.longdouble / np.clongdouble 的 item() 仍返回 numpy 标量，直接递归会死循环
        if isinstance(item, np.generic):
            return str(item) if np.iscomplexobj(item) else to_jsonable(float(item))
        return to_jsonable(item)
    if isinstance(value, pd.DataFrame):
        return {
            "columns": [str(column) for column in value.columns],
            "rows": [[to_jsonable(cell) for cell in row] for row in value.itertuples(index=False, name=None)],
        }
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return to_jsonable(to_dict())
    return value


def _clean_speech(text: str) -> str:
    body = text.strip()
    return _SPEAKER_PREFIX.sub("", body, count=1).strip()


def split_rounds(history: str) -> List[Dict[str, Any]]:
    """按 `[Round n]` 切分发言历史，去掉 `Bull Analyst: ` 之类的前缀

    没有轮次标记的整段视为第 1 轮；空串返回空列表。
    """
    text = str(history or "")
    if not text.strip():
        return []

    matches = list(_ROUND_MARKER.finditer(text))
    if not matches:
        body = _clean_speech(text)
        return [{"round": 1, "text": body}] if body else []

    rounds: List[Dict[str, Any]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = _clean_speech(text[match.end():end])
        if body:
            rounds.append({"round": int(match.group(1)), "text": body})
    return rounds


def kline_payload(df: pd.DataFrame, code: str, name: str, bars: int = 250) -> Dict[str, Any]:
    """K 线序列：按日期升序，取末 `bars` 根"""
    result: Dict[str, Any] = {"code": code, "name": name, "bars": []}
    if not isinstance(df, pd.DataFrame) or df.empty or "date" not in df.columns:
        return result

    frame = df.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values("date").tail(max(int(bars), 0))

    items = []
    for _, row in frame.iterrows():
        item: Dict[str, Any] = {"date": row["date"].strftime("%Y-%m-%d")}
        for column in _KLINE_COLUMNS:
            item[column] = to_jsonable(row[column]) if column in frame.columns else None
        items.append(item)

    result["bars"] = items
    return result


def _as_list(value: Any) -> List[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _report_facts(report: Any) -> Dict[str, Any]:
    return report.get("facts") if isinstance(report, dict) else None


def deep_result_payload(state: Dict[str, Any], text: str = "") -> Dict[str, Any]:
    """多智能体深度分析的状态 → 界面所需的结构化结果"""
    state = state or {}
    debate = state.get("debate_state") or {}
    risk = state.get("risk_state") or {}

    merged_facts = merge_facts(*[_report_facts(state.get(key)) for key in _FACTS_ORDER])

    analysts = []
    for key, title in _REPORT_KEYS:
        report = state.get(key)
        if not report:
            continue
        facts = _report_facts(report) or {}
        analysts.append({
            "key": key,
            "title": title,
            "content": _report_content(report),
            "warnings": _as_list(report.get("warnings") if isinstance(report, dict) else None),
            "facts": fact_rows(facts),
        })

    news_report = state.get("news_report")
    news_report = news_report if isinstance(news_report, dict) else {}

    bull = split_rounds(debate.get("bull_history", ""))
    bear = split_rounds(debate.get("bear_history", ""))
    aggressive = split_rounds(risk.get("aggressive_history", ""))
    conservative = split_rounds(risk.get("conservative_history", ""))
    neutral = split_rounds(risk.get("neutral_history", ""))

    action = state.get("final_action")
    payload = {
        "kind": "deep",
        "stock": {"code": state.get("stock_code", ""), "name": state.get("stock_name", "")},
        "analysis_date": state.get("analysis_date"),
        "rating": {
            "label": state.get("final_rating"),
            "action": ACTION_LABELS.get(action, action) if action else None,
            "confidence": state.get("confidence"),
        },
        "facts": fact_rows(merged_facts),
        "events": {
            "events": _as_list(news_report.get("events")),
            "risk_factors": _as_list(news_report.get("risk_factors")),
            "catalysts": _as_list(news_report.get("catalysts")),
        },
        "analysts": analysts,
        "debate": {
            "rounds": max(len(bull), len(bear)),
            "bull": bull,
            "bear": bear,
            "judge_decision": debate.get("judge_decision"),
            "investment_plan": debate.get("investment_plan") or state.get("investment_plan"),
            "decision": debate.get("decision"),
            "confidence": debate.get("confidence"),
        },
        "trader": {"plan": state.get("trade_decision")},
        "risk": {
            "rating": risk.get("rating"),
            "rounds": max(len(aggressive), len(conservative), len(neutral)),
            "aggressive": aggressive,
            "conservative": conservative,
            "neutral": neutral,
            "judge_decision": risk.get("judge_decision"),
        },
        "final": {"decision": state.get("final_decision")},
        "quantitative_risk_metrics": state.get("quantitative_risk_metrics"),
        "text": text,
    }
    return to_jsonable(payload)


def _screen_payload(data: Any) -> Dict[str, Any]:
    if isinstance(data, pd.DataFrame):
        return {
            "kind": "screen",
            "columns": [str(column) for column in data.columns],
            "rows": [[to_jsonable(cell) for cell in row] for row in data.itertuples(index=False, name=None)],
            "count": len(data),
        }
    if isinstance(data, dict):
        rows = to_jsonable(data.get("rows") or data.get("data") or [])
        count = data.get("count")
        if count is None:
            count = len(rows) if isinstance(rows, list) else 0
        return {
            "kind": "screen",
            "columns": to_jsonable(data.get("columns") or []),
            "rows": rows,
            "count": int(count),
        }
    return {"kind": "screen", "columns": [], "rows": [], "count": 0}


def _standard_payload(data: Any) -> Dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    context = data.get("context")
    scores = getattr(context, "scores", None) if context is not None else None
    context_dict = context.to_dict() if hasattr(context, "to_dict") else None
    return {
        "kind": "standard",
        "stock": {"code": data.get("code"), "name": data.get("name")},
        "depth": data.get("depth"),
        "interpretation": data.get("interpretation"),
        "advice": data.get("advice"),
        "scores": to_jsonable(scores) if scores else None,
        "context": context_dict,
    }


def tool_result_payload(tool_name: str, result: "ToolResult") -> Dict[str, Any]:
    """工具结果 → 界面 payload：公共键 + 按工具类型并入的专属结构"""
    payload: Dict[str, Any] = {
        "success": result.success,
        "message": result.message,
        "text": result.display_text,
        "tool": tool_name,
    }

    if tool_name == "multi_agent_analyze":
        payload.update(deep_result_payload(result.data, result.display_text))
    elif tool_name == "analyze_stock":
        payload.update(_standard_payload(result.data))
    elif tool_name == "screen_stocks":
        payload.update(_screen_payload(result.data))
    else:
        payload.update({"kind": "generic", "raw": result.data})

    return to_jsonable(payload)
