# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""新闻获取：DeepSeek Search API 客户端

用**独立的 Search 接口**（`POST /v1/tools/search`），不是 `deepseek_web_search`
服务端工具——后者面向 Chatbot：是否搜索由模型决定（不能强制），只回引用与
模型回答，拿不到结构化的新闻列表。

官方文档：https://api-docs.deepseek.com/zh-cn/guides/search/
计费：5 元 / 1000 次成功请求（无结果、失败不计费）。
"""

from __future__ import annotations

import os
import re
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests

from src.config import config
from src.utils.cache import MemoryCache
from src.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_BASE_URL = "https://api.deepseek.com"
_MAX_QUERY_CHARS = 128
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}

_CN_TZ = ZoneInfo("Asia/Shanghai")
_DATE_UNKNOWN = "日期未知"

# 行情页/门户页：相关性分（rerank_score）与真新闻无差别（实测 2.39 vs 2.42），只能按 URL 与标题排除
_NOISE_URL_PARTS = (
    "investing.com/equities/",
    "tradingview.com/symbols/",
    "finance.yahoo.com/quote/",
    "xueqiu.com/S/",
    "quote.eastmoney.com",
    "szse.cn/certificate/individual",
)
_NOISE_TITLE_KEYWORDS = (
    "行情走势",
    "行情中心",
    "个股概览",
    "个股产品",
    "个股行情",
    "最新价格行情",
    "实时走势",
    "股票价格",
    "实时行情",
    "走势图",
    "公司概况",
    "港股行情",
    "股票价格和图表",
    "股價",
)

# 标题里形如 "（sz300308）" / "(300308.SZ)" 的标识；实测有小写前缀，必须忽略大小写
_STOCK_TOKEN = re.compile(r"[（(]?(?:SH|SZ|BJ)?\d{6}(?:\.[A-Z]+)?[)）]?", re.IGNORECASE)

_CACHE_UNSET = object()          # 尚未创建
_cache: Any = _CACHE_UNSET       # None 表示显式关闭缓存


class NewsSearchError(Exception):
    """搜索失败：配置缺失、鉴权、限流、网络或返回异常"""


def _cfg(key: str, default: Any = None) -> Any:
    """唯一读取配置的入口（测试通过替换它隔离真实配置）"""
    return config.get(key, default)


class DeepSeekSearchClient:
    """DeepSeek Search API 的薄封装"""

    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 15.0,
        session=None,
        retry_wait: float = 1.0,
    ):
        self.api_key = api_key
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = float(timeout)
        self.retry_wait = float(retry_wait)
        self._session = session if session is not None else requests.Session()

    @classmethod
    def from_config(cls) -> Optional["DeepSeekSearchClient"]:
        """按配置构造客户端；未开启或没有 key 时返回 None"""
        provider = (_cfg("news.search.provider", "deepseek") or "off")
        if str(provider).strip().lower() != "deepseek":
            return None

        api_key = (
            _cfg("news.search.api_key")
            or os.getenv("DEEPSEEK_API_KEY")
            or os.getenv("LLM_API_KEY")
            or ""
        ).strip()
        if not api_key:
            logger.info("未配置 DeepSeek 搜索密钥，新闻搜索不可用")
            return None

        return cls(
            api_key=api_key,
            base_url=_cfg("news.search.base_url", DEFAULT_BASE_URL),
            timeout=_cfg("news.search.timeout", 15),
        )

    def search(
        self,
        query: str,
        count: int = 10,
        ori_question: Optional[str] = None,
        need_content: bool = False,
    ) -> List[Dict[str, Any]]:
        """执行搜索，返回原始结果列表（字段见官方文档）"""
        query = (query or "").strip()
        if not query:
            raise NewsSearchError("搜索词为空")
        if len(query) > _MAX_QUERY_CHARS:
            raise NewsSearchError(f"搜索词超过 {_MAX_QUERY_CHARS} 字符")

        body: Dict[str, Any] = {
            "query": query,
            "count": max(1, min(50, int(count))),
            "need_content": bool(need_content),
        }
        if ori_question:
            body["ori_question"] = ori_question

        payload = self._post(body)
        results = payload.get("results") or []
        return results if isinstance(results, list) else []

    def _post(self, body: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url}/v1/tools/search"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        for attempt in (1, 2):
            try:
                response = self._session.post(url, headers=headers, json=body, timeout=self.timeout)
            except requests.RequestException as exc:
                raise NewsSearchError(f"搜索请求失败: {exc}") from exc

            if response.status_code == 200:
                try:
                    return response.json() or {}
                except ValueError as exc:
                    raise NewsSearchError(f"搜索返回非 JSON: {exc}") from exc

            if response.status_code in _RETRYABLE_STATUS and attempt == 1:
                logger.warning(
                    f"搜索返回 {response.status_code}，{self.retry_wait}s 后重试一次"
                )
                time.sleep(self.retry_wait)
                continue

            raise NewsSearchError(
                f"搜索失败 HTTP {response.status_code}: {str(response.text)[:120]}"
            )

        raise NewsSearchError("搜索失败：重试后仍未成功")


# ==================== 查询构造 ====================

def _after_clause(lookback_days: int, as_of: date) -> str:
    return f"after:{(as_of - timedelta(days=int(lookback_days))).strftime('%Y-%m-%d')}"


def build_stock_query(stock_name: str, code: str, lookback_days: int, as_of: date) -> str:
    """个股新闻查询：中文 + 近 N 天（搜索语法由服务端支持）"""
    who = stock_name or code
    return f"{who} {code} lang:zh {_after_clause(lookback_days, as_of)}".replace("  ", " ").strip()


def build_industry_query(industry: str, lookback_days: int, as_of: date) -> str:
    """行业动态查询：现有管线完全没有这一维度"""
    return f"{industry} 板块 行业动态 lang:zh {_after_clause(lookback_days, as_of)}".strip()


# ==================== 过滤 / 转换 / 去重 ====================

def _normalize_title(title: str, stock_name: str, code: str) -> str:
    text = title or ""
    if stock_name:
        text = text.replace(stock_name, "")
    if code:
        text = text.replace(code, "")
    text = _STOCK_TOKEN.sub("", text)
    # 去掉代码后可能残留 "(sz)" 这类交易所前缀，否则"中际旭创(sz300308)"会被当成有实质内容
    text = re.sub(r"(?i)(?<![a-z])(?:sh|sz|bj)(?![a-z])", "", text)
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text)


def is_noise(hit: Dict[str, Any], stock_name: str = "", code: str = "") -> bool:
    """行情页 / 门户页 / 纯代码标题：实测会混在真新闻里且分数不低"""
    url = str(hit.get("url") or "")
    if any(part in url for part in _NOISE_URL_PARTS):
        return True

    # 站点首页：标题往往是整段站点介绍（实测出现 "e公司，上市公司资讯第一平台…"）
    parsed = urlparse(url)
    if parsed.scheme and parsed.path in ("", "/"):
        return True

    title = str(hit.get("title") or "")
    if any(keyword in title for keyword in _NOISE_TITLE_KEYWORDS):
        return True

    if (stock_name or code) and not _normalize_title(title, stock_name, code):
        return True

    return False


def _publish_time(raw: Optional[str]) -> str:
    """UTC RFC3339 → Asia/Shanghai 的 YYYY-MM-DD HH:MM；缺失或无法解析时写「日期未知」"""
    if not raw:
        return _DATE_UNKNOWN
    try:
        moment = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return _DATE_UNKNOWN
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_CN_TZ)
    return moment.astimezone(_CN_TZ).strftime("%Y-%m-%d %H:%M")


def to_news_item(hit: Dict[str, Any], stock_name: str, code: str) -> Dict[str, Any]:
    """把搜索结果转成与现有 AKShare 新闻同形状的条目"""
    title = str(hit.get("title") or "").strip()
    content = str(hit.get("summary") or hit.get("snippet") or "")[:300]
    return {
        "title": title,
        "content": content,
        "source": str(hit.get("site_name") or "未知来源"),
        "publish_time": _publish_time(hit.get("date")),
        "url": str(hit.get("url") or ""),
        "date": hit.get("date"),
        "authority": hit.get("authority"),
        "rerank_score": hit.get("rerank_score"),
    }


def _is_duplicate(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    if a.get("url") and a.get("url") == b.get("url"):
        return True
    norm_a = _normalize_title(a.get("title", ""), "", "")
    norm_b = _normalize_title(b.get("title", ""), "", "")
    if not norm_a or not norm_b:
        return False
    shorter, longer = sorted((norm_a, norm_b), key=len)
    return len(shorter) >= 6 and longer.startswith(shorter)


def dedup(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按 rerank_score 降序保留，去掉同一事件的多站转载"""
    kept: List[Dict[str, Any]] = []
    for item in sorted(items, key=lambda i: i.get("rerank_score") or 0, reverse=True):
        if any(_is_duplicate(item, existing) for existing in kept):
            continue
        kept.append(item)
    return kept


def _sort_key(item: Dict[str, Any]):
    """日期倒序优先；同日按 API 的 rerank_score 倒序；无日期/日期非法垫底"""
    score = -(item.get("rerank_score") or 0)
    raw = item.get("date")
    if not raw:
        return (1, 0.0, score)
    try:
        moment = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return (1, 0.0, score)
    return (0, -moment.timestamp(), score)


# ==================== 缓存 ====================

def set_news_cache(cache) -> None:
    """注入缓存（传 None 关闭）；主要给测试用"""
    global _cache
    _cache = cache


def _get_cache():
    global _cache
    if _cache is _CACHE_UNSET:
        _cache = MemoryCache(max_size=200, default_ttl=_cfg("cache.expire.news_data", 1800))
    return _cache


# ==================== 对外接口 ====================

def _search(
    query: str,
    *,
    stock_name: str,
    code: str,
    ori_question: Optional[str],
    client,
    use_cache: bool,
    extra: Dict[str, Any],
) -> Dict[str, Any]:
    max_results = int(_cfg("news.search.max_results", 10) or 10)
    # 多取一倍：个股查询里行情页/门户页占比很高（实测 10 条里 7 条），
    # 过滤后容易只剩两三条。Search 按请求计费、不按条数，多取不额外花钱。
    fetch_count = min(50, max_results * 2)
    cache = _get_cache() if use_cache else None
    cache_key = f"news:{query}:{fetch_count}"

    if cache is not None:
        cached = cache.get(cache_key)
        if cached:
            return cached

    client = client or DeepSeekSearchClient.from_config()
    if client is None:
        return {"success": False, "message": "未配置新闻搜索（news.search）", "news": []}

    try:
        hits = client.search(query, count=fetch_count, ori_question=ori_question)
    except NewsSearchError as exc:
        logger.warning(f"新闻搜索失败: {exc}")
        return {"success": False, "message": str(exc), "news": []}

    items = [
        to_news_item(hit, stock_name, code)
        for hit in hits
        if isinstance(hit, dict) and not is_noise(hit, stock_name, code)
    ]
    items = dedup(items)
    items.sort(key=_sort_key)
    items = items[:max_results]

    if not items:
        return {"success": False, "message": "未搜索到有效新闻", "news": []}

    result = {"success": True, **extra, "news_count": len(items), "news": items}
    if cache is not None:
        cache.set(cache_key, result)
    return result


def search_stock_news(
    code: str,
    stock_name: str,
    lookback_days: Optional[int] = None,
    client=None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """个股新闻（近 lookback_days 天，中文）"""
    code = str(code).zfill(6)
    days = int(lookback_days or _cfg("news.search.lookback_days", 14) or 14)
    query = build_stock_query(stock_name, code, days, date.today())
    ori_question = f"{stock_name or code}最近有什么利好或利空"
    return _search(
        query,
        stock_name=stock_name,
        code=code,
        ori_question=ori_question,
        client=client,
        use_cache=use_cache,
        extra={"code": code, "name": stock_name},
    )


def search_industry_news(
    industry: str,
    lookback_days: Optional[int] = None,
    client=None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """行业动态（板块景气度、产业链、政策）"""
    industry = (industry or "").strip()
    if not industry:
        return {"success": False, "message": "缺少行业名称", "news": []}

    days = int(lookback_days or _cfg("news.search.lookback_days", 14) or 14)
    query = build_industry_query(industry, days, date.today())
    return _search(
        query,
        stock_name="",
        code="",
        ori_question=f"{industry}板块近期有哪些值得关注的行业动态",
        client=client,
        use_cache=use_cache,
        extra={"industry": industry},
    )
