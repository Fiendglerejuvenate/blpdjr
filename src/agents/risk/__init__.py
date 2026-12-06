# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# src/agents/risk/__init__.py
"""
风险管理团队模块

三方风险辩论机制：
- AggressiveAnalyst: 激进分析师，支持高风险高回报
- ConservativeAnalyst: 保守分析师，强调风险控制
- NeutralAnalyst: 中性分析师，平衡观点
- RiskManager: 风险经理，评判辩论并制定最终决策
"""

from src.agents.risk.aggressive_analyst import AggressiveAnalyst
from src.agents.risk.conservative_analyst import ConservativeAnalyst
from src.agents.risk.neutral_analyst import NeutralAnalyst
from src.agents.risk.risk_manager import RiskManager
from src.agents.risk.risk_debate_coordinator import RiskDebateCoordinator

__all__ = [
    "AggressiveAnalyst",
    "ConservativeAnalyst",
    "NeutralAnalyst",
    "RiskManager",
    "RiskDebateCoordinator",
]
