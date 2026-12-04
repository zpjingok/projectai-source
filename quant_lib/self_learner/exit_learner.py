"""Decoupled Exit Self-Learning & Fixed-Exit Benchmark Module (v5.1 / v5.2).

Strictly decoupled from entry learning (NEVER jointly optimize entry + exit parameters):
- Layer 1 (`evaluate_fixed_exit_menu`): Given ANY frozen entry signal list (active trunk,
  new self-learned entries, or random trend-following entries), evaluates a parsimonious menu
  of fixed exit primitives (wide trailing, short fixed-horizon, symmetric TP/SL, and D-75
  major-break flat) reporting realized net R, exit capture efficiency (realized / MFE),
  and ex-Top5% tail retention.
- Layer 2 (`ContinuationExitHazardModel`): Bar-by-bar optimal-stopping / continuation risk
  model evaluated while holding an open position.
  * NEVER trained on total realized P&L (avoids KF-28 fat-tail lottery overfitting).
  * Trained strictly on conditional forward continuation vs giveback competing risks
    from each held bar `t` (will price give back X*sigma before advancing another Y*sigma?).
  * Primary action obeys KF-15/KF-16/KF-19: when exhaustion hazard exceeds threshold,
    tightens the trailing stop ratchet by one tier (zero-market-exit ratchet) rather than
    blindly dumping at market — letting price action confirm reversal while protecting fat tails.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

from .data_guard import OHLCVSeries, compute_bars_to_major_break
from .features import FeatureFrame

EPS = 1e-12


@dataclass(frozen=True)
class FrozenEntry:
    bar_idx: int
    direction: int           # +1 long, -1 short
    entry_price: float
    initial_stop: float      # initial stop price defining 1R = |entry - stop|
    sigma_price: float       # robust slow vol at entry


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
    capture_efficiency: float  # net_1t_r / max(mfe_r, eps) if mfe_r > 0 else 0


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
    median_capture_eff_on_favorable: float  # capture efficiency among trades reaching MFE >= 1R
    median_bars_held: float


def _simulate_single_trade_exit(
    series: OHLCVSeries,
    entry: FrozenEntry,
    *,
    mode: str,
    max_hold_bars: int = 120,
    fixed_tp_r: float | None = None,
    trail_k_sigma: float = 2.5,
    tight_trail_k_sigma: float = 1.2,
    exhaustion_scores: np.ndarray | None = None,
    exhaustion_threshold: float = 0.65,
    direct_flat_on_exhaustion: bool = False,
    bars_to_break: np.ndarray | None = None,
    flat_unprotected_before_break: bool = False,
) -> ExitTradeRecord:
    """Strictly causal bar-by-bar exit simulator with limit-lock deferral & gap stop fills."""
    n = series.n
    o, h, l, c = series.open, series.high, series.low, series.close
    locked = series.is_limit_lock
    d = entry.direction
    ep = entry.entry_price
    risk = max(abs(ep - entry.initial_stop), series.cost_spec.tick)
    sig = max(entry.sigma_price, series.cost_spec.tick)
    cost_1t = series.cost_spec.roundtrip_cost_price(slippage_ticks=1.0)
    cost_2t = series.cost_spec.roundtrip_cost_price(slippage_ticks=2.0)

    active_sl = entry.initial_stop
    tp_price = (ep + d * fixed_tp_r * risk) if fixed_tp_r is not None else None
    best_fav_price = ep
    mfe_r = 0.0
    mae_r = 0.0
    exit_idx = min(n - 1, entry.bar_idx + max_hold_bars)
    exit_price = float(c[exit_idx])
    reason = "max_hold"
    ratchet_armed = False

    end_limit = min(n - 1, entry.bar_idx + max_hold_bars)
    for j in range(entry.bar_idx + 1, end_limit + 1):
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])

        # 1) Check open gap past active stop FIRST (no optimistic fill)
        if (d == 1 and oj <= active_sl) or (d == -1 and oj >= active_sl):
            if locked[j]:
                # Defer to first unlocked bar
                k_un = j + 1
                while k_un < n and locked[k_un]:
                    k_un += 1
                exit_idx = min(n - 1, k_un)
                exit_price = float(o[exit_idx]) - d * 2.0 * series.cost_spec.tick
                reason = "sl_limit_deferred"
            else:
                exit_idx = j
                exit_price = oj
                reason = "sl_gap"
            mae_r = max(mae_r, d * (ep - exit_price) / risk)
            break

        # 2) Check open gap past fixed TP (if any)
        if tp_price is not None and ((d == 1 and oj >= tp_price) or (d == -1 and oj <= tp_price)):
            exit_idx = j
            exit_price = oj
            reason = "tp_gap"
            mfe_r = max(mfe_r, d * (exit_price - ep) / risk)
            break

        # 3) Intra-bar stop / TP check (worst-case stop priority if dual touch)
        hit_sl = (d == 1 and lj <= active_sl) or (d == -1 and hj >= active_sl)
        hit_tp = tp_price is not None and ((d == 1 and hj >= tp_price) or (d == -1 and lj <= tp_price))

        if hit_sl:
            exit_idx = j
            exit_price = active_sl
            reason = "sl_ratchet" if ratchet_armed else "sl_initial"
            mae_r = max(mae_r, d * (ep - (lj if d == 1 else hj)) / risk)
            break
        if hit_tp:
            exit_idx = j
            exit_price = float(tp_price)
            reason = "tp_hit"
            mfe_r = max(mfe_r, d * (exit_price - ep) / risk)
            break

        # Update excursions strictly after confirming still alive through bar j
        if d == 1:
            best_fav_price = max(best_fav_price, hj)
            mfe_r = max(mfe_r, (hj - ep) / risk)
            mae_r = max(mae_r, (ep - lj) / risk)
        else:
            best_fav_price = min(best_fav_price, lj)
            mfe_r = max(mfe_r, (ep - lj) / risk)
            mae_r = max(mae_r, (hj - ep) / risk)

        # 4) Close-of-bar exit policies (strictly causal: uses bar j close, takes effect j+1 or at close j)
        if mode == "fixed_horizon" and (j - entry.bar_idx) >= max_hold_bars:
            exit_idx = j
            exit_price = cj
            reason = "horizon_close"
            break

        if flat_unprotected_before_break and bars_to_break is not None:
            # D-75: flatten unprotected (unprofitable / <0.5R) position right before major break
            unrealized_r = d * (cj - ep) / risk
            if bars_to_break[j] < 1.0 and unrealized_r < 0.5:
                exit_idx = j
                exit_price = cj
                reason = "d75_pre_break_flat"
                break

        # Trailing stop updates (computed at close j, active for bar j+1)
        if mode in ("wide_trail", "hazard_ratchet"):
            cur_k = trail_k_sigma
            if mode == "hazard_ratchet" and exhaustion_scores is not None:
                sc_j = float(exhaustion_scores[j])
                unrealized_r = d * (cj - ep) / risk
                # Only engage exhaustion tightening once in profit (avoid premature stop-out at loss)
                if np.isfinite(sc_j) and sc_j >= exhaustion_threshold and unrealized_r > 0.5:
                    if direct_flat_on_exhaustion:
                        exit_idx = j
                        exit_price = cj
                        reason = "hazard_direct_flat"
                        break
                    cur_k = tight_trail_k_sigma
                    ratchet_armed = True

            cand_sl = best_fav_price - d * cur_k * sig
            if (d == 1 and cand_sl > active_sl) or (d == -1 and cand_sl < active_sl):
                active_sl = cand_sl

    gross_r = d * (exit_price - ep) / risk
    net_1t = gross_r - cost_1t / risk
    net_2t = gross_r - cost_2t / risk
    cap_eff = net_1t / mfe_r if mfe_r > 1e-6 else 0.0
    return ExitTradeRecord(
        entry_idx=entry.bar_idx,
        exit_idx=exit_idx,
        direction=d,
        bars_held=max(1, exit_idx - entry.bar_idx),
        exit_reason=reason,
        gross_r=gross_r,
        net_1t_r=net_1t,
        net_2t_r=net_2t,
        mfe_r=mfe_r,
        mae_r=mae_r,
        capture_efficiency=cap_eff,
    )


def summarize_exit_records(exit_name: str, records: Sequence[ExitTradeRecord]) -> ExitMenuSummary:
    if not records:
        return ExitMenuSummary(exit_name, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    n1 = np.array([r.net_1t_r for r in records], dtype=np.float64)
    n2 = np.array([r.net_2t_r for r in records], dtype=np.float64)
    sn1 = np.sort(n1)
    k_drop = max(0, int(np.floor(0.05 * sn1.size)))
    ex_top5 = float(np.sum(sn1[: sn1.size - k_drop]))
    fav_caps = [r.capture_efficiency for r in records if r.mfe_r >= 1.0]
    true_stops = sum(1 for r in records if r.exit_reason in ("sl_initial", "sl_gap", "sl_limit_deferred"))
    return ExitMenuSummary(
        exit_name=exit_name,
        n_trades=len(records),
        total_net_1t_r=float(np.sum(n1)),
        mean_net_1t_r=float(np.mean(n1)),
        total_net_2t_r=float(np.sum(n2)),
        ex_top5pct_net_1t_r=ex_top5,
        win_rate_1t=float(np.mean(n1 > 0.0)),
        true_stop_rate=float(true_stops) / float(len(records)),
        median_capture_eff_on_favorable=float(np.median(fav_caps)) if fav_caps else 0.0,
        median_bars_held=float(np.median([r.bars_held for r in records])),
    )


def evaluate_fixed_exit_menu(
    series: OHLCVSeries,
    entries: Sequence[FrozenEntry],
    *,
    is_24x7: bool = False,
) -> dict[str, ExitMenuSummary]:
    """Layer 1: Benchmark 4 parsimonious fixed exit primitives on identical frozen entries."""
    b2b = compute_bars_to_major_break(series.close_ts, series.tf_seconds, series.code, is_24x7=is_24x7)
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
# Layer 2: Bar-by-Bar Continuation / Exhaustion Risk Model (v5.1)
# ---------------------------------------------------------------------------

def build_continuation_exit_dataset(
    series: OHLCVSeries,
    feat_frame: FeatureFrame,
    entries: Sequence[FrozenEntry],
    *,
    lookahead_bars: int = 6,
    giveback_mult: float = 1.0,
    advance_mult: float = 1.0,
    max_hold_bars: int = 80,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Construct bar-by-bar continuation dataset for open positions (purely causal, non-PnL target).

    For each held bar `j` while alive inside an initial wide-trail simulation:
    - Features: direction-aligned feature vector `X_aligned[j]` (exact mirror for shorts)
      + 2 position state features: `[unrealized_profit_sigma, drawdown_from_peak_sigma]`.
    - Target `y_exhaust`:
      * `1` if within next `lookahead_bars`, price gives back `giveback_mult * sigma` BEFORE
        advancing another `advance_mult * sigma` (exhaustion / reversal hazard);
      * `0` otherwise (healthy continuation or benign consolidation).
    - Sample weight: `1 / bars_held_in_trade` so long-running trades do not dominate gradients!
    """
    n = series.n
    h, l, c = series.high, series.low, series.close
    X_rows: list[np.ndarray] = []
    y_rows: list[int] = []
    w_rows: list[float] = []

    for e in entries:
        d = e.direction
        ep = e.entry_price
        sig_e = max(e.sigma_price, series.cost_spec.tick)
        # Walk while above initial stop and within max_hold_bars
        best_p = ep
        held_bars: list[int] = []
        end_j = min(n - lookahead_bars - 1, e.bar_idx + max_hold_bars)
        for j in range(e.bar_idx + 1, end_j + 1):
            if (d == 1 and l[j] <= e.initial_stop) or (d == -1 and h[j] >= e.initial_stop):
                break
            if not feat_frame.valid_mask[j]:
                continue
            held_bars.append(j)
            best_p = max(best_p, float(h[j])) if d == 1 else min(best_p, float(l[j]))

        if not held_bars:
            continue
        w_per_bar = 1.0 / float(len(held_bars))
        best_p = ep
        for j in held_bars:
            cj = float(c[j])
            best_p = max(best_p, float(h[j])) if d == 1 else min(best_p, float(l[j]))
            sig_j = float(feat_frame.robust_vol_price[j])
            if not np.isfinite(sig_j) or sig_j <= 1e-12:
                continue

            # Direction-aligned mirror features (short multiplies by parity)
            x_bar = feat_frame.values[j] if d == 1 else (feat_frame.values[j] * feat_frame.parity)
            unr_sig = d * (cj - ep) / sig_e
            dd_peak = max(0.0, d * (best_p - cj) / sig_j)
            x_full = np.concatenate([x_bar, np.array([unr_sig, dd_peak], dtype=np.float64)])

            # Future competing risk: giveback first vs advance first over next `lookahead_bars`
            gb_p = cj - d * giveback_mult * sig_j
            ad_p = cj + d * advance_mult * sig_j
            y_exh = 0
            for k in range(j + 1, j + lookahead_bars + 1):
                hit_gb = (d == 1 and l[k] <= gb_p) or (d == -1 and h[k] >= gb_p)
                hit_ad = (d == 1 and h[k] >= ad_p) or (d == -1 and l[k] <= ad_p)
                if hit_gb:
                    # Conservative: dual-touch counts as giveback risk triggered
                    y_exh = 1
                    break
                if hit_ad:
                    y_exh = 0
                    break

            X_rows.append(x_full)
            y_rows.append(y_exh)
            w_rows.append(w_per_bar)

    if not X_rows:
        return (
            np.empty((0, feat_frame.values.shape[1] + 2), dtype=np.float64),
            np.empty(0, dtype=np.int8),
            np.empty(0, dtype=np.float64),
        )
    return (
        np.vstack(X_rows),
        np.asarray(y_rows, dtype=np.int8),
        np.asarray(w_rows, dtype=np.float64),
    )


class ContinuationExitHazardModel:
    """Predicts bar-by-bar exhaustion/giveback probability to trigger non-market trailing ratchet."""

    def __init__(
        self,
        *,
        backend: str = "hgb",
        max_depth: int = 3,
        l2_reg: float = 5.0,
        random_state: int = 42,
    ) -> None:
        self.backend = backend
        self.max_depth = max_depth
        self.l2_reg = l2_reg
        self.random_state = random_state
        self.clf_: HistGradientBoostingClassifier | LogisticRegression | None = None

    def fit(
        self,
        X_held: np.ndarray,
        y_exhaust: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> "ContinuationExitHazardModel":
        if self.backend == "hgb":
            min_leaf = max(20, int(round(0.03 * X_held.shape[0])))
            self.clf_ = HistGradientBoostingClassifier(
                max_depth=self.max_depth,
                max_leaf_nodes=min(8, 2 ** self.max_depth),
                min_samples_leaf=min_leaf,
                l2_regularization=self.l2_reg,
                max_iter=100,
                early_stopping=False,
                random_state=self.random_state,
            )
        else:
            self.clf_ = LogisticRegression(
                C=1.0 / max(self.l2_reg, 1e-3),
                max_iter=300,
                random_state=self.random_state,
            )
        self.clf_.fit(X_held, y_exhaust, sample_weight=sample_weight)
        return self

    def predict_exhaustion_prob(self, X_held: np.ndarray) -> np.ndarray:
        if self.clf_ is None:
            raise RuntimeError("ContinuationExitHazardModel not fitted")
        probs = self.clf_.predict_proba(X_held)
        cls_list = list(self.clf_.classes_)
        return probs[:, cls_list.index(1)] if 1 in cls_list else np.zeros(X_held.shape[0])
