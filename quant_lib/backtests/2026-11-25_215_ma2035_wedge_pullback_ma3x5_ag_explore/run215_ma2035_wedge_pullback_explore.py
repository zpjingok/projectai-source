#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 215 (Explore · Stage-2 Standalone Baseline & Ablation · D-68 / D-70 / D-72 / D-75 / D-77):
  Evaluate `quant_lib/entries/ma2035_wedge_pullback/v1.py` ("MA35 arc -> MA20xMA35 ->
  first pullback into (MA20, MA35) wedge without breaking expansion -> MA3xMA5 turn"):
    - 3 Jaw Formulations: `W1_StrictExpand`, `W2_DualForwardJaw`, `W3_PinchOrCross`
    - 2 Single-Variable Ablations: `W2_NoArcGate` (remove MA35 arc), `W2_AllowRepeat` (remove 1st-wedge lock)
  - Scope: Domestic 15 main contracts x 9 standard TFs (`5m..2d`, per-TF & Focus/Macro/All_9TF)
    + separate `3m` diagnostic table (not mixed into `All_9TF`), `Design_2025_2026 ONLY`
    (`Val_Look=0, MT4_Look=0`), `U_Gate2 >= 8t`, unified pullback-extreme stop (`t_pk..j +- 1t`),
    paired with `StepBE_No48` & `Wait3R_No48`, dual costs (`D-57` & `2t`), 20-seed per-(sym,tf) RS,
    D-70 attribution, and overlap/incremental check vs locked `Run 196 V2`.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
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

RUN_ID = 215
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

from quant_lib.entries.ma2035_wedge_pullback import v1 as wedge_v1  # noqa: E402
from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.regimes.ma_primitives import arc as mp_arc, precompute_ma_primitives_context  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_TFS: Tuple[str, ...] = tuple(r189.FOCUS_TFS)
MACRO_TFS: Tuple[str, ...] = ("240m", "1d", "2d")
FOCUS_SET = set(FOCUS_TFS)
MACRO_SET = set(MACRO_TFS)
DIAG_TFS: Tuple[str, ...] = ALL_TFS + ("3m",)

UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = 20
PRIMARY_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")
VARIANTS: Tuple[str, ...] = wedge_v1.VARIANTS


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks() -> Dict[str, Any]:
    hashes = {
        "wedge_v1_sha12": _sha12(Path(wedge_v1.__file__)),
        "v2_sha12": _sha12(Path(eng2.__file__)),
        "arc_sha12": _sha12(Path(mp_arc.__file__)),
    }
    assert hashes["v2_sha12"] == "ab137549843c", f"Unexpected V2 sha12={hashes['v2_sha12']}"
    assert hashes["arc_sha12"] == "1f2417721a06", f"Unexpected arc sha12={hashes['arc_sha12']}"

    unit_results: Dict[str, Any] = {}
    for label, cmd in (
        ("core_v1", [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"]),
        ("ma2035_wedge_pullback", [sys.executable, "-m", "unittest", "quant_lib/entries/ma2035_wedge_pullback/test_v1.py"]),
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

    return {"p0_all_pass": True, **hashes, "unit_tests": unit_results}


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


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "records": {v: [] for v in VARIANTS},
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
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    min_j_scan = max(0, int(d0) - 90)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 20, 35))

    # Build locked Run 196 V2 union hit set (with U_Gate2 >= 8t) and V2 trade records for SharedK1 delta
    v2_points: set[Tuple[int, int]] = set()
    v2_records: Dict[str, List[Dict[str, Any]]] = {"V2_5_T1": [], "V2_10_T1": [], "V2_10_T2": []}
    for sk in ("5_10_20", "10_20_35"):
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_scan)
        for tk in ("track1_b4", "track2_b5"):
            for ev in sc[tk]:
                j_v = int(ev["j"])
                sd_v = int(ev["side"])
                tpk_v = int(ev["t_pk"])
                if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                    continue
                sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
                if float(rk_v / tick) < U_GATE2_TICKS:
                    continue
                v2_points.add((j_v, sd_v))
                vk = (
                    "V2_5_T1"
                    if (sk == "5_10_20" and tk == "track1_b4")
                    else ("V2_10_T1" if (sk == "10_20_35" and tk == "track1_b4") else ("V2_10_T2" if (sk == "10_20_35" and tk == "track2_b5") else None))
                )
                if vk is not None and tf != "3m":
                    ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
                    v2_records[vk].append(
                        {
                            "sym": sym,
                            "tf": tf,
                            "j": j_v,
                            "side": sd_v,
                            "risk": float(rk_v),
                            "entry_close_ts": int(times_c[j_v]),
                            "year_bucket": "H2_2026" if int(times_open[j_v]) >= SPLIT_2026_TS else "H1_2025",
                            "exits": {
                                ek: {
                                    "exit_close_ts": int(ex_v[ek]["exit_close_ts"]),
                                    "breakeven_close_ts": ex_v[ek]["breakeven_close_ts"],
                                    "gross_r": float(ex_v[ek]["gross_r"]),
                                    "net_d57_r": float(ex_v[ek]["net_d57_r"]),
                                    "net_2t_r": float(ex_v[ek]["net_2t_r"]),
                                }
                                for ek in PRIMARY_EXITS
                            },
                        }
                    )

    records: Dict[str, List[Dict[str, Any]]] = {}
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2

    for var in VARIANTS:
        recs: List[Dict[str, Any]] = []
        raw_hits = wedge_v1.scan_wedge_pullback(ctx_mp, variant=var, min_j=int(d0))
        for ev in raw_hits:
            j = int(ev["j"])
            sd = int(ev["side"])
            t_pk = int(ev["t_pk"])
            if not (d0 <= j < n - 1) or t_pk < 0 or t_pk > j:
                continue
            sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            if float(risk / tick) < U_GATE2_TICKS:
                continue
            exits_out = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk)
            is_near_v2 = any((j + dj, sd) in v2_points for dj in (-2, -1, 0, 1, 2))
            recs.append(
                {
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": sd,
                    "risk": float(risk),
                    "entry_close_ts": int(times_c[j]),
                    "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                    "macro_pos": _classify_macro_pos(ch, j, sd),
                    "near_v2": bool(is_near_v2),
                    "exits": {
                        ek: {
                            "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                            "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                            "gross_r": float(exits_out[ek]["gross_r"]),
                            "net_d57_r": float(exits_out[ek]["net_d57_r"]),
                            "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                        }
                        for ek in PRIMARY_EXITS
                    },
                }
            )
        records[var] = recs

        if len(recs) > 0 and valid_hi > valid_lo:
            risk_pool = [r["risk"] for r in recs]
            side_pool = [r["side"] for r in recs]
            n_u = len(recs)
            rs_agg[var] = {ek: [] for ek in PRIMARY_EXITS}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r215|{sym}|{tf}|{var}|{seed_i}".encode()).hexdigest()[:8], 16)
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
                    rs_agg[var][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "records": records,
        "v2_records": v2_records,
        "rs_agg": rs_agg,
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


def _enrich_metrics(
    kept: Sequence[Dict[str, Any]],
    ek: str,
    total_bars: int,
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    var: str,
    tfs: Sequence[str],
) -> Dict[str, Any]:
    base = r189._compute_metrics(kept, ek, total_bars)
    stat = r189._attach_rs(base, kept, rs_cell_map, var, tfs, ek)
    vals_2t = [float(r["exits"][ek]["net_2t_r"]) for r in kept]
    best1 = max(vals_2t) if vals_2t else 0.0
    stat["drop_best1_2t_r"] = round(float(stat["sum_2t_r"]) - max(0.0, best1), 2)
    stat["overlap_v2_n"] = sum(1 for r in kept if r["near_v2"])
    stat["overlap_v2_pct"] = round(100.0 * stat["overlap_v2_n"] / max(len(kept), 1), 1)
    non_v2 = [float(r["exits"][ek]["net_2t_r"]) for r in kept if not r["near_v2"]]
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


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# Run {RUN_ID}：`MA35 圆弧 → MA20×MA35 → 首次回踩夹角 → MA3×MA5` 第 2 阶独立基准与消融（`Design_2025_2026 ONLY`）",
        "",
        f"- **口径**：国内 `15` 主连 × `9` 标准周期（`5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损 `t_pk..j +- 1t`；另附 `3m` 独立诊断表（不混入 `All_9TF`）。",
        f"- **P0 校验**：`wedge_v1_sha12={p0['wedge_v1_sha12']}`、`v2_sha12={p0['v2_sha12']}`、`arc_sha12={p0['arc_sha12']}`、`core_v1={p0['unit_tests']['core_v1']['tests_ran']}/{p0['unit_tests']['core_v1']['tests_ran']}`、`ma2035_wedge_pullback={p0['unit_tests']['ma2035_wedge_pullback']['tests_ran']}/{p0['unit_tests']['ma2035_wedge_pullback']['tests_ran']}`。",
        f"- **事前标准裁定**：**`{v['status']}`**（{v['summary']}）。",
        "",
        "## 1. 5 变体全市场总表（`IndepTF K=1` & `SharedK1` · 20 种子随机对照 `RS`）",
    ]

    for scope_lbl in ("Focus_5m_120m", "Macro_240m_2d", "All_9TF"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### `{scope_lbl}` · `{ek}`",
                "",
                "| 变体 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `R/100b` | `H1 / H2 2t R` | `去最赢1` | `Δ vs RS` (`z` / `胜率seed`) | `V2重合` (`非V2 2t R`) | `ShK1 N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---|---:|---|---:|---|---|---|",
            ])
            for var in VARIANTS:
                ind = res["summary"][scope_lbl][ek][var]["ind"]
                sh = res["summary"][scope_lbl][ek][var]["shk1"]
                d_rs = "—" if ind["delta_2t"] is None else f"{ind['delta_2t']:+.4f} (`z={ind['z_2t']:+.2f}`, {ind['win_seeds_str']})"
                lines.append(
                    f"| `{var}` | {ind['n']} ({ind['wr_2t_pct']}%) | "
                    f"{ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
                    f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                    f"{ind['r_per_100bars']:+.4f} | "
                    f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | "
                    f"{ind['drop_best1_2t_r']:+.2f}R | {d_rs} | "
                    f"{ind['overlap_v2_n']} ({ind['overlap_v2_pct']}%, {ind['non_v2_sum_2t_r']:+.2f}R) | "
                    f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    lines.extend(["", "## 2. 逐周期独立表现分表（`W2_DualForwardJaw` & `W1_StrictExpand` · `IndepTF K=1`）"])
    for var in ("W2_DualForwardJaw", "W1_StrictExpand", "W3_PinchOrCross"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 逐周期：`{var}` × `{ek}`（含 `3m` 独立诊断）",
                "",
                "| 周期 | `N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `PF`) | `H1 / H2 2t R` | `Δ vs RS` (`z` / `seed`) | `V2重合` (`非V2 2t R`) |",
                "|---|---:|---:|---|---|---|---:|",
            ])
            for tf in DIAG_TFS:
                s = res["by_tf"][var][ek][tf]
                d_rs = "—" if s["delta_2t"] is None else f"{s['delta_2t']:+.4f} (`z={s['z_2t']:+.2f}`, {s['win_seeds_str']})"
                tf_lbl = f"`{tf}` (diag)" if tf == "3m" else f"`{tf}`"
                lines.append(
                    f"| {tf_lbl} | {s['n']} ({s['wr_2t_pct']}%) | {s['sum_d57_r']:+.2f}R | "
                    f"{s['sum_2t_r']:+.2f}R ({s['avg_2t_r']:+.4f} / {s['max_dd_2t_r']:.2f}R / {s['pf_2t']:.2f}) | "
                    f"{s['h1_sum_2t']:+.2f} / {s['h2_sum_2t']:+.2f} | {d_rs} | "
                    f"{s['overlap_v2_n']} ({s['non_v2_sum_2t_r']:+.2f}R) |"
                )

    lines.extend(["", "## 3. 逐品种独立表现分表（`W2_DualForwardJaw` · `All_9TF` & `Focus_5m_120m`）"])
    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 逐品种：`W2_DualForwardJaw` × `{scope_lbl}` × `{ek}`",
                "",
                "| 品种 | `N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD`) | `H1 / H2 2t R` | `Δ vs RS` (`seed`) |",
                "|---|---:|---:|---|---|---|",
            ])
            for sym in UNIVERSE_15:
                s = res["by_sym"][scope_lbl][ek][sym]
                d_rs = "—" if s["delta_2t"] is None else f"{s['delta_2t']:+.4f} ({s['win_seeds_str']})"
                lines.append(
                    f"| `{sym}` | {s['n']} ({s['wr_2t_pct']}%) | {s['sum_d57_r']:+.2f}R | "
                    f"{s['sum_2t_r']:+.2f}R ({s['avg_2t_r']:+.4f} / {s['max_dd_2t_r']:.2f}R) | "
                    f"{s['h1_sum_2t']:+.2f} / {s['h2_sum_2t']:+.2f} | {d_rs} |"
                )

    lines.extend(["", "## 4. `D-70` 盈利归因（单笔肥尾三段 + 入场宏观背景三段）"])
    for ek in PRIMARY_EXITS:
        lines.extend([
            "",
            f"### `D-70` 归因：`Focus_5m_120m` · `{ek}`",
            "",
            "| 变体 | `BigTrend >=3R` (`N / 净R`) | `Swing 0..3R` (`N / 净R`) | `Chop <0R` (`N / 净R`) | `WithMacroTrend` (`N / 净R / 均R`) | `SwingTransition` (`N / 净R / 均R`) | `CounterMacro` (`N / 净R / 均R`) |",
            "|---|---|---|---|---|---|---|",
        ])
        for var in VARIANTS:
            ind = res["summary"]["Focus_5m_120m"][ek][var]["ind"]
            d70 = ind["d70"]
            mp = res["macro_pos"]["Focus_5m_120m"][ek][var]
            lines.append(
                f"| `{var}` | {d70['BigTrend_ge3R']['n']} / {d70['BigTrend_ge3R']['sum_2t_r']:+.2f}R | "
                f"{d70['Swing_0to3R']['n']} / {d70['Swing_0to3R']['sum_2t_r']:+.2f}R | "
                f"{d70['Chop_lt0R']['n']} / {d70['Chop_lt0R']['sum_2t_r']:+.2f}R | "
                f"{mp['WithMacroTrend']['n']} / {mp['WithMacroTrend']['sum_2t_r']:+.2f}R / {mp['WithMacroTrend']['avg_2t_r']:+.4f} | "
                f"{mp['SwingTransition']['n']} / {mp['SwingTransition']['sum_2t_r']:+.2f}R / {mp['SwingTransition']['avg_2t_r']:+.4f} | "
                f"{mp['CounterMacro']['n']} / {mp['CounterMacro']['sum_2t_r']:+.2f}R / {mp['CounterMacro']['avg_2t_r']:+.4f} |"
            )

    lines.extend(["", "## 5. 并入 `Run 196 V2` 组合 `SharedK1` 纯增量对照"])
    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        base_v = res["v2_incremental"][scope_lbl]["_v2_base"]
        lines.extend([
            "",
            f"### `SharedK1` 增量：`{scope_lbl}`（基线 `V2_5_T1={base_v['t1_5_sh_2t_r']:+.2f}R / Eq15 {base_v['t1_5_sh_eq15']:+.2f}%`, `V2_10_Combo={base_v['combo_10_sh_2t_r']:+.2f}R / Eq15 {base_v['combo_10_sh_eq15']:+.2f}%`）",
            "",
            "| 变体 | 总信号 `N` | 与 `V2` 重合 `N (%)` | 纯新增 `Non-V2` (`N` / `StepBE 2t R` / `Wait3R 2t R`) | 并入 `V2_5_T1 StepBE` (`Δ 2t R` / `Δ Eq15%`) | 并入 `V2_10_Combo Wait3R` (`Δ 2t R` / `Δ Eq15%`) |",
            "|---|---:|---:|---|---|---|",
        ])
        for var in VARIANTS:
            x = res["v2_incremental"][scope_lbl][var]
            lines.append(
                f"| `{var}` | {x['total_n']} | {x['overlap_n']} ({x['overlap_pct']}%) | "
                f"{x['non_v2_n']} / {x['non_v2_stepbe_2t_r']:+.2f}R / {x['non_v2_wait3r_2t_r']:+.2f}R | "
                f"{x['delta_t1_5_2t_r']:+.2f}R / {x['delta_t1_5_eq15']:+.2f}% | "
                f"{x['delta_combo_10_2t_r']:+.2f}R / {x['delta_combo_10_eq15']:+.2f}% |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in DIAG_TFS]

    all_recs: Dict[str, List[Dict[str, Any]]] = {v: [] for v in VARIANTS}
    v2_all: Dict[str, List[Dict[str, Any]]] = {"V2_5_T1": [], "V2_10_T1": [], "V2_10_T2": []}
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_scope = {"Focus_5m_120m": 0, "Macro_240m_2d": 0, "All_9TF": 0, "3m": 0}
    bars_by_tf: Dict[str, int] = defaultdict(int)
    bars_by_sym_scope: Dict[str, Dict[str, int]] = {
        "Focus_5m_120m": defaultdict(int),
        "All_9TF": defaultdict(int),
    }

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.map(_process_sym_tf_worker, tasks):
            tf = str(w["tf"])
            sym = str(w["sym"])
            db = int(w["design_bars"])
            bars_by_tf[tf] += db
            if tf == "3m":
                bars_by_scope["3m"] += db
            else:
                bars_by_scope["All_9TF"] += db
                bars_by_sym_scope["All_9TF"][sym] += db
                if tf in FOCUS_SET:
                    bars_by_scope["Focus_5m_120m"] += db
                    bars_by_sym_scope["Focus_5m_120m"][sym] += db
                if tf in MACRO_SET:
                    bars_by_scope["Macro_240m_2d"] += db
            for v in VARIANTS:
                all_recs[v].extend(w["records"][v])
            for vk in v2_all:
                v2_all[vk].extend(w["v2_records"][vk])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]

    summary: Dict[str, Any] = {}
    macro_pos: Dict[str, Any] = {}
    v2_incremental: Dict[str, Any] = {}
    for scope_lbl, tfs in (
        ("Focus_5m_120m", FOCUS_TFS),
        ("Macro_240m_2d", MACRO_TFS),
        ("All_9TF", ALL_TFS),
    ):
        tf_set = set(tfs)
        tb = bars_by_scope[scope_lbl]
        summary[scope_lbl] = {}
        macro_pos[scope_lbl] = {}
        for ek in PRIMARY_EXITS:
            summary[scope_lbl][ek] = {}
            macro_pos[scope_lbl][ek] = {}
            for var in VARIANTS:
                sub = [r for r in all_recs[var] if r["tf"] in tf_set]
                ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
                ind_stat = _enrich_metrics(ind_kept, ek, tb, rs_cell_map, var, tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
                sh_stat = _enrich_metrics(sh_kept, ek, tb, rs_cell_map, var, tfs)
                summary[scope_lbl][ek][var] = {"ind": ind_stat, "shk1": sh_stat}
                macro_pos[scope_lbl][ek][var] = _macro_pos_breakdown(ind_kept, ek)

        if scope_lbl in ("Focus_5m_120m", "All_9TF"):
            v2_t1_5 = [r for r in v2_all["V2_5_T1"] if r["tf"] in tf_set]
            v2_c10 = _dedup_union_trades(
                [r for r in v2_all["V2_10_T1"] if r["tf"] in tf_set],
                [r for r in v2_all["V2_10_T2"] if r["tf"] in tf_set],
            )
            base_t1_5_sh = r189._compute_metrics(r189._k1_filter_shared_cross_tf(v2_t1_5, "StepBE_No48"), "StepBE_No48", tb)
            base_c10_sh = r189._compute_metrics(r189._k1_filter_shared_cross_tf(v2_c10, "Wait3R_No48"), "Wait3R_No48", tb)
            v2_incremental[scope_lbl] = {
                "_v2_base": {
                    "t1_5_sh_2t_r": base_t1_5_sh["sum_2t_r"],
                    "t1_5_sh_eq15": base_t1_5_sh["eq15_2t_pct"],
                    "combo_10_sh_2t_r": base_c10_sh["sum_2t_r"],
                    "combo_10_sh_eq15": base_c10_sh["eq15_2t_pct"],
                }
            }
            for var in VARIANTS:
                sub = [r for r in all_recs[var] if r["tf"] in tf_set]
                ov = sum(1 for r in sub if r["near_v2"])
                non_v2 = [r for r in sub if not r["near_v2"]]
                u_t1_5 = _dedup_union_trades(v2_t1_5, sub)
                u_c10 = _dedup_union_trades(v2_c10, sub)
                m_t1_5 = r189._compute_metrics(r189._k1_filter_shared_cross_tf(u_t1_5, "StepBE_No48"), "StepBE_No48", tb)
                m_c10 = r189._compute_metrics(r189._k1_filter_shared_cross_tf(u_c10, "Wait3R_No48"), "Wait3R_No48", tb)
                v2_incremental[scope_lbl][var] = {
                    "total_n": len(sub),
                    "overlap_n": ov,
                    "overlap_pct": round(100.0 * ov / max(len(sub), 1), 1),
                    "non_v2_n": len(non_v2),
                    "non_v2_stepbe_2t_r": round(sum(float(r["exits"]["StepBE_No48"]["net_2t_r"]) for r in non_v2), 2),
                    "non_v2_wait3r_2t_r": round(sum(float(r["exits"]["Wait3R_No48"]["net_2t_r"]) for r in non_v2), 2),
                    "delta_t1_5_2t_r": round(m_t1_5["sum_2t_r"] - base_t1_5_sh["sum_2t_r"], 2),
                    "delta_t1_5_eq15": round(m_t1_5["eq15_2t_pct"] - base_t1_5_sh["eq15_2t_pct"], 2),
                    "delta_combo_10_2t_r": round(m_c10["sum_2t_r"] - base_c10_sh["sum_2t_r"], 2),
                    "delta_combo_10_eq15": round(m_c10["eq15_2t_pct"] - base_c10_sh["eq15_2t_pct"], 2),
                }

    by_tf: Dict[str, Any] = {}
    for var in ("W2_DualForwardJaw", "W1_StrictExpand", "W3_PinchOrCross"):
        by_tf[var] = {}
        for ek in PRIMARY_EXITS:
            by_tf[var][ek] = {}
            for tf in DIAG_TFS:
                sub = [r for r in all_recs[var] if r["tf"] == tf]
                kept = r189._filter_indep_tf_union(sub, ek, (tf,))
                by_tf[var][ek][tf] = _enrich_metrics(kept, ek, bars_by_tf[tf], rs_cell_map, var, (tf,))

    by_sym: Dict[str, Any] = {}
    for scope_lbl, tfs in (("Focus_5m_120m", FOCUS_TFS), ("All_9TF", ALL_TFS)):
        tf_set = set(tfs)
        by_sym[scope_lbl] = {}
        for ek in PRIMARY_EXITS:
            by_sym[scope_lbl][ek] = {}
            for sym in UNIVERSE_15:
                sub = [r for r in all_recs["W2_DualForwardJaw"] if r["sym"] == sym and r["tf"] in tf_set]
                kept = r189._filter_indep_tf_union(sub, ek, tfs)
                rs_sym_map = {k: val for k, val in rs_cell_map.items() if k[0] == sym}
                by_sym[scope_lbl][ek][sym] = _enrich_metrics(
                    kept, ek, bars_by_sym_scope[scope_lbl][sym], rs_sym_map, "W2_DualForwardJaw", tfs
                )

    # Objective pre-registered verdict check on W1 / W2 / W3
    passed_vars: List[str] = []
    for var in ("W1_StrictExpand", "W2_DualForwardJaw", "W3_PinchOrCross"):
        ok_all = True
        for sc in ("Focus_5m_120m", "All_9TF"):
            for ek in PRIMARY_EXITS:
                st = summary[sc][ek][var]["ind"]
                if not (
                    st["sum_2t_r"] > 0.0
                    and st["h1_sum_2t"] > 0.0
                    and st["h2_sum_2t"] > 0.0
                    and (st["delta_2t"] is not None and st["delta_2t"] > 0.0)
                ):
                    ok_all = False
        if ok_all:
            passed_vars.append(var)

    w2_f_sb = summary["Focus_5m_120m"]["StepBE_No48"]["W2_DualForwardJaw"]["ind"]
    w2_a_w3 = summary["All_9TF"]["Wait3R_No48"]["W2_DualForwardJaw"]["ind"]
    verdict = {
        "status": "STAGE2_PASS" if passed_vars else "D77_CONDITIONAL_SUSPEND",
        "passed_variants": passed_vars,
        "summary": (
            f"passed={passed_vars}; W2 Focus StepBE={w2_f_sb['sum_2t_r']:+.2f}R "
            f"(H1={w2_f_sb['h1_sum_2t']:+.2f}/H2={w2_f_sb['h2_sum_2t']:+.2f}, ΔRS={w2_f_sb['delta_2t']}), "
            f"All9 Wait3R={w2_a_w3['sum_2t_r']:+.2f}R (ΔRS={w2_a_w3['delta_2t']})"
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
            "periods": [3, 5, 20, 35],
            "n_universe": 15,
            "n_std_tfs": 9,
            "u_gate2_ticks": int(U_GATE2_TICKS),
            "n_rs_seeds": N_RS_SEEDS,
            "eq_dd_pct": 15,
            "headers": [1, 2, 3, 4, 5, 100, 196],
        },
        "bars_by_scope": bars_by_scope,
        "verdict": verdict,
        "summary": summary,
        "by_tf": by_tf,
        "by_sym": by_sym,
        "macro_pos": macro_pos,
        "v2_incremental": v2_incremental,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    (RUN_DIR / "samples_manifest.json").write_text(
        json.dumps(
            {
                "run_id": RUN_ID,
                "topic": "MA35 Arc -> MA20xMA35 -> First Wedge Pullback -> MA3xMA5 Stage-2 Baseline & Ablation",
                "val_look_increment": 0,
                "mt4_look": 0,
                "formula_entries": [
                    "quant_lib/entries/ma2035_wedge_pullback/__init__.py",
                    "quant_lib/entries/ma2035_wedge_pullback/v1.py",
                    "quant_lib/entries/ma2035_wedge_pullback/FORMULA.md",
                    "quant_lib/entries/ma2035_wedge_pullback/samples_pool.json",
                    "quant_lib/strategies/ma2035_wedge_pullback_v1.py",
                ],
                "positive_samples": [
                    "STR-V2-0012/S-0664",
                    "STR-V2-0012/S-0665",
                    "STR-V2-0012/S-0666",
                    "STR-V2-0012/S-0667",
                    "STR-V2-0012/S-0669",
                    "STR-V2-0012/S-0673",
                    "STR-V2-0012/S-0686",
                    "STR-V2-0012/S-0715",
                    "STR-V2-0012/S-0731",
                    "STR-V2-0012/S-0735",
                    "STR-V2-0012/S-0741",
                    "STR-V2-0012/S-0742",
                    "STR-V2-0012/S-0744",
                ],
                "blocked_or_boundary_samples": [
                    "STR-V2-0012/S-0736",
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num} | {verdict['status']}")


if __name__ == "__main__":
    main()
