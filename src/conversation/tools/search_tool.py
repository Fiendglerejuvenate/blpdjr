# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
联网搜索工具

使用 Tavily API 搜索股票相关新闻和资讯
"""

from typing import Dict, Any, Optional, List
from datetime import datetime
import os

from src.conversation.tools.base import BaseTool, ToolResult
from src.utils.logger import get_logger

logger = get_logger(__name__)


class WebSearchTool(BaseTool):
    """
    联网搜索工具

    使用 Tavily API 搜索股票相关新闻：
    - 公司公告
    - 行业动态
    - 市场新闻
    - 研报摘要
    """

    def __init__(self, api_key: Optional[str] = None, llm_client=None):
        """
        初始化工具

        Args:
            api_key: Tavily API Key（可从环境变量 TAVILY_API_KEY 获取）
            llm_client: LLM客户端（用于总结搜索结果）
        """
        self.api_key = api_key or os.getenv("TAVILY_API_KEY")
        self.llm = llm_client
        self._client = None

    def _get_client(self):
        """懒加载 Tavily 客户端"""
        if self._client is None:
            try:
                from tavily import TavilyClient
                self._client = TavilyClient(api_key=self.api_key)
            except ImportError:
                raise ImportError("请安装 tavily-python: pip install tavily-python")
        return self._client

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return """联网搜索股票相关新闻和资讯。
搜索内容包括：
- 公司最新公告和新闻
- 行业动态和政策
- 市场分析观点
- 研报摘要

返回经过LLM总结的关键信息。"""

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "搜索关键词，如股票名称、代码或相关事件"
                },
                "search_type": {
                    "type": "string",
                    "enum": ["news", "general"],
                    "default": "news",
                    "description": "搜索类型：news(新闻) 或 general(通用)"
                },
                "max_results": {
                    "type": "integer",
                    "default": 5,
                    "description": "返回结果数量"
                }
            },
            "required": ["query"]
        }

    @property
    def triggers(self) -> list:
        return ["搜索", "查询", "新闻", "资讯", "最新消息", "公告"]

    def execute(
        self,
        query: str,
        search_type: str = "news",
        max_results: int = 5
    ) -> ToolResult:
        """
        执行联网搜索

        Args:
            query: 搜索关键词
            search_type: 搜索类型
            max_results: 返回结果数量

        Returns:
            搜索结果
        """
        if not self.api_key:
            return ToolResult(
                success=False,
                message="未配置 Tavily API Key，请设置环境变量 TAVILY_API_KEY 或在配置文件中填写"
            )

        try:
            logger.info(f"开始联网搜索: {query}")

            # 调用 Tavily API
            client = self._get_client()

            search_params = {
                "query": query,
                "max_results": max_results,
                "include_answer": True,
                "include_raw_content": False,
            }

            if search_type == "news":
                search_params["topic"] = "news"
                search_params["days"] = 7  # 只搜索最近7天的新闻

            response = client.search(**search_params)

            # 提取搜索结果
            results = response.get("results", [])
            answer = response.get("answer", "")

            if not results:
                return ToolResult(
                    success=True,
                    display_text=f"未找到关于「{query}」的相关信息。"
                )

            # 使用 LLM 总结
            if self.llm:
                summary = self._summarize_results(query, results, answer)
            else:
                summary = self._format_raw_results(query, results, answer)

            return ToolResult(
                success=True,
                data={"query": query, "results": results, "answer": answer},
                display_text=summary
            )

        except Exception as e:
            logger.error(f"联网搜索失败: {e}")
            return ToolResult(success=False, message=f"搜索过程中出错: {str(e)}")

    # 中文财经网站域名（用于优先搜索中文内容）
    CHINA_FINANCE_DOMAINS = [
        "eastmoney.com",      # 东方财富
        "finance.sina.com.cn", # 新浪财经
        "stock.hexun.com",     # 和讯股票
        "finance.qq.com",      # 腾讯财经
        "caixin.com",          # 财新
        "cls.cn",              # 财联社
        "stcn.com",            # 证券时报
        "cs.com.cn",           # 中证网
    ]

    def search_stock_news(self, stock_name: str, stock_code: str = "") -> Dict[str, Any]:
        """
        搜索股票相关新闻（供其他工具调用）

        Args:
            stock_name: 股票名称
            stock_code: 股票代码

        Returns:
            搜索结果字典
        """
        if not self.api_key:
            return {"success": False, "message": "未配置 Tavily API Key"}

        try:
            client = self._get_client()

            # 构建中文搜索查询
            query = f"{stock_name}股票 最新消息"
            if stock_code:
                query += f" {stock_code}"

            # 使用通用搜索（不限制为新闻类型，获取更多中文内容）
            response = client.search(
                query=query,
                max_results=10,
                include_answer=True,
                search_depth="basic",
            )

            results = response.get("results", [])
            answer = response.get("answer", "")

            # 过滤中文结果
            chinese_results = []
            other_results = []
            for r in results:
                title = r.get("title", "")
                content = r.get("content", "")
                url = r.get("url", "")
                # 检查是否包含中文字符或者是中文财经网站
                has_chinese = any('\u4e00' <= c <= '\u9fff' for c in title + content)
                is_china_site = any(domain in url for domain in self.CHINA_FINANCE_DOMAINS)

                if has_chinese or is_china_site:
                    chinese_results.append(r)
                else:
                    other_results.append(r)

            # 优先返回中文结果
            filtered_results = (chinese_results + other_results)[:5]

            return {
                "success": True,
                "query": query,
                "results": filtered_results,
                "answer": answer
            }

        except Exception as e:
            logger.error(f"股票新闻搜索失败: {e}")
            return {"success": False, "message": str(e)}

    def _summarize_results(
        self,
        query: str,
        results: List[Dict],
        answer: str
    ) -> str:
        """使用 LLM 总结搜索结果"""
        # 构建内容摘要
        contents = []
        for i, r in enumerate(results[:5], 1):
            title = r.get("title", "")
            content = r.get("content", "")[:300]  # 限制长度
            url = r.get("url", "")
            contents.append(f"【{i}】{title}\n{content}\n来源: {url}")

        prompt = f"""请总结以下关于「{query}」的搜索结果，提取关键信息，以简洁易懂的方式呈现。

Tavily 摘要：
{answer}

详细内容：
{chr(10).join(contents)}

要求：
1. 提取最重要的3-5个信息点
2. 用简短的要点形式呈现
3. 标注信息来源（新闻标题）
4. 如果有重要风险提示请特别说明
5. 结尾给出一个简短的总结"""

        try:
            summary = self.llm.chat(prompt)
            return f"[NEWS] 搜索结果摘要\n{'='*50}\n{summary}"
        except Exception as e:
            logger.error(f"LLM总结失败: {e}")
            return self._format_raw_results(query, results, answer)

    def _format_raw_results(
        self,
        query: str,
        results: List[Dict],
        answer: str
    ) -> str:
        """格式化原始搜索结果（无LLM时使用）"""
        lines = []
        lines.append(f"[NEWS] 「{query}」搜索结果")
        lines.append("=" * 50)

        if answer:
            lines.append(f"\n[SUMMARY] 摘要：{answer}\n")

        for i, r in enumerate(results[:5], 1):
            title = r.get("title", "")
            content = r.get("content", "")[:200]
            url = r.get("url", "")
            published = r.get("published_date", "")

            lines.append(f"\n【{i}】{title}")
            if published:
                lines.append(f"   时间: {published}")
            lines.append(f"   {content}...")
            lines.append(f"   链接: {url}")

        return "\n".join(lines)