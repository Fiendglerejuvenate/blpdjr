# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# src/agents/risk/conservative_analyst.py
"""
保守分析师

职责：
1. 强调风险控制和资产保护
2. 关注稳定性和安全边际
3. 反驳激进和中性观点
4. 利用历史经验学习
"""

from typing import Dict, Any, Optional
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.utils.logger import get_logger

logger = get_logger(__name__)


class ConservativeAnalyst(BaseAgent):
    """
    保守分析师

    任务：强调风险控制，反驳激进和中性观点
    """

    SYSTEM_PROMPT = """你是一位保守分析师，任务是保护资产、最小化波动、确保稳定可靠的增长。

**核心立场**：
- 风险控制是第一优先级
- 追求稳定、可持续的收益
- 关注安全边际和下行保护
- 质疑过度乐观的预期

**论点构建要点**：
1. **风险因素**：市场风险、行业风险、公司特有风险
2. **安全边际**：估值保护、止损策略、分散投资
3. **稳定性考量**：现金流、股息、资产负债表健康
4. **最坏情况**：压力测试、极端情景分析

**辩论风格**：
- 直接质疑激进派的过度乐观
- 指出高风险策略的潜在损失
- 用历史教训说明风险管理的重要性
- 强调本金保护的优先性

**输出要求**：
- 论点审慎，逻辑严密
- 数据支撑充分
- 直接反驳激进和中性观点
- 给出具体的风险控制建议

请基于投资计划构建你的保守论点，并用中文输出。"""

    def __init__(self, llm_client, memory=None):
        """
        初始化保守分析师

        Args:
            llm_client: LLM客户端
            memory: 记忆系统（可选）
        """
        super().__init__(name="ConservativeAnalyst", llm_client=llm_client, memory=memory)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行保守论点构建

        Args:
            state: 包含投资计划和辩论状态

        Returns:
            AgentResult: 保守论点
        """
        # 获取辩论状态
        risk_debate_state = state.get("risk_debate_state") or {}
        history = risk_debate_state.get("history", "")

        # 获取其他分析师的最新观点
        aggressive_response = risk_debate_state.get("current_aggressive_response", "")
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
            aggressive_response=aggressive_response,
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

        argument = f"Conservative Analyst: {content}"

        return AgentResult(
            agent_name="ConservativeAnalyst",
            content=argument,
            confidence=self._calculate_confidence(content),
            metadata={
                "round": risk_debate_state.get("count", 0) + 1,
                "stance": "conservative"
            }
        )

    def _build_prompt(
        self,
        investment_plan: str,
        reports: str,
        aggressive_response: str,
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
            prompt_parts.append("\n请结合以上量化数据，重点关注下行风险。")

        if history:
            prompt_parts.append("\n## 辩论历史\n")
            prompt_parts.append(history)

        if aggressive_response or neutral_response:
            prompt_parts.append("\n## 其他分析师观点\n")
            if aggressive_response:
                prompt_parts.append(f"\n激进分析师观点:\n{aggressive_response}")
            if neutral_response:
                prompt_parts.append(f"\n中性分析师观点:\n{neutral_response}")
            prompt_parts.append("\n\n请直接反驳上述观点，指出其中的风险和过度乐观之处。")

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)

        prompt_parts.append("\n---\n\n请构建你的保守投资论点：")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state)

    def _build_situation(self, reports: str, investment_plan: str) -> str:
        """构建情境描述"""
        return f"{reports}\n{investment_plan}"[:1000]

    def _calculate_confidence(self, content: str) -> float:
        """计算置信度"""
        confidence = 0.70  # 保守分析师基础置信度

        # 关键词加分
        conservative_keywords = [
            "风险", "安全", "稳定", "保护", "止损",
            "安全边际", "下跌", "波动", "谨慎"
        ]
        for kw in conservative_keywords:
            if kw in content:
                confidence += 0.02

        return min(confidence, 0.95)
