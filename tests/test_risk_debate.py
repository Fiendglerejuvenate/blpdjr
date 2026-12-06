# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# tests/test_risk_debate.py
"""
风险管理团队测试

测试内容：
1. AggressiveAnalyst - 激进论点构建
2. ConservativeAnalyst - 保守论点构建
3. NeutralAnalyst - 中性论点构建
4. RiskManager - 风险辩论评判
5. RiskDebateCoordinator - 完整风险辩论流程
"""

import sys
import os
from pathlib import Path

# 设置控制台编码
if sys.platform == 'win32':
    os.system('chcp 65001 > nul')

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest

from dotenv import load_dotenv
load_dotenv()

# 三个用例都要真实调用 LLM（create_llm_client + 辩论全程），
# 没有网络或没有可用 key 时会抛 APIConnectionError，必须默认跳过。
pytestmark = pytest.mark.live

from src.agents.risk import (
    AggressiveAnalyst,
    ConservativeAnalyst,
    NeutralAnalyst,
    RiskManager,
    RiskDebateCoordinator
)
from src.agents.base import AgentResult
from src.llm import create_llm_client
from src.memory import ExperienceMemory
from src.utils.logger import get_logger

logger = get_logger(__name__)


def safe_print(text):
    """安全打印，处理编码问题"""
    if not text:
        return
    try:
        if sys.platform == 'win32':
            replacements = {
                '\u2705': '[OK]',
                '\u274c': '[X]',
                '\u2b50': '*',
                '\u2605': '*',
                '\u2606': '*',
                '\u2191': '^',
                '\u2193': 'v',
                '\u2192': '->',
                '\u2190': '<-',
                '\u2713': '[OK]',
                '\u2717': '[X]',
            }
            for old, new in replacements.items():
                text = text.replace(old, new)
            text = text.encode('gbk', errors='replace').decode('gbk')
        print(text)
    except Exception:
        print(str(text)[:500])


def get_llm_client():
    """获取LLM客户端"""
    try:
        llm = create_llm_client()
        print("[OK] LLM客户端初始化成功")
        return llm
    except Exception as e:
        print(f"[FAIL] LLM客户端初始化失败: {e}")
        return None


def test_individual_analysts():
    """单独测试各分析师"""
    print("\n" + "="*70)
    print("单独测试风险管理分析师")
    print("="*70)

    llm = get_llm_client()
    if not llm:
        return

    # 创建分析师
    aggressive = AggressiveAnalyst(llm_client=llm)
    conservative = ConservativeAnalyst(llm_client=llm)
    neutral = NeutralAnalyst(llm_client=llm)

    # 模拟投资计划
    investment_plan = """
投资计划：买入平安银行(000001)
- 入场价格：11.20元
- 目标价格：12.50元（+12%）
- 止损价格：10.50元（-6%）
- 建议仓位：15%
- 持有期限：3-6个月

理由：
1. 估值低：PB 0.55倍，PE 5.2倍
2. 资金流入：北向资金持续买入
3. 技术面：MACD金叉，突破20日均线
"""

    state = {
        "stock_code": "000001",
        "stock_name": "平安银行",
        "investment_plan": investment_plan,
        "fundamental_report": {"content": "PB 0.55倍，PE 5.2倍，ROE 11.5%"},
        "risk_debate_state": {
            "history": "",
            "count": 0,
            "current_aggressive_response": "",
            "current_conservative_response": "",
            "current_neutral_response": ""
        }
    }

    print("\n--- 激进分析师 ---")
    aggressive_result = aggressive.execute(state)
    safe_print(aggressive_result.content)
    print(f"\n置信度: {aggressive_result.confidence:.2f}")

    # 更新状态
    state["risk_debate_state"]["current_aggressive_response"] = aggressive_result.content

    print("\n--- 保守分析师 ---")
    conservative_result = conservative.execute(state)
    safe_print(conservative_result.content)
    print(f"\n置信度: {conservative_result.confidence:.2f}")

    # 更新状态
    state["risk_debate_state"]["current_conservative_response"] = conservative_result.content

    print("\n--- 中性分析师 ---")
    neutral_result = neutral.execute(state)
    safe_print(neutral_result.content)
    print(f"\n置信度: {neutral_result.confidence:.2f}")


def test_risk_debate_coordinator():
    """测试完整风险辩论流程"""
    print("\n" + "="*70)
    print("测试风险辩论协调器")
    print("="*70)

    llm = get_llm_client()
    if not llm:
        return

    # 创建分析师
    aggressive = AggressiveAnalyst(llm_client=llm)
    conservative = ConservativeAnalyst(llm_client=llm)
    neutral = NeutralAnalyst(llm_client=llm)
    manager = RiskManager(llm_client=llm)

    coordinator = RiskDebateCoordinator(
        aggressive_analyst=aggressive,
        conservative_analyst=conservative,
        neutral_analyst=neutral,
        risk_manager=manager,
        max_rounds=1
    )

    # 模拟投资计划
    state = {
        "stock_code": "600519",
        "stock_name": "贵州茅台",
        "investment_plan": """
投资计划：增持贵州茅台(600519)
- 当前价格：1680元
- 目标价格：1950元（+16%）
- 止损价格：1500元（-11%）
- 建议仓位：10%

理由：
1. 品牌护城河深厚，毛利率90%+
2. ROE 30%，盈利能力强
3. 消费升级受益者
""",
        "fundamental_report": {"content": "毛利率90%，ROE 30%，品牌价值高"},
        "technical_report": {"content": "股价高位震荡，RSI中性"},
        "news_report": {"content": "消费复苏预期"},
        "sentiment_report": {"content": "北向资金持续流入"}
    }

    print(f"\n股票: {state['stock_name']} ({state['stock_code']})")
    print("运行风险辩论...\n")

    result = coordinator.run_debate(state, max_rounds=1)

    print("\n" + "="*70)
    print("风险辩论结果")
    print("="*70)
    print(f"辩论发言次数: {result['rounds']}")
    print(f"最终评级: {result['rating'].upper()}")
    print(f"决策置信度: {result['confidence']:.2%}")

    print("\n" + "-"*70)
    print("最终交易决策:")
    print("-"*70)
    safe_print(result['final_decision'])


def test_risk_debate_with_memory():
    """测试带记忆系统的风险辩论"""
    print("\n" + "="*70)
    print("测试带记忆系统的风险辩论")
    print("="*70)

    llm = get_llm_client()
    if not llm:
        return

    # 创建记忆系统
    memory = ExperienceMemory(
        name="risk_test",
        storage_path="./data/memory/risk_memory.json"
    )
    memory.add_experience(
        situation="贵州茅台高位增持计划",
        recommendation="激进买入",
        outcome="股价下跌8%",
        reflection="高位追涨风险大，需等待回调"
    )
    memory.add_experience(
        situation="贵州茅台估值合理时建仓",
        recommendation="分批买入",
        outcome="收益15%",
        reflection="分批建仓降低成本，耐心等待机会"
    )

    print(f"[OK] 记忆系统已加载 {len(memory.situations)} 条历史经验")

    # 创建带记忆的分析师
    aggressive = AggressiveAnalyst(llm_client=llm, memory=memory)
    conservative = ConservativeAnalyst(llm_client=llm, memory=memory)
    neutral = NeutralAnalyst(llm_client=llm, memory=memory)
    manager = RiskManager(llm_client=llm, memory=memory)

    coordinator = RiskDebateCoordinator(
        aggressive_analyst=aggressive,
        conservative_analyst=conservative,
        neutral_analyst=neutral,
        risk_manager=manager,
        max_rounds=1
    )

    state = {
        "stock_code": "600519",
        "stock_name": "贵州茅台",
        "investment_plan": "高位增持贵州茅台，目标仓位10%",
        "fundamental_report": {"content": "基本面优秀"}
    }

    print("\n运行带记忆的风险辩论...\n")
    result = coordinator.run_debate(state, max_rounds=1)

    print("\n" + "="*70)
    print("辩论结果（带记忆学习）")
    print("="*70)
    print(f"评级: {result['rating'].upper()}")
    print(f"置信度: {result['confidence']:.2%}")
    print(f"\n最终决策:")
    safe_print(result['final_decision'])


if __name__ == "__main__":
    print("\n" + "="*70)
    print("风险管理团队测试")
    print("="*70)

    try:
        # 测试1：单独分析师
        test_individual_analysts()

        # 测试2：完整辩论流程
        test_risk_debate_coordinator()

        # 测试3：带记忆系统
        test_risk_debate_with_memory()

        print("\n" + "="*70)
        print("所有测试完成!")
        print("="*70)

    except Exception as e:
        logger.error(f"测试失败: {e}")
        import traceback
        traceback.print_exc()
