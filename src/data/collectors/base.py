# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
采集器基类

提供重试、限流、缓存等通用能力。
"""

import time
import random
import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Optional
from datetime import datetime

import pandas as pd

from src.utils.logger import get_logger
from src.utils.paths import akshare_cache_dir

logger = get_logger(__name__)

#: 未显式传 cache_dir 时用它，实例化时再解析成真实路径（支持 SA_CACHE_DIR）
_DEFAULT_CACHE = object()


def purge_expired_cache(cache_dir, ttl_seconds: float) -> int:
    """删除 cache_dir 下 mtime 早于 ttl 的 parquet 缓存，返回删除数量。

    缓存只按 mtime 判过期，过期文件既不会被复用、也不会自行消失，
    所以需要定期清扫，否则目录会无限增长。
    """
    root = Path(cache_dir)
    if not root.is_dir():
        return 0
    cutoff = time.time() - ttl_seconds
    removed = 0
    for f in root.glob("*.parquet"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
        except OSError:
            continue
    return removed


class BaseCollector:
    """数据采集器基类"""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        request_interval: tuple = (0.5, 1.5),
        cache_dir: Any = _DEFAULT_CACHE,
        cache_ttl_hours: float = 4.0,
    ):
        """
        Args:
            max_retries: 最大重试次数
            base_delay: 重试基础延迟（秒），指数退避
            request_interval: 请求间随机延迟范围（秒）
            cache_dir: 本地文件缓存目录（None 禁用；不传则用 ~/.cache/stock_analysis/akshare，
                可用环境变量 SA_CACHE_DIR 覆盖）
            cache_ttl_hours: 缓存过期时间（小时）
        """
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.request_interval = request_interval
        if cache_dir is _DEFAULT_CACHE:
            cache_dir = str(akshare_cache_dir())
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.cache_ttl_seconds = cache_ttl_hours * 3600

        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

        self._last_request_time: float = 0

    def _throttle(self) -> None:
        """请求间限流"""
        if self._last_request_time > 0:
            elapsed = time.time() - self._last_request_time
            min_interval = random.uniform(*self.request_interval)
            if elapsed < min_interval:
                time.sleep(min_interval - elapsed)
        self._last_request_time = time.time()

    def _retry_with_backoff(self, func: Callable, *args, **kwargs) -> Any:
        """带指数退避的重试执行"""
        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                self._throttle()
                return func(*args, **kwargs)
            except Exception as e:
                last_error = e
                if attempt < self.max_retries:
                    delay = self.base_delay * (2 ** attempt) + random.uniform(0, 1)
                    logger.warning(
                        f"请求失败 (attempt {attempt + 1}/{self.max_retries + 1}): "
                        f"{type(e).__name__}: {e}, {delay:.1f}s 后重试"
                    )
                    time.sleep(delay)
                else:
                    logger.error(
                        f"请求最终失败: {type(e).__name__}: {e}"
                    )
        raise last_error

    # --- 文件缓存 ---

    def _cache_key(self, prefix: str, *args) -> str:
        """生成缓存文件名"""
        raw = f"{prefix}:{'|'.join(str(a) for a in args)}"
        return hashlib.md5(raw.encode()).hexdigest()

    def _read_cache(self, cache_key: str) -> Optional[pd.DataFrame]:
        """读取文件缓存"""
        if not self.cache_dir:
            return None
        cache_file = self.cache_dir / f"{cache_key}.parquet"
        if not cache_file.exists():
            return None
        # 检查过期：过期文件永不复用，顺手删掉，避免目录无限增长
        age = time.time() - cache_file.stat().st_mtime
        if age > self.cache_ttl_seconds:
            cache_file.unlink(missing_ok=True)
            return None
        try:
            df = pd.read_parquet(cache_file)
            logger.debug(f"Cache hit: {cache_key}")
            return df
        except Exception:
            return None

    def _write_cache(self, cache_key: str, df: pd.DataFrame) -> None:
        """写入文件缓存"""
        if not self.cache_dir or df is None or df.empty:
            return
        cache_file = self.cache_dir / f"{cache_key}.parquet"
        try:
            df.to_parquet(cache_file, index=False)
        except Exception as e:
            logger.debug(f"Cache write failed: {e}")

    def _cached_fetch(
        self, prefix: str, fetch_func: Callable, cache_id: str = ""
    ) -> pd.DataFrame:
        """
        带文件缓存的数据获取

        Args:
            prefix: 缓存前缀（数据类型标识）
            fetch_func: 无参获取函数（闭包）
            cache_id: 缓存唯一标识（用于区分不同参数的调用）
        """
        cache_key = self._cache_key(prefix, cache_id)
        cached = self._read_cache(cache_key)
        if cached is not None:
            return cached

        df = self._retry_with_backoff(fetch_func)
        if df is not None and not df.empty:
            self._write_cache(cache_key, df)
        return df if df is not None else pd.DataFrame()
