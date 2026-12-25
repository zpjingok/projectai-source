"""Pure Python 3.9+ stdlib bottom-up statistical gate engine, reversal-hold evaluator,
base-rate interpretation rules, terminal verdict logic, and NB-L3-CAL30-03-01 strict mirror registry.

Shared identically between Stage B Scorer and offline verify.py (--public / --tamper-test).
ZERO numpy/scipy/pyarrow imports.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .canonical import is_strict_int
from .constants import (
    ALL_SYNC_SCHEMES,
    AMBIGUITY_FLIP_VIEWS,
    BOOTSTRAP_B,
    CALIBRATION_BASE_RATE_ANCHORS,
    CANDIDATE_FAMILY_SIZE_M,
    CANDIDATE_SLOTS,
    CLUSTER_TRIPLETS,
    DELTA_AUC,
    FOUR_COMP_NAMES,
    G0_MIN_CLASS_PER_FOLD,
    G0_MIN_EVENTS_PER_FOLD,
    G0_MIN_SYM5D_GROUPS_PER_FOLD,
    G0_MIN_WAVES_PER_OUTER_FOLD,
    G4_BRIER_TOL,
    G5_MIN_POS_YEARS,
    G6_MIN_POS_SYMBOLS,
    G6_STRATUM_MIN_CLASS,
    G6_WITHIN_RETENTION_MIN,
    G7_LOSO_RETENTION_MIN,
    HOLM_ALPHA,
    HOLM_STEP1_ALPHA,
    LEDGER_FROZEN_LINES,
    MODEL_ARM_NAMES,
    OUTER_VAL_YEARS,
    PRIMARY_SYNC,
    RESERVED_LEDGER_TRIAL_IDS,
    RESAMPLE_MIN_VALID_SHARE,
    STANDARD_NOT_ESTABLISHED_STATEMENT,
    UPSTREAM_OUTER_H12_CLEAN,
    UPSTREAM_OUTER_UNIQUE_WAVES,
    UPSTREAM_V3_FORMAL_CELLS,
    UPSTREAM_V3_FORMAL_REPLICATES,
)

SLOT_TO_COMPS: Dict[str, Tuple[str, str]] = {
    "S1": ("s1_X", "s1_Y"),
    "S2": ("s2_X", "s2_Y"),
}
SLOT_TO_ARM: Dict[str, str] = {
    "S1": "M1_L2_01",
    "S2": "M1_L2_02",
}


def evaluate_g0_support(per_fold_counts: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Bottom-up G0_SUPPORT evaluation across all 4 outer folds (§8.4)."""
    fold_results: Dict[str, Any] = {}
    failures: List[str] = []
    for yr in OUTER_VAL_YEARS:
        fk = f"val_{yr}"
        fc = per_fold_counts[fk]
        n_tr = int(fc["n_train"])
        n_va = int(fc["n_val"])
        p_tr = int(fc["pos_train"])
        ng_tr = int(fc["neg_train"])
        p_va = int(fc["pos_val"])
        ng_va = int(fc["neg_val"])
        w_va = int(fc["unique_val_waves"])
        g_tr = int(fc["train_sym5d_G"])
        g_va = int(fc["val_sym5d_G"])

        if p_tr + ng_tr != n_tr:
            raise ValueError(f"G0_TRAIN_CONSERVATION_BROKEN:{fk}:{p_tr}+{ng_tr}!={n_tr}")
        if p_va + ng_va != n_va:
            raise ValueError(f"G0_VAL_CONSERVATION_BROKEN:{fk}:{p_va}+{ng_va}!={n_va}")

        f_fails: List[str] = []
        if n_tr < G0_MIN_EVENTS_PER_FOLD:
            f_fails.append(f"n_train={n_tr}<{G0_MIN_EVENTS_PER_FOLD}")
        if n_va < G0_MIN_EVENTS_PER_FOLD:
            f_fails.append(f"n_val={n_va}<{G0_MIN_EVENTS_PER_FOLD}")
        if p_tr < G0_MIN_CLASS_PER_FOLD:
            f_fails.append(f"pos_train={p_tr}<{G0_MIN_CLASS_PER_FOLD}")
        if ng_tr < G0_MIN_CLASS_PER_FOLD:
            f_fails.append(f"neg_train={ng_tr}<{G0_MIN_CLASS_PER_FOLD}")
        if p_va < G0_MIN_CLASS_PER_FOLD:
            f_fails.append(f"pos_val={p_va}<{G0_MIN_CLASS_PER_FOLD}")
        if ng_va < G0_MIN_CLASS_PER_FOLD:
            f_fails.append(f"neg_val={ng_va}<{G0_MIN_CLASS_PER_FOLD}")
        if w_va < G0_MIN_WAVES_PER_OUTER_FOLD:
            f_fails.append(f"unique_val_waves={w_va}<{G0_MIN_WAVES_PER_OUTER_FOLD}")
        if g_tr < G0_MIN_SYM5D_GROUPS_PER_FOLD:
            f_fails.append(f"train_sym5d_G={g_tr}<{G0_MIN_SYM5D_GROUPS_PER_FOLD}")
        if g_va < G0_MIN_SYM5D_GROUPS_PER_FOLD:
            f_fails.append(f"val_sym5d_G={g_va}<{G0_MIN_SYM5D_GROUPS_PER_FOLD}")

        for item in f_fails:
            failures.append(f"{fk}:{item}")
        fold_results[fk] = {
            "n_train": n_tr,
            "pos_train": p_tr,
            "neg_train": ng_tr,
            "n_val": n_va,
            "pos_val": p_va,
            "neg_val": ng_va,
            "unique_val_waves": w_va,
            "train_sym5d_G": g_tr,
            "val_sym5d_G": g_va,
            "passed": len(f_fails) == 0,
            "failures": f_fails,
        }
    return {
        "passed": len(failures) == 0,
        "failures": failures,
        "by_fold": fold_results,
    }


def evaluate_iut_holm_from_envelope(
    *,
    deltas: Dict[str, float],
    p_robust: Dict[str, float],
    lcb_025_robust: Dict[str, float],
    lcb_0125_robust: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Bottom-up IUT + 2-slot Holm (0.025 / 0.050, S1 tie-break) and G3 LCB_0.025 > 0 (§8.3, §8.4)."""
    x1, y1 = float(deltas["s1_X"]), float(deltas["s1_Y"])
    x2, y2 = float(deltas["s2_X"]), float(deltas["s2_Y"])
    eff1 = min(x1, y1)
    eff2 = min(x2, y2)

    p_iut_s1 = max(float(p_robust["s1_X"]), float(p_robust["s1_Y"]))
    p_iut_s2 = max(float(p_robust["s2_X"]), float(p_robust["s2_Y"]))

    # Deterministic tie-break: S1 before S2 when p_iut_s1 == p_iut_s2
    if p_iut_s1 <= p_iut_s2:
        order = ("S1", "S2")
        p_min, p_max = p_iut_s1, p_iut_s2
    else:
        order = ("S2", "S1")
        p_min, p_max = p_iut_s2, p_iut_s1

    step1_pass = p_min <= HOLM_STEP1_ALPHA
    step2_pass = step1_pass and (p_max <= HOLM_ALPHA)
    holm_raw = {
        order[0]: step1_pass,
        order[1]: step2_pass,
    }
    g1_nominal = {
        "S1": (x1 > 0.0) and (y1 > 0.0) and holm_raw["S1"],
        "S2": (x2 > 0.0) and (y2 > 0.0) and holm_raw["S2"],
    }

    lcb25_s1 = min(float(lcb_025_robust["s1_X"]), float(lcb_025_robust["s1_Y"]))
    lcb25_s2 = min(float(lcb_025_robust["s2_X"]), float(lcb_025_robust["s2_Y"]))
    g3_lcb025 = {
        "S1": lcb25_s1 > 0.0,
        "S2": lcb25_s2 > 0.0,
    }

    legacy_0125: Dict[str, Any] = {}
    if lcb_0125_robust is not None:
        lcb125_s1 = min(float(lcb_0125_robust["s1_X"]), float(lcb_0125_robust["s1_Y"]))
        lcb125_s2 = min(float(lcb_0125_robust["s2_X"]), float(lcb_0125_robust["s2_Y"]))
        legacy_0125 = {
            "S1": {"slot_min_lcb_0125": round(lcb125_s1, 12), "gt_zero": lcb125_s1 > 0.0},
            "S2": {"slot_min_lcb_0125": round(lcb125_s2, 12), "gt_zero": lcb125_s2 > 0.0},
        }

    return {
        "slot_order_by_p_iut": list(order),
        "tie_break_rule": "S1_FIRST_ON_EXACT_TIE",
        "holm_step1_alpha": HOLM_STEP1_ALPHA,
        "holm_step2_alpha": HOLM_ALPHA,
        "holm_step1_passed": step1_pass,
        "holm_step2_passed": step2_pass,
        "slots": {
            "S1": {
                "X_delta": round(x1, 12),
                "Y_delta": round(y1, 12),
                "eff_min": round(eff1, 12),
                "both_positive": (x1 > 0.0) and (y1 > 0.0),
                "p_iut": round(p_iut_s1, 12),
                "holm_p_pass": holm_raw["S1"],
                "g1_nominal_holm_pass": g1_nominal["S1"],
                "slot_min_lcb_025": round(lcb25_s1, 12),
                "g3_slot_sim_lcb025_pass": g3_lcb025["S1"],
            },
            "S2": {
                "X_delta": round(x2, 12),
                "Y_delta": round(y2, 12),
                "eff_min": round(eff2, 12),
                "both_positive": (x2 > 0.0) and (y2 > 0.0),
                "p_iut": round(p_iut_s2, 12),
                "holm_p_pass": holm_raw["S2"],
                "g1_nominal_holm_pass": g1_nominal["S2"],
                "slot_min_lcb_025": round(lcb25_s2, 12),
                "g3_slot_sim_lcb025_pass": g3_lcb025["S2"],
            },
        },
        "v1_legacy_lcb_0125_diagnostic": legacy_0125,
    }


def evaluate_g6_within_from_strata(
    *,
    strata_rows: Sequence[Dict[str, Any]],
    total_deltas: Dict[str, float],
) -> Dict[str, Any]:
    """Bottom-up G6_WITHIN evaluation from per-(symbol, year) stratum details (§8.4)."""
    by_comp: Dict[str, Any] = {}
    valid_rows = [
        r for r in strata_rows
        if int(r["pos_count"]) >= G6_STRATUM_MIN_CLASS and int(r["neg_count"]) >= G6_STRATUM_MIN_CLASS
    ]
    tot_w = sum(float(r["weight_sum"]) for r in valid_rows)

    for ck in FOUR_COMP_NAMES:
        d_tot = float(total_deltas[ck])
        if tot_w <= 0.0 or d_tot <= 0.0:
            w_avg = (
                sum(float(r["weight_sum"]) * float(r["deltas"][ck]) for r in valid_rows) / tot_w
                if tot_w > 0.0 else 0.0
            )
            sym_means: Dict[str, Optional[float]] = {}
            pos_syms = 0
            for sym in sorted({str(r["symbol"]) for r in strata_rows}):
                s_vals = [float(r["deltas"][ck]) for r in valid_rows if str(r["symbol"]) == sym]
                if s_vals:
                    sm = sum(s_vals) / float(len(s_vals))
                    sym_means[sym] = round(sm, 12)
                    if sm > 0.0:
                        pos_syms += 1
                else:
                    sym_means[sym] = None
            by_comp[ck] = {
                "valid_strata_count": len(valid_rows),
                "valid_weight_sum": round(tot_w, 12),
                "weighted_avg_delta": round(w_avg, 12),
                "total_delta": round(d_tot, 12),
                "retention_ratio": round(w_avg / d_tot, 12) if d_tot > 0.0 else None,
                "positive_symbol_count": pos_syms,
                "symbol_valid_year_means": sym_means,
                "passed": False,
            }
            continue

        w_avg = sum(float(r["weight_sum"]) * float(r["deltas"][ck]) for r in valid_rows) / tot_w
        sym_means = {}
        pos_syms = 0
        for sym in sorted({str(r["symbol"]) for r in strata_rows}):
            s_vals = [float(r["deltas"][ck]) for r in valid_rows if str(r["symbol"]) == sym]
            if s_vals:
                sm = sum(s_vals) / float(len(s_vals))
                sym_means[sym] = round(sm, 12)
                if sm > 0.0:
                    pos_syms += 1
            else:
                sym_means[sym] = None

        ok = (w_avg > 0.0) and (w_avg >= G6_WITHIN_RETENTION_MIN * d_tot) and (pos_syms >= G6_MIN_POS_SYMBOLS)
        by_comp[ck] = {
            "valid_strata_count": len(valid_rows),
            "valid_weight_sum": round(tot_w, 12),
            "weighted_avg_delta": round(w_avg, 12),
            "total_delta": round(d_tot, 12),
            "retention_ratio": round(w_avg / d_tot, 12),
            "positive_symbol_count": pos_syms,
            "symbol_valid_year_means": sym_means,
            "passed": ok,
        }

    slot_pass = {
        "S1": by_comp["s1_X"]["passed"] and by_comp["s1_Y"]["passed"],
        "S2": by_comp["s2_X"]["passed"] and by_comp["s2_Y"]["passed"],
    }
    return {
        "valid_strata_count": len(valid_rows),
        "excluded_strata_count": len(strata_rows) - len(valid_rows),
        "by_comparison": by_comp,
        "slot_passed": slot_pass,
    }


def evaluate_g7_loso_from_drops(
    *,
    drops_by_symbol: Dict[str, Dict[str, Any]],
    total_deltas: Dict[str, float],
) -> Dict[str, Any]:
    """Bottom-up G7_LOSO evaluation from 10 leave-one-symbol-out 4-fold equal-weight deltas (§8.4)."""
    if len(drops_by_symbol) != 10:
        raise ValueError(f"LOSO_SYMBOL_COUNT_NOT_10:{len(drops_by_symbol)}")
    by_comp: Dict[str, Any] = {}
    for ck in FOUR_COMP_NAMES:
        d_tot = float(total_deltas[ck])
        all_valid = all(bool(v["valid"]) for v in drops_by_symbol.values())
        if not all_valid or d_tot <= 0.0:
            min_d = min(float(v["deltas"][ck]) for v in drops_by_symbol.values()) if all_valid else -1.0
            worst_sym = min(drops_by_symbol.keys(), key=lambda s: float(drops_by_symbol[s]["deltas"][ck])) if all_valid else "INVALID"
            by_comp[ck] = {
                "all_10_valid": all_valid,
                "min_loso_delta": round(min_d, 12),
                "worst_dropped_symbol": worst_sym,
                "total_delta": round(d_tot, 12),
                "min_retention_ratio": round(min_d / d_tot, 12) if (all_valid and d_tot > 0.0) else None,
                "passed": False,
            }
            continue
        worst_sym = min(drops_by_symbol.keys(), key=lambda s: float(drops_by_symbol[s]["deltas"][ck]))
        min_d = float(drops_by_symbol[worst_sym]["deltas"][ck])
        ok = (d_tot > 0.0) and (min_d >= G7_LOSO_RETENTION_MIN * d_tot)
        by_comp[ck] = {
            "all_10_valid": True,
            "min_loso_delta": round(min_d, 12),
            "worst_dropped_symbol": worst_sym,
            "total_delta": round(d_tot, 12),
            "min_retention_ratio": round(min_d / d_tot, 12),
            "passed": ok,
        }
    slot_pass = {
        "S1": by_comp["s1_X"]["passed"] and by_comp["s1_Y"]["passed"],
        "S2": by_comp["s2_X"]["passed"] and by_comp["s2_Y"]["passed"],
    }
    return {
        "by_comparison": by_comp,
        "slot_passed": slot_pass,
    }


def evaluate_all_8_gates_for_sync(
    *,
    sync_scheme: str,
    g0_eval: Dict[str, Any],
    auc_by_fold: Dict[str, Dict[str, float]],
    brier_by_fold: Dict[str, Dict[str, float]],
    cluster_schemes: Dict[str, Dict[str, Any]],
    within_eval: Dict[str, Any],
    loso_eval: Dict[str, Any],
) -> Dict[str, Any]:
    """Bottom-up evaluation of all G0..G7 sub-gates for one sync scheme (5d / 10d / 30d)."""
    trip = CLUSTER_TRIPLETS[sync_scheme]
    # Recompute exact 4-fold equal-weight deltas and briers
    deltas: Dict[str, float] = {}
    deltas_by_yr: Dict[str, Dict[str, float]] = {ck: {} for ck in FOUR_COMP_NAMES}
    pair_map = {
        "s1_X": ("M1_L2_01", "M0"),
        "s1_Y": ("M1_L2_01", "M1_unordered"),
        "s2_X": ("M1_L2_02", "M0"),
        "s2_Y": ("M1_L2_02", "M1_unordered"),
    }
    for ck, (cand, base) in pair_map.items():
        vals = []
        for yr in OUTER_VAL_YEARS:
            fk = f"val_{yr}"
            d = float(auc_by_fold[fk][cand]) - float(auc_by_fold[fk][base])
            deltas_by_yr[ck][fk] = round(d, 12)
            vals.append(d)
        deltas[ck] = sum(vals) / 4.0

    mean_brier: Dict[str, float] = {}
    for arm in MODEL_ARM_NAMES:
        mean_brier[arm] = sum(float(brier_by_fold[f"val_{yr}"][arm]) for yr in OUTER_VAL_YEARS) / 4.0

    # Envelope across triplet
    p_rob: Dict[str, float] = {}
    lcb25_rob: Dict[str, float] = {}
    lcb125_rob: Dict[str, float] = {}
    binding_p: Dict[str, str] = {}
    binding_lcb: Dict[str, str] = {}
    min_valid_share = 1.0
    for sc_name in trip:
        vsh = float(cluster_schemes[sc_name]["valid_share"])
        if vsh < min_valid_share:
            min_valid_share = vsh
    resample_valid_ok = min_valid_share >= RESAMPLE_MIN_VALID_SHARE

    for ck in FOUR_COMP_NAMES:
        best_p_name = max(trip, key=lambda nm: float(cluster_schemes[nm]["by_comparison"][ck]["p_one_sided"]))
        best_l_name = min(trip, key=lambda nm: float(cluster_schemes[nm]["by_comparison"][ck]["lcb_025"]))
        p_rob[ck] = float(cluster_schemes[best_p_name]["by_comparison"][ck]["p_one_sided"])
        lcb25_rob[ck] = float(cluster_schemes[best_l_name]["by_comparison"][ck]["lcb_025"])
        lcb125_rob[ck] = min(float(cluster_schemes[nm]["by_comparison"][ck]["lcb_0125"]) for nm in trip)
        binding_p[ck] = best_p_name
        binding_lcb[ck] = best_l_name

    iut_holm = evaluate_iut_holm_from_envelope(
        deltas=deltas,
        p_robust=p_rob,
        lcb_025_robust=lcb25_rob,
        lcb_0125_robust=lcb125_rob,
    )

    slots_out: Dict[str, Any] = {}
    for s in CANDIDATE_SLOTS:
        cx, cy = SLOT_TO_COMPS[s]
        arm = SLOT_TO_ARM[s]
        g0 = bool(g0_eval["passed"])
        g1 = bool(iut_holm["slots"][s]["g1_nominal_holm_pass"]) and resample_valid_ok
        g2 = (deltas[cx] >= DELTA_AUC) and (deltas[cy] >= DELTA_AUC)
        g3 = bool(iut_holm["slots"][s]["g3_slot_sim_lcb025_pass"]) and resample_valid_ok
        g4 = (mean_brier[arm] <= mean_brier["M0"] + G4_BRIER_TOL) and (mean_brier[arm] <= mean_brier["M1_unordered"] + G4_BRIER_TOL)
        pos_yrs_x = sum(1 for yr in OUTER_VAL_YEARS if deltas_by_yr[cx][f"val_{yr}"] > 0.0)
        pos_yrs_y = sum(1 for yr in OUTER_VAL_YEARS if deltas_by_yr[cy][f"val_{yr}"] > 0.0)
        g5 = (pos_yrs_x >= G5_MIN_POS_YEARS) and (pos_yrs_y >= G5_MIN_POS_YEARS)
        g6 = bool(within_eval["slot_passed"][s])
        g7 = bool(loso_eval["slot_passed"][s])

        gates_map = {
            "G0_SUPPORT": g0,
            "G1_NOMINAL_HOLM": g1,
            "G2_EFFECT_DELTA": g2,
            "G3_SLOT_SIM_LCB025": g3,
            "G4_BRIER": g4,
            "G5_YEARLY": g5,
            "G6_WITHIN": g6,
            "G7_LOSO": g7,
        }
        first_fail = next((gn for gn, ok in gates_map.items() if not ok), None)
        slots_out[s] = {
            "arm": arm,
            "gates": gates_map,
            "all_8_passed": all(gates_map.values()),
            "first_failed_gate": first_fail,
            "pos_years_X": pos_yrs_x,
            "pos_years_Y": pos_yrs_y,
            "brier_vs_M0_diff": round(mean_brier[arm] - mean_brier["M0"], 12),
            "brier_vs_M1_unordered_diff": round(mean_brier[arm] - mean_brier["M1_unordered"], 12),
        }

    return {
        "sync_scheme": sync_scheme,
        "triplet": list(trip),
        "min_resample_valid_share": round(min_valid_share, 8),
        "resample_valid_share_ok": resample_valid_ok,
        "deltas": {k: round(v, 12) for k, v in deltas.items()},
        "p_robust": {k: round(v, 12) for k, v in p_rob.items()},
        "lcb_025_robust": {k: round(v, 12) for k, v in lcb25_rob.items()},
        "lcb_0125_robust": {k: round(v, 12) for k, v in lcb125_rob.items()},
        "binding_max_p_scheme": binding_p,
        "binding_min_lcb_scheme": binding_lcb,
        "iut_holm": iut_holm,
        "slots": slots_out,
    }


def evaluate_reversal_holds_and_terminal_verdict(
    *,
    g0_eval: Dict[str, Any],
    sync_evals: Dict[str, Dict[str, Any]],
    ambiguity_views: Dict[str, Dict[str, Any]],
    inner_bar12_eval: Dict[str, Any],
) -> Dict[str, Any]:
    """Exact §8.5, §9, §4 A03, and §15.3 terminal scientific verdict derivation."""
    if not bool(g0_eval["passed"]):
        return {
            "scientific_verdict": "REAL_SUPPORT_INSUFFICIENT_HOLD",
            "per_slot_status": {s: "REAL_SUPPORT_INSUFFICIENT_HOLD" for s in CANDIDATE_SLOTS},
            "long_block_reversal_slots": [],
            "ambiguity_direction_reversal_slots": [],
            "inner_h12_boundary_reversal_slots": [],
            "promoted_slots": [],
            "standard_conclusion_statement": STANDARD_NOT_ESTABLISHED_STATEMENT,
        }

    p5 = sync_evals["calendar_5d"]["slots"]
    p10 = sync_evals["calendar_10d"]["slots"]
    p30 = sync_evals["calendar_30d"]["slots"]
    inner_slots = inner_bar12_eval["calendar_5d_slots"]

    lb_rev: List[str] = []
    amb_rev: List[str] = []
    in_rev: List[str] = []
    per_slot: Dict[str, str] = {}
    promoted: List[str] = []

    for s in CANDIDATE_SLOTS:
        prom5 = bool(p5[s]["all_8_passed"])
        prom10 = bool(p10[s]["all_8_passed"])
        prom30 = bool(p30[s]["all_8_passed"])
        prom_inner = bool(inner_slots[s]["all_8_passed"])

        is_lb_rev = prom5 and ((not prom10) or (not prom30))
        is_amb_rev = False
        if prom5:
            cx, cy = SLOT_TO_COMPS[s]
            for vw in AMBIGUITY_FLIP_VIEWS:
                vobj = ambiguity_views[vw]
                if bool(vobj["computable"]):
                    dx = float(vobj["deltas"][cx])
                    dy = float(vobj["deltas"][cy])
                    if dx <= 0.0 or dy <= 0.0:
                        is_amb_rev = True
        is_in_rev = (prom5 != prom_inner)

        if is_lb_rev:
            lb_rev.append(s)
        if is_amb_rev:
            amb_rev.append(s)
        if is_in_rev:
            in_rev.append(s)

        if is_lb_rev:
            per_slot[s] = "LONG_BLOCK_REVERSAL_HOLD"
        elif is_amb_rev:
            per_slot[s] = "AMBIGUITY_DIRECTION_REVERSAL_HOLD"
        elif is_in_rev:
            per_slot[s] = "INNER_H12_BOUNDARY_REVERSAL_HOLD"
        elif prom5:
            per_slot[s] = "G1_ENTRY_RANKING_PASS"
            promoted.append(s)
        else:
            per_slot[s] = "G1_ENTRY_RANKING_NOT_ESTABLISHED"

    # Overall terminal scientific verdict (§15.3)
    if lb_rev:
        verdict = "LONG_BLOCK_REVERSAL_HOLD"
    elif amb_rev:
        verdict = "AMBIGUITY_DIRECTION_REVERSAL_HOLD"
    elif in_rev:
        verdict = "INNER_H12_BOUNDARY_REVERSAL_HOLD"
    elif promoted == ["S1", "S2"]:
        verdict = "G1_ENTRY_RANKING_PASS_BOTH"
    elif promoted == ["S1"]:
        verdict = "G1_ENTRY_RANKING_PASS_S1_ONLY"
    elif promoted == ["S2"]:
        verdict = "G1_ENTRY_RANKING_PASS_S2_ONLY"
    else:
        verdict = "G1_ENTRY_RANKING_NOT_ESTABLISHED"

    statement = (
        STANDARD_NOT_ESTABLISHED_STATEMENT
        if verdict not in ("G1_ENTRY_RANKING_PASS_S1_ONLY", "G1_ENTRY_RANKING_PASS_S2_ONLY", "G1_ENTRY_RANKING_PASS_BOTH")
        else f"在当前冻结 D10 × 30m × H8 × AGE4 母池与预登记检验条件下，候选槽 {','.join(promoted)} 通过全部八道 G1 排序子门与稳健性核验（不含 G2 概率校准晋级，不含 Step 3B 出场/交易）。"
    )
    return {
        "scientific_verdict": verdict,
        "per_slot_status": per_slot,
        "long_block_reversal_slots": lb_rev,
        "ambiguity_direction_reversal_slots": amb_rev,
        "inner_h12_boundary_reversal_slots": in_rev,
        "promoted_slots": promoted,
        "standard_conclusion_statement": statement,
    }


def evaluate_base_rate_interpretation(
    *,
    pi_evt: float,
    pi_wave: float,
    scientific_verdict: str,
) -> Dict[str, Any]:
    """Deterministic §10 base-rate disclosure & power interpretation boundary tags."""
    rejected = scientific_verdict in (
        "G1_ENTRY_RANKING_PASS_S1_ONLY",
        "G1_ENTRY_RANKING_PASS_S2_ONLY",
        "G1_ENTRY_RANKING_PASS_BOTH",
    )
    tags: List[str] = []
    if pi_evt <= 0.20 and (not rejected):
        tags.append("INCONCLUSIVE_UNDERPOWERED_AT_DELTA_0010")
    if pi_evt < 0.20 or pi_evt > 0.50:
        tags.append("OUTSIDE_DIRECT_CALIBRATION_ANCHORS")

    distances = {
        f"BR{int(round(a * 100)):03d}": round(abs(pi_evt - a), 8)
        for a in CALIBRATION_BASE_RATE_ANCHORS
    }
    nearest = min(CALIBRATION_BASE_RATE_ANCHORS, key=lambda a: abs(pi_evt - a))
    in_direct_span = (0.20 < pi_evt <= 0.50)

    return {
        "outer_event_base_rate": round(float(pi_evt), 8),
        "outer_wave_base_rate": round(float(pi_wave), 8),
        "direct_calibration_anchors": list(CALIBRATION_BASE_RATE_ANCHORS),
        "abs_distance_to_anchors": distances,
        "nearest_calibration_anchor": nearest,
        "within_open_20_to_50_span": in_direct_span,
        "linear_interpolation_forbidden": True,
        "post_unblind_rule_switching_forbidden": True,
        "primary_null_rejected": rejected,
        "interpretation_tags": tags,
        "low_base_rate_reference": "CAL30-03-SCOPE: BR020:P01 and BR020:P05 locked as DESCRIPTIVE_MDE_FLOOR",
    }


def build_nb_l3_cal30_03_01_mirror_registry(
    *,
    summary: Dict[str, Any],
    ev: Dict[str, Dict[str, Any]],
    source_sha_map: Dict[str, str],
) -> Dict[str, Any]:
    """§14.2 Strict NB-L3-CAL30-03-01 mirrored scalar registry & bottom-up cross-file verification.

    Uses strict `type(val) is int` to reject Python bool (`True == 1`), float (`1.0`), or str.
    """
    specs: List[Tuple[str, str, str, Any]] = [
        ("outer_clean_events", "evidence/fold_capacity.json", "sum(val_n for 2020..2023)", UPSTREAM_OUTER_H12_CLEAN),
        ("outer_unique_waves", "evidence/fold_capacity.json", "sum(val_unique_waves for 2020..2023)", UPSTREAM_OUTER_UNIQUE_WAVES),
        ("outer_fold_count", "evidence/fold_capacity.json", "len(OUTER_VAL_YEARS)", len(OUTER_VAL_YEARS)),
        ("model_arm_count", "contract/ENGINE_BINDING.json", "len(MODEL_ARM_NAMES)", len(MODEL_ARM_NAMES)),
        ("candidate_slot_count", "contract/PREREGISTRATION.json", "len(CANDIDATE_SLOTS)", CANDIDATE_FAMILY_SIZE_M),
        ("scientific_tickets_consumed", "evidence/scientific_trial_receipt.json", "1 if REAL_Y_EXPOSED else 0", int(ev["scientific_trial_receipt"]["scientific_tickets_consumed"])),
        ("formal_real_run_count", "evidence/scientific_trial_receipt.json", "formal_real_run_count", int(ev["scientific_trial_receipt"]["formal_real_run_count"])),
        ("bootstrap_B", "contract/ENGINE_BINDING.json", "bootstrap_B", BOOTSTRAP_B),
        ("frozen_main_ledger_lines", "evidence/upstream_binding.json", "runs/evolution_ledger.jsonl line count", LEDGER_FROZEN_LINES),
        ("reserved_ledger_trial_id_prereg", "contract/PREREGISTRATION.json", "reserved_ledger_trial_ids[0]", RESERVED_LEDGER_TRIAL_IDS[0]),
        ("reserved_ledger_trial_id_final", "contract/PREREGISTRATION.json", "reserved_ledger_trial_ids[1]", RESERVED_LEDGER_TRIAL_IDS[1]),
        ("upstream_v3_total_formal_replicates", "evidence/upstream_binding.json", "CAL30-03-SCOPE summary total_formal_replicates", UPSTREAM_V3_FORMAL_REPLICATES),
        ("upstream_v3_formal_cells", "evidence/upstream_binding.json", "CAL30-03-SCOPE summary total_formal_cells", UPSTREAM_V3_FORMAL_CELLS),
        ("outer_clean_advance_count", "evidence/label_conservation.json", "outer_4y.CLEAN_ADVANCE", int(ev["label_conservation"]["outer_4y"]["counts"]["CLEAN_ADVANCE"])),
        ("outer_early_breakdown_count", "evidence/label_conservation.json", "outer_4y.EARLY_BREAKDOWN", int(ev["label_conservation"]["outer_4y"]["counts"]["EARLY_BREAKDOWN"])),
        ("outer_ambiguous_count", "evidence/label_conservation.json", "outer_4y.AMBIGUOUS_SAME_BAR", int(ev["label_conservation"]["outer_4y"]["counts"]["AMBIGUOUS_SAME_BAR"])),
        ("outer_unresolved_count", "evidence/label_conservation.json", "outer_4y.UNRESOLVED_DRIFT", int(ev["label_conservation"]["outer_4y"]["counts"]["UNRESOLVED_DRIFT"])),
        ("outer_censored_count", "evidence/label_conservation.json", "outer_4y.CENSORED", int(ev["label_conservation"]["outer_4y"]["counts"]["CENSORED"])),
        ("prediction_seals_count", "evidence/prediction_seal_chain.json", "len(seals)", len(ev["prediction_seal_chain"]["seals"])),
        ("counterexamples_passed", "evidence/counterexamples.json", "passed_count", int(ev["counterexamples"]["passed_count"])),
        ("counterexamples_total", "evidence/counterexamples.json", "total_count", int(ev["counterexamples"]["total_count"])),
    ]

    entries: List[Dict[str, Any]] = []
    registered_numeric_keys: set = set()
    failures: List[str] = []

    for fname, auth_src, deriv, exp_val in specs:
        registered_numeric_keys.add(fname)
        present = fname in summary
        actual = summary.get(fname)
        strict_ok = is_strict_int(actual) and is_strict_int(exp_val) and (actual == exp_val)
        if not present:
            failures.append(f"MISSING_MIRROR:{fname}")
        elif not is_strict_int(actual):
            failures.append(f"NON_STRICT_INT_MIRROR:{fname}:{type(actual).__name__}")
        elif actual != exp_val:
            failures.append(f"VALUE_MISMATCH_MIRROR:{fname}:{actual}!={exp_val}")
        entries.append({
            "field_name": fname,
            "authoritative_source": auth_src,
            "source_sha256": source_sha_map.get(auth_src, "PENDING"),
            "derivation": deriv,
            "expected_type": "int",
            "expected_value": exp_val,
            "observed_value": actual if is_strict_int(actual) else str(actual),
            "strict_type_and_value_match": strict_ok,
        })

    # Detect ANY unregistered top-level numeric scalar escaping the registry!
    unregistered_top_scalars: List[str] = []
    for k, v in sorted(summary.items()):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if k not in registered_numeric_keys:
                unregistered_top_scalars.append(k)
    if unregistered_top_scalars:
        failures.append(f"UNREGISTERED_TOP_LEVEL_NUMERIC_SCALARS:{unregistered_top_scalars}")

    return {
        "schema_version": "D13_L2_STEP3A_NB_L3_CAL30_03_01_CLOSEOUT_V1",
        "registry_count": len(entries),
        "strict_int_guard_enabled": True,
        "duplicate_json_key_rejection_enabled": True,
        "unregistered_top_level_numeric_scalars": unregistered_top_scalars,
        "all_verified": len(failures) == 0,
        "failures": failures,
        "entries": entries,
    }
