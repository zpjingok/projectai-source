"""Stage `P1` Formal Control-N3_v3 Calibration (`src/run_p1_u20.py`) for LC5-EVO-D1.2 / CP-3 / Container 3A (`U20`).

Runs full `N = 2,000` independent full-reselection rounds (`seed_root = 20261216`, `max_workers = 4`,
`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`) across ALL 20 environments:
  - G1 (11 envs): v3A, v3B, N0, N1, N2, N2_step, N3, N4, P1_delta(+0.015), P1_2delta(+0.030), P2_neg_ctrl
  - G2 (9 envs, coherent synthetic OHLC path generator): N0, N1, N2, N2_step, N3, N4, P1_delta, P1_2delta, P2_neg_ctrl

PHYSICALLY BLIND TO `>= 1577836800` `Y` (reads ONLY `d_only_local/u20_features_and_train_y.parquet`).
HARD GATE: `p1_verdict == "CALIBRATION_PASS"` iff ALL 20 environments pass exact N=2,000 Wilson 95% gates
(FP: 0..126 PASS, 127..173 HOLD, >=174 FAIL; Power: >=1,636 PASS, 1,565..1,635 HOLD, <=1,564 FAIL).
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import json
import multiprocessing as mp
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Tuple

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
REPO_ROOT = SANDBOX_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import AUDIT_CONTROLLER, install_runtime_audit_hook  # noqa: E402
from u20_core import (  # noqa: E402
    P1_N_ROUNDS,
    P_TRAIN_END_SHANGHAI_EXCLUSIVE,
    SEED_ROOT,
    WILSON_Z_95,
    canonical_hash,
)


def _rss_bytes() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel="work/evo_u20_mother_baseline_v1",
        proc_tag="run_p1_u20",
        is_subprocess=False,
        parent_os_pid=os.getpid(),
        allowed_parquet_rels=(),
        allowed_metadata_rels=(),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"),
        allow_subprocess_spawn=True,
        mode="production",
    )

    import numpy as np  # noqa: E402
    import pandas as pd  # noqa: E402

    from u20_p1_engine import (  # noqa: E402
        _worker_init_real,
        dataframe_to_model_arrays,
        prepare_real_train_v3_context,
        run_environment_n_rounds,
    )

    p0_doc = json.loads((SANDBOX_DIR / "evidence" / "p0_blind_precheck.json").read_text(encoding="utf-8"))
    if p0_doc.get("p0_verdict") != "P0_BLIND_PRECHECK_PASS":
        raise RuntimeError("Cannot start P1: P0 verdict is " + str(p0_doc.get("p0_verdict")))

    blind_pq = SANDBOX_DIR / "d_only_local" / "u20_features_and_train_y.parquet"
    df = pd.read_parquet(blind_pq)
    data = dataframe_to_model_arrays(df)

    outer_m = data["close_ts"] >= P_TRAIN_END_SHANGHAI_EXCLUSIVE
    assert bool(np.all(data["y_clean_adv"][outer_m] == -999)), "P1 blindness breach!"
    assert bool(np.all(data["y_fp_4state"][outer_m] == -999)), "P1 blindness breach!"

    icc_v1 = p0_doc["real_train_le2019_residual_icc_adv_01c_rt_04"]["v1_binary_residual_for_v3B_calibration"]
    rho_b32 = float(icc_v1["block_32"]["icc_clipped_nonneg"])
    rho_s30 = float(icc_v1["sync_30d"]["icc_clipped_nonneg"])
    real_ctx = prepare_real_train_v3_context(data, rho_b32, rho_s30)

    cals = p0_doc["p1_signal_gamma_calibrations"]
    g1_gamma_d = float(cals["g1_delta_0p015"]["calibrated_gamma"])
    g1_gamma_2d = float(cals["g1_2delta_0p030"]["calibrated_gamma"])
    g2_gamma_d = float(cals["g2_delta_0p020"]["calibrated_gamma_drift"])
    g2_gamma_2d = float(cals["g2_2delta_0p040"]["calibrated_gamma_drift"])

    env_plan: List[Tuple[str, float]] = [
        ("G1_v3A", 0.0),
        ("G1_v3B", 0.0),
        ("G1_N0", 0.0),
        ("G1_N1", 0.0),
        ("G1_N2", 0.0),
        ("G1_N2_step", 0.0),
        ("G1_N3", 0.0),
        ("G1_N4", 0.0),
        ("G1_P1_delta", g1_gamma_d),
        ("G1_P1_2delta", g1_gamma_2d),
        ("G1_P2_neg_ctrl", 0.0),
        ("G2_N0", 0.0),
        ("G2_N1", 0.0),
        ("G2_N2", 0.0),
        ("G2_N2_step", 0.0),
        ("G2_N3", 0.0),
        ("G2_N4", 0.0),
        ("G2_P1_delta", g2_gamma_d),
        ("G2_P1_2delta", g2_gamma_2d),
        ("G2_P2_neg_ctrl", 0.0),
    ]

    env_results: Dict[str, Any] = {}
    env_timings: Dict[str, float] = {}
    any_fail = False
    any_hold = False

    spawn_ctx = mp.get_context("spawn")
    # Reuse ONE 4-worker pool for real v3A/v3B and ONE 4-worker pool for all 18 synthetic environments
    real_envs = [x for x in env_plan if x[0] in ("G1_v3A", "G1_v3B")]
    synth_envs = [x for x in env_plan if x[0] not in ("G1_v3A", "G1_v3B")]

    with ProcessPoolExecutor(max_workers=4, mp_context=spawn_ctx, initializer=_worker_init_real, initargs=(real_ctx,)) as ex_real:
        for ename, gval in real_envs:
            te0 = time.perf_counter()
            res = run_environment_n_rounds(
                ename, P1_N_ROUNDS, gamma=gval, real_ctx=real_ctx, max_workers=4, seed_root=SEED_ROOT, executor=ex_real
            )
            dt_e = time.perf_counter() - te0
            res["wall_seconds"] = round(dt_e, 3)
            env_results[ename] = res
            env_timings[ename] = round(dt_e, 3)
            v = str(res["verdict"])
            if v == "FAIL":
                any_fail = True
            elif v != "PASS":
                any_hold = True
            print(
                "[P1] %-15s N=%d verdict=%-4s nom=%4d promo=%4d wall=%.2fs"
                % (ename, P1_N_ROUNDS, v, res["nominal_reject_count"], res["full_promotion_count"], dt_e),
                flush=True,
            )

    with ProcessPoolExecutor(max_workers=4, mp_context=spawn_ctx) as ex_syn:
        for ename, gval in synth_envs:
            te0 = time.perf_counter()
            res = run_environment_n_rounds(
                ename, P1_N_ROUNDS, gamma=gval, real_ctx=None, max_workers=4, seed_root=SEED_ROOT, executor=ex_syn
            )
            dt_e = time.perf_counter() - te0
            res["wall_seconds"] = round(dt_e, 3)
            env_results[ename] = res
            env_timings[ename] = round(dt_e, 3)
            v = str(res["verdict"])
            if v == "FAIL":
                any_fail = True
            elif v != "PASS":
                any_hold = True
            print(
                "[P1] %-15s N=%d verdict=%-4s nom=%4d promo=%4d wall=%.2fs"
                % (ename, P1_N_ROUNDS, v, res["nominal_reject_count"], res["full_promotion_count"], dt_e),
                flush=True,
            )

    if any_fail:
        p1_verdict = "CALIBRATION_FAIL"
    elif any_hold:
        p1_verdict = "CALIBRATION_HOLD"
    else:
        p1_verdict = "CALIBRATION_PASS"

    wall_s = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    # Include worker children CPU usage via RUSAGE_CHILDREN
    ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    children_cpu_s = ruc.ru_utime + ruc.ru_stime
    total_cpu_s = cpu_s + children_cpu_s

    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence" / "file_access_trace.jsonl", append=True)

    out_doc = {
        "schema_version": "U20_P1_CALIBRATION_N3V3_V1",
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed_root": SEED_ROOT,
        "n_rounds_per_env": P1_N_ROUNDS,
        "wilson_z_95": WILSON_Z_95,
        "outer_y_physically_blinded_verified": True,
        "max_workers_used": 4,
        "environments_count": len(env_plan),
        "g1_environments": {k: v for k, v in env_results.items() if k.startswith("G1_")},
        "g2_environments": {k: v for k, v in env_results.items() if k.startswith("G2_")},
        "all_environments_summary": {
            k: {
                "verdict": v["verdict"],
                "nominal_reject_count": v["nominal_reject_count"],
                "full_promotion_count": v["full_promotion_count"],
                "wall_seconds": v["wall_seconds"],
            }
            for k, v in env_results.items()
        },
        "n_pass": sum(1 for v in env_results.values() if v["verdict"] == "PASS"),
        "n_hold": sum(1 for v in env_results.values() if v["verdict"] == "HOLD"),
        "n_fail": sum(1 for v in env_results.values() if v["verdict"] == "FAIL"),
        "p1_verdict": p1_verdict,
        "p2_unblinding_authorized": bool(p1_verdict == "CALIBRATION_PASS"),
        "wall_seconds": round(wall_s, 4),
        "parent_cpu_seconds": round(cpu_s, 4),
        "children_cpu_seconds": round(children_cpu_s, 4),
        "total_cpu_seconds": round(total_cpu_s, 4),
        "total_cpu_core_hours": round(total_cpu_s / 3600.0, 6),
        "peak_rss_bytes": _rss_bytes(),
        "audit_summary": AUDIT_CONTROLLER.summary(),
    }
    out_doc["calibration_content_sha256"] = canonical_hash(out_doc["all_environments_summary"])

    out_path = SANDBOX_DIR / "evidence" / "p1_calibration_n3v3.json"
    out_path.write_text(json.dumps(out_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "seq": 3,
                    "stage": "P1_CALIBRATION_N3V3_2000",
                    "timestamp_utc": out_doc["completed_at_utc"],
                    "wall_seconds": out_doc["wall_seconds"],
                    "total_cpu_seconds": out_doc["total_cpu_seconds"],
                    "peak_rss_bytes": out_doc["peak_rss_bytes"],
                    "status": p1_verdict,
                    "n_pass": out_doc["n_pass"],
                    "n_hold": out_doc["n_hold"],
                    "n_fail": out_doc["n_fail"],
                },
                sort_keys=True,
                ensure_ascii=False,
            )
            + "\n"
        )

    print(
        json.dumps(
            {
                "p1_verdict": p1_verdict,
                "n_pass": out_doc["n_pass"],
                "n_hold": out_doc["n_hold"],
                "n_fail": out_doc["n_fail"],
                "wall_seconds": out_doc["wall_seconds"],
                "total_cpu_core_hours": out_doc["total_cpu_core_hours"],
            },
            indent=2,
            sort_keys=True,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
