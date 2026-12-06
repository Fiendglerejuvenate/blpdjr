# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""持仓分析工具 — 分析持仓组合的风险收益指标"""

from typing import Dict, Any, List, Optional
from datetime import date, timedelta

from src.conversation.tools.base import BaseTool, ToolResult
from src.analysis.position import PositionAnalyzer
from src.utils.logger import get_logger

logger = get_logger(__name__)


class PortfolioAnalyzeTool(BaseTool):
    """分析持仓组合的风险收益指标：最大回撤、波动率、夏普比率等"""

    def __init__(self, adapter: Any, lookback_days: int = 252):
        """
        初始化持仓分析工具

        Args:
            adapter: 数据适配器（IntegratedDataAdapter）
            lookback_days: 历史数据回看天数，默认 252（约一年）
        """
        self.adapter = adapter
        self.lookback_days = lookback_days

    @property
    def name(self) -> str:
        return "analyze_portfolio"

    @property
    def description(self) -> str:
        return """分析持仓组合的风险收益指标。
计算组合的最大回撤、年化波动率、夏普比率、胜率等量化指标，
并与沪深300基准对比，评估组合整体风险等级。"""

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "positions": {
                    "type": "array",
                    "description": "持仓列表，每项包含 code(股票代码), shares(股数), cost(成本价), name(名称,可选)",
                    "items": {
                        "type": "object",
                        "properties": {
                            "code": {"type": "string", "description": "6位股票代码"},
                            "name": {"type": "string", "description": "股票名称"},
                            "shares": {"type": "number", "description": "持仓股数"},
                            "cost": {"type": "number", "description": "成本价"}
                        },
                        "required": ["code", "shares", "cost"]
                    }
                }
            },
            "required": ["positions"]
        }

    @property
    def triggers(self) -> List[str]:
        return ["持仓", "仓位", "组合风险", "持仓分析", "持仓风险"]

    def execute(self, positions: Optional[List[Dict[str, Any]]] = None, **kwargs) -> ToolResult:
        """
        执行持仓分析

        Args:
            positions: 持仓列表 [{"code": "000001", "shares": 1000, "cost": 10.5, "name": "平安银行"}, ...]

        Returns:
            ToolResult: 包含风险收益指标的分析结果
        """
        if not positions:
            return ToolResult(
                success=False,
                message="请提供持仓信息。格式示例：\n"
                        "「分析我的持仓：000001 1000股 成本10.5元，600519 100股 成本1800元」"
            )

        try:
            # 规范化持仓数据
            positions = self._normalize_positions(positions)
            if not positions:
                return ToolResult(success=False, message="未能解析出有效的持仓数据")

            logger.info(f"开始持仓分析，共 {len(positions)} 只股票")

            # 获取历史价格数据
            codes = [p["code"] for p in positions]
            end_date = self.adapter.get_latest_trading_date()
            start_date = end_date - timedelta(days=int(self.lookback_days * 1.5))

            price_data = self.adapter.get_stocks_daily(codes, start_date, end_date)

            # 获取基准数据
            # 注意：000300 等指数只存在于 fact_index_daily，用 get_stock_daily 会拿到空表
            benchmark_data = self._get_benchmark_data(start_date, end_date)

            # 更新持仓的当前价格
            for pos in positions:
                code = pos["code"]
                if code in price_data and not price_data[code].empty:
                    pos["current_price"] = float(price_data[code].iloc[-1]["close"])

            # 执行分析
            analyzer = PositionAnalyzer(benchmark="000300")
            result = analyzer.analyze(
                positions=positions,
                trades=[],
                period=(start_date, end_date),
                benchmark_data=benchmark_data,
                price_data=price_data
            )

            # 格式化输出
            display_text = self._format_result(result, positions)

            return ToolResult(
                success=True,
                data=result,
                display_text=display_text,
                context_update={"last_portfolio_analysis": result}
            )

        except Exception as e:
            logger.error(f"持仓分析失败: {e}", exc_info=True)
            return ToolResult(success=False, message=f"持仓分析过程中出错: {str(e)}")

    def _get_benchmark_data(self, start_date, end_date):
        """
        获取基准指数日K

        000300 只存在于 fact_index_daily，必须走 get_index_daily；
        get_index_daily 失败时再退回 get_stock_daily（兼容未来指数入日K表的情况）。
        """
        benchmark = None
        try:
            benchmark = self.adapter.get_index_daily("000300", start_date, end_date)
        except Exception as e:
            logger.debug(f"基准指数取数失败: {e}")

        if benchmark is None or benchmark.empty:
            try:
                benchmark = self.adapter.get_stock_daily("000300", start_date, end_date)
            except Exception as e:
                logger.debug(f"基准指数兜底取数失败: {e}")

        if benchmark is None or benchmark.empty:
            logger.warning("未获取到基准指数 000300 数据，将跳过超额收益计算")

        return benchmark

    def _normalize_positions(self, positions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """规范化持仓数据"""
        normalized = []
        for p in positions:
            code = str(p.get("code", "")).strip()
            # 去除前缀
            for prefix in ["SH", "SZ", "BJ", "sh", "sz", "bj"]:
                if code.startswith(prefix):
                    code = code[len(prefix):]
                    break
            code = code.split(".")[0]
            if code.isdigit() and len(code) < 6:
                code = code.zfill(6)

            if not (code.isdigit() and len(code) == 6):
                logger.warning(f"跳过无效股票代码: {p.get('code')}")
                continue

            shares = float(p.get("shares", 0))
            cost = float(p.get("cost", 0))
            if shares <= 0 or cost <= 0:
                logger.warning(f"跳过无效持仓数据: {code} (shares={shares}, cost={cost})")
                continue

            normalized.append({
                "code": code,
                "name": p.get("name", code),
                "shares": shares,
                "cost": cost,
            })

        return normalized

    def _format_result(self, result: Dict[str, Any], positions: List[Dict[str, Any]]) -> str:
        """格式化分析结果为可读文本"""
        lines = []
        lines.append("=" * 50)
        lines.append("📊 持仓组合风险分析报告")
        lines.append("=" * 50)

        # 持仓概况
        summary = result.get("summary", {})
        if summary:
            lines.append(f"\n【持仓概况】")
            lines.append(f"  持仓数量: {summary.get('position_count', 0)} 只")
            lines.append(f"  总市值: ¥{summary.get('total_market_value', 0):,.2f}")
            lines.append(f"  总成本: ¥{summary.get('total_cost', 0):,.2f}")
            total_profit = summary.get("total_profit", 0)
            total_return = summary.get("total_return", 0)
            profit_sign = "+" if total_profit >= 0 else ""
            lines.append(f"  总盈亏: {profit_sign}¥{total_profit:,.2f} ({profit_sign}{total_return*100:.2f}%)")
            lines.append(f"  前三集中度: {summary.get('top3_concentration', 0)*100:.1f}%")

        # 风险指标（核心部分）
        risk = result.get("risk_analysis", {})
        if risk:
            lines.append(f"\n【风险指标】")
            lines.append(f"  集中度风险: {self._risk_label(risk.get('concentration_risk', 'low'))}")

            if "max_drawdown" in risk:
                lines.append(f"  最大回撤: {risk['max_drawdown']*100:.2f}%")
            if "volatility" in risk:
                lines.append(f"  年化波动率: {risk['volatility']*100:.2f}%")
            if "sharpe_ratio" in risk:
                lines.append(f"  夏普比率: {risk['sharpe_ratio']:.3f}")
            if "annualized_return" in risk:
                lines.append(f"  年化收益率: {risk['annualized_return']*100:.2f}%")
            if "win_rate" in risk:
                lines.append(f"  日胜率: {risk['win_rate']*100:.1f}%")

            # 相对基准
            if "excess_return" in risk:
                lines.append(f"\n【相对沪深300】")
                lines.append(f"  超额收益: {risk['excess_return']*100:.2f}%")
            if "tracking_error" in risk:
                lines.append(f"  跟踪误差: {risk['tracking_error']*100:.2f}%")
            if "information_ratio" in risk:
                lines.append(f"  信息比率: {risk['information_ratio']:.3f}")

            # 基准覆盖度：基准数据可能短于组合区间，必须显式告知，
            # 否则用户会把"只算到半年前"的超额收益当成整段结论
            portfolio_days = risk.get("portfolio_days")
            benchmark_days = risk.get("benchmark_days")
            if portfolio_days and benchmark_days:
                if risk.get("uncovered_days"):
                    lines.append(
                        f"  [提示] 超额收益仅基于 {benchmark_days}/{portfolio_days} 个交易日，"
                        f"最近 {risk['uncovered_days']} 天基准数据缺失"
                    )
                else:
                    lines.append(f"  基准覆盖: {benchmark_days}/{portfolio_days} 个交易日")

            # 综合风险等级
            if "risk_level" in risk:
                lines.append(f"\n【综合风险等级】: {self._risk_label(risk['risk_level'])}")

        # 持仓明细
        if positions:
            lines.append(f"\n【持仓明细】")
            for p in positions:
                name = p.get("name", p["code"])
                current = p.get("current_price", p["cost"])
                pnl = (current - p["cost"]) / p["cost"] * 100
                sign = "+" if pnl >= 0 else ""
                lines.append(f"  {p['code']} {name}: {p['shares']:.0f}股 @ {p['cost']:.2f} → {sign}{pnl:.1f}%")

        lines.append("\n" + "=" * 50)
        return "\n".join(lines)

    def _risk_label(self, level: str) -> str:
        """风险等级标签"""
        labels = {
            "low": "🟢 低",
            "medium": "🟡 中",
            "high": "🔴 高",
        }
        return labels.get(level, level)
