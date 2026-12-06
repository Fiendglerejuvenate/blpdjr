# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# src/agents/base.py
"""
智能体基类定义

提供所有智能体的通用接口和功能
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from dataclasses import dataclass, field


@dataclass
class AgentResult:
    """
    智能体输出结果

    Attributes:
        agent_name: 智能体名称
        content: 输出内容（渲染后的文本，向后兼容）
        confidence: 置信度 (0.0 - 1.0)；无法从模型获得时为 None
        metadata: 额外元数据
        structured: 结构化输出数据（Pydantic model 实例，可选）
    """
    agent_name: str
    content: str
    confidence: Optional[float] = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)
    structured: Optional[Any] = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        result = {
            "agent_name": self.agent_name,
            "content": self.content,
            "confidence": self.confidence,
            "metadata": self.metadata
        }
        if self.structured is not None:
            result["structured"] = self.structured.model_dump() if hasattr(self.structured, 'model_dump') else str(self.structured)
        return result


class BaseAgent(ABC):
    """
    智能体抽象基类

    所有智能体必须继承此类并实现 execute 方法

    Attributes:
        name: 智能体名称
        llm: LLM客户端
        memory: 记忆系统（可选）
        adapter: 数据适配器（可选，用于获取确定性数据）
    """

    def __init__(
        self,
        name: str,
        llm_client,
        memory=None,
        adapter=None
    ):
        """
        初始化智能体

        Args:
            name: 智能体名称
            llm_client: LLM客户端实例
            memory: 记忆系统实例（可选）
            adapter: 数据适配器实例（可选，用于防幻觉数据注入）
        """
        self.name = name
        self.llm = llm_client
        self.memory = memory
        self.adapter = adapter

    @abstractmethod
    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行智能体任务

        Args:
            state: 当前工作流状态

        Returns:
            AgentResult: 智能体输出结果
        """
        pass

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """
        系统提示词

        Returns:
            str: 系统提示词内容
        """
        pass

    def get_past_experiences(self, situation: str, n: int = 2) -> str:
        """
        获取历史经验

        Args:
            situation: 当前情境描述
            n: 返回数量

        Returns:
            str: 历史经验文本
        """
        if not self.memory:
            return ""

        experiences = self.memory.get_similar_experiences(situation, n_matches=n)
        if not experiences:
            return ""

        parts = []
        for i, exp in enumerate(experiences, 1):
            parts.append(f"经验{i}：{exp.get('reflection', exp.get('recommendation', ''))}")

        return "\n\n".join(parts)

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}: {self.name}>"