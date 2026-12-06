# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
分析上下文模块

整合所有分析结果，为LLM提供结构化的分析数据
"""

from typing import Dict, Any, Optional, List
from datetime import datetime
import json

from src.utils.logger import get_logger

logger = get_logger(__name__)


class AnalysisContext:
    """
    分析上下文类

    整合技术分析、基本面分析、量价分析等所有分析结果，
    提供统一的数据结构供LLM使用
    """

    def __init__(self, code: str, name: str = ""):
        """
        初始化分析上下文

        Args:
            code: 股票代码
            name: 股票名称
        """
        self.code = code
        self.name = name
        self.analysis_date = datetime.now().strftime("%Y-%m-%d %H:%M")

        # 技术面数据
        self.technical: Dict[str, Any] = {}
        self.patterns: Dict[str, Any] = {}
        self.volume_price: Dict[str, Any] = {}
        self.enhanced_trend: Dict[str, Any] = {}

        # 基本面数据
        self.fundamental: Dict[str, Any] = {}

        # 评分数据
        self.scores: Dict[str, Any] = {}

        # 市场环境（可选）
        self.market_context: Optional[Dict[str, Any]] = None

        # 历史数据摘要（可选）
        self.history_summary: Optional[Dict[str, Any]] = None

    def set_technical(self, technical: Dict[str, Any]):
        """设置技术面数据"""
        self.technical = technical

    def set_patterns(self, patterns: Dict[str, Any]):
        """设置K线形态数据"""
        self.patterns = patterns

    def set_volume_price(self, volume_price: Dict[str, Any]):
        """设置量价分析数据"""
        self.volume_price = volume_price

    def set_enhanced_trend(self, enhanced_trend: Dict[str, Any]):
        """设置增强趋势数据"""
        self.enhanced_trend = enhanced_trend

    def set_fundamental(self, fundamental: Dict[str, Any]):
        """设置基本面数据"""
        self.fundamental = fundamental

    def set_scores(self, scores: Dict[str, Any]):
        """设置评分数据"""
        self.scores = scores

    def set_market_context(self, market_context: Dict[str, Any]):
        """设置市场环境"""
        self.market_context = market_context

    def set_history_summary(self, history_summary: Dict[str, Any]):
        """设置历史数据摘要"""
        self.history_summary = history_summary

    def to_prompt_data(self) -> Dict[str, str]:
        """
        转换为Prompt可用的数据格式

        Returns:
            扁平化的字典，可直接用于Prompt格式化
        """
        data = {
            "code": self.code,
            "name": self.name,
            "date": self.analysis_date,
        }

        # 价格数据
        if self.technical:
            data.update({
                "price": self._safe_format(self.technical.get("price")),
                # change_pct 来自 fact_stock_daily，已是百分数，不再乘 100
                "change_pct": self._safe_format(self.technical.get("change_pct"), "%"),
                "volume": self._safe_format_volume(self.technical.get("volume")),
            })

            # 均线
            ma = self.technical.get("ma", {})
            data.update({
                "ma5": self._safe_format(ma.get("ma5")),
                "ma10": self._safe_format(ma.get("ma10")),
                "ma20": self._safe_format(ma.get("ma20")),
                "ma60": self._safe_format(ma.get("ma60")),
            })

            # MACD
            macd = self.technical.get("macd", {})
            data.update({
                "dif": self._safe_format(macd.get("dif")),
                "dea": self._safe_format(macd.get("dea")),
                "macd": self._safe_format(macd.get("macd")),
            })

            # KDJ
            kdj = self.technical.get("kdj", {})
            data.update({
                "k": self._safe_format(kdj.get("k")),
                "d": self._safe_format(kdj.get("d")),
                "j": self._safe_format(kdj.get("j")),
            })

            # RSI
            data["rsi"] = self._safe_format(self.technical.get("rsi"))

            # 布林带
            boll = self.technical.get("boll", {})
            data.update({
                "upper": self._safe_format(boll.get("upper")),
                "mid": self._safe_format(boll.get("mid")),
                "lower": self._safe_format(boll.get("lower")),
            })

            # 趋势
            trend = self.technical.get("trend", {})
            data.update({
                "short_trend": self._trend_to_chinese(trend.get("short")),
                "medium_trend": self._trend_to_chinese(trend.get("medium")),
                "long_trend": self._trend_to_chinese(trend.get("long")),
            })

            # 支撑压力
            data["support"] = self._safe_format(self.technical.get("support"))
            data["resistance"] = self._safe_format(self.technical.get("resistance"))

        # K线形态
        if self.patterns:
            data["pattern_count"] = str(len(self.patterns.get("patterns", [])))
            data["bullish_count"] = str(self.patterns.get("bullish_count", 0))
            data["bearish_count"] = str(self.patterns.get("bearish_count", 0))
            data["pattern_summary"] = self.patterns.get("summary", "未识别到明显K线形态")
            data["pattern_trend_bias"] = self.patterns.get("trend_bias", "中性")

        # 量价分析
        if self.volume_price:
            data.update({
                "volume_trend": self._volume_trend_to_chinese(self.volume_price.get("volume_trend")),
                "volume_ma_ratio": self._safe_format(self.volume_price.get("volume_ma_ratio")),
                "obv_trend": self._trend_to_chinese(self.volume_price.get("obv_trend")),
                "vwap": self._safe_format(self.volume_price.get("vwap")),
                "vwap_position": self._vwap_position_to_chinese(self.volume_price.get("vwap_position")),
                "vp_relation": self.volume_price.get("volume_price_relation", "未知"),
            })

            money_flow = self.volume_price.get("money_flow", {})
            data.update({
                "money_flow_status": self._money_flow_to_chinese(money_flow.get("status")),
                "money_ratio": self._safe_format(money_flow.get("money_ratio")),
                "mfi": self._safe_format(money_flow.get("mfi")),
            })

            turnover = self.volume_price.get("turnover", {})
            # current_turnover 取自 df["turnover"]，是小数比率（0.0024 = 0.24%），展示需 ×100
            if turnover.get("current_turnover"):
                data["turnover_rate"] = f"{turnover['current_turnover']*100:.2f}%"
            else:
                data["turnover_rate"] = "N/A"

            data["vp_summary"] = self.volume_price.get("summary", "")

        # 增强趋势
        if self.enhanced_trend:
            data.update({
                "trend_direction": self._trend_to_chinese(self.enhanced_trend.get("direction")),
                "trend_strength": str(self.enhanced_trend.get("strength", 0)),
                "trend_description": self.enhanced_trend.get("description", ""),
                "ma_alignment_desc": self.enhanced_trend.get("ma_alignment", {}).get("description", ""),
                "macd_status_desc": self.enhanced_trend.get("macd_status", {}).get("description", ""),
                "boll_status_desc": self.enhanced_trend.get("boll_status", {}).get("description", ""),
            })

        # 基本面
        if self.fundamental:
            data.update({
                "pe": self._safe_format(self.fundamental.get("pe")),
                "pb": self._safe_format(self.fundamental.get("pb")),
                # roe 来自财务指标表，列名自带 (%)，已是百分数
                "roe": self._safe_format(self.fundamental.get("roe"), "%"),
                "valuation": self.fundamental.get("evaluation", "N/A"),
            })

        # 评分
        if self.scores:
            data.update({
                "tech_score": str(self.scores.get("technical_score", 0)),
                "fund_score": str(self.scores.get("fundamental_score", 0)),
                "pattern_score": str(self.scores.get("pattern_score", 0)),
                "vp_score": str(self.scores.get("volume_price_score", 0)),
                "overall_score": str(self.scores.get("overall_score", 0)),
                "rating": self._rating_to_chinese(self.scores.get("rating")),
            })

        return data

    def to_summary(self) -> str:
        """
        生成简要摘要

        Returns:
            摘要字符串
        """
        parts = []

        # 基本信息
        parts.append(f"【{self.name}({self.code})】")

        # 价格
        if self.technical.get("price"):
            price = self.technical["price"]
            change = self.technical.get("change_pct", 0)
            change_str = f"+{change:.2f}%" if change >= 0 else f"{change:.2f}%"
            parts.append(f"价格: {price:.2f}元 ({change_str})")

        # 趋势
        if self.enhanced_trend:
            parts.append(f"趋势: {self.enhanced_trend.get('description', '')} ({self.enhanced_trend.get('strength', 0)}分)")

        # 评分
        if self.scores:
            parts.append(f"评分: {self.scores.get('overall_score', 0):.0f}分 ({self._rating_to_chinese(self.scores.get('rating'))})")

        # 估值
        if self.fundamental:
            pe = self.fundamental.get("pe")
            pb = self.fundamental.get("pb")
            if pe:
                parts.append(f"估值: PE={pe:.1f}, PB={pb:.2f}, {self.fundamental.get('evaluation', '')}")

        return " | ".join(parts)

    def to_detailed_text(self) -> str:
        """
        生成详细文本描述

        Returns:
            详细文本
        """
        lines = []
        lines.append(f"=" * 60)
        lines.append(f"{self.name}({self.code}) 分析数据")
        lines.append(f"分析时间: {self.analysis_date}")
        lines.append("=" * 60)

        # 技术面
        if self.technical:
            lines.append("\n【技术面】")
            lines.append(f"  价格: {self._safe_format(self.technical.get('price'))}元")
            if self.technical.get("change_pct"):
                lines.append(f"  涨跌幅: {self.technical['change_pct']:+.2f}%")

            ma = self.technical.get("ma", {})
            lines.append(f"  均线: MA5={self._safe_format(ma.get('ma5'))}, MA10={self._safe_format(ma.get('ma10'))}, "
                        f"MA20={self._safe_format(ma.get('ma20'))}, MA60={self._safe_format(ma.get('ma60'))}")

            macd = self.technical.get("macd", {})
            lines.append(f"  MACD: DIF={self._safe_format(macd.get('dif'))}, DEA={self._safe_format(macd.get('dea'))}")

            kdj = self.technical.get("kdj", {})
            lines.append(f"  KDJ: K={self._safe_format(kdj.get('k'))}, D={self._safe_format(kdj.get('d'))}, J={self._safe_format(kdj.get('j'))}")

            lines.append(f"  RSI: {self._safe_format(self.technical.get('rsi'))}")

            trend = self.technical.get("trend", {})
            lines.append(f"  趋势: 短期{self._trend_to_chinese(trend.get('short'))}, "
                        f"中期{self._trend_to_chinese(trend.get('medium'))}, "
                        f"长期{self._trend_to_chinese(trend.get('long'))}")

        # 增强趋势
        if self.enhanced_trend:
            lines.append("\n【增强趋势】")
            lines.append(f"  方向: {self._trend_to_chinese(self.enhanced_trend.get('direction'))}")
            lines.append(f"  强度: {self.enhanced_trend.get('strength', 0)}分")
            lines.append(f"  {self.enhanced_trend.get('description', '')}")

        # K线形态
        if self.patterns:
            lines.append("\n【K线形态】")
            lines.append(f"  {self.patterns.get('summary', '')}")
            patterns_list = self.patterns.get("patterns", [])
            for p in patterns_list:
                lines.append(f"  - {p['name']}: {p['description']}")

        # 量价分析
        if self.volume_price:
            lines.append("\n【量价分析】")
            lines.append(f"  成交量趋势: {self._volume_trend_to_chinese(self.volume_price.get('volume_trend'))}")
            lines.append(f"  OBV趋势: {self._trend_to_chinese(self.volume_price.get('obv_trend'))}")
            lines.append(f"  量价关系: {self.volume_price.get('volume_price_relation', '')}")

            money_flow = self.volume_price.get("money_flow", {})
            lines.append(f"  资金流向: {self._money_flow_to_chinese(money_flow.get('status'))}")

        # 基本面
        if self.fundamental:
            lines.append("\n【基本面】")
            lines.append(f"  PE: {self._safe_format(self.fundamental.get('pe'))}")
            lines.append(f"  PB: {self._safe_format(self.fundamental.get('pb'))}")
            lines.append(f"  估值: {self.fundamental.get('evaluation', 'N/A')}")

        # 评分
        if self.scores:
            lines.append("\n【综合评分】")
            lines.append(f"  技术面: {self.scores.get('technical_score', 0):.0f}分")
            lines.append(f"  基本面: {self.scores.get('fundamental_score', 0):.0f}分")
            lines.append(f"  K线形态: {self.scores.get('pattern_score', 0):.0f}分")
            lines.append(f"  量价关系: {self.scores.get('volume_price_score', 0):.0f}分")
            lines.append(f"  综合: {self.scores.get('overall_score', 0):.0f}分 ({self._rating_to_chinese(self.scores.get('rating'))})")

        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        """转换为可再序列化的字典（值保持原始形态，不做格式化）"""
        return {
            "code": self.code,
            "name": self.name,
            "analysis_date": self.analysis_date,
            "technical": self.technical,
            "patterns": self.patterns,
            "volume_price": self.volume_price,
            "enhanced_trend": self.enhanced_trend,
            "fundamental": self.fundamental,
            "scores": self.scores,
            "market_context": self.market_context,
        }

    def to_json(self) -> str:
        """转换为JSON字符串"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, default=str)

    # 辅助方法
    def _safe_format(self, value, suffix="", multiplier=1) -> str:
        """安全格式化数值"""
        if value is None:
            return "N/A"
        try:
            if isinstance(value, (int, float)):
                return f"{value * multiplier:.2f}{suffix}"
            return str(value)
        except:
            return "N/A"

    def _safe_format_volume(self, volume) -> str:
        """格式化成交量"""
        if volume is None:
            return "N/A"
        try:
            if volume >= 1e8:
                return f"{volume/1e8:.2f}亿"
            elif volume >= 1e4:
                return f"{volume/1e4:.2f}万"
            return str(volume)
        except:
            return "N/A"

    def _trend_to_chinese(self, trend: str) -> str:
        """趋势转中文"""
        mapping = {
            "up": "上涨",
            "down": "下跌",
            "sideways": "横盘",
            "unknown": "未知",
        }
        return mapping.get(trend, trend or "未知")

    def _volume_trend_to_chinese(self, trend: str) -> str:
        """成交量趋势转中文"""
        mapping = {
            "increasing": "放大",
            "decreasing": "萎缩",
            "stable": "平稳",
            "unknown": "未知",
        }
        return mapping.get(trend, trend or "未知")

    def _vwap_position_to_chinese(self, position: str) -> str:
        """VWAP位置转中文"""
        mapping = {
            "above": "上方",
            "below": "下方",
            "near": "附近",
        }
        return mapping.get(position, position or "未知")

    def _money_flow_to_chinese(self, status: str) -> str:
        """资金流向转中文"""
        mapping = {
            "inflow": "净流入",
            "outflow": "净流出",
            "balanced": "平衡",
            "unknown": "未知",
        }
        return mapping.get(status, status or "未知")

    def _rating_to_chinese(self, rating: str) -> str:
        """评级转中文"""
        mapping = {
            "bullish": "看涨",
            "slightly_bullish": "偏多",
            "neutral": "中性",
            "slightly_bearish": "偏空",
            "bearish": "看跌",
        }
        return mapping.get(rating, rating or "中性")