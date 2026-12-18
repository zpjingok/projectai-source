"""Stage P1 formal Control-N3_v3 calibration (N = 2,000, seed_root = 20261216) for Package 04 / EV16 (G2).

Runs all 9 coherent synthetic 4-state OHLC shock-bar environments:
  N0, N1, N2, N2_step, N3, N4, P1_delta (+0.020), P1_2delta (+0.040), P2_neg_ctrl.
Physically blind to >= 1577836800 Y (never opens u20_mother_pool.parquet).
HARD GATE: P2 is ONLY authorized if p1_verdict == CALIBRATION_PASS (9/9 PASS).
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
from typing import Any, Dict

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_k] = "1"

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.data import require_repo_root  # noqa: E402
from core_v2.guards import AUDIT_CONTROLLER, install_runtime_audit_hook  # noqa: E402
import ev16_core as ec  # noqa: E402

REPO_ROOT = require_repo_root()


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=ec.SANDBOX_REL, proc_tag="run_p1_ev16", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(), allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"), allow_subprocess_spawn=True,
        mode="production",
    )
    import ev16_p1_engine as pe

    p0 = json.loads((SANDBOX_DIR / "evidence/p0_blind_precheck.json").read_text(encoding="utf-8"))
    if p0.get("p0_verdict") != "P0_BLIND_PRECHECK_PASS":
        raise SystemExit("HARD GATE: P0 did not pass")
    cals = p0["p1_signal_gamma_calibrations"]
    plan = [
        ("EV16_G2_N0", 0.0),
        ("EV16_G2_N1", 0.0),
        ("EV16_G2_N2", 0.0),
        ("EV16_G2_N2_step", 0.0),
        ("EV16_G2_N3", 0.0),
        ("EV16_G2_N4", 0.0),
        ("EV16_G2_P1_delta", float(cals["EV16_delta_0p020"]["calibrated_gamma"])),
        ("EV16_G2_P1_2delta", float(cals["EV16_2delta_0p040"]["calibrated_gamma"])),
        ("EV16_G2_P2_neg_ctrl", 0.0),
    ]

    res: Dict[str, Any] = {}
    spawn = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn) as ex:
        for env, g in plan:
            te = time.perf_counter()
            r = pe.run_env(env, ec.P1_N_ROUNDS, g, ex, seed_root=ec.SEED_ROOT)
            r["wall_seconds"] = round(time.perf_counter() - te, 3)
            res[env] = r
            print(
                "[P1 EV16] %-22s verdict=%-4s nom=%4d promo=%4d dMacro=%+.4f BS=%+.4f wall=%.1fs" % (
                    env, r["verdict"], r["nominal_reject_count"], r["full_promotion_count"],
                    r["mean_delta_macro_ovr_auc"], r["mean_brier_skill"], r["wall_seconds"],
                ),
                flush=True,
            )

    verdicts = [v["verdict"] for v in res.values()]
    p1v = "CALIBRATION_FAIL" if "FAIL" in verdicts else ("CALIBRATION_HOLD" if any(v != "PASS" for v in verdicts) else "CALIBRATION_PASS")
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    doc = {
        "schema_version": "EV16_P1_CALIBRATION_N3V3_V1",
        "card": "EV16",
        "seed_root": ec.SEED_ROOT,
        "n_rounds_per_env": ec.P1_N_ROUNDS,
        "outer_y_physically_blinded_verified": True,
        "max_workers_used": 4,
        "environments": res,
        "all_environments_summary": {
            k: {
                "verdict": v["verdict"],
                "nominal_reject_count": v["nominal_reject_count"],
                "full_promotion_count": v["full_promotion_count"],
                "wall_seconds": v["wall_seconds"],
            }
            for k, v in res.items()
        },
        "n_pass": verdicts.count("PASS"),
        "n_hold": sum(1 for v in verdicts if v not in ("PASS", "FAIL")),
        "n_fail": verdicts.count("FAIL"),
        "p1_verdict": p1v,
        "p2_unblinding_authorized": p1v == "CALIBRATION_PASS",
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "total_cpu_seconds": round(cpu, 3),
        "total_cpu_core_hours": round(cpu / 3600.0, 6),
        "peak_rss_bytes": int(ru1.ru_maxrss),
        "audit_summary": AUDIT_CONTROLLER.summary(),
    }
    doc["calibration_content_sha256"] = ec.canonical_hash(doc["all_environments_summary"])
    (SANDBOX_DIR / "evidence/p1_calibration_ev16.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "seq": 3, "stage": "P1_CALIBRATION_EV16_N2000", "status": p1v,
            "timestamp_utc": doc["completed_at_utc"], "wall_seconds": doc["wall_seconds"],
            "total_cpu_seconds": doc["total_cpu_seconds"], "n_pass": doc["n_pass"],
            "n_hold": doc["n_hold"], "n_fail": doc["n_fail"],
        }, sort_keys=True) + "\n")
    print(json.dumps({
        "card": "EV16", "p1_verdict": p1v, "n_pass": doc["n_pass"], "n_hold": doc["n_hold"],
        "n_fail": doc["n_fail"], "wall_seconds": doc["wall_seconds"],
    }, indent=2))


if __name__ == "__main__":
    main()
