#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 237 (Formal Closed-Book Val_Pre2025 Validation · D-61 / D-78 · Val_Look: 3 -> 4, MT4_Look = 0):
First-ever `Val_Pre2025` (2016..2024) unsealing for frozen `scurve_evolved_v2` (`Evo2`) with:
  - `V1_Gold_HTF_OppTB2MA` (Band_Wide causal overlap HTF 2-bar Opp `TB2_MA` veto on `Gold_Core` only)
  - `H3` (`V1` + `HO_ExSp` `Tier_B` 1.0R size upgrade, keeping `StepBE+TB1r`)
  - `H4` (`V1` + `HO_ExSp` `Tier_B` 1.0R size + `Wait3R+SD2` upgrade)
  - Pure single-core `Gold_Core_A_IT` (`15m..2d` & `Core6_30m_2d`) `M0` vs `M1_V1`

Strictly ZERO `MA100/175/300` (`big_ma_background`), ZERO edits to frozen `.py` modules or `live_monitor/`.
Physical anti-leakage barrier: `_strict_close_ts <= 1735660799` (`2024-12-31T23:59:59+08:00`).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_237_evo2_v1_h3_h4_val_pre2025_ag/run237_evo2_v1_h3_h4_val_pre2025.py --smoke
    .venv/bin/python quant_lib/backtests/2026-11-26_237_evo2_v1_h3_h4_val_pre2025_ag/run237_evo2_v1_h3_h4_val_pre2025.py
"""
from __future__ import annotations

import argparse
import ast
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
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 237
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"
R233_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R227_DIR, R233_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402
import run233_evo2_f7b6_regime_gate_bt as r233  # noqa: E402

from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.exits.ma5_exhaust import v2_unified_fsm as uf_fsm  # noqa: E402
from quant_lib.exits.ma_spoon import v1_1 as ma_spoon  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full  # noqa: E402
from quant_lib.strategies import scurve_evo2_gold_ait_5m_2d_v1 as strat_gold  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402

VAL_END_ISO = "2024-12-31T23:59:59+08:00"
VAL_END_TS = int(dt.datetime.fromisoformat("2025-01-01T00:00:00+08:00").timestamp()) - 1  # 1735660799
VAL_2023_START_ISO = "2023-01-01T00:00:00+08:00"
VAL_2023_START_TS = int(dt.datetime.fromisoformat(VAL_2023_START_ISO).timestamp())  # 1672502400

UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
INITIAL_CAPITAL_RMB = 1_000_000.0
ONE_R_RMB = 5_000.0
RISK_PCT_PER_TRADE = ONE_R_RMB / INITIAL_CAPITAL_RMB
PORTFOLIO_CAP_FREEBE = 8

TRADING_TFS_9: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
ALL_LOAD_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: Dict[str, int] = {tf: i for i, tf in enumerate(ALL_LOAD_TFS)}

SCOPE_FULL_ROUTED: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
SCOPE_CORE5_30M_1D: Tuple[str, ...] = ("30m", "60m", "120m", "240m", "1d")
SCOPE_INTRADAY_30M_120M: Tuple[str, ...] = ("30m", "60m", "120m")
SCOPE_SWING_240M_1D: Tuple[str, ...] = ("240m", "1d")
SCOPE_GOLD_5M_2D: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
SCOPE_CORE6_30M_2D: Tuple[str, ...] = ("30m", "60m", "120m", "240m", "1d", "2d")

BAND_WIDE_LO = float(r233.BAND_WIDE_LO)
BAND_WIDE_HI = float(r233.BAND_WIDE_HI)
ROUTED_EK = "Routed"
W3_EK = "W3_SD2"

# (model_id, apply_v1_veto, apply_ho_upgrade, ho_weight_r, ho_ek)
MODEL_SPECS: Tuple[Tuple[str, bool, bool, float, str], ...] = (
    ("M0_Base", False, False, 0.5, ROUTED_EK),
    ("M1_V1_Gold_HTF_OppTB2MA", True, False, 0.5, ROUTED_EK),
    ("M2_H1b_HO_ExSp_1R", False, True, 1.0, ROUTED_EK),
    ("M3_H1c_HO_ExSp_1R_W3", False, True, 1.0, W3_EK),
    ("M4_H3_V1_Plus_HO_ExSp_1R", True, True, 1.0, ROUTED_EK),
    ("M5_H4_V1_Plus_HO_ExSp_1R_W3", True, True, 1.0, W3_EK),
)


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


def _run_unittest_dir(test_dir: str) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", test_dir, "-p", "test_*.py"],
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
    assert proc.returncode == 0 and ran > 0, f"Tests failed for {test_dir}:\n{proc.stderr}\n{proc.stdout}"
    return int(ran)


def _load_val_bars_strict(sym: str, tf: str) -> List[Dict[str, Any]]:
    raw = r171.load_bars_strict(sym, tf, VAL_END_TS)
    return [
        b for b in raw
        if int(b["time"]) <= VAL_END_TS and int(r233._close_ts_with_fallback(b, tf)) <= VAL_END_TS
    ]


def _is_gold_rec(rec: Dict[str, Any]) -> bool:
    return int(rec["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)


def _compute_tf_context_val(
    bars: List[Dict[str, Any]],
    sym: str,
    tf: str,
    tick: float,
    *,
    need_trading_sensors: bool,
) -> Dict[str, Any]:
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([r233._close_ts_with_fallback(b, tf) for b in bars], dtype=np.int64)
    times_c_mono = np.maximum.accumulate(times_c)
    max_close_ts = int(times_c[-1]) if len(times_c) > 0 else 0
    assert max_close_ts <= VAL_END_TS, f"Val bar leakage: {sym} {tf} max_close_ts={max_close_ts} > {VAL_END_TS}"

    o, h, l, c = r171.bars_to_arrays(bars)
    n = len(c)

    tb_ma_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    for x in tbk.scan_two_bar_k(bars, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False):
        tb_ma_mask[int(x["side"])][int(x["sig_idx"])] = True

    out: Dict[str, Any] = {
        "bars": bars,
        "n": n,
        "times_open": times_open,
        "times_c": times_c,
        "times_c_mono": times_c_mono,
        "max_close_ts": max_close_ts,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "tb_ma_mask": tb_ma_mask,
    }
    if not need_trading_sensors:
        return out

    uf_feat = uf_fsm.precompute_unified_features(o, h, l, c)
    uf_dz: Dict[int, np.ndarray] = {}
    uf_s4: Dict[int, np.ndarray] = {}
    sp_m: Dict[int, np.ndarray] = {}
    for sd in (1, -1):
        ev_u, st_u = uf_fsm.scan_unified_exhaust_fsm(o, h, l, c, side=sd, tick=tick, features=uf_feat)
        uf_dz[sd] = np.array(uf_fsm.extract_decay_zone_mask(st_u), dtype=bool)
        s4_arr = np.zeros(n, dtype=bool)
        for e in ev_u:
            s4_arr[int(e["sig_idx"])] = True
        uf_s4[sd] = s4_arr

        sp_arr = np.zeros(n, dtype=bool)
        for e in ma_spoon.scan_ma_spoon_v1_1(o, h, l, c, tick=tick, trend_side=sd):
            sp_arr[int(e["j"])] = True
        sp_m[sd] = sp_arr

    out.update({
        "uf_dz": uf_dz,
        "uf_s4": uf_s4,
        "sp_m": sp_m,
    })
    return out


def _eval_causal_flags_val(
    tf_data: Dict[str, Dict[str, Any]],
    tf_c: str,
    jv: int,
    sdv: int,
) -> Dict[str, bool]:
    cd = tf_data[tf_c]
    tc = int(cd["times_c"][jv])
    opp = -int(sdv)

    htf_opp_tb2_ma_w2 = False
    for tf_p in PARENT_TFS:
        if TF_RANK[tf_p] <= TF_RANK[tf_c]:
            continue
        pd = tf_data.get(tf_p)
        if pd is None or pd["n"] < 20:
            continue
        j_p = int(np.searchsorted(pd["times_c_mono"], tc, side="right")) - 1
        if j_p < 0:
            continue
        t_ov_start = max(int(cd["times_open"][0]), int(pd["times_open"][0]))
        c_lo = int(np.searchsorted(cd["times_open"], t_ov_start, side="left"))
        p_lo = int(np.searchsorted(pd["times_open"], t_ov_start, side="left"))
        n_c_causal = jv - c_lo + 1
        n_p_causal = j_p - p_lo + 1
        if n_p_causal < 10 or n_c_causal <= 0:
            continue
        k_bars_causal = float(n_c_causal) / float(n_p_causal)
        if BAND_WIDE_LO <= k_bars_causal <= BAND_WIDE_HI:
            if np.any(pd["tb_ma_mask"][opp][max(0, j_p - 2) : j_p + 1]):
                htf_opp_tb2_ma_w2 = True
                break

    lo20 = max(0, jv - 20)
    ho_opp_uf_w20 = bool(np.any(cd["uf_dz"][opp][lo20 : jv + 1]) or np.any(cd["uf_s4"][opp][lo20 : jv + 1]))
    ho_opp_sp_w20 = bool(np.any(cd["sp_m"][opp][lo20 : jv + 1]))
    return {
        "htf_opp_tb2_ma_w2": htf_opp_tb2_ma_w2,
        "ho_ex_sp": bool(ho_opp_uf_w20 or ho_opp_sp_w20),
    }


def _check_causal_truncation_val(sym: str, child_tf: str, parent_tfs: Sequence[str], tick: float) -> None:
    """Assert strict 0-diff when truncating last 200 child bars and all future parent bars."""
    child_full = _load_val_bars_strict(sym, child_tf)
    assert len(child_full) > 400
    cut_idx = len(child_full) - 200
    cut_tc = int(r233._close_ts_with_fallback(child_full[cut_idx - 1], child_tf))

    full_map = {child_tf: _compute_tf_context_val(child_full, sym, child_tf, tick, need_trading_sensors=True)}
    pref_map = {child_tf: _compute_tf_context_val(child_full[:cut_idx], sym, child_tf, tick, need_trading_sensors=True)}
    for ptf in parent_tfs:
        p_full = _load_val_bars_strict(sym, ptf)
        p_pref = [b for b in p_full if int(r233._close_ts_with_fallback(b, ptf)) <= cut_tc]
        full_map[ptf] = _compute_tf_context_val(p_full, sym, ptf, tick, need_trading_sensors=False)
        pref_map[ptf] = _compute_tf_context_val(p_pref, sym, ptf, tick, need_trading_sensors=False)

    cd_f = full_map[child_tf]
    evo_f = evo2.scan_scurve_evolved_v2(cd_f["o"], cd_f["h"], cd_f["l"], cd_f["c"], times=cd_f["times_open"], mode="full_ab_it")
    cd_p = pref_map[child_tf]
    evo_p = evo2.scan_scurve_evolved_v2(cd_p["o"], cd_p["h"], cd_p["l"], cd_p["c"], times=cd_p["times_open"], mode="full_ab_it")

    evs_f = {(int(e["j"]), int(e["side"])) for e in evo_f["events"] if int(e["j"]) < cut_idx}
    evs_p = {(int(e["j"]), int(e["side"])) for e in evo_p["events"]}
    assert evs_f == evs_p, f"evo2 truncation mismatch on {sym} {child_tf}"

    for jv, sdv in sorted(evs_p):
        if jv < 30:
            continue
        f_full = _eval_causal_flags_val(full_map, child_tf, jv, sdv)
        f_pref = _eval_causal_flags_val(pref_map, child_tf, jv, sdv)
        assert f_full == f_pref, f"Causal flag mismatch on {sym} {child_tf} j={jv} side={sdv}: {f_full} vs {f_pref}"


def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "two_bar_k": (Path(tbk.__file__), "9b218bded52a"),
        "unified_exhaust_fsm": (Path(uf_fsm.__file__), "81e24bb96f70"),
        "ma_spoon_v1_1": (Path(ma_spoon.__file__), "223444d7a888"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_full.__file__), "8ee37272c799"),
        "scurve_evo2_gold_ait_5m_2d_v1": (Path(strat_gold.__file__), "6a6def6a84a3"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got
    shas["run237_script"] = _sha12(Path(__file__))

    src_text = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src_text)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and "big_ma" in node.module:
            raise AssertionError(f"Forbidden big_ma import: {node.module}")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if "big_ma" in alias.name:
                    raise AssertionError(f"Forbidden big_ma import: {alias.name}")

    core_ran = _run_unittest_dir("e08_backtest/core_v1/tests")
    tbk_ran = _run_unittest("quant_lib.regimes.kline_primitives.test_two_bar_k")

    tick_p = float(r227._lookup_cost(cost_table, "KQ.i@DCE.p")["tick"])
    tick_im = float(r227._lookup_cost(cost_table, "KQ.i@CFFEX.IM")["tick"])
    _check_causal_truncation_val("KQ.i@DCE.p", "60m", ("1d", "2d"), tick_p)
    _check_causal_truncation_val("KQ.i@CFFEX.IM", "15m", ("120m", "240m", "1d"), tick_im)

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "val_end_iso": VAL_END_ISO,
        "val_end_ts": int(VAL_END_TS),
        "val_2023_start_iso": VAL_2023_START_ISO,
        "val_2023_start_ts": int(VAL_2023_START_TS),
        "core_v1_tests_ran": int(core_ran),
        "tbk_tests_ran": int(tbk_ran),
        "causal_truncation_diff": 0,
    }


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    cost_info = r227._lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])

    tf_data: Dict[str, Dict[str, Any]] = {}
    cov_by_tf: Dict[str, Dict[str, Any]] = {}
    trading_set = set(TRADING_TFS_9)
    max_close_ts = 0
    max_exit_ts = 0

    for tf in ALL_LOAD_TFS:
        bs = _load_val_bars_strict(sym, tf)
        if not bs or len(bs) < 30:
            cov_by_tf[tf] = {"n_bars": 0, "first_open_ts": None, "max_close_ts": 0}
            continue
        sd = _compute_tf_context_val(bs, sym, tf, tick, need_trading_sensors=(tf in trading_set))
        tf_data[tf] = sd
        max_close_ts = max(max_close_ts, int(sd["max_close_ts"]))
        cov_by_tf[tf] = {
            "n_bars": int(sd["n"]),
            "first_open_ts": int(sd["times_open"][0]),
            "max_close_ts": int(sd["max_close_ts"]),
        }

    records: List[Dict[str, Any]] = []
    for tf in TRADING_TFS_9:
        cd = tf_data.get(tf)
        if cd is None or cd["n"] < 70:
            continue
        n = int(cd["n"])
        o, h, l, c = cd["o"], cd["h"], cd["l"], cd["c"]
        times_open, times_c = cd["times_open"], cd["times_c"]

        stre_by_side = {
            1: stre.precompute_tier_exit_context(o, h, l, c, 1),
            -1: stre.precompute_tier_exit_context(o, h, l, c, -1),
        }
        ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)
        evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=0)

        for ev in evo_res["events"]:
            jv, sdv = int(ev["j"]), int(ev["side"])
            if not (0 <= jv < n - 1):
                continue
            sk = str(ev["scale"])
            sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, ev, tick, ctx_reg=ctx_reg)
            if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
                continue
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue

            tier_code = int(ev["evo_tier"])
            is_tb = tier_code == evo2.EVO_TIER_B_V2_EARLY_REV
            if is_tb:
                base_mode, pol = strat_full.TIER_B_BASE_EXIT_MODE, strat_full.TIER_B_EXIT_POLICY
            else:
                base_mode, pol = strat_full.GOLD_BASE_EXIT_MODE, strat_full.GOLD_EXIT_POLICY
            scale_parts = [int(x) for x in sk.split("_")]
            f_p, m_p = scale_parts[0], scale_parts[1]

            sim_routed = stre.simulate_tier_routed_exit_causal(
                stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                base_exit_mode=base_mode, policy=pol, scale_f=f_p, scale_m=m_p,
            )
            if is_tb:
                sim_w3 = stre.simulate_tier_routed_exit_causal(
                    stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                    base_exit_mode=strat_full.GOLD_BASE_EXIT_MODE, policy=strat_full.GOLD_EXIT_POLICY,
                    scale_f=f_p, scale_m=m_p,
                )
            else:
                sim_w3 = sim_routed

            for sr in (sim_routed, sim_w3):
                ex_ts = int(sr["exit_close_ts"])
                assert ex_ts <= VAL_END_TS, f"Exit leaked into 2025+: {sym} {tf} {ex_ts}"
                if ex_ts > max_exit_ts:
                    max_exit_ts = ex_ts

            flags = _eval_causal_flags_val(tf_data, tf, jv, sdv)
            records.append({
                "sym": sym,
                "tf": tf,
                "j": jv,
                "side": sdv,
                "scale": sk,
                "evo_tier": tier_code,
                "entry_open_ts": int(times_open[jv]),
                "entry_close_ts": int(times_c[jv]),
                "period_bucket": "Val_2023_2024" if int(times_open[jv]) >= VAL_2023_START_TS else "Val_Pre2023",
                "flags": flags,
                "exits": {
                    ROUTED_EK: r227._slim_stre_exit(sim_routed, jv),
                    W3_EK: r227._slim_stre_exit(sim_w3, jv),
                },
            })

    return {
        "sym": sym,
        "cov_by_tf": cov_by_tf,
        "max_close_ts": int(max_close_ts),
        "max_exit_ts": int(max_exit_ts),
        "records": records,
    }


def _summarize_val_trades(
    trades: Sequence[Dict[str, Any]],
    *,
    ek: str,
    span_yrs: float,
) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "wr_2t_pct": 0.0, "avg_2t_r": 0.0, "sum_2t_r": 0.0, "sum_d57_r": 0.0,
            "drop_worst1_2t_r": 0.0, "pre23_2t_r": 0.0, "y23_24_2t_r": 0.0,
            "pf_2t": 0.0, "max_dd_2t_r": 0.0, "eq15_2t_pct": 0.0,
        }
    ordered = sorted(trades, key=lambda t: (int(t["exits"][ek]["exit_close_ts"]), int(t["entry_close_ts"])))
    v2 = [float(t["exits"][ek]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][ek]["net_d57_r"]) for t in ordered]

    cum = pk = mdd = 0.0
    for x in v2:
        cum += x
        if cum > pk:
            pk = cum
        mdd = max(mdd, pk - cum)

    sum_2 = sum(v2)
    sum_d = sum(vd)
    drop_w1 = sum_2 - min(v2)
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pf_2 = w2 / max(l2, 1e-6)
    wr_2 = 100.0 * sum(1 for x in v2 if x > 0.0) / n

    ret_2_pct = sum_2 * RISK_PCT_PER_TRADE * 100.0
    dd_2_pct = mdd * RISK_PCT_PER_TRADE * 100.0
    ann_2_pct = ret_2_pct / max(span_yrs, 0.25)
    eq15_2_pct = ann_2_pct * (15.0 / dd_2_pct) if dd_2_pct > 0.1 else ann_2_pct

    pre23 = sum(float(t["exits"][ek]["net_2t_r"]) for t in ordered if t["period_bucket"] == "Val_Pre2023")
    y2324 = sum(float(t["exits"][ek]["net_2t_r"]) for t in ordered if t["period_bucket"] == "Val_2023_2024")
    return {
        "n": int(n),
        "wr_2t_pct": round(wr_2, 2),
        "avg_2t_r": round(sum_2 / n, 4),
        "sum_2t_r": round(sum_2, 2),
        "sum_d57_r": round(sum_d, 2),
        "drop_worst1_2t_r": round(drop_w1, 2),
        "pre23_2t_r": round(pre23, 2),
        "y23_24_2t_r": round(y2324, 2),
        "pf_2t": round(pf_2, 2),
        "max_dd_2t_r": round(mdd, 2),
        "eq15_2t_pct": round(eq15_2_pct, 2),
    }


def _simulate_val_portfolio(
    book_streams: Sequence[Tuple[str, Sequence[Dict[str, Any]], str, float, int]],
    *,
    cap_freebe: int | None,
    span_yrs: float,
) -> Dict[str, Any]:
    events: List[Tuple[int, int, int, str, int, Dict[str, Any], str, float, str]] = []
    for book_name, trades, ek, weight_r, book_prio in book_streams:
        for r in trades:
            events.append((
                int(r["entry_close_ts"]),
                int(book_prio),
                r189.TF_PRIORITY_SHARED.get(str(r["tf"]), 99),
                str(r["sym"]),
                int(r["side"]),
                r,
                ek,
                float(weight_r),
                book_name,
            ))
    events.sort(key=lambda x: (x[0], x[1], x[2], x[3], x[4]))

    active: List[Tuple[int, int | None]] = []
    accepted: List[Tuple[int, int, float, float, str]] = []
    rejected_n = 0

    for e_ts, _, _, _, _, r, ek, w_r, _ in events:
        active = [x for x in active if x[0] >= e_ts]
        unbe = [x for x in active if not (x[1] is not None and x[1] < e_ts)]
        if cap_freebe is not None and len(unbe) >= int(cap_freebe):
            rejected_n += 1
            continue
        ex = r["exits"][ek]
        active.append((int(ex["exit_close_ts"]), ex["breakeven_close_ts"]))
        accepted.append((
            int(ex["exit_close_ts"]),
            e_ts,
            float(ex["net_d57_r"]) * w_r,
            float(ex["net_2t_r"]) * w_r,
            str(r["period_bucket"]),
        ))

    if not accepted:
        return {
            "n": 0, "rejected_n": rejected_n, "net_d57_r": 0.0, "net_2t_r": 0.0,
            "ann_2t_pct": 0.0, "max_dd_2t_r": 0.0, "max_dd_2t_pct": 0.0, "eq15_2t_pct": 0.0,
            "pf_2t": 0.0, "pre23_2t_r": 0.0, "y23_24_2t_r": 0.0,
        }

    accepted.sort(key=lambda x: (x[0], x[1]))
    vd = [x[2] for x in accepted]
    v2 = [x[3] for x in accepted]

    def _mdd(arr: Sequence[float]) -> float:
        cum = pk = mdd = 0.0
        for x in arr:
            cum += x
            if cum > pk:
                pk = cum
            mdd = max(mdd, pk - cum)
        return mdd

    sum_d = sum(vd)
    sum_2 = sum(v2)
    mdd_2_r = _mdd(v2)

    ret_2_pct = 100.0 * (sum_2 * ONE_R_RMB) / INITIAL_CAPITAL_RMB
    dd_2_pct = 100.0 * (mdd_2_r * ONE_R_RMB) / INITIAL_CAPITAL_RMB
    ann_2_pct = ret_2_pct / max(span_yrs, 0.25)
    eq15_2_pct = ann_2_pct * (15.0 / dd_2_pct) if dd_2_pct > 0.1 else ann_2_pct

    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pre23 = sum(x[3] for x in accepted if x[4] == "Val_Pre2023")
    y2324 = sum(x[3] for x in accepted if x[4] == "Val_2023_2024")
    return {
        "n": int(len(accepted)),
        "rejected_n": int(rejected_n),
        "net_d57_r": round(sum_d, 2),
        "net_2t_r": round(sum_2, 2),
        "ann_2t_pct": round(ann_2_pct, 2),
        "max_dd_2t_r": round(mdd_2_r, 2),
        "max_dd_2t_pct": round(dd_2_pct, 2),
        "eq15_2t_pct": round(eq15_2_pct, 2),
        "pf_2t": round(w2 / max(l2, 1e-6), 2),
        "pre23_2t_r": round(pre23, 2),
        "y23_24_2t_r": round(y2324, 2),
    }


def _scope_span_yrs(records: Sequence[Dict[str, Any]], tfs: Sequence[str]) -> float:
    tf_set = set(tfs)
    ts_list = [int(r["entry_open_ts"]) for r in records if r["tf"] in tf_set]
    if not ts_list:
        return 1.0
    return round(max(0.5, float(VAL_END_TS - min(ts_list)) / (365.25 * 86400.0)), 4)


def _eval_dual_book_scope(records: Sequence[Dict[str, Any]], tfs: Sequence[str]) -> Dict[str, Any]:
    tf_set = set(tfs)
    sub = [r for r in records if r["tf"] in tf_set]
    span_yrs = _scope_span_yrs(sub, tfs)

    sb_sh, sb_in = {}, {}
    for mid, use_v1, use_ho, ho_w, ho_ek in MODEL_SPECS:
        gold_pool = [
            r for r in sub
            if _is_gold_rec(r) and ((not use_v1) or (not r["flags"]["htf_opp_tb2_ma_w2"]))
        ]
        tb_pool = []
        for r in sub:
            if _is_gold_rec(r):
                continue
            is_ho = bool(use_ho and r["flags"]["ho_ex_sp"])
            ek_sel = ho_ek if is_ho else ROUTED_EK
            rc = dict(r)
            rc["exits"] = dict(r["exits"])
            rc["exits"]["_SEL"] = r["exits"][ek_sel]
            rc["_ho_hit"] = is_ho
            tb_pool.append(rc)

        sh_gold = r189._k1_filter_shared_cross_tf(gold_pool, ROUTED_EK)
        sh_tb = r189._k1_filter_shared_cross_tf(tb_pool, "_SEL")
        sh_tb_ho = [r for r in sh_tb if r["_ho_hit"]]
        sh_tb_rest = [r for r in sh_tb if not r["_ho_hit"]]

        ind_gold = r189._filter_indep_tf_union(gold_pool, ROUTED_EK, tfs)
        ind_tb = r189._filter_indep_tf_union(tb_pool, "_SEL", tfs)
        ind_tb_ho = [r for r in ind_tb if r["_ho_hit"]]
        ind_tb_rest = [r for r in ind_tb if not r["_ho_hit"]]

        sb_sh[mid] = _simulate_val_portfolio(
            [("Gold", sh_gold, ROUTED_EK, 1.0, 0), ("TierB_HO", sh_tb_ho, "_SEL", ho_w, 1), ("TierB_Rest", sh_tb_rest, "_SEL", 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
            span_yrs=span_yrs,
        )
        sb_in[mid] = _simulate_val_portfolio(
            [("Gold", ind_gold, ROUTED_EK, 1.0, 0), ("TierB_HO", ind_tb_ho, "_SEL", ho_w, 1), ("TierB_Rest", ind_tb_rest, "_SEL", 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
            span_yrs=span_yrs,
        )

    b_sh0 = float(sb_sh["M0_Base"]["net_2t_r"])
    b_in0 = float(sb_in["M0_Base"]["net_2t_r"])
    b_sh1 = float(sb_sh["M1_V1_Gold_HTF_OppTB2MA"]["net_2t_r"])
    b_in1 = float(sb_in["M1_V1_Gold_HTF_OppTB2MA"]["net_2t_r"])
    for mid, *_ in MODEL_SPECS:
        sb_sh[mid]["delta_vs_m0_2t_r"] = round(float(sb_sh[mid]["net_2t_r"]) - b_sh0, 2)
        sb_sh[mid]["delta_vs_m1_2t_r"] = round(float(sb_sh[mid]["net_2t_r"]) - b_sh1, 2)
        sb_in[mid]["delta_vs_m0_2t_r"] = round(float(sb_in[mid]["net_2t_r"]) - b_in0, 2)
        sb_in[mid]["delta_vs_m1_2t_r"] = round(float(sb_in[mid]["net_2t_r"]) - b_in1, 2)

    return {"span_yrs": span_yrs, "split_book_shk1_cap8": sb_sh, "split_book_indep_cap8": sb_in}


def _eval_gold_scope(records: Sequence[Dict[str, Any]], tfs: Sequence[str]) -> Dict[str, Any]:
    tf_set = set(tfs)
    gold_sub = [r for r in records if r["tf"] in tf_set and _is_gold_rec(r)]
    span_yrs = _scope_span_yrs(gold_sub, tfs)

    base_ind = r189._filter_indep_tf_union(gold_sub, ROUTED_EK, tfs)
    n_base = len(base_ind)
    sorted_vals = sorted((float(t["exits"][ROUTED_EK]["net_2t_r"]) for t in base_ind), reverse=True)
    top5_cnt = max(1, int(math.ceil(0.05 * n_base))) if n_base > 0 else 0
    base_top5_sum = sum(sorted_vals[:top5_cnt]) if top5_cnt > 0 else 0.0
    indexed = sorted(enumerate(base_ind), key=lambda x: float(x[1]["exits"][ROUTED_EK]["net_2t_r"]), reverse=True)
    top5_idx = {i for i, _ in indexed[:top5_cnt]}

    kept_1to1 = [r for r in base_ind if not r["flags"]["htf_opp_tb2_ma_w2"]]
    veto_1to1 = [r for r in base_ind if r["flags"]["htf_opp_tb2_ma_w2"]]
    kept_top5 = sum(
        float(t["exits"][ROUTED_EK]["net_2t_r"])
        for i, t in enumerate(base_ind)
        if i in top5_idx and (not t["flags"]["htf_opp_tb2_ma_w2"])
    )
    step3a = {
        "base": _summarize_val_trades(base_ind, ek=ROUTED_EK, span_yrs=span_yrs),
        "kept": _summarize_val_trades(kept_1to1, ek=ROUTED_EK, span_yrs=span_yrs),
        "vetoed": _summarize_val_trades(veto_1to1, ek=ROUTED_EK, span_yrs=span_yrs),
        "veto_pct": round(100.0 * len(veto_1to1) / max(n_base, 1), 2),
        "top5_kept_pct": round((100.0 * kept_top5 / base_top5_sum) if abs(base_top5_sum) > 1e-9 else 100.0, 2),
    }

    ind_s, shk1_s, cap8_s = {}, {}, {}
    for mid, use_v1 in (("M0_Gold_Base", False), ("M1_Gold_V1_HTF_OppTB2MA", True)):
        pool = [r for r in gold_sub if (not use_v1) or (not r["flags"]["htf_opp_tb2_ma_w2"])]
        ind_p = r189._filter_indep_tf_union(pool, ROUTED_EK, tfs)
        sh_p = r189._k1_filter_shared_cross_tf(pool, ROUTED_EK)
        ind_s[mid] = _summarize_val_trades(ind_p, ek=ROUTED_EK, span_yrs=span_yrs)
        shk1_s[mid] = _summarize_val_trades(sh_p, ek=ROUTED_EK, span_yrs=span_yrs)
        cap8_s[mid] = _simulate_val_portfolio(
            [("Gold", sh_p, ROUTED_EK, 1.0, 0)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
            span_yrs=span_yrs,
        )

    for grp, key_sum in ((ind_s, "sum_2t_r"), (shk1_s, "sum_2t_r"), (cap8_s, "net_2t_r")):
        b0 = float(grp["M0_Gold_Base"][key_sum])
        grp["M0_Gold_Base"]["delta_vs_m0_2t_r"] = 0.0
        grp["M1_Gold_V1_HTF_OppTB2MA"]["delta_vs_m0_2t_r"] = round(float(grp["M1_Gold_V1_HTF_OppTB2MA"][key_sum]) - b0, 2)

    return {"span_yrs": span_yrs, "step3a": step3a, "indep_tf": ind_s, "shared_k1": shk1_s, "gold_cap8": cap8_s}


def _eval_tierb_handoff_diag(records: Sequence[Dict[str, Any]], tfs: Sequence[str]) -> Dict[str, Any]:
    tf_set = set(tfs)
    sub = [r for r in records if r["tf"] in tf_set and (not _is_gold_rec(r))]
    span_yrs = _scope_span_yrs(sub, tfs)
    tb_ind = r189._filter_indep_tf_union(sub, ROUTED_EK, tfs)
    yes = [r for r in tb_ind if r["flags"]["ho_ex_sp"]]
    no = [r for r in tb_ind if not r["flags"]["ho_ex_sp"]]
    return {
        "span_yrs": span_yrs,
        "all_routed": _summarize_val_trades(tb_ind, ek=ROUTED_EK, span_yrs=span_yrs),
        "all_w3": _summarize_val_trades(tb_ind, ek=W3_EK, span_yrs=span_yrs),
        "ho_ex_sp_routed": _summarize_val_trades(yes, ek=ROUTED_EK, span_yrs=span_yrs),
        "ho_ex_sp_w3": _summarize_val_trades(yes, ek=W3_EK, span_yrs=span_yrs),
        "rest_routed": _summarize_val_trades(no, ek=ROUTED_EK, span_yrs=span_yrs),
        "rest_w3": _summarize_val_trades(no, ek=W3_EK, span_yrs=span_yrs),
    }


def _evaluate_val_verdicts(res: Dict[str, Any]) -> Dict[str, Any]:
    g_15 = res["gold_scopes"]["Gold_5m_2d"]
    v_3a = g_15["step3a"]["vetoed"]
    c1_veto_neg = (v_3a["sum_2t_r"] <= 0.0) or (v_3a["n"] >= 15 and v_3a["avg_2t_r"] < 0.05)
    c2_top5 = g_15["step3a"]["top5_kept_pct"] >= 93.0

    gm0, gm1 = g_15["gold_cap8"]["M0_Gold_Base"], g_15["gold_cap8"]["M1_Gold_V1_HTF_OppTB2MA"]
    c3_gold_cap8 = (gm1["net_2t_r"] > gm0["net_2t_r"]) or (
        gm1["net_2t_r"] >= gm0["net_2t_r"] - 1.0 and gm1["max_dd_2t_pct"] < gm0["max_dd_2t_pct"]
    )

    sb = res["dual_scopes"]["Full_5m_1d"]["split_book_shk1_cap8"]
    s0, s1 = sb["M0_Base"], sb["M1_V1_Gold_HTF_OppTB2MA"]
    c4_split_shk1 = (s1["net_2t_r"] > s0["net_2t_r"]) and (s1["eq15_2t_pct"] >= s0["eq15_2t_pct"])

    if c1_veto_neg and c2_top5 and c3_gold_cap8 and c4_split_shk1:
        v1_verdict = "PASS"
    elif c2_top5 and (c3_gold_cap8 or c4_split_shk1):
        v1_verdict = "PARTIAL"
    else:
        v1_verdict = "FAIL"

    sb_in = res["dual_scopes"]["Full_5m_1d"]["split_book_indep_cap8"]

    def _ho_verdict(mid: str) -> str:
        sh_m, sh_1 = sb[mid], sb["M1_V1_Gold_HTF_OppTB2MA"]
        in_m, in_1 = sb_in[mid], sb_in["M1_V1_Gold_HTF_OppTB2MA"]
        both_pos = (sh_m["net_2t_r"] > sh_1["net_2t_r"]) and (in_m["net_2t_r"] > in_1["net_2t_r"])
        halves_ok = (sh_m["pre23_2t_r"] > 0.0) and (sh_m["y23_24_2t_r"] > 0.0)
        eq_ok = sh_m["eq15_2t_pct"] >= sh_1["eq15_2t_pct"] - 1.0
        if both_pos and eq_ok and halves_ok:
            return "PASS"
        if sh_m["net_2t_r"] > sh_1["net_2t_r"]:
            return "PARTIAL_SHK1_ONLY"
        return "FAIL"

    return {
        "Verdict_V1_Gate": v1_verdict,
        "v1_checks": {
            "c1_veto_neg": bool(c1_veto_neg),
            "c2_top5_ge_93": bool(c2_top5),
            "c3_gold_cap8": bool(c3_gold_cap8),
            "c4_split_shk1": bool(c4_split_shk1),
        },
        "Verdict_H3_SizeOnly": _ho_verdict("M4_H3_V1_Plus_HO_ExSp_1R"),
        "Verdict_H4_LongHold": _ho_verdict("M5_H4_V1_Plus_HO_ExSp_1R_W3"),
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdicts"]
    lines: List[str] = [
        "# Run 237：正式闭卷 `Val_Pre2025`（`Val_Look: 3->4`）· `V1_Gold_HTF_OppTB2MA` 与 `H3/H4` 反手交接验收报告",
        "",
        "## 0. 闭卷防泄漏校验与事前准则裁定",
        f"- **治理解封口径**：**`Val_Look_Count_Increment={res['val_look_increment']}`**（`3 -> 4`）、**`MT4_Look={res['mt4_look']}`**；数据物理硬截断至 `_strict_close_ts <= {p0['val_end_ts']}`（`{p0['val_end_iso']}`），实测全市场最高平仓时间戳 **`{res['max_trade_exit_ts']}`**（最高收盘 `{res['max_bar_close_ts']}`），严格零未来数据泄漏；耗时 `{res['elapsed_sec']}s`。",
        f"- **零 `big_ma_background` 换算均线 & P0 校验**：`p0_all_pass={p0['p0_all_pass']}` · `core_v1 {p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}` · `two_bar_k {p0['tbk_tests_ran']}/{p0['tbk_tests_ran']}` · `causal_truncation_diff={p0['causal_truncation_diff']}` · 账户口径 `1000000` RMB / `1R=5000` RMB (`Cap_FreeBE=8`)。",
        f"- **独立复验（`self` 子代理）**：{res['reverify_note']}",
        f"- **事前准入裁决**：**`Verdict_V1_Gate={v['Verdict_V1_Gate']}`**（`c1={v['v1_checks']['c1_veto_neg']}, c2={v['v1_checks']['c2_top5_ge_93']}, c3={v['v1_checks']['c3_gold_cap8']}, c4={v['v1_checks']['c4_split_shk1']}`） · **`Verdict_H3_SizeOnly={v['Verdict_H3_SizeOnly']}`** · **`Verdict_H4_LongHold={v['Verdict_H4_LongHold']}`**。",
        "",
        "## 1. `Val_Pre2025` 分周期数据覆盖",
        "| 周期 | 有数据品种 (`/ 15`) | 总 K 线 | 最早开盘日 | 最晚闭合时间戳 (`<= VAL_END_TS`) |",
        "|---|---:|---:|---|---:|",
    ]
    for row in res["coverage"]:
        lines.append(f"| `{row['tf']}` | {row['n_syms']} | {row['total_bars']} | {row['earliest_date']} | {row['max_close_ts']} |")

    lines.extend([
        "",
        "## 2. Scope 1：完整双核 `SplitBook`（`Gold 1R || Tier_B 0.5R/1R` · `1000000 RMB Cap_FreeBE=8`）",
    ])
    for sc_key, sc_title in (
        ("Full_5m_1d", "### (A) `Full_5m_1d`（闭卷实际含 `15m..1d`, `span_yrs`）"),
        ("Core5_30m_1d", "### (B) `Core5_30m_1d`（`15/15` 全覆盖干净子集）"),
        ("Intraday_30m_120m", "### (C) `Intraday_30m_120m`"),
        ("Swing_240m_1d", "### (D) `Swing_240m_1d`"),
    ):
        sc = res["dual_scopes"][sc_key]
        lines.extend([
            "",
            f"{sc_title}（`span_yrs={sc['span_yrs']:.4f}`）",
            "| 模型 (`Model`) | `ShK1 N (拒)` | `ShK1 2t R` (`ΔM0` / `ΔM1`) | `ShK1 年化%` | `ShK1 MaxDD%` | `ShK1 Eq15%` (`PF`) | `Pre23 / Y23_24` | `Indep 2t R` (`ΔM0` / `ΔM1` / `Eq15%`) |",
            "|---|---:|---|---:|---:|---|---|---|",
        ])
        for mid, *_ in MODEL_SPECS:
            ps = sc["split_book_shk1_cap8"][mid]
            pi = sc["split_book_indep_cap8"][mid]
            lines.append(
                f"| `{mid}` | {ps['n']} ({ps['rejected_n']}) | {ps['net_2t_r']:+.2f}R (`{ps['delta_vs_m0_2t_r']:+.2f}R` / `{ps['delta_vs_m1_2t_r']:+.2f}R`) | "
                f"{ps['ann_2t_pct']:+.2f}% | {ps['max_dd_2t_pct']:.2f}% | {ps['eq15_2t_pct']:+.2f}% (`{ps['pf_2t']:.2f}`) | "
                f"`{ps['pre23_2t_r']:+.2f} / {ps['y23_24_2t_r']:+.2f}` | "
                f"{pi['net_2t_r']:+.2f}R (`{pi['delta_vs_m0_2t_r']:+.2f}R` / `{pi['delta_vs_m1_2t_r']:+.2f}R` / `{pi['eq15_2t_pct']:+.2f}%`) |"
            )

    lines.extend(["", "## 3. Scope 2：纯趋势单核 `Gold_Core_A_IT`（`M0` vs `M1_V1_HTF_OppTB2MA`）"])
    for g_key, g_title in (("Gold_5m_2d", "### (A) `Gold_5m_2d`（闭卷实际含 `15m..2d`）"), ("Core6_30m_2d", "### (B) `Core6_30m_2d`（`15/15` 全覆盖）")):
        g = res["gold_scopes"][g_key]
        s3 = g["step3a"]
        lines.extend([
            "",
            f"{g_title}（`span_yrs={g['span_yrs']:.4f}` · 拦截率 `{s3['veto_pct']:.2f}%` · `Top5%` 留存 `{s3['top5_kept_pct']:.2f}%`）",
            "| 统计层 | `N` (`WR%`) | `AvgR` | `Sum 2t R` (`ΔM0` / `drop_w1`) | `MaxDD` (`DD%`) | `Eq15%` (`PF`) | `Pre23 / Y23_24` |",
            "|---|---|---:|---|---:|---|---|",
        ])
        for lbl, d, is_cap8 in (
            ("Step3A Base", s3["base"], False),
            ("Step3A Kept (M1_V1)", s3["kept"], False),
            ("Step3A Vetoed (OppTB2MA)", s3["vetoed"], False),
            ("IndepTF M0", g["indep_tf"]["M0_Gold_Base"], False),
            ("IndepTF M1_V1", g["indep_tf"]["M1_Gold_V1_HTF_OppTB2MA"], False),
            ("SharedK1 M0", g["shared_k1"]["M0_Gold_Base"], False),
            ("SharedK1 M1_V1", g["shared_k1"]["M1_Gold_V1_HTF_OppTB2MA"], False),
            ("Gold_Cap8 M0", g["gold_cap8"]["M0_Gold_Base"], True),
            ("Gold_Cap8 M1_V1", g["gold_cap8"]["M1_Gold_V1_HTF_OppTB2MA"], True),
        ):
            if is_cap8:
                lines.append(
                    f"| `{lbl}` | {d['n']} (`rej {d['rejected_n']}`) | — | {d['net_2t_r']:+.2f}R (`{d['delta_vs_m0_2t_r']:+.2f}R`) | "
                    f"{d['max_dd_2t_r']:.2f}R (`{d['max_dd_2t_pct']:.2f}%`) | {d['eq15_2t_pct']:+.2f}% (`{d['pf_2t']:.2f}`) | `{d['pre23_2t_r']:+.2f} / {d['y23_24_2t_r']:+.2f}` |"
                )
            else:
                dd_str = f"{d['max_dd_2t_r']:.2f}R"
                lines.append(
                    f"| `{lbl}` | {d['n']} (`{d['wr_2t_pct']:.2f}%`) | {d['avg_2t_r']:+.4f} | "
                    f"{d['sum_2t_r']:+.2f}R (`{d.get('delta_vs_m0_2t_r', 0.0):+.2f}R` / `{d['drop_worst1_2t_r']:+.2f}R`) | "
                    f"{dd_str} | {d['eq15_2t_pct']:+.2f}% (`{d['pf_2t']:.2f}`) | `{d['pre23_2t_r']:+.2f} / {d['y23_24_2t_r']:+.2f}` |"
                )

    td = res["tierb_handoff_diag_15m_1d"]
    lines.extend([
        "",
        "## 4. Track II 样本外结构诊断（`Tier_B IndepTF 15m..1d`：`HO_ExSp` vs `Rest`）",
        "| 分组 | `N` | `StepBE WR%` | `StepBE AvgR` (`SumR`) | `W3_SD2 WR%` | `W3_SD2 AvgR` (`SumR`) | `W3 Pre23 / Y23_24` |",
        "|---|---:|---:|---|---:|---|---|",
    ])
    for lbl, rd, wd in (
        ("All_TierB", td["all_routed"], td["all_w3"]),
        ("HO_ExSp (Opp UF/Spoon W20)", td["ho_ex_sp_routed"], td["ho_ex_sp_w3"]),
        ("Rest_NoExSp", td["rest_routed"], td["rest_w3"]),
    ):
        lines.append(
            f"| `{lbl}` | {rd['n']} | {rd['wr_2t_pct']:.2f} | {rd['avg_2t_r']:+.4f} (`{rd['sum_2t_r']:+.2f}R`) | "
            f"{wd['wr_2t_pct']:.2f} | {wd['avg_2t_r']:+.4f} (`{wd['sum_2t_r']:+.2f}R`) | `{wd['pre23_2t_r']:+.2f} / {wd['y23_24_2t_r']:+.2f}` |"
        )

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="Run P0 anti-leakage & 1-symbol check only.")
    args = parser.parse_args()

    t0 = time.time()
    cost_table = r172.r147.r123.load_full_cost_table()
    p0 = run_p0_checks(cost_table)
    if args.smoke:
        ts_w = time.time()
        out = _process_symbol_worker(("KQ.i@DCE.p", cost_table))
        print(f"SMOKE OK | p0={p0['p0_all_pass']} | recs={len(out['records'])} | max_ex={out['max_exit_ts']} <= {VAL_END_TS} | {time.time()-ts_w:.2f}s")
        return

    n_workers = min(8, os.cpu_count() or 4)
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        sym_outputs = pool.map(_process_symbol_worker, [(sym, cost_table) for sym in UNIVERSE_15])

    all_records: List[Dict[str, Any]] = []
    max_bar_close_ts = 0
    max_trade_exit_ts = 0
    cov_agg: Dict[str, Dict[str, Any]] = {
        tf: {"tf": tf, "n_syms": 0, "total_bars": 0, "first_open_ts": None, "max_close_ts": 0}
        for tf in ALL_LOAD_TFS
    }

    for out in sym_outputs:
        max_bar_close_ts = max(max_bar_close_ts, int(out["max_close_ts"]))
        max_trade_exit_ts = max(max_trade_exit_ts, int(out["max_exit_ts"]))
        all_records.extend(out["records"])
        for tf, cv in out["cov_by_tf"].items():
            if cv["n_bars"] > 0:
                agg = cov_agg[tf]
                agg["n_syms"] += 1
                agg["total_bars"] += int(cv["n_bars"])
                agg["max_close_ts"] = max(agg["max_close_ts"], int(cv["max_close_ts"]))
                if agg["first_open_ts"] is None or int(cv["first_open_ts"]) < int(agg["first_open_ts"]):
                    agg["first_open_ts"] = int(cv["first_open_ts"])

    assert max_bar_close_ts <= VAL_END_TS and max_trade_exit_ts <= VAL_END_TS

    coverage = []
    for tf in ALL_LOAD_TFS:
        agg = cov_agg[tf]
        f_ts = agg["first_open_ts"]
        e_date = dt.datetime.fromtimestamp(f_ts, tz=dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d") if f_ts else "None"
        coverage.append({
            "tf": tf,
            "n_syms": int(agg["n_syms"]),
            "total_bars": int(agg["total_bars"]),
            "earliest_date": e_date,
            "max_close_ts": int(agg["max_close_ts"]),
        })

    dual_scopes = {
        "Full_5m_1d": _eval_dual_book_scope(all_records, SCOPE_FULL_ROUTED),
        "Core5_30m_1d": _eval_dual_book_scope(all_records, SCOPE_CORE5_30M_1D),
        "Intraday_30m_120m": _eval_dual_book_scope(all_records, SCOPE_INTRADAY_30M_120M),
        "Swing_240m_1d": _eval_dual_book_scope(all_records, SCOPE_SWING_240M_1D),
    }
    gold_scopes = {
        "Gold_5m_2d": _eval_gold_scope(all_records, SCOPE_GOLD_5M_2D),
        "Core6_30m_2d": _eval_gold_scope(all_records, SCOPE_CORE6_30M_2D),
    }
    tierb_diag = _eval_tierb_handoff_diag(all_records, SCOPE_FULL_ROUTED)

    elapsed_sec = round(time.time() - t0, 2)
    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "val_look_increment": 1,
        "val_look_after": 4,
        "mt4_look": 0,
        "elapsed_sec": elapsed_sec,
        "initial_capital_rmb": int(INITIAL_CAPITAL_RMB),
        "one_r_rmb": int(ONE_R_RMB),
        "cap_freebe": PORTFOLIO_CAP_FREEBE,
        "max_bar_close_ts": int(max_bar_close_ts),
        "max_trade_exit_ts": int(max_trade_exit_ts),
        "total_raw_records": int(len(all_records)),
        "reverify_note": "待拉起独立 `self` subagent 闭卷复验。",
        "p0_checks": p0,
        "core_manifest": build_core_manifest(data_cutoff=VAL_END_ISO),
        "coverage": coverage,
        "dual_scopes": dual_scopes,
        "gold_scopes": gold_scopes,
        "tierb_handoff_diag_15m_1d": tierb_diag,
    }
    results["verdicts"] = _evaluate_val_verdicts(results)

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps({
        "run_id": RUN_ID,
        "topic": "Val_Pre2025 Closed-Book Validation of Evo2 V1 & H3/H4",
        "val_look_increment": 1,
        "val_look_after": 4,
        "mt4_look": 0,
        "formula_entry": "quant_lib/entries/s_curve/scurve_evolved_v2.py (9ce5cabe2cfb) + exits v1 (08d62ae63ccb)",
        "verdicts": results["verdicts"],
        "samples": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run {RUN_ID} complete in {elapsed_sec}s | max_ex={max_trade_exit_ts} <= {VAL_END_TS} | verdicts={results['verdicts']} | report_num_verify={ok_num}")


if __name__ == "__main__":
    main()
