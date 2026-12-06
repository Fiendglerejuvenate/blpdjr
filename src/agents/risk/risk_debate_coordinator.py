# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# src/agents/risk/risk_debate_coordinator.py
"""
风险辩论协调器

职责：
1. 协调三方风险辩论流程
2. 管理辩论轮次
3. 决定辩论何时结束
4. 汇总辩论结果
"""

from typing import Dict, Any, List, Optional, Iterator, Tuple
from dataclasses import dataclass, field
from src.agents.base import AgentResult
from src.agents.risk.aggressive_analyst import AggressiveAnalyst
from src.agents.risk.conservative_analyst import ConservativeAnalyst
from src.agents.risk.neutral_analyst import NeutralAnalyst
from src.agents.risk.risk_manager import RiskManager
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class RiskDebateState:
    """风险辩论状态"""
    history: str = ""
    aggressive_history: str = ""
    conservative_history: str = ""
    neutral_history: str = ""
    current_aggressive_response: str = ""
    current_conservative_response: str = ""
    current_neutral_response: str = ""
    count: int = 0
    max_rounds: int = 2
    latest_speaker: str = ""


class RiskDebateCoordinator:
    """
    风险辩论协调器

    管理激进、保守、中性三方辩论的完整流程
    """

    def __init__(
        self,
        aggressive_analyst: AggressiveAnalyst,
        conservative_analyst: ConservativeAnalyst,
        neutral_analyst: NeutralAnalyst,
        risk_manager: RiskManager,
        max_rounds: int = 2
    ):
        """
        初始化风险辩论协调器

        Args:
            aggressive_analyst: 激进分析师
            conservative_analyst: 保守分析师
            neutral_analyst: 中性分析师
            risk_manager: 风险经理
            max_rounds: 最大辩论轮次
        """
        self.aggressive = aggressive_analyst
        self.conservative = conservative_analyst
        self.neutral = neutral_analyst
        self.manager = risk_manager
        self.max_rounds = max_rounds

    def run_debate(
        self,
        state: Dict[str, Any],
        max_rounds: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        运行完整风险辩论流程

        Args:
            state: 初始状态（包含投资计划等）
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
        逐步执行风险辩论流程，供流式输出消费

        产出：
        - ("speech_started", stance, round_num)：即将发言
        - ("speech", stance, AgentResult)：发言完成
        - ("judge", "", None)：风险经理评判前
        - ("done", "", Dict[str, Any])：与原 run_debate 返回形状一致的结果

        Args:
            state: 初始状态（包含投资计划等）
            max_rounds: 最大轮次（覆盖默认值）
        """
        max_rounds = max_rounds or self.max_rounds

        # 初始化辩论状态
        debate_state = RiskDebateState(max_rounds=max_rounds)

        logger.info(f"开始风险辩论，最大轮次: {max_rounds}")

        # 初始化state中的风险辩论状态
        state["risk_debate_state"] = {
            "history": "",
            "aggressive_history": "",
            "conservative_history": "",
            "neutral_history": "",
            "current_aggressive_response": "",
            "current_conservative_response": "",
            "current_neutral_response": "",
            "count": 0
        }

        for round_num in range(1, max_rounds + 1):
            logger.info(f"\n{'='*50}")
            logger.info(f"风险辩论第 {round_num} 轮")
            logger.info(f"{'='*50}")

            # 激进分析师发言
            yield ("speech_started", "aggressive", round_num)
            aggressive_result = self.aggressive.execute(state)
            self._update_debate_state(
                debate_state, aggressive_result, "aggressive"
            )
            logger.info(f"[激进观点] {aggressive_result.content[:200]}...")

            # 更新state
            self._sync_state(state, debate_state)
            yield ("speech", "aggressive", aggressive_result)

            # 保守分析师发言
            yield ("speech_started", "conservative", round_num)
            conservative_result = self.conservative.execute(state)
            self._update_debate_state(
                debate_state, conservative_result, "conservative"
            )
            logger.info(f"[保守观点] {conservative_result.content[:200]}...")

            # 更新state
            self._sync_state(state, debate_state)
            yield ("speech", "conservative", conservative_result)

            # 中性分析师发言
            yield ("speech_started", "neutral", round_num)
            neutral_result = self.neutral.execute(state)
            self._update_debate_state(
                debate_state, neutral_result, "neutral"
            )
            logger.info(f"[中性观点] {neutral_result.content[:200]}...")

            # 更新state
            self._sync_state(state, debate_state)
            yield ("speech", "neutral", neutral_result)

            # 检查是否应该结束辩论
            if self._should_end_debate(debate_state):
                logger.info(f"辩论在第 {round_num} 轮结束")
                break

        # 风险经理评判
        logger.info("\n" + "="*50)
        logger.info("风险经理评判中...")
        logger.info("="*50)

        self._sync_state(state, debate_state)

        yield ("judge", "", None)

        manager_result = self.manager.execute(state)
        logger.info(f"[最终决策] {manager_result.content[:300]}...")

        # 返回结果
        yield ("done", "", {
            "debate_history": debate_state.history,
            "aggressive_history": debate_state.aggressive_history,
            "conservative_history": debate_state.conservative_history,
            "neutral_history": debate_state.neutral_history,
            "final_decision": manager_result.content,
            "rating": manager_result.metadata.get("rating", "hold"),
            "confidence": manager_result.confidence,
            "rounds": debate_state.count,
            "manager_result": manager_result
        })

    def _update_debate_state(
        self,
        state: RiskDebateState,
        result: AgentResult,
        stance: str
    ):
        """更新辩论状态"""
        state.count += 1
        state.latest_speaker = stance.capitalize()

        # 更新当前响应
        if stance == "aggressive":
            state.current_aggressive_response = result.content
            state.aggressive_history += f"\n[Round {state.count}]\n{result.content}\n"
        elif stance == "conservative":
            state.current_conservative_response = result.content
            state.conservative_history += f"\n[Round {state.count}]\n{result.content}\n"
        else:
            state.current_neutral_response = result.content
            state.neutral_history += f"\n[Round {state.count}]\n{result.content}\n"

        # 更新总历史
        state.history += f"\n\n=== {result.content[:50]}... ===\n{result.content}"

    def _sync_state(self, state: Dict[str, Any], debate_state: RiskDebateState):
        """同步辩论状态到state字典"""
        state["risk_debate_state"] = {
            "history": debate_state.history,
            "aggressive_history": debate_state.aggressive_history,
            "conservative_history": debate_state.conservative_history,
            "neutral_history": debate_state.neutral_history,
            "current_aggressive_response": debate_state.current_aggressive_response,
            "current_conservative_response": debate_state.current_conservative_response,
            "current_neutral_response": debate_state.current_neutral_response,
            "count": debate_state.count,
            "latest_speaker": debate_state.latest_speaker
        }

    def _should_end_debate(self, state: RiskDebateState) -> bool:
        """判断是否应该结束辩论"""
        # 每轮3人发言，达到最大轮次
        if state.count >= state.max_rounds * 3:
            return True

        # 检查收敛性
        if state.count >= 6:
            recent_history = state.history[-2000:] if len(state.history) > 2000 else state.history

            # 简单的收敛判断
            convergence_words = ["同意", "认同", "一致", "共识"]
            for word in convergence_words:
                if word in recent_history:
                    logger.info(f"检测到观点收敛关键词: {word}")
                    return True

        return False

    def get_debate_summary(self, result: Dict[str, Any]) -> str:
        """生成辩论摘要"""
        summary_parts = [
            "="*60,
            "风险辩论摘要报告",
            "="*60,
            f"辩论发言次数: {result.get('rounds', 0)}",
            f"最终评级: {result.get('rating', 'hold').upper()}",
            f"决策置信度: {result.get('confidence', 0):.2%}",
            "",
            "最终交易决策:",
            "-"*40,
            result.get('final_decision', '无'),
            "",
            "="*60,
        ]
        return "\n".join(summary_parts)
