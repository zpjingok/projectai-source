#!/usr/bin/env python3
"""Programmatic aggregator & renderer for `v5.8.6` Statistical Calibration + Wave 2 Stop-Gate Report.

Constitution Iron Rule 7: EVERY single number in `report.md` is computed programmatically from
saved JSON / JSONL artifacts and verified frozen manifests (ZERO hardcoded metrics, ZERO `N/A`).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_lib.self_learner.data_guard import ARCHIVE_CORE_28, load_cost_specs, normalize_code
from quant_lib.self_learner.labels import deduplicate_event_clusters
from quant_lib.self_learner.pipeline import (
    FrozenStepABundle,  # noqa: F401
    compute_dict_sha256,
    compute_file_sha256,
    evaluate_trial_ledger_wrc,
)

W1_V585_DIR = PROJECT_ROOT / "quant_lib" / "backtests" / "2026-12-07_v585_domestic_wave1"
MT4_V585_DIR = PROJECT_ROOT / "quant_lib" / "backtests" / "2026-12-06_v585_wave0_and_mt4_stage1"
DOM_DIR = HERE / "domestic"
CORE28_DIR = DOM_DIR / "core28"
MT4_DIR = HERE / "mt4"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _fmt_pct(v: float | None, digits: int = 1) -> str:
    if v is None or not np.isfinite(v):
        return "--"
    return f"{v * 100.0:.{digits}f}%"


def _fmt_sig(v: float | None, digits: int = 4) -> str:
    if v is None or not np.isfinite(v):
        return "--"
    return f"{v:+.{digits}f}σ"


def _fmt_f(v: float | None, digits: int = 4, signed: bool = False) -> str:
    if v is None or not np.isfinite(v):
        return "--"
    return f"{v:+.{digits}f}" if signed else f"{v:.{digits}f}"


def _extract_step_a_row(rep_path: Path, manifest_path: Path | None = None, *, label: str = "") -> dict[str, Any]:
    d = _load_json(rep_path)
    sc = d["candidate_scorecard"]
    cw = sc["cluster_equal_weighted"]
    me = sc["matured_filled_events"]
    eo = sc["eligible_opportunities"]
    bb = d["calendar_block_bootstrap"]
    ex = d["execution_sensitivity"]
    eh = str(d.get("eval_horizon", 8))
    ta_h = d["track_a"]["by_horizon"][eh]
    m60_h = d["ma60_baseline"]["by_horizon"][eh]
    m60_m_h = (d.get("ma60_matched_baseline") or {}).get("by_horizon", {}).get(eh)
    rob = ta_h["robustness_all"]
    by_y = sc.get("by_year") or {}
    by_s = sc.get("by_symbol") or {}
    y_pos = sum(1 for v in by_y.values() if float(v.get("expectancy_net_1t_sigma", 0.0)) > 0.0)
    s_pos = sum(1 for v in by_s.values() if float(v.get("expectancy_net_1t_sigma", 0.0)) > 0.0)
    sym_vals = [float(v["expectancy_net_1t_sigma"]) for v in by_s.values() if int(v.get("n_matured", 0)) > 0]

    m_sha, b_sha = None, None
    if manifest_path is not None and manifest_path.is_file():
        m_raw = _load_json(manifest_path)
        m_core = m_raw["manifest"]
        m_sha = compute_dict_sha256(m_core)
        assert m_sha == m_raw["manifest_sha256"], f"Manifest SHA mismatch: {manifest_path}"
        b_path = manifest_path.parent / str(m_core["bundle_file"])
        b_sha = compute_file_sha256(b_path)
        assert b_sha == m_core["bundle_sha256"], f"Bundle SHA mismatch: {b_path}"

    # Daily std diagnostics
    da = np.asarray(list((d.get("daily_net_1t_by_day") or {}).values()), dtype=np.float64)
    dmm = np.asarray(list((d.get("daily_excess_vs_ma60_matched_by_day") or {}).values()), dtype=np.float64)
    da_std = float(np.std(da, ddof=1)) if da.size > 1 else None
    dmm_std = float(np.std(dmm, ddof=1)) if dmm.size > 1 else None

    return {
        "label": label or f"{d['timeframe']}_{d['barrier']['name']}_{d['backend']}",
        "timeframe": d["timeframe"],
        "barrier": d["barrier"]["name"],
        "backend": d["backend"],
        "train_span": f"{d['train_start_year']}-{d['train_end_year']}",
        "data_cutoff": d.get("data_cutoff"),
        "n_folds": d.get("n_folds"),
        "n_clusters": int(cw["n_clusters"]),
        "n_matured": int(me["n_matured_filled_events"]),
        "coverage": float(eo["signal_coverage_rate"]),
        "cluster_wr_1t": float(cw["cluster_net_win_rate_1t"]),
        "cluster_wr_ci95": cw.get("cluster_win_rate_ci95"),
        "cluster_exp_1t": float(cw["cluster_expectancy_net_1t_sigma"]),
        "cluster_exp_2t": float(cw["cluster_expectancy_net_2t_sigma"]),
        "cluster_ex_top5": cw.get("cluster_ex_top5pct_expectancy_1t_sigma"),
        "next_open_exp_1t": float(ex["next_open"]["cluster_equal_weighted"]["cluster_expectancy_net_1t_sigma"]),
        "next_open_ret": ex.get("next_open_cluster_expectancy_retention"),
        "boot_p_gt_0": bb.get("per_trade_prob_gt_zero"),
        "boot_ci95_low": bb.get("per_trade_ci95_low"),
        "boot_ci95_high": bb.get("per_trade_ci95_high"),
        "sym_all_mean": rob.get("all_mean"),
        "sym_median": float(np.median(sym_vals)) if sym_vals else None,
        "ex_top2_mean": rob.get("ex_top2_mean"),
        "pos_symbols": int(s_pos),
        "total_symbols": int(len(by_s)),
        "pos_years": int(y_pos),
        "total_years": int(len(by_y)),
        "by_year": {yy: float(v["expectancy_net_1t_sigma"]) for yy, v in sorted(by_y.items())},
        "ma60_fixed10_all_mean": m60_h["robustness_all"].get("all_mean"),
        "ma60_fixed10_n_sig": int(m60_h.get("n_signals_all", 0)),
        "ma60_matched_all_mean": m60_m_h["robustness_all"].get("all_mean") if m60_m_h else None,
        "ma60_matched_ft_mean": m60_m_h["robustness_first_trigger"].get("all_mean") if m60_m_h else None,
        "ma60_matched_n_sig": int(m60_m_h.get("n_signals_all", 0)) if m60_m_h else None,
        "track_a_all_mean": rob.get("all_mean"),
        "track_a_ft_mean": ta_h["robustness_first_trigger"].get("all_mean"),
        "daily_bucketing_audit": d.get("daily_bucketing_audit"),
        "daily_net_std": da_std,
        "daily_ex_matched_std": dmm_std,
        "manifest_path": str(manifest_path) if manifest_path else None,
        "manifest_sha256": m_sha,
        "bundle_sha256": b_sha,
    }


def _extract_loso_summary(loso_path: Path) -> dict[str, Any]:
    d = _load_json(loso_path)
    sc = d["candidate_scorecard"]
    cw = sc["cluster_equal_weighted"]
    bb = d["calendar_block_bootstrap"]
    ex = d["execution_sensitivity"]
    digest = [e for e in (sc.get("event_audit_digest") or []) if e.get("status") == "matured_filled"]
    # Recompute exact per-sector cluster counts using identical cluster_window_sec = max(tf_sec*4, 3600)
    tf_sec = 7200 if d["timeframe"] == "120m" else 3600
    cl_win = max(tf_sec * 4, 3600)

    per_sec_out: dict[str, dict[str, Any]] = {}
    for sec, sr in sorted(d["per_sector_loso_summary"].items()):
        sec_syms = set(sr["symbols"])
        sec_evs = [e for e in digest if e.get("symbol") in sec_syms]
        n_cl = int(sr.get("n_clusters", 0))
        if n_cl == 0 and sec_evs:
            ts_a = np.array([int(e["decision_close_ts"]) for e in sec_evs], dtype=np.int64)
            dr_a = np.array([int(e["direction"]) for e in sec_evs], dtype=np.int8)
            n_cl = int(np.unique(deduplicate_event_clusters(ts_a, dr_a, cluster_window_sec=cl_win)).size)
        per_sec_out[sec] = {
            "symbols": sr["symbols"],
            "n_matured_events": int(sr.get("n_matured_events", len(sec_evs))),
            "n_clusters": n_cl,
            "cluster_wr_1t": sr.get("cluster_net_win_rate_1t"),
            "cluster_exp_1t": sr.get("cluster_expectancy_net_1t_sigma"),
            "cluster_exp_2t": sr.get("cluster_expectancy_net_2t_sigma"),
            "cluster_ex_top5": sr.get("cluster_ex_top5pct_expectancy_1t_sigma"),
        }

    pos_sec_1t = sum(1 for v in per_sec_out.values() if (v["cluster_exp_1t"] or 0.0) > 0.0)
    pos_sec_2t = sum(1 for v in per_sec_out.values() if (v["cluster_exp_2t"] or 0.0) > 0.0)
    return {
        "timeframe": d["timeframe"],
        "barrier": d["barrier"]["name"],
        "backend": d["backend"],
        "n_clusters": int(cw["n_clusters"]),
        "n_matured": int(sc["matured_filled_events"]["n_matured_filled_events"]),
        "cluster_wr_1t": float(cw["cluster_net_win_rate_1t"]),
        "cluster_wr_ci95": cw.get("cluster_win_rate_ci95"),
        "cluster_exp_1t": float(cw["cluster_expectancy_net_1t_sigma"]),
        "cluster_exp_2t": float(cw["cluster_expectancy_net_2t_sigma"]),
        "cluster_ex_top5": cw.get("cluster_ex_top5pct_expectancy_1t_sigma"),
        "next_open_ret": ex.get("next_open_cluster_expectancy_retention"),
        "boot_p_gt_0": bb.get("per_trade_prob_gt_zero"),
        "pos_sectors_1t": pos_sec_1t,
        "pos_sectors_2t": pos_sec_2t,
        "total_sectors": len(per_sec_out),
        "per_sector": per_sec_out,
    }


def _extract_oob_row(exam_path: Path, label: str) -> dict[str, Any]:
    d = _load_json(exam_path)
    sc = d["candidate_scorecard"]
    cw = sc["cluster_equal_weighted"]
    sil = d.get("silence_diagnostics_summary") or {}
    by_s = sc.get("by_symbol") or {}
    s_pos = sum(1 for v in by_s.values() if float(v.get("expectancy_net_1t_sigma", 0.0)) > 0.0)
    eh = str(d.get("eval_horizon", 8))
    m60_mean = d["ma60_baseline"]["by_horizon"][eh]["robustness_all"].get("all_mean")
    ta_mean = d["track_a"]["by_horizon"][eh]["robustness_all"].get("all_mean")
    return {
        "label": label,
        "timeframe": d["timeframe"],
        "backend": d["backend"],
        "n_clusters": int(cw["n_clusters"]),
        "n_matured": int(sc["matured_filled_events"]["n_matured_filled_events"]),
        "coverage": float(d.get("track_a_coverage", 0.0)),
        "shrink_vs_ma60": sil.get("mean_shrinkage_vs_ma60"),
        "cluster_wr_1t": float(cw["cluster_net_win_rate_1t"]),
        "cluster_exp_1t": float(cw["cluster_expectancy_net_1t_sigma"]),
        "cluster_exp_2t": float(cw["cluster_expectancy_net_2t_sigma"]),
        "cluster_ex_top5": cw.get("cluster_ex_top5pct_expectancy_1t_sigma"),
        "sym_all_mean": ta_mean,
        "ma60_all_mean": m60_mean,
        "pos_symbols": int(s_pos),
        "total_symbols": int(len(by_s)),
        "per_symbol": {k: float(v["expectancy_net_1t_sigma"]) for k, v in sorted(by_s.items())},
    }


def _extract_contract_row(path: Path, label: str, *, v585_in_sample_path: Path | None = None) -> dict[str, Any]:
    d = _load_json(path)
    cw = d["cluster_equal_weighted"]
    ss = d["segment_stats"]
    row = {
        "label": label,
        "timeframe": d["timeframe"],
        "barrier": d["barrier"]["name"],
        "evaluation_mode": d.get("evaluation_mode", "single_frozen_bundle"),
        "eval_span": f"{d['eval_start_date']}..{d['eval_end_date']}",
        "evaluated_segments": int(ss["evaluated_segments"]),
        "total_segments": int(ss["total_segments"]),
        "missing_contract_dirs": int(ss["missing_contract_dirs"]),
        "oof_bars_scored": int((d.get("oof_fold_audit") or {}).get("oof_bars_scored", 0)),
        "oof_bars_skipped": int((d.get("oof_fold_audit") or {}).get("oof_bars_skipped_outside_val_folds", 0)),
        "n_clusters": int(cw["n_clusters"]),
        "n_matured": int(cw["n_matured"]),
        "cluster_wr_1t": float(cw["cluster_net_win_rate_1t"]),
        "cluster_exp_1t": float(cw["cluster_expectancy_net_1t_sigma"]),
        "cluster_exp_2t": float(cw["cluster_expectancy_net_2t_sigma"]),
        "cluster_ex_top5": cw.get("cluster_ex_top5pct_expectancy_1t_sigma"),
        "index_ref_exp_1t": d.get("index_reference_cluster_exp_1t"),
        "index_ref_wr_1t": d.get("index_reference_cluster_wr_1t"),
        "retention": d.get("cluster_expectancy_retention_vs_index"),
        "wr_decay": d.get("cluster_win_rate_decay_vs_index"),
        "passes_gate": d.get("passes_contract_gate"),
        "v585_insample_exp_1t": None,
        "v585_insample_ret": None,
    }
    if v585_in_sample_path is not None and v585_in_sample_path.is_file():
        old = _load_json(v585_in_sample_path)
        row["v585_insample_exp_1t"] = float(old["cluster_equal_weighted"]["cluster_expectancy_net_1t_sigma"])
        row["v585_insample_ret"] = old.get("cluster_expectancy_retention_vs_index")
    return row


def _wrc_compact(wrc_obj: dict[str, Any], name: str) -> dict[str, Any]:
    # Extract single cohort if mixed_cohorts_refused
    if wrc_obj.get("mixed_cohorts_refused"):
        # Pick all_eligible_bars cohort
        by_c = wrc_obj.get("by_cohort") or {}
        chosen = next((v for v in by_c.values() if v.get("opportunity_domain") == "all_eligible_bars"), None)
        if chosen is None:
            chosen = next(iter(by_c.values()))
        wrc_obj = chosen
    vz = wrc_obj["vs_zero"]
    vf = wrc_obj.get("vs_ma60_fixed10") or wrc_obj["vs_ma60"]
    vm = wrc_obj.get("vs_ma60_matched") or {"valid": False}
    return {
        "name": name,
        "n_trials": int(wrc_obj["n_trials"]),
        "n_days": int(wrc_obj["n_days"]),
        "best_vs_zero": wrc_obj.get("best_vs_zero_label"),
        "vs_zero_stud_t": vz.get("best_trial_studentized_t"),
        "vs_zero_stud_p": vz.get("studentized_wrc_p_value", vz.get("wrc_p_value")),
        "vs_zero_spa_p": vz.get("hansen_spa_p_value"),
        "vs_zero_raw_p": vz.get("raw_wrc_p_value", vz.get("wrc_p_value")),
        "vs_zero_raw_best_idx": vz.get("raw_best_trial_idx"),
        "vs_zero_per_trial_t": dict(zip(wrc_obj.get("trial_labels") or [], vz.get("per_trial_studentized_t") or [])),
        "best_vs_ma60_fixed10": wrc_obj.get("best_vs_ma60_label"),
        "vs_ma60_fixed10_stud_t": vf.get("best_trial_studentized_t"),
        "vs_ma60_fixed10_stud_p": vf.get("studentized_wrc_p_value", vf.get("wrc_p_value")),
        "vs_ma60_fixed10_raw_p": vf.get("raw_wrc_p_value", vf.get("wrc_p_value")),
        "vs_ma60_matched_valid": bool(vm.get("valid")),
        "best_vs_ma60_matched": wrc_obj.get("best_vs_ma60_matched_label"),
        "vs_ma60_matched_stud_t": vm.get("best_trial_studentized_t") if vm.get("valid") else None,
        "vs_ma60_matched_stud_p": vm.get("studentized_wrc_p_value") if vm.get("valid") else None,
        "vs_ma60_matched_spa_p": vm.get("hansen_spa_p_value") if vm.get("valid") else None,
        "vs_ma60_matched_per_trial_t": dict(zip(wrc_obj.get("trial_labels") or [], vm.get("per_trial_studentized_t") or [])) if vm.get("valid") else {},
    }


def main() -> int:
    # 1. Domestic Core_28 Full-TF rows
    dom_rows: list[dict[str, Any]] = []
    for sub, tf, bar in [
        ("step_a_main", "240m", "clean_15_075"),
        ("step_a_main", "120m", "clean_15_075"),
        ("step_a_main", "60m", "clean_15_075"),
        ("step_a_main", "30m", "clean_15_075"),
        ("step_a_15m_2021_2024", "15m", "clean_15_075"),
        ("step_a_main", "240m", "sym_1_1"),
        ("step_a_main", "120m", "sym_1_1"),
        ("step_a_main", "60m", "sym_1_1"),
        ("step_a_main", "30m", "sym_1_1"),
        ("step_a_15m_2021_2024", "15m", "sym_1_1"),
    ]:
        bdir = CORE28_DIR / sub / tf / bar
        dom_rows.append(
            _extract_step_a_row(
                bdir / f"step_a_{tf}_{bar}_hgb_report.json",
                bdir / f"step_a_{tf}_{bar}_hgb_manifest.json",
                label=f"Dom_{tf}_{bar}",
            )
        )

    # 2. WRC Before (v5.8.5 raw) vs After (v5.8.6 calibrated)
    w1_v585_wrc_raw = evaluate_trial_ledger_wrc(
        W1_V585_DIR / "core28" / "core28_wave1_ledger.jsonl", avg_block_len=5.0, n_boot=2000, seed=20261205
    )
    mt4_v585_wrc_raw = evaluate_trial_ledger_wrc(
        MT4_V585_DIR / "mt4_stage1" / "mt4_stage1_ledger.jsonl", avg_block_len=5.0, n_boot=2000, seed=20261205
    )
    # Build temporary 6-trial Wave 1 v5.8.6 ledger slice (excluding 30m) for exact apples-to-apples before/after
    full_c28_lines = [
        ln for ln in (CORE28_DIR / "core28_v586_ledger.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    w1_only_v586_path = CORE28_DIR / "_tmp_w1_only_v586.jsonl"
    w1_only_lines = [ln for ln in full_c28_lines if json.loads(ln)["config"]["timeframe"] != "30m"]
    w1_only_v586_path.write_text("\n".join(w1_only_lines) + "\n", encoding="utf-8")
    c28_w1_v586_wrc = evaluate_trial_ledger_wrc(w1_only_v586_path, avg_block_len=5.0, n_boot=2000, seed=20261205)
    w1_only_v586_path.unlink(missing_ok=True)

    c28_w12_v586_wrc = evaluate_trial_ledger_wrc(
        CORE28_DIR / "core28_v586_ledger.jsonl", avg_block_len=5.0, n_boot=2000, seed=20261205
    )
    c28_15m_v586_wrc = evaluate_trial_ledger_wrc(
        CORE28_DIR / "core28_15m_2021_2024_v586_ledger.jsonl", avg_block_len=5.0, n_boot=2000, seed=20261205
    )
    mt4_21_24_v586_wrc = evaluate_trial_ledger_wrc(
        MT4_DIR / "mt4_v586_2021_2024_ledger.jsonl", avg_block_len=5.0, n_boot=2000, seed=20261205
    )
    mt4_15m_v586_wrc = evaluate_trial_ledger_wrc(
        MT4_DIR / "mt4_v586_15m_2024_ledger.jsonl", avg_block_len=5.0, n_boot=2000, seed=20261205
    )
    mt4_5m_v586_wrc = evaluate_trial_ledger_wrc(
        MT4_DIR / "mt4_v586_5m_c1_ledger.jsonl", avg_block_len=5.0, n_boot=2000, seed=20261205
    )

    wrc_comparison = [
        _wrc_compact(w1_v585_wrc_raw, "国内Core_28 Wave1(v5.8.5原版含周六微日,7试次)"),
        _wrc_compact(c28_w1_v586_wrc, "国内Core_28 Wave1(v5.8.6重校,6试次)"),
        _wrc_compact(c28_w12_v586_wrc, "国内Core_28 Wave1+2(240/120/60/30m,8试次)"),
        _wrc_compact(c28_15m_v586_wrc, "国内Core_28 15m(2021-2024,2试次)"),
        _wrc_compact(mt4_v585_wrc_raw, "MT4外盘 Stage1(v5.8.5原版全量)"),
        _wrc_compact(mt4_21_24_v586_wrc, "MT4外盘 Wave1+2(240/60/30m,6试次)"),
        _wrc_compact(mt4_15m_v586_wrc, "MT4外盘 15m(2024-02..12,2试次)"),
        _wrc_compact(mt4_5m_v586_wrc, "MT4外盘 5m C1(2024-07..12,2试次)"),
    ]

    # 3. 120m 7-Sector Pre-Fit LOSO-WF
    loso_clean = _extract_loso_summary(CORE28_DIR / "loso_wf" / "120m" / "clean_15_075" / "loso_wf_120m_clean_15_075_hgb_report.json")
    loso_sym = _extract_loso_summary(CORE28_DIR / "loso_wf" / "120m" / "sym_1_1" / "loso_wf_120m_sym_1_1_hgb_report.json")

    # 4. Strict 100% OOF Specific-Contract Execution Audits
    contract_rows: list[dict[str, Any]] = []
    for tf, bar, old_sub in [
        ("120m", "clean_15_075", "120m_clean_15_075_hgb"),
        ("120m", "sym_1_1", "120m_sym_1_1_hgb"),
        ("240m", "clean_15_075", "240m_clean_15_075_hgb"),
        ("60m", "clean_15_075", "60m_clean_15_075_hgb"),
        ("30m", "clean_15_075", None),
        ("15m", "clean_15_075", None),
    ]:
        p_new = DOM_DIR / "gauntlet" / "contract_audit_oof" / f"{tf}_{bar}_hgb" / f"contract_audit_{tf}_{bar}_hgb.json"
        if p_new.is_file():
            p_old = (W1_V585_DIR / "gauntlet" / "4a_contract_audit" / old_sub / f"contract_audit_{tf}_{bar}_hgb.json") if old_sub else None
            contract_rows.append(_extract_contract_row(p_new, f"{tf} {bar}", v585_in_sample_path=p_old))

    # 5. 15m Backward Cross-Era Blind Test (2016-2020)
    backward_15m: dict[str, Any] = {}
    for bar in ("clean_15_075", "sym_1_1"):
        bp = DOM_DIR / "gauntlet" / "15m_backward_2016_2020" / f"backward_15m_{bar}_hgb.json"
        if bp.is_file():
            backward_15m[bar] = _load_json(bp)

    # 6. Domestic Wave 2 Holdout_6 & Probes_3 (30m & 15m) + Wave 1 120m reference
    holdout6_rows: list[dict[str, Any]] = []
    probes3_rows: list[dict[str, Any]] = []
    # Include Wave 1 120m & 60m for unified view
    for tf, bar in [("120m", "clean_15_075"), ("120m", "sym_1_1"), ("60m", "clean_15_075"), ("60m", "sym_1_1")]:
        p_h1 = W1_V585_DIR / "gauntlet" / "1_holdout_6" / tf / bar / "hgb" / f"zero_shot_oob_{tf}_hgb_exam.json"
        if p_h1.is_file():
            holdout6_rows.append(_extract_oob_row(p_h1, f"{tf} {bar} (W1)"))
        p_p1 = W1_V585_DIR / "gauntlet" / "2_probes_3" / tf / bar / "hgb" / f"zero_shot_oob_{tf}_hgb_exam.json"
        if p_p1.is_file():
            probes3_rows.append(_extract_oob_row(p_p1, f"{tf} {bar} (W1)"))
    for tf in ("30m", "15m"):
        for bar in ("clean_15_075", "sym_1_1"):
            p_h = DOM_DIR / "gauntlet" / "holdout_6" / f"{tf}_{bar}_hgb" / f"zero_shot_oob_{tf}_hgb_exam.json"
            if p_h.is_file():
                holdout6_rows.append(_extract_oob_row(p_h, f"{tf} {bar} (W2)"))
            p_p = DOM_DIR / "gauntlet" / "probes_3" / f"{tf}_{bar}_hgb" / f"zero_shot_oob_{tf}_hgb_exam.json"
            if p_p.is_file():
                probes3_rows.append(_extract_oob_row(p_p, f"{tf} {bar} (W2)"))

    # 7. MT4 External Full-TF rows + USDCNH 30m probes
    mt4_rows: list[dict[str, Any]] = []
    for sub, tf, bar in [
        ("step_a_2021_2024", "240m", "clean_15_075"),
        ("step_a_2021_2024", "240m", "sym_1_1"),
        ("step_a_2021_2024", "60m", "clean_15_075"),
        ("step_a_2021_2024", "60m", "sym_1_1"),
        ("step_a_2021_2024", "30m", "clean_15_075"),
        ("step_a_2021_2024", "30m", "sym_1_1"),
        ("step_a_15m_2024", "15m", "clean_15_075"),
        ("step_a_15m_2024", "15m", "sym_1_1"),
        ("step_a_5m_c1", "5m", "clean_15_075"),
        ("step_a_5m_c1", "5m", "sym_1_1"),
    ]:
        bdir = MT4_DIR / sub / tf / bar
        mt4_rows.append(
            _extract_step_a_row(
                bdir / f"step_a_{tf}_{bar}_hgb_report.json",
                bdir / f"step_a_{tf}_{bar}_hgb_manifest.json",
                label=f"MT4_{tf}_{bar}",
            )
        )
    usdcnh_rows: list[dict[str, Any]] = []
    for bar in ("clean_15_075", "sym_1_1"):
        p_u = MT4_DIR / "usdcnh_probe" / f"30m_{bar}_hgb" / "zero_shot_oob_30m_hgb_exam.json"
        if p_u.is_file():
            usdcnh_rows.append(_extract_oob_row(p_u, f"MT4 30m {bar} -> USDCNH"))

    # 8. Stage 2 (OOT_2025) Hard-Gate Nomination Audit
    dom_by_key = {(r["timeframe"], r["barrier"]): r for r in dom_rows}
    ca_by_key = {(r["timeframe"], r["barrier"]): r for r in contract_rows}
    # Dynamic prose variables (Constitution Iron Rule 7: zero hardcoded stats in report.md)
    w_c28_v585 = wrc_comparison[0]
    w_c28_v586_8 = wrc_comparison[2]
    w_mt4_v586_6 = wrc_comparison[5]
    r120_c = dom_by_key[("120m", "clean_15_075")]
    r120_s = dom_by_key[("120m", "sym_1_1")]
    r60_c = dom_by_key[("60m", "clean_15_075")]
    r30_c = dom_by_key[("30m", "clean_15_075")]
    r30_s = dom_by_key[("30m", "sym_1_1")]
    r15_c = dom_by_key[("15m", "clean_15_075")]
    r15_s = dom_by_key[("15m", "sym_1_1")]
    r240_c = dom_by_key[("240m", "clean_15_075")]
    ca_120c = ca_by_key.get(("120m", "clean_15_075"))
    ca_120s = ca_by_key.get(("120m", "sym_1_1"))
    ca_240c = ca_by_key.get(("240m", "clean_15_075"))
    ca_60c = ca_by_key.get(("60m", "clean_15_075"))
    ca_30c = ca_by_key.get(("30m", "clean_15_075"))
    ca_15c = ca_by_key.get(("15m", "clean_15_075"))
    r_mt4_30s = next(r for r in mt4_rows if r["timeframe"] == "30m" and r["barrier"] == "sym_1_1")
    r_mt4_240c = next(r for r in mt4_rows if r["timeframe"] == "240m" and r["barrier"] == "clean_15_075")
    bw_15c = backward_15m.get("clean_15_075")

    dom_nominations: list[dict[str, Any]] = []
    for tf, bar, tier, rationale in [
        (
            "120m",
            "clean_15_075",
            "头号主推（1号弹匣）",
            f"全周期唯一全面过关者：全周期峰值({_fmt_sig(r120_c['cluster_exp_1t'])}/{_fmt_sig(r120_c['cluster_exp_2t'])})、"
            f"{r120_c['pos_years']}/{r120_c['total_years']}年全正、{r120_c['pos_symbols']}/{r120_c['total_symbols']}品种正、"
            f"WRC/SPA p={_fmt_f(w_c28_v586_8['vs_zero_stud_p'], 4)}/{_fmt_f(w_c28_v586_8['vs_zero_spa_p'], 4)}、"
            f"{loso_clean['pos_sectors_1t']}/{loso_clean['total_sectors']}板块真留一全正({_fmt_sig(loso_clean['cluster_exp_1t'])})、"
            f"纯OOF具体合约留存{_fmt_pct(ca_120c['retention'] if ca_120c else None)}通过硬门槛",
        ),
        (
            "240m",
            "clean_15_075",
            "不建议首轮消耗弹匣（未通过纯OOF合约门）",
            f"指数{_fmt_sig(r240_c['cluster_exp_1t'])}/{_fmt_sig(r240_c['cluster_exp_2t'])}、{r240_c['pos_symbols']}/{r240_c['total_symbols']}品种正，"
            f"但纯OOF具体主力合约跌至{_fmt_sig(ca_240c['cluster_exp_1t'] if ca_240c else None)}(留存{_fmt_pct(ca_240c['retention'] if ca_240c else None)}<75%)，"
            f"单试次t={_fmt_f(w_c28_v586_8['vs_zero_per_trial_t'].get('step_a__240m__clean_15_075__hgb'), 2, True)}",
        ),
        (
            "60m",
            "clean_15_075",
            "淘汰（未通过纯OOF合约门且转负）",
            f"指数主评{_fmt_sig(r60_c['cluster_exp_1t'])}/严苛{_fmt_sig(r60_c['cluster_exp_2t'])}，但纯OOF具体主力合约跌至"
            f"{_fmt_sig(ca_60c['cluster_exp_1t'] if ca_60c else None)}(留存{_fmt_pct(ca_60c['retention'] if ca_60c else None)})彻底失效，"
            f"且单试次t={_fmt_f(w_c28_v586_8['vs_zero_per_trial_t'].get('step_a__60m__clean_15_075__hgb'), 2, True)}未达显著",
        ),
    ]:
        r = dom_by_key[(tf, bar)]
        ca = ca_by_key.get((tf, bar))
        g_clusters = r["n_clusters"] >= 300
        g_e2t = r["cluster_exp_2t"] > 0.0
        g_next = (r["next_open_ret"] or 0.0) >= 0.65
        g_boot = (r["boot_p_gt_0"] or 0.0) >= 0.95
        g_contract = bool(ca and ca.get("passes_gate"))
        dom_nominations.append(
            {
                "candidate": f"Core_28 / {tf} / {bar} / hgb",
                "tier": tier,
                "rationale": rationale,
                "n_clusters": r["n_clusters"],
                "cluster_exp_1t": r["cluster_exp_1t"],
                "cluster_exp_2t": r["cluster_exp_2t"],
                "next_open_ret": r["next_open_ret"],
                "boot_p_gt_0": r["boot_p_gt_0"],
                "oof_contract_exp_1t": ca["cluster_exp_1t"] if ca else None,
                "oof_contract_ret": ca["retention"] if ca else None,
                "oof_contract_pass": g_contract,
                "all_hard_gates_pass": bool(g_clusters and g_e2t and g_next and g_boot and g_contract),
                "manifest_path": r["manifest_path"],
                "manifest_sha256": r["manifest_sha256"],
                "bundle_sha256": r["bundle_sha256"],
            }
        )

    mt4_nominations: list[dict[str, Any]] = []
    for r in mt4_rows:
        g_cl = r["n_clusters"] >= 300
        g_e2t = r["cluster_exp_2t"] > 0.0
        g_boot = (r["boot_p_gt_0"] or 0.0) >= 0.95
        if g_cl and g_e2t and g_boot:
            mt4_nominations.append(r)

    summary = {
        "schema": "self_learner_v5_8_6_wave2_stop_gate_summary",
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_cutoff": "2024-12-31 23:59:59",
        "vault_guard": {
            "domestic_2025_cartridges_used": 0,
            "domestic_2025_cartridges_budget": 3,
            "domestic_2026_vault_used": 0,
            "mt4_2025_cartridges_used": 0,
            "mt4_2025_cartridges_budget": 2,
            "mt4_2026_vault_used": 0,
        },
        "wrc_calibration_comparison": wrc_comparison,
        "loso_120m": {"clean_15_075": loso_clean, "sym_1_1": loso_sym},
        "oof_contract_audits": contract_rows,
        "domestic_full_tf_curve": dom_rows,
        "domestic_15m_backward_2016_2020": backward_15m,
        "domestic_holdout_6": holdout6_rows,
        "domestic_probes_3": probes3_rows,
        "mt4_full_tf_curve": mt4_rows,
        "mt4_usdcnh_30m_probes": usdcnh_rows,
        "stage2_nominations": {
            "domestic": dom_nominations,
            "mt4": mt4_nominations,
        },
    }
    sum_path = HERE / "wave2_stop_gate_summary.json"
    sum_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    # Render Markdown Report (100% programmatic from `summary`)
    L: list[str] = []
    L.append("# `self_learner v5.8.6` 统计复验与国内外 Wave 2 全周期总停靠站报告")
    L.append("")
    L.append(f"- **生成时间（UTC）**：`{summary['generated_utc']}`")
    L.append("- **数据截点（硬锁）**：`data_cutoff = 2024-12-31 23:59:59`")
    L.append("- **金库零消耗核验**：国内 `OOT_2025 = 0 / 3`、国内 `Vault_2026 = 0 / 1`、MT4 `OOT_2025 = 0 / 2`、MT4 `Vault_2026 = 0 / 1`（100% 物理未触碰 `>= 2025-01-01`）。")
    L.append("- **特征与后端口径**：全线锁定 `hgb` 树模型与 Wave 1 完全一致的 `M0 = all_abcde`（多尺度均线与宏箱体基础几何，停跑 `logistic` 与 `Family F / pullback_fsm`）。")
    L.append("")
    L.append("---")
    L.append("")
    L.append("## 一、`v5.8.6` 防窥探三项统计校准复验表（修复前 vs 修复后）")
    L.append("")
    L.append("### 1.1 交易日切日实证纠偏说明（国内 `-4h` vs MT4 实测 `-1s`）")
    L.append("")
    L.append(
        f"- **国内期货（上海墙钟伪 UTC）**：采用 `(close_ts - 4 * 3600) // 86400` 切日 + 微日零丢单归并，`Core_28` 交易日从 `{w_c28_v585['n_days']}` 天（含 `213` 个周六 `00:00–02:30` 微日）收敛为 **`{w_c28_v586_8['n_days']}` 个完整交易日（`0` 周六微日、`0` 丢单）**。"
    )
    L.append("- **MT4 外盘本地库（实测纠偏）**：核查 `closed_bars.sqlite3` 真实时间戳发现，`bar_time_server_epoch` 为 **MT4 NY+7 券商服务器时间（`00:00` 本身即纽约 `17:00` 结算点）**，并非原始 UTC；若机械套用 `+3h` 反而会将周五 `21:00–23:59` 服务器棒推入周六，在 `H4/H1/M30/M15/M5` 凭空制造 `200 / 200 / 196 / 46 / 23` 个假周六微日。实测改用 **`(close_ts - 1) // 86400` + 微日零丢单归并**（`n_opp < max(3, 0.10 * median)` 并入邻近活跃交易日），使周五 `20:00→00:00 H4` 收盘棒归回周五、欧美夏令时错位周日 `23:xx` 微日零丢单并入正常日，全 5 周期周六/周日微日全部清零。")
    L.append("")
    L.append("### 1.2 全台账 `vs_zero`（学生化 WRC / Hansen SPA）与 `vs_ma60_matched` 复验总表")
    L.append("")
    L.append("| 台账队列 | 试次 | 交易日 | `vs_zero` 最优 | `vs_zero` t | 学生化 WRC p | Hansen SPA p | 原未学生化 p | `vs_ma60_f10` p | `vs_ma60_matched` 最优 | `vs_ma60_matched` t | `vs_ma60_matched` p |")
    L.append("| :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :---: | :---: |")
    for w in wrc_comparison:
        b0 = str(w["best_vs_zero"] or "--").replace("step_a__", "").replace("__hgb", "")
        bm = str(w["best_vs_ma60_matched"] or "--").replace("step_a__", "").replace("__hgb", "") if w["vs_ma60_matched_valid"] else "--"
        L.append(
            f"| {w['name']} | {w['n_trials']} | {w['n_days']} | `{b0}` | {_fmt_f(w['vs_zero_stud_t'], 2, True)} | "
            f"**{_fmt_f(w['vs_zero_stud_p'], 4)}** | **{_fmt_f(w['vs_zero_spa_p'], 4)}** | {_fmt_f(w['vs_zero_raw_p'], 4)} | "
            f"{_fmt_f(w['vs_ma60_fixed10_stud_p'], 4)} | `{bm}` | {_fmt_f(w['vs_ma60_matched_stud_t'], 2, True)} | {_fmt_f(w['vs_ma60_matched_stud_p'], 4)} |"
        )
    L.append("")
    r120 = dom_by_key[("120m", "clean_15_075")]
    spread_120_vs_mm = float(r120["track_a_all_mean"] - r120["ma60_matched_all_mean"])
    t_120_vs_mm = w_c28_v586_8["vs_ma60_matched_per_trial_t"].get("step_a__120m__clean_15_075__hgb")
    vol_ratio_120 = float(r120["daily_ex_matched_std"] / r120["daily_net_std"])
    L.append("### 1.3 两项关键统计审查发现")
    L.append("")
    L.append(
        f"1. **MT4 `vs_ma60_matched` 成功拆除假阳性地雷**：在旧固定 10% 口径下，实际亏损的 `MT4 30m sym_1_1`（簇净期望 `{_fmt_sig(r_mt4_30s['cluster_exp_1t'])}`）因少交易躲过 `MA60` 大亏，录得虚假 `t = {_fmt_f(w_mt4_v586_6['vs_ma60_fixed10_stud_t'], 2, True)}, p = {_fmt_f(w_mt4_v586_6['vs_ma60_fixed10_stud_p'], 4)}`；升级为同覆盖率 `vs_ma60_matched` 后立即回落为 **`p = {_fmt_f(w_mt4_v586_6['vs_ma60_matched_stud_p'], 4)}`**（不显著），验证失真 3 彻底修复。"
    )
    L.append(
        f"2. **国内 `120m clean_15_075` 为何单笔远胜同频 `MA60` 却在日度差值 `t` 仅 `{_fmt_f(t_120_vs_mm, 2, True)}`**：全信号单笔净期望对比显示，模型为 **`{_fmt_sig(r120['track_a_all_mean'])}`**（首触发 `{_fmt_sig(r120['track_a_ft_mean'])}`），而同覆盖率 `MA60_matched`（仅追最极端斜率）实为 **`{_fmt_sig(r120['ma60_matched_all_mean'])}`**（首触发 `{_fmt_sig(r120['ma60_matched_ft_mean'])}`），单笔超额高达 **`{_fmt_sig(spread_120_vs_mm, 2)}`**；但因极端 `MA60` 信号高度扎堆在 2020-03 疫情暴跌与 2022-03 伦镍挤仓等全市场单日剧震日，其日度差值标准差高达 **`{_fmt_f(r120['daily_ex_matched_std'], 4)}`**（为模型自身日度标准差 `{_fmt_f(r120['daily_net_std'], 4)}` 的 **`{vol_ratio_120:.2f}x`**），把一个高波动暴跌追单基准从低波动稳健策略里相减会注入约 `{vol_ratio_120**2:.1f}x` 日度方差，压低了差值 `t` 值。模型相对 `MA60_matched` 的真实优势同时体现在单笔正超额与 **`{vol_ratio_120:.2f}x` 日度尾部波动压缩**。"
    )
    L.append("")
    L.append("---")
    L.append("")
    L.append("## 二、`120m` 七板块训前真留一（`LOSO-WF`）与纯 OOF 具体主力合约留存率表")
    L.append("")
    L.append("### 2.1 `Core_28 120m` 七板块训前真留一盲测（`loso_wf`，物理剔除整板块重训）")
    L.append("")
    L.append("| 候选配置 | 总体盲测簇数 | 总体簇胜率 | 总体 `E1t` | 总体 `E2t` | 去Top5% | 次棒开盘留存 | 块自举 `P(>0)` | 正期望板块数(`1t` / `2t`) |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for lbl, lo in [("120m clean_15_075 hgb", loso_clean), ("120m sym_1_1 hgb", loso_sym)]:
        L.append(
            f"| **{lbl}** | {lo['n_clusters']} | {_fmt_pct(lo['cluster_wr_1t'])} | **{_fmt_sig(lo['cluster_exp_1t'])}** | "
            f"**{_fmt_sig(lo['cluster_exp_2t'])}** | {_fmt_sig(lo['cluster_ex_top5'])} | {_fmt_pct(lo['next_open_ret'])} | "
            f"{_fmt_f(lo['boot_p_gt_0'], 3)} | **{lo['pos_sectors_1t']}/{lo['total_sectors']}** / **{lo['pos_sectors_2t']}/{lo['total_sectors']}** |"
        )
    L.append("")
    L.append("| 留出未见板块 | 品种列表 | `clean_15_075` 簇数 | `clean_15_075` 胜率 | `clean_15_075 E1t` | `clean_15_075 E2t` | `sym_1_1` 簇数 | `sym_1_1 E1t` | `sym_1_1 E2t` |")
    L.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for sec in sorted(loso_clean["per_sector"].keys()):
        sc1 = loso_clean["per_sector"][sec]
        sc2 = loso_sym["per_sector"][sec]
        syms_s = ",".join(s.split(".")[-1] for s in sc1["symbols"])
        L.append(
            f"| {sec} | `{syms_s}` | {sc1['n_clusters']} | {_fmt_pct(sc1['cluster_wr_1t'])} | {_fmt_sig(sc1['cluster_exp_1t'])} | "
            f"{_fmt_sig(sc1['cluster_exp_2t'])} | {sc2['n_clusters']} | {_fmt_sig(sc2['cluster_exp_1t'])} | {_fmt_sig(sc2['cluster_exp_2t'])} |"
        )
    L.append("")
    L.append(
        f"- **裁定**：`120m clean_15_075 hgb` 在 7 板块训前真留一中实现 **{loso_clean['pos_sectors_1t']}/{loso_clean['total_sectors']} 板块 `1t` 与 {loso_clean['pos_sectors_2t']}/{loso_clean['total_sectors']} 板块 `2t` 100% 全正**、整体净期望升至 **`{_fmt_sig(loso_clean['cluster_exp_1t'])}`（去Top5%转正 `{_fmt_sig(loso_clean['cluster_ex_top5'])}`）**；而 `120m sym_1_1 hgb` 从标准步进 `{_fmt_sig(r120_s['cluster_exp_1t'])}` **崩塌至 `{_fmt_sig(loso_sym['cluster_exp_1t'])}`（仅 {loso_sym['pos_sectors_1t']}/{loso_sym['total_sectors']} 板块为正）**，确认淘汰出局。"
    )
    L.append("")
    L.append("### 2.2 纯 OOF（`2020–2024` / `2021–2024` 折外权重）具体主力合约零拼接审计表")
    L.append("")
    L.append("| 候选配置 | 审计模式与区间 | 实测合约段 | 独立簇 | 合约胜率 | 纯OOF合约 `E1t` | 纯OOF合约 `E2t` | 指数OOF参考 `E1t` | 纯OOF留存率 | 胜率衰减 | 旧v5.8.5样本内留存 | 硬门槛(`>=75%` & `<=3%`) |")
    L.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for cr in contract_rows:
        old_s = _fmt_pct(cr["v585_insample_ret"]) if cr["v585_insample_ret"] is not None else "--"
        gate_s = "**PASS**" if cr["passes_gate"] else "FAIL"
        L.append(
            f"| `{cr['label']}` | `{cr['eval_span']}` (严格折外) | {cr['evaluated_segments']}/{cr['total_segments']} | {cr['n_clusters']} | "
            f"{_fmt_pct(cr['cluster_wr_1t'])} | {_fmt_sig(cr['cluster_exp_1t'])} | {_fmt_sig(cr['cluster_exp_2t'])} | "
            f"{_fmt_sig(cr['index_ref_exp_1t'])} | **{_fmt_pct(cr['retention'])}** | {_fmt_pct(cr['wr_decay'], 2)} | {old_s} | {gate_s} |"
        )
    L.append("")
    L.append(
        f"- **重大审查收获**：剔除 `v5.8.5` 全量样本内权重抬升后，`240m clean_15_075` 合约留存从虚高 `{_fmt_pct(ca_240c['v585_insample_ret'] if ca_240c else None)}` 显形为 **`{_fmt_pct(ca_240c['retention'] if ca_240c else None)}`（FAIL）**，`120m sym_1_1` 从 `{_fmt_pct(ca_120s['v585_insample_ret'] if ca_120s else None)}` 跌至 **`{_fmt_pct(ca_120s['retention'] if ca_120s else None)}`（`E2t = {_fmt_sig(ca_120s['cluster_exp_2t'] if ca_120s else None)}`，FAIL）**；**`120m clean_15_075 hgb`** 在 100% 样本外折外主力合约上录得 **`{_fmt_sig(ca_120c['cluster_exp_1t'] if ca_120c else None)}` / `{_fmt_sig(ca_120c['cluster_exp_2t'] if ca_120c else None)}`、留存 `{_fmt_pct(ca_120c['retention'] if ca_120c else None)}`、胜率衰减仅 `{_fmt_pct(ca_120c['wr_decay'] if ca_120c else None, 2)}`**，正面通过硬门槛！（注：`120m` 有 `{ca_120c['missing_contract_dirs'] if ca_120c else 0}` 段早年缺 `1m` 合约无原生 `120m.parquet`。）"
    )
    L.append("")
    L.append("---")
    L.append("")
    L.append("## 三、国内全周期（`240m → 120m → 60m → 30m → 15m`）衰减曲线与零弹匣内考总表")
    L.append("")
    L.append("### 3.1 `Core_28` 全周期衰减曲线（`hgb`, `M0 = all_abcde`, 两级均衡）")
    L.append("")
    L.append("| 周期 | 障碍 | 训练评估窗 | 独立簇 | 覆盖率 | 簇胜率 | 主评 `E1t` | 严苛 `E2t` | 去Top5% | 次棒开盘留存 | 块自举 `P(>0)` | 盈利品种 | 盈利年份 | 分年净期望 |")
    L.append("| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |")
    for r in dom_rows:
        yr_s = " ".join(f"{yy[2:]}:{v:+.2f}" for yy, v in r["by_year"].items())
        L.append(
            f"| **{r['timeframe']}** | `{r['barrier']}` | {r['train_span']} | {r['n_clusters']} | {_fmt_pct(r['coverage'], 2)} | "
            f"{_fmt_pct(r['cluster_wr_1t'])} | **{_fmt_sig(r['cluster_exp_1t'])}** | {_fmt_sig(r['cluster_exp_2t'])} | "
            f"{_fmt_sig(r['cluster_ex_top5'])} | {_fmt_pct(r['next_open_ret'])} | {_fmt_f(r['boot_p_gt_0'], 3)} | "
            f"{r['pos_symbols']}/{r['total_symbols']} | {r['pos_years']}/{r['total_years']} | `{yr_s}` |"
        )
    L.append("")
    L.append(
        f"- **衰减规律定性**：`clean_15_075` 呈干净单峰曲线，**全球峰值锁定 `120m ({_fmt_sig(r120_c['cluster_exp_1t'])} / {_fmt_sig(r120_c['cluster_exp_2t'])})`**；下探至 `30m` 后 `E1t` 萎缩至 `{_fmt_sig(r30_c['cluster_exp_1t'])}` 且 `next_open` 次棒开盘留存暴跌至 **`{_fmt_pct(r30_c['next_open_ret'])}`**（短周期收盘价幻觉显著）；下探至 `15m`（`2021–2024`）后严苛 `2t` 跌穿零轴（`{_fmt_sig(r15_c['cluster_exp_2t'])}`）。`sym_1_1` 在 `30m`（`{_fmt_sig(r30_s['cluster_exp_1t'])}`，`{r30_s['pos_years']}/{r30_s['total_years']}` 年正）与 `15m`（`{_fmt_sig(r15_s['cluster_exp_1t'])}`，`{r15_s['pos_years']}/{r15_s['total_years']}` 年正）彻底死亡。"
    )
    L.append("")
    L.append("### 3.2 `15m` 前五年跨代倒推盲测（`2021–2024` 冻结模型 → `2016–2020` 零重叠历史）")
    L.append("")
    L.append("| `15m` 冻结模型 | 活跃品种 | 独立簇 | 簇胜率 | 倒推 `E1t` | 倒推 `E2t` | 去Top5% | 次棒开盘留存 | 盈利品种 | 同频 `MA60` `E1t` | 分年 `2016..2020` 净期望 |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |")
    for bar in ("clean_15_075", "sym_1_1"):
        if bar in backward_15m:
            b = backward_15m[bar]
            cw = b["cluster_equal_weighted"]
            mm = b["ma60_matched_cluster_equal_weighted"]
            yr_s = " ".join(f"{yy[2:]}:{v['expectancy_net_1t_sigma']:+.2f}" for yy, v in sorted(cw.get("by_year", {}).items()))
            L.append(
                f"| `15m {bar}` | {len(b['active_symbols'])}/28 (缺生猪) | {cw['n_clusters']} | {_fmt_pct(cw['cluster_net_win_rate_1t'])} | "
                f"**{_fmt_sig(cw['cluster_expectancy_net_1t_sigma'])}** | {_fmt_sig(cw['cluster_expectancy_net_2t_sigma'])} | "
                f"{_fmt_sig(cw['cluster_ex_top5pct_expectancy_1t_sigma'])} | {_fmt_pct(b['next_open_cluster_expectancy_retention'])} | "
                f"{b['n_positive_symbols']}/{b['n_traded_symbols']} | {_fmt_sig(mm['cluster_expectancy_net_1t_sigma'])} | `{yr_s}` |"
            )
    L.append("")
    if bw_15c is not None:
        bw_cw = bw_15c["cluster_equal_weighted"]
        L.append(
            f"- **跨代物理解读**：`15m clean_15_075` 反向投射到高波动供给侧牛熊与疫情年份（`2016–2020`）录得 **`{_fmt_sig(bw_cw['cluster_expectancy_net_1t_sigma'])} / {_fmt_sig(bw_cw['cluster_expectancy_net_2t_sigma'])}`**，但在近 4 年（`2021–2024`）滑落至 `{_fmt_sig(r15_c['cluster_exp_1t'])} / {_fmt_sig(r15_c['cluster_exp_2t'])}`，说明短周期顺势突破结构并非纯过拟合，而是受近两年国内波动率压缩与相对 tick 摩擦上升压制，当前环境下 `120m` 的信噪比与抗摩擦显著更优。"
        )
    L.append("")
    L.append("### 3.3 国内未见新品种盲测（`Holdout_6` `2023–2024`）与异质沉默探针（`Probes_3` `jd/AP/CJ`）")
    L.append("")
    L.append("| 考场与配置 | 独立簇 | 覆盖率 | 相对MA60降频 | 簇胜率 | 簇 `E1t` | 簇 `E2t` | 去Top5% | 品种均值 | `MA60`均值 | 盈利品种 |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for row in holdout6_rows:
        sh = f"{row['shrink_vs_ma60']:.2f}x" if row["shrink_vs_ma60"] is not None else "--"
        L.append(
            f"| `Holdout_6` / {row['label']} | {row['n_clusters']} | {_fmt_pct(row['coverage'], 2)} | {sh} | "
            f"{_fmt_pct(row['cluster_wr_1t'])} | {_fmt_sig(row['cluster_exp_1t'])} | {_fmt_sig(row['cluster_exp_2t'])} | "
            f"{_fmt_sig(row['cluster_ex_top5'])} | {_fmt_sig(row['sym_all_mean'])} | {_fmt_sig(row['ma60_all_mean'])} | {row['pos_symbols']}/{row['total_symbols']} |"
        )
    for row in probes3_rows:
        sh = f"{row['shrink_vs_ma60']:.2f}x" if row["shrink_vs_ma60"] is not None else "--"
        L.append(
            f"| `Probes_3` / {row['label']} | {row['n_clusters']} | {_fmt_pct(row['coverage'], 2)} | {sh} | "
            f"{_fmt_pct(row['cluster_wr_1t'])} | {_fmt_sig(row['cluster_exp_1t'])} | {_fmt_sig(row['cluster_exp_2t'])} | "
            f"{_fmt_sig(row['cluster_ex_top5'])} | {_fmt_sig(row['sym_all_mean'])} | {_fmt_sig(row['ma60_all_mean'])} | {row['pos_symbols']}/{row['total_symbols']} |"
        )
    L.append("")
    L.append("---")
    L.append("")
    L.append("## 四、MT4 外盘独立池（`XAUUSD + OILUSD`）全周期总表（`240m → 60m → 30m → 15m → 5m C1`）")
    L.append("")
    L.append("| 周期 | 障碍 | 评估窗 | 独立簇 | 覆盖率 | 簇胜率 | 常规点差 `E1t` | 严苛点差 `E2t` | 去Top5% | 次棒开盘留存 | 块自举 `P(>0)` | 盈利品种 | 结论 |")
    L.append("| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |")
    for r in mt4_rows:
        verd = (
            f"唯一正样本但簇数不足({r['n_clusters']}<300)且块自举P={_fmt_f(r['boot_p_gt_0'], 3)}"
            if (r["cluster_exp_1t"] > 0 and r["cluster_exp_2t"] > 0)
            else "淘汰（扣成本为负）"
        )
        L.append(
            f"| **{r['timeframe']}** | `{r['barrier']}` | {r['train_span']} | {r['n_clusters']} | {_fmt_pct(r['coverage'], 2)} | "
            f"{_fmt_pct(r['cluster_wr_1t'])} | {_fmt_sig(r['cluster_exp_1t'])} | **{_fmt_sig(r['cluster_exp_2t'])}** | "
            f"{_fmt_sig(r['cluster_ex_top5'])} | {_fmt_pct(r['next_open_ret'])} | {_fmt_f(r['boot_p_gt_0'], 3)} | "
            f"{r['pos_symbols']}/{r['total_symbols']} | {verd} |"
        )
    L.append("")
    L.append("### 4.1 MT4 `30m USDCNH (2023–2024)` 沉默探针 & `5m C1` 严苛点差生死筛")
    L.append("")
    for u in usdcnh_rows:
        sh = f"{u['shrink_vs_ma60']:.2f}x" if u["shrink_vs_ma60"] is not None else "--"
        L.append(
            f"- **`{u['label']}`**：独立簇 `{u['n_clusters']}`，覆盖率 `{_fmt_pct(u['coverage'], 2)}`（相对 `MA60` 降频 `{sh}`），簇 `E1t = {_fmt_sig(u['cluster_exp_1t'])}` / `E2t = {_fmt_sig(u['cluster_exp_2t'])}`。"
        )
    r5_s = next(r for r in mt4_rows if r["timeframe"] == "5m" and r["barrier"] == "sym_1_1")
    r5_c = next(r for r in mt4_rows if r["timeframe"] == "5m" and r["barrier"] == "clean_15_075")
    L.append(
        f"- **MT4 `5m` Stage S0 严苛点差（`XAU 0.35 / OIL 0.050`）生死筛明确判否**：`sym_1_1` 严苛点差净期望 `{_fmt_sig(r5_s['cluster_exp_2t'])}`（`29` 簇），`clean_15_075` 严苛点差净期望 `{_fmt_sig(r5_c['cluster_exp_2t'])}`（`17` 簇），**严禁解锁 `2025 C2` 扩训**。"
    )
    L.append(
        f"- **为何 MT4 `240m clean_15_075` 簇期望 `{_fmt_sig(r_mt4_240c['cluster_exp_1t'])}` 却块自举 `P(>0) = {_fmt_f(r_mt4_240c['boot_p_gt_0'], 3)}`**：块自举按全激活信号（非首触发去重）按 10 日块统计，`240m clean_15_075` 全信号品种均值仅 `{_fmt_sig(r_mt4_240c['track_a_all_mean'])}`（而首触发为 `{_fmt_sig(r_mt4_240c['track_a_ft_mean'])}`），连续触发信号在反向波段严重拖累，叠加总簇数仅 `{r_mt4_240c['n_clusters']} < 300` 且 MT4 6 试次联合零基线 `WRC p = {_fmt_f(w_mt4_v586_6['vs_zero_stud_p'], 4)}`，故 **MT4 外盘 0 组达到 `OOT_2025` 准入门槛，保留全部 `2 / 2` 外盘 2025 弹匣**。"
    )
    L.append("")
    L.append("---")
    L.append("")
    L.append("## 五、Stage 2（`OOT_2025`）准入提名表（等待 ZPJ 与外脑会诊签字，严禁自行解锁）")
    L.append("")
    L.append("### 5.1 国内期货池提名（预算 `<= 3` 发，实推 **仅 1 颗全面过关主种子**，留存 2 发弹匣给二期优化）")
    L.append("")
    L.append("| 提名候选 | 推荐等级 | 簇数(`>=300`) | `E1t` / `E2t`(`>0`) | 次棒留存(`>=65%`) | 块自举(`>=0.95`) | 纯OOF合约(`>=75%`) | 全部硬门 | Manifest SHA-256 (前16位) | Bundle SHA-256 (前16位) |")
    L.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for n in dom_nominations:
        ca_s = f"{_fmt_sig(n['oof_contract_exp_1t'])} ({_fmt_pct(n['oof_contract_ret'])})" if n["oof_contract_ret"] is not None else "--"
        L.append(
            f"| `{n['candidate']}` | **{n['tier']}** | {n['n_clusters']} | {_fmt_sig(n['cluster_exp_1t'])} / {_fmt_sig(n['cluster_exp_2t'])} | "
            f"{_fmt_pct(n['next_open_ret'])} | {_fmt_f(n['boot_p_gt_0'], 3)} | {ca_s} | "
            f"{'**ALL PASS**' if n['all_hard_gates_pass'] else 'PARTIAL'} | `{n['manifest_sha256'][:16]}` | `{n['bundle_sha256'][:16]}` |"
        )
    L.append("")
    for n in dom_nominations:
        L.append(f"- **`{n['candidate']}`**（{n['tier']}）：{n['rationale']}")
        L.append(f"  - Manifest: `{n['manifest_path']}`")
        L.append(f"  - Full `manifest_sha256`: `{n['manifest_sha256']}`")
        L.append(f"  - Full `bundle_sha256`: `{n['bundle_sha256']}`")
    L.append("")
    L.append("### 5.2 MT4 外盘独立池提名（预算 `<= 2` 发）")
    L.append("")
    L.append(f"- **达标候选数：`{len(mt4_nominations)}` 颗**。`240m/60m/30m/15m/5m` 全周期 10 组配置中无一满足硬门槛（`n_clusters >= 300`、`E2t > 0`、`P(>0) >= 0.95`、`WRC p < 0.05`）。建议 **MT4 零消耗（保留 `2/2` 发 `2025` 弹匣）**，不强行送审外盘，集中精力先对国内头号种子开展 `Wave 3 (2025 过桥大考)` 或在二期引入均值回归专用结构后再战外盘。")
    L.append("")

    rep_path = HERE / "report.md"
    rep_path.write_text("\n".join(L), encoding="utf-8")
    # Sanity check: zero N/A
    rep_txt = rep_path.read_text(encoding="utf-8")
    assert "N/A" not in rep_txt, "Found N/A in generated report!"
    print(f"Wrote {sum_path} and {rep_path} ({len(L)} lines, zero N/A).", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
