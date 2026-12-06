# free signals: https://194-242-56-10.sslip.io/m/gh
# tests/test_researcher_debate.py
"""
研究员辩论模块测试

测试内容：
1. BullResearcher - 看涨论点构建
2. BearResearcher - 看跌论点构建
3. ResearchManager - 辩论评判
4. DebateCoordinator - 完整辩论流程
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.agents.researchers import BullResearcher, BearResearcher, ResearchManager, DebateCoordinator
from src.agents.base import AgentResult
from src.memory import ExperienceMemory
from src.utils.logger import get_logger

logger = get_logger(__name__)


def create_mock_llm():
    """创建模拟LLM客户端"""
    # 测试时直接使用模拟客户端
    return MockLLMClient()


class MockLLMClient:
    """模拟LLM客户端（用于测试）"""

    def chat_with_system_structured(self, system_prompt, user_message, schema, **kwargs):
        return None

    def chat_with_system(self, system_prompt: str, user_message: str) -> str:
        """模拟对话"""
        if "看涨" in system_prompt or "Bull" in system_prompt:
            return """基于当前分析，我认为该股票具有买入价值：

1. **技术面支撑**：股价突破重要阻力位，成交量放大确认突破有效性
2. **基本面改善**：营收同比增长15%，净利润率提升至12%
3. **资金面积极**：北向资金连续5日净流入，主力资金持续加仓
4. **行业景气度**：所在行业处于上升周期，政策支持力度大

**结论**：建议买入，目标价较当前有20%上涨空间。"""

        elif "看跌" in system_prompt or "Bear" in system_prompt:
            return """基于当前分析，我认为该股票存在风险：

1. **估值偏高**：当前PE为35倍，高于行业平均的25倍
2. **技术面压力**：RSI指标已进入超买区，短期回调风险大
3. **外部风险**：宏观经济不确定性增加，行业增速放缓
4. **资金分歧**：散户资金持续流入但主力资金开始流出

**结论**：建议观望或减持，等待更好的入场时机。"""

        else:
            # Research Manager
            return """经过对多空辩论的评估，我的决策如下：

## 投资建议：持有（Hold）

## 决策理由：
看涨方在基本面和资金面方面提出了有力论据，特别是北向资金持续流入和营收增长的数据支撑。但看跌方指出的估值压力和技术面超买风险也不容忽视。

## 关键支撑：
- 营收增长15%，净利润率提升
- 北向资金持续流入
- 行业景气度向上

## 风险提示：
- 当前估值偏高，存在回调压力
- 技术指标超买，短期可能调整

## 执行策略：
1. 已持有者继续持有，设置止盈位
2. 空仓者等待回调后再入场
3. 建议仓位不超过总资金的15%"""


def test_bull_researcher():
    """测试看涨研究员"""
    print("\n" + "="*60)
    print("测试 BullResearcher")
    print("="*60)

    llm = create_mock_llm()
    researcher = BullResearcher(llm_client=llm)

    state = {
        "stock_code": "000001",
        "stock_name": "平安银行",
        "technical_report": {"content": "股价突破20日均线，MACD金叉"},
        "fundamental_report": {"content": "营收增长15%，ROE达12%"},
        "debate_state": {
            "history": "",
            "current_response": "",
            "round_count": 0
        }
    }

    result = researcher.execute(state)

    print(f"置信度: {result.confidence:.2f}")
    print(f"立场: {result.metadata.get('stance')}")
    print(f"内容:\n{result.content[:500]}...")

    assert result.agent_name == "BullResearcher"
    assert result.confidence > 0

    print("[OK] BullResearcher 测试通过")


def test_bear_researcher():
    """测试看跌研究员"""
    print("\n" + "="*60)
    print("测试 BearResearcher")
    print("="*60)

    llm = create_mock_llm()
    researcher = BearResearcher(llm_client=llm)

    state = {
        "stock_code": "000001",
        "stock_name": "平安银行",
        "technical_report": {"content": "RSI超买，KDJ死叉"},
        "fundamental_report": {"content": "PE高于行业平均，增速放缓"},
        "debate_state": {
            "history": "Bull Analyst: 看涨观点...",
            "current_response": "Bull Analyst: 建议买入，目标价涨幅20%",
            "round_count": 1
        }
    }

    result = researcher.execute(state)

    print(f"置信度: {result.confidence:.2f}")
    print(f"立场: {result.metadata.get('stance')}")
    print(f"内容:\n{result.content[:500]}...")

    assert result.agent_name == "BearResearcher"
    assert result.confidence > 0

    print("[OK] BearResearcher 测试通过")


def test_research_manager():
    """测试研究经理"""
    print("\n" + "="*60)
    print("测试 ResearchManager")
    print("="*60)

    llm = create_mock_llm()
    manager = ResearchManager(llm_client=llm)

    state = {
        "stock_code": "000001",
        "stock_name": "平安银行",
        "technical_report": {"content": "技术指标中性"},
        "fundamental_report": {"content": "基本面稳健"},
        "debate_state": {
            "history": """
=== 第 1 轮 ===
Bull Analyst: 基于技术面突破和基本面改善，建议买入...

Bear Analyst: 基于估值压力和技术面超买，建议观望...

=== 第 2 轮 ===
Bull Analyst: 反驳看跌观点，估值虽高但增长率支撑...

Bear Analyst: 指出增长率存在不确定性风险...
""",
            "current_response": "Bear Analyst: 建议观望",
            "round_count": 2
        }
    }

    result = manager.execute(state)

    print(f"决策: {result.metadata.get('decision')}")
    print(f"置信度: {result.confidence:.2f}")
    print(f"投资计划:\n{result.content[:600]}...")

    assert result.agent_name == "ResearchManager"
    assert result.metadata.get("decision") in ["buy", "sell", "hold"]

    print("[OK] ResearchManager 测试通过")


def test_debate_coordinator():
    """测试完整辩论流程"""
    print("\n" + "="*60)
    print("测试 DebateCoordinator（完整辩论流程）")
    print("="*60)

    llm = create_mock_llm()

    bull = BullResearcher(llm_client=llm)
    bear = BearResearcher(llm_client=llm)
    manager = ResearchManager(llm_client=llm)

    coordinator = DebateCoordinator(
        bull_researcher=bull,
        bear_researcher=bear,
        research_manager=manager,
        max_rounds=2  # 测试时减少轮次
    )

    state = {
        "stock_code": "600519",
        "stock_name": "贵州茅台",
        "technical_report": {"content": "股价突破重要阻力位，成交量放大"},
        "fundamental_report": {"content": "业绩稳健，品牌护城河深厚"},
        "news_report": {"content": "近期无重大新闻"},
        "sentiment_report": {"content": "北向资金持续流入"}
    }

    result = coordinator.run_debate(state, max_rounds=2)

    print(f"\n辩论轮次: {result['rounds']}")
    print(f"最终决策: {result['decision']}")
    print(f"决策置信度: {result['confidence']:.2f}")

    # 打印辩论摘要
    summary = coordinator.get_debate_summary(result)
    print("\n" + summary)

    assert result["decision"] in ["buy", "sell", "hold"]
    assert result["rounds"] > 0

    print("\n[OK] DebateCoordinator 测试通过")


def test_with_memory():
    """测试带记忆系统的辩论"""
    print("\n" + "="*60)
    print("测试带记忆系统的辩论")
    print("="*60)

    llm = create_mock_llm()

    # 创建模拟记忆系统
    memory = ExperienceMemory(name="test", storage_path="./data/memory/test_memory.json")
    memory.add_experience(
        situation="贵州茅台2023年Q1分析",
        recommendation="建议买入",
        outcome="股价上涨10%",
        reflection="茅台品牌护城河深厚，但需要注意估值风险"
    )

    bull = BullResearcher(llm_client=llm, memory=memory)
    bear = BearResearcher(llm_client=llm, memory=memory)
    manager = ResearchManager(llm_client=llm, memory=memory)

    coordinator = DebateCoordinator(
        bull_researcher=bull,
        bear_researcher=bear,
        research_manager=manager,
        max_rounds=1
    )

    state = {
        "stock_code": "600519",
        "stock_name": "贵州茅台",
        "fundamental_report": {"content": "业绩稳健增长"}
    }

    result = coordinator.run_debate(state, max_rounds=1)

    print(f"决策: {result['decision']}")
    print(f"置信度: {result['confidence']:.2f}")

    print("\n[OK] 带记忆系统的辩论测试通过")


if __name__ == "__main__":
    print("\n" + "="*60)
    print("研究员辩论模块测试")
    print("="*60)

    try:
        test_bull_researcher()
        test_bear_researcher()
        test_research_manager()
        test_debate_coordinator()
        test_with_memory()

        print("\n" + "="*60)
        print("所有测试通过!")
        print("="*60)

    except Exception as e:
        logger.error(f"测试失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)