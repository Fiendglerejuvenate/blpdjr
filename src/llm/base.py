# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
LLM客户端基类
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Generator, Type


class BaseLLMClient(ABC):
    """LLM客户端基类"""

    def __init__(
        self,
        api_key: str,
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 4000,
        **kwargs
    ):
        """
        初始化LLM客户端

        Args:
            api_key: API密钥
            model: 模型名称
            temperature: 温度参数
            max_tokens: 最大token数
        """
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.extra_params = kwargs

    @abstractmethod
    def chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs
    ) -> str:
        """
        发送对话请求

        Args:
            messages: 消息列表

        Returns:
            模型响应文本
        """
        pass

    @abstractmethod
    def chat_with_system(
        self,
        system_prompt: str,
        user_message: str,
        **kwargs
    ) -> str:
        """
        带系统提示的对话

        Args:
            system_prompt: 系统提示
            user_message: 用户消息

        Returns:
            模型响应文本
        """
        pass

    def chat_with_system_structured(
        self,
        system_prompt: str,
        user_message: str,
        schema: Type[Any],
        **kwargs
    ) -> Optional[Any]:
        """
        带结构化输出的对话（参考 TradingAgents 的 invoke_structured_or_freetext 模式）

        尝试让 LLM 以 JSON 格式输出并用 Pydantic schema 验证。
        失败时返回 None，调用方应 fallback 到自由文本。

        Args:
            system_prompt: 系统提示
            user_message: 用户消息
            schema: Pydantic BaseModel 子类

        Returns:
            验证通过的 schema 实例，失败返回 None
        """
        # 默认实现：不支持结构化输出的客户端返回 None
        return None

    def stream_chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs
    ) -> Generator[str, None, None]:
        """
        流式对话（可选实现）

        Args:
            messages: 消息列表

        Yields:
            响应文本片段
        """
        # 默认实现：非流式
        yield self.chat(messages, **kwargs)

    def count_tokens(self, text: str) -> int:
        """
        计算文本token数（粗略估计）

        Args:
            text: 输入文本

        Returns:
            token数量
        """
        # 粗略估计：中文约1.5字符/token，英文约4字符/token
        # 这里用简单估算
        return len(text) // 2