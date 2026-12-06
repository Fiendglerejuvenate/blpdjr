# AKShare 网络稳定性解决方案

## 问题描述

在使用 AKShare 获取 A股数据时，经常遇到网络连接不稳定的问题：

```
('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))
```

## 问题根因分析

| 原因 | 说明 | 影响 |
|------|------|------|
| **版本过旧** | AKShare 每月更新多次适配上游网站变化 | 接口失效 |
| **上游服务器压力** | 交易时段（9:30-15:00）服务器负载高 | 连接超时 |
| **反爬虫机制** | 短时间大量请求被识别为爬虫 | 请求被拒 |
| **网络环境** | 本地网络波动 | 间歇性失败 |

## 解决方案

创建了 `EnhancedAkShareCollector` 类（位于 `src/data/collectors/akshare_enhanced.py`），实现了以下特性：

### 1. 指数退避重试

```python
def _exponential_backoff_delay(self, attempt: int) -> float:
    """计算指数退避延迟"""
    delay = self.base_delay * (2 ** attempt)
    # 添加随机抖动
    delay = delay * (0.5 + random.random())
    return min(delay, self.max_delay)
```

配置参数：
- `max_retries`: 最大重试次数（默认5次）
- `base_delay`: 基础延迟时间（默认2秒）
- `max_delay`: 最大延迟时间（默认30秒）

重试延迟示例：
- 第1次重试：~2-4秒
- 第2次重试：~4-8秒
- 第3次重试：~8-16秒
- 第4次重试：~16-30秒

### 2. 请求间随机延时

```python
def _wait_before_request(self):
    """请求前等待（限流保护）"""
    # 确保最小请求间隔
    elapsed = time.time() - self._last_request_time
    if elapsed < self._min_request_gap:
        time.sleep(self._min_request_gap - elapsed)

    # 随机延时
    if self.request_interval:
        delay = random.uniform(*self.request_interval)
        time.sleep(delay)
```

配置参数：
- `request_interval`: 随机延时范围（默认1.0-3.0秒）
- `_min_request_gap`: 最小请求间隔（默认0.5秒）

### 3. 本地文件缓存

```python
def _save_to_cache(self, cache_key: str, data: Any):
    """保存数据到缓存"""
    # 支持 DataFrame 和 dict 类型
    if isinstance(data, pd.DataFrame):
        data = {
            "_type": "DataFrame",
            "data": data.to_dict("records"),
            "columns": list(data.columns)
        }
    # ...保存到 JSON 文件
```

缓存特性：
- 默认缓存目录：`./data/cache/akshare/`
- 默认过期时间：4小时
- 支持 DataFrame 和 dict 类型
- 每个请求使用唯一缓存键（基于方法名和参数）

### 4. 智能错误检测

自动识别限流错误，加倍等待时间：

```python
is_rate_limit = any([
    "Connection aborted" in error_msg,
    "Remote end closed" in error_msg,
    "429" in error_msg,
    "Too Many Requests" in error_msg,
])

if is_rate_limit:
    delay = delay * 2  # 限流错误，等待更长时间
```

### 5. 版本检查（新增）

初始化时自动检查 AKShare 版本，提示更新：

```python
def _check_version(self):
    """检查AKShare版本"""
    # 对比当前版本和PyPI最新版本
    if current != latest:
        logger.warning(
            f"AKShare 版本过旧: {current} < {latest}，"
            f"建议运行: pip install --upgrade akshare"
        )
```

## 使用方法

### 直接使用增强版采集器

```python
from src.data.collectors.akshare_enhanced import EnhancedAkShareCollector

collector = EnhancedAkShareCollector(
    max_retries=5,
    base_delay=2.0,
    max_delay=30.0,
    request_interval=(1.0, 3.0),
    cache_expire_hours=4,
)

# 获取股票数据
df = collector.get_stock_daily("000001")
```

### 通过增强版适配器使用

```python
from src.data.adapter.enhanced_adapter import EnhancedDataAdapter

adapter = EnhancedDataAdapter()  # 自动使用增强版采集器

# 获取资金流向
money_flow = adapter.get_money_flow("000001", days=30)
```

## 最佳实践

### 1. 定期更新 AKShare

```bash
# 检查并更新到最新版本
pip install --upgrade akshare

# 或指定版本
pip install akshare==1.18.45
```

AKShare 更新频繁（每月多次），建议每周检查更新。

### 2. 避开交易高峰期

| 时段 | 建议 |
|------|------|
| 9:00-9:30 | ⚠️ 开盘准备期，不稳定 |
| 9:30-11:30 | ❌ 交易时段，避免大量请求 |
| 11:30-13:00 | ⚠️ 午间休市，服务器维护中 |
| 13:00-15:00 | ❌ 交易时段，避免大量请求 |
| 15:30-次日9:00 | ✅ 最佳数据采集时段 |

### 3. 使用缓存机制

- 缓存有效期默认4小时，适合日内分析
- 对于历史数据（不复权），可设置更长过期时间

### 4. 错误处理

```python
df = collector.get_stock_daily("000001")
if df.empty:
    # 网络失败时使用备用数据源或历史数据
    df = load_from_local_backup("000001")
```

## 测试结果

| 测试项 | 结果 | 说明 |
|--------|------|------|
| 资金流向数据 | OK | 工作正常 |
| 北向持股数据 | OK | 工作正常 |
| 缓存机制 | OK | 响应时间从秒级降到毫秒级 |
| 重试机制 | OK | 指数退避正常工作 |
| 版本检查 | OK | 自动提示更新 |

## 文件清单

1. `src/data/collectors/akshare_enhanced.py` - 增强版采集器
2. `src/data/adapter/enhanced_adapter.py` - 已更新，默认使用增强版采集器
3. `scripts/test_enhanced_akshare.py` - 测试脚本

## 后续优化建议

1. **多数据源备份**：考虑集成 Tushare、Baostock 作为备份
2. **代理池支持**：添加代理轮换功能
3. **请求队列**：实现请求队列，避免并发请求过多
4. **离线模式**：当网络不可用时，使用本地缓存数据

---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
