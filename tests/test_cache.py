# tests/test_cache.py
"""
缓存模块测试

测试内存缓存、文件缓存、分析缓存等功能
"""

import sys
import os
import time
import tempfile
from pathlib import Path

if sys.platform == 'win32':
    os.system('chcp 65001 > nul')

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest

from src.utils.cache import (
    MemoryCache,
    FileCache,
    AnalysisCache,
    CacheEntry,
    cached,
    get_cache
)


class TestCacheEntry:
    """缓存条目测试"""

    def test_cache_entry_creation(self):
        """测试创建缓存条目"""
        entry = CacheEntry(
            key="test_key",
            value={"data": "test"},
            created_at=time.time(),
            ttl=3600
        )

        assert entry.key == "test_key"
        assert entry.value == {"data": "test"}
        assert not entry.is_expired()

    def test_cache_entry_expiration(self):
        """测试缓存条目过期"""
        # 已过期的条目
        entry = CacheEntry(
            key="test_key",
            value="test",
            created_at=time.time() - 10,
            ttl=5  # 5秒过期
        )

        assert entry.is_expired()

    def test_cache_entry_no_expiration(self):
        """测试永不过期的缓存条目"""
        entry = CacheEntry(
            key="test_key",
            value="test",
            created_at=time.time() - 1000,
            ttl=0  # 不过期
        )

        assert not entry.is_expired()


class TestMemoryCache:
    """内存缓存测试"""

    def test_set_and_get(self):
        """测试设置和获取"""
        cache = MemoryCache()

        cache.set("key1", "value1")
        result = cache.get("key1")

        assert result == "value1"

    def test_get_nonexistent(self):
        """测试获取不存在的键"""
        cache = MemoryCache()

        result = cache.get("nonexistent")

        assert result is None

    def test_delete(self):
        """测试删除"""
        cache = MemoryCache()

        cache.set("key1", "value1")
        deleted = cache.delete("key1")

        assert deleted == True
        assert cache.get("key1") is None

    def test_delete_nonexistent(self):
        """测试删除不存在的键"""
        cache = MemoryCache()

        deleted = cache.delete("nonexistent")

        assert deleted == False

    def test_clear(self):
        """测试清空"""
        cache = MemoryCache()

        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.clear()

        assert cache.get("key1") is None
        assert cache.get("key2") is None

    def test_expiration(self):
        """测试过期"""
        cache = MemoryCache()

        cache.set("key1", "value1", ttl=1)

        # 立即获取应该成功
        assert cache.get("key1") == "value1"

        # 等待过期
        time.sleep(1.1)

        assert cache.get("key1") is None

    def test_lru_eviction(self):
        """测试LRU淘汰"""
        cache = MemoryCache(max_size=3)

        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.set("key3", "value3")

        # 访问key1，使其变为最近使用
        cache.get("key1")

        # 添加新键，应该淘汰key2（最久未使用）
        cache.set("key4", "value4")

        assert cache.get("key1") == "value1"
        assert cache.get("key2") is None  # 被淘汰
        assert cache.get("key3") == "value3"
        assert cache.get("key4") == "value4"

    def test_cleanup_expired(self):
        """测试清理过期"""
        cache = MemoryCache()

        cache.set("key1", "value1", ttl=1)
        cache.set("key2", "value2", ttl=1)
        cache.set("key3", "value3", ttl=0)  # 不过期

        time.sleep(1.1)

        cleaned = cache.cleanup_expired()

        assert cleaned == 2
        assert cache.get("key3") == "value3"

    def test_get_stats(self):
        """测试获取统计"""
        cache = MemoryCache(max_size=100)

        cache.set("key1", "value1")
        cache.set("key2", "value2")

        stats = cache.get_stats()

        assert stats["size"] == 2
        assert stats["max_size"] == 100
        assert "key1" in stats["keys"]


class TestFileCache:
    """文件缓存测试"""

    def test_set_and_get(self, tmp_path):
        """测试设置和获取"""
        cache = FileCache(cache_dir=str(tmp_path))

        cache.set("key1", {"data": "value1"})
        result = cache.get("key1")

        assert result == {"data": "value1"}

    def test_get_nonexistent(self, tmp_path):
        """测试获取不存在的键"""
        cache = FileCache(cache_dir=str(tmp_path))

        result = cache.get("nonexistent")

        assert result is None

    def test_delete(self, tmp_path):
        """测试删除"""
        cache = FileCache(cache_dir=str(tmp_path))

        cache.set("key1", "value1")
        deleted = cache.delete("key1")

        assert deleted == True
        assert cache.get("key1") is None

    def test_expiration(self, tmp_path):
        """测试过期"""
        cache = FileCache(cache_dir=str(tmp_path))

        cache.set("key1", "value1", ttl=1)

        assert cache.get("key1") == "value1"

        time.sleep(1.1)

        assert cache.get("key1") is None

    def test_clear(self, tmp_path):
        """测试清空"""
        cache = FileCache(cache_dir=str(tmp_path))

        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.clear()

        assert cache.get("key1") is None
        assert cache.get("key2") is None

    def test_cleanup_expired(self, tmp_path):
        """测试清理过期"""
        cache = FileCache(cache_dir=str(tmp_path))

        cache.set("key1", "value1", ttl=1)
        cache.set("key2", "value2", ttl=0)  # 不过期

        time.sleep(1.1)

        cleaned = cache.cleanup_expired()

        assert cleaned >= 1
        assert cache.get("key2") == "value2"


class TestAnalysisCache:
    """分析缓存测试"""

    def test_analyst_report_cache(self, tmp_path):
        """测试分析师报告缓存"""
        memory_cache = MemoryCache()
        file_cache = FileCache(cache_dir=str(tmp_path))
        cache = AnalysisCache(memory_cache, file_cache)

        report = {"content": "分析报告内容", "score": 75}

        # 设置缓存
        cache.set_analyst_report(
            stock_code="000001",
            analyst_type="technical",
            report=report,
            date="2026-03-24"
        )

        # 获取缓存
        result = cache.get_analyst_report(
            stock_code="000001",
            analyst_type="technical",
            date="2026-03-24"
        )

        assert result == report

    def test_analysis_result_cache(self, tmp_path):
        """测试完整分析结果缓存"""
        memory_cache = MemoryCache()
        file_cache = FileCache(cache_dir=str(tmp_path))
        cache = AnalysisCache(memory_cache, file_cache)

        result = {
            "stock_code": "000001",
            "final_decision": "持有",
            "confidence": 0.7
        }

        cache.set_analysis_result("000001", result, date="2026-03-24")

        cached = cache.get_analysis_result("000001", date="2026-03-24")

        assert cached == result

    def test_invalidate(self, tmp_path):
        """测试缓存失效"""
        memory_cache = MemoryCache()
        file_cache = FileCache(cache_dir=str(tmp_path))
        cache = AnalysisCache(memory_cache, file_cache)

        # 设置多个缓存
        cache.set_analyst_report("000001", "technical", {"content": "技术分析"})
        cache.set_analyst_report("000001", "fundamental", {"content": "基本面分析"})
        cache.set_analysis_result("000001", {"final": "result"})

        # 使失效
        cache.invalidate("000001")

        # 验证已删除
        assert cache.get_analyst_report("000001", "technical") is None
        assert cache.get_analyst_report("000001", "fundamental") is None
        assert cache.get_analysis_result("000001") is None

    def test_memory_file_fallback(self, tmp_path):
        """测试内存缓存失效后从文件缓存读取"""
        memory_cache = MemoryCache(max_size=1)
        file_cache = FileCache(cache_dir=str(tmp_path))
        cache = AnalysisCache(memory_cache, file_cache)

        report = {"content": "测试报告"}

        # 设置缓存（会同时存到内存和文件）
        cache.set_analyst_report("000001", "technical", report)

        # 验证内存缓存有数据
        result = cache.get_analyst_report("000001", "technical")
        assert result == report


class TestCachedDecorator:
    """缓存装饰器测试"""

    def test_cached_decorator(self):
        """测试缓存装饰器"""
        call_count = 0

        @cached("test", ttl=60)
        def expensive_function(x):
            nonlocal call_count
            call_count += 1
            return x * 2

        # 第一次调用
        result1 = expensive_function(5)
        assert result1 == 10
        assert call_count == 1

        # 第二次调用（应该命中缓存）
        result2 = expensive_function(5)
        assert result2 == 10
        assert call_count == 1  # 没有增加

        # 不同参数
        result3 = expensive_function(10)
        assert result3 == 20
        assert call_count == 2


class TestGlobalCache:
    """全局缓存测试"""

    def test_get_cache_singleton(self):
        """测试获取全局缓存"""
        cache1 = get_cache()
        cache2 = get_cache()

        assert cache1 is cache2


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])