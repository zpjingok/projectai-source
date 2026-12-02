r"""Upgraded Rail-Touch, Sequence-Filtered & Three-Methods Relay Good-K Entry Module
(`rail_touch_goodk_v2`, `D-68 / D-72 / D-75 / D-77 / D-78 / D-80 / D-81`).

Preserves `rail_touch_goodk_v1.py` (`03631a3f05a3`) 100% untouched.

Three Targeted Mechanism Upgrades over `v1` (grounded in `11-28 Blueprint` + `Run 255 / Run 256`):
  1. **Blocks Expanding Pullback Counter-Attack (`PBK_9_EXPANDING_VETO`)**:
     Vetoes entries where the pre-trigger pullback accelerated into an expanding counter-candle
     ($b_{\text{cnt}}(j-1) > b_{\text{cnt}}(j-2) \land b_{\text{cnt}}(j-1) \ge 0.40$).
  2. **Blocks Post-Spike Front-MA Hard Desync (`FF4_HARD_DESYNC`) with Triple-MA Sweep Exemption**:
     In `v1`, `u5_pos | u10_pos` let `MA10`'s 10-bar deduction echo pass entries where `MA5` had
     already inverted below `MA10` and was falling ($\sigma\Delta\text{SMA}_5[j] \le 0 \land \sigma(\text{SMA}_5[j] - \text{SMA}_{10}[j]) < 0$),
     which lost `-5.38R` (`140t`, Bucket A `37.86%`) on `P3_FS3_Swing` in `Run 256`.
     In `v2`, that desync trap is blocked UNLESS candle `j` executes a `Run 255` `F3`-style full
     3-MA sweep across `{MA3, MA5, MA10}` with `EMA5` turning positive!
  3. **Integrates Multi-Bar Three-Methods Relay (`RelayBox_3to5B`) with Full Mother-Bar Stop Anchor**:
     Recovers `S-0762 / S-0763` (`4~5` bar relay packages) missed by `v1` / truncated by `trend_k`,
     setting initial stop at the full mother-inclusive `[j - w* + 1 .. j]` extreme $\pm 1\text{ tick}$.

Competing Formulations (`RTG_V2_FORMULATIONS`):
  - `V2_F1_Pocket_CleanSeq`: Upgraded `F1` rail-pocket (for `T2.5` bridge gear) with Desync + ExpandingPB vetoes.
  - `V2_F2_TwoBar_And_Relay_Clean`: Upgraded `F2` two-bar pause-reclaim $\cup$ `RelayBox_3to5B` (for `T3 / CS6` gear)
    with Desync + ExpandingPB vetoes and span-matched mother stop.
  - `V2_F3_ShrunkPullback_Select`: Dedicated Option B high-purity branch (`(V2_F1 | V2_F2) & PBK_2_SHRUNK_EXHAUST & ma3_turn_ok`).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    _rolling_min_3,
    precompute_rail_touch_goodk_context,
    resolve_rail_touch_stop,
)
from quant_lib.regimes.kline_primitives.pullback_goodk_seq_v1 import (
    precompute_pullback_goodk_seq_context,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import (
    compute_atr14,
    compute_ema_causal,
    compute_sma,
)

VERSION_V2 = "2.0.0-rail-touch-goodk-seq-relay"

RTG_V2_F1_POCKET_CLEAN = "V2_F1_Pocket_CleanSeq"
RTG_V2_F2_TWOBAR_RELAY_CLEAN = "V2_F2_TwoBar_And_Relay_Clean"
RTG_V2_F3_SHRUNK_SELECT = "V2_F3_ShrunkPullback_Select"

RTG_V2_FORMULATIONS: Tuple[str, ...] = (
    RTG_V2_F1_POCKET_CLEAN,
    RTG_V2_F2_TWOBAR_RELAY_CLEAN,
    RTG_V2_F3_SHRUNK_SELECT,
)


def precompute_rail_touch_goodk_v2_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    shared_v1_ctx: Optional[Dict[str, Any]] = None,
    shared_seq_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute `rail_touch_goodk_v2` masks & stop lookback spans for both sides."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    v1_ctx = (
        shared_v1_ctx
        if shared_v1_ctx is not None
        else precompute_rail_touch_goodk_context(o_arr, h_arr, l_arr, c_arr)
    )
    seq_ctx = (
        shared_seq_ctx
        if shared_seq_ctx is not None
        else precompute_pullback_goodk_seq_context(o_arr, h_arr, l_arr, c_arr)
    )

    if n < 40:
        eb = np.zeros(n, dtype=bool)
        ei8 = np.full(n, 3, dtype=np.int8)
        return {
            "version": VERSION_V2,
            "n": n,
            "atr14": v1_ctx["atr14"],
            "v1_ctx": v1_ctx,
            "seq_ctx": seq_ctx,
            "by_form": {fm: {1: eb.copy(), -1: eb.copy()} for fm in RTG_V2_FORMULATIONS},
            "stop_span_by_form": {fm: {1: ei8.copy(), -1: ei8.copy()} for fm in RTG_V2_FORMULATIONS},
            "ablations": {},
        }

    p0 = float(c_arr[0])
    o0 = o_arr - p0
    h0 = h_arr - p0
    l0 = l_arr - p0
    c0 = c_arr - p0

    atr14 = v1_ctx["atr14"]
    ma3 = compute_sma(c0, 3)
    ma5 = compute_sma(c0, 5)
    ma10 = compute_sma(c0, 10)
    ma20 = compute_sma(c0, 20)
    ma35 = compute_sma(c0, 35)
    ema5 = compute_ema_causal(c0, 5)

    d_ma5 = np.r_[np.nan, ma5[1:] - ma5[:-1]]
    d_ma20 = np.r_[np.nan, ma20[1:] - ma20[:-1]]
    d_ma35 = np.r_[np.nan, ma35[1:] - ma35[:-1]]
    d_ema5 = np.r_[np.nan, ema5[1:] - ema5[:-1]]

    valid = (
        np.isfinite(atr14)
        & (atr14 > 0.0)
        & np.isfinite(ma3)
        & np.isfinite(ma5)
        & np.isfinite(ma10)
        & np.isfinite(ma20)
        & np.isfinite(ma35)
        & np.isfinite(d_ma5)
        & np.isfinite(d_ma20)
        & np.isfinite(d_ma35)
        & np.isfinite(d_ema5)
    )
    atr_safe = np.where(valid, atr14, np.nan)

    by_form: Dict[str, Dict[int, np.ndarray]] = {fm: {} for fm in RTG_V2_FORMULATIONS}
    stop_span_by_form: Dict[str, Dict[int, np.ndarray]] = {fm: {} for fm in RTG_V2_FORMULATIONS}
    ablations: Dict[str, Dict[int, np.ndarray]] = {
        "Abl_F2_NoDesyncFix": {},
        "Abl_F2_NoExpandingVeto": {},
        "Abl_F2_NoRelayBox": {},
    }

    for sgn in (1, -1):
        sf = float(sgn)
        f1_v1 = v1_ctx["by_form"][RTG_F1_RAIL_POCKET][sgn]
        f2_v1 = v1_ctx["by_form"][RTG_F2_TWOBAR_PAUSE][sgn]
        sd_seq = seq_ctx["by_side"][sgn]

        exp_veto = sd_seq["is_expanding_veto"]
        shrunk_ex = sd_seq["is_shrunk_exhaust"]
        ma3_turn = sd_seq["ma3_turn_ok"]
        relay_hit = sd_seq["relay_3to5b_hit"]
        relay_span = sd_seq["relay_span"]

        adv_ext = l0 if sgn == 1 else h0
        u5_pos = (sf * d_ma5) > 0.0
        g5_10_nonneg = (sf * (ma5 - ma10)) >= 0.0
        # Run 255 F3-style triple-MA full sweep exemption when raw SMA5 lags
        ema5_pos = (sf * d_ema5 / atr_safe) > 0.05
        swept_3ma = (
            (sf * (adv_ext - ma3) <= 0.0)
            & (sf * (adv_ext - ma5) <= 0.0)
            & (sf * (adv_ext - ma10) <= 0.0)
            & (sf * (c0 - ma3) > 0.0)
            & (sf * (c0 - ma5) > 0.0)
            & (sf * (c0 - ma10) > 0.0)
            & ((sf * (c0 - o0) / atr_safe) >= 0.50)
            & ema5_pos
        )
        front_sync_ok = u5_pos | g5_10_nonneg | swept_3ma

        # RelayBox on active 20-35 rail support
        min3_ext_20_atr = _rolling_min_3(sf * (adv_ext - ma20)) / atr_safe
        d20_atr = sf * (c0 - ma20) / atr_safe
        relay_on_rail = (
            valid
            & relay_hit
            & ((sf * d_ma20) > 0.0)
            & ((sf * d_ma35) > 0.0)
            & ((sf * (ma10 - ma20)) > 0.0)
            & (min3_ext_20_atr >= -0.35)
            & (sf * (c0 - ma5) > 0.0)
            & (sf * (c0 - ma10) > 0.0)
            & (d20_atr > 0.0)
            & (d20_atr <= 2.60)
            & front_sync_ok
        )

        v2_f1 = f1_v1 & (~exp_veto) & front_sync_ok
        v2_f2 = ((f2_v1 & (~exp_veto) & front_sync_ok) | relay_on_rail)
        v2_f3_shrunk = (v2_f1 | v2_f2) & shrunk_ex & ma3_turn

        span_f1 = np.full(n, 3, dtype=np.int8)
        span_f2 = np.where(relay_on_rail & (~f2_v1), np.maximum(relay_span, 3), 2).astype(np.int8)
        # If BOTH relay_on_rail and f2_v1 fire on a multi-bar mother box, preserve mother stop anchor!
        span_f2 = np.where(relay_on_rail, np.maximum(relay_span, span_f2), span_f2).astype(np.int8)
        span_f3 = np.where(v2_f1, 3, span_f2).astype(np.int8)

        by_form[RTG_V2_F1_POCKET_CLEAN][sgn] = v2_f1
        by_form[RTG_V2_F2_TWOBAR_RELAY_CLEAN][sgn] = v2_f2
        by_form[RTG_V2_F3_SHRUNK_SELECT][sgn] = v2_f3_shrunk

        stop_span_by_form[RTG_V2_F1_POCKET_CLEAN][sgn] = span_f1
        stop_span_by_form[RTG_V2_F2_TWOBAR_RELAY_CLEAN][sgn] = span_f2
        stop_span_by_form[RTG_V2_F3_SHRUNK_SELECT][sgn] = span_f3

        ablations["Abl_F2_NoDesyncFix"][sgn] = (f2_v1 & (~exp_veto)) | relay_on_rail
        ablations["Abl_F2_NoExpandingVeto"][sgn] = (f2_v1 & front_sync_ok) | relay_on_rail
        ablations["Abl_F2_NoRelayBox"][sgn] = f2_v1 & (~exp_veto) & front_sync_ok

    return {
        "version": VERSION_V2,
        "n": n,
        "atr14": atr14,
        "v1_ctx": v1_ctx,
        "seq_ctx": seq_ctx,
        "by_form": by_form,
        "stop_span_by_form": stop_span_by_form,
        "ablations": ablations,
    }


def scan_rail_touch_goodk_v2_entries(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    tick: float,
    *,
    formulation: str = RTG_V2_F2_TWOBAR_RELAY_CLEAN,
    min_j: int = 36,
    cooldown_bars: int = 3,
    min_stop_ticks: float = 8.0,
    max_risk_atr: float = 3.5,
    shared_rtg_v2_ctx: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Scan causal `rail_touch_goodk_v2` entries (`V2_F1 / V2_F2 / V2_F3` or ablation key)."""
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    ctx = (
        shared_rtg_v2_ctx
        if shared_rtg_v2_ctx is not None
        else precompute_rail_touch_goodk_v2_context(o, h_arr, l_arr, c_arr)
    )
    if formulation in ctx["by_form"]:
        mask_by_sd = ctx["by_form"][formulation]
        span_by_sd = ctx["stop_span_by_form"][formulation]
    elif formulation in ctx["ablations"]:
        mask_by_sd = ctx["ablations"][formulation]
        span_by_sd = ctx["stop_span_by_form"][RTG_V2_F2_TWOBAR_RELAY_CLEAN]
    else:
        raise ValueError(f"Unknown v2 formulation {formulation!r}")

    atr14 = ctx["atr14"]
    events: List[Dict[str, Any]] = []
    start_j = max(5, int(min_j))
    cd = max(1, int(cooldown_bars))

    for sgn in (1, -1):
        mask = mask_by_sd[sgn]
        spans = span_by_sd[sgn]
        pbk_arr = ctx["seq_ctx"]["by_side"][sgn]["pbk_state"]
        idx_hits = np.flatnonzero(mask[start_j:]) + start_j
        last_j = -999999
        for j_raw in idx_hits:
            j = int(j_raw)
            if j - last_j < cd:
                continue
            lb = int(spans[j])
            sl_p, rk, ok_sl = resolve_rail_touch_stop(
                h_arr, l_arr, c_arr, atr14, j, sgn, float(tick),
                lookback_bars=lb, min_stop_ticks=min_stop_ticks, max_risk_atr=max_risk_atr,
            )
            if not ok_sl:
                continue
            last_j = j
            events.append({
                "j": j,
                "side": sgn,
                "formulation": formulation,
                "trig_kind": f"{formulation}:w{lb}",
                "pbk_state": int(pbk_arr[j]),
                "stop_span": lb,
                "scale_f": 10,
                "scale_m": 20,
                "entry_price": float(c_arr[j]),
                "sl_price": float(sl_p),
                "risk_denom": float(rk),
                "stop_ticks": float(rk / float(tick)),
            })

    events.sort(key=lambda d: (int(d["j"]), -int(d["side"])))
    return events
