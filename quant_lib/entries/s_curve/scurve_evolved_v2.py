"""Evolved S-Curve Entry Engine v2 (`Option A`: `Tier_A + Tier_C_IT` Gold Core + Optional `G1` / `Tier_B`).

Keeps `scurve_evolved_v1.py` (`f048033c3117`) untouched while decoupling the four clean structural
tiers exposed by `Gate12 Evo12` (`F-170`):
  - `EVO_TIER_A_V2_ALIGNED (1)`: `Evo-1` `V2` full-stack aligned (`n_ma_pos >= 7`, `eff_defects <= 1`, not premature).
  - `EVO_TIER_C_IT_REFINED (2)`: `Evo-2` `InTrend (IT3)` `T1+T2` passing `M1` (`source_route == 2`), non-`V2` `[j-3..j]`.
  - `EVO_TIER_B_V2_EARLY_REV (3)`: `Evo-1` `V2` clean Wave-1 early/deep reversal (`n_ma_pos <= 6`).
  - `EVO_TIER_D_V4_G1 (4)`: `v4 (MS3 W1)` `T1+T2` passing `gentle_v4_probe` `G1`, non-`V2` and non-`IT` `[j-3..j]`.

Supported assembly `mode`:
  - `"gold_a_it"` (default): `Tier_A + Tier_C_IT` (drops low-edge `Tier_C_v4`).
  - `"full_ab_it"`: `Tier_A + Tier_C_IT + Tier_B`.
  - `"aligned_a_it_g1"`: `Tier_A + Tier_C_IT + Tier_D_V4_G1`.
  - `"full_ab_it_g1"`: `Tier_A + Tier_C_IT + Tier_D_V4_G1 + Tier_B`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.entries.s_curve import v2_dual_track_engine as eng_v2
from quant_lib.entries.s_curve.scurve_evolved_v1 import (
    DEDUP_COOLDOWN,
    EVO_TIER_A_V2_ALIGNED,
    EVO_TIER_B_V2_EARLY_REV,
    EVO_TIER_C_FSM_REFINED,
    EVO_TIER_VETOED_V2,
    TIER_C_TRIADS,
    V2_PRIORITY,
    _causal_cooldown_dedup,
)
from quant_lib.regimes.in_trend_s_fsm.v1 import STATE_IT3_CONFIRM, scan_in_trend_s_for_side
from quant_lib.regimes.multi_ma_s_fsm.gentle_v4_probe import scan_gentle_v4_for_side
from quant_lib.regimes.multi_ma_s_fsm.v1 import STATE_MS3_S_TURN_CONFIRM
from quant_lib.regimes.multi_ma_s_fsm.v3 import (
    TIER_T1_CORE,
    TIER_T2_GOOD,
    decode_defect_mask,
)
from quant_lib.regimes.multi_ma_s_fsm.v4 import (
    scan_multi_ma_s_v4_for_side,
    score_event_stack_v4,
)
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import (
    ROUTE_IN_TREND_IT3,
    eval_premature_5_10_20_guard,
    precompute_multi_s_v5_context,
    scan_multi_ma_s_v5_for_side,
)

VERSION = "2.0.0-scurve-evolved-gold-ait"

EVO_TIER_C_IT_REFINED = EVO_TIER_C_FSM_REFINED
EVO_TIER_D_V4_G1 = 4

EVO_V2_TIER_NAMES: Dict[int, str] = {
    EVO_TIER_VETOED_V2: "VETOED_V2",
    EVO_TIER_A_V2_ALIGNED: "TIER_A_V2_ALIGNED",
    EVO_TIER_C_IT_REFINED: "TIER_C_IT_REFINED",
    EVO_TIER_B_V2_EARLY_REV: "TIER_B_V2_EARLY_REV",
    EVO_TIER_D_V4_G1: "TIER_D_V4_G1",
}

SUPPORTED_MODES: Tuple[str, ...] = (
    "gold_a_it",
    "full_ab_it",
    "aligned_a_it_g1",
    "full_ab_it_g1",
)


def scan_scurve_evolved_v2(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    times: Sequence[int] | np.ndarray | None = None,
    mode: str = "gold_a_it",
    min_j: int = 0,
    cooldown: int = DEDUP_COOLDOWN,
) -> Dict[str, Any]:
    """Run strictly causal Option-A Evolved S-Curve scan on pure continuous OHLC arrays."""
    if mode not in SUPPORTED_MODES:
        raise ValueError(f"Unsupported mode={mode!r}; expected one of {SUPPORTED_MODES}")

    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n == 0:
        return {
            "events": [],
            "tier_a": [],
            "tier_b": [],
            "tier_c_it": [],
            "tier_d_v4_g1": [],
            "vetoed_v2": [],
            "v2_dedup": [],
        }

    t_seq = (
        np.asarray(times, dtype=np.int64)
        if times is not None
        else np.arange(1, n + 1, dtype=np.int64) * 60
    )
    ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t_seq, tf_sec=60, shift_p0=True)
    ctx_reg = precompute_multi_s_v5_context(o, h, l, c)

    raw_fsm_t12: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    for sd in (1, -1):
        for tr_s, _ in TIER_C_TRIADS:
            r4 = scan_multi_ma_s_v4_for_side(ctx_reg, sd, triad=tr_s)
            rit = scan_in_trend_s_for_side(ctx_reg, sd, triad=tr_s)
            m4 = (
                (r4["state"] == STATE_MS3_S_TURN_CONFIRM)
                & (r4["coupled_wave_num"] == 1)
                & ((r4["tier"] == TIER_T1_CORE) | (r4["tier"] == TIER_T2_GOOD))
            )
            mit = (
                (rit["state"] == STATE_IT3_CONFIRM)
                & ((rit["tier"] == TIER_T1_CORE) | (rit["tier"] == TIER_T2_GOOD))
            )
            raw_fsm_t12[sd] |= m4 | mit

    # 1. V2 4-track scan + Evo-1 purification/tiering
    v2_raw_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    v2_raw_events: List[Dict[str, Any]] = []
    scan_lo = max(0, int(min_j) - cooldown - 2)

    for scale_key, track_key, prio in V2_PRIORITY:
        scans = eng_v2.scan_series_dual_track(ctx_v2, scale_key=scale_key, min_j=scan_lo)
        for ev in scans[track_key]:
            jv = int(ev["j"])
            sd = int(ev["side"])
            v2_raw_bars[sd][jv] = True
            if jv < int(min_j):
                continue
            v2_raw_events.append({
                "j": jv,
                "side": sd,
                "t0": int(ev["t0"]),
                "t_pk": int(ev["t_pk"]),
                "scale": scale_key,
                "track": track_key,
                "prio": prio,
                "source": "V2",
            })

    v2_dedup_events = _causal_cooldown_dedup(v2_raw_events, cooldown=cooldown)
    v2_scores: Dict[Tuple[int, str], Dict[str, np.ndarray]] = {}
    for sd in (1, -1):
        for scale_key in ("10_20_35", "5_10_20"):
            idxs = [ev["j"] for ev in v2_dedup_events if ev["side"] == sd and ev["scale"] == scale_key]
            if idxs:
                v2_scores[(sd, scale_key)] = score_event_stack_v4(ctx_reg, sd, scale_key, idxs)

    tier_a: List[Dict[str, Any]] = []
    tier_b: List[Dict[str, Any]] = []
    vetoed_v2: List[Dict[str, Any]] = []

    for ev in v2_dedup_events:
        jv = int(ev["j"])
        sd = int(ev["side"])
        scale_key = str(ev["scale"])
        track_key = str(ev["track"])
        sc = v2_scores[(sd, scale_key)]
        d_mask = int(sc["defect_mask"][jv])
        nd = int(sc["n_defects"][jv])
        ma_pos = int(sc["n_ma_pos"][jv])

        d4_and_d9_on_t2 = (track_key == "track2_b5") and ((d_mask & (1 << 3)) != 0) and ((d_mask & (1 << 8)) != 0)
        eff_defects = nd - (1 if d4_and_d9_on_t2 else 0)
        is_prem = (scale_key == "5_10_20") and eval_premature_5_10_20_guard(ctx_reg, sd, jv)
        has_consensus = bool(np.any(raw_fsm_t12[sd][max(0, jv - cooldown) : jv + 1]))

        enriched = dict(ev)
        enriched.update({
            "n_ma_pos": ma_pos,
            "n_defects": nd,
            "eff_defects": eff_defects,
            "defect_mask": d_mask,
            "defects": decode_defect_mask(d_mask),
            "is_premature_5_10_20": is_prem,
            "has_fsm_consensus": has_consensus,
            "d4_d9_normalized": bool(d4_and_d9_on_t2),
        })

        if is_prem or eff_defects >= 2:
            enriched["evo_tier"] = EVO_TIER_VETOED_V2
            enriched["evo_tier_name"] = EVO_V2_TIER_NAMES[EVO_TIER_VETOED_V2]
            vetoed_v2.append(enriched)
        elif ma_pos >= 7:
            enriched["evo_tier"] = EVO_TIER_A_V2_ALIGNED
            enriched["evo_tier_name"] = EVO_V2_TIER_NAMES[EVO_TIER_A_V2_ALIGNED]
            tier_a.append(enriched)
        else:
            enriched["evo_tier"] = EVO_TIER_B_V2_EARLY_REV
            enriched["evo_tier_name"] = EVO_V2_TIER_NAMES[EVO_TIER_B_V2_EARLY_REV]
            enriched["prio"] = int(ev["prio"]) + 8
            tier_b.append(enriched)

    # 2. Tier_C_IT: InTrend IT3 T1+T2 & M1 non-V2 (+-3b)
    tier_c_it_raw: List[Dict[str, Any]] = []
    tier_c_it_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    for sd in (1, -1):
        for tr_s, prio in TIER_C_TRIADS:
            v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
            mask = (
                (v5["state"] > 0)
                & (v5["source_route"] == ROUTE_IN_TREND_IT3)
                & ((v5["tier"] == TIER_T1_CORE) | (v5["tier"] == TIER_T2_GOOD))
            )
            for j_raw in np.where(mask)[0]:
                jf = int(j_raw)
                tier_c_it_bars[sd][jf] = True
                if jf < int(min_j):
                    continue
                if np.any(v2_raw_bars[sd][max(0, jf - cooldown) : jf + 1]):
                    continue
                dm = int(v5["defect_mask"][jf])
                tier_c_it_raw.append({
                    "j": jf,
                    "side": sd,
                    "t0": -1,
                    "t_pk": -1,
                    "scale": tr_s,
                    "track": "v5_it3",
                    "prio": prio,
                    "source": "IN_TREND_M1",
                    "evo_tier": EVO_TIER_C_IT_REFINED,
                    "evo_tier_name": EVO_V2_TIER_NAMES[EVO_TIER_C_IT_REFINED],
                    "n_ma_pos": int(v5["n_ma_pos"][jf]),
                    "n_defects": int(v5["n_defects"][jf]),
                    "eff_defects": int(v5["n_defects"][jf]),
                    "defect_mask": dm,
                    "defects": decode_defect_mask(dm),
                    "has_fsm_consensus": False,
                })
    tier_c_it = _causal_cooldown_dedup(tier_c_it_raw, cooldown=cooldown)

    # 3. Tier_D_v4_G1: v4 MS3 W1 T1+T2 passing G1 gentle-uncoil, non-V2 and non-IT (+-3b)
    tier_d_raw: List[Dict[str, Any]] = []
    if "g1" in mode:
        for sd in (1, -1):
            for tr_s, prio in TIER_C_TRIADS:
                gp = scan_gentle_v4_for_side(ctx_reg, sd, triad=tr_s)
                r4 = scan_multi_ma_s_v4_for_side(ctx_reg, sd, triad=tr_s)
                mask = (
                    (gp["w1_mask"] == 1)
                    & ((gp["tier"] == TIER_T1_CORE) | (gp["tier"] == TIER_T2_GOOD))
                    & (gp["passed_g1"] == 1)
                )
                for j_raw in np.where(mask)[0]:
                    jf = int(j_raw)
                    if jf < int(min_j):
                        continue
                    lo = max(0, jf - cooldown)
                    if np.any(v2_raw_bars[sd][lo : jf + 1]) or np.any(tier_c_it_bars[sd][lo : jf + 1]):
                        continue
                    dm = int(r4["defect_mask"][jf])
                    tier_d_raw.append({
                        "j": jf,
                        "side": sd,
                        "t0": -1,
                        "t_pk": -1,
                        "scale": tr_s,
                        "track": "v4_gentle_g1",
                        "prio": prio + 2,
                        "source": "V4_GENTLE_G1",
                        "evo_tier": EVO_TIER_D_V4_G1,
                        "evo_tier_name": EVO_V2_TIER_NAMES[EVO_TIER_D_V4_G1],
                        "n_ma_pos": int(r4["n_ma_pos"][jf]),
                        "n_defects": int(r4["n_defects"][jf]),
                        "eff_defects": int(r4["n_defects"][jf]),
                        "defect_mask": dm,
                        "defects": decode_defect_mask(dm),
                        "has_fsm_consensus": False,
                    })
    tier_d_v4_g1 = _causal_cooldown_dedup(tier_d_raw, cooldown=cooldown)

    pool = list(tier_a) + list(tier_c_it)
    if "g1" in mode:
        pool.extend(tier_d_v4_g1)
    if "ab" in mode:
        pool.extend(tier_b)
    events = _causal_cooldown_dedup(pool, cooldown=cooldown)

    return {
        "events": events,
        "tier_a": tier_a,
        "tier_b": tier_b,
        "tier_c_it": tier_c_it,
        "tier_d_v4_g1": tier_d_v4_g1,
        "vetoed_v2": vetoed_v2,
        "v2_dedup": v2_dedup_events,
    }


__all__ = [
    "EVO_TIER_A_V2_ALIGNED",
    "EVO_TIER_B_V2_EARLY_REV",
    "EVO_TIER_C_IT_REFINED",
    "EVO_TIER_D_V4_G1",
    "EVO_TIER_VETOED_V2",
    "EVO_V2_TIER_NAMES",
    "SUPPORTED_MODES",
    "VERSION",
    "scan_scurve_evolved_v2",
]
