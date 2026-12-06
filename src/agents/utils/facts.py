# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""确定性指标 facts：提取、合并、渲染

facts 是"程序算出来的数字"的唯一通道。分析师 prompt、下游 agent 的 prompt、
最终报告都从同一份 dict 经 :func:`render_facts` 渲染，保证三处逐字一致；
LLM 的自由文本只负责解读，数字不进它的输出契约。
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from src.agents.utils.analyst_tools import to_float

NA = "数据不足"

# 键 → (中文名, 格式)。dict 顺序即渲染顺序。
_LABELS: Dict[str, Tuple[str, str]] = {
    # 行情
    "close": ("收盘价", "f2"),
    "bars": ("K线条数", "int"),
    "pct_change": ("涨跌幅", "pct"),
    # 均线
    "ma5": ("MA5", "f2"),
    "ma10": ("MA10", "f2"),
    "ma20": ("MA20", "f2"),
    "ma60": ("MA60", "f2"),
    # MACD
    "dif": ("DIF", "f4"),
    "dea": ("DEA", "f4"),
    "macd_hist": ("MACD柱", "f4"),
    "macd_signal": ("MACD信号", "str"),
    # KDJ / RSI
    "k": ("K", "f2"),
    "d": ("D", "f2"),
    "j": ("J", "f2"),
    "kdj_status": ("KDJ状态", "str"),
    "rsi": ("RSI", "f2"),
    "rsi_status": ("RSI状态", "str"),
    # 布林带
    "boll_upper": ("布林上轨", "f2"),
    "boll_mid": ("布林中轨", "f2"),
    "boll_lower": ("布林下轨", "f2"),
    "boll_position": ("布林位置", "str"),
    # 趋势 / 价位
    "trend_short": ("短期趋势", "str"),
    "trend_medium": ("中期趋势", "str"),
    "trend_long": ("长期趋势", "str"),
    "trend_strength": ("趋势强度(0-100)", "int"),
    "support": ("支撑位", "f2"),
    "resistance": ("压力位", "f2"),
    # 量价
    "vwap": ("VWAP", "f2"),
    "vwap_window_days": ("VWAP计算窗口(自然日)", "int"),
    "vwap_position": ("价格相对VWAP", "str"),
    "obv_trend": ("OBV趋势", "str"),
    "volume_trend": ("成交量趋势", "str"),
    "volume_price_relation": ("量价关系", "str"),
    "money_flow_status": ("资金流向", "str"),
    # 估值与财务
    "pe": ("PE", "f2"),
    "pb": ("PB", "f2"),
    "evaluation": ("估值评估", "str"),
    "roe": ("ROE", "pct"),
    "net_margin": ("净利率", "pct"),
    "revenue_growth": ("营收增速", "pct"),
    "profit_growth": ("利润增速", "pct"),
    "debt_ratio": ("资产负债率", "pct"),
    "report_date": ("财报报告期", "date"),
    # 新闻面（新闻/行业/公告/研报四源）
    "news_count": ("近期新闻条数", "int"),
    "news_earliest": ("最早新闻日期", "date"),
    "news_latest": ("最新新闻日期", "date"),
    "news_undated_count": ("日期未知新闻数", "int"),
    "industry_news_count": ("行业动态条数", "int"),
    "notice_total": ("近30天公告数", "int"),
    "notice_high_count": ("重要公告数", "int"),
    "notice_low_count": ("常规公告数", "int"),
    "report_count": ("近90天研报篇数", "int"),
    "report_rating_distribution": ("研报评级分布", "str"),
    "consensus_eps": ("一致预期EPS(元)", "f2"),
    "consensus_eps_year": ("EPS预测年份", "str"),
    "attention_trend": ("机构关注度趋势", "str"),
    "data_completeness": ("新闻数据完整度(0-3)", "int"),
}

_TREND_MAP = {"up": "上升", "down": "下降", "sideways": "横盘", "unknown": "未知"}
# volume_trend 用的是另一套枚举（VolumePriceAnalyzer.volume_trend）
_VOLUME_TREND_MAP = {"increasing": "放量", "decreasing": "缩量", "stable": "平稳", "unknown": "未知"}
_VWAP_POSITION_MAP = {"above": "上方", "below": "下方", "near": "附近"}
_MONEY_FLOW_MAP = {"inflow": "流入", "outflow": "流出", "balanced": "平衡"}


def _str(value: Any) -> Optional[str]:
    """非空字符串才保留（空串、None 视为缺失）"""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int(value: Any) -> Optional[int]:
    number = to_float(value)
    return int(number) if number is not None else None


def _date(value: Any) -> Optional[str]:
    return _str(value)[:10] if _str(value) else None


def _mapped(value: Any, mapping: Dict[str, str]) -> Optional[str]:
    text = _str(value)
    if text is None:
        return None
    return mapping.get(text, text)


_DAY_PREFIX = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def to_day(value: Any) -> Optional[str]:
    """取文本开头的 YYYY-MM-DD；取不到（空、"日期未知"、非法格式）返回 None

    `publish_time` 形如 "2026-11-22 10:10"，`date` 形如 "2026-11-22"，
    两种都能直接用。
    """
    match = _DAY_PREFIX.match(str(value or ""))
    return match.group(1) if match else None


def extract_technical_facts(tech_data: Dict[str, Any]) -> Dict[str, Any]:
    """从 get_technical_indicators 的返回值提取技术面 facts"""
    tech_data = tech_data or {}
    price = tech_data.get("price") or {}
    indicators = tech_data.get("indicators") or {}
    ma = indicators.get("ma") or {}
    macd = indicators.get("macd") or {}
    kdj = indicators.get("kdj") or {}
    rsi = indicators.get("rsi") or {}
    boll = indicators.get("boll") or {}
    trend = tech_data.get("trend") or {}
    levels = tech_data.get("levels") or {}

    return {
        "close": to_float(price.get("close")),
        "bars": _int(tech_data.get("bars")),
        "pct_change": to_float(price.get("pct_change")),
        "ma5": to_float(ma.get("ma5")),
        "ma10": to_float(ma.get("ma10")),
        "ma20": to_float(ma.get("ma20")),
        "ma60": to_float(ma.get("ma60")),
        "dif": to_float(macd.get("dif")),
        "dea": to_float(macd.get("dea")),
        "macd_hist": to_float(macd.get("macd")),
        "macd_signal": _str(macd.get("signal")),
        "k": to_float(kdj.get("k")),
        "d": to_float(kdj.get("d")),
        "j": to_float(kdj.get("j")),
        "kdj_status": _str(kdj.get("status")),
        "rsi": to_float(rsi.get("value")),
        "rsi_status": _str(rsi.get("status")),
        "boll_upper": to_float(boll.get("upper")),
        "boll_mid": to_float(boll.get("mid")),
        "boll_lower": to_float(boll.get("lower")),
        "boll_position": _str(boll.get("position")),
        "trend_short": _mapped(trend.get("short"), _TREND_MAP),
        "trend_medium": _mapped(trend.get("medium"), _TREND_MAP),
        "trend_long": _mapped(trend.get("long"), _TREND_MAP),
        "trend_strength": _int(trend.get("strength")),
        "support": to_float(levels.get("support")),
        "resistance": to_float(levels.get("resistance")),
    }


def extract_flow_facts(money_flow_data: Dict[str, Any]) -> Dict[str, Any]:
    """从 get_money_flow_data 的返回值提取量价 facts"""
    data = money_flow_data or {}
    money_flow = data.get("money_flow") or {}

    return {
        "vwap": to_float(data.get("vwap")),
        "vwap_window_days": _int(data.get("vwap_window_days")),
        "vwap_position": _mapped(data.get("vwap_position"), _VWAP_POSITION_MAP),
        "obv_trend": _mapped(data.get("obv_trend"), _TREND_MAP),
        "volume_trend": _mapped(data.get("volume_trend"), _VOLUME_TREND_MAP),
        "volume_price_relation": _mapped(data.get("volume_price_relation"), _TREND_MAP),
        "money_flow_status": _mapped(money_flow.get("status"), _MONEY_FLOW_MAP),
    }


def extract_fundamental_facts(fund_data: Dict[str, Any]) -> Dict[str, Any]:
    """从 get_fundamental_data 的返回值提取估值/财务 facts"""
    data = fund_data or {}
    financial = data.get("financial") or {}

    return {
        "pe": to_float(data.get("pe")),
        "pb": to_float(data.get("pb")),
        "evaluation": _str(data.get("evaluation")),
        "roe": to_float(financial.get("roe")),
        "net_margin": to_float(financial.get("net_margin")),
        "revenue_growth": to_float(financial.get("revenue_growth")),
        "profit_growth": to_float(financial.get("profit_growth")),
        "debt_ratio": to_float(financial.get("debt_ratio")),
        "report_date": _date(financial.get("report_date")),
    }


def _rating_distribution(distribution: Dict[str, Any]) -> Optional[str]:
    """评级分布拼成一行（值来自 pandas value_counts，可能是 numpy.int64）

    用「、」分隔：单元格里出现 `|` 会把 Markdown 表格撑开。
    """
    if not distribution:
        return None
    parts = []
    for label, count in distribution.items():
        number = _int(count)
        if number is not None:
            parts.append(f"{label}{number}")
    return "、".join(parts) or None


def extract_news_facts(multi_data: Dict[str, Any]) -> Dict[str, Any]:
    """从 get_multi_source_news_data 的返回值提取新闻面 facts

    源失败时该源全部键为 None（渲染成「数据不足」）；源成功而数量为 0 时保留 0。
    """
    data = multi_data or {}
    news = data.get("news") or {}
    industry = data.get("industry") or {}
    notices = data.get("notices") or {}
    reports = data.get("reports") or {}

    news_ok = bool(news.get("success"))
    items = news.get("news") or []
    days = [day for day in (to_day(item.get("publish_time")) for item in items if isinstance(item, dict)) if day]
    news_count = _int(news.get("news_count"))
    if news_count is None:
        news_count = len(items)

    industry_ok = bool(industry.get("success"))
    notices_ok = bool(notices.get("success"))
    reports_ok = bool(reports.get("success"))

    return {
        "news_count": news_count if news_ok else None,
        "news_earliest": min(days) if news_ok and days else None,
        "news_latest": max(days) if news_ok and days else None,
        "news_undated_count": (news_count - len(days)) if news_ok else None,
        "industry_news_count": _int(industry.get("news_count")) if industry_ok else None,
        "notice_total": _int(notices.get("total")) if notices_ok else None,
        "notice_high_count": len(notices.get("high_priority") or []) if notices_ok else None,
        "notice_low_count": _int(notices.get("low_count")) if notices_ok else None,
        "report_count": _int(reports.get("count")) if reports_ok else None,
        "report_rating_distribution": _rating_distribution(reports.get("rating_distribution") or {}) if reports_ok else None,
        "consensus_eps": to_float(reports.get("consensus_eps")) if reports_ok else None,
        "consensus_eps_year": _str(reports.get("consensus_eps_year")) if reports_ok else None,
        "attention_trend": _str(reports.get("attention_trend")) if reports_ok else None,
        "data_completeness": _int(data.get("data_completeness")),
    }


def merge_facts(*fact_dicts: Dict[str, Any]) -> Dict[str, Any]:
    """按顺序合并，后面的覆盖前面的同名键"""
    merged: Dict[str, Any] = {}
    for fact_dict in fact_dicts:
        if fact_dict:
            merged.update(fact_dict)
    return merged


def _format(value: Any, fmt: str) -> str:
    if fmt == "str":
        return _str(value) or NA
    if fmt == "date":
        return _date(value) or NA
    if fmt == "int":
        number = _int(value)
        return str(number) if number is not None else NA

    number = to_float(value)
    if number is None:
        return NA
    if fmt == "pct":
        return f"{number:.2f}%"
    if fmt == "f4":
        return f"{number:.4f}"
    return f"{number:.2f}"


def _raw(value: Any, fmt: str) -> Optional[float]:
    """数值型的原始值（供界面画图 / 排序）；文本、日期型没有数值语义，返回 None"""
    if fmt in ("str", "date"):
        return None
    return to_float(value)


def fact_rows(facts: Dict[str, Any]) -> List[Dict[str, Any]]:
    """把 facts 拆成表格行；`value` 与 :func:`render_facts` 的单元格逐字相同

    只输出 `_LABELS` 里存在的键，顺序同 `_LABELS`。界面的指标表直接遍历这里，
    避免前端另写一套格式化逻辑而与 CLI 报告出现数值差异。
    """
    rows: List[Dict[str, Any]] = []
    for key, (label, fmt) in _LABELS.items():
        if key not in facts:
            continue
        value = _format(facts[key], fmt)
        rows.append({
            "key": key,
            "label": label,
            "value": value,
            "raw": _raw(facts[key], fmt),
            "missing": value == NA,
        })
    return rows


def render_facts(facts: Dict[str, Any]) -> str:
    """渲染成 Markdown 表；没有可渲染的键时返回空串"""
    if not facts:
        return ""

    rows = [f"| {row['label']} | {row['value']} |" for row in fact_rows(facts)]
    if not rows:
        return ""
    return "\n".join(["| 指标 | 数值 |", "|------|-----:|"] + rows)
