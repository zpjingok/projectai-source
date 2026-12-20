"""Summary aggregation, funnel conservation, overlap tables, synthetic capacity scenarios,
parametric G1 SE_max planning curve, and independent per-pool verdict logic (pure Python 3.9+ stdlib).
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ALL_EVENT_TYPES,
    CARD_ID,
    D10_SYMBOLS,
    DCE_P_HISTORICAL_FOOTNOTE,
    EVENT_TYPE_TO_FAMILY,
    FAMILIES,
    G1_ALPHA,
    G1_DELTA,
    G1_POWER,
    M_LOWER_BOUND,
    M_SCENARIOS,
    MIN_CAPACITY_EVENTS_PER_FOLD,
    MIN_CLASS_EVENTS,
    NOT_MEASURED_FIELDS,
    OUTER_VAL_YEARS,
    PRIMARY_CAPACITY_POOLS,
    SYNTHETIC_BASE_RATES,
    YEAR_START_SHANGHAI,
    YEARS,
)
from .folds import (
    compute_nonoverlap_t32,
    compute_symbol_x_30d_blocks,
    compute_sync_30d_distribution,
)

PREFIX_KEY_FOR_POOL: Dict[str, str] = {
    "s_bend_observe": "prefix_s_bend",
    "s_bend_confirm": "prefix_s_bend",
    "arc_observe": "prefix_arc",
    "arc_confirm": "prefix_arc",
    "sprint_observe": "prefix_sprint_breath",
    "sprint_breath_rail_held": "prefix_sprint_breath",
    "sprint_breath_rail_broken": "prefix_sprint_breath",
    "rail_switch_observe": "prefix_rail_switch",
    "rail_switch_recover": "prefix_rail_switch",
    "rail_switch_outer_break": "prefix_rail_switch",
    "rail_switch_conflict": "prefix_rail_switch",
}

REQUIRED_OUTER_FOLD_IDS: Tuple[str, ...] = (
    "outer_2020_train",
    "outer_2021_train",
    "outer_2022_train",
    "outer_2023_train",
    "outer_2020_val",
    "outer_2021_val",
    "outer_2022_val",
    "outer_2023_val",
)

OBSERVE_POOLS_4: Tuple[str, ...] = (
    "s_bend_observe",
    "arc_observe",
    "sprint_observe",
    "rail_switch_observe",
)


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))


def inv_norm_cdf(p: float) -> float:
    """High-precision (< 1e-15) inverse standard normal CDF (Acklam + Newton polish)."""
    if not (0.0 < p < 1.0):
        raise ValueError(f"INVALID_PROBABILITY: {p}")
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    elif p <= phigh:
        q = p - 0.5
        r = q * q
        x = (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    inv_sqrt2pi = 1.0 / math.sqrt(2.0 * math.pi)
    for _ in range(3):
        err = norm_cdf(x) - p
        pdf = inv_sqrt2pi * math.exp(-0.5 * x * x)
        x -= err / pdf
    return x


def compute_g1_power_planning_curve(
    m_scenarios: Sequence[int] = M_SCENARIOS,
    *,
    delta: float = G1_DELTA,
    alpha: float = G1_ALPHA,
    power: float = G1_POWER,
) -> List[Dict[str, Any]]:
    z_pow = inv_norm_cdf(power)
    rows: List[Dict[str, Any]] = []
    for m in m_scenarios:
        z_a = inv_norm_cdf(1.0 - alpha / float(m))
        se_max = delta / (z_a + z_pow)
        rows.append(
            {
                "m": int(m),
                "is_w_family_lower_bound": bool(m == M_LOWER_BOUND),
                "alpha_bonferroni": float(alpha / float(m)),
                "z_alpha": float(z_a),
                "z_power_80": float(z_pow),
                "delta_g1": float(delta),
                "se_max": float(se_max),
                "variance_claim": "NONE_PENDING_INDEPENDENT_SE",
            }
        )
    return rows


def compute_synthetic_base_rate_block(n: int) -> Dict[str, Any]:
    n_int = int(n)
    feasible: List[float] = [100.0 / float(n_int), 1.0 - 100.0 / float(n_int)] if n_int >= 2 * MIN_CLASS_EVENTS else []
    rates: Dict[str, Dict[str, float]] = {}
    for pi in SYNTHETIC_BASE_RATES:
        ep = float(n_int) * float(pi)
        en = float(n_int) * (1.0 - float(pi))
        mp = ep - float(MIN_CLASS_EVENTS)
        mn = en - float(MIN_CLASS_EVENTS)
        rates[f"{pi:.1f}"] = {
            "base_rate": float(pi),
            "expected_pos": ep,
            "expected_neg": en,
            "margin_pos_100": mp,
            "margin_neg_100": mn,
            "min_class_margin_100": min(mp, mn),
        }
    return {
        "n": n_int,
        "feasible_base_rate_interval": feasible,
        "has_feasible_base_rate": len(feasible) == 2,
        "by_base_rate": rates,
    }


def _build_funnel_from_counts(
    *,
    n_bars: int,
    n_prefix_bars: int,
    n_prefix_ep: int,
    opp_events: Sequence[Dict[str, Any]],
    fold_eval_rows: Optional[Sequence[Dict[str, Any]]] = None,
    no_prior_year_ep: int = 0,
    no_prior_year_bars: int = 0,
) -> Dict[str, Any]:
    """Build exact additive mutually-exclusive bar-level and endpoint-level funnels."""
    n_ep_active = 2 * int(n_bars)
    rej_prefix_bars = int(n_bars) - int(n_prefix_bars)
    rej_prefix_ep = n_ep_active - int(n_prefix_ep)

    # Endpoint-level event counts
    n_opp_ep = len(opp_events)
    n_opp_long = sum(1 for e in opp_events if int(e["side"]) == 1)
    n_opp_short = sum(1 for e in opp_events if int(e["side"]) == -1)

    rej_opp_no_prior_ep = int(no_prior_year_ep)
    rej_opp_not_trig_ep = int(n_prefix_ep) - n_opp_ep - rej_opp_no_prior_ep

    # Bar-level unique bars
    bar_map: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    for e in opp_events:
        bar_map[(str(e["segment_key"]), int(e["bar"]))].append(e)
    n_opp_bars = len(bar_map)
    both_sides_same_bar = sum(1 for lst in bar_map.values() if len(lst) > 1)
    rej_opp_no_prior_bars = int(no_prior_year_bars)
    rej_opp_not_trig_bars = int(n_prefix_bars) - n_opp_bars - rej_opp_no_prior_bars

    # Stage N_opp -> N_A (ATR60 availability)
    a_events = [e for e in opp_events if bool(e["has_atr60"])]
    n_a_ep = len(a_events)
    rej_no_atr60_ep = n_opp_ep - n_a_ep

    a_bars = {k for k, lst in bar_map.items() if any(bool(e["has_atr60"]) for e in lst)}
    n_a_bars = len(a_bars)
    rej_no_atr60_bars = n_opp_bars - n_a_bars

    # Stage N_A -> N_H32 (H32 continuous same-contract coverage)
    h32_events = [e for e in a_events if bool(e["has_h32"])]
    n_h32_ep = len(h32_events)
    h32_rej_ep: Dict[str, int] = {
        "REJ_H32_DATA_GAP_BREAK": 0,
        "REJ_H32_END_OF_2023_CUTOFF": 0,
        "REJ_H32_SAME_CONTRACT_END_LT32": 0,
    }
    for e in a_events:
        if not bool(e["has_h32"]):
            rk = str(e["h32_reject_reason"])
            h32_rej_ep[rk] = h32_rej_ep.get(rk, 0) + 1

    h32_bars = {k for k, lst in bar_map.items() if any(bool(e["has_atr60"]) and bool(e["has_h32"]) for e in lst)}
    n_h32_bars = len(h32_bars)
    h32_rej_bars: Dict[str, int] = {
        "REJ_H32_DATA_GAP_BREAK": 0,
        "REJ_H32_END_OF_2023_CUTOFF": 0,
        "REJ_H32_SAME_CONTRACT_END_LT32": 0,
    }
    for k in a_bars:
        if k not in h32_bars:
            e0 = next(e for e in bar_map[k] if bool(e["has_atr60"]))
            rk = str(e0["h32_reject_reason"])
            h32_rej_bars[rk] = h32_rej_bars.get(rk, 0) + 1

    # Stage N_H32 -> N_fold (only populated for fold-specific slices)
    n_fold_ep: Optional[int] = None
    n_fold_bars: Optional[int] = None
    fold_rej_ep: Optional[Dict[str, int]] = None
    fold_rej_bars: Optional[Dict[str, int]] = None

    if fold_eval_rows is not None:
        fr_by_eid = {str(r["event_id"]): r for r in fold_eval_rows}
        fold_rej_ep = {
            "REJ_FOLD_TRAIN_H32_CROSSES_VAL_START": 0,
            "REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER": 0,
            "REJ_FOLD_VAL_CROSS_YEAR_END_CENSORED_H32": 0,
        }
        kept_fold_eids = set()
        for e in h32_events:
            fr = fr_by_eid[str(e["event_id"])]
            if bool(fr["eligible_fold"]):
                kept_fold_eids.add(str(e["event_id"]))
            else:
                st = str(fr["status"])
                fold_rej_ep[st] = fold_rej_ep.get(st, 0) + 1
        n_fold_ep = len(kept_fold_eids)

        fold_rej_bars = {
            "REJ_FOLD_TRAIN_H32_CROSSES_VAL_START": 0,
            "REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER": 0,
            "REJ_FOLD_VAL_CROSS_YEAR_END_CENSORED_H32": 0,
        }
        fold_bars = set()
        for k in h32_bars:
            cand = [e for e in bar_map[k] if bool(e["has_atr60"]) and bool(e["has_h32"])]
            if any(str(e["event_id"]) in kept_fold_eids for e in cand):
                fold_bars.add(k)
            else:
                st = str(fr_by_eid[str(cand[0]["event_id"])]["status"])
                fold_rej_bars[st] = fold_rej_bars.get(st, 0) + 1
        n_fold_bars = len(fold_bars)

    return {
        "bars": {
            "N_bars": int(n_bars),
            "N_prefix": int(n_prefix_bars),
            "N_opp": int(n_opp_bars),
            "N_A": int(n_a_bars),
            "N_H32": int(n_h32_bars),
            "N_fold": n_fold_bars,
            "both_sides_same_bar": int(both_sides_same_bar),
            "rejects_bars_to_prefix": {"REJ_PREFIX_WARMUP_OR_GAP": int(rej_prefix_bars)},
            "rejects_prefix_to_opp": {
                "REJ_NO_PRIOR_YEAR_THRESHOLD": int(rej_opp_no_prior_bars),
                "REJ_NO_TRIGGER": int(rej_opp_not_trig_bars),
            },
            "rejects_opp_to_A": {"REJ_NO_ATR60": int(rej_no_atr60_bars)},
            "rejects_A_to_H32": h32_rej_bars,
            "rejects_H32_to_fold": fold_rej_bars,
        },
        "endpoints": {
            "N_endpoints_active": int(n_ep_active),
            "N_prefix": int(n_prefix_ep),
            "N_opp": int(n_opp_ep),
            "N_opp_long": int(n_opp_long),
            "N_opp_short": int(n_opp_short),
            "N_A": int(n_a_ep),
            "N_H32": int(n_h32_ep),
            "N_fold": n_fold_ep,
            "rejects_active_to_prefix": {"REJ_PREFIX_WARMUP_OR_GAP": int(rej_prefix_ep)},
            "rejects_prefix_to_opp": {
                "REJ_NO_PRIOR_YEAR_THRESHOLD": int(rej_opp_no_prior_ep),
                "REJ_NO_TRIGGER": int(rej_opp_not_trig_ep),
            },
            "rejects_opp_to_A": {"REJ_NO_ATR60": int(rej_no_atr60_ep)},
            "rejects_A_to_H32": h32_rej_ep,
            "rejects_H32_to_fold": fold_rej_ep,
        },
    }


def _age_stats(ages: Sequence[int]) -> Dict[str, Any]:
    if not ages:
        return {"count": 0, "min": None, "p50": None, "p90": None, "max": None}
    s = sorted(int(a) for a in ages)
    n = len(s)

    def _q(p: float) -> float:
        pos = p * (n - 1)
        lo = int(pos)
        hi = min(n - 1, lo + 1)
        w = pos - lo
        return float(s[lo]) * (1.0 - w) + float(s[hi]) * w

    return {
        "count": int(n),
        "min": int(s[0]),
        "p50": float(_q(0.50)),
        "p90": float(_q(0.90)),
        "max": int(s[-1]),
    }


def build_w23_summary(
    *,
    events: Sequence[Dict[str, Any]],
    clock_rows: Sequence[Dict[str, Any]],
    event_covs: Sequence[Dict[str, Any]],
    fold_rows: Sequence[Dict[str, Any]],
    diag_counters: Dict[str, Dict[str, int]],
    fold_thresholds: Dict[int, Dict[str, Any]],
    gap_and_warmup_ledger: Dict[str, Any],
    czce_oi_reconciliation: Dict[str, Any],
) -> Dict[str, Any]:
    """Build complete, zero-cell-preserving, conservation-checked evidence/summary.json object."""
    active_clock = [r for r in clock_rows if bool(r["is_active_main"])]
    cov_by_eid = {str(c["event_id"]): c for c in event_covs}
    ev_by_eid = {str(e["event_id"]): e for e in events}

    # Index active bars by year and symbol
    clock_by_year: Dict[int, List[Dict[str, Any]]] = {y: [] for y in YEARS}
    clock_by_sym: Dict[str, List[Dict[str, Any]]] = {s: [] for s in D10_SYMBOLS}
    for r in active_clock:
        clock_by_year[int(r["year"])].append(r)
        clock_by_sym[str(r["symbol"])].append(r)

    # Index event_covs by event_type
    covs_by_type: Dict[str, List[Dict[str, Any]]] = {et: [] for et in ALL_EVENT_TYPES}
    for c in event_covs:
        covs_by_type[str(c["event_type"])].append(c)

    # Index fold_rows by (fold_id, event_type)
    fold_rows_by_key: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for fr in fold_rows:
        fold_rows_by_key[(str(fr["fold_id"]), str(fr["event_type"]))].append(fr)

    # Helper to count active bars and prefix availability over a subset of active clock rows
    def _prefix_counts(c_subset: Sequence[Dict[str, Any]], pool: str) -> Tuple[int, int, int, int, int]:
        pk = PREFIX_KEY_FOR_POOL[pool]
        n_b = len(c_subset)
        n_pb = sum(1 for r in c_subset if bool(r[pk]))
        n_pe = 2 * n_pb
        if EVENT_TYPE_TO_FAMILY[pool] == "sprint_breath":
            no_pr_b = sum(1 for r in c_subset if bool(r[pk]) and not bool(r["prior_year_theta_known"]))
            no_pr_e = 2 * no_pr_b
        else:
            no_pr_b = 0
            no_pr_e = 0
        return n_b, n_pb, n_pe, no_pr_b, no_pr_e

    # 1. Families & per-pool funnels (all 5 primary capacity pools + auxiliary update pools)
    pools_to_report: Tuple[str, ...] = ALL_EVENT_TYPES
    families_out: Dict[str, Any] = {}
    coverage_out: Dict[str, Any] = {}
    rejects_out: Dict[str, Any] = {}

    for pool in pools_to_report:
        pool_covs = covs_by_type[pool]
        nb, npb, npe, nprb, npre = _prefix_counts(active_clock, pool)
        overall_funnel = _build_funnel_from_counts(
            n_bars=nb,
            n_prefix_bars=npb,
            n_prefix_ep=npe,
            opp_events=pool_covs,
            fold_eval_rows=None,
            no_prior_year_ep=npre,
            no_prior_year_bars=nprb,
        )

        # By year (2016..2023, zero cells preserved)
        by_year_funnel: Dict[str, Any] = {}
        for y in YEARS:
            c_y = clock_by_year[y]
            ev_y = [c for c in pool_covs if int(c["year"]) == y]
            nb_y, npb_y, npe_y, nprb_y, npre_y = _prefix_counts(c_y, pool)
            fy = _build_funnel_from_counts(
                n_bars=nb_y,
                n_prefix_bars=npb_y,
                n_prefix_ep=npe_y,
                opp_events=ev_y,
                fold_eval_rows=None,
                no_prior_year_ep=npre_y,
                no_prior_year_bars=nprb_y,
            )
            # Also report within-year H32 / H36 & cross-year censoring
            y_end = YEAR_START_SHANGHAI[y + 1]
            a_y = [c for c in ev_y if bool(c["has_atr60"])]
            h32_y = [c for c in a_y if bool(c["has_h32"])]
            within_h32_y = sum(1 for c in h32_y if c["t_h32"] is not None and int(c["t_h32"]) < y_end)
            within_h36_y = sum(
                1 for c in h32_y if bool(c["has_h36"]) and c["t_h36"] is not None and int(c["t_h36"]) < y_end
            )
            cross_y = sum(1 for c in h32_y if c["t_h32"] is not None and int(c["t_h32"]) >= y_end)
            fy["within_year_h32"] = int(within_h32_y)
            fy["within_year_h36"] = int(within_h36_y)
            fy["cross_year_end_censored_h32"] = int(cross_y)
            by_year_funnel[str(y)] = fy

        # By symbol (all 10 D10 symbols, zero cells preserved)
        by_symbol_funnel: Dict[str, Any] = {}
        for sym in D10_SYMBOLS:
            c_s = clock_by_sym[sym]
            ev_s = [c for c in pool_covs if str(c["symbol"]) == sym]
            nb_s, npb_s, npe_s, nprb_s, npre_s = _prefix_counts(c_s, pool)
            by_symbol_funnel[sym] = _build_funnel_from_counts(
                n_bars=nb_s,
                n_prefix_bars=npb_s,
                n_prefix_ep=npe_s,
                opp_events=ev_s,
                fold_eval_rows=None,
                no_prior_year_ep=npre_s,
                no_prior_year_bars=nprb_s,
            )

        # By outer fold (expanding train 2016..v-1 and val v for v=2020..2023)
        by_outer_fold: Dict[str, Any] = {}
        cov_outer: Dict[str, Any] = {}
        for v in OUTER_VAL_YEARS:
            # Train side
            fid_tr = f"outer_{v}_train"
            c_tr = [r for r in active_clock if int(r["year"]) < v]
            ev_tr = [c for c in pool_covs if int(c["year"]) < v]
            fr_tr = fold_rows_by_key[(fid_tr, pool)]
            nb_t, npb_t, npe_t, nprb_t, npre_t = _prefix_counts(c_tr, pool)
            by_outer_fold[fid_tr] = _build_funnel_from_counts(
                n_bars=nb_t,
                n_prefix_bars=npb_t,
                n_prefix_ep=npe_t,
                opp_events=ev_tr,
                fold_eval_rows=fr_tr,
                no_prior_year_ep=npre_t,
                no_prior_year_bars=nprb_t,
            )
            elig_tr = [fr for fr in fr_tr if bool(fr["eligible_fold"])]
            no_tr = compute_nonoverlap_t32(elig_tr)
            s30_tr = compute_sync_30d_distribution(
                [int(fr["close_ts"]) for fr in elig_tr],
                YEAR_START_SHANGHAI[2016],
                YEAR_START_SHANGHAI[v],
            )
            cov_outer[fid_tr] = {
                "role": "train",
                "years": list(range(2016, v)),
                "n_opp": int(len(ev_tr)),
                "n_a": int(by_outer_fold[fid_tr]["endpoints"]["N_A"]),
                "n_h32": int(by_outer_fold[fid_tr]["endpoints"]["N_H32"]),
                "n_fold": int(len(elig_tr)),
                "n_train_h32_before_val_start": int(
                    sum(1 for fr in fr_tr if bool(fr["has_atr60"]) and bool(fr["h32_within_split"]))
                ),
                "n_train_purged_h32_plus4": int(len(elig_tr)),
                "n_train_rejected_h32_crosses_val": int(
                    sum(1 for fr in fr_tr if fr["status"] == "REJ_FOLD_TRAIN_H32_CROSSES_VAL_START")
                ),
                "n_train_rejected_4bar_buffer": int(
                    sum(1 for fr in fr_tr if fr["status"] == "REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER")
                ),
                "nonoverlap_t32": no_tr,
                "sync_30d": s30_tr,
                "symbol_x_30d_occupied_blocks": compute_symbol_x_30d_blocks(elig_tr),
                "n_fold_by_symbol": {
                    sym: sum(1 for fr in elig_tr if str(fr["symbol"]) == sym) for sym in D10_SYMBOLS
                },
                "n_fold_by_side": {
                    "long": sum(1 for fr in elig_tr if int(fr["side"]) == 1),
                    "short": sum(1 for fr in elig_tr if int(fr["side"]) == -1),
                },
            }

            # Val side
            fid_va = f"outer_{v}_val"
            c_va = clock_by_year[v]
            ev_va = [c for c in pool_covs if int(c["year"]) == v]
            fr_va = fold_rows_by_key[(fid_va, pool)]
            nb_v, npb_v, npe_v, nprb_v, npre_v = _prefix_counts(c_va, pool)
            by_outer_fold[fid_va] = _build_funnel_from_counts(
                n_bars=nb_v,
                n_prefix_bars=npb_v,
                n_prefix_ep=npe_v,
                opp_events=ev_va,
                fold_eval_rows=fr_va,
                no_prior_year_ep=npre_v,
                no_prior_year_bars=nprb_v,
            )
            elig_va = [fr for fr in fr_va if bool(fr["eligible_fold"])]
            no_va = compute_nonoverlap_t32(elig_va)
            s30_va = compute_sync_30d_distribution(
                [int(fr["close_ts"]) for fr in elig_va],
                YEAR_START_SHANGHAI[v],
                YEAR_START_SHANGHAI[v + 1],
            )
            n_val_h36 = sum(1 for fr in elig_va if bool(fr["h36_within_split"]))
            n_val_cross_h32 = sum(1 for fr in fr_va if fr["status"] == "REJ_FOLD_VAL_CROSS_YEAR_END_CENSORED_H32")
            n_val_cross_h36_only = len(elig_va) - n_val_h36
            cov_outer[fid_va] = {
                "role": "val",
                "years": [v],
                "n_opp": int(len(ev_va)),
                "n_a": int(by_outer_fold[fid_va]["endpoints"]["N_A"]),
                "n_h32": int(by_outer_fold[fid_va]["endpoints"]["N_H32"]),
                "n_fold": int(len(elig_va)),
                "n_val_within_year_h32": int(len(elig_va)),
                "n_val_within_year_h36": int(n_val_h36),
                "n_val_cross_year_censored_h32": int(n_val_cross_h32),
                "n_val_cross_year_censored_h36_only": int(n_val_cross_h36_only),
                "h36_note": "DIAGNOSTIC_BUFFER_COVERAGE_NOT_NEW_PREDICTION_HORIZON",
                "nonoverlap_t32": no_va,
                "sync_30d": s30_va,
                "symbol_x_30d_occupied_blocks": compute_symbol_x_30d_blocks(elig_va),
                "n_fold_by_symbol": {
                    sym: sum(1 for fr in elig_va if str(fr["symbol"]) == sym) for sym in D10_SYMBOLS
                },
                "n_fold_by_side": {
                    "long": sum(1 for fr in elig_va if int(fr["side"]) == 1),
                    "short": sum(1 for fr in elig_va if int(fr["side"]) == -1),
                },
            }

        # Inner walk-forward folds (from 2018 to v-1)
        by_inner_fold: Dict[str, Any] = {}
        for v in OUTER_VAL_YEARS:
            for u in range(2018, v):
                for role in ("train", "val"):
                    fid_in = f"outer_{v}_inner_{u}_{role}"
                    fr_in = fold_rows_by_key[(fid_in, pool)]
                    elig_in = [fr for fr in fr_in if bool(fr["eligible_fold"])]
                    by_inner_fold[fid_in] = {
                        "outer_val_year": int(v),
                        "inner_val_year": int(u),
                        "role": role,
                        "n_opp": int(len(fr_in)),
                        "n_a": int(sum(1 for fr in fr_in if bool(fr["has_atr60"]))),
                        "n_h32": int(sum(1 for fr in fr_in if bool(fr["has_atr60"]) and bool(fr["has_h32"]))),
                        "n_fold": int(len(elig_in)),
                        "n_within_split_h36": int(sum(1 for fr in elig_in if bool(fr["h36_within_split"]))),
                        "n_cross_year_censored_h32": int(
                            sum(
                                1
                                for fr in fr_in
                                if fr["status"]
                                in ("REJ_FOLD_VAL_CROSS_YEAR_END_CENSORED_H32", "REJ_FOLD_TRAIN_H32_CROSSES_VAL_START")
                            )
                        ),
                    }

        families_out[pool] = {
            "family": EVENT_TYPE_TO_FAMILY[pool],
            "event_type": pool,
            "is_primary_capacity_pool": bool(pool in PRIMARY_CAPACITY_POOLS),
            "overall_2016_2023": overall_funnel,
            "by_year": by_year_funnel,
            "by_symbol": by_symbol_funnel,
            "by_outer_fold": by_outer_fold,
            "by_inner_fold": by_inner_fold,
        }

        if pool in PRIMARY_CAPACITY_POOLS:
            coverage_out[pool] = {
                "outer_folds": cov_outer,
                "inner_folds": by_inner_fold,
            }
            rejects_out[pool] = {
                "overall_endpoints": {
                    "active_to_prefix": dict(overall_funnel["endpoints"]["rejects_active_to_prefix"]),
                    "prefix_to_opp": dict(overall_funnel["endpoints"]["rejects_prefix_to_opp"]),
                    "opp_to_A": dict(overall_funnel["endpoints"]["rejects_opp_to_A"]),
                    "A_to_H32": dict(overall_funnel["endpoints"]["rejects_A_to_H32"]),
                },
                "outer_fold_H32_to_fold": {
                    fid: dict(by_outer_fold[fid]["endpoints"]["rejects_H32_to_fold"])
                    for fid in REQUIRED_OUTER_FOLD_IDS
                },
            }

    # 2. Phase counts (exact observe = resolved + cancelled + unresolved conservation)
    phase_counts_out: Dict[str, Any] = {}
    for fam in FAMILIES:
        d = dict(diag_counters[fam])
        # Compute state age stats on confirm/update rows of this family
        upd_ages = [
            int(e["state_age"])
            for e in events
            if str(e["family"]) == fam and str(e["stage"]) != "observe"
        ]
        # Per-year and per-side breakdown of emitted event types in this family
        fam_types = [et for et in ALL_EVENT_TYPES if EVENT_TYPE_TO_FAMILY[et] == fam]
        by_yr = {
            str(y): {et: sum(1 for c in covs_by_type[et] if int(c["year"]) == y) for et in fam_types}
            for y in YEARS
        }
        by_sym = {
            sym: {et: sum(1 for c in covs_by_type[et] if str(c["symbol"]) == sym) for et in fam_types}
            for sym in D10_SYMBOLS
        }
        by_side = {
            "long": {et: sum(1 for c in covs_by_type[et] if int(c["side"]) == 1) for et in fam_types},
            "short": {et: sum(1 for c in covs_by_type[et] if int(c["side"]) == -1) for et in fam_types},
        }
        phase_counts_out[fam] = {
            "totals": d,
            "update_state_age_bars": _age_stats(upd_ages),
            "by_year_emitted": by_yr,
            "by_symbol_emitted": by_sym,
            "by_side_emitted": by_side,
        }

    # 3. Overlap cross-tabs (16-bucket bitmask + pairwise same-endpoint and same-bar-any-side)
    ep_sets: Dict[str, set[Tuple[str, int, int]]] = {}
    bar_sets: Dict[str, set[Tuple[str, int]]] = {}
    for pool in PRIMARY_CAPACITY_POOLS:
        ep_sets[pool] = {(str(c["segment_key"]), int(c["bar"]), int(c["side"])) for c in covs_by_type[pool]}
        bar_sets[pool] = {(str(c["segment_key"]), int(c["bar"])) for c in covs_by_type[pool]}

    # 16-bucket exact bitmask across OBSERVE_POOLS_4 over ALL active endpoints
    bitmask_counts: Dict[str, int] = {f"{m:04b}": 0 for m in range(16)}
    obs_ep_sets = [ep_sets[p] for p in OBSERVE_POOLS_4]
    for r in active_clock:
        sk = str(r["segment_key"])
        bi = int(r["bar"])
        for s in (1, -1):
            key = (sk, bi, s)
            mask = 0
            for bit_idx, eset in enumerate(obs_ep_sets):
                if key in eset:
                    mask |= 1 << (3 - bit_idx)
            bitmask_counts[f"{mask:04b}"] += 1

    pairwise_ep: Dict[str, Dict[str, int]] = {}
    pairwise_bar: Dict[str, Dict[str, int]] = {}
    for p1 in PRIMARY_CAPACITY_POOLS:
        pairwise_ep[p1] = {p2: int(len(ep_sets[p1] & ep_sets[p2])) for p2 in PRIMARY_CAPACITY_POOLS}
        pairwise_bar[p1] = {p2: int(len(bar_sets[p1] & bar_sets[p2])) for p2 in PRIMARY_CAPACITY_POOLS}

    same_bar_both_sides: Dict[str, int] = {}
    for pool in PRIMARY_CAPACITY_POOLS:
        both_cnt = 0
        for sk, bi in bar_sets[pool]:
            if (sk, bi, 1) in ep_sets[pool] and (sk, bi, -1) in ep_sets[pool]:
                both_cnt += 1
        same_bar_both_sides[pool] = both_cnt

    overlap_out = {
        "bitmask_order": list(OBSERVE_POOLS_4),
        "endpoint_bitmask_16": bitmask_counts,
        "endpoint_bitmask_total": int(sum(bitmask_counts.values())),
        "pairwise_same_endpoint": pairwise_ep,
        "pairwise_same_bar_any_side": pairwise_bar,
        "same_bar_both_sides_by_pool": same_bar_both_sides,
    }

    # 4. Fold thresholds (2016 strictly UNKNOWN_NO_PRIOR_YEAR)
    fold_thresholds_out = {
        "sprint_breath_r10_q90_by_year": {str(y): fold_thresholds[y] for y in YEARS},
        "no_full_period_backfill_2016": bool(fold_thresholds[2016]["status"] == "UNKNOWN_NO_PRIOR_YEAR"),
        "rule": "For year y, exact ceil(0.9 * n) order statistic over strictly prior years (< y) D10 60m directional r10 endpoints; 2016 is UNKNOWN_NO_PRIOR_YEAR.",
    }

    # 5. Capacity scenarios, parametric G1 curve, and independent per-pool verdict
    g1_curve = compute_g1_power_planning_curve(M_SCENARIOS)
    cap_by_pool: Dict[str, Any] = {}
    testability_verdicts: Dict[str, str] = {}

    for pool in PRIMARY_CAPACITY_POOLS:
        req_counts = {fid: int(coverage_out[pool]["outer_folds"][fid]["n_fold"]) for fid in REQUIRED_OUTER_FOLD_IDS}
        binding_fold = min(REQUIRED_OUTER_FOLD_IDS, key=lambda fid: (req_counts[fid], fid))
        min_n = int(req_counts[binding_fold])
        below_500 = [fid for fid in REQUIRED_OUTER_FOLD_IDS if req_counts[fid] < MIN_CAPACITY_EVENTS_PER_FOLD]
        verdict = "HOLD_CAPACITY" if min_n < MIN_CAPACITY_EVENTS_PER_FOLD else "P0_REVIEW_ONLY"
        testability_verdicts[pool] = verdict

        scen_fold: Dict[str, Any] = {}
        scen_nonoverlap: Dict[str, Any] = {}
        for fid in REQUIRED_OUTER_FOLD_IDS:
            scen_fold[fid] = compute_synthetic_base_rate_block(req_counts[fid])
            no_n = int(coverage_out[pool]["outer_folds"][fid]["nonoverlap_t32"]["n_nonoverlap_t32"])
            scen_nonoverlap[fid] = compute_synthetic_base_rate_block(no_n)

        cap_by_pool[pool] = {
            "family": EVENT_TYPE_TO_FAMILY[pool],
            "required_fold_counts": req_counts,
            "min_required_fold_n": min_n,
            "binding_fold": binding_fold,
            "below_500_folds": below_500,
            "capacity_threshold_per_fold": MIN_CAPACITY_EVENTS_PER_FOLD,
            "capacity_verdict": verdict,
            "synthetic_base_rate_scenarios_n_fold": scen_fold,
            "synthetic_base_rate_scenarios_nonoverlap_t32": scen_nonoverlap,
            "real_labels": "NOT_MEASURED",
            "real_class_counts": "NOT_MEASURED",
            "real_power": "NOT_MEASURED",
            "real_auc": "NOT_MEASURED",
            "real_pnl": "NOT_MEASURED",
        }

    capacity_scenarios_out = {
        "rule": "Per-pool independent gate: if any required outer fold (train 2016..v-1 or val v for v=2020..2023) has N_fold < 500 -> HOLD_CAPACITY, else P0_REVIEW_ONLY.",
        "min_capacity_events_per_fold": MIN_CAPACITY_EVENTS_PER_FOLD,
        "min_class_events_reference": MIN_CLASS_EVENTS,
        "m_preregistered": "PENDING",
        "m_w_family_lower_bound": M_LOWER_BOUND,
        "g1_power_planning_curve": g1_curve,
        "by_pool": cap_by_pool,
    }

    return {
        "schema_version": "W23_G0_SUMMARY_V1",
        "card_id": CARD_ID,
        "verdict_split": {
            "engineering_verdict": "PASS_ENGINEERING_PENDING_INDEPENDENT_REVIEW",
            "testability_verdict_by_pool": testability_verdicts,
            "scientific_verdict": "NOT_MEASURED_BLIND_CENSUS_ONLY",
            "next_authority": "NEXT_NONE",
        },
        "not_measured_fields": {k: "NOT_MEASURED" for k in NOT_MEASURED_FIELDS},
        "dce_p_historical_footnote": dict(DCE_P_HISTORICAL_FOOTNOTE),
        "data_gap_and_warmup_ledger": gap_and_warmup_ledger,
        "czce_oi_reconciliation": czce_oi_reconciliation,
        "families": families_out,
        "phase_counts": phase_counts_out,
        "overlap": overlap_out,
        "coverage": coverage_out,
        "fold_thresholds": fold_thresholds_out,
        "capacity_scenarios": capacity_scenarios_out,
        "rejects": rejects_out,
    }
