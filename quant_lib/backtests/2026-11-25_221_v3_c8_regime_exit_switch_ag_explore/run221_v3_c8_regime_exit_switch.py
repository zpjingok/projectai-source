#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 221 (Explore · Route 2: C8_Final Entry Finalization + Consolidation Regime Fast-Exit Switch):
  Part A (Entry Finalization under fixed StepBE_No48 / Wait3R_No48):
    Evaluates `C8_Base` (Run 219 `C8_SlowAligned_CalibPure`), `C8_NoCM_Intraday` (block CounterMacro
    on `3m..120m` only, exempt `240m..2d`), `C8_MacroWave1` (`wave_causal <= 1` on `240m..2d` via
    `single_ma_s_fsm/v1`), `C8_Final` (`NoCM_Intraday + MacroWave1`), and `C8_Final_Gap05`
    (`C8_Final + gap_ms_atr >= 0.50`) vs frozen `Run 196 V2_All_Union`, with 20-seed `RS` controls.

  Part B (Strictly Paired D-72 Fast-Exit Switch via `consolidation_breakout_fsm/v1`):
    Splits `C8_Final` into `Bucket_C2_ConsBreak` (`state==C2_POST_CONS_DEPARTURE & same_dir & cons_len>=10`)
    vs `Bucket_NonC2_Regular`, compares `FE1_FirstOppBar`, `FE2_OppBar_InProfit`, `FE3_OppBar_After1R`,
    `FE4_TP2R_OrOpp1R` against `StepBE_No48 / Wait3R_No48` on BOTH fixed identical `K=1` entries
    and independent streaming `K=1`, and measures full-account dynamic exit routing (`StepBE_SwFE1..4`
    and `Wait3R_SwFE1..4`) under `IndepTF` and `SharedK1`.

  Strictly read-only on `v3_unified.py`, `single_ma_s_fsm/v1.py`, `consolidation_breakout_fsm/v1.py`,
  `Run 196 V2`, `live_monitor/`, `Val_Pre2025`, and `MT4` (`Val_Look=0, MT4_Look=0`).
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

RUN_ID = 221
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R219_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_219_scurve_v3_calibrated_slowline_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R219_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run219_scurve_v3_calibrated_slowline as r219  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2, v3_unified as eng3  # noqa: E402
from quant_lib.regimes.consolidation_breakout_fsm import v1 as cons_fsm  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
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
INTRADAY_TFS: frozenset[str] = frozenset(("3m", "5m", "10m", "15m", "30m", "60m", "120m"))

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
FAST_EXITS: Tuple[str, ...] = (
    "FE1_FirstOppBar",
    "FE2_OppBar_InProfit",
    "FE3_OppBar_After1R",
    "FE4_TP2R_OrOpp1R",
)
ALL_C2_EXITS: Tuple[str, ...] = PRIMARY_EXITS + FAST_EXITS

PART_A_POLICIES: Tuple[str, ...] = (
    "C8_Base",
    "C8_NoCM_Intraday",
    "C8_MacroWave1",
    "C8_Final",
    "C8_Final_Gap05",
)
PART_A_DISPLAY: Tuple[str, ...] = ("V2_All_Union",) + PART_A_POLICIES
RS_POLICIES: Tuple[str, ...] = ("C8_Final", "C8_Final_Gap05")

PART_B_SCOPES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("All_10TF", ALL_10TFS),
    ("All_9TF", ALL_9TFS),
    ("Focus_5m_120m", FOCUS_5_120),
    ("Focus_3m_120m", FOCUS_3_120),
    ("TF_3m", ("3m",)),
)
STEPBE_ROUTES: Tuple[str, ...] = (
    "StepBE_No48",
    "StepBE_SwFE1",
    "StepBE_SwFE2",
    "StepBE_SwFE3",
    "StepBE_SwFE4",
)
WAIT3R_ROUTES: Tuple[str, ...] = (
    "Wait3R_No48",
    "Wait3R_SwFE1",
    "Wait3R_SwFE2",
    "Wait3R_SwFE3",
    "Wait3R_SwFE4",
)
ROUTE_MAP: Dict[str, Tuple[str, str]] = {
    "StepBE_SwFE1": ("StepBE_No48", "FE1_FirstOppBar"),
    "StepBE_SwFE2": ("StepBE_No48", "FE2_OppBar_InProfit"),
    "StepBE_SwFE3": ("StepBE_No48", "FE3_OppBar_After1R"),
    "StepBE_SwFE4": ("StepBE_No48", "FE4_TP2R_OrOpp1R"),
    "Wait3R_SwFE1": ("Wait3R_No48", "FE1_FirstOppBar"),
    "Wait3R_SwFE2": ("Wait3R_No48", "FE2_OppBar_InProfit"),
    "Wait3R_SwFE3": ("Wait3R_No48", "FE3_OppBar_After1R"),
    "Wait3R_SwFE4": ("Wait3R_No48", "FE4_TP2R_OrOpp1R"),
}


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks() -> Dict[str, Any]:
    v3_sha = _sha12(Path(eng3.__file__))
    fsm_sha = _sha12(Path(s_fsm.__file__))
    cons_sha = _sha12(Path(cons_fsm.__file__))
    v2_sha = _sha12(Path(eng2.__file__))
    assert v3_sha == "eaa55dc5a5ad", f"Unexpected V3 sha12={v3_sha}"
    assert fsm_sha == "eb60a34b80cd", f"Unexpected s_fsm sha12={fsm_sha}"
    assert cons_sha == "f22a3c27aa65", f"Unexpected cons_fsm sha12={cons_sha}"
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
        "cons_fsm_sha12": cons_sha,
        "v2_sha12": v2_sha,
        "core_v1_tests_ran": int(ran),
    }


def _passes_part_a(rec: Dict[str, Any], policy: str) -> bool:
    if policy == "C8_Base":
        return True
    tf = str(rec["tf"])
    mpos = str(rec["macro_pos"])
    wave_causal = int(rec["wave_causal"])
    gap_ms_atr = float(rec["feats"]["gap_ms_atr"])

    no_cm_intraday = not (tf in INTRADAY_TFS and mpos == "CounterMacro")
    macro_wave1 = (tf not in MACRO_TFS) or (wave_causal <= 1)

    if policy == "C8_NoCM_Intraday":
        return no_cm_intraday
    if policy == "C8_MacroWave1":
        return macro_wave1
    if policy == "C8_Final":
        return no_cm_intraday and macro_wave1
    if policy == "C8_Final_Gap05":
        return no_cm_intraday and macro_wave1 and (gap_ms_atr >= 0.50)
    raise ValueError(f"Unknown policy={policy!r}")


def _sim_fast_exits(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    j_entry: int,
    side: int,
    sl_eff: float,
    risk: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Dict[str, Any]]:
    """Simulate FE1..FE4 matching exact `r172.sim_h3_with_sl` causal fill & cost conventions."""
    n = len(c)
    entry_p = float(c[j_entry])
    r_denom = max(float(risk), float(cost_info["tick"]))
    c1 = float(cost_info["pure_1t_price"])
    c2 = float(cost_info["pure_2t_price"])
    tp2_lvl = entry_p + float(side) * 2.0 * float(risk)

    out: Dict[str, Dict[str, Any]] = {}
    for fe_key in FAST_EXITS:
        be_active = False
        be_close_ts: int | None = None
        best_fav = 0.0
        final_p = entry_p
        final_i = j_entry
        reason = "end_horizon"

        for cur_i in range(j_entry + 1, n):
            om, hm, lm, cm = float(o[cur_i]), float(h[cur_i]), float(l[cur_i]), float(c[cur_i])
            stop_lvl = entry_p if be_active else float(sl_eff)

            if (side == 1 and om <= stop_lvl) or (side == -1 and om >= stop_lvl):
                final_p, final_i, reason = om, cur_i, ("be_gap" if be_active else "sl_gap")
                break
            if fe_key == "FE4_TP2R_OrOpp1R" and ((side == 1 and om >= tp2_lvl) or (side == -1 and om <= tp2_lvl)):
                final_p, final_i, reason = om, cur_i, "tp2r_gap"
                break

            if (side == 1 and lm <= stop_lvl) or (side == -1 and hm >= stop_lvl):
                final_p, final_i, reason = stop_lvl, cur_i, ("be_normal" if be_active else "sl_normal")
                break
            if fe_key == "FE4_TP2R_OrOpp1R" and ((side == 1 and hm >= tp2_lvl) or (side == -1 and lm <= tp2_lvl)):
                final_p, final_i, reason = tp2_lvl, cur_i, "tp2r_normal"
                break

            fav = (hm - entry_p) if side == 1 else (entry_p - lm)
            if fav > best_fav:
                best_fav = fav
            if fe_key in ("FE3_OppBar_After1R", "FE4_TP2R_OrOpp1R") and (not be_active) and ((fav / r_denom) >= 1.0):
                be_active = True
                be_close_ts = int(times_c[cur_i])

            is_opp = (float(side) * (cm - om)) < 0.0
            if fe_key == "FE1_FirstOppBar" and is_opp:
                final_p, final_i, reason = cm, cur_i, "opp_bar"
                break
            if fe_key == "FE2_OppBar_InProfit" and is_opp and (float(side) * (cm - entry_p) > 0.0):
                final_p, final_i, reason = cm, cur_i, "opp_bar_profit"
                break
            if fe_key in ("FE3_OppBar_After1R", "FE4_TP2R_OrOpp1R") and is_opp and be_active:
                final_p, final_i, reason = cm, cur_i, "opp_bar_after1r"
                break

            final_p, final_i, reason = cm, cur_i, "end_horizon"

        gross_pts = float(side) * (final_p - entry_p)
        cd = float(r172._d57_cost_price(cost_info, int(times_c[j_entry]), int(times_c[final_i])))
        out[fe_key] = {
            "exit_idx": int(final_i),
            "exit_close_ts": int(times_c[final_i]),
            "breakeven_close_ts": be_close_ts,
            "bars_held": int(final_i - j_entry),
            "exit_reason": reason,
            "mfe_r": float(best_fav / r_denom),
            "gross_r": float(gross_pts / r_denom),
            "net_1t_r": float((gross_pts - c1) / r_denom),
            "net_2t_r": float((gross_pts - c2) / r_denom),
            "net_d57_r": float((gross_pts - cd) / r_denom),
        }
    return out


def _slim_exit(d: Dict[str, Any], j_entry: int) -> Dict[str, Any]:
    ex_idx = int(d["exit_idx"]) if "exit_idx" in d else (j_entry + int(d.get("bars_held", 0)))
    return {
        "exit_close_ts": int(d["exit_close_ts"]),
        "breakeven_close_ts": d["breakeven_close_ts"],
        "bars_held": int(ex_idx - j_entry),
        "exit_reason": str(d.get("exit_reason", "")),
        "gross_r": float(d["gross_r"]),
        "net_d57_r": float(d["net_d57_r"]),
        "net_2t_r": float(d["net_2t_r"]),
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


def inspect_samples(cost_table: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
    cases = [
        ("STR-V2-0012/S-0744", "KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m", 1795467780, -1),
        ("STR-V2-0012/S-0584", "KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m", 1761123600, 1),
        ("STR-V2-0012/S-0746", "KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", "3m", 1795606020, -1),
    ]
    out: List[Dict[str, Any]] = []
    for sid, sym, cid, tf, jt, side in cases:
        cost_info = cost_table[sym.split("@", 1)[1]]
        tick = float(cost_info["tick"])
        bars = list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=cid)["bars"])
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times == jt)[0][0])
        off = max(0, j0 - 400)
        sub = bars[off:]
        j0s = j0 - off
        o, h, l, c = r171.bars_to_arrays(sub)
        times_c = np.array([int(_strict_close_ts(b, tf)) for b in sub], dtype=np.int64)
        ch = r172.r147.r123.prepare_chart_arrays(sub)
        dummy_false = np.zeros(len(sub), dtype=bool)
        sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

        ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
        evs = eng3.scan_v3_unified(ctx_mp, "10_20_35", variant="V3b_RoleAndBar", side=side)
        near = [ev for ev in evs if abs(int(ev["j"]) - j0s) <= 2]
        ev = near[0]
        j_hit = int(ev["j"])
        tpk_v = int(ev["t_pk"])
        feats = r219._extract_features(ctx_mp, ev)
        mpos = r219._classify_macro_pos(ch, j_hit, side)
        pass_c8_base = bool(r219._passes_policy(feats, tf, mpos, "C8_SlowAligned_CalibPure"))

        wave_arr = s_fsm.scan_single_ma_s_fsm(ctx_mp, 10)[side]["wave_num"]
        wave_causal = int(np.max(wave_arr[max(0, j_hit - 2) : j_hit + 1]))
        c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, j_hit, side=side)
        is_c2 = bool(c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE and c_info["same_dir"] and c_info["cons_len"] >= 10)

        rec_tmp = {"tf": tf, "macro_pos": mpos, "wave_causal": wave_causal, "feats": feats}
        pass_final = bool(pass_c8_base and _passes_part_a(rec_tmp, "C8_Final"))
        pass_gap05 = bool(pass_c8_base and _passes_part_a(rec_tmp, "C8_Final_Gap05"))

        sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_hit, side, tick)
        ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_hit, side, sl_v, rk_v)
        ex_fe = _sim_fast_exits(o, h, l, c, j_hit, side, sl_v, rk_v, cost_info, times_c)

        exits_summary: Dict[str, Any] = {}
        for ek in PRIMARY_EXITS:
            d = ex_std[ek]
            ex_i = int(d["exit_idx"])
            exits_summary[ek] = {
                "exit_bar": int(ex_i + off),
                "bars_held": int(ex_i - j_hit),
                "exit_time": str(sub[ex_i].get("source_time", "")),
                "net_2t_r": round(float(d["net_2t_r"]), 3),
                "reason": str(d.get("exit_reason", "")),
            }
        for ek in FAST_EXITS:
            d = ex_fe[ek]
            ex_i = int(d["exit_idx"])
            exits_summary[ek] = {
                "exit_bar": int(ex_i + off),
                "bars_held": int(ex_i - j_hit),
                "exit_time": str(sub[ex_i].get("source_time", "")),
                "net_2t_r": round(float(d["net_2t_r"]), 3),
                "reason": str(d["exit_reason"]),
            }

        out.append({
            "sample_id": sid,
            "sym": sym,
            "tf": tf,
            "j_hit": int(j_hit + off),
            "dj": int(j_hit - j0s),
            "entry_time": str(sub[j_hit].get("source_time", "")),
            "macro_pos": mpos,
            "wave_causal": wave_causal,
            "bar_body_atr": round(float(feats["bar_body_atr"]), 3),
            "gap_ms_atr": round(float(feats["gap_ms_atr"]), 3),
            "cons_state": str(c_info["state"]),
            "cons_len": int(c_info["cons_len"]),
            "bars_since_cons": int(c_info["bars_since_cons"]),
            "is_c2_cons": is_c2,
            "pass_C8_Base": pass_c8_base,
            "pass_C8_Final": pass_final,
            "pass_C8_Final_Gap05": pass_gap05,
            "exits": exits_summary,
        })
    return out


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "v2_records": [],
        "c8_records": [],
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
                target_lst.append({
                    "sym": sym,
                    "tf": tf,
                    "j": int(j_v),
                    "side": int(sd_v),
                    "risk": float(rk_v),
                    "entry_close_ts": int(times_c[j_v]),
                    "year_bucket": "H2_2026" if int(times_open[j_v]) >= SPLIT_2026_TS else "H1_2025",
                    "macro_pos": r219._classify_macro_pos(ch, j_v, sd_v),
                    "near_v2": True,
                    "exits": {ek: _slim_exit(ex_v[ek], j_v) for ek in PRIMARY_EXITS},
                })
    v2_union = _dedup_union_trades(v2_10, v2_5)
    v2_points = {(int(r["j"]), int(r["side"])) for r in v2_union}

    # 2. Scan V3b_RoleAndBar -> dedup across 3 triads FIRST (matching Run 219), then filter C8_Base
    min_j_v3 = max(0, int(d0) - 90)
    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
    cons_fsm.scan_consolidation_fsm(ctx_mp)
    fsm_by_f = {f: s_fsm.scan_single_ma_s_fsm(ctx_mp, f) for f in (5, 10, 20)}

    by_scale: Dict[str, List[Dict[str, Any]]] = {}
    for sk in ("10_20_35", "5_10_20", "20_35_60"):
        evs = eng3.scan_v3_unified(ctx_mp, sk, variant="V3b_RoleAndBar", min_j=min_j_v3)
        lst: List[Dict[str, Any]] = []
        for ev in evs:
            j_v = int(ev["j"])
            sd_v = int(ev["side"])
            tpk_v = int(ev["t_pk"])
            if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                continue
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue
            lst.append({
                "sym": sym,
                "tf": tf,
                "j": int(j_v),
                "side": int(sd_v),
                "sl": float(sl_v),
                "risk": float(rk_v),
                "ev": ev,
            })
        by_scale[sk] = lst

    v3_union = _dedup_union_trades(by_scale["10_20_35"], by_scale["5_10_20"], by_scale["20_35_60"])
    c8_union: List[Dict[str, Any]] = []
    for raw in v3_union:
        ev = raw["ev"]
        j_v = int(raw["j"])
        sd_v = int(raw["side"])
        sl_v = float(raw["sl"])
        rk_v = float(raw["risk"])
        feats = r219._extract_features(ctx_mp, ev)
        mpos = r219._classify_macro_pos(ch, j_v, sd_v)
        if not r219._passes_policy(feats, tf, mpos, "C8_SlowAligned_CalibPure"):
            continue

        f_p = int(ev["f"])
        wave_arr = fsm_by_f[f_p][sd_v]["wave_num"]
        wave_causal = int(np.max(wave_arr[max(0, j_v - 2) : j_v + 1]))
        c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, j_v, side=sd_v)
        is_c2_cons = bool(
            c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE
            and c_info["same_dir"]
            and int(c_info["cons_len"]) >= 10
        )

        ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
        ex_fe = _sim_fast_exits(o, h, l, c, j_v, sd_v, sl_v, rk_v, cost_info, times_c)

        exits_dict: Dict[str, Dict[str, Any]] = {ek: _slim_exit(ex_std[ek], j_v) for ek in PRIMARY_EXITS}
        for ek in FAST_EXITS:
            exits_dict[ek] = _slim_exit(ex_fe[ek], j_v)
        for sw_k, (base_k, fe_k) in ROUTE_MAP.items():
            exits_dict[sw_k] = exits_dict[fe_k] if is_c2_cons else exits_dict[base_k]

        c8_union.append({
            "sym": sym,
            "tf": tf,
            "j": int(j_v),
            "side": int(sd_v),
            "risk": float(rk_v),
            "entry_close_ts": int(times_c[j_v]),
            "year_bucket": "H2_2026" if int(times_open[j_v]) >= SPLIT_2026_TS else "H1_2025",
            "macro_pos": mpos,
            "wave_causal": wave_causal,
            "is_c2_cons": is_c2_cons,
            "cons_box_broken": bool(c_info["box_broken"]),
            "cons_len": int(c_info["cons_len"]),
            "near_v2": any((j_v + dj, sd_v) in v2_points for dj in range(-2, 3)),
            "feats": feats,
            "exits": exits_dict,
        })

    # 3. 20-seed RS controls for ("C8_Final", "C8_Final_Gap05")
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if valid_hi > valid_lo:
        for pol in RS_POLICIES:
            sub_p = [r for r in c8_union if _passes_part_a(r, pol)]
            if not sub_p:
                continue
            risk_pool = [r["risk"] for r in sub_p]
            side_pool = [r["side"] for r in sub_p]
            n_u = len(sub_p)
            rs_agg[pol] = {ek: [] for ek in PRIMARY_EXITS}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r221|{sym}|{tf}|{pol}|{seed_i}".encode()).hexdigest()[:8], 16)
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
                    rs_agg[pol][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "v2_records": v2_union,
        "c8_records": c8_union,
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
    bars_list = [int(r["exits"][ek].get("bars_held", 0)) for r in kept]
    stat["avg_bars_held"] = round(sum(bars_list) / max(len(bars_list), 1), 1) if bars_list else 0.0
    return stat


def _paired_subset_metrics(fixed_entries: Sequence[Dict[str, Any]], ek: str, base_ek: str, total_bars: int) -> Dict[str, Any]:
    m = r189._compute_metrics(fixed_entries, ek, total_bars)
    m_base = r189._compute_metrics(fixed_entries, base_ek, total_bars)
    bars_list = [int(r["exits"][ek].get("bars_held", 0)) for r in fixed_entries]
    m["avg_bars_held"] = round(sum(bars_list) / max(len(bars_list), 1), 1) if bars_list else 0.0
    m["delta_sum_2t_r"] = round(float(m["sum_2t_r"]) - float(m_base["sum_2t_r"]), 2)
    m["delta_avg_2t_r"] = round(float(m["avg_2t_r"]) - float(m_base["avg_2t_r"]), 4)
    m["delta_wr_pct"] = round(float(m["wr_2t_pct"]) - float(m_base["wr_2t_pct"]), 1)
    return m


def _render_part_a_table(lines: List[str], scope_res: Dict[str, Any], ek: str) -> None:
    lines.extend([
        "| 入场模型 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `去最赢1` | `Δ vs RS` (`z` / `seed`) | `V2重合` (`Non-V2 N / 2t R`) | `ShK1 N / 2t R / DD / Eq15%` |",
        "|---|---:|---|---|---|---|---|---|---|",
    ])
    for m in PART_A_DISPLAY:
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
        f"# Run {RUN_ID}：路线 2 · `C8_Final` 入场定版 + `consolidation_breakout_fsm` 盘整初破快出配对验证（含 `3m`）",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m` + `5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损，双成本（`D-57` & `2t`）。",
        f"- **P0 校验**：`v3_unified_sha12={p0['v3_unified_sha12']}`, `s_fsm_sha12={p0['s_fsm_sha12']}`, `cons_fsm_sha12={p0['cons_fsm_sha12']}`, `v2_sha12={p0['v2_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `C8_Base` 与 Run 219 复现 `0` 差 `True`。",
        f"- **核心裁定**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. 三样本定版与出场实测走查（`S-0744`、`S-0584`、`S-0746`）",
        "",
        "| 样本 (`sym tf`) | `j_hit (dj)` | `macro_pos` | `wave` | `body_atr` | `gap_ms_atr` | `cons_state` (`len` / `since` / `is_C2`) | `C8_Base / Final / Gap05` | `StepBE` (`bar / held / 2t R`) | `Wait3R` (`bar / held / 2t R`) | `FE1` (`bar / held / 2t R`) | `FE2` (`bar / held / 2t R`) | `FE3` (`bar / held / 2t R`) | `FE4` (`bar / held / 2t R`) |",
        "|---|---:|---|---:|---:|---:|---|---|---|---|---|---|---|---|",
    ]
    for sr in res["samples"]:
        ex = sr["exits"]
        def _fx(k: str) -> str:
            d = ex[k]
            return f"{d['exit_bar']} / {d['bars_held']}b / {d['net_2t_r']:+.2f}R (`{d['reason']}`)"
        lines.append(
            f"| `{sr['sample_id'].split('/')[-1]}` (`{sr['sym']} {sr['tf']}`) | {sr['j_hit']} ({sr['dj']:+d}) | `{sr['macro_pos']}` | {sr['wave_causal']} | {sr['bar_body_atr']:.3f} | {sr['gap_ms_atr']:.3f} | "
            f"`{sr['cons_state']}` ({sr['cons_len']} / {sr['bars_since_cons']} / `{sr['is_c2_cons']}`) | `{sr['pass_C8_Base']}` / `{sr['pass_C8_Final']}` / `{sr['pass_C8_Final_Gap05']}` | "
            f"{_fx('StepBE_No48')} | {_fx('Wait3R_No48')} | {_fx('FE1_FirstOppBar')} | {_fx('FE2_OppBar_InProfit')} | {_fx('FE3_OppBar_After1R')} | {_fx('FE4_TP2R_OrOpp1R')} |"
        )

    lines.extend(["", "## 2. Part A · 固定出场下 `C8_Final` 入场定版对比"])
    for sc_lbl, _ in SCOPES:
        lines.extend(["", f"### 2.{sc_lbl}"])
        for ek in PRIMARY_EXITS:
            lines.extend(["", f"#### `{sc_lbl}` · `{ek}`", ""])
            _render_part_a_table(lines, res["part_a"][sc_lbl], ek)

    lines.extend(["", "## 3. Part B · `C8_Final` 分桶与 `D-72` 严格配对快出消融"])
    lines.extend(["", "### 3.1 `Bucket_C2_ConsBreak` vs `Bucket_NonC2_Regular`（固定标准出场）"])
    for sc_lbl in ("All_10TF", "Focus_5m_120m", "TF_3m"):
        lines.extend([
            "",
            f"#### 分桶：`{sc_lbl}`",
            "",
            "| 桶 × 出场 | `Ind N` (`WR%`) | `D57 净R` | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `均持仓棒` | `ShK1 N / 2t R / Eq15%` |",
            "|---|---:|---:|---|---|---:|---|",
        ])
        bs = res["part_b_split"][sc_lbl]
        for b_lbl in ("Bucket_C2_ConsBreak", "Bucket_NonC2_Regular"):
            for ek in PRIMARY_EXITS:
                ind = bs[b_lbl][ek]["ind"]
                sh = bs[b_lbl][ek]["shk1"]
                lines.append(
                    f"| `{b_lbl}` × `{ek}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R | "
                    f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                    f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | {ind['avg_bars_held']:.1f} | "
                    f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    lines.extend(["", "### 3.2 `Bucket_C2_ConsBreak` 内部两步配对对比（同 K=1 入场清单 vs 流式 K=1）"])
    for sc_lbl in ("All_10TF", "Focus_5m_120m", "TF_3m"):
        for base_ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"#### `Bucket_C2` (`{sc_lbl}` · 基线 `{base_ek}`)",
                "",
                "| 出场方式 | `固定同单 N` (`WR%`) | `固定同单 2t 净R` (`Δ vs 基线` / `均R` / `DD` / `Eq15%` / `PF` / `均持仓`) | `流式 Ind N` (`2t 净R` / `均R` / `Eq15%` / `均持仓`) |",
                "|---|---:|---|---|",
            ])
            c2p = res["part_b_c2_paired"][sc_lbl][base_ek]
            for ek in (base_ek,) + FAST_EXITS:
                fx = c2p[ek]["fixed_same_entries"]
                st = c2p[ek]["streaming_ind"]
                lines.append(
                    f"| `{ek}` | {fx['n']} ({fx['wr_2t_pct']}%) | "
                    f"{fx['sum_2t_r']:+.2f}R ({fx['delta_sum_2t_r']:+.2f}R / {fx['avg_2t_r']:+.4f} / {fx['max_dd_2t_r']:.2f}R / {fx['eq15_2t_pct']:+.2f}% / {fx['pf_2t']:.2f} / {fx['avg_bars_held']:.1f}b) | "
                    f"{st['n']} ({st['sum_2t_r']:+.2f}R / {st['avg_2t_r']:+.4f} / {st['eq15_2t_pct']:+.2f}% / {st['avg_bars_held']:.1f}b) |"
                )

    lines.extend(["", "### 3.3 `C8_Final` 全账户动态路由切换（`C2` 用快出，`非C2` 留守标准出场）"])
    for sc_lbl, _ in PART_B_SCOPES:
        lines.extend(["", f"#### 全账户动态路由：`{sc_lbl}`"])
        for label, routes in (("StepBE 路由组", STEPBE_ROUTES), ("Wait3R 路由组", WAIT3R_ROUTES)):
            lines.extend([
                "",
                f"##### `{sc_lbl}` · `{label}`",
                "",
                "| 路由配方 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `Δ vs 不切换` | `均持仓` | `ShK1 N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---|---:|---:|---|",
            ])
            rt = res["part_b_routes"][sc_lbl]
            base_sum = float(rt[routes[0]]["ind"]["sum_2t_r"])
            for rk in routes:
                ind = rt[rk]["ind"]
                sh = rt[rk]["shk1"]
                d_sw = float(ind["delta_vs_base_2t_r"])
                lines.append(
                    f"| `{rk}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
                    f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                    f"{d_sw:+.2f}R | {ind['avg_bars_held']:.1f}b | "
                    f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    samples_info = inspect_samples(cost_table)

    tasks = [(sym, tf, cost_table) for tf in ALL_10TFS for sym in UNIVERSE_15]
    v2_all_recs: List[Dict[str, Any]] = []
    c8_all_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym = str(w["sym"])
            tf = str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            v2_all_recs.extend(w["v2_records"])
            c8_all_recs.extend(w["c8_records"])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]

    bars_by_scope = {sc_lbl: sum(bars_by_tf[tf] for tf in tfs) for sc_lbl, tfs in SCOPES}

    # Part A
    part_a_recs: Dict[str, List[Dict[str, Any]]] = {"V2_All_Union": v2_all_recs}
    for pol in PART_A_POLICIES:
        part_a_recs[pol] = [r for r in c8_all_recs if _passes_part_a(r, pol)]

    part_a: Dict[str, Any] = {}
    for sc_lbl, tfs in SCOPES:
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        part_a[sc_lbl] = {}
        for m in PART_A_DISPLAY:
            sub = [r for r in part_a_recs[m] if r["tf"] in tf_set]
            attach = m in RS_POLICIES
            part_a[sc_lbl][m] = {}
            for ek in PRIMARY_EXITS:
                ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
                part_a[sc_lbl][m][ek] = {
                    "ind": _enrich_metrics(ind_kept, ek, tb, rs_cell_map, m, tfs, attach_rs=attach),
                    "shk1": _enrich_metrics(sh_kept, ek, tb, rs_cell_map, m, tfs, attach_rs=False),
                }

    # P0 assertion against Run 219 C8_SlowAligned_CalibPure
    c8_sb = part_a["All_10TF"]["C8_Base"]["StepBE_No48"]["ind"]
    c8_w3 = part_a["All_10TF"]["C8_Base"]["Wait3R_No48"]["ind"]
    assert c8_sb["n"] == 8815 and abs(float(c8_sb["sum_2t_r"]) - 742.51) < 0.02, f"Run 219 C8 StepBE mismatch: {c8_sb}"
    assert c8_w3["n"] == 7199 and abs(float(c8_w3["sum_2t_r"]) - 832.80) < 0.02, f"Run 219 C8 Wait3R mismatch: {c8_w3}"

    # Part B on C8_Final
    c8_final_recs = part_a_recs["C8_Final"]
    part_b_split: Dict[str, Any] = {}
    part_b_c2_paired: Dict[str, Any] = {}
    for sc_lbl, tfs in (("All_10TF", ALL_10TFS), ("Focus_5m_120m", FOCUS_5_120), ("TF_3m", ("3m",))):
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        sub_all = [r for r in c8_final_recs if r["tf"] in tf_set]
        sub_c2 = [r for r in sub_all if bool(r["is_c2_cons"])]
        sub_nc2 = [r for r in sub_all if not bool(r["is_c2_cons"])]

        part_b_split[sc_lbl] = {}
        for b_lbl, b_recs in (("Bucket_C2_ConsBreak", sub_c2), ("Bucket_NonC2_Regular", sub_nc2)):
            part_b_split[sc_lbl][b_lbl] = {}
            for ek in PRIMARY_EXITS:
                ind_kept = r189._filter_indep_tf_union(b_recs, ek, tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(b_recs, ek)
                part_b_split[sc_lbl][b_lbl][ek] = {
                    "ind": _enrich_metrics(ind_kept, ek, tb, rs_cell_map, "C8_Final", tfs, attach_rs=False),
                    "shk1": _enrich_metrics(sh_kept, ek, tb, rs_cell_map, "C8_Final", tfs, attach_rs=False),
                }

        part_b_c2_paired[sc_lbl] = {}
        for base_ek in PRIMARY_EXITS:
            fixed_entries = r189._filter_indep_tf_union(sub_c2, base_ek, tfs)
            part_b_c2_paired[sc_lbl][base_ek] = {}
            for ek in (base_ek,) + FAST_EXITS:
                st_kept = r189._filter_indep_tf_union(sub_c2, ek, tfs)
                part_b_c2_paired[sc_lbl][base_ek][ek] = {
                    "fixed_same_entries": _paired_subset_metrics(fixed_entries, ek, base_ek, tb),
                    "streaming_ind": _enrich_metrics(st_kept, ek, tb, rs_cell_map, "C8_Final", tfs, attach_rs=False),
                }

    part_b_routes: Dict[str, Any] = {}
    all_routes = STEPBE_ROUTES + WAIT3R_ROUTES
    for sc_lbl, tfs in PART_B_SCOPES:
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        sub = [r for r in c8_final_recs if r["tf"] in tf_set]
        part_b_routes[sc_lbl] = {}
        for rk in all_routes:
            ind_kept = r189._filter_indep_tf_union(sub, rk, tfs)
            sh_kept = r189._k1_filter_shared_cross_tf(sub, rk)
            ind_m = _enrich_metrics(ind_kept, rk, tb, rs_cell_map, "C8_Final", tfs, attach_rs=False)
            base_rk = STEPBE_ROUTES[0] if rk in STEPBE_ROUTES else WAIT3R_ROUTES[0]
            base_sum = float(ind_m["sum_2t_r"]) if rk == base_rk else float(part_b_routes[sc_lbl][base_rk]["ind"]["sum_2t_r"])
            ind_m["delta_vs_base_2t_r"] = round(float(ind_m["sum_2t_r"]) - base_sum, 2)
            part_b_routes[sc_lbl][rk] = {
                "ind": ind_m,
                "shk1": _enrich_metrics(sh_kept, rk, tb, rs_cell_map, "C8_Final", tfs, attach_rs=False),
            }

    cf_sb = part_a["All_10TF"]["C8_Final"]["StepBE_No48"]["ind"]
    cf_sb_sh = part_a["All_10TF"]["C8_Final"]["StepBE_No48"]["shk1"]
    cf_w3 = part_a["All_10TF"]["C8_Final"]["Wait3R_No48"]["ind"]
    cf_w3_sh = part_a["All_10TF"]["C8_Final"]["Wait3R_No48"]["shk1"]
    cfg_sb = part_a["All_10TF"]["C8_Final_Gap05"]["StepBE_No48"]["ind"]
    cfg_w3 = part_a["All_10TF"]["C8_Final_Gap05"]["Wait3R_No48"]["ind"]

    best_sw_sb = max(STEPBE_ROUTES[1:], key=lambda k: float(part_b_routes["All_10TF"][k]["ind"]["sum_2t_r"]))
    best_sw_w3 = max(WAIT3R_ROUTES[1:], key=lambda k: float(part_b_routes["All_10TF"][k]["ind"]["sum_2t_r"]))
    bsb = part_b_routes["All_10TF"][best_sw_sb]["ind"]
    bw3 = part_b_routes["All_10TF"][best_sw_w3]["ind"]
    c2_sb_cnt = int(part_b_split["All_10TF"]["Bucket_C2_ConsBreak"]["StepBE_No48"]["ind"]["n"])

    v_status = (
        "FAST_SWITCH_POSITIVE"
        if (bsb["sum_2t_r"] > cf_sb["sum_2t_r"] or bw3["sum_2t_r"] > cf_w3["sum_2t_r"])
        else "C8_FINAL_DIAGNOSTIC"
    )

    verdict = {
        "status": v_status,
        "best_stepbe_switch": best_sw_sb,
        "best_wait3r_switch": best_sw_w3,
        "summary": (
            f"All_10TF Part A: C8_Final StepBE={cf_sb['n']}t/{cf_sb['sum_2t_r']:+.2f}R (均R {cf_sb['avg_2t_r']:+.4f}, Eq15 {cf_sb['eq15_2t_pct']:+.2f}%, z={cf_sb['z_2t']:+.2f}, ShK1={cf_sb_sh['sum_2t_r']:+.2f}R) | "
            f"Wait3R={cf_w3['n']}t/{cf_w3['sum_2t_r']:+.2f}R (均R {cf_w3['avg_2t_r']:+.4f}, Eq15 {cf_w3['eq15_2t_pct']:+.2f}%, z={cf_w3['z_2t']:+.2f}, ShK1={cf_w3_sh['sum_2t_r']:+.2f}R); "
            f"C8_Final_Gap05 StepBE={cfg_sb['n']}t/{cfg_sb['sum_2t_r']:+.2f}R (z={cfg_sb['z_2t']:+.2f}) / Wait3R={cfg_w3['n']}t/{cfg_w3['sum_2t_r']:+.2f}R (z={cfg_w3['z_2t']:+.2f}). "
            f"Part B (C2_ConsBreak N={c2_sb_cnt}): BestStepBE({best_sw_sb})={bsb['sum_2t_r']:+.2f}R (Δ={bsb['delta_vs_base_2t_r']:+.2f}R), "
            f"BestWait3R({best_sw_w3})={bw3['sum_2t_r']:+.2f}R (Δ={bw3['delta_vs_base_2t_r']:+.2f}R)"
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
            "headers": [-12, 0, 0.50, 1, 2, 3, 3.1, 3.2, 3.3, 4, 5, 8, 9, 10, 15, 20, 35, 48, 57, 60, 120, 196, 219, 221, 240, 584, 744, 746],
        },
        "samples": samples_info,
        "bars_by_tf": dict(bars_by_tf),
        "bars_by_scope": bars_by_scope,
        "verdict": verdict,
        "part_a": part_a,
        "part_b_split": part_b_split,
        "part_b_c2_paired": part_b_c2_paired,
        "part_b_routes": part_b_routes,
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
