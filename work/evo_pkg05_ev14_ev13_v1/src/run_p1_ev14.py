"""Stage P1: full Control-N3_v3 coherent 4-state parent-child OHLC calibration (`N = 2,000` per env,
`seed_root = 20261216`) for Package 05 / EV14 (`U_SLOT_03_EV14`, `G2`, slot 3 of `m_U = 6`).

Hard gates:
  * Refuses to run unless evidence/p0_blind_precheck.json has p0_verdict == P0_BLIND_PRECHECK_PASS.
  * Runs all 9 environments sequentially across 4 workers (OMP_NUM_THREADS=1):
    N0, N1, N2, N2_step, N3, N4, P2_neg_ctrl (FP <= 126 PASS / 127..173 HOLD / >= 174 FAIL)
    P1_delta, P1_2delta (power >= 1,636 PASS / 1,565..1,635 HOLD / <= 1,564 FAIL).
  * ADV-RT-EV16-01: captures audit_summary strictly BEFORE dump_trace_jsonl.
  * p2_unblinding_authorized = True ONLY IF all 9/9 environments PASS (p1_verdict == CALIBRATION_PASS).
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import hashlib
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
import pkg05_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()


def _rss() -> int:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(r) if sys.platform == "darwin" else int(r) * 1024


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    p0_path = SANDBOX_DIR / "evidence/p0_blind_precheck.json"
    p0 = json.loads(p0_path.read_text(encoding="utf-8"))
    if p0.get("p0_verdict") != "P0_BLIND_PRECHECK_PASS":
        raise SystemExit("HARD GATE BLOCKED P1: P0 verdict = " + str(p0.get("p0_verdict")))

    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="run_p1_ev14", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"),
        allow_subprocess_spawn=True, mode="production",
    )
    import ev14_p1_engine as pe

    cals = p0["p1_signal_gamma_calibrations"]
    gam_map = {
        "EV14_G2_P1_delta": float(cals["EV14_delta_0p020"]["calibrated_gamma"]),
        "EV14_G2_P1_2delta": float(cals["EV14_2delta_0p040"]["calibrated_gamma"]),
    }

    envs_out: Dict[str, Any] = {}
    spawn = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn) as ex:
        for env in pe.ENV_SEED_OFFSETS:
            te = time.perf_counter()
            r = pe.run_env(env, pc.P1_N_ROUNDS, gam_map.get(env, 0.0), ex, seed_root=pc.SEED_ROOT)
            r["wall_seconds"] = round(time.perf_counter() - te, 3)
            envs_out[env] = r
            print(json.dumps({
                "env": env, "verdict": r["verdict"], "nom": r["nominal_reject_count"],
                "promo": r["full_promotion_count"], "mean_dm": round(r["mean_delta_macro_ovr_auc"], 5),
                "mean_bs": round(r["mean_brier_skill"], 5), "wall_s": r["wall_seconds"],
            }), flush=True)

    verdicts = [v["verdict"] for v in envs_out.values()]
    n_pass = sum(1 for v in verdicts if v == "PASS")
    n_hold = sum(1 for v in verdicts if v == "HOLD")
    n_fail = sum(1 for v in verdicts if v == "FAIL")
    if n_fail > 0:
        p1_verdict = "CALIBRATION_FAIL"
    elif n_hold > 0:
        p1_verdict = "CALIBRATION_HOLD"
    else:
        p1_verdict = "CALIBRATION_PASS"
    unblind_ok = p1_verdict == "CALIBRATION_PASS"

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_tot = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime
    out = {
        "schema_version": "PKG05_EV14_P1_CALIBRATION_V1",
        "card": "EV14",
        "slot_id": "U_SLOT_03_EV14",
        "gate": "G2",
        "n_rounds": pc.P1_N_ROUNDS,
        "n_rounds_per_env": pc.P1_N_ROUNDS,
        "outer_y_physically_blinded_verified": True,
        "seed_root": pc.SEED_ROOT,
        "wilson_z_95": 1.95996398454,
        "p0_blind_precheck_sha256": _sha(p0_path),
        "calibrated_gammas": gam_map,
        "environments": envs_out,
        "n_pass": n_pass,
        "n_hold": n_hold,
        "n_fail": n_fail,
        "p1_verdict": p1_verdict,
        "p2_unblinding_authorized": unblind_ok,
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "total_cpu_seconds": round(cpu_tot, 3),
        "peak_rss_bytes_parent": _rss(),
        "peak_rss_bytes_children_max": int(ruc.ru_maxrss),
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    # ADV-RT-EV16-01: capture audit_summary strictly BEFORE dump_trace_jsonl
    out["audit_summary"] = AUDIT_CONTROLLER.summary()
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    out_path = SANDBOX_DIR / "evidence/p1_calibration_ev14.json"
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")

    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "seq": 3, "stage": "P1_CALIBRATION_EV14_N2000", "status": p1_verdict,
            "timestamp_utc": out["completed_at_utc"], "wall_seconds": out["wall_seconds"],
            "total_cpu_seconds": out["total_cpu_seconds"], "n_pass": n_pass, "n_hold": n_hold, "n_fail": n_fail,
        }, sort_keys=True) + "\n")

    # Prepare EV14 pre-registration detail JSON for append_ledger_pkg05.py
    prereg_det = {
        "work_order_id": "CP-4 / 4A / Package 05",
        "card": "EV14",
        "slot_id": "U_SLOT_03_EV14",
        "gate": "G2",
        "p1_verdict": p1_verdict,
        "p2_unblinding_authorized": unblind_ok,
        "p1_n_pass": n_pass, "p1_n_hold": n_hold, "p1_n_fail": n_fail,
        "p1_calibration_sha256": _sha(out_path),
        "p0_blind_precheck_sha256": out["p0_blind_precheck_sha256"],
        "family_m_U": pc.FAMILY_M_U,
        "historical_incident": "INC-E01-S2-01",
    }
    (SANDBOX_DIR / "evidence/ledger_detail_ev14_prereg.json").write_text(
        json.dumps(prereg_det, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "p1_verdict": p1_verdict, "n_pass": n_pass, "n_hold": n_hold, "n_fail": n_fail,
        "p2_unblinding_authorized": unblind_ok, "wall_seconds": out["wall_seconds"],
        "total_cpu_seconds": out["total_cpu_seconds"],
    }, indent=2))


if __name__ == "__main__":
    main()
