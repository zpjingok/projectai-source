#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 208 (Explore · Independent Mean-Reversion Species · D-72 / D-75 / D-77):
  Evaluate 3 Elastic-Snapback / Mean-Reversion entry formulations (`MR1_PDK_Snapback`,
  `MR2_ZScore_Rej`, `MR3_PDK_WithMacroRiver`) x 4 Mean-Reversion target exits
  (`M1_TP_MA10`, `M2_TP_MA20`, `M3_Fix10R`, `M4_Fix15R`, 12-bar max hold) against
  10-seed matched random entries on domestic `Design_2025_2026 ONLY` (`15 x 9`,
  `Val_Look=0`, `MT4_Look=0`).
"""
from __future__ import annotations

import ast
import hashlib
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 208
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R195_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.elastic_snapback import v1 as mr_ent  # noqa: E402
from quant_lib.exits.meanrev_target import v1 as mr_ext  # noqa: E402
from quant_lib.exits.parabolic_danger_k import v1 as pdk  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
SMALL_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m")
BIG_TFS: Tuple[str, ...] = ("60m", "120m", "240m", "1d", "2d")
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
VARIANTS: Tuple[str, ...] = mr_ent.MR_VARIANTS
POLICIES: Tuple[str, ...] = mr_ext.MEANREV_EXIT_POLICIES
N_RS_SEEDS = 10

ENT_PATH = PROJECT_ROOT / "quant_lib/entries/elastic_snapback/v1.py"
EXT_PATH = PROJECT_ROOT / "quant_lib/exits/meanrev_target/v1.py"


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    pdk_sha12 = _sha12(Path(pdk.__file__))
    assert pdk_sha12 == "4fa36b996e45", f"Frozen PDK mismatch: {pdk_sha12}"

    for p in (ENT_PATH, EXT_PATH):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        nums = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))}
        assert "max_gap" not in names and 86400 not in nums, f"D-75 violation in {p}"

    trunc_cuts = 0
    trunc_diffs = 0
    mirror_checks = 0
    mirror_diffs = 0

    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@SHFE.ru", "10m"), ("KQ.i@CZCE.SH", "15m"), ("KQ.i@GFEX.lc", "120m")):
        cost_info = cost_table[sym.split("@", 1)[1]]
        tick = float(cost_info["tick"])
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        tail_n = min(1400, len(c))
        o0, h0, l0, c0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:]
        times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars[-tail_n:]], dtype=np.int64)

        k_ref = 2.0 * float(np.median(c0))
        if k_ref <= float(np.max(h0)) + 50.0:
            k_ref = float(np.max(h0)) + 100.0
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        mctx_o = {sd: mr_ext.precompute_meanrev_exit_context(o0, h0, l0, c0, sd) for sd in (1, -1)}
        mctx_m = {sd: mr_ext.precompute_meanrev_exit_context(om, hm, lm, cm, sd) for sd in (1, -1)}

        for var in VARIANTS:
            hits_o = mr_ent.scan_elastic_snapback(o0, h0, l0, c0, tick=tick, min_stop_ticks=8.0, variant=var)
            hits_m = mr_ent.scan_elastic_snapback(om, hm, lm, cm, tick=tick, min_stop_ticks=8.0, variant=var)
            mirror_checks += 1
            sig_o = [(int(x["sig_idx"]), int(x["side"]), round(float(x["risk"]), 5)) for x in hits_o]
            sig_m = [(int(x["sig_idx"]), -int(x["side"]), round(float(x["risk"]), 5)) for x in hits_m]
            if sig_o != sig_m:
                mirror_diffs += 1

            for hit in hits_o[:3]:
                j = int(hit["sig_idx"])
                sd = int(hit["side"])
                sl_p = float(hit["sl_price"])
                rk = float(hit["risk"])
                sl_m = k_ref - sl_p
                for pol in POLICIES:
                    ro = mr_ext.simulate_meanrev_exit_causal(mctx_o[sd], j, tail_n - 1, sd, sl_p, rk, cost_info, times_c, policy=pol)
                    rm = mr_ext.simulate_meanrev_exit_causal(mctx_m[-sd], j, tail_n - 1, -sd, sl_m, rk, cost_info, times_c, policy=pol)
                    mirror_checks += 1
                    if ro["exit_idx"] != rm["exit_idx"] or ro["exit_reason"] != rm["exit_reason"] or abs(ro["net_2t_r"] - rm["net_2t_r"]) > 1e-5:
                        mirror_diffs += 1

                    if ro["exit_reason"] != "end_horizon" and trunc_cuts < 12:
                        trunc_cuts += 1
                        cut = int(ro["exit_idx"]) + 1
                        sub_hits = mr_ent.scan_elastic_snapback(o0[:cut], h0[:cut], l0[:cut], c0[:cut], tick=tick, min_stop_ticks=8.0, variant=var)
                        exp_sigs = [(int(x["sig_idx"]), int(x["side"])) for x in hits_o if int(x["sig_idx"]) < cut - 1]
                        got_sigs = [(int(x["sig_idx"]), int(x["side"])) for x in sub_hits]
                        if exp_sigs != got_sigs:
                            trunc_diffs += 1
                        sub_mctx = mr_ext.precompute_meanrev_exit_context(o0[:cut], h0[:cut], l0[:cut], c0[:cut], sd)
                        rsub = mr_ext.simulate_meanrev_exit_causal(sub_mctx, j, cut - 1, sd, sl_p, rk, cost_info, times_c[:cut], policy=pol)
                        if rsub["exit_idx"] != ro["exit_idx"] or abs(rsub["net_2t_r"] - ro["net_2t_r"]) > 1e-9:
                            trunc_diffs += 1

    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"
    assert trunc_diffs == 0, f"Trunc diffs={trunc_diffs}"

    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ut_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and ut_ran >= 17

    return {
        "p0_all_pass": True,
        "pdk_sha12": pdk_sha12,
        "ent_sha12": _sha12(ENT_PATH),
        "ext_sha12": _sha12(EXT_PATH),
        "truncation_cuts": int(trunc_cuts),
        "truncation_diffs": int(trunc_diffs),
        "mirror_checks": int(mirror_checks),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": True, "tests_ran": int(ut_ran), "elapsed_sec": round(time.time() - t_ut, 2)},
    }


def _k1_filter_slot(recs: Sequence[Dict[str, Any]], pol: str) -> List[Dict[str, Any]]:
    ordered = sorted(recs, key=lambda r: (int(r["j"]), int(r["side"])))
    kept: List[Dict[str, Any]] = []
    cur_exit_ts = -1
    for r in ordered:
        if int(r["entry_close_ts"]) > cur_exit_ts:
            kept.append(r)
            cur_exit_ts = int(r["exits"][pol]["exit_close_ts"])
    return kept


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "records": {v: {p: [] for p in POLICIES} for v in VARIANTS},
        "rs_avg": {v: {p: [] for p in POLICIES} for v in VARIANTS},
    }
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 70:
        return empty_out

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return empty_out

    n = len(bars)
    o, h, l, c = r171.bars_to_arrays(bars)
    mctx_by_sd = {sd: mr_ext.precompute_meanrev_exit_context(o, h, l, c, sd) for sd in (1, -1)}

    records_out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {v: {p: [] for p in POLICIES} for v in VARIANTS}
    rs_avg: Dict[str, Dict[str, List[Tuple[int, float]]]] = {v: {p: [] for p in POLICIES} for v in VARIANTS}

    valid_lo = max(int(d0), 40)
    valid_hi = n - 2

    for var in VARIANTS:
        hits = mr_ent.scan_elastic_snapback(o, h, l, c, tick=tick, min_stop_ticks=8.0, variant=var, min_j=int(d0))
        built: List[Dict[str, Any]] = []
        for hit in hits:
            j = int(hit["sig_idx"])
            sd = int(hit["side"])
            sl_p = float(hit["sl_price"])
            rk = float(hit["risk"])
            ex_map = {
                pol: mr_ext.simulate_meanrev_exit_causal(mctx_by_sd[sd], j, n - 1, sd, sl_p, rk, cost_info, times_c, policy=pol)
                for pol in POLICIES
            }
            built.append({
                "sym": sym,
                "tf": tf,
                "j": j,
                "side": sd,
                "entry_close_ts": int(times_c[j]),
                "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                "risk": rk,
                "exits": ex_map,
            })

        for pol in POLICIES:
            kept = _k1_filter_slot(built, pol)
            records_out[var][pol] = kept
            if kept and valid_hi > valid_lo:
                pools_by_sd = {1: [], -1: []}
                for r in kept:
                    pools_by_sd[int(r["side"])].append(float(r["risk"]))
                for seed_i in range(N_RS_SEEDS):
                    h_seed = int(hashlib.md5(f"r208|{sym}|{tf}|{var}|{pol}|{seed_i}".encode()).hexdigest()[:8], 16)
                    rng = np.random.default_rng(h_seed)
                    rs_vals: List[float] = []
                    for sd in (1, -1):
                        rks = pools_by_sd[sd]
                        if not rks:
                            continue
                        js = rng.integers(valid_lo, valid_hi, size=len(rks))
                        for jr, rk in zip(js, rks):
                            jr_i = int(jr)
                            sl_r = float(c[jr_i]) - sd * rk
                            sim_r = mr_ext.simulate_meanrev_exit_causal(mctx_by_sd[sd], jr_i, n - 1, sd, sl_r, rk, cost_info, times_c, policy=pol)
                            rs_vals.append(float(sim_r["net_2t_r"]))
                    if rs_vals:
                        rs_avg[var][pol].append((len(rs_vals), sum(rs_vals)))

    return {"sym": sym, "tf": tf, "records": records_out, "rs_avg": rs_avg}


def _summarize(recs: Sequence[Dict[str, Any]], pol: str, rs_list: Sequence[Tuple[int, float]]) -> Dict[str, Any]:
    if not recs:
        return {
            "n": 0, "wr_pct": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0,
            "mdd_2t_r": 0.0, "h1_2t_r": 0.0, "h2_2t_r": 0.0, "rs_avg_2t": 0.0, "delta_vs_rs": 0.0,
        }
    ordered = sorted(recs, key=lambda r: (int(r["exits"][pol]["exit_close_ts"]), int(r["entry_close_ts"])))
    vals = [float(r["exits"][pol]["net_2t_r"]) for r in ordered]
    h1 = sum(float(r["exits"][pol]["net_2t_r"]) for r in ordered if r["year_bucket"] == "H1_2025")
    h2 = sum(float(r["exits"][pol]["net_2t_r"]) for r in ordered if r["year_bucket"] == "H2_2026")
    cum = pk = mdd = 0.0
    for x in vals:
        cum += x
        if cum > pk:
            pk = cum
        if pk - cum > mdd:
            mdd = pk - cum
    wins = sum(1 for x in vals if x > 0.0)
    rs_n = sum(x[0] for x in rs_list)
    rs_s = sum(x[1] for x in rs_list)
    rs_avg = (rs_s / rs_n) if rs_n > 0 else 0.0
    avg = sum(vals) / len(vals)
    return {
        "n": int(len(vals)),
        "wr_pct": round(100.0 * wins / len(vals), 1),
        "sum_2t_r": round(sum(vals), 2),
        "avg_2t_r": round(avg, 4),
        "mdd_2t_r": round(mdd, 2),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "rs_avg_2t": round(rs_avg, 4),
        "delta_vs_rs": round(avg - rs_avg, 4),
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines = [
        f"# Run {RUN_ID}：独立均值回归物种（`Elastic Snapback` × `MeanRev Target`）探索",
        "",
        f"- **口径**：国内 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，`15×9`，`Val_Look=0, MT4_Look=0`），同周期槽位 `K=1`，强平 `12K`。",
        f"- **P0 硬校验**：`truncation_diffs={p0['truncation_diffs']}`（`{p0['truncation_cuts']}` 刀）、`mirror_diffs={p0['mirror_diffs']}`（`{p0['mirror_checks']}` 项）、`core_v1={p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
    ]
    for scope_lbl, scope_key in (("All_9TF (`5m~2d`)", "All_9TF"), ("Small_5m_30m (`5m~30m`)", "Small_5m_30m"), ("Big_60m_2d (`60m~2d`)", "Big_60m_2d")):
        lines.extend([
            "",
            f"## {scope_lbl}",
            "",
            "| 入场 × 出场 | `N` | 胜率% | 净 `2t R` | 均 `2t R` | `MaxDD` | `H1 / H2` (`2t R`) | 随机均值 | `Δ vs 随机` |",
            "|---|---:|---:|---:|---:|---:|---|---:|---:|",
        ])
        for var in VARIANTS:
            for pol in POLICIES:
                s = res["matrix"][scope_key][var][pol]
                lines.append(
                    f"| `{var}` × `{pol}` | {s['n']} | {s['wr_pct']} | {s['sum_2t_r']:+.2f} | "
                    f"{s['avg_2t_r']:+.4f} | {s['mdd_2t_r']:.2f}R | {s['h1_2t_r']:+.2f} / {s['h2_2t_r']:+.2f} | "
                    f"{s['rs_avg_2t']:+.4f} | {s['delta_vs_rs']:+.4f} |"
                )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    cost_table = r172.r147.r123.load_full_cost_table()
    p0 = run_p0_checks(cost_table)

    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    all_recs: Dict[str, Dict[str, List[Dict[str, Any]]]] = {v: {p: [] for p in POLICIES} for v in VARIANTS}
    all_rs: Dict[str, Dict[str, Dict[str, List[Tuple[int, float]]]]] = {
        "All_9TF": {v: {p: [] for p in POLICIES} for v in VARIANTS},
        "Small_5m_30m": {v: {p: [] for p in POLICIES} for v in VARIANTS},
        "Big_60m_2d": {v: {p: [] for p in POLICIES} for v in VARIANTS},
    }
    small_set = set(SMALL_TFS)

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for res_w in pool.map(_process_sym_tf_worker, tasks):
            sc_k = "Small_5m_30m" if res_w["tf"] in small_set else "Big_60m_2d"
            for var in VARIANTS:
                for pol in POLICIES:
                    all_recs[var][pol].extend(res_w["records"][var][pol])
                    all_rs["All_9TF"][var][pol].extend(res_w["rs_avg"][var][pol])
                    all_rs[sc_k][var][pol].extend(res_w["rs_avg"][var][pol])

    matrix: Dict[str, Any] = {"All_9TF": {}, "Small_5m_30m": {}, "Big_60m_2d": {}}
    for scope_key, tf_set in (("All_9TF", set(ALL_TFS)), ("Small_5m_30m", small_set), ("Big_60m_2d", set(BIG_TFS))):
        for var in VARIANTS:
            matrix[scope_key][var] = {}
            for pol in POLICIES:
                sub = [r for r in all_recs[var][pol] if r["tf"] in tf_set]
                matrix[scope_key][var][pol] = _summarize(sub, pol, all_rs[scope_key][var][pol])

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "scale_periods": [5, 9, 10, 12, 15, 20, 30, 60, 120, 240, 1, 2],
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "matrix": matrix,
    }
    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps({
        "run_id": RUN_ID,
        "topic": "Independent Elastic Snapback Mean-Reversion Exploration",
        "val_look_increment": 0,
        "mt4_look": 0,
        "formula_entries": [
            "quant_lib/entries/elastic_snapback/v1.py",
            "quant_lib/exits/meanrev_target/v1.py",
        ],
        "positive_samples": [],
        "negative_samples": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num}")


if __name__ == "__main__":
    main()
