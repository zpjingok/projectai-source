#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 216 (Explore · Route C Step 1 · V1 DuckHead × V2 S-Curve Union/Complement Audit + 3m Inclusion):
  Domestic `15` main contracts x `10` timeframes (`3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d`)
  on `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`), `U_Gate2 >= 8t`, unified pullback-extreme stop,
  paired with `StepBE_No48` and `Wait3R_No48` (`D-57` & `2t` net R).

  Strictly read-only on `live_monitor/`, frozen `Run 196 V2`, `Val_Pre2025`, and `MT4`.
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
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 216
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
INC_STRAT_DIR = PROJECT_ROOT / "live_monitor/incubator/strategies"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, INC_STRAT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import cand_duckhead_e1_consensus_10_20_35 as e1_mod  # noqa: E402

from quant_lib.entries.s_curve import v1_core, v2_dual_track_engine as eng2  # noqa: E402

# Ensure larger-TF priority includes 3m below 5m in shared cross-TF simulation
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
PRIMARY_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")
EVENT_MATCH_TOL_BARS = 2

ATOMIC_TRACKS: Tuple[str, ...] = (
    "V2_5_T1",
    "V2_5_T2",
    "V2_10_T1",
    "V2_10_T2",
    "V1_F3_10",
    "V1_F4_Std_10",
    "V1_F4_Shl_10",
    "V1_E1_10",
    "V1_F3_5",
)

UNION_GROUPS: Tuple[str, ...] = (
    "V2_5_Union",
    "V2_10_Union",
    "V2_All_Union",
    "V1_10_Union",
    "V1_All_Union",
)

XRAY_BUCKETS: Tuple[str, ...] = (
    "B10_Consensus",
    "B10_V2_Only",
    "B10_V1_Only_E1",
    "B10_V1_Only_F4Std",
    "B10_V1_Only_F3",
    "B10_V1_Only_All",
    "B5_Consensus",
    "B5_V2_Only",
    "B5_V1_Only",
)

TIER_PORTFOLIOS: Tuple[str, ...] = (
    "V2_All_Union",
    "Tier_V2_Plus_E1_w10",
    "Tier_V2_Plus_E1_w05",
    "Tier_V2_Plus_F4Std_w10",
    "Tier_V2_Plus_F4Std_w05",
    "Tier_V2_Plus_F3_10_w10",
    "Tier_V2_Plus_F3_10_w05",
    "Tier_V2_Plus_V1All_w10",
    "Tier_V2_Plus_V1All_w05",
)

KEY_TF_TRACKS: Tuple[str, ...] = (
    "V2_All_Union",
    "V2_10_Union",
    "V2_5_Union",
    "V1_All_Union",
    "B10_V1_Only_E1",
    "B10_V1_Only_F4Std",
    "B10_V1_Only_F3",
    "B10_V1_Only_All",
    "B5_V1_Only",
    "Tier_V2_Plus_E1_w10",
    "Tier_V2_Plus_F4Std_w10",
    "Tier_V2_Plus_F3_10_w10",
    "Tier_V2_Plus_V1All_w10",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _scan_v1_tracks_on_bars(bars_seq: Sequence[Dict[str, Any]], sym: str, offset: int) -> Dict[str, List[Dict[str, Any]]]:
    triad_10 = v1_core.DuckHeadTriad(10, 20, 35)
    raw = {
        "V1_F3_10": v1_core.scan_f3_clean(bars_seq, sym, (10, 20, 35), require_no_old=True, min_stop_ticks=U_GATE2_TICKS),
        "V1_F4_Std_10": v1_core.scan_f4_v2(
            bars_seq, sym, triad_10, branch="standard",
            drop_mean_vs_s2=True, require_no_old=True, require_bent=True, require_nostril=True, min_stop_ticks=U_GATE2_TICKS,
        ),
        "V1_F4_Shl_10": v1_core.scan_f4_v2(
            bars_seq, sym, triad_10, branch="shallow",
            drop_mean_vs_s2=True, require_no_old=True, require_bent=True, require_nostril=True, min_stop_ticks=U_GATE2_TICKS,
        ),
        "V1_E1_10": e1_mod.detect_signals(sym, "5m", list(bars_seq), {"5m": list(bars_seq)}),
        "V1_F3_5": v1_core.scan_f3_clean(bars_seq, sym, (5, 10, 20), require_no_old=True, min_stop_ticks=U_GATE2_TICKS),
    }
    if offset != 0:
        for lst in raw.values():
            for ev in lst:
                ev["sig_idx"] = int(ev["sig_idx"]) + offset
    return raw


def run_p0_checks() -> Dict[str, Any]:
    v2_sha = _sha12(Path(eng2.__file__))
    v1_sha = _sha12(Path(v1_core.__file__))
    assert v2_sha == "ab137549843c", f"Unexpected V2 sha12={v2_sha}"

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and ran > 0, f"core_v1 tests failed:\n{proc.stderr}\n{proc.stdout}"

    # Causal warm-slice zero-diff check on KQ.i@CZCE.OI 30m for all 5 V1 tracks
    sym_chk, tf_chk = "KQ.i@CZCE.OI", "30m"
    bars_chk = r171.load_bars_strict(sym_chk, tf_chk, CUTOFF_TS)
    d0_chk = next(i for i, b in enumerate(bars_chk) if int(b["time"]) >= DESIGN_START_TS)
    off_chk = max(0, d0_chk - 250)
    full_v1 = _scan_v1_tracks_on_bars(bars_chk, sym_chk, 0)
    slice_v1 = _scan_v1_tracks_on_bars(bars_chk[off_chk:], sym_chk, off_chk)
    slice_diffs: Dict[str, int] = {}
    for k in full_v1:
        s_full = {(int(e["sig_idx"]), int(e["side"]), round(float(e["sl_price"]), 6)) for e in full_v1[k] if int(e["sig_idx"]) >= d0_chk}
        s_sub = {(int(e["sig_idx"]), int(e["side"]), round(float(e["sl_price"]), 6)) for e in slice_v1[k] if int(e["sig_idx"]) >= d0_chk}
        diff_n = len(s_full ^ s_sub)
        assert diff_n == 0, f"Slice diff on {k}: {diff_n}"
        slice_diffs[k] = diff_n

    return {
        "p0_all_pass": True,
        "v2_sha12": v2_sha,
        "v1_core_sha12": v1_sha,
        "core_v1_tests_ran": int(ran),
        "v1_slice_zero_diff_oi_30m": slice_diffs,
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


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "records": {k: [] for k in ATOMIC_TRACKS},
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

    records: Dict[str, List[Dict[str, Any]]] = {k: [] for k in ATOMIC_TRACKS}

    # 1. V2 Dual-Track Engine (4 atomic tracks)
    min_j_v2 = max(0, int(d0) - 90)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    for sk, t_prefix in (("5_10_20", "V2_5"), ("10_20_35", "V2_10")):
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_v2)
        for tk, suffix in (("track1_b4", "T1"), ("track2_b5", "T2")):
            key = f"{t_prefix}_{suffix}"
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
                records[key].append(_make_trade_record(sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v))

    # 2. V1 DuckHead (5 atomic tracks on causal warm slice)
    off_v1 = max(0, int(d0) - 250)
    v1_raw = _scan_v1_tracks_on_bars(bars[off_v1:], sym, off_v1)
    for key, evs in v1_raw.items():
        for ev in evs:
            j_v = int(ev["sig_idx"])
            sd_v = int(ev["side"])
            if not (d0 <= j_v < n - 1):
                continue
            entry_p = float(ev["entry_p"])
            sl_v = float(ev["sl_price"])
            rk_v = abs(entry_p - sl_v)
            if not (rk_v > 0.0) or (rk_v / tick) < (U_GATE2_TICKS - 1e-9):
                continue
            ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
            records[key].append(_make_trade_record(sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "records": records,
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


def _build_side_idx_map(trades: Sequence[Dict[str, Any]]) -> Dict[Tuple[str, str, int], set[int]]:
    mp: Dict[Tuple[str, str, int], set[int]] = defaultdict(set)
    for r in trades:
        mp[(str(r["sym"]), str(r["tf"]), int(r["side"]))].add(int(r["j"]))
    return mp


def _has_near_match(idx_map: Dict[Tuple[str, str, int], set[int]], r: Dict[str, Any], tol: int = EVENT_MATCH_TOL_BARS) -> bool:
    js = idx_map.get((str(r["sym"]), str(r["tf"]), int(r["side"])))
    if not js:
        return False
    j0 = int(r["j"])
    return any((j0 + dj) in js for dj in range(-tol, tol + 1))


def _split_match(
    primary: Sequence[Dict[str, Any]],
    reference: Sequence[Dict[str, Any]],
    tol: int = EVENT_MATCH_TOL_BARS,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    ref_map = _build_side_idx_map(reference)
    matched: List[Dict[str, Any]] = []
    only: List[Dict[str, Any]] = []
    for r in primary:
        if _has_near_match(ref_map, r, tol=tol):
            matched.append(r)
        else:
            only.append(r)
    return matched, only


def _scale_trades(trades: Sequence[Dict[str, Any]], weight: float) -> List[Dict[str, Any]]:
    if abs(weight - 1.0) < 1e-12:
        return list(trades)
    out: List[Dict[str, Any]] = []
    for r in trades:
        r2 = dict(r)
        r2["exits"] = {
            ek: {
                "exit_close_ts": int(ev["exit_close_ts"]),
                "breakeven_close_ts": ev["breakeven_close_ts"],
                "gross_r": float(ev["gross_r"]) * weight,
                "net_d57_r": float(ev["net_d57_r"]) * weight,
                "net_2t_r": float(ev["net_2t_r"]) * weight,
            }
            for ek, ev in r["exits"].items()
        }
        out.append(r2)
    return out


def _calc_stats(kept: Sequence[Dict[str, Any]], ek: str, total_bars: int) -> Dict[str, Any]:
    st = r189._compute_metrics(kept, ek, total_bars)
    vals_2t = [float(r["exits"][ek]["net_2t_r"]) for r in kept]
    best1 = max(vals_2t) if vals_2t else 0.0
    st["drop_best1_2t_r"] = round(float(st["sum_2t_r"]) - max(0.0, best1), 2)
    return st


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


def _eval_group(
    trades: Sequence[Dict[str, Any]],
    tfs: Sequence[str],
    total_bars: int,
) -> Dict[str, Any]:
    tf_set = set(tfs)
    sub = [r for r in trades if r["tf"] in tf_set]
    out: Dict[str, Any] = {}
    for ek in PRIMARY_EXITS:
        ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
        sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
        out[ek] = {
            "ind": _calc_stats(ind_kept, ek, total_bars),
            "shk1": _calc_stats(sh_kept, ek, total_bars),
            "macro_pos_ind": _macro_pos_breakdown(ind_kept, ek),
        }
    return out


def _render_table_rows(
    lines: List[str],
    names: Sequence[str],
    group_map: Dict[str, Any],
    ek: str,
    base_ind_r: float | None = None,
    base_sh_r: float | None = None,
) -> None:
    if base_ind_r is not None:
        lines.extend([
            "| 组合 / 策略 | `Ind N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `ΔInd vs V2` | `H1 / H2 2t R` | `去最赢1` | `ShK1 N / 2t R / DD / Eq15%` (`ΔShK1`) |",
            "|---|---:|---:|---|---:|---|---:|---|",
        ])
    else:
        lines.extend([
            "| 轨道 / 桶 | `Ind N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `去最赢1` | `ShK1 N / 2t R / DD / Eq15%` |",
            "|---|---:|---:|---|---|---:|---|",
        ])
    for name in names:
        ind = group_map[name][ek]["ind"]
        sh = group_map[name][ek]["shk1"]
        if base_ind_r is not None and base_sh_r is not None:
            d_ind = float(group_map[name][ek]["delta_ind_vs_v2"])
            d_sh = float(group_map[name][ek]["delta_shk1_vs_v2"])
            lines.append(
                f"| `{name}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R | "
                f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                f"{d_ind:+.2f}R | {ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | "
                f"{ind['drop_best1_2t_r']:+.2f}R | "
                f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% ({d_sh:+.2f}R) |"
            )
        else:
            lines.append(
                f"| `{name}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R | "
                f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | "
                f"{ind['drop_best1_2t_r']:+.2f}R | "
                f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
            )


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# Run {RUN_ID}：V1 老鸭头 × V2 S 弯全量交集 / 补集 X 光审计与分层整合实测（含 `3m`）",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m` + `5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损，固定离场 `StepBE_No48` / `Wait3R_No48`；同事件匹配口径为同 `(品种, 周期, 方向)` `|Δj| <= {EVENT_MATCH_TOL_BARS}` 棒。",
        f"- **P0 校验**：`v2_sha12={p0['v2_sha12']}`, `v1_core_sha12={p0['v1_core_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `KQ.i@CZCE.OI 30m` 全 `5` 轨 V1 切片零差 `True`。",
        f"- **核心裁定**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. X 光分桶：V2 ∩ V1 共识 vs V2 独有 vs V1 补漏桶",
    ]

    for sc_lbl in ("All_10TF", "Focus_5m_120m", "TF_3m"):
        lines.extend(["", f"### 1.{sc_lbl}"])
        for ek in PRIMARY_EXITS:
            lines.extend(["", f"#### `{sc_lbl}` · `{ek}`", ""])
            _render_table_rows(lines, XRAY_BUCKETS, res["xray"][sc_lbl], ek)

    lines.extend(["", "## 2. 9 条原子轨与 5 组并集对照"])
    for sc_lbl in ("All_10TF", "Focus_5m_120m", "TF_3m"):
        for ek in PRIMARY_EXITS:
            lines.extend(["", f"### `{sc_lbl}` · `{ek}`（原子轨 & 并集）", ""])
            _render_table_rows(lines, ATOMIC_TRACKS + UNION_GROUPS, res["atomic_and_union"][sc_lbl], ek)

    lines.extend(["", "## 3. 分层整合组合：`V2_All_Union` + 非重叠 V1 补漏（`1.0x` vs `0.5x`）"])
    for sc_lbl, _tfs in SCOPES:
        for ek in PRIMARY_EXITS:
            b_ind = res["tiered"][sc_lbl]["V2_All_Union"][ek]["ind"]["sum_2t_r"]
            b_sh = res["tiered"][sc_lbl]["V2_All_Union"][ek]["shk1"]["sum_2t_r"]
            lines.extend(["", f"### `{sc_lbl}` · `{ek}`（基线 `V2_All_Union` Ind=`{b_ind:+.2f}R` / ShK1=`{b_sh:+.2f}R`）", ""])
            _render_table_rows(lines, TIER_PORTFOLIOS, res["tiered"][sc_lbl], ek, base_ind_r=b_ind, base_sh_r=b_sh)

    lines.extend(["", "## 4. 补漏桶宏观背景拆账（`WithMacroTrend / SwingTransition / CounterMacro` · `IndepTF`）"])
    for sc_lbl in ("All_10TF", "Focus_5m_120m", "TF_3m"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 宏观拆账：`{sc_lbl}` · `{ek}`",
                "",
                "| 组别 | `WithMacroTrend` (`N / 2t R / 均R / WR%`) | `SwingTransition` (`N / 2t R / 均R / WR%`) | `CounterMacro` (`N / 2t R / 均R / WR%`) |",
                "|---|---|---|---|",
            ])
            src_keys = ("V2_All_Union",) + ("B10_V1_Only_E1", "B10_V1_Only_F4Std", "B10_V1_Only_F3", "B10_V1_Only_All", "B5_V1_Only")
            for k in src_keys:
                src = res["tiered"][sc_lbl][k] if k == "V2_All_Union" else res["xray"][sc_lbl][k]
                mp = src[ek]["macro_pos_ind"]
                lines.append(
                    f"| `{k}` | "
                    f"{mp['WithMacroTrend']['n']} / {mp['WithMacroTrend']['sum_2t_r']:+.2f}R / {mp['WithMacroTrend']['avg_2t_r']:+.4f} / {mp['WithMacroTrend']['wr_pct']}% | "
                    f"{mp['SwingTransition']['n']} / {mp['SwingTransition']['sum_2t_r']:+.2f}R / {mp['SwingTransition']['avg_2t_r']:+.4f} / {mp['SwingTransition']['wr_pct']}% | "
                    f"{mp['CounterMacro']['n']} / {mp['CounterMacro']['sum_2t_r']:+.2f}R / {mp['CounterMacro']['avg_2t_r']:+.4f} / {mp['CounterMacro']['wr_pct']}% |"
                )

    lines.extend(["", "## 5. 10 周期逐周期明细（`3m` ~ `2d` · `IndepTF`）"])
    for k in ("V2_All_Union", "V1_All_Union", "B10_V1_Only_E1", "B10_V1_Only_F4Std", "B10_V1_Only_All", "B5_V1_Only", "Tier_V2_Plus_E1_w10", "Tier_V2_Plus_F4Std_w10", "Tier_V2_Plus_V1All_w10"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 逐周期：`{k}` × `{ek}`",
                "",
                "| 周期 | `N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `PF`) | `H1 / H2 2t R` |",
                "|---|---:|---:|---|---|",
            ])
            for tf in ALL_10TFS:
                st = res["by_tf"][k][tf][ek]["ind"]
                lines.append(
                    f"| `{tf}` | {st['n']} ({st['wr_2t_pct']}%) | {st['sum_d57_r']:+.2f}R | "
                    f"{st['sum_2t_r']:+.2f}R ({st['avg_2t_r']:+.4f} / {st['max_dd_2t_r']:.2f}R / {st['pf_2t']:.2f}) | "
                    f"{st['h1_sum_2t']:+.2f} / {st['h2_sum_2t']:+.2f} |"
                )

    lines.extend(["", "## 6. 补漏桶 `D-70` 肥尾归因（`All_10TF` · `IndepTF`）"])
    for ek in PRIMARY_EXITS:
        lines.extend([
            "",
            f"### `D-70`：`All_10TF` · `{ek}`",
            "",
            "| 组别 | `BigTrend >=3R` (`N / 净R`) | `Swing 0..3R` (`N / 净R`) | `Chop <0R` (`N / 净R`) |",
            "|---|---|---|---|",
        ])
        for k in ("V2_All_Union", "B10_Consensus", "B10_V2_Only", "B10_V1_Only_E1", "B10_V1_Only_F4Std", "B10_V1_Only_F3", "B10_V1_Only_All", "B5_V1_Only"):
            src = res["tiered"]["All_10TF"][k] if k == "V2_All_Union" else res["xray"]["All_10TF"][k]
            d70 = src[ek]["ind"]["d70"]
            lines.append(
                f"| `{k}` | {d70['BigTrend_ge3R']['n']} / {d70['BigTrend_ge3R']['sum_2t_r']:+.2f}R | "
                f"{d70['Swing_0to3R']['n']} / {d70['Swing_0to3R']['sum_2t_r']:+.2f}R | "
                f"{d70['Chop_lt0R']['n']} / {d70['Chop_lt0R']['sum_2t_r']:+.2f}R |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_10TFS]

    atomic_recs: Dict[str, List[Dict[str, Any]]] = {k: [] for k in ATOMIC_TRACKS}
    bars_by_tf: Dict[str, int] = defaultdict(int)

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.map(_process_sym_tf_worker, tasks):
            bars_by_tf[str(w["tf"])] += int(w["design_bars"])
            for k in ATOMIC_TRACKS:
                atomic_recs[k].extend(w["records"][k])

    bars_by_scope = {sc_lbl: sum(bars_by_tf[tf] for tf in tfs) for sc_lbl, tfs in SCOPES}

    # Unions (V2 prioritized first)
    v2_5_union = _dedup_union_trades(atomic_recs["V2_5_T1"], atomic_recs["V2_5_T2"])
    v2_10_union = _dedup_union_trades(atomic_recs["V2_10_T1"], atomic_recs["V2_10_T2"])
    v2_all_union = _dedup_union_trades(v2_10_union, v2_5_union)
    v1_10_union = _dedup_union_trades(atomic_recs["V1_F4_Std_10"], atomic_recs["V1_F3_10"], atomic_recs["V1_F4_Shl_10"])
    v1_all_union = _dedup_union_trades(v1_10_union, atomic_recs["V1_F3_5"])

    union_map: Dict[str, List[Dict[str, Any]]] = {
        "V2_5_Union": v2_5_union,
        "V2_10_Union": v2_10_union,
        "V2_All_Union": v2_all_union,
        "V1_10_Union": v1_10_union,
        "V1_All_Union": v1_all_union,
    }

    # X-ray intersection / complement buckets
    b10_cons, b10_v2_only = _split_match(v2_10_union, v1_10_union)
    _, b10_v1_e1_only = _split_match(atomic_recs["V1_E1_10"], v2_10_union)
    _, b10_v1_f4s_only = _split_match(atomic_recs["V1_F4_Std_10"], v2_10_union)
    _, b10_v1_f3_only = _split_match(atomic_recs["V1_F3_10"], v2_10_union)
    _, b10_v1_all_only = _split_match(v1_10_union, v2_10_union)

    b5_cons, b5_v2_only = _split_match(v2_5_union, atomic_recs["V1_F3_5"])
    _, b5_v1_only = _split_match(atomic_recs["V1_F3_5"], v2_5_union)

    xray_map: Dict[str, List[Dict[str, Any]]] = {
        "B10_Consensus": b10_cons,
        "B10_V2_Only": b10_v2_only,
        "B10_V1_Only_E1": b10_v1_e1_only,
        "B10_V1_Only_F4Std": b10_v1_f4s_only,
        "B10_V1_Only_F3": b10_v1_f3_only,
        "B10_V1_Only_All": b10_v1_all_only,
        "B5_Consensus": b5_cons,
        "B5_V2_Only": b5_v2_only,
        "B5_V1_Only": b5_v1_only,
    }

    # Tiered portfolios against V2_All_Union (non-overlapping against V2_All_Union +-2 bars)
    _, nov_e1 = _split_match(atomic_recs["V1_E1_10"], v2_all_union)
    _, nov_f4s = _split_match(atomic_recs["V1_F4_Std_10"], v2_all_union)
    _, nov_f3_10 = _split_match(atomic_recs["V1_F3_10"], v2_all_union)
    _, nov_v1_all = _split_match(v1_all_union, v2_all_union)

    tiered_map: Dict[str, List[Dict[str, Any]]] = {
        "V2_All_Union": v2_all_union,
        "Tier_V2_Plus_E1_w10": _dedup_union_trades(v2_all_union, _scale_trades(nov_e1, 1.0)),
        "Tier_V2_Plus_E1_w05": _dedup_union_trades(v2_all_union, _scale_trades(nov_e1, 0.5)),
        "Tier_V2_Plus_F4Std_w10": _dedup_union_trades(v2_all_union, _scale_trades(nov_f4s, 1.0)),
        "Tier_V2_Plus_F4Std_w05": _dedup_union_trades(v2_all_union, _scale_trades(nov_f4s, 0.5)),
        "Tier_V2_Plus_F3_10_w10": _dedup_union_trades(v2_all_union, _scale_trades(nov_f3_10, 1.0)),
        "Tier_V2_Plus_F3_10_w05": _dedup_union_trades(v2_all_union, _scale_trades(nov_f3_10, 0.5)),
        "Tier_V2_Plus_V1All_w10": _dedup_union_trades(v2_all_union, _scale_trades(nov_v1_all, 1.0)),
        "Tier_V2_Plus_V1All_w05": _dedup_union_trades(v2_all_union, _scale_trades(nov_v1_all, 0.5)),
    }

    atomic_and_union_res: Dict[str, Any] = {}
    xray_res: Dict[str, Any] = {}
    tiered_res: Dict[str, Any] = {}
    for sc_lbl, tfs in SCOPES:
        tb = bars_by_scope[sc_lbl]
        atomic_and_union_res[sc_lbl] = {
            k: _eval_group(atomic_recs[k] if k in atomic_recs else union_map[k], tfs, tb)
            for k in (ATOMIC_TRACKS + UNION_GROUPS)
        }
        xray_res[sc_lbl] = {k: _eval_group(xray_map[k], tfs, tb) for k in XRAY_BUCKETS}
        tiered_res[sc_lbl] = {k: _eval_group(tiered_map[k], tfs, tb) for k in TIER_PORTFOLIOS}
        for ek in PRIMARY_EXITS:
            b_ind = float(tiered_res[sc_lbl]["V2_All_Union"][ek]["ind"]["sum_2t_r"])
            b_sh = float(tiered_res[sc_lbl]["V2_All_Union"][ek]["shk1"]["sum_2t_r"])
            for k in TIER_PORTFOLIOS:
                tiered_res[sc_lbl][k][ek]["delta_ind_vs_v2"] = round(
                    float(tiered_res[sc_lbl][k][ek]["ind"]["sum_2t_r"]) - b_ind, 2
                )
                tiered_res[sc_lbl][k][ek]["delta_shk1_vs_v2"] = round(
                    float(tiered_res[sc_lbl][k][ek]["shk1"]["sum_2t_r"]) - b_sh, 2
                )

    all_named: Dict[str, List[Dict[str, Any]]] = {**atomic_recs, **union_map, **xray_map, **tiered_map}
    by_tf_res: Dict[str, Any] = {
        k: {tf: _eval_group(all_named[k], (tf,), bars_by_tf[tf]) for tf in ALL_10TFS}
        for k in KEY_TF_TRACKS
    }

    # Build objective verdict summary
    v2_a10_sb = tiered_res["All_10TF"]["V2_All_Union"]["StepBE_No48"]["ind"]
    v2_a10_sh = tiered_res["All_10TF"]["V2_All_Union"]["StepBE_No48"]["shk1"]
    e1_only = xray_res["All_10TF"]["B10_V1_Only_E1"]["StepBE_No48"]["ind"]
    f4_only = xray_res["All_10TF"]["B10_V1_Only_F4Std"]["StepBE_No48"]["ind"]
    f3_only = xray_res["All_10TF"]["B10_V1_Only_F3"]["StepBE_No48"]["ind"]
    v1all_only = xray_res["All_10TF"]["B10_V1_Only_All"]["StepBE_No48"]["ind"]
    t_e1_sh = tiered_res["All_10TF"]["Tier_V2_Plus_E1_w10"]["StepBE_No48"]["shk1"]
    t_f4_sh = tiered_res["All_10TF"]["Tier_V2_Plus_F4Std_w10"]["StepBE_No48"]["shk1"]
    t_v1_sh = tiered_res["All_10TF"]["Tier_V2_Plus_V1All_w10"]["StepBE_No48"]["shk1"]
    v2_3m = by_tf_res["V2_All_Union"]["3m"]["StepBE_No48"]["ind"]
    v1_3m = by_tf_res["V1_All_Union"]["3m"]["StepBE_No48"]["ind"]

    verdict_status = (
        "TIER_E1_ADDITIVE"
        if (e1_only["sum_2t_r"] > 0 and t_e1_sh["sum_2t_r"] > v2_a10_sh["sum_2t_r"])
        else "XRAY_COMPLETE"
    )
    verdict = {
        "status": verdict_status,
        "summary": (
            f"All_10TF StepBE: V2_All Ind={v2_a10_sb['n']}t/{v2_a10_sb['sum_2t_r']:+.2f}R, ShK1={v2_a10_sh['sum_2t_r']:+.2f}R (Eq15 {v2_a10_sh['eq15_2t_pct']:+.2f}%); "
            f"补漏桶 B10_V1_Only_E1={e1_only['n']}t/{e1_only['sum_2t_r']:+.2f}R ({e1_only['avg_2t_r']:+.4f}), "
            f"F4Std={f4_only['n']}t/{f4_only['sum_2t_r']:+.2f}R ({f4_only['avg_2t_r']:+.4f}), "
            f"F3={f3_only['n']}t/{f3_only['sum_2t_r']:+.2f}R ({f3_only['avg_2t_r']:+.4f}), "
            f"V1_10_All={v1all_only['n']}t/{v1all_only['sum_2t_r']:+.2f}R; "
            f"并入ShK1: +E1={t_e1_sh['sum_2t_r']:+.2f}R, +F4Std={t_f4_sh['sum_2t_r']:+.2f}R, +V1All={t_v1_sh['sum_2t_r']:+.2f}R; "
            f"3m单独: V2={v2_3m['n']}t/{v2_3m['sum_2t_r']:+.2f}R vs V1={v1_3m['n']}t/{v1_3m['sum_2t_r']:+.2f}R"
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
            "event_tol_bars": EVENT_MATCH_TOL_BARS,
            "weights": [1.0, 0.5],
            "headers": [1, 2, 3, 4, 5, 6, 10, 20, 35, 48, 70, 196],
        },
        "bars_by_tf": dict(bars_by_tf),
        "bars_by_scope": bars_by_scope,
        "verdict": verdict,
        "atomic_and_union": atomic_and_union_res,
        "xray": xray_res,
        "tiered": tiered_res,
        "by_tf": by_tf_res,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num} | {verdict['status']}")
    print(f"Summary: {verdict['summary']}")


if __name__ == "__main__":
    main()
