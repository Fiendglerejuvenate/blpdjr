# src/agents/researchers/bull_researcher.py
"""
看涨研究员

职责：
1. 构建看涨投资论点
2. 反驳看跌观点
3. 挖掘正面信号
4. 利用历史经验学习
"""

from typing import Dict, Any, Optional
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.utils.logger import get_logger

logger = get_logger(__name__)


class BullResearcher(BaseAgent):
    """
    看涨研究员

    任务：构建买入股票的论据，反驳看跌观点
    """

    SYSTEM_PROMPT = """你是一位看涨研究员，任务是构建买入股票的有力论据。

**论点构建要点**：
1. **增长潜力**：市场机会、营收预测、行业扩展性
2. **竞争优势**：独特产品、品牌优势、市场地位
3. **正面指标**：财务健康、行业趋势、正面新闻
4. **风险反驳**：对看跌观点的数据驱动反驳

**辩论风格**：
- 直接回应对方观点，不回避
- 使用数据和逻辑支撑
- 保持专业但有说服力
- 学习历史经验教训

**输出要求**：
- 论点清晰有力
- 数据支撑充分
- 直接反驳看跌观点的核心论据
- 给出具体的买入理由

请基于分析师报告构建看涨论点，并用中文输出。"""

    def __init__(self, llm_client, memory=None):
        """
        初始化看涨研究员

        Args:
            llm_client: LLM客户端
            memory: 记忆系统（可选）
        """
        super().__init__(name="BullResearcher", llm_client=llm_client, memory=memory)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行看涨论点构建

        Args:
            state: 包含分析师报告和辩论状态

        Returns:
            AgentResult: 看涨论点
        """
        # 获取辩论状态
        debate_state = state.get("debate_state") or {}
        history = debate_state.get("history", "")
        current_response = debate_state.get("current_response", "")

        # 获取分析师报告
        reports = self._get_analyst_reports(state)

        # 获取历史经验
        past_lessons = ""
        if self.memory:
            experiences = self.memory.get_similar_experiences(
                self._build_situation(reports),
                n_matches=2
            )
            past_lessons = "\n\n".join([
                f"经验{i+1}: {e.get('reflection', '')}"
                for i, e in enumerate(experiences)
                if e.get("reflection")
            ])

        # 获取上一轮看跌观点
        bear_argument = ""
        if current_response and current_response.startswith("Bear"):
            bear_argument = current_response.replace("Bear Analyst: ", "", 1)

        # 构建prompt
        prompt = self._build_prompt(reports, bear_argument, past_lessons, history)

        # 调用LLM
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        argument = f"Bull Analyst: {content}"

        return AgentResult(
            agent_name="BullResearcher",
            content=argument,
            confidence=self._calculate_confidence(content),
            metadata={
                "round": debate_state.get("round_count", 0) + 1,
                "stance": "bull"
            }
        )

    def _build_prompt(
        self,
        reports: str,
        bear_argument: str,
        past_lessons: str,
        history: str
    ) -> str:
        """构建分析prompt"""
        prompt_parts = ["## 分析师报告摘要\n"]
        prompt_parts.append(reports)

        if history:
            prompt_parts.append("\n## 辩论历史\n")
            prompt_parts.append(history)

        if bear_argument:
            prompt_parts.append("\n## 看跌研究员上一轮观点\n")
            prompt_parts.append(bear_argument)
            prompt_parts.append("\n请直接反驳上述看跌观点的核心论据。")

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)
            prompt_parts.append("\n请吸取这些教训，避免重复错误。")

        prompt_parts.append("\n---\n\n请构建你的看涨论点：")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state)

    def _build_situation(self, reports: str) -> str:
        """构建情境描述（用于记忆检索）"""
        return reports[:1000]  # 截取前1000字符

    def _calculate_confidence(self, content: str) -> float:
        """计算置信度"""
        # 基于论点强度评估置信度
        confidence = 0.7  # 基础置信度

        # 关键词加分
        positive_keywords = [
            "增长", "突破", "优势", "机会", "买入",
            "支撑", "反弹", "低估", "利好"
        ]
        for kw in positive_keywords:
            if kw in content:
                confidence += 0.02

        return min(confidence, 0.95)
