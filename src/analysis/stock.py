# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
个股分析模块
"""

from typing import Dict, List, Optional, Any
from datetime import date, datetime
import pandas as pd
import numpy as np

from src.analysis.indicators import TechnicalIndicators
from src.analysis.patterns import PatternRecognizer
from src.analysis.volume_price import VolumePriceAnalyzer
from src.types import DEFAULT_SCORE_WEIGHTS
from src.utils.logger import get_logger
from src.utils.error_handler import safe_execute, DataError

logger = get_logger(__name__)


class StockAnalyzer:
    """个股分析器"""

    def __init__(self, score_weights: Optional[Dict[str, float]] = None):
        """
        初始化个股分析器

        Args:
            score_weights: 评分权重配置，键为 technical_score/fundamental_score/
                          pattern_score/volume_price_score，值为权重（总和应为1.0）。
                          不传则使用 DEFAULT_SCORE_WEIGHTS。
        """
        self.score_weights = score_weights or DEFAULT_SCORE_WEIGHTS.copy()

    def analyze(
        self,
        code: str,
        daily_data: pd.DataFrame,
        stock_info: Optional[Dict[str, Any]] = None,
        financial_data: Optional[Dict[str, Any]] = None,
        news_data: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        执行个股分析

        Args:
            code: 股票代码
            daily_data: 日K数据
            stock_info: 股票基本信息
            financial_data: 财务数据
            news_data: 新闻数据

        Returns:
            分析结果字典

        Raises:
            DataError: 当 daily_data 缺少必要列时
        """
        # 数据验证
        required_cols = {"close", "open", "high", "low", "volume"}
        if daily_data is None or daily_data.empty:
            raise DataError(
                f"股票 {code} 的日K数据为空",
                context={"code": code},
            )
        missing = required_cols - set(daily_data.columns.str.lower())
        if missing:
            raise DataError(
                f"股票 {code} 的数据缺少必要列: {missing}",
                context={"code": code, "missing_columns": list(missing)},
            )

        result = {
            "code": code,
            "name": stock_info.get("名称") or stock_info.get("name") if stock_info else code,
            "date": datetime.now().strftime("%Y-%m-%d"),
            "basic_info": self._analyze_basic(stock_info),
            "technical": self._analyze_technical(daily_data),
            "patterns": self._analyze_patterns(daily_data),
            "volume_price": self._analyze_volume_price(daily_data),
            "enhanced_trend": self._analyze_enhanced_trend(daily_data),
            "fundamental": self._analyze_fundamental(financial_data),
            "news_sentiment": self._analyze_news(news_data),
            "score": {},
            "suggestion": "",  # 由LLM模块填充
        }

        # 计算综合评分
        result["score"] = self._calculate_score(result)

        return result

    @safe_execute(default_return={})
    def _analyze_basic(self, stock_info: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """基本面信息"""
        if not stock_info:
            return {}

        return {
            "name": stock_info.get("名称") or stock_info.get("name"),
            "industry": stock_info.get("行业") or stock_info.get("industry"),
            "sector": stock_info.get("板块") or stock_info.get("sector"),
            "list_date": stock_info.get("上市时间") or stock_info.get("list_date"),
            "market_cap": stock_info.get("总市值") or stock_info.get("total_market_cap") or stock_info.get("market_cap"),
        }

    @safe_execute(default_return={})
    def _analyze_technical(self, daily_data: pd.DataFrame) -> Dict[str, Any]:
        """技术面分析"""
        if daily_data.empty:
            return {}

        # 添加技术指标
        df = TechnicalIndicators.add_all_indicators(daily_data)

        latest = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else latest

        result = {
            "price": latest.get("close"),
            "change_pct": latest.get("pct_change"),
            "volume": latest.get("volume"),
            "amount": latest.get("amount"),
            "turnover": latest.get("turnover"),
            "ma": {
                "ma5": latest.get("MA5"),
                "ma10": latest.get("MA10"),
                "ma20": latest.get("MA20"),
                "ma60": latest.get("MA60"),
            },
            "macd": {
                "dif": latest.get("DIF"),
                "dea": latest.get("DEA"),
                "macd": latest.get("MACD"),
            },
            "kdj": {
                "k": latest.get("K"),
                "d": latest.get("D"),
                "j": latest.get("J"),
            },
            "rsi": latest.get("RSI"),
            "boll": {
                "upper": latest.get("BOLL_UPPER"),
                "mid": latest.get("BOLL_MID"),
                "lower": latest.get("BOLL_LOWER"),
            },
            "atr": latest.get("ATR"),
            "trend": self._determine_trend(df),
            "support": self._find_support(df),
            "resistance": self._find_resistance(df),
            "signals": self._generate_signals(df),
        }

        return result

    def _determine_trend(self, df: pd.DataFrame) -> Dict[str, Any]:
        """判断趋势"""
        if len(df) < 20:
            return {"short": "unknown", "medium": "unknown", "long": "unknown"}

        latest = df.iloc[-1]
        close = latest.get("close", 0)
        ma5 = latest.get("MA5", 0)
        ma10 = latest.get("MA10", 0)
        ma20 = latest.get("MA20", 0)
        ma60 = latest.get("MA60", 0) if "MA60" in df.columns else None

        # 短期趋势（MA5与MA10关系）
        if ma5 > ma10:
            short_trend = "up"
        elif ma5 < ma10:
            short_trend = "down"
        else:
            short_trend = "sideways"

        # 中期趋势（价格与MA20关系）
        if close > ma20:
            medium_trend = "up"
        elif close < ma20:
            medium_trend = "down"
        else:
            medium_trend = "sideways"

        # 长期趋势（价格与MA60关系）
        if ma60:
            if close > ma60:
                long_trend = "up"
            elif close < ma60:
                long_trend = "down"
            else:
                long_trend = "sideways"
        else:
            long_trend = "unknown"

        return {
            "short": short_trend,
            "medium": medium_trend,
            "long": long_trend,
            "description": f"短期{short_trend}，中期{medium_trend}，长期{long_trend}",
        }

    def _find_support(self, df: pd.DataFrame, window: int = 20) -> float:
        """寻找支撑位"""
        if len(df) < window:
            return None

        recent = df.tail(window)
        ma20 = recent["close"].mean()
        low_min = recent["low"].min()
        boll_lower = recent["BOLL_LOWER"].iloc[-1] if "BOLL_LOWER" in df.columns else None

        # 取较低的支撑位
        supports = [ma20, low_min]
        if boll_lower:
            supports.append(boll_lower)

        return min([s for s in supports if s and s > 0])

    def _find_resistance(self, df: pd.DataFrame, window: int = 20) -> float:
        """寻找压力位"""
        if len(df) < window:
            return None

        recent = df.tail(window)
        high_max = recent["high"].max()
        boll_upper = recent["BOLL_UPPER"].iloc[-1] if "BOLL_UPPER" in df.columns else None

        # 取较高的压力位
        resistances = [high_max]
        if boll_upper:
            resistances.append(boll_upper)

        return min([r for r in resistances if r and r > 0])

    def _generate_signals(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """生成交易信号"""
        signals = []

        if len(df) < 2:
            return signals

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        # MACD金叉/死叉
        dif = latest.get("DIF", 0)
        dea = latest.get("DEA", 0)
        dif_prev = prev.get("DIF", 0)
        dea_prev = prev.get("DEA", 0)

        if dif > dea and dif_prev <= dea_prev:
            signals.append({
                "type": "MACD金叉",
                "strength": "medium",
                "direction": "buy",
                "description": "MACD金叉，短期趋势可能转强",
            })
        elif dif < dea and dif_prev >= dea_prev:
            signals.append({
                "type": "MACD死叉",
                "strength": "medium",
                "direction": "sell",
                "description": "MACD死叉，短期趋势可能转弱",
            })

        # KDJ超买超卖
        k = latest.get("K", 50)
        d = latest.get("D", 50)
        j = latest.get("J", 50)

        if j > 100 or k > 80:
            signals.append({
                "type": "KDJ超买",
                "strength": "weak",
                "direction": "sell",
                "description": f"KDJ超买区(K={k:.1f}, D={d:.1f}, J={j:.1f})",
            })
        elif j < 0 or k < 20:
            signals.append({
                "type": "KDJ超卖",
                "strength": "weak",
                "direction": "buy",
                "description": f"KDJ超卖区(K={k:.1f}, D={d:.1f}, J={j:.1f})",
            })

        # RSI超买超卖
        rsi = latest.get("RSI", 50)
        if rsi > 70:
            signals.append({
                "type": "RSI超买",
                "strength": "weak",
                "direction": "sell",
                "description": f"RSI超买区({rsi:.1f})",
            })
        elif rsi < 30:
            signals.append({
                "type": "RSI超卖",
                "strength": "weak",
                "direction": "buy",
                "description": f"RSI超卖区({rsi:.1f})",
            })

        return signals

    @safe_execute(default_return={})
    def _analyze_fundamental(self, financial_data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """基本面分析"""
        if not financial_data:
            return {}

        result = {
            "pe": financial_data.get("PE"),
            "pb": financial_data.get("PB"),
            "roe": financial_data.get("ROE"),
            "roe_annualized": financial_data.get("ROE_annualized"),
            "net_profit_margin": financial_data.get("net_profit_margin"),
            "revenue_growth": financial_data.get("revenue_growth"),
            "profit_growth": financial_data.get("profit_growth"),
            "debt_ratio": financial_data.get("debt_ratio"),
            "evaluation": "",
        }

        # 估值评估
        pe = result.get("pe")
        pb = result.get("pb")

        if pe and pb:
            if pe < 15 and pb < 1.5:
                result["evaluation"] = "低估"
            elif pe < 25 and pb < 3:
                result["evaluation"] = "合理"
            elif pe > 50 or pb > 6:
                result["evaluation"] = "高估"
            else:
                result["evaluation"] = "中等"

        return result

    @safe_execute(default_return={"sentiment": "neutral", "summary": "暂无新闻数据"})
    def _analyze_news(self, news_data: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
        """
        新闻情绪分析（轻量版）

        基于关键词匹配对新闻标题进行情绪判断。
        标准分析路径使用，不依赖LLM或外部搜索。
        """
        if not news_data:
            return {"sentiment": "neutral", "summary": "暂无新闻数据"}

        # 情绪关键词（带权重）
        positive_keywords = {
            "利好": 2, "增长": 2, "突破": 2, "创新高": 3, "盈利": 2,
            "扩张": 1, "合作": 1, "中标": 2, "业绩超预期": 3, "向好": 2,
            "增持": 2, "回购": 2, "分红": 1, "订单": 1, "上调": 2,
        }
        negative_keywords = {
            "利空": 2, "下降": 2, "亏损": 3, "下滑": 2, "风险": 1,
            "减持": 2, "处罚": 3, "诉讼": 2, "质疑": 1, "暴跌": 3,
            "违规": 3, "下调": 2, "退市": 3, "预警": 2, "商誉减值": 3,
        }

        positive_score = 0
        negative_score = 0
        positive_hits = []
        negative_hits = []

        for news in news_data:
            title = str(news.get("title", ""))
            content = str(news.get("content", ""))[:200]
            text = title + content

            for kw, weight in positive_keywords.items():
                if kw in text:
                    positive_score += weight
                    if kw not in positive_hits:
                        positive_hits.append(kw)

            for kw, weight in negative_keywords.items():
                if kw in text:
                    negative_score += weight
                    if kw not in negative_hits:
                        negative_hits.append(kw)

        # 判断情绪
        total = positive_score + negative_score
        if total == 0:
            sentiment = "neutral"
        elif positive_score > negative_score * 1.5:
            sentiment = "positive"
        elif negative_score > positive_score * 1.5:
            sentiment = "negative"
        else:
            sentiment = "mixed"

        # 构建摘要
        parts = [f"共{len(news_data)}条新闻"]
        if positive_hits:
            parts.append(f"利好信号({','.join(positive_hits[:3])})")
        if negative_hits:
            parts.append(f"风险信号({','.join(negative_hits[:3])})")

        return {
            "sentiment": sentiment,
            "summary": "，".join(parts),
            "news_count": len(news_data),
            "positive_score": positive_score,
            "negative_score": negative_score,
        }

    @safe_execute(default_return={"patterns": [], "summary": "形态分析异常"})
    def _analyze_patterns(self, daily_data: pd.DataFrame) -> Dict[str, Any]:
        """K线形态分析"""
        if daily_data.empty or len(daily_data) < 3:
            return {"patterns": [], "summary": "数据不足，无法进行形态分析"}

        # 识别K线形态
        patterns = PatternRecognizer.recognize_all(daily_data)
        summary = PatternRecognizer.get_pattern_summary(patterns)

        return {
            "patterns": patterns,
            "summary": summary.get("summary", "未识别到明显K线形态"),
            "trend_bias": summary.get("trend_bias", "中性"),
            "bullish_count": summary.get("bullish_count", 0),
            "bearish_count": summary.get("bearish_count", 0),
        }

    @safe_execute(default_return={"summary": "量价分析异常"})
    def _analyze_volume_price(self, daily_data: pd.DataFrame) -> Dict[str, Any]:
        """量价分析"""
        if daily_data.empty:
            return {"summary": "数据不足，无法进行量价分析"}

        # 执行量价分析
        analysis = VolumePriceAnalyzer.analyze(daily_data)

        # 获取量价信号
        signals = VolumePriceAnalyzer.get_volume_signals(daily_data)

        return {
            "volume_trend": analysis.get("volume_trend", "unknown"),
            "volume_ma_ratio": analysis.get("volume_ma_ratio"),
            "obv_trend": analysis.get("obv_trend", "unknown"),
            "vwap": analysis.get("vwap"),
            "vwap_position": analysis.get("vwap_position"),
            "volume_price_relation": analysis.get("volume_price_relation", "unknown") if isinstance(analysis.get("volume_price_relation"), str) else analysis.get("volume_price_relation", {}).get("relation", "unknown"),
            "money_flow": analysis.get("money_flow", {}),
            "turnover": analysis.get("turnover_analysis", {}),
            "signals": signals,
            "summary": analysis.get("summary", ""),
        }

    @safe_execute(default_return={"direction": "unknown", "strength": 0, "description": "趋势分析异常"})
    def _analyze_enhanced_trend(self, daily_data: pd.DataFrame) -> Dict[str, Any]:
        """增强趋势分析"""
        if daily_data.empty or len(daily_data) < 20:
            return {"trend": "unknown", "strength": 0, "description": "数据不足"}

        # 添加技术指标
        df = TechnicalIndicators.add_all_indicators(daily_data)

        latest = df.iloc[-1]
        close = latest.get("close", 0)

        # 趋势方向
        ma5 = latest.get("MA5", 0)
        ma10 = latest.get("MA10", 0)
        ma20 = latest.get("MA20", 0)
        ma60 = latest.get("MA60", 0) if "MA60" in df.columns else None

        # 计算趋势强度（0-100）
        trend_strength = 50
        trend_direction = "sideways"

        # 基于均线判断
        if ma5 > 0 and ma10 > 0 and ma20 > 0:
            if ma5 > ma10 > ma20:
                trend_direction = "up"
                trend_strength += 20
                if ma60 and ma20 > ma60:
                    trend_strength += 10
            elif ma5 < ma10 < ma20:
                trend_direction = "down"
                trend_strength -= 20
                if ma60 and ma20 < ma60:
                    trend_strength -= 10

        # 基于价格与均线关系
        if close > ma20:
            trend_strength += 10
        elif close < ma20:
            trend_strength -= 10

        if ma60 and close > ma60:
            trend_strength += 10
        elif ma60 and close < ma60:
            trend_strength -= 10

        # 基于MACD
        dif = latest.get("DIF", 0)
        dea = latest.get("DEA", 0)
        if dif > dea and dif > 0:
            trend_strength += 10
        elif dif < dea and dif < 0:
            trend_strength -= 10

        # 基于布林带
        boll_upper = latest.get("BOLL_UPPER", 0)
        boll_lower = latest.get("BOLL_LOWER", 0)
        if boll_upper and boll_lower:
            boll_mid = (boll_upper + boll_lower) / 2
            boll_width = (boll_upper - boll_lower) / boll_mid if boll_mid > 0 else 0

            # 价格位置
            if close > boll_upper:
                trend_strength += 5
            elif close < boll_lower:
                trend_strength -= 5

            # 布林带收窄表示可能突破
            bandwidth_status = "收窄" if boll_width < 0.1 else "扩张" if boll_width > 0.2 else "正常"

        trend_strength = max(0, min(100, trend_strength))

        # 趋势描述
        if trend_strength >= 70:
            description = "强势上涨趋势"
        elif trend_strength >= 55:
            description = "偏强趋势"
        elif trend_strength >= 45:
            description = "震荡整理"
        elif trend_strength >= 30:
            description = "偏弱趋势"
        else:
            description = "弱势下跌趋势"

        return {
            "direction": trend_direction,
            "strength": trend_strength,
            "description": description,
            "ma_alignment": self._check_ma_alignment(df),
            "macd_status": self._check_macd_status(df),
            "boll_status": self._check_boll_status(df),
        }

    def _check_ma_alignment(self, df: pd.DataFrame) -> Dict[str, Any]:
        """检查均线排列状态"""
        if len(df) < 2:
            return {"status": "unknown", "description": "数据不足"}

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        ma5 = latest.get("MA5", 0)
        ma10 = latest.get("MA10", 0)
        ma20 = latest.get("MA20", 0)

        prev_ma5 = prev.get("MA5", 0)
        prev_ma10 = prev.get("MA10", 0)
        prev_ma20 = prev.get("MA20", 0)

        # 当前排列
        if ma5 > ma10 > ma20:
            current_status = "多头排列"
        elif ma5 < ma10 < ma20:
            current_status = "空头排列"
        else:
            current_status = "缠绕状态"

        # 变化
        if prev_ma5 > prev_ma10 > prev_ma20:
            prev_status = "多头排列"
        elif prev_ma5 < prev_ma10 < prev_ma20:
            prev_status = "空头排列"
        else:
            prev_status = "缠绕状态"

        if current_status != prev_status:
            change = f"由{prev_status}变为{current_status}"
        else:
            change = f"维持{current_status}"

        return {
            "status": current_status,
            "previous_status": prev_status,
            "change": change,
            "description": f"均线{change}",
        }

    def _check_macd_status(self, df: pd.DataFrame) -> Dict[str, Any]:
        """检查MACD状态"""
        if len(df) < 2:
            return {"status": "unknown", "description": "数据不足"}

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        dif = latest.get("DIF", 0)
        dea = latest.get("DEA", 0)
        macd = latest.get("MACD", 0)

        prev_dif = prev.get("DIF", 0)
        prev_dea = prev.get("DEA", 0)

        # 判断金叉死叉
        if dif > dea and prev_dif <= prev_dea:
            signal = "金叉"
        elif dif < dea and prev_dif >= prev_dea:
            signal = "死叉"
        elif dif > dea:
            signal = "多头运行"
        else:
            signal = "空头运行"

        # 判断位置
        if dif > 0 and dea > 0:
            position = "零轴上方"
        elif dif < 0 and dea < 0:
            position = "零轴下方"
        else:
            position = "零轴附近"

        return {
            "signal": signal,
            "position": position,
            "dif": round(dif, 4) if dif else None,
            "dea": round(dea, 4) if dea else None,
            "macd": round(macd, 4) if macd else None,
            "description": f"MACD {signal}，{position}",
        }

    def _check_boll_status(self, df: pd.DataFrame) -> Dict[str, Any]:
        """检查布林带状态"""
        if len(df) < 2:
            return {"status": "unknown", "description": "数据不足"}

        latest = df.iloc[-1]
        close = latest.get("close", 0)
        upper = latest.get("BOLL_UPPER", 0)
        mid = latest.get("BOLL_MID", 0)
        lower = latest.get("BOLL_LOWER", 0)

        if not all([upper, mid, lower]):
            return {"status": "unknown", "description": "布林带数据缺失"}

        # 计算带宽
        width = (upper - lower) / mid if mid > 0 else 0

        # 判断位置
        if close >= upper:
            position = "上轨上方"
        elif close >= mid:
            position = "中轨与上轨之间"
        elif close >= lower:
            position = "中轨与下轨之间"
        else:
            position = "下轨下方"

        # 带宽状态
        if width < 0.1:
            bandwidth = "收窄"
        elif width > 0.25:
            bandwidth = "扩张"
        else:
            bandwidth = "正常"

        return {
            "position": position,
            "bandwidth": round(width, 4),
            "bandwidth_status": bandwidth,
            "upper": round(upper, 2),
            "mid": round(mid, 2),
            "lower": round(lower, 2),
            "description": f"价格在{position}，带宽{bandwidth}",
        }

    def _calculate_score(self, analysis_result: Dict[str, Any]) -> Dict[str, Any]:
        """计算综合评分"""
        scores = {
            "technical_score": 0,
            "fundamental_score": 0,
            "pattern_score": 0,
            "volume_price_score": 0,
            "overall_score": 0,
            "rating": "neutral",
        }

        # 技术面评分
        technical = analysis_result.get("technical", {})
        if technical:
            tech_score = 50  # 基础分

            # 趋势得分
            trend = technical.get("trend", {})
            if trend.get("short") == "up":
                tech_score += 10
            elif trend.get("short") == "down":
                tech_score -= 10

            if trend.get("medium") == "up":
                tech_score += 15
            elif trend.get("medium") == "down":
                tech_score -= 15

            # 信号得分
            signals = technical.get("signals", [])
            for signal in signals:
                if signal.get("direction") == "buy":
                    if signal.get("strength") == "strong":
                        tech_score += 10
                    elif signal.get("strength") == "medium":
                        tech_score += 5
                elif signal.get("direction") == "sell":
                    if signal.get("strength") == "strong":
                        tech_score -= 10
                    elif signal.get("strength") == "medium":
                        tech_score -= 5

            scores["technical_score"] = max(0, min(100, tech_score))

        # 基本面评分
        fundamental = analysis_result.get("fundamental", {})
        if fundamental:
            fund_score = 50

            pe = fundamental.get("pe")
            pb = fundamental.get("pb")
            # 优先用年化 ROE：财报的 roe 是报告期累计值（三季报只含 9 个月），
            # 直接比 15% 的年化阈值会系统性偏低
            roe = fundamental.get("roe")
            roe_annualized = fundamental.get("roe_annualized")
            comparable_roe = roe_annualized if roe_annualized is not None else roe

            if pe and pe < 20:
                fund_score += 15
            elif pe and pe > 50:
                fund_score -= 10

            # ROE 单位是百分数（12.3 表示 12.3%），年化阈值 15%
            if comparable_roe and comparable_roe > 15:
                fund_score += 15

            scores["fundamental_score"] = max(0, min(100, fund_score))

        # K线形态评分
        patterns = analysis_result.get("patterns", {})
        if patterns:
            pattern_score = 50
            bullish_count = patterns.get("bullish_count", 0)
            bearish_count = patterns.get("bearish_count", 0)
            detected_patterns = patterns.get("patterns", [])

            for p in detected_patterns:
                strength = p.get("strength", "weak")
                signal = p.get("signal", "neutral")

                score_change = 5 if strength == "weak" else 10 if strength == "medium" else 15
                if signal == "buy":
                    pattern_score += score_change
                elif signal == "sell":
                    pattern_score -= score_change

            scores["pattern_score"] = max(0, min(100, pattern_score))

        # 量价分析评分
        volume_price = analysis_result.get("volume_price", {})
        if volume_price:
            vp_score = 50

            # OBV趋势
            obv_trend = volume_price.get("obv_trend", "unknown")
            if obv_trend == "up":
                vp_score += 10
            elif obv_trend == "down":
                vp_score -= 10

            # 量价关系
            vp_relation = volume_price.get("volume_price_relation", "unknown")
            if vp_relation == "量增价涨":
                vp_score += 15
            elif vp_relation == "量缩价涨":
                vp_score += 5
            elif vp_relation == "量增价跌":
                vp_score -= 15
            elif vp_relation == "量缩价跌":
                vp_score -= 5

            # 资金流向
            money_flow = volume_price.get("money_flow", {})
            if money_flow.get("status") == "inflow":
                vp_score += 10
            elif money_flow.get("status") == "outflow":
                vp_score -= 10

            # 量价信号
            vp_signals = volume_price.get("signals", [])
            for signal in vp_signals:
                if signal.get("direction") == "buy":
                    vp_score += 5
                elif signal.get("direction") == "sell":
                    vp_score -= 5

            scores["volume_price_score"] = max(0, min(100, vp_score))

        # 综合评分（加权平均）
        total_weight = 0
        weighted_sum = 0

        weights = self.score_weights

        for key, weight in weights.items():
            if scores[key] > 0:
                weighted_sum += scores[key] * weight
                total_weight += weight

        if total_weight > 0:
            scores["overall_score"] = weighted_sum / total_weight
        else:
            scores["overall_score"] = 50

        # 评级
        overall = scores["overall_score"]
        if overall >= 70:
            scores["rating"] = "bullish"
        elif overall >= 55:
            scores["rating"] = "slightly_bullish"
        elif overall >= 45:
            scores["rating"] = "neutral"
        elif overall >= 30:
            scores["rating"] = "slightly_bearish"
        else:
            scores["rating"] = "bearish"

        return scores

    def _rating_to_chinese(self, rating: str) -> str:
        """评级转中文"""
        rating_map = {
            "bullish": "看涨",
            "slightly_bullish": "偏多",
            "neutral": "中性",
            "slightly_bearish": "偏空",
            "bearish": "看跌",
        }
        return rating_map.get(rating, "中性")