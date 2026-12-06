# src/agents/researchers/research_manager.py
"""
研究经理

职责：
1. 评判多空辩论
2. 做出明确投资决策
3. 制定详细投资计划
4. 利用历史经验优化决策

改进（参考 TradingAgents）：
- 结构化输出：优先使用 Pydantic schema + JSON mode，失败时 fallback 到正则解析
- 使用 deep_llm（关键决策角色）
"""

from typing import Dict, Any, Optional
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.agents.schemas import ResearchPlan, render_research_plan
from src.utils.logger import get_logger

logger = get_logger(__name__)


class ResearchManager(BaseAgent):
    """
    研究经理

    任务：评判看涨和看跌研究员的辩论，做出投资决策
    """

    SYSTEM_PROMPT = """你是一位投资研究经理和辩论评判者，任务是评估多空辩论并做出明确投资决策。

**评判标准**：
1. **论据强度**：哪方论据更有说服力和数据支撑
2. **反驳质量**：哪方更有效地反驳了对方观点
3. **风险收益比**：基于双方论点评估风险收益
4. **市场环境**：考虑当前市场环境的适配性

**决策要求**：
- 必须做出明确决策：买入、卖出或持有之一
- 不要因为双方都有道理就默认选择持有
- 决策要基于辩论中最有说服力的论点
- 给出具体的投资计划

**投资计划包含**：
1. 投资建议：买入/卖出/持有
2. 决策理由：为什么做出这个决策
3. 关键支撑：支撑决策的核心论据
4. 风险提示：主要风险因素
5. 执行策略：具体的操作建议

请用中文输出你的分析和投资计划。"""

    def __init__(self, llm_client, memory=None):
        """
        初始化研究经理

        Args:
            llm_client: LLM客户端（应使用 deep_llm）
            memory: 记忆系统（可选）
        """
        super().__init__(name="ResearchManager", llm_client=llm_client, memory=memory)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行辩论评判

        Args:
            state: 包含辩论状态和分析师报告

        Returns:
            AgentResult: 投资决策和计划
        """
        # 获取辩论状态
        debate_state = state.get("debate_state") or {}
        history = debate_state.get("history", "")

        # 获取分析师报告
        reports = self._get_analyst_reports(state)

        # 获取历史经验
        past_lessons = ""
        if self.memory:
            experiences = self.memory.get_similar_experiences(
                self._build_situation(reports, history),
                n_matches=3
            )
            past_lessons = "\n\n".join([
                f"历史经验{i+1}:\n{e.get('reflection', '')}"
                for i, e in enumerate(experiences)
                if e.get("reflection")
            ])

        # 获取股票信息
        stock_code = state.get("stock_code", "未知")
        stock_name = state.get("stock_name", "未知股票")

        # 构建prompt
        prompt = self._build_prompt(
            stock_code=stock_code,
            stock_name=stock_name,
            reports=reports,
            history=history,
            past_lessons=past_lessons
        )

        # 优先尝试结构化输出
        structured_result = self.llm.chat_with_system_structured(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt,
            schema=ResearchPlan
        )

        if isinstance(structured_result, ResearchPlan):
            # 结构化输出成功
            content = render_research_plan(structured_result)
            action_map = {"买入": "buy", "持有": "hold", "卖出": "sell"}
            action = action_map.get(structured_result.recommendation.value, "hold")

            logger.info(
                f"ResearchManager 结构化输出成功: recommendation={structured_result.recommendation.value}, "
                f"confidence={structured_result.confidence:.2f}"
            )

            return AgentResult(
                agent_name="ResearchManager",
                content=content,
                confidence=structured_result.confidence,
                metadata={
                    "decision": action,
                    "stock_code": stock_code,
                    "rounds": debate_state.get("round_count", 0),
                    "structured": True
                },
                structured=structured_result
            )

        # Fallback: 自由文本 + 正则解析
        # 注意：非 None 但类型不对（自定义客户端返回 dict / Mock）也走这里，
        # 不能当有效 ResearchPlan 用，否则 render/格式化会直接抛属性错误。
        if structured_result is not None:
            logger.warning(
                "ResearchManager 结构化输出类型不符（%s），按自由文本处理",
                type(structured_result).__name__,
            )
        logger.info("ResearchManager 结构化输出失败，fallback 到自由文本模式")
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        # 解析决策
        decision = self._parse_decision(content)

        return AgentResult(
            agent_name="ResearchManager",
            content=content,
            confidence=decision.get("confidence", 0.7),
            metadata={
                "decision": decision.get("action", "hold"),
                "stock_code": stock_code,
                "rounds": debate_state.get("round_count", 0),
                "structured": False
            }
        )

    def _build_prompt(
        self,
        stock_code: str,
        stock_name: str,
        reports: str,
        history: str,
        past_lessons: str
    ) -> str:
        """构建评判prompt"""
        prompt_parts = [
            f"## 股票信息\n股票代码: {stock_code}\n股票名称: {stock_name}",
            "\n## 分析师报告摘要\n",
            reports,
            "\n## 多空辩论记录\n",
            history if history else "暂无辩论记录",
        ]

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)
            prompt_parts.append("\n请吸取这些教训，避免重复过去的错误。")

        prompt_parts.append("""
---

请评估上述多空辩论，做出你的投资决策并提供详细的投资计划。
你的决策必须明确：买入、卖出或持有之一。
""")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state)

    def _build_situation(self, reports: str, history: str) -> str:
        """构建情境描述（用于记忆检索）"""
        combined = f"{reports}\n{history}"
        return combined[:1500]

    def _parse_decision(self, content: str) -> Dict[str, Any]:
        """解析决策（fallback 用，保留原有逻辑）"""
        import re
        content_lower = content.lower()

        action = None
        confidence = 0.6

        # 优先从结构化声明中提取
        decision_pattern = r'(?:投资建议|决策|建议|评级)[：:\s]*\*{0,2}(强烈买入|买入|增持|持有|减持|卖出|强烈卖出|buy|sell|hold)'
        matches = re.findall(decision_pattern, content, re.IGNORECASE)
        if matches:
            last = matches[-1].lower()
            if last in ("buy", "买入", "强烈买入", "增持"):
                action = "buy"
                confidence = 0.75
            elif last in ("sell", "卖出", "强烈卖出", "减持"):
                action = "sell"
                confidence = 0.75
            else:
                action = "hold"
                confidence = 0.6

        # 如果没有结构化声明，在文末500字符中做子串匹配
        if not action:
            tail = content[-500:]
            tail_lower = tail.lower()
            if "卖出" in tail or "sell" in tail_lower:
                action = "sell"
                confidence = 0.75
            elif "买入" in tail or "buy" in tail_lower:
                action = "buy"
                confidence = 0.75
            else:
                action = "hold"
                confidence = 0.6

        # 根据论据强度调整置信度
        strength_keywords = ["强烈", "明确", "确定", "肯定"]
        for kw in strength_keywords:
            if kw in content:
                confidence += 0.05

        uncertainty_keywords = ["可能", "或许", "不确定", "风险"]
        for kw in uncertainty_keywords:
            if kw in content:
                confidence -= 0.03

        return {
            "action": action,
            "confidence": max(0.4, min(0.95, confidence))
        }
