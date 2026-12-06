"""
量价分析模块

分析成交量与价格的关系，判断资金流向和市场趋势
"""

from typing import Dict, List, Optional, Any
import pandas as pd
import numpy as np

from src.utils.logger import get_logger

logger = get_logger(__name__)


class VolumePriceAnalyzer:
    """
    量价分析器

    功能：
    - 成交量趋势分析
    - OBV能量潮指标
    - VWAP成交量加权平均价
    - 量价关系判断
    - 资金流向分析
    """

    @staticmethod
    def analyze(df: pd.DataFrame, lookback: int = 20) -> Dict[str, Any]:
        """
        执行完整的量价分析

        Args:
            df: OHLCV数据DataFrame
            lookback: 回溯天数

        Returns:
            量价分析结果字典
        """
        if df.empty or len(df) < lookback:
            return {
                "volume_trend": "unknown",
                "volume_ma_ratio": None,
                "obv_trend": "unknown",
                "vwap": None,
                "vwap_position": None,
                "volume_price_relation": "unknown",
                "money_flow": {},
                "turnover_analysis": {},
                "summary": "数据不足，无法进行量价分析"
            }

        result = {
            "volume_trend": VolumePriceAnalyzer.volume_trend(df, lookback),
            "volume_ma_ratio": VolumePriceAnalyzer.volume_ma_ratio(df),
            "obv_trend": VolumePriceAnalyzer.obv_trend(df),
            "vwap": VolumePriceAnalyzer.vwap(df),
            "vwap_position": VolumePriceAnalyzer.vwap_position(df),
            "volume_price_relation": VolumePriceAnalyzer.volume_price_relation(df),
            "money_flow": VolumePriceAnalyzer.money_flow(df, lookback),
            "turnover_analysis": VolumePriceAnalyzer.turnover_analysis(df),
        }

        # 生成总结
        result["summary"] = VolumePriceAnalyzer._generate_summary(result)

        return result

    @staticmethod
    def volume_trend(df: pd.DataFrame, lookback: int = 20) -> str:
        """
        分析成交量趋势

        Args:
            df: OHLCV数据DataFrame
            lookback: 回溯天数

        Returns:
            趋势描述：increasing/decreasing/stable
        """
        if len(df) < lookback:
            return "unknown"

        recent_volume = df["volume"].tail(lookback)

        # 计算成交量的线性回归斜率
        x = np.arange(len(recent_volume))
        y = recent_volume.values

        if np.std(y) == 0:
            return "stable"

        # 使用简单线性回归
        slope = np.polyfit(x, y, 1)[0]
        avg_volume = np.mean(y)

        # 计算斜率相对于平均成交量的比例
        slope_ratio = slope / avg_volume if avg_volume > 0 else 0

        if slope_ratio > 0.02:  # 斜率大于2%
            return "increasing"
        elif slope_ratio < -0.02:
            return "decreasing"
        else:
            return "stable"

    @staticmethod
    def volume_ma_ratio(df: pd.DataFrame, period: int = 5) -> Optional[float]:
        """
        计算成交量与均量比

        Args:
            df: OHLCV数据DataFrame
            period: 均量周期

        Returns:
            成交量与均量的比值
        """
        if len(df) < period:
            return None

        current_volume = df["volume"].iloc[-1]
        avg_volume = df["volume"].tail(period).mean()

        if avg_volume == 0:
            return None

        return round(current_volume / avg_volume, 2)

    @staticmethod
    def obv(df: pd.DataFrame) -> pd.Series:
        """
        计算OBV（能量潮指标）

        OBV = 前一日OBV + 今日成交量 * 方向
        方向：上涨为+1，下跌为-1，平盘为0

        Args:
            df: OHLCV数据DataFrame

        Returns:
            OBV序列
        """
        if df.empty:
            return pd.Series(dtype=float)

        close = df["close"]
        volume = df["volume"]

        # 计算价格变动方向
        direction = np.sign(close.diff())
        direction = direction.fillna(0)

        # 计算OBV
        obv = (direction * volume).cumsum()

        return obv

    @staticmethod
    def obv_trend(df: pd.DataFrame, lookback: int = 10) -> str:
        """
        分析OBV趋势

        Args:
            df: OHLCV数据DataFrame
            lookback: 回溯天数

        Returns:
            趋势描述：up/down/sideways
        """
        if len(df) < lookback:
            return "unknown"

        obv_series = VolumePriceAnalyzer.obv(df)
        recent_obv = obv_series.tail(lookback)

        if recent_obv.empty or len(recent_obv) < 2:
            return "unknown"

        # 比较前后两段均值
        first_half = recent_obv.head(lookback // 2).mean()
        second_half = recent_obv.tail(lookback // 2).mean()

        if pd.isna(first_half) or pd.isna(second_half):
            return "unknown"

        change_ratio = (second_half - first_half) / abs(first_half) if first_half != 0 else 0

        if change_ratio > 0.05:
            return "up"
        elif change_ratio < -0.05:
            return "down"
        else:
            return "sideways"

    @staticmethod
    def vwap(df: pd.DataFrame) -> Optional[float]:
        """
        计算VWAP（成交量加权平均价）

        VWAP = Σ(价格 * 成交量) / Σ成交量

        Args:
            df: OHLCV数据DataFrame

        Returns:
            VWAP值
        """
        if df.empty:
            return None

        # 使用典型价格
        typical_price = (df["high"] + df["low"] + df["close"]) / 3
        volume = df["volume"]

        vwap = (typical_price * volume).sum() / volume.sum()

        return round(vwap, 2) if not pd.isna(vwap) else None

    @staticmethod
    def vwap_position(df: pd.DataFrame) -> Optional[str]:
        """
        判断当前价格相对VWAP的位置

        Args:
            df: OHLCV数据DataFrame

        Returns:
            位置描述：above/below/near
        """
        if df.empty:
            return None

        vwap_value = VolumePriceAnalyzer.vwap(df)
        current_price = df["close"].iloc[-1]

        if vwap_value is None or current_price is None:
            return None

        # 计算价格与VWAP的偏差百分比
        deviation = (current_price - vwap_value) / vwap_value * 100

        if deviation > 1:
            return "above"
        elif deviation < -1:
            return "below"
        else:
            return "near"

    @staticmethod
    def volume_price_relation(df: pd.DataFrame, lookback: int = 5) -> Dict[str, Any]:
        """
        分析量价关系

        Args:
            df: OHLCV数据DataFrame
            lookback: 回溯天数

        Returns:
            量价关系分析结果
        """
        if len(df) < lookback:
            return {"relation": "unknown", "description": "数据不足"}

        recent = df.tail(lookback)

        # 计算价格变化和成交量变化
        price_change = recent["close"].pct_change()
        volume_change = recent["volume"].pct_change()

        # 统计量价关系
        relations = []
        for i in range(1, len(recent)):
            p_change = price_change.iloc[i]
            v_change = volume_change.iloc[i]

            if pd.isna(p_change) or pd.isna(v_change):
                continue

            if p_change > 0 and v_change > 0:
                relations.append("量增价涨")
            elif p_change > 0 and v_change < 0:
                relations.append("量缩价涨")
            elif p_change < 0 and v_change > 0:
                relations.append("量增价跌")
            elif p_change < 0 and v_change < 0:
                relations.append("量缩价跌")

        if not relations:
            return {"relation": "unknown", "description": "无法判断量价关系"}

        # 统计主要关系
        from collections import Counter
        relation_counts = Counter(relations)
        main_relation = relation_counts.most_common(1)[0][0]

        # 描述
        descriptions = {
            "量增价涨": "成交量放大，价格上涨，多头强势，趋势可能延续",
            "量缩价涨": "成交量萎缩，价格上涨，上涨动能减弱，注意风险",
            "量增价跌": "成交量放大，价格下跌，恐慌抛售或换手充分",
            "量缩价跌": "成交量萎缩，价格下跌，卖压减轻，可能接近底部",
        }

        return {
            "relation": main_relation,
            "count": relation_counts,
            "description": descriptions.get(main_relation, "量价关系不明显"),
            "price_trend": "up" if price_change.iloc[-1] > 0 else "down",
            "volume_trend": "up" if volume_change.iloc[-1] > 0 else "down"
        }

    @staticmethod
    def money_flow(df: pd.DataFrame, lookback: int = 20) -> Dict[str, Any]:
        """
        分析资金流向

        Args:
            df: OHLCV数据DataFrame
            lookback: 回溯天数

        Returns:
            资金流向分析结果
        """
        if len(df) < lookback:
            return {"status": "unknown", "description": "数据不足"}

        recent = df.tail(lookback).copy()

        # 计算资金流向指标（MFI类似计算）
        typical_price = (recent["high"] + recent["low"] + recent["close"]) / 3
        money_flow = typical_price * recent["volume"]

        # 计算正向和负向资金流
        positive_flow = []
        negative_flow = []

        for i in range(1, len(recent)):
            if typical_price.iloc[i] > typical_price.iloc[i - 1]:
                positive_flow.append(money_flow.iloc[i])
                negative_flow.append(0)
            elif typical_price.iloc[i] < typical_price.iloc[i - 1]:
                positive_flow.append(0)
                negative_flow.append(money_flow.iloc[i])
            else:
                positive_flow.append(0)
                negative_flow.append(0)

        total_positive = sum(positive_flow)
        total_negative = sum(negative_flow)

        # 计算资金流量比率
        if total_positive + total_negative == 0:
            money_ratio = 0.5
        else:
            money_ratio = total_positive / (total_positive + total_negative)

        # 计算MFI（资金流量指标）
        if total_negative == 0:
            mfi = 100
        else:
            mfi = 100 - (100 / (1 + total_positive / total_negative))

        # 判断资金流向状态
        if money_ratio > 0.6:
            status = "inflow"
            description = "资金净流入，市场买盘积极"
        elif money_ratio < 0.4:
            status = "outflow"
            description = "资金净流出，市场卖压较大"
        else:
            status = "balanced"
            description = "资金流向平衡，多空博弈激烈"

        # 计算大单资金（假设成交额大的为大单）
        if "amount" in recent.columns:
            avg_amount = recent["amount"].mean()
            large_orders = recent[recent["amount"] > avg_amount * 1.5]
            small_orders = recent[recent["amount"] <= avg_amount * 0.5]

            large_buy = large_orders[large_orders["close"] > large_orders["open"]]["amount"].sum()
            large_sell = large_orders[large_orders["close"] < large_orders["open"]]["amount"].sum()
        else:
            large_buy = large_sell = 0

        return {
            "status": status,
            "description": description,
            "money_ratio": round(money_ratio, 3),
            "mfi": round(mfi, 2),
            "positive_flow": round(total_positive, 2),
            "negative_flow": round(total_negative, 2),
            "net_flow": round(total_positive - total_negative, 2),
            "large_buy_amount": round(large_buy, 2) if large_buy else None,
            "large_sell_amount": round(large_sell, 2) if large_sell else None,
        }

    @staticmethod
    def turnover_analysis(df: pd.DataFrame) -> Dict[str, Any]:
        """
        分析换手率

        Args:
            df: OHLCV数据DataFrame

        Returns:
            换手率分析结果
        """
        result = {
            "current_turnover": None,
            "avg_turnover": None,
            "turnover_status": "unknown",
            "description": "暂无换手率数据"
        }

        if "turnover" not in df.columns and "turnover_rate" not in df.columns:
            return result

        # 获取换手率列
        turnover_col = "turnover" if "turnover" in df.columns else "turnover_rate"
        turnover = df[turnover_col]

        if turnover.empty:
            return result

        current_turnover = turnover.iloc[-1]
        avg_turnover = turnover.tail(20).mean()

        result["current_turnover"] = round(current_turnover, 4) if not pd.isna(current_turnover) else None
        result["avg_turnover"] = round(avg_turnover, 4) if not pd.isna(avg_turnover) else None

        if result["current_turnover"] is None:
            return result

        # 判断换手率状态
        # 注意：fact_stock_daily.turnover 存的是**小数比率**（0.0024 表示 0.24%），
        # 实测中位数约 0.02、最大约 3.27。因此阈值用小数口径，展示时再 ×100。
        if current_turnover > 0.1:  # 10%以上
            result["turnover_status"] = "high"
            result["description"] = f"换手率{current_turnover*100:.2f}%，交易活跃，注意换手"
        elif current_turnover > 0.05:  # 5%-10%
            result["turnover_status"] = "active"
            result["description"] = f"换手率{current_turnover*100:.2f}%，成交活跃"
        elif current_turnover > 0.02:  # 2%-5%
            result["turnover_status"] = "normal"
            result["description"] = f"换手率{current_turnover*100:.2f}%，交易正常"
        else:
            result["turnover_status"] = "low"
            result["description"] = f"换手率{current_turnover*100:.2f}%，成交清淡"

        return result

    @staticmethod
    def volume_breakout(df: pd.DataFrame, period: int = 20, threshold: float = 2.0) -> Dict[str, Any]:
        """
        检测成交量突破

        Args:
            df: OHLCV数据DataFrame
            period: 均量周期
            threshold: 突破倍数阈值

        Returns:
            成交量突破分析结果
        """
        if len(df) < period:
            return {"breakout": False, "description": "数据不足"}

        current_volume = df["volume"].iloc[-1]
        avg_volume = df["volume"].tail(period).mean()

        ratio = current_volume / avg_volume if avg_volume > 0 else 0

        if ratio >= threshold:
            return {
                "breakout": True,
                "ratio": round(ratio, 2),
                "current_volume": int(current_volume),
                "avg_volume": int(avg_volume),
                "description": f"成交量突破，是均量的{ratio:.2f}倍，关注走势"
            }
        else:
            return {
                "breakout": False,
                "ratio": round(ratio, 2),
                "current_volume": int(current_volume),
                "avg_volume": int(avg_volume),
                "description": f"成交量正常，是均量的{ratio:.2f}倍"
            }

    @staticmethod
    def _generate_summary(analysis: Dict[str, Any]) -> str:
        """
        生成量价分析总结

        Args:
            analysis: 量价分析结果

        Returns:
            总结字符串
        """
        parts = []

        # 成交量趋势
        volume_trend = analysis.get("volume_trend", "unknown")
        trend_desc = {
            "increasing": "成交量呈上升趋势",
            "decreasing": "成交量呈下降趋势",
            "stable": "成交量相对稳定",
            "unknown": "成交量趋势不明"
        }
        parts.append(trend_desc.get(volume_trend, "成交量趋势不明"))

        # OBV趋势
        obv_trend = analysis.get("obv_trend", "unknown")
        obv_desc = {
            "up": "OBV上升，资金流入",
            "down": "OBV下降，资金流出",
            "sideways": "OBV横盘，资金流向平衡",
            "unknown": ""
        }
        if obv_trend != "unknown":
            parts.append(obv_desc.get(obv_trend, ""))

        # 量价关系
        vp_relation = analysis.get("volume_price_relation", {})
        if vp_relation.get("relation"):
            parts.append(vp_relation.get("description", ""))

        # 资金流向
        money_flow = analysis.get("money_flow", {})
        if money_flow.get("status") and money_flow.get("status") != "unknown":
            parts.append(money_flow.get("description", ""))

        return "；".join([p for p in parts if p])

    @staticmethod
    def get_volume_signals(df: pd.DataFrame) -> List[Dict[str, Any]]:
        """
        生成量价信号

        Args:
            df: OHLCV数据DataFrame

        Returns:
            信号列表
        """
        signals = []

        if len(df) < 20:
            return signals

        # 成交量突破信号
        breakout = VolumePriceAnalyzer.volume_breakout(df)
        if breakout["breakout"]:
            close = df["close"].iloc[-1]
            prev_close = df["close"].iloc[-2] if len(df) > 1 else close

            if close > prev_close:
                signals.append({
                    "type": "放量上涨",
                    "direction": "buy",
                    "strength": "medium",
                    "description": breakout["description"] + "，配合上涨，可能启动行情"
                })
            else:
                signals.append({
                    "type": "放量下跌",
                    "direction": "sell",
                    "strength": "medium",
                    "description": breakout["description"] + "，配合下跌，注意风险"
                })

        # OBV背离信号
        if len(df) >= 10:
            obv_series = VolumePriceAnalyzer.obv(df)
            recent_close = df["close"].tail(10)
            recent_obv = obv_series.tail(10)

            # 价格创新低但OBV未创新低（底背离）
            if recent_close.iloc[-1] < recent_close.iloc[0]:
                if recent_obv.iloc[-1] > recent_obv.iloc[0]:
                    signals.append({
                        "type": "OBV底背离",
                        "direction": "buy",
                        "strength": "strong",
                        "description": "价格创新低但OBV未创新低，可能见底"
                    })

            # 价格创新高但OBV未创新高（顶背离）
            elif recent_close.iloc[-1] > recent_close.iloc[0]:
                if recent_obv.iloc[-1] < recent_obv.iloc[0]:
                    signals.append({
                        "type": "OBV顶背离",
                        "direction": "sell",
                        "strength": "strong",
                        "description": "价格创新高但OBV未创新高，可能见顶"
                    })

        # VWAP位置信号
        vwap_pos = VolumePriceAnalyzer.vwap_position(df)
        if vwap_pos == "above":
            signals.append({
                "type": "价格站上VWAP",
                "direction": "buy",
                "strength": "weak",
                "description": "当前价格位于VWAP上方，多头占优"
            })
        elif vwap_pos == "below":
            signals.append({
                "type": "价格跌破VWAP",
                "direction": "sell",
                "strength": "weak",
                "description": "当前价格位于VWAP下方，空头占优"
            })

        return signals