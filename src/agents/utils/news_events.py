# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""关键事件：证据回填与统一渲染

模型给出的事件标题通常是对原文的改写。这里用标题匹配把原文的标题、日期、来源
回填进去；匹配不上的显式标注「未匹配到原文」，让读者能判断哪些事件在材料里真
的存在。新闻分析师的正文不再渲染事件，9 个下游 agent 的 prompt 与最终报告都走
:func:`render_events`，保证两处逐字一致。
"""

import re
from typing import Any, Dict, List, Optional

from src.agents.utils.facts import to_day

SOURCE_LABELS = {
    "news": "新闻",
    "announcement": "公告",
    "report": "研报",
    "industry": "行业",
    "social": "社交媒体",
}
SENTIMENT_LABELS = {"positive": "利好", "negative": "利空", "neutral": "中性"}
IMPACT_LABELS = {"high": "高", "medium": "中", "low": "低"}
DURATION_LABELS = {"short": "短期", "medium": "中期", "long": "长期"}

UNMATCHED = "未匹配到原文"
DATE_UNKNOWN = "日期未知"
UNKNOWN_SOURCE = "未注明来源"
TRAILER = '以上事件由模型从新闻、公告、研报中提取；"未匹配到原文"表示未能在输入材料里找到对应条目，引用前请核对。'

# 标题匹配的最短长度：短于此的标题（"公告"、"回购"）会命中一切
_MIN_MATCH_CHARS = 6
_NOISE_CHARS = re.compile(r"[^\u4e00-\u9fffA-Za-z0-9]")


def text_list(value: Any, limit: int = 5) -> List[str]:
    """把模型给的字符串列表清洗成去空白、非空的字符串，最多 limit 个"""
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()][:limit]


def _site(label: str, site: Any) -> str:
    text = str(site or "")
    if text and text != "未知来源":
        return f"{label}·{text}"
    return label


def collect_evidence(multi_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """把四个源里模型看到的条目打平成候选证据

    顺序与新闻分析师 prompt 的段落顺序一致：个股新闻 → 行业动态 →
    重要公告 + 其他关注公告 → 最新研报。只收 success 为真的源。
    """
    data = multi_data or {}
    evidence: List[Dict[str, Any]] = []

    for key, label in (("news", "新闻"), ("industry", "行业")):
        source = data.get(key) or {}
        if not source.get("success"):
            continue
        for item in source.get("news") or []:
            if not isinstance(item, dict):
                continue
            evidence.append({
                "title": str(item.get("title") or ""),
                "date": to_day(item.get("publish_time")),
                "source": _site(label, item.get("source")),
            })

    notices = data.get("notices") or {}
    if notices.get("success"):
        for item in (notices.get("high_priority") or []) + (notices.get("medium_priority") or []):
            if not isinstance(item, dict):
                continue
            evidence.append({
                "title": str(item.get("title") or ""),
                "date": to_day(item.get("date")),
                "source": "公告",
            })

    reports = data.get("reports") or {}
    if reports.get("success"):
        for item in reports.get("latest_reports") or []:
            if not isinstance(item, dict):
                continue
            evidence.append({
                "title": str(item.get("title") or ""),
                "date": to_day(item.get("date")),
                "source": _site("研报", item.get("institution")),
            })

    return evidence


def _norm_title(text: Any) -> str:
    return _NOISE_CHARS.sub("", str(text or "")).lower()


def _longest_common_run(a: str, b: str) -> int:
    """a、b 的最长公共子串长度（标题都很短，O(n*m) 足够）"""
    if not a or not b:
        return 0
    best = 0
    previous = [0] * (len(b) + 1)
    for char in a:
        current = [0] * (len(b) + 1)
        for index, other in enumerate(b, start=1):
            if char == other:
                run = previous[index - 1] + 1
                current[index] = run
                if run > best:
                    best = run
            # 不相等时 current[index] 保持 0
        previous = current
    return best


def _find_evidence(title: Any, evidence: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """找出与模型标题共享最长片段（≥ 6 字）的证据，取片段最长的那条

    只要求"整串是子串"会把改写过的标题（"机构上调盈利预测" vs
    "800G需求超预期，上调盈利预测"）判成未匹配；共享 6 字以上才算命中，
    既能容纳改写，又不会让"回购""公告"这类短词命中一切。
    """
    needle = _norm_title(title)
    if len(needle) < _MIN_MATCH_CHARS:
        return None

    best: Optional[Dict[str, Any]] = None
    best_run = 0
    for candidate in evidence:
        haystack = _norm_title(candidate.get("title"))
        if len(haystack) < _MIN_MATCH_CHARS:
            continue
        run = _longest_common_run(needle, haystack)
        if run > best_run:
            best, best_run = candidate, run

    return best if best_run >= _MIN_MATCH_CHARS else None


def attach_evidence(key_events: Any, evidence: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把模型的事件列表回填成可溯源的形状

    命中：标题/日期/来源取原文（可核对），grounded=True；
    未命中：保留模型标题，日期留空，grounded=False（渲染成「未匹配到原文」）。
    最多 5 条，保持模型给出的顺序；同一原文被拆成多条时只保留第一条
    （实测 300308 把一篇回购文章拆成了"整体"和"方案"两条）。
    """
    events: List[Dict[str, Any]] = []
    candidates = key_events if isinstance(key_events, list) else []
    seen = set()

    for event in candidates[:5]:
        if not isinstance(event, dict):
            continue

        hit = _find_evidence(event.get("title"), evidence)
        if hit is not None:
            row = {
                "title": hit["title"],
                "date": hit["date"],
                "source": hit["source"],
                "grounded": True,
            }
        else:
            row = {
                "title": str(event.get("title") or "").strip() or "未命名事件",
                "date": None,
                "source": SOURCE_LABELS.get(str(event.get("source") or ""), UNKNOWN_SOURCE),
                "grounded": False,
            }

        row["sentiment"] = SENTIMENT_LABELS.get(event.get("sentiment"), "中性")
        row["impact"] = IMPACT_LABELS.get(event.get("impact"), "中")
        row["duration"] = DURATION_LABELS.get(event.get("duration"), "短期")

        key = (row["title"], row["source"], row["date"])
        if key in seen:
            continue
        seen.add(key)
        events.append(row)

    return events


def _cell(value: Any) -> str:
    """表格单元格：换行折成空格，竖线转义，否则一行会被撑成多列"""
    text = "" if value is None else str(value)
    return text.replace("\n", " ").replace("|", "\\|").strip()


def render_events(
    events: List[Dict[str, Any]],
    risk_factors: List[str],
    catalysts: List[str],
) -> str:
    """渲染事件表 + 风险点 + 催化剂；三者皆空时返回空串"""
    events = events if isinstance(events, list) else []
    risks = text_list(risk_factors, 3)
    cats = text_list(catalysts, 3)
    if not events and not risks and not cats:
        return ""

    lines: List[str] = []
    if events:
        dated = sorted(
            [e for e in events if isinstance(e, dict) and e.get("date")],
            key=lambda e: str(e["date"]),
            reverse=True,
        )
        undated = [e for e in events if isinstance(e, dict) and not e.get("date")]
        lines.extend([
            "| 日期 | 事件 | 来源 | 方向 | 影响 | 周期 |",
            "|------|------|------|------|------|------|",
        ])
        for event in dated + undated:
            day = event.get("date") or (DATE_UNKNOWN if event.get("grounded") else UNMATCHED)
            cells = [day, event.get("title"), event.get("source"),
                     event.get("sentiment"), event.get("impact"), event.get("duration")]
            lines.append("| " + " | ".join(_cell(cell) for cell in cells) + " |")
        if risks or cats:
            lines.append("")

    if risks:
        lines.append("**风险点**: " + "；".join(risks))
    if cats:
        lines.append("**催化剂**: " + "；".join(cats))

    lines.extend(["", TRAILER])
    return "\n".join(lines)
