# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""缓存目录的位置与覆盖方式

缓存一天会生成几千个文件，放在工作区里会被批量删除保护拦住（单轮 50 个），
所以默认放到 ~/.cache/stock_analysis/akshare；需要改位置时用 SA_CACHE_DIR。
"""

from pathlib import Path

from src.data.collectors.base import BaseCollector
from src.utils.paths import akshare_cache_dir

ROOT = Path(__file__).resolve().parents[1]


def test_default_cache_lives_outside_workspace():
    default = akshare_cache_dir()
    assert default == Path.home() / ".cache" / "stock_analysis" / "akshare"
    assert ROOT not in default.parents


def test_env_override_is_honoured(monkeypatch, tmp_path):
    monkeypatch.setenv("SA_CACHE_DIR", str(tmp_path / "cache"))
    collector = BaseCollector()
    assert collector.cache_dir == tmp_path / "cache"
    assert collector.cache_dir.is_dir()


def test_none_still_disables_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("SA_CACHE_DIR", str(tmp_path / "cache"))
    assert BaseCollector(cache_dir=None).cache_dir is None


def test_collectors_do_not_hardcode_workspace_cache():
    """防止有人再把缓存路径写回 data/cache/akshare。"""
    for name in (
        "src/data/collectors/base.py",
        "src/data/collectors/akshare_enhanced.py",
        "src/data/pipelines/daily_update_pipeline.py",
        "src/data/pipelines/bootstrap_pipeline.py",
        "scripts/daily_update.py",
    ):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "./data/cache/akshare" not in text, name
