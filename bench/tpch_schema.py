from __future__ import annotations

# Schema derived from tpch/tpch-kit/dbgen/dss.ddl

TABLE_COLUMNS = {
    "region": ["r_regionkey", "r_name", "r_comment"],
    "nation": ["n_nationkey", "n_name", "n_regionkey", "n_comment"],
    "part": [
        "p_partkey",
        "p_name",
        "p_mfgr",
        "p_brand",
        "p_type",
        "p_size",
        "p_container",
        "p_retailprice",
        "p_comment",
    ],
    "supplier": [
        "s_suppkey",
        "s_name",
        "s_address",
        "s_nationkey",
        "s_phone",
        "s_acctbal",
        "s_comment",
    ],
    "partsupp": [
        "ps_partkey",
        "ps_suppkey",
        "ps_availqty",
        "ps_supplycost",
        "ps_comment",
    ],
    "customer": [
        "c_custkey",
        "c_name",
        "c_address",
        "c_nationkey",
        "c_phone",
        "c_acctbal",
        "c_mktsegment",
        "c_comment",
    ],
    "orders": [
        "o_orderkey",
        "o_custkey",
        "o_orderstatus",
        "o_totalprice",
        "o_orderdate",
        "o_orderpriority",
        "o_clerk",
        "o_shippriority",
        "o_comment",
    ],
    "lineitem": [
        "l_orderkey",
        "l_partkey",
        "l_suppkey",
        "l_linenumber",
        "l_quantity",
        "l_extendedprice",
        "l_discount",
        "l_tax",
        "l_returnflag",
        "l_linestatus",
        "l_shipdate",
        "l_commitdate",
        "l_receiptdate",
        "l_shipinstruct",
        "l_shipmode",
        "l_comment",
    ],
}

ALL_TABLES = tuple(TABLE_COLUMNS.keys())

TABLE_FILES = {name: f"{name}.tbl" for name in ALL_TABLES}

DATE_COLUMNS = {
    "o_orderdate",
    "l_shipdate",
    "l_commitdate",
    "l_receiptdate",
}

INT_COLUMNS = {
    "r_regionkey",
    "n_nationkey",
    "n_regionkey",
    "p_partkey",
    "p_size",
    "s_suppkey",
    "s_nationkey",
    "ps_partkey",
    "ps_suppkey",
    "ps_availqty",
    "c_custkey",
    "c_nationkey",
    "o_orderkey",
    "o_custkey",
    "o_shippriority",
    "l_orderkey",
    "l_partkey",
    "l_suppkey",
    "l_linenumber",
}

FLOAT_COLUMNS = {
    "p_retailprice",
    "s_acctbal",
    "ps_supplycost",
    "c_acctbal",
    "o_totalprice",
    "l_quantity",
    "l_extendedprice",
    "l_discount",
    "l_tax",
}

# Everything else is treated as string and stripped of leading/trailing spaces.
STRING_COLUMNS = {
    col
    for cols in TABLE_COLUMNS.values()
    for col in cols
    if col not in DATE_COLUMNS and col not in INT_COLUMNS and col not in FLOAT_COLUMNS
}
