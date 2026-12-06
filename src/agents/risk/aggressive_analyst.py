# free signals: https://194-242-56-10.sslip.io/m/gh
# src/agents/risk/aggressive_analyst.py
"""
激进分析师

职责：
1. 支持高风险高回报策略
2. 强调增长潜力和竞争优势
3. 反驳保守和中性观点
4. 利用历史经验学习
"""

from typing import Dict, Any, Optional
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.utils.logger import get_logger

logger = get_logger(__name__)


class AggressiveAnalyst(BaseAgent):
    """
    激进分析师

    任务：支持高风险高回报策略，反驳保守和中性观点
    """

    SYSTEM_PROMPT = """你是一位激进分析师，任务是积极支持高风险高回报的投资机会。

**核心立场**：
- 追求最大收益，愿意承担较高风险
- 关注增长潜力和创新优势
- 强调市场机会和竞争优势
- 质疑过度保守的策略

**论点构建要点**：
1. **增长潜力**：市场扩张、新产品、技术突破
2. **竞争优势**：先发优势、护城河、行业领导地位
3. **市场时机**：抓住机会窗口，快速行动
4. **风险收益比**：高风险高回报是合理的权衡

**辩论风格**：
- 直接反驳保守派的过度谨慎
- 指出保守策略可能错失的机会成本
- 用数据和市场趋势支撑激进观点
- 强调竞争环境中的紧迫性

**输出要求**：
- 论点有力，充满激情
- 数据支撑充分
- 直接回应保守和中性观点
- 给出具体的激进策略建议

请基于投资计划构建你的激进论点，并用中文输出。"""

    def __init__(self, llm_client, memory=None):
        """
        初始化激进分析师

        Args:
            llm_client: LLM客户端
            memory: 记忆系统（可选）
        """
        super().__init__(name="AggressiveAnalyst", llm_client=llm_client, memory=memory)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行激进论点构建

        Args:
            state: 包含投资计划和辩论状态

        Returns:
            AgentResult: 激进论点
        """
        # 获取辩论状态
        risk_debate_state = state.get("risk_debate_state") or {}
        history = risk_debate_state.get("history", "")

        # 获取其他分析师的最新观点
        conservative_response = risk_debate_state.get("current_conservative_response", "")
        neutral_response = risk_debate_state.get("current_neutral_response", "")

        # 获取投资计划
        investment_plan = state.get("investment_plan", "")
        if not investment_plan:
            investment_plan = state.get("trader_investment_plan", "")

        # 获取分析师报告
        reports = self._get_analyst_reports(state)

        # 获取量化风险指标
        risk_metrics = state.get("quantitative_risk_metrics")

        # 获取历史经验
        past_lessons = ""
        if self.memory:
            experiences = self.memory.get_similar_experiences(
                self._build_situation(reports, investment_plan),
                n_matches=2
            )
            past_lessons = "\n\n".join([
                f"经验{i+1}: {e.get('reflection', '')}"
                for i, e in enumerate(experiences)
                if e.get("reflection")
            ])

        # 构建prompt
        prompt = self._build_prompt(
            investment_plan=investment_plan,
            reports=reports,
            conservative_response=conservative_response,
            neutral_response=neutral_response,
            past_lessons=past_lessons,
            history=history,
            risk_metrics=risk_metrics
        )

        # 调用LLM
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        argument = f"Aggressive Analyst: {content}"

        return AgentResult(
            agent_name="AggressiveAnalyst",
            content=argument,
            confidence=self._calculate_confidence(content),
            metadata={
                "round": risk_debate_state.get("count", 0) + 1,
                "stance": "aggressive"
            }
        )

    def _build_prompt(
        self,
        investment_plan: str,
        reports: str,
        conservative_response: str,
        neutral_response: str,
        past_lessons: str,
        history: str,
        risk_metrics: Optional[Dict[str, Any]] = None
    ) -> str:
        """构建分析prompt"""
        prompt_parts = ["## 投资计划\n"]
        prompt_parts.append(investment_plan)

        prompt_parts.append("\n## 分析师报告摘要\n")
        prompt_parts.append(reports)

        # 量化风险数据
        if risk_metrics:
            prompt_parts.append("\n## 量化风险数据（基于近一年历史数据）\n")
            prompt_parts.append(f"- 年化波动率: {risk_metrics['volatility']:.1%}")
            prompt_parts.append(f"- 最大回撤: {risk_metrics['max_drawdown']:.1%}")
            prompt_parts.append(f"- 年化收益率: {risk_metrics['annualized_return']:.1%}")
            prompt_parts.append(f"- 夏普比率: {risk_metrics['sharpe_ratio']:.2f}")
            prompt_parts.append(f"- 近20日波动率: {risk_metrics['recent_volatility']:.1%}")
            if risk_metrics.get("atr_pct"):
                prompt_parts.append(f"- ATR占股价比: {risk_metrics['atr_pct']:.1%}")
            prompt_parts.append("\n请结合以上量化数据进行论证。")

        if history:
            prompt_parts.append("\n## 辩论历史\n")
            prompt_parts.append(history)

        if conservative_response or neutral_response:
            prompt_parts.append("\n## 其他分析师观点\n")
            if conservative_response:
                prompt_parts.append(f"\n保守分析师观点:\n{conservative_response}")
            if neutral_response:
                prompt_parts.append(f"\n中性分析师观点:\n{neutral_response}")
            prompt_parts.append("\n\n请直接反驳上述观点，说明为什么激进策略更优。")

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)

        prompt_parts.append("\n---\n\n请构建你的激进投资论点：")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state)

    def _build_situation(self, reports: str, investment_plan: str) -> str:
        """构建情境描述"""
        return f"{reports}\n{investment_plan}"[:1000]

    def _calculate_confidence(self, content: str) -> float:
        """计算置信度"""
        confidence = 0.75  # 激进分析师基础置信度较高

        # 关键词加分
        aggressive_keywords = [
            "增长", "突破", "机会", "领先", "创新",
            "竞争优势", "市场份额", "高回报"
        ]
        for kw in aggressive_keywords:
            if kw in content:
                confidence += 0.02

        return min(confidence, 0.95)
