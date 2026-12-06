"""
LLM报告生成器

生成个性化的股票分析报告
"""

from typing import Dict, Any, Optional, List
from datetime import datetime

from src.analysis.context import AnalysisContext
from src.llm.base import BaseLLMClient
from src.utils.logger import get_logger

logger = get_logger(__name__)


class LLMReportGenerator:
    """
    LLM驱动的报告生成器

    支持多种报告类型和输出格式
    """

    # 报告模板
    TEMPLATES = {
        "comprehensive": """请根据以下分析数据，生成一份完整的专业投资分析报告。

{analysis_data}

报告要求：
1. 结构清晰，分为技术面、基本面、综合评估、投资建议四个主要部分
2. 数据详实，引用具体数据支撑观点
3. 分析深入，不仅是数据罗列，要有深度解读
4. 建议具体，给出明确的操作建议和风险提示

请使用Markdown格式输出。""",

        "brief": """请根据以下分析数据，生成一份简要分析报告（500字以内）。

{analysis_data}

要求：
1. 重点突出，只说关键信息
2. 结论明确，给出明确的操作建议
3. 格式简洁，便于快速阅读

请使用Markdown格式输出。""",

        "focus": """请针对以下方面进行重点分析：

分析数据：
{analysis_data}

重点分析方向：{focus_area}

要求：
1. 围绕指定方向深入分析
2. 给出具体建议
3. 提示相关风险

请使用Markdown格式输出。"""
    }

    # 系统提示
    SYSTEM_PROMPT = """你是一位专业的股票分析师，擅长撰写结构清晰、数据详实、观点明确的分析报告。
报告应该：
- 客观中立，基于数据分析
- 逻辑清晰，层次分明
- 语言专业，但易于理解
- 给出可操作的建议

请使用中文撰写，Markdown格式输出。"""

    def __init__(self, llm_client: BaseLLMClient):
        """
        初始化报告生成器

        Args:
            llm_client: LLM客户端
        """
        self.llm = llm_client

    def generate_report(
        self,
        context: AnalysisContext,
        report_type: str = "comprehensive",
        output_format: str = "markdown",
        focus_area: Optional[str] = None
    ) -> str:
        """
        生成分析报告

        Args:
            context: 分析上下文
            report_type: 报告类型 (comprehensive/brief/focus)
            output_format: 输出格式 (markdown/html/text)
            focus_area: 重点分析方向（仅focus类型使用）

        Returns:
            报告文本
        """
        logger.info(f"生成报告: {context.name}, 类型={report_type}")

        # 获取模板
        template = self.TEMPLATES.get(report_type, self.TEMPLATES["comprehensive"])

        # 准备数据
        analysis_data = context.to_detailed_text()

        # 渲染Prompt
        if report_type == "focus" and focus_area:
            user_prompt = template.format(
                analysis_data=analysis_data,
                focus_area=focus_area
            )
        else:
            user_prompt = template.format(analysis_data=analysis_data)

        # 调用LLM
        try:
            report = self.llm.chat_with_system(
                system_prompt=self.SYSTEM_PROMPT,
                user_message=user_prompt
            )
        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            report = f"报告生成失败: {str(e)}"

        # 格式转换
        if output_format == "html":
            report = self._markdown_to_html(report)
        elif output_format == "text":
            report = self._markdown_to_text(report)

        return report

    def generate_multi_stock_report(
        self,
        contexts: List[AnalysisContext],
        title: str = "股票组合分析报告"
    ) -> str:
        """
        生成多股票组合报告

        Args:
            contexts: 分析上下文列表
            title: 报告标题

        Returns:
            报告文本
        """
        # 构建概览表格
        overview_lines = ["| 股票 | 代码 | 价格 | 趋势 | 评分 | 评级 |",
                         "|------|------|------|------|------|------|"]

        for ctx in contexts:
            price = ctx.technical.get("price", "N/A")
            if isinstance(price, (int, float)):
                price = f"{price:.2f}"

            trend = ctx.enhanced_trend.get("description", "-")
            score = ctx.scores.get("overall_score", 0)
            rating = self._rating_to_chinese(ctx.scores.get("rating"))

            overview_lines.append(f"| {ctx.name} | {ctx.code} | {price} | {trend} | {score:.0f} | {rating} |")

        overview = "\n".join(overview_lines)

        # 构建详细分析
        details = []
        for ctx in contexts:
            details.append(f"\n### {ctx.name}({ctx.code})\n")
            details.append(ctx.to_summary())
            details.append("")

        detail_text = "\n".join(details)

        user_prompt = f"""请生成一份股票组合分析报告：

## {title}

### 组合概览
{overview}

### 个股详情
{detail_text}

请分析：
1. 组合整体特征（行业分布、风格特征）
2. 组合风险点
3. 配置建议
4. 调仓建议（如有）

请使用Markdown格式输出。"""

        try:
            report = self.llm.chat_with_system(
                system_prompt=self.SYSTEM_PROMPT,
                user_message=user_prompt
            )
        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            report = f"报告生成失败: {str(e)}"

        return report

    def generate_daily_brief(
        self,
        contexts: List[AnalysisContext],
        market_summary: Optional[str] = None
    ) -> str:
        """
        生成每日简报

        Args:
            contexts: 分析上下文列表（关注的股票）
            market_summary: 市场概况

        Returns:
            简报文本
        """
        # 构建股票简报
        stock_briefs = []
        for ctx in contexts[:10]:  # 最多10只
            change_pct = ctx.technical.get("change_pct", 0)
            if isinstance(change_pct, (int, float)):
                # change_pct 已是百分数
                change_str = f"+{change_pct:.2f}%" if change_pct >= 0 else f"{change_pct:.2f}%"
            else:
                change_str = "N/A"

            score = ctx.scores.get("overall_score", 0)
            rating = self._rating_to_chinese(ctx.scores.get("rating"))

            stock_briefs.append(f"- **{ctx.name}**: {ctx.technical.get('price', 'N/A')}元 ({change_str}) | 评分{score:.0f}分 | {rating}")

        stocks_text = "\n".join(stock_briefs)

        user_prompt = f"""请生成一份每日股票简报：

日期：{datetime.now().strftime("%Y-%m-%d")}

### 关注股票
{stocks_text}

### 市场概况
{market_summary or "暂无市场数据"}

请给出：
1. 今日市场总结
2. 关注股票点评
3. 明日关注要点

简报要求简洁明了，控制在300字以内。"""

        try:
            report = self.llm.chat_with_system(
                system_prompt=self.SYSTEM_PROMPT,
                user_message=user_prompt
            )
        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            report = f"简报生成失败: {str(e)}"

        return report

    def export_report(
        self,
        report: str,
        file_path: str,
        format: str = "markdown"
    ):
        """
        导出报告到文件

        Args:
            report: 报告内容
            file_path: 文件路径
            format: 文件格式
        """
        from pathlib import Path

        Path(file_path).parent.mkdir(parents=True, exist_ok=True)

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(report)

        logger.info(f"报告已导出: {file_path}")

    def _markdown_to_html(self, markdown_text: str) -> str:
        """Markdown转HTML（简单实现）"""
        # 简单转换，实际使用建议使用markdown库
        html = markdown_text
        html = html.replace("### ", "<h3>").replace("\n### ", "</h3>\n<h3>")
        html = html.replace("## ", "<h2>").replace("\n## ", "</h2>\n<h2>")
        html = html.replace("# ", "<h1>").replace("\n# ", "</h1>\n<h1>")
        html = html.replace("**", "<strong>").replace("</strong><strong>", "")
        html = html.replace("\n", "<br>\n")
        return f"<html><body>{html}</body></html>"

    def _markdown_to_text(self, markdown_text: str) -> str:
        """Markdown转纯文本"""
        import re
        text = markdown_text
        text = re.sub(r'#+ ', '', text)
        text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
        text = re.sub(r'\*([^*]+)\*', r'\1', text)
        return text

    def _rating_to_chinese(self, rating: str) -> str:
        """评级转中文"""
        mapping = {
            "bullish": "看涨",
            "slightly_bullish": "偏多",
            "neutral": "中性",
            "slightly_bearish": "偏空",
            "bearish": "看跌",
        }
        return mapping.get(rating, "中性")
