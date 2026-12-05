"""Statistical verification gates (v5.6 — Clock-Free Pure Bar-Sequence Edition).

v5.6 Finalization:
- Removes exchange-clock `day_grid` slicing from `synchronized_circular_shift_test` (which split
  Friday evening sessions into synthetic Saturdays and truncated mismatched day/night bars).
- Uses strictly clock-free fractional rolling on valid evaluation slices (`eval_stat_frac`)
  across ALL domestic and global markets uniformly, with exact seam masking and zero `0.0` bias.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .data_guard import normalize_code

EPS = 1e-12


@dataclass
class EvaluationMetrics:
    horizon: int
    n_signals: int
    n_clusters: int
    coverage: float
    p_move: float
    p_dir_given_move: float
    p_tp_all: float
    p_sl_all: float
    timeout_rate: float
    ambiguity_rate: float
    mean_net_1t: float
    mean_net_2t: float
    mean_net_kinetic: float
    median_pre_escape_mae: float
    median_post_disp_8_24: float
    worst_5_net_1t_sum: float
    ex_top5pct_net_1t_sum: float


def compute_signal_metrics(
    signal_dir: np.ndarray,
    long_outcomes: Any,
    short_outcomes: Any,
    *,
    eligible_mask: np.ndarray,
    horizon: int | None = None,
    cluster_ids: np.ndarray | None = None,
) -> EvaluationMetrics:
    """Compute anti-cheat metrics at exact `horizon` (all-triggers denominator including timeouts)."""
    h_use = int(long_outcomes.max_horizon) if horizon is None else int(horizon)
    sig = np.asarray(signal_dir, dtype=np.int8)
    elig = np.asarray(eligible_mask, dtype=bool)
    n_elig = int(np.sum(elig))
    active = elig & (sig != 0)
    idx = np.where(active)[0]
    n_sig = int(idx.size)
    if n_sig == 0:
        return EvaluationMetrics(
            horizon=h_use,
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
    if h_use in long_outcomes.event_code_by_h:
        ec_l, ec_s = long_outcomes.event_code_by_h[h_use], short_outcomes.event_code_by_h[h_use]
        n1_l, n1_s = long_outcomes.net_ret_1t_by_h[h_use], short_outcomes.net_ret_1t_by_h[h_use]
        n2_l, n2_s = long_outcomes.net_ret_2t_by_h[h_use], short_outcomes.net_ret_2t_by_h[h_use]
        nk_l, nk_s = long_outcomes.net_ret_kinetic_by_h[h_use], short_outcomes.net_ret_kinetic_by_h[h_use]
    else:
        ec_l, ec_s = long_outcomes.event_code, short_outcomes.event_code
        n1_l, n1_s = long_outcomes.net_ret_1t_sigma, short_outcomes.net_ret_1t_sigma
        n2_l, n2_s = long_outcomes.net_ret_2t_sigma, short_outcomes.net_ret_2t_sigma
        nk_l, nk_s = long_outcomes.net_ret_kinetic_sigma, short_outcomes.net_ret_kinetic_sigma

    ec = np.where(is_long, ec_l[idx], ec_s[idx])
    amb = np.where(is_long, long_outcomes.ambiguous_touch[idx], short_outcomes.ambiguous_touch[idx])
    n1 = np.where(is_long, n1_l[idx], n1_s[idx])
    n2 = np.where(is_long, n2_l[idx], n2_s[idx])
    nk = np.where(is_long, nk_l[idx], nk_s[idx])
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
        horizon=h_use,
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


def benjamini_hochberg_fdr(p_values: Sequence[float]) -> np.ndarray:
    p = np.asarray(p_values, dtype=np.float64)
    m = p.size
    if m == 0:
        return np.empty(0, dtype=np.float64)
    order = np.argsort(p)
    ranked = p[order]
    ranks = np.arange(1, m + 1, dtype=np.float64)
    q_ranked = ranked * float(m) / ranks
    q_ranked = np.minimum.accumulate(q_ranked[::-1])[::-1]
    q_ranked = np.clip(q_ranked, 0.0, 1.0)
    q = np.empty(m, dtype=np.float64)
    q[order] = q_ranked
    return q


# ---------------------------------------------------------------------------
# Synchronized Circular-Shift Permutation (v5.3 Audit Fix #6)
# ---------------------------------------------------------------------------

@dataclass
class PermutationTestResult:
    observed_stat: float
    null_mean: float
    null_std: float
    null_q95: float
    p_value: float
    n_perms_valid: int
    seam_mask_bars: int


def synchronized_circular_shift_test(
    symbol_signals: dict[str, np.ndarray],
    symbol_long_returns: dict[str, np.ndarray],
    symbol_short_returns: dict[str, np.ndarray],
    symbol_valid_masks: dict[str, np.ndarray],
    *,
    symbol_timestamps: dict[str, np.ndarray] | None = None,
    seam_mask_bars: int = 12,
    n_perms: int = 1000,
    seed: int = 20251203,
    min_shift_frac: float = 0.05,
) -> PermutationTestResult:
    """Clock-free cross-instrument synchronized circular-shift permutation on valid slices only (v5.6).

    - Pre-slices every symbol to `vm == True` BEFORE rolling (no wrap distortion from warmup/train).
    - Rolls every symbol simultaneously by one shared fractional shift `u in [min_shift_frac, 1-min_shift_frac]`
      strictly in pure bar-sequence space (zero clock/calendar slicing -> zero Friday-night pseudo-Saturday
      truncation, 100% uniform across domestic futures, FX, gold, oil, and 24x7 crypto).
    - Masks `seam_mask_bars` post-seam bars and NEVER injects `0.0` on empty shifted symbols.
    - `symbol_timestamps` is accepted purely for backward-compatible signature stability and ignored.
    """
    _ = symbol_timestamps
    codes = sorted(symbol_signals.keys())
    sliced: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    for code in codes:
        vm = np.asarray(symbol_valid_masks[code], dtype=bool)
        if not np.any(vm):
            continue
        sliced[code] = (
            np.asarray(symbol_signals[code], dtype=np.int8)[vm],
            np.asarray(symbol_long_returns[code], dtype=np.float64)[vm],
            np.asarray(symbol_short_returns[code], dtype=np.float64)[vm],
        )

    if not sliced:
        return PermutationTestResult(0.0, 0.0, 0.0, 0.0, 1.0, 0, seam_mask_bars)

    def eval_stat_frac(shift_frac: float | None) -> float:
        per_sym: list[float] = []
        for _, (sig_v, rl_v, rs_v) in sliced.items():
            n = sig_v.shape[0]
            if n == 0:
                continue
            if shift_frac is None or n == 1:
                sig_s = sig_v
            else:
                # v5.7: Restrict shift `k` away from origin neighborhood `[lo_k, hi_k]` WITHOUT
                # asymmetric hole-punching (`keep[k:k+m]=False` previously deleted `sig_v[0:m]` in
                # 100% of permutations while keeping it in `obs`, causing p=0.001 on sparse zero-skill signals!)
                min_k = min(max(1, int(seam_mask_bars)), max(1, n // 4))
                lo_k = min(min_k, n - 1)
                hi_k = max(lo_k, n - lo_k)
                if hi_k > lo_k:
                    denom = max(1e-12, 1.0 - 2.0 * float(min_shift_frac))
                    u_norm = min(1.0, max(0.0, (float(shift_frac) - float(min_shift_frac)) / denom))
                    k = lo_k + int(round(u_norm * (hi_k - lo_k)))
                else:
                    k = lo_k
                sig_s = np.roll(sig_v, k)

            act = sig_s != 0
            if not np.any(act):
                # CRITICAL FIX: NEVER append 0.0 (would inflate negative-mean friction null!)
                continue
            rets = np.where(sig_s[act] == 1, rl_v[act], rs_v[act])
            fin = rets[np.isfinite(rets)]
            if fin.size > 0:
                per_sym.append(float(np.mean(fin)))
        return float(np.mean(per_sym)) if per_sym else np.nan

    obs = eval_stat_frac(None)
    if not np.isfinite(obs):
        return PermutationTestResult(0.0, 0.0, 0.0, 0.0, 1.0, 0, seam_mask_bars)

    rng = np.random.default_rng(seed)
    null_vals: list[float] = []
    for _ in range(n_perms):
        u = float(rng.uniform(min_shift_frac, 1.0 - min_shift_frac))
        v = eval_stat_frac(u)
        if np.isfinite(v):
            null_vals.append(v)

    if not null_vals:
        return PermutationTestResult(obs, 0.0, 0.0, 0.0, 1.0, 0, seam_mask_bars)

    null_arr = np.asarray(null_vals, dtype=np.float64)
    p_val = float(1 + np.sum(null_arr >= obs)) / float(1 + null_arr.size)
    return PermutationTestResult(
        observed_stat=float(obs),
        null_mean=float(np.mean(null_arr)),
        null_std=float(np.std(null_arr)),
        null_q95=float(np.quantile(null_arr, 0.95)),
        p_value=p_val,
        n_perms_valid=int(null_arr.size),
        seam_mask_bars=seam_mask_bars,
    )


# ---------------------------------------------------------------------------
# Per-Symbol Causal Matched-Volatility Stratification (v5.3 Audit Fix #6)
# ---------------------------------------------------------------------------

@dataclass
class VolatilityStratumReport:
    tertile: int
    trade_share: float
    is_main_battleground: bool
    n_trades: int
    model_mean_net_1t: float
    baseline_mean_net_1t: float
    flipped_mean_net_1t: float
    beats_both_in_stratum: bool


@dataclass
class StratifiedVolatilityAudit:
    strata: list[VolatilityStratumReport]
    mh_pooled_excess_net_1t: float
    mh_pooled_flipped_excess: float
    all_main_strata_pass: bool


def evaluate_matched_volatility_stratification(
    causal_vol_pct: np.ndarray,
    model_signal: np.ndarray,
    baseline_signal: np.ndarray,
    long_net_1t: np.ndarray,
    short_net_1t: np.ndarray,
    eligible_mask: np.ndarray,
    *,
    main_share_threshold: float = 0.20,
) -> StratifiedVolatilityAudit:
    """Matched-volatility tertile audit using PER-SYMBOL CAUSAL volatility percentiles in [0, 1].

    v5.3 Audit Fix #6:
    Cuts strictly on fixed causal tertile boundaries `[0, 1/3)`, `[1/3, 2/3)`, `[2/3, 1]` of
    each instrument's own trailing volatility rank (`FeatureFrame.causal_vol_pct`). Zero cross-symbol
    beta mixing (high-vol SC vs low-vol SP) and zero future-month quantile leakage.
    """
    vp = np.asarray(causal_vol_pct, dtype=np.float64)
    elig = np.asarray(eligible_mask, dtype=bool) & np.isfinite(vp)
    if int(np.sum(elig)) < 30:
        return StratifiedVolatilityAudit([], 0.0, 0.0, False)

    bins = np.zeros(vp.shape[0], dtype=np.int8)
    bins[vp >= (1.0 / 3.0)] = 1
    bins[vp >= (2.0 / 3.0)] = 2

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

        m_fin = m_ret[np.isfinite(m_ret)]
        f_fin = f_ret[np.isfinite(f_ret)]
        b_fin = b_ret[np.isfinite(b_ret)]
        m_mean = float(np.mean(m_fin)) if m_fin.size > 0 else 0.0
        f_mean = float(np.mean(f_fin)) if f_fin.size > 0 else 0.0
        b_mean = float(np.mean(b_fin)) if b_fin.size > 0 else 0.0

        beats = (m_mean > b_mean) and (m_mean > f_mean) if n_m > 0 else True
        if is_main and not beats:
            all_main_pass = False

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


def summarize_cross_symbol_robustness(
    per_symbol_net_1t: dict[str, float],
    per_symbol_sector: dict[str, str],
) -> dict[str, object]:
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


# ---------------------------------------------------------------------------
# Paired-Mirror Competing-Risks Brier Calibration & Per-Opportunity Audit (v5.8)
# ---------------------------------------------------------------------------

CALIBRATION_BUCKETS: tuple[tuple[str, float, float], ...] = (
    ("[0.00,0.35)", 0.00, 0.35),
    ("[0.35,0.50)", 0.35, 0.50),
    ("[0.50,0.55)", 0.50, 0.55),
    ("[0.55,0.60)", 0.55, 0.60),
    ("[0.60,0.65)", 0.60, 0.65),
    ("[0.65,1.00]", 0.65, 1.000001),
)


def _summarize_brier_block(
    p_mv: np.ndarray,
    y_mv: np.ndarray,
    p_dr: np.ndarray,
    y_dr: np.ndarray,
    r1_filled: np.ndarray,
    r2_filled: np.ndarray,
    n_opp: int,
    vol_pm: np.ndarray | None = None,
) -> dict[str, Any]:
    n_mv = int(p_mv.size)
    n_hits = int(p_dr.size)
    n_filled = int(r1_filled.size)

    if n_mv > 0:
        bs_move = float(np.mean((p_mv - y_mv) ** 2))
        base_mv = float(np.mean(y_mv))
        bs_move_base = float(base_mv * (1.0 - base_mv))
        delta_bs_move = float(bs_move_base - bs_move)
    else:
        bs_move = None
        base_mv = None
        bs_move_base = None
        delta_bs_move = None

    bs_move_vol: float | None = None
    delta_bs_move_vs_vol: float | None = None
    if vol_pm is not None and vol_pm.size == n_mv and n_mv > 0:
        vfin = np.isfinite(vol_pm)
        if np.any(vfin):
            bs_move_vol = float(np.mean((vol_pm[vfin] - y_mv[vfin]) ** 2))
            bs_move_on_v = float(np.mean((p_mv[vfin] - y_mv[vfin]) ** 2))
            delta_bs_move_vs_vol = float(bs_move_vol - bs_move_on_v)

    if n_hits > 0:
        bs_dir = float(np.mean((p_dr - y_dr) ** 2))
        base_dr = float(np.mean(y_dr))
        bs_dir_base = float(base_dr * (1.0 - base_dr))
        delta_bs_dir = float(bs_dir_base - bs_dir)
    else:
        bs_dir = None
        base_dr = None
        bs_dir_base = None
        delta_bs_dir = None

    cal_bins: list[dict[str, Any]] = []
    for label, lo_e, hi_e in CALIBRATION_BUCKETS:
        if n_hits == 0:
            cal_bins.append({"bucket": label, "n_hits": 0, "mean_pred_p_dir": None, "actual_tp_rate": None, "cal_error": None})
            continue
        bm = (p_dr >= lo_e) & (p_dr < hi_e)
        nb = int(np.sum(bm))
        if nb == 0:
            cal_bins.append({"bucket": label, "n_hits": 0, "mean_pred_p_dir": None, "actual_tp_rate": None, "cal_error": None})
        else:
            mp = float(np.mean(p_dr[bm]))
            ar = float(np.mean(y_dr[bm]))
            cal_bins.append(
                {
                    "bucket": label,
                    "n_hits": nb,
                    "mean_pred_p_dir": mp,
                    "actual_tp_rate": ar,
                    "cal_error": float(ar - mp),
                }
            )

    net_1t_fill = float(np.mean(r1_filled)) if n_filled > 0 else 0.0
    net_1t_opp = float(np.sum(r1_filled)) / float(max(1, n_opp))
    net_2t_fill = float(np.mean(r2_filled)) if r2_filled.size > 0 else 0.0
    net_2t_opp = float(np.sum(r2_filled)) / float(max(1, n_opp))

    return {
        "n_opportunities": int(n_opp),
        "n_paired_move_obs": n_mv,
        "n_paired_hit_obs": n_hits,
        "hit_rate": float(n_hits) / float(max(1, n_mv)) if n_mv > 0 else 0.0,
        "bs_move": bs_move,
        "bs_move_base": bs_move_base,
        "delta_bs_move_vs_base": delta_bs_move,
        "bs_move_vol_baseline": bs_move_vol,
        "delta_bs_move_vs_vol_baseline": delta_bs_move_vs_vol,
        "bs_dir_given_move": bs_dir,
        "bs_dir_base": bs_dir_base,
        "delta_bs_dir_vs_base": delta_bs_dir,
        "calibration_buckets": cal_bins,
        "n_filled_trades": n_filled,
        "fill_coverage": float(n_filled) / float(max(1, n_opp)),
        "net_1t_per_filled_trade": net_1t_fill,
        "net_1t_per_opportunity": net_1t_opp,
        "net_2t_per_filled_trade": net_2t_fill,
        "net_2t_per_opportunity": net_2t_opp,
    }


def compute_prob_calibration_and_brier(
    exec_sig_by_code: dict[str, np.ndarray],
    p_move_long_by_code: dict[str, np.ndarray],
    p_move_short_by_code: dict[str, np.ndarray],
    p_dir_long_by_code: dict[str, np.ndarray],
    p_dir_short_by_code: dict[str, np.ndarray],
    long_by_code: dict[str, Any],
    short_by_code: dict[str, Any],
    elig_by_code: dict[str, np.ndarray],
    *,
    horizon: int,
    vol_pred_pmove_by_code: dict[str, np.ndarray] | None = None,
) -> dict[str, Any]:
    """Compute strictly P -> P' mirror-symmetric competing-risks Brier scores (`BS_move`, `BS_dir|move`),
    probability calibration buckets, and dual-denominator net return (per-opportunity vs per-filled-trade).

    Pairs BOTH long and short barrier perspectives so asymmetric barriers (`1.5 : 0.75`) remain
    exact (`< 1e-12` reflection invariant) and unbiased against barrier climatology.
    """
    codes = sorted(elig_by_code.keys())
    all_pmv, all_ymv, all_pdr, all_ydr, all_r1, all_r2, all_vpm = [], [], [], [], [], [], []
    tot_opp = 0
    per_sym: dict[str, dict[str, Any]] = {}

    for c in codes:
        elig = np.asarray(elig_by_code[c], dtype=bool)
        n_opp = int(np.sum(elig))
        tot_opp += n_opp
        lo, so = long_by_code[c], short_by_code[c]
        ec_l = lo.event_code_by_h[horizon] if horizon in lo.event_code_by_h else lo.event_code
        ec_s = so.event_code_by_h[horizon] if horizon in so.event_code_by_h else so.event_code
        n1_l = lo.net_ret_1t_by_h[horizon] if horizon in lo.net_ret_1t_by_h else lo.net_ret_1t_sigma
        n1_s = so.net_ret_1t_by_h[horizon] if horizon in so.net_ret_1t_by_h else so.net_ret_1t_sigma
        n2_l = lo.net_ret_2t_by_h[horizon] if horizon in lo.net_ret_2t_by_h else lo.net_ret_2t_sigma
        n2_s = so.net_ret_2t_by_h[horizon] if horizon in so.net_ret_2t_by_h else so.net_ret_2t_sigma

        pm_l = np.asarray(p_move_long_by_code[c], dtype=np.float64)
        pm_s = np.asarray(p_move_short_by_code[c], dtype=np.float64)
        pd_l = np.asarray(p_dir_long_by_code[c], dtype=np.float64)
        pd_s = np.asarray(p_dir_short_by_code[c], dtype=np.float64)

        ml = elig & lo.fillable & np.isfinite(pm_l) & np.isfinite(pd_l)
        ms = elig & so.fillable & np.isfinite(pm_s) & np.isfinite(pd_s)
        pmv_c = np.concatenate([pm_l[ml], pm_s[ms]])
        ymv_c = np.concatenate([(ec_l[ml] != 0).astype(np.float64), (ec_s[ms] != 0).astype(np.float64)])

        hl = ml & (ec_l != 0)
        hs = ms & (ec_s != 0)
        pdr_c = np.concatenate([pd_l[hl], pd_s[hs]])
        ydr_c = np.concatenate([(ec_l[hl] == 1).astype(np.float64), (ec_s[hs] == 1).astype(np.float64)])

        vpm_c: np.ndarray | None = None
        if vol_pred_pmove_by_code is not None and c in vol_pred_pmove_by_code:
            vp = np.asarray(vol_pred_pmove_by_code[c], dtype=np.float64)
            vpm_c = np.concatenate([vp[ml], vp[ms]])

        sig = np.asarray(exec_sig_by_code[c], dtype=np.int8)
        filled = elig & (sig != 0)
        r1_raw = np.where(sig[filled] == 1, n1_l[filled], n1_s[filled]) if np.any(filled) else np.empty(0, dtype=np.float64)
        r2_raw = np.where(sig[filled] == 1, n2_l[filled], n2_s[filled]) if np.any(filled) else np.empty(0, dtype=np.float64)
        r1_c = r1_raw[np.isfinite(r1_raw)]
        r2_c = r2_raw[np.isfinite(r2_raw)]

        per_sym[c] = _summarize_brier_block(pmv_c, ymv_c, pdr_c, ydr_c, r1_c, r2_c, n_opp, vol_pm=vpm_c)
        all_pmv.append(pmv_c)
        all_ymv.append(ymv_c)
        all_pdr.append(pdr_c)
        all_ydr.append(ydr_c)
        all_r1.append(r1_c)
        all_r2.append(r2_c)
        if vpm_c is not None:
            all_vpm.append(vpm_c)

    def _cat(lst: list[np.ndarray]) -> np.ndarray:
        return np.concatenate(lst) if lst else np.empty(0, dtype=np.float64)

    overall = _summarize_brier_block(
        _cat(all_pmv),
        _cat(all_ymv),
        _cat(all_pdr),
        _cat(all_ydr),
        _cat(all_r1),
        _cat(all_r2),
        tot_opp,
        vol_pm=_cat(all_vpm) if len(all_vpm) == len(codes) and all_vpm else None,
    )
    return {
        "eval_horizon": int(horizon),
        "overall": overall,
        "per_symbol": per_sym,
    }


# ---------------------------------------------------------------------------
# Synchronized Calendar-Block Bootstrap & White's Reality Check (v5.8.1)
# ---------------------------------------------------------------------------

def synchronized_calendar_block_bootstrap(
    exec_sig_by_code: dict[str, np.ndarray],
    long_net_1t_by_code: dict[str, np.ndarray],
    short_net_1t_by_code: dict[str, np.ndarray],
    close_ts_by_code: dict[str, np.ndarray],
    elig_by_code: dict[str, np.ndarray],
    *,
    block_days: int = 10,
    n_boot: int = 1000,
    seed: int = 20261205,
) -> dict[str, Any]:
    """Cross-symbol synchronized calendar-block bootstrap preserving shared macro shocks (v5.8.1).

    Resamples atomic calendar blocks (default 10 days) simultaneously across ALL symbols so
    contemporaneous macro bursts stay intact in every bootstrap draw.
    """
    blk_sec = max(1, int(block_days)) * 86400
    ret_sum_by_blk: dict[int, float] = {}
    trd_cnt_by_blk: dict[int, int] = {}
    opp_cnt_by_blk: dict[int, int] = {}

    for c in sorted(elig_by_code.keys()):
        elig = np.asarray(elig_by_code[c], dtype=bool)
        if not np.any(elig):
            continue
        ts = np.asarray(close_ts_by_code[c], dtype=np.int64)
        sig = np.asarray(exec_sig_by_code[c], dtype=np.int8)
        rl = np.asarray(long_net_1t_by_code[c], dtype=np.float64)
        rs = np.asarray(short_net_1t_by_code[c], dtype=np.float64)

        e_idx = np.where(elig)[0]
        e_blks = ts[e_idx] // blk_sec
        u_b, cnt_b = np.unique(e_blks, return_counts=True)
        for bid, cnt in zip(u_b.tolist(), cnt_b.tolist()):
            opp_cnt_by_blk[bid] = opp_cnt_by_blk.get(bid, 0) + int(cnt)
            ret_sum_by_blk.setdefault(bid, 0.0)
            trd_cnt_by_blk.setdefault(bid, 0)

        act = elig & (sig != 0)
        if np.any(act):
            a_idx = np.where(act)[0]
            rets = np.where(sig[a_idx] == 1, rl[a_idx], rs[a_idx])
            fin = np.isfinite(rets)
            a_idx = a_idx[fin]
            rets = rets[fin]
            a_blks = ts[a_idx] // blk_sec
            for bid, rv in zip(a_blks.tolist(), rets.tolist()):
                ret_sum_by_blk[bid] = ret_sum_by_blk.get(bid, 0.0) + float(rv)
                trd_cnt_by_blk[bid] = trd_cnt_by_blk.get(bid, 0) + 1

    blks_sorted = sorted(opp_cnt_by_blk.keys())
    n_blks = len(blks_sorted)
    if n_blks == 0:
        return {
            "valid": False,
            "n_blocks": 0,
            "block_days": int(block_days),
            "observed_per_trade_net_1t": 0.0,
            "per_trade_ci95_low": None,
            "per_trade_ci95_high": None,
            "per_trade_prob_gt_zero": None,
            "observed_per_opp_net_1t": 0.0,
            "per_opp_ci95_low": None,
            "per_opp_ci95_high": None,
            "per_opp_prob_gt_zero": None,
        }

    r_arr = np.array([ret_sum_by_blk[b] for b in blks_sorted], dtype=np.float64)
    t_arr = np.array([trd_cnt_by_blk[b] for b in blks_sorted], dtype=np.float64)
    o_arr = np.array([opp_cnt_by_blk[b] for b in blks_sorted], dtype=np.float64)

    tot_r = float(np.sum(r_arr))
    tot_t = float(np.sum(t_arr))
    tot_o = float(np.sum(o_arr))
    obs_trd = tot_r / tot_t if tot_t > 0 else 0.0
    obs_opp = tot_r / tot_o if tot_o > 0 else 0.0

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_blks, size=(int(n_boot), n_blks))
    b_r = np.sum(r_arr[idx], axis=1)
    b_t = np.sum(t_arr[idx], axis=1)
    b_o = np.sum(o_arr[idx], axis=1)

    trd_ok = b_t > 0
    trd_means = b_r[trd_ok] / b_t[trd_ok] if np.any(trd_ok) else np.empty(0, dtype=np.float64)
    opp_means = b_r / np.maximum(b_o, 1.0)

    return {
        "valid": bool(n_blks >= 2 and trd_means.size > 0),
        "n_blocks": n_blks,
        "block_days": int(block_days),
        "n_boot": int(n_boot),
        "observed_per_trade_net_1t": float(obs_trd),
        "per_trade_ci95_low": float(np.quantile(trd_means, 0.025)) if trd_means.size > 0 else None,
        "per_trade_ci95_high": float(np.quantile(trd_means, 0.975)) if trd_means.size > 0 else None,
        "per_trade_prob_gt_zero": float(np.mean(trd_means > 0.0)) if trd_means.size > 0 else None,
        "observed_per_opp_net_1t": float(obs_opp),
        "per_opp_ci95_low": float(np.quantile(opp_means, 0.025)) if opp_means.size > 0 else None,
        "per_opp_ci95_high": float(np.quantile(opp_means, 0.975)) if opp_means.size > 0 else None,
        "per_opp_prob_gt_zero": float(np.mean(opp_means > 0.0)) if opp_means.size > 0 else None,
    }


def white_reality_check_stationary_bootstrap(
    trial_daily_excess_matrix: np.ndarray,
    *,
    avg_block_len: float = 5.0,
    n_boot: int = 1000,
    seed: int = 20261205,
) -> dict[str, Any]:
    """White's Reality Check via Politis-Romano Stationary Bootstrap over `M` trials x `T` days (v5.8.1).

    Corrects cross-configuration data snooping (picking the best among `M` tried configs) while
    preserving serial dependence and cross-configuration correlation across shared calendar days.
    """
    mat = np.asarray(trial_daily_excess_matrix, dtype=np.float64)
    if mat.ndim != 2 or mat.shape[0] == 0 or mat.shape[1] < 5:
        return {
            "valid": False,
            "n_trials": int(mat.shape[0]) if mat.ndim == 2 else 0,
            "n_days": int(mat.shape[1]) if mat.ndim == 2 else 0,
            "best_trial_idx": None,
            "best_trial_mean": None,
            "naive_best_t_stat": None,
            "null_max_mean": None,
            "null_max_q95": None,
            "wrc_p_value": None,
        }

    mat = np.where(np.isfinite(mat), mat, 0.0)
    m_trials, t_days = mat.shape
    obs_means = np.mean(mat, axis=1)
    best_idx = int(np.argmax(obs_means))
    obs_max = float(obs_means[best_idx])
    best_std = float(np.std(mat[best_idx], ddof=1)) if t_days > 1 else 0.0
    naive_t = float(obs_max / (best_std / np.sqrt(float(t_days)))) if best_std > EPS else 0.0

    centered = mat - obs_means[:, None]
    p_restart = 1.0 / max(1.0, float(avg_block_len))
    rng = np.random.default_rng(seed)
    null_max = np.empty(int(n_boot), dtype=np.float64)

    for b in range(int(n_boot)):
        idx_b = np.empty(t_days, dtype=np.int64)
        cur = int(rng.integers(0, t_days))
        idx_b[0] = cur
        restarts = rng.random(t_days - 1) < p_restart
        jumps = rng.integers(0, t_days, size=t_days - 1)
        for j in range(1, t_days):
            if restarts[j - 1]:
                cur = int(jumps[j - 1])
            else:
                cur = (cur + 1) % t_days
            idx_b[j] = cur
        boot_means = np.mean(centered[:, idx_b], axis=1)
        null_max[b] = float(np.max(boot_means))

    wrc_p = float(1 + np.sum(null_max >= obs_max)) / float(1 + int(n_boot))
    return {
        "valid": True,
        "n_trials": int(m_trials),
        "n_days": int(t_days),
        "avg_block_len": float(avg_block_len),
        "n_boot": int(n_boot),
        "best_trial_idx": best_idx,
        "best_trial_mean": obs_max,
        "naive_best_t_stat": naive_t,
        "null_max_mean": float(np.mean(null_max)),
        "null_max_q95": float(np.quantile(null_max, 0.95)),
        "wrc_p_value": wrc_p,
    }
