#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from tpch_schema import (
    ALL_TABLES,
    DATE_COLUMNS,
    FLOAT_COLUMNS,
    INT_COLUMNS,
    STRING_COLUMNS,
    TABLE_COLUMNS,
    TABLE_FILES,
)


def _read_tbl(path: Path, columns: list[str]) -> pd.DataFrame:
    # TPC-H .tbl files are pipe-delimited with a trailing separator.
    return pd.read_csv(
        path,
        sep="|",
        header=None,
        names=columns,
        usecols=list(range(len(columns))),
        dtype=str,
        engine="c",
    )


def _cast_df(df: pd.DataFrame) -> pd.DataFrame:
    for col in STRING_COLUMNS:
        if col in df.columns:
            df[col] = df[col].str.strip()
    for col in INT_COLUMNS:
        if col in df.columns:
            df[col] = df[col].astype("int64")
    for col in FLOAT_COLUMNS:
        if col in df.columns:
            df[col] = df[col].astype("float64")
    for col in DATE_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], format="%Y-%m-%d")
    return df


def _parse_tables(arg: str) -> list[str]:
    if arg.lower() == "all":
        return list(ALL_TABLES)
    items = [s.strip() for s in arg.split(",") if s.strip()]
    if not items:
        return list(ALL_TABLES)
    return items


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", type=Path, default=Path("tpch/output_sf1"))
    ap.add_argument("--output-dir", type=Path, default=Path("tpch/parquet_sf1"))
    ap.add_argument("--tables", default="all", help="Comma-separated list or 'all'")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()

    tables = _parse_tables(args.tables)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    for table in tables:
        if table not in TABLE_COLUMNS:
            raise SystemExit(f"Unknown table: {table}")
        in_path = args.input_dir / TABLE_FILES[table]
        out_path = args.output_dir / f"{table}.parquet"
        if not in_path.exists():
            raise SystemExit(f"Missing input file: {in_path}")
        if out_path.exists() and not args.overwrite:
            print(f"Skip {table}: {out_path} exists")
            continue

        cols = TABLE_COLUMNS[table]
        df = _read_tbl(in_path, cols)
        df = _cast_df(df)
        df.to_parquet(out_path, index=False)
        print(f"Wrote {out_path} rows={len(df)}")


if __name__ == "__main__":
    main()
