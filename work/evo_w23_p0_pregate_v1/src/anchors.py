"""Pure-algebraic synthetic prototype anchors, destructive decoy anchors, and causal/order probes
(pure Python 3.9+ stdlib, ZERO bytes read from strategy-research-v2/).

Each surviving pool (arc_observe, sprint_observe) gets:
- 24 deterministic pure-algebraic prototype anchors (12 parameterized long curves + 12 exact
  positive-domain additive-mirrored short curves), ALL verified to satisfy exact t0 protocol invariants.
- 24 deterministic destructive decoy anchors (12 long + 12 additive-mirrored short) representing
  noise-spike whipsaw / reverse rail breakdown / sawtooth fake sprint / tangled reverse rails.
- Raw-OHLC identical-M0-and-M1_unordered vs order-reversed-M1/Axis-4 counterexample pair.
- Future-path tampering variants (limit-up rally, limit-down crash, 50% halving whipsaw).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import PRICE_SCALE
from .exact_math import (
    additive_mirror_ohlc_int,
    make_causal_prefix_slice,
    scale_ohlc_series_exact,
)
from .five_axis import extract_causal_event_record

# Reference theta_r10 strictly in the middle of W23-G0 2017..2023 range (~0.258..0.271)
SYNTHETIC_SPRINT_THETA: Tuple[int, int] = (27, 100)


def _pair_with_exact_mirror(
    o_f: Sequence[float],
    h_f: Sequence[float],
    l_f: Sequence[float],
    c_f: Sequence[float],
    *,
    anchor_id: str,
    pool_name: str,
    kind: str,
    theta_exact: Optional[Tuple[int, int]] = None,
) -> List[Dict[str, Any]]:
    """Scale OHLC to exact ints, create exact positive-domain additive-mirrored short twin, and extract <= t0."""
    oi, hi, li, ci, _ = scale_ohlc_series_exact(o_f, h_f, l_f, c_f, price_scale=PRICE_SCALE)
    t0 = len(ci) - 1

    # Choose M strictly above max(H) + min(L) so mirrored L' = M - H > 0 for every bar
    m_sum = max(hi) + min(li) + 1000 * PRICE_SCALE
    mo, mh, ml, mc, m_ok = additive_mirror_ohlc_int(oi, hi, li, ci, m_sum)
    if not all(m_ok):
        raise ValueError(f"MIRROR_NON_POSITIVE:{anchor_id}")

    pref_l = make_causal_prefix_slice(oi, hi, li, ci, None, t0)
    pref_s = make_causal_prefix_slice(mo, mh, ml, mc, None, t0)

    rec_l = extract_causal_event_record(pref_l, side=1, pool_name=pool_name, theta_exact=theta_exact)
    rec_s = extract_causal_event_record(pref_s, side=-1, pool_name=pool_name, theta_exact=theta_exact)
    rec_l["anchor_id"] = f"{anchor_id}_long"
    rec_l["anchor_kind"] = kind
    rec_s["anchor_id"] = f"{anchor_id}_short"
    rec_s["anchor_kind"] = kind
    return [rec_l, rec_s]


def _make_arc_prototype_ohlc(idx: int) -> Tuple[List[float], List[float], List[float], List[float]]:
    """Parameterized smooth parabolic deceleration-to-acceleration arc (long, length=120, t0=119).

    Guarantees at t0=119: d20 <= 0 and 3+ consecutive positive a20 > 0, smooth fan deceleration.
    """
    n = 120
    # Vary decline steepness, quadratic curvature, and bar volatility across 12 algebraic prototypes
    k_down = 1.40 + 0.08 * (idx % 4)
    k_curve = 0.065 + 0.008 * (idx // 4)
    half_rng = 2.0 + 0.15 * (idx % 3)

    c: List[float] = []
    px = 1000.0
    for i in range(n):
        if i == 0:
            c.append(round(px, 2))
            continue
        if i <= 60:
            # Calm gentle drift / base
            dc = 0.10 if (i % 2 == 0) else -0.05
        elif i <= 101:
            # Steady pullback decline
            dc = -k_down
        else:
            # Smooth quadratic deceleration & gentle lift-off (u = 1..18)
            u = i - 101
            dc = -k_down + k_curve * (u * 1.65)
        px = round(px + dc, 2)
        c.append(px)

    o = [c[0]] + [c[i - 1] for i in range(1, n)]
    h = [round(max(o[i], c[i]) + half_rng, 2) for i in range(n)]
    lo = [round(min(o[i], c[i]) - half_rng, 2) for i in range(n)]
    return o, h, lo, c


def _make_arc_decoy_ohlc(idx: int) -> Tuple[List[float], List[float], List[float], List[float]]:
    """Destructive decoys for arc_observe (6 single-bar noise spikes + 6 accelerating reverse collapses)."""
    n = 120
    c: List[float] = []
    px = 2000.0
    if idx < 6:
        # Type A: Violent crash + huge erratic single-bar noise whipsaw spike
        amp = 28.0 + 4.0 * idx
        for i in range(n):
            if i == 0:
                c.append(round(px, 2))
                continue
            if i <= 85:
                dc = 0.25 if (i % 2 == 0) else -0.25
            elif i < 118:
                dc = -9.5 - 0.5 * idx
            elif i == 118:
                dc = -amp
            else:
                # Single-bar massive erratic dead-cat noise spike
                dc = amp * 2.2
            px = round(px + dc, 2)
            c.append(px)
        o = [c[0]] + [c[i - 1] for i in range(1, n)]
        h = [round(max(o[i], c[i]) + (3.0 if i < 110 else 18.0 + idx), 2) for i in range(n)]
        lo = [round(min(o[i], c[i]) - (3.0 if i < 110 else 18.0 + idx), 2) for i in range(n)]
    else:
        # Type B: Accelerating reverse rail breakdown (steepening downward collapse into t0)
        j_idx = idx - 6
        for i in range(n):
            if i == 0:
                c.append(round(px, 2))
                continue
            if i <= 75:
                dc = 0.20
            else:
                u = i - 75
                dc = -(0.6 + 0.12 * j_idx) * (1.0 + 0.22 * u)
            px = round(px + dc, 2)
            c.append(px)
        o = [c[0]] + [c[i - 1] for i in range(1, n)]
        h = [round(max(o[i], c[i]) + 2.0, 2) for i in range(n)]
        lo = [round(min(o[i], c[i]) - 2.0, 2) for i in range(n)]
    return o, h, lo, c


def _make_sprint_prototype_ohlc(idx: int) -> Tuple[List[float], List[float], List[float], List[float]]:
    """Parameterized low-vol coiled buildup breaking out past theta_r10 with expanding g (long, n=120, t0=119)."""
    n = 120
    base_drift = 0.32 + 0.03 * (idx % 4)
    coil_drift = 0.12 + 0.02 * (idx // 4)
    jump = 14.0 + 1.1 * (idx % 4) + 0.8 * (idx // 4)
    half_rng = 1.6 + 0.12 * (idx % 3)

    c: List[float] = []
    px = 1000.0
    for i in range(n):
        if i == 0:
            c.append(round(px, 2))
            continue
        if i <= 82:
            dc = base_drift
        elif i <= 114:
            dc = coil_drift
        elif i <= 118:
            dc = coil_drift + 0.18
        else:
            dc = jump
        px = round(px + dc, 2)
        c.append(px)

    o = [c[0]] + [c[i - 1] for i in range(1, n)]
    h = [round(max(o[i], c[i]) + half_rng, 2) for i in range(n)]
    lo = [round(min(o[i], c[i]) - half_rng, 2) for i in range(n)]
    return o, h, lo, c


def _make_sprint_decoy_ohlc(idx: int) -> Tuple[List[float], List[float], List[float], List[float]]:
    """Destructive decoys for sprint_observe (6 high-vol sawtooth fake sprints + 6 reversed tangled rails)."""
    n = 120
    c: List[float] = []
    px = 2000.0
    if idx < 6:
        # Type A: High-volatility sawtooth fake sprint collapsing alignment and reversing early momentum
        amp = 24.0 + 3.0 * idx
        for i in range(n):
            if i == 0:
                c.append(round(px, 2))
                continue
            if i <= 65:
                dc = 0.15
            elif i < 119:
                dc = amp if (i % 2 == 0) else -(amp + 2.5)
            else:
                dc = -amp * 1.8
            px = round(px + dc, 2)
            c.append(px)
        o = [c[0]] + [c[i - 1] for i in range(1, n)]
        h = [round(max(o[i], c[i]) + 2.0, 2) for i in range(n)]
        lo = [round(min(o[i], c[i]) - 2.0, 2) for i in range(n)]
    else:
        # Type B: Deep reversed/tangled downtrend with fake violent downward break
        j_idx = idx - 6
        for i in range(n):
            if i == 0:
                c.append(round(px, 2))
                continue
            if i <= 60:
                dc = -0.20
            else:
                u = i - 60
                dc = -(4.5 + 0.5 * j_idx) - 0.10 * u
            px = round(px + dc, 2)
            c.append(px)
        o = [c[0]] + [c[i - 1] for i in range(1, n)]
        h = [round(max(o[i], c[i]) + 1.5, 2) for i in range(n)]
        lo = [round(min(o[i], c[i]) - 1.5, 2) for i in range(n)]
    return o, h, lo, c


def generate_pool_synthetic_anchors(pool_name: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return (24 prototype records, 24 destructive decoy records) for the specified surviving pool."""
    protos: List[Dict[str, Any]] = []
    decoys: List[Dict[str, Any]] = []
    if pool_name == "arc_observe":
        for idx in range(12):
            o, h, lo, c = _make_arc_prototype_ohlc(idx)
            pair = _pair_with_exact_mirror(o, h, lo, c, anchor_id=f"arc_proto_{idx:02d}", pool_name="arc_observe", kind="prototype")
            for rec in pair:
                if not rec["protocol_invariant_ok"]:
                    raise RuntimeError(f"SYN_ARC_PROTO_INVARIANT_FAIL:{rec['anchor_id']}")
            protos.extend(pair)
        for idx in range(12):
            o, h, lo, c = _make_arc_decoy_ohlc(idx)
            pair = _pair_with_exact_mirror(o, h, lo, c, anchor_id=f"arc_decoy_{idx:02d}", pool_name="arc_observe", kind="decoy")
            decoys.extend(pair)
    elif pool_name == "sprint_observe":
        for idx in range(12):
            o, h, lo, c = _make_sprint_prototype_ohlc(idx)
            pair = _pair_with_exact_mirror(
                o, h, lo, c,
                anchor_id=f"sprint_proto_{idx:02d}",
                pool_name="sprint_observe",
                kind="prototype",
                theta_exact=SYNTHETIC_SPRINT_THETA,
            )
            for rec in pair:
                if not rec["protocol_invariant_ok"]:
                    raise RuntimeError(f"SYN_SPRINT_PROTO_INVARIANT_FAIL:{rec['anchor_id']}")
            protos.extend(pair)
        for idx in range(12):
            o, h, lo, c = _make_sprint_decoy_ohlc(idx)
            pair = _pair_with_exact_mirror(
                o, h, lo, c,
                anchor_id=f"sprint_decoy_{idx:02d}",
                pool_name="sprint_observe",
                kind="decoy",
                theta_exact=SYNTHETIC_SPRINT_THETA,
            )
            decoys.extend(pair)
    else:
        raise ValueError(f"UNSUPPORTED_POOL:{pool_name}")
    return protos, decoys


def generate_order_reversal_ohlc_pair() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Construct two full 300-bar raw-OHLC paths (t0=299) with:
    - IDENTICAL M0 (0.0 diff across v1_q, v1_b, disp_1, disp_4, disp_16)
    - IDENTICAL t0 cross-section and M1_unordered (0.0 diff across all 44 features)
    - STRICTLY DISTINCT M1 & Axis-4 chronological ordering (pullback touch before vs after fast_turn_pos,
      different trough age, opposite sign half_diff_bar_range_norm).

    Construction:
    - Identical O and C on all 300 bars; smooth gentle turnaround so fast_turn_pos happens at bar 279 (age 20).
    - Bar 271 (early half, age 28, BEFORE bar 279, outside ATR14 [286..299]) and Bar 284 (late half, age 15,
      AFTER bar 279, STILL outside ATR14 [286..299]) swap their exact (H, L) wick excursion touching MA20.
    - Because ATR60 [240..299], ATR240 [60..299], and win32 [268..299] contain BOTH bars 271 and 284,
      all TR sums, unordered window stats, and cross-sectional MAs are bit-for-bit identical!
    """
    n = 300
    t0 = 299
    c: List[float] = []
    px = 1000.0
    for i in range(n):
        if i == 0:
            c.append(round(px, 2))
        elif i < 267:
            px = round(px + 1.0, 2)
            c.append(px)
        elif i == 267:
            # Single pre-window spike so d10(277) = C[277] - C[267] <= 0 while d10(278) = C[278] - C[268] > 0
            c.append(round(px + 25.0, 2))
        elif i == 268:
            px = round(px + 6.0, 2)
            c.append(px)
        else:
            px = round(px + 1.5, 2)
            c.append(px)

    o = [c[0]] + [c[i - 1] for i in range(1, n)]
    # Narrow baseline bars (always strictly above MA10 > MA20 > MA35 throughout [268..299])
    h_base = [round(max(o[i], c[i]) + 0.3, 2) for i in range(n)]
    l_base = [round(min(o[i], c[i]) - 0.3, 2) for i in range(n)]

    j_early = 271  # age 28 (early half [268..283], BEFORE fast_turn_pos at bar 278)
    j_late = 284   # age 15 (late half [284..299], AFTER fast_turn_pos at bar 278, BEFORE ATR14 [286..299])

    h_a, l_a = list(h_base), list(l_base)
    h_b, l_b = list(h_base), list(l_base)

    # Identical normal TR (2.10) and identical deep-wick TR (60.00) swapped between j_early and j_late
    # Both bars have identical |c[j] - c[j-1]| = 1.50 and o[j] = c[j-1], so prevC lies strictly inside [L, H]
    target_norm_tr = 2.10
    target_deep_tr = 60.00

    def _set_exact_tr(h_arr: List[float], l_arr: List[float], idx: int, target_tr: float, down_bias: float) -> None:
        low_v = round(min(o[idx], c[idx]) - down_bias, 2)
        high_v = round(low_v + target_tr, 2)
        if high_v < max(o[idx], c[idx]):
            high_v = round(max(o[idx], c[idx]) + 0.3, 2)
            low_v = round(high_v - target_tr, 2)
        l_arr[idx] = low_v
        h_arr[idx] = high_v

    _set_exact_tr(h_a, l_a, j_early, target_deep_tr, 45.0)
    _set_exact_tr(h_a, l_a, j_late, target_norm_tr, 0.3)

    _set_exact_tr(h_b, l_b, j_early, target_norm_tr, 0.3)
    _set_exact_tr(h_b, l_b, j_late, target_deep_tr, 45.0)

    oa, ha, la, ca, _ = scale_ohlc_series_exact(o, h_a, l_a, c, price_scale=PRICE_SCALE)
    ob, hb, lb, cb, _ = scale_ohlc_series_exact(o, h_b, l_b, c, price_scale=PRICE_SCALE)

    rec_a = extract_causal_event_record(
        make_causal_prefix_slice(oa, ha, la, ca, None, t0), side=1, pool_name="arc_observe"
    )
    rec_b = extract_causal_event_record(
        make_causal_prefix_slice(ob, hb, lb, cb, None, t0), side=1, pool_name="arc_observe"
    )
    return rec_a, rec_b


def build_future_tampered_series(
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    t0_idx: int,
    variant: str,
) -> Tuple[List[int], List[int], List[int], List[int]]:
    """Keep bars[:t0_idx + 1] identical and replace bars[t0_idx + 1 .. t0_idx + 36] with extreme future paths."""
    o_out = list(o_int[: t0_idx + 1])
    h_out = list(h_int[: t0_idx + 1])
    l_out = list(l_int[: t0_idx + 1])
    c_out = list(c_int[: t0_idx + 1])
    last_c = c_out[-1]
    for step in range(1, 37):
        if variant == "limit_up_rally":
            nxt_c = int(last_c * 1.07)
            nxt_h = int(nxt_c * 1.02)
            nxt_l = min(last_c, nxt_c)
        elif variant == "limit_down_crash":
            nxt_c = max(PRICE_SCALE, int(last_c * 0.93))
            nxt_h = max(last_c, nxt_c)
            nxt_l = max(PRICE_SCALE, int(nxt_c * 0.98))
        elif variant == "halving_whipsaw":
            nxt_c = max(PRICE_SCALE, int(c_out[t0_idx] * (0.50 if step % 2 == 1 else 1.45)))
            nxt_h = max(last_c, nxt_c) + 50 * PRICE_SCALE
            nxt_l = max(PRICE_SCALE, min(last_c, nxt_c) - 50 * PRICE_SCALE)
        else:
            raise ValueError(f"UNKNOWN_FUTURE_VARIANT:{variant}")
        o_out.append(last_c)
        h_out.append(max(last_c, nxt_c, nxt_h))
        l_out.append(min(last_c, nxt_c, nxt_l))
        c_out.append(nxt_c)
        last_c = nxt_c
    return o_out, h_out, l_out, c_out
