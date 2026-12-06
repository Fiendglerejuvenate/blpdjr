# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
OpenAI客户端
"""

from typing import Any, Dict, List, Optional, Generator, Type
import os
import json

from src.llm.base import BaseLLMClient
from src.utils.logger import get_logger

logger = get_logger(__name__)


def extract_first_json_object(text: str) -> Optional[str]:
    """
    取出文本中第一个括号平衡的 `{...}` 子串

    单遍扫描：遇 `"` 进入字符串态并处理 `\\` 转义（字符串里的花括号不计入
    层级），字符串外维护 `{` / `}` 深度，深度归零即返回切片；扫完仍未归零
    （或根本没有 `{`）时返回 None。

    Args:
        text: 模型返回的原始文本

    Returns:
        第一个括号平衡的 JSON 对象子串；找不到平衡对象时返回 None
    """
    if not text:
        return None

    depth = 0
    start = -1
    in_string = False
    escaped = False

    for i, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth == 0:
                # 出现多余的右括号，忽略
                continue
            depth -= 1
            if depth == 0 and start >= 0:
                return text[start:i + 1]

    return None


class OpenAIClient(BaseLLMClient):
    """OpenAI客户端"""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "",
        base_url: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4000,
        timeout: float = 120,
        thinking: Optional[bool] = None,
        reasoning_effort: Optional[str] = None,
        **kwargs
    ):
        """
        初始化OpenAI客户端

        Args:
            api_key: API密钥，默认从环境变量读取
            model: 模型名称（不再默认 gpt-4，缺失时由工厂层报错）
            base_url: API基础URL（OpenAI 兼容端点，如 https://api.deepseek.com）
            temperature: 温度参数
            max_tokens: 最大token数
            timeout: 单次请求超时秒数（SDK 默认 600s，交互场景过长）
            thinking: DeepSeek 思考模式开关。True 时下发 thinking=enabled；
                      False/None 不下发（默认即关闭），避免非 DeepSeek 端点报错
            reasoning_effort: 思考强度（thinking 开启时可选，如 "high"）
        """
        api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        super().__init__(api_key, model, temperature, max_tokens, **kwargs)

        self.base_url = base_url or os.getenv("OPENAI_BASE_URL")
        self.timeout = timeout
        self.thinking = thinking
        self.reasoning_effort = reasoning_effort
        self._client = None

    def _thinking_kwargs(self) -> Dict[str, Any]:
        """
        构造思考模式参数（DeepSeek 扩展字段）

        DeepSeek 的思考模式**默认开启**（文档："思考模式默认打开，且 effort
        默认为 high"），所以 "不下发" 等于开启而不是关闭。要让 quick 层真正
        不思考，必须显式下发 thinking={"type": "disabled"}。

        三态语义：
            None  → 不下发（走服务商默认；DeepSeek 即开启思考）
            True  → enabled，可附带 reasoning_effort
            False → disabled
        """
        if self.thinking is None:
            return {}

        mode = "enabled" if self.thinking else "disabled"
        kwargs: Dict[str, Any] = {"extra_body": {"thinking": {"type": mode}}}

        # effort 只在开启时下发；关闭时传 effort 无意义
        if self.thinking and self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        return kwargs

    def _apply_thinking(self, kwargs: Dict[str, Any]) -> Dict[str, Any]:
        """把思考参数合并进调用参数，保留调用方已传的 extra_body"""
        extra = self._thinking_kwargs()
        if not extra:
            return kwargs

        merged = dict(kwargs)
        existing = merged.get("extra_body") or {}
        merged["extra_body"] = {**existing, **extra["extra_body"]}
        if "reasoning_effort" in extra:
            merged.setdefault("reasoning_effort", extra["reasoning_effort"])
        return merged

    def _get_client(self):
        """懒加载OpenAI客户端"""
        if self._client is None:
            try:
                from openai import OpenAI

                client_kwargs = {"api_key": self.api_key, "timeout": self.timeout}
                if self.base_url:
                    client_kwargs["base_url"] = self.base_url

                self._client = OpenAI(**client_kwargs)
            except ImportError:
                raise ImportError("请安装openai: pip install openai")

        return self._client

    def chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs
    ) -> str:
        """发送对话请求"""
        client = self._get_client()
        kwargs = self._apply_thinking(kwargs)

        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=kwargs.get("temperature", self.temperature),
                max_tokens=kwargs.get("max_tokens", self.max_tokens),
                **{k: v for k, v in kwargs.items() if k not in ["temperature", "max_tokens"]}
            )

            return response.choices[0].message.content

        except Exception as e:
            logger.error(f"OpenAI API调用失败: {e}")
            raise

    def chat_with_system(
        self,
        system_prompt: str,
        user_message: str,
        **kwargs
    ) -> str:
        """带系统提示的对话"""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        return self.chat(messages, **kwargs)

    def chat_with_system_structured(
        self,
        system_prompt: str,
        user_message: str,
        schema: Type[Any],
        **kwargs
    ) -> Optional[Any]:
        """
        带结构化输出的对话（参考 TradingAgents 的 structured output 模式）

        使用 OpenAI-compatible API 的 response_format={"type": "json_object"}
        强制 JSON 输出，然后用 Pydantic schema 验证。

        两层 fallback（与 TradingAgents 一致）：
        1. JSON 解析失败 → 返回 None
        2. Pydantic 验证失败 → 返回 None
        调用方收到 None 后应 fallback 到自由文本。

        Args:
            system_prompt: 系统提示
            user_message: 用户消息
            schema: Pydantic BaseModel 子类

        Returns:
            验证通过的 schema 实例，失败返回 None
        """
        from pydantic import BaseModel, ValidationError

        if not (isinstance(schema, type) and issubclass(schema, BaseModel)):
            logger.warning(f"schema 不是 Pydantic BaseModel 子类: {schema}")
            return None

        # 构建带 JSON schema 指令的 prompt
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False, indent=2)
        structured_instruction = (
            f"\n\n【输出格式要求】请严格按以下 JSON Schema 输出，只输出 JSON，不要输出其他内容：\n"
            f"```json\n{schema_json}\n```"
        )
        full_user_message = user_message + structured_instruction

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": full_user_message},
        ]

        client = self._get_client()
        thinking_kwargs = self._thinking_kwargs()

        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=kwargs.get("temperature", min(self.temperature, 0.3)),
                max_tokens=kwargs.get("max_tokens", self.max_tokens),
                response_format={"type": "json_object"},
                **thinking_kwargs,
            )

            content = response.choices[0].message.content
            if not content:
                logger.warning("结构化输出返回空内容")
                return None

            # 尝试提取 JSON（有时 LLM 会在 JSON 前后加 markdown 代码块标记）
            content = content.strip()
            if content.startswith("```"):
                # 去除 markdown 代码块
                lines = content.split("\n")
                content = "\n".join(lines[1:-1]) if len(lines) > 2 else content

            # 容忍 JSON 前后（尤其是尾部）的多余文本，取第一个平衡对象；找不到则退回原始内容
            candidate = extract_first_json_object(content) or content

            return schema.model_validate_json(candidate)

        except ValidationError as e:
            logger.warning(f"结构化输出 Pydantic 验证失败: {e}")
            return None
        except Exception as e:
            logger.warning(f"结构化输出调用失败: {e}")
            return None

    def stream_chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs
    ) -> Generator[str, None, None]:
        """流式对话"""
        client = self._get_client()
        thinking_kwargs = self._thinking_kwargs()

        try:
            stream = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=kwargs.get("temperature", self.temperature),
                max_tokens=kwargs.get("max_tokens", self.max_tokens),
                stream=True,
                **thinking_kwargs,
            )

            for chunk in stream:
                if chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content

        except Exception as e:
            logger.error(f"OpenAI流式API调用失败: {e}")
            raise