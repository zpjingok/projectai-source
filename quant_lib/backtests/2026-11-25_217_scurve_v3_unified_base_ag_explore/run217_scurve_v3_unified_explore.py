#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 217 (Explore · Route C Step 2 · Unified S-Curve v3 Full-Market PK vs Frozen Run 196 V2):
  Tests `quant_lib/entries/s_curve/v3_unified.py` (`V3a_CarrierLine`, `V3b_RoleAndBar`, `V3c_TriadMacro`)
  across 3 triads (`5_10_20`, `10_20_35`, `20_35_60`), macro routing ablations (`NoCM`, `MicroNoCM`),
  and frozen `Run 196 V2` (`V2_5_Union`, `V2_10_Union`, `V2_All_Union`) on domestic `15` contracts x `10` TFs
  (`3m` + `5m..2d`), `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`), `U_Gate2 >= 8t`,
  `StepBE_No48` & `Wait3R_No48`, dual costs (`D-57` & `2t`), and 20-seed per-(sym,tf) RS.

  Strictly read-only on `live_monitor/`, `Run 196`, `single_ma_scurve.py`, `Val_Pre2025`, and `MT4`.
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 217
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import single_ma_scurve, v2_dual_track_engine as eng2, v3_unified as eng3  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402

r189.TF_PRIORITY_SHARED["3m"] = 9

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_9TFS: Tuple[str, ...] = tuple(r189.ALL_TFS)
ALL_10TFS: Tuple[str, ...] = ("3m",) + ALL_9TFS
FOCUS_5_120: Tuple[str, ...] = tuple(r189.FOCUS_TFS)
FOCUS_3_120: Tuple[str, ...] = ("3m",) + FOCUS_5_120
MACRO_TFS: Tuple[str, ...] = ("240m", "1d", "2d")

SCOPES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("TF_3m", ("3m",)),
    ("Focus_5m_120m", FOCUS_5_120),
    ("Focus_3m_120m", FOCUS_3_120),
    ("Macro_240m_2d", MACRO_TFS),
    ("All_9TF", ALL_9TFS),
    ("All_10TF", ALL_10TFS),
)

UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = int(r189.N_RS_SEEDS)
PRIMARY_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")
EVENT_MATCH_TOL_BARS = 2

V3_SCALE_SHORT = {"5_10_20": "5", "10_20_35": "10", "20_35_60": "20"}
V3_VAR_SHORT = {"V3a_CarrierLine": "V3a", "V3b_RoleAndBar": "V3b", "V3c_TriadMacro": "V3c"}

V3_SINGLE_TRACKS: Tuple[str, ...] = (
    "V3a_5", "V3a_10", "V3a_20",
    "V3b_5", "V3b_10", "V3b_20",
    "V3c_5", "V3c_10", "V3c_20",
)

V3_UNION_TRACKS: Tuple[str, ...] = (
    "V3a_5_10_Union", "V3a_All3_Union",
    "V3b_5_10_Union", "V3b_All3_Union",
    "V3c_5_10_Union", "V3c_All3_Union",
)

V3_ROUTE_TRACKS: Tuple[str, ...] = (
    "V3b_All3_NoCM",
    "V3b_All3_MicroNoCM",
)

V2_BASE_TRACKS: Tuple[str, ...] = (
    "V2_5_Union",
    "V2_10_Union",
    "V2_All_Union",
)

ALL_MODELS: Tuple[str, ...] = V3_SINGLE_TRACKS + V3_UNION_TRACKS + V3_ROUTE_TRACKS + V2_BASE_TRACKS

RS_MODELS: Tuple[str, ...] = (
    "V3a_All3_Union",
    "V3b_All3_Union",
    "V3c_All3_Union",
    "V3b_All3_NoCM",
    "V3b_All3_MicroNoCM",
    "V3b_5_10_Union",
    "V2_All_Union",
)

CORE_COMPARE_MODELS: Tuple[str, ...] = (
    "V2_All_Union",
    "V2_5_Union",
    "V2_10_Union",
    "V3a_All3_Union",
    "V3b_All3_Union",
    "V3c_All3_Union",
    "V3b_5_10_Union",
    "V3b_All3_NoCM",
    "V3b_All3_MicroNoCM",
)

BY_TF_MODELS: Tuple[str, ...] = (
    "V2_All_Union",
    "V3b_All3_Union",
    "V3c_All3_Union",
    "V3b_All3_MicroNoCM",
    "V3b_All3_NoCM",
    "V3b_5_10_Union",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks() -> Dict[str, Any]:
    v2_sha = _sha12(Path(eng2.__file__))
    v3_sha = _sha12(Path(eng3.__file__))
    s1_sha = _sha12(Path(single_ma_scurve.__file__))
    assert v2_sha == "ab137549843c", f"Unexpected V2 sha12={v2_sha}"

    unit_results: Dict[str, Any] = {}
    for label, cmd in (
        ("core_v1", [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"]),
        ("v3_unified", [sys.executable, "-m", "unittest", "quant_lib/entries/s_curve/test_v3_unified.py"]),
    ):
        t_u = time.time()
        proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, check=False)
        ran = 0
        for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
            if ln.startswith("Ran ") and " test" in ln:
                try:
                    ran = int(ln.split()[1])
                except Exception:
                    pass
        assert proc.returncode == 0 and ran > 0, f"Unit test {label} failed:\n{proc.stderr}\n{proc.stdout}"
        unit_results[label] = {"ok": True, "tests_ran": int(ran), "elapsed_sec": round(time.time() - t_u, 2)}

    return {
        "p0_all_pass": True,
        "v2_sha12": v2_sha,
        "v3_unified_sha12": v3_sha,
        "single_ma_scurve_sha12": s1_sha,
        "unit_tests": unit_results,
    }


def _classify_macro_pos(ch: Dict[str, Any], j: int, sd: int) -> str:
    ma35 = ch["ma"][35][j]
    ma60 = ch["ma"][60][j]
    ma60_prev = ch["ma"][60][j - 1] if j > 0 else np.nan
    ma120 = ch["ma"][120][j]
    if np.isfinite(ma60) and np.isfinite(ma120) and np.isfinite(ma60_prev):
        if sd * (ma60 - ma120) > 0.0 and sd * (ma60 - ma60_prev) > 0.0:
            return "WithMacroTrend"
        if sd * (ma60 - ma60_prev) >= 0.0 or (np.isfinite(ma35) and sd * (ma35 - ma60) > 0.0):
            return "SwingTransition"
        return "CounterMacro"
    return "SwingTransition"


def _make_trade_record(
    sym: str,
    tf: str,
    j: int,
    sd: int,
    risk: float,
    times_open: np.ndarray,
    times_c: np.ndarray,
    ch: Dict[str, Any],
    ex: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    return {
        "sym": sym,
        "tf": tf,
        "j": int(j),
        "side": int(sd),
        "risk": float(risk),
        "entry_close_ts": int(times_c[j]),
        "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
        "macro_pos": _classify_macro_pos(ch, j, sd),
        "exits": {
            ek: {
                "exit_close_ts": int(ex[ek]["exit_close_ts"]),
                "breakeven_close_ts": ex[ek]["breakeven_close_ts"],
                "gross_r": float(ex[ek]["gross_r"]),
                "net_d57_r": float(ex[ek]["net_d57_r"]),
                "net_2t_r": float(ex[ek]["net_2t_r"]),
            }
            for ek in PRIMARY_EXITS
        },
    }


def _dedup_union_trades(*lists: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: set[Tuple[str, str, int, int]] = set()
    out: List[Dict[str, Any]] = []
    for lst in lists:
        for r in lst:
            key = (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"]))
            if key not in seen:
                seen.add(key)
                out.append(r)
    return out


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "records": {k: [] for k in ALL_MODELS},
        "rs_agg": {},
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
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    ch = r172.r147.r123.prepare_chart_arrays(bars)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    records: Dict[str, List[Dict[str, Any]]] = {}

    # 1. Frozen Run 196 V2 baselines (V2_5_Union, V2_10_Union, V2_All_Union)
    min_j_v2 = max(0, int(d0) - 90)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    v2_by_scale: Dict[str, List[Dict[str, Any]]] = {"5_10_20": [], "10_20_35": []}
    for sk in ("5_10_20", "10_20_35"):
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_v2)
        scale_lists: List[List[Dict[str, Any]]] = []
        for tk in ("track1_b4", "track2_b5"):
            lst_tk: List[Dict[str, Any]] = []
            for ev in sc[tk]:
                j_v = int(ev["j"])
                sd_v = int(ev["side"])
                tpk_v = int(ev["t_pk"])
                if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                    continue
                sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
                if float(rk_v / tick) < U_GATE2_TICKS:
                    continue
                ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
                lst_tk.append(_make_trade_record(sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v))
            scale_lists.append(lst_tk)
        v2_by_scale[sk] = _dedup_union_trades(*scale_lists)

    records["V2_5_Union"] = v2_by_scale["5_10_20"]
    records["V2_10_Union"] = v2_by_scale["10_20_35"]
    records["V2_All_Union"] = _dedup_union_trades(v2_by_scale["10_20_35"], v2_by_scale["5_10_20"])

    v2_points: set[Tuple[int, int]] = {(int(r["j"]), int(r["side"])) for r in records["V2_All_Union"]}

    # 2. V3 Unified Engine (precompute once for periods 5, 10, 20, 35, 60)
    min_j_v3 = max(0, int(d0) - 90)
    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
    for var in eng3.VARIANTS:
        v_short = V3_VAR_SHORT[var]
        for sk in ("5_10_20", "10_20_35", "20_35_60"):
            s_short = V3_SCALE_SHORT[sk]
            key = f"{v_short}_{s_short}"
            evs = eng3.scan_v3_unified(ctx_mp, sk, variant=var, min_j=min_j_v3)
            recs: List[Dict[str, Any]] = []
            for ev in evs:
                j_v = int(ev["j"])
                sd_v = int(ev["side"])
                tpk_v = int(ev["t_pk"])
                if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                    continue
                sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
                if float(rk_v / tick) < U_GATE2_TICKS:
                    continue
                ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
                rec = _make_trade_record(sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v)
                rec["near_v2"] = any((j_v + dj, sd_v) in v2_points for dj in range(-EVENT_MATCH_TOL_BARS, EVENT_MATCH_TOL_BARS + 1))
                recs.append(rec)
            records[key] = recs

        records[f"{v_short}_5_10_Union"] = _dedup_union_trades(records[f"{v_short}_10"], records[f"{v_short}_5"])
        records[f"{v_short}_All3_Union"] = _dedup_union_trades(records[f"{v_short}_10"], records[f"{v_short}_5"], records[f"{v_short}_20"])

    for r in records["V2_5_Union"]:
        r["near_v2"] = True
    for r in records["V2_10_Union"]:
        r["near_v2"] = True
    for r in records["V2_All_Union"]:
        r["near_v2"] = True

    records["V3b_All3_NoCM"] = [r for r in records["V3b_All3_Union"] if r["macro_pos"] != "CounterMacro"]
    records["V3b_All3_MicroNoCM"] = [
        r for r in records["V3b_All3_Union"] if not (r["tf"] in ("3m", "5m") and r["macro_pos"] == "CounterMacro")
    ]

    # 3. 20-seed per-(sym, tf) RS controls for core comparison models
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if valid_hi > valid_lo:
        for model in RS_MODELS:
            recs_m = records[model]
            if not recs_m:
                continue
            risk_pool = [r["risk"] for r in recs_m]
            side_pool = [r["side"] for r in recs_m]
            n_u = len(recs_m)
            rs_agg[model] = {ek: [] for ek in PRIMARY_EXITS}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r217|{sym}|{tf}|{model}|{seed_i}".encode()).hexdigest()[:8], 16)
                rng = np.random.default_rng(h_seed)
                js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                by_exit: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {ek: [] for ek in PRIMARY_EXITS}
                for k_i, jr in enumerate(js):
                    sr = side_pool[k_i]
                    rk = risk_pool[k_i]
                    sl_r = float(c[jr] - sr * rk)
                    ex_r = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, jr, sr, sl_r, rk)
                    tc_e = int(times_c[jr])
                    for ek in PRIMARY_EXITS:
                        ed = ex_r[ek]
                        by_exit[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                for ek in PRIMARY_EXITS:
                    kept_rs = r172._k1_filter_rs_seed_single_tf(by_exit[ek])
                    rs_agg[model][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "records": records,
        "rs_agg": rs_agg,
    }


def _enrich_metrics(
    kept: Sequence[Dict[str, Any]],
    ek: str,
    total_bars: int,
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    model: str,
    tfs: Sequence[str],
    attach_rs: bool = True,
) -> Dict[str, Any]:
    base = r189._compute_metrics(kept, ek, total_bars)
    stat = r189._attach_rs(base, kept, rs_cell_map, model, tfs, ek) if attach_rs else {
        **base, "rs_avg_2t": None, "rs_sd_2t": None, "delta_2t": None, "z_2t": None, "beat_rs_seeds": None, "win_seeds_str": "—",
    }
    vals_2t = [float(r["exits"][ek]["net_2t_r"]) for r in kept]
    best1 = max(vals_2t) if vals_2t else 0.0
    stat["drop_best1_2t_r"] = round(float(stat["sum_2t_r"]) - max(0.0, best1), 2)
    ov_n = sum(1 for r in kept if r.get("near_v2", False))
    non_v2 = [float(r["exits"][ek]["net_2t_r"]) for r in kept if not r.get("near_v2", False)]
    stat["overlap_v2_n"] = ov_n
    stat["overlap_v2_pct"] = round(100.0 * ov_n / max(len(kept), 1), 1)
    stat["non_v2_n"] = len(non_v2)
    stat["non_v2_sum_2t_r"] = round(sum(non_v2), 2)
    stat["non_v2_avg_2t_r"] = round(sum(non_v2) / max(len(non_v2), 1), 4)
    return stat


def _macro_pos_breakdown(kept: Sequence[Dict[str, Any]], ek: str) -> Dict[str, Any]:
    n = len(kept)
    out: Dict[str, Any] = {}
    for mp_key in ("WithMacroTrend", "SwingTransition", "CounterMacro"):
        sub = [float(r["exits"][ek]["net_2t_r"]) for r in kept if r["macro_pos"] == mp_key]
        out[mp_key] = {
            "n": len(sub),
            "share_pct": round(100.0 * len(sub) / max(n, 1), 1),
            "sum_2t_r": round(sum(sub), 2),
            "avg_2t_r": round(sum(sub) / max(len(sub), 1), 4),
            "wr_pct": round(100.0 * sum(1 for x in sub if x > 0.0) / max(len(sub), 1), 1),
        }
    return out


def _render_model_table(
    lines: List[str],
    models: Sequence[str],
    scope_res: Dict[str, Any],
    ek: str,
) -> None:
    lines.extend([
        "| 模型 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `去最赢1` | `Δ vs RS` (`z` / `seed`) | `V2重合` (`Non-V2 N / 2t R`) | `ShK1 N / 2t R / DD / Eq15%` |",
        "|---|---:|---|---|---|---|---|---|---|",
    ])
    for m in models:
        ind = scope_res[m][ek]["ind"]
        sh = scope_res[m][ek]["shk1"]
        d_rs = "—" if ind["delta_2t"] is None else f"{ind['delta_2t']:+.4f} (`z={ind['z_2t']:+.2f}`, {ind['win_seeds_str']})"
        lines.append(
            f"| `{m}` | {ind['n']} ({ind['wr_2t_pct']}%) | "
            f"{ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
            f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
            f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | "
            f"{ind['drop_best1_2t_r']:+.2f}R | {d_rs} | "
            f"{ind['overlap_v2_n']} ({ind['overlap_v2_pct']}%, {ind['non_v2_n']} / {ind['non_v2_sum_2t_r']:+.2f}R) | "
            f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
        )


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# Run {RUN_ID}：路线 C 第 2 步 · 极简统一 S 弯底座 V3 全市场 PK 冻结 `Run 196 V2`（含 `3m`）",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m` + `5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损，固定离场 `StepBE_No48` / `Wait3R_No48`。",
        f"- **P0 校验**：`v3_unified_sha12={p0['v3_unified_sha12']}`, `v2_sha12={p0['v2_sha12']}`, `single_ma_scurve_sha12={p0['single_ma_scurve_sha12']}`, `core_v1={p0['unit_tests']['core_v1']['tests_ran']}/{p0['unit_tests']['core_v1']['tests_ran']}`, `v3_unified={p0['unit_tests']['v3_unified']['tests_ran']}/{p0['unit_tests']['v3_unified']['tests_ran']}`（含 `S-0744` & `S-0746` 回归、`10` 截断/`K=1e9` 镜像/`3.7x` 缩放 `0` 差）。",
        f"- **核心裁定**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. 核心合并组 PK 冻结 `Run 196 V2`（含 `20` 种子 `RS` 对照）",
    ]

    for sc_lbl, _ in SCOPES:
        lines.extend(["", f"### 1.{sc_lbl}"])
        for ek in PRIMARY_EXITS:
            lines.extend(["", f"#### `{sc_lbl}` · `{ek}`", ""])
            _render_model_table(lines, CORE_COMPARE_MODELS, res["summary"][sc_lbl], ek)

    lines.extend(["", "## 2. 分尺度单轨明细（`5_10_20 / 10_20_35 / 20_35_60`）"])
    for sc_lbl in ("All_10TF", "Focus_5m_120m", "TF_3m"):
        for ek in PRIMARY_EXITS:
            lines.extend(["", f"### 单尺度：`{sc_lbl}` · `{ek}`", ""])
            _render_model_table(lines, V3_SINGLE_TRACKS, res["summary"][sc_lbl], ek)

    lines.extend(["", "## 3. `D-70` 肥尾归因 & 宏观背景拆账（`All_10TF` & `Focus_5m_120m` · `IndepTF`）"])
    for sc_lbl in ("All_10TF", "Focus_5m_120m", "TF_3m"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 归因与背景：`{sc_lbl}` · `{ek}`",
                "",
                "| 模型 | `BigTrend >=3R` (`N / 净R`) | `Swing 0..3R` (`N / 净R`) | `Chop <0R` (`N / 净R`) | `WithMacroTrend` (`N / 2t R / 均R`) | `SwingTransition` (`N / 2t R / 均R`) | `CounterMacro` (`N / 2t R / 均R`) |",
                "|---|---|---|---|---|---|---|",
            ])
            for m in CORE_COMPARE_MODELS:
                ind = res["summary"][sc_lbl][m][ek]["ind"]
                d70 = ind["d70"]
                mp = res["summary"][sc_lbl][m][ek]["macro_pos_ind"]
                lines.append(
                    f"| `{m}` | {d70['BigTrend_ge3R']['n']} / {d70['BigTrend_ge3R']['sum_2t_r']:+.2f}R | "
                    f"{d70['Swing_0to3R']['n']} / {d70['Swing_0to3R']['sum_2t_r']:+.2f}R | "
                    f"{d70['Chop_lt0R']['n']} / {d70['Chop_lt0R']['sum_2t_r']:+.2f}R | "
                    f"{mp['WithMacroTrend']['n']} / {mp['WithMacroTrend']['sum_2t_r']:+.2f}R / {mp['WithMacroTrend']['avg_2t_r']:+.4f} | "
                    f"{mp['SwingTransition']['n']} / {mp['SwingTransition']['sum_2t_r']:+.2f}R / {mp['SwingTransition']['avg_2t_r']:+.4f} | "
                    f"{mp['CounterMacro']['n']} / {mp['CounterMacro']['sum_2t_r']:+.2f}R / {mp['CounterMacro']['avg_2t_r']:+.4f} |"
                )

    lines.extend(["", "## 4. 10 周期逐周期明细（`3m` ~ `2d` · `IndepTF`）"])
    for m in BY_TF_MODELS:
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 逐周期：`{m}` × `{ek}`",
                "",
                "| 周期 | `N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `PF`) | `H1 / H2 2t R` | `Δ vs RS` (`z` / `seed`) | `V2重合` (`Non-V2 2t R`) |",
                "|---|---:|---:|---|---|---|---|---:|",
            ])
            for tf in ALL_10TFS:
                s = res["by_tf"][m][tf][ek]["ind"]
                d_rs = "—" if s["delta_2t"] is None else f"{s['delta_2t']:+.4f} (`z={s['z_2t']:+.2f}`, {s['win_seeds_str']})"
                lines.append(
                    f"| `{tf}` | {s['n']} ({s['wr_2t_pct']}%) | {s['sum_d57_r']:+.2f}R | "
                    f"{s['sum_2t_r']:+.2f}R ({s['avg_2t_r']:+.4f} / {s['max_dd_2t_r']:.2f}R / {s['pf_2t']:.2f}) | "
                    f"{s['h1_sum_2t']:+.2f} / {s['h2_sum_2t']:+.2f} | {d_rs} | "
                    f"{s['overlap_v2_n']} ({s['non_v2_sum_2t_r']:+.2f}R) |"
                )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_10TFS]

    all_recs: Dict[str, List[Dict[str, Any]]] = {m: [] for m in ALL_MODELS}
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.map(_process_sym_tf_worker, tasks):
            sym = str(w["sym"])
            tf = str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            for m in ALL_MODELS:
                all_recs[m].extend(w["records"][m])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]

    bars_by_scope = {sc_lbl: sum(bars_by_tf[tf] for tf in tfs) for sc_lbl, tfs in SCOPES}

    summary: Dict[str, Any] = {}
    for sc_lbl, tfs in SCOPES:
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        summary[sc_lbl] = {}
        for m in ALL_MODELS:
            sub = [r for r in all_recs[m] if r["tf"] in tf_set]
            attach = m in RS_MODELS
            summary[sc_lbl][m] = {}
            for ek in PRIMARY_EXITS:
                ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
                summary[sc_lbl][m][ek] = {
                    "ind": _enrich_metrics(ind_kept, ek, tb, rs_cell_map, m, tfs, attach_rs=attach),
                    "shk1": _enrich_metrics(sh_kept, ek, tb, rs_cell_map, m, tfs, attach_rs=False),
                    "macro_pos_ind": _macro_pos_breakdown(ind_kept, ek),
                }

    by_tf_res: Dict[str, Any] = {}
    for m in BY_TF_MODELS:
        by_tf_res[m] = {}
        attach = m in RS_MODELS
        for tf in ALL_10TFS:
            sub = [r for r in all_recs[m] if r["tf"] == tf]
            by_tf_res[m][tf] = {}
            for ek in PRIMARY_EXITS:
                ind_kept = r189._filter_indep_tf_union(sub, ek, (tf,))
                by_tf_res[m][tf][ek] = {
                    "ind": _enrich_metrics(ind_kept, ek, bars_by_tf[tf], rs_cell_map, m, (tf,), attach_rs=attach),
                }

    v2_a10_sb = summary["All_10TF"]["V2_All_Union"]["StepBE_No48"]["ind"]
    v2_a10_sh = summary["All_10TF"]["V2_All_Union"]["StepBE_No48"]["shk1"]
    v3b_a10_sb = summary["All_10TF"]["V3b_All3_Union"]["StepBE_No48"]["ind"]
    v3b_a10_sh = summary["All_10TF"]["V3b_All3_Union"]["StepBE_No48"]["shk1"]
    v3c_a10_sb = summary["All_10TF"]["V3c_All3_Union"]["StepBE_No48"]["ind"]
    v3c_a10_sh = summary["All_10TF"]["V3c_All3_Union"]["StepBE_No48"]["shk1"]
    v3b_nocm_sh = summary["All_10TF"]["V3b_All3_NoCM"]["StepBE_No48"]["shk1"]
    v3b_m_sh = summary["All_10TF"]["V3b_All3_MicroNoCM"]["StepBE_No48"]["shk1"]
    v3b_3m = by_tf_res["V3b_All3_Union"]["3m"]["StepBE_No48"]["ind"]
    v3c_3m = by_tf_res["V3c_All3_Union"]["3m"]["StepBE_No48"]["ind"]
    v2_3m = by_tf_res["V2_All_Union"]["3m"]["StepBE_No48"]["ind"]

    v3b_beats_v2_ind = v3b_a10_sb["sum_2t_r"] > v2_a10_sb["sum_2t_r"]
    v3b_beats_v2_sh = v3b_a10_sh["sum_2t_r"] > v2_a10_sh["sum_2t_r"]
    v3c_beats_v2_sh = v3c_a10_sh["sum_2t_r"] > v2_a10_sh["sum_2t_r"]
    if v3b_beats_v2_ind and v3b_beats_v2_sh:
        v_status = "V3_OUTPERFORMS_V2_ON_ALL10TF"
    elif v3c_beats_v2_sh or v3b_nocm_sh["sum_2t_r"] > v2_a10_sh["sum_2t_r"]:
        v_status = "V3_SHK1_SUPERIOR_NEED_FILTER"
    else:
        v_status = "V3_BASELINE_DIAGNOSTIC"

    verdict = {
        "status": v_status,
        "summary": (
            f"All_10TF StepBE: V2_All Ind={v2_a10_sb['n']}t/{v2_a10_sb['sum_2t_r']:+.2f}R (ShK1={v2_a10_sh['sum_2t_r']:+.2f}R), "
            f"V3b_All3 Ind={v3b_a10_sb['n']}t/{v3b_a10_sb['sum_2t_r']:+.2f}R (ΔRS={v3b_a10_sb['delta_2t']:+.4f}, z={v3b_a10_sb['z_2t']:+.2f}, ShK1={v3b_a10_sh['sum_2t_r']:+.2f}R), "
            f"V3c_All3 Ind={v3c_a10_sb['n']}t/{v3c_a10_sb['sum_2t_r']:+.2f}R (ΔRS={v3c_a10_sb['delta_2t']:+.4f}, ShK1={v3c_a10_sh['sum_2t_r']:+.2f}R), "
            f"V3b_NoCM ShK1={v3b_nocm_sh['sum_2t_r']:+.2f}R, V3b_MicroNoCM ShK1={v3b_m_sh['sum_2t_r']:+.2f}R; "
            f"3m单独: V2={v2_3m['sum_2t_r']:+.2f}R vs V3b={v3b_3m['sum_2t_r']:+.2f}R vs V3c={v3c_3m['sum_2t_r']:+.2f}R"
        ),
    }

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "report_constants": {
            "n_universe": 15,
            "n_tfs": 10,
            "n_9tfs": 9,
            "u_gate2_ticks": int(U_GATE2_TICKS),
            "n_rs_seeds": N_RS_SEEDS,
            "headers": [1, 2, 3, 4, 5, 10, 20, 35, 48, 57, 70, 196],
        },
        "bars_by_tf": dict(bars_by_tf),
        "bars_by_scope": bars_by_scope,
        "verdict": verdict,
        "summary": summary,
        "by_tf": by_tf_res,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num} | {v_status}")
    print(f"Summary: {verdict['summary']}")


if __name__ == "__main__":
    main()
