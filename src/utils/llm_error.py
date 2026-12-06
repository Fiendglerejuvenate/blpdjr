# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
LLM 调用异常分类

此前 401/403/402/429 的判断散落在 interact.py 与 multi_agent_analyze_tool.py
三处，关键词集合互不相同（有的漏 invalid_api_key，有的漏 Unauthorized），
同一个错误在不同入口给出的提示不一样。统一到这里。

典型来源（以 DeepSeek 为例）：
    401 API Key 无效
    402 账户余额不足
    403 无该模型权限（模型名不对或未开通）
    429 并发/限流
"""

from typing import Any

# 鉴权类：Key 无效、无模型权限
_AUTH_KEYS = (
    "401", "403", "AccessDenied", "Permission", "Unauthorized",
    "Authentication", "invalid_api_key", "model_not_found", "does not exist",
)

# 余额/额度类
_QUOTA_KEYS = ("402", "insufficient_quota", "Insufficient Balance", "余额不足")

# 限流类
_RATE_KEYS = ("429", "rate_limit", "RateLimit", "too many requests")

# 网络/超时
_NETWORK_KEYS = ("Timeout", "timeout", "Connection", "APIConnectionError", "timed out")

# 这些异常类名直接判为鉴权问题
_AUTH_EXC_NAMES = ("AuthenticationError", "PermissionDeniedError", "PermissionError")


def classify_llm_error(err: Any) -> str:
    """
    归类 LLM 异常

    Returns:
        "quota" | "rate_limit" | "auth" | "network" | "other"
    """
    text = str(err)
    exc_name = type(err).__name__

    # 顺序有讲究：402/429 优先，避免被 "Permission"/"403" 之类误归为鉴权
    if any(k in text for k in _QUOTA_KEYS):
        return "quota"
    if any(k in text for k in _RATE_KEYS):
        return "rate_limit"
    if any(k in exc_name for k in _AUTH_EXC_NAMES) or any(k in text for k in _AUTH_KEYS):
        return "auth"
    if any(k in text for k in _NETWORK_KEYS) or any(k in exc_name for k in _NETWORK_KEYS):
        return "network"
    return "other"


def llm_error_hint(err: Any) -> str:
    """给用户看的一句话提示（不含异常原文）"""
    category = classify_llm_error(err)
    if category == "quota":
        return "账户余额不足，请到服务商控制台充值（DeepSeek 为 platform.deepseek.com）"
    if category == "rate_limit":
        return "触发并发或频率限制，请稍后重试"
    if category == "auth":
        return "API Key 无效或无权访问该模型，请检查 LLM_API_KEY 与模型名"
    if category == "network":
        return "网络异常或请求超时，请检查网络与 base_url"
    return "LLM 调用失败"


def is_auth_like(err: Any) -> bool:
    """是否属于鉴权/额度类（这两类都该提示用户去检查账号，而非重试）"""
    return classify_llm_error(err) in ("auth", "quota")
