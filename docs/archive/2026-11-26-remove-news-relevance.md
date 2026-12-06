# 删除新闻 relevance 分级（减法）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 删掉新闻条目上已失去作用的 `relevance`（strong/medium/weak）分级，排序改为「日期倒序 → 同日按 API 的 rerank_score」，净减约 20 行。

**Architecture:** 只改新闻取数模块与新闻分析师的 prompt 拼接，不动数据结构之外的任何东西。`relevance` 是 AKShare 时代"从几十条里粗筛 7 条"的产物；现在筛选职责已由查询意图、`is_noise`、`dedup`、`rerank_score` 接管，它退化成恒定的展示标签（实测过滤后 8 条 strong + 1 条 medium，且那条 medium 日期最旧，删掉后顺序不变），还顺带覆盖掉了服务端自己的排序。行业查询因为没有公司名/代码，这一项必然全是 weak，属于纯空转。

**Tech Stack:** Python 3.12 / pytest。无新增依赖。

**Spec:** 2026-11-26 的讨论结论（`news_sources.py` 中 `relevance` 的三个用途：筛选已消失、行业空转、个股近恒定）；上一版计划 `docs/superpowers/plans/2026-11-25-news-search-deepseek.md`。

## Global Constraints

- 解释器：`<conda-env>/bin/python`（下文 `$PY`）。命令在项目根目录执行。
- 回归基线（不得变差）：6 个 verify 脚本 `verify_units 14`、`verify_contracts 8`、`verify_trend 7`、`verify_data 8`、`verify_offline 14`、`verify_review_fixes 8`，均 0 失败；
  `$PY -m pytest tests/ -q --no-header -p no:cacheprovider --basetemp=./.pytest_tmp --ignore=tests/test_debate_live.py --ignore=tests/test_workflow.py` → `14 failed / 143 passed / 12 errors`（**`--basetemp` 不能省**）。
- 保留 `rerank_score`：它是有区分度的连续分（去重时"留高分"靠它）。本次只删三级分类，不动它。
- 不改 `src/agent/`（旧实现）、不改 `src/analysis/llm/`（死代码）。
- 数据更新定时任务、报告里的"数据截止日"标注**不在本计划范围**。

## Review Focus

1. 全部条目都没有日期（API 的 `date` 全为 null）→ 排序退化成纯 `rerank_score` 倒序，不抛异常。
2. `rerank_score` 缺失（`None`）→ 视为 0 参与排序，不出现 `TypeError: '<' not supported`。
3. 日期格式非法（非 RFC3339）→ 与"无日期"同处理，排在最后。
4. 旧结构数据仍带 `relevance` 键（例如有人从缓存里读到上个版本的条目）→ 不因为多了这个键而报错，只是被忽略。
5. 新闻分析师 prompt 里不再出现 `[强相关]` 之类标签，但个股新闻与行业动态的区分仍靠小标题（`## 📰 近期新闻` / `## 🏭 行业动态`）。

---

### Task 1: 删除 relevance，排序改为日期优先

**Files:**
- Modify: `src/agents/utils/news_sources.py:37`（`_RELEVANCE_ORDER`）、`:245-251`（`_relevance`）、`:253-270`（`to_news_item`）、`:291-301`（`_sort_key`）
- Modify: `src/agents/analysts/news_analyst.py:317-322`（新闻段的标签拼接）
- Modify: `docs/superpowers/plans/2026-11-25-news-search-deepseek.md`（末尾追加一段"后续调整"，避免下一个人把 relevance 加回来）
- Test: `tests/test_news_sources.py`

**Interfaces:**
- Produces: `to_news_item(hit: Dict[str, Any], stock_name: str, code: str) -> Dict[str, Any]` 的返回键变为
  `{"title", "content", "source", "publish_time", "url", "date", "authority", "rerank_score"}`（**去掉 `relevance`**）。
  参数 `stock_name` / `code` 仍保留：`content` 截断与 `title` 清洗用得到，且签名变化会波及调用方。
- Produces: 条目排序规则 = 有日期的在前、按日期倒序；同日期按 `rerank_score` 倒序；无日期/日期非法的一律垫底。
- 删除：模块常量 `_RELEVANCE_ORDER`、函数 `_relevance`。

- [ ] **Step 1: 写失败测试**（追加到 `tests/test_news_sources.py`）

```python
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
```

同时改两处旧断言（**否则它们会因为字段还在而误绿**）：

```python
# tests/test_news_sources.py:137-140  test_item_shape_and_timezone
assert set(item) == {"title", "content", "source", "publish_time", "url",
                     "date", "authority", "rerank_score"}
assert item["content"] == "长摘要"                      # 原来同一行还有 relevance == "strong"

# tests/test_news_sources.py:150  test_search_stock_news_filters_dedups_and_sorts
assert out["news"][0]["publish_time"].startswith("2026-11-22")   # 原来断言 relevance == "strong"
```

并在 `test_news_analyst_prompt_has_industry_and_no_weibo` 末尾加一行：

```python
assert "强相关" not in prompt          # 标签随 relevance 一起删除
```

- [ ] **Step 2: 跑测试确认失败**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 新增的 3 个 FAIL（条目里仍有 `relevance`；11-18 的条目排在无日期条目之后；同日期未按分数排）；改过的 3 处也 FAIL（字段集合仍含 `relevance`、prompt 仍含"强相关"）

- [ ] **Step 3: 实现**

- `news_sources.py`：删 `_RELEVANCE_ORDER` 与 `_relevance`；`to_news_item` 的返回 dict 去掉 `"relevance"` 一行（`stock_name`/`code` 参数保留，`_relevance` 原来消费它们，删掉后由 `content`/`title` 处理继续使用）。
- `_sort_key` 改为（无日期或日期非法一律垫底，同日按 API 分数）：

```python
def _sort_key(item: Dict[str, Any]):
    """日期倒序优先；同日按 API 的 rerank_score 倒序；无日期垫底"""
    score = -(item.get("rerank_score") or 0)
    raw = item.get("date")
    if not raw:
        return (1, 0.0, score)
    try:
        moment = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return (1, 0.0, score)
    return (0, -moment.timestamp(), score)
```

- `news_analyst.py` 新闻段：删掉 `relevance_tag` 的映射与 `[{relevance_tag}]` 前缀，标题行改为
  `prompt += f"{n.get('publish_time', '')} | {n.get('source', '')}\n"`（与行业段保持一致）。
- `tests/test_news_sources.py` 里 `MULTI` 夹具（约 289、292 行）删除两条 `"relevance": ...`，让夹具与真实结构一致。
- 在 `2026-11-25-news-search-deepseek.md` 末尾追加：

```markdown
## 后续调整（2026-11-26）：删除 relevance 分级

`relevance`（strong/medium/weak）是 AKShare 时代"从几十条里粗筛 7 条"的产物。
换成 Search API 后，筛选由查询意图、`is_noise`、`dedup`、`rerank_score` 接管，
它退化成恒定标签（实测过滤后 8 strong + 1 medium），行业查询更必然全 weak。
排序改为「日期倒序 → 同日按 rerank_score」。**不要把它加回来**：若需要区分
"标题点名公司 vs 只是沾边"，用 rerank_score 或让 prompt 直接读标题。
```

- [ ] **Step 4: 跑测试确认通过**

Run: `$PY -m pytest tests/test_news_sources.py -q --no-header -p no:cacheprovider`
Expected: 27 passed

- [ ] **Step 5: 全量回归**

Run: 6 个 verify 脚本 + 基线 pytest 命令。
Expected: verify 数字不变；pytest `failed ≤ 14 且 errors ≤ 12`，passed ≥ `143 + 3`。

- [ ] **Step 6: 提交**

```bash
git add src/agents/utils/news_sources.py src/agents/analysts/news_analyst.py tests/test_news_sources.py docs/superpowers/plans/2026-11-25-news-search-deepseek.md
git commit -m "refactor: 删除新闻 relevance 分级，排序改为日期优先（减法）"
```


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
