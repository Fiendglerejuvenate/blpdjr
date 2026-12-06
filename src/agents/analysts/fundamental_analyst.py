# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# src/agents/analysts/fundamental_analyst.py
"""
基本面分析师

职责：
1. 财务报表分析
2. 估值评估
3. 行业地位分析
4. 盈利能力评估
"""

from typing import Dict, Any, Optional
from datetime import datetime

from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.analyst_tools import (
    get_stock_data,
    get_fundamental_data,
    build_stock_context,
)
from src.agents.utils.facts import extract_fundamental_facts, render_facts
from src.utils.logger import get_logger

logger = get_logger(__name__)


class FundamentalAnalyst(BaseAgent):
    """
    基本面分析师

    负责从基本面角度分析股票，包括：
    - 估值水平（PE/PB）
    - 盈利能力
    - 成长性
    - 财务健康度
    """

    SYSTEM_PROMPT = """你是一位基本面分析师，专注于：

1. **财务分析**：
   - 资产负债表：资产结构、负债水平、流动性
   - 利润表：营收增长、利润率、费用结构
   - 现金流表：经营现金流、自由现金流

2. **估值评估**：
   - PE/PB绝对值和历史分位
   - 行业对比
   - 合理估值区间判断

3. **盈利能力**：
   - ROE/ROA趋势
   - 毛利率/净利率变化
   - 盈利质量分析

4. **成长性**：
   - 营收增长率
   - 利润增长率
   - 行业增长对比

请给出基本面综合评估和投资价值判断。

【数据边界】只分析下方数据中给出的指标。需要但未给出的指标（现金流、行业对比、
估值历史分位等）直接写"数据不足"，禁止用 PB/PE 等已有数值推算其他指标。

分析要点：
- 先评估估值水平是否合理
- 再分析盈利能力和成长性
- 判断财务健康程度
- 给出综合评价和投资建议"""

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def __init__(
        self,
        name: str,
        llm_client,
        adapter,
        memory=None
    ):
        """
        初始化基本面分析师

        Args:
            name: 智能体名称
            llm_client: LLM客户端
            adapter: 数据适配器
            memory: 记忆系统（可选）
        """
        super().__init__(name, llm_client, memory)
        self.adapter = adapter

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行基本面分析

        Args:
            state: 工作流状态，包含 stock_code 等信息

        Returns:
            AgentResult: 基本面分析结果
        """
        stock_code = state.get("stock_code", "")
        if not stock_code:
            return AgentResult(
                agent_name="FundamentalAnalyst",
                content="错误：未提供股票代码",
                confidence=0.0
            )

        try:
            # 1. 获取基本面数据
            fund_data = get_fundamental_data(
                adapter=self.adapter,
                code=stock_code,
                end_date=state.get("analysis_date")
            )

            if not fund_data.get("success"):
                return AgentResult(
                    agent_name="FundamentalAnalyst",
                    content=f"基本面数据获取失败: {fund_data.get('message', '未知错误')}",
                    confidence=0.0,
                    metadata={"stock_code": stock_code}
                )

            # 2. 获取股票历史数据（用于分析趋势）
            stock_data = get_stock_data(
                adapter=self.adapter,
                code=stock_code,
                end_date=state.get("analysis_date"),
                look_back_days=120
            )

            # 3. 确定性数值（程序计算，prompt 与 metadata 共用同一份）
            fact_data = extract_fundamental_facts(fund_data)

            # 4. 构建分析prompt
            prompt = self._build_analysis_prompt(fund_data, stock_data, fact_data)

            # 5. 获取历史经验
            past_lessons = ""
            if self.memory:
                situation = self._build_situation(fund_data)
                past_lessons = self.get_past_experiences(situation, n=2)

            if past_lessons:
                prompt += f"\n\n## 历史经验参考\n{past_lessons}"

            # 6. 调用LLM分析
            analysis_content = self.llm.chat_with_system(
                system_prompt=self.SYSTEM_PROMPT,
                user_message=prompt
            )

            # 7. 计算基本面评分
            score = self._calculate_score(fund_data, stock_data)

            # 8. 提取关键信号
            signals = self._extract_signals(fund_data)

            return AgentResult(
                agent_name="FundamentalAnalyst",
                content=analysis_content,
                confidence=score / 100,
                metadata={
                    "stock_code": stock_code,
                    "score": score,
                    "signals": signals,
                    "facts": fact_data,
                    "pe": fund_data.get("pe"),
                    "pb": fund_data.get("pb"),
                    "evaluation": fund_data.get("evaluation"),
                }
            )

        except Exception as e:
            logger.error(f"基本面分析执行失败: {e}")
            return AgentResult(
                agent_name="FundamentalAnalyst",
                content=f"基本面分析执行失败: {str(e)}",
                confidence=0.0,
                metadata={"stock_code": stock_code, "error": str(e)}
            )

    def _build_analysis_prompt(self, fund_data: Dict, stock_data: Dict, fact_data: Dict) -> str:
        """构建分析prompt

        PE/PB/ROE 等数值一律由 render_facts 输出（ROE 及报告期来自财务指标表），
        模型不再有"只有 PE/PB、却要分析 ROE 趋势"的诱因。
        """
        code = fund_data.get("code", "")
        name = fund_data.get("name", "")
        circ_share = fund_data.get("circ_share")

        prompt = f"""请分析以下股票的基本面：

## 股票信息
- 代码：{code}
- 名称：{name}
- 流通股本：{circ_share if circ_share else 'N/A'}

## 确定性指标数据（程序计算）
{render_facts(fact_data)}

"""

        # 如果有历史数据，添加价格趋势
        if stock_data.get("success") and stock_data.get("daily_data") is not None:
            daily_data = stock_data["daily_data"]
            if len(daily_data) > 1:
                first_price = daily_data.iloc[0]["close"]
                last_price = daily_data.iloc[-1]["close"]
                price_change = (last_price - first_price) / first_price * 100

                prompt += f"""## 价格趋势
- 分析期间：{stock_data.get('start_date')} 至 {stock_data.get('end_date')}
- 期间涨跌幅：{price_change:.2f}%
- 交易日数：{len(daily_data)}

"""

        prompt += """---

请给出：
1. **估值分析**：当前估值水平是否合理
2. **投资价值**：基于基本面的投资价值判断
3. **风险因素**：主要的基本面风险
4. **基本面评分**：0-100分（50为中性，越高越看好）
5. **投资建议**：基于基本面的投资建议

注意：如果PE/PB数据缺失，请说明数据限制，并基于其他可用信息进行分析。"""

        return prompt

    def _build_situation(self, fund_data: Dict) -> str:
        """构建情境描述"""
        parts = []

        pe = fund_data.get("pe")
        pb = fund_data.get("pb")
        evaluation = fund_data.get("evaluation", "")

        if pe:
            parts.append(f"PE: {pe:.2f}")
        if pb:
            parts.append(f"PB: {pb:.2f}")
        if evaluation:
            parts.append(f"估值: {evaluation}")

        return ", ".join(parts)

    def _calculate_score(self, fund_data: Dict, stock_data: Dict) -> float:
        """计算基本面评分"""
        score = 50  # 基础分

        pe = fund_data.get("pe")
        pb = fund_data.get("pb")

        # PE评估
        if pe:
            if pe < 15:
                score += 15
            elif pe < 25:
                score += 10
            elif pe < 35:
                score += 5
            elif pe > 50:
                score -= 10
            elif pe > 40:
                score -= 5

        # PB评估
        if pb:
            if pb < 1.5:
                score += 10
            elif pb < 3:
                score += 5
            elif pb > 6:
                score -= 10
            elif pb > 4:
                score -= 5

        # 估值评估
        evaluation = fund_data.get("evaluation", "")
        if evaluation == "低估":
            score += 10
        elif evaluation == "高估":
            score -= 10

        # 价格趋势（如果有）
        if stock_data.get("success") and stock_data.get("daily_data") is not None:
            daily_data = stock_data["daily_data"]
            if len(daily_data) > 20:
                first_price = daily_data.iloc[0]["close"]
                last_price = daily_data.iloc[-1]["close"]
                price_change = (last_price - first_price) / first_price * 100

                # 价格趋势对基本面的确认
                if price_change > 20:
                    score += 5
                elif price_change < -20:
                    score -= 5

        return max(0, min(100, score))

    def _extract_signals(self, fund_data: Dict) -> list:
        """提取关键信号"""
        signals = []

        pe = fund_data.get("pe")
        pb = fund_data.get("pb")
        evaluation = fund_data.get("evaluation", "")

        # PE信号
        if pe:
            if pe < 15:
                signals.append({"type": "低PE", "direction": "buy", "strength": "medium"})
            elif pe > 50:
                signals.append({"type": "高PE", "direction": "sell", "strength": "medium"})

        # PB信号
        if pb:
            if pb < 1.5:
                signals.append({"type": "低PB", "direction": "buy", "strength": "medium"})
            elif pb > 6:
                signals.append({"type": "高PB", "direction": "sell", "strength": "medium"})

        # 估值信号
        if evaluation == "低估":
            signals.append({"type": "估值低估", "direction": "buy", "strength": "strong"})
        elif evaluation == "高估":
            signals.append({"type": "估值高估", "direction": "sell", "strength": "strong"})
        elif evaluation == "合理偏低":
            signals.append({"type": "估值偏低", "direction": "buy", "strength": "weak"})
        elif evaluation == "合理偏高":
            signals.append({"type": "估值偏高", "direction": "sell", "strength": "weak"})

        return signals