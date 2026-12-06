# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""启动时的模型探活

只发一次极短请求，不打印——Web 入口在探测后自己决定怎么提示。返回的错误信息
只给类型名（不含密钥、不含账号、不含上游 URL 回显），可以直接摆到页面上。
"""

from __future__ import annotations

from typing import Any, Tuple

#: 探活用的提示词：越短越好，模型回什么并不重要，只要链路通。
PROBE_SYSTEM_PROMPT = "只回复OK"
PROBE_USER_MESSAGE = "OK"


def probe_llm(llm: Any) -> Tuple[bool, str]:
    """探一次模型；返回 ``(是否可用, 描述)``

    - 成功：``"model=<model>, thinking=<thinking 或 None>"``
    - 失败：异常类型名（如 ``"AuthenticationError"``）
    - ``llm`` 为 ``None``：``(False, "NoneType")``——没配置，不是异常

    ``thinking`` 取客户端的同名属性；不支持的客户端没有该属性，按 ``None`` 处理。
    超时由客户端配置控制（``config.yaml`` 的 ``llm.*.timeout``），这里不再叠加。
    """
    if llm is None:
        return False, "NoneType"
    try:
        llm.chat_with_system(
            system_prompt=PROBE_SYSTEM_PROMPT,
            user_message=PROBE_USER_MESSAGE,
        )
    except Exception as exc:  # noqa: BLE001 - 探活失败是正常分支
        return False, type(exc).__name__

    model = getattr(llm, "model", "?")
    thinking = getattr(llm, "thinking", None)
    return True, f"model={model}, thinking={thinking}"
