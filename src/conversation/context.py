# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
Agent上下文管理

管理对话状态和分析历史
"""

from typing import Dict, Any, Optional, List
from datetime import datetime
from dataclasses import dataclass, field


@dataclass
class AnalysisRecord:
    """分析记录"""
    code: str
    name: str
    timestamp: datetime
    depth: str = "standard"
    score: float = 0.0
    result: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ScreenRecord:
    """选股记录"""
    strategy: str
    conditions: Dict[str, Any]
    stocks: List[Dict[str, Any]]
    timestamp: datetime


class AgentContext:
    """
    Agent上下文管理

    管理对话过程中的状态信息，包括：
    - 已分析的股票记录
    - 当前讨论的股票
    - 选股结果缓存
    - 对话历史
    """

    def __init__(self, max_history: int = 10):
        """
        初始化上下文

        Args:
            max_history: 最大历史记录数
        """
        self.max_history = max_history

        # 分析记录
        self._analysis_records: Dict[str, AnalysisRecord] = {}

        # 选股记录
        self._screen_records: List[ScreenRecord] = []

        # 当前股票
        self._current_stock: Optional[str] = None

        # 对话轮次
        self._turn_count: int = 0

        # 最近的筛选结果
        self._last_screen_result: Optional[List[Dict]] = None

    def add_analysis(
        self,
        code: str,
        name: str,
        result: Dict[str, Any],
        depth: str = "standard"
    ):
        """
        添加分析记录

        Args:
            code: 股票代码
            name: 股票名称
            result: 分析结果
            depth: 分析深度
        """
        score = 0
        if result.get("context"):
            score = result["context"].scores.get("overall_score", 0)

        record = AnalysisRecord(
            code=code,
            name=name,
            timestamp=datetime.now(),
            depth=depth,
            score=score,
            result=result
        )

        self._analysis_records[code] = record
        self._current_stock = code

        # 限制历史数量
        if len(self._analysis_records) > self.max_history:
            # 删除最旧的记录
            sorted_keys = sorted(
                self._analysis_records.keys(),
                key=lambda k: self._analysis_records[k].timestamp
            )
            for key in sorted_keys[:-self.max_history]:
                del self._analysis_records[key]

    def add_screen_result(
        self,
        strategy: str,
        conditions: Dict[str, Any],
        stocks: List[Dict[str, Any]]
    ):
        """
        添加选股结果

        Args:
            strategy: 使用的策略
            conditions: 筛选条件
            stocks: 筛选结果股票列表
        """
        record = ScreenRecord(
            strategy=strategy,
            conditions=conditions,
            stocks=stocks,
            timestamp=datetime.now()
        )

        self._screen_records.append(record)
        self._last_screen_result = stocks

        # 限制数量
        if len(self._screen_records) > 5:
            self._screen_records = self._screen_records[-5:]

    def get_analysis(self, code: str) -> Optional[AnalysisRecord]:
        """
        获取分析记录

        Args:
            code: 股票代码

        Returns:
            分析记录，不存在则返回None
        """
        return self._analysis_records.get(code)

    def get_current_stock(self) -> Optional[str]:
        """获取当前讨论的股票代码"""
        return self._current_stock

    def get_current_analysis(self) -> Optional[AnalysisRecord]:
        """获取当前股票的分析记录"""
        if self._current_stock:
            return self._analysis_records.get(self._current_stock)
        return None

    def get_last_screen_result(self) -> Optional[List[Dict]]:
        """获取最近的筛选结果"""
        return self._last_screen_result

    def get_recent_stocks(self, n: int = 3) -> List[str]:
        """
        获取最近分析的股票代码

        Args:
            n: 数量

        Returns:
            股票代码列表
        """
        sorted_records = sorted(
            self._analysis_records.values(),
            key=lambda r: r.timestamp,
            reverse=True
        )
        return [r.code for r in sorted_records[:n]]

    def increment_turn(self):
        """增加对话轮次"""
        self._turn_count += 1

    @property
    def turn_count(self) -> int:
        """获取对话轮次"""
        return self._turn_count

    def has_analyzed(self, code: str) -> bool:
        """
        检查是否已分析过

        Args:
            code: 股票代码

        Returns:
            是否已分析
        """
        return code in self._analysis_records

    def get_context_summary(self) -> str:
        """
        获取上下文摘要

        Returns:
            上下文摘要文本
        """
        lines = []

        # 当前股票
        if self._current_stock:
            record = self._analysis_records.get(self._current_stock)
            if record:
                lines.append(f"当前股票: {record.name}({record.code})")

        # 最近分析
        recent = self.get_recent_stocks(3)
        if recent:
            names = []
            for code in recent:
                r = self._analysis_records.get(code)
                if r:
                    names.append(f"{r.name}({code})")
            if names:
                lines.append(f"最近分析: {', '.join(names)}")

        # 筛选结果
        if self._last_screen_result:
            lines.append(f"筛选结果: {len(self._last_screen_result)}只股票")

        lines.append(f"对话轮次: {self._turn_count}")

        return "\n".join(lines)

    def clear(self):
        """清空上下文"""
        self._analysis_records.clear()
        self._screen_records.clear()
        self._current_stock = None
        self._turn_count = 0
        self._last_screen_result = None