# src/agents/researchers/debate_coordinator.py
"""
辩论协调器

职责：
1. 协调多空辩论流程
2. 管理辩论轮次
3. 决定辩论何时结束
4. 汇总辩论结果
"""

from typing import Dict, Any, List, Optional, Iterator, Tuple
from dataclasses import dataclass, field
from src.agents.base import AgentResult
from src.agents.researchers.bull_researcher import BullResearcher
from src.agents.researchers.bear_researcher import BearResearcher
from src.agents.researchers.research_manager import ResearchManager
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class DebateState:
    """辩论状态"""
    history: str = ""
    bull_history: str = ""
    bear_history: str = ""
    current_response: str = ""
    round_count: int = 0
    max_rounds: int = 3
    is_finished: bool = False


class DebateCoordinator:
    """
    辩论协调器

    管理多空辩论的完整流程
    """

    def __init__(
        self,
        bull_researcher: BullResearcher,
        bear_researcher: BearResearcher,
        research_manager: ResearchManager,
        max_rounds: int = 3
    ):
        """
        初始化辩论协调器

        Args:
            bull_researcher: 看涨研究员
            bear_researcher: 看跌研究员
            research_manager: 研究经理
            max_rounds: 最大辩论轮次
        """
        self.bull = bull_researcher
        self.bear = bear_researcher
        self.manager = research_manager
        self.max_rounds = max_rounds

    def run_debate(
        self,
        state: Dict[str, Any],
        max_rounds: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        运行完整辩论流程

        Args:
            state: 初始状态（包含分析师报告等）
            max_rounds: 最大轮次（覆盖默认值）

        Returns:
            辩论结果
        """
        payload: Dict[str, Any] = {}
        for kind, _, data in self.iter_debate(state, max_rounds=max_rounds):
            if kind == "done":
                payload = data
        return payload

    def iter_debate(
        self,
        state: Dict[str, Any],
        max_rounds: Optional[int] = None
    ) -> Iterator[Tuple[str, str, Any]]:
        """
        逐步执行辩论流程，供流式输出消费

        产出：
        - ("speech_started", stance, round_num)：即将发言
        - ("speech", stance, AgentResult)：发言完成
        - ("judge", "", None)：研究经理评判前
        - ("done", "", Dict[str, Any])：与原 run_debate 返回形状一致的结果

        Args:
            state: 初始状态（包含分析师报告等）
            max_rounds: 最大轮次（覆盖默认值）
        """
        max_rounds = max_rounds or self.max_rounds

        # 初始化辩论状态
        debate_state = DebateState(max_rounds=max_rounds)

        logger.info(f"开始多空辩论，最大轮次: {max_rounds}")

        # 第一轮：看涨先发言
        state["debate_state"] = {
            "history": "",
            "current_response": "",
            "round_count": 0
        }

        for round_num in range(1, max_rounds + 1):
            logger.info(f"\n{'='*50}")
            logger.info(f"辩论第 {round_num} 轮")
            logger.info(f"{'='*50}")

            # 看涨研究员发言
            yield ("speech_started", "bull", round_num)
            bull_result = self.bull.execute(state)
            self._update_debate_state(
                debate_state, bull_result, "bull"
            )
            logger.info(f"[看涨观点] {bull_result.content[:200]}...")

            # 更新state
            state["debate_state"] = {
                "history": debate_state.history,
                "current_response": debate_state.current_response,
                "round_count": debate_state.round_count
            }
            yield ("speech", "bull", bull_result)

            # 看跌研究员发言
            yield ("speech_started", "bear", round_num)
            bear_result = self.bear.execute(state)
            self._update_debate_state(
                debate_state, bear_result, "bear"
            )
            logger.info(f"[看跌观点] {bear_result.content[:200]}...")

            # 更新state
            state["debate_state"] = {
                "history": debate_state.history,
                "current_response": debate_state.current_response,
                "round_count": debate_state.round_count
            }
            yield ("speech", "bear", bear_result)

            # 检查是否应该结束辩论
            if self._should_end_debate(debate_state):
                logger.info(f"辩论在第 {round_num} 轮结束")
                break

        # 研究经理评判
        logger.info("\n" + "="*50)
        logger.info("研究经理评判中...")
        logger.info("="*50)

        state["debate_state"] = {
            "history": debate_state.history,
            "current_response": debate_state.current_response,
            "round_count": debate_state.round_count
        }

        yield ("judge", "", None)

        manager_result = self.manager.execute(state)
        logger.info(f"[投资决策] {manager_result.content[:300]}...")

        # 返回结果
        yield ("done", "", {
            "debate_history": debate_state.history,
            "bull_history": debate_state.bull_history,
            "bear_history": debate_state.bear_history,
            "investment_plan": manager_result.content,
            "decision": manager_result.metadata.get("decision", "hold"),
            "confidence": manager_result.confidence,
            "rounds": debate_state.round_count,
            "manager_result": manager_result
        })

    def _update_debate_state(
        self,
        state: DebateState,
        result: AgentResult,
        stance: str
    ):
        """更新辩论状态"""
        state.round_count += 1
        state.current_response = result.content

        # 更新历史
        if stance == "bull":
            state.bull_history += f"\n[Round {state.round_count}]\n{result.content}\n"
        else:
            state.bear_history += f"\n[Round {state.round_count}]\n{result.content}\n"

        # 更新总历史
        state.history += f"\n\n=== 第 {state.round_count} 轮 ===\n{result.content}"

    def _should_end_debate(self, state: DebateState) -> bool:
        """判断是否应该结束辩论"""
        # 达到最大轮次
        if state.round_count >= state.max_rounds * 2:  # 每轮包含双方发言
            return True

        # 检查收敛性（观点趋于一致或僵持）
        if state.round_count >= 4:
            recent_history = state.history[-2000:] if len(state.history) > 2000 else state.history

            # 简单的收敛判断：检查是否出现"同意"、"认同"等词汇
            convergence_words = ["同意", "认同", "一致认为", "共识"]
            for word in convergence_words:
                if word in recent_history:
                    logger.info(f"检测到观点收敛关键词: {word}")
                    return True

        return False

    def get_debate_summary(self, result: Dict[str, Any]) -> str:
        """生成辩论摘要"""
        summary_parts = [
            "="*60,
            "辩论摘要报告",
            "="*60,
            f"辩论轮次: {result.get('rounds', 0)}",
            f"最终决策: {result.get('decision', 'hold').upper()}",
            f"决策置信度: {result.get('confidence', 0):.2%}",
            "",
            "投资计划:",
            "-"*40,
            result.get('investment_plan', '无'),
            "",
            "="*60,
        ]
        return "\n".join(summary_parts)