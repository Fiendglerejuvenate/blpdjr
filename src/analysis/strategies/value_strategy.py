# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
价值投资策略

基于估值指标筛选价值型股票
"""

from typing import Dict, Any, Optional
import pandas as pd
import numpy as np

from src.analysis.strategies.base import BaseStrategy
from src.utils.logger import get_logger

logger = get_logger(__name__)


class ValueStrategy(BaseStrategy):
    """
    价值投资策略

    筛选条件：
    - PE < 行业中位数（或指定阈值）
    - PB < 行业中位数（或指定阈值）
    - ROE > 阈值（如有财务数据）
    - 股息率 > 阈值（如有财务数据）

    评分标准：
    - 低PE得分高
    - 低PB得分高
    - 高ROE得分高
    - 高股息率得分高
    """

    def __init__(
        self,
        pe_max: Optional[float] = None,
        pb_max: Optional[float] = None,
        roe_min: Optional[float] = None,
        dividend_yield_min: Optional[float] = None,
        name: str = "ValueStrategy",
        description: str = "价值投资策略，筛选低估值的优质股票"
    ):
        """
        初始化价值策略

        Args:
            pe_max: PE上限（None表示使用行业均值）
            pb_max: PB上限
            roe_min: ROE下限
            dividend_yield_min: 股息率下限
            name: 策略名称
            description: 策略描述
        """
        super().__init__(name, description)
        self.pe_max = pe_max
        self.pb_max = pb_max
        self.roe_min = roe_min
        self.dividend_yield_min = dividend_yield_min

    def screen(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        筛选价值型股票

        Args:
            data: 股票数据DataFrame

        Returns:
            筛选后的股票
        """
        if data.empty:
            return pd.DataFrame()

        result = data.copy()

        # 获取PE阈值
        pe_threshold = self.pe_max
        if pe_threshold is None and "pe" in result.columns:
            # 使用行业PE中位数作为阈值
            valid_pe = result["pe"].dropna()
            valid_pe = valid_pe[valid_pe > 0]  # 排除负PE
            if not valid_pe.empty:
                pe_threshold = valid_pe.median()

        # PE筛选
        if pe_threshold is not None and "pe" in result.columns:
            result = result[(result["pe"] <= pe_threshold) & (result["pe"] > 0)]

        # 获取PB阈值
        pb_threshold = self.pb_max
        if pb_threshold is None and "pb" in result.columns:
            valid_pb = result["pb"].dropna()
            valid_pb = valid_pb[valid_pb > 0]
            if not valid_pb.empty:
                pb_threshold = valid_pb.median()

        # PB筛选
        if pb_threshold is not None and "pb" in result.columns:
            result = result[(result["pb"] <= pb_threshold) & (result["pb"] > 0)]

        # ROE筛选
        if self.roe_min is not None and "roe" in result.columns:
            result = result[result["roe"] >= self.roe_min]

        # 股息率筛选
        if self.dividend_yield_min is not None and "dividend_yield" in result.columns:
            result = result[result["dividend_yield"] >= self.dividend_yield_min]

        logger.info(f"价值策略筛选: 从 {len(data)} 只股票中筛选出 {len(result)} 只")

        return result

    def score(self, data: pd.DataFrame) -> pd.Series:
        """
        对股票进行价值评分

        评分逻辑：
        - PE越低分数越高（0-30分）
        - PB越低分数越高（0-25分）
        - ROE越高分数越高（0-25分）
        - 股息率越高分数越高（0-20分）

        Args:
            data: 股票数据DataFrame

        Returns:
            评分Series
        """
        if data.empty:
            return pd.Series(dtype=float)

        scores = pd.Series(50.0, index=data.index)  # 基础分50

        # PE评分（越低越好）
        if "pe" in data.columns:
            pe = data["pe"]
            valid_pe = pe[pe > 0]
            if not valid_pe.empty:
                # PE倒数作为评分基础，归一化到0-30
                pe_score = 1 / valid_pe
                pe_score = self._normalize_score(pe_score, 0, 30)
                scores = scores.add(pe_score, fill_value=0)

        # PB评分（越低越好）
        if "pb" in data.columns:
            pb = data["pb"]
            valid_pb = pb[pb > 0]
            if not valid_pb.empty:
                pb_score = 1 / valid_pb
                pb_score = self._normalize_score(pb_score, 0, 25)
                scores = scores.add(pb_score, fill_value=0)

        # ROE评分（越高越好）
        if "roe" in data.columns:
            roe = data["roe"]
            valid_roe = roe.dropna()
            if not valid_roe.empty:
                roe_score = self._normalize_score(valid_roe, 0, 25)
                scores = scores.add(roe_score, fill_value=0)

        # 股息率评分（越高越好）
        if "dividend_yield" in data.columns:
            div = data["dividend_yield"]
            valid_div = div.dropna()
            if not valid_div.empty:
                div_score = self._normalize_score(valid_div, 0, 20)
                scores = scores.add(div_score, fill_value=0)

        # 限制分数范围
        scores = scores.clip(0, 100)

        return scores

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


class LowPEStrategy(ValueStrategy):
    """
    低PE策略

    专门筛选低PE股票
    """

    def __init__(self, pe_max: float = 15):
        super().__init__(
            pe_max=pe_max,
            name="LowPEStrategy",
            description=f"低PE策略，筛选PE低于{pe_max}的股票"
        )


class LowPBStrategy(ValueStrategy):
    """
    低PB策略

    专门筛选低PB股票
    """

    def __init__(self, pb_max: float = 1.5):
        super().__init__(
            pb_max=pb_max,
            name="LowPBStrategy",
            description=f"低PB策略，筛选PB低于{pb_max}的股票"
        )


class HighDividendStrategy(ValueStrategy):
    """
    高股息策略

    筛选高股息率股票
    """

    def __init__(self, dividend_yield_min: float = 3.0):
        """
        Args:
            dividend_yield_min: 股息率下限，单位百分数（3.0 表示 3%）
        """
        super().__init__(
            dividend_yield_min=dividend_yield_min,
            name="HighDividendStrategy",
            description=f"高股息策略，筛选股息率高于{dividend_yield_min}%的股票"
        )