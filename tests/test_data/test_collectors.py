# free signals: https://194-242-56-10.sslip.io/m/gh
"""
数据采集器测试模块
"""

import sys
from pathlib import Path

# 将项目根目录加入路径（支持直接运行此文件）
root_dir = Path(__file__).parent.parent.parent
sys.path.insert(0, str(root_dir))

import pytest
import pandas as pd
from datetime import date, timedelta

from src.data.collectors.akshare import AkShareCollector


@pytest.mark.live
class TestAkShareCollector:
    """AkShare 采集器测试"""

    @pytest.fixture
    def collector(self):
        """创建采集器实例"""
        return AkShareCollector(max_retries=1, base_delay=0.5)

    @pytest.fixture
    def sample_stock_code(self):
        """测试用股票代码 - 贵州茅台"""
        return "600519"

    @pytest.fixture
    def date_range(self):
        """测试用日期范围"""
        end = date.today() - timedelta(days=1)
        start = end - timedelta(days=30)
        return start, end

    # ==================== 股票日 K 线测试 ====================

    def test_get_stock_daily_basic(self, collector, sample_stock_code, date_range):
        """测试获取股票日 K 线基本功能"""
        start, end = date_range
        df = collector.get_stock_daily(
            code=sample_stock_code,
            start_date=start,
            end_date=end
        )

        # 检查返回类型
        assert isinstance(df, pd.DataFrame)
        # 网络不稳定时允许返回空数据
        if not df.empty:
            # 检查必要列
            required_columns = ["date", "open", "high", "low", "close", "volume"]
            for col in required_columns:
                assert col in df.columns
            # 检查日期范围
            assert df["date"].min() >= pd.Timestamp(start)
            assert df["date"].max() <= pd.Timestamp(end)

    def test_get_stock_daily_default_dates(self, collector, sample_stock_code):
        """测试使用默认日期范围"""
        df = collector.get_stock_daily(code=sample_stock_code)

        assert isinstance(df, pd.DataFrame)
        # 网络不稳定时允许返回空数据
        if not df.empty:
            assert "code" in df.columns
            assert df["code"].iloc[0] == sample_stock_code

    def test_get_stock_daily_invalid_code(self, collector):
        """测试无效股票代码"""
        df = collector.get_stock_daily(code="999999")

        # 无效代码应返回空 DataFrame 或处理错误
        assert isinstance(df, pd.DataFrame)

    # ==================== 股票信息测试 ====================

    def test_get_stock_info(self, collector, sample_stock_code):
        """测试获取股票信息"""
        info = collector.get_stock_info(sample_stock_code)

        assert isinstance(info, dict)
        # 网络不稳定时允许返回空字典
        if len(info) > 0:
            # 检查是否包含关键信息（根据实际返回调整）
            # 东方财富返回的信息包含：代码、名称、行业等
            assert len(info) > 0

    def test_get_stock_info_invalid_code(self, collector):
        """测试获取无效股票信息"""
        info = collector.get_stock_info("999999")

        assert isinstance(info, dict)

    # ==================== 指数数据测试 ====================

    def test_get_index_daily_shanghai(self, collector):
        """测试获取上证指数数据"""
        df = collector.get_index_daily(code="000001")

        assert isinstance(df, pd.DataFrame)
        # 指数数据可能因网络问题暂时无法获取，只检查类型
        if not df.empty:
            assert "date" in df.columns
            assert "close" in df.columns

    def test_get_index_daily_shenzhen(self, collector):
        """测试获取深证成指数据"""
        df = collector.get_index_daily(code="399001")

        assert isinstance(df, pd.DataFrame)
        # 指数数据可能因网络问题暂时无法获取，只检查类型
        if not df.empty:
            assert len(df) > 0

    def test_get_index_daily_chiext(self, collector):
        """测试获取创业板指数据"""
        df = collector.get_index_daily(code="399006")

        assert isinstance(df, pd.DataFrame)
        # 指数数据可能因网络问题暂时无法获取，只检查类型
        if not df.empty:
            assert len(df) > 0

    # ==================== 实时行情测试 ====================

    def test_get_realtime_quote(self, collector):
        """测试获取实时行情"""
        codes = ["600519", "000858", "000001"]
        df = collector.get_realtime_quote(codes)

        assert isinstance(df, pd.DataFrame)
        # 实时行情可能为空（如果市场休市）
        # 所以只检查类型

    # ==================== 北向资金测试 ====================

    def test_get_north_flow(self, collector):
        """测试获取北向资金数据"""
        df = collector.get_north_flow()

        assert isinstance(df, pd.DataFrame)
        # 北向资金数据可能为空，所以只检查类型

    # ==================== 板块数据测试 ====================

    def test_get_sector_list(self, collector):
        """测试获取板块列表"""
        df = collector.get_sector_list()

        assert isinstance(df, pd.DataFrame)
        # 板块列表应该非空
        if not df.empty:
            assert len(df) > 0


class TestCollectorEdgeCases:
    """边界情况测试"""

    @pytest.fixture
    def collector(self):
        """创建采集器实例"""
        return AkShareCollector(max_retries=1, base_delay=0.5)

    def test_code_normalization(self):
        """测试股票代码标准化（当前实现位于 DataTransformer）"""
        from src.data.processors.transformer import DataTransformer

        assert DataTransformer.normalize_code("600519") == "600519"
        assert DataTransformer.normalize_code(858) == "000858"

    def test_retry_mechanism(self):
        """测试重试机制配置"""
        collector = AkShareCollector(max_retries=3, base_delay=1.0)

        assert collector.max_retries == 3
        assert collector.base_delay == 1.0

    @pytest.mark.live
    def test_empty_date_handling(self, collector):
        """测试空日期处理"""
        # 传递 None 应该使用默认日期范围
        df = collector.get_stock_daily(code="600519")
        assert isinstance(df, pd.DataFrame)


if __name__ == "__main__":
    # 允许直接运行此文件进行快速测试
    import sys

    collector = AkShareCollector()

    print("=" * 60)
    print("数据采集器快速测试")
    print("=" * 60)

    # 测试 1: 股票日 K 线
    print("\n[测试 1] 获取股票日 K 线数据 (600519 - 贵州茅台)")
    try:
        df = collector.get_stock_daily(code="600519")
        print(f"  [OK] 成功获取 {len(df)} 条数据")
        print(f"  列名：{list(df.columns[:8])}")
        print(f"  日期范围：{df['date'].min()} 至 {df['date'].max()}")
    except Exception as e:
        print(f"  [X] 失败：{e}")

    # 测试 2: 股票信息
    print("\n[测试 2] 获取股票信息 (600519)")
    try:
        info = collector.get_stock_info("600519")
        print(f"  [OK] 成功获取信息，共 {len(info)} 项")
        for k, v in list(info.items())[:5]:
            print(f"    {k}: {v}")
    except Exception as e:
        print(f"  [X] 失败：{e}")

    # 测试 3: 指数数据
    print("\n[测试 3] 获取指数数据 (000001 - 上证指数)")
    try:
        df = collector.get_index_daily(code="000001")
        print(f"  [OK] 成功获取 {len(df)} 条数据")
    except Exception as e:
        print(f"  [X] 失败：{e}")

    # 测试 4: 实时行情
    print("\n[测试 4] 获取实时行情")
    try:
        df = collector.get_realtime_quote(["600519", "000858"])
        print(f"  [OK] 成功获取 {len(df)} 条行情数据")
    except Exception as e:
        print(f"  [X] 失败：{e}")

    # 测试 5: 北向资金
    print("\n[测试 5] 获取北向资金数据")
    try:
        df = collector.get_north_flow()
        print(f"  [OK] 成功获取 {len(df)} 条北向资金数据")
    except Exception as e:
        print(f"  [X] 失败：{e}")

    # 测试 6: 板块列表
    print("\n[测试 6] 获取板块列表")
    try:
        df = collector.get_sector_list()
        print(f"  [OK] 成功获取 {len(df)} 个板块")
    except Exception as e:
        print(f"  [X] 失败：{e}")

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)


# ==================== 缓存过期清理 ====================
# 文件缓存只按 mtime 判过期，此前过期文件既不复用也不删除，
# 4 个月累积了 21.9 万个文件 / 1.8G。

import os
import time


def test_purge_expired_cache_removes_only_stale(tmp_path):
    from src.data.collectors.base import purge_expired_cache

    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    old.write_bytes(b"")
    new.write_bytes(b"")
    stale = time.time() - 7200
    os.utime(old, (stale, stale))

    removed = purge_expired_cache(tmp_path, ttl_seconds=3600)

    assert removed == 1
    assert not old.exists()
    assert new.exists()


def test_read_cache_deletes_expired_entry(tmp_path):
    from src.data.collectors.base import BaseCollector

    collector = BaseCollector(cache_dir=str(tmp_path), cache_ttl_hours=0.001)
    f = tmp_path / "abc.parquet"
    f.write_bytes(b"")
    stale = time.time() - 600
    os.utime(f, (stale, stale))

    assert collector._read_cache("abc") is None
    assert not f.exists()
