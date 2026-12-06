# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""服务层——把对话、运行管理与行情查询收成一个对象

HTTP 层（``src/web/server.py``）只做路由与 JSON 编解码，业务判断都在这里：

- 一次对话在后台线程里跑（``RunManager``），接口立刻返回 run；
- 忙时 ``RunBusyError`` 原样向上抛，由 HTTP 层翻成 409——这里不吞也不包装；
- 工具输出经 ``tool_result_payload`` 转成严格 JSON，数字一律来自确定性事实；
- ``health()`` 只读内存与本地库，不发任何网络请求：侧栏状态轮询不能碰行情接口。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from src.conversation.agent import ChatOutcome, EventSink
from src.web.runs import RunManager, RunStore
from src.web.serialize import kline_payload, tool_result_payload

#: 默认落盘位置：`data/runs/<run_id>.json`，与历史列表共用。
DEFAULT_RUNS_ROOT = Path("data/runs")

#: A 股代码固定 6 位数字。
_CODE_PATTERN = re.compile(r"^[0-9]{6}$")

#: K 线最多返回 1000 根；再多的根数前端画不下，也没人看。
MAX_BARS = 1000


class WebService:
    """Web 端的业务门面：一个 Agent、一个 adapter、一个 RunManager。"""

    def __init__(
        self,
        agent: Any,
        adapter: Any,
        runs: Optional[RunManager] = None,
    ):
        self.agent = agent
        self.adapter = adapter
        self.runs = runs if runs is not None else RunManager(RunStore(DEFAULT_RUNS_ROOT))
        # 启动探测的结果；None 表示还没探测过，此时按 agent 的 llm 是否注入推断。
        self._llm_status: Optional[Tuple[bool, bool]] = None

    # -- 对话 ---------------------------------------------------------
    def chat(self, text: str) -> Dict[str, Any]:
        """提交一次对话，立刻返回 run（不阻塞到分析结束）。"""
        message = (text or "").strip()
        if not message:
            raise ValueError("消息不能为空")
        run = self.runs.submit(
            {"text": message},
            lambda sink: self._chat_work(message, sink),
        )
        return run.to_dict()

    def _chat_work(self, message: str, sink: EventSink) -> Dict[str, Any]:
        """后台线程里真正执行的一次对话；返回值即 ``run.result``。"""
        outcome = self.agent.chat_with_trace(message, event_sink=sink)
        return self._result_payload(outcome)

    @staticmethod
    def _result_payload(outcome: ChatOutcome) -> Dict[str, Any]:
        result = outcome.result
        payload = (
            tool_result_payload(outcome.tool, result)
            if result is not None and outcome.tool
            else None
        )
        if result is not None:
            success = bool(result.success)
        else:
            success = outcome.error is None
        return {
            "text": outcome.text,
            "tool": outcome.tool,
            "success": success,
            "payload": payload,
            "error": outcome.error,
        }

    # -- 运行与订阅 ---------------------------------------------------
    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        run = self.runs.get(run_id)
        return run.to_dict() if run is not None else None

    def list_runs(self) -> List[Dict[str, Any]]:
        return self.runs.list()

    def subscribe(self, run_id: str) -> Iterator[Tuple[str, Dict[str, Any]]]:
        return self.runs.subscribe(run_id)

    # -- 会话 ---------------------------------------------------------
    def reset_session(self) -> None:
        self.agent.reset()

    # -- 状态 ---------------------------------------------------------
    def set_llm_status(self, quick_ok: bool, deep_ok: bool) -> None:
        """记录启动时的模型探测结果，覆盖默认的"是否注入"推断。"""
        self._llm_status = (bool(quick_ok), bool(deep_ok))

    def health(self) -> Dict[str, Any]:
        """侧栏状态：只读内存与本地库，不发网络请求。"""
        if self._llm_status is not None:
            quick, deep = self._llm_status
        else:
            quick = getattr(self.agent, "llm", None) is not None
            deep = getattr(self.agent, "deep_llm", None) is not None
        return {
            "ok": True,
            "busy": self.runs.active() is not None,
            "llm": {"quick": bool(quick), "deep": bool(deep)},
            "data": {
                "latest_trading_date": self._latest_trading_date(),
                "stock_count": self._stock_count(),
            },
        }

    def _latest_trading_date(self) -> Optional[str]:
        try:
            value = self.adapter.get_latest_trading_date()
        except Exception:  # noqa: BLE001 - 状态查询不能拖垮页面
            return None
        if value is None:
            return None
        isoformat = getattr(value, "isoformat", None)
        if callable(isoformat):
            return str(isoformat())[:10]
        return str(value)[:10]

    def _stock_count(self) -> Optional[int]:
        """股票数量：优先 list_all_stocks()，否则退回当日市场统计的 total_count。

        真实 adapter（UnifiedDataSource / DuckDBWarehouseAdapter）没有
        list_all_stocks，只有一个分支的话侧栏永远显示不出数量。
        """
        lister = getattr(self.adapter, "list_all_stocks", None)
        if callable(lister):
            try:
                frame = lister()
            except Exception:  # noqa: BLE001 - 状态查询不能拖垮页面
                frame = None
            if frame is not None:
                try:
                    return int(len(frame))
                except TypeError:
                    pass

        stats = getattr(self.adapter, "get_market_statistics", None)
        if not callable(stats):
            return None
        try:
            info = stats() or {}
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(info, dict):
            return None
        for key in ("total_count", "stock_count"):
            value = info.get(key)
            if value is None:
                continue
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
        return None

    # -- 行情 ---------------------------------------------------------
    def kline(self, code: str, bars: int = 250) -> Dict[str, Any]:
        """指定股票的末 ``bars`` 根日线；参数不合法抛 ``ValueError``。"""
        symbol = str(code or "").strip()
        if not _CODE_PATTERN.match(symbol):
            raise ValueError("股票代码必须是 6 位数字")

        try:
            count = int(bars)
        except (TypeError, ValueError):
            raise ValueError("K 线根数必须是整数") from None
        if not 1 <= count <= MAX_BARS:
            raise ValueError(f"K 线根数必须在 1..{MAX_BARS} 之间")

        frame = self.adapter.get_stock_daily(symbol)
        return kline_payload(frame, symbol, self._stock_name(symbol), count)

    def _stock_name(self, code: str) -> str:
        """名称只用于标题；取不到就空串，不能让整个 K 线请求失败。"""
        try:
            info = self.adapter.get_stock_info(code)
        except Exception:  # noqa: BLE001
            return ""
        if not isinstance(info, dict):
            return ""
        name = info.get("name")
        return name if isinstance(name, str) else ("" if name is None else str(name))
