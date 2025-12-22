from __future__ import annotations

import datetime as dt

import polars as pl

from tpch_time import add_months, add_years


def _revenue_expr() -> pl.Expr:
    return pl.col("l_extendedprice") * (1 - pl.col("l_discount"))


# Q1 pricing_summary: Pricing Summary Report Query.
# Aggregates shipped lineitems by return flag and line status (pricing, discounts, taxes).
def q1(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    lineitem = tables["lineitem"]
    cutoff = dt.date(1998, 12, 1) - dt.timedelta(days=params["delta"])

    revenue = _revenue_expr()
    charge = revenue * (1 + pl.col("l_tax"))

    return (
        lineitem.filter(pl.col("l_shipdate") <= cutoff)
        .group_by(["l_returnflag", "l_linestatus"])
        .agg(
            pl.col("l_quantity").sum().alias("sum_qty"),
            pl.col("l_extendedprice").sum().alias("sum_base_price"),
            revenue.sum().alias("sum_disc_price"),
            charge.sum().alias("sum_charge"),
            pl.col("l_quantity").mean().alias("avg_qty"),
            pl.col("l_extendedprice").mean().alias("avg_price"),
            pl.col("l_discount").mean().alias("avg_disc"),
            pl.len().alias("count_order"),
        )
        .sort(["l_returnflag", "l_linestatus"])
    )


# Q2 min_cost_supplier: Minimum Cost Supplier Query.
# Finds the cheapest supplier for parts of a given type/size in a specific region.
def q2(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    part = tables["part"]
    supplier = tables["supplier"]
    partsupp = tables["partsupp"]
    nation = tables["nation"]
    region = tables["region"]

    size = params["size"]
    p_type = params["type"]
    r_name = params["region"]

    part_f = part.filter(
        (pl.col("p_size") == size) & pl.col("p_type").str.ends_with(p_type)
    ).select(["p_partkey", "p_mfgr"])

    region_f = region.filter(pl.col("r_name") == r_name).select(["r_regionkey"])
    nation_r = nation.join(region_f, left_on="n_regionkey", right_on="r_regionkey").select(
        ["n_nationkey", "n_name"]
    )
    supp = supplier.join(nation_r, left_on="s_nationkey", right_on="n_nationkey").select(
        [
            "s_suppkey",
            "s_acctbal",
            "s_name",
            "s_address",
            "s_phone",
            "s_comment",
            "n_name",
        ]
    )

    ps = partsupp.select(["ps_partkey", "ps_suppkey", "ps_supplycost"])
    ps_join = ps.join(supp, left_on="ps_suppkey", right_on="s_suppkey")

    min_cost = (
        ps_join.group_by("ps_partkey")
        .agg(pl.col("ps_supplycost").min().alias("min_supplycost"))
        .rename({"ps_partkey": "p_partkey"})
    )

    joined = part_f.join(ps_join, left_on="p_partkey", right_on="ps_partkey")
    filtered = joined.join(min_cost, on="p_partkey").filter(
        pl.col("ps_supplycost") == pl.col("min_supplycost")
    )

    return (
        filtered.select(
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
        )
        .sort(["s_acctbal", "n_name", "s_name", "p_partkey"], descending=[True, False, False, False])
        .head(100)
    )


# Q3 shipping_priority: Shipping Priority Query.
# Ranks orders for a market segment by potential revenue to prioritize shipping.
def q3(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    customer = tables["customer"]
    orders = tables["orders"]
    lineitem = tables["lineitem"]

    segment = params["segment"]
    d = params["date"]

    revenue = _revenue_expr().alias("revenue")

    return (
        customer.filter(pl.col("c_mktsegment") == segment)
        .join(orders.filter(pl.col("o_orderdate") < d), left_on="c_custkey", right_on="o_custkey")
        .join(lineitem.filter(pl.col("l_shipdate") > d), left_on="o_orderkey", right_on="l_orderkey")
        .with_columns([revenue, pl.col("o_orderkey").alias("l_orderkey")])
        .group_by(["l_orderkey", "o_orderdate", "o_shippriority"])
        .agg(pl.col("revenue").sum().alias("revenue"))
        .sort(["revenue", "o_orderdate"], descending=[True, False])
        .head(10)
    )


# Q4 order_priority: Order Priority Checking Query.
# Counts orders by priority in a quarter that had at least one late lineitem.
def q4(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    orders = tables["orders"]
    lineitem = tables["lineitem"]

    d0 = params["date"]
    d1 = add_months(d0, 3)

    orders_f = orders.filter((pl.col("o_orderdate") >= d0) & (pl.col("o_orderdate") < d1))
    late = (
        lineitem.filter(pl.col("l_commitdate") < pl.col("l_receiptdate"))
        .select("l_orderkey")
        .unique()
    )

    return (
        orders_f.join(late, left_on="o_orderkey", right_on="l_orderkey", how="semi")
        .group_by("o_orderpriority")
        .agg(pl.len().alias("order_count"))
        .sort("o_orderpriority")
    )


# Q5 local_supplier_volume: Local Supplier Volume Query.
# Sums revenue by nation for orders in a region/year where customer and supplier share a nation.
def q5(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    customer = tables["customer"]
    orders = tables["orders"]
    lineitem = tables["lineitem"]
    supplier = tables["supplier"]
    nation = tables["nation"]
    region = tables["region"]

    region_name = params["region"]
    d0 = params["date"]
    d1 = add_years(d0, 1)

    region_f = region.filter(pl.col("r_name") == region_name).select("r_regionkey")
    nation_r = nation.join(region_f, left_on="n_regionkey", right_on="r_regionkey").select(
        ["n_nationkey", "n_name"]
    )
    supp = supplier.join(nation_r, left_on="s_nationkey", right_on="n_nationkey").select(
        ["s_suppkey", "s_nationkey", "n_name"]
    )

    line = lineitem.select(["l_orderkey", "l_suppkey", "l_extendedprice", "l_discount"])
    line = line.join(supp, left_on="l_suppkey", right_on="s_suppkey")

    ord_f = orders.filter((pl.col("o_orderdate") >= d0) & (pl.col("o_orderdate") < d1)).select(
        ["o_orderkey", "o_custkey"]
    )
    line = line.join(ord_f, left_on="l_orderkey", right_on="o_orderkey")
    line = line.join(customer.select(["c_custkey", "c_nationkey"]), left_on="o_custkey", right_on="c_custkey")
    line = line.filter(pl.col("c_nationkey") == pl.col("s_nationkey"))

    return (
        line.with_columns(_revenue_expr().alias("revenue"))
        .group_by("n_name")
        .agg(pl.col("revenue").sum().alias("revenue"))
        .sort("revenue", descending=True)
    )


# Q6 forecasting_revenue: Forecasting Revenue Change Query.
# Estimates revenue from discounted lineitems in a year under discount/quantity constraints.
def q6(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    lineitem = tables["lineitem"]

    d0 = params["date"]
    d1 = add_years(d0, 1)
    discount = params["discount"]
    qty = params["quantity"]

    return (
        lineitem.filter(
            (pl.col("l_shipdate") >= d0)
            & (pl.col("l_shipdate") < d1)
            & (pl.col("l_discount") >= discount - 0.01)
            & (pl.col("l_discount") <= discount + 0.01)
            & (pl.col("l_quantity") < qty)
        )
        .select((pl.col("l_extendedprice") * pl.col("l_discount")).sum().alias("revenue"))
    )


# Q7 volume_shipping: Volume Shipping Query.
# Reports yearly shipping revenue between two given nations (supplier ↔ customer).
def q7(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    supplier = tables["supplier"]
    lineitem = tables["lineitem"]
    orders = tables["orders"]
    customer = tables["customer"]
    nation = tables["nation"]

    n1 = params["nation1"]
    n2 = params["nation2"]

    n_supp = nation.select(
        [pl.col("n_nationkey").alias("supp_nationkey"), pl.col("n_name").alias("supp_nation")]
    )
    n_cust = nation.select(
        [pl.col("n_nationkey").alias("cust_nationkey"), pl.col("n_name").alias("cust_nation")]
    )

    supp = supplier.join(n_supp, left_on="s_nationkey", right_on="supp_nationkey").select(
        ["s_suppkey", "supp_nation"]
    )
    cust = customer.join(n_cust, left_on="c_nationkey", right_on="cust_nationkey").select(
        ["c_custkey", "cust_nation"]
    )

    d0 = dt.date(1995, 1, 1)
    d1 = dt.date(1996, 12, 31)
    line = lineitem.filter((pl.col("l_shipdate") >= d0) & (pl.col("l_shipdate") <= d1)).select(
        ["l_orderkey", "l_suppkey", "l_extendedprice", "l_discount", "l_shipdate"]
    )

    line = line.join(supp, left_on="l_suppkey", right_on="s_suppkey")
    line = line.join(orders.select(["o_orderkey", "o_custkey"]), left_on="l_orderkey", right_on="o_orderkey")
    line = line.join(cust, left_on="o_custkey", right_on="c_custkey")

    line = line.filter(
        ((pl.col("supp_nation") == n1) & (pl.col("cust_nation") == n2))
        | ((pl.col("supp_nation") == n2) & (pl.col("cust_nation") == n1))
    )

    return (
        line.with_columns(
            [
                pl.col("l_shipdate").dt.year().alias("l_year"),
                _revenue_expr().alias("volume"),
            ]
        )
        .group_by(["supp_nation", "cust_nation", "l_year"])
        .agg(pl.col("volume").sum().alias("revenue"))
        .sort(["supp_nation", "cust_nation", "l_year"])
    )


# Q8 national_market_share: National Market Share Query.
# Computes a nation's market share in a region for a part type over time (by year).
def q8(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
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

    region_f = region.filter(pl.col("r_name") == region_name).select("r_regionkey")
    n1 = nation.join(region_f, left_on="n_regionkey", right_on="r_regionkey").select(
        [pl.col("n_nationkey").alias("cust_nationkey"), pl.col("n_name").alias("cust_nation")]
    )
    n2 = nation.select(
        [pl.col("n_nationkey").alias("supp_nationkey"), pl.col("n_name").alias("supp_nation")]
    )

    cust = customer.join(n1, left_on="c_nationkey", right_on="cust_nationkey").select(
        ["c_custkey", "cust_nation"]
    )
    supp = supplier.join(n2, left_on="s_nationkey", right_on="supp_nationkey").select(
        ["s_suppkey", "supp_nation"]
    )

    part_f = part.filter(pl.col("p_type") == p_type).select("p_partkey")

    d0 = dt.date(1995, 1, 1)
    d1 = dt.date(1996, 12, 31)
    ord_f = orders.filter((pl.col("o_orderdate") >= d0) & (pl.col("o_orderdate") <= d1)).select(
        ["o_orderkey", "o_custkey", "o_orderdate"]
    )

    line = lineitem.select(["l_orderkey", "l_partkey", "l_suppkey", "l_extendedprice", "l_discount"])
    line = line.join(part_f, left_on="l_partkey", right_on="p_partkey")
    line = line.join(ord_f, left_on="l_orderkey", right_on="o_orderkey")
    line = line.join(cust, left_on="o_custkey", right_on="c_custkey")
    line = line.join(supp, left_on="l_suppkey", right_on="s_suppkey")

    return (
        line.with_columns(
            [
                pl.col("o_orderdate").dt.year().alias("o_year"),
                _revenue_expr().alias("volume"),
                pl.when(pl.col("supp_nation") == nation_name)
                .then(_revenue_expr())
                .otherwise(0)
                .alias("num"),
            ]
        )
        .group_by("o_year")
        .agg(pl.col("num").sum().alias("num"), pl.col("volume").sum().alias("denom"))
        .with_columns((pl.col("num") / pl.col("denom")).alias("mkt_share"))
        .select(["o_year", "mkt_share"])
        .sort("o_year")
    )


# Q9 product_type_profit: Product Type Profit Measure Query.
# Measures profit by nation and year for parts matching a color filter.
def q9(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    part = tables["part"]
    supplier = tables["supplier"]
    lineitem = tables["lineitem"]
    partsupp = tables["partsupp"]
    orders = tables["orders"]
    nation = tables["nation"]

    color = params["color"]
    part_f = part.filter(pl.col("p_name").str.contains(color, literal=True)).select("p_partkey")

    line = lineitem.select(
        ["l_orderkey", "l_partkey", "l_suppkey", "l_extendedprice", "l_discount", "l_quantity"]
    )
    line = line.join(
        partsupp.select(["ps_partkey", "ps_suppkey", "ps_supplycost"]),
        left_on=["l_partkey", "l_suppkey"],
        right_on=["ps_partkey", "ps_suppkey"],
    )
    line = line.join(part_f, left_on="l_partkey", right_on="p_partkey")
    line = line.join(orders.select(["o_orderkey", "o_orderdate"]), left_on="l_orderkey", right_on="o_orderkey")
    line = line.join(supplier.select(["s_suppkey", "s_nationkey"]), left_on="l_suppkey", right_on="s_suppkey")
    line = line.join(nation.select(["n_nationkey", "n_name"]), left_on="s_nationkey", right_on="n_nationkey")

    amount = _revenue_expr() - pl.col("ps_supplycost") * pl.col("l_quantity")

    return (
        line.with_columns([pl.col("o_orderdate").dt.year().alias("o_year"), amount.alias("amount")])
        .group_by(["n_name", "o_year"])
        .agg(pl.col("amount").sum().alias("sum_profit"))
        .rename({"n_name": "nation"})
        .sort(["nation", "o_year"], descending=[False, True])
    )


# Q10 returned_item_reporting: Returned Item Reporting Query.
# Finds top customers by revenue for returned items within a quarter.
def q10(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    customer = tables["customer"]
    orders = tables["orders"]
    lineitem = tables["lineitem"]
    nation = tables["nation"]

    d0 = params["date"]
    d1 = add_months(d0, 3)

    ord_f = orders.filter((pl.col("o_orderdate") >= d0) & (pl.col("o_orderdate") < d1)).select(
        ["o_orderkey", "o_custkey"]
    )
    line = lineitem.filter(pl.col("l_returnflag") == "R").select(
        ["l_orderkey", "l_extendedprice", "l_discount"]
    )

    line = line.join(ord_f, left_on="l_orderkey", right_on="o_orderkey")
    line = line.join(customer, left_on="o_custkey", right_on="c_custkey").with_columns(
        pl.col("o_custkey").alias("c_custkey")
    )
    line = line.join(nation, left_on="c_nationkey", right_on="n_nationkey")

    return (
        line.with_columns(_revenue_expr().alias("revenue"))
        .group_by(
            [
                "c_custkey",
                "c_name",
                "c_acctbal",
                "c_phone",
                "n_name",
                "c_address",
                "c_comment",
            ]
        )
        .agg(pl.col("revenue").sum().alias("revenue"))
        .sort("revenue", descending=True)
        .head(20)
    )


# Q11 important_stock: Important Stock Identification Query.
# Identifies parts with high inventory value for suppliers in a given nation.
def q11(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    partsupp = tables["partsupp"]
    supplier = tables["supplier"]
    nation = tables["nation"]

    nation_name = params["nation"]
    fraction = params["fraction"]

    ps = partsupp.join(supplier, left_on="ps_suppkey", right_on="s_suppkey").join(
        nation, left_on="s_nationkey", right_on="n_nationkey"
    )
    ps = ps.filter(pl.col("n_name") == nation_name)
    ps = ps.with_columns((pl.col("ps_supplycost") * pl.col("ps_availqty")).alias("value"))

    total = ps.select((pl.col("value").sum() * fraction).alias("total")).collect().item()

    return (
        ps.group_by("ps_partkey")
        .agg(pl.col("value").sum().alias("value"))
        .filter(pl.col("value") > total)
        .sort("value", descending=True)
    )


# Q12 shipping_modes_priority: Shipping Modes and Order Priority Query.
# Counts orders by shipmode and priority (high/low) within a date range.
def q12(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    orders = tables["orders"]
    lineitem = tables["lineitem"]

    shipmode1 = params["shipmode1"]
    shipmode2 = params["shipmode2"]
    d0 = params["date"]
    d1 = add_years(d0, 1)

    line = lineitem.filter(
        (pl.col("l_shipmode").is_in([shipmode1, shipmode2]))
        & (pl.col("l_commitdate") < pl.col("l_receiptdate"))
        & (pl.col("l_shipdate") < pl.col("l_commitdate"))
        & (pl.col("l_receiptdate") >= d0)
        & (pl.col("l_receiptdate") < d1)
    ).select(["l_orderkey", "l_shipmode"])

    line = line.join(orders.select(["o_orderkey", "o_orderpriority"]), left_on="l_orderkey", right_on="o_orderkey")

    high = pl.col("o_orderpriority").is_in(["1-URGENT", "2-HIGH"])

    return (
        line.with_columns(
            [
                pl.when(high).then(1).otherwise(0).alias("high"),
                pl.when(~high).then(1).otherwise(0).alias("low"),
            ]
        )
        .group_by("l_shipmode")
        .agg(
            pl.col("high").sum().alias("high_line_count"),
            pl.col("low").sum().alias("low_line_count"),
        )
        .sort("l_shipmode")
    )


# Q13 customer_distribution: Customer Distribution Query.
# Distribution of customers by order count, excluding orders with specific comment patterns.
def q13(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    customer = tables["customer"]
    orders = tables["orders"]

    pattern = f"{params['word1']}.*{params['word2']}"
    orders_f = orders.filter(~pl.col("o_comment").str.contains(pattern)).select(
        ["o_orderkey", "o_custkey"]
    )

    co = customer.select("c_custkey").join(
        orders_f, left_on="c_custkey", right_on="o_custkey", how="left"
    )

    counts = co.group_by("c_custkey").agg(pl.col("o_orderkey").count().alias("c_count"))

    return (
        counts.group_by("c_count")
        .agg(pl.len().alias("custdist"))
        .sort(["custdist", "c_count"], descending=[True, True])
    )


# Q14 promotion_effect: Promotion Effect Query.
# Computes the percent of revenue from promotional parts in a given month.
def q14(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    lineitem = tables["lineitem"]
    part = tables["part"]

    d0 = params["date"]
    d1 = add_months(d0, 1)

    line = lineitem.filter((pl.col("l_shipdate") >= d0) & (pl.col("l_shipdate") < d1)).select(
        ["l_partkey", "l_extendedprice", "l_discount"]
    )
    line = line.join(part.select(["p_partkey", "p_type"]), left_on="l_partkey", right_on="p_partkey")

    revenue = _revenue_expr()

    return (
        line.with_columns(revenue.alias("revenue"))
        .select(
            (
                pl.when(pl.col("p_type").str.starts_with("PROMO"))
                .then(pl.col("revenue"))
                .otherwise(0)
            )
            .sum()
            .alias("promo_sum"),
            pl.col("revenue").sum().alias("total_sum"),
        )
        .with_columns((pl.col("promo_sum") * 100.0 / pl.col("total_sum")).alias("promo_revenue"))
        .select("promo_revenue")
    )


# Q15 top_supplier: Top Supplier Query.
# Finds the supplier with the highest total revenue in a quarter.
def q15(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    lineitem = tables["lineitem"]
    supplier = tables["supplier"]

    d0 = params["date"]
    d1 = add_months(d0, 3)

    line = lineitem.filter((pl.col("l_shipdate") >= d0) & (pl.col("l_shipdate") < d1)).select(
        ["l_suppkey", "l_extendedprice", "l_discount"]
    )

    revenue = (
        line.with_columns(_revenue_expr().alias("revenue"))
        .group_by("l_suppkey")
        .agg(pl.col("revenue").sum().alias("total_revenue"))
        .rename({"l_suppkey": "supplier_no"})
    )
    max_rev = revenue.select(pl.col("total_revenue").max().alias("max_rev"))
    revenue = revenue.join(max_rev, how="cross").filter(pl.col("total_revenue") == pl.col("max_rev"))

    return (
        supplier.join(revenue, left_on="s_suppkey", right_on="supplier_no")
        .select(["s_suppkey", "s_name", "s_address", "s_phone", "total_revenue"])
        .sort("s_suppkey")
    )


# Q16 parts_supplier: Parts/Supplier Relationship Query.
# Counts suppliers for parts meeting brand/type/size criteria, excluding suppliers with complaints.
def q16(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    partsupp = tables["partsupp"]
    part = tables["part"]
    supplier = tables["supplier"]

    brand = params["brand"]
    p_type = params["type"]
    sizes = params["sizes"]

    bad = supplier.filter(pl.col("s_comment").str.contains("Customer.*Complaints")).select("s_suppkey")
    ps = partsupp.join(bad, left_on="ps_suppkey", right_on="s_suppkey", how="anti")

    part_f = part.filter(
        (pl.col("p_brand") != brand)
        & (~pl.col("p_type").str.starts_with(p_type))
        & (pl.col("p_size").is_in(sizes))
    ).select(["p_partkey", "p_brand", "p_type", "p_size"])

    joined = ps.join(part_f, left_on="ps_partkey", right_on="p_partkey")

    return (
        joined.group_by(["p_brand", "p_type", "p_size"])
        .agg(pl.col("ps_suppkey").n_unique().alias("supplier_cnt"))
        .sort(["supplier_cnt", "p_brand", "p_type", "p_size"], descending=[True, False, False, False])
    )


# Q17 small_quantity_order: Small-Quantity-Order Revenue Query.
# Computes avg yearly revenue for a brand/container from lineitems below a small-quantity threshold.
def q17(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    lineitem = tables["lineitem"]
    part = tables["part"]

    brand = params["brand"]
    container = params["container"]

    part_f = part.filter((pl.col("p_brand") == brand) & (pl.col("p_container") == container)).select(
        "p_partkey"
    )

    line = lineitem.select(["l_partkey", "l_quantity", "l_extendedprice"])
    line = line.join(part_f, left_on="l_partkey", right_on="p_partkey")

    avg_qty = line.group_by("l_partkey").agg(pl.col("l_quantity").mean().alias("avg_qty"))
    line = line.join(avg_qty, on="l_partkey")
    line = line.filter(pl.col("l_quantity") < 0.2 * pl.col("avg_qty"))

    return line.select((pl.col("l_extendedprice").sum() / 7.0).alias("avg_yearly"))


# Q18 large_volume_customer: Large Volume Customer Query.
# Lists customers with large total-quantity orders and reports their order totals.
def q18(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    customer = tables["customer"]
    orders = tables["orders"]
    lineitem = tables["lineitem"]

    qty = params["quantity"]

    big = (
        lineitem.group_by("l_orderkey")
        .agg(pl.col("l_quantity").sum().alias("sum_qty"))
        .filter(pl.col("sum_qty") > qty)
        .select("l_orderkey")
    )

    ord_f = orders.join(big, left_on="o_orderkey", right_on="l_orderkey").select(
        ["o_orderkey", "o_custkey", "o_orderdate", "o_totalprice"]
    )
    cust = customer.select(["c_custkey", "c_name"])
    line = lineitem.join(big, left_on="l_orderkey", right_on="l_orderkey").select(
        ["l_orderkey", "l_quantity"]
    )

    joined = ord_f.join(cust, left_on="o_custkey", right_on="c_custkey").with_columns(
        pl.col("o_custkey").alias("c_custkey")
    )
    joined = joined.join(line, left_on="o_orderkey", right_on="l_orderkey")

    return (
        joined.group_by(["c_name", "c_custkey", "o_orderkey", "o_orderdate", "o_totalprice"])
        .agg(pl.col("l_quantity").sum().alias("sum_l_quantity"))
        .sort(["o_totalprice", "o_orderdate"], descending=[True, False])
        .head(100)
    )


# Q19 discounted_revenue: Discounted Revenue Query.
# Sums revenue for selected products under shipping constraints and quantity bands.
def q19(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    lineitem = tables["lineitem"]
    part = tables["part"]

    brand1 = params["brand1"]
    brand2 = params["brand2"]
    brand3 = params["brand3"]
    qty1 = params["qty1"]
    qty2 = params["qty2"]
    qty3 = params["qty3"]

    df = lineitem.join(part, left_on="l_partkey", right_on="p_partkey")

    cond1 = (
        (pl.col("p_brand") == brand1)
        & (pl.col("p_container").is_in(["SM CASE", "SM BOX", "SM PACK", "SM PKG"]))
        & (pl.col("l_quantity") >= qty1)
        & (pl.col("l_quantity") <= qty1 + 10)
        & (pl.col("p_size") >= 1)
        & (pl.col("p_size") <= 5)
        & (pl.col("l_shipmode").is_in(["AIR", "AIR REG"]))
        & (pl.col("l_shipinstruct") == "DELIVER IN PERSON")
    )
    cond2 = (
        (pl.col("p_brand") == brand2)
        & (pl.col("p_container").is_in(["MED BAG", "MED BOX", "MED PKG", "MED PACK"]))
        & (pl.col("l_quantity") >= qty2)
        & (pl.col("l_quantity") <= qty2 + 10)
        & (pl.col("p_size") >= 1)
        & (pl.col("p_size") <= 10)
        & (pl.col("l_shipmode").is_in(["AIR", "AIR REG"]))
        & (pl.col("l_shipinstruct") == "DELIVER IN PERSON")
    )
    cond3 = (
        (pl.col("p_brand") == brand3)
        & (pl.col("p_container").is_in(["LG CASE", "LG BOX", "LG PACK", "LG PKG"]))
        & (pl.col("l_quantity") >= qty3)
        & (pl.col("l_quantity") <= qty3 + 10)
        & (pl.col("p_size") >= 1)
        & (pl.col("p_size") <= 15)
        & (pl.col("l_shipmode").is_in(["AIR", "AIR REG"]))
        & (pl.col("l_shipinstruct") == "DELIVER IN PERSON")
    )

    return df.filter(cond1 | cond2 | cond3).select(_revenue_expr().sum().alias("revenue"))


# Q20 potential_promotion: Potential Part Promotion Query.
# Identifies suppliers in a nation who can meet projected demand for parts with a given name prefix.
def q20(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    supplier = tables["supplier"]
    nation = tables["nation"]
    part = tables["part"]
    lineitem = tables["lineitem"]
    partsupp = tables["partsupp"]

    color = params["color"]
    d0 = params["date"]
    d1 = add_years(d0, 1)
    nation_name = params["nation"]

    part_f = part.filter(pl.col("p_name").str.starts_with(color)).select("p_partkey")

    shipped = lineitem.filter((pl.col("l_shipdate") >= d0) & (pl.col("l_shipdate") < d1)).select(
        ["l_partkey", "l_suppkey", "l_quantity"]
    )
    shipped = shipped.group_by(["l_partkey", "l_suppkey"]).agg(pl.col("l_quantity").sum().alias("sum_qty"))

    ps = partsupp.join(part_f, left_on="ps_partkey", right_on="p_partkey")
    ps = ps.join(
        shipped,
        left_on=["ps_partkey", "ps_suppkey"],
        right_on=["l_partkey", "l_suppkey"],
    )
    ps = ps.filter(pl.col("ps_availqty") > 0.5 * pl.col("sum_qty"))

    nation_f = nation.filter(pl.col("n_name") == nation_name).select("n_nationkey")
    supp = supplier.join(nation_f, left_on="s_nationkey", right_on="n_nationkey")

    return (
        supp.join(ps.select("ps_suppkey"), left_on="s_suppkey", right_on="ps_suppkey")
        .select(["s_name", "s_address"])
        .unique()
        .sort("s_name")
    )


# Q21 suppliers_waiting: Suppliers Who Kept Orders Waiting Query.
# Finds suppliers with late shipments on orders where the customer is waiting (solely responsible).
def q21(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    supplier = tables["supplier"]
    lineitem = tables["lineitem"]
    orders = tables["orders"]
    nation = tables["nation"]

    nation_name = params["nation"]

    orders_f = orders.filter(pl.col("o_orderstatus") == "F").select("o_orderkey")
    line = lineitem.join(orders_f, left_on="l_orderkey", right_on="o_orderkey")

    late = line.filter(pl.col("l_receiptdate") > pl.col("l_commitdate"))
    supp_count = line.group_by("l_orderkey").agg(pl.col("l_suppkey").n_unique().alias("supp_count"))
    late_supp_count = late.group_by("l_orderkey").agg(pl.col("l_suppkey").n_unique().alias("late_supp_count"))

    late = late.join(supp_count, on="l_orderkey").join(late_supp_count, on="l_orderkey")
    late = late.filter((pl.col("supp_count") > 1) & (pl.col("late_supp_count") == 1))

    nation_f = nation.filter(pl.col("n_name") == nation_name).select("n_nationkey")
    supp = supplier.join(nation_f, left_on="s_nationkey", right_on="n_nationkey").select(
        ["s_suppkey", "s_name"]
    )

    return (
        late.join(supp, left_on="l_suppkey", right_on="s_suppkey")
        .group_by("s_name")
        .agg(pl.len().alias("numwait"))
        .sort(["numwait", "s_name"], descending=[True, False])
        .head(100)
    )


# Q22 global_sales_opportunity: Global Sales Opportunity Query.
# Summarizes potential customers by country code with above-average balance and no orders.
def q22(tables: dict[str, pl.LazyFrame], params: dict) -> pl.LazyFrame:
    customer = tables["customer"]
    orders = tables["orders"]

    codes = params["codes"]

    cust = customer.with_columns(pl.col("c_phone").str.slice(0, 2).alias("cntrycode"))
    cust_f = cust.filter(pl.col("cntrycode").is_in(codes))

    avg_acctbal = (
        cust_f.filter(pl.col("c_acctbal") > 0)
        .select(pl.col("c_acctbal").mean().alias("avg"))
        .collect()
        .item()
    )

    cust_f = cust_f.filter(pl.col("c_acctbal") > avg_acctbal)
    cust_f = cust_f.join(orders.select("o_custkey"), left_on="c_custkey", right_on="o_custkey", how="anti")

    return (
        cust_f.group_by("cntrycode")
        .agg(
            pl.len().alias("numcust"),
            pl.col("c_acctbal").sum().alias("totacctbal"),
        )
        .sort("cntrycode")
    )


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
