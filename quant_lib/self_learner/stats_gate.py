"""Statistical verification gates (v5.4 — Post-Re-Audit Hardened).

Re-Audit Enhancements Applied (v5.4):
- Shared-Trading-Day Synchronized Circular-Shift Permutation: When `symbol_timestamps` is passed
  (standard across multi-symbol Step A/B runs), builds a unified calendar trading-day grid across
  all instruments (grouping evening sessions >=18:00 with the next trading day) and shifts ALL
  symbols by the EXACT same trading-day offset `d_shift`. Preserves exact same-day cross-symbol
  macro correlation despite 2.3x bar-count differences between day-only (DCE.lh/CFFEX.IM) and
  02:30 night-session (INE.sc) assets, with zero night-slot drop loss and zero `0.0` bias.
  Falls back cleanly to pre-sliced fractional rolling when `symbol_timestamps` is omitted or
  on single-day synthetic tests.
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
    """Cross-instrument synchronized circular-shift permutation on valid evaluation slices only.

    v5.4 Enhancement:
    - When `symbol_timestamps` is supplied and spans `>= 5` unique trading days, aligns all
      symbols onto a shared calendar trading-day grid (`(ts + 6*3600) // 86400`) and applies one
      shared integer day shift `d_shift` simultaneously across all symbols, masking `seam_mask_bars`
      valid bars immediately past the wrap seam. Preserves exact same-day cross-symbol macro shocks
      even when symbols have 2.3x different bar counts per day.
    - When `symbol_timestamps` is None or `< 5` trading days (e.g. short single-day synthetic tests),
      uses pre-sliced `vm == True` fractional rolling.
    - NEVER injects `0.0` when a shifted symbol has zero active trades.
    """
    codes = sorted(symbol_signals.keys())
    sliced: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]] = {}
    for code in codes:
        vm = np.asarray(symbol_valid_masks[code], dtype=bool)
        if not np.any(vm):
            continue
        ts_v = (
            np.asarray(symbol_timestamps[code], dtype=np.int64)[vm]
            if (symbol_timestamps is not None and code in symbol_timestamps)
            else None
        )
        sliced[code] = (
            np.asarray(symbol_signals[code], dtype=np.int8)[vm],
            np.asarray(symbol_long_returns[code], dtype=np.float64)[vm],
            np.asarray(symbol_short_returns[code], dtype=np.float64)[vm],
            ts_v,
        )

    if not sliced:
        return PermutationTestResult(0.0, 0.0, 0.0, 0.0, 1.0, 0, seam_mask_bars)

    # Check if shared trading-day calendar synchronization is applicable
    use_day_grid = all(item[3] is not None for item in sliced.values())
    grid_days: np.ndarray | None = None
    day_blocks: dict[str, list[tuple[np.ndarray, np.ndarray, np.ndarray]]] = {}
    if use_day_grid:
        all_days_list = [np.unique((item[3] + 6 * 3600) // 86400) for item in sliced.values() if item[3] is not None]
        grid_days = np.unique(np.concatenate(all_days_list)) if all_days_list else np.empty(0, dtype=np.int64)
        if grid_days.size < 5:
            use_day_grid = False
        else:
            n_days = int(grid_days.size)
            empty_i8 = np.empty(0, dtype=np.int8)
            empty_f64 = np.empty(0, dtype=np.float64)
            for code, (sig_v, rl_v, rs_v, ts_v) in sliced.items():
                assert ts_v is not None
                d_idx = np.searchsorted(grid_days, (ts_v + 6 * 3600) // 86400)
                blocks: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = [
                    (empty_i8, empty_f64, empty_f64)
                ] * n_days
                # Group contiguous or unique day indices cleanly
                uniq_d = np.unique(d_idx)
                for ud in uniq_d:
                    m_d = d_idx == ud
                    blocks[int(ud)] = (sig_v[m_d], rl_v[m_d], rs_v[m_d])
                day_blocks[code] = blocks

    def eval_stat_day_grid(d_shift: int | None) -> float:
        assert grid_days is not None
        n_days = int(grid_days.size)
        per_sym: list[float] = []
        mask_len = max(0, int(seam_mask_bars))
        for code, blocks in day_blocks.items():
            sym_rets: list[np.ndarray] = []
            seam_rem = mask_len if d_shift is not None else 0
            # Start scanning from wrap seam `d_shift` forward so `seam_mask_bars` drops exact post-seam bars
            start_d = 0 if d_shift is None else int(d_shift)
            for step_d in range(n_days):
                dst_d = (start_d + step_d) % n_days
                src_d = dst_d if d_shift is None else (dst_d - d_shift) % n_days
                sig_s = blocks[src_d][0]
                _, rl_d, rs_d = blocks[dst_d]
                m = min(sig_s.size, rl_d.size)
                if m == 0:
                    continue
                if seam_rem > 0:
                    if m <= seam_rem:
                        seam_rem -= m
                        continue
                    skip = seam_rem
                    seam_rem = 0
                else:
                    skip = 0
                ss = sig_s[skip:m]
                act = ss != 0
                if not np.any(act):
                    continue
                rets = np.where(ss[act] == 1, rl_d[skip:m][act], rs_d[skip:m][act])
                fin = rets[np.isfinite(rets)]
                if fin.size > 0:
                    sym_rets.append(fin)
            if sym_rets:
                per_sym.append(float(np.mean(np.concatenate(sym_rets))))
        return float(np.mean(per_sym)) if per_sym else np.nan

    def eval_stat_frac(shift_frac: float | None) -> float:
        per_sym: list[float] = []
        for code, (sig_v, rl_v, rs_v, _) in sliced.items():
            n = sig_v.shape[0]
            if n == 0:
                continue
            if shift_frac is None:
                sig_s = sig_v
                keep = np.ones(n, dtype=bool)
            else:
                k = int(round(shift_frac * n)) % n
                if k == 0:
                    k = max(1, int(min_shift_frac * n))
                sig_s = np.roll(sig_v, k)
                keep = np.ones(n, dtype=bool)
                mask_len = min(n, max(0, int(seam_mask_bars)))
                if mask_len > 0:
                    end_m = min(n, k + mask_len)
                    keep[k:end_m] = False
                    if k + mask_len > n:
                        keep[: (k + mask_len) - n] = False

            act = keep & (sig_s != 0)
            if not np.any(act):
                # CRITICAL FIX: NEVER append 0.0 (would inflate negative-mean friction null!)
                continue
            rets = np.where(sig_s[act] == 1, rl_v[act], rs_v[act])
            fin = rets[np.isfinite(rets)]
            if fin.size > 0:
                per_sym.append(float(np.mean(fin)))
        return float(np.mean(per_sym)) if per_sym else np.nan

    obs = eval_stat_day_grid(None) if use_day_grid else eval_stat_frac(None)
    if not np.isfinite(obs):
        return PermutationTestResult(0.0, 0.0, 0.0, 0.0, 1.0, 0, seam_mask_bars)

    rng = np.random.default_rng(seed)
    null_vals: list[float] = []
    if use_day_grid:
        assert grid_days is not None
        n_days = int(grid_days.size)
        d_min = max(1, int(round(min_shift_frac * n_days)))
        d_max = max(d_min, n_days - d_min)
        for _ in range(n_perms):
            d_shift = int(rng.integers(d_min, d_max + 1))
            v = eval_stat_day_grid(d_shift)
            if np.isfinite(v):
                null_vals.append(v)
    else:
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

        m_mean = float(np.nanmean(m_ret)) if n_m > 0 else 0.0
        f_mean = float(np.nanmean(f_ret)) if n_m > 0 else 0.0
        b_mean = float(np.nanmean(b_ret)) if n_b > 0 else 0.0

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
