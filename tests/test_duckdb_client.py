# free signals: https://194-242-56-10.sslip.io/m/gh
"""DuckDBClient 并发安全测试

深度分析里 4 个分析师跑在同一组线程上、共用一个 DuckDBClient（单连接）。
前一次实跑出现过 `'NoneType' object has no attribute 'empty'`：并发查询把
连接用坏，get_stock_info 退到被代理拦住的备用源，PE/PB 直接变成"数据不足"。
"""

from concurrent.futures import ThreadPoolExecutor

from src.data.warehouse.duckdb_client import DuckDBClient


def _count_rows(client: DuckDBClient) -> int:
    df = client.query_df("SELECT count(*) AS n FROM t")
    assert df is not None and not df.empty, "查询返回了 None 或空结果"
    return int(df["n"].iloc[0])


def test_concurrent_queries_do_not_break_connection(tmp_path):
    client = DuckDBClient(str(tmp_path / "concurrent.duckdb"))
    client.execute("CREATE TABLE t AS SELECT range AS x FROM range(0, 1000)")

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: _count_rows(client), range(160)))

    assert results == [1000] * 160
