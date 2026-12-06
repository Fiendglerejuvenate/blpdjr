# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
股票信息工具

获取单只股票的基本信息
"""

from typing import Dict, Any, Optional

import pandas as pd

from src.conversation.tools.base import BaseTool, ToolResult
from src.utils.logger import get_logger

logger = get_logger(__name__)


class StockInfoTool(BaseTool):
    """
    股票信息工具

    获取股票的基本信息，包括：
    - 股票名称、代码
    - 最新价格、涨跌幅
    - 估值指标（PE、PB）
    - 成交量、换手率等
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
        return "get_stock_info"

    @property
    def description(self) -> str:
        return """获取单只股票的基本信息。
包括价格、涨跌幅、PE、PB、成交量、换手率等关键数据。"""

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "股票代码，如'000001'"
                }
            },
            "required": ["code"]
        }

    @property
    def triggers(self) -> list:
        return ["信息", "资料", "基本情况", "查一下", "查询"]

    def execute(self, code: str) -> ToolResult:
        """
        获取股票信息

        Args:
            code: 股票代码

        Returns:
            股票信息
        """
        try:
            # 标准化代码
            code = self._normalize_code(code)

            logger.info(f"获取股票信息: {code}")

            # 获取股票信息
            stock_info = self.adapter.get_stock_info(code)

            if not stock_info:
                return ToolResult(
                    success=False,
                    message=f"未找到股票 {code} 的信息"
                )

            # 获取最新日K数据
            latest_date = self.adapter.get_latest_trading_date()
            daily_data = self.adapter.get_stock_daily(code, end_date=latest_date)

            if daily_data.empty:
                return ToolResult(
                    success=False,
                    message=f"未找到股票 {code} 的交易数据"
                )

            # 最新数据
            latest = daily_data.iloc[-1]

            # 格式化输出
            display_text = self._format_info(stock_info, latest)

            return ToolResult(
                success=True,
                data={
                    "info": stock_info,
                    "latest": latest.to_dict() if hasattr(latest, 'to_dict') else dict(latest)
                },
                display_text=display_text
            )

        except Exception as e:
            logger.error(f"获取股票信息失败: {e}")
            return ToolResult(success=False, message=f"获取信息过程中出错: {str(e)}")

    def _normalize_code(self, code: str) -> str:
        """标准化股票代码"""
        code = str(code).strip().upper()
        for prefix in ["SH", "SZ", "BJ"]:
            if code.startswith(prefix):
                code = code[len(prefix):]
                break
        code = code.split(".")[0]
        if code.isdigit() and len(code) < 6:
            code = code.zfill(6)
        return code

    def _format_info(self, info: Dict, latest: Any) -> str:
        """格式化股票信息"""
        lines = []

        name = info.get("name", "未知")
        code = info.get("code", "")

        lines.append(f"[INFO] {name}({code}) 基本信息")
        lines.append("=" * 50)

        # 价格信息
        close = latest.get("close", 0)
        pct_change = latest.get("pct_change", 0)
        high = latest.get("high", 0)
        low = latest.get("low", 0)
        open_price = latest.get("open", 0)

        lines.append(f"\n【价格】")
        lines.append(f"  最新价: {close:.2f}元")
        # pct_change 来自 fact_stock_daily，本身已是百分数（20.02 表示 +20.02%）
        lines.append(f"  涨跌幅: {pct_change:+.2f}%")
        lines.append(f"  今日区间: {low:.2f} - {high:.2f}元")
        lines.append(f"  开盘价: {open_price:.2f}元")

        # 成交信息
        volume = latest.get("volume", 0)
        amount = latest.get("amount", 0)
        turnover = latest.get("turnover_rate", latest.get("turnover", 0))

        lines.append(f"\n【成交】")
        # NaN 的布尔值为 True，直接 `if volume` 会把缺失数据显示成 "nan万手"
        if volume and not pd.isna(volume):
            # volume 单位是股，1 手 = 100 股
            lines.append(f"  成交量: {volume/1e6:.2f}万手")
        if amount and not pd.isna(amount):
            lines.append(f"  成交额: {amount/100000000:.2f}亿")
        if turnover and not pd.isna(turnover):
            # turnover 是小数比率（0.0024 = 0.24%）
            lines.append(f"  换手率: {turnover*100:.2f}%")

        # 估值信息
        pe = info.get("pe") or latest.get("pe")
        pb = info.get("pb") or latest.get("pb")

        lines.append(f"\n【估值】")
        if pe:
            lines.append(f"  PE(市盈率): {pe:.2f}")
        else:
            lines.append(f"  PE: N/A")
        if pb:
            lines.append(f"  PB(市净率): {pb:.2f}")
        else:
            lines.append(f"  PB: N/A")

        return "\n".join(lines)