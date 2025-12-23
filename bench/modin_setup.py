from __future__ import annotations

import os
from typing import Any


def init_modin_ray(cpus: int, benchmark_mode: bool, threads_per_worker: int) -> tuple[Any, Any, str]:
    # IMPORTANT: configure BEFORE doing any Modin work.
    os.environ.setdefault("RAY_ACCEL_ENV_VAR_OVERRIDE_ON_ZERO", "0")
    os.environ.setdefault("RAY_DISABLE_METRICS_COLLECTION", "1")
    os.environ.setdefault("RAY_ENABLE_UV_RUN_RUNTIME_ENV", "0")
    os.environ["MODIN_CPUS_PER_WORKER"] = str(threads_per_worker)
    import ray
    import time

    # If RAY_ADDRESS is set (worker processes), attach to existing cluster; otherwise start one.
    ray_address = os.environ.get("RAY_ADDRESS")
    if ray_address:
        print(f"[dfbench] ModinRay: attaching to Ray at {ray_address}...", flush=True)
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
        print("[dfbench] ModinRay: initializing ray...", flush=True)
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
            print(f"[dfbench] ModinRay: exported RAY_ADDRESS={gcs_addr}", flush=True)
        else:
            os.environ["RAY_ADDRESS"] = "auto"
            print("[dfbench] ModinRay: exported RAY_ADDRESS=auto (fallback)", flush=True)
    print("[dfbench] ModinRay: ray initialized.", flush=True)

    # Force synchronous execution for microbenchmarks if requested.
    # Modin docs recommend BenchmarkMode for timing single operations.
    from modin.config import BenchmarkMode, Engine, CpuCount
    try:
        from modin.config import CpusPerWorker
    except Exception:
        CpusPerWorker = None

    Engine.put("ray")
    CpuCount.put(cpus)
    if CpusPerWorker is not None:
        CpusPerWorker.put(threads_per_worker)
    BenchmarkMode.put(bool(benchmark_mode))
    print(
        f"[dfbench] ModinRay: modin configured (bm={benchmark_mode}, cpus={cpus}, threads_per_worker={threads_per_worker}).",
        flush=True,
    )

    import modin.pandas as mpd
    import modin.utils as mutils

    name = f"modin-ray(bm={int(benchmark_mode)})"
    return mpd, mutils, name
