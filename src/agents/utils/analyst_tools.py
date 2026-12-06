# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# src/agents/utils/analyst_tools.py
"""
分析师工具函数

提供各分析师获取数据的统一接口
"""

from typing import Dict, Any, List, Optional, Tuple, Union
from datetime import datetime, timedelta
import math
import re
import threading
import time

import pandas as pd

from src.utils.logger import get_logger

logger = get_logger(__name__)


def to_float(value: Any) -> Optional[float]:
    """把值转成有限 float；None / NaN / inf / 不可转换一律返回 None

    注意：0 是合法数值（返回 0.0）。不能用 `if value` 判断，
    否则 MACD 柱为 0、涨跌幅为 0 这类真实值会被当成缺失。
    """
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def get_stock_data(
    adapter,
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    look_back_days: int = 120
) -> Dict[str, Any]:
    """
    获取股票历史数据

    Args:
        adapter: 数据适配器
        code: 股票代码
        start_date: 开始日期 (YYYY-MM-DD)
        end_date: 结束日期 (YYYY-MM-DD)
        look_back_days: 如果未指定日期，回看天数

    Returns:
        包含股票数据的字典
    """
    try:
        # 标准化代码
        code = _normalize_code(code)

        # 确定日期范围
        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")
        if start_date is None:
            start_date = (datetime.now() - timedelta(days=look_back_days)).strftime("%Y-%m-%d")

        # 获取数据
        daily_data = adapter.get_stock_daily(code, start_date, end_date)

        if daily_data.empty:
            return {"success": False, "message": f"未找到股票 {code} 的数据"}

        # 获取股票信息
        stock_info = adapter.get_stock_info(code, end_date)

        return {
            "success": True,
            "code": code,
            "name": stock_info.get("name", ""),
            "start_date": start_date,
            "end_date": end_date,
            "data_count": len(daily_data),
            "daily_data": daily_data,
            "stock_info": stock_info,
        }

    except Exception as e:
        logger.error(f"获取股票数据失败: {e}")
        return {"success": False, "message": str(e)}


def get_technical_indicators(
    adapter,
    code: str,
    indicators: Optional[List[str]] = None,
    end_date: Optional[str] = None,
    look_back_days: int = 250
) -> Dict[str, Any]:
    """
    获取技术指标数据

    Args:
        adapter: 数据适配器
        code: 股票代码
        indicators: 指标列表，如 ['MA', 'MACD', 'KDJ', 'RSI', 'BOLL']
        end_date: 结束日期
        look_back_days: 回看**自然日**数。注意这是自然日不是交易日：
            60 自然日只有约 41 个交易日，MA60 会是 NaN，且 MACD 的
            EMA(12/26/9) 远未收敛（实测 DIF 偏差可达 5 个点以上）。
            默认 250 自然日约 170 根K线，与趋势策略的回溯窗口保持一致。

    Returns:
        技术指标数据
    """
    from src.analysis.indicators import TechnicalIndicators

    try:
        code = _normalize_code(code)

        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=look_back_days)).strftime("%Y-%m-%d")

        # 获取日线数据
        daily_data = adapter.get_stock_daily(code, start_date, end_date)

        if daily_data.empty:
            return {"success": False, "message": f"未找到股票 {code} 的数据"}

        # 添加技术指标
        df_with_indicators = TechnicalIndicators.add_all_indicators(daily_data)

        # 默认指标
        if indicators is None:
            indicators = ['MA', 'MACD', 'KDJ', 'RSI', 'BOLL', 'ATR']

        latest = df_with_indicators.iloc[-1]
        prev = df_with_indicators.iloc[-2] if len(df_with_indicators) > 1 else latest

        result = {
            "success": True,
            "code": code,
            "date": end_date,
            "bars": len(df_with_indicators),
            "price": {
                "close": to_float(latest.get("close")),
                "open": to_float(latest.get("open")),
                "high": to_float(latest.get("high")),
                "low": to_float(latest.get("low")),
                "volume": to_float(latest.get("volume")),
                "amount": to_float(latest.get("amount")),
                "pct_change": to_float(latest.get("pct_change")),
            },
            "indicators": {},
        }

        # 提取指标数据
        if 'MA' in indicators:
            result["indicators"]["ma"] = {
                "ma5": to_float(latest.get("MA5")),
                "ma10": to_float(latest.get("MA10")),
                "ma20": to_float(latest.get("MA20")),
                "ma60": to_float(latest.get("MA60")),
            }

        if 'MACD' in indicators:
            result["indicators"]["macd"] = {
                "dif": to_float(latest.get("DIF")),
                "dea": to_float(latest.get("DEA")),
                "macd": to_float(latest.get("MACD")),
                "signal": _get_macd_signal(latest, prev),
            }

        if 'KDJ' in indicators:
            result["indicators"]["kdj"] = {
                "k": to_float(latest.get("K")),
                "d": to_float(latest.get("D")),
                "j": to_float(latest.get("J")),
                "status": _get_kdj_status(latest),
            }

        if 'RSI' in indicators:
            result["indicators"]["rsi"] = {
                "value": to_float(latest.get("RSI")),
                "status": _get_rsi_status(latest.get("RSI")),
            }

        if 'BOLL' in indicators:
            result["indicators"]["boll"] = {
                "upper": to_float(latest.get("BOLL_UPPER")),
                "mid": to_float(latest.get("BOLL_MID")),
                "lower": to_float(latest.get("BOLL_LOWER")),
                "position": _get_boll_position(latest),
            }

        if 'ATR' in indicators:
            result["indicators"]["atr"] = to_float(latest.get("ATR"))

        # 趋势判断
        result["trend"] = _determine_trend(df_with_indicators)

        # 支撑压力位
        result["levels"] = {
            "support": _find_support(df_with_indicators),
            "resistance": _find_resistance(df_with_indicators),
        }

        return result

    except Exception as e:
        logger.error(f"获取技术指标失败: {e}")
        return {"success": False, "message": str(e)}


def get_fundamental_data(
    adapter,
    code: str,
    end_date: Optional[str] = None
) -> Dict[str, Any]:
    """
    获取基本面数据

    Args:
        adapter: 数据适配器
        code: 股票代码
        end_date: 结束日期

    Returns:
        基本面数据
    """
    try:
        code = _normalize_code(code)

        # 获取股票信息
        stock_info = adapter.get_stock_info(code, end_date)

        if not stock_info:
            return {"success": False, "message": f"未找到股票 {code} 的基本面数据"}

        pe = stock_info.get("pe")
        pb = stock_info.get("pb")

        # 估值评估
        evaluation = "未知"
        if pe and pb:
            if pe < 15 and pb < 1.5:
                evaluation = "低估"
            elif pe < 25 and pb < 3:
                evaluation = "合理偏低"
            elif pe > 50 or pb > 6:
                evaluation = "高估"
            elif pe > 35 or pb > 4:
                evaluation = "合理偏高"
            else:
                evaluation = "合理"

        # 财务指标（ROE/净利率/增速等）：adapter 不支持读取失败时留空，
        # 由上层渲染成"数据不足"，绝不允许模型用 PE/PB 反推
        financial: Dict[str, Any] = {}
        getter = getattr(adapter, "get_latest_financial", None)
        if callable(getter):
            try:
                financial = getter(code, end_date) or {}
            except Exception as e:
                logger.warning(f"获取 {code} 财务指标失败: {e}")

        return {
            "success": True,
            "code": code,
            "name": stock_info.get("name", ""),
            "pe": pe,
            "pb": pb,
            "circ_share": stock_info.get("circ_share"),
            "evaluation": evaluation,
            "financial": financial,
        }

    except Exception as e:
        logger.error(f"获取基本面数据失败: {e}")
        return {"success": False, "message": str(e)}


def get_money_flow_data(
    adapter,
    code: str,
    end_date: Optional[str] = None,
    look_back_days: int = 30
) -> Dict[str, Any]:
    """
    获取资金流向数据（A股特色）

    Args:
        adapter: 数据适配器
        code: 股票代码
        end_date: 结束日期
        look_back_days: 回看天数

    Returns:
        资金流向数据
    """
    from src.analysis.volume_price import VolumePriceAnalyzer

    try:
        code = _normalize_code(code)

        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=look_back_days)).strftime("%Y-%m-%d")

        # 获取日线数据
        daily_data = adapter.get_stock_daily(code, start_date, end_date)

        if daily_data.empty:
            return {"success": False, "message": f"未找到股票 {code} 的数据"}

        # 分析量价关系
        analysis = VolumePriceAnalyzer.analyze(daily_data)
        signals = VolumePriceAnalyzer.get_volume_signals(daily_data)

        latest = daily_data.iloc[-1]

        return {
            "success": True,
            "code": code,
            "date": end_date,
            "close": to_float(latest.get("close")),
            "vwap_window_days": look_back_days,
            "volume_trend": analysis.get("volume_trend", "unknown"),
            "volume_ma_ratio": analysis.get("volume_ma_ratio"),
            "obv_trend": analysis.get("obv_trend", "unknown"),
            "vwap": analysis.get("vwap"),
            "vwap_position": analysis.get("vwap_position"),
            "volume_price_relation": analysis.get("volume_price_relation", {}).get("relation", "unknown") if isinstance(analysis.get("volume_price_relation"), dict) else analysis.get("volume_price_relation", "unknown"),
            "money_flow": analysis.get("money_flow", {}),
            "turnover": analysis.get("turnover_analysis", {}),
            "signals": signals,
            "summary": analysis.get("summary", ""),
            "latest_volume": float(latest.get("volume", 0)),
            "latest_amount": float(latest.get("amount", 0)),
            "latest_turnover": float(latest.get("turnover", 0)) if latest.get("turnover") else None,
        }

    except Exception as e:
        logger.error(f"获取资金流向数据失败: {e}")
        return {"success": False, "message": str(e)}


def build_stock_context(code: str, name: str = "") -> str:
    """
    构建股票上下文信息

    Args:
        code: 股票代码
        name: 股票名称

    Returns:
        上下文字符串
    """
    return f"当前分析的股票代码是 {code}" + (f"，股票名称是 {name}" if name else "") + "。请在分析中始终使用这个股票代码。"


# ==================== 辅助函数 ====================

def _normalize_code(code: str) -> str:
    """标准化股票代码"""
    code = str(code).strip().upper()
    for prefix in ["SH", "SZ", "BJ"]:
        if code.startswith(prefix):
            code = code[len(prefix):]
            break
    code = code.split(".")[0]
    if code.isdigit() and len(code) < 6:
        code = code.zfill(6)
    return code


def _get_macd_signal(latest: pd.Series, prev: pd.Series) -> str:
    """获取MACD信号

    返回：金叉/死叉（当日穿越）、多头运行/空头运行（状态）、中性、数据不足。

    DIF/DEA 缺失或非有限时必须返回"数据不足"：此前会落进 else 分支说成
    "空头运行"，等于用缺失数据编出一个看空结论。
    """
    dif = to_float(latest.get("DIF"))
    dea = to_float(latest.get("DEA"))
    if dif is None or dea is None:
        return "数据不足"

    prev_dif = to_float(prev.get("DIF"))
    prev_dea = to_float(prev.get("DEA"))

    if prev_dif is not None and prev_dea is not None:
        if dif > dea and prev_dif <= prev_dea:
            return "金叉"
        if dif < dea and prev_dif >= prev_dea:
            return "死叉"

    if dif > dea:
        return "多头运行"
    if dif < dea:
        return "空头运行"
    return "中性"


def _get_kdj_status(latest: pd.Series) -> str:
    """获取KDJ状态"""
    k = to_float(latest.get("K"))
    j = to_float(latest.get("J"))

    if k is None or j is None:
        return "数据不足"

    if j > 100 or k > 80:
        return "超买"
    elif j < 0 or k < 20:
        return "超卖"
    else:
        return "正常"


def _get_rsi_status(rsi: Optional[float]) -> str:
    """获取RSI状态"""
    rsi = to_float(rsi)
    if rsi is None:
        return "数据不足"
    if rsi > 70:
        return "超买"
    elif rsi < 30:
        return "超卖"
    elif rsi > 50:
        return "偏强"
    else:
        return "偏弱"


def _get_boll_position(latest: pd.Series) -> str:
    """获取布林带位置"""
    close = latest.get("close", 0)
    upper = latest.get("BOLL_UPPER", 0)
    mid = latest.get("BOLL_MID", 0)
    lower = latest.get("BOLL_LOWER", 0)

    if not all([upper, mid, lower, close]):
        return "未知"

    if close >= upper:
        return "上轨上方"
    elif close >= mid:
        return "中轨与上轨之间"
    elif close >= lower:
        return "中轨与下轨之间"
    else:
        return "下轨下方"


def _determine_trend(df: pd.DataFrame) -> Dict[str, Any]:
    """判断趋势"""
    unknown = {
        "short": "unknown",
        "medium": "unknown",
        "long": "unknown",
        "strength": 50,
        "description": "数据不足，无法判断趋势",
    }

    if len(df) < 20:
        return unknown

    latest = df.iloc[-1]
    close = to_float(latest.get("close"))
    ma5 = to_float(latest.get("MA5"))
    ma10 = to_float(latest.get("MA10"))
    ma20 = to_float(latest.get("MA20"))
    ma60 = to_float(latest.get("MA60"))

    # 短/中期均线缺失时不做任何判断（NaN 比较恒为 False，会静默落到 sideways）
    if close is None or ma5 is None or ma10 is None or ma20 is None:
        return unknown

    # 短期趋势
    if ma5 > ma10:
        short_trend = "up"
    elif ma5 < ma10:
        short_trend = "down"
    else:
        short_trend = "sideways"

    # 中期趋势
    if close > ma20:
        medium_trend = "up"
    elif close < ma20:
        medium_trend = "down"
    else:
        medium_trend = "sideways"

    # 长期趋势
    if ma60:
        if close > ma60:
            long_trend = "up"
        elif close < ma60:
            long_trend = "down"
        else:
            long_trend = "sideways"
    else:
        long_trend = "unknown"

    # 趋势强度
    strength = 50
    if ma5 > 0 and ma10 > 0 and ma20 > 0:
        if ma5 > ma10 > ma20:
            strength += 20
            if ma60 and ma20 > ma60:
                strength += 10
        elif ma5 < ma10 < ma20:
            strength -= 20
            if ma60 and ma20 < ma60:
                strength -= 10

    if close > ma20:
        strength += 10
    elif close < ma20:
        strength -= 10

    strength = max(0, min(100, strength))

    # 描述用中文枚举：英文 up/down 直接进 prompt 时，模型容易按方向词义重述错
    zh = {"up": "上升", "down": "下降", "sideways": "横盘", "unknown": "未知"}

    return {
        "short": short_trend,
        "medium": medium_trend,
        "long": long_trend,
        "strength": strength,
        "description": (
            f"短期{zh.get(short_trend, short_trend)}，"
            f"中期{zh.get(medium_trend, medium_trend)}，"
            f"长期{zh.get(long_trend, long_trend)}，强度{strength}分"
        ),
    }


def _find_support(df: pd.DataFrame, window: int = 20) -> Optional[float]:
    """寻找支撑位"""
    if len(df) < window:
        return None

    recent = df.tail(window)
    ma20 = recent["close"].mean()
    low_min = recent["low"].min()
    boll_lower = recent["BOLL_LOWER"].iloc[-1] if "BOLL_LOWER" in df.columns else None

    supports = [ma20, low_min]
    if boll_lower and boll_lower > 0:
        supports.append(boll_lower)

    valid_supports = [s for s in supports if s and s > 0]
    return min(valid_supports) if valid_supports else None


def _find_resistance(df: pd.DataFrame, window: int = 20) -> Optional[float]:
    """寻找压力位"""
    if len(df) < window:
        return None

    recent = df.tail(window)
    high_max = recent["high"].max()
    boll_upper = recent["BOLL_UPPER"].iloc[-1] if "BOLL_UPPER" in df.columns else None

    resistances = [high_max]
    if boll_upper and boll_upper > 0:
        resistances.append(boll_upper)

    valid_resistances = [r for r in resistances if r and r > 0]
    return min(valid_resistances) if valid_resistances else None


# ==================== 增强版数据接口 ====================

def get_enhanced_money_flow(
    adapter,
    code: str,
    days: int = 30
) -> Dict[str, Any]:
    """
    获取增强版资金流向数据

    包含：主力资金、散户资金、趋势分析

    Args:
        adapter: 数据适配器（支持 EnhancedDataAdapter）
        code: 股票代码
        days: 天数

    Returns:
        资金流向数据
    """
    if not hasattr(adapter, 'get_money_flow'):
        # 降级为基础资金分析
        return get_money_flow_data(adapter, code, look_back_days=days)

    return adapter.get_money_flow(code, days)


def get_north_holding_data(
    adapter,
    code: str
) -> Dict[str, Any]:
    """
    获取北向资金持股数据

    Args:
        adapter: 数据适配器
        code: 股票代码

    Returns:
        北向持股数据
    """
    if not hasattr(adapter, 'get_north_holding'):
        return {"success": False, "message": "适配器不支持北向持股数据"}

    return adapter.get_north_holding(code)


def get_lhb_data(
    adapter,
    code: str,
    days: int = 30
) -> Dict[str, Any]:
    """
    获取龙虎榜数据

    Args:
        adapter: 数据适配器
        code: 股票代码
        days: 天数

    Returns:
        龙虎榜数据
    """
    if not hasattr(adapter, 'get_lhb'):
        return {"success": False, "message": "适配器不支持龙虎榜数据"}

    return adapter.get_lhb(code, days)


def get_margin_data(
    adapter,
    code: str
) -> Dict[str, Any]:
    """
    获取融资融券数据

    Args:
        adapter: 数据适配器
        code: 股票代码

    Returns:
        融资融券数据
    """
    if not hasattr(adapter, 'get_margin'):
        return {"success": False, "message": "适配器不支持融资融券数据"}

    return adapter.get_margin(code)


def get_financial_summary(
    adapter,
    code: str
) -> Dict[str, Any]:
    """
    获取财务摘要

    Args:
        adapter: 数据适配器
        code: 股票代码

    Returns:
        财务摘要数据
    """
    if not hasattr(adapter, 'get_financial'):
        return {"success": False, "message": "适配器不支持财务摘要数据"}

    return adapter.get_financial(code)


def get_enhanced_sentiment_data(
    adapter,
    code: str,
    days: int = 30
) -> Dict[str, Any]:
    """
    获取增强版情绪分析数据

    整合资金流向、北向持股、龙虎榜、融资融券

    Args:
        adapter: 数据适配器
        code: 股票代码
        days: 天数

    Returns:
        情绪分析数据
    """
    result = {
        "code": code,
        "money_flow": {},
        "north_holding": {},
        "lhb": {},
        "margin": {},
    }

    # 资金流向
    if hasattr(adapter, 'get_money_flow'):
        try:
            result["money_flow"] = adapter.get_money_flow(code, days)
        except Exception as e:
            logger.warning(f"获取资金流向失败: {e}")

    # 北向持股
    if hasattr(adapter, 'get_north_holding'):
        try:
            result["north_holding"] = adapter.get_north_holding(code)
        except Exception as e:
            logger.warning(f"获取北向持股失败: {e}")

    # 龙虎榜
    if hasattr(adapter, 'get_lhb'):
        try:
            result["lhb"] = adapter.get_lhb(code, days)
        except Exception as e:
            logger.warning(f"获取龙虎榜失败: {e}")

    # 融资融券
    if hasattr(adapter, 'get_margin'):
        try:
            result["margin"] = adapter.get_margin(code)
        except Exception as e:
            logger.warning(f"获取融资融券失败: {e}")

    return result


def get_enhanced_fundamental_data(
    adapter,
    code: str
) -> Dict[str, Any]:
    """
    获取增强版基本面数据

    整合估值、财务报表、业绩预告

    Args:
        adapter: 数据适配器
        code: 股票代码

    Returns:
        基本面数据
    """
    result = {
        "code": code,
        "valuation": {},
        "financial": {},
        "earnings": {},
    }

    # 估值数据
    try:
        result["valuation"] = get_fundamental_data(adapter, code)
    except Exception as e:
        logger.warning(f"获取估值数据失败: {e}")

    # 财务摘要
    if hasattr(adapter, 'get_financial'):
        try:
            result["financial"] = adapter.get_financial(code)
        except Exception as e:
            logger.warning(f"获取财务摘要失败: {e}")

    # 业绩预告：当前所有数据适配器均未实现该接口，显式声明不支持，
    # 避免下游拿到缺失键后误判为"无数据"。
    result["earnings"] = {"success": False, "message": "暂不支持业绩预告数据"}

    return result


# ==================== 多源新闻情绪数据接口 ====================


def get_notice_summary(code: str, days: int = 30) -> Dict[str, Any]:
    """
    获取个股公告摘要

    接口: stock_individual_notice_report（东方财富公告大全）
    处理策略：
    - 只取近N天
    - 按类型重要性分级（high/medium/low）
    - high全部保留，medium保留前5条，low只计数

    Args:
        code: 股票代码
        days: 回看天数

    Returns:
        公告摘要数据
    """
    # 按"关键词 → 等级"子串匹配（旧表用精确匹配，key 与东财真实类型名对不上，
    # 实测 300308 近 30 天 20 条公告里 high 为 0，含 20~40 亿回购）
    NOTICE_RULES = [
        ("业绩预告", "high"),
        ("业绩快报", "high"),
        ("回购", "high"),
        ("重大资产重组", "high"),
        ("股权变动", "high"),
        ("诉讼仲裁", "high"),
        ("处罚", "high"),
        ("退市风险警示", "high"),
        ("审计机构变更", "high"),
        ("分配方案", "high"),
        ("董事会决议", "medium"),
        ("股东大会", "medium"),
        ("调研活动", "medium"),
        ("合同", "medium"),
        ("投资", "medium"),
        ("股权激励", "medium"),
        ("增持", "medium"),
        ("减持", "medium"),
        ("季度报告", "medium"),
        ("半年度报告", "medium"),
        ("年度报告", "medium"),
    ]

    try:
        import akshare as ak

        code = _normalize_code(code)
        df = ak.stock_individual_notice_report(security=code)

        if df is None or df.empty:
            return {"success": False, "message": "未获取到公告数据"}

        # 筛选近N天
        df["公告日期"] = pd.to_datetime(df["公告日期"], errors="coerce")
        cutoff = datetime.now() - timedelta(days=days)
        recent = df[df["公告日期"] >= cutoff].copy()

        if recent.empty:
            return {"success": True, "code": code, "total": 0,
                    "high_priority": [], "medium_priority": [], "low_count": 0}

        # 分级（子串匹配：东财的"公告类型"常有"预案/报告书/进展"等后缀）
        def _importance(notice_type) -> str:
            text = str(notice_type)
            for keyword, level in NOTICE_RULES:
                if keyword in text:
                    return level
            return "low"

        recent["importance"] = recent["公告类型"].map(_importance)

        high = recent[recent["importance"] == "high"]
        medium = recent[recent["importance"] == "medium"]
        low_count = len(recent[recent["importance"] == "low"])

        # 格式化
        high_list = []
        for _, row in high.iterrows():
            high_list.append({
                "title": str(row.get("公告标题", "")),
                "type": str(row.get("公告类型", "")),
                "date": str(row.get("公告日期", ""))[:10],
            })

        medium_list = []
        for _, row in medium.head(5).iterrows():
            medium_list.append({
                "title": str(row.get("公告标题", "")),
                "type": str(row.get("公告类型", "")),
                "date": str(row.get("公告日期", ""))[:10],
            })

        # 统计各类型数量（用于摘要）
        type_counts = recent["公告类型"].value_counts().to_dict()

        return {
            "success": True,
            "code": code,
            "total": len(recent),
            "high_priority": high_list,
            "medium_priority": medium_list,
            "low_count": low_count,
            "type_counts": type_counts,
        }

    except Exception as e:
        logger.error(f"获取公告数据失败: {e}")
        return {"success": False, "message": str(e)}


def get_report_summary(code: str, days: int = 90) -> Dict[str, Any]:
    """
    获取个股研报摘要

    接口: stock_research_report_em（东方财富个股研报）
    处理策略：
    - 统计近N天研报数量和评级分布
    - 提取一致预期EPS
    - 保留最新3篇标题

    Args:
        code: 股票代码
        days: 回看天数

    Returns:
        研报摘要数据
    """
    try:
        import akshare as ak

        code = _normalize_code(code)
        df = ak.stock_research_report_em(symbol=code)

        if df is None or df.empty:
            return {"success": False, "message": "未获取到研报数据"}

        # 筛选近N天
        df["日期"] = pd.to_datetime(df["日期"], errors="coerce")
        cutoff = datetime.now() - timedelta(days=days)
        recent = df[df["日期"] >= cutoff].copy()

        if recent.empty:
            return {"success": True, "code": code, "count": 0,
                    "rating_distribution": {}, "consensus_eps": None,
                    "consensus_eps_year": None, "latest_reports": [],
                    "attention_trend": "持平"}

        # 评级分布
        rating_dist = recent["东财评级"].value_counts().to_dict()

        # 一致预期EPS（取第一列盈利预测的中位数）＋该列对应的预测年份
        eps_cols = [c for c in df.columns if "盈利预测-收益" in c]
        consensus_eps = None
        consensus_eps_year = None
        if eps_cols:
            eps_values = pd.to_numeric(recent[eps_cols[0]], errors="coerce").dropna()
            if not eps_values.empty:
                consensus_eps = round(float(eps_values.median()), 2)
            year_match = re.search(r"(20\d{2})", str(eps_cols[0]))
            if year_match:
                consensus_eps_year = year_match.group(1)

        # 最新3篇
        latest = recent.head(3)
        latest_list = []
        for _, row in latest.iterrows():
            latest_list.append({
                "title": str(row.get("报告名称", "")),
                "institution": str(row.get("机构", "")),
                "rating": str(row.get("东财评级", "")),
                "date": str(row.get("日期", ""))[:10],
            })

        # 关注度趋势：近 N 天 vs 再往前 N 天（旧逻辑拿 90 天数量比 180 天的一半，
        # 分布均匀时恒为"减少"）
        cutoff_prev = datetime.now() - timedelta(days=days * 2)
        previous = df[(df["日期"] >= cutoff_prev) & (df["日期"] < cutoff)]
        if len(recent) > len(previous):
            attention_trend = "增加"
        elif len(recent) < len(previous):
            attention_trend = "减少"
        else:
            attention_trend = "持平"

        return {
            "success": True,
            "code": code,
            "count": len(recent),
            "rating_distribution": rating_dist,
            "consensus_eps": consensus_eps,
            "consensus_eps_year": consensus_eps_year,
            "latest_reports": latest_list,
            "attention_trend": attention_trend,
        }

    except Exception as e:
        logger.error(f"获取研报数据失败: {e}")
        return {"success": False, "message": str(e)}


_UNSET = object()


class _SourceTask:
    """在一个守护线程里跑一个数据源，便于统一超时

    用守护线程而不是 ThreadPoolExecutor：akshare 的阻塞调用没有超时参数，
    超时后线程仍会跑完，守护线程不会拖住进程退出。
    """

    def __init__(self, label: str, fn, args: tuple = (), kwargs: Optional[Dict] = None):
        self.label = label
        self._box: Dict[str, Any] = {}
        self._fn, self._args, self._kwargs = fn, args, kwargs or {}
        self._thread = threading.Thread(
            target=self._run, name=f"news-src-{label}", daemon=True
        )
        self._thread.start()

    def _run(self):
        try:
            self._box["value"] = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # 任一源失败都不阻塞其它源
            self._box["error"] = exc

    def result(self, deadline: float, timeout: float) -> Tuple[bool, Any]:
        self._thread.join(max(0.0, deadline - time.monotonic()))
        if self._thread.is_alive():
            return False, f"{self.label}获取超时（>{timeout:.0f}秒）"
        if "error" in self._box:
            return False, str(self._box["error"])
        return True, self._box.get("value")


def _as_source_dict(ok: bool, value: Any) -> Dict[str, Any]:
    if not ok:
        return {"success": False, "message": str(value)}
    if isinstance(value, dict):
        return value
    return {"success": False, "message": "数据格式异常"}


def get_multi_source_news_data(
    code: str,
    stock_name: str = "",
    industry: str = "",
    search_client=_UNSET,
    timeout: float = 35.0,
) -> Dict[str, Any]:
    """多源新闻数据聚合（四个源并行，各自受同一个 deadline 约束）

    新闻与行业动态走 DeepSeek Search API，公告与研报走 AKShare。
    任一源失败只影响自己的字段；data_completeness 计入 news / notices / reports
    三个源（0-3），行业动态作为补充维度不计入。

    Args:
        code: 股票代码
        stock_name: 股票名称
        industry: 行业名称（为空则跳过行业动态）
        search_client: Search 客户端；传 _UNSET 时按配置解析（可能为 None）
        timeout: 整体超时秒数
    """
    from src.agents.utils import news_sources
    from src.config import config as _config

    code = _normalize_code(code)
    if search_client is _UNSET:
        search_client = news_sources.DeepSeekSearchClient.from_config()

    want_industry = bool(_config.get("news.search.enable_industry", True)) and bool(
        (industry or "").strip()
    )
    deadline = time.monotonic() + timeout

    tasks = {
        "news": _SourceTask(
            "新闻", news_sources.search_stock_news, (code, stock_name), {"client": search_client}
        ),
        "notices": _SourceTask("公告", get_notice_summary, (code,), {}),
        "reports": _SourceTask("研报", get_report_summary, (code,), {}),
    }
    if want_industry:
        tasks["industry"] = _SourceTask(
            "行业", news_sources.search_industry_news, (industry,), {"client": search_client}
        )

    result: Dict[str, Any] = {"code": code, "name": stock_name}
    for key, task in tasks.items():
        ok, value = task.result(deadline, timeout)
        result[key] = _as_source_dict(ok, value)

    if "industry" not in tasks:
        result["industry"] = {
            "success": False,
            "message": "未获取行业名称" if not (industry or "").strip() else "已关闭行业搜索",
        }

    result["data_completeness"] = sum(
        1 for key in ("news", "notices", "reports") if result[key].get("success")
    )
    return result


def calculate_sentiment_score(data: Dict[str, Any]) -> float:
    """
    计算情绪评分

    基于资金流向、北向持股、龙虎榜等数据计算综合情绪评分

    Args:
        data: 情绪数据字典

    Returns:
        情绪评分 (0-100)
    """
    score = 50  # 基础分

    # 资金流向
    money_flow = data.get("money_flow", {})
    if money_flow.get("success"):
        trend = money_flow.get("trend", {})
        if trend.get("status") == "inflow":
            score += 10
        elif trend.get("status") == "outflow":
            score -= 10

    # 北向持股
    north = data.get("north_holding", {})
    if north.get("success"):
        change_ratio = north.get("持股变化比例")
        if change_ratio:
            try:
                change = float(change_ratio)
                if change > 0:
                    score += 5
                elif change < 0:
                    score -= 5
            except (ValueError, TypeError):
                pass

    # 龙虎榜
    lhb = data.get("lhb", {})
    if lhb.get("success"):
        net_buy = lhb.get("net_buy", 0)
        if net_buy > 0:
            score += 8
        elif net_buy < 0:
            score -= 8

    return max(0, min(100, score))