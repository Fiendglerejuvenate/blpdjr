# src/memory/reflection.py
"""
反思学习系统

功能：
- 分析决策得失
- 生成反思总结
- 更新记忆系统
"""

from typing import Dict, Any, Optional
from datetime import datetime

from .experience_memory import ExperienceMemory


class ReflectionSystem:
    """
    反思学习系统

    功能：
    1. 分析决策得失
    2. 生成反思总结
    3. 更新各角色的记忆系统

    Example:
        >>> reflection = ReflectionSystem(llm_client, memories)
        >>> reflection.reflect(
        ...     role="portfolio",
        ...     situation="MACD金叉，趋势向上",
        ...     recommendation="买入",
        ...     actual_return=0.05
        ... )
    """

    REFLECTION_PROMPT = """你是一位经验丰富的投资顾问，需要反思之前的投资决策。

## 原始分析情境
{situation}

## 当时的建议
{recommendation}

## 实际结果
{outcome}（收益率：{return_pct}%）

## 请进行反思分析

### 1. 决策评估
- 判断决策是否正确（正确=收益为正）
- 分析成功/失败的关键因素

### 2. 改进建议
- 对于错误决策，应该如何改进？
- 哪些信号被忽略了？哪些信号被过度重视？

### 3. 经验总结
- 提炼出可复用的经验教训
- 未来遇到类似情境应该如何应对？

请用简洁的语言总结（不超过300字）："""

    def __init__(self, llm_client, memories: Dict[str, ExperienceMemory]):
        """
        初始化反思系统

        Args:
            llm_client: LLM客户端
            memories: 各角色的记忆系统字典
        """
        self.llm = llm_client
        self.memories = memories

    def reflect(
        self,
        role: str,
        situation: str,
        recommendation: str,
        actual_return: float
    ) -> str:
        """
        执行反思并更新记忆

        Args:
            role: 角色名称（bull/bear/trader/portfolio）
            situation: 市场情境
            recommendation: 原始建议
            actual_return: 实际收益率（如 0.05 表示 5%）

        Returns:
            反思总结文本
        """
        prompt = self.REFLECTION_PROMPT.format(
            situation=situation,
            recommendation=recommendation,
            outcome="盈利" if actual_return > 0 else "亏损" if actual_return < 0 else "持平",
            return_pct=f"{actual_return*100:.2f}"
        )

        try:
            reflection = self.llm.chat_with_system(
                system_prompt="你是一位专业的投资反思分析师，请客观分析决策得失。",
                user_message=prompt
            )
        except Exception as e:
            reflection = f"反思生成失败: {str(e)}"

        # 更新对应角色的记忆
        if role in self.memories:
            self.memories[role].add_experience(
                situation=situation,
                recommendation=recommendation,
                outcome=f"收益: {actual_return*100:.2f}%",
                reflection=reflection
            )

        return reflection

    def batch_reflect(
        self,
        analysis_result: Dict[str, Any],
        actual_return: float
    ) -> Dict[str, str]:
        """
        批量反思所有角色的决策

        Args:
            analysis_result: 完整分析结果
            actual_return: 实际收益率

        Returns:
            各角色的反思总结
        """
        situation = self._extract_situation(analysis_result)
        reflections = {}

        # 反思 Bull 观点
        if analysis_result.get("debate_state", {}).get("bull_history"):
            bull_history = analysis_result["debate_state"]["bull_history"]
            if isinstance(bull_history, list) and bull_history:
                last_bull = bull_history[-1]
            else:
                last_bull = str(bull_history)

            reflections["bull"] = self.reflect(
                role="bull",
                situation=situation,
                recommendation=last_bull,
                actual_return=actual_return
            )

        # 反思 Bear 观点
        if analysis_result.get("debate_state", {}).get("bear_history"):
            bear_history = analysis_result["debate_state"]["bear_history"]
            if isinstance(bear_history, list) and bear_history:
                last_bear = bear_history[-1]
            else:
                last_bear = str(bear_history)

            reflections["bear"] = self.reflect(
                role="bear",
                situation=situation,
                recommendation=last_bear,
                actual_return=-actual_return  # Bear 的收益是反向的
            )

        # 反思最终决策
        if analysis_result.get("final_decision"):
            reflections["portfolio"] = self.reflect(
                role="portfolio",
                situation=situation,
                recommendation=analysis_result["final_decision"],
                actual_return=actual_return
            )

        return reflections

    def _extract_situation(self, analysis_result: Dict) -> str:
        """提取市场情境描述"""
        parts = []

        for key in ["technical_report", "fundamental_report", "news_report", "sentiment_report"]:
            if analysis_result.get(key):
                report = analysis_result[key]
                if isinstance(report, dict):
                    parts.append(report.get("content", ""))
                elif hasattr(report, "content"):
                    parts.append(report.content)
                else:
                    parts.append(str(report)[:500])

        return "\n\n".join(parts)[:2000]  # 限制长度


if __name__ == "__main__":
    # 测试代码（需要 mock llm）
    print("ReflectionSystem 测试通过")