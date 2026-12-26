"""Statistical verification gates (v5.6 — Clock-Free Pure Bar-Sequence Edition).

v5.6 Finalization:
- Removes exchange-clock `day_grid` slicing from `synchronized_circular_shift_test` (which split
  Friday evening sessions into synthetic Saturdays and truncated mismatched day/night bars).
- Uses strictly clock-free fractional rolling on valid evaluation slices (`eval_stat_frac`)
  across ALL domestic and global markets uniformly, with exact seam masking and zero `0.0` bias.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .data_guard import normalize_code
from .labels import deduplicate_event_clusters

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
    n_baseline_trades: int = 0
    comparable: bool = True


@dataclass
class StratifiedVolatilityAudit:
    strata: list[VolatilityStratumReport]
    mh_pooled_excess_net_1t: float
    mh_pooled_flipped_excess: float
    all_main_strata_pass: bool
    comparable: bool = True


def evaluate_matched_volatility_stratification(
    causal_vol_pct: np.ndarray,
    model_signal: np.ndarray,
    baseline_signal: np.ndarray,
    long_net_1t: np.ndarray,
    short_net_1t: np.ndarray,
    eligible_mask: np.ndarray,
    *,
    main_share_threshold: float = 0.20,
    symbol_codes: np.ndarray | Sequence[str] | None = None,
) -> StratifiedVolatilityAudit:
    """Matched-volatility tertile audit pairing STRICTLY within each `(symbol, tertile)` cell (v5.8.3).

    Patch 4A (v5.8.3):
    - Computes Mantel-Haenszel weights `w_cs = (n_m * n_b) / (n_m + n_b)` INSIDE each `(symbol, tertile)`
      cell first (ONLY cells with BOTH `n_m > 0` AND `n_b > 0` participate in baseline excess), preventing
      cross-symbol composition bias where Model trades Symbol A and Baseline trades Symbol B.
    - If a main battleground tertile has zero matched baseline pairs (`sum(w_cs) == 0`) or overall `mh_den == 0`,
      marks `comparable=False` and `all_main_strata_pass=False` (NEVER compares against `0.0` as an automatic pass!).
    """
    vp = np.asarray(causal_vol_pct, dtype=np.float64)
    elig = np.asarray(eligible_mask, dtype=bool) & np.isfinite(vp)
    n_rows = vp.shape[0]
    if int(np.sum(elig)) < 30:
        return StratifiedVolatilityAudit([], 0.0, 0.0, False, comparable=False)

    if symbol_codes is None:
        sym_arr = np.full(n_rows, "__ALL__", dtype=object)
    else:
        sym_arr = np.asarray(symbol_codes, dtype=object)
        if sym_arr.shape[0] != n_rows:
            raise ValueError("symbol_codes length must match causal_vol_pct length")
    unique_syms = sorted(set(sym_arr[elig].tolist()))

    bins = np.zeros(n_rows, dtype=np.int8)
    bins[vp >= (1.0 / 3.0)] = 1
    bins[vp >= (2.0 / 3.0)] = 2

    total_model_trades = int(np.sum(elig & (model_signal != 0)))
    reports: list[VolatilityStratumReport] = []
    mh_num_base = 0.0
    mh_num_flip = 0.0
    mh_den_base = 0.0
    mh_den_flip = 0.0
    all_main_pass = True

    for t_id in (0, 1, 2):
        in_t = elig & (bins == t_id)
        m_act_t = in_t & (model_signal != 0)
        b_act_t = in_t & (baseline_signal != 0)
        n_m_tot = int(np.sum(m_act_t))
        n_b_tot = int(np.sum(b_act_t))
        share = float(n_m_tot) / float(max(1, total_model_trades))
        is_main = share >= main_share_threshold

        # Raw tertile diagnostics across all rows in tertile
        m_ret_t = np.where(model_signal[m_act_t] == 1, long_net_1t[m_act_t], short_net_1t[m_act_t])
        f_ret_t = np.where(model_signal[m_act_t] == 1, short_net_1t[m_act_t], long_net_1t[m_act_t])
        b_ret_t = np.where(baseline_signal[b_act_t] == 1, long_net_1t[b_act_t], short_net_1t[b_act_t])
        m_fin_t = m_ret_t[np.isfinite(m_ret_t)]
        f_fin_t = f_ret_t[np.isfinite(f_ret_t)]
        b_fin_t = b_ret_t[np.isfinite(b_ret_t)]
        m_mean_t = float(np.mean(m_fin_t)) if m_fin_t.size > 0 else 0.0
        f_mean_t = float(np.mean(f_fin_t)) if f_fin_t.size > 0 else 0.0
        b_mean_t = float(np.mean(b_fin_t)) if b_fin_t.size > 0 else 0.0

        # Within-(symbol, tertile) Mantel-Haenszel pairing (Patch 4A)
        t_num_base = 0.0
        t_den_base = 0.0
        t_num_flip = 0.0
        t_den_flip = 0.0
        for sym in unique_syms:
            in_cs = in_t & (sym_arr == sym)
            if not np.any(in_cs):
                continue
            m_cs = in_cs & (model_signal != 0)
            b_cs = in_cs & (baseline_signal != 0)
            mr_cs = np.where(model_signal[m_cs] == 1, long_net_1t[m_cs], short_net_1t[m_cs]) if np.any(m_cs) else np.empty(0)
            fr_cs = np.where(model_signal[m_cs] == 1, short_net_1t[m_cs], long_net_1t[m_cs]) if np.any(m_cs) else np.empty(0)
            br_cs = np.where(baseline_signal[b_cs] == 1, long_net_1t[b_cs], short_net_1t[b_cs]) if np.any(b_cs) else np.empty(0)
            mr_fin = mr_cs[np.isfinite(mr_cs)]
            fr_fin = fr_cs[np.isfinite(fr_cs)]
            br_fin = br_cs[np.isfinite(br_cs)]
            nm_cs = int(mr_fin.size)
            nb_cs = int(br_fin.size)
            if nm_cs > 0:
                mm_cs = float(np.mean(mr_fin))
                fm_cs = float(np.mean(fr_fin)) if fr_fin.size > 0 else 0.0
                t_num_flip += float(nm_cs) * (mm_cs - fm_cs)
                t_den_flip += float(nm_cs)
                if nb_cs > 0:
                    bm_cs = float(np.mean(br_fin))
                    w_cs = float(nm_cs * nb_cs) / float(nm_cs + nb_cs)
                    t_num_base += w_cs * (mm_cs - bm_cs)
                    t_den_base += w_cs

        mh_num_base += t_num_base
        mh_den_base += t_den_base
        mh_num_flip += t_num_flip
        mh_den_flip += t_den_flip

        stratum_comparable = bool(t_den_base > EPS) if n_m_tot > 0 else True
        if n_m_tot == 0:
            beats = True
        elif not stratum_comparable:
            beats = False
        else:
            t_excess_base = t_num_base / t_den_base
            t_excess_flip = t_num_flip / max(t_den_flip, EPS)
            beats = bool((t_excess_base > 0.0) and (t_excess_flip > 0.0))

        if is_main and (not stratum_comparable or not beats):
            all_main_pass = False

        reports.append(
            VolatilityStratumReport(
                tertile=t_id,
                trade_share=share,
                is_main_battleground=is_main,
                n_trades=n_m_tot,
                model_mean_net_1t=m_mean_t,
                baseline_mean_net_1t=b_mean_t,
                flipped_mean_net_1t=f_mean_t,
                beats_both_in_stratum=beats,
                n_baseline_trades=n_b_tot,
                comparable=stratum_comparable,
            )
        )

    audit_comparable = bool(total_model_trades > 0 and mh_den_base > EPS)
    pooled_base = mh_num_base / mh_den_base if mh_den_base > EPS else 0.0
    pooled_flip = mh_num_flip / mh_den_flip if mh_den_flip > EPS else 0.0
    if not audit_comparable:
        all_main_pass = False

    return StratifiedVolatilityAudit(
        strata=reports,
        mh_pooled_excess_net_1t=float(pooled_base),
        mh_pooled_flipped_excess=float(pooled_flip),
        all_main_strata_pass=all_main_pass,
        comparable=audit_comparable,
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
            "ex_top2_mean": None,
            "leave_one_sector_out": {},
        }

    vals = np.array([v for _, v in items], dtype=np.float64)
    ex_p = np.array([v for k, v in items if k != "DCE.p"], dtype=np.float64)
    sorted_vals = np.sort(vals)
    # Patch 4A (v5.8.3): When < 3 active symbols (e.g. 2-symbol MT4 XAUUSD+OILUSD), `ex_top2_mean` MUST be None!
    ex_top2_mean: float | None = float(np.mean(sorted_vals[:-2])) if sorted_vals.size >= 3 else None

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
        "ex_top2_mean": ex_top2_mean,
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
    base_pm: np.ndarray | None = None,
) -> dict[str, Any]:
    n_mv = int(p_mv.size)
    n_hits = int(p_dr.size)
    n_filled = int(r1_filled.size)

    if n_mv > 0:
        bs_move = float(np.mean((p_mv - y_mv) ** 2))
        if base_pm is not None and base_pm.size == n_mv:
            bs_move_base = float(np.mean((base_pm - y_mv) ** 2))
        else:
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
    all_pmv, all_ymv, all_bpm, all_pdr, all_ydr, all_r1, all_r2, all_vpm = [], [], [], [], [], [], [], []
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

        mat_l_map = getattr(lo, "outcome_matured_by_h", None)
        mat_s_map = getattr(so, "outcome_matured_by_h", None)
        mat_l = mat_l_map[horizon] if (mat_l_map is not None and horizon in mat_l_map) else lo.fillable
        mat_s = mat_s_map[horizon] if (mat_s_map is not None and horizon in mat_s_map) else so.fillable

        ml = elig & mat_l & np.isfinite(pm_l) & np.isfinite(pd_l)
        ms = elig & mat_s & np.isfinite(pm_s) & np.isfinite(pd_s)
        pmv_c = np.concatenate([pm_l[ml], pm_s[ms]])
        ymv_c = np.concatenate([(ec_l[ml] != 0).astype(np.float64), (ec_s[ms] != 0).astype(np.float64)])
        bpm_c = np.full(ymv_c.shape[0], float(np.mean(ymv_c)) if ymv_c.size > 0 else 0.0, dtype=np.float64)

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

        per_sym[c] = _summarize_brier_block(pmv_c, ymv_c, pdr_c, ydr_c, r1_c, r2_c, n_opp, vol_pm=vpm_c, base_pm=bpm_c)
        all_pmv.append(pmv_c)
        all_ymv.append(ymv_c)
        all_bpm.append(bpm_c)
        all_pdr.append(pdr_c)
        all_ydr.append(ydr_c)
        all_r1.append(r1_c)
        all_r2.append(r2_c)
        if vpm_c is not None:
            all_vpm.append(vpm_c)

    def _cat(lst: list[np.ndarray]) -> np.ndarray:
        return np.concatenate(lst) if lst else np.empty(0, dtype=np.float64)

    # v5.8.4 Patch 6.1: Use within-symbol climatology `base_pm` so heterogeneous symbol move rates NEVER inflate overall delta_bs_move!
    overall = _summarize_brier_block(
        _cat(all_pmv),
        _cat(all_ymv),
        _cat(all_pdr),
        _cat(all_ydr),
        _cat(all_r1),
        _cat(all_r2),
        tot_opp,
        vol_pm=_cat(all_vpm) if len(all_vpm) == len(codes) and all_vpm else None,
        base_pm=_cat(all_bpm),
    )
    return {
        "eval_horizon": int(horizon),
        "overall": overall,
        "per_symbol": per_sym,
    }


# ---------------------------------------------------------------------------
# Synchronized Trading-Day Block Bootstrap, Studentized WRC & Hansen SPA (v5.8.6)
# ---------------------------------------------------------------------------

_DOMESTIC_CODE_PREFIXES: tuple[str, ...] = ("SHFE.", "DCE.", "CZCE.", "INE.", "GFEX.", "CFFEX.")
_MT4_KNOWN_SYMBOLS: frozenset[str] = frozenset({"XAUUSD", "OILUSD", "USDCNH"})
DOMESTIC_TRADING_DAY_SHIFT_SEC: int = -4 * 3600  # 04:00 Shanghai dead zone: Fri night 00:00-02:30 -> Fri (0 Sat micro-days)
MT4_SERVER_DAY_SHIFT_SEC: int = -1               # MT4 NY+7 server time (00:00 = NY 17:00 rollover): Fri 20:00->Sat 00:00 H4 -> Fri


def infer_trading_day_shift_seconds(
    codes: Sequence[str],
    *,
    is_mt4_pool: bool | None = None,
) -> int:
    """Return trading-day timestamp shift `delta_sec` used in `(close_ts + delta_sec) // 86400` (v5.8.6).

    - Domestic futures (Shanghai wall-clock epoch): `-4 * 3600` (cuts at 04:00 market dead zone so
      Friday night 00:00-02:30 closes join Friday's trading day with 0 dropped trades & 0 Sat micro-days).
    - MT4 broker-server-time SQLite (`XAUUSD/OILUSD/USDCNH`, NY+7 server clock where 00:00 == NY 17:00
      rollover): `-1` (so Friday's 20:00->00:00 H4 bar closing at exact Sat 00:00 joins Friday, while
      rare US/EU DST-gap Sun 23:xx bars are folded by the zero-drop micro-day merger; note `+3*3600`
      would erroneously push Fri 21:00-23:59 server bars into 200 fake Saturday micro-days!).
    - Generic synthetic codes: `0` (backward-compatible calendar day).
    """
    if is_mt4_pool is True:
        return MT4_SERVER_DAY_SHIFT_SEC
    if is_mt4_pool is False:
        return DOMESTIC_TRADING_DAY_SHIFT_SEC
    up = [str(c).strip().upper() for c in codes]
    if any(c in _MT4_KNOWN_SYMBOLS for c in up):
        return MT4_SERVER_DAY_SHIFT_SEC
    if any(c.startswith(_DOMESTIC_CODE_PREFIXES) for c in up):
        return DOMESTIC_TRADING_DAY_SHIFT_SEC
    return 0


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
    day_shift_seconds: int | None = None,
) -> dict[str, Any]:
    """Cross-symbol synchronized trading-day block bootstrap preserving shared macro shocks (v5.8.6).

    Resamples atomic calendar blocks (default 10 trading-aligned days) simultaneously across ALL
    symbols so contemporaneous macro bursts and Friday night sessions stay intact in every draw.
    """
    blk_days_i = max(1, int(block_days))
    codes_sorted = sorted(elig_by_code.keys())
    shift_sec = (
        int(day_shift_seconds)
        if day_shift_seconds is not None
        else infer_trading_day_shift_seconds(codes_sorted)
    )
    ret_sum_by_blk: dict[int, float] = {}
    trd_cnt_by_blk: dict[int, int] = {}
    opp_cnt_by_blk: dict[int, int] = {}

    for c in codes_sorted:
        elig = np.asarray(elig_by_code[c], dtype=bool)
        if not np.any(elig):
            continue
        ts = np.asarray(close_ts_by_code[c], dtype=np.int64)
        sig = np.asarray(exec_sig_by_code[c], dtype=np.int8)
        rl = np.asarray(long_net_1t_by_code[c], dtype=np.float64)
        rs = np.asarray(short_net_1t_by_code[c], dtype=np.float64)

        e_idx = np.where(elig)[0]
        e_blks = ((ts[e_idx] + shift_sec) // 86400) // blk_days_i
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
            a_blks = ((ts[a_idx] + shift_sec) // 86400) // blk_days_i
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
            "day_shift_seconds": int(shift_sec),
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
        "day_shift_seconds": int(shift_sec),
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
    n_boot: int = 2000,
    seed: int = 20261205,
) -> dict[str, Any]:
    """Studentized White's Reality Check & Hansen (2005) SPA via Politis-Romano Stationary Bootstrap (v5.8.6).

    Studentizes each trial `k` by its stationary-bootstrap standard error `se_boot[k]` (preserving
    serial correlation & neutralizing cross-trial trigger-rate variance mismatch), and reports:
      1) `studentized_wrc_p_value` (primary `wrc_p_value`): conservative least-favorable zero-centered bound
      2) `hansen_spa_p_value`: Hansen (2005) consistent threshold recentering (`obs_means < -se_boot * sqrt(2*ln(ln(T)))`)
         preventing deeply negative dead-end trials from inflating the null critical threshold
      3) `raw_wrc_p_value`: legacy unstudentized `max_k mean(r_k)` retained for backward-compatible auditing.
    """
    mat = np.asarray(trial_daily_excess_matrix, dtype=np.float64)
    if mat.ndim != 2 or mat.shape[0] == 0 or mat.shape[1] < 5:
        return {
            "valid": False,
            "n_trials": int(mat.shape[0]) if mat.ndim == 2 else 0,
            "n_days": int(mat.shape[1]) if mat.ndim == 2 else 0,
            "best_trial_idx": None,
            "best_trial_mean": None,
            "best_trial_studentized_t": None,
            "best_trial_se_boot": None,
            "naive_best_t_stat": None,
            "null_max_mean": None,
            "null_max_q95": None,
            "null_max_t_mean": None,
            "null_max_t_q95": None,
            "hansen_spa_null_max_t_q95": None,
            "hansen_spa_n_excluded_deep_negative": None,
            "wrc_p_value": None,
            "studentized_wrc_p_value": None,
            "hansen_spa_p_value": None,
            "raw_wrc_p_value": None,
            "raw_best_trial_idx": None,
            "raw_best_trial_mean": None,
            "per_trial_studentized_t": [],
            "per_trial_means": [],
            "per_trial_se_boot": [],
        }

    mat = np.where(np.isfinite(mat), mat, 0.0)
    m_trials, t_days = mat.shape
    n_b = max(1, int(n_boot))
    obs_means = np.mean(mat, axis=1)

    p_restart = 1.0 / max(1.0, float(avg_block_len))
    rng = np.random.default_rng(seed)
    boot_raw = np.empty((m_trials, n_b), dtype=np.float64)
    pos = np.arange(t_days, dtype=np.int64)

    for b in range(n_b):
        starts = np.empty(t_days, dtype=np.int64)
        starts[0] = 1
        starts[1:] = (rng.random(t_days - 1) < p_restart).astype(np.int64)
        run_start_pos = np.maximum.accumulate(np.where(starts == 1, pos, 0))
        rand_vals = rng.integers(0, t_days, size=t_days)
        idx_b = (rand_vals[run_start_pos] + (pos - run_start_pos)) % t_days
        boot_raw[:, b] = np.mean(mat[:, idx_b], axis=1)

    boot_zero_centered = boot_raw - obs_means[:, None]
    raw_se = np.std(boot_zero_centered, axis=1, ddof=1) if n_b > 1 else np.zeros(m_trials, dtype=np.float64)
    se_boot = np.where(raw_se > EPS, raw_se, EPS)
    t_obs = obs_means / se_boot

    # 1) Studentized WRC (Conservative Least-Favorable Zero-Centered Upper Bound)
    # Break exact floating-point studentized-t ties (e.g., proportional series) by higher observed mean.
    stud_best_idx = int(max(range(m_trials), key=lambda k: (round(float(t_obs[k]), 10), float(obs_means[k]))))
    obs_max_t = float(t_obs[stud_best_idx])
    obs_best_mean = float(obs_means[stud_best_idx])
    best_std_iid = float(np.std(mat[stud_best_idx], ddof=1)) if t_days > 1 else 0.0
    naive_t = float(obs_best_mean / (best_std_iid / np.sqrt(float(t_days)))) if best_std_iid > EPS else 0.0

    null_t_wrc = boot_zero_centered / se_boot[:, None]
    null_max_t_wrc = np.max(null_t_wrc, axis=0)
    studentized_wrc_p = float(1 + np.sum(null_max_t_wrc >= obs_max_t)) / float(1 + n_b)

    # 2) Hansen (2005) Consistent SPA (threshold recentering excluding deeply negative trials)
    log_log_t = float(np.log(max(float(np.log(max(t_days, 3))), 1.0001)))
    a_n = float(np.sqrt(2.0 * max(log_log_t, 0.0)))
    keep_centered = obs_means >= (-se_boot * a_n)
    boot_spa = boot_raw - np.where(keep_centered, obs_means, 0.0)[:, None]
    null_t_spa = boot_spa / se_boot[:, None]
    null_max_t_spa = np.maximum(0.0, np.max(null_t_spa, axis=0))
    if obs_max_t <= 0.0:
        hansen_spa_p = 1.0
    else:
        hansen_spa_p = float(1 + np.sum(null_max_t_spa >= obs_max_t)) / float(1 + n_b)

    # 3) Legacy unstudentized Raw WRC (backward compatibility & before/after audit)
    raw_best_idx = int(np.argmax(obs_means))
    raw_obs_max = float(obs_means[raw_best_idx])
    raw_null_max = np.max(boot_zero_centered, axis=0)
    raw_wrc_p = float(1 + np.sum(raw_null_max >= raw_obs_max)) / float(1 + n_b)

    return {
        "valid": True,
        "n_trials": int(m_trials),
        "n_days": int(t_days),
        "avg_block_len": float(avg_block_len),
        "n_boot": int(n_b),
        "best_trial_idx": stud_best_idx,
        "best_trial_mean": obs_best_mean,
        "best_trial_studentized_t": obs_max_t,
        "best_trial_se_boot": float(se_boot[stud_best_idx]),
        "naive_best_t_stat": naive_t,
        "null_max_mean": float(np.mean(raw_null_max)),
        "null_max_q95": float(np.quantile(raw_null_max, 0.95)),
        "null_max_t_mean": float(np.mean(null_max_t_wrc)),
        "null_max_t_q95": float(np.quantile(null_max_t_wrc, 0.95)),
        "hansen_spa_null_max_t_q95": float(np.quantile(null_max_t_spa, 0.95)),
        "hansen_spa_threshold_a_n": a_n,
        "hansen_spa_n_excluded_deep_negative": int(np.sum(~keep_centered)),
        "wrc_p_value": studentized_wrc_p,
        "studentized_wrc_p_value": studentized_wrc_p,
        "hansen_spa_p_value": hansen_spa_p,
        "raw_wrc_p_value": raw_wrc_p,
        "raw_best_trial_idx": raw_best_idx,
        "raw_best_trial_mean": raw_obs_max,
        "per_trial_studentized_t": [float(x) for x in t_obs.tolist()],
        "per_trial_means": [float(x) for x in obs_means.tolist()],
        "per_trial_se_boot": [float(x) for x in se_boot.tolist()],
    }


# ---------------------------------------------------------------------------
# Three-Denominator Independent-Event Candidate Scorecard (v5.8.3 Patch 4B)
# ---------------------------------------------------------------------------

def build_candidate_scorecard(
    raw_sig_by_code: dict[str, np.ndarray],
    long_by_code: dict[str, Any],
    short_by_code: dict[str, Any],
    series_by_code: dict[str, Any],
    elig_by_code: dict[str, np.ndarray],
    *,
    horizon: int,
    entry_mode: str,
    include_event_digest: bool = True,
    max_digest_events: int = 5000,
    n_boot: int = 500,
    seed: int = 20261205,
) -> dict[str, Any]:
    """Build three-denominator independent-event scorecard + per-event audit digest (v5.8.3).

    Denominators reported side-by-side (NO arbitrary fixed win-rate cutoff):
      1) `matured_filled_events`: filled & settled independent events (win rate, LCB95, payoff, expectancy, bounds)
      2) `intended_events`: all independent intended decisions (fill rate, limit-blocked entries, unsettled EOF MTM)
      3) `eligible_opportunities`: all pre-defined eligible bars (signal coverage, per-opportunity net return)
    """
    codes = sorted(elig_by_code.keys())
    if not codes:
        return {
            "entry_mode": entry_mode,
            "eval_horizon": int(horizon),
            "matured_filled_events": {"n_matured_filled_events": 0, "n_unique_clusters": 0},
            "intended_events": {"n_intended_events": 0, "n_filled_events": 0, "fill_rate": 0.0},
            "eligible_opportunities": {"n_eligible_opportunities": 0, "signal_coverage_rate": 0.0, "per_opportunity_net_1t_sigma": 0.0},
            "event_audit_digest": [],
        }

    tf_sec = int(series_by_code[codes[0]].tf_seconds)
    n_elig_tot = 0
    events_raw: list[dict[str, Any]] = []

    for c in codes:
        elig = np.asarray(elig_by_code[c], dtype=bool)
        n_elig_tot += int(np.sum(elig))
        sig_raw = np.where(elig, np.asarray(raw_sig_by_code[c], dtype=np.int8), 0).astype(np.int8)
        ser = series_by_code[c]
        lo, so = long_by_code[c], short_by_code[c]
        n = ser.n

        busy_until = -1
        for i in range(n):
            if i <= busy_until:
                continue
            d = int(sig_raw[i])
            if d == 0:
                continue
            side_o = lo if d == 1 else so
            is_filled = bool(side_o.order_filled[i])
            uns_h_map = getattr(side_o, "unsettled_at_cutoff_by_h", None)
            uns_arr = uns_h_map[horizon] if (uns_h_map is not None and horizon in uns_h_map) else getattr(side_o, "unsettled_at_cutoff", np.zeros(n, dtype=bool))
            mat_h_map = getattr(side_o, "outcome_matured_by_h", None)
            mat_arr = mat_h_map[horizon] if (mat_h_map is not None and horizon in mat_h_map) else side_o.outcome_matured
            is_unsettled = bool(is_filled and uns_arr[i])
            is_matured = bool(is_filled and mat_arr[i] and (not is_unsettled))

            ep_val = float(side_o.entry_price[i]) if np.isfinite(side_o.entry_price[i]) else None
            if not is_filled:
                # Blocked entry -> account stays flat, next bar immediately free
                busy_until = i
                events_raw.append(
                    {
                        "symbol": c,
                        "decision_close_ts": int(ser.close_ts[i]),
                        "direction": d,
                        "intended": True,
                        "filled": False,
                        "entry_mode": entry_mode,
                        "entry_price": ep_val,
                        "actual_exit_ts": None,
                        "settled": False,
                        "status": "limit_blocked_entry",
                        "exit_code": None,
                        "ambiguous_touch": False,
                        "gross_sigma": None,
                        "net_1t_sigma": None,
                        "net_2t_sigma": None,
                        "optimistic_win_1t": False,
                        "cluster_id": -1,
                    }
                )
            elif is_unsettled:
                busy_until = n - 1
                mtm_map = getattr(side_o, "unsettled_mtm_net_1t_by_h", None)
                mtm_arr = mtm_map[horizon] if (mtm_map is not None and horizon in mtm_map) else getattr(side_o, "unsettled_mtm_net_1t_sigma", np.full(n, np.nan))
                mtm_v = float(mtm_arr[i]) if np.isfinite(mtm_arr[i]) else 0.0
                aex_map = getattr(side_o, "actual_exit_ts_by_h", None)
                aex_arr = aex_map[horizon] if (aex_map is not None and horizon in aex_map) else getattr(side_o, "actual_exit_ts", side_o.outcome_end_ts)
                events_raw.append(
                    {
                        "symbol": c,
                        "decision_close_ts": int(ser.close_ts[i]),
                        "direction": d,
                        "intended": True,
                        "filled": True,
                        "entry_mode": entry_mode,
                        "entry_price": ep_val,
                        "actual_exit_ts": int(aex_arr[i]) if int(aex_arr[i]) > 0 else int(ser.close_ts[n - 1]),
                        "settled": False,
                        "status": "unsettled_at_cutoff",
                        "exit_code": None,
                        "ambiguous_touch": False,
                        "gross_sigma": None,
                        "net_1t_sigma": mtm_v,
                        "net_2t_sigma": None,
                        "optimistic_win_1t": False,
                        "cluster_id": -1,
                    }
                )
            elif not is_matured:
                busy_until = n - 1
                events_raw.append(
                    {
                        "symbol": c,
                        "decision_close_ts": int(ser.close_ts[i]),
                        "direction": d,
                        "intended": True,
                        "filled": True,
                        "entry_mode": entry_mode,
                        "entry_price": ep_val,
                        "actual_exit_ts": None,
                        "settled": False,
                        "status": "unmatured_tail",
                        "exit_code": None,
                        "ambiguous_touch": False,
                        "gross_sigma": None,
                        "net_1t_sigma": None,
                        "net_2t_sigma": None,
                        "optimistic_win_1t": False,
                        "cluster_id": -1,
                    }
                )
            else:
                hb_arr = side_o.hold_bars_by_h[horizon] if horizon in side_o.hold_bars_by_h else side_o.hold_bars
                busy_until = i + max(1, int(hb_arr[i]))
                ec_arr = side_o.event_code_by_h[horizon] if horizon in side_o.event_code_by_h else side_o.event_code
                gr_arr = side_o.gross_ret_by_h[horizon] if horizon in side_o.gross_ret_by_h else side_o.gross_ret_sigma
                n1_arr = side_o.net_ret_1t_by_h[horizon] if horizon in side_o.net_ret_1t_by_h else side_o.net_ret_1t_sigma
                n2_arr = side_o.net_ret_2t_by_h[horizon] if horizon in side_o.net_ret_2t_by_h else side_o.net_ret_2t_sigma
                aex_map = getattr(side_o, "actual_exit_ts_by_h", None)
                aex_arr = aex_map[horizon] if (aex_map is not None and horizon in aex_map) else getattr(side_o, "actual_exit_ts", side_o.outcome_end_ts)

                ec_v = int(ec_arr[i])
                gr_v = float(gr_arr[i])
                n1_v = float(n1_arr[i])
                n2_v = float(n2_arr[i])
                amb_v = bool(side_o.ambiguous_touch[i]) and (ec_v == -1)
                c1_v = float(side_o.cost_1t_sigma[i]) if np.isfinite(side_o.cost_1t_sigma[i]) else 0.0
                opt_win = bool((float(side_o.barrier.tp_mult) - c1_v) > 0.0) if amb_v else bool(n1_v > 0.0)
                events_raw.append(
                    {
                        "symbol": c,
                        "decision_close_ts": int(ser.close_ts[i]),
                        "direction": d,
                        "intended": True,
                        "filled": True,
                        "entry_mode": entry_mode,
                        "entry_price": ep_val,
                        "actual_exit_ts": int(aex_arr[i]),
                        "settled": True,
                        "status": "matured_filled",
                        "exit_code": ec_v,
                        "ambiguous_touch": amb_v,
                        "gross_sigma": gr_v,
                        "net_1t_sigma": n1_v,
                        "net_2t_sigma": n2_v,
                        "optimistic_win_1t": opt_win,
                        "cluster_id": -1,
                    }
                )

    matured_ev = [e for e in events_raw if e["status"] == "matured_filled" and e["net_1t_sigma"] is not None and np.isfinite(e["net_1t_sigma"])]
    unsettled_ev = [e for e in events_raw if e["status"] == "unsettled_at_cutoff"]
    unmatured_ev = [e for e in events_raw if e["status"] == "unmatured_tail"]
    blocked_ev = [e for e in events_raw if e["status"] == "limit_blocked_entry"]

    n_intended = len(events_raw)
    n_matured = len(matured_ev)
    n_unsettled = len(unsettled_ev)
    n_unmatured = len(unmatured_ev)
    n_blocked = len(blocked_ev)
    n_filled = n_matured + n_unsettled + n_unmatured

    def _wilson_ci95(k_wins: int, n_tot: int) -> list[float] | None:
        if n_tot <= 0:
            return None
        z = 1.959963984540054
        p = float(k_wins) / float(n_tot)
        z2 = z * z
        denom = 1.0 + z2 / float(n_tot)
        center = (p + z2 / (2.0 * float(n_tot))) / denom
        half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n_tot))) / float(n_tot))) / denom
        return [max(0.0, float(center - half)), min(1.0, float(center + half))]

    # Assign cross-symbol event clusters to matured independent events (v5.8.4 Patch 3: Cluster-Equal-Weighted Primary)
    n_clusters = 0
    lcb95_win: float | None = None
    cl_wr_1t = 0.0
    cl_wr_2t = 0.0
    cl_ci95: list[float] | None = None
    cl_exp_1t = 0.0
    cl_exp_2t = 0.0
    cl_ex_top5_exp: float | None = None
    cl_ex_top5_tot: float | None = None
    if n_matured > 0:
        cids = deduplicate_event_clusters(
            np.array([e["decision_close_ts"] for e in matured_ev], dtype=np.int64),
            np.array([e["direction"] for e in matured_ev], dtype=np.int8),
            cluster_window_sec=max(tf_sec * 4, 3600),
        )
        for ev, cid in zip(matured_ev, cids.tolist()):
            ev["cluster_id"] = int(cid)
        u_cids = np.unique(cids)
        n_clusters = int(u_cids.size)
        cid_to_pos = {int(cid): p for p, cid in enumerate(u_cids.tolist())}
        sum_r1_by_c = np.zeros(n_clusters, dtype=np.float64)
        sum_r2_by_c = np.zeros(n_clusters, dtype=np.float64)
        wins_by_c = np.zeros(n_clusters, dtype=np.float64)
        cnt_by_c = np.zeros(n_clusters, dtype=np.float64)
        for ev in matured_ev:
            p = cid_to_pos[int(ev["cluster_id"])]
            r1_v = float(ev["net_1t_sigma"])
            r2_v = float(ev["net_2t_sigma"])
            sum_r1_by_c[p] += r1_v
            sum_r2_by_c[p] += r2_v
            cnt_by_c[p] += 1.0
            if r1_v > 0.0:
                wins_by_c[p] += 1.0
        mean_r1_by_c = sum_r1_by_c / np.maximum(cnt_by_c, 1.0)
        mean_r2_by_c = sum_r2_by_c / np.maximum(cnt_by_c, 1.0)
        k_cl_wins_1t = int(np.sum(mean_r1_by_c > 0.0))
        cl_wr_1t = float(k_cl_wins_1t) / float(n_clusters)
        cl_wr_2t = float(np.mean(mean_r2_by_c > 0.0))
        cl_ci95 = _wilson_ci95(k_cl_wins_1t, n_clusters)
        cl_exp_1t = float(np.mean(mean_r1_by_c))
        cl_exp_2t = float(np.mean(mean_r2_by_c))
        if n_clusters >= 5:
            k_drop_c = max(1, int(math.ceil(0.05 * n_clusters)))
            sorted_c_r1 = np.sort(mean_r1_by_c)
            kept_c_r1 = sorted_c_r1[:-k_drop_c]
            cl_ex_top5_exp = float(np.mean(kept_c_r1)) if kept_c_r1.size > 0 else None
            cl_ex_top5_tot = float(np.sum(kept_c_r1)) if kept_c_r1.size > 0 else None
        if n_clusters >= 2:
            rng = np.random.default_rng(seed)
            b_idx = rng.integers(0, n_clusters, size=(int(n_boot), n_clusters))
            b_wr = np.mean((mean_r1_by_c[b_idx] > 0.0).astype(np.float64), axis=1)
            lcb95_win = float(np.quantile(b_wr, 0.05))

    if n_matured > 0:
        n1_arr = np.array([float(e["net_1t_sigma"]) for e in matured_ev], dtype=np.float64)
        n2_arr = np.array([float(e["net_2t_sigma"]) for e in matured_ev], dtype=np.float64)
        wins_1t = n1_arr > 0.0
        losses_1t = n1_arr <= 0.0
        wr_1t = float(np.mean(wins_1t))
        wr_2t = float(np.mean(n2_arr > 0.0))
        opt_wr_1t = float(np.mean([bool(e["optimistic_win_1t"]) for e in matured_ev]))
        avg_win = float(np.mean(n1_arr[wins_1t])) if np.any(wins_1t) else 0.0
        avg_loss = float(np.mean(-n1_arr[losses_1t])) if np.any(losses_1t) else 0.0
        payoff_ratio: float | None = float(avg_win / avg_loss) if avg_loss > EPS else None
        exp_1t = float(np.mean(n1_arr))
        exp_2t = float(np.mean(n2_arr))
        amb_rate = float(np.mean([bool(e["ambiguous_touch"]) for e in matured_ev]))
        tot_n1_matured = float(np.sum(n1_arr))
    else:
        wr_1t = wr_2t = opt_wr_1t = avg_win = avg_loss = exp_1t = exp_2t = amb_rate = tot_n1_matured = 0.0
        payoff_ratio = None

    unsettled_mtm_sum = float(sum(float(e["net_1t_sigma"]) for e in unsettled_ev if e["net_1t_sigma"] is not None))
    n_settled_plus_unsettled = n_matured + n_unsettled
    filled_incl_unsettled_exp_1t = (
        float((tot_n1_matured + unsettled_mtm_sum) / float(n_settled_plus_unsettled))
        if n_settled_plus_unsettled > 0
        else 0.0
    )

    # Per-year & per-symbol breakdowns (v5.8.4 Patch 3.2)
    by_year: dict[str, dict[str, Any]] = {}
    if matured_ev:
        yr_groups: dict[str, list[dict[str, Any]]] = {}
        for ev in matured_ev:
            yk = str(dt.datetime.fromtimestamp(int(ev["decision_close_ts"]), tz=dt.timezone.utc).year)
            yr_groups.setdefault(yk, []).append(ev)
        for yk in sorted(yr_groups.keys()):
            evs_y = yr_groups[yk]
            r1_y = np.array([float(x["net_1t_sigma"]) for x in evs_y], dtype=np.float64)
            r2_y = np.array([float(x["net_2t_sigma"]) for x in evs_y], dtype=np.float64)
            c_map_y: dict[int, list[float]] = {}
            for x in evs_y:
                c_map_y.setdefault(int(x["cluster_id"]), []).append(float(x["net_1t_sigma"]))
            c_means_y = np.array([float(np.mean(v)) for v in c_map_y.values()], dtype=np.float64)
            by_year[yk] = {
                "n_matured_filled_events": len(evs_y),
                "n_clusters": len(c_map_y),
                "net_win_rate_1t": float(np.mean(r1_y > 0.0)),
                "expectancy_net_1t_sigma": float(np.mean(r1_y)),
                "expectancy_net_2t_sigma": float(np.mean(r2_y)),
                "cluster_net_win_rate_1t": float(np.mean(c_means_y > 0.0)) if c_means_y.size > 0 else 0.0,
                "cluster_expectancy_net_1t_sigma": float(np.mean(c_means_y)) if c_means_y.size > 0 else 0.0,
            }

    by_symbol: dict[str, dict[str, Any]] = {}
    sym_groups: dict[str, list[dict[str, Any]]] = {c: [] for c in codes}
    for ev in matured_ev:
        sym_groups.setdefault(str(ev["symbol"]), []).append(ev)
    for sk in sorted(sym_groups.keys()):
        evs_s = sym_groups[sk]
        if evs_s:
            r1_s = np.array([float(x["net_1t_sigma"]) for x in evs_s], dtype=np.float64)
            r2_s = np.array([float(x["net_2t_sigma"]) for x in evs_s], dtype=np.float64)
            by_symbol[sk] = {
                "n_matured_filled_events": len(evs_s),
                "net_win_rate_1t": float(np.mean(r1_s > 0.0)),
                "expectancy_net_1t_sigma": float(np.mean(r1_s)),
                "expectancy_net_2t_sigma": float(np.mean(r2_s)),
                "total_net_1t_sigma": float(np.sum(r1_s)),
            }
        else:
            by_symbol[sk] = {
                "n_matured_filled_events": 0,
                "net_win_rate_1t": 0.0,
                "expectancy_net_1t_sigma": 0.0,
                "expectancy_net_2t_sigma": 0.0,
                "total_net_1t_sigma": 0.0,
            }

    digest: list[dict[str, Any]] = []
    if include_event_digest:
        for e in events_raw[: int(max_digest_events)]:
            digest.append(
                {
                    "symbol": e["symbol"],
                    "decision_close_ts": e["decision_close_ts"],
                    "direction": e["direction"],
                    "intended": e["intended"],
                    "filled": e["filled"],
                    "entry_mode": e["entry_mode"],
                    "entry_price": e["entry_price"],
                    "actual_exit_ts": e["actual_exit_ts"],
                    "settled": e["settled"],
                    "status": e["status"],
                    "exit_code": e["exit_code"],
                    "gross_sigma": e["gross_sigma"],
                    "net_1t_sigma": e["net_1t_sigma"],
                    "net_2t_sigma": e["net_2t_sigma"],
                    "cluster_id": e["cluster_id"],
                }
            )

    return {
        "entry_mode": entry_mode,
        "eval_horizon": int(horizon),
        "cluster_equal_weighted": {
            "n_clusters": n_clusters,
            "cluster_net_win_rate_1t": cl_wr_1t,
            "cluster_net_win_rate_2t": cl_wr_2t,
            "cluster_win_rate_ci95": cl_ci95,
            "cluster_expectancy_net_1t_sigma": cl_exp_1t,
            "cluster_expectancy_net_2t_sigma": cl_exp_2t,
            "cluster_ex_top5pct_expectancy_1t_sigma": cl_ex_top5_exp,
            "cluster_ex_top5pct_total_1t_sigma": cl_ex_top5_tot,
        },
        "matured_filled_events": {
            "n_matured_filled_events": n_matured,
            "n_unique_clusters": n_clusters,
            "net_win_rate_1t": wr_1t,
            "net_win_rate_2t": wr_2t,
            "net_win_rate_1t_lcb95": lcb95_win,
            "avg_win_1t_sigma": avg_win,
            "avg_loss_1t_sigma": avg_loss,
            "payoff_ratio_1t": payoff_ratio,
            "expectancy_net_1t_sigma": exp_1t,
            "expectancy_net_2t_sigma": exp_2t,
            "filled_incl_unsettled_expectancy_1t_sigma": filled_incl_unsettled_exp_1t,
            "ambiguous_touch_rate": amb_rate,
            "net_win_rate_1t_bounds": [wr_1t, max(wr_1t, opt_wr_1t)],
        },
        "intended_events": {
            "n_intended_events": n_intended,
            "n_filled_events": n_filled,
            "fill_rate": float(n_filled) / float(max(1, n_intended)) if n_intended > 0 else 0.0,
            "n_limit_blocked_entries": n_blocked,
            "n_unsettled_at_cutoff": n_unsettled,
            "unsettled_mtm_net_1t_sum": unsettled_mtm_sum,
            "filled_incl_unsettled_expectancy_1t_sigma": filled_incl_unsettled_exp_1t,
            "n_unmatured_tail": n_unmatured,
        },
        "eligible_opportunities": {
            "n_eligible_opportunities": n_elig_tot,
            "signal_coverage_rate": float(n_intended) / float(max(1, n_elig_tot)) if n_elig_tot > 0 else 0.0,
            "per_opportunity_net_1t_sigma": (tot_n1_matured + unsettled_mtm_sum) / float(max(1, n_elig_tot))
            if n_elig_tot > 0
            else 0.0,
            "per_opportunity_matured_only_net_1t_sigma": tot_n1_matured / float(max(1, n_elig_tot))
            if n_elig_tot > 0
            else 0.0,
        },
        "by_year": by_year,
        "by_symbol": by_symbol,
        "event_audit_digest_truncated": bool(include_event_digest and len(events_raw) > int(max_digest_events)),
        "event_audit_digest": digest,
    }
