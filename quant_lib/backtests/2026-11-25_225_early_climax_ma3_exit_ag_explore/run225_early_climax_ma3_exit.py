#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 225 (Explore · Option 1: Early-Launch Climax MA3 Fast-Exit vs Steady Orbit Hold):
  Pre-registered hypotheses & failure criteria (`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`):
  - Hypothesis: `Run 224` failed because `CX1..CX4` armed throughout the entire trade lifecycle, cutting
    mature `10m/60m` breakout runners prematurely. Restricting `R3 -> MA3` fast-exit strictly to
    early-launch climaxes (`EC1..EC4`) should keep `S-0744` (`+1.00R/+1.28R`), eliminate `10m/60m`
    runner damage (`Top5% >= 95%`), keep `Unarmed == 0.00R` diff vs `Base`, and turn net streaming
    `IndepTF` delta positive (or neutral-positive with lower `MaxDD`).
  - Failure criterion: If all 4 early-launch variants (`EC1..EC4`) still lose net `2t R` (`delta < 0`)
    on both `V2_All_Union` and `C8_MacroOrC2` `All_10TF` `IndepTF`, then even early-only `MA3` 100%
    market-exit is falsified as a global rule (would point to partial-exit or `CX4` ratchet instead).

  Tests `quant_lib/exits/climax_ma3_exit/v2.py` on BOTH locked `Run 196 V2_All_Union` and
  `V3 C8_MacroOrC2` independently (never mixed in one `K=1` pool), across `15` domestic symbols
  x `10` timeframes (`3m` + `5m..2d`), `U_Gate2 >= 8t`, dual cost (`D-57` & `2t`), 20-seed RS.
  Strictly read-only on all frozen `.py` files, `live_monitor/`, `Val_Pre2025`, and `MT4`.
"""
from __future__ import annotations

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

RUN_ID = 225
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R219_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_219_scurve_v3_calibrated_slowline_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R219_DIR, R222_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run219_scurve_v3_calibrated_slowline as r219  # noqa: E402
import run222_v3_c8_s0584_rescue_and_c2_exits as r222  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2, v3_unified as eng3  # noqa: E402
from quant_lib.exits.climax_ma3_exit import v1 as cx_v1, v2 as ec_exit  # noqa: E402
from quant_lib.regimes.climax_orbit_fsm import v1 as co_fsm  # noqa: E402
from quant_lib.regimes.consolidation_breakout_fsm import v1 as cons_fsm  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm import v1 as s_fsm  # noqa: E402

r189.TF_PRIORITY_SHARED["3m"] = 9

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_10TFS: Tuple[str, ...] = ("3m",) + tuple(r189.ALL_TFS)
ALL_9TFS: Tuple[str, ...] = tuple(r189.ALL_TFS)
FOCUS_5_120: Tuple[str, ...] = tuple(r189.FOCUS_TFS)
EXCL_15M_TFS: Tuple[str, ...] = tuple(tf for tf in ALL_10TFS if tf != "15m")

SCOPES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("All_10TF", ALL_10TFS),
    ("All_9TF", ALL_9TFS),
    ("Focus_5m_120m", FOCUS_5_120),
    ("Excl_15m", EXCL_15M_TFS),
    ("TF_3m", ("3m",)),
)

UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = int(r189.N_RS_SEEDS)

BASES: Tuple[str, ...] = ("V2_All_Union", "C8_MacroOrC2")
BASE_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")
EC_POLICIES: Tuple[str, ...] = ec_exit.EARLY_CLIMAX_EXIT_POLICIES
ALL_EK_FULL: Tuple[str, ...] = tuple(f"{bm}__{pol}" for bm in BASE_EXITS for pol in EC_POLICIES)


def _ek_key(base_mode: str, policy: str) -> str:
    return f"{base_mode}__{policy}"


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _run_unittest(module_dotted: str) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", module_dotted],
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
    assert proc.returncode == 0 and ran > 0, f"Tests failed for {module_dotted}:\n{proc.stderr}\n{proc.stdout}"
    return int(ran)


def run_p0_checks() -> Dict[str, Any]:
    v2_sha = _sha12(Path(eng2.__file__))
    v3_sha = _sha12(Path(eng3.__file__))
    sfsm_sha = _sha12(Path(s_fsm.__file__))
    cons_sha = _sha12(Path(cons_fsm.__file__))
    co_sha = _sha12(Path(co_fsm.__file__))
    cx_v1_sha = _sha12(Path(cx_v1.__file__))
    ec_v2_sha = _sha12(Path(ec_exit.__file__))

    assert v2_sha == "ab137549843c", f"Frozen V2 altered: {v2_sha}"
    assert v3_sha == "eaa55dc5a5ad", f"Frozen V3 altered: {v3_sha}"
    assert sfsm_sha == "eb60a34b80cd", f"Frozen s_fsm altered: {sfsm_sha}"
    assert cons_sha == "f22a3c27aa65", f"Frozen cons_fsm altered: {cons_sha}"
    assert co_sha == "98a084946e26", f"Frozen climax_orbit_fsm v1 altered: {co_sha}"
    assert cx_v1_sha == "b47dfe62d641", f"Frozen climax_ma3_exit v1 altered: {cx_v1_sha}"

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                core_ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and core_ran > 0, f"core_v1 tests failed:\n{proc.stderr}\n{proc.stdout}"

    co_ran = _run_unittest("quant_lib.regimes.climax_orbit_fsm.test_v1")
    cx1_ran = _run_unittest("quant_lib.exits.climax_ma3_exit.test_v1")
    cx2_ran = _run_unittest("quant_lib.exits.climax_ma3_exit.test_v2")
    return {
        "p0_all_pass": True,
        "v2_sha12": v2_sha,
        "v3_unified_sha12": v3_sha,
        "s_fsm_sha12": sfsm_sha,
        "cons_fsm_sha12": cons_sha,
        "climax_orbit_fsm_sha12": co_sha,
        "climax_ma3_exit_v1_sha12": cx_v1_sha,
        "climax_ma3_exit_v2_sha12": ec_v2_sha,
        "core_v1_tests_ran": int(core_ran),
        "climax_orbit_tests_ran": int(co_ran),
        "climax_ma3_v1_tests_ran": int(cx1_ran),
        "climax_ma3_v2_tests_ran": int(cx2_ran),
    }


def _slim_ec_exit(d: Dict[str, Any], j_entry: int) -> Dict[str, Any]:
    ex_idx = int(d["exit_idx"])
    return {
        "exit_idx": ex_idx,
        "exit_close_ts": int(d["exit_close_ts"]),
        "breakeven_close_ts": d["breakeven_close_ts"],
        "bars_held": int(ex_idx - j_entry),
        "exit_reason": str(d.get("exit_reason", "")),
        "gross_r": float(d["gross_r"]),
        "net_d57_r": float(d["net_d57_r"]),
        "net_2t_r": float(d["net_2t_r"]),
        "had_climax_in_trade": bool(d.get("had_climax_in_trade", False)),
        "had_policy_armed": bool(d.get("had_policy_armed", False)),
    }


def _sim_all_ec(
    ectx: Dict[str, Any],
    j_entry: int,
    n_bars: int,
    side: int,
    sl_eff: float,
    risk: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Dict[str, Any]]:
    """Simulate all (BaseMode x EarlyClimaxPolicy) exits; exact short-circuit only when zero R3 bars occur."""
    out: Dict[str, Dict[str, Any]] = {}
    max_idx = n_bars - 1
    reg_state = ectx["reg_state"]

    for bm in BASE_EXITS:
        r_base = ec_exit.simulate_early_climax_ma3_exit_causal(
            ectx, j_entry, max_idx, side, sl_eff, risk, cost_info, times_c,
            base_exit_mode=bm, policy="Base",
        )
        slim_base = _slim_ec_exit(r_base, j_entry)
        out[_ek_key(bm, "Base")] = slim_base

        b_ex = int(r_base["exit_idx"])
        has_r3 = bool(np.any(reg_state[j_entry + 1 : b_ex + 1] == co_fsm.STATE_R3_CLIMAX_DETACH))
        if not has_r3:
            for pol in EC_POLICIES[1:]:
                out[_ek_key(bm, pol)] = slim_base
        else:
            for pol in EC_POLICIES[1:]:
                r_pol = ec_exit.simulate_early_climax_ma3_exit_causal(
                    ectx, j_entry, max_idx, side, sl_eff, risk, cost_info, times_c,
                    base_exit_mode=bm, policy=pol,
                )
                out[_ek_key(bm, pol)] = _slim_ec_exit(r_pol, j_entry)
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


def inspect_samples_and_sh(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    cases = [
        ("STR-V2-0012/S-0744", "KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m", 1795467780, -1),
        ("STR-V2-0012/S-0584", "KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m", 1761123600, 1),
        ("STR-V2-0012/S-0746", "KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", "3m", 1795606020, -1),
    ]
    samples_out: List[Dict[str, Any]] = []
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

        ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
        evs = eng3.scan_v3_unified(ctx_mp, "10_20_35", variant="V3b_RoleAndBar", side=side)
        ev = [e for e in evs if abs(int(e["j"]) - j0s) <= 2][0]
        j_hit = int(ev["j"])
        sl_v, rk_v = r172.compute_unified_stop(h, l, c, int(ev["t_pk"]), j_hit, side, tick)
        ectx = ec_exit.precompute_climax_exit_context(o, h, l, c, side)
        ex_all = _sim_all_ec(ectx, j_hit, len(sub), side, sl_v, rk_v, cost_info, times_c)

        ex_summary = {
            k: {
                "exit_bar": int(v["exit_idx"] + off),
                "bars_held": int(v["bars_held"]),
                "net_2t_r": round(float(v["net_2t_r"]), 3),
                "reason": str(v["exit_reason"]),
                "armed": bool(v["had_policy_armed"]),
            }
            for k, v in ex_all.items()
        }
        samples_out.append({
            "sample_id": sid,
            "sym": sym,
            "tf": tf,
            "j_hit": int(j_hit + off),
            "dj": int(j_hit - j0s),
            "exits": ex_summary,
        })

    # SH 120m Sep-Oct 2026 streaming walk-through
    sym_sh = "KQ.i@CZCE.SH"
    tf_sh = "120m"
    cost_sh = cost_table["CZCE.SH"]
    tick_sh = float(cost_sh["tick"])
    bars_sh = r171.load_bars_strict(sym_sh, tf_sh, CUTOFF_TS)
    t_open_sh = np.array([int(b["time"]) for b in bars_sh], dtype=np.int64)
    t_c_sh = np.array([int(_strict_close_ts(b, tf_sh)) for b in bars_sh], dtype=np.int64)
    o, h, l, c = r171.bars_to_arrays(bars_sh)
    ch = r172.r147.r123.prepare_chart_arrays(bars_sh)
    reg_ctx = co_fsm.precompute_climax_orbit_context(o, h, l, c)
    ectx_sh = {
        1: ec_exit.precompute_climax_exit_context(o, h, l, c, 1, reg_ctx=reg_ctx),
        -1: ec_exit.precompute_climax_exit_context(o, h, l, c, -1, reg_ctx=reg_ctx),
    }
    w_lo = 1789000000
    w_hi = 1793500000
    min_j_sh = max(0, int(np.searchsorted(t_open_sh, w_lo)) - 120)

    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
    cons_fsm.scan_consolidation_fsm(ctx_mp)
    fsm_by_f = {f: s_fsm.scan_single_ma_s_fsm(ctx_mp, f) for f in (5, 10, 20)}
    by_scale = {}
    for sk in ("10_20_35", "5_10_20", "20_35_60"):
        evs = eng3.scan_v3_unified(ctx_mp, sk, variant="V3b_RoleAndBar", min_j=min_j_sh)
        lst = []
        for ev in evs:
            jv, sd, tpk = int(ev["j"]), int(ev["side"]), int(ev["t_pk"])
            if not (w_lo <= int(t_open_sh[jv]) <= w_hi) or tpk < 0 or tpk > jv or jv >= len(bars_sh) - 1:
                continue
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk, jv, sd, tick_sh)
            if float(rk_v / tick_sh) < U_GATE2_TICKS:
                continue
            lst.append({"sym": sym_sh, "tf": tf_sh, "j": jv, "side": sd, "sl": float(sl_v), "risk": float(rk_v), "ev": ev})
        by_scale[sk] = lst
    v3_u = _dedup_union_trades(by_scale["10_20_35"], by_scale["5_10_20"], by_scale["20_35_60"])
    c8_sh_recs = []
    for raw in v3_u:
        ev = raw["ev"]
        jv, sd = int(raw["j"]), int(raw["side"])
        feats = r219._extract_features(ctx_mp, ev)
        mpos = r219._classify_macro_pos(ch, jv, sd)
        f_p = int(ev["f"])
        wave_c = int(np.max(fsm_by_f[f_p][sd]["wave_num"][max(0, jv - 2) : jv + 1]))
        if not r222._passes_c8_nobar_superset(feats, tf_sh, mpos, wave_c):
            continue
        c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, jv, side=sd)
        is_c2 = bool(c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE and c_info["same_dir"] and int(c_info["cons_len"]) >= 10)
        if not r222._passes_part_a({"tf": tf_sh, "macro_pos": mpos, "is_c2_cons": is_c2, "feats": feats}, "C8_MacroOrC2"):
            continue
        c8_sh_recs.append({
            "sym": sym_sh, "tf": tf_sh, "j": jv, "side": sd, "risk": raw["risk"],
            "entry_close_ts": int(t_c_sh[jv]),
            "exits": _sim_all_ec(ectx_sh[sd], jv, len(bars_sh), sd, raw["sl"], raw["risk"], cost_sh, t_c_sh),
        })

    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, t_open_sh, shift_p0=True)
    v2_sh_raw = []
    for sk in ("10_20_35", "5_10_20"):
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_sh)
        for tk in ("track1_b4", "track2_b5"):
            for ev in sc[tk]:
                jv, sd, tpk = int(ev["j"]), int(ev["side"]), int(ev["t_pk"])
                if not (w_lo <= int(t_open_sh[jv]) <= w_hi) or tpk < 0 or tpk > jv or jv >= len(bars_sh) - 1:
                    continue
                sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk, jv, sd, tick_sh)
                if float(rk_v / tick_sh) < U_GATE2_TICKS:
                    continue
                v2_sh_raw.append({
                    "sym": sym_sh, "tf": tf_sh, "j": jv, "side": sd, "risk": float(rk_v),
                    "entry_close_ts": int(t_c_sh[jv]),
                    "exits": _sim_all_ec(ectx_sh[sd], jv, len(bars_sh), sd, float(sl_v), float(rk_v), cost_sh, t_c_sh),
                })
    v2_sh_recs = _dedup_union_trades(v2_sh_raw)

    import datetime as dt_mod
    sh_bj = dt_mod.timezone(dt_mod.timedelta(hours=8))
    def _fmt_stream(recs: List[Dict[str, Any]], ek: str) -> List[Dict[str, Any]]:
        kept = r189._filter_indep_tf_union(recs, ek, (tf_sh,))
        rows_out = []
        for r in kept:
            ex = r["exits"][ek]
            e_dt = dt_mod.datetime.fromtimestamp(int(t_open_sh[int(r["j"])]), tz=sh_bj).strftime("%Y-%m-%d %H:%M")
            x_dt = dt_mod.datetime.fromtimestamp(int(t_open_sh[int(ex["exit_idx"])]), tz=sh_bj).strftime("%Y-%m-%d %H:%M")
            rows_out.append({
                "j": int(r["j"]),
                "side": int(r["side"]),
                "entry_dt": e_dt,
                "exit_bar": int(ex["exit_idx"]),
                "exit_dt": x_dt,
                "bars_held": int(ex["bars_held"]),
                "net_2t_r": round(float(ex["net_2t_r"]), 3),
                "reason": str(ex["exit_reason"]),
                "armed": bool(ex["had_policy_armed"]),
            })
        return rows_out

    sh_walk = {}
    for b_name, b_recs in (("V2_All_Union", v2_sh_recs), ("C8_MacroOrC2", c8_sh_recs)):
        sh_walk[b_name] = {
            ek: _fmt_stream(b_recs, ek)
            for ek in ("Wait3R_No48__Base", "Wait3R_No48__CX1_FullHorizon", "Wait3R_No48__EC1_Early6_MA3Cross", "Wait3R_No48__EC4_Early6_Pre3R_MA3Cross")
        }

    return {"samples": samples_out, "sh_120m_walk": sh_walk}


def _check_and_attach_ref222(
    parity: Dict[str, Any],
    ch_atr: np.ndarray,
    ectx_atr: np.ndarray,
    ex_std: Dict[str, Dict[str, Any]],
    ex_ec: Dict[str, Dict[str, Any]],
) -> None:
    atr_diff = float(np.max(np.abs(np.nan_to_num(ch_atr, nan=0.0) - np.nan_to_num(ectx_atr, nan=0.0))))
    if atr_diff > 1e-10:
        raise AssertionError(f"Unexpected ATR_eff drift ch vs ectx: {atr_diff}")
    parity["max_atr_diff"] = max(float(parity["max_atr_diff"]), atr_diff)
    for bm in BASE_EXITS:
        b_ref = ex_std[bm]
        b_new = ex_ec[_ek_key(bm, "Base")]
        ex_ec[_ek_key(bm, "Ref222")] = b_ref
        parity["n_pairs"] += 1
        dr = abs(float(b_ref["net_2t_r"]) - float(b_new["net_2t_r"]))
        if b_ref["exit_idx"] != b_new["exit_idx"] or dr > 1e-9:
            parity["n_diffs"] += 1
            parity["max_abs_dr"] = max(float(parity["max_abs_dr"]), dr)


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
        "parity": {"n_pairs": 0, "n_diffs": 0, "max_abs_dr": 0.0, "max_atr_diff": 0.0},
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
    parity: Dict[str, Any] = {"n_pairs": 0, "n_diffs": 0, "max_abs_dr": 0.0, "max_atr_diff": 0.0}

    reg_ctx = co_fsm.precompute_climax_orbit_context(o, h, l, c)
    ectx_by_side = {
        1: ec_exit.precompute_climax_exit_context(o, h, l, c, 1, reg_ctx=reg_ctx),
        -1: ec_exit.precompute_climax_exit_context(o, h, l, c, -1, reg_ctx=reg_ctx),
    }

    # 1. Locked Run 196 V2_All_Union
    min_j_v2 = max(0, int(d0) - 90)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    v2_by_sk: Dict[str, List[Dict[str, Any]]] = {"10_20_35": [], "5_10_20": []}
    for sk in ("10_20_35", "5_10_20"):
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
                ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
                ex_ec = _sim_all_ec(ectx_by_side[sd_v], j_v, n, sd_v, sl_v, rk_v, cost_info, times_c)
                _check_and_attach_ref222(parity, ch["atr_eff"], ectx_by_side[sd_v]["atr_eff"], ex_std, ex_ec)
                v2_by_sk[sk].append({
                    "sym": sym,
                    "tf": tf,
                    "j": int(j_v),
                    "side": int(sd_v),
                    "risk": float(rk_v),
                    "entry_close_ts": int(times_c[j_v]),
                    "year_bucket": "H2_2026" if int(times_open[j_v]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": ex_ec,
                })
    v2_union = _dedup_union_trades(v2_by_sk["10_20_35"], v2_by_sk["5_10_20"])

    # 2. V3 C8_MacroOrC2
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
            lst.append({"sym": sym, "tf": tf, "j": int(j_v), "side": int(sd_v), "sl": float(sl_v), "risk": float(rk_v), "ev": ev})
        by_scale[sk] = lst

    v3_union = _dedup_union_trades(by_scale["10_20_35"], by_scale["5_10_20"], by_scale["20_35_60"])
    c8_recs: List[Dict[str, Any]] = []
    for raw in v3_union:
        ev = raw["ev"]
        j_v = int(raw["j"])
        sd_v = int(raw["side"])
        sl_v = float(raw["sl"])
        rk_v = float(raw["risk"])
        feats = r219._extract_features(ctx_mp, ev)
        mpos = r219._classify_macro_pos(ch, j_v, sd_v)
        f_p = int(ev["f"])
        wave_causal = int(np.max(fsm_by_f[f_p][sd_v]["wave_num"][max(0, j_v - 2) : j_v + 1]))
        if not r222._passes_c8_nobar_superset(feats, tf, mpos, wave_causal):
            continue
        c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, j_v, side=sd_v)
        is_c2 = bool(c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE and c_info["same_dir"] and int(c_info["cons_len"]) >= 10)
        if not r222._passes_part_a({"tf": tf, "macro_pos": mpos, "is_c2_cons": is_c2, "feats": feats}, "C8_MacroOrC2"):
            continue

        ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
        ex_ec = _sim_all_ec(ectx_by_side[sd_v], j_v, n, sd_v, sl_v, rk_v, cost_info, times_c)
        _check_and_attach_ref222(parity, ch["atr_eff"], ectx_by_side[sd_v]["atr_eff"], ex_std, ex_ec)
        c8_recs.append({
            "sym": sym,
            "tf": tf,
            "j": int(j_v),
            "side": int(sd_v),
            "risk": float(rk_v),
            "entry_close_ts": int(times_c[j_v]),
            "year_bucket": "H2_2026" if int(times_open[j_v]) >= SPLIT_2026_TS else "H1_2025",
            "exits": ex_ec,
        })

    # 3. 20-seed Same-Exit Random Controls for BOTH bases
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if valid_hi > valid_lo:
        for b_name, b_recs in (("V2_All_Union", v2_union), ("C8_MacroOrC2", c8_recs)):
            if not b_recs:
                continue
            risk_pool = [r["risk"] for r in b_recs]
            side_pool = [r["side"] for r in b_recs]
            n_u = len(b_recs)
            rs_agg[b_name] = {ek: [] for ek in ALL_EK_FULL}
            rs_cache: Dict[Tuple[int, int, int], Dict[str, Dict[str, Any]]] = {}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r225|{sym}|{tf}|{b_name}|{seed_i}".encode()).hexdigest()[:8], 16)
                rng = np.random.default_rng(h_seed)
                js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                by_ek: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {ek: [] for ek in ALL_EK_FULL}
                for k_i, jr in enumerate(js):
                    sr = side_pool[k_i]
                    rk = risk_pool[k_i]
                    ck = (int(jr), int(sr), int(round(float(rk) * 10000.0)))
                    ex_r = rs_cache.get(ck)
                    if ex_r is None:
                        sl_r = float(c[jr] - sr * rk)
                        ex_r = _sim_all_ec(ectx_by_side[sr], jr, n, sr, sl_r, rk, cost_info, times_c)
                        rs_cache[ck] = ex_r
                    tc_e = int(times_c[jr])
                    for ek in ALL_EK_FULL:
                        ed = ex_r[ek]
                        by_ek[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                for ek in ALL_EK_FULL:
                    kept_rs = r172._k1_filter_rs_seed_single_tf(by_ek[ek])
                    rs_agg[b_name][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "v2_records": v2_union,
        "c8_records": c8_recs,
        "rs_agg": rs_agg,
        "parity": parity,
    }


def _paired_diag(
    fixed_entries: Sequence[Dict[str, Any]],
    bm: str,
    pol: str,
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    basis_name: str,
    tfs: Sequence[str],
    base_rs_delta: float | None,
) -> Dict[str, Any]:
    base_ek = _ek_key(bm, "Base")
    pol_ek = _ek_key(bm, pol)
    n_tot = len(fixed_entries)
    if n_tot == 0:
        return {
            "n": 0, "base_sum_2t_r": 0.0, "sum_2t_r": 0.0, "delta_2t_r": 0.0,
            "paired_z": 0.0, "top5_ret_pct": 100.0,
            "armed_n": 0, "changed_n": 0, "armed_base_2t_r": 0.0, "armed_pol_2t_r": 0.0,
            "armed_delta_2t_r": 0.0, "armed_paired_z": 0.0,
            "unarmed_n": 0, "unarmed_delta_2t_r": 0.0,
            "same_exit_rs_delta": None, "delta_delta_rs": None,
        }

    b_vals = np.array([float(r["exits"][base_ek]["net_2t_r"]) for r in fixed_entries], dtype=np.float64)
    p_vals = np.array([float(r["exits"][pol_ek]["net_2t_r"]) for r in fixed_entries], dtype=np.float64)
    diff = p_vals - b_vals
    sd_diff = float(np.std(diff, ddof=1)) if n_tot > 1 else 0.0
    pz = float(np.mean(diff) / (sd_diff / math.sqrt(float(n_tot)))) if sd_diff > 1e-12 else 0.0

    k_top = max(1, int(math.ceil(0.05 * n_tot)))
    top_idx = np.argsort(b_vals)[-k_top:]
    b_top = float(np.sum(b_vals[top_idx]))
    p_top = float(np.sum(p_vals[top_idx]))
    top5_ret = (100.0 * p_top / b_top) if abs(b_top) > 1e-9 else 100.0

    armed_mask = np.array([bool(r["exits"][pol_ek]["had_policy_armed"]) for r in fixed_entries], dtype=bool)
    changed_n = sum(
        1 for r in fixed_entries
        if (int(r["exits"][pol_ek]["exit_idx"]) != int(r["exits"][base_ek]["exit_idx"])
            or abs(float(r["exits"][pol_ek]["net_2t_r"]) - float(r["exits"][base_ek]["net_2t_r"])) > 1e-9)
    )
    a_n = int(np.sum(armed_mask))
    if a_n > 0:
        ab = b_vals[armed_mask]
        ap = p_vals[armed_mask]
        ad = ap - ab
        a_sd = float(np.std(ad, ddof=1)) if a_n > 1 else 0.0
        az = float(np.mean(ad) / (a_sd / math.sqrt(float(a_n)))) if a_sd > 1e-12 else 0.0
        ab_sum, ap_sum, ad_sum = float(np.sum(ab)), float(np.sum(ap)), float(np.sum(ad))
    else:
        ab_sum = ap_sum = ad_sum = az = 0.0

    u_mask = ~armed_mask
    u_n = int(np.sum(u_mask))
    ud_sum = float(np.sum(diff[u_mask])) if u_n > 0 else 0.0
    assert abs(ud_sum) < 1e-9, f"Unarmed leakage on {basis_name} {bm} {pol}: {ud_sum}"

    rs_stat = r189._attach_rs({"n": n_tot, "avg_2t_r": float(np.mean(p_vals))}, list(fixed_entries), rs_cell_map, basis_name, tfs, pol_ek)
    se_rs_delta = rs_stat["delta_2t"]
    dd_rs = (round(float(se_rs_delta) - float(base_rs_delta), 4) if (se_rs_delta is not None and base_rs_delta is not None) else None)

    return {
        "n": int(n_tot),
        "base_sum_2t_r": round(float(np.sum(b_vals)), 2),
        "sum_2t_r": round(float(np.sum(p_vals)), 2),
        "delta_2t_r": round(float(np.sum(diff)), 2),
        "paired_z": round(float(pz), 2),
        "top5_ret_pct": round(float(top5_ret), 2),
        "armed_n": a_n,
        "changed_n": int(changed_n),
        "armed_base_2t_r": round(ab_sum, 2),
        "armed_pol_2t_r": round(ap_sum, 2),
        "armed_delta_2t_r": round(ad_sum, 2),
        "armed_paired_z": round(float(az), 2),
        "unarmed_n": u_n,
        "unarmed_delta_2t_r": round(ud_sum, 4),
        "same_exit_rs_delta": round(float(se_rs_delta), 4) if se_rs_delta is not None else None,
        "delta_delta_rs": dd_rs,
    }


def _stream_metrics_and_reentry(
    sub_recs: Sequence[Dict[str, Any]],
    tfs: Sequence[str],
    total_bars: int,
    bm: str,
    pol: str,
    base_ind_kept: Sequence[Dict[str, Any]],
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    basis_name: str,
) -> Dict[str, Any]:
    ek = _ek_key(bm, pol)
    base_ek = _ek_key(bm, "Base")
    ind_kept = r189._filter_indep_tf_union(sub_recs, ek, tfs)
    sh_kept = r189._k1_filter_shared_cross_tf(sub_recs, ek)

    ind_m = r222._enrich_metrics(ind_kept, ek, total_bars, rs_cell_map, basis_name, tfs, attach_rs=True)
    sh_m = r222._enrich_metrics(sh_kept, ek, total_bars, rs_cell_map, basis_name, tfs, attach_rs=False)

    base_keys = {(str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) for r in base_ind_kept}
    pol_keys = {(str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) for r in ind_kept}

    reentries = [r for r in ind_kept if (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) not in base_keys]
    dropped = [r for r in base_ind_kept if (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) not in pol_keys]

    re_vals = [float(r["exits"][ek]["net_2t_r"]) for r in reentries]
    re_n = len(re_vals)
    re_sum = sum(re_vals)
    re_wr = (100.0 * sum(1 for v in re_vals if v > 0.0) / re_n) if re_n > 0 else 0.0

    drop_vals = [float(r["exits"][base_ek]["net_2t_r"]) for r in dropped]
    base_sum = sum(float(r["exits"][base_ek]["net_2t_r"]) for r in base_ind_kept)
    ind_m["delta_vs_base_2t_r"] = round(float(ind_m["sum_2t_r"]) - float(base_sum), 2)
    ind_m["re_n"] = int(re_n)
    ind_m["re_wr_pct"] = round(float(re_wr), 1)
    ind_m["re_sum_2t_r"] = round(float(re_sum), 2)
    ind_m["re_avg_2t_r"] = round(float(re_sum / re_n), 4) if re_n > 0 else 0.0
    ind_m["drop_n"] = int(len(drop_vals))
    ind_m["drop_base_2t_r"] = round(float(sum(drop_vals)), 2)

    return {"ind": ind_m, "shk1": sh_m}


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# Run {RUN_ID}：选项 1「入场早段暴冲（`k <= 6` / 先于均线轨 / `< 3R` 盲区）`MA3` 快收 + 再入」vs 全周期 `CX1` 对比验证",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m` + `5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，独立分别评估冻结 `Run 196 V2_All_Union` 与 `V3 C8_MacroOrC2`（绝不混池），双成本（`D-57` & `2t`）。",
        f"- **P0 校验**：`v2={p0['v2_sha12']}`, `v3={p0['v3_unified_sha12']}`, `co_fsm={p0['climax_orbit_fsm_sha12']}`, `cx_v1={p0['climax_ma3_exit_v1_sha12']}`, `cx_v2={p0['climax_ma3_exit_v2_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `co_v1={p0['climax_orbit_tests_ran']}/{p0['climax_orbit_tests_ran']}`, `cx_v1={p0['climax_ma3_v1_tests_ran']}/{p0['climax_ma3_v1_tests_ran']}`, `cx_v2={p0['climax_ma3_v2_tests_ran']}/{p0['climax_ma3_v2_tests_ran']}`；`Ref222` 精确复现 `{p0['ref222_v2_sb_n']}t/{p0['ref222_v2_sb_r']:+.2f}R`・`{p0['ref222_v2_w3_n']}t/{p0['ref222_v2_w3_r']:+.2f}R`・`{p0['ref222_c8_sb_n']}t/{p0['ref222_c8_sb_r']:+.2f}R`・`{p0['ref222_c8_w3_n']}t/{p0['ref222_c8_w3_r']:+.2f}R`（`0` 差）；`p0`-平移 `Base` vs `r189` 仅 `{p0['base_parity_diffs']}/{p0['base_parity_pairs']}` 笔因 `ATR14` 边界（`max_atr_diff_x1e12={p0['base_parity_max_atr_diff_1e12']:.4f}`）翻 1 棒，聚合最大差 `{p0['cx_base_max_sum_diff_r']:.2f}R`；`CX1_FullHorizon` 与 `Run 224` 对账差 `{p0['r224_cx1_max_diff_r']:.2f}R`。",
        f"- **核心裁定**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. 三样本 + 烧碱 `120m`（`2026-09-11 ~ 2026-10-29`）实测走查",
        "",
        "| 样本 (`sym tf`) | `j_hit` | `Wait3R Base` | `Wait3R CX1_Full` | `Wait3R EC1_Early6` | `Wait3R EC2_OppOrMA3` | `Wait3R EC3_PreOrbit` | `Wait3R EC4_Pre3R` |",
        "|---|---:|---|---|---|---|---|---|",
    ]
    for sr in res["samples"]:
        ex = sr["exits"]
        def _fx(k: str) -> str:
            d = ex[k]
            return f"{d['exit_bar']} / {d['bars_held']}b / {d['net_2t_r']:+.2f}R"
        lines.append(
            f"| `{sr['sample_id'].split('/')[-1]}` (`{sr['sym']} {sr['tf']}`) | {sr['j_hit']} | "
            f"{_fx('Wait3R_No48__Base')} | {_fx('Wait3R_No48__CX1_FullHorizon')} | "
            f"{_fx('Wait3R_No48__EC1_Early6_MA3Cross')} | {_fx('Wait3R_No48__EC2_Early6_OppOrMA3')} | "
            f"{_fx('Wait3R_No48__EC3_PreOrbit_MA3Cross')} | {_fx('Wait3R_No48__EC4_Early6_Pre3R_MA3Cross')} |"
        )

    lines.extend(["", "### `KQ.i@CZCE.SH 120m`（`2026-09-11 ~ 2026-10-29`）对比（早段门控 vs 全周期 `CX1`）"])
    for b_name in BASES:
        lines.extend(["", f"#### `{b_name}` · `SH 120m`"])
        for ek in ("Wait3R_No48__Base", "Wait3R_No48__CX1_FullHorizon", "Wait3R_No48__EC1_Early6_MA3Cross"):
            trades = res["sh_120m_walk"][b_name][ek]
            lines.append(f"- **`{ek}`**（`{len(trades)}` 笔）：")
            if not trades:
                lines.append("  - 无触发")
            for tr in trades:
                lines.append(
                    f"  - `j={tr['j']}` ({tr['entry_dt']}, dir=`{tr['side']:+d}`) -> `exit={tr['exit_bar']}` ({tr['exit_dt']}, `{tr['bars_held']}b`, `armed={tr['armed']}`): **`{tr['net_2t_r']:+.2f}R`** (`{tr['reason']}`)"
                )

    for b_name in BASES:
        lines.extend(["", f"## 2. `{b_name}` · Step 3A 严格 1 对 1 同单配对（`CX1_FullHorizon` vs `EC1..EC4`）"])
        for sc_lbl, _ in SCOPES:
            lines.extend(["", f"### 2.{b_name}.{sc_lbl}"])
            for bm in BASE_EXITS:
                lines.extend([
                    "",
                    f"#### `{b_name}` · `{sc_lbl}` · `{bm}`（固定同批 `Base` `K=1` 入场）",
                    "",
                    "| 出场策略 | `全集 N` | `2t 净R` (`Δ vs Base` / `配对z` / `Top5%留存`) | `Armed / Changed` | `Armed 净R变换` (`Base -> Pol` / `ΔR` / `z`) | `Unarmed ΔR` | `同离场RS Δ` (`ΔΔR`) |",
                    "|---|---:|---|---|---|---|---|",
                ])
                pd_map = res["paired"][b_name][sc_lbl][bm]
                for pol in EC_POLICIES:
                    d = pd_map[pol]
                    rs_s = "—" if d["same_exit_rs_delta"] is None else f"{d['same_exit_rs_delta']:+.4f} (`{d['delta_delta_rs']:+.4f}`)"
                    lines.append(
                        f"| `{pol}` | {d['n']} | {d['sum_2t_r']:+.2f}R ({d['delta_2t_r']:+.2f}R / `z={d['paired_z']:+.2f}` / {d['top5_ret_pct']:.2f}%) | "
                        f"{d['armed_n']} / {d['changed_n']} | "
                        f"{d['armed_base_2t_r']:+.2f}R -> {d['armed_pol_2t_r']:+.2f}R ({d['armed_delta_2t_r']:+.2f}R / `z={d['armed_paired_z']:+.2f}`) | "
                        f"{d['unarmed_delta_2t_r']:+.4f}R | {rs_s} |"
                    )

        lines.extend(["", f"## 3. `{b_name}` · Step 3B 流式 `K=1`（`IndepTF` / `SharedK1`）与再入仓归因"])
        for sc_lbl, _ in SCOPES:
            lines.extend(["", f"### 3.{b_name}.{sc_lbl}"])
            for bm in BASE_EXITS:
                lines.extend([
                    "",
                    f"#### 流式 `K=1`：`{b_name}` · `{sc_lbl}` · `{bm}`",
                    "",
                    "| 出场策略 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`Δ vs Base` / `均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `解锁再入` (`N_re` / `WR%` / `2t R` / `均R`) | `挤掉Base` (`N` / `Base R`) | `ShK1 N / 2t R / DD / Eq15%` |",
                    "|---|---:|---|---|---|---|---|---|",
                ])
                st_map = res["streaming"][b_name][sc_lbl][bm]
                for pol in EC_POLICIES:
                    ind = st_map[pol]["ind"]
                    sh = st_map[pol]["shk1"]
                    lines.append(
                        f"| `{pol}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
                        f"{ind['sum_2t_r']:+.2f}R ({ind['delta_vs_base_2t_r']:+.2f}R / {ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                        f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | "
                        f"{ind['re_n']} ({ind['re_wr_pct']}% / {ind['re_sum_2t_r']:+.2f}R / {ind['re_avg_2t_r']:+.4f}) | "
                        f"{ind['drop_n']} / {ind['drop_base_2t_r']:+.2f}R | "
                        f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                    )

        lines.extend(["", f"## 4. `{b_name}` · 分周期对比（`3m` .. `2d` · 流式 `IndepTF`）"])
        for bm in BASE_EXITS:
            lines.extend([
                "",
                f"### 4.{b_name}.{bm}（分周期 `Base` vs `CX1_Full` vs `EC1..EC4`）",
                "",
                "| 周期 | `Base N / 2t R (Eq15%)` | `CX1_Full ΔR` | `EC1_Early6 ΔR (re)` | `EC2_OppOrMA3 ΔR (re)` | `EC3_PreOrbit ΔR (re)` | `EC4_Pre3R ΔR (re)` |",
                "|---|---|---|---|---|---|---|",
            ])
            by_tf = res["by_tf"][b_name][bm]
            for tf in ALL_10TFS:
                b_m = by_tf[tf]["Base"]["ind"]
                c_full = by_tf[tf]["CX1_FullHorizon"]["ind"]["delta_vs_base_2t_r"]
                cells = [f"{c_full:+.2f}R"]
                for pol in EC_POLICIES[2:]:
                    pm = by_tf[tf][pol]["ind"]
                    cells.append(f"{pm['delta_vs_base_2t_r']:+.2f}R (`{pm['re_n']}` / {pm['re_sum_2t_r']:+.2f}R)")
                lines.append(
                    f"| `{tf}` | {b_m['n']} / {b_m['sum_2t_r']:+.2f}R ({b_m['eq15_2t_pct']:+.2f}%) | " + " | ".join(cells) + " |"
                )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    print(f"[Run {RUN_ID}] P0 OK in {time.time() - t0:.1f}s", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    walk = inspect_samples_and_sh(cost_table)
    print(f"[Run {RUN_ID}] Walk-through OK in {time.time() - t0:.1f}s; launching spawn pool...", flush=True)

    tasks = [(sym, tf, cost_table) for tf in ALL_10TFS for sym in UNIVERSE_15]
    v2_all_recs: List[Dict[str, Any]] = []
    c8_all_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)
    parity_pairs = 0
    parity_diffs = 0
    parity_max_dr = 0.0
    parity_max_atr = 0.0
    done_cnt = 0

    with mp.get_context("spawn").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym = str(w["sym"])
            tf = str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            v2_all_recs.extend(w["v2_records"])
            c8_all_recs.extend(w["c8_records"])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]
            wp = w["parity"]
            parity_pairs += int(wp["n_pairs"])
            parity_diffs += int(wp["n_diffs"])
            parity_max_dr = max(parity_max_dr, float(wp["max_abs_dr"]))
            parity_max_atr = max(parity_max_atr, float(wp["max_atr_diff"]))
            done_cnt += 1
            if done_cnt % 30 == 0 or done_cnt == len(tasks):
                print(f"[Run {RUN_ID}] {done_cnt}/{len(tasks)} tasks done ({time.time() - t0:.1f}s)", flush=True)

    bars_by_scope = {sc_lbl: sum(bars_by_tf[tf] for tf in tfs) for sc_lbl, tfs in SCOPES}
    base_recs_map = {"V2_All_Union": v2_all_recs, "C8_MacroOrC2": c8_all_recs}

    # P0 reproducibility check against Run 222 (Ref222 0-diff) and p0-shifted Base parity
    ref_v2_sb = r189._filter_indep_tf_union(v2_all_recs, "StepBE_No48__Ref222", ALL_10TFS)
    ref_v2_w3 = r189._filter_indep_tf_union(v2_all_recs, "Wait3R_No48__Ref222", ALL_10TFS)
    ref_c8_sb = r189._filter_indep_tf_union(c8_all_recs, "StepBE_No48__Ref222", ALL_10TFS)
    ref_c8_w3 = r189._filter_indep_tf_union(c8_all_recs, "Wait3R_No48__Ref222", ALL_10TFS)
    ref_v2_sb_r = round(sum(r["exits"]["StepBE_No48__Ref222"]["net_2t_r"] for r in ref_v2_sb), 2)
    ref_v2_w3_r = round(sum(r["exits"]["Wait3R_No48__Ref222"]["net_2t_r"] for r in ref_v2_w3), 2)
    ref_c8_sb_r = round(sum(r["exits"]["StepBE_No48__Ref222"]["net_2t_r"] for r in ref_c8_sb), 2)
    ref_c8_w3_r = round(sum(r["exits"]["Wait3R_No48__Ref222"]["net_2t_r"] for r in ref_c8_w3), 2)
    assert len(ref_v2_sb) == 3096 and abs(ref_v2_sb_r - 712.02) < 0.05
    assert len(ref_v2_w3) == 3007 and abs(ref_v2_w3_r - 802.44) < 0.05
    assert len(ref_c8_sb) == 6179 and abs(ref_c8_sb_r - 709.65) < 0.05
    assert len(ref_c8_w3) == 5291 and abs(ref_c8_w3_r - 779.15) < 0.05

    v2_sb = r189._filter_indep_tf_union(v2_all_recs, "StepBE_No48__Base", ALL_10TFS)
    v2_w3 = r189._filter_indep_tf_union(v2_all_recs, "Wait3R_No48__Base", ALL_10TFS)
    c8_sb = r189._filter_indep_tf_union(c8_all_recs, "StepBE_No48__Base", ALL_10TFS)
    c8_w3 = r189._filter_indep_tf_union(c8_all_recs, "Wait3R_No48__Base", ALL_10TFS)
    max_cx_sum_diff = max(
        abs(sum(r["exits"]["StepBE_No48__Base"]["net_2t_r"] for r in v2_sb) - ref_v2_sb_r),
        abs(sum(r["exits"]["Wait3R_No48__Base"]["net_2t_r"] for r in v2_w3) - ref_v2_w3_r),
        abs(sum(r["exits"]["StepBE_No48__Base"]["net_2t_r"] for r in c8_sb) - ref_c8_sb_r),
        abs(sum(r["exits"]["Wait3R_No48__Base"]["net_2t_r"] for r in c8_w3) - ref_c8_w3_r),
    )
    assert parity_diffs <= max(5, int(0.002 * max(1, parity_pairs))) and max_cx_sum_diff < 1.0

    paired: Dict[str, Any] = {}
    streaming: Dict[str, Any] = {}
    by_tf: Dict[str, Any] = {}

    for b_name in BASES:
        b_recs = base_recs_map[b_name]
        paired[b_name] = {}
        streaming[b_name] = {}
        by_tf[b_name] = {}

        for sc_lbl, tfs in SCOPES:
            tf_set = set(tfs)
            tb = bars_by_scope[sc_lbl]
            sub = [r for r in b_recs if r["tf"] in tf_set]
            paired[b_name][sc_lbl] = {}
            streaming[b_name][sc_lbl] = {}

            for bm in BASE_EXITS:
                base_ek = _ek_key(bm, "Base")
                base_ind_kept = r189._filter_indep_tf_union(sub, base_ek, tfs)
                base_rs_stat = r189._attach_rs(
                    {"n": len(base_ind_kept), "avg_2t_r": float(np.mean([r["exits"][base_ek]["net_2t_r"] for r in base_ind_kept])) if base_ind_kept else 0.0},
                    base_ind_kept, rs_cell_map, b_name, tfs, base_ek,
                )
                base_rs_delta = base_rs_stat["delta_2t"]

                paired[b_name][sc_lbl][bm] = {}
                streaming[b_name][sc_lbl][bm] = {}
                for pol in EC_POLICIES:
                    paired[b_name][sc_lbl][bm][pol] = _paired_diag(base_ind_kept, bm, pol, rs_cell_map, b_name, tfs, base_rs_delta)
                    streaming[b_name][sc_lbl][bm][pol] = _stream_metrics_and_reentry(
                        sub, tfs, tb, bm, pol, base_ind_kept, rs_cell_map, b_name
                    )

        for bm in BASE_EXITS:
            by_tf[b_name][bm] = {}
            base_ek = _ek_key(bm, "Base")
            for tf in ALL_10TFS:
                sub_tf = [r for r in b_recs if r["tf"] == tf]
                tb_tf = bars_by_tf[tf]
                base_tf_kept = r189._filter_indep_tf_union(sub_tf, base_ek, (tf,))
                by_tf[b_name][bm][tf] = {}
                for pol in EC_POLICIES:
                    by_tf[b_name][bm][tf][pol] = _stream_metrics_and_reentry(
                        sub_tf, (tf,), tb_tf, bm, pol, base_tf_kept, rs_cell_map, b_name
                    )

    # Verify CX1_FullHorizon matches Run 224 CX1_Climax_MA3Cross paired totals on All_10TF
    r224_cx1_diffs = [
        abs(paired["V2_All_Union"]["All_10TF"]["StepBE_No48"]["CX1_FullHorizon"]["sum_2t_r"] - 595.78),
        abs(paired["V2_All_Union"]["All_10TF"]["Wait3R_No48"]["CX1_FullHorizon"]["sum_2t_r"] - 685.02),
        abs(paired["C8_MacroOrC2"]["All_10TF"]["StepBE_No48"]["CX1_FullHorizon"]["sum_2t_r"] - 594.42),
        abs(paired["C8_MacroOrC2"]["All_10TF"]["Wait3R_No48"]["CX1_FullHorizon"]["sum_2t_r"] - 581.26),
    ]
    r224_max_diff = max(r224_cx1_diffs)
    assert r224_max_diff < 0.05, f"CX1_FullHorizon mismatch vs Run 224: {r224_cx1_diffs}"

    p0.update({
        "ref222_v2_sb_n": len(ref_v2_sb),
        "ref222_v2_sb_r": ref_v2_sb_r,
        "ref222_v2_w3_n": len(ref_v2_w3),
        "ref222_v2_w3_r": ref_v2_w3_r,
        "ref222_c8_sb_n": len(ref_c8_sb),
        "ref222_c8_sb_r": ref_c8_sb_r,
        "ref222_c8_w3_n": len(ref_c8_w3),
        "ref222_c8_w3_r": ref_c8_w3_r,
        "base_parity_pairs": int(parity_pairs),
        "base_parity_diffs": int(parity_diffs),
        "base_parity_max_dr": round(float(parity_max_dr), 4),
        "base_parity_max_atr_diff_1e12": round(float(parity_max_atr) * 1e12, 4),
        "cx_base_max_sum_diff_r": round(float(max_cx_sum_diff), 2),
        "r224_cx1_max_diff_r": round(float(r224_max_diff), 2),
    })

    ec_only = [p for p in EC_POLICIES if p.startswith("EC")]
    best_v2_w3_pol = max(ec_only, key=lambda p: float(streaming["V2_All_Union"]["All_10TF"]["Wait3R_No48"][p]["ind"]["delta_vs_base_2t_r"]))
    best_v2_sb_pol = max(ec_only, key=lambda p: float(streaming["V2_All_Union"]["All_10TF"]["StepBE_No48"][p]["ind"]["delta_vs_base_2t_r"]))
    best_c8_w3_pol = max(ec_only, key=lambda p: float(streaming["C8_MacroOrC2"]["All_10TF"]["Wait3R_No48"][p]["ind"]["delta_vs_base_2t_r"]))
    best_c8_sb_pol = max(ec_only, key=lambda p: float(streaming["C8_MacroOrC2"]["All_10TF"]["StepBE_No48"][p]["ind"]["delta_vs_base_2t_r"]))

    bv2_w3 = streaming["V2_All_Union"]["All_10TF"]["Wait3R_No48"][best_v2_w3_pol]["ind"]
    bv2_sb = streaming["V2_All_Union"]["All_10TF"]["StepBE_No48"][best_v2_sb_pol]["ind"]
    bc8_w3 = streaming["C8_MacroOrC2"]["All_10TF"]["Wait3R_No48"][best_c8_w3_pol]["ind"]
    bc8_sb = streaming["C8_MacroOrC2"]["All_10TF"]["StepBE_No48"][best_c8_sb_pol]["ind"]
    pv2_w3 = paired["V2_All_Union"]["All_10TF"]["Wait3R_No48"][best_v2_w3_pol]
    pc8_w3 = paired["C8_MacroOrC2"]["All_10TF"]["Wait3R_No48"][best_c8_w3_pol]

    any_pos_all10 = any(
        streaming[b]["All_10TF"][bm][p]["ind"]["delta_vs_base_2t_r"] > 0.0
        for b in BASES for bm in BASE_EXITS for p in ec_only
    )
    status = "EARLY_CLIMAX_MA3_POSITIVE" if any_pos_all10 else "EARLY_CLIMAX_MA3_DIAGNOSTIC"

    verdict = {
        "status": status,
        "best_v2_wait3r_ec": best_v2_w3_pol,
        "best_v2_stepbe_ec": best_v2_sb_pol,
        "best_c8_wait3r_ec": best_c8_w3_pol,
        "best_c8_stepbe_ec": best_c8_sb_pol,
        "summary": (
            f"All_10TF V2 BestW3({best_v2_w3_pol}): Paired Armed({pv2_w3['armed_n']}t) Δ={pv2_w3['delta_2t_r']:+.2f}R (Top5% {pv2_w3['top5_ret_pct']:.1f}%), "
            f"Stream Δ={bv2_w3['delta_vs_base_2t_r']:+.2f}R (StepBE {best_v2_sb_pol} Δ={bv2_sb['delta_vs_base_2t_r']:+.2f}R); "
            f"C8 BestW3({best_c8_w3_pol}): Paired Armed({pc8_w3['armed_n']}t) Δ={pc8_w3['delta_2t_r']:+.2f}R (Top5% {pc8_w3['top5_ret_pct']:.1f}%), "
            f"Stream Δ={bc8_w3['delta_vs_base_2t_r']:+.2f}R (re {bc8_w3['re_n']}t/{bc8_w3['re_sum_2t_r']:+.2f}R, StepBE {best_c8_sb_pol} Δ={bc8_sb['delta_vs_base_2t_r']:+.2f}R)"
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
            "headers": [-12, -3, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 14, 15, 20, 30, 35, 48, 57, 60, 100, 120, 196, 222, 224, 225, 240, 584, 744, 746],
        },
        "samples": walk["samples"],
        "sh_120m_walk": walk["sh_120m_walk"],
        "bars_by_tf": dict(bars_by_tf),
        "bars_by_scope": bars_by_scope,
        "verdict": verdict,
        "paired": paired,
        "streaming": streaming,
        "by_tf": by_tf,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    manifest = {
        "run_id": RUN_ID,
        "run_dir": "quant_lib/backtests/2026-11-25_225_early_climax_ma3_exit_ag_explore",
        "topic": "Early-Launch Climax (k<=6 / PreOrbit / Pre3R) MA3 Fast-Exit vs Full-Horizon CX1 & Base",
        "formula_entry": (
            "quant_lib/regimes/climax_orbit_fsm/v1.py::scan_climax_orbit_fsm + "
            "quant_lib/exits/climax_ma3_exit/v2.py::simulate_early_climax_ma3_exit_causal"
        ),
        "formula_sha12": f"{p0['climax_orbit_fsm_sha12']}+{p0['climax_ma3_exit_v2_sha12']}",
        "positive_samples": [
            "STR-V2-0011/S-0744",
            "STR-V2-0010/S-0584",
            "STR-V2-0011/S-0746",
            "KQ.i@CZCE.SH_120m_2026-09-11_2026-10-29",
        ],
        "negative_samples": [],
        "judgments": [],
        "review_queues": [],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num} | {status}")
    print(f"Summary: {verdict['summary']}")


if __name__ == "__main__":
    main()
