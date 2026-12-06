"""
DuckDB 表结构定义

所有表的 DDL 集中管理，由 DuckDBClient.ensure_database() 调用。
"""

# 个股日K线
FACT_STOCK_DAILY = """
CREATE TABLE IF NOT EXISTS fact_stock_daily (
    code        VARCHAR NOT NULL,
    date        DATE    NOT NULL,
    open        DOUBLE,
    high        DOUBLE,
    low         DOUBLE,
    close       DOUBLE,
    volume      DOUBLE,
    amount      DOUBLE,
    pct_change  DOUBLE,
    turnover    DOUBLE,
    PRIMARY KEY (code, date)
);
"""

# 指数日K线
FACT_INDEX_DAILY = """
CREATE TABLE IF NOT EXISTS fact_index_daily (
    code        VARCHAR NOT NULL,
    date        DATE    NOT NULL,
    open        DOUBLE,
    high        DOUBLE,
    low         DOUBLE,
    close       DOUBLE,
    volume      DOUBLE,
    amount      DOUBLE,
    pct_change  DOUBLE,
    PRIMARY KEY (code, date)
);
"""

# 股票维度表
DIM_STOCK = """
CREATE TABLE IF NOT EXISTS dim_stock (
    code            VARCHAR NOT NULL PRIMARY KEY,
    name            VARCHAR,
    exchange        VARCHAR,
    industry        VARCHAR,
    list_date       DATE,
    status          VARCHAR DEFAULT 'active',
    total_market_cap DOUBLE,
    circ_market_cap  DOUBLE,
    updated_at      TIMESTAMP DEFAULT current_timestamp
);
"""

# 估值快照（PE/PB）
# source 进主键：腾讯（动态PE）与百度（TTM）口径不同，若共用 (code, trade_date)
# 会互相物理覆盖，导致同一条序列里 PE 含义前后不一致。
FACT_STOCK_VALUATION = """
CREATE TABLE IF NOT EXISTS fact_stock_valuation (
    code        VARCHAR NOT NULL,
    trade_date  DATE    NOT NULL,
    pe          DOUBLE,
    pb          DOUBLE,
    source      VARCHAR NOT NULL DEFAULT 'tencent',
    PRIMARY KEY (code, trade_date, source)
);
"""

# 财务指标（季度粒度，来源 AKShare 新浪财务指标）
FACT_FINANCIAL_INDICATOR = """
CREATE TABLE IF NOT EXISTS fact_financial_indicator (
    code            VARCHAR NOT NULL,
    report_date     DATE    NOT NULL,
    roe             DOUBLE,
    roe_weighted    DOUBLE,
    net_margin      DOUBLE,
    gross_margin    DOUBLE,
    eps             DOUBLE,
    bps             DOUBLE,
    revenue_growth  DOUBLE,
    profit_growth   DOUBLE,
    debt_ratio      DOUBLE,
    current_ratio   DOUBLE,
    asset_growth    DOUBLE,
    equity_growth   DOUBLE,
    ocf_per_share   DOUBLE,
    source          VARCHAR DEFAULT 'akshare_sina',
    PRIMARY KEY (code, report_date)
);
"""

# 数据源水位线（记录各表最后成功更新日期）
SOURCE_WATERMARKS = """
CREATE TABLE IF NOT EXISTS source_watermarks (
    source_name       VARCHAR NOT NULL,
    table_name        VARCHAR NOT NULL,
    last_success_date DATE,
    updated_at        TIMESTAMP DEFAULT current_timestamp,
    PRIMARY KEY (source_name, table_name)
);
"""

# 所有表 DDL 列表
SCHEMAS = [
    DIM_STOCK,
    FACT_STOCK_DAILY,
    FACT_INDEX_DAILY,
    FACT_STOCK_VALUATION,
    FACT_FINANCIAL_INDICATOR,
    SOURCE_WATERMARKS,
]


def ensure_tables(client) -> None:
    """确保所有表存在"""
    for ddl in SCHEMAS:
        client.execute(ddl)
