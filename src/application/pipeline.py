# free signals: https://194-242-56-10.sslip.io/m/gh
"""
选股-分析管道

将选股策略（Screener）与深度分析（StockAnalyzer / 多Agent系统）串联，
支持"从全市场筛选 → 量化评分 → 深度分析 → 排序推荐"的完整流程。
"""

from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

from src.analysis.stock import StockAnalyzer
from src.analysis.strategies.screener import StockScreener
from src.analysis.strategies.base import BaseStrategy
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class PipelineResult:
    """管道执行结果"""
    # 筛选阶段
    screened_codes: List[str] = field(default_factory=list)
    screened_count: int = 0

    # 分析阶段
    analysis_results: List[Dict[str, Any]] = field(default_factory=list)

    # 排序后的推荐
    recommendations: List[Dict[str, Any]] = field(default_factory=list)

    # 元信息
    strategy_name: str = ""
    execution_time: float = 0.0
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))

    def to_summary(self) -> str:
        """生成摘要"""
        lines = [
            f"=== 选股分析管道结果 ===",
            f"策略: {self.strategy_name}",
            f"筛选: {self.screened_count} 只候选",
            f"分析: {len(self.analysis_results)} 只完成",
            f"推荐: Top {len(self.recommendations)}",
            f"耗时: {self.execution_time:.1f}s",
            "",
        ]

        if self.recommendations:
            lines.append("推荐列表:")
            for i, rec in enumerate(self.recommendations, 1):
                score = rec.get("score", 0)
                rating = rec.get("rating", "N/A")
                lines.append(
                    f"  {i}. {rec.get('name', '')}({rec.get('code', '')}) "
                    f"- {score:.0f}分 ({rating})"
                )

        return "\n".join(lines)


class AnalysisPipeline:
    """
    选股-分析管道

    将选股筛选与深度分析串联，支持完整的"选股→分析→推荐"流程。

    Usage:
        pipeline = AnalysisPipeline(adapter)
        result = pipeline.run(
            strategy=ValueStrategy(pe_max=20),
            market_data=market_df,
            top_n=5,
        )
        print(result.to_summary())
    """

    def __init__(
        self,
        adapter: Any,
        score_weights: Optional[Dict[str, float]] = None,
    ):
        """
        初始化管道

        Args:
            adapter: 数据源适配器（满足 DataSourceProtocol）
            score_weights: 评分权重（传递给 StockAnalyzer）
        """
        self.adapter = adapter
        self.screener = StockScreener(adapter)
        self.analyzer = StockAnalyzer(score_weights=score_weights)

    def run(
        self,
        strategy: BaseStrategy,
        market_data: Optional[pd.DataFrame] = None,
        top_n: int = 10,
        analyze_top_n: int = 5,
        min_score: float = 0,
    ) -> PipelineResult:
        """
        执行完整管道

        Args:
            strategy: 选股策略
            market_data: 全市场数据（不传则从 adapter 获取）
            top_n: 筛选后保留的候选数量
            analyze_top_n: 对前 N 只候选执行深度分析
            min_score: 最低评分阈值（低于此分的不进入推荐）

        Returns:
            PipelineResult
        """
        import time
        start_time = time.time()

        result = PipelineResult(strategy_name=strategy.__class__.__name__)

        # === 阶段1: 选股筛选 ===
        logger.info(f"[Pipeline] 阶段1: 使用 {result.strategy_name} 筛选...")

        if market_data is None:
            market_data = self._get_market_data()

        if market_data is None or market_data.empty:
            logger.warning("[Pipeline] 无法获取市场数据")
            result.execution_time = time.time() - start_time
            return result

        try:
            screened = self.screener.screen(strategy, market_data)
            # 筛选结果的股票代码列名是 code（不是 symbol）
            if "code" in screened.columns:
                result.screened_codes = screened["code"].astype(str).tolist()[:top_n]
            elif "symbol" in screened.columns:
                result.screened_codes = screened["symbol"].astype(str).tolist()[:top_n]
            else:
                result.screened_codes = []
                logger.warning("[Pipeline] 筛选结果缺少 code 列，无法进入分析阶段")
            result.screened_count = len(screened)
            logger.info(f"[Pipeline] 筛选完成: {result.screened_count} 只候选")
        except Exception as e:
            logger.error(f"[Pipeline] 筛选失败: {e}")
            result.execution_time = time.time() - start_time
            return result

        # === 阶段2: 量化分析 ===
        codes_to_analyze = result.screened_codes[:analyze_top_n]
        logger.info(f"[Pipeline] 阶段2: 对 {len(codes_to_analyze)} 只股票执行深度分析...")

        for code in codes_to_analyze:
            try:
                data = self.adapter.get_data_for_stock_analyzer(code)
                analysis = self.analyzer.analyze(
                    code=code,
                    daily_data=data["daily_data"],
                    stock_info=data["stock_info"],
                    financial_data=data["financial_data"],
                )
                result.analysis_results.append(analysis)
            except Exception as e:
                logger.warning(f"[Pipeline] 分析 {code} 失败: {e}")

        # === 阶段3: 排序推荐 ===
        logger.info("[Pipeline] 阶段3: 排序生成推荐...")

        scored = []
        for analysis in result.analysis_results:
            score_data = analysis.get("score", {})
            overall = score_data.get("overall_score", 0)
            if overall >= min_score:
                scored.append({
                    "code": analysis.get("code", ""),
                    "name": analysis.get("name", ""),
                    "score": overall,
                    "rating": score_data.get("rating", "neutral"),
                    "technical_score": score_data.get("technical_score", 0),
                    "fundamental_score": score_data.get("fundamental_score", 0),
                    "trend": analysis.get("enhanced_trend", {}).get("description", ""),
                    "suggestion": analysis.get("suggestion", ""),
                })

        # 按综合评分降序排列
        scored.sort(key=lambda x: x["score"], reverse=True)
        result.recommendations = scored

        result.execution_time = time.time() - start_time
        logger.info(
            f"[Pipeline] 完成! 推荐 {len(result.recommendations)} 只, "
            f"耗时 {result.execution_time:.1f}s"
        )

        return result

    def quick_screen(
        self,
        strategy: BaseStrategy,
        market_data: Optional[pd.DataFrame] = None,
        top_n: int = 10,
    ) -> pd.DataFrame:
        """
        快速筛选（不执行深度分析，仅返回筛选结果）

        Args:
            strategy: 选股策略
            market_data: 全市场数据
            top_n: 返回数量

        Returns:
            筛选后的 DataFrame（含评分，按分数降序）
        """
        if market_data is None:
            market_data = self._get_market_data()

        if market_data is None or market_data.empty:
            return pd.DataFrame()

        return self.screener.screen(strategy, market_data).head(top_n)

    def _get_market_data(self) -> Optional[pd.DataFrame]:
        """从 adapter 获取全市场数据"""
        try:
            return self.adapter.get_market_daily()
        except Exception as e:
            logger.error(f"[Pipeline] 获取市场数据失败: {e}")
            return None
