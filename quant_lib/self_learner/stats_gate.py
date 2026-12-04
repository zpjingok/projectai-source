"""Statistical verification gates (v5.2):
- Dual-metric decomposition: move rate F_++F_- vs conditional directional win rate F_+/(F_++F_-),
  same-timestamp flipped-direction contrast, pre-escape MAE, and 8-24 bar anti-retrace median.
- Synchronized cross-instrument circular-shift permutation test (1,000-2,000 perms) with
  post-seam masking of `L_max` bars (e.g., 168 on 30m/60m, 600 on 5m-15m) so long MAs are
  never corrupted by circular wrap discontinuities.
- Matched-volatility stratification (Mantel-Haenszel pooled directional odds/edge across
  entry volatility tertiles, permitting voluntary flat/low-frequency behavior in Q3 while
  requiring every main battleground tertile with >= 20% trade share to beat its matched
  MA60 slope & flipped-direction baselines; v5.2 Patch-4).
- Benjamini-Hochberg FDR multiple-testing control.
- Cross-instrument robustness slices: all-15 median, ex-DCE.p (14-instrument) summary,
  ex-Top2 symbols, and 5-sector leave-one-sector-out summaries.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

import numpy as np

from .data_guard import normalize_code

EPS = 1e-12


@dataclass
class EvaluationMetrics:
    n_signals: int
    n_clusters: int
    coverage: float
    p_move: float                    # (n_tp + n_sl) / n_signals
    p_dir_given_move: float          # n_tp / (n_tp + n_sl)
    p_tp_all: float                  # n_tp / n_signals (includes timeouts in denominator!)
    p_sl_all: float                  # n_sl / n_signals
    timeout_rate: float              # n_timeout / n_signals
    ambiguity_rate: float            # unresolved finest-bar dual-touch fraction
    mean_net_1t: float               # realized net return (1t) incl. timeouts
    mean_net_2t: float               # realized net return (2t)
    mean_net_kinetic: float          # realized net return (kinetic slippage)
    median_pre_escape_mae: float     # median adverse move before exit/TP
    median_post_disp_8_24: float     # v5.2 Patch-5 anti-retrace check (>= 0 => ignition)
    worst_5_net_1t_sum: float        # left-tail concentration audit
    ex_top5pct_net_1t_sum: float     # right-tail removal audit


def compute_signal_metrics(
    signal_dir: np.ndarray,
    long_outcomes: "BarrierOutcomeTable",
    short_outcomes: "BarrierOutcomeTable",
    *,
    eligible_mask: np.ndarray,
    cluster_ids: np.ndarray | None = None,
) -> EvaluationMetrics:
    """Compute full anti-cheat metrics (all-triggers denominator including timeouts)."""
    sig = np.asarray(signal_dir, dtype=np.int8)
    elig = np.asarray(eligible_mask, dtype=bool)
    n_elig = int(np.sum(elig))
    active = elig & (sig != 0)
    idx = np.where(active)[0]
    n_sig = int(idx.size)
    if n_sig == 0:
        return EvaluationMetrics(
            n_signals=0,
            n_clusters=0,
            coverage=0.0,
            p_move=0.0,
            p_dir_given_move=0.5,
            p_tp_all=0.0,
            p_sl_all=0.0,
            timeout_rate=0.0,
            ambiguity_rate=0.0,
            mean_net_1t=0.0,
            mean_net_2t=0.0,
            mean_net_kinetic=0.0,
            median_pre_escape_mae=0.0,
            median_post_disp_8_24=0.0,
            worst_5_net_1t_sum=0.0,
            ex_top5pct_net_1t_sum=0.0,
        )

    is_long = sig[idx] == 1
    ec = np.where(is_long, long_outcomes.event_code[idx], short_outcomes.event_code[idx])
    amb = np.where(is_long, long_outcomes.ambiguous_touch[idx], short_outcomes.ambiguous_touch[idx])
    n1 = np.where(is_long, long_outcomes.net_ret_1t_sigma[idx], short_outcomes.net_ret_1t_sigma[idx])
    n2 = np.where(is_long, long_outcomes.net_ret_2t_sigma[idx], short_outcomes.net_ret_2t_sigma[idx])
    nk = np.where(is_long, long_outcomes.net_ret_kinetic_sigma[idx], short_outcomes.net_ret_kinetic_sigma[idx])
    pmae = np.where(is_long, long_outcomes.pre_escape_mae[idx], short_outcomes.pre_escape_mae[idx])
    pdisp = np.where(
        is_long, long_outcomes.post_escape_disp_8_24[idx], short_outcomes.post_escape_disp_8_24[idx]
    )

    n_tp = int(np.sum(ec == 1))
    n_sl = int(np.sum(ec == -1))
    n_to = int(np.sum(ec == 0))
    n_move = n_tp + n_sl

    sorted_n1 = np.sort(n1[np.isfinite(n1)])
    k_worst = min(5, sorted_n1.size)
    worst_5 = float(np.sum(sorted_n1[:k_worst])) if k_worst > 0 else 0.0
    k_drop = max(0, int(np.floor(0.05 * sorted_n1.size)))
    ex_top5 = float(np.sum(sorted_n1[: sorted_n1.size - k_drop])) if sorted_n1.size > 0 else 0.0

    fin_pdisp = pdisp[np.isfinite(pdisp)]
    n_cl = int(np.unique(cluster_ids[idx]).size) if cluster_ids is not None else n_sig

    return EvaluationMetrics(
        n_signals=n_sig,
        n_clusters=n_cl,
        coverage=float(n_sig) / float(max(1, n_elig)),
        p_move=float(n_move) / float(n_sig),
        p_dir_given_move=float(n_tp) / float(n_move) if n_move > 0 else 0.5,
        p_tp_all=float(n_tp) / float(n_sig),
        p_sl_all=float(n_sl) / float(n_sig),
        timeout_rate=float(n_to) / float(n_sig),
        ambiguity_rate=float(np.mean(amb)),
        mean_net_1t=float(np.nanmean(n1)),
        mean_net_2t=float(np.nanmean(n2)),
        mean_net_kinetic=float(np.nanmean(nk)),
        median_pre_escape_mae=float(np.nanmedian(pmae)),
        median_post_disp_8_24=float(np.median(fin_pdisp)) if fin_pdisp.size > 0 else 0.0,
        worst_5_net_1t_sum=worst_5,
        ex_top5pct_net_1t_sum=ex_top5,
    )


# ---------------------------------------------------------------------------
# Benjamini-Hochberg FDR Multiple-Testing Correction
# ---------------------------------------------------------------------------

def benjamini_hochberg_fdr(p_values: Sequence[float]) -> np.ndarray:
    """Return BH-adjusted q-values preserving input ordering."""
    p = np.asarray(p_values, dtype=np.float64)
    m = p.size
    if m == 0:
        return np.empty(0, dtype=np.float64)
    order = np.argsort(p)
    ranked = p[order]
    ranks = np.arange(1, m + 1, dtype=np.float64)
    q_ranked = ranked * float(m) / ranks
    # Enforce monotonicity from right to left
    q_ranked = np.minimum.accumulate(q_ranked[::-1])[::-1]
    q_ranked = np.clip(q_ranked, 0.0, 1.0)
    q = np.empty(m, dtype=np.float64)
    q[order] = q_ranked
    return q


# ---------------------------------------------------------------------------
# Synchronized Circular-Shift Permutation with Seam Masking (v5.2 Fix-6)
# ---------------------------------------------------------------------------

@dataclass
class PermutationTestResult:
    observed_stat: float
    null_mean: float
    null_std: float
    null_q95: float
    p_value: float          # (1 + count(null >= obs)) / (1 + n_perms)
    n_perms: int
    seam_mask_bars: int


def synchronized_circular_shift_test(
    symbol_signals: dict[str, np.ndarray],
    symbol_long_returns: dict[str, np.ndarray],
    symbol_short_returns: dict[str, np.ndarray],
    symbol_valid_masks: dict[str, np.ndarray],
    *,
    seam_mask_bars: int,
    n_perms: int = 1000,
    seed: int = 20251203,
    min_shift_frac: float = 0.05,
) -> PermutationTestResult:
    """Cross-instrument synchronized circular-shift permutation test with post-seam masking.

    Preserves cross-instrument co-movement by applying a SHARED fractional shift `u in [min_shift_frac, 1 - min_shift_frac]`
    across all instruments simultaneously (`shift_s = round(u * N_s)`), then masks out `seam_mask_bars`
    post-seam bars on every instrument so long MAs across circular wrap boundaries never pollute the null.
    Evaluates equal-weighted mean across instruments (prevents high-bar-count assets dominating).
    """
    codes = sorted(symbol_signals.keys())
    if not codes:
        return PermutationTestResult(0.0, 0.0, 0.0, 0.0, 1.0, n_perms, seam_mask_bars)

    def eval_stat(shift_frac: float | None) -> float:
        per_sym = []
        for code in codes:
            sig = symbol_signals[code]
            rl = symbol_long_returns[code]
            rs = symbol_short_returns[code]
            vm = symbol_valid_masks[code]
            n = sig.shape[0]
            if n == 0:
                continue
            if shift_frac is None:
                sig_s = sig
                mask_s = vm
            else:
                k = int(round(shift_frac * n)) % n
                if k == 0:
                    k = max(1, int(min_shift_frac * n))
                sig_s = np.roll(sig, k)
                # Mask `seam_mask_bars` bars starting at circular wrap seam `k`
                mask_s = vm.copy()
                seam_end = min(n, k + seam_mask_bars)
                mask_s[k:seam_end] = False
                if k + seam_mask_bars > n:
                    mask_s[: (k + seam_mask_bars) - n] = False

            act = mask_s & (sig_s != 0)
            if not np.any(act):
                per_sym.append(0.0)
                continue
            rets = np.where(sig_s[act] == 1, rl[act], rs[act])
            fin = rets[np.isfinite(rets)]
            per_sym.append(float(np.mean(fin)) if fin.size > 0 else 0.0)
        return float(np.mean(per_sym)) if per_sym else 0.0

    obs = eval_stat(None)
    rng = np.random.default_rng(seed)
    null_stats = np.empty(n_perms, dtype=np.float64)
    for b in range(n_perms):
        u = float(rng.uniform(min_shift_frac, 1.0 - min_shift_frac))
        null_stats[b] = eval_stat(u)

    p_val = float(1 + np.sum(null_stats >= obs)) / float(1 + n_perms)
    return PermutationTestResult(
        observed_stat=obs,
        null_mean=float(np.mean(null_stats)),
        null_std=float(np.std(null_stats)),
        null_q95=float(np.quantile(null_stats, 0.95)),
        p_value=p_val,
        n_perms=n_perms,
        seam_mask_bars=seam_mask_bars,
    )


# ---------------------------------------------------------------------------
# Matched-Volatility Stratification (Mantel-Haenszel, v5.2 Patch-4)
# ---------------------------------------------------------------------------

@dataclass
class VolatilityStratumReport:
    tertile: int                # 0=low(Q1), 1=mid(Q2), 2=high(Q3)
    trade_share: float
    is_main_battleground: bool  # trade_share >= 0.20
    n_trades: int
    model_mean_net_1t: float
    baseline_mean_net_1t: float
    flipped_mean_net_1t: float
    beats_both_in_stratum: bool


@dataclass
class StratifiedVolatilityAudit:
    strata: list[VolatilityStratumReport]
    mh_pooled_excess_net_1t: float   # Mantel-Haenszel harmonic-weighted excess over baseline
    mh_pooled_flipped_excess: float  # excess over same-timestamp flipped direction
    all_main_strata_pass: bool


def evaluate_matched_volatility_stratification(
    entry_vol: np.ndarray,
    model_signal: np.ndarray,
    baseline_signal: np.ndarray,
    long_net_1t: np.ndarray,
    short_net_1t: np.ndarray,
    eligible_mask: np.ndarray,
    *,
    main_share_threshold: float = 0.20,
) -> StratifiedVolatilityAudit:
    """v5.2 Patch-4: Matched-volatility tertile audit preventing Q3 false-rejection.

    Allows the model to stay flat/low-frequency in Q3 climax volatility; requires every
    main battleground tertile (trade_share >= 20%) to independently beat BOTH the matched-tertile
    baseline (e.g., MA60 slope) AND same-timestamp flipped-direction contrast, and reports
    Mantel-Haenszel inverse-variance/harmonic weighted pooled excess across strata.
    """
    elig = np.asarray(eligible_mask, dtype=bool) & np.isfinite(entry_vol)
    vols_e = entry_vol[elig]
    if vols_e.size < 30:
        return StratifiedVolatilityAudit([], 0.0, 0.0, False)

    q33, q67 = np.quantile(vols_e, [1.0 / 3.0, 2.0 / 3.0])
    bins = np.zeros(entry_vol.shape[0], dtype=np.int8)
    bins[entry_vol > q33] = 1
    bins[entry_vol > q67] = 2

    total_model_trades = int(np.sum(elig & (model_signal != 0)))
    reports: list[VolatilityStratumReport] = []
    mh_num_base = 0.0
    mh_num_flip = 0.0
    mh_den = 0.0
    all_main_pass = True

    for t_id in (0, 1, 2):
        in_t = elig & (bins == t_id)
        m_act = in_t & (model_signal != 0)
        b_act = in_t & (baseline_signal != 0)
        n_m = int(np.sum(m_act))
        n_b = int(np.sum(b_act))
        share = float(n_m) / float(max(1, total_model_trades))
        is_main = share >= main_share_threshold

        m_ret = np.where(model_signal[m_act] == 1, long_net_1t[m_act], short_net_1t[m_act])
        f_ret = np.where(model_signal[m_act] == 1, short_net_1t[m_act], long_net_1t[m_act])
        b_ret = np.where(baseline_signal[b_act] == 1, long_net_1t[b_act], short_net_1t[b_act])

        m_mean = float(np.nanmean(m_ret)) if n_m > 0 else 0.0
        f_mean = float(np.nanmean(f_ret)) if n_m > 0 else 0.0
        b_mean = float(np.nanmean(b_ret)) if n_b > 0 else 0.0

        beats = (m_mean > b_mean) and (m_mean > f_mean) if n_m > 0 else True
        if is_main and not beats:
            all_main_pass = False

        # Mantel-Haenszel harmonic weight n_m * n_b / (n_m + n_b)
        if n_m > 0 and n_b > 0:
            w_mh = float(n_m * n_b) / float(n_m + n_b)
            mh_num_base += w_mh * (m_mean - b_mean)
            mh_num_flip += w_mh * (m_mean - f_mean)
            mh_den += w_mh

        reports.append(
            VolatilityStratumReport(
                tertile=t_id,
                trade_share=share,
                is_main_battleground=is_main,
                n_trades=n_m,
                model_mean_net_1t=m_mean,
                baseline_mean_net_1t=b_mean,
                flipped_mean_net_1t=f_mean,
                beats_both_in_stratum=beats,
            )
        )

    pooled_base = mh_num_base / mh_den if mh_den > EPS else 0.0
    pooled_flip = mh_num_flip / mh_den if mh_den > EPS else 0.0
    if total_model_trades == 0:
        all_main_pass = False

    return StratifiedVolatilityAudit(
        strata=reports,
        mh_pooled_excess_net_1t=float(pooled_base),
        mh_pooled_flipped_excess=float(pooled_flip),
        all_main_strata_pass=all_main_pass,
    )


# ---------------------------------------------------------------------------
# Cross-Instrument & Sector Robustness Summary (Incl. ex-DCE.p 14-Symbol Slice)
# ---------------------------------------------------------------------------

def summarize_cross_symbol_robustness(
    per_symbol_net_1t: dict[str, float],
    per_symbol_sector: dict[str, str],
) -> dict[str, object]:
    """Report all-15 median/positive count, ex-DCE.p (14-symbol) slice, ex-Top2, and 5-sector LOO."""
    items = [(normalize_code(k), float(v)) for k, v in per_symbol_net_1t.items() if np.isfinite(v)]
    if not items:
        return {
            "n_symbols": 0,
            "n_positive": 0,
            "all_median": 0.0,
            "all_mean": 0.0,
            "ex_palm_oil_14_mean": 0.0,
            "ex_palm_oil_14_median": 0.0,
            "ex_top2_mean": 0.0,
            "leave_one_sector_out": {},
        }

    vals = np.array([v for _, v in items], dtype=np.float64)
    ex_p = np.array([v for k, v in items if k != "DCE.p"], dtype=np.float64)
    sorted_vals = np.sort(vals)
    ex_top2 = sorted_vals[:-2] if sorted_vals.size > 2 else sorted_vals

    sectors = sorted({per_symbol_sector.get(k, "Unknown") for k, _ in items})
    loo_sector: dict[str, float] = {}
    for sec in sectors:
        rem = [v for k, v in items if per_symbol_sector.get(k, "Unknown") != sec]
        loo_sector[f"ex_{sec}"] = float(np.mean(rem)) if rem else 0.0

    return {
        "n_symbols": int(vals.size),
        "n_positive": int(np.sum(vals > 0.0)),
        "all_median": float(np.median(vals)),
        "all_mean": float(np.mean(vals)),
        "ex_palm_oil_14_mean": float(np.mean(ex_p)) if ex_p.size > 0 else 0.0,
        "ex_palm_oil_14_median": float(np.median(ex_p)) if ex_p.size > 0 else 0.0,
        "ex_top2_mean": float(np.mean(ex_top2)) if ex_top2.size > 0 else 0.0,
        "leave_one_sector_out": loo_sector,
    }
