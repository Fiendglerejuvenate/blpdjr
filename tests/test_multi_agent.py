# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# tests/test_multi_agent.py
"""
多智能体系统集成测试

测试完整的分析流程和组件协作
"""

import sys
import os
from pathlib import Path

# 设置控制台编码
if sys.platform == 'win32':
    os.system('chcp 65001 > nul')

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from unittest.mock import Mock, MagicMock, patch
from typing import Dict, Any

from src.orchestrator import WorkflowConfig, create_workflow
from src.orchestrator.workflow import AnalysisWorkflow
from src.orchestrator.states import (
    create_initial_state,
    create_initial_debate_state,
    create_initial_risk_state
)
from src.memory import ExperienceMemory
from src.agents.base import AgentResult


# ==================== Mock Fixtures ====================

@pytest.fixture
def mock_llm_client():
    """创建模拟LLM客户端"""
    client = Mock()

    def mock_chat(system_prompt: str, user_message: str) -> str:
        """模拟对话响应"""
        if "看涨" in system_prompt or "Bull" in system_prompt:
            return """基于当前分析，我认为该股票具有买入价值：

1. 技术面支撑：股价突破重要阻力位，成交量放大
2. 基本面改善：营收同比增长，ROE处于健康水平
3. 资金面积极：北向资金持续流入

**结论**：建议买入，目标价有15%上涨空间。"""
        elif "看跌" in system_prompt or "Bear" in system_prompt:
            return """基于当前分析，我认为该股票存在风险：

1. 估值偏高：当前PE高于行业平均
2. 技术面压力：RSI指标已进入超买区
3. 外部风险：宏观经济不确定性增加

**结论**：建议观望，等待更好时机。"""
        elif "研究经理" in system_prompt or "ResearchManager" in system_prompt or "评判" in system_prompt:
            return """## 投资建议：持有

## 决策理由：
看涨方在技术面和资金面提出了有力论据。但看跌方指出的估值风险需关注。

## 执行策略：
1. 已持有者继续持有，设置止盈位
2. 空仓者等待回调后再入场
3. 建议仓位不超过总资金的15%"""
        elif "激进" in system_prompt or "Aggressive" in system_prompt:
            return """激进观点：当前是较好的入场时机，建议积极建仓。
风险可控，收益预期较高。"""
        elif "保守" in system_prompt or "Conservative" in system_prompt:
            return """保守观点：建议谨慎观望，当前风险大于机会。
等待更多确定性信号。"""
        elif "中性" in system_prompt or "Neutral" in system_prompt:
            return """中性观点：市场处于平衡状态，建议持有观望。
可适当配置，但不宜过度。"""
        elif "风险经理" in system_prompt or "RiskManager" in system_prompt:
            return """**评级**：持有
**仓位建议**：30-50%
**风险提示**：关注市场波动"""
        elif "交易员" in system_prompt or "Trader" in system_prompt:
            return """FINAL TRANSACTION PROPOSAL: **HOLD**

操作建议：观望为主
仓位建议：轻仓"""
        elif "投资组合" in system_prompt or "Portfolio" in system_prompt:
            return """**评级**：持有
**建议仓位**：30-50%
**执行策略**：分批建仓，设置止损"""
        else:
            return "分析完成。"

    client.chat_with_system = mock_chat
    client.chat_with_system_structured = Mock(return_value=None)
    return client


@pytest.fixture
def mock_memory():
    """创建模拟记忆系统"""
    memory = Mock(spec=ExperienceMemory)
    memory.get_similar_experiences = Mock(return_value=[])
    memory.add_experience = Mock()
    return memory


@pytest.fixture
def workflow_config():
    """创建测试用工作流配置"""
    return WorkflowConfig(
        max_debate_rounds=1,
        max_risk_rounds=1,
        enable_memory=False,
        enable_reflection=False
    )


@pytest.fixture
def workflow(mock_llm_client, workflow_config):
    """创建测试用工作流"""
    return AnalysisWorkflow(
        llm_client=mock_llm_client,
        config=workflow_config
    )


@pytest.fixture
def sample_analyst_reports():
    """创建模拟分析师报告"""
    return {
        "technical_report": {
            "content": "技术分析：MACD金叉，股价站上MA20，成交量放大。趋势向上。"
        },
        "fundamental_report": {
            "content": "基本面：PE 5.2倍，PB 0.55倍，估值较低。ROE 11.5%。"
        },
        "news_report": {
            "content": "新闻分析：公司发布回购计划，机构调研活跃。"
        },
        "sentiment_report": {
            "content": "资金面：北向资金净流入，主力资金持续加仓。"
        }
    }


# ==================== 单元测试 ====================

class TestStateManagement:
    """状态管理测试"""

    def test_create_initial_state(self):
        """测试创建初始状态"""
        state = create_initial_state("000001", "平安银行")

        assert state["stock_code"] == "000001"
        assert state["stock_name"] == "平安银行"
        assert state["analysis_date"] is not None
        assert state["technical_report"] is None
        assert state["debate_state"] is None

    def test_create_initial_debate_state(self):
        """测试创建初始辩论状态"""
        state = create_initial_debate_state()

        assert state["bull_history"] == []
        assert state["bear_history"] == []
        assert state["history"] == ""
        assert state["round_count"] == 0

    def test_create_initial_risk_state(self):
        """测试创建初始风险状态"""
        state = create_initial_risk_state()

        assert state["aggressive_history"] == []
        assert state["conservative_history"] == []
        assert state["neutral_history"] == []
        assert state["round_count"] == 0


class TestMemorySystem:
    """记忆系统测试"""

    def test_add_experience(self):
        """测试添加经验"""
        memory = ExperienceMemory("test")

        memory.add_experience(
            situation="MACD金叉，股价突破MA20",
            recommendation="买入",
            outcome="收益5%",
            reflection="MACD金叉有效，可参考"
        )

        assert len(memory.situations) == 1
        assert len(memory.recommendations) == 1

    def test_get_similar_experiences(self):
        """测试检索相似经验"""
        memory = ExperienceMemory("test")

        # 添加多条经验
        memory.add_experience(
            situation="MACD金叉，股价突破MA20",
            recommendation="买入",
            outcome="收益5%",
            reflection="MACD金叉有效"
        )
        memory.add_experience(
            situation="MACD死叉，股价跌破MA20",
            recommendation="卖出",
            outcome="避免亏损",
            reflection="MACD死叉需警惕"
        )

        # 检索相似经验
        similar = memory.get_similar_experiences("MACD出现金叉信号", n_matches=1)

        assert len(similar) == 1
        assert "金叉" in similar[0]["situation"]

    def test_memory_persistence(self, tmp_path):
        """测试记忆持久化"""
        storage_path = str(tmp_path / "test_memory.json")

        # 创建并保存
        memory1 = ExperienceMemory("test", storage_path)
        memory1.add_experience(
            situation="测试情境",
            recommendation="测试建议",
            outcome="测试结果",
            reflection="测试反思"
        )

        # 重新加载
        memory2 = ExperienceMemory("test", storage_path)

        assert len(memory2.situations) == 1
        assert memory2.situations[0] == "测试情境"


class TestAgentResult:
    """智能体结果测试"""

    def test_agent_result_creation(self):
        """测试创建智能体结果"""
        result = AgentResult(
            agent_name="TestAgent",
            content="测试内容",
            confidence=0.8,
            metadata={"key": "value"}
        )

        assert result.agent_name == "TestAgent"
        assert result.content == "测试内容"
        assert result.confidence == 0.8
        assert result.metadata["key"] == "value"

    def test_agent_result_to_dict(self):
        """测试结果转字典"""
        result = AgentResult(
            agent_name="TestAgent",
            content="测试内容",
            confidence=0.8,
            metadata={"key": "value"}
        )

        d = result.to_dict()

        assert d["agent_name"] == "TestAgent"
        assert d["content"] == "测试内容"
        assert d["confidence"] == 0.8


# ==================== 集成测试 ====================

class TestDebateIntegration:
    """辩论集成测试"""

    def test_research_debate_flow(self, workflow, sample_analyst_reports):
        """测试研究员辩论流程"""
        state = create_initial_state("000001", "平安银行")
        state.update(sample_analyst_reports)

        # 运行辩论
        debate_result = workflow._run_debate(state)

        assert debate_result is not None
        assert debate_result.get("decision") in ["buy", "sell", "hold"]
        assert debate_result.get("round_count", 0) > 0

    def test_risk_debate_flow(self, workflow, sample_analyst_reports):
        """测试风险辩论流程"""
        state = create_initial_state("000001", "平安银行")
        state.update(sample_analyst_reports)
        state["investment_plan"] = "测试投资计划"
        state["trade_decision"] = "测试交易决策"

        # 运行风险评估
        risk_result = workflow._run_risk_assessment(state)

        assert risk_result is not None
        assert "rating" in risk_result or "decision" in risk_result


class TestWorkflowIntegration:
    """工作流集成测试"""

    def test_workflow_with_mock_reports(self, workflow, sample_analyst_reports):
        """测试完整工作流（使用模拟报告）"""
        state = create_initial_state("000001", "平安银行")
        state.update(sample_analyst_reports)

        # Step 2: 研究员辩论
        debate_result = workflow._run_debate(state)
        state["debate_state"] = debate_result
        state["investment_plan"] = debate_result.get("investment_plan", "")

        assert debate_result.get("decision") is not None

        # Step 3: 交易员决策
        trade_result = workflow.trader.execute(state)
        state["trade_decision"] = trade_result.content

        assert trade_result.content is not None

        # Step 4: 风险评估
        risk_result = workflow._run_risk_assessment(state)
        state["risk_state"] = risk_result

        assert risk_result is not None

        # Step 5: 最终决策
        final_result = workflow.portfolio_manager.execute(state)

        assert final_result.content is not None
        # 兜底自由文本拿不到置信度，必须是 None 而不是编造的数字
        assert final_result.confidence is None and final_result.metadata["structured"] is False

    def test_workflow_summary(self, workflow):
        """测试工作流摘要生成"""
        result = {
            "stock_code": "000001",
            "stock_name": "平安银行",
            "analysis_date": "2026-03-24",
            "final_decision": "建议持有",
            "final_rating": "持有",
            "final_action": "hold",
            "confidence": 0.7,
            "debate_state": {
                "round_count": 2,
                "decision": "hold",
                "investment_plan": "投资计划摘要..."
            },
            "risk_state": {
                "rating": "持有",
                "round_count": 3
            }
        }

        summary = workflow.get_summary(result)

        assert "平安银行" in summary
        assert "000001" in summary
        assert "最终决策" in summary


# ==================== 端到端测试 ====================

class TestEndToEnd:
    """端到端测试"""

    @pytest.mark.slow
    def test_full_workflow_mock(self, mock_llm_client, workflow_config):
        """测试完整工作流（Mock LLM）"""
        workflow = AnalysisWorkflow(mock_llm_client, workflow_config)

        # 运行完整工作流
        result = workflow.run("000001", "平安银行")

        # 验证结果
        assert result is not None
        assert result.get("stock_code") == "000001"
        # 注意：没有adapter时，分析师步骤会被跳过

    @pytest.mark.slow
    def test_decision_consistency(self, mock_llm_client, workflow_config):
        """测试决策一致性（多次运行应产生相似结果）"""
        workflow = AnalysisWorkflow(mock_llm_client, workflow_config)

        results = []
        for _ in range(3):
            result = workflow.run("000001", "平安银行")
            results.append(result.get("final_action", "hold"))

        # 验证决策一致性
        from collections import Counter
        distribution = Counter(results)

        # 至少有一个决策出现2次以上
        assert distribution.most_common(1)[0][1] >= 2


# ==================== 边界条件测试 ====================

class TestEdgeCases:
    """边界条件测试"""

    def test_empty_stock_code(self, workflow):
        """测试空股票代码"""
        result = workflow.run("", "")

        # 应该能处理，不崩溃
        assert result is not None

    def test_missing_analyst_reports(self, workflow):
        """测试缺失分析师报告"""
        state = create_initial_state("000001")
        # 不添加分析师报告

        # 应该能继续执行，使用空报告
        debate_result = workflow._run_debate(state)

        assert debate_result is not None

    def test_none_values_in_state(self, workflow):
        """测试状态中的None值"""
        state = {
            "stock_code": "000001",
            "stock_name": None,
            "technical_report": None,
            "fundamental_report": None,
        }

        # 应该能处理None值
        debate_result = workflow._run_debate(state)

        assert debate_result is not None


# ==================== 性能基准测试 ====================

class TestPerformance:
    """性能测试"""

    @pytest.mark.slow
    def test_workflow_duration(self, mock_llm_client, workflow_config):
        """测试工作流执行时间"""
        import time

        workflow = AnalysisWorkflow(mock_llm_client, workflow_config)

        start = time.time()
        workflow.run("000001", "平安银行")
        elapsed = time.time() - start

        # Mock LLM应该很快
        assert elapsed < 30  # 30秒内完成

    def test_memory_retrieval_performance(self):
        """测试记忆检索性能"""
        import time

        memory = ExperienceMemory("test")

        # 添加100条经验
        for i in range(100):
            memory.add_experience(
                situation=f"测试情境{i}" * 10,
                recommendation=f"建议{i}",
                outcome=f"结果{i}",
                reflection=f"反思{i}"
            )

        # 检索性能测试
        start = time.time()
        for _ in range(10):
            memory.get_similar_experiences("测试情境", n_matches=5)
        elapsed = time.time() - start

        # 10次检索应在1秒内完成
        assert elapsed < 1.0


# ==================== 报告渲染 ====================

def test_format_result_renders_debate_speeches_and_stock_name():
    """多空历史是字符串，渲染不能当列表取；股票名要出现在标题里。"""
    from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool

    tool = MultiAgentAnalyzeTool(None, None)
    result = {
        "stock_code": "300308",
        "stock_name": "中际旭创",
        "final_decision": "持有",
        "debate_state": {
            "bull_history": "\n[Round 1]\n看涨理由：订单饱满\n",
            "bear_history": "\n[Round 2]\n看跌理由：估值偏高\n",
            "round_count": 2,  # 多空各一次发言 = 1 轮
            "judge_decision": "投资建议：持有",
        },
    }

    text = tool._format_result(result, 1.0)

    assert "[AGENT] 中际旭创(300308)" in text
    assert "辩论轮数: 1" in text
    assert "看涨理由：订单饱满" in text
    assert "看跌理由：估值偏高" in text


def test_format_result_renders_risk_speeches_from_string_history():
    """风险历史也是字符串（逐轮 +=），“按列表取 [-1]”只会拿到换行。"""
    from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool

    tool = MultiAgentAnalyzeTool(None, None)
    result = {
        "stock_code": "300308",
        "stock_name": "中际旭创",
        "final_decision": "持有",
        "risk_state": {
            "aggressive_history": "\n[Round 1]\nAggressive Analyst: 积极建仓\n",
            "conservative_history": "\n[Round 1]\nConservative Analyst: 谨慎观望\n",
            "neutral_history": "\n[Round 1]\nNeutral Analyst: 平衡配置\n",
            "judge_decision": "风险评级：持有",
        },
    }

    text = tool._format_result(result, 1.0)

    assert "激进观点" in text and "积极建仓" in text
    assert "保守观点" in text and "谨慎观望" in text
    assert "中性观点" in text and "平衡配置" in text


# ==================== 运行测试 ====================
if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])