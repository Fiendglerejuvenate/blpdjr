# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# src/orchestrator/workflow.py
"""
分析工作流

整合所有组件，实现完整的多智能体分析流程
"""

import os
from typing import Dict, Any, Optional, List
from datetime import datetime
from pathlib import Path

import pandas as pd

from src.agents.base import AgentResult
from src.agents.analysts.team import AnalystTeam
from src.agents.researchers import BullResearcher, BearResearcher, ResearchManager, DebateCoordinator
from src.agents.trader.trader import Trader
from src.agents.risk import (
    AggressiveAnalyst,
    ConservativeAnalyst,
    NeutralAnalyst,
    RiskManager,
    RiskDebateCoordinator
)
from src.agents.portfolio.portfolio_manager import PortfolioManager
from src.memory import ExperienceMemory

#: 分析师名（selected_analysts 里的短名）→ 报告键名（state 与事件 stage 用）
_ANALYST_STAGE_MAP = {
    "technical": "technical_report",
    "fundamental": "fundamental_report",
    "news": "news_report",
    "sentiment": "sentiment_report",
}

#: 默认四个分析师，与 _run_analysts 的兜底一致
_DEFAULT_ANALYSTS = ["technical", "fundamental", "news", "sentiment"]
from src.memory.reflection import ReflectionSystem
from src.orchestrator.states import (
    AnalysisState,
    DebateState,
    RiskDebateState,
    WorkflowConfig,
    create_initial_state,
    create_initial_debate_state,
    create_initial_risk_state
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

# 分析师 metadata 里需要原样带到 state 的列表型字段（新闻分析师的事件/风险/催化剂、
# 交叉验证提示）；报告正文与 facts 之外的键一律不带，避免 state 膨胀
_CARRIED_REPORT_KEYS = ("events", "risk_factors", "catalysts", "warnings")


class AnalysisWorkflow:
    """
    完整分析工作流

    流程：
    1. 分析师团队 → 并行分析
    2. 研究员辩论 → 多空交锋
    3. 交易员 → 制定交易计划
    4. 风险团队 → 风险评估辩论
    5. 投资组合经理 → 最终决策

    双层 LLM 架构（参考 TradingAgents）：
    - quick_llm: 分析师、辩论者、交易员、风控辩论（高频调用）
    - deep_llm:  研究经理、投资组合经理（关键决策）
    """

    def __init__(
        self,
        llm_client=None,
        config: WorkflowConfig = None,
        memory_dir: str = "./data/memory",
        adapter = None,
        search_tool = None,
        quick_llm = None,
        deep_llm = None
    ):
        """
        初始化工作流

        Args:
            llm_client: LLM客户端（向后兼容，若提供则 quick/deep 均使用此客户端）
            config: 工作流配置
            memory_dir: 记忆存储目录
            adapter: 数据适配器（用于分析师获取数据）
            search_tool: 搜索工具（用于新闻分析）
            quick_llm: 快速模型客户端（分析师、辩论者、交易员）
            deep_llm: 深度模型客户端（研究经理、投资组合经理）
        """
        # 双层 LLM 分配：优先使用显式传入的 quick/deep，否则 fallback 到 llm_client
        if quick_llm and deep_llm:
            self.quick_llm = quick_llm
            self.deep_llm = deep_llm
        elif llm_client:
            # 向后兼容：单一 LLM 同时作为 quick 和 deep
            self.quick_llm = llm_client
            self.deep_llm = llm_client
        else:
            # 自动创建双层 LLM
            from src.llm import create_llm_pair
            self.quick_llm, self.deep_llm = create_llm_pair()

        # 保留 self.llm 向后兼容（指向 quick_llm）
        self.llm = self.quick_llm

        self.config = config or WorkflowConfig()
        self.adapter = adapter
        self.search_tool = search_tool

        # 创建记忆目录
        os.makedirs(memory_dir, exist_ok=True)

        # 初始化记忆系统
        self.memories = {}
        if self.config.enable_memory:
            self.memories = {
                "bull": ExperienceMemory("bull", os.path.join(memory_dir, "bull_memory.json")),
                "bear": ExperienceMemory("bear", os.path.join(memory_dir, "bear_memory.json")),
                "trader": ExperienceMemory("trader", os.path.join(memory_dir, "trader_memory.json")),
                "portfolio": ExperienceMemory("portfolio", os.path.join(memory_dir, "portfolio_memory.json")),
            }

        # 初始化分析师团队（quick_llm + adapter）
        if adapter:
            self.analyst_team = AnalystTeam(self.quick_llm, adapter, search_tool, self.memories)
        else:
            self.analyst_team = None
            logger.warning("未提供adapter，分析师团队功能将不可用")

        # 初始化研究员团队（quick_llm 用于辩论者，deep_llm 用于研究经理）
        self.bull_researcher = BullResearcher(
            llm_client=self.quick_llm,
            memory=self.memories.get("bull")
        )
        self.bear_researcher = BearResearcher(
            llm_client=self.quick_llm,
            memory=self.memories.get("bear")
        )
        self.research_manager = ResearchManager(
            llm_client=self.deep_llm,
            memory=self.memories.get("portfolio")
        )
        self.debate_coordinator = DebateCoordinator(
            bull_researcher=self.bull_researcher,
            bear_researcher=self.bear_researcher,
            research_manager=self.research_manager,
            max_rounds=self.config.max_debate_rounds
        )

        # 初始化交易员（quick_llm + adapter 用于防幻觉快照）
        self.trader = Trader(
            llm_client=self.quick_llm,
            memory=self.memories.get("trader"),
            adapter=adapter
        )

        # 初始化风险团队（quick_llm）
        self.aggressive_analyst = AggressiveAnalyst(llm_client=self.quick_llm)
        self.conservative_analyst = ConservativeAnalyst(llm_client=self.quick_llm)
        self.neutral_analyst = NeutralAnalyst(llm_client=self.quick_llm)
        self.risk_manager = RiskManager(
            llm_client=self.quick_llm,
            memory=self.memories.get("portfolio")
        )
        self.risk_coordinator = RiskDebateCoordinator(
            aggressive_analyst=self.aggressive_analyst,
            conservative_analyst=self.conservative_analyst,
            neutral_analyst=self.neutral_analyst,
            risk_manager=self.risk_manager,
            max_rounds=self.config.max_risk_rounds
        )

        # 初始化投资组合经理（deep_llm + adapter 用于防幻觉快照）
        self.portfolio_manager = PortfolioManager(
            llm_client=self.deep_llm,
            memory=self.memories.get("portfolio"),
            adapter=adapter
        )

        # 反思系统
        if self.config.enable_reflection:
            self.reflection = ReflectionSystem(self.deep_llm, self.memories)
        else:
            self.reflection = None

    def run(self, stock_code: str, stock_name: str = "") -> Dict[str, Any]:
        """
        执行完整分析流程

        Args:
            stock_code: 股票代码
            stock_name: 股票名称（可选）

        Returns:
            完整分析结果
        """
        logger.info(f"开始分析 {stock_code}...")

        # 初始化状态
        state = create_initial_state(stock_code, stock_name)
        state["analysis_date"] = datetime.now().strftime("%Y-%m-%d")

        try:
            # Step 1: 分析师团队分析
            logger.info("[1/5] 分析师团队分析...")
            analyst_results = self._run_analysts(state)
            state.update(analyst_results)

            # 获取股票名称
            if not state.get("stock_name"):
                # 分析师结果已转成 dict（不再是 AgentResult），
                # 原来的 metadata 回填分支永远进不去，这里直接查一次基础信息
                state["stock_name"] = self._resolve_stock_name(stock_code)

            # Step 2: 研究员辩论
            logger.info("[2/5] 研究员多空辩论...")
            debate_result = self._run_debate(state)
            state["debate_state"] = debate_result
            state["investment_plan"] = debate_result.get("investment_plan", "")

            # Step 3: 交易员决策
            logger.info("[3/5] 交易员制定计划...")
            trade_result = self.trader.execute(state)
            state["trade_decision"] = trade_result.content

            # Step 3.5: 计算量化风险指标（供风险辩论使用）
            self._attach_risk_metrics(state)

            # Step 4: 风险评估辩论
            logger.info("[4/5] 风险团队评估...")
            risk_result = self._run_risk_assessment(state)
            state["risk_state"] = risk_result

            # Step 5: 投资组合经理最终决策
            logger.info("[5/5] 投资组合经理最终决策...")
            final_result = self.portfolio_manager.execute(state)
            state["final_decision"] = final_result.content
            state["final_rating"] = final_result.metadata.get("rating", "持有")
            state["final_action"] = final_result.metadata.get("decision", "hold")
            state["confidence"] = final_result.confidence

        except Exception as e:
            logger.error(f"分析过程出错: {e}")
            import traceback
            traceback.print_exc()
            state["error"] = str(e)

        logger.info(f"分析完成: {stock_code}")
        return dict(state)

    def _resolve_stock_name(self, stock_code: str) -> str:
        """解析股票名称；查不到返回空串（报告会退回显示代码）。"""
        if not self.adapter:
            return ""
        try:
            info = self.adapter.get_stock_info(stock_code) or {}
            return str(info.get("name") or "")
        except Exception as e:
            logger.warning(f"获取股票名称失败: {e}")
            return ""

    def _run_analysts(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """执行分析师团队分析"""
        stock_code = state.get("stock_code")

        # 检查是否已有分析师报告（可能从外部传入）
        existing_reports = {
            "technical_report": state.get("technical_report"),
            "fundamental_report": state.get("fundamental_report"),
            "news_report": state.get("news_report"),
            "sentiment_report": state.get("sentiment_report"),
        }

        # 如果已有所有报告，直接返回
        if all(existing_reports.values()):
            logger.info("使用已提供的分析师报告")
            return existing_reports

        # 否则需要调用分析师团队
        if not self.analyst_team:
            logger.warning("未配置分析师团队，跳过分析师步骤")
            return existing_reports

        # 选择要执行的分析师
        selected = self.config.selected_analysts or _DEFAULT_ANALYSTS

        # 并行执行分析师（注意 analyze 的第二个位置参数是 stock_name，
        # 之前把 selected 传在这里，导致分析师选择失效、stock_name 变成列表）
        results = self.analyst_team.analyze(
            stock_code,
            stock_name=state.get("stock_name", ""),
            selected_analysts=selected,
            analysis_date=state.get("analysis_date"),
        )

        # 转换结果格式（键名映射与 streaming 的 started 事件共用一份）
        mapping = _ANALYST_STAGE_MAP

        output = {}
        for key, result in results.items():
            state_key = mapping.get(key, key)
            if isinstance(result, AgentResult):
                # facts 必须带下去：下游 9 个 agent 的 prompt 都靠它拿到确定性数值
                report = {
                    "content": result.content,
                    "facts": dict(result.metadata.get("facts") or {}),
                }
                for carried in _CARRIED_REPORT_KEYS:
                    if result.metadata.get(carried):
                        report[carried] = result.metadata[carried]
                output[state_key] = report
            else:
                output[state_key] = {"content": str(result)}

        return output

    def _run_debate(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """执行多空辩论"""
        result = self.debate_coordinator.run_debate(
            state,
            max_rounds=self.config.max_debate_rounds
        )

        return self._debate_state(result)

    def _debate_state(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """把 DebateCoordinator 的返回映射为 state["debate_state"]"""
        return {
            "bull_history": result.get("bull_history", []),
            "bear_history": result.get("bear_history", []),
            "history": result.get("debate_history", ""),
            "current_response": "",
            "judge_decision": result.get("investment_plan", ""),
            "round_count": result.get("rounds", 0),
            "decision": result.get("decision", "hold"),
            "confidence": result.get("confidence", 0.5),
            "investment_plan": result.get("investment_plan", "")
        }

    def _run_risk_assessment(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """执行风险评估辩论"""
        result = self.risk_coordinator.run_debate(
            state,
            max_rounds=self.config.max_risk_rounds
        )

        return self._risk_state(result)

    def _risk_state(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """把 RiskDebateCoordinator 的返回映射为 state["risk_state"]"""
        return {
            "aggressive_history": result.get("aggressive_history", []),
            "conservative_history": result.get("conservative_history", []),
            "neutral_history": result.get("neutral_history", []),
            "history": result.get("debate_history", ""),
            "latest_speaker": "",
            "current_responses": {},
            "judge_decision": result.get("final_decision", ""),
            "round_count": result.get("rounds", 0),
            "decision": result.get("rating", "持有"),
            "rating": result.get("rating", "持有"),
            "confidence": result.get("confidence", 0.5)
        }

    def _attach_risk_metrics(self, state: Dict[str, Any]) -> None:
        """计算量化风险指标并写入 state（供风险辩论使用）"""
        risk_metrics = self._calculate_risk_metrics(state)
        if risk_metrics:
            state["quantitative_risk_metrics"] = risk_metrics
            logger.info(f"量化风险指标: 波动率={risk_metrics.get('volatility', 0):.1%}, "
                       f"最大回撤={risk_metrics.get('max_drawdown', 0):.1%}")

    def _calculate_risk_metrics(self, state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        计算目标股票的量化风险指标

        从 DuckDB 获取历史日线数据，计算波动率、最大回撤、夏普比率等，
        供风险辩论团队作为数据支撑。

        Args:
            state: 分析状态（需包含 stock_code）

        Returns:
            风险指标字典，数据不可用时返回 None
        """
        if not self.adapter:
            return None

        stock_code = state.get("stock_code")
        if not stock_code:
            return None

        try:
            from datetime import timedelta

            end_date = self.adapter.get_latest_trading_date()
            start_date = end_date - timedelta(days=380)  # 约一年交易日

            # 获取股票历史数据
            stock_df = self.adapter.get_stock_daily(stock_code, start_date, end_date)
            if stock_df is None or stock_df.empty or len(stock_df) < 20:
                logger.warning(f"股票 {stock_code} 历史数据不足，跳过量化风险计算")
                return None

            # 计算日收益率
            closes = stock_df["close"]
            daily_returns = closes.pct_change().dropna()

            if len(daily_returns) < 10:
                return None

            # 核心指标
            volatility = float(daily_returns.std() * (252 ** 0.5))

            cummax = closes.cummax()
            drawdown = (closes - cummax) / cummax
            max_drawdown = float(drawdown.min())

            total_return = float((closes.iloc[-1] - closes.iloc[0]) / closes.iloc[0])
            n_days = len(daily_returns)
            annualized_return = float((1 + total_return) ** (252 / n_days) - 1)

            risk_free_rate = 0.03
            sharpe_ratio = (
                (annualized_return - risk_free_rate) / volatility
                if volatility > 0 else 0
            )

            # 近期波动率（近20日）
            recent_returns = daily_returns.tail(20)
            recent_volatility = float(recent_returns.std() * (252 ** 0.5))

            # ATR（如果数据中有 high/low）
            atr = None
            atr_pct = None
            if "high" in stock_df.columns and "low" in stock_df.columns:
                high = stock_df["high"]
                low = stock_df["low"]
                prev_close = closes.shift(1)
                tr = pd.concat([
                    high - low,
                    (high - prev_close).abs(),
                    (low - prev_close).abs()
                ], axis=1).max(axis=1)
                atr = float(tr.tail(14).mean())
                atr_pct = atr / float(closes.iloc[-1]) if closes.iloc[-1] > 0 else None

            metrics = {
                "volatility": volatility,
                "max_drawdown": max_drawdown,
                "annualized_return": annualized_return,
                "sharpe_ratio": sharpe_ratio,
                "recent_volatility": recent_volatility,
                "data_days": n_days,
            }

            if atr is not None:
                metrics["atr"] = atr
            if atr_pct is not None:
                metrics["atr_pct"] = atr_pct

            return metrics

        except Exception as e:
            logger.warning(f"量化风险指标计算失败: {e}")
            return None

    def reflect(self, result: Dict[str, Any], actual_return: float) -> Dict[str, str]:
        """
        反思学习

        Args:
            result: 分析结果
            actual_return: 实际收益率

        Returns:
            各角色的反思总结
        """
        if not self.reflection:
            logger.warning("反思系统未启用")
            return {}

        return self.reflection.batch_reflect(result, actual_return)

    def get_summary(self, result: Dict[str, Any]) -> str:
        """
        生成分析摘要

        Args:
            result: 分析结果

        Returns:
            格式化的摘要文本
        """
        lines = []
        lines.append("=" * 70)
        lines.append(f"[REPORT] {result.get('stock_name', '')}({result.get('stock_code')}) 多智能体分析报告")
        lines.append(f"[DATE] 分析日期: {result.get('analysis_date', '')}")
        lines.append("=" * 70)

        # 最终决策
        if result.get("final_decision"):
            lines.append("\n## [DECISION] 最终决策")
            lines.append(f"**评级**: {result.get('final_rating', '持有')}")
            lines.append(f"**建议**: {result.get('final_action', 'hold').upper()}")
            # 兜底路径拿不到置信度（None），此时显示「数据不足」而不是编造数字
            confidence = result.get("confidence")
            if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
                lines.append(f"**置信度**: {confidence:.2%}")
            else:
                lines.append("**置信度**: 数据不足")
            lines.append(f"\n{result['final_decision'][:800]}...")

        # 辩论摘要
        if result.get("debate_state"):
            lines.append("\n## [DEBATE] 多空辩论摘要")
            debate = result["debate_state"]
            lines.append(f"辩论轮数: {debate.get('round_count', 0)}")
            lines.append(f"决策: {debate.get('decision', 'hold').upper()}")
            if debate.get("investment_plan"):
                lines.append(f"\n投资计划:\n{debate['investment_plan'][:400]}...")

        # 风险评估摘要
        if result.get("risk_state"):
            lines.append("\n## [RISK] 风险评估")
            risk = result["risk_state"]
            lines.append(f"风险评级: {risk.get('rating', '持有')}")
            lines.append(f"评估轮数: {risk.get('round_count', 0)}")

        return "\n".join(lines)


def create_workflow(
    llm_client=None,
    config: WorkflowConfig = None,
    memory_dir: str = "./data/memory",
    adapter=None,
    search_tool=None,
    quick_llm=None,
    deep_llm=None
) -> AnalysisWorkflow:
    """
    创建分析工作流实例

    Args:
        llm_client: LLM客户端（向后兼容，若提供则 quick/deep 均使用此客户端）
        config: 工作流配置
        memory_dir: 记忆存储目录
        adapter: 数据适配器（用于分析师获取数据）
        search_tool: 搜索工具（用于新闻分析）
        quick_llm: 快速模型客户端（分析师、辩论者、交易员）
        deep_llm: 深度模型客户端（研究经理、投资组合经理）

    Returns:
        AnalysisWorkflow实例
    """
    return AnalysisWorkflow(
        llm_client=llm_client,
        config=config,
        memory_dir=memory_dir,
        adapter=adapter,
        search_tool=search_tool,
        quick_llm=quick_llm,
        deep_llm=deep_llm
    )