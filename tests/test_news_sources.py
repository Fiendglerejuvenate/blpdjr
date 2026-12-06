"""新闻获取（DeepSeek Search API）测试

覆盖：客户端请求/重试/错误、查询构造、噪音过滤、去重、缓存、聚合层超时与降级。
全部用假 session，不联网、不花钱。
"""

from datetime import date

import pandas as pd
import pytest
import requests

from src.agents.utils import news_sources as ns


class FakeResponse:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code, self._payload, self.text = status, payload or {}, text

    def json(self):
        return self._payload


class FakeSession:
    """按顺序吐出预设响应；预设项是异常则抛出"""

    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


HIT = {
    "title": "中际旭创拟20亿元至40亿元回购A股股份",
    "url": "https://www.stcn.com/a/1.html",
    "snippet": "短摘要",
    "summary": "长摘要",
    "content": "",
    "site_name": "证券时报",
    "site_icon": None,
    "date": "2026-11-22T02:10:00+00:00",
    "authority": 3,
    "rerank_score": 2.3,
}


def _client(session):
    return ns.DeepSeekSearchClient(api_key="k", session=session, retry_wait=0)


def test_search_builds_request_and_parses():
    s = FakeSession(FakeResponse(200, {"results": [HIT]}))
    out = _client(s).search("中际旭创 300308", count=7, ori_question="利好利空")
    assert out == [HIT]
    call = s.calls[0]
    assert call["url"] == "https://api.deepseek.com/v1/tools/search"
    assert call["json"] == {
        "query": "中际旭创 300308",
        "count": 7,
        "ori_question": "利好利空",
        "need_content": False,
    }
    assert call["headers"]["Authorization"] == "Bearer k"


def test_search_retries_once_on_429():
    s = FakeSession(FakeResponse(429, text="rate limited"), FakeResponse(200, {"results": [HIT]}))
    assert _client(s).search("q") == [HIT]
    assert len(s.calls) == 2


def test_search_no_retry_on_auth_error():
    s = FakeSession(FakeResponse(401, text="bad key"))
    with pytest.raises(ns.NewsSearchError):
        _client(s).search("q")
    assert len(s.calls) == 1


def test_search_network_error_raises():
    s = FakeSession(requests.ConnectionError("boom"))
    with pytest.raises(ns.NewsSearchError):
        _client(s).search("q")


def test_from_config(monkeypatch):
    table = {"news.search.provider": "deepseek"}
    monkeypatch.setattr(ns, "_cfg", lambda k, d=None: table.get(k, d))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert ns.DeepSeekSearchClient.from_config() is None            # 三个来源都没 key
    monkeypatch.setenv("LLM_API_KEY", "fallback-key")
    assert ns.DeepSeekSearchClient.from_config().api_key == "fallback-key"
    table["news.search.provider"] = "off"
    assert ns.DeepSeekSearchClient.from_config() is None            # 显式关闭


# ==================== Task 2: 查询构造 / 过滤 / 去重 / 缓存 ====================

def _hit(title, url, date_="2026-11-22T02:10:00+00:00", score=2.3, site="证券时报"):
    return {"title": title, "url": url, "snippet": "短摘要", "summary": "长摘要", "content": "",
            "site_name": site, "site_icon": None, "date": date_, "authority": 3, "rerank_score": score}


REAL = _hit("中际旭创拟20亿元至40亿元回购A股股份", "https://a.com/1")
DUP = _hit("中际旭创(300308.SZ)拟20亿元至40亿元回购A股股份 回购价不", "https://b.com/2", score=2.29)
UNDATED = _hit("易中天集体发声", "https://c.com/3", date_=None)
NOISE = [
    _hit("中际旭创（sz300308）行情走势", "https://quote.eastmoney.com/sz300308.html", score=2.43),
    _hit("深圳证券交易所-个股产品", "https://www.szse.cn/certificate/individual/index.html", score=2.39),
    _hit("中际旭创_个股概览_股票价格_实时行情", "https://x.example.com/p", score=2.16),
    _hit("300308 中际旭创", "https://x.eastmoney.com/300308", score=2.13),
]


@pytest.fixture(autouse=True)
def _no_cache():
    ns.set_news_cache(None)


def test_build_queries():
    assert ns.build_stock_query("中际旭创", "300308", 14, date(2026, 11, 25)) == "中际旭创 300308 lang:zh after:2026-11-11"
    assert ns.build_industry_query("通信", 14, date(2026, 11, 25)) == "通信 板块 行业动态 lang:zh after:2026-11-11"


def test_noise_detection():
    assert [ns.is_noise(h, "中际旭创", "300308") for h in NOISE] == [True, True, True, True]
    assert ns.is_noise(REAL, "中际旭创", "300308") is False


def test_item_shape_and_timezone():
    item = ns.to_news_item(REAL, "中际旭创", "300308")
    assert set(item) == {"title", "content", "source", "publish_time", "url",
                         "date", "authority", "rerank_score"}
    assert item["publish_time"] == "2026-11-22 10:10" and item["source"] == "证券时报"
    assert item["content"] == "长摘要"
    assert ns.to_news_item(UNDATED, "中际旭创", "300308")["publish_time"] == "日期未知"


def test_search_stock_news_filters_dedups_and_sorts(monkeypatch):
    monkeypatch.setattr(ns, "_cfg", lambda k, d=None: {"cache.expire.news_data": 60}.get(k, d))  # max_results 走默认 10
    s = FakeSession(FakeResponse(200, {"results": [*NOISE, DUP, UNDATED, REAL]}))
    out = ns.search_stock_news("300308", "中际旭创", client=_client(s), lookback_days=14)
    assert out["success"] is True and out["news_count"] == 2
    assert [n["url"] for n in out["news"]] == ["https://a.com/1", "https://c.com/3"]
    assert out["news"][0]["publish_time"].startswith("2026-11-22")
    assert "lang:zh after:" in s.calls[0]["json"]["query"] and s.calls[0]["json"]["count"] == 20  # 多取一倍再过滤


def test_all_noise_is_failure_not_exception():
    s = FakeSession(FakeResponse(200, {"results": NOISE}))
    out = ns.search_stock_news("300308", "中际旭创", client=_client(s))
    assert out == {"success": False, "message": "未搜索到有效新闻", "news": []}


def test_dedup_merges_lowercase_code_and_site_suffix():
    """标题取自 2026-11-25 对 300308 的真实搜索结果"""
    a = ns.to_news_item(_hit("中际旭创（sz300308）拟20亿元至40亿元回购A股股份", "https://p.com/1", score=2.2), "中际旭创", "300308")
    b = ns.to_news_item(_hit("中际旭创(300308.SZ)拟20亿元至40亿元回购A股股份 回购价不", "https://q.com/2", score=2.4), "中际旭创", "300308")
    c = ns.to_news_item(_hit("“易中天”集体发声！", "https://r.com/3"), "中际旭创", "300308")
    d = ns.to_news_item(_hit("“易中天”集体发声！ - - 金融时报", "https://s.com/4"), "中际旭创", "300308")
    assert [i["url"] for i in ns.dedup([a, b, c, d])] == ["https://q.com/2", "https://r.com/3"]


def test_empty_results_is_failure():
    s = FakeSession(FakeResponse(200, {"results": []}))
    out = ns.search_stock_news("300308", "中际旭创", client=_client(s))
    assert out["success"] is False and out["news"] == []


def test_api_error_degrades_to_failure():
    s = FakeSession(FakeResponse(401, text="bad key"))
    out = ns.search_stock_news("300308", "中际旭创", client=_client(s))
    assert out["success"] is False and "401" in out["message"]


def test_cache_hit_skips_network():
    from src.utils.cache import MemoryCache
    s = FakeSession(FakeResponse(200, {"results": [REAL]}))
    ns.set_news_cache(MemoryCache(default_ttl=60))
    client = _client(s)
    ns.search_stock_news("300308", "中际旭创", client=client)
    ns.search_stock_news("300308", "中际旭创", client=client)
    assert len(s.calls) == 1


# ==================== Task 3: 公告分级 / 研报摘要 ====================

import akshare as akshare

from src.agents.utils import analyst_tools as at

TODAY = pd.Timestamp.now().normalize()


def test_notice_priority_substring_and_buyback(monkeypatch):
    df = pd.DataFrame({
        "公告标题": ["关于回购股份方案的公告", "三季度报告全文", "董事会决议公告", "关于变更审计机构的公告"],
        "公告类型": ["回购预案", "三季度报告全文", "董事会决议公告", "审计机构变更"],
        "公告日期": [TODAY] * 4,
    })
    monkeypatch.setattr(akshare, "stock_individual_notice_report", lambda security: df)
    out = at.get_notice_summary("300308")
    assert [n["type"] for n in out["high_priority"]] == ["回购预案", "审计机构变更"]
    assert [n["type"] for n in out["medium_priority"]] == ["三季度报告全文", "董事会决议公告"]
    assert out["low_count"] == 0


def test_report_summary_labels_eps_year_and_trend(monkeypatch):
    recent = pd.date_range("2026-10-01", periods=4)      # 距今天不到 90 天
    previous = pd.date_range("2026-07-01", periods=6)    # 落在 90~180 天之前这一档
    df = pd.DataFrame({
        "日期": recent.append(previous),
        "东财评级": ["买入"] * 10,
        "盈利预测-收益-2026-12-31": [29.0, 29.4, 29.8, 30.0] + [28.0] * 6,
        "报告名称": ["r"] * 10, "机构": ["i"] * 10,
    })
    monkeypatch.setattr(akshare, "stock_research_report_em", lambda symbol: df)
    out = at.get_report_summary("300308")
    assert out["count"] == 4 and out["consensus_eps"] == 29.6 and out["consensus_eps_year"] == "2026"
    assert out["attention_trend"] == "减少"


# ==================== Task 4: 聚合层（并行 + 超时 + 换源） ====================

import time


def _ok_news(code, stock_name="", lookback_days=None, client=None, use_cache=True):
    time.sleep(0.3)
    return {"success": True, "news_count": 1, "news": [{"title": "t"}]}


def test_multi_source_runs_in_parallel(monkeypatch):
    slow = lambda *a, **k: (time.sleep(0.3), {"success": True})[1]
    monkeypatch.setattr(ns, "search_stock_news", _ok_news)
    monkeypatch.setattr(ns, "search_industry_news", lambda *a, **k: (time.sleep(0.3), {"success": True})[1])
    monkeypatch.setattr(at, "get_notice_summary", slow)
    monkeypatch.setattr(at, "get_report_summary", slow)
    t0 = time.time()
    out = at.get_multi_source_news_data("000001", "测试股份", "通信", search_client=object())
    assert set(out) == {"code", "name", "news", "industry", "notices", "reports", "data_completeness"}
    assert out["data_completeness"] == 3 and out["industry"]["success"] is True
    assert time.time() - t0 < 0.9          # 四个源串行至少 1.2s


def test_slow_source_times_out(monkeypatch):
    hang = lambda *a, **k: (time.sleep(2.0), {"success": True})[1]
    monkeypatch.setattr(ns, "search_stock_news", _ok_news)
    monkeypatch.setattr(at, "get_notice_summary", lambda code, days=30: {"success": True})
    monkeypatch.setattr(at, "get_report_summary", hang)
    t0 = time.time()
    out = at.get_multi_source_news_data("000001", "测试股份", "", search_client=None, timeout=0.5)
    assert time.time() - t0 < 1.5
    assert out["reports"]["success"] is False and "超时" in out["reports"]["message"]
    assert out["notices"]["success"] is True and out["data_completeness"] == 2   # news + notices


def test_unconfigured_search_degrades(monkeypatch):
    monkeypatch.setattr(ns.DeepSeekSearchClient, "from_config", classmethod(lambda cls: None))
    monkeypatch.setattr(at, "get_notice_summary", lambda code, days=30: {"success": False})
    monkeypatch.setattr(at, "get_report_summary", lambda code, days=90: {"success": False})
    out = at.get_multi_source_news_data("000001", "测试股份", "")          # 不传 client → from_config → None
    assert out["news"]["success"] is False and "未配置" in out["news"]["message"]
    assert out["data_completeness"] == 0
    assert "weibo" not in out and "tavily_supplement" not in out


def test_old_sources_removed():
    for name in ("get_news_data", "get_akshare_news_data", "get_weibo_sentiment"):
        assert not hasattr(at, name), name


# ==================== Task 5: 新闻分析师适配 ====================

from tests.fakes import CapturingLLM, FakeAdapter
from src.agents.analysts.news_analyst import NewsAnalyst

REPLY = ('```json\n{"overall_sentiment":"neutral","overall_score":55,"confidence":0.6,'
         '"dimension_scores":{},"key_events":[],"risk_factors":[],"catalysts":[],"summary":"x"}\n```')
MULTI = {
    "code": "000001", "name": "测试股份", "data_completeness": 3,
    "news": {"success": True, "news_count": 1,
             "news": [{"title": "测试股份拟回购", "content": "c", "source": "证券时报",
                       "publish_time": "2026-11-22 10:10"}]},
    "industry": {"success": True, "industry": "通信", "news_count": 1,
                 "news": [{"title": "通信板块景气度回升", "content": "c", "source": "上海证券报",
                           "publish_time": "2026-11-23 09:00"}]},
    "notices": {"success": False}, "reports": {"success": False},
}


class _AdapterWithIndustry(FakeAdapter):
    def get_stock_info(self, code, date_=None):
        return {**super().get_stock_info(code, date_), "industry": "通信"}


def test_news_analyst_prompt_has_industry_and_no_weibo(monkeypatch):
    import src.agents.analysts.news_analyst as mod
    captured = {}

    def fake_multi(code, stock_name="", industry="", **kwargs):
        captured["industry"] = industry
        return MULTI

    monkeypatch.setattr(mod, "get_multi_source_news_data", fake_multi)
    llm = CapturingLLM(REPLY)
    result = NewsAnalyst("x", llm, _AdapterWithIndustry()).execute(
        {"stock_code": "000001", "stock_name": "测试股份"}
    )
    prompt = llm.prompts[0]
    assert captured["industry"] == "通信"
    assert "行业动态" in prompt and "通信板块景气度回升" in prompt
    assert "微博" not in prompt and "补充搜索" not in prompt
    assert "强相关" not in prompt          # 标签随 relevance 一起删除
    assert "数据完整度**: 3/3" in result.content
    assert result.metadata["score"] == 55


def test_rule_score_counts_buyback_and_ignores_weibo():
    data = {"notices": {"success": True, "high_priority": [{"type": "回购预案"}, {"type": "审计机构变更"}]},
            "reports": {"success": False}, "weibo": {"success": True, "score": 1.0}}
    assert NewsAnalyst("x", None)._calculate_rule_base_score(data) == 51   # 50 + 5 - 4；微博不再计分


def test_noise_detection_portal_titles_from_live_results():
    """标题取自 2026-11-25 真实搜索结果（count=20 时混进来的门户页）"""
    assert ns.is_noise(_hit("中际旭创(sz300308)", "https://x.com/1"), "中际旭创", "300308")
    assert ns.is_noise(
        _hit("中际旭创(sz300308)股票价格_股票实时行情_走势图-新浪财经", "https://x.com/2"),
        "中际旭创", "300308",
    )
    assert ns.is_noise(
        _hit("中际旭创(03308)公司概况_港股行情_同花顺金融网", "https://x.com/3"),
        "中际旭创", "300308",
    )
    assert not ns.is_noise(
        _hit("完成近50亿元回购两个月，中际旭创再推最高40亿元回购方案", "https://x.com/4"),
        "中际旭创", "300308",
    )


def test_site_homepage_is_noise():
    homepage = _hit("e公司，上市公司资讯第一平台。最新、最快、最有价值的上市公司快讯", "https://www.stcn.com/")
    assert ns.is_noise(homepage, "中际旭创", "300308")
    assert not ns.is_noise(REAL, "中际旭创", "300308")   # /a/1.html 是文章页


def test_news_item_has_no_relevance_and_sorted_by_date():
    """relevance 已删除：排序改为日期优先，rerank_score 只在同日做次级排序"""
    late = _hit("中际旭创披露新订单", "https://a.com/1", date_="2026-11-24T01:00:00+00:00", score=2.0)
    early = _hit("中际旭创发布回购进展", "https://b.com/2", date_="2026-11-18T01:00:00+00:00", score=2.6)
    undated = _hit("光模块行业景气度跟踪", "https://c.com/3", date_=None, score=2.9)
    s = FakeSession(FakeResponse(200, {"results": [early, undated, late]}))
    items = ns.search_stock_news("300308", "中际旭创", client=_client(s))["news"]

    assert [i["url"] for i in items] == ["https://a.com/1", "https://b.com/2", "https://c.com/3"]
    assert all("relevance" not in i for i in items)


def test_same_day_sorted_by_rerank():
    same_day = "2026-11-22T02:00:00+00:00"
    low = _hit("中际旭创获机构调研", "https://a.com/1", date_=same_day, score=2.0)
    high = _hit("中际旭创再推回购方案", "https://b.com/2", date_=same_day, score=2.8)
    s = FakeSession(FakeResponse(200, {"results": [low, high]}))
    items = ns.search_stock_news("300308", "中际旭创", client=_client(s))["news"]

    assert [i["url"] for i in items] == ["https://b.com/2", "https://a.com/1"]


def test_sort_handles_missing_score_and_bad_date():
    """日期非法与 rerank_score 缺失都不能让排序抛 TypeError"""
    bad_date = _hit("中际旭创订单跟踪", "https://a.com/1", date_="not-a-date", score=2.9)
    no_score = _hit("中际旭创回购进展", "https://b.com/2", date_="not-a-date", score=None)
    s = FakeSession(FakeResponse(200, {"results": [no_score, bad_date]}))
    items = ns.search_stock_news("300308", "中际旭创", client=_client(s))["news"]

    assert [i["url"] for i in items] == ["https://a.com/1", "https://b.com/2"]
