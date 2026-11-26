"""Unified Evolved S-Curve Entry Engine v1 (`Evo-1 + Evo-2`, zero exit hardcoding).

Combines Run 196 `V2` (`v2_dual_track_engine.py`, `sha12=ab137549843c`) and ignition-refined
`multi_ma_s_fsm/v5_ignition_refined.py` (`FSM v4` + `in_trend_s_fsm/v1` filtered by `M1`) into one
causal S-Curve entry module with structural tiering (`Tier A / Tier C / Tier B`) and strict
causal `+-3`-bar deduplication:

  - Evolution 1 (`Evo-1`, purifying & grading `V2` 4-track baseline):
    1. Scans `V2` across `("10_20_35", "track1_b4")`, `("10_20_35", "track2_b5")`,
       `("5_10_20", "track1_b4")`, `("5_10_20", "track2_b5")` with causal 3-bar cooldown.
    2. Computes full 8-MA stack defect score via `score_event_stack_v4`. For `track2_b5` deep-S
       signals, co-occurring `D4_counter_line_pb` + `D9_pierced_mid` counts as 1 deep-pullback
       characteristic rather than double-penalizing `b5`'s intended MA20 touch (`S-0659`).
    3. Vetoes `EVO_TIER_VETOED_V2` when `eff_defects >= 2` OR `(scale == "5_10_20" and eval_premature_5_10_20_guard)`.
    4. Grades surviving `V2` signals into:
       - `EVO_TIER_A_V2_ALIGNED (1)`: `n_ma_pos >= 7` (full-stack aligned core; marks `has_fsm_consensus`).
       - `EVO_TIER_B_V2_EARLY_REV (3)`: `n_ma_pos <= 6` (clean Wave-1 early/deep reversal).
  - Evolution 2 (`Evo-2`, `V2`-DNA refined `FSM v4 + InTrend` non-`V2` complement):
    - Scans `scan_multi_ma_s_v5_for_side` across `("10_20_35", "5_10_20")` (`T1_CORE / T2_GOOD`).
    - Emits `EVO_TIER_C_FSM_REFINED (2)` whenever bar `j` is NOT already covered by any raw
      4-track `V2` trigger in `[j - 3 .. j]` (strict causal cooldown `3` bars).
  - Assembly Modes (`mode`):
    - `"full_abc"`: `Tier A + Tier C + Tier B` under causal `3`-bar cooldown per `side`.
    - `"aligned_ac"`: `Tier A + Tier C` under causal `3`-bar cooldown per `side`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from quant_lib.entries.s_curve import v2_dual_track_engine as eng_v2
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
    eval_premature_5_10_20_guard,
    precompute_multi_s_v5_context,
    scan_multi_ma_s_v5_for_side,
)
from quant_lib.regimes.in_trend_s_fsm.v1 import (
    STATE_IT3_CONFIRM,
    scan_in_trend_s_for_side,
)

VERSION = "1.0.0-scurve-evolved-evo12"

DEDUP_COOLDOWN = 3

EVO_TIER_VETOED_V2 = 0
EVO_TIER_A_V2_ALIGNED = 1
EVO_TIER_C_FSM_REFINED = 2
EVO_TIER_B_V2_EARLY_REV = 3

EVO_TIER_NAMES: Dict[int, str] = {
    EVO_TIER_VETOED_V2: "VETOED_V2",
    EVO_TIER_A_V2_ALIGNED: "TIER_A_V2_ALIGNED",
    EVO_TIER_C_FSM_REFINED: "TIER_C_FSM_REFINED",
    EVO_TIER_B_V2_EARLY_REV: "TIER_B_V2_EARLY_REV",
}

V2_PRIORITY: Tuple[Tuple[str, str, int], ...] = (
    ("10_20_35", "track1_b4", 1),
    ("10_20_35", "track2_b5", 2),
    ("5_10_20", "track1_b4", 3),
    ("5_10_20", "track2_b5", 4),
)

TIER_C_TRIADS: Tuple[Tuple[str, int], ...] = (
    ("10_20_35", 5),
    ("5_10_20", 6),
)


def _causal_cooldown_dedup(events: List[Dict[str, Any]], cooldown: int = DEDUP_COOLDOWN) -> List[Dict[str, Any]]:
    by_side: Dict[int, List[Dict[str, Any]]] = {}
    for ev in events:
        by_side.setdefault(int(ev["side"]), []).append(ev)
    kept: List[Dict[str, Any]] = []
    for _, grp in sorted(by_side.items()):
        grp.sort(key=lambda x: (int(x["j"]), int(x["prio"])))
        last_j = -10**9
        for ev in grp:
            if int(ev["j"]) - last_j > cooldown:
                kept.append(ev)
                last_j = int(ev["j"])
    kept.sort(key=lambda x: (int(x["j"]), -int(x["side"]), int(x["prio"])))
    return kept


def scan_scurve_evolved_v1(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    times: Sequence[int] | np.ndarray | None = None,
    mode: str = "full_abc",
    min_j: int = 0,
    cooldown: int = DEDUP_COOLDOWN,
) -> Dict[str, Any]:
    """Run causal Evolution 1 + Evolution 2 S-Curve scan on pure continuous OHLC arrays."""
    if mode not in ("full_abc", "aligned_ac"):
        raise ValueError(f"Unsupported mode={mode!r}; expected 'full_abc' or 'aligned_ac'")

    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n == 0:
        return {"events": [], "tier_a": [], "tier_b": [], "tier_c": [], "vetoed_v2": [], "v2_dedup": []}

    # Pure continuous bar indices (D-75 dt <= 0 guard only; zero calendar/time filtering)
    t_seq = (
        np.asarray(times, dtype=np.int64)
        if times is not None
        else np.arange(1, n + 1, dtype=np.int64) * 60
    )
    ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t_seq, tf_sec=60, shift_p0=True)
    ctx_reg = precompute_multi_s_v5_context(o, h, l, c)

    # Raw FSM T1+T2 bars (used to mark Tier A consensus and raw baseline masks)
    raw_fsm_t12: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    for sd in (1, -1):
        for tr_s in ("10_20_35", "5_10_20"):
            r4 = scan_multi_ma_s_v4_for_side(ctx_reg, sd, triad=tr_s)
            rit = scan_in_trend_s_for_side(ctx_reg, sd, triad=tr_s)
            m4 = (r4["state"] == STATE_MS3_S_TURN_CONFIRM) & (r4["coupled_wave_num"] == 1) & ((r4["tier"] == TIER_T1_CORE) | (r4["tier"] == TIER_T2_GOOD))
            mit = (rit["state"] == STATE_IT3_CONFIRM) & ((rit["tier"] == TIER_T1_CORE) | (rit["tier"] == TIER_T2_GOOD))
            raw_fsm_t12[sd] |= m4 | mit

    # Step 1: Scan frozen Run 196 V2 4 tracks causally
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

    # Score stack environment on deduped V2 hits grouped by (side, scale_key)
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

        # Track-2 b5 intentionally pulls deep to MA20; D4+D9 co-firing is 1 deep-pullback trait, not 2 independent flaws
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
            "strict_t4": bool(nd >= 2),
            "is_premature_5_10_20": is_prem,
            "has_fsm_consensus": has_consensus,
            "d4_d9_normalized": bool(d4_and_d9_on_t2),
        })

        if is_prem or eff_defects >= 2:
            enriched["evo_tier"] = EVO_TIER_VETOED_V2
            enriched["evo_tier_name"] = EVO_TIER_NAMES[EVO_TIER_VETOED_V2]
            vetoed_v2.append(enriched)
        elif ma_pos >= 7:
            enriched["evo_tier"] = EVO_TIER_A_V2_ALIGNED
            enriched["evo_tier_name"] = EVO_TIER_NAMES[EVO_TIER_A_V2_ALIGNED]
            tier_a.append(enriched)
        else:
            enriched["evo_tier"] = EVO_TIER_B_V2_EARLY_REV
            enriched["evo_tier_name"] = EVO_TIER_NAMES[EVO_TIER_B_V2_EARLY_REV]
            # Tier B has lower same-bar priority than Tier C when unified
            enriched["prio"] = int(ev["prio"]) + 6
            tier_b.append(enriched)

    # Step 2: Evolution 2 — V5 M1-refined FSM+InTrend non-V2 (+-3b) complement
    tier_c_raw: List[Dict[str, Any]] = []
    for sd in (1, -1):
        for tr_s, prio in TIER_C_TRIADS:
            v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
            mask = (v5["state"] > 0) & ((v5["tier"] == TIER_T1_CORE) | (v5["tier"] == TIER_T2_GOOD))
            for j_raw in np.where(mask)[0]:
                jf = int(j_raw)
                if jf < int(min_j):
                    continue
                if np.any(v2_raw_bars[sd][max(0, jf - cooldown) : jf + 1]):
                    continue
                dm = int(v5["defect_mask"][jf])
                src_rt = int(v5["source_route"][jf])
                tier_c_raw.append({
                    "j": jf,
                    "side": sd,
                    "t0": -1,
                    "t_pk": -1,
                    "scale": tr_s,
                    "track": "v5_it3" if src_rt == 2 else "v5_ms3",
                    "prio": prio,
                    "source": "FSM_V5",
                    "evo_tier": EVO_TIER_C_FSM_REFINED,
                    "evo_tier_name": EVO_TIER_NAMES[EVO_TIER_C_FSM_REFINED],
                    "n_ma_pos": int(v5["n_ma_pos"][jf]),
                    "n_defects": int(v5["n_defects"][jf]),
                    "eff_defects": int(v5["n_defects"][jf]),
                    "defect_mask": dm,
                    "defects": decode_defect_mask(dm),
                    "has_fsm_consensus": False,
                    "source_route": src_rt,
                    "passed_m2": bool(int(v5["passed_m2"][jf]) == 1),
                    "dum3": float(v5["dum3"][jf]),
                    "role_drop": float(v5["role_drop"][jf]),
                    "duf_turn": float(v5["duf_turn"][jf]),
                    "duf_ratio": float(v5["duf_ratio"][jf]),
                    "u3": float(v5["u3"][jf]),
                })

    tier_c = _causal_cooldown_dedup(tier_c_raw, cooldown=cooldown)

    pool = list(tier_a) + list(tier_c) + (list(tier_b) if mode == "full_abc" else [])
    events = _causal_cooldown_dedup(pool, cooldown=cooldown)

    return {
        "events": events,
        "tier_a": tier_a,
        "tier_b": tier_b,
        "tier_c": tier_c,
        "vetoed_v2": vetoed_v2,
        "v2_dedup": v2_dedup_events,
    }


__all__ = [
    "DEDUP_COOLDOWN",
    "EVO_TIER_A_V2_ALIGNED",
    "EVO_TIER_B_V2_EARLY_REV",
    "EVO_TIER_C_FSM_REFINED",
    "EVO_TIER_NAMES",
    "EVO_TIER_VETOED_V2",
    "VERSION",
    "scan_scurve_evolved_v1",
]
