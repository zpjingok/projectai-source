"""Stage 1: Unified wide-net 4 flare families, 2 withdrawal rules, and dual-track rulers."""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

CUTOFF_TS = 1514764800
YEAR_2017_START_TS = 1483200000
MA_PERIODS = (3, 5, 10, 20, 35, 50, 60, 120)
FLARE_NAMES = (
    "F1_SYNC_TURN_BACKBONE",
    "F2_S_NONCROSS_REACCEL",
    "F3_RELAY_CROSS_HOLD",
    "F4_IMPULSE_DIP_RECLAIM",
)


def _roll_mean(x: np.ndarray, w: int) -> np.ndarray:
    m = len(x)
    out = np.full(m, np.nan, dtype=np.float64)
    if m < w:
        return out
    cs = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])
    out[w - 1:] = (cs[w:] - cs[:-w]) / float(w)
    return out


def _roll_max(x: np.ndarray, w: int) -> np.ndarray:
    return pd.Series(x).rolling(w, min_periods=1).max().to_numpy(dtype=np.float64)


def _roll_min(x: np.ndarray, w: int) -> np.ndarray:
    return pd.Series(x).rolling(w, min_periods=1).min().to_numpy(dtype=np.float64)


def compute_segment_kinematics(seg: pd.DataFrame, tick_size: float) -> Dict[str, np.ndarray]:
    """Strictly causal (<= t) per-segment MA family, vel/acc/jerk, ATR, and ME metrics."""
    o = seg["open"].to_numpy(dtype=np.float64)
    h = seg["high"].to_numpy(dtype=np.float64)
    l = seg["low"].to_numpy(dtype=np.float64)
    c = seg["close"].to_numpy(dtype=np.float64)
    m = len(c)

    tr = np.empty(m, dtype=np.float64)
    tr[0] = h[0] - l[0]
    if m > 1:
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    atr20 = _roll_mean(tr, 20)
    atr60 = _roll_mean(tr, 60)

    rng = np.maximum(h - l, tick_size)
    body_r = np.abs(c - o) / rng
    wick_r = ((h - np.maximum(o, c)) + (np.minimum(o, c) - l)) / rng
    zero_r = (h == l).astype(np.float64)
    dc = np.zeros(m, dtype=np.float64)
    if m > 1:
        dc[1:] = np.abs(c[1:] - c[:-1])
    cs_dc = np.concatenate([[0.0], np.cumsum(dc)])
    er20 = np.full(m, np.nan, dtype=np.float64)
    er20_signed_raw = np.full(m, np.nan, dtype=np.float64)
    if m > 20:
        path20 = np.maximum(cs_dc[21:] - cs_dc[1:-20], tick_size)
        er20[20:] = np.abs(c[20:] - c[:-20]) / path20
        er20_signed_raw[20:] = (c[20:] - c[:-20]) / path20

    mas, vels, accs, jerks = {}, {}, {}, {}
    for p in MA_PERIODS:
        ma = _roll_mean(c, p)
        v = np.full(m, np.nan, dtype=np.float64)
        a = np.full(m, np.nan, dtype=np.float64)
        j = np.full(m, np.nan, dtype=np.float64)
        if m > 1:
            v[1:] = ma[1:] - ma[:-1]
        if m > 2:
            a[2:] = v[2:] - v[1:-1]
        if m > 3:
            j[3:] = a[3:] - a[2:-1]
        mas[p], vels[p], accs[p], jerks[p] = ma, v, a, j

    return {
        "o": o, "h": h, "l": l, "c": c, "m": m,
        "atr20": atr20, "atr60": atr60,
        "amp_ticks": atr20 / tick_size,
        "body_ratio_w20": _roll_mean(body_r, 20),
        "wick_spike_w20": _roll_mean(wick_r, 20),
        "zero_range_w20": _roll_mean(zero_r, 20),
        "er_w20": er20, "er_w20_raw": er20_signed_raw,
        "bar_range": h - l, "tick_size": tick_size,
        "mas": mas, "vels": vels, "accs": accs, "jerks": jerks,
    }


def compute_risk_1r(kin: Dict, direction: int) -> np.ndarray:
    """Natural breathing stop width 1R_t = min(2.5*A, max(adv6 + 0.15*A, 1.0*A))."""
    c, h, l, a = kin["c"], kin["h"], kin["l"], kin["atr60"]
    adv = (c - _roll_min(l, 6)) if direction == 1 else (_roll_max(h, 6) - c)
    return np.minimum(2.5 * a, np.maximum(adv + 0.15 * a, 1.0 * a))


def detect_stage1_flares(kin: Dict, direction: int, is_active: np.ndarray) -> Dict[str, np.ndarray]:
    """Detect the 4 wide-net flare families strictly causally and mirror-symmetrically."""
    s = float(direction)
    m = kin["m"]
    c, h, l, a = kin["c"], kin["h"], kin["l"], kin["atr60"]
    mas, vels = kin["mas"], kin["vels"]
    valid_a = is_active & np.isfinite(a) & (a > 0.0) & np.isfinite(kin["atr20"]) & (kin["atr20"] > 0.0)
    # Signed favorable/adverse intrabar prices: adv_p is low for long, high for short
    adv_p = l if direction == 1 else h

    # --- F1: Fast sync turn + mid backbone ---
    bb_ok = np.zeros(m, dtype=bool)
    for pc, pd_ in ((20, 35), (20, 50), (35, 60)):
        mc, md, vc = mas[pc], mas[pd_], vels[pc]
        dist_c = s * (c - mc)
        ok = (
            np.isfinite(mc) & np.isfinite(md) & np.isfinite(vc)
            & (s * (mc - md) > 0.05 * a)
            & (s * vc >= -0.02 * a)
            & (dist_c >= -0.4 * a) & (dist_c <= 2.2 * a)
        )
        bb_ok |= ok

    fast_turn = np.zeros(m, dtype=bool)
    for pa, pb in ((3, 5), (5, 10)):
        ma, mb, va, vb = mas[pa], mas[pb], vels[pa], vels[pb]
        sva, svb = s * va, s * vb
        gap = s * (ma - mb)
        decel = (sva <= 0.0) | (svb <= 0.0)
        # Prior 1..10 bars had pullback deceleration
        decel_prev10 = np.zeros(m, dtype=bool)
        if m > 1:
            cs_d = np.concatenate([[0], np.cumsum(decel.astype(np.int32))])
            idx = np.arange(m)
            lo_idx = np.maximum(0, idx - 10)
            decel_prev10 = (cs_d[idx] - cs_d[lo_idx]) > 0
        prev_decel = np.zeros(m, dtype=bool)
        prev_decel[1:] = decel[:-1]
        gap_reopen = np.zeros(m, dtype=bool)
        if m > 2:
            gap_reopen[2:] = (gap[2:] > gap[1:-1]) & (gap[1:-1] <= gap[:-2])
        ok = (
            np.isfinite(sva) & np.isfinite(svb) & np.isfinite(gap)
            & (sva > 0.0) & (svb > 0.0)
            & decel_prev10 & (prev_decel | gap_reopen)
        )
        fast_turn |= ok
    f1 = valid_a & bb_ok & fast_turn

    # --- F2: Non-cross micro-S re-acceleration ---
    f2 = np.zeros(m, dtype=bool)
    for pa, pb in ((3, 10), (5, 20), (10, 20)):
        ma, mb, va, vb = mas[pa], mas[pb], vels[pa], vels[pb]
        gap_n = np.where(np.isfinite(a) & (a > 0.0), s * (ma - mb) / np.where(a > 0.0, a, 1.0), np.nan)
        sva, svb = s * va, s * vb
        pos12 = (gap_n > 0.0) & (svb > 0.0)
        cs_pos = np.concatenate([[0], np.cumsum(pos12.astype(np.int32))])
        all12 = np.zeros(m, dtype=bool)
        if m >= 12:
            all12[11:] = (cs_pos[12:] - cs_pos[:-12]) == 12
        reopen2 = np.zeros(m, dtype=bool)
        if m > 2:
            reopen2[2:] = (gap_n[2:] > gap_n[1:-1]) & (gap_n[1:-1] > gap_n[:-2])
        # Compression <= 0.68 * prior peak within [t-11 .. t-2] (peak strictly before trough)
        comp = np.zeros(m, dtype=bool)
        cand_idx = np.flatnonzero(valid_a & all12 & reopen2 & (sva > svb) & (svb > 0.0))
        for i in cand_idx:
            win = gap_n[i - 11: i - 1]  # length 10: [i-11 .. i-2]
            if not np.all(np.isfinite(win)):
                continue
            rmax = np.maximum.accumulate(win)
            # Trough at u in [1..9] relative to prior peak rmax[u-1]
            if np.any(win[1:] <= 0.68 * rmax[:-1]):
                comp[i] = True
        f2 |= comp

    # --- F3: Mid rail + fast/mid cross hold 3 bars ---
    f3 = np.zeros(m, dtype=bool)
    mid_ok = {}
    for pc, pd_ in ((20, 35), (35, 50), (35, 60)):
        mc, md, vc, vd = mas[pc], mas[pd_], vels[pc], vels[pd_]
        g_cd = s * (mc - md)
        pos_cd = np.isfinite(g_cd) & (g_cd > 0.0)
        cross_cd = np.zeros(m, dtype=bool)
        cross_cd[1:] = pos_cd[1:] & (~pos_cd[:-1]) & np.isfinite(g_cd[:-1])
        # Crossed within past 25 bars and never death-crossed since
        recent_cross_hold = np.zeros(m, dtype=bool)
        last_cross = -999
        for i in range(m):
            if cross_cd[i]:
                last_cross = i
            if not pos_cd[i]:
                last_cross = -999
            elif i - last_cross <= 25:
                recent_cross_hold[i] = True
        rail = pos_cd & (((s * vc > 0.0) & (s * vd >= -0.01 * a)) | recent_cross_hold)
        mid_ok[pc] = mid_ok.get(pc, np.zeros(m, dtype=bool)) | rail

    for pa, pb in ((3, 5), (5, 10), (5, 20), (10, 20)):
        ma, mb = mas[pa], mas[pb]
        g = s * (ma - mb)
        pos = np.isfinite(g) & (g > 0.0)
        above_a = np.isfinite(ma) & (s * (c - ma) > 0.0)
        hold3 = np.zeros(m, dtype=bool)
        if m > 4:
            hold3[4:] = (
                (~pos[:-4]) & np.isfinite(g[:-4])
                & pos[1:-3] & pos[2:-2] & pos[3:-1] & pos[4:]
                & (g[4:] >= g[3:-1]) & (g[3:-1] >= g[2:-2]) & (g[2:-2] >= g[1:-3])
                & above_a[2:-2] & above_a[3:-1] & above_a[4:]
            )
        # Need at least one mid pair (c, d) with c >= b
        m_sup = np.zeros(m, dtype=bool)
        for pc, arr in mid_ok.items():
            if pc >= pb:
                m_sup |= arr
        f3 |= (valid_a & hold3 & m_sup)

    # --- F4: Prior steep impulse + dip into [MA10, MA35] + reclaim MA5 ---
    f4 = np.zeros(m, dtype=bool)
    m5, m10, m20, m35, m50 = mas[5], mas[10], mas[20], mas[35], mas[50]
    v10, v20 = vels[10], vels[20]
    reclaim5 = (
        np.isfinite(m5) & np.isfinite(m10) & np.isfinite(m20) & np.isfinite(m35) & np.isfinite(m50)
        & (s * (c - m5) > 0.0) & (s * v10 > 0.0) & (s * v20 > 0.0)
        & (s * (c - m50) > -0.3 * a)
    )
    prev_below5 = np.zeros(m, dtype=bool)
    prev_below5[1:] = (s * (c[:-1] - m5[:-1]) <= 0.0) | (s * (adv_p[1:] - m5[1:]) <= 0.0)
    cand4 = np.flatnonzero(valid_a & reclaim5 & prev_below5)
    sc = s * c
    s_v_max = np.maximum(s * v10, s * v20)
    for i in cand4:
        if i < 16:
            continue
        ai = a[i]
        # Past 15 bars [i-15 .. i-1]: max forward run >= 1.6 * A_t and slope >= 0.08 * A_t
        w_sc = sc[i - 15: i]
        rmin = np.minimum.accumulate(w_sc)
        max_push = float(np.max(w_sc - rmin))
        if max_push < 1.6 * ai:
            continue
        if float(np.nanmax(s_v_max[i - 15: i])) < 0.08 * ai:
            continue
        # Dip in [i-6 .. i] touched [MA10, MA35] without breaking MA50
        sl_c50 = s * (c[i - 6: i + 1] - m50[i - 6: i + 1])
        if np.any(sl_c50 <= -0.3 * ai):
            continue
        touched_ma10 = np.any(s * (adv_p[i - 6: i + 1] - m10[i - 6: i + 1]) <= 0.1 * ai)
        held_ma35 = np.all(s * (c[i - 6: i + 1] - m35[i - 6: i + 1]) >= -0.3 * ai)
        if touched_ma10 and held_ma35:
            f4[i] = True

    any_f = f1 | f2 | f3 | f4
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4, "ANY": any_f}


def apply_withdrawal_rules(
    cand_idx: np.ndarray,
    kin: Dict,
    r1: np.ndarray,
    cooldown_bars: int = 12,
) -> Tuple[np.ndarray, np.ndarray]:
    """Apply Rule 2 (ME floor >= 8 ticks) and Rule 1 (12-bar + swamp reset cooldown).

    Returns (me_pass_idx, level1_idx).
    """
    if len(cand_idx) == 0:
        empty = np.empty(0, dtype=np.int64)
        return empty, empty

    tick = kin["tick_size"]
    amp = kin["amp_ticks"][cand_idx]
    zr = kin["zero_range_w20"][cand_idx]
    rticks = r1[cand_idx] / tick
    me_ok = (amp >= 6.0) & (zr <= 0.05) & (rticks >= 8.0) & np.isfinite(amp) & np.isfinite(rticks)
    me_idx = cand_idx[me_ok]
    if len(me_idx) == 0:
        return me_idx, me_idx

    c = kin["c"]
    a = kin["atr60"]
    kept: List[int] = []
    last_i = -10**9
    ref_c = 0.0
    ref_a = 1.0
    for i in me_idx:
        ii = int(i)
        if ii - last_i <= cooldown_bars:
            continue
        if last_i >= 0:
            still_swamp = abs(c[ii] - ref_c) <= 0.8 * ref_a
            max_move = float(np.max(np.abs(c[last_i + 1: ii + 1] - ref_c)))
            had_reset = max_move >= 1.2 * ref_a
            if still_swamp and not had_reset:
                continue
        kept.append(ii)
        last_i = ii
        ref_c = float(c[ii])
        ref_a = float(a[ii])
    return me_idx, np.asarray(kept, dtype=np.int64)


def compute_dual_rulers_for_indices(
    indices: np.ndarray,
    kin: Dict,
    r1: np.ndarray,
    close_ts: np.ndarray,
    direction: int,
) -> Dict[str, np.ndarray]:
    """Compute Y1 (2R/1.5R before -1R within 32b) and Y2 (uncapped runner 64b) pessimistically."""
    n = len(indices)
    m = kin["m"]
    h, l, c, ma20 = kin["h"], kin["l"], kin["c"], kin["mas"][20]
    s = float(direction)

    uncensored = np.zeros(n, dtype=bool)
    max_fwd_ts = np.zeros(n, dtype=np.int64)
    y1_2r = np.zeros(n, dtype=np.int8)
    y1_15r = np.zeros(n, dtype=np.int8)
    r_runner = np.full(n, np.nan, dtype=np.float64)
    runner_bars = np.zeros(n, dtype=np.int16)

    for k_idx, i_raw in enumerate(indices):
        i = int(i_raw)
        if i + 64 >= m:
            continue
        fwd_end_ts = int(close_ts[i + 64])
        if fwd_end_ts >= CUTOFF_TS:
            continue
        ri = float(r1[i])
        if not np.isfinite(ri) or ri <= 0.0:
            continue
        uncensored[k_idx] = True
        max_fwd_ts[k_idx] = fwd_end_ts
        entry = float(c[i])

        # Y1: 32-bar +2R and +1.5R before -1R (pessimistic intrabar stop first)
        sl = entry - s * ri
        tp2 = entry + s * 2.0 * ri
        tp15 = entry + s * 1.5 * ri
        done2 = False
        done15 = False
        for u in range(i + 1, i + 33):
            hit_sl = (l[u] <= sl) if direction == 1 else (h[u] >= sl)
            hit_15 = (h[u] >= tp15) if direction == 1 else (l[u] <= tp15)
            hit_20 = (h[u] >= tp2) if direction == 1 else (l[u] <= tp2)
            if hit_sl:
                done15 = True
                done2 = True
                break
            if not done15 and hit_15:
                y1_15r[k_idx] = 1
                done15 = True
            if not done2 and hit_20:
                y1_2r[k_idx] = 1
                done2 = True
                break

        # Y2: Uncapped 64-bar runner: -1R stop; after >=+1.5R arm BE 0R & close break MA20
        be_armed = False
        exit_r = np.nan
        exit_bar = 64
        for step, u in enumerate(range(i + 1, i + 65), start=1):
            cur_sl = entry if be_armed else sl
            hit_sl = (l[u] <= cur_sl) if direction == 1 else (h[u] >= cur_sl)
            if hit_sl:
                exit_r = 0.0 if be_armed else -1.0
                exit_bar = step
                break
            if be_armed:
                if np.isfinite(ma20[u]) and s * (c[u] - ma20[u]) < 0.0:
                    exit_r = s * (c[u] - entry) / ri
                    exit_bar = step
                    break
            else:
                hit_arm = (h[u] >= tp15) if direction == 1 else (l[u] <= tp15)
                if hit_arm:
                    be_armed = True
        if not np.isfinite(exit_r):
            exit_r = s * (c[i + 64] - entry) / ri
        r_runner[k_idx] = exit_r
        runner_bars[k_idx] = exit_bar

    return {
        "uncensored": uncensored,
        "max_fwd_close_ts": max_fwd_ts,
        "y1_win_2r": y1_2r,
        "y1_win_15r": y1_15r,
        "r_runner_64b": r_runner,
        "runner_hold_bars": runner_bars,
    }


def extract_natural_trend_episodes(
    kin: Dict, is_active: np.ndarray, close_ts: np.ndarray, direction: int, gap_merge: int = 16
) -> List[Tuple[int, int]]:
    """Extract independent pure-price big trend episodes (MFE_64 >= 3.5A & MAE_64 <= 1.5A)."""
    m = kin["m"]
    h, l, c, a = kin["h"], kin["l"], kin["c"], kin["atr60"]
    hits = []
    for i in range(m - 64):
        if not is_active[i] or close_ts[i + 64] >= CUTOFF_TS:
            continue
        ai = a[i]
        if not np.isfinite(ai) or ai <= 0.0:
            continue
        if direction == 1:
            mfe = float(np.max(h[i + 1: i + 65]) - c[i])
            mae = float(c[i] - np.min(l[i + 1: i + 65]))
        else:
            mfe = float(c[i] - np.min(l[i + 1: i + 65]))
            mae = float(np.max(h[i + 1: i + 65]) - c[i])
        if mfe >= 3.5 * ai and mae <= 1.5 * ai:
            hits.append(i)
    if not hits:
        return []
    episodes: List[Tuple[int, int]] = []
    ep_s, ep_e = hits[0], hits[0]
    for idx in hits[1:]:
        if idx - ep_e <= gap_merge:
            ep_e = idx
        else:
            episodes.append((ep_s, ep_e))
            ep_s, ep_e = idx, idx
    episodes.append((ep_s, ep_e))
    return episodes
