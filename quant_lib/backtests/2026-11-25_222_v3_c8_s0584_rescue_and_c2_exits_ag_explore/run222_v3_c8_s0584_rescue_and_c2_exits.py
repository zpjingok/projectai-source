#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 222 (Explore · S-0584 Rescue + C8_MacroOrC2 Compression + V2/V3 Portfolio & E3 Exit Check):
  Part A (Entry Finalization under fixed StepBE_No48 / Wait3R_No48):
    1. `C8_Final` (Run 221 baseline, exact 0-diff check: `7972t/+677.06R`, `6555t/+805.40R`)
    2. `C8_Final_ExemptStrongBar` (`bar_body_atr >= 0.30` OR `(u_max_sp >= 1.50 and ut_m_j >= 0.70)`)
    3. `C8_Final_NoBar` (drop `bar_body_atr` requirement entirely, pure ablation)
    4. `C8_MacroOrC2` (`C8_Final_ExemptStrongBar` + on `3m..120m` require `WithMacroTrend` OR `is_c2_cons`)
    5. `C8_MacroOrC2_3mC2Only` (`C8_MacroOrC2` + on `3m` require `is_c2_cons`)
    Plus 20-seed `RS` controls on `C8_Final_ExemptStrongBar`, `C8_MacroOrC2`, `C8_MacroOrC2_3mC2Only`,
    and `SharedK1` combined portfolio check (`V2_Only` vs `V2 + Non-V2` of each V3 candidate).

  Part B (Paired Fat-Tail Defensive Exit `E3_PeakRejectTight` on `C8_MacroOrC2`):
    Compares `StepBE_No48` vs `StepBE_E3` vs `StepBE_E3_C2Only` and
    `Wait3R_No48` vs `Wait3R_E3` vs `Wait3R_E3_C2Only` on `All_10TF`, `Focus_5m_120m`, and `TF_3m`.

  Strictly read-only on `v3_unified.py`, `single_ma_s_fsm/v1.py`, `consolidation_breakout_fsm/v1.py`,
  `scurve_traj_river/v1.py`, `Run 196 V2`, `live_monitor/`, `Val_Pre2025`, and `MT4` (`Val_Look=0, MT4_Look=0`).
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

RUN_ID = 222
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
from quant_lib.exits.scurve_traj_river import v1 as e3_mod  # noqa: E402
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
E3_ALL_EXITS: Tuple[str, ...] = (
    "StepBE_No48",
    "StepBE_E3",
    "StepBE_E3_C2Only",
    "Wait3R_No48",
    "Wait3R_E3",
    "Wait3R_E3_C2Only",
)

PART_A_POLICIES: Tuple[str, ...] = (
    "C8_Final",
    "C8_Final_ExemptStrongBar",
    "C8_Final_NoBar",
    "C8_MacroOrC2",
    "C8_MacroOrC2_3mC2Only",
)
PART_A_DISPLAY: Tuple[str, ...] = ("V2_All_Union",) + PART_A_POLICIES
RS_POLICIES: Tuple[str, ...] = (
    "C8_Final_ExemptStrongBar",
    "C8_MacroOrC2",
    "C8_MacroOrC2_3mC2Only",
)

PORTFOLIO_SCOPES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("All_10TF", ALL_10TFS),
    ("All_9TF", ALL_9TFS),
    ("Focus_5m_120m", FOCUS_5_120),
    ("Focus_3m_120m", FOCUS_3_120),
)
PORTFOLIO_MODELS: Tuple[Tuple[str, str | None], ...] = (
    ("V2_Only", None),
    ("V2_Plus_C8Exempt_NonV2", "C8_Final_ExemptStrongBar"),
    ("V2_Plus_C8MacroOrC2_NonV2", "C8_MacroOrC2"),
    ("V2_Plus_C8MacroOrC2_3mC2_NonV2", "C8_MacroOrC2_3mC2Only"),
)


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


def _passes_c8_nobar_superset(feats: Dict[str, Any], tf: str, macro_pos: str, wave_causal: int) -> bool:
    keep = (float(feats["m_keep_ratio"]) >= 0.55) and (float(feats["ut_m_j"]) >= 0.35)
    fresh_arc_imp = bool(feats["is_a2l_m"]) and (float(feats["ut_m_j"]) >= 0.70) and (float(feats["bar_body_atr"]) >= 0.60)
    slow_align = bool(feats["triad_aligned"]) and (float(feats["ut_s_j"]) >= 0.15)
    c8_nobar = slow_align and keep and ((float(feats["u_max_sp"]) >= 1.25) or fresh_arc_imp)
    no_cm_intraday = not (tf in INTRADAY_TFS and macro_pos == "CounterMacro")
    macro_wave1 = (tf not in MACRO_TFS) or (int(wave_causal) <= 1)
    return bool(c8_nobar and no_cm_intraday and macro_wave1)


def _passes_part_a(rec: Dict[str, Any], policy: str) -> bool:
    feats = rec["feats"]
    tf = str(rec["tf"])
    mpos = str(rec["macro_pos"])
    is_c2 = bool(rec["is_c2_cons"])
    body = float(feats["bar_body_atr"])
    u_max_sp = float(feats["u_max_sp"])
    ut_m_j = float(feats["ut_m_j"])

    bar_std = body >= 0.30
    bar_exempt = bar_std or (u_max_sp >= 1.50 and ut_m_j >= 0.70)

    if policy == "C8_Final":
        return bar_std
    if policy == "C8_Final_ExemptStrongBar":
        return bar_exempt
    if policy == "C8_Final_NoBar":
        return True
    if policy == "C8_MacroOrC2":
        return bar_exempt and ((tf not in INTRADAY_TFS) or (mpos == "WithMacroTrend") or is_c2)
    if policy == "C8_MacroOrC2_3mC2Only":
        return bar_exempt and ((tf not in INTRADAY_TFS) or (mpos == "WithMacroTrend") or is_c2) and (tf != "3m" or is_c2)
    raise ValueError(f"Unknown policy={policy!r}")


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
        t0_v = max(0, int(ev.get("t0", tpk_v)))
        feats = r219._extract_features(ctx_mp, ev)
        mpos = r219._classify_macro_pos(ch, j_hit, side)

        wave_arr = s_fsm.scan_single_ma_s_fsm(ctx_mp, 10)[side]["wave_num"]
        wave_causal = int(np.max(wave_arr[max(0, j_hit - 2) : j_hit + 1]))
        c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, j_hit, side=side)
        is_c2 = bool(c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE and c_info["same_dir"] and c_info["cons_len"] >= 10)
        sup_ok = _passes_c8_nobar_superset(feats, tf, mpos, wave_causal)

        rec_tmp = {"tf": tf, "macro_pos": mpos, "wave_causal": wave_causal, "is_c2_cons": is_c2, "feats": feats}
        pol_pass = {p: bool(sup_ok and _passes_part_a(rec_tmp, p)) for p in PART_A_POLICIES}

        sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_hit, side, tick)
        ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_hit, side, sl_v, rk_v)
        ectx = e3_mod.precompute_exit_context(o, h, l, c, side, tick=tick, f=10, m=20)
        s1_pk = float(np.max(h[t0_v : j_hit + 1])) if side == 1 else float(np.min(l[t0_v : j_hit + 1]))
        ex_e3_sb = e3_mod.simulate_traj_river_exit_causal(ectx, j_hit, len(sub) - 1, side, sl_v, rk_v, s1_pk, cost_info, times_c, tf=tf, scale_f=10, base_exit_mode="StepBE_No48", policy="E3_PeakRejectTight")
        ex_e3_w3 = e3_mod.simulate_traj_river_exit_causal(ectx, j_hit, len(sub) - 1, side, sl_v, rk_v, s1_pk, cost_info, times_c, tf=tf, scale_f=10, base_exit_mode="Wait3R_No48", policy="E3_PeakRejectTight")

        ex_map = {
            "StepBE_No48": ex_std["StepBE_No48"],
            "StepBE_E3": ex_e3_sb,
            "Wait3R_No48": ex_std["Wait3R_No48"],
            "Wait3R_E3": ex_e3_w3,
        }
        exits_summary = {
            ek: {
                "exit_bar": int(int(d["exit_idx"]) + off),
                "bars_held": int(int(d["exit_idx"]) - j_hit),
                "net_2t_r": round(float(d["net_2t_r"]), 3),
                "reason": str(d.get("exit_reason", "")),
            }
            for ek, d in ex_map.items()
        }

        out.append({
            "sample_id": sid,
            "sym": sym,
            "tf": tf,
            "j_hit": int(j_hit + off),
            "dj": int(j_hit - j0s),
            "macro_pos": mpos,
            "wave_causal": wave_causal,
            "u_max_sp": round(float(feats["u_max_sp"]), 3),
            "ut_m_j": round(float(feats["ut_m_j"]), 3),
            "bar_body_atr": round(float(feats["bar_body_atr"]), 3),
            "cons_state": str(c_info["state"]),
            "is_c2_cons": is_c2,
            "policy_pass": pol_pass,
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
        "c8_nobar_records": [],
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

    # 2. Scan V3b_RoleAndBar -> dedup across 3 triads FIRST (matching Run 219/221), then filter C8_NoBar_Base superset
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
    ectx_cache: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
    c8_nobar_union: List[Dict[str, Any]] = []

    for raw in v3_union:
        ev = raw["ev"]
        j_v = int(raw["j"])
        sd_v = int(raw["side"])
        sl_v = float(raw["sl"])
        rk_v = float(raw["risk"])
        feats = r219._extract_features(ctx_mp, ev)
        mpos = r219._classify_macro_pos(ch, j_v, sd_v)

        f_p = int(ev["f"])
        m_p = int(ev["m"])
        wave_arr = fsm_by_f[f_p][sd_v]["wave_num"]
        wave_causal = int(np.max(wave_arr[max(0, j_v - 2) : j_v + 1]))
        if not _passes_c8_nobar_superset(feats, tf, mpos, wave_causal):
            continue

        c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, j_v, side=sd_v)
        is_c2_cons = bool(
            c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE
            and c_info["same_dir"]
            and int(c_info["cons_len"]) >= 10
        )

        ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)

        # Simulate E3_PeakRejectTight on C8_MacroOrC2 trades (always compute on superset or lazily when C8_MacroOrC2 passes)
        exits_dict: Dict[str, Dict[str, Any]] = {ek: _slim_exit(ex_std[ek], j_v) for ek in PRIMARY_EXITS}
        rec_stub = {"tf": tf, "macro_pos": mpos, "is_c2_cons": is_c2_cons, "feats": feats}
        if _passes_part_a(rec_stub, "C8_MacroOrC2"):
            ec_key = (f_p, m_p, sd_v)
            if ec_key not in ectx_cache:
                ectx_cache[ec_key] = e3_mod.precompute_exit_context(o, h, l, c, sd_v, tick=tick, f=f_p, m=m_p)
            ectx = ectx_cache[ec_key]
            t0_v = max(0, int(ev.get("t0", int(ev["t_pk"]))))
            s1_pk = float(np.max(h[t0_v : j_v + 1])) if sd_v == 1 else float(np.min(l[t0_v : j_v + 1]))
            e3_sb = e3_mod.simulate_traj_river_exit_causal(ectx, j_v, n - 1, sd_v, sl_v, rk_v, s1_pk, cost_info, times_c, tf=tf, scale_f=f_p, base_exit_mode="StepBE_No48", policy="E3_PeakRejectTight")
            e3_w3 = e3_mod.simulate_traj_river_exit_causal(ectx, j_v, n - 1, sd_v, sl_v, rk_v, s1_pk, cost_info, times_c, tf=tf, scale_f=f_p, base_exit_mode="Wait3R_No48", policy="E3_PeakRejectTight")
            exits_dict["StepBE_E3"] = _slim_exit(e3_sb, j_v)
            exits_dict["Wait3R_E3"] = _slim_exit(e3_w3, j_v)
            exits_dict["StepBE_E3_C2Only"] = exits_dict["StepBE_E3"] if is_c2_cons else exits_dict["StepBE_No48"]
            exits_dict["Wait3R_E3_C2Only"] = exits_dict["Wait3R_E3"] if is_c2_cons else exits_dict["Wait3R_No48"]

        c8_nobar_union.append({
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
            "near_v2": any((j_v + dj, sd_v) in v2_points for dj in range(-2, 3)),
            "feats": feats,
            "exits": exits_dict,
        })

    # 3. 20-seed RS controls for RS_POLICIES
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if valid_hi > valid_lo:
        for pol in RS_POLICIES:
            sub_p = [r for r in c8_nobar_union if _passes_part_a(r, pol)]
            if not sub_p:
                continue
            risk_pool = [r["risk"] for r in sub_p]
            side_pool = [r["side"] for r in sub_p]
            n_u = len(sub_p)
            rs_agg[pol] = {ek: [] for ek in PRIMARY_EXITS}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r222|{sym}|{tf}|{pol}|{seed_i}".encode()).hexdigest()[:8], 16)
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
        "c8_nobar_records": c8_nobar_union,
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
        f"# Run {RUN_ID}：`S-0584` 救回 + `C8_MacroOrC2` 压频 + `V2+V3` 组合与 `E3` 防守配对（含 `3m`）",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m` + `5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损，双成本（`D-57` & `2t`）。",
        f"- **P0 校验**：`v3_unified_sha12={p0['v3_unified_sha12']}`, `s_fsm_sha12={p0['s_fsm_sha12']}`, `cons_fsm_sha12={p0['cons_fsm_sha12']}`, `v2_sha12={p0['v2_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `C8_Final` 与 Run 221 复现 `0` 差 `True`。",
        f"- **核心裁定**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. 三样本走查（`S-0744`、`S-0584`、`S-0746`）",
        "",
        "| 样本 (`sym tf`) | `j_hit (dj)` | `u_max_sp / ut_m / body` | `macro_pos` / `wave` | `cons_state` (`is_C2`) | `Final / Exempt / NoBar / MacroOrC2 / 3mC2` | `StepBE_No48` | `StepBE_E3` | `Wait3R_No48` | `Wait3R_E3` |",
        "|---|---:|---|---|---:|---|---|---|---|---|",
    ]
    for sr in res["samples"]:
        pp = sr["policy_pass"]
        pstr = " / ".join(f"`{pp[p]}`" for p in PART_A_POLICIES)
        ex = sr["exits"]
        def _fx(k: str) -> str:
            d = ex[k]
            return f"{d['exit_bar']} / {d['bars_held']}b / {d['net_2t_r']:+.2f}R (`{d['reason']}`)"
        lines.append(
            f"| `{sr['sample_id'].split('/')[-1]}` (`{sr['sym']} {sr['tf']}`) | {sr['j_hit']} ({sr['dj']:+d}) | "
            f"{sr['u_max_sp']:.3f} / {sr['ut_m_j']:.3f} / {sr['bar_body_atr']:.3f} | `{sr['macro_pos']}` / {sr['wave_causal']} | "
            f"`{sr['cons_state']}` (`{sr['is_c2_cons']}`) | {pstr} | "
            f"{_fx('StepBE_No48')} | {_fx('StepBE_E3')} | {_fx('Wait3R_No48')} | {_fx('Wait3R_E3')} |"
        )

    lines.extend(["", "## 2. Part A · `S-0584` 救回与 `C8_MacroOrC2` 压频（固定 `StepBE_No48 / Wait3R_No48`）"])
    for sc_lbl, _ in SCOPES:
        lines.extend(["", f"### 2.{sc_lbl}"])
        for ek in PRIMARY_EXITS:
            lines.extend(["", f"#### `{sc_lbl}` · `{ek}`", ""])
            _render_part_a_table(lines, res["part_a"][sc_lbl], ek)

    lines.extend(["", "## 3. Part A2 · `V2 + V3 Non-V2` 跨周期排他锁 `SharedK1` 组合实测"])
    for sc_lbl, _ in PORTFOLIO_SCOPES:
        lines.extend(["", f"### 3.{sc_lbl}"])
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"#### 组合 `SharedK1`：`{sc_lbl}` · `{ek}`",
                "",
                "| 组合配方 | `ShK1 N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`Δ vs V2` / `均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` |",
                "|---|---:|---|---|---|",
            ])
            pm = res["portfolio_shk1"][sc_lbl][ek]
            for m_lbl, _ in PORTFOLIO_MODELS:
                s = pm[m_lbl]
                lines.append(
                    f"| `{m_lbl}` | {s['n']} ({s['wr_2t_pct']}%) | {s['sum_d57_r']:+.2f}R ({s['eq15_d57_pct']:+.2f}%) | "
                    f"{s['sum_2t_r']:+.2f}R ({s['delta_vs_v2_2t_r']:+.2f}R / {s['avg_2t_r']:+.4f} / {s['max_dd_2t_r']:.2f}R / {s['eq15_2t_pct']:+.2f}% / {s['pf_2t']:.2f}) | "
                    f"{s['h1_sum_2t']:+.2f} / {s['h2_sum_2t']:+.2f} |"
                )

    lines.extend(["", "## 4. Part B · `C8_MacroOrC2` 上 `E3_PeakRejectTight` 肥尾保护出场配对"])
    for sc_lbl in ("All_10TF", "Focus_5m_120m", "TF_3m"):
        lines.extend(["", f"### 4.{sc_lbl}"])
        for grp_lbl, ek_list in (
            ("StepBE + E3 组", ("StepBE_No48", "StepBE_E3", "StepBE_E3_C2Only")),
            ("Wait3R + E3 组", ("Wait3R_No48", "Wait3R_E3", "Wait3R_E3_C2Only")),
        ):
            lines.extend([
                "",
                f"#### `{sc_lbl}` · `{grp_lbl}`",
                "",
                "| 出场方案 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`Δ vs 基线` / `均R` / `DD` / `Eq15%` / `PF`) | `均持仓` | `ShK1 N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---|---:|---|",
            ])
            eb = res["part_b_e3"][sc_lbl]
            for ek in ek_list:
                ind = eb[ek]["ind"]
                sh = eb[ek]["shk1"]
                lines.append(
                    f"| `{ek}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
                    f"{ind['sum_2t_r']:+.2f}R ({ind['delta_vs_base_2t_r']:+.2f}R / {ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                    f"{ind['avg_bars_held']:.1f}b | {sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    samples_info = inspect_samples(cost_table)

    tasks = [(sym, tf, cost_table) for tf in ALL_10TFS for sym in UNIVERSE_15]
    v2_all_recs: List[Dict[str, Any]] = []
    c8_nobar_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym = str(w["sym"])
            tf = str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            v2_all_recs.extend(w["v2_records"])
            c8_nobar_recs.extend(w["c8_nobar_records"])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]

    bars_by_scope = {sc_lbl: sum(bars_by_tf[tf] for tf in tfs) for sc_lbl, tfs in SCOPES}

    # Part A
    part_a_recs: Dict[str, List[Dict[str, Any]]] = {"V2_All_Union": v2_all_recs}
    for pol in PART_A_POLICIES:
        part_a_recs[pol] = [r for r in c8_nobar_recs if _passes_part_a(r, pol)]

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

    # P0 reproducibility assertion against Run 221 C8_Final
    cf_sb = part_a["All_10TF"]["C8_Final"]["StepBE_No48"]["ind"]
    cf_w3 = part_a["All_10TF"]["C8_Final"]["Wait3R_No48"]["ind"]
    assert cf_sb["n"] == 7972 and abs(float(cf_sb["sum_2t_r"]) - 677.06) < 0.02, f"Run 221 C8_Final StepBE mismatch: {cf_sb}"
    assert cf_w3["n"] == 6555 and abs(float(cf_w3["sum_2t_r"]) - 805.40) < 0.02, f"Run 221 C8_Final Wait3R mismatch: {cf_w3}"

    # Part A2: Combined Portfolio SharedK1 (V2 + Non-V2 of V3 candidate)
    portfolio_shk1: Dict[str, Any] = {}
    for sc_lbl, tfs in PORTFOLIO_SCOPES:
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        v2_sub = [r for r in v2_all_recs if r["tf"] in tf_set]
        portfolio_shk1[sc_lbl] = {}
        for ek in PRIMARY_EXITS:
            portfolio_shk1[sc_lbl][ek] = {}
            v2_sum = None
            for m_lbl, pol_name in PORTFOLIO_MODELS:
                if pol_name is None:
                    comb = v2_sub
                else:
                    non_v2_sub = [r for r in part_a_recs[pol_name] if r["tf"] in tf_set and (not bool(r["near_v2"]))]
                    comb = v2_sub + non_v2_sub
                kept_sh = r189._k1_filter_shared_cross_tf(comb, ek)
                met = r189._compute_metrics(kept_sh, ek, tb)
                if v2_sum is None:
                    v2_sum = float(met["sum_2t_r"])
                met["delta_vs_v2_2t_r"] = round(float(met["sum_2t_r"]) - v2_sum, 2)
                portfolio_shk1[sc_lbl][ek][m_lbl] = met

    # Part B: Paired E3_PeakRejectTight on C8_MacroOrC2
    moc2_recs = part_a_recs["C8_MacroOrC2"]
    part_b_e3: Dict[str, Any] = {}
    for sc_lbl, tfs in (("All_10TF", ALL_10TFS), ("Focus_5m_120m", FOCUS_5_120), ("TF_3m", ("3m",))):
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        sub = [r for r in moc2_recs if r["tf"] in tf_set]
        part_b_e3[sc_lbl] = {}
        for ek in E3_ALL_EXITS:
            ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
            sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
            ind_m = _enrich_metrics(ind_kept, ek, tb, rs_cell_map, "C8_MacroOrC2", tfs, attach_rs=False)
            base_ek = "StepBE_No48" if ek.startswith("StepBE_") else "Wait3R_No48"
            base_sum = float(ind_m["sum_2t_r"]) if ek == base_ek else float(part_b_e3[sc_lbl][base_ek]["ind"]["sum_2t_r"])
            ind_m["delta_vs_base_2t_r"] = round(float(ind_m["sum_2t_r"]) - base_sum, 2)
            part_b_e3[sc_lbl][ek] = {
                "ind": ind_m,
                "shk1": _enrich_metrics(sh_kept, ek, tb, rs_cell_map, "C8_MacroOrC2", tfs, attach_rs=False),
            }

    ce_w3 = part_a["All_10TF"]["C8_Final_ExemptStrongBar"]["Wait3R_No48"]["ind"]
    cm_sb = part_a["All_10TF"]["C8_MacroOrC2"]["StepBE_No48"]["ind"]
    cm_sb_sh = part_a["All_10TF"]["C8_MacroOrC2"]["StepBE_No48"]["shk1"]
    cm_w3 = part_a["All_10TF"]["C8_MacroOrC2"]["Wait3R_No48"]["ind"]
    cm_w3_sh = part_a["All_10TF"]["C8_MacroOrC2"]["Wait3R_No48"]["shk1"]
    c3_w3 = part_a["All_10TF"]["C8_MacroOrC2_3mC2Only"]["Wait3R_No48"]["ind"]
    pv2_w3 = portfolio_shk1["All_10TF"]["Wait3R_No48"]["V2_Only"]
    pm_w3 = portfolio_shk1["All_10TF"]["Wait3R_No48"]["V2_Plus_C8MacroOrC2_NonV2"]
    e3_w3_ind = part_b_e3["All_10TF"]["Wait3R_E3"]["ind"]
    e3_sb_ind = part_b_e3["All_10TF"]["StepBE_E3"]["ind"]

    v_status = (
        "V3_COMPRESSION_BREAKTHROUGH"
        if (cm_w3["n"] <= 4800 and cm_w3["avg_2t_r"] >= 0.15 and pm_w3["delta_vs_v2_2t_r"] > 0.0)
        else "C8_MACRO_OR_C2_PROGRESS"
    )

    verdict = {
        "status": v_status,
        "summary": (
            f"All_10TF Part A: C8_Final_ExemptStrongBar Wait3R={ce_w3['n']}t/{ce_w3['sum_2t_r']:+.2f}R (均R {ce_w3['avg_2t_r']:+.4f}, Eq15 {ce_w3['eq15_2t_pct']:+.2f}%, z={ce_w3['z_2t']:+.2f}); "
            f"C8_MacroOrC2 StepBE={cm_sb['n']}t/{cm_sb['sum_2t_r']:+.2f}R (均R {cm_sb['avg_2t_r']:+.4f}, Eq15 {cm_sb['eq15_2t_pct']:+.2f}%, z={cm_sb['z_2t']:+.2f}, ShK1={cm_sb_sh['sum_2t_r']:+.2f}R) | "
            f"Wait3R={cm_w3['n']}t/{cm_w3['sum_2t_r']:+.2f}R (均R {cm_w3['avg_2t_r']:+.4f}, Eq15 {cm_w3['eq15_2t_pct']:+.2f}%, z={cm_w3['z_2t']:+.2f}, ShK1={cm_w3_sh['sum_2t_r']:+.2f}R); "
            f"C8_MacroOrC2_3mC2Only Wait3R={c3_w3['n']}t/{c3_w3['sum_2t_r']:+.2f}R (均R {c3_w3['avg_2t_r']:+.4f}, Eq15 {c3_w3['eq15_2t_pct']:+.2f}%, z={c3_w3['z_2t']:+.2f}); "
            f"Portfolio Wait3R ShK1: V2_Only={pv2_w3['sum_2t_r']:+.2f}R vs V2+C8MacroOrC2={pm_w3['sum_2t_r']:+.2f}R (Δ={pm_w3['delta_vs_v2_2t_r']:+.2f}R); "
            f"Part B E3 on C8_MacroOrC2: StepBE_E3={e3_sb_ind['sum_2t_r']:+.2f}R (Δ={e3_sb_ind['delta_vs_base_2t_r']:+.2f}R), Wait3R_E3={e3_w3_ind['sum_2t_r']:+.2f}R (Δ={e3_w3_ind['delta_vs_base_2t_r']:+.2f}R)"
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
            "headers": [-12, 0, 0.30, 0.50, 0.70, 1, 1.50, 2, 3, 4, 5, 8, 9, 10, 15, 20, 35, 48, 57, 60, 120, 196, 219, 221, 222, 240, 584, 744, 746],
        },
        "samples": samples_info,
        "bars_by_tf": dict(bars_by_tf),
        "bars_by_scope": bars_by_scope,
        "verdict": verdict,
        "part_a": part_a,
        "portfolio_shk1": portfolio_shk1,
        "part_b_e3": part_b_e3,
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
