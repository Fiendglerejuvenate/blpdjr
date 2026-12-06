# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# src/agents/analysts/team.py
"""
分析师团队协调器

负责：
1. 并行调度各分析师
2. 汇总分析结果
3. 生成综合报告
"""

from typing import Dict, Any, List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from src.agents.base import AgentResult
from src.agents.analysts.technical_analyst import TechnicalAnalyst
from src.agents.analysts.fundamental_analyst import FundamentalAnalyst
from src.agents.analysts.news_analyst import NewsAnalyst
from src.agents.analysts.sentiment_analyst import SentimentAnalyst
from src.orchestrator.states import AnalystReport  # 直接从 states.py 导入
from src.utils.logger import get_logger

logger = get_logger(__name__)


class AnalystTeam:
    """
    分析师团队协调器

    功能：
    1. 并行调度各分析师
    2. 汇总分析结果
    3. 生成综合报告

    Example:
        >>> team = AnalystTeam(llm_client, adapter, search_tool)
        >>> results = team.analyze("000001")
        >>> report = team.consolidate(results)
    """

    def __init__(
        self,
        llm_client,
        adapter,
        search_tool=None,
        memories: Optional[Dict] = None
    ):
        """
        初始化分析师团队

        Args:
            llm_client: LLM客户端
            adapter: 数据适配器
            search_tool: 搜索工具（用于新闻分析）
            memories: 各角色的记忆系统字典（可选）
        """
        self.llm = llm_client
        self.adapter = adapter
        self.search_tool = search_tool
        self.memories = memories or {}

        # 初始化各分析师
        self.analysts = {
            "technical": TechnicalAnalyst(
                "TechnicalAnalyst",
                llm_client,
                adapter,
                memory=self.memories.get("technical")
            ),
            "fundamental": FundamentalAnalyst(
                "FundamentalAnalyst",
                llm_client,
                adapter,
                memory=self.memories.get("fundamental")
            ),
            "news": NewsAnalyst(
                "NewsAnalyst",
                llm_client,
                adapter,
                search_tool,
                memory=self.memories.get("news")
            ),
            "sentiment": SentimentAnalyst(
                "SentimentAnalyst",
                llm_client,
                adapter,
                memory=self.memories.get("sentiment")
            ),
        }

    def analyze(
        self,
        stock_code: str,
        stock_name: str = "",
        selected_analysts: Optional[List[str]] = None,
        analysis_date: Optional[str] = None
    ) -> Dict[str, AgentResult]:
        """
        执行分析师团队分析

        Args:
            stock_code: 股票代码
            stock_name: 股票名称
            selected_analysts: 选择的分析师列表，None表示全部
            analysis_date: 分析日期

        Returns:
            各分析师的分析结果
        """
        selected = selected_analysts or list(self.analysts.keys())

        # 获取股票名称（如果未提供）
        if not stock_name:
            try:
                stock_info = self.adapter.get_stock_info(stock_code)
                stock_name = stock_info.get("name", "")
            except Exception as e:
                logger.warning(f"获取股票名称失败: {e}")

        # 初始化状态
        state = {
            "stock_code": stock_code,
            "stock_name": stock_name,
            "analysis_date": analysis_date or datetime.now().strftime("%Y-%m-%d"),
        }

        # 并行执行
        results = {}

        with ThreadPoolExecutor(max_workers=len(selected)) as executor:
            futures = {}
            for name in selected:
                if name in self.analysts:
                    future = executor.submit(
                        self._safe_execute,
                        self.analysts[name],
                        state.copy()
                    )
                    futures[future] = name

            for future in as_completed(futures, timeout=120):
                name = futures[future]
                try:
                    result = future.result(timeout=60)
                    results[name] = result
                    logger.info(f"{name} 分析完成")
                except Exception as e:
                    logger.error(f"{name} 分析失败: {e}")
                    results[name] = AgentResult(
                        agent_name=name,
                        content=f"分析失败: {str(e)}",
                        confidence=0.0
                    )

        # 交叉验证（新闻面 vs 资金面）
        self._cross_validate(results)

        return results

    def _safe_execute(self, analyst, state: Dict) -> AgentResult:
        """安全执行分析师任务"""
        try:
            return analyst.execute(state)
        except Exception as e:
            logger.error(f"{analyst.name} 执行异常: {e}")
            return AgentResult(
                agent_name=analyst.name,
                content=f"执行异常: {str(e)}",
                confidence=0.0
            )

    def _cross_validate(self, results: Dict[str, AgentResult]) -> None:
        """
        新闻面与资金面交叉验证

        比较 NewsAnalyst 和 SentimentAnalyst 的评分，
        当分歧超过30分时在双方metadata中标注警告。
        """
        news_result = results.get("news")
        sentiment_result = results.get("sentiment")

        if not news_result or not sentiment_result:
            return

        # 获取评分（优先用metadata中的score，兼容旧版confidence*100）
        news_score = news_result.metadata.get("score")
        if news_score is None:
            news_score = news_result.confidence * 100 if news_result.confidence > 0 else None

        sentiment_score = sentiment_result.metadata.get("score")
        if sentiment_score is None:
            sentiment_score = sentiment_result.confidence * 100 if sentiment_result.confidence > 0 else None

        if news_score is None or sentiment_score is None:
            return

        divergence = abs(news_score - sentiment_score)

        if divergence > 30:
            # 判断分歧方向
            if news_score > sentiment_score:
                note = f"新闻面偏多({news_score:.0f}分)但资金面偏空({sentiment_score:.0f}分)，需警惕利好出尽"
            else:
                note = f"资金面偏多({sentiment_score:.0f}分)但新闻面偏空({news_score:.0f}分)，可能存在信息差"

            # 落到 warnings：编排层会把它带进 state 并显示在最终报告里
            # （旧的 cross_validation 键没有任何下游读取，等于写进黑洞）
            news_result.metadata["warnings"] = [note]
            sentiment_result.metadata["warnings"] = [note]
            logger.info(f"交叉验证: 新闻面与资金面分歧 {divergence:.0f}分 - {note}")

    def consolidate(self, results: Dict[str, AgentResult]) -> str:
        """
        汇总各分析师报告

        Args:
            results: 各分析师结果

        Returns:
            汇总报告
        """
        sections = []

        title_map = {
            "technical": "## 技术面分析",
            "fundamental": "## 基本面分析",
            "news": "## 新闻面分析",
            "sentiment": "## 资金面分析"
        }

        for name, result in results.items():
            title = title_map.get(name, f"## {name}")
            content = result.content

            # 添加评分标识
            if result.confidence > 0:
                score = result.confidence * 100
                content = f"[评分: {score:.0f}分]\n\n{content}"

            sections.append(f"{title}\n\n{content}")

        return "\n\n---\n\n".join(sections)

    def get_consensus_score(self, results: Dict[str, AgentResult]) -> Dict[str, Any]:
        """
        计算共识评分

        Args:
            results: 各分析师结果

        Returns:
            共识评分信息
        """
        scores = {}
        weights = {
            "technical": 0.35,
            "fundamental": 0.25,
            "news": 0.15,
            "sentiment": 0.25
        }

        for name, result in results.items():
            # 优先使用metadata中的score（新版分析师），兼容旧版confidence*100
            score = result.metadata.get("score")
            if score is None and result.confidence > 0:
                score = result.confidence * 100
            if score is not None and score > 0:
                scores[name] = score

        # 加权平均
        total_weight = 0
        weighted_sum = 0
        for name, score in scores.items():
            weight = weights.get(name, 0.2)
            weighted_sum += score * weight
            total_weight += weight

        consensus = weighted_sum / total_weight if total_weight > 0 else 50

        # 确定评级
        if consensus >= 70:
            rating = "强烈买入"
        elif consensus >= 55:
            rating = "买入"
        elif consensus >= 45:
            rating = "持有"
        elif consensus >= 30:
            rating = "减持"
        else:
            rating = "卖出"

        return {
            "consensus_score": consensus,
            "rating": rating,
            "individual_scores": scores,
            "weights": weights,
        }

    def extract_all_signals(self, results: Dict[str, AgentResult]) -> List[Dict]:
        """
        提取所有分析师的信号

        Args:
            results: 各分析师结果

        Returns:
            信号列表
        """
        all_signals = []

        for name, result in results.items():
            signals = result.metadata.get("signals", [])
            for signal in signals:
                signal["source"] = name
                all_signals.append(signal)

        return all_signals

    def generate_summary_report(
        self,
        results: Dict[str, AgentResult],
        stock_code: str,
        stock_name: str = ""
    ) -> str:
        """
        生成摘要报告

        Args:
            results: 分析结果
            stock_code: 股票代码
            stock_name: 股票名称

        Returns:
            Markdown格式报告
        """
        consensus = self.get_consensus_score(results)
        signals = self.extract_all_signals(results)

        lines = []
        lines.append(f"# {stock_name or stock_code} 分析师团队报告")
        lines.append("")
        lines.append(f"**分析日期**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        # 共识评分
        lines.append("## 综合评分")
        lines.append("")
        lines.append(f"| 分析师 | 评分 |")
        lines.append("|--------|------|")
        for name, score in consensus.get("individual_scores", {}).items():
            lines.append(f"| {name} | {score:.0f}分 |")
        lines.append(f"| **共识评分** | **{consensus.get('consensus_score', 50):.0f}分** |")
        lines.append(f"| **投资评级** | **{consensus.get('rating', '持有')}** |")
        lines.append("")

        # 关键信号
        if signals:
            lines.append("## 关键信号")
            lines.append("")
            buy_signals = [s for s in signals if s.get("direction") == "buy"]
            sell_signals = [s for s in signals if s.get("direction") == "sell"]

            if buy_signals:
                lines.append("### 看涨信号")
                for s in buy_signals:
                    lines.append(f"- [{s.get('source', '')}] {s.get('type', '')} ({s.get('strength', '')})")
                lines.append("")

            if sell_signals:
                lines.append("### 看跌信号")
                for s in sell_signals:
                    lines.append(f"- [{s.get('source', '')}] {s.get('type', '')} ({s.get('strength', '')})")
                lines.append("")

        # 各分析师摘要
        lines.append("## 分析师观点摘要")
        lines.append("")
        lines.append(self.consolidate(results))

        return "\n".join(lines)