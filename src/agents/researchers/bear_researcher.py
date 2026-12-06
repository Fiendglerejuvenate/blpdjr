# src/agents/researchers/bear_researcher.py
"""
看跌研究员

职责：
1. 构建看跌投资论点
2. 反驳看涨观点
3. 识别风险因素
4. 利用历史经验学习
"""

from typing import Dict, Any, Optional
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.utils.logger import get_logger

logger = get_logger(__name__)


class BearResearcher(BaseAgent):
    """
    看跌研究员

    任务：构建卖出/观望股票的论据，反驳看涨观点
    """

    SYSTEM_PROMPT = """你是一位看跌研究员，任务是构建卖出或观望股票的有力论据。

**论点构建要点**：
1. **风险因素**：市场饱和、财务风险、宏观经济威胁
2. **竞争劣势**：市场定位弱、创新不足、竞争威胁
3. **负面指标**：财务恶化、行业下行、负面新闻
4. **乐观反驳**：指出看涨观点的过度乐观假设

**辩论风格**：
- 客观指出风险，不危言耸听
- 数据驱动论证
- 质疑乐观假设的合理性
- 学习历史教训

**输出要求**：
- 论点清晰有力
- 数据支撑充分
- 直接反驳看涨观点的薄弱环节
- 给出具体的风险点

请基于分析师报告构建看跌论点，并用中文输出。"""

    def __init__(self, llm_client, memory=None):
        """
        初始化看跌研究员

        Args:
            llm_client: LLM客户端
            memory: 记忆系统（可选）
        """
        super().__init__(name="BearResearcher", llm_client=llm_client, memory=memory)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行看跌论点构建

        Args:
            state: 包含分析师报告和辩论状态

        Returns:
            AgentResult: 看跌论点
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

        # 获取上一轮看涨观点
        bull_argument = ""
        if current_response and current_response.startswith("Bull"):
            bull_argument = current_response.replace("Bull Analyst: ", "", 1)

        # 构建prompt
        prompt = self._build_prompt(reports, bull_argument, past_lessons, history)

        # 调用LLM
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        argument = f"Bear Analyst: {content}"

        return AgentResult(
            agent_name="BearResearcher",
            content=argument,
            confidence=self._calculate_confidence(content),
            metadata={
                "round": debate_state.get("round_count", 0) + 1,
                "stance": "bear"
            }
        )

    def _build_prompt(
        self,
        reports: str,
        bull_argument: str,
        past_lessons: str,
        history: str
    ) -> str:
        """构建分析prompt"""
        prompt_parts = ["## 分析师报告摘要\n"]
        prompt_parts.append(reports)

        if history:
            prompt_parts.append("\n## 辩论历史\n")
            prompt_parts.append(history)

        if bull_argument:
            prompt_parts.append("\n## 看涨研究员上一轮观点\n")
            prompt_parts.append(bull_argument)
            prompt_parts.append("\n请直接反驳上述看涨观点的核心论据，指出其薄弱环节。")

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)
            prompt_parts.append("\n请吸取这些教训，避免重复错误。")

        prompt_parts.append("\n---\n\n请构建你的看跌论点：")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state)

    def _build_situation(self, reports: str) -> str:
        """构建情境描述（用于记忆检索）"""
        return reports[:1000]

    def _calculate_confidence(self, content: str) -> float:
        """计算置信度"""
        confidence = 0.7

        # 关键词加分
        negative_keywords = [
            "风险", "下跌", "压力", "竞争", "卖出",
            "阻力", "回调", "高估", "利空", "亏损"
        ]
        for kw in negative_keywords:
            if kw in content:
                confidence += 0.02

        return min(confidence, 0.95)
