# -*- coding: utf-8 -*-
"""
工具基类

定义工具接口和执行结果
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field


@dataclass
class ToolResult:
    """
    工具执行结果

    Attributes:
        success: 是否成功
        data: 返回的数据
        message: 消息（错误信息等）
        display_text: 展示给用户的文本
        context_update: 需要更新到上下文的数据
    """
    success: bool
    data: Any = None
    message: str = ""
    display_text: str = ""
    context_update: Dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        if self.success:
            return self.display_text or str(self.data)
        else:
            return f"执行失败: {self.message}"


class BaseTool(ABC):
    """
    工具基类

    所有Agent工具需要继承此类
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """
        工具名称（唯一标识）

        Returns:
            工具名称字符串
        """
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """
        工具功能描述

        Returns:
            描述文本，供LLM理解工具用途
        """
        pass

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        """
        参数Schema（JSON Schema格式）

        Returns:
            参数定义字典
        """
        return {}

    @property
    def triggers(self) -> List[str]:
        """
        触发词列表

        Returns:
            可能触发此工具的关键词
        """
        return []

    @abstractmethod
    def execute(self, **kwargs) -> ToolResult:
        """
        执行工具

        Args:
            **kwargs: 工具参数

        Returns:
            执行结果
        """
        pass

    def get_definition(self) -> Dict[str, Any]:
        """
        获取工具定义（供LLM使用）

        Returns:
            工具定义字典
        """
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters_schema,
            "triggers": self.triggers
        }

    def validate_parameters(self, **kwargs) -> tuple:
        """
        验证参数

        Args:
            **kwargs: 待验证的参数

        Returns:
            (是否有效, 错误消息)
        """
        schema = self.parameters_schema
        if not schema:
            return True, ""

        required = schema.get("required", [])
        properties = schema.get("properties", {})

        # 检查必需参数
        for param in required:
            if param not in kwargs:
                return False, f"缺少必需参数: {param}"

        # 检查参数类型
        for param, value in kwargs.items():
            if param in properties:
                # 可选参数允许显式传 None（表示不启用该过滤条件），
                # 否则调用方想表达"不限定"时会被误判为类型错误
                if value is None and param not in required:
                    continue
                expected_type = properties[param].get("type")
                if expected_type and not self._check_type(value, expected_type):
                    return False, f"参数 {param} 类型错误，期望 {expected_type}"

        return True, ""

    def _check_type(self, value: Any, expected_type: str) -> bool:
        """检查值类型"""
        type_map = {
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "array": (list, tuple),
            "object": dict
        }
        expected = type_map.get(expected_type)
        if expected:
            return isinstance(value, expected)
        return True


class ToolRegistry:
    """
    工具注册表

    管理所有可用工具
    """

    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool):
        """注册工具"""
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[BaseTool]:
        """获取工具"""
        return self._tools.get(name)

    def list_tools(self) -> List[BaseTool]:
        """列出所有工具"""
        return list(self._tools.values())

    def get_definitions(self) -> List[Dict[str, Any]]:
        """获取所有工具定义"""
        return [t.get_definition() for t in self._tools.values()]

    def find_by_trigger(self, text: str) -> Optional[BaseTool]:
        """根据触发词查找工具"""
        text_lower = text.lower()
        for tool in self._tools.values():
            for trigger in tool.triggers:
                if trigger.lower() in text_lower:
                    return tool
        return None