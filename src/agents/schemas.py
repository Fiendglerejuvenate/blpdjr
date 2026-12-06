"""
结构化输出 Pydantic Schemas（参考 TradingAgents agents/schemas.py）

为决策类 agent（ResearchManager、Trader、PortfolioManager）定义结构化输出，
确保 LLM 输出可解析、格式一致。每个 schema 附带 render 函数，将 Pydantic
实例转回 Markdown 文本，供下游消费者（报告、记忆、CLI 显示）使用。

设计原则：
- Field description 同时作为 LLM 的输出指令
- Optional float 字段带 nullish 字符串修复（"N/A" → None）
- render 函数保持与原有自由文本格式兼容
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


# LLM 有时会在 optional numeric 字段中写入占位字符串而非省略。
# 将这些值强制转为 None，避免 validation error。
_NULLISH_FLOAT = {"", "none", "n/a", "na", "null", "nil", "-", "tbd", "unknown", "暂无", "无"}


def _coerce_optional_float(value):
    """将 nullish 字符串转为 None"""
    if isinstance(value, str) and value.strip().lower() in _NULLISH_FLOAT:
        return None
    return value


# ---------------------------------------------------------------------------
# 评级枚举
# ---------------------------------------------------------------------------


class PortfolioRating(str, Enum):
    """七档评级体系（A股适配）"""

    STRONG_BUY = "强烈买入"
    BUY = "买入"
    OVERWEIGHT = "增持"
    HOLD = "持有"
    UNDERWEIGHT = "减持"
    SELL = "卖出"
    STRONG_SELL = "强烈卖出"


class TraderAction(str, Enum):
    """交易方向（三档）"""

    BUY = "买入"
    HOLD = "持有"
    SELL = "卖出"


class ResearchRecommendation(str, Enum):
    """研究建议（三档）"""

    BUY = "买入"
    HOLD = "持有"
    SELL = "卖出"


# ---------------------------------------------------------------------------
# Research Manager
# ---------------------------------------------------------------------------


class ResearchPlan(BaseModel):
    """研究经理的结构化投资计划

     handed off to Trader：recommendation 确定方向，rationale 总结辩论要点，
    strategic_actions 给出可执行指令。
    """

    recommendation: ResearchRecommendation = Field(
        description=(
            "投资建议。必须是 买入/持有/卖出 之一。"
            "不要因为双方都有道理就默认选择持有，"
            "要基于辩论中最有说服力的论点做出明确决策。"
        ),
    )
    rationale: str = Field(
        description=(
            "总结多空双方辩论的关键论点，说明哪方论据更有说服力，"
            "以及为什么做出上述建议。2-4句话。"
        ),
    )
    strategic_actions: str = Field(
        description=(
            "给交易员的具体执行策略，包括仓位建议、入场条件、"
            "需要关注的关键价位和风险点。"
        ),
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="对建议的信心程度，0-1之间。",
    )


def render_research_plan(plan: ResearchPlan) -> str:
    """渲染 ResearchPlan 为 Markdown"""
    return "\n".join([
        f"**投资建议**: {plan.recommendation.value}",
        "",
        f"**决策理由**: {plan.rationale}",
        "",
        f"**执行策略**: {plan.strategic_actions}",
        "",
        f"**置信度**: {plan.confidence:.2f}",
    ])


# ---------------------------------------------------------------------------
# Trader
# ---------------------------------------------------------------------------


class TraderProposal(BaseModel):
    """交易员的结构化交易提案

    将研究经理的投资计划转化为具体交易：方向、理由、价位、仓位。
    """

    action: TraderAction = Field(
        description="交易方向。必须是 买入/持有/卖出 之一。",
    )
    reasoning: str = Field(
        description=(
            "基于分析师报告和研究计划的决策理由。2-4句话，"
            "必须引用具体的数据或信号作为支撑。"
        ),
    )
    entry_price: Optional[float] = Field(
        default=None,
        description="建议入场价格（元）。如果不确定可以留空。",
    )
    stop_loss: Optional[float] = Field(
        default=None,
        description="止损价格（元）。",
    )
    take_profit: Optional[float] = Field(
        default=None,
        description="止盈价格（元）。",
    )
    position_pct: Optional[str] = Field(
        default=None,
        description="建议仓位比例，如 '20-30%'。",
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="对交易决策的信心程度，0-1之间。",
    )

    @field_validator("entry_price", "stop_loss", "take_profit", mode="before")
    @classmethod
    def _nullish_float_to_none(cls, v):
        return _coerce_optional_float(v)


def render_trader_proposal(proposal: TraderProposal) -> str:
    """渲染 TraderProposal 为 Markdown"""
    parts = [
        f"**交易方向**: {proposal.action.value}",
        "",
        f"**决策理由**: {proposal.reasoning}",
    ]
    if proposal.entry_price is not None:
        parts.extend(["", f"**入场价格**: {proposal.entry_price:.2f}"])
    if proposal.stop_loss is not None:
        parts.extend(["", f"**止损价格**: {proposal.stop_loss:.2f}"])
    if proposal.take_profit is not None:
        parts.extend(["", f"**止盈价格**: {proposal.take_profit:.2f}"])
    if proposal.position_pct:
        parts.extend(["", f"**建议仓位**: {proposal.position_pct}"])
    parts.extend([
        "",
        f"**置信度**: {proposal.confidence:.2f}",
    ])
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Portfolio Manager
# ---------------------------------------------------------------------------


class PortfolioDecision(BaseModel):
    """投资组合经理的结构化最终决策

    综合所有分析和风险评估，做出最终投资决策。
    """

    rating: PortfolioRating = Field(
        description=(
            "最终投资评级。必须是以下之一：强烈买入/买入/增持/持有/减持/卖出/强烈卖出。"
            "基于分析师辩论、交易员建议和风险评估综合判断。"
        ),
    )
    executive_summary: str = Field(
        description=(
            "简明的执行摘要，涵盖入场策略、仓位建议、关键风险位、"
            "时间周期。2-4句话。"
        ),
    )
    investment_thesis: str = Field(
        description=(
            "详细的投资论点，引用分析师辩论和风险评估中的具体证据。"
            "如果 prompt 中有历史经验教训，需要说明如何吸取。"
        ),
    )
    position_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="建议仓位百分比（0-100）。",
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="对最终决策的信心程度，0-1之间。",
    )
    price_target: Optional[float] = Field(
        default=None,
        description="目标价格（元），可选。",
    )
    time_horizon: Optional[str] = Field(
        default=None,
        description="建议持有周期，如 '1-3个月'。",
    )

    @field_validator("price_target", mode="before")
    @classmethod
    def _nullish_float_to_none(cls, v):
        return _coerce_optional_float(v)


def render_pm_decision(decision: PortfolioDecision) -> str:
    """渲染 PortfolioDecision 为 Markdown（保持与原有格式兼容）"""
    parts = [
        f"**评级**: {decision.rating.value}",
        "",
        f"**执行摘要**: {decision.executive_summary}",
        "",
        f"**投资论点**: {decision.investment_thesis}",
        "",
        f"**建议仓位**: {decision.position_pct:.0f}%",
        f"**置信度**: {decision.confidence:.2f}",
    ]
    if decision.price_target is not None:
        parts.extend(["", f"**目标价格**: {decision.price_target:.2f}"])
    if decision.time_horizon:
        parts.extend(["", f"**持有周期**: {decision.time_horizon}"])
    return "\n".join(parts)
