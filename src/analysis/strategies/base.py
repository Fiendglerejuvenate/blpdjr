"""
选股策略基类

定义策略接口和通用方法
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
import pandas as pd

from src.utils.logger import get_logger

logger = get_logger(__name__)


class BaseStrategy(ABC):
    """
    选股策略基类

    所有选股策略需要继承此类并实现screen和score方法
    """

    def __init__(self, name: str = None, description: str = None):
        """
        初始化策略

        Args:
            name: 策略名称
            description: 策略描述
        """
        self._name = name or self.__class__.__name__
        self._description = description or ""

    @abstractmethod
    def screen(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        筛选股票

        Args:
            data: 包含所有股票数据的DataFrame，每行代表一只股票

        Returns:
            筛选后的股票DataFrame
        """
        pass

    @abstractmethod
    def score(self, data: pd.DataFrame) -> pd.Series:
        """
        对股票评分

        Args:
            data: 包含所有股票数据的DataFrame

        Returns:
            评分Series，索引为股票代码
        """
        pass

    def get_name(self) -> str:
        """获取策略名称"""
        return self._name

    def get_description(self) -> str:
        """获取策略描述"""
        return self._description

    def _validate_data(self, data: pd.DataFrame, required_columns: List[str]) -> bool:
        """
        验证数据是否包含所需列

        Args:
            data: 数据DataFrame
            required_columns: 必需的列名列表

        Returns:
            是否通过验证
        """
        missing = [col for col in required_columns if col not in data.columns]
        if missing:
            logger.warning(f"数据缺少必需列: {missing}")
            return False
        return True

    def _safe_filter(
        self,
        df: pd.DataFrame,
        condition: pd.Series,
        default: bool = True
    ) -> pd.DataFrame:
        """
        安全筛选，处理NaN值

        Args:
            df: 数据DataFrame
            condition: 筛选条件Series
            default: NaN值的默认处理方式

        Returns:
            筛选后的DataFrame
        """
        # 将NaN替换为default
        condition = condition.fillna(default)
        return df[condition]

    def _normalize_score(self, score: pd.Series, min_val: float = 0, max_val: float = 100) -> pd.Series:
        """
        标准化评分到指定范围

        Args:
            score: 原始评分Series
            min_val: 最小值
            max_val: 最大值

        Returns:
            标准化后的评分
        """
        if score.empty:
            return score

        score_min = score.min()
        score_max = score.max()

        if score_max == score_min:
            return pd.Series(50, index=score.index)

        normalized = (score - score_min) / (score_max - score_min) * (max_val - min_val) + min_val
        return normalized

    def _rank_stocks(self, scores: pd.Series, ascending: bool = False) -> pd.DataFrame:
        """
        根据评分排名股票

        Args:
            scores: 评分Series
            ascending: 是否升序排列

        Returns:
            排名结果DataFrame
        """
        ranked = scores.sort_values(ascending=ascending)
        result = pd.DataFrame({
            "score": ranked.values,
            "rank": range(1, len(ranked) + 1)
        }, index=ranked.index)

        return result

    def apply_filters(
        self,
        data: pd.DataFrame,
        filters: List[Dict[str, Any]]
    ) -> pd.DataFrame:
        """
        应用多个筛选条件

        Args:
            data: 原始数据
            filters: 筛选条件列表，每个条件包含:
                - column: 列名
                - operator: 操作符 (>, <, >=, <=, ==, !=, between, in)
                - value: 比较值

        Returns:
            筛选后的数据
        """
        result = data.copy()

        for f in filters:
            col = f.get("column")
            op = f.get("operator")
            val = f.get("value")

            if col not in result.columns:
                logger.debug(f"列 {col} 不存在，跳过筛选")
                continue

            if op == ">":
                result = result[result[col] > val]
            elif op == "<":
                result = result[result[col] < val]
            elif op == ">=":
                result = result[result[col] >= val]
            elif op == "<=":
                result = result[result[col] <= val]
            elif op == "==":
                result = result[result[col] == val]
            elif op == "!=":
                result = result[result[col] != val]
            elif op == "between":
                if isinstance(val, (list, tuple)) and len(val) == 2:
                    result = result[(result[col] >= val[0]) & (result[col] <= val[1])]
            elif op == "in":
                if isinstance(val, (list, tuple)):
                    result = result[result[col].isin(val)]

        return result

    def get_strategy_info(self) -> Dict[str, Any]:
        """
        获取策略信息

        Returns:
            策略信息字典
        """
        return {
            "name": self._name,
            "description": self._description,
            "type": self.__class__.__name__
        }


class CompositeStrategy(BaseStrategy):
    """
    组合策略

    将多个策略组合使用
    """

    def __init__(
        self,
        strategies: List[BaseStrategy],
        weights: Optional[List[float]] = None,
        name: str = "CompositeStrategy",
        description: str = "组合策略"
    ):
        """
        初始化组合策略

        Args:
            strategies: 策略列表
            weights: 各策略权重（总和为1）
            name: 策略名称
            description: 策略描述
        """
        super().__init__(name, description)
        self.strategies = strategies

        if weights is None:
            self.weights = [1.0 / len(strategies)] * len(strategies)
        else:
            total = sum(weights)
            self.weights = [w / total for w in weights]

    def screen(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        筛选股票（取所有策略筛选结果的交集）
        """
        result = None

        for strategy in self.strategies:
            screened = strategy.screen(data)
            if result is None:
                result = screened
            else:
                # 取交集
                result = result[result.index.isin(screened.index)]

        return result if result is not None else pd.DataFrame()

    def score(self, data: pd.DataFrame) -> pd.Series:
        """
        综合评分（加权平均）
        """
        total_score = None

        for strategy, weight in zip(self.strategies, self.weights):
            scores = strategy.score(data)

            if total_score is None:
                total_score = scores * weight
            else:
                # 对齐索引
                common_index = total_score.index.intersection(scores.index)
                total_score = total_score[common_index] + scores[common_index] * weight

        return total_score if total_score is not None else pd.Series(dtype=float)