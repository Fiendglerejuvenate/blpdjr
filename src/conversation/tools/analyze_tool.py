# -*- coding: utf-8 -*-
"""
股票分析工具

提供单只股票的综合分析功能
"""

from typing import Dict, Any, Optional
from datetime import datetime

from src.conversation.tools.base import BaseTool, ToolResult
from src.application import LLMStockAnalyzer
from src.utils.logger import get_logger

logger = get_logger(__name__)


class AnalyzeStockTool(BaseTool):
    """
    股票分析工具

    执行单只股票的综合分析，包括：
    - 技术分析（趋势、指标）
    - K线形态识别
    - 量价分析
    - LLM智能解读
    - 联网新闻搜索（可选）
    """

    def __init__(self, analyzer: LLMStockAnalyzer, search_tool=None, llm_client=None):
        """
        初始化工具

        Args:
            analyzer: LLM股票分析器实例
            search_tool: 联网搜索工具实例（可选）
            llm_client: LLM客户端（用于整合搜索结果）
        """
        self.analyzer = analyzer
        self.search_tool = search_tool
        self.llm = llm_client

    @property
    def name(self) -> str:
        return "analyze_stock"

    @property
    def description(self) -> str:
        return """分析单只股票，提供全面的股票诊断报告。
支持三种分析深度：
- quick: 快速诊断，简洁输出
- standard: 标准分析，完整报告
- deep: 深度分析，包含情景推演和风险评估矩阵

返回技术分析、K线形态、量价分析、综合评分和投资建议。"""

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "股票代码，6位数字，如'000001'表示平安银行"
                },
                "depth": {
                    "type": "string",
                    "enum": ["quick", "standard", "deep"],
                    "default": "standard",
                    "description": "分析深度：quick(快速)、standard(标准)、deep(深度)"
                },
                "style": {
                    "type": "string",
                    "enum": ["professional", "simple", "education"],
                    "default": "professional",
                    "description": "分析风格"
                }
            },
            "required": ["code"]
        }

    @property
    def triggers(self) -> list:
        return ["分析", "诊断", "看看", "研究", "评估", "分析一下", "看看这只"]

    def execute(
        self,
        code: str,
        depth: str = "standard",
        style: str = "professional"
    ) -> ToolResult:
        """
        执行股票分析

        Args:
            code: 股票代码
            depth: 分析深度
            style: 分析风格

        Returns:
            分析结果
        """
        try:
            # 标准化代码
            code = self._normalize_code(code)

            logger.info(f"开始分析股票: {code}, 深度: {depth}")

            # 1. 先获取股票名称（用于搜索新闻）
            stock_name = self._get_stock_name(code)

            # 2. 联网搜索新闻（如果有搜索工具）- 先搜索，再分析
            news_info = None
            if self.search_tool and stock_name:
                try:
                    logger.info(f"搜索 {stock_name} 相关新闻...")
                    news_info = self.search_tool.search_stock_news(stock_name, code)
                    if news_info and news_info.get("success"):
                        logger.info(f"找到 {len(news_info.get('results', []))} 条新闻")
                except Exception as e:
                    logger.warning(f"新闻搜索失败: {e}")

            # 3. 执行分析（传入新闻信息）
            result = self.analyzer.analyze(
                code=code,
                analysis_depth=depth,
                style=style,
                news_info=news_info
            )

            # 4. 构建展示文本
            display_text = self._format_result(result, news_info)

            # 5. 上下文更新
            context_update = {
                "last_analysis": {
                    "code": code,
                    "name": stock_name or result.get("name", ""),
                    "depth": depth,
                    "timestamp": datetime.now().isoformat(),
                    "score": result.get("context").scores.get("overall_score", 0) if result.get("context") else 0
                }
            }

            return ToolResult(
                success=True,
                data=result,
                display_text=display_text,
                context_update=context_update
            )

        except ValueError as e:
            logger.error(f"参数错误: {e}")
            return ToolResult(success=False, message=str(e))

        except Exception as e:
            logger.error(f"分析失败: {e}")
            return ToolResult(success=False, message=f"分析过程中出错: {str(e)}")

    def _get_stock_name(self, code: str) -> Optional[str]:
        """获取股票名称"""
        try:
            # 尝试从数据适配器获取
            if hasattr(self.analyzer, 'adapter') and self.analyzer.adapter:
                stock_info = self.analyzer.adapter.get_stock_info(code)
                return stock_info.get("name", "")
        except Exception as e:
            logger.debug(f"获取股票名称失败: {e}")
        return None

    def _normalize_code(self, code: str) -> str:
        """标准化股票代码"""
        code = str(code).strip().upper()

        # 移除市场前缀
        for prefix in ["SH", "SZ", "BJ"]:
            if code.startswith(prefix):
                code = code[len(prefix):]
                break

        # 移除市场后缀
        code = code.split(".")[0]

        # 补齐6位
        if code.isdigit() and len(code) < 6:
            code = code.zfill(6)

        if not (code.isdigit() and len(code) == 6):
            raise ValueError(f"无效的股票代码: {code}")

        return code

    def _format_result(self, result: Dict[str, Any], news_info: Dict[str, Any] = None) -> str:
        """格式化分析结果"""
        lines = []

        # 标题
        name = result.get("name", "")
        code = result.get("code", "")
        lines.append(f"[REPORT] {name}({code}) 分析报告")
        lines.append("=" * 50)

        # LLM解读（已整合新闻分析）
        # 若 LLM 不可用，报告只渲染一段致歉语会让"分析"变得毫无内容——
        # 此时改为直接输出本地量化引擎的完整结论（技术面/基本面/量价/评分）。
        interpretation = result.get("interpretation", "")
        context = result.get("context")
        llm_unavailable = (not interpretation) or ("【LLM 解读不可用】" in interpretation)

        if llm_unavailable and context is not None:
            lines.append("")
            lines.append(context.to_detailed_text())
            if interpretation:
                lines.append("")
                lines.append(interpretation)
        elif interpretation:
            lines.append("\n" + interpretation)

        # 如果是深度分析，添加投资建议
        if result.get("depth") == "deep" and result.get("advice"):
            lines.append("\n" + "-" * 50)
            lines.append("[PLAN] 投资建议")
            lines.append("-" * 50)
            lines.append(result["advice"])

        # 简短说明新闻来源
        if news_info and news_info.get("success") and news_info.get("results"):
            lines.append("\n" + "-" * 50)
            lines.append("[NEWS] 参考资讯来源")
            lines.append("-" * 50)
            for i, r in enumerate(news_info.get("results", [])[:3], 1):
                title = r.get("title", "无标题")[:50]
                url = r.get("url", "")
                lines.append(f"{i}. {title}")
                if url:
                    lines.append(f"   [LINK] {url[:60]}")

        return "\n".join(lines)

    def _format_news(self, news_info: Dict[str, Any]) -> str:
        """格式化新闻信息"""
        results = news_info.get("results", [])
        if not results:
            return ""

        lines = []
        for i, r in enumerate(results[:3], 1):
            title = r.get("title", "")
            content = r.get("content", "")[:150]
            url = r.get("url", "")

            lines.append(f"\n{i}. {title}")
            lines.append(f"   {content}...")
            if url:
                lines.append(f"   [LINK] {url[:50]}...")

        return "\n".join(lines)