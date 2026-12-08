#!/usr/bin/env python3
"""v5.8.6 Domestic Wave 2 (30m & 15m, hgb only, M0=all_abcde) + Zero-Burn Inner Exams:
  2A) Core_28 30m (2016-2024, 5-fold expanding WF, session_bars + lazy 5m sub-bars) -> unified Core_28 ledger
  2B) Core_28 15m (2021-2024, 4-fold rolling WF, raw_tq + lazy 1m sub-bars, 600-bar late-2020 warmup) -> 15m ledger
  2C) Core_28 15m Backward Cross-Era Blind Test (2021-2024 frozen bundles -> 2016-2020, streaming 1 symbol at a time)
  2D) Holdout_6 (2023-2024) & Probes_3 (jd/AP/CJ) on 30m & 15m
  2E) Strict 100% OOF Specific-Contract Execution Audit (`--use-oof-folds`, 2020-2024 / 2021-2024)
      for Wave 1 top candidates (120m clean/sym, 240m clean, 60m clean) + Wave 2 candidates (30m clean/sym, 15m clean/sym).

ZERO contact with 2025 or 2026 (`data_cutoff="2024-12-31 23:59:59"`).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gc
import json
import re
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Ensure pickle resolves `__main__.FrozenStepABundle` when loading bundles saved via `python -m quant_lib.self_learner.pipeline`
from quant_lib.self_learner.pipeline import FrozenStepABundle  # noqa: E402,F401

PYTHON_BIN = str(PROJECT_ROOT / ".venv" / "bin" / "python3")
ARCHIVE_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive"
BASE_DIR = Path(__file__).resolve().parent
DOM_ROOT = BASE_DIR / "domestic"
CORE28_ROOT = DOM_ROOT / "core28"
UNIFIED_LEDGER = CORE28_ROOT / "core28_v586_ledger.jsonl"
LEDGER_15M = CORE28_ROOT / "core28_15m_2021_2024_v586_ledger.jsonl"
DATA_CUTOFF = "2024-12-31 23:59:59"


def _run_serial(cmd: list[str], label: str, expected_file: Path, *, force: bool = False) -> None:
    if expected_file.is_file() and not force:
        print(f"[SKIP] {label} (exists: {expected_file.name})", flush=True)
        return
    t0 = time.perf_counter()
    print(f"[RUN ] {label}", flush=True)
    proc = subprocess.run(
        ["/usr/bin/time", "-l"] + cmd,
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    dt_s = time.perf_counter() - t0
    rss_m = re.search(r"(\d+)\s+maximum resident set size", proc.stderr)
    rss_mb = (int(rss_m.group(1)) / (1024.0 * 1024.0)) if rss_m else -1.0
    if proc.returncode != 0:
        print(f"[FAIL] {label} rc={proc.returncode} ({dt_s:.1f}s, peak_rss={rss_mb:.1f}MB)", flush=True)
        print("STDOUT:", proc.stdout[-1500:], flush=True)
        print("STDERR:", proc.stderr[-1500:], flush=True)
        raise RuntimeError(f"Step failed: {label} (rc={proc.returncode})")
    if not expected_file.is_file():
        raise FileNotFoundError(f"Expected output missing after {label}: {expected_file}")
    print(f"[OK  ] {label} ({dt_s:.1f}s, peak_rss={rss_mb:.1f}MB)", flush=True)


def run_15m_backward_2016_2020_exam(manifest_path: Path, out_json: Path, *, force: bool = False) -> None:
    """Streaming symbol-by-symbol zero-refit backward blind test: 2021-2024 frozen 15m bundle -> 2016-2020."""
    if out_json.is_file() and not force:
        print(f"[SKIP] 15m backward 2016-2020 ({out_json.name})", flush=True)
        return
    t0 = time.perf_counter()
    print(f"[RUN ] 15m backward 2016-2020 blind exam -> {out_json.name}", flush=True)

    from e08_backtest.core_v1.timeline import TF_SECONDS
    from quant_lib.self_learner.archive_audit import _summarize_trade_events
    from quant_lib.self_learner.data_guard import (
        ARCHIVE_CORE_28,
        DataBoundaryViolation,
        compute_decision_cost_1t_sigma,
        load_cost_specs,
        load_tq_archive_series,
        normalize_code,
    )
    from quant_lib.self_learner.features import compute_feature_frame
    from quant_lib.self_learner.labels import (
        MAX_HORIZON,
        compute_barrier_outcomes,
        select_first_trigger_mask,
    )
    from quant_lib.self_learner.models import apply_symmetric_double_gate
    from quant_lib.self_learner.pipeline import _build_decision_elig_mask, load_verified_frozen_bundle

    bundle, msha = load_verified_frozen_bundle(manifest_path)
    if bundle.timeframe != "15m":
        raise ValueError(f"Expected 15m bundle, got {bundle.timeframe}")
    if int(bundle.train_start_year) < 2021:
        raise DataBoundaryViolation(f"Backward 2016-2020 exam requires train_start_year >= 2021, got {bundle.train_start_year}")

    specs = load_cost_specs()
    eval_h = int(bundle.eval_horizon)
    events_close: list[dict[str, Any]] = []
    events_next: list[dict[str, Any]] = []
    events_m60_f10: list[dict[str, Any]] = []
    events_m60_matched: list[dict[str, Any]] = []
    skipped_syms: list[str] = []
    active_syms: list[str] = []
    total_elig = 0
    total_sig_a = 0
    total_sig_m60 = 0
    total_sig_m60_m = 0

    for raw_c in ARCHIVE_CORE_28:
        code = normalize_code(raw_c)
        try:
            ser = load_tq_archive_series(
                ARCHIVE_DIR,
                code,
                "15m",
                source="raw_tq",
                allow_2026=False,
                data_cutoff="2020-12-31 23:59:59",
                cost_specs=specs,
                warmup_bars=0,  # 2016 first 600 bars automatically masked as warmup by FeatureFrame.valid_mask
                train_start_year=2016,
                eval_end_year=2020,
                allow_pre2025_train=True,
            )
        except (FileNotFoundError, DataBoundaryViolation):
            skipped_syms.append(code)
            continue

        sub_1m = None
        try:
            sub_1m = load_tq_archive_series(
                ARCHIVE_DIR,
                code,
                "1m",
                source="raw_tq",
                allow_2026=False,
                data_cutoff="2020-12-31 23:59:59",
                cost_specs=specs,
                warmup_bars=0,
                train_start_year=2016,
                eval_end_year=2020,
                allow_pre2025_train=True,
            )
        except (FileNotFoundError, DataBoundaryViolation):
            sub_1m = None

        ff = compute_feature_frame(ser, include_families=bundle.include_families)
        if tuple(ff.names) != tuple(bundle.ref_feature_names):
            raise DataBoundaryViolation("Feature schema mismatch in 15m backward 2016-2020 exam!")
        elig = _build_decision_elig_mask(ser, ff, entry_mode=bundle.entry_mode)
        if not bool(np.any(elig)):
            skipped_syms.append(code)
            del ser, sub_1m, ff
            gc.collect()
            continue

        lo = compute_barrier_outcomes(
            ser, ff.robust_vol_log, direction=1, barrier=bundle.barrier,
            max_horizon=MAX_HORIZON, horizons=bundle.horizons, entry_mode="signal_close", sub_series=sub_1m,
        )
        so = compute_barrier_outcomes(
            ser, ff.robust_vol_log, direction=-1, barrier=bundle.barrier,
            max_horizon=MAX_HORIZON, horizons=bundle.horizons, entry_mode="signal_close", sub_series=sub_1m,
        )
        lo_n = compute_barrier_outcomes(
            ser, ff.robust_vol_log, direction=1, barrier=bundle.barrier,
            max_horizon=MAX_HORIZON, horizons=bundle.horizons, entry_mode="next_open", sub_series=sub_1m,
        )
        so_n = compute_barrier_outcomes(
            ser, ff.robust_vol_log, direction=-1, barrier=bundle.barrier,
            max_horizon=MAX_HORIZON, horizons=bundle.horizons, entry_mode="next_open", sub_series=sub_1m,
        )

        idx_e = np.where(elig)[0]
        X_e = bundle.preprocessor.transform(ff.values[idx_e])
        X_e_ref = X_e * bundle.preprocessor.keep_parity.astype(np.float64)
        c1_e = compute_decision_cost_1t_sigma(ser, ff.robust_vol_log, slippage_ticks=1.0)[idx_e]
        ga_l, _, ga_s, _ = bundle.track_a_model.predict_mirrored_net_edge(
            X_e, X_e_ref, horizon=eval_h,
            tp_mult=bundle.barrier.tp_mult, sl_mult=bundle.barrier.sl_mult,
            cost_long=c1_e, cost_short=c1_e,
        )
        sig_e = apply_symmetric_double_gate(ga_l, ga_s, tau_abs=bundle.tau_abs_a, tau_diff=bundle.tau_diff_a).signal
        raw_sig = np.zeros(ser.n, dtype=np.int8)
        raw_sig[idx_e] = sig_e

        m60_v = ff.ma60_slope_8[idx_e] if ff.ma60_slope_8 is not None else ff.values[idx_e, bundle.ma60_col_idx]
        raw_m60 = np.zeros(ser.n, dtype=np.int8)
        raw_m60[idx_e] = np.where(m60_v > bundle.ma60_thr, 1, np.where(m60_v < -bundle.ma60_thr, -1, 0)).astype(np.int8)
        thr_mm = bundle.ma60_thr_matched if bundle.ma60_thr_matched is not None else bundle.ma60_thr
        raw_m60_m = np.zeros(ser.n, dtype=np.int8)
        raw_m60_m[idx_e] = np.where(m60_v > thr_mm, 1, np.where(m60_v < -thr_mm, -1, 0)).astype(np.int8)

        total_elig += int(idx_e.size)
        active_syms.append(code)

        def _extract(raw_s: np.ndarray, lo_x: Any, so_x: Any, dest: list[dict[str, Any]]) -> int:
            ex = np.zeros(ser.n, dtype=np.int8)
            ex[(raw_s == 1) & lo_x.order_filled & lo_x.fillable_by_h[eval_h]] = 1
            ex[(raw_s == -1) & so_x.order_filled & so_x.fillable_by_h[eval_h]] = -1
            n_exec = int(np.sum(ex != 0))
            hb = np.where(ex == 1, lo_x.hold_bars_by_h[eval_h], so_x.hold_bars_by_h[eval_h])
            ft = select_first_trigger_mask(ex, hb)
            for ib in np.where(ft)[0].tolist():
                dv = int(ex[ib])
                tbl = lo_x if dv == 1 else so_x
                r1 = float(tbl.net_ret_1t_by_h[eval_h][ib])
                r2 = float(tbl.net_ret_2t_by_h[eval_h][ib])
                if not np.isfinite(r1):
                    continue
                dest.append(
                    {
                        "symbol": code,
                        "decision_close_ts": int(ser.close_ts[ib]),
                        "direction": dv,
                        "matured": bool(tbl.outcome_matured_by_h[eval_h][ib]),
                        "net_1t": r1,
                        "net_2t": r2 if np.isfinite(r2) else r1,
                    }
                )
            return n_exec

        total_sig_a += _extract(raw_sig, lo, so, events_close)
        _extract(raw_sig, lo_n, so_n, events_next)
        total_sig_m60 += _extract(raw_m60, lo, so, events_m60_f10)
        total_sig_m60_m += _extract(raw_m60_m, lo, so, events_m60_matched)

        del ser, sub_1m, ff, lo, so, lo_n, so_n
        gc.collect()

    cl_win = max(int(TF_SECONDS["15m"]) * 4, 3600)
    sc_close = _summarize_trade_events(events_close, cluster_window_sec=cl_win)
    sc_next = _summarize_trade_events(events_next, cluster_window_sec=cl_win)
    sc_m60 = _summarize_trade_events(events_m60_f10, cluster_window_sec=cl_win)
    sc_m60_m = _summarize_trade_events(events_m60_matched, cluster_window_sec=cl_win)
    c1 = float(sc_close["cluster_expectancy_net_1t_sigma"])
    n1 = float(sc_next["cluster_expectancy_net_1t_sigma"])
    ret_next = float(n1 / c1) if abs(c1) > 1e-12 else None

    by_sym = sc_close.get("by_symbol", {})
    sym_vals = [float(v["expectancy_net_1t_sigma"]) for v in by_sym.values() if v.get("n_matured", 0) > 0]
    n_pos_syms = sum(1 for v in sym_vals if v > 0.0)

    payload = {
        "schema": "self_learner_v5_8_6_backward_cross_era_exam",
        "timeframe": "15m",
        "barrier": asdict(bundle.barrier),
        "backend": bundle.backend,
        "frozen_manifest_sha256": msha,
        "train_span": [int(bundle.train_start_year), int(bundle.train_end_year)],
        "eval_span": ["2016-01-01", "2020-12-31"],
        "data_cutoff": "2020-12-31 23:59:59",
        "active_symbols": active_syms,
        "skipped_unlisted_symbols": skipped_syms,
        "total_eligible_bars": total_elig,
        "track_a_coverage": float(total_sig_a / max(1, total_elig)),
        "ma60_fixed10_coverage": float(total_sig_m60 / max(1, total_elig)),
        "ma60_matched_coverage": float(total_sig_m60_m / max(1, total_elig)),
        "n_positive_symbols": int(n_pos_syms),
        "n_traded_symbols": int(len(sym_vals)),
        "symbol_median_net_1t": float(np.median(sym_vals)) if sym_vals else None,
        "cluster_equal_weighted": sc_close,
        "next_open_cluster_equal_weighted": sc_next,
        "next_open_cluster_expectancy_retention": ret_next,
        "ma60_fixed10_cluster_equal_weighted": sc_m60,
        "ma60_matched_cluster_equal_weighted": sc_m60_m,
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[OK  ] 15m backward 2016-2020 {bundle.barrier.name}: clusters={sc_close['n_clusters']}, "
        f"E1t={c1:+.4f}, E2t={sc_close['cluster_expectancy_net_2t_sigma']:+.4f}, "
        f"pos_syms={n_pos_syms}/{len(sym_vals)} ({time.perf_counter() - t0:.1f}s)",
        flush=True,
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", choices=("all", "30m", "15m", "backward", "oob", "contracts"), default="all")
    args = ap.parse_args()

    t_all = time.perf_counter()
    od_main = CORE28_ROOT / "step_a_main"

    # 2A: Core_28 30m (2016-2024, 5-fold expanding WF -> unified Core_28 ledger!)
    if args.only in ("all", "30m"):
        for bar in ("sym_1_1", "clean_15_075"):
            exp = od_main / "30m" / bar / f"step_a_30m_{bar}_hgb_report.json"
            cmd = [
                PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                "--mode", "step_a_2025",
                "--tq-archive-dir", str(ARCHIVE_DIR),
                "--archive-source", "session_bars",
                "--train-preset", "core_28",
                "--allow-pre2025-train",
                "--train-start-year", "2016",
                "--train-end-year", "2024",
                "--n-folds", "5",
                "--panel-balance", "archive_v2",
                "--families", "all_abcde",
                "--timeframes", "30m",
                "--barrier", bar,
                "--backend", "hgb",
                "--validation-scheme", "standard",
                "--data-cutoff", DATA_CUTOFF,
                "--trial-ledger", str(UNIFIED_LEDGER),
                "--out-dir", str(od_main),
            ]
            _run_serial(cmd, f"Core28 Wave2 30m {bar} hgb", exp, force=args.force)

    # 2B: Core_28 15m (2021-2024, 4-fold rolling WF, raw_tq + lazy 1m sub-bars, 600-bar late-2020 warmup)
    if args.only in ("all", "15m"):
        od_15m = CORE28_ROOT / "step_a_15m_2021_2024"
        for bar in ("sym_1_1", "clean_15_075"):
            exp = od_15m / "15m" / bar / f"step_a_15m_{bar}_hgb_report.json"
            cmd = [
                PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                "--mode", "step_a_2025",
                "--tq-archive-dir", str(ARCHIVE_DIR),
                "--archive-source", "raw_tq",
                "--train-preset", "core_28",
                "--allow-pre2025-train",
                "--train-start-year", "2021",
                "--train-end-year", "2024",
                "--n-folds", "4",
                "--warmup-bars", "600",
                "--panel-balance", "archive_v2",
                "--families", "all_abcde",
                "--timeframes", "15m",
                "--barrier", bar,
                "--backend", "hgb",
                "--validation-scheme", "standard",
                "--data-cutoff", DATA_CUTOFF,
                "--trial-ledger", str(LEDGER_15M),
                "--out-dir", str(od_15m),
            ]
            _run_serial(cmd, f"Core28 Wave2 15m (2021-2024) {bar} hgb", exp, force=args.force)

    # 2C: 15m Backward Cross-Era Blind Test (2021-2024 bundles -> 2016-2020)
    if args.only in ("all", "backward"):
        od_15m = CORE28_ROOT / "step_a_15m_2021_2024"
        for bar in ("sym_1_1", "clean_15_075"):
            mp = od_15m / "15m" / bar / f"step_a_15m_{bar}_hgb_manifest.json"
            out_j = DOM_ROOT / "gauntlet" / "15m_backward_2016_2020" / f"backward_15m_{bar}_hgb.json"
            run_15m_backward_2016_2020_exam(mp, out_j, force=args.force)

    # 2D: Holdout_6 (2023-2024) & Probes_3 (jd/AP/CJ) on 30m & 15m
    if args.only in ("all", "oob"):
        od_15m = CORE28_ROOT / "step_a_15m_2021_2024"
        oob_jobs = [
            ("30m", "session_bars", "2016", "2024", od_main / "30m" / "sym_1_1" / "step_a_30m_sym_1_1_hgb_manifest.json", "sym_1_1"),
            ("30m", "session_bars", "2016", "2024", od_main / "30m" / "clean_15_075" / "step_a_30m_clean_15_075_hgb_manifest.json", "clean_15_075"),
            ("15m", "raw_tq", "2021", "2024", od_15m / "15m" / "sym_1_1" / "step_a_15m_sym_1_1_hgb_manifest.json", "sym_1_1"),
            ("15m", "raw_tq", "2021", "2024", od_15m / "15m" / "clean_15_075" / "step_a_15m_clean_15_075_hgb_manifest.json", "clean_15_075"),
        ]
        for tf, src, p_sy, p_ey, mp, bar in oob_jobs:
            # Holdout_6 (2023-2024)
            od_h = DOM_ROOT / "gauntlet" / "holdout_6" / f"{tf}_{bar}_hgb"
            exp_h = od_h / f"zero_shot_oob_{tf}_hgb_exam.json"
            cmd_h = [
                PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                "--mode", "zero_shot_oob",
                "--frozen-manifest", str(mp),
                "--tq-archive-dir", str(ARCHIVE_DIR),
                "--archive-source", src,
                "--eval-preset", "holdout_6",
                "--allow-pre2025-train",
                "--train-start-year", "2023",
                "--train-end-year", "2024",
                "--warmup-bars", "600",
                "--data-cutoff", DATA_CUTOFF,
                "--n-perms", "300",
                "--out-dir", str(od_h),
            ]
            _run_serial(cmd_h, f"Holdout_6 {tf} {bar} hgb", exp_h, force=args.force)

            # Probes_3 (jd/AP/CJ)
            od_p = DOM_ROOT / "gauntlet" / "probes_3" / f"{tf}_{bar}_hgb"
            exp_p = od_p / f"zero_shot_oob_{tf}_hgb_exam.json"
            cmd_p = [
                PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                "--mode", "zero_shot_oob",
                "--frozen-manifest", str(mp),
                "--tq-archive-dir", str(ARCHIVE_DIR),
                "--archive-source", src,
                "--eval-preset", "probes_3",
                "--allow-pre2025-train",
                "--train-start-year", p_sy,
                "--train-end-year", p_ey,
                "--warmup-bars", "600",
                "--data-cutoff", DATA_CUTOFF,
                "--n-perms", "300",
                "--out-dir", str(od_p),
            ]
            _run_serial(cmd_p, f"Probes_3 {tf} {bar} hgb", exp_p, force=args.force)

    # 2E: Strict 100% OOF Specific-Contract Execution Audit (`--use-oof-folds`)
    if args.only in ("all", "contracts"):
        od_15m = CORE28_ROOT / "step_a_15m_2021_2024"
        contract_jobs = [
            ("120m", "clean_15_075", "2020-01-01", "2024-12-31", od_main / "120m" / "clean_15_075"),
            ("120m", "sym_1_1", "2020-01-01", "2024-12-31", od_main / "120m" / "sym_1_1"),
            ("240m", "clean_15_075", "2020-01-01", "2024-12-31", od_main / "240m" / "clean_15_075"),
            ("60m", "clean_15_075", "2020-01-01", "2024-12-31", od_main / "60m" / "clean_15_075"),
            ("30m", "clean_15_075", "2020-01-01", "2024-12-31", od_main / "30m" / "clean_15_075"),
            ("30m", "sym_1_1", "2020-01-01", "2024-12-31", od_main / "30m" / "sym_1_1"),
            ("15m", "clean_15_075", "2021-01-01", "2024-12-31", od_15m / "15m" / "clean_15_075"),
            ("15m", "sym_1_1", "2021-01-01", "2024-12-31", od_15m / "15m" / "sym_1_1"),
        ]
        for tf, bar, d0, d1, bdir in contract_jobs:
            mp = bdir / f"step_a_{tf}_{bar}_hgb_manifest.json"
            rp = bdir / f"step_a_{tf}_{bar}_hgb_report.json"
            if not mp.is_file() or not rp.is_file():
                print(f"[WARN] Missing bundle/report for contract audit: {mp}", flush=True)
                continue
            # Check index OOF expectancy for 30m/15m; always audit 120m/240m/60m/30m, and audit 15m if positive or top
            rep_obj = json.loads(rp.read_text(encoding="utf-8"))
            cw = (rep_obj.get("candidate_scorecard") or {}).get("cluster_equal_weighted") or {}
            c_exp = float(cw.get("cluster_expectancy_net_1t_sigma", 0.0))
            if tf in ("30m", "15m") and c_exp <= 0.0:
                print(f"[SKIP] OOF contract audit {tf} {bar} (index OOF E1t={c_exp:+.4f} <= 0)", flush=True)
                continue
            od_ca = DOM_ROOT / "gauntlet" / "contract_audit_oof" / f"{tf}_{bar}_hgb"
            exp_ca = od_ca / f"contract_audit_{tf}_{bar}_hgb.json"
            cmd_ca = [
                PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                "--mode", "contract_audit",
                "--frozen-manifest", str(mp),
                "--index-ref-report", str(rp),
                "--use-oof-folds",
                "--tq-archive-dir", str(ARCHIVE_DIR),
                "--eval-start-date", d0,
                "--eval-end-date", d1,
                "--data-cutoff", DATA_CUTOFF,
                "--out-dir", str(od_ca),
            ]
            _run_serial(cmd_ca, f"Strict OOF Contract Audit {tf} {bar} hgb ({d0}..{d1})", exp_ca, force=args.force)

    print(f"STEP 2 DOMESTIC WAVE 2 COMPLETE in {time.perf_counter() - t_all:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
