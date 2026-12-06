# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# src/agents/__init__.py
"""
智能体模块

包含：
- analysts: 分析师团队
- researchers: 研究员团队（多空辩论）
- risk: 风险管理团队（激进/保守/中性辩论）
- trader: 交易员
- portfolio: 投资组合管理
"""

from .base import BaseAgent, AgentResult
from .researchers import BullResearcher, BearResearcher, ResearchManager, DebateCoordinator
from .risk import (
    AggressiveAnalyst,
    ConservativeAnalyst,
    NeutralAnalyst,
    RiskManager,
    RiskDebateCoordinator,
)
from .trader.trader import Trader
from .portfolio.portfolio_manager import PortfolioManager

__all__ = [
    "BaseAgent",
    "AgentResult",
    # 研究员团队
    "BullResearcher",
    "BearResearcher",
    "ResearchManager",
    "DebateCoordinator",
    # 风险管理团队
    "AggressiveAnalyst",
    "ConservativeAnalyst",
    "NeutralAnalyst",
    "RiskManager",
    "RiskDebateCoordinator",
    # 交易员
    "Trader",
    # 投资组合经理
    "PortfolioManager",
]