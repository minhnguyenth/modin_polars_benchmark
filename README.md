# dfbench (TPC-H style)

This repo includes a TPC-H style benchmark runner for comparing Modin and Polars on the SF1 dataset. It is not an official TPC-H result.

## Setup

This repo uses Poetry. Install dependencies with all extras needed for benchmarks:

```
poetry install --with bench,polars,modin
```

## Data prep (.tbl -> Parquet)

Generate Parquet once from the provided TPC-H `.tbl` files:

```
poetry run python bench/tpch_load.py \
  --input-dir tpch/output_sf1 \
  --output-dir tpch/parquet_sf1
```

## Running benchmarks (compute mode)

Compute mode loads Parquet once, then times query execution only (no per-query IO). Use `--mode compute` for all runs below. Results are placed under `results/<run-id>/`.

- Polars (uses `--cpus` to set `POLARS_MAX_THREADS` if unset):

```
poetry run python bench/run_tpch.py --impl polars --mode compute --run-id run_001 --cpus 8
```

- Modin + Ray (single worker with multiple threads):

```
poetry run python bench/run_tpch.py --impl modin --mode compute --run-id run_001 --data-dir tpch/parquet_sf1 --cpus 8 --modin-threads-per-worker 8
```

- Modin + Ray (multiple workers, one thread each):

```
poetry run python bench/run_tpch.py --impl modin --mode compute --run-id run_002 --data-dir tpch/parquet_sf1 --cpus 8 --modin-threads-per-worker 1
```

### Other flags

- Choose queries: `--queries 1,3-5,10` or `--queries all`
- Control loops: `--loops N` (pyperf); default 3
- Data location: `--data-dir tpch/parquet_sf1` (change to another scale dir as needed)
- Modin BenchmarkMode: disable with `--no-modin-benchmark-mode`

### Result filenames

- Polars: `results/<run-id>/tpch_polars_compute_cpus<cpus>.json`
- Modin: `results/<run-id>/tpch_modin_compute_cpus<cpus>_threads<threads>.json`

## Notes

- Benchmarks default to 3 loops (pyperf `--loops`); timings are averaged per iteration.
- Fixed parameters are in `bench/tpch_params.py` (derived from `tpch/tpch-kit/ref_data/1/subparam_1`).
- For Polars, `--cpus` defaults `POLARS_MAX_THREADS` when not set; override by exporting `POLARS_MAX_THREADS`.
- For Modin, use `--modin-threads-per-worker` (or `DFBENCH_MODIN_THREADS_PER_WORKER` / `MODIN_CPUS_PER_WORKER`) to shape Ray workers; results record the value.
- Modin `BenchmarkMode` is enabled by default; disable with `--no-modin-benchmark-mode`.
