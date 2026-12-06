# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
K线形态识别模块

识别经典K线形态，包括反转形态、持续形态和信号形态
"""

from typing import Dict, List, Optional, Any
import pandas as pd
import numpy as np

from src.utils.logger import get_logger

logger = get_logger(__name__)


class PatternRecognizer:
    """
    K线形态识别器

    识别的经典形态包括：
    - 反转形态：锤子线、倒锤子、吞没形态、早晨之星/黄昏之星
    - 信号形态：十字星、长上/下影线
    - 持续形态：红三兵、三只乌鸦
    """

    @staticmethod
    def recognize_all(df: pd.DataFrame, lookback: int = 5) -> List[Dict[str, Any]]:
        """
        识别所有K线形态

        Args:
            df: OHLC数据DataFrame
            lookback: 回溯天数

        Returns:
            识别到的形态列表
        """
        if len(df) < lookback:
            return []

        patterns = []

        # 获取最近的数据
        recent_df = df.tail(lookback).copy()

        # 逐个识别形态
        pattern_funcs = [
            ("锤子线", PatternRecognizer.hammer),
            ("倒锤子", PatternRecognizer.inverted_hammer),
            ("看涨吞没", PatternRecognizer.bullish_engulfing),
            ("看跌吞没", PatternRecognizer.bearish_engulfing),
            ("早晨之星", PatternRecognizer.morning_star),
            ("黄昏之星", PatternRecognizer.evening_star),
            ("十字星", PatternRecognizer.doji),
            ("长上影线", PatternRecognizer.long_upper_shadow),
            ("长下影线", PatternRecognizer.long_lower_shadow),
            ("红三兵", PatternRecognizer.three_white_soldiers),
            ("三只乌鸦", PatternRecognizer.three_black_crows),
            ("射击之星", PatternRecognizer.shooting_star),
            ("看涨孕育", PatternRecognizer.bullish_harami),
            ("看跌孕育", PatternRecognizer.bearish_harami),
        ]

        for pattern_name, pattern_func in pattern_funcs:
            try:
                result = pattern_func(df)
                if result is not None and not result.empty:
                    # 获取最近的形态信号
                    latest_signal = result.iloc[-1]
                    if latest_signal:
                        patterns.append({
                            "name": pattern_name,
                            "signal": "buy" if "看涨" in pattern_name or "锤子" in pattern_name or "早晨" in pattern_name or "红三兵" in pattern_name else "sell" if "看跌" in pattern_name or "黄昏" in pattern_name or "乌鸦" in pattern_name or "射击" in pattern_name else "neutral",
                            "strength": PatternRecognizer._calculate_pattern_strength(df, pattern_name),
                            "description": PatternRecognizer._get_pattern_description(pattern_name),
                            "date": df.index[-1] if isinstance(df.index[-1], str) else str(df.iloc[-1].get("date", "")) if "date" in df.columns else "",
                        })
            except Exception as e:
                logger.debug(f"识别形态 {pattern_name} 时出错: {e}")
                continue

        return patterns

    @staticmethod
    def hammer(df: pd.DataFrame) -> pd.Series:
        """
        锤子线识别

        特征：
        - 实体较小，位于K线上部
        - 下影线较长（至少是实体的2倍）
        - 上影线很短或没有

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现锤子线
        """
        if len(df) == 0:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        high_price = df["high"]
        low_price = df["low"]

        # 计算实体大小
        body = abs(close_price - open_price)
        # 计算上下影线
        upper_shadow = high_price - np.maximum(open_price, close_price)
        lower_shadow = np.minimum(open_price, close_price) - low_price

        # 锤子线条件
        # 1. 实体较小（相对于全天波动）
        total_range = high_price - low_price
        small_body = body <= total_range * 0.3

        # 2. 下影线至少是实体的2倍
        long_lower_shadow = (lower_shadow >= body * 2) & (body > 0)

        # 3. 上影线很短
        short_upper_shadow = upper_shadow <= body * 0.5

        # 4. 处于下跌趋势中（可选，这里简化处理）
        is_hammer = small_body & long_lower_shadow & short_upper_shadow

        return is_hammer

    @staticmethod
    def inverted_hammer(df: pd.DataFrame) -> pd.Series:
        """
        倒锤子识别

        特征：
        - 实体较小，位于K线下部
        - 上影线较长（至少是实体的2倍）
        - 下影线很短或没有

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现倒锤子
        """
        if len(df) == 0:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        high_price = df["high"]
        low_price = df["low"]

        body = abs(close_price - open_price)
        upper_shadow = high_price - np.maximum(open_price, close_price)
        lower_shadow = np.minimum(open_price, close_price) - low_price

        total_range = high_price - low_price
        small_body = body <= total_range * 0.3
        long_upper_shadow = (upper_shadow >= body * 2) & (body > 0)
        short_lower_shadow = lower_shadow <= body * 0.5

        is_inverted_hammer = small_body & long_upper_shadow & short_lower_shadow

        return is_inverted_hammer

    @staticmethod
    def bullish_engulfing(df: pd.DataFrame) -> pd.Series:
        """
        看涨吞没形态识别

        特征：
        - 两根K线组成
        - 第一根是阴线，第二根是阳线
        - 第二根K线实体完全包含第一根K线实体

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现看涨吞没
        """
        if len(df) < 2:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]

        # 第一根K线（前一天）
        prev_open = open_price.shift(1)
        prev_close = close_price.shift(1)

        # 第一根是阴线
        prev_bearish = prev_close < prev_open

        # 第二根是阳线
        curr_bullish = close_price > open_price

        # 第二根实体包含第一根实体
        engulfing = (open_price <= prev_close) & (close_price >= prev_open)

        is_bullish_engulfing = prev_bearish & curr_bullish & engulfing

        return is_bullish_engulfing.fillna(False)

    @staticmethod
    def bearish_engulfing(df: pd.DataFrame) -> pd.Series:
        """
        看跌吞没形态识别

        特征：
        - 两根K线组成
        - 第一根是阳线，第二根是阴线
        - 第二根K线实体完全包含第一根K线实体

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现看跌吞没
        """
        if len(df) < 2:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]

        prev_open = open_price.shift(1)
        prev_close = close_price.shift(1)

        # 第一根是阳线
        prev_bullish = prev_close > prev_open

        # 第二根是阴线
        curr_bearish = close_price < open_price

        # 第二根实体包含第一根实体
        engulfing = (open_price >= prev_close) & (close_price <= prev_open)

        is_bearish_engulfing = prev_bullish & curr_bearish & engulfing

        return is_bearish_engulfing.fillna(False)

    @staticmethod
    def morning_star(df: pd.DataFrame) -> pd.Series:
        """
        早晨之星识别

        特征：
        - 三根K线组成
        - 第一根是长阴线
        - 第二根是小实体（十字星或小K线），向下跳空
        - 第三根是长阳线，向上跳空

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现早晨之星
        """
        if len(df) < 3:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        high_price = df["high"]
        low_price = df["low"]

        # 第一根：长阴线
        first_open = open_price.shift(2)
        first_close = close_price.shift(2)
        first_body = abs(first_close - first_open)
        first_bearish = first_close < first_open
        first_long_body = first_body > (high_price.shift(2) - low_price.shift(2)) * 0.6

        # 第二根：小实体
        second_open = open_price.shift(1)
        second_close = close_price.shift(1)
        second_body = abs(second_close - second_open)
        second_small_body = second_body < first_body * 0.3
        second_gap_down = np.minimum(second_open, second_close) < first_close

        # 第三根：长阳线
        third_open = open_price
        third_close = close_price
        third_body = abs(third_close - third_open)
        third_bullish = third_close > third_open
        third_long_body = third_body > (high_price - low_price) * 0.6
        third_closes_above = third_close > (first_open + first_close) / 2

        is_morning_star = (first_bearish & first_long_body &
                          second_small_body & second_gap_down &
                          third_bullish & third_long_body & third_closes_above)

        return is_morning_star.fillna(False)

    @staticmethod
    def evening_star(df: pd.DataFrame) -> pd.Series:
        """
        黄昏之星识别

        特征：
        - 三根K线组成
        - 第一根是长阳线
        - 第二根是小实体，向上跳空
        - 第三根是长阴线，向下跳空

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现黄昏之星
        """
        if len(df) < 3:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        high_price = df["high"]
        low_price = df["low"]

        # 第一根：长阳线
        first_open = open_price.shift(2)
        first_close = close_price.shift(2)
        first_body = abs(first_close - first_open)
        first_bullish = first_close > first_open
        first_long_body = first_body > (high_price.shift(2) - low_price.shift(2)) * 0.6

        # 第二根：小实体
        second_open = open_price.shift(1)
        second_close = close_price.shift(1)
        second_body = abs(second_close - second_open)
        second_small_body = second_body < first_body * 0.3
        second_gap_up = np.maximum(second_open, second_close) > first_close

        # 第三根：长阴线
        third_open = open_price
        third_close = close_price
        third_body = abs(third_close - third_open)
        third_bearish = third_close < third_open
        third_long_body = third_body > (high_price - low_price) * 0.6
        third_closes_below = third_close < (first_open + first_close) / 2

        is_evening_star = (first_bullish & first_long_body &
                          second_small_body & second_gap_up &
                          third_bearish & third_long_body & third_closes_below)

        return is_evening_star.fillna(False)

    @staticmethod
    def doji(df: pd.DataFrame, threshold: float = 0.1) -> pd.Series:
        """
        十字星识别

        特征：
        - 开盘价和收盘价几乎相等
        - 实体非常小

        Args:
            df: OHLC数据DataFrame
            threshold: 实体占全天波动的最大比例

        Returns:
            布尔Series，True表示出现十字星
        """
        if len(df) == 0:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        high_price = df["high"]
        low_price = df["low"]

        body = abs(close_price - open_price)
        total_range = high_price - low_price

        # 实体占全天波动的比例小于阈值
        is_doji = (body <= total_range * threshold) & (total_range > 0)

        return is_doji

    @staticmethod
    def long_upper_shadow(df: pd.DataFrame, threshold: float = 2.0) -> pd.Series:
        """
        长上影线识别

        特征：
        - 上影线至少是实体的threshold倍
        - 表示上方压力较大

        Args:
            df: OHLC数据DataFrame
            threshold: 上影线与实体的最小比值

        Returns:
            布尔Series，True表示出现长上影线
        """
        if len(df) == 0:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        high_price = df["high"]

        body = abs(close_price - open_price)
        upper_shadow = high_price - np.maximum(open_price, close_price)

        has_long_upper_shadow = (upper_shadow >= body * threshold) & (body > 0)

        return has_long_upper_shadow

    @staticmethod
    def long_lower_shadow(df: pd.DataFrame, threshold: float = 2.0) -> pd.Series:
        """
        长下影线识别

        特征：
        - 下影线至少是实体的threshold倍
        - 表示下方支撑较强

        Args:
            df: OHLC数据DataFrame
            threshold: 下影线与实体的最小比值

        Returns:
            布尔Series，True表示出现长下影线
        """
        if len(df) == 0:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        low_price = df["low"]

        body = abs(close_price - open_price)
        lower_shadow = np.minimum(open_price, close_price) - low_price

        has_long_lower_shadow = (lower_shadow >= body * threshold) & (body > 0)

        return has_long_lower_shadow

    @staticmethod
    def three_white_soldiers(df: pd.DataFrame) -> pd.Series:
        """
        红三兵识别

        特征：
        - 连续三根阳线
        - 每根K线的收盘价都比前一根高
        - 每根K线的开盘价都在前一根实体内

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现红三兵
        """
        if len(df) < 3:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]

        # 三根都是阳线
        bullish_1 = close_price.shift(2) > open_price.shift(2)
        bullish_2 = close_price.shift(1) > open_price.shift(1)
        bullish_3 = close_price > open_price

        # 收盘价递增
        rising_closes = (close_price.shift(1) > close_price.shift(2)) & (close_price > close_price.shift(1))

        # 开盘价在前一根实体内
        open_in_body_2 = (open_price.shift(1) > open_price.shift(2)) & (open_price.shift(1) < close_price.shift(2))
        open_in_body_3 = (open_price > open_price.shift(1)) & (open_price < close_price.shift(1))

        is_three_white_soldiers = bullish_1 & bullish_2 & bullish_3 & rising_closes & open_in_body_2 & open_in_body_3

        return is_three_white_soldiers.fillna(False)

    @staticmethod
    def three_black_crows(df: pd.DataFrame) -> pd.Series:
        """
        三只乌鸦识别

        特征：
        - 连续三根阴线
        - 每根K线的收盘价都比前一根低
        - 每根K线的开盘价都在前一根实体内

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现三只乌鸦
        """
        if len(df) < 3:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]

        # 三根都是阴线
        bearish_1 = close_price.shift(2) < open_price.shift(2)
        bearish_2 = close_price.shift(1) < open_price.shift(1)
        bearish_3 = close_price < open_price

        # 收盘价递减
        falling_closes = (close_price.shift(1) < close_price.shift(2)) & (close_price < close_price.shift(1))

        # 开盘价在前一根实体内
        open_in_body_2 = (open_price.shift(1) < open_price.shift(2)) & (open_price.shift(1) > close_price.shift(2))
        open_in_body_3 = (open_price < open_price.shift(1)) & (open_price > close_price.shift(1))

        is_three_black_crows = bearish_1 & bearish_2 & bearish_3 & falling_closes & open_in_body_2 & open_in_body_3

        return is_three_black_crows.fillna(False)

    @staticmethod
    def shooting_star(df: pd.DataFrame) -> pd.Series:
        """
        射击之星识别

        特征：
        - 实体较小，位于K线下部
        - 上影线较长（至少是实体的2倍）
        - 下影线很短或没有
        - 出现在上涨趋势中

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现射击之星
        """
        if len(df) == 0:
            return pd.Series(dtype=bool)

        # 射击之星形态与倒锤子相同，但出现在上涨趋势中
        is_inverted_hammer = PatternRecognizer.inverted_hammer(df)

        # 检查是否在上涨趋势中（简化处理：检查前几天的涨幅）
        if len(df) >= 5:
            close_price = df["close"]
            prev_close = close_price.shift(5)
            uptrend = (close_price > prev_close) & (close_price - prev_close) / prev_close > 0.05
            return is_inverted_hammer & uptrend.fillna(False)

        return is_inverted_hammer

    @staticmethod
    def bullish_harami(df: pd.DataFrame) -> pd.Series:
        """
        看涨孕育形态识别

        特征：
        - 两根K线组成
        - 第一根是长阴线
        - 第二根是小阳线，实体完全在第一根实体内

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现看涨孕育
        """
        if len(df) < 2:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        high_price = df["high"]
        low_price = df["low"]

        prev_open = open_price.shift(1)
        prev_close = close_price.shift(1)
        prev_range = high_price.shift(1) - low_price.shift(1)

        # 第一根是长阴线
        prev_bearish = prev_close < prev_open
        prev_body = abs(prev_close - prev_open)
        prev_long = prev_body > prev_range * 0.6

        # 第二根是小阳线
        curr_bullish = close_price > open_price
        curr_body = abs(close_price - open_price)
        curr_small = curr_body < prev_body * 0.5

        # 第二根实体在第一根实体内
        inside = (np.maximum(open_price, close_price) < np.maximum(prev_open, prev_close)) & \
                 (np.minimum(open_price, close_price) > np.minimum(prev_open, prev_close))

        is_bullish_harami = prev_bearish & prev_long & curr_bullish & curr_small & inside

        return is_bullish_harami.fillna(False)

    @staticmethod
    def bearish_harami(df: pd.DataFrame) -> pd.Series:
        """
        看跌孕育形态识别

        特征：
        - 两根K线组成
        - 第一根是长阳线
        - 第二根是小阴线，实体完全在第一根实体内

        Args:
            df: OHLC数据DataFrame

        Returns:
            布尔Series，True表示出现看跌孕育
        """
        if len(df) < 2:
            return pd.Series(dtype=bool)

        open_price = df["open"]
        close_price = df["close"]
        high_price = df["high"]
        low_price = df["low"]

        prev_open = open_price.shift(1)
        prev_close = close_price.shift(1)
        prev_range = high_price.shift(1) - low_price.shift(1)

        # 第一根是长阳线
        prev_bullish = prev_close > prev_open
        prev_body = abs(prev_close - prev_open)
        prev_long = prev_body > prev_range * 0.6

        # 第二根是小阴线
        curr_bearish = close_price < open_price
        curr_body = abs(close_price - open_price)
        curr_small = curr_body < prev_body * 0.5

        # 第二根实体在第一根实体内
        inside = (np.maximum(open_price, close_price) < np.maximum(prev_open, prev_close)) & \
                 (np.minimum(open_price, close_price) > np.minimum(prev_open, prev_close))

        is_bearish_harami = prev_bullish & prev_long & curr_bearish & curr_small & inside

        return is_bearish_harami.fillna(False)

    @staticmethod
    def _calculate_pattern_strength(df: pd.DataFrame, pattern_name: str) -> str:
        """
        计算形态强度

        Args:
            df: OHLC数据DataFrame
            pattern_name: 形态名称

        Returns:
            强度描述：strong/medium/weak
        """
        # 反转形态通常较强
        strong_patterns = ["早晨之星", "黄昏之星", "看涨吞没", "看跌吞没", "红三兵", "三只乌鸦"]
        medium_patterns = ["锤子线", "倒锤子", "射击之星", "看涨孕育", "看跌孕育"]

        if pattern_name in strong_patterns:
            return "strong"
        elif pattern_name in medium_patterns:
            return "medium"
        else:
            return "weak"

    @staticmethod
    def _get_pattern_description(pattern_name: str) -> str:
        """
        获取形态描述

        Args:
            pattern_name: 形态名称

        Returns:
            形态描述字符串
        """
        descriptions = {
            "锤子线": "锤子线形态，下影线较长，表示下方支撑较强，可能是见底信号",
            "倒锤子": "倒锤子形态，上影线较长，实体在下部，可能是反转信号",
            "看涨吞没": "看涨吞没形态，阳线吞没前一根阴线，是较强的买入信号",
            "看跌吞没": "看跌吞没形态，阴线吞没前一根阳线，是较强的卖出信号",
            "早晨之星": "早晨之星形态，三根K线组成的底部反转信号，看涨",
            "黄昏之星": "黄昏之星形态，三根K线组成的顶部反转信号，看跌",
            "十字星": "十字星形态，开盘价与收盘价接近，表示多空力量均衡",
            "长上影线": "长上影线形态，表示上方压力较大",
            "长下影线": "长下影线形态，表示下方支撑较强",
            "红三兵": "红三兵形态，连续三根阳线，是较强的上涨信号",
            "三只乌鸦": "三只乌鸦形态，连续三根阴线，是较强的下跌信号",
            "射击之星": "射击之星形态，出现在上涨趋势中，是反转信号",
            "看涨孕育": "看涨孕育形态，小阳线孕育在前一根大阴线内，可能见底",
            "看跌孕育": "看跌孕育形态，小阴线孕育在前一根大阳线内，可能见顶",
        }
        return descriptions.get(pattern_name, f"{pattern_name}形态")

    @staticmethod
    def get_pattern_summary(patterns: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        获取形态总结

        Args:
            patterns: 识别到的形态列表

        Returns:
            形态总结字典
        """
        if not patterns:
            return {
                "total": 0,
                "bullish_count": 0,
                "bearish_count": 0,
                "neutral_count": 0,
                "strong_signals": [],
                "summary": "未识别到明显K线形态"
            }

        bullish = [p for p in patterns if p["signal"] == "buy"]
        bearish = [p for p in patterns if p["signal"] == "sell"]
        neutral = [p for p in patterns if p["signal"] == "neutral"]
        strong = [p for p in patterns if p["strength"] == "strong"]

        # 生成总结
        if len(bullish) > len(bearish):
            trend = "偏多"
        elif len(bearish) > len(bullish):
            trend = "偏空"
        else:
            trend = "中性"

        summary = f"识别到{len(patterns)}个K线形态，看涨{len(bullish)}个，看跌{len(bearish)}个，整体{trend}"

        return {
            "total": len(patterns),
            "bullish_count": len(bullish),
            "bearish_count": len(bearish),
            "neutral_count": len(neutral),
            "strong_signals": [p["name"] for p in strong],
            "summary": summary,
            "trend_bias": trend
        }