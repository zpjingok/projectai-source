"""Main Algorithm W1: Multi-Scale Directional Change (exact integer tick & exact ATR numerator/denominator)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np


@dataclass(frozen=True)
class RawWave:
    """One extracted directional-change wave in run-local bar coordinates."""

    direction: int          # +1 (up) or -1 (down)
    start_extreme_at: int   # run-local bar index A
    start_confirmed_at: int # run-local bar index where A was locked
    end_extreme_at: int     # run-local bar index D
    end_confirmed_at: int   # run-local bar index E (-1 if right-censored)
    censoring_status: str   # UNCENSORED | LEFT_CENSORED | RIGHT_CENSORED | LEFT_AND_RIGHT_CENSORED


def extract_dc_waves_exact(
    c_int: np.ndarray,
    v_num: np.ndarray,
    v_den: int,
    theta_2x: int,
) -> Tuple[List[RawWave], bool]:
    """Run W1 Directional Change on one continuous valid-OHLC, V>0 bar sequence.

    Reversal test (exact integer arithmetic, zero float drift, 100% mirror-symmetric):
      Up -> Down: 2 * v_den * (c[D] - c[t]) >= theta_2x * v_num[D]
      Down -> Up: 2 * v_den * (c[t] - c[D]) >= theta_2x * v_num[D]

    Returns (waves, init_unknown).
    """
    n = len(c_int)
    if n < 2:
        return [], True
    assert len(v_num) == n and v_den > 0 and theta_2x > 0

    c_list = c_int.tolist()
    v_list = v_num.tolist()
    scale_2den = 2 * int(v_den)
    th2 = int(theta_2x)

    # Phase 1: INIT - simultaneously track running high and running low
    hi_idx = 0
    hi_val = c_list[0]
    hi_v = v_list[0]
    lo_idx = 0
    lo_val = c_list[0]
    lo_v = v_list[0]

    state = 0  # +1 tracking UP, -1 tracking DOWN
    start_idx = -1
    start_conf = -1
    cand_idx = -1
    cand_val = 0
    cand_v = 0
    t_resume = n

    for t in range(1, n):
        ct = c_list[t]
        vt = v_list[t]
        if vt <= 0:
            raise ValueError(f"Non-positive volatility numerator at index {t}: {vt}")

        down_diff = hi_val - ct
        up_diff = ct - lo_val
        down_trig = (down_diff > 0) and (down_diff * scale_2den >= th2 * hi_v)
        up_trig = (up_diff > 0) and (up_diff * scale_2den >= th2 * lo_v)

        if down_trig or up_trig:
            if down_trig and up_trig:
                # Exact mirror-symmetric tie-break: larger normalized overshoot, else earlier extreme
                lhs_down = down_diff * lo_v
                lhs_up = up_diff * hi_v
                if lhs_down > lhs_up:
                    pick_down = True
                elif lhs_up > lhs_down:
                    pick_down = False
                else:
                    pick_down = hi_idx < lo_idx
            else:
                pick_down = down_trig

            if pick_down:
                state = -1
                start_idx = hi_idx
                start_conf = t
                # Initialize reverse candidate low over (start_idx, t] (latest argmin)
                best_i = start_idx + 1
                best_v = c_list[best_i]
                for k in range(start_idx + 2, t + 1):
                    ck = c_list[k]
                    if ck <= best_v:
                        best_v = ck
                        best_i = k
                cand_idx = best_i
                cand_val = best_v
                cand_v = v_list[best_i]
            else:
                state = 1
                start_idx = lo_idx
                start_conf = t
                # Initialize reverse candidate high over (start_idx, t] (latest argmax)
                best_i = start_idx + 1
                best_v = c_list[best_i]
                for k in range(start_idx + 2, t + 1):
                    ck = c_list[k]
                    if ck >= best_v:
                        best_v = ck
                        best_i = k
                cand_idx = best_i
                cand_val = best_v
                cand_v = v_list[best_i]
            t_resume = t + 1
            break

        # Update running extremes (tie rule: latest occurrence)
        if ct >= hi_val:
            hi_idx = t
            hi_val = ct
            hi_v = vt
        if ct <= lo_val:
            lo_idx = t
            lo_val = ct
            lo_v = vt

    if state == 0:
        return [], True

    # Phase 2: Alternating UP / DOWN tracking
    waves: List[RawWave] = []
    is_first = True

    for t in range(t_resume, n):
        ct = c_list[t]
        vt = v_list[t]
        if vt <= 0:
            raise ValueError(f"Non-positive volatility numerator at index {t}: {vt}")

        if state == 1:
            if ct >= cand_val:
                cand_idx = t
                cand_val = ct
                cand_v = vt
            elif (cand_val - ct) * scale_2den >= th2 * cand_v:
                waves.append(
                    RawWave(
                        direction=1,
                        start_extreme_at=start_idx,
                        start_confirmed_at=start_conf,
                        end_extreme_at=cand_idx,
                        end_confirmed_at=t,
                        censoring_status="LEFT_CENSORED" if is_first else "UNCENSORED",
                    )
                )
                is_first = False
                state = -1
                start_idx = cand_idx
                start_conf = t
                # Initialize reverse candidate low from visible (start_idx, t]
                best_i = start_idx + 1
                best_v = c_list[best_i]
                for k in range(start_idx + 2, t + 1):
                    ck = c_list[k]
                    if ck <= best_v:
                        best_v = ck
                        best_i = k
                cand_idx = best_i
                cand_val = best_v
                cand_v = v_list[best_i]
        else:
            if ct <= cand_val:
                cand_idx = t
                cand_val = ct
                cand_v = vt
            elif (ct - cand_val) * scale_2den >= th2 * cand_v:
                waves.append(
                    RawWave(
                        direction=-1,
                        start_extreme_at=start_idx,
                        start_confirmed_at=start_conf,
                        end_extreme_at=cand_idx,
                        end_confirmed_at=t,
                        censoring_status="LEFT_CENSORED" if is_first else "UNCENSORED",
                    )
                )
                is_first = False
                state = 1
                start_idx = cand_idx
                start_conf = t
                # Initialize reverse candidate high from visible (start_idx, t]
                best_i = start_idx + 1
                best_v = c_list[best_i]
                for k in range(start_idx + 2, t + 1):
                    ck = c_list[k]
                    if ck >= best_v:
                        best_v = ck
                        best_i = k
                cand_idx = best_i
                cand_val = best_v
                cand_v = v_list[best_i]

    # Emit trailing unconfirmed (right-censored) wave
    waves.append(
        RawWave(
            direction=state,
            start_extreme_at=start_idx,
            start_confirmed_at=start_conf,
            end_extreme_at=cand_idx,
            end_confirmed_at=-1,
            censoring_status="LEFT_AND_RIGHT_CENSORED" if is_first else "RIGHT_CENSORED",
        )
    )
    return waves, False
