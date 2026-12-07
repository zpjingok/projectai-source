#!/usr/bin/env python3
"""Aggregate completed MT4 Stage 1 (`240m, 60m`) raw JSON reports + trial ledger WRC into `mt4_stage1_summary.json`."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_lib.self_learner.pipeline import evaluate_trial_ledger_wrc

HERE = Path(__file__).resolve().parent
OUT_ROOT = HERE / "mt4_stage1"
LEDGER_PATH = OUT_ROOT / "mt4_stage1_ledger.jsonl"
DATA_CUTOFF = "2024-12-31 23:59:59"


def _extract_step_a_row(rep_path: Path, oob_usdcnh_path: Path | None) -> dict[str, Any]:
    rep = json.loads(rep_path.read_text(encoding="utf-8"))
    eh = str(rep["eval_horizon"])
    sc = rep["candidate_scorecard"]
    cw = sc["cluster_equal_weighted"]
    mf = sc["matured_filled_events"]
    es = rep["execution_sensitivity"]
    pc = rep["probability_calibration"]["overall"]
    bb = rep["calendar_block_bootstrap"]
    ta_h = rep["track_a"]["by_horizon"][eh]
    m60_h = rep["ma60_baseline"]["by_horizon"][eh]

    usdcnh_info: dict[str, Any] | None = None
    if oob_usdcnh_path and oob_usdcnh_path.is_file():
        uo = json.loads(oob_usdcnh_path.read_text(encoding="utf-8"))
        u_cw = uo["candidate_scorecard"]["cluster_equal_weighted"]
        u_sil = uo["per_symbol_silence_diagnostics"].get("USDCNH", {})
        usdcnh_info = {
            "n_clusters": u_cw.get("n_clusters", 0),
            "cluster_exp_1t": u_cw.get("cluster_expectancy_net_1t_sigma"),
            "cluster_exp_2t": u_cw.get("cluster_expectancy_net_2t_sigma"),
            "cluster_wr_1t": u_cw.get("cluster_net_win_rate_1t"),
            "actual_coverage": u_sil.get("actual_net_coverage"),
            "ma60_coverage": u_sil.get("ma60_coverage"),
            "shrinkage_vs_ma60": u_sil.get("shrinkage_vs_ma60"),
        }

    return {
        "timeframe": rep["timeframe"],
        "barrier": rep["barrier"]["name"],
        "backend": rep["backend"],
        "eval_horizon": rep["eval_horizon"],
        "n_folds": rep["n_folds"],
        "panel_balance_mode": rep.get("panel_balance_mode"),
        "warmup_bars_per_symbol": rep["warmup_bars_per_symbol"],
        "eval_bars_per_symbol": rep["eval_bars_per_symbol"],
        "subbar_5m_available_symbols": rep["subbar_5m_available_symbols"],
        "n_clusters": cw["n_clusters"],
        "cluster_wr_1t": cw["cluster_net_win_rate_1t"],
        "cluster_wr_ci95": cw["cluster_win_rate_ci95"],
        "cluster_exp_1t": cw["cluster_expectancy_net_1t_sigma"],
        "cluster_exp_2t": cw["cluster_expectancy_net_2t_sigma"],
        "cluster_ex_top5_exp_1t": cw.get("cluster_ex_top5pct_expectancy_1t_sigma"),
        "next_open_cluster_retention": es.get("next_open_cluster_expectancy_retention"),
        "next_open_cluster_exp_1t": es["next_open"]["cluster_equal_weighted"]["cluster_expectancy_net_1t_sigma"],
        "n_matured_events": mf["n_matured_filled_events"],
        "by_symbol": sc.get("by_symbol", {}),
        "by_year": sc.get("by_year", {}),
        "track_a_all_mean_1t": ta_h["robustness_all"]["all_mean"],
        "ma60_all_mean_1t": m60_h["robustness_all"]["all_mean"],
        "delta_bs_move_vs_base": pc.get("delta_bs_move_vs_base"),
        "delta_bs_dir_vs_base": pc.get("delta_bs_dir_vs_base"),
        "block_boot_prob_gt_zero": bb.get("per_trade_prob_gt_zero"),
        "block_boot_ci95": [bb.get("per_trade_ci95_low"), bb.get("per_trade_ci95_high")],
        "track_b_rules_text": rep.get("track_b_rules_text", ""),
        "usdcnh_probe_2023_2024": usdcnh_info,
    }


def main() -> int:
    wrc_res = evaluate_trial_ledger_wrc(LEDGER_PATH, n_boot=1000) if LEDGER_PATH.is_file() else {}
    main_rows: list[dict[str, Any]] = []
    loso_rows: list[dict[str, Any]] = []
    fsm_rows: list[dict[str, Any]] = []

    for tf in ("240m", "60m"):
        for bar_name in ("sym_1_1", "clean_15_075"):
            for bk in ("logistic", "hgb"):
                rp = OUT_ROOT / "step_a_main" / tf / bar_name / bk / f"step_a_{tf}_{bar_name}_{bk}_report.json"
                up = OUT_ROOT / "usdcnh_probe" / tf / bar_name / bk / f"zero_shot_oob_{tf}_{bk}_exam.json"
                if rp.is_file():
                    main_rows.append(_extract_step_a_row(rp, up))
                lp = OUT_ROOT / "loso_wf" / tf / bar_name / f"loso_wf_{tf}_{bar_name}_{bk}_report.json"
                if lp.is_file():
                    lr = json.loads(lp.read_text(encoding="utf-8"))
                    lcw = lr["candidate_scorecard"]["cluster_equal_weighted"]
                    lbb = lr["calendar_block_bootstrap"]
                    loso_rows.append({
                        "timeframe": tf,
                        "barrier": bar_name,
                        "backend": bk,
                        "n_clusters": lcw["n_clusters"],
                        "cluster_wr_1t": lcw["cluster_net_win_rate_1t"],
                        "cluster_exp_1t": lcw["cluster_expectancy_net_1t_sigma"],
                        "cluster_exp_2t": lcw["cluster_expectancy_net_2t_sigma"],
                        "per_sector_loso_summary": lr["per_sector_loso_summary"],
                        "block_boot_prob_gt_zero": lbb.get("per_trade_prob_gt_zero"),
                    })
                fp = OUT_ROOT / "fsm_ablation" / tf / bar_name / f"pullback_fsm_ablation_{tf}_{bar_name}_{bk}_report.json"
                if fp.is_file():
                    fr = json.loads(fp.read_text(encoding="utf-8"))
                    fsm_rows.append({
                        "timeframe": tf,
                        "barrier": bar_name,
                        "backend": bk,
                        "total_opps": fr["total_causal_opportunities"],
                        "nested_deltas": fr["nested_deltas"],
                    })

    summary = {
        "schema": "mt4_stage1_240m_60m_summary_v585",
        "data_cutoff": DATA_CUTOFF,
        "mt4_vault_guard": "2021-01-01..2024-12-31 ONLY (H1<=2020 warmup<=600 read-only; C2/C3 2025 & C4/C5 2026 UNTOUCHED)",
        "main_step_a_rows": main_rows,
        "loso_wf_rows": loso_rows,
        "fsm_ablation_rows": fsm_rows,
        "wrc": wrc_res,
    }
    sum_path = OUT_ROOT / "mt4_stage1_summary.json"
    sum_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {sum_path}: main={len(main_rows)}, loso={len(loso_rows)}, fsm={len(fsm_rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
