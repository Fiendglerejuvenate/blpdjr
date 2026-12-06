"""
成长性策略

基于财务指标筛选成长型股票
"""

from typing import Dict, Any, Optional
import pandas as pd
import numpy as np

from src.analysis.strategies.base import BaseStrategy
from src.utils.logger import get_logger

logger = get_logger(__name__)


class GrowthStrategy(BaseStrategy):
    """
    成长性策略

    筛选条件：
    - 营收增长率 > 阈值
    - 净利润增长率 > 阈值
    - PEG指标（PE / 净利润增长率） < 阈值

    评分标准：
    - 营收增长率
    - 净利润增长率
    - PEG指标
    """

    def __init__(
        self,
        revenue_growth_min: Optional[float] = None,
        profit_growth_min: Optional[float] = None,
        peg_max: Optional[float] = None,
        name: str = "GrowthStrategy",
        description: str = "成长性策略，筛选高增长的股票"
    ):
        """
        初始化成长策略

        Args:
            revenue_growth_min: 营收增长率下限
            profit_growth_min: 净利润增长率下限
            peg_max: PEG上限
            name: 策略名称
            description: 策略描述
        """
        super().__init__(name, description)
        self.revenue_growth_min = revenue_growth_min
        self.profit_growth_min = profit_growth_min
        self.peg_max = peg_max

    def screen(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        筛选成长型股票

        Args:
            data: 股票数据DataFrame

        Returns:
            筛选后的股票
        """
        if data.empty:
            return pd.DataFrame()

        result = data.copy()

        # 营收增长率筛选
        if self.revenue_growth_min is not None and "revenue_growth" in result.columns:
            result = result[result["revenue_growth"] >= self.revenue_growth_min]

        # 净利润增长率筛选
        if self.profit_growth_min is not None and "profit_growth" in result.columns:
            result = result[result["profit_growth"] >= self.profit_growth_min]

        # PEG筛选
        if self.peg_max is not None and "pe" in result.columns and "profit_growth" in result.columns:
            # 计算PEG
            peg = result["pe"] / result["profit_growth"].replace(0, np.nan)
            result = result[peg <= self.peg_max]

        logger.info(f"成长策略筛选: 从 {len(data)} 只股票中筛选出 {len(result)} 只")

        return result

    def score(self, data: pd.DataFrame) -> pd.Series:
        """
        对股票进行成长性评分

        评分逻辑：
        - 营收增长率（0-35分）
        - 净利润增长率（0-35分）
        - PEG指标（0-30分，越低越好）

        Args:
            data: 股票数据DataFrame

        Returns:
            评分Series
        """
        if data.empty:
            return pd.Series(dtype=float)

        scores = pd.Series(0.0, index=data.index)

        # 营收增长率评分
        if "revenue_growth" in data.columns:
            rev_growth = data["revenue_growth"]
            valid_rev = rev_growth.dropna()
            if not valid_rev.empty:
                rev_score = self._normalize_score(valid_rev, 0, 35)
                scores = scores.add(rev_score, fill_value=0)

        # 净利润增长率评分
        if "profit_growth" in data.columns:
            profit_growth = data["profit_growth"]
            valid_profit = profit_growth.dropna()
            if not valid_profit.empty:
                profit_score = self._normalize_score(valid_profit, 0, 35)
                scores = scores.add(profit_score, fill_value=0)

        # PEG评分
        if "pe" in data.columns and "profit_growth" in data.columns:
            peg = data["pe"] / data["profit_growth"].replace(0, np.nan)
            valid_peg = peg.dropna()
            if not valid_peg.empty:
                # PEG越低越好，取倒数
                peg_score = 1 / valid_peg
                peg_score = self._normalize_score(peg_score, 0, 30)
                scores = scores.add(peg_score, fill_value=0)

        return scores.clip(0, 100)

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


class HighGrowthStrategy(GrowthStrategy):
    """
    高增长策略

    筛选营收和利润双高增长的股票
    """

    def __init__(self, growth_min: float = 30.0):
        """
        Args:
            growth_min: 增长率下限，单位百分数（30.0 表示 30%）。
                        注意财务指标表的 revenue_growth / profit_growth 列入库即为百分数。
        """
        super().__init__(
            revenue_growth_min=growth_min,
            profit_growth_min=growth_min,
            name="HighGrowthStrategy",
            description=f"高增长策略，筛选增长率超过{growth_min}%的股票"
        )


class ReasonablePEGStrategy(GrowthStrategy):
    """
    合理PEG策略

    筛选PEG合理的成长股
    """

    def __init__(self, peg_max: float = 1.0):
        super().__init__(
            peg_max=peg_max,
            name="ReasonablePEGStrategy",
            description=f"合理PEG策略，筛选PEG低于{peg_max}的成长股"
        )