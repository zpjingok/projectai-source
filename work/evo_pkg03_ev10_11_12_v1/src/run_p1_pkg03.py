"""Stage P1 formal Control-N3_v3 calibration (N = 2,000, seed_root = 20261216) for one Package-03 card.

  --card EV10 : 11 G1 environments (v3A, v3B on real <= 2019 B0/B1; N0..N4, N2_step, P1_delta, P1_2delta, P2_neg_ctrl)
  --card EV11 : 9 G2 coherent-synthetic environments (N0..N4, N2_step, P1_delta, P1_2delta, P2_neg_ctrl)

Physically blind to >= 1577836800 Y. CALIBRATION_PASS iff every environment passes its binding Wilson gate.
"""
from __future__ import annotations

import argparse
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
import pkg03_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()
BLIND_REL = pc.U20_REL + "/d_only_local/u20_features_and_train_y.parquet"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True, choices=["EV10", "EV11"])
    args = ap.parse_args()
    card = args.card
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="run_p1_pkg03_" + card, is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(BLIND_REL,), allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"), allow_subprocess_spawn=True,
        mode="production",
    )
    import numpy as np
    import pandas as pd
    import pkg03_models as pm
    import pkg03_p1_engine as pe

    p0 = json.loads((SANDBOX_DIR / "evidence/p0_blind_precheck.json").read_text(encoding="utf-8"))
    if p0.get("p0_verdict") != "P0_BLIND_PRECHECK_PASS":
        raise RuntimeError("P0 not passed")
    cals = p0["p1_signal_gamma_calibrations"]
    ctx = None
    if card == "EV10":
        df = pd.read_parquet(REPO_ROOT / BLIND_REL)
        rows = pd.read_parquet(SANDBOX_DIR / "d_only_local/pkg03_rows.parquet")
        data = pm.load_model_data(df, rows)
        outer = data["close_ts"] >= pc.P_TRAIN_END_SHANGHAI_EXCLUSIVE
        assert bool(np.all(data["y_clean_adv"][outer] == -999)) and bool(np.all(data["y_fp_4state"][outer] == -999))
        icc = p0["real_train_le2019_b0_residual_icc"]
        ctx = pe.prepare_ev10_real_context(data, icc["block_32"]["icc_clipped_nonneg"], icc["sync_30d"]["icc_clipped_nonneg"])
        plan = [("EV10_G1_v3A", 0.0), ("EV10_G1_v3B", 0.0), ("EV10_G1_N0", 0.0), ("EV10_G1_N1", 0.0), ("EV10_G1_N2", 0.0),
                ("EV10_G1_N2_step", 0.0), ("EV10_G1_N3", 0.0), ("EV10_G1_N4", 0.0),
                ("EV10_G1_P1_delta", cals["EV10_delta_0p015"]["calibrated_gamma"]),
                ("EV10_G1_P1_2delta", cals["EV10_2delta_0p030"]["calibrated_gamma"]), ("EV10_G1_P2_neg_ctrl", 0.0)]
    else:
        plan = [("EV11_G2_N0", 0.0), ("EV11_G2_N1", 0.0), ("EV11_G2_N2", 0.0), ("EV11_G2_N2_step", 0.0), ("EV11_G2_N3", 0.0),
                ("EV11_G2_N4", 0.0), ("EV11_G2_P1_delta", cals["EV11_delta_0p020"]["calibrated_gamma"]),
                ("EV11_G2_P1_2delta", cals["EV11_2delta_0p040"]["calibrated_gamma"]), ("EV11_G2_P2_neg_ctrl", 0.0)]
    res: Dict[str, Any] = {}
    spawn = mp.get_context("spawn")
    kw = {"initializer": pe.worker_init_real, "initargs": (ctx,)} if ctx is not None else {}
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn, **kw) as ex:
        for env, g in plan:
            te = time.perf_counter()
            r = pe.run_env(env, pc.P1_N_ROUNDS, g, ex)
            r["wall_seconds"] = round(time.perf_counter() - te, 3)
            if env == "EV10_G1_v3A":
                vw = float(ctx["valid_weight_ratio"])
                ok = vw >= 0.80 and abs(r["mean_delta_auc"]) <= 0.003 and abs(r["median_delta_auc"]) <= 0.003
                r["v3A_exchangeable_audit"] = {"valid_weight_ratio": vw, "abs_mean_le_0p003": abs(r["mean_delta_auc"]) <= 0.003,
                                               "abs_median_le_0p003": abs(r["median_delta_auc"]) <= 0.003, "all_passed": ok}
                if not ok and r["verdict"] == "PASS":
                    r["verdict"] = "HOLD"
            res[env] = r
            print("[P1 %s] %-22s verdict=%-4s nom=%4d promo=%4d wall=%.1fs" % (card, env, r["verdict"], r["nominal_reject_count"],
                                                                             r["full_promotion_count"], r["wall_seconds"]), flush=True)
    verdicts = [v["verdict"] for v in res.values()]
    p1v = "CALIBRATION_FAIL" if "FAIL" in verdicts else ("CALIBRATION_HOLD" if any(v != "PASS" for v in verdicts) else "CALIBRATION_PASS")
    ru1 = resource.getrusage(resource.RUSAGE_SELF); ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    doc = {
        "schema_version": "PKG03_P1_CALIBRATION_N3V3_V1", "card": card, "seed_root": pc.SEED_ROOT, "n_rounds_per_env": pc.P1_N_ROUNDS,
        "outer_y_physically_blinded_verified": True, "max_workers_used": 4, "environments": res,
        "all_environments_summary": {k: {"verdict": v["verdict"], "nominal_reject_count": v["nominal_reject_count"],
                                         "full_promotion_count": v["full_promotion_count"], "wall_seconds": v["wall_seconds"]} for k, v in res.items()},
        "n_pass": verdicts.count("PASS"), "n_hold": sum(1 for v in verdicts if v not in ("PASS", "FAIL")), "n_fail": verdicts.count("FAIL"),
        "p1_verdict": p1v, "p2_unblinding_authorized": p1v == "CALIBRATION_PASS",
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "wall_seconds": round(time.perf_counter() - t0, 3), "total_cpu_seconds": round(cpu, 3), "total_cpu_core_hours": round(cpu / 3600.0, 6),
        "peak_rss_bytes": int(ru1.ru_maxrss), "audit_summary": AUDIT_CONTROLLER.summary(),
    }
    doc["calibration_content_sha256"] = pc.canonical_hash(doc["all_environments_summary"])
    (SANDBOX_DIR / ("evidence/p1_calibration_%s.json" % card.lower())).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"seq": 3, "stage": "P1_CALIBRATION_%s_N2000" % card, "status": p1v, "timestamp_utc": doc["completed_at_utc"],
                            "wall_seconds": doc["wall_seconds"], "total_cpu_seconds": doc["total_cpu_seconds"], "n_pass": doc["n_pass"],
                            "n_hold": doc["n_hold"], "n_fail": doc["n_fail"]}, sort_keys=True) + "\n")
    print(json.dumps({"card": card, "p1_verdict": p1v, "n_pass": doc["n_pass"], "n_hold": doc["n_hold"], "n_fail": doc["n_fail"],
                      "wall_seconds": doc["wall_seconds"]}, indent=1))


if __name__ == "__main__":
    main()
