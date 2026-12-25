"""CORE.PRICE_PATH_MINIMAL — Zero-MA pure-OHLC/TR/ATR60 price path control module (P1).

100% pure Python 3.9+ standard library. ZERO MA imports, ZERO MA dependency.
Exposes lossless causal OHLC access for downstream L lifecycle segmentation.
Outputs all 10 contracted features across horizon grid W in {3, 5, 10, 20, 35, 60}.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .contracts import (
    CausalContext,
    CoreConfig,
    VisibleBar,
    is_bar_ohlc_usable,
    validate_bar_causal_clock,
)


@dataclass
class PricePathState:
    segment_id: Optional[str] = None
    run_o: List[int] = field(default_factory=list)
    run_h: List[int] = field(default_factory=list)
    run_l: List[int] = field(default_factory=list)
    run_c: List[int] = field(default_factory=list)
    run_bar_idx: List[int] = field(default_factory=list)
    run_tr: List[int] = field(default_factory=list)
    sum_tr60: int = 0
    impulse_duration: Optional[int] = None
    had_gap_break: bool = False

    def reset(self, *, gap_break: bool = False) -> None:
        self.run_o.clear()
        self.run_h.clear()
        self.run_l.clear()
        self.run_c.clear()
        self.run_bar_idx.clear()
        self.run_tr.clear()
        self.sum_tr60 = 0
        self.impulse_duration = None
        if gap_break:
            self.had_gap_break = True

    def get_lossless_ohlc_tail(self, max_bars: Optional[int] = None) -> Dict[str, List[int]]:
        """Lossless causal OHLC buffer slice for future L lifecycle segmentation."""
        if max_bars is None or max_bars >= len(self.run_c):
            sl = slice(None)
        else:
            sl = slice(-int(max_bars), None)
        return {
            "bar_idx_in_segment": list(self.run_bar_idx[sl]),
            "open_int": list(self.run_o[sl]),
            "high_int": list(self.run_h[sl]),
            "low_int": list(self.run_l[sl]),
            "close_int": list(self.run_c[sl]),
        }


class PricePathMinimalModule:
    module_id: str = "CORE.PRICE_PATH_MINIMAL"
    core_free_parameter_count: int = 2

    def init_state(self) -> PricePathState:
        return PricePathState()

    def update(
        self,
        state: Optional[PricePathState],
        bar: VisibleBar,
        ctx: CausalContext,
        cfg: CoreConfig,
    ) -> Tuple[PricePathState, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        validate_bar_causal_clock(bar)
        if state is None:
            state = self.init_state()

        if state.segment_id is not None and state.segment_id != bar.segment_id:
            state.reset(gap_break=False)
            state.had_gap_break = False
        state.segment_id = bar.segment_id

        horizons = cfg.price_horizons
        s = ctx.direction_s

        usable = is_bar_ohlc_usable(bar)
        if bar.gap_break or not usable:
            state.reset(gap_break=bar.gap_break)
            if not usable:
                reason = "UNKNOWN_INVALID_OHLC_OR_PLACEHOLDER"
                return (
                    state,
                    self._empty_layer_a(horizons),
                    {"price_path_unknown_reason": reason},
                    [],
                )

        assert bar.open_int is not None and bar.high_int is not None
        assert bar.low_int is not None and bar.close_int is not None
        oi, hi, li, ci = int(bar.open_int), int(bar.high_int), int(bar.low_int), int(bar.close_int)

        if state.run_c:
            prev_c = state.run_c[-1]
            tr_i = max(hi - li, abs(hi - prev_c), abs(li - prev_c))
            state.run_tr.append(tr_i)
            state.sum_tr60 += tr_i
            if len(state.run_tr) > 60:
                state.sum_tr60 -= state.run_tr[-61]
            if s * (ci - prev_c) > 0:
                state.impulse_duration = 1 if state.impulse_duration is None else (state.impulse_duration + 1)
            else:
                state.impulse_duration = 0
        else:
            state.impulse_duration = None

        state.run_o.append(oi)
        state.run_h.append(hi)
        state.run_l.append(li)
        state.run_c.append(ci)
        state.run_bar_idx.append(bar.bar_idx_in_segment)

        st = len(state.run_c)
        # Resolve volatility denominator A_t in scaled integer units (sum_tr60 / 60) or override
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

        # 1-bar outputs
        signed_close_inc: Optional[float] = None
        range_atr: Optional[float] = None
        if atr_ok and st >= 2:
            assert atr60_scaled is not None
            signed_close_inc = float(s * (ci - state.run_c[-2])) / atr60_scaled
        if atr_ok:
            assert atr60_scaled is not None
            range_atr = float(hi - li) / atr60_scaled

        # Multi-horizon outputs over W in horizons
        disp_map: Dict[int, Optional[float]] = {}
        plen_map: Dict[int, Optional[float]] = {}
        er_map: Dict[int, Optional[float]] = {}
        mae_map: Dict[int, Optional[float]] = {}
        dd_map: Dict[int, Optional[float]] = {}
        rec_map: Dict[int, Optional[float]] = {}
        ret_dur_map: Dict[int, Optional[int]] = {}

        for w in horizons:
            if st < w + 1:
                disp_map[w] = None
                plen_map[w] = None
                er_map[w] = None
                mae_map[w] = None
                dd_map[w] = None
                rec_map[w] = None
                ret_dur_map[w] = None
                continue

            # Indices in run_* buffer: start_prev = st - 1 - w, window bars [st - w .. st - 1]
            c_prev_w = state.run_c[st - 1 - w]
            net_int = s * (ci - c_prev_w)
            path_int = 0
            for j in range(st - w, st):
                path_int += abs(state.run_c[j] - state.run_c[j - 1])

            er_map[w] = 0.0 if path_int == 0 else (float(abs(net_int)) / float(path_int))

            # Running favorable & adverse extremes inside [st - w .. st - 1]
            win_start = st - w
            if s == 1:
                fav_ext = state.run_h[win_start]
                fav_pos = win_start
                adv_ext = state.run_l[win_start]
                for j in range(win_start + 1, st):
                    hj = state.run_h[j]
                    if hj >= fav_ext:
                        fav_ext = hj
                        fav_pos = j
                    lj = state.run_l[j]
                    if lj < adv_ext:
                        adv_ext = lj
                dd_int = max(0, fav_ext - ci)
                rec_int = max(0, ci - adv_ext)
                mae_int = max(0, state.run_c[win_start] - adv_ext)
            else:
                fav_ext = state.run_l[win_start]
                fav_pos = win_start
                adv_ext = state.run_h[win_start]
                for j in range(win_start + 1, st):
                    lj = state.run_l[j]
                    if lj <= fav_ext:
                        fav_ext = lj
                        fav_pos = j
                    hj = state.run_h[j]
                    if hj > adv_ext:
                        adv_ext = hj
                dd_int = max(0, ci - fav_ext)
                rec_int = max(0, adv_ext - ci)
                mae_int = max(0, adv_ext - state.run_c[win_start])

            ret_dur_map[w] = (st - 1) - fav_pos

            if atr_ok:
                assert atr60_scaled is not None
                disp_map[w] = float(net_int) / atr60_scaled
                plen_map[w] = float(path_int) / atr60_scaled
                mae_map[w] = float(mae_int) / atr60_scaled
                dd_map[w] = float(dd_int) / atr60_scaled
                rec_map[w] = float(rec_int) / atr60_scaled
            else:
                disp_map[w] = None
                plen_map[w] = None
                mae_map[w] = None
                dd_map[w] = None
                rec_map[w] = None

        # Causal window [s0, t] MAE if observation_start_idx is provided and inside contiguous streak
        mae_s0: Optional[float] = None
        if ctx.observation_start_idx is not None and atr_ok and state.run_bar_idx:
            s0 = int(ctx.observation_start_idx)
            first_b = state.run_bar_idx[0]
            if first_b <= s0 <= bar.bar_idx_in_segment:
                rel_s0 = s0 - first_b
                if rel_s0 < st and state.run_bar_idx[rel_s0] == s0:
                    c_s0 = state.run_c[rel_s0]
                    if s == 1:
                        min_l = min(state.run_l[rel_s0:st])
                        mae_s0_int = max(0, c_s0 - min_l)
                    else:
                        max_h = max(state.run_h[rel_s0:st])
                        mae_s0_int = max(0, max_h - c_s0)
                    assert atr60_scaled is not None
                    mae_s0 = float(mae_s0_int) / atr60_scaled

        layer_a: Dict[str, Any] = {
            "signed_displacement_atr": disp_map,
            "path_length_atr": plen_map,
            "efficiency_ratio": er_map,
            "max_adverse_excursion_so_far": mae_map,
            "max_adverse_excursion_since_s0": mae_s0,
            "drawdown_from_running_extreme": dd_map,
            "recovery_from_running_extreme": rec_map,
            "signed_close_increment": signed_close_inc,
            "range_atr": range_atr,
            "impulse_duration": state.impulse_duration,
            "retracement_duration": ret_dur_map,
            "atr60_raw_computed": (atr60_scaled / float(bar.price_scale)) if atr_ok and atr60_scaled is not None else None,
        }
        layer_b: Dict[str, Any] = {
            "price_path_unknown_reason": atr_reason if not atr_ok else "NONE",
            "streak_valid": st,
        }
        return state, layer_a, layer_b, []

    def _empty_layer_a(self, horizons: Sequence[int]) -> Dict[str, Any]:
        return {
            "signed_displacement_atr": {w: None for w in horizons},
            "path_length_atr": {w: None for w in horizons},
            "efficiency_ratio": {w: None for w in horizons},
            "max_adverse_excursion_so_far": {w: None for w in horizons},
            "max_adverse_excursion_since_s0": None,
            "drawdown_from_running_extreme": {w: None for w in horizons},
            "recovery_from_running_extreme": {w: None for w in horizons},
            "signed_close_increment": None,
            "range_atr": None,
            "impulse_duration": None,
            "retracement_duration": {w: None for w in horizons},
            "atr60_raw_computed": None,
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
