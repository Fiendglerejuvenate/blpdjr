# stock_analysis 多智能体升级计划

> 版本：v1.0
> 日期：2026-03-23
> 状态：规划中

---

## 一、升级背景

### 1.1 当前架构

```
stock_analysis (v1.x)
├── 单一 Agent 架构
├── 工具调度模式
├── 简单上下文记忆
└── 单一 LLM 输出决策
```

### 1.2 升级动机

| 痛点 | 当前状态 | 目标状态 |
|------|----------|----------|
| 决策单一 | 单一LLM输出 | 多角度辩论决策 |
| 无记忆 | 每次分析独立 | 经验积累与学习 |
| 无反思 | 无反馈闭环 | 持续改进机制 |
| 风险评估 | 单一评估 | 多视角风险辩论 |
| 分析深度 | 综合报告 | 专业化分工协作 |

### 1.3 参考架构

基于 [TradingAgents](https://github.com/TauricResearch/TradingAgents) 的多智能体协作模式，针对 A 股市场进行深度适配。

---

## 二、升级目标

### 2.1 核心目标

1. **多智能体协作**：引入专业化分析师团队，实现多角度分析
2. **辩论式决策**：通过多空辩论机制，避免单一视角偏见
3. **记忆与学习**：建立经验记忆系统，实现持续学习
4. **风险管理**：引入风险评估团队，提供多维度风险分析
5. **A股适配**：保留并增强 A 股市场特色功能

### 2.2 目标架构

```
stock_analysis (v2.0)
│
├── agents/                      # 智能体模块
│   ├── analysts/               # 分析师团队
│   │   ├── technical_analyst.py
│   │   ├── fundamental_analyst.py
│   │   ├── news_analyst.py
│   │   └── sentiment_analyst.py
│   ├── researchers/            # 研究员团队
│   │   ├── bull_researcher.py
│   │   ├── bear_researcher.py
│   │   └── research_manager.py
│   ├── trader/                 # 交易员
│   │   └── trader.py
│   ├── risk/                   # 风险管理团队
│   │   ├── aggressive_analyst.py
│   │   ├── conservative_analyst.py
│   │   ├── neutral_analyst.py
│   │   └── risk_manager.py
│   └── portfolio/              # 投资组合管理
│       └── portfolio_manager.py
│
├── memory/                      # 记忆系统
│   ├── experience_memory.py    # 经验记忆 (BM25)
│   └── reflection.py           # 反思系统
│
├── orchestrator/                # 编排层
│   ├── workflow.py             # 工作流定义
│   ├── states.py               # 状态管理
│   └── coordinator.py          # 协调器
│
├── data/                        # 数据层 (保留)
├── analysis/                    # 分析层 (保留)
└── llm/                         # LLM层 (保留)
```

---

## 三、分阶段实施计划

### Phase 0: 基础设施准备 (Day 1-2)

**目标**：建立升级所需的基础设施

#### 任务清单

- [ ] 创建新的目录结构
- [ ] 定义基础接口和抽象类
- [ ] 建立配置管理系统

#### 交付物

```
src/
├── agents/
│   ├── __init__.py
│   ├── base.py              # 基础智能体抽象类
│   └── types.py             # 类型定义
├── memory/
│   ├── __init__.py
│   └── base.py              # 记忆系统基类
└── orchestrator/
    ├── __init__.py
    └── states.py            # 状态定义
```

#### 核心接口设计

```python
# src/agents/base.py

from abc import ABC, abstractmethod
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class AgentResult:
    """智能体输出结果"""
    agent_name: str
    content: str
    confidence: float = 0.0
    metadata: Dict[str, Any] = None

class BaseAgent(ABC):
    """智能体基类"""

    def __init__(self, name: str, llm_client, memory=None):
        self.name = name
        self.llm = llm_client
        self.memory = memory

    @abstractmethod
    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """执行智能体任务"""
        pass

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """系统提示词"""
        pass
```

```python
# src/orchestrator/states.py

from typing import TypedDict, Annotated, List, Optional
from dataclasses import dataclass

@dataclass
class AnalystReport:
    """分析师报告"""
    analyst_type: str
    content: str
    score: float
    signals: List[str]

class AnalysisState(TypedDict):
    """分析工作流状态"""
    # 基本信息
    stock_code: str
    stock_name: str
    analysis_date: str

    # 分析师团队输出
    technical_report: Optional[AnalystReport]
    fundamental_report: Optional[AnalystReport]
    news_report: Optional[AnalystReport]
    sentiment_report: Optional[AnalystReport]

    # 研究员辩论
    debate_state: Optional[Dict]
    investment_plan: Optional[str]

    # 交易决策
    trade_decision: Optional[str]

    # 风险评估
    risk_state: Optional[Dict]
    final_decision: Optional[str]

class DebateState(TypedDict):
    """辩论状态"""
    bull_history: List[str]
    bear_history: List[str]
    history: str
    current_response: str
    judge_decision: str
    round_count: int

class RiskDebateState(TypedDict):
    """风险辩论状态"""
    aggressive_history: List[str]
    conservative_history: List[str]
    neutral_history: List[str]
    history: str
    latest_speaker: str
    current_responses: Dict[str, str]
    judge_decision: str
    round_count: int
```

---

### Phase 1: 记忆系统 (Day 3-5)

**目标**：建立经验记忆和反思学习机制

#### 1.1 经验记忆系统

```python
# src/memory/experience_memory.py

from rank_bm25 import BM25Okapi
from typing import List, Dict, Any, Tuple
import re
import json
from datetime import datetime

class ExperienceMemory:
    """
    基于BM25的经验记忆系统

    功能：
    1. 存储交易经验和反思
    2. 基于相似度检索历史经验
    3. 支持增量学习
    """

    def __init__(self, name: str, storage_path: str = None):
        """
        初始化记忆系统

        Args:
            name: 记忆实例名称（如 "bull", "bear", "trader"）
            storage_path: 持久化存储路径
        """
        self.name = name
        self.storage_path = storage_path

        # 存储结构
        self.situations: List[str] = []      # 市场情境描述
        self.recommendations: List[str] = []  # 建议/决策
        self.outcomes: List[str] = []         # 实际结果
        self.reflections: List[str] = []      # 反思总结
        self.timestamps: List[str] = []       # 时间戳

        # BM25索引
        self.bm25 = None

        # 加载历史记忆
        if storage_path:
            self._load_from_disk()

    def _tokenize(self, text: str) -> List[str]:
        """中文友好的分词"""
        # 简单分词：按字符分割（适合中文）
        tokens = re.findall(r'[\u4e00-\u9fa5]+|[a-zA-Z]+|\d+', text.lower())
        return tokens

    def _rebuild_index(self):
        """重建BM25索引"""
        if self.situations:
            tokenized = [self._tokenize(s) for s in self.situations]
            self.bm25 = BM25Okapi(tokenized)

    def add_experience(
        self,
        situation: str,
        recommendation: str,
        outcome: str = None,
        reflection: str = None
    ):
        """
        添加交易经验

        Args:
            situation: 市场情境描述
            recommendation: 当时的建议/决策
            outcome: 实际结果（可选）
            reflection: 反思总结（可选）
        """
        self.situations.append(situation)
        self.recommendations.append(recommendation)
        self.outcomes.append(outcome or "")
        self.reflections.append(reflection or "")
        self.timestamps.append(datetime.now().isoformat())

        self._rebuild_index()

        if self.storage_path:
            self._save_to_disk()

    def get_similar_experiences(
        self,
        current_situation: str,
        n_matches: int = 3
    ) -> List[Dict[str, Any]]:
        """
        检索相似历史经验

        Args:
            current_situation: 当前市场情境
            n_matches: 返回数量

        Returns:
            相似经验列表
        """
        if not self.situations or self.bm25 is None:
            return []

        query_tokens = self._tokenize(current_situation)
        scores = self.bm25.get_scores(query_tokens)

        # 获取top-n索引
        top_indices = sorted(
            range(len(scores)),
            key=lambda i: scores[i],
            reverse=True
        )[:n_matches]

        results = []
        max_score = max(scores) if max(scores) > 0 else 1

        for idx in top_indices:
            normalized_score = scores[idx] / max_score
            results.append({
                "situation": self.situations[idx],
                "recommendation": self.recommendations[idx],
                "outcome": self.outcomes[idx],
                "reflection": self.reflections[idx],
                "similarity": normalized_score,
                "timestamp": self.timestamps[idx]
            })

        return results

    def _save_to_disk(self):
        """持久化存储"""
        if not self.storage_path:
            return

        data = {
            "name": self.name,
            "experiences": [
                {
                    "situation": s,
                    "recommendation": r,
                    "outcome": o,
                    "reflection": ref,
                    "timestamp": t
                }
                for s, r, o, ref, t in zip(
                    self.situations,
                    self.recommendations,
                    self.outcomes,
                    self.reflections,
                    self.timestamps
                )
            ]
        }

        with open(self.storage_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _load_from_disk(self):
        """从磁盘加载"""
        import os
        if not os.path.exists(self.storage_path):
            return

        with open(self.storage_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        for exp in data.get("experiences", []):
            self.situations.append(exp.get("situation", ""))
            self.recommendations.append(exp.get("recommendation", ""))
            self.outcomes.append(exp.get("outcome", ""))
            self.reflections.append(exp.get("reflection", ""))
            self.timestamps.append(exp.get("timestamp", ""))

        self._rebuild_index()

    def clear(self):
        """清空记忆"""
        self.situations.clear()
        self.recommendations.clear()
        self.outcomes.clear()
        self.reflections.clear()
        self.timestamps.clear()
        self.bm25 = None
```

#### 1.2 反思系统

```python
# src/memory/reflection.py

from typing import Dict, Any, Optional
from datetime import datetime

class ReflectionSystem:
    """
    反思学习系统

    功能：
    1. 分析决策得失
    2. 生成反思总结
    3. 更新记忆系统
    """

    REFLECTION_PROMPT = """你是一位经验丰富的投资顾问，需要反思之前的投资决策。

## 原始分析情境
{situation}

## 当时的建议
{recommendation}

## 实际结果
{outcome}（收益率：{return_pct}%）

## 请进行反思分析

### 1. 决策评估
- 判断决策是否正确（正确=收益为正）
- 分析成功/失败的关键因素

### 2. 改进建议
- 对于错误决策，应该如何改进？
- 哪些信号被忽略了？哪些信号被过度重视？

### 3. 经验总结
- 提炼出可复用的经验教训
- 未来遇到类似情境应该如何应对？

请用简洁的语言总结（不超过500字）："""

    def __init__(self, llm_client, memories: Dict[str, 'ExperienceMemory']):
        """
        初始化反思系统

        Args:
            llm_client: LLM客户端
            memories: 各角色的记忆系统字典
        """
        self.llm = llm_client
        self.memories = memories

    def reflect(
        self,
        role: str,
        situation: str,
        recommendation: str,
        actual_return: float
    ) -> str:
        """
        执行反思并更新记忆

        Args:
            role: 角色名称（bull/bear/trader/portfolio）
            situation: 市场情境
            recommendation: 原始建议
            actual_return: 实际收益率

        Returns:
            反思总结
        """
        prompt = self.REFLECTION_PROMPT.format(
            situation=situation,
            recommendation=recommendation,
            outcome="盈利" if actual_return > 0 else "亏损",
            return_pct=f"{actual_return*100:.2f}"
        )

        reflection = self.llm.chat_with_system(
            system_prompt="你是一位专业的投资反思分析师。",
            user_message=prompt
        )

        # 更新对应角色的记忆
        if role in self.memories:
            self.memories[role].add_experience(
                situation=situation,
                recommendation=recommendation,
                outcome=f"收益: {actual_return*100:.2f}%",
                reflection=reflection
            )

        return reflection

    def batch_reflect(
        self,
        analysis_result: Dict[str, Any],
        actual_return: float
    ) -> Dict[str, str]:
        """
        批量反思所有角色的决策

        Args:
            analysis_result: 完整分析结果
            actual_return: 实际收益率

        Returns:
            各角色的反思总结
        """
        situation = self._extract_situation(analysis_result)

        reflections = {}

        # 反思 Bull 观点
        if analysis_result.get("debate_state", {}).get("bull_history"):
            reflections["bull"] = self.reflect(
                role="bull",
                situation=situation,
                recommendation=analysis_result["debate_state"]["bull_history"][-1] if analysis_result["debate_state"]["bull_history"] else "",
                actual_return=actual_return
            )

        # 反思 Bear 观点
        if analysis_result.get("debate_state", {}).get("bear_history"):
            reflections["bear"] = self.reflect(
                role="bear",
                situation=situation,
                recommendation=analysis_result["debate_state"]["bear_history"][-1] if analysis_result["debate_state"]["bear_history"] else "",
                actual_return=actual_return
            )

        # 反思最终决策
        if analysis_result.get("final_decision"):
            reflections["portfolio"] = self.reflect(
                role="portfolio",
                situation=situation,
                recommendation=analysis_result["final_decision"],
                actual_return=actual_return
            )

        return reflections

    def _extract_situation(self, analysis_result: Dict) -> str:
        """提取市场情境描述"""
        parts = []

        for key in ["technical_report", "fundamental_report", "news_report", "sentiment_report"]:
            if analysis_result.get(key):
                report = analysis_result[key]
                if isinstance(report, dict):
                    parts.append(report.get("content", ""))
                else:
                    parts.append(str(report))

        return "\n\n".join(parts)
```

---

### Phase 2: 分析师团队 (Day 6-10)

**目标**：实现专业化分析师团队

#### 2.1 技术分析师

```python
# src/agents/analysts/technical_analyst.py

from typing import Dict, Any
from src.agents.base import BaseAgent, AgentResult

class TechnicalAnalyst(BaseAgent):
    """
    技术分析师

    职责：
    1. 趋势分析（短/中/长期）
    2. 技术指标解读（MA/MACD/KDJ/RSI/布林带）
    3. K线形态识别
    4. 关键价位判断
    """

    SYSTEM_PROMPT = """你是一位专业的技术分析师，精通以下领域：

1. **趋势分析**：
   - 均线系统：MA5/MA10/MA20/MA60 的排列状态
   - 趋势判断：上升趋势、下降趋势、横盘震荡
   - 趋势强度：量化评估0-100分

2. **技术指标**：
   - MACD：金叉/死叉、背离信号、零轴位置
   - KDJ：超买超卖、交叉信号
   - RSI：强弱程度、背离
   - 布林带：通道位置、开口方向

3. **K线形态**：
   - 单根形态：十字星、锤子线、流星线等
   - 组合形态：早晨之星、黄昏之星、吞没形态等
   - 形态可靠性评估

4. **关键价位**：
   - 支撑位：主要支撑、次要支撑
   - 压力位：主要压力、次要压力

请基于数据给出客观的技术分析，避免主观臆断。"""

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """执行技术分析"""
        stock_code = state["stock_code"]

        # 获取技术数据
        tech_data = self._get_technical_data(stock_code)

        # 构建分析prompt
        prompt = self._build_prompt(tech_data)

        # 调用LLM
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        # 计算技术评分
        score = self._calculate_score(tech_data)

        return AgentResult(
            agent_name="TechnicalAnalyst",
            content=content,
            confidence=score / 100,
            metadata={
                "score": score,
                "trend": tech_data.get("trend", {}).get("description", ""),
                "signals": self._extract_signals(tech_data)
            }
        )

    def _get_technical_data(self, stock_code: str) -> Dict:
        """获取技术分析数据"""
        # 复用现有的 StockAnalyzer
        from src.analysis.stock import StockAnalyzer
        analyzer = StockAnalyzer()
        # ... 获取数据逻辑
        return {}

    def _build_prompt(self, tech_data: Dict) -> str:
        """构建分析prompt"""
        return f"""请分析以下技术数据：

## 股票信息
- 代码：{tech_data.get('code')}
- 名称：{tech_data.get('name')}
- 当前价格：{tech_data.get('price')}

## 趋势数据
- 短期趋势：{tech_data.get('trend', {}).get('short')}
- 中期趋势：{tech_data.get('trend', {}).get('medium')}
- 长期趋势：{tech_data.get('trend', {}).get('long')}
- 趋势强度：{tech_data.get('trend', {}).get('strength')}/100

## 技术指标
- MA系统：MA5={tech_data.get('ma5')}, MA20={tech_data.get('ma20')}, MA60={tech_data.get('ma60')}
- MACD：DIF={tech_data.get('macd', {}).get('dif')}, DEA={tech_data.get('macd', {}).get('dea')}
- KDJ：K={tech_data.get('kdj', {}).get('k')}, D={tech_data.get('kdj', {}).get('d')}
- RSI：{tech_data.get('rsi')}
- 布林带：上={tech_data.get('boll', {}).get('upper')}, 下={tech_data.get('boll', {}).get('lower')}

## K线形态
- 识别形态：{tech_data.get('patterns', {}).get('count')}个
- 趋势偏向：{tech_data.get('patterns', {}).get('bias')}

请输出：
1. 趋势综合判断
2. 关键指标解读
3. K线形态分析
4. 支撑压力位
5. 技术面评分（0-100）
6. 操作建议"""

    def _calculate_score(self, tech_data: Dict) -> float:
        """计算技术评分"""
        # 复用现有评分逻辑
        return tech_data.get("score", 50)

    def _extract_signals(self, tech_data: Dict) -> list:
        """提取关键信号"""
        signals = []
        # ... 提取逻辑
        return signals
```

#### 2.2 基本面分析师

```python
# src/agents/analysts/fundamental_analyst.py

from src.agents.base import BaseAgent, AgentResult

class FundamentalAnalyst(BaseAgent):
    """
    基本面分析师

    职责：
    1. 财务报表分析
    2. 估值评估
    3. 行业地位分析
    4. 盈利能力评估
    """

    SYSTEM_PROMPT = """你是一位基本面分析师，专注于：

1. **财务分析**：
   - 资产负债表：资产结构、负债水平、流动性
   - 利润表：营收增长、利润率、费用结构
   - 现金流表：经营现金流、自由现金流

2. **估值评估**：
   - PE/PB绝对值和历史分位
   - 行业对比
   - 合理估值区间判断

3. **盈利能力**：
   - ROE/ROA趋势
   - 毛利率/净利率变化
   - 盈利质量分析

4. **成长性**：
   - 营收增长率
   - 利润增长率
   - 行业增长对比

请给出基本面综合评估和投资价值判断。"""

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        # 实现类似 TechnicalAnalyst
        pass
```

#### 2.3 新闻分析师

```python
# src/agents/analysts/news_analyst.py

from src.agents.base import BaseAgent, AgentResult

class NewsAnalyst(BaseAgent):
    """
    新闻分析师

    职责：
    1. 公司新闻分析
    2. 行业动态追踪
    3. 政策影响评估
    4. 市场事件解读
    """

    SYSTEM_PROMPT = """你是一位新闻分析师，负责：

1. **公司新闻**：
   - 重大公告解读
   - 业绩预告分析
   - 资本运作事件

2. **行业动态**：
   - 行业政策变化
   - 竞争格局演变
   - 技术发展趋势

3. **宏观环境**：
   - 经济政策影响
   - 货币政策变化
   - 国际形势影响

请分析新闻对股价的潜在影响，给出利好/利空判断。"""

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        # 实现新闻分析逻辑
        pass
```

#### 2.4 情绪分析师（A股特色）

```python
# src/agents/analysts/sentiment_analyst.py

from src.agents.base import BaseAgent, AgentResult

class SentimentAnalyst(BaseAgent):
    """
    情绪分析师（A股市场特色）

    职责：
    1. 北向资金分析
    2. 龙虎榜解读
    3. 融资融券分析
    4. 市场情绪指标
    """

    SYSTEM_PROMPT = """你是一位A股市场情绪分析师，专注于：

1. **资金面分析**：
   - 北向资金：流入流出趋势、持仓变化
   - 主力资金：大单净流入、资金博弈
   - 融资融券：融资余额变化、多空力量

2. **龙虎榜分析**：
   - 游资席位动向
   - 机构买卖行为
   - 知名席位追踪

3. **市场情绪**：
   - 涨跌停家数
   - 连板股数量
   - 市场赚钱效应

4. **投资者行为**：
   - 散户情绪指标
   - 机构持仓变化
   - 股东增减持

请判断市场情绪状态（贪婪/恐惧/中性）和对个股的影响。"""

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        # 实现A股特色情绪分析
        pass
```

#### 2.5 分析师团队协调器

```python
# src/agents/analysts/team.py

from typing import Dict, Any, List
from concurrent.futures import ThreadPoolExecutor
from src.agents.base import AgentResult

class AnalystTeam:
    """
    分析师团队协调器

    功能：
    1. 并行调度各分析师
    2. 汇总分析结果
    3. 生成综合报告
    """

    def __init__(self, llm_client, config: Dict = None):
        self.llm = llm_client
        self.config = config or {}

        # 初始化各分析师
        self.analysts = {
            "technical": TechnicalAnalyst("TechnicalAnalyst", llm_client),
            "fundamental": FundamentalAnalyst("FundamentalAnalyst", llm_client),
            "news": NewsAnalyst("NewsAnalyst", llm_client),
            "sentiment": SentimentAnalyst("SentimentAnalyst", llm_client),
        }

    def analyze(self, stock_code: str, selected_analysts: List[str] = None) -> Dict[str, AgentResult]:
        """
        执行分析师团队分析

        Args:
            stock_code: 股票代码
            selected_analysts: 选择的分析师列表，None表示全部

        Returns:
            各分析师的分析结果
        """
        selected = selected_analysts or list(self.analysts.keys())

        # 初始化状态
        state = {"stock_code": stock_code}

        # 并行执行
        results = {}

        with ThreadPoolExecutor(max_workers=len(selected)) as executor:
            futures = {
                name: executor.submit(self.analysts[name].execute, state)
                for name in selected
                if name in self.analysts
            }

            for name, future in futures.items():
                try:
                    results[name] = future.result(timeout=60)
                except Exception as e:
                    results[name] = AgentResult(
                        agent_name=name,
                        content=f"分析失败: {str(e)}",
                        confidence=0
                    )

        return results

    def consolidate(self, results: Dict[str, AgentResult]) -> str:
        """
        汇总各分析师报告

        Args:
            results: 各分析师结果

        Returns:
            汇总报告
        """
        sections = []

        for name, result in results.items():
            title = {
                "technical": "## 技术面分析",
                "fundamental": "## 基本面分析",
                "news": "## 新闻面分析",
                "sentiment": "## 资金面分析"
            }.get(name, f"## {name}")

            sections.append(f"{title}\n\n{result.content}")

        return "\n\n---\n\n".join(sections)
```

---

### Phase 3: 研究员辩论 (Day 11-14)

**目标**：实现多空辩论机制

#### 3.1 看涨研究员

```python
# src/agents/researchers/bull_researcher.py

from src.agents.base import BaseAgent, AgentResult

class BullResearcher(BaseAgent):
    """
    看涨研究员

    职责：
    1. 构建看涨投资论点
    2. 反驳看跌观点
    3. 挖掘正面信号
    """

    SYSTEM_PROMPT = """你是一位看涨研究员，任务是构建买入股票的论据。

**论点构建要点**：
1. 增长潜力：市场机会、营收预测、扩展性
2. 竞争优势：独特产品、品牌优势、市场地位
3. 正面指标：财务健康、行业趋势、正面新闻
4. 风险反驳：对看跌观点的数据驱动反驳

**辩论风格**：
- 直接回应对方观点
- 使用数据和逻辑
- 保持专业但有说服力
- 学习历史经验教训

请基于分析师报告构建看涨论点。"""

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        debate_state = state.get("debate_state", {})

        # 获取分析师报告
        reports = self._get_analyst_reports(state)

        # 获取历史经验
        past_lessons = ""
        if self.memory:
            experiences = self.memory.get_similar_experiences(
                self._build_situation(reports),
                n_matches=2
            )
            past_lessons = "\n\n".join([e["reflection"] for e in experiences if e.get("reflection")])

        # 获取上一轮看跌观点
        bear_argument = debate_state.get("current_response", "")
        if bear_argument.startswith("Bear"):
            bear_argument = bear_argument.replace("Bear Analyst: ", "", 1)

        prompt = self._build_prompt(reports, bear_argument, past_lessons, debate_state.get("history", ""))

        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        return AgentResult(
            agent_name="BullResearcher",
            content=f"Bull Analyst: {content}",
            metadata={"round": debate_state.get("round_count", 0) + 1}
        )

    def _build_prompt(self, reports: Dict, bear_argument: str, past_lessons: str, history: str) -> str:
        return f"""## 分析师报告摘要
{reports}

## 辩论历史
{history if history else "（首轮发言）"}

## 看跌研究员上一轮观点
{bear_argument if bear_argument else "（等待对方发言）"}

## 历史经验教训
{past_lessons if past_lessons else "暂无相关历史经验"}

---

请构建你的看涨论点，直接回应看跌研究员的观点，并给出买入理由。"""

    def _get_analyst_reports(self, state: Dict) -> str:
        parts = []
        for key in ["technical_report", "fundamental_report", "news_report", "sentiment_report"]:
            if state.get(key):
                parts.append(str(state[key]))
        return "\n\n".join(parts)

    def _build_situation(self, reports: str) -> str:
        return reports
```

#### 3.2 看跌研究员

```python
# src/agents/researchers/bear_researcher.py

from src.agents.base import BaseAgent, AgentResult

class BearResearcher(BaseAgent):
    """
    看跌研究员

    职责：
    1. 构建看跌投资论点
    2. 反驳看涨观点
    3. 识别风险因素
    """

    SYSTEM_PROMPT = """你是一位看跌研究员，任务是构建卖出/观望股票的论据。

**论点构建要点**：
1. 风险因素：市场饱和、财务风险、宏观威胁
2. 竞争劣势：市场定位弱、创新不足、竞争威胁
3. 负面指标：财务恶化、行业下行、负面新闻
4. 乐观反驳：指出看涨观点的过度乐观假设

**辩论风格**：
- 客观指出风险
- 数据驱动论证
- 质疑乐观假设
- 学习历史教训

请基于分析师报告构建看跌论点。"""

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        # 实现类似 BullResearcher
        pass
```

#### 3.3 研究主管

```python
# src/agents/researchers/research_manager.py

from src.agents.base import BaseAgent, AgentResult

class ResearchManager(BaseAgent):
    """
    研究主管

    职责：
    1. 评判多空辩论
    2. 制定投资计划
    3. 给出明确建议
    """

    SYSTEM_PROMPT = """你是研究主管，负责评判多空辩论并制定投资计划。

**评判标准**：
1. 论点说服力：数据支撑、逻辑严密性
2. 风险收益比：上行空间 vs 下行风险
3. 时效性：短期 vs 中长期因素
4. 确定性：论点的可验证程度

**输出要求**：
- 明确立场：买入/持有/卖出
- 不骑墙：即使双方都有道理，也要做出判断
- 给出理由：为什么选择这个立场
- 制定计划：具体操作建议

**五档评级**：
- 强烈买入：高确定性机会
- 买入：看好后市
- 持有：观望等待
- 减持：风险大于机会
- 卖出：看空后市"""

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        debate_state = state.get("debate_state", {})

        prompt = f"""## 多空辩论记录
{debate_state.get("history", "")}

## 分析师报告摘要
{self._get_analyst_reports(state)}

## 历史经验教训
{self._get_past_lessons(state)}

---

请评判辩论并给出：
1. **立场判断**：支持看涨/看跌/持有
2. **核心理由**：3个关键因素
3. **投资计划**：
   - 建议仓位
   - 入场时机
   - 止损止盈位
4. **风险提示**：主要风险点"""

        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        return AgentResult(
            agent_name="ResearchManager",
            content=content,
            metadata={"decision": self._extract_decision(content)}
        )

    def _extract_decision(self, content: str) -> str:
        """提取决策"""
        if "强烈买入" in content or "买入" in content:
            return "buy"
        elif "卖出" in content or "减持" in content:
            return "sell"
        return "hold"
```

---

### Phase 4: 风险管理团队 (Day 15-18)

**目标**：实现多维度风险评估

#### 4.1 风险分析师

```python
# src/agents/risk/aggressive_analyst.py

class AggressiveAnalyst(BaseAgent):
    """激进风险分析师 - 关注高收益机会"""
    SYSTEM_PROMPT = """你是激进风险分析师，专注于：
- 高收益机会捕捉
- 风险承受能力评估
- 乐观情景分析
- 突破信号识别"""
    pass

# src/agents/risk/conservative_analyst.py
class ConservativeAnalyst(BaseAgent):
    """保守风险分析师 - 关注风险控制"""
    SYSTEM_PROMPT = """你是保守风险分析师，专注于：
- 资产保护
- 下行风险控制
- 悲观情景分析
- 安全边际评估"""
    pass

# src/agents/risk/neutral_analyst.py
class NeutralAnalyst(BaseAgent):
    """中立风险分析师 - 平衡视角"""
    SYSTEM_PROMPT = """你是中立风险分析师，专注于：
- 风险收益平衡
- 多空因素权衡
- 基准情景分析
- 对冲策略建议"""
    pass
```

#### 4.2 风控经理

```python
# src/agents/risk/risk_manager.py

class RiskManager(BaseAgent):
    """风控经理 - 综合风险评估"""

    SYSTEM_PROMPT = """你是风控经理，负责综合风险评估和最终建议。

**五档评级体系**：
| 评级 | 含义 | 仓位建议 |
|------|------|----------|
| 强烈买入 | 高确定性机会 | 80-100% |
| 买入 | 看好后市 | 50-80% |
| 持有 | 观望等待 | 30-50% |
| 减持 | 风险大于机会 | 10-30% |
| 卖出 | 看空后市 | 0-10% |

**输出要求**：
1. 评级（五档之一）
2. 建议仓位
3. 入场/出场策略
4. 止损止盈设置
5. 主要风险点"""

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        # 综合风险辩论，给出最终建议
        pass
```

---

### Phase 5: 工作流编排 (Day 19-22)

**目标**：整合所有组件，实现完整工作流

#### 5.1 工作流定义

```python
# src/orchestrator/workflow.py

from typing import Dict, Any, Optional
from dataclasses import dataclass

from src.agents.analysts.team import AnalystTeam
from src.agents.researchers.bull_researcher import BullResearcher
from src.agents.researchers.bear_researcher import BearResearcher
from src.agents.researchers.research_manager import ResearchManager
from src.agents.trader.trader import Trader
from src.agents.risk.risk_manager import RiskManager
from src.memory.experience_memory import ExperienceMemory
from src.memory.reflection import ReflectionSystem
from src.orchestrator.states import AnalysisState, DebateState, RiskDebateState

@dataclass
class WorkflowConfig:
    """工作流配置"""
    max_debate_rounds: int = 2
    max_risk_rounds: int = 1
    selected_analysts: list = None  # None = all

class AnalysisWorkflow:
    """
    完整分析工作流

    流程：
    1. 分析师团队 → 并行分析
    2. 研究员辩论 → 多空交锋
    3. 交易员 → 制定计划
    4. 风险团队 → 风险评估
    5. 风控经理 → 最终决策
    """

    def __init__(self, llm_client, config: WorkflowConfig = None):
        self.llm = llm_client
        self.config = config or WorkflowConfig()

        # 初始化记忆系统
        self.memories = {
            "bull": ExperienceMemory("bull", "memory/bull_memory.json"),
            "bear": ExperienceMemory("bear", "memory/bear_memory.json"),
            "trader": ExperienceMemory("trader", "memory/trader_memory.json"),
            "portfolio": ExperienceMemory("portfolio", "memory/portfolio_memory.json"),
        }

        # 初始化组件
        self.analyst_team = AnalystTeam(llm_client)

        self.bull_researcher = BullResearcher("BullResearcher", llm_client, self.memories["bull"])
        self.bear_researcher = BearResearcher("BearResearcher", llm_client, self.memories["bear"])
        self.research_manager = ResearchManager("ResearchManager", llm_client)

        self.trader = Trader("Trader", llm_client, self.memories["trader"])

        self.risk_manager = RiskManager("RiskManager", llm_client, self.memories["portfolio"])

        self.reflection = ReflectionSystem(llm_client, self.memories)

    def run(self, stock_code: str) -> Dict[str, Any]:
        """
        执行完整分析流程

        Args:
            stock_code: 股票代码

        Returns:
            完整分析结果
        """
        # 初始化状态
        state = AnalysisState(
            stock_code=stock_code,
            stock_name="",
            analysis_date=self._get_today()
        )

        # Step 1: 分析师团队
        print(f"[1/5] 分析师团队分析 {stock_code}...")
        analyst_results = self.analyst_team.analyze(
            stock_code,
            self.config.selected_analysts
        )
        state.update(self._convert_analyst_results(analyst_results))

        # Step 2: 研究员辩论
        print(f"[2/5] 研究员多空辩论...")
        debate_result = self._run_debate(state)
        state["debate_state"] = debate_result
        state["investment_plan"] = debate_result.get("judge_decision")

        # Step 3: 交易员决策
        print(f"[3/5] 交易员制定计划...")
        trade_result = self.trader.execute(state)
        state["trade_decision"] = trade_result.content

        # Step 4: 风险评估
        print(f"[4/5] 风险团队评估...")
        risk_result = self._run_risk_assessment(state)
        state["risk_state"] = risk_result

        # Step 5: 最终决策
        print(f"[5/5] 风控经理最终决策...")
        final_result = self.risk_manager.execute(state)
        state["final_decision"] = final_result.content

        return dict(state)

    def _run_debate(self, state: Dict) -> Dict:
        """执行多空辩论"""
        debate_state = DebateState(
            bull_history=[],
            bear_history=[],
            history="",
            current_response="",
            judge_decision="",
            round_count=0
        )

        for round_num in range(self.config.max_debate_rounds * 2):
            state["debate_state"] = debate_state

            if round_num % 2 == 0:
                # Bull 发言
                result = self.bull_researcher.execute(state)
                debate_state["bull_history"].append(result.content)
                debate_state["history"] += f"\n{result.content}"
                debate_state["current_response"] = result.content
            else:
                # Bear 发言
                result = self.bear_researcher.execute(state)
                debate_state["bear_history"].append(result.content)
                debate_state["history"] += f"\n{result.content}"
                debate_state["current_response"] = result.content

            debate_state["round_count"] += 1

        # 评判
        state["debate_state"] = debate_state
        judge_result = self.research_manager.execute(state)
        debate_state["judge_decision"] = judge_result.content

        return dict(debate_state)

    def _run_risk_assessment(self, state: Dict) -> Dict:
        """执行风险评估"""
        # 简化版本：直接调用风控经理
        # 完整版本可实现三方辩论
        return {}

    def reflect(self, result: Dict, actual_return: float) -> Dict:
        """
        反思学习

        Args:
            result: 分析结果
            actual_return: 实际收益率
        """
        return self.reflection.batch_reflect(result, actual_return)

    def _get_today(self) -> str:
        from datetime import datetime
        return datetime.now().strftime("%Y-%m-%d")

    def _convert_analyst_results(self, results: Dict) -> Dict:
        """转换分析师结果格式"""
        mapping = {
            "technical": "technical_report",
            "fundamental": "fundamental_report",
            "news": "news_report",
            "sentiment": "sentiment_report"
        }
        return {mapping.get(k, k): v.content for k, v in results.items()}
```

#### 5.2 与现有系统集成

```python
# src/agent/tools/multi_agent_analyze_tool.py

from src.conversation.tools.base import BaseTool, ToolResult
from src.orchestrator.workflow import AnalysisWorkflow, WorkflowConfig

class MultiAgentAnalyzeTool(BaseTool):
    """
    多智能体分析工具

    替代原有的 AnalyzeStockTool，提供更全面的分析
    """

    @property
    def name(self) -> str:
        return "multi_agent_analyze"

    @property
    def description(self) -> str:
        return """多智能体协作分析股票。

特点：
- 4个专业分析师并行分析
- 多空辩论决策机制
- 风险评估团队
- 经验记忆学习

适用于需要深度分析的场景。"""

    @property
    def parameters_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "股票代码"
                },
                "debate_rounds": {
                    "type": "integer",
                    "default": 2,
                    "description": "辩论轮数"
                },
                "analysts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "default": ["technical", "fundamental", "news", "sentiment"],
                    "description": "选择的分析师"
                }
            },
            "required": ["code"]
        }

    def __init__(self, llm_client, adapter):
        self.workflow = AnalysisWorkflow(
            llm_client,
            WorkflowConfig()
        )
        self.adapter = adapter

    def execute(self, code: str, debate_rounds: int = 2, analysts: list = None) -> ToolResult:
        """执行多智能体分析"""
        try:
            # 配置
            self.workflow.config.max_debate_rounds = debate_rounds
            self.workflow.config.selected_analysts = analysts

            # 执行
            result = self.workflow.run(code)

            # 格式化输出
            display = self._format_result(result)

            return ToolResult(
                success=True,
                data=result,
                display_text=display,
                context_update={
                    "last_analysis": {
                        "code": code,
                        "result": result
                    }
                }
            )
        except Exception as e:
            return ToolResult(success=False, message=str(e))

    def _format_result(self, result: Dict) -> str:
        """格式化输出"""
        lines = []
        lines.append("=" * 60)
        lines.append(f"📊 {result.get('stock_name', '')}({result.get('stock_code')}) 多智能体分析报告")
        lines.append("=" * 60)

        # 最终决策
        if result.get("final_decision"):
            lines.append("\n## 🎯 最终决策")
            lines.append(result["final_decision"])

        # 辩论摘要
        if result.get("debate_state"):
            lines.append("\n## 💬 多空辩论摘要")
            debate = result["debate_state"]
            lines.append(f"辩论轮数: {debate.get('round_count', 0)}")
            if debate.get("judge_decision"):
                lines.append(f"\n研究主管判断:\n{debate['judge_decision'][:500]}...")

        return "\n".join(lines)
```

---

### Phase 6: 测试与优化 (Day 23-25)

**目标**：系统测试和性能优化

#### 6.1 测试用例

```python
# tests/test_multi_agent.py

import pytest
from src.orchestrator.workflow import AnalysisWorkflow, WorkflowConfig
from src.memory.experience_memory import ExperienceMemory

class TestMultiAgentSystem:

    @pytest.fixture
    def workflow(self, mock_llm_client):
        return AnalysisWorkflow(mock_llm_client, WorkflowConfig())

    def test_analyst_team(self, workflow):
        """测试分析师团队"""
        results = workflow.analyst_team.analyze("000001")

        assert "technical" in results
        assert "fundamental" in results
        assert results["technical"].confidence >= 0

    def test_debate(self, workflow):
        """测试多空辩论"""
        state = {"stock_code": "000001", "debate_state": {}}
        debate = workflow._run_debate(state)

        assert len(debate["bull_history"]) > 0
        assert len(debate["bear_history"]) > 0
        assert debate["judge_decision"] != ""

    def test_memory_system(self):
        """测试记忆系统"""
        memory = ExperienceMemory("test")

        memory.add_experience(
            situation="MACD金叉，股价突破MA20",
            recommendation="买入",
            outcome="收益5%",
            reflection="MACD金叉有效"
        )

        similar = memory.get_similar_experiences("MACD出现金叉信号", n_matches=1)
        assert len(similar) == 1

    def test_full_workflow(self, workflow):
        """测试完整工作流"""
        result = workflow.run("000001")

        assert result["final_decision"] is not None
        assert "评级" in result["final_decision"] or "买入" in result["final_decision"]
```

#### 6.2 性能优化

```python
# 性能优化建议

# 1. 分析师并行执行（已实现）
# 2. 缓存常用数据
# 3. 流式输出支持
# 4. 异步执行

# src/orchestrator/async_workflow.py

import asyncio
from typing import Dict, Any

class AsyncAnalysisWorkflow(AnalysisWorkflow):
    """异步工作流"""

    async def run_async(self, stock_code: str) -> Dict[str, Any]:
        """异步执行"""
        # 异步实现
        pass

    async def run_batch(self, stock_codes: list) -> list:
        """批量异步执行"""
        tasks = [self.run_async(code) for code in stock_codes]
        return await asyncio.gather(*tasks)
```

---

## 四、升级时间表

```
Week 1 (Day 1-5):
├── Day 1-2: Phase 0 基础设施
└── Day 3-5: Phase 1 记忆系统

Week 2 (Day 6-12):
├── Day 6-10: Phase 2 分析师团队
└── Day 11-12: Phase 3 研究员辩论 (开始)

Week 3 (Day 13-18):
├── Day 13-14: Phase 3 研究员辩论 (完成)
└── Day 15-18: Phase 4 风险管理团队

Week 4 (Day 19-25):
├── Day 19-22: Phase 5 工作流编排
└── Day 23-25: Phase 6 测试与优化

Day 26-28: 文档更新、部署上线
```

---

## 五、风险评估与应对

| 风险 | 影响 | 概率 | 应对措施 |
|------|------|------|----------|
| LLM调用成本上升 | 高 | 高 | 增加缓存、优化prompt、支持本地模型 |
| 响应时间变长 | 中 | 高 | 并行执行、流式输出、深度可选 |
| 决策一致性差 | 高 | 中 | 增加辩论轮数、优化提示词 |
| 与现有功能冲突 | 中 | 低 | 保留原工具，新增多智能体工具 |
| 记忆存储膨胀 | 低 | 中 | 定期清理、设置上限 |

---

## 六、后续规划

### v2.1 (未来)
- [ ] 支持 LangGraph 可视化
- [ ] 增加回测模块
- [ ] 支持多股票组合分析
- [ ] 实时监控和预警

### v2.2 (未来)
- [ ] 多模态分析（图表识别）
- [ ] 自定义智能体配置
- [ ] 开放API接口

---

## 七、参考资料

1. [TradingAgents](https://github.com/TauricResearch/TradingAgents) - 多智能体交易框架
2. [LangGraph](https://github.com/langchain-ai/langgraph) - 工作流编排
3. [BM25](https://github.com/dorianbrown/rank_bm25) - 文本相似度

---

**文档版本**: v1.0
**最后更新**: 2026-03-23
**作者**: AI Assistant

---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
