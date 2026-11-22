#!/usr/bin/env python3
"""
MT4-006: Cross-Market Validation of Run 173 DuckHead 5 Incubator Tracks
  1) F3_Clean (10-20-35, Wait3R primary / StepBE ctrl)
  2) F4v2_Clean (10-20-35, StepBE primary / Wait3R ctrl)
  3) F4v2_Shl (10-20-35, StepBE primary / Wait3R ctrl)
  4) E1_Orig (10-20-35 strict F3_Clean x F4_v2 consensus, Wait3R primary / StepBE ctrl)
  5) F3_5_10_20 (5-10-20 micro scale, StepBE / Wait3R, comparing Focus 5m~60m vs Macro 240m/1d)

Strict Vault Lock (D-69):
  - Reuses `mt4_001.load_mt4_bars_locked(sym, tf)` verbatim (`<= 2024-12-31 23:59:59`, `<= 600` warmup bars `< 2023-01-01`).
  - Increments ONLY `H3` & `C1` Look_Count (`5 -> 6`). Keeps `H1/H2/C2~C5` strictly `0` (zero contact).
  - Explicitly injects true MT4 tick from `m1.MT4_SPECS` into `_duckhead_core.safe_tick` in memory (no fallback to 1.0).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import subprocess
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"
MT4_002_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity"
MT4_003_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-003_wta_seat23_24_validation_and_regime_attribution_antigravity"
RUN147_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
)
INCUBATOR_STRAT_DIR = PROJECT_ROOT / "live_monitor" / "incubator" / "strategies"

for p in (PROJECT_ROOT, MT4_001_DIR, MT4_002_DIR, MT4_003_DIR, RUN147_DIR, INCUBATOR_STRAT_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402
import mt4_002_v2_entry_loc_and_matched_rand as m2v2  # noqa: E402
import mt4_003_wta_seat23_24_validation as m3  # noqa: E402
import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import _duckhead_core as dhc  # noqa: E402

core = m1.core
r123 = m1.r123
r149 = m3.r149

SYMS_ORDER: Tuple[str, ...] = ("XAUUSD", "OILUSD", "USDCNH")
TFS_ORDER: Tuple[str, ...] = ("5m", "15m", "30m", "60m", "240m", "1d")

UNIVERSES: Dict[str, Tuple[str, ...]] = {
    "XAU_OIL": ("XAUUSD", "OILUSD"),
    "XAUUSD": ("XAUUSD",),
    "OILUSD": ("OILUSD",),
    "USDCNH": ("USDCNH",),
    "All3": ("XAUUSD", "OILUSD", "USDCNH"),
}

TF_GROUPS: Dict[str, Tuple[str, ...]] = {
    "All6TF": ("5m", "15m", "30m", "60m", "240m", "1d"),
    "MTF_4TF": ("30m", "60m", "240m", "1d"),
    "Focus_4TF": ("5m", "15m", "30m", "60m"),
    "Macro_2TF": ("240m", "1d"),
}

# Register higher-TF priority prefixes so Shared-Sym K=1 prefers higher TFs cleanly
for _idx, _tf in enumerate(("1d", "240m", "60m", "30m", "15m", "5m")):
    for _pref in (
        "F3Clean", "F4Clean", "F4Shl", "E1Orig", "F351020",
        "Rand8t", "RandU2",
    ):
        core.QUALITY_PRIO[f"{_pref}:{_tf}"] = _idx

# (key, label, base_model, gate_mode, exit_mode, pair_pref)
STRAT_SPECS: Tuple[Tuple[str, str, str, str, str, str], ...] = (
    # Primary Run 173 Incubator Specs (Stop8t = stop_ticks >= 8.0)
    ("F3_Clean_Stop8t_Wait3R", "F3_Clean (10-20-35) · Stop8t · Wait3R [主]", "F3_Clean", "Stop8t", "XCH3", "F3Clean"),
    ("F3_Clean_Stop8t_StepBE", "F3_Clean (10-20-35) · Stop8t · StepBE [对照]", "F3_Clean", "Stop8t", "StepBE", "F3Clean"),
    ("F4v2_Clean_Stop8t_StepBE", "F4v2_Clean (10-20-35) · Stop8t · StepBE [主]", "F4v2_Clean", "Stop8t", "StepBE", "F4Clean"),
    ("F4v2_Clean_Stop8t_Wait3R", "F4v2_Clean (10-20-35) · Stop8t · Wait3R [对照]", "F4v2_Clean", "Stop8t", "XCH3", "F4Clean"),
    ("F4v2_Shl_Stop8t_StepBE", "F4v2_Shl (10-20-35) · Stop8t · StepBE [主]", "F4v2_Shl", "Stop8t", "StepBE", "F4Shl"),
    ("F4v2_Shl_Stop8t_Wait3R", "F4v2_Shl (10-20-35) · Stop8t · Wait3R [对照]", "F4v2_Shl", "Stop8t", "XCH3", "F4Shl"),
    ("E1_Orig_Stop8t_Wait3R", "E1_Orig (10-20-35 强共振) · Stop8t · Wait3R [主]", "E1_Orig", "Stop8t", "XCH3", "E1Orig"),
    ("E1_Orig_Stop8t_StepBE", "E1_Orig (10-20-35 强共振) · Stop8t · StepBE [对照]", "E1_Orig", "Stop8t", "StepBE", "E1Orig"),
    ("F3_5_10_20_Stop8t_StepBE", "F3_5_10_20 (微刻度) · Stop8t · StepBE [主]", "F3_5_10_20", "Stop8t", "StepBE", "F351020"),
    ("F3_5_10_20_Stop8t_Wait3R", "F3_5_10_20 (微刻度) · Stop8t · Wait3R [对照]", "F3_5_10_20", "Stop8t", "XCH3", "F351020"),
    # MT4 Low-Friction Gate Sensitivity (U_Gate2_2t) on each strategy's primary exit
    ("F3_Clean_U2_Wait3R", "F3_Clean (10-20-35) · U_Gate2_2t · Wait3R", "F3_Clean", "U_Gate2_2t", "XCH3", "F3Clean"),
    ("F4v2_Clean_U2_StepBE", "F4v2_Clean (10-20-35) · U_Gate2_2t · StepBE", "F4v2_Clean", "U_Gate2_2t", "StepBE", "F4Clean"),
    ("F4v2_Shl_U2_StepBE", "F4v2_Shl (10-20-35) · U_Gate2_2t · StepBE", "F4v2_Shl", "U_Gate2_2t", "StepBE", "F4Shl"),
    ("E1_Orig_U2_Wait3R", "E1_Orig (10-20-35 强共振) · U_Gate2_2t · Wait3R", "E1_Orig", "U_Gate2_2t", "XCH3", "E1Orig"),
    ("F3_5_10_20_U2_StepBE", "F3_5_10_20 (微刻度) · U_Gate2_2t · StepBE", "F3_5_10_20", "U_Gate2_2t", "StepBE", "F351020"),
)

ALL_KEYS: Tuple[str, ...] = tuple(x[0] for x in STRAT_SPECS)
STRAT_META: Dict[str, Tuple[str, str, str, str, str]] = {
    k: (lbl, bm, gm, exm, pref) for k, lbl, bm, gm, exm, pref in STRAT_SPECS
}


def _patch_duckhead_tick() -> None:
    """Inject exact MT4 tick into _duckhead_core.safe_tick in memory."""
    def _mt4_safe_tick(symbol: str) -> float:
        if symbol in m1.MT4_SPECS:
            return float(m1.MT4_SPECS[symbol]["tick"])
        return float(core.get_symbol_tick(symbol))

    dhc.safe_tick = _mt4_safe_tick


def _mirror_bars_mt4(bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "time": b["time"],
            "source_time": b.get("source_time", ""),
            "open": -float(b["open"]),
            "high": -float(b["low"]),
            "low": -float(b["high"]),
            "close": -float(b["close"]),
            "volume": 0.0,
            "open_interest": 0.0,
            "is_complete": True,
        }
        for b in bars
    ]


def _scan_all_5_models(bars: Sequence[Dict[str, Any]], sym: str) -> Dict[str, List[Dict[str, Any]]]:
    """Run all 5 Run 173 DuckHead models with min_stop_ticks=0.0 (preserving exact dedup state)."""
    if len(bars) < 65:
        return {m: [] for m in ("F3_Clean", "F4v2_Clean", "F4v2_Shl", "E1_Orig", "F3_5_10_20")}

    f3_clean = dhc.scan_f3_clean(
        bars, sym, triad=(10, 20, 35), require_no_old=True, min_stop_ticks=0.0
    )
    f4_clean = dhc.scan_f4_v2(
        bars,
        sym,
        triad=dhc.DuckHeadTriad(10, 20, 35),
        branch="standard",
        drop_mean_vs_s2=True,
        require_no_old=True,
        require_bent=True,
        require_nostril=True,
        min_stop_ticks=0.0,
    )
    f4_shl = dhc.scan_f4_v2(
        bars,
        sym,
        triad=dhc.DuckHeadTriad(10, 20, 35),
        branch="shallow",
        min_stop_ticks=0.0,
    )
    # E1_Orig: F3_Clean confirmed by original F4_v2 (drop_mean_vs_s2=False, no clean gates) in [j-2..j]
    f4_raw_vs = dhc.scan_f4_v2(
        bars,
        sym,
        triad=dhc.DuckHeadTriad(10, 20, 35),
        branch="standard",
        drop_mean_vs_s2=False,
        require_no_old=False,
        require_bent=False,
        require_nostril=False,
        min_stop_ticks=0.0,
    )
    f4_by_side: Dict[int, set] = {1: set(), -1: set()}
    for s in f4_raw_vs:
        f4_by_side[int(s["side"])].add(int(s["sig_idx"]))
    e1_orig: List[Dict[str, Any]] = []
    for s in f3_clean:
        j = int(s["sig_idx"])
        sd = int(s["side"])
        fs = f4_by_side[sd]
        if (j in fs) or ((j - 1) in fs) or ((j - 2) in fs):
            e1_orig.append(dict(s))

    f3_5_10_20 = dhc.scan_f3_clean(
        bars, sym, triad=(5, 10, 20), require_no_old=True, min_stop_ticks=0.0
    )
    return {
        "F3_Clean": f3_clean,
        "F4v2_Clean": f4_clean,
        "F4v2_Shl": f4_shl,
        "E1_Orig": e1_orig,
        "F3_5_10_20": f3_5_10_20,
    }


def _sig_set(sigs: Sequence[Dict[str, Any]], max_j: Optional[int] = None, flip_side: bool = False) -> set:
    out = set()
    for s in sigs:
        j = int(s["sig_idx"])
        if max_j is not None and j > max_j:
            continue
        sd = -int(s["side"]) if flip_side else int(s["side"])
        sl = -float(s["sl_price"]) if flip_side else float(s["sl_price"])
        out.add((j, sd, round(sl, 6)))
    return out


def run_self_checks() -> Dict[str, Any]:
    """
    P0 Hard Self-Checks (all must pass with 0 diffs):
      1) Hardware vault lock check across all 18 `(sym, tf)` cells (`<= 2024-12-31 23:59:59`);
      2) 30-pt causal truncation on `XAUUSD 15m` & `OILUSD 30m` for ALL 5 DuckHead models;
      3) Price-negation mirror symmetry on `XAUUSD 15m` & `OILUSD 30m` for ALL 5 models + `StepBE` & `XCH3` simulators;
      4) `core_v1` unittest suite (`>= 17` tests OK).
    """
    _patch_duckhead_tick()
    vault_violations = 0
    cell_bar_counts: Dict[str, int] = {}
    for sym in SYMS_ORDER:
        for tf in TFS_ORDER:
            bs, _, meta = m1.load_mt4_bars_locked(sym, tf)
            cell_bar_counts[f"{sym}|{tf}"] = int(meta["n_in_win"])
            if bs and int(bs[-1]["time"]) > m1.TS_2024_END:
                vault_violations += 1
            if meta.get("last_in_win_ts") and int(meta["last_in_win_ts"]) > m1.TS_2024_END:
                vault_violations += 1
            if meta.get("first_in_win_ts") and int(meta["first_in_win_ts"]) < m1.TS_2023_START:
                vault_violations += 1

    trunc_diffs = 0
    sym_diffs = 0
    sim_sym_max_diff = 0.0
    mirror_signals_checked = 0

    for idx_chk, (sym, tf) in enumerate((("XAUUSD", "15m"), ("OILUSD", "30m"))):
        bs_all, _, _ = m1.load_mt4_bars_locked(sym, tf)
        sub = bs_all[:2000]
        cinfo = m1.make_mt4_cost_info(sym)
        off = r123.TF_CLOSE_OFFSET[tf]
        tc_sub = np.array([int(b["time"]) + off for b in sub], dtype=np.int64)

        full_sigs = _scan_all_5_models(sub, sym)
        rng = np.random.default_rng(173006 + idx_chk)
        ks = sorted(int(k) for k in rng.choice(np.arange(120, len(sub) - 10), size=30, replace=False))
        for k in ks:
            cur_sigs = _scan_all_5_models(sub[: k + 1], sym)
            for mname in full_sigs:
                if _sig_set(full_sigs[mname], max_j=k) != _sig_set(cur_sigs[mname]):
                    trunc_diffs += 1

        mir = _mirror_bars_mt4(sub)
        mir_sigs = _scan_all_5_models(mir, sym)
        for mname in full_sigs:
            s_orig = _sig_set(full_sigs[mname])
            s_mir = _sig_set(mir_sigs[mname], flip_side=True)
            mirror_signals_checked += len(s_orig)
            if s_orig != s_mir:
                sym_diffs += 1

        # Simulator mirror symmetry on F3_Clean & F4v2_Clean hits
        prep_orig = core.prepare_series(sub, include_long_mas=True)
        ch_orig, prep_orig = r147._prepare_full_ch(sub, prep_orig)
        prep_mir = core.prepare_series(mir, include_long_mas=True)
        ch_mir, prep_mir = r147._prepare_full_ch(mir, prep_mir)

        test_sigs = (full_sigs["F3_Clean"] + full_sigs["F4v2_Clean"])[:20]
        for sg in test_sigs:
            j = int(sg["sig_idx"])
            if j >= len(sub) - 1:
                continue
            sd = int(sg["side"])
            sl_p = float(sg["sl_price"])
            rk = abs(float(sg["entry_p"]) - sl_p)
            for exm in ("StepBE", "XCH3"):
                o1 = m1._sim_mt4_exit(ch_orig, prep_orig, sub, j, sd, sl_p, rk, cinfo, tc_sub, exm)
                o2 = m1._sim_mt4_exit(ch_mir, prep_mir, mir, j, -sd, -sl_p, rk, cinfo, tc_sub, exm)
                sim_sym_max_diff = max(
                    sim_sym_max_diff,
                    abs(float(o1["net_2t_r"]) - float(o2["net_2t_r"])),
                    abs(float(o1["net_harsh_r"]) - float(o2["net_harsh_r"])),
                    abs(int(o1["exit_idx"]) - int(o2["exit_idx"])),
                )

    ut_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(PROJECT_ROOT / "e08_backtest/core_v1/tests")],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
    )
    ut_ok = ut_proc.returncode == 0
    ut_ran = 0
    for ln in (ut_proc.stderr + "\n" + ut_proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass

    if (
        vault_violations != 0
        or trunc_diffs != 0
        or sym_diffs != 0
        or sim_sym_max_diff > 1e-9
        or not ut_ok
        or ut_ran < 17
    ):
        raise AssertionError(
            f"P0 self-check failed: vault={vault_violations}, trunc={trunc_diffs}, sym={sym_diffs}, "
            f"sim_sym={sim_sym_max_diff}, ut_ok={ut_ok}, ut_ran={ut_ran}"
        )

    return {
        "vault_violations": int(vault_violations),
        "cells_checked": len(cell_bar_counts),
        "truncation_points_per_sym": 30,
        "truncation_diffs": int(trunc_diffs),
        "symmetry_diffs": int(sym_diffs),
        "mirror_signals_checked": int(mirror_signals_checked),
        "sim_symmetry_max_diff": float(sim_sym_max_diff),
        "core_v1_unittest": {"ran": int(ut_ran), "ok": bool(ut_ok)},
        "passed": True,
    }


def _passes_mt4_006_gate(
    gate_mode: str,
    tf: str,
    rk: float,
    tick: float,
    atr_v: float,
    cost_info: Dict[str, float],
    act20_v: float,
) -> bool:
    if not (np.isfinite(atr_v) and atr_v > 0.0 and rk > 0.0):
        return False
    st_t = rk / tick
    if gate_mode == "Stop8t":
        return st_t + 1e-9 >= 8.0
    if gate_mode == "U_Gate2_2t":
        return m3._passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, act20_v)
    raise ValueError(f"Unknown gate_mode: {gate_mode}")


def worker_cell(args: Tuple[str, str]) -> Dict[str, Any]:
    """Scan all 5 DuckHead models, 20-seed matched random controls, and D-70 regimes on one `(sym, tf)`."""
    _patch_duckhead_tick()
    m1._patch_h25_exact()
    sym, tf = args
    spec = m1.MT4_SPECS[sym]
    tick = float(spec["tick"])
    cost_info = m1.make_mt4_cost_info(sym)

    bars, idx_2023, bar_meta = m1.load_mt4_bars_locked(sym, tf)
    n = len(bars)
    if n < 65 or bar_meta["n_in_win"] == 0:
        return {"sym": sym, "tf": tf, "bar_meta": bar_meta, "empty": True}

    off = r123.TF_CLOSE_OFFSET[tf]
    tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = core.prepare_series(bars, include_long_mas=True)
    ch, prep = r147._prepare_full_ch(bars, prep)
    act20 = r149.compute_active20_ratio(ch, tick)
    atr_arr = np.asarray(ch["atr"], dtype=float)
    atr_eff_arr = np.asarray(ch["atr_eff"], dtype=float)

    n_in_win = int(bar_meta["n_in_win"])
    ma300_valid_n = int(np.sum(np.isfinite(ch["ma"][300][idx_2023:]))) if n_in_win > 0 else 0
    bar_meta = {
        **bar_meta,
        "ma300_valid_n": ma300_valid_n,
        "ma300_valid_pct": round(ma300_valid_n / n_in_win * 100.0, 1) if n_in_win > 0 else 0.0,
    }

    sim_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def _get_sim(j_e: int, sd: int, sl_p: float, rk: float, exm: str) -> Dict[str, Any]:
        ck = (j_e, sd, round(sl_p, 8), round(rk, 8), exm)
        res = sim_cache.get(ck)
        if res is None:
            res = m1._sim_mt4_exit(ch, prep, bars, j_e, sd, sl_p, rk, cost_info, tc, exm)
            sim_cache[ck] = res
        return res

    sigs_by_model = _scan_all_5_models(bars, sym)

    raw_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    raw_diag: Dict[str, int] = defaultdict(int)

    for bm_name, sigs in sigs_by_model.items():
        for s in sigs:
            j_e = int(s["sig_idx"])
            if j_e < idx_2023 or j_e >= n - 1:
                continue
            e_open_ts = int(bars[j_e]["time"])
            if e_open_ts < m1.TS_2023_START or e_open_ts > m1.TS_2024_END:
                raise RuntimeError(f"VAULT BREACH {sym} {tf} {e_open_ts}")
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue

            sd = int(s["side"])
            sl_p = float(s["sl_price"])
            rk = abs(float(s["entry_p"]) - sl_p)
            st_ticks = rk / tick
            st_atr = rk / atr_v
            act_v = float(act20[j_e])
            rv = str(r123.compute_river_state_ch(ch, j_e, sd))

            raw_diag[f"{bm_name}|raw"] += 1
            if _passes_mt4_006_gate("Stop8t", tf, rk, tick, atr_v, cost_info, act_v):
                raw_diag[f"{bm_name}|Stop8t"] += 1
            if _passes_mt4_006_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, act_v):
                raw_diag[f"{bm_name}|U_Gate2_2t"] += 1

            for sk, (_, s_bm, s_gm, s_exm, s_pref) in STRAT_META.items():
                if s_bm != bm_name:
                    continue
                if not _passes_mt4_006_gate(s_gm, tf, rk, tick, atr_v, cost_info, act_v):
                    continue
                ex = _get_sim(j_e, sd, sl_p, rk, s_exm)
                raw_trades[sk].append({
                    "sym": sym,
                    "symbol": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"{s_pref}:{tf}",
                    "side": sd,
                    "j": j_e,
                    "entry_open_ts": e_open_ts,
                    "entry_close_ts": int(tc[j_e]),
                    "tier": 1,
                    "tier_weight": 1.0,
                    "river_state": rv,
                    "stop_atr": float(st_atr),
                    "stop_ticks": float(st_ticks),
                    "note": str(s.get("note", "")),
                    **ex,
                })

    acc_strats: Dict[str, List[Dict[str, Any]]] = {k: m2._k1_filter(raw_trades[k]) for k in ALL_KEYS}

    # Build unbiased, uniform valid-bar random pool (Stop8t & U_Gate2_2t) with causal_swing_stop
    start_rand = max(idx_2023, 40)
    cand_pairs: List[Tuple[int, int]] = [
        (jr, sd)
        for jr in range(start_rand, n - 1)
        if np.isfinite(atr_arr[jr]) and atr_arr[jr] > 0.0 and np.isfinite(atr_eff_arr[jr]) and atr_eff_arr[jr] > 0.0
        for sd in (1, -1)
    ]
    seed_base = sum(ord(c) for c in f"MT4_006|{sym}|{tf}")
    if len(cand_pairs) > 5000:
        rng_pool = np.random.default_rng(seed_base + 991)
        chosen_idx = sorted(int(x) for x in rng_pool.choice(len(cand_pairs), size=5000, replace=False))
        cand_pairs = [cand_pairs[i] for i in chosen_idx]

    rand_raw: Dict[str, List[Tuple[int, int, float, float]]] = {"Stop8t": [], "U_Gate2_2t": []}
    for jr, sd in cand_pairs:
        sl_r, rk_r, _ = m1.r124.causal_swing_stop(ch, jr, sd, tick, atr_floor=0.5)
        atr_v = float(atr_arr[jr])
        act_v = float(act20[jr])
        if _passes_mt4_006_gate("Stop8t", tf, rk_r, tick, atr_v, cost_info, act_v):
            rand_raw["Stop8t"].append((jr, sd, sl_r, rk_r))
        if _passes_mt4_006_gate("U_Gate2_2t", tf, rk_r, tick, atr_v, cost_info, act_v):
            rand_raw["U_Gate2_2t"].append((jr, sd, sl_r, rk_r))

    need_pool_exits = sorted({(gm, exm) for _, _, _, gm, exm, _ in STRAT_SPECS})
    pool_sims: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for gm, exm in need_pool_exits:
        lst: List[Dict[str, Any]] = []
        plbl = f"Rand8t:{tf}" if gm == "Stop8t" else f"RandU2:{tf}"
        for jr, sd, sl_r, rk_r in rand_raw[gm]:
            ex = _get_sim(jr, sd, sl_r, rk_r, exm)
            busy_idx = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
            lst.append({
                "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf,
                "pair": plbl, "side": sd, "j": int(jr), "busy_idx": busy_idx,
                "entry_open_ts": int(bars[jr]["time"]), "entry_close_ts": int(tc[jr]),
                "tier_weight": 1.0, **ex,
            })
        pool_sims[(gm, exm)] = lst

    unique_targets = {(STRAT_META[sk][2], STRAT_META[sk][3], len(acc_strats[sk])) for sk in ALL_KEYS}
    matched_cache: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    for gm, exm, tgt_n in sorted(unique_targets):
        p_star, s20, sat = m2v2._calibrate_p_match_n(pool_sims[(gm, exm)], tgt_n, seed_base)
        matched_cache[(gm, exm, tgt_n)] = {"p": p_star, "seeds": s20, "saturated": sat}

    # D-70 Entry Location & T1_SwingATR Regime Attribution
    segs = {
        "T1_SwingATR": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], atr_eff_arr, idx_2023, k=6.0, min_len=8, min_pace=0.15),
        "T2_EffRatio": m2.label_t2_eff_ratio(ch["h"], ch["l"], ch["c"], atr_eff_arr, idx_2023),
        "T3_SlowMASlope": m2.label_t3_slow_ma_slope(ch["h"], ch["l"], ch["ma"][60], atr_eff_arr, idx_2023),
        "L1_BigTrend": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], atr_eff_arr, idx_2023, k=10.0, min_len=15, min_pace=0.12),
        "L2_SWave": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], atr_eff_arr, idx_2023, k=4.0, min_len=5, min_pace=0.20),
    }
    maps = {rg: m2.build_bar_to_seg_map(n, segs[rg]) for rg in m2.ALL_REGIMES}
    prev_ends = {rg: m2v2.compute_prev_same_end_array(n, segs[rg]) for rg in m2.TREND_DEFS}
    b_pool = pool_sims[("Stop8t", "StepBE")]
    u_cell = float(np.median([t["risk_pts"] for t in b_pool])) if b_pool else float(np.nanmedian(atr_eff_arr[idx_2023:]))

    el_strats: Dict[str, Any] = {}
    el_match_rx: Dict[str, List[Dict[str, Any]]] = {}
    z_strats: Dict[str, Dict[str, Any]] = {td: {} for td in m2.TREND_DEFS}
    z_match_rx: Dict[str, Dict[str, List[Dict[str, Any]]]] = {td: {} for td in m2.TREND_DEFS}
    sat_flags: Dict[str, bool] = {}

    for sk in ALL_KEYS:
        _, _, gm, exm, _ = STRAT_META[sk]
        trs = acc_strats[sk]
        el_strats[sk] = m2v2.compute_entry_loc_two_layer(trs, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
        mc = matched_cache[(gm, exm, len(trs))]
        sat_flags[sk] = bool(mc["saturated"])
        el_match_rx[sk] = [
            m2v2.compute_entry_loc_two_layer(sd_tr, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
            for sd_tr in mc["seeds"]
        ]
        for td in m2.TREND_DEFS:
            z_strats[td][sk] = m2v2.compute_zone_pertrade_and_chase(trs, segs[td], maps[td], prev_ends[td], u_cell)
            z_match_rx[td][sk] = [
                m2v2.compute_zone_pertrade_and_chase(sd_tr, segs[td], maps[td], prev_ends[td], u_cell)
                for sd_tr in mc["seeds"]
            ]

    export_rows: List[Dict[str, Any]] = []
    primary_export = {
        "F3_Clean_Stop8t_Wait3R",
        "F4v2_Clean_Stop8t_StepBE",
        "F4v2_Shl_Stop8t_StepBE",
        "E1_Orig_Stop8t_Wait3R",
        "F3_5_10_20_Stop8t_StepBE",
        "F3_Clean_U2_Wait3R",
        "F4v2_Clean_U2_StepBE",
    }
    for sk in sorted(primary_export):
        for t in acc_strats[sk]:
            j = int(t["j"])
            sd = int(t["side"])
            in_l1 = 0 <= j < n and maps["L1_BigTrend"][j] is not None and segs["L1_BigTrend"][maps["L1_BigTrend"][j]]["side"] == sd
            in_l2 = 0 <= j < n and maps["L2_SWave"][j] is not None and segs["L2_SWave"][maps["L2_SWave"][j]]["side"] == sd
            el_tag = "BigTrend_Entry" if in_l1 else ("PureSWave_Entry" if in_l2 else "Chop_Entry")
            export_rows.append({
                "strat": sk, "sym": sym, "tf": tf, "side": sd, "j_entry": j,
                "entry_open_ts": int(t["entry_open_ts"]), "entry_close_ts": int(t["entry_close_ts"]),
                "exit_close_ts": int(t["exit_close_ts"]),
                "net_2t_r": round(float(t["net_2t_r"]), 4),
                "net_harsh_r": round(float(t["net_harsh_r"]), 4),
                "mfe_r": round(float(t.get("mfe_r", 0.0)), 3),
                "stop_ticks": round(float(t["stop_ticks"]), 2),
                "stop_atr": round(float(t.get("stop_atr", 0.0)), 3),
                "river_state": str(t.get("river_state", "")),
                "entry_loc_2l": el_tag,
                "note": str(t.get("note", "")),
            })

    return {
        "sym": sym,
        "tf": tf,
        "bar_meta": bar_meta,
        "empty": False,
        "raw_diag": dict(raw_diag),
        "raw_trades": dict(raw_trades),
        "acc_strats": acc_strats,
        "match_rand_seeds": {
            sk: matched_cache[(STRAT_META[sk][2], STRAT_META[sk][3], len(acc_strats[sk]))]["seeds"]
            for sk in ALL_KEYS
        },
        "el_strats": el_strats,
        "el_match_rx": el_match_rx,
        "z_strats": z_strats,
        "z_match_rx": z_match_rx,
        "sat_flags": sat_flags,
        "export_rows": export_rows,
    }


def _calc_seed_z(strat_sum: float, seed_sums: Sequence[float]) -> float:
    if len(seed_sums) <= 1:
        return 0.0
    sd = float(np.std(seed_sums, ddof=1))
    if sd <= 1e-12:
        return 0.0
    return round((strat_sum - float(np.mean(seed_sums))) / sd, 2)


def _eval_union_curve(
    trades: Sequence[Dict[str, Any]],
    t_start: int,
    t_end: int,
    data_start_ts: int,
    data_end_ts: int,
) -> Dict[str, Any]:
    sub = sorted(
        [t for t in trades if t_start <= int(t["entry_open_ts"]) <= t_end],
        key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])),
    )
    eff_start = max(t_start, data_start_ts)
    eff_end = min(t_end, data_end_ts)
    span_yrs = max(0.05, float(eff_end - eff_start) / (365.25 * 86400.0))
    n_t = len(sub)
    if n_t == 0:
        return {"n_trades": 0, "span_years": round(span_yrs, 2)}

    def _curve(r_key: str) -> Dict[str, Any]:
        cum_r = 0.0
        peak_r = 0.0
        max_dd_r = 0.0
        wins: List[float] = []
        losses: List[float] = []
        for t in sub:
            rv = float(t[r_key])
            if rv > 0:
                wins.append(rv)
            elif rv < 0:
                losses.append(abs(rv))
            cum_r += rv
            if cum_r > peak_r:
                peak_r = cum_r
            dd_r = peak_r - cum_r
            if dd_r > max_dd_r:
                max_dd_r = dd_r
        ret_pct = cum_r * m1.RISK_PCT * 100.0
        dd_pct = max_dd_r * m1.RISK_PCT * 100.0
        ann_pct = ret_pct / span_yrs
        eq15_pct = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct
        avg_r = cum_r / n_t
        wr = len(wins) / n_t * 100.0
        pf = sum(wins) / max(sum(losses), 1e-6)
        return {
            "sum_r": round(cum_r, 2),
            "avg_r": round(avg_r, 4),
            "max_dd_r": round(max_dd_r, 2),
            "ann_ret_pct": round(ann_pct, 2),
            "max_dd_pct": round(dd_pct, 2),
            "eq15_ann_pct": round(eq15_pct, 2),
            "win_rate_pct": round(wr, 1),
            "profit_factor": round(pf, 2),
        }

    return {
        "n_trades": n_t,
        "span_years": round(span_yrs, 2),
        "gross": _curve("gross_r"),
        "net2t": _curve("net_2t_r"),
        "net_harsh": _curve("net_harsh_r"),
    }


def _eval_indep_tf_sum(
    by_cell: Dict[Tuple[str, str], Dict[str, Any]],
    syms: Sequence[str],
    tfs: Sequence[str],
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    starts = [int(bar_metas[(sm, tf)]["first_in_win_ts"]) for sm in syms for tf in tfs if bar_metas[(sm, tf)].get("first_in_win_ts")]
    ends = [int(bar_metas[(sm, tf)]["last_in_win_ts"]) for sm in syms for tf in tfs if bar_metas[(sm, tf)].get("last_in_win_ts")]
    d0 = min(starts) if starts else m1.TS_2023_START
    d1 = max(ends) if ends else m1.TS_2024_END

    out: Dict[str, Any] = {}
    for sk in ALL_KEYS:
        comb: List[Dict[str, Any]] = []
        pos_tfs = 0
        for tf in tfs:
            tf_sum = 0.0
            for sm in syms:
                o = by_cell[(sm, tf)]
                if not o.get("empty"):
                    trs = o["acc_strats"].get(sk, [])
                    comb.extend(trs)
                    tf_sum += sum(float(t["net_2t_r"]) for t in trs)
            if tf_sum > 0.0:
                pos_tfs += 1
        full = _eval_union_curve(comb, m1.TS_2023_START, m1.TS_2024_END, d0, d1)
        h3 = _eval_union_curve(comb, m1.TS_2023_START, m1.TS_2024H2_START - 1, d0, min(d1, m1.TS_2024H2_START - 1))
        c1 = _eval_union_curve(comb, m1.TS_2024H2_START, m1.TS_2024_END, max(d0, m1.TS_2024H2_START), d1)
        ls = m3._split_long_short_summary(comb)

        seed_sums: List[float] = []
        seed_avgs: List[float] = []
        seed_harsh: List[float] = []
        for si in range(20):
            sc_tr: List[Dict[str, Any]] = []
            for sm in syms:
                for tf in tfs:
                    o = by_cell[(sm, tf)]
                    if not o.get("empty"):
                        sc_tr.extend(o["match_rand_seeds"].get(sk, [[] for _ in range(20)])[si])
            ev_s = _eval_union_curve(sc_tr, m1.TS_2023_START, m1.TS_2024_END, d0, d1)
            if ev_s.get("n_trades", 0) > 0:
                seed_sums.append(float(ev_s["net2t"]["sum_r"]))
                seed_avgs.append(float(ev_s["net2t"]["avg_r"]))
                seed_harsh.append(float(ev_s["net_harsh"]["sum_r"]))
            else:
                seed_sums.append(0.0)
                seed_avgs.append(0.0)
                seed_harsh.append(0.0)

        f_sum = float(full.get("net2t", {}).get("sum_r", 0.0)) if full.get("n_trades", 0) > 0 else 0.0
        beat_20 = sum(1 for sv in seed_sums if f_sum > sv)
        f_avg = float(full.get("net2t", {}).get("avg_r", 0.0)) if full.get("n_trades", 0) > 0 else 0.0
        mr_sum = round(float(np.median(seed_sums)), 2)
        mr_avg = round(float(np.median(seed_avgs)), 4)
        out[sk] = {
            "Full": full,
            "H3": h3,
            "C1": c1,
            "ls": ls,
            "pos_tfs": int(pos_tfs),
            "total_tfs": len(tfs),
            "match_rand": {
                "sum_2t": mr_sum,
                "avg_2t": mr_avg,
                "sum_harsh": round(float(np.median(seed_harsh)), 2),
            },
            "delta_sum_2t": round(f_sum - mr_sum, 2),
            "delta_avg_2t": round(f_avg - mr_avg, 4),
            "beat_match_20": int(beat_20),
            "z_seeds": _calc_seed_z(f_sum, seed_sums),
        }
    return out


def _pool_entry_loc(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    valid = [(sm, tf) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)]
    if not valid:
        return out
    for sk in ALL_KEYS:
        st = m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_strats"][sk] for c in valid]))
        m20 = [m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_match_rx"][sk][i] for c in valid])) for i in range(20)]
        mr = {b: m2v2.median_final_dict([sd[b] for sd in m20]) for b in st.keys()}
        deltas = {b: round(float(st[b]["avg_r"]) - float(mr[b]["avg_r"]), 4) for b in st.keys()}
        out[sk] = {"strat": st, "match_rand": mr, "deltas": deltas}
    return out


def main() -> None:
    t0 = time.time()
    _patch_duckhead_tick()
    m1._patch_h25_exact()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    sc = run_self_checks()
    print(f"[MT4-006] P0 Self-checks PASS: {json.dumps(sc, ensure_ascii=False)}")

    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(worker_cell, tasks)

    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {(o["sym"], o["tf"]): o for o in outs}
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]] = {k: v["bar_meta"] for k, v in by_cell.items()}
    bar_metas_str: Dict[str, Any] = {f"{k[0]}|{k[1]}": v for k, v in bar_metas.items()}

    sat_cnt = 0
    raw_diag_agg: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for (sym, tf), o in by_cell.items():
        if o.get("empty"):
            continue
        sat_cnt += sum(1 for v in o["sat_flags"].values() if v)
        scope_key = "XAU_OIL" if sym in ("XAUUSD", "OILUSD") else "USDCNH"
        for dk, dv in o["raw_diag"].items():
            raw_diag_agg[scope_key][dk] += int(dv)
            raw_diag_agg["All3"][dk] += int(dv)
            raw_diag_agg[sym][dk] += int(dv)

    gz_path = RUN_DIR / "trades_mt4_006.jsonl.gz"
    exp_cnt = 0
    with gzip.open(gz_path, "wt", encoding="utf-8") as gz:
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                o = by_cell[(sym, tf)]
                if o.get("empty"):
                    continue
                for row in o["export_rows"]:
                    gz.write(json.dumps(row, ensure_ascii=False) + "\n")
                    exp_cnt += 1
    print(f"[MT4-006] Exported {exp_cnt} K=1 trades -> {gz_path.name}, sat_cells={sat_cnt}")

    # Shared-Sym K=1 Portfolios across universes x TF groups
    portfolios: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in TF_GROUPS.items():
            pk = f"{scope}|{tf_name}"
            strats_out: Dict[str, Any] = {}
            for sk in ALL_KEYS:
                raw_sub = {(sm, tf): by_cell[(sm, tf)]["raw_trades"].get(sk, []) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                st_res = m3._eval_multi_tf_shared_k1(raw_sub, syms, tfs, bar_metas)
                m_sub = {(sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(sk, [[] for _ in range(20)]) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                mr_res = m3._eval_seeds_multi_tf_shared_k1(m_sub, syms, tfs, bar_metas)
                f_sum = float(st_res["Full"].get("net2t", {}).get("sum_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                f_avg = float(st_res["Full"].get("net2t", {}).get("avg_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                seeds_2t = mr_res["Full"].get("seeds_sum_2t", [])
                beat_20 = sum(1 for sv in seeds_2t if f_sum > sv)
                strats_out[sk] = {
                    "Full": st_res["Full"],
                    "H3": st_res["H3"],
                    "C1": st_res["C1"],
                    "ls": st_res["ls"],
                    "match_rand": mr_res,
                    "delta_sum_2t": round(f_sum - float(mr_res["Full"].get("sum_2t", 0.0)), 2),
                    "delta_avg_2t": round(f_avg - float(mr_res["Full"].get("avg_2t", 0.0)), 4),
                    "beat_match_20": int(beat_20),
                    "z_seeds": _calc_seed_z(f_sum, seeds_2t),
                }
            portfolios[pk] = {"strats": strats_out}

    # Independent per-TF K=1 Sum (Run 173 comparable view)
    indep_tf_sums: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in TF_GROUPS.items():
            indep_tf_sums[f"{scope}|{tf_name}"] = _eval_indep_tf_sum(by_cell, syms, tfs, bar_metas)

    # Every (strat, scope, tf) cell
    cells_out: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf in TFS_ORDER:
            for sk in ALL_KEYS:
                raw_sub = {(sm, tf): by_cell[(sm, tf)]["raw_trades"].get(sk, []) for sm in syms if not by_cell[(sm, tf)].get("empty", True)}
                st_res = m3._eval_multi_tf_shared_k1(raw_sub, syms, (tf,), bar_metas)
                m_sub = {(sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(sk, [[] for _ in range(20)]) for sm in syms if not by_cell[(sm, tf)].get("empty", True)}
                mr_res = m3._eval_seeds_multi_tf_shared_k1(m_sub, syms, (tf,), bar_metas)
                f_sum = float(st_res["Full"].get("net2t", {}).get("sum_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                f_avg = float(st_res["Full"].get("net2t", {}).get("avg_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                seeds_2t = mr_res["Full"].get("seeds_sum_2t", [])
                beat_20 = sum(1 for sv in seeds_2t if f_sum > sv)
                cells_out[f"{sk}|{scope}|{tf}"] = {
                    "Full": st_res["Full"],
                    "H3": st_res["H3"],
                    "C1": st_res["C1"],
                    "ls": st_res["ls"],
                    "match_rand": mr_res,
                    "delta_sum_2t": round(f_sum - float(mr_res["Full"].get("sum_2t", 0.0)), 2),
                    "delta_avg_2t": round(f_avg - float(mr_res["Full"].get("avg_2t", 0.0)), 4),
                    "beat_match_20": int(beat_20),
                    "z_seeds": _calc_seed_z(f_sum, seeds_2t),
                }

    # D-70 Entry-Location attribution on main scopes
    regimes: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name in ("All6TF", "MTF_4TF", "Focus_4TF", "Macro_2TF"):
            regimes[f"{scope}|{tf_name}"] = _pool_entry_loc(by_cell, syms, TF_GROUPS[tf_name])

    elapsed = round(time.time() - t0, 1)
    doc = {
        "run": "MT4-006",
        "lock_start": m1.LOCK_START_STR,
        "lock_end": m1.LOCK_END_STR,
        "vaults_opened": ["H3", "C1"],
        "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "config": {
            "look_count_h3_c1": 6,
            "look_count_prev": 5,
            "look_count_locked": 0,
            "init_equity": 1000000,
            "risk_pct": 0.5,
            "one_r_amount": 5000,
            "gate_stop8t_min_ticks": 8.0,
            "u_gate2_max_cr_pct": 12.0,
            "u_gate2_min_ticks": 12.0,
            "u_gate2_max_stop_atr": 2.5,
            "u_gate2_min_act20": 0.85,
            "eq15_target_dd_pct": 15.0,
            "n_rand_seeds": 20,
            "trunc_points": 30,
            "stepbe_timeout_bars": 48,
            "stepbe_arm1_r": 1.4,
            "stepbe_sl1_r": -0.35,
            "stepbe_arm2_r": 2.0,
            "stepbe_sl2_r": 0.15,
            "stepbe_sl2_ticks": 2.0,
            "wait3r_arm_r": 3.0,
            "wait3r_trail_atr": 3.0,
            "min_trades_threshold": 30,
            "mt4_specs": m1.MT4_SPECS,
            "n_variants": len(ALL_KEYS),
            "n_tfs": len(TFS_ORDER),
        },
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "self_checks": sc,
        "export_trade_count": int(exp_cnt),
        "saturated_cells_count": int(sat_cnt),
        "bar_metas": bar_metas_str,
        "raw_diag": {k: dict(v) for k, v in raw_diag_agg.items()},
        "portfolios": portfolios,
        "indep_tf_sums": indep_tf_sums,
        "cells": cells_out,
        "regimes": regimes,
    }
    res_path = RUN_DIR / "results_mt4_006.json"
    res_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[MT4-006] Saved {res_path.name} in {elapsed}s")


if __name__ == "__main__":
    main()
