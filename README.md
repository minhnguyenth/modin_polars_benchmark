# dfbench (TPC-H style)

This repo includes a TPC-H style benchmark runner for comparing Modin and Polars on the SF1 dataset. It is not an official TPC-H result.

## Setup

This repo expects Poetry to run commands. Install dependencies:

```
poetry install --with bench,polars,modin
```

## Data prep (.tbl -> Parquet)

You already have the generated `.tbl` files under `tpch/output_sf1/`. Convert them to Parquet once:

```
poetry run python bench/tpch_load.py \
  --input-dir tpch/output_sf1 \
  --output-dir tpch/parquet_sf1
```

## Run benchmarks

The runner supports both modes:

- `compute`: load Parquet once, then time query execution only
- `io`: include Parquet IO inside each query

Example (Polars):

```
poetry run python bench/run_tpch.py --impl polars --mode compute --run-id run_001
poetry run python bench/run_tpch.py --impl polars --mode io --run-id run_001
```

Example (Modin + Ray):

```
poetry run python bench/run_tpch.py --impl modin --mode compute --run-id run_001 --cpus 8 --modin-threads-per-worker 2
poetry run python bench/run_tpch.py --impl modin --mode io --run-id run_001 --cpus 8 --modin-threads-per-worker 2
```

Results are written under:

```
results/<run-id>/tpch_polars_<mode>_cpus<cpus>.json
results/<run-id>/tpch_modin_<mode>_cpus<cpus>_threads<threads>.json
```

## Optional validation checks

Add `--validate` to run each query once and record a lightweight signature (row count + numeric checksum):

```
poetry run python bench/run_tpch.py --impl polars --mode compute --run-id run_001 --validate
```

Validation output goes to:

```
results/<run-id>/tpch_validate_<impl>_<mode>.json
```

## Query selection

To run a subset of queries:

```
poetry run python bench/run_tpch.py --impl polars --mode compute --queries 1,3-5,10
```

## Notes

- Benchmarks default to 3 loops (pyperf `--loops`); timings in the result file are averaged per iteration. Override with `--loops N`.
- Fixed parameters are defined in `bench/tpch_params.py` (derived from `tpch/tpch-kit/ref_data/1/subparam_1`).
- For Polars, `--cpus` now defaults `POLARS_MAX_THREADS` when not already set; override by exporting `POLARS_MAX_THREADS` yourself.
- For Modin, use `--modin-threads-per-worker` (or `DFBENCH_MODIN_THREADS_PER_WORKER` / `MODIN_CPUS_PER_WORKER`) to control Ray worker threading; result files record the value.
- Modin `BenchmarkMode` is enabled by default; pass `--no-modin-benchmark-mode` to disable.
