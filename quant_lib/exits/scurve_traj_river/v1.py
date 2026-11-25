"""S-Curve dynamic post-entry trajectory invalidation & timeframe-routed river exit (`v1`).

Decoupled exit module for locked Run 196 V2 S-Curve entries (`D-72 / D-75 / D-77`):
  1. `E1_MidBreak`: pre-BE early exit when carrier midline `MA_m` slope flips <= 0.
  2. `E2_StallKill`: scale-adaptive (`~0.5f..0.6f`: 3 bars on 5-10-20, 5 bars on 10-20-35)
     exit if price never broke S1 peak and remains `< +0.20R`.
  3. `E3_PeakRejectTight`: tighten stop to entry-bar floor (rather than blind market dump)
     when post-entry bars touch S1 peak (`>= +0.50R`) and stall with rejection.
  4. `E4a_CR_SmallTF_Ratchet` / `E4b_CR_SmallTF_CloseTP`: active ONLY on small timeframes
     (`5m..30m`) under causal `counter_river_headwind` when hitting overhead falling `MA120`
     with rejection or firing `Parabolic Danger-K`; `60m..2d` CR bottom-reversals stay untouched.
  5. Combinations `C1_EarlyInv`, `C2_FullTrajRatchet`, `C3_FullTrajCloseTP`.

Hard compliance:
  - Strictly causal (bars <= t only); continuous OHLC bar sequence (D-75, zero calendar cuts).
  - Exact affine mirror symmetry (`P' = K - P`) via `p0 = float(c[0])` shifted comparisons.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any

import numpy as np

from quant_lib.exits.parabolic_danger_k import v1 as pdk

VERSION = "1.0.0-str"
SMALL_CR_TFS: frozenset[str] = frozenset(("5m", "10m", "15m", "30m"))

EXIT_POLICIES: tuple[str, ...] = (
    "Base",
    "E1_MidBreak",
    "E2_StallKill",
    "E3_PeakRejectTight",
    "E4a_CR_SmallTF_Ratchet",
    "E4b_CR_SmallTF_CloseTP",
    "C1_EarlyInv",
    "C2_FullTrajRatchet",
    "C3_FullTrajCloseTP",
)


def compute_counter_river_mask(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
) -> np.ndarray:
    """Causal mirror-invariant `counter_river_headwind` mask matching `core_v1.compute_macro_river_state`."""
    _ = o
    n = len(c)
    mask = np.zeros(n, dtype=bool)
    if n < 300:
        return mask

    p0 = float(c[0])
    s = float(side)
    c0 = c.astype(np.float64) - p0
    atr = pdk.compute_atr14(h.astype(np.float64) - p0, l.astype(np.float64) - p0, c0)

    m20 = s * pdk.compute_sma(c0, 20)
    m35 = s * pdk.compute_sma(c0, 35)
    m120 = s * pdk.compute_sma(c0, 120)
    m168 = s * pdk.compute_sma(c0, 168)
    m300 = s * pdk.compute_sma(c0, 300)

    s120 = np.zeros(n, dtype=np.float64)
    valid_s120 = (
        np.isfinite(m120[3:])
        & np.isfinite(m120[:-3])
        & np.isfinite(atr[3:])
        & (atr[3:] > 0.0)
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        s120_slice = (m120[3:] - m120[:-3]) / np.where(atr[3:] > 0.0, atr[3:], np.nan)
    s120[3:] = np.where(valid_s120, s120_slice, 0.0)

    valid = (
        (np.arange(n) >= 60)
        & np.isfinite(atr)
        & (atr > 0.0)
        & np.isfinite(m20)
        & np.isfinite(m35)
        & np.isfinite(m120)
        & np.isfinite(m168)
        & np.isfinite(m300)
    )
    pro_order = (m120 > m168) & (m168 > m300)
    con_order = (m120 < m168) & (m168 < m300)
    above_river = (m20 > m120) & (m35 > m168)
    below_river = (m20 < m120) | (m35 < m168)

    is_pro = pro_order & above_river & (s120 >= -0.02)
    mask[valid] = (~is_pro[valid]) & con_order[valid] & below_river[valid] & (s120[valid] <= 0.02)
    return mask


def precompute_exit_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    *,
    tick: float = 0.0,
    f: int = 5,
    m: int = 10,
    cr_mask: np.ndarray | None = None,
    dk_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    """Precompute drift-free mirror-invariant directional arrays & river/danger-K masks."""
    _ = f
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side}")

    o_f = o.astype(np.float64)
    h_f = h.astype(np.float64)
    l_f = l.astype(np.float64)
    c_f = c.astype(np.float64)
    p0 = float(c_f[0]) if len(c_f) > 0 else 0.0
    s = float(side)

    if side == 1:
        o_mir, h_mir, l_mir, c_mir = o_f, h_f, l_f, c_f
        o0_m, h0_m, l0_m, c0_m = o_f - p0, h_f - p0, l_f - p0, c_f - p0
    else:
        o_mir, h_mir, l_mir, c_mir = -o_f, -l_f, -h_f, -c_f
        o0_m, h0_m, l0_m, c0_m = p0 - o_f, p0 - l_f, p0 - h_f, p0 - c_f

    atr14 = pdk.compute_atr14(h0_m, l0_m, c0_m)
    atr_eff = pdk.compute_atr_eff(h0_m, l0_m, c0_m)
    ma_m0 = pdk.compute_sma(c0_m, int(m))
    m120_0 = pdk.compute_sma(c0_m, 120)

    vm_m = np.full(len(c_f), np.nan, dtype=np.float64)
    if len(c_f) > 1:
        with np.errstate(divide="ignore", invalid="ignore"):
            vm_m[1:] = (ma_m0[1:] - ma_m0[:-1]) / np.where(atr14[1:] > 0.0, atr14[1:], np.nan)

    cr_m = cr_mask if cr_mask is not None else compute_counter_river_mask(o_f, h_f, l_f, c_f, side)
    dk_m = dk_mask if dk_mask is not None else pdk.scan_mask(
        o_f, h_f, l_f, c_f, side, tick=tick, variant="F1_ElasticSnapback", min_j=0
    )

    return {
        "side": int(side),
        "p0": p0,
        "m": int(m),
        "o_mir": o_mir,
        "h_mir": h_mir,
        "l_mir": l_mir,
        "c_mir": c_mir,
        "o0_m": o0_m,
        "h0_m": h0_m,
        "l0_m": l0_m,
        "c0_m": c0_m,
        "atr14": atr14,
        "atr_eff": atr_eff,
        "vm_m": vm_m,
        "m120_0": m120_0,
        "cr_mask": cr_m,
        "dk_mask": dk_m,
    }


def simulate_traj_river_exit_causal(
    ectx: dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    s1_peak_raw: float,
    cost_info: dict[str, float],
    times_c: np.ndarray,
    *,
    tf: str = "60m",
    scale_f: int = 5,
    base_exit_mode: str = "Wait3R_No48",
    policy: str = "Base",
) -> dict[str, Any]:
    """Strictly causal dynamic trajectory & timeframe-routed river exit simulator."""
    if policy not in EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy}; expected one of {EXIT_POLICIES}")

    o_mir = ectx["o_mir"]
    h_mir = ectx["h_mir"]
    l_mir = ectx["l_mir"]
    c_mir = ectx["c_mir"]
    o0_m = ectx["o0_m"]
    h0_m = ectx["h0_m"]
    l0_m = ectx["l0_m"]
    c0_m = ectx["c0_m"]
    atr_eff = ectx["atr_eff"]
    vm_m = ectx["vm_m"]
    m120_0 = ectx["m120_0"]
    dk_mask = ectx["dk_mask"]
    cr_mask = ectx["cr_mask"]
    p0 = float(ectx["p0"])

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    entry_p = float(c_mir[j_entry])
    entry_p0 = float(c0_m[j_entry])
    entry_low0 = float(l0_m[j_entry])
    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else 1.0

    sl_p = float(sl_price) if side == 1 else -float(sl_price)
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)
    s1_peak0 = (float(s1_peak_raw) - p0) if side == 1 else (p0 - float(s1_peak_raw))

    use_stepbe = base_exit_mode == "StepBE_No48"
    use_chandelier = base_exit_mode in ("StepBE_No48", "Wait3R_No48")

    use_e1 = policy in ("E1_MidBreak", "C1_EarlyInv", "C2_FullTrajRatchet", "C3_FullTrajCloseTP")
    use_e2 = policy in ("E2_StallKill", "C1_EarlyInv", "C2_FullTrajRatchet", "C3_FullTrajCloseTP")
    use_e3 = policy in ("E3_PeakRejectTight", "C1_EarlyInv", "C2_FullTrajRatchet", "C3_FullTrajCloseTP")
    use_e4a = policy in ("E4a_CR_SmallTF_Ratchet", "C2_FullTrajRatchet")
    use_e4b = policy in ("E4b_CR_SmallTF_CloseTP", "C3_FullTrajCloseTP")

    k_wait = 3 if int(scale_f) <= 5 else 5
    is_cr_smalltf = (tf in SMALL_CR_TFS) and bool(cr_mask[j_entry])

    best_fav = 0.0
    max_h0_since = -1e18
    final_p = entry_p
    final_i = j_entry
    be_i: int | None = None
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om = float(o_mir[cur_i])
        hm = float(h_mir[cur_i])
        lm = float(l_mir[cur_i])
        cm = float(c_mir[cur_i])

        om0 = float(o0_m[cur_i])
        hm0 = float(h0_m[cur_i])
        lm0 = float(l0_m[cur_i])
        cm0 = float(c0_m[cur_i])
        at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = (hm0 - entry_p0) if policy != "Base" else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav
        if hm0 > max_h0_since:
            max_h0_since = hm0
        final_p, final_i = cm, cur_i

        # Baseline StepBE (when base_exit_mode == StepBE_No48)
        if use_stepbe:
            if best_fav >= 2.0 * r_denom:
                if be_net > sl_p:
                    sl_p = be_net
                    if be_i is None:
                        be_i = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = entry_p - 0.35 * r_denom
                if cand_half > sl_p:
                    sl_p = cand_half

        # Baseline 3.0 ATR chandelier once MFE >= 3.0R
        if use_chandelier and best_fav >= 3.0 * r_denom:
            cand_sl = (entry_p + best_fav) - 3.0 * at_cur
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        if policy == "Base":
            continue

        bars_since = cur_i - j_entry
        rng0 = max(hm0 - lm0, 1e-12)
        wick0 = hm0 - max(om0, cm0)

        # E4b: Small-TF Counter-River Profit Take
        if use_e4b and is_cr_smalltf:
            m120_v = float(m120_0[cur_i])
            hit_m120_reject = math.isfinite(m120_v) and (hm0 >= m120_v) and ((wick0 / rng0 >= 0.40) or (cm0 < om0))
            cr_reject = bool(dk_mask[cur_i]) or hit_m120_reject
            if cr_reject and best_fav >= 1.5 * r_denom and (cm0 - entry_p0) >= 0.50 * r_denom:
                final_p, final_i, reason = cm, cur_i, "cr_smalltf_tp"
                break

        # E1: Pre-BE carrier midline reversal
        if use_e1 and be_i is None and best_fav < 1.5 * r_denom:
            vm_cur = float(vm_m[cur_i])
            if math.isfinite(vm_cur) and vm_cur <= 0.0:
                final_p, final_i, reason = cm, cur_i, "traj_mid_break"
                break

        # E2: Scale-adaptive stall kill (~0.5f..0.6f)
        if use_e2 and bars_since == k_wait:
            if max_h0_since <= s1_peak0 and (cm0 - entry_p0) < 0.20 * r_denom:
                final_p, final_i, reason = cm, cur_i, "traj_stall_kill"
                break

        # E3: Peak stall stop tightening (to entry-bar floor, zero market dump)
        if use_e3 and be_i is None and (1 <= bars_since <= int(scale_f)):
            if (
                best_fav >= 0.50 * r_denom
                and max_h0_since >= (s1_peak0 - 0.25 * at_cur)
                and cm0 <= s1_peak0
            ):
                prev_body0 = float(c0_m[cur_i - 1]) - float(o0_m[cur_i - 1])
                shrinking_bull = (bars_since >= 2) and ((cm0 - om0) > 0.0) and ((cm0 - om0) < prev_body0)
                if (wick0 / rng0 >= 0.35) or (cm0 < om0) or shrinking_bull:
                    cand_sl0 = min(entry_low0 - tick, cm0 - 2.0 * tick)
                    cand_e3 = entry_p + (cand_sl0 - entry_p0)
                    if cand_e3 > sl_p and cand_e3 < cm:
                        sl_p = cand_e3

        # E4a: Small-TF Counter-River Ratchet Lock
        if use_e4a and is_cr_smalltf:
            m120_v = float(m120_0[cur_i])
            hit_m120_reject = math.isfinite(m120_v) and (hm0 >= m120_v) and ((wick0 / rng0 >= 0.40) or (cm0 < om0))
            cr_reject = bool(dk_mask[cur_i]) or hit_m120_reject
            if cr_reject and best_fav >= 1.2 * r_denom:
                cand_e4a = max(be_net, entry_p + (lm0 - 2.0 * tick - entry_p0))
                if cand_e4a > sl_p:
                    sl_p = cand_e4a
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

    gross_r = (final_p - entry_p) / r_denom
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    c_d57_r = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"]) / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
    }
