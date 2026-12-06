"""
趋势跟踪策略

基于技术指标筛选趋势向上的股票
"""

from typing import Dict, Any, Optional, List
import pandas as pd
import numpy as np

from src.analysis.strategies.base import BaseStrategy
from src.analysis.indicators import TechnicalIndicators
from src.utils.logger import get_logger

logger = get_logger(__name__)


class TrendStrategy(BaseStrategy):
    """
    趋势跟踪策略

    筛选条件：
    - 股价站上MA20
    - MA5 > MA10 > MA20（多头排列）
    - MACD金叉或DIF > 0
    - 近期涨幅居前（可选）

    评分标准：
    - 多头排列程度
    - MACD强度
    - 近期涨幅
    """

    def __init__(
        self,
        require_ma_alignment: bool = True,
        require_macd_positive: bool = True,
        min_price_above_ma20: bool = True,
        lookback_days: int = 20,
        name: str = "TrendStrategy",
        description: str = "趋势跟踪策略，筛选趋势向上的股票"
    ):
        """
        初始化趋势策略

        Args:
            require_ma_alignment: 是否要求均线多头排列
            require_macd_positive: 是否要求MACD为正
            min_price_above_ma20: 是否要求股价站上MA20
            lookback_days: 回溯天数
            name: 策略名称
            description: 策略描述
        """
        super().__init__(name, description)
        self.require_ma_alignment = require_ma_alignment
        self.require_macd_positive = require_macd_positive
        self.min_price_above_ma20 = min_price_above_ma20
        self.lookback_days = lookback_days

    def screen(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        筛选趋势向上的股票

        Args:
            data: 股票数据DataFrame
                需要包含技术指标列（MA5, MA10, MA20, DIF, DEA等）
                或者包含OHLC数据用于计算

        Returns:
            筛选后的股票
        """
        if data.empty:
            return pd.DataFrame()

        result = data.copy()

        # 如果没有技术指标，需要计算
        if "MA20" not in result.columns:
            # 检查是否有OHLC数据
            if all(col in result.columns for col in ["open", "high", "low", "close"]):
                # 按股票分组计算技术指标（长表格式：一只股票多行）
                code_col = None
                for candidate in ("code", "symbol"):
                    if candidate in result.columns:
                        code_col = candidate
                        break

                if code_col:
                    result = self._calculate_indicators_by_symbol(result, code_col)
                else:
                    result = TechnicalIndicators.add_all_indicators(result)
            else:
                logger.warning(
                    "数据缺少技术指标且无法计算：趋势策略需要 open/high/low/close 历史序列。"
                    "单日截面数据（仅 close）不足以计算 MA/MACD，请使用 get_market_history 取数。"
                )
                return pd.DataFrame()

        # 股价站上MA20
        if self.min_price_above_ma20 and "MA20" in result.columns:
            result = result[result["close"] > result["MA20"]]

        # 均线多头排列
        if self.require_ma_alignment:
            if all(col in result.columns for col in ["MA5", "MA10", "MA20"]):
                result = result[(result["MA5"] > result["MA10"]) &
                               (result["MA10"] > result["MA20"])]

        # MACD为正或金叉
        if self.require_macd_positive and "DIF" in result.columns:
            result = result[result["DIF"] > 0]

        logger.info(f"趋势策略筛选: 从 {len(data)} 只股票中筛选出 {len(result)} 只")

        return result

    def score(self, data: pd.DataFrame) -> pd.Series:
        """
        对股票进行趋势评分

        评分逻辑：
        - MA排列程度（0-30分）
        - MACD强度（0-25分）
        - 近期涨幅（0-25分）
        - 价格相对位置（0-20分）

        Args:
            data: 股票数据DataFrame

        Returns:
            评分Series
        """
        if data.empty:
            return pd.Series(dtype=float)

        scores = pd.Series(0.0, index=data.index)

        # MA排列评分
        if all(col in data.columns for col in ["MA5", "MA10", "MA20", "MA60"]):
            # 计算均线间距（越密集说明趋势越强）
            ma5 = data["MA5"]
            ma10 = data["MA10"]
            ma20 = data["MA20"]
            ma60 = data.get("MA60")

            # 多头排列加分
            alignment_score = pd.Series(0.0, index=data.index)

            # MA5 > MA10
            alignment_score += ((ma5 > ma10) * 10).fillna(0)
            # MA10 > MA20
            alignment_score += ((ma10 > ma20) * 10).fillna(0)
            # MA20 > MA60
            if ma60 is not None:
                alignment_score += ((ma20 > ma60) * 10).fillna(0)

            scores += alignment_score

        # MACD强度评分
        if all(col in data.columns for col in ["DIF", "DEA", "MACD"]):
            dif = data["DIF"]
            dea = data["DEA"]
            macd = data["MACD"]

            # DIF > 0 加分
            macd_score = ((dif > 0) * 10).fillna(0)
            # DIF > DEA 加分
            macd_score += ((dif > dea) * 10).fillna(0)
            # MACD柱为正加分
            macd_score += ((macd > 0) * 5).fillna(0)

            scores += macd_score

        # 近期涨幅评分
        if "pct_change" in data.columns or "close" in data.columns:
            if "pct_change" in data.columns:
                # 使用当日涨跌幅
                pct = data["pct_change"].fillna(0)
                # 涨幅越大分数越高
                pct_score = self._normalize_score(pct, 0, 25)
                scores = scores.add(pct_score, fill_value=0)

        # 价格相对位置评分
        if all(col in data.columns for col in ["close", "BOLL_UPPER", "BOLL_LOWER"]):
            close = data["close"]
            upper = data["BOLL_UPPER"]
            lower = data["BOLL_LOWER"]

            # 计算价格在布林带中的位置
            position = (close - lower) / (upper - lower)
            # 位置越高分数越高
            pos_score = self._normalize_score(position.fillna(0.5), 0, 20)
            scores = scores.add(pos_score, fill_value=0)

        return scores.clip(0, 100)

    def _calculate_indicators_by_symbol(
        self, df: pd.DataFrame, code_col: str = "code"
    ) -> pd.DataFrame:
        """
        按股票代码分组计算技术指标，并只保留每只股票的**最后一行**

        输入是长表（一只股票多行），输出是截面（一只股票一行），
        这样才能直接进入后续的横截面筛选逻辑。

        Args:
            df: 包含多只股票历史数据的长表
            code_col: 股票代码列名（code 或 symbol）

        Returns:
            每只股票一行的截面 DataFrame，附带 MA/MACD 等指标
        """
        result_list = []

        for code, stock_df in df.groupby(code_col, sort=False):
            stock_df = stock_df.sort_values("date").copy() if "date" in stock_df.columns else stock_df.copy()
            if len(stock_df) < 2:
                continue
            stock_df = TechnicalIndicators.add_all_indicators(stock_df)
            # 只取最后一行：指标基于历史序列算出，但筛选是针对"当前"截面
            result_list.append(stock_df.iloc[[-1]])

        if not result_list:
            return pd.DataFrame()

        return pd.concat(result_list, ignore_index=True)

    def _normalize_score(self, series: pd.Series, min_val: float, max_val: float) -> pd.Series:
        """标准化评分"""
        if series.empty:
            return series

        s_min = series.min()
        s_max = series.max()

        if s_max == s_min:
            return pd.Series((min_val + max_val) / 2, index=series.index)

        normalized = (series - s_min) / (s_max - s_min) * (max_val - min_val) + min_val
        return normalized


class MAStrategy(TrendStrategy):
    """
    均线策略

    基于均线系统的趋势策略
    """

    def __init__(self, fast_period: int = 5, slow_period: int = 20):
        super().__init__(
            require_ma_alignment=True,
            require_macd_positive=False,
            name="MAStrategy",
            description=f"均线策略，筛选MA{fast_period}站上MA{slow_period}的股票"
        )
        self.fast_period = fast_period
        self.slow_period = slow_period


class MACDStrategy(TrendStrategy):
    """
    MACD策略

    基于MACD指标的趋势策略
    """

    def __init__(self, require_golden_cross: bool = False):
        super().__init__(
            require_ma_alignment=False,
            require_macd_positive=True,
            name="MACDStrategy",
            description="MACD策略，筛选MACD向上的股票"
        )
        self.require_golden_cross = require_golden_cross

    def screen(self, data: pd.DataFrame) -> pd.DataFrame:
        """筛选MACD金叉或向上的股票"""
        result = super().screen(data)

        if self.require_golden_cross and all(col in result.columns for col in ["DIF", "DEA"]):
            # 检测金叉（需要前一天的数据）
            # 简化处理：只筛选DIF > DEA的情况
            result = result[result["DIF"] > result["DEA"]]

        return result


class BreakoutStrategy(TrendStrategy):
    """
    突破策略

    筛选突破关键位置的股票
    """

    def __init__(
        self,
        breakout_type: str = "ma20",  # ma20, ma60, boll_upper, high_20
        name: str = "BreakoutStrategy",
        description: str = "突破策略，筛选突破关键位置的股票"
    ):
        super().__init__(
            require_ma_alignment=False,
            require_macd_positive=False,
            min_price_above_ma20=False,
            name=name,
            description=description
        )
        self.breakout_type = breakout_type

    def screen(self, data: pd.DataFrame) -> pd.DataFrame:
        """筛选突破股票"""
        if data.empty:
            return pd.DataFrame()

        result = data.copy()

        # 确保有技术指标
        if "MA20" not in result.columns:
            if all(col in result.columns for col in ["open", "high", "low", "close"]):
                result = TechnicalIndicators.add_all_indicators(result)
            else:
                return pd.DataFrame()

        # 根据突破类型筛选
        if self.breakout_type == "ma20":
            # 突破MA20
            if "MA20" in result.columns:
                prev_above = result["close"].shift(1) <= result["MA20"].shift(1)
                curr_above = result["close"] > result["MA20"]
                result = result[prev_above.fillna(False) & curr_above]

        elif self.breakout_type == "ma60":
            # 突破MA60
            if "MA60" in result.columns:
                prev_above = result["close"].shift(1) <= result["MA60"].shift(1)
                curr_above = result["close"] > result["MA60"]
                result = result[prev_above.fillna(False) & curr_above]

        elif self.breakout_type == "boll_upper":
            # 突破布林上轨
            if all(col in result.columns for col in ["close", "BOLL_UPPER"]):
                result = result[result["close"] > result["BOLL_UPPER"]]

        elif self.breakout_type == "high_20":
            # 创20日新高
            if "high" in result.columns:
                high_20 = result["high"].rolling(20).max()
                result = result[result["high"] >= high_20]

        logger.info(f"突破策略筛选({self.breakout_type}): 从 {len(data)} 只股票中筛选出 {len(result)} 只")

        return result