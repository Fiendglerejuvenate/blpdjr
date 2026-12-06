# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
持仓分析模块
"""

from typing import Dict, List, Optional, Tuple, Any
from datetime import date, datetime
import pandas as pd
import numpy as np

from src.analysis.indicators import TechnicalIndicators
from src.utils.logger import get_logger

logger = get_logger(__name__)


class Position:
    """持仓数据类"""

    def __init__(
        self,
        code: str,
        name: str,
        shares: float,
        cost: float,
        current_price: Optional[float] = None
    ):
        self.code = code
        self.name = name
        self.shares = shares  # 持仓股数
        self.cost = cost  # 成本价
        self.current_price = current_price  # 当前价

    @property
    def market_value(self) -> float:
        """市值"""
        if self.current_price is None:
            return self.shares * self.cost
        return self.shares * self.current_price

    @property
    def cost_value(self) -> float:
        """成本金额"""
        return self.shares * self.cost

    @property
    def profit(self) -> float:
        """持仓盈亏"""
        return self.market_value - self.cost_value

    @property
    def profit_pct(self) -> float:
        """持仓收益率"""
        if self.cost == 0:
            return 0
        if self.current_price is None:
            return 0
        return (self.current_price - self.cost) / self.cost

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "shares": self.shares,
            "cost": self.cost,
            "current_price": self.current_price,
            "market_value": self.market_value,
            "cost_value": self.cost_value,
            "profit": self.profit,
            "profit_pct": self.profit_pct,
        }


class Trade:
    """交易记录类"""

    def __init__(
        self,
        code: str,
        name: str,
        action: str,  # buy, sell
        shares: float,
        price: float,
        date: date,
        fee: float = 0
    ):
        self.code = code
        self.name = name
        self.action = action
        self.shares = shares
        self.price = price
        self.date = date
        self.fee = fee

    @property
    def amount(self) -> float:
        """交易金额"""
        return self.shares * self.price

    @property
    def net_amount(self) -> float:
        """净交易金额（扣除费用）"""
        if self.action == "buy":
            return -(self.amount + self.fee)
        else:
            return self.amount - self.fee

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "action": self.action,
            "shares": self.shares,
            "price": self.price,
            "date": self.date,
            "fee": self.fee,
            "amount": self.amount,
            "net_amount": self.net_amount,
        }


class PositionAnalyzer:
    """持仓分析器"""

    def __init__(self, benchmark: str = "000300"):
        """
        初始化持仓分析器

        Args:
            benchmark: 基准指数代码，默认沪深300
        """
        self.benchmark = benchmark

    def analyze(
        self,
        positions: List[Dict[str, Any]],
        trades: List[Dict[str, Any]],
        period: Tuple[date, date],
        benchmark_data: Optional[pd.DataFrame] = None,
        price_data: Optional[Dict[str, pd.DataFrame]] = None
    ) -> Dict[str, Any]:
        """
        执行持仓分析

        Args:
            positions: 持仓列表
            trades: 交易记录列表
            period: 分析周期 (start_date, end_date)
            benchmark_data: 基准指数数据
            price_data: 各持仓股历史日线数据 {code: DataFrame}，从 DuckDB 获取

        Returns:
            分析结果字典
        """
        # 转换为对象
        position_objs = [Position(**p) for p in positions]
        trade_objs = [Trade(**t) for t in trades]

        result = {
            "period": period,
            "summary": self._analyze_summary(position_objs),
            "profit_analysis": self._analyze_profit(position_objs, trade_objs),
            "risk_analysis": self._analyze_risk(
                position_objs, trade_objs, benchmark_data, price_data
            ),
            "trade_analysis": self._analyze_trades(trade_objs),
            "suggestions": [],  # 由LLM模块填充
        }

        return result

    def _analyze_summary(self, positions: List[Position]) -> Dict[str, Any]:
        """持仓概况分析"""
        if not positions:
            return {}

        total_market_value = sum(p.market_value for p in positions)
        total_cost = sum(p.cost_value for p in positions)
        total_profit = sum(p.profit for p in positions)

        # 行业分布
        # TODO: 需要获取行业信息
        industry_distribution = {}

        # 持仓集中度
        sorted_positions = sorted(positions, key=lambda x: x.market_value, reverse=True)
        top3_weight = sum(p.market_value for p in sorted_positions[:3]) / total_market_value if total_market_value > 0 else 0

        return {
            "position_count": len(positions),
            "total_market_value": total_market_value,
            "total_cost": total_cost,
            "total_profit": total_profit,
            "total_return": total_profit / total_cost if total_cost > 0 else 0,
            "top3_concentration": top3_weight,
            "positions": [p.to_dict() for p in positions],
        }

    def _analyze_profit(
        self,
        positions: List[Position],
        trades: List[Trade]
    ) -> Dict[str, Any]:
        """收益归因分析"""
        if not positions:
            return {}

        # 计算各持仓收益贡献
        total_profit = sum(p.profit for p in positions)
        profit_contributions = []

        for p in positions:
            contribution = {
                "code": p.code,
                "name": p.name,
                "profit": p.profit,
                "profit_pct": p.profit_pct,
                "contribution_ratio": p.profit / total_profit if total_profit != 0 else 0,
            }
            profit_contributions.append(contribution)

        # 按收益贡献排序
        profit_contributions.sort(key=lambda x: x["profit"], reverse=True)

        return {
            "total_profit": total_profit,
            "profit_contributions": profit_contributions,
            "winners": [c for c in profit_contributions if c["profit"] > 0],
            "losers": [c for c in profit_contributions if c["profit"] < 0],
        }

    def _analyze_risk(
        self,
        positions: List[Position],
        trades: List[Trade],
        benchmark_data: Optional[pd.DataFrame] = None,
        price_data: Optional[Dict[str, pd.DataFrame]] = None
    ) -> Dict[str, Any]:
        """风险分析"""
        if not positions:
            return {}

        # 基础风险指标
        result = {
            "position_count": len(positions),
            "concentration_risk": "low",
        }

        # 持仓集中度风险评估
        total_value = sum(p.market_value for p in positions)
        if total_value > 0:
            top1_weight = max(p.market_value for p in positions) / total_value
            if top1_weight > 0.5:
                result["concentration_risk"] = "high"
            elif top1_weight > 0.3:
                result["concentration_risk"] = "medium"

        # 计算组合级风险指标（最大回撤、波动率、夏普比率等）
        if price_data:
            portfolio_metrics = self._calculate_portfolio_metrics(
                positions, price_data, benchmark_data
            )
            result.update(portfolio_metrics)

        return result

    def _calculate_portfolio_metrics(
        self,
        positions: List[Position],
        price_data: Dict[str, pd.DataFrame],
        benchmark_data: Optional[pd.DataFrame] = None
    ) -> Dict[str, Any]:
        """
        计算组合级风险收益指标

        Args:
            positions: 持仓列表
            price_data: 各持仓股历史日线数据 {code: DataFrame}
            benchmark_data: 基准指数日线数据

        Returns:
            组合风险收益指标字典
        """
        # 按市值计算持仓权重
        total_value = sum(p.market_value for p in positions)
        if total_value <= 0:
            return {}

        # 构建各股加权日收益率
        returns_dict = {}
        for p in positions:
            if p.code not in price_data:
                continue
            df = price_data[p.code]
            if df is None or df.empty or len(df) < 2:
                continue

            weight = p.market_value / total_value
            # 日K表的日期列是 date（trade_date 只存在于估值表），做兼容兜底
            date_col = "date" if "date" in df.columns else "trade_date"
            stock_returns = df.set_index(date_col)["close"].pct_change()
            returns_dict[p.code] = stock_returns * weight

        if not returns_dict:
            return {}

        # 对齐日期索引，加权求和得到组合日收益率
        returns_df = pd.DataFrame(returns_dict)
        portfolio_returns = returns_df.sum(axis=1).dropna()

        if len(portfolio_returns) < 2:
            return {}

        # 基准收益率
        benchmark_returns = None
        if benchmark_data is not None and not benchmark_data.empty:
            bm_date_col = "date" if "date" in benchmark_data.columns else "trade_date"
            if "close" not in benchmark_data.columns:
                logger.warning("基准数据缺少 close 列，跳过超额收益计算")
            else:
                bm = benchmark_data.set_index(bm_date_col)
                benchmark_returns = bm["close"].pct_change().dropna()

        # 基础指标（收益/回撤/波动/夏普/胜率）一律用**完整组合序列**。
        # 之前把组合截断到与基准的交集，一旦基准数据落后（指数表可能长时间不更新），
        # 回撤与年化收益会悄悄只算到旧日期，却仍按"整段区间"呈现。
        metrics = self.calculate_metrics(portfolio_returns)

        # 只有基准相对指标才使用交集区间
        if benchmark_returns is not None and len(benchmark_returns) >= 2:
            common_idx = portfolio_returns.index.intersection(benchmark_returns.index)
            if len(common_idx) >= 2:
                rel = self.calculate_metrics(
                    portfolio_returns.loc[common_idx],
                    benchmark_returns.loc[common_idx],
                )
                for key in ("excess_return", "tracking_error", "information_ratio"):
                    if key in rel:
                        metrics[key] = rel[key]

                metrics["portfolio_days"] = int(len(portfolio_returns))
                metrics["benchmark_days"] = int(len(common_idx))
                uncovered = int(len(portfolio_returns) - len(common_idx))
                if uncovered > 0:
                    metrics["uncovered_days"] = uncovered
                    logger.warning(
                        f"基准仅覆盖 {len(common_idx)}/{len(portfolio_returns)} 个交易日，"
                        f"超额收益不含最近 {uncovered} 天"
                        f"（基准最新 {common_idx.max():%Y-%m-%d}）"
                    )
            else:
                logger.warning("基准与组合无重叠交易日，跳过超额收益计算")

        # 附加风险等级评估
        metrics["risk_level"] = self._assess_risk_level(metrics)

        return metrics

    def _assess_risk_level(self, metrics: Dict[str, float]) -> str:
        """
        基于量化指标评估风险等级

        Args:
            metrics: 风险收益指标字典

        Returns:
            风险等级: "low" / "medium" / "high"
        """
        max_dd = abs(metrics.get("max_drawdown", 0))
        volatility = metrics.get("volatility", 0)

        if max_dd > 0.30 or volatility > 0.40:
            return "high"
        elif max_dd > 0.15 or volatility > 0.25:
            return "medium"
        else:
            return "low"

    def _analyze_trades(self, trades: List[Trade]) -> Dict[str, Any]:
        """交易分析"""
        if not trades:
            return {"trade_count": 0}

        buy_trades = [t for t in trades if t.action == "buy"]
        sell_trades = [t for t in trades if t.action == "sell"]

        total_buy_amount = sum(t.amount for t in buy_trades)
        total_sell_amount = sum(t.amount for t in sell_trades)
        total_fee = sum(t.fee for t in trades)

        return {
            "trade_count": len(trades),
            "buy_count": len(buy_trades),
            "sell_count": len(sell_trades),
            "total_buy_amount": total_buy_amount,
            "total_sell_amount": total_sell_amount,
            "total_fee": total_fee,
            "net_flow": total_sell_amount - total_buy_amount - total_fee,
        }

    def calculate_metrics(
        self,
        returns: pd.Series,
        benchmark_returns: Optional[pd.Series] = None,
        risk_free_rate: float = 0.03
    ) -> Dict[str, float]:
        """
        计算风险收益指标

        Args:
            returns: 收益率序列
            benchmark_returns: 基准收益率序列
            risk_free_rate: 无风险利率

        Returns:
            风险收益指标字典
        """
        metrics = {}

        # 总收益率
        metrics["total_return"] = (1 + returns).prod() - 1

        # 年化收益率
        n_periods = len(returns)
        metrics["annualized_return"] = (1 + metrics["total_return"]) ** (252 / n_periods) - 1

        # 波动率
        metrics["volatility"] = returns.std() * np.sqrt(252)

        # 夏普比率
        excess_return = metrics["annualized_return"] - risk_free_rate
        metrics["sharpe_ratio"] = excess_return / metrics["volatility"] if metrics["volatility"] > 0 else 0

        # 最大回撤
        cum_returns = (1 + returns).cumprod()
        running_max = cum_returns.cummax()
        drawdown = (cum_returns - running_max) / running_max
        metrics["max_drawdown"] = drawdown.min()

        # 胜率
        metrics["win_rate"] = (returns > 0).sum() / len(returns)

        # 相对基准指标
        if benchmark_returns is not None:
            excess = returns - benchmark_returns
            metrics["excess_return"] = excess.sum()
            metrics["tracking_error"] = excess.std() * np.sqrt(252)

            # 信息比率
            metrics["information_ratio"] = (
                metrics["excess_return"] / metrics["tracking_error"]
                if metrics["tracking_error"] > 0 else 0
            )

        return metrics