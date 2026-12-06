# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# tests/test_workflow.py
"""
工作流编排模块测试

测试完整的多智能体分析流程
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from src.orchestrator import WorkflowConfig, create_workflow
from src.orchestrator.workflow import AnalysisWorkflow
from src.llm import create_llm_client
from src.utils.logger import get_logger

logger = get_logger(__name__)

pytestmark = pytest.mark.live  # 需要真实 LLM/网络，默认不跑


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
    except Exception as e:
        print(str(text)[:500])


def test_workflow_with_mock_reports():
    """使用模拟分析师报告测试工作流"""
    print("\n" + "="*70)
    print("工作流编排测试 - 模拟分析师报告")
    print("="*70)

    # 创建LLM客户端
    try:
        llm = create_llm_client()
        print("[OK] LLM客户端初始化成功")
    except Exception as e:
        print(f"[FAIL] LLM客户端初始化失败: {e}")
        return None

    # 创建工作流（减少轮次以加快测试）
    config = WorkflowConfig(
        max_debate_rounds=1,
        max_risk_rounds=1,
        enable_memory=False  # 测试时禁用记忆
    )

    workflow = AnalysisWorkflow(llm, config)

    # 模拟分析师报告（平安银行）
    state = {
        "stock_code": "000001",
        "stock_name": "平安银行",
        "analysis_date": "2026-03-24",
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

    try:
        # Step 2: 研究员辩论
        print("\n[2/5] 研究员多空辩论...")
        debate_result = workflow._run_debate(state)
        state["debate_state"] = debate_result
        state["investment_plan"] = debate_result.get("investment_plan", "")

        print(f"辩论轮次: {debate_result.get('round_count', 0)}")
        print(f"决策: {debate_result.get('decision', 'hold').upper()}")

        # Step 3: 交易员决策
        print("\n[3/5] 交易员制定计划...")
        trade_result = workflow.trader.execute(state)
        state["trade_decision"] = trade_result.content

        print("\n交易员建议:")
        safe_print(trade_result.content[:500])

        # Step 4: 风险评估辩论
        print("\n[4/5] 风险团队评估...")
        risk_result = workflow._run_risk_assessment(state)
        state["risk_state"] = risk_result

        print(f"风险评级: {risk_result.get('rating', '持有')}")
        print(f"评估轮次: {risk_result.get('round_count', 0)}")

        # Step 5: 投资组合经理最终决策
        print("\n[5/5] 投资组合经理最终决策...")
        final_result = workflow.portfolio_manager.execute(state)
        state["final_decision"] = final_result.content
        state["final_rating"] = final_result.metadata.get("rating", "持有")

        print("\n" + "="*70)
        print("最终决策")
        print("="*70)
        print(f"评级: {state['final_rating']}")
        print(f"置信度: {final_result.confidence}")
        print("\n决策详情:")
        safe_print(final_result.content)

        return state

    except Exception as e:
        logger.error(f"工作流测试失败: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_full_workflow():
    """测试完整工作流（需要真实分析师数据）"""
    print("\n" + "="*70)
    print("完整工作流测试")
    print("="*70)

    try:
        llm = create_llm_client()
        print("[OK] LLM客户端初始化成功")
    except Exception as e:
        print(f"[FAIL] LLM客户端初始化失败: {e}")
        return None

    config = WorkflowConfig(
        max_debate_rounds=1,
        max_risk_rounds=1,
        selected_analysts=["technical", "fundamental"],  # 只选择两个分析师加快测试
        enable_memory=False
    )

    workflow = AnalysisWorkflow(llm, config)

    # 运行完整工作流
    result = workflow.run("000001", "平安银行")

    # 打印摘要
    print("\n" + workflow.get_summary(result))

    return result


if __name__ == "__main__":
    print("\n" + "="*70)
    print("工作流编排模块测试")
    print("="*70)

    try:
        # 测试1：使用模拟数据测试（跳过分析师步骤）
        result = test_workflow_with_mock_reports()

        # 测试2：完整工作流（需要数据源）
        # test_full_workflow()

        print("\n" + "="*70)
        print("测试完成!")
        print("="*70)

    except Exception as e:
        logger.error(f"测试失败: {e}")
        import traceback
        traceback.print_exc()