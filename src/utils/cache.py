# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# src/utils/cache.py
"""
缓存模块

提供多层缓存支持：
1. 内存缓存 - 快速访问
2. 文件缓存 - 持久化存储
3. 分析结果缓存 - 减少重复计算
"""

import os
import json
import time
import hashlib
import threading
from typing import Any, Dict, Optional, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from functools import wraps

from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class CacheEntry:
    """缓存条目"""
    key: str
    value: Any
    created_at: float
    ttl: int  # 秒
    metadata: Dict = field(default_factory=dict)

    def is_expired(self) -> bool:
        """检查是否过期"""
        if self.ttl <= 0:
            return False
        return time.time() - self.created_at > self.ttl


class MemoryCache:
    """
    内存缓存

    特点：
    - 快速访问
    - 支持TTL过期
    - 支持LRU淘汰
    - 线程安全
    """

    def __init__(self, max_size: int = 1000, default_ttl: int = 3600):
        """
        初始化内存缓存

        Args:
            max_size: 最大缓存数量
            default_ttl: 默认过期时间（秒）
        """
        self.max_size = max_size
        self.default_ttl = default_ttl
        self._cache: Dict[str, CacheEntry] = {}
        self._lock = threading.RLock()
        self._access_order = []  # LRU顺序

    def get(self, key: str) -> Optional[Any]:
        """
        获取缓存值

        Args:
            key: 缓存键

        Returns:
            缓存值，不存在或过期返回None
        """
        with self._lock:
            if key not in self._cache:
                return None

            entry = self._cache[key]

            # 检查过期
            if entry.is_expired():
                self._remove(key)
                return None

            # 更新访问顺序
            if key in self._access_order:
                self._access_order.remove(key)
            self._access_order.append(key)

            return entry.value

    def set(
        self,
        key: str,
        value: Any,
        ttl: int = None,
        metadata: Dict = None
    ):
        """
        设置缓存值

        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间（秒），None使用默认值
            metadata: 元数据
        """
        with self._lock:
            # 检查容量，必要时淘汰
            while len(self._cache) >= self.max_size and key not in self._cache:
                self._evict_lru()

            entry = CacheEntry(
                key=key,
                value=value,
                created_at=time.time(),
                ttl=ttl if ttl is not None else self.default_ttl,
                metadata=metadata or {}
            )

            self._cache[key] = entry

            # 更新访问顺序
            if key in self._access_order:
                self._access_order.remove(key)
            self._access_order.append(key)

    def delete(self, key: str) -> bool:
        """
        删除缓存

        Args:
            key: 缓存键

        Returns:
            是否删除成功
        """
        with self._lock:
            if key in self._cache:
                self._remove(key)
                return True
            return False

    def clear(self):
        """清空缓存"""
        with self._lock:
            self._cache.clear()
            self._access_order.clear()

    def _remove(self, key: str):
        """移除缓存条目"""
        if key in self._cache:
            del self._cache[key]
        if key in self._access_order:
            self._access_order.remove(key)

    def _evict_lru(self):
        """淘汰最近最少使用的条目"""
        if self._access_order:
            lru_key = self._access_order.pop(0)
            if lru_key in self._cache:
                del self._cache[lru_key]

    def cleanup_expired(self) -> int:
        """
        清理过期条目

        Returns:
            清理的条目数
        """
        with self._lock:
            expired_keys = [
                key for key, entry in self._cache.items()
                if entry.is_expired()
            ]

            for key in expired_keys:
                self._remove(key)

            return len(expired_keys)

    def get_stats(self) -> Dict:
        """获取缓存统计"""
        with self._lock:
            return {
                "size": len(self._cache),
                "max_size": self.max_size,
                "keys": list(self._cache.keys())
            }


class FileCache:
    """
    文件缓存

    特点：
    - 持久化存储
    - 支持TTL过期
    - 适合大数据量
    """

    def __init__(self, cache_dir: str = "./data/cache", default_ttl: int = 86400):
        """
        初始化文件缓存

        Args:
            cache_dir: 缓存目录
            default_ttl: 默认过期时间（秒）
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.default_ttl = default_ttl

    def _get_file_path(self, key: str) -> Path:
        """获取缓存文件路径"""
        # 使用hash作为文件名，避免特殊字符问题
        key_hash = hashlib.md5(key.encode()).hexdigest()
        return self.cache_dir / f"{key_hash}.json"

    def get(self, key: str) -> Optional[Any]:
        """
        获取缓存值

        Args:
            key: 缓存键

        Returns:
            缓存值，不存在或过期返回None
        """
        file_path = self._get_file_path(key)

        if not file_path.exists():
            return None

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            # 检查过期
            if data.get("ttl", 0) > 0:
                created_at = data.get("created_at", 0)
                if time.time() - created_at > data["ttl"]:
                    self.delete(key)
                    return None

            return data.get("value")

        except Exception as e:
            logger.warning(f"读取缓存失败: {e}")
            return None

    def set(
        self,
        key: str,
        value: Any,
        ttl: int = None,
        metadata: Dict = None
    ):
        """
        设置缓存值

        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间（秒）
            metadata: 元数据
        """
        file_path = self._get_file_path(key)

        data = {
            "key": key,
            "value": value,
            "created_at": time.time(),
            "ttl": ttl if ttl is not None else self.default_ttl,
            "metadata": metadata or {}
        }

        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"写入缓存失败: {e}")

    def delete(self, key: str) -> bool:
        """删除缓存"""
        file_path = self._get_file_path(key)

        if file_path.exists():
            try:
                file_path.unlink()
                return True
            except Exception as e:
                logger.warning(f"删除缓存失败: {e}")
                return False
        return False

    def clear(self):
        """清空所有缓存"""
        for file_path in self.cache_dir.glob("*.json"):
            try:
                file_path.unlink()
            except Exception as exc:
                # 删不掉就跳过：清理是尽力而为，但必须留痕，否则坏文件无从排查
                logger.debug(f"清理缓存文件失败 {file_path}: {exc}")

    def cleanup_expired(self) -> int:
        """清理过期缓存"""
        cleaned = 0

        for file_path in self.cache_dir.glob("*.json"):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                if data.get("ttl", 0) > 0:
                    created_at = data.get("created_at", 0)
                    if time.time() - created_at > data["ttl"]:
                        file_path.unlink()
                        cleaned += 1

            except Exception as exc:
                logger.debug(f"跳过损坏或不可读的缓存文件 {file_path}: {exc}")

        return cleaned


class AnalysisCache:
    """
    分析结果缓存

    专门用于缓存股票分析结果
    """

    def __init__(
        self,
        memory_cache: MemoryCache = None,
        file_cache: FileCache = None
    ):
        """
        初始化分析缓存

        Args:
            memory_cache: 内存缓存实例
            file_cache: 文件缓存实例
        """
        self.memory = memory_cache or MemoryCache(max_size=500)
        self.file = file_cache or FileCache()

    def _make_key(self, prefix: str, stock_code: str, date: str = None) -> str:
        """生成缓存键"""
        if date:
            return f"{prefix}:{stock_code}:{date}"
        return f"{prefix}:{stock_code}"

    def get_analyst_report(
        self,
        stock_code: str,
        analyst_type: str,
        date: str = None
    ) -> Optional[Dict]:
        """
        获取分析师报告缓存

        Args:
            stock_code: 股票代码
            analyst_type: 分析师类型
            date: 分析日期

        Returns:
            缓存的分析报告
        """
        key = self._make_key(f"analyst:{analyst_type}", stock_code, date)

        # 先查内存缓存
        result = self.memory.get(key)
        if result is not None:
            return result

        # 再查文件缓存
        result = self.file.get(key)
        if result is not None:
            # 回填内存缓存
            self.memory.set(key, result)
            return result

        return None

    def set_analyst_report(
        self,
        stock_code: str,
        analyst_type: str,
        report: Dict,
        date: str = None,
        ttl: int = 3600
    ):
        """
        设置分析师报告缓存

        Args:
            stock_code: 股票代码
            analyst_type: 分析师类型
            report: 分析报告
            date: 分析日期
            ttl: 过期时间
        """
        key = self._make_key(f"analyst:{analyst_type}", stock_code, date)

        self.memory.set(key, report, ttl=ttl)
        self.file.set(key, report, ttl=ttl)

    def get_analysis_result(
        self,
        stock_code: str,
        date: str = None
    ) -> Optional[Dict]:
        """
        获取完整分析结果缓存

        Args:
            stock_code: 股票代码
            date: 分析日期

        Returns:
            缓存的分析结果
        """
        key = self._make_key("analysis", stock_code, date)

        result = self.memory.get(key)
        if result is not None:
            return result

        result = self.file.get(key)
        if result is not None:
            self.memory.set(key, result)
            return result

        return None

    def set_analysis_result(
        self,
        stock_code: str,
        result: Dict,
        date: str = None,
        ttl: int = 7200
    ):
        """
        设置完整分析结果缓存

        Args:
            stock_code: 股票代码
            result: 分析结果
            date: 分析日期
            ttl: 过期时间
        """
        key = self._make_key("analysis", stock_code, date)

        self.memory.set(key, result, ttl=ttl)
        self.file.set(key, result, ttl=ttl)

    def invalidate(self, stock_code: str, date: str = None):
        """
        使缓存失效

        Args:
            stock_code: 股票代码
            date: 分析日期
        """
        # 删除分析师报告
        for analyst_type in ["technical", "fundamental", "news", "sentiment"]:
            key = self._make_key(f"analyst:{analyst_type}", stock_code, date)
            self.memory.delete(key)
            self.file.delete(key)

        # 删除分析结果
        key = self._make_key("analysis", stock_code, date)
        self.memory.delete(key)
        self.file.delete(key)


def cached(
    key_prefix: str,
    ttl: int = 3600,
    cache: AnalysisCache = None
):
    """
    缓存装饰器

    自动缓存函数结果

    Args:
        key_prefix: 缓存键前缀
        ttl: 过期时间
        cache: 缓存实例

    Example:
        @cached("stock_info", ttl=1800)
        def get_stock_info(stock_code: str):
            return fetch_stock_info(stock_code)
    """
    _cache = cache or AnalysisCache()

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            # 生成缓存键
            key_parts = [key_prefix, func.__name__]
            key_parts.extend(str(arg) for arg in args)
            key_parts.extend(f"{k}={v}" for k, v in sorted(kwargs.items()))
            cache_key = ":".join(key_parts)

            # 查缓存
            result = _cache.memory.get(cache_key)
            if result is not None:
                logger.debug(f"缓存命中: {cache_key}")
                return result

            # 执行函数
            result = func(*args, **kwargs)

            # 存缓存
            if result is not None:
                _cache.memory.set(cache_key, result, ttl=ttl)

            return result

        return wrapper
    return decorator


# 全局缓存实例
_global_cache = None


def get_cache() -> AnalysisCache:
    """获取全局缓存实例"""
    global _global_cache
    if _global_cache is None:
        _global_cache = AnalysisCache()
    return _global_cache