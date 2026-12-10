"""High-Turnover Compounding Objective & Four Hard Veto Gates (`compound_objective.py`, v6.1).

Implements Section 6 of `SL-V6.1-P3-RELAY-20261208`:
- Four Hard Veto Gates (fail -> utility = `-inf`):
  1. `Winsorized_95%_Net_R > 0.0`
  2. `Monthly_Positive_Ratio >= 0.60`
  3. `contract_to_index_retention >= 0.75`
  4. `subbar_incomplete == 0`, `max_net_risk_u <= 1.000001`, and `N_wave_clusters >= min_clusters`
- Cross-sectional standardized utility:
  `U_compound = 0.35 * Z(Winsorized_95%_Mean_R) + 0.30 * Z(Monthly_Positive_Ratio)`
  `           + 0.20 * Z(Net_R_per_100_Hold_Bars) + 0.15 * Z(Exposure_Adjusted_Calmar)`
  `           - 0.15 * max(0.0, Ulcer_Index_Pct - 4.5)`
- Day-clustered paired block bootstrap for Gate 3 statistical verification.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

import numpy as np

from ..data_guard import DESIGN_2025_START_TS, MT4_2025_START_BEIJING_SERVER_TS, MT4_2025_START_UTC
from ..phase3_atlas import LeakageGuardError


def assert_pre2025_boundary(
    timestamps: np.ndarray | Sequence[int],
    *,
    is_mt4: bool = False,
    context: str = "",
) -> None:
    """Hard physical leakage fuse: reject any timestamp >= 2025-01-01 Beijing (P-11 aligned for MT4 CET)."""
    arr = np.asarray(timestamps, dtype=np.int64)
    if arr.size == 0:
        return
    limit = MT4_2025_START_BEIJING_SERVER_TS if is_mt4 else DESIGN_2025_START_TS
    mx = int(np.max(arr))
    if mx >= limit:
        raise LeakageGuardError(
            f"LeakageGuardError[{context}]: max timestamp {mx} >= 2025 boundary {limit} (is_mt4={is_mt4})."
        )


def winsorize_upper(values: np.ndarray, *, pct: float = 95.0) -> np.ndarray:
    """Cap top `(100 - pct)%` right tail at the `pct`-th percentile (purely upper winsorization)."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return arr.copy()
    cap = float(np.percentile(arr, pct))
    return np.minimum(arr, cap)


def compute_ex_top_pct_sum(values: np.ndarray, *, top_pct: float = 5.0) -> float:
    """Net sum after removing the largest `top_pct%` trades."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return 0.0
    k = max(1, int(np.floor(arr.size * (top_pct / 100.0))))
    if k >= arr.size:
        return 0.0
    return float(np.sum(np.sort(arr)[:-k]))


@dataclass
class CompoundMetrics:
    n_trades: int
    n_wave_clusters: int
    total_net_r: float
    mean_net_r: float
    win_rate: float
    winsorized_95_net_r: float
    winsorized_95_mean_r: float
    ex_top5_net_r: float
    total_hold_bars: float
    mean_hold_bars: float
    net_r_per_100_hold_bars: float
    active_months: int
    positive_months: int
    monthly_positive_ratio: float
    active_years: int
    positive_years: int
    all_years_positive: bool
    max_dd_r: float
    max_dd_hwm_pct: float
    longest_dd_days: float
    mar_r: float
    exposure_adjusted_calmar: float
    ulcer_index_pct: float
    worst_single_day_r: float
    contract_to_index_retention: float
    subbar_incomplete_count: int
    max_net_risk_u: float
    hard_gate_passed: bool
    hard_gate_failures: list[str] = field(default_factory=list)
    monthly_pnl_r: dict[str, float] = field(default_factory=dict)
    yearly_pnl_r: dict[str, float] = field(default_factory=dict)
    calmar_raw: float = 0.0
    time_in_market_ratio: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_compound_metrics(
    net_r: Sequence[float] | np.ndarray,
    hold_bars: Sequence[float] | np.ndarray,
    close_ts: Sequence[int] | np.ndarray,
    *,
    risk_per_u_pct: float = 1.0,
    contract_to_index_retention: float = 1.0,
    subbar_incomplete_count: int = 0,
    max_net_risk_u: float = 1.0,
    n_wave_clusters: int | None = None,
    min_wave_clusters: int = 250,
    min_monthly_positive_ratio: float = 0.60,
    min_retention: float = 0.75,
    enforce_min_clusters: bool = True,
    entry_ts: Sequence[int] | np.ndarray | None = None,
) -> CompoundMetrics:
    """Compute compounding efficiency, risk, monthly consistency, and four hard veto gates."""
    r = np.asarray(net_r, dtype=np.float64)
    hb = np.maximum(np.asarray(hold_bars, dtype=np.float64), 1.0)
    ts = np.asarray(close_ts, dtype=np.int64)
    n = int(r.size)
    n_clusters = int(n if n_wave_clusters is None else n_wave_clusters)

    if n == 0:
        return CompoundMetrics(
            n_trades=0,
            n_wave_clusters=0,
            total_net_r=0.0,
            mean_net_r=0.0,
            win_rate=0.0,
            winsorized_95_net_r=0.0,
            winsorized_95_mean_r=0.0,
            ex_top5_net_r=0.0,
            total_hold_bars=0.0,
            mean_hold_bars=0.0,
            net_r_per_100_hold_bars=0.0,
            active_months=0,
            positive_months=0,
            monthly_positive_ratio=0.0,
            active_years=0,
            positive_years=0,
            all_years_positive=False,
            max_dd_r=0.0,
            max_dd_hwm_pct=0.0,
            longest_dd_days=0.0,
            mar_r=0.0,
            exposure_adjusted_calmar=0.0,
            ulcer_index_pct=0.0,
            worst_single_day_r=0.0,
            contract_to_index_retention=float(contract_to_index_retention),
            subbar_incomplete_count=int(subbar_incomplete_count),
            max_net_risk_u=float(max_net_risk_u),
            hard_gate_passed=False,
            hard_gate_failures=["empty_ledger"],
        )

    order = np.argsort(ts, kind="mergesort")
    r_ord = r[order]
    hb_ord = hb[order]
    ts_ord = ts[order]

    w95_arr = winsorize_upper(r_ord, pct=95.0)
    total_r = float(np.sum(r_ord))
    mean_r = float(np.mean(r_ord))
    w95_net = float(np.sum(w95_arr))
    w95_mean = float(np.mean(w95_arr))
    ex_top5 = compute_ex_top_pct_sum(r_ord, top_pct=5.0)
    win_rate = float(np.mean(r_ord > 0.0))

    total_bars = float(np.sum(hb_ord))
    mean_bars = float(np.mean(hb_ord))
    net_r_per_100 = float(w95_net / max(total_bars / 100.0, 1e-9))

    # Monthly, yearly, and daily buckets.
    # Convention: domestic archive timestamps encode Asia/Shanghai wall-clock epoch,
    # MT4 SQLite timestamps encode server/UTC epoch; `tz=timezone.utc` yields native local trading date for both.
    monthly_map: dict[str, float] = {}
    yearly_map: dict[str, float] = {}
    daily_map: dict[str, float] = {}
    for rv, tv in zip(r_ord, ts_ord):
        dt = datetime.fromtimestamp(int(tv), tz=timezone.utc)
        ym = f"{dt.year:04d}-{dt.month:02d}"
        yr = f"{dt.year:04d}"
        dy = f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}"
        monthly_map[ym] = monthly_map.get(ym, 0.0) + float(rv)
        yearly_map[yr] = yearly_map.get(yr, 0.0) + float(rv)
        daily_map[dy] = daily_map.get(dy, 0.0) + float(rv)

    active_months = len(monthly_map)
    positive_months = sum(1 for v in monthly_map.values() if v > 0.0)
    monthly_pos_ratio = float(positive_months / active_months) if active_months > 0 else 0.0

    active_years = len(yearly_map)
    positive_years = sum(1 for v in yearly_map.values() if v > 0.0)
    all_years_pos = active_years > 0 and (positive_years == active_years)
    worst_day_r = float(min(daily_map.values())) if daily_map else 0.0

    # Equity curve, HWM drawdown (R and % of HWM assuming 1u = risk_per_u_pct% on additive R-equity base 100)
    eq_r = np.cumsum(r_ord)
    peak_r = np.maximum.accumulate(np.insert(eq_r, 0, 0.0))[1:]
    dd_r_series = peak_r - eq_r
    max_dd_r = float(np.max(dd_r_series))

    # Compounding HWM percentage curve: start equity = 1.0, each R scales equity by (1 + risk_per_u_pct/100 * r)
    step_ret = np.clip((float(risk_per_u_pct) / 100.0) * r_ord, -0.95, 5.0)
    eq_mult = np.cumprod(1.0 + step_ret)
    peak_mult = np.maximum.accumulate(np.insert(eq_mult, 0, 1.0))[1:]
    dd_pct_series = 100.0 * (peak_mult - eq_mult) / np.maximum(peak_mult, 1e-12)
    max_dd_hwm_pct = float(np.max(dd_pct_series))
    ulcer_index_pct = float(np.sqrt(np.mean(dd_pct_series ** 2)))

    # Longest drawdown duration in days
    longest_dd_sec = 0
    cur_peak = 0.0
    peak_ts = int(ts_ord[0])
    for eq_v, tv in zip(eq_r, ts_ord):
        if eq_v >= cur_peak - 1e-12:
            cur_peak = float(eq_v)
            peak_ts = int(tv)
        else:
            dur = int(tv) - peak_ts
            if dur > longest_dd_sec:
                longest_dd_sec = dur
    longest_dd_days = float(longest_dd_sec / 86400.0)

    span_years = max(0.25, float(int(ts_ord[-1]) - int(ts_ord[0])) / (365.25 * 86400.0))
    ann_r = total_r / span_years
    mar_r = float(ann_r / max(max_dd_r, 0.5))

    # Conservative Calmar (`cagr_pct / max(max_dd_hwm_pct, 1.0)`) + explicit time-in-market ratio.
    # Keep `exposure_adjusted_calmar` strictly conservative (never artificially inflated by dividing by small exposure)
    # while recording true interval-union time_in_market_ratio when entry_ts is provided.
    cagr_pct = 100.0 * (float(eq_mult[-1]) ** (1.0 / span_years) - 1.0) if eq_mult[-1] > 1e-9 else -100.0
    calmar_raw = float(cagr_pct / max(max_dd_hwm_pct, 1.0))

    time_in_market_ratio = 1.0
    if entry_ts is not None:
        ets = np.asarray(entry_ts, dtype=np.int64)
        if ets.shape[0] == n and int(ts_ord[-1]) > int(np.min(ets)):
            intervals = sorted((int(a), int(b)) for a, b in zip(ets, ts) if int(b) > int(a))
            union_sec = 0
            if intervals:
                cur_s, cur_e = intervals[0]
                for a, b in intervals[1:]:
                    if a <= cur_e:
                        if b > cur_e:
                            cur_e = b
                    else:
                        union_sec += cur_e - cur_s
                        cur_s, cur_e = a, b
                union_sec += cur_e - cur_s
            total_span_sec = max(1, int(ts_ord[-1]) - int(np.min(ets)))
            time_in_market_ratio = float(np.clip(union_sec / float(total_span_sec), 0.0, 1.0))
    exposure_calmar = calmar_raw

    # Four hard veto gates
    failures: list[str] = []
    if w95_net <= 0.0:
        failures.append(f"G1_winsorized95_non_positive({w95_net:+.2f}R)")
    if monthly_pos_ratio < float(min_monthly_positive_ratio) - 1e-12:
        failures.append(f"G2_monthly_pos_below_floor({monthly_pos_ratio:.3f}<{min_monthly_positive_ratio:.2f})")
    if float(contract_to_index_retention) < float(min_retention) - 1e-12:
        failures.append(f"G3_retention_below_floor({contract_to_index_retention:.3f}<{min_retention:.2f})")
    if int(subbar_incomplete_count) > 0:
        failures.append(f"G4_subbar_incomplete({subbar_incomplete_count})")
    if float(max_net_risk_u) > 1.000001:
        failures.append(f"G4_net_risk_u_exceeded({max_net_risk_u:.4f}>1.0)")
    if enforce_min_clusters and n_clusters < int(min_wave_clusters):
        failures.append(f"G4_low_clusters({n_clusters}<{min_wave_clusters})")

    return CompoundMetrics(
        n_trades=n,
        n_wave_clusters=n_clusters,
        total_net_r=round(total_r, 4),
        mean_net_r=round(mean_r, 5),
        win_rate=round(win_rate, 4),
        winsorized_95_net_r=round(w95_net, 4),
        winsorized_95_mean_r=round(w95_mean, 5),
        ex_top5_net_r=round(ex_top5, 4),
        total_hold_bars=round(total_bars, 2),
        mean_hold_bars=round(mean_bars, 2),
        net_r_per_100_hold_bars=round(net_r_per_100, 4),
        active_months=active_months,
        positive_months=positive_months,
        monthly_positive_ratio=round(monthly_pos_ratio, 4),
        active_years=active_years,
        positive_years=positive_years,
        all_years_positive=all_years_pos,
        max_dd_r=round(max_dd_r, 4),
        max_dd_hwm_pct=round(max_dd_hwm_pct, 3),
        longest_dd_days=round(longest_dd_days, 1),
        mar_r=round(mar_r, 4),
        exposure_adjusted_calmar=round(exposure_calmar, 4),
        calmar_raw=round(calmar_raw, 4),
        time_in_market_ratio=round(time_in_market_ratio, 4),
        ulcer_index_pct=round(ulcer_index_pct, 4),
        worst_single_day_r=round(worst_day_r, 4),
        contract_to_index_retention=round(float(contract_to_index_retention), 4),
        subbar_incomplete_count=int(subbar_incomplete_count),
        max_net_risk_u=round(float(max_net_risk_u), 6),
        hard_gate_passed=(len(failures) == 0),
        hard_gate_failures=failures,
        monthly_pnl_r={k: round(v, 4) for k, v in sorted(monthly_map.items())},
        yearly_pnl_r={k: round(v, 4) for k, v in sorted(yearly_map.items())},
    )


def raw_compound_utility(m: CompoundMetrics, *, enforce_hard_gates: bool = True) -> float:
    """Scale-stable single-candidate compounding utility for inner-fold selection."""
    if enforce_hard_gates and not m.hard_gate_passed:
        return float("-inf")
    ulcer_pen = 0.15 * max(0.0, float(m.ulcer_index_pct) - 4.5)
    return float(
        0.35 * (m.winsorized_95_mean_r * 10.0)
        + 0.30 * (m.monthly_positive_ratio * 5.0)
        + 0.20 * (m.net_r_per_100_hold_bars * 0.5)
        + 0.15 * min(m.exposure_adjusted_calmar, 10.0)
        - ulcer_pen
    )


def score_compound_candidates(
    candidates: Mapping[str, CompoundMetrics],
) -> dict[str, float]:
    """Score candidates using exact Section 6.2 cross-sectional Z-score `U_compound`.

    Candidates failing any hard veto gate receive `-inf`.
    """
    names = list(candidates.keys())
    scores: dict[str, float] = {k: float("-inf") for k in names}
    valid_names = [k for k in names if candidates[k].hard_gate_passed]
    if not valid_names:
        return scores

    if len(valid_names) == 1:
        k0 = valid_names[0]
        scores[k0] = raw_compound_utility(candidates[k0], enforce_hard_gates=True)
        return scores

    def _z(vals: np.ndarray) -> np.ndarray:
        sd = float(np.std(vals, ddof=0))
        if sd < 1e-12:
            return np.zeros_like(vals)
        return (vals - float(np.mean(vals))) / sd

    w95_v = np.array([candidates[k].winsorized_95_mean_r for k in valid_names], dtype=np.float64)
    mpr_v = np.array([candidates[k].monthly_positive_ratio for k in valid_names], dtype=np.float64)
    vel_v = np.array([candidates[k].net_r_per_100_hold_bars for k in valid_names], dtype=np.float64)
    cal_v = np.array([candidates[k].exposure_adjusted_calmar for k in valid_names], dtype=np.float64)
    ulc_v = np.array([candidates[k].ulcer_index_pct for k in valid_names], dtype=np.float64)

    u_arr = (
        0.35 * _z(w95_v)
        + 0.30 * _z(mpr_v)
        + 0.20 * _z(vel_v)
        + 0.15 * _z(cal_v)
        - 0.15 * np.maximum(0.0, ulc_v - 4.5)
    )
    for k, u in zip(valid_names, u_arr):
        scores[k] = round(float(u), 6)
    return scores


def day_cluster_paired_bootstrap_p(
    r_new: Sequence[float] | np.ndarray,
    r_base: Sequence[float] | np.ndarray,
    close_ts: Sequence[int] | np.ndarray,
    *,
    n_boot: int = 2000,
    seed: int = 42,
    winsorize_pct: float | None = 95.0,
) -> dict[str, float]:
    """One-sided paired day-cluster block bootstrap testing H1: mean(r_new - r_base) > 0."""
    rn = np.asarray(r_new, dtype=np.float64)
    rb = np.asarray(r_base, dtype=np.float64)
    ts = np.asarray(close_ts, dtype=np.int64)
    if rn.size == 0 or rn.size != rb.size:
        return {"delta_mean": 0.0, "p_one_sided": 1.0, "n_days": 0}

    if winsorize_pct is not None:
        rn = winsorize_upper(rn, pct=winsorize_pct)
        rb = winsorize_upper(rb, pct=winsorize_pct)

    diff = rn - rb
    day_ids = ts // 86400
    uniq_days, inv = np.unique(day_ids, return_inverse=True)
    n_days = int(uniq_days.size)
    obs_delta = float(np.mean(diff))
    if n_days < 2:
        return {"delta_mean": round(obs_delta, 6), "p_one_sided": 1.0 if obs_delta <= 0 else 0.5, "n_days": n_days}

    day_sums = np.bincount(inv, weights=diff, minlength=n_days)
    day_cnts = np.bincount(inv, minlength=n_days).astype(np.float64)

    rng = np.random.default_rng(int(seed))
    idx = rng.integers(0, n_days, size=(int(n_boot), n_days))
    boot_num = np.sum(day_sums[idx], axis=1)
    boot_den = np.maximum(np.sum(day_cnts[idx], axis=1), 1.0)
    boot_means = boot_num / boot_den

    # p-value for H0: delta <= 0 (fraction of bootstrap draws <= 0)
    p_val = float((1 + np.sum(boot_means <= 0.0)) / (int(n_boot) + 1))
    return {
        "delta_mean": round(obs_delta, 6),
        "p_one_sided": round(p_val, 5),
        "n_days": n_days,
    }


def compute_constitutional_breakdown(
    net_r: Sequence[float] | np.ndarray,
    symbols: Sequence[str],
    timeframes: Sequence[str],
    exit_reasons: Sequence[str],
) -> dict[str, Any]:
    """Compute AGENTS.md mandatory 7-item audit extensions:
    - true SL rate & mean adverse slippage beyond -1.0R
    - symbol x timeframe split
    - net R excluding Top-2 symbols & cross-symbol median net R
    """
    r = np.asarray(net_r, dtype=np.float64)
    n = int(r.size)
    if n == 0:
        return {
            "true_sl_rate": 0.0,
            "mean_sl_slippage_r": 0.0,
            "net_r_ex_top2_symbols": 0.0,
            "symbol_median_net_r": 0.0,
            "n_symbols": 0,
            "by_symbol": {},
            "by_timeframe": {},
            "by_symbol_timeframe": {},
        }

    sl_mask = np.array(
        [(str(rsn) == "sl" or float(rv) <= -0.95) for rsn, rv in zip(exit_reasons, r)],
        dtype=bool,
    )
    true_sl_rate = float(np.mean(sl_mask))
    if bool(np.any(sl_mask)):
        # Excess loss beyond -1.0R (positive number means worse slippage/gap)
        mean_sl_slip = float(np.mean(np.maximum(0.0, -r[sl_mask] - 1.0)))
    else:
        mean_sl_slip = 0.0

    by_sym: dict[str, list[float]] = {}
    by_tf: dict[str, list[float]] = {}
    by_sym_tf: dict[str, list[float]] = {}
    for rv, sym, tf in zip(r, symbols, timeframes):
        s_k = str(sym)
        t_k = str(tf)
        by_sym.setdefault(s_k, []).append(float(rv))
        by_tf.setdefault(t_k, []).append(float(rv))
        by_sym_tf.setdefault(f"{s_k}|{t_k}", []).append(float(rv))

    sym_totals = sorted([(k, float(np.sum(v))) for k, v in by_sym.items()], key=lambda kv: kv[1], reverse=True)
    net_ex_top2 = float(sum(v for _, v in sym_totals[2:])) if len(sym_totals) > 2 else 0.0
    sym_median = float(np.median([v for _, v in sym_totals])) if sym_totals else 0.0

    return {
        "true_sl_rate": round(true_sl_rate, 4),
        "mean_sl_slippage_r": round(mean_sl_slip, 5),
        "net_r_ex_top2_symbols": round(net_ex_top2, 4),
        "symbol_median_net_r": round(sym_median, 4),
        "n_symbols": len(by_sym),
        "by_symbol": {
            k: {"n": len(v), "net_r": round(float(np.sum(v)), 4), "mean_r": round(float(np.mean(v)), 5)}
            for k, v in sorted(by_sym.items())
        },
        "by_timeframe": {
            k: {"n": len(v), "net_r": round(float(np.sum(v)), 4), "mean_r": round(float(np.mean(v)), 5)}
            for k, v in sorted(by_tf.items())
        },
        "by_symbol_timeframe": {
            k: {"n": len(v), "net_r": round(float(np.sum(v)), 4), "mean_r": round(float(np.mean(v)), 5)}
            for k, v in sorted(by_sym_tf.items())
        },
    }
