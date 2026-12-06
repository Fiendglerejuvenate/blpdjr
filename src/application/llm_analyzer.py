# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
LLM增强股票分析器

整合技术分析、基本面分析与LLM能力，提供智能化的股票分析
"""

from typing import Dict, Any, Optional, List
from datetime import date, datetime
import json

from src.analysis.context import AnalysisContext
from src.analysis.stock import StockAnalyzer
from src.analysis.indicators import TechnicalIndicators
from src.llm.base import BaseLLMClient
from src.llm.prompt_manager import PromptManager
from src.utils.logger import get_logger

logger = get_logger(__name__)


class LLMStockAnalyzer:
    """
    LLM增强的股票分析器

    功能：
    1. 执行完整的技术分析
    2. 整合分析结果为上下文
    3. 调用LLM进行智能解读
    4. 生成投资建议
    """

    # 系统提示词
    SYSTEM_PROMPT = """你是一位专业的A股投资顾问，具有以下能力：
1. 精通技术分析：均线、MACD、KDJ、RSI、布林带等指标
2. 熟悉K线形态：能识别并解读各类经典K线形态
3. 擅长量价分析：能分析成交量与价格的关系，判断资金流向
4. 了解基本面分析：PE、PB、ROE等财务指标评估

你的分析原则：
- 客观中立：基于数据说话，不做主观臆断
- 风险意识：始终提示投资风险
- 专业严谨：使用专业术语但解释清晰
- 实用导向：给出具体可操作的建议

请用中文回答，条理清晰，重点突出。

重要声明：
- 技术指标数值可能因计算周期、平滑方式不同而与交易软件存在差异
- 概率评估基于历史数据统计，仅供参考，不构成预测
- 请以实时交易软件数据为准，本报告仅作决策参考

请用中文回答，条理清晰，重点突出。"""

    # 分析Prompt模板
    ANALYSIS_TEMPLATE = """## 数据说明
- 数据来源：CSMAR 数据库
- 最新数据日期：{date}
- 技术指标计算周期：MA(N 日)、RSI(14 日)、KDJ(9,3,3)
[WARNING] 注意：实际交易时请以交易软件实时数据为准

## 股票概况
- 代码：{code}
- 名称：{name}
- 当前价格：{price}元

## 技术面分析

### 趋势判断
- 短期趋势：{short_trend}
- 中期趋势：{medium_trend}
- 长期趋势：{long_trend}
- 趋势强度：{trend_strength}分
- 趋势描述：{trend_description}

### 技术指标
- 均线系统：MA5={ma5}, MA10={ma10}, MA20={ma20}, MA60={ma60}
- MACD：DIF={dif}, DEA={dea}, MACD柱={macd}
- KDJ：K={k}, D={d}, J={j}
- RSI：{rsi}
- 布林带：上轨={upper}, 中轨={mid}, 下轨={lower}

### K线形态分析
- 识别形态数：{pattern_count}个（看涨{bullish_count}个，看跌{bearish_count}个）
- 趋势偏向：{pattern_trend_bias}
- 形态总结：{pattern_summary}

### 量价分析
- 成交量趋势：{volume_trend}
- 量比：{volume_ma_ratio}
- OBV趋势：{obv_trend}
- VWAP：{vwap}（价格在VWAP{vwap_position}）
- 量价关系：{vp_relation}
- 资金流向：{money_flow_status}（比率{money_ratio}，MFI={mfi}）
- 换手率：{turnover_rate}

## 基本面分析
- PE：{pe}
- PB：{pb}
- 估值评估：{valuation}

## 综合评分
| 维度 | 评分 |
|------|------|
| 技术面 | {tech_score}分 |
| 基本面 | {fund_score}分 |
| K线形态 | {pattern_score}分 |
| 量价关系 | {vp_score}分 |
| **综合** | **{overall_score}分** |
| 评级 | {rating} |

---

请基于以上数据进行综合分析，输出以下内容：

### 一、技术面深度解读
[分析趋势、指标、形态、量价的综合表现，指出关键信号和可能的转折点]

### 二、多空博弈分析
[分析当前多空力量对比，判断市场情绪和资金态度]

### 三、关键价位分析
[指出重要支撑位和压力位，以及突破条件]

### 四、风险评估
[指出当前主要风险点，给出风险等级]

### 五、投资建议
[给出明确的操作建议：仓位、买入时机、止损止盈位]"""

    # 快速分析模板
    QUICK_TEMPLATE = """## {name}({code}) 快速诊断

**价格**: {price}元 | **涨跌**: {change_pct}%
**趋势**: {trend_description}（{trend_strength}分）
**评分**: {overall_score}分（{rating}）

**关键数据**:
- 均线: MA5={ma5}, MA20={ma20}
- MACD: DIF={dif}, DEA={dea}
- 量价: {vp_relation}
- 资金: {money_flow_status}

**估值**: PE={pe}, PB={pb}（{valuation}）

---

请用3-5句话给出：
1. 当前技术状态判断
2. 主要风险点
3. 操作建议（买入/持有/卖出）"""

    # 深度分析模板
    DEEP_TEMPLATE = """## {name}({code}) 深度分析报告

### 基本信息
- 股票代码：{code}
- 股票名称：{name}
- 分析日期：{date}
- 当前价格：{price}元
- 涨跌幅：{change_pct}%

---

## 第一部分：技术面全景分析

### 1.1 趋势研判
| 周期 | 趋势方向 | 分析依据 |
|------|----------|----------|
| 短期(5日) | {short_trend} | MA5={ma5}, 价格相对位置 |
| 中期(20日) | {medium_trend} | MA20={ma20}, 均线形态 |
| 长期(60日) | {long_trend} | MA60={ma60}, 大趋势判断 |

**趋势强度**: {trend_strength}分/100分
**趋势描述**: {trend_description}

### 1.2 均线系统深度分析
- MA5={ma5}元（5日均价）
- MA10={ma10}元（10日均价）
- MA20={ma20}元（20日均价，月线）
- MA60={ma60}元（60日均价，季线）

均线排列状态：{ma_alignment_desc}
均线金叉/死叉预警：{macd_status_desc}

### 1.3 MACD指标深度解读
- DIF（快线）：{dif}
- DEA（慢线）：{dea}
- MACD柱：{macd}
- 零轴位置：{macd_status_desc}

### 1.4 KDJ与RSI超买超卖分析
- KDJ指标：K={k}, D={d}, J={j}
- RSI指标：{rsi}
- 超买超卖判断：[需分析]

### 1.5 布林带通道分析
- 上轨：{upper}元
- 中轨：{mid}元
- 下轨：{lower}元
- 布林带状态：{boll_status_desc}
- 价格位置：当前价格在布林带中的位置及含义

### 1.6 K线形态识别
- 识别形态总数：{pattern_count}个
- 看涨形态：{bullish_count}个
- 看跌形态：{bearish_count}个
- 形态趋势偏向：{pattern_trend_bias}
- 形态详情：{pattern_summary}

---

## 第二部分：量价关系深度分析

### 2.1 成交量分析
- 成交量趋势：{volume_trend}
- 量比：{volume_ma_ratio}（当日成交量/均量）
- 换手率：{turnover_rate}

### 2.2 量价配合度
- 当前量价关系：{vp_relation}
- OBV趋势：{obv_trend}
- VWAP分析：当前VWAP={vwap}元，价格位于VWAP{vwap_position}

### 2.3 资金流向分析
- 资金流向状态：{money_flow_status}
- 资金流量比率：{money_ratio}
- MFI资金流量指标：{mfi}
- 主力资金态度判断：[需分析]

---

## 第三部分：基本面分析

### 3.1 估值分析
- PE（市盈率）：{pe}
- PB（市净率）：{pb}
- 估值评估：{valuation}

### 3.2 估值历史对比
- 当前PE处于历史分位：[需分析]
- 当前PB处于历史分位：[需分析]

---

## 第四部分：综合评分

| 分析维度 | 评分 | 权重 | 加权分 |
|----------|------|------|--------|
| 技术面 | {tech_score}分 | 35% | - |
| 基本面 | {fund_score}分 | 25% | - |
| K线形态 | {pattern_score}分 | 20% | - |
| 量价关系 | {vp_score}分 | 20% | - |
| **综合评分** | **{overall_score}分** | - | - |
| **评级** | **{rating}** | - | - |

---

## 深度分析要求

请基于以上完整数据，进行深度分析并输出以下内容：

### 一、技术面深度解读（约500字）
1. 趋势全景分析：从短中长期三个维度综合判断，指出当前所处阶段
2. 关键指标解读：MACD、KDJ、RSI、布林带的综合解读，找出共振信号
3. 均线系统分析：均线多头/空头排列的意义，支撑压力位判断
4. 技术形态解读：K线形态的技术含义及可靠性评估

### 二、量价关系深度分析（约300字）
1. 量价配合度评估：价涨量增/价涨量缩等模式的意义
2. OBV与价格关系：是否存在背离，资金真实态度
3. VWAP位置分析：机构成本区域判断
4. 资金流向判断：主力资金动向及意图

### 三、多空博弈深度分析（约400字）
1. 多头力量：支撑因素、利好信号
2. 空头力量：压制因素、风险信号
3. 多空力量对比：量化判断谁占优
4. 市场情绪判断：贪婪/恐惧程度

### 四、关键价位与情景推演（约400字）
1. 关键支撑位分析（列出3个价位及可靠性）
2. 关键压力位分析（列出3个价位及强度）
3. 情景推演：
   - 乐观情景：突破条件、目标价位、时间预估
   - 基准情景：震荡区间、关键转折点
   - 悲观情景：跌破风险、支撑测试、止损建议

### 五、风险评估矩阵（约300字）
列出5个主要风险点，按严重程度排序：
| 风险点 | 触发条件 | 影响程度 | 应对策略 |
|--------|----------|----------|----------|
| 1. | | | |
| 2. | | | |
| ... | | | |

### 六、投资决策建议（约300字）
1. 操作方向：强烈买入/买入/持有观望/减仓/卖出
2. 建议仓位：具体百分比
3. 建仓策略：
   - 首次建仓价位、仓位
   - 加仓条件、价位、仓位
   - 追涨条件（如适用）
4. 止损止盈：
   - 止损价位及触发条件
   - 止盈策略（分批止盈建议）
5. 持有周期建议：短线/中线/长线
6. 关键观察指标：未来需要重点关注的3-5个指标"""

    # 投资建议模板
    ADVICE_TEMPLATE = """基于以下分析结果，请给出具体的投资建议：

{analysis_data}

请输出：
### 投资建议

**操作方向**: [强烈买入/买入/持有/减仓/卖出]

**建议仓位**: [0-100%]

**建仓时机**:
- 理想买入价位：____元
- 分批建仓策略：____

**止损止盈**:
- 止损位：____元（约__%）
- 止盈位：____元（约__%）

**持有周期**: [短线(1-5天)/中线(1-3月)/长线(6月+)]

**风险提示**: ____"""

    def __init__(
        self,
        llm_client: BaseLLMClient,
        adapter: Optional[Any] = None
    ):
        """
        初始化LLM股票分析器

        Args:
            llm_client: LLM客户端
            adapter: 数据适配器
        """
        self.llm = llm_client
        self.adapter = adapter
        self.stock_analyzer = StockAnalyzer()
        self.prompt_manager = PromptManager()

    def analyze(
        self,
        code: str,
        daily_data: Optional[Any] = None,
        stock_info: Optional[Dict] = None,
        financial_data: Optional[Dict] = None,
        analysis_depth: str = "standard",
        style: str = "professional",
        news_info: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        执行LLM增强分析

        Args:
            code: 股票代码
            daily_data: 日K数据（可选，不提供则从adapter获取）
            stock_info: 股票信息
            financial_data: 财务数据
            analysis_depth: 分析深度 (quick/standard/deep)
            style: 分析风格 (professional/simple/education)
            news_info: 新闻信息（包含最新资讯）

        Returns:
            分析结果字典
        """
        logger.info(f"开始LLM增强分析: {code}, 深度={analysis_depth}")

        # 1. 获取数据
        if daily_data is None and self.adapter:
            data = self.adapter.get_data_for_stock_analyzer(code)
            daily_data = data["daily_data"]
            stock_info = data["stock_info"]
            financial_data = data["financial_data"]

        if daily_data is None or daily_data.empty:
            raise ValueError(f"无法获取股票 {code} 的数据")

        # 2. 执行基础分析
        base_result = self.stock_analyzer.analyze(
            code=code,
            daily_data=daily_data,
            stock_info=stock_info,
            financial_data=financial_data
        )

        # 3. 构建分析上下文
        context = self._build_context(base_result)

        # 4. 调用LLM进行分析（传入新闻信息）
        interpretation = self._get_llm_interpretation(
            context,
            depth=analysis_depth,
            style=style,
            news_info=news_info
        )

        # 5. 获取投资建议
        advice = self._get_investment_advice(context, news_info)

        # 6. 返回完整结果
        result = {
            "code": code,
            "name": context.name,
            "analysis_date": context.analysis_date,
            "context": context,
            "base_analysis": base_result,
            "interpretation": interpretation,
            "advice": advice,
            "depth": analysis_depth,
            "style": style,
            "news_info": news_info,
        }

        logger.info(f"LLM增强分析完成: {code}")
        return result

    def _build_context(self, base_result: Dict) -> AnalysisContext:
        """构建分析上下文"""
        context = AnalysisContext(
            code=base_result.get("code", ""),
            name=base_result.get("name", "")
        )

        context.set_technical(base_result.get("technical", {}))
        context.set_patterns(base_result.get("patterns", {}))
        context.set_volume_price(base_result.get("volume_price", {}))
        context.set_enhanced_trend(base_result.get("enhanced_trend", {}))
        context.set_fundamental(base_result.get("fundamental", {}))
        context.set_scores(base_result.get("score", {}))

        return context

    def _get_llm_interpretation(
        self,
        context: AnalysisContext,
        depth: str = "standard",
        style: str = "professional",
        news_info: Optional[Dict] = None
    ) -> str:
        """
        获取LLM解读

        Args:
            context: 分析上下文
            depth: 分析深度
            style: 分析风格
            news_info: 新闻信息

        Returns:
            LLM解读文本
        """
        # 选择模板
        if depth == "quick":
            template = self.QUICK_TEMPLATE
        elif depth == "deep":
            template = self.DEEP_TEMPLATE
        else:
            template = self.ANALYSIS_TEMPLATE

        # 准备数据
        prompt_data = context.to_prompt_data()

        # 渲染Prompt
        try:
            user_prompt = template.format(**prompt_data)
        except KeyError as e:
            logger.warning(f"Prompt模板变量缺失: {e}")
            # 使用默认值填充缺失变量
            for key in self._extract_template_vars(template):
                if key not in prompt_data:
                    prompt_data[key] = "N/A"
            user_prompt = template.format(**prompt_data)

        # 添加新闻信息到 prompt
        if news_info and news_info.get("success") and news_info.get("results"):
            news_section = self._format_news_for_prompt(news_info)
            user_prompt += f"\n\n---\n## 最新资讯（请结合以下新闻进行分析）\n{news_section}"

        # 根据风格调整系统提示
        system_prompt = self._get_system_prompt(style)

        # 如果有新闻，更新系统提示
        if news_info and news_info.get("success") and news_info.get("results"):
            system_prompt += "\n\n请结合最新资讯进行综合分析，判断新闻对股价的潜在影响。"

        # 调用LLM
        try:
            response = self.llm.chat_with_system(
                system_prompt=system_prompt,
                user_message=user_prompt
            )
            return response
        except Exception as e:
            logger.error(f"LLM调用失败: {type(e).__name__}: {e}")
            return (
                "> 【LLM 解读不可用】\n"
                "> 上方技术面/基本面/量价等量化结论均由本地引擎计算得出，不受影响。\n"
                f"> 失败原因：{type(e).__name__}\n"
            )

    def _format_news_for_prompt(self, news_info: Dict) -> str:
        """格式化新闻信息用于 prompt"""
        results = news_info.get("results", [])
        if not results:
            return ""

        lines = []
        for i, r in enumerate(results[:3], 1):
            title = r.get("title", "无标题")
            content = r.get("content", "")[:200]
            lines.append(f"{i}. **{title}**")
            lines.append(f"   {content}...")
            lines.append("")

        return "\n".join(lines)

    def _get_investment_advice(self, context: AnalysisContext, news_info: Optional[Dict] = None) -> str:
        """获取投资建议"""
        analysis_data = context.to_detailed_text()

        user_prompt = self.ADVICE_TEMPLATE.format(analysis_data=analysis_data)

        # 添加新闻到投资建议
        if news_info and news_info.get("success") and news_info.get("results"):
            news_section = self._format_news_for_prompt(news_info)
            user_prompt += f"\n\n## 最新市场动态\n{news_section}请结合新闻给出更精准的操作建议。"

        try:
            response = self.llm.chat_with_system(
                system_prompt=self.SYSTEM_PROMPT,
                user_message=user_prompt
            )
            return response
        except Exception as e:
            logger.error(f"LLM调用失败: {type(e).__name__}: {e}")
            return "> 【投资建议生成需 LLM，当前不可用】请参考上方的量化评分与技术面结论。"

    def _get_system_prompt(self, style: str) -> str:
        """根据风格获取系统提示"""
        base_prompt = self.SYSTEM_PROMPT

        style_additions = {
            "professional": "\n\n请使用专业的金融术语，给出详细深入的分析。",
            "simple": "\n\n请使用通俗易懂的语言，重点给出结论和操作建议，避免过多专业术语。",
            "education": "\n\n请在分析过程中解释相关概念，帮助投资者理解技术分析逻辑。"
        }

        return base_prompt + style_additions.get(style, "")

    def _extract_template_vars(self, template: str) -> List[str]:
        """提取模板变量名"""
        import re
        return re.findall(r'\{(\w+)\}', template)

    def quick_analyze(self, code: str) -> Dict[str, Any]:
        """快速分析（简化版）"""
        return self.analyze(code, analysis_depth="quick")

    def deep_analyze(self, code: str) -> Dict[str, Any]:
        """深度分析"""
        return self.analyze(code, analysis_depth="deep")

    def compare_stocks(
        self,
        codes: List[str],
        comparison_type: str = "technical"
    ) -> str:
        """
        对比分析多只股票

        Args:
            codes: 股票代码列表
            comparison_type: 对比类型 (technical/fundamental/comprehensive)

        Returns:
            对比分析文本
        """
        if not self.adapter:
            raise ValueError("需要数据适配器才能进行对比分析")

        contexts = []
        for code in codes:
            try:
                result = self.analyze(code, analysis_depth="quick")
                contexts.append(result["context"])
            except Exception as e:
                logger.warning(f"分析股票 {code} 失败: {e}")

        if not contexts:
            return "无法获取股票数据进行对比分析"

        # 构建对比Prompt
        comparison_data = self._build_comparison_data(contexts)

        user_prompt = f"""请对比分析以下股票：

{comparison_data}

请从以下几个方面进行对比：
1. 技术面对比（趋势、指标）
2. 估值对比（PE、PB）
3. 综合评分对比
4. 投资价值排名

最后给出推荐顺序和理由。"""

        try:
            response = self.llm.chat_with_system(
                system_prompt=self.SYSTEM_PROMPT,
                user_message=user_prompt
            )
            return response
        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            return "对比分析生成失败"

    def _build_comparison_data(self, contexts: List[AnalysisContext]) -> str:
        """构建对比数据"""
        lines = []
        for ctx in contexts:
            lines.append(f"\n### {ctx.name}({ctx.code})")
            lines.append(ctx.to_summary())
            lines.append("")
        return "\n".join(lines)

    def get_sector_analysis(
        self,
        sector_name: str,
        stock_codes: List[str]
    ) -> str:
        """
        板块分析

        Args:
            sector_name: 板块名称
            stock_codes: 板块内股票代码列表

        Returns:
            板块分析文本
        """
        # 分析板块内主要股票
        stock_analyses = []
        for code in stock_codes[:10]:  # 最多分析10只
            try:
                result = self.quick_analyze(code)
                ctx = result["context"]
                stock_analyses.append({
                    "code": ctx.code,
                    "name": ctx.name,
                    "score": ctx.scores.get("overall_score", 0),
                    "rating": ctx.scores.get("rating", "neutral"),
                    "trend": ctx.enhanced_trend.get("description", ""),
                })
            except Exception as e:
                logger.warning(f"分析股票 {code} 失败: {e}")

        # 构建板块分析Prompt
        stock_list = "\n".join([
            f"- {s['name']}({s['code']}): {s['score']:.0f}分, {s['trend']}"
            for s in stock_analyses
        ])

        user_prompt = f"""请分析【{sector_name}】板块：

板块内主要股票：
{stock_list}

请给出：
1. 板块整体走势判断
2. 板块龙头股分析
3. 板块投资机会与风险
4. 板块操作建议"""

        try:
            response = self.llm.chat_with_system(
                system_prompt=self.SYSTEM_PROMPT,
                user_message=user_prompt
            )
            return response
        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            return "板块分析生成失败"
