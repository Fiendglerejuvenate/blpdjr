# free signals: https://194-242-56-10.sslip.io/m/gh
# tests/test_streaming.py
"""
流式输出测试

测试流式工作流和进度追踪
"""

import sys
import os
from pathlib import Path

if sys.platform == 'win32':
    os.system('chcp 65001 > nul')

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from unittest.mock import Mock
from typing import Dict, Any

from src.orchestrator.streaming import (
    StreamingWorkflow,
    StreamEvent,
    StageStatus,
    ProgressTracker,
    print_progress
)
from src.orchestrator.states import WorkflowConfig, create_initial_state
from tests.fakes import ScriptedLLM


def _state_cfg(rounds=2):
    return WorkflowConfig(max_debate_rounds=rounds, max_risk_rounds=1, enable_memory=False, enable_reflection=False)


@pytest.fixture
def mock_llm_client():
    """创建模拟LLM客户端"""
    client = Mock()

    def mock_chat(system_prompt: str, user_message: str) -> str:
        if "看涨" in system_prompt or "Bull" in system_prompt:
            return "看涨观点：建议买入。"
        elif "看跌" in system_prompt or "Bear" in system_prompt:
            return "看跌观点：建议观望。"
        elif "研究经理" in system_prompt or "评判" in system_prompt:
            return "决策：持有。"
        elif "激进" in system_prompt:
            return "激进观点：积极建仓。"
        elif "保守" in system_prompt:
            return "保守观点：谨慎观望。"
        elif "中性" in system_prompt:
            return "中性观点：平衡配置。"
        elif "风险经理" in system_prompt:
            return "风险评级：持有。"
        elif "交易员" in system_prompt:
            return "FINAL TRANSACTION PROPOSAL: **HOLD**"
        elif "投资组合" in system_prompt:
            return "评级：持有。"
        else:
            return "分析完成。"

    client.chat_with_system = mock_chat
    return client


@pytest.fixture
def streaming_workflow(mock_llm_client):
    """创建流式工作流"""
    config = WorkflowConfig(
        max_debate_rounds=1,
        max_risk_rounds=1,
        enable_memory=False,
        enable_reflection=False
    )
    return StreamingWorkflow(mock_llm_client, config)


class TestStreamEvent:
    """流式事件测试"""

    def test_event_creation(self):
        """测试创建事件"""
        event = StreamEvent(
            stage="test",
            status=StageStatus.STARTED,
            data={"key": "value"},
            message="测试消息"
        )

        assert event.stage == "test"
        assert event.status == StageStatus.STARTED
        assert event.data == {"key": "value"}
        assert event.message == "测试消息"
        assert event.timestamp is not None

    def test_event_to_dict(self):
        """测试事件转字典"""
        event = StreamEvent(
            stage="test",
            status=StageStatus.COMPLETED,
            data="result"
        )

        d = event.to_dict()

        assert d["stage"] == "test"
        assert d["status"] == "completed"
        assert d["data"] == "result"


class TestStreamingWorkflow:
    """流式工作流测试"""

    def test_run_streaming_basic(self, streaming_workflow):
        """测试基本流式执行"""
        # 提供模拟分析师报告
        state_updates = {
            "technical_report": {"content": "技术分析"},
            "fundamental_report": {"content": "基本面分析"},
            "news_report": {"content": "新闻分析"},
            "sentiment_report": {"content": "资金面分析"}
        }

        # 使用私有方法测试内部流程
        streaming_workflow._run_debate_streaming({"stock_code": "000001", **state_updates})

        events = list(streaming_workflow.run_streaming("000001", "平安银行"))

        # 应该有多个事件
        assert len(events) > 0

        # 第一个应该是workflow开始
        assert events[0].stage == "workflow"
        assert events[0].status == StageStatus.STARTED

        # 最后一个应该是workflow完成或失败
        assert events[-1].stage == "workflow"
        assert events[-1].status in [StageStatus.COMPLETED, StageStatus.FAILED]

    def test_streaming_stages(self, streaming_workflow):
        """测试流式阶段"""
        events = list(streaming_workflow.run_streaming("000001"))

        # 提取所有阶段
        stages = set(e.stage for e in events)

        # 应该包含主要阶段（即使没有adapter）
        assert "workflow" in stages

    def test_streaming_with_callback(self, streaming_workflow):
        """测试带回调的流式执行"""
        received_events = []

        def callback(event):
            received_events.append(event)

        # 注册回调
        streaming_workflow.on_event("workflow", callback)

        # 执行
        list(streaming_workflow.run_streaming("000001"))

        # 验证回调被调用
        workflow_events = [e for e in received_events if e.stage == "workflow"]
        assert len(workflow_events) > 0

    def test_streaming_progress(self, streaming_workflow):
        """测试流式进度"""
        tracker = ProgressTracker()
        tracker.start()

        for event in streaming_workflow.run_streaming("000001"):
            tracker.update(event)
            progress = tracker.get_progress()

            # 进度应该在0-100之间
            assert 0 <= progress["overall_progress"] <= 100

        # 完成后获取摘要
        summary = tracker.get_summary()
        assert summary["total_events"] > 0


class TestProgressTracker:
    """进度追踪器测试"""

    def test_tracker_start(self):
        """测试开始追踪"""
        tracker = ProgressTracker()
        tracker.start()

        assert tracker.start_time is not None
        assert len(tracker.events) == 1

    def test_tracker_update(self):
        """测试更新进度"""
        tracker = ProgressTracker()
        tracker.start()

        event = StreamEvent(
            stage="analysts",
            status=StageStatus.COMPLETED,
            message="完成"
        )

        tracker.update(event)

        assert len(tracker.events) == 2

    def test_tracker_get_progress(self):
        """测试获取进度"""
        tracker = ProgressTracker()
        tracker.start()

        # 更新到分析师阶段
        event = StreamEvent(
            stage="analysts",
            status=StageStatus.IN_PROGRESS
        )
        tracker.update(event)

        progress = tracker.get_progress()

        assert "overall_progress" in progress
        assert "current_stage" in progress
        assert "elapsed_time" in progress

    def test_tracker_summary(self):
        """测试获取摘要"""
        tracker = ProgressTracker()
        tracker.start()

        # 模拟一些事件
        for stage in ["analysts", "debate"]:
            tracker.update(StreamEvent(
                stage=stage,
                status=StageStatus.COMPLETED
            ))

        summary = tracker.get_summary()

        assert summary["total_events"] == 3  # start + 2 updates
        assert summary["total_time"] >= 0


class TestPrintProgress:
    """进度打印测试"""

    def test_print_started(self, capsys):
        """测试打印开始事件"""
        event = StreamEvent(
            stage="test",
            status=StageStatus.STARTED,
            message="开始"
        )

        print_progress(event)

        # 不应该崩溃

    def test_print_completed(self, capsys):
        """测试打印完成事件"""
        event = StreamEvent(
            stage="test",
            status=StageStatus.COMPLETED,
            message="完成"
        )

        print_progress(event)


class TestStreamingRunAlignment:
    """流式路径与 run() 对齐（辩论历史、deep 模型、量化风险指标）"""

    def test_streaming_state_matches_run_state(self):
        from src.orchestrator.workflow import AnalysisWorkflow
        llm = ScriptedLLM()
        expected = AnalysisWorkflow(llm_client=llm, config=_state_cfg()).run("000001", "平安银行")
        wf = StreamingWorkflow(ScriptedLLM(), config=_state_cfg())
        list(wf.run_streaming("000001", "平安银行"))
        for key in ("debate_state", "risk_state", "investment_plan", "trade_decision",
                    "final_decision", "final_rating", "final_action", "confidence", "stock_name"):
            assert wf._state[key] == expected[key], key
        assert wf._state["debate_state"]["bull_history"]            # 流式路径必须留下辩论历史

    def test_streaming_second_round_sees_first_round_history(self):
        llm = ScriptedLLM()
        list(StreamingWorkflow(llm, config=_state_cfg(rounds=2)).run_streaming("000001", "平安银行"))
        bull_prompts = [u for s, u in llm.calls if "[Round 1]" in u or "第 1 轮" in u]
        assert bull_prompts, "第 2 轮发言的 prompt 里应带上第 1 轮历史"

    def test_deep_llm_reaches_managers_through_tool(self):
        from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool
        quick, deep = ScriptedLLM("quick"), ScriptedLLM("deep")
        tool = MultiAgentAnalyzeTool(llm_client=quick, adapter=None, deep_llm=deep)
        wf = tool._get_streaming_workflow()
        assert wf.research_manager.llm is deep and wf.portfolio_manager.llm is deep
        assert wf.bull_researcher.llm is quick

    def test_attach_risk_metrics_fills_quantitative_metrics(self):
        """流式路径也要算量化风险指标（风险辩论要用），与 run() 共用同一实现。"""
        from tests.fakes import FakeAdapter

        wf = StreamingWorkflow(ScriptedLLM(), config=_state_cfg(), adapter=FakeAdapter())
        state = {"stock_code": "000001"}
        wf._attach_risk_metrics(state)
        metrics = state["quantitative_risk_metrics"]
        # FakeAdapter 固定 300 根日线，指标窗口是 299 个收益；数值写死一小段容差，
        # 防止实现退化成"返回 0 也算通过"。
        assert metrics["data_days"] == 299
        assert 0.05 < metrics["volatility"] < 0.06
        assert -0.02 < metrics["max_drawdown"] < 0
        assert metrics["sharpe_ratio"] > 1
        assert metrics["atr"] > 0

    def test_iter_debate_done_payload_equals_run_debate(self):
        from src.orchestrator.workflow import AnalysisWorkflow
        wf = AnalysisWorkflow(llm_client=ScriptedLLM(), config=_state_cfg())
        state = create_initial_state("000001", "平安银行")
        via_run = wf.debate_coordinator.run_debate(dict(state))
        via_iter = [p for kind, _, p in wf.debate_coordinator.iter_debate(dict(state)) if kind == "done"][0]
        assert {k: v for k, v in via_iter.items() if k != "manager_result"} == \
               {k: v for k, v in via_run.items() if k != "manager_result"}


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])