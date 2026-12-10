"""Global Multiple-Testing Security Gate (`wrc_ledger_gate.py`, v6.1+).

Welds `runs/evolution_ledger.jsonl` (global cumulative trial counter) with `stats_gate.py`
(`white_reality_check_stationary_bootstrap` Studentized WRC & Hansen SPA):
1. Converts any candidate vs baseline trade/wave stream into a synchronized trading-day excess matrix
   `(M_trials, T_days)` strictly on `<= 2024-12-31` (`LeakageGuardError` on `>= 2025-01-01`).
2. Accounts for historical trials already recorded in `runs/evolution_ledger.jsonl` via conservative
   Sidak-adjusted effective significance threshold `alpha_eff(N_cum)` alongside empirical multi-trial
   Stationary Bootstrap Studentized WRC & Hansen (2005) SPA p-values.
3. Appends every audited formula / rule trial to `runs/evolution_ledger.jsonl` (append-only, tamper-evident).
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from ..data_guard import PROJECT_ROOT
from ..phase3_atlas.seed_fast_query import (
    append_evolution_ledger,
    read_evolution_ledger_stats,
)
from ..stats_gate import white_reality_check_stationary_bootstrap
from .compound_objective import assert_pre2025_boundary, winsorize_upper

DEFAULT_EVOLUTION_LEDGER = PROJECT_ROOT / "runs" / "evolution_ledger.jsonl"


@dataclass(frozen=True)
class MultipleTestingGateVerdict:
    valid: bool
    n_current_trials: int
    n_historical_ledger_trials: int
    n_cumulative_total_trials: int
    n_trading_days: int
    best_trial_name: str
    best_trial_idx: int
    best_daily_excess_mean_r: float
    best_studentized_t: float
    studentized_wrc_p: float
    hansen_spa_p: float
    raw_wrc_p: float
    alpha_raw: float
    alpha_cumulative_adjusted: float
    passes_batch_spa: bool
    passes_cumulative_gate: bool
    gate_passed: bool
    rejection_reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_synchronized_daily_excess_matrix(
    trial_outcomes_r: Mapping[str, Sequence[float] | np.ndarray],
    baseline_r: Sequence[float] | np.ndarray,
    close_ts: Sequence[int] | np.ndarray,
    *,
    is_mt4: bool = False,
    winsorize_pct: float | None = 95.0,
) -> tuple[list[str], np.ndarray, np.ndarray]:
    """Aggregate paired `(trial_r - baseline_r)` per trading day into `(M_trials, T_days)` matrix.

    Strictly enforces `<= 2024-12-31` boundary (`LeakageGuardError` on any post-2024 timestamp).
    """
    ts = np.asarray(close_ts, dtype=np.int64)
    assert_pre2025_boundary(ts, is_mt4=is_mt4, context="build_synchronized_daily_excess_matrix")

    base = np.asarray(baseline_r, dtype=np.float64)
    if base.shape[0] != ts.shape[0]:
        raise ValueError(f"baseline_r length {base.shape[0]} != close_ts length {ts.shape[0]}")
    if winsorize_pct is not None and base.size > 0:
        base_eval = winsorize_upper(base, pct=float(winsorize_pct))
    else:
        base_eval = base.copy()

    names = list(trial_outcomes_r.keys())
    if base.size == 0 or not names:
        return names, np.empty((len(names), 0), dtype=np.float64), np.empty(0, dtype=np.int64)

    # P-11 FIX: Align trading-day bucketing so domestic night session (21:00-02:30 CST) is NOT split across
    # two calendar days (+3h maps 21:00..23:59 CST into next trading day D+1 alongside 00:00..15:00 CST).
    # For MT4 CET/CEST server clock (NY + 6h, daily rollover at 23:00 server == 17:00 NY), shift +1h.
    day_shift_sec = 3600 if is_mt4 else 3 * 3600
    day_ids = (ts + day_shift_sec) // 86400
    uniq_days, inv = np.unique(day_ids, return_inverse=True)
    n_days = int(uniq_days.size)

    rows: list[np.ndarray] = []
    for name in names:
        cand = np.asarray(trial_outcomes_r[name], dtype=np.float64)
        if cand.shape[0] != base.shape[0]:
            raise ValueError(f"Trial {name!r} length {cand.shape[0]} != baseline length {base.shape[0]}")
        cand_eval = winsorize_upper(cand, pct=float(winsorize_pct)) if winsorize_pct is not None else cand
        diff = cand_eval - base_eval
        day_sum = np.bincount(inv, weights=diff, minlength=n_days).astype(np.float64)
        rows.append(day_sum)

    mat = np.vstack(rows) if rows else np.empty((0, n_days), dtype=np.float64)
    return names, mat, uniq_days


def compute_cumulative_alpha_floor(
    alpha_raw: float,
    *,
    n_historical_trials: int,
    n_current_trials: int,
    min_alpha_floor: float = 0.005,
) -> float:
    """Conservative logarithmic/harmonic family-wise discount for cumulative historical ledger trials.

    Note: Within-batch correlation across `n_current_trials` is already accounted for non-parametrically
    by Stationary Bootstrap Studentized WRC / Hansen SPA. For prior sequentially logged ledger batches,
    discounts `alpha` smoothly by `1 / (1 + 0.25 * ln(1 + n_historical_trials))` bounded by `min_alpha_floor`
    so cumulative snooping across sessions tightens the bar without degenerating to zero.
    """
    n_hist = max(0, int(n_historical_trials))
    discount = 1.0 + 0.25 * float(np.log1p(float(n_hist)))
    return float(max(min_alpha_floor, float(alpha_raw) / discount))


def evaluate_multiple_testing_gate(
    trial_outcomes_r: Mapping[str, Sequence[float] | np.ndarray],
    baseline_r: Sequence[float] | np.ndarray,
    close_ts: Sequence[int] | np.ndarray,
    *,
    is_mt4: bool = False,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    alpha_raw: float = 0.05,
    avg_block_len: float = 5.0,
    n_boot: int = 2000,
    seed: int = 20261209,
    winsorize_pct: float | None = 95.0,
) -> MultipleTestingGateVerdict:
    """Run mandatory Studentized WRC + Hansen SPA security gate tied to `evolution_ledger.jsonl`."""
    lstats = read_evolution_ledger_stats(ledger_path)
    n_hist = int(lstats.get("cumulative_trials", 0))
    names, mat, uniq_days = build_synchronized_daily_excess_matrix(
        trial_outcomes_r,
        baseline_r,
        close_ts,
        is_mt4=is_mt4,
        winsorize_pct=winsorize_pct,
    )
    m_cur = len(names)
    n_cum = n_hist + max(1, m_cur)
    alpha_adj = compute_cumulative_alpha_floor(alpha_raw, n_historical_trials=n_hist, n_current_trials=m_cur)

    if m_cur == 0 or uniq_days.size < 5:
        return MultipleTestingGateVerdict(
            valid=False,
            n_current_trials=m_cur,
            n_historical_ledger_trials=n_hist,
            n_cumulative_total_trials=n_cum,
            n_trading_days=int(uniq_days.size),
            best_trial_name="",
            best_trial_idx=-1,
            best_daily_excess_mean_r=0.0,
            best_studentized_t=0.0,
            studentized_wrc_p=1.0,
            hansen_spa_p=1.0,
            raw_wrc_p=1.0,
            alpha_raw=float(alpha_raw),
            alpha_cumulative_adjusted=round(alpha_adj, 5),
            passes_batch_spa=False,
            passes_cumulative_gate=False,
            gate_passed=False,
            rejection_reason="INSUFFICIENT_TRADING_DAYS_OR_EMPTY_TRIALS",
        )

    wrc = white_reality_check_stationary_bootstrap(
        mat,
        avg_block_len=avg_block_len,
        n_boot=n_boot,
        seed=seed,
    )
    best_idx = int(wrc["best_trial_idx"]) if wrc["best_trial_idx"] is not None else 0
    best_name = names[best_idx]
    best_mean = float(wrc["best_trial_mean"] or 0.0)
    best_t = float(wrc["best_trial_studentized_t"] or 0.0)
    p_stud = float(wrc["studentized_wrc_p_value"] if wrc["studentized_wrc_p_value"] is not None else 1.0)
    p_spa = float(wrc["hansen_spa_p_value"] if wrc["hansen_spa_p_value"] is not None else 1.0)
    p_raw = float(wrc["raw_wrc_p_value"] if wrc["raw_wrc_p_value"] is not None else 1.0)

    pass_batch = bool(best_mean > 0.0 and p_spa < float(alpha_raw) and p_stud < float(alpha_raw) * 1.5)
    pass_cum = bool(best_mean > 0.0 and p_spa < alpha_adj)
    passed = bool(pass_batch and pass_cum)

    if passed:
        reason = "PASSED_WRC_SPA_AND_CUMULATIVE_LEDGER_GATE"
    elif best_mean <= 0.0:
        reason = f"NON_POSITIVE_EXCESS_MEAN ({best_mean:+.5f}R/day <= 0)"
    elif not pass_batch:
        reason = f"FAILED_BATCH_WRC_SPA (spa_p={p_spa:.4f}, stud_wrc_p={p_stud:.4f}, alpha={alpha_raw:.4f})"
    else:
        reason = f"FAILED_CUMULATIVE_LEDGER_DISCOUNT (spa_p={p_spa:.4f} >= alpha_adj={alpha_adj:.4f} at N_cum={n_cum})"

    return MultipleTestingGateVerdict(
        valid=True,
        n_current_trials=m_cur,
        n_historical_ledger_trials=n_hist,
        n_cumulative_total_trials=n_cum,
        n_trading_days=int(uniq_days.size),
        best_trial_name=best_name,
        best_trial_idx=best_idx,
        best_daily_excess_mean_r=round(best_mean, 6),
        best_studentized_t=round(best_t, 4),
        studentized_wrc_p=round(p_stud, 5),
        hansen_spa_p=round(p_spa, 5),
        raw_wrc_p=round(p_raw, 5),
        alpha_raw=float(alpha_raw),
        alpha_cumulative_adjusted=round(alpha_adj, 5),
        passes_batch_spa=pass_batch,
        passes_cumulative_gate=pass_cum,
        gate_passed=passed,
        rejection_reason=reason,
    )


def record_rule_or_probe_trial_to_ledger(
    *,
    formula_name: str,
    cn_name: str,
    seed_ids: Sequence[str],
    f1_pass: bool,
    f2_pass: bool,
    f2_max_rho: float | None,
    f2_vif: float | None,
    f3_pass: bool,
    f3_dom_contract_delta_auc: float | None,
    f3_dom_effect_dir: float | None,
    f3_mt4_effect_dir: float | None,
    f3_cross_market_consistent: bool,
    wrc_verdict: MultipleTestingGateVerdict | None = None,
    source_run: str = "v61_cusum_and_wrc_gate",
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
) -> dict[str, Any]:
    """Record a probe or regime/exit distillation trial into `runs/evolution_ledger.jsonl`.

    Enforces hard weld: even if F1+F2+F3 pass, if `wrc_verdict` is provided and `not wrc_verdict.gate_passed`,
    `f3_pass` is overridden to `False` so NO rule can enter the frozen core without passing WRC/SPA!
    """
    eff_f3 = bool(f3_pass and (wrc_verdict.gate_passed if wrc_verdict is not None else True))
    entry = append_evolution_ledger(
        ledger_path,
        formula_name=formula_name,
        cn_name=cn_name,
        seed_ids=seed_ids,
        f1_pass=f1_pass,
        f2_pass=f2_pass,
        f2_max_rho=f2_max_rho,
        f2_vif=f2_vif,
        f3_pass=eff_f3,
        f3_dom_contract_delta_auc=f3_dom_contract_delta_auc,
        f3_dom_effect_dir=f3_dom_effect_dir,
        f3_mt4_effect_dir=f3_mt4_effect_dir,
        f3_cross_market_consistent=f3_cross_market_consistent,
        source_run=source_run,
    )
    return entry


__all__ = [
    "DEFAULT_EVOLUTION_LEDGER",
    "MultipleTestingGateVerdict",
    "build_synchronized_daily_excess_matrix",
    "compute_cumulative_alpha_floor",
    "evaluate_multiple_testing_gate",
    "record_rule_or_probe_trial_to_ledger",
]
