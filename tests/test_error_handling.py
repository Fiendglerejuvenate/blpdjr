# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# tests/test_error_handling.py
"""
错误处理模块测试

测试异常处理、重试机制、优雅降级等功能
"""

import sys
import os
import time
from pathlib import Path

if sys.platform == 'win32':
    os.system('chcp 65001 > nul')

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from unittest.mock import Mock, patch

from src.utils.error_handler import (
    ErrorHandler,
    ErrorSeverity,
    AnalysisError,
    LLMError,
    DataError,
    AgentError,
    WorkflowError,
    ErrorInfo,
    retry,
    safe_execute,
    graceful_degradation,
    CircuitBreaker,
    get_error_handler
)


class TestErrorTypes:
    """错误类型测试"""

    def test_analysis_error_creation(self):
        """测试分析错误创建"""
        error = AnalysisError("测试错误", severity=ErrorSeverity.HIGH)

        assert str(error) == "测试错误"
        assert error.severity == ErrorSeverity.HIGH
        assert error.recoverable == True

    def test_llm_error(self):
        """测试LLM错误"""
        error = LLMError("LLM调用失败", context={"model": "gpt-4"})

        assert error.severity == ErrorSeverity.HIGH
        assert error.context["model"] == "gpt-4"
        assert error.recoverable == True

    def test_data_error(self):
        """测试数据错误"""
        error = DataError("数据获取失败")

        assert error.severity == ErrorSeverity.MEDIUM
        assert error.recoverable == True

    def test_agent_error(self):
        """测试智能体错误"""
        error = AgentError("智能体执行失败", agent_name="TestAgent")

        assert error.context["agent_name"] == "TestAgent"
        assert error.recoverable == True

    def test_workflow_error(self):
        """测试工作流错误"""
        error = WorkflowError("工作流中断", stage="debate")

        assert error.severity == ErrorSeverity.HIGH
        assert error.recoverable == False
        assert error.context["stage"] == "debate"


class TestErrorHandler:
    """错误处理器测试"""

    def test_handle_basic_error(self):
        """测试处理基础错误"""
        handler = ErrorHandler(enable_logging=False)

        error = ValueError("测试错误")
        info = handler.handle(error, context={"test": "context"})

        assert info.error_type == "ValueError"
        assert info.message == "测试错误"
        assert info.severity == ErrorSeverity.MEDIUM
        assert info.recoverable == True

    def test_handle_analysis_error(self):
        """测试处理分析错误"""
        handler = ErrorHandler(enable_logging=False)

        error = LLMError("LLM失败", context={"model": "gpt"})
        info = handler.handle(error)

        assert info.error_type == "LLMError"
        assert info.severity == ErrorSeverity.HIGH

    def test_error_history(self):
        """测试错误历史记录"""
        handler = ErrorHandler(enable_logging=False)

        # 生成多个错误
        for i in range(5):
            handler.handle(ValueError(f"错误{i}"))

        assert len(handler.error_history) == 5

    def test_error_summary(self):
        """测试错误摘要"""
        handler = ErrorHandler(enable_logging=False)

        handler.handle(LLMError("LLM错误"))
        handler.handle(DataError("数据错误"))
        handler.handle(WorkflowError("工作流错误"))

        summary = handler.get_error_summary()

        assert summary["total"] == 3
        assert "by_severity" in summary
        assert summary["recoverable"] == 2  # LLM和Data可恢复

    def test_max_history(self):
        """测试最大历史记录数"""
        handler = ErrorHandler(enable_logging=False)
        handler.max_history = 10

        for i in range(20):
            handler.handle(ValueError(f"错误{i}"))

        assert len(handler.error_history) == 10

    def test_reraise_high_severity(self):
        """测试高严重程度错误重新抛出"""
        handler = ErrorHandler(enable_logging=False)

        error = LLMError("严重错误")

        with pytest.raises(LLMError):
            handler.handle(error, reraise=True)


class TestRetryDecorator:
    """重试装饰器测试"""

    def test_retry_success_after_failure(self):
        """测试失败后重试成功"""
        call_count = 0

        @retry(max_retries=3, delay=0.1)
        def flaky_function():
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("临时错误")
            return "成功"

        result = flaky_function()

        assert result == "成功"
        assert call_count == 3

    def test_retry_max_retries_exceeded(self):
        """测试超过最大重试次数"""
        @retry(max_retries=2, delay=0.1)
        def always_fails():
            raise ValueError("始终失败")

        with pytest.raises(ValueError):
            always_fails()

    def test_retry_specific_exceptions(self):
        """测试特定异常重试"""
        call_count = 0

        @retry(max_retries=3, delay=0.1, exceptions=(ValueError,))
        def raises_type_error():
            nonlocal call_count
            call_count += 1
            raise TypeError("不重试的异常")

        with pytest.raises(TypeError):
            raises_type_error()

        assert call_count == 1  # 不应该重试

    def test_retry_with_backoff(self):
        """测试延迟退避"""
        delays = []

        def record_delay(attempt, error):
            pass  # 简化测试

        @retry(max_retries=2, delay=0.1, backoff=2.0, on_retry=record_delay)
        def fails_with_backoff():
            raise ValueError("测试")

        start = time.time()
        with pytest.raises(ValueError):
            fails_with_backoff()
        elapsed = time.time() - start

        # 总延迟应该是 0.1 + 0.2 = 0.3秒
        assert elapsed >= 0.25


class TestSafeExecute:
    """安全执行测试"""

    def test_safe_execute_success(self):
        """测试成功执行"""
        @safe_execute(default_return="默认值")
        def successful_function():
            return "成功"

        result = successful_function()
        assert result == "成功"

    def test_safe_execute_failure(self):
        """测试失败时返回默认值"""
        @safe_execute(default_return="默认值")
        def failing_function():
            raise ValueError("失败")

        result = failing_function()
        assert result == "默认值"

    def test_safe_execute_with_reraise(self):
        """测试重新抛出异常"""
        @safe_execute(default_return=None, reraise=True)
        def failing_function():
            raise ValueError("失败")

        with pytest.raises(ValueError):
            failing_function()


class TestGracefulDegradation:
    """优雅降级测试"""

    def test_fallback_on_failure(self):
        """测试失败时使用降级方案"""
        def fallback():
            return "降级结果"

        @graceful_degradation(fallback=fallback)
        def main_function():
            raise ValueError("主函数失败")

        result = main_function()
        assert result == "降级结果"

    def test_no_fallback(self):
        """测试无降级方案"""
        @graceful_degradation(fallback=None)
        def failing_function():
            raise ValueError("失败")

        with pytest.raises(ValueError):
            failing_function()

    def test_fallback_also_fails(self):
        """测试降级方案也失败"""
        def bad_fallback():
            raise TypeError("降级也失败")

        @graceful_degradation(fallback=bad_fallback)
        def main_function():
            raise ValueError("主函数失败")

        # 应该抛出原始异常
        with pytest.raises(ValueError):
            main_function()


class TestCircuitBreaker:
    """断路器测试"""

    def test_circuit_breaker_closed_state(self):
        """测试关闭状态"""
        breaker = CircuitBreaker(failure_threshold=3)

        @breaker
        def normal_function():
            return "成功"

        result = normal_function()
        assert result == "成功"
        assert breaker.state == "closed"

    def test_circuit_breaker_opens_after_threshold(self):
        """测试达到阈值后打开"""
        breaker = CircuitBreaker(failure_threshold=2, recovery_timeout=0.1)

        @breaker
        def failing_function():
            raise ValueError("失败")

        # 连续失败，断路器会打开
        for _ in range(2):
            try:
                failing_function()
            except (ValueError, AnalysisError):
                pass

        assert breaker.state == "open"

        # 再次调用应该被断路器阻止，抛出AnalysisError
        with pytest.raises(AnalysisError):
            failing_function()

    def test_circuit_breaker_blocks_when_open(self):
        """测试打开时阻止执行"""
        breaker = CircuitBreaker(failure_threshold=1, recovery_timeout=1.0)
        breaker.state = "open"
        breaker.last_failure_time = time.time()

        @breaker
        def any_function():
            return "不应该执行"

        with pytest.raises(AnalysisError):
            any_function()

    def test_circuit_breaker_recovers(self):
        """测试断路器恢复"""
        breaker = CircuitBreaker(failure_threshold=1, recovery_timeout=0.1)

        # 设置为打开状态
        breaker.state = "open"
        breaker.last_failure_time = time.time() - 0.2  # 已过恢复时间

        @breaker
        def recovering_function():
            return "恢复成功"

        result = recovering_function()
        assert result == "恢复成功"
        assert breaker.state == "closed"


class TestIntegration:
    """集成测试"""

    def test_combined_error_handling(self):
        """测试组合错误处理"""
        handler = ErrorHandler(enable_logging=False)
        breaker = CircuitBreaker(failure_threshold=2)

        @safe_execute(default_return=None, error_handler=handler)
        @breaker
        def protected_operation(should_fail=False):
            if should_fail:
                raise LLMError("LLM调用失败")
            return "成功"

        # 正常执行
        result = protected_operation(should_fail=False)
        assert result == "成功"

        # 失败执行
        result = protected_operation(should_fail=True)
        assert result is None

        # 检查错误记录
        assert len(handler.error_history) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])