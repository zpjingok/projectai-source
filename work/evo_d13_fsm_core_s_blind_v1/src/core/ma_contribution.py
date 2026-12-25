"""CORE.MA_CONTRIBUTION — Exact 1-bar & k-bar active vs rolloff decomposition, R14 trough, and R15-A 7-state.

100% pure Python 3.9+ standard library only.
Discloses single-bar active 11-column rank-1 collinearity (true_linear_degrees_of_freedom == 1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..binding import MA_PERIODS_11
from .contracts import (
    CausalContext,
    CoreConfig,
    VisibleBar,
    is_bar_ohlc_usable,
    validate_bar_causal_clock,
)

SINGLE_BAR_ACTIVE_RANK_DISCLOSURE: Dict[str, Any] = {
    "formula": "I_{n,t} = s * (C_t - C_{t-1}) / (n * A_t) = (1 / n) * (s * ΔC_t / A_t)",
    "column_count_across_11_mas": 11,
    "true_linear_degrees_of_freedom": 1,
    "rolloff_column_count": 11,
    "combined_theoretical_dim_r19": 12,
    "generator_field": "CORE.PRICE_PATH_MINIMAL.signed_close_increment",
}


def classify_r15a(i_num: Optional[int], r_num: Optional[int]) -> str:
    """Exact R15-A 7-state integer numerator classification separating both COUNTERACTED states."""
    if i_num is None or r_num is None:
        return "UNKNOWN"
    i_v = int(i_num)
    r_v = int(r_num)
    t_v = i_v + r_v
    if t_v > 0:
        if i_v > 0 and r_v <= 0:
            return "ACTIVE_DOMINANT"
        if i_v > 0 and r_v > 0:
            return "CO_DRIVEN"
        if i_v <= 0 and r_v > 0:
            return "PASSIVE_ROLLOFF_ONLY"
    else:
        if i_v > 0 and r_v < 0:
            return "COUNTERACTED_ACTIVE_POS"
        if i_v < 0 and r_v > 0:
            return "COUNTERACTED_ACTIVE_NEG"
        if i_v <= 0 and r_v <= 0:
            return "NON_RECOVERING"
    return "UNKNOWN"


def evaluate_r14_running_trough(
    *,
    c_int: Sequence[Optional[int]],
    n_p: int,
    s: int,
    s0: int,
    t: int,
    atr60_scaled: Optional[float],
    valid_mask: Optional[Sequence[bool]] = None,
    gap_break_mask: Optional[Sequence[bool]] = None,
) -> Dict[str, Any]:
    """Exact R14 directed running trough anchor t* = max argmin_{s0<=j<=t} s*(C_{int,j} - C_{int,j-n}).

    Hard rules:
    1. Preserves direction sign s in {+1, -1}.
    2. Ties select max j (most recent bar).
    3. Any incomplete slope history in [s0 - n, t] returns UNKNOWN (NEVER silently shrinks window).
    4. When complete and k == 0 (t* == t), returns exact 0.0 contributions (if atr60_scaled > 0),
       window_length = 0, recovery_window_state = AT_RUNNING_TROUGH, contribution_regime_state = NON_RECOVERING.
    """
    if s not in (1, -1) or n_p <= 0 or s0 < n_p or t < s0 or t >= len(c_int):
        return {
            "recovery_window_state": "UNKNOWN",
            "contribution_regime_state": "UNKNOWN",
            "t_star": None,
            "window_length": None,
            "i_num": None,
            "r_num": None,
            "t_num": None,
            "active_k_contribution": None,
            "rolloff_k_contribution": None,
            "total_k_recovery": None,
            "unknown_reason": "UNKNOWN_INCOMPLETE_TROUGH_WINDOW",
        }

    # Verify full contiguous validity across [s0 - n_p .. t]
    for idx in range(s0 - n_p, t + 1):
        if c_int[idx] is None:
            return {
                "recovery_window_state": "UNKNOWN",
                "contribution_regime_state": "UNKNOWN",
                "t_star": None,
                "window_length": None,
                "i_num": None,
                "r_num": None,
                "t_num": None,
                "active_k_contribution": None,
                "rolloff_k_contribution": None,
                "total_k_recovery": None,
                "unknown_reason": "UNKNOWN_INCOMPLETE_TROUGH_WINDOW",
            }
        if valid_mask is not None and not valid_mask[idx]:
            return {
                "recovery_window_state": "UNKNOWN",
                "contribution_regime_state": "UNKNOWN",
                "t_star": None,
                "window_length": None,
                "i_num": None,
                "r_num": None,
                "t_num": None,
                "active_k_contribution": None,
                "rolloff_k_contribution": None,
                "total_k_recovery": None,
                "unknown_reason": "UNKNOWN_INCOMPLETE_TROUGH_WINDOW",
            }
        if gap_break_mask is not None and idx > (s0 - n_p) and gap_break_mask[idx]:
            return {
                "recovery_window_state": "UNKNOWN",
                "contribution_regime_state": "UNKNOWN",
                "t_star": None,
                "window_length": None,
                "i_num": None,
                "r_num": None,
                "t_num": None,
                "active_k_contribution": None,
                "rolloff_k_contribution": None,
                "total_k_recovery": None,
                "unknown_reason": "UNKNOWN_INCOMPLETE_TROUGH_WINDOW",
            }

    best_val: Optional[int] = None
    t_star = s0
    for j in range(s0, t + 1):
        cj = c_int[j]
        cj_n = c_int[j - n_p]
        assert cj is not None and cj_n is not None
        val = s * (int(cj) - int(cj_n))
        # <= guarantees max argmin (most recent tie!)
        if best_val is None or val <= best_val:
            best_val = val
            t_star = j

    k = t - t_star
    atr_ok = atr60_scaled is not None and math.isfinite(atr60_scaled) and atr60_scaled > 0.0
    if k == 0:
        return {
            "recovery_window_state": "AT_RUNNING_TROUGH",
            "contribution_regime_state": "NON_RECOVERING",
            "t_star": t_star,
            "window_length": 0,
            "i_num": 0,
            "r_num": 0,
            "t_num": 0,
            "active_k_contribution": 0.0 if atr_ok else None,
            "rolloff_k_contribution": 0.0 if atr_ok else None,
            "total_k_recovery": 0.0 if atr_ok else None,
            "unknown_reason": "NONE" if atr_ok else "UNKNOWN_ZERO_ATR_DENOMINATOR",
        }

    ct = c_int[t]
    ct_k = c_int[t - k]
    ct_n = c_int[t - n_p]
    ct_nk = c_int[t - n_p - k]
    assert ct is not None and ct_k is not None and ct_n is not None and ct_nk is not None
    i_num = s * (int(ct) - int(ct_k))
    r_num = -s * (int(ct_n) - int(ct_nk))
    t_num = i_num + r_num
    reg_st = classify_r15a(i_num, r_num)

    if atr_ok:
        assert atr60_scaled is not None
        den = float(n_p) * atr60_scaled
        act_k: Optional[float] = float(i_num) / den
        rol_k: Optional[float] = float(r_num) / den
        tot_k: Optional[float] = float(t_num) / den
        u_rsn = "NONE"
    else:
        act_k = None
        rol_k = None
        tot_k = None
        u_rsn = "UNKNOWN_ZERO_ATR_DENOMINATOR"

    return {
        "recovery_window_state": "RECOVERING_FROM_TROUGH",
        "contribution_regime_state": reg_st,
        "t_star": t_star,
        "window_length": k,
        "i_num": i_num,
        "r_num": r_num,
        "t_num": t_num,
        "active_k_contribution": act_k,
        "rolloff_k_contribution": rol_k,
        "total_k_recovery": tot_k,
        "unknown_reason": u_rsn,
    }


@dataclass
class MAContributionState:
    segment_id: Optional[str] = None
    run_c: List[int] = field(default_factory=list)
    run_bar_idx: List[int] = field(default_factory=list)
    run_tr: List[int] = field(default_factory=list)
    sum_tr60: int = 0
    had_gap_break: bool = False
    # Incremental running trough trackers per MA when observation_start_idx is fixed during streaming
    tracked_s0: Optional[int] = None
    tracked_s: Optional[int] = None
    trough_valid: Dict[int, bool] = field(default_factory=lambda: {p: False for p in MA_PERIODS_11})
    trough_min_d: Dict[int, Optional[int]] = field(default_factory=lambda: {p: None for p in MA_PERIODS_11})
    trough_pos_in_run: Dict[int, Optional[int]] = field(default_factory=lambda: {p: None for p in MA_PERIODS_11})

    def reset_streak(self, *, gap_break: bool = False) -> None:
        self.run_c.clear()
        self.run_bar_idx.clear()
        self.run_tr.clear()
        self.sum_tr60 = 0
        self.tracked_s0 = None
        for p in MA_PERIODS_11:
            self.trough_valid[p] = False
            self.trough_min_d[p] = None
            self.trough_pos_in_run[p] = None
        if gap_break:
            self.had_gap_break = True


class MAContributionModule:
    module_id: str = "CORE.MA_CONTRIBUTION"
    core_free_parameter_count: int = 3

    def init_state(self) -> MAContributionState:
        return MAContributionState()

    def update(
        self,
        state: Optional[MAContributionState],
        bar: VisibleBar,
        ctx: CausalContext,
        cfg: CoreConfig,
    ) -> Tuple[MAContributionState, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        validate_bar_causal_clock(bar)
        if state is None:
            state = self.init_state()

        if state.segment_id is not None and state.segment_id != bar.segment_id:
            state.reset_streak(gap_break=False)
            state.had_gap_break = False
        state.segment_id = bar.segment_id

        periods = cfg.ma_periods
        s = ctx.direction_s

        usable = is_bar_ohlc_usable(bar)
        if bar.gap_break or not usable:
            state.reset_streak(gap_break=bar.gap_break)
            if not usable:
                return (
                    state,
                    self._empty_layer_a(periods),
                    {
                        "contribution_regime_state": {p: "UNKNOWN" for p in periods},
                        "contribution_regime_state_k": {p: "UNKNOWN" for p in periods},
                        "recovery_window_state": {p: "UNKNOWN" for p in periods},
                        "unknown_reason": {p: "UNKNOWN_INVALID_OHLC_OR_PLACEHOLDER" for p in periods},
                    },
                    [],
                )

        assert bar.high_int is not None and bar.low_int is not None and bar.close_int is not None
        hi, li, ci = int(bar.high_int), int(bar.low_int), int(bar.close_int)

        if state.run_c:
            prev_c = state.run_c[-1]
            tr_i = max(hi - li, abs(hi - prev_c), abs(li - prev_c))
            state.run_tr.append(tr_i)
            state.sum_tr60 += tr_i
            if len(state.run_tr) > 60:
                state.sum_tr60 -= state.run_tr[-61]

        state.run_c.append(ci)
        state.run_bar_idx.append(bar.bar_idx_in_segment)
        st = len(state.run_c)
        cur_pos = st - 1

        atr60_scaled: Optional[float] = None
        atr_reason = "NONE"
        if ctx.use_bar_atr60_override and bar.atr60_raw is not None:
            if math.isfinite(bar.atr60_raw) and bar.atr60_raw > 0.0:
                atr60_scaled = float(bar.atr60_raw) * float(bar.price_scale)
            else:
                atr_reason = "UNKNOWN_ZERO_ATR_DENOMINATOR"
        else:
            if len(state.run_tr) >= 60:
                if state.sum_tr60 > 0:
                    atr60_scaled = float(state.sum_tr60) / 60.0
                else:
                    atr_reason = "UNKNOWN_ZERO_ATR_DENOMINATOR"
            else:
                atr_reason = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"

        atr_ok = atr60_scaled is not None and atr60_scaled > 0.0

        act_1: Dict[int, Optional[float]] = {}
        rol_1: Dict[int, Optional[float]] = {}
        tot_1: Dict[int, Optional[float]] = {}
        reg_1: Dict[int, str] = {}

        act_k: Dict[int, Optional[float]] = {}
        rol_k: Dict[int, Optional[float]] = {}
        tot_k: Dict[int, Optional[float]] = {}
        wlen_k: Dict[int, Optional[int]] = {}
        reg_k: Dict[int, str] = {}
        rwin_st: Dict[int, str] = {}
        u_rsn: Dict[int, str] = {}

        # 1-bar decomposition
        for n_p in periods:
            if st >= n_p + 2:
                i_num = s * (ci - state.run_c[cur_pos - 1])
                r_num = -s * (state.run_c[cur_pos - n_p] - state.run_c[cur_pos - n_p - 1])
                t_num = i_num + r_num
                reg_1[n_p] = classify_r15a(i_num, r_num)
                if atr_ok:
                    assert atr60_scaled is not None
                    den = float(n_p) * atr60_scaled
                    act_1[n_p] = float(i_num) / den
                    rol_1[n_p] = float(r_num) / den
                    tot_1[n_p] = float(t_num) / den
                    u_rsn[n_p] = "NONE"
                else:
                    act_1[n_p] = None
                    rol_1[n_p] = None
                    tot_1[n_p] = None
                    u_rsn[n_p] = atr_reason
            else:
                act_1[n_p] = None
                rol_1[n_p] = None
                tot_1[n_p] = None
                reg_1[n_p] = "UNKNOWN"
                u_rsn[n_p] = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"

        # k-bar decomposition
        if ctx.anchor_mode == "FIXED_CAUSAL_K":
            k_fix = int(ctx.fixed_k)
            for n_p in periods:
                if st >= n_p + k_fix + 1:
                    i_k = s * (ci - state.run_c[cur_pos - k_fix])
                    r_k = -s * (state.run_c[cur_pos - n_p] - state.run_c[cur_pos - n_p - k_fix])
                    t_k = i_k + r_k
                    reg_k[n_p] = classify_r15a(i_k, r_k)
                    rwin_st[n_p] = "FIXED_K_WINDOW"
                    wlen_k[n_p] = k_fix
                    if atr_ok:
                        assert atr60_scaled is not None
                        den = float(n_p) * atr60_scaled
                        act_k[n_p] = float(i_k) / den
                        rol_k[n_p] = float(r_k) / den
                        tot_k[n_p] = float(t_k) / den
                    else:
                        act_k[n_p] = None
                        rol_k[n_p] = None
                        tot_k[n_p] = None
                else:
                    act_k[n_p] = None
                    rol_k[n_p] = None
                    tot_k[n_p] = None
                    wlen_k[n_p] = None
                    reg_k[n_p] = "UNKNOWN"
                    rwin_st[n_p] = "UNKNOWN"
        else:
            # RUNNING_TROUGH_ASOF
            s0_req = ctx.observation_start_idx
            if s0_req is None:
                # Default segment-level anchor: each MA starts tracking as soon as streak >= n + 1
                if state.tracked_s != s or state.tracked_s0 is not None:
                    state.tracked_s0 = None
                    state.tracked_s = s
                    for p in periods:
                        state.trough_valid[p] = False
                        state.trough_min_d[p] = None
                        state.trough_pos_in_run[p] = None
                for n_p in periods:
                    if st >= n_p + 1:
                        d_cur = s * (ci - state.run_c[cur_pos - n_p])
                        if not state.trough_valid[n_p]:
                            state.trough_valid[n_p] = True
                            state.trough_min_d[n_p] = d_cur
                            state.trough_pos_in_run[n_p] = cur_pos
                        else:
                            assert state.trough_min_d[n_p] is not None
                            if d_cur <= state.trough_min_d[n_p]:
                                state.trough_min_d[n_p] = d_cur
                                state.trough_pos_in_run[n_p] = cur_pos
                        t_star_pos = state.trough_pos_in_run[n_p]
                        assert t_star_pos is not None
                        k_len = cur_pos - t_star_pos
                        wlen_k[n_p] = k_len
                        if k_len == 0:
                            rwin_st[n_p] = "AT_RUNNING_TROUGH"
                            reg_k[n_p] = "NON_RECOVERING"
                            act_k[n_p] = 0.0 if atr_ok else None
                            rol_k[n_p] = 0.0 if atr_ok else None
                            tot_k[n_p] = 0.0 if atr_ok else None
                        else:
                            i_k = s * (ci - state.run_c[cur_pos - k_len])
                            r_k = -s * (state.run_c[cur_pos - n_p] - state.run_c[cur_pos - n_p - k_len])
                            t_k = i_k + r_k
                            rwin_st[n_p] = "RECOVERING_FROM_TROUGH"
                            reg_k[n_p] = classify_r15a(i_k, r_k)
                            if atr_ok:
                                assert atr60_scaled is not None
                                den = float(n_p) * atr60_scaled
                                act_k[n_p] = float(i_k) / den
                                rol_k[n_p] = float(r_k) / den
                                tot_k[n_p] = float(t_k) / den
                            else:
                                act_k[n_p] = None
                                rol_k[n_p] = None
                                tot_k[n_p] = None
                    else:
                        act_k[n_p] = None
                        rol_k[n_p] = None
                        tot_k[n_p] = None
                        wlen_k[n_p] = None
                        reg_k[n_p] = "UNKNOWN"
                        rwin_st[n_p] = "UNKNOWN"
            else:
                # Explicit causal observation start s0 (must verify [s0 - n, t] complete within current contiguous run!)
                first_b = state.run_bar_idx[0]
                s0_int = int(s0_req)
                s0_in_run = s0_int - first_b
                s0_reachable = (0 <= s0_in_run <= cur_pos) and (state.run_bar_idx[s0_in_run] == s0_int)
                for n_p in periods:
                    if not s0_reachable or s0_in_run < n_p:
                        act_k[n_p] = None
                        rol_k[n_p] = None
                        tot_k[n_p] = None
                        wlen_k[n_p] = None
                        reg_k[n_p] = "UNKNOWN"
                        rwin_st[n_p] = "UNKNOWN"
                        continue
                    res = evaluate_r14_running_trough(
                        c_int=state.run_c,
                        n_p=n_p,
                        s=s,
                        s0=s0_in_run,
                        t=cur_pos,
                        atr60_scaled=atr60_scaled,
                    )
                    act_k[n_p] = res["active_k_contribution"]
                    rol_k[n_p] = res["rolloff_k_contribution"]
                    tot_k[n_p] = res["total_k_recovery"]
                    wlen_k[n_p] = res["window_length"]
                    reg_k[n_p] = res["contribution_regime_state"]
                    rwin_st[n_p] = res["recovery_window_state"]

        return (
            state,
            {
                "active_1bar_contribution": act_1,
                "rolloff_1bar_contribution": rol_1,
                "total_1bar_change": tot_1,
                "active_k_contribution": act_k,
                "rolloff_k_contribution": rol_k,
                "total_k_recovery": tot_k,
                "window_length": wlen_k,
            },
            {
                "contribution_regime_state": reg_1,
                "contribution_regime_state_k": reg_k,
                "recovery_window_state": rwin_st,
                "unknown_reason": u_rsn,
            },
            [],
        )

    def _empty_layer_a(self, periods: Sequence[int]) -> Dict[str, Any]:
        return {
            "active_1bar_contribution": {p: None for p in periods},
            "rolloff_1bar_contribution": {p: None for p in periods},
            "total_1bar_change": {p: None for p in periods},
            "active_k_contribution": {p: None for p in periods},
            "rolloff_k_contribution": {p: None for p in periods},
            "total_k_recovery": {p: None for p in periods},
            "window_length": {p: None for p in periods},
        }

    def run_segment(
        self,
        bars: Sequence[VisibleBar],
        ctx: CausalContext,
        cfg: CoreConfig,
    ) -> List[Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]]:
        st = self.init_state()
        out = []
        for b in bars:
            st, la, lb, lc = self.update(st, b, ctx, cfg)
            out.append((la, lb, lc))
        return out
