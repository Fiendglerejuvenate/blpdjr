# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
LLM模块

提供大语言模型接口封装和Prompt管理

双层 LLM 架构（参考 TradingAgents）：
- quick: 分析师、辩论者、交易员、风控辩论（高频调用，快速/便宜模型）
- deep:  研究经理、投资组合经理（关键决策，强模型）
"""

from src.llm.base import BaseLLMClient
from src.llm.openai_client import OpenAIClient
from src.llm.prompt_manager import PromptManager

__all__ = [
    "BaseLLMClient",
    "OpenAIClient",
    "PromptManager",
    "create_llm_client",
    "create_llm_pair",
]


def create_llm_client(
    provider: str = None,
    api_key: str = None,
    model: str = None,
    base_url: str = None,
    **kwargs
) -> BaseLLMClient:
    """
    创建LLM客户端工厂函数

    Args:
        provider: 提供商名称
            - "custom": 自定义服务（推荐，使用您自己的API）
            - "openai": OpenAI GPT系列
            - "deepseek": DeepSeek
            - "kimi": Kimi（月之暗面）
            - "minimax": Minimax
            - 其余厂商：用 provider="custom" + base_url（OpenAI 兼容协议）
            - None: 自动从环境变量读取（推荐）
        api_key: API密钥
        model: 模型名称
        base_url: API地址
        **kwargs: 其他参数

    Returns:
        LLM客户端实例

    环境变量配置（推荐）:
        LLM_API_KEY: API密钥
        LLM_BASE_URL: API地址
        LLM_MODEL: 默认模型
        LLM_PROVIDER: 提供商类型（可选）

    Examples:
        # 方式1：使用环境变量（推荐）
        # 设置环境变量: LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
        client = create_llm_client()

        # 方式2：自定义服务（CodingPlan等）
        client = create_llm_client(
            provider="custom",
            api_key="your-api-key",
            base_url="https://your-api-url/v1",
            model="your-model-name"
        )

        # 方式3：使用预设提供商
        client = create_llm_client("deepseek", api_key="sk-xxx")
    """
    import os

    # ============================================================
    # 方式1：从通用环境变量读取（最灵活，推荐CodingPlan用户使用）
    # ============================================================
    env_api_key = os.getenv("LLM_API_KEY")
    env_base_url = os.getenv("LLM_BASE_URL")
    env_model = os.getenv("LLM_MODEL")
    env_provider = os.getenv("LLM_PROVIDER", "custom")

    # 如果设置了通用环境变量，优先使用
    if env_api_key and env_base_url:
        api_key = api_key or env_api_key
        base_url = base_url or env_base_url
        model = model or env_model
        provider = provider or env_provider

        if not model:
            raise ValueError(
                "未指定模型名：请设置 .env 的 LLM_MODEL，"
                "或显式传入 model 参数"
            )

        print(f"[LLM] 使用自定义服务: {base_url}, 模型: {model}")
        return OpenAIClient(
            api_key=api_key,
            model=model,
            base_url=base_url,
            **kwargs
        )

    # ============================================================
    # 方式2：显式传入custom provider
    # ============================================================
    if provider == "custom":
        if not api_key or not base_url:
            raise ValueError(
                "使用custom provider需要提供api_key和base_url，"
                "或设置环境变量 LLM_API_KEY 和 LLM_BASE_URL"
            )
        model = model or os.getenv("LLM_MODEL")
        if not model:
            raise ValueError(
                "未指定模型名：请设置 .env 的 LLM_MODEL，"
                "或在 config.yaml 的 llm.quick/deep.model 中配置"
            )
        return OpenAIClient(
            api_key=api_key,
            model=model,
            base_url=base_url,
            **kwargs
        )

    # ============================================================
    # 方式3：预设提供商配置
    # ============================================================
    if provider is None:
        # 自动检测可用的API Key
        for p, env_key in [
            ("deepseek", "DEEPSEEK_API_KEY"),
            ("kimi", "KIMI_API_KEY"),
            ("openai", "OPENAI_API_KEY"),
        ]:
            if os.getenv(env_key):
                provider = p
                break

        if provider is None:
            raise ValueError(
                "未找到可用的LLM配置。请选择以下方式之一：\n"
                "1. 设置环境变量: LLM_API_KEY, LLM_BASE_URL, LLM_MODEL\n"
                "2. 传入参数: create_llm_client(provider='custom', api_key='xxx', base_url='xxx')\n"
                "3. 使用预设提供商: create_llm_client('deepseek', api_key='xxx')"
            )

    # 预设提供商配置
    # 只保留端点与密钥环境变量，不内置默认模型名：各家模型命名变动频繁，
    # 写死一个过期型号只会让调用方拿到 404/403，而不是清晰的配置错误。
    configs = {
        "openai": {
            "base_url": None,
            "env_key": "OPENAI_API_KEY"
        },
        "deepseek": {
            "base_url": "https://api.deepseek.com",
            "env_key": "DEEPSEEK_API_KEY"
        },
        "kimi": {
            "base_url": "https://api.moonshot.cn/v1",
            "env_key": "KIMI_API_KEY"
        },
        "minimax": {
            "base_url": "https://api.minimax.chat/v1",
            "env_key": "MINIMAX_API_KEY"
        },
    }

    if provider not in configs:
        raise ValueError(
            f"不支持的LLM提供商: {provider}。\n"
            f"支持的提供商: {list(configs.keys())} 或使用 'custom' 自定义"
        )

    config = configs[provider]

    # 获取API Key
    if api_key is None:
        api_key = os.getenv(config["env_key"], "")

    if not api_key:
        raise ValueError(f"请提供API Key，或设置环境变量 {config['env_key']}")

    # 获取模型（预设不再内置型号，必须显式指定或走 LLM_MODEL）
    if model is None:
        model = os.getenv("LLM_MODEL")

    if not model:
        raise ValueError(
            f"未指定模型名：预设提供商 {provider} 不内置默认型号，"
            "请传入 model 参数或设置 .env 的 LLM_MODEL"
        )

    # 获取base_url
    if base_url is None:
        base_url = config["base_url"]

    # 创建客户端（所有预置厂商都走 OpenAI 兼容协议）
    return OpenAIClient(
        api_key=api_key,
        model=model,
        base_url=base_url,
        **kwargs
    )


def create_llm_pair() -> tuple:
    """
    创建双层 LLM 客户端对（参考 TradingAgents 的 quick_think/deep_think 架构）

    - quick: 用于分析师、辩论者、交易员、风控辩论（高频调用，快速/便宜模型）
    - deep:  用于研究经理、投资组合经理（关键决策，强模型）

    配置优先级：
    1. config.yaml 中的 llm.quick / llm.deep 分组
    2. 环境变量 LLM_QUICK_* / LLM_DEEP_*
    3. 通用 LLM_* 环境变量（fallback，两层共用同一模型）

    Returns:
        (quick_client, deep_client) 元组
    """
    import os
    from src.config import Config

    config = Config()

    # 读取 quick 配置
    quick_model = config.get("llm.quick.model")
    quick_base_url = config.get("llm.quick.base_url")
    quick_api_key = config.get("llm.quick.api_key")

    # 读取 deep 配置
    deep_model = config.get("llm.deep.model")
    deep_base_url = config.get("llm.deep.base_url")
    deep_api_key = config.get("llm.deep.api_key")

    # 如果 quick/deep 均未配置，fallback 到单一 LLM（向后兼容）
    if not quick_model and not deep_model:
        print("[LLM] 未配置双层模型，使用单一 LLM（向后兼容模式）")
        single_client = create_llm_client()
        return single_client, single_client

    # 通用 fallback 值
    fallback_api_key = os.getenv("LLM_API_KEY", "")
    fallback_base_url = os.getenv("LLM_BASE_URL", "")
    # 不再用硬编码 "gpt-4" 兜底：把 OpenAI 的模型名发到别家端点只会换来
    # 一个看不懂的 403 Access to model denied。缺配置时直接报错。
    fallback_model = os.getenv("LLM_MODEL", "")

    # 构建 quick client
    quick_api_key = quick_api_key or fallback_api_key
    quick_base_url = quick_base_url or fallback_base_url
    quick_model = quick_model or fallback_model or deep_model

    # 构建 deep client
    deep_api_key = deep_api_key or fallback_api_key
    deep_base_url = deep_base_url or fallback_base_url
    deep_model = deep_model or fallback_model or quick_model

    if not quick_model or not deep_model:
        raise ValueError(
            "未配置模型名：请在 config/config.yaml 的 llm.quick.model / llm.deep.model，"
            "或 .env 的 LLM_QUICK_MODEL / LLM_DEEP_MODEL / LLM_MODEL 中指定"
        )

    def _tier_kwargs(prefix: str) -> dict:
        """读取某一层的生成参数（此前完全没透传，yaml 里的值等于没写）"""
        return {
            "temperature": config.get(f"llm.{prefix}.temperature", 0.7),
            "max_tokens": config.get(f"llm.{prefix}.max_tokens", 4000),
            "timeout": config.get(f"llm.{prefix}.timeout", 120),
            # None 表示不下发 thinking 参数（非 DeepSeek 端点上更安全）
            "thinking": config.get(f"llm.{prefix}.thinking", None),
            "reasoning_effort": config.get(f"llm.{prefix}.reasoning_effort", None),
        }

    quick_kwargs = _tier_kwargs("quick")
    deep_kwargs = _tier_kwargs("deep")

    print(
        f"[LLM] 双层模型 — Quick: {quick_model} (thinking={quick_kwargs['thinking']}), "
        f"Deep: {deep_model} (thinking={deep_kwargs['thinking']})"
    )

    quick_client = create_llm_client(
        provider="custom",
        api_key=quick_api_key,
        base_url=quick_base_url,
        model=quick_model,
        **quick_kwargs,
    )
    deep_client = create_llm_client(
        provider="custom",
        api_key=deep_api_key,
        base_url=deep_base_url,
        model=deep_model,
        **deep_kwargs,
    )

    return quick_client, deep_client