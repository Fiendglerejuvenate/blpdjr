# 新闻情绪分析优化设计方案

> 版本：v1.0
> 日期：2026-07-27
> 状态：设计完成，待实施

---

## 一、现状问题

| 问题 | 位置 | 影响 |
|------|------|------|
| 单一搜索查询，覆盖面窄 | `src/conversation/tools/search_tool.py:192` | 只搜"{name}股票 最新消息"，遗漏行业/政策/宏观 |
| 评分靠关键词匹配 | `src/agents/analysts/news_analyst.py:230-253` | "利好"+3/"利空"-3，无法区分重要程度 |
| 无新闻去重和时效性加权 | `src/agents/utils/analyst_tools.py:248-299` | 重复新闻浪费token，旧新闻与新新闻同等权重 |
| 无逐条情绪打分 | `src/agents/analysts/news_analyst.py` | 只有整体判断，无法识别关键驱动事件 |
| Legacy stub 未实现 | `src/analysis/stock.py:338-351` | 标准分析路径永远返回neutral |
| NewsAnalyst与SentimentAnalyst无联动 | `src/agents/analysts/team.py` | 两者独立运行，无法交叉验证 |
| 无结构化输出 | `src/agents/analysts/news_analyst.py` | 下游agent只能读自然语言，无法程序化消费 |

---

## 二、数据源策略

### 2.1 总体架构：AKShare为主 + Tavily补充

```
┌─────────────────────────────────────────────────┐
│           新闻情绪分析 - 数据层                    │
├─────────────────────────────────────────────────┤
│                                                   │
│  免费层（AKShare，每次分析必调）：                   │
│    ├── stock_news_em → 新闻标题+内容（~10条）      │
│    ├── stock_individual_notice_report → 公告       │
│    ├── stock_research_report_em → 研报评级         │
│    └── stock_js_weibo_report → 微博情绪分          │
│                                                   │
│  补充层（Tavily，条件触发）：                       │
│    └── 行业/宏观新闻（当AKShare数据不足时）          │
│                                                   │
│  降级策略：任一源失败不阻塞，中性评分兜底            │
└─────────────────────────────────────────────────┘
```

### 2.2 实测数据（2026-07-27，比亚迪002594）

| 接口 | 响应时间 | 数据量 | 字段 |
|------|---------|--------|------|
| `stock_news_em` | 0.13s | 10条 | 关键词、新闻标题、新闻内容、发布时间、文章来源、新闻链接 |
| `stock_individual_notice_report` | ~1s | 3294条 | 代码、名称、公告标题、公告类型、公告日期、网址 |
| `stock_research_report_em` | ~1s | 532条 | 股票代码、报告名称、东财评级、机构、盈利预测、行业、日期 |
| `stock_js_weibo_report` | ~0.5s | 50只股 | name、rate（情绪分-1到+1） |

### 2.3 稳定性风险与应对

| 风险 | 应对 |
|------|------|
| AKShare接口变更/挂掉 | 双源互备：AKShare失败→fallback到Tavily |
| 网络超时 | 重试机制 + 30分钟缓存 |
| 全部数据源失败 | 优雅降级：中性评分(50)，不阻塞分析流程 |

### 2.4 Tavily触发条件

仅在以下情况触发Tavily补充搜索：
- AKShare新闻返回 < 3条有效新闻
- 需要行业/宏观层面信息（当前AKShare接口不覆盖）
- 缓存过期（>30分钟）

---

## 三、数据过滤逻辑

### 3.1 新闻过滤（stock_news_em）

```python
def filter_news(news_list: List[Dict], stock_name: str) -> List[Dict]:
    """
    过滤规则：
    1. 内容 < 20字 或 数字字符占比 > 60% → 丢弃（乱码表格）
    2. 按相关性分级：strong（标题含股票名）> medium（内容含）> weak
    3. 按相关性排序，最多保留7条
    """
```

### 3.2 公告过滤（stock_individual_notice_report）

```python
NOTICE_IMPORTANCE = {
    # High - 直接影响股价
    "业绩预告": "high",
    "业绩快报": "high",
    "分配方案实施": "high",
    "重大资产重组": "high",
    "股权变动": "high",
    "诉讼仲裁": "high",
    # Medium - 有参考价值
    "月度经营情况": "medium",
    "调研活动": "medium",
    "合同公告": "medium",
    # Low - 仅计数
    "股东大会": "low",
    "董事会决议": "low",
}

# 处理策略：
# - 只取近30天
# - high: 全部保留标题+日期
# - medium: 保留前5条标题
# - low: 只统计数量
```

### 3.3 研报过滤（stock_research_report_em）

```python
# 处理策略：不逐条送入LLM，提取统计信息
# - 近90天研报数量
# - 评级分布（买入/增持/中性/减持/卖出）
# - 一致预期EPS（取中位数）
# - 最新3篇的标题+机构+评级
# - 关注度趋势（近3月 vs 近6月研报数量对比）
```

### 3.4 微博情绪（stock_js_weibo_report）

```python
# 直接使用分值，附加解读：
# rate < -0.3 → "偏负面"
# -0.3 <= rate < 0.3 → "中性"
# rate >= 0.3 → "偏正面"
# 注意：只覆盖约50只热门股，其他股票无此数据
```

---

## 四、Prompt设计

### 4.1 输入结构（多源分区）

```markdown
请分析 {name}({code}) 的新闻情绪面。以下是多维度信息：

## 📰 近期新闻（{n}条，已按相关性排序）
[强相关] 2026-07-24 | 财联社
  标题：宁德时代回应中东订单变化
  摘要：比亚迪中标南区11.275GWh储能容量...

[中相关] 2026-07-23 | 财中社
  标题：财富中国500强放榜：车企洗牌
  摘要：比亚迪以1118.53亿美元营收位居汽车行业第一...

## 📋 近期公告（近30天共{n}条）
重要公告：
- [2026-07-24] 2025年度利润分配实施公告（分配方案实施）
- [2026-07-02] 2026年6月产销快报（月度经营情况）
其他：调研活动×3，董事会决议×2

## 📊 机构研报（近3月{n}篇）
评级分布：买入15 | 增持3 | 中性1 | 减持0
一致预期EPS：4.4元（2026E）
最新研报：
- [开源证券/买入] 5月海外销量首破16万辆
- [太平洋/买入] 比亚迪的CNOA时刻

## 💬 社交媒体情绪
微博舆情分：-0.75（偏负面，范围-1到+1）
```

### 4.2 输出要求（JSON结构化）

```markdown
请以JSON格式输出（用```json包裹）：
{
  "overall_sentiment": "positive|negative|neutral|mixed",
  "overall_score": 65,
  "confidence": 0.75,

  "dimension_scores": {
    "news": 70,
    "announcement": 60,
    "institutional": 80,
    "social": 35
  },

  "key_events": [
    {
      "title": "中标储能大单",
      "source": "news|announcement|report",
      "sentiment": "positive|negative|neutral",
      "impact": "high|medium|low",
      "duration": "short|medium|long"
    }
  ],

  "risk_factors": ["风险1", "风险2"],
  "catalysts": ["催化剂1", "催化剂2"],
  "summary": "一段话总结（50字内）"
}
```

### 4.3 设计要点

- `dimension_scores`：让下游可以分维度消费
- `confidence`：数据不足时自动降低置信度
- `key_events`：结构化后可直接生成交易信号
- 解析失败时降级为关键词匹配（向后兼容）

---

## 五、评分机制：规则基础分 + LLM修正

### 5.1 计算公式

```python
final_score = rule_base_score + llm_adjustment
# llm_adjustment 限制在 ±15 分范围内
# final_score 限制在 [0, 100]
```

### 5.2 规则基础分（可解释、稳定）

```python
def calculate_rule_base_score(raw_data: Dict) -> float:
    base = 50  # 中性起点

    # 1. 研报评级贡献（权重最大，最客观）
    ratings = raw_data["reports"]["rating_distribution"]
    total = max(sum(ratings.values()), 1)
    buy_ratio = (ratings.get("买入", 0) + ratings.get("增持", 0)) / total
    base += (buy_ratio - 0.5) * 30  # 全买入→+15，全减持→-15

    # 2. 微博情绪贡献
    weibo = raw_data.get("weibo_score")
    if weibo is not None:
        base += weibo * 10  # -1→-10, +1→+10

    # 3. 公告事件贡献
    high_notices = raw_data["notices"]["high_priority"]
    if any("业绩预告" in n["公告类型"] for n in high_notices):
        base += 5  # 有业绩预告→关注度提升
    if any("股权变动" in n["公告类型"] for n in high_notices):
        base -= 3  # 可能有减持风险
    if any("诉讼仲裁" in n["公告类型"] for n in high_notices):
        base -= 5  # 法律风险

    return max(0, min(100, base))
```

### 5.3 LLM修正

```python
def apply_llm_adjustment(base_score: float, llm_output: Dict) -> float:
    llm_score = llm_output.get("overall_score", 50)
    adjustment = max(-15, min(15, llm_score - base_score))
    return max(0, min(100, base_score + adjustment))
```

### 5.4 设计理由

- 规则分保证**可解释性和稳定性**（同样的数据→同样的基础分）
- LLM修正捕捉**规则无法覆盖的情况**（如新闻事件的深层影响）
- ±15限制防止LLM**过度偏离**客观数据

---

## 六、待讨论/实施项

### 6.1 NewsAnalyst ↔ SentimentAnalyst 交叉验证（未讨论）

初步思路：
- 在 `AnalystTeam.analyze()` 完成后增加后处理步骤
- 比较新闻面评分与资金面评分
- 分歧 > 30分时标注警告（如"新闻利好但资金出逃"）

### 6.2 Legacy `_analyze_news()` 实现（未讨论）

`src/analysis/stock.py:338-351` 的 TODO stub：
- 标准分析路径（非多智能体）也需要基本情绪判断
- 可复用 NewsAnalyst 的过滤+评分逻辑（轻量版）
- 不依赖外部搜索，只处理已传入的 news_data

### 6.3 实施优先级

| 优先级 | 内容 | 依赖 |
|--------|------|------|
| P0 | AKShare多源数据接入 + 过滤逻辑 | 无 |
| P0 | Prompt重构 + 结构化输出解析 | P0数据接入 |
| P1 | 规则评分 + LLM修正 | P0结构化输出 |
| P1 | Tavily条件触发 + 缓存 | P0数据接入 |
| P2 | 交叉验证 | P1评分完成 |
| P2 | Legacy stub实现 | P0过滤逻辑 |

---

## 七、文件修改清单（预估）

| 文件 | 修改内容 |
|------|---------|
| `src/agents/utils/analyst_tools.py` | 新增 `get_akshare_news_data()`、`get_notice_summary()`、`get_report_summary()`、`get_weibo_sentiment()` |
| `src/agents/analysts/news_analyst.py` | 重构 `_build_analysis_prompt()`、`_calculate_score()`、`execute()` |
| `src/conversation/tools/search_tool.py` | 新增缓存机制、条件触发逻辑 |
| `src/agents/analysts/team.py` | 新增 `_cross_validate()` 后处理（P2） |
| `src/analysis/stock.py` | 实现 `_analyze_news()` stub（P2） |

---

**文档版本**: v1.0
**最后更新**: 2026-07-27
