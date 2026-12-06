# free signals: https://194-242-56-10.sslip.io/m/gh
# src/agents/risk/risk_manager.py
"""
风险经理

职责：
1. 评判三方风险辩论
2. 做出最终风险调整决策
3. 制定详细的交易执行计划
4. 利用历史经验优化决策
"""

from typing import Dict, Any, Optional
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.utils.logger import get_logger

logger = get_logger(__name__)


class RiskManager(BaseAgent):
    """
    风险经理

    任务：评判激进、保守、中性三方辩论，做出最终风险调整决策
    """

    SYSTEM_PROMPT = """你是一位风险经理和投资组合管理者，任务是综合风险分析师的辩论，做出最终交易决策。

**评判标准**：
1. **风险收益平衡**：评估三方论点的风险收益比
2. **市场环境适配**：考虑当前市场环境的最优策略
3. **论据质量**：评估各方论据的说服力和数据支撑
4. **历史教训**：参考过去的成功和失败经验

**决策评级**：
- **买入(Buy)**：强烈看好，积极建仓
- **增仓(Overweight)**：看好，逐步增仓
- **持有(Hold)**：维持现状，观望等待
- **减仓(Underweight)**：降低仓位，锁定利润
- **卖出(Sell)**：退出持仓，规避风险

**输出要求**：
1. **评级**：明确给出一个评级
2. **执行摘要**：入场策略、仓位管理、关键风险位、时间框架
3. **投资逻辑**：详细阐述决策理由，基于辩论中的关键论据

**决策原则**：
- 必须做出明确决策，不要模棱两可
- 决策要有说服力，基于具体证据
- 给出具体可执行的交易计划

请用中文输出你的决策和执行计划。"""

    def __init__(self, llm_client, memory=None):
        """
        初始化风险经理

        Args:
            llm_client: LLM客户端
            memory: 记忆系统（可选）
        """
        super().__init__(name="RiskManager", llm_client=llm_client, memory=memory)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行风险辩论评判

        Args:
            state: 包含风险辩论状态和投资计划

        Returns:
            AgentResult: 最终交易决策
        """
        # 获取辩论状态
        risk_debate_state = state.get("risk_debate_state") or {}
        history = risk_debate_state.get("history", "")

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
            investment_plan=investment_plan,
            reports=reports,
            history=history,
            past_lessons=past_lessons,
            risk_metrics=risk_metrics
        )

        # 调用LLM
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        # 解析决策
        decision = self._parse_decision(content)

        # 应用量化风控规则（可覆盖 LLM 判断）
        if risk_metrics:
            decision = self._apply_risk_rules(risk_metrics, decision)

        return AgentResult(
            agent_name="RiskManager",
            content=content,
            confidence=decision.get("confidence", 0.7),
            metadata={
                "rating": decision.get("rating", "hold"),
                "stock_code": stock_code,
                "rounds": risk_debate_state.get("count", 0)
            }
        )

    def _build_prompt(
        self,
        stock_code: str,
        stock_name: str,
        investment_plan: str,
        reports: str,
        history: str,
        past_lessons: str,
        risk_metrics: Optional[Dict[str, Any]] = None
    ) -> str:
        """构建评判prompt"""
        prompt_parts = [
            f"## 股票信息\n股票代码: {stock_code}\n股票名称: {stock_name}",
            "\n## 投资计划\n",
            investment_plan,
            "\n## 分析师报告摘要\n",
            reports,
        ]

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
            prompt_parts.append("\n请在决策中充分考虑以上量化指标。")

        prompt_parts.append("\n## 风险辩论记录\n")
        prompt_parts.append(history if history else "暂无辩论记录")

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)
            prompt_parts.append("\n请吸取这些教训，避免重复过去的错误。")

        prompt_parts.append("""

---

请综合评估风险辩论，做出你的最终交易决策。
必须明确给出评级：买入/增仓/持有/减仓/卖出
""")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state)

    def _build_situation(self, reports: str, history: str) -> str:
        """构建情境描述"""
        combined = f"{reports}\n{history}"
        return combined[:1500]

    def _parse_decision(self, content: str) -> Dict[str, Any]:
        """解析决策"""
        import re
        content_lower = content.lower()

        rating = None
        confidence = 0.65

        # 优先从结构化声明中提取（如 "评级：卖出 (Sell)"、"最终交易决策：买入"）
        rating_pattern = r'(?:评级|决策|建议|交易决策)[：:\s]*\*{0,2}(强烈买入|买入|增持|持有|减持|卖出|强烈卖出|buy|sell|hold|overweight|underweight)'
        matches = re.findall(rating_pattern, content, re.IGNORECASE)
        if matches:
            last = matches[-1].lower()
            if last in ("buy", "买入", "强烈买入", "overweight", "增持"):
                rating = "buy" if last in ("buy", "买入", "强烈买入") else "overweight"
                confidence = 0.80 if last in ("buy", "买入", "强烈买入") else 0.75
            elif last in ("sell", "卖出", "强烈卖出", "underweight", "减持"):
                rating = "sell" if last in ("sell", "卖出", "强烈卖出") else "underweight"
                confidence = 0.80 if last in ("sell", "卖出", "强烈卖出") else 0.75
            else:
                rating = "hold"
                confidence = 0.65

        # 如果没有结构化声明，在文末500字符中做子串匹配
        if not rating:
            tail = content[-500:]
            tail_lower = tail.lower()
            if "卖出" in tail or "sell" in tail_lower:
                rating = "sell"
                confidence = 0.80
            elif "减仓" in tail or "underweight" in tail_lower:
                rating = "underweight"
                confidence = 0.75
            elif "买入" in tail or "buy" in tail_lower:
                rating = "buy"
                confidence = 0.80
            elif "增仓" in tail or "overweight" in tail_lower:
                rating = "overweight"
                confidence = 0.75
            else:
                rating = "hold"
                confidence = 0.65

        # 根据论据强度调整置信度
        strength_keywords = ["强烈", "明确", "确定", "肯定", "推荐"]
        for kw in strength_keywords:
            if kw in content:
                confidence += 0.03

        uncertainty_keywords = ["可能", "或许", "不确定", "风险", "观望"]
        for kw in uncertainty_keywords:
            if kw in content:
                confidence -= 0.02

        return {
            "rating": rating,
            "confidence": max(0.4, min(0.95, confidence))
        }

    def _apply_risk_rules(
        self,
        metrics: Dict[str, Any],
        decision: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        应用量化风控规则

        硬性规则不可被 LLM 覆盖，用于兜底极端风险场景。

        Args:
            metrics: 量化风险指标
            decision: LLM 解析出的决策 {"rating": ..., "confidence": ...}

        Returns:
            经规则校验后的决策
        """
        rating = decision.get("rating", "hold")
        confidence = decision.get("confidence", 0.65)

        max_dd = abs(metrics.get("max_drawdown", 0))
        volatility = metrics.get("volatility", 0)
        sharpe = metrics.get("sharpe_ratio", 0)

        # 规则1: 最大回撤超过 30% → 强制降级为 underweight
        if max_dd > 0.30 and rating in ("buy", "overweight"):
            logger.warning(f"风控规则触发: 最大回撤 {max_dd:.1%} > 30%, 评级从 {rating} 降为 underweight")
            return {"rating": "underweight", "confidence": 0.85, "rule_override": "回撤超限"}

        # 规则2: 波动率超过 50% → 最高只能 hold
        if volatility > 0.50 and rating in ("buy", "overweight"):
            logger.warning(f"风控规则触发: 波动率 {volatility:.1%} > 50%, 评级从 {rating} 降为 hold")
            return {"rating": "hold", "confidence": 0.80, "rule_override": "波动率过高"}

        # 规则3: 夏普比率 < 0 且 LLM 建议买入 → 降为 hold
        if sharpe < 0 and rating == "buy":
            logger.warning(f"风控规则触发: 夏普比率 {sharpe:.2f} < 0, 评级从 buy 降为 hold")
            return {"rating": "hold", "confidence": 0.75, "rule_override": "风险补偿不足"}

        # 规则4: 近期波动率急剧放大（超过年化波动率 1.5 倍）→ 降低置信度
        recent_vol = metrics.get("recent_volatility", 0)
        if volatility > 0 and recent_vol > volatility * 1.5:
            confidence = max(0.4, confidence - 0.10)
            logger.info(f"风控提示: 近期波动率 {recent_vol:.1%} 显著高于年均 {volatility:.1%}, 置信度下调")

        return {"rating": rating, "confidence": confidence}
