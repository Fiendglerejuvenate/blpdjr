# src/orchestrator/states.py
"""
工作流状态定义

定义多智能体协作过程中的各种状态结构
"""

from typing import TypedDict, Annotated, List, Optional, Dict, Any
from dataclasses import dataclass


@dataclass
class AnalystReport:
    """
    分析师报告

    Attributes:
        analyst_type: 分析师类型
        content: 报告内容
        score: 评分 (0-100)
        signals: 关键信号列表
        confidence: 置信度
    """
    analyst_type: str
    content: str
    score: float = 50.0
    signals: List[str] = None
    confidence: float = 0.5

    def __post_init__(self):
        if self.signals is None:
            self.signals = []


class AnalysisState(TypedDict, total=False):
    """
    分析工作流状态

    定义完整的分析流程状态，包括：
    - 基本信息
    - 分析师团队输出
    - 研究员辩论
    - 交易决策
    - 风险评估
    """
    # 基本信息
    stock_code: str
    stock_name: str
    analysis_date: str

    # 分析师团队输出
    technical_report: Optional[AnalystReport]
    fundamental_report: Optional[AnalystReport]
    news_report: Optional[AnalystReport]
    sentiment_report: Optional[AnalystReport]

    # 研究员辩论
    debate_state: Optional['DebateState']
    investment_plan: Optional[str]

    # 交易决策
    trade_decision: Optional[str]

    # 风险评估
    risk_state: Optional['RiskDebateState']
    final_decision: Optional[str]

    # 元数据
    metadata: Optional[Dict[str, Any]]


class DebateState(TypedDict):
    """
    多空辩论状态

    Attributes:
        bull_history: 看涨历史论点
        bear_history: 看跌历史论点
        history: 完整辩论历史
        current_response: 当前回应
        judge_decision: 评判决策
        round_count: 轮次计数
    """
    bull_history: List[str]
    bear_history: List[str]
    history: str
    current_response: str
    judge_decision: str
    round_count: int


class RiskDebateState(TypedDict):
    """
    风险辩论状态

    Attributes:
        aggressive_history: 激进观点历史
        conservative_history: 保守观点历史
        neutral_history: 中立观点历史
        history: 完整历史
        latest_speaker: 最新发言者
        current_responses: 当前各方回应
        judge_decision: 评判决策
        round_count: 轮次计数
    """
    aggressive_history: List[str]
    conservative_history: List[str]
    neutral_history: List[str]
    history: str
    latest_speaker: str
    current_responses: Dict[str, str]
    judge_decision: str
    round_count: int


@dataclass
class WorkflowConfig:
    """
    工作流配置

    Attributes:
        max_debate_rounds: 最大辩论轮数
        max_risk_rounds: 最大风险评估轮数
        selected_analysts: 选择的分析师列表
        enable_memory: 是否启用记忆系统
        enable_reflection: 是否启用反思系统
    """
    max_debate_rounds: int = 2
    max_risk_rounds: int = 1
    selected_analysts: Optional[List[str]] = None
    enable_memory: bool = True
    enable_reflection: bool = True


def create_initial_state(stock_code: str, stock_name: str = "") -> AnalysisState:
    """
    创建初始分析状态

    Args:
        stock_code: 股票代码
        stock_name: 股票名称

    Returns:
        初始化的状态字典
    """
    from datetime import datetime

    return AnalysisState(
        stock_code=stock_code,
        stock_name=stock_name,
        analysis_date=datetime.now().strftime("%Y-%m-%d"),
        technical_report=None,
        fundamental_report=None,
        news_report=None,
        sentiment_report=None,
        debate_state=None,
        investment_plan=None,
        trade_decision=None,
        risk_state=None,
        final_decision=None,
        metadata={}
    )


def create_initial_debate_state() -> DebateState:
    """创建初始辩论状态"""
    return DebateState(
        bull_history=[],
        bear_history=[],
        history="",
        current_response="",
        judge_decision="",
        round_count=0
    )


def create_initial_risk_state() -> RiskDebateState:
    """创建初始风险评估状态"""
    return RiskDebateState(
        aggressive_history=[],
        conservative_history=[],
        neutral_history=[],
        history="",
        latest_speaker="",
        current_responses={},
        judge_decision="",
        round_count=0
    )