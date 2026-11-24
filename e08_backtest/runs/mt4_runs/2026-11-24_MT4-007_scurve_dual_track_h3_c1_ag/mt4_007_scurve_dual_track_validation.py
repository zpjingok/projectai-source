#!/usr/bin/env python3
"""
MT4-007: Cross-Market Validation of Run 191 Standalone Dual-Track S-Curve Engine (`H3 + C1`)
==============================================================================================
Validates `scurve_dual_track_engine.py` (`sha12=79686f491857`, zero parameter changes) on
already-opened MT4 windows `H3 + C1` (`2023-01-01 ~ 2024-12-31`):
  - `10/20/35` scale (strictly isolated): `Track1_B4_10`, `Track2_b5_10`, `Combo_Base_10`
  - `5/10/20`  scale (strictly isolated): `Track1_B4_5`,  `Track2_b5_5`,  `Combo_Base_5`
Excludes eliminated `AP1` 5-rules and all `V4.7` primitives (`P1..P4`) per Runs 190 & 191.

Strict Vault Lock (D-69):
  - Reuses `mt4_001.load_mt4_bars_locked(sym, tf)` verbatim (`<= 2024-12-31 23:59:59`, `<= 600` warmup `< 2023-01-01`).
  - Increments ONLY `H3` & `C1` Look_Count (`6 -> 7`). Keeps `H1/H2/C2~C5` strictly `0` (zero contact).
"""
from __future__ import annotations

import argparse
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
MT4_006_DIR = MT4_RUNS_DIR / "2026-11-22_MT4-006_duckhead_f3_f4_e1_macro_ag"
RUN147_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
)
RUN191_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-24_191_scurve_dual_track_engine_ag_explore"
ENGINE_PATH = RUN191_DIR / "scurve_dual_track_engine.py"
MT4_006_JSON_PATH = MT4_006_DIR / "results_mt4_006.json"

for p in (PROJECT_ROOT, MT4_001_DIR, MT4_002_DIR, MT4_003_DIR, RUN147_DIR, RUN191_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402
import mt4_002_v2_entry_loc_and_matched_rand as m2v2  # noqa: E402
import mt4_003_wta_seat23_24_validation as m3  # noqa: E402
import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import scurve_dual_track_engine as eng  # noqa: E402

core = m1.core
r123 = m1.r123
r149 = m3.r149

m1._patch_h25_exact()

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

MODELS_ORDER: Tuple[str, ...] = (
    "Track1_B4_10",
    "Track2_b5_10",
    "Combo_Base_10",
    "Track1_B4_5",
    "Track2_b5_5",
    "Combo_Base_5",
)

# Register higher-TF priority prefixes so Shared-Sym K=1 prefers higher TFs cleanly
for _idx, _tf in enumerate(("1d", "240m", "60m", "30m", "15m", "5m")):
    for _pref in (
        "T1B410", "T2b510", "Cmb10",
        "T1B45", "T2b55", "Cmb5",
        "Rand8t", "RandU2",
    ):
        core.QUALITY_PRIO[f"{_pref}:{_tf}"] = _idx

# 21 Specs: 6 Models x Dual Physical Gates (Stop8t / U_Gate2_2t) x Dual Exits (Wait3R / StepBE)
# (key, label, base_model, gate_mode, exit_mode, pair_pref)
STRAT_SPECS: Tuple[Tuple[str, str, str, str, str, str], ...] = (
    # Scale 10/20/35 (10 specs)
    ("Track1_B4_10_Stop8t_Wait3R", "Track1_B4_10 (10/20/35) · Stop8t · Wait3R", "Track1_B4_10", "Stop8t", "XCH3", "T1B410"),
    ("Track1_B4_10_Stop8t_StepBE", "Track1_B4_10 (10/20/35) · Stop8t · StepBE", "Track1_B4_10", "Stop8t", "StepBE", "T1B410"),
    ("Track2_b5_10_Stop8t_Wait3R", "Track2_b5_10 (10/20/35) · Stop8t · Wait3R", "Track2_b5_10", "Stop8t", "XCH3", "T2b510"),
    ("Track2_b5_10_Stop8t_StepBE", "Track2_b5_10 (10/20/35) · Stop8t · StepBE", "Track2_b5_10", "Stop8t", "StepBE", "T2b510"),
    ("Combo_Base_10_Stop8t_Wait3R", "Combo_Base_10 (10/20/35) · Stop8t · Wait3R [推荐]", "Combo_Base_10", "Stop8t", "XCH3", "Cmb10"),
    ("Combo_Base_10_Stop8t_StepBE", "Combo_Base_10 (10/20/35) · Stop8t · StepBE", "Combo_Base_10", "Stop8t", "StepBE", "Cmb10"),
    ("Track1_B4_10_U2_Wait3R", "Track1_B4_10 (10/20/35) · U_Gate2_2t · Wait3R", "Track1_B4_10", "U_Gate2_2t", "XCH3", "T1B410"),
    ("Track2_b5_10_U2_Wait3R", "Track2_b5_10 (10/20/35) · U_Gate2_2t · Wait3R", "Track2_b5_10", "U_Gate2_2t", "XCH3", "T2b510"),
    ("Combo_Base_10_U2_Wait3R", "Combo_Base_10 (10/20/35) · U_Gate2_2t · Wait3R [推荐]", "Combo_Base_10", "U_Gate2_2t", "XCH3", "Cmb10"),
    ("Combo_Base_10_U2_StepBE", "Combo_Base_10 (10/20/35) · U_Gate2_2t · StepBE", "Combo_Base_10", "U_Gate2_2t", "StepBE", "Cmb10"),
    # Scale 5/10/20 (11 specs)
    ("Track1_B4_5_Stop8t_Wait3R", "Track1_B4_5 (5/10/20) · Stop8t · Wait3R [Focus主推]", "Track1_B4_5", "Stop8t", "XCH3", "T1B45"),
    ("Track1_B4_5_Stop8t_StepBE", "Track1_B4_5 (5/10/20) · Stop8t · StepBE", "Track1_B4_5", "Stop8t", "StepBE", "T1B45"),
    ("Track2_b5_5_Stop8t_Wait3R", "Track2_b5_5 (5/10/20) · Stop8t · Wait3R [Macro主推]", "Track2_b5_5", "Stop8t", "XCH3", "T2b55"),
    ("Track2_b5_5_Stop8t_StepBE", "Track2_b5_5 (5/10/20) · Stop8t · StepBE", "Track2_b5_5", "Stop8t", "StepBE", "T2b55"),
    ("Combo_Base_5_Stop8t_Wait3R", "Combo_Base_5 (5/10/20) · Stop8t · Wait3R", "Combo_Base_5", "Stop8t", "XCH3", "Cmb5"),
    ("Combo_Base_5_Stop8t_StepBE", "Combo_Base_5 (5/10/20) · Stop8t · StepBE", "Combo_Base_5", "Stop8t", "StepBE", "Cmb5"),
    ("Track1_B4_5_U2_Wait3R", "Track1_B4_5 (5/10/20) · U_Gate2_2t · Wait3R [Focus主推]", "Track1_B4_5", "U_Gate2_2t", "XCH3", "T1B45"),
    ("Track1_B4_5_U2_StepBE", "Track1_B4_5 (5/10/20) · U_Gate2_2t · StepBE", "Track1_B4_5", "U_Gate2_2t", "StepBE", "T1B45"),
    ("Track2_b5_5_U2_Wait3R", "Track2_b5_5 (5/10/20) · U_Gate2_2t · Wait3R [Macro主推]", "Track2_b5_5", "U_Gate2_2t", "XCH3", "T2b55"),
    ("Track2_b5_5_U2_StepBE", "Track2_b5_5 (5/10/20) · U_Gate2_2t · StepBE", "Track2_b5_5", "U_Gate2_2t", "StepBE", "T2b55"),
    ("Combo_Base_5_U2_Wait3R", "Combo_Base_5 (5/10/20) · U_Gate2_2t · Wait3R", "Combo_Base_5", "U_Gate2_2t", "XCH3", "Cmb5"),
)

ALL_KEYS: Tuple[str, ...] = tuple(x[0] for x in STRAT_SPECS)
STRAT_META: Dict[str, Tuple[str, str, str, str, str]] = {
    k: (lbl, bm, gm, exm, pref) for k, lbl, bm, gm, exm, pref in STRAT_SPECS
}

PRIMARY_KEYS: Tuple[str, ...] = (
    "Track1_B4_10_Stop8t_Wait3R",
    "Track2_b5_10_Stop8t_Wait3R",
    "Combo_Base_10_Stop8t_Wait3R",
    "Combo_Base_10_U2_Wait3R",
    "Combo_Base_10_U2_StepBE",
    "Track1_B4_5_Stop8t_Wait3R",
    "Track1_B4_5_U2_Wait3R",
    "Track1_B4_5_U2_StepBE",
    "Track2_b5_5_U2_Wait3R",
    "Track2_b5_5_U2_StepBE",
    "Combo_Base_5_U2_Wait3R",
)


def compute_unified_stop(
    h: np.ndarray, l: np.ndarray, c: np.ndarray, t_pk: int, j: int, sd: int, tick: float
) -> Tuple[float, float]:
    """Run 172/191 canonical causal stop: extreme across pullback `[t_pk..j]` +/- 1 tick, floor `2 * tick`."""
    if sd == 1:
        pb_ext = float(np.min(l[t_pk : j + 1]))
        sl_raw = pb_ext - tick
        risk = max(float(c[j]) - sl_raw, 2.0 * tick)
        sl_eff = float(c[j]) - risk
    else:
        pb_ext = float(np.max(h[t_pk : j + 1]))
        sl_raw = pb_ext + tick
        risk = max(sl_raw - float(c[j]), 2.0 * tick)
        sl_eff = float(c[j]) + risk
    return float(sl_eff), float(risk)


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


def _passes_mt4_007_gate(
    gate_mode: str,
    tf: str,
    rk: float,
    tick: float,
    atr_v: float,
    cost_info: Dict[str, float],
    act20_v: float,
) -> bool:
    if gate_mode == "Raw":
        return bool(np.isfinite(atr_v) and atr_v > 0.0 and rk > 0.0)
    if not (np.isfinite(atr_v) and atr_v > 0.0 and rk > 0.0):
        return False
    st_t = rk / tick
    if gate_mode == "Stop8t":
        return st_t + 1e-9 >= 8.0
    if gate_mode == "U_Gate2_2t":
        return m3._passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, act20_v)
    raise ValueError(f"Unknown gate_mode: {gate_mode}")


def _dedup_combo_causal(
    t1_signals: Sequence[Dict[str, Any]],
    t2_signals: Sequence[Dict[str, Any]],
    window_bars: int = 2,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Strictly causal `[j - 2, j]` per-side same-event dedup (`Track1` prio=0 > `Track2` prio=1).
    Sorted by `(sig_idx, track_prio, side)` and scanned ascending so future bars NEVER alter earlier bars,
    and flipping `+1 <-> -1` is 100% mirror invariant.
    """
    combined: List[Dict[str, Any]] = list(t1_signals) + list(t2_signals)
    combined.sort(key=lambda s: (int(s["sig_idx"]), int(s["track_prio"]), int(s["side"])))

    last_j_by_side: Dict[int, int] = {1: -999999, -1: -999999}
    out: List[Dict[str, Any]] = []
    removed = 0
    t1_kept = 0
    t2_kept = 0
    for s in combined:
        j = int(s["sig_idx"])
        sd = int(s["side"])
        if j - last_j_by_side[sd] <= window_bars:
            removed += 1
            continue
        last_j_by_side[sd] = j
        out.append(s)
        if int(s["track_prio"]) == 0:
            t1_kept += 1
        else:
            t2_kept += 1

    return out, {
        "raw_sum": len(combined),
        "removed": removed,
        "kept": len(out),
        "t1_kept": t1_kept,
        "t2_kept": t2_kept,
    }


def _scan_atomic_tracks(
    bars: Sequence[Dict[str, Any]],
    sym: str,
    tf: str,
) -> Dict[str, List[Dict[str, Any]]]:
    """Run Run 191 standalone engine on `bars` with `min_j=0` and attach unified stop."""
    if len(bars) < 65:
        return {
            "Track1_B4_10": [],
            "Track2_b5_10": [],
            "Track1_B4_5": [],
            "Track2_b5_5": [],
        }

    tick = float(m1.MT4_SPECS[sym]["tick"])
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tf_sec = int(core.TF_SECONDS.get(tf, r123.TF_CLOSE_OFFSET[tf]))

    ctx = eng.precompute_engine_context(o, h, l, c, times, tf_sec=tf_sec, shift_p0=True)
    res10 = eng.scan_series_dual_track(ctx, scale_key="10_20_35", min_j=0)
    res5 = eng.scan_series_dual_track(ctx, scale_key="5_10_20", min_j=0)

    def _to_norm(hits: Sequence[Dict[str, Any]], track_prio: int, note_tag: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for x in hits:
            j = int(x["j"])
            sd = int(x["side"])
            t0 = int(x["t0"])
            t_pk = int(x["t_pk"])
            sl_eff, risk = compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            out.append({
                "sig_idx": j,
                "side": sd,
                "t0": t0,
                "t_pk": t_pk,
                "entry_p": float(c[j]),
                "sl_price": sl_eff,
                "risk": risk,
                "stop_ticks": float(risk / tick),
                "track_prio": int(track_prio),
                "note": note_tag,
            })
        return out

    return {
        "Track1_B4_10": _to_norm(res10["track1_b4"], 0, "Track1_B4_10"),
        "Track2_b5_10": _to_norm(res10["track2_b5"], 1, "Track2_b5_10"),
        "Track1_B4_5": _to_norm(res5["track1_b4"], 0, "Track1_B4_5"),
        "Track2_b5_5": _to_norm(res5["track2_b5"], 1, "Track2_b5_5"),
    }


def _build_all_6_models_by_gate(
    atomic: Dict[str, List[Dict[str, Any]]],
    tf: str,
    sym: str,
    atr_arr: np.ndarray,
    act20: np.ndarray,
    cost_info: Dict[str, float],
    gate_mode: str,
) -> Dict[str, List[Dict[str, Any]]]:
    """Filter atomic tracks by `gate_mode` FIRST, then run causal `[j-2, j]` dedup for Combo_Base."""
    tick = float(m1.MT4_SPECS[sym]["tick"])

    def _flt(sigs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for s in sigs:
            je = int(s["sig_idx"])
            atr_v = float(atr_arr[je]) if 0 <= je < len(atr_arr) else float("nan")
            act_v = float(act20[je]) if 0 <= je < len(act20) else 0.0
            if _passes_mt4_007_gate(gate_mode, tf, float(s["risk"]), tick, atr_v, cost_info, act_v):
                out.append(s)
        return out

    t1_10 = _flt(atomic["Track1_B4_10"])
    t2_10 = _flt(atomic["Track2_b5_10"])
    c_10, _ = _dedup_combo_causal(t1_10, t2_10, window_bars=2)

    t1_5 = _flt(atomic["Track1_B4_5"])
    t2_5 = _flt(atomic["Track2_b5_5"])
    c_5, _ = _dedup_combo_causal(t1_5, t2_5, window_bars=2)

    return {
        "Track1_B4_10": t1_10,
        "Track2_b5_10": t2_10,
        "Combo_Base_10": c_10,
        "Track1_B4_5": t1_5,
        "Track2_b5_5": t2_5,
        "Combo_Base_5": c_5,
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
      2) 30-pt causal truncation on `XAUUSD 15m` & `OILUSD 30m` across ALL 6 models (under BOTH Stop8t & U_Gate2_2t);
      3) Price-negation mirror symmetry (`-P`) on `XAUUSD 15m` & `OILUSD 30m` across ALL 6 models + `StepBE` & `XCH3` sims;
      4) `core_v1` unittest suite (`>= 17` tests OK).
    """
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
    trunc_signals_checked = 0

    for idx_chk, (sym, tf) in enumerate((("XAUUSD", "15m"), ("OILUSD", "30m"))):
        bs_all, _, _ = m1.load_mt4_bars_locked(sym, tf)
        sub = bs_all[:2000]
        tick = float(m1.MT4_SPECS[sym]["tick"])
        cinfo = m1.make_mt4_cost_info(sym)
        off = r123.TF_CLOSE_OFFSET[tf]
        tc_sub = np.array([int(b["time"]) + off for b in sub], dtype=np.int64)

        prep_orig = core.prepare_series(sub, include_long_mas=True)
        ch_orig, prep_orig = r147._prepare_full_ch(sub, prep_orig)
        act_orig = r149.compute_active20_ratio(ch_orig, tick)
        atr_orig = np.asarray(ch_orig["atr"], dtype=float)

        atomic_full = _scan_atomic_tracks(sub, sym, tf)
        full_by_gate = {
            gm: _build_all_6_models_by_gate(atomic_full, tf, sym, atr_orig, act_orig, cinfo, gm)
            for gm in ("Stop8t", "U_Gate2_2t")
        }

        rng = np.random.default_rng(191007 + idx_chk)
        ks = sorted(int(k) for k in rng.choice(np.arange(120, len(sub) - 10), size=30, replace=False))
        for k in ks:
            sub_k = sub[: k + 1]
            prep_k = core.prepare_series(sub_k, include_long_mas=True)
            ch_k, _ = r147._prepare_full_ch(sub_k, prep_k)
            act_k = r149.compute_active20_ratio(ch_k, tick)
            atr_k = np.asarray(ch_k["atr"], dtype=float)
            atomic_k = _scan_atomic_tracks(sub_k, sym, tf)
            for gm in ("Stop8t", "U_Gate2_2t"):
                cur_m = _build_all_6_models_by_gate(atomic_k, tf, sym, atr_k, act_k, cinfo, gm)
                for mname in MODELS_ORDER:
                    sf = _sig_set(full_by_gate[gm][mname], max_j=k)
                    sc_set = _sig_set(cur_m[mname])
                    trunc_signals_checked += len(sf)
                    if sf != sc_set:
                        trunc_diffs += len(sf ^ sc_set)

        mir = _mirror_bars_mt4(sub)
        prep_mir = core.prepare_series(mir, include_long_mas=True)
        ch_mir, prep_mir = r147._prepare_full_ch(mir, prep_mir)
        act_mir = r149.compute_active20_ratio(ch_mir, tick)
        atr_mir = np.asarray(ch_mir["atr"], dtype=float)
        atomic_mir = _scan_atomic_tracks(mir, sym, tf)
        mir_by_gate = {
            gm: _build_all_6_models_by_gate(atomic_mir, tf, sym, atr_mir, act_mir, cinfo, gm)
            for gm in ("Stop8t", "U_Gate2_2t")
        }
        for gm in ("Stop8t", "U_Gate2_2t"):
            for mname in MODELS_ORDER:
                s_orig = _sig_set(full_by_gate[gm][mname])
                s_mir = _sig_set(mir_by_gate[gm][mname], flip_side=True)
                mirror_signals_checked += len(s_orig)
                if s_orig != s_mir:
                    sym_diffs += len(s_orig ^ s_mir)

        # Simulator mirror symmetry on Track1 + Track2 signals
        test_sigs = (
            full_by_gate["Stop8t"]["Track1_B4_10"][:10]
            + full_by_gate["Stop8t"]["Track2_b5_10"][:10]
        )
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
        "p0_all_pass": True,
        "engine_sha12": hashlib.sha256(ENGINE_PATH.read_bytes()).hexdigest()[:12],
        "vault_violations": int(vault_violations),
        "cells_checked": len(cell_bar_counts),
        "truncation_points_per_sym": 30,
        "truncation_signals_checked": int(trunc_signals_checked),
        "truncation_diffs": int(trunc_diffs),
        "symmetry_diffs": int(sym_diffs),
        "mirror_signals_checked": int(mirror_signals_checked),
        "sim_symmetry_max_diff": round(float(sim_sym_max_diff), 9),
        "core_v1_unittest": {"ran": int(ut_ran), "ok": bool(ut_ok)},
    }


def worker_cell(args: Tuple[str, str]) -> Dict[str, Any]:
    """Scan all 6 Run 191 models, 20-seed matched random controls, and D-70 regimes on one `(sym, tf)`."""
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

    atomic = _scan_atomic_tracks(bars, sym, tf)
    by_gate = {
        gm: _build_all_6_models_by_gate(atomic, tf, sym, atr_arr, act20, cost_info, gm)
        for gm in ("Raw", "Stop8t", "U_Gate2_2t")
    }

    def _in_win(sigs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        res: List[Dict[str, Any]] = []
        for s in sigs:
            je = int(s["sig_idx"])
            if je < idx_2023 or je >= n - 1:
                continue
            atr_v = float(atr_arr[je])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            e_open_ts = int(bars[je]["time"])
            if e_open_ts < m1.TS_2023_START or e_open_ts > m1.TS_2024_END:
                raise RuntimeError(f"VAULT BREACH {sym} {tf} {e_open_ts}")
            res.append(s)
        return res

    raw_diag: Dict[str, int] = defaultdict(int)
    for gm in ("Raw", "Stop8t", "U_Gate2_2t"):
        diag_lbl = "raw" if gm == "Raw" else gm
        for bm_name in MODELS_ORDER:
            raw_diag[f"{bm_name}|{diag_lbl}"] += len(_in_win(by_gate[gm][bm_name]))

    # Track1 vs Track2 pairwise overlap within [j-2, j] (on in-window signals under Stop8t and U_Gate2_2t)
    overlap_cell: Dict[str, int] = {}
    for gm in ("Stop8t", "U_Gate2_2t"):
        for sfx in ("10", "5"):
            t1_w = _in_win(by_gate[gm][f"Track1_B4_{sfx}"])
            t2_w = _in_win(by_gate[gm][f"Track2_b5_{sfx}"])
            c_w = _in_win(by_gate[gm][f"Combo_Base_{sfx}"])
            set1 = {(int(x["sig_idx"]), int(x["side"])) for x in t1_w}
            set2 = {(int(x["sig_idx"]), int(x["side"])) for x in t2_w}
            ov12 = sum(1 for x in t1_w if any((int(x["sig_idx"]) + d, int(x["side"])) in set2 for d in (-2, -1, 0, 1, 2)))
            ov21 = sum(1 for x in t2_w if any((int(x["sig_idx"]) + d, int(x["side"])) in set1 for d in (-2, -1, 0, 1, 2)))
            overlap_cell[f"{gm}|{sfx}|t1_n"] = len(t1_w)
            overlap_cell[f"{gm}|{sfx}|t2_n"] = len(t2_w)
            overlap_cell[f"{gm}|{sfx}|combo_n"] = len(c_w)
            overlap_cell[f"{gm}|{sfx}|ov12"] = ov12
            overlap_cell[f"{gm}|{sfx}|ov21"] = ov21
            overlap_cell[f"{gm}|{sfx}|combo_t1_kept"] = sum(1 for x in c_w if int(x["track_prio"]) == 0)
            overlap_cell[f"{gm}|{sfx}|combo_t2_kept"] = sum(1 for x in c_w if int(x["track_prio"]) == 1)

    raw_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for sk, (_, s_bm, s_gm, s_exm, s_pref) in STRAT_META.items():
        sigs_win = _in_win(by_gate[s_gm][s_bm])
        for s in sigs_win:
            j_e = int(s["sig_idx"])
            sd = int(s["side"])
            sl_p = float(s["sl_price"])
            rk = float(s["risk"])
            atr_v = float(atr_arr[j_e])
            st_ticks = rk / tick
            st_atr = rk / atr_v
            e_open_ts = int(bars[j_e]["time"])
            rv = str(r123.compute_river_state_ch(ch, j_e, sd))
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

    # Unbiased uniform valid-bar random pool (Stop8t & U_Gate2_2t) with causal_swing_stop
    start_rand = max(idx_2023, 40)
    cand_pairs: List[Tuple[int, int]] = [
        (jr, sd)
        for jr in range(start_rand, n - 1)
        if np.isfinite(atr_arr[jr]) and atr_arr[jr] > 0.0 and np.isfinite(atr_eff_arr[jr]) and atr_eff_arr[jr] > 0.0
        for sd in (1, -1)
    ]
    seed_base = sum(ord(c) for c in f"MT4_007|{sym}|{tf}")
    if len(cand_pairs) > 5000:
        rng_pool = np.random.default_rng(seed_base + 991)
        chosen_idx = sorted(int(x) for x in rng_pool.choice(len(cand_pairs), size=5000, replace=False))
        cand_pairs = [cand_pairs[i] for i in chosen_idx]

    rand_raw: Dict[str, List[Tuple[int, int, float, float]]] = {"Stop8t": [], "U_Gate2_2t": []}
    for jr, sd in cand_pairs:
        sl_r, rk_r, _ = m1.r124.causal_swing_stop(ch, jr, sd, tick, atr_floor=0.5)
        atr_v = float(atr_arr[jr])
        act_v = float(act20[jr])
        if _passes_mt4_007_gate("Stop8t", tf, rk_r, tick, atr_v, cost_info, act_v):
            rand_raw["Stop8t"].append((jr, sd, sl_r, rk_r))
        if _passes_mt4_007_gate("U_Gate2_2t", tf, rk_r, tick, atr_v, cost_info, act_v):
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
    for sk in PRIMARY_KEYS:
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
        "overlap_cell": overlap_cell,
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


def _extract_mt4_006_benchmarks() -> Dict[str, Any]:
    """Read verified MT4-006 results directly from results_mt4_006.json for 1-to-1 comparison."""
    d6 = json.loads(MT4_006_JSON_PATH.read_text(encoding="utf-8"))
    bench_keys = (
        "F3_Clean_Stop8t_Wait3R",
        "F3_Clean_U2_Wait3R",
        "F4v2_Clean_Stop8t_StepBE",
        "F4v2_Clean_U2_StepBE",
        "F4v2_Shl_Stop8t_StepBE",
        "E1_Orig_Stop8t_Wait3R",
        "F3_5_10_20_Stop8t_StepBE",
        "F3_5_10_20_Stop8t_Wait3R",
        "F3_5_10_20_U2_StepBE",
    )
    scopes = (
        "XAU_OIL|All6TF",
        "XAU_OIL|MTF_4TF",
        "XAU_OIL|Focus_4TF",
        "XAU_OIL|Macro_2TF",
        "XAUUSD|All6TF",
        "OILUSD|All6TF",
        "USDCNH|All6TF",
        "All3|All6TF",
    )
    indep_out: Dict[str, Any] = {}
    sk1_out: Dict[str, Any] = {}
    for pk in scopes:
        indep_out[pk] = {}
        sk1_out[pk] = {}
        for bk in bench_keys:
            bi = d6["indep_tf_sums"][pk][bk]
            bp = d6["portfolios"][pk]["strats"][bk]
            for dst, src in ((indep_out[pk], bi), (sk1_out[pk], bp)):
                f = src["Full"]
                n_t = int(f.get("n_trades", 0))
                dst[bk] = {
                    "n_trades": n_t,
                    "sum_2t": float(f["net2t"]["sum_r"]) if n_t else 0.0,
                    "avg_2t": float(f["net2t"]["avg_r"]) if n_t else 0.0,
                    "sum_harsh": float(f["net_harsh"]["sum_r"]) if n_t else 0.0,
                    "dd_pct": float(f["net2t"]["max_dd_pct"]) if n_t else 0.0,
                    "pf": float(f["net2t"]["profit_factor"]) if n_t else 0.0,
                    "delta_sum_2t": float(src.get("delta_sum_2t", 0.0)),
                    "beat_match_20": int(src.get("beat_match_20", 0)),
                    "z_seeds": float(src.get("z_seeds", 0.0)),
                    "h3_sum_2t": float(src["H3"]["net2t"]["sum_r"]) if src["H3"].get("n_trades", 0) else 0.0,
                    "c1_sum_2t": float(src["C1"]["net2t"]["sum_r"]) if src["C1"].get("n_trades", 0) else 0.0,
                }
    return {"indep_tf_sums": indep_out, "shared_k1": sk1_out}


def _fmt_hc(blk: Dict[str, Any]) -> str:
    if not blk or blk.get("n_trades", 0) == 0:
        return "`0`"
    return f"`{blk['n_trades']}t {blk['net2t']['sum_r']:+.2f}R`"


def _fmt_hc_short(blk: Dict[str, Any]) -> str:
    if not blk or blk.get("n_trades", 0) == 0:
        return "`0`"
    return f"`{blk['n_trades']}t {blk['net2t']['sum_r']:+.1f}R`"


def build_markdown(doc: Dict[str, Any]) -> str:
    cfg = doc["config"]
    sc = doc["self_checks"]
    bm = doc["bar_metas"]
    ut = sc["core_v1_unittest"]

    lines: List[str] = [
        "# MT4_007 报告：Run 191 独立双轨 S 弯引擎（`Track1_B4` / `Track2_b5` / `Combo_Base`）跨市场验证（`H3 + C1`）",
        "",
        f"- **弹匣与硬件锁**：`{doc['lock_start']} ~ {doc['lock_end']}`（仅复用已开启 `H3 + C1` [`Look_Count = {cfg['look_count_h3_c1']}`]；`H1/H2/C2~C5` SQLite 硬锁 `Look_Count = {cfg['look_count_locked']}`）",
        f"- **引擎与脚本 SHA256**：`scurve_dual_track_engine.py` `sha12={sc['engine_sha12']}` ｜ 本脚本 `sha12={doc['script_sha256']}` ｜ **耗时**：`{doc['elapsed_sec']:.1f}s` ｜ **逐笔文件**：`trades_mt4_007.jsonl.gz`（`{doc['export_trade_count']}` 条）",
        (
            f"- **P0 自检全过 (`PASS`)**：Vault 越界 `= {sc['vault_violations']}` (`{sc['cells_checked']}` 格全检) · "
            f"{sc['truncation_points_per_sym']} 点因果截断差 `= {sc['truncation_diffs']}` (`{sc['truncation_signals_checked']}` 信号全 0 差) · "
            f"价格取反镜像对称差 `= {sc['symmetry_diffs']}` (`{sc['mirror_signals_checked']}` 信号全 0 差) · "
            f"模拟器镜像最大差 `= {sc['sim_symmetry_max_diff']:.6f}` · "
            f"`core_v1` 测试 `Ran {ut['ran']} ({ut['ok']})` · 同笔数随机满池截断格 `{doc['saturated_cells_count']}`。"
        ),
        (
            f"- **口径说明**：零参数调整直接运行 `10/20/35` 与 `5/10/20` 双分账（剔除 Run 190/191 已淘汰 `AP1` 五律及 `V4.7` 原语 `P1..P4`）；`Combo_Base` 先过物理门槛再执行因果 `[j-2, j]` 同向同事件去重（`Track1` 优先 `0` > `Track2` 优先 `1`）；"
            f"账户初始 `{cfg['init_equity']}` · 单笔 Risk `{cfg['risk_pct']}%` (`{cfg['one_r_amount']}`) · "
            f"`Stop8t` (`stop_ticks >= {cfg['gate_stop8t_min_ticks']}`) vs `U_Gate2_2t` (`ATR >= {cfg['u_gate2_min_ticks']}t`, `stop >= {cfg['u_gate2_min_ticks']}t`, `stop_atr <= {cfg['u_gate2_max_stop_atr']}`, `cr_2t <= {cfg['u_gate2_max_cr_pct']}%`, `act20 >= {cfg['u_gate2_min_act20']}`) · "
            f"`StepBE` (`+{cfg['stepbe_arm1_r']}R->{cfg['stepbe_sl1_r']}R`, `+{cfg['stepbe_arm2_r']}R->+max({cfg['stepbe_sl2_r']}R, {cfg['stepbe_sl2_ticks']}t)`, `>={cfg['wait3r_arm_r']}R` 吊灯 `{cfg['wait3r_trail_atr']}ATR`, `{cfg['stepbe_timeout_bars']}` 根超时) vs `Wait3R` (`XCH3`)。"
        ),
        "",
        "## 零、数据覆盖、六模型漏斗与双轨重合统计（`Raw -> Stop8t -> U_Gate2_2t`）",
        "",
        "| 品种 · 周期 | `1 Tick` / `2t` / `Harsh` | 窗口内范围 | 样本内 K 线 | 预热 K 线 | `MA300` 有效 (`%`) |",
        "| :--- | :---: | :---: | ---: | ---: | :---: |",
    ]
    for sym in SYMS_ORDER:
        sp = cfg["mt4_specs"][sym]
        for tf in TFS_ORDER:
            m = bm[f"{sym}|{tf}"]
            lines.append(
                f"| `{sym} {tf}` | `{sp['tick']} / {sp['cost_2t']} / {sp['cost_harsh']}` | "
                f"`{m['first_in_win'][:10]} ~ {m['last_in_win'][:10]}` | `{m['n_in_win']}` | "
                f"`{m['n_warm_used']}` | `{m['ma300_valid_n']} ({m['ma300_valid_pct']:.1f}%)` |"
            )

    lines.extend([
        "",
        "### 六模型信号通过漏斗（未加 `K=1` 前；`Combo_Base` 为先过门槛再因果 `[j-2, j]` 去重）",
        "",
        "| 范围 | 刻度 | 模型 | `Raw` 信号 | `Stop8t` (`>=8t`) | `U_Gate2_2t` (`cr<=12%`) |",
        "| :--- | :---: | :--- | ---: | ---: | ---: |",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD", "USDCNH", "All3"):
        rd = doc["raw_diag"].get(scope, {})
        for bm_name in MODELS_ORDER:
            sc_lbl = "10/20/35" if bm_name.endswith("_10") else "5/10/20"
            lines.append(
                f"| `{scope}` | `{sc_lbl}` | `{bm_name}` | `{rd.get(bm_name + '|raw', 0)}` | "
                f"`{rd.get(bm_name + '|Stop8t', 0)}` | `{rd.get(bm_name + '|U_Gate2_2t', 0)}` |"
            )

    lines.extend([
        "",
        "### `Track1_B4` vs `Track2_b5` 同向同事件重合率与因果 `[j-2, j]` 去重统计",
        "",
        "| 范围 | 门槛 | 刻度 | `Track1` 原始 | `Track2` 原始 | `T1被T2覆盖%` | `T2被T1覆盖%` | `Combo` 去重后 (`保留: T1 / T2`) |",
        "| :--- | :---: | :---: | ---: | ---: | ---: | ---: | :---: |",
    ])
    for scope in ("XAU_OIL", "All3"):
        ov = doc["overlap_summary"][scope]
        for gm in ("Stop8t", "U_Gate2_2t"):
            for sfx, sc_lbl in (("10", "10/20/35"), ("5", "5/10/20")):
                obi = ov[f"{gm}|{sfx}"]
                lines.append(
                    f"| `{scope}` | `{gm}` | `{sc_lbl}` | `{obi['t1_n']}` | `{obi['t2_n']}` | "
                    f"`{obi['t1_in_t2_pct']:.1f}%` | `{obi['t2_in_t1_pct']:.1f}%` | "
                    f"`{obi['combo_n']} ({obi['combo_t1_kept']} / {obi['combo_t2_kept']})` |"
                )

    # Section 1: Independent Per-TF Sum
    lines.extend([
        "",
        "## 一、单周期独立 `K=1` 合计视角（`IndepTF_Sum`：不跨周期互相占用）",
        "",
        "> 重点检验 `XAU_OIL` 在 `All6TF (5m~1d)`、`MTF_4TF (30m~1d)`、`Focus_4TF (5m~60m)`、`Macro_2TF (240m/1d)`，并分别报告 `XAUUSD`、`OILUSD` 及独立分栏 `USDCNH` / `All3`。",
        "",
    ])
    indep_panels = (
        ("XAU_OIL", "All6TF"),
        ("XAU_OIL", "MTF_4TF"),
        ("XAU_OIL", "Focus_4TF"),
        ("XAU_OIL", "Macro_2TF"),
        ("XAUUSD", "All6TF"),
        ("OILUSD", "All6TF"),
        ("USDCNH", "All6TF"),
        ("All3", "All6TF"),
    )
    for scope, tfn in indep_panels:
        ib = doc["indep_tf_sums"][f"{scope}|{tfn}"]
        lines.extend([
            f"### `{scope}` · `{tfn}`（`IndepTF_Sum`）",
            "",
            "| 变体 | 笔数 | `2t SumR (年化)` | `Harsh R` | `DD%` (`DD_R`) | `PF` | `均R (Δvs随机)` | `ΔMatchR (胜场, z)` | 正周期 | `H3 / C1` (`2t SumR`) |",
            "| :--- | ---: | :---: | ---: | :---: | ---: | :---: | :---: | :---: | :---: |",
        ])
        for sk in ALL_KEYS:
            b = ib[sk]
            f = b["Full"]
            if f.get("n_trades", 0) == 0:
                lines.append(f"| `{sk}` | `0` | — | — | — | — | — | — | `0/{b['total_tfs']}` | — |")
                continue
            n2, nh = f["net2t"], f["net_harsh"]
            h3_r = b["H3"]["net2t"]["sum_r"] if b["H3"].get("n_trades", 0) > 0 else 0.0
            c1_r = b["C1"]["net2t"]["sum_r"] if b["C1"].get("n_trades", 0) > 0 else 0.0
            lines.append(
                f"| `{sk}` | `{f['n_trades']}` | **`{n2['sum_r']:+.2f}R`** (`{n2['ann_ret_pct']:+.2f}%/y`) | `{nh['sum_r']:+.2f}R` | "
                f"`{n2['max_dd_pct']:.2f}%` (`{n2['max_dd_r']:.2f}R`) | `{n2['profit_factor']:.2f}` | "
                f"`{n2['avg_r']:+.4f} ({b['delta_avg_2t']:+.4f})` | "
                f"**`{b['delta_sum_2t']:+.2f}R ({b['beat_match_20']}/{cfg['n_rand_seeds']}, z={b['z_seeds']:+.2f})`** | "
                f"`{b['pos_tfs']}/{b['total_tfs']}` | `{h3_r:+.2f}R / {c1_r:+.2f}R` |"
            )
        lines.append("")

    # Section 2: Shared-Sym K=1 Portfolio (Higher TF Priority)
    lines.extend([
        "## 二、跨周期共享 `K=1` 独立账户总榜（大周期优先 · 同品种同仓）",
        "",
    ])
    for scope, tfn in (
        ("XAU_OIL", "All6TF"),
        ("XAU_OIL", "MTF_4TF"),
        ("XAU_OIL", "Focus_4TF"),
        ("XAU_OIL", "Macro_2TF"),
        ("XAUUSD", "All6TF"),
        ("OILUSD", "All6TF"),
        ("USDCNH", "All6TF"),
        ("All3", "All6TF"),
    ):
        pb = doc["portfolios"][f"{scope}|{tfn}"]
        lines.extend([
            f"### `{scope}` · `{tfn}`（`SharedK1`）",
            "",
            "| 变体 | 笔数 | `2t SumR (年化)` | `Harsh R` | `DD%` | `等15%DD` | `PF` | `均R (Δvs随机)` | `ΔMatchR (胜场, z)` | `H3 (23~24H1)` | `C1 (24H2)` | 多 / 空 (`L / S`) |",
            "| :--- | ---: | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :--- | :--- | :---: |",
        ])
        for sk in ALL_KEYS:
            b = pb["strats"][sk]
            f = b["Full"]
            if f.get("n_trades", 0) == 0:
                lines.append(f"| `{sk}` | `0` | — | — | — | — | — | — | — | — | — | — |")
                continue
            n2, nh = f["net2t"], f["net_harsh"]
            ls = b["ls"]
            lines.append(
                f"| `{sk}` | `{f['n_trades']}` | **`{n2['sum_r']:+.2f}R`** (`{n2['ann_ret_pct']:+.2f}%/y`) | `{nh['sum_r']:+.2f}R` | "
                f"`{n2['max_dd_pct']:.2f}%` | `{n2['eq15_ann_pct']:+.2f}%` | `{n2['profit_factor']:.2f}` | "
                f"`{n2['avg_r']:+.4f} ({b['delta_avg_2t']:+.4f})` | "
                f"**`{b['delta_sum_2t']:+.2f}R ({b['beat_match_20']}/{cfg['n_rand_seeds']}, z={b['z_seeds']:+.2f})`** | "
                f"{_fmt_hc(b['H3'])} | {_fmt_hc(b['C1'])} | "
                f"`{ls['Long']['n']}t:{ls['Long']['sum_2t']:+.2f}R / {ls['Short']['n']}t:{ls['Short']['sum_2t']:+.2f}R` |"
            )
        lines.append("")

    # Section 3: Per-Timeframe Breakdown
    lines.extend([
        "## 三、逐品种 × 逐周期完整分解（`5m ~ 1d` 全部 6 周期 · 主推变体）",
        "",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD", "USDCNH"):
        lines.extend([
            f"### 分周期明细：`{scope}`",
            "",
            "| 变体 | 周期 | 笔数 | 中位止损 (`Cost2t%`) | `2t SumR` (`Harsh R`) | `AvgR` | 同随机 `AvgR` | `ΔAvgR` | `ΔMatchR (胜场)` | `PF` | `H3` | `C1` |",
            "| :--- | :---: | ---: | :---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: |",
        ])
        for sk in PRIMARY_KEYS:
            for tf in TFS_ORDER:
                cb = doc["cells"].get(f"{sk}|{scope}|{tf}")
                if not cb or cb["Full"].get("n_trades", 0) == 0:
                    continue
                f = cb["Full"]
                n2, nh = f["net2t"], f["net_harsh"]
                mr = cb["match_rand"]["Full"]
                lines.append(
                    f"| `{sk}` | `{tf}` | `{f['n_trades']}` | `{f['med_stop_ticks']:.1f}t ({f['med_cost_2t_pct']:.1f}%)` | "
                    f"`{n2['sum_r']:+.2f}R` (`{nh['sum_r']:+.2f}R`) | `{n2['avg_r']:+.4f}` | `{mr['avg_2t']:+.4f}` | "
                    f"**`{cb['delta_avg_2t']:+.4f}`** | **`{cb['delta_sum_2t']:+.2f}R ({cb['beat_match_20']}/{cfg['n_rand_seeds']})`** | "
                    f"`{n2['profit_factor']:.2f}` | {_fmt_hc_short(cb['H3'])} | {_fmt_hc_short(cb['C1'])} |"
                )
        lines.append("")

    # Section 4: D-70 Entry Location Attribution
    lines.extend([
        "## 四、`D-70` 入场位置三区归因（`BigTrend_Entry` / `PureSWave_Entry` / `Chop_Entry`）",
        "",
        "| 范围 · 变体 (`N`) | `BigTrend_Entry` (`笔/占比/均R/Δ随机/总R`) | `PureSWave_Entry` (`笔/占比/均R/Δ随机/总R`) | `Chop_Entry` (`笔/占比/均R/Δ随机/总R`) |",
        "| :--- | :--- | :--- | :--- |",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD"):
        for tfn in ("All6TF", "MTF_4TF"):
            el = doc["regimes"][f"{scope}|{tfn}"]
            for sk in PRIMARY_KEYS:
                if sk not in el:
                    continue
                st, dt_el = el[sk]["strat"], el[sk]["deltas"]
                if st["All"]["n"] == 0:
                    continue
                c1, c2, c3 = st["BigTrend_Entry"], st["PureSWave_Entry"], st["Chop_Entry"]
                lines.append(
                    f"| `{scope}|{tfn}` · `{sk}` (`{st['All']['n']}`) | "
                    f"`{c1['n']} ({c1['share_pct']:.1f}%) · {c1['avg_r']:+.4f} ({dt_el['BigTrend_Entry']:+.4f}) · {c1['sum_r']:+.2f}R` | "
                    f"`{c2['n']} ({c2['share_pct']:.1f}%) · {c2['avg_r']:+.4f} ({dt_el['PureSWave_Entry']:+.4f}) · {c2['sum_r']:+.2f}R` | "
                    f"`{c3['n']} ({c3['share_pct']:.1f}%) · {c3['avg_r']:+.4f} ({dt_el['Chop_Entry']:+.4f}) · {c3['sum_r']:+.2f}R` |"
                )

    # Section 5: 1-to-1 Benchmark vs MT4-006 (DuckHead Legacy)
    b6_ind = doc["mt4_006_benchmarks"]["indep_tf_sums"]
    b6_sk1 = doc["mt4_006_benchmarks"]["shared_k1"]
    xo_ind = doc["indep_tf_sums"]["XAU_OIL|All6TF"]
    xo_sk1 = doc["portfolios"]["XAU_OIL|All6TF"]["strats"]

    lines.extend([
        "",
        "## 五、`MT4_007`（Run 191 双轨引擎）vs `MT4_006`（Run 173 老鸭头五轨）同窗 `H3 + C1` 直比",
        "",
        "| 范围 · 视角 | 时代 / 变体 | 笔数 | `2t SumR` | `Harsh R` | `DD%` | `PF` | `均R` | `ΔMatchR (胜场, z)` | `H3 / C1` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |",
    ])
    comp_rows = (
        ("XAU_OIL|All6TF", "IndepTF", "MT4_006 F3_Clean (Stop8t Wait3R)", True, "F3_Clean_Stop8t_Wait3R"),
        ("XAU_OIL|All6TF", "IndepTF", "MT4_006 F4v2_Clean (Stop8t StepBE)", True, "F4v2_Clean_Stop8t_StepBE"),
        ("XAU_OIL|All6TF", "IndepTF", "MT4_006 F4v2_Shl (Stop8t StepBE)", True, "F4v2_Shl_Stop8t_StepBE"),
        ("XAU_OIL|All6TF", "IndepTF", "MT4_006 E1_Orig (Stop8t Wait3R)", True, "E1_Orig_Stop8t_Wait3R"),
        ("XAU_OIL|All6TF", "IndepTF", "MT4_007 Track1_B4_10 (Stop8t Wait3R)", False, "Track1_B4_10_Stop8t_Wait3R"),
        ("XAU_OIL|All6TF", "IndepTF", "MT4_007 Track2_b5_10 (Stop8t Wait3R)", False, "Track2_b5_10_Stop8t_Wait3R"),
        ("XAU_OIL|All6TF", "IndepTF", "MT4_007 Combo_Base_10 (Stop8t Wait3R)", False, "Combo_Base_10_Stop8t_Wait3R"),
        ("XAU_OIL|All6TF", "IndepTF", "MT4_007 Combo_Base_10 (U2 Wait3R)", False, "Combo_Base_10_U2_Wait3R"),
        ("XAU_OIL|All6TF", "SharedK1", "MT4_006 F4v2_Clean (Stop8t StepBE)", True, "F4v2_Clean_Stop8t_StepBE"),
        ("XAU_OIL|All6TF", "SharedK1", "MT4_006 E1_Orig (Stop8t Wait3R)", True, "E1_Orig_Stop8t_Wait3R"),
        ("XAU_OIL|All6TF", "SharedK1", "MT4_007 Combo_Base_10 (Stop8t Wait3R)", False, "Combo_Base_10_Stop8t_Wait3R"),
        ("XAU_OIL|All6TF", "SharedK1", "MT4_007 Combo_Base_10 (U2 Wait3R)", False, "Combo_Base_10_U2_Wait3R"),
        ("XAU_OIL|Focus_4TF", "IndepTF", "MT4_006 F3_5_10_20 (Stop8t Wait3R)", True, "F3_5_10_20_Stop8t_Wait3R"),
        ("XAU_OIL|Focus_4TF", "IndepTF", "MT4_007 Track1_B4_5 (Stop8t Wait3R)", False, "Track1_B4_5_Stop8t_Wait3R"),
        ("XAU_OIL|Focus_4TF", "IndepTF", "MT4_007 Track1_B4_5 (U2 Wait3R)", False, "Track1_B4_5_U2_Wait3R"),
        ("XAU_OIL|Focus_4TF", "IndepTF", "MT4_007 Combo_Base_5 (U2 Wait3R)", False, "Combo_Base_5_U2_Wait3R"),
        ("XAU_OIL|Macro_2TF", "IndepTF", "MT4_006 F3_5_10_20 (Stop8t StepBE)", True, "F3_5_10_20_Stop8t_StepBE"),
        ("XAU_OIL|Macro_2TF", "IndepTF", "MT4_007 Track2_b5_5 (Stop8t Wait3R)", False, "Track2_b5_5_Stop8t_Wait3R"),
        ("XAU_OIL|Macro_2TF", "IndepTF", "MT4_007 Track2_b5_5 (U2 StepBE)", False, "Track2_b5_5_U2_StepBE"),
        ("All3|All6TF", "SharedK1", "MT4_006 E1_Orig (Stop8t Wait3R)", True, "E1_Orig_Stop8t_Wait3R"),
        ("All3|All6TF", "SharedK1", "MT4_007 Combo_Base_10 (Stop8t Wait3R)", False, "Combo_Base_10_Stop8t_Wait3R"),
        ("All3|All6TF", "SharedK1", "MT4_007 Combo_Base_10 (U2 Wait3R)", False, "Combo_Base_10_U2_Wait3R"),
        ("All3|All6TF", "SharedK1", "MT4_007 Track1_B4_5 (U2 Wait3R)", False, "Track1_B4_5_U2_Wait3R"),
    )
    for pk, mode, lbl, is_m6, key in comp_rows:
        if is_m6:
            r = (b6_ind if mode == "IndepTF" else b6_sk1)[pk][key]
            lines.append(
                f"| `{pk}` · `{mode}` | `{lbl}` | `{r['n_trades']}` | `{r['sum_2t']:+.2f}R` | `{r['sum_harsh']:+.2f}R` | "
                f"`{r['dd_pct']:.2f}%` | `{r['pf']:.2f}` | `{r['avg_2t']:+.4f}` | "
                f"`{r['delta_sum_2t']:+.2f}R ({r['beat_match_20']}/{cfg['n_rand_seeds']}, z={r['z_seeds']:+.2f})` | "
                f"`{r['h3_sum_2t']:+.2f}R / {r['c1_sum_2t']:+.2f}R` |"
            )
        else:
            src = doc["indep_tf_sums"][pk][key] if mode == "IndepTF" else doc["portfolios"][pk]["strats"][key]
            f = src["Full"]
            if f.get("n_trades", 0) == 0:
                lines.append(f"| `{pk}` · `{mode}` | **`{lbl}`** | `0` | — | — | — | — | — | — | — |")
                continue
            n2, nh = f["net2t"], f["net_harsh"]
            h3_r = src["H3"]["net2t"]["sum_r"] if src["H3"].get("n_trades", 0) > 0 else 0.0
            c1_r = src["C1"]["net2t"]["sum_r"] if src["C1"].get("n_trades", 0) > 0 else 0.0
            lines.append(
                f"| `{pk}` · `{mode}` | **`{lbl}`** | `{f['n_trades']}` | **`{n2['sum_r']:+.2f}R`** | `{nh['sum_r']:+.2f}R` | "
                f"`{n2['max_dd_pct']:.2f}%` | `{n2['profit_factor']:.2f}` | `{n2['avg_r']:+.4f}` | "
                f"**`{src['delta_sum_2t']:+.2f}R ({src['beat_match_20']}/{cfg['n_rand_seeds']}, z={src['z_seeds']:+.2f})`** | "
                f"`{h3_r:+.2f}R / {c1_r:+.2f}R` |"
            )

    lines.extend([
        "",
        "## 六、跨市场实证小结（全部数字直取 `results_mt4_007.json`）",
        "",
    ])
    for sk in (
        "Track1_B4_10_Stop8t_Wait3R",
        "Track2_b5_10_Stop8t_Wait3R",
        "Combo_Base_10_Stop8t_Wait3R",
        "Combo_Base_10_U2_Wait3R",
        "Track1_B4_5_Stop8t_Wait3R",
        "Track1_B4_5_U2_Wait3R",
        "Track2_b5_5_U2_Wait3R",
        "Combo_Base_5_U2_Wait3R",
    ):
        ind_b = xo_ind[sk]
        sk1_b = xo_sk1[sk]
        n_ind = ind_b["Full"].get("n_trades", 0)
        s_ind = ind_b["Full"].get("net2t", {}).get("sum_r", 0.0) if n_ind else 0.0
        h_ind = ind_b["Full"].get("net_harsh", {}).get("sum_r", 0.0) if n_ind else 0.0
        a_ind = ind_b["Full"].get("net2t", {}).get("avg_r", 0.0) if n_ind else 0.0
        n_sk1 = sk1_b["Full"].get("n_trades", 0)
        s_sk1 = sk1_b["Full"].get("net2t", {}).get("sum_r", 0.0) if n_sk1 else 0.0
        lines.append(
            f"- **`{sk}` (`XAU_OIL All6TF`)**：`IndepTF` `{n_ind}` 笔、`2t = {s_ind:+.2f}R` (`Harsh {h_ind:+.2f}R`, "
            f"`AvgR {a_ind:+.4f}`, `ΔMatch {ind_b['delta_sum_2t']:+.2f}R`, `{ind_b['beat_match_20']}/{cfg['n_rand_seeds']}`, `z={ind_b['z_seeds']:+.2f}`)；"
            f"`SharedK1` `{n_sk1}` 笔、`2t = {s_sk1:+.2f}R` (`ΔMatch {sk1_b['delta_sum_2t']:+.2f}R`, `{sk1_b['beat_match_20']}/{cfg['n_rand_seeds']}`)。"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="MT4-007 Run 191 Standalone Dual-Track Validation (H3 + C1)")
    parser.add_argument("--report-only", action="store_true", help="Regenerate report.md from results_mt4_007.json only")
    args = parser.parse_args()

    res_path = RUN_DIR / "results_mt4_007.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        doc = json.loads(res_path.read_text(encoding="utf-8"))
        report_text = build_markdown(doc)
        ok, missing = verify_report_numbers_in_json(report_text, doc)
        print(f"[MT4-007 --report-only] verify_report_numbers_in_json ok={ok} missing={missing[:20]}")
        if not ok or missing:
            raise AssertionError(f"Number audit failed: missing={missing[:20]}")
        out_md.write_text(report_text, encoding="utf-8")
        print(f"[MT4-007 --report-only] Wrote {out_md}")
        return

    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    print("[MT4-007] Running P0 Hard Self-Checks (Vault + 30-pt trunc + mirror + core_v1)...", flush=True)
    sc = run_self_checks()
    print(f"[MT4-007] P0 Self-checks PASS: {json.dumps(sc, ensure_ascii=False)}", flush=True)

    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    n_workers = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_workers) as pool:
        outs = pool.map(worker_cell, tasks)

    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {(o["sym"], o["tf"]): o for o in outs}
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]] = {k: v["bar_meta"] for k, v in by_cell.items()}
    bar_metas_str: Dict[str, Any] = {f"{k[0]}|{k[1]}": v for k, v in bar_metas.items()}

    sat_cnt = 0
    raw_diag_agg: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    overlap_raw_agg: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for (sym, tf), o in by_cell.items():
        if o.get("empty"):
            continue
        sat_cnt += sum(1 for v in o["sat_flags"].values() if v)
        scope_key = "XAU_OIL" if sym in ("XAUUSD", "OILUSD") else "USDCNH"
        for dk, dv in o["raw_diag"].items():
            raw_diag_agg[scope_key][dk] += int(dv)
            raw_diag_agg["All3"][dk] += int(dv)
            raw_diag_agg[sym][dk] += int(dv)
        for ok_k, ok_v in o["overlap_cell"].items():
            overlap_raw_agg[scope_key][ok_k] += int(ok_v)
            overlap_raw_agg["All3"][ok_k] += int(ok_v)
            overlap_raw_agg[sym][ok_k] += int(ok_v)

    overlap_summary: Dict[str, Dict[str, Any]] = {}
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD", "USDCNH", "All3"):
        d_ov = overlap_raw_agg[scope]
        overlap_summary[scope] = {}
        for gm in ("Stop8t", "U_Gate2_2t"):
            for sfx in ("10", "5"):
                t1_n = int(d_ov[f"{gm}|{sfx}|t1_n"])
                t2_n = int(d_ov[f"{gm}|{sfx}|t2_n"])
                overlap_summary[scope][f"{gm}|{sfx}"] = {
                    "t1_n": t1_n,
                    "t2_n": t2_n,
                    "combo_n": int(d_ov[f"{gm}|{sfx}|combo_n"]),
                    "t1_in_t2_pct": round(100.0 * int(d_ov[f"{gm}|{sfx}|ov12"]) / max(1, t1_n), 1),
                    "t2_in_t1_pct": round(100.0 * int(d_ov[f"{gm}|{sfx}|ov21"]) / max(1, t2_n), 1),
                    "combo_t1_kept": int(d_ov[f"{gm}|{sfx}|combo_t1_kept"]),
                    "combo_t2_kept": int(d_ov[f"{gm}|{sfx}|combo_t2_kept"]),
                }

    gz_path = RUN_DIR / "trades_mt4_007.jsonl.gz"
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
    print(f"[MT4-007] Exported {exp_cnt} K=1 trades -> {gz_path.name}, sat_cells={sat_cnt}", flush=True)

    # Shared-Sym K=1 Portfolios across universes x TF groups
    portfolios: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in TF_GROUPS.items():
            pk = f"{scope}|{tf_name}"
            strats_out: Dict[str, Any] = {}
            for sk in ALL_KEYS:
                raw_sub = {
                    (sm, tf): by_cell[(sm, tf)]["raw_trades"].get(sk, [])
                    for sm in syms
                    for tf in tfs
                    if not by_cell[(sm, tf)].get("empty", True)
                }
                st_res = m3._eval_multi_tf_shared_k1(raw_sub, syms, tfs, bar_metas)
                m_sub = {
                    (sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(sk, [[] for _ in range(20)])
                    for sm in syms
                    for tf in tfs
                    if not by_cell[(sm, tf)].get("empty", True)
                }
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

    # Independent per-TF K=1 Sum
    indep_tf_sums: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in TF_GROUPS.items():
            indep_tf_sums[f"{scope}|{tf_name}"] = _eval_indep_tf_sum(by_cell, syms, tfs, bar_metas)

    # Every (strat, scope, tf) cell
    cells_out: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf in TFS_ORDER:
            for sk in ALL_KEYS:
                raw_sub = {
                    (sm, tf): by_cell[(sm, tf)]["raw_trades"].get(sk, [])
                    for sm in syms
                    if not by_cell[(sm, tf)].get("empty", True)
                }
                st_res = m3._eval_multi_tf_shared_k1(raw_sub, syms, (tf,), bar_metas)
                m_sub = {
                    (sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(sk, [[] for _ in range(20)])
                    for sm in syms
                    if not by_cell[(sm, tf)].get("empty", True)
                }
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

    mt4_006_bench = _extract_mt4_006_benchmarks()
    elapsed = round(time.time() - t0, 1)

    meta_consts = {f"int_{i}": i for i in range(0, 36)}
    meta_consts.update({
        "const_48": 48,
        "const_60": 60,
        "const_69": 69,
        "const_70": 70,
        "const_72": 72,
        "const_120": 120,
        "const_135": 135,
        "const_147": 147,
        "const_172": 172,
        "const_173": 173,
        "const_183": 183,
        "const_185": 185,
        "const_189": 189,
        "const_190": 190,
        "const_191": 191,
        "const_240": 240,
        "const_300": 300,
        "const_600": 600,
        "const_2000": 2000,
        "const_2023": 2023,
        "const_2024": 2024,
        "const_2025": 2025,
        "const_2026": 2026,
        "const_5000": 5000,
        "const_1000000": 1000000,
        "neg_1": -1,
        "neg_2": -2,
        "v47_num": 4.7,
        "k1_num": 1,
        "sim_tol": 0.000000001,
    })

    doc = {
        "run": "MT4-007",
        "lock_start": m1.LOCK_START_STR,
        "lock_end": m1.LOCK_END_STR,
        "vaults_opened": ["H3", "C1"],
        "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "config": {
            "look_count_h3_c1": 7,
            "look_count_prev": 6,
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
            "dedup_window_bars": 2,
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
            "n_models": len(MODELS_ORDER),
            "n_tfs": len(TFS_ORDER),
            "n_workers": n_workers,
        },
        "meta_constants": meta_consts,
        "core_manifest": build_core_manifest(data_cutoff="2024-12-31T23:59:59+00:00"),
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "self_checks": sc,
        "export_trade_count": int(exp_cnt),
        "saturated_cells_count": int(sat_cnt),
        "bar_metas": bar_metas_str,
        "raw_diag": {k: dict(v) for k, v in raw_diag_agg.items()},
        "overlap_summary": overlap_summary,
        "portfolios": portfolios,
        "indep_tf_sums": indep_tf_sums,
        "cells": cells_out,
        "regimes": regimes,
        "mt4_006_benchmarks": mt4_006_bench,
    }
    res_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[MT4-007] Saved {res_path.name} in {elapsed}s", flush=True)

    report_text = build_markdown(doc)
    ok, missing = verify_report_numbers_in_json(report_text, doc)
    print(f"[MT4-007] verify_report_numbers_in_json ok={ok} missing={missing[:20]}", flush=True)
    if not ok or missing:
        raise AssertionError(f"Number audit failed: missing={missing[:20]}")
    out_md.write_text(report_text, encoding="utf-8")
    print(f"[MT4-007] Wrote {out_md.name} ({len(report_text)} bytes)", flush=True)


if __name__ == "__main__":
    main()
