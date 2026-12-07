#!/usr/bin/env python3
"""Wave 1 Warmup: MT4 External Stage 1 (`XAUUSD,OILUSD`, 2021-01-01..2024-12-31, 240m -> 60m).

Strictly enforces:
- Single-process single-timeframe serial execution (8GB M1 RAM safety; exits cleanly between TFs).
- D-69 / Split v2 vault locks:
  * Training window strictly `2021-01-01 .. 2024-12-31`, `--data-cutoff "2024-12-31 23:59:59"`.
  * ZERO access to `2025 (C2+C3)` or `2026 (C4+C5)` (`MT4_Look = 0`).
  * `--allow-h1-warmup --warmup-bars 600` (borrows <=600 read-only pre-2021 bars for MA600, ZERO 2020 signals).
  * `--panel-balance archive_v2` (exact annual 0.50:0.50 XAUUSD:OILUSD balance).
  * `USDCNH` strictly read-only negative-control silence probe on `2023-01-01 .. 2024-12-31`.
- Computes homogeneous White Reality Check (WRC) on the shared append-only trial ledger and writes
  a script-generated summary JSON (`mt4_stage1_summary.json`, Constitution Iron Rule 7).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PYTHON_BIN = str(PROJECT_ROOT / ".venv" / "bin" / "python3")
MT4_SQLITE = str(PROJECT_ROOT / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3")
OUT_ROOT = Path(__file__).resolve().parent / "mt4_stage1"
LEDGER_PATH = OUT_ROOT / "mt4_stage1_ledger.jsonl"
DATA_CUTOFF = "2024-12-31 23:59:59"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _run(cmd: list[str], label: str) -> float:
    t0 = time.time()
    print(f"\n[RUN] {label}\n  cmd: {' '.join(cmd)}", flush=True)
    res = subprocess.run(cmd, cwd=str(PROJECT_ROOT), check=True)
    dt_s = time.time() - t0
    print(f"[DONE] {label} ({dt_s:.1f}s, rc={res.returncode})", flush=True)
    return dt_s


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
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    if LEDGER_PATH.exists():
        LEDGER_PATH.unlink()

    timings: dict[str, float] = {}
    for tf in ("240m", "60m"):
        base_args = [
            PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
            "--mode", "step_a_2025",
            "--mt4-sqlite", MT4_SQLITE,
            "--mt4-symbols", "XAUUSD,OILUSD",
            "--eval-start-date", "2021-01-01",
            "--eval-end-date", "2024-12-31",
            "--allow-h1-warmup",
            "--warmup-bars", "600",
            "--panel-balance", "archive_v2",
            "--timeframes", tf,
            "--barrier", "both",
            "--backend", "both",
            "--data-cutoff", DATA_CUTOFF,
            "--trial-ledger", str(LEDGER_PATH),
        ]
        # 1) Main Step A (standard WF, all_abcde)
        main_out = OUT_ROOT / "step_a_main"
        timings[f"step_a_{tf}"] = _run(
            base_args + ["--families", "all_abcde", "--out-dir", str(main_out)],
            f"MT4 Step A main ({tf})",
        )
        # 2) Pre-fit LOSO-WF (XAUUSD <-> OILUSD out-of-sector)
        loso_out = OUT_ROOT / "loso_wf"
        timings[f"loso_{tf}"] = _run(
            base_args + ["--validation-scheme", "loso_wf", "--families", "all_abcdef", "--out-dir", str(loso_out)],
            f"MT4 LOSO-WF ({tf})",
        )
        # 3) Pullback FSM nested ablation (M0 vs M1 vs M2)
        fsm_out = OUT_ROOT / "fsm_ablation"
        timings[f"fsm_{tf}"] = _run(
            base_args + ["--validation-scheme", "pullback_fsm_ablation", "--families", "all_abcde", "--out-dir", str(fsm_out)],
            f"MT4 Pullback FSM Ablation ({tf})",
        )
        # 4) USDCNH (2023-2024) read-only negative-control silence probe on each frozen main bundle
        for bar_name in ("sym_1_1", "clean_15_075"):
            for bk in ("logistic", "hgb"):
                m_path = main_out / tf / bar_name / bk / f"step_a_{tf}_{bar_name}_{bk}_manifest.json"
                if not m_path.is_file():
                    continue
                probe_out = OUT_ROOT / "usdcnh_probe" / tf / bar_name / bk
                timings[f"usdcnh_{tf}_{bar_name}_{bk}"] = _run(
                    [
                        PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                        "--mode", "zero_shot_oob",
                        "--frozen-manifest", str(m_path),
                        "--mt4-sqlite", MT4_SQLITE,
                        "--mt4-symbols", "USDCNH",
                        "--eval-start-date", "2023-01-01",
                        "--eval-end-date", "2024-12-31",
                        "--warmup-bars", "600",
                        "--data-cutoff", DATA_CUTOFF,
                        "--n-perms", "200",
                        "--out-dir", str(probe_out),
                    ],
                    f"USDCNH silence probe ({tf} {bar_name} {bk})",
                )

    # 5) Compute WRC across the shared ledger and assemble machine-verified summary JSON
    from quant_lib.self_learner.pipeline import evaluate_trial_ledger_wrc

    wrc_res = evaluate_trial_ledger_wrc(LEDGER_PATH, n_boot=1000)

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
                    loso_rows.append({
                        "timeframe": tf, "barrier": bar_name, "backend": bk,
                        "n_clusters": lcw["n_clusters"],
                        "cluster_wr_1t": lcw["cluster_net_win_rate_1t"],
                        "cluster_exp_1t": lcw["cluster_expectancy_net_1t_sigma"],
                        "cluster_exp_2t": lcw["cluster_expectancy_net_2t_sigma"],
                        "per_sector_loso_summary": lr["per_sector_loso_summary"],
                        "block_boot_prob_gt_zero": lr["calendar_block_bootstrap"].get("per_trade_prob_gt_zero"),
                    })
                fp = OUT_ROOT / "fsm_ablation" / tf / bar_name / f"pullback_fsm_ablation_{tf}_{bar_name}_{bk}_report.json"
                if fp.is_file():
                    fr = json.loads(fp.read_text(encoding="utf-8"))
                    fsm_rows.append({
                        "timeframe": tf, "barrier": bar_name, "backend": bk,
                        "total_opps": fr["total_causal_opportunities"],
                        "nested_deltas": fr["nested_deltas"],
                    })

    summary = {
        "schema": "mt4_stage1_240m_60m_summary_v585",
        "data_cutoff": DATA_CUTOFF,
        "mt4_vault_guard": "2021-01-01..2024-12-31 ONLY (H1<=2020 warmup<=600 read-only; C2/C3 2025 & C4/C5 2026 UNTOUCHED)",
        "timings_sec": {k: round(v, 2) for k, v in timings.items()},
        "main_step_a_rows": main_rows,
        "loso_wf_rows": loso_rows,
        "fsm_ablation_rows": fsm_rows,
        "wrc": wrc_res,
    }
    sum_path = OUT_ROOT / "mt4_stage1_summary.json"
    sum_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[ALL DONE] Summary written to {sum_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
