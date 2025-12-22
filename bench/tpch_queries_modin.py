from __future__ import annotations

import datetime as dt

import modin.pandas as pd

from tpch_time import add_months, add_years


def _ts(d: dt.date) -> pd.Timestamp:
    return pd.Timestamp(d)


def _revenue(df: pd.DataFrame) -> pd.Series:
    return df["l_extendedprice"] * (1 - df["l_discount"])


# Q1 pricing_summary: Pricing Summary Report Query.
# Aggregates shipped lineitems by return flag and line status (pricing, discounts, taxes).
def q1(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    lineitem = tables["lineitem"]
    cutoff = dt.date(1998, 12, 1) - dt.timedelta(days=params["delta"])
    df = lineitem[lineitem["l_shipdate"] <= _ts(cutoff)].copy()
    df["disc_price"] = df["l_extendedprice"] * (1 - df["l_discount"])
    df["charge"] = df["disc_price"] * (1 + df["l_tax"])
    out = (
        df.groupby(["l_returnflag", "l_linestatus"], as_index=False)
        .agg(
            sum_qty=("l_quantity", "sum"),
            sum_base_price=("l_extendedprice", "sum"),
            sum_disc_price=("disc_price", "sum"),
            sum_charge=("charge", "sum"),
            avg_qty=("l_quantity", "mean"),
            avg_price=("l_extendedprice", "mean"),
            avg_disc=("l_discount", "mean"),
            count_order=("l_quantity", "count"),
        )
        .sort_values(["l_returnflag", "l_linestatus"], ascending=[True, True])
    )
    return out


# Q2 min_cost_supplier: Minimum Cost Supplier Query.
# Finds the cheapest supplier for parts of a given type/size in a specific region.
def q2(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    part = tables["part"]
    supplier = tables["supplier"]
    partsupp = tables["partsupp"]
    nation = tables["nation"]
    region = tables["region"]

    size = params["size"]
    p_type = params["type"]
    r_name = params["region"]

    part_f = part[(part["p_size"] == size) & (part["p_type"].str.endswith(p_type))]
    region_f = region[region["r_name"] == r_name][["r_regionkey"]]
    nation_r = nation.merge(region_f, left_on="n_regionkey", right_on="r_regionkey")
    supp_n = supplier.merge(nation_r, left_on="s_nationkey", right_on="n_nationkey")
    ps_join = partsupp.merge(supp_n, left_on="ps_suppkey", right_on="s_suppkey")

    min_cost = (
        ps_join.groupby("ps_partkey", as_index=False)["ps_supplycost"]
        .min()
        .rename(columns={"ps_supplycost": "min_supplycost"})
    )

    joined = part_f.merge(ps_join, left_on="p_partkey", right_on="ps_partkey")
    joined = joined.merge(min_cost, on="ps_partkey")
    filtered = joined[joined["ps_supplycost"] == joined["min_supplycost"]]

    out = filtered[
        [
            "s_acctbal",
            "s_name",
            "n_name",
            "p_partkey",
            "p_mfgr",
            "s_address",
            "s_phone",
            "s_comment",
        ]
    ].sort_values(
        ["s_acctbal", "n_name", "s_name", "p_partkey"],
        ascending=[False, True, True, True],
    )
    return out.head(100)


# Q3 shipping_priority: Shipping Priority Query.
# Ranks orders for a market segment by potential revenue to prioritize shipping.
def q3(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    customer = tables["customer"]
    orders = tables["orders"]
    lineitem = tables["lineitem"]

    segment = params["segment"]
    d = _ts(params["date"])

    c = customer[customer["c_mktsegment"] == segment][["c_custkey"]]
    o = orders[orders["o_orderdate"] < d][
        ["o_orderkey", "o_custkey", "o_orderdate", "o_shippriority"]
    ]
    l = lineitem[lineitem["l_shipdate"] > d][
        ["l_orderkey", "l_extendedprice", "l_discount"]
    ]

    co = c.merge(o, left_on="c_custkey", right_on="o_custkey", how="inner")
    col = co.merge(l, left_on="o_orderkey", right_on="l_orderkey", how="inner")
    col["revenue"] = col["l_extendedprice"] * (1 - col["l_discount"])

    out = (
        col.groupby(["l_orderkey", "o_orderdate", "o_shippriority"], as_index=False)[
            "revenue"
        ]
        .sum()
        .sort_values(["revenue", "o_orderdate"], ascending=[False, True])
    )
    return out.head(10)


# Q4 order_priority: Order Priority Checking Query.
# Counts orders by priority in a quarter that had at least one late lineitem.
def q4(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    orders = tables["orders"]
    lineitem = tables["lineitem"]

    d0 = params["date"]
    d1 = add_months(d0, 3)
    orders_f = orders[(orders["o_orderdate"] >= _ts(d0)) & (orders["o_orderdate"] < _ts(d1))]

    late_keys = lineitem.loc[
        lineitem["l_commitdate"] < lineitem["l_receiptdate"], "l_orderkey"
    ].unique()
    orders_f = orders_f[orders_f["o_orderkey"].isin(late_keys)]

    out = (
        orders_f.groupby("o_orderpriority", as_index=False)
        .agg(order_count=("o_orderkey", "count"))
        .sort_values("o_orderpriority")
    )
    return out


# Q5 local_supplier_volume: Local Supplier Volume Query.
# Sums revenue by nation for orders in a region/year where customer and supplier share a nation.
def q5(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    customer = tables["customer"]
    orders = tables["orders"]
    lineitem = tables["lineitem"]
    supplier = tables["supplier"]
    nation = tables["nation"]
    region = tables["region"]

    region_name = params["region"]
    d0 = params["date"]
    d1 = add_years(d0, 1)

    region_f = region[region["r_name"] == region_name][["r_regionkey"]]
    nation_r = nation.merge(region_f, left_on="n_regionkey", right_on="r_regionkey")[
        ["n_nationkey", "n_name"]
    ]
    supp_n = supplier.merge(nation_r, left_on="s_nationkey", right_on="n_nationkey")[
        ["s_suppkey", "s_nationkey", "n_name"]
    ]

    line = lineitem[["l_orderkey", "l_suppkey", "l_extendedprice", "l_discount"]]
    line = line.merge(supp_n, left_on="l_suppkey", right_on="s_suppkey")

    ord_f = orders[(orders["o_orderdate"] >= _ts(d0)) & (orders["o_orderdate"] < _ts(d1))][
        ["o_orderkey", "o_custkey"]
    ]
    line = line.merge(ord_f, left_on="l_orderkey", right_on="o_orderkey")

    cust = customer[["c_custkey", "c_nationkey"]]
    line = line.merge(cust, left_on="o_custkey", right_on="c_custkey")
    line = line[line["c_nationkey"] == line["s_nationkey"]]

    line["revenue"] = line["l_extendedprice"] * (1 - line["l_discount"])
    out = (
        line.groupby("n_name", as_index=False)["revenue"]
        .sum()
        .sort_values("revenue", ascending=False)
    )
    return out


# Q6 forecasting_revenue: Forecasting Revenue Change Query.
# Estimates revenue from discounted lineitems in a year under discount/quantity constraints.
def q6(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    lineitem = tables["lineitem"]

    d0 = params["date"]
    d1 = add_years(d0, 1)
    discount = params["discount"]
    qty = params["quantity"]

    m = (
        (lineitem["l_shipdate"] >= _ts(d0))
        & (lineitem["l_shipdate"] < _ts(d1))
        & (lineitem["l_discount"] >= discount - 0.01)
        & (lineitem["l_discount"] <= discount + 0.01)
        & (lineitem["l_quantity"] < qty)
    )
    revenue = (lineitem.loc[m, "l_extendedprice"] * lineitem.loc[m, "l_discount"]).sum()
    return pd.DataFrame({"revenue": [revenue]})


# Q7 volume_shipping: Volume Shipping Query.
# Reports yearly shipping revenue between two given nations (supplier ↔ customer).
def q7(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    supplier = tables["supplier"]
    lineitem = tables["lineitem"]
    orders = tables["orders"]
    customer = tables["customer"]
    nation = tables["nation"]

    n1 = params["nation1"]
    n2 = params["nation2"]

    n_supp = nation[["n_nationkey", "n_name"]].rename(columns={"n_name": "supp_nation"})
    n_cust = nation[["n_nationkey", "n_name"]].rename(columns={"n_name": "cust_nation"})

    supp = supplier.merge(n_supp, left_on="s_nationkey", right_on="n_nationkey")[
        ["s_suppkey", "supp_nation"]
    ]
    cust = customer.merge(n_cust, left_on="c_nationkey", right_on="n_nationkey")[
        ["c_custkey", "cust_nation"]
    ]

    d0 = _ts(dt.date(1995, 1, 1))
    d1 = _ts(dt.date(1996, 12, 31))
    line = lineitem[
        (lineitem["l_shipdate"] >= d0) & (lineitem["l_shipdate"] <= d1)
    ][["l_orderkey", "l_suppkey", "l_extendedprice", "l_discount", "l_shipdate"]]

    line = line.merge(supp, left_on="l_suppkey", right_on="s_suppkey")
    line = line.merge(orders[["o_orderkey", "o_custkey"]], left_on="l_orderkey", right_on="o_orderkey")
    line = line.merge(cust, left_on="o_custkey", right_on="c_custkey")

    m = ((line["supp_nation"] == n1) & (line["cust_nation"] == n2)) | (
        (line["supp_nation"] == n2) & (line["cust_nation"] == n1)
    )
    line = line[m]

    line["l_year"] = line["l_shipdate"].dt.year
    line["volume"] = line["l_extendedprice"] * (1 - line["l_discount"])

    out = (
        line.groupby(["supp_nation", "cust_nation", "l_year"], as_index=False)["volume"]
        .sum()
        .rename(columns={"volume": "revenue"})
        .sort_values(["supp_nation", "cust_nation", "l_year"])
    )
    return out


# Q8 national_market_share: National Market Share Query.
# Computes a nation's market share in a region for a part type over time (by year).
def q8(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    part = tables["part"]
    supplier = tables["supplier"]
    lineitem = tables["lineitem"]
    orders = tables["orders"]
    customer = tables["customer"]
    nation = tables["nation"]
    region = tables["region"]

    nation_name = params["nation"]
    region_name = params["region"]
    p_type = params["type"]

    region_f = region[region["r_name"] == region_name][["r_regionkey"]]
    n1 = nation.merge(region_f, left_on="n_regionkey", right_on="r_regionkey")[
        ["n_nationkey", "n_name"]
    ].rename(columns={"n_name": "cust_nation"})
    n2 = nation[["n_nationkey", "n_name"]].rename(columns={"n_name": "supp_nation"})

    cust = customer.merge(n1, left_on="c_nationkey", right_on="n_nationkey")[
        ["c_custkey", "cust_nation"]
    ]
    supp = supplier.merge(n2, left_on="s_nationkey", right_on="n_nationkey")[
        ["s_suppkey", "supp_nation"]
    ]

    part_f = part[part["p_type"] == p_type][["p_partkey"]]

    d0 = _ts(dt.date(1995, 1, 1))
    d1 = _ts(dt.date(1996, 12, 31))
    ord_f = orders[(orders["o_orderdate"] >= d0) & (orders["o_orderdate"] <= d1)][
        ["o_orderkey", "o_custkey", "o_orderdate"]
    ]

    line = lineitem[["l_orderkey", "l_partkey", "l_suppkey", "l_extendedprice", "l_discount"]]
    line = line.merge(part_f, left_on="l_partkey", right_on="p_partkey")
    line = line.merge(ord_f, left_on="l_orderkey", right_on="o_orderkey")
    line = line.merge(cust, left_on="o_custkey", right_on="c_custkey")
    line = line.merge(supp, left_on="l_suppkey", right_on="s_suppkey")

    line["o_year"] = line["o_orderdate"].dt.year
    line["volume"] = line["l_extendedprice"] * (1 - line["l_discount"])
    line["num"] = line["volume"].where(line["supp_nation"] == nation_name, 0.0)

    out = (
        line.groupby("o_year", as_index=False)
        .agg(num=("num", "sum"), denom=("volume", "sum"))
        .assign(mkt_share=lambda df: df["num"] / df["denom"])
        .sort_values("o_year")
    )
    return out[["o_year", "mkt_share"]]


# Q9 product_type_profit: Product Type Profit Measure Query.
# Measures profit by nation and year for parts matching a color filter.
def q9(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    part = tables["part"]
    supplier = tables["supplier"]
    lineitem = tables["lineitem"]
    partsupp = tables["partsupp"]
    orders = tables["orders"]
    nation = tables["nation"]

    color = params["color"]
    part_f = part[part["p_name"].str.contains(color, regex=False)][["p_partkey"]]

    line = lineitem[[
        "l_orderkey",
        "l_partkey",
        "l_suppkey",
        "l_extendedprice",
        "l_discount",
        "l_quantity",
    ]]
    line = line.merge(partsupp[["ps_partkey", "ps_suppkey", "ps_supplycost"]],
                      left_on=["l_partkey", "l_suppkey"],
                      right_on=["ps_partkey", "ps_suppkey"])
    line = line.merge(part_f, left_on="l_partkey", right_on="p_partkey")
    line = line.merge(orders[["o_orderkey", "o_orderdate"]], left_on="l_orderkey", right_on="o_orderkey")
    line = line.merge(supplier[["s_suppkey", "s_nationkey"]], left_on="l_suppkey", right_on="s_suppkey")
    line = line.merge(nation[["n_nationkey", "n_name"]], left_on="s_nationkey", right_on="n_nationkey")

    line["o_year"] = line["o_orderdate"].dt.year
    line["amount"] = (
        line["l_extendedprice"] * (1 - line["l_discount"]) - line["ps_supplycost"] * line["l_quantity"]
    )

    out = (
        line.groupby(["n_name", "o_year"], as_index=False)["amount"]
        .sum()
        .rename(columns={"n_name": "nation", "amount": "sum_profit"})
        .sort_values(["nation", "o_year"], ascending=[True, False])
    )
    return out


# Q10 returned_item_reporting: Returned Item Reporting Query.
# Finds top customers by revenue for returned items within a quarter.
def q10(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    customer = tables["customer"]
    orders = tables["orders"]
    lineitem = tables["lineitem"]
    nation = tables["nation"]

    d0 = params["date"]
    d1 = add_months(d0, 3)

    ord_f = orders[(orders["o_orderdate"] >= _ts(d0)) & (orders["o_orderdate"] < _ts(d1))][
        ["o_orderkey", "o_custkey"]
    ]
    line = lineitem[lineitem["l_returnflag"] == "R"][
        ["l_orderkey", "l_extendedprice", "l_discount"]
    ]

    line = line.merge(ord_f, left_on="l_orderkey", right_on="o_orderkey")
    line = line.merge(customer, left_on="o_custkey", right_on="c_custkey")
    line = line.merge(nation, left_on="c_nationkey", right_on="n_nationkey")

    line["revenue"] = line["l_extendedprice"] * (1 - line["l_discount"])

    out = (
        line.groupby(
            [
                "c_custkey",
                "c_name",
                "c_acctbal",
                "c_phone",
                "n_name",
                "c_address",
                "c_comment",
            ],
            as_index=False,
        )["revenue"]
        .sum()
        .sort_values("revenue", ascending=False)
    )
    return out.head(20)


# Q11 important_stock: Important Stock Identification Query.
# Identifies parts with high inventory value for suppliers in a given nation.
def q11(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    partsupp = tables["partsupp"]
    supplier = tables["supplier"]
    nation = tables["nation"]

    nation_name = params["nation"]
    fraction = params["fraction"]

    ps = partsupp.merge(supplier, left_on="ps_suppkey", right_on="s_suppkey")
    ps = ps.merge(nation, left_on="s_nationkey", right_on="n_nationkey")
    ps = ps[ps["n_name"] == nation_name]

    ps["value"] = ps["ps_supplycost"] * ps["ps_availqty"]
    total = ps["value"].sum() * fraction

    out = (
        ps.groupby("ps_partkey", as_index=False)["value"]
        .sum()
        .loc[lambda df: df["value"] > total]
        .sort_values("value", ascending=False)
    )
    return out


# Q12 shipping_modes_priority: Shipping Modes and Order Priority Query.
# Counts orders by shipmode and priority (high/low) within a date range.
def q12(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    orders = tables["orders"]
    lineitem = tables["lineitem"]

    shipmode1 = params["shipmode1"]
    shipmode2 = params["shipmode2"]
    d0 = params["date"]
    d1 = add_years(d0, 1)

    line = lineitem[
        lineitem["l_shipmode"].isin([shipmode1, shipmode2])
        & (lineitem["l_commitdate"] < lineitem["l_receiptdate"])
        & (lineitem["l_shipdate"] < lineitem["l_commitdate"])
        & (lineitem["l_receiptdate"] >= _ts(d0))
        & (lineitem["l_receiptdate"] < _ts(d1))
    ][["l_orderkey", "l_shipmode"]]

    line = line.merge(orders[["o_orderkey", "o_orderpriority"]], left_on="l_orderkey", right_on="o_orderkey")
    high = line["o_orderpriority"].isin(["1-URGENT", "2-HIGH"])
    line["high"] = high.astype("int64")
    line["low"] = (~high).astype("int64")

    out = (
        line.groupby("l_shipmode", as_index=False)
        .agg(high_line_count=("high", "sum"), low_line_count=("low", "sum"))
        .sort_values("l_shipmode")
    )
    return out


# Q13 customer_distribution: Customer Distribution Query.
# Distribution of customers by order count, excluding orders with specific comment patterns.
def q13(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    customer = tables["customer"]
    orders = tables["orders"]

    pattern = f"{params['word1']}.*{params['word2']}"
    orders_f = orders[~orders["o_comment"].str.contains(pattern, regex=True, na=False)][
        ["o_orderkey", "o_custkey"]
    ]

    co = customer[["c_custkey"]].merge(
        orders_f, left_on="c_custkey", right_on="o_custkey", how="left"
    )
    counts = (
        co.groupby("c_custkey", as_index=False)["o_orderkey"]
        .count()
        .rename(columns={"o_orderkey": "c_count"})
    )

    out = (
        counts.groupby("c_count", as_index=False)
        .size()
        .rename(columns={"size": "custdist"})
        .sort_values(["custdist", "c_count"], ascending=[False, False])
    )
    return out


# Q14 promotion_effect: Promotion Effect Query.
# Computes the percent of revenue from promotional parts in a given month.
def q14(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    lineitem = tables["lineitem"]
    part = tables["part"]

    d0 = params["date"]
    d1 = add_months(d0, 1)

    line = lineitem[(lineitem["l_shipdate"] >= _ts(d0)) & (lineitem["l_shipdate"] < _ts(d1))][
        ["l_partkey", "l_extendedprice", "l_discount"]
    ]
    line = line.merge(part[["p_partkey", "p_type"]], left_on="l_partkey", right_on="p_partkey")

    line["revenue"] = line["l_extendedprice"] * (1 - line["l_discount"])
    promo = line["p_type"].str.startswith("PROMO")
    promo_sum = line.loc[promo, "revenue"].sum()
    total = line["revenue"].sum()
    promo_revenue = 100.0 * promo_sum / total if total != 0 else 0.0

    return pd.DataFrame({"promo_revenue": [promo_revenue]})


# Q15 top_supplier: Top Supplier Query.
# Finds the supplier with the highest total revenue in a quarter.
def q15(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    lineitem = tables["lineitem"]
    supplier = tables["supplier"]

    d0 = params["date"]
    d1 = add_months(d0, 3)

    line = lineitem[(lineitem["l_shipdate"] >= _ts(d0)) & (lineitem["l_shipdate"] < _ts(d1))][
        ["l_suppkey", "l_extendedprice", "l_discount"]
    ]
    line["revenue"] = line["l_extendedprice"] * (1 - line["l_discount"])

    revenue = (
        line.groupby("l_suppkey", as_index=False)["revenue"]
        .sum()
        .rename(columns={"l_suppkey": "supplier_no", "revenue": "total_revenue"})
    )
    max_rev = revenue["total_revenue"].max()
    revenue = revenue[revenue["total_revenue"] == max_rev]

    out = (
        supplier.merge(revenue, left_on="s_suppkey", right_on="supplier_no")
        .loc[:, ["s_suppkey", "s_name", "s_address", "s_phone", "total_revenue"]]
        .sort_values("s_suppkey")
    )
    return out


# Q16 parts_supplier: Parts/Supplier Relationship Query.
# Counts suppliers for parts meeting brand/type/size criteria, excluding suppliers with complaints.
def q16(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    partsupp = tables["partsupp"]
    part = tables["part"]
    supplier = tables["supplier"]

    brand = params["brand"]
    p_type = params["type"]
    sizes = params["sizes"]

    bad_supp = supplier[
        supplier["s_comment"].str.contains("Customer.*Complaints", regex=True, na=False)
    ]["s_suppkey"].unique()

    ps = partsupp[~partsupp["ps_suppkey"].isin(bad_supp)]
    part_f = part[
        (part["p_brand"] != brand)
        & (~part["p_type"].str.startswith(p_type))
        & (part["p_size"].isin(sizes))
    ][["p_partkey", "p_brand", "p_type", "p_size"]]

    joined = ps.merge(part_f, left_on="ps_partkey", right_on="p_partkey")

    out = (
        joined.groupby(["p_brand", "p_type", "p_size"], as_index=False)["ps_suppkey"]
        .nunique()
        .rename(columns={"ps_suppkey": "supplier_cnt"})
        .sort_values(["supplier_cnt", "p_brand", "p_type", "p_size"], ascending=[False, True, True, True])
    )
    return out


# Q17 small_quantity_order: Small-Quantity-Order Revenue Query.
# Computes avg yearly revenue for a brand/container from lineitems below a small-quantity threshold.
def q17(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    lineitem = tables["lineitem"]
    part = tables["part"]

    brand = params["brand"]
    container = params["container"]

    part_f = part[(part["p_brand"] == brand) & (part["p_container"] == container)][
        ["p_partkey"]
    ]
    line = lineitem[["l_partkey", "l_quantity", "l_extendedprice"]].merge(
        part_f, left_on="l_partkey", right_on="p_partkey"
    )

    avg_qty = (
        line.groupby("l_partkey", as_index=False)["l_quantity"]
        .mean()
        .rename(columns={"l_quantity": "avg_qty"})
    )
    line = line.merge(avg_qty, on="l_partkey")
    line = line[line["l_quantity"] < 0.2 * line["avg_qty"]]

    avg_yearly = line["l_extendedprice"].sum() / 7.0
    return pd.DataFrame({"avg_yearly": [avg_yearly]})


# Q18 large_volume_customer: Large Volume Customer Query.
# Lists customers with large total-quantity orders and reports their order totals.
def q18(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    customer = tables["customer"]
    orders = tables["orders"]
    lineitem = tables["lineitem"]

    qty = params["quantity"]

    order_qty = (
        lineitem.groupby("l_orderkey", as_index=False)["l_quantity"]
        .sum()
        .rename(columns={"l_quantity": "sum_qty"})
    )
    big_orders = order_qty[order_qty["sum_qty"] > qty]["l_orderkey"]

    ord_f = orders[orders["o_orderkey"].isin(big_orders)][
        ["o_orderkey", "o_custkey", "o_orderdate", "o_totalprice"]
    ]
    cust = customer[["c_custkey", "c_name"]]
    line = lineitem[lineitem["l_orderkey"].isin(big_orders)][["l_orderkey", "l_quantity"]]

    joined = ord_f.merge(cust, left_on="o_custkey", right_on="c_custkey").merge(
        line, left_on="o_orderkey", right_on="l_orderkey"
    )

    out = (
        joined.groupby(
            ["c_name", "c_custkey", "o_orderkey", "o_orderdate", "o_totalprice"],
            as_index=False,
        )["l_quantity"]
        .sum()
        .rename(columns={"l_quantity": "sum_l_quantity"})
        .sort_values(["o_totalprice", "o_orderdate"], ascending=[False, True])
    )
    return out.head(100)


# Q19 discounted_revenue: Discounted Revenue Query.
# Sums revenue for selected products under shipping constraints and quantity bands.
def q19(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    lineitem = tables["lineitem"]
    part = tables["part"]

    brand1 = params["brand1"]
    brand2 = params["brand2"]
    brand3 = params["brand3"]
    qty1 = params["qty1"]
    qty2 = params["qty2"]
    qty3 = params["qty3"]

    df = lineitem.merge(part, left_on="l_partkey", right_on="p_partkey")

    cond1 = (
        (df["p_brand"] == brand1)
        & (df["p_container"].isin(["SM CASE", "SM BOX", "SM PACK", "SM PKG"]))
        & (df["l_quantity"].between(qty1, qty1 + 10))
        & (df["p_size"].between(1, 5))
        & (df["l_shipmode"].isin(["AIR", "AIR REG"]))
        & (df["l_shipinstruct"] == "DELIVER IN PERSON")
    )
    cond2 = (
        (df["p_brand"] == brand2)
        & (df["p_container"].isin(["MED BAG", "MED BOX", "MED PKG", "MED PACK"]))
        & (df["l_quantity"].between(qty2, qty2 + 10))
        & (df["p_size"].between(1, 10))
        & (df["l_shipmode"].isin(["AIR", "AIR REG"]))
        & (df["l_shipinstruct"] == "DELIVER IN PERSON")
    )
    cond3 = (
        (df["p_brand"] == brand3)
        & (df["p_container"].isin(["LG CASE", "LG BOX", "LG PACK", "LG PKG"]))
        & (df["l_quantity"].between(qty3, qty3 + 10))
        & (df["p_size"].between(1, 15))
        & (df["l_shipmode"].isin(["AIR", "AIR REG"]))
        & (df["l_shipinstruct"] == "DELIVER IN PERSON")
    )

    df = df[cond1 | cond2 | cond3]
    revenue = (df["l_extendedprice"] * (1 - df["l_discount"])).sum()
    return pd.DataFrame({"revenue": [revenue]})


# Q20 potential_promotion: Potential Part Promotion Query.
# Identifies suppliers in a nation who can meet projected demand for parts with a given name prefix.
def q20(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    supplier = tables["supplier"]
    nation = tables["nation"]
    part = tables["part"]
    lineitem = tables["lineitem"]
    partsupp = tables["partsupp"]

    color = params["color"]
    d0 = params["date"]
    d1 = add_years(d0, 1)
    nation_name = params["nation"]

    part_f = part[part["p_name"].str.startswith(color)][["p_partkey"]]

    shipped = lineitem[
        (lineitem["l_shipdate"] >= _ts(d0)) & (lineitem["l_shipdate"] < _ts(d1))
    ][["l_partkey", "l_suppkey", "l_quantity"]]
    shipped = (
        shipped.groupby(["l_partkey", "l_suppkey"], as_index=False)["l_quantity"]
        .sum()
        .rename(columns={"l_quantity": "sum_qty"})
    )

    ps = partsupp.merge(part_f, left_on="ps_partkey", right_on="p_partkey")
    ps = ps.merge(
        shipped,
        left_on=["ps_partkey", "ps_suppkey"],
        right_on=["l_partkey", "l_suppkey"],
    )
    ps = ps[ps["ps_availqty"] > 0.5 * ps["sum_qty"]]

    supp_keys = ps["ps_suppkey"].unique()
    supp = supplier[supplier["s_suppkey"].isin(supp_keys)]
    nation_f = nation[nation["n_name"] == nation_name][["n_nationkey"]]
    supp = supp.merge(nation_f, left_on="s_nationkey", right_on="n_nationkey")

    out = supp[["s_name", "s_address"]].drop_duplicates().sort_values("s_name")
    return out


# Q21 suppliers_waiting: Suppliers Who Kept Orders Waiting Query.
# Finds suppliers with late shipments on orders where the customer is waiting (solely responsible).
def q21(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    supplier = tables["supplier"]
    lineitem = tables["lineitem"]
    orders = tables["orders"]
    nation = tables["nation"]

    nation_name = params["nation"]

    orders_f = orders[orders["o_orderstatus"] == "F"][["o_orderkey"]]
    line = lineitem.merge(orders_f, left_on="l_orderkey", right_on="o_orderkey")

    late = line[line["l_receiptdate"] > line["l_commitdate"]]
    supp_count = (
        line.groupby("l_orderkey", as_index=False)["l_suppkey"]
        .nunique()
        .rename(columns={"l_suppkey": "supp_count"})
    )
    late_supp_count = (
        late.groupby("l_orderkey", as_index=False)["l_suppkey"]
        .nunique()
        .rename(columns={"l_suppkey": "late_supp_count"})
    )

    late = late.merge(supp_count, on="l_orderkey").merge(late_supp_count, on="l_orderkey")
    late = late[(late["supp_count"] > 1) & (late["late_supp_count"] == 1)]

    nation_f = nation[nation["n_name"] == nation_name][["n_nationkey"]]
    supp = supplier.merge(nation_f, left_on="s_nationkey", right_on="n_nationkey")
    late = late.merge(supp[["s_suppkey", "s_name"]], left_on="l_suppkey", right_on="s_suppkey")

    out = (
        late.groupby("s_name", as_index=False)
        .size()
        .rename(columns={"size": "numwait"})
        .sort_values(["numwait", "s_name"], ascending=[False, True])
    )
    return out.head(100)


# Q22 global_sales_opportunity: Global Sales Opportunity Query.
# Summarizes potential customers by country code with above-average balance and no orders.
def q22(tables: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    customer = tables["customer"]
    orders = tables["orders"]

    codes = params["codes"]

    cust = customer.copy()
    cust["cntrycode"] = cust["c_phone"].str.slice(0, 2)
    cust_f = cust[cust["cntrycode"].isin(codes)]

    avg_acctbal = cust_f[cust_f["c_acctbal"] > 0.0]["c_acctbal"].mean()
    cust_f = cust_f[cust_f["c_acctbal"] > avg_acctbal]

    order_cust = orders["o_custkey"].unique()
    cust_f = cust_f[~cust_f["c_custkey"].isin(order_cust)]

    out = (
        cust_f.groupby("cntrycode", as_index=False)
        .agg(numcust=("c_custkey", "count"), totacctbal=("c_acctbal", "sum"))
        .sort_values("cntrycode")
    )
    return out


QUERIES = {
    1: q1,
    2: q2,
    3: q3,
    4: q4,
    5: q5,
    6: q6,
    7: q7,
    8: q8,
    9: q9,
    10: q10,
    11: q11,
    12: q12,
    13: q13,
    14: q14,
    15: q15,
    16: q16,
    17: q17,
    18: q18,
    19: q19,
    20: q20,
    21: q21,
    22: q22,
}
