#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from io import BytesIO
from typing import Any, Callable, Dict, Tuple

import pyperf


@dataclass(frozen=True)
class Paths:
    fact: str
    dim: str


# -------------------------
# Backends
# -------------------------
class Backend:
    name: str

    def load_fact(self, paths: Paths) -> Any:
        raise NotImplementedError

    def load_dim(self, paths: Paths) -> Any:
        raise NotImplementedError

    # microbench ops: return a scalar to force evaluation
    def filter_sum(self, fact: Any) -> float:
        raise NotImplementedError

    def groupby_sum(self, fact: Any) -> float:
        raise NotImplementedError

    def join_groupby_sum(self, fact: Any, dim: Any) -> float:
        raise NotImplementedError

    def with_columns_mean(self, fact: Any) -> float:
        raise NotImplementedError

    # workflow: includes read + transform + write endpoint
    def workflow_parquet(self, paths: Paths) -> int:
        raise NotImplementedError


class PolarsBackend(Backend):
    def __init__(self) -> None:
        import polars as pl

        self.pl = pl
        self.name = "polars"

    def load_fact(self, paths: Paths):
        return self.pl.read_parquet(paths.fact)

    def load_dim(self, paths: Paths):
        return self.pl.read_parquet(paths.dim)

    def filter_sum(self, fact) -> float:
        pl = self.pl
        out = (
            fact
            .filter((pl.col("value_f64") > 0.0) & (pl.col("group") == 42))
            .select(pl.col("value_i32").sum())
            .item()
        )
        return float(out)

    def groupby_sum(self, fact) -> float:
        pl = self.pl
        gb = fact.group_by("group").agg(pl.col("value_i32").sum().alias("s"))
        # sum of group sums => scalar, forces full groupby execution
        out = gb.select(pl.col("s").sum()).item()
        return float(out)

    def join_groupby_sum(self, fact, dim) -> float:
        pl = self.pl
        joined = fact.join(dim, on="group", how="left")
        gb = joined.group_by("category").agg(pl.col("value_i32").sum().alias("s"))
        out = gb.select(pl.col("s").sum()).item()
        return float(out)

    def with_columns_mean(self, fact) -> float:
        pl = self.pl
        df2 = fact.with_columns(
            (pl.col("value_f64") * 0.25 + pl.col("value_i32").cast(pl.Float64)).alias("v")
        )
        out = df2.select(pl.col("v").mean()).item()
        return float(out)

    def workflow_parquet(self, paths: Paths) -> int:
        # End-to-end: read -> filter -> groupby -> join -> groupby -> write (endpoint)
        pl = self.pl
        fact = pl.read_parquet(paths.fact)
        dim = pl.read_parquet(paths.dim)

        out = (
            fact
            .filter(pl.col("value_f64") > 0.0)
            .group_by("group")
            .agg(pl.col("value_i32").sum().alias("s"))
            .join(dim, on="group", how="left")
            .group_by("category")
            .agg(pl.col("s").sum().alias("ss"))
        )

        buf = BytesIO()
        out.write_parquet(buf)
        return out.height


class ModinRayBackend(Backend):
    def __init__(self, cpus: int, benchmark_mode: bool) -> None:
        # IMPORTANT: configure BEFORE doing any Modin work.
        os.environ.setdefault("RAY_ACCEL_ENV_VAR_OVERRIDE_ON_ZERO", "0")
        os.environ.setdefault("RAY_DISABLE_METRICS_COLLECTION", "1")
        os.environ.setdefault("RAY_ENABLE_UV_RUN_RUNTIME_ENV", "0")
        import ray
        import time

        # If RAY_ADDRESS is set (worker processes), attach to existing cluster; otherwise start one.
        ray_address = os.environ.get("RAY_ADDRESS")
        if ray_address:
            print(f"[dfbench] ModinRayBackend: attaching to Ray at {ray_address}...", flush=True)
            last_err = None
            for attempt in range(5):
                try:
                    ray.init(
                        address=ray_address,
                        ignore_reinit_error=True,
                        log_to_driver=False,
                    )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    print(f"[dfbench] attach attempt {attempt+1}/5 failed: {exc}", flush=True)
                    time.sleep(1.0)
            else:
                raise RuntimeError(f"Failed to attach to Ray at {ray_address}") from last_err
        else:
            print("[dfbench] ModinRayBackend: initializing ray...", flush=True)
            ray.init(
                address="local",
                num_cpus=cpus,
                include_dashboard=False,
                log_to_driver=False,
                ignore_reinit_error=True,
            )
            # Tell pyperf worker processes to attach instead of spawning new clusters.
            try:
                from ray._private import worker as _rw
                gcs_addr = _rw._global_node.address_info.get("gcs_address")
            except Exception:
                gcs_addr = None
            if gcs_addr:
                os.environ["RAY_ADDRESS"] = gcs_addr
                print(f"[dfbench] ModinRayBackend: exported RAY_ADDRESS={gcs_addr}", flush=True)
            else:
                os.environ["RAY_ADDRESS"] = "auto"
                print("[dfbench] ModinRayBackend: exported RAY_ADDRESS=auto (fallback)", flush=True)
        print("[dfbench] ModinRayBackend: ray initialized.", flush=True)

        # Force synchronous execution for microbenchmarks if requested.
        # Modin docs recommend BenchmarkMode for timing single operations.
        from modin.config import BenchmarkMode, Engine, CpuCount

        Engine.put("ray")
        CpuCount.put(cpus)
        BenchmarkMode.put(bool(benchmark_mode))
        print(f"[dfbench] ModinRayBackend: modin configured (bm={benchmark_mode}, cpus={cpus}).", flush=True)

        import modin.pandas as mpd
        import modin.utils as mutils

        self.mpd = mpd
        self.mutils = mutils
        self.name = f"modin-ray(bm={int(benchmark_mode)})"

    def load_fact(self, paths: Paths):
        print(f"[dfbench] load_fact: {paths.fact}", flush=True)
        df = self.mpd.read_parquet(paths.fact)
        # Ensure read completes if anything is deferred.
        self.mutils.execute(df)
        print(f"[dfbench] load_fact: done shape={df.shape}", flush=True)
        return df

    def load_dim(self, paths: Paths):
        print(f"[dfbench] load_dim: {paths.dim}", flush=True)
        df = self.mpd.read_parquet(paths.dim)
        self.mutils.execute(df)
        print(f"[dfbench] load_dim: done shape={df.shape}", flush=True)
        return df

    def filter_sum(self, fact) -> float:
        print("[dfbench] filter_sum: start", flush=True)
        df = fact[(fact["value_f64"] > 0.0) & (fact["group"] == 42)]
        out = df["value_i32"].sum()
        print("[dfbench] filter_sum: end", flush=True)
        return float(out)

    def groupby_sum(self, fact) -> float:
        print("[dfbench] groupby_sum: start", flush=True)
        gb = fact.groupby("group")["value_i32"].sum()
        # scalar reduction forces completion
        out = float(gb.sum())
        print("[dfbench] groupby_sum: end", flush=True)
        return out

    def join_groupby_sum(self, fact, dim) -> float:
        print("[dfbench] join_groupby_sum: start", flush=True)
        joined = fact.merge(dim, on="group", how="left", copy=False)
        gb = joined.groupby("category")["value_i32"].sum()
        out = float(gb.sum())
        print("[dfbench] join_groupby_sum: end", flush=True)
        return out

    def with_columns_mean(self, fact) -> float:
        print("[dfbench] with_columns_mean: start", flush=True)
        df2 = fact.assign(v=fact["value_f64"] * 0.25 + fact["value_i32"].astype("float64"))
        out = float(df2["v"].mean())
        print("[dfbench] with_columns_mean: end", flush=True)
        return out

    def workflow_parquet(self, paths: Paths) -> int:
        # BenchmarkMode may be OFF here (depending on how you call the runner).
        # Endpoint is writing to a buffer, which forces completion.
        fact = self.mpd.read_parquet(paths.fact)
        dim = self.mpd.read_parquet(paths.dim)

        out = (
            fact[fact["value_f64"] > 0.0]
            .groupby("group", as_index=False)["value_i32"].sum()
            .merge(dim, on="group", how="left", copy=False)
            .groupby("category", as_index=False)["value_i32"].sum()
        )

        buf = BytesIO()
        out.to_parquet(buf, index=False)
        return int(out.shape[0])


def build_backend(impl: str, cpus: int, mode: str) -> Backend:
    if impl == "polars":
        return PolarsBackend()
    if impl == "modin":
        # For micro mode, force synchronous timings (BenchmarkMode=True).
        # For workflow mode, allow async overlap (BenchmarkMode=False) and rely on endpoint.
        return ModinRayBackend(cpus=cpus, benchmark_mode=(mode == "micro"))
    raise ValueError(f"Unknown --impl: {impl}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["polars", "modin"], required=True)
    ap.add_argument("--mode", choices=["micro", "workflow"], required=True)
    ap.add_argument("--fact", required=True)
    ap.add_argument("--dim", required=True)
    ap.add_argument("--cpus", type=int, default=int(os.environ.get("DFBENCH_CPUS", "0")) or os.cpu_count() or 1)

    def add_cmdline_args(cmd: list[str], args: argparse.Namespace) -> None:
        cmd.extend(
            [
                "--impl",
                args.impl,
                "--mode",
                args.mode,
                "--fact",
                args.fact,
                "--dim",
                args.dim,
                "--cpus",
                str(args.cpus),
            ]
        )

    # Use a single process to avoid Ray re-initialization in pyperf workers.
    runner = pyperf.Runner(
        _argparser=ap,
        add_cmdline_args=add_cmdline_args,
        processes=1,
        values=1,
        warmups=0,
        loops=1,
        min_time=0.01,
    )
    args = runner.parse_args()

    paths = Paths(fact=args.fact, dim=args.dim)

    if args.impl == "polars":
        # Strong suggestion: set POLARS_MAX_THREADS in the shell for strict fairness.
        if "POLARS_MAX_THREADS" not in os.environ:
            print("NOTE: POLARS_MAX_THREADS not set; Polars will choose thread pool size automatically.")

    backend = build_backend(args.impl, args.cpus, args.mode)
    # Ensure pyperf worker processes inherit Ray-related env so they attach instead of starting new clusters.
    runner.args.copy_env = True
    runner.args.inherit_environ = ",".join(
        [
            "RAY_ADDRESS",
            "RAY_ACCEL_ENV_VAR_OVERRIDE_ON_ZERO",
            "RAY_DISABLE_METRICS_COLLECTION",
            "RAY_ENABLE_UV_RUN_RUNTIME_ENV",
            "DFBENCH_CPUS",
        ]
    )

    # Load once for microbenchmarks
    fact = dim = None
    if args.mode == "micro":
        fact = backend.load_fact(paths)
        dim = backend.load_dim(paths)

        # quick warmup (not timed)
        backend.filter_sum(fact)
        backend.groupby_sum(fact)

    # Add a bit of metadata to the JSON output
    runner.metadata["impl"] = backend.name
    runner.metadata["mode"] = args.mode
    runner.metadata["cpus"] = str(args.cpus)
    runner.metadata["fact_path"] = os.path.basename(paths.fact)

    benches: Dict[str, Callable[[], Any]] = {}

    if args.mode == "micro":
        assert fact is not None and dim is not None
        benches = {
            "filter_sum": lambda: backend.filter_sum(fact),
            "groupby_sum": lambda: backend.groupby_sum(fact),
            "join_groupby_sum": lambda: backend.join_groupby_sum(fact, dim),
            "with_columns_mean": lambda: backend.with_columns_mean(fact),
        }
    else:
        benches = {
            "workflow_parquet": lambda: backend.workflow_parquet(paths),
        }

    for name, fn in benches.items():
        if not runner.args.quiet:
            print(f"Running benchmark: {name}", flush=True)
        print(f"[dfbench] bench_func start: {name}", flush=True)
        runner.bench_func(name, fn)
        print(f"[dfbench] bench_func end: {name}", flush=True)


if __name__ == "__main__":
    main()
