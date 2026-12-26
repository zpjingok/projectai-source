"""CORE.PRICE_PATH_EXTENDED@v1 — Zero-MA pure-OHLC/TR/ATR60 extended price path (W in {120, 168, 300, 600}).

Pure Python 3.9+ standard library only. ZERO MA imports, ZERO MA dependency.
Exact mathematical inheritance of CORE.PRICE_PATH_MINIMAL (W in {3, 5, 10, 20, 35, 60}).
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

from .binding import PRICE_PATH_EXT_HORIZONS_4, PRICE_PATH_LEGACY_HORIZONS_6

ALL_PRICE_PATH_HORIZONS_10: Tuple[int, ...] = PRICE_PATH_LEGACY_HORIZONS_6 + PRICE_PATH_EXT_HORIZONS_4


@dataclass
class PricePathExtState:
    segment_id: Optional[str] = None
    run_h: List[int] = field(default_factory=list)
    run_l: List[int] = field(default_factory=list)
    run_c: List[int] = field(default_factory=list)
    prefix_abs_dc: List[int] = field(default_factory=lambda: [0])
    run_tr: List[int] = field(default_factory=list)
    sum_tr60: int = 0
    had_gap_break: bool = False
    # Monotonic deques per horizon W: max_h (latest tie wins), min_l (latest tie wins)
    dq_max_h: Dict[int, Deque[int]] = field(default_factory=dict)
    dq_min_l: Dict[int, Deque[int]] = field(default_factory=dict)

    def ensure_horizons(self, horizons: Sequence[int]) -> None:
        for w in horizons:
            if w not in self.dq_max_h:
                self.dq_max_h[w] = deque()
                self.dq_min_l[w] = deque()

    def reset(self, *, gap_break: bool = False) -> None:
        self.run_h.clear()
        self.run_l.clear()
        self.run_c.clear()
        self.prefix_abs_dc = [0]
        self.run_tr.clear()
        self.sum_tr60 = 0
        for dq in self.dq_max_h.values():
            dq.clear()
        for dq in self.dq_min_l.values():
            dq.clear()
        if gap_break:
            self.had_gap_break = True


class PricePathExtendedEngine:
    """O(1)-amortized exact causal streaming price path engine across arbitrary pure-OHLC horizons."""

    def __init__(self, horizons: Sequence[int] = ALL_PRICE_PATH_HORIZONS_10) -> None:
        self.horizons: Tuple[int, ...] = tuple(int(w) for w in horizons)
        if any(w < 1 for w in self.horizons):
            raise ValueError(f"INVALID_HORIZON_IN:{self.horizons}")

    def init_state(self) -> PricePathExtState:
        st = PricePathExtState()
        st.ensure_horizons(self.horizons)
        return st

    def update_bar(
        self,
        state: PricePathExtState,
        *,
        segment_id: str,
        high_int: Optional[int],
        low_int: Optional[int],
        close_int: Optional[int],
        valid_ohlc: bool,
        gap_break: bool,
        direction: int = 1,
        atr60_override_scaled: Optional[float] = None,
    ) -> Dict[str, Any]:
        s = int(direction)
        if s not in (1, -1):
            raise ValueError(f"INVALID_DIRECTION:{direction}")
        state.ensure_horizons(self.horizons)

        if state.segment_id is not None and state.segment_id != segment_id:
            state.reset(gap_break=False)
            state.had_gap_break = False
        state.segment_id = segment_id

        usable = (
            bool(valid_ohlc)
            and high_int is not None
            and low_int is not None
            and close_int is not None
            and int(low_int) <= int(close_int) <= int(high_int)
        )
        if gap_break or not usable:
            state.reset(gap_break=bool(gap_break))
            if not usable:
                return self._empty_outputs()

        assert high_int is not None and low_int is not None and close_int is not None
        hi, li, ci = int(high_int), int(low_int), int(close_int)

        if state.run_c:
            prev_c = state.run_c[-1]
            tr_i = max(hi - li, abs(hi - prev_c), abs(li - prev_c))
            state.run_tr.append(tr_i)
            state.sum_tr60 += tr_i
            if len(state.run_tr) > 60:
                state.sum_tr60 -= state.run_tr[-61]
            state.prefix_abs_dc.append(state.prefix_abs_dc[-1] + abs(ci - prev_c))
        else:
            state.prefix_abs_dc = [0]

        idx = len(state.run_c)
        state.run_h.append(hi)
        state.run_l.append(li)
        state.run_c.append(ci)
        st = idx + 1

        # Update monotonic deques for max_h (<= pops older ties -> latest max wins)
        # and min_l (>= pops older ties -> latest min wins)
        for w in self.horizons:
            win_start = st - w
            dqh = state.dq_max_h[w]
            while dqh and dqh[0] < win_start:
                dqh.popleft()
            while dqh and state.run_h[dqh[-1]] <= hi:
                dqh.pop()
            dqh.append(idx)

            dql = state.dq_min_l[w]
            while dql and dql[0] < win_start:
                dql.popleft()
            while dql and state.run_l[dql[-1]] >= li:
                dql.pop()
            dql.append(idx)

        atr60_scaled: Optional[float] = None
        if atr60_override_scaled is not None:
            if math.isfinite(atr60_override_scaled) and atr60_override_scaled > 0.0:
                atr60_scaled = float(atr60_override_scaled)
        elif len(state.run_tr) >= 60 and state.sum_tr60 > 0:
            atr60_scaled = float(state.sum_tr60) / 60.0
        atr_ok = atr60_scaled is not None and atr60_scaled > 0.0

        out: Dict[str, Any] = {}
        for w in self.horizons:
            if st < w + 1:
                out[f"disp_w{w}"] = None
                out[f"plen_w{w}"] = None
                out[f"er_w{w}"] = None
                out[f"mae_w{w}"] = None
                out[f"dd_w{w}"] = None
                out[f"rec_w{w}"] = None
                out[f"ret_dur_w{w}"] = None
                continue

            c_prev_w = state.run_c[idx - w]
            net_int = s * (ci - c_prev_w)
            path_int = state.prefix_abs_dc[idx] - state.prefix_abs_dc[idx - w]
            out[f"er_w{w}"] = 0.0 if path_int == 0 else (float(abs(net_int)) / float(path_int))

            win_start = st - w
            max_h_pos = state.dq_max_h[w][0]
            min_l_pos = state.dq_min_l[w][0]
            max_h = state.run_h[max_h_pos]
            min_l = state.run_l[min_l_pos]

            if s == 1:
                fav_pos = max_h_pos
                dd_int = max(0, max_h - ci)
                rec_int = max(0, ci - min_l)
                mae_int = max(0, state.run_c[win_start] - min_l)
            else:
                fav_pos = min_l_pos
                dd_int = max(0, ci - min_l)
                rec_int = max(0, max_h - ci)
                mae_int = max(0, max_h - state.run_c[win_start])

            out[f"ret_dur_w{w}"] = idx - fav_pos
            if atr_ok:
                assert atr60_scaled is not None
                out[f"disp_w{w}"] = float(net_int) / atr60_scaled
                out[f"plen_w{w}"] = float(path_int) / atr60_scaled
                out[f"mae_w{w}"] = float(mae_int) / atr60_scaled
                out[f"dd_w{w}"] = float(dd_int) / atr60_scaled
                out[f"rec_w{w}"] = float(rec_int) / atr60_scaled
            else:
                out[f"disp_w{w}"] = None
                out[f"plen_w{w}"] = None
                out[f"mae_w{w}"] = None
                out[f"dd_w{w}"] = None
                out[f"rec_w{w}"] = None

        return out

    def _empty_outputs(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for w in self.horizons:
            for k in ("disp", "plen", "er", "mae", "dd", "rec", "ret_dur"):
                out[f"{k}_w{w}"] = None
        return out


def price_path_ext_table_col_specs() -> List[Tuple[str, str]]:
    cols: List[Tuple[str, str]] = [
        ("bar_id", "string"),
        ("symbol", "string"),
        ("symbol_group", "string"),
        ("contract_id", "string"),
        ("segment_id", "string"),
        ("bar_idx_in_segment", "int64"),
        ("close_ts", "int64"),
        ("available_at", "int64"),
        ("decision_at", "int64"),
        ("year", "int32"),
    ]
    for w in PRICE_PATH_EXT_HORIZONS_4:
        cols.extend(
            [
                (f"disp_w{w}", "float64"),
                (f"plen_w{w}", "float64"),
                (f"er_w{w}", "float64"),
                (f"mae_w{w}", "float64"),
                (f"dd_w{w}", "float64"),
                (f"rec_w{w}", "float64"),
                (f"ret_dur_w{w}", "int32"),
            ]
        )
    return cols
