# -*- coding: utf-8 -*-
"""
市场概览工具

获取市场整体情况
"""

from typing import Dict, Any

from src.conversation.tools.base import BaseTool, ToolResult
from src.utils.logger import get_logger

logger = get_logger(__name__)


class MarketOverviewTool(BaseTool):
    """
    市场概览工具

    获取市场整体情况，包括：
    - 涨跌统计
    - 涨停/跌停数量
    - 市场情绪指标
    - 板块表现
    """

    def __init__(self, adapter: Any):
        """
        初始化工具

        Args:
            adapter: 数据适配器
        """
        self.adapter = adapter

    @property
    def name(self) -> str:
        return "get_market_overview"

    @property
    def description(self) -> str:
        return """获取A股市场整体概览。
包括涨跌统计、涨停跌停数量、市场情绪、成交量等。"""

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {}
        }

    @property
    def triggers(self) -> list:
        return ["大盘", "市场", "行情", "整体", "概况", "今日行情"]

    def execute(self) -> ToolResult:
        """
        获取市场概览

        Returns:
            市场概览信息
        """
        try:
            logger.info("获取市场概览")

            # 获取市场统计
            market_stats = self.adapter.get_market_statistics()

            if not market_stats:
                return ToolResult(
                    success=False,
                    message="无法获取市场数据"
                )

            # 获取涨跌幅分布
            distribution = self._get_distribution()

            # 格式化输出
            display_text = self._format_overview(market_stats, distribution)

            return ToolResult(
                success=True,
                data={"statistics": market_stats, "distribution": distribution},
                display_text=display_text
            )

        except Exception as e:
            logger.error(f"获取市场概览失败: {e}")
            return ToolResult(success=False, message=f"获取市场概览过程中出错: {str(e)}")

    def _get_distribution(self) -> Dict[str, int]:
        """
        获取涨跌幅分布

        单位说明：pct_change 入库即百分数（20.02 表示 +20.02%），
        因此阈值必须用百分数口径（9.9 / 5 / 0），不能用小数（0.095 / 0.05）。
        口径与 DuckDBWarehouseAdapter.get_market_statistics 的 SQL 保持一致。
        """
        try:
            latest_date = self.adapter.get_latest_trading_date()
            if latest_date is None:
                return {}
            try:
                market_data = self.adapter.get_market_daily(target_date=latest_date)
            except TypeError:
                # 兼容自定义 adapter 的旧签名
                market_data = self.adapter.get_market_daily(latest_date)

            if market_data.empty or "pct_change" not in market_data.columns:
                return {}

            pct_change = market_data["pct_change"].dropna()

            distribution = {
                "涨停": int((pct_change >= 9.9).sum()),
                "涨幅5-9%": int(((pct_change > 5) & (pct_change < 9.9)).sum()),
                "涨幅0-5%": int(((pct_change > 0) & (pct_change <= 5)).sum()),
                "平盘": int((pct_change == 0).sum()),
                "跌幅0-5%": int(((pct_change < 0) & (pct_change >= -5)).sum()),
                "跌幅5-9%": int(((pct_change < -5) & (pct_change > -9.9)).sum()),
                "跌停": int((pct_change <= -9.9).sum()),
            }

            return distribution
        except Exception as e:
            logger.warning(f"获取分布数据失败: {e}")
            return {}

    def _format_overview(self, stats: Dict, distribution: Dict) -> str:
        """格式化市场概览"""
        lines = []

        date_str = stats.get("date", "今日")
        lines.append(f"[MARKET] A股市场概览 ({date_str})")
        lines.append("=" * 50)

        # 涨跌统计
        total = stats.get("total_count", 0)
        up = stats.get("up_count", 0)
        down = stats.get("down_count", 0)
        flat = stats.get("flat_count", 0)

        lines.append(f"\n【涨跌统计】")
        lines.append(f"  上涨: {up}家 ({up/total*100:.1f}%) [UP]")
        lines.append(f"  下跌: {down}家 ({down/total*100:.1f}%) [DOWN]")
        lines.append(f"  平盘: {flat}家 ({flat/total*100:.1f}%)")
        lines.append(f"  总计: {total}家")

        # 涨跌停
        limit_up = stats.get("limit_up", 0)
        limit_down = stats.get("limit_down", 0)

        lines.append(f"\n【涨跌停】")
        lines.append(f"  涨停: {limit_up}家")
        lines.append(f"  跌停: {limit_down}家")

        # 市场情绪
        ratio = stats.get("advance_decline_ratio", 0)
        avg_pct = stats.get("avg_pct_change", 0)

        lines.append(f"\n【市场情绪】")
        lines.append(f"  涨跌比: {ratio:.2f}")
        # avg_pct_change 来自 AVG(pct_change)，已是百分数
        lines.append(f"  平均涨幅: {avg_pct:+.2f}%")

        if ratio > 1.5:
            mood = "偏暖 [WARM]"
        elif ratio < 0.67:
            mood = "偏冷 [COLD]"
        else:
            mood = "震荡 [NEUTRAL]"
        lines.append(f"  市场氛围: {mood}")

        # 涨跌幅分布
        if distribution:
            lines.append(f"\n【涨跌幅分布】")
            for label, count in distribution.items():
                bar = "█" * min(int(count / 100), 20)
                lines.append(f"  {label}: {count:4d} {bar}")

        # 成交额
        total_amount = stats.get("total_amount", 0)
        if total_amount:
            lines.append(f"\n【成交】")
            lines.append(f"  两市成交: {total_amount/100000000:.0f}亿")

        return "\n".join(lines)