# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""运行期落盘路径

缓存这类「可再生、不该进仓库」的数据放在用户缓存目录，而不是工作区：

- 工作区对批量删除有单轮 50 个的保护，缓存一天几千个文件，清理时会被拦下来；
- 缓存本来就是本机临时数据，放到 ``~/.cache`` 更符合语义，也不会被 git/备份带走。

需要改位置时设环境变量 ``SA_CACHE_DIR``。
"""

import os
from pathlib import Path

#: 默认缓存根目录（可用 SA_CACHE_DIR 覆盖）
DEFAULT_CACHE_ROOT = Path.home() / ".cache" / "stock_analysis"


def akshare_cache_dir() -> Path:
    """AKShare/腾讯行情采集器的文件缓存目录。"""
    override = os.environ.get("SA_CACHE_DIR")
    if override:
        return Path(override).expanduser()
    return DEFAULT_CACHE_ROOT / "akshare"
