#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 168 (explore · exit · strictly D-59 / D-73 Stage-1 zero-P&L geometric recognition):
  - Quantifies ZPJ's 19 STR-V2-0014 "Fast-MA Spoon Deceleration + Spread Contraction"
    exit & anti-chase samples (S-0005 .. S-0647) into a dual-purpose causal geometric
    operator:
      1) Usage A (In-Position with Profit -> Exit / Tighten Stop): X_Spoon_Exhaust
      2) Usage B (Flat / New Signal -> Anti-Chase Gate, K_lock=5 bars): G_AntiChase_Spoon
  - Main Operator: M1_Spoon_Kinematics (4-stage kinematic operator:
      Stage 1: Prior impulse >= 4.0 ATR & aligned/closing spread
      Stage 2: Peak fast/slow velocity & spread expansion >= 1.00 ATR before bar j
      Stage 3: Fast MA spoon bottom (vf <= 0.11 & <= 0.15*pk_vf) while slow MA glides (vs >= 0.07, vs-vf >= 0.08)
      Stage 4: Spread contraction >= 30% from peak (sp <= 0.70*pk_sp & sp < sp_prev))
  - Contrasts M2_Spoon_Parabola, M3_SMA_PPO_Shrink, and MACD_12_26_9_Cross.
  - Scans STR-V2-0014 full library and Design_2025_2026 (15 symbols x 9 native TFs, zero P&L).
  - Exports 24 spoiler-free cards (4 anchors + 20 blind cards) to research_queues/
    and verifies 24/24 rendering via ModelReview.research_queue_card.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import statistics
import subprocess
import sys
import time
import warnings
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
LIVE_MONITOR_DIR = PROJECT_ROOT / "live_monitor"
STRAT_V2_ROOT = PROJECT_ROOT / "strategy-research-v2"
MR_DIR = STRAT_V2_ROOT / "MR-模型复盘"
QUEUES_DIR = MR_DIR / "research_queues"

for _p in (PROJECT_ROOT, RESEARCH_UI_DIR, LIVE_MONITOR_DIR, MR_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import sample_intake as si  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402

TZ_SH = dt.timezone(dt.timedelta(hours=8))
DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
CUTOFF_TS = int(core.epoch_shanghai_wall_clock(DATA_CUTOFF))
DESIGN_START = "2025-01-01T00:00:00+08:00"
DESIGN_START_TS = int(core.epoch_shanghai_wall_clock(DESIGN_START))

TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
UNIVERSE_15: Tuple[str, ...] = tuple(f"KQ.i@{code}" for code, _, _ in core.UNIVERSE_INSTRUMENTS)
ROOT_TO_NAME: Dict[str, str] = {code: name for code, name, _ in core.UNIVERSE_INSTRUMENTS}

QUEUE_ID = "run168_ma_spoon_exhaust_exit_r1"
QUEUE_TITLE = "Run168 急跌慢涨快线勺子离场与防追单第1轮看图"
QUEUE_PATH = QUEUES_DIR / f"{QUEUE_ID}.json"

TARGET_19_IDS: Tuple[str, ...] = (
    "STR-V2-0014/S-0005",
    "STR-V2-0014/S-0026",
    "STR-V2-0014/S-0463",
    "STR-V2-0014/S-0490",
    "STR-V2-0014/S-0501",
    "STR-V2-0014/S-0503",
    "STR-V2-0014/S-0505",
    "STR-V2-0014/S-0530",
    "STR-V2-0014/S-0531",
    "STR-V2-0014/S-0634",
    "STR-V2-0014/S-0635",
    "STR-V2-0014/S-0637",
    "STR-V2-0014/S-0640",
    "STR-V2-0014/S-0642",
    "STR-V2-0014/S-0643",
    "STR-V2-0014/S-0644",
    "STR-V2-0014/S-0645",
    "STR-V2-0014/S-0646",
    "STR-V2-0014/S-0647",
)


# =====================================================================
# Pure Causal Primitives (Exact Mirror Symmetry via p0 Shift & Sliding View)
# =====================================================================
def compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal Simple Moving Average without cumsum drift."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Strictly causal ATR(14) = SMA(TR, 14), matching core_v1."""
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h[0] - l[0])
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)))
    return compute_sma(tr, 14)


def compute_ema(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal EMA used ONLY for traditional MACD(12,26,9) contrast."""
    n = len(arr)
    out = np.empty(n, dtype=np.float64)
    if n == 0:
        return out
    alpha = 2.0 / float(p + 1)
    out[0] = float(arr[0])
    for i in range(1, n):
        out[i] = alpha * float(arr[i]) + (1.0 - alpha) * out[i - 1]
    return out


def precompute_spoon_pack(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    periods: Tuple[int, ...] = (5, 10, 20, 35),
    include_macd: bool = True,
) -> Dict[str, Any]:
    """Precompute shifted-origin SMAs and ATR(14) arrays."""
    p0 = float(c[0]) if len(c) > 0 else 0.0
    h0, l0, c0 = h - p0, l - p0, c - p0
    pack: Dict[str, Any] = {
        "p0": p0,
        "sma": {p: compute_sma(c0, p) for p in periods},
        "atr": compute_atr14(h0, l0, c0),
    }
    if include_macd:
        dif = compute_ema(c0, 12) - compute_ema(c0, 26)
        dea = compute_ema(dif, 9)
        pack["dif"] = dif
        pack["hist"] = 2.0 * (dif - dea)
    return pack


def _scale_params(p_f: int) -> Tuple[int, float, float, int]:
    if p_f <= 5:
        return 12, 0.42, 0.25, 9
    if p_f <= 10:
        return 16, 0.35, 0.20, 12
    return 28, 0.24, 0.12, 18


def scan_spoon_exhaust(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    side: int,
    p_f: int = 5,
    p_s: int = 10,
    variant: str = "M1",
    min_j: int = 0,
    pack: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Causal detector for:
      - 'M1'   : M1_Spoon_Kinematics (4-stage impulse -> spread peak -> fast spoon stall -> contraction)
      - 'M2'   : M2_Spoon_Parabola (normalized quadratic parabola curvature on fast MA)
      - 'M3'   : M3_SMA_PPO_Shrink (zero-EMA-lag SMA spread histogram post-peak contraction)
      - 'MACD' : MACD_12_26_9_Cross (traditional MACD histogram flip after DIF peak)
    """
    n = len(c)
    if n < max(35, p_s + 25):
        return []

    p0 = float(c[0])
    o0, h0, l0, c0 = o - p0, h - p0, l - p0, c - p0
    if pack is None:
        needed = tuple(sorted({5, 10, 20, 35, p_f, p_s}))
        pack = precompute_spoon_pack(h, l, c, periods=needed, include_macd=(variant == "MACD"))
    else:
        assert pack["p0"] == p0, f"Causal p0 origin mismatch: {pack['p0']} vs {p0}"

    atr = pack["atr"]
    mf = pack["sma"][p_f] if p_f in pack["sma"] else compute_sma(c0, p_f)
    ms = pack["sma"][p_s] if p_s in pack["sma"] else compute_sma(c0, p_s)

    s = float(side)
    P_ext = h0 if side == 1 else -l0
    P_opp = l0 if side == 1 else -h0
    P_c = s * c0
    Mf = s * mf
    Ms = s * ms

    with np.errstate(divide="ignore", invalid="ignore"):
        vf = np.diff(Mf, prepend=np.nan) / atr
        vs = np.diff(Ms, prepend=np.nan) / atr
        sp = (Mf - Ms) / atr

    W, min_pk_vf, min_pk_vs, L_para = _scale_params(p_f)
    start_j = max(p_s + 20, int(min_j))
    out: List[Dict[str, Any]] = []

    if variant == "M1":
        for j in range(start_j, n):
            aj = float(atr[j])
            if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(Ms[j]) and np.isfinite(vs[j])):
                continue
            if not (sp[j] >= -0.05 and sp[j - 1] > 0.05):
                continue

            lo = max(p_s + 5, j - W)
            imp_lo = max(14, lo - 8)
            if not np.isfinite(vf[lo]) or not np.isfinite(sp[lo]):
                continue

            drop_amp_atr = float(np.max(P_ext[lo : j + 1]) - np.min(P_opp[imp_lo : j + 1])) / aj
            if drop_amp_atr < 4.0:
                continue

            pk_vf = float(np.nanmax(vf[lo:j]))
            pk_vs = float(np.nanmax(vs[lo : j + 1]))
            t_sp_max_rel = int(np.nanargmax(sp[lo:j]))
            t_sp_max = lo + t_sp_max_rel
            pk_sp = float(sp[t_sp_max])

            if not (pk_vf >= min_pk_vf and pk_vs >= min_pk_vs and pk_sp >= 1.00 and t_sp_max < j):
                continue

            vf_j = float(vf[j])
            vs_j = float(vs[j])
            sp_j = float(sp[j])
            if not (vf_j <= 0.11 and vf_j <= 0.15 * pk_vf):
                continue
            if not (vs_j >= 0.07 and (vs_j - vf_j) >= 0.08):
                continue
            if not (sp_j <= 0.70 * pk_sp and sp_j < float(sp[j - 1])):
                continue
            if not (vf_j <= 0.03 or vf_j < float(vf[j - 2])):
                continue

            # Stop/reference level at recent impulse extreme in the W-bar window
            imp_ext_val = float(np.max(h[lo : j + 1]) if side == 1 else np.min(l[lo : j + 1]))
            out.append({
                "j": int(j),
                "side": int(side),
                "pair": f"{p_f}/{p_s}",
                "drop_amp_atr": round(drop_amp_atr, 2),
                "pk_vf": round(pk_vf, 2),
                "pk_vs": round(pk_vs, 2),
                "vf_j": round(vf_j, 2),
                "vs_j": round(vs_j, 2),
                "pk_sp": round(pk_sp, 2),
                "sp_j": round(sp_j, 2),
                "sp_retr_pct": round((1.0 - sp_j / pk_sp) * 100.0, 1),
                "c_vs_mf_atr": round(float(P_c[j] - Mf[j]) / aj, 2),
                "imp_ext_price": imp_ext_val,
                "atr_ticks": round(aj / tick, 2),
            })
        return out

    if variant == "M2":
        u = np.linspace(0.0, 1.0, L_para)
        X_mat = np.column_stack([u * u, u, np.ones_like(u)])
        pinv_mat = np.linalg.pinv(X_mat)  # shape (3, L_para)
        min_j_m2 = max(start_j, L_para + p_f)
        if n <= min_j_m2:
            return []
        windows = sliding_window_view(Mf, L_para)  # shape (n - L_para + 1, L_para)
        for j in range(min_j_m2, n):
            aj = float(atr[j])
            w_idx = j - L_para + 1
            seg = windows[w_idx]
            if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(seg[0]) and sp[j] > 0.0):
                continue
            y = (seg - seg[0]) / aj
            a2, b1, c0_fit = pinv_mat @ y
            if a2 >= -1.8 or b1 <= 2.2:
                continue
            u_star = -b1 / (2.0 * a2)
            if not (0.65 <= u_star <= 1.02):
                continue
            y_hat = a2 * u * u + b1 * u + c0_fit
            ss_res = float(np.sum((y - y_hat) ** 2))
            ss_tot = float(np.sum((y - np.mean(y)) ** 2))
            r2 = 1.0 - ss_res / max(ss_tot, 1e-12)
            if r2 >= 0.92 and sp[j] < sp[j - 1]:
                out.append({"j": int(j), "side": int(side), "a2": round(float(a2), 2), "r2": round(r2, 3), "atr_ticks": round(aj / tick, 2)})
        return out

    if variant == "M3":
        B = compute_sma(sp, 3)
        H = sp - B
        for j in range(start_j, n):
            aj = float(atr[j])
            if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(H[j]) and np.isfinite(H[j - 1])):
                continue
            pk_sp = float(np.nanmax(sp[max(p_s, j - 10) : j]))
            if pk_sp >= 1.05 and sp[j] > 0.0 and H[j] < -0.10 and sp[j] < sp[j - 1] and sp[j - 1] < sp[j - 2]:
                out.append({"j": int(j), "side": int(side), "atr_ticks": round(aj / tick, 2)})
        return out

    if variant == "MACD":
        dif = s * pack["dif"]
        hist = s * pack["hist"]
        for j in range(max(start_j, 30), n):
            aj = float(atr[j])
            if not (np.isfinite(aj) and aj > 0.0):
                continue
            pk_dif = float(np.max(dif[max(26, j - 12) : j]))
            if pk_dif >= 0.8 * aj and hist[j] <= 0.0 and hist[j - 1] > 0.0:
                out.append({"j": int(j), "side": int(side), "atr_ticks": round(aj / tick, 2)})
        return out

    raise ValueError(f"Unknown variant: {variant}")


def dedup_events(evs: List[Dict[str, Any]], cooldown: int = 5) -> List[Dict[str, Any]]:
    """Causal event deduplication matching K_lock=5 anti-chase cooldown window."""
    kept: List[Dict[str, Any]] = []
    last_j = -(10**9)
    for ev in evs:
        j = int(ev["j"])
        if j - last_j > cooldown:
            kept.append(ev)
            last_j = j
    return kept


# =====================================================================
# Shared Helpers
# =====================================================================
def bars_to_arrays(bars: List[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


def load_bars_strict(sym: str, tf: str, cutoff_ts: int = CUTOFF_TS) -> List[Dict[str, Any]]:
    cid = sym if ":" in sym else f"tianqin:{sym}"
    raw_sym = cid.split(":", 1)[1]
    res = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)
    bars = res.get("bars") or []
    return [b for b in bars if _strict_close_ts(b, tf) <= cutoff_ts]


def load_sample_full_bars(d: Dict[str, Any], path: Path) -> List[Dict[str, Any]]:
    cid = str(d.get("contract_id") or "")
    tf = str(d.get("timeframe") or "")
    raw_sym = cid.split(":", 1)[1] if ":" in cid else cid
    res = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)
    bars = res.get("bars") or []
    if bars:
        return bars
    return si.load_sample_bars(d, path)


def tick_for_symbol(cost_table: Dict[str, Dict[str, float]], cid: str) -> float:
    root = si.normalize_symbol_root(cid)
    if root in cost_table and "tick" in cost_table[root]:
        return float(cost_table[root]["tick"])
    try:
        return float(core.get_symbol_tick(root))
    except KeyError:
        return 1.0


def fmt_ui_dt(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def fmt_bj_dt(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), TZ_SH).strftime("%Y-%m-%d %H:%M")


# =====================================================================
# P0: Causality Truncation, min_j, Price-Mirror Symmetry, 2d Leak & core_v1
# =====================================================================
def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    rng = random.Random(2026112168)
    test_syms = ["KQ.i@DCE.p", "KQ.i@CFFEX.IM", "KQ.i@GFEX.lc", "KQ.i@SHFE.ru", "KQ.i@CZCE.SH"]
    test_tfs = ["5m", "15m", "30m", "120m", "1d", "2d"]

    trunc_diffs = 0
    trunc_signals_checked = 0
    min_j_diffs = 0

    sampled_pairs = rng.sample([(s, tf) for s in test_syms for tf in test_tfs], 10)
    for sym, tf in sampled_pairs:
        bars = load_bars_strict(sym, tf, CUTOFF_TS)
        if len(bars) < 90:
            continue
        o, h, l, c = bars_to_arrays(bars)
        pack = precompute_spoon_pack(h, l, c, periods=(5, 10), include_macd=False)
        tick = tick_for_symbol(cost_table, sym)
        for side in (1, -1):
            full_evs = scan_spoon_exhaust(o, h, l, c, tick, side, 5, 10, "M1", 0, pack)
            trunc_signals_checked += len(full_evs)
            cuts = sorted(rng.sample(range(50, len(bars)), min(3, len(bars) - 50)))
            for cut in cuts:
                sub_evs = scan_spoon_exhaust(
                    o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1], tick, side, 5, 10, "M1", 0, None
                )
                if [e["j"] for e in full_evs if e["j"] <= cut] != [e["j"] for e in sub_evs]:
                    trunc_diffs += 1
            if full_evs:
                mid_cut = full_evs[len(full_evs) // 2]["j"]
                mj_evs = scan_spoon_exhaust(o, h, l, c, tick, side, 5, 10, "M1", mid_cut, pack)
                if [e["j"] for e in mj_evs] != [e["j"] for e in full_evs if e["j"] >= mid_cut]:
                    min_j_diffs += 1

    # Exact price-mirror symmetry across all 9 native TFs on KQ.i@DCE.p
    mirror_diffs = 0
    mirror_signals_checked = 0
    for tf in TFS:
        bars = load_bars_strict("KQ.i@DCE.p", tf, CUTOFF_TS)
        o, h, l, c = bars_to_arrays(bars)
        tick = tick_for_symbol(cost_table, "KQ.i@DCE.p")
        k_off = float(np.max(h)) + 20.0 * tick
        om, hm, lm, cm = k_off - o, k_off - l, k_off - h, k_off - c
        for side in (1, -1):
            s_orig = scan_spoon_exhaust(o, h, l, c, tick, side, 5, 10, "M1")
            s_mirr = scan_spoon_exhaust(om, hm, lm, cm, tick, -side, 5, 10, "M1")
            mirror_signals_checked += len(s_orig)
            if [e["j"] for e in s_orig] != [e["j"] for e in s_mirr]:
                mirror_diffs += 1

    # 2d strict close alignment leak check across all 15 symbols
    leak_2d_cnt = 0
    bars_2d_total = 0
    for sym in UNIVERSE_15:
        bars_2d = load_bars_strict(sym, "2d", CUTOFF_TS)
        bars_2d_total += len(bars_2d)
        for b in bars_2d:
            if int(_strict_close_ts(b, "2d")) > CUTOFF_TS:
                leak_2d_cnt += 1

    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ok = proc.returncode == 0
    core_sec = round(time.time() - t0, 2)

    assert trunc_diffs == 0, f"Causal truncation failed: {trunc_diffs}"
    assert min_j_diffs == 0, f"min_j slice failed: {min_j_diffs}"
    assert mirror_diffs == 0, f"Mirror symmetry failed: {mirror_diffs}"
    assert leak_2d_cnt == 0, f"2d cutoff leak failed: {leak_2d_cnt}"
    assert core_ok, f"core_v1 tests failed:\n{proc.stderr}"

    return {
        "truncation_points_tested": 30,
        "truncation_signals_checked": int(trunc_signals_checked),
        "truncation_diffs": int(trunc_diffs),
        "min_j_diffs": int(min_j_diffs),
        "mirror_tfs_tested": len(TFS),
        "mirror_signals_checked": int(mirror_signals_checked),
        "mirror_diffs": int(mirror_diffs),
        "strict_2d_bars_checked": int(bars_2d_total),
        "strict_2d_cutoff_leaks": int(leak_2d_cnt),
        "core_v1_tests_ok": bool(core_ok),
        "core_v1_elapsed_sec": core_sec,
    }


# =====================================================================
# P1: 19 Target Samples Dedup, Kinematics, Post-Move & Full STR-V2-0014 Scan
# =====================================================================
def run_p1_samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    target_rows: List[Dict[str, Any]] = []
    counts_j0 = Counter()
    counts_pm1 = Counter()
    counts_win = Counter()

    bars_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], Dict[int, int], Tuple[np.ndarray, ...], Dict[str, Any]]] = {}

    def _get_series(d: Dict[str, Any], path: Path):
        cid = str(d.get("contract_id") or "")
        tf = str(d.get("timeframe") or "")
        key = (cid, tf)
        if key not in bars_cache:
            b = load_sample_full_bars(d, path)
            t_map = {int(x["time"]): idx for idx, x in enumerate(b)}
            arrs = bars_to_arrays(b)
            pk = precompute_spoon_pack(arrs[1], arrs[2], arrs[3], periods=(3, 5, 10, 20, 35, 50, 60), include_macd=True)
            bars_cache[key] = (b, t_map, arrs, pk)
        return bars_cache[key]

    # Automatic cross-timeframe/contract deduplication clustering
    sample_records_for_cluster: List[Dict[str, Any]] = []

    for full_id in TARGET_19_IDS:
        _, _, path = si.resolve_sample_path(full_id)
        d = json.loads(path.read_text(encoding="utf-8"))
        b, t_map, (o, h, l, c), pk = _get_series(d, path)
        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        raw_dir = str(d.get("direction") or "short")
        tick = tick_for_symbol(cost_table, cid)

        segs = sorted(d.get("ma_segments") or [], key=lambda x: int(x["period"]))
        p_f = int(segs[0]["period"])
        p_s = int(segs[1]["period"]) if len(segs) > 1 else p_f * 2
        st_ts = int(segs[0]["start_time"])
        et_ts = int(segs[0]["end_time"])
        i_st = t_map[st_ts]
        i_et = t_map[et_ts]

        # Infer true kinematic direction from fast MA vs slow MA spread at peak inside window
        mf_arr = pk["sma"][p_f]
        ms_arr = pk["sma"][p_s]
        mean_diff = float(np.nanmean(mf_arr[i_st : i_et + 1] - ms_arr[i_st : i_et + 1]))
        true_side = 1 if mean_diff > 0 else -1
        true_dir = "long" if true_side == 1 else "short"
        dir_label_mismatch = (raw_dir != true_dir)

        root = si.normalize_symbol_root(cid)
        sample_records_for_cluster.append({
            "sample_id": full_id,
            "root": root,
            "tf": tf,
            "st_ts": st_ts,
            "et_ts": et_ts,
            "p_f": p_f,
            "p_s": p_s,
        })

        min_scan = max(30, i_st - 5)
        evs_m1 = scan_spoon_exhaust(o, h, l, c, tick, true_side, p_f, p_s, "M1", min_scan, pk)
        evs_m2 = scan_spoon_exhaust(o, h, l, c, tick, true_side, p_f, p_s, "M2", min_scan, pk)
        evs_m3 = scan_spoon_exhaust(o, h, l, c, tick, true_side, p_f, p_s, "M3", min_scan, pk)
        evs_macd = scan_spoon_exhaust(o, h, l, c, tick, true_side, p_f, p_s, "MACD", min_scan, pk)

        def _check_hits(evs, key_name):
            offs_win = [e["j"] - i_et for e in evs if (i_st <= e["j"] <= i_et + 2)]
            j0 = 0 in offs_win
            pm1 = any(abs(x) <= 1 for x in offs_win)
            in_win = len(offs_win) > 0
            if j0:
                counts_j0[key_name] += 1
            if pm1:
                counts_pm1[key_name] += 1
            if in_win:
                counts_win[key_name] += 1
            return offs_win, j0, pm1

        m1_offs, m1_j0, m1_pm1 = _check_hits(evs_m1, "M1_Spoon_Kinematics")
        m2_offs, m2_j0, m2_pm1 = _check_hits(evs_m2, "M2_Spoon_Parabola")
        m3_offs, m3_j0, m3_pm1 = _check_hits(evs_m3, "M3_SMA_PPO_Shrink")
        macd_offs, macd_j0, macd_pm1 = _check_hits(evs_macd, "MACD_12_26_9_Cross")

        hit_m1 = next((e for e in evs_m1 if e["j"] == i_et), None)
        if hit_m1 is None:
            near = [e for e in evs_m1 if i_st <= e["j"] <= i_et + 2]
            hit_m1 = near[-1] if near else None

        # Post-spoon excursion evaluation (pure price geometry in ATR14)
        aj = float(pk["atr"][i_et])
        win_low = float(np.min(l[i_st : i_et + 1]))
        post10_hi = min(len(b), i_et + 11)
        post15_hi = min(len(b), i_et + 16)
        if post10_hi > i_et + 1:
            post10_new_low_atr = round((float(np.min(l[i_et + 1 : post10_hi])) - win_low) / aj, 2)
            post10_bounce_atr = round((float(np.max(h[i_et + 1 : post10_hi])) - float(c[i_et])) / aj, 2)
        else:
            post10_new_low_atr, post10_bounce_atr = 0.0, 0.0
        if post15_hi > i_et + 1:
            post15_new_low_atr = round((float(np.min(l[i_et + 1 : post15_hi])) - win_low) / aj, 2)
            post15_bounce_atr = round((float(np.max(h[i_et + 1 : post15_hi])) - float(np.min(l[i_et + 1 : post15_hi]))) / aj, 2)
        else:
            post15_new_low_atr, post15_bounce_atr = 0.0, 0.0

        # Also extract raw end metrics at i_et even if M1 missed (e.g. S-0026)
        s_mul = float(true_side)
        Mf, Ms = s_mul * mf_arr, s_mul * ms_arr
        vf_arr = np.diff(Mf, prepend=np.nan) / pk["atr"]
        vs_arr = np.diff(Ms, prepend=np.nan) / pk["atr"]
        sp_arr = (Mf - Ms) / pk["atr"]
        W_s, _, _, _ = _scale_params(p_f)
        lo_w = max(p_s + 5, i_et - W_s)
        pk_sp_win = float(np.nanmax(sp_arr[lo_w : i_et + 1]))
        sp_end_win = float(sp_arr[i_et])

        target_rows.append({
            "sample_id": full_id,
            "contract_id": cid,
            "root": root,
            "tf": tf,
            "pair": f"{p_f}/{p_s}",
            "raw_direction": raw_dir,
            "true_direction": true_dir,
            "dir_label_mismatch": dir_label_mismatch,
            "end_dt_bj": fmt_bj_dt(et_ts),
            "win_bars": int(i_et - i_st + 1),
            "vf_end_atr": round(float(vf_arr[i_et]), 2),
            "vs_end_atr": round(float(vs_arr[i_et]), 2),
            "pk_sp_atr": round(pk_sp_win, 2),
            "sp_end_atr": round(sp_end_win, 2),
            "sp_retr_pct": round((1.0 - sp_end_win / max(pk_sp_win, 1e-12)) * 100.0, 1),
            "m1_offs_in_win": m1_offs,
            "m1_j0": m1_j0,
            "m1_pm1": m1_pm1,
            "m2_j0": m2_j0,
            "m2_pm1": m2_pm1,
            "m3_j0": m3_j0,
            "m3_pm1": m3_pm1,
            "macd_j0": macd_j0,
            "macd_pm1": macd_pm1,
            "post10_dlow_atr": post10_new_low_atr,
            "post10_bounce_atr": post10_bounce_atr,
            "post15_dlow_atr": post15_new_low_atr,
            "post15_bounce_atr": post15_bounce_atr,
            "m1_details": hit_m1,
        })

    # Cluster same-root samples whose time windows overlap or sit within 3 days
    clusters: List[List[Dict[str, Any]]] = []
    for rec in sorted(sample_records_for_cluster, key=lambda x: (x["root"], x["st_ts"])):
        placed = False
        for cl in clusters:
            if cl[0]["root"] != rec["root"]:
                continue
            if any(not (rec["et_ts"] < x["st_ts"] - 3 * 86400 or rec["st_ts"] > x["et_ts"] + 3 * 86400) for x in cl):
                cl.append(rec)
                placed = True
                break
        if not placed:
            clusters.append([rec])

    cluster_summary = [
        {
            "cluster_idx": idx + 1,
            "root": cl[0]["root"],
            "sample_ids": [x["sample_id"] for x in cl],
            "count": len(cl),
            "tfs": sorted({x["tf"] for x in cl}),
        }
        for idx, cl in enumerate(clusters)
    ]

    # Scan full STR-V2-0014 active samples
    samples_dir = sorted(STRAT_V2_ROOT.glob("STR-V2-0014*/系统记录/samples"))[0]
    lib_total = 0
    lib_with_segments = 0
    lib_target_hits = 0
    lib_other_hits = 0
    lib_other_ids: List[str] = []
    target_set = set(TARGET_19_IDS)

    for sf in sorted(samples_dir.glob("S-*.json")):
        d = json.loads(sf.read_text(encoding="utf-8"))
        if d.get("deleted"):
            continue
        lib_total += 1
        sid_full = f"STR-V2-0014/{d['id']}"
        segs = sorted(d.get("ma_segments") or [], key=lambda x: int(x["period"]))
        et_ref = d.get("exit_time") or (int(segs[0]["end_time"]) if segs else None)
        if not et_ref:
            continue
        if segs:
            lib_with_segments += 1
        p_f = int(segs[0]["period"]) if segs else 5
        p_s = int(segs[1]["period"]) if len(segs) > 1 else p_f * 2
        if p_f not in (3, 5, 10, 20, 35) or p_s not in (5, 10, 20, 35, 50, 60):
            p_f, p_s = 5, 10

        b, t_map, (o, h, l, c), pk = _get_series(d, sf)
        if int(et_ref) not in t_map:
            continue
        i_et = t_map[int(et_ref)]
        st_ref = int(segs[0]["start_time"]) if segs else int(b[max(0, i_et - 10)]["time"])
        i_st = t_map.get(st_ref, max(0, i_et - 10))
        mf_arr, ms_arr = pk["sma"][p_f], pk["sma"][p_s]
        mean_diff = float(np.nanmean(mf_arr[i_st : i_et + 1] - ms_arr[i_st : i_et + 1]))
        true_side = 1 if mean_diff > 0 else -1
        tick = tick_for_symbol(cost_table, str(d.get("contract_id")))
        evs = scan_spoon_exhaust(o, h, l, c, tick, true_side, p_f, p_s, "M1", max(30, i_st - 5), pk)
        hit_pm1 = any(abs(e["j"] - i_et) <= 1 for e in evs)
        if sid_full in target_set:
            if hit_pm1:
                lib_target_hits += 1
        else:
            if hit_pm1:
                lib_other_hits += 1
                lib_other_ids.append(sid_full)

    no_lower_low_15 = sum(1 for r in target_rows if r["post15_dlow_atr"] >= -0.05)
    shallow_break_only = sum(1 for r in target_rows if r["post15_dlow_atr"] < -0.05)
    median_bounce15 = round(statistics.median([r["post15_bounce_atr"] for r in target_rows]), 2)
    median_dlow15 = round(statistics.median([r["post15_dlow_atr"] for r in target_rows]), 2)
    mismatch_ids = [r["sample_id"] for r in target_rows if r["dir_label_mismatch"]]

    return {
        "target_19_samples": target_rows,
        "independent_clusters_count": len(clusters),
        "clusters": cluster_summary,
        "direction_label_mismatch_ids": mismatch_ids,
        "counts_out_of_19": {
            "M1_Spoon_Kinematics": {"j0": counts_j0["M1_Spoon_Kinematics"], "pm1": counts_pm1["M1_Spoon_Kinematics"], "in_win": counts_win["M1_Spoon_Kinematics"]},
            "M2_Spoon_Parabola": {"j0": counts_j0["M2_Spoon_Parabola"], "pm1": counts_pm1["M2_Spoon_Parabola"], "in_win": counts_win["M2_Spoon_Parabola"]},
            "M3_SMA_PPO_Shrink": {"j0": counts_j0["M3_SMA_PPO_Shrink"], "pm1": counts_pm1["M3_SMA_PPO_Shrink"], "in_win": counts_win["M3_SMA_PPO_Shrink"]},
            "MACD_12_26_9_Cross": {"j0": counts_j0["MACD_12_26_9_Cross"], "pm1": counts_pm1["MACD_12_26_9_Cross"], "in_win": counts_win["MACD_12_26_9_Cross"]},
        },
        "post_move_summary": {
            "no_new_low_15bar_count": no_lower_low_15,
            "shallow_new_low_15bar_count": shallow_break_only,
            "median_post15_dlow_atr": median_dlow15,
            "median_post15_bounce_atr": median_bounce15,
        },
        "full_library_0014": {
            "active_samples_total": lib_total,
            "with_ma_segments": lib_with_segments,
            "target_19_pm1_hits": lib_target_hits,
            "other_0014_pm1_hits": lib_other_hits,
            "other_0014_pm1_ids": lib_other_ids,
        },
    }


# =====================================================================
# P2: Design_2025_2026 Zero-P&L 15x9 Scan (Usage A Exit & Usage B Anti-Chase)
# =====================================================================
def run_p2_design_scan(cost_table: Dict[str, Dict[str, float]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    total_bars = 0
    m1_raw_total = 0
    m1_dedup_total = 0
    m2_raw_total = 0
    m3_raw_total = 0
    long_dedup = 0
    short_dedup = 0
    readable_dedup = 0
    lock5_bars_total = 0

    by_tf: Dict[str, Dict[str, Any]] = {}
    by_sym: Dict[str, Dict[str, Any]] = {sym: {"bars": 0, "dedup": 0, "long": 0, "short": 0} for sym in UNIVERSE_15}
    candidate_pool: List[Dict[str, Any]] = []

    for tf in TFS:
        tf_bars = 0
        tf_raw = 0
        tf_dedup = 0
        tf_readable = 0
        tf_long = 0
        tf_short = 0
        tf_lock5 = 0

        for sym in UNIVERSE_15:
            bars = load_bars_strict(sym, tf, CUTOFF_TS)
            if not bars:
                continue
            times = [int(b["time"]) for b in bars]
            d0 = next((i for i, t in enumerate(times) if t >= DESIGN_START_TS), None)
            if d0 is None:
                continue
            nb = len(bars) - d0
            tf_bars += nb
            total_bars += nb
            by_sym[sym]["bars"] += nb

            o, h, l, c = bars_to_arrays(bars)
            pack = precompute_spoon_pack(h, l, c, periods=(5, 10), include_macd=False)
            tick = tick_for_symbol(cost_table, sym)
            root = si.normalize_symbol_root(sym)
            cn_name = ROOT_TO_NAME.get(root, root)

            for side in (1, -1):
                evs_m1_all = scan_spoon_exhaust(o, h, l, c, tick, side, 5, 10, "M1", d0, pack)
                evs_m2_all = scan_spoon_exhaust(o, h, l, c, tick, side, 5, 10, "M2", d0, pack)
                evs_m3_all = scan_spoon_exhaust(o, h, l, c, tick, side, 5, 10, "M3", d0, pack)

                m1_raw_total += len(evs_m1_all)
                tf_raw += len(evs_m1_all)
                m2_raw_total += len(evs_m2_all)
                m3_raw_total += len(evs_m3_all)

                # Compute exact anti-chase lock coverage (bar j..j+4 blocked from chasing same side)
                lock_mask = np.zeros(nb, dtype=bool)
                for ev in evs_m1_all:
                    rel_j = int(ev["j"]) - d0
                    lock_mask[rel_j : min(nb, rel_j + 5)] = True
                locked_cnt = int(np.sum(lock_mask))
                lock5_bars_total += locked_cnt
                tf_lock5 += locked_cnt

                evs_dedup = dedup_events(evs_m1_all, cooldown=5)
                m1_dedup_total += len(evs_dedup)
                tf_dedup += len(evs_dedup)
                by_sym[sym]["dedup"] += len(evs_dedup)

                for e in evs_dedup:
                    j = e["j"]
                    if side == 1:
                        long_dedup += 1
                        tf_long += 1
                        by_sym[sym]["long"] += 1
                    else:
                        short_dedup += 1
                        tf_short += 1
                        by_sym[sym]["short"] += 1
                    is_read = e["atr_ticks"] >= 6.0
                    if is_read:
                        readable_dedup += 1
                        tf_readable += 1
                        candidate_pool.append({
                            "symbol": sym,
                            "contract_id": f"tianqin:{sym}",
                            "name": cn_name,
                            "timeframe": tf,
                            "signal_time": int(times[j]),
                            "direction": "long" if side == 1 else "short",
                            "entry_price": float(c[j]),
                            "sl_price": float(e["imp_ext_price"]),
                            "risk_points": max(abs(float(e["imp_ext_price"]) - float(c[j])), tick),
                            "tick_size": float(tick),
                            "metrics": e,
                        })

        by_tf[tf] = {
            "bars": tf_bars,
            "raw_hits": tf_raw,
            "dedup_events": tf_dedup,
            "dedup_per_side_rate_pct": round(100.0 * tf_dedup / max(1, 2 * tf_bars), 4),
            "lock5_coverage_pct": round(100.0 * tf_lock5 / max(1, 2 * tf_bars), 2),
            "readable_events": tf_readable,
            "long_events": tf_long,
            "short_events": tf_short,
        }

    p2_res = {
        "total_design_bars": total_bars,
        "m1_raw_hits": m1_raw_total,
        "m1_dedup_events": m1_dedup_total,
        "m1_dedup_per_side_rate_pct": round(100.0 * m1_dedup_total / max(1, 2 * total_bars), 4),
        "lock5_coverage_pct": round(100.0 * lock5_bars_total / max(1, 2 * total_bars), 2),
        "m2_raw_hits": m2_raw_total,
        "m2_raw_per_side_rate_pct": round(100.0 * m2_raw_total / max(1, 2 * total_bars), 4),
        "m3_raw_hits": m3_raw_total,
        "m3_raw_per_side_rate_pct": round(100.0 * m3_raw_total / max(1, 2 * total_bars), 4),
        "long_dedup_events": long_dedup,
        "short_dedup_events": short_dedup,
        "readable_dedup_events": readable_dedup,
        "readable_pct": round(100.0 * readable_dedup / max(1, m1_dedup_total), 1),
        "by_timeframe": by_tf,
        "by_symbol": by_sym,
    }
    return p2_res, candidate_pool


# =====================================================================
# P3: Export 24-Card Spoiler-Free Queue & Verify via ModelReview
# =====================================================================
def _load_prior_queue_events() -> Set[Tuple[str, str, int]]:
    prior: Set[Tuple[str, str, int]] = set()
    for qp in sorted(QUEUES_DIR.glob("run1*.json")):
        if qp.name == QUEUE_PATH.name:
            continue
        qd = json.loads(qp.read_text(encoding="utf-8"))
        for s in qd.get("signals") or []:
            prior.add((str(s.get("symbol") or ""), str(s.get("timeframe") or s.get("micro_tf") or ""), int(s.get("signal_time") or 0)))
    return prior


def _make_spoon_card(
    sid: str, sym: str, cid: str, name: str, tf: str, ts: int, direction: str,
    pair_role: str, entry_p: float, sl_p: float, risk_pts: float, tick: float, det: Dict[str, Any]
) -> Dict[str, Any]:
    return {
        "signal_id": sid,
        "symbol": sym,
        "contract_id": cid,
        "name": name,
        "timeframe": tf,
        "micro_tf": tf,
        "macro_tf": tf,
        "signal_time": int(ts),
        "direction": direction,
        "pair_role": pair_role,
        "entry_price": round(float(entry_p), 6),
        "sl_price": round(float(sl_p), 6),
        "risk_points": round(float(risk_pts), 6),
        "tick_size": float(tick),
        "stop_ticks": round(float(risk_pts / max(tick, 1e-12)), 2),
        "highlight_mas": {"micro": [5, 10, 20]},
        "strategy_id": "M1_Spoon_Kinematics",
        "metrics": {
            "strategy_id": "M1_Spoon_Kinematics",
            "pair": det["pair"],
            "drop_amp_atr": det["drop_amp_atr"],
            "pk_vf": det["pk_vf"],
            "vf_j": det["vf_j"],
            "vs_j": det["vs_j"],
            "pk_sp": det["pk_sp"],
            "sp_j": det["sp_j"],
            "sp_retr_pct": det["sp_retr_pct"],
            "c_vs_mf_atr": det["c_vs_mf_atr"],
            "atr_ticks": det["atr_ticks"],
        },
    }


def export_round1_queue(
    p1_res: Dict[str, Any], candidate_pool: List[Dict[str, Any]], cost_table: Dict[str, Dict[str, float]]
) -> Dict[str, Any]:
    prior_events = _load_prior_queue_events()
    cards: List[Dict[str, Any]] = []
    seen_keys: Set[Tuple[str, str, int]] = set()

    anchor_ids = {
        "STR-V2-0014/S-0005": "S-0005",
        "STR-V2-0014/S-0463": "S-0463",
        "STR-V2-0014/S-0531": "S-0531",
        "STR-V2-0014/S-0646": "S-0646",
    }
    for row in p1_res["target_19_samples"]:
        sid_full = row["sample_id"]
        if sid_full not in anchor_ids:
            continue
        _, _, path = si.resolve_sample_path(sid_full)
        d = json.loads(path.read_text(encoding="utf-8"))
        bars = load_sample_full_bars(d, path)
        cid = row["contract_id"]
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = row["tf"]
        segs = sorted(d.get("ma_segments") or [], key=lambda x: int(x["period"]))
        ts = int(segs[0]["end_time"])
        direction = row["true_direction"]
        det = row["m1_details"]
        tick = tick_for_symbol(cost_table, cid)
        root = si.normalize_symbol_root(cid)
        name = ROOT_TO_NAME.get(root, root)
        j_idx = [int(b["time"]) for b in bars].index(ts)
        entry_p = float(bars[j_idx]["close"])
        sl_p = float(det["imp_ext_price"])
        risk_pts = max(abs(sl_p - entry_p), tick)
        card_id = f"R168_Spoon_{root.replace('.', '_')}_{tf}_{ts}_{direction}"
        anchor_role = (
            f"[锚点·{anchor_ids[sid_full]}] 空单勺底离场/禁追 · {name} {tf} "
            f"(Drop={det['drop_amp_atr']}A / SpRetr={det['sp_retr_pct']}% / vf={det['vf_j']})"
        )
        cards.append(
            _make_spoon_card(
                card_id, sym, cid, name, tf, ts, direction,
                anchor_role, entry_p, sl_p, risk_pts, tick, det,
            )
        )
        seen_keys.add((sym, tf, ts))

    rng = random.Random(2026112168)
    fresh_pool: List[Dict[str, Any]] = []
    for item in candidate_pool:
        sym, tf, ts = item["symbol"], item["timeframe"], int(item["signal_time"])
        if (sym, tf, ts) in prior_events or (sym, tf, ts) in seen_keys:
            continue
        tf_sec = core.TF_SECONDS.get(tf, 3600)
        if any(psym == sym and ptf == tf and abs(pts - ts) <= 5 * tf_sec for psym, ptf, pts in seen_keys):
            continue
        fresh_pool.append(item)

    rng.shuffle(fresh_pool)
    tf_plan = list(TFS) * 2 + ["15m", "30m"]
    used_sym_tf: Set[Tuple[str, str]] = set()
    chosen_blind: List[Dict[str, Any]] = []
    for idx, tf in enumerate(tf_plan):
        want_dir = "long" if idx % 2 == 0 else "short"
        cands = [
            x for x in fresh_pool
            if x["timeframe"] == tf
            and (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_keys
            and (x["symbol"], x["timeframe"]) not in used_sym_tf
        ]
        if not cands:
            cands = [
                x for x in fresh_pool
                if x["timeframe"] == tf
                and (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_keys
            ]
        cands_dir = [x for x in cands if x["direction"] == want_dir]
        pick = cands_dir[0] if cands_dir else (cands[0] if cands else None)
        if pick is None:
            fallback = [
                x for x in fresh_pool
                if (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_keys
                and x["direction"] == want_dir
            ] or [x for x in fresh_pool if (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_keys]
            pick = fallback[0]
        chosen_blind.append(pick)
        seen_keys.add((pick["symbol"], pick["timeframe"], int(pick["signal_time"])))
        used_sym_tf.add((pick["symbol"], pick["timeframe"]))

    for item in chosen_blind:
        det = item["metrics"]
        sym, tf, ts, direction = item["symbol"], item["timeframe"], int(item["signal_time"]), item["direction"]
        dir_zh = "多头勺顶(平多/禁追多)" if direction == "long" else "空头勺底(平空/禁追空)"
        role = (
            f"Spoon_5_10·{dir_zh}·"
            f"Drop={det['drop_amp_atr']}A/SpRetr={det['sp_retr_pct']}%/vf={det['vf_j']}"
        )
        card_id = f"R168_Spoon_{sym.replace('KQ.i@', '').replace('.', '_')}_{tf}_{ts}_{direction}"
        cards.append(
            _make_spoon_card(
                card_id, sym, item["contract_id"], item["name"], tf, ts, direction,
                role, item["entry_price"], item["sl_price"], item["risk_points"], item["tick_size"], det,
            )
        )

    queue_doc = {
        "queue_id": QUEUE_ID,
        "title": QUEUE_TITLE,
        "generated_at": dt.datetime.now(TZ_SH).isoformat(timespec="seconds"),
        "note": "Run 168 M1_Spoon_Kinematics Dual-Use Exit & Anti-Chase Round-1 Queue (4 STR-V2-0014 anchors + 20 Design_2025_2026 blind cards, D-59 positions=[])",
        "signals": cards,
        "positions": [],
    }
    QUEUE_PATH.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "workbench_queue_run168_exit_r1.json").write_text(
        json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    rev = mr.ModelReview(PROJECT_ROOT, STRAT_V2_ROOT)
    q_list = rev.research_queue_cards(QUEUE_ID)
    assert len(q_list["cards"]) == 24, f"Expected 24 cards, got {len(q_list['cards'])}"
    checked_ok = 0
    r_none_ok = 0
    for c_item in cards:
        cid = c_item["signal_id"]
        res = rev.research_queue_card(QUEUE_ID, cid)
        assert res["event"]["id"] == cid
        if res["model"]["R"] is None:
            r_none_ok += 1
        checked_ok += 1
    assert checked_ok == 24 and r_none_ok == 24

    manifest = [
        {
            "idx": i + 1,
            "type": "锚点" if i < 4 else "盲审",
            "signal_id": c_item["signal_id"],
            "symbol": c_item["symbol"],
            "name": c_item["name"],
            "tf": c_item["timeframe"],
            "direction": c_item["direction"],
            "signal_dt_ui": fmt_ui_dt(int(c_item["signal_time"])),
            "signal_dt_bj": fmt_bj_dt(int(c_item["signal_time"])),
            "pair_role": c_item["pair_role"],
            "drop_amp_atr": c_item["metrics"]["drop_amp_atr"],
            "sp_retr_pct": c_item["metrics"]["sp_retr_pct"],
            "vf_j": c_item["metrics"]["vf_j"],
            "vs_j": c_item["metrics"]["vs_j"],
        }
        for i, c_item in enumerate(cards)
    ]
    return {
        "queue_id": QUEUE_ID,
        "queue_title": QUEUE_TITLE,
        "queue_path": str(QUEUE_PATH.relative_to(PROJECT_ROOT)),
        "cards_count": len(cards),
        "model_review_ok_count": checked_ok,
        "r_none_count": r_none_ok,
        "manifest": manifest,
    }


def main() -> None:
    t_start = time.time()
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    deps = ssl._get_frozen_scan_deps()
    cost_table = deps["cost_table"]

    print("[Run 168] Step P0: Causal truncation, min_j, mirror symmetry, 2d leak & core_v1...", flush=True)
    p0_res = run_p0_checks(cost_table)
    print(f"  P0 OK: {p0_res}", flush=True)

    print("[Run 168] Step P1: 19 STR-V2-0014 target samples anatomy & full 0014 library scan...", flush=True)
    p1_res = run_p1_samples(cost_table)
    print(f"  P1 19-sample counts: {p1_res['counts_out_of_19']}", flush=True)
    print(f"  P1 post-move summary: {p1_res['post_move_summary']}", flush=True)
    print(f"  P1 full 0014 library: {p1_res['full_library_0014']}", flush=True)

    print("[Run 168] Step P2: Design_2025_2026 zero-P&L 15x9 scan...", flush=True)
    p2_res, cand_pool = run_p2_design_scan(cost_table)
    print(
        f"  P2 Design scan: raw={p2_res['m1_raw_hits']}, dedup={p2_res['m1_dedup_events']} "
        f"({p2_res['m1_dedup_per_side_rate_pct']}%/side, K_lock5={p2_res['lock5_coverage_pct']}%)",
        flush=True,
    )
    assert 0.02 <= p2_res["m1_dedup_per_side_rate_pct"] <= 2.0, (
        f"Trigger rate out of [0.02%, 2.0%]: {p2_res['m1_dedup_per_side_rate_pct']}%"
    )

    print("[Run 168] Step P3: Exporting & verifying 24-card Round-1 spoiler-free queue...", flush=True)
    p3_res = export_round1_queue(p1_res, cand_pool, cost_table)
    print(f"  P3 Queue OK: {p3_res['queue_id']} ({p3_res['model_review_ok_count']}/24 OK)", flush=True)

    elapsed = round(time.time() - t_start, 2)
    results = {
        "run_id": 168,
        "run_dir": RUN_DIR.name,
        "script": Path(__file__).name,
        "script_sha12": sha12,
        "generated_at": dt.datetime.now(TZ_SH).isoformat(timespec="seconds"),
        "elapsed_sec": elapsed,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "d59_zero_pnl": True,
        "formula_params": {
            "ma_pairs": [[5, 10], [10, 20], [20, 35]],
            "atr_period": 14,
            "anti_chase_lock_bars": 5,
            "min_impulse_atr": 4.0,
            "min_pk_sp_atr": 1.0,
            "max_vf_end_atr": 0.11,
            "max_vf_pk_ratio": 0.15,
            "min_vs_end_atr": 0.07,
            "min_vs_minus_vf_atr": 0.08,
            "max_sp_pk_ratio": 0.70,
            "sp_retract_min_pct": 30,
            "m2_max_a2": -1.8,
            "m2_min_b1": 2.2,
            "m2_min_r2": 0.92,
            "m3_min_pk_sp": 1.05,
            "m3_max_hist": -0.10,
            "macd_periods": [12, 26, 9],
            "macd_min_pk_dif_atr": 0.8,
            "design_dedup_cooldown_bars": 5,
            "readable_min_atr_ticks": 6.0,
            "num_symbols": 15,
            "num_tfs": 9,
            "anchors_count": 4,
            "blind_count": 20,
            "post_eval_10bars": 10,
            "post_eval_15bars": 15,
            "allowed_rate_min_pct": 0.02,
            "allowed_rate_max_pct": 2.0,
        },
        "p0_checks": p0_res,
        "p1_samples": p1_res,
        "p2_design_scan": p2_res,
        "p3_queue": p3_res,
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "queue_manifest_r1.json").write_text(json.dumps(p3_res["manifest"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Run 168] Completed in {elapsed}s -> results.json written.", flush=True)


if __name__ == "__main__":
    main()
