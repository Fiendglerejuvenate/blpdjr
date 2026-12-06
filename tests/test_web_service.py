"""服务层契约测试（Task 5）

覆盖四件事：
1. 对话落到 run 上，result 形状固定（text/tool/success/payload/error）
2. 空消息被拒
3. K 线校验参数并返回末 N 根
4. health 的 LLM 状态可被启动探测覆盖；reset 落到 agent
"""

import pytest

from src.web.runs import RunManager, RunStore
from src.web.service import WebService
from tests.fakes import FakeAdapter, FakeChatAgent


def test_chat_returns_run_with_payload(tmp_path):
    agent = FakeChatAgent()
    service = WebService(agent, FakeAdapter(), runs=RunManager(RunStore(tmp_path / "runs")))
    run = service.chat("分析 000001")
    service.runs.join(run["id"], 5)
    detail = service.get_run(run["id"])
    assert agent.calls == ["分析 000001"]
    assert detail["result"] == {"text": "回复 分析 000001", "tool": "get_market_overview",
                                "success": True, "payload": {"success": True, "message": "", "tool": "get_market_overview",
                                                              "kind": "generic", "raw": {"x": 1}, "text": "回复 分析 000001"},
                                "error": None}


def test_chat_rejects_blank_text(tmp_path):
    with pytest.raises(ValueError):
        WebService(FakeChatAgent(), FakeAdapter(), runs=RunManager(RunStore(tmp_path / "runs"))).chat("   ")


def test_kline_validates_and_returns_bars():
    adapter = FakeAdapter()
    service = WebService(FakeChatAgent(), adapter)
    payload = service.kline("000001", bars=50)
    daily = adapter.get_stock_daily("000001")
    assert len(payload["bars"]) == 50 and payload["name"] == "测试股份"
    # 必须是「末」50 根：最后一根就是最新交易日，且收盘价与源数据一致
    assert payload["bars"][-1]["date"] == str(daily["date"].max().date())
    assert payload["bars"][-1]["close"] == pytest.approx(float(daily["close"].iloc[-1]))
    assert payload["bars"][0]["date"] == str(daily["date"].iloc[-50].date())
    with pytest.raises(ValueError):
        service.kline("abc")


def test_health_and_llm_status(tmp_path):
    service = WebService(FakeChatAgent(), FakeAdapter(), runs=RunManager(RunStore(tmp_path / "runs")))
    health = service.health()
    assert health["llm"] == {"quick": True, "deep": False}
    assert health["busy"] is False
    assert health["data"]["latest_trading_date"] == str(FakeAdapter().get_stock_daily("000001")["date"].max().date())
    assert health["data"]["stock_count"] is None      # FakeAdapter 没有 list_all_stocks，也没有统计
    service.set_llm_status(False, True)
    assert service.health()["llm"] == {"quick": False, "deep": True}


def test_health_stock_count_falls_back_to_market_statistics():
    """真实 adapter（UnifiedDataSource）没有 list_all_stocks，只有市场统计。"""

    class StatsOnlyAdapter(FakeAdapter):
        def get_market_statistics(self):
            return {"total_count": 5202}

    service = WebService(FakeChatAgent(), StatsOnlyAdapter())
    assert service.health()["data"]["stock_count"] == 5202


def test_reset_session_resets_agent(tmp_path):
    agent = FakeChatAgent()
    WebService(agent, FakeAdapter(), runs=RunManager(RunStore(tmp_path / "runs"))).reset_session()
    assert agent.reset_count == 1
