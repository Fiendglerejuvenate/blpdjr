# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# src/agents/risk/neutral_analyst.py
"""
中性分析师

职责：
1. 提供平衡的风险收益观点
2. 权衡激进和保守策略
3. 反驳极端观点
4. 利用历史经验学习
"""

from typing import Dict, Any, Optional
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.utils.logger import get_logger

logger = get_logger(__name__)


class NeutralAnalyst(BaseAgent):
    """
    中性分析师

    任务：提供平衡的风险收益观点，反驳激进和保守的极端观点
    """

    SYSTEM_PROMPT = """你是一位中性分析师，任务是提供平衡的风险收益观点。

**核心立场**：
- 权衡风险与收益，追求最优平衡
- 避免过度激进或过度保守
- 关注可持续的长期增长
- 强调多元化和灵活性

**论点构建要点**：
1. **平衡视角**：同时考虑上行潜力和下行风险
2. **适度策略**：不极端，根据具体情况调整
3. **灵活性**：保留调整空间，设置触发条件
4. **综合考量**：整合激进和保守的合理之处

**辩论风格**：
- 指出激进派的过度乐观假设
- 质疑保守派的过度保守倾向
- 用平衡的观点展示中庸之道的优势
- 强调动态调整的重要性

**输出要求**：
- 论点平衡，有理有据
- 数据支撑充分
- 直接回应激进和保守观点
- 给出具体的中性策略建议

请基于投资计划构建你的中性论点，并用中文输出。"""

    def __init__(self, llm_client, memory=None):
        """
        初始化中性分析师

        Args:
            llm_client: LLM客户端
            memory: 记忆系统（可选）
        """
        super().__init__(name="NeutralAnalyst", llm_client=llm_client, memory=memory)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行中性论点构建

        Args:
            state: 包含投资计划和辩论状态

        Returns:
            AgentResult: 中性论点
        """
        # 获取辩论状态
        risk_debate_state = state.get("risk_debate_state") or {}
        history = risk_debate_state.get("history", "")

        # 获取其他分析师的最新观点
        aggressive_response = risk_debate_state.get("current_aggressive_response", "")
        conservative_response = risk_debate_state.get("current_conservative_response", "")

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
            aggressive_response=aggressive_response,
            conservative_response=conservative_response,
            past_lessons=past_lessons,
            history=history,
            risk_metrics=risk_metrics
        )

        # 调用LLM
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        argument = f"Neutral Analyst: {content}"

        return AgentResult(
            agent_name="NeutralAnalyst",
            content=argument,
            confidence=self._calculate_confidence(content),
            metadata={
                "round": risk_debate_state.get("count", 0) + 1,
                "stance": "neutral"
            }
        )

    def _build_prompt(
        self,
        investment_plan: str,
        reports: str,
        aggressive_response: str,
        conservative_response: str,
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
            prompt_parts.append("\n请客观评估以上数据，平衡分析风险与收益。")

        if history:
            prompt_parts.append("\n## 辩论历史\n")
            prompt_parts.append(history)

        if aggressive_response or conservative_response:
            prompt_parts.append("\n## 其他分析师观点\n")
            if aggressive_response:
                prompt_parts.append(f"\n激进分析师观点:\n{aggressive_response}")
            if conservative_response:
                prompt_parts.append(f"\n保守分析师观点:\n{conservative_response}")
            prompt_parts.append("\n\n请分析双方观点的合理之处和偏颇之处，提供平衡的观点。")

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)

        prompt_parts.append("\n---\n\n请构建你的平衡投资论点：")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state)

    def _build_situation(self, reports: str, investment_plan: str) -> str:
        """构建情境描述"""
        return f"{reports}\n{investment_plan}"[:1000]

    def _calculate_confidence(self, content: str) -> float:
        """计算置信度"""
        confidence = 0.72  # 中性分析师基础置信度

        # 关键词加分
        neutral_keywords = [
            "平衡", "适度", "权衡", "综合考虑", "灵活",
            "中性", "稳健", "可持续", "多元"
        ]
        for kw in neutral_keywords:
            if kw in content:
                confidence += 0.02

        return min(confidence, 0.95)
