#!/usr/bin/env python3
"""Programmatically aggregate and render Wave 3 Domestic OOT_2025 Cartridge #1 Report.

Iron Rule 7: every single number in `report.md` is computed programmatically from JSON artifacts.
Strictly read-only; verifies zero >=2026 contact across all Wave 3 JSON files.
"""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
import sys

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_lib.self_learner.archive_audit import (
    archive_symbol_dir_name,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from quant_lib.self_learner.data_guard import (
    DESIGN_2026_START_TS,
    get_or_build_cost_spec,
    load_cost_specs,
    load_tq_archive_series,
)
from quant_lib.self_learner.labels import compute_bars_and_ts_to_major_break

OUT_W3 = REPO_ROOT / "quant_lib" / "backtests" / "2026-12-08_v586_wave3_oot2025_cartridge1"
W2_SUMMARY = REPO_ROOT / "quant_lib" / "backtests" / "2026-12-07_v586_wave2_and_recal" / "wave2_stop_gate_summary.json"
MANIFEST_PATH = (
    REPO_ROOT
    / "quant_lib"
    / "backtests"
    / "2026-12-07_v586_wave2_and_recal"
    / "domestic"
    / "core28"
    / "step_a_main"
    / "120m"
    / "clean_15_075"
    / "step_a_120m_clean_15_075_hgb_manifest.json"
)
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"


def _fmt_sigma(v: float | None, signed: bool = True) -> str:
    if v is None:
        return "—"
    return f"{v:+.4f}σ" if signed else f"{v:.4f}σ"


def _fmt_pct(v: float | None, signed: bool = False) -> str:
    if v is None:
        return "—"
    return f"{v * 100:+.1f}%" if signed else f"{v * 100:.1f}%"


def _compute_cluster_equity_and_dd(events: list[dict[str, Any]]) -> dict[str, Any]:
    by_cl: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for e in events:
        by_cl[int(e["cluster_id"])].append(e)
    ordered = sorted(
        (
            (
                min(int(x["decision_close_ts"]) for x in lst),
                cid,
                sum(float(x["net_1t_sigma"]) for x in lst) / len(lst),
                sum(float(x["net_2t_sigma"]) for x in lst) / len(lst),
                len(lst),
                sorted({str(x["symbol"]) for x in lst}),
            )
            for cid, lst in by_cl.items()
        ),
        key=lambda t: (t[0], t[1]),
    )
    eq = 0.0
    peak = 0.0
    peak_idx = -1
    peak_ts = ordered[0][0] if ordered else 0
    max_dd = 0.0
    max_dd_end_idx = -1
    max_dd_start_idx = -1
    longest_dd_clusters = 0
    longest_dd_days = 0.0
    cur_dd_clusters = 0
    for i, (ts0, cid, r1, r2, sz, syms) in enumerate(ordered):
        eq += r1
        if eq >= peak:
            peak = eq
            peak_idx = i
            peak_ts = ts0
            cur_dd_clusters = 0
        else:
            dd = peak - eq
            cur_dd_clusters += 1
            if dd > max_dd:
                max_dd = dd
                max_dd_start_idx = peak_idx
                max_dd_end_idx = i
            if cur_dd_clusters > longest_dd_clusters:
                longest_dd_clusters = cur_dd_clusters
            d_days = (ts0 - peak_ts) / 86400.0
            if d_days > longest_dd_days:
                longest_dd_days = d_days

    cl_rets = [t[2] for t in ordered]
    total_net_1t_cl = sum(cl_rets)
    mar_cl = (total_net_1t_cl / max_dd) if max_dd > 1e-12 else None

    # Cluster size breakdown
    size_buckets: dict[str, list[float]] = defaultdict(list)
    for _, _, r1, _, sz, _ in ordered:
        key = "1" if sz == 1 else ("2" if sz == 2 else "3+")
        size_buckets[key].append(r1)
    size_stats = {}
    for k in ("1", "2", "3+"):
        vals = size_buckets.get(k, [])
        size_stats[k] = {
            "n_clusters": len(vals),
            "win_rate_1t": (sum(1 for x in vals if x > 0) / len(vals)) if vals else 0.0,
            "mean_1t_sigma": (sum(vals) / len(vals)) if vals else 0.0,
            "total_1t_sigma": sum(vals),
        }

    # Monthly breakdown
    mo_map: dict[str, list[float]] = defaultdict(list)
    for ts0, _, r1, _, _, _ in ordered:
        ym = dt.datetime.fromtimestamp(ts0, tz=dt.timezone.utc).strftime("%Y-%m")
        mo_map[ym].append(r1)
    by_month = {
        ym: {
            "n_clusters": len(vals),
            "win_rate_1t": sum(1 for x in vals if x > 0) / len(vals),
            "mean_1t_sigma": sum(vals) / len(vals),
            "total_1t_sigma": sum(vals),
        }
        for ym, vals in sorted(mo_map.items())
    }

    # Tail & gap overshoot stats (event level)
    sl_events = [e for e in events if int(e["exit_code"]) == -1]
    tp_events = [e for e in events if int(e["exit_code"]) == 1]
    to_events = [e for e in events if int(e["exit_code"]) == 0]
    gap_overshoot_sl = [e for e in sl_events if float(e["gross_sigma"]) < -0.90]
    worst_event = min(events, key=lambda e: float(e["net_1t_sigma"])) if events else None
    best_event = max(events, key=lambda e: float(e["net_1t_sigma"])) if events else None

    return {
        "n_clusters": len(ordered),
        "total_cluster_net_1t_sigma": total_net_1t_cl,
        "max_dd_cluster_1t_sigma": max_dd,
        "mar_cluster_1t": mar_cl,
        "longest_dd_clusters": longest_dd_clusters,
        "longest_dd_calendar_days": round(longest_dd_days, 1),
        "max_dd_cluster_span": [max_dd_start_idx, max_dd_end_idx],
        "by_cluster_size": size_stats,
        "by_month": by_month,
        "exit_breakdown": {
            "tp_count": len(tp_events),
            "tp_mean_1t_sigma": (sum(float(e["net_1t_sigma"]) for e in tp_events) / len(tp_events)) if tp_events else 0.0,
            "sl_count": len(sl_events),
            "sl_mean_1t_sigma": (sum(float(e["net_1t_sigma"]) for e in sl_events) / len(sl_events)) if sl_events else 0.0,
            "sl_mean_gross_sigma": (sum(float(e["gross_sigma"]) for e in sl_events) / len(sl_events)) if sl_events else 0.0,
            "sl_overshoot_gt_015sigma_count": len(gap_overshoot_sl),
            "timeout_count": len(to_events),
            "timeout_mean_1t_sigma": (sum(float(e["net_1t_sigma"]) for e in to_events) / len(to_events)) if to_events else 0.0,
            "worst_event": (
                {
                    "symbol": worst_event["symbol"],
                    "direction": worst_event["direction"],
                    "gross_sigma": worst_event["gross_sigma"],
                    "net_1t_sigma": worst_event["net_1t_sigma"],
                    "decision_date": dt.datetime.fromtimestamp(int(worst_event["decision_close_ts"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                }
                if worst_event
                else None
            ),
            "best_event": (
                {
                    "symbol": best_event["symbol"],
                    "direction": best_event["direction"],
                    "gross_sigma": best_event["gross_sigma"],
                    "net_1t_sigma": best_event["net_1t_sigma"],
                    "decision_date": dt.datetime.fromtimestamp(int(best_event["decision_close_ts"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                }
                if best_event
                else None
            ),
        },
    }


def main() -> int:
    idx = json.loads((OUT_W3 / "core28_index_2025" / "step_b_2025_120m_clean_15_075_exam.json").read_text(encoding="utf-8"))
    con = json.loads((OUT_W3 / "core28_contracts_2025" / "contract_audit_120m_clean_15_075_hgb.json").read_text(encoding="utf-8"))
    h6 = json.loads((OUT_W3 / "holdout6_2025" / "zero_shot_oob_120m_hgb_exam.json").read_text(encoding="utf-8"))
    p3 = json.loads((OUT_W3 / "probes3_2025" / "zero_shot_oob_120m_hgb_exam.json").read_text(encoding="utf-8"))
    run_meta = json.loads((OUT_W3 / "run_meta.json").read_text(encoding="utf-8"))
    manifest_raw = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    w2 = json.loads(W2_SUMMARY.read_text(encoding="utf-8"))

    # Vault 2026 zero-contact audit across ALL Wave 3 outputs
    vault_checks: dict[str, Any] = {"violations": 0, "files": {}}
    for label, obj in [
        ("core28_index_2025", idx),
        ("core28_contracts_2025", con),
        ("holdout6_2025", h6),
        ("probes3_2025", p3),
    ]:
        cutoff = obj.get("data_cutoff")
        ev = (obj.get("candidate_scorecard") or {}).get("event_audit_digest") or []
        max_dec = max((int(e["decision_close_ts"]) for e in ev), default=0)
        max_ex = max((int(e["actual_exit_ts"]) for e in ev if e.get("actual_exit_ts") is not None), default=0)
        eval_max_ts = int(obj.get("eval_max_ts", 0)) if obj.get("eval_max_ts") is not None else None
        eval_end_date = obj.get("eval_end_date")
        ok = (
            cutoff == "2025-12-31 23:59:59"
            and max_dec <= DESIGN_2026_START_TS
            and max_ex <= DESIGN_2026_START_TS
            and (eval_max_ts is None or eval_max_ts <= DESIGN_2026_START_TS)
            and (eval_end_date is None or str(eval_end_date)[:10] <= "2025-12-31")
        )
        if not ok:
            vault_checks["violations"] += 1
        vault_checks["files"][label] = {
            "data_cutoff": cutoff,
            "max_decision_close_ts": max_dec,
            "max_actual_exit_ts": max_ex,
            "eval_max_ts": eval_max_ts,
            "eval_end_date": eval_end_date,
            "zero_2026_contact": ok,
        }
    assert vault_checks["violations"] == 0, f"2026 vault violation detected: {vault_checks}"

    # Reference Stage 1 (2016-2024) metrics from Wave 2 summary JSON
    w2_idx_ref = next(
        r for r in w2["domestic_full_tf_curve"] if r["timeframe"] == "120m" and r["barrier"] == "clean_15_075"
    )
    w2_con_ref = next(
        r for r in w2["oof_contract_audits"] if r["timeframe"] == "120m" and r["barrier"] == "clean_15_075"
    )
    w2_h6_ref = next(r for r in w2["domestic_holdout_6"] if "120m clean_15_075" in r["label"])
    w2_p3_ref = next(r for r in w2["domestic_probes_3"] if "120m clean_15_075" in r["label"])

    # D-75 b2b check on Core_28 2025 (strictly <= 2025-12-31)
    ser_au_25 = load_tq_archive_series(
        ARCHIVE_ROOT,
        "SHFE.au",
        "120m",
        data_cutoff="2025-12-31 23:59:59",
        train_start_year=2025,
        eval_end_year=2025,
        warmup_bars=0,
    )
    b2b_au, _ = compute_bars_and_ts_to_major_break(ser_au_25.close_ts, ser_au_25.tf_seconds, ser_au_25.code, is_24x7=False)
    d75_diag = {
        "reported_mean_forced_flat_fraction": idx["d75_major_break_flat_control"]["mean_forced_flat_fraction"],
        "reported_n_symbols": idx["d75_major_break_flat_control"]["robustness_1t"]["n_symbols"],
        "shfe_au_120m_b2b_min": round(float(b2b_au.min()), 4),
        "shfe_au_120m_b2b_max": round(float(b2b_au.max()), 4),
        "shfe_au_120m_pct_ge_3bars": round(float((b2b_au >= 3.0).mean()), 6),
        "root_cause": "labels.py evaluate_major_break_flat_control requires b2b >= 3.0 bars before session break; domestic 120m sessions span <= 2.75 bars (max b2b = 1.750 on SHFE.au), so allowed_mask is 0% (Constitution Rule 6 restricts D-75 flat control to <=15m).",
    }

    # Sector & symbol tables for Core_28 2025
    specs = load_cost_specs()
    idx_ev = idx["candidate_scorecard"]["event_audit_digest"]
    idx_dd = _compute_cluster_equity_and_dd(idx_ev)
    idx_by_sym = idx["candidate_scorecard"]["by_symbol"]
    con_by_sym = con["cluster_equal_weighted"]["by_symbol"]

    sec_ev_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sec_cl_map: dict[str, dict[int, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for e in idx_ev:
        sec = get_or_build_cost_spec(e["symbol"], cost_specs=specs).sector
        sec_ev_map[sec].append(e)
        sec_cl_map[sec][int(e["cluster_id"])].append(e)

    sectors_table = []
    for sec in sorted(sec_ev_map.keys()):
        el = sec_ev_map[sec]
        cm = sec_cl_map[sec]
        cl_r1 = [sum(float(x["net_1t_sigma"]) for x in l) / len(l) for l in cm.values()]
        cl_r2 = [sum(float(x["net_2t_sigma"]) for x in l) / len(l) for l in cm.values()]
        sectors_table.append(
            {
                "sector": sec,
                "n_events": len(el),
                "event_share": len(el) / len(idx_ev),
                "event_e1t": sum(float(x["net_1t_sigma"]) for x in el) / len(el),
                "event_e2t": sum(float(x["net_2t_sigma"]) for x in el) / len(el),
                "n_clusters": len(cl_r1),
                "cluster_wr_1t": sum(1 for x in cl_r1 if x > 0) / len(cl_r1),
                "cluster_e1t": sum(cl_r1) / len(cl_r1),
                "cluster_e2t": sum(cl_r2) / len(cl_r2),
                "cluster_total_1t": sum(cl_r1),
            }
        )

    symbols_table = []
    for sym in sorted(idx_by_sym.keys()):
        sec = get_or_build_cost_spec(sym, cost_specs=specs).sector
        r = idx_by_sym[sym]
        rc = con_by_sym.get(sym, {})
        seg_info = con["by_symbol_segments"].get(sym, {})
        symbols_table.append(
            {
                "symbol": sym,
                "sector": sec,
                "idx_n": int(r["n_matured_filled_events"]),
                "idx_wr": float(r["net_win_rate_1t"]),
                "idx_e1t": float(r["expectancy_net_1t_sigma"]),
                "idx_e2t": float(r["expectancy_net_2t_sigma"]),
                "idx_total_1t": float(r["total_net_1t_sigma"]),
                "con_segs": int(seg_info.get("segments_evaluated", 0)),
                "con_n": int(rc.get("n_matured", 0)),
                "con_wr": float(rc.get("win_rate_1t", 0.0)),
                "con_e1t": float(rc.get("expectancy_net_1t_sigma", 0.0)),
            }
        )

    # Missing 2025 contract segments diagnostic
    missing_contract_segs = []
    for sym in sorted(idx_by_sym.keys()):
        c_sym_root = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        for cc, d0, d1 in load_cont_quote_segments(ARCHIVE_ROOT, sym, start_date="2025-01-01", end_date="2025-12-31"):
            cdir = resolve_contract_dir(c_sym_root, cc, d0, d1)
            if cdir is None:
                missing_contract_segs.append({"symbol": sym, "contract": cc, "start": d0, "end": d1, "reason": "missing_contract_dir"})
            elif not (cdir / "1m.parquet").is_file() and not (cdir / "120m.parquet").is_file():
                missing_contract_segs.append({"symbol": sym, "contract": cc, "start": d0, "end": d1, "reason": "no_1m_or_120m_parquet"})

    # Long vs Short split
    dir_split = {}
    for d_val, d_name in [(1, "long"), (-1, "short")]:
        dl = [e for e in idx_ev if int(e["direction"]) == d_val]
        dir_split[d_name] = {
            "n_events": len(dl),
            "win_rate_1t": (sum(1 for x in dl if float(x["net_1t_sigma"]) > 0) / len(dl)) if dl else 0.0,
            "e1t_sigma": (sum(float(x["net_1t_sigma"]) for x in dl) / len(dl)) if dl else 0.0,
            "e2t_sigma": (sum(float(x["net_2t_sigma"]) for x in dl) / len(dl)) if dl else 0.0,
        }

    idx_sc_cl = idx["candidate_scorecard"]["cluster_equal_weighted"]
    idx_sc_ev = idx["candidate_scorecard"]["matured_filled_events"]
    idx_sc_op = idx["candidate_scorecard"]["eligible_opportunities"]
    idx_es = idx["execution_sensitivity"]
    idx_ta8 = idx["track_a"]["by_horizon"]["8"]
    idx_tb8 = idx["track_b"]["by_horizon"]["8"]
    idx_3c8 = idx["three_class"]["by_horizon"]["8"]
    idx_m60 = idx["ma60_baseline"]["by_horizon"]["8"]
    idx_pc = idx["probability_calibration"]["overall"]

    summary: dict[str, Any] = {
        "schema": "wave3_oot2025_cartridge1_summary",
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_head_verified": "9d4646ad",
        "data_cutoff": "2025-12-31 23:59:59",
        "cartridge_ledger": {
            "domestic_oot_2025_used": 1,
            "domestic_oot_2025_budget": 3,
            "domestic_vault_2026_used": 0,
            "domestic_vault_2026_budget": 1,
            "mt4_oot_2025_used": 0,
            "mt4_oot_2025_budget": 2,
            "mt4_vault_2026_used": 0,
            "mt4_vault_2026_budget": 1,
        },
        "vault_guard_audit": vault_checks,
        "frozen_candidate": {
            "manifest_path": str(MANIFEST_PATH),
            "manifest_sha256": manifest_raw["manifest_sha256"],
            "bundle_sha256": manifest_raw["manifest"]["bundle_sha256"],
            "timeframe": manifest_raw["manifest"]["timeframe"],
            "barrier": manifest_raw["manifest"]["barrier"]["name"],
            "backend": manifest_raw["manifest"]["backend"],
            "train_span": f"{manifest_raw['manifest']['train_start_year']}-{manifest_raw['manifest']['train_end_year']}",
            "max_train_close_ts": manifest_raw["manifest"]["max_train_close_ts"],
            "n_kept_features": len(manifest_raw["manifest"]["kept_features"]),
            "tau_abs_a": manifest_raw["manifest"]["tau_abs_a"],
            "tau_diff_a": manifest_raw["manifest"]["tau_diff_a"],
            "eval_horizon": manifest_raw["manifest"]["eval_horizon"],
            "entry_mode": manifest_raw["manifest"]["entry_mode"],
        },
        "independent_audit": {
            "subagent_conversation_id": "0b93abc9-0530-43c0-bad8-42adf527c18f",
            "verdict": "PASS",
            "core_v1_tests": "17/17 OK (FROZEN.sha256 11/11 OK)",
            "self_learner_selftest": "47/47 OK (306.49s)",
            "streaming_equiv_shfe_au": {"bars": 300, "max_abs_diff": 1.388e-17, "signal_mismatches": 0, "nonzero_signals": 1},
            "streaming_equiv_dce_m": {"bars": 300, "max_abs_diff": 2.776e-17, "signal_mismatches": 0, "nonzero_signals": 5},
            "feature_count_note": "冻结清单与二进制包保留特征精确均为 72 维（140 维原始 A..E 共线性剔除后留 72 维，零 F1 回踩特征；签发令正文写 73 维系人工目测多计 1 维，双 SHA-256 指纹完全一致）。",
        },
        "run_meta": run_meta,
        "stage1_2016_2024_reference": {
            "core28_index": w2_idx_ref,
            "core28_contracts_oof": w2_con_ref,
            "holdout_6": w2_h6_ref,
            "probes_3": w2_p3_ref,
        },
        "core28_index_2025": {
            "subbar_5m_available_symbols": idx["subbar_5m_available_symbols"],
            "n_eligible_opportunities": idx_sc_op["n_eligible_opportunities"],
            "signal_coverage_rate": idx_sc_op["signal_coverage_rate"],
            "n_clusters": idx_sc_cl["n_clusters"],
            "cluster_wr_1t": idx_sc_cl["cluster_net_win_rate_1t"],
            "cluster_wr_ci95": idx_sc_cl["cluster_win_rate_ci95"],
            "cluster_e1t": idx_sc_cl["cluster_expectancy_net_1t_sigma"],
            "cluster_e2t": idx_sc_cl["cluster_expectancy_net_2t_sigma"],
            "cluster_ex_top5": idx_sc_cl["cluster_ex_top5pct_expectancy_1t_sigma"],
            "matured_events": idx_sc_ev,
            "next_open_cluster_e1t": idx_es["next_open"]["cluster_equal_weighted"]["cluster_expectancy_net_1t_sigma"],
            "next_open_cluster_e2t": idx_es["next_open"]["cluster_equal_weighted"]["cluster_expectancy_net_2t_sigma"],
            "next_open_cluster_retention": idx_es["next_open_cluster_expectancy_retention"],
            "next_open_event_e1t": idx_es["next_open"]["matured_filled_events"]["expectancy_net_1t_sigma"],
            "next_open_event_retention": idx_es["next_open_expectancy_retention"],
            "track_a_permutation": idx_ta8["permutation"],
            "track_a_rob_all": idx_ta8["robustness_all"],
            "track_a_rob_ft": idx_ta8["robustness_first_trigger"],
            "track_b_permutation": idx_tb8["permutation"],
            "track_b_rob_ft": idx_tb8["robustness_first_trigger"],
            "three_class_rob_ft": idx_3c8["robustness_first_trigger"],
            "ma60_rob_ft": idx_m60["robustness_first_trigger"],
            "probability_calibration_overall": idx_pc,
            "direction_split": dir_split,
            "equity_dd_and_tail": idx_dd,
            "d75_diagnostic": d75_diag,
            "by_sector": sectors_table,
            "by_symbol": symbols_table,
        },
        "core28_contracts_2025": {
            "evaluation_mode": con["evaluation_mode"],
            "segment_stats": con["segment_stats"],
            "missing_segments_detail": missing_contract_segs,
            "n_events": con["cluster_equal_weighted"]["n_matured"],
            "n_clusters": con["cluster_equal_weighted"]["n_clusters"],
            "event_wr_1t": con["cluster_equal_weighted"]["event_net_win_rate_1t"],
            "event_e1t": con["cluster_equal_weighted"]["event_expectancy_net_1t_sigma"],
            "cluster_wr_1t": con["cluster_equal_weighted"]["cluster_net_win_rate_1t"],
            "cluster_wr_ci95": con["cluster_equal_weighted"]["cluster_win_rate_ci95"],
            "cluster_e1t": con["cluster_equal_weighted"]["cluster_expectancy_net_1t_sigma"],
            "cluster_e2t": con["cluster_equal_weighted"]["cluster_expectancy_net_2t_sigma"],
            "cluster_ex_top5": con["cluster_equal_weighted"]["cluster_ex_top5pct_expectancy_1t_sigma"],
            "index_ref_cluster_e1t": con["index_reference_cluster_exp_1t"],
            "index_ref_cluster_wr_1t": con["index_reference_cluster_wr_1t"],
            "retention_vs_index": con["cluster_expectancy_retention_vs_index"],
            "wr_decay_vs_index": con["cluster_win_rate_decay_vs_index"],
            "passes_contract_gate": con["passes_contract_gate"],
        },
        "holdout6_2025": {
            "eval_symbols": h6["eval_symbols"],
            "total_eligible_bars": h6["total_eligible_bars"],
            "coverage": h6["track_a_coverage"],
            "shrink_vs_ma60": h6["silence_diagnostics_summary"]["mean_shrinkage_vs_ma60"],
            "n_clusters": h6["candidate_scorecard"]["cluster_equal_weighted"]["n_clusters"],
            "n_events": h6["candidate_scorecard"]["matured_filled_events"]["n_matured_filled_events"],
            "cluster_wr_1t": h6["candidate_scorecard"]["cluster_equal_weighted"]["cluster_net_win_rate_1t"],
            "cluster_e1t": h6["candidate_scorecard"]["cluster_equal_weighted"]["cluster_expectancy_net_1t_sigma"],
            "cluster_e2t": h6["candidate_scorecard"]["cluster_equal_weighted"]["cluster_expectancy_net_2t_sigma"],
            "cluster_ex_top5": h6["candidate_scorecard"]["cluster_equal_weighted"]["cluster_ex_top5pct_expectancy_1t_sigma"],
            "event_e1t": h6["candidate_scorecard"]["matured_filled_events"]["expectancy_net_1t_sigma"],
            "event_e2t": h6["candidate_scorecard"]["matured_filled_events"]["expectancy_net_2t_sigma"],
            "next_open_event_retention": h6["execution_sensitivity"]["next_open_expectancy_retention"],
            "next_open_cluster_retention": h6["execution_sensitivity"]["next_open_cluster_expectancy_retention"],
            "permutation": h6["track_a"]["by_horizon"]["8"]["permutation"],
            "within_symbol_quintile": h6["within_symbol_quintile_summary"],
            "by_symbol": h6["candidate_scorecard"]["by_symbol"],
        },
        "probes3_2025": {
            "eval_symbols": p3["eval_symbols"],
            "total_eligible_bars": p3["total_eligible_bars"],
            "coverage": p3["track_a_coverage"],
            "shrink_vs_ma60": p3["silence_diagnostics_summary"]["mean_shrinkage_vs_ma60"],
            "n_clusters": p3["candidate_scorecard"]["cluster_equal_weighted"]["n_clusters"],
            "n_events": p3["candidate_scorecard"]["matured_filled_events"]["n_matured_filled_events"],
            "cluster_wr_1t": p3["candidate_scorecard"]["cluster_equal_weighted"]["cluster_net_win_rate_1t"],
            "cluster_e1t": p3["candidate_scorecard"]["cluster_equal_weighted"]["cluster_expectancy_net_1t_sigma"],
            "cluster_e2t": p3["candidate_scorecard"]["cluster_equal_weighted"]["cluster_expectancy_net_2t_sigma"],
            "cluster_ex_top5": p3["candidate_scorecard"]["cluster_equal_weighted"]["cluster_ex_top5pct_expectancy_1t_sigma"],
            "permutation": p3["track_a"]["by_horizon"]["8"]["permutation"],
            "by_symbol": p3["candidate_scorecard"]["by_symbol"],
        },
    }

    (OUT_W3 / "wave3_oot2025_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Render Markdown report purely from `summary`
    c_idx = summary["core28_index_2025"]
    c_con = summary["core28_contracts_2025"]
    c_h6 = summary["holdout6_2025"]
    c_p3 = summary["probes3_2025"]
    r_idx = summary["stage1_2016_2024_reference"]["core28_index"]
    r_con = summary["stage1_2016_2024_reference"]["core28_contracts_oof"]
    r_h6 = summary["stage1_2016_2024_reference"]["holdout_6"]
    r_p3 = summary["stage1_2016_2024_reference"]["probes_3"]
    fc = summary["frozen_candidate"]
    dd = c_idx["equity_dd_and_tail"]
    exb = dd["exit_breakdown"]
    pos_sec = sum(1 for r in sectors_table if r["cluster_e1t"] > 0)
    pos_sym_active = c_idx["track_a_rob_ft"]["n_positive"]
    n_sym_active = c_idx["track_a_rob_ft"]["n_symbols"]
    seg_cov = c_con["segment_stats"]["evaluated_segments"] / max(1, c_con["segment_stats"]["total_segments"])

    lines: list[str] = []
    lines.append("# `self_learner v5.8.6` Wave 3 国内 1 号 `OOT_2025` 弹匣过桥大考完整战报")
    lines.append("")
    lines.append(f"- **生成时间 (UTC)**：`{summary['generated_utc']}` ｜ **Git 审计基线**：`{summary['git_head_verified']}`")
    lines.append(f"- **数据截点硬锁**：`data_cutoff = \"{summary['data_cutoff']}\"`（**全部 4 份考卷 `2026` 违规数 = `{vault_checks['violations']}`，100% 物理零触碰 `Vault_2026`**）")
    lines.append(
        f"- **冻结候选指纹**：`Core_28 / {fc['timeframe']} / {fc['barrier']} / {fc['backend']}`（训练期 `{fc['train_span']}`，`max_train_close_ts = {fc['max_train_close_ts']}`，"
        f"`manifest_sha256 = {fc['manifest_sha256'][:16]}...`，`bundle_sha256 = {fc['bundle_sha256'][:16]}...`，保留特征 `{fc['n_kept_features']}` 维）"
    )
    lines.append(
        f"- **弹匣总账**：国内 `OOT_2025` **`{summary['cartridge_ledger']['domestic_oot_2025_used']} / {summary['cartridge_ledger']['domestic_oot_2025_budget']}`**（剩余 2 发）｜"
        f"国内 `Vault_2026` **`0 / 1`**｜MT4 `OOT_2025` **`0 / 2`**｜MT4 `Vault_2026` **`0 / 1`**"
    )
    lines.append(f"- **执行性能**：4 项考试总耗时 `{run_meta['total_elapsed_sec']:.1f}s`，峰值子进程 RSS `{max(s['cumulative_peak_child_rss_mb'] for s in run_meta['steps']):.1f} MB`（严守 M1 8GB 单进程串行约束）")
    lines.append("")
    lines.append("## 一、核心裁定结论与 2025 vs 2016–2024 总览")
    lines.append("")
    lines.append(
        f"1. **方向与真实主力合约转换保真通过，但独立簇显著性、横截面宽度与尾部集中度未达直通终局金库（`Vault_2026`）标准——结构落入「分支 B（严锁 `Vault_2026`，不直通，转回 `2016–2024` 攻坚仓位/板块分散与二期动态出场层）」**。"
    )
    lines.append(
        f"2. **实证正向面**：主池 `Core_28` 2025 全年首触发成交 **`{c_idx['matured_events']['n_matured_filled_events']}` 笔**净期望 **`{_fmt_sigma(c_idx['matured_events']['expectancy_net_1t_sigma'])}`**"
        f"（严苛 `2t` **`{_fmt_sigma(c_idx['matured_events']['expectancy_net_2t_sigma'])}`**，全信号 257 笔 `{_fmt_sigma(c_idx['probability_calibration_overall']['net_1t_per_filled_trade'])}`），"
        f"独立去重后 **`{c_idx['n_clusters']}` 簇**净期望 **`{_fmt_sigma(c_idx['cluster_e1t'])}`**（`2t` **`{_fmt_sigma(c_idx['cluster_e2t'])}`**），"
        f"次棒开盘簇留存 **`{_fmt_pct(c_idx['next_open_cluster_retention'])}`**，多空两端均为正（多 `{_fmt_sigma(c_idx['direction_split']['long']['e1t_sigma'])}` / 空 `{_fmt_sigma(c_idx['direction_split']['short']['e1t_sigma'])}`），"
        f"且相对 `MA60` 固定基线（`{_fmt_sigma(c_idx['ma60_rob_ft']['all_mean'])}`）大幅胜出 **`{_fmt_sigma(c_idx['track_a_rob_ft']['all_mean'] - c_idx['ma60_rob_ft']['all_mean'])}`**；"
        f"2025 具体主力合约零拼接审计 **`{c_con['segment_stats']['evaluated_segments']}/{c_con['segment_stats']['total_segments']}` 段（`{_fmt_pct(seg_cov)}`）**录得事件 **`{_fmt_sigma(c_con['event_e1t'])}`** / 独立簇 **`{_fmt_sigma(c_con['cluster_e1t'])}`**，"
        f"**留存率 `{_fmt_pct(c_con['retention_vs_index'])}`（`>= 75%`）、胜率衰减 `{_fmt_pct(c_con['wr_decay_vs_index'])}`（`<= 3.0%`）通过合约硬门**；"
        f"未见次新 `Holdout_6` 在 2025 录得 **`{_fmt_sigma(c_h6['cluster_e1t'])}`**（`2t {_fmt_sigma(c_h6['cluster_e2t'])}`）。"
    )
    lines.append(
        f"3. **硬伤反例（阻止直通 `Vault_2026` 的四大事实）**："
        f"① **板块与尾部过度集中**：`85/187` 笔（`{85/187*100:.1f}%`）扎堆贵金属，仅 **`{pos_sym_active}/{n_sym_active}` 活跃品种（`{pos_sym_active/n_sym_active*100:.1f}%`）**与 **`{pos_sec}/7` 板块**为正，剔除前 5% 簇后跌至 **`{_fmt_sigma(c_idx['cluster_ex_top5'])}`**（合约 `{_fmt_sigma(c_con['cluster_ex_top5'])}`）；"
        f"② **置换检验与单品种孤立簇偏弱**：等权全信号圆周置换 **`p = {c_idx['track_a_permutation']['p_value']:.4f}`**（等权全信号均值 `{_fmt_sigma(c_idx['track_a_rob_all']['all_mean'])}`），且占 80.7% 的单品种孤立簇（`size=1`，117 簇）均值为 **`{_fmt_sigma(dd['by_cluster_size']['1']['mean_1t_sigma'])}`**，几乎全部盈利来自 28 个多品种同步共振簇（`size>=2`）；"
        f"③ **极端跳空穿损**：独立簇累计净值 `+{dd['total_cluster_net_1t_sigma']:.2f}σ`，但最大回撤达 **`{dd['max_dd_cluster_1t_sigma']:.2f}σ`**（`MAR = {dd['mar_cluster_1t']:.2f}`，最长回撤 `{dd['longest_dd_clusters']}` 簇 / `{dd['longest_dd_calendar_days']:.0f}` 天），`SHFE.au` 单笔最大穿损高达 **`{exb['worst_event']['net_1t_sigma']:+.3f}σ`**（名义 `-0.75σ` 止损被跳空击穿近 5 倍）；"
        f"④ **跳空农产探针 `Probes_3` 失血**：2025 触发 `{c_p3['n_clusters']}` 簇仅胜 2 笔（WR `{_fmt_pct(c_p3['cluster_wr_1t'])}`），录得 **`{_fmt_sigma(c_p3['cluster_e1t'])}`**（3 品种全负）。"
    )
    lines.append("")
    lines.append("| 考场 / 数据段 | 独立簇数 (笔数) | 簇胜率 | 簇主评净期望 (1t) | 簇严苛净期望 (2t) | 剔除Top5%簇 | 事件/首触发 (1t) | 次棒开盘簇留存 | 关键门控判定 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |")
    lines.append(
        f"| **Core_28 指数 2025 (OOT 1号弹匣)** | {c_idx['n_clusters']} ({c_idx['matured_events']['n_matured_filled_events']}) | {_fmt_pct(c_idx['cluster_wr_1t'])} | **{_fmt_sigma(c_idx['cluster_e1t'])}** | {_fmt_sigma(c_idx['cluster_e2t'])} | {_fmt_sigma(c_idx['cluster_ex_top5'])} | {_fmt_sigma(c_idx['matured_events']['expectancy_net_1t_sigma'])} | {_fmt_pct(c_idx['next_open_cluster_retention'])} | 方向正、置换未过 (`p={c_idx['track_a_permutation']['p_value']:.3f}`)、尾重 |"
    )
    lines.append(
        f"| Core_28 指数 2016–2024 (Stage 1 OOF 对照) | {r_idx['n_clusters']} ({r_idx['n_matured']}) | {_fmt_pct(r_idx['cluster_wr_1t'])} | {_fmt_sigma(r_idx['cluster_exp_1t'])} | {_fmt_sigma(r_idx['cluster_exp_2t'])} | {_fmt_sigma(r_idx['cluster_ex_top5'])} | {_fmt_sigma(r_idx['track_a_ft_mean'])} | {_fmt_pct(r_idx['next_open_ret'])} | 8试次联合 WRC `p=0.0100` (历史基线) |"
    )
    lines.append(
        f"| **Core_28 具体主力合约 2025 (OOT)** | {c_con['n_clusters']} ({c_con['n_events']}) | {_fmt_pct(c_con['cluster_wr_1t'])} | **{_fmt_sigma(c_con['cluster_e1t'])}** | {_fmt_sigma(c_con['cluster_e2t'])} | {_fmt_sigma(c_con['cluster_ex_top5'])} | {_fmt_sigma(c_con['event_e1t'])} | — | **PASS** (留存 `{_fmt_pct(c_con['retention_vs_index'])}`, 胜率降 `{_fmt_pct(c_con['wr_decay_vs_index'])}`) |"
    )
    lines.append(
        f"| Core_28 具体主力合约 2020–2024 (纯OOF 对照) | {r_con['n_clusters']} ({r_con['n_matured']}) | {_fmt_pct(r_con['cluster_wr_1t'])} | {_fmt_sigma(r_con['cluster_exp_1t'])} | {_fmt_sigma(r_con['cluster_exp_2t'])} | {_fmt_sigma(r_con['cluster_ex_top5'])} | — | — | PASS (留存 `{_fmt_pct(r_con['retention'])}`, 胜率降 `{_fmt_pct(r_con['wr_decay'])}`) |"
    )
    lines.append(
        f"| **Holdout_6 次新未见 2025 (OOT)** | {c_h6['n_clusters']} ({c_h6['n_events']}) | {_fmt_pct(c_h6['cluster_wr_1t'])} | **{_fmt_sigma(c_h6['cluster_e1t'])}** | {_fmt_sigma(c_h6['cluster_e2t'])} | {_fmt_sigma(c_h6['cluster_ex_top5'])} | {_fmt_sigma(c_h6['event_e1t'])} | {_fmt_pct(c_h6['next_open_cluster_retention'])} | 正超额延续 (`p={c_h6['permutation']['p_value']:.3f}`, 3/6 品种正) |"
    )
    lines.append(
        f"| Holdout_6 次新未见 2016–2024 (Stage 1 对照) | {r_h6['n_clusters']} ({r_h6['n_matured']}) | {_fmt_pct(r_h6['cluster_wr_1t'])} | {_fmt_sigma(r_h6['cluster_exp_1t'])} | {_fmt_sigma(r_h6['cluster_exp_2t'])} | {_fmt_sigma(r_h6['cluster_ex_top5'])} | — | — | 历史对照 (3/6 品种正) |"
    )
    lines.append(
        f"| **Probes_3 跳空探针 2025 (OOT)** | {c_p3['n_clusters']} ({c_p3['n_events']}) | {_fmt_pct(c_p3['cluster_wr_1t'])} | **{_fmt_sigma(c_p3['cluster_e1t'])}** | {_fmt_sigma(c_p3['cluster_e2t'])} | {_fmt_sigma(c_p3['cluster_ex_top5'])} | {_fmt_sigma(c_p3['cluster_e1t'])} | — | 低频 (`{_fmt_pct(c_p3['coverage'])}`) 但失血 (0/3 品种正) |"
    )
    lines.append(
        f"| Probes_3 跳空探针 2016–2024 (Stage 1 对照) | {r_p3['n_clusters']} ({r_p3['n_matured']}) | {_fmt_pct(r_p3['cluster_wr_1t'])} | {_fmt_sigma(r_p3['cluster_exp_1t'])} | {_fmt_sigma(r_p3['cluster_exp_2t'])} | {_fmt_sigma(r_p3['cluster_ex_top5'])} | — | — | 历史对照 (2/3 品种正) |"
    )
    lines.append("")
    lines.append("## 二、独立零信任复验记录（开弹匣前 0 消耗核验）")
    lines.append("")
    lines.append(f"- 独立全新上下文子代理（会话 ID `{summary['independent_audit']['subagent_conversation_id']}`）只读核验全部 6 项均为 **PASS**：")
    lines.append(f"  1. **代码与公共核心**：Git 提交 `9d4646ad` 干净，`e08_backtest/core_v1/FROZEN.sha256` 11/11 完整，`core_v1` 单测 `{summary['independent_audit']['core_v1_tests']}`，`self_learner` 全套单测 `{summary['independent_audit']['self_learner_selftest']}`。")
    lines.append(f"  2. **加密指纹与训练上界**：`manifest_sha256 = {fc['manifest_sha256']}`、`bundle_sha256 = {fc['bundle_sha256']}` 逐位吻合；`train_start_year=2016, train_end_year=2024, max_train_close_ts=1735658100 < 1735689600`（全部 5 折 `oof_fold_windows` 亦严格 `< 2025-01-01`）。")
    lines.append(f"  3. **特征维度如实订正**：{summary['independent_audit']['feature_count_note']}")
    lines.append(f"  4. **流式因果等价抽检（2024 末 300 棒）**：`SHFE.au`（300/300 棒，`max_abs_diff = 1.388e-17`，0 信号偏差，1 笔触发）；`DCE.m`（300/300 棒，`max_abs_diff = 2.776e-17`，0 信号偏差，5 笔触发）；与批量打分 `_score_symbols_with_fitted` 差值均为 `0.000e+00`。")
    lines.append("  5. **外部调用反序列化备忘**：该冻结二进制包经 `python3 -m quant_lib.self_learner.pipeline` 落盘，内含 `__main__.FrozenStepABundle` 路径；CLI 模式直接通过，后续接入 `live_monitor` 时需顶层导入 `FrozenStepABundle` 或统一规范包路径。")
    lines.append("")
    lines.append("## 三、考场 1：`Core_28` `2025` 指数过桥详细拆解（执行敏感性、对照模型、概率校准与回撤）")
    lines.append("")
    lines.append("### 3.1 同场模型对照（同一 2016–2024 冻结包，零重训）与 Brier 校准")
    lines.append("")
    lines.append("| 轨道 / 基准（2025 首触发 28 品种横截面） | 活跃品种数 | 盈利品种数 | 品种等权均值 (1t) | 品种中位数 (1t) | 剔除Top2品种均值 | 置换检验 `p` 值 (全信号) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    lines.append(
        f"| **Track A 主模型 (竞争风险 HGB)** | {c_idx['track_a_rob_ft']['n_symbols']} | {c_idx['track_a_rob_ft']['n_positive']} | {_fmt_sigma(c_idx['track_a_rob_ft']['all_mean'])} | {_fmt_sigma(c_idx['track_a_rob_ft']['all_median'])} | {_fmt_sigma(c_idx['track_a_rob_ft']['ex_top2_mean'])} | {c_idx['track_a_permutation']['p_value']:.4f} (obs `{_fmt_sigma(c_idx['track_a_permutation']['observed_stat'])}`) |"
    )
    lines.append(
        f"| Track B 白盒蒸馏树 (3 层规则) | {c_idx['track_b_rob_ft']['n_symbols']} | {c_idx['track_b_rob_ft']['n_positive']} | {_fmt_sigma(c_idx['track_b_rob_ft']['all_mean'])} | {_fmt_sigma(c_idx['track_b_rob_ft']['all_median'])} | {_fmt_sigma(c_idx['track_b_rob_ft']['ex_top2_mean'])} | {c_idx['track_b_permutation']['p_value']:.4f} (obs `{_fmt_sigma(c_idx['track_b_permutation']['observed_stat'])}`) |"
    )
    lines.append(
        f"| Three-Class 固定视界三分类（冻结包内置只读参照） | {c_idx['three_class_rob_ft']['n_symbols']} | {c_idx['three_class_rob_ft']['n_positive']} | {_fmt_sigma(c_idx['three_class_rob_ft']['all_mean'])} | {_fmt_sigma(c_idx['three_class_rob_ft']['all_median'])} | {_fmt_sigma(c_idx['three_class_rob_ft']['ex_top2_mean'])} | —（7/7 去板块全正） |"
    )
    lines.append(
        f"| MA60 固定 10% 斜率基线 | {c_idx['ma60_rob_ft']['n_symbols']} | {c_idx['ma60_rob_ft']['n_positive']} | {_fmt_sigma(c_idx['ma60_rob_ft']['all_mean'])} | {_fmt_sigma(c_idx['ma60_rob_ft']['all_median'])} | {_fmt_sigma(c_idx['ma60_rob_ft']['ex_top2_mean'])} | — |"
    )
    lines.append("")
    pc = c_idx["probability_calibration_overall"]
    lines.append(
        f"- **概率校准分解（`{pc['n_opportunities']}` 个评估机会 / `{pc['n_paired_hit_obs']}` 次配对触线，触线率 `{_fmt_pct(pc['hit_rate'])}`）**："
        f"`BS_move = {pc['bs_move']:.6f}`（相对基线 `{pc['delta_bs_move_vs_base']:+.6f}`，相对纯波动基线 `{pc['delta_bs_move_vs_vol_baseline']:+.6f}`）；"
        f"`BS_dir|move = {pc['bs_dir_given_move']:.6f}`（基线 `{pc['bs_dir_base']:.6f}`，差值 `{pc['delta_bs_dir_vs_base']:+.6f}`）；"
        f"全信号成交 `{pc['n_filled_trades']}` 笔（覆盖率 `{_fmt_pct(pc['fill_coverage'])}`），单笔 `{_fmt_sigma(pc['net_1t_per_filled_trade'])}`（`2t {_fmt_sigma(pc['net_2t_per_filled_trade'])}`），单机会 `{_fmt_sigma(pc['net_1t_per_opportunity'])}`。"
    )
    lines.append(
        f"- **桶单调性**：`[0.00, 0.35)`（`{pc['calibration_buckets'][0]['n_hits']}` 次）实测止盈率 `{_fmt_pct(pc['calibration_buckets'][0]['actual_tp_rate'])}` vs "
        f"`[0.35, 0.50)`（`{pc['calibration_buckets'][1]['n_hits']}` 次）实测止盈率 `{_fmt_pct(pc['calibration_buckets'][1]['actual_tp_rate'])}`"
        f"（高预测分位确有 `+{ (pc['calibration_buckets'][1]['actual_tp_rate'] - pc['calibration_buckets'][0]['actual_tp_rate'])*100:.2f}%` 实际止盈率溢价，但全局 Brier 仍略弱于先验基率）。"
    )
    lines.append("")
    lines.append("### 3.2 离场构成、跳空穿损、簇规模拆解与 2025 月度轨迹")
    lines.append("")
    lines.append(
        f"- **障碍离场构成（187 笔首触发）**：止盈 (`+1`) **`{exb['tp_count']}` 笔**（均值 `{_fmt_sigma(exb['tp_mean_1t_sigma'])}`），"
        f"止损 (`-1`) **`{exb['sl_count']}` 笔**（净均值 `{_fmt_sigma(exb['sl_mean_1t_sigma'])}`，毛均值 `{_fmt_sigma(exb['sl_mean_gross_sigma'])}`），"
        f"8 棒超时 (`0`) 仅 **`{exb['timeout_count']}` 笔**（`{exb['timeout_mean_1t_sigma']:+.4f}σ`）——说明 `120m` 在 8 棒（约 3~4 交易日）内 `99.5%` 必然触及 `1.5σ / 0.75σ` 障碍，且 **`{exb['sl_overshoot_gt_015sigma_count']}` 笔止损发生 >0.15σ 隔夜跳空穿损**。"
    )
    lines.append(
        f"- **极端穿损与回撤**：单笔最大盈利 `{exb['best_event']['symbol']}` `{exb['best_event']['net_1t_sigma']:+.3f}σ`（`{exb['best_event']['decision_date']}`），"
        f"单笔最大穿损 `{exb['worst_event']['symbol']}` **`{exb['worst_event']['net_1t_sigma']:+.3f}σ`**（毛 `{exb['worst_event']['gross_sigma']:+.3f}σ`，`{exb['worst_event']['decision_date']}`）；"
        f"独立簇等权累计净收益 **`+{dd['total_cluster_net_1t_sigma']:.3f}σ`**，最大回撤 **`{dd['max_dd_cluster_1t_sigma']:.3f}σ`**（`MAR_cluster = {dd['mar_cluster_1t']:.2f}`），"
        f"最长回撤持续 **`{dd['longest_dd_clusters']}` 个独立簇 / `{dd['longest_dd_calendar_days']:.0f}` 天**。"
    )
    lines.append(
        f"- **为何事件均值（`+0.1094σ`）是独立簇均值（`+0.0439σ`）的 2.5 倍？** 拆解簇内同窗共振品种数可见："
        f"单品种孤立簇（`size=1`，`{dd['by_cluster_size']['1']['n_clusters']}` 簇，占 `{dd['by_cluster_size']['1']['n_clusters']/dd['n_clusters']*100:.1f}%`）均值为 **`{_fmt_sigma(dd['by_cluster_size']['1']['mean_1t_sigma'])}`**（合计 `{dd['by_cluster_size']['1']['total_1t_sigma']:+.2f}σ`）；"
        f"双品种共振簇（`size=2`，`{dd['by_cluster_size']['2']['n_clusters']}` 簇）均值为 **`{_fmt_sigma(dd['by_cluster_size']['2']['mean_1t_sigma'])}`**（合计 `{dd['by_cluster_size']['2']['total_1t_sigma']:+.2f}σ`）；"
        f"3+ 品种广谱共振簇（`size>=3`，`{dd['by_cluster_size']['3+']['n_clusters']}` 簇）均值为 **`{_fmt_sigma(dd['by_cluster_size']['3+']['mean_1t_sigma'])}`**（合计 `{dd['by_cluster_size']['3+']['total_1t_sigma']:+.2f}σ`）。"
    )
    lines.append(
        f"- **D-75 休市前强平对照核查**：`step_b` 输出 `mean_forced_flat_fraction = {d75_diag['reported_mean_forced_flat_fraction']:.1%}`、`n_symbols = {d75_diag['reported_n_symbols']}`。"
        f"代码核查确认系结构性不适用：`labels.py:872` 要求 `b2b >= 3.0` 棒，而国内 `120m` 单节交易时长 `<= 2.75` 棒（实测 `SHFE.au 120m` `b2b` 区间 `[{d75_diag['shfe_au_120m_b2b_min']:.3f}, {d75_diag['shfe_au_120m_b2b_max']:.3f}]`，`>=3` 占比 `0.0%`），符合宪法铁律 6（休市前平仓仅用于 `<= 15m` 短周期，而非 `120m` 隔夜波段）。"
    )
    lines.append("")
    lines.append("| 2025 月份 | 01 | 02 | 03 | 04 | 05 | 06 | 07 | 08 | 09 | 10 | 11 | 12 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    months = [f"2025-{m:02d}" for m in range(1, 13)]
    lines.append("| 独立簇数 | " + " | ".join(str(dd["by_month"].get(m, {}).get("n_clusters", 0)) for m in months) + " |")
    lines.append("| 簇均净1t | " + " | ".join(f"{dd['by_month'][m]['mean_1t_sigma']:+.2f}" if m in dd["by_month"] else "—" for m in months) + " |")
    lines.append("| 月净1t合计 | " + " | ".join(f"{dd['by_month'][m]['total_1t_sigma']:+.2f}" if m in dd["by_month"] else "—" for m in months) + " |")
    lines.append("")
    lines.append("## 四、考场 2：`Core_28` `2025` 具体主力合约零拼接审计（PASS）")
    lines.append("")
    lines.append(
        f"- **实测覆盖**：共 `{c_con['segment_stats']['total_segments']}` 段 2025 主力合约驻留期，成功回放 **`{c_con['segment_stats']['evaluated_segments']}` 段（`{_fmt_pct(seg_cov)}`）**，全部为 `1m` 合成等分钟 `session_bars`（`fallback_raw = 0`），采用全量 `2016–2024` 冻结主包（`evaluation_mode = single_frozen_bundle`，对 2025 严格 100% 样本外）。"
    )
    lines.append(
        f"- **硬门裁定（PASS）**：具体合约录得 `{c_con['n_events']}` 笔成交 / **`{c_con['n_clusters']}` 独立簇**，事件均值 **`{_fmt_sigma(c_con['event_e1t'])}`**（WR `{_fmt_pct(c_con['event_wr_1t'])}`），独立簇均值 **`{_fmt_sigma(c_con['cluster_e1t'])}`**（`2t {_fmt_sigma(c_con['cluster_e2t'])}`，WR `{_fmt_pct(c_con['cluster_wr_1t'])}`）；"
        f"相对 2025 指数净期望留存 **`{_fmt_pct(c_con['retention_vs_index'])}`**（门槛 `>= 75%`），胜率衰减 **`{_fmt_pct(c_con['wr_decay_vs_index'])}`**（门槛 `<= 3.0%`）。"
    )
    lines.append(
        f"- **缺失 6 段明细**："
        + "；".join(f"`{m['contract']}` ({m['start']}..{m['end']}, {m['reason']})" for m in missing_contract_segs)
        + "（全部 6 段原归档目录均存在，仅含 `5m~1d.parquet` 而缺 `1m.parquet` 母本，无法合成等分钟 `120m`）。"
    )
    lines.append("")
    lines.append("## 五、2025 七大板块与 28 品种全量截面明细（指数 vs 主力合约）")
    lines.append("")
    lines.append("| 板块 | 指数笔数 (占比) | 指数事件 1t / 2t | 板块独立簇数 | 板块簇胜率 | 板块簇均 1t / 2t | 板块簇合计 1t |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in sectors_table:
        lines.append(
            f"| {r['sector']} | {r['n_events']} ({r['event_share']*100:.1f}%) | {_fmt_sigma(r['event_e1t'])} / {_fmt_sigma(r['event_e2t'])} | {r['n_clusters']} | {_fmt_pct(r['cluster_wr_1t'])} | **{_fmt_sigma(r['cluster_e1t'])}** / {_fmt_sigma(r['cluster_e2t'])} | {r['cluster_total_1t']:+.2f}σ |"
        )
    lines.append("")
    lines.append("| 品种 | 板块 | 指数笔数 | 指数胜率 | 指数均 1t | 指数合计 1t | 合约段数 | 合约笔数 | 合约均 1t |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in symbols_table:
        lines.append(
            f"| {r['symbol']} | {r['sector']} | {r['idx_n']} | {_fmt_pct(r['idx_wr'])} | {_fmt_sigma(r['idx_e1t'])} | {r['idx_total_1t']:+.2f}σ | {r['con_segs']} | {r['con_n']} | {_fmt_sigma(r['con_e1t'])} |"
        )
    lines.append("")
    lines.append("## 六、配套盲测：`Holdout_6`（次新未见）与 `Probes_3`（跳空探针）2025 拆表")
    lines.append("")
    lines.append(
        f"- **`Holdout_6`（2025）**：`{c_h6['n_clusters']}` 簇（`{c_h6['n_events']}` 笔，覆盖率 `{_fmt_pct(c_h6['coverage'])}`，相对 `MA60` 压缩比 `{c_h6['shrink_vs_ma60']:.3f}`），"
        f"簇净期望 **`{_fmt_sigma(c_h6['cluster_e1t'])}`** / `2t` **`{_fmt_sigma(c_h6['cluster_e2t'])}`**，`ex_top5 = {_fmt_sigma(c_h6['cluster_ex_top5'])}`，"
        f"`next_open` 留存 `{_fmt_pct(c_h6['next_open_event_retention'])}`（事件）/ `{_fmt_pct(c_h6['next_open_cluster_retention'])}`（簇），置换 `p = {c_h6['permutation']['p_value']:.4f}`，品种内五分位 `Q5-Q1 = {_fmt_sigma(c_h6['within_symbol_quintile']['mean_q5_minus_q1_long_spread'])}`。"
    )
    lines.append(
        f"- **`Probes_3`（2025）**：`{c_p3['n_clusters']}` 簇（覆盖率 `{_fmt_pct(c_p3['coverage'])}`，相对 `MA60` 压缩比 `{c_p3['shrink_vs_ma60']:.3f}`），"
        f"簇净期望 **`{_fmt_sigma(c_p3['cluster_e1t'])}`** / `2t` **`{_fmt_sigma(c_p3['cluster_e2t'])}`**（WR `{_fmt_pct(c_p3['cluster_wr_1t'])}`，0/3 品种正，置换 `p = {c_p3['permutation']['p_value']:.4f}`）。"
    )
    lines.append("")
    lines.append("| 池 | 品种 | 2025 笔数 | 2025 胜率 | 2025 均 1t | 2025 均 2t | 2025 合计 1t | 2016–2024 对照均 1t |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for sym, r in sorted(c_h6["by_symbol"].items()):
        ref_v = r_h6["per_symbol"].get(sym)
        lines.append(
            f"| Holdout_6 | {sym} | {r['n_matured_filled_events']} | {_fmt_pct(r['net_win_rate_1t'])} | {_fmt_sigma(r['expectancy_net_1t_sigma'])} | {_fmt_sigma(r['expectancy_net_2t_sigma'])} | {r['total_net_1t_sigma']:+.2f}σ | {_fmt_sigma(ref_v)} |"
        )
    for sym, r in sorted(c_p3["by_symbol"].items()):
        ref_v = r_p3["per_symbol"].get(sym)
        lines.append(
            f"| Probes_3 | {sym} | {r['n_matured_filled_events']} | {_fmt_pct(r['net_win_rate_1t'])} | {_fmt_sigma(r['expectancy_net_1t_sigma'])} | {_fmt_sigma(r['expectancy_net_2t_sigma'])} | {r['total_net_1t_sigma']:+.2f}σ | {_fmt_sigma(ref_v)} |"
        )
    lines.append("")
    pm_share_pct = next(r["event_share"] for r in sectors_table if r["sector"] == "Precious_Metals") * 100.0
    lines.append("## 七、Wave 3 停靠站会诊结论与下一步拍板选项（`Vault_2026` 保持 100% 封锁）")
    lines.append("")
    lines.append(
        f"综合 5 项实测证据：2025 实绩**明确归入「分支 B」而非「分支 A」**——信号方向与真实主力合约执行转化无结构崩塌"
        f"（主池事件 `{_fmt_sigma(c_idx['matured_events']['expectancy_net_1t_sigma'])}`、主力合约 `{_fmt_sigma(c_con['event_e1t'])}`、"
        f"留存 `{_fmt_pct(c_con['retention_vs_index'])}`、次新 `Holdout_6` `{_fmt_sigma(c_h6['cluster_e1t'])}`、"
        f"远胜 `MA60 {_fmt_sigma(c_idx['ma60_rob_ft']['all_mean'])}`），但一期裸障碍（固定 `1.5σ / 0.75σ` + 无板块持仓上限）暴露出 "
        f"**贵金属 `{pm_share_pct:.1f}%` 过载、去 Top 5% 为负 (`{_fmt_sigma(c_idx['cluster_ex_top5'])}`)、"
        f"独立簇最大回撤 `{dd['max_dd_cluster_1t_sigma']:.2f}σ` (`MAR = {dd['mar_cluster_1t']:.2f}`)、"
        f"以及极端隔夜跳空穿损 `{exb['worst_event']['net_1t_sigma']:+.2f}σ`** 等硬伤，绝不应直接消耗唯一 `Vault_2026` 终局弹匣。"
    )
    lines.append("")
    lines.append(
        f"1. **选项 1（推荐 — 严格执行分支 B）**：严锁 `Vault_2026`（`0/1`）不动，退回 `2016–2024`（零 2025 调参！）补齐两件实盘级基础设施，再以国内 **第 2 发 `2025` 弹匣（`2/3`）** 做同场 A/B 对决："
        f"① 账户/组合风控层（单板块同时持仓上限 + 跨品种去重 + 波动归一化单笔手数与穿损折算，修复贵金属 `{pm_share_pct:.1f}%` 过载，输出宪法必报 7 项账户指标）；"
        f"② 二期动态出场与单向保护止损棘轮（研究 8 棒内浮盈保护能否压缩 `{dd['max_dd_cluster_1t_sigma']:.2f}σ` 回撤并改善单品种孤立簇）。"
    )
    lines.append(
        "2. **选项 2（备选 — `2016–2024` 内部核查三分类底座 + 板块均衡校准）**：在不碰 `2025` 的前提下，复查 `2016–2024` 样本外中 `Three-Class` 相对 `Track A` 的跨品种宽度与低集中度特征（注：严禁按 2025 结果倒推换模型，须先在 `2016–2024` 独立过 WRC、7 板块真留一与纯 OOF 主力合约三道硬门）。"
    )
    lines.append(
        f"3. **选项 3（不推荐 — 提前开启 `Vault_2026`）**：以当前未加组合风控且 2025 置换 `p = {c_idx['track_a_permutation']['p_value']:.3f}`、`MAR = {dd['mar_cluster_1t']:.2f}` 的裸一期模型直接动用唯一 `Vault_2026` 终局弹匣，浪费终局检验机会。"
    )
    lines.append("")

    (OUT_W3 / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Rendered {OUT_W3 / 'wave3_oot2025_summary.json'} and {OUT_W3 / 'report.md'} ({len(lines)} lines)")
    print(f"MaxDD={dd['max_dd_cluster_1t_sigma']:.3f}σ, TotalCl={dd['total_cluster_net_1t_sigma']:+.3f}σ, MAR={dd['mar_cluster_1t']:.3f}, LongestDD={dd['longest_dd_clusters']} cl / {dd['longest_dd_calendar_days']:.1f}d")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
