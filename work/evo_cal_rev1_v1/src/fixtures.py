"""Deterministic pure-stdlib synthetic fixtures for LC5-EVO-D1.2.1 / CAL-REV1.

Zero real market data, zero third-party packages. Uses Python 3.9.6 random.Random(seed)
exclusively to test every calibration_v2 invariant and all 9 mandatory counterexample
groups (CE-01 through CE-09).
"""
from __future__ import annotations

import math
import pathlib
import random
from typing import Any, Callable, Dict, List, Tuple

from calibration_v2 import (
    CONFIRM_RATIO_TOL,
    FORMAL_N,
    CalibrationSpec,
    ConfirmReuseError,
    FormalLockRerunError,
    FormalLockStore,
    SeedCollisionError,
    SeedRegistry,
    calibrate_joint_bivariate,
    calibrate_scalar,
    combine_gate_and_drift_verdict,
    compute_formal_lock_key,
    derive_seed,
    evaluate_formal_env_gates,
    evaluate_formal_injection_drift,
    evaluate_marginal_only_submission,
    evaluate_null_gate_2000,
    evaluate_power_gate_2000,
    run_formal_single,
)


# =============================================================================================
# Coherent Synthetic Draw Generators (100% Pure Stdlib)
# =============================================================================================

def make_scalar_tanh_draw(scale: float = 0.030, slope: float = 1.10, sigma: float = 0.0020) -> Callable[[float, int], float]:
    """Smooth monotone scalar synthetic effect generator."""
    def _draw(theta: float, seed: int) -> float:
        rng = random.Random(seed)
        mu = scale * math.tanh(slope * float(theta))
        return mu + rng.gauss(0.0, sigma)
    return _draw


def make_scalar_formal_draw(
    scale: float = 0.030,
    slope: float = 1.10,
    sigma: float = 0.0020,
    p_nom: float = 0.88,
    p_pro: float = 0.84,
    drift_mult: float = 1.0,
) -> Callable[[Tuple[float, ...], int], Tuple[Tuple[float, ...], bool, bool]]:
    """Coherent formal draw returning ((effect,), rej_nom, rej_pro)."""
    def _draw(param_tuple: Tuple[float, ...], seed: int) -> Tuple[Tuple[float, ...], bool, bool]:
        rng = random.Random(seed)
        theta = float(param_tuple[0])
        eff = drift_mult * scale * math.tanh(slope * theta) + rng.gauss(0.0, sigma)
        u1 = rng.random()
        u2 = rng.random()
        return (eff,), (u1 < p_nom), (u2 < p_pro)
    return _draw


def make_coherent_bivariate_draw(
    sigma: float = 0.0018,
    rho: float = 0.45,
) -> Callable[[float, float, int], Tuple[float, float]]:
    """Invertible coupled 2-parameter coherent synthetic generator (same trial, correlated noise)."""
    rho_c = math.sqrt(max(0.0, 1.0 - rho * rho))

    def _draw(t0: float, t1: float, seed: int) -> Tuple[float, float]:
        rng = random.Random(seed)
        z0 = rng.gauss(0.0, 1.0)
        z1 = rng.gauss(0.0, 1.0)
        e0 = 0.030 * math.tanh(0.95 * float(t0) + 0.25 * float(t1)) + sigma * z0
        e1 = 0.030 * math.tanh(0.20 * float(t0) + 0.90 * float(t1)) + sigma * (rho * z0 + rho_c * z1)
        return e0, e1

    return _draw


def make_coherent_bivariate_formal_draw(
    sigma: float = 0.0018,
    rho: float = 0.45,
    p_nom: float = 0.89,
    p_pro: float = 0.86,
) -> Callable[[Tuple[float, ...], int], Tuple[Tuple[float, ...], bool, bool]]:
    base = make_coherent_bivariate_draw(sigma=sigma, rho=rho)

    def _draw(params: Tuple[float, ...], seed: int) -> Tuple[Tuple[float, ...], bool, bool]:
        e0, e1 = base(float(params[0]), float(params[1]), seed)
        rng = random.Random(seed ^ 0x5A5A5A5A5A5A5A5A)
        return (e0, e1), (rng.random() < p_nom), (rng.random() < p_pro)

    return _draw


def make_fixed_ratio_bivariate_draw(ratio_c0_to_c1: float = 2.5, sigma: float = 0.0015) -> Callable[[float, float, int], Tuple[float, float]]:
    """Defective coupled generator locked at a fixed 2.5:1 ratio regardless of second parameter."""
    def _draw(t0: float, t1: float, seed: int) -> Tuple[float, float]:
        rng = random.Random(seed)
        eff_drive = 0.025 * math.tanh(0.8 * float(t0) + 0.2 * float(t1))
        e0 = ratio_c0_to_c1 * eff_drive + rng.gauss(0.0, sigma)
        e1 = 1.0 * eff_drive + rng.gauss(0.0, sigma)
        return e0, e1

    return _draw


# =============================================================================================
# Main Synthetic Workflow Scenarios
# =============================================================================================

def run_main_synthetic_workflows(lock_dir: pathlib.Path) -> Dict[str, Any]:
    """Run main end-to-end scalar (standard + ladder escalation) and bivariate workflows."""
    lock_store = FormalLockStore(lock_dir)

    # 1. MAIN_SCALAR_G1: symmetric 1.000 calibration + single confirm + formal N=2,000 + read-only replay
    spec_s1 = CalibrationSpec(
        card="CAL_SYNTH_S1",
        env="SYNTH_G1_P1_delta",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="cal_rev1_main_scalar_g1_v2",
        component_names=("delta_auc",),
    )
    reg_s1 = SeedRegistry()
    cal_s1 = calibrate_scalar(spec_s1, make_scalar_tanh_draw(0.030, 1.10, 0.0020), registry=reg_s1)
    assert cal_s1["verdict"] == "READY_FOR_FORMAL"
    locked_p1 = (float(cal_s1["selected_point"]["param"]),)
    formal_s1 = run_formal_single(
        spec_s1,
        "power_delta",
        locked_p1,
        make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89, p_pro=0.72),
        lock_store,
        reg_s1,
    )
    replay_s1 = lock_store.verify_formal_replay(formal_s1["lock_key"], formal_s1["inputs_sha256"])
    seeds_s1 = reg_s1.assert_pairwise_disjoint()

    # 1b. Paired Null Control-N3_v3 formal run (N0)
    spec_n0 = CalibrationSpec(
        card="CAL_SYNTH_S1",
        env="SYNTH_G1_N0",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="cal_rev1_main_null_n0_v2",
        component_names=("delta_auc",),
    )
    reg_n0 = SeedRegistry()
    formal_n0 = run_formal_single(
        spec_n0,
        "null",
        (0.0,),
        make_scalar_formal_draw(0.0, 1.0, 0.0020, p_nom=0.045, p_pro=0.005),
        lock_store,
        reg_n0,
        enforce_injection_drift=False,
    )
    replay_n0 = lock_store.verify_formal_replay(formal_n0["lock_key"], formal_n0["inputs_sha256"])
    seeds_n0 = reg_n0.assert_pairwise_disjoint()

    # 2. MAIN_SCALAR_ESCALATE: high-enough variance that 256 -> 512 -> 1024 precision ladder escalates!
    spec_esc = CalibrationSpec(
        card="CAL_SYNTH_ESC",
        env="SYNTH_G1_HIGH_VAR",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="cal_rev1_main_escalate_v2",
        component_names=("delta_auc",),
        max_total_search_draws=65536,
        max_confirm_draws=8192,
    )
    reg_esc = SeedRegistry()
    cal_esc = calibrate_scalar(spec_esc, make_scalar_tanh_draw(0.030, 1.10, 0.0095), registry=reg_esc)
    seeds_esc = reg_esc.assert_pairwise_disjoint()
    max_rung_used = max(
        it["precision_trace"][-1]["rung_n"] for it in cal_esc["iterations"]
    )

    # 3. MAIN_JOINT_G2: coherent 2-parameter invertible bivariate calibration + confirm + formal N=2,000
    spec_j = CalibrationSpec(
        card="CAL_SYNTH_J1",
        env="SYNTH_G2_P1_2delta",
        target_vec=(0.020, 0.020),
        bounds=((0.0, 2.5), (0.0, 2.5)),
        monotone_direction=(1, 1),
        seed_root="cal_rev1_main_joint_g2_v2",
        component_names=("delta_macro_ovr_auc", "brier_skill"),
        joint_mode=True,
        coherence_certified=True,
        max_total_search_draws=65536,
        max_confirm_draws=8192,
    )
    reg_j = SeedRegistry()
    cal_j = calibrate_joint_bivariate(spec_j, make_coherent_bivariate_draw(), registry=reg_j)
    assert cal_j["verdict"] == "READY_FOR_FORMAL"
    locked_pj = tuple(float(x) for x in cal_j["selected_point"]["theta"])
    formal_j = run_formal_single(
        spec_j,
        "power_2delta",
        locked_pj,
        make_coherent_bivariate_formal_draw(p_nom=0.92, p_pro=0.87),
        lock_store,
        reg_j,
    )
    replay_j = lock_store.verify_formal_replay(formal_j["lock_key"], formal_j["inputs_sha256"])
    seeds_j = reg_j.assert_pairwise_disjoint()

    return {
        "MAIN_SCALAR_G1": {
            "calibration": cal_s1,
            "formal": formal_s1,
            "lock_replay": replay_s1,
            "seeds_audit": seeds_s1,
        },
        "MAIN_NULL_N0": {
            "formal": formal_n0,
            "lock_replay": replay_n0,
            "seeds_audit": seeds_n0,
        },
        "MAIN_SCALAR_ESCALATE": {
            "calibration": cal_esc,
            "max_precision_rung_used": max_rung_used,
            "escalated_beyond_256": bool(max_rung_used > 256),
            "seeds_audit": seeds_esc,
        },
        "MAIN_JOINT_G2": {
            "calibration": cal_j,
            "formal": formal_j,
            "lock_replay": replay_j,
            "seeds_audit": seeds_j,
        },
    }


# =============================================================================================
# All 9 Mandatory Counterexample Groups (CE-01 through CE-09, §7.5)
# =============================================================================================

def run_all_counterexamples(lock_dir: pathlib.Path) -> Dict[str, Any]:
    """Execute and audit all 9 mandatory counterexample groups."""
    results: Dict[str, Any] = {}

    # --- CE-01: All 8 Wilson 95% boundaries + missing/invalid rounds -> INVALID ---
    ce01_cases = [
        ("null_126", "null", 126, 2000, "PASS"),
        ("null_127", "null", 127, 2000, "HOLD"),
        ("null_173", "null", 173, 2000, "HOLD"),
        ("null_174", "null", 174, 2000, "FAIL"),
        ("power_1564", "power", 1564, 2000, "FAIL"),
        ("power_1565", "power", 1565, 2000, "HOLD"),
        ("power_1635", "power", 1635, 2000, "HOLD"),
        ("power_1636", "power", 1636, 2000, "PASS"),
        ("missing_rounds_1999", "power", 1700, 1999, "INVALID"),
        ("extra_rounds_2001", "null", 100, 2001, "INVALID"),
    ]
    ce01_rows = []
    for name, kind, k, n, expected in ce01_cases:
        res = evaluate_null_gate_2000(k, n) if kind == "null" else evaluate_power_gate_2000(k, n)
        ce01_rows.append(
            {
                "case": name,
                "k": k,
                "n": n,
                "expected": expected,
                "actual": res["verdict"],
                "wilson_lo": res["wilson_lo"],
                "wilson_hi": res["wilson_hi"],
                "pass": res["verdict"] == expected,
            }
        )
    results["CE-01"] = {
        "description": "Exact N=2,000 Wilson 95% 8 boundary counts + missing/extra rounds INVALID",
        "cases": ce01_rows,
        "pass": all(r["pass"] for r in ce01_rows),
    }

    # --- CE-02: Cross-stage seed collision & historical formal seed reuse blocked ---
    spec_ce02 = CalibrationSpec(
        card="CE02",
        env="CE02_ENV",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce02_root",
        forbidden_historical_seeds=(7100001,),
    )
    reg_ce02 = SeedRegistry(spec_ce02.forbidden_historical_seeds)
    s_search = reg_ce02.derive_and_register(spec_ce02, "search", 0, 0, "c0")
    cross_blocked = False
    try:
        reg_ce02.register("confirm", s_search, "forced_cross_stage_probe")
    except SeedCollisionError:
        cross_blocked = True
    hist_blocked = False
    try:
        reg_ce02.register("formal", 7100001, "forced_historical_formal_probe")
    except SeedCollisionError:
        hist_blocked = True
    # Also verify genuine derived seeds across all 3 stages are pairwise disjoint
    for stg in ("search", "confirm", "formal"):
        for d in range(1, 33):
            reg_ce02.derive_and_register(spec_ce02, stg, 0, d, "c0")
    disjoint_audit = reg_ce02.assert_pairwise_disjoint()
    results["CE-02"] = {
        "description": "Cross-stage seed collision and historical formal seed reuse blocked",
        "cross_stage_collision_blocked": cross_blocked,
        "historical_seed_reuse_blocked": hist_blocked,
        "pairwise_disjoint_verified": disjoint_audit["pairwise_disjoint"],
        "pass": bool(cross_blocked and hist_blocked and disjoint_audit["pairwise_disjoint"]),
    }

    # --- CE-03: Persistent formal lock rerun blocked (same process + simulated restart) + read-only replay ---
    ce03_lock_dir = lock_dir / "ce03_locks"
    store_a = FormalLockStore(ce03_lock_dir)
    spec_ce03 = CalibrationSpec(
        card="CE03",
        env="CE03_P1_delta",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce03_root",
    )
    reg_ce03_a = SeedRegistry()
    receipt_ce03 = run_formal_single(
        spec_ce03,
        "power_delta",
        (0.50,),
        make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.88, p_pro=0.70),
        store_a,
        reg_ce03_a,
    )
    same_proc_blocked = False
    try:
        run_formal_single(
            spec_ce03,
            "power_delta",
            (0.50,),
            make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.88, p_pro=0.70),
            store_a,
            SeedRegistry(),
        )
    except FormalLockRerunError:
        same_proc_blocked = True

    # Simulate fresh restart with a brand-new FormalLockStore pointed at the same lock directory
    store_restarted = FormalLockStore(ce03_lock_dir)
    restart_blocked = False
    try:
        run_formal_single(
            spec_ce03,
            "power_delta",
            (0.50,),
            make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.88, p_pro=0.70),
            store_restarted,
            SeedRegistry(),
        )
    except FormalLockRerunError:
        restart_blocked = True

    replay_ce03 = store_restarted.verify_formal_replay(receipt_ce03["lock_key"], receipt_ce03["inputs_sha256"])
    results["CE-03"] = {
        "description": "Persistent formal lock blocks same-process and post-restart reruns; read-only replay passes",
        "same_process_rerun_blocked": same_proc_blocked,
        "simulated_restart_rerun_blocked": restart_blocked,
        "readonly_replay_ok": replay_ce03["replay_ok"],
        "draws_executed_during_replay": replay_ce03["draws_executed_during_replay"],
        "pass": bool(
            same_proc_blocked
            and restart_blocked
            and replay_ce03["replay_ok"]
            and replay_ce03["draws_executed_during_replay"] == 0
        ),
    }

    # --- CE-04: Best-iteration retention when final iteration is worse + earliest tie-break ---
    # Construct a deterministic step/plateau response where iter 1 hits ratio=0.982 (err=0.018 > 0.015 early stop),
    # and subsequent iterations bracket into a steep cliff with larger error (e.g., 1.040 or 0.960),
    # ensuring final iteration is strictly worse than iter 1!
    def _ce04_draw(theta: float, seed: int) -> float:
        rng = random.Random(seed)
        # At lo=0.0 -> 0.005 (r=0.333); at hi=2.0 -> 0.025 (r=1.667).
        # At iter 1 mid=1.0 -> 0.015 * 0.982 = 0.01473 (err=0.018 -> does not early stop, moves lo=1.0).
        # For theta in (1.0, 2.0): jump to 0.015 * 1.045 so all later midpoints (1.5, 1.25, 1.125, ...) have err=0.045!
        if theta <= 0.01:
            base = 0.005
        elif abs(theta - 1.0) <= 1e-12:
            base = 0.015 * 0.982
        elif theta > 1.0:
            base = 0.015 * 1.045
        else:
            base = 0.015 * 0.500
        return base + rng.gauss(0.0, 1e-6)

    spec_ce04 = CalibrationSpec(
        card="CE04",
        env="CE04_BEST_ITER",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce04_root",
    )
    res_ce04 = calibrate_scalar(spec_ce04, _ce04_draw, max_iters=6)
    sel_iter = res_ce04["selected_point"]["bisection_iter"]
    fin_iter = res_ce04["final_iter_point"]["bisection_iter"]
    sel_err = res_ce04["selected_point"]["stats"]["abs_rel_err"]
    fin_err = res_ce04["final_iter_point"]["stats"]["abs_rel_err"]

    # Earliest-tie-break test: iter 1 has ratio=0.980 (err=0.020), iter 2 has ratio=1.020 (exact same err=0.020)
    def _ce04_tie_draw(theta: float, seed: int) -> float:
        if theta <= 0.01:
            return 0.005
        if abs(theta - 1.0) <= 1e-12:
            return 0.015 * 0.980
        if abs(theta - 1.5) <= 1e-12:
            return 0.015 * 1.020
        if theta > 1.5:
            return 0.025
        return 0.015 * 1.050

    spec_ce04_tie = CalibrationSpec(
        card="CE04_TIE",
        env="CE04_TIE_ENV",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce04_tie_root",
    )
    res_ce04_tie = calibrate_scalar(spec_ce04_tie, _ce04_tie_draw, max_iters=4)
    tie_kept_earliest = res_ce04_tie["selected_point"]["bisection_iter"] == 1

    results["CE-04"] = {
        "description": "Retains best earlier iteration when final iteration is worse + earliest tie-break",
        "selected_bisection_iter": sel_iter,
        "final_bisection_iter": fin_iter,
        "selected_abs_rel_err": sel_err,
        "final_abs_rel_err": fin_err,
        "best_beats_final": bool(sel_iter == 1 and fin_iter == 6 and sel_err < fin_err),
        "tie_break_kept_earliest": bool(tie_kept_earliest),
        "pass": bool(sel_iter == 1 and fin_iter == 6 and sel_err < fin_err and tie_kept_earliest),
    }

    # --- CE-05: Upper bound 0.92 unreachable HOLD + high-variance 4096 exhaustion HOLD + budget exhaustion HOLD ---
    spec_ce05_unreach = CalibrationSpec(
        card="CE05A",
        env="CE05_UNREACHABLE_092",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce05_unreach_root",
    )
    # Max effect at hi=2.0 is 0.92 * 0.015 = 0.0138 -> ratio = 0.92 (strictly unreachable!)
    res_ce05a = calibrate_scalar(
        spec_ce05_unreach,
        lambda th, s: (0.92 * 0.015 * (th / 2.0)) + random.Random(s).gauss(0.0, 0.0005),
    )
    spec_ce05_var = CalibrationSpec(
        card="CE05B",
        env="CE05_HIGH_VAR_4096",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce05_var_root",
        max_total_search_draws=32768,
    )
    # sigma = 0.040 => at n=4096, SE = 0.040/64 = 0.000625 => rel_SE = 0.0417 > 0.025!
    res_ce05b = calibrate_scalar(
        spec_ce05_var,
        lambda th, s: (0.030 * math.tanh(th)) + random.Random(s).gauss(0.0, 0.040),
    )
    spec_ce05_bud = CalibrationSpec(
        card="CE05C",
        env="CE05_BUDGET_EXHAUST",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce05_bud_root",
        max_total_search_draws=512,
    )
    res_ce05c = calibrate_scalar(
        spec_ce05_bud,
        lambda th, s: (0.030 * math.tanh(th)) + random.Random(s).gauss(0.0, 0.012),
    )
    results["CE-05"] = {
        "description": "Upper-bound 0.92 unreachable HOLD + 4096 precision exhaustion HOLD + budget exhaustion HOLD",
        "unreachable_092_verdict": res_ce05a["verdict"],
        "unreachable_092_reason": res_ce05a["reason"],
        "unreachable_092_hi_ratio": res_ce05a["precheck"]["ratio_hi"],
        "high_var_4096_verdict": res_ce05b["verdict"],
        "high_var_4096_reason": res_ce05b["reason"],
        "budget_exhaust_verdict": res_ce05c["verdict"],
        "budget_exhaust_reason": res_ce05c["reason"],
        "pass": bool(
            res_ce05a["verdict"] == "HOLD"
            and res_ce05a["reason"] == "PRECHECK_TARGET_UNREACHABLE_AT_BOUNDS"
            and res_ce05b["verdict"] == "HOLD"
            and "PRECISION_UNMET" in res_ce05b["reason"]
            and res_ce05c["verdict"] == "HOLD"
            and "BUDGET_EXHAUSTED" in res_ce05c["reason"]
        ),
    }

    # --- CE-06: Formal injection drift HOLD (low 0.013664/0.015 AND high 1.035) + NEVER masks null FAIL (174/2000) ---
    ce06_lock_dir = lock_dir / "ce06_locks"
    store_ce06 = FormalLockStore(ce06_lock_dir)

    # 6a: Low undershoot (0.013664 / 0.015 = 0.910933) with power gate PASS -> INJECTION_DRIFT_HOLD
    spec_ce06a = CalibrationSpec(
        card="CE06A", env="CE06_LOW_DRIFT", target_vec=(0.015,), bounds=((0.0, 2.0),), monotone_direction=(1,), seed_root="ce06a"
    )
    rec_ce06a = run_formal_single(
        spec_ce06a,
        "power_delta",
        (0.50,),
        lambda p, s: ((0.013664 + random.Random(s).gauss(0.0, 1e-6),), True, False),
        store_ce06,
        SeedRegistry(),
    )

    # 6b: High overshoot (r = 1.035) with power gate PASS -> INJECTION_DRIFT_HOLD
    spec_ce06b = CalibrationSpec(
        card="CE06B", env="CE06_HIGH_DRIFT", target_vec=(0.015,), bounds=((0.0, 2.0),), monotone_direction=(1,), seed_root="ce06b"
    )
    rec_ce06b = run_formal_single(
        spec_ce06b,
        "power_delta",
        (0.50,),
        lambda p, s: ((0.015 * 1.035 + random.Random(s).gauss(0.0, 1e-6),), True, False),
        store_ce06,
        SeedRegistry(),
    )

    # 6c: Null env with exact 174/2000 FP (FAIL) AND concurrent injection drift -> MUST stay FAIL!
    gates_6c = evaluate_formal_env_gates("null", 174, 10, 2000)
    drift_6c = evaluate_formal_injection_drift([0.013664], [0.015], enforce_drift=True)
    comb_6c = combine_gate_and_drift_verdict(gates_6c["raw_gate_verdict"], drift_6c)

    results["CE-06"] = {
        "description": "Formal drift HOLD for low (0.013664/0.015) and high (1.035); drift NEVER masks null 174/2000 FAIL",
        "low_drift_ratio": rec_ce06a["injection_drift"]["components"][0]["ratio"],
        "low_drift_verdict": rec_ce06a["verdict"],
        "low_drift_raw_gate": rec_ce06a["raw_gate_verdict"],
        "high_drift_ratio": rec_ce06b["injection_drift"]["components"][0]["ratio"],
        "high_drift_verdict": rec_ce06b["verdict"],
        "null_fail_with_drift_verdict": comb_6c["verdict"],
        "null_fail_with_drift_flagged": comb_6c["drift_flagged"],
        "pass": bool(
            rec_ce06a["verdict"] == "INJECTION_DRIFT_HOLD"
            and rec_ce06a["raw_gate_verdict"] == "PASS"
            and rec_ce06b["verdict"] == "INJECTION_DRIFT_HOLD"
            and comb_6c["verdict"] == "FAIL"
            and comb_6c["drift_flagged"] is True
        ),
    }

    # --- CE-07: Fixed 2.5:1 ratio bivariate AND separate marginal-only pair -> HOLD_JOINT_UNVERIFIED ---
    spec_ce07_ratio = CalibrationSpec(
        card="CE07A",
        env="CE07_FIXED_2P5_RATIO",
        target_vec=(0.020, 0.020),
        bounds=((0.0, 2.5), (0.0, 2.5)),
        monotone_direction=(1, 1),
        seed_root="ce07_ratio_root",
        component_names=("delta_macro_ovr_auc", "brier_skill"),
        joint_mode=True,
        coherence_certified=True,
        max_total_search_draws=65536,
    )
    res_ce07a = calibrate_joint_bivariate(spec_ce07_ratio, make_fixed_ratio_bivariate_draw(2.5))
    res_ce07b = evaluate_marginal_only_submission(
        {"verdict": "PASS", "ratio": 1.001},
        {"verdict": "PASS", "ratio": 0.999},
    )
    results["CE-07"] = {
        "description": "Fixed 2.5:1 ratio bivariate and separate marginal-only pair -> HOLD_JOINT_UNVERIFIED",
        "fixed_ratio_verdict": res_ce07a["verdict"],
        "fixed_ratio_reason": res_ce07a["reason"],
        "marginal_pair_verdict": res_ce07b["verdict"],
        "marginal_pair_reason": res_ce07b["reason"],
        "pass": bool(
            res_ce07a["verdict"] == "HOLD_JOINT_UNVERIFIED"
            and res_ce07b["verdict"] == "HOLD_JOINT_UNVERIFIED"
        ),
    }

    # --- CE-08: Solvable invertible coherent 2-parameter bivariate fixture -> joint PASS ---
    ce08_lock_dir = lock_dir / "ce08_locks"
    spec_ce08 = CalibrationSpec(
        card="CE08",
        env="CE08_COHERENT_BIVARIATE",
        target_vec=(0.020, 0.020),
        bounds=((0.0, 2.5), (0.0, 2.5)),
        monotone_direction=(1, 1),
        seed_root="ce08_coherent_root",
        component_names=("delta_macro_ovr_auc", "brier_skill"),
        joint_mode=True,
        coherence_certified=True,
        max_total_search_draws=65536,
    )
    reg_ce08 = SeedRegistry()
    res_ce08_cal = calibrate_joint_bivariate(spec_ce08, make_coherent_bivariate_draw(), registry=reg_ce08)
    locked_ce08 = tuple(float(x) for x in res_ce08_cal["selected_point"]["theta"])
    res_ce08_formal = run_formal_single(
        spec_ce08,
        "power_2delta",
        locked_ce08,
        make_coherent_bivariate_formal_draw(p_nom=0.92, p_pro=0.88),
        FormalLockStore(ce08_lock_dir),
        reg_ce08,
    )
    seeds_ce08 = reg_ce08.assert_pairwise_disjoint()
    results["CE-08"] = {
        "description": "Invertible coherent 2-parameter bivariate fixture attains simultaneous joint PASS",
        "calibration_verdict": res_ce08_cal["verdict"],
        "confirm_max_abs_rel_err": res_ce08_cal["confirm"]["max_abs_rel_err"],
        "confirm_max_rel_se": res_ce08_cal["confirm"]["max_rel_se"],
        "formal_verdict": res_ce08_formal["verdict"],
        "formal_max_abs_rel_err": res_ce08_formal["injection_drift"]["max_abs_rel_err"],
        "pairwise_disjoint": seeds_ce08["pairwise_disjoint"],
        "pass": bool(
            res_ce08_cal["verdict"] == "READY_FOR_FORMAL"
            and res_ce08_formal["verdict"] == "PASS"
            and seeds_ce08["pairwise_disjoint"]
        ),
    }

    # --- CE-09: Exact injection r = 1.000 with low power (1,552 / 2,000) -> strict FAIL ---
    ce09_lock_dir = lock_dir / "ce09_locks"
    spec_ce09 = CalibrationSpec(
        card="CE09",
        env="CE09_EXACT_INJ_LOW_POWER",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce09_root",
    )
    ce09_counter = {"idx": 0}

    def _ce09_formal_draw(params: Tuple[float, ...], seed: int) -> Tuple[Tuple[float, ...], bool, bool]:
        idx = ce09_counter["idx"]
        ce09_counter["idx"] = idx + 1
        rej = idx < 1552
        return (0.015,), rej, False

    rec_ce09 = run_formal_single(
        spec_ce09,
        "power_delta",
        (0.50,),
        _ce09_formal_draw,
        FormalLockStore(ce09_lock_dir),
        SeedRegistry(),
    )
    results["CE-09"] = {
        "description": "Exact injection r=1.000 with low power 1,552/2,000 -> strict FAIL",
        "nominal_reject_count": rec_ce09["nominal_reject_count"],
        "formal_ratio": rec_ce09["injection_drift"]["components"][0]["ratio"],
        "drift_ok": rec_ce09["injection_drift"]["drift_ok"],
        "verdict": rec_ce09["verdict"],
        "pass": bool(
            rec_ce09["nominal_reject_count"] == 1552
            and rec_ce09["injection_drift"]["drift_ok"] is True
            and rec_ce09["verdict"] == "FAIL"
        ),
    }

    return results
