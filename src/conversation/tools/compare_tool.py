# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
股票对比工具

对比分析多只股票
"""

from typing import Dict, Any, Optional, List
from datetime import datetime

from src.conversation.tools.base import BaseTool, ToolResult
from src.application import LLMStockAnalyzer
from src.llm.base import BaseLLMClient
from src.utils.logger import get_logger

logger = get_logger(__name__)


class CompareStocksTool(BaseTool):
    """
    股票对比工具

    对比分析多只股票，包括：
    - 技术面对比
    - 估值对比
    - 综合评分对比
    - 投资价值排名
    """

    def __init__(
        self,
        analyzer: LLMStockAnalyzer,
        adapter: Any,
        llm: BaseLLMClient
    ):
        """
        初始化工具

        Args:
            analyzer: LLM分析器
            adapter: 数据适配器
            llm: LLM客户端
        """
        self.analyzer = analyzer
        self.adapter = adapter
        self.llm = llm

    @property
    def name(self) -> str:
        return "compare_stocks"

    @property
    def description(self) -> str:
        return """对比分析两只或多只股票。
从技术面、估值、综合评分等维度进行对比。
最后给出推荐选择和理由。"""

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "codes": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "要对比的股票代码列表，如['000001', '600036']"
                },
                "names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "股票名称列表（可选，用于展示）"
                }
            },
            "required": ["codes"]
        }

    @property
    def triggers(self) -> list:
        return ["对比", "比较", "vs", "和...比", "哪个好", "相比"]

    def execute(
        self,
        codes: List[str],
        names: Optional[List[str]] = None
    ) -> ToolResult:
        """
        执行对比分析

        Args:
            codes: 股票代码列表
            names: 股票名称列表（可选）

        Returns:
            对比分析结果
        """
        try:
            if len(codes) < 2:
                return ToolResult(
                    success=False,
                    message="对比分析至少需要两只股票"
                )

            # 标准化代码
            codes = [self._normalize_code(c) for c in codes]

            logger.info(f"开始对比分析: {codes}")

            # 分析每只股票
            analysis_results = []
            for code in codes:
                try:
                    result = self.analyzer.analyze(code, analysis_depth="quick")
                    analysis_results.append(result)
                except Exception as e:
                    logger.warning(f"分析股票 {code} 失败: {e}")

            if len(analysis_results) < 2:
                return ToolResult(
                    success=False,
                    message="无法获取足够的股票数据进行分析"
                )

            # 构建对比数据
            comparison_data = self._build_comparison_data(analysis_results)

            # 生成对比分析
            comparison_text = self._generate_comparison(comparison_data)

            # 格式化输出
            display_text = self._format_result(analysis_results, comparison_text)

            # 上下文更新
            context_update = {
                "comparison": {
                    "codes": codes,
                    "timestamp": datetime.now().isoformat()
                }
            }

            return ToolResult(
                success=True,
                data={"analysis_results": analysis_results, "comparison": comparison_data},
                display_text=display_text,
                context_update=context_update
            )

        except Exception as e:
            logger.error(f"对比分析失败: {e}")
            return ToolResult(success=False, message=f"对比分析过程中出错: {str(e)}")

    def _normalize_code(self, code: str) -> str:
        """标准化股票代码"""
        code = str(code).strip().upper()
        for prefix in ["SH", "SZ", "BJ"]:
            if code.startswith(prefix):
                code = code[len(prefix):]
                break
        code = code.split(".")[0]
        if code.isdigit() and len(code) < 6:
            code = code.zfill(6)
        return code

    def _build_comparison_data(self, results: List[Dict]) -> str:
        """构建对比数据"""
        lines = []

        for result in results:
            ctx = result.get("context")
            if not ctx:
                continue

            lines.append(f"\n### {ctx.name}({ctx.code})")

            # 基本信息
            tech = ctx.technical
            scores = ctx.scores

            lines.append(f"- 价格: {tech.get('price', 'N/A')}元")
            # 键名是 change_pct（来自 fact_stock_daily，已是百分数）
            lines.append(f"- 涨跌幅: {tech.get('change_pct', 0):+.2f}%")

            # 估值
            fund = ctx.fundamental
            lines.append(f"- PE: {fund.get('pe', 'N/A')} | PB: {fund.get('pb', 'N/A')}")

            # 评分
            lines.append(f"- 综合评分: {scores.get('overall_score', 0):.0f}分")
            lines.append(f"- 评级: {scores.get('rating', 'N/A')}")

            # 趋势
            trend = ctx.enhanced_trend
            lines.append(f"- 趋势: {trend.get('description', 'N/A')}")

        return "\n".join(lines)

    def _generate_comparison(self, comparison_data: str) -> str:
        """生成对比分析"""
        prompt = f"""请对比分析以下股票：

{comparison_data}

请从以下维度进行对比分析：
1. 技术面对比（趋势、指标）
2. 估值对比（PE、PB）
3. 综合评分对比
4. 投资价值排名

最后给出推荐选择和理由。请用简洁的表格或要点形式展示。"""

        try:
            response = self.llm.chat_with_system(
                system_prompt="你是一位专业的股票分析师，擅长对比分析不同股票。",
                user_message=prompt
            )
            return response
        except Exception as e:
            logger.error(f"LLM生成对比分析失败: {e}")
            return "对比分析生成失败"

    def _format_result(
        self,
        results: List[Dict],
        comparison_text: str
    ) -> str:
        """格式化输出"""
        lines = []

        lines.append("[COMPARE] 股票对比分析")
        lines.append("=" * 60)

        # 基本对比表
        lines.append("\n【基本对比】")
        lines.append("-" * 60)

        # 表头
        headers = ["股票", "价格", "涨跌幅", "PE", "PB", "评分", "趋势"]
        lines.append("| " + " | ".join(f"{h:^8}" for h in headers) + " |")
        lines.append("|" + "|".join(["-" * 10 for _ in headers]) + "|")

        for result in results:
            ctx = result.get("context")
            if not ctx:
                continue

            tech = ctx.technical
            scores = ctx.scores
            fund = ctx.fundamental
            trend = ctx.enhanced_trend

            row = [
                f"{ctx.name[:4]}"[:8],
                f"{tech.get('price', 0):.2f}"[:8],
                f"{tech.get('change_pct', 0):+.2f}%"[:8],
                f"{fund.get('pe', 'N/A')}"[:8],
                f"{fund.get('pb', 'N/A')}"[:8],
                f"{scores.get('overall_score', 0):.0f}"[:8],
                f"{trend.get('description', '')[:4]}"[:8]
            ]
            lines.append("| " + " | ".join(f"{c:^8}" for c in row) + " |")

        lines.append("")

        # AI对比分析
        lines.append("\n【AI对比分析】")
        lines.append("-" * 60)
        lines.append(comparison_text)

        return "\n".join(lines)