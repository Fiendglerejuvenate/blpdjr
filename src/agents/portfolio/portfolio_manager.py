# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# src/agents/portfolio/portfolio_manager.py
"""
投资组合经理

职责：
1. 最终投资决策
2. 资产配置建议
3. 组合风险管理
4. 利用历史经验优化决策

改进（参考 TradingAgents）：
- 结构化输出：优先使用 Pydantic schema + JSON mode，失败时 fallback 到正则解析
- 防幻觉注入：注入确定性市场数据快照，防止编造价格
- 使用 deep_llm（关键决策角色）
"""

from typing import Dict, Any, Optional
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.agents.schemas import PortfolioDecision, PortfolioRating, render_pm_decision
from src.utils.logger import get_logger

logger = get_logger(__name__)


class PortfolioManager(BaseAgent):
    """
    投资组合经理

    任务：综合风险评估结果，做出最终投资决策
    """

    SYSTEM_PROMPT = """你是投资组合经理，负责综合风险评估并做出最终投资决策。

**决策原则**：
1. **综合评估**：整合所有分析结果和风险评估
2. **风险平衡**：在收益和风险之间取得平衡
3. **组合视角**：考虑投资组合整体配置
4. **明确执行**：给出可操作的执行方案

**七档评级体系**：
| 评级 | 含义 | 建议仓位 | 风险特征 |
|------|------|----------|----------|
| 强烈买入 | 高确定性机会 | 80-100% | 风险可控，收益预期高 |
| 买入 | 看好后市 | 50-80% | 风险适中，收益可期 |
| 增持 | 偏看好 | 40-60% | 风险偏低 |
| 持有 | 观望等待 | 20-40% | 不确定性较高 |
| 减持 | 风险大于机会 | 10-20% | 下行风险较大 |
| 卖出 | 看空后市 | 0-10% | 明显下行趋势 |
| 强烈卖出 | 高确定性风险 | 0% | 重大利空，立即离场 |

**重要规则**：
- 所有价格引用必须基于"确定性市场数据快照"中的数值
- 如果分析师报告中的价格与快照冲突，以快照为准
- 不得编造未在快照中出现的价格或点位

**输出要求**：
1. 明确的评级（七档之一）
2. 具体的仓位建议
3. 入场/出场策略
4. 止损止盈设置
5. 主要风险提示

请用中文输出你的分析和最终决策。"""

    def __init__(self, llm_client, memory=None, adapter=None):
        """
        初始化投资组合经理

        Args:
            llm_client: LLM客户端（应使用 deep_llm）
            memory: 记忆系统（可选）
            adapter: 数据适配器（可选，用于防幻觉快照）
        """
        super().__init__(name="PortfolioManager", llm_client=llm_client, memory=memory, adapter=adapter)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行最终投资决策

        Args:
            state: 包含所有分析结果和风险评估的状态

        Returns:
            AgentResult: 最终投资决策
        """
        # 获取股票信息
        stock_code = state.get("stock_code", "未知")
        stock_name = state.get("stock_name", "未知股票")

        # 获取投资计划
        investment_plan = state.get("investment_plan", "")

        # 获取交易员决策
        trade_decision = state.get("trade_decision", "")

        # 获取风险评估
        risk_state = state.get("risk_state", {})
        risk_decision = ""
        if risk_state:
            risk_decision = risk_state.get("judge_decision", "")

        # 获取分析师报告
        reports = self._get_analyst_reports(state)

        # 获取历史经验
        past_lessons = ""
        if self.memory:
            experiences = self.memory.get_similar_experiences(
                self._build_situation(reports, investment_plan),
                n_matches=3
            )
            past_lessons = "\n\n".join([
                f"历史经验{i+1}:\n{e.get('reflection', '')}"
                for i, e in enumerate(experiences)
                if e.get("reflection")
            ])

        # 构建prompt（确定性数值随分析师报告一起进入 prompt，见 format_analyst_reports）
        prompt = self._build_prompt(
            stock_code=stock_code,
            stock_name=stock_name,
            reports=reports,
            investment_plan=investment_plan,
            trade_decision=trade_decision,
            risk_decision=risk_decision,
            past_lessons=past_lessons
        )

        # 优先尝试结构化输出
        structured_result = self.llm.chat_with_system_structured(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt,
            schema=PortfolioDecision
        )

        if structured_result is not None:
            # 结构化输出成功
            content = render_pm_decision(structured_result)
            action = self._rating_to_action(structured_result.rating)

            logger.info(
                f"PortfolioManager 结构化输出成功: rating={structured_result.rating.value}, "
                f"position={structured_result.position_pct:.0f}%, confidence={structured_result.confidence:.2f}"
            )

            return AgentResult(
                agent_name="PortfolioManager",
                content=content,
                confidence=structured_result.confidence,
                metadata={
                    "rating": structured_result.rating.value,
                    "decision": action,
                    "position_pct": structured_result.position_pct,
                    "stock_code": stock_code,
                    "structured": True
                },
                structured=structured_result
            )

        # Fallback: 自由文本 + 正则解析
        logger.info("PortfolioManager 结构化输出失败，fallback 到自由文本模式")
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        # 解析决策
        decision = self._parse_decision(content)

        return AgentResult(
            agent_name="PortfolioManager",
            content=content,
            # 兜底自由文本里拿不到置信度，绝不编造数字
            confidence=None,
            metadata={
                "rating": decision.get("rating", "持有"),
                "decision": decision.get("action", "hold"),
                "stock_code": stock_code,
                "structured": False
            }
        )

    def _rating_to_action(self, rating: PortfolioRating) -> str:
        """将评级映射为 action"""
        buy_ratings = {PortfolioRating.STRONG_BUY, PortfolioRating.BUY, PortfolioRating.OVERWEIGHT}
        sell_ratings = {PortfolioRating.SELL, PortfolioRating.STRONG_SELL, PortfolioRating.UNDERWEIGHT}
        if rating in buy_ratings:
            return "buy"
        elif rating in sell_ratings:
            return "sell"
        return "hold"

    def _build_prompt(
        self,
        stock_code: str,
        stock_name: str,
        reports: str,
        investment_plan: str,
        trade_decision: str,
        risk_decision: str,
        past_lessons: str,
    ) -> str:
        """构建决策prompt"""
        prompt_parts = [
            f"## 股票信息\n股票代码: {stock_code}\n股票名称: {stock_name}",
        ]

        prompt_parts.append("\n## 分析师报告摘要\n")
        prompt_parts.append(reports)

        if investment_plan:
            prompt_parts.append("\n## 投资计划（研究员辩论结果）\n")
            prompt_parts.append(investment_plan[:800])

        if trade_decision:
            prompt_parts.append("\n## 交易员建议\n")
            prompt_parts.append(trade_decision[:600])

        if risk_decision:
            prompt_parts.append("\n## 风险评估结论\n")
            prompt_parts.append(risk_decision[:600])

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)
            prompt_parts.append("\n请吸取这些教训，避免重复错误。")

        prompt_parts.append("""
---

请综合以上所有分析，做出你的最终投资决策：
1. **评级**：七档评级（强烈买入/买入/增持/持有/减持/卖出/强烈卖出）
2. **仓位建议**：建议仓位百分比（0-100）
3. **执行策略**：入场条件、分批建仓计划（引用确定性快照中的价格）
4. **止损止盈**：具体价位设置（引用确定性快照中的价格）
5. **风险提示**：主要风险因素
""")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state, max_chars=500)

    def _build_situation(self, reports: str, investment_plan: str) -> str:
        """构建情境描述（用于记忆检索）"""
        combined = f"{reports}\n{investment_plan}"
        return combined[:1500]

    def _parse_decision(self, content: str) -> Dict[str, Any]:
        """
        解析最终决策（fallback 用，保留原有评级提取逻辑）

        兜底自由文本里模型没有给出置信度，因此**不再编造任何置信度数字**，
        只返回评级与由评级映射出的 action。

        Args:
            content: 模型返回的自由文本

        Returns:
            Dict[str, Any]: `{"rating": str, "action": str}`，
                action 取值为 `buy` / `hold` / `sell`
        """
        import re

        rating = None

        # 优先从结构化声明中提取评级。
        # 允许加粗在冒号前后（模型常写 `**评级**：增持`），否则会匹配不到声明、
        # 退回下面的子串匹配，把「增持」读成「持有」、把「强烈卖出」读成「卖出」。
        rating_pattern = (
            r'(?:评级|投资决策|投资建议)\*{0,2}[：:]?[ \t]*\*{0,2}'
            r'(强烈买入|买入|增持|持有|减持|卖出|强烈卖出)'
        )
        matches = re.findall(rating_pattern, content)
        if matches:
            rating = matches[-1]

        # 如果没有结构化声明，在文末500字符中做子串匹配
        if not rating:
            tail = content[-500:]
            if "强烈买入" in tail:
                rating = "强烈买入"
            elif "强烈卖出" in tail:
                rating = "强烈卖出"
            elif "卖出" in tail:
                rating = "卖出"
            elif "减持" in tail:
                rating = "减持"
            elif "买入" in tail:
                rating = "买入"
            elif "增持" in tail:
                rating = "增持"
            else:
                rating = "持有"

        # 评级映射到 action（不再附带置信度）
        rating_map: Dict[str, str] = {
            "强烈买入": "buy",
            "买入": "buy",
            "增持": "buy",
            "持有": "hold",
            "减持": "sell",
            "卖出": "sell",
            "强烈卖出": "sell",
        }
        action = rating_map.get(rating, "hold")

        return {
            "rating": rating,
            "action": action,
        }
