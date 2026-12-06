# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# tests/test_web_agent_trace.py
"""Agent 结构化出口与工具事件外送测试

覆盖三件事：
1. ``chat_with_trace`` 把意图、工具起止、直接回复暴露成统一事件字典；
2. ``chat()`` 的返回值与 ``chat_with_trace().text`` 逐字相同（CLI 行为不变）；
3. 深度分析工具在传入 ``event_sink`` 时不再占用终端进度条，事件原样外送。
"""

import sys
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.conversation.agent import StockAnalysisAgent
from src.conversation.tools.base import BaseTool, ToolResult
from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool
from tests.fakes import CapturingLLM, FakeAdapter, ScriptedLLM


class EchoTool(BaseTool):
    """测试替身：名字与标准分析工具相同，回显参数。"""

    @property
    def name(self):
        return "analyze_stock"

    @property
    def description(self):
        return "回显\n第二行"

    def execute(self, code, depth="standard", style="professional"):
        return ToolResult(
            success=True,
            data={"code": code},
            display_text=f"报告 {code}",
            context_update={"last_analysis": {"code": code, "name": "测试股份", "depth": depth}},
        )


class RaisingTool(EchoTool):
    def execute(self, code, **kwargs):
        raise RuntimeError("boom")


def _agent(tool):
    return StockAnalysisAgent(CapturingLLM(), FakeAdapter(), tools=[tool])


def test_chat_with_trace_exposes_intent_and_tool_result():
    events = []
    out = _agent(EchoTool()).chat_with_trace("分析 000001", event_sink=events.append)
    assert out.tool == "analyze_stock" and out.result.success and out.result.data == {"code": "000001"}
    assert events[0]["stage"] == "intent" and events[0]["data"]["arguments"]["code"] == "000001"
    assert events[-1]["stage"] == "tool:analyze_stock" and events[-1]["status"] == "completed"
    assert all({"stage", "status", "data", "message", "timestamp"} <= set(e) for e in events)


def test_chat_text_equals_chat_with_trace_text():
    agent = _agent(EchoTool())
    assert agent.chat("分析 000001") == agent.chat_with_trace("分析 000001").text


def test_chat_with_trace_captures_tool_exception():
    events = []
    out = _agent(RaisingTool()).chat_with_trace("分析 000001", event_sink=events.append)
    assert out.error is not None and out.text.startswith("抱歉，处理您的请求时出错")
    assert events[-1]["status"] == "failed"


def test_multi_agent_tool_forwards_events_without_rich_display(monkeypatch):
    import src.conversation.tools.multi_agent_analyze_tool as module

    rich = Mock()
    monkeypatch.setattr(module, "RichProgressDisplay", rich)

    from src.orchestrator.states import WorkflowConfig
    from src.orchestrator.streaming import StageStatus

    cfg = WorkflowConfig(max_debate_rounds=1, max_risk_rounds=1, enable_memory=False, enable_reflection=False)
    tool = MultiAgentAnalyzeTool(llm_client=ScriptedLLM("quick"), adapter=FakeAdapter(), config=cfg)
    events = []
    result = tool.execute("000001", debate_rounds=1, risk_rounds=1, save_memory=False, event_sink=events.append)
    assert result.success
    rich.assert_not_called()

    # 只断言首尾会漏掉「中间阶段全丢」的回归（变异测试验证过），这里锁住五个阶段
    stages = [event.stage for event in events]
    assert stages[0] == "workflow" and events[-1].status == StageStatus.COMPLETED
    for required in ("workflow", "analysts", "analyst_technical_report", "debate", "debate_bull",
                     "debate_bear", "trader", "risk", "risk_aggressive", "final"):
        assert required in stages, f"缺少阶段事件: {required}"
    completed = {event.stage for event in events if event.status == StageStatus.COMPLETED}
    for required in ("analysts", "debate", "trader", "risk", "final"):
        assert required in completed, f"阶段未收到完成事件: {required}"


class StreamingEchoTool(EchoTool):
    """带流式事件的替身：验证 agent 把 StreamEvent 对象转成五键事件字典。"""

    def execute(self, code, depth="standard", style="professional", event_sink=None):
        from src.orchestrator.streaming import StageStatus, StreamEvent

        if event_sink is not None:
            event_sink(StreamEvent(
                stage="analysts",
                status=StageStatus.COMPLETED,
                data={"analyst_count": 4},
                message="四路分析完成",
            ))
        return ToolResult(success=True, data={"code": code}, display_text=f"报告 {code}")


def test_stream_event_is_converted_to_five_key_dict():
    events = []
    out = _agent(StreamingEchoTool()).chat_with_trace("分析 000001", event_sink=events.append)
    assert out.text == "报告 000001"
    forwarded = [e for e in events if e["stage"] == "analysts"]
    assert len(forwarded) == 1
    assert forwarded[0]["status"] == "completed"
    assert forwarded[0]["data"] == {"analyst_count": 4}
    assert {"stage", "status", "data", "message", "timestamp"} <= set(forwarded[0])


def test_sink_failure_does_not_break_analysis():
    """Web 端断连时 sink 会抛错；分析结果仍必须正常返回。"""
    def broken_sink(event):
        raise ConnectionResetError("client gone")

    out = _agent(EchoTool()).chat_with_trace("分析 000001", event_sink=broken_sink)
    assert out.error is None
    assert out.text == "报告 000001"
    assert out.result is not None and out.result.success


def test_streaming_tool_with_broken_sink_still_returns_result():
    """流式工具 + 断连 sink：events 外送全失败，分析结果仍完整。"""
    def broken_sink(event):
        raise BrokenPipeError("client gone")

    out = _agent(StreamingEchoTool()).chat_with_trace("分析 000001", event_sink=broken_sink)
    assert out.error is None and out.text == "报告 000001"
    assert out.result is not None and out.result.success


def _deep_events():
    from src.orchestrator.states import WorkflowConfig

    cfg = WorkflowConfig(max_debate_rounds=1, max_risk_rounds=1,
                         enable_memory=False, enable_reflection=False)
    tool = MultiAgentAnalyzeTool(llm_client=ScriptedLLM("quick"), adapter=FakeAdapter(), config=cfg)
    events = []
    tool.execute("000001", debate_rounds=1, risk_rounds=1, save_memory=False, event_sink=events.append)
    return events


def test_every_substage_starts_before_it_completes():
    """进度行要能看出"谁在跑"：每个子阶段都必须先发 STARTED 再发 COMPLETED。"""
    from src.orchestrator.streaming import StageStatus

    events = _deep_events()
    seen = {}
    for event in events:
        seen.setdefault(event.stage, []).append(event.status)

    subs = [stage for stage in seen if stage.startswith(("analyst_", "debate_", "risk_"))]
    assert subs, "没有子阶段事件"
    for stage in subs:
        statuses = seen[stage]
        assert StageStatus.STARTED in statuses, f"{stage} 没有 started 事件"
        assert statuses.index(StageStatus.STARTED) < statuses.index(StageStatus.COMPLETED)

    # 四个分析师的 STARTED 必须都在第一个 COMPLETED 之前（跑完才补发等于没发）
    flat = [(event.stage, event.status) for event in events]
    last_start = max(i for i, (stage, status) in enumerate(flat)
                     if stage.startswith("analyst_") and status == StageStatus.STARTED)
    first_done = min(i for i, (stage, status) in enumerate(flat)
                     if stage.startswith("analyst_") and status == StageStatus.COMPLETED)
    assert last_start < first_done


def test_analyst_failure_emits_no_false_completion(monkeypatch):
    """分析师抛错时只能有 workflow failed，不能出现假的子阶段 completed。"""
    from src.orchestrator.states import WorkflowConfig
    from src.orchestrator.streaming import StageStatus, StreamingWorkflow

    cfg = WorkflowConfig(max_debate_rounds=1, max_risk_rounds=1,
                         enable_memory=False, enable_reflection=False)
    workflow = StreamingWorkflow(ScriptedLLM("quick"), config=cfg, adapter=FakeAdapter())
    monkeypatch.setattr(workflow.analyst_team, "analyze",
                        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("analyst boom")))

    stages = [(event.stage, event.status) for event in workflow.run_streaming("000001")]
    assert ("workflow", StageStatus.FAILED) in stages
    assert not [1 for stage, status in stages
                if stage.startswith("analyst_") and status == StageStatus.COMPLETED]
