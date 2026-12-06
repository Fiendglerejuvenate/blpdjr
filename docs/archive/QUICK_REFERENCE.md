# 多智能体系统快速参考

## 目录结构

```
src/
├── agents/                    # 智能体模块 (v2.0)
│   ├── __init__.py
│   ├── base.py               # 基类定义
│   ├── types.py              # 类型定义
│   │
│   ├── analysts/             # 分析师团队
│   │   ├── __init__.py
│   │   ├── technical_analyst.py
│   │   ├── fundamental_analyst.py
│   │   ├── news_analyst.py
│   │   ├── sentiment_analyst.py
│   │   └── team.py           # 团队协调器
│   │
│   ├── researchers/          # 研究员团队
│   │   ├── __init__.py
│   │   ├── bull_researcher.py
│   │   ├── bear_researcher.py
│   │   ├── research_manager.py
│   │   └── debate_coordinator.py
│   │
│   ├── risk/                 # 风险团队
│   │   ├── __init__.py
│   │   ├── aggressive_analyst.py
│   │   ├── conservative_analyst.py
│   │   ├── neutral_analyst.py
│   │   ├── risk_manager.py
│   │   └── risk_debate_coordinator.py
│   │
│   ├── trader/               # 交易员
│   │   ├── __init__.py
│   │   └── trader.py
│   │
│   └── portfolio/            # 投资组合经理
│       ├── __init__.py
│       └── portfolio_manager.py
│
├── memory/                    # 记忆系统
│   ├── __init__.py
│   ├── experience_memory.py  # BM25记忆
│   └── reflection.py         # 反思学习
│
├── orchestrator/              # 工作流编排
│   ├── __init__.py
│   ├── states.py             # 状态定义
│   ├── workflow.py           # 主工作流
│   └── streaming.py          # 流式输出
│
└── utils/                     # 工具模块
    ├── error_handler.py      # 错误处理
    └── cache.py              # 缓存系统
```

## 核心类

### BaseAgent

```python
class BaseAgent(ABC):
    def __init__(self, name: str, llm_client, memory=None):
        self.name = name
        self.llm = llm_client
        self.memory = memory

    @abstractmethod
    def execute(self, state: Dict[str, Any]) -> AgentResult:
        pass

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        pass
```

### AgentResult

```python
@dataclass
class AgentResult:
    agent_name: str
    content: str
    confidence: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)
```

### WorkflowConfig

```python
@dataclass
class WorkflowConfig:
    max_debate_rounds: int = 2
    max_risk_rounds: int = 1
    selected_analysts: Optional[List[str]] = None
    enable_memory: bool = True
    enable_reflection: bool = True
```

## 快速使用

### 1. 基本使用

```python
from src.llm import create_llm_client
from src.orchestrator import AnalysisWorkflow

llm = create_llm_client()
workflow = AnalysisWorkflow(llm)
result = workflow.run("000001")
```

### 2. 自定义配置

```python
from src.orchestrator import WorkflowConfig

config = WorkflowConfig(
    max_debate_rounds=3,
    max_risk_rounds=2,
    enable_memory=True
)
workflow = AnalysisWorkflow(llm, config)
```

### 3. 流式输出

```python
from src.orchestrator.streaming import StreamingWorkflow

workflow = StreamingWorkflow(llm, config)
for event in workflow.run_streaming("000001"):
    print(f"[{event.stage}] {event.message}")
```

### 4. 使用缓存

```python
from src.utils.cache import get_cache, cached

cache = get_cache()

# 手动缓存
cache.set_analyst_report("000001", "technical", report)

# 装饰器缓存
@cached("my_function", ttl=3600)
def expensive_operation(x):
    return x * 2
```

### 5. 错误处理

```python
from src.utils.error_handler import retry, safe_execute

@retry(max_retries=3, delay=1.0)
def call_external_api():
    return requests.get(url)

@safe_execute(default_return={})
def risky_function():
    return parse_response(data)
```

### 6. 记忆学习

```python
from src.memory import ExperienceMemory

memory = ExperienceMemory("my_agent", "./data/memory/my_memory.json")

# 添加经验
memory.add_experience(
    situation="市场情境描述",
    recommendation="建议内容",
    outcome="实际结果",
    reflection="反思总结"
)

# 检索相似经验
experiences = memory.get_similar_experiences("当前情境", n_matches=3)
```

## 导入参考

```python
# 智能体
from src.agents import (
    BaseAgent, AgentResult,
    BullResearcher, BearResearcher, ResearchManager, DebateCoordinator,
    AggressiveAnalyst, ConservativeAnalyst, NeutralAnalyst, RiskManager,
    Trader, PortfolioManager
)

# 工作流
from src.orchestrator import (
    AnalysisWorkflow, WorkflowConfig,
    create_workflow
)

# 状态
from src.orchestrator.states import (
    AnalysisState, DebateState, RiskDebateState,
    create_initial_state
)

# 记忆
from src.memory import ExperienceMemory
from src.memory.reflection import ReflectionSystem

# 工具
from src.utils.error_handler import retry, safe_execute, CircuitBreaker
from src.utils.cache import MemoryCache, FileCache, AnalysisCache, cached
```

## 常见问题

### Q: 如何添加新的分析师?

```python
from src.agents.base import BaseAgent, AgentResult

class MyAnalyst(BaseAgent):
    SYSTEM_PROMPT = "你是一个..."

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: dict) -> AgentResult:
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=self._build_prompt(state)
        )
        return AgentResult(
            agent_name="MyAnalyst",
            content=content,
            confidence=0.8
        )
```

### Q: 如何自定义工作流?

继承 `AnalysisWorkflow` 并重写相关方法：

```python
class MyWorkflow(AnalysisWorkflow):
    def run(self, stock_code: str) -> dict:
        # 自定义流程
        pass
```

### Q: 如何切換LLM?

修改 `.env` 文件或直接创建客户端：

```python
from src.llm import create_llm_client

# 使用环境变量
llm = create_llm_client()

# 指定provider
llm = create_llm_client(provider="openai", model="gpt-4")
```

---

*最后更新: 2026-03-24*

---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
