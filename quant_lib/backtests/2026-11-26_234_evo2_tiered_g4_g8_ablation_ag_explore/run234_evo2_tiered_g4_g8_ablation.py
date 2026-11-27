#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 234 (Explore · D-78 Gate 3 Tiered & Scoped `G4 + Gold_Core-Only G8` Ablation):
Evaluates scoped `G4_S1_P2_VetoChopPB` (`5m..10m / 5m..15m / 5m..30m`) and
`Gold_Core_A_IT`-only `G8_OppTB2_HTF_MA_W2` on frozen `cand_scurve_evo2_full_routed`
(`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`, ZERO edits to existing `.py` files).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_234_evo2_tiered_g4_g8_ablation_ag_explore/run234_evo2_tiered_g4_g8_ablation.py
"""
from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import os
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 234
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"
R233_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R222_DIR, R227_DIR, R233_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402
import run233_evo2_f7b6_regime_gate_bt as r233  # noqa: E402
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402

MODELS_ORDER: Tuple[str, ...] = (
    "M0_Base_NoGate",
    "M1_GoldOnly_G8",
    "M2_G4_5m_10m_All",
    "M3_G4_5m_15m_All",
    "M4_G4_5m_30m_All",
    "M5_G4_5m_10m_Plus_GoldG8",
    "M6_G4_5m_15m_Plus_GoldG8",
    "M7_G4_5m_30m_Plus_GoldG8",
    "M8_GoldOnly_G4_5m30m_G8",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _derive_model_flags(rec: Dict[str, Any]) -> Dict[str, bool]:
    g4 = bool(rec["gate_pass"]["G4_S1_P2_VetoChopPB"])
    g8 = bool(rec["gate_pass"]["G8_OppTB2_HTF_MA_W2"])
    tf = str(rec["tf"])
    is_gold = int(rec["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)

    m1 = (not is_gold) or g8
    m2 = (tf not in ("5m", "10m")) or g4
    m3 = (tf not in ("5m", "10m", "15m")) or g4
    m4 = (tf not in ("5m", "10m", "15m", "30m")) or g4
    return {
        "M0_Base_NoGate": True,
        "M1_GoldOnly_G8": m1,
        "M2_G4_5m_10m_All": m2,
        "M3_G4_5m_15m_All": m3,
        "M4_G4_5m_30m_All": m4,
        "M5_G4_5m_10m_Plus_GoldG8": bool(m2 and m1),
        "M6_G4_5m_15m_Plus_GoldG8": bool(m3 and m1),
        "M7_G4_5m_30m_Plus_GoldG8": bool(m4 and m1),
        "M8_GoldOnly_G4_5m30m_G8": (not is_gold) or bool(m4 and g8),
    }


def _compute_step3a_models(base_ind_trades: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    ek = r233.ROUTED_EK
    n_base = len(base_ind_trades)
    all_v2_sorted = sorted((float(t["exits"][ek]["net_2t_r"]) for t in base_ind_trades), reverse=True)
    top5_cnt = max(1, int(math.ceil(0.05 * n_base))) if n_base > 0 else 0
    base_top5_sum = sum(all_v2_sorted[:top5_cnt]) if top5_cnt > 0 else 0.0
    indexed = sorted(
        enumerate(base_ind_trades),
        key=lambda x: float(x[1]["exits"][ek]["net_2t_r"]),
        reverse=True,
    )
    top5_indices = {idx for idx, _ in indexed[:top5_cnt]}

    out: Dict[str, Any] = {}
    for m in MODELS_ORDER:
        kept = [t for t in base_ind_trades if t["model_pass"][m]]
        vetoed = [t for t in base_ind_trades if not t["model_pass"][m]]
        km = r233._summarize_trade_list(kept, ek=ek)
        vm = r233._summarize_trade_list(vetoed, ek=ek)
        kept_top5_sum = sum(
            float(t["exits"][ek]["net_2t_r"])
            for idx, t in enumerate(base_ind_trades)
            if idx in top5_indices and t["model_pass"][m]
        )
        top5_kept_pct = (100.0 * kept_top5_sum / base_top5_sum) if abs(base_top5_sum) > 1e-9 else 100.0
        veto_pct = 100.0 * len(vetoed) / max(n_base, 1)
        out[m] = {
            "veto_pct": round(veto_pct, 2),
            "top5_kept_pct": round(top5_kept_pct, 2),
            "kept": km,
            "vetoed": vm,
        }
    return out


def _compute_step3b_models(all_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    ek = r233.ROUTED_EK
    tfs = r233.TFS_8
    base_ind = r189._filter_indep_tf_union(all_records, ek, tfs)
    base_ind_keys = {(str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) for r in base_ind}
    base_ind_sum = sum(float(r["exits"][ek]["net_2t_r"]) for r in base_ind)

    base_sh = r189._k1_filter_shared_cross_tf(all_records, ek)
    base_sh_sum = sum(float(r["exits"][ek]["net_2t_r"]) for r in base_sh)

    out_ind: Dict[str, Any] = {}
    out_shk1: Dict[str, Any] = {}
    out_gold_cap8: Dict[str, Any] = {}
    out_split_shk1: Dict[str, Any] = {}
    out_split_ind: Dict[str, Any] = {}

    for m in MODELS_ORDER:
        gated = [r for r in all_records if r["model_pass"][m]]

        ind_kept = r189._filter_indep_tf_union(gated, ek, tfs)
        ind_m = r233._summarize_trade_list(ind_kept, ek=ek)
        reentries = [
            r for r in ind_kept
            if (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) not in base_ind_keys
        ]
        ind_m["delta_vs_m0_2t_r"] = round(float(ind_m["sum_2t_r"]) - float(base_ind_sum), 2)
        ind_m["re_n"] = int(len(reentries))
        ind_m["re_sum_2t_r"] = round(sum(float(r["exits"][ek]["net_2t_r"]) for r in reentries), 2)
        out_ind[m] = ind_m

        sh_kept = r189._k1_filter_shared_cross_tf(gated, ek)
        sh_m = r233._summarize_trade_list(sh_kept, ek=ek)
        sh_m["delta_vs_m0_2t_r"] = round(float(sh_m["sum_2t_r"]) - float(base_sh_sum), 2)
        out_shk1[m] = sh_m

        gold_pool = [r for r in gated if int(r["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)]
        tb_pool = [r for r in gated if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV]

        sh_gold = r189._k1_filter_shared_cross_tf(gold_pool, ek)
        sh_tb = r189._k1_filter_shared_cross_tf(tb_pool, ek)

        out_gold_cap8[m] = r227._simulate_account_portfolio(
            [("Gold", sh_gold, ek, 1.0, 0)],
            cap_freebe=r233.PORTFOLIO_CAP_FREEBE,
        )
        out_split_shk1[m] = r227._simulate_account_portfolio(
            [("Gold", sh_gold, ek, 1.0, 0), ("TierB", sh_tb, ek, 0.5, 1)],
            cap_freebe=r233.PORTFOLIO_CAP_FREEBE,
        )

        ind_gold = r189._filter_indep_tf_union(gold_pool, ek, tfs)
        ind_tb = r189._filter_indep_tf_union(tb_pool, ek, tfs)
        out_split_ind[m] = r227._simulate_account_portfolio(
            [("Gold", ind_gold, ek, 1.0, 0), ("TierB", ind_tb, ek, 0.5, 1)],
            cap_freebe=r233.PORTFOLIO_CAP_FREEBE,
        )

    m0_gold = float(out_gold_cap8["M0_Base_NoGate"]["net_2t_r"])
    m0_sb_sh = float(out_split_shk1["M0_Base_NoGate"]["net_2t_r"])
    m0_sb_ind = float(out_split_ind["M0_Base_NoGate"]["net_2t_r"])
    for m in MODELS_ORDER:
        out_gold_cap8[m]["delta_vs_m0_2t_r"] = round(float(out_gold_cap8[m]["net_2t_r"]) - m0_gold, 2)
        out_split_shk1[m]["delta_vs_m0_2t_r"] = round(float(out_split_shk1[m]["net_2t_r"]) - m0_sb_sh, 2)
        out_split_ind[m]["delta_vs_m0_2t_r"] = round(float(out_split_ind[m]["net_2t_r"]) - m0_sb_ind, 2)

    return {
        "indep_tf": out_ind,
        "shared_k1": out_shk1,
        "gold_core_shk1_cap8": out_gold_cap8,
        "split_book_shk1_cap8": out_split_shk1,
        "split_book_indep_cap8": out_split_ind,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines: List[str] = [
        "# Run 234：分档分周期 `G4[5m..10m/15m/30m] + Gold_Core 独挂 G8` 组合消融回测（`Design_2025_2026`）",
        "",
        "## 0. 元数据、冻结校验与对账结果",
        f"- **数据切片**：`Design_2025_2026 ONLY`（`{res['design_start']} .. {res['data_cutoff']}`, `15` 期货 × `8` 周期 `5m..1d`, 共 `{res['total_bars_8tf']}` 根 K 线）。`Val_Look={res['val_look']}`, `MT4_Look={res['mt4_look']}`, 耗时 `{res['elapsed_sec']}s`。",
        f"- **零改动与基线对账**：`p0_all_pass={p0['p0_all_pass']}` · `core_v1 {p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}` · `M0 SplitBook_ShK1_Cap8=+328.18R (+63.35%)`、`SplitBook_Indep_Cap8=+401.32R (+96.10%)` 与 Run 230 / Run 233 `0.00` 差精确复现。",
        "",
        "## 1. Step 3A：固定入场与离场同样本拦截体检（含 `H1 / H2` 拆分）",
        "",
        "### (A) `Full_AB_IT (5m..1d)`",
        "| 模型 (`Model`) | 拦截率% | `Kept N` (`WR%`) | `Kept AvgR` | `Kept SumR` (`H1 / H2` / `MaxDD`) | `Vetoed N` (`WR%`) | `Vetoed AvgR / SumR` | `Vetoed H1 / H2` | `Top5% 留存%` |",
        "|---|---:|---|---:|---|---|---|---:|---:|",
    ]
    for m in MODELS_ORDER:
        d = res["step3a"]["full_ab_it_5m_1d"][m]
        k, v = d["kept"], d["vetoed"]
        lines.append(
            f"| `{m}` | {d['veto_pct']:.2f} | {k['n']} (`{k['wr_2t_pct']:.2f}%`) | {k['avg_2t_r']:+.4f} | "
            f"{k['sum_2t_r']:+.2f}R (`{k['h1_2t_r']:+.2f} / {k['h2_2t_r']:+.2f}` / {k['max_dd_2t_r']:.2f}R) | "
            f"{v['n']} (`{v['wr_2t_pct']:.2f}%`) | {v['avg_2t_r']:+.4f} / {v['sum_2t_r']:+.2f}R | "
            f"{v['h1_2t_r']:+.2f} / {v['h2_2t_r']:+.2f} | {d['top5_kept_pct']:.2f} |"
        )

    for scope_key, title in (
        ("gold_core_5m_1d", "### (B) `Gold_Core_A_IT (5m..1d)`（重点核查 `M1_GoldOnly_G8` `H1 / H2` 拆分）"),
        ("tier_b_5m_1d", "### (C) `Tier_B (5m..1d)`"),
    ):
        lines.extend([
            "",
            title,
            "| 模型 (`Model`) | 拦截率% | `Kept N` (`WR%`) | `Kept AvgR` | `Kept SumR` (`H1 / H2` / `MaxDD`) | `Vetoed N` (`WR%`) | `Vetoed AvgR / SumR` | `Vetoed H1 / H2` | `Top5% 留存%` |",
            "|---|---:|---|---:|---|---|---|---:|---:|",
        ])
        for m in MODELS_ORDER:
            d = res["step3a"][scope_key][m]
            k, v = d["kept"], d["vetoed"]
            lines.append(
                f"| `{m}` | {d['veto_pct']:.2f} | {k['n']} (`{k['wr_2t_pct']:.2f}%`) | {k['avg_2t_r']:+.4f} | "
                f"{k['sum_2t_r']:+.2f}R (`{k['h1_2t_r']:+.2f} / {k['h2_2t_r']:+.2f}` / {k['max_dd_2t_r']:.2f}R) | "
                f"{v['n']} (`{v['wr_2t_pct']:.2f}%`) | {v['avg_2t_r']:+.4f} / {v['sum_2t_r']:+.2f}R | "
                f"{v['h1_2t_r']:+.2f} / {v['h2_2t_r']:+.2f} | {d['top5_kept_pct']:.2f} |"
            )

    s3b = res["step3b_5m_1d"]
    lines.extend([
        "",
        "## 2. Step 3B：流式回测与 `1000000 RMB Cap_FreeBE=8` 组合对比（`5m..1d`）",
        "",
        "### (A) `IndepTF`、`SharedK1` 与 `Gold_Core_ShK1_Cap8` 单核",
        "| 模型 (`Model`) | `Ind N` (`WR%`) | `Ind SumR` (`ΔM0` / `MaxDD` / `Eq15%`) | `ShK1 N` (`WR%`) | `ShK1 SumR` (`ΔM0` / `MaxDD` / `Eq15%`) | `Gold_Cap8 N (拒)` | `Gold_Cap8 2t R` (`ΔM0` / `MaxDD%` / `Eq15%`) |",
        "|---|---|---|---|---|---|---|",
    ])
    for m in MODELS_ORDER:
        im = s3b["indep_tf"][m]
        sm = s3b["shared_k1"][m]
        gm = s3b["gold_core_shk1_cap8"][m]
        lines.append(
            f"| `{m}` | {im['n']} (`{im['wr_2t_pct']:.2f}%`) | {im['sum_2t_r']:+.2f}R (`{im['delta_vs_m0_2t_r']:+.2f}R` / {im['max_dd_2t_r']:.2f}R / {im['eq15_2t_pct']:+.2f}%) | "
            f"{sm['n']} (`{sm['wr_2t_pct']:.2f}%`) | {sm['sum_2t_r']:+.2f}R (`{sm['delta_vs_m0_2t_r']:+.2f}R` / {sm['max_dd_2t_r']:.2f}R / {sm['eq15_2t_pct']:+.2f}%) | "
            f"{gm['n']} ({gm['rejected_n']}) | {gm['net_2t_r']:+.2f}R (`{gm['delta_vs_m0_2t_r']:+.2f}R` / {gm['max_dd_2t_pct']:.2f}% / {gm['eq15_2t_pct']:+.2f}%) |"
        )

    lines.extend([
        "",
        "### (B) `SplitBook 5m..1d` (`Gold 1R || Tier_B 0.5R`, `1000000 RMB Cap_FreeBE=8`)",
        "| 模型 (`Model`) | `ShK1 N (拒)` | `ShK1 2t R` (`ΔM0`) | `ShK1 年化%` | `ShK1 MaxDD%` | `ShK1 Eq15%` | `ShK1 PF` | `ShK1 H1 / H2` | `Indep N (拒)` | `Indep 2t R` (`ΔM0`) | `Indep MaxDD%` | `Indep Eq15%` | `Indep H1 / H2` |",
        "|---|---:|---|---:|---:|---:|---:|---|---:|---|---:|---:|---|",
    ])
    for m in MODELS_ORDER:
        ps = s3b["split_book_shk1_cap8"][m]
        pi = s3b["split_book_indep_cap8"][m]
        lines.append(
            f"| `{m}` | {ps['n']} ({ps['rejected_n']}) | {ps['net_2t_r']:+.2f}R (`{ps['delta_vs_m0_2t_r']:+.2f}R`) | "
            f"{ps['ann_2t_pct']:+.2f}% | {ps['max_dd_2t_pct']:.2f}% | {ps['eq15_2t_pct']:+.2f}% | {ps['pf_2t']:.2f} | {ps['h1_2t_r']:+.2f} / {ps['h2_2t_r']:+.2f} | "
            f"{pi['n']} ({pi['rejected_n']}) | {pi['net_2t_r']:+.2f}R (`{pi['delta_vs_m0_2t_r']:+.2f}R`) | "
            f"{pi['max_dd_2t_pct']:.2f}% | {pi['eq15_2t_pct']:+.2f}% | {pi['h1_2t_r']:+.2f} / {pi['h2_2t_r']:+.2f} |"
        )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = r233.run_p0_checks()
    p0["run234_script_sha12"] = _sha12(Path(__file__))
    cost_table = r172.r147.r123.load_full_cost_table()

    n_workers = min(8, os.cpu_count() or 4)
    worker_args = [(sym, cost_table) for sym in r233.UNIVERSE_15]
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        sym_outputs = pool.map(r233._process_symbol_worker, worker_args)

    all_records: List[Dict[str, Any]] = []
    total_bars_8tf = 0
    for out in sym_outputs:
        total_bars_8tf += int(out["design_bars_8tf"])
        for rec in out["records"]:
            rec["model_pass"] = _derive_model_flags(rec)
            all_records.append(rec)

    base_ind_5m_1d = r189._filter_indep_tf_union(all_records, r233.ROUTED_EK, r233.TFS_8)
    base_gold_5m_1d = [r for r in base_ind_5m_1d if int(r["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)]
    base_tb_5m_1d = [r for r in base_ind_5m_1d if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV]

    step3a = {
        "full_ab_it_5m_1d": _compute_step3a_models(base_ind_5m_1d),
        "gold_core_5m_1d": _compute_step3a_models(base_gold_5m_1d),
        "tier_b_5m_1d": _compute_step3a_models(base_tb_5m_1d),
    }
    step3b_5m_1d = _compute_step3b_models(all_records)

    # Exact baseline check vs Run 230 / Run 233
    m0_sh = step3b_5m_1d["split_book_shk1_cap8"]["M0_Base_NoGate"]
    m0_in = step3b_5m_1d["split_book_indep_cap8"]["M0_Base_NoGate"]
    assert abs(float(m0_sh["net_2t_r"]) - 328.18) < 1e-6, f"M0 SplitBook_ShK1 mismatch: {m0_sh}"
    assert abs(float(m0_in["net_2t_r"]) - 401.32) < 1e-6, f"M0 SplitBook_Indep mismatch: {m0_in}"

    elapsed_sec = round(time.time() - t0, 2)
    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "design_start": r233.DESIGN_START,
        "data_cutoff": r233.DATA_CUTOFF,
        "val_look": 0,
        "mt4_look": 0,
        "elapsed_sec": elapsed_sec,
        "initial_capital_rmb": 1000000,
        "cap_freebe": r233.PORTFOLIO_CAP_FREEBE,
        "total_bars_8tf": int(total_bars_8tf),
        "total_raw_records": int(len(all_records)),
        "p0_checks": p0,
        "core_manifest": build_core_manifest(),
        "step3a": step3a,
        "step3b_5m_1d": step3b_5m_1d,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    res_path = RUN_DIR / "results.json"
    rep_path = RUN_DIR / "report.md"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    rep_path.write_text(report_md, encoding="utf-8")
    print(f"Run {RUN_ID} complete in {elapsed_sec}s | report_num_verify={ok_num}")


if __name__ == "__main__":
    main()
