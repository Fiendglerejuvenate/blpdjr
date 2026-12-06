# free signals: https://194-242-56-10.sslip.io/m/gh
# tests/test_debate_live.py
"""
研究员辩论模块实盘测试

使用真实LLM测试辩论流程
"""

import sys
import os
from pathlib import Path

import pytest

# 设置控制台编码
if sys.platform == 'win32':
    os.system('chcp 65001 > nul')

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from src.agents.researchers import BullResearcher, BearResearcher, ResearchManager, DebateCoordinator
from src.llm import create_llm_client
from src.memory import ExperienceMemory
from src.utils.logger import get_logger

pytestmark = pytest.mark.live  # 需要真实 LLM/网络，默认不跑

logger = get_logger(__name__)


def get_llm_client():
    """获取LLM客户端"""
    try:
        llm = create_llm_client()
        print("[OK] LLM客户端初始化成功")
        return llm
    except Exception as e:
        print(f"[FAIL] LLM客户端初始化失败: {e}")
        return None


def safe_print(text):
    """安全打印，处理编码问题"""
    if not text:
        return
    try:
        # Windows控制台使用GBK编码，替换无法显示的Unicode字符
        if sys.platform == 'win32':
            # 常见的emoji和特殊字符替换
            replacements = {
                '\u2705': '[OK]',      # [OK]
                '\u274c': '[X]',       # [X]
                '\u2b50': '*',         # ⭐
                '\u2605': '*',         # ★
                '\u2606': '*',         # ☆
                '\u2191': '^',         # ↑
                '\u2193': 'v',         # ↓
                '\u2192': '->',        # →
                '\u2190': '<-',        # ←
                '\u2713': '[OK]',      # [OK]
                '\u2717': '[X]',       # [X]
                '\u25cf': '*',         # ●
                '\u25cb': 'o',         # ○
                '\u25b2': '^',         # ▲
                '\u25bc': 'v',         # ▼
                '\u25a0': '#',         # ■
                '\u25a1': '#',         # □
            }
            for old, new in replacements.items():
                text = text.replace(old, new)
            # 移除其他无法编码的字符
            text = text.encode('gbk', errors='replace').decode('gbk')
        print(text)
    except Exception as e:
        # 最后的兜底方案
        print(str(text)[:500])


def test_debate_with_mock_data():
    """使用模拟分析师数据测试辩论"""
    print("\n" + "="*70)
    print("研究员辩论模块测试 - 模拟数据")
    print("="*70)

    # 创建LLM客户端
    llm = get_llm_client()
    if not llm:
        return

    # 创建研究员
    bull = BullResearcher(llm_client=llm)
    bear = BearResearcher(llm_client=llm)
    manager = ResearchManager(llm_client=llm)

    coordinator = DebateCoordinator(
        bull_researcher=bull,
        bear_researcher=bear,
        research_manager=manager,
        max_rounds=2
    )

    # 模拟分析师报告（平安银行）
    state = {
        "stock_code": "000001",
        "stock_name": "平安银行",
        "technical_report": {
            "content": """
技术分析摘要：
- 当前股价：11.25元
- MA20：10.85元（股价站上20日均线）
- MACD：DIF线上穿DEA线，形成金叉
- RSI：58，处于中性偏强区域
- 成交量：较5日均量放大20%
- 支撑位：10.80元
- 压力位：11.80元
结论：技术面偏多，短期有上涨动能
"""
        },
        "fundamental_report": {
            "content": """
基本面分析摘要：
- 市盈率PE：5.2倍，低于行业平均
- 市净率PB：0.55倍，处于历史低位
- 净利润：同比增长12%
- 不良贷款率：1.02%，较上年下降
- ROE：11.5%
- 分红率：30%
结论：估值较低，基本面稳健，适合价值投资
"""
        },
        "news_report": {
            "content": """
新闻分析摘要：
正面消息：
- 公司发布股份回购计划
- 机构调研活跃度提升

中性消息：
- 季报披露在即

负面消息：
- 房地产风险敞口受关注
- 净息差收窄压力
结论：消息面整体偏中性，需关注房地产风险
"""
        },
        "sentiment_report": {
            "content": """
资金面分析摘要：
- 北向资金：近5日净流入2.3亿元
- 主力资金：近3日净流入1.5亿元
- 融资余额：较上月增加5%
- 龙虎榜：近30日未上榜
结论：资金面偏积极，机构资金持续流入
"""
        }
    }

    print(f"\n股票: {state['stock_name']} ({state['stock_code']})")
    print("-"*70)

    # 运行辩论
    result = coordinator.run_debate(state, max_rounds=2)

    # 打印结果
    print("\n" + "="*70)
    print("辩论结果")
    print("="*70)
    print(f"辩论轮次: {result['rounds']}")
    print(f"最终决策: {result['decision'].upper()}")
    print(f"决策置信度: {result['confidence']:.2%}")

    print("\n" + "-"*70)
    print("投资计划:")
    print("-"*70)
    safe_print(result['investment_plan'])

    print("\n" + "-"*70)
    print("辩论历史摘要:")
    print("-"*70)
    # 只显示每轮的关键内容
    history_lines = result['debate_history'].split("\n")
    for line in history_lines[:50]:  # 限制输出长度
        safe_print(line)

    return result


def test_debate_with_memory():
    """测试带记忆系统的辩论"""
    print("\n" + "="*70)
    print("研究员辩论模块测试 - 带记忆系统")
    print("="*70)

    llm = get_llm_client()
    if not llm:
        return

    # 创建记忆系统
    memory = ExperienceMemory(name="debate_test", storage_path="./data/memory/debate_memory.json")

    # 添加历史经验
    memory.add_experience(
        situation="平安银行估值低于1倍PB，技术面出现金叉信号",
        recommendation="建议买入，目标价12元",
        outcome="股价上涨8%后回调",
        reflection="低估值确实是买入理由，但需注意银行股整体走势，设置止损位"
    )
    memory.add_experience(
        situation="银行股房地产风险敞口较大，北向资金流出",
        recommendation="建议观望",
        outcome="股价下跌5%",
        reflection="房地产风险对银行股影响显著，需持续关注政策变化"
    )

    print(f"[OK] 记忆系统已加载 {len(memory.situations)} 条历史经验")

    # 创建带记忆的研究员
    bull = BullResearcher(llm_client=llm, memory=memory)
    bear = BearResearcher(llm_client=llm, memory=memory)
    manager = ResearchManager(llm_client=llm, memory=memory)

    coordinator = DebateCoordinator(
        bull_researcher=bull,
        bear_researcher=bear,
        research_manager=manager,
        max_rounds=2
    )

    # 测试数据
    state = {
        "stock_code": "000001",
        "stock_name": "平安银行",
        "technical_report": {"content": "MACD金叉，股价站上MA20，成交量放大"},
        "fundamental_report": {"content": "PB仅0.55倍，PE为5.2倍，估值处于历史低位"},
        "news_report": {"content": "房地产风险敞口受市场关注"},
        "sentiment_report": {"content": "北向资金近期流入"}
    }

    print(f"\n股票: {state['stock_name']}")
    print("运行带记忆系统的辩论...\n")

    result = coordinator.run_debate(state, max_rounds=2)

    print("\n" + "="*70)
    print("辩论结果（带记忆学习）")
    print("="*70)
    print(f"决策: {result['decision'].upper()}")
    print(f"置信度: {result['confidence']:.2%}")
    print(f"\n投资计划:")
    safe_print(result['investment_plan'])

    return result


def test_single_researcher():
    """单独测试研究员"""
    print("\n" + "="*70)
    print("单独测试研究员")
    print("="*70)

    llm = get_llm_client()
    if not llm:
        return

    bull = BullResearcher(llm_client=llm)
    bear = BearResearcher(llm_client=llm)

    state = {
        "stock_code": "600519",
        "stock_name": "贵州茅台",
        "fundamental_report": {"content": "ROE达30%，毛利率90%，品牌护城河深厚"},
        "technical_report": {"content": "股价处于高位震荡，RSI超买"},
        "debate_state": {
            "history": "",
            "current_response": "",
            "round_count": 0
        }
    }

    print("\n--- 看涨研究员 ---")
    bull_result = bull.execute(state)
    safe_print(bull_result.content)
    print(f"\n置信度: {bull_result.confidence:.2f}")

    # 更新状态让看跌研究员反驳
    state["debate_state"]["current_response"] = bull_result.content
    state["debate_state"]["history"] = bull_result.content

    print("\n--- 看跌研究员 ---")
    bear_result = bear.execute(state)
    safe_print(bear_result.content)
    print(f"\n置信度: {bear_result.confidence:.2f}")


if __name__ == "__main__":
    print("\n" + "="*70)
    print("研究员辩论模块实盘测试")
    print("="*70)

    try:
        # 测试1：单独研究员
        test_single_researcher()

        # 测试2：完整辩论流程
        test_debate_with_mock_data()

        # 测试3：带记忆系统
        test_debate_with_memory()

        print("\n" + "="*70)
        print("所有测试完成!")
        print("="*70)

    except Exception as e:
        logger.error(f"测试失败: {e}")
        import traceback
        traceback.print_exc()