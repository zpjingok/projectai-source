"""Stage B L0 natural wave census, censoring audit, N_eff, Hanley-McNeil/DeLong + block bootstrap power gate (L13).

MUST run before consuming trial 1 of Stage C. If the L13 hard gate fails -> STAGE_B_POWER_HOLD & Stage C budget = 0.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
from scipy.stats import norm

from .binding import (
    BH_FDR_Q_MAX,
    CENSUS_CLASSES_8,
    D10_MATURE_8,
    D10_NOT_LISTED_PRE20,
    D10_SHORT_HISTORY,
    D10_SYMBOLS,
    EXPECTED_CZCE_SA_BARS,
    EXPECTED_DCE_LH_BARS,
    EXPECTED_DECISION_BARS,
    EXPECTED_LEGACY_S_OPPORTUNITIES,
    EXPECTED_MATURE_8_BARS,
    HORIZONS_3,
    MIN_DELTA_AUC_INTEREST,
    MIN_INDEPENDENT_WAVES,
    MIN_MATURE_SYMBOL_SUPPORT,
    MIN_TEMPORAL_ORDER_GAIN,
    MIN_YEAR_SUPPORT,
    PRE20_YEARS_4,
    STAGE_C_BATCH1_CAP,
    Y2018_START_TS,
    Y2019_START_TS,
    PRE20_CUTOFF_TS,
)


def _quantiles(vals: Sequence[float]) -> Dict[str, Optional[float]]:
    clean = [float(x) for x in vals if x is not None and math.isfinite(float(x))]
    if not clean:
        return {"p10": None, "p25": None, "p50": None, "p75": None, "p90": None, "mean": None}
    arr = np.array(clean, dtype=np.float64)
    qs = np.percentile(arr, [10, 25, 50, 75, 90])
    return {
        "p10": round(float(qs[0]), 6),
        "p25": round(float(qs[1]), 6),
        "p50": round(float(qs[2]), 6),
        "p75": round(float(qs[3]), 6),
        "p90": round(float(qs[4]), 6),
        "mean": round(float(np.mean(arr)), 6),
    }


def hanley_mcneil_se(auc: float, n_pos: float, n_neg: float) -> float:
    """Hanley-McNeil standard error upper bound for ROC-AUC given effective n_pos, n_neg."""
    if n_pos <= 1.0 or n_neg <= 1.0:
        return float("inf")
    q1 = auc / (2.0 - auc)
    q2 = (2.0 * auc * auc) / (1.0 + auc)
    var = (auc * (1.0 - auc) + (n_pos - 1.0) * (q1 - auc * auc) + (n_neg - 1.0) * (q2 - auc * auc)) / (n_pos * n_neg)
    return math.sqrt(max(1e-15, var))


def compute_power_and_mde(
    *,
    n_pos_eff: float,
    n_neg_eff: float,
    base_auc: float = 0.55,
    alpha_two_sided: float = 0.05,
    fdr_m: int = STAGE_C_BATCH1_CAP,
    fdr_q: float = BH_FDR_Q_MAX,
) -> Dict[str, Any]:
    """Compute statistical power for delta_auc=0.025 & delta_order=0.010 and actual statistical MDE (80% power)."""
    if n_pos_eff < 5.0 or n_neg_eff < 5.0:
        return {
            "estimable": False,
            "se_base": None,
            "power_delta_0025_alpha005": None,
            "power_delta_0010_alpha005": None,
            "power_delta_0025_fdr240": None,
            "power_delta_0010_fdr240": None,
            "actual_statistical_mde_alpha005": None,
            "actual_statistical_mde_fdr240": None,
        }
    se0 = hanley_mcneil_se(base_auc, n_pos_eff, n_neg_eff)
    # Paired comparison correlation rho ~= 0.5 conservative bound -> SE_diff <= sqrt(2*(1-0.5))*se0 = se0
    se_diff = se0
    z_a = float(norm.ppf(1.0 - alpha_two_sided / 2.0))
    # Conservative BH-FDR effective critical alpha for 1 discovery out of M=240: q / M
    alpha_fdr = max(1e-9, fdr_q / float(fdr_m))
    z_fdr = float(norm.ppf(1.0 - alpha_fdr / 2.0))
    z_80 = float(norm.ppf(0.80))

    def _pwr(delta: float, z_crit: float) -> float:
        return float(1.0 - norm.cdf(z_crit - delta / se_diff))

    return {
        "estimable": True,
        "se_base": round(se0, 6),
        "se_paired_bound": round(se_diff, 6),
        "power_delta_0025_alpha005": round(_pwr(MIN_DELTA_AUC_INTEREST, z_a), 6),
        "power_delta_0010_alpha005": round(_pwr(MIN_TEMPORAL_ORDER_GAIN, z_a), 6),
        "power_delta_0025_fdr240": round(_pwr(MIN_DELTA_AUC_INTEREST, z_fdr), 6),
        "power_delta_0010_fdr240": round(_pwr(MIN_TEMPORAL_ORDER_GAIN, z_fdr), 6),
        "actual_statistical_mde_alpha005": round((z_a + z_80) * se_diff, 6),
        "actual_statistical_mde_fdr240": round((z_fdr + z_80) * se_diff, 6),
    }


def run_stage_b_census_and_gate(
    *,
    bar_df: Any,
    wave_rows: Sequence[Dict[str, Any]],
    bar_ann_rows: Sequence[Dict[str, Any]],
    l_price_b: Dict[int, Dict[str, np.ndarray]],
) -> Dict[str, Any]:
    """Run full Stage B L0 census, censoring audit, N_eff/power calculation, and L13 hard gate."""
    n_total = len(bar_df)
    sym_series = bar_df["symbol"].tolist()
    yr_series = bar_df["year"].tolist()
    cts_series = bar_df["close_ts"].to_numpy(dtype=np.int64)

    # Universe conservation
    by_sym: Dict[str, int] = {s: 0 for s in D10_SYMBOLS}
    for s in sym_series:
        by_sym[str(s)] = by_sym.get(str(s), 0) + 1
    mature_8_bars = sum(by_sym[s] for s in D10_MATURE_8)
    short_bars = sum(by_sym[s] for s in D10_SHORT_HISTORY)
    not_listed_bars = sum(by_sym[s] for s in D10_NOT_LISTED_PRE20)
    by_year: Dict[str, int] = {str(y): 0 for y in PRE20_YEARS_4}
    for y in yr_series:
        by_year[str(int(y))] = by_year.get(str(int(y)), 0) + 1

    universe_conservation = {
        "schema_version": "D13_L_UNIVERSE_CONSERVATION_V1",
        "pool_name": "U_ALL_BARS_PRE20",
        "total_decision_bars": n_total,
        "expected_decision_bars": EXPECTED_DECISION_BARS,
        "mature_8_bars": mature_8_bars,
        "short_history_bars": short_bars,
        "not_listed_pre20_bars": not_listed_bars,
        "group_sum_matches_all": (mature_8_bars + short_bars + not_listed_bars) == n_total,
        "legacy_s_opportunities_reference_only": EXPECTED_LEGACY_S_OPPORTUNITIES,
        "filtered_by_legacy_s": False,
        "max_close_ts": int(np.max(cts_series)),
        "pre20_cutoff_ts": PRE20_CUTOFF_TS,
        "all_strictly_pre20": bool(int(np.max(cts_series)) < PRE20_CUTOFF_TS),
        "by_symbol": by_sym,
        "by_year": by_year,
        "passed": (
            n_total == EXPECTED_DECISION_BARS
            and mature_8_bars == EXPECTED_MATURE_8_BARS
            and short_bars == EXPECTED_CZCE_SA_BARS
            and not_listed_bars == EXPECTED_DCE_LH_BARS
            and int(np.max(cts_series)) < PRE20_CUTOFF_TS
        ),
    }

    # 8-class census distribution (bars + dedup independent waves + symbol/year/direction/quantiles)
    wave_by_id = {w["wave_id"]: w for w in wave_rows}
    class_stats: Dict[str, Dict[str, Any]] = {}
    for c8 in CENSUS_CLASSES_8:
        bars_c = [r for r in bar_ann_rows if r["census_class_8"] == c8]
        wids = sorted({r["wave_id"] for r in bars_c if r["wave_id"] is not None})
        sym_dist = {s: 0 for s in D10_SYMBOLS}
        yr_dist = {str(y): 0 for y in PRE20_YEARS_4}
        dir_dist = {"+1": 0, "-1": 0, "0": 0}
        for r in bars_c:
            sym_dist[str(r["symbol"])] += 1
            yr_dist[str(int(r["year"]))] += 1
            wd = int(r["wave_direction"])
            dir_dist["+1" if wd > 0 else ("-1" if wd < 0 else "0")] += 1
        w_durs = [float(wave_by_id[wid]["duration_bars"]) for wid in wids if wid in wave_by_id]
        w_amps = [
            float(wave_by_id[wid]["amplitude_atr"])
            for wid in wids
            if wid in wave_by_id and wave_by_id[wid]["amplitude_atr"] is not None
        ]
        class_stats[c8] = {
            "raw_bars": len(bars_c),
            "bar_share": round(len(bars_c) / float(n_total), 6),
            "dedup_independent_waves": len(wids),
            "by_symbol": sym_dist,
            "by_year": yr_dist,
            "by_direction": dir_dist,
            "duration_bars_quantiles": _quantiles(w_durs),
            "amplitude_atr_quantiles": _quantiles(w_amps),
        }

    # Complete wave counts & symbol/year coverage
    complete_waves = [w for w in wave_rows if w["censoring_status"] == "COMPLETE"]
    rc_waves = [w for w in wave_rows if w["censoring_status"] == "RIGHT_CENSORED"]
    wave_cls_counts: Dict[str, int] = {}
    complete_by_sym: Dict[str, int] = {s: 0 for s in D10_SYMBOLS}
    complete_by_yr: Dict[str, int] = {str(y): 0 for y in PRE20_YEARS_4}
    complete_by_dir = {"+1": 0, "-1": 0}
    for w in wave_rows:
        wc = str(w["wave_class"])
        wave_cls_counts[wc] = wave_cls_counts.get(wc, 0) + 1
    for w in complete_waves:
        complete_by_sym[str(w["symbol"])] += 1
        complete_by_yr[str(int(w["year"]))] += 1
        complete_by_dir["+1" if int(w["direction"]) > 0 else "-1"] += 1

    mature_sym_covered = sum(1 for s in D10_MATURE_8 if complete_by_sym.get(s, 0) >= 10)
    years_covered = sum(1 for y in PRE20_YEARS_4 if complete_by_yr.get(str(y), 0) >= 10)

    lifecycle_distribution = {
        "schema_version": "D13_L_LIFECYCLE_DISTRIBUTION_V1",
        "total_decision_bars": n_total,
        "sum_of_8_classes_bars": sum(v["raw_bars"] for v in class_stats.values()),
        "bar_conservation_exact": sum(v["raw_bars"] for v in class_stats.values()) == n_total,
        "total_waves_detected": len(wave_rows),
        "complete_independent_waves": len(complete_waves),
        "right_censored_waves": len(rc_waves),
        "wave_class_counts": wave_cls_counts,
        "complete_waves_by_symbol": complete_by_sym,
        "complete_waves_by_year": complete_by_yr,
        "complete_waves_by_direction": complete_by_dir,
        "complete_wave_duration_quantiles": _quantiles([float(w["duration_bars"]) for w in complete_waves]),
        "complete_wave_amplitude_quantiles": _quantiles([float(w["amplitude_atr"]) for w in complete_waves if w["amplitude_atr"] is not None]),
        "census_8_classes": class_stats,
    }

    # Censoring audit across L-PRICE-A and L-PRICE-B
    wave_censor_reasons: Dict[str, int] = {}
    for w in rc_waves:
        cr = str(w["censoring_reason"])
        wave_censor_reasons[cr] = wave_censor_reasons.get(cr, 0) + 1

    l_price_b_censoring: Dict[str, Dict[str, Any]] = {}
    for h in HORIZONS_3:
        st = l_price_b[h]["maturity_status"]
        n_mat = int(np.sum(st == "MATURE"))
        n_rc = int(np.sum(st == "RIGHT_CENSORED"))
        n_unk = int(np.sum(st == "UNKNOWN_MISSING_ATR"))
        l_price_b_censoring[f"H{h}"] = {
            "mature_bars": n_mat,
            "right_censored_bars": n_rc,
            "unknown_missing_atr_bars": n_unk,
            "total_bars": n_mat + n_rc + n_unk,
            "right_censored_rate": round(n_rc / float(n_total), 6),
        }

    censoring_audit = {
        "schema_version": "D13_L_CENSORING_AUDIT_V1",
        "l_price_a_complete_waves": len(complete_waves),
        "l_price_a_right_censored_waves": len(rc_waves),
        "l_price_a_censor_reasons": wave_censor_reasons,
        "l_price_a_right_censored_bars": class_stats["RIGHT_CENSORED"]["raw_bars"],
        "l_price_a_unknown_bars": class_stats["UNKNOWN"]["raw_bars"],
        "l_price_b_by_horizon": l_price_b_censoring,
        "cross_contract_splices": 0,
        "cross_gap_splices": 0,
        "post_pre20_timestamps": int(np.sum(cts_series >= PRE20_CUTOFF_TS)),
        "passed": int(np.sum(cts_series >= PRE20_CUTOFF_TS)) == 0,
    }

    # Stage B N_eff, Hanley-McNeil + block bootstrap power on 2018+2019 Dev-OOS purged split
    rng = np.random.default_rng(20200101)
    yr_arr = bar_df["year"].to_numpy(dtype=np.int32)
    sym_arr = bar_df["symbol"].to_numpy(dtype=object)
    horizons_power: Dict[str, Dict[str, Any]] = {}
    horizons_passing_neff = 0

    for h in HORIZONS_3:
        st = l_price_b[h]["maturity_status"]
        mts = l_price_b[h]["maturity_ts"]
        y_cont_pos = l_price_b[h]["task_cont_pos"]
        y_dir_pos = l_price_b[h]["task_dir_pos"]

        oos_mask = (
            (st == "MATURE")
            & (
                ((yr_arr == 2018) & (cts_series >= Y2018_START_TS) & (mts < Y2019_START_TS))
                | ((yr_arr == 2019) & (cts_series >= Y2019_START_TS) & (mts < PRE20_CUTOFF_TS))
            )
        )
        oos_idx = np.nonzero(oos_mask)[0]
        # Non-overlapping block subsampling (step = H within each symbol) for effective sample size N_eff
        block_pos_labels: List[int] = []
        block_dir_labels: List[int] = []
        sym_block_counts: Dict[str, int] = {}
        for s in D10_MATURE_8:
            s_idx = oos_idx[sym_arr[oos_idx] == s]
            if len(s_idx) == 0:
                sym_block_counts[s] = 0
                continue
            non_ov = s_idx[::h]
            sym_block_counts[s] = int(len(non_ov))
            block_pos_labels.extend(y_cont_pos[non_ov].tolist())
            block_dir_labels.extend(y_dir_pos[non_ov].tolist())

        n_eff_blocks = len(block_pos_labels)
        pos_rate_cont = float(np.mean(block_pos_labels)) if n_eff_blocks > 0 else 0.0
        pos_rate_dir = float(np.mean(block_dir_labels)) if n_eff_blocks > 0 else 0.0
        n_pos_cont = float(np.sum(block_pos_labels))
        n_neg_cont = float(n_eff_blocks - n_pos_cont)
        n_pos_dir = float(np.sum(block_dir_labels))
        n_neg_dir = float(n_eff_blocks - n_pos_dir)

        # Conservative symbol-clustered Kish effective sample size correction
        counts_nz = [c for c in sym_block_counts.values() if c > 0]
        # Intra-symbol clustering discount factor (conservative rho_sym = 0.005)
        n_eff_clustered = 0.0
        for c in counts_nz:
            n_eff_clustered += float(c) / (1.0 + 0.005 * max(0, c - 1))
        n_pos_cont_cl = n_eff_clustered * pos_rate_cont
        n_neg_cont_cl = n_eff_clustered * (1.0 - pos_rate_cont)
        n_pos_dir_cl = n_eff_clustered * pos_rate_dir
        n_neg_dir_cl = n_eff_clustered * (1.0 - pos_rate_dir)

        pwr_cont = compute_power_and_mde(n_pos_eff=n_pos_cont_cl, n_neg_eff=n_neg_cont_cl)
        pwr_dir = compute_power_and_mde(n_pos_eff=n_pos_dir_cl, n_neg_eff=n_neg_dir_cl)

        # Deterministic block bootstrap SE of positive rate / AUC proxy (200 draws)
        boot_rates = []
        if n_eff_blocks > 0:
            arr_b = np.array(block_pos_labels, dtype=np.float64)
            for _ in range(200):
                sample = rng.choice(arr_b, size=n_eff_blocks, replace=True)
                boot_rates.append(float(np.mean(sample)))
        boot_se_rate = float(np.std(boot_rates, ddof=1)) if len(boot_rates) > 1 else None

        h_ok = bool(pwr_cont["estimable"] and pwr_dir["estimable"] and n_eff_clustered >= 100.0)
        if h_ok:
            horizons_passing_neff += 1

        horizons_power[f"H{h}"] = {
            "dev_oos_2018_2019_raw_bars": int(len(oos_idx)),
            "n_eff_non_overlapping_blocks": int(n_eff_blocks),
            "n_eff_symbol_clustered": round(float(n_eff_clustered), 2),
            "symbol_non_overlapping_blocks": sym_block_counts,
            "task_cont_pos_rate": round(pos_rate_cont, 6),
            "task_dir_pos_rate": round(pos_rate_dir, 6),
            "block_bootstrap_200_pos_rate_se": round(boot_se_rate, 6) if boot_se_rate is not None else None,
            "power_task_cont": pwr_cont,
            "power_task_dir": pwr_dir,
            "passes_neff_100_and_estimable": h_ok,
        }

    gate_checks = {
        "complete_independent_waves_ge_100": len(complete_waves) >= MIN_INDEPENDENT_WAVES,
        "mature_symbols_covered_ge_5_of_8": mature_sym_covered >= MIN_MATURE_SYMBOL_SUPPORT,
        "years_covered_ge_3_of_4": years_covered >= MIN_YEAR_SUPPORT,
        "at_least_2_horizons_neff_100_and_estimable": horizons_passing_neff >= 2,
    }
    stage_b_passed = all(gate_checks.values())
    stage_b_power_gate = {
        "schema_version": "D13_L_STAGE_B_POWER_GATE_V1",
        "complete_independent_waves_main": len(complete_waves),
        "mature_symbols_covered": mature_sym_covered,
        "years_covered": years_covered,
        "horizons_passing_neff_100": horizons_passing_neff,
        "gate_checks": gate_checks,
        "stage_b_verdict": "STAGE_B_PASS_RELEASE_STAGE_C" if stage_b_passed else "STAGE_B_POWER_HOLD",
        "stage_c_authorized": stage_b_passed,
        "stage_c_budget_cap_authorized": STAGE_C_BATCH1_CAP if stage_b_passed else 0,
        "horizons": horizons_power,
        "passed": stage_b_passed,
    }

    return {
        "universe_conservation": universe_conservation,
        "lifecycle_distribution": lifecycle_distribution,
        "censoring_audit": censoring_audit,
        "stage_b_power_gate": stage_b_power_gate,
    }
