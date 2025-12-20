#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=5_000)
    ap.add_argument("--groups", type=int, default=50)
    ap.add_argument("--seed", type=int, default=123)
    ap.add_argument("--out-dir", type=Path, default=Path("data"))
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(args.seed)

    # "Fact" table
    group = rng.integers(0, args.groups, size=args.rows, dtype=np.int32)
    value_f64 = rng.normal(loc=0.0, scale=1.0, size=args.rows).astype(np.float64)
    value_i32 = rng.integers(0, 10_000, size=args.rows, dtype=np.int32)

    # Add a timestamp-like int column (cheaper than full datetime for many ops)
    ts = rng.integers(1_600_000_000, 1_700_000_000, size=args.rows, dtype=np.int64)

    fact = pd.DataFrame(
        {
            "group": group,
            "value_f64": value_f64,
            "value_i32": value_i32,
            "ts": ts,
        }
    )

    # "Dimension" table
    dim = pd.DataFrame(
        {
            "group": np.arange(args.groups, dtype=np.int32),
            "category": (np.arange(args.groups) % 100).astype(np.int16),  # 100 categories
        }
    )

    fact_path = args.out_dir / f"fact_{args.rows}.parquet"
    dim_path = args.out_dir / f"dim_{args.groups}.parquet"

    fact.to_parquet(fact_path, index=False)
    dim.to_parquet(dim_path, index=False)

    print("Wrote:")
    print(f"  {fact_path}")
    print(f"  {dim_path}")
    print("Tip: keep these files fixed across all runs.")


if __name__ == "__main__":
    main()
