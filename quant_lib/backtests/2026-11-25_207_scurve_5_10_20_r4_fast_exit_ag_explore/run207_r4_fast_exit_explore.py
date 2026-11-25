#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 207 (Explore · Exit · D-72 / D-75 / D-77):
  Test decoupled Fast-Scalp / Tight-TP Exits (`quant_lib/exits/fast_scalp_exit/v1.py`)
  on `5/10/20` (`Track1_B4` Base=`StepBE_No48`, `Track2_b5` Base=`Wait3R_No48`) across
  domestic `Design_2025_2026 ONLY` (`15 x 9`, `Val_Look=0`, `MT4_Look=0`):
    - Scope A: `R4_CounterCap` bucket in `Focus_5m_120m` (plus `HalfSize_R4` benchmark)
    - Scope B: `5m & 10m` trades where `not is_pro_river` (MA120/168/300 not aligned pro-river)
"""
from __future__ import annotations

import ast
import concurrent.futures
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 207
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_explore"
R172_REAL_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_REAL_DIR, R189_DIR, R195_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.exits.fast_scalp_exit import v1 as fse  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402
from quant_lib.regimes.ma5060_dynamic_support import v1 as r_ma5060  # noqa: E402
from quant_lib.regimes.turtle_soup_state import v1 as r_tsoup  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

FOCUS_TFS: Tuple[str, ...] = r189.FOCUS_TFS
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
SCALE_KEY = "5_10_20"
TRACKS: Tuple[Tuple[str, str, str], ...] = (
    ("track1_b4", "Track1_B4", "StepBE_No48"),
    ("track2_b5", "Track2_b5", "Wait3R_No48"),
)
POLICIES: Tuple[str, ...] = fse.FAST_EXIT_POLICIES
FSE_PATH = PROJECT_ROOT / "quant_lib/exits/fast_scalp_exit/v1.py"


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    v2_sha12 = _sha12(Path(eng2.__file__))
    stex_sha12 = _sha12(Path(stex.__file__))
    assert v2_sha12 == "ab137549843c"
    assert stex_sha12 == "76aefdd6065b"

    src = FSE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    nums = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))}
    assert "max_gap" not in names and 86400 not in nums

    # Truncation + Base parity + Mirror invariance
    trunc_cuts = 0
    trunc_diffs = 0
    base_parity_diffs = 0
    mirror_checks = 0
    mirror_diffs = 0

    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@SHFE.ru", "10m"), ("KQ.i@CZCE.SH", "15m"), ("KQ.i@GFEX.lc", "120m")):
        root = sym.split("@", 1)[1]
        cost_info = cost_table[root]
        tick = float(cost_info["tick"])
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        tail_n = min(1400, len(c))
        o0, h0, l0, c0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:]
        times_open = np.array([int(b["time"]) for b in bars[-tail_n:]], dtype=np.int64)
        times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars[-tail_n:]], dtype=np.int64)

        k_ref = 2.0 * float(np.median(c0))
        if k_ref <= float(np.max(h0)) + 50.0:
            k_ref = float(np.max(h0)) + 100.0
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        ctx_v2 = eng2.precompute_engine_context(o0, h0, l0, c0, times_open, shift_p0=True)
        hits = eng2.scan_series_dual_track(ctx_v2, scale_key="5_10_20", min_j=max(0, tail_n - 500))["track1_b4"][:4]
        dummy_false = np.zeros(tail_n, dtype=bool)

        for sd in (1, -1):
            pr_o = fse.compute_pro_river_mask(o0, h0, l0, c0, sd)
            pr_m = fse.compute_pro_river_mask(om, hm, lm, cm, -sd)
            mirror_checks += 1
            if not np.array_equal(pr_o, pr_m):
                mirror_diffs += 1

        fctx_by_sd = {sd: fse.precompute_fast_exit_context(o0, h0, l0, c0, sd) for sd in (1, -1)}
        fctx_mir_by_sd = {sd: fse.precompute_fast_exit_context(om, hm, lm, cm, sd) for sd in (1, -1)}
        ectx_by_sd = {
            sd: stex.precompute_exit_context(o0, h0, l0, c0, sd, tick=tick, f=5, m=10, cr_mask=dummy_false, dk_mask=dummy_false)
            for sd in (1, -1)
        }

        for hit in hits:
            j = int(hit["j"])
            sd = int(hit["side"])
            t0_i, t_pk = int(hit["t0"]), int(hit["t_pk"])
            if j >= tail_n - 5:
                continue
            sl_eff, risk = r172.compute_unified_stop(h0, l0, c0, t_pk, j, sd, tick)
            s1_pk = float(np.max(h0[t0_i : t_pk + 1])) if sd == 1 else float(np.min(l0[t0_i : t_pk + 1]))
            sl_mir = float(k_ref - sl_eff)

            ref_base = stex.simulate_traj_river_exit_causal(
                ectx_by_sd[sd], j, tail_n - 1, sd, sl_eff, risk, s1_pk, cost_info, times_c,
                tf=tf, scale_f=5, base_exit_mode="StepBE_No48", policy="Base",
            )
            for pol in POLICIES:
                out_o = fse.simulate_fast_scalp_exit_causal(
                    fctx_by_sd[sd], j, tail_n - 1, sd, sl_eff, risk, cost_info, times_c,
                    policy=pol, base_exit_mode="StepBE_No48",
                )
                if pol == "Base":
                    if out_o["exit_idx"] != ref_base["exit_idx"] or abs(out_o["net_2t_r"] - ref_base["net_2t_r"]) > 1e-6:
                        base_parity_diffs += 1
                out_m = fse.simulate_fast_scalp_exit_causal(
                    fctx_mir_by_sd[-sd], j, tail_n - 1, -sd, sl_mir, risk, cost_info, times_c,
                    policy=pol, base_exit_mode="StepBE_No48",
                )
                mirror_checks += 1
                if (
                    out_o["exit_idx"] != out_m["exit_idx"]
                    or out_o["exit_reason"] != out_m["exit_reason"]
                    or abs(out_o["net_2t_r"] - out_m["net_2t_r"]) > 1e-5
                ):
                    mirror_diffs += 1

                if out_o["exit_reason"] != "end_horizon" and trunc_cuts < 12:
                    trunc_cuts += 1
                    cut = int(out_o["exit_idx"]) + 1
                    sub_ctx = fse.precompute_fast_exit_context(o0[:cut], h0[:cut], l0[:cut], c0[:cut], sd)
                    out_sub = fse.simulate_fast_scalp_exit_causal(
                        sub_ctx, j, cut - 1, sd, sl_eff, risk, cost_info, times_c[:cut],
                        policy=pol, base_exit_mode="StepBE_No48",
                    )
                    if out_sub["exit_idx"] != out_o["exit_idx"] or abs(out_sub["net_2t_r"] - out_o["net_2t_r"]) > 1e-9:
                        trunc_diffs += 1

    assert base_parity_diffs == 0, f"Base parity diffs={base_parity_diffs}"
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
        "v2_sha12": v2_sha12,
        "stex_sha12": stex_sha12,
        "fse_sha12": _sha12(FSE_PATH),
        "base_parity_diffs": int(base_parity_diffs),
        "truncation_cuts": int(trunc_cuts),
        "truncation_diffs": int(trunc_diffs),
        "mirror_checks": int(mirror_checks),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": True, "tests_ran": int(ut_ran), "elapsed_sec": round(time.time() - t_ut, 2)},
    }


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    empty_out = {"sym": sym, "tf": tf, "records": {tk: [] for _, tk, _ in TRACKS}}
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
    mm_ctx = r_ma5060.precompute_ma5060_context(o, h, l, c)
    ts_masks = r_tsoup.precompute_turtle_soup_masks(o, h, l, c)
    pro_river_by_sd = {sd: fse.compute_pro_river_mask(o, h, l, c, sd) for sd in (1, -1)}
    fctx_by_sd = {sd: fse.precompute_fast_exit_context(o, h, l, c, sd, ts_masks=ts_masks) for sd in (1, -1)}

    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    sc = eng2.scan_series_dual_track(ctx_v2, scale_key=SCALE_KEY, min_j=max(0, int(d0) - 60))
    records_out: Dict[str, List[Dict[str, Any]]] = {tk: [] for _, tk, _ in TRACKS}

    for tk_raw, tk_lbl, bm in TRACKS:
        evs = [e for e in sc[tk_raw] if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1]
        evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
        built: List[Dict[str, Any]] = []
        for e in evs:
            j = int(e["j"])
            sd = int(e["side"])
            t0_i, t_pk = int(e["t0"]), int(e["t_pk"])
            sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            if float(risk / tick) < U_GATE2_TICKS:
                continue
            pb_raw = float(np.min(l[t_pk : j + 1])) if sd == 1 else float(np.max(h[t_pk : j + 1]))
            m_info = r_ma5060.classify_ma5060_state(mm_ctx, t0_i, j, sd, pb_raw)
            is_pro_river = bool(pro_river_by_sd[sd][j])

            ex_map: Dict[str, Dict[str, Any]] = {}
            for pol in POLICIES:
                raw = fse.simulate_fast_scalp_exit_causal(
                    fctx_by_sd[sd], j, n - 1, sd, sl_eff, risk, cost_info, times_c,
                    policy=pol, base_exit_mode=bm,
                )
                ex_map[pol] = {
                    "exit_close_ts": int(raw["exit_close_ts"]),
                    "exit_reason": str(raw["exit_reason"]),
                    "net_2t_r": float(raw["net_2t_r"]),
                    "net_d57_r": float(raw["net_d57_r"]),
                }
            built.append({
                "sym": sym,
                "tf": tf,
                "entry_close_ts": int(times_c[j]),
                "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                "is_r4": bool(m_info["state"] == "R4_CounterCap"),
                "is_5_10_not_pro": bool((tf in ("5m", "10m")) and (not is_pro_river)),
                "exits": ex_map,
            })
        records_out[tk_lbl] = built
    return {"sym": sym, "tf": tf, "records": records_out}


def _eval_scope(all_recs: Sequence[Dict[str, Any]], scope_mask_fn) -> Dict[str, Any]:
    target = [r for r in all_recs if scope_mask_fn(r)]
    base_all_vals = [float(r["exits"]["Base"]["net_2t_r"]) for r in all_recs]

    def _mdd(vals: Sequence[float]) -> float:
        cum = pk = mdd = 0.0
        for x in vals:
            cum += x
            if cum > pk:
                pk = cum
            if pk - cum > mdd:
                mdd = pk - cum
        return mdd

    def _top5_sum(vals: Sequence[float]) -> float:
        pos = sorted([v for v in vals if v > 0.0], reverse=True)
        k = max(1, int(math.ceil(0.05 * len(vals)))) if vals else 0
        return sum(pos[:k])

    base_top5 = _top5_sum(base_all_vals)
    base_target_vals = [float(r["exits"]["Base"]["net_2t_r"]) for r in target]

    out: Dict[str, Any] = {}
    for pol in POLICIES:
        t_vals = [float(r["exits"][pol]["net_2t_r"]) for r in target]
        h1_diff = sum(
            float(r["exits"][pol]["net_2t_r"]) - float(r["exits"]["Base"]["net_2t_r"])
            for r in target if r["year_bucket"] == "H1_2025"
        )
        h2_diff = sum(
            float(r["exits"][pol]["net_2t_r"]) - float(r["exits"]["Base"]["net_2t_r"])
            for r in target if r["year_bucket"] == "H2_2026"
        )
        # Full-stream ordering by Base vs routed exit_close_ts
        stream_pairs = sorted(
            [
                (
                    int(r["exits"][pol if scope_mask_fn(r) else "Base"]["exit_close_ts"]),
                    int(r["entry_close_ts"]),
                    float(r["exits"][pol if scope_mask_fn(r) else "Base"]["net_2t_r"]),
                )
                for r in all_recs
            ],
            key=lambda x: (x[0], x[1]),
        )
        stream_vals = [x[2] for x in stream_pairs]
        t_wins = sum(1 for v in t_vals if v > 0.0)
        diff_vals = [float(r["exits"][pol]["net_2t_r"]) - float(r["exits"]["Base"]["net_2t_r"]) for r in target]
        drop1_diff = sum(diff_vals) - max(diff_vals) if diff_vals else 0.0
        out[pol] = {
            "n_target": int(len(target)),
            "target_wr_pct": round(100.0 * t_wins / max(len(target), 1), 1),
            "target_sum_2t_r": round(sum(t_vals), 2),
            "target_avg_2t_r": round(sum(t_vals) / max(len(target), 1), 4),
            "diff_vs_base_2t_r": round(sum(diff_vals), 2),
            "drop_best1_diff_2t_r": round(drop1_diff, 2),
            "h1_diff_2t_r": round(h1_diff, 2),
            "h2_diff_2t_r": round(h2_diff, 2),
            "stream_sum_2t_r": round(sum(stream_vals), 2),
            "stream_mdd_2t_r": round(_mdd(stream_vals), 2),
            "top5_kept_pct": round(100.0 * _top5_sum(stream_vals) / base_top5, 1) if base_top5 > 0.0 else 100.0,
        }

    # Add HalfSize benchmark on target scope
    half_vals = [0.5 * v for v in base_target_vals]
    half_diff = sum(half_vals) - sum(base_target_vals)
    h1_hdiff = sum(
        -0.5 * float(r["exits"]["Base"]["net_2t_r"]) for r in target if r["year_bucket"] == "H1_2025"
    )
    h2_hdiff = sum(
        -0.5 * float(r["exits"]["Base"]["net_2t_r"]) for r in target if r["year_bucket"] == "H2_2026"
    )
    stream_half = sorted(
        [
            (
                int(r["exits"]["Base"]["exit_close_ts"]),
                int(r["entry_close_ts"]),
                (0.5 if scope_mask_fn(r) else 1.0) * float(r["exits"]["Base"]["net_2t_r"]),
            )
            for r in all_recs
        ],
        key=lambda x: (x[0], x[1]),
    )
    s_half_vals = [x[2] for x in stream_half]
    out["HalfSize_Target"] = {
        "n_target": int(len(target)),
        "target_wr_pct": out["Base"]["target_wr_pct"],
        "target_sum_2t_r": round(sum(half_vals), 2),
        "target_avg_2t_r": round(sum(half_vals) / max(len(target), 1), 4),
        "diff_vs_base_2t_r": round(half_diff, 2),
        "drop_best1_diff_2t_r": round(half_diff, 2),
        "h1_diff_2t_r": round(h1_hdiff, 2),
        "h2_diff_2t_r": round(h2_hdiff, 2),
        "stream_sum_2t_r": round(sum(s_half_vals), 2),
        "stream_mdd_2t_r": round(_mdd(s_half_vals), 2),
        "top5_kept_pct": round(100.0 * _top5_sum(s_half_vals) / base_top5, 1) if base_top5 > 0.0 else 100.0,
    }
    return out


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines = [
        f"# Run {RUN_ID}：`5/10/20` 快进快出路由实验（`R4_CounterCap` & `5m/10m` 非顺大河）",
        "",
        f"- **口径**：国内 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，`Val_Look=0, MT4_Look=0`），冻结 `Run 196 V2`（`{p0['v2_sha12']}`）`Focus_5m_120m`。",
        f"- **P0 校验**：`base_parity_diffs={p0['base_parity_diffs']}`、`truncation_diffs={p0['truncation_diffs']}`（`{p0['truncation_cuts']}` 刀）、`mirror_diffs={p0['mirror_diffs']}`（`{p0['mirror_checks']}` 项）、`core_v1={p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
    ]

    for tk_lbl, scope_title, scope_key in (
        ("Track1_B4", "Scope A：`MA50/60 == R4_CounterCap`（Focus `5m~120m`）", "scope_a_r4"),
        ("Track1_B4", "Scope B：`5m & 10m` 且 非顺大河（not pro-river）", "scope_b_5_10_not_pro"),
        ("Track2_b5", "Scope A：`MA50/60 == R4_CounterCap`（Focus `5m~120m`）", "scope_a_r4"),
        ("Track2_b5", "Scope B：`5m & 10m` 且 非顺大河（not pro-river）", "scope_b_5_10_not_pro"),
    ):
        bm = "StepBE_No48" if tk_lbl == "Track1_B4" else "Wait3R_No48"
        lines.extend([
            "",
            f"## {tk_lbl}（基线 `{bm}`）· {scope_title}",
            "",
            "| 策略 | 目标笔数 | 目标胜率% | 目标桶 `2t R` | 较 `Base` 净增 (`去最优1`) | `H1 / H2` 净增 | 全流 `2t R` / `DD` | 肥尾保留 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ])
        tbl = res["results_by_track"][tk_lbl][scope_key]
        for pol in (*POLICIES, "HalfSize_Target"):
            s = tbl[pol]
            lines.append(
                f"| `{pol}` | {s['n_target']} | {s['target_wr_pct']} | {s['target_sum_2t_r']:+.2f} | "
                f"{s['diff_vs_base_2t_r']:+.2f} ({s['drop_best1_diff_2t_r']:+.2f}) | "
                f"{s['h1_diff_2t_r']:+.2f} / {s['h2_diff_2t_r']:+.2f} | "
                f"{s['stream_sum_2t_r']:+.2f} / {s['stream_mdd_2t_r']:.2f}R | {s['top5_kept_pct']}% |"
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    cost_table = r172.r147.r123.load_full_cost_table()
    p0 = run_p0_checks(cost_table)

    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in FOCUS_TFS]
    all_records: Dict[str, List[Dict[str, Any]]] = {tk: [] for _, tk, _ in TRACKS}
    with concurrent.futures.ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks):
            for _, tk, _ in TRACKS:
                all_records[tk].extend(res_w["records"][tk])

    results_by_track: Dict[str, Any] = {}
    for _, tk, _ in TRACKS:
        recs = all_records[tk]
        results_by_track[tk] = {
            "scope_a_r4": _eval_scope(recs, lambda r: r["is_r4"]),
            "scope_b_5_10_not_pro": _eval_scope(recs, lambda r: r["is_5_10_not_pro"]),
        }

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "scale_periods": [5, 10, 20, 50, 60],
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "results_by_track": results_by_track,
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
        "topic": "Decoupled Fast-Scalp / Tight-TP Exits on 5/10/20 R4_CounterCap and 5m/10m Not-Pro-River",
        "val_look_increment": 0,
        "mt4_look": 0,
        "formula_entry": "quant_lib/exits/fast_scalp_exit/v1.py::simulate_fast_scalp_exit_causal",
        "formula_sha12": p0["fse_sha12"],
        "positive_samples": [],
        "negative_samples": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num}")


if __name__ == "__main__":
    main()
