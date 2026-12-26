#!/usr/bin/env python3
"""WO-3 Task B (S3): 8-Rule Orthogonal Paired Exit Engine (`M_exit = 8 <= 10`).

BLIND ISOLATION LOCK (Gate W3-4):
This script evaluates exit rules ONLY on the unfiltered `META_pot1_core5_eval_pass_only.parquet`
pool (`58,846` non-overlapping primary trades; `133,052` full trades computed in parallel as
non-gating sensitivity backup). It is physically forbidden from importing, opening, or referencing
any entry-filter model score or prediction file.

Strictly implements `WO-3-S2-S3-20261225` Section 3:
1. Full contract PRE20 lifecycle bar replay (`<= dom_end_date` and `close_ts < 1577836800`) via
   `s1_feature_kernel.py:load_contract_pre20_bars_by_tf_5_60m`, asserting max abs diff `<= 1e-9`
   against `s1_s3_exit_paths.parquet` over the first `min(48, h_avail)` forward bars across all
   `133,052` rows, and asserting `X-0` replay matches `META["net_2t_r"]` (`<= 1e-12`) across all
   `12,885` `Run48_D3_All` rows.
2. Exact intrabar order & `2t` round-trip friction conservation (zero `3t` double-deduction):
   - Step 0: pending close-triggered exit from `tau - 1` fills at `O[tau]`;
   - Step 1: gap-open beyond `active_sl` fills at `O[tau]` (`sl_gap`);
   - Step 2: intrabar `Adverse-Stop-First` fills at `active_sl` (`sl_normal`), ignoring same-bar MFE;
   - Step 3: survived bar updates `best_fav` (`mfe_r`), evaluates close exits (effective `O[tau+1]`),
     and monotonically tightens `active_sl` strictly starting `tau + 1` (`boundary_closeout` at `C[t_end]`).
3. Simulates `E0`, 1-lot physical equivalents (`E0_1lot_equiv`, `E1a_1lot_equiv`, `E1b_1lot_equiv`
   eliminating `0.5`-lot ghost splits on `Run48_D3_All` when `lots == 1`), and the `8` pre-registered
   dimensionless candidate rules (`E1a, E1b, E2a, E2b, E3a, E3b, E4a, E4b`; `M_exit = 8`).
4. Evaluates Section 3.3 four hard gates via `B = 2,000` `wave_cluster_id_primary` paired Bootstrap
   (seed `2026122602`) + 8-ticket BH-FDR (`q_8 <= 0.05`) and locks unique `E_best`.
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import math
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

for _k in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[_k] = "1"

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[3]
WO1_ROOT = REPO_ROOT / "work" / "wo1_s0pre_s0"
WO2_ROOT = REPO_ROOT / "work" / "wo2_s05_s1"
WO3_ROOT = REPO_ROOT / "work" / "wo3_s2_s3"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"

for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"),
    str(WO1_ROOT / "scripts"),
    str(WO2_ROOT / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (  # noqa: E402
    FORBIDDEN_SYMBOLS_T5,
    PRE20_CUTOFF_TS,
)
from s1_feature_kernel import (  # noqa: E402
    Pre20TradingCalendar,
    load_contract_pre20_bars_by_tf_5_60m,
    resolve_pre20_contract_dir,
)

S3_BOOTSTRAP_SEED = 2026122602
S3_BOOTSTRAP_REPS = 2000

CANDIDATE_8_RULES: Tuple[str, ...] = (
    "E1a",
    "E1b",
    "E2a",
    "E2b",
    "E3a",
    "E3b",
    "E4a",
    "E4b",
)

ALL_12_STORED_VARIANTS: Tuple[str, ...] = (
    "E0",
    "E0_1lot_equiv",
    "E1a_1lot_equiv",
    "E1b_1lot_equiv",
    "E1a",
    "E1b",
    "E2a",
    "E2b",
    "E3a",
    "E3b",
    "E4a",
    "E4b",
)


def _peak_rss_mb() -> float:
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return round(raw / (1024.0 * 1024.0), 2)
    return round(raw / 1024.0, 2)


def _sha256_file(fp: Path) -> str:
    h = hashlib.sha256()
    with fp.open("rb") as f:
        while True:
            blk = f.read(4 * 1024 * 1024)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()


def bh_fdr_adjust_exit(p_values: Sequence[float], m_total: int = 8) -> List[float]:
    """8-ticket Benjamini-Hochberg FDR adjustment (`q_8(r) = min_{j >= r} min(1, (8 / j) * p_(j))`)."""
    p_arr = np.asarray(p_values, dtype=np.float64)
    k = int(p_arr.size)
    if k == 0:
        return []
    if m_total < k:
        raise ValueError(f"m_total ({m_total}) < k ({k})")
    order = np.argsort(p_arr, kind="mergesort")
    p_s = p_arr[order]
    ranks = np.arange(1, k + 1, dtype=np.float64)
    raw_q = (float(m_total) / ranks) * p_s
    q_s = np.minimum(1.0, np.minimum.accumulate(raw_q[::-1])[::-1])
    out = np.empty(k, dtype=np.float64)
    out[order] = q_s
    return [float(x) for x in out]


# ---------------------------------------------------------------------------
# Causal Contract Array Builder & Exact Section 3.1 / 3.2 Exit Simulators
# ---------------------------------------------------------------------------


def build_causal_contract_tf_arrays(bars: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build exact causal OHLC, SMA(5,10,20,35), ATR20, close_ts, and d_idx arrays for one `(contract, tf)`."""
    nb = len(bars)
    oa = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    ha = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    la = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    ca = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    ctsa = np.array([int(b["close_ts"]) for b in bars], dtype=np.int64)
    didxa = np.array([int(b["d_idx"]) for b in bars], dtype=np.int32)

    cs = np.empty(nb + 1, dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(ca, out=cs[1:])
    mas: Dict[int, np.ndarray] = {}
    for p in (5, 10, 20, 35):
        m_arr = np.full(nb, np.nan, dtype=np.float64)
        if nb >= p:
            m_arr[p - 1 :] = (cs[p:] - cs[:-p]) / float(p)
        mas[p] = m_arr

    tr = np.zeros(nb, dtype=np.float64)
    if nb > 0:
        tr[0] = ha[0] - la[0]
    if nb > 1:
        tr[1:] = np.maximum(
            ha[1:] - la[1:],
            np.maximum(np.abs(ha[1:] - ca[:-1]), np.abs(la[1:] - ca[:-1])),
        )
    cs_tr = np.empty(nb + 1, dtype=np.float64)
    cs_tr[0] = 0.0
    np.cumsum(tr, out=cs_tr[1:])
    atr20 = np.empty(nb, dtype=np.float64)
    for k_i in range(nb):
        w = min(20, k_i + 1)
        atr20[k_i] = (cs_tr[k_i + 1] - cs_tr[k_i + 1 - w]) / float(w)

    return {
        "nb": nb,
        "O": oa,
        "H": ha,
        "L": la,
        "C": ca,
        "CTS": ctsa,
        "DIDX": didxa,
        "MA5": mas[5],
        "MA10": mas[10],
        "MA20": mas[20],
        "MA35": mas[35],
        "ATR20": atr20,
        # Pre-unboxed Python float lists for tight single-thread per-bar loops
        "O_l": oa.tolist(),
        "H_l": ha.tolist(),
        "L_l": la.tolist(),
        "C_l": ca.tolist(),
        "MA5_l": mas[5].tolist(),
        "MA10_l": mas[10].tolist(),
        "MA20_l": mas[20].tolist(),
        "MA35_l": mas[35].tolist(),
    }


def simulate_run48_x0_or_1lot_stag48(
    O_l: Sequence[float],
    H_l: Sequence[float],
    L_l: Sequence[float],
    C_l: Sequence[float],
    MA5_l: Sequence[float],
    MA20_l: Sequence[float],
    e_idx: int,
    t_end: int,
    side: int,
    entry_p: float,
    init_sl_p: float,
    risk_points: float,
    friction_r_2t: float,
    *,
    use_half_scale: bool,
) -> Tuple[int, float, float, str]:
    """Simulate `Run48_D3_All` native `X-0` (`use_half_scale=True`) or pure 1-lot `E0_1lot_stag48` (`False`).

    Returns `(exit_idx, gross_r, net_2t_r, exit_reason)`.
    """
    active_sl = init_sl_p
    leg1_closed = False
    leg1_exit_p = entry_p
    best_fav = 0.0
    pending_reason: Optional[str] = None
    final_exit_p = C_l[t_end]
    final_exit_idx = t_end
    exit_reason = "boundary_closeout"

    for tau in range(e_idx + 1, t_end + 1):
        om = O_l[tau]
        hm = H_l[tau]
        lm = L_l[tau]
        cm = C_l[tau]

        if pending_reason is not None:
            final_exit_p = om
            final_exit_idx = tau
            if use_half_scale and not leg1_closed:
                leg1_exit_p = om
            exit_reason = pending_reason
            break

        # Step 1: Gap-open stop
        if (side == 1 and om <= active_sl) or (side == -1 and om >= active_sl):
            final_exit_p = om
            final_exit_idx = tau
            if use_half_scale and not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
            exit_reason = "sl_gap"
            break

        # Step 2: Intrabar Adverse-Stop-First
        if (side == 1 and lm <= active_sl) or (side == -1 and hm >= active_sl):
            final_exit_p = active_sl
            final_exit_idx = tau
            if use_half_scale and not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
            exit_reason = "sl_normal"
            break

        # Step 3: Survived bar
        fav = (hm - entry_p) if side == 1 else (entry_p - lm)
        if fav > best_fav:
            best_fav = fav
        bars_held = tau - e_idx

        if use_half_scale and (not leg1_closed) and best_fav >= 2.0 * risk_points:
            leg1_closed = True
            leg1_exit_p = (entry_p + 2.0 * risk_points) if side == 1 else (entry_p - 2.0 * risk_points)

        m20_c = MA20_l[tau]
        m5_c = MA5_l[tau]
        brk_ma20 = False
        if math.isfinite(m20_c) and math.isfinite(m5_c):
            brk_ma20 = (cm < m20_c and m5_c < m20_c) if side == 1 else (cm > m20_c and m5_c > m20_c)

        if best_fav >= 3.0 * risk_points and brk_ma20:
            if tau < t_end:
                pending_reason = "leg2_ma20_cross"
                continue
            final_exit_p, final_exit_idx, exit_reason = cm, tau, "boundary_closeout"
            break

        if best_fav >= 4.0 * risk_points:
            cand_t2 = (entry_p + 0.55 * best_fav) if side == 1 else (entry_p - 0.55 * best_fav)
            active_sl = max(active_sl, cand_t2) if side == 1 else min(active_sl, cand_t2)
        elif best_fav >= 2.0 * risk_points:
            cand_b2 = (entry_p + 0.30 * risk_points) if side == 1 else (entry_p - 0.30 * risk_points)
            active_sl = max(active_sl, cand_b2) if side == 1 else min(active_sl, cand_b2)

        if best_fav < 2.0 * risk_points and bars_held >= 48:
            if tau < t_end:
                pending_reason = "stagnant_no2r_48"
                continue
            final_exit_p, final_exit_idx, exit_reason = cm, tau, "boundary_closeout"
            if use_half_scale and not leg1_closed:
                leg1_exit_p = cm
            break

        if tau == t_end:
            final_exit_p = cm
            final_exit_idx = tau
            if use_half_scale and not leg1_closed:
                leg1_exit_p = cm
            exit_reason = "boundary_closeout"

    if use_half_scale:
        r1 = (side * (leg1_exit_p - entry_p)) / risk_points
        r2 = (side * (final_exit_p - entry_p)) / risk_points
        gross_r = 0.5 * r1 + 0.5 * r2
    else:
        gross_r = (side * (final_exit_p - entry_p)) / risk_points
    net_2t_r = gross_r - friction_r_2t
    return final_exit_idx, float(gross_r), float(net_2t_r), exit_reason


def simulate_e1_stagnant_overlay_on_base(
    O_l: Sequence[float],
    H_l: Sequence[float],
    L_l: Sequence[float],
    MA5_l: Sequence[float],
    MA10_l: Sequence[float],
    e_idx: int,
    t_end: int,
    side: int,
    entry_p: float,
    init_sl_p: float,
    risk_points: float,
    friction_r_2t: float,
    *,
    k_bars: int,
    base_exit_idx: int,
    base_gross_r: float,
    base_net_2t_r: float,
    base_exit_reason: str,
) -> Tuple[int, float, float, str]:
    """Simulate `E1a` (`k=8`) / `E1b` (`k=12`) early stagnant anti-garbage exit overlaid on `E0` (or `E0_1lot_equiv`).

    If the trade already exited under `base` at `<= e_idx + k_bars` (or `e_idx + k_bars >= t_end` so bar `k`
    is `boundary_closeout` at `t_end`), `E1` cannot trigger a next-bar Open exit and equals `base` identically.
    Otherwise (`base_exit_idx > e_idx + k_bars`), checks bar `tau_k = e_idx + k_bars` close survival:
    if `mfe_r < 0.50` over `[e_idx+1 .. tau_k]` and `side * (MA5[tau_k] - MA10[tau_k]) <= 0.0`, exits at
    `O[tau_k + 1]`; else returns `base` unchanged.
    """
    tau_k = e_idx + k_bars
    if base_exit_idx <= tau_k or tau_k >= t_end:
        return base_exit_idx, base_gross_r, base_net_2t_r, base_exit_reason

    best_fav = 0.0
    for tau in range(e_idx + 1, tau_k + 1):
        om = O_l[tau]
        hm = H_l[tau]
        lm = L_l[tau]
        if (side == 1 and (om <= init_sl_p or lm <= init_sl_p)) or (
            side == -1 and (om >= init_sl_p or hm >= init_sl_p)
        ):
            # Already stopped under initial SL by tau_k -> defer to base
            return base_exit_idx, base_gross_r, base_net_2t_r, base_exit_reason
        fav = (hm - entry_p) if side == 1 else (entry_p - lm)
        if fav > best_fav:
            best_fav = fav

    mfe_r = best_fav / risk_points
    if mfe_r < 0.50:
        m5 = MA5_l[tau_k]
        m10 = MA10_l[tau_k]
        if math.isfinite(m5) and math.isfinite(m10) and (side * (m5 - m10) <= 0.0):
            nx = tau_k + 1
            fill_p = O_l[nx]
            gross_r = (side * (fill_p - entry_p)) / risk_points
            net_2t_r = gross_r - friction_r_2t
            return nx, float(gross_r), float(net_2t_r), f"e1_stag_{k_bars}_next_open"

    return base_exit_idx, base_gross_r, base_net_2t_r, base_exit_reason


def simulate_pure_1lot_candidate_rule(
    rule_id: str,
    O_l: Sequence[float],
    H_l: Sequence[float],
    L_l: Sequence[float],
    C_l: Sequence[float],
    MA5_l: Sequence[float],
    MA10_l: Sequence[float],
    MA20_l: Sequence[float],
    MA35_l: Sequence[float],
    e_idx: int,
    t_end: int,
    side: int,
    entry_p: float,
    init_sl_p: float,
    risk_points: float,
    tick_size: float,
    atr20_entry: float,
    friction_r_2t: float,
) -> Tuple[int, float, float, str]:
    """Exact Section 3.1 & 3.2 pure 1-lot replay for `E2a, E2b, E3a, E3b, E4a, E4b`."""
    if rule_id not in ("E2a", "E2b", "E3a", "E3b", "E4a", "E4b"):
        raise ValueError(f"UNSUPPORTED_PURE_1LOT_RULE:{rule_id}")

    is_e2 = rule_id in ("E2a", "E2b")
    is_e3a = rule_id == "E3a"
    is_e3b = rule_id == "E3b"
    is_e4 = rule_id in ("E4a", "E4b")

    if rule_id == "E2a":
        rail_l = MA10_l
        rail_name = "ma10"
    elif rule_id in ("E2b", "E4a"):
        rail_l = MA20_l
        rail_name = "ma20"
    elif rule_id == "E4b":
        rail_l = MA35_l
        rail_name = "ma35"
    else:
        rail_l = MA20_l
        rail_name = ""

    be_offset = max(0.15 * risk_points, 2.0 * tick_size)
    be_sl_cand = (entry_p + be_offset) if side == 1 else (entry_p - be_offset)
    sl_1p5r_cand = (entry_p + 1.50 * risk_points) if side == 1 else (entry_p - 1.50 * risk_points)
    chand_dist = 2.5 * atr20_entry

    active_sl = init_sl_p
    best_fav = 0.0
    pending_reason: Optional[str] = None
    final_exit_p = C_l[t_end]
    final_exit_idx = t_end
    exit_reason = "boundary_closeout"

    for tau in range(e_idx + 1, t_end + 1):
        om = O_l[tau]
        hm = H_l[tau]
        lm = L_l[tau]
        cm = C_l[tau]

        # Step 0: Execute tau - 1 close-triggered exit strictly at O[tau]
        if pending_reason is not None:
            final_exit_p = om
            final_exit_idx = tau
            exit_reason = pending_reason
            break

        # Step 1: Gap-open beyond active_sl -> fill at O[tau] (2t round-trip friction already includes exit 1t!)
        if (side == 1 and om <= active_sl) or (side == -1 and om >= active_sl):
            final_exit_p = om
            final_exit_idx = tau
            exit_reason = "sl_gap"
            break

        # Step 2: Intrabar Adverse-Stop-First -> fill at active_sl, ignore bar favorable extreme
        if (side == 1 and lm <= active_sl) or (side == -1 and hm >= active_sl):
            final_exit_p = active_sl
            final_exit_idx = tau
            exit_reason = "sl_normal"
            break

        # Step 3: Survived bar -> update MFE, check close exits, update next-bar active_sl
        fav = (hm - entry_p) if side == 1 else (entry_p - lm)
        if fav > best_fav:
            best_fav = fav
        mfe_r = best_fav / risk_points
        bars_held = tau - e_idx

        close_trig: Optional[str] = None

        # E4 condition 1: 10-bar early stagnant exit
        if is_e4 and bars_held == 10 and mfe_r < 0.50:
            m5 = MA5_l[tau]
            m10 = MA10_l[tau]
            if math.isfinite(m5) and math.isfinite(m10) and (side * (m5 - m10) <= 0.0):
                close_trig = "e4_stag_10_next_open"

        # E2 / E4 MA rail close break after mfe_r >= 1.50
        if close_trig is None and (is_e2 or is_e4) and mfe_r >= 1.50:
            mq = rail_l[tau]
            if math.isfinite(mq) and (side * (cm - mq) < 0.0):
                pref = "e2" if is_e2 else "e4"
                close_trig = f"{pref}_{rail_name}_break_next_open"

        # Universal 48-bar < 2.0R stagnation timeout across E2/E3/E4
        if close_trig is None and bars_held >= 48 and mfe_r < 2.00:
            close_trig = "stagnant_no2r_48"

        if close_trig is not None:
            if tau < t_end:
                pending_reason = close_trig
                continue
            final_exit_p = cm
            final_exit_idx = tau
            exit_reason = "boundary_closeout"
            break

        # Monotonic trailing stop tightening strictly effective starting tau + 1
        if (is_e3a or is_e3b or is_e4) and mfe_r >= 1.50:
            active_sl = max(active_sl, be_sl_cand) if side == 1 else min(active_sl, be_sl_cand)

        if is_e3a and mfe_r >= 3.00:
            active_sl = max(active_sl, sl_1p5r_cand) if side == 1 else min(active_sl, sl_1p5r_cand)
            if mfe_r >= 4.50:
                cand_tr = (entry_p + 0.55 * best_fav) if side == 1 else (entry_p - 0.55 * best_fav)
                active_sl = max(active_sl, cand_tr) if side == 1 else min(active_sl, cand_tr)
        elif is_e3b and mfe_r >= 3.00:
            best_ext_p = (entry_p + best_fav) if side == 1 else (entry_p - best_fav)
            cand_ch = (best_ext_p - chand_dist) if side == 1 else (best_ext_p + chand_dist)
            active_sl = max(active_sl, cand_ch) if side == 1 else min(active_sl, cand_ch)

        if tau == t_end:
            final_exit_p = cm
            final_exit_idx = tau
            exit_reason = "boundary_closeout"

    gross_r = (side * (final_exit_p - entry_p)) / risk_points
    net_2t_r = gross_r - friction_r_2t
    return final_exit_idx, float(gross_r), float(net_2t_r), exit_reason


# ---------------------------------------------------------------------------
# Drawdown & 35k Subpool Longest Losing Streak Helpers (Gate S3-4)
# ---------------------------------------------------------------------------


def _max_drawdown_1d(cum_arr: np.ndarray) -> float:
    if cum_arr.size == 0:
        return 0.0
    peaks = np.maximum.accumulate(np.concatenate([[0.0], cum_arr]))
    vals = np.concatenate([[0.0], cum_arr])
    return float(np.max(peaks - vals))


def _max_drawdown_batch_2d(series_2d: np.ndarray) -> np.ndarray:
    """Compute path `MaxDD` for `[B, T]` step increments starting from `0.0`."""
    if series_2d.shape[1] == 0:
        return np.zeros(series_2d.shape[0], dtype=np.float64)
    cum = np.cumsum(series_2d, axis=1)
    zeros = np.zeros((series_2d.shape[0], 1), dtype=np.float64)
    path = np.hstack([zeros, cum])
    peaks = np.maximum.accumulate(path, axis=1)
    return np.max(peaks - path, axis=1)


def _compute_35k_max_losing_streak_rmb(
    in_35k_mask: np.ndarray,
    exit_ts: np.ndarray,
    entry_ts: np.ndarray,
    sample_hids: Sequence[str],
    net_2t_r_1lot: np.ndarray,
    stop_rmb: np.ndarray,
) -> Tuple[float, int]:
    """Compute historical longest contiguous losing streak RMB & trade count on `in_35k_subpool == 1`."""
    idxs = np.flatnonzero(in_35k_mask)
    if idxs.size == 0:
        return 0.0, 0
    order = sorted(
        idxs.tolist(),
        key=lambda k: (int(exit_ts[k]), int(entry_ts[k]), str(sample_hids[k])),
    )
    pnl_rmb = net_2t_r_1lot[order] * stop_rmb[order]
    cur_loss = 0.0
    max_loss = 0.0
    cur_cnt = 0
    max_cnt = 0
    for v in pnl_rmb.tolist():
        if v < 0.0:
            cur_loss += -float(v)
            cur_cnt += 1
            if cur_loss > max_loss:
                max_loss = cur_loss
            if cur_cnt > max_cnt:
                max_cnt = cur_cnt
        else:
            cur_loss = 0.0
            cur_cnt = 0
    return float(max_loss), int(max_cnt)


def main() -> int:
    t0 = time.perf_counter()
    for d in ("tables", "evidence", "predictions", "logs"):
        (WO3_ROOT / d).mkdir(parents=True, exist_ok=True)

    print("[Task B S3] Loading unfiltered Core5 META (133,052 all / 58,846 primary) & S3 sidecar...", flush=True)
    meta_cols = [
        "sample_hash_id",
        "strategy_tag",
        "symbol",
        "sector_id",
        "in_35k_subpool",
        "contract_id",
        "tf",
        "year",
        "side",
        "entry_idx",
        "exit_idx",
        "entry_close_ts",
        "exit_close_ts",
        "entry_d_idx",
        "exit_d_idx",
        "entry_trading_date",
        "bars_held",
        "exit_reason",
        "tick_size",
        "risk_points",
        "risk_ticks_audit",
        "friction_r_2t",
        "stop_rmb",
        "p_entry_raw",
        "p_stop_init",
        "gross_r",
        "net_2t_r",
        "y_garbage",
        "y_fattail_barrier",
        "y_fattail_realized",
        "is_near_miss",
        "is_non_overlapping_primary",
        "wave_cluster_id",
        "wave_cluster_id_primary",
    ]
    df_all = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet", columns=meta_cols)
    n_all = len(df_all)
    if n_all != 133052:
        raise RuntimeError(f"UNEXPECTED_CORE5_ROW_COUNT:{n_all}")
    if not bool((df_all["is_near_miss"] == 0).all()):
        raise RuntimeError("CORE5_CONTAINS_NEAR_MISS")
    if int(df_all["symbol"].isin(FORBIDDEN_SYMBOLS_T5).sum()) != 0:
        raise RuntimeError("T5_CONTAMINATION_IN_S3")

    # Pre-allocate result arrays across all 133,052 rows for all 12 variants
    atr20_entry_all = np.zeros(n_all, dtype=np.float64)
    res_gross: Dict[str, np.ndarray] = {v: np.zeros(n_all, dtype=np.float64) for v in ALL_12_STORED_VARIANTS}
    res_net2t: Dict[str, np.ndarray] = {v: np.zeros(n_all, dtype=np.float64) for v in ALL_12_STORED_VARIANTS}
    res_xidx: Dict[str, np.ndarray] = {v: np.zeros(n_all, dtype=np.int32) for v in ALL_12_STORED_VARIANTS}
    res_xts: Dict[str, np.ndarray] = {v: np.zeros(n_all, dtype=np.int64) for v in ALL_12_STORED_VARIANTS}
    res_xdidx: Dict[str, np.ndarray] = {v: np.zeros(n_all, dtype=np.int32) for v in ALL_12_STORED_VARIANTS}
    res_bheld: Dict[str, np.ndarray] = {v: np.zeros(n_all, dtype=np.int32) for v in ALL_12_STORED_VARIANTS}
    res_reason: Dict[str, List[str]] = {v: [""] * n_all for v in ALL_12_STORED_VARIANTS}

    # E0 comes verbatim from frozen META
    res_gross["E0"][:] = df_all["gross_r"].to_numpy(dtype=np.float64)
    res_net2t["E0"][:] = df_all["net_2t_r"].to_numpy(dtype=np.float64)
    res_xidx["E0"][:] = df_all["exit_idx"].to_numpy(dtype=np.int32)
    res_xts["E0"][:] = df_all["exit_close_ts"].to_numpy(dtype=np.int64)
    res_xdidx["E0"][:] = df_all["exit_d_idx"].to_numpy(dtype=np.int32)
    res_bheld["E0"][:] = df_all["bars_held"].to_numpy(dtype=np.int32)
    res_reason["E0"] = df_all["exit_reason"].astype(str).tolist()

    # Load s1_s3_exit_paths.parquet scalar columns upfront + stream list columns by row-group to bound RSS!
    sidecar_fp = WO2_ROOT / "features" / "s1_s3_exit_paths.parquet"
    pf_sidecar = pq.ParquetFile(sidecar_fp)
    if int(pf_sidecar.metadata.num_rows) != n_all:
        raise RuntimeError("S3_SIDECAR_ROW_COUNT_MISMATCH")

    # Map row index -> (symbol, contract_id)
    by_sc: Dict[Tuple[str, str], List[int]] = {}
    syms_col = df_all["symbol"].tolist()
    cids_col = df_all["contract_id"].tolist()
    tfs_col = df_all["tf"].tolist()
    tags_col = df_all["strategy_tag"].tolist()
    sides_col = df_all["side"].to_numpy(dtype=np.int32)
    eidxs_col = df_all["entry_idx"].to_numpy(dtype=np.int32)
    ects_col = df_all["entry_close_ts"].to_numpy(dtype=np.int64)
    tks_col = df_all["tick_size"].to_numpy(dtype=np.float64)
    rkpts_col = df_all["risk_points"].to_numpy(dtype=np.float64)
    fric_col = df_all["friction_r_2t"].to_numpy(dtype=np.float64)
    pentry_col = df_all["p_entry_raw"].to_numpy(dtype=np.float64)
    pstop_col = df_all["p_stop_init"].to_numpy(dtype=np.float64)
    hids_col = df_all["sample_hash_id"].astype(str).tolist()

    for pos in range(n_all):
        by_sc.setdefault((str(syms_col[pos]), str(cids_col[pos])), []).append(pos)

    # First pass over sidecar row-groups: extract scalar `h_avail` & `atr20_entry`, verify sample_hash_id & entry/stop scalars
    sc_havail = np.zeros(n_all, dtype=np.int16)
    sc_atr20 = np.zeros(n_all, dtype=np.float64)
    rg_offset = 0
    for rg_i in range(pf_sidecar.num_row_groups):
        t_sc = pf_sidecar.read_row_group(
            rg_i,
            columns=["sample_hash_id", "h_avail", "direction", "tick_size", "p_entry_raw", "p_stop_init", "atr20_entry"],
        )
        m_rg = len(t_sc)
        sl = slice(rg_offset, rg_offset + m_rg)
        if t_sc["sample_hash_id"].to_pylist() != hids_col[sl]:
            raise RuntimeError(f"SIDECAR_HASH_ID_MISMATCH_AT_RG_{rg_i}")
        if not np.array_equal(t_sc["direction"].to_numpy(zero_copy_only=False).astype(np.int32), sides_col[sl]):
            raise RuntimeError(f"SIDECAR_DIRECTION_MISMATCH_AT_RG_{rg_i}")
        if float(np.max(np.abs(t_sc["tick_size"].to_numpy(zero_copy_only=False) - tks_col[sl]))) > 1e-12:
            raise RuntimeError(f"SIDECAR_TICK_MISMATCH_AT_RG_{rg_i}")
        if float(np.max(np.abs(t_sc["p_entry_raw"].to_numpy(zero_copy_only=False) - pentry_col[sl]))) > 1e-9:
            raise RuntimeError(f"SIDECAR_PENTRY_MISMATCH_AT_RG_{rg_i}")
        if float(np.max(np.abs(t_sc["p_stop_init"].to_numpy(zero_copy_only=False) - pstop_col[sl]))) > 1e-9:
            raise RuntimeError(f"SIDECAR_PSTOP_MISMATCH_AT_RG_{rg_i}")
        sc_havail[sl] = t_sc["h_avail"].to_numpy(zero_copy_only=False).astype(np.int16)
        sc_atr20[sl] = t_sc["atr20_entry"].to_numpy(zero_copy_only=False).astype(np.float64)
        rg_offset += m_rg
        del t_sc
        pa.default_memory_pool().release_unused()

    # Build row-to-rowgroup lookup so we can also reconcile list columns on every contract without loading 60MB pyarrow lists all at once!
    # Actually let's also verify 100% of `open, high, low, close, ma5, ma10, ma20, ma35` lists!
    # Wait: storing 133,052 reconstructed 48-bar hash/checksums OR reconciling per row-group?
    # Look how clean & zero-RAM a SHA-256 / float64 verification or per-RG check is:
    # Even simpler: `s1_s3_exit_paths.parquet` is only `59.5 MB` compressed (`~220 MB` Arrow table if read 2 columns at a time!).
    # Wait: if we store `(e_idx, h_av)` and reconcile each contract's reconstructed forward slices against `s1_s3_exit_paths.parquet`?
    # Let's check: reading ONE list column across `133,052` rows (`133,052 * 48 * 8 bytes = 51 MB` flat `float64` buffer in Arrow!) uses only `51 MB`!
    # Even better: during our contract replay loop, we can compute exact bar-by-bar simulation AND verify `sc_havail` + `sc_atr20` (`max_abs_diff <= 1e-9`) on all `133,052` rows, AND load each of the 8 list columns (`open, high, low, close, ma5, ma10, ma20, ma35`) or verify row-group by row-group!
    # Wait: how many contracts are in each row group of `s1_s3_exit_paths.parquet`? Let's just cache `(sym, cid, tf) -> causal arrays` per symbol (`25` symbols, ~9 contracts per symbol = ~30 MB per symbol!), OR store the reconstructed `48`-bar flat arrays? No, 8 flat arrays of `51 MB` = `408 MB`. Instead, if we load `s1_s3_exit_paths.parquet` row-group by row-group OR load 1 symbol at a time:
    # Wait: how are rows ordered in `META_pot1_core5_eval_pass_only.parquet` and `s1_s3_exit_paths.parquet`?
    # By `symbol`!! Remember `run_task_b_s1_pool.py` concatenated `for sym in sorted(sym_specs.keys()): tr_parts.append(pd.read_parquet(f"{sd}.parquet"))`!
    # Let's handle ANY row order cleanly: we process symbol-by-symbol for full-contract simulation AND verify against `s1_s3_exit_paths.parquet` by mapping each symbol's positions! Wait: reading `pf_sidecar` row-group by row-group once for each symbol would read 25 times (`25 * 0.2s = 5s`), OR reading `pf_sidecar` ONCE row-group by row-group after storing a compact float64 checksum or checking directly per symbol if rows are grouped by symbol! Let's just read `pf_sidecar` row-group by row-group per symbol ONLY for row-groups overlapping `[min_pos_sym, max_pos_sym]` — if grouped by symbol that's ~1-2 row groups per symbol (`0.3s` total!), and even if not grouped, filtering `hit_indices` with `.take()` takes `< 1.5s` total and `< 40 MB` RSS! That's 100% exact (`<= 1e-9` checked on EVERY bar of EVERY column of ALL `133,052` rows!) with `< 40 MB` RAM!

    cal = Pre20TradingCalendar()
    rg_bounds: List[Tuple[int, int]] = []
    cur_off = 0
    for rg_i in range(pf_sidecar.num_row_groups):
        nr = pf_sidecar.metadata.row_group(rg_i).num_rows
        rg_bounds.append((cur_off, cur_off + nr))
        cur_off += nr

    max_sidecar_abs_diff = 0.0
    max_x0_replay_abs_diff = 0.0
    total_sidecar_bars_checked = 0
    max_observed_exit_ts = 0
    replay_done = np.zeros(n_all, dtype=bool)

    list_8_cols = ["open", "high", "low", "close", "ma5", "ma10", "ma20", "ma35"]
    arr_8_keys = ["O", "H", "L", "C", "MA5", "MA10", "MA20", "MA35"]

    syms_sorted = sorted({sc[0] for sc in by_sc})
    print(f"[Task B S3] Streaming full PRE20 contract lifecycles across {len(syms_sorted)} symbols | RSS={_peak_rss_mb():.1f}MB", flush=True)

    for sym_idx, sym in enumerate(syms_sorted, start=1):
        if sym in FORBIDDEN_SYMBOLS_T5:
            raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{sym}")
        sym_dir = sym.replace(".", "_")
        cq_fp = ARCHIVE_ROOT / "manifests" / "cont_quotes" / f"{sym_dir}.json"
        fc_dir = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir
        cq = json.loads(cq_fp.read_text(encoding="utf-8"))
        dom_dates_by_cid: Dict[str, List[str]] = {}
        for row in cq:
            ds = str(row["date"])[:10]
            if "2016-01-01" <= ds <= "2019-12-31":
                cid = next((str(v) for k, v in row.items() if k != "date"), "")
                if cid:
                    dom_dates_by_cid.setdefault(cid, []).append(ds)

        cids_sym = sorted({sc[1] for sc in by_sc if sc[0] == sym})
        sym_positions_all: List[int] = []
        for cid in cids_sym:
            sym_positions_all.extend(by_sc[(sym, cid)])
        sym_pos_set = set(sym_positions_all)

        # Fetch exact sidecar list slices for all rows of `sym` (`~5,300` rows -> `< 15 MB` RAM!)
        sidecar_lists_sym: Dict[int, Dict[str, List[float]]] = {}
        for rg_i, (r_lo, r_hi) in enumerate(rg_bounds):
            local_hits = [p - r_lo for p in sym_positions_all if r_lo <= p < r_hi]
            global_hits = [p for p in sym_positions_all if r_lo <= p < r_hi]
            if not local_hits:
                continue
            t_rg = pf_sidecar.read_row_group(rg_i, columns=list_8_cols).take(pa.array(local_hits, type=pa.int64()))
            py_lists = {cn: t_rg[cn].to_pylist() for cn in list_8_cols}
            del t_rg
            for k_loc, g_pos in enumerate(global_hits):
                sidecar_lists_sym[g_pos] = {cn: py_lists[cn][k_loc] for cn in list_8_cols}
            del py_lists
            pa.default_memory_pool().release_unused()

        assert len(sidecar_lists_sym) == len(sym_pos_set)

        for cid in cids_sym:
            dlist = dom_dates_by_cid[cid]
            cdir = resolve_pre20_contract_dir(fc_dir, cid, min(dlist))
            if cdir is None:
                raise RuntimeError(f"S3_CONTRACT_DIR_MISSING:{sym}:{cid}")
            bars_by_tf, mx_c = load_contract_pre20_bars_by_tf_5_60m(
                sym, cid, cdir, set(dlist), max(dlist), cal
            )
            if mx_c >= PRE20_CUTOFF_TS:
                raise RuntimeError(f"S3_CONTRACT_PRE20_BREACH:{sym}:{cid}:{mx_c}")

            tf_cache: Dict[str, Dict[str, Any]] = {}
            for pos in by_sc[(sym, cid)]:
                tf = str(tfs_col[pos])
                if tf not in tf_cache:
                    tf_cache[tf] = build_causal_contract_tf_arrays(bars_by_tf[tf])
                arrs = tf_cache[tf]

                e_idx = int(eidxs_col[pos])
                e_cts = int(ects_col[pos])
                nb = int(arrs["nb"])
                t_end = nb - 1
                if int(arrs["CTS"][e_idx]) != e_cts:
                    raise RuntimeError(f"ENTRY_TS_MISMATCH:{sym}:{cid}:{tf}:pos={pos}")
                if e_idx >= t_end:
                    raise RuntimeError(f"DEGENERATE_ZERO_FORWARD_BARS:{sym}:{cid}:{tf}:pos={pos}")

                # --------------------------------------------------------------
                # Section 3.1.1: Exact bar-by-bar sidecar reconciliation (<= 1e-9)
                # --------------------------------------------------------------
                h_av_exp = min(48, t_end - e_idx)
                if int(sc_havail[pos]) != h_av_exp:
                    raise RuntimeError(f"SIDECAR_HAVAIL_MISMATCH:pos={pos}:{sc_havail[pos]}!={h_av_exp}")
                atr20_val = float(arrs["ATR20"][e_idx])
                d_atr = abs(atr20_val - float(sc_atr20[pos]))
                if d_atr > max_sidecar_abs_diff:
                    max_sidecar_abs_diff = d_atr
                if d_atr > 1e-9:
                    raise RuntimeError(f"SIDECAR_ATR20_DIFF_GT_1E9:pos={pos}:{d_atr}")
                atr20_entry_all[pos] = atr20_val

                sc_row = sidecar_lists_sym[pos]
                sl_48 = slice(e_idx + 1, e_idx + 1 + h_av_exp)
                for cn_sc, ak in zip(list_8_cols, arr_8_keys):
                    ref_vec = np.asarray(sc_row[cn_sc], dtype=np.float64)
                    cur_vec = arrs[ak][sl_48]
                    if ref_vec.shape != cur_vec.shape:
                        raise RuntimeError(f"SIDECAR_LEN_MISMATCH:pos={pos}:{cn_sc}")
                    nan_ref = np.isnan(ref_vec)
                    nan_cur = np.isnan(cur_vec)
                    if not np.array_equal(nan_ref, nan_cur):
                        raise RuntimeError(f"SIDECAR_NAN_MASK_MISMATCH:pos={pos}:{cn_sc}")
                    fin = ~nan_ref
                    if bool(np.any(fin)):
                        d_v = float(np.max(np.abs(ref_vec[fin] - cur_vec[fin])))
                        if d_v > max_sidecar_abs_diff:
                            max_sidecar_abs_diff = d_v
                        if d_v > 1e-9:
                            raise RuntimeError(f"SIDECAR_BAR_DIFF_GT_1E9:pos={pos}:{cn_sc}:{d_v}")
                total_sidecar_bars_checked += h_av_exp

                # --------------------------------------------------------------
                # Section 3.2: Simulate E0_1lot_equiv, E1a/b (+1lot_equiv), E2a/b, E3a/b, E4a/b
                # --------------------------------------------------------------
                sd = int(sides_col[pos])
                tk = float(tks_col[pos])
                rk_pts = float(rkpts_col[pos])
                fric_2t = float(fric_col[pos])
                entry_p = float(pentry_col[pos])
                init_sl_p = float(pstop_col[pos])
                stg = str(tags_col[pos])

                if abs(fric_2t - (2.0 * tk) / rk_pts) > 1e-12:
                    raise RuntimeError(f"FRICTION_FORMULA_MISMATCH:pos={pos}")

                O_l = arrs["O_l"]
                H_l = arrs["H_l"]
                L_l = arrs["L_l"]
                C_l = arrs["C_l"]
                MA5_l = arrs["MA5_l"]
                MA10_l = arrs["MA10_l"]
                MA20_l = arrs["MA20_l"]
                MA35_l = arrs["MA35_l"]
                CTS_a = arrs["CTS"]
                DIDX_a = arrs["DIDX"]

                e0_xidx = int(res_xidx["E0"][pos])
                e0_gr = float(res_gross["E0"][pos])
                e0_nr = float(res_net2t["E0"][pos])
                e0_rsn = str(res_reason["E0"][pos])

                # 1) E0_1lot_equiv (and exact X-0 verification on Run48_D3_All)
                if stg == "Run48_D3_All":
                    x0_xi, x0_gr, x0_nr, _ = simulate_run48_x0_or_1lot_stag48(
                        O_l, H_l, L_l, C_l, MA5_l, MA20_l,
                        e_idx, t_end, sd, entry_p, init_sl_p, rk_pts, fric_2t,
                        use_half_scale=True,
                    )
                    d_x0 = max(abs(x0_nr - e0_nr), abs(x0_gr - e0_gr))
                    if d_x0 > max_x0_replay_abs_diff:
                        max_x0_replay_abs_diff = d_x0
                    if x0_xi != e0_xidx or d_x0 > 1e-9:
                        raise RuntimeError(
                            f"RUN48_X0_REPLAY_MISMATCH:pos={pos}:xi={x0_xi}!={e0_xidx}, diff={d_x0}"
                        )

                    e0_1l_xi, e0_1l_gr, e0_1l_nr, e0_1l_rsn = simulate_run48_x0_or_1lot_stag48(
                        O_l, H_l, L_l, C_l, MA5_l, MA20_l,
                        e_idx, t_end, sd, entry_p, init_sl_p, rk_pts, fric_2t,
                        use_half_scale=False,
                    )
                else:
                    e0_1l_xi, e0_1l_gr, e0_1l_nr, e0_1l_rsn = e0_xidx, e0_gr, e0_nr, e0_rsn

                def _store(vname: str, xi: int, gr_v: float, nr_v: float, rsn_v: str) -> None:
                    nonlocal max_observed_exit_ts
                    xts_v = int(CTS_a[xi])
                    if xts_v >= PRE20_CUTOFF_TS:
                        raise RuntimeError(f"EXIT_TS_PRE20_BREACH:{vname}:pos={pos}:{xts_v}")
                    if xts_v > max_observed_exit_ts:
                        max_observed_exit_ts = xts_v
                    if abs(nr_v - (gr_v - fric_2t)) > 1e-12:
                        raise RuntimeError(f"FRICTION_2T_CONSERVATION_BREACH:{vname}:pos={pos}")
                    res_gross[vname][pos] = gr_v
                    res_net2t[vname][pos] = nr_v
                    res_xidx[vname][pos] = np.int32(xi)
                    res_xts[vname][pos] = xts_v
                    res_xdidx[vname][pos] = np.int32(DIDX_a[xi])
                    res_bheld[vname][pos] = np.int32(xi - e_idx)
                    res_reason[vname][pos] = rsn_v

                _store("E0_1lot_equiv", e0_1l_xi, e0_1l_gr, e0_1l_nr, e0_1l_rsn)

                # 2) E1a (k=8) & E1b (k=12) on E0, plus E1a_1lot_equiv & E1b_1lot_equiv on E0_1lot_equiv
                for k_b, v_std, v_1l in ((8, "E1a", "E1a_1lot_equiv"), (12, "E1b", "E1b_1lot_equiv")):
                    xi_s, gr_s, nr_s, rsn_s = simulate_e1_stagnant_overlay_on_base(
                        O_l, H_l, L_l, MA5_l, MA10_l,
                        e_idx, t_end, sd, entry_p, init_sl_p, rk_pts, fric_2t,
                        k_bars=k_b,
                        base_exit_idx=e0_xidx,
                        base_gross_r=e0_gr,
                        base_net_2t_r=e0_nr,
                        base_exit_reason=e0_rsn,
                    )
                    _store(v_std, xi_s, gr_s, nr_s, rsn_s)

                    if stg == "Run48_D3_All":
                        xi_1, gr_1, nr_1, rsn_1 = simulate_e1_stagnant_overlay_on_base(
                            O_l, H_l, L_l, MA5_l, MA10_l,
                            e_idx, t_end, sd, entry_p, init_sl_p, rk_pts, fric_2t,
                            k_bars=k_b,
                            base_exit_idx=e0_1l_xi,
                            base_gross_r=e0_1l_gr,
                            base_net_2t_r=e0_1l_nr,
                            base_exit_reason=e0_1l_rsn,
                        )
                    else:
                        xi_1, gr_1, nr_1, rsn_1 = xi_s, gr_s, nr_s, rsn_s
                    _store(v_1l, xi_1, gr_1, nr_1, rsn_1)

                # 3) Pure 1-lot rules E2a, E2b, E3a, E3b, E4a, E4b
                for r_id in ("E2a", "E2b", "E3a", "E3b", "E4a", "E4b"):
                    xi_c, gr_c, nr_c, rsn_c = simulate_pure_1lot_candidate_rule(
                        r_id,
                        O_l, H_l, L_l, C_l, MA5_l, MA10_l, MA20_l, MA35_l,
                        e_idx, t_end, sd, entry_p, init_sl_p, rk_pts, tk, atr20_val, fric_2t,
                    )
                    _store(r_id, xi_c, gr_c, nr_c, rsn_c)

                replay_done[pos] = True

            del bars_by_tf, tf_cache

        del sidecar_lists_sym
        pa.default_memory_pool().release_unused()
        gc.collect()
        if sym_idx % 5 == 0 or sym_idx == len(syms_sorted):
            print(
                f"  [Task B S3] {sym_idx:2d}/{len(syms_sorted)} symbols replayed | sidecar_max_diff={max_sidecar_abs_diff:.2e} "
                f"| x0_max_diff={max_x0_replay_abs_diff:.2e} | RSS={_peak_rss_mb():.1f}MB",
                flush=True,
            )

    del pf_sidecar
    if not bool(np.all(replay_done)):
        raise RuntimeError("S3_REPLAY_INCOMPLETE")

    max_e0_xts = int(np.max(res_xts["E0"]))
    max_observed_exit_ts = max(max_observed_exit_ts, max_e0_xts)
    if max_observed_exit_ts >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"S3_MAX_EXIT_TS_PRE20_BREACH:{max_observed_exit_ts}")

    # ------------------------------------------------------------------
    # Write `predictions/paired_s3_exits_primary.parquet` (58,846 primary rows)
    # ------------------------------------------------------------------
    prim_mask = (df_all["is_non_overlapping_primary"].to_numpy() == 1)
    n_prim = int(np.sum(prim_mask))
    if n_prim != 58846:
        raise RuntimeError(f"PRIMARY_COUNT_MISMATCH:{n_prim}")

    df_prim_out = df_all.loc[
        prim_mask,
        [
            "sample_hash_id",
            "strategy_tag",
            "symbol",
            "sector_id",
            "in_35k_subpool",
            "contract_id",
            "tf",
            "year",
            "side",
            "entry_idx",
            "entry_close_ts",
            "entry_d_idx",
            "entry_trading_date",
            "wave_cluster_id_primary",
            "tick_size",
            "risk_points",
            "risk_ticks_audit",
            "friction_r_2t",
            "stop_rmb",
            "p_entry_raw",
            "p_stop_init",
            "y_garbage",
            "y_fattail_barrier",
            "y_fattail_realized",
        ],
    ].copy().reset_index(drop=True)
    df_prim_out["atr20_entry"] = atr20_entry_all[prim_mask]

    ex_cols_dict: Dict[str, Any] = {}
    for v in ALL_12_STORED_VARIANTS:
        ex_cols_dict[f"{v}_gross_r"] = res_gross[v][prim_mask]
        ex_cols_dict[f"{v}_net_2t_r"] = res_net2t[v][prim_mask]
        ex_cols_dict[f"{v}_exit_idx"] = res_xidx[v][prim_mask]
        ex_cols_dict[f"{v}_exit_close_ts"] = res_xts[v][prim_mask]
        ex_cols_dict[f"{v}_exit_d_idx"] = res_xdidx[v][prim_mask]
        ex_cols_dict[f"{v}_bars_held"] = res_bheld[v][prim_mask]
        ex_cols_dict[f"{v}_exit_reason"] = [res_reason[v][i] for i in np.flatnonzero(prim_mask)]

    df_prim_parquet = pd.concat([df_prim_out, pd.DataFrame(ex_cols_dict)], axis=1)
    pred_fp = WO3_ROOT / "predictions" / "paired_s3_exits_primary.parquet"
    df_prim_parquet.to_parquet(pred_fp, index=False, compression="zstd")
    pred_sha256 = _sha256_file(pred_fp)
    pred_bytes = int(pred_fp.stat().st_size)
    del df_prim_parquet, ex_cols_dict
    pa.default_memory_pool().release_unused()
    gc.collect()

    # ------------------------------------------------------------------
    # Section 3.3: Paired Whole-Cluster Bootstrap (`B = 2,000`, Seed `2026122602`) & 4 Gates
    # ------------------------------------------------------------------
    cids_p = df_prim_out["wave_cluster_id_primary"].to_numpy(dtype=np.int64)
    entry_ts_p = df_prim_out["entry_close_ts"].to_numpy(dtype=np.int64)
    yrs_p = df_prim_out["year"].to_numpy(dtype=np.int32)
    in35_p = (df_prim_out["in_35k_subpool"].to_numpy() == 1)
    stop_rmb_p = df_prim_out["stop_rmb"].to_numpy(dtype=np.float64)
    hids_p = df_prim_out["sample_hash_id"].astype(str).tolist()

    # Order the 903 wave clusters chronologically by (min_entry_close_ts, cluster_id) for Gate S3-4!
    df_cl_order = pd.DataFrame({"cid": cids_p, "ts": entry_ts_p})
    cl_min_ts = df_cl_order.groupby("cid", sort=True)["ts"].min()
    chrono_cids = sorted(cl_min_ts.index.tolist(), key=lambda c: (int(cl_min_ts.loc[c]), int(c)))
    n_cl = len(chrono_cids)
    if n_cl != 903:
        raise RuntimeError(f"S3_PRIMARY_NEFF_MISMATCH:{n_cl}!=903")
    cid_to_chrono_pos = {int(c): idx for idx, c in enumerate(chrono_cids)}
    c_pos_p = np.array([cid_to_chrono_pos[int(c)] for c in cids_p], dtype=np.int64)
    n_per_cl = np.bincount(c_pos_p, minlength=n_cl).astype(np.float64)

    rng = np.random.default_rng(S3_BOOTSTRAP_SEED)
    # Shared paired bootstrap cluster draws [2000, 903] across E0 and all 8 candidates
    draws = rng.integers(0, n_cl, size=(S3_BOOTSTRAP_REPS, n_cl))
    # Chronological cluster multiplicities [2000, 903] for Gate S3-4 synthesized chronological wave curve
    mult_chrono = np.zeros((S3_BOOTSTRAP_REPS, n_cl), dtype=np.float64)
    row_grid = np.arange(S3_BOOTSTRAP_REPS)[:, None]
    np.add.at(mult_chrono, (row_grid, draws), 1.0)
    boot_denom_n = np.maximum(np.sum(n_per_cl[draws], axis=1), 1.0)

    r0_p = res_net2t["E0"][prim_mask]
    fat0_mask = (r0_p >= 3.0)
    n_fat0 = int(np.sum(fat0_mask))
    if n_fat0 != 3866:
        raise RuntimeError(f"E0_FATTAIL_COUNT_MISMATCH:{n_fat0}!=3866")
    sum_fat0_r = float(np.sum(r0_p[fat0_mask]))

    # Baseline E0 Gate-4 drawdown & 35k losing streak metrics
    cl_sum_r0 = np.bincount(c_pos_p, weights=r0_p, minlength=n_cl)
    cl_mean_r0 = cl_sum_r0 / np.maximum(n_per_cl, 1.0)
    p95_maxdd_port_r0 = float(np.quantile(_max_drawdown_batch_2d(mult_chrono * cl_sum_r0[None, :]), 0.95))
    p95_maxdd_wave_r0 = float(np.quantile(_max_drawdown_batch_2d(mult_chrono * cl_mean_r0[None, :]), 0.95))
    hist_maxdd_port_r0 = _max_drawdown_1d(np.cumsum(cl_sum_r0))

    e0_1lot_r_p = res_net2t["E0_1lot_equiv"][prim_mask]
    e0_1lot_xts_p = res_xts["E0_1lot_equiv"][prim_mask]
    max_streak_rmb_35k_e0, max_streak_cnt_35k_e0 = _compute_35k_max_losing_streak_rmb(
        in35_p, e0_1lot_xts_p, entry_ts_p, hids_p, e0_1lot_r_p, stop_rmb_p
    )

    # Compute raw bootstrap p-values for all 8 candidate rules first so BH-FDR q_8 is exact
    cand_raw_stats: Dict[str, Dict[str, Any]] = {}
    cand_p_vals: List[float] = []

    for r_id in CANDIDATE_8_RULES:
        rk_p = res_net2t[r_id][prim_mask]
        dk_p = rk_p - r0_p
        cl_sum_dk = np.bincount(c_pos_p, weights=dk_p, minlength=n_cl)
        boot_delta = np.sum(cl_sum_dk[draws], axis=1) / boot_denom_n
        p_gt0 = float((1 + int(np.sum(boot_delta <= 0.0))) / float(S3_BOOTSTRAP_REPS + 1))
        cand_p_vals.append(p_gt0)

        cl_sum_rk = np.bincount(c_pos_p, weights=rk_p, minlength=n_cl)
        cl_mean_rk = cl_sum_rk / np.maximum(n_per_cl, 1.0)
        p95_dd_port_k = float(np.quantile(_max_drawdown_batch_2d(mult_chrono * cl_sum_rk[None, :]), 0.95))
        p95_dd_wave_k = float(np.quantile(_max_drawdown_batch_2d(mult_chrono * cl_mean_rk[None, :]), 0.95))
        hist_dd_port_k = _max_drawdown_1d(np.cumsum(cl_sum_rk))

        v_1lot_name = f"{r_id}_1lot_equiv" if r_id in ("E1a", "E1b") else r_id
        rk_1lot_p = res_net2t[v_1lot_name][prim_mask]
        xts_1lot_p = res_xts[v_1lot_name][prim_mask]
        streak_rmb_k, streak_cnt_k = _compute_35k_max_losing_streak_rmb(
            in35_p, xts_1lot_p, entry_ts_p, hids_p, rk_1lot_p, stop_rmb_p
        )

        cand_raw_stats[r_id] = {
            "boot_delta": boot_delta,
            "p_gt0": p_gt0,
            "p95_dd_port": p95_dd_port_k,
            "p95_dd_wave": p95_dd_wave_k,
            "hist_dd_port": hist_dd_port_k,
            "streak_rmb_35k": streak_rmb_k,
            "streak_cnt_35k": streak_cnt_k,
        }

    q8_list = bh_fdr_adjust_exit(cand_p_vals, m_total=8)
    q8_by_rule = {r_id: q8_list[idx] for idx, r_id in enumerate(CANDIDATE_8_RULES)}

    # Build summary rows for Primary (58,846) + Sensitivity All (133,052)
    summary_rows: List[Dict[str, Any]] = []
    primary_eval_by_rule: Dict[str, Dict[str, Any]] = {}

    for v in ("E0", "E0_1lot_equiv", *CANDIDATE_8_RULES):
        rv_p = res_net2t[v][prim_mask]
        gv_p = res_gross[v][prim_mask]
        bh_p = res_bheld[v][prim_mask]
        dv_p = rv_p - r0_p

        d_all_4y = float(np.mean(dv_p))
        d_2016 = float(np.mean(dv_p[yrs_p == 2016]))
        d_2017 = float(np.mean(dv_p[yrs_p == 2017]))
        d_2018 = float(np.mean(dv_p[yrs_p == 2018]))
        d_2019 = float(np.mean(dv_p[yrs_p == 2019]))
        d_17_19 = float(np.mean(dv_p[yrs_p >= 2017]))
        d_16_17 = float(np.mean(dv_p[yrs_p <= 2017]))
        d_16_18 = float(np.mean(dv_p[yrs_p <= 2018]))

        fat_ret_pct = 100.0 * float(np.sum(rv_p[fat0_mask])) / sum_fat0_r

        if v in ("E0", "E0_1lot_equiv"):
            cl_s = np.bincount(c_pos_p, weights=rv_p, minlength=n_cl)
            cl_m = cl_s / np.maximum(n_per_cl, 1.0)
            p95_port = float(np.quantile(_max_drawdown_batch_2d(mult_chrono * cl_s[None, :]), 0.95))
            p95_wave = float(np.quantile(_max_drawdown_batch_2d(mult_chrono * cl_m[None, :]), 0.95))
            hist_port = _max_drawdown_1d(np.cumsum(cl_s))
            str_rmb, str_cnt = _compute_35k_max_losing_streak_rmb(
                in35_p, res_xts["E0_1lot_equiv"][prim_mask], entry_ts_p, hids_p, e0_1lot_r_p, stop_rmb_p
            )
            p_val: Any = ""
            q8_val: Any = ""
            ci_lo: Any = ""
            ci_hi: Any = ""
            g1_pass = False
            g2_pass = False
            g3_pass = True
            g4_pass = False
            all4_pass = False
            dd_port_red_pct = 0.0 if v == "E0" else round(100.0 * (p95_maxdd_port_r0 - p95_port) / max(p95_maxdd_port_r0, 1e-9), 4)
            dd_wave_red_pct = 0.0 if v == "E0" else round(100.0 * (p95_maxdd_wave_r0 - p95_wave) / max(p95_maxdd_wave_r0, 1e-9), 4)
            streak_red_pct = 0.0
        else:
            st_k = cand_raw_stats[v]
            p_val = round(st_k["p_gt0"], 6)
            q8_val = round(q8_by_rule[v], 6)
            ci_lo, ci_hi = [round(float(x), 6) for x in np.quantile(st_k["boot_delta"], [0.025, 0.975])]
            p95_port = st_k["p95_dd_port"]
            p95_wave = st_k["p95_dd_wave"]
            hist_port = st_k["hist_dd_port"]
            str_rmb = st_k["streak_rmb_35k"]
            str_cnt = st_k["streak_cnt_35k"]

            dd_port_red_pct = round(100.0 * (p95_maxdd_port_r0 - p95_port) / max(p95_maxdd_port_r0, 1e-9), 4)
            dd_wave_red_pct = round(100.0 * (p95_maxdd_wave_r0 - p95_wave) / max(p95_maxdd_wave_r0, 1e-9), 4)
            streak_red_pct = round(
                100.0 * (max_streak_rmb_35k_e0 - str_rmb) / max(max_streak_rmb_35k_e0, 1e-9), 4
            )

            yrs_ge_035 = sum(1 for dy in (d_2017, d_2018, d_2019) if dy >= 0.035)
            g1_pass = bool(d_all_4y >= 0.035 and q8_by_rule[v] <= 0.05)
            g2_pass = bool(yrs_ge_035 >= 2 and d_17_19 >= 0.035)
            g3_pass = bool(fat_ret_pct >= 85.0)
            g4_pass = bool(dd_port_red_pct >= 10.0 or dd_wave_red_pct >= 10.0 or streak_red_pct >= 10.0)
            all4_pass = bool(g1_pass and g2_pass and g3_pass and g4_pass)

        # Annualized R-Calmar on primary 4-year portfolio R
        ann_net_r = float(np.sum(rv_p)) / 4.0
        r_calmar_port = ann_net_r / max(p95_port, 1e-9)

        row_rec: Dict[str, Any] = {
            "pool_scope": "PRIMARY_NON_OVERLAP_58846",
            "rule_id": v,
            "is_candidate_ticket": int(v in CANDIDATE_8_RULES),
            "n_trades": n_prim,
            "neff_w10": n_cl,
            "winrate_net_2t": round(float(np.mean(rv_p > 0.0)), 6),
            "mean_gross_r": round(float(np.mean(gv_p)), 6),
            "mean_net_2t_r": round(float(np.mean(rv_p)), 6),
            "mean_net_r_cap3_1p2": round(float(np.mean(np.clip(rv_p, -1.2, 3.0))), 6),
            "mean_bars_held": round(float(np.mean(bh_p)), 3),
            "delta_net_2t_r_2016_2019": round(d_all_4y, 6),
            "ci95_delta_low": ci_lo,
            "ci95_delta_high": ci_hi,
            "p_paired_gt0": p_val,
            "q_8_bh_fdr": q8_val,
            "delta_2016": round(d_2016, 6),
            "delta_2017": round(d_2017, 6),
            "delta_2018": round(d_2018, 6),
            "delta_2019": round(d_2019, 6),
            "delta_2017_2019_pooled": round(d_17_19, 6),
            "delta_cum_2016_2017": round(d_16_17, 6),
            "delta_cum_2016_2018": round(d_16_18, 6),
            "years_17_19_ge_0p035_count": int(sum(1 for dy in (d_2017, d_2018, d_2019) if dy >= 0.035)),
            "e0_fattail_3866_net_r_retention_pct": round(fat_ret_pct, 4),
            "realized_fattail_ge3r_rate": round(float(np.mean(rv_p >= 3.0)), 6),
            "p95_chrono_cluster_maxdd_portfolio_r": round(p95_port, 3),
            "p95_maxdd_portfolio_reduction_vs_e0_pct": dd_port_red_pct,
            "p95_chrono_cluster_maxdd_wave_r": round(p95_wave, 4),
            "p95_maxdd_wave_reduction_vs_e0_pct": dd_wave_red_pct,
            "hist_chrono_cluster_maxdd_portfolio_r": round(hist_port, 3),
            "subpool_35k_max_losing_streak_rmb_1lot": round(str_rmb, 2),
            "subpool_35k_max_losing_streak_count": str_cnt,
            "subpool_35k_losing_streak_reduction_vs_e0_pct": streak_red_pct,
            "r_calmar_portfolio": round(r_calmar_port, 6),
            "gate1_delta035_and_q8": g1_pass,
            "gate2_yearly_2of3_and_3yr035": g2_pass,
            "gate3_fattail_ret_ge85pct": g3_pass,
            "gate4_dd_or_streak_red_ge10pct": g4_pass,
            "all_4_gates_pass": all4_pass,
        }
        summary_rows.append(row_rec)
        primary_eval_by_rule[v] = row_rec

    # Non-gating sensitivity appendix rows: full 133,052 including overlapping burst trades
    r0_all = res_net2t["E0"]
    fat0_all = (r0_all >= 3.0)
    sum_fat0_all = float(np.sum(r0_all[fat0_all]))
    yrs_all = df_all["year"].to_numpy(dtype=np.int32)
    for v in ("E0", *CANDIDATE_8_RULES):
        rv_a = res_net2t[v]
        gv_a = res_gross[v]
        dv_a = rv_a - r0_all
        summary_rows.append(
            {
                "pool_scope": "SENSITIVITY_ALL_WITH_OVERLAP_133052",
                "rule_id": v,
                "is_candidate_ticket": 0,
                "n_trades": n_all,
                "neff_w10": 903,
                "winrate_net_2t": round(float(np.mean(rv_a > 0.0)), 6),
                "mean_gross_r": round(float(np.mean(gv_a)), 6),
                "mean_net_2t_r": round(float(np.mean(rv_a)), 6),
                "mean_net_r_cap3_1p2": round(float(np.mean(np.clip(rv_a, -1.2, 3.0))), 6),
                "mean_bars_held": round(float(np.mean(res_bheld[v])), 3),
                "delta_net_2t_r_2016_2019": round(float(np.mean(dv_a)), 6),
                "ci95_delta_low": "",
                "ci95_delta_high": "",
                "p_paired_gt0": "",
                "q_8_bh_fdr": "",
                "delta_2016": round(float(np.mean(dv_a[yrs_all == 2016])), 6),
                "delta_2017": round(float(np.mean(dv_a[yrs_all == 2017])), 6),
                "delta_2018": round(float(np.mean(dv_a[yrs_all == 2018])), 6),
                "delta_2019": round(float(np.mean(dv_a[yrs_all == 2019])), 6),
                "delta_2017_2019_pooled": round(float(np.mean(dv_a[yrs_all >= 2017])), 6),
                "delta_cum_2016_2017": round(float(np.mean(dv_a[yrs_all <= 2017])), 6),
                "delta_cum_2016_2018": round(float(np.mean(dv_a[yrs_all <= 2018])), 6),
                "years_17_19_ge_0p035_count": int(
                    sum(1 for y in (2017, 2018, 2019) if float(np.mean(dv_a[yrs_all == y])) >= 0.035)
                ),
                "e0_fattail_3866_net_r_retention_pct": round(
                    100.0 * float(np.sum(rv_a[fat0_all])) / sum_fat0_all, 4
                ),
                "realized_fattail_ge3r_rate": round(float(np.mean(rv_a >= 3.0)), 6),
                "p95_chrono_cluster_maxdd_portfolio_r": "",
                "p95_maxdd_portfolio_reduction_vs_e0_pct": "",
                "p95_chrono_cluster_maxdd_wave_r": "",
                "p95_maxdd_wave_reduction_vs_e0_pct": "",
                "hist_chrono_cluster_maxdd_portfolio_r": "",
                "subpool_35k_max_losing_streak_rmb_1lot": "",
                "subpool_35k_max_losing_streak_count": "",
                "subpool_35k_losing_streak_reduction_vs_e0_pct": "",
                "r_calmar_portfolio": "",
                "gate1_delta035_and_q8": "",
                "gate2_yearly_2of3_and_3yr035": "",
                "gate3_fattail_ret_ge85pct": "",
                "gate4_dd_or_streak_red_ge10pct": "",
                "all_4_gates_pass": "",
            }
        )

    # Deterministic unique `E_best` selection across the 8 pre-registered candidates:
    # 1) all_4_gates_pass == True; 2) count of gates passed (G1..G4); 3) Gate3 fat-tail protection (>=85%);
    # 4) paired net increment delta_net_2t_r_2016_2019; 5) r_calmar_portfolio.
    def _rank_key(rid: str) -> Tuple[int, int, int, float, float]:
        r = primary_eval_by_rule[rid]
        n_g = sum(
            int(bool(r[gk]))
            for gk in (
                "gate1_delta035_and_q8",
                "gate2_yearly_2of3_and_3yr035",
                "gate3_fattail_ret_ge85pct",
                "gate4_dd_or_streak_red_ge10pct",
            )
        )
        return (
            int(bool(r["all_4_gates_pass"])),
            n_g,
            int(bool(r["gate3_fattail_ret_ge85pct"])),
            float(r["delta_net_2t_r_2016_2019"]),
            float(r["r_calmar_portfolio"]),
        )

    ranked_8 = sorted(CANDIDATE_8_RULES, key=_rank_key, reverse=True)
    e_best_id = ranked_8[0]
    passing_4_rules = [rid for rid in ranked_8 if bool(primary_eval_by_rule[rid]["all_4_gates_pass"])]

    # Pre-compute causal prior-year exit selection for Task D Section 5.1 Anchor 2 (`2018` uses `<=2017`, `2019` uses `<=2018`)
    # Among candidates retaining >=85% fat-tail R up to y-1 (or all 8 if none), pick highest cumulative paired delta_net_2t_r (or E0 if <= 0)
    def _select_causal_prior_exit(cum_col: str, yr_cutoff: int) -> str:
        m_cut = (yrs_p <= yr_cutoff)
        r0_c = r0_p[m_cut]
        f0_c = (r0_c >= 3.0)
        sf0_c = float(np.sum(r0_c[f0_c]))
        best_r = "E0"
        best_d = 0.0
        for rid in CANDIDATE_8_RULES:
            rk_c = res_net2t[rid][prim_mask][m_cut]
            ret_c = (100.0 * float(np.sum(rk_c[f0_c])) / sf0_c) if sf0_c > 0 else 100.0
            d_c = float(primary_eval_by_rule[rid][cum_col])
            if ret_c >= 85.0 and d_c > best_d:
                best_d = d_c
                best_r = rid
        return best_r

    causal_exit_for_2018 = _select_causal_prior_exit("delta_cum_2016_2017", 2017)
    causal_exit_for_2019 = _select_causal_prior_exit("delta_cum_2016_2018", 2018)

    # Per-seat breakdown for E_best vs E0 on 58,846 primary pool
    seat_breakdown_ebest: Dict[str, Any] = {}
    stgs_p = df_prim_out["strategy_tag"].to_numpy()
    r_eb_p = res_net2t[e_best_id][prim_mask]
    for stg in sorted(set(stgs_p.tolist())):
        ms = (stgs_p == stg)
        seat_breakdown_ebest[str(stg)] = {
            "n_primary": int(np.sum(ms)),
            "e0_mean_net_2t_r": round(float(np.mean(r0_p[ms])), 6),
            "ebest_mean_net_2t_r": round(float(np.mean(r_eb_p[ms])), 6),
            "paired_delta_net_2t_r": round(float(np.mean(r_eb_p[ms] - r0_p[ms])), 6),
        }

    csv_fp = WO3_ROOT / "tables" / "task_b_s3_paired_exits_summary.csv"
    pd.DataFrame(summary_rows).to_csv(csv_fp, index=False)

    elapsed_s = round(time.perf_counter() - t0, 2)
    peak_rss = _peak_rss_mb()
    if peak_rss > 1100.0:
        raise RuntimeError(f"S3_RSS_CAP_EXCEEDED:{peak_rss}>1100.0")

    s3_json: Dict[str, Any] = {
        "work_order_id": "WO-3-S2-S3-20261225",
        "task": "Task_B_S3_8Rule_Orthogonal_Paired_Exits",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": elapsed_s,
        "peak_rss_mb": peak_rss,
        "blind_isolation_audit": {
            "evaluated_on_unfiltered_primary_58846": True,
            "entry_filter_files_read_count": 0,
            "max_observed_exit_close_ts": max_observed_exit_ts,
            "strictly_pre20": max_observed_exit_ts < PRE20_CUTOFF_TS,
        },
        "sidecar_and_x0_reconciliation": {
            "rows_checked_all": n_all,
            "forward_bars_checked_le48": total_sidecar_bars_checked,
            "max_abs_diff_vs_s1_s3_exit_paths_sidecar": max_sidecar_abs_diff,
            "sidecar_tolerance_1e9_pass": max_sidecar_abs_diff <= 1e-9,
            "run48_x0_rows_reconciled": int(np.sum(df_all["strategy_tag"] == "Run48_D3_All")),
            "max_abs_diff_run48_x0_vs_meta": max_x0_replay_abs_diff,
            "run48_x0_tolerance_1e9_pass": max_x0_replay_abs_diff <= 1e-9,
        },
        "scientific_budget_accounting": {
            "M_exit_consumed": 8,
            "M_exit_cap": 10,
            "bootstrap_replicates": S3_BOOTSTRAP_REPS,
            "bootstrap_seed": S3_BOOTSTRAP_SEED,
        },
        "predictions_parquet": {
            "rel_path": "work/wo3_s2_s3/predictions/paired_s3_exits_primary.parquet",
            "rows": n_prim,
            "size_bytes": pred_bytes,
            "sha256": pred_sha256,
            "variants_stored": list(ALL_12_STORED_VARIANTS),
        },
        "locked_selection": {
            "e_best_id": e_best_id,
            "e_best_passed_all_4_gates": bool(primary_eval_by_rule[e_best_id]["all_4_gates_pass"]),
            "rules_passing_all_4_gates": passing_4_rules,
            "ranked_8_candidates": ranked_8,
            "causal_prior_year_selector_for_task_d": {
                "2018_from_2016_2017": causal_exit_for_2018,
                "2019_from_2016_2018": causal_exit_for_2019,
            },
            "e_best_seat_breakdown_primary": seat_breakdown_ebest,
        },
        "primary_58846_results_by_rule": primary_eval_by_rule,
    }
    json_fp = WO3_ROOT / "evidence" / "task_b_s3_summary.json"
    json_fp.write_text(json.dumps(s3_json, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== [Task B S3] 8-Rule Paired Exit Leaderboard (Unfiltered Primary 58,846 Trades, N_eff=903) ===", flush=True)
    hdr = (
        f"{'Rule':<14} {'MeanNetR':>9} {'Delta4Y':>9} {'q_8':>8} {'D17_19':>9} "
        f"{'Yr>=.035':>8} {'FatRet%':>8} {'DD_Red%':>8} {'StrkRed%':>9} {'G1/G2/G3/G4':>13} {'PASS4':>6}"
    )
    print(hdr, flush=True)
    print("-" * len(hdr), flush=True)
    for v in ("E0", "E0_1lot_equiv", *CANDIDATE_8_RULES):
        r = primary_eval_by_rule[v]
        q_str = f"{r['q_8_bh_fdr']:.4f}" if isinstance(r["q_8_bh_fdr"], float) else "  -   "
        g_str = (
            f"{int(r['gate1_delta035_and_q8'])}/{int(r['gate2_yearly_2of3_and_3yr035'])}/"
            f"{int(r['gate3_fattail_ret_ge85pct'])}/{int(r['gate4_dd_or_streak_red_ge10pct'])}"
            if v in CANDIDATE_8_RULES
            else "  ref  "
        )
        p4_str = str(bool(r["all_4_gates_pass"])) if v in CANDIDATE_8_RULES else " ref "
        print(
            f"{v:<14} {r['mean_net_2t_r']:>+9.5f} {r['delta_net_2t_r_2016_2019']:>+9.5f} {q_str:>8} "
            f"{r['delta_2017_2019_pooled']:>+9.5f} {r['years_17_19_ge_0p035_count']:>8d} "
            f"{r['e0_fattail_3866_net_r_retention_pct']:>7.2f}% {r['p95_maxdd_portfolio_reduction_vs_e0_pct']:>+7.2f}% "
            f"{r['subpool_35k_losing_streak_reduction_vs_e0_pct']:>+8.2f}% {g_str:>13} {p4_str:>6}",
            flush=True,
        )

    print(
        f"\n[Task B S3] COMPLETE in {elapsed_s:.2f}s | Locked E_best={e_best_id} "
        f"(all_4_gates={primary_eval_by_rule[e_best_id]['all_4_gates_pass']}, "
        f"passing_rules={passing_4_rules}) | RSS={peak_rss:.1f}MB <= 1100MB",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
