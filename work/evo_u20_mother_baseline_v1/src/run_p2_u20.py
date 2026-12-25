"""Stage `P2` Step 2a — Walk-Forward Outer Forecast Generator (`src/run_p2_u20.py`).

HARD GATES BEFORE RUNNING:
  1. `evidence/p1_calibration_n3v3.json["p1_verdict"] == "CALIBRATION_PASS"`.
  2. `runs/evolution_ledger.jsonl` has `U20 PRE_REGISTERED` (`trial_id=411`) already appended
     with pre-CP-3 prefix (lines 1..319, 212,541 B) verified unchanged.

Fits `V0`, `V1`, `U1` (`G1` binary CLEAN_ADVANCE + `G2` 4-state multinomial softmax) strictly
walk-forward across `v in {2020, 2021, 2022, 2023}`:
  - For each outer year `v`, physically masks `y[year >= v] = -999` BEFORE fitting/CV/calibration!
  - Enforces H32+4 same-contract purge AND whole-cluster `block_32` non-splitting (`ADV-01C-RT-03`).
  - Saves ONLY outer forecasts to `d_only_local/u20_outer_forecasts.parquet` and seals SHA-256 into
    `evidence/forecasts_manifest.json`. Computes ZERO outer evaluation scores!
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict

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
    LEDGER_PRE_CP3_BYTES,
    LEDGER_PRE_CP3_SHA256,
    OUTER_VAL_YEARS,
    sha256_file,
)


def _rss_bytes() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    # Check hard gates BEFORE importing numpy/pandas or opening mother pool
    p1_doc = json.loads((SANDBOX_DIR / "evidence" / "p1_calibration_n3v3.json").read_text(encoding="utf-8"))
    if p1_doc.get("p1_verdict") != "CALIBRATION_PASS" or not p1_doc.get("p2_unblinding_authorized"):
        raise RuntimeError("HARD GATE BLOCKED P2: P1 verdict is " + str(p1_doc.get("p1_verdict")))

    # Verify runs/evolution_ledger.jsonl has pre-CP-3 prefix intact + trial_id=411 PRE_REGISTERED
    ledger_path = REPO_ROOT / "runs/evolution_ledger.jsonl"
    raw_ledger = ledger_path.read_bytes()
    if hashlib.sha256(raw_ledger[:LEDGER_PRE_CP3_BYTES]).hexdigest() != LEDGER_PRE_CP3_SHA256:
        raise RuntimeError("runs/evolution_ledger.jsonl pre-CP-3 prefix SHA-256 mismatch!")
    lines = raw_ledger.decode("utf-8").splitlines()
    has_411 = False
    for ln in lines[319:]:
        rec = json.loads(ln)
        if int(rec.get("trial_id", -1)) == 411 and rec.get("status") == "PRE_REGISTERED":
            has_411 = True
    if not has_411:
        raise RuntimeError("HARD GATE BLOCKED P2: U20 PRE_REGISTERED (trial_id=411) not found in evolution_ledger.jsonl!")

    install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel="work/evo_u20_mother_baseline_v1",
        proc_tag="run_p2_u20_step2a_forecasts",
        is_subprocess=False,
        parent_os_pid=os.getpid(),
        allowed_parquet_rels=(),
        allowed_metadata_rels=(),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=(),
        allow_subprocess_spawn=False,
        mode="production",
    )

    import numpy as np  # noqa: E402
    import pandas as pd  # noqa: E402

    from u20_models_np import walk_forward_fit_predict  # noqa: E402
    from u20_p1_engine import dataframe_to_model_arrays  # noqa: E402

    mp_pq = SANDBOX_DIR / "d_only_local" / "u20_mother_pool.parquet"
    mp_manifest = json.loads((SANDBOX_DIR / "evidence" / "mother_pool_manifest.json").read_text(encoding="utf-8"))
    exp_mp_sha = mp_manifest["worker_result"]["mother_pool_parquet"]["sha256"]
    if sha256_file(mp_pq) != exp_mp_sha:
        raise RuntimeError("Mother pool SHA-256 mismatch!")

    df = pd.read_parquet(mp_pq)
    data = dataframe_to_model_arrays(df)
    n_total = len(data["row_uid"])
    years = data["year"]

    # Storage for outer predictions (rows where year in 2020..2023 & scorable)
    preds: Dict[str, np.ndarray] = {}
    fold_audits: Dict[str, Any] = {}

    for model_name in ("V0", "V1", "U1"):
        for task in ("G1", "G2"):
            key = f"{model_name}_{task}"
            fold_audits[key] = {}
            if task == "G1":
                full_p = np.full(n_total, np.nan, dtype=np.float64)
                full_z = np.full(n_total, np.nan, dtype=np.float64)
            else:
                full_p = np.full((n_total, 4), np.nan, dtype=np.float64)
                full_z = np.full((n_total, 4), np.nan, dtype=np.float64)

            # Fit fold-by-fold with explicit physical masking of y[year >= v_yr] = -999!
            for v_yr in OUTER_VAL_YEARS:
                masked_data = dict(data)
                mask_future = years >= v_yr
                y_g1_m = data["y_clean_adv"].copy()
                y_g2_m = data["y_fp_4state"].copy()
                y_g1_m[mask_future] = -999
                y_g2_m[mask_future] = -999
                masked_data["y_clean_adv"] = y_g1_m
                masked_data["y_fp_4state"] = y_g2_m

                wf = walk_forward_fit_predict(
                    masked_data, model_name, task, val_years=(v_yr,), inner_start_year=2018
                )
                fold_audits[key][str(v_yr)] = wf["fold_audit"][str(v_yr)]
                va_idx = np.isfinite(wf["prob"]) if task == "G1" else np.all(np.isfinite(wf["prob"]), axis=1)
                full_p[va_idx] = wf["prob"][va_idx]
                full_z[va_idx] = wf["raw_logit"][va_idx]

            if task == "G1":
                preds[f"p_{model_name}_g1"] = full_p
                preds[f"z_{model_name}_g1"] = full_z
            else:
                for c in range(4):
                    preds[f"p_{model_name}_g2_c{c}"] = full_p[:, c]
                    preds[f"z_{model_name}_g2_c{c}"] = full_z[:, c]

    # Filter strictly to outer scorable rows (2020..2023, complete window, non-straddling block_32)
    outer_scorable = np.isfinite(preds["p_U1_g1"])
    assert bool(np.all(np.isin(years[outer_scorable], OUTER_VAL_YEARS)))
    for k, arr in preds.items():
        assert bool(np.all(np.isfinite(arr[outer_scorable]))), f"Non-finite forecast in {k}"

    # Build clean forecast table (ZERO outcome columns!)
    out_dict: Dict[str, Any] = {
        "row_uid": data["row_uid"][outer_scorable],
        "symbol": df.loc[outer_scorable, "symbol"].to_numpy(),
        "contract_id": df.loc[outer_scorable, "contract_id"].to_numpy(),
        "year": years[outer_scorable],
        "open_ts": data["open_ts"][outer_scorable],
        "close_ts": data["close_ts"][outer_scorable],
        "side": data["side"][outer_scorable],
        "d10_block_32_uid": data["d10_block_32_uid"][outer_scorable],
        "sync_30d_block_id": data["sync_30d_block_id"][outer_scorable],
        "symbol_30d_block_key": df.loc[outer_scorable, "symbol_30d_block_key"].to_numpy(),
    }
    for k, arr in sorted(preds.items()):
        out_dict[k] = arr[outer_scorable]

    df_fc = pd.DataFrame(out_dict)
    fc_pq = SANDBOX_DIR / "d_only_local" / "u20_outer_forecasts.parquet"
    df_fc.to_parquet(fc_pq, index=False, compression="snappy")
    fc_sha = sha256_file(fc_pq)

    wall_s = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)

    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence" / "file_access_trace.jsonl", append=True)

    fc_manifest = {
        "schema_version": "U20_OUTER_FORECASTS_MANIFEST_V1",
        "sealed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mother_pool_sha256": exp_mp_sha,
        "p1_calibration_verdict": p1_doc["p1_verdict"],
        "outer_scores_computed_in_step2a": False,
        "forecasts_parquet": {
            "path": "work/evo_u20_mother_baseline_v1/d_only_local/u20_outer_forecasts.parquet",
            "rows": int(len(df_fc)),
            "columns": list(df_fc.columns),
            "size_bytes": int(fc_pq.stat().st_size),
            "sha256": fc_sha,
            "gitignored": True,
        },
        "models_fitted": ["V0_G1", "V1_G1", "U1_G1", "V0_G2", "V1_G2", "U1_G2"],
        "fold_audits": fold_audits,
        "wall_seconds": round(wall_s, 4),
        "cpu_seconds": round(cpu_s, 4),
        "peak_rss_bytes": _rss_bytes(),
        "audit_summary": AUDIT_CONTROLLER.summary(),
    }
    (SANDBOX_DIR / "evidence" / "forecasts_manifest.json").write_text(
        json.dumps(fc_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "seq": 4,
                    "stage": "P2_STEP2A_OUTER_FORECASTS_SEALED",
                    "timestamp_utc": fc_manifest["sealed_at_utc"],
                    "wall_seconds": fc_manifest["wall_seconds"],
                    "cpu_seconds": fc_manifest["cpu_seconds"],
                    "peak_rss_bytes": fc_manifest["peak_rss_bytes"],
                    "status": "FORECASTS_SEALED_OK",
                    "forecasts_sha256": fc_sha,
                    "outer_rows": int(len(df_fc)),
                },
                sort_keys=True,
                ensure_ascii=False,
            )
            + "\n"
        )

    print(
        json.dumps(
            {
                "status": "FORECASTS_SEALED_OK",
                "outer_rows": int(len(df_fc)),
                "forecasts_sha256": fc_sha,
                "wall_seconds": fc_manifest["wall_seconds"],
            },
            indent=2,
            sort_keys=True,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
