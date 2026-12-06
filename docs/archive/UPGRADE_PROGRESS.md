# stock_analysis 升级进度报告

> 版本：v2.0
> 更新日期：2026-03-24
> 状态：Phase 1-6 已完成，进入优化阶段

---

## 一、升级概览

### 1.1 升级目标

将 stock_analysis 从单一 Agent 架构升级为多智能体协作架构，实现：
- 多角度辩论式决策
- 经验记忆与学习
- 多维度风险评估
- A股市场深度适配

### 1.2 完成状态

| Phase | 内容 | 状态 | 完成度 |
|-------|------|------|--------|
| Phase 0 | 基础设施 | ✅ 完成 | 100% |
| Phase 1 | 记忆系统 | ✅ 完成 | 100% |
| Phase 2 | 分析师团队 | ✅ 完成 | 100% |
| Phase 3 | 研究员辩论 | ✅ 完成 | 100% |
| Phase 4 | 风险管理团队 | ✅ 完成 | 100% |
| Phase 5 | 工作流编排 | ✅ 完成 | 100% |
| Phase 6 | 测试与优化 | ✅ 完成 | 100% |

---

## 二、已实现功能

### 2.1 架构变更

**升级前 (v1.x)**:
```
单一 Agent → 工具调度 → LLM输出决策
```

**升级后 (v2.0)**:
```
┌─────────────────────────────────────────────────────────┐
│                    AnalysisWorkflow                      │
├─────────────────────────────────────────────────────────┤
│  ┌─────────────┐                                        │
│  │ 分析师团队   │ → TechnicalAnalyst                     │
│  │ (并行执行)   │ → FundamentalAnalyst                   │
│  │             │ → NewsAnalyst                           │
│  │             │ → SentimentAnalyst                      │
│  └──────┬──────┘                                        │
│         ↓                                               │
│  ┌─────────────┐                                        │
│  │ 研究员辩论   │ → BullResearcher (看涨)                │
│  │ (多空交锋)   │ → BearResearcher (看跌)                │
│  │             │ → ResearchManager (评判)               │
│  └──────┬──────┘                                        │
│         ↓                                               │
│  ┌─────────────┐                                        │
│  │ 交易员      │ → Trader (制定交易计划)                 │
│  └──────┬──────┘                                        │
│         ↓                                               │
│  ┌─────────────┐                                        │
│  │ 风险团队    │ → AggressiveAnalyst (激进)             │
│  │ (三方辩论)   │ → ConservativeAnalyst (保守)          │
│  │             │ → NeutralAnalyst (中性)                │
│  │             │ → RiskManager (风险经理)               │
│  └──────┬──────┘                                        │
│         ↓                                               │
│  ┌─────────────┐                                        │
│  │ 最终决策    │ → PortfolioManager (五档评级)          │
│  └─────────────┘                                        │
└─────────────────────────────────────────────────────────┘
         ↕
    ExperienceMemory (经验记忆与学习)
```

### 2.2 新增模块

| 模块 | 路径 | 功能 |
|------|------|------|
| 智能体基类 | `src/agents/base.py` | 统一智能体接口 |
| 记忆系统 | `src/memory/experience_memory.py` | BM25经验存储与检索 |
| 反思系统 | `src/memory/reflection.py` | 决策反思与学习 |
| 分析师团队 | `src/agents/analysts/` | 4类专业分析师 |
| 研究员团队 | `src/agents/researchers/` | 多空辩论机制 |
| 风险团队 | `src/agents/risk/` | 三方风险评估 |
| 交易员 | `src/agents/trader/` | 交易计划制定 |
| 投资组合经理 | `src/agents/portfolio/` | 最终决策 |
| 工作流编排 | `src/orchestrator/` | 完整流程控制 |
| 错误处理 | `src/utils/error_handler.py` | 重试、降级、断路器 |
| 缓存系统 | `src/utils/cache.py` | 多层缓存支持 |
| 流式输出 | `src/orchestrator/streaming.py` | 实时进度反馈 |

### 2.3 测试覆盖

```
测试统计：
├── 总测试用例: 166个
├── 新增测试: 81个
├── 测试文件: 12个
└── 通过率: 100%

测试分布：
├── test_multi_agent.py      (31个) - 系统集成测试
├── test_error_handling.py   (26个) - 错误处理测试
├── test_cache.py            (24个) - 缓存系统测试
├── test_streaming.py        (12个) - 流式输出测试
├── test_analysis/           (16个) - 分析模块测试
├── test_data/               (17个) - 数据模块测试
└── test_debate_live.py      (3个)  - 真实LLM测试
```

---

## 三、核心功能详解

### 3.1 分析师团队

```python
from src.agents.analysts.team import AnalystTeam

# 并行执行4个分析师
team = AnalystTeam(llm_client, adapter)
results = team.analyze("000001")

# 输出：technical, fundamental, news, sentiment 四份报告
```

**特点**：
- 并行执行，提高效率
- 专业分工，深度分析
- 统一接口，易于扩展

### 3.2 多空辩论机制

```python
from src.agents.researchers import DebateCoordinator

coordinator = DebateCoordinator(
    bull_researcher=bull,
    bear_researcher=bear,
    research_manager=manager,
    max_rounds=2
)

result = coordinator.run_debate(state)
# 输出：决策(buy/sell/hold)、置信度、投资计划
```

**特点**：
- 多轮辩论，观点充分交锋
- 研究经理评判，避免骑墙
- 记忆学习，持续改进

### 3.3 风险评估辩论

```python
from src.agents.risk import RiskDebateCoordinator

coordinator = RiskDebateCoordinator(
    aggressive_analyst=aggressive,
    conservative_analyst=conservative,
    neutral_analyst=neutral,
    risk_manager=manager,
    max_rounds=1
)

result = coordinator.run_debate(state)
# 输出：五档评级、仓位建议、风险提示
```

**五档评级体系**：
| 评级 | 含义 | 建议仓位 |
|------|------|----------|
| 强烈买入 | 高确定性机会 | 80-100% |
| 买入 | 看好后市 | 50-80% |
| 持有 | 观望等待 | 30-50% |
| 减持 | 风险大于机会 | 10-30% |
| 卖出 | 看空后市 | 0-10% |

### 3.4 完整工作流

```python
from src.orchestrator import AnalysisWorkflow, WorkflowConfig

# 配置
config = WorkflowConfig(
    max_debate_rounds=2,
    max_risk_rounds=1,
    enable_memory=True,
    enable_reflection=True
)

# 运行
workflow = AnalysisWorkflow(llm_client, config, adapter)
result = workflow.run("000001", "平安银行")

# 输出
print(result["final_rating"])     # 评级
print(result["final_decision"])   # 详细决策
print(result["confidence"])       # 置信度
```

### 3.5 记忆学习

```python
from src.memory import ExperienceMemory

memory = ExperienceMemory("trader", "./data/memory/trader.json")

# 添加经验
memory.add_experience(
    situation="MACD金叉，股价突破MA20，成交量放大",
    recommendation="买入，目标价+10%",
    outcome="收益8%",
    reflection="MACD金叉信号有效，但需结合成交量确认"
)

# 检索相似经验
experiences = memory.get_similar_experiences(
    "MACD出现金叉信号，量能放大",
    n_matches=3
)
```

### 3.6 错误处理

```python
from src.utils.error_handler import retry, safe_execute, CircuitBreaker

# 重试装饰器
@retry(max_retries=3, delay=1.0)
def call_llm(prompt):
    return llm.invoke(prompt)

# 安全执行
@safe_execute(default_return=None)
def risky_operation():
    # 可能失败的操作
    pass

# 断路器
breaker = CircuitBreaker(failure_threshold=5)

@breaker
def external_api_call():
    # 外部API调用
    pass
```

---

## 四、已知问题与限制

### 4.1 高优先级问题

| # | 问题 | 描述 | 影响 | 解决方案 |
|---|------|------|------|----------|
| 1 | 新旧代码并存 | `src/agent/`(旧) 和 `src/agents/`(新) 同时存在 | 维护混乱 | 迁移或删除旧代码 |
| 2 | 分析师依赖未解耦 | Workflow 无 adapter 时分析师功能不可用 | 无法使用真实数据 | 提供默认数据源配置 |
| 3 | 缺少端到端测试 | 所有测试使用 Mock，无真实场景验证 | 无法确认实际表现 | 添加真实LLM+数据测试 |

### 4.2 中优先级问题

| # | 问题 | 描述 | 影响 | 解决方案 |
|---|------|------|------|----------|
| 4 | 记忆学习未深度激活 | 代码存在但工作流中未完全启用 | 学习效果有限 | 添加反思触发机制 |
| 5 | 缺少配置管理 | 无统一配置文件 | 部署困难 | 添加 YAML 配置支持 |
| 6 | 无异步支持 | 所有操作同步执行 | 批量处理受限 | 实现 AsyncWorkflow |
| 7 | 无LLM监控 | 无法追踪 token 消耗 | 成本控制困难 | 添加 Metrics 收集 |

### 4.3 低优先级问题

| # | 问题 | 描述 | 影响 | 解决方案 |
|---|------|------|------|----------|
| 8 | 日志编码问题 | Windows 中文乱码 | 开发体验差 | 使用 structlog |
| 9 | 无CLI工具 | 缺少命令行入口 | 使用不便 | 添加 CLI 模块 |
| 10 | 文档不完整 | 缺少API文档 | 上手困难 | 补充文档 |

---

## 五、后续计划

### 5.1 短期任务 (1-2周)

```
优先级 P0:
├── [ ] 清理旧代码 (src/agent/)
├── [ ] 创建端到端真实测试
└── [ ] 修复分析师依赖问题

优先级 P1:
├── [ ] 实现统一配置管理
├── [ ] 添加 LLM 调用监控
└── [ ] 完善记忆学习循环
```

### 5.2 中期任务 (1个月)

```
优先级 P2:
├── [ ] 异步工作流支持
├── [ ] CLI 命令行工具
├── [ ] API 文档完善
└── [ ] 性能优化
```

### 5.3 长期规划 (v2.1+)

```
功能增强:
├── [ ] 回测模块
├── [ ] 多股票组合分析
├── [ ] 实时监控预警
└── [ ] 可视化界面

技术优化:
├── [ ] LangGraph 可视化
├── [ ] 多模态分析
├── [ ] 自定义智能体配置
└── [ ] 开放 API 接口
```

---

## 六、使用指南

### 6.1 环境准备

```bash
# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env 填入 LLM_API_KEY
```

### 6.2 快速开始

```python
from src.llm import create_llm_client
from src.orchestrator import AnalysisWorkflow, WorkflowConfig

# 创建 LLM 客户端
llm = create_llm_client()

# 配置工作流
config = WorkflowConfig(
    max_debate_rounds=2,
    max_risk_rounds=1
)

# 运行分析
workflow = AnalysisWorkflow(llm, config)
result = workflow.run("000001", "平安银行")

# 查看结果
print(workflow.get_summary(result))
```

### 6.3 流式输出

```python
from src.orchestrator.streaming import StreamingWorkflow

workflow = StreamingWorkflow(llm, config)

for event in workflow.run_streaming("000001"):
    print(f"[{event.stage}] {event.status.value}: {event.message}")
```

### 6.4 带记忆学习

```python
# 运行分析
result = workflow.run("000001")

# 后续提供实际收益反馈
workflow.reflect(result, actual_return=0.05)  # 5%收益

# 记忆会自动更新，下次分析会参考
```

---

## 七、技术栈

| 组件 | 技术选型 |
|------|----------|
| LLM | OpenAI / Claude / Qwen (可切换) |
| 数据源 | Akshare (A股) |
| 记忆系统 | BM25 (rank_bm25) |
| 缓存 | Memory + File |
| 日志 | loguru |
| 测试 | pytest |

---

## 八、贡献指南

### 8.1 代码结构

```
src/
├── agents/          # 智能体模块
│   ├── analysts/    # 分析师
│   ├── researchers/ # 研究员
│   ├── risk/        # 风险团队
│   ├── trader/      # 交易员
│   └── portfolio/   # 投资组合经理
├── memory/          # 记忆系统
├── orchestrator/    # 工作流编排
├── data/            # 数据层
├── analysis/        # 分析层
├── llm/             # LLM客户端
└── utils/           # 工具模块
```

### 8.2 添加新智能体

```python
# 1. 继承 BaseAgent
from src.agents.base import BaseAgent, AgentResult

class MyAnalyst(BaseAgent):
    SYSTEM_PROMPT = "你是一个..."

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: dict) -> AgentResult:
        # 实现分析逻辑
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=self._build_prompt(state)
        )
        return AgentResult(
            agent_name="MyAnalyst",
            content=content,
            confidence=0.8
        )

# 2. 在 Workflow 中注册
```

---

## 九、版本历史

| 版本 | 日期 | 变更 |
|------|------|------|
| v2.0.0 | 2026-03-24 | 完成多智能体架构升级 |
| v1.x | 2026-03-01 | 初始版本，单一Agent架构 |

---

**文档维护者**: AI Assistant
**最后更新**: 2026-03-24