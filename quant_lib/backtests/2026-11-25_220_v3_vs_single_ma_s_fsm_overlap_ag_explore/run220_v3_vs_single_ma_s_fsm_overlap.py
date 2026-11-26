#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 220 (Explore · Head-to-Head Overlap & Noise Audit: V3b_RoleAndBar vs single_ma_s_fsm/v1):
  Compares `V3b_RoleAndBar` (fast `single_ma_scurve` engine in `v3_unified.py`) against
  `single_ma_s_fsm/v1` (`S4_TURN_CONFIRM` 6-state FSM) under the EXACT same `V3b` middle-carrier,
  role-separation, trigger-bar confirmation, and causal valley/cooldown dedup shell across
  `5_10_20 / 10_20_35 / 20_35_60` on domestic `15` main contracts x `10` timeframes (`3m` + `5m..2d`),
  `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`), `U_Gate2 >= 8t`, `StepBE_No48` & `Wait3R_No48`.

  Decomposes into `B_Consensus`, `B_V3b_Only`, `B_FSM_Only`, audits `wave_num` (`1` / `<=2` / `>=2`)
  and `subtype` (`SHALLOW_S` / `DEEP_S`) noise pruning, runs `20`-seed `RS` controls on
  `FSM_V3b_All`, `FSM_V3b_Wave1`, `B_Consensus`, `FSM_V3b_W1_Shallow`, and inspects
  `S-0744` (+ `j=9769` late trap), `S-0746`, and `S-0584`.

  Strictly read-only on `v3_unified.py`, `single_ma_s_fsm/v1.py`, `Run 196 V2`, `live_monitor/`,
  `Val_Pre2025`, and `MT4`.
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

RUN_ID = 220
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2, v3_unified as eng3  # noqa: E402
from quant_lib.regimes.ma_primitives import (  # noqa: E402
    ensure_period,
    is_arc_to_line_recent,
    precompute_ma_primitives_context,
    scan_ma_line,
)
from quant_lib.regimes.single_ma_s_fsm import v1 as s_fsm  # noqa: E402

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
    ("All_10TF", ALL_10TFS),
    ("All_9TF", ALL_9TFS),
    ("Focus_5m_120m", FOCUS_5_120),
    ("Focus_3m_120m", FOCUS_3_120),
    ("Macro_240m_2d", MACRO_TFS),
    ("TF_3m", ("3m",)),
)

UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = int(r189.N_RS_SEEDS)
PRIMARY_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")
EVENT_MATCH_TOL_BARS = 2

DISPLAY_MODELS: Tuple[str, ...] = (
    "V2_All_Union",
    "V3b_Base",
    "FSM_V3b_All",
    "B_Consensus",
    "B_V3b_Only",
    "B_FSM_Only",
    "FSM_V3b_Wave1",
    "FSM_V3b_Wave12",
    "FSM_V3b_Wave2Plus",
    "FSM_V3b_Shallow",
    "FSM_V3b_Deep",
    "FSM_V3b_W1_Shallow",
    "FSM_V3b_W1_Deep",
)

RS_MODELS: Tuple[str, ...] = (
    "FSM_V3b_All",
    "FSM_V3b_Wave1",
    "B_Consensus",
    "FSM_V3b_W1_Shallow",
)

BY_TF_MODELS: Tuple[str, ...] = (
    "V2_All_Union",
    "V3b_Base",
    "FSM_V3b_All",
    "B_Consensus",
    "FSM_V3b_Wave1",
    "FSM_V3b_Wave2Plus",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks() -> Dict[str, Any]:
    v3_sha = _sha12(Path(eng3.__file__))
    fsm_sha = _sha12(Path(s_fsm.__file__))
    v2_sha = _sha12(Path(eng2.__file__))
    assert v3_sha == "eaa55dc5a5ad", f"Unexpected V3 sha12={v3_sha}"
    assert fsm_sha == "eb60a34b80cd", f"Unexpected s_fsm sha12={fsm_sha}"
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
    return {
        "p0_all_pass": True,
        "v3_unified_sha12": v3_sha,
        "s_fsm_sha12": fsm_sha,
        "v2_sha12": v2_sha,
        "core_v1_tests_ran": int(ran),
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


def _scan_fsm_v3b(
    ctx_mp: Dict[str, Any],
    scale_key: str,
    *,
    side: int | None = None,
    min_j: int = 0,
) -> List[Dict[str, Any]]:
    """Apply the EXACT `V3b_RoleAndBar` middle-carrier, role-separation, trigger-bar & dedup shell
    onto `single_ma_s_fsm/v1.extract_s_turn_events(ctx_mp, f)`."""
    f, m, s = eng3.TRIADS[scale_key]
    n = int(ctx_mp["n"])
    start_j = max(int(min_j), s + 6)
    if start_j >= n:
        return []

    raw_evs = s_fsm.extract_s_turn_events(ctx_mp, f, side=side)
    by_side: Dict[int, List[Dict[str, Any]]] = {1: [], -1: []}
    for ev in raw_evs:
        j = int(ev["j"])
        if start_j <= j < n:
            by_side[int(ev["side"])].append(ev)

    kin_f = ensure_period(ctx_mp, f)
    kin_m = ensure_period(ctx_mp, m)
    line_m = scan_ma_line(ctx_mp, m)
    ma_f = kin_f["ma_rel"]
    ma_m = kin_m["ma_rel"]
    c_rel = ctx_mp["c_rel"]
    h_rel = ctx_mp["h_rel"]
    l_rel = ctx_mp["l_rel"]
    atr = ctx_mp["atr"]

    sides = (1, -1) if side is None else (int(side),)
    cooldown = max(2, f // 4)
    val_tol = max(1, f // 4)
    accepted: List[Dict[str, Any]] = []

    for sgn in sides:
        sgn_f = float(sgn)
        line_dir_arr = line_m["line_up"] if sgn == 1 else line_m["line_dn"]
        overfast_arr = line_m["overfast_up"] if sgn == 1 else line_m["overfast_dn"]
        u_tilde_m = sgn_f * kin_m["v_tilde"]
        u_tilde_f = sgn_f * kin_f["v_tilde"]
        gap_fm = sgn_f * (ma_f - ma_m)

        last_imin = -999999
        last_j = -999999
        for ev in by_side[sgn]:
            j = int(ev["j"])
            i_max = int(ev["i_max"])
            i_min = int(ev["i_min"])
            if i_max < 0 or i_min < 0 or i_max > i_min or i_min > j:
                continue
            if bool(overfast_arr[j]):
                continue
            if not (bool(line_dir_arr[j]) or is_arc_to_line_recent(ctx_mp, m, j, sgn)):
                continue

            seg_um = u_tilde_m[i_min : j + 1]
            if len(seg_um) == 0 or not np.all(np.isfinite(seg_um)):
                continue
            if float(np.min(seg_um)) < -0.10:
                continue

            if not (np.isfinite(ma_f[i_max]) and np.isfinite(ma_m[i_max]) and np.isfinite(ma_f[j]) and np.isfinite(ma_m[j])):
                continue
            if sgn_f * float(ma_f[i_max] - ma_m[i_max]) <= 0.0:
                continue

            if not (np.isfinite(c_rel[j]) and np.isfinite(atr[j]) and float(atr[j]) > 0.0):
                continue
            if sgn_f * float(c_rel[j] - ma_f[j]) <= -0.25 * float(atr[j]):
                continue

            # V3b_RoleAndBar conditions
            if not (np.isfinite(u_tilde_f[i_min]) and np.isfinite(u_tilde_m[i_min])):
                continue
            if float(u_tilde_m[i_min]) <= 0.50 * float(u_tilde_f[i_min]):
                continue

            seg_gap_s2in = gap_fm[i_max : i_min + 1]
            if len(seg_gap_s2in) == 0 or np.all(np.isnan(seg_gap_s2in)):
                continue
            max_spread_s2in = float(np.nanmax(seg_gap_s2in))
            if not (float(gap_fm[j]) < 0.92 * max_spread_s2in or float(ev["rho_v"]) <= 0.15):
                continue

            if j < 1 or not np.isfinite(c_rel[j - 1]) or sgn_f * float(c_rel[j] - c_rel[j - 1]) <= 0.0:
                continue
            rng = float(h_rel[j] - l_rel[j])
            if rng > 0.0:
                pos = (float(c_rel[j] - l_rel[j]) / rng) if sgn == 1 else (float(h_rel[j] - c_rel[j]) / rng)
                if pos < 0.40:
                    continue

            if abs(i_min - last_imin) <= val_tol or (j - last_j) < cooldown:
                continue
            last_imin = i_min
            last_j = j

            accepted.append({
                **ev,
                "t_pk": i_max,
                "f": f,
                "m": m,
                "s": s,
                "scale_key": scale_key,
            })

    accepted.sort(key=lambda x: (int(x["j"]), -int(x["side"])))
    return accepted


def inspect_samples() -> List[Dict[str, Any]]:
    cases = [
        ("STR-V2-0012/S-0744", "KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m", 1795467780, -1, 16),
        ("STR-V2-0012/S-0746", "KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", "3m", 1795606020, -1, None),
        ("STR-V2-0012/S-0584", "KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m", 1761123600, 1, None),
    ]
    out: List[Dict[str, Any]] = []
    for sid, sym, cid, tf, jt, side, trap_offset in cases:
        bars = list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=cid)["bars"])
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        matches = np.where(times == jt)[0]
        assert len(matches) > 0, f"Sample {sid} timestamp {jt} not found in {sym} {tf}"
        j0 = int(matches[0])
        off = max(0, j0 - 400)
        end_pad = 30 if trap_offset is not None else 10
        sub = bars[off : min(len(bars), j0 + end_pad)]
        j0s = j0 - off
        o, h, l, c = r171.bars_to_arrays(sub)
        ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))

        evs_v3 = eng3.scan_v3_unified(ctx_mp, "10_20_35", variant="V3b_RoleAndBar", side=side)
        evs_fsm = _scan_fsm_v3b(ctx_mp, "10_20_35", side=side)
        raw_fsm = s_fsm.extract_s_turn_events(ctx_mp, 10, side=side)

        near_v3 = [ev for ev in evs_v3 if abs(int(ev["j"]) - j0s) <= 2]
        near_fsm = [ev for ev in evs_fsm if abs(int(ev["j"]) - j0s) <= 2]

        v3_hit = near_v3[0] if near_v3 else None
        fsm_hit = near_fsm[0] if near_fsm else None

        trap_info: Dict[str, Any] | None = None
        if trap_offset is not None:
            j_trap_s = j0s + trap_offset
            trap_v3 = [ev for ev in evs_v3 if abs(int(ev["j"]) - j_trap_s) <= 2]
            trap_fsm = [ev for ev in evs_fsm if abs(int(ev["j"]) - j_trap_s) <= 2]
            trap_raw_fsm = [ev for ev in raw_fsm if abs(int(ev["j"]) - j_trap_s) <= 2]
            trap_info = {
                "target_j": j0 + trap_offset,
                "v3b_triggered": bool(trap_v3),
                "v3b_j": (int(trap_v3[0]["j"]) + off) if trap_v3 else None,
                "fsm_v3b_triggered": bool(trap_fsm),
                "fsm_v3b_j": (int(trap_fsm[0]["j"]) + off) if trap_fsm else None,
                "fsm_v3b_wave": int(trap_fsm[0]["wave_num"]) if trap_fsm else None,
                "raw_fsm_triggered": bool(trap_raw_fsm),
                "raw_fsm_j": (int(trap_raw_fsm[0]["j"]) + off) if trap_raw_fsm else None,
                "raw_fsm_wave": int(trap_raw_fsm[0]["wave_num"]) if trap_raw_fsm else None,
                "raw_fsm_subtype": str(trap_raw_fsm[0]["subtype"]) if trap_raw_fsm else None,
            }

        out.append({
            "sample_id": sid,
            "sym": sym,
            "tf": tf,
            "side": side,
            "j_anchor": j0,
            "v3b_hit": bool(v3_hit),
            "v3b_j": (int(v3_hit["j"]) + off) if v3_hit else None,
            "v3b_dj": (int(v3_hit["j"]) - j0s) if v3_hit else None,
            "fsm_v3b_hit": bool(fsm_hit),
            "fsm_v3b_j": (int(fsm_hit["j"]) + off) if fsm_hit else None,
            "fsm_v3b_dj": (int(fsm_hit["j"]) - j0s) if fsm_hit else None,
            "fsm_wave_num": int(fsm_hit["wave_num"]) if fsm_hit else None,
            "fsm_subtype": str(fsm_hit["subtype"]) if fsm_hit else None,
            "fsm_v3b_wave1_hit": bool(fsm_hit and int(fsm_hit["wave_num"]) == 1),
            "trap_check": trap_info,
        })
    return out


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
    extra: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    rec: Dict[str, Any] = {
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
    if extra:
        rec.update(extra)
    return rec


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "v2_records": [],
        "v3_records": [],
        "fsm_records": [],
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

    # 1. Frozen Run 196 V2_All_Union
    min_j_v2 = max(0, int(d0) - 90)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    v2_10: List[Dict[str, Any]] = []
    v2_5: List[Dict[str, Any]] = []
    for sk, target_lst in (("10_20_35", v2_10), ("5_10_20", v2_5)):
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_v2)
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
                ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
                rec = _make_trade_record(sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v, {"near_v2": True})
                target_lst.append(rec)
    v2_union = _dedup_union_trades(v2_10, v2_5)
    v2_points = {(int(r["j"]), int(r["side"])) for r in v2_union}

    # 2. V3b_Base & FSM_V3b_All across 3 triads (priority order 10_20_35, 5_10_20, 20_35_60)
    min_j_v3 = max(0, int(d0) - 90)
    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))

    v3_by_scale: Dict[str, List[Dict[str, Any]]] = {}
    fsm_by_scale: Dict[str, List[Dict[str, Any]]] = {}
    for sk in ("10_20_35", "5_10_20", "20_35_60"):
        evs_v3 = eng3.scan_v3_unified(ctx_mp, sk, variant="V3b_RoleAndBar", min_j=min_j_v3)
        lst_v3: List[Dict[str, Any]] = []
        for ev in evs_v3:
            j_v = int(ev["j"])
            sd_v = int(ev["side"])
            tpk_v = int(ev["t_pk"])
            if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                continue
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue
            ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
            rec = _make_trade_record(
                sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v,
                {"scale_key": sk, "rho_v": float(ev["rho_v"]), "ma_ret": float(ev["ma_ret"])},
            )
            lst_v3.append(rec)
        v3_by_scale[sk] = lst_v3

        evs_fsm = _scan_fsm_v3b(ctx_mp, sk, min_j=min_j_v3)
        lst_fsm: List[Dict[str, Any]] = []
        for ev in evs_fsm:
            j_v = int(ev["j"])
            sd_v = int(ev["side"])
            tpk_v = int(ev["t_pk"])
            if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                continue
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue
            ex_v = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
            rec = _make_trade_record(
                sym, tf, j_v, sd_v, rk_v, times_open, times_c, ch, ex_v,
                {
                    "scale_key": sk,
                    "wave_num": int(ev["wave_num"]),
                    "subtype": str(ev["subtype"]),
                    "rho_v": float(ev["rho_v"]),
                    "ma_ret": float(ev["ma_ret"]),
                },
            )
            lst_fsm.append(rec)
        fsm_by_scale[sk] = lst_fsm

    v3_union = _dedup_union_trades(v3_by_scale["10_20_35"], v3_by_scale["5_10_20"], v3_by_scale["20_35_60"])
    fsm_union = _dedup_union_trades(fsm_by_scale["10_20_35"], fsm_by_scale["5_10_20"], fsm_by_scale["20_35_60"])

    v3_points = {(int(r["j"]), int(r["side"])) for r in v3_union}
    fsm_points = {(int(r["j"]), int(r["side"])) for r in fsm_union}

    for r in v3_union:
        jv, sdv = int(r["j"]), int(r["side"])
        r["near_fsm"] = any((jv + dj, sdv) in fsm_points for dj in range(-EVENT_MATCH_TOL_BARS, EVENT_MATCH_TOL_BARS + 1))
        r["near_v2"] = any((jv + dj, sdv) in v2_points for dj in range(-EVENT_MATCH_TOL_BARS, EVENT_MATCH_TOL_BARS + 1))

    for r in fsm_union:
        jv, sdv = int(r["j"]), int(r["side"])
        r["near_v3b"] = any((jv + dj, sdv) in v3_points for dj in range(-EVENT_MATCH_TOL_BARS, EVENT_MATCH_TOL_BARS + 1))
        r["near_v2"] = any((jv + dj, sdv) in v2_points for dj in range(-EVENT_MATCH_TOL_BARS, EVENT_MATCH_TOL_BARS + 1))

    # 3. 20-seed RS controls on RS_MODELS
    rs_subsets: Dict[str, List[Dict[str, Any]]] = {
        "FSM_V3b_All": fsm_union,
        "FSM_V3b_Wave1": [r for r in fsm_union if int(r["wave_num"]) == 1],
        "B_Consensus": [r for r in v3_union if bool(r["near_fsm"])],
        "FSM_V3b_W1_Shallow": [r for r in fsm_union if int(r["wave_num"]) == 1 and r["subtype"] == "SHALLOW_S"],
    }
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if valid_hi > valid_lo:
        for m_name in RS_MODELS:
            sub_m = rs_subsets[m_name]
            if not sub_m:
                continue
            risk_pool = [r["risk"] for r in sub_m]
            side_pool = [r["side"] for r in sub_m]
            n_u = len(sub_m)
            rs_agg[m_name] = {ek: [] for ek in PRIMARY_EXITS}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r220|{sym}|{tf}|{m_name}|{seed_i}".encode()).hexdigest()[:8], 16)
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
                    rs_agg[m_name][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "v2_records": v2_union,
        "v3_records": v3_union,
        "fsm_records": fsm_union,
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
    return stat


def _render_model_table(lines: List[str], models: Sequence[str], scope_res: Dict[str, Any], ek: str) -> None:
    lines.extend([
        "| 模型 / 拆桶 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `去最赢1` | `Δ vs RS` (`z` / `seed`) | `V2重合` (`Non-V2 N / 2t R`) | `ShK1 N / 2t R / DD / Eq15%` |",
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
    ov = res["overlap_stats"]
    lines = [
        f"# Run {RUN_ID}：`V3b_RoleAndBar` vs `single_ma_s_fsm/v1` 1 对 1 重叠与波次/分型去噪对账（含 `3m`）",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m` + `5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损，固定离场 `StepBE_No48` / `Wait3R_No48`。",
        f"- **P0 校验**：`v3_unified_sha12={p0['v3_unified_sha12']}`, `s_fsm_sha12={p0['s_fsm_sha12']}`, `v2_sha12={p0['v2_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `V3b_Base` 与 Run 217/218/219 复现 `0` 差 `True`。",
        f"- **重叠率（`All_10TF IndepTF StepBE` `±2K` 同品种同周期同方向）**：`V3b_Base` 中 `{ov['v3_near_fsm_n']}/{ov['v3_total_n']}` (`{ov['v3_overlap_pct']:.1f}%`) 被 `FSM_V3b_All` 命中，`B_V3b_Only` 剩余 `{ov['v3_only_n']}`；`FSM_V3b_All` 中 `{ov['fsm_near_v3_n']}/{ov['fsm_total_n']}` (`{ov['fsm_overlap_pct']:.1f}%`) 被 `V3b_Base` 命中，`B_FSM_Only` 剩余 `{ov['fsm_only_n']}`。",
        f"- **核心裁定**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. 样本体检（`S-0744` + `9769` 追高陷阱、`S-0746`、`S-0584`）",
        "",
        "| 样本 (`sym tf`) | `anchor j` | `V3b_Base` (`j` / `dj`) | `FSM_V3b_All` (`j` / `dj`) | `wave_num` (`Wave1命中`) | `subtype` | `S-0744` 末段 `j=9769` 追高陷阱对照 |",
        "|---|---:|---|---|---:|---|---|",
    ]
    for sr in res["samples"]:
        v3_str = f"`{sr['v3b_hit']}` ({sr['v3b_j']} / {sr['v3b_dj']:+d})" if sr["v3b_hit"] else "`False`"
        fsm_str = f"`{sr['fsm_v3b_hit']}` ({sr['fsm_v3b_j']} / {sr['fsm_v3b_dj']:+d})" if sr["fsm_v3b_hit"] else "`False`"
        wave_str = f"{sr['fsm_wave_num']} (`{sr['fsm_v3b_wave1_hit']}`)" if sr["fsm_wave_num"] is not None else "—"
        sub_str = f"`{sr['fsm_subtype']}`" if sr["fsm_subtype"] else "—"
        tc = sr["trap_check"]
        if tc is None:
            trap_str = "—"
        else:
            trap_str = (
                f"目标 `{tc['target_j']}`: V3b=`{tc['v3b_triggered']}` (`j={tc['v3b_j']}`), "
                f"FSM+V3b=`{tc['fsm_v3b_triggered']}` (`wave={tc['fsm_v3b_wave']}`), "
                f"裸FSM=`{tc['raw_fsm_triggered']}` (`j={tc['raw_fsm_j']}`, `wave={tc['raw_fsm_wave']}`, `{tc['raw_fsm_subtype']}`)"
            )
        sid_short = sr["sample_id"].split("/")[-1]
        lines.append(
            f"| `{sid_short}` (`{sr['sym']} {sr['tf']}`) | {sr['j_anchor']} | {v3_str} | {fsm_str} | {wave_str} | {sub_str} | {trap_str} |"
        )

    lines.extend(["", "## 2. 重叠三拆（`Consensus / V3b_Only / FSM_Only`）与波次/分型去噪消融"])
    for sc_lbl, _ in SCOPES:
        lines.extend(["", f"### 2.{sc_lbl}"])
        for ek in PRIMARY_EXITS:
            lines.extend(["", f"#### `{sc_lbl}` · `{ek}`", ""])
            _render_model_table(lines, DISPLAY_MODELS, res["summary"][sc_lbl], ek)

    lines.extend(["", "## 3. 逐周期明细（`3m` ~ `2d` · `IndepTF`）"])
    for m in BY_TF_MODELS:
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### 逐周期：`{m}` × `{ek}`",
                "",
                "| 周期 | `N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `PF`) | `H1 / H2 2t R` | `Δ vs RS` (`z` / `seed`) | `V2重合` (`Non-V2 2t R`) |",
                "|---|---:|---:|---|---|---|---|",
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
    samples_info = inspect_samples()
    cost_table = r172.r147.r123.load_full_cost_table()

    tasks = [(sym, tf, cost_table) for tf in ALL_10TFS for sym in UNIVERSE_15]

    v2_all_recs: List[Dict[str, Any]] = []
    v3_all_recs: List[Dict[str, Any]] = []
    fsm_all_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym = str(w["sym"])
            tf = str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            v2_all_recs.extend(w["v2_records"])
            v3_all_recs.extend(w["v3_records"])
            fsm_all_recs.extend(w["fsm_records"])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]

    bars_by_scope = {sc_lbl: sum(bars_by_tf[tf] for tf in tfs) for sc_lbl, tfs in SCOPES}

    model_recs: Dict[str, List[Dict[str, Any]]] = {
        "V2_All_Union": v2_all_recs,
        "V3b_Base": v3_all_recs,
        "FSM_V3b_All": fsm_all_recs,
        "B_Consensus": [r for r in v3_all_recs if bool(r["near_fsm"])],
        "B_V3b_Only": [r for r in v3_all_recs if not bool(r["near_fsm"])],
        "B_FSM_Only": [r for r in fsm_all_recs if not bool(r["near_v3b"])],
        "FSM_V3b_Wave1": [r for r in fsm_all_recs if int(r["wave_num"]) == 1],
        "FSM_V3b_Wave12": [r for r in fsm_all_recs if int(r["wave_num"]) <= 2],
        "FSM_V3b_Wave2Plus": [r for r in fsm_all_recs if int(r["wave_num"]) >= 2],
        "FSM_V3b_Shallow": [r for r in fsm_all_recs if r["subtype"] == "SHALLOW_S"],
        "FSM_V3b_Deep": [r for r in fsm_all_recs if r["subtype"] == "DEEP_S"],
        "FSM_V3b_W1_Shallow": [r for r in fsm_all_recs if int(r["wave_num"]) == 1 and r["subtype"] == "SHALLOW_S"],
        "FSM_V3b_W1_Deep": [r for r in fsm_all_recs if int(r["wave_num"]) == 1 and r["subtype"] == "DEEP_S"],
    }

    summary: Dict[str, Any] = {}
    for sc_lbl, tfs in SCOPES:
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        summary[sc_lbl] = {}
        for m in DISPLAY_MODELS:
            sub = [r for r in model_recs[m] if r["tf"] in tf_set]
            attach = m in RS_MODELS
            summary[sc_lbl][m] = {}
            for ek in PRIMARY_EXITS:
                ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
                summary[sc_lbl][m][ek] = {
                    "ind": _enrich_metrics(ind_kept, ek, tb, rs_cell_map, m, tfs, attach_rs=attach),
                    "shk1": _enrich_metrics(sh_kept, ek, tb, rs_cell_map, m, tfs, attach_rs=False),
                }

    # P0 reproducibility assertion against Run 217/218/219 V3b_All3_Union
    v3_sb = summary["All_10TF"]["V3b_Base"]["StepBE_No48"]["ind"]
    assert v3_sb["n"] == 14585 and abs(float(v3_sb["sum_2t_r"]) - 688.76) < 0.02, f"V3b_Base P0 mismatch: {v3_sb}"

    by_tf_res: Dict[str, Any] = {}
    for m in BY_TF_MODELS:
        by_tf_res[m] = {}
        attach = m in RS_MODELS
        for tf in ALL_10TFS:
            sub = [r for r in model_recs[m] if r["tf"] == tf]
            by_tf_res[m][tf] = {}
            for ek in PRIMARY_EXITS:
                ind_kept = r189._filter_indep_tf_union(sub, ek, (tf,))
                by_tf_res[m][tf][ek] = {
                    "ind": _enrich_metrics(ind_kept, ek, bars_by_tf[tf], rs_cell_map, m, (tf,), attach_rs=attach),
                }

    v3_tot = int(summary["All_10TF"]["V3b_Base"]["StepBE_No48"]["ind"]["n"])
    cons_n = int(summary["All_10TF"]["B_Consensus"]["StepBE_No48"]["ind"]["n"])
    v3_only_n = int(summary["All_10TF"]["B_V3b_Only"]["StepBE_No48"]["ind"]["n"])
    fsm_tot = int(summary["All_10TF"]["FSM_V3b_All"]["StepBE_No48"]["ind"]["n"])
    fsm_only_n = int(summary["All_10TF"]["B_FSM_Only"]["StepBE_No48"]["ind"]["n"])
    fsm_near_v3_n = fsm_tot - fsm_only_n

    overlap_stats = {
        "v3_total_n": v3_tot,
        "v3_near_fsm_n": cons_n,
        "v3_only_n": v3_only_n,
        "v3_overlap_pct": round(100.0 * cons_n / max(v3_tot, 1), 1),
        "fsm_total_n": fsm_tot,
        "fsm_near_v3_n": fsm_near_v3_n,
        "fsm_only_n": fsm_only_n,
        "fsm_overlap_pct": round(100.0 * fsm_near_v3_n / max(fsm_tot, 1), 1),
    }

    fsm_sb = summary["All_10TF"]["FSM_V3b_All"]["StepBE_No48"]["ind"]
    fsm_w3 = summary["All_10TF"]["FSM_V3b_All"]["Wait3R_No48"]["ind"]
    w1_sb = summary["All_10TF"]["FSM_V3b_Wave1"]["StepBE_No48"]["ind"]
    w1_w3 = summary["All_10TF"]["FSM_V3b_Wave1"]["Wait3R_No48"]["ind"]
    w2p_sb = summary["All_10TF"]["FSM_V3b_Wave2Plus"]["StepBE_No48"]["ind"]
    w2p_w3 = summary["All_10TF"]["FSM_V3b_Wave2Plus"]["Wait3R_No48"]["ind"]
    cons_sb = summary["All_10TF"]["B_Consensus"]["StepBE_No48"]["ind"]
    v3o_sb = summary["All_10TF"]["B_V3b_Only"]["StepBE_No48"]["ind"]
    fsmo_sb = summary["All_10TF"]["B_FSM_Only"]["StepBE_No48"]["ind"]
    shw_sb = summary["All_10TF"]["FSM_V3b_W1_Shallow"]["StepBE_No48"]["ind"]
    shw_w3 = summary["All_10TF"]["FSM_V3b_W1_Shallow"]["Wait3R_No48"]["ind"]

    v_status = (
        "FSM_NOISE_PRUNED_UPGRADE"
        if (w1_sb["avg_2t_r"] > v3_sb["avg_2t_r"] and w1_sb["eq15_2t_pct"] > v3_sb["eq15_2t_pct"] and w1_sb["n"] < v3_sb["n"])
        else "FSM_OVERLAP_DIAGNOSTIC"
    )

    verdict = {
        "status": v_status,
        "summary": (
            f"All_10TF StepBE: V3b_Base={v3_sb['n']}t/{v3_sb['sum_2t_r']:+.2f}R (均R {v3_sb['avg_2t_r']:+.4f}, Eq15 {v3_sb['eq15_2t_pct']:+.2f}%) vs "
            f"FSM_V3b_All={fsm_sb['n']}t/{fsm_sb['sum_2t_r']:+.2f}R (均R {fsm_sb['avg_2t_r']:+.4f}, Eq15 {fsm_sb['eq15_2t_pct']:+.2f}%, z={fsm_sb['z_2t']:+.2f}); "
            f"Consensus={cons_sb['n']}t/{cons_sb['sum_2t_r']:+.2f}R (均R {cons_sb['avg_2t_r']:+.4f}, z={cons_sb['z_2t']:+.2f}), "
            f"V3b_Only={v3o_sb['n']}t/{v3o_sb['sum_2t_r']:+.2f}R (均R {v3o_sb['avg_2t_r']:+.4f}), "
            f"FSM_Only={fsmo_sb['n']}t/{fsmo_sb['sum_2t_r']:+.2f}R (均R {fsmo_sb['avg_2t_r']:+.4f}); "
            f"FSM_Wave1: StepBE={w1_sb['n']}t/{w1_sb['sum_2t_r']:+.2f}R (均R {w1_sb['avg_2t_r']:+.4f}, Eq15 {w1_sb['eq15_2t_pct']:+.2f}%, z={w1_sb['z_2t']:+.2f}) / "
            f"Wait3R={w1_w3['n']}t/{w1_w3['sum_2t_r']:+.2f}R (均R {w1_w3['avg_2t_r']:+.4f}, Eq15 {w1_w3['eq15_2t_pct']:+.2f}%, z={w1_w3['z_2t']:+.2f}) vs "
            f"Wave2Plus: StepBE={w2p_sb['n']}t/{w2p_sb['sum_2t_r']:+.2f}R (均R {w2p_sb['avg_2t_r']:+.4f}) / Wait3R={w2p_w3['n']}t/{w2p_w3['sum_2t_r']:+.2f}R; "
            f"W1_Shallow: StepBE={shw_sb['n']}t/{shw_sb['sum_2t_r']:+.2f}R (均R {shw_sb['avg_2t_r']:+.4f}, z={shw_sb['z_2t']:+.2f}) / Wait3R={shw_w3['n']}t/{shw_w3['sum_2t_r']:+.2f}R (z={shw_w3['z_2t']:+.2f}); "
            f"FSM_All Wait3R={fsm_w3['n']}t/{fsm_w3['sum_2t_r']:+.2f}R (z={fsm_w3['z_2t']:+.2f})"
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
            "headers": [-12, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 16, 20, 30, 35, 48, 57, 60, 120, 196, 217, 218, 219, 220, 584, 744, 746, 9769],
        },
        "overlap_stats": overlap_stats,
        "samples": samples_info,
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
