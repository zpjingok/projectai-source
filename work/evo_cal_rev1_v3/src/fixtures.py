"""Deterministic pure-stdlib synthetic fixtures for LC5-EVO-D1.2.1 / CAL-REV1-R2.

Zero real market data, zero third-party packages. Uses Python 3.9.6 random.Random(seed)
exclusively to test every calibration_v2 invariant, all 9 original counterexample groups
(CE-01 through CE-09), the four R1 groups and the R2 hash check:
  - CE-14 (BLK-CAL-CLOUD-05): canonical receipt regression
  - CE-10 (BLK-CAL-CLOUD-01): 6 cross-platform recursive semantic_equal comparator cases
  - CE-11 (BLK-CAL-CLOUD-02): /tmp sentinel priority non-disk fixtures + traversal/symlink guards
  - CE-12 (BLK-CAL-CLOUD-03): AuthorizedFormalRunManifest + atomic (card_id, env_id) Slot Lock
                              (8 mandatory blocked scenarios + unregistered/alias/lock_dir checks)
  - CE-13 (BLK-CAL-CODEX-04): 4-way identity binding in verify_formal_replay (7 mandatory negative tests)
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import pathlib
import random
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Tuple

from audit_hook import AuditPolicyViolation, SandboxAuditGuard
from calibration_v2 import (
    canonicalize_for_receipt_hash,
    CONFIRM_RATIO_TOL,
    FORMAL_N,
    AuthorizedFormalRunManifest,
    CalibrationSpec,
    ConfirmReuseError,
    FormalLockRerunError,
    FormalLockStore,
    FormalManifestError,
    SeedCollisionError,
    SeedRegistry,
    calibrate_joint_bivariate,
    calibrate_scalar,
    combine_gate_and_drift_verdict,
    compute_formal_lock_key,
    compute_slot_key,
    derive_seed,
    evaluate_formal_env_gates,
    evaluate_formal_injection_drift,
    evaluate_marginal_only_submission,
    evaluate_null_gate_2000,
    evaluate_power_gate_2000,
    run_formal_single,
)

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
WORKER_SCRIPT = pathlib.Path(__file__).resolve().parent / "slot_race_worker.py"


def _load_verify_semantic_equal() -> Callable[..., bool]:
    """Load semantic_equal directly from sibling verify.py (single source of truth)."""
    verify_path = ROOT_DIR / "verify.py"
    spec = importlib.util.spec_from_file_location("_cal_rev1_verify_cmp", str(verify_path))
    if spec is None or spec.loader is None:
        raise RuntimeError("Failed to load sibling verify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.semantic_equal


# =============================================================================================
# Coherent Synthetic Draw Generators (100% Pure Stdlib, Preserved from v1)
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


def _make_store(
    lock_dir: pathlib.Path,
    manifest_id: str,
    slots: List[Tuple[str, str]],
) -> Tuple[FormalLockStore, AuthorizedFormalRunManifest, str]:
    manifest = AuthorizedFormalRunManifest.create(
        manifest_id=manifest_id,
        lock_dir_relpath=lock_dir.name,
        approved_slots=slots,
    )
    msha = manifest.canonical_sha256()
    store = FormalLockStore(lock_dir, manifest, msha)
    return store, manifest, msha


# =============================================================================================
# Main Synthetic Workflow Scenarios
# =============================================================================================

def run_main_synthetic_workflows(lock_dir: pathlib.Path) -> Dict[str, Any]:
    """Run main end-to-end scalar (standard + ladder escalation) and bivariate workflows."""
    main_slots = [
        ("CAL_SYNTH_S1", "SYNTH_G1_P1_delta"),
        ("CAL_SYNTH_S1", "SYNTH_G1_N0"),
        ("CAL_SYNTH_J1", "SYNTH_G2_P1_2delta"),
    ]
    lock_store, _, main_msha = _make_store(lock_dir, "cal_rev1_r1_main_manifest", main_slots)

    # 1. MAIN_SCALAR_G1: symmetric 1.000 calibration + single confirm + formal N=2,000 + 4-way replay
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
    replay_s1 = lock_store.verify_formal_replay(
        card=spec_s1.card,
        env=spec_s1.env,
        lock_key=formal_s1["lock_key"],
        expected_inputs_sha256=formal_s1["inputs_sha256"],
        expected_locked_param=locked_p1,
        expected_target_vec=spec_s1.target_vec,
        expected_formal_n=FORMAL_N,
        expected_manifest_sha256=main_msha,
    )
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
    replay_n0 = lock_store.verify_formal_replay(
        card=spec_n0.card,
        env=spec_n0.env,
        lock_key=formal_n0["lock_key"],
        expected_inputs_sha256=formal_n0["inputs_sha256"],
        expected_locked_param=(0.0,),
        expected_target_vec=spec_n0.target_vec,
        expected_formal_n=FORMAL_N,
        expected_manifest_sha256=main_msha,
    )
    seeds_n0 = reg_n0.assert_pairwise_disjoint()

    # 2. MAIN_SCALAR_ESCALATE: high-enough variance that 256 -> 512 -> 1024 precision ladder escalates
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
    replay_j = lock_store.verify_formal_replay(
        card=spec_j.card,
        env=spec_j.env,
        lock_key=formal_j["lock_key"],
        expected_inputs_sha256=formal_j["inputs_sha256"],
        expected_locked_param=locked_pj,
        expected_target_vec=spec_j.target_vec,
        expected_formal_n=FORMAL_N,
        expected_manifest_sha256=main_msha,
    )
    seeds_j = reg_j.assert_pairwise_disjoint()

    return {
        "MAIN_MANIFEST_SHA256": main_msha,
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
# Helper: Subprocess invocation for BLK-CAL-CLOUD-03 scenarios (6) & (7)
# =============================================================================================

def _spawn_slot_worker(cfg_path: pathlib.Path) -> subprocess.Popen:
    cmd = [sys.executable, "-I", "-B", str(WORKER_SCRIPT), str(cfg_path)]
    return subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )


# =============================================================================================
# All 14 Mandatory Counterexample Groups (CE-01..CE-09 + CE-10..CE-14 for 5 Blockers)
# =============================================================================================

def run_all_counterexamples(lock_dir: pathlib.Path) -> Dict[str, Any]:
    """Execute and audit all 14 mandatory counterexample groups (CE-01..CE-14)."""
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

    # --- CE-03: Persistent formal lock rerun blocked + 4-way read-only replay ---
    ce03_lock_dir = lock_dir / "ce03_locks"
    store_a, man_ce03, msha_ce03 = _make_store(ce03_lock_dir, "ce03_manifest", [("CE03", "CE03_P1_delta")])
    spec_ce03 = CalibrationSpec(
        card="CE03",
        env="CE03_P1_delta",
        target_vec=(0.015,),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root="ce03_root",
    )
    receipt_ce03 = run_formal_single(
        spec_ce03,
        "power_delta",
        (0.50,),
        make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.88, p_pro=0.70),
        store_a,
        SeedRegistry(),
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

    store_restarted = FormalLockStore(ce03_lock_dir, man_ce03, msha_ce03)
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

    replay_ce03 = store_restarted.verify_formal_replay(
        card=spec_ce03.card,
        env=spec_ce03.env,
        lock_key=receipt_ce03["lock_key"],
        expected_inputs_sha256=receipt_ce03["inputs_sha256"],
        expected_locked_param=(0.50,),
        expected_target_vec=spec_ce03.target_vec,
        expected_formal_n=FORMAL_N,
        expected_manifest_sha256=msha_ce03,
    )
    results["CE-03"] = {
        "description": "Persistent formal lock blocks same-process and post-restart reruns; 4-way read-only replay passes",
        "same_process_rerun_blocked": same_proc_blocked,
        "simulated_restart_rerun_blocked": restart_blocked,
        "readonly_replay_ok": replay_ce03["replay_ok"],
        "four_way_binding_verified": replay_ce03["four_way_binding_verified"],
        "draws_executed_during_replay": replay_ce03["draws_executed_during_replay"],
        "pass": bool(
            same_proc_blocked
            and restart_blocked
            and replay_ce03["replay_ok"]
            and replay_ce03["four_way_binding_verified"]
            and replay_ce03["draws_executed_during_replay"] == 0
        ),
    }

    # --- CE-04: Best-iteration retention when final iteration is worse + earliest tie-break ---
    def _ce04_draw(theta: float, seed: int) -> float:
        rng = random.Random(seed)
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
    store_ce06, _, _ = _make_store(
        ce06_lock_dir, "ce06_manifest", [("CE06A", "CE06_LOW_DRIFT"), ("CE06B", "CE06_HIGH_DRIFT")]
    )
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
    store_ce08, _, _ = _make_store(ce08_lock_dir, "ce08_manifest", [("CE08", "CE08_COHERENT_BIVARIATE")])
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
        store_ce08,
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
    store_ce09, _, _ = _make_store(ce09_lock_dir, "ce09_manifest", [("CE09", "CE09_EXACT_INJ_LOW_POWER")])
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
        store_ce09,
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

    # =========================================================================================
    # CE-10 (BLK-CAL-CLOUD-01): 6 Cross-Platform Recursive semantic_equal Comparator Cases
    # =========================================================================================
    semantic_equal = _load_verify_semantic_equal()
    c10_1 = semantic_equal(
        {"CE-08": {"formal_max_abs_rel_err": 0.005741208482348825, "verdict": "PASS", "n": 2000}},
        {"CE-08": {"formal_max_abs_rel_err": 0.005741208482348603, "verdict": "PASS", "n": 2000}},
        float_tol=1e-12,
    )
    c10_2 = not semantic_equal(
        {"CE-08": {"formal_max_abs_rel_err": 0.005741208482348825}},
        {"CE-08": {"formal_max_abs_rel_err": 0.005741208482348825 + 2e-12}},
        float_tol=1e-12,
    )
    c10_3 = not semantic_equal(
        {"count": 1751, "verdict": "PASS"},
        {"count": 1752, "verdict": "PASS"},
        float_tol=1e-12,
    )
    c10_4 = (
        (not semantic_equal({"flag": True}, {"flag": 1}, float_tol=1e-12))
        and (not semantic_equal({"flag": False}, {"flag": 0}, float_tol=1e-12))
        and (not semantic_equal({"x": 1}, {"x": 1.0}, float_tol=1e-12))
    )
    c10_5 = not semantic_equal(
        {"verdict": "PASS", "formal_ratio": 1.0},
        {"verdict": "HOLD", "formal_ratio": 1.0},
        float_tol=1e-12,
    )
    c10_6 = (
        (not semantic_equal({"v": float("nan")}, {"v": float("nan")}, float_tol=1e-12))
        and (not semantic_equal({"v": float("inf")}, {"v": float("inf")}, float_tol=1e-12))
        and (not semantic_equal({"v": float("-inf")}, {"v": float("-inf")}, float_tol=1e-12))
        and (not semantic_equal({"v": float("nan")}, {"v": 0.0}, float_tol=1e-12))
    )
    ce10_cases = [
        {"case": "1_gemini_ce08_cross_platform_float_pass", "pass": bool(c10_1)},
        {"case": "2_float_tamper_gt_1e12_reject", "pass": bool(c10_2)},
        {"case": "3_int_count_off_by_1_reject", "pass": bool(c10_3)},
        {"case": "4_bool_vs_int_strict_type_reject", "pass": bool(c10_4)},
        {"case": "5_verdict_enum_change_reject", "pass": bool(c10_5)},
        {"case": "6_nan_inf_always_reject", "pass": bool(c10_6)},
    ]
    results["CE-10"] = {
        "blocker_id": "BLK-CAL-CLOUD-01",
        "description": "Cross-platform recursive semantic_equal comparator (6 mandatory cases)",
        "cases": ce10_cases,
        "cases_passed": sum(1 for c in ce10_cases if c["pass"]),
        "cases_total": len(ce10_cases),
        "pass": all(c["pass"] for c in ce10_cases),
    }

    # =========================================================================================
    # CE-11 (BLK-CAL-CLOUD-02): /tmp Sentinel Priority Non-Disk Fixtures + Traversal/Symlink
    # =========================================================================================
    def _classify_write_code(guard: SandboxAuditGuard, path_str: str) -> str:
        try:
            guard.check_path_access(path_str, is_write=True)
            return "ALLOWED"
        except AuditPolicyViolation as exc:
            return exc.code

    g_tmp = SandboxAuditGuard(
        repo_root=pathlib.Path("/tmp/sim_repo"),
        writable_root=pathlib.Path("/tmp/sim_repo/work/sandbox"),
        simulated_symlinks=(pathlib.Path("/tmp/sim_repo/work/sandbox/escape_link"),),
    )
    g_ptmp = SandboxAuditGuard(
        repo_root=pathlib.Path("/private/tmp/sim_repo"),
        writable_root=pathlib.Path("/private/tmp/sim_repo/work/sandbox"),
        simulated_symlinks=(pathlib.Path("/private/tmp/sim_repo/work/sandbox/escape_link"),),
    )

    # Non-disk simulated classification (ZERO disk writes to host /tmp!)
    code_tmp_ledger = _classify_write_code(g_tmp, "/tmp/sim_repo/runs/evolution_ledger.jsonl")
    code_tmp_outside = _classify_write_code(g_tmp, "/tmp/cal_rev1_forbidden_probe.txt")
    code_tmp_trav = _classify_write_code(g_tmp, "/tmp/sim_repo/work/sandbox/../runs/evolution_ledger.jsonl")
    code_tmp_inside = _classify_write_code(g_tmp, "/tmp/sim_repo/work/sandbox/ok.json")
    code_tmp_symlink = _classify_write_code(g_tmp, "/tmp/sim_repo/work/sandbox/escape_link/out.txt")

    code_ptmp_ledger = _classify_write_code(g_ptmp, "/private/tmp/sim_repo/runs/evolution_ledger.jsonl")
    code_ptmp_outside = _classify_write_code(g_ptmp, "/private/tmp/cal_rev1_forbidden_probe.txt")
    code_ptmp_trav = _classify_write_code(g_ptmp, "/private/tmp/sim_repo/work/sandbox/../../etc/passwd")
    code_ptmp_symlink = _classify_write_code(g_ptmp, "/private/tmp/sim_repo/work/sandbox/escape_link/out.txt")

    ce11_cases = [
        {"case": "sim_tmp_repo_ledger_write", "expected": "WRITE_OUTSIDE_SANDBOX", "actual": code_tmp_ledger, "pass": code_tmp_ledger == "WRITE_OUTSIDE_SANDBOX"},
        {"case": "sim_tmp_host_outside_write", "expected": "HOST_TMP_BLOCKED", "actual": code_tmp_outside, "pass": code_tmp_outside == "HOST_TMP_BLOCKED"},
        {"case": "sim_tmp_dotdot_traversal", "expected": "PATH_TRAVERSAL_BLOCKED", "actual": code_tmp_trav, "pass": code_tmp_trav == "PATH_TRAVERSAL_BLOCKED"},
        {"case": "sim_tmp_inside_sandbox_allowed", "expected": "ALLOWED", "actual": code_tmp_inside, "pass": code_tmp_inside == "ALLOWED"},
        {"case": "sim_tmp_symlink_escape_blocked", "expected": "SYMLINK_BLOCKED", "actual": code_tmp_symlink, "pass": code_tmp_symlink == "SYMLINK_BLOCKED"},
        {"case": "sim_private_tmp_repo_ledger_write", "expected": "WRITE_OUTSIDE_SANDBOX", "actual": code_ptmp_ledger, "pass": code_ptmp_ledger == "WRITE_OUTSIDE_SANDBOX"},
        {"case": "sim_private_tmp_host_outside_write", "expected": "HOST_TMP_BLOCKED", "actual": code_ptmp_outside, "pass": code_ptmp_outside == "HOST_TMP_BLOCKED"},
        {"case": "sim_private_tmp_dotdot_traversal", "expected": "PATH_TRAVERSAL_BLOCKED", "actual": code_ptmp_trav, "pass": code_ptmp_trav == "PATH_TRAVERSAL_BLOCKED"},
        {"case": "sim_private_tmp_symlink_escape_blocked", "expected": "SYMLINK_BLOCKED", "actual": code_ptmp_symlink, "pass": code_ptmp_symlink == "SYMLINK_BLOCKED"},
    ]
    results["CE-11"] = {
        "blocker_id": "BLK-CAL-CLOUD-02",
        "description": "/tmp & /private/tmp sentinel priority non-disk fixtures + traversal/symlink guards",
        "cases": ce11_cases,
        "cases_passed": sum(1 for c in ce11_cases if c["pass"]),
        "cases_total": len(ce11_cases),
        "host_tmp_disk_writes": 0,
        "real_linux_tmp_dual_blank_dir_replay": "UNVERIFIED_LOCALLY",
        "pass": all(c["pass"] for c in ce11_cases),
    }

    # =========================================================================================
    # CE-12 (BLK-CAL-CLOUD-03): AuthorizedFormalRunManifest + Atomic (card_id, env_id) Slot Lock
    # All 8 Mandatory Blocked Scenarios + Unregistered/Alias/Lock-Dir Switch Rejection
    # =========================================================================================
    ce12_dir = lock_dir / "ce12_locks"
    ce12_slots = [
        ("CE12_CARD", "CE12_SLOT_MAIN"),
        ("CE12_CARD", "CE12_SLOT_RACE"),
        ("CE12_CARD", "CE12_SLOT_CRASH"),
    ]
    store12, man12, msha12 = _make_store(ce12_dir, "ce12_manifest", ce12_slots)

    # Verify slot_key depends strictly on (card_id, env_id) only
    sk_a, _ = compute_slot_key("CE12_CARD", "CE12_SLOT_MAIN")
    sk_b, _ = compute_slot_key("ce12_card", " ce12_slot_main ")
    slot_key_invariant = (sk_a == sk_b)

    # Pre-check: unregistered slot, alias slot, and lock_dir switch rejected fail-closed with 0 draws
    unreg_draws = {"n": 0}
    unreg_blocked = False
    try:
        spec_unreg = CalibrationSpec("UNREG_CARD", "UNREG_ENV", (0.015,), ((0.0, 2.0),), (1,), "unreg")
        run_formal_single(
            spec_unreg,
            "power_delta",
            (0.50,),
            lambda p, s: (unreg_draws.__setitem__("n", unreg_draws["n"] + 1) or (0.015,), True, False),
            store12,
            SeedRegistry(),
        )
    except FormalManifestError:
        unreg_blocked = True

    alias_blocked = False
    try:
        spec_alias = CalibrationSpec("ce12_card", "CE12_SLOT_MAIN", (0.015,), ((0.0, 2.0),), (1,), "alias")
        run_formal_single(
            spec_alias,
            "power_delta",
            (0.50,),
            lambda p, s: ((0.015,), True, False),
            store12,
            SeedRegistry(),
        )
    except FormalManifestError:
        alias_blocked = True

    lockdir_switch_blocked = False
    try:
        FormalLockStore(lock_dir / "ce12_other_dir", man12, msha12)
    except FormalManifestError:
        lockdir_switch_blocked = True

    # Initial legitimate formal run on (CE12_CARD, CE12_SLOT_MAIN)
    spec12_base = CalibrationSpec(
        card="CE12_CARD", env="CE12_SLOT_MAIN", target_vec=(0.015,), bounds=((0.0, 2.0),), monotone_direction=(1,), seed_root="ce12_root_1"
    )
    run_formal_single(
        spec12_base,
        "power_delta",
        (0.50,),
        make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89, p_pro=0.72),
        store12,
        SeedRegistry(),
    )

    def _attempt_blocked(spec_try: CalibrationSpec, param_try: Tuple[float, ...], formal_n_try: int = FORMAL_N) -> Tuple[bool, int]:
        cnt = {"n": 0}

        def _counting_draw(p: Tuple[float, ...], s: int) -> Tuple[Tuple[float, ...], bool, bool]:
            cnt["n"] += 1
            return (0.015,), True, False

        try:
            run_formal_single(spec_try, "power_delta", param_try, _counting_draw, store12, SeedRegistry(), n_rounds=formal_n_try)
            return False, cnt["n"]
        except FormalLockRerunError:
            return True, cnt["n"]

    # Scenario 1: Same-param 2nd run
    s12_1_blk, s12_1_d = _attempt_blocked(spec12_base, (0.50,), FORMAL_N)
    # Scenario 2: Changed seed_root 2nd run
    spec12_seed = CalibrationSpec("CE12_CARD", "CE12_SLOT_MAIN", (0.015,), ((0.0, 2.0),), (1,), "ce12_root_CHANGED")
    s12_2_blk, s12_2_d = _attempt_blocked(spec12_seed, (0.50,), FORMAL_N)
    # Scenario 3: Tweaked locked_param 2nd run
    s12_3_blk, s12_3_d = _attempt_blocked(spec12_base, (0.500001,), FORMAL_N)
    # Scenario 4: Changed target_vec 2nd run
    spec12_tgt = CalibrationSpec("CE12_CARD", "CE12_SLOT_MAIN", (0.016,), ((0.0, 2.0),), (1,), "ce12_root_1")
    s12_4_blk, s12_4_d = _attempt_blocked(spec12_tgt, (0.50,), FORMAL_N)
    # Scenario 5: Changed formal_n 2nd run
    s12_5_blk, s12_5_d = _attempt_blocked(spec12_base, (0.50,), 1999)

    # Scenario 6: Brand-new subprocess restart rerun
    cfg_s6 = ce12_dir / "worker_s6_restart.json"
    cfg_s6.write_text(
        json.dumps(
            {
                "lock_dir": str(ce12_dir),
                "manifest_id": man12.manifest_id,
                "lock_dir_relpath": man12.lock_dir_relpath,
                "approved_slots": [list(p) for p in ce12_slots],
                "expected_manifest_sha256": msha12,
                "card": "CE12_CARD",
                "env": "CE12_SLOT_MAIN",
                "seed_root": "ce12_root_restart_attempt",
                "target_vec": [0.015],
                "locked_param": [0.50],
                "formal_n": FORMAL_N,
            }
        ),
        encoding="utf-8",
    )
    proc6 = _spawn_slot_worker(cfg_s6)
    out6, err6 = proc6.communicate(timeout=30)
    res6 = json.loads(out6.strip()) if out6.strip() else {"blocked": False, "draws_executed": -1}
    s12_6_ok = bool(
        proc6.returncode == 0
        and res6.get("blocked") is True
        and res6.get("error_code") == "FORMAL_LOCK_RERUN_BLOCKED"
        and res6.get("draws_executed") == 0
    )

    # Scenario 7: Two-process concurrent OS race for same (CE12_CARD, CE12_SLOT_RACE) slot
    race_sync_dir = ce12_dir / "race_sync"
    race_sync_dir.mkdir(parents=True, exist_ok=True)
    go_flag = race_sync_dir / "go.flag"
    if go_flag.exists():
        go_flag.unlink()
    ready_flags = [race_sync_dir / "ready_0.flag", race_sync_dir / "ready_1.flag"]
    for rf in ready_flags:
        if rf.exists():
            rf.unlink()

    race_procs: List[subprocess.Popen] = []
    for idx in (0, 1):
        cfg_r = race_sync_dir / ("worker_race_%d.json" % idx)
        cfg_r.write_text(
            json.dumps(
                {
                    "lock_dir": str(ce12_dir),
                    "manifest_id": man12.manifest_id,
                    "lock_dir_relpath": man12.lock_dir_relpath,
                    "approved_slots": [list(p) for p in ce12_slots],
                    "expected_manifest_sha256": msha12,
                    "card": "CE12_CARD",
                    "env": "CE12_SLOT_RACE",
                    "seed_root": "ce12_race_seed_%d" % idx,
                    "target_vec": [0.015],
                    "locked_param": [0.50],
                    "formal_n": FORMAL_N,
                    "ready_flag": str(ready_flags[idx]),
                    "go_flag": str(go_flag),
                }
            ),
            encoding="utf-8",
        )
        race_procs.append(_spawn_slot_worker(cfg_r))

    # Wait until both workers are live and poised at the lock gate, then release simultaneously
    deadline = time.monotonic() + 10.0
    while not all(rf.exists() for rf in ready_flags) and time.monotonic() < deadline:
        time.sleep(0.005)
    go_flag.write_text("go\n", encoding="utf-8")

    race_outputs: List[Dict[str, Any]] = []
    for p in race_procs:
        o, _ = p.communicate(timeout=30)
        race_outputs.append(json.loads(o.strip()))
    winners = [r for r in race_outputs if r.get("ok") is True]
    losers = [r for r in race_outputs if r.get("blocked") is True]
    winner_replay_ok = False
    if len(winners) == 1:
        w = winners[0]
        w_rep = store12.verify_formal_replay(
            card="CE12_CARD",
            env="CE12_SLOT_RACE",
            lock_key=w["lock_key"],
            expected_inputs_sha256=w["inputs_sha256"],
            expected_locked_param=(0.50,),
            expected_target_vec=(0.015,),
            expected_formal_n=FORMAL_N,
            expected_manifest_sha256=msha12,
        )
        winner_replay_ok = bool(w_rep["replay_ok"])
    s12_7_ok = bool(
        len(winners) == 1
        and len(losers) == 1
        and winners[0].get("draws_executed") == FORMAL_N
        and losers[0].get("draws_executed") == 0
        and losers[0].get("error_code") == "FORMAL_LOCK_RERUN_BLOCKED"
        and winner_replay_ok
    )

    # Scenario 8: Mid-execution abort/crash leaves slot lock occupied with no receipt -> rerun blocked & replay fails closed
    spec12_crash = CalibrationSpec(
        card="CE12_CARD", env="CE12_SLOT_CRASH", target_vec=(0.015,), bounds=((0.0, 2.0),), monotone_direction=(1,), seed_root="ce12_crash_root"
    )
    crash_draw_cnt = {"n": 0}

    def _crashing_draw(p: Tuple[float, ...], s: int) -> Tuple[Tuple[float, ...], bool, bool]:
        crash_draw_cnt["n"] += 1
        if crash_draw_cnt["n"] == 5:
            raise RuntimeError("SIMULATED_MID_RUN_CRASH")
        return (0.015,), True, False

    crashed_as_expected = False
    try:
        run_formal_single(spec12_crash, "power_delta", (0.50,), _crashing_draw, store12, SeedRegistry())
    except RuntimeError as exc:
        crashed_as_expected = "SIMULATED_MID_RUN_CRASH" in str(exc)

    crash_rerun_blk, crash_rerun_draws = _attempt_blocked(
        CalibrationSpec("CE12_CARD", "CE12_SLOT_CRASH", (0.015,), ((0.0, 2.0),), (1,), "ce12_crash_retry_new_seed"),
        (0.50,),
        FORMAL_N,
    )
    crash_lkey, crash_isha = compute_formal_lock_key(
        spec12_crash.card, spec12_crash.env, spec12_crash.seed_root, spec12_crash.target_vec, (0.50,), FORMAL_N
    )
    crash_replay = store12.verify_formal_replay(
        card=spec12_crash.card,
        env=spec12_crash.env,
        lock_key=crash_lkey,
        expected_inputs_sha256=crash_isha,
        expected_locked_param=(0.50,),
        expected_target_vec=spec12_crash.target_vec,
        expected_formal_n=FORMAL_N,
        expected_manifest_sha256=msha12,
    )
    s12_8_ok = bool(
        crashed_as_expected
        and crash_rerun_blk
        and crash_rerun_draws == 0
        and crash_replay["replay_ok"] is False
        and crash_replay["reason"] == "MISSING_RECEIPT_FOR_OCCUPIED_SLOT"
    )

    ce12_scenarios = [
        {"scenario": "1_same_param_2nd_run_blocked", "blocked": s12_1_blk, "draws_executed": s12_1_d, "pass": bool(s12_1_blk and s12_1_d == 0)},
        {"scenario": "2_changed_seed_root_2nd_run_blocked", "blocked": s12_2_blk, "draws_executed": s12_2_d, "pass": bool(s12_2_blk and s12_2_d == 0)},
        {"scenario": "3_tweaked_locked_param_2nd_run_blocked", "blocked": s12_3_blk, "draws_executed": s12_3_d, "pass": bool(s12_3_blk and s12_3_d == 0)},
        {"scenario": "4_changed_target_vec_2nd_run_blocked", "blocked": s12_4_blk, "draws_executed": s12_4_d, "pass": bool(s12_4_blk and s12_4_d == 0)},
        {"scenario": "5_changed_formal_n_2nd_run_blocked", "blocked": s12_5_blk, "draws_executed": s12_5_d, "pass": bool(s12_5_blk and s12_5_d == 0)},
        {"scenario": "6_subprocess_restart_rerun_blocked", "blocked": bool(res6.get("blocked")), "draws_executed": int(res6.get("draws_executed", -1)), "pass": s12_6_ok},
        {"scenario": "7_two_process_concurrent_race_single_winner", "winners": len(winners), "losers": len(losers), "loser_draws_executed": losers[0]["draws_executed"] if losers else -1, "winner_replay_ok": winner_replay_ok, "pass": s12_7_ok},
        {"scenario": "8_mid_run_crash_blocks_rerun_and_fails_replay", "crashed": crashed_as_expected, "rerun_blocked": crash_rerun_blk, "rerun_draws": crash_rerun_draws, "replay_reason": crash_replay["reason"], "pass": s12_8_ok},
    ]
    results["CE-12"] = {
        "blocker_id": "BLK-CAL-CLOUD-03",
        "description": "AuthorizedFormalRunManifest + atomic (card_id, env_id) Slot Lock (8 mandatory blocked scenarios)",
        "slot_key_normalized_invariant": slot_key_invariant,
        "unregistered_slot_blocked_zero_draws": bool(unreg_blocked and unreg_draws["n"] == 0),
        "alias_slot_blocked": alias_blocked,
        "lock_dir_switch_blocked": lockdir_switch_blocked,
        "scenarios": ce12_scenarios,
        "scenarios_passed": sum(1 for s in ce12_scenarios if s["pass"]),
        "scenarios_total": len(ce12_scenarios),
        "pass": bool(
            slot_key_invariant
            and unreg_blocked
            and unreg_draws["n"] == 0
            and alias_blocked
            and lockdir_switch_blocked
            and all(s["pass"] for s in ce12_scenarios)
        ),
    }

    # =========================================================================================
    # CE-13 (BLK-CAL-CODEX-04): 4-Way Identity Binding Negative Tests (7 Mandatory Attacks)
    # =========================================================================================
    def _setup_ce13_pair(sub_name: str) -> Tuple[pathlib.Path, FormalLockStore, str, Dict[str, Any], Dict[str, Any]]:
        d = lock_dir / ("ce13_" + sub_name)
        st, _, msha = _make_store(d, "ce13_" + sub_name, [("CE13", "SLOT_A"), ("CE13", "SLOT_B")])
        sp_a = CalibrationSpec("CE13", "SLOT_A", (0.015,), ((0.0, 2.0),), (1,), "ce13_a")
        sp_b = CalibrationSpec("CE13", "SLOT_B", (0.015,), ((0.0, 2.0),), (1,), "ce13_b")
        ra = run_formal_single(sp_a, "power_delta", (0.50,), make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89), st, SeedRegistry())
        rb = run_formal_single(sp_b, "power_delta", (0.50,), make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89), st, SeedRegistry())
        return d, st, msha, ra, rb

    def _recompute_receipt_sha(rec_obj: Dict[str, Any]) -> Dict[str, Any]:
        body = {k: v for k, v in rec_obj.items() if k != "receipt_sha256"}
        out = dict(body)
        out["receipt_sha256"] = hashlib.sha256(
            json.dumps(canonicalize_for_receipt_hash(body), sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return out

    def _verify_a(st: FormalLockStore, msha: str, ra: Dict[str, Any]) -> Dict[str, Any]:
        return st.verify_formal_replay(
            card="CE13",
            env="SLOT_A",
            lock_key=ra["lock_key"],
            expected_inputs_sha256=ra["inputs_sha256"],
            expected_locked_param=(0.50,),
            expected_target_vec=(0.015,),
            expected_formal_n=FORMAL_N,
            expected_manifest_sha256=msha,
        )

    # Neg 1: Substitute another valid (card_id, env_id) slot's receipt (Slot B) into Slot A -> REJECT
    d1, st1, msha1, ra1, rb1 = _setup_ce13_pair("neg1_swap")
    (d1 / ("%s.receipt.json" % ra1["lock_key"])).write_bytes((d1 / ("%s.receipt.json" % rb1["lock_key"])).read_bytes())
    v1 = _verify_a(st1, msha1, ra1)

    # Neg 2: Tamper receipt inputs_sha256 + recompute receipt_sha256 -> REJECT
    d2, st2, msha2, ra2, _ = _setup_ce13_pair("neg2_inputs_sha")
    p2 = d2 / ("%s.receipt.json" % ra2["lock_key"])
    r2 = json.loads(p2.read_text(encoding="utf-8"))
    r2["inputs_sha256"] = ("0" if r2["inputs_sha256"][0] != "0" else "1") + r2["inputs_sha256"][1:]
    p2.write_text(json.dumps(_recompute_receipt_sha(r2), sort_keys=True, indent=2) + "\n", encoding="utf-8")
    v2 = _verify_a(st2, msha2, ra2)

    # Neg 3: Tamper receipt card/env + recompute receipt_sha256 -> REJECT
    d3, st3, msha3, ra3, _ = _setup_ce13_pair("neg3_card_env")
    p3 = d3 / ("%s.receipt.json" % ra3["lock_key"])
    r3 = json.loads(p3.read_text(encoding="utf-8"))
    r3["env"] = "SLOT_B"
    p3.write_text(json.dumps(_recompute_receipt_sha(r3), sort_keys=True, indent=2) + "\n", encoding="utf-8")
    v3 = _verify_a(st3, msha3, ra3)

    # Neg 4: Tamper receipt locked_param AND target_vec + recompute receipt_sha256 -> REJECT (both tested!)
    d4a, st4a, msha4a, ra4a, _ = _setup_ce13_pair("neg4a_locked_param")
    p4a = d4a / ("%s.receipt.json" % ra4a["lock_key"])
    r4a = json.loads(p4a.read_text(encoding="utf-8"))
    r4a["locked_param"] = [0.51]
    p4a.write_text(json.dumps(_recompute_receipt_sha(r4a), sort_keys=True, indent=2) + "\n", encoding="utf-8")
    v4a = _verify_a(st4a, msha4a, ra4a)

    d4b, st4b, msha4b, ra4b, _ = _setup_ce13_pair("neg4b_target_vec")
    p4b = d4b / ("%s.receipt.json" % ra4b["lock_key"])
    r4b = json.loads(p4b.read_text(encoding="utf-8"))
    r4b["target_vec"] = [0.016]
    p4b.write_text(json.dumps(_recompute_receipt_sha(r4b), sort_keys=True, indent=2) + "\n", encoding="utf-8")
    v4b = _verify_a(st4b, msha4b, ra4b)

    # Neg 5: Tamper internal on-disk run manifest attempting to bypass external frozen manifest_sha256 -> REJECT
    d5, st5, msha5, ra5, _ = _setup_ce13_pair("neg5_internal_manifest")
    mp5 = d5 / "authorized_manifest.lock.json"
    md5 = json.loads(mp5.read_text(encoding="utf-8"))
    md5["approved_slots"].append(
        {"card": "ROGUE", "env": "ROGUE_ENV", "norm_card": "ROGUE", "norm_env": "ROGUE_ENV", "slot_key": "slot_000", "slot_sha256": "000"}
    )
    body5 = {k: v for k, v in md5.items() if k != "manifest_sha256"}
    md5["manifest_sha256"] = hashlib.sha256(json.dumps(body5, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    mp5.write_text(json.dumps(md5, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    v5 = _verify_a(st5, msha5, ra5)

    # Neg 6: Slot lock exists but receipt missing -> REJECT
    d6, st6, msha6, ra6, _ = _setup_ce13_pair("neg6_missing_receipt")
    (d6 / ("%s.receipt.json" % ra6["lock_key"])).unlink()
    v6 = _verify_a(st6, msha6, ra6)

    # Neg 7: Receipt exists but slot lock missing -> REJECT
    d7, st7, msha7, ra7, _ = _setup_ce13_pair("neg7_missing_slot_lock")
    (d7 / ("%s.slot.lock.json" % ra7["slot_key"])).unlink()
    v7 = _verify_a(st7, msha7, ra7)

    ce13_cases = [
        {"case": "1_substitute_other_slot_receipt_rejected", "replay_ok": v1["replay_ok"], "reason": v1["reason"], "pass": v1["replay_ok"] is False},
        {"case": "2_tamper_inputs_sha256_rehashed_rejected", "replay_ok": v2["replay_ok"], "reason": v2["reason"], "pass": v2["replay_ok"] is False},
        {"case": "3_tamper_card_env_rehashed_rejected", "replay_ok": v3["replay_ok"], "reason": v3["reason"], "pass": v3["replay_ok"] is False},
        {"case": "4_tamper_locked_param_or_target_vec_rehashed_rejected", "param_replay_ok": v4a["replay_ok"], "target_replay_ok": v4b["replay_ok"], "reason_param": v4a["reason"], "reason_target": v4b["reason"], "pass": bool(v4a["replay_ok"] is False and v4b["replay_ok"] is False)},
        {"case": "5_tamper_internal_manifest_bypass_external_sha_rejected", "replay_ok": v5["replay_ok"], "reason": v5["reason"], "pass": v5["replay_ok"] is False},
        {"case": "6_slot_lock_exists_receipt_missing_rejected", "replay_ok": v6["replay_ok"], "reason": v6["reason"], "pass": v6["replay_ok"] is False},
        {"case": "7_receipt_exists_slot_lock_missing_rejected", "replay_ok": v7["replay_ok"], "reason": v7["reason"], "pass": v7["replay_ok"] is False},
    ]
    results["CE-13"] = {
        "blocker_id": "BLK-CAL-CODEX-04",
        "description": "4-way identity binding in read-only verify_formal_replay (7 mandatory negative tests)",
        "cases": ce13_cases,
        "cases_passed": sum(1 for c in ce13_cases if c["pass"]),
        "cases_total": len(ce13_cases),
        "pass": all(c["pass"] for c in ce13_cases),
    }

    # CE-14: exercise persisted receipts, including the exact MAIN_NULL_N0 mean pair.
    d, st, msha, original, _ = _setup_ce13_pair("receipt_hash")
    rec_path = d / (original["lock_key"] + ".receipt.json")
    raw = rec_path.read_bytes()
    cases = {"full_precision": json.loads(raw) == original,
             "valid_replay": _verify_a(st, msha, original)["replay_ok"] is True}

    def mean_sha(value: float) -> str:
        row = json.loads(raw)
        row["component_mean_effects"][0] = value
        row["component_stats"][0]["mean"] = value
        return _recompute_receipt_sha(row)["receipt_sha256"]

    mac = 6.409376234207663e-05
    linux = 6.409376234207662e-05
    cases["MAIN_NULL_N0_1ulp"] = mac != linux and mean_sha(mac) == mean_sha(linux)
    zeros = (-0.0, -1e-16, 1e-16, 0.0)
    cases["signed_zero"] = (all(canonicalize_for_receipt_hash(x) == "0.000000000000" for x in zeros)
                            and len({mean_sha(x) for x in zeros}) == 1)
    mutations = {
        "count": ("nominal_reject_count", original["nominal_reject_count"] + 1),
        "bool_to_int": ("enforce_injection_drift", int(original["enforce_injection_drift"])),
        "verdict": ("verdict", "HOLD" if original["verdict"] != "HOLD" else "PASS"),
        "manifest": ("manifest_sha256", "0" * 64),
        "inputs": ("inputs_sha256", "0" * 64),
        "slot": ("slot_key", "other"),
    }
    mean = original["component_mean_effects"][0]
    for label, value in (("delta_1e-9", mean + 1e-9), ("delta_1e-11", mean + 1e-11),
                         ("nan", float("nan")), ("inf", float("inf")), ("-inf", -float("inf")),
                         ("float_to_string", canonicalize_for_receipt_hash(mean))):
        mutations[label] = ("component_mean_effects", [value])
    try:
        for label, (field, altered) in mutations.items():
            row = dict(original)
            row[field] = altered
            try:
                changed = _recompute_receipt_sha(row)["receipt_sha256"] != original["receipt_sha256"]
                expected = changed == (label != "float_to_string") and label not in ("nan", "inf", "-inf")
            except ValueError:
                expected = label in ("nan", "inf", "-inf")
            rec_path.write_text(json.dumps(row), encoding="utf-8")
            outcome = _verify_a(st, msha, original)
            cases[label] = (expected and outcome["replay_ok"] is False
                            and outcome["reason"] == "RECEIPT_SHA256_MISMATCH"
                            and outcome["draws_executed_during_replay"] == 0)
    finally:
        rec_path.write_bytes(raw)
    results["CE-14"] = {
        "blocker_id": "BLK-CAL-CLOUD-05",
        "description": "Canonical receipt hash, exact types, finite floats and zero-draw rejection",
        "cases": cases, "cases_total": len(cases), "cases_passed": sum(cases.values()),
        "pass": all(cases.values()),
    }
    return results
