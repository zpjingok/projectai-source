#!/usr/bin/env python3
"""WO-1 Task C: Full Shadow + Reserve Strategy PRE20 Read-Only Census & Archetype Profiling.

Replays all 42 frozen strategies (26 SHADOW + 16 RESERVE) across S_research (25 symbols)
x {5m, 10m, 15m, 30m, 60m} on V2.3-equivalent single-contract canonical session-elapsed PRE20 bars,
enforcing Sections 2.1 - 2.5 and generating Tables C1, C2, C3, C4 + Section 3.4 routing checks.

Strictly:
- M = 0, GPU = 0h, pure CPU, zero training / threshold sweeps.
- Strictly PRE20: close_ts < 1577836800.
- Zero access to T5 transfer-locked symbols or hand-drawn samples.
- Blocks data_adapter.bars() in workers to physically prevent accidental disk reads outside archive.
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import gc
import json
import math
import os
import resource
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
V23_ROOT = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"
OUT_ROOT = REPO_ROOT / "work" / "wo1_s0pre_s0"
SCRIPTS_DIR = Path(__file__).resolve().parent

for _p in (str(REPO_ROOT), str(REPO_ROOT / "live_monitor"), str(REPO_ROOT / "research-ui"), str(V23_ROOT), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from src.binding_mt1_v3 import FORBIDDEN_SYMBOLS_T5, PRE20_CUTOFF_TS  # noqa: E402
from wo1_exec_engine import (  # noqa: E402
    Pre20TradingCalendar,
    TF_SECONDS,
    adapt_reserve_exit_s23,
    assign_wave_clusters_exact,
    eval_entry_ma_alignment,
    eval_pure_barrier_h48,
    get_sector_5_strict,
    load_contract_pre20_bars_by_tf,
    precompute_ma_context_flags,
    resolve_pre20_contract_dir,
    scan_run48_nearmiss_for_pair,
    simulate_shadow_exit_s23,
)

TARGET_TFS_5: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m")
LIVE_5_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("240m", "60m"),
    ("120m", "60m"),
    ("120m", "30m"),
    ("60m", "15m"),
    ("120m", "10m"),
)
PAIR_PRIO: Dict[str, int] = {f"{m}->{u}": i for i, (m, u) in enumerate(LIVE_5_PAIRS)}

# Conservative D57 round-trip fee+slip (in ticks) for expanded symbols absent from old 15-symbol cost_table.json
EXPANDED_FEE_TICKS_EST: Dict[str, Tuple[float, float]] = {
    "SHFE.au": (0.50, 1.00),
    "SHFE.ag": (1.20, 1.20),
    "SHFE.cu": (1.00, 1.00),
    "SHFE.al": (0.30, 0.30),
    "SHFE.rb": (0.80, 0.80),
    "SHFE.hc": (0.80, 0.80),
    "DCE.i": (0.40, 0.40),
    "DCE.m": (0.30, 0.30),
    "DCE.c": (0.30, 0.30),
    "DCE.jd": (1.10, 1.10),
    "DCE.v": (0.30, 0.30),
    "CZCE.MA": (0.60, 0.60),
    "CZCE.TA": (0.60, 0.60),
    "CZCE.FG": (0.60, 0.60),
    "CZCE.SR": (0.60, 0.60),
    "CZCE.CF": (0.20, 0.36),
    "CZCE.AP": (2.50, 1.00),
    "CZCE.RM": (0.35, 0.35),
    "CZCE.SM": (0.30, 0.30),
}


def _bootstrap_worker_env(symbol_specs: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Import frozen shadow & reserve modules, hard-block data_adapter.bars(), and inject in-memory specs."""
    import data_adapter
    from e08_backtest import core_v1 as core
    from e08_backtest.core_v1 import data as core_data
    import shadow_strategy_ledger as ssl

    # Physically block any accidental disk read through legacy data_adapter
    def _blocked_bars(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(f"FORBIDDEN_DATA_ADAPTER_DISK_READ_IN_WO1:args={args[:3]}")

    data_adapter.bars = _blocked_bars

    # Register exact Task B PRE20 ticks & sectors in memory (zero disk edits!)
    for sym, info in symbol_specs.items():
        tk = float(info["tick_size"])
        sec = str(info["sector_id"])
        for k in (sym, f"KQ.i@{sym}", f"KQ.m@{sym}", f"tianqin:KQ.i@{sym}"):
            core_data.TICK_MAP[k] = tk
        core_data.SECTOR_MAP[sym] = sec

    # Initialize shadow frozen deps & extend in-memory cost_table for all 25 S_research symbols
    deps = ssl._get_frozen_scan_deps()
    ct = deps["cost_table"]
    for sym, info in symbol_specs.items():
        if sym not in ct:
            tk = float(info["tick_size"])
            f_in, f_on = EXPANDED_FEE_TICKS_EST.get(sym, (0.50, 0.50))
            ct[sym] = {
                "code": sym,
                "tick": tk,
                "d57_price": (1.0 + f_in) * tk,
                "d57_on_price": (1.0 + f_on) * tk,
                "pure_1t_price": tk,
                "pure_2t_price": 2.0 * tk,
            }

    # Import all 16 frozen reserve strategies + shared frozen engines for zero-drift deduplication
    from quant_lib.strategies import (
        cascade_v2_fs3_core_15m_1d_v1 as st_casc_v2_core,
        cascade_v2_p3_fs3_swing_60m_1d_v1 as st_casc_v2_p3,
        cascade_v3_p3_fs3_swing_60m_1d_v2 as st_casc_v3_p3,
        highwr_evo3_ds4_3m_1d_v1 as st_hw_ds4,
        highwr_routed_v2_x0_3m_1d_v1 as st_hw_routed,
        ma2035_wedge_pullback_v1 as st_wedge,
        ma_lego_arc60_line35_s20 as st_lego,
        orbit2035_lead_reentry_x0_60m_1d_v1 as st_orbit2035,
        scurve_evo2_full_routed_5m_1d_v1 as st_evo2_full_v1,
        scurve_evo2_full_routed_5m_1d_v2 as st_evo2_full_v2,
        scurve_evo2_gold_ait_5m_2d_v1 as st_evo2_gold_v1,
        scurve_evo2_gold_ait_5m_2d_v2 as st_evo2_gold_v2,
        scurve_v2_t1_5_10_20_e3 as st_sv2_t1_51020_e3,
    )
    from quant_lib.entries.s_curve import (
        scurve_evolved_v1 as evo1,
        scurve_evolved_v2 as evo2,
        v1_core as sv1_core,
        v2_core as sv2_core,
        v2_dual_track_engine as sv2_eng,
    )
    from quant_lib.exits.dualspeed_rail_fast_exit import dualspeed_rail_fast_exit_v3 as ds_v3
    from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import precompute_multi_s_v5_context
    from quant_lib.strategies.scurve_evolved_v2_routed_v1 import resolve_evolved_stop_for_event

    # Remaining 6 lightweight modular reserve strategies run via direct standard hooks
    direct_reserve_mods = {
        "cand_orbit2035_lead_reentry_x0_60m_1d": st_orbit2035,
        "cand_cascade_v2_fs3_core_15m_1d": st_casc_v2_core,
        "cand_cascade_v2_p3_fs3_swing_60m_1d": st_casc_v2_p3,
        "cand_cascade_v3_p3_fs3_swing_60m_1d_v2": st_casc_v3_p3,
        "strat_ma2035_wedge_pullback_v1": st_wedge,
        "strat_ma_lego_arc60_line35_s20_v1": st_lego,
    }
    all_cache_mods = (
        st_casc_v2_core, st_casc_v2_p3, st_casc_v3_p3, st_hw_ds4, st_hw_routed,
        st_orbit2035, st_evo2_full_v1, st_evo2_full_v2, st_evo2_gold_v1, st_evo2_gold_v2,
    )
    return {
        "core": core,
        "ssl": ssl,
        "deps": deps,
        "direct_reserve_mods": direct_reserve_mods,
        "all_cache_mods": all_cache_mods,
        "st_hw_routed": st_hw_routed,
        "st_evo2_full_v1": st_evo2_full_v1,
        "st_evo2_full_v2": st_evo2_full_v2,
        "st_sv2_t1_51020_e3": st_sv2_t1_51020_e3,
        "sv1_core": sv1_core,
        "sv2_core": sv2_core,
        "sv2_eng": sv2_eng,
        "evo1": evo1,
        "evo2": evo2,
        "ds_v3": ds_v3,
        "precompute_multi_s_v5_context": precompute_multi_s_v5_context,
        "resolve_evolved_stop_for_event": resolve_evolved_stop_for_event,
    }


def _build_strict_macro_to_micro_map(
    ds_macro: List[Dict[str, Any]], ds_micro: List[Dict[str, Any]]
) -> Tuple[Dict[int, List[int]], Dict[int, int]]:
    """Causal macro-to-micro mapping strictly verifying macro[T].close_ts <= micro[idx_m].close_ts."""
    n_M = len(ds_macro)
    n_m = len(ds_micro)
    mp: Dict[int, List[int]] = {i: [] for i in range(n_M)}
    m2M: Dict[int, int] = {}
    if n_M < 2 or n_m == 0:
        return mp, m2M
    m_cts = [int(b["close_ts"]) for b in ds_macro]
    for idx_m in range(n_m):
        tc = int(ds_micro[idx_m]["close_ts"])
        # Latest completed macro bar strictly <= micro close_ts
        t_cl = bisect.bisect_right(m_cts, tc) - 1
        if 0 <= t_cl < n_M - 1:
            # Verify no lookahead: macro[t_cl] closed <= micro[idx_m] close
            mp[t_cl + 1].append(idx_m)
            m2M[idx_m] = t_cl
        elif t_cl == n_M - 1:
            m2M[idx_m] = t_cl
    return mp, m2M


def _process_single_symbol(args: Tuple[str, Dict[str, Any], Dict[str, Dict[str, Any]]]) -> Dict[str, Any]:
    """Worker: replay all 42 frozen strategies + Run48 near-miss for one symbol across PRE20 contracts."""
    symbol, sym_info, all_specs = args
    t0 = time.perf_counter()
    env = _bootstrap_worker_env(all_specs)
    core = env["core"]
    ssl = env["ssl"]
    direct_reserve_mods = env["direct_reserve_mods"]
    all_cache_mods = env["all_cache_mods"]
    st_hw_routed = env["st_hw_routed"]
    st_evo2_full_v1 = env["st_evo2_full_v1"]
    st_evo2_full_v2 = env["st_evo2_full_v2"]
    st_sv2_t1_51020_e3 = env["st_sv2_t1_51020_e3"]
    sv1_core = env["sv1_core"]
    sv2_core = env["sv2_core"]
    sv2_eng = env["sv2_eng"]
    evo1 = env["evo1"]
    evo2 = env["evo2"]
    ds_v3 = env["ds_v3"]
    precompute_multi_s_v5_context = env["precompute_multi_s_v5_context"]
    resolve_evolved_stop_for_event = env["resolve_evolved_stop_for_event"]

    cal = Pre20TradingCalendar()
    tick = float(sym_info["tick_size"])
    contract_unit = float(sym_info["contract_unit"])
    sector = str(sym_info["sector_id"])
    in_35k = int(sym_info["in_35k_tradable_subpool"])
    sym_dir = symbol.replace(".", "_")

    cq_fp = ARCHIVE_ROOT / "manifests" / "cont_quotes" / f"{sym_dir}.json"
    fc_dir = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir
    cq = json.loads(cq_fp.read_text(encoding="utf-8"))

    # Group PRE20 dominant trading dates per contract
    dom_dates_by_cid: Dict[str, List[str]] = {}
    for row in cq:
        ds = str(row["date"])[:10]
        if "2016-01-01" <= ds <= "2019-12-31":
            cid = next((str(v) for k, v in row.items() if k != "date"), "")
            if cid:
                dom_dates_by_cid.setdefault(cid, []).append(ds)

    trade_records: List[Dict[str, Any]] = []
    nearmiss_records: List[Dict[str, Any]] = []
    # Track lt4 dropped, unfilled_boundary_dropped, invalid_stop_dropped per (family, tag, tf)
    drop_counts: Dict[Tuple[str, str, str], List[int]] = {}  # [lt4, unfilled, invalid_stop]

    def _bump_drop(fam: str, tag: str, tf: str, slot: int) -> None:
        k = (fam, tag, tf)
        arr = drop_counts.get(k)
        if arr is None:
            arr = [0, 0, 0]
            drop_counts[k] = arr
        arr[slot] += 1

    max_cts_seen = 0
    contracts_processed = 0

    for cid, date_list in sorted(dom_dates_by_cid.items()):
        dom_start = min(date_list)
        dom_end = max(date_list)
        dom_set = set(date_list)
        cdir = resolve_pre20_contract_dir(fc_dir, cid, dom_start)
        if cdir is None:
            continue

        bars_by_tf, in_dom_by_tf, mx_c = load_contract_pre20_bars_by_tf(
            symbol, cid, cdir, dom_set, dom_end, cal
        )
        if mx_c > max_cts_seen:
            max_cts_seen = mx_c
        if mx_c >= PRE20_CUTOFF_TS:
            raise RuntimeError(f"PRE20_CUTOFF_BREACH:{symbol}:{cid}:{mx_c}")
        if not bars_by_tf.get("5m"):
            continue
        contracts_processed += 1

        # Precompute shared arrays & core.prepare_series per TF for this contract
        prep_by_tf: Dict[str, Dict[str, Any]] = {}
        ohlc_by_tf: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        ma_flags_by_tf: Dict[str, Dict[str, np.ndarray]] = {}
        lego_ctx_by_tf: Dict[str, Dict[str, Any]] = {}
        sb1_raw_by_tf: Dict[str, Dict[int, list]] = {}

        for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
            bs = bars_by_tf.get(tf) or []
            if len(bs) >= 2:
                o_a = np.array([float(b["open"]) for b in bs], dtype=np.float64)
                h_a = np.array([float(b["high"]) for b in bs], dtype=np.float64)
                l_a = np.array([float(b["low"]) for b in bs], dtype=np.float64)
                c_a = np.array([float(b["close"]) for b in bs], dtype=np.float64)
                ohlc_by_tf[tf] = (o_a, h_a, l_a, c_a)
                if tf in TARGET_TFS_5:
                    ma_flags_by_tf[tf] = precompute_ma_context_flags(bs)
            if len(bs) >= 65:
                pr = core.prepare_series(bs, include_long_mas=True)
                core.ensure_long_mas(pr, (50, 120, 168, 300, 600))
                prep_by_tf[tf] = pr
            if tf in TARGET_TFS_5 and len(bs) >= 140:
                lctx = ssl._prepare_micro_lego_ctx(bs, tick)
                lego_ctx_by_tf[tf] = lctx
                if tf in ("60m", "30m", "15m", "10m"):
                    sb1_raw_by_tf[tf] = ssl._scan_sb1_raw_items_live(lctx, tf, min_sig_idx=0)

        def _record_trade(
            fam: str,
            tag: str,
            tf: str,
            entry_idx: int,
            side: int,
            entry_p: float,
            init_sl_p: float,
            exit_res: Dict[str, Any],
        ) -> None:
            bs = bars_by_tf[tf]
            t_end = len(bs) - 1
            if entry_idx < 0 or entry_idx > t_end or not in_dom_by_tf[tf][entry_idx]:
                return
            if entry_idx >= t_end:
                _bump_drop(fam, tag, tf, 1)
                return
            risk_pts = side * (entry_p - init_sl_p)
            if not (math.isfinite(risk_pts) and risk_pts > 0.0):
                _bump_drop(fam, tag, tf, 2)
                return
            r_ticks = risk_pts / tick
            if r_ticks < 4.0 - 1e-12:
                _bump_drop(fam, tag, tf, 0)
                return

            o_a, h_a, l_a, _c_a = ohlc_by_tf[tf]
            mfe_48, y_garb, y_fat_bar, is_rc48 = eval_pure_barrier_h48(
                o_a, h_a, l_a, entry_idx, t_end, side, entry_p, init_sl_p, risk_pts, horizon=48
            )
            x_idx = int(exit_res["exit_idx"])
            x_idx = min(max(entry_idx + 1, x_idx), t_end)
            e_cts = int(bs[entry_idx]["close_ts"])
            x_cts = int(bs[x_idx]["close_ts"])
            if e_cts >= PRE20_CUTOFF_TS or x_cts >= PRE20_CUTOFF_TS:
                raise RuntimeError(f"TRADE_PRE20_CUTOFF_BREACH:{symbol}:{cid}:{tf}:{e_cts}:{x_cts}")
            e_d_idx = int(bs[entry_idx]["d_idx"])
            year = int(str(bs[entry_idx]["trading_date"])[:4])
            cnt_120_240, pro_20_35 = eval_entry_ma_alignment(ma_flags_by_tf[tf], entry_idx, side)

            net_2t = float(exit_res["net_2t_r"])
            gross_r = float(exit_res["gross_r"])
            trade_records.append({
                "strategy_family": fam,
                "strategy_tag": tag,
                "symbol": symbol,
                "sector_id": sector,
                "in_35k_subpool": in_35k,
                "contract_id": cid,
                "tf": tf,
                "year": year,
                "side": int(side),
                "entry_idx": int(entry_idx),
                "exit_idx": x_idx,
                "entry_close_ts": e_cts,
                "exit_close_ts": x_cts,
                "entry_d_idx": e_d_idx,
                "risk_ticks_audit": float(r_ticks),
                "friction_r_2t": float(2.0 / r_ticks),
                "stop_rmb": float(risk_pts * contract_unit),
                "gross_r": gross_r,
                "net_2t_r": net_2t,
                "net_r_cap3": float(max(-1.2, min(3.0, net_2t))),
                "mfe_alive_48": float(mfe_48),
                "y_garbage": int(y_garb),
                "y_fattail_barrier": int(y_fat_bar),
                "y_fattail_realized": int(net_2t >= 3.0),
                "is_right_censored_48": int(is_rc48),
                "bars_held": int(x_idx - entry_idx),
                "is_counter_ma120_240": int(cnt_120_240),
                "is_pro_ma20_35": int(pro_20_35),
                "exit_reason": str(exit_res.get("exit_reason") or ""),
            })

        def _eval_and_record_shadow(
            tag: str,
            tf: str,
            sigs: List[Dict[str, Any]],
            exit_scheme: str,
        ) -> None:
            if not sigs or tf not in prep_by_tf:
                return
            bs = bars_by_tf[tf]
            t_end = len(bs) - 1
            pr = prep_by_tf[tf]
            # Deduplicate exact (entry_idx, side) within same (tag, contract, tf)
            seen_k: set[Tuple[int, int]] = set()
            for sg in sigs:
                e_idx = int(sg["entry_idx"])
                sd = int(sg["side"])
                if (e_idx, sd) in seen_k:
                    continue
                seen_k.add((e_idx, sd))
                if not (0 <= e_idx <= t_end) or not in_dom_by_tf[tf][e_idx]:
                    continue
                if e_idx >= t_end:
                    _bump_drop("SHADOW", tag, tf, 1)
                    continue
                ep = float(sg["entry_p"])
                rk = float(sg["risk"])
                if not (math.isfinite(rk) and rk > 0.0):
                    _bump_drop("SHADOW", tag, tf, 2)
                    continue
                # Effective initial stop matches exact simulator semantics
                if exit_scheme == "X-CH3_Wait3R" and sg.get("sl_p") is not None:
                    sl0 = float(sg["sl_p"])
                    rk_eff = sd * (ep - sl0)
                    if rk_eff <= 0.0:
                        sl0 = ep - sd * rk
                        rk_eff = rk
                else:
                    sl0 = ep - sd * rk
                    rk_eff = rk
                if (rk_eff / tick) < 4.0 - 1e-12:
                    _bump_drop("SHADOW", tag, tf, 0)
                    continue
                xres = simulate_shadow_exit_s23(
                    exit_scheme,
                    e_idx,
                    t_end,
                    sd,
                    ep,
                    sl0,
                    rk_eff,
                    tick,
                    pr,
                    wob_mask=sg.get("_wob_mask"),
                    atr_eff_arr=sg.get("_atr_eff"),
                )
                _record_trade("SHADOW", tag, tf, e_idx, sd, ep, sl0, xres)

        # =====================================================================
        # PART A: SHADOW STRATEGIES (26 in-scope tags)
        # =====================================================================
        # 1. Run48_Base (+ L0_Base / Min3_5MA / M35_Unlock / D6_ContFail), P-H05, F-SB1 across 5 live pairs
        r48_by_tf: Dict[str, Dict[Tuple[int, int], Dict[str, Any]]] = {tf: {} for tf in ("10m", "15m", "30m", "60m")}
        h05_by_tf: Dict[str, Dict[Tuple[int, int], Dict[str, Any]]] = {tf: {} for tf in ("10m", "15m", "30m", "60m")}
        fsb1_by_tf: Dict[str, Dict[Tuple[int, int], Dict[str, Any]]] = {tf: {} for tf in ("10m", "15m", "30m", "60m")}
        pair_maps: Dict[Tuple[str, str], Tuple[Dict[int, List[int]], Dict[int, int]]] = {}

        for mtf, utf in LIVE_5_PAIRS:
            if mtf not in prep_by_tf or utf not in prep_by_tf:
                continue
            ds_M, ds_m = bars_by_tf[mtf], bars_by_tf[utf]
            pM, pm = prep_by_tf[mtf], prep_by_tf[utf]
            mp, m2M = _build_strict_macro_to_micro_map(ds_M, ds_m)
            pair_maps[(mtf, utf)] = (mp, m2M)
            pk = f"{mtf}->{utf}"
            prio = PAIR_PRIO[pk]

            # Run48_Base (raw small_min_stop_ticks=0.0 so C1 sees true <4t/[4,8)t/>=8t; exclude_counter_river=True)
            sigs_48, _ = core.generate_d3_minimal_combo_signals(
                pM,
                pm,
                ds_M,
                ds_m,
                mp,
                mtf,
                utf,
                symbol=symbol,
                tick_size=tick,
                exclude_counter_river=True,
                small_min_stop_ticks=0.0,
            )
            for s in sigs_48:
                key = (int(s["entry_idx"]), int(s["side"]))
                prev = r48_by_tf[utf].get(key)
                if prev is None or prio < int(prev["_prio"]):
                    r48_by_tf[utf][key] = {**s, "_prio": prio}

            # P-H05 (deep fan exclusive of Run48; exclude_counter_river=True per live_monitor)
            sigs_h05 = ssl._scan_eh05_deep_fan_only(
                pM, pm, ds_m, mp, mtf, utf, symbol, symbol, sector, tick, min_sig_idx=0
            )
            for s in sigs_h05:
                if s.get("river_state") == "counter_river_headwind":
                    continue
                key = (int(s["entry_idx"]), int(s["side"]))
                if key not in h05_by_tf[utf]:
                    h05_by_tf[utf][key] = s

            # F-SB1_StepBE
            if utf in sb1_raw_by_tf:
                sigs_f1 = ssl._scan_fsb1_fractal_live(
                    pM, m2M, ds_m, sb1_raw_by_tf[utf], mtf, utf, symbol, symbol, sector, tick
                )
                for s in sigs_f1:
                    key = (int(s["entry_idx"]), int(s["side"]))
                    if key not in fsb1_by_tf[utf]:
                        fsb1_by_tf[utf][key] = s

        # Record Run48_D3_All, its 3 branches, Run48_D6_ContFail, P-H05, F-SB1_StepBE
        r48_passed_idx_by_tf_side: Dict[str, Dict[int, set[int]]] = {}
        for utf in ("10m", "15m", "30m", "60m"):
            r48_list = list(r48_by_tf[utf].values())
            _eval_and_record_shadow("Run48_D3_All", utf, r48_list, "X-0")
            _eval_and_record_shadow("Run48_L0_Base", utf, [s for s in r48_list if s.get("branch") == "L0_Base"], "X-0")
            _eval_and_record_shadow("Run48_Min3_5MA", utf, [s for s in r48_list if s.get("branch") == "Min3_5MA"], "X-0")
            _eval_and_record_shadow("Run48_M35_Unlock", utf, [s for s in r48_list if s.get("branch") == "M35_Unlock"], "X-0")
            _eval_and_record_shadow("Run48_D6_ContFail", utf, r48_list, "X-ContFail_D6")
            _eval_and_record_shadow("P-H05", utf, list(h05_by_tf[utf].values()), "X-CH3")
            _eval_and_record_shadow("F-SB1_StepBE", utf, list(fsb1_by_tf[utf].values()), "X-CH3_StepBE")

            ps_map: Dict[int, set[int]] = {1: set(), -1: set()}
            for s in r48_list:
                ps_map[int(s["side"])].add(int(s["entry_idx"]))
            r48_passed_idx_by_tf_side[utf] = ps_map

        # Table C4: Run48 1-gate Near-Miss scan across the 5 live pairs (dedup per utf, entry_idx, side)
        nm_by_tf: Dict[str, Dict[Tuple[int, int], Dict[str, Any]]] = {tf: {} for tf in ("10m", "15m", "30m", "60m")}
        for mtf, utf in LIVE_5_PAIRS:
            if (mtf, utf) not in pair_maps:
                continue
            mp, _ = pair_maps[(mtf, utf)]
            nms = scan_run48_nearmiss_for_pair(
                prep_by_tf[mtf],
                prep_by_tf[utf],
                bars_by_tf[mtf],
                bars_by_tf[utf],
                mp,
                mtf,
                utf,
                tick,
                r48_passed_idx_by_tf_side[utf],
            )
            for nm in nms:
                k = (int(nm["entry_idx"]), int(nm["side"]))
                prev = nm_by_tf[utf].get(k)
                if prev is None or abs(float(nm["gate_margin"])) < abs(float(prev["gate_margin"])):
                    nm_by_tf[utf][k] = nm

        for utf in ("10m", "15m", "30m", "60m"):
            if utf not in prep_by_tf:
                continue
            bs = bars_by_tf[utf]
            t_end = len(bs) - 1
            pr = prep_by_tf[utf]
            o_a, h_a, l_a, _c_a = ohlc_by_tf[utf]
            for nm in nm_by_tf[utf].values():
                e_idx = int(nm["entry_idx"])
                sd = int(nm["side"])
                if not (0 <= e_idx < t_end) or not in_dom_by_tf[utf][e_idx]:
                    continue
                ep = float(nm["entry_p"])
                sl0 = float(nm["sl_p"])
                rk = float(nm["risk"])
                r_ticks = rk / tick
                if r_ticks < 4.0 - 1e-12:
                    continue
                mfe_48, y_garb, y_fat_bar, is_rc48 = eval_pure_barrier_h48(
                    o_a, h_a, l_a, e_idx, t_end, sd, ep, sl0, rk, horizon=48
                )
                xres = simulate_shadow_exit_s23("X-0", e_idx, t_end, sd, ep, sl0, rk, tick, pr)
                nearmiss_records.append({
                    "symbol": symbol,
                    "sector_id": sector,
                    "contract_id": cid,
                    "tf": utf,
                    "year": int(str(bs[e_idx]["trading_date"])[:4]),
                    "side": sd,
                    "entry_idx": e_idx,
                    "entry_close_ts": int(bs[e_idx]["close_ts"]),
                    "failed_gate_name": str(nm["failed_gate_name"]),
                    "gate_margin": float(nm["gate_margin"]),
                    "risk_ticks_audit": float(r_ticks),
                    "y_garbage": int(y_garb),
                    "y_fattail_barrier": int(y_fat_bar),
                    "net_2t_r": float(xres["net_2t_r"]),
                })

        # 2. P-DRL (1d/2d 3-gear -> 5-bar window -> 15m/30m/60m 3-gear)
        macro_trig_wins: List[Tuple[int, int, int]] = []
        for mtf_d in ("1d", "2d"):
            if mtf_d not in prep_by_tf:
                continue
            sigs_d = ssl._scan_single_chart_gear(
                prep_by_tf[mtf_d], bars_by_tf[mtf_d], mtf_d, symbol, symbol, sector, tick, min_sig_idx=0
            )
            sec_d = TF_SECONDS[mtf_d]
            for sd_item in sigs_d:
                e_cl = int(bars_by_tf[mtf_d][int(sd_item["entry_idx"])]["close_ts"])
                macro_trig_wins.append((e_cl, e_cl + 5 * sec_d, int(sd_item["side"])))

        if macro_trig_wins:
            for utf_sub in ("60m", "30m", "15m"):
                if utf_sub not in prep_by_tf:
                    continue
                sigs_sub = ssl._scan_single_chart_gear(
                    prep_by_tf[utf_sub], bars_by_tf[utf_sub], utf_sub, symbol, symbol, sector, tick, min_sig_idx=0
                )
                drl_hits = []
                for s_sub in sigs_sub:
                    e_cl_s = int(bars_by_tf[utf_sub][int(s_sub["entry_idx"])]["close_ts"])
                    sd_s = int(s_sub["side"])
                    if any(w_sd == sd_s and w0 <= e_cl_s <= w1 for w0, w1, w_sd in macro_trig_wins):
                        drl_hits.append(s_sub)
                _eval_and_record_shadow("P-DRL", utf_sub, drl_hits, "X-CH3")

        # 3. P-G10m (raw 10m gear) & 10m gear plugins
        if "10m" in prep_by_tf:
            sigs_g10 = ssl._scan_single_chart_gear(
                prep_by_tf["10m"], bars_by_tf["10m"], "10m", symbol, symbol, sector, tick, min_sig_idx=0
            )
            _eval_and_record_shadow("P-G10m", "10m", sigs_g10, "X-CH3")
        if "10m" in lego_ctx_by_tf:
            ctx10 = lego_ctx_by_tf["10m"]
            _eval_and_record_shadow(
                "P-G10m_StepBE_W25",
                "10m",
                ssl._scan_gear_plugin_live(
                    ctx10, "10m", symbol, symbol, sector, min_sig_idx=0,
                    max_atr_stop_mult=2.5, min_stop_ticks_small=14.0, with_tier=False,
                    allowed_gears=(1, 2), allowed_river_states=("inside_river_tangle",),
                    pair_prefix="G10m_W25", sig_tag="PG10mW25",
                ),
                "X-CH3_StepBE",
            )
            _eval_and_record_shadow(
                "P-G10m_Char1v2_R2",
                "10m",
                ssl._scan_pg10m_char1v2_r2_live(ctx10, "10m", symbol, symbol, sector, min_sig_idx=0, min_stop_ticks_small=14.0),
                "X-CH3_StepBE",
            )
            _eval_and_record_shadow(
                "P-G10m_Char1v1_R2",
                "10m",
                ssl._scan_pg10m_char1v2_r2_live(
                    ctx10, "10m", symbol, symbol, sector, min_sig_idx=0, min_stop_ticks_small=14.0,
                    wobble_key="char1_v1", pair_prefix="G10m_C1v1R2", sig_tag="PG10mC1v1R2",
                ),
                "X-CH3_StepBE",
            )

        # 4. S-E2_2L3L, M-Fan_Onset, M-Chan_Turn (30m, 60m)
        for tf_m in ("60m", "30m"):
            if tf_m not in prep_by_tf:
                continue
            pr_m, bs_m = prep_by_tf[tf_m], bars_by_tf[tf_m]
            _eval_and_record_shadow("M-Fan_Onset", tf_m, ssl._scan_m1_fan_onset_live(pr_m, bs_m, tf_m, symbol, symbol, sector, tick, min_sig_idx=0), "X-CH3")
            _eval_and_record_shadow("M-Chan_Turn", tf_m, ssl._scan_m2_chan_turn_live(pr_m, bs_m, tf_m, symbol, symbol, sector, tick, min_sig_idx=0), "X-CH3")
            _eval_and_record_shadow("S-E2_2L3L", tf_m, ssl._scan_se2_2l3l_live(bs_m, tf_m, symbol, symbol, sector, tick, min_sig_idx=0, prep=pr_m), "X-CH3")

        # 5. S-B1_Intra & S-B1_StepBE_W25 (10m, 15m, 30m)
        for tf_b1 in ("30m", "15m", "10m"):
            if tf_b1 in prep_by_tf:
                _eval_and_record_shadow(
                    "S-B1_Intra", tf_b1,
                    ssl._scan_sb1_intra_live(bars_by_tf[tf_b1], tf_b1, symbol, symbol, sector, tick, min_sig_idx=0, prep=prep_by_tf[tf_b1]),
                    "X-CH3",
                )
            if tf_b1 in lego_ctx_by_tf and tf_b1 in sb1_raw_by_tf:
                _eval_and_record_shadow(
                    "S-B1_StepBE_W25", tf_b1,
                    ssl._scan_sb1_stepbe_w25_live(lego_ctx_by_tf[tf_b1], sb1_raw_by_tf[tf_b1], tf_b1, symbol, symbol, sector),
                    "X-CH3_StepBE",
                )

        # 6. U3-Wave_Tiered (10m, 30m, 60m)
        for tf_u3 in ("60m", "30m", "10m"):
            if tf_u3 in lego_ctx_by_tf:
                _eval_and_record_shadow(
                    "U3-Wave_Tiered", tf_u3,
                    ssl._scan_u3_wave_live(lego_ctx_by_tf[tf_u3], tf_u3, symbol, symbol, sector, min_sig_idx=0),
                    "X-CH3",
                )

        # 7. WTA-E0 / WTA-Onset & ZC510_All / ZC510_BigA2 (5m..60m)
        for tf_all in TARGET_TFS_5:
            if tf_all not in lego_ctx_by_tf:
                continue
            ctx_a = lego_ctx_by_tf[tf_all]
            _eval_and_record_shadow(
                "WTA-E0_ZC3T_Slope", tf_all,
                ssl._scan_wta_zc3t_slope_live(ctx_a, tf_all, symbol, symbol, sector, min_sig_idx=0, use_onset=False),
                "X-CH3_StepBE",
            )
            _eval_and_record_shadow(
                "WTA-Onset_ZC3T_Slope", tf_all,
                ssl._scan_wta_zc3t_slope_live(ctx_a, tf_all, symbol, symbol, sector, min_sig_idx=0, use_onset=True),
                "X-CH3_StepBE",
            )
            sc_ts = [int(b["close_ts"]) for b in bars_by_tf[tf_all]]
            _eval_and_record_shadow(
                "ZC510_All_NonCR_Wait3R", tf_all,
                ssl._scan_zc510_curv_live(ctx_a, tf_all, symbol, symbol, sector, min_sig_idx=0, use_big_a2=False, strict_close_ts=sc_ts),
                "X-CH3_Wait3R",
            )
            _eval_and_record_shadow(
                "ZC510_All_NonCR_BigA2_Wait3R", tf_all,
                ssl._scan_zc510_curv_live(ctx_a, tf_all, symbol, symbol, sector, min_sig_idx=0, use_big_a2=True, strict_close_ts=sc_ts),
                "X-CH3_Wait3R",
            )

        # 8. LC6-locked shadow strategies (5m, 10m; naturally active on SHFE.ni & SHFE.sn in PRE20)
        for tf_lc in ("10m", "5m"):
            if tf_lc not in lego_ctx_by_tf:
                continue
            ctx_l = lego_ctx_by_tf[tf_lc]
            _eval_and_record_shadow("ZP-5m10m_LC6", tf_lc, ssl._scan_zp_subvalley_lc6_live(ctx_l, tf_lc, symbol, symbol, sector, min_sig_idx=0), "X-CH3_StepBE")
            _eval_and_record_shadow("ZP-5m10m_Skip510", tf_lc, ssl._scan_zp_subvalley_skip510_live(ctx_l, tf_lc, symbol, symbol, sector, min_sig_idx=0), "X-CH3_StepBE")
            _eval_and_record_shadow("NR-P1_B3B_LC6", tf_lc, ssl._scan_nr_p1_b3b_lc6_live(ctx_l, tf_lc, symbol, symbol, sector, min_sig_idx=0), "X-CH3_StepBE")
            _eval_and_record_shadow("NR-P1_B3B_X1d", tf_lc, ssl._scan_nr_p1_b3b_x1d_live(ctx_l, tf_lc, symbol, symbol, sector, min_sig_idx=0), "X-CH3_StepBE_Char1X1d")

        # =====================================================================
        # PART B: RESERVE STRATEGIES (16 frozen incubator/modular strategies)
        # Deduplicated shared contexts across sibling strategies (bit-for-bit identical)
        # On 5m/10m, causal pre-dominant warmup slice (1200 bars on 5m, 900 on 10m;
        # >= 4x max MA300 period) avoids scanning years of pre-dominant bars on monthly contracts
        # while passing full unsliced arrays to exits and V1 HTF ratio checks.
        # =====================================================================
        def _reserve_warmup_offset(tf_name: str, dom_mask_tf: List[bool]) -> Tuple[int, int]:
            first_d = next((idx_d for idx_d, flg in enumerate(dom_mask_tf) if flg), len(dom_mask_tf))
            if first_d >= len(dom_mask_tf):
                return len(dom_mask_tf), first_d
            if tf_name == "5m":
                return max(0, first_d - 1200), first_d
            if tf_name == "10m":
                return max(0, first_d - 900), first_d
            return 0, first_d

        # B1. All 4 Run-196 S-curve v2 tracks (shared precompute_engine_context & dual-track scan)
        for tf in TARGET_TFS_5:
            bs = bars_by_tf.get(tf) or []
            if len(bs) < 50 or tf not in prep_by_tf:
                continue
            dom_mask = in_dom_by_tf[tf]
            off, first_dom = _reserve_warmup_offset(tf, dom_mask)
            if first_dom >= len(bs):
                continue
            t_end = len(bs) - 1
            pr = prep_by_tf[tf]
            o_raw, h_raw, l_raw, c_raw = ohlc_by_tf[tf]
            times_open = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            tf_sec = int(sv2_core._TF_SECONDS.get(tf, 3600))
            strict_cts = [int(b["close_ts"]) for b in bs]

            o_s, h_s, l_s, c_s, t_s = o_raw[off:], h_raw[off:], l_raw[off:], c_raw[off:], times_open[off:]
            if len(c_s) < 50:
                continue
            ctx_v2 = sv2_eng.precompute_engine_context(
                o_s, h_s, l_s, c_s, t_s, tf_sec=tf_sec, shift_p0=True
            )
            loc_min_j = max(0, (first_dom - off) - 25)
            scans_10 = sv2_eng.scan_series_dual_track(ctx_v2, scale_key="10_20_35", min_j=loc_min_j)
            scans_5 = sv2_eng.scan_series_dual_track(ctx_v2, scale_key="5_10_20", min_j=loc_min_j)

            # 3 Wait3R tracks
            for tag_sv, hits_sv in (
                ("cand_scurve_v2_t1_10_20_35", scans_10["track1_b4"]),
                ("cand_scurve_v2_t2_10_20_35", scans_10["track2_b5"]),
                ("cand_scurve_v2_t2_5_10_20", scans_5["track2_b5"]),
            ):
                seen_k: set[Tuple[int, int]] = set()
                for hit in sorted(hits_sv, key=lambda x: (int(x["j"]), int(x["side"]))):
                    j = int(hit["j"]) + off
                    tpk_g = int(hit["t_pk"]) + off
                    sd = int(hit["side"])
                    if (j, sd) in seen_k:
                        continue
                    ep = float(c_raw[j])
                    if not (math.isfinite(ep) and ep > 0.0):
                        continue
                    sl_eff, rk = sv1_core.compute_unified_stop(h_raw, l_raw, c_raw, tpk_g, j, sd, tick)
                    if not (math.isfinite(sl_eff) and sl_eff > 0.0 and math.isfinite(rk) and rk > 0.0):
                        continue
                    if (rk / tick) < 8.0:
                        continue
                    seen_k.add((j, sd))
                    if not dom_mask[j]:
                        continue
                    if j >= t_end:
                        _bump_drop("RESERVE", tag_sv, tf, 1)
                        continue
                    rk_eff = sd * (ep - sl_eff)
                    if not (math.isfinite(rk_eff) and rk_eff > 0.0):
                        _bump_drop("RESERVE", tag_sv, tf, 2)
                        continue
                    if (rk_eff / tick) < 4.0 - 1e-12:
                        _bump_drop("RESERVE", tag_sv, tf, 0)
                        continue
                    xres = simulate_shadow_exit_s23("X-CH3_Wait3R", j, t_end, sd, ep, sl_eff, rk_eff, tick, pr)
                    _record_trade("RESERVE", tag_sv, tf, j, sd, ep, sl_eff, xres)

            # 4th track: cand_scurve_v2_t1_5_10_20_e3 (reuses scans_5["track1_b4"])
            hits_e3 = sorted(scans_5["track1_b4"], key=lambda x: (int(x["j"]), int(x["side"])))
            if hits_e3:
                s1_peak_map: Dict[Tuple[int, int], float] = {}
                for hit in hits_e3:
                    j_h, sd_h = int(hit["j"]) + off, int(hit["side"])
                    t0_h, tpk_h = int(hit["t0"]) + off, int(hit["t_pk"]) + off
                    if 0 <= t0_h <= tpk_h <= j_h < len(bs):
                        s1_peak_map[(j_h, sd_h)] = float(np.max(h_raw[t0_h : tpk_h + 1])) if sd_h == 1 else float(np.min(l_raw[t0_h : tpk_h + 1]))
                rctx_e3 = {
                    "ready": True, "symbol": symbol, "tf": tf, "f": 5, "n_bars": len(bs),
                    "o_raw": o_raw, "h_raw": h_raw, "l_raw": l_raw, "c_raw": c_raw,
                    "times_c": times_open + tf_sec, "tick": tick,
                    "cost_info": {"tick": tick, "pure_1t_price": tick, "pure_2t_price": 2.0 * tick, "d57_price": tick, "d57_on_price": tick},
                    "s1_peak_map": s1_peak_map, "ectx_by_side": {},
                }
                seen_k = set()
                for hit in hits_e3:
                    j = int(hit["j"]) + off
                    tpk_g = int(hit["t_pk"]) + off
                    sd = int(hit["side"])
                    if (j, sd) in seen_k:
                        continue
                    ep = float(c_raw[j])
                    if not (math.isfinite(ep) and ep > 0.0):
                        continue
                    sl_eff, rk = sv1_core.compute_unified_stop(h_raw, l_raw, c_raw, tpk_g, j, sd, tick)
                    if not (math.isfinite(sl_eff) and sl_eff > 0.0 and math.isfinite(rk) and rk > 0.0):
                        continue
                    if (rk / tick) < 8.0:
                        continue
                    seen_k.add((j, sd))
                    if not dom_mask[j]:
                        continue
                    if j >= t_end:
                        _bump_drop("RESERVE", "cand_scurve_v2_t1_5_10_20_e3", tf, 1)
                        continue
                    rk_eff = sd * (ep - sl_eff)
                    if not (math.isfinite(rk_eff) and rk_eff > 0.0):
                        _bump_drop("RESERVE", "cand_scurve_v2_t1_5_10_20_e3", tf, 2)
                        continue
                    if (rk_eff / tick) < 4.0 - 1e-12:
                        _bump_drop("RESERVE", "cand_scurve_v2_t1_5_10_20_e3", tf, 0)
                        continue
                    tr_in = {
                        "symbol": symbol, "sym": symbol, "micro_tf": tf,
                        "entry_idx": j, "sig_idx": j, "side": sd,
                        "entry_p": ep, "entry_price": ep, "sl_p": sl_eff, "sl_price": sl_eff,
                        "risk": rk_eff, "tick_size": tick, "_strict_close_ts": strict_cts,
                    }
                    raw_ex = st_sv2_t1_51020_e3.EXIT_FN(tr_in, bs, pr, bars_by_tf, rctx_e3)
                    xres = adapt_reserve_exit_s23(raw_ex, o_raw, c_raw, j, t_end, sd, ep, rk_eff, tick)
                    _record_trade("RESERVE", "cand_scurve_v2_t1_5_10_20_e3", tf, j, sd, ep, sl_eff, xres)

        # B2. All 4 S-curve Evo2 strategies (ONE scan_scurve_evolved_v2(full_ab_it) + shared V1 HTF gate)
        for tf in TARGET_TFS_5:
            bs = bars_by_tf.get(tf) or []
            if len(bs) < 80 or tf not in prep_by_tf:
                continue
            dom_mask = in_dom_by_tf[tf]
            off, first_dom = _reserve_warmup_offset(tf, dom_mask)
            if first_dom >= len(bs):
                continue
            t_end = len(bs) - 1
            pr = prep_by_tf[tf]
            o_raw, h_raw, l_raw, c_raw = ohlc_by_tf[tf]
            times_open = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            times_c_e = np.array([st_evo2_full_v1._strict_close_ts_bar(b, tf) for b in bs], dtype=np.int64)
            strict_cts = [int(b["close_ts"]) for b in bs]

            o_s, h_s, l_s, c_s, t_s = o_raw[off:], h_raw[off:], l_raw[off:], c_raw[off:], times_open[off:]
            if len(c_s) < 80:
                continue
            scan_min_j = max(0, (first_dom - off) - 25)
            scan_res = evo2.scan_scurve_evolved_v2(
                o_s, h_s, l_s, c_s, times=t_s, mode="full_ab_it", min_j=scan_min_j
            )
            full_events = scan_res["events"]
            gold_events = evo1._causal_cooldown_dedup(
                list(scan_res["tier_a"]) + list(scan_res["tier_c_it"]), cooldown=evo1.DEDUP_COOLDOWN
            )
            need_ctx_reg = any(int(ev.get("t_pk", -1)) < 0 for ev in full_events) or any(
                int(ev.get("t_pk", -1)) < 0 for ev in gold_events
            )
            ctx_reg_s = precompute_multi_s_v5_context(o_s, h_s, l_s, c_s) if need_ctx_reg else None

            def _build_evo2_sigs(ev_list: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[Tuple[int, int], Dict[str, Any]]]:
                sigs_o: List[Dict[str, Any]] = []
                emap_o: Dict[Tuple[int, int], Dict[str, Any]] = {}
                for ev in ev_list:
                    j_loc = int(ev["j"])
                    j_e = j_loc + off
                    sd_e = int(ev["side"])
                    ep_e = float(c_raw[j_e])
                    if not (math.isfinite(ep_e) and ep_e > 0.0):
                        continue
                    sl_e, rk_e, tpk_loc = resolve_evolved_stop_for_event(h_s, l_s, c_s, ev, tick, ctx_reg=ctx_reg_s)
                    if not (math.isfinite(sl_e) and sl_e > 0.0 and math.isfinite(rk_e) and rk_e > 0.0):
                        continue
                    if (rk_e / tick) < 8.0:
                        continue
                    tc_e = int(ev["evo_tier"])
                    sc_e = str(ev["scale"])
                    sigs_o.append({
                        "sig_idx": j_e, "entry_idx": j_e, "side": sd_e, "entry_p": ep_e,
                        "sl_price": sl_e, "sl_p": sl_e, "risk": rk_e, "evo_tier": tc_e, "scale": sc_e,
                    })
                    emap_o[(j_e, sd_e)] = {"evo_tier": tc_e, "scale": sc_e}
                return sigs_o, emap_o

            full_sigs, full_emap = _build_evo2_sigs(full_events)
            gold_sigs, gold_emap = _build_evo2_sigs(gold_events)

            # Shared V1 HTF OppTB2MA veto keys (uses FULL unsliced times_open & times_c_e!)
            vetoed_gold_keys: set[Tuple[int, int]] = set()
            gold_cand_keys = {
                (int(s["sig_idx"]), int(s["side"]))
                for s in (full_sigs + gold_sigs)
                if int(s["evo_tier"]) != evo2.EVO_TIER_B_V2_EARLY_REV and dom_mask[int(s["sig_idx"])]
            }
            if gold_cand_keys:
                p_bars_map = st_evo2_full_v2._resolve_parent_bars_by_tf(symbol, tf, int(times_c_e[-1]), bars_by_tf)
                p_ctxs = []
                for tf_p, p_bs in p_bars_map.items():
                    pc = st_evo2_full_v2._get_parent_tb2_context(symbol, tf_p, p_bs)
                    if pc is not None:
                        p_ctxs.append(pc)
                if p_ctxs:
                    for jv, sdv in gold_cand_keys:
                        if st_evo2_full_v2._is_gold_vetoed_by_v1(jv, sdv, times_open, times_c_e, p_ctxs):
                            vetoed_gold_keys.add((jv, sdv))

            shared_stre: Dict[int, Dict[str, Any]] = {}
            base_cost = {"tick": tick, "pure_1t_price": tick, "pure_2t_price": 2.0 * tick, "d57_price": tick, "d57_on_price": tick}
            evo2_specs = (
                ("cand_scurve_evo2_full_routed", "full_ab_it", full_sigs, full_emap, False),
                ("cand_scurve_evo2_full_routed_v2", "full_ab_it", full_sigs, full_emap, True),
                ("cand_scurve_evo2_gold_ait_5m_2d", "gold_a_it", gold_sigs, gold_emap, False),
                ("cand_scurve_evo2_gold_ait_5m_2d_v2", "gold_a_it", gold_sigs, gold_emap, True),
            )
            for tag_e, mode_e, sigs_e, emap_e, apply_v1 in evo2_specs:
                b_ctx = {
                    "ready": True, "symbol": symbol, "tf": tf, "mode": mode_e, "n_bars": len(bs),
                    "o_raw": o_raw, "h_raw": h_raw, "l_raw": l_raw, "c_raw": c_raw,
                    "times_c": times_c_e, "tick": tick, "cost_info": base_cost,
                    "signals": sigs_e, "event_map": emap_e, "stre_ctx_by_side": shared_stre,
                }
                seen_k = set()
                for sg in sigs_e:
                    j_e = int(sg["entry_idx"])
                    sd_e = int(sg["side"])
                    if (j_e, sd_e) in seen_k:
                        continue
                    if apply_v1 and int(sg["evo_tier"]) != evo2.EVO_TIER_B_V2_EARLY_REV and (j_e, sd_e) in vetoed_gold_keys:
                        continue
                    seen_k.add((j_e, sd_e))
                    if not dom_mask[j_e]:
                        continue
                    if j_e >= t_end:
                        _bump_drop("RESERVE", tag_e, tf, 1)
                        continue
                    ep_e, sl_e, rk_e = float(sg["entry_p"]), float(sg["sl_p"]), float(sg["risk"])
                    if (rk_e / tick) < 4.0 - 1e-12:
                        _bump_drop("RESERVE", tag_e, tf, 0)
                        continue
                    tr_in = {
                        **sg, "symbol": symbol, "sym": symbol, "micro_tf": tf,
                        "entry_price": ep_e, "_strict_close_ts": strict_cts,
                    }
                    raw_ex = st_evo2_full_v1.EXIT_FN_WITH_MODE(tr_in, bs, pr, bars_by_tf, b_ctx, mode=mode_e)
                    xres = adapt_reserve_exit_s23(raw_ex, o_raw, c_raw, j_e, t_end, sd_e, ep_e, rk_e, tick)
                    _record_trade("RESERVE", tag_e, tf, j_e, sd_e, ep_e, sl_e, xres)

        # B3. Both HighWR strategies (cand_highwr_evo3_ds4_3m_1d + cand_highwr_routed_v2_x0_3m_1d)
        # Share pctx, bctx, sac2_ctx, tyv_ctx, wqp1_ctx, wqp2_ctx, ds_ctx, evo3_ctx & evo_raw!
        for tf in ("5m", "10m", "30m", "60m"):
            bs = bars_by_tf.get(tf) or []
            if len(bs) < st_hw_routed.WARMUP_BARS + 5 or tf not in prep_by_tf:
                continue
            dom_mask = in_dom_by_tf[tf]
            off, first_dom = _reserve_warmup_offset(tf, dom_mask)
            if first_dom >= len(bs):
                continue
            t_end = len(bs) - 1
            o_raw, h_raw, l_raw, c_raw = ohlc_by_tf[tf]
            strict_cts_arr = np.array([int(b["close_ts"]) for b in bs], dtype=np.int64)

            o_s, h_s, l_s, c_s = o_raw[off:], h_raw[off:], l_raw[off:], c_raw[off:]
            strict_cts_s = strict_cts_arr[off:]
            n_s = len(c_s)
            if n_s < st_hw_routed.WARMUP_BARS + 5:
                continue

            pctx = st_hw_routed.precompute_ma_primitives_context(o_s, h_s, l_s, c_s, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
            bctx = st_hw_routed.precompute_box_ma_comp_context(o_s, h_s, l_s, c_s, shared_prim_ctx=pctx)
            sac2_ctx = st_hw_routed.precompute_seq_arc_cascade_v2_context(o_s, h_s, l_s, c_s, shared_prim_ctx=pctx, shared_box_ctx=bctx)
            tyv_ctx = st_hw_routed.precompute_trend_youth_vigor_context(o_s, h_s, l_s, c_s, shared_prim_ctx=pctx, shared_box_ctx=bctx)
            wqp1_ctx = st_hw_routed.precompute_window_queue_pinch_context(o_s, h_s, l_s, c_s, shared_prim_ctx=pctx)
            wqp2_ctx = st_hw_routed.precompute_window_queue_pinch_v2_context(
                o_s, h_s, l_s, c_s, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
            )
            ds_ctx = st_hw_routed.precompute_dualspeed_exit_v3_context(
                o_s, h_s, l_s, c_s, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_wqp_v1_ctx=wqp1_ctx
            )
            min_evo, min_fast, enf_youth, apply_wqp = st_hw_routed.tf_shield_params(tf)

            evo3_ctx = st_hw_routed.precompute_scurve_evo3_v2_context(
                o_s, h_s, l_s, c_s, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
            )
            evo_raw: List[Dict[str, Any]] = []
            for sd in (1, -1):
                evo_raw.extend(
                    st_hw_routed.scan_scurve_evo3_v2_entries(
                        evo3_ctx, sd, tick=tick, formulation=st_hw_routed.EVO3_V2_F3_SHIELDED_HIGHWR,
                        min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
                    )
                )
            evo_raw = [s for s in evo_raw if st_hw_routed.WARMUP_BARS <= int(s["j"]) + off and int(s["j"]) < n_s]

            icr_ctx = st_hw_routed.precompute_inflight_curv_rainbow_v2_context(
                o_s, h_s, l_s, c_s, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
            )
            scs_ctx = st_hw_routed.precompute_steep_corridor_sync_v2_context(
                o_s, h_s, l_s, c_s, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
            )
            icr_raw: List[Dict[str, Any]] = []
            scs_raw: List[Dict[str, Any]] = []
            for sd in (1, -1):
                icr_raw.extend(
                    st_hw_routed.scan_inflight_curv_rainbow_v2_entries(
                        icr_ctx, sd, tick=tick, formulation=st_hw_routed.ICR_V2_F3_SHIELDED_HIGHWR,
                        min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
                    )
                )
                scs_raw.extend(
                    st_hw_routed.scan_steep_corridor_sync_v2_entries(
                        scs_ctx, sd, tick=tick, formulation=st_hw_routed.SCS_V2_F3_PRORAIL_HIGHWR,
                        min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
                    )
                )
            icr_raw = [s for s in icr_raw if st_hw_routed.WARMUP_BARS <= int(s["j"]) + off and int(s["j"]) < n_s]
            scs_raw = [s for s in scs_raw if st_hw_routed.WARMUP_BARS <= int(s["j"]) + off and int(s["j"]) < n_s]

            routed_raw = st_hw_routed.route_highwr_entries_for_tf(tf, evo_raw, icr_raw, scs_raw)
            hw_cost = {"tick": tick, "pure_1t_price": tick, "pure_2t_price": 2.0 * tick, "d57_price": 1.25 * tick, "d57_on_price": 1.40 * tick}

            for tag_hw, chosen_list, pol_hw in (
                ("cand_highwr_evo3_ds4_3m_1d", evo_raw, ds_v3.DS4_PROFITLOCK_065_NETPOS),
                ("cand_highwr_routed_v2_x0_3m_1d", routed_raw, ds_v3.X0_STEPBE_BASE),
            ):
                seen_k = set()
                for e_hw in sorted(chosen_list, key=lambda r: (int(r["j"]), -int(r["side"]))):
                    j_loc = int(e_hw["j"])
                    j_h = j_loc + off
                    sd_h = int(e_hw["side"])
                    if (j_h, sd_h) in seen_k:
                        continue
                    ep_h = float(c_raw[j_h])
                    sl_h = float(e_hw.get("sl_p", e_hw.get("sl_price")))
                    rk_h = float(e_hw.get("risk", e_hw.get("risk_denom", abs(ep_h - sl_h))))
                    if not (math.isfinite(ep_h) and ep_h > 0.0 and math.isfinite(sl_h) and sl_h > 0.0 and rk_h > 0.0):
                        continue
                    seen_k.add((j_h, sd_h))
                    if not dom_mask[j_h]:
                        continue
                    if j_h >= t_end:
                        _bump_drop("RESERVE", tag_hw, tf, 1)
                        continue
                    rk_eff = sd_h * (ep_h - sl_h)
                    if not (math.isfinite(rk_eff) and rk_eff > 0.0):
                        _bump_drop("RESERVE", tag_hw, tf, 2)
                        continue
                    if (rk_eff / tick) < 4.0 - 1e-12:
                        _bump_drop("RESERVE", tag_hw, tf, 0)
                        continue
                    sf_h = int(e_hw.get("scale_f", 10))
                    sm_h = int(e_hw.get("scale_m", 20))
                    sim_raw = ds_v3.simulate_dualspeed_exit_v3_causal(
                        ds_ctx, j_loc, n_s - 1, sd_h, sl_h, rk_eff, hw_cost, strict_cts_s,
                        policy=pol_hw, scale_f=sf_h, scale_m=sm_h,
                    )
                    gross_hw = float(sim_raw["gross_r"])
                    raw_ex = {
                        "exit_idx": int(sim_raw["exit_idx"]) + off,
                        "exit_price": float(ep_h + sd_h * gross_hw * max(rk_eff, tick)),
                        "ret_r": gross_hw,
                        "exit_reason": str(sim_raw["exit_reason"]),
                    }
                    xres = adapt_reserve_exit_s23(raw_ex, o_raw, c_raw, j_h, t_end, sd_h, ep_h, rk_eff, tick)
                    _record_trade("RESERVE", tag_hw, tf, j_h, sd_h, ep_h, sl_h, xres)

        # B4. Remaining 6 lightweight modular quant_lib/strategies/ recipes
        for tag_r, mod in direct_reserve_mods.items():
            mod_tfs = tuple(tf for tf in getattr(mod, "TIMEFRAMES", TARGET_TFS_5) if tf in TARGET_TFS_5)
            reg_fn = getattr(mod, "REGIME_FN", None)
            gate_fn = getattr(mod, "REGIME_GATE_FN", None)
            ent_fn = getattr(mod, "ENTRY_FN", None) or getattr(mod, "detect_signals", None)
            ex_fn = getattr(mod, "EXIT_FN", None)
            ex_scheme = str(getattr(mod, "EXIT_SCHEME", "X-CH3_StepBE"))

            for tf in mod_tfs:
                bs = bars_by_tf.get(tf) or []
                if len(bs) < 80 or tf not in prep_by_tf:
                    continue
                t_end = len(bs) - 1
                pr = prep_by_tf[tf]
                o_a, _h_a, _l_a, c_a = ohlc_by_tf[tf]
                strict_cts = [int(b["close_ts"]) for b in bs]

                if tag_r == "strat_ma_lego_arc60_line35_s20_v1":
                    # ENTRY_FN already computes REGIME_FN & filters via REGIME_GATE_FN internally
                    rctx = None
                    raw_sigs = ent_fn(symbol, tf, bs, bars_by_tf)
                else:
                    rctx = reg_fn(symbol, tf, bs, bars_by_tf) if callable(reg_fn) else None
                    raw_sigs = ent_fn(symbol, tf, bs, bars_by_tf) if callable(ent_fn) else []
                    if callable(gate_fn):
                        raw_sigs = [s for s in raw_sigs if gate_fn(s, rctx)]

                seen_k = set()
                for sg in raw_sigs:
                    e_idx = int(sg.get("entry_idx", sg.get("sig_idx", -1)))
                    sd = int(sg["side"])
                    if (e_idx, sd) in seen_k:
                        continue
                    seen_k.add((e_idx, sd))
                    if not (0 <= e_idx <= t_end) or not in_dom_by_tf[tf][e_idx]:
                        continue
                    if e_idx >= t_end:
                        _bump_drop("RESERVE", tag_r, tf, 1)
                        continue
                    ep = float(sg.get("entry_p", bs[e_idx]["close"]))
                    sl_raw = sg.get("sl_p", sg.get("sl_price", sg.get("stop_price")))
                    if sl_raw is None:
                        _bump_drop("RESERVE", tag_r, tf, 2)
                        continue
                    sl0 = float(sl_raw)
                    rk_eff = sd * (ep - sl0)
                    if not (math.isfinite(rk_eff) and rk_eff > 0.0):
                        _bump_drop("RESERVE", tag_r, tf, 2)
                        continue
                    if (rk_eff / tick) < 4.0 - 1e-12:
                        _bump_drop("RESERVE", tag_r, tf, 0)
                        continue

                    if callable(ex_fn):
                        if isinstance(rctx, dict) and isinstance(rctx.get("cost_info"), dict):
                            ci = rctx["cost_info"]
                            ci.setdefault("tick", tick)
                            ci.setdefault("pure_1t_price", tick)
                            ci.setdefault("pure_2t_price", 2.0 * tick)
                            ci.setdefault("d57_price", 1.25 * tick)
                            ci.setdefault("d57_on_price", 1.40 * tick)
                        tr_in = {
                            **sg,
                            "symbol": symbol,
                            "sym": symbol,
                            "micro_tf": tf,
                            "entry_idx": e_idx,
                            "sig_idx": e_idx,
                            "side": sd,
                            "entry_p": ep,
                            "entry_price": ep,
                            "sl_p": sl0,
                            "sl_price": sl0,
                            "risk": rk_eff,
                            "tick_size": tick,
                            "_strict_close_ts": strict_cts,
                        }
                        raw_ex = ex_fn(tr_in, bs, pr, bars_by_tf, rctx)
                        xres = adapt_reserve_exit_s23(raw_ex, o_a, c_a, e_idx, t_end, sd, ep, rk_eff, tick)
                    else:
                        xres = simulate_shadow_exit_s23(ex_scheme, e_idx, t_end, sd, ep, sl0, rk_eff, tick, pr)
                    _record_trade("RESERVE", tag_r, tf, e_idx, sd, ep, sl0, xres)

        # Clear module-level LRU caches after each contract to keep RSS low on 8GB M1
        for mod in all_cache_mods:
            for attr_name in ("_BUNDLE_CACHE", "_SCAN_CACHE", "_PARENT_TB2_CACHE", "_DISK_HTF_CACHE"):
                obj = getattr(mod, attr_name, None)
                if isinstance(obj, dict):
                    obj.clear()
        gc.collect()

    # Save per-symbol caches to disk
    sym_tr_dir = OUT_ROOT / "evidence" / "_sym_trades"
    sym_nm_dir = OUT_ROOT / "evidence" / "_sym_nearmiss"
    sym_meta_dir = OUT_ROOT / "evidence" / "_sym_meta"
    sym_tr_dir.mkdir(parents=True, exist_ok=True)
    sym_nm_dir.mkdir(parents=True, exist_ok=True)
    sym_meta_dir.mkdir(parents=True, exist_ok=True)

    tr_df = pd.DataFrame(trade_records)
    nm_df = pd.DataFrame(nearmiss_records)
    tr_fp = sym_tr_dir / f"{sym_dir}.parquet"
    nm_fp = sym_nm_dir / f"{sym_dir}.parquet"
    tr_df.to_parquet(tr_fp, index=False)
    nm_df.to_parquet(nm_fp, index=False)

    drop_rows = [
        {"symbol": symbol, "strategy_family": k[0], "strategy_tag": k[1], "tf": k[2],
         "n_lt4_dropped": v[0], "n_unfilled_dropped": v[1], "n_invalid_stop_dropped": v[2]}
        for k, v in drop_counts.items()
    ]
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0)
    elapsed = round(time.perf_counter() - t0, 2)
    sym_res = {
        "symbol": symbol,
        "contracts_processed": contracts_processed,
        "n_trades_ge4": int(len(tr_df)),
        "n_nearmiss_ge4": int(len(nm_df)),
        "max_close_ts": int(max_cts_seen),
        "drop_rows": drop_rows,
        "elapsed_sec": elapsed,
        "peak_rss_mb": round(rss_mb, 2),
    }
    (sym_meta_dir / f"{sym_dir}.json").write_text(
        json.dumps(sym_res, ensure_ascii=False), encoding="utf-8"
    )
    return sym_res


def _compute_archetype_hint(row: Dict[str, Any]) -> str:
    """Descriptive empirical archetype hint per WO-1 Section 3.3 item 2 (non-binding)."""
    if row["n_raw"] < 20:
        return "LOW_SAMPLE_N_LT_20"
    if row["counter_ma120_240_rate"] > 0.60:
        return "COUNTER_RIVER_CANDIDATE"
    if row["median_hold_bars"] <= 8.0 and row["winrate_net_2t"] >= 0.55 and row["y_fattail_realized_net_rate"] < 0.03:
        return "SHORT_PULSE_CANDIDATE"
    if row["winrate_net_2t"] >= 0.50 and row["y_fattail_realized_net_rate"] < 0.03:
        return "HIGH_WR_SHORT_LOCK_CANDIDATE"
    if row["y_fattail_barrier_rate"] >= 0.05 and row["pro_ma20_35_rate"] >= 0.55:
        return "TREND_FATTAIL_CANDIDATE"
    return "MIXED_OR_HYBRID_PROFILE"


def _aggregate_tables_and_routing(
    tr_df: pd.DataFrame,
    nm_df: pd.DataFrame,
    drops_df: pd.DataFrame,
    inv_df: pd.DataFrame,
) -> Dict[str, Any]:
    """Build C1, C2, C3, C4 CSVs and Section 3.4 automatic routing verification JSON."""
    # Assert strictly PRE20 & field hygiene
    if len(tr_df) > 0:
        mx_e = int(tr_df["entry_close_ts"].max())
        mx_x = int(tr_df["exit_close_ts"].max())
        if max(mx_e, mx_x) >= PRE20_CUTOFF_TS:
            raise RuntimeError(f"AGG_PRE20_VIOLATION:{mx_e},{mx_x}")
        # Verify every symbol is in 5 commodity sectors
        for s in tr_df["symbol"].unique():
            _ = get_sector_5_strict(s)

    # -------------------------------------------------------------------------
    # Table C1: volume, N_eff, friction_r_2t quantiles, 35k median stop RMB
    # -------------------------------------------------------------------------
    c1_rows: List[Dict[str, Any]] = []
    # Map (fam, tag) from inventory so even 0-trade strategies appear cleanly
    all_strats = list(zip(inv_df["strategy_family"], inv_df["strategy_tag"]))

    drop_map: Dict[Tuple[str, str, str], Tuple[int, int, int]] = {}
    if len(drops_df) > 0:
        dg = drops_df.groupby(["strategy_family", "strategy_tag", "tf"])[
            ["n_lt4_dropped", "n_unfilled_dropped", "n_invalid_stop_dropped"]
        ].sum()
        for idx_k, r in dg.iterrows():
            drop_map[(str(idx_k[0]), str(idx_k[1]), str(idx_k[2]))] = (
                int(r["n_lt4_dropped"]), int(r["n_unfilled_dropped"]), int(r["n_invalid_stop_dropped"])
            )

    def _calc_neff(sub: pd.DataFrame) -> int:
        if len(sub) == 0:
            return 0
        _, n_cc = assign_wave_clusters_exact(
            sub["sector_id"].tolist(),
            sub["side"].to_numpy(dtype=np.int64),
            sub["entry_close_ts"].to_numpy(dtype=np.int64),
            sub["exit_close_ts"].to_numpy(dtype=np.int64),
            sub["entry_d_idx"].to_numpy(dtype=np.int64),
        )
        return int(n_cc)

    for fam, tag in all_strats:
        sub_s = tr_df[tr_df["strategy_tag"] == tag] if len(tr_df) > 0 else pd.DataFrame()
        for tf_lbl in list(TARGET_TFS_5) + ["ALL_5_60M"]:
            if tf_lbl == "ALL_5_60M":
                sub = sub_s
                n_lt4 = sum(drop_map.get((fam, tag, t), (0, 0, 0))[0] for t in TARGET_TFS_5)
                n_unf = sum(drop_map.get((fam, tag, t), (0, 0, 0))[1] for t in TARGET_TFS_5)
                n_inv = sum(drop_map.get((fam, tag, t), (0, 0, 0))[2] for t in TARGET_TFS_5)
            else:
                sub = sub_s[sub_s["tf"] == tf_lbl] if len(sub_s) > 0 else pd.DataFrame()
                n_lt4, n_unf, n_inv = drop_map.get((fam, tag, tf_lbl), (0, 0, 0))

            n_ge4 = int(len(sub))
            if n_ge4 == 0 and n_lt4 == 0 and tf_lbl != "ALL_5_60M":
                continue

            sub_48 = sub[sub["risk_ticks_audit"] < 8.0] if n_ge4 > 0 else pd.DataFrame()
            sub_ge8 = sub[sub["risk_ticks_audit"] >= 8.0] if n_ge4 > 0 else pd.DataFrame()
            n_48 = int(len(sub_48))
            n_ge8 = int(len(sub_ge8))
            neff_48 = _calc_neff(sub_48)
            neff_ge8 = _calc_neff(sub_ge8)
            neff_ge4 = _calc_neff(sub)
            tot_raw_incl_lt4 = n_ge4 + n_lt4
            lt4_rate = (n_lt4 / tot_raw_incl_lt4) if tot_raw_incl_lt4 > 0 else 0.0
            mult = (n_ge4 / neff_ge4) if neff_ge4 > 0 else 0.0

            if n_ge4 > 0:
                fr = sub["friction_r_2t"].to_numpy(dtype=np.float64)
                p10, p25, p50, p75, p90 = [float(x) for x in np.percentile(fr, [10, 25, 50, 75, 90])]
                sub35 = sub[sub["in_35k_subpool"] == 1]
                med_rmb_35k = float(sub35["stop_rmb"].median()) if len(sub35) > 0 else np.nan
            else:
                p10 = p25 = p50 = p75 = p90 = med_rmb_35k = np.nan

            c1_rows.append({
                "strategy_family": fam,
                "strategy_tag": tag,
                "timeframe": tf_lbl,
                "n_raw_lt4_dropped": n_lt4,
                "lt4_dropped_rate": round(lt4_rate, 6),
                "n_unfilled_boundary_dropped": n_unf,
                "n_invalid_stop_dropped": n_inv,
                "n_raw_4_to_8": n_48,
                "n_eff_4_to_8": neff_48,
                "n_raw_ge8": n_ge8,
                "n_eff_ge8": neff_ge8,
                "n_raw_ge4": n_ge4,
                "n_eff_ge4": neff_ge4,
                "cluster_multiplicity": round(mult, 4),
                "friction_r_p10": round(p10, 4) if np.isfinite(p10) else "",
                "friction_r_p25": round(p25, 4) if np.isfinite(p25) else "",
                "friction_r_p50": round(p50, 4) if np.isfinite(p50) else "",
                "friction_r_p75": round(p75, 4) if np.isfinite(p75) else "",
                "friction_r_p90": round(p90, 4) if np.isfinite(p90) else "",
                "median_actual_stop_rmb_35k": round(med_rmb_35k, 2) if np.isfinite(med_rmb_35k) else "",
            })

    c1_df = pd.DataFrame(c1_rows)
    c1_df.to_csv(OUT_ROOT / "tables" / "task_c1_volume_neff_friction.csv", index=False)

    # -------------------------------------------------------------------------
    # Table C2: Archetype return profile (GE4_ALL and GE8_LOW_FRIC)
    # -------------------------------------------------------------------------
    c2_rows: List[Dict[str, Any]] = []
    for fam, tag in all_strats:
        sub_s = tr_df[tr_df["strategy_tag"] == tag] if len(tr_df) > 0 else pd.DataFrame()
        for tf_lbl in list(TARGET_TFS_5) + ["ALL_5_60M"]:
            sub_tf = sub_s if tf_lbl == "ALL_5_60M" else (sub_s[sub_s["tf"] == tf_lbl] if len(sub_s) > 0 else pd.DataFrame())
            for tier_lbl in ("GE4_ALL", "GE8_LOW_FRIC"):
                sub = sub_tf if tier_lbl == "GE4_ALL" else (sub_tf[sub_tf["risk_ticks_audit"] >= 8.0] if len(sub_tf) > 0 else pd.DataFrame())
                n_raw = int(len(sub))
                if n_raw == 0 and tf_lbl != "ALL_5_60M":
                    continue
                if n_raw == 0:
                    c2_rows.append({
                        "strategy_family": fam,
                        "strategy_tag": tag,
                        "timeframe": tf_lbl,
                        "friction_tier": tier_lbl,
                        "n_raw": 0,
                        "n_eff": 0,
                        "winrate_net_2t": "",
                        "mean_gross_r": "",
                        "mean_net_r_2t": "",
                        "median_net_r_2t": "",
                        "std_net_r_2t": "",
                        "mean_net_r_cap3": "",
                        "profit_factor_net_2t": "",
                        "mfe_alive_p50": "",
                        "mfe_alive_p75": "",
                        "mfe_alive_p90": "",
                        "y_garbage_rate": "",
                        "y_fattail_barrier_rate": "",
                        "n_fat_barrier_waves": 0,
                        "y_fattail_realized_net_rate": "",
                        "n_fat_realized_waves": 0,
                        "right_censored_48_rate": "",
                        "mean_hold_bars": "",
                        "median_hold_bars": "",
                        "counter_ma120_240_rate": "",
                        "pro_ma20_35_rate": "",
                        "empirical_archetype_hint": "ZERO_TRADES",
                    })
                    continue

                wids, n_eff = assign_wave_clusters_exact(
                    sub["sector_id"].tolist(),
                    sub["side"].to_numpy(dtype=np.int64),
                    sub["entry_close_ts"].to_numpy(dtype=np.int64),
                    sub["exit_close_ts"].to_numpy(dtype=np.int64),
                    sub["entry_d_idx"].to_numpy(dtype=np.int64),
                )
                net2 = sub["net_2t_r"].to_numpy(dtype=np.float64)
                gross = sub["gross_r"].to_numpy(dtype=np.float64)
                cap3 = sub["net_r_cap3"].to_numpy(dtype=np.float64)
                mfe = sub["mfe_alive_48"].to_numpy(dtype=np.float64)
                hold = sub["bars_held"].to_numpy(dtype=np.float64)
                yg = sub["y_garbage"].to_numpy(dtype=np.int64)
                yfb = sub["y_fattail_barrier"].to_numpy(dtype=np.int64)
                yfr = sub["y_fattail_realized"].to_numpy(dtype=np.int64)
                rc48 = sub["is_right_censored_48"].to_numpy(dtype=np.int64)
                cm120 = sub["is_counter_ma120_240"].to_numpy(dtype=np.float64)
                pm2035 = sub["is_pro_ma20_35"].to_numpy(dtype=np.float64)

                pos_sum = float(np.sum(net2[net2 > 0.0]))
                neg_sum = float(-np.sum(net2[net2 < 0.0]))
                pf = (pos_sum / neg_sum) if neg_sum > 1e-12 else (99.99 if pos_sum > 0 else 0.0)
                mfe50, mfe75, mfe90 = [float(x) for x in np.percentile(mfe, [50, 75, 90])]
                n_fat_b_waves = int(len(set(wids[yfb == 1].tolist()))) if np.any(yfb == 1) else 0
                n_fat_r_waves = int(len(set(wids[yfr == 1].tolist()))) if np.any(yfr == 1) else 0

                rec = {
                    "strategy_family": fam,
                    "strategy_tag": tag,
                    "timeframe": tf_lbl,
                    "friction_tier": tier_lbl,
                    "n_raw": n_raw,
                    "n_eff": int(n_eff),
                    "winrate_net_2t": round(float(np.mean(net2 > 0.0)), 6),
                    "mean_gross_r": round(float(np.mean(gross)), 6),
                    "mean_net_r_2t": round(float(np.mean(net2)), 6),
                    "median_net_r_2t": round(float(np.median(net2)), 6),
                    "std_net_r_2t": round(float(np.std(net2, ddof=1)) if n_raw > 1 else 0.0, 6),
                    "mean_net_r_cap3": round(float(np.mean(cap3)), 6),
                    "profit_factor_net_2t": round(pf, 4),
                    "mfe_alive_p50": round(mfe50, 4),
                    "mfe_alive_p75": round(mfe75, 4),
                    "mfe_alive_p90": round(mfe90, 4),
                    "y_garbage_rate": round(float(np.mean(yg)), 6),
                    "y_fattail_barrier_rate": round(float(np.mean(yfb)), 6),
                    "n_fat_barrier_waves": n_fat_b_waves,
                    "y_fattail_realized_net_rate": round(float(np.mean(yfr)), 6),
                    "n_fat_realized_waves": n_fat_r_waves,
                    "right_censored_48_rate": round(float(np.mean(rc48)), 6),
                    "mean_hold_bars": round(float(np.mean(hold)), 3),
                    "median_hold_bars": round(float(np.median(hold)), 3),
                    "counter_ma120_240_rate": round(float(np.mean(cm120)), 6),
                    "pro_ma20_35_rate": round(float(np.mean(pm2035)), 6),
                }
                rec["empirical_archetype_hint"] = _compute_archetype_hint(rec)
                c2_rows.append(rec)

    c2_df = pd.DataFrame(c2_rows)
    c2_df.to_csv(OUT_ROOT / "tables" / "task_c2_archetype_return_profile.csv", index=False)

    # -------------------------------------------------------------------------
    # Table C3: Pairwise strategy overlap (jaccard_bar_pm1 & jaccard_wave_cluster)
    # -------------------------------------------------------------------------
    c3_rows: List[Dict[str, Any]] = []
    if len(tr_df) > 0:
        global_wids, n_global_waves = assign_wave_clusters_exact(
            tr_df["sector_id"].tolist(),
            tr_df["side"].to_numpy(dtype=np.int64),
            tr_df["entry_close_ts"].to_numpy(dtype=np.int64),
            tr_df["exit_close_ts"].to_numpy(dtype=np.int64),
            tr_df["entry_d_idx"].to_numpy(dtype=np.int64),
        )
        tr_df = tr_df.copy()
        tr_df["global_wave_cluster_id"] = global_wids

        active_tags = [tag for _, tag in all_strats if int((tr_df["strategy_tag"] == tag).sum()) > 0]
        # Pre-index per strategy:
        #   bar_map[tag][(sym, cid, tf, side)] -> sorted unique entry_idx array
        #   wave_set[tag] -> set of global_wave_cluster_id
        #   n_bars[tag] -> total unique (sym, cid, tf, side, entry_idx)
        bar_map: Dict[str, Dict[Tuple[str, str, str, int], np.ndarray]] = {}
        bar_count: Dict[str, int] = {}
        wave_sets: Dict[str, set[int]] = {}
        fam_of: Dict[str, str] = dict(zip(inv_df["strategy_tag"], inv_df["strategy_family"]))

        for tag in active_tags:
            sub = tr_df[tr_df["strategy_tag"] == tag]
            wave_sets[tag] = set(sub["global_wave_cluster_id"].tolist())
            gmap: Dict[Tuple[str, str, str, int], np.ndarray] = {}
            tot_u = 0
            for k, grp in sub.groupby(["symbol", "contract_id", "tf", "side"], sort=False):
                arr = np.unique(grp["entry_idx"].to_numpy(dtype=np.int64))
                gmap[(str(k[0]), str(k[1]), str(k[2]), int(k[3]))] = arr
                tot_u += int(arr.size)
            bar_map[tag] = gmap
            bar_count[tag] = tot_u

        def _pm1_overlap_stats(
            map_a: Dict[Tuple[str, str, str, int], np.ndarray],
            map_b: Dict[Tuple[str, str, str, int], np.ndarray],
        ) -> Tuple[int, int, int]:
            """Return (sym_1to1_inter, b_covered_by_a, a_covered_by_b) for |idx_a - idx_b| <= 1."""
            inter_1to1 = 0
            b_in_a = 0
            a_in_b = 0
            common_keys = map_a.keys() & map_b.keys()
            for k in common_keys:
                a = map_a[k]
                b = map_b[k]
                na, nb = a.size, b.size
                # Greedy 1-to-1 sorted matching (exact maximum bipartite matching for 1D interval graph!)
                ia = ib = 0
                while ia < na and ib < nb:
                    diff = int(a[ia]) - int(b[ib])
                    if abs(diff) <= 1:
                        inter_1to1 += 1
                        ia += 1
                        ib += 1
                    elif diff < -1:
                        ia += 1
                    else:
                        ib += 1
                # Asymmetric coverage: how many elements of b have any a within +/-1
                pos = np.searchsorted(a, b)
                hit_b = np.zeros(nb, dtype=bool)
                m_r = pos < na
                hit_b[m_r] |= (a[pos[m_r]] - b[m_r]) <= 1
                m_l = pos > 0
                hit_b[m_l] |= (b[m_l] - a[pos[m_l] - 1]) <= 1
                b_in_a += int(np.sum(hit_b))

                pos2 = np.searchsorted(b, a)
                hit_a = np.zeros(na, dtype=bool)
                m_r2 = pos2 < nb
                hit_a[m_r2] |= (b[pos2[m_r2]] - a[m_r2]) <= 1
                m_l2 = pos2 > 0
                hit_a[m_l2] |= (a[m_l2] - b[pos2[m_l2] - 1]) <= 1
                a_in_b += int(np.sum(hit_a))
            return inter_1to1, b_in_a, a_in_b

        for i_a in range(len(active_tags)):
            ta = active_tags[i_a]
            na = bar_count[ta]
            wa = wave_sets[ta]
            for i_b in range(i_a + 1, len(active_tags)):
                tb = active_tags[i_b]
                nb = bar_count[tb]
                wb = wave_sets[tb]

                inter_bar, b_in_a, a_in_b = _pm1_overlap_stats(bar_map[ta], bar_map[tb])
                union_bar = na + nb - inter_bar
                j_bar = (inter_bar / union_bar) if union_bar > 0 else 0.0
                rec_b_in_a = (b_in_a / nb) if nb > 0 else 0.0
                rec_a_in_b = (a_in_b / na) if na > 0 else 0.0

                w_inter = len(wa & wb)
                w_union = len(wa | wb)
                j_wave = (w_inter / w_union) if w_union > 0 else 0.0
                w_cont_b_in_a = (w_inter / len(wb)) if len(wb) > 0 else 0.0
                w_cont_a_in_b = (w_inter / len(wa)) if len(wa) > 0 else 0.0

                c3_rows.append({
                    "strategy_A": ta,
                    "family_A": fam_of.get(ta, ""),
                    "n_A": na,
                    "waves_A": len(wa),
                    "strategy_B": tb,
                    "family_B": fam_of.get(tb, ""),
                    "n_B": nb,
                    "waves_B": len(wb),
                    "bar_pm1_inter_1to1": inter_bar,
                    "jaccard_bar_pm1": round(j_bar, 6),
                    "recall_B_in_A": round(rec_b_in_a, 6),
                    "recall_A_in_B": round(rec_a_in_b, 6),
                    "wave_inter": w_inter,
                    "jaccard_wave_cluster": round(j_wave, 6),
                    "wave_containment_B_in_A": round(w_cont_b_in_a, 6),
                    "wave_containment_A_in_B": round(w_cont_a_in_b, 6),
                })
    else:
        n_global_waves = 0

    c3_df = pd.DataFrame(c3_rows)
    if len(c3_df) > 0:
        c3_df = c3_df.sort_values(["jaccard_bar_pm1", "jaccard_wave_cluster"], ascending=False)
    c3_df.to_csv(OUT_ROOT / "tables" / "task_c3_strategy_jaccard_overlap.csv", index=False)

    # -------------------------------------------------------------------------
    # Table C4: Near-Miss inventory (Run48_D3_All) with 1:1 (sym, tf, year) cap
    # -------------------------------------------------------------------------
    c4_rows: List[Dict[str, Any]] = []
    r48_pass = tr_df[tr_df["strategy_tag"] == "Run48_D3_All"] if len(tr_df) > 0 else pd.DataFrame()
    pass_quota: Dict[Tuple[str, str, int], int] = {}
    if len(r48_pass) > 0:
        for k, cnt in r48_pass.groupby(["symbol", "tf", "year"]).size().items():
            pass_quota[(str(k[0]), str(k[1]), int(k[2]))] = int(cnt)

    if len(nm_df) > 0:
        # Apply 1:1 cap per (symbol, tf, year) deterministically by smallest |gate_margin| then entry_close_ts
        nm_sorted = nm_df.copy()
        nm_sorted["abs_margin"] = nm_sorted["gate_margin"].abs()
        nm_sorted = nm_sorted.sort_values(["symbol", "tf", "year", "abs_margin", "entry_close_ts"])
        keep_flags = np.zeros(len(nm_sorted), dtype=bool)
        used_q: Dict[Tuple[str, str, int], int] = {}
        for pos, r in enumerate(nm_sorted.itertuples(index=False)):
            qk = (str(r.symbol), str(r.tf), int(r.year))
            lim = pass_quota.get(qk, 0)
            cur = used_q.get(qk, 0)
            if cur < lim:
                keep_flags[pos] = True
                used_q[qk] = cur + 1
        nm_sorted["in_capped_1to1"] = keep_flags

        tot_nm_raw = len(nm_sorted)
        for gname in sorted(nm_sorted["failed_gate_name"].unique().tolist()) + ["ALL_GATES_TOTAL"]:
            sub_g = nm_sorted if gname == "ALL_GATES_TOTAL" else nm_sorted[nm_sorted["failed_gate_name"] == gname]
            sub_cap = sub_g[sub_g["in_capped_1to1"]]
            n_g = int(len(sub_g))
            n_c = int(len(sub_cap))
            c4_rows.append({
                "generator": "Run48_D3_All",
                "failed_gate_name": gname,
                "n_nearmiss_raw": n_g,
                "raw_share_pct": round(100.0 * n_g / max(1, tot_nm_raw), 2),
                "n_nearmiss_capped_1to1": n_c,
                "raw_y_garbage_rate": round(float(sub_g["y_garbage"].mean()), 6) if n_g > 0 else "",
                "raw_mean_net_r_2t": round(float(sub_g["net_2t_r"].mean()), 6) if n_g > 0 else "",
                "capped_y_garbage_rate": round(float(sub_cap["y_garbage"].mean()), 6) if n_c > 0 else "",
                "capped_mean_net_r_2t": round(float(sub_cap["net_2t_r"].mean()), 6) if n_c > 0 else "",
                "pass_pool_n_raw": int(len(r48_pass)),
                "pass_pool_y_garbage_rate": round(float(r48_pass["y_garbage"].mean()), 6) if len(r48_pass) > 0 else "",
                "pass_pool_mean_net_r_2t": round(float(r48_pass["net_2t_r"].mean()), 6) if len(r48_pass) > 0 else "",
            })

    c4_df = pd.DataFrame(c4_rows)
    c4_df.to_csv(OUT_ROOT / "tables" / "task_c4_nearmiss_inventory.csv", index=False)

    # -------------------------------------------------------------------------
    # Section 3.4 Five Automatic Routing Checks (Run48 Core + Trend Core Union)
    # -------------------------------------------------------------------------
    def _eval_routing_for_pool(pool_name: str, sub: pd.DataFrame) -> Dict[str, Any]:
        if len(sub) == 0:
            return {"pool_name": pool_name, "n_raw_ge4": 0, "n_eff_ge4": 0, "starvation_hold_triggered": True}
        w_ge4, neff_ge4 = assign_wave_clusters_exact(
            sub["sector_id"].tolist(),
            sub["side"].to_numpy(dtype=np.int64),
            sub["entry_close_ts"].to_numpy(dtype=np.int64),
            sub["exit_close_ts"].to_numpy(dtype=np.int64),
            sub["entry_d_idx"].to_numpy(dtype=np.int64),
        )
        sub_ge8 = sub[sub["risk_ticks_audit"] >= 8.0]
        neff_ge8 = _calc_neff(sub_ge8)

        neff_by_tf: Dict[str, int] = {}
        tf_bucket_merge_needed: List[str] = []
        for tf_i in TARGET_TFS_5:
            stf = sub[sub["tf"] == tf_i]
            nt = _calc_neff(stf)
            neff_by_tf[tf_i] = nt
            if nt < 80:
                tf_bucket_merge_needed.append(tf_i)

        # Gate 4: collapse stop — 15m-60m & Risk_ticks>=8 all < -0.25R?
        healthy_15_60 = {}
        all_lt_neg025 = True
        any_present = False
        for tf_h in ("15m", "30m", "60m"):
            sh = sub[(sub["tf"] == tf_h) & (sub["risk_ticks_audit"] >= 8.0)]
            if len(sh) > 0:
                any_present = True
                m_r = float(sh["net_2t_r"].mean())
                healthy_15_60[tf_h] = {"n_raw": int(len(sh)), "mean_net_r_2t": round(m_r, 6)}
                if m_r >= -0.25:
                    all_lt_neg025 = False
            else:
                healthy_15_60[tf_h] = {"n_raw": 0, "mean_net_r_2t": None}
        collapse_alarm = bool(any_present and all_lt_neg025)

        rc48_rate = float(sub["is_right_censored_48"].mean())
        yg_rate = float(sub["y_garbage"].mean())
        yfb_waves = int(len(set(w_ge4[sub["y_fattail_barrier"].to_numpy() == 1].tolist())))
        yfr_waves = int(len(set(w_ge4[sub["y_fattail_realized"].to_numpy() == 1].tolist())))

        return {
            "pool_name": pool_name,
            "n_raw_ge4": int(len(sub)),
            "n_eff_ge4": int(neff_ge4),
            "n_raw_ge8": int(len(sub_ge8)),
            "n_eff_ge8": int(neff_ge8),
            "gate1_route_b_power_pass": bool(neff_ge4 >= 450 and neff_ge8 >= 350),
            "gate2_neff_by_tf": neff_by_tf,
            "gate2_tfs_lt_80": tf_bucket_merge_needed,
            "gate2_bucket_merge_triggered": bool(len(tf_bucket_merge_needed) > 0),
            "gate3_starvation_hold_lt_280": bool(neff_ge4 < 280),
            "gate4_healthy_15_60m_ge8_means": healthy_15_60,
            "gate4_generator_collapse_alarm": collapse_alarm,
            "gate5_right_censored_48_rate": round(rc48_rate, 6),
            "gate5_right_censored_le_8pct": bool(rc48_rate <= 0.08),
            "gate5_y_garbage_rate": round(yg_rate, 6),
            "gate5_y_garbage_in_25_70pct": bool(0.25 <= yg_rate <= 0.70),
            "gate5_n_fat_barrier_waves": yfb_waves,
            "gate5_n_fat_realized_waves": yfr_waves,
            "gate5_fat_barrier_tier": "GE_30_FULL" if yfb_waves >= 30 else ("15_TO_29_DISCRETE_75PCT" if yfb_waves >= 15 else "LT_15_INSUFFICIENT"),
            "gate5_fat_realized_tier": "GE_30_FULL" if yfr_waves >= 30 else ("15_TO_29_DISCRETE_75PCT" if yfr_waves >= 15 else "LT_15_INSUFFICIENT"),
            "mean_net_r_2t_ge4": round(float(sub["net_2t_r"].mean()), 6),
            "mean_net_r_2t_ge8": round(float(sub_ge8["net_2t_r"].mean()), 6) if len(sub_ge8) > 0 else None,
        }

    # Pool 1: Run48_D3_All (mainline trend core)
    # Pool 2: Shadow Trend Core Union (Run48_D3_All + P-H05 + U3-Wave_Tiered + P-G10m + ZC510_All_NonCR_Wait3R)
    # Pool 3: Full Trend Candidate Union (all SHADOW + RESERVE strategies except pure high-WR short-lock DS4)
    p1 = _eval_routing_for_pool("Run48_D3_All", r48_pass)
    core_shadow_tags = {"Run48_D3_All", "P-H05", "U3-Wave_Tiered", "P-G10m", "ZC510_All_NonCR_Wait3R"}
    sub_cs = tr_df[tr_df["strategy_tag"].isin(core_shadow_tags)] if len(tr_df) > 0 else pd.DataFrame()
    p2 = _eval_routing_for_pool("Shadow_Core_Trend_5Tags", sub_cs)
    sub_all_trend = tr_df[
        ~tr_df["strategy_tag"].isin({"Run48_L0_Base", "Run48_Min3_5MA", "Run48_M35_Unlock", "Run48_D6_ContFail", "cand_highwr_evo3_ds4_3m_1d"})
    ] if len(tr_df) > 0 else pd.DataFrame()
    p3 = _eval_routing_for_pool("All_Trend_Candidates_Union_ExDS4", sub_all_trend)

    routing_out = {
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "global_total_valid_trades_ge4": int(len(tr_df)),
        "global_wave_clusters_union": int(n_global_waves),
        "pools": {
            "Run48_D3_All": p1,
            "Shadow_Core_Trend_5Tags": p2,
            "All_Trend_Candidates_Union_ExDS4": p3,
        },
    }
    (OUT_ROOT / "evidence" / "task_c_routing_gates.json").write_text(
        json.dumps(routing_out, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return routing_out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbols", type=str, default="", help="Comma-separated symbol subset for smoke/debug")
    parser.add_argument("--workers", type=int, default=3, help="Parallel CPU worker count (default 3 for 8GB RAM)")
    parser.add_argument("--reuse-cache", action="store_true", help="Skip symbols with existing _sym_trades cache")
    args = parser.parse_args()

    t0 = time.perf_counter()
    univ_df = pd.read_csv(OUT_ROOT / "tables" / "task_b_symbol_universe.csv")
    res_df = univ_df[univ_df["in_research_pool"] == 1].copy()
    inv_df = pd.read_csv(OUT_ROOT / "tables" / "frozen_strategy_inventory.csv")

    all_specs = {
        str(r["symbol"]): {
            "tick_size": float(r["tick_size"]),
            "contract_unit": float(r["contract_unit"]),
            "sector_id": str(r["sector_id"]),
            "in_35k_tradable_subpool": int(r["in_35k_tradable_subpool"]),
        }
        for _, r in res_df.iterrows()
    }

    if args.symbols:
        target_syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
    else:
        target_syms = sorted(all_specs.keys())

    # Assert zero T5 symbols
    for s in target_syms:
        if s in FORBIDDEN_SYMBOLS_T5:
            raise RuntimeError(f"FORBIDDEN_T5_IN_TARGET:{s}")

    print(f"[Task C] Starting PRE20 replay on {len(target_syms)} symbols x 42 frozen strategies (workers={args.workers})...", flush=True)

    sym_summaries: List[Dict[str, Any]] = []
    all_drop_rows: List[Dict[str, Any]] = []
    global_max_cts = 0
    peak_worker_rss_mb = 0.0

    jobs = []
    for s in target_syms:
        sd = s.replace(".", "_")
        meta_fp = OUT_ROOT / "evidence" / "_sym_meta" / f"{sd}.json"
        tr_fp = OUT_ROOT / "evidence" / "_sym_trades" / f"{sd}.parquet"
        nm_fp = OUT_ROOT / "evidence" / "_sym_nearmiss" / f"{sd}.parquet"
        if args.reuse_cache and meta_fp.is_file() and tr_fp.is_file() and nm_fp.is_file():
            res = json.loads(meta_fp.read_text(encoding="utf-8"))
            sym_summaries.append(res)
            all_drop_rows.extend(res["drop_rows"])
            global_max_cts = max(global_max_cts, int(res["max_close_ts"]))
            peak_worker_rss_mb = max(peak_worker_rss_mb, float(res["peak_rss_mb"]))
            print(
                f"  [CACHED {len(sym_summaries):2d}/{len(target_syms)}] {res['symbol']:10s} "
                f"trades_ge4={res['n_trades_ge4']:6d} nm={res['n_nearmiss_ge4']:4d}",
                flush=True,
            )
        else:
            jobs.append((s, all_specs[s], all_specs))

    # LPT (Longest Processing Time First) scheduling by PRE20 dominant contract count
    # so heavy monthly-roll symbols (SHFE.cu=48, SHFE.al=47) start FIRST without tail stragglers.
    def _sym_pre20_contracts(sym_code: str) -> int:
        cq_p = ARCHIVE_ROOT / "manifests" / "cont_quotes" / f"{sym_code.replace('.', '_')}.json"
        if not cq_p.is_file():
            return 0
        rows = json.loads(cq_p.read_text(encoding="utf-8"))
        cids = {
            next((str(v) for k, v in r.items() if k != "date"), "")
            for r in rows
            if "2016-01-01" <= str(r.get("date", ""))[:10] <= "2019-12-31"
        }
        return len([c for c in cids if c])

    jobs.sort(key=lambda item: _sym_pre20_contracts(item[0]), reverse=True)

    if len(jobs) == 0:
        pass
    elif args.workers <= 1 or len(jobs) == 1:
        for job in jobs:
            res = _process_single_symbol(job)
            sym_summaries.append(res)
            all_drop_rows.extend(res["drop_rows"])
            global_max_cts = max(global_max_cts, int(res["max_close_ts"]))
            peak_worker_rss_mb = max(peak_worker_rss_mb, float(res["peak_rss_mb"]))
            print(
                f"  [{len(sym_summaries):2d}/{len(target_syms)}] {res['symbol']:10s} contracts={res['contracts_processed']:2d} "
                f"trades_ge4={res['n_trades_ge4']:6d} nm={res['n_nearmiss_ge4']:4d} "
                f"time={res['elapsed_sec']:6.1f}s rss={res['peak_rss_mb']:.1f}MB",
                flush=True,
            )
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(_process_single_symbol, j): j[0] for j in jobs}
            for fut in as_completed(futs):
                res = fut.result()
                sym_summaries.append(res)
                all_drop_rows.extend(res["drop_rows"])
                global_max_cts = max(global_max_cts, int(res["max_close_ts"]))
                peak_worker_rss_mb = max(peak_worker_rss_mb, float(res["peak_rss_mb"]))
                print(
                    f"  [{len(sym_summaries):2d}/{len(target_syms)}] {res['symbol']:10s} contracts={res['contracts_processed']:2d} "
                    f"trades_ge4={res['n_trades_ge4']:6d} nm={res['n_nearmiss_ge4']:4d} "
                    f"time={res['elapsed_sec']:6.1f}s rss={res['peak_rss_mb']:.1f}MB",
                    flush=True,
                )

    if global_max_cts >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"GLOBAL_PRE20_CUTOFF_VIOLATION:{global_max_cts}>={PRE20_CUTOFF_TS}")

    # Load all processed symbol caches and aggregate C1, C2, C3, C4
    tr_parts = []
    nm_parts = []
    for s in target_syms:
        sd = s.replace(".", "_")
        tp = OUT_ROOT / "evidence" / "_sym_trades" / f"{sd}.parquet"
        np_f = OUT_ROOT / "evidence" / "_sym_nearmiss" / f"{sd}.parquet"
        if tp.is_file():
            df_t = pd.read_parquet(tp)
            if len(df_t) > 0:
                tr_parts.append(df_t)
        if np_f.is_file():
            df_n = pd.read_parquet(np_f)
            if len(df_n) > 0:
                nm_parts.append(df_n)

    tr_all = pd.concat(tr_parts, ignore_index=True) if tr_parts else pd.DataFrame()
    nm_all = pd.concat(nm_parts, ignore_index=True) if nm_parts else pd.DataFrame()
    drops_all = pd.DataFrame(all_drop_rows)

    print(
        f"[Task C] Aggregating C1-C4 across {len(tr_all)} valid trades (ge4) & {len(nm_all)} near-misses...",
        flush=True,
    )
    routing = _aggregate_tables_and_routing(tr_all, nm_all, drops_all, inv_df)

    main_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0)
    elapsed_tot = round(time.perf_counter() - t0, 2)
    run_meta = {
        "work_order": "WO-1-S0PRE-S0-20261224",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbols_count": len(target_syms),
        "symbols": target_syms,
        "elapsed_sec": elapsed_tot,
        "peak_main_rss_mb": round(main_rss_mb, 2),
        "peak_worker_rss_mb": round(peak_worker_rss_mb, 2),
        "global_max_close_ts": int(global_max_cts),
        "strictly_pre20": bool(global_max_cts < PRE20_CUTOFF_TS),
        "total_valid_trades_ge4": int(len(tr_all)),
        "total_nearmiss_ge4": int(len(nm_all)),
        "per_symbol": sorted(sym_summaries, key=lambda x: x["symbol"]),
        "routing_summary": routing,
    }
    (OUT_ROOT / "evidence" / "task_c_run_meta.json").write_text(
        json.dumps(run_meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"[Task C] COMPLETE in {elapsed_tot}s | trades_ge4={len(tr_all)} | nm={len(nm_all)} | "
        f"max_close_ts={global_max_cts} | peak_rss={max(main_rss_mb, peak_worker_rss_mb):.1f}MB",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
