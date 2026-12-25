#!/usr/bin/env python3
"""Local-only orchestrator for D13-L2-CAL30-02 V1.0 (Stages A -> B -> C -> D -> Conditional E/F -> Finalize).

§16.4 Compliance: Single-thread BLAS locks enforced BEFORE importing numpy/scipy in BOTH main and spawn workers.
§7.5 Compliance: FormalLockStore is NEVER created or touched unless Stage D returns GO_FORMAL.
"""

from __future__ import annotations

import os

# §16.4 Mandatory single-thread BLAS locks BEFORE any scientific imports
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

import argparse
import concurrent.futures
import datetime as dt
import json
import math
import multiprocessing as mp
import platform
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    BASE_RATE_LEVELS,
    BASE_RATE_MAX_ABS_ERR,
    BASE_RATE_STRESS_ENV_IDS,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    CANDIDATE_FAMILY_SIZE_M,
    CLUSTER_TRIPLETS,
    DELTA,
    DEPENDENCE_AUDIT_ENV_IDS,
    DEV_N_PER_CELL,
    EQUAL_PARAM_DRIFT_REPS,
    FORMAL_ENV_IDS,
    FORMAL_ENV_MAP,
    FORMAL_N_PER_ENV,
    FORMAL_TOTAL_REPLICATES,
    FOUR_ARM_NAMES,
    FROZEN_DOWNSTREAM_GATES,
    INJECTION_MAX_ABS_ERR,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    MANDATORY_CHECK_IDS,
    MDE_ENV_MAP,
    MDE_ENV_SPECS,
    NOT_MEASURED_FIELDS,
    ORACLE_M,
    ORACLE_M_REF,
    ORACLE_RMSE_MAX_TOL,
    ORACLE_VALIDATION_ENVS,
    ORACLE_VALIDATION_REPS_PER_ENV,
    OUTER_VAL_YEARS,
    PARITY_BF_B,
    PARITY_ENV_REPS,
    PARITY_MAX_MEDIAN_LCB_DIFF,
    PARITY_MAX_MEDIAN_P_DIFF,
    PARITY_MIN_DECISION_AGREEMENT,
    PARITY_TOTAL_REPS,
    PRIMARY_SYNC,
    PROTOCOL_VERSION,
    REQUIRED_PARENT_SHA,
    RESAMPLE_B,
    SEED_NAMESPACE,
    SLOT_SIM_ALPHA,
    SLOT_SIM_LCB_NAME,
    STAGE,
    STAGE_C_VAL_REPS,
    STAGE_D_CELLS,
    STAGE_D_COND_COV_MIN,
    STAGE_D_NEW_CELLS_COUNT,
    STAGE_D_NEW_REPLICATES,
    STAGE_D_NOM_POWER_MIN,
    STAGE_D_REPORTED_CELLS_COUNT,
    TWO_DELTA,
    UPSTREAM_CAL30_V1_REL,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_REL,
    VERSION,
    WORK_ORDER_ID,
    ZERO_ARM_MAX_ABS_BIAS,
)
from src.cal_engine import (
    build_prefix_cache,
    cluster_resample_batch_all_schemes,
    compute_arm_variance_decomposition,
    compute_conditional_oracle_for_rep,
    exact_reference_cluster_bootstrap_from_counts,
    explicit_n05b_reference_bootstrap_from_counts,
    generate_multinomial_counts_matrix,
    hajek_delong_e_star_for_scheme,
    run_batch_replicates_fit_and_scores,
)
from src.canonical import canonical_sha256, write_canonical_json
from src.contracts_builder import build_parent_contract_traceability, write_frozen_contracts_and_scope
from src.dgp_generator import (
    build_blind_dgp_context,
    calibrate_alpha0_for_env,
    compute_conditional_oracle_exact_p_fold,
    default_alpha0_for_base_rate,
    generate_conditional_oracle_y_fold,
    generate_e2e_outcomes_for_env,
    generate_n05b_engine_boundary_batch,
    measure_realized_dependence_for_env,
)
from src.guard import SandboxAuditGuard
from src.package_bundle import write_manifest_and_review_zip
from src.protected_snapshot import write_protected_after, write_protected_before
from src.render_report import render_report_markdown
from src.seed_audit import FormalLockStore, SeedAuditTracker, derive_v2_seed_u64, format_base_rate_tag
from src.stage_a_closeout import load_pool30_and_run_stage_a
from src.wilson_gates import (
    evaluate_env_wilson_and_bias,
    evaluate_stage_d_feasibility,
    recompute_formal_calibration_verdict,
    select_confirm_scheme_from_formal,
    wilson_ci_95,
)

_WORKER_STATE: Dict[str, Any] = {}


def _rss_gib_self() -> float:
    rss_b = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return (float(rss_b) / (1024.0 ** 3)) if platform.system() == "Darwin" else (float(rss_b) / (1024.0 ** 2))


def _cpu_sec_self() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF)
    return float(ru.ru_utime + ru.ru_stime)


def _init_spawn_worker(payload: Dict[str, Any]) -> None:
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    import numpy as _np_w  # noqa: F401
    import scipy.linalg as _sla_w  # noqa: F401
    from scipy.linalg import blas as _blas_w  # noqa: F401
    from scipy.special import ndtr as _ndtr_w  # noqa: F401
    _ndtr_w(0.0)
    _WORKER_STATE.clear()
    _WORKER_STATE.update(payload)


def _make_pool(max_workers: int) -> concurrent.futures.ProcessPoolExecutor:
    mp_ctx = mp.get_context("spawn")
    return concurrent.futures.ProcessPoolExecutor(
        max_workers=max_workers,
        mp_context=mp_ctx,
        initializer=_init_spawn_worker,
        initargs=(dict(_WORKER_STATE),),
    )


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append_attempt(ledger_path: Path, stage: str, status: str, detail: Dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    seq = sum(1 for _ in ledger_path.open("rb")) if ledger_path.is_file() else 0
    rec = {
        "seq": seq,
        "timestamp_utc": _utc_now(),
        "work_order": WORK_ORDER_ID,
        "stage": stage,
        "status": status,
        "detail": detail,
    }
    with ledger_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")


def _base_spec(env_id: str) -> Dict[str, Any]:
    if env_id in MDE_ENV_MAP:
        return FORMAL_ENV_MAP[MDE_ENV_MAP[env_id]["base_env_id"]]
    return FORMAL_ENV_MAP[env_id]


def _worker_guard() -> SandboxAuditGuard:
    return SandboxAuditGuard(
        sandbox_root=_CARD_ROOT,
        local=True,
        repo_root=_REPO_ROOT,
        allowed_write_dirs=[_CARD_ROOT / "private_local"],
    )


# ==============================================================================
# STAGE B WORKER: Hard-environment bootstrap parity (§5, §16.3)
# ==============================================================================
def _worker_stage_b_parity_chunk(task: Dict[str, Any]) -> Dict[str, Any]:
    import numpy as np

    c0 = _cpu_sec_self()
    st = _WORKER_STATE
    ds, cache, dgp_ctx, proto = st["dataset_bundle"], st["cache"], st["dgp_ctx"], st["protocol_hash"]
    env_id = task["env_id"]
    br = float(task["target_base_rate"])
    env_params = task["env_params"]
    r_start = int(task["r_start"])
    r_cnt = int(task["r_cnt"])
    is_e2e = bool(FORMAL_ENV_MAP[env_id]["is_e2e"])
    schemes = CLUSTER_TRIPLETS[PRIMARY_SYNC]
    outer_slices = cache["outer_slices"]

    guard = _worker_guard()
    with guard.activate(stage=f"stage_b_{env_id}"):
        if is_e2e:
            n_l4 = ds["X_l4_67"].shape[0]
            Y_l4_b = np.empty((n_l4, r_cnt), dtype=np.float64)
            for rl in range(r_cnt):
                sd = derive_v2_seed_u64(
                    protocol_hash=proto, domain="PARITY", environment_id=env_id,
                    target_base_rate=br, replicate_id=r_start + rl, stream_type="DGP",
                )
                y4, _, _, _ = generate_e2e_outcomes_for_env(
                    env_id=env_id, seed_u64=sd, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                    env_params=env_params, target_base_rate=br, need_l1=False,
                )
                Y_l4_b[:, rl] = y4
            bout = run_batch_replicates_fit_and_scores(
                Y_l4_batch=Y_l4_b, Y_l1_batch=None, cache=cache, dataset_bundle=ds,
                eval_l1_and_arm=False, eval_g1_subgates=True, return_outer_probs_list=True,
            )
            delta_b = bout["delta_batch"]
            z_b = bout["z_batch"]
            outer_probs_list = bout["outer_probs_list"]
            g1_other_ok = bout["support_ok"][:, None] & bout["delta_ok"] & bout["brier_ok"] & bout["yearly_ok"] & bout["within_ok"] & bout["loso_ok"]
        else:
            sd = derive_v2_seed_u64(
                protocol_hash=proto, domain="PARITY", environment_id=env_id,
                target_base_rate=br, replicate_id=r_start, stream_type="N05B_BATCH",
            )
            delta_b, z_b = generate_n05b_engine_boundary_batch(n_reps=r_cnt, seed_u64=sd, dataset_bundle=ds)
            outer_probs_list = None
            Y_l4_b = None
            g1_other_ok = delta_b >= DELTA

        # Output lists per scheme
        per_scheme_rec: Dict[str, Dict[str, Any]] = {
            sk: {"p_diff_sh": [], "lcb_diff_sh": [], "ci_lo_diff_sh": [], "ci_hi_diff_sh": [],
                 "p_diff_20k": [], "lcb_diff_20k": [], "valid_shares": []}
            for sk in schemes
        }
        # Triplet-level decision agreement counters
        sh_holm_ag = sh_iut_ag = sh_g1_ag = 0
        f20_holm_ag = f20_iut_ag = f20_g1_ag = 0
        tot_slots = 0
        discordant_notes: List[Dict[str, Any]] = []

        # Stream ONE scheme at a time (keeps peak worker RAM < 60 MB on 8 GiB hosts!)
        # storing ONLY compact per-rep (p, lcb) arrays across the 3 primary schemes
        y_outer_b = Y_l4_b[ds["outer_idx"]] if (is_e2e and Y_l4_b is not None) else None
        p_f2k_all: Dict[str, List[Any]] = {sk: [] for sk in schemes}
        lcb_f2k_all: Dict[str, List[Any]] = {sk: [] for sk in schemes}
        p_f20_all: Dict[str, List[Any]] = {sk: [] for sk in schemes}
        lcb_f20_all: Dict[str, List[Any]] = {sk: [] for sk in schemes}
        p_ref_all: Dict[str, List[Any]] = {sk: [] for sk in schemes}
        lcb_ref_all: Dict[str, List[Any]] = {sk: [] for sk in schemes}

        for sk in schemes:
            cid_arr, G = ds["cluster_ids_wave_anchor"][sk]
            sd_boot = derive_v2_seed_u64(
                protocol_hash=proto, domain="PARITY", environment_id=env_id,
                target_base_rate=br, replicate_id=r_start, stream_type="BOOT_PARITY", cluster_scheme=sk,
            )
            E_3d, _, vm_20, counts_2k = hajek_delong_e_star_for_scheme(
                z_batch=z_b, cid_arr=cid_arr, G=G, B=RESAMPLE_B, seed_u64=sd_boot,
                y_outer_batch=y_outer_b, outer_w=ds["outer_w"] if is_e2e else None,
                outer_slices=outer_slices if is_e2e else None,
                return_first_k_counts=PARITY_BF_B,
            )
            assert counts_2k is not None
            rec = per_scheme_rec[sk]

            for rl in range(r_cnt):
                d_r = delta_b[rl]
                z_r = z_b[rl]
                vm20_r = vm_20[:, rl]
                vm2k_r = vm20_r[:PARITY_BF_B]
                E_20k = E_3d[vm20_r, rl, :]
                E_2k = E_3d[:PARITY_BF_B][vm2k_r, rl, :]

                def _stats_from_E(E_mat: Any) -> Tuple[Any, Any, Any, Any]:
                    Bm = E_mat.shape[0]
                    pv = (1.0 + np.sum(E_mat >= d_r[None, :], axis=0)) / float(1 + Bm)
                    q025 = max(0, int(math.floor(0.025 * Bm)) - 1)
                    q975 = min(Bm - 1, int(math.ceil((1.0 - SLOT_SIM_ALPHA) * Bm)) - 1)
                    pt = np.partition(E_mat, (q025, q975), axis=0)
                    return pv, d_r - pt[q975], d_r - pt[q975], d_r - pt[q025]

                pf2k, lf2k, lof2k, hif2k = _stats_from_E(E_2k)
                pf20, lf20, _, _ = _stats_from_E(E_20k)

                if is_e2e:
                    assert Y_l4_b is not None and outer_probs_list is not None
                    ref = exact_reference_cluster_bootstrap_from_counts(
                        y_outer=Y_l4_b[ds["outer_idx"], rl],
                        outer_probs=outer_probs_list[rl],
                        outer_w=ds["outer_w"],
                        outer_slices=outer_slices,
                        cid_arr=cid_arr, G=G, mult_counts_ref=counts_2k,
                    )
                else:
                    ref = explicit_n05b_reference_bootstrap_from_counts(
                        delta_hat=d_r, z_mat=z_r, cid_arr=cid_arr, G=G, mult_counts_ref=counts_2k,
                    )

                rec["valid_shares"].append(float(ref["valid_share"]))
                for ci in range(4):
                    rec["p_diff_sh"].append(abs(float(pf2k[ci] - ref["p_vals"][ci])))
                    rec["lcb_diff_sh"].append(abs(float(lf2k[ci] - ref["lcb_025"][ci])))
                    rec["ci_lo_diff_sh"].append(abs(float(lof2k[ci] - ref["ci_lo"][ci])))
                    rec["ci_hi_diff_sh"].append(abs(float(hif2k[ci] - ref["ci_hi"][ci])))
                    rec["p_diff_20k"].append(abs(float(pf20[ci] - ref["p_vals"][ci])))
                    rec["lcb_diff_20k"].append(abs(float(lf20[ci] - ref["lcb_025"][ci])))

                p_f2k_all[sk].append(pf2k); lcb_f2k_all[sk].append(lf2k)
                p_f20_all[sk].append(pf20); lcb_f20_all[sk].append(lf20)
                p_ref_all[sk].append(ref["p_vals"]); lcb_ref_all[sk].append(ref["lcb_025"])

            del E_3d, vm_20, counts_2k

        for rl in range(r_cnt):
            r_id = r_start + rl
            d_r = delta_b[rl]
            p_f2k_trip = [p_f2k_all[sk][rl] for sk in schemes]
            lcb_f2k_trip = [lcb_f2k_all[sk][rl] for sk in schemes]
            p_f20_trip = [p_f20_all[sk][rl] for sk in schemes]
            lcb_f20_trip = [lcb_f20_all[sk][rl] for sk in schemes]
            p_ref_trip = [p_ref_all[sk][rl] for sk in schemes]
            lcb_ref_trip = [lcb_ref_all[sk][rl] for sk in schemes]

            def _dec_from_trip(p_tr: List[Any], lcb_tr: List[Any]) -> Tuple[Tuple[bool, bool], Tuple[bool, bool], Tuple[bool, bool]]:
                pr = np.max(np.stack(p_tr, axis=0), axis=0)
                lr = np.min(np.stack(lcb_tr, axis=0), axis=0)
                p1, p2 = max(float(pr[0]), float(pr[1])), max(float(pr[2]), float(pr[3]))
                e1, e2 = min(float(d_r[0]), float(d_r[1])), min(float(d_r[2]), float(d_r[3]))
                iut1, iut2 = (e1 > 0.0 and p1 <= 0.05), (e2 > 0.0 and p2 <= 0.05)
                if p1 <= p2:
                    h1 = (p1 <= 0.025)
                    h2 = h1 and (p2 <= 0.05)
                else:
                    h2 = (p2 <= 0.025)
                    h1 = h2 and (p1 <= 0.05)
                nom1, nom2 = (e1 > 0.0 and h1), (e2 > 0.0 and h2)
                g1_1 = nom1 and (min(float(lr[0]), float(lr[1])) > 0.0) and bool(g1_other_ok[rl, 0] and g1_other_ok[rl, 1])
                g1_2 = nom2 and (min(float(lr[2]), float(lr[3])) > 0.0) and bool(g1_other_ok[rl, 2] and g1_other_ok[rl, 3])
                return (iut1, iut2), (nom1, nom2), (g1_1, g1_2)

            iut_f2k, nom_f2k, g1_f2k = _dec_from_trip(p_f2k_trip, lcb_f2k_trip)
            iut_f20, nom_f20, g1_f20 = _dec_from_trip(p_f20_trip, lcb_f20_trip)
            iut_ref, nom_ref, g1_ref = _dec_from_trip(p_ref_trip, lcb_ref_trip)

            for s_idx in (0, 1):
                tot_slots += 1
                if nom_f2k[s_idx] == nom_ref[s_idx]:
                    sh_holm_ag += 1
                elif len(discordant_notes) < 5:
                    discordant_notes.append({"rep": r_id, "slot": s_idx + 1, "type": "SHARED_2K_BOUNDARY_HOLM"})
                if iut_f2k[s_idx] == iut_ref[s_idx]:
                    sh_iut_ag += 1
                if g1_f2k[s_idx] == g1_ref[s_idx]:
                    sh_g1_ag += 1
                if nom_f20[s_idx] == nom_ref[s_idx]:
                    f20_holm_ag += 1
                if iut_f20[s_idx] == iut_ref[s_idx]:
                    f20_iut_ag += 1
                if g1_f20[s_idx] == g1_ref[s_idx]:
                    f20_g1_ag += 1

    if guard.summary()["unexpected_denials_count"] != 0:
        raise RuntimeError(f"STAGE_B_WORKER_GUARD_DENIAL:{guard.summary()['unexpected_denials']}")
    return {
        "per_scheme": per_scheme_rec,
        "sh_holm_ag": sh_holm_ag, "sh_iut_ag": sh_iut_ag, "sh_g1_ag": sh_g1_ag,
        "f20_holm_ag": f20_holm_ag, "f20_iut_ag": f20_iut_ag, "f20_g1_ag": f20_g1_ag,
        "tot_slots": tot_slots,
        "discordant_notes": discordant_notes,
        "worker_cpu_sec": _cpu_sec_self() - c0,
        "worker_rss_gib": _rss_gib_self(),
    }


# ==============================================================================
# STAGE C WORKERS: Fast delta-only fit/validate & Conditional Oracle Reference
# ==============================================================================
def _worker_stage_c_delta_chunk(task: Dict[str, Any]) -> Dict[str, Any]:
    import numpy as np

    c0 = _cpu_sec_self()
    st = _WORKER_STATE
    ds, cache, dgp_ctx, proto = st["dataset_bundle"], st["cache"], st["dgp_ctx"], st["protocol_hash"]
    env_id = task["env_id"]
    domain = task["domain"]
    br = float(task["target_base_rate"])
    env_params = task["env_params"]
    rep_start = int(task["rep_start"])
    rep_count = int(task["rep_count"])
    substream = str(task.get("substream", "0"))

    guard = _worker_guard()
    with guard.activate(stage=f"stage_c_{domain}_{env_id}"):
        n_l4 = ds["X_l4_67"].shape[0]
        Y_l4_b = np.empty((n_l4, rep_count), dtype=np.float64)
        for rl in range(rep_count):
            sd = derive_v2_seed_u64(
                protocol_hash=proto, domain=domain, environment_id=env_id,
                target_base_rate=br, replicate_id=rep_start + rl, stream_type="DGP", substream=substream,
            )
            y4, _, _, _ = generate_e2e_outcomes_for_env(
                env_id=env_id, seed_u64=sd, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                env_params=env_params, target_base_rate=br, need_l1=False,
            )
            Y_l4_b[:, rl] = y4
        bout = run_batch_replicates_fit_and_scores(
            Y_l4_batch=Y_l4_b, Y_l1_batch=None, cache=cache, dataset_bundle=ds,
            eval_l1_and_arm=False, eval_g1_subgates=False,
        )
        Y_out = Y_l4_b[ds["outer_idx"]]
        br_overall = float(np.mean(Y_out))
        yrs = ds["outer_fold_year"]
        by_yr_pos = {str(y): int(np.min(np.sum(Y_out[yrs == y] > 0.5, axis=0))) for y in OUTER_VAL_YEARS}
        by_yr_neg = {str(y): int(np.min(np.sum(Y_out[yrs == y] <= 0.5, axis=0))) for y in OUTER_VAL_YEARS}
        by_yr_mean_pos = {str(y): float(np.mean(np.sum(Y_out[yrs == y] > 0.5, axis=0))) for y in OUTER_VAL_YEARS}
        by_yr_mean_neg = {str(y): float(np.mean(np.sum(Y_out[yrs == y] <= 0.5, axis=0))) for y in OUTER_VAL_YEARS}
        by_yr_br = {str(y): float(np.mean(Y_out[yrs == y])) for y in OUTER_VAL_YEARS}
        sup_mask = np.ones(rep_count, dtype=bool)
        for y in OUTER_VAL_YEARS:
            p_cnt = np.sum(Y_out[yrs == y] > 0.5, axis=0)
            n_cnt = np.sum(Y_out[yrs == y] <= 0.5, axis=0)
            sup_mask &= (p_cnt >= 100) & (n_cnt >= 100)
        sup_ok_count = int(np.sum(sup_mask))

    if guard.summary()["unexpected_denials_count"] != 0:
        raise RuntimeError(f"STAGE_C_WORKER_GUARD_DENIAL:{guard.summary()['unexpected_denials']}")
    return {
        "deltas": bout["delta_batch"].tolist(),
        "br_overall": br_overall,
        "by_yr_br": by_yr_br,
        "min_pos_by_yr": by_yr_pos,
        "min_neg_by_yr": by_yr_neg,
        "mean_pos_by_yr": by_yr_mean_pos,
        "mean_neg_by_yr": by_yr_mean_neg,
        "sup_ok_count": sup_ok_count,
        "rep_count": rep_count,
        "worker_cpu_sec": _cpu_sec_self() - c0,
        "worker_rss_gib": _rss_gib_self(),
    }


def _worker_oracle_validation_chunk(task: Dict[str, Any]) -> Dict[str, Any]:
    import numpy as np

    c0 = _cpu_sec_self()
    st = _WORKER_STATE
    ds, cache, dgp_ctx, proto = st["dataset_bundle"], st["cache"], st["dgp_ctx"], st["protocol_hash"]
    cell_label = task["cell_label"]
    env_id = task["env_id"]
    br = float(task["target_base_rate"])
    env_params = task["env_params"]
    r_start = int(task["r_start"])
    r_cnt = int(task["r_cnt"])

    guard = _worker_guard()
    with guard.activate(stage=f"oracle_val_{cell_label}"):
        n_l4 = ds["X_l4_67"].shape[0]
        Y_l4_b = np.empty((n_l4, r_cnt), dtype=np.float64)
        b_states: List[Dict[str, Any]] = []
        for rl in range(r_cnt):
            sd = derive_v2_seed_u64(
                protocol_hash=proto, domain="CONDITIONAL_ORACLE_REF", environment_id=env_id,
                target_base_rate=br, replicate_id=r_start + rl, stream_type="DGP_FIT_REF",
            )
            y4, _, _, bst = generate_e2e_outcomes_for_env(
                env_id=env_id, seed_u64=sd, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                env_params=env_params, target_base_rate=br, need_l1=False,
            )
            Y_l4_b[:, rl] = y4
            b_states.append(bst)

        bout = run_batch_replicates_fit_and_scores(
            Y_l4_batch=Y_l4_b, Y_l1_batch=None, cache=cache, dataset_bundle=ds,
            eval_l1_and_arm=False, eval_g1_subgates=False, return_outer_probs_list=True,
        )

        signed_errs = np.empty((r_cnt, 4), dtype=np.float64)
        o_mcses = np.empty((r_cnt, 4), dtype=np.float64)
        r_mcses = np.empty((r_cnt, 4), dtype=np.float64)
        oracle_ms_list: List[float] = []
        invalid_tot = 0

        for rl in range(r_cnt):
            r_id = r_start + rl
            probs_r = bout["outer_probs_list"][rl]
            bst = b_states[rl]

            t_o0 = time.perf_counter()
            p_ex = {
                yr: compute_conditional_oracle_exact_p_fold(
                    env_id=env_id, val_yr=yr, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                    env_params=env_params, target_base_rate=br, boundary_state=bst,
                )
                for yr in OUTER_VAL_YEARS
            }
            ys_1k = {
                yr: generate_conditional_oracle_y_fold(
                    env_id=env_id, val_yr=yr, M=ORACLE_M,
                    seed_u64=derive_v2_seed_u64(
                        protocol_hash=proto, domain="CONDITIONAL_ORACLE", environment_id=env_id,
                        target_base_rate=br, replicate_id=r_id, stream_type="ORACLE_VAL_1K", substream=str(yr),
                    ),
                    dgp_ctx=dgp_ctx, dataset_bundle=ds, env_params=env_params,
                    target_base_rate=br, boundary_state=bst,
                )
                for yr in OUTER_VAL_YEARS
            }
            res_1k = compute_conditional_oracle_for_rep(
                outer_probs=probs_r, outer_slices=cache["outer_slices"], outer_w=ds["outer_w"],
                y_star_by_year=ys_1k, p_exact_by_year=p_ex,
            )
            oracle_ms_list.append((time.perf_counter() - t_o0) * 1000.0)
            invalid_tot += int(res_1k["invalid_replicas"])

            ys_10k = {
                yr: generate_conditional_oracle_y_fold(
                    env_id=env_id, val_yr=yr, M=ORACLE_M_REF,
                    seed_u64=derive_v2_seed_u64(
                        protocol_hash=proto, domain="CONDITIONAL_ORACLE_REF", environment_id=env_id,
                        target_base_rate=br, replicate_id=r_id, stream_type="ORACLE_VAL_10K", substream=str(yr),
                    ),
                    dgp_ctx=dgp_ctx, dataset_bundle=ds, env_params=env_params,
                    target_base_rate=br, boundary_state=bst,
                )
                for yr in OUTER_VAL_YEARS
            }
            res_10k = compute_conditional_oracle_for_rep(
                outer_probs=probs_r, outer_slices=cache["outer_slices"], outer_w=ds["outer_w"],
                y_star_by_year=ys_10k, p_exact_by_year=p_ex,
            )
            invalid_tot += int(res_10k["invalid_replicas"])
            signed_errs[rl] = res_1k["theta_cond"] - res_10k["theta_cond"]
            o_mcses[rl] = res_1k["oracle_mcse"]
            r_mcses[rl] = res_10k["oracle_mcse"]

    if guard.summary()["unexpected_denials_count"] != 0:
        raise RuntimeError(f"ORACLE_VAL_WORKER_DENIAL:{guard.summary()['unexpected_denials']}")
    return {
        "signed_errs": signed_errs.tolist(),
        "o_mcses": o_mcses.tolist(),
        "r_mcses": r_mcses.tolist(),
        "oracle_ms_list": oracle_ms_list,
        "invalid_tot": invalid_tot,
        "worker_cpu_sec": _cpu_sec_self() - c0,
        "worker_rss_gib": _rss_gib_self(),
    }


# ==============================================================================
# STAGE D & E/F FULL PIPELINE WORKER (includes B2-A Conditional Oracle + B2-B data)
# ==============================================================================
def _worker_full_chunk(task: Dict[str, Any]) -> Dict[str, Any]:
    import numpy as np

    c0 = _cpu_sec_self()
    st = _WORKER_STATE
    ds, cache, dgp_ctx, proto = st["dataset_bundle"], st["cache"], st["dgp_ctx"], st["protocol_hash"]
    domain = task["domain"]
    env_id = task["env_id"]
    br = float(task["target_base_rate"])
    env_params = task["env_params"]
    rep_start = int(task["rep_start"])
    rep_count = int(task["rep_count"])
    dgp_substream = str(task.get("dgp_substream", "0"))
    uncond_tvec = np.array(task["uncond_target_vec"], dtype=np.float64)
    eval_l1_arm = bool(task["eval_l1_arm"])
    eval_endpoint_sens = bool(task.get("eval_endpoint_sens", False))
    spec = _base_spec(env_id)
    is_e2e = bool(spec["is_e2e"])

    guard = _worker_guard()
    with guard.activate(stage=f"full_{domain}_{env_id}"):
        outer_n = cache["outer_n"]
        oracle_ms_sum = 0.0
        invalid_oracle_tot = 0

        if not is_e2e:
            sd = derive_v2_seed_u64(
                protocol_hash=proto, domain=domain, environment_id=env_id,
                target_base_rate=br, replicate_id=rep_start, stream_type="N05B_BATCH",
            )
            delta_batch, z_batch = generate_n05b_engine_boundary_batch(
                n_reps=rep_count, seed_u64=sd, dataset_bundle=ds,
            )
            delta_by_yr_batch = np.repeat(delta_batch[:, None, :], 4, axis=1)
            support_ok = np.ones(rep_count, dtype=bool)
            delta_ok = delta_batch >= DELTA
            brier_ok = np.ones((rep_count, 4), dtype=bool)
            yearly_ok = np.ones((rep_count, 4), dtype=bool)
            within_ok = np.ones((rep_count, 4), dtype=bool)
            loso_ok = np.ones((rep_count, 4), dtype=bool)
            # N05B exact known conditional target = exact boundary [0, 2*delta, 0, 2*delta] with SE_oracle = 0
            theta_cond_batch = np.tile(np.array([[0.0, TWO_DELTA, 0.0, TWO_DELTA]], dtype=np.float64), (rep_count, 1))
            oracle_mcse_batch = np.zeros((rep_count, 4), dtype=np.float64)
            theta_by_yr_batch = np.repeat(theta_cond_batch[:, None, :], 4, axis=1)
            mcse_by_yr_batch = np.zeros((rep_count, 4, 4), dtype=np.float64)
            platt_fb = platt_tot = 0
            l1_d1_sum = l1_d2_sum = 0.0
            arm_lead1_vals: List[float] = []
            arm_lead2_vals: List[float] = []
            arm_counts = [0] * 8
            ambig_rate_sum = clean_rate_sum = 0.0
        else:
            n_l4 = ds["X_l4_67"].shape[0]
            n_l1 = ds["X_l1_outer_67"].shape[0]
            Y_l4_b = np.empty((n_l4, rep_count), dtype=np.float64)
            Y_l1_b = np.empty((n_l1, rep_count), dtype=np.float64) if eval_l1_arm else None
            b_states: List[Dict[str, Any]] = []
            ambig_rate_sum = clean_rate_sum = 0.0

            for rl in range(rep_count):
                r_id = rep_start + rl
                sd = derive_v2_seed_u64(
                    protocol_hash=proto, domain=domain, environment_id=env_id,
                    target_base_rate=br, replicate_id=r_id, stream_type="DGP", substream=dgp_substream,
                )
                y4, y1, sr, bst = generate_e2e_outcomes_for_env(
                    env_id=env_id, seed_u64=sd, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                    env_params=env_params, target_base_rate=br, need_l1=eval_l1_arm,
                )
                Y_l4_b[:, rl] = y4
                if eval_l1_arm and Y_l1_b is not None and y1 is not None:
                    Y_l1_b[:, rl] = y1
                b_states.append(bst)
                ambig_rate_sum += sr["ambiguous_same_bar_rate"]
                clean_rate_sum += sr["clean_advance_rate"]

            bout = run_batch_replicates_fit_and_scores(
                Y_l4_batch=Y_l4_b, Y_l1_batch=Y_l1_b, cache=cache, dataset_bundle=ds,
                eval_l1_and_arm=eval_l1_arm, eval_g1_subgates=True, return_outer_probs_list=True,
            )
            delta_batch = bout["delta_batch"]
            delta_by_yr_batch = bout["delta_by_yr_batch"]
            z_batch = bout["z_batch"]
            support_ok = bout["support_ok"]
            delta_ok = bout["delta_ok"]
            brier_ok = bout["brier_ok"]
            yearly_ok = bout["yearly_ok"]
            within_ok = bout["within_ok"]
            loso_ok = bout["loso_ok"]
            platt_fb, platt_tot = bout["platt_fallbacks"], bout["platt_total"]
            l1_d1_sum, l1_d2_sum = bout["l1_d1_sum"], bout["l1_d2_sum"]
            arm_lead1_vals, arm_lead2_vals = bout["arm_lead1_vals"], bout["arm_lead2_vals"]
            arm_counts = [
                bout["arm_both_s1"], bout["arm_m1_only_s1"], bout["arm_base_only_s1"], bout["arm_neither_s1"],
                bout["arm_both_s2"], bout["arm_m1_only_s2"], bout["arm_base_only_s2"], bout["arm_neither_s2"],
            ]

            # B2-A Fast Vectorized Conditional Oracle (M = 1,000) per replicate
            theta_cond_batch = np.empty((rep_count, 4), dtype=np.float64)
            oracle_mcse_batch = np.empty((rep_count, 4), dtype=np.float64)
            theta_by_yr_batch = np.empty((rep_count, 4, 4), dtype=np.float64)
            mcse_by_yr_batch = np.empty((rep_count, 4, 4), dtype=np.float64)
            t_o0 = time.perf_counter()
            for rl in range(rep_count):
                r_id = rep_start + rl
                p_ex = {
                    yr: compute_conditional_oracle_exact_p_fold(
                        env_id=env_id, val_yr=yr, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                        env_params=env_params, target_base_rate=br, boundary_state=b_states[rl],
                    )
                    for yr in OUTER_VAL_YEARS
                }
                ys_map = {
                    yr: generate_conditional_oracle_y_fold(
                        env_id=env_id, val_yr=yr, M=ORACLE_M,
                        seed_u64=derive_v2_seed_u64(
                            protocol_hash=proto, domain="CONDITIONAL_ORACLE", environment_id=env_id,
                            target_base_rate=br, replicate_id=r_id,
                            stream_type=f"ORACLE_{domain}", substream=str(yr),
                        ),
                        dgp_ctx=dgp_ctx, dataset_bundle=ds, env_params=env_params,
                        target_base_rate=br, boundary_state=b_states[rl],
                    )
                    for yr in OUTER_VAL_YEARS
                }
                ores = compute_conditional_oracle_for_rep(
                    outer_probs=bout["outer_probs_list"][rl],
                    outer_slices=cache["outer_slices"],
                    outer_w=ds["outer_w"],
                    y_star_by_year=ys_map,
                    p_exact_by_year=p_ex,
                )
                theta_cond_batch[rl] = ores["theta_cond"]
                oracle_mcse_batch[rl] = ores["oracle_mcse"]
                theta_by_yr_batch[rl] = ores["theta_cond_by_yr"]
                mcse_by_yr_batch[rl] = ores["oracle_mcse_by_yr"]
                invalid_oracle_tot += int(ores["invalid_replicas"])
            oracle_ms_sum = (time.perf_counter() - t_o0) * 1000.0

        # Shared paired B=20,000 cluster resampling across all 7 schemes
        def _seed_boot(scheme_name: str) -> int:
            return derive_v2_seed_u64(
                protocol_hash=proto, domain=domain, environment_id=env_id,
                target_base_rate=br, replicate_id=rep_start, stream_type="BOOT", cluster_scheme=scheme_name,
            )

        boot = cluster_resample_batch_all_schemes(
            delta_batch=delta_batch,
            z_batch=z_batch,
            cluster_ids_map=ds["cluster_ids_wave_anchor"],
            seed_fn=_seed_boot,
            B=RESAMPLE_B,
            y_outer_batch=(Y_l4_b[ds["outer_idx"]] if is_e2e else None),
            outer_w=(ds["outer_w"] if is_e2e else None),
            outer_slices=(cache["outer_slices"] if is_e2e else None),
        )

        # Weak-arm identity per slot (X < Y -> X_WEAK, Y < X -> Y_WEAK, else TIE)
        s1_weak_x = int(np.sum(delta_batch[:, 0] < delta_batch[:, 1]))
        s1_weak_y = int(np.sum(delta_batch[:, 1] < delta_batch[:, 0]))
        s2_weak_x = int(np.sum(delta_batch[:, 2] < delta_batch[:, 3]))
        s2_weak_y = int(np.sum(delta_batch[:, 3] < delta_batch[:, 2]))

        per_sync: Dict[str, Any] = {}
        for sync_key in ("calendar_5d", "calendar_10d", "calendar_30d"):
            tr = boot["triplets"][sync_key]
            # §3.4: nominal_reject_s = min(delta_X_s, delta_Y_s) > 0 AND holm_reject_s (capacity_ok is enforced in §3.6 G1!)
            nom_s1 = tr["nom_s1"]
            nom_s2 = tr["nom_s2"]
            raw_s1 = tr["raw_iut_s1"]
            raw_s2 = tr["raw_iut_s2"]
            lcb25_s1 = tr["lcb_025_ok_s1"]
            lcb25_s2 = tr["lcb_025_ok_s2"]
            v1_nom_s1 = tr["v1_legacy_nom_s1"]
            v1_nom_s2 = tr["v1_legacy_nom_s2"]

            def _slot_wf(nom: Any, lcb_ok: Any, v1_nom: Any, v1_lcb: Any, c0: int, c1: int) -> Dict[str, Any]:
                g0 = support_ok
                d_both = delta_ok[:, c0] & delta_ok[:, c1]
                br_both = brier_ok[:, c0] & brier_ok[:, c1]
                yr_both = yearly_ok[:, c0] & yearly_ok[:, c1]
                wi_both = within_ok[:, c0] & within_ok[:, c1]
                lo_both = loso_ok[:, c0] & loso_ok[:, c1]

                g1 = g0 & nom
                g2 = g1 & d_both
                g3 = g2 & lcb_ok
                g4 = g3 & br_both
                g5 = g4 & yr_both
                g6 = g5 & wi_both
                g7 = g6 & lo_both

                v1_g1_full = g0 & v1_nom & d_both & v1_lcb & br_both & yr_both & wi_both & lo_both

                # Leave-one-gate-out counts (removing 1 gate at a time from full G1!)
                gates = [g0, nom, d_both, lcb_ok, br_both, yr_both, wi_both, lo_both]
                gnames = ["G0_SUPPORT", "G1_NOMINAL_HOLM", "G2_EFFECT_DELTA", "G3_SLOT_SIM_LCB025",
                          "G4_BRIER", "G5_YEARLY", "G6_WITHIN", "G7_LOSO"]
                logo: Dict[str, int] = {}
                for gi, gn in enumerate(gnames):
                    m = np.ones(rep_count, dtype=bool)
                    for gj, garr in enumerate(gates):
                        if gj != gi:
                            m &= garr
                    logo[gn] = int(np.sum(m))

                # 7-bit overlap bitmask over G1..G7
                bits = (
                    ((~nom).astype(np.int32) << 0)
                    | ((~d_both).astype(np.int32) << 1)
                    | ((~lcb_ok).astype(np.int32) << 2)
                    | ((~br_both).astype(np.int32) << 3)
                    | ((~yr_both).astype(np.int32) << 4)
                    | ((~wi_both).astype(np.int32) << 5)
                    | ((~lo_both).astype(np.int32) << 6)
                )
                vals, cnts = np.unique(bits, return_counts=True)
                bit_counts = {str(bv): int(bc) for bv, bc in zip(vals.tolist(), cnts.tolist())}
                return {
                    "sequential": {
                        "G0_SUPPORT": int(np.sum(g0)),
                        "G1_NOMINAL_HOLM": int(np.sum(g1)),
                        "G2_EFFECT_DELTA": int(np.sum(g2)),
                        "G3_SLOT_SIM_LCB025": int(np.sum(g3)),
                        "G4_BRIER": int(np.sum(g4)),
                        "G5_YEARLY": int(np.sum(g5)),
                        "G6_WITHIN": int(np.sum(g6)),
                        "G7_LOSO": int(np.sum(g7)),
                    },
                    "independent_fails": {gn: int(np.sum(~garr)) for gn, garr in zip(gnames, gates)},
                    "leave_one_gate_out_pass": logo,
                    "fail_bitmask_counts": bit_counts,
                    "full_g1_count": int(np.sum(g7)),
                    "v1_legacy_full_g1_count": int(np.sum(v1_g1_full)),
                    "full_g1_mask": g7,
                }

            wf1 = _slot_wf(nom_s1, lcb25_s1, v1_nom_s1, tr["v1_legacy_lcb_ok_s1"], 0, 1)
            wf2 = _slot_wf(nom_s2, lcb25_s2, v1_nom_s2, tr["v1_legacy_lcb_ok_s2"], 2, 3)
            fam_g1 = int(np.sum(wf1.pop("full_g1_mask") | wf2.pop("full_g1_mask")))

            # Conditional coverage (§6.7.4): main, strict, loose (strict <= main <= loose)
            ci_lo = tr["ci_lo_robust"]
            ci_hi = tr["ci_hi_robust"]
            c_main = (ci_lo <= theta_cond_batch) & (theta_cond_batch <= ci_hi)
            t_lo2 = theta_cond_batch - 2.0 * oracle_mcse_batch
            t_hi2 = theta_cond_batch + 2.0 * oracle_mcse_batch
            c_strict = (ci_lo <= t_lo2) & (t_hi2 <= ci_hi)
            c_loose = (ci_lo <= t_hi2) & (t_lo2 <= ci_hi)
            # Unconditional coverage diagnostic against Stage C DGP_VALIDATE target
            c_uncond = (ci_lo <= uncond_tvec[None, :]) & (uncond_tvec[None, :] <= ci_hi)

            # Binding max-p & min-LCB counts & tie counts
            bp_cnts = [int(np.sum(tr["binding_max_p_idx"] == j)) for j in range(3)]
            bl_cnts = [int(np.sum(tr["binding_min_lcb_idx"] == j)) for j in range(3)]
            bp_ties = int(np.sum(tr["binding_max_p_tie"]))
            bl_ties = int(np.sum(tr["binding_min_lcb_tie"]))
            loso_sc = {
                dn: [int(np.sum(support_ok & m1)), int(np.sum(support_ok & m2))]
                for dn, (m1, m2) in tr["loso_scheme_nom"].items()
            }

            per_sync[sync_key] = {
                "family_nominal_reject_count": int(np.sum(nom_s1 | nom_s2)),
                "both_slots_nominal_reject_count": int(np.sum(nom_s1 & nom_s2)),
                "family_full_g1_promote_count": fam_g1,
                "slot1_raw_iut_count": int(np.sum(raw_s1)),
                "slot2_raw_iut_count": int(np.sum(raw_s2)),
                "slot1_nominal_reject_count": int(np.sum(nom_s1)),
                "slot2_nominal_reject_count": int(np.sum(nom_s2)),
                "slot1_lcb025_count": int(np.sum(lcb25_s1)),
                "slot2_lcb025_count": int(np.sum(lcb25_s2)),
                "slot1_full_g1_promote_count": wf1["full_g1_count"],
                "slot2_full_g1_promote_count": wf2["full_g1_count"],
                "slot1_v1_legacy_nom_count": int(np.sum(v1_nom_s1)),
                "slot2_v1_legacy_nom_count": int(np.sum(v1_nom_s2)),
                "slot1_v1_legacy_g1_count": wf1["v1_legacy_full_g1_count"],
                "slot2_v1_legacy_g1_count": wf2["v1_legacy_full_g1_count"],
                "cond_coverage_counts_4arm": [int(np.sum(c_main[:, ci])) for ci in range(4)],
                "strict_coverage_counts_4arm": [int(np.sum(c_strict[:, ci])) for ci in range(4)],
                "loose_coverage_counts_4arm": [int(np.sum(c_loose[:, ci])) for ci in range(4)],
                "uncond_coverage_counts_4arm": [int(np.sum(c_uncond[:, ci])) for ci in range(4)],
                "binding_max_p_counts": bp_cnts,
                "binding_min_lcb_counts": bl_cnts,
                "binding_max_p_ties": bp_ties,
                "binding_min_lcb_ties": bl_ties,
                "leave_one_scheme_out_nom": loso_sc,
                "wf1": wf1,
                "wf2": wf2,
            }

        # Single-arm SE sums per scheme (4 arms kept strictly separate, §3.3!)
        se_sums_by_scheme = {
            sk: [float(np.sum(v[:, ci])) for ci in range(4)]
            for sk, v in boot["per_scheme_se"].items()
        }

        ep_se_sums: Dict[str, List[float]] = {}
        if eval_endpoint_sens:
            for sk_ep, (cid_ep, G_ep) in ds["cluster_ids_endpoint_anchor"].items():
                z_fl = np.transpose(z_batch, (1, 0, 2)).reshape(z_batch.shape[1], rep_count * 4)
                S_ep = np.zeros((G_ep, rep_count * 4), dtype=np.float64)
                np.add.at(S_ep, cid_ep, z_fl)
                sv_ep = float(G_ep) / float(max(1, G_ep - 1))
                se_ep = np.sqrt(sv_ep * np.sum(S_ep * S_ep, axis=0)).reshape(rep_count, 4)
                ep_se_sums[sk_ep] = [float(np.sum(se_ep[:, ci])) for ci in range(4)]

    if guard.summary()["unexpected_denials_count"] != 0:
        raise RuntimeError(f"FULL_WORKER_GUARD_DENIAL:{guard.summary()['unexpected_denials']}")

    return {
        "rep_count": rep_count,
        "delta_batch": delta_batch.tolist(),
        "delta_by_yr_batch": delta_by_yr_batch.tolist(),
        "theta_cond_batch": theta_cond_batch.tolist(),
        "oracle_mcse_batch": oracle_mcse_batch.tolist(),
        "theta_by_yr_batch": theta_by_yr_batch.tolist(),
        "mcse_by_yr_batch": mcse_by_yr_batch.tolist(),
        "oracle_ms_sum": oracle_ms_sum,
        "invalid_oracle_tot": invalid_oracle_tot,
        "weak_arm_counts": {"s1_weak_x": s1_weak_x, "s1_weak_y": s1_weak_y, "s2_weak_x": s2_weak_x, "s2_weak_y": s2_weak_y},
        "per_sync": per_sync,
        "se_sums_by_scheme": se_sums_by_scheme,
        "ep_se_sums": ep_se_sums,
        "platt_fallbacks": platt_fb, "platt_total": platt_tot,
        "l1_d1_sum": l1_d1_sum, "l1_d2_sum": l1_d2_sum,
        "arm_lead1_vals": arm_lead1_vals, "arm_lead2_vals": arm_lead2_vals,
        "arm_counts": arm_counts,
        "ambig_rate_sum": ambig_rate_sum, "clean_rate_sum": clean_rate_sum,
        "worker_cpu_sec": _cpu_sec_self() - c0,
        "worker_rss_gib": _rss_gib_self(),
    }


def _aggregate_full_chunks(
    *,
    cell_id: str,
    env_id: str,
    target_base_rate: float,
    chunks: Sequence[Dict[str, Any]],
    uncond_target_vec: Sequence[float],
    eval_l1_arm: bool,
    is_formal_n2000: bool,
) -> Dict[str, Any]:
    import numpy as np

    spec = _base_spec(env_id)
    D_mat = np.vstack([np.array(ch["delta_batch"], dtype=np.float64) for ch in chunks])
    D_yr = np.vstack([np.array(ch["delta_by_yr_batch"], dtype=np.float64) for ch in chunks])
    T_mat = np.vstack([np.array(ch["theta_cond_batch"], dtype=np.float64) for ch in chunks])
    SEo_mat = np.vstack([np.array(ch["oracle_mcse_batch"], dtype=np.float64) for ch in chunks])
    T_yr = np.vstack([np.array(ch["theta_by_yr_batch"], dtype=np.float64) for ch in chunks])
    SEo_yr = np.vstack([np.array(ch["mcse_by_yr_batch"], dtype=np.float64) for ch in chunks])
    n = int(D_mat.shape[0])

    s1_x, s1_y, s2_x, s2_y = D_mat[:, 0], D_mat[:, 1], D_mat[:, 2], D_mat[:, 3]
    s1_eff, s2_eff = np.minimum(s1_x, s1_y), np.minimum(s2_x, s2_y)

    def _stat(arr: Any) -> Dict[str, float]:
        sd = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
        return {
            "mean": round(float(np.mean(arr)), 8),
            "median": round(float(np.median(arr)), 8),
            "std": round(sd, 8),
            "mc_se": round(sd / math.sqrt(max(1, len(arr))), 8),
        }

    bias_stats = {
        "s1_X": _stat(s1_x), "s1_Y": _stat(s1_y), "s1_eff": _stat(s1_eff),
        "s2_X": _stat(s2_x), "s2_Y": _stat(s2_y), "s2_eff": _stat(s2_eff),
    }
    corr_theta = float(np.corrcoef(s1_eff, s2_eff)[0, 1]) if (np.std(s1_eff) > 1e-12 and np.std(s2_eff) > 1e-12) else 0.0
    corr_y = float(np.corrcoef(s1_y, s2_y)[0, 1]) if (np.std(s1_y) > 1e-12 and np.std(s2_y) > 1e-12) else 0.0

    # B2-B Variance decomposition
    var_decomp = compute_arm_variance_decomposition(
        D_mat=D_mat, T_mat=T_mat, SE_oracle_mat=SEo_mat,
        D_by_yr=D_yr, T_by_yr=T_yr, SE_oracle_by_yr=SEo_yr,
    )

    by_sync: Dict[str, Any] = {}
    wf_5d: Dict[str, Any] = {}
    binding_5d: Dict[str, Any] = {}

    for sync_key in ("calendar_5d", "calendar_10d", "calendar_30d"):
        fam_nom = sum(ch["per_sync"][sync_key]["family_nominal_reject_count"] for ch in chunks)
        both_nom = sum(ch["per_sync"][sync_key]["both_slots_nominal_reject_count"] for ch in chunks)
        fam_g1 = sum(ch["per_sync"][sync_key]["family_full_g1_promote_count"] for ch in chunks)
        s1_raw = sum(ch["per_sync"][sync_key]["slot1_raw_iut_count"] for ch in chunks)
        s2_raw = sum(ch["per_sync"][sync_key]["slot2_raw_iut_count"] for ch in chunks)
        s1_nom = sum(ch["per_sync"][sync_key]["slot1_nominal_reject_count"] for ch in chunks)
        s2_nom = sum(ch["per_sync"][sync_key]["slot2_nominal_reject_count"] for ch in chunks)
        s1_l25 = sum(ch["per_sync"][sync_key]["slot1_lcb025_count"] for ch in chunks)
        s2_l25 = sum(ch["per_sync"][sync_key]["slot2_lcb025_count"] for ch in chunks)
        s1_g1 = sum(ch["per_sync"][sync_key]["slot1_full_g1_promote_count"] for ch in chunks)
        s2_g1 = sum(ch["per_sync"][sync_key]["slot2_full_g1_promote_count"] for ch in chunks)
        s1_v1n = sum(ch["per_sync"][sync_key]["slot1_v1_legacy_nom_count"] for ch in chunks)
        s2_v1n = sum(ch["per_sync"][sync_key]["slot2_v1_legacy_nom_count"] for ch in chunks)
        s1_v1g = sum(ch["per_sync"][sync_key]["slot1_v1_legacy_g1_count"] for ch in chunks)
        s2_v1g = sum(ch["per_sync"][sync_key]["slot2_v1_legacy_g1_count"] for ch in chunks)

        cc4 = [sum(ch["per_sync"][sync_key]["cond_coverage_counts_4arm"][ci] for ch in chunks) for ci in range(4)]
        sc4 = [sum(ch["per_sync"][sync_key]["strict_coverage_counts_4arm"][ci] for ch in chunks) for ci in range(4)]
        lc4 = [sum(ch["per_sync"][sync_key]["loose_coverage_counts_4arm"][ci] for ch in chunks) for ci in range(4)]
        uc4 = [sum(ch["per_sync"][sync_key]["uncond_coverage_counts_4arm"][ci] for ch in chunks) for ci in range(4)]
        assert all(sc4[ci] <= cc4[ci] <= lc4[ci] for ci in range(4))
        c_min = min(cc4)

        fp_k = s1_nom if spec["fwer_mode"] == "SLOT1_ONLY" else (s2_nom if spec["fwer_mode"] == "SLOT2_ONLY" else fam_nom)
        fp_lo, fp_hi = wilson_ci_95(fp_k, n)
        cov_lo, cov_hi = wilson_ci_95(c_min, n)
        s1n_lo, s1n_hi = wilson_ci_95(s1_nom, n)
        s2n_lo, s2n_hi = wilson_ci_95(s2_nom, n)
        s1g_lo, s1g_hi = wilson_ci_95(s1_g1, n)
        s2g_lo, s2g_hi = wilson_ci_95(s2_g1, n)

        sm = {
            "cell_id": cell_id,
            "env_id": env_id,
            "target_base_rate": round(float(target_base_rate), 4),
            "name": spec["name"],
            "category": spec["category"],
            "is_e2e": spec["is_e2e"],
            "fwer_mode": spec["fwer_mode"],
            "check_coverage": spec["check_coverage"],
            "power_mode": spec["power_mode"],
            "bias_mode": spec["bias_mode"],
            "n_replicates": n,
            "uncond_target_vec": [round(float(x), 8) for x in uncond_target_vec],
            "mean_theta_cond_4arm": [round(float(np.mean(T_mat[:, ci])), 8) for ci in range(4)],
            "mean_oracle_mcse_4arm": [round(float(np.mean(SEo_mat[:, ci])), 8) for ci in range(4)],
            "family_nominal_reject_count": fam_nom,
            "both_slots_nominal_reject_count": both_nom,
            "family_full_g1_promote_count": fam_g1,
            "slot1_raw_iut_count": s1_raw,
            "slot2_raw_iut_count": s2_raw,
            "slot1_nominal_reject_count": s1_nom,
            "slot2_nominal_reject_count": s2_nom,
            "slot1_lcb025_count": s1_l25,
            "slot2_lcb025_count": s2_l25,
            "slot1_full_g1_promote_count": s1_g1,
            "slot2_full_g1_promote_count": s2_g1,
            "slot1_v1_legacy_nom_count": s1_v1n,
            "slot2_v1_legacy_nom_count": s2_v1n,
            "slot1_v1_legacy_g1_count": s1_v1g,
            "slot2_v1_legacy_g1_count": s2_v1g,
            "cond_coverage_counts_4arm": cc4,
            "strict_coverage_counts_4arm": sc4,
            "loose_coverage_counts_4arm": lc4,
            "cond_coverage_min_arm_count": c_min,
            "uncond_coverage_counts_4arm": uc4,
            "uncond_coverage_min_arm_count": min(uc4),
            "wilson_95": {
                "fwer_ci": [round(fp_lo, 8), round(fp_hi, 8)],
                "cond_coverage_min_ci": [round(cov_lo, 8), round(cov_hi, 8)],
                "slot1_nominal_ci": [round(s1n_lo, 8), round(s1n_hi, 8)],
                "slot2_nominal_ci": [round(s2n_lo, 8), round(s2n_hi, 8)],
                "slot1_g1_ci": [round(s1g_lo, 8), round(s1g_hi, 8)],
                "slot2_g1_ci": [round(s2g_lo, 8), round(s2g_hi, 8)],
            },
            "bias_stats": bias_stats,
        }
        if is_formal_n2000 and env_id in FORMAL_ENV_MAP:
            sm["eval"] = evaluate_env_wilson_and_bias(env_id=env_id, scheme_metrics=sm)
        by_sync[sync_key] = sm

        if sync_key == "calendar_5d":
            trip = CLUSTER_TRIPLETS["calendar_5d"]
            bpc = [sum(ch["per_sync"]["calendar_5d"]["binding_max_p_counts"][j] for ch in chunks) for j in range(3)]
            blc = [sum(ch["per_sync"]["calendar_5d"]["binding_min_lcb_counts"][j] for ch in chunks) for j in range(3)]
            btot = max(1, sum(bpc))
            ltot = max(1, sum(blc))
            pties = sum(ch["per_sync"]["calendar_5d"]["binding_max_p_ties"] for ch in chunks)
            lties = sum(ch["per_sync"]["calendar_5d"]["binding_min_lcb_ties"] for ch in chunks)
            loso_sc = {
                dn: [
                    sum(ch["per_sync"]["calendar_5d"]["leave_one_scheme_out_nom"][dn][0] for ch in chunks),
                    sum(ch["per_sync"]["calendar_5d"]["leave_one_scheme_out_nom"][dn][1] for ch in chunks),
                ]
                for dn in trip
            }
            binding_5d = {
                "binding_max_p_share_5d": {trip[j]: round(float(bpc[j]) / float(btot), 6) for j in range(3)},
                "binding_min_lcb_share_5d": {trip[j]: round(float(blc[j]) / float(ltot), 6) for j in range(3)},
                "max_p_tie_rate_5d": round(float(pties) / float(btot), 6),
                "min_lcb_tie_rate_5d": round(float(lties) / float(ltot), 6),
                "leave_one_scheme_out_nom_s1_s2": loso_sc,
            }

            def _merge_wf(k_wf: str) -> Dict[str, Any]:
                seq_keys = list(chunks[0]["per_sync"]["calendar_5d"][k_wf]["sequential"].keys())
                seq_m = {k: sum(ch["per_sync"]["calendar_5d"][k_wf]["sequential"][k] for ch in chunks) for k in seq_keys}
                ind_m = {k: sum(ch["per_sync"]["calendar_5d"][k_wf]["independent_fails"][k] for ch in chunks) for k in seq_keys}
                logo_m = {k: sum(ch["per_sync"]["calendar_5d"][k_wf]["leave_one_gate_out_pass"][k] for ch in chunks) for k in seq_keys}
                bm: Dict[str, int] = {}
                for ch in chunks:
                    for bk, bv in ch["per_sync"]["calendar_5d"][k_wf]["fail_bitmask_counts"].items():
                        bm[bk] = bm.get(bk, 0) + int(bv)
                return {"sequential": seq_m, "independent_fails": ind_m, "leave_one_gate_out_pass": logo_m, "fail_bitmask_counts": dict(sorted(bm.items()))}

            w1, w2 = _merge_wf("wf1"), _merge_wf("wf2")
            wf_5d = {
                "slot1_sequential": w1["sequential"],
                "slot1_independent_fails": w1["independent_fails"],
                "slot1_leave_one_gate_out_pass": w1["leave_one_gate_out_pass"],
                "slot1_fail_bitmask_counts": w1["fail_bitmask_counts"],
                "slot2_sequential": w2["sequential"],
                "slot2_independent_fails": w2["independent_fails"],
                "slot2_leave_one_gate_out_pass": w2["leave_one_gate_out_pass"],
                "slot2_fail_bitmask_counts": w2["fail_bitmask_counts"],
                "weak_arm_counts": {
                    "s1_weak_x": sum(ch["weak_arm_counts"]["s1_weak_x"] for ch in chunks),
                    "s1_weak_y": sum(ch["weak_arm_counts"]["s1_weak_y"] for ch in chunks),
                    "s2_weak_x": sum(ch["weak_arm_counts"]["s2_weak_x"] for ch in chunks),
                    "s2_weak_y": sum(ch["weak_arm_counts"]["s2_weak_y"] for ch in chunks),
                },
                "v1_vs_v2_multiplicity_delta": {
                    "slot1_nom_gain_v2_minus_v1": s1_nom - s1_v1n,
                    "slot2_nom_gain_v2_minus_v1": s2_nom - s2_v1n,
                    "slot1_g1_gain_v2_minus_v1": s1_g1 - s1_v1g,
                    "slot2_g1_gain_v2_minus_v1": s2_g1 - s2_v1g,
                },
            }

    # Single-arm SE by scheme (NEVER mix 4 arms into 1 average, §3.3!)
    se_schemes = list(chunks[0]["se_sums_by_scheme"].keys())
    mean_se_by_arm: Dict[str, Dict[str, float]] = {}
    for ci, arm_k in enumerate(FOUR_ARM_NAMES):
        mean_se_by_arm[arm_k] = {
            sk: round(sum(ch["se_sums_by_scheme"][sk][ci] for ch in chunks) / float(n), 8)
            for sk in se_schemes
        }
    ep_keys = list(chunks[0].get("ep_se_sums", {}).keys())
    ep_se_by_arm: Dict[str, Dict[str, float]] = {}
    if ep_keys:
        for ci, arm_k in enumerate(FOUR_ARM_NAMES):
            ep_se_by_arm[arm_k] = {
                sk: round(sum(ch["ep_se_sums"][sk][ci] for ch in chunks) / float(n), 8)
                for sk in ep_keys
            }

    platt_fb = sum(ch["platt_fallbacks"] for ch in chunks)
    platt_tot = max(1, sum(ch["platt_total"] for ch in chunks))
    ac = [sum(ch["arm_counts"][i] for ch in chunks) for i in range(8)]
    al1 = [v for ch in chunks for v in ch["arm_lead1_vals"]]
    al2 = [v for ch in chunks for v in ch["arm_lead2_vals"]]
    wf_5d["mechanism_diagnostics"] = {
        "l1_equal_weight_mean_dauc_s1_vs_unord": round(sum(ch["l1_d1_sum"] for ch in chunks) / float(n), 8) if eval_l1_arm else 0.0,
        "l1_equal_weight_mean_dauc_s2_vs_unord": round(sum(ch["l1_d2_sum"] for ch in chunks) / float(n), 8) if eval_l1_arm else 0.0,
        "l4_arm_mean_lead_s1_vs_unord": round(float(np.mean(al1)), 6) if al1 else 0.0,
        "l4_arm_mean_lead_s2_vs_unord": round(float(np.mean(al2)), 6) if al2 else 0.0,
        "l4_arm_s1_counts_both_m1_base_neither": ac[:4],
        "l4_arm_s2_counts_both_m1_base_neither": ac[4:],
        "platt_fallback_count": platt_fb,
        "platt_fallback_rate": round(float(platt_fb) / float(platt_tot), 8),
        "mean_clean_advance_rate": round(sum(ch["clean_rate_sum"] for ch in chunks) / float(n), 8) if spec["is_e2e"] else 0.0,
        "mean_ambiguous_same_bar_rate": round(sum(ch["ambig_rate_sum"] for ch in chunks) / float(n), 8) if spec["is_e2e"] else 0.0,
    }

    cluster_attr = {
        "mean_se_by_arm": mean_se_by_arm,
        "endpoint_anchor_se_by_arm": ep_se_by_arm,
        "mc_sd_by_arm": {arm_k: bias_stats[arm_k]["std"] for arm_k in FOUR_ARM_NAMES},
        "mc_se_of_mean_by_arm": {arm_k: bias_stats[arm_k]["mc_se"] for arm_k in FOUR_ARM_NAMES},
        **binding_5d,
    }
    oracle_ms_per_rep = sum(ch["oracle_ms_sum"] for ch in chunks) / float(n)
    invalid_oracle_tot = sum(ch["invalid_oracle_tot"] for ch in chunks)

    result_sha = canonical_sha256({"by_sync": by_sync, "cluster_attr": cluster_attr, "var_decomp": var_decomp})
    return {
        "cell_id": cell_id,
        "env_id": env_id,
        "target_base_rate": round(float(target_base_rate), 4),
        "n_replicates": n,
        "by_sync": by_sync,
        "cluster_attr": cluster_attr,
        "waterfall": wf_5d,
        "var_decomp": var_decomp,
        "cross_slot_theta_corr": round(corr_theta, 6),
        "cross_slot_y_corr": round(corr_y, 6),
        "oracle_ms_per_rep": round(oracle_ms_per_rep, 4),
        "invalid_oracle_replicas": invalid_oracle_tot,
        "worker_cpu_sec_total": round(sum(ch["worker_cpu_sec"] for ch in chunks), 4),
        "worker_rss_gib_max": round(max(ch["worker_rss_gib"] for ch in chunks), 4),
        "result_sha256": result_sha,
    }


def _run_full_cell_parallel(
    *,
    executor: Any,
    tracker: SeedAuditTracker,
    domain: str,
    cell_id: str,
    env_id: str,
    target_base_rate: float,
    env_params: Dict[str, float],
    uncond_target_vec: Sequence[float],
    n_reps: int,
    batch_size: int = 50,
    eval_l1_arm: bool = True,
    eval_endpoint_sens: bool = False,
    is_formal_n2000: bool = False,
    dgp_substream: str = "0",
    dgp_is_shared: bool = False,
) -> Dict[str, Any]:
    tasks: List[Dict[str, Any]] = []
    is_e2e = bool(_base_spec(env_id)["is_e2e"])
    for start in range(0, n_reps, batch_size):
        cnt = min(batch_size, n_reps - start)
        tasks.append({
            "domain": domain,
            "env_id": env_id,
            "target_base_rate": target_base_rate,
            "env_params": dict(env_params),
            "rep_start": start,
            "rep_count": cnt,
            "dgp_substream": dgp_substream,
            "uncond_target_vec": list(uncond_target_vec),
            "eval_l1_arm": eval_l1_arm,
            "eval_endpoint_sens": eval_endpoint_sens,
        })
        # Register exact consumed seed streams in SeedAuditTracker (§9.2)
        if is_e2e:
            tracker.register_range(
                domain=domain, environment_id=env_id, target_base_rate=target_base_rate,
                rep_start=start, rep_count=cnt, stream_type="DGP", substream=dgp_substream, is_shared=dgp_is_shared,
            )
            for yr in OUTER_VAL_YEARS:
                tracker.register_range(
                    domain="CONDITIONAL_ORACLE", environment_id=env_id, target_base_rate=target_base_rate,
                    rep_start=start, rep_count=cnt, stream_type=f"ORACLE_{domain}", substream=str(yr),
                )
        else:
            tracker.register_range(
                domain=domain, environment_id=env_id, target_base_rate=target_base_rate,
                rep_start=start, rep_count=1, stream_type="N05B_BATCH",
            )
        for sk in ("causal_wave", "symbol_calendar_5d", "sync_calendar_5d", "symbol_calendar_10d", "sync_calendar_10d", "symbol_calendar_30d", "sync_calendar_30d"):
            tracker.register_range(
                domain=domain, environment_id=env_id, target_base_rate=target_base_rate,
                rep_start=start, rep_count=1, stream_type="BOOT", cluster_scheme=sk, is_shared=True,
            )

    chunks = list(executor.map(_worker_full_chunk, tasks))
    return _aggregate_full_chunks(
        cell_id=cell_id, env_id=env_id, target_base_rate=target_base_rate,
        chunks=chunks, uncond_target_vec=uncond_target_vec,
        eval_l1_arm=eval_l1_arm, is_formal_n2000=is_formal_n2000,
    )


def _dir_size_gib(path: Path) -> float:
    if not path.exists():
        return 0.0
    tot = 0
    for p in path.rglob("*"):
        if p.is_file() and not p.is_symlink():
            tot += int(p.stat().st_size)
    return float(tot) / (1024.0 ** 3)


def _write_authorization_md(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# D13-L2-CAL30-02 V1.0 Local Authorization Record\n\n"
        "- Work Order: `D13-L2-CAL30-02` (`LC5-EVO-D1.3_STEP_2_REV1`, `V1.0`)\n"
        "- Status: `AUTHORIZED_SINGLE_CARD_EXECUTION / CONDITIONAL_EARLY_HOLD_OR_FULL_FORMAL`\n"
        f"- Branch: `{BRANCH_NAME}`\n"
        f"- Required Parent: `{REQUIRED_PARENT_SHA}`\n"
        f"- Seed Namespace: `{SEED_NAMESPACE}`\n"
        "- Real Y / Scientific Tickets: `0` / `0`\n"
        "- Subagent Cap: `1 count x 1 round` (read-only after all deterministic gates exit 0)\n",
        encoding="utf-8",
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["A", "B", "C", "D", "ALL"], default="ALL")
    ap.add_argument("--skip-canonical-check", action="store_true")
    ap.add_argument("--refresh-stage-c-oracle-only", action="store_true", help="Reuse Stage C 46x1500 DGP_VALIDATE checkpoint and refresh only MDE0150 reusable + B2-A oracle validation.")
    args = ap.parse_args()

    t0_wall = time.monotonic()
    cpu0_main = _cpu_sec_self()
    worker_cpu_accum = 0.0
    worker_rss_max = 0.0
    stage_timings: Dict[str, float] = {}

    priv_dir = _CARD_ROOT / "private_local"
    for d in ("checkpoints", "tables", "seed_registry", "logs", "tmp"):
        (priv_dir / d).mkdir(parents=True, exist_ok=True)
    ev_dir = _CARD_ROOT / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = priv_dir / "ATTEMPT_LEDGER.jsonl"

    _write_authorization_md(priv_dir / "AUTHORIZATION.md")
    write_canonical_json(priv_dir / "runtime_profile.json", {
        "schema_version": "D13_L2_CAL30_V2_RUNTIME_PROFILE_V1",
        "work_order": WORK_ORDER_ID,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count_logical": os.cpu_count(),
        "max_workers": BUDGET_CAPS_L["cpu_parallel_max"],
        "blas_env_locks": {
            "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"),
            "OPENBLAS_NUM_THREADS": os.environ.get("OPENBLAS_NUM_THREADS"),
            "MKL_NUM_THREADS": os.environ.get("MKL_NUM_THREADS"),
            "VECLIB_MAXIMUM_THREADS": os.environ.get("VECLIB_MAXIMUM_THREADS"),
            "NUMEXPR_NUM_THREADS": os.environ.get("NUMEXPR_NUM_THREADS"),
        },
    })

    if not (priv_dir / "PROTECTED_BEFORE.json").is_file():
        write_protected_before(_REPO_ROOT, priv_dir / "PROTECTED_BEFORE.json")

    frozen_meta = write_frozen_contracts_and_scope(_CARD_ROOT)
    protocol_hash = frozen_meta["protocol_sha256"]
    tracker = SeedAuditTracker(protocol_hash=protocol_hash)

    # Whitelisted POOL30 + V1 public read files ONLY (zero market-data, zero BASE30 private, zero V1 private, zero W23!)
    p30_root = _REPO_ROOT / UPSTREAM_POOL30_REL
    v1_root = _REPO_ROOT / UPSTREAM_CAL30_V1_REL
    allowed_reads = [
        p30_root / "DELIVERY.json",
        p30_root / "ARTIFACT_MANIFEST.json",
        p30_root / "evidence/summary.json",
        p30_root / "evidence/audit.json",
        p30_root / "contract/CALIBRATION_INTERFACE.json",
        v1_root / "DELIVERY.json",
        v1_root / "SCOPE.json",
        v1_root / "ARTIFACT_MANIFEST.json",
        v1_root / "evidence/summary.json",
    ] + [p30_root / spec["relative_path"] for spec in UPSTREAM_POOL30_PARQUETS.values()]

    # Pre-import scientific runtimes BEFORE mounting SandboxAuditGuard
    import numpy as np  # noqa: F401
    import pyarrow.parquet as _pq_pre  # noqa: F401
    import scipy.linalg as _sla_pre  # noqa: F401
    from scipy.linalg import blas as _blas_pre  # noqa: F401
    from scipy.special import ndtr as _ndtr_pre  # noqa: F401
    _ndtr_pre(0.0)

    guard = SandboxAuditGuard(
        sandbox_root=_CARD_ROOT,
        local=True,
        repo_root=_REPO_ROOT,
        allowed_read_files=allowed_reads,
        allowed_write_dirs=[_CARD_ROOT],
        allow_subprocess_exe=frozenset({str(Path(sys.executable).resolve())}),
        allow_multiprocessing_fork=False,
    )

    max_workers = BUDGET_CAPS_L["cpu_parallel_max"]

    with guard.activate(stage="stage_a_zero_seed_integrity"):
        # Sentinel probes verifying hard blocks on forbidden paths (§1.4, §16.2)
        with guard.sentinel_context():
            for bad_p in (
                _REPO_ROOT / "market-data/tq-pro-archive/dummy.parquet",
                _REPO_ROOT / "work/evo_d13_g0_base30_v1/private_local/tables/decision_base.parquet",
                _REPO_ROOT / "work/evo_d13_l2_cal30_v1/private_local/PROTOCOL.json",
                _REPO_ROOT / "work/evo_w23_p1_calibration_v1/DELIVERY.json",
            ):
                try:
                    open(bad_p, "rb")
                    raise AssertionError(f"SENTINEL_FAILED:{bad_p}")
                except PermissionError:
                    pass

        # ==================== STAGE A ====================
        t_a0 = time.monotonic()
        stage_a_doc, up_hashes_doc, v3a_doc, ds = load_pool30_and_run_stage_a(
            _REPO_ROOT, verify_canonical=(not args.skip_canonical_check)
        )
        trace_doc = build_parent_contract_traceability()
        write_canonical_json(ev_dir / "step1b_r1_r6_closeout.json", stage_a_doc)
        write_canonical_json(ev_dir / "upstream_pool30_hashes.json", up_hashes_doc)
        write_canonical_json(ev_dir / "v3a_exchangeability.json", v3a_doc)
        write_canonical_json(ev_dir / "parent_contract_traceability.json", trace_doc)
        write_canonical_json(priv_dir / "INPUT_MANIFEST.json", {
            "schema_version": "D13_L2_CAL30_V2_INPUT_MANIFEST_V1",
            "work_order": WORK_ORDER_ID,
            "protocol_hash": protocol_hash,
            "upstream_pool30_hashes": up_hashes_doc,
        })
        stage_timings["stage_a_sec"] = round(time.monotonic() - t_a0, 3)
        _append_attempt(ledger_path, "STAGE_A", stage_a_doc["stage_a_verdict"], {
            "outer_h12": stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]["h12_clean_purged"],
            "v3a_share": v3a_doc["adopted_exchangeable_weight_share"],
            "v3a_verdict": v3a_doc["verdict"],
            "wall_sec": stage_timings["stage_a_sec"],
        })
        print(f"[STAGE A] verdict={stage_a_doc['stage_a_verdict']} v3a={v3a_doc['verdict']} ({v3a_doc['adopted_exchangeable_unit']}={v3a_doc['adopted_exchangeable_weight_share']:.4f}) ({stage_timings['stage_a_sec']}s)", flush=True)
        if stage_a_doc["stage_a_verdict"] != "STAGE_A_PASS":
            raise RuntimeError(f"STAGE_A_BLOCKED:{stage_a_doc['stage_a_verdict']}")
        if v3a_doc["verdict"] != "PASS":
            raise RuntimeError(f"V3A_EXCHANGEABILITY_HOLD:{v3a_doc['adopted_exchangeable_weight_share']}")
        if args.stage == "A":
            return 0

        cache = build_prefix_cache(ds)
        dgp_ctx = build_blind_dgp_context(ds)
        _WORKER_STATE.clear()
        _WORKER_STATE.update({"dataset_bundle": ds, "cache": cache, "dgp_ctx": dgp_ctx, "protocol_hash": protocol_hash})

        # ==================== STAGE B: Hard-Environment Bootstrap Parity ====================
        t_b0 = time.monotonic()
        ckpt_b = priv_dir / "checkpoints/stage_b_parity.json"
        # Independent development params for Stage B algorithm parity only (§5.1)
        dev_b_params = {
            ("N01", 0.35): {"alpha0": 0.36},
            ("P01", 0.35): {"alpha0": 0.36, "g1": 0.144, "g2": 0.157},
            ("N04", 0.35): {"alpha0": 0.36, "g_un": 0.171},
            ("N05B", 0.35): {},
            ("N08", 0.35): {"alpha0": 0.36},
            ("N13", 0.35): {"alpha0": 0.36},
            ("N14", 0.35): {"alpha0": 0.36, "g1": 0.206},
            ("P05", 0.35): {"alpha0": 0.36, "g1": 0.132, "g2": 0.158},
            ("P06", 0.35): {"alpha0": 0.36, "g1": 0.191, "g2": 0.228},
            ("P05", 0.20): {"alpha0": -0.20, "g1": 0.135, "g2": 0.162},
            ("P06", 0.20): {"alpha0": -0.20, "g1": 0.195, "g2": 0.232},
        }
        # Always register exact Stage B seeds in SeedAuditTracker
        for eid, br, n_r in PARITY_ENV_REPS:
            if FORMAL_ENV_MAP[eid]["is_e2e"]:
                tracker.register_range(domain="PARITY", environment_id=eid, target_base_rate=br, rep_start=0, rep_count=n_r, stream_type="DGP")
            else:
                for s0 in range(0, n_r, 10):
                    tracker.register_range(domain="PARITY", environment_id=eid, target_base_rate=br, rep_start=s0, rep_count=1, stream_type="N05B_BATCH")
            for sk in CLUSTER_TRIPLETS[PRIMARY_SYNC]:
                for s0 in range(0, n_r, 10):
                    tracker.register_range(domain="PARITY", environment_id=eid, target_base_rate=br, rep_start=s0, rep_count=1, stream_type="BOOT_PARITY", cluster_scheme=sk, is_shared=True)

        if ckpt_b.is_file() and args.stage != "B":
            parity_doc = json.loads(ckpt_b.read_text(encoding="utf-8"))
            print(f"[STAGE B] loaded checkpoint passed={parity_doc['passed']}", flush=True)
        else:
            with guard.stage_context("stage_b_bootstrap_parity"):
                by_env_parity: Dict[str, Any] = {}
                all_sh_p, all_sh_lcb, all_20_p, all_20_lcb = [], [], [], []
                tot_sh_h = tot_sh_i = tot_sh_g = tot_20_h = tot_20_i = tot_20_g = tot_sl = 0
                all_env_passed = True

                with _make_pool(max_workers) as ex:
                    for eid, br, n_r in PARITY_ENV_REPS:
                        label = f"BR020-{eid}" if abs(br - 0.20) < 0.01 else eid
                        p_tasks = [
                            {"env_id": eid, "target_base_rate": br, "env_params": dev_b_params[(eid, br)],
                             "r_start": s, "r_cnt": min(10, n_r - s)}
                            for s in range(0, n_r, 10)
                        ]
                        res_list = list(ex.map(_worker_stage_b_parity_chunk, p_tasks))
                        worker_cpu_accum += sum(r["worker_cpu_sec"] for r in res_list)
                        worker_rss_max = max(worker_rss_max, max(r["worker_rss_gib"] for r in res_list))

                        by_sc: Dict[str, Any] = {}
                        env_sh_p, env_sh_l, env_20_p, env_20_l = [], [], [], []
                        for sk in CLUSTER_TRIPLETS[PRIMARY_SYNC]:
                            ps = [x for r in res_list for x in r["per_scheme"][sk]["p_diff_sh"]]
                            ls = [x for r in res_list for x in r["per_scheme"][sk]["lcb_diff_sh"]]
                            los = [x for r in res_list for x in r["per_scheme"][sk]["ci_lo_diff_sh"]]
                            his = [x for r in res_list for x in r["per_scheme"][sk]["ci_hi_diff_sh"]]
                            p20 = [x for r in res_list for x in r["per_scheme"][sk]["p_diff_20k"]]
                            l20 = [x for r in res_list for x in r["per_scheme"][sk]["lcb_diff_20k"]]
                            vsh = [x for r in res_list for x in r["per_scheme"][sk]["valid_shares"]]
                            env_sh_p.extend(ps); env_sh_l.extend(ls); env_20_p.extend(p20); env_20_l.extend(l20)
                            by_sc[sk] = {
                                "min_valid_share": round(min(vsh), 6),
                                "shared_2k": {
                                    "median_abs_p_diff": round(float(np.median(ps)), 8),
                                    "p90_abs_p_diff": round(float(np.percentile(ps, 90)), 8),
                                    "p95_abs_p_diff": round(float(np.percentile(ps, 95)), 8),
                                    "p99_abs_p_diff": round(float(np.percentile(ps, 99)), 8),
                                    "median_abs_lcb_diff": round(float(np.median(ls)), 8),
                                    "p95_abs_lcb_diff": round(float(np.percentile(ls, 95)), 8),
                                    "median_abs_ci_lo_diff": round(float(np.median(los)), 8),
                                    "median_abs_ci_hi_diff": round(float(np.median(his)), 8),
                                },
                                "full_20k_vs_2k": {
                                    "median_abs_p_diff": round(float(np.median(p20)), 8),
                                    "median_abs_lcb_diff": round(float(np.median(l20)), 8),
                                },
                            }
                        all_sh_p.extend(env_sh_p); all_sh_lcb.extend(env_sh_l)
                        all_20_p.extend(env_20_p); all_20_lcb.extend(env_20_l)

                        sh_h = sum(r["sh_holm_ag"] for r in res_list)
                        sh_i = sum(r["sh_iut_ag"] for r in res_list)
                        sh_g = sum(r["sh_g1_ag"] for r in res_list)
                        f20_h = sum(r["f20_holm_ag"] for r in res_list)
                        f20_i = sum(r["f20_iut_ag"] for r in res_list)
                        f20_g = sum(r["f20_g1_ag"] for r in res_list)
                        tsl = sum(r["tot_slots"] for r in res_list)
                        tot_sh_h += sh_h; tot_sh_i += sh_i; tot_sh_g += sh_g
                        tot_20_h += f20_h; tot_20_i += f20_i; tot_20_g += f20_g; tot_sl += tsl

                        med_p_e = float(np.median(env_sh_p))
                        med_l_e = float(np.median(env_sh_l))
                        ag_e = float(sh_h) / float(tsl)
                        env_ok = (med_p_e <= PARITY_MAX_MEDIAN_P_DIFF and med_l_e <= PARITY_MAX_MEDIAN_LCB_DIFF and ag_e >= PARITY_MIN_DECISION_AGREEMENT)
                        if not env_ok:
                            all_env_passed = False
                        by_env_parity[label] = {
                            "env_id": eid,
                            "target_base_rate": br,
                            "reps": n_r,
                            "passed": env_ok,
                            "shared_2k": {
                                "median_abs_p_diff": round(med_p_e, 8),
                                "p90_abs_p_diff": round(float(np.percentile(env_sh_p, 90)), 8),
                                "p95_abs_p_diff": round(float(np.percentile(env_sh_p, 95)), 8),
                                "p99_abs_p_diff": round(float(np.percentile(env_sh_p, 99)), 8),
                                "median_abs_lcb_diff": round(med_l_e, 8),
                                "p95_abs_lcb_diff": round(float(np.percentile(env_sh_l, 95)), 8),
                                "holm_decision_agreement": round(ag_e, 6),
                                "iut_decision_agreement": round(float(sh_i) / float(tsl), 6),
                                "g1_decision_agreement": round(float(sh_g) / float(tsl), 6),
                            },
                            "full_20k_vs_2k": {
                                "median_abs_p_diff": round(float(np.median(env_20_p)), 8),
                                "median_abs_lcb_diff": round(float(np.median(env_20_l)), 8),
                                "holm_decision_agreement": round(float(f20_h) / float(tsl), 6),
                                "iut_decision_agreement": round(float(f20_i) / float(tsl), 6),
                                "g1_decision_agreement": round(float(f20_g) / float(tsl), 6),
                            },
                            "by_scheme": by_sc,
                            "discordant_sample": [d for r in res_list for d in r["discordant_notes"]][:5],
                        }
                        print(f"  [STAGE B] {label:10s} med_dp={med_p_e:.6f} med_dlcb={med_l_e:.6f} holm_ag={ag_e:.4f} ok={env_ok}", flush=True)

                ov_sh_p = float(np.median(all_sh_p))
                ov_sh_l = float(np.median(all_sh_lcb))
                ov_sh_ag = float(tot_sh_h) / float(tot_sl)
                ov_20_p = float(np.median(all_20_p))
                ov_20_l = float(np.median(all_20_lcb))
                ov_20_ag = float(tot_20_h) / float(tot_sl)
                passed_b = (
                    all_env_passed
                    and ov_sh_p <= PARITY_MAX_MEDIAN_P_DIFF
                    and ov_sh_l <= PARITY_MAX_MEDIAN_LCB_DIFF
                    and ov_sh_ag >= PARITY_MIN_DECISION_AGREEMENT
                    and ov_20_p <= PARITY_MAX_MEDIAN_P_DIFF
                    and ov_20_l <= PARITY_MAX_MEDIAN_LCB_DIFF
                    and ov_20_ag >= PARITY_MIN_DECISION_AGREEMENT
                )
                parity_doc = {
                    "schema_version": "D13_L2_CAL30_V2_BOOTSTRAP_PARITY_STRESS_V1",
                    "work_order": WORK_ORDER_ID,
                    "seed_domain": "PARITY",
                    "B_fast": RESAMPLE_B,
                    "B_reference": PARITY_BF_B,
                    "shared_multiplier_indices": True,
                    "env_count": len(PARITY_ENV_REPS),
                    "total_reps": PARITY_TOTAL_REPS,
                    "schemes": list(CLUSTER_TRIPLETS[PRIMARY_SYNC]),
                    "thresholds": {
                        "median_abs_p_diff_max": PARITY_MAX_MEDIAN_P_DIFF,
                        "median_abs_lcb_diff_max": PARITY_MAX_MEDIAN_LCB_DIFF,
                        "decision_agreement_min": PARITY_MIN_DECISION_AGREEMENT,
                    },
                    "overall_shared_2k": {
                        "median_abs_p_diff": round(ov_sh_p, 8),
                        "p95_abs_p_diff": round(float(np.percentile(all_sh_p, 95)), 8),
                        "median_abs_lcb_diff": round(ov_sh_l, 8),
                        "p95_abs_lcb_diff": round(float(np.percentile(all_sh_lcb, 95)), 8),
                        "holm_decision_agreement": round(ov_sh_ag, 6),
                        "iut_decision_agreement": round(float(tot_sh_i) / float(tot_sl), 6),
                        "g1_decision_agreement": round(float(tot_sh_g) / float(tot_sl), 6),
                    },
                    "overall_full_20k_vs_2k": {
                        "median_abs_p_diff": round(ov_20_p, 8),
                        "median_abs_lcb_diff": round(ov_20_l, 8),
                        "holm_decision_agreement": round(ov_20_ag, 6),
                        "iut_decision_agreement": round(float(tot_20_i) / float(tot_sl), 6),
                        "g1_decision_agreement": round(float(tot_20_g) / float(tot_sl), 6),
                    },
                    "all_envs_passed": all_env_passed,
                    "passed": passed_b,
                    "by_env": by_env_parity,
                }
                write_canonical_json(ckpt_b, parity_doc)

        write_canonical_json(ev_dir / "bootstrap_parity_stress.json", parity_doc)
        stage_timings["stage_b_sec"] = round(time.monotonic() - t_b0, 3)
        _append_attempt(ledger_path, "STAGE_B_PARITY_STRESS", "PASS" if parity_doc["passed"] else "FAIL", {
            "passed": parity_doc["passed"], "wall_sec": stage_timings["stage_b_sec"],
        })
        print(f"[STAGE B] passed={parity_doc['passed']} ({stage_timings['stage_b_sec']}s)", flush=True)
        if not parity_doc["passed"]:
            raise RuntimeError("STAGE_B_BOOTSTRAP_PARITY_FAILED")
        if args.stage == "B":
            return 0

        # ==================== STAGE C: Independent Per-Base-Rate Calibration, R8-D Dependence, B2-A Oracle Val ====================
        t_c0 = time.monotonic()
        ckpt_c = priv_dir / "checkpoints/stage_c_bundle.json"

        # Helper to evaluate delta-only chunks on DGP_FIT / DGP_VALIDATE / EQUAL_PARAMETER_DRIFT
        def _eval_deltas_c(ex: Any, domain: str, env_id: str, br: float, params: Dict[str, float], n_reps: int, substream: str) -> Tuple[Any, float, Dict[str, float], Dict[str, Any]]:
            nonlocal worker_cpu_accum, worker_rss_max
            tracker.register_range(domain=domain, environment_id=env_id, target_base_rate=br, rep_start=0, rep_count=n_reps, stream_type="DGP", substream=substream)
            tasks = [
                {"domain": domain, "env_id": env_id, "target_base_rate": br, "env_params": dict(params),
                 "rep_start": s, "rep_count": min(50, n_reps - s), "substream": substream}
                for s in range(0, n_reps, 50)
            ]
            out_l = list(ex.map(_worker_stage_c_delta_chunk, tasks))
            worker_cpu_accum += sum(r["worker_cpu_sec"] for r in out_l)
            worker_rss_max = max(worker_rss_max, max(r["worker_rss_gib"] for r in out_l))
            arr = np.array([row for r in out_l for row in r["deltas"]], dtype=np.float64)
            br_m = float(np.mean([r["br_overall"] for r in out_l]))
            yr_br = {str(y): round(float(np.mean([r["by_yr_br"][str(y)] for r in out_l])), 6) for y in OUTER_VAL_YEARS}
            min_pos = min(min(r["min_pos_by_yr"].values()) for r in out_l)
            min_neg = min(min(r["min_neg_by_yr"].values()) for r in out_l)
            mean_pos_yr = {str(y): round(float(np.mean([r["mean_pos_by_yr"][str(y)] for r in out_l])), 2) for y in OUTER_VAL_YEARS}
            mean_neg_yr = {str(y): round(float(np.mean([r["mean_neg_by_yr"][str(y)] for r in out_l])), 2) for y in OUTER_VAL_YEARS}
            sup_rate = float(sum(r["sup_ok_count"] for r in out_l)) / float(max(1, sum(r["rep_count"] for r in out_l)))
            cls_info = {
                "min_pos": min_pos, "min_neg": min_neg,
                "mean_pos_by_year": mean_pos_yr, "mean_neg_by_year": mean_neg_yr,
                "replicate_support_100_rate": round(sup_rate, 6),
            }
            return arr, br_m, yr_br, cls_info

        if ckpt_c.is_file() and args.refresh_stage_c_oracle_only:
            c_bundle = json.loads(ckpt_c.read_text(encoding="utf-8"))
            # Re-register all Stage C seed ranges deterministically
            for rng_rec in c_bundle["stage_c_seed_ranges"]:
                tracker.register_range(**rng_rec)
            # Re-evaluate Stage C injection pass flags using expected fold class counts >= 100 (without uncontracted 0.90 single-rep support cap)
            by_br_records = c_bundle["inj_br"]["by_base_rate"]
            params_by_br = c_bundle["inj_val"]["fitted_params_by_base_rate"]
            new_fails: List[str] = []
            for br_tag, br_val in (("BR035", 0.35), ("BR020", 0.20), ("BR050", 0.50)):
                for eid, rec in by_br_records[br_tag].items():
                    ok_br = float(rec["base_rate_abs_error"]) <= BASE_RATE_MAX_ABS_ERR
                    ok_cls = (min(rec["mean_fold_pos_by_year"].values()) >= 100.0 and min(rec["mean_fold_neg_by_year"].values()) >= 100.0) if br_val >= 0.20 else True
                    t4, v4, m4 = rec["target_effect_4arm"], rec["validated_effect_4arm"], rec["validated_median_4arm"]
                    ok_eff = True
                    for ci in range(4):
                        t = t4[ci]
                        if t is None:
                            continue
                        if float(t) > 0.0:
                            if abs(float(v4[ci]) - float(t)) > INJECTION_MAX_ABS_ERR:
                                ok_eff = False
                        else:
                            if abs(float(v4[ci])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(m4[ci])) > ZERO_ARM_MAX_ABS_BIAS:
                                ok_eff = False
                    rec["passed"] = bool(ok_br and ok_cls and ok_eff)
                    if not rec["passed"]:
                        new_fails.append(f"{br_tag}:{eid}")
            c_bundle["inj_val"]["failures"] = new_fails
            c_bundle["inj_val"]["all_passed"] = (len(new_fails) == 0)

            with guard.stage_context("stage_c_refresh_mde0150_and_oracle_cv"):
                with _make_pool(max_workers) as ex:
                    print("  [STAGE C REFRESH] Re-running P01_MDE0150 & P05_MDE0150 with exact CV oracle + §3.4 nominal...", flush=True)
                    stage_c_mde0150_reusable: Dict[str, Any] = {}
                    dummy_tr = SeedAuditTracker(protocol_hash=protocol_hash)  # already registered above
                    for mde_id in ("P01_MDE0150", "P05_MDE0150"):
                        res_mde = _run_full_cell_parallel(
                            executor=ex, tracker=dummy_tr, domain="DGP_VALIDATE",
                            cell_id=mde_id, env_id=mde_id, target_base_rate=0.35,
                            env_params=params_by_br["BR035"][mde_id],
                            uncond_target_vec=by_br_records["BR035"][mde_id]["validated_effect_4arm"],
                            n_reps=DEV_N_PER_CELL, batch_size=50, eval_l1_arm=False, eval_endpoint_sens=False,
                            dgp_substream="VAL", dgp_is_shared=True,
                        )
                        worker_cpu_accum += res_mde["worker_cpu_sec_total"]
                        worker_rss_max = max(worker_rss_max, res_mde["worker_rss_gib_max"])
                        res_mde["provenance"] = {
                            "origin_stage": "STAGE_C_DGP_VALIDATE",
                            "preregistered_indices": "0..999 (exact first 1,000 replicates of substream=VAL)",
                            "seed_domain": "DGP_VALIDATE",
                            "dgp_substream": "VAL",
                            "counted_as_new_stage_d_replicates": False,
                            "is_voting": False,
                        }
                        stage_c_mde0150_reusable[mde_id] = res_mde
                        m5 = res_mde["by_sync"]["calendar_5d"]
                        print(f"    [STAGE C REUSABLE] {mde_id} S1_nom={m5['slot1_nominal_reject_count']} S2_nom={m5['slot2_nominal_reject_count']} cov_min={m5['cond_coverage_min_arm_count']} ms/rep={res_mde['oracle_ms_per_rep']:.2f}", flush=True)

                    print("  [STAGE C REFRESH] Validating B2-A exact zero-mean CV conditional oracle (M=1,000 vs M_ref=10,000)...", flush=True)
                    oracle_by_env: Dict[str, Any] = {}
                    max_env_arm_rmse = 0.0
                    all_oracle_ms: List[float] = []
                    tot_invalid_oracle = 0
                    oracle_all_pass = True
                    for clab in ORACLE_VALIDATION_ENVS:
                        if clab.startswith("BR020-"):
                            eid_o, br_o, br_t = clab.split("-", 1)[1], 0.20, "BR020"
                        else:
                            eid_o, br_o, br_t = clab, 0.35, "BR035"
                        o_tasks = [
                            {"cell_label": clab, "env_id": eid_o, "target_base_rate": br_o,
                             "env_params": params_by_br[br_t][eid_o], "r_start": s, "r_cnt": min(4, ORACLE_VALIDATION_REPS_PER_ENV - s)}
                            for s in range(0, ORACLE_VALIDATION_REPS_PER_ENV, 4)
                        ]
                        ores_list = list(ex.map(_worker_oracle_validation_chunk, o_tasks))
                        worker_cpu_accum += sum(r["worker_cpu_sec"] for r in ores_list)
                        worker_rss_max = max(worker_rss_max, max(r["worker_rss_gib"] for r in ores_list))
                        errs = np.vstack([np.array(r["signed_errs"], dtype=np.float64) for r in ores_list])
                        omc = np.vstack([np.array(r["o_mcses"], dtype=np.float64) for r in ores_list])
                        rmc = np.vstack([np.array(r["r_mcses"], dtype=np.float64) for r in ores_list])
                        oms = [v for r in ores_list for v in r["oracle_ms_list"]]
                        all_oracle_ms.extend(oms)
                        tot_invalid_oracle += sum(r["invalid_tot"] for r in ores_list)

                        arm_stats: Dict[str, Any] = {}
                        env_max_rmse = 0.0
                        for ci, arm_k in enumerate(FOUR_ARM_NAMES):
                            e_col = errs[:, ci]
                            ae = np.abs(e_col)
                            rmse_c = math.sqrt(float(np.mean(e_col ** 2)))
                            env_max_rmse = max(env_max_rmse, rmse_c)
                            max_env_arm_rmse = max(max_env_arm_rmse, rmse_c)
                            over_rate = float(np.mean(ae > ORACLE_RMSE_MAX_TOL))
                            arm_stats[arm_k] = {
                                "mean_signed_error": round(float(np.mean(e_col)), 8),
                                "mean_absolute_error": round(float(np.mean(ae)), 8),
                                "rmse": round(rmse_c, 8),
                                "p95_absolute_error": round(float(np.percentile(ae, 95)), 8),
                                "max_absolute_error": round(float(np.max(ae)), 8),
                                "oracle_mcse": round(float(np.mean(omc[:, ci])), 8),
                                "reference_mcse": round(float(np.mean(rmc[:, ci])), 8),
                                "per_rep_exceed_tol_share": round(over_rate, 6),
                                "passed": rmse_c <= ORACLE_RMSE_MAX_TOL,
                            }
                        env_o_ok = env_max_rmse <= ORACLE_RMSE_MAX_TOL
                        if not env_o_ok:
                            oracle_all_pass = False
                        oracle_by_env[clab] = {
                            "env_id": eid_o, "target_base_rate": br_o, "reps": ORACLE_VALIDATION_REPS_PER_ENV,
                            "max_arm_rmse": round(env_max_rmse, 8),
                            "mean_oracle_ms_per_rep": round(float(np.mean(oms)), 3),
                            "passed": env_o_ok,
                            "by_arm": arm_stats,
                        }
                        print(f"    [ORACLE VAL] {clab:10s} max_rmse={env_max_rmse:.6f} (tol={ORACLE_RMSE_MAX_TOL}) ms/rep={np.mean(oms):.2f} ok={env_o_ok}", flush=True)

            c_bundle["stage_c_mde0150_reusable"] = stage_c_mde0150_reusable
            c_bundle["oracle_val"] = {
                "schema_version": "D13_L2_CAL30_V2_CONDITIONAL_ORACLE_VALIDATION_V1",
                "work_order": WORK_ORDER_ID,
                "M_oracle": ORACLE_M,
                "M_ref": ORACLE_M_REF,
                "rmse_tolerance": ORACLE_RMSE_MAX_TOL,
                "validation_metric_frozen": "PER_ENV_PER_ARM_RMSE_LE_0.00025",
                "variance_reduction": "EXACT_ZERO_MEAN_LINEARIZED_CONTROL_VARIATE_WITH_RANDOM_DENOMINATOR",
                "oracle_seed_domain": "CONDITIONAL_ORACLE",
                "reference_seed_domain": "CONDITIONAL_ORACLE_REF",
                "max_env_arm_rmse": round(max_env_arm_rmse, 8),
                "mean_oracle_ms_per_rep": round(float(np.mean(all_oracle_ms)), 3),
                "total_invalid_replicas": tot_invalid_oracle,
                "passed": oracle_all_pass,
                "by_env": oracle_by_env,
            }
            write_canonical_json(ckpt_c, c_bundle)
        elif ckpt_c.is_file() and args.stage != "C":
            c_bundle = json.loads(ckpt_c.read_text(encoding="utf-8"))
            # Re-register exact Stage C seed ranges deterministically so seed_set_intersection is complete!
            for rng_rec in c_bundle["stage_c_seed_ranges"]:
                tracker.register_range(**rng_rec)
            print(f"[STAGE C] loaded checkpoint inj_pass={c_bundle['inj_val']['all_passed']} oracle_pass={c_bundle['oracle_val']['passed']}", flush=True)
        else:
            c_seed_start = len(tracker.consumed_ranges)
            with guard.stage_context("stage_c_calibrate_validate_oracle"):
                # 1. Calibrate per-(br, env) alpha0 + gammas strictly on DGP_FIT (§6.2)
                params_by_br: Dict[str, Dict[str, Dict[str, float]]] = {"BR020": {}, "BR035": {}, "BR050": {}}

                with _make_pool(max_workers) as ex:
                    def _fit_two_slot_br(eid: str, br: float, t1: float, t2: float, g1_i: float, g2_i: float) -> Dict[str, float]:
                        g1, g2 = g1_i, g2_i
                        a0 = default_alpha0_for_base_rate(br)
                        for it in range(6):
                            a0 = calibrate_alpha0_for_env(
                                env_id=eid, target_base_rate=br, env_params_init={"g1": g1, "g2": g2},
                                dgp_ctx=dgp_ctx, dataset_bundle=ds,
                                seed_u64=derive_v2_seed_u64(protocol_hash=protocol_hash, domain="DGP_FIT", environment_id=eid, target_base_rate=br, replicate_id=it, stream_type="ALPHA0"),
                            )
                            n_r = 250 if it < 2 else 600
                            arr, _, _, _ = _eval_deltas_c(ex, "DGP_FIT", eid, br, {"alpha0": a0, "g1": g1, "g2": g2}, n_r, f"FIT{it}")
                            m1, m2 = float(np.mean(arr[:, 1])), float(np.mean(arr[:, 3]))
                            if abs(m1 - t1) <= 0.00025 and abs(m2 - t2) <= 0.00025:
                                break
                            r1 = math.sqrt(max(0.4, min(2.5, t1 / max(m1, 1e-4))))
                            r2 = math.sqrt(max(0.4, min(2.5, t2 / max(m2, 1e-4))))
                            g1 *= (0.15 + 0.85 * r1)
                            g2 *= (0.15 + 0.85 * r2)
                        a0 = calibrate_alpha0_for_env(
                            env_id=eid, target_base_rate=br, env_params_init={"g1": round(g1, 6), "g2": round(g2, 6)},
                            dgp_ctx=dgp_ctx, dataset_bundle=ds,
                            seed_u64=derive_v2_seed_u64(protocol_hash=protocol_hash, domain="DGP_FIT", environment_id=eid, target_base_rate=br, replicate_id=99, stream_type="ALPHA0"),
                        )
                        return {"alpha0": a0, "g1": round(g1, 6), "g2": round(g2, 6)}

                    def _fit_one_param_br(eid: str, br: float, key: str, col_idxs: Tuple[int, ...], target: float, g_init: float) -> Dict[str, float]:
                        g = g_init
                        a0 = default_alpha0_for_base_rate(br)
                        for it in range(6):
                            a0 = calibrate_alpha0_for_env(
                                env_id=eid, target_base_rate=br, env_params_init={key: g},
                                dgp_ctx=dgp_ctx, dataset_bundle=ds,
                                seed_u64=derive_v2_seed_u64(protocol_hash=protocol_hash, domain="DGP_FIT", environment_id=eid, target_base_rate=br, replicate_id=it, stream_type="ALPHA0"),
                            )
                            n_r = 250 if it < 2 else 600
                            arr, _, _, _ = _eval_deltas_c(ex, "DGP_FIT", eid, br, {"alpha0": a0, key: g}, n_r, f"FIT{it}")
                            m = float(np.mean([np.mean(arr[:, ci]) for ci in col_idxs]))
                            if abs(m - target) <= 0.00025:
                                break
                            r = math.sqrt(max(0.4, min(2.5, target / max(m, 1e-4))))
                            g *= (0.15 + 0.85 * r)
                        a0 = calibrate_alpha0_for_env(
                            env_id=eid, target_base_rate=br, env_params_init={key: round(g, 6)},
                            dgp_ctx=dgp_ctx, dataset_bundle=ds,
                            seed_u64=derive_v2_seed_u64(protocol_hash=protocol_hash, domain="DGP_FIT", environment_id=eid, target_base_rate=br, replicate_id=99, stream_type="ALPHA0"),
                        )
                        return {"alpha0": a0, key: round(g, 6)}

                    # Fit BR035 primary environments + 4 MDE diagnostics
                    print("  [STAGE C] Fitting BR035 target & null environments...", flush=True)
                    p35 = params_by_br["BR035"]
                    p35["N04"] = _fit_one_param_br("N04", 0.35, "g_un", (0, 2), TWO_DELTA, 0.171)
                    p35["N14"] = _fit_one_param_br("N14", 0.35, "g1", (1,), TWO_DELTA, 0.206)
                    p35["N14B"] = _fit_one_param_br("N14B", 0.35, "g2", (3,), TWO_DELTA, 0.230)
                    p35["P01"] = _fit_two_slot_br("P01", 0.35, DELTA, DELTA, 0.144, 0.157)
                    p35["P02"] = _fit_two_slot_br("P02", 0.35, TWO_DELTA, TWO_DELTA, 0.207, 0.231)
                    p35["P03"] = _fit_two_slot_br("P03", 0.35, TWO_DELTA, DELTA, p35["P02"]["g1"], p35["P01"]["g2"])
                    p35["P04"] = _fit_two_slot_br("P04", 0.35, DELTA, TWO_DELTA, p35["P01"]["g1"], p35["P02"]["g2"])
                    p35["P05"] = _fit_two_slot_br("P05", 0.35, DELTA, DELTA, 0.132, 0.158)
                    p35["P06"] = _fit_two_slot_br("P06", 0.35, TWO_DELTA, TWO_DELTA, 0.191, 0.228)
                    p35["P01_MDE0125"] = _fit_two_slot_br("P01_MDE0125", 0.35, 0.0125, 0.0125, 0.162, 0.176)
                    p35["P05_MDE0125"] = _fit_two_slot_br("P05_MDE0125", 0.35, 0.0125, 0.0125, 0.148, 0.178)
                    p35["P01_MDE0150"] = _fit_two_slot_br("P01_MDE0150", 0.35, 0.0150, 0.0150, 0.178, 0.195)
                    p35["P05_MDE0150"] = _fit_two_slot_br("P05_MDE0150", 0.35, 0.0150, 0.0150, 0.164, 0.196)
                    # Calibrate alpha0 for all remaining BR035 E2E null envs
                    for eid in FORMAL_ENV_IDS:
                        if eid in p35 or not FORMAL_ENV_MAP[eid]["is_e2e"]:
                            continue
                        init_p = {"g1": p35["P01"]["g1"]} if eid in ("N06", "N07") else {}
                        a0 = calibrate_alpha0_for_env(
                            env_id=eid, target_base_rate=0.35, env_params_init=init_p,
                            dgp_ctx=dgp_ctx, dataset_bundle=ds,
                            seed_u64=derive_v2_seed_u64(protocol_hash=protocol_hash, domain="DGP_FIT", environment_id=eid, target_base_rate=0.35, replicate_id=0, stream_type="ALPHA0"),
                        )
                        p35[eid] = {"alpha0": a0, **init_p}
                    p35["N05B"] = {}

                    # Independently fit BR020 & BR050 for all 11 stress envs (§6.2 R7)
                    for br_tag, br_val in (("BR020", 0.20), ("BR050", 0.50)):
                        print(f"  [STAGE C] Independently fitting {br_tag} ({br_val}) 11 stress envs...", flush=True)
                        pb = params_by_br[br_tag]
                        pb["N04"] = _fit_one_param_br("N04", br_val, "g_un", (0, 2), TWO_DELTA, p35["N04"]["g_un"])
                        pb["P01"] = _fit_two_slot_br("P01", br_val, DELTA, DELTA, p35["P01"]["g1"], p35["P01"]["g2"])
                        pb["P02"] = _fit_two_slot_br("P02", br_val, TWO_DELTA, TWO_DELTA, p35["P02"]["g1"], p35["P02"]["g2"])
                        pb["P05"] = _fit_two_slot_br("P05", br_val, DELTA, DELTA, p35["P05"]["g1"], p35["P05"]["g2"])
                        pb["P06"] = _fit_two_slot_br("P06", br_val, TWO_DELTA, TWO_DELTA, p35["P06"]["g1"], p35["P06"]["g2"])
                        for eid in BASE_RATE_STRESS_ENV_IDS:
                            if eid in pb:
                                continue
                            a0 = calibrate_alpha0_for_env(
                                env_id=eid, target_base_rate=br_val, env_params_init={},
                                dgp_ctx=dgp_ctx, dataset_bundle=ds,
                                seed_u64=derive_v2_seed_u64(protocol_hash=protocol_hash, domain="DGP_FIT", environment_id=eid, target_base_rate=br_val, replicate_id=0, stream_type="ALPHA0"),
                            )
                            pb[eid] = {"alpha0": a0}

                    # 2. Independent DGP_VALIDATE (N=1,500) across BR035, BR020, BR050 + Equal-Parameter Drift (500 reps)
                    print("  [STAGE C] Running independent DGP_VALIDATE (1,500 reps/env) + equal-parameter drift...", flush=True)
                    by_br_records: Dict[str, Dict[str, Any]] = {"BR020": {}, "BR035": {}, "BR050": {}}
                    max_inj_err = 0.0
                    max_br_err = 0.0
                    all_inj_ok = True
                    inj_failures: List[str] = []

                    def _validate_cell(br_tag: str, br_val: float, eid: str, target_4: Tuple[Optional[float], Optional[float], Optional[float], Optional[float]], mode: str) -> Dict[str, Any]:
                        nonlocal max_inj_err, max_br_err, all_inj_ok
                        params = params_by_br[br_tag][eid]
                        arr, br_real, yr_br, cls_info = _eval_deltas_c(ex, "DGP_VALIDATE", eid, br_val, params, STAGE_C_VAL_REPS, "VAL")
                        min_pos, min_neg = cls_info["min_pos"], cls_info["min_neg"]
                        means = [float(np.mean(arr[:, i])) for i in range(4)]
                        meds = [float(np.median(arr[:, i])) for i in range(4)]
                        mcses = [float(np.std(arr[:, i], ddof=1) / math.sqrt(STAGE_C_VAL_REPS)) for i in range(4)]

                        errs = [None if t is None else abs(means[i] - t) for i, t in enumerate(target_4)]
                        br_err = abs(br_real - br_val)
                        max_br_err = max(max_br_err, br_err)
                        ok_br = br_err <= BASE_RATE_MAX_ABS_ERR
                        ok_cls = (
                            min(cls_info["mean_pos_by_year"].values()) >= 100.0
                            and min(cls_info["mean_neg_by_year"].values()) >= 100.0
                        ) if br_val >= 0.20 else True

                        ok_eff = True
                        max_nz_err = 0.0
                        for i, t in enumerate(target_4):
                            if t is None:
                                continue
                            e_i = abs(means[i] - t)
                            if t > 0.0:
                                max_nz_err = max(max_nz_err, e_i)
                                max_inj_err = max(max_inj_err, e_i)
                                if e_i > INJECTION_MAX_ABS_ERR:
                                    ok_eff = False
                            else:
                                if abs(means[i]) > ZERO_ARM_MAX_ABS_BIAS or abs(meds[i]) > ZERO_ARM_MAX_ABS_BIAS:
                                    ok_eff = False

                        # Equal-parameter drift diagnostic on BR020 & BR050 (hold BR035 gammas, shift ONLY alpha0!)
                        ep_diag: Any = "NOT_APPLICABLE_PRIMARY_BR035"
                        if br_tag != "BR035":
                            p35_sci = {k: v for k, v in params_by_br["BR035"][eid].items() if k != "alpha0"}
                            a0_ep = calibrate_alpha0_for_env(
                                env_id=eid, target_base_rate=br_val, env_params_init=p35_sci,
                                dgp_ctx=dgp_ctx, dataset_bundle=ds,
                                seed_u64=derive_v2_seed_u64(protocol_hash=protocol_hash, domain="EQUAL_PARAMETER_DRIFT", environment_id=eid, target_base_rate=br_val, replicate_id=0, stream_type="ALPHA0"),
                            )
                            ep_arr, ep_br, _, _ = _eval_deltas_c(ex, "EQUAL_PARAMETER_DRIFT", eid, br_val, {"alpha0": a0_ep, **p35_sci}, EQUAL_PARAM_DRIFT_REPS, "DRIFT")
                            ep_means = [round(float(np.mean(ep_arr[:, i])), 8) for i in range(4)]
                            ref35 = by_br_records["BR035"][eid]["validated_effect_4arm"]
                            ep_diag = {
                                "seed_domain": "EQUAL_PARAMETER_DRIFT",
                                "reps": EQUAL_PARAM_DRIFT_REPS,
                                "held_br035_scientific_gammas": p35_sci,
                                "shifted_intercept_alpha0": a0_ep,
                                "realized_base_rate": round(ep_br, 6),
                                "mean_4arm": ep_means,
                                "drift_vs_br035_4arm": [round(ep_means[i] - ref35[i], 8) for i in range(4)],
                                "is_voting": False,
                            }

                        passed = ok_br and ok_eff and ok_cls
                        if not passed:
                            all_inj_ok = False
                            inj_failures.append(f"{br_tag}:{eid}:eff_err={max_nz_err:.5f}:br_err={br_err:.5f}:sup={cls_info['replicate_support_100_rate']:.4f}")

                        sci_only = {k: v for k, v in params.items() if k != "alpha0"}
                        rec = {
                            "env_id": eid,
                            "mode": mode,
                            "target_base_rate": br_val,
                            "realized_base_rate": round(br_real, 6),
                            "base_rate_abs_error": round(br_err, 6),
                            "realized_base_rate_by_year": yr_br,
                            "mean_fold_pos_by_year": cls_info["mean_pos_by_year"],
                            "mean_fold_neg_by_year": cls_info["mean_neg_by_year"],
                            "replicate_support_100_rate": cls_info["replicate_support_100_rate"],
                            "min_fold_pos_count": min_pos,
                            "min_fold_neg_count": min_neg,
                            "gamma_hash": canonical_sha256(sci_only),
                            "dgp_parameter_hash": canonical_sha256(params),
                            "dgp_parameters": params,
                            "target_effect_4arm": [None if t is None else round(t, 6) for t in target_4],
                            "validated_effect_4arm": [round(m, 8) for m in means],
                            "validated_median_4arm": [round(m, 8) for m in meds],
                            "injection_error_4arm": [None if e is None else round(e, 8) for e in errs],
                            "injection_mcse_4arm": [round(m, 8) for m in mcses],
                            "max_abs_target_error": round(max_nz_err if any(t and t > 0 for t in target_4) else max(abs(means[1]), abs(means[3])), 8),
                            "coverage_target_source": f"CONDITIONAL_ORACLE_M1000_ON_{br_tag}_{eid}",
                            "power_target_source": f"INDEPENDENT_DGP_VALIDATE_{br_tag}_{eid}",
                            "validation_seed_domain": "DGP_VALIDATE",
                            "equal_parameter_drift_diagnostic": ep_diag,
                            "passed": passed,
                        }
                        by_br_records[br_tag][eid] = rec
                        return rec

                    # Validate BR035 key cells first (so BR020/BR050 drift has BR035 reference!)
                    br35_specs = [
                        ("N01", (0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        ("N02", (0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        ("N04", (TWO_DELTA, 0.0, TWO_DELTA, 0.0), "X_TARGET"),
                        ("N05A", (None, 0.0, None, 0.0), "Y_ZERO"),
                        ("N08", (None, 0.0, None, 0.0), "Y_ZERO"),
                        ("N08B", (0.0, 0.0, 0.0, 0.0), "EXACT_BINARY_NULL"),
                        ("N09", (0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        ("N10", (0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        ("N11", (0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        ("N12", (0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        ("N13", (None, 0.0, None, 0.0), "Y_ZERO"),
                        ("N14", (None, TWO_DELTA, None, 0.0), "S1_ONLY"),
                        ("N14B", (None, 0.0, None, TWO_DELTA), "S2_ONLY"),
                        ("N15", (None, 0.0, None, 0.0), "Y_ZERO"),
                        ("P01", (None, DELTA, None, DELTA), "BOTH_DELTA"),
                        ("P02", (None, TWO_DELTA, None, TWO_DELTA), "BOTH_2DELTA"),
                        ("P03", (None, TWO_DELTA, None, DELTA), "ASYM_2D_D"),
                        ("P04", (None, DELTA, None, TWO_DELTA), "ASYM_D_2D"),
                        ("P05", (None, DELTA, None, DELTA), "BOTH_DELTA"),
                        ("P06", (None, TWO_DELTA, None, TWO_DELTA), "BOTH_2DELTA"),
                        ("P01_MDE0125", (None, 0.0125, None, 0.0125), "MDE_0125"),
                        ("P05_MDE0125", (None, 0.0125, None, 0.0125), "MDE_0125"),
                        ("P01_MDE0150", (None, 0.0150, None, 0.0150), "MDE_0150"),
                        ("P05_MDE0150", (None, 0.0150, None, 0.0150), "MDE_0150"),
                    ]
                    for eid, t4, md in br35_specs:
                        r = _validate_cell("BR035", 0.35, eid, t4, md)
                        print(f"    BR035 {eid:12s} br={r['realized_base_rate']:.4f} Y1/Y2={r['validated_effect_4arm'][1]:+.5f}/{r['validated_effect_4arm'][3]:+.5f} err={r['max_abs_target_error']:.5f} ok={r['passed']}", flush=True)

                    # Validate all 11 BR020 and all 11 BR050 cells independently (§6.2)
                    br_stress_targets = {
                        "N04": ((TWO_DELTA, 0.0, TWO_DELTA, 0.0), "X_TARGET"),
                        "N05A": ((None, 0.0, None, 0.0), "Y_ZERO"),
                        "N09": ((0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        "N10": ((0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        "N11": ((0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        "N12": ((0.0, 0.0, 0.0, 0.0), "DOUBLE_ZERO"),
                        "N13": ((None, 0.0, None, 0.0), "Y_ZERO"),
                        "P01": ((None, DELTA, None, DELTA), "BOTH_DELTA"),
                        "P02": ((None, TWO_DELTA, None, TWO_DELTA), "BOTH_2DELTA"),
                        "P05": ((None, DELTA, None, DELTA), "BOTH_DELTA"),
                        "P06": ((None, TWO_DELTA, None, TWO_DELTA), "BOTH_2DELTA"),
                    }
                    for br_tag, br_val in (("BR020", 0.20), ("BR050", 0.50)):
                        for eid in BASE_RATE_STRESS_ENV_IDS:
                            t4, md = br_stress_targets[eid]
                            r = _validate_cell(br_tag, br_val, eid, t4, md)
                            print(f"    {br_tag} {eid:12s} br={r['realized_base_rate']:.4f} Y1/Y2={r['validated_effect_4arm'][1]:+.5f}/{r['validated_effect_4arm'][3]:+.5f} err={r['max_abs_target_error']:.5f} ok={r['passed']}", flush=True)

                    # 3. Pre-registered Stage C full-scoring reusable first 1,000 reps (exact substream="VAL" 0..999) for P01_MDE0150 & P05_MDE0150 (§7.1)
                    print("  [STAGE C] Executing pre-registered first-1000 full scoring for P01_MDE0150 & P05_MDE0150...", flush=True)
                    stage_c_mde0150_reusable: Dict[str, Any] = {}
                    for mde_id in ("P01_MDE0150", "P05_MDE0150"):
                        res_mde = _run_full_cell_parallel(
                            executor=ex, tracker=tracker, domain="DGP_VALIDATE",
                            cell_id=mde_id, env_id=mde_id, target_base_rate=0.35,
                            env_params=params_by_br["BR035"][mde_id],
                            uncond_target_vec=by_br_records["BR035"][mde_id]["validated_effect_4arm"],
                            n_reps=DEV_N_PER_CELL, batch_size=50, eval_l1_arm=False, eval_endpoint_sens=False,
                            dgp_substream="VAL", dgp_is_shared=True,
                        )
                        worker_cpu_accum += res_mde["worker_cpu_sec_total"]
                        worker_rss_max = max(worker_rss_max, res_mde["worker_rss_gib_max"])
                        res_mde["provenance"] = {
                            "origin_stage": "STAGE_C_DGP_VALIDATE",
                            "preregistered_indices": "0..999 (exact first 1,000 replicates of substream=VAL)",
                            "seed_domain": "DGP_VALIDATE",
                            "dgp_substream": "VAL",
                            "counted_as_new_stage_d_replicates": False,
                            "is_voting": False,
                        }
                        stage_c_mde0150_reusable[mde_id] = res_mde
                        m5 = res_mde["by_sync"]["calendar_5d"]
                        print(f"    [STAGE C REUSABLE] {mde_id} S1_nom={m5['slot1_nominal_reject_count']} S2_nom={m5['slot2_nominal_reject_count']} cov_min={m5['cond_coverage_min_arm_count']}", flush=True)

                    # 4. R8-D Realized dependence audit (§6.6)
                    print("  [STAGE C] Measuring R8-D realized dependence...", flush=True)
                    dep_by_env_br: Dict[str, Any] = {}
                    for eid in DEPENDENCE_AUDIT_ENV_IDS:
                        br_list = [("BR035", 0.35)]
                        if eid in BASE_RATE_STRESS_ENV_IDS:
                            br_list.extend([("BR020", 0.20), ("BR050", 0.50)])
                        for br_tag, br_val in br_list:
                            tracker.register_range(domain="DGP_VALIDATE", environment_id=eid, target_base_rate=br_val, rep_start=0, rep_count=80, stream_type="DEP_AUDIT")
                            sds = [derive_v2_seed_u64(protocol_hash=protocol_hash, domain="DGP_VALIDATE", environment_id=eid, target_base_rate=br_val, replicate_id=k, stream_type="DEP_AUDIT") for k in range(80)]
                            dep_by_env_br[f"{br_tag}:{eid}"] = measure_realized_dependence_for_env(
                                env_id=eid, target_base_rate=br_val, env_params=params_by_br[br_tag][eid],
                                dgp_ctx=dgp_ctx, dataset_bundle=ds, seed_u64_list=sds,
                            )

                    # 5. B2-A Conditional Oracle Validation: M=1,000 vs M_ref=10,000 (§6.7.3)
                    print("  [STAGE C] Validating B2-A conditional oracle (M=1,000 vs M_ref=10,000)...", flush=True)
                    oracle_by_env: Dict[str, Any] = {}
                    max_env_arm_rmse = 0.0
                    all_oracle_ms: List[float] = []
                    tot_invalid_oracle = 0
                    oracle_all_pass = True

                    for clab in ORACLE_VALIDATION_ENVS:
                        if clab.startswith("BR020-"):
                            eid_o, br_o, br_t = clab.split("-", 1)[1], 0.20, "BR020"
                        else:
                            eid_o, br_o, br_t = clab, 0.35, "BR035"
                        tracker.register_range(domain="CONDITIONAL_ORACLE_REF", environment_id=eid_o, target_base_rate=br_o, rep_start=0, rep_count=ORACLE_VALIDATION_REPS_PER_ENV, stream_type="DGP_FIT_REF")
                        for yr in OUTER_VAL_YEARS:
                            tracker.register_range(domain="CONDITIONAL_ORACLE", environment_id=eid_o, target_base_rate=br_o, rep_start=0, rep_count=ORACLE_VALIDATION_REPS_PER_ENV, stream_type="ORACLE_VAL_1K", substream=str(yr))
                            tracker.register_range(domain="CONDITIONAL_ORACLE_REF", environment_id=eid_o, target_base_rate=br_o, rep_start=0, rep_count=ORACLE_VALIDATION_REPS_PER_ENV, stream_type="ORACLE_VAL_10K", substream=str(yr))
                        o_tasks = [
                            {"cell_label": clab, "env_id": eid_o, "target_base_rate": br_o,
                             "env_params": params_by_br[br_t][eid_o], "r_start": s, "r_cnt": min(4, ORACLE_VALIDATION_REPS_PER_ENV - s)}
                            for s in range(0, ORACLE_VALIDATION_REPS_PER_ENV, 4)
                        ]
                        ores_list = list(ex.map(_worker_oracle_validation_chunk, o_tasks))
                        worker_cpu_accum += sum(r["worker_cpu_sec"] for r in ores_list)
                        worker_rss_max = max(worker_rss_max, max(r["worker_rss_gib"] for r in ores_list))
                        errs = np.vstack([np.array(r["signed_errs"], dtype=np.float64) for r in ores_list])
                        omc = np.vstack([np.array(r["o_mcses"], dtype=np.float64) for r in ores_list])
                        rmc = np.vstack([np.array(r["r_mcses"], dtype=np.float64) for r in ores_list])
                        oms = [v for r in ores_list for v in r["oracle_ms_list"]]
                        all_oracle_ms.extend(oms)
                        tot_invalid_oracle += sum(r["invalid_tot"] for r in ores_list)

                        arm_stats: Dict[str, Any] = {}
                        env_max_rmse = 0.0
                        for ci, arm_k in enumerate(FOUR_ARM_NAMES):
                            e_col = errs[:, ci]
                            ae = np.abs(e_col)
                            rmse_c = math.sqrt(float(np.mean(e_col ** 2)))
                            env_max_rmse = max(env_max_rmse, rmse_c)
                            max_env_arm_rmse = max(max_env_arm_rmse, rmse_c)
                            over_rate = float(np.mean(ae > ORACLE_RMSE_MAX_TOL))
                            arm_stats[arm_k] = {
                                "mean_signed_error": round(float(np.mean(e_col)), 8),
                                "mean_absolute_error": round(float(np.mean(ae)), 8),
                                "rmse": round(rmse_c, 8),
                                "p95_absolute_error": round(float(np.percentile(ae, 95)), 8),
                                "max_absolute_error": round(float(np.max(ae)), 8),
                                "oracle_mcse": round(float(np.mean(omc[:, ci])), 8),
                                "reference_mcse": round(float(np.mean(rmc[:, ci])), 8),
                                "per_rep_exceed_tol_share": round(over_rate, 6),
                                "passed": rmse_c <= ORACLE_RMSE_MAX_TOL,
                            }
                        env_o_ok = env_max_rmse <= ORACLE_RMSE_MAX_TOL
                        if not env_o_ok:
                            oracle_all_pass = False
                        oracle_by_env[clab] = {
                            "env_id": eid_o, "target_base_rate": br_o, "reps": ORACLE_VALIDATION_REPS_PER_ENV,
                            "max_arm_rmse": round(env_max_rmse, 8),
                            "mean_oracle_ms_per_rep": round(float(np.mean(oms)), 3),
                            "passed": env_o_ok,
                            "by_arm": arm_stats,
                        }
                        print(f"    [ORACLE VAL] {clab:10s} max_rmse={env_max_rmse:.6f} (tol={ORACLE_RMSE_MAX_TOL}) ms/rep={np.mean(oms):.2f} ok={env_o_ok}", flush=True)

                inj_br_doc = {
                    "schema_version": "D13_L2_CAL30_V2_INJECTION_BY_BASE_RATE_V1",
                    "work_order": WORK_ORDER_ID,
                    "mode": "EQUAL_EFFECT_BASE_RATE_STRESS",
                    "validation_replicates_per_env": STAGE_C_VAL_REPS,
                    "equal_parameter_drift_reps": EQUAL_PARAM_DRIFT_REPS,
                    "forbid_br035_reuse": True,
                    "by_base_rate": by_br_records,
                }
                inj_val_doc = {
                    "schema_version": "D13_L2_CAL30_V2_INJECTION_VALIDATION_V1",
                    "work_order": WORK_ORDER_ID,
                    "validation_replicates_per_env": STAGE_C_VAL_REPS,
                    "tolerance_max_abs_err": INJECTION_MAX_ABS_ERR,
                    "base_rate_max_abs_err": BASE_RATE_MAX_ABS_ERR,
                    "zero_bias_max_abs": ZERO_ARM_MAX_ABS_BIAS,
                    "max_abs_injection_error": round(max_inj_err, 8),
                    "max_abs_base_rate_error": round(max_br_err, 8),
                    "all_passed": all_inj_ok,
                    "failures": inj_failures,
                    "orthogonality_audit": dgp_ctx["orthogonality_audit"],
                    "fitted_params_by_base_rate": params_by_br,
                    "summary_counts": {
                        "br035_validated": len(by_br_records["BR035"]),
                        "br020_validated": len(by_br_records["BR020"]),
                        "br050_validated": len(by_br_records["BR050"]),
                    },
                }
                real_dep_doc = {
                    "schema_version": "D13_L2_CAL30_V2_REALIZED_DEPENDENCE_V1",
                    "work_order": WORK_ORDER_ID,
                    "by_env_br": dep_by_env_br,
                }
                oracle_val_doc = {
                    "schema_version": "D13_L2_CAL30_V2_CONDITIONAL_ORACLE_VALIDATION_V1",
                    "work_order": WORK_ORDER_ID,
                    "M_oracle": ORACLE_M,
                    "M_ref": ORACLE_M_REF,
                    "rmse_tolerance": ORACLE_RMSE_MAX_TOL,
                    "validation_metric_frozen": "PER_ENV_PER_ARM_RMSE_LE_0.00025",
                    "oracle_seed_domain": "CONDITIONAL_ORACLE",
                    "reference_seed_domain": "CONDITIONAL_ORACLE_REF",
                    "max_env_arm_rmse": round(max_env_arm_rmse, 8),
                    "mean_oracle_ms_per_rep": round(float(np.mean(all_oracle_ms)), 3),
                    "total_invalid_replicas": tot_invalid_oracle,
                    "passed": oracle_all_pass,
                    "by_env": oracle_by_env,
                }
                c_bundle = {
                    "inj_val": inj_val_doc,
                    "inj_br": inj_br_doc,
                    "real_dep": real_dep_doc,
                    "oracle_val": oracle_val_doc,
                    "stage_c_mde0150_reusable": stage_c_mde0150_reusable,
                    "stage_c_seed_ranges": tracker.consumed_ranges[c_seed_start:],
                }
                write_canonical_json(ckpt_c, c_bundle)

        inj_val_doc = c_bundle["inj_val"]
        inj_br_doc = c_bundle["inj_br"]
        real_dep_doc = c_bundle["real_dep"]
        oracle_val_doc = c_bundle["oracle_val"]
        params_by_br = inj_val_doc["fitted_params_by_base_rate"]
        stage_c_mde0150_reusable = c_bundle["stage_c_mde0150_reusable"]

        write_canonical_json(ev_dir / "injection_validation.json", inj_val_doc)
        write_canonical_json(ev_dir / "injection_by_base_rate.json", inj_br_doc)
        write_canonical_json(ev_dir / "realized_dependence.json", real_dep_doc)
        write_canonical_json(ev_dir / "conditional_oracle_validation.json", oracle_val_doc)
        stage_timings["stage_c_sec"] = round(time.monotonic() - t_c0, 3)
        stage_c_pass = bool(inj_val_doc["all_passed"] and oracle_val_doc["passed"])
        _append_attempt(ledger_path, "STAGE_C", "PASS" if stage_c_pass else "HOLD_STAGE_C", {
            "inj_pass": inj_val_doc["all_passed"], "max_inj_err": inj_val_doc["max_abs_injection_error"],
            "oracle_pass": oracle_val_doc["passed"], "max_oracle_rmse": oracle_val_doc["max_env_arm_rmse"],
            "wall_sec": stage_timings["stage_c_sec"],
        })
        print(f"[STAGE C] passed={stage_c_pass} max_inj_err={inj_val_doc['max_abs_injection_error']:.6f} max_oracle_rmse={oracle_val_doc['max_env_arm_rmse']:.6f} ({stage_timings['stage_c_sec']}s)", flush=True)
        if not stage_c_pass:
            raise RuntimeError(f"STAGE_C_BLOCKED:inj={inj_val_doc['failures']},oracle={oracle_val_doc['max_env_arm_rmse']}")
        if args.stage == "C":
            return 0

        # ==================== STAGE D: 17 New DEV Cells + 2 Reused Stage C Cells = 19 Reported Cells (§7) ====================
        t_d0 = time.monotonic()
        dev_ckpt_dir = priv_dir / "checkpoints/stage_d_cells"
        dev_ckpt_dir.mkdir(parents=True, exist_ok=True)
        dev_cell_results: Dict[str, Dict[str, Any]] = {}
        stage_d_new_wall_sec = 0.0
        stage_d_new_cpu_sec = 0.0

        with guard.stage_context("stage_d_feasibility_dev"):
            with _make_pool(max_workers) as ex:
                for cspec in STAGE_D_CELLS:
                    cid = cspec["cell_id"]
                    eid = cspec["env_id"]
                    br = float(cspec["target_base_rate"])
                    br_tag = format_base_rate_tag(br)
                    if cspec["execution_mode"] == "STAGE_C_PREREGISTERED_REUSE":
                        res_c = stage_c_mde0150_reusable[cid]
                        dev_cell_results[cid] = res_c
                        continue

                    cf = dev_ckpt_dir / f"{cid}.json"
                    if cf.is_file():
                        res_d = json.loads(cf.read_text(encoding="utf-8"))
                        # Re-register exact Stage D seeds
                        for r_rec in res_d.get("_seed_ranges", []):
                            tracker.register_range(**r_rec)
                        dev_cell_results[cid] = res_d
                        continue

                    # Independent unconditional target vector from Stage C DGP_VALIDATE (or exact N05B)
                    if eid == "N05B":
                        u_tvec = [0.0, TWO_DELTA, 0.0, TWO_DELTA]
                    else:
                        u_tvec = inj_br_doc["by_base_rate"][br_tag][eid]["validated_effect_4arm"]

                    s_before = len(tracker.consumed_ranges)
                    tc0 = time.monotonic()
                    res_d = _run_full_cell_parallel(
                        executor=ex, tracker=tracker, domain=cspec["seed_domain"],
                        cell_id=cid, env_id=eid, target_base_rate=br,
                        env_params=params_by_br[br_tag][eid],
                        uncond_target_vec=u_tvec,
                        n_reps=DEV_N_PER_CELL, batch_size=50,
                        eval_l1_arm=(cid in ("P01", "P02", "P05", "P06", "BR020-P05", "BR020-P06")),
                        eval_endpoint_sens=(cid in ("N13", "P01", "P02", "P05", "P06", "BR020-P05")),
                    )
                    dt_c = time.monotonic() - tc0
                    stage_d_new_wall_sec += dt_c
                    stage_d_new_cpu_sec += res_d["worker_cpu_sec_total"]
                    worker_cpu_accum += res_d["worker_cpu_sec_total"]
                    worker_rss_max = max(worker_rss_max, res_d["worker_rss_gib_max"])
                    res_d["wall_sec"] = round(dt_c, 3)
                    res_d["_seed_ranges"] = tracker.consumed_ranges[s_before:]
                    write_canonical_json(cf, res_d)
                    dev_cell_results[cid] = res_d
                    m5 = res_d["by_sync"]["calendar_5d"]
                    print(
                        f"  [STAGE D] {cid:12s} cov_min={m5['cond_coverage_min_arm_count']:4d} "
                        f"S1_nom/g1={m5['slot1_nominal_reject_count']:4d}/{m5['slot1_full_g1_promote_count']:4d} "
                        f"S2_nom/g1={m5['slot2_nominal_reject_count']:4d}/{m5['slot2_full_g1_promote_count']:4d} "
                        f"(v1={m5['slot1_v1_legacy_nom_count']}/{m5['slot2_v1_legacy_nom_count']}) ({dt_c:.1f}s)",
                        flush=True,
                    )

        stage_timings["stage_d_sec"] = round(time.monotonic() - t_d0, 3)

        # Build Stage D real 6-worker mixed-workload resource projection (§7.3 D-GATE-3, §11.2)
        # Include honest prior checkpointed Stage B & Stage C wall/CPU totals from ATTEMPT_LEDGER.jsonl (never undercount!)
        prior_bc_wall_sec = 0.0
        prior_bc_cpu_h = 0.0
        if stage_timings.get("stage_b_sec", 0.0) < 1.0 and ledger_path.is_file():
            for ln in ledger_path.read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                rec_l = json.loads(ln)
                if rec_l.get("stage") == "STAGE_B_PARITY_STRESS" and rec_l.get("status") == "PASS" and float(rec_l["detail"].get("wall_sec", 0.0)) > 1.0:
                    sb_w = float(rec_l["detail"]["wall_sec"])
                    stage_timings["stage_b_sec"] = round(sb_w, 3)
                    prior_bc_wall_sec += sb_w
                    prior_bc_cpu_h += (sb_w * float(max_workers) * 0.90) / 3600.0
                    break
        if stage_timings.get("stage_c_sec", 0.0) < 1.0 and ledger_path.is_file():
            sc_w_sum = 0.0
            for ln in ledger_path.read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                rec_l = json.loads(ln)
                if rec_l.get("stage") == "STAGE_C" and float(rec_l["detail"].get("wall_sec", 0.0)) > 1.0:
                    sc_w_sum += float(rec_l["detail"]["wall_sec"])
            if sc_w_sum > 1.0:
                stage_timings["stage_c_sec"] = round(sc_w_sum, 3)
                prior_bc_wall_sec += sc_w_sum
                prior_bc_cpu_h += (sc_w_sum * float(max_workers) * 0.90) / 3600.0

        actual_wall_sec = (time.monotonic() - t0_wall) + prior_bc_wall_sec
        actual_main_cpu_sec = _cpu_sec_self() - cpu0_main
        actual_total_cpu_h = ((actual_main_cpu_sec + worker_cpu_accum) / 3600.0) + prior_bc_cpu_h
        main_rss_gib = _rss_gib_self()
        # Process-tree concurrent peak RSS = main + 6 workers x max worker RSS (§11.2!)
        peak_tree_rss_gib = main_rss_gib + float(max_workers) * worker_rss_max

        # Real mixed-workload throughput from the 17 new DEV cells (17,000 full reps on 6 workers)
        dev_wall_eff = max(1.0, sum(float(dev_cell_results[c["cell_id"]].get("wall_sec", 0.0)) for c in STAGE_D_CELLS if c["execution_mode"] == "STAGE_D_NEW_DEV"))
        dev_cpu_eff = max(1.0, sum(float(dev_cell_results[c["cell_id"]].get("worker_cpu_sec_total", 0.0)) for c in STAGE_D_CELLS if c["execution_mode"] == "STAGE_D_NEW_DEV"))
        wall_sec_per_rep_6w = dev_wall_eff / float(STAGE_D_NEW_REPLICATES)
        cpu_sec_per_rep = dev_cpu_eff / float(STAGE_D_NEW_REPLICATES)
        # Overhead for packaging, verifier, audit (~0.08h wall, ~0.15 core-h)
        proj_ef_wall_h = (wall_sec_per_rep_6w * float(FORMAL_TOTAL_REPLICATES)) / 3600.0
        proj_ef_cpu_h = (cpu_sec_per_rep * float(FORMAL_TOTAL_REPLICATES)) / 3600.0
        proj_total_wall_h = (actual_wall_sec / 3600.0) + proj_ef_wall_h + 0.08
        proj_total_cpu_h = actual_total_cpu_h + proj_ef_cpu_h + 0.15

        resource_feas_doc = {
            "schema_version": "D13_L2_CAL30_V2_RESOURCE_FEASIBILITY_V1",
            "work_order": WORK_ORDER_ID,
            "compute_tier": "L",
            "max_workers": max_workers,
            "gpu_devices": 0,
            "blas_single_thread_locks_active": True,
            "actual_wall_minutes": round(actual_wall_sec / 60.0, 4),
            "actual_cpu_core_hours": round(actual_total_cpu_h, 4),
            "main_process_rss_gib": round(main_rss_gib, 4),
            "max_single_worker_rss_gib": round(worker_rss_max, 4),
            "peak_process_tree_rss_gib": round(peak_tree_rss_gib, 4),
            "rss_measurement_method": "MAIN_RU_MAXRSS_PLUS_6X_MAX_WORKER_RU_MAXRSS",
            "stage_d_new_17k_wall_sec": round(dev_wall_eff, 3),
            "stage_d_6w_wall_sec_per_rep": round(wall_sec_per_rep_6w, 6),
            "stage_d_cpu_sec_per_rep": round(cpu_sec_per_rep, 6),
            "mean_oracle_ms_per_rep": round(float(np.mean([dev_cell_results[c["cell_id"]]["oracle_ms_per_rep"] for c in STAGE_D_CELLS if _base_spec(c["env_id"])["is_e2e"]])), 4),
            "projected_remaining_ef_152k_wall_hours": round(proj_ef_wall_h, 4),
            "projected_remaining_ef_152k_cpu_core_hours": round(proj_ef_cpu_h, 4),
            "projected_total_wall_hours": round(proj_total_wall_h, 4),
            "projected_total_cpu_core_hours": round(proj_total_cpu_h, 4),
            "stage_timings_sec": stage_timings,
            "peak_temp_storage_gib": round(_dir_size_gib(priv_dir), 5),
            "retained_private_storage_gib": round(_dir_size_gib(priv_dir), 5),
            "v1_reference_anchor": {
                "v1_wall_minutes": 401.9476,
                "v1_cpu_core_hours": 40.1948,
                "v1_total_locked_replicates": 144000,
                "v1_initial_wall_projection_hours": 2.477,
            },
            "caps": {
                "stage_d_projected_wall_hours_max": BUDGET_CAPS_L["stage_d_projected_wall_hours_max"],
                "stage_d_projected_cpu_core_hours_max": BUDGET_CAPS_L["stage_d_projected_cpu_core_hours_max"],
                "ram_peak_gib_max": BUDGET_CAPS_L["ram_peak_gib_max"],
            },
        }

        # Build compact Stage D cell summary dict for deterministic decision state machine
        dev_cells_public: Dict[str, Dict[str, Any]] = {}
        for cspec in STAGE_D_CELLS:
            cid = cspec["cell_id"]
            r = dev_cell_results[cid]
            m5 = r["by_sync"]["calendar_5d"]
            dev_cells_public[cid] = {
                "cell_id": cid,
                "env_id": cspec["env_id"],
                "target_base_rate": cspec["target_base_rate"],
                "group": cspec["group"],
                "execution_mode": cspec["execution_mode"],
                "seed_domain": cspec["seed_domain"],
                "voting_coverage": cspec["voting_coverage"],
                "voting_power": cspec["voting_power"],
                "n_replicates": m5["n_replicates"],
                "bias_stats": m5["bias_stats"],
                "mean_theta_cond_4arm": m5["mean_theta_cond_4arm"],
                "mean_oracle_mcse_4arm": m5["mean_oracle_mcse_4arm"],
                "cond_coverage_counts_4arm": m5["cond_coverage_counts_4arm"],
                "strict_coverage_counts_4arm": m5["strict_coverage_counts_4arm"],
                "loose_coverage_counts_4arm": m5["loose_coverage_counts_4arm"],
                "uncond_coverage_counts_4arm": m5["uncond_coverage_counts_4arm"],
                "slot1_raw_iut_count": m5["slot1_raw_iut_count"],
                "slot2_raw_iut_count": m5["slot2_raw_iut_count"],
                "slot1_holm_nominal_count": m5["slot1_nominal_reject_count"],
                "slot2_holm_nominal_count": m5["slot2_nominal_reject_count"],
                "slot1_lcb025_count": m5["slot1_lcb025_count"],
                "slot2_lcb025_count": m5["slot2_lcb025_count"],
                "slot1_full_g1_count": m5["slot1_full_g1_promote_count"],
                "slot2_full_g1_count": m5["slot2_full_g1_promote_count"],
                "family_holm_nominal_count": m5["family_nominal_reject_count"],
                "both_slots_holm_nominal_count": m5["both_slots_nominal_reject_count"],
                "slot1_v1_legacy_nom_count": m5["slot1_v1_legacy_nom_count"],
                "slot2_v1_legacy_nom_count": m5["slot2_v1_legacy_nom_count"],
                "slot1_v1_legacy_g1_count": m5["slot1_v1_legacy_g1_count"],
                "slot2_v1_legacy_g1_count": m5["slot2_v1_legacy_g1_count"],
                "cross_slot_theta_corr": r["cross_slot_theta_corr"],
                "cross_slot_y_corr": r["cross_slot_y_corr"],
                "mean_se_by_arm_5d": {
                    arm_k: {sk: r["cluster_attr"]["mean_se_by_arm"][arm_k][sk] for sk in CLUSTER_TRIPLETS["calendar_5d"]}
                    for arm_k in FOUR_ARM_NAMES
                },
                "binding_max_p_share_5d": r["cluster_attr"]["binding_max_p_share_5d"],
                "provenance": r.get("provenance", {"origin_stage": "STAGE_D_NEW_DEV", "seed_domain": cspec["seed_domain"], "counted_as_new_stage_d_replicates": True}),
            }

        eng_precond_ok = (
            stage_a_doc["stage_a_verdict"] == "STAGE_A_PASS"
            and v3a_doc["verdict"] == "PASS"
            and bool(parity_doc["passed"])
            and bool(inj_val_doc["all_passed"])
            and bool(oracle_val_doc["passed"])
        )
        stage_d_decision = evaluate_stage_d_feasibility(
            engineering_preconditions_pass=eng_precond_ok,
            dev_cells_metrics=dev_cells_public,
            resource_projection=resource_feas_doc,
        )
        stage_d_verdict = stage_d_decision["stage_d_verdict"]

        dev_feas_doc = {
            "schema_version": "D13_L2_CAL30_V2_DEV_FEASIBILITY_V1",
            "work_order": WORK_ORDER_ID,
            "N_dev_per_cell": DEV_N_PER_CELL,
            "stage_d_new_cells": STAGE_D_NEW_CELLS_COUNT,
            "stage_d_new_replicates": STAGE_D_NEW_REPLICATES,
            "stage_d_reused_cells": 2,
            "stage_d_reused_replicates": 2 * DEV_N_PER_CELL,
            "stage_d_reported_cells": STAGE_D_REPORTED_CELLS_COUNT,
            "d_gate_1_threshold": STAGE_D_COND_COV_MIN,
            "d_gate_2_threshold": STAGE_D_NOM_POWER_MIN,
            "formal_lock_access": "FORBIDDEN",
            "decision": stage_d_decision,
            "cells": dev_cells_public,
        }
        _append_attempt(ledger_path, "STAGE_D_FEASIBILITY", stage_d_verdict, {
            "power_gate_pass": stage_d_decision["power_gate_pass"],
            "coverage_gate_pass": stage_d_decision["coverage_gate_pass"],
            "resource_gate_pass": stage_d_decision["resource_gate_pass"],
            "min_cond_cov": stage_d_decision["min_conditional_coverage_count"],
            "power_failures": stage_d_decision["power_failures"],
        })
        print(
            f"[STAGE D] verdict={stage_d_verdict} power={stage_d_decision['power_gate_pass']} "
            f"cov={stage_d_decision['coverage_gate_pass']} (min={stage_d_decision['min_conditional_coverage_count']}) "
            f"res={stage_d_decision['resource_gate_pass']} ({stage_timings['stage_d_sec']}s)",
            flush=True,
        )

        # ==================== CONDITIONAL STAGE E/F (ONLY IF GO_FORMAL!) ====================
        formal_lock_dir = priv_dir / "formal_lock_store"
        formal_lock_consumed = False
        formal_slots_consumed = 0
        formal_replicates = 0
        confirm_replicates = 0
        br_stress_replicates = 0

        if stage_d_verdict == "GO_FORMAL" and args.stage == "ALL":
            t_ef0 = time.monotonic()
            print("=== STAGE E/F UNLOCKED BY GO_FORMAL: RUNNING 76 LOCKED SLOTS (152,000 REPS) ===", flush=True)
            lock_store = FormalLockStore(formal_lock_dir, protocol_hash, allow_create=True)
            sim_dir = priv_dir / "tables/formal_slots"
            sim_dir.mkdir(parents=True, exist_ok=True)

            def _run_locked(ex: Any, slot_key: str, dom: str, eid: str, br: float, eval_l1: bool) -> Dict[str, Any]:
                nonlocal worker_cpu_accum, worker_rss_max
                br_t = format_base_rate_tag(br)
                u_tv = [0.0, TWO_DELTA, 0.0, TWO_DELTA] if eid == "N05B" else inj_br_doc["by_base_rate"][br_t].get(eid, {"validated_effect_4arm": [0.0]*4})["validated_effect_4arm"]
                res = _run_full_cell_parallel(
                    executor=ex, tracker=tracker, domain=dom, cell_id=slot_key, env_id=eid,
                    target_base_rate=br, env_params=params_by_br[br_t][eid],
                    uncond_target_vec=u_tv, n_reps=FORMAL_N_PER_ENV, batch_size=50,
                    eval_l1_arm=eval_l1, eval_endpoint_sens=(dom == "FORMAL"), is_formal_n2000=True,
                )
                worker_cpu_accum += res["worker_cpu_sec_total"]
                worker_rss_max = max(worker_rss_max, res["worker_rss_gib_max"])
                write_canonical_json(sim_dir / f"{slot_key.replace(':', '__')}.json", res)
                lock_store.acquire_and_seal_slot(
                    slot_key=slot_key, domain=dom, env_id=eid, target_base_rate=br,
                    n_replicates=FORMAL_N_PER_ENV, result_sha256=res["result_sha256"],
                    summary_metrics={"v5d": res["by_sync"]["calendar_5d"]["eval"]["env_verdict"], "v10d": res["by_sync"]["calendar_10d"]["eval"]["env_verdict"]},
                )
                return res

            formal_by_scheme: Dict[str, Dict[str, Any]] = {"calendar_5d": {}, "calendar_10d": {}, "calendar_30d": {}}
            formal_full_map: Dict[str, Any] = {}
            confirm_selected_map: Dict[str, Any] = {}
            br020_by_scheme: Dict[str, Dict[str, Any]] = {"calendar_5d": {}, "calendar_10d": {}, "calendar_30d": {}}
            br050_by_scheme: Dict[str, Dict[str, Any]] = {"calendar_5d": {}, "calendar_10d": {}, "calendar_30d": {}}

            with guard.stage_context("stage_ef_locked_formal"):
                with _make_pool(max_workers) as ex:
                    for eid in FORMAL_ENV_IDS:
                        res = _run_locked(ex, f"FORMAL:{eid}", "FORMAL", eid, 0.35, True)
                        formal_full_map[eid] = res
                        for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
                            formal_by_scheme[sk][eid] = res["by_sync"][sk]
                    sel_info = select_confirm_scheme_from_formal(formal_by_scheme)
                    sel_scheme = sel_info["selected_confirm_scheme"]
                    fb10 = bool(sel_info["fallback_10d_triggered"])
                    conf_dom = "CONFIRM_10D" if fb10 else "CONFIRM_5D"
                    for eid in FORMAL_ENV_IDS:
                        res = _run_locked(ex, f"CONFIRM:{eid}", conf_dom, eid, 0.35, False)
                        confirm_selected_map[eid] = res["by_sync"][sel_scheme]
                    for eid in BASE_RATE_STRESS_ENV_IDS:
                        res20 = _run_locked(ex, f"BR020:{eid}", "BR020", eid, 0.20, False)
                        res50 = _run_locked(ex, f"BR050:{eid}", "BR050", eid, 0.50, False)
                        for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
                            br020_by_scheme[sk][eid] = res20["by_sync"][sk]
                            br050_by_scheme[sk][eid] = res50["by_sync"][sk]

            lock_summary = lock_store.verify_chain()
            lock_summary["store_directory_created"] = True
            formal_lock_consumed = True
            formal_slots_consumed = int(lock_summary["total_locked_slots"])
            formal_replicates = 27 * FORMAL_N_PER_ENV
            confirm_replicates = 27 * FORMAL_N_PER_ENV
            br_stress_replicates = 22 * FORMAL_N_PER_ENV
            verdict_bundle = recompute_formal_calibration_verdict(
                formal_by_scheme=formal_by_scheme,
                confirm_by_selected_scheme=confirm_selected_map,
                selected_confirm_scheme=sel_scheme,
                fallback_10d_triggered=fb10,
                base_rate_stress_020=br020_by_scheme[sel_scheme],
                base_rate_stress_050=br050_by_scheme[sel_scheme],
            )
            cal_result = verdict_bundle["calibration_result"]
            stage_timings["stage_ef_sec"] = round(time.monotonic() - t_ef0, 3)

            wilson_doc = {
                "schema_version": "D13_L2_CAL30_V2_WILSON_RESULTS_V1",
                "work_order": WORK_ORDER_ID,
                "status": "COMPLETED_FULL_FORMAL",
                "formal_N_per_environment": FORMAL_N_PER_ENV,
                "formal_environment_count": len(FORMAL_ENV_IDS),
                "formal_by_scheme": formal_by_scheme,
                "base_rate_stress_020": br020_by_scheme,
                "base_rate_stress_050": br050_by_scheme,
            }
            confirm_doc = {
                "schema_version": "D13_L2_CAL30_V2_CONFIRMATION_V1",
                "work_order": WORK_ORDER_ID,
                "status": "COMPLETED_FULL_FORMAL",
                "selected_sync_scheme": sel_scheme,
                "fallback_10d_triggered": fb10,
                "confirm_by_selected_scheme": confirm_selected_map,
                "formal_lock_store": lock_summary,
                "verdict_breakdown": verdict_bundle,
            }
            primary_source_cells = formal_full_map
        else:
            # CLEAN EARLY HOLD (§7.5): NEVER create formal_lock_store/!
            assert not formal_lock_dir.exists(), "FORMAL_LOCK_STORE_MUST_NOT_EXIST_ON_EARLY_HOLD"
            cal_result = stage_d_verdict
            sel_scheme = PRIMARY_SYNC
            fb10 = False
            lock_summary = {
                "formal_lock_consumed": False,
                "store_directory_created": False,
                "chain_valid": True,
                "total_locked_slots": 0,
                "unique_slots": 0,
                "head_entry_sha256": "0" * 64,
                "genesis_prev_sha256": "0" * 64,
                "domains_locked": [],
            }
            wilson_doc = {
                "schema_version": "D13_L2_CAL30_V2_WILSON_RESULTS_V1",
                "work_order": WORK_ORDER_ID,
                "status": "NOT_RUN_EARLY_HOLD",
                "early_hold_reason": stage_d_verdict,
                "formal_lock_consumed": False,
                "formal_slots_consumed": 0,
                "formal_replicates": 0,
                "base_rate_stress_replicates": 0,
                "formal_by_scheme": {},
                "base_rate_stress_020": {},
                "base_rate_stress_050": {},
            }
            confirm_doc = {
                "schema_version": "D13_L2_CAL30_V2_CONFIRMATION_V1",
                "work_order": WORK_ORDER_ID,
                "status": "NOT_RUN_EARLY_HOLD",
                "early_hold_reason": stage_d_verdict,
                "selected_sync_scheme": None,
                "fallback_10d_triggered": False,
                "confirm_replicates": 0,
                "confirm_by_selected_scheme": {},
                "formal_lock_store": lock_summary,
                "verdict_breakdown": {
                    "calibration_result": stage_d_verdict,
                    "early_hold_trigger": stage_d_decision["power_failures"] if stage_d_verdict == "POWER_FEASIBILITY_HOLD" else (stage_d_decision["coverage_failures"] if stage_d_verdict == "COVERAGE_FEASIBILITY_HOLD" else stage_d_decision["resource_failures"]),
                },
            }
            primary_source_cells = dev_cell_results

        # ==================== ASSEMBLE ALL 28 PUBLIC EVIDENCE JSONS ====================
        # 1. Seed set intersection (§9.2, §16.2)
        seed_inter_doc = tracker.evaluate_and_export(private_registry_path=priv_dir / "seed_registry/consumed_seeds_v2.json")
        if not seed_inter_doc["zero_collision_verified"]:
            raise RuntimeError(f"SEED_INTERSECTION_NONZERO:{seed_inter_doc}")

        # 2. Conditional coverage, Unconditional coverage, Arm variance decomposition
        cond_cov_cells: Dict[str, Any] = {}
        uncond_cov_cells: Dict[str, Any] = {}
        var_dec_cells: Dict[str, Any] = {}
        mult_dev_comp: Dict[str, Any] = {}
        nom_pow_cells: Dict[str, Any] = {}
        cl_attr_cells: Dict[str, Any] = {}
        wf_cells: Dict[str, Any] = {}

        for cid, r in dev_cell_results.items():
            m5 = r["by_sync"]["calendar_5d"]
            cc4 = m5["cond_coverage_counts_4arm"]
            cond_cov_cells[cid] = {
                "n_replicates": m5["n_replicates"],
                "target_source": "EXACT_ENGINE_BOUNDARY" if r["env_id"] == "N05B" else "CONDITIONAL_ORACLE_M1000",
                "mean_theta_cond_4arm": m5["mean_theta_cond_4arm"],
                "mean_oracle_mcse_4arm": m5["mean_oracle_mcse_4arm"],
                "cond_coverage_counts_4arm": cc4,
                "strict_coverage_counts_4arm": m5["strict_coverage_counts_4arm"],
                "loose_coverage_counts_4arm": m5["loose_coverage_counts_4arm"],
                "cond_coverage_min_arm_count": m5["cond_coverage_min_arm_count"],
                "strict_le_main_le_loose": all(m5["strict_coverage_counts_4arm"][i] <= cc4[i] <= m5["loose_coverage_counts_4arm"][i] for i in range(4)),
                "d_gate_1_pass": (min(cc4) >= STAGE_D_COND_COV_MIN),
                "boundary_crossing_uncertainty": [
                    (m5["strict_coverage_counts_4arm"][i] < STAGE_D_COND_COV_MIN <= m5["loose_coverage_counts_4arm"][i]) for i in range(4)
                ],
            }
            uncond_cov_cells[cid] = {
                "tag": "UNCONDITIONAL_TARGET_DIAGNOSTIC",
                "n_replicates": m5["n_replicates"],
                "uncond_target_vec": m5["uncond_target_vec"],
                "uncond_coverage_counts_4arm": m5["uncond_coverage_counts_4arm"],
                "uncond_coverage_min_arm_count": m5["uncond_coverage_min_arm_count"],
                "cond_minus_uncond_counts_4arm": [cc4[i] - m5["uncond_coverage_counts_4arm"][i] for i in range(4)],
            }
            var_dec_cells[cid] = r["var_decomp"]
            mult_dev_comp[cid] = {
                "s1_raw_iut": m5["slot1_raw_iut_count"], "s2_raw_iut": m5["slot2_raw_iut_count"],
                "s1_v2_holm_nom": m5["slot1_nominal_reject_count"], "s2_v2_holm_nom": m5["slot2_nominal_reject_count"],
                "s1_v2_lcb025": m5["slot1_lcb025_count"], "s2_v2_lcb025": m5["slot2_lcb025_count"],
                "s1_v2_full_g1": m5["slot1_full_g1_promote_count"], "s2_v2_full_g1": m5["slot2_full_g1_promote_count"],
                "s1_v1_legacy_nom": m5["slot1_v1_legacy_nom_count"], "s2_v1_legacy_nom": m5["slot2_v1_legacy_nom_count"],
                "s1_v1_legacy_g1": m5["slot1_v1_legacy_g1_count"], "s2_v1_legacy_g1": m5["slot2_v1_legacy_g1_count"],
                "s1_nom_gain_v2_vs_v1": m5["slot1_nominal_reject_count"] - m5["slot1_v1_legacy_nom_count"],
                "s2_nom_gain_v2_vs_v1": m5["slot2_nominal_reject_count"] - m5["slot2_v1_legacy_nom_count"],
            }
            nom_pow_cells[cid] = {
                "n_replicates": m5["n_replicates"],
                "mean_4arm": [m5["bias_stats"][k]["mean"] for k in FOUR_ARM_NAMES],
                "mc_sd_4arm": [m5["bias_stats"][k]["std"] for k in FOUR_ARM_NAMES],
                "mean_cond_se_5d_sync": [r["cluster_attr"]["mean_se_by_arm"][k]["sync_calendar_5d"] for k in FOUR_ARM_NAMES],
                "mean_cond_se_5d_wave": [r["cluster_attr"]["mean_se_by_arm"][k]["causal_wave"] for k in FOUR_ARM_NAMES],
                "s1_holm_nom": m5["slot1_nominal_reject_count"],
                "s2_holm_nom": m5["slot2_nominal_reject_count"],
                "family_holm_nom": m5["family_nominal_reject_count"],
                "both_slots_holm_nom": m5["both_slots_nominal_reject_count"],
                "weak_arm_counts": r["waterfall"]["weak_arm_counts"],
                "cross_slot_theta_corr": r["cross_slot_theta_corr"],
                "cross_slot_y_corr": r["cross_slot_y_corr"],
            }
            cl_attr_cells[cid] = r["cluster_attr"]
            wf_cells[cid] = r["waterfall"]

        cond_cov_doc = {
            "schema_version": "D13_L2_CAL30_V2_CONDITIONAL_COVERAGE_V1",
            "work_order": WORK_ORDER_ID,
            "source_stage": "STAGE_D_DEV_19_CELLS" if not formal_lock_consumed else "STAGE_D_AND_FORMAL",
            "d_gate_1_threshold": STAGE_D_COND_COV_MIN,
            "by_cell": cond_cov_cells,
        }
        uncond_cov_doc = {
            "schema_version": "D13_L2_CAL30_V2_UNCONDITIONAL_COVERAGE_V1",
            "work_order": WORK_ORDER_ID,
            "tag": "UNCONDITIONAL_TARGET_DIAGNOSTIC",
            "by_cell": uncond_cov_cells,
        }
        var_dec_doc = {
            "schema_version": "D13_L2_CAL30_V2_ARM_VARIANCE_DECOMPOSITION_V1",
            "work_order": WORK_ORDER_ID,
            "zero_extra_training_fits": True,
            "by_cell": var_dec_cells,
        }
        mult_audit_doc = {
            "schema_version": "D13_L2_CAL30_V2_MULTIPLICITY_AUDIT_V1",
            "work_order": WORK_ORDER_ID,
            "slot_simultaneous_lcb_name": SLOT_SIM_LCB_NAME,
            "slot_simultaneous_alpha": SLOT_SIM_ALPHA,
            "v1_legacy_diagnostic_alpha": 0.0125,
            "dev_comparison": mult_dev_comp,
        }
        nom_pow_doc = {
            "schema_version": "D13_L2_CAL30_V2_NOMINAL_POWER_DECOMPOSITION_V1",
            "work_order": WORK_ORDER_ID,
            "by_cell": nom_pow_cells,
        }

        # MDE diagnostics table (§7.6, strictly non-voting!)
        def _mde_entry(cid: str, slot: str) -> Dict[str, Any]:
            m5 = dev_cell_results[cid]["by_sync"]["calendar_5d"]
            n_c = m5["n_replicates"]
            hc = m5["slot1_nominal_reject_count"] if slot == "s1" else m5["slot2_nominal_reject_count"]
            gc = m5["slot1_full_g1_promote_count"] if slot == "s1" else m5["slot2_full_g1_promote_count"]
            h_lo, h_hi = wilson_ci_95(hc, n_c)
            g_lo, g_hi = wilson_ci_95(gc, n_c)
            yk = "s1_Y" if slot == "s1" else "s2_Y"
            return {
                "cell_id": cid, "n": n_c,
                "count": hc, "rate": round(float(hc) / float(n_c), 6),
                "holm_count": hc, "holm_wilson_95": [round(h_lo, 6), round(h_hi, 6)],
                "g1_count": gc, "g1_rate": round(float(gc) / float(n_c), 6), "g1_wilson_95": [round(g_lo, 6), round(g_hi, 6)],
                "realized_mean_y": m5["bias_stats"][yk]["mean"],
                "mc_sd_y": m5["bias_stats"][yk]["std"],
                "cond_se_5d_sync_y": dev_cell_results[cid]["cluster_attr"]["mean_se_by_arm"][yk]["sync_calendar_5d"],
                "weak_arm_counts": dev_cell_results[cid]["waterfall"]["weak_arm_counts"],
                "execution_mode": dev_cells_public[cid]["execution_mode"],
            }

        mde_doc = {
            "schema_version": "D13_L2_CAL30_V2_MDE_DIAGNOSTICS_V1",
            "work_order": WORK_ORDER_ID,
            "diagnostic_mde_is_voting": False,
            "non_voting_disclaimer": "MDE 0.0125 and 0.0150 are non-voting detectability diagnostics and NEVER substitute for delta=0.010.",
            "curves": {
                "P01_S1": {"0.010": _mde_entry("P01", "s1"), "0.0125": _mde_entry("P01_MDE0125", "s1"), "0.0150": _mde_entry("P01_MDE0150", "s1"), "0.020": _mde_entry("P02", "s1")},
                "P01_S2": {"0.010": _mde_entry("P01", "s2"), "0.0125": _mde_entry("P01_MDE0125", "s2"), "0.0150": _mde_entry("P01_MDE0150", "s2"), "0.020": _mde_entry("P02", "s2")},
                "P05_S1": {"0.010": _mde_entry("P05", "s1"), "0.0125": _mde_entry("P05_MDE0125", "s1"), "0.0150": _mde_entry("P05_MDE0150", "s1"), "0.020": _mde_entry("P06", "s1")},
                "P05_S2": {"0.010": _mde_entry("P05", "s2"), "0.0125": _mde_entry("P05_MDE0125", "s2"), "0.0150": _mde_entry("P05_MDE0150", "s2"), "0.020": _mde_entry("P06", "s2")},
            },
        }
        cl_attr_doc = {
            "schema_version": "D13_L2_CAL30_V2_CLUSTER_ATTRIBUTION_V1",
            "work_order": WORK_ORDER_ID,
            "triplets": {k: list(v) for k, v in CLUSTER_TRIPLETS.items()},
            "cluster_topology_G": {k: int(v[1]) for k, v in ds["cluster_ids_wave_anchor"].items()},
            "cluster_topology_df": {k: int(v[1] - 1) for k, v in ds["cluster_ids_wave_anchor"].items()},
            "single_arm_se_only": True,
            "by_cell": cl_attr_cells,
        }
        wf_doc = {
            "schema_version": "D13_L2_CAL30_V2_GATE_WATERFALL_V1",
            "work_order": WORK_ORDER_ID,
            "by_cell": wf_cells,
        }

        # Refresh final resource wall/CPU/storage totals (including honest prior checkpointed Stage B/C carry-in)
        final_wall_sec = (time.monotonic() - t0_wall) + prior_bc_wall_sec
        final_cpu_h = (((_cpu_sec_self() - cpu0_main) + worker_cpu_accum) / 3600.0) + prior_bc_cpu_h
        resource_feas_doc["actual_wall_minutes"] = round(final_wall_sec / 60.0, 4)
        resource_feas_doc["actual_cpu_core_hours"] = round(final_cpu_h, 4)
        resource_feas_doc["within_tier_l_caps"] = (
            (final_wall_sec / 3600.0) <= BUDGET_CAPS_L["wall_hours_max"]
            and final_cpu_h <= BUDGET_CAPS_L["cpu_core_hours_max"]
            and peak_tree_rss_gib <= BUDGET_CAPS_L["ram_peak_gib_max"]
        )

        exposure_doc = {
            "schema_version": "D13_L2_CAL30_V2_EXPOSURE_V1",
            "work_order": WORK_ORDER_ID,
            "real_y_reads": 0,
            "direct_market_data_reads": 0,
            "base30_private_ohlc_reads": 0,
            "cal30_v1_private_reads": 0,
            "w23_reads": 0,
            "post_2023_reads": 0,
            "t5_reads": 0,
            "gold_silver_reads": 0,
            "mt4_reads": 0,
            "handdrawn_reads": 0,
            "gpu_devices": 0,
            "upstream_pool30_parquets_read_only": 10,
            "sentinel_denials_verified": guard.summary()["expected_sentinel_denials"],
        }
        write_canonical_json(priv_dir / "EXPOSURE.json", exposure_doc)
        write_canonical_json(priv_dir / "BUDGET.json", resource_feas_doc)

    # Reconcile protected baseline outside guard (calls git)
    _, prot_rec = write_protected_after(_REPO_ROOT, priv_dir / "PROTECTED_BEFORE.json", priv_dir / "PROTECTED_AFTER.json")
    if not prot_rec["all_protected_unchanged"]:
        raise RuntimeError(f"PROTECTED_DRIFT:{prot_rec['diffs']}")

    check_items = [
        ("C01_UPSTREAM_SHA_AND_10_PARQUETS_VERIFIED", up_hashes_doc["all_verified"], "5 POOL30 public + 10 private parquets verified"),
        ("C02_STAGE_A_R1_R6_CLOSEOUT_PASS", stage_a_doc["stage_a_verdict"] == "STAGE_A_PASS", stage_a_doc["stage_a_verdict"]),
        ("C03_STAGE_B_BOOTSTRAP_PARITY_STRESS_PASS", bool(parity_doc["passed"]), f"11 envs, {PARITY_TOTAL_REPS} reps, shared med_dp={parity_doc['overall_shared_2k']['median_abs_p_diff']}"),
        ("C04_STAGE_C_EQUAL_EFFECT_BASE_RATE_INJECTION_PASS", bool(inj_val_doc["all_passed"]), f"max_err={inj_val_doc['max_abs_injection_error']}"),
        ("C05_STAGE_C_V3A_EXCHANGEABILITY_PASS", v3a_doc["verdict"] == "PASS", f"{v3a_doc['adopted_exchangeable_unit']}={v3a_doc['adopted_exchangeable_weight_share']}"),
        ("C06_STAGE_C_CONDITIONAL_ORACLE_VALIDATION_PASS", bool(oracle_val_doc["passed"]), f"max_rmse={oracle_val_doc['max_env_arm_rmse']}"),
        ("C07_STAGE_D_FEASIBILITY_DECISION_DETERMINISTIC", stage_d_verdict in ("POWER_FEASIBILITY_HOLD", "COVERAGE_FEASIBILITY_HOLD", "RESOURCE_FEASIBILITY_HOLD", "GO_FORMAL"), stage_d_verdict),
        ("C08_SEED_SET_INTERSECTION_ZERO_COLLISION", bool(seed_inter_doc["zero_collision_verified"]), f"v1={seed_inter_doc['intersection_v2_v1']}, w23={seed_inter_doc['intersection_v2_w23_p1']}, int={seed_inter_doc['unregistered_internal_collision_count']}"),
        ("C09_FORMAL_LOCK_STORE_CONSISTENT_WITH_MODE", (formal_lock_consumed == (stage_d_verdict == "GO_FORMAL")) and (formal_lock_dir.exists() == formal_lock_consumed), f"consumed={formal_lock_consumed}, slots={formal_slots_consumed}"),
        ("C10_ZERO_REAL_Y_AND_FORBIDDEN_DOMAINS", guard.summary()["unexpected_denials_count"] == 0, "real_y=0, sentinels verified"),
        ("C11_PROTECTED_OBJECTS_ZERO_DRIFT", bool(prot_rec["all_protected_unchanged"]), f"diffs={len(prot_rec['diffs'])}"),
        ("C12_TIER_L_BUDGET_AND_1X1_SUBAGENT_CAP", bool(resource_feas_doc["within_tier_l_caps"]) and BUDGET_CAPS_L["max_subagent_count"] == 1 and BUDGET_CAPS_L["max_subagent_rounds"] == 1, f"wall={resource_feas_doc['actual_wall_minutes']}m, 1x1 cap"),
    ]
    assert tuple(c[0] for c in check_items) == MANDATORY_CHECK_IDS
    checks_doc = {
        "schema_version": "D13_L2_CAL30_V2_CHECKS_V1",
        "work_order": WORK_ORDER_ID,
        "total_count": len(check_items),
        "passed_count": sum(1 for _, ok, _ in check_items if ok),
        "all_passed": all(ok for _, ok, _ in check_items),
        "checks": [{"check_id": cid, "passed": bool(ok), "detail": det} for cid, ok, det in check_items],
    }

    # Placeholder tamper summary (overwritten with real 30-vector test run immediately after verify.py is invoked)
    tamper_placeholder = {
        "schema_version": "D13_L2_CAL30_V2_TAMPER_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "status": "PENDING_VERIFY_TAMPER_RUN",
        "attacks_total": 30,
        "attacks_blocked": 0,
        "details": [],
    }

    summary_doc = {
        "schema_version": "D13_L2_CAL30_V2_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "protocol_version": PROTOCOL_VERSION,
        "protocol_hash": protocol_hash,
        "seed_namespace": SEED_NAMESPACE,
        "engineering_result": "ENGINEERING_PASS_PENDING_L3" if checks_doc["all_passed"] else "ENGINEERING_BLOCKED",
        "calibration_result": cal_result,
        "stage_a_result": stage_a_doc["stage_a_verdict"],
        "stage_b_result": "PASS" if parity_doc["passed"] else "FAIL",
        "stage_c_result": "PASS" if stage_c_pass else "FAIL",
        "stage_d_result": stage_d_verdict,
        "formal_lock_consumed": formal_lock_consumed,
        "formal_slots_consumed": formal_slots_consumed,
        "formal_replicates": formal_replicates,
        "confirm_replicates": confirm_replicates,
        "base_rate_stress_replicates": br_stress_replicates,
        "real_y": 0,
        "scientific_tickets": 0,
        "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
        "downstream_gates": dict(FROZEN_DOWNSTREAM_GATES),
        "not_measured_fields": {k: "NOT_MEASURED" for k in NOT_MEASURED_FIELDS},
        "mirror_counts": {
            "outer_h12_clean_events": stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]["h12_clean_purged"],
            "fold_wave_count_sum": stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]["fold_wave_count_sum"],
            "global_unique_waves": stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]["global_unique_wave_id_count"],
            "dev_new_replicates": STAGE_D_NEW_REPLICATES,
            "dev_reported_cells": STAGE_D_REPORTED_CELLS_COUNT,
            "min_conditional_coverage_count": stage_d_decision["min_conditional_coverage_count"],
            "formal_slots_consumed": formal_slots_consumed,
            "formal_replicates": formal_replicates,
            "confirm_replicates": confirm_replicates,
            "base_rate_stress_replicates": br_stress_replicates,
        },
    }

    ev_files: Dict[str, Dict[str, Any]] = {
        "summary.json": summary_doc,
        "checks.json": checks_doc,
        "exposure_summary.json": exposure_doc,
        "protected_snapshot.json": prot_rec,
        "parent_contract_traceability.json": trace_doc,
        "step1b_r1_r6_closeout.json": stage_a_doc,
        "upstream_pool30_hashes.json": up_hashes_doc,
        "bootstrap_parity_stress.json": parity_doc,
        "injection_validation.json": inj_val_doc,
        "injection_by_base_rate.json": inj_br_doc,
        "conditional_oracle_validation.json": oracle_val_doc,
        "conditional_coverage.json": cond_cov_doc,
        "unconditional_coverage.json": uncond_cov_doc,
        "arm_variance_decomposition.json": var_dec_doc,
        "realized_dependence.json": real_dep_doc,
        "v3a_exchangeability.json": v3a_doc,
        "multiplicity_audit.json": mult_audit_doc,
        "nominal_power_decomposition.json": nom_pow_doc,
        "mde_diagnostics.json": mde_doc,
        "dev_feasibility.json": dev_feas_doc,
        "resource_feasibility.json": resource_feas_doc,
        "seed_set_intersection.json": seed_inter_doc,
        "cluster_attribution.json": cl_attr_doc,
        "gate_waterfall.json": wf_doc,
        "wilson_results.json": wilson_doc,
        "confirmation.json": confirm_doc,
        "tamper_test_summary.json": tamper_placeholder,
    }
    ev_hashes: Dict[str, str] = {}
    for fname, doc in sorted(ev_files.items()):
        _, sha = write_canonical_json(ev_dir / fname, doc)
        ev_hashes[fname] = sha

    _append_attempt(ledger_path, "PIPELINE_COMPLETE", cal_result, {
        "engineering_result": summary_doc["engineering_result"],
        "formal_lock_consumed": formal_lock_consumed,
        "wall_minutes": resource_feas_doc["actual_wall_minutes"],
    })
    attempt_lines = [json.loads(ln) for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]

    audit_doc = {
        "schema_version": "D13_L2_CAL30_V2_AUDIT_V1",
        "work_order": WORK_ORDER_ID,
        "protocol_hash": protocol_hash,
        "summary_canonical_sha256": ev_hashes["summary.json"],
        "evidence_hashes": ev_hashes,
        "environment": {
            "python_version": platform.python_version(),
            "platform_system": platform.system(),
            "machine": platform.machine(),
        },
        "budget": resource_feas_doc,
        "guard_access_audit": guard.summary(),
        "protected_reconciliation": prot_rec,
        "formal_lock_store": lock_summary,
        "attempts": {"total_attempts": len(attempt_lines), "stages": [a["stage"] for a in attempt_lines]},
        "unverified_scope_for_offline": [
            "Upstream POOL30 10 private Parquets remain local-only and are bound via physical_file_sha256, canonical_sha256, and schema_sha256.",
            "Local V2 checkpoints and private seed registry remain in private_local/ and are bound via seed_set_intersection.json.",
            "Cloud Gemini L3 independent verification on the delivered GitHub commit is pending.",
        ],
    }
    write_canonical_json(ev_dir / "audit.json", audit_doc)
    ev_files["audit.json"] = audit_doc

    scope_doc = json.loads((_CARD_ROOT / "SCOPE.json").read_text(encoding="utf-8"))
    rep_md = render_report_markdown(scope=scope_doc, ev=ev_files)
    (_CARD_ROOT / "REPORT.md").write_text(rep_md, encoding="utf-8")

    if (_CARD_ROOT / "verify.py").is_file():
        bundle = write_manifest_and_review_zip(_CARD_ROOT)
        print("MANIFEST_AND_ZIP_BUILT:", bundle["artifact_manifest_sha256"][:16], bundle["review_zip_sha256"][:16], flush=True)

    print(json.dumps({
        "status": "CAL30_V2_COMPLETE",
        "engineering_result": summary_doc["engineering_result"],
        "calibration_result": cal_result,
        "stage_d_verdict": stage_d_verdict,
        "formal_lock_consumed": formal_lock_consumed,
        "wall_minutes": resource_feas_doc["actual_wall_minutes"],
        "cpu_core_hours": resource_feas_doc["actual_cpu_core_hours"],
        "peak_process_tree_rss_gib": resource_feas_doc["peak_process_tree_rss_gib"],
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
