#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any, Callable

import pyperf

from modin_setup import init_modin_ray
from tpch_meta import ALL_QUERIES, QUERY_NAMES, QUERY_TABLES
from tpch_params import PARAMS


def _default_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def _env_int(names: list[str], default: int) -> int:
    for name in names:
        raw = os.environ.get(name)
        if raw is None or raw == "":
            continue
        try:
            return int(raw)
        except ValueError:
            raise SystemExit(f"Invalid integer for {name}: {raw!r}")
    return default


def _parse_queries(spec: str) -> list[int]:
    if spec.lower() in {"all", "*"}:
        return list(ALL_QUERIES)
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", 1)
            out.extend(range(int(start), int(end) + 1))
        else:
            out.append(int(part))
    if not out:
        return list(ALL_QUERIES)
    # Preserve order but dedupe
    seen = set()
    result = []
    for q in out:
        if q not in seen:
            result.append(q)
            seen.add(q)
    return result


def _ensure_parquet_dir(path: Path) -> None:
    if not path.exists():
        raise SystemExit(f"Missing parquet dir: {path}")


def _log(msg: str) -> None:
    print(f"[dfbench] {msg}", flush=True)


def _load_polars_tables(data_dir: Path, names: list[str], *, lazy_scan: bool) -> dict[str, Any]:
    import polars as pl

    tables: dict[str, Any] = {}
    for name in names:
        path = data_dir / f"{name}.parquet"
        if lazy_scan:
            _log(f"polars scan_parquet: {name} ({path})")
            tables[name] = pl.scan_parquet(path)
        else:
            _log(f"polars read_parquet (lazy): {name} ({path})")
            tables[name] = pl.read_parquet(path).lazy()
    return tables


def _load_modin_tables(
    data_dir: Path,
    names: list[str],
    mpd: Any,
    mutils: Any,
) -> dict[str, Any]:
    tables: dict[str, Any] = {}
    for name in names:
        path = data_dir / f"{name}.parquet"
        _log(f"modin read_parquet: {name} ({path})")
        df = mpd.read_parquet(path)
        mutils.execute(df)
        _log(f"modin loaded: {name} shape={df.shape}")
        tables[name] = df
    return tables


def _signature_polars(df: Any) -> dict[str, float]:
    import polars as pl

    rows = int(df.height)
    numeric_cols = [c for c, dt in zip(df.columns, df.dtypes) if dt.is_numeric()]
    if not numeric_cols:
        return {"rows": rows, "checksum": 0.0}
    sums = df.select(pl.col(numeric_cols).sum())
    checksum = float(sums.to_numpy().sum())
    return {"rows": rows, "checksum": checksum}


def _signature_modin(df: Any) -> dict[str, float]:
    rows = int(df.shape[0])
    num = df.select_dtypes(include=["number"])
    if num.shape[1] == 0:
        return {"rows": rows, "checksum": 0.0}
    checksum = float(num.sum().sum())
    return {"rows": rows, "checksum": checksum}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["polars", "modin"], required=True)
    ap.add_argument("--mode", choices=["compute", "io"], required=True)
    ap.add_argument("--data-dir", type=Path, default=Path("tpch/parquet_sf1"))
    ap.add_argument("--queries", default="all")
    ap.add_argument("--run-id", default=_default_run_id())
    ap.add_argument("--results-dir", type=Path, default=Path("results"))
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--cpus", type=int, default=int(os.environ.get("DFBENCH_CPUS", "0")) or os.cpu_count() or 1)
    ap.add_argument(
        "--modin-threads-per-worker",
        type=int,
        default=_env_int(["DFBENCH_MODIN_THREADS_PER_WORKER", "MODIN_CPUS_PER_WORKER"], 1),
        help="Threads per Ray worker for Modin (sets MODIN_CPUS_PER_WORKER).",
    )
    ap.add_argument(
        "--modin-benchmark-mode",
        dest="modin_benchmark_mode",
        action="store_true",
        help="Enable Modin BenchmarkMode (default).",
    )
    ap.add_argument(
        "--no-modin-benchmark-mode",
        dest="modin_benchmark_mode",
        action="store_false",
        help="Disable Modin BenchmarkMode.",
    )
    ap.set_defaults(modin_benchmark_mode=True)

    def add_cmdline_args(cmd: list[str], args: argparse.Namespace) -> None:
        cmd.extend(
            [
                "--impl",
                args.impl,
                "--mode",
                args.mode,
                "--data-dir",
                str(args.data_dir),
                "--queries",
                args.queries,
                "--run-id",
                args.run_id,
                "--results-dir",
                str(args.results_dir),
                "--cpus",
                str(args.cpus),
                "--modin-threads-per-worker",
                str(args.modin_threads_per_worker),
            ]
        )
        if args.validate:
            cmd.append("--validate")
        if not args.modin_benchmark_mode:
            cmd.append("--no-modin-benchmark-mode")

    runner = pyperf.Runner(
        _argparser=ap,
        add_cmdline_args=add_cmdline_args,
        processes=1,
        values=1,
        warmups=0,
        loops=3,
        min_time=0.01,
    )
    args = runner.parse_args()

    _ensure_parquet_dir(args.data_dir)
    queries = _parse_queries(args.queries)
    modin_threads_per_worker = args.modin_threads_per_worker if args.impl == "modin" else None
    if modin_threads_per_worker is not None and modin_threads_per_worker < 1:
        raise SystemExit("--modin-threads-per-worker must be >= 1")

    run_dir = args.results_dir / args.run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    if not runner.args.quiet:
        query_labels = [f"q{qid}_{QUERY_NAMES[qid]}" for qid in queries]
        config_parts = [
            f"impl={args.impl}",
            f"mode={args.mode}",
            f"run_id={args.run_id}",
            f"cpus={args.cpus}",
            f"loops={runner.args.loops}",
        ]
        if modin_threads_per_worker is not None:
            config_parts.append(f"modin_threads_per_worker={modin_threads_per_worker}")
        _log(f"run config: {' '.join(config_parts)}")
        _log(f"data_dir={args.data_dir} results_dir={run_dir}")
        _log(f"queries={', '.join(query_labels)}")

    if args.impl == "polars":
        if "POLARS_MAX_THREADS" not in os.environ:
            os.environ["POLARS_MAX_THREADS"] = str(args.cpus)
            if not runner.args.quiet:
                _log(f"POLARS_MAX_THREADS not set; defaulting to cpus={args.cpus}")
        import tpch_queries_polars as qmod

        impl_name = "polars"
        preloaded = None
        if args.mode == "compute":
            preload_tables = sorted({t for q in queries for t in QUERY_TABLES[q]})
            if not runner.args.quiet:
                _log(f"preload tables (polars): {', '.join(preload_tables)}")
            preloaded = _load_polars_tables(args.data_dir, preload_tables, lazy_scan=False)

        def run_query(qid: int) -> Any:
            table_names = QUERY_TABLES[qid]
            if not runner.args.quiet:
                _log(f"q{qid} load tables: {', '.join(table_names)}")
            if args.mode == "compute":
                tables = {name: preloaded[name] for name in table_names}
            else:
                tables = _load_polars_tables(args.data_dir, table_names, lazy_scan=True)
            result = qmod.QUERIES[qid](tables, PARAMS[qid]).collect()
            return result

        signature_fn = _signature_polars
    else:
        import tpch_queries_modin as qmod

        mpd, mutils, impl_name = init_modin_ray(args.cpus, args.modin_benchmark_mode, modin_threads_per_worker)
        preloaded = None
        if args.mode == "compute":
            preload_tables = sorted({t for q in queries for t in QUERY_TABLES[q]})
            if not runner.args.quiet:
                _log(f"preload tables (modin): {', '.join(preload_tables)}")
            preloaded = _load_modin_tables(args.data_dir, preload_tables, mpd, mutils)

        def run_query(qid: int) -> Any:
            table_names = QUERY_TABLES[qid]
            if not runner.args.quiet:
                _log(f"q{qid} load tables: {', '.join(table_names)}")
            if args.mode == "compute":
                tables = {name: preloaded[name] for name in table_names}
            else:
                tables = _load_modin_tables(args.data_dir, table_names, mpd, mutils)
            result = qmod.QUERIES[qid](tables, PARAMS[qid])
            mutils.execute(result)
            return result

        signature_fn = _signature_modin

    runner.args.copy_env = True
    runner.args.inherit_environ = ",".join(
        [
            "RAY_ADDRESS",
            "RAY_ACCEL_ENV_VAR_OVERRIDE_ON_ZERO",
            "RAY_DISABLE_METRICS_COLLECTION",
            "RAY_ENABLE_UV_RUN_RUNTIME_ENV",
            "DFBENCH_CPUS",
            "MODIN_CPUS_PER_WORKER",
            "POLARS_MAX_THREADS",
        ]
    )

    runner.metadata["impl"] = impl_name
    runner.metadata["mode"] = args.mode
    runner.metadata["run_id"] = args.run_id
    runner.metadata["data_dir"] = str(args.data_dir)
    runner.metadata["cpus"] = int(args.cpus)
    runner.metadata["loops"] = int(runner.args.loops)
    if args.impl == "polars":
        runner.metadata["polars_max_threads"] = os.environ.get("POLARS_MAX_THREADS") or "auto"
        try:
            import polars as pl

            runner.metadata["polars_thread_pool_size"] = int(pl.thread_pool_size())
        except Exception:
            pass
    else:
        runner.metadata["modin_benchmark_mode"] = int(bool(args.modin_benchmark_mode))
        runner.metadata["modin_threads_per_worker"] = int(modin_threads_per_worker)

    results_name = f"tpch_{args.impl}_{args.mode}_cpus{args.cpus}"
    if args.impl == "modin":
        results_name += f"_threads{modin_threads_per_worker}"
    results_name += ".json"
    if runner.args.output is None:
        runner.args.output = str(run_dir / results_name)
    if runner.args.append is None:
        runner.args.append = str(run_dir / results_name)
    runner.args.output = None
    if not runner.args.quiet:
        _log(f"pyperf append file={runner.args.append}")

    if args.validate:
        signatures = {}
        for qid in queries:
            df = run_query(qid)
            signatures[str(qid)] = signature_fn(df)
            if not runner.args.quiet:
                print(f"[validate] q{qid} rows={signatures[str(qid)]['rows']} checksum={signatures[str(qid)]['checksum']}")
        sig_path = run_dir / f"tpch_validate_{args.impl}_{args.mode}.json"
        sig_path.write_text(json.dumps(signatures, indent=2, sort_keys=True))

    benches: dict[str, Callable[[], Any]] = {}
    for qid in queries:
        name = f"q{qid}_{QUERY_NAMES[qid]}"

        def make_bench(q: int) -> Callable[[], Any]:
            def _bench() -> Any:
                if not runner.args.quiet:
                    _log(f"q{q} start")
                start = time.perf_counter()
                df = run_query(q)
                elapsed = time.perf_counter() - start
                rows = df.shape[0] if hasattr(df, "shape") else df.height
                if not runner.args.quiet:
                    _log(f"q{q} done rows={rows} elapsed={elapsed:.4f}s")
                return rows

            return _bench

        benches[name] = make_bench(qid)

    for name, fn in benches.items():
        if not runner.args.quiet:
            print(f"Running benchmark: {name}", flush=True)
        print(f"[dfbench] bench_func start: {name}", flush=True)
        runner.bench_func(name, fn)
        print(f"[dfbench] bench_func end: {name}", flush=True)


if __name__ == "__main__":
    main()
