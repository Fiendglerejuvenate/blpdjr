# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# examples/multi_agent_demo.py
"""
多智能体分析示例

演示如何使用新的多智能体系统进行股票分析
"""

import os
import sys

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.memory.experience_memory import ExperienceMemory
from src.orchestrator.states import create_initial_state, WorkflowConfig


def demo_memory_system():
    """演示记忆系统"""
    print("=" * 60)
    print("记忆系统演示")
    print("=" * 60)

    # 创建记忆实例
    memory = ExperienceMemory("demo")

    # 添加经验
    memory.add_experience(
        situation="MACD金叉，股价突破MA20，成交量放大，北向资金持续流入",
        recommendation="买入，目标涨幅10%，止损MA20下方",
        outcome="收益8%",
        reflection="金叉信号有效，北向资金确认趋势，止损设置合理"
    )

    memory.add_experience(
        situation="RSI超买（>80），股价高位滞涨，成交量萎缩",
        recommendation="减仓50%，剩余仓位设置移动止盈",
        outcome="避免回调损失5%",
        reflection="超买信号要及时响应，量价背离是重要预警"
    )

    memory.add_experience(
        situation="底部放量，KDJ金叉，股价站上5日均线",
        recommendation="建底仓，后续突破再加仓",
        outcome="收益15%",
        reflection="底部放量是强信号，分批建仓降低风险"
    )

    print(f"\n已存储 {len(memory)} 条经验")

    # 检索相似经验
    print("\n" + "-" * 60)
    print("查询：MACD出现金叉，可以买入吗？")
    print("-" * 60)

    similar = memory.get_similar_experiences("MACD出现金叉，可以买入吗？", n_matches=2)

    for i, exp in enumerate(similar, 1):
        print(f"\n相似经验 {i} (相似度: {exp['similarity']:.2f}):")
        print(f"  情境: {exp['situation'][:50]}...")
        print(f"  建议: {exp['recommendation'][:50]}...")
        print(f"  反思: {exp['reflection'][:50]}...")


def demo_workflow_config():
    """演示工作流配置"""
    print("\n" + "=" * 60)
    print("工作流配置演示")
    print("=" * 60)

    # 默认配置
    default_config = WorkflowConfig()
    print(f"\n默认配置:")
    print(f"  - 最大辩论轮数: {default_config.max_debate_rounds}")
    print(f"  - 最大风险轮数: {default_config.max_risk_rounds}")
    print(f"  - 启用记忆: {default_config.enable_memory}")
    print(f"  - 启用反思: {default_config.enable_reflection}")

    # 自定义配置
    custom_config = WorkflowConfig(
        max_debate_rounds=3,
        max_risk_rounds=2,
        selected_analysts=["technical", "fundamental"],
        enable_memory=True,
        enable_reflection=True
    )
    print(f"\n自定义配置:")
    print(f"  - 最大辩论轮数: {custom_config.max_debate_rounds}")
    print(f"  - 最大风险轮数: {custom_config.max_risk_rounds}")
    print(f"  - 选择分析师: {custom_config.selected_analysts}")


def demo_state_creation():
    """演示状态创建"""
    print("\n" + "=" * 60)
    print("状态创建演示")
    print("=" * 60)

    state = create_initial_state("000001", "平安银行")

    print(f"\n初始状态:")
    print(f"  - 股票代码: {state['stock_code']}")
    print(f"  - 股票名称: {state['stock_name']}")
    print(f"  - 分析日期: {state['analysis_date']}")
    print(f"  - 技术报告: {state['technical_report']}")
    print(f"  - 最终决策: {state['final_decision']}")


def main():
    """主函数"""
    print("\n" + "=" * 60)
    print("stock_analysis 多智能体系统演示")
    print("=" * 60)

    # 1. 记忆系统演示
    demo_memory_system()

    # 2. 工作流配置演示
    demo_workflow_config()

    # 3. 状态创建演示
    demo_state_creation()

    print("\n" + "=" * 60)
    print("演示完成！")
    print("=" * 60)
    print("\n下一步:")
    print("1. 查看 UPGRADE_PLAN.md 了解完整升级计划")
    print("2. 实现 TechnicalAnalyst.execute() 方法")
    print("3. 实现 BullResearcher/BearResearcher 辩论逻辑")
    print("4. 创建 AnalysisWorkflow 完整工作流")


if __name__ == "__main__":
    main()