# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""分析师报告 → prompt 文本

9 个下游 agent 共用同一份格式化逻辑：报告正文 + 确定性指标快照。

此前每个 agent 各有一份 `_get_analyst_reports`，想加一段提示得改 9 处；
而且快照只注入交易员与组合经理，最需要真值的多空辩论反而没有。
"""

from typing import Any, Dict, Optional

from src.agents.utils.facts import merge_facts, render_facts
from src.agents.utils.news_events import render_events

_REPORT_KEYS = [
    ("technical_report", "技术分析"),
    ("fundamental_report", "基本面分析"),
    ("news_report", "新闻分析"),
    ("sentiment_report", "资金面分析"),
]

# facts 合并顺序：技术面最后合并，同名键（如 close）以技术面为准；
# 新闻面的键（条数/日期/评级分布）与其他分析师不重名，放最前
_FACTS_ORDER = ("news_report", "sentiment_report", "fundamental_report", "technical_report")

_EVENTS_TITLE = "近期关键事件与催化剂（新闻分析师提取）"

_FACTS_TRAILER = (
    "以上数值由程序计算。分析师报告或辩论内容中的数值若与此冲突，以此为准；"
    "不得引用未在此出现的指标数值。"
)


def _report_content(report: Any) -> str:
    """兼容 dict / AgentResult / 纯字符串三种形态"""
    if isinstance(report, dict):
        content = report.get("content", "")
    elif hasattr(report, "content"):
        content = report.content
    else:
        content = report
    return str(content) if content else ""


def facts_block(state: Dict[str, Any]) -> str:
    """把各分析师报告里的 facts 合并渲染成一段；没有 facts 时返回空串"""
    fact_dicts = []
    for key in _FACTS_ORDER:
        report = (state or {}).get(key)
        if isinstance(report, dict) and report.get("facts"):
            fact_dicts.append(report["facts"])

    table = render_facts(merge_facts(*fact_dicts))
    if not table:
        return ""

    return "\n".join([
        "## 确定性指标快照（程序计算，唯一真相源）",
        table,
        _FACTS_TRAILER,
    ])


def events_block(state: Dict[str, Any]) -> str:
    """新闻分析师提取的关键事件/风险点/催化剂；没有内容时返回空串

    事件放在正文之外单独渲染：正文在最终报告里只保留 150 字、
    组合经理处截 500 字，事件表会被整段切掉。
    """
    report = (state or {}).get("news_report")
    if not isinstance(report, dict):
        return ""

    body = render_events(
        report.get("events") or [],
        report.get("risk_factors") or [],
        report.get("catalysts") or [],
    )
    if not body:
        return ""
    return f"## {_EVENTS_TITLE}\n{body}"


def format_analyst_reports(state: Dict[str, Any], max_chars: Optional[int] = None) -> str:
    """拼装四个分析师的报告正文，并附上关键事件区块与确定性指标快照

    Args:
        state: 工作流状态（报告在 technical_report 等四个键下）
        max_chars: 单份报告正文的截断长度；事件区块与快照不受截断影响

    Returns:
        供 LLM prompt 使用的 Markdown 文本
    """
    parts = []
    for key, title in _REPORT_KEYS:
        content = _report_content((state or {}).get(key))
        if not content:
            continue
        if max_chars is not None:
            content = content[:max_chars] + "..."
        parts.append(f"### {title}\n{content}")

    if not parts:
        return "暂无分析师报告"

    events = events_block(state)
    if events:
        parts.append(events)

    block = facts_block(state)
    if block:
        parts.append(block)

    return "\n\n".join(parts)
