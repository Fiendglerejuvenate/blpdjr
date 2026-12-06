# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
选股筛选器

整合数据适配器和选股策略，提供统一的选股接口
"""

from typing import Dict, Any, List, Optional, Union
from datetime import date
import pandas as pd
import numpy as np

from src.analysis.strategies.base import BaseStrategy
from src.analysis.strategies.value_strategy import ValueStrategy
from src.analysis.strategies.trend_strategy import TrendStrategy
from src.analysis.strategies.growth_strategy import GrowthStrategy
from src.utils.logger import get_logger

logger = get_logger(__name__)


class StockScreener:
    """
    选股筛选器

    功能：
    - 应用策略进行选股
    - 组合多个策略
    - 自定义条件筛选
    - 获取推荐股票
    """

    def __init__(self, adapter=None):
        """
        初始化选股筛选器

        Args:
            adapter: 数据适配器实例
        """
        self.adapter = adapter

    def screen(
        self,
        strategy: BaseStrategy,
        data: Optional[pd.DataFrame] = None,
        **kwargs
    ) -> pd.DataFrame:
        """
        使用策略筛选股票

        Args:
            strategy: 选股策略
            data: 股票数据（如果不提供，从适配器获取）
            **kwargs: 传递给数据获取方法的参数

        Returns:
            筛选后的股票DataFrame
        """
        if data is None:
            if self.adapter is None:
                raise ValueError("必须提供数据或数据适配器")
            data = self._get_market_data(**kwargs)

        if data.empty:
            logger.warning("数据为空，无法筛选")
            return pd.DataFrame()

        result = strategy.screen(data)

        # 添加评分
        if not result.empty:
            scores = strategy.score(result)
            result = result.copy()
            result["strategy_score"] = scores

            # 按评分排序
            result = result.sort_values("strategy_score", ascending=False)

        return result

    def screen_multi(
        self,
        strategies: List[BaseStrategy],
        weights: Optional[List[float]] = None,
        data: Optional[pd.DataFrame] = None,
        mode: str = "union",
        **kwargs
    ) -> pd.DataFrame:
        """
        使用多个策略筛选股票

        Args:
            strategies: 策略列表
            weights: 各策略权重
            data: 股票数据
            mode: 组合模式 - union(并集) / intersection(交集) / weighted(加权)
            **kwargs: 其他参数

        Returns:
            筛选后的股票DataFrame
        """
        if data is None:
            if self.adapter is None:
                raise ValueError("必须提供数据或数据适配器")
            data = self._get_market_data(**kwargs)

        if data.empty:
            return pd.DataFrame()

        if weights is None:
            weights = [1.0 / len(strategies)] * len(strategies)

        results = []
        all_scores = pd.DataFrame(index=data.index)

        for i, strategy in enumerate(strategies):
            screened = strategy.screen(data)
            scores = strategy.score(data)

            results.append(screened)
            all_scores[f"strategy_{i}"] = scores

        # 根据模式组合结果
        if mode == "union":
            # 并集：出现在任一策略结果中的股票
            all_indices = set()
            for r in results:
                all_indices.update(r.index)
            final_result = data.loc[list(all_indices)]

        elif mode == "intersection":
            # 交集：出现在所有策略结果中的股票
            if results:
                common_indices = set(results[0].index)
                for r in results[1:]:
                    common_indices &= set(r.index)
                final_result = data.loc[list(common_indices)]
            else:
                final_result = pd.DataFrame()

        elif mode == "weighted":
            # 加权：计算综合评分
            weighted_score = sum(
                all_scores[f"strategy_{i}"] * weights[i]
                for i in range(len(strategies))
            )
            data["combined_score"] = weighted_score
            # 选择评分前N的股票
            final_result = data.sort_values("combined_score", ascending=False)
            final_result = final_result.head(100)

        else:
            raise ValueError(f"未知的组合模式: {mode}")

        # 计算综合评分
        if not final_result.empty:
            final_result = final_result.copy()
            if mode == "weighted":
                # 已经有combined_score
                pass
            else:
                # 计算综合评分
                weighted_score = sum(
                    all_scores.loc[final_result.index, f"strategy_{i}"] * weights[i]
                    for i in range(len(strategies))
                )
                final_result["combined_score"] = weighted_score
                final_result = final_result.sort_values("combined_score", ascending=False)

        return final_result

    def custom_screen(
        self,
        conditions: Dict[str, Any],
        data: Optional[pd.DataFrame] = None,
        **kwargs
    ) -> pd.DataFrame:
        """
        自定义条件筛选

        Args:
            conditions: 筛选条件字典，支持：
                - pe_range: PE范围 (min, max)
                - pb_range: PB范围 (min, max)
                - price_range: 价格范围 (min, max)
                - volume_range: 成交量范围 (min, max)
                - pct_change_range: 涨跌幅范围 (min, max)
                - turnover_range: 换手率范围 (min, max)
                - custom: 自定义筛选函数
            data: 股票数据
            **kwargs: 其他参数

        Returns:
            筛选后的股票DataFrame
        """
        if data is None:
            if self.adapter is None:
                raise ValueError("必须提供数据或数据适配器")
            data = self._get_market_data(**kwargs)

        if data.empty:
            return pd.DataFrame()

        result = data.copy()

        # PE范围
        if "pe_range" in conditions and "pe" in result.columns:
            pe_min, pe_max = conditions["pe_range"]
            if pe_min is not None:
                result = result[result["pe"] >= pe_min]
            if pe_max is not None:
                result = result[result["pe"] <= pe_max]

        # PB范围
        if "pb_range" in conditions and "pb" in result.columns:
            pb_min, pb_max = conditions["pb_range"]
            if pb_min is not None:
                result = result[result["pb"] >= pb_min]
            if pb_max is not None:
                result = result[result["pb"] <= pb_max]

        # 价格范围
        if "price_range" in conditions and "close" in result.columns:
            price_min, price_max = conditions["price_range"]
            if price_min is not None:
                result = result[result["close"] >= price_min]
            if price_max is not None:
                result = result[result["close"] <= price_max]

        # 成交量范围
        if "volume_range" in conditions and "volume" in result.columns:
            vol_min, vol_max = conditions["volume_range"]
            if vol_min is not None:
                result = result[result["volume"] >= vol_min]
            if vol_max is not None:
                result = result[result["volume"] <= vol_max]

        # 涨跌幅范围
        if "pct_change_range" in conditions and "pct_change" in result.columns:
            pct_min, pct_max = conditions["pct_change_range"]
            if pct_min is not None:
                result = result[result["pct_change"] >= pct_min]
            if pct_max is not None:
                result = result[result["pct_change"] <= pct_max]

        # 换手率范围
        if "turnover_range" in conditions and ("turnover" in result.columns or "turnover_rate" in result.columns):
            turnover_col = "turnover" if "turnover" in result.columns else "turnover_rate"
            turn_min, turn_max = conditions["turnover_range"]
            if turn_min is not None:
                result = result[result[turnover_col] >= turn_min]
            if turn_max is not None:
                result = result[result[turnover_col] <= turn_max]

        # 自定义筛选函数
        if "custom" in conditions:
            custom_func = conditions["custom"]
            result = custom_func(result)

        return result

    def get_top_picks(
        self,
        n: int = 10,
        strategy: Optional[BaseStrategy] = None,
        data: Optional[pd.DataFrame] = None,
        **kwargs
    ) -> pd.DataFrame:
        """
        获取推荐股票

        Args:
            n: 推荐数量
            strategy: 选股策略（默认使用综合策略）
            data: 股票数据
            **kwargs: 其他参数

        Returns:
            推荐股票DataFrame
        """
        if strategy is None:
            # 使用默认综合策略
            strategy = self._get_default_strategy()

        result = self.screen(strategy, data, **kwargs)

        if len(result) > n:
            result = result.head(n)

        return result

    def get_sector_leaders(
        self,
        sector_col: str = "industry",
        top_n: int = 3,
        data: Optional[pd.DataFrame] = None,
        **kwargs
    ) -> pd.DataFrame:
        """
        获取板块龙头股

        Args:
            sector_col: 板块列名
            top_n: 每个板块选取数量
            data: 股票数据
            **kwargs: 其他参数

        Returns:
            板块龙头股DataFrame
        """
        if data is None:
            if self.adapter is None:
                raise ValueError("必须提供数据或数据适配器")
            data = self._get_market_data(**kwargs)

        if data.empty or sector_col not in data.columns:
            return pd.DataFrame()

        leaders = []

        for sector in data[sector_col].unique():
            if pd.isna(sector):
                continue

            sector_data = data[data[sector_col] == sector]

            # 按市值或成交量排序，取前N
            if "amount" in sector_data.columns:
                sector_data = sector_data.sort_values("amount", ascending=False)
            elif "volume" in sector_data.columns:
                sector_data = sector_data.sort_values("volume", ascending=False)

            leaders.append(sector_data.head(top_n))

        if leaders:
            return pd.concat(leaders, ignore_index=True)
        return pd.DataFrame()

    def get_undervalued(
        self,
        data: Optional[pd.DataFrame] = None,
        pe_max: float = 20,
        pb_max: float = 2.0,
        **kwargs
    ) -> pd.DataFrame:
        """
        获取低估股票

        Args:
            data: 股票数据
            pe_max: PE上限
            pb_max: PB上限
            **kwargs: 其他参数

        Returns:
            低估股票DataFrame
        """
        strategy = ValueStrategy(pe_max=pe_max, pb_max=pb_max)
        return self.screen(strategy, data, **kwargs)

    def get_strong_trend(
        self,
        data: Optional[pd.DataFrame] = None,
        **kwargs
    ) -> pd.DataFrame:
        """
        获取趋势强势股票

        Args:
            data: 股票数据
            **kwargs: 其他参数

        Returns:
            趋势强势股票DataFrame
        """
        strategy = TrendStrategy(
            require_ma_alignment=True,
            require_macd_positive=True
        )
        return self.screen(strategy, data, **kwargs)

    def _get_market_data(self, **kwargs) -> pd.DataFrame:
        """
        从适配器获取市场数据

        Args:
            **kwargs: 参数

        Returns:
            市场数据DataFrame
        """
        if self.adapter is None:
            raise ValueError("数据适配器未设置")

        # 尝试获取最新一天的市场数据
        try:
            if hasattr(self.adapter, "get_market_daily"):
                data = self.adapter.get_market_daily()
            elif hasattr(self.adapter, "list_all_stocks"):
                data = self.adapter.list_all_stocks()
            else:
                raise ValueError("适配器不支持获取市场数据")

            return data
        except Exception as e:
            logger.error(f"获取市场数据失败: {e}")
            return pd.DataFrame()

    def _get_default_strategy(self) -> BaseStrategy:
        """
        获取默认综合策略

        Returns:
            默认策略实例
        """
        return CombinedStrategy()


class CombinedStrategy(BaseStrategy):
    """
    综合策略

    结合价值、趋势、成长多维度评分
    """

    def __init__(self):
        super().__init__(
            name="CombinedStrategy",
            description="综合策略，结合价值、趋势、成长多维度评分"
        )
        self.value_strategy = ValueStrategy()
        self.trend_strategy = TrendStrategy()

    def screen(self, data: pd.DataFrame) -> pd.DataFrame:
        """综合筛选"""
        if data.empty:
            return pd.DataFrame()

        # 不做严格筛选，所有股票都参与评分
        return data

    def score(self, data: pd.DataFrame) -> pd.Series:
        """综合评分"""
        if data.empty:
            return pd.Series(dtype=float)

        scores = pd.Series(50.0, index=data.index)

        # 价值评分（30%权重）
        value_scores = self.value_strategy.score(data)
        if not value_scores.empty:
            scores = scores.add(value_scores * 0.3, fill_value=50)

        # 趋势评分（40%权重）
        trend_scores = self.trend_strategy.score(data)
        if not trend_scores.empty:
            scores = scores.add(trend_scores * 0.4, fill_value=50)

        # 涨跌幅评分（30%权重）
        if "pct_change" in data.columns:
            pct = data["pct_change"].fillna(0)
            # 涨幅越大分数越高
            pct_score = (pct - pct.min()) / (pct.max() - pct.min()) * 100 if pct.max() != pct.min() else pd.Series(50, index=data.index)
            scores = scores.add(pct_score * 0.3, fill_value=50)

        return scores.clip(0, 100)