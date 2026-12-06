# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# src/agents/analysts/technical_analyst.py
"""
技术分析师

职责：
1. 趋势分析（短/中/长期）
2. 技术指标解读（MA/MACD/KDJ/RSI/布林带）
3. K线形态识别
4. 关键价位判断
"""

from typing import Dict, Any, Optional
from datetime import datetime

from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.analyst_tools import (
    get_stock_data,
    get_technical_indicators,
    build_stock_context,
)
from src.agents.utils.facts import extract_technical_facts, render_facts
from src.utils.logger import get_logger

logger = get_logger(__name__)


class TechnicalAnalyst(BaseAgent):
    """
    技术分析师

    负责从技术面角度分析股票，包括：
    - 趋势方向与强度
    - 技术指标信号
    - K线形态
    - 支撑压力位
    """

    SYSTEM_PROMPT = """你是一位专业的技术分析师，精通以下领域：

1. **趋势分析**：
   - 均线系统：MA5/MA10/MA20/MA60 的排列状态
   - 趋势判断：上升趋势、下降趋势、横盘震荡
   - 趋势强度：量化评估0-100分

2. **技术指标**：
   - MACD：金叉/死叉、背离信号、零轴位置
   - KDJ：超买超卖、交叉信号
   - RSI：强弱程度、背离
   - 布林带：通道位置、开口方向

3. **K线形态**：
   - 单根形态：十字星、锤子线、流星线等
   - 组合形态：早晨之星、黄昏之星、吞没形态等

4. **关键价位**：
   - 支撑位：主要支撑、次要支撑
   - 压力位：主要压力、次要压力

请基于数据给出客观的技术分析，避免主观臆断。

【数值引用规则（必须遵守）】
- 所有指标数值必须**原样引用**下方数据中的数字，禁止自行计算、估算或改写。
- 信号名称以数据中的"MACD信号"字段为准（金叉/死叉/多头运行/空头运行/中性/数据不足），
  不要自行改称或推断穿越。
- 若某项数据为 NaN 或缺失，直接写"数据不足"，不要用推测值填充。

分析要点：
- 先判断趋势方向和强度
- 再分析关键指标信号
- 识别K线形态
- 给出支撑压力位
- 综合评分和操作建议"""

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
        初始化技术分析师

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
        执行技术分析

        Args:
            state: 工作流状态，包含 stock_code 等信息

        Returns:
            AgentResult: 技术分析结果
        """
        stock_code = state.get("stock_code", "")
        if not stock_code:
            return AgentResult(
                agent_name="TechnicalAnalyst",
                content="错误：未提供股票代码",
                confidence=0.0
            )

        try:
            # 1. 获取技术指标数据
            # look_back_days 是自然日：原值 60 天只有约 41 根K线，
            # 导致 MA60 为 NaN、MACD 的 EMA 未收敛（实测 DIF 偏差 5 个点以上）。
            # 250 自然日 ≈ 170 根K线，与趋势策略的回溯窗口一致。
            tech_data = get_technical_indicators(
                adapter=self.adapter,
                code=stock_code,
                end_date=state.get("analysis_date"),
                look_back_days=250
            )

            if not tech_data.get("success"):
                return AgentResult(
                    agent_name="TechnicalAnalyst",
                    content=f"技术数据获取失败: {tech_data.get('message', '未知错误')}",
                    confidence=0.0,
                    metadata={"stock_code": stock_code}
                )

            # 2. 获取K线形态
            patterns = self._analyze_patterns(stock_code, state.get("analysis_date"))

            # 3. 确定性数值（程序计算，prompt 与 metadata 共用同一份）
            fact_data = extract_technical_facts(tech_data)

            # 4. 构建分析prompt
            prompt = self._build_analysis_prompt(tech_data, patterns, fact_data)

            # 5. 获取历史经验
            past_lessons = ""
            if self.memory:
                situation = self._build_situation(tech_data)
                past_lessons = self.get_past_experiences(situation, n=2)

            # 6. 调用LLM分析
            if past_lessons:
                prompt += f"\n\n## 历史经验参考\n{past_lessons}"

            analysis_content = self.llm.chat_with_system(
                system_prompt=self.SYSTEM_PROMPT,
                user_message=prompt
            )

            # 7. 计算技术评分
            score = self._calculate_score(tech_data, patterns)

            # 8. 提取关键信号
            signals = self._extract_signals(tech_data, patterns)

            return AgentResult(
                agent_name="TechnicalAnalyst",
                content=analysis_content,
                confidence=score / 100,
                metadata={
                    "stock_code": stock_code,
                    "score": score,
                    "signals": signals,
                    "facts": fact_data,
                    "trend": tech_data.get("trend", {}),
                    "levels": tech_data.get("levels", {}),
                }
            )

        except Exception as e:
            logger.error(f"技术分析执行失败: {e}")
            return AgentResult(
                agent_name="TechnicalAnalyst",
                content=f"技术分析执行失败: {str(e)}",
                confidence=0.0,
                metadata={"stock_code": stock_code, "error": str(e)}
            )

    def _analyze_patterns(self, code: str, end_date: Optional[str] = None) -> Dict[str, Any]:
        """分析K线形态"""
        try:
            from src.analysis.patterns import PatternRecognizer
            from datetime import datetime, timedelta

            if end_date is None:
                end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

            daily_data = self.adapter.get_stock_daily(code, start_date, end_date)

            if daily_data.empty or len(daily_data) < 3:
                return {"patterns": [], "summary": "数据不足"}

            patterns = PatternRecognizer.recognize_all(daily_data)
            summary = PatternRecognizer.get_pattern_summary(patterns)

            return {
                "patterns": patterns,
                "summary": summary.get("summary", ""),
                "trend_bias": summary.get("trend_bias", "中性"),
                "bullish_count": summary.get("bullish_count", 0),
                "bearish_count": summary.get("bearish_count", 0),
            }

        except Exception as e:
            logger.warning(f"K线形态分析失败: {e}")
            return {"patterns": [], "summary": f"形态分析失败: {str(e)}"}

    def _build_analysis_prompt(
        self,
        tech_data: Dict,
        patterns: Dict,
        fact_data: Dict
    ) -> str:
        """构建分析prompt

        指标数值一律通过 render_facts 输出，与写入 metadata 的 facts 逐字一致；
        不再手写指标段落（手写版本容易与 facts 口径漂移）。
        """
        code = tech_data.get("code", "")
        name = tech_data.get("name", "")
        trend = tech_data.get("trend", {})

        return f"""请分析以下股票的技术面：

## 股票信息
- 代码：{code}
- 名称：{name}

## 确定性指标数据（程序计算）
{render_facts(fact_data)}

## 趋势描述
{trend.get('description', '数据不足')}

## K线形态
{patterns.get('summary', '未识别到明显K线形态')}
- 看涨形态：{patterns.get('bullish_count', 0)}个
- 看跌形态：{patterns.get('bearish_count', 0)}个
- 形态偏向：{patterns.get('trend_bias', '中性')}

---

请给出：
1. **趋势判断**：综合判断当前趋势方向和强度
2. **指标解读**：关键指标的含义和信号
3. **形态分析**：K线形态的解读
4. **关键价位**：重要支撑压力位
5. **技术评分**：0-100分（50为中性，越高越看涨）
6. **操作建议**：基于技术面的具体建议"""

    def _build_situation(self, tech_data: Dict) -> str:
        """构建情境描述（用于记忆检索）"""
        trend = tech_data.get("trend", {})
        indicators = tech_data.get("indicators", {})

        parts = []

        # 趋势
        parts.append(f"趋势: 短期{trend.get('short', 'unknown')}, 中期{trend.get('medium', 'unknown')}")

        # MACD信号
        if "macd" in indicators:
            parts.append(f"MACD: {indicators['macd'].get('signal', '')}")

        # KDJ状态
        if "kdj" in indicators:
            parts.append(f"KDJ: {indicators['kdj'].get('status', '')}")

        # RSI状态
        if "rsi" in indicators:
            parts.append(f"RSI: {indicators['rsi'].get('status', '')}")

        return ", ".join(parts)

    def _calculate_score(self, tech_data: Dict, patterns: Dict) -> float:
        """计算技术评分"""
        score = 50  # 基础分

        # 趋势得分
        trend = tech_data.get("trend", {})
        strength = trend.get("strength", 50)
        score = strength  # 直接使用趋势强度

        # MACD信号
        macd = tech_data.get("indicators", {}).get("macd", {})
        macd_signal = macd.get("signal", "")
        if macd_signal == "金叉":
            score += 5
        elif macd_signal == "死叉":
            score -= 5

        # KDJ状态
        kdj = tech_data.get("indicators", {}).get("kdj", {})
        kdj_status = kdj.get("status", "")
        if kdj_status == "超买":
            score -= 3
        elif kdj_status == "超卖":
            score += 3

        # RSI状态
        rsi = tech_data.get("indicators", {}).get("rsi", {})
        rsi_status = rsi.get("status", "")
        if rsi_status == "超买":
            score -= 3
        elif rsi_status == "超卖":
            score += 3

        # K线形态
        bullish_count = patterns.get("bullish_count", 0)
        bearish_count = patterns.get("bearish_count", 0)
        score += bullish_count * 2
        score -= bearish_count * 2

        return max(0, min(100, score))

    def _extract_signals(self, tech_data: Dict, patterns: Dict) -> list:
        """提取关键信号"""
        signals = []

        # 趋势信号
        trend = tech_data.get("trend", {})
        if trend.get("strength", 50) >= 70:
            signals.append({"type": "强势趋势", "direction": "buy", "strength": "strong"})
        elif trend.get("strength", 50) <= 30:
            signals.append({"type": "弱势趋势", "direction": "sell", "strength": "strong"})

        # MACD信号
        macd = tech_data.get("indicators", {}).get("macd", {})
        macd_signal = macd.get("signal", "")
        if macd_signal == "金叉":
            signals.append({"type": "MACD金叉", "direction": "buy", "strength": "medium"})
        elif macd_signal == "死叉":
            signals.append({"type": "MACD死叉", "direction": "sell", "strength": "medium"})

        # KDJ信号
        kdj = tech_data.get("indicators", {}).get("kdj", {})
        kdj_status = kdj.get("status", "")
        if kdj_status == "超卖":
            signals.append({"type": "KDJ超卖", "direction": "buy", "strength": "weak"})
        elif kdj_status == "超买":
            signals.append({"type": "KDJ超买", "direction": "sell", "strength": "weak"})

        # RSI信号
        rsi = tech_data.get("indicators", {}).get("rsi", {})
        rsi_status = rsi.get("status", "")
        if rsi_status == "超卖":
            signals.append({"type": "RSI超卖", "direction": "buy", "strength": "weak"})
        elif rsi_status == "超买":
            signals.append({"type": "RSI超买", "direction": "sell", "strength": "weak"})

        # K线形态信号
        trend_bias = patterns.get("trend_bias", "中性")
        if "看涨" in trend_bias:
            signals.append({"type": "K线形态看涨", "direction": "buy", "strength": "medium"})
        elif "看跌" in trend_bias:
            signals.append({"type": "K线形态看跌", "direction": "sell", "strength": "medium"})

        return signals