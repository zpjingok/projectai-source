"""Fixed-Exit Primitive Benchmark & Phase 2 Causal Dynamic Stop-Ratchet Learner (v5.9.3).

Layer 1 (v5.3–v5.8.4, preserved 100% intact for backward compatibility & forward_xray):
- `FrozenEntry`, `ExitTradeRecord`, `ExitMenuSummary`, `_simulate_single_trade_exit`,
  `summarize_exit_records`, `evaluate_fixed_exit_menu`.

Layer 2 (v5.9.3 — Dedicated Role Pool Isolation, Relative Decay Guardrails, Contract-Native Purged OOF & D-75 Sub-Bar Locks):
- Strict Entry/Exit Orthogonal Decoupling: zero new entries, zero direction flips, zero TP
  lowering (preserves full `+tp_mult * sigma` right-tail upside!).
- Single-Underlying Causal Non-Overlapping Episode Filter (`C-01`): unifies training scoring,
  contract gate, paired right-tail / bootstrap tests, and portfolio simulation across rollover segments.
- Contract-Native Right-Truncated Purged OOF Learning (`C-02`): fits inner folds strictly on
  `entry_ts < v0` trajectories right-censored at `cutoff_close_ts <= v0` (0-bit cross-fold leakage).
- First-Principles Canonical Prior Grid + Occam Simple Controls (`C-03`): includes `NoOp (0p)`,
  `G1_wide_fixed (2p)`, `G1_wide_trail (3p)`, and `G2` post-2R floor+trail (`4p/5p`) with explicit
  `0.015R * n_free_params` complexity penalty and Winsorized-Top-5% (`+1.90R` cap) robustness guardrail.
- 100% Log-Mirror-Symmetric `0.20R` Stop-Side Clamp Buffer (`C-04`) & `next_open` Same-Direction
  One-Word Limit-Lock Rejection (`blocked_limit_lock`, `C-05`).
- Self-Calibrating `D-75` Data-Driven Sub-Bar Integrity & Break Lock (`C-06`, zero clock hardcoding)
  and Unbiased Right-Truncation-Safe Competing-Hazard Negative Sampling (`s + H_rev < n_avail`, `C-07`).
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence, TypeVar

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression

from .data_guard import (
    ARCHIVE_CORE_28,
    ARCHIVE_DOMESTIC_SPECS,
    DESIGN_2025_START_TS,
    MT4_FORBIDDEN_TRAIN_SYMBOLS,
    NIGHT_CLOSE_MINUTES,
    DataBoundaryViolation,
    OHLCVSeries,
    compute_bars_and_ts_to_major_break,
    normalize_code,
)
from .labels import (
    BARRIER_CLEAN_15_075,
    BarrierSpec,
)

# ---------------------------------------------------------------------------
# Layer 1 (v5.3 - v5.8.4): Fixed-Exit Primitives (100% Backward-Compatible)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FrozenEntry:
    bar_idx: int
    direction: int       # +1 long, -1 short
    entry_price: float
    initial_stop: float  # initial stop price defining 1R = |entry - stop|
    sigma_price: float   # robust slow vol in price units at entry
    fill_at_open: bool = False  # v5.8.4 Patch 7.3: True when filled at open_ts[bar_idx] (scan includes bar_idx itself!)


@dataclass
class ExitTradeRecord:
    entry_idx: int
    exit_idx: int
    direction: int
    bars_held: int
    exit_reason: str
    gross_r: float
    net_1t_r: float
    net_2t_r: float
    mfe_r: float
    mae_r: float
    capture_efficiency: float


@dataclass
class ExitMenuSummary:
    exit_name: str
    n_trades: int
    total_net_1t_r: float
    mean_net_1t_r: float
    total_net_2t_r: float
    ex_top5pct_net_1t_r: float
    win_rate_1t: float
    true_stop_rate: float
    median_capture_eff_on_favorable: float
    median_bars_held: float
    n_censored_or_unsettled: int = 0
    unsettled_mtm_total_net_1t_r: float = 0.0


def _simulate_single_trade_exit(
    series: OHLCVSeries,
    entry: FrozenEntry,
    *,
    mode: str,
    max_hold_bars: int = 120,
    fixed_tp_r: float | None = None,
    trail_k_sigma: float = 2.5,
    bars_to_break: np.ndarray | None = None,
    flat_unprotected_before_break: bool = False,
) -> ExitTradeRecord:
    """Strictly causal bar-by-bar exit simulator with limit-lock deferral & clamped trailing stop."""
    n = series.n
    o, h, l, c = series.open, series.high, series.low, series.close
    lock_dir = (
        series.limit_lock_dir
        if series.limit_lock_dir is not None
        else np.zeros(n, dtype=np.int8)
    )
    tick = series.cost_spec.tick
    d = entry.direction
    ep = entry.entry_price
    risk = max(abs(ep - entry.initial_stop), tick)
    sig = max(entry.sigma_price, tick)
    cost_1t = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)
    cost_2t = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)

    active_sl = entry.initial_stop
    tp_price = (ep + d * fixed_tp_r * risk) if fixed_tp_r is not None else None
    best_fav_price = ep
    mfe_r = 0.0
    mae_r = 0.0
    start_j = entry.bar_idx if entry.fill_at_open else (entry.bar_idx + 1)
    raw_end = (entry.bar_idx + max_hold_bars - 1) if entry.fill_at_open else (entry.bar_idx + max_hold_bars)
    end_limit = min(n - 1, max(start_j, raw_end))
    exit_idx = end_limit
    exit_price = float(c[exit_idx])
    reason = "max_hold"
    trail_moved = False
    exited_in_loop = False

    def _apply_close_limit_deferral(idx_now: int, close_px: float, base_reason: str) -> tuple[int, float, str]:
        """Defer close-of-bar exits when bar closes adversely limit-locked (`lock_dir == -d`), matching `labels.py`."""
        if int(lock_dir[idx_now]) == -d:
            k_un = idx_now + 1
            while k_un < n and int(lock_dir[k_un]) == -d:
                k_un += 1
            if k_un >= n:
                e_idx = max(0, n - 1)
                e_px = max(tick, float(c[e_idx]) - d * 2.0 * tick)
                return e_idx, e_px, "unsettled_limit_lock_eof"
            e_px = max(tick, float(o[k_un]) - d * 2.0 * tick)
            return k_un, e_px, f"{base_reason}_limit_deferred"
        return idx_now, close_px, base_reason

    for j in range(start_j, end_limit + 1):
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])

        # 1) Open gap past active stop FIRST (v5.6/v5.8.3: directional adverse limit lock `lock_dir == -d`)
        if (d == 1 and oj <= active_sl) or (d == -1 and oj >= active_sl):
            if int(lock_dir[j]) == -d:
                k_un = j + 1
                while k_un < n and int(lock_dir[k_un]) == -d:
                    k_un += 1
                if k_un >= n:
                    exit_idx = max(0, n - 1)
                    exit_price = max(tick, float(c[exit_idx]) - d * 2.0 * tick)
                    reason = "unsettled_limit_lock_eof"
                else:
                    exit_idx = k_un
                    exit_price = max(tick, float(o[exit_idx]) - d * 2.0 * tick)
                    reason = "sl_limit_deferred"
            else:
                exit_idx = j
                exit_price = oj
                reason = "sl_gap"
            mae_r = max(mae_r, d * (ep - exit_price) / risk)
            exited_in_loop = True
            break

        # 2) Open gap past fixed TP
        if tp_price is not None and ((d == 1 and oj >= tp_price) or (d == -1 and oj <= tp_price)):
            exit_idx = j
            exit_price = oj
            reason = "tp_gap"
            mfe_r = max(mfe_r, d * (exit_price - ep) / risk)
            exited_in_loop = True
            break

        # 3) Intra-bar stop / TP (worst-case stop priority on dual touch)
        hit_sl = (d == 1 and lj <= active_sl) or (d == -1 and hj >= active_sl)
        hit_tp = tp_price is not None and ((d == 1 and hj >= tp_price) or (d == -1 and lj <= tp_price))

        if hit_sl:
            exit_idx = j
            exit_price = active_sl
            reason = "sl_trail" if trail_moved else "sl_initial"
            mae_r = max(mae_r, d * (ep - (lj if d == 1 else hj)) / risk)
            exited_in_loop = True
            break
        if hit_tp:
            exit_idx = j
            exit_price = float(tp_price)
            reason = "tp_hit"
            mfe_r = max(mfe_r, d * (exit_price - ep) / risk)
            exited_in_loop = True
            break

        if d == 1:
            best_fav_price = max(best_fav_price, hj)
            mfe_r = max(mfe_r, (hj - ep) / risk)
            mae_r = max(mae_r, (ep - lj) / risk)
        else:
            best_fav_price = min(best_fav_price, lj)
            mfe_r = max(mfe_r, (ep - lj) / risk)
            mae_r = max(mae_r, (hj - ep) / risk)

        # 4) Close-of-bar policies (v5.6.1: adverse limit-lock deferral aligned with `labels.py`)
        if mode == "fixed_horizon" and (j - entry.bar_idx) >= max_hold_bars:
            exit_idx, exit_price, reason = _apply_close_limit_deferral(j, cj, "horizon_close")
            mae_r = max(mae_r, d * (ep - exit_price) / risk)
            exited_in_loop = True
            break

        if flat_unprotected_before_break and bars_to_break is not None:
            unrealized_r = d * (cj - ep) / risk
            if bars_to_break[j] < 1.0 and unrealized_r < 0.5:
                exit_idx, exit_price, reason = _apply_close_limit_deferral(j, cj, "d75_pre_break_flat")
                mae_r = max(mae_r, d * (ep - exit_price) / risk)
                exited_in_loop = True
                break

        # Trailing stop update (strictly clamped on stop side of current close cj!)
        if mode == "wide_trail":
            cand_sl = best_fav_price - d * trail_k_sigma * sig
            if d == 1:
                cand_sl = min(cand_sl, cj - tick)
                if cand_sl > active_sl:
                    active_sl = cand_sl
                    trail_moved = True
            else:
                cand_sl = max(cand_sl, cj + tick)
                if cand_sl < active_sl:
                    active_sl = cand_sl
                    trail_moved = True

    if not exited_in_loop:
        base_end_reason = "data_end_censored" if (raw_end >= n) else "max_hold"
        exit_idx, exit_price, reason = _apply_close_limit_deferral(end_limit, float(c[end_limit]), base_end_reason)
        mae_r = max(mae_r, d * (ep - exit_price) / risk)

    gross_r = d * (exit_price - ep) / risk
    net_1t = gross_r - cost_1t / risk
    net_2t = gross_r - cost_2t / risk
    cap_eff = net_1t / mfe_r if mfe_r > 1e-6 else 0.0
    return ExitTradeRecord(
        entry_idx=entry.bar_idx,
        exit_idx=exit_idx,
        direction=d,
        bars_held=max(1, exit_idx - entry.bar_idx + (1 if entry.fill_at_open else 0)),
        exit_reason=reason,
        gross_r=gross_r,
        net_1t_r=net_1t,
        net_2t_r=net_2t,
        mfe_r=mfe_r,
        mae_r=mae_r,
        capture_efficiency=cap_eff,
    )


def summarize_exit_records(exit_name: str, records: Sequence[ExitTradeRecord]) -> ExitMenuSummary:
    """Summarize settled trades separately from cutoff-censored / EOF-limit-locked unsettled trades (v5.8.3)."""
    if not records:
        return ExitMenuSummary(exit_name, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0.0)
    unsettled_reasons = ("data_end_censored", "unsettled_limit_lock_eof")
    settled = [r for r in records if r.exit_reason not in unsettled_reasons]
    unsettled = [r for r in records if r.exit_reason in unsettled_reasons]
    unsettled_mtm_sum = float(sum(r.net_1t_r for r in unsettled))
    if not settled:
        return ExitMenuSummary(
            exit_name=exit_name,
            n_trades=0,
            total_net_1t_r=0.0,
            mean_net_1t_r=0.0,
            total_net_2t_r=0.0,
            ex_top5pct_net_1t_r=0.0,
            win_rate_1t=0.0,
            true_stop_rate=0.0,
            median_capture_eff_on_favorable=0.0,
            median_bars_held=0.0,
            n_censored_or_unsettled=len(unsettled),
            unsettled_mtm_total_net_1t_r=unsettled_mtm_sum,
        )
    n1 = np.array([r.net_1t_r for r in settled], dtype=np.float64)
    n2 = np.array([r.net_2t_r for r in settled], dtype=np.float64)
    sn1 = np.sort(n1)
    k_drop = max(0, int(np.floor(0.05 * sn1.size)))
    ex_top5 = float(np.sum(sn1[: sn1.size - k_drop]))
    fav_caps = [r.capture_efficiency for r in settled if r.mfe_r >= 1.0]
    true_stops = sum(1 for r in settled if r.exit_reason in ("sl_initial", "sl_gap", "sl_limit_deferred"))
    return ExitMenuSummary(
        exit_name=exit_name,
        n_trades=len(settled),
        total_net_1t_r=float(np.sum(n1)),
        mean_net_1t_r=float(np.mean(n1)),
        total_net_2t_r=float(np.sum(n2)),
        ex_top5pct_net_1t_r=ex_top5,
        win_rate_1t=float(np.mean(n1 > 0.0)),
        true_stop_rate=float(true_stops) / float(len(settled)),
        median_capture_eff_on_favorable=float(np.median(fav_caps)) if fav_caps else 0.0,
        median_bars_held=float(np.median([r.bars_held for r in settled])),
        n_censored_or_unsettled=len(unsettled),
        unsettled_mtm_total_net_1t_r=unsettled_mtm_sum,
    )


def evaluate_fixed_exit_menu(
    series: OHLCVSeries,
    entries: Sequence[FrozenEntry],
    *,
    is_24x7: bool = False,
) -> dict[str, ExitMenuSummary]:
    """Benchmark 4 parsimonious fixed exit primitives on identical frozen entries."""
    b2b, _ = compute_bars_and_ts_to_major_break(
        series.close_ts, series.tf_seconds, series.code, is_24x7=is_24x7
    )
    configs = [
        ("short_fixed_8b", dict(mode="fixed_horizon", max_hold_bars=8)),
        ("sym_tp1_sl1_12b", dict(mode="fixed_horizon", max_hold_bars=12, fixed_tp_r=1.0)),
        ("wide_trail_2.5sig", dict(mode="wide_trail", max_hold_bars=120, trail_k_sigma=2.5)),
        (
            "wide_trail_plus_d75",
            dict(
                mode="wide_trail",
                max_hold_bars=120,
                trail_k_sigma=2.5,
                bars_to_break=b2b,
                flat_unprotected_before_break=True,
            ),
        ),
    ]
    out: dict[str, ExitMenuSummary] = {}
    for name, kw in configs:
        recs = [_simulate_single_trade_exit(series, e, **kw) for e in entries]
        out[name] = summarize_exit_records(name, recs)
    return out


# ---------------------------------------------------------------------------
# Layer 2 (v5.9.1): Phase 2 Causal Dynamic Stop Ratchet & Nested Pure-OOF Engine
# ---------------------------------------------------------------------------

PHASE2_PATH_FEATURE_NAMES: tuple[str, ...] = (
    "tau_norm",
    "cur_ret_r",
    "drift_t_stat",
    "bars_since_peak_ratio",
    "mfe_r_so_far",
    "mae_r_so_far",
    "giveback_frac_safe",
    "wick_against_r",
    "body_momentum_r",
    "vol_expansion_ratio_k",
)

_IDX_TAU_NORM: int = 0
_IDX_CUR_RET_R: int = 1
_IDX_DRIFT_T: int = 2
_IDX_BARS_SINCE_PEAK: int = 3
_IDX_MFE_R: int = 4
_IDX_MAE_R: int = 5
_IDX_GIVEBACK_SAFE: int = 6
_IDX_WICK_AGAINST_R: int = 7
_IDX_BODY_MOM_R: int = 8
_IDX_VOL_EXP_K: int = 9

# Dimensionless stop-side buffer in log-R units (`0.20 R`, C-04), ensuring `active_sl`
# never clamps hair-trigger close to an inverted-hammer bar close while preserving
# 100% exact `< 1e-13` log-reflection (`P -> P_0^2 / P`) mirror symmetry!
STOP_SIDE_CLAMP_BUFFER_R: float = 0.20
OCCAM_FREE_PARAM_PENALTY_R: float = 0.015
WINSOR_TOP_PCT: float = 0.05
WINSOR_PHASE1_TP_CAP_R: float = 1.90
TAU_NORM_REF_HORIZON: int = 16
HAZARD_REV_LOOKAHEAD_BARS: int = 6

_BARE_DOMESTIC_CONTRACT_RE = re.compile(r"^([A-Za-z]{1,2})\d{3,4}$")
_PRODUCT_TO_CANONICAL_CODE: dict[str, str] = {}
for _c_known in tuple(ARCHIVE_CORE_28) + tuple(ARCHIVE_DOMESTIC_SPECS.keys()) + tuple(NIGHT_CLOSE_MINUTES.keys()):
    if "." in _c_known:
        _prod = _c_known.split(".", 1)[1]
        _PRODUCT_TO_CANONICAL_CODE.setdefault(_prod.lower(), _c_known)


def normalize_underlying_symbol(symbol: str) -> str:
    """Normalize index, continuous, or specific contract code (incl. bare `rb2405`) to underlying symbol (`SHFE.rb`)."""
    norm = normalize_code(symbol)
    if "." not in norm:
        m = _BARE_DOMESTIC_CONTRACT_RE.match(norm)
        if m:
            prod_l = m.group(1).lower()
            if prod_l in _PRODUCT_TO_CANONICAL_CODE:
                return _PRODUCT_TO_CANONICAL_CODE[prod_l]
            return prod_l
    return norm


def compute_winsorized_top_pct_net_r(
    net_r: Sequence[float] | np.ndarray,
    weights: Sequence[float] | np.ndarray | None = None,
    *,
    top_pct: float = WINSOR_TOP_PCT,
    cap_r: float = WINSOR_PHASE1_TP_CAP_R,
) -> float:
    """Cap top `ceil(top_pct * N)` trades' per-unit net R back to Phase 1 ceiling `+1.90R` (rather than 0.0R deletion)."""
    r_arr = np.asarray(net_r, dtype=np.float64)
    n = int(r_arr.size)
    if n == 0:
        return 0.0
    w_arr = np.ones(n, dtype=np.float64) if weights is None else np.asarray(weights, dtype=np.float64)
    if w_arr.shape[0] != n:
        raise ValueError(f"weights length {w_arr.shape[0]} != net_r length {n}")
    w_net = w_arr * r_arr
    if n < 5 or float(top_pct) <= 0.0:
        return float(np.sum(w_net))
    k_top = max(1, int(np.ceil(float(top_pct) * n)))
    order = np.argsort(w_net, kind="mergesort")
    top_idx = order[-k_top:]
    winsor_w_net = w_net.copy()
    winsor_w_net[top_idx] = np.minimum(w_net[top_idx], w_arr[top_idx] * float(cap_r))
    return float(np.sum(winsor_w_net))


class StopRatchetPolicy(Protocol):
    """Causal end-of-bar stop-ratchet proposer in Directed Log-R units (`-1.0` = initial SL)."""

    @property
    def policy_name(self) -> str: ...

    def effective_barrier(self, base_barrier: BarrierSpec) -> BarrierSpec: ...

    def effective_horizon(self, base_horizon: int) -> int: ...

    def propose_stop_r(
        self,
        *,
        step_k: int,
        feat_vec: np.ndarray,
        active_sl_r: float,
        exante_cost_1t_r: float,
    ) -> float: ...

    def to_spec_dict(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class NoOpStopRatchet:
    """Fixed Phase 1 stop (`-1.0 R`); reproduces `labels.py` `compute_barrier_outcomes` bit-for-bit."""

    @property
    def policy_name(self) -> str:
        return "noop_fixed_barrier"

    def effective_barrier(self, base_barrier: BarrierSpec) -> BarrierSpec:
        return base_barrier

    def effective_horizon(self, base_horizon: int) -> int:
        return int(base_horizon)

    def propose_stop_r(
        self,
        *,
        step_k: int,
        feat_vec: np.ndarray,
        active_sl_r: float,
        exante_cost_1t_r: float,
    ) -> float:
        return -1.0

    def to_spec_dict(self) -> dict[str, Any]:
        return {"family": "noop", "n_free_params": 0, "params": {}}


@dataclass(frozen=True)
class ParametricStopRatchet:
    """Parsimonious <=5-free-parameter transparent stop ratchet (v5.9.1 Post-2R Profit-Floor Edition).

    100% indivisible 1-lot executable (`stall_min_step`, `post_2r_floor_r`, `trail_drawback_r`,
    `tp_cap_r`, `max_hold_bars` <= 5 explicit free parameters):
    - `< +2.0R`: Strictly obeys bounded-barrier optional stopping inequality (NO `< +2.0R` breakeven
      push in the v5.9.1 search grid; optional bar `2..3` extreme early-stall micro-loss tighten
      `stall_min_step in {0, 2}`, `stall_sl_r in {-0.55, -0.65}`).
    - `>= +2.0R`: Dual-stage Post-2R Positive Profit Floor + Single-Contract Chandelier Trail:
      Once historical `mfe_r_so_far >= 2.0`, immediately activates hard positive profit cushion
      `SL_cand(k) = max(post_2r_floor_r, mfe_r_so_far - trail_drawback_r)` (`post_2r_floor_r in {+0.85R, +1.10R}`,
      `trail_drawback_r in {1.5R, 1.8R, 2.2R}`), with single-contract lifespan-matched upper bound
      `tp_cap_r in {4.5R, 5.5R}` and `max_hold_bars in {12, 16}`.
    """

    stall_min_step: int = 0          # 0 = off, else 2 or 3
    stall_mfe_cap_r: float = 0.35    # Fixed friction-zone MFE threshold in R (0.35 R)
    stall_sl_r: float = -0.55        # Tightened micro-loss stop in R (-0.55 or -0.65)
    be_trigger_mfe_r: float = 0.0    # 0.0 = off (kept ONLY for legacy capped-2R ablation control!)
    be_lock_offset_r: float = 0.08   # Legacy breakeven floor offset in R
    post_2r_floor_r: float = 0.0     # v5.9.1: Post-2R guaranteed positive profit floor (+0.85 R or +1.10 R)
    tp_cap_r: float = 2.0            # >= 2.0 R (NEVER < 2.0 R; 4.5 R or 5.5 R in v5.9.1)
    trail_drawback_r: float = 0.0    # 0.0 = off; >0 trails `max(post_2r_floor_r, MFE_r - trail_drawback_r)` once `MFE_r >= 2.0`
    max_hold_bars: int = 8           # >= 8 bars (12 or 16 bars in v5.9.1)

    def __post_init__(self) -> None:
        if float(self.tp_cap_r) < 2.0 - 1e-9:
            raise ValueError(f"Phase 2 forbids lowering +2.0R (+1.5sigma) TP upper bound; got tp_cap_r={self.tp_cap_r}")
        if int(self.max_hold_bars) < 8:
            raise ValueError(f"max_hold_bars must be >= 8, got {self.max_hold_bars}")

    @property
    def policy_name(self) -> str:
        base = (
            f"parametric_k{self.stall_min_step}_sl{self.stall_sl_r:.2f}_"
            f"fl{self.post_2r_floor_r:.2f}"
        )
        if float(self.be_trigger_mfe_r) > 0.0:
            base += f"_be{self.be_trigger_mfe_r:.2f}_lk{self.be_lock_offset_r:.2f}"
        if (
            float(self.tp_cap_r) > 2.0 + 1e-9
            or float(self.trail_drawback_r) > 0.0
            or float(self.post_2r_floor_r) > 0.0
            or int(self.max_hold_bars) > 8
        ):
            return f"{base}_tp{self.tp_cap_r:.1f}_tr{self.trail_drawback_r:.2f}_h{self.max_hold_bars}"
        return base

    def effective_barrier(self, base_barrier: BarrierSpec) -> BarrierSpec:
        req_tp_mult = max(float(base_barrier.tp_mult), float(self.tp_cap_r) * float(base_barrier.sl_mult))
        if abs(req_tp_mult - float(base_barrier.tp_mult)) <= 1e-12:
            return base_barrier
        return BarrierSpec(
            name=f"{base_barrier.name}_tp{self.tp_cap_r:.1f}r",
            tp_mult=req_tp_mult,
            sl_mult=float(base_barrier.sl_mult),
        )

    def effective_horizon(self, base_horizon: int) -> int:
        return max(int(base_horizon), int(self.max_hold_bars))

    def propose_stop_r(
        self,
        *,
        step_k: int,
        feat_vec: np.ndarray,
        active_sl_r: float,
        exante_cost_1t_r: float,
    ) -> float:
        cur_r = float(feat_vec[_IDX_CUR_RET_R])
        mfe_r = float(feat_vec[_IDX_MFE_R])
        body_mom = float(feat_vec[_IDX_BODY_MOM_R])
        cand = float(active_sl_r)

        # Mechanism A: Optional early-stall micro-loss tighten (bars 2..3 only when stall_min_step > 0)
        if self.stall_min_step > 0 and self.stall_min_step <= int(step_k) <= 3:
            if mfe_r < float(self.stall_mfe_cap_r) and cur_r <= -0.10 and body_mom <= 0.0:
                cand = max(cand, float(self.stall_sl_r))

        # Legacy ablation control B1 (disabled `be_trigger_mfe_r == 0.0` in all v5.9.1 candidates)
        if float(self.be_trigger_mfe_r) > 0.0 and mfe_r >= float(self.be_trigger_mfe_r):
            lock_r = max(float(exante_cost_1t_r) + 0.02, float(self.be_lock_offset_r))
            cand = max(cand, lock_r)

        # Mechanism B2 (v5.9.1): Post-2R Guaranteed Profit Floor + Monotonic Chandelier Trail
        if mfe_r >= 2.0:
            if float(self.post_2r_floor_r) > 0.0:
                cand = max(cand, float(self.post_2r_floor_r))
            if float(self.trail_drawback_r) > 0.0:
                cand = max(cand, mfe_r - float(self.trail_drawback_r))

        return cand

    @property
    def family_role(self) -> str:
        is_no_stall = int(self.stall_min_step) <= 0
        is_no_be = float(self.be_trigger_mfe_r) <= 0.0
        is_no_floor = float(self.post_2r_floor_r) <= 0.0
        is_no_trail = float(self.trail_drawback_r) <= 0.0
        if is_no_stall and is_no_be and is_no_floor and is_no_trail:
            if abs(float(self.tp_cap_r) - 2.0) <= 1e-9 and int(self.max_hold_bars) == 8:
                return "noop"
            return "g1_wide_fixed"
        if is_no_stall and is_no_be and is_no_floor and not is_no_trail:
            return "g1_wide_trail"
        return "g2_post2r_ratchet"

    @property
    def explicit_free_param_names(self) -> list[str]:
        role = self.family_role
        if role == "noop":
            return []
        if role == "g1_wide_fixed":
            return ["tp_cap_r", "max_hold_bars"]
        if role == "g1_wide_trail":
            return ["trail_drawback_r", "tp_cap_r", "max_hold_bars"]
        names: list[str] = []
        if int(self.stall_min_step) > 0:
            names.append("stall_min_step_switch")
        if float(self.be_trigger_mfe_r) > 0.0:
            names.extend(["be_trigger_mfe_r", "be_lock_offset_r"])
        if float(self.post_2r_floor_r) > 0.0:
            names.append("post_2r_floor_r")
        if float(self.trail_drawback_r) > 0.0:
            names.append("trail_drawback_r")
        names.extend(["tp_cap_r", "max_hold_bars"])
        return names

    @property
    def n_free_params(self) -> int:
        return len(self.explicit_free_param_names)

    def to_spec_dict(self) -> dict[str, Any]:
        return {
            "family": "parametric",
            "family_role": self.family_role,
            "n_free_params": int(self.n_free_params),
            "explicit_free_param_names": self.explicit_free_param_names,
            "params": {
                "stall_min_step": int(self.stall_min_step),
                "stall_mfe_cap_r": float(self.stall_mfe_cap_r),
                "stall_sl_r": float(self.stall_sl_r),
                "post_2r_floor_r": float(self.post_2r_floor_r),
                "trail_drawback_r": float(self.trail_drawback_r),
                "tp_cap_r": float(self.tp_cap_r),
                "max_hold_bars": int(self.max_hold_bars),
                "be_trigger_mfe_r": float(self.be_trigger_mfe_r),
                "be_lock_offset_r": float(self.be_lock_offset_r),
            },
        }


@dataclass
class HazardModelStopRatchet:
    """Unbiased Regularized Logistic Competing-Hazard Stop Ratchet (`p_stall` & `p_rev`, v5.9.1).

    Fixes all 3 v5.9.0 statistical estimation biases (Section 3.3.3):
    1. Per-trade equal weighting (`sample_weight = 1.0 / n_steps_in_trade_domain`) so multi-bar
       slow choppy trades never monopolize cross-entropy gradients.
    2. Independent sub-manifold standardization (`stall_feat_mean/std` vs `rev_feat_mean/std`).
    3. Pure future `[k+1 .. H_sandbox]` causal reversal label (`fut_advance < +0.5R` AND
       `fut_drawdown_from_close >= 1.2R`), sampled & triggered ONLY when `mfe_r_so_far >= 2.0`
       and `cur_ret_r > post_2r_floor_r + 0.15`, always backed by `post_2r_floor_r` positive cushion.
    """

    stall_feat_mean: np.ndarray
    stall_feat_std: np.ndarray
    rev_feat_mean: np.ndarray
    rev_feat_std: np.ndarray
    stall_model: LogisticRegression | None
    rev_model: LogisticRegression | None
    tau_stall: float = 0.72
    tau_rev: float = 0.55
    stall_sl_r: float = -0.55
    post_2r_floor_r: float = 0.85
    tp_cap_r: float = 5.5
    trail_wide_r: float = 1.8
    max_hold_bars: int = 16

    @property
    def policy_name(self) -> str:
        return (
            f"hazard_logistic_ts{self.tau_stall:.2f}_tr{self.tau_rev:.2f}_"
            f"fl{self.post_2r_floor_r:.2f}_tp{self.tp_cap_r:.1f}_tw{self.trail_wide_r:.2f}_h{self.max_hold_bars}"
        )

    def effective_barrier(self, base_barrier: BarrierSpec) -> BarrierSpec:
        req_tp_mult = max(float(base_barrier.tp_mult), float(self.tp_cap_r) * float(base_barrier.sl_mult))
        if abs(req_tp_mult - float(base_barrier.tp_mult)) <= 1e-12:
            return base_barrier
        return BarrierSpec(
            name=f"{base_barrier.name}_tp{self.tp_cap_r:.1f}r",
            tp_mult=req_tp_mult,
            sl_mult=float(base_barrier.sl_mult),
        )

    def effective_horizon(self, base_horizon: int) -> int:
        return max(int(base_horizon), int(self.max_hold_bars))

    def _transform_stall(self, feat_vec: np.ndarray) -> np.ndarray:
        z = (np.asarray(feat_vec, dtype=np.float64) - self.stall_feat_mean) / np.maximum(self.stall_feat_std, 1e-8)
        return np.clip(z, -6.0, 6.0).reshape(1, -1)

    def _transform_rev(self, feat_vec: np.ndarray) -> np.ndarray:
        z = (np.asarray(feat_vec, dtype=np.float64) - self.rev_feat_mean) / np.maximum(self.rev_feat_std, 1e-8)
        return np.clip(z, -6.0, 6.0).reshape(1, -1)

    def predict_hazards(self, feat_vec: np.ndarray) -> tuple[float, float]:
        p_st = (
            float(self.stall_model.predict_proba(self._transform_stall(feat_vec))[0, 1])
            if self.stall_model is not None
            else 0.0
        )
        p_rv = (
            float(self.rev_model.predict_proba(self._transform_rev(feat_vec))[0, 1])
            if self.rev_model is not None
            else 0.0
        )
        return p_st, p_rv

    def propose_stop_r(
        self,
        *,
        step_k: int,
        feat_vec: np.ndarray,
        active_sl_r: float,
        exante_cost_1t_r: float,
    ) -> float:
        _ = exante_cost_1t_r
        cur_r = float(feat_vec[_IDX_CUR_RET_R])
        mfe_r = float(feat_vec[_IDX_MFE_R])
        cand = float(active_sl_r)

        if 1 <= int(step_k) <= 3 and mfe_r < 0.45 and cur_r <= -0.08 and self.stall_model is not None:
            p_st = float(self.stall_model.predict_proba(self._transform_stall(feat_vec))[0, 1])
            if p_st >= float(self.tau_stall):
                cand = max(cand, float(self.stall_sl_r))

        if mfe_r >= 2.0:
            if float(self.post_2r_floor_r) > 0.0:
                cand = max(cand, float(self.post_2r_floor_r))
            if float(self.trail_wide_r) > 0.0:
                cand = max(cand, mfe_r - float(self.trail_wide_r))
            if self.rev_model is not None and cur_r > float(self.post_2r_floor_r) + 0.15:
                p_rv = float(self.rev_model.predict_proba(self._transform_rev(feat_vec))[0, 1])
                if p_rv >= float(self.tau_rev):
                    tight_dd = max(0.95, 0.55 * float(self.trail_wide_r))
                    cand = max(cand, float(self.post_2r_floor_r), mfe_r - tight_dd)

        return cand

    @property
    def n_free_params(self) -> int:
        n_grid = 4  # post_2r_floor_r, trail_wide_r, tp_cap_r, max_hold_bars
        if self.stall_model is not None and float(self.tau_stall) < 0.98:
            n_grid += 1
        if self.rev_model is not None and float(self.tau_rev) < 0.98:
            n_grid += 1
        return n_grid

    def to_spec_dict(self) -> dict[str, Any]:
        n_lin = (
            (int(self.stall_model.coef_.size) + 1 if self.stall_model is not None else 0)
            + (int(self.rev_model.coef_.size) + 1 if self.rev_model is not None else 0)
        )
        return {
            "family": "hazard_logistic",
            "n_free_params": int(self.n_free_params),
            "n_linear_model_weights": int(n_lin),
            "params": {
                "tau_stall": float(self.tau_stall),
                "tau_rev": float(self.tau_rev),
                "stall_sl_r": float(self.stall_sl_r),
                "post_2r_floor_r": float(self.post_2r_floor_r),
                "tp_cap_r": float(self.tp_cap_r),
                "trail_wide_r": float(self.trail_wide_r),
                "max_hold_bars": int(self.max_hold_bars),
                "has_stall_model": self.stall_model is not None,
                "has_rev_model": self.rev_model is not None,
            },
        }


@dataclass
class Phase2TradeSimulation:
    """Complete causal single-trade execution result under a `StopRatchetPolicy`."""

    symbol: str
    sector: str
    fold_val_year: int | None
    entry_idx: int
    exit_idx: int
    decision_close_ts: int
    entry_ts: int
    actual_exit_ts: int
    direction: int
    entry_price: float
    exit_price: float
    sigma_log_entry: float
    initial_risk_sigma: float
    bars_held: int
    exit_code: int          # +1 TP, -1 SL/ratchet stop, 0 horizon timeout
    exit_reason: str        # tp_hit, tp_gap, sl_initial, sl_gap, ratchet_stop, ratchet_gap, horizon_close, ...
    ratchet_tightened: bool
    final_active_sl_r: float
    stop_path_r: tuple[float, ...]           # Active SL_r effective at the OPEN of each visited bar k=1..bars_held
    bar_close_mtm_r: tuple[tuple[int, float], ...]  # (bar_close_ts, mark_to_market_net_1t_r) across holding bars
    gross_sigma: float
    net_1t_sigma: float
    net_2t_sigma: float
    gross_r: float
    net_1t_r: float
    net_2t_r: float
    mfe_r: float
    mae_r: float
    stop_overshoot_r: float                  # >0 when gap open slips past active_sl_r on a stop exit
    unsettled_at_cutoff: bool = False
    limit_deferred: bool = False
    contract_code: str | None = None
    entry_edge_score: float = 0.0
    parent_exit_close_ts: int = 0
    exante_cost_1t_r: float = 0.0
    stop_updates_ts_r: tuple[tuple[int, float], ...] = ()
    subbar_incomplete_penalized: bool = False
    blocked_limit_lock: bool = False
    timeframe: str = ""
    ma_fms: tuple[int, int, int] = (10, 20, 35)
    initial_stop_ticks: float | None = None

    @property
    def underlying_symbol(self) -> str:
        return normalize_underlying_symbol(self.contract_code or self.symbol)

    @property
    def subbar_incomplete(self) -> bool:
        return bool(self.subbar_incomplete_penalized)


@dataclass
class PrecomputedEntryEpisode:
    """Cached pure-OOF entry episode (parent slice + 5m subbar slice + causal step features) for fast nested WF."""

    symbol: str
    sector: str
    fold_val_year: int | None
    entry_idx: int
    decision_close_ts: int
    direction: int
    sigma_log_entry: float
    entry_edge_score: float
    series: OHLCVSeries
    sub_series: OHLCVSeries | None
    barrier: BarrierSpec
    eval_horizon: int
    entry_mode: str
    baseline_sim: Phase2TradeSimulation
    baseline_step_features: list[tuple[int, np.ndarray]]  # (step_k, 10-dim feat_vec) along un-tightened 8b path
    extended_sim_20b: Phase2TradeSimulation | None = None
    extended_step_features: list[tuple[int, np.ndarray]] = field(default_factory=list)
    signal_bar_idx: int = 0
    contract_code: str | None = None
    settle_on_series_end_default: bool = False
    subbar_break_profile: tuple[float, frozenset[int], int, int] | None = None

    @property
    def underlying_symbol(self) -> str:
        return normalize_underlying_symbol(self.contract_code or self.symbol)

    @property
    def entry_ts(self) -> int:
        if self.entry_mode == "next_open" and (self.entry_idx + 1 < self.series.n):
            return int(self.series.open_ts[self.entry_idx + 1])
        return int(self.series.close_ts[self.entry_idx])

    @property
    def actual_exit_ts(self) -> int:
        return int(self.baseline_sim.actual_exit_ts)


_SUBBAR_PROFILE_CACHE: dict[tuple[int, ...], tuple[float, frozenset[int], int, int]] = {}


def _calibrate_subbar_break_profile(
    sub_series: OHLCVSeries,
    parent_series: OHLCVSeries | None = None,
    fallback_bar_span: int = 7200,
    max_close_ts: int | None = None,
) -> tuple[float, frozenset[int], int, int]:
    """Self-calibrate `(m_med, recurring_natural_breaks, n_cal_bars, parent_tf_sec)` purely from data (`D-75`, C-06).

    - When `max_close_ts` is set (inner right-truncated OOF training or causal pre-entry calibration),
      never reads a single parent or sub-bar beyond `close_ts <= max_close_ts` (`0-bit` lookahead lock).
    - Only extracts intra-bar `recurring_natural_breaks` from healthy parent bars whose sub-bar count
      satisfies `cnt_j >= 0.75 * m_med` (preventing multi-bar `>= 40%` data dropouts from being learned
      as natural session breaks).
    """
    sub_tf = max(1, int(sub_series.tf_seconds))
    p_tf = int(parent_series.tf_seconds) if (parent_series is not None and parent_series.tf_seconds > 0) else int(fallback_bar_span)
    sub_n = (
        int(np.searchsorted(sub_series.close_ts, int(max_close_ts), side="right"))
        if max_close_ts is not None
        else int(sub_series.n)
    )
    par_n = (
        (
            int(np.searchsorted(parent_series.close_ts, int(max_close_ts), side="right"))
            if max_close_ts is not None
            else int(parent_series.n)
        )
        if parent_series is not None
        else 0
    )
    key = (
        sub_n,
        sub_tf,
        int(sub_series.open_ts[0]) if sub_n > 0 else 0,
        int(sub_series.close_ts[sub_n - 1]) if sub_n > 0 else 0,
        int(np.sum(sub_series.open_ts[: min(64, sub_n)])) if sub_n > 0 else 0,
        par_n,
        p_tf,
        int(parent_series.open_ts[0]) if (parent_series is not None and par_n > 0) else 0,
        int(max_close_ts) if max_close_ts is not None else -1,
    )
    cached = _SUBBAR_PROFILE_CACHE.get(key)
    if cached is not None:
        return cached

    nominal_m = max(1.0, float(p_tf) / float(sub_tf))
    sub_o = sub_series.open_ts[:sub_n]
    sub_c = sub_series.close_ts[:sub_n]

    if parent_series is not None and par_n > 0 and sub_n > 0:
        par_o = parent_series.open_ts[:par_n]
        par_c = parent_series.close_ts[:par_n]
        lo_all = np.searchsorted(sub_o, par_o, side="left")
        hi_all = np.searchsorted(sub_o, par_c, side="left")
        cnts = hi_all - lo_all
        pos_cnts = cnts[cnts > 0]
        raw_med = float(np.median(pos_cnts)) if pos_cnts.size > 0 else nominal_m
        m_med = max(raw_med, 0.90 * nominal_m) if p_tf >= sub_tf * 4 else raw_med

        healthy_gaps: list[int] = []
        for p_i in range(par_n - 1):
            inter_g = int(par_o[p_i + 1]) - int(par_c[p_i])
            if inter_g >= 900:
                healthy_gaps.append(inter_g)
        min_healthy_cnt = 0.75 * m_med
        for p_i in range(par_n):
            if float(cnts[p_i]) + 1e-9 < min_healthy_cnt:
                continue
            lo_p = int(lo_all[p_i])
            hi_p = int(hi_all[p_i])
            if hi_p <= lo_p:
                continue
            bo_p = int(par_o[p_i])
            bc_p = int(par_c[p_i])
            lead_g = int(sub_o[lo_p]) - bo_p
            if lead_g >= 900:
                healthy_gaps.append(lead_g)
            if hi_p - lo_p > 1:
                inner_g = sub_o[lo_p + 1 : hi_p] - sub_c[lo_p : hi_p - 1]
                for g_val in inner_g[inner_g >= 900].tolist():
                    healthy_gaps.append(int(g_val))
            trail_g = bc_p - int(sub_c[hi_p - 1])
            if trail_g >= 900:
                healthy_gaps.append(trail_g)

        if healthy_gaps:
            vals, freqs = np.unique(np.asarray(healthy_gaps, dtype=np.int64), return_counts=True)
            recurring = frozenset(
                int(v) for v, cnt in zip(vals.tolist(), freqs.tolist()) if int(cnt) >= 2 and (int(v) % sub_tf == 0)
            )
        else:
            recurring = frozenset()
        n_cal_bars = int(par_n)
    elif sub_n > 0:
        stride = max(1, int(round(nominal_m)) // 2)
        anchors = sub_o[::stride]
        c_win = np.searchsorted(sub_o, anchors + p_tf, side="left") - np.searchsorted(sub_o, anchors, side="left")
        pos_w = c_win[c_win > 0]
        raw_med = float(np.median(pos_w)) if pos_w.size > 0 else nominal_m
        m_med = max(raw_med, 0.90 * nominal_m) if p_tf >= sub_tf * 4 else raw_med
        min_healthy_cnt = 0.75 * m_med
        healthy_gaps = []
        if sub_n > 1:
            all_gaps = sub_o[1:] - sub_c[:-1]
            for idx_g in np.where(all_gaps >= 900)[0].tolist():
                g_v = int(all_gaps[idx_g])
                w_lo = int(np.searchsorted(sub_o, int(sub_c[idx_g]) - p_tf, side="left"))
                w_hi = int(np.searchsorted(sub_o, int(sub_o[idx_g + 1]) + p_tf, side="left"))
                if float(w_hi - w_lo) * 0.5 + 1e-9 >= min_healthy_cnt:
                    healthy_gaps.append(g_v)
        if healthy_gaps:
            vals, freqs = np.unique(np.asarray(healthy_gaps, dtype=np.int64), return_counts=True)
            recurring = frozenset(
                int(v) for v, cnt in zip(vals.tolist(), freqs.tolist()) if int(cnt) >= 2 and (int(v) % sub_tf == 0)
            )
        else:
            recurring = frozenset()
        n_cal_bars = max(1, int(round(float(sub_n) / nominal_m)))
    else:
        m_med = nominal_m
        recurring = frozenset()
        n_cal_bars = 0

    prof = (float(m_med), recurring, int(n_cal_bars), int(p_tf))
    if len(_SUBBAR_PROFILE_CACHE) > 512:
        _SUBBAR_PROFILE_CACHE.clear()
    _SUBBAR_PROFILE_CACHE[key] = prof
    return prof


def _verify_subbar_slice_integrity(
    sub_series: OHLCVSeries,
    lo_idx: int,
    hi_idx: int,
    bar_open_ts: int,
    bar_close_ts: int,
    *,
    parent_high: float | None = None,
    parent_low: float | None = None,
    required_high: float | None = None,
    required_low: float | None = None,
    parent_series: OHLCVSeries | None = None,
    precomputed_profile: tuple[float, frozenset[int], int, int] | None = None,
    max_cal_close_ts: int | None = None,
) -> bool:
    """Self-calibrating `D-75` data-driven sub-bar slice integrity & break lock (`C-06`, ZERO clock hardcoding).

    1. Valid monotonic sub-bar spans inside `[bar_open_ts, bar_close_ts]`.
    2. Zero `< 15m` (`< 900s`) micro-dropouts; whenever any `>= 15m` break occurs inside `[bar_open_ts, bar_close_ts]`
       or `bar_span >= p_tf_sec`, enforces hard non-tautological coverage `n_sub >= 0.75 * m_med` and duration
       conservation `active_sec + verified_break_sec == bar_span` against healthy-bar recurring breaks.
    3. Sub-bar `[min_low, max_high]` envelope witnesses parent `[parent_low, parent_high]` & touched barrier.
    """
    if hi_idx <= lo_idx:
        return False
    b_open = int(bar_open_ts)
    b_close = int(bar_close_ts)
    bar_span = b_close - b_open
    sub_tf = int(sub_series.tf_seconds)
    n_sub = int(hi_idx - lo_idx)
    if bar_span <= 0 or sub_tf <= 0:
        return False

    first_sub_o = int(sub_series.open_ts[lo_idx])
    last_sub_c = int(sub_series.close_ts[hi_idx - 1])
    if first_sub_o < b_open or last_sub_c > b_close:
        return False

    active_sec = 0
    for k_t in range(lo_idx, hi_idx):
        span_k = int(sub_series.close_ts[k_t]) - int(sub_series.open_ts[k_t])
        if span_k <= 0 or span_k > sub_tf:
            if not (sub_tf >= 1800 and span_k == sub_tf + 900):
                return False
        active_sec += span_k

    pos_gaps: list[int] = []
    if first_sub_o > b_open:
        pos_gaps.append(first_sub_o - b_open)
    for k_t in range(lo_idx, hi_idx - 1):
        prev_c = int(sub_series.close_ts[k_t])
        next_o = int(sub_series.open_ts[k_t + 1])
        if next_o < prev_c:
            return False
        if next_o > prev_c:
            pos_gaps.append(next_o - prev_c)
    if b_close > last_sub_c:
        pos_gaps.append(b_close - last_sub_c)

    # No exchange in the world schedules a session break < 15 minutes (900s); any < 900s gap is missing sub-bars!
    if any(g < 900 for g in pos_gaps):
        return False

    m_med, recurring_breaks, n_cal_bars, p_tf_sec = (
        precomputed_profile
        if precomputed_profile is not None
        else _calibrate_subbar_break_profile(
            sub_series,
            parent_series=parent_series,
            fallback_bar_span=bar_span,
            max_close_ts=max_cal_close_ts,
        )
    )
    inter_session_min_sec = max(int(p_tf_sec), 14400)

    if len(pos_gaps) > 0:
        # Hard non-tautological coverage lock: rejects any >= 26% (incl. 40%) missing-subbar bar unconditionally!
        if float(n_sub) + 1e-9 < 0.75 * m_med:
            return False
        verified_break_sec = 0
        for g in pos_gaps:
            if g in recurring_breaks:
                verified_break_sec += g
            elif g > inter_session_min_sec and (g % sub_tf == 0) and first_sub_o == b_open and last_sub_c == b_close:
                # Overnight / weekend inter-session closure spanning > max(parent_tf, 4h) with exact start/end alignment
                verified_break_sec += g
            elif active_sec == p_tf_sec and first_sub_o == b_open and last_sub_c == b_close and (g % 900 == 0):
                # Full equal-trading-minute bucket (100% of nominal_m active sub-bars intact) spanning a 15m-multiple break
                verified_break_sec += g
            elif (
                n_cal_bars <= 6
                and len(pos_gaps) == 1
                and (g % 3600 == 0)
                and (first_sub_o == b_open or last_sub_c == b_close)
            ):
                # 1-day micro-series fallback for whole-hour lunch (7200s) or daily rollover (3600s) with >= 0.75 * m_med intact
                verified_break_sec += g
            else:
                return False
        if active_sec + verified_break_sec != bar_span:
            return False
    else:
        if active_sec != bar_span:
            return False
        if bar_span >= p_tf_sec and float(n_sub) + 1e-9 < 0.75 * m_med:
            return False

    sub_h_max = float(np.max(sub_series.high[lo_idx:hi_idx]))
    sub_l_min = float(np.min(sub_series.low[lo_idx:hi_idx]))
    ref_scale = max(
        abs(float(parent_high)) if parent_high is not None else 0.0,
        abs(float(required_high)) if required_high is not None else 0.0,
        abs(float(required_low)) if required_low is not None else 0.0,
        1.0,
    )
    tol_p = max(1e-9 * ref_scale, 0.5 * float(sub_series.cost_spec.tick))
    if parent_high is not None and sub_h_max < float(parent_high) - tol_p:
        return False
    if parent_low is not None and sub_l_min > float(parent_low) + tol_p:
        return False
    if required_high is not None and sub_h_max < float(required_high) - tol_p:
        return False
    if required_low is not None and sub_l_min > float(required_low) + tol_p:
        return False
    return True


def _compute_step_path_features(
    *,
    step_k: int,
    eval_horizon: int,
    direction: int,
    le: float,
    s_log: float,
    r_log: float,
    loj: float,
    lhj: float,
    llj: float,
    lcj: float,
    mfe_r_so_far: float,
    mae_r_so_far: float,
    peak_step_k: int,
    cum_bar_range_log: float,
) -> np.ndarray:
    """Compute 10 orthogonal, nonsingular, 100% log-mirror-symmetric Directed-R path features at step `k` close (v5.9.1)."""
    d = float(direction)
    k_f = float(max(1, int(step_k)))
    tau_norm = k_f / float(TAU_NORM_REF_HORIZON)
    cur_ret_r = d * (lcj - le) / r_log
    drift_t_stat = cur_ret_r / float(np.sqrt(k_f))
    bars_since_peak_ratio = float(max(0, int(step_k) - int(peak_step_k))) / k_f
    giveback_frac_safe = max(0.0, float(mfe_r_so_far) - cur_ret_r) / max(float(mfe_r_so_far), 1.0)

    upper_wick = max(0.0, lhj - max(loj, lcj))
    lower_wick = max(0.0, min(loj, lcj) - llj)
    if direction == 1:
        wick_against, wick_favor = upper_wick, lower_wick
    else:
        wick_against, wick_favor = lower_wick, upper_wick
    wick_against_r = (wick_against - wick_favor) / r_log

    body_mom_r = d * (lcj - loj) / r_log
    vol_exp_ratio = (cum_bar_range_log / k_f) / max(s_log, 1e-12)

    return np.array(
        [
            float(tau_norm),
            float(cur_ret_r),
            float(drift_t_stat),
            float(bars_since_peak_ratio),
            float(mfe_r_so_far),
            float(mae_r_so_far),
            float(giveback_frac_safe),
            float(wick_against_r),
            float(body_mom_r),
            float(vol_exp_ratio),
        ],
        dtype=np.float64,
    )


def is_next_open_blocked_by_limit_lock(
    series: OHLCVSeries,
    entry_idx: int,
    direction: int,
    *,
    cutoff_n: int | None = None,
) -> bool:
    """True iff `next_open` bar `b+1` is a same-direction one-word limit-up/down lock (`C-05`)."""
    n_eff = series.n if cutoff_n is None else min(series.n, int(cutoff_n))
    first_mon = int(entry_idx) + 1
    if first_mon >= n_eff or entry_idx < 0:
        return False
    if series.limit_lock_dir is not None and int(series.limit_lock_dir[first_mon]) == int(direction):
        return True
    u_sym = normalize_underlying_symbol(series.code).upper()
    if u_sym in {s.upper() for s in MT4_FORBIDDEN_TRAIN_SYMBOLS}:
        return False
    tick = max(float(series.cost_spec.tick), 1e-12)
    tol = max(1e-12, 0.25 * tick)
    h1 = float(series.high[first_mon])
    l1 = float(series.low[first_mon])
    if (h1 - l1) <= tol:
        o1 = float(series.open[first_mon])
        sig_c = float(series.close[entry_idx])
        if direction == 1 and o1 >= sig_c - tol:
            return True
        if direction == -1 and o1 <= sig_c + tol:
            return True
    return False


def simulate_dynamic_ratchet_trade(
    series: OHLCVSeries,
    entry_idx: int,
    direction: int,
    sigma_log_entry: float,
    *,
    policy: StopRatchetPolicy = NoOpStopRatchet(),
    barrier: BarrierSpec = BARRIER_CLEAN_15_075,
    eval_horizon: int = 8,
    entry_mode: str = "signal_close",
    sub_series: OHLCVSeries | None = None,
    limit_lock_penalty_ticks: float = 2.0,
    fold_val_year: int | None = None,
    contract_code: str | None = None,
    entry_edge_score: float = 0.0,
    record_step_features: list[tuple[int, np.ndarray]] | None = None,
    settle_on_series_end: bool = False,
    cutoff_close_ts: int | None = None,
    subbar_break_profile: tuple[float, frozenset[int], int, int] | None = None,
) -> Phase2TradeSimulation:
    """Simulate a single frozen entry under `policy` with D-75 `5m` sub-bar locks & exact exit timestamps (v5.9.2)."""
    if direction not in (1, -1):
        raise ValueError(f"direction must be +1 or -1, got {direction}")
    if entry_mode not in ("signal_close", "next_open"):
        raise ValueError(f"Unsupported entry_mode '{entry_mode}'")

    # Allow policy to widen (NEVER lower!) TP upper bound & horizon per Section 3.1
    eff_barrier = policy.effective_barrier(barrier) if hasattr(policy, "effective_barrier") else barrier
    eff_horizon = max(int(eval_horizon), int(policy.effective_horizon(eval_horizon))) if hasattr(policy, "effective_horizon") else int(eval_horizon)
    if float(eff_barrier.tp_mult) < float(barrier.tp_mult) - 1e-12:
        raise ValueError("Phase 2 policy is strictly forbidden from lowering Phase 1 TP upper bound!")
    barrier = eff_barrier
    eval_horizon = eff_horizon

    n = series.n
    max_cal_close_ts: int | None = None
    if cutoff_close_ts is not None:
        max_cal_close_ts = int(cutoff_close_ts)
        n = int(np.searchsorted(series.close_ts, max_cal_close_ts, side="right"))
    o, h, l, c = series.open, series.high, series.low, series.close
    lock_dir = series.limit_lock_dir if series.limit_lock_dir is not None else np.zeros(n, dtype=np.int8)
    tick = float(series.cost_spec.tick)

    s_log = float(sigma_log_entry)
    r_log = float(barrier.sl_mult) * s_log
    if not np.isfinite(s_log) or s_log <= 1e-10 or r_log <= 1e-10:
        raise ValueError(f"Invalid sigma_log_entry={sigma_log_entry}")

    if entry_mode == "signal_close":
        ep = float(c[entry_idx])
        entry_ts = int(series.close_ts[entry_idx])
        first_mon = entry_idx + 1
    else:
        first_mon = entry_idx + 1
        if first_mon >= n:
            dec_ts = int(series.close_ts[entry_idx])
            ep_fb = float(c[entry_idx])
            return Phase2TradeSimulation(
                symbol=series.code,
                sector=series.cost_spec.sector,
                fold_val_year=fold_val_year,
                entry_idx=int(entry_idx),
                exit_idx=int(entry_idx),
                decision_close_ts=dec_ts,
                entry_ts=dec_ts,
                actual_exit_ts=dec_ts,
                direction=int(direction),
                entry_price=ep_fb,
                exit_price=ep_fb,
                sigma_log_entry=s_log,
                initial_risk_sigma=float(barrier.sl_mult),
                bars_held=0,
                exit_code=0,
                exit_reason="data_end_censored",
                ratchet_tightened=False,
                final_active_sl_r=-1.0,
                stop_path_r=(),
                bar_close_mtm_r=(),
                gross_sigma=0.0,
                net_1t_sigma=0.0,
                net_2t_sigma=0.0,
                gross_r=0.0,
                net_1t_r=0.0,
                net_2t_r=0.0,
                mfe_r=0.0,
                mae_r=0.0,
                stop_overshoot_r=0.0,
                unsettled_at_cutoff=True,
                limit_deferred=False,
                contract_code=contract_code,
                entry_edge_score=float(entry_edge_score),
                parent_exit_close_ts=dec_ts,
                exante_cost_1t_r=0.0,
                stop_updates_ts_r=(),
                subbar_incomplete_penalized=False,
                blocked_limit_lock=False,
            )
        if is_next_open_blocked_by_limit_lock(series, entry_idx, direction, cutoff_n=n):
            ep_blk = float(o[first_mon])
            ts_blk = int(series.open_ts[first_mon])
            return Phase2TradeSimulation(
                symbol=series.code,
                sector=series.cost_spec.sector,
                fold_val_year=fold_val_year,
                entry_idx=int(entry_idx),
                exit_idx=int(first_mon),
                decision_close_ts=int(series.close_ts[entry_idx]),
                entry_ts=ts_blk,
                actual_exit_ts=ts_blk,
                direction=int(direction),
                entry_price=ep_blk,
                exit_price=ep_blk,
                sigma_log_entry=s_log,
                initial_risk_sigma=float(barrier.sl_mult),
                bars_held=0,
                exit_code=0,
                exit_reason="blocked_limit_lock",
                ratchet_tightened=False,
                final_active_sl_r=-1.0,
                stop_path_r=(),
                bar_close_mtm_r=(),
                gross_sigma=0.0,
                net_1t_sigma=0.0,
                net_2t_sigma=0.0,
                gross_r=0.0,
                net_1t_r=0.0,
                net_2t_r=0.0,
                mfe_r=0.0,
                mae_r=0.0,
                stop_overshoot_r=0.0,
                unsettled_at_cutoff=False,
                limit_deferred=False,
                contract_code=contract_code,
                entry_edge_score=float(entry_edge_score),
                parent_exit_close_ts=int(series.close_ts[first_mon]),
                exante_cost_1t_r=0.0,
                stop_updates_ts_r=(),
                subbar_incomplete_penalized=False,
                blocked_limit_lock=True,
            )
        ep = float(o[first_mon])
        entry_ts = int(series.open_ts[first_mon])
    le = float(np.log(ep))

    cost_1t_p = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)
    cost_2t_p = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)
    c1_sig = (cost_1t_p / ep) / s_log
    c2_sig = (cost_2t_p / ep) / s_log
    c1_r = c1_sig / float(barrier.sl_mult)

    # Fixed TP upper bound (NEVER lowered in Phase 2!); dynamic monotonic protective SL starts at -1.0 R
    log_tp = le + float(direction) * float(barrier.tp_mult) * s_log
    tp_p = float(np.exp(log_tp))
    active_sl_r = -1.0
    ratchet_tightened = False

    def _defer_limit_exit(j_start: int, fallback_p: float) -> tuple[float, int, bool, int]:
        k_un = j_start + 1
        while k_un < n and int(lock_dir[k_un]) == -direction:
            k_un += 1
        if k_un < n:
            if sub_series is not None:
                lo_u = int(np.searchsorted(sub_series.open_ts, int(series.open_ts[k_un]), side="left"))
                hi_u = int(np.searchsorted(sub_series.open_ts, int(series.close_ts[k_un]), side="left"))
                sub_ld_u = (
                    sub_series.limit_lock_dir
                    if sub_series.limit_lock_dir is not None
                    else np.zeros(sub_series.n, dtype=np.int8)
                )
                if lo_u < hi_u and int(sub_ld_u[lo_u]) == -direction:
                    for k2 in range(lo_u + 1, hi_u):
                        if int(sub_ld_u[k2]) != -direction:
                            fp = float(sub_series.open[k2]) - direction * limit_lock_penalty_ticks * tick
                            return max(tick, fp), k_un, False, int(sub_series.open_ts[k2])
                    return _defer_limit_exit(k_un, fallback_p)
            fp = float(o[k_un]) - direction * limit_lock_penalty_ticks * tick
            return max(tick, fp), k_un, False, int(series.open_ts[k_un])
        eof_idx = max(0, n - 1)
        mtm_base = float(c[eof_idx]) if n > 0 else fallback_p
        fp = mtm_base - direction * limit_lock_penalty_ticks * tick
        eof_ts = int(series.close_ts[eof_idx]) if n > 0 else entry_ts
        return max(tick, fp), eof_idx, True, eof_ts

    def _penalized_incomplete_subbar_sl_fill(sl_target: float, hj_val: float, lj_val: float) -> float:
        """Conservative worst-extreme + slippage penalty whenever sub-bars fail 3-lock integrity (E-1)."""
        if direction == 1:
            return max(tick, min(float(lj_val), float(sl_target) - limit_lock_penalty_ticks * tick))
        return max(tick, max(float(hj_val), float(sl_target) + limit_lock_penalty_ticks * tick))

    def _inspect_subbar_sl_touch(
        j_bar: int,
        sl_target: float,
        hj_val: float,
        lj_val: float,
    ) -> tuple[float, int, bool, bool, int, bool]:
        assert sub_series is not None
        b_open = int(series.open_ts[j_bar])
        b_close = int(series.close_ts[j_bar])
        lo_s = int(np.searchsorted(sub_series.open_ts, b_open, side="left"))
        hi_s = int(np.searchsorted(sub_series.open_ts, b_close, side="left"))
        req_hi = sl_target if direction == -1 else None
        req_lo = sl_target if direction == 1 else None
        if not _verify_subbar_slice_integrity(
            sub_series,
            lo_s,
            hi_s,
            b_open,
            b_close,
            parent_high=hj_val,
            parent_low=lj_val,
            required_high=req_hi,
            required_low=req_lo,
            parent_series=series,
            precomputed_profile=subbar_break_profile,
            max_cal_close_ts=max_cal_close_ts,
        ):
            pen_p = _penalized_incomplete_subbar_sl_fill(sl_target, hj_val, lj_val)
            return pen_p, j_bar, False, False, b_close, True

        sub_ld_arr = (
            sub_series.limit_lock_dir
            if sub_series.limit_lock_dir is not None
            else np.zeros(sub_series.n, dtype=np.int8)
        )
        sub_tick = float(sub_series.cost_spec.tick)
        for k_s in range(lo_s, hi_s):
            so_k = float(sub_series.open[k_s])
            sh_k = float(sub_series.high[k_s])
            sl_k = float(sub_series.low[k_s])
            gap_sl = (direction == 1 and so_k <= sl_target) or (direction == -1 and so_k >= sl_target)
            touch_sl = (direction == 1 and sl_k <= sl_target) or (direction == -1 and sh_k >= sl_target)
            if not (gap_sl or touch_sl):
                continue
            raw_fill = so_k if gap_sl else sl_target
            hit_ts = int(sub_series.open_ts[k_s]) if (gap_sl and k_s == lo_s) else int(sub_series.close_ts[k_s])
            if int(sub_ld_arr[k_s]) == -direction:
                for k2 in range(k_s + 1, hi_s):
                    if int(sub_ld_arr[k2]) != -direction:
                        fp = max(sub_tick, float(sub_series.open[k2]) - direction * limit_lock_penalty_ticks * sub_tick)
                        return fp, j_bar, True, False, int(sub_series.open_ts[k2]), False
                fp_def, eb_def, uns_def, ts_def = _defer_limit_exit(j_bar, raw_fill)
                return fp_def, eb_def, True, uns_def, ts_def, False
            return raw_fill, j_bar, False, False, hit_ts, False
        pen_p = _penalized_incomplete_subbar_sl_fill(sl_target, hj_val, lj_val)
        return pen_p, j_bar, False, False, b_close, True

    def _inspect_subbar_tp_exit_ts(j_bar: int, tp_target: float, hj_val: float, lj_val: float) -> tuple[int, bool]:
        if sub_series is None:
            return int(series.close_ts[j_bar]), False
        b_open = int(series.open_ts[j_bar])
        b_close = int(series.close_ts[j_bar])
        lo_s = int(np.searchsorted(sub_series.open_ts, b_open, side="left"))
        hi_s = int(np.searchsorted(sub_series.open_ts, b_close, side="left"))
        req_hi = tp_target if direction == 1 else None
        req_lo = tp_target if direction == -1 else None
        if not _verify_subbar_slice_integrity(
            sub_series,
            lo_s,
            hi_s,
            b_open,
            b_close,
            parent_high=hj_val,
            parent_low=lj_val,
            required_high=req_hi,
            required_low=req_lo,
            parent_series=series,
            precomputed_profile=subbar_break_profile,
            max_cal_close_ts=max_cal_close_ts,
        ):
            return b_close, True
        for k_s in range(lo_s, hi_s):
            if direction == 1 and float(sub_series.high[k_s]) >= tp_target:
                return int(sub_series.close_ts[k_s]), False
            if direction == -1 and float(sub_series.low[k_s]) <= tp_target:
                return int(sub_series.close_ts[k_s]), False
        return b_close, True

    def _locate_dual_touch_subbar_exit_ts(j_bar: int, res_code: int, tp_target: float, sl_target: float) -> int:
        if sub_series is None:
            return int(series.close_ts[j_bar])
        b_open = int(series.open_ts[j_bar])
        b_close = int(series.close_ts[j_bar])
        lo_s = int(np.searchsorted(sub_series.open_ts, b_open, side="left"))
        hi_s = int(np.searchsorted(sub_series.open_ts, b_close, side="left"))
        sub_ld_arr = (
            sub_series.limit_lock_dir
            if sub_series.limit_lock_dir is not None
            else np.zeros(sub_series.n, dtype=np.int8)
        )
        for k_s in range(lo_s, hi_s):
            sh_k = float(sub_series.high[k_s])
            sl_k = float(sub_series.low[k_s])
            if res_code == 1:
                if (direction == 1 and sh_k >= tp_target) or (direction == -1 and sl_k <= tp_target):
                    return int(sub_series.close_ts[k_s])
            else:
                if (direction == 1 and sl_k <= sl_target) or (direction == -1 and sh_k >= sl_target):
                    if int(sub_ld_arr[k_s]) == -direction:
                        for k2 in range(k_s + 1, hi_s):
                            if int(sub_ld_arr[k2]) != -direction:
                                return int(sub_series.open_ts[k2])
                    return int(sub_series.close_ts[k_s])
        return b_close

    def _is_subbar_close_adversely_locked(j_bar: int) -> bool:
        if sub_series is None:
            return False
        lo_s = int(np.searchsorted(sub_series.open_ts, int(series.open_ts[j_bar]), side="left"))
        hi_s = int(np.searchsorted(sub_series.open_ts, int(series.close_ts[j_bar]), side="left"))
        if hi_s <= lo_s:
            return False
        sub_ld_arr = (
            sub_series.limit_lock_dir
            if sub_series.limit_lock_dir is not None
            else np.zeros(sub_series.n, dtype=np.int8)
        )
        return bool(int(sub_ld_arr[hi_s - 1]) == -direction)

    run_mfe_r = 0.0
    run_mae_r = 0.0
    peak_step_k = 0
    cum_rng_log = 0.0
    stop_path: list[float] = []
    stop_updates_trace: list[tuple[int, float]] = []
    mtm_trace: list[tuple[int, float]] = []

    code_out = 0
    reason_out = "horizon_close"
    end_bar = min(max(0, n - 1), first_mon + int(eval_horizon) - 1)
    exit_p = float(c[end_bar]) if n > 0 else ep
    act_exit_ts = int(series.close_ts[end_bar]) if n > 0 else entry_ts
    lim_def_out = False
    unsettled_out = False
    subbar_penalized_out = False
    resolved = False
    sl_at_exit_r = active_sl_r

    for step_k in range(1, int(eval_horizon) + 1):
        j = first_mon + (step_k - 1)
        if j >= n:
            if settle_on_series_end and n > 0:
                unsettled_out = False
                code_out = 0
                reason_out = "contract_rollover_close"
                end_bar = max(0, n - 1)
                exit_p = float(c[end_bar])
                act_exit_ts = int(series.close_ts[end_bar])
            else:
                unsettled_out = True
                reason_out = "data_end_censored"
                end_bar = max(0, n - 1)
                exit_p = float(c[end_bar]) if n > 0 else ep
                act_exit_ts = int(series.close_ts[end_bar]) if n > 0 else entry_ts
            resolved = True
            break

        # Stop active DURING bar j was locked before bar j opened!
        stop_path.append(float(active_sl_r))
        log_sl = le + float(direction) * float(active_sl_r) * r_log
        sl_p = float(np.exp(log_sl))

        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        loj, lhj, llj, lcj = float(np.log(oj)), float(np.log(hj)), float(np.log(lj)), float(np.log(cj))
        adv_lock_j = int(lock_dir[j]) == -direction

        if sub_series is not None:
            b_open_chk = int(series.open_ts[j])
            b_close_chk = int(series.close_ts[j])
            lo_chk = int(np.searchsorted(sub_series.open_ts, b_open_chk, side="left"))
            hi_chk = int(np.searchsorted(sub_series.open_ts, b_close_chk, side="left"))
            if not _verify_subbar_slice_integrity(
                sub_series,
                lo_chk,
                hi_chk,
                b_open_chk,
                b_close_chk,
                parent_high=hj,
                parent_low=lj,
                parent_series=series,
                precomputed_profile=subbar_break_profile,
                max_cal_close_ts=max_cal_close_ts,
            ):
                subbar_penalized_out = True

        if direction == 1:
            bar_fav_r = max(0.0, (lhj - le) / r_log)
            bar_adv_r = max(0.0, (le - llj) / r_log)
            open_past_tp = loj >= log_tp
            open_past_sl = loj <= log_sl
            hit_tp = lhj >= log_tp
            hit_sl = llj <= log_sl
        else:
            bar_fav_r = max(0.0, (le - llj) / r_log)
            bar_adv_r = max(0.0, (lhj - le) / r_log)
            open_past_tp = loj <= log_tp
            open_past_sl = loj >= log_sl
            hit_tp = llj <= log_tp
            hit_sl = lhj >= log_sl

        # 1) Check barrier hits inside bar j BEFORE any end-of-bar stop update!
        if open_past_tp:
            code_out = 1
            reason_out = "tp_gap"
            exit_p = oj
            end_bar = j
            act_exit_ts = int(series.open_ts[j])
            run_mfe_r = max(run_mfe_r, float(direction) * (loj - le) / r_log)
            resolved = True
        elif open_past_sl:
            code_out = -1
            sl_at_exit_r = active_sl_r
            reason_out = "ratchet_gap" if ratchet_tightened else "sl_gap"
            if adv_lock_j:
                lim_def_out = True
                exit_p, end_bar, unsettled_out, act_exit_ts = _defer_limit_exit(j, oj)
            elif sub_series is not None:
                lo_s = int(np.searchsorted(sub_series.open_ts, int(series.open_ts[j]), side="left"))
                hi_s = int(np.searchsorted(sub_series.open_ts, int(series.close_ts[j]), side="left"))
                sub_ld_arr = (
                    sub_series.limit_lock_dir
                    if sub_series.limit_lock_dir is not None
                    else np.zeros(sub_series.n, dtype=np.int8)
                )
                if lo_s < hi_s and int(sub_ld_arr[lo_s]) == -direction:
                    lim_def_out = True
                    found_un = False
                    for k2 in range(lo_s + 1, hi_s):
                        if int(sub_ld_arr[k2]) != -direction:
                            exit_p = max(
                                float(sub_series.cost_spec.tick),
                                float(sub_series.open[k2]) - direction * limit_lock_penalty_ticks * float(sub_series.cost_spec.tick),
                            )
                            end_bar = j
                            act_exit_ts = int(sub_series.open_ts[k2])
                            found_un = True
                            break
                    if not found_un:
                        exit_p, end_bar, unsettled_out, act_exit_ts = _defer_limit_exit(j, oj)
                else:
                    exit_p = oj
                    end_bar = j
                    act_exit_ts = int(series.open_ts[j])
            else:
                exit_p = oj
                end_bar = j
                act_exit_ts = int(series.open_ts[j])
            run_mae_r = max(run_mae_r, bar_adv_r)
            resolved = True
        elif hit_tp and not hit_sl:
            code_out = 1
            reason_out = "tp_hit"
            exit_p = tp_p
            end_bar = j
            act_exit_ts, tp_sub_pen = _inspect_subbar_tp_exit_ts(j, tp_p, hj, lj)
            subbar_penalized_out = bool(subbar_penalized_out or tp_sub_pen)
            run_mfe_r = max(run_mfe_r, bar_fav_r)
            run_mae_r = max(run_mae_r, bar_adv_r)
            resolved = True
        elif hit_sl and not hit_tp:
            code_out = -1
            sl_at_exit_r = active_sl_r
            reason_out = "ratchet_stop" if ratchet_tightened else "sl_initial"
            if adv_lock_j:
                lim_def_out = True
                exit_p, end_bar, unsettled_out, act_exit_ts = _defer_limit_exit(j, sl_p)
            elif sub_series is not None:
                exit_p, end_bar, lim_def_out, unsettled_out, act_exit_ts, sl_sub_pen = _inspect_subbar_sl_touch(
                    j, sl_p, hj, lj
                )
                subbar_penalized_out = bool(subbar_penalized_out or sl_sub_pen)
            else:
                exit_p = sl_p
                end_bar = j
                act_exit_ts = int(series.close_ts[j])
            run_mfe_r = max(run_mfe_r, bar_fav_r)
            run_mae_r = max(run_mae_r, bar_adv_r)
            resolved = True
        elif hit_tp and hit_sl:
            sl_at_exit_r = active_sl_r
            if sub_series is not None:
                b_open_d = int(series.open_ts[j])
                b_close_d = int(series.close_ts[j])
                lo_d = int(np.searchsorted(sub_series.open_ts, b_open_d, side="left"))
                hi_d = int(np.searchsorted(sub_series.open_ts, b_close_d, side="left"))
                sub_ok_d = _verify_subbar_slice_integrity(
                    sub_series,
                    lo_d,
                    hi_d,
                    b_open_d,
                    b_close_d,
                    parent_high=hj,
                    parent_low=lj,
                    required_high=max(tp_p, sl_p) if direction == 1 else sl_p,
                    required_low=sl_p if direction == 1 else min(tp_p, sl_p),
                    parent_series=series,
                    precomputed_profile=subbar_break_profile,
                    max_cal_close_ts=max_cal_close_ts,
                )
                if not sub_ok_d:
                    subbar_penalized_out = True
                    code_out = -1
                    reason_out = "ratchet_stop" if ratchet_tightened else "sl_initial"
                    exit_p = _penalized_incomplete_subbar_sl_fill(sl_p, hj, lj)
                    end_bar = j
                    act_exit_ts = b_close_d
                else:
                    sub_ld_d = (
                        sub_series.limit_lock_dir
                        if sub_series.limit_lock_dir is not None
                        else np.zeros(sub_series.n, dtype=np.int8)
                    )
                    sub_tick_d = float(sub_series.cost_spec.tick)

                    def _defer_within_parent_d(k_start: int, fallback_p: float) -> tuple[float, bool, int]:
                        for k2 in range(k_start + 1, hi_d):
                            if int(sub_ld_d[k2]) != -direction:
                                fp = float(sub_series.open[k2]) - direction * limit_lock_penalty_ticks * sub_tick_d
                                return max(sub_tick_d, fp), False, int(sub_series.open_ts[k2])
                        return fallback_p, True, int(sub_series.close_ts[k_start])

                    res_code = -1
                    fill_p = sl_p
                    still_lk = False
                    sub_def = False
                    hit_ts_d = b_close_d
                    for k_d in range(lo_d, hi_d):
                        so_d = float(sub_series.open[k_d])
                        sh_d = float(sub_series.high[k_d])
                        sl_d = float(sub_series.low[k_d])
                        adv_lk_d = int(sub_ld_d[k_d]) == -direction
                        if direction == 1:
                            if so_d >= tp_p:
                                res_code = 1
                                fill_p = so_d
                                hit_ts_d = int(sub_series.open_ts[k_d]) if k_d == lo_d else int(sub_series.close_ts[k_d])
                                break
                            if so_d <= sl_p:
                                res_code = -1
                                if adv_lk_d:
                                    fill_p, still_lk, hit_ts_d = _defer_within_parent_d(k_d, so_d)
                                    sub_def = True
                                else:
                                    fill_p = so_d
                                    hit_ts_d = int(sub_series.open_ts[k_d]) if k_d == lo_d else int(sub_series.close_ts[k_d])
                                break
                            sub_hit_tp = sh_d >= tp_p
                            sub_hit_sl = sl_d <= sl_p
                        else:
                            if so_d <= tp_p:
                                res_code = 1
                                fill_p = so_d
                                hit_ts_d = int(sub_series.open_ts[k_d]) if k_d == lo_d else int(sub_series.close_ts[k_d])
                                break
                            if so_d >= sl_p:
                                res_code = -1
                                if adv_lk_d:
                                    fill_p, still_lk, hit_ts_d = _defer_within_parent_d(k_d, so_d)
                                    sub_def = True
                                else:
                                    fill_p = so_d
                                    hit_ts_d = int(sub_series.open_ts[k_d]) if k_d == lo_d else int(sub_series.close_ts[k_d])
                                break
                            sub_hit_tp = sl_d <= tp_p
                            sub_hit_sl = sh_d >= sl_p

                        if sub_hit_tp and not sub_hit_sl:
                            res_code = 1
                            fill_p = tp_p
                            hit_ts_d = int(sub_series.close_ts[k_d])
                            break
                        if sub_hit_sl:
                            # Covers both `sub_hit_sl and not sub_hit_tp` and conservative single-5m dual touch
                            res_code = -1
                            if adv_lk_d:
                                fill_p, still_lk, hit_ts_d = _defer_within_parent_d(k_d, sl_p)
                                sub_def = True
                            else:
                                fill_p = sl_p
                                hit_ts_d = int(sub_series.close_ts[k_d])
                            break

                    code_out = res_code
                    if code_out == 1:
                        reason_out = "tp_hit"
                        exit_p = fill_p
                        end_bar = j
                        act_exit_ts = hit_ts_d
                    else:
                        reason_out = "ratchet_stop" if ratchet_tightened else "sl_initial"
                        if still_lk:
                            lim_def_out = True
                            exit_p, end_bar, unsettled_out, act_exit_ts = _defer_limit_exit(j, fill_p)
                        else:
                            lim_def_out = bool(sub_def)
                            exit_p = fill_p
                            end_bar = j
                            act_exit_ts = hit_ts_d
            else:
                code_out = -1
                reason_out = "ratchet_stop" if ratchet_tightened else "sl_initial"
                if adv_lock_j:
                    lim_def_out = True
                    exit_p, end_bar, unsettled_out, act_exit_ts = _defer_limit_exit(j, sl_p)
                else:
                    exit_p = sl_p
                    end_bar = j
                    act_exit_ts = int(series.close_ts[j])
            run_mfe_r = max(run_mfe_r, bar_fav_r)
            run_mae_r = max(run_mae_r, bar_adv_r)
            resolved = True

        if resolved:
            break

        # 2) Trade survived bar j -> update running stats at bar j close
        if bar_fav_r > run_mfe_r + 1e-13:
            run_mfe_r = bar_fav_r
            peak_step_k = step_k
        else:
            run_mfe_r = max(run_mfe_r, bar_fav_r)
        run_mae_r = max(run_mae_r, bar_adv_r)
        cum_rng_log += max(0.0, lhj - llj)

        mtm_gross_r = float(direction) * (lcj - le) / r_log
        mtm_trace.append((int(series.close_ts[j]), float(mtm_gross_r - c1_r)))

        if step_k == int(eval_horizon):
            code_out = 0
            reason_out = "horizon_close"
            if adv_lock_j or _is_subbar_close_adversely_locked(j):
                lim_def_out = True
                exit_p, end_bar, unsettled_out, act_exit_ts = _defer_limit_exit(j, cj)
            else:
                exit_p = cj
                end_bar = j
                act_exit_ts = int(series.close_ts[j])
            resolved = True
            break

        # 3) Bar k < eval_horizon closed: compute causal features & update monotonic stop for bar k+1!
        feat_vec = _compute_step_path_features(
            step_k=step_k,
            eval_horizon=int(eval_horizon),
            direction=direction,
            le=le,
            s_log=s_log,
            r_log=r_log,
            loj=loj,
            lhj=lhj,
            llj=llj,
            lcj=lcj,
            mfe_r_so_far=run_mfe_r,
            mae_r_so_far=run_mae_r,
            peak_step_k=peak_step_k,
            cum_bar_range_log=cum_rng_log,
        )
        if record_step_features is not None:
            record_step_features.append((step_k, feat_vec))

        raw_cand_r = float(
            policy.propose_stop_r(
                step_k=step_k,
                feat_vec=feat_vec,
                active_sl_r=active_sl_r,
                exante_cost_1t_r=c1_r,
            )
        )
        # Clamp strictly to protective stop side of bar j close (cur_ret_r - STOP_SIDE_CLAMP_BUFFER_R)
        cur_close_r = float(feat_vec[_IDX_CUR_RET_R])
        clamped_cand_r = min(raw_cand_r, cur_close_r - STOP_SIDE_CLAMP_BUFFER_R)
        # Monotonic non-retreat: active_sl_r can NEVER move backward!
        if clamped_cand_r > active_sl_r + 1e-12:
            active_sl_r = float(clamped_cand_r)
            ratchet_tightened = True
        stop_updates_trace.append((int(series.close_ts[j]), float(active_sl_r)))

    gross_sig = float(direction) * float(np.log(exit_p / ep)) / s_log
    net_1t_sig = gross_sig - c1_sig
    net_2t_sig = gross_sig - c2_sig
    gross_r = gross_sig / float(barrier.sl_mult)
    net_1t_r = net_1t_sig / float(barrier.sl_mult)
    net_2t_r = net_2t_sig / float(barrier.sl_mult)

    overshoot_r = 0.0
    if code_out == -1:
        overshoot_r = max(0.0, float(sl_at_exit_r) - gross_r)

    parent_close_ts = int(series.close_ts[end_bar]) if n > 0 else entry_ts
    mtm_trace.append((act_exit_ts, float(net_1t_r)))

    return Phase2TradeSimulation(
        symbol=series.code,
        sector=series.cost_spec.sector,
        fold_val_year=fold_val_year,
        entry_idx=int(entry_idx),
        exit_idx=int(end_bar),
        decision_close_ts=int(series.close_ts[entry_idx]),
        entry_ts=entry_ts,
        actual_exit_ts=act_exit_ts,
        direction=int(direction),
        entry_price=ep,
        exit_price=float(exit_p),
        sigma_log_entry=s_log,
        initial_risk_sigma=float(barrier.sl_mult),
        bars_held=max(1, int(end_bar - entry_idx)),
        exit_code=int(code_out),
        exit_reason=reason_out,
        ratchet_tightened=bool(ratchet_tightened),
        final_active_sl_r=float(active_sl_r),
        stop_path_r=tuple(stop_path),
        bar_close_mtm_r=tuple(mtm_trace),
        gross_sigma=gross_sig,
        net_1t_sigma=net_1t_sig,
        net_2t_sigma=net_2t_sig,
        gross_r=gross_r,
        net_1t_r=net_1t_r,
        net_2t_r=net_2t_r,
        mfe_r=float(run_mfe_r),
        mae_r=float(run_mae_r),
        stop_overshoot_r=float(overshoot_r),
        unsettled_at_cutoff=bool(unsettled_out),
        limit_deferred=bool(lim_def_out),
        contract_code=contract_code,
        entry_edge_score=float(entry_edge_score),
        parent_exit_close_ts=parent_close_ts,
        exante_cost_1t_r=float(c1_r),
        stop_updates_ts_r=tuple(stop_updates_trace),
        subbar_incomplete_penalized=bool(subbar_penalized_out),
    )


def build_precomputed_entry_episode(
    series: OHLCVSeries,
    entry_idx: int,
    direction: int,
    sigma_log_entry: float,
    *,
    barrier: BarrierSpec = BARRIER_CLEAN_15_075,
    eval_horizon: int = 8,
    max_extended_horizon: int = 24,
    entry_mode: str = "signal_close",
    sub_series: OHLCVSeries | None = None,
    fold_val_year: int | None = None,
    entry_edge_score: float = 0.0,
    signal_bar_idx: int | None = None,
    contract_code: str | None = None,
    settle_on_series_end_default: bool = False,
) -> PrecomputedEntryEpisode:
    """Slice local `[entry_idx .. entry_idx + max_H + 6]` parent + 5m subbars so 28-symbol memory stays < 120 MB!"""
    dec_ts = int(series.close_ts[entry_idx])
    causal_break_profile: tuple[float, frozenset[int], int, int] | None = None
    if sub_series is not None and (int(entry_idx) + 1) >= 6:
        causal_break_profile = _calibrate_subbar_break_profile(
            sub_series,
            parent_series=series,
            fallback_bar_span=int(series.tf_seconds),
            max_close_ts=dec_ts,
        )

    pad_end = min(series.n, int(entry_idx) + max(int(eval_horizon), int(max_extended_horizon)) + 6)
    loc_start = max(0, int(entry_idx) - 1)
    loc_entry_idx = int(entry_idx) - loc_start

    loc_ser = OHLCVSeries(
        symbol=series.symbol,
        code=series.code,
        timeframe=series.timeframe,
        tf_seconds=series.tf_seconds,
        open_ts=series.open_ts[loc_start:pad_end].copy(),
        close_ts=series.close_ts[loc_start:pad_end].copy(),
        open=series.open[loc_start:pad_end].copy(),
        high=series.high[loc_start:pad_end].copy(),
        low=series.low[loc_start:pad_end].copy(),
        close=series.close[loc_start:pad_end].copy(),
        is_limit_lock=series.is_limit_lock[loc_start:pad_end].copy(),
        cost_spec=series.cost_spec,
        limit_lock_dir=series.limit_lock_dir[loc_start:pad_end].copy() if series.limit_lock_dir is not None else None,
        eval_window_mask=series.eval_window_mask[loc_start:pad_end].copy() if series.eval_window_mask is not None else None,
    )

    loc_sub: OHLCVSeries | None = None
    if sub_series is not None and loc_ser.n > 0:
        t0 = int(loc_ser.open_ts[0])
        t1 = int(loc_ser.close_ts[-1])
        s_lo = int(np.searchsorted(sub_series.open_ts, t0, side="left"))
        s_hi = int(np.searchsorted(sub_series.open_ts, t1, side="right"))
        if s_hi > s_lo:
            loc_sub = OHLCVSeries(
                symbol=sub_series.symbol,
                code=sub_series.code,
                timeframe=sub_series.timeframe,
                tf_seconds=sub_series.tf_seconds,
                open_ts=sub_series.open_ts[s_lo:s_hi].copy(),
                close_ts=sub_series.close_ts[s_lo:s_hi].copy(),
                open=sub_series.open[s_lo:s_hi].copy(),
                high=sub_series.high[s_lo:s_hi].copy(),
                low=sub_series.low[s_lo:s_hi].copy(),
                close=sub_series.close[s_lo:s_hi].copy(),
                is_limit_lock=sub_series.is_limit_lock[s_lo:s_hi].copy(),
                cost_spec=sub_series.cost_spec,
                limit_lock_dir=sub_series.limit_lock_dir[s_lo:s_hi].copy() if sub_series.limit_lock_dir is not None else None,
                eval_window_mask=None,
            )

    step_feats: list[tuple[int, np.ndarray]] = []
    base_sim = simulate_dynamic_ratchet_trade(
        loc_ser,
        loc_entry_idx,
        direction,
        sigma_log_entry,
        policy=NoOpStopRatchet(),
        barrier=barrier,
        eval_horizon=eval_horizon,
        entry_mode=entry_mode,
        sub_series=loc_sub,
        fold_val_year=fold_val_year,
        contract_code=contract_code,
        entry_edge_score=entry_edge_score,
        record_step_features=step_feats,
        settle_on_series_end=settle_on_series_end_default,
        subbar_break_profile=causal_break_profile,
    )
    ext_feats: list[tuple[int, np.ndarray]] = []
    wide_bar = BarrierSpec(
        name=f"{barrier.name}_wide6r",
        tp_mult=max(float(barrier.tp_mult), 6.0 * float(barrier.sl_mult)),
        sl_mult=float(barrier.sl_mult),
    )
    ext_sim = simulate_dynamic_ratchet_trade(
        loc_ser,
        loc_entry_idx,
        direction,
        sigma_log_entry,
        policy=NoOpStopRatchet(),
        barrier=wide_bar,
        eval_horizon=max(int(eval_horizon), 16),
        entry_mode=entry_mode,
        sub_series=loc_sub,
        fold_val_year=fold_val_year,
        contract_code=contract_code,
        entry_edge_score=entry_edge_score,
        record_step_features=ext_feats,
        settle_on_series_end=settle_on_series_end_default,
        subbar_break_profile=causal_break_profile,
    )
    return PrecomputedEntryEpisode(
        symbol=series.code,
        sector=series.cost_spec.sector,
        fold_val_year=fold_val_year,
        entry_idx=loc_entry_idx,
        decision_close_ts=dec_ts,
        direction=int(direction),
        sigma_log_entry=float(sigma_log_entry),
        entry_edge_score=float(entry_edge_score),
        series=loc_ser,
        sub_series=loc_sub,
        barrier=barrier,
        eval_horizon=eval_horizon,
        entry_mode=entry_mode,
        baseline_sim=base_sim,
        baseline_step_features=step_feats,
        extended_sim_20b=ext_sim,
        extended_step_features=ext_feats,
        signal_bar_idx=int(entry_idx if signal_bar_idx is None else signal_bar_idx),
        contract_code=contract_code,
        settle_on_series_end_default=bool(settle_on_series_end_default),
        subbar_break_profile=causal_break_profile,
    )


_TEpisodeOrSim = TypeVar("_TEpisodeOrSim", PrecomputedEntryEpisode, Phase2TradeSimulation)


def _resolve_policy_for_episode(
    policy: StopRatchetPolicy | Mapping[int, StopRatchetPolicy],
    fold_val_year: int | None,
) -> StopRatchetPolicy:
    if isinstance(policy, Mapping):
        if fold_val_year is not None and int(fold_val_year) in policy:
            return policy[int(fold_val_year)]
        return NoOpStopRatchet()
    return policy


def filter_causal_non_overlapping_episodes(
    episodes: Sequence[_TEpisodeOrSim],
    policy: StopRatchetPolicy | Mapping[int, StopRatchetPolicy] | None = None,
    *,
    entry_mode_override: str | None = None,
    cutoff_close_ts: int | None = None,
    settle_on_series_end: bool | None = None,
) -> list[_TEpisodeOrSim]:
    """Single-underlying causal non-overlapping filter across segments & extended horizons (`C-01`).

    Sorts by `(underlying_symbol, decision_close_ts, signal_bar_idx)` (unifying cross-rollover
    segments such as `rb2405 -> rb2410` under `SHFE.rb`) and admits an item iff
    `item.entry_ts >= last_exit_ts[underlying_symbol]`. Rejected `blocked_limit_lock` orders
    do not occupy a position slot.
    """
    if not episodes:
        return []
    first_item = episodes[0]
    if isinstance(first_item, Phase2TradeSimulation):
        sims_in = list(episodes)  # type: ignore[arg-type]
        indexed_s = sorted(
            enumerate(sims_in),
            key=lambda pair: (
                normalize_underlying_symbol(pair[1].contract_code or pair[1].symbol),
                int(pair[1].decision_close_ts),
                int(pair[1].entry_ts),
                int(pair[1].entry_idx),
                pair[0],
            ),
        )
        last_exit_by_sym: dict[str, int] = {}
        kept_pairs_s: list[tuple[int, Phase2TradeSimulation]] = []
        for orig_i, s_obj in indexed_s:
            u_sym = normalize_underlying_symbol(s_obj.contract_code or s_obj.symbol)
            if u_sym in last_exit_by_sym and int(s_obj.entry_ts) < last_exit_by_sym[u_sym]:
                continue
            kept_pairs_s.append((orig_i, s_obj))
            if not (s_obj.blocked_limit_lock or s_obj.exit_reason == "blocked_limit_lock"):
                last_exit_by_sym[u_sym] = int(s_obj.actual_exit_ts)
        kept_pairs_s.sort(
            key=lambda pair: (
                int(pair[1].decision_close_ts),
                int(pair[1].entry_ts),
                normalize_underlying_symbol(pair[1].contract_code or pair[1].symbol),
                pair[0],
            )
        )
        return [p[1] for p in kept_pairs_s]  # type: ignore[return-value]

    eps_in: list[PrecomputedEntryEpisode] = list(episodes)  # type: ignore[arg-type]
    indexed_e = sorted(
        enumerate(eps_in),
        key=lambda pair: (
            normalize_underlying_symbol(pair[1].contract_code or pair[1].symbol),
            int(pair[1].decision_close_ts),
            int(pair[1].signal_bar_idx),
            int(pair[1].entry_idx),
            pair[0],
        ),
    )
    last_exit_e: dict[str, int] = {}
    kept_pairs_e: list[tuple[int, PrecomputedEntryEpisode]] = []
    for orig_i, ep in indexed_e:
        em = entry_mode_override if entry_mode_override is not None else ep.entry_mode
        n_eff = (
            int(np.searchsorted(ep.series.close_ts, int(cutoff_close_ts), side="right"))
            if cutoff_close_ts is not None
            else ep.series.n
        )
        if em == "next_open":
            if ep.entry_idx + 1 >= n_eff:
                continue
            cand_entry_ts = int(ep.series.open_ts[ep.entry_idx + 1])
        else:
            if ep.entry_idx >= n_eff:
                continue
            cand_entry_ts = int(ep.series.close_ts[ep.entry_idx])

        u_sym = normalize_underlying_symbol(ep.contract_code or ep.symbol)
        if u_sym in last_exit_e and cand_entry_ts < last_exit_e[u_sym]:
            continue

        if policy is None and cutoff_close_ts is None and entry_mode_override is None and settle_on_series_end is None:
            sim_chk = ep.baseline_sim
        else:
            pol_use = NoOpStopRatchet() if policy is None else _resolve_policy_for_episode(policy, ep.fold_val_year)
            settle_use = ep.settle_on_series_end_default if settle_on_series_end is None else bool(settle_on_series_end)
            sim_chk = simulate_dynamic_ratchet_trade(
                ep.series,
                ep.entry_idx,
                ep.direction,
                ep.sigma_log_entry,
                policy=pol_use,
                barrier=ep.barrier,
                eval_horizon=ep.eval_horizon,
                entry_mode=em,
                sub_series=ep.sub_series,
                fold_val_year=ep.fold_val_year,
                contract_code=ep.contract_code,
                entry_edge_score=ep.entry_edge_score,
                settle_on_series_end=settle_use,
                cutoff_close_ts=cutoff_close_ts,
                subbar_break_profile=ep.subbar_break_profile,
            )
        kept_pairs_e.append((orig_i, ep))
        if not (sim_chk.blocked_limit_lock or sim_chk.exit_reason == "blocked_limit_lock"):
            last_exit_e[u_sym] = int(sim_chk.actual_exit_ts)

    kept_pairs_e.sort(
        key=lambda pair: (
            int(pair[1].decision_close_ts),
            normalize_underlying_symbol(pair[1].contract_code or pair[1].symbol),
            int(pair[1].signal_bar_idx),
            pair[0],
        )
    )
    return [p[1] for p in kept_pairs_e]  # type: ignore[return-value]


def evaluate_policy_on_episodes(
    episodes: Sequence[PrecomputedEntryEpisode],
    policy: StopRatchetPolicy | Mapping[int, StopRatchetPolicy],
    *,
    entry_mode_override: str | None = None,
    cutoff_close_ts: int | None = None,
    settle_on_series_end: bool | None = None,
    enforce_causal_non_overlap: bool = True,
) -> list[Phase2TradeSimulation]:
    """Replay `policy` across precomputed pure-OOF episodes with single-underlying causal non-overlap (`C-01`)."""
    if not episodes:
        return []

    if enforce_causal_non_overlap:
        indexed = sorted(
            enumerate(episodes),
            key=lambda pair: (
                normalize_underlying_symbol(pair[1].contract_code or pair[1].symbol),
                int(pair[1].decision_close_ts),
                int(pair[1].signal_bar_idx),
                int(pair[1].entry_idx),
                pair[0],
            ),
        )
    else:
        indexed = list(enumerate(episodes))

    last_exit_by_sym: dict[str, int] = {}
    out_pairs: list[tuple[int, Phase2TradeSimulation]] = []

    for orig_i, ep in indexed:
        em = entry_mode_override if entry_mode_override is not None else ep.entry_mode
        n_eff = (
            int(np.searchsorted(ep.series.close_ts, int(cutoff_close_ts), side="right"))
            if cutoff_close_ts is not None
            else ep.series.n
        )
        if em == "next_open":
            if ep.entry_idx + 1 >= n_eff:
                continue
            cand_entry_ts = int(ep.series.open_ts[ep.entry_idx + 1])
        else:
            if ep.entry_idx >= n_eff:
                continue
            cand_entry_ts = int(ep.series.close_ts[ep.entry_idx])

        u_sym = normalize_underlying_symbol(ep.contract_code or ep.symbol)
        if enforce_causal_non_overlap and u_sym in last_exit_by_sym and cand_entry_ts < last_exit_by_sym[u_sym]:
            continue

        pol_use = _resolve_policy_for_episode(policy, ep.fold_val_year)
        settle_use = ep.settle_on_series_end_default if settle_on_series_end is None else bool(settle_on_series_end)
        sim = simulate_dynamic_ratchet_trade(
            ep.series,
            ep.entry_idx,
            ep.direction,
            ep.sigma_log_entry,
            policy=pol_use,
            barrier=ep.barrier,
            eval_horizon=ep.eval_horizon,
            entry_mode=em,
            sub_series=ep.sub_series,
            fold_val_year=ep.fold_val_year,
            contract_code=ep.contract_code,
            entry_edge_score=ep.entry_edge_score,
            settle_on_series_end=settle_use,
            cutoff_close_ts=cutoff_close_ts,
            subbar_break_profile=ep.subbar_break_profile,
        )
        out_pairs.append((orig_i, sim))
        if enforce_causal_non_overlap and not (sim.blocked_limit_lock or sim.exit_reason == "blocked_limit_lock"):
            last_exit_by_sym[u_sym] = int(sim.actual_exit_ts)

    if enforce_causal_non_overlap:
        out_pairs.sort(
            key=lambda pair: (
                int(pair[1].decision_close_ts),
                int(pair[1].entry_ts),
                normalize_underlying_symbol(pair[1].contract_code or pair[1].symbol),
                pair[0],
            )
        )
    return [p[1] for p in out_pairs]


def _policy_free_param_count(policy: StopRatchetPolicy) -> int:
    if hasattr(policy, "n_free_params"):
        return int(getattr(policy, "n_free_params"))
    spec = policy.to_spec_dict() if hasattr(policy, "to_spec_dict") else {}
    return int(spec.get("n_free_params", 0))


def _score_policy_on_training_episodes(
    train_episodes: Sequence[PrecomputedEntryEpisode],
    policy: StopRatchetPolicy,
    *,
    min_right_tail_retention: float = 0.95,
    train_cutoff_ts: int | None = None,
    free_param_penalty_r: float = OCCAM_FREE_PARAM_PENALTY_R,
) -> dict[str, Any]:
    """Score a candidate ratchet on causal non-overlapping, right-truncated training trajectories (`C-01..C-03`)."""
    if not train_episodes:
        return {"valid": False, "score": -1e9}

    raw_base_sims = evaluate_policy_on_episodes(
        train_episodes,
        NoOpStopRatchet(),
        cutoff_close_ts=train_cutoff_ts,
        settle_on_series_end=True if train_cutoff_ts is not None else None,
        enforce_causal_non_overlap=True,
    )
    raw_cand_sims = evaluate_policy_on_episodes(
        train_episodes,
        policy,
        cutoff_close_ts=train_cutoff_ts,
        settle_on_series_end=True if train_cutoff_ts is not None else None,
        enforce_causal_non_overlap=True,
    )
    base_sims = [s for s in raw_base_sims if not (s.blocked_limit_lock or s.exit_reason == "blocked_limit_lock")]
    sims = [s for s in raw_cand_sims if not (s.blocked_limit_lock or s.exit_reason == "blocked_limit_lock")]
    if not base_sims or not sims:
        return {"valid": False, "score": -1e9}

    base_r = np.array([s.net_1t_r for s in base_sims], dtype=np.float64)
    cand_r = np.array([s.net_1t_r for s in sims], dtype=np.float64)
    base_r_2t = np.array([s.net_2t_r for s in base_sims], dtype=np.float64)
    cand_r_2t = np.array([s.net_2t_r for s in sims], dtype=np.float64)

    order_b = np.argsort([s.actual_exit_ts for s in base_sims], kind="mergesort")
    order_c = np.argsort([s.actual_exit_ts for s in sims], kind="mergesort")

    def _max_dd_r(arr_sorted: np.ndarray) -> float:
        eq = np.cumsum(arr_sorted)
        peaks = np.maximum.accumulate(np.concatenate([[0.0], eq]))[1:]
        return float(np.max(np.maximum(0.0, peaks - eq))) if eq.size > 0 else 0.0

    dd_base = max(_max_dd_r(base_r[order_b]), 0.50)
    dd_cand = max(_max_dd_r(cand_r[order_c]), 0.50)

    n_ref = max(1, len(base_r))
    total_base_r = float(np.sum(base_r))
    total_cand_r = float(np.sum(cand_r))
    total_base_2t_r = float(np.sum(base_r_2t))
    total_cand_2t_r = float(np.sum(cand_r_2t))
    mean_base = float(np.mean(base_r))
    mean_cand = float(np.mean(cand_r))
    # Normalize total R by fixed `n_ref` so blocking sequential re-entries never inflates per-opportunity return
    eff_mean_base = total_base_r / float(n_ref)
    eff_mean_cand = total_cand_r / float(n_ref)
    eff_mean_2t_base = total_base_2t_r / float(n_ref)
    eff_mean_2t_cand = total_cand_2t_r / float(n_ref)
    wr_base = float(np.mean(base_r > 0.0))
    wr_cand = float(np.mean(cand_r > 0.0))
    mar_base = total_base_r / dd_base
    mar_cand = total_cand_r / dd_cand

    # Transparent zero-deletion Ex-Top 5% diagnostic + Gate 3 Winsorized-Top-5% (`+1.90R` cap) guardrail
    k5_b = max(1, int(np.ceil(0.05 * len(base_r)))) if len(base_r) >= 5 else 0
    k5_c = max(1, int(np.ceil(0.05 * len(cand_r)))) if len(cand_r) >= 5 else 0
    ex5_base = float(np.mean(np.sort(base_r)[:-k5_b])) if k5_b > 0 else mean_base
    ex5_cand = float(np.mean(np.sort(cand_r)[:-k5_c])) if k5_c > 0 else mean_cand

    winsor_base_net_r = compute_winsorized_top_pct_net_r(base_r, top_pct=WINSOR_TOP_PCT, cap_r=WINSOR_PHASE1_TP_CAP_R)
    winsor_cand_net_r = compute_winsorized_top_pct_net_r(cand_r, top_pct=WINSOR_TOP_PCT, cap_r=WINSOR_PHASE1_TP_CAP_R)
    eff_winsor_base = winsor_base_net_r / float(n_ref)
    eff_winsor_cand = winsor_cand_net_r / float(n_ref)

    # Same-entry paired Top 10% baseline big-trend winner profit retention on causally executable trades
    base_by_k = {(s.underlying_symbol, int(s.decision_close_ts), int(s.direction)): s.net_1t_r for s in base_sims}
    cand_by_k = {(s.underlying_symbol, int(s.decision_close_ts), int(s.direction)): s.net_1t_r for s in sims}
    common_k = sorted(set(base_by_k.keys()) & set(cand_by_k.keys()), key=lambda k: (k[1], k[0], k[2]))
    if common_k:
        bp_arr = np.array([base_by_k[k] for k in common_k], dtype=np.float64)
        cp_arr = np.array([cand_by_k[k] for k in common_k], dtype=np.float64)
        k10 = max(1, int(np.ceil(0.10 * len(bp_arr))))
        top10_idx = np.argsort(bp_arr, kind="mergesort")[-k10:]
        base_top10_mean = float(np.mean(bp_arr[top10_idx]))
        cand_top10_mean = float(np.mean(cp_arr[top10_idx]))
        rt10_profit_retention = (
            cand_top10_mean / max(0.10, base_top10_mean) if base_top10_mean > 0.05 else 1.0
        )
    else:
        rt10_profit_retention = 0.0

    base_rt_cnt = int(np.sum(base_r >= 1.50))
    cand_rt_cnt = int(np.sum(cand_r >= 1.50))
    rt_cnt_retention = float(cand_rt_cnt) / float(max(1, base_rt_cnt)) if base_rt_cnt > 0 else 1.0

    # F-02: Relative win-rate concession vs in-fold NoOp baseline (`wr_cand >= wr_base - 0.045`),
    # three physical hard guardrails (`rt10 >= 0.95`, `wr >= wr_base - 0.045`, `dd <= 1.15 * dd_base`),
    # positive in-fold winsorized requirement (`winsor_cand > 0` whenever `winsor_base > 0`),
    # and harsh `2t`-led + Winsorized-95% objective (`0.55 * d_2t + 0.30 * d_win + 0.15 * dd_red + 0.05 * d_mar - 0.015 * k`).
    wr_floor_req = wr_base - 0.045
    passes_physical_guardrail = bool(
        rt10_profit_retention >= min_right_tail_retention - 1e-9
        and wr_cand >= wr_floor_req - 1e-9
        and dd_cand <= dd_base * 1.15 + 1e-9
    )
    passes_winsor_positive = bool((winsor_cand_net_r > 0.0) if (winsor_base_net_r > 0.0) else True)
    passes_guardrail = bool(passes_physical_guardrail and passes_winsor_positive)

    n_free = _policy_free_param_count(policy)
    complexity_penalty_r = float(free_param_penalty_r) * float(n_free)
    dd_reduction = (dd_base - dd_cand) / dd_base
    obj = (
        0.55 * (eff_mean_2t_cand - eff_mean_2t_base)
        + 0.30 * (eff_winsor_cand - eff_winsor_base)
        + 0.15 * dd_reduction
        + 0.05 * (mar_cand - mar_base)
        - complexity_penalty_r
    )
    if not passes_physical_guardrail:
        obj -= 100.0
    if not passes_winsor_positive:
        obj -= 25.0

    return {
        "valid": True,
        "passes_guardrail": passes_guardrail,
        "passes_physical_guardrail": passes_physical_guardrail,
        "passes_winsor_positive": passes_winsor_positive,
        "wr_floor_req": float(wr_floor_req),
        "score": float(obj),
        "n_free_params": int(n_free),
        "complexity_penalty_r": float(complexity_penalty_r),
        "n_input_episodes": len(train_episodes),
        "n_evaluated_non_overlapping": len(sims),
        "n_blocked_causal_overlap": max(0, len(train_episodes) - len(raw_cand_sims)),
        "total_net_1t_r": total_cand_r,
        "base_total_net_1t_r": total_base_r,
        "total_net_2t_r": total_cand_2t_r,
        "base_total_net_2t_r": total_base_2t_r,
        "winsorized_top5pct_net_1t_r": winsor_cand_net_r,
        "base_winsorized_top5pct_net_1t_r": winsor_base_net_r,
        "mean_net_1t_r": mean_cand,
        "base_mean_net_1t_r": mean_base,
        "effective_mean_net_1t_r": eff_mean_cand,
        "effective_mean_net_2t_r": eff_mean_2t_cand,
        "base_effective_mean_net_2t_r": eff_mean_2t_base,
        "win_rate_1t": wr_cand,
        "base_win_rate_1t": wr_base,
        "ex_top5_mean_r": ex5_cand,
        "base_ex_top5_mean_r": ex5_base,
        "delta_mean_r": mean_cand - mean_base,
        "max_dd_r": dd_cand,
        "base_max_dd_r": dd_base,
        "mar_proxy": mar_cand,
        "base_mar_proxy": mar_base,
        "right_tail_retention": float(rt10_profit_retention),
        "ge15r_count_retention": float(rt_cnt_retention),
        "top10pct_profit_retention": float(rt10_profit_retention),
        "tightened_fraction": float(np.mean([1.0 if s.ratchet_tightened else 0.0 for s in sims])),
    }


def _build_parametric_candidate_grid(mode: str = "full") -> list[ParametricStopRatchet]:
    """First-principles zero-peeking canonical prior grid (`133` candidates, 0 value tweaks) with strict role isolation (`F-01`).

    - `mode="noop"`: `1` candidate — `NoOp (0p)`: `2.0R / 8b` (exclusively carried by `G1+`)
    - `mode="wide_fixed"`: `6` candidates — pure `2p` zero-ratchet wide boxes `tp_cap_r in {3.5, 4.5, 5.5} x max_hold_bars in {12, 16}` (excludes `NoOp`!)
    - `mode="wide_trail"`: `18` candidates — pure `3p` post-2R chandelier `fl=0.0, trail_drawback_r in {1.5, 1.8, 2.2} x tp x hold` (excludes `NoOp` & `wide_fixed`!)
    - `mode="post2r_floor_ratchet"`: `108` candidates — `4p/5p` positive profit-floor ratchet `stall_min_step in {0, 2} x post_2r_floor_r in {0.85, 1.25, 1.60} x trail x tp x hold` (excludes `NoOp / wide_fixed / wide_trail`!)
    - `mode="full"`: union of all `1 + 6 + 18 + 108 = 133` canonical prior candidates (preserved for cross-family Occam tie-break tests).
    """
    if mode not in ("full", "noop", "wide_fixed", "wide_trail", "post2r_floor_ratchet"):
        raise ValueError(f"Unsupported parametric grid mode '{mode}'")

    tp_grid = (3.5, 4.5, 5.5)
    hold_grid = (12, 16)
    trail_grid = (1.5, 1.8, 2.2)
    floor_grid = (0.85, 1.25, 1.60)
    stall_switches = (
        (0, -1.0),
        (2, -0.55),
    )

    noop_cands: list[ParametricStopRatchet] = [
        ParametricStopRatchet(
            stall_min_step=0,
            stall_mfe_cap_r=0.35,
            stall_sl_r=-1.0,
            be_trigger_mfe_r=0.0,
            post_2r_floor_r=0.0,
            tp_cap_r=2.0,
            trail_drawback_r=0.0,
            max_hold_bars=8,
        )
    ]
    if mode == "noop":
        return noop_cands

    # 2-parameter zero-ratchet wide-box controls (`G1_wide_fixed`: 6 pure candidates, zero NoOp!)
    wide_fixed_cands: list[ParametricStopRatchet] = []
    for tp_c in tp_grid:
        for mh in hold_grid:
            wide_fixed_cands.append(
                ParametricStopRatchet(
                    stall_min_step=0,
                    stall_mfe_cap_r=0.35,
                    stall_sl_r=-1.0,
                    be_trigger_mfe_r=0.0,
                    post_2r_floor_r=0.0,
                    tp_cap_r=tp_c,
                    trail_drawback_r=0.0,
                    max_hold_bars=mh,
                )
            )
    if mode == "wide_fixed":
        return wide_fixed_cands

    # 3-parameter pure post-2R chandelier trail controls (`G1_wide_trail`: 18 pure candidates, zero NoOp/wide_fixed!)
    wide_trail_cands: list[ParametricStopRatchet] = []
    for tr_dd in trail_grid:
        for tp_c in tp_grid:
            for mh in hold_grid:
                wide_trail_cands.append(
                    ParametricStopRatchet(
                        stall_min_step=0,
                        stall_mfe_cap_r=0.35,
                        stall_sl_r=-1.0,
                        be_trigger_mfe_r=0.0,
                        post_2r_floor_r=0.0,
                        tp_cap_r=tp_c,
                        trail_drawback_r=tr_dd,
                        max_hold_bars=mh,
                    )
                )
    if mode == "wide_trail":
        return wide_trail_cands

    # 4p/5p post-2R positive profit floor + chandelier trail (`G2_post2r_ratchet`: 108 pure candidates, fl > 0!)
    post2r_floor_cands: list[ParametricStopRatchet] = []
    for k_st, sl_st in stall_switches:
        for fl_2r in floor_grid:
            for tr_dd in trail_grid:
                for tp_c in tp_grid:
                    for mh in hold_grid:
                        post2r_floor_cands.append(
                            ParametricStopRatchet(
                                stall_min_step=k_st,
                                stall_mfe_cap_r=0.35,
                                stall_sl_r=sl_st,
                                be_trigger_mfe_r=0.0,
                                be_lock_offset_r=0.08,
                                post_2r_floor_r=fl_2r,
                                tp_cap_r=tp_c,
                                trail_drawback_r=tr_dd,
                                max_hold_bars=mh,
                            )
                        )
    if mode == "post2r_floor_ratchet":
        return post2r_floor_cands

    cands = noop_cands + wide_fixed_cands + wide_trail_cands + post2r_floor_cands
    seen: set[str] = set()
    uniq: list[ParametricStopRatchet] = []
    for c in cands:
        if c.policy_name not in seen:
            seen.add(c.policy_name)
            uniq.append(c)
    return uniq


def fit_parametric_ratchet_on_oof_episodes(
    train_episodes: Sequence[PrecomputedEntryEpisode],
    *,
    min_right_tail_retention: float = 0.95,
    train_cutoff_ts: int | None = None,
    grid_mode: str = "full",
    free_param_penalty_r: float = OCCAM_FREE_PARAM_PENALTY_R,
) -> tuple[StopRatchetPolicy, dict[str, Any]]:
    """Fit `ParametricStopRatchet` strictly on right-censored training OOF episodes (`close_ts <= train_cutoff_ts`)."""
    if len(train_episodes) < 25:
        noop = NoOpStopRatchet()
        return noop, {"fallback_noop_cold_start": True, "n_train_episodes": len(train_episodes)}

    grid = _build_parametric_candidate_grid(mode=grid_mode)
    best_pol: StopRatchetPolicy = grid[0]
    best_diag = _score_policy_on_training_episodes(
        train_episodes,
        best_pol,
        min_right_tail_retention=min_right_tail_retention,
        train_cutoff_ts=train_cutoff_ts,
        free_param_penalty_r=free_param_penalty_r,
    )
    for cand in grid[1:]:
        sc = _score_policy_on_training_episodes(
            train_episodes,
            cand,
            min_right_tail_retention=min_right_tail_retention,
            train_cutoff_ts=train_cutoff_ts,
            free_param_penalty_r=free_param_penalty_r,
        )
        if sc["score"] > best_diag["score"] + 1e-12:
            best_pol = cand
            best_diag = sc
    if isinstance(best_pol, ParametricStopRatchet) and best_pol.family_role == "noop":
        noop_pol: StopRatchetPolicy = NoOpStopRatchet()
        return noop_pol, {**best_diag, "selected_policy": noop_pol.to_spec_dict(), "n_train_episodes": len(train_episodes)}
    return best_pol, {**best_diag, "selected_policy": best_pol.to_spec_dict(), "n_train_episodes": len(train_episodes)}


def _compute_weighted_mean_std(xs: list[np.ndarray], ws: list[float], n_dim: int) -> tuple[np.ndarray, np.ndarray]:
    if not xs:
        return np.zeros(n_dim, dtype=np.float64), np.ones(n_dim, dtype=np.float64)
    mat = np.vstack(xs).astype(np.float64)
    w = np.asarray(ws, dtype=np.float64)
    w_sum = float(np.sum(w))
    if w_sum <= 1e-12:
        return np.zeros(n_dim, dtype=np.float64), np.ones(n_dim, dtype=np.float64)
    w_norm = w / w_sum
    mean = np.sum(mat * w_norm[:, None], axis=0)
    var = np.sum(((mat - mean[None, :]) ** 2) * w_norm[:, None], axis=0)
    std = np.maximum(np.sqrt(np.maximum(var, 0.0)), 1e-6)
    return mean, std


def fit_hazard_ratchet_on_oof_episodes(
    train_episodes: Sequence[PrecomputedEntryEpisode],
    *,
    min_right_tail_retention: float = 0.95,
    train_cutoff_ts: int | None = None,
    rev_lookahead_bars: int = HAZARD_REV_LOOKAHEAD_BARS,
) -> tuple[StopRatchetPolicy, dict[str, Any]]:
    """Fit unbiased L2-regularized `HazardModelStopRatchet` (`p_stall`, `p_rev`) on non-overlapping purged trajectories (`C-07`)."""
    n_dim = len(PHASE2_PATH_FEATURE_NAMES)
    causal_train_eps = filter_causal_non_overlapping_episodes(
        train_episodes,
        cutoff_close_ts=train_cutoff_ts,
        settle_on_series_end=True if train_cutoff_ts is not None else None,
    )
    if len(causal_train_eps) < 25:
        noop = NoOpStopRatchet()
        return noop, {"fallback_noop_cold_start": True, "n_train_episodes": len(causal_train_eps)}

    x_stall: list[np.ndarray] = []
    y_stall: list[int] = []
    w_stall: list[float] = []

    x_rev: list[np.ndarray] = []
    y_rev: list[int] = []
    w_rev: list[float] = []

    sandbox_h = 16
    h_rev = max(2, int(rev_lookahead_bars))
    n_censored_rev_skipped = 0

    for ep in causal_train_eps:
        ser = ep.series
        n_cut = (
            int(np.searchsorted(ser.close_ts, int(train_cutoff_ts), side="right"))
            if train_cutoff_ts is not None
            else ser.n
        )
        first_mon = int(ep.entry_idx) + 1
        if first_mon >= n_cut:
            continue

        ext_f: list[tuple[int, np.ndarray]] = []
        wide_b = BarrierSpec(
            name=f"{ep.barrier.name}_wide6r",
            tp_mult=max(float(ep.barrier.tp_mult), 6.0 * float(ep.barrier.sl_mult)),
            sl_mult=float(ep.barrier.sl_mult),
        )
        ext_s = simulate_dynamic_ratchet_trade(
            ser,
            ep.entry_idx,
            ep.direction,
            ep.sigma_log_entry,
            policy=NoOpStopRatchet(),
            barrier=wide_b,
            eval_horizon=sandbox_h,
            entry_mode=ep.entry_mode,
            sub_series=ep.sub_series,
            fold_val_year=ep.fold_val_year,
            contract_code=ep.contract_code,
            entry_edge_score=ep.entry_edge_score,
            record_step_features=ext_f,
            settle_on_series_end=True,
            cutoff_close_ts=train_cutoff_ts,
            subbar_break_profile=ep.subbar_break_profile,
        )
        if ext_s.blocked_limit_lock or ext_s.exit_reason == "blocked_limit_lock":
            continue

        ep_price = float(ser.close[ep.entry_idx]) if ep.entry_mode == "signal_close" else float(ser.open[first_mon])
        le = float(np.log(ep_price))
        r_log = float(ep.barrier.sl_mult) * float(ep.sigma_log_entry)

        # Require full 8-bar observation or realized stop before v0 to avoid right-truncation stall false positives
        has_stall_window = bool((first_mon + 8 <= n_cut) or (ext_s.exit_code == -1))
        stalled_loss = bool(ext_s.mfe_r < 2.0 and ext_s.gross_r <= 0.10)
        ep_st_rows: list[tuple[np.ndarray, int]] = []
        ep_rv_rows: list[tuple[np.ndarray, int]] = []

        for step_k, fv in ext_f:
            cur_r = float(fv[_IDX_CUR_RET_R])
            mfe_r = float(fv[_IDX_MFE_R])
            j_cur = first_mon + (int(step_k) - 1)

            if has_stall_window and 1 <= int(step_k) <= 3 and mfe_r < 0.45:
                ep_st_rows.append((fv, 1 if stalled_loss else 0))

            # C-07: Strict right-truncation unbiased horizon `j_cur + h_rev < n_cut` (`s + H_rev < n_avail`)
            if mfe_r >= 2.0 and cur_r > 1.00:
                if (j_cur + h_rev) >= n_cut:
                    n_censored_rev_skipped += 1
                    continue
                fut_hi = np.log(ser.high[j_cur + 1 : j_cur + 1 + h_rev])
                fut_lo = np.log(ser.low[j_cur + 1 : j_cur + 1 + h_rev])
                if ep.direction == 1:
                    step_adv = (fut_hi - le) / r_log - cur_r
                    step_dd = cur_r - (fut_lo - le) / r_log
                else:
                    step_adv = (le - fut_lo) / r_log - cur_r
                    step_dd = cur_r - (le - fut_hi) / r_log
                fut_advance_r = float(np.max(step_adv))
                fut_drawdown_r = float(np.max(step_dd))
                is_true_rev = bool(fut_advance_r < 0.50 and fut_drawdown_r >= 1.20)
                ep_rv_rows.append((fv, 1 if is_true_rev else 0))

        if ep_st_rows:
            w_i = 1.0 / float(len(ep_st_rows))
            for fv_i, y_i in ep_st_rows:
                x_stall.append(fv_i)
                y_stall.append(y_i)
                w_stall.append(w_i)

        if ep_rv_rows:
            w_i = 1.0 / float(len(ep_rv_rows))
            for fv_i, y_i in ep_rv_rows:
                x_rev.append(fv_i)
                y_rev.append(y_i)
                w_rev.append(w_i)

    st_mean, st_std = _compute_weighted_mean_std(x_stall, w_stall, n_dim)
    rv_mean, rv_std = _compute_weighted_mean_std(x_rev, w_rev, n_dim)

    def _fit_weighted_head(
        xs: list[np.ndarray],
        ys: list[int],
        ws: list[float],
        mean_v: np.ndarray,
        std_v: np.ndarray,
    ) -> LogisticRegression | None:
        if len(xs) < 20 or len(set(ys)) < 2:
            return None
        z = np.clip((np.vstack(xs) - mean_v) / std_v, -6.0, 6.0)
        y_arr = np.asarray(ys, dtype=np.int32)
        w_arr = np.asarray(ws, dtype=np.float64)
        clf = LogisticRegression(C=0.25, max_iter=300, solver="lbfgs", random_state=20261208)
        clf.fit(z, y_arr, sample_weight=w_arr)
        return clf

    st_clf = _fit_weighted_head(x_stall, y_stall, w_stall, st_mean, st_std)
    rv_clf = _fit_weighted_head(x_rev, y_rev, w_rev, rv_mean, rv_std)

    # Calibrate hazard action thresholds strictly inside right-censored `train_episodes` in dedicated Hazard pool (F-01: zero NoOp fallback!)
    cand_envelopes = [
        (3.5, 1.25, 1.8, 12),
        (4.5, 0.85, 1.8, 12),
        (4.5, 1.25, 1.8, 12),
        (5.5, 0.85, 1.8, 16),
        (5.5, 1.25, 1.8, 16),
        (5.5, 1.25, 2.2, 16),
    ]
    hazard_grid: list[HazardModelStopRatchet] = []
    for tp_c, fl_r, tw_r, mh in cand_envelopes:
        for ts in (0.65, 0.75, 0.99):
            for tr in (0.45, 0.58, 0.99):
                hazard_grid.append(
                    HazardModelStopRatchet(
                        stall_feat_mean=st_mean,
                        stall_feat_std=st_std,
                        rev_feat_mean=rv_mean,
                        rev_feat_std=rv_std,
                        stall_model=st_clf,
                        rev_model=rv_clf,
                        tau_stall=ts,
                        tau_rev=tr,
                        stall_sl_r=-0.55,
                        post_2r_floor_r=fl_r,
                        tp_cap_r=tp_c,
                        trail_wide_r=tw_r,
                        max_hold_bars=mh,
                    )
                )
    best_pol: StopRatchetPolicy = hazard_grid[0]
    best_diag: dict[str, Any] = _score_policy_on_training_episodes(
        train_episodes,
        best_pol,
        min_right_tail_retention=min_right_tail_retention,
        train_cutoff_ts=train_cutoff_ts,
    )
    for cand in hazard_grid[1:]:
        sc = _score_policy_on_training_episodes(
            train_episodes,
            cand,
            min_right_tail_retention=min_right_tail_retention,
            train_cutoff_ts=train_cutoff_ts,
        )
        if sc["score"] > best_diag["score"] + 1e-12:
            best_pol = cand
            best_diag = sc

    return best_pol, {
        **best_diag,
        "selected_policy": best_pol.to_spec_dict(),
        "n_train_episodes": len(train_episodes),
        "n_train_causal_non_overlapping": len(causal_train_eps),
        "n_stall_obs": len(x_stall),
        "n_rev_obs": len(x_rev),
        "n_rev_positives": int(sum(y_rev)),
        "n_rev_right_censored_skipped": int(n_censored_rev_skipped),
    }


def _collect_right_truncated_train_episodes(
    episodes: Sequence[PrecomputedEntryEpisode],
    v0_cutoff_ts: int,
) -> tuple[list[PrecomputedEntryEpisode], int]:
    """Select prior episodes with `entry_ts < v0` and >=1 monitored bar `close_ts <= v0` using ZERO bars `> v0` (`C-02`).

    Also returns `n_fully_settled_le_v0` computed strictly on bars `<= v0` (`cutoff_close_ts = v0`,
    `settle_on_series_end = False`), so mutating ANY bar `> v0` has 0-bit influence on both outputs.
    """
    tr_eps: list[PrecomputedEntryEpisode] = []
    n_settled_le_v0 = 0
    for ep in episodes:
        if int(ep.decision_close_ts) >= int(v0_cutoff_ts) or int(ep.entry_ts) >= int(v0_cutoff_ts):
            continue
        n_cut = int(np.searchsorted(ep.series.close_ts, int(v0_cutoff_ts), side="right"))
        first_mon = int(ep.entry_idx) + 1
        if first_mon >= n_cut:
            continue
        tr_eps.append(ep)
        sim_chk = simulate_dynamic_ratchet_trade(
            ep.series,
            ep.entry_idx,
            ep.direction,
            ep.sigma_log_entry,
            policy=NoOpStopRatchet(),
            barrier=ep.barrier,
            eval_horizon=ep.eval_horizon,
            entry_mode=ep.entry_mode,
            sub_series=ep.sub_series,
            fold_val_year=ep.fold_val_year,
            contract_code=ep.contract_code,
            entry_edge_score=ep.entry_edge_score,
            settle_on_series_end=False,
            cutoff_close_ts=int(v0_cutoff_ts),
        )
        if not sim_chk.unsettled_at_cutoff and int(sim_chk.actual_exit_ts) <= int(v0_cutoff_ts):
            n_settled_le_v0 += 1
    return tr_eps, n_settled_le_v0


def run_nested_expanding_oof_exit_learning(
    episodes: Sequence[PrecomputedEntryEpisode],
    fold_windows: Sequence[Mapping[str, Any]],
    *,
    min_right_tail_retention: float = 0.95,
) -> dict[str, Any]:
    """Run strictly causal Nested Expanding Walk-Forward exit learning on Pure-OOF episodes (v5.9.2 `C-01..C-03`).

    For fold `k` (`val_year` in `[2020, 2021, 2022, 2023, 2024]`):
    - Right-truncated training pool = all prior episodes with `entry_ts < val_start_ts` and >=1 bar `<= val_start_ts`,
      with EVERY trajectory & hazard label physically right-truncated at `cutoff_close_ts = val_start_ts`
      and dynamically deduplicated per underlying symbol (`C-01` + `C-02`, 0-bit cross-fold leakage!).
    - Fold 0 (`2020`): zero-parameter `NoOpStopRatchet()` across all arms (`G2 == G1+ == G1_wide_fixed`).
    - Folds 1..K-1 (`2021..2024`): fits `G1_wide_fixed` (2p), `G1_wide_trail` (3p), `G2_parametric` (canonical
      prior grid with `0.015R * n_free_params` Occam penalty), and `G2_hazard` (`C-07`).
    - Full OOF replay enforces continuous cross-fold single-underlying causal non-overlap (`C-01`).
    """
    sorted_folds = sorted(fold_windows, key=lambda w: int(w["val_start_ts"]))

    parametric_policy_by_year: dict[int, StopRatchetPolicy] = {}
    wide_fixed_policy_by_year: dict[int, StopRatchetPolicy] = {}
    wide_trail_policy_by_year: dict[int, StopRatchetPolicy] = {}
    hazard_policy_by_year: dict[int, StopRatchetPolicy] = {}
    fold_train_meta: list[dict[str, Any]] = []

    min_val_ts = int(sorted_folds[0]["val_start_ts"]) if sorted_folds else 0
    max_val_ts = int(sorted_folds[-1]["val_end_ts"]) if sorted_folds else DESIGN_2025_START_TS

    for f_idx, fw in enumerate(sorted_folds):
        vy = int(fw["val_year"])
        v0 = int(fw["val_start_ts"])
        v1 = int(fw["val_end_ts"])

        val_eps = [ep for ep in episodes if v0 <= int(ep.decision_close_ts) < v1]
        tr_eps, n_settled_le_v0 = _collect_right_truncated_train_episodes(episodes, v0)

        if f_idx == 0 or len(tr_eps) < 25:
            noop_pol: StopRatchetPolicy = NoOpStopRatchet()
            cold_diag: dict[str, Any] = {
                "cold_start_noop": True,
                "n_train_episodes": len(tr_eps),
                "n_train_purged_oof": n_settled_le_v0,
                "selected_policy": noop_pol.to_spec_dict(),
            }
            pol_wf, diag_wf = noop_pol, dict(cold_diag)
            pol_wt, diag_wt = noop_pol, dict(cold_diag)
            pol_p, diag_p = noop_pol, dict(cold_diag)
            pol_h, diag_h = noop_pol, dict(cold_diag)
        else:
            pol_wf, diag_wf = fit_parametric_ratchet_on_oof_episodes(
                tr_eps,
                min_right_tail_retention=min_right_tail_retention,
                train_cutoff_ts=v0,
                grid_mode="wide_fixed",
            )
            pol_wt, diag_wt = fit_parametric_ratchet_on_oof_episodes(
                tr_eps,
                min_right_tail_retention=min_right_tail_retention,
                train_cutoff_ts=v0,
                grid_mode="wide_trail",
            )
            pol_p, diag_p = fit_parametric_ratchet_on_oof_episodes(
                tr_eps,
                min_right_tail_retention=min_right_tail_retention,
                train_cutoff_ts=v0,
                grid_mode="post2r_floor_ratchet",
            )
            pol_h, diag_h = fit_hazard_ratchet_on_oof_episodes(
                tr_eps,
                min_right_tail_retention=min_right_tail_retention,
                train_cutoff_ts=v0,
            )

        wide_fixed_policy_by_year[vy] = pol_wf
        wide_trail_policy_by_year[vy] = pol_wt
        parametric_policy_by_year[vy] = pol_p
        hazard_policy_by_year[vy] = pol_h

        fold_train_meta.append(
            {
                "val_year": vy,
                "val_start_ts": v0,
                "val_end_ts": v1,
                "n_train_purged_oof": int(n_settled_le_v0),
                "n_train_right_truncated_oof": len(tr_eps),
                "n_val_raw_oof": len(val_eps),
                "is_pure_learned_oof_fold": bool(f_idx > 0 and len(tr_eps) >= 25),
                "wide_fixed_fit": diag_wf,
                "wide_trail_fit": diag_wt,
                "parametric_fit": diag_p,
                "hazard_fit": diag_h,
            }
        )

    in_fold_episodes = [ep for ep in episodes if min_val_ts <= int(ep.decision_close_ts) < max_val_ts]
    baseline_sims = evaluate_policy_on_episodes(in_fold_episodes, NoOpStopRatchet(), enforce_causal_non_overlap=True)
    wide_fixed_sims = evaluate_policy_on_episodes(in_fold_episodes, wide_fixed_policy_by_year, enforce_causal_non_overlap=True)
    wide_trail_sims = evaluate_policy_on_episodes(in_fold_episodes, wide_trail_policy_by_year, enforce_causal_non_overlap=True)
    parametric_sims = evaluate_policy_on_episodes(in_fold_episodes, parametric_policy_by_year, enforce_causal_non_overlap=True)
    hazard_sims = evaluate_policy_on_episodes(in_fold_episodes, hazard_policy_by_year, enforce_causal_non_overlap=True)

    fold_diagnostics: list[dict[str, Any]] = []
    for meta in fold_train_meta:
        v0 = int(meta["val_start_ts"])
        v1 = int(meta["val_end_ts"])
        b_f = [s.net_1t_r for s in baseline_sims if v0 <= int(s.decision_close_ts) < v1]
        wf_f = [s.net_1t_r for s in wide_fixed_sims if v0 <= int(s.decision_close_ts) < v1]
        wt_f = [s.net_1t_r for s in wide_trail_sims if v0 <= int(s.decision_close_ts) < v1]
        p_f = [s.net_1t_r for s in parametric_sims if v0 <= int(s.decision_close_ts) < v1]
        h_f = [s.net_1t_r for s in hazard_sims if v0 <= int(s.decision_close_ts) < v1]
        fold_diagnostics.append(
            {
                "val_year": int(meta["val_year"]),
                "n_train_purged_oof": int(meta["n_train_purged_oof"]),
                "n_train_right_truncated_oof": int(meta["n_train_right_truncated_oof"]),
                "n_val_oof": len(b_f),
                "n_val_non_overlapping_parametric": len(p_f),
                "n_val_non_overlapping_wide_fixed": len(wf_f),
                "is_pure_learned_oof_fold": bool(meta["is_pure_learned_oof_fold"]),
                "val_mean_r_baseline": float(np.mean(b_f)) if b_f else 0.0,
                "val_mean_r_wide_fixed": float(np.mean(wf_f)) if wf_f else 0.0,
                "val_mean_r_wide_trail": float(np.mean(wt_f)) if wt_f else 0.0,
                "val_mean_r_parametric": float(np.mean(p_f)) if p_f else 0.0,
                "val_mean_r_hazard": float(np.mean(h_f)) if h_f else 0.0,
                "wide_fixed_fit": meta["wide_fixed_fit"],
                "wide_trail_fit": meta["wide_trail_fit"],
                "parametric_fit": meta["parametric_fit"],
                "hazard_fit": meta["hazard_fit"],
            }
        )

    # Also fit full 2020-2024 OOF frozen candidates (strictly <= 2024-12-31!) for downstream FrozenPhase2Bundle
    max_fold_end_ts = max((int(fw["val_end_ts"]) for fw in sorted_folds), default=DESIGN_2025_START_TS)
    full_cutoff_ts = min(max_fold_end_ts, DESIGN_2025_START_TS)
    full_pol_wf, full_diag_wf = fit_parametric_ratchet_on_oof_episodes(
        episodes, min_right_tail_retention=min_right_tail_retention, train_cutoff_ts=full_cutoff_ts, grid_mode="wide_fixed"
    )
    full_pol_wt, full_diag_wt = fit_parametric_ratchet_on_oof_episodes(
        episodes, min_right_tail_retention=min_right_tail_retention, train_cutoff_ts=full_cutoff_ts, grid_mode="wide_trail"
    )
    full_pol_p, full_diag_p = fit_parametric_ratchet_on_oof_episodes(
        episodes, min_right_tail_retention=min_right_tail_retention, train_cutoff_ts=full_cutoff_ts, grid_mode="post2r_floor_ratchet"
    )
    full_pol_h, full_diag_h = fit_hazard_ratchet_on_oof_episodes(
        episodes, min_right_tail_retention=min_right_tail_retention, train_cutoff_ts=full_cutoff_ts
    )

    return {
        "baseline_sims": baseline_sims,
        "wide_fixed_oof_sims": wide_fixed_sims,
        "wide_trail_oof_sims": wide_trail_sims,
        "parametric_oof_sims": parametric_sims,
        "hazard_oof_sims": hazard_sims,
        "wide_fixed_policy_by_year": wide_fixed_policy_by_year,
        "wide_trail_policy_by_year": wide_trail_policy_by_year,
        "parametric_policy_by_year": parametric_policy_by_year,
        "hazard_policy_by_year": hazard_policy_by_year,
        "fold_diagnostics": fold_diagnostics,
        "full_2020_2024_wide_fixed_policy": full_pol_wf,
        "full_2020_2024_wide_fixed_fit": full_diag_wf,
        "full_2020_2024_wide_trail_policy": full_pol_wt,
        "full_2020_2024_wide_trail_fit": full_diag_wt,
        "full_2020_2024_parametric_policy": full_pol_p,
        "full_2020_2024_parametric_fit": full_diag_p,
        "full_2020_2024_hazard_policy": full_pol_h,
        "full_2020_2024_hazard_fit": full_diag_h,
    }


# ---------------------------------------------------------------------------
# FrozenPhase2Bundle Serialization & Cryptographic SHA-256 Tamper Verification
# ---------------------------------------------------------------------------


def _sha256_dict(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class FrozenPhase2Bundle:
    """Cryptographically verifiable Phase 2 Dynamic Exit + Portfolio Risk Governance Bundle (v5.9.0)."""

    schema: str
    version: str
    phase1_manifest_sha256: str
    phase1_bundle_sha256: str
    timeframe: str
    barrier: BarrierSpec
    eval_horizon: int
    entry_mode: str
    train_oof_start_year: int
    train_oof_end_year: int
    max_train_close_ts: int
    data_cutoff: str
    selected_family: str                 # "parametric" or "hazard_logistic"
    exit_policy: StopRatchetPolicy
    portfolio_risk_config: dict[str, Any]
    parent_entry_manifest_sha256: str = ""
    nested_oof_policies_by_year: dict[int, StopRatchetPolicy] = field(default_factory=dict)
    path_feature_names: tuple[str, ...] = PHASE2_PATH_FEATURE_NAMES
    stop_side_clamp_buffer_r: float = STOP_SIDE_CLAMP_BUFFER_R

    def __post_init__(self) -> None:
        if not self.parent_entry_manifest_sha256:
            self.parent_entry_manifest_sha256 = str(self.phase1_manifest_sha256)
        elif not self.phase1_manifest_sha256:
            self.phase1_manifest_sha256 = str(self.parent_entry_manifest_sha256)
        if str(self.parent_entry_manifest_sha256) != str(self.phase1_manifest_sha256):
            raise DataBoundaryViolation(
                f"Bloodline SHA mismatch: parent_entry_manifest_sha256={self.parent_entry_manifest_sha256} "
                f"!= phase1_manifest_sha256={self.phase1_manifest_sha256}"
            )


if __name__ == "__main__":
    sys.modules.setdefault("quant_lib.self_learner.exit_learner", sys.modules[__name__])
FrozenPhase2Bundle.__module__ = "quant_lib.self_learner.exit_learner"


def save_frozen_phase2_bundle(
    bundle: FrozenPhase2Bundle,
    out_dir: Path,
    *,
    prefix: str = "phase2_120m_clean_15_075_hgb",
) -> Path:
    """Save `FrozenPhase2Bundle` + SHA-256 manifest, enforcing `max_train_close_ts < DESIGN_2025_START_TS`."""
    if int(bundle.max_train_close_ts) >= DESIGN_2025_START_TS:
        raise DataBoundaryViolation(
            f"FrozenPhase2Bundle max_train_close_ts={bundle.max_train_close_ts} leaks into >=2025 vault ({DESIGN_2025_START_TS})!"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / f"{prefix}_bundle.joblib"
    joblib.dump(bundle, bundle_path, compress=3)
    b_sha = _sha256_file(bundle_path)

    manifest_core = {
        "schema": bundle.schema,
        "version": bundle.version,
        "parent_entry_manifest_sha256": bundle.parent_entry_manifest_sha256,
        "phase1_manifest_sha256": bundle.phase1_manifest_sha256,
        "phase1_bundle_sha256": bundle.phase1_bundle_sha256,
        "timeframe": bundle.timeframe,
        "barrier": asdict(bundle.barrier),
        "eval_horizon": int(bundle.eval_horizon),
        "entry_mode": bundle.entry_mode,
        "train_oof_start_year": int(bundle.train_oof_start_year),
        "train_oof_end_year": int(bundle.train_oof_end_year),
        "max_train_close_ts": int(bundle.max_train_close_ts),
        "data_cutoff": bundle.data_cutoff,
        "selected_family": bundle.selected_family,
        "exit_policy_spec": bundle.exit_policy.to_spec_dict(),
        "portfolio_risk_config": bundle.portfolio_risk_config,
        "path_feature_names": list(bundle.path_feature_names),
        "stop_side_clamp_buffer_r": float(bundle.stop_side_clamp_buffer_r),
        "bundle_file": bundle_path.name,
        "bundle_sha256": b_sha,
    }
    m_sha = _sha256_dict(manifest_core)
    manifest_path = out_dir / f"{prefix}_manifest.json"
    manifest_path.write_text(
        json.dumps({"manifest": manifest_core, "manifest_sha256": m_sha}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return manifest_path


def load_verified_frozen_phase2_bundle(manifest_path: Path) -> tuple[FrozenPhase2Bundle, str]:
    """Load and cryptographically verify `FrozenPhase2Bundle` manifest + binary joblib."""
    if not manifest_path.is_file():
        raise DataBoundaryViolation(f"Phase 2 manifest not found: {manifest_path}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    core = raw.get("manifest")
    if not isinstance(core, dict):
        raise DataBoundaryViolation("Malformed Phase 2 manifest JSON")
    exp_msha = _sha256_dict(core)
    if raw.get("manifest_sha256") != exp_msha:
        raise DataBoundaryViolation("Phase 2 manifest SHA256 mismatch — tampering detected!")
    bpath = manifest_path.parent / str(core["bundle_file"])
    if not bpath.is_file():
        raise DataBoundaryViolation(f"Phase 2 binary bundle missing: {bpath}")
    if core.get("bundle_sha256") != _sha256_file(bpath):
        raise DataBoundaryViolation("Phase 2 binary bundle SHA256 mismatch — tampering detected!")

    main_mod = sys.modules.get("__main__")
    inj = False
    if main_mod is not None and not hasattr(main_mod, "FrozenPhase2Bundle"):
        setattr(main_mod, "FrozenPhase2Bundle", FrozenPhase2Bundle)
        inj = True
    try:
        obj = joblib.load(bpath)
    finally:
        if inj and main_mod is not None:
            try:
                delattr(main_mod, "FrozenPhase2Bundle")
            except AttributeError:
                pass
    if not isinstance(obj, FrozenPhase2Bundle):
        raise DataBoundaryViolation("Loaded object is not a FrozenPhase2Bundle")
    return obj, exp_msha
