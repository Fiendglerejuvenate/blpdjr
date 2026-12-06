# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# src/agents/researchers/__init__.py
"""
研究员辩论模块

多空辩论机制：
- BullResearcher: 看涨研究员，构建买入论据
- BearResearcher: 看跌研究员，构建卖出论据
- ResearchManager: 研究主管，评判辩论并制定投资计划
"""

from src.agents.researchers.bull_researcher import BullResearcher
from src.agents.researchers.bear_researcher import BearResearcher
from src.agents.researchers.research_manager import ResearchManager
from src.agents.researchers.debate_coordinator import DebateCoordinator

__all__ = [
    "BullResearcher",
    "BearResearcher",
    "ResearchManager",
    "DebateCoordinator",
]
