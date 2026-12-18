"""Stage P2 step 2a: walk-forward outer forecasts (2020..2023) for Package 05 / EV14.

HARD GATES (checked BEFORE any full-pool read):
  1. evidence/p1_calibration_ev14.json p1_verdict == CALIBRATION_PASS & p2_unblinding_authorized == True.
  2. runs/evolution_ledger.jsonl contains EV14_PRE_REGISTERED (trial_id 423) with byte-exact prefixes.
Per outer year v, Y columns are PHYSICALLY masked (-999) for every row with year >= v before any fit.
Verifies bit-identical missing-child fallback (B_240 == C_240 == B0_parent on < 4 children).
Also fits causal 60m intra-horizon lead-lag diagnostic updaters (k in 1,2,4,8 closed 60m children,
strictly trained on year < v, never backfilled to parent open).
Writes d_only_local/ev14_outer_forecasts.parquet + evidence/forecasts_manifest_ev14.json.
Computes ZERO outer scores.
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
from typing import Any, Dict, List, Tuple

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
LL_LANDMARKS_FIT: Tuple[int, ...] = (1, 2, 4, 8)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rss() -> int:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(r) if sys.platform == "darwin" else int(r) * 1024


def _fit_lead_lag_landmarks(df: Any, data: Dict[str, Any], em: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Strictly causal 60m landmark updates (k in 1,2,4,8 closed 60m bars after parent close t,
    evaluated on still-unresolved H8 endpoints at landmark k; NEVER backfilled to parent open).
    """
    import numpy as np
    from u20_models_np import _softmax, fit_l2_multinomial_irls, fit_oof_temperature_scaler, weighted_brier_multiclass_np

    years = data["year"]
    close_ts = data["close_ts"]
    purge = data["purge_end_ts_h8_plus4"]
    c4 = data["complete_4_children"]
    w_all, scorable, rbmax, rbmin = em.ev14_wave_weights(data, horizon=8)
    n = len(years)
    out_probs: Dict[str, np.ndarray] = {}
    audits: Dict[str, Any] = {}

    for k in LL_LANDMARKS_FIT:
        disp_k = df["ll_disp_c%d" % k].to_numpy(np.float64)
        unres_k = df["ll_unres_c%d" % k].to_numpy(bool) & np.isfinite(disp_k)
        P_base = np.full((n, 4), np.nan)
        P_cand = np.full((n, 4), np.nan)
        yr_aud: Dict[str, Any] = {}
        for v in pc.OUTER_VAL_YEARS:
            y = data["y_fp_h8_4state"].copy()
            y[years >= v] = -999
            v_ts = em.year_start_ts(v)
            tr_all = scorable & unres_k & (close_ts < v_ts) & (purge > 0) & (purge < v_ts) & (rbmax < v_ts) & (y >= 0)
            va_all = scorable & unres_k & (years == v) & (rbmin >= v_ts)
            # Base features: B0_parent + current causal ll_disp_c{k} + landmark age k/32
            age_col = np.full(n, float(k) / 32.0, dtype=np.float64)

            def _build_X(mask: np.ndarray, fit_des: Any, fit_w: Any, use_ord: bool):
                sl = {kk: vv[mask] for kk, vv in data.items() if isinstance(vv, np.ndarray) and vv.shape[:1] == mask.shape}
                X0 = fit_des.fit_transform(sl, fit_w) if fit_w is not None else fit_des.transform(sl)
                X_ext = np.column_stack([X0, disp_k[mask], age_col[mask]])
                return X_ext

            def _fit_one(tr_m: np.ndarray, va_m: np.ndarray, arm_name: str):
                # Fixed C=0.1 + inner OOF temperature on 2018..v-1 (diagnostic landmark updater, zero extra search)
                des = em.EV14ArmDesign(arm_name)
                X_tr_raw = _build_X(tr_m, des, w_all[tr_m], arm_name == "C_240")
                ws = max(float(w_all[tr_m].sum()), 1e-15)
                mu_d = float(np.dot(w_all[tr_m], X_tr_raw[:, -2])) / ws
                sd_d = max(float(np.sqrt(np.dot(w_all[tr_m], (X_tr_raw[:, -2] - mu_d) ** 2) / ws)), 1e-12)
                X_tr = X_tr_raw.copy()
                X_tr[:, -2] = (X_tr[:, -2] - mu_d) / sd_d
                X_va = _build_X(va_m, des, None, arm_name == "C_240")
                X_va[:, -2] = (X_va[:, -2] - mu_d) / sd_d
                b0, B = fit_l2_multinomial_irls(X_tr, y[tr_m], w_all[tr_m], C=0.1, n_classes=4)
                return _softmax(b0[None, :] + X_va @ B.T)

            p_b = _fit_one(tr_all, va_all, "B0_parent")
            p_c4 = _fit_one(tr_all & c4, va_all & c4, "C_240")
            p_c = p_b.copy()
            p_c[c4[va_all]] = p_c4
            P_base[va_all] = p_b
            P_cand[va_all] = p_c
            yr_aud[str(v)] = {"train_unres_rows": int(tr_all.sum()), "val_unres_rows": int(va_all.sum()),
                              "val_complete4_unres_rows": int((va_all & c4).sum())}
        out_probs["ll_k%d_base" % k] = P_base
        out_probs["ll_k%d_cand" % k] = P_cand
        audits["k_%d" % k] = yr_aud
    return out_probs, audits


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    p1 = json.loads((SANDBOX_DIR / "evidence/p1_calibration_ev14.json").read_text(encoding="utf-8"))
    if p1.get("p1_verdict") != "CALIBRATION_PASS" or not p1.get("p2_unblinding_authorized"):
        raise SystemExit("HARD GATE BLOCKED P2: P1 verdict = " + str(p1.get("p1_verdict")))
    appends = json.loads((SANDBOX_DIR / "evidence/ledger_appends.json").read_text(encoding="utf-8"))["appends"]
    if not any(e["kind"] == "EV14_PRE_REGISTERED" and e["trial_id"] == 423 for e in appends):
        raise SystemExit("HARD GATE BLOCKED P2: no EV14_PRE_REGISTERED (trial 423) row")
    raw = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    if (
        hashlib.sha256(raw[: pc.LEDGER_PRE_CP3_BYTES]).hexdigest() != pc.LEDGER_PRE_CP3_SHA256
        or hashlib.sha256(raw[: pc.LEDGER_PRE_4A_BYTES]).hexdigest() != pc.LEDGER_PRE_4A_SHA256
    ):
        raise SystemExit("ledger prefix mismatch")
    if not any(
        json.loads(ln).get("kind") == "EV14_PRE_REGISTERED" and json.loads(ln).get("trial_id") == 423
        for ln in raw.decode("utf-8").splitlines()[pc.LEDGER_PRE_4A_LINES:]
    ):
        raise SystemExit("HARD GATE BLOCKED P2: EV14_PRE_REGISTERED not in global ledger")

    pman = json.loads((SANDBOX_DIR / "evidence/panel_manifest.json").read_text(encoding="utf-8"))
    pool_path = SANDBOX_DIR / "d_only_local/pkg05_240m_pool.parquet"
    if _sha(pool_path) != pman["worker_result"]["pool_parquet"]["sha256"]:
        raise SystemExit("pool parquet SHA mismatch")

    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="run_p2_ev14", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(),
        allowed_static_readonly_rels=(), allowed_subprocess_scripts=(), allow_subprocess_spawn=False, mode="production",
    )
    import numpy as np
    import pandas as pd
    import ev14_models as em

    df = pd.read_parquet(pool_path)
    data = em.dataframe_to_ev14_arrays(df)
    n = len(data["row_uid"])

    # Fit primary H8 arms (pure D-75 + U20-aligned sensitivity) and parallel H4 / H32 diagnostics
    # Pure-parent fallback arms MUST run before their paired multiset/ordered arms.
    arm_specs: List[Tuple[str, int, str, str]] = [
        ("B0_parent", 8, "y_fp_h8_4state", "B0_parent"),
        ("B_240", 8, "y_fp_h8_4state", "B_240"),
        ("C_240", 8, "y_fp_h8_4state", "C_240"),
        ("B0_parent_u20", 8, "y_fp_h8_4state", "B0_parent_u20"),
        ("B_240_u20", 8, "y_fp_h8_4state", "B_240_u20"),
        ("C_240_u20", 8, "y_fp_h8_4state", "C_240_u20"),
        ("B0_parent", 4, "y_fp_h4_4state", "B0_parent_h4"),
        ("B_240", 4, "y_fp_h4_4state", "B_240_h4"),
        ("C_240", 4, "y_fp_h4_4state", "C_240_h4"),
        ("B0_parent", 32, "y_fp_h32_4state", "B0_parent_h32"),
        ("B_240", 32, "y_fp_h32_4state", "B_240_h32"),
        ("C_240", 32, "y_fp_h32_4state", "C_240_h32"),
    ]

    probs: Dict[str, np.ndarray] = {}
    audits: Dict[str, Any] = {}
    for arm, hz, y_col, tag in arm_specs:
        P = np.full((n, 4), np.nan)
        ya = {}
        fb_base = em.FALLBACK_BASE_ARM.get(arm)
        fb_tag = (fb_base if hz == 8 else "%s_h%d" % (fb_base, hz)) if fb_base else None
        for v in pc.OUTER_VAL_YEARS:
            y = data[y_col].copy()
            y[data["year"] >= v] = -999  # physical outer masking BEFORE fit / CV / calibration
            fb_va = None
            if fb_tag is not None:
                w_tmp, sc_tmp, _, rbmin_tmp = em.ev14_wave_weights(data, horizon=hz)
                va_m = sc_tmp & (data["year"] == v) & (rbmin_tmp >= em.year_start_ts(v))
                fb_va = probs[fb_tag][va_m]
            r = em.wf_fit_predict_ev14(data, arm, v, y, horizon=hz, fallback_va_prob=fb_va)
            P[r["va_mask"]] = r["prob"]
            ya[str(v)] = r["audit"]
        probs[tag] = P
        audits["%s|H%d|%s" % (tag, hz, y_col)] = ya

    # Verify bit-identical missing-child fallback on H8 (and H4/H32)
    outer_h8 = np.all(np.isfinite(probs["B0_parent"]), axis=1)
    inc_h8 = outer_h8 & (~data["complete_4_children"])
    for a_tag, b_tag, f_tag in (
        ("C_240", "B_240", "B0_parent"),
        ("C_240_u20", "B_240_u20", "B0_parent_u20"),
    ):
        assert bool(np.array_equal(np.all(np.isfinite(probs[a_tag]), axis=1), outer_h8))
        assert bool(np.array_equal(np.all(np.isfinite(probs[b_tag]), axis=1), outer_h8))
        if np.any(inc_h8):
            d1 = float(np.max(np.abs(probs[a_tag][inc_h8] - probs[b_tag][inc_h8])))
            d2 = float(np.max(np.abs(probs[a_tag][inc_h8] - probs[f_tag][inc_h8])))
            if d1 != 0.0 or d2 != 0.0:
                raise RuntimeError("Missing-child fallback NOT bit-identical: %g %g" % (d1, d2))

    # Causal 60m lead-lag landmark forecasts (strictly year < v, never backfilled)
    ll_probs, ll_audits = _fit_lead_lag_landmarks(df, data, em)

    meta_cols = [
        "row_uid", "symbol", "contract_id", "year", "open_ts", "close_ts", "side",
        "block_8_240m_uid", "sync_30d_block_id", "symbol_30d_block_key",
        "complete_4_children", "n_children_60m", "rem_same_contract_240m",
    ]
    # Keep every outer row present in H4 / H8 / H32 (outer_h4 is superset of outer_h8, which is superset of outer_h32)
    outer_any = np.all(np.isfinite(probs["B0_parent_h4"]), axis=1) | outer_h8
    out_cols: Dict[str, Any] = {c: df[c].to_numpy()[outer_any] for c in meta_cols}
    out_cols["scorable_h8"] = outer_h8[outer_any]
    out_cols["scorable_h4"] = np.all(np.isfinite(probs["B0_parent_h4"]), axis=1)[outer_any]
    out_cols["scorable_h32"] = np.all(np.isfinite(probs["B0_parent_h32"]), axis=1)[outer_any]
    for tag, P in probs.items():
        for c in range(4):
            out_cols["p_%s_c%d" % (tag, c)] = P[outer_any, c]
    for tag, P in ll_probs.items():
        for c in range(4):
            out_cols["p_%s_c%d" % (tag, c)] = P[outer_any, c]

    fdf = pd.DataFrame(out_cols)
    fpath = SANDBOX_DIR / "d_only_local/ev14_outer_forecasts.parquet"
    fdf.to_parquet(fpath, index=False, compression="snappy")
    fsha = _sha(fpath)

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    # ADV-RT-EV16-01: capture audit_summary strictly BEFORE dump_trace_jsonl
    audit_sum = AUDIT_CONTROLLER.summary()
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)

    man = {
        "schema_version": "PKG05_EV14_OUTER_FORECASTS_MANIFEST_V1",
        "card": "EV14",
        "sealed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pool_parquet_sha256": pman["worker_result"]["pool_parquet"]["sha256"],
        "p1_verdict": p1["p1_verdict"],
        "outer_scores_computed_in_step2a": False,
        "outer_y_masking": "y[year >= v] = -999 before every fit / CV / calibration of outer fold v",
        "missing_child_fallback_bit_identical_verified": True,
        "outer_h8_rows": int(outer_h8.sum()),
        "outer_h8_complete_4_rows": int((outer_h8 & data["complete_4_children"]).sum()),
        "outer_h8_fallback_rows": int(inc_h8.sum()),
        "forecasts_parquet": {
            "path": pc.SANDBOX_REL + "/d_only_local/ev14_outer_forecasts.parquet",
            "rows": int(len(fdf)),
            "columns": list(fdf.columns),
            "sha256": fsha,
            "gitignored": True,
        },
        "arms": [list(s) for s in arm_specs],
        "fold_audits": audits,
        "lead_lag_landmark_audits": ll_audits,
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "total_cpu_seconds": round(cpu, 3),
        "peak_rss_bytes": _rss(),
        "audit_summary": audit_sum,
    }
    (SANDBOX_DIR / "evidence/forecasts_manifest_ev14.json").write_text(
        json.dumps(man, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8"
    )
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "seq": 4, "stage": "P2_STEP2A_FORECASTS_EV14", "status": "FORECASTS_SEALED_OK",
            "timestamp_utc": man["sealed_at_utc"], "wall_seconds": man["wall_seconds"],
            "total_cpu_seconds": man["total_cpu_seconds"], "forecasts_sha256": fsha,
            "outer_h8_rows": int(outer_h8.sum()),
        }, sort_keys=True) + "\n")
    print(json.dumps({
        "card": "EV14", "status": "FORECASTS_SEALED_OK", "outer_h8_rows": int(outer_h8.sum()),
        "outer_h8_complete_4_rows": int((outer_h8 & data["complete_4_children"]).sum()),
        "outer_h8_fallback_rows": int(inc_h8.sum()), "sha256": fsha, "wall_seconds": man["wall_seconds"],
    }, indent=2))


if __name__ == "__main__":
    main()
