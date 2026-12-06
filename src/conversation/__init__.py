# -*- coding: utf-8 -*-
"""
对话式分析模块（Conversation Agent）

提供基于自然语言对话的智能股票分析代理。
通过意图识别将用户请求路由到对应的分析工具。

注意：此模块为轻量级单Agent对话路径（v1），
多Agent深度分析路径请参见 src.agents + src.orchestrator。
"""

from src.conversation.agent import StockAnalysisAgent
from src.conversation.context import AgentContext
from src.conversation.tools.base import BaseTool, ToolResult
from src.conversation.tools.analyze_tool import AnalyzeStockTool
from src.conversation.tools.screen_tool import ScreenStocksTool
from src.conversation.tools.compare_tool import CompareStocksTool
from src.conversation.tools.info_tool import StockInfoTool
from src.conversation.tools.market_tool import MarketOverviewTool

# 意图统计功能
from src.conversation.agent import get_intent_stats, print_intent_stats, IntentStats

__all__ = [
    "StockAnalysisAgent",
    "AgentContext",
    "BaseTool",
    "ToolResult",
    "AnalyzeStockTool",
    "ScreenStocksTool",
    "CompareStocksTool",
    "StockInfoTool",
    "MarketOverviewTool",
    # 统计功能
    "get_intent_stats",
    "print_intent_stats",
    "IntentStats",
]