# src/orchestrator/__init__.py
"""
工作流编排模块

包含：
- states: 状态定义
- workflow: 工作流编排
- streaming: 流式输出
- progress_display: 进度显示
"""

from .states import (
    AnalysisState,
    DebateState,
    RiskDebateState,
    WorkflowConfig,
    AnalystReport,
    create_initial_state,
    create_initial_debate_state,
    create_initial_risk_state
)

# 延迟导入 workflow 以避免循环导入
def get_workflow():
    """延迟导入 AnalysisWorkflow"""
    from .workflow import AnalysisWorkflow
    return AnalysisWorkflow

def create_workflow(*args, **kwargs):
    """延迟创建工作流"""
    from .workflow import AnalysisWorkflow
    return AnalysisWorkflow(*args, **kwargs)

def get_streaming_workflow():
    """延迟导入 StreamingWorkflow"""
    from .streaming import StreamingWorkflow
    return StreamingWorkflow

def create_progress_display(verbose=True):
    """创建进度显示器"""
    from .progress_display import RichProgressDisplay
    return RichProgressDisplay(verbose=verbose)

__all__ = [
    # 状态类
    "AnalysisState",
    "DebateState",
    "RiskDebateState",
    "WorkflowConfig",
    "AnalystReport",
    # 工厂函数
    "create_initial_state",
    "create_initial_debate_state",
    "create_initial_risk_state",
    # 工作流
    "get_workflow",
    "create_workflow",
    "get_streaming_workflow",
    "create_progress_display",
]