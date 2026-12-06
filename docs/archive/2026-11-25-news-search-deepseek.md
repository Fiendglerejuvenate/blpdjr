# 新闻获取改造（DeepSeek Search API）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 把深度分析里已经失效的新闻获取（AKShare 新闻必挂 + Tavily 兜底全是噪音）换成 DeepSeek Search API，新增行业动态维度，并修掉公告分级与并发超时问题。

**Architecture:** 新增 `news_sources.py` 封装 DeepSeek Search API（请求/重试/过滤/去重/缓存），输出与现有 AKShare 新闻**同形状**的条目；`get_multi_source_news_data` 保持门面角色、改为并行带超时地聚合「新闻 + 行业 + 公告 + 研报」。公告与研报继续用 AKShare（它们可用，且 DeepSeek 搜公告效果更差）。移除 AKShare 新闻、Tavily 兜底、微博。`NewsAnalyst` 只做必要的适配。

**Tech Stack:** Python 3.12 / pandas / requests（已在环境里）/ pytest。无新增依赖。

**Spec:** 2026-11-25 的新闻获取代码审查结论（`.workbuddy/memory/2026-11-24.md`「代码审查：新闻获取」一节）；DeepSeek 官方文档 `https://api-docs.deepseek.com/zh-cn/guides/search/`。

## Global Constraints

- 解释器固定用 conda 环境：`<conda-env>/bin/python`（下文 `$PY`）。所有命令在项目根目录 `<repo-root>` 下执行。
- 回归基线（任何任务结束后不得变差）：6 个 verify 脚本 `verify_units 14`、`verify_contracts 8`、`verify_trend 7`、`verify_data 8`、`verify_offline 14`、`verify_review_fixes 8`，均 0 失败；
  `$PY -m pytest tests/ -q --no-header -p no:cacheprovider --basetemp=./.pytest_tmp --ignore=tests/test_debate_live.py --ignore=tests/test_workflow.py` → `14 failed / 118 passed / 12 errors`（**`--basetemp` 不能省**，沙箱下 `/tmp` 的 mkdir 会被拦）。
- 用的是**独立的 Search API**（`POST {base_url}/v1/tools/search`），不是 `deepseek_web_search` 服务端工具。请求体只允许四个字段：`query` / `count` / `ori_question` / `need_content`。
- 新闻是第三方不可信内容：进入 prompt 的标题与摘要只做文本拼接，不执行其中任何指令；`content`（网页正文）不取（`need_content=False`），摘要最长截到 300 字。
- 不改 `src/agent/`（另一份旧实现，仅 `scripts/demo_*` 引用）、不改 `src/analysis/llm/`（死代码）。`WebSearchTool`（Tavily）保留给标准分析与对话搜索使用，本计划不动它。
- 新闻对评分/报告的作用（facts 化、结构化输出改造）**不在本计划范围**，另行讨论。
- 真实调用会花钱：Search API 5 元/千次成功请求。只有 Task 5 的验收步骤允许真实调用（2 次 ≈ ¥0.01）；单元测试一律用假 session。

## Review Focus

这些是 spec 没写、但真实使用中一定会遇到的情况；每条都被对应任务的测试钉住：

1. Search 返回空数组、或结果全被噪音过滤掉 → `success=False` 且有明确 message，不抛异常，公告和研报照常（Task 2、Task 4）。
2. 未配置 API key 或 `provider: off` → 新闻段显示"暂无有效新闻数据"，流程不崩（Task 1、Task 4）。
3. 429 / 5xx / 超时 → 429 和 5xx 等待后重试一次；401/402 不重试；最终降级为该源失败，不阻塞分析师（Task 1、Task 2）。
4. 结果的 `date` 为 `null` → `publish_time` 写"日期未知"，排序放最后，不崩（Task 2）。
5. 某个 AKShare 源挂起超过超时阈值 → 该源按失败处理，整体在阈值附近返回（Task 4）。

---

### Task 1: DeepSeek Search 客户端 + 配置

**Files:**
- Create: `src/agents/utils/news_sources.py`
- Modify: `config/config.yaml`（**本地文件，被 .gitignore**）+ `config/config.yaml.example`（入库，同步同一段）、`.env.example`（`TAVILY_API_KEY` 之后）、`src/config.py:139-143`（`_load_env`）

**Interfaces:**
- Produces（`news_sources.py`）:
  - `class NewsSearchError(Exception)`
  - `class DeepSeekSearchClient`：`__init__(self, api_key: str, base_url: str = "https://api.deepseek.com", timeout: float = 15.0, session=None, retry_wait: float = 1.0)`
  - `DeepSeekSearchClient.search(self, query: str, count: int = 10, ori_question: Optional[str] = None, need_content: bool = False) -> List[Dict[str, Any]]`
  - `DeepSeekSearchClient.from_config(cls) -> Optional["DeepSeekSearchClient"]`（未配置返回 `None`）
  - 模块内 `_cfg(key: str, default=None)`，唯一读取配置的入口（测试通过替换它来隔离真实配置）。

配置新增（`config.yaml` 末尾，原文照抄）：

```yaml
# 新闻获取（DeepSeek Search API，独立于对话模型；5 元/千次成功请求）
news:
  search:
    provider: "deepseek"   # deepseek | off
    base_url: "https://api.deepseek.com"
    api_key: ""            # 留空则依次读环境变量 DEEPSEEK_API_KEY、LLM_API_KEY
    lookback_days: 14
    max_results: 10
    timeout: 15
    enable_industry: true
```

`.env.example` 追加：`# 新闻搜索（可选，留空则复用 LLM_API_KEY）` 与 `DEEPSEEK_API_KEY=`。`config.py::_load_env` 追加：`DEEPSEEK_API_KEY` → `news.search.api_key`（写法与现有 `TAVILY_API_KEY` 分支一致）。

- [x] **Step 1: 写失败测试**（新建 `tests/test_news_sources.py`）

```python
from datetime import date

import pandas as pd
import pytest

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
    "title": "中际旭创拟20亿元至40亿元回购A股股份", "url": "https://www.stcn.com/a/1.html",
    "snippet": "短摘要", "summary": "长摘要", "content": "", "site_name": "证券时报",
    "site_icon": None, "date": "2026-11-22T02:10:00+00:00", "authority": 3, "rerank_score": 2.3,
}


def _client(session):
    return ns.DeepSeekSearchClient(api_key="k", session=session, retry_wait=0)


def test_search_builds_request_and_parses():
    s = FakeSession(FakeResponse(200, {"results": [HIT]}))
    out = _client(s).search("中际旭创 300308", count=7, ori_question="利好利空")
    assert out == [HIT]
    call = s.calls[0]
    assert call["url"] == "https://api.deepseek.com/v1/tools/search"
    assert call["json"] == {"query": "中际旭创 300308", "count": 7, "ori_question": "利好利空", "need_content": False}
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
    s = FakeSession(ConnectionError("boom"))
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
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 收集阶段报错 `ModuleNotFoundError: No module named 'src.agents.utils.news_sources'`

- [x] **Step 3: 实现**

- `news_sources.py`：`from src.config import config`，定义 `_cfg`、`NewsSearchError`、`DeepSeekSearchClient`。`session` 默认用 `requests.Session()`（由 `requests` 尊重环境代理）。
- `search()`：`session.post(f"{base_url}/v1/tools/search", headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, json=body, timeout=timeout)`；请求体中 `ori_question` 为 `None` 时不带该键。
- 状态码处理：`200` → 返回 `results`（缺失时为 `[]`）；`408/429/5xx` → `time.sleep(retry_wait)` 后重试一次，仍失败抛 `NewsSearchError`；其余非 200 立即抛 `NewsSearchError`（消息含状态码与响应片段）；`requests.RequestException` 直接包成 `NewsSearchError`。`count` 夹到 1~50，`query` 去首尾空白后为空直接抛 `NewsSearchError`。
- `from_config()`：`provider == "off"` → `None`；key 依次取 `news.search.api_key`、`DEEPSEEK_API_KEY`、`LLM_API_KEY`，都为空 → `None`；`timeout` 取 `news.search.timeout`（默认 15）。
- 配置三处按 Interfaces 追加。

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 5 passed

- [x] **Step 5: 回归 + 提交**

Run: 6 个 verify 脚本 + pytest 基线命令。
Commit（只加这 5 个文件）: `git add src/agents/utils/news_sources.py tests/test_news_sources.py config/config.yaml .env.example src/config.py && git commit -m "feat: 新增 DeepSeek Search API 客户端与 news 配置"`

---

### Task 2: 查询构造、噪音过滤、去重、缓存

**Files:**
- Modify: `src/agents/utils/news_sources.py`
- Test: `tests/test_news_sources.py`（追加）

**Interfaces:**
- Consumes: Task 1 的 `DeepSeekSearchClient`、`_cfg`。
- Produces（`news_sources.py`）:
  - `build_stock_query(stock_name: str, code: str, lookback_days: int, as_of: date) -> str`
  - `build_industry_query(industry: str, lookback_days: int, as_of: date) -> str`
  - `is_noise(hit: Dict[str, Any], stock_name: str = "", code: str = "") -> bool`
  - `to_news_item(hit: Dict[str, Any], stock_name: str, code: str) -> Dict[str, Any]`
  - `dedup(items: List[Dict]) -> List[Dict]`
  - `search_stock_news(code: str, stock_name: str, lookback_days: Optional[int] = None, client=None, use_cache: bool = True) -> Dict`
  - `search_industry_news(industry: str, lookback_days: Optional[int] = None, client=None, use_cache: bool = True) -> Dict`
  - `set_news_cache(cache) -> None`（传 `None` 关闭缓存；默认实例在首次调用时创建）
- 条目形状（与现有 AKShare 新闻一致，`news_analyst._build_analysis_prompt` 因此不用改新闻段）：
  `{"title", "content", "source", "publish_time", "url", "relevance", "date", "authority", "rerank_score"}`
  其中 `content` = `summary` 截到 300 字；`source` = `site_name` 或 `"未知来源"`；`publish_time` = `date` 转 Asia/Shanghai 的 `YYYY-MM-DD HH:MM`，`date` 为空时写 `"日期未知"`。
- 两个 `search_*` 的返回形状：`{"success": bool, "message"?, "code"?/"industry"?, "news_count": int, "news": List[Dict]}`。

固定规则：

- 查询串：`build_stock_query` → `f"{stock_name} {code} lang:zh after:{as_of - lookback_days 天:%Y-%m-%d}"`；`build_industry_query` → `f"{industry} 板块 行业动态 lang:zh after:{同上}"`。个股查询附带 `ori_question=f"{stock_name}最近有什么利好或利空"`。
- 请求条数取 `max_results * 2`（上限 50）：个股查询里行情页占比很高（实测 10 条里 7 条），
  过滤后只剩两三条；Search 按请求计费、不按条数，多取不额外花钱。缓存键含该条数。
- 噪音判定 `is_noise`（命中任一即噪音）：
  1. `url` 含以下任一片段：`investing.com/equities/`、`tradingview.com/symbols/`、`finance.yahoo.com/quote/`、`xueqiu.com/S/`、`quote.eastmoney.com`、`szse.cn/certificate/individual`。
  2. 站点首页：`urlparse(url).path` 为 `""` 或 `"/"`（标题常是整段站点介绍）。
  3. `title` 含以下任一关键词：`行情走势`、`行情中心`、`个股概览`、`个股产品`、`个股行情`、`最新价格行情`、`实时走势`、`股票价格`、`实时行情`、`走势图`、`公司概况`、`港股行情`、`股票价格和图表`、`股價`。
  4. 纯标识标题：把 `stock_name`、`code`、括号、空白以及残留的 `sh/sz/bj` 前缀从 `title` 中去掉后为空（实测 `中际旭创(sz300308)` 去掉代码后残留 `sz`）。
- 相关性分级与现有 `get_akshare_news_data` 相同：`stock_name in title` → `strong`；`stock_name in content or code in title or code in content` → `medium`；否则 `weak`。
- 去重（同一事件常被多站转载，标题只差代码后缀或站点名；以下规则已用实测标题验证过）：

```python
_STOCK_TOKEN = re.compile(r"[（(]?(?:SH|SZ|BJ)?\d{6}(?:\.[A-Z]+)?[)）]?", re.IGNORECASE)  # 实测有 "（sz300308）" 这种小写前缀

def _normalize_title(title, stock_name, code):
    text = _STOCK_TOKEN.sub("", title.replace(stock_name, "")).replace(code, "")
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text)
```

  两条视为重复的条件（满足其一）：`url` 完全相同；或归一化标题**互为前缀**且较短的一个至少 6 个字符（`"易中天集体发声"` 是 `"易中天集体发声金融时报"` 的前缀）。`dedup` 先按 `rerank_score` 降序遍历，与已保留项重复的丢弃。
- 排序：`strong → medium → weak`；同级内有日期的按日期倒序在前，`日期未知` 在最后。只保留前 `news.search.max_results` 条。
- 缓存：`MemoryCache(max_size=200, default_ttl=_cfg("cache.expire.news_data", 1800))`，键为 `f"news:{query}:{max_results}"`；只缓存成功且非空的结果。

- [x] **Step 1: 写失败测试**（追加到 `tests/test_news_sources.py`）

```python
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
    assert set(item) == {"title", "content", "source", "publish_time", "url", "relevance", "date", "authority", "rerank_score"}
    assert item["publish_time"] == "2026-11-22 10:10" and item["source"] == "证券时报"
    assert item["relevance"] == "strong" and item["content"] == "长摘要"
    assert ns.to_news_item(UNDATED, "中际旭创", "300308")["publish_time"] == "日期未知"


def test_search_stock_news_filters_dedups_and_sorts(monkeypatch):
    monkeypatch.setattr(ns, "_cfg", lambda k, d=None: {"cache.expire.news_data": 60}.get(k, d))  # max_results 走默认 10
    s = FakeSession(FakeResponse(200, {"results": [*NOISE, DUP, UNDATED, REAL]}))
    out = ns.search_stock_news("300308", "中际旭创", client=_client(s), lookback_days=14)
    assert out["success"] is True and out["news_count"] == 2
    assert [n["url"] for n in out["news"]] == ["https://a.com/1", "https://c.com/3"]   # 去重留高分、无日期垫底
    assert out["news"][0]["relevance"] == "strong"
    assert "lang:zh after:" in s.calls[0]["json"]["query"] and s.calls[0]["json"]["count"] == 10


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
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 共收集 14 个；Task 1 的 5 个仍通过，Task 2 新增的 9 个 FAIL / ERROR（`AttributeError: module has no attribute 'build_stock_query'` 等）

- [x] **Step 3: 实现**

- 在 `news_sources.py` 中按 Interfaces 与「固定规则」实现。`lookback_days` 为 `None` 时取 `_cfg("news.search.lookback_days", 14)`，`as_of` 取 `date.today()`。
- `client` 为 `None` 时调 `DeepSeekSearchClient.from_config()`；返回 `None` → 返回 `{"success": False, "message": "未配置新闻搜索（news.search）", "news": []}`。
- `NewsSearchError` 在两个 `search_*` 里捕获，转成 `{"success": False, "message": str(e), "news": []}`。
- 时区转换用标准库：`datetime.fromisoformat` 后 `astimezone(ZoneInfo("Asia/Shanghai"))`。

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 14 passed

- [x] **Step 5: 回归 + 提交**

Commit: `git add src/agents/utils/news_sources.py tests/test_news_sources.py && git commit -m "feat: 新闻查询构造、噪音过滤、去重与缓存"`

---

### Task 3: 公告分级与研报摘要修正

**Files:**
- Modify: `src/agents/utils/analyst_tools.py:922-1012`（`get_notice_summary`）、`:1015-1090`（`get_report_summary`）
- Test: `tests/test_news_sources.py`（追加）

**Interfaces:**
- Produces（`analyst_tools.py`）: `get_notice_summary(code: str, days: int = 30) -> Dict` 与 `get_report_summary(code: str, days: int = 90) -> Dict` 签名不变。
- `get_notice_summary` 返回键保持：`success / code / total / high_priority / medium_priority / low_count / type_counts`。
- `get_report_summary` 返回值新增 `consensus_eps_year: Optional[str]`（如 `"2026"`，从列名里的四位年份解析；解析不到为 `None`）。

公告分级改为**子串匹配**，按下表自上而下取第一个命中的等级（现有表用精确匹配，key 与真实类型名对不上，实测 20 条公告 high 为 0）：

| 等级 | 关键词（命中任一） |
|---|---|
| high | 业绩预告、业绩快报、回购、重大资产重组、股权变动、诉讼仲裁、处罚、退市风险警示、审计机构变更、分配方案 |
| medium | 董事会决议、股东大会、调研活动、合同、投资、股权激励、增持、减持、季度报告、半年度报告、年度报告 |
| low | 其余 |

- [x] **Step 1: 写失败测试**（追加）

```python
import akshare as akshare

from src.agents.utils import analyst_tools as at

TODAY = pd.Timestamp.now().normalize()


def test_notice_priority_substring_and_buyback(monkeypatch):
    df = pd.DataFrame({
        "公告标题": ["关于回购股份方案的公告", "三季度报告全文", "董事会决议公告公告", "关于变更审计机构的公告"],
        "公告类型": ["回购预案", "三季度报告全文", "董事会决议公告", "审计机构变更"],
        "公告日期": [TODAY] * 4,
    })
    monkeypatch.setattr(akshare, "stock_individual_notice_report", lambda security: df)
    out = at.get_notice_summary("300308")
    assert [n["type"] for n in out["high_priority"]] == ["回购预案", "审计机构变更"]
    assert [n["type"] for n in out["medium_priority"]] == ["三季度报告全文", "董事会决议公告"]
    assert out["low_count"] == 0


def test_report_summary_labels_eps_year_and_trend(monkeypatch):
    recent = pd.date_range("2026-10-01", periods=4)      # 距 2026-11-25 不到 90 天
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
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider -k "notice_priority or report_summary"`
Expected: 2 FAIL（high 为空；`consensus_eps_year` 键不存在）

- [x] **Step 3: 实现**

- `get_notice_summary`：把 `NOTICE_IMPORTANCE` 换成上面的 `(关键词, 等级)` 有序列表；`importance = next((level for kw, level in _NOTICE_RULES if kw in str(公告类型)), "low")`。`high_priority`、`medium_priority` 保持输入顺序。
- `get_report_summary`：`consensus_eps_year` 取 `eps_cols[0]` 列名里第一个连续四位 `20xx`。`attention_trend` 改为比较「近 `days` 天」与「再往前 `days` 天」的研报数量：多 → `增加`，少 → `减少`，相等 → `持平`。

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 16 passed

- [x] **Step 5: 回归 + 提交**

Commit: `git add src/agents/utils/analyst_tools.py tests/test_news_sources.py && git commit -m "fix: 公告分级改子串匹配并补充类型；研报 EPS 标注预测年份、关注度改为同期对比"`

---

### Task 4: 聚合层改造（并行 + 超时 + 换源）

**Files:**
- Modify: `src/agents/utils/analyst_tools.py:280-302`（删除 `get_news_data`）、`:838-919`（删除 `get_akshare_news_data`）、`:1093-1146`（删除 `get_weibo_sentiment`、`_interpret_weibo_score`）、`:1149-1221`（重写 `get_multi_source_news_data`）
- Modify: `src/agents/utils/__init__.py`（移除 `get_news_data` 的导入与导出）
- Test: `tests/test_news_sources.py`（追加）

**Interfaces:**
- Consumes: Task 2 的 `search_stock_news` / `search_industry_news` / `DeepSeekSearchClient.from_config`；Task 3 的两个 AKShare 函数。
- Produces（`analyst_tools.py`）:
  - `get_multi_source_news_data(code: str, stock_name: str = "", industry: str = "", search_client=_UNSET, timeout: float = 35.0) -> Dict`
    - `search_client` 传 `_UNSET` → 调 `news_sources.DeepSeekSearchClient.from_config()`（**可能得到 `None`**）；解析结果原样作为 `client` 传给两个 `search_*`，由它们决定"未配置"的降级文案。显式传入的对象原样透传（测试借此注入）。
    - 返回键：`code / name / news / industry / notices / reports / data_completeness`。`data_completeness` 为 0~3，计入 `news`、`notices`、`reports` 三个源的 `success`；`industry` 不计入。
    - `industry` 为空或 `_cfg("news.search.enable_industry")` 为假时，`industry = {"success": False, "message": "未获取行业名称"}`（关闭时为 `"已关闭行业搜索"`）。
  - `_run_with_timeout(fn, timeout: float, *args, **kwargs) -> Tuple[bool, Any]`（模块级私有）：守护线程执行，超时返回 `(False, None)`。
- 删除：`get_news_data`、`get_akshare_news_data`、`get_weibo_sentiment`、`_interpret_weibo_score`，以及旧返回键 `weibo`、`tavily_supplement`。

- [x] **Step 1: 写失败测试**（追加）

```python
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
    client = object()            # 非 None、非 _UNSET：不再走 from_config
    t0 = time.time()
    out = at.get_multi_source_news_data("000001", "测试股份", "通信", search_client=client)
    assert set(out) == {"code", "name", "news", "industry", "notices", "reports", "data_completeness"}
    assert out["data_completeness"] == 3 and out["industry"]["success"] is True
    assert time.time() - t0 < 0.9          # 四个源串行至少 1.2s


def test_slow_source_times_out(monkeypatch):
    hang = lambda *a, **k: (time.sleep(2.0), {"success": True})[1]
    monkeypatch.setattr(ns, "search_stock_news", _ok_news)
    monkeypatch.setattr(ns, "search_industry_news", lambda *a, **k: {"success": False})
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
    out = at.get_multi_source_news_data("000001", "测试股份", "")          # 不传 client → 走 from_config → None
    assert out["news"]["success"] is False and "未配置" in out["news"]["message"]
    assert out["data_completeness"] == 0
    assert "weibo" not in out and "tavily_supplement" not in out


def test_old_sources_removed():
    for name in ("get_news_data", "get_akshare_news_data", "get_weibo_sentiment"):
        assert not hasattr(at, name), name
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider -k "multi_source or slow_source or unconfigured or old_sources"`
Expected: 4 FAIL（`TypeError`：未知参数 `industry`；旧函数仍存在）

- [x] **Step 3: 实现**

- 新增 `_UNSET = object()` 与 `_run_with_timeout`（守护线程，线程名带被调用函数名；超时只 `logger.warning`，不杀线程）。
- 重写 `get_multi_source_news_data`：四个源各自经 `_run_with_timeout` 提交后再统一取结果（先全部启动、再逐个 `.result`/`join`，才能并行）；超时的源写成 `{"success": False, "message": f"{源名}获取超时（>{timeout:.0f}秒）"}`；任何异常同样落成 `success=False`。
- **以模块方式导入**：`from src.agents.utils import news_sources`，调用处写 `news_sources.search_stock_news(...)`、`news_sources.search_industry_news(...)`、`news_sources.DeepSeekSearchClient.from_config()`。不要 `from news_sources import search_stock_news`——那样测试里对 `ns.search_stock_news` 的替换不会生效。
- 删除四个旧函数及 `__init__.py` 里的 `get_news_data`。

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 20 passed

- [x] **Step 5: 回归 + 提交**

Commit: `git add src/agents/utils/analyst_tools.py src/agents/utils/__init__.py tests/test_news_sources.py && git commit -m "refactor: 新闻聚合改用 DeepSeek Search，四源并行带超时；移除 AKShare 新闻、Tavily 兜底与微博"`

---

### Task 5: 新闻分析师适配 + 真实验收

**Files:**
- Modify: `src/agents/analysts/news_analyst.py:17-20`（导入）、`:117-129`（类 docstring）、`:131-137`（SYSTEM_PROMPT 维度）、`:225-236`（execute 取数）、`:58`（完整度分母）、`:66-98`（name_map / source_map）、`:328-336`（Tavily 段）、`:392-400`（微博段）、`:457-478`（规则分）、`:555-562`（微博信号）、`:508-510`（置信度分母）
- Modify: `docs/deep_analysis_issues_2026-11-24.md`（3.3、3.4 末尾各加一行处理结果）
- Test: `tests/test_news_sources.py`（追加）

**Interfaces:**
- Consumes: Task 4 的 `get_multi_source_news_data(code, stock_name, industry, …)` 返回结构。
- Produces: `NewsAnalyst.__init__` 签名不变（`search_tool` 形参保留但不再使用，docstring 注明「已弃用，保留兼容」）。LLM 的 JSON 输出契约里 `key_events[].source` 枚举新增 `"industry"`，其余不变。

- [x] **Step 1: 写失败测试**（追加）

```python
from tests.fakes import CapturingLLM, FakeAdapter
from src.agents.analysts.news_analyst import NewsAnalyst

REPLY = '```json\n{"overall_sentiment":"neutral","overall_score":55,"confidence":0.6,"dimension_scores":{},' \
        '"key_events":[],"risk_factors":[],"catalysts":[],"summary":"x"}\n```'
MULTI = {
    "code": "000001", "name": "测试股份", "data_completeness": 3,
    "news": {"success": True, "news_count": 1,
             "news": [{"title": "测试股份拟回购", "content": "c", "source": "证券时报", "publish_time": "2026-11-22 10:10", "relevance": "strong"}]},
    "industry": {"success": True, "industry": "通信", "news_count": 1,
                 "news": [{"title": "通信板块景气度回升", "content": "c", "source": "上海证券报", "publish_time": "2026-11-23 09:00", "relevance": "weak"}]},
    "notices": {"success": False}, "reports": {"success": False},
}


class _AdapterWithIndustry(FakeAdapter):
    def get_stock_info(self, code, date_=None):
        return {**super().get_stock_info(code, date_), "industry": "通信"}


def test_news_analyst_prompt_has_industry_and_no_weibo(monkeypatch):
    import src.agents.analysts.news_analyst as mod
    monkeypatch.setattr(mod, "get_multi_source_news_data", lambda code, stock_name="", industry="", **k: MULTI)
    llm = CapturingLLM(REPLY)
    result = NewsAnalyst("x", llm, _AdapterWithIndustry()).execute({"stock_code": "000001", "stock_name": "测试股份"})
    prompt = llm.prompts[0]
    assert "行业动态" in prompt and "通信板块景气度回升" in prompt
    assert "微博" not in prompt and "补充搜索" not in prompt
    assert "数据完整度**: 3/3" in result.content and result.metadata["score"] == 55


def test_rule_score_counts_buyback_and_ignores_weibo():
    data = {"notices": {"success": True, "high_priority": [{"type": "回购预案"}, {"type": "审计机构变更"}]},
            "reports": {"success": False}, "weibo": {"success": True, "score": 1.0}}
    assert NewsAnalyst("x", None)._calculate_rule_base_score(data) == 51   # 50 + 5 - 4，微博不再计分
```

- [x] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider -k "news_analyst or rule_score"`
Expected: 2 FAIL（prompt 无「行业动态」且含「微博」；规则分不含回购/审计项）

- [x] **Step 3: 实现**

- `execute`：取 `stock_info` 后多取一个 `industry = stock_info.get("industry", "")`（`stock_name` 已有也要取 `stock_info`，仅当有 adapter）；调用改为 `get_multi_source_news_data(code=stock_code, stock_name=stock_name, industry=industry)`。
- `_build_analysis_prompt`：新闻段之后新增行业段（标题 `## 🏭 行业动态（{industry}，近N天，{len}条）`，条目格式与新闻段一致，不显示相关性标签）；删除「Tavily补充」与「微博情绪」两段。
- `SYSTEM_PROMPT` 第 4 条维度改为 `**行业动态**：板块景气度、产业链变化、政策影响`；`OUTPUT_INSTRUCTION` 的 `source` 枚举改为 `"news|announcement|report|industry|social"`。
- `render_news_report`：`数据完整度` 分母改 `3`；`name_map` 加 `"industry": "行业"`；`source_map` 加 `"industry": "行业"`。无 `structured` 时的文案分母同步改 `3`。
- `_calculate_rule_base_score`：删除微博贡献；公告循环改为子串判断并补 `回购 → +5`、`审计机构变更 → -4`、`减持 → -3`（原有五项保留）。
- `_extract_signals_from_structured`：删除微博段。`_calculate_confidence`：`completeness / 3`。
- 类 docstring 的数据源列表同步更新。
- 问题清单：3.3 末尾加「已移除微博源（仅覆盖约 50 只热门股）」；3.4 末尾加「2026-11-25 复核：东方财富搜索与公告接口在当前环境可达，新闻获取失败另有原因，见下方记录」。

- [x] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 24 passed

- [x] **Step 5: 全量回归**

Run: 6 个 verify 脚本 + pytest 基线命令。
Expected: verify 数字不变；pytest `failed ≤ 14 且 errors ≤ 12`，passed ≥ `118 + 24`。

- [x] **Step 6: 真实数据验收（2 次付费请求 ≈ ¥0.01，需用户同意）**

Run:
```bash
$PY -c "
import logging, time; logging.disable(logging.CRITICAL)
from src.agents.utils.analyst_tools import get_multi_source_news_data
t = time.time()
d = get_multi_source_news_data('300308', '中际旭创', '通信')
print('耗时 %.1fs | 完整度 %d/3' % (time.time() - t, d['data_completeness']))
for k in ('news', 'industry'):
    print(k, d[k].get('success'), d[k].get('news_count'), [n['publish_time'] for n in d[k].get('news', [])][:3])
print('公告 high:', [n['type'] for n in d['notices'].get('high_priority', [])])
print('研报:', d['reports'].get('count'), d['reports'].get('consensus_eps'), d['reports'].get('consensus_eps_year'), d['reports'].get('attention_trend'))
"
```
Expected: 耗时 < 12s；`news` 与 `industry` 均 `success=True` 且 ≥ 5 条，每条都有 `publish_time`；`news` 中不含「行情走势 / 个股概览」类标题，回购相关新闻只出现一次；公告 `high` 至少含「回购」类；研报 `consensus_eps_year` 为 `"2026"`。

- [x] **Step 7: 提交**

Commit: `git add src/agents/analysts/news_analyst.py docs/deep_analysis_issues_2026-11-24.md tests/test_news_sources.py && git commit -m "feat: 新闻分析师接入行业动态，移除微博与 Tavily 段；公告规则分补充回购/审计/减持"`

---

## 不在本计划范围（完成后再议）

- 新闻分析师的确定性数字（新闻条数、研报评级分布、公告数量）进入 `facts` 快照；结构化输出改走 `chat_with_system_structured` + Pydantic。属于「新闻对报告的作用」的讨论。
  > 2026-11-26：facts 化与事件区块已由 `2026-11-26-news-role-in-report.md` 完成；引用式结构化输出（evidence_id + Pydantic）另行计划。
- 用 DeepSeek Fetch API 抓取重点新闻正文（目前只用 600~800 字的 `summary`）。
- 冷启动时的行业名依赖 `get_stock_info.industry`；该字段缺失的股票不会有行业段。

## 后续调整（2026-11-26）：删除 relevance 分级

`relevance`（strong/medium/weak）是 AKShare 时代"从几十条里粗筛 7 条"的产物。
换成 Search API 后，筛选由查询意图、`is_noise`、`dedup`、`rerank_score` 接管，
它退化成恒定标签（实测过滤后 8 strong + 1 medium，且那条 medium 日期最旧），
行业查询更必然全 weak。排序改为「日期倒序 → 同日按 rerank_score」。
**不要把它加回来**：若需要区分"标题点名公司 vs 只是沾边"，用 rerank_score
或让 prompt 直接读标题。
