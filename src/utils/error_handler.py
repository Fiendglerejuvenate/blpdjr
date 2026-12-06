# free signals: https://194-242-56-10.sslip.io/m/gh
# src/utils/error_handler.py
"""
错误处理模块

提供统一的异常处理、重试机制和优雅降级
"""

import functools
import time
import traceback
from typing import Callable, Any, Optional, Type, Tuple
from dataclasses import dataclass
from enum import Enum

from src.utils.logger import get_logger

logger = get_logger(__name__)


class ErrorSeverity(Enum):
    """错误严重程度"""
    LOW = "low"           # 可忽略，不影响主流程
    MEDIUM = "medium"     # 需要处理，但可继续
    HIGH = "high"         # 严重错误，需要中断
    CRITICAL = "critical" # 致命错误，需要立即停止


@dataclass
class ErrorInfo:
    """错误信息"""
    error_type: str
    message: str
    severity: ErrorSeverity
    context: dict
    traceback: str
    recoverable: bool = True


class AnalysisError(Exception):
    """分析错误基类"""

    def __init__(
        self,
        message: str,
        severity: ErrorSeverity = ErrorSeverity.MEDIUM,
        context: dict = None,
        recoverable: bool = True
    ):
        super().__init__(message)
        self.severity = severity
        self.context = context or {}
        self.recoverable = recoverable


class LLMError(AnalysisError):
    """LLM调用错误"""

    def __init__(self, message: str, context: dict = None):
        super().__init__(
            message,
            severity=ErrorSeverity.HIGH,
            context=context,
            recoverable=True
        )


class DataError(AnalysisError):
    """数据获取错误"""

    def __init__(self, message: str, context: dict = None):
        super().__init__(
            message,
            severity=ErrorSeverity.MEDIUM,
            context=context,
            recoverable=True
        )


class AgentError(AnalysisError):
    """智能体执行错误"""

    def __init__(self, message: str, agent_name: str = None, context: dict = None):
        ctx = context or {}
        if agent_name:
            ctx["agent_name"] = agent_name
        super().__init__(
            message,
            severity=ErrorSeverity.MEDIUM,
            context=ctx,
            recoverable=True
        )


class WorkflowError(AnalysisError):
    """工作流错误"""

    def __init__(self, message: str, stage: str = None, context: dict = None):
        ctx = context or {}
        if stage:
            ctx["stage"] = stage
        super().__init__(
            message,
            severity=ErrorSeverity.HIGH,
            context=ctx,
            recoverable=False
        )


class ErrorHandler:
    """
    错误处理器

    功能：
    1. 统一错误捕获和记录
    2. 错误分类和严重程度评估
    3. 错误恢复策略
    """

    def __init__(self, enable_logging: bool = True):
        self.enable_logging = enable_logging
        self.error_history = []
        self.max_history = 100

    def handle(
        self,
        error: Exception,
        context: dict = None,
        reraise: bool = False
    ) -> ErrorInfo:
        """
        处理错误

        Args:
            error: 异常对象
            context: 错误上下文
            reraise: 是否重新抛出异常

        Returns:
            ErrorInfo: 错误信息对象
        """
        # 构建错误信息
        if isinstance(error, AnalysisError):
            error_info = ErrorInfo(
                error_type=type(error).__name__,
                message=str(error),
                severity=error.severity,
                context={**error.context, **(context or {})},
                traceback=traceback.format_exc(),
                recoverable=error.recoverable
            )
        else:
            error_info = ErrorInfo(
                error_type=type(error).__name__,
                message=str(error),
                severity=ErrorSeverity.MEDIUM,
                context=context or {},
                traceback=traceback.format_exc(),
                recoverable=True
            )

        # 记录错误
        self._record_error(error_info)

        # 日志
        if self.enable_logging:
            self._log_error(error_info)

        # 重新抛出
        if reraise and error_info.severity in [ErrorSeverity.HIGH, ErrorSeverity.CRITICAL]:
            raise error

        return error_info

    def _record_error(self, error_info: ErrorInfo):
        """记录错误历史"""
        self.error_history.append(error_info)
        if len(self.error_history) > self.max_history:
            self.error_history.pop(0)

    def _log_error(self, error_info: ErrorInfo):
        """记录错误日志"""
        log_msg = f"[{error_info.error_type}] {error_info.message}"

        if error_info.severity == ErrorSeverity.CRITICAL:
            logger.critical(log_msg)
        elif error_info.severity == ErrorSeverity.HIGH:
            logger.error(log_msg)
        elif error_info.severity == ErrorSeverity.MEDIUM:
            logger.warning(log_msg)
        else:
            logger.info(log_msg)

    def get_error_summary(self) -> dict:
        """获取错误摘要"""
        if not self.error_history:
            return {"total": 0}

        severity_counts = {}
        for error in self.error_history:
            sev = error.severity.value
            severity_counts[sev] = severity_counts.get(sev, 0) + 1

        return {
            "total": len(self.error_history),
            "by_severity": severity_counts,
            "recoverable": sum(1 for e in self.error_history if e.recoverable)
        }

    def clear_history(self):
        """清空错误历史"""
        self.error_history.clear()


# 全局错误处理器
_global_handler = ErrorHandler()


def get_error_handler() -> ErrorHandler:
    """获取全局错误处理器"""
    return _global_handler


def retry(
    max_retries: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
    on_retry: Optional[Callable] = None
):
    """
    重试装饰器

    Args:
        max_retries: 最大重试次数
        delay: 初始延迟（秒）
        backoff: 延迟增长倍数
        exceptions: 需要重试的异常类型
        on_retry: 重试时的回调函数

    Returns:
        装饰后的函数

    Example:
        @retry(max_retries=3, delay=1.0, exceptions=(LLMError,))
        def call_llm(prompt):
            return llm.invoke(prompt)
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            last_exception = None
            current_delay = delay

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e

                    if attempt < max_retries:
                        logger.warning(
                            f"{func.__name__} 失败 (尝试 {attempt + 1}/{max_retries + 1}): {e}"
                        )

                        if on_retry:
                            on_retry(attempt, e)

                        time.sleep(current_delay)
                        current_delay *= backoff
                    else:
                        logger.error(f"{func.__name__} 重试耗尽: {e}")

            raise last_exception

        return wrapper
    return decorator


def safe_execute(
    default_return: Any = None,
    error_handler: ErrorHandler = None,
    reraise: bool = False,
    reraise_severity: Tuple[ErrorSeverity, ...] = None
):
    """
    安全执行装饰器

    Args:
        default_return: 发生错误时的默认返回值
        error_handler: 错误处理器
        reraise: 是否重新抛出异常
        reraise_severity: 需要重新抛出的严重程度（None表示所有）

    Example:
        @safe_execute(default_return=None)
        def risky_operation():
            # 可能失败的操作
            pass
    """
    handler = error_handler or _global_handler
    severities = reraise_severity or (ErrorSeverity.HIGH, ErrorSeverity.CRITICAL)

    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            try:
                return func(*args, **kwargs)
            except Exception as e:
                info = handler.handle(
                    e,
                    context={"function": func.__name__},
                    reraise=False
                )

                if reraise:
                    if info.severity in severities or reraise_severity is None:
                        raise e

                return default_return

        return wrapper
    return decorator


def graceful_degradation(fallback: Callable = None):
    """
    优雅降级装饰器

    当主函数失败时，尝试使用备用方案

    Args:
        fallback: 备用函数

    Example:
        def fallback_analysis():
            return "简化分析结果"

        @graceful_degradation(fallback=fallback_analysis)
        def full_analysis():
            # 完整分析，可能失败
            pass
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            try:
                return func(*args, **kwargs)
            except Exception as e:
                logger.warning(f"{func.__name__} 失败，尝试降级: {e}")

                if fallback:
                    try:
                        return fallback(*args, **kwargs)
                    except Exception as fallback_error:
                        logger.error(f"降级方案也失败: {fallback_error}")
                        raise e
                else:
                    raise e

        return wrapper
    return decorator


class CircuitBreaker:
    """
    断路器

    防止持续调用失败的服务
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 60.0,
        half_open_requests: int = 1
    ):
        """
        初始化断路器

        Args:
            failure_threshold: 失败次数阈值
            recovery_timeout: 恢复超时时间（秒）
            half_open_requests: 半开状态允许的请求数
        """
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_requests = half_open_requests

        self.failure_count = 0
        self.last_failure_time = None
        self.state = "closed"  # closed, open, half_open

    def can_execute(self) -> bool:
        """检查是否可以执行"""
        if self.state == "closed":
            return True

        if self.state == "open":
            # 检查是否可以进入半开状态
            if self.last_failure_time:
                elapsed = time.time() - self.last_failure_time
                if elapsed >= self.recovery_timeout:
                    self.state = "half_open"
                    return True
            return False

        # half_open
        return True

    def record_success(self):
        """记录成功"""
        self.failure_count = 0
        self.state = "closed"

    def record_failure(self):
        """记录失败"""
        self.failure_count += 1
        self.last_failure_time = time.time()

        if self.failure_count >= self.failure_threshold:
            self.state = "open"

    def __call__(self, func: Callable) -> Callable:
        """作为装饰器使用"""
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            if not self.can_execute():
                raise AnalysisError(
                    f"断路器处于开启状态，跳过 {func.__name__}",
                    severity=ErrorSeverity.MEDIUM,
                    recoverable=True
                )

            try:
                result = func(*args, **kwargs)
                self.record_success()
                return result
            except Exception as e:
                self.record_failure()
                raise e

        return wrapper