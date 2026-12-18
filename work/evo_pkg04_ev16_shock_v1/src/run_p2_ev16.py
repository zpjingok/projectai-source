"""Stage P2 step 2a: walk-forward outer forecasts (2020..2023) for Package 04 / EV16.

HARD GATES (checked BEFORE any full-pool read):
  1. evidence/p1_calibration_ev16.json p1_verdict == CALIBRATION_PASS & p2_unblinding_authorized == True.
  2. runs/evolution_ledger.jsonl contains EV16_PRE_REGISTERED (trial_id 421) with byte-exact prefixes.
Per outer year v, Y columns are PHYSICALLY masked (-999) for every row with year >= v before any fit.
Writes d_only_local/ev16_outer_forecasts.parquet + evidence/forecasts_manifest_ev16.json.
Computes ZERO outer scores.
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
from typing import Any, Dict, List, Tuple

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
POOL_REL = ec.U20_REL + "/d_only_local/u20_mother_pool.parquet"

# (arm, task, target, tag)
ARM_SPECS: List[Tuple[str, str, str, str]] = [
    ("B_shock", "G2", "y_fp_4state", "B_shock"),
    ("C_shock", "G2", "y_fp_4state", "C_shock"),
    ("C_shock_5m_only", "G2", "y_fp_4state", "C_shock_5m_only"),
    ("C_shock_pre_only", "G2", "y_fp_4state", "C_shock_pre_only"),
    ("B_shock_no_clock", "G2", "y_fp_4state", "B_shock_no_clock"),
    ("C_shock_no_clock", "G2", "y_fp_4state", "C_shock_no_clock"),
    ("B_shock", "G1", "y_d8_ge_1p5", "B_shock_d8_diag"),
    ("C_shock", "G1", "y_d8_ge_1p5", "C_shock_d8_diag"),
]

_W: Dict[str, Any] = {}


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _worker_init(parent_pid: int) -> None:
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=ec.SANDBOX_REL, proc_tag="run_p2_worker_ev16", is_subprocess=True,
        parent_os_pid=parent_pid, allowed_parquet_rels=(), allowed_metadata_rels=(POOL_REL,),
        allowed_static_readonly_rels=(), allowed_subprocess_scripts=(), allow_subprocess_spawn=False,
        mode="production",
    )
    import pandas as pd
    import ev16_models as em
    df = pd.read_parquet(REPO_ROOT / POOL_REL)
    srows = pd.read_parquet(SANDBOX_DIR / "d_only_local/ev16_shock_rows.parquet")
    _W["data"] = em.load_shock_model_data(df, srows)


def _run_arm(spec: Tuple[str, str, str, str]) -> Dict[str, Any]:
    import numpy as np
    import ev16_models as em
    arm, task, target, tag = spec
    data = _W["data"]
    n = len(data["row_uid"])
    P = np.full((n, 4) if task == "G2" else n, np.nan)
    audits = {}
    q80_by_year = {}
    for v in ec.OUTER_VAL_YEARS:
        y = data[target].copy()
        y[data["year"] >= v] = -999  # physical outer masking BEFORE fit / CV / calibration
        r = em.wf_fit_predict_shock(data, arm, task, v, y)
        P[r["va_mask"]] = r["prob"]
        audits[str(v)] = r["audit"]
        if r["q80_oof_threshold"] is not None:
            q80_by_year[str(v)] = float(r["q80_oof_threshold"])
    part = SANDBOX_DIR / "evidence" / "trace_parts" / ("ev16_%s.jsonl" % tag)
    part.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_CONTROLLER.dump_trace_jsonl(part, append=False)
    AUDIT_CONTROLLER.events.clear()
    return {
        "arm": arm, "task": task, "target": target, "tag": tag, "P": P,
        "audits": audits, "q80_by_year": q80_by_year, "worker_audit_summary": AUDIT_CONTROLLER.summary(),
    }


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    p1 = json.loads((SANDBOX_DIR / "evidence/p1_calibration_ev16.json").read_text(encoding="utf-8"))
    if p1.get("p1_verdict") != "CALIBRATION_PASS" or not p1.get("p2_unblinding_authorized"):
        raise SystemExit("HARD GATE BLOCKED P2: P1 verdict " + str(p1.get("p1_verdict")))
    appends = json.loads((SANDBOX_DIR / "evidence/ledger_appends.json").read_text(encoding="utf-8"))["appends"]
    if not any(e["kind"] == "EV16_PRE_REGISTERED" for e in appends):
        raise SystemExit("HARD GATE BLOCKED P2: no EV16_PRE_REGISTERED row")
    raw = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    if hashlib.sha256(raw[: ec.LEDGER_PRE_CP3_BYTES]).hexdigest() != ec.LEDGER_PRE_CP3_SHA256 or \
            hashlib.sha256(raw[: ec.LEDGER_PRE_3C_BYTES]).hexdigest() != ec.LEDGER_PRE_3C_SHA256:
        raise SystemExit("ledger prefix mismatch")
    if not any(json.loads(ln).get("kind") == "EV16_PRE_REGISTERED" for ln in raw.decode("utf-8").splitlines()[329:]):
        raise SystemExit("HARD GATE BLOCKED P2: EV16_PRE_REGISTERED not in ledger")
    if _sha(REPO_ROOT / POOL_REL) != ec.U20_MOTHER_POOL_SHA256:
        raise SystemExit("mother pool SHA mismatch")

    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=ec.SANDBOX_REL, proc_tag="run_p2_parent_ev16", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(POOL_REL,),
        allowed_static_readonly_rels=(), allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"),
        allow_subprocess_spawn=True, mode="production",
    )
    import numpy as np
    import pandas as pd

    spawn = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn, initializer=_worker_init, initargs=(os.getpid(),)) as ex:
        results = list(ex.map(_run_arm, ARM_SPECS))

    srows = pd.read_parquet(SANDBOX_DIR / "d_only_local/ev16_shock_rows.parquet")
    df_p = pd.read_parquet(
        REPO_ROOT / POOL_REL,
        columns=["row_uid", "symbol", "contract_id", "year", "open_ts", "close_ts", "side",
                 "d10_block_32_uid", "sync_30d_block_id", "symbol_30d_block_key"],
    )
    df_s = df_p.set_index("row_uid").loc[srows["row_uid"].to_numpy()].reset_index()

    first = results[0]["P"]
    outer = np.isfinite(first) if first.ndim == 1 else np.all(np.isfinite(first), axis=1)
    out = {c: df_s[c].to_numpy()[outer] for c in df_s.columns}
    audits = {}
    q80_thresholds = {}
    for r in results:
        P = r["P"]
        ok = np.isfinite(P) if P.ndim == 1 else np.all(np.isfinite(P), axis=1)
        if not bool(np.array_equal(ok, outer)):
            raise RuntimeError("outer row set differs across arms: " + r["tag"])
        if r["task"] == "G1":
            out["p_%s_g1" % r["tag"]] = P[outer]
            q80_thresholds[r["tag"]] = r["q80_by_year"]
        else:
            for c in range(4):
                out["p_%s_g2_c%d" % (r["tag"], c)] = P[outer, c]
        audits["%s|%s|%s" % (r["tag"], r["task"], r["target"])] = r["audits"]

    fdf = pd.DataFrame(out)
    fpath = SANDBOX_DIR / "d_only_local/ev16_outer_forecasts.parquet"
    fdf.to_parquet(fpath, index=False, compression="snappy")
    fsha = _sha(fpath)

    # Merge worker trace parts deterministically and remove trace_parts dir cleanly
    trace = SANDBOX_DIR / "evidence/file_access_trace.jsonl"
    tp_dir = SANDBOX_DIR / "evidence/trace_parts"
    parts = sorted(tp_dir.glob("ev16_*.jsonl"))
    with trace.open("a", encoding="utf-8") as fo:
        for p in parts:
            fo.write(p.read_text(encoding="utf-8"))
    for p in parts:
        p.unlink()
    if tp_dir.exists() and not any(tp_dir.iterdir()):
        tp_dir.rmdir()
    AUDIT_CONTROLLER.dump_trace_jsonl(trace, append=True)

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime
    man = {
        "schema_version": "EV16_OUTER_FORECASTS_MANIFEST_V1",
        "card": "EV16",
        "sealed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mother_pool_sha256": ec.U20_MOTHER_POOL_SHA256,
        "p1_verdict": p1["p1_verdict"],
        "outer_scores_computed_in_step2a": False,
        "outer_y_masking": "y[year >= v] = -999 before every fit / CV / calibration of outer fold v",
        "forecasts_parquet": {
            "path": ec.SANDBOX_REL + "/d_only_local/ev16_outer_forecasts.parquet",
            "rows": int(len(fdf)),
            "columns": list(fdf.columns),
            "sha256": fsha,
            "gitignored": True,
        },
        "arms": [list(s) for s in ARM_SPECS],
        "q80_oof_thresholds_by_year": q80_thresholds,
        "fold_audits": audits,
        "worker_audit_summaries": [r["worker_audit_summary"] for r in results],
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "total_cpu_seconds": round(cpu, 3),
        "peak_rss_bytes_parent": int(ru1.ru_maxrss),
        "peak_rss_bytes_children_max": int(ruc.ru_maxrss),
        "audit_summary": AUDIT_CONTROLLER.summary(),
    }
    (SANDBOX_DIR / "evidence/forecasts_manifest_ev16.json").write_text(json.dumps(man, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "seq": 4, "stage": "P2_STEP2A_FORECASTS_EV16", "status": "FORECASTS_SEALED_OK",
            "timestamp_utc": man["sealed_at_utc"], "wall_seconds": man["wall_seconds"],
            "total_cpu_seconds": man["total_cpu_seconds"], "forecasts_sha256": fsha, "outer_rows": int(len(fdf)),
        }, sort_keys=True) + "\n")
    print(json.dumps({
        "card": "EV16", "status": "FORECASTS_SEALED_OK", "outer_rows": int(len(fdf)),
        "sha256": fsha, "wall_seconds": man["wall_seconds"],
    }, indent=2))


if __name__ == "__main__":
    main()
