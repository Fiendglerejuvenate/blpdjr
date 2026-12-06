# Agent 意图识别统计系统

## 概述

Agent 模块内置了意图识别统计功能，用于监控和优化规则匹配 vs LLM 备用的效果。

## 架构

```
用户输入
    │
    ▼
┌─────────────────────────┐
│   规则匹配 (快速路径)    │
│   - 关键词匹配           │
│   - 上下文引用解析       │
│   - 正则提取             │
└──────────┬──────────────┘
           │
    ┌──────┴──────┐
    │             │
  成功          失败
    │             │
    ▼             ▼
  记录统计    LLM 意图识别 (备用路径)
    │             │
    │             ▼
    │         记录统计 + 保存失败样本
    │             │
    ▼             ▼
      返回意图结果
```

## 统计指标

### 核心指标

| 指标 | 说明 |
|------|------|
| `total_requests` | 总请求数 |
| `rule_match_count` | 规则匹配成功数 |
| `llm_fallback_count` | LLM 备用次数 |
| `rule_match_rate` | 规则匹配率（%） |
| `llm_fallback_rate` | LLM 备用率（%） |

### 分布统计

| 统计 | 说明 |
|------|------|
| `intent_distribution` | 意图类型分布（analyze/screen/compare 等） |
| `top_rule_patterns` | 最常用的规则模式 |
| `failed_inputs` | 规则匹配失败的输入样本（最多 100 条） |

## 使用方法

### 1. 查看实时统计

```python
from src.conversation import StockAnalysisAgent
from src.conversation.agent import print_intent_stats

# 使用 Agent 进行对话
agent = StockAnalysisAgent(llm, adapter)
agent.chat("分析平安银行")
agent.chat("找几只低估值的股票")
agent.chat("适合长期持有吗")

# 打印统计信息
print_intent_stats()
```

输出示例：
```
============================================================
意图识别统计
============================================================
总请求数：100
规则匹配：85 (85.0%)
LLM 备用：15 (15.0%)

意图分布:
  - analyze: 45
  - screen: 20
  - follow_up: 25
  - compare: 5
  - market: 5

Top 规则模式:
  - analyze_stock: 40
  - follow_up_context: 25
  - screen_stocks: 20

失败样本数：15
============================================================
```

### 2. 获取统计对象

```python
from src.conversation.agent import get_intent_stats

stats = get_intent_stats()

# 访问详细数据
print(f"规则匹配率：{stats.rule_match_count / stats.total_requests * 100:.1f}%")
print(f"失败样本：{stats.failed_inputs[:5]}")  # 查看前 5 个失败样本
```

### 3. 导出报告

```python
from src.conversation.agent import get_intent_stats

stats = get_intent_stats()

# 导出 JSON 报告
report = stats.export_report("intent_stats_report.json")
```

报告格式：
```json
{
  "generated_at": "2026-03-21T13:37:42.024087",
  "summary": {
    "total_requests": 8,
    "rule_match_count": 8,
    "llm_fallback_count": 0,
    "rule_match_rate": "100.0%",
    "intent_distribution": {"analyze": 2, "screen": 1},
    "top_rule_patterns": {"analyze_stock": 2},
    "failed_samples_count": 0
  },
  "failed_samples": [
    {
      "input": "帮我看看那个排名第一的公司",
      "intent": "analyze",
      "timestamp": "2026-03-21T13:37:42.024087"
    }
  ]
}
```

### 4. 程序退出自动导出

系统会在程序退出时自动导出报告到 `intent_stats_report.json`：

```python
# 无需手动调用，退出时自动执行
# 报告文件：intent_stats_report.json
```

## 优化流程

### 基于统计数据的持续优化

1. **收集数据**：运行 Agent 一段时间，收集使用数据
2. **查看报告**：检查 `intent_stats_report.json`
3. **分析失败样本**：查看 `failed_samples` 中的输入
4. **添加规则**：为高频失败模式添加新的规则匹配
5. **验证效果**：再次运行，观察规则匹配率是否提升

### 示例：优化失败样本

假设报告中显示失败样本：
```json
"failed_samples": [
  {"input": "第一只详细分析", "intent": "analyze"},
  {"input": "看看排名第三的", "intent": "analyze"}
]
```

可以添加新的触发词到 `_rule_based_intent` 方法：
```python
# 添加新的触发词
triggers = ['详细', '分析', '看看', '研究', '诊断', '排名']
```

## 规则模式说明

| 模式名 | 触发场景 |
|--------|----------|
| `analyze_stock` | 分析单只股票 |
| `screen_stocks` | 选股筛选 |
| `compare_stocks` | 股票对比 |
| `market_overview` | 市场概览 |
| `portfolio_analyze` | 持仓分析 |
| `multi_agent_analyze` | 多智能体深度分析 |
| `screen_analyze` | 分析选股结果中的第 N 只 |
| `screen_info` | 查询选股结果信息 |
| `screen_compare` | 对比选股结果 |
| `follow_up_context` | 基于上下文的追问 |
| `follow_up_recent` | 基于最近股票的追问 |
| `llm_extracted_code` | 规则命中意图但代码无效，由 LLM 补出代码 |
| `none` | 规则未命中任何模式 |

## 注意事项

1. **隐私保护**：失败样本保存的是**用户原始输入文本**和意图类型，不保存完整对话历史。
   `intent_stats_report.json` 写在仓库根目录并已被 `.gitignore` 忽略——不要提交它，也不要在公开场合贴出内容。
2. **内存限制**：最多保存 100 条失败样本，超出后自动丢弃最早的
3. **性能影响**：统计功能开销极小（微秒级），不影响正常使用
4. **报告覆盖**：每次程序退出会覆盖之前的报告文件，如需保留请手动备份

## API 参考

### `IntentStats` 类

```python
class IntentStats:
    def record_rule_match(intent: str, pattern: str = "") -> None
    def record_llm_fallback(intent: str, user_input: str = "") -> None
    def get_summary() -> Dict[str, Any]
    def export_report(filepath: str = "intent_stats_report.json") -> Dict
```

### 辅助函数

```python
def get_intent_stats() -> IntentStats
def print_intent_stats() -> None
```


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
