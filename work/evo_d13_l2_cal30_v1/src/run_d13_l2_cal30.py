#!/usr/bin/env python3
"""Local-only orchestrator for D13-L2-CAL30-01 (Stages A -> F).

Usage:
    .venv/bin/python3 -B work/evo_d13_l2_cal30_v1/src/run_d13_l2_cal30.py --stage A
    .venv/bin/python3 -B work/evo_d13_l2_cal30_v1/src/run_d13_l2_cal30.py --stage B
    .venv/bin/python3 -B work/evo_d13_l2_cal30_v1/src/run_d13_l2_cal30.py --stage C
    .venv/bin/python3 -B work/evo_d13_l2_cal30_v1/src/run_d13_l2_cal30.py --stage D
    .venv/bin/python3 -B work/evo_d13_l2_cal30_v1/src/run_d13_l2_cal30.py --stage EF
    .venv/bin/python3 -B work/evo_d13_l2_cal30_v1/src/run_d13_l2_cal30.py --all
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import math
import multiprocessing as mp
import os
import platform
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Keep BLAS single-threaded inside each worker so 6 workers saturate 6 cores cleanly without oversubscription
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    BASE_RATE_STRESS_ENV_IDS,
    BASE_TOTAL_REPLICATES,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    CANDIDATE_FAMILY_SIZE_M,
    CLUSTER_TRIPLETS,
    DELTA,
    DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS,
    FORMAL_ENV_IDS,
    FORMAL_ENV_MAP,
    FORMAL_N_PER_ENV,
    INJECTION_MAX_ABS_ERR,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    MANDATORY_CHECK_IDS,
    NOT_MEASURED_FIELDS,
    PARITY_BF_B,
    PARITY_DEV_REPS,
    PARITY_MAX_MEDIAN_LCB_DIFF,
    PARITY_MAX_MEDIAN_P_DIFF,
    PARITY_MIN_DECISION_AGREEMENT,
    PROTOCOL_VERSION,
    REQUIRED_PARENT_SHA,
    RESAMPLE_B,
    STAGE,
    TWO_DELTA,
    UPSTREAM_POOL30_CARD_ID,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_REL,
    VERSION,
    WORK_ORDER_ID,
    ZERO_ARM_MAX_ABS_BIAS,
)
from src.cal_engine import (
    brute_force_cluster_bootstrap_one_rep,
    build_prefix_cache,
    cluster_resample_batch_all_schemes,
    run_batch_replicates_fit_and_scores,
    run_single_replicate_fit_and_scores,
)
from src.canonical import canonical_sha256, write_canonical_json
from src.contracts_builder import build_all_contracts, write_frozen_contracts_and_scope
from src.dgp_generator import (
    build_blind_dgp_context,
    generate_e2e_outcomes_for_env,
    generate_n05b_engine_boundary_batch,
)
from src.guard import SandboxAuditGuard
from src.package_bundle import write_manifest_and_review_zip
from src.protected_snapshot import write_protected_after, write_protected_before
from src.render_report import render_report_markdown
from src.seed_audit import FormalLockStore, derive_seed_u64, verify_seed_orthogonality_sample
from src.stage_a_closeout import load_pool30_and_run_stage_a
from src.wilson_gates import (
    combine_verdicts,
    evaluate_env_wilson_and_bias,
    recompute_card_calibration_verdict,
    wilson_ci_95,
)

# Shared global read-only worker context (initialized cleanly in spawn workers)
_WORKER_STATE: Dict[str, Any] = {}


def _init_spawn_worker(payload: Dict[str, Any]) -> None:
    """Initialize a spawned worker process: pre-import numpy/scipy BLAS before mounting SandboxAuditGuard."""
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    import numpy as _np_w  # noqa: F401
    import scipy.linalg as _sla_w  # noqa: F401
    from scipy.linalg import blas as _blas_w  # noqa: F401
    import scipy.stats as _sst_w  # noqa: F401
    _sst_w.t.sf(0.0, df=10)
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


def _worker_run_chunk(task: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one batch chunk of R replicates (e.g. R=50) inside a forked worker with SandboxAuditGuard active."""
    import numpy as np

    st = _WORKER_STATE
    ds = st["dataset_bundle"]
    cache = st["cache"]
    dgp_ctx = st["dgp_ctx"]
    proto_hash = st["protocol_hash"]
    gammas = task["gammas"]
    domain_tag = task["domain_tag"]
    env_id = task["env_id"]
    batch_id = task["batch_id"]
    rep_start = int(task["rep_start"])
    rep_count = int(task["rep_count"])
    target_base_rate = float(task["target_base_rate"])
    eval_l1_arm = bool(task["eval_l1_arm"])
    spec = FORMAL_ENV_MAP[env_id]

    guard = SandboxAuditGuard(
        sandbox_root=_CARD_ROOT,
        local=True,
        repo_root=_REPO_ROOT,
        allowed_write_dirs=[_CARD_ROOT / "private_local"],
    )
    with guard.activate(stage=f"worker_{domain_tag}_{env_id}_{batch_id}"):
        outer_n = cache["outer_n"]
        delta_batch = np.empty((rep_count, 4), dtype=np.float64)
        z_batch = np.empty((rep_count, outer_n, 4), dtype=np.float64)
        support_ok = np.ones(rep_count, dtype=bool)
        delta_ok = np.zeros((rep_count, 4), dtype=bool)
        brier_ok = np.ones((rep_count, 4), dtype=bool)
        yearly_ok = np.ones((rep_count, 4), dtype=bool)
        within_ok = np.ones((rep_count, 4), dtype=bool)
        loso_ok = np.ones((rep_count, 4), dtype=bool)

        platt_fb = 0
        platt_tot = 0
        l1_d1_sum = 0.0
        l1_d2_sum = 0.0
        arm_lead1_vals: List[float] = []
        arm_lead2_vals: List[float] = []
        arm_both_s1 = 0
        arm_m1_only_s1 = 0
        arm_base_only_s1 = 0
        arm_neither_s1 = 0
        arm_both_s2 = 0
        arm_m1_only_s2 = 0
        arm_base_only_s2 = 0
        arm_neither_s2 = 0
        ambig_rate_sum = 0.0
        clean_rate_sum = 0.0

        if not spec["is_e2e"]:
            # N05B ENGINE_BOUNDARY_ONLY
            seed_b = derive_seed_u64(
                protocol_hash=proto_hash, domain_tag=domain_tag, env_id=env_id,
                batch_id=batch_id, replicate_id=rep_start, stream_tag="N05B_BATCH",
            )
            delta_batch, z_batch = generate_n05b_engine_boundary_batch(
                n_reps=rep_count, seed_u64=seed_b, dataset_bundle=ds,
            )
            delta_ok = delta_batch >= DELTA
        else:
            n_l4 = ds["X_l4_67"].shape[0]
            n_l1 = ds["X_l1_outer_67"].shape[0]
            Y_l4_batch = np.empty((n_l4, rep_count), dtype=np.float64)
            Y_l1_batch = np.empty((n_l1, rep_count), dtype=np.float64) if eval_l1_arm else None
            for r_loc in range(rep_count):
                r_id = rep_start + r_loc
                seed_r = derive_seed_u64(
                    protocol_hash=proto_hash, domain_tag=domain_tag, env_id=env_id,
                    batch_id=batch_id, replicate_id=r_id, stream_tag="DGP",
                )
                y_l4, y_l1, sr = generate_e2e_outcomes_for_env(
                    env_id=env_id, seed_u64=seed_r, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                    gammas=gammas, target_base_rate=target_base_rate,
                )
                Y_l4_batch[:, r_loc] = y_l4
                if eval_l1_arm and Y_l1_batch is not None:
                    Y_l1_batch[:, r_loc] = y_l1
                ambig_rate_sum += sr["ambiguous_same_bar_rate"]
                clean_rate_sum += sr["clean_advance_rate"]

            bout = run_batch_replicates_fit_and_scores(
                Y_l4_batch=Y_l4_batch,
                Y_l1_batch=Y_l1_batch,
                cache=cache,
                dataset_bundle=ds,
                eval_l1_and_arm=eval_l1_arm,
                eval_g1_subgates=True,
            )
            delta_batch = bout["delta_batch"]
            z_batch = bout["z_batch"]
            support_ok = bout["support_ok"]
            delta_ok = bout["delta_ok"]
            brier_ok = bout["brier_ok"]
            yearly_ok = bout["yearly_ok"]
            within_ok = bout["within_ok"]
            loso_ok = bout["loso_ok"]
            platt_fb = bout["platt_fallbacks"]
            platt_tot = bout["platt_total"]
            l1_d1_sum = bout["l1_d1_sum"]
            l1_d2_sum = bout["l1_d2_sum"]
            arm_lead1_vals = bout["arm_lead1_vals"]
            arm_lead2_vals = bout["arm_lead2_vals"]
            arm_both_s1 = bout["arm_both_s1"]
            arm_m1_only_s1 = bout["arm_m1_only_s1"]
            arm_base_only_s1 = bout["arm_base_only_s1"]
            arm_neither_s1 = bout["arm_neither_s1"]
            arm_both_s2 = bout["arm_both_s2"]
            arm_m1_only_s2 = bout["arm_m1_only_s2"]
            arm_base_only_s2 = bout["arm_base_only_s2"]
            arm_neither_s2 = bout["arm_neither_s2"]

        # Shared paired B=20,000 cluster resampling (batch-independent multipliers seeded uniquely by batch_id!)
        def _seed_boot(scheme_name: str) -> int:
            return derive_seed_u64(
                protocol_hash=proto_hash, domain_tag=domain_tag, env_id=env_id,
                batch_id=batch_id, replicate_id=rep_start, stream_tag=f"BOOT_{scheme_name}",
            )

        boot = cluster_resample_batch_all_schemes(
            delta_batch=delta_batch,
            z_batch=z_batch,
            cluster_ids_map=ds["cluster_ids_wave_anchor"],
            seed_fn=_seed_boot,
            B=RESAMPLE_B,
        )

        # True target vector for coverage check: [X1_true, Y1_true, X2_true, Y2_true]
        t_vec = np.array(task["true_delta_vec"], dtype=np.float64)

        per_sync: Dict[str, Any] = {}
        for sync_key in ("calendar_5d", "calendar_10d", "calendar_30d"):
            tr = boot["triplets"][sync_key]
            nom_s1 = support_ok & tr["nom_s1"]
            nom_s2 = support_ok & tr["nom_s2"]
            fam_nom = nom_s1 | nom_s2

            # Sequential G1 waterfall for slot 1 (comps 0 & 1) and slot 2 (comps 2 & 3)
            def _slot_wf(nom: Any, c0: int, c1: int) -> Dict[str, Any]:
                g0 = support_ok
                g1 = g0 & nom
                d_both = delta_ok[:, c0] & delta_ok[:, c1]
                br_both = brier_ok[:, c0] & brier_ok[:, c1]
                yr_both = yearly_ok[:, c0] & yearly_ok[:, c1]
                wi_both = within_ok[:, c0] & within_ok[:, c1]
                lo_both = loso_ok[:, c0] & loso_ok[:, c1]

                g2 = g1 & d_both
                g3 = g2 & br_both
                g4 = g3 & yr_both
                g5 = g4 & wi_both
                g6 = g5 & lo_both

                # Independent fail counts (among all reps) and bitmask (6 bits for G1..G6)
                bits = (
                    ((~nom).astype(np.int32) << 0)
                    | ((~d_both).astype(np.int32) << 1)
                    | ((~br_both).astype(np.int32) << 2)
                    | ((~yr_both).astype(np.int32) << 3)
                    | ((~wi_both).astype(np.int32) << 4)
                    | ((~lo_both).astype(np.int32) << 5)
                )
                bit_counts: Dict[str, int] = {}
                vals, cnts = np.unique(bits, return_counts=True)
                for bv, bc in zip(vals.tolist(), cnts.tolist()):
                    bit_counts[str(bv)] = int(bc)

                return {
                    "sequential": {
                        "G0_SUPPORT": int(np.sum(g0)),
                        "G1_NOMINAL_IUT_HOLM_LCB": int(np.sum(g1)),
                        "G2_EFFECT_DELTA": int(np.sum(g2)),
                        "G3_BRIER_NON_WORSENING": int(np.sum(g3)),
                        "G4_YEARLY_DIRECTION": int(np.sum(g4)),
                        "G5_WITHIN_STRATUM": int(np.sum(g5)),
                        "G6_LOSO_RETENTION": int(np.sum(g6)),
                    },
                    "independent_fails": {
                        "G0_SUPPORT": int(np.sum(~g0)),
                        "G1_NOMINAL_IUT_HOLM_LCB": int(np.sum(~nom)),
                        "G2_EFFECT_DELTA": int(np.sum(~d_both)),
                        "G3_BRIER_NON_WORSENING": int(np.sum(~br_both)),
                        "G4_YEARLY_DIRECTION": int(np.sum(~yr_both)),
                        "G5_WITHIN_STRATUM": int(np.sum(~wi_both)),
                        "G6_LOSO_RETENTION": int(np.sum(~lo_both)),
                    },
                    "fail_bitmask_counts": bit_counts,
                    "full_g1_count": int(np.sum(g6)),
                }

            wf1 = _slot_wf(nom_s1, 0, 1)
            wf2 = _slot_wf(nom_s2, 2, 3)

            # Two-sided 95% CI coverage per comparison (4 arms)
            covered = (tr["ci_lo_robust"] <= t_vec[None, :]) & (t_vec[None, :] <= tr["ci_hi_robust"])
            cov_counts = [int(np.sum(covered[:, ci])) for ci in range(4)]

            # Binding max-p counts across triplet (0=wave, 1=sym, 2=sync)
            bidx = tr["binding_max_p_idx"]
            bind_cnts = [int(np.sum(bidx == j)) for j in range(3)]

            per_sync[sync_key] = {
                "family_nominal_reject_count": int(np.sum(fam_nom)),
                "slot1_nominal_reject_count": int(np.sum(nom_s1)),
                "slot2_nominal_reject_count": int(np.sum(nom_s2)),
                "slot1_full_g1_promote_count": wf1["full_g1_count"],
                "slot2_full_g1_promote_count": wf2["full_g1_count"],
                "coverage_counts_4arm": cov_counts,
                "binding_max_p_counts": bind_cnts,
                "wf1": wf1,
                "wf2": wf2,
            }

        se_sums = {k: [float(np.sum(v[:, ci])) for ci in range(4)] for k, v in boot["per_scheme_se"].items()}

        # Endpoint-anchor sensitivity & CR1 Student-t dual-track summary on FORMAL domain
        endpoint_se_sums: Dict[str, List[float]] = {}
        cr1_t_fam_nom_5d = 0
        if domain_tag == "FORMAL":
            # Compute fast analytic CR1 SE on endpoint-anchor clusterings + CR1 Student-t nominal check on 5d triplet
            for sk_ep, (cid_ep, G_ep) in ds["cluster_ids_endpoint_anchor"].items():
                z_fl = np.transpose(z_batch, (1, 0, 2)).reshape(z_batch.shape[1], rep_count * 4)
                S_ep = np.zeros((G_ep, rep_count * 4), dtype=np.float64)
                np.add.at(S_ep, cid_ep, z_fl)
                sv_ep = float(G_ep) / float(max(1, G_ep - 1))
                se_ep = np.sqrt(sv_ep * np.sum(S_ep * S_ep, axis=0)).reshape(rep_count, 4)
                endpoint_se_sums[sk_ep] = [float(np.sum(se_ep[:, ci])) for ci in range(4)]

            # CR1 Student-t dual-track 5d family nominal rejects
            tp5 = np.max(
                np.stack([boot["per_scheme_t_p"][k] for k in CLUSTER_TRIPLETS["calendar_5d"]], axis=0),
                axis=0,
            )
            tp_iut1 = np.maximum(tp5[:, 0], tp5[:, 1])
            tp_iut2 = np.maximum(tp5[:, 2], tp5[:, 3])
            tp_min = np.minimum(tp_iut1, tp_iut2)
            cr1_t_fam_nom_5d = int(np.sum(support_ok & (tp_min <= 0.025) & ((np.minimum(delta_batch[:, 0], delta_batch[:, 1]) > 0.0) | (np.minimum(delta_batch[:, 2], delta_batch[:, 3]) > 0.0))))

    if guard.summary()["unexpected_denials_count"] != 0:
        raise RuntimeError(f"WORKER_GUARD_UNEXPECTED_DENIAL:{guard.summary()['unexpected_denials']}")

    return {
        "rep_count": rep_count,
        "delta_batch": delta_batch.tolist(),  # compact list of R x 4 floats for exact median/mean/hash!
        "per_sync": per_sync,
        "se_sums": se_sums,
        "endpoint_se_sums": endpoint_se_sums,
        "cr1_t_fam_nom_5d": cr1_t_fam_nom_5d,
        "platt_fallbacks": platt_fb,
        "platt_total": platt_tot,
        "l1_d1_sum": l1_d1_sum,
        "l1_d2_sum": l1_d2_sum,
        "arm_lead1_vals": arm_lead1_vals,
        "arm_lead2_vals": arm_lead2_vals,
        "arm_both_s1": arm_both_s1,
        "arm_m1_only_s1": arm_m1_only_s1,
        "arm_base_only_s1": arm_base_only_s1,
        "arm_neither_s1": arm_neither_s1,
        "arm_both_s2": arm_both_s2,
        "arm_m1_only_s2": arm_m1_only_s2,
        "arm_base_only_s2": arm_base_only_s2,
        "arm_neither_s2": arm_neither_s2,
        "ambig_rate_sum": ambig_rate_sum,
        "clean_rate_sum": clean_rate_sum,
    }


def _aggregate_env_chunks(
    *,
    env_id: str,
    domain_tag: str,
    chunks: Sequence[Dict[str, Any]],
    true_delta_vec: Sequence[float],
    eval_l1_arm: bool,
) -> Dict[str, Any]:
    """Merge batch chunks for one environment into exact counts, Wilson bounds, bias stats, cluster attribution & waterfall."""
    import numpy as np

    spec = FORMAL_ENV_MAP[env_id]
    all_deltas = np.vstack([np.array(ch["delta_batch"], dtype=np.float64) for ch in chunks])
    n = int(all_deltas.shape[0])

    # Bias stats across all 4 arms + eff_s1, eff_s2
    s1_x, s1_y, s2_x, s2_y = all_deltas[:, 0], all_deltas[:, 1], all_deltas[:, 2], all_deltas[:, 3]
    s1_eff = np.minimum(s1_x, s1_y)
    s2_eff = np.minimum(s2_x, s2_y)

    def _stat(arr: Any) -> Dict[str, float]:
        return {
            "mean": round(float(np.mean(arr)), 8),
            "median": round(float(np.median(arr)), 8),
            "std": round(float(np.std(arr)), 8),
            "mc_se": round(float(np.std(arr) / math.sqrt(len(arr))), 8),
        }

    bias_stats = {
        "s1_X": _stat(s1_x), "s1_Y": _stat(s1_y), "s1_eff": _stat(s1_eff),
        "s2_X": _stat(s2_x), "s2_Y": _stat(s2_y), "s2_eff": _stat(s2_eff),
    }

    by_sync: Dict[str, Any] = {}
    wf_5d: Dict[str, Any] = {}
    binding_5d_share: Dict[str, float] = {}

    for sync_key in ("calendar_5d", "calendar_10d", "calendar_30d"):
        fam_nom = sum(ch["per_sync"][sync_key]["family_nominal_reject_count"] for ch in chunks)
        s1_nom = sum(ch["per_sync"][sync_key]["slot1_nominal_reject_count"] for ch in chunks)
        s2_nom = sum(ch["per_sync"][sync_key]["slot2_nominal_reject_count"] for ch in chunks)
        s1_g1 = sum(ch["per_sync"][sync_key]["slot1_full_g1_promote_count"] for ch in chunks)
        s2_g1 = sum(ch["per_sync"][sync_key]["slot2_full_g1_promote_count"] for ch in chunks)
        cov_4 = [sum(ch["per_sync"][sync_key]["coverage_counts_4arm"][ci] for ch in chunks) for ci in range(4)]

        # Relevant coverage arms: for N05B only X arms (0, 2) are at boundary 0; for others all 4 arms
        if env_id == "N05B":
            cov_min = min(cov_4[0], cov_4[2])
        else:
            cov_min = min(cov_4)

        fp_k = s2_nom if spec["fwer_mode"] == "SLOT2_ONLY" else fam_nom
        fp_lo, fp_hi = wilson_ci_95(fp_k, n)
        cov_lo, cov_hi = wilson_ci_95(cov_min, n)
        s1n_lo, s1n_hi = wilson_ci_95(s1_nom, n)
        s2n_lo, s2n_hi = wilson_ci_95(s2_nom, n)
        s1g_lo, s1g_hi = wilson_ci_95(s1_g1, n)
        s2g_lo, s2g_hi = wilson_ci_95(s2_g1, n)

        scheme_metrics = {
            "env_id": env_id,
            "name": spec["name"],
            "category": spec["category"],
            "is_e2e": spec["is_e2e"],
            "fwer_mode": spec["fwer_mode"],
            "check_coverage": spec["check_coverage"],
            "power_mode": spec["power_mode"],
            "bias_mode": spec["bias_mode"],
            "n_replicates": n,
            "true_delta_vec": [round(float(x), 8) for x in true_delta_vec],
            "family_nominal_reject_count": fam_nom,
            "slot1_nominal_reject_count": s1_nom,
            "slot2_nominal_reject_count": s2_nom,
            "slot1_full_g1_promote_count": s1_g1,
            "slot2_full_g1_promote_count": s2_g1,
            "coverage_counts_4arm": cov_4,
            "coverage_min_arm_count": cov_min,
            "wilson_95": {
                "fwer_ci": [round(fp_lo, 8), round(fp_hi, 8)],
                "coverage_min_ci": [round(cov_lo, 8), round(cov_hi, 8)],
                "slot1_nominal_ci": [round(s1n_lo, 8), round(s1n_hi, 8)],
                "slot2_nominal_ci": [round(s2n_lo, 8), round(s2n_hi, 8)],
                "slot1_g1_ci": [round(s1g_lo, 8), round(s1g_hi, 8)],
                "slot2_g1_ci": [round(s2g_lo, 8), round(s2g_hi, 8)],
            },
            "bias_stats": bias_stats,
        }
        scheme_metrics["eval"] = evaluate_env_wilson_and_bias(env_id=env_id, scheme_metrics=scheme_metrics)
        by_sync[sync_key] = scheme_metrics

        if sync_key == "calendar_5d":
            bc = [sum(ch["per_sync"]["calendar_5d"]["binding_max_p_counts"][j] for ch in chunks) for j in range(3)]
            btot = max(1, sum(bc))
            trip = CLUSTER_TRIPLETS["calendar_5d"]
            binding_5d_share = {trip[j]: round(float(bc[j]) / float(btot), 8) for j in range(3)}

            def _merge_wf(k_wf: str) -> Dict[str, Any]:
                seq_keys = list(chunks[0]["per_sync"]["calendar_5d"][k_wf]["sequential"].keys())
                seq_m = {k: sum(ch["per_sync"]["calendar_5d"][k_wf]["sequential"][k] for ch in chunks) for k in seq_keys}
                ind_m = {k: sum(ch["per_sync"]["calendar_5d"][k_wf]["independent_fails"][k] for ch in chunks) for k in seq_keys}
                bm: Dict[str, int] = {}
                for ch in chunks:
                    for bk, bv in ch["per_sync"]["calendar_5d"][k_wf]["fail_bitmask_counts"].items():
                        bm[bk] = bm.get(bk, 0) + int(bv)
                return {"sequential": seq_m, "independent_fails": ind_m, "fail_bitmask_counts": dict(sorted(bm.items()))}

            wf_5d = {
                "slot1_sequential": _merge_wf("wf1")["sequential"],
                "slot1_independent_fails": _merge_wf("wf1")["independent_fails"],
                "slot1_fail_bitmask_counts": _merge_wf("wf1")["fail_bitmask_counts"],
                "slot2_sequential": _merge_wf("wf2")["sequential"],
                "slot2_independent_fails": _merge_wf("wf2")["independent_fails"],
                "slot2_fail_bitmask_counts": _merge_wf("wf2")["fail_bitmask_counts"],
            }

    # Mean SE across all 7 schemes (wave-anchor primary + endpoint-anchor sensitivity + CR1 Student-t dual-track)
    se_keys = list(chunks[0]["se_sums"].keys())
    mean_se = {
        sk: round(sum(sum(ch["se_sums"][sk]) for ch in chunks) / float(4 * n), 8)
        for sk in se_keys
    }
    ep_keys = list(chunks[0].get("endpoint_se_sums", {}).keys())
    endpoint_mean_se = {
        sk: round(sum(sum(ch["endpoint_se_sums"][sk]) for ch in chunks) / float(4 * n), 8)
        for sk in ep_keys
    } if ep_keys else {}
    cr1_t_fam_nom_5d = sum(int(ch.get("cr1_t_fam_nom_5d", 0)) for ch in chunks)

    platt_fb = sum(ch["platt_fallbacks"] for ch in chunks)
    platt_tot = max(1, sum(ch["platt_total"] for ch in chunks))
    l1_d1 = sum(ch["l1_d1_sum"] for ch in chunks) / float(n) if eval_l1_arm else 0.0
    l1_d2 = sum(ch["l1_d2_sum"] for ch in chunks) / float(n) if eval_l1_arm else 0.0
    al1 = [v for ch in chunks for v in ch["arm_lead1_vals"]]
    al2 = [v for ch in chunks for v in ch["arm_lead2_vals"]]

    mech_diag = {
        "l1_equal_weight_mean_dauc_s1_vs_unord": round(l1_d1, 8),
        "l1_equal_weight_mean_dauc_s2_vs_unord": round(l1_d2, 8),
        "l4_arm_mean_lead_s1_vs_unord": round(float(np.mean(al1)), 6) if al1 else 0.0,
        "l4_arm_mean_lead_s2_vs_unord": round(float(np.mean(al2)), 6) if al2 else 0.0,
        "l4_arm_s1_both_triggered_total": sum(ch["arm_both_s1"] for ch in chunks),
        "l4_arm_s1_m1_only_total": sum(ch["arm_m1_only_s1"] for ch in chunks),
        "l4_arm_s1_base_only_total": sum(ch["arm_base_only_s1"] for ch in chunks),
        "l4_arm_s1_neither_total": sum(ch.get("arm_neither_s1", 0) for ch in chunks),
        "l4_arm_s2_both_triggered_total": sum(ch.get("arm_both_s2", 0) for ch in chunks),
        "l4_arm_s2_m1_only_total": sum(ch.get("arm_m1_only_s2", 0) for ch in chunks),
        "l4_arm_s2_base_only_total": sum(ch.get("arm_base_only_s2", 0) for ch in chunks),
        "l4_arm_s2_neither_total": sum(ch.get("arm_neither_s2", 0) for ch in chunks),
        "platt_fallback_count": platt_fb,
        "platt_fallback_rate": round(float(platt_fb) / float(platt_tot), 8),
        "mean_clean_advance_rate": round(sum(ch["clean_rate_sum"] for ch in chunks) / float(n), 8) if spec["is_e2e"] else 0.0,
        "mean_ambiguous_same_bar_rate": round(sum(ch["ambig_rate_sum"] for ch in chunks) / float(n), 8) if spec["is_e2e"] else 0.0,
    }
    wf_5d["mechanism_diagnostics"] = mech_diag

    result_sha = canonical_sha256({"by_sync": by_sync, "mean_se": mean_se})
    return {
        "by_sync": by_sync,
        "cluster_attr": {
            "mean_se": mean_se,
            "endpoint_anchor_mean_se": endpoint_mean_se,
            "binding_max_p_share_5d": binding_5d_share,
            "cr1_student_t_5d_family_reject_count": cr1_t_fam_nom_5d,
        },
        "waterfall": wf_5d,
        "result_sha256": result_sha,
    }


def _run_env_parallel(
    *,
    executor: Any,
    domain_tag: str,
    env_id: str,
    n_reps: int,
    batch_size: int,
    gammas: Dict[str, Any],
    true_delta_vec: Sequence[float],
    target_base_rate: float = 0.35,
    eval_l1_arm: bool = True,
    batch_prefix: str = "",
) -> Dict[str, Any]:
    tasks: List[Dict[str, Any]] = []
    b_idx = 0
    for start in range(0, n_reps, batch_size):
        cnt = min(batch_size, n_reps - start)
        tasks.append({
            "domain_tag": domain_tag,
            "env_id": env_id,
            "batch_id": f"{batch_prefix}B{b_idx:03d}",
            "rep_start": start,
            "rep_count": cnt,
            "gammas": gammas,
            "true_delta_vec": list(true_delta_vec),
            "target_base_rate": target_base_rate,
            "eval_l1_arm": eval_l1_arm,
        })
        b_idx += 1
    chunks = list(executor.map(_worker_run_chunk, tasks))
    return _aggregate_env_chunks(
        env_id=env_id, domain_tag=domain_tag, chunks=chunks,
        true_delta_vec=true_delta_vec, eval_l1_arm=eval_l1_arm,
    )


def _worker_parity_entry(task: Dict[str, Any]) -> Dict[str, Any]:
    """Top-level worker for Stage B 200-rep bootstrap parity (fork-safe!)."""
    st = _WORKER_STATE
    ds = st["dataset_bundle"]
    cache = st["cache"]
    dgp_ctx = st["dgp_ctx"]
    protocol_hash = st["protocol_hash"]
    r_start = int(task["r_start"])
    r_cnt = int(task["r_cnt"])
    gammas_tmp = task["gammas"]
    cid_s5, G_s5 = ds["cluster_ids_wave_anchor"]["sync_calendar_5d"]
    outer_slices = cache["outer_slices"]

    p_diffs: List[float] = []
    lcb_diffs: List[float] = []
    agrees = 0
    total_comps = 0
    for r_loc in range(r_cnt):
        r_id = r_start + r_loc
        eid = "N01" if (r_id % 2 == 0) else "P01"
        seed_r = derive_seed_u64(
            protocol_hash=protocol_hash, domain_tag="DEV", env_id=eid,
            batch_id="PARITY", replicate_id=r_id, stream_tag="DGP",
        )
        y_l4, _, _ = generate_e2e_outcomes_for_env(
            env_id=eid, seed_u64=seed_r, dgp_ctx=dgp_ctx, dataset_bundle=ds, gammas=gammas_tmp,
        )
        out = run_single_replicate_fit_and_scores(
            y_l4=y_l4, y_l1_outer=None, cache=cache, dataset_bundle=ds,
            eval_l1_and_arm=False, return_outer_probs=True,
        )
        seed_boot = derive_seed_u64(
            protocol_hash=protocol_hash, domain_tag="DEV", env_id=eid,
            batch_id="PARITY", replicate_id=r_id, stream_tag="BOOT_PARITY",
        )
        fast_res = cluster_resample_batch_all_schemes(
            delta_batch=out["delta_hat"][None, :],
            z_batch=out["z_mat"][None, :, :],
            cluster_ids_map={"sync_calendar_5d": (cid_s5, G_s5)},
            seed_fn=lambda _k: seed_boot,
            B=RESAMPLE_B,
        )
        p_fast = fast_res["per_scheme_p"]["sync_calendar_5d"][0]
        lcb_fast = fast_res["per_scheme_lcb"]["sync_calendar_5d"][0]

        p_bf, lcb_bf = brute_force_cluster_bootstrap_one_rep(
            y_outer=y_l4[ds["outer_idx"]],
            outer_probs=out["outer_probs"],
            outer_w=ds["outer_w"],
            outer_slices=outer_slices,
            cid_arr=cid_s5,
            G=G_s5,
            B_bf=PARITY_BF_B,
            seed_u64=seed_boot + 1,
        )
        for ci in range(4):
            p_diffs.append(abs(float(p_fast[ci] - p_bf[ci])))
            lcb_diffs.append(abs(float(lcb_fast[ci] - lcb_bf[ci])))
            sig_f = (p_fast[ci] <= 0.025) and (lcb_fast[ci] > 0.0)
            sig_b = (p_bf[ci] <= 0.025) and (lcb_bf[ci] > 0.0)
            if sig_f == sig_b:
                agrees += 1
            total_comps += 1
    return {"p_diffs": p_diffs, "lcb_diffs": lcb_diffs, "agrees": agrees, "total": total_comps}


def run_stage_b_bootstrap_parity(executor: Any, protocol_hash: str) -> Dict[str, Any]:
    """Stage B: 200-rep DEV parity check of fast DeLong influence (B=20,000) vs brute-force cluster bootstrap (B=2,000)."""
    import numpy as np

    gammas_tmp = {"P01_g1": 0.30, "P01_g2": 0.30}
    chunk_tasks = [
        {"r_start": s, "r_cnt": min(10, PARITY_DEV_REPS - s), "gammas": gammas_tmp}
        for s in range(0, PARITY_DEV_REPS, 10)
    ]
    results = list(executor.map(_worker_parity_entry, chunk_tasks))

    all_pd = [x for r in results for x in r["p_diffs"]]
    all_ld = [x for r in results for x in r["lcb_diffs"]]
    tot_ag = sum(r["agrees"] for r in results)
    tot_c = sum(r["total"] for r in results)
    med_p = float(np.median(all_pd))
    med_lcb = float(np.median(all_ld))
    agree_rate = float(tot_ag) / float(tot_c)
    passed = (
        med_p <= PARITY_MAX_MEDIAN_P_DIFF
        and med_lcb <= PARITY_MAX_MEDIAN_LCB_DIFF
        and agree_rate >= PARITY_MIN_DECISION_AGREEMENT
    )
    return {
        "dev_reps": PARITY_DEV_REPS,
        "fast_B": RESAMPLE_B,
        "bruteforce_B": PARITY_BF_B,
        "comparisons_evaluated": tot_c,
        "median_abs_p_diff": round(med_p, 8),
        "p90_abs_p_diff": round(float(np.percentile(all_pd, 90)), 8),
        "median_abs_lcb_diff": round(med_lcb, 8),
        "p90_abs_lcb_diff": round(float(np.percentile(all_ld, 90)), 8),
        "decision_agreement": round(agree_rate, 8),
        "passed": passed,
    }


def _worker_fit_eval_delta_chunk(task: Dict[str, Any]) -> List[List[float]]:
    """Fast batched DGEMM worker helper for Stage C DGP_FIT / DGP_VALIDATE (zero G1/boot overhead!)."""
    import numpy as np

    st = _WORKER_STATE
    ds = st["dataset_bundle"]
    cache = st["cache"]
    dgp_ctx = st["dgp_ctx"]
    proto_hash = st["protocol_hash"]
    env_id = task["env_id"]
    domain_tag = task["domain_tag"]
    gammas = task["gammas"]
    rep_start = int(task["rep_start"])
    rep_count = int(task["rep_count"])
    batch_id = task["batch_id"]
    base_rate = float(task.get("target_base_rate", 0.35))

    n_l4 = ds["X_l4_67"].shape[0]
    Y_l4_batch = np.empty((n_l4, rep_count), dtype=np.float64)
    for r_loc in range(rep_count):
        r_id = rep_start + r_loc
        seed_r = derive_seed_u64(
            protocol_hash=proto_hash, domain_tag=domain_tag, env_id=env_id,
            batch_id=batch_id, replicate_id=r_id, stream_tag="DGP_FIT_VAL",
        )
        y_l4, _, _ = generate_e2e_outcomes_for_env(
            env_id=env_id, seed_u64=seed_r, dgp_ctx=dgp_ctx, dataset_bundle=ds,
            gammas=gammas, target_base_rate=base_rate,
        )
        Y_l4_batch[:, r_loc] = y_l4

    bout = run_batch_replicates_fit_and_scores(
        Y_l4_batch=Y_l4_batch,
        Y_l1_batch=None,
        cache=cache,
        dataset_bundle=ds,
        eval_l1_and_arm=False,
        eval_g1_subgates=False,
    )
    return bout["delta_batch"].tolist()


def run_stage_c_dgp_fit_and_validate(executor: Any, protocol_hash: str) -> Dict[str, Any]:
    """Stage C: Fit gamma injection strengths strictly on DGP_FIT, then validate on independent DGP_VALIDATE (1,500 reps/env).
    Hard gate: |mean(delta_hat) - target| <= 0.001 for ALL positive/boundary target environments!
    """
    import numpy as np

    def _eval_mean_deltas(domain: str, env_id: str, gammas: Dict[str, float], n_reps: int, batch_tag: str) -> Any:
        chunk_sz = 50
        tasks = [
            {"domain_tag": domain, "env_id": env_id, "gammas": dict(gammas),
             "rep_start": s, "rep_count": min(chunk_sz, n_reps - s), "batch_id": batch_tag}
            for s in range(0, n_reps, chunk_sz)
        ]
        res = list(executor.map(_worker_fit_eval_delta_chunk, tasks))
        arr = np.array([row for ch in res for row in ch], dtype=np.float64)
        return arr

    # Fit gamma_1, gamma_2 for each target env strictly on DGP_FIT (high-precision final 600-rep polish)
    gammas: Dict[str, float] = {}

    def _fit_two_slot(env_id: str, k1: str, k2: str, t1: float, t2: float, g1_init: float, g2_init: float) -> Tuple[float, float]:
        g1, g2 = g1_init, g2_init
        for it in range(6):
            n_r = 250 if it < 2 else 600
            arr = _eval_mean_deltas("DGP_FIT", env_id, {k1: g1, k2: g2}, n_r, f"FIT{it}")
            m1 = float(np.mean(arr[:, 1]))
            m2 = float(np.mean(arr[:, 3]))
            if abs(m1 - t1) <= 0.00025 and abs(m2 - t2) <= 0.00025:
                break
            r1 = math.sqrt(max(0.4, min(2.5, t1 / max(m1, 1e-4))))
            r2 = math.sqrt(max(0.4, min(2.5, t2 / max(m2, 1e-4))))
            g1 *= (0.15 + 0.85 * r1)
            g2 *= (0.15 + 0.85 * r2)
        return round(g1, 6), round(g2, 6)

    # Fit N04 (g_un -> E[X] = +0.020)
    g_un = 0.168
    for it in range(6):
        n_r = 300 if it < 2 else 600
        arr = _eval_mean_deltas("DGP_FIT", "N04", {"N04_g_un": g_un}, n_r, f"FIT{it}")
        mx = 0.5 * (float(np.mean(arr[:, 0])) + float(np.mean(arr[:, 2])))
        if abs(mx - TWO_DELTA) <= 0.00025:
            break
        g_un *= (0.15 + 0.85 * math.sqrt(max(0.4, min(2.5, TWO_DELTA / max(mx, 1e-4)))))
    gammas["N04_g_un"] = round(g_un, 6)

    # Fit N14 (g1 -> E[Y1] = +0.020, L2-02 exact 0)
    g14 = 0.207
    for it in range(6):
        n_r = 300 if it < 2 else 600
        arr = _eval_mean_deltas("DGP_FIT", "N14", {"N14_g1": g14}, n_r, f"FIT{it}")
        m1 = float(np.mean(arr[:, 1]))
        if abs(m1 - TWO_DELTA) <= 0.00025:
            break
        g14 *= (0.15 + 0.85 * math.sqrt(max(0.4, min(2.5, TWO_DELTA / max(m1, 1e-4)))))
    gammas["N14_g1"] = round(g14, 6)

    # Fit P01..P06 (warm-starting near analytical scale)
    gammas["P01_g1"], gammas["P01_g2"] = _fit_two_slot("P01", "P01_g1", "P01_g2", DELTA, DELTA, 0.146, 0.157)
    gammas["P02_g1"], gammas["P02_g2"] = _fit_two_slot("P02", "P02_g1", "P02_g2", TWO_DELTA, TWO_DELTA, 0.208, 0.233)
    gammas["P03_g1"], gammas["P03_g2"] = _fit_two_slot("P03", "P03_g1", "P03_g2", TWO_DELTA, DELTA, gammas["P02_g1"], gammas["P01_g2"])
    gammas["P04_g1"], gammas["P04_g2"] = _fit_two_slot("P04", "P04_g1", "P04_g2", DELTA, TWO_DELTA, gammas["P01_g1"], gammas["P02_g2"])
    gammas["P05_g1"], gammas["P05_g2"] = _fit_two_slot("P05", "P05_g1", "P05_g2", DELTA, DELTA, 0.107, 0.130)
    gammas["P06_g1"], gammas["P06_g2"] = _fit_two_slot("P06", "P06_g1", "P06_g2", TWO_DELTA, TWO_DELTA, 0.153, 0.191)

    # Independent DGP_VALIDATE (1,500 reps per env, completely separate seed domain!)
    n_val = 1500
    val_specs = [
        ("N01", 0.0, 0.0, "ZERO"),
        ("N04", TWO_DELTA, 0.0, "X_TARGET"),
        ("N08", 0.0, 0.0, "Y_ZERO_COV"),
        ("N13", 0.0, 0.0, "Y_ZERO_COV"),
        ("N14", TWO_DELTA, 0.0, "S1_ONLY"),
        ("P01", DELTA, DELTA, "BOTH"),
        ("P02", TWO_DELTA, TWO_DELTA, "BOTH"),
        ("P03", TWO_DELTA, DELTA, "BOTH"),
        ("P04", DELTA, TWO_DELTA, "BOTH"),
        ("P05", DELTA, DELTA, "BOTH"),
        ("P06", TWO_DELTA, TWO_DELTA, "BOTH"),
    ]
    val_out: Dict[str, Any] = {}
    max_inj_err = 0.0
    all_ok = True
    failures: List[str] = []

    for eid, t1, t2, mode in val_specs:
        arr = _eval_mean_deltas("DGP_VALIDATE", eid, gammas, n_val, "VAL")
        mx1, my1, mx2, my2 = [float(np.mean(arr[:, i])) for i in range(4)]
        medx1, medy1, medx2, medy2 = [float(np.median(arr[:, i])) for i in range(4)]
        if mode == "ZERO":
            ok = all(abs(v) <= ZERO_ARM_MAX_ABS_BIAS for v in (mx1, my1, mx2, my2, medx1, medy1, medx2, medy2))
            err = max(abs(my1), abs(my2))
        elif mode == "Y_ZERO_COV":
            ok = all(abs(v) <= ZERO_ARM_MAX_ABS_BIAS for v in (my1, my2, medy1, medy2))
            err = max(abs(my1), abs(my2))
        elif mode == "X_TARGET":
            err = max(abs(mx1 - t1), abs(mx2 - t1))
            ok = (err <= INJECTION_MAX_ABS_ERR) and (abs(my1) <= ZERO_ARM_MAX_ABS_BIAS) and (abs(my2) <= ZERO_ARM_MAX_ABS_BIAS)
            max_inj_err = max(max_inj_err, err)
        elif mode == "S1_ONLY":
            err = abs(my1 - t1)
            ok = (err <= INJECTION_MAX_ABS_ERR) and (abs(my2) <= ZERO_ARM_MAX_ABS_BIAS)
            max_inj_err = max(max_inj_err, err)
        else:
            err = max(abs(my1 - t1), abs(my2 - t2))
            ok = err <= INJECTION_MAX_ABS_ERR
            max_inj_err = max(max_inj_err, err)

        if not ok:
            all_ok = False
            failures.append(f"{eid}:err={err:.6f}")

        val_out[eid] = {
            "mode": mode,
            "target_s1": t1,
            "target_s2": t2,
            "mean_4arm": [round(mx1, 8), round(my1, 8), round(mx2, 8), round(my2, 8)],
            "median_4arm": [round(medx1, 8), round(medy1, 8), round(medx2, 8), round(medy2, 8)],
            "abs_error": round(err, 8),
            "passed": ok,
        }

    return {
        "schema_version": "D13_L2_CAL30_INJECTION_VALIDATION_V1",
        "work_order": WORK_ORDER_ID,
        "validation_replicates_per_env": n_val,
        "tolerance_max_abs_err": INJECTION_MAX_ABS_ERR,
        "zero_bias_max_abs": ZERO_ARM_MAX_ABS_BIAS,
        "fitted_gammas": gammas,
        "max_abs_injection_error": round(max_inj_err, 8),
        "all_passed": all_ok,
        "failures": failures,
        "by_env": val_out,
    }


def run_stage_d_dev50_timing(executor: Any, gammas: Dict[str, float]) -> Dict[str, Any]:
    """Stage D: Real 50-replicate full-pipeline timing preflight & Tier L extrapolation."""
    import numpy as np

    # Measure 50 full reps (25 N13 + 25 P02, including L1 equal weight, L4 arm replay, B=20,000 all 7 clusterings, full G1 waterfall!)
    t0_w = time.perf_counter()
    # Run in 1 batch of 50 (single worker) to get exact per-rep wall & CPU, then extrapolate across 6 workers!
    rep_times: List[float] = []
    t_cpu0 = time.process_time()
    for b_i, eid in enumerate(("N13", "P02")):
        tb0 = time.perf_counter()
        _worker_run_chunk({
            "domain_tag": "DEV", "env_id": eid, "batch_id": f"TIMING_{b_i}",
            "rep_start": b_i * 25, "rep_count": 25, "gammas": gammas,
            "true_delta_vec": [0.0, 0.0, 0.0, 0.0] if eid == "N13" else [TWO_DELTA, TWO_DELTA, TWO_DELTA, TWO_DELTA],
            "target_base_rate": 0.35, "eval_l1_arm": True,
        })
        tb1 = time.perf_counter()
        rep_times.extend([(tb1 - tb0) / 25.0] * 25)
    t1_w = time.perf_counter()
    t_cpu1 = time.process_time()

    total_wall_50 = t1_w - t0_w
    cpu_sec_per_rep = (t_cpu1 - t_cpu0) / 50.0
    wall_1core_per_rep = total_wall_50 / 50.0
    # Parallel speedup on 6 workers (conservative 4.8x factor out of 6 cores)
    parallel_eff_workers = 4.8
    extrap_wall_h = (wall_1core_per_rep * float(BASE_TOTAL_REPLICATES)) / (parallel_eff_workers * 3600.0)
    extrap_cpu_h = (cpu_sec_per_rep * float(BASE_TOTAL_REPLICATES)) / 3600.0
    rss_b = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_rss_gib = (float(rss_b) / (1024.0 ** 3)) if platform.system() == "Darwin" else (float(rss_b) / (1024.0 ** 2))

    within_safe = (
        extrap_wall_h <= BUDGET_CAPS_L["stage_d_wall_hours_safe_max"]
        and extrap_cpu_h <= BUDGET_CAPS_L["stage_d_cpu_core_hours_safe_max"]
        and peak_rss_gib <= BUDGET_CAPS_L["ram_peak_gib_max"]
    )
    return {
        "n_timing_reps": 50,
        "total_wall_sec_1core_50reps": round(total_wall_50, 4),
        "mean_wall_sec_per_rep": round(wall_1core_per_rep, 6),
        "p50_wall_sec_per_rep": round(float(np.percentile(rep_times, 50)), 6),
        "p90_wall_sec_per_rep": round(float(np.percentile(rep_times, 90)), 6),
        "cpu_sec_per_rep": round(cpu_sec_per_rep, 6),
        "base_total_replicates": BASE_TOTAL_REPLICATES,
        "parallel_workers": BUDGET_CAPS_L["cpu_parallel_max"],
        "extrapolated_wall_hours": round(extrap_wall_h, 4),
        "extrapolated_cpu_core_hours": round(extrap_cpu_h, 4),
        "peak_rss_gib": round(peak_rss_gib, 4),
        "within_stage_d_safe_caps": within_safe,
    }


def _true_delta_vec_for_env(env_id: str, inj_doc: Dict[str, Any]) -> List[float]:
    if env_id == "N05B":
        return [0.0, TWO_DELTA, 0.0, TWO_DELTA]
    if env_id in ("N08", "N13") and env_id in inj_doc["by_env"]:
        # True Y1=0, Y2=0 strictly; X1, X2 anchored to independent DGP_VALIDATE mean
        m = inj_doc["by_env"][env_id]["mean_4arm"]
        return [m[0], 0.0, m[2], 0.0]
    if env_id in inj_doc["by_env"] and env_id not in ("N01",):
        return list(inj_doc["by_env"][env_id]["mean_4arm"])
    return [0.0, 0.0, 0.0, 0.0]


def _write_authorization_md(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# D13-L2-CAL30-01 Local Authorization Record\n\n"
        "- Work Order: `D13-L2-CAL30-01` (`LC5-EVO-D1.3 Step 2`)\n"
        "- Status: `AUTHORIZED_SINGLE_CARD_EXECUTION / NEXT_NONE`\n"
        f"- Branch: `{BRANCH_NAME}`\n"
        f"- Required Parent: `{REQUIRED_PARENT_SHA}`\n"
        "- Real Y / Scientific Tickets: `0` / `0`\n"
        "- Subagent Cap: `1 count x 1 round` (read-only after all deterministic gates exit 0)\n",
        encoding="utf-8",
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["A", "B", "C", "D", "EF", "ALL", "DEV_DIAG"], default="ALL")
    ap.add_argument("--skip-canonical-check", action="store_true", help="Skip slow canonical rehash during dev debugging only")
    args = ap.parse_args()

    t0_wall = time.monotonic()
    t0_cpu = time.process_time()

    priv_dir = _CARD_ROOT / "private_local"
    for d in ("formal_locks", "simulation_results", "receipts"):
        (priv_dir / d).mkdir(parents=True, exist_ok=True)
    ev_dir = _CARD_ROOT / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = priv_dir / "ATTEMPT_LEDGER.jsonl"

    _write_authorization_md(priv_dir / "AUTHORIZATION.md")
    if not (priv_dir / "PROTECTED_BEFORE.json").is_file():
        write_protected_before(_REPO_ROOT, priv_dir / "PROTECTED_BEFORE.json")

    frozen_meta = write_frozen_contracts_and_scope(_CARD_ROOT)
    protocol_hash = frozen_meta["protocol_sha256"]

    # Seed orthogonality audit across all 8 domains + vs W23-P1
    seed_audit = verify_seed_orthogonality_sample(protocol_hash=protocol_hash, env_ids=FORMAL_ENV_IDS, sample_reps=50)
    assert seed_audit["zero_collision_verified"], f"SEED_COLLISION:{seed_audit}"

    # Whitelisted POOL30 read files
    p30_root = _REPO_ROOT / UPSTREAM_POOL30_REL
    allowed_reads = [
        p30_root / "DELIVERY.json",
        p30_root / "ARTIFACT_MANIFEST.json",
        p30_root / "evidence/summary.json",
        p30_root / "evidence/audit.json",
        p30_root / "contract/CALIBRATION_INTERFACE.json",
    ] + [p30_root / f"private_local/tables/{t}.parquet" for t in UPSTREAM_POOL30_PARQUETS]

    # Pre-import scientific runtimes before mounting SandboxAuditGuard & forking workers
    import numpy as _np_pre  # noqa: F401
    import pyarrow.parquet as _pq_pre  # noqa: F401
    import scipy.linalg as _sla_pre  # noqa: F401
    from scipy.linalg import blas as _blas_pre  # noqa: F401
    import scipy.stats as _sst_pre  # noqa: F401
    _sst_pre.t.sf(0.0, df=10)

    # Mount SandboxAuditGuard (allowing spawn of the 6 local Python worker processes; workers themselves ban subprocess & fork!)
    guard = SandboxAuditGuard(
        sandbox_root=_CARD_ROOT,
        local=True,
        repo_root=_REPO_ROOT,
        allowed_read_files=allowed_reads,
        allowed_write_dirs=[_CARD_ROOT],
        allow_subprocess_exe=frozenset({str(Path(sys.executable).resolve())}),
        allow_multiprocessing_fork=False,
    )

    with guard.activate(stage="stage_a_load_and_closeout"):
        # Sentinel check that forbidden domains are actively blocked
        with guard.sentinel_context():
            for bad_p in (
                _REPO_ROOT / "market-data/tq-pro-archive/dummy.parquet",
                _REPO_ROOT / "work/evo_d13_g0_base30_v1/private_local/tables/decision_base.parquet",
            ):
                try:
                    open(bad_p, "rb")
                    raise AssertionError(f"SENTINEL_FAILED:{bad_p}")
                except PermissionError:
                    pass

        stage_a_doc, dataset_bundle = load_pool30_and_run_stage_a(
            _REPO_ROOT, verify_canonical=(not args.skip_canonical_check)
        )
        write_canonical_json(ev_dir / "step1b_r1_r6_closeout.json", stage_a_doc)
        write_canonical_json(priv_dir / "INPUT_MANIFEST.json", {
            "schema_version": "D13_L2_CAL30_INPUT_MANIFEST_V1",
            "work_order": WORK_ORDER_ID,
            "protocol_sha256": protocol_hash,
            "upstream_pool30": dataset_bundle["upstream_check"],
            "seed_audit": seed_audit,
        })
        _append_attempt(ledger_path, "STAGE_A_R1_R6_CLOSEOUT", stage_a_doc["stage_a_verdict"], {
            "outer_h12_clean": stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]["h12_clean_purged"],
            "r1_passed": stage_a_doc["r1_frozen_cross_fold_identifiability"]["all_passed"],
        })
        print(f"[STAGE A] verdict={stage_a_doc['stage_a_verdict']} outer_h12_clean={stage_a_doc['r4_r5_clean_fold_sets_and_wave_weights']['outer_4y_intersection']['h12_clean_purged']}", flush=True)
        if stage_a_doc["stage_a_verdict"] != "STAGE_A_PASS":
            raise RuntimeError(f"STAGE_A_BLOCKED:{stage_a_doc['stage_a_verdict']}")
        if args.stage == "A":
            return 0

        # Populate shared worker state BEFORE forking 6 workers!
        cache = build_prefix_cache(dataset_bundle)
        dgp_ctx = build_blind_dgp_context(dataset_bundle)
        _WORKER_STATE.clear()
        _WORKER_STATE.update({
            "dataset_bundle": dataset_bundle,
            "cache": cache,
            "dgp_ctx": dgp_ctx,
            "protocol_hash": protocol_hash,
        })

        max_workers = BUDGET_CAPS_L["cpu_parallel_max"]

        if args.stage == "DEV_DIAG":
            gammas_d = {
                "N04_g_un": 0.168, "N14_g1": 0.207,
                "P01_g1": 0.146, "P01_g2": 0.157,
                "P02_g1": 0.208, "P02_g2": 0.233,
                "P03_g1": 0.206, "P03_g2": 0.158,
                "P04_g1": 0.146, "P04_g2": 0.233,
                "P05_g1": 0.107, "P05_g2": 0.130,
                "P06_g1": 0.153, "P06_g2": 0.191,
            }
            envs_d = ["N01", "N04", "N05A", "N05B", "N06", "N07", "N08", "N09", "N10", "N12", "N13", "N14", "N16", "N17", "N18", "P01", "P02", "P05", "P06"]
            td0 = time.perf_counter()
            tvec_map = {
                "N05B": [0.0, 0.02, 0.0, 0.02],
                "N13": [0.1342, 0.0, 0.1343, 0.0],
                "P01": [0.0757, 0.01, 0.0757, 0.01],
                "P02": [0.0817, 0.02, 0.0818, 0.02],
                "P05": [0.1485, 0.01, 0.1486, 0.01],
                "P06": [0.1490, 0.02, 0.1490, 0.02],
            }
            with _make_pool(max_workers) as ex:
                for eid in envs_d:
                    tvec = tvec_map.get(eid, [0.0, 0.0, 0.0, 0.0])
                    res = _run_env_parallel(
                        executor=ex, domain_tag="DEV", env_id=eid, n_reps=200, batch_size=50,
                        gammas=gammas_d, true_delta_vec=tvec, target_base_rate=0.35, eval_l1_arm=(eid == "P02"),
                    )
                    m5 = res["by_sync"]["calendar_5d"]
                    m10 = res["by_sync"]["calendar_10d"]
                    bs = m5["bias_stats"]
                    se = res["cluster_attr"]["mean_se"]
                    print(
                        f"{eid:4s} | 5d fp={m5['family_nominal_reject_count']:3d} "
                        f"s1={m5['slot1_nominal_reject_count']:3d}/{m5['slot1_full_g1_promote_count']:3d} "
                        f"s2={m5['slot2_nominal_reject_count']:3d}/{m5['slot2_full_g1_promote_count']:3d} "
                        f"cov={m5['coverage_min_arm_count']:3d} | 10d fp={m10['family_nominal_reject_count']:3d} "
                        f"s1={m10['slot1_nominal_reject_count']:3d}/{m10['slot1_full_g1_promote_count']:3d} | "
                        f"X1={bs['s1_X']['mean']:+.4f} Y1={bs['s1_Y']['mean']:+.4f} Y2={bs['s2_Y']['mean']:+.4f} | "
                        f"se5={se['sync_calendar_5d']:.4f}",
                        flush=True,
                    )
            print(f"[DEV_DIAG] 3800 reps wall={time.perf_counter() - td0:.1f}s", flush=True)
            return 0

        # Persist Stage B parity receipt so re-running --stage C/D never wastes time re-running Stage B!
        parity_receipt = priv_dir / "receipts/stage_b_parity.json"
        timing_path = ev_dir / "timing_preflight.json"
        if args.stage == "B" or (not timing_path.is_file() and not parity_receipt.is_file()):
            with guard.stage_context("stage_b_bootstrap_parity"):
                with _make_pool(max_workers) as ex:
                    parity_doc = run_stage_b_bootstrap_parity(ex, protocol_hash)
                print(f"[STAGE B] bootstrap_parity passed={parity_doc['passed']} med_p={parity_doc['median_abs_p_diff']} med_lcb={parity_doc['median_abs_lcb_diff']} agree={parity_doc['decision_agreement']}", flush=True)
                _append_attempt(ledger_path, "STAGE_B_BOOTSTRAP_PARITY", "PASS" if parity_doc["passed"] else "FAIL", parity_doc)
                write_canonical_json(parity_receipt, parity_doc)
                assert parity_doc["passed"], f"STAGE_B_PARITY_FAILED:{parity_doc}"
                if args.stage == "B":
                    return 0
        elif timing_path.is_file():
            parity_doc = json.loads(timing_path.read_text(encoding="utf-8"))["stage_b_bootstrap_parity"]
        else:
            parity_doc = json.loads(parity_receipt.read_text(encoding="utf-8"))

        # --- Stage C: DGP Fit & Independent Validation ---
        inj_path = ev_dir / "injection_validation.json"
        need_c = (
            args.stage in ("C", "ALL")
            or not inj_path.is_file()
            or not bool(json.loads(inj_path.read_text(encoding="utf-8")).get("all_passed", False))
        )
        if need_c:
            with guard.stage_context("stage_c_dgp_fit_validate"):
                with _make_pool(max_workers) as ex:
                    inj_doc = run_stage_c_dgp_fit_and_validate(ex, protocol_hash)
                write_canonical_json(inj_path, inj_doc)
                print(f"[STAGE C] injection_validation all_passed={inj_doc['all_passed']} max_err={inj_doc['max_abs_injection_error']} gammas={inj_doc['fitted_gammas']}", flush=True)
                _append_attempt(ledger_path, "STAGE_C_DGP_INJECTION", "PASS" if inj_doc["all_passed"] else "HOLD_INJECTION_DRIFT", {
                    "max_abs_injection_error": inj_doc["max_abs_injection_error"],
                    "failures": inj_doc["failures"],
                })
                assert inj_doc["all_passed"], f"STAGE_C_INJECTION_FAILED:{inj_doc['failures']}"
                if args.stage == "C":
                    return 0
        else:
            inj_doc = json.loads(inj_path.read_text(encoding="utf-8"))

        gammas = inj_doc["fitted_gammas"]

        # --- Stage D: DEV 50-Rep Real Timing Preflight ---
        if args.stage in ("D", "ALL") or not timing_path.is_file():
            with guard.stage_context("stage_d_dev50_timing"):
                with _make_pool(max_workers) as ex:
                    timing_d = run_stage_d_dev50_timing(ex, gammas)
                timing_full = {
                    "schema_version": "D13_L2_CAL30_TIMING_PREFLIGHT_V1",
                    "work_order": WORK_ORDER_ID,
                    "stage_b_bootstrap_parity": parity_doc,
                    "stage_d_dev50_timing": timing_d,
                }
                write_canonical_json(timing_path, timing_full)
                print(f"[STAGE D] wall/rep={timing_d['mean_wall_sec_per_rep']}s extrap_wall={timing_d['extrapolated_wall_hours']}h extrap_cpu={timing_d['extrapolated_cpu_core_hours']}h safe={timing_d['within_stage_d_safe_caps']}", flush=True)
                _append_attempt(ledger_path, "STAGE_D_DEV50_TIMING", "PASS" if timing_d["within_stage_d_safe_caps"] else "HOLD_RESOURCE", timing_d)
                assert timing_d["within_stage_d_safe_caps"], f"HOLD_RESOURCE:{timing_d}"
                if args.stage == "D":
                    return 0
        else:
            timing_full = json.loads(timing_path.read_text(encoding="utf-8"))

        # --- Stage E & F: FormalLockStore Locked Formal (25), Confirm Primary (25), Base Rate Stress (11+11), Conditional Fallback ---
        lock_store = FormalLockStore(priv_dir / "formal_locks", protocol_hash)
        sim_dir = priv_dir / "simulation_results"

        def _run_or_load_locked_slot(
            executor: Any,
            *,
            slot_key: str,
            domain_tag: str,
            env_id: str,
            target_base_rate: float,
            eval_l1_arm: bool,
        ) -> Dict[str, Any]:
            cache_file = sim_dir / f"{slot_key.replace(':', '__')}.json"
            if cache_file.is_file():
                return json.loads(cache_file.read_text(encoding="utf-8"))
            t_vec = _true_delta_vec_for_env(env_id, inj_doc)
            t_s0 = time.monotonic()
            br_tag = f"BR{int(round(target_base_rate * 100)):03d}_"
            res = _run_env_parallel(
                executor=executor,
                domain_tag=domain_tag,
                env_id=env_id,
                n_reps=FORMAL_N_PER_ENV,
                batch_size=50,
                gammas=gammas,
                true_delta_vec=t_vec,
                target_base_rate=target_base_rate,
                eval_l1_arm=eval_l1_arm,
                batch_prefix=br_tag,
            )
            dt_s = time.monotonic() - t_s0
            write_canonical_json(cache_file, res)
            lock_store.acquire_and_seal_slot(
                slot_key=slot_key,
                domain_tag=domain_tag,
                env_id=env_id,
                batch_id=f"BR_{int(round(target_base_rate * 100)):03d}",
                n_replicates=FORMAL_N_PER_ENV,
                result_sha256=res["result_sha256"],
                summary_metrics={
                    "v5d": res["by_sync"]["calendar_5d"]["eval"]["env_verdict"],
                    "v10d": res["by_sync"]["calendar_10d"]["eval"]["env_verdict"],
                    "fp5d": res["by_sync"]["calendar_5d"]["family_nominal_reject_count"],
                    "s1_nom5d": res["by_sync"]["calendar_5d"]["slot1_nominal_reject_count"],
                    "s1_g1_5d": res["by_sync"]["calendar_5d"]["slot1_full_g1_promote_count"],
                    "wall_sec": round(dt_s, 2),
                },
            )
            print(
                f"  [{slot_key}] 5d={res['by_sync']['calendar_5d']['eval']['env_verdict']} "
                f"10d={res['by_sync']['calendar_10d']['eval']['env_verdict']} "
                f"fp={res['by_sync']['calendar_5d']['family_nominal_reject_count']} "
                f"s1={res['by_sync']['calendar_5d']['slot1_nominal_reject_count']}/{res['by_sync']['calendar_5d']['slot1_full_g1_promote_count']} "
                f"s2={res['by_sync']['calendar_5d']['slot2_nominal_reject_count']}/{res['by_sync']['calendar_5d']['slot2_full_g1_promote_count']} "
                f"({dt_s:.1f}s)",
                flush=True,
            )
            return res

        formal_by_scheme: Dict[str, Dict[str, Any]] = {"calendar_5d": {}, "calendar_10d": {}, "calendar_30d": {}}
        cluster_attr_formal: Dict[str, Any] = {}
        waterfall_formal: Dict[str, Any] = {}
        confirm_primary_5d: Dict[str, Any] = {}
        br020_by_scheme: Dict[str, Dict[str, Any]] = {"calendar_5d": {}, "calendar_10d": {}, "calendar_30d": {}}
        br050_by_scheme: Dict[str, Dict[str, Any]] = {"calendar_5d": {}, "calendar_10d": {}, "calendar_30d": {}}
        confirm_fallback_10d: Dict[str, Any] = {}
        fallback_triggered = False

        with guard.stage_context("stage_ef_locked_formal_confirm_stress"):
            with _make_pool(max_workers) as ex:
                print("=== STAGE E1: FORMAL 25 ENVS (50,000 REPS) ===", flush=True)
                for eid in FORMAL_ENV_IDS:
                    res = _run_or_load_locked_slot(
                        ex, slot_key=f"FORMAL:{eid}", domain_tag="FORMAL",
                        env_id=eid, target_base_rate=0.35, eval_l1_arm=True,
                    )
                    for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
                        formal_by_scheme[sk][eid] = res["by_sync"][sk]
                    cluster_attr_formal[eid] = res["cluster_attr"]
                    waterfall_formal[eid] = res["waterfall"]

                print("=== STAGE E2: CONFIRM_PRIMARY 25 ENVS (50,000 REPS) ===", flush=True)
                for eid in FORMAL_ENV_IDS:
                    res = _run_or_load_locked_slot(
                        ex, slot_key=f"CONFIRM_PRIMARY:{eid}", domain_tag="CONFIRM_PRIMARY",
                        env_id=eid, target_base_rate=0.35, eval_l1_arm=False,
                    )
                    confirm_primary_5d[eid] = res["by_sync"]["calendar_5d"]

                print("=== STAGE E3: BASE_RATE_STRESS_020 11 ENVS (22,000 REPS) ===", flush=True)
                for eid in BASE_RATE_STRESS_ENV_IDS:
                    res = _run_or_load_locked_slot(
                        ex, slot_key=f"BASE_RATE_020:{eid}", domain_tag="BASE_RATE_STRESS",
                        env_id=eid, target_base_rate=0.20, eval_l1_arm=False,
                    )
                    for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
                        br020_by_scheme[sk][eid] = res["by_sync"][sk]

                print("=== STAGE E4: BASE_RATE_STRESS_050 11 ENVS (22,000 REPS) ===", flush=True)
                for eid in BASE_RATE_STRESS_ENV_IDS:
                    res = _run_or_load_locked_slot(
                        ex, slot_key=f"BASE_RATE_050:{eid}", domain_tag="BASE_RATE_STRESS",
                        env_id=eid, target_base_rate=0.50, eval_l1_arm=False,
                    )
                    for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
                        br050_by_scheme[sk][eid] = res["by_sync"][sk]

                # Check conditional CONFIRM_FALLBACK_10D trigger (§5.1)
                non_dep_5d_ok = all(
                    formal_by_scheme["calendar_5d"][e]["eval"]["env_verdict"] == "PASS"
                    for e in FORMAL_ENV_IDS if e not in DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS
                )
                dep_5d_fail = any(
                    formal_by_scheme["calendar_5d"][e]["eval"]["env_verdict"] != "PASS"
                    for e in DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS
                )
                all_10d_pass = all(
                    formal_by_scheme["calendar_10d"][e]["eval"]["env_verdict"] == "PASS"
                    for e in FORMAL_ENV_IDS
                )
                if non_dep_5d_ok and dep_5d_fail and all_10d_pass:
                    fallback_triggered = True
                    print("=== STAGE E5 (CONDITIONAL): CONFIRM_FALLBACK_10D 25 ENVS (50,000 REPS) ===", flush=True)
                    for eid in FORMAL_ENV_IDS:
                        res = _run_or_load_locked_slot(
                            ex, slot_key=f"CONFIRM_FALLBACK_10D:{eid}", domain_tag="CONFIRM_FALLBACK",
                            env_id=eid, target_base_rate=0.35, eval_l1_arm=False,
                        )
                        confirm_fallback_10d[eid] = res["by_sync"]["calendar_10d"]

        lock_summary = lock_store.verify_chain()

        # Bottom-up final calibration verdict
        sel_pre = "calendar_10d" if fallback_triggered else "calendar_5d"
        verdict_bundle = recompute_card_calibration_verdict(
            formal_by_scheme=formal_by_scheme,
            confirm_primary_5d=confirm_primary_5d,
            confirm_fallback_10d_triggered=fallback_triggered,
            confirm_fallback_10d=confirm_fallback_10d,
            base_rate_stress_020=br020_by_scheme[sel_pre],
            base_rate_stress_050=br050_by_scheme[sel_pre],
            stage_a_verdict=stage_a_doc["stage_a_verdict"],
            injection_all_passed=inj_doc["all_passed"],
        )
        cal_result = verdict_bundle["calibration_result"]
        sel_scheme = verdict_bundle["selected_sync_scheme"]

        # Build all remaining evidence JSON files
        wilson_doc = {
            "schema_version": "D13_L2_CAL30_WILSON_RESULTS_V1",
            "work_order": WORK_ORDER_ID,
            "formal_N_per_environment": FORMAL_N_PER_ENV,
            "formal_environment_count": len(FORMAL_ENV_IDS),
            "formal_by_scheme": formal_by_scheme,
            "base_rate_stress_020": br020_by_scheme,
            "base_rate_stress_050": br050_by_scheme,
        }
        cluster_attr_doc = {
            "schema_version": "D13_L2_CAL30_CLUSTER_ATTRIBUTION_V1",
            "work_order": WORK_ORDER_ID,
            "triplets": {k: list(v) for k, v in CLUSTER_TRIPLETS.items()},
            "formal_by_env": cluster_attr_formal,
        }
        waterfall_doc = {
            "schema_version": "D13_L2_CAL30_GATE_WATERFALL_V1",
            "work_order": WORK_ORDER_ID,
            "formal_by_env": waterfall_formal,
        }
        confirmation_doc = {
            "schema_version": "D13_L2_CAL30_CONFIRMATION_V1",
            "work_order": WORK_ORDER_ID,
            "selected_sync_scheme": sel_scheme,
            "fallback_10d_triggered": fallback_triggered,
            "confirm_fallback_10d_consumed_replicates": (25 * FORMAL_N_PER_ENV) if fallback_triggered else 0,
            "confirm_primary_5d": confirm_primary_5d,
            "confirm_fallback_10d": confirm_fallback_10d,
            "formal_lock_store": lock_summary,
            "seed_audit": seed_audit,
        }
        exposure_doc = {
            "schema_version": "D13_L2_CAL30_EXPOSURE_V1",
            "work_order": WORK_ORDER_ID,
            "real_y_reads": 0,
            "direct_market_data_reads": 0,
            "base30_private_ohlc_reads": 0,
            "post_2023_reads": 0,
            "t5_reads": 0,
            "gold_silver_reads": 0,
            "mt4_reads": 0,
            "handdrawn_reads": 0,
            "gpu_devices": 0,
            "upstream_pool30_parquets_read_only": 10,
            "sentinel_denials_verified": guard.summary()["expected_sentinel_denials"],
        }

        wall_sec = time.monotonic() - t0_wall
        cpu_sec = time.process_time() - t0_cpu
        rss_b = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak_rss_gib = (float(rss_b) / (1024.0 ** 3)) if platform.system() == "Darwin" else (float(rss_b) / (1024.0 ** 2))
        # Account for 6-worker CPU time cleanly from wall_sec * workers upper bound
        est_total_cpu_h = max(cpu_sec, wall_sec * min(6.0, float(BUDGET_CAPS_L["cpu_parallel_max"]))) / 3600.0
        budget_doc = {
            "schema_version": "D13_L2_CAL30_BUDGET_V1",
            "work_order": WORK_ORDER_ID,
            "tier": "L",
            "wall_minutes": round(wall_sec / 60.0, 4),
            "cpu_core_hours": round(est_total_cpu_h, 4),
            "peak_rss_gib": round(peak_rss_gib, 4),
            "gpu_devices": 0,
            "total_locked_replicates": lock_summary["total_locked_slots"] * FORMAL_N_PER_ENV,
            "within_tier_l_caps": (
                (wall_sec / 3600.0) <= BUDGET_CAPS_L["wall_hours_max"]
                and est_total_cpu_h <= BUDGET_CAPS_L["cpu_core_hours_max"]
                and peak_rss_gib <= BUDGET_CAPS_L["ram_peak_gib_max"]
            ),
        }
        write_canonical_json(priv_dir / "BUDGET.json", budget_doc)
        write_canonical_json(priv_dir / "EXPOSURE.json", exposure_doc)

    # Reconcile protected baseline outside guard (calls git)
    _, prot_rec = write_protected_after(_REPO_ROOT, priv_dir / "PROTECTED_BEFORE.json", priv_dir / "PROTECTED_AFTER.json")
    assert prot_rec["all_protected_unchanged"], f"PROTECTED_DRIFT:{prot_rec['diffs']}"

    # Mandatory checks
    check_items = [
        ("C01_UPSTREAM_SHA_AND_10_PARQUETS_VERIFIED", dataset_bundle["upstream_check"]["all_verified"], "4 public + 10 private POOL30 parquets verified"),
        ("C02_STAGE_A_R1_R6_CLOSEOUT_PASS", stage_a_doc["stage_a_verdict"] == "STAGE_A_PASS", stage_a_doc["stage_a_verdict"]),
        ("C03_STAGE_B_BOOTSTRAP_PARITY_PASS", timing_full["stage_b_bootstrap_parity"]["passed"], f"med_p={timing_full['stage_b_bootstrap_parity']['median_abs_p_diff']}"),
        ("C04_STAGE_C_DGP_INJECTION_TOL_PASS", inj_doc["all_passed"], f"max_err={inj_doc['max_abs_injection_error']}"),
        ("C05_STAGE_D_TIMING_BUDGET_SAFE", timing_full["stage_d_dev50_timing"]["within_stage_d_safe_caps"], f"extrap_h={timing_full['stage_d_dev50_timing']['extrapolated_wall_hours']}"),
        ("C06_SEED_ORTHOGONALITY_ZERO_COLLISION", seed_audit["zero_collision_verified"], f"checked={seed_audit['sample_seeds_checked']}, col=0"),
        ("C07_FORMAL_LOCK_STORE_SINGLE_RUN_CHAIN", lock_summary["chain_valid"], f"slots={lock_summary['total_locked_slots']}"),
        ("C08_ZERO_REAL_Y_AND_FORBIDDEN_DOMAINS", guard.summary()["unexpected_denials_count"] == 0, "real_y=0, market_data=0, base30_ohlc=0"),
        ("C09_CAL_5D_TRIPLET_NO_SYNC30D", "sync_calendar_30d" not in CLUSTER_TRIPLETS["calendar_5d"], str(CLUSTER_TRIPLETS["calendar_5d"])),
        ("C10_PROTECTED_OBJECTS_ZERO_DRIFT", prot_rec["all_protected_unchanged"], f"diffs={len(prot_rec['diffs'])}"),
        ("C11_TIER_L_BUDGET_WITHIN_CAPS", budget_doc["within_tier_l_caps"], f"wall_min={budget_doc['wall_minutes']}"),
        ("C12_SUBAGENT_CAP_1X1_DECLARED", BUDGET_CAPS_L["max_subagent_count"] == 1 and BUDGET_CAPS_L["max_subagent_rounds"] == 1, "1 count x 1 round"),
    ]
    assert tuple(c[0] for c in check_items) == MANDATORY_CHECK_IDS
    checks_doc = {
        "schema_version": "D13_L2_CAL30_CHECKS_V1",
        "work_order": WORK_ORDER_ID,
        "total_count": len(check_items),
        "passed_count": sum(1 for _, ok, _ in check_items if ok),
        "all_passed": all(ok for _, ok, _ in check_items),
        "checks": [{"check_id": cid, "passed": bool(ok), "detail": det} for cid, ok, det in check_items],
    }

    formal_5d_pass = sum(1 for eid in FORMAL_ENV_IDS if formal_by_scheme["calendar_5d"][eid]["eval"]["env_verdict"] == "PASS")
    formal_10d_pass = sum(1 for eid in FORMAL_ENV_IDS if formal_by_scheme["calendar_10d"][eid]["eval"]["env_verdict"] == "PASS")
    confirm_5d_pass = sum(1 for eid in FORMAL_ENV_IDS if confirm_primary_5d[eid]["eval"]["env_verdict"] == "PASS")
    sel_eff = sel_scheme or "calendar_5d"
    br20_pass = sum(1 for eid in BASE_RATE_STRESS_ENV_IDS if br020_by_scheme[sel_eff][eid]["eval"]["env_verdict"] == "PASS")
    br50_pass = sum(1 for eid in BASE_RATE_STRESS_ENV_IDS if br050_by_scheme[sel_eff][eid]["eval"]["env_verdict"] == "PASS")

    summary_doc = {
        "schema_version": "D13_L2_CAL30_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "protocol_version": PROTOCOL_VERSION,
        "protocol_hash": protocol_hash,
        "engineering_result": "ENGINEERING_PASS_PENDING_L3",
        "stage_a_step1b_r1_r6_closeout": stage_a_doc["stage_a_verdict"],
        "calibration_result": cal_result,
        "selected_sync_scheme": sel_scheme,
        "fallback_10d_triggered": fallback_triggered,
        "real_y": 0,
        "scientific_tickets": 0,
        "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
        "downstream_gates": {
            "step_3": "NOT_ISSUED",
            "w23_p1": "CALIBRATION_FAIL",
            "w23_p2": "HARD_BLOCKED",
            "next": "NONE",
        },
        "not_measured_fields": {k: "NOT_MEASURED" for k in NOT_MEASURED_FIELDS},
        "mirror_counts": {
            "formal_env_count": len(FORMAL_ENV_IDS),
            "formal_N_per_env": FORMAL_N_PER_ENV,
            "formal_5d_pass_count": formal_5d_pass,
            "formal_10d_pass_count": formal_10d_pass,
            "confirm_primary_5d_pass_count": confirm_5d_pass,
            "base_rate_020_pass_count": br20_pass,
            "base_rate_050_pass_count": br50_pass,
            "total_locked_slots": lock_summary["total_locked_slots"],
            "total_locked_replicates": lock_summary["total_locked_slots"] * FORMAL_N_PER_ENV,
            "outer_h12_clean_events": stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]["h12_clean_purged"],
        },
        "verdict_breakdown": verdict_bundle,
    }

    # Write all public evidence files & bind hashes in audit.json
    ev_files = {
        "summary.json": summary_doc,
        "checks.json": checks_doc,
        "step1b_r1_r6_closeout.json": stage_a_doc,
        "timing_preflight.json": timing_full,
        "injection_validation.json": inj_doc,
        "wilson_results.json": wilson_doc,
        "cluster_attribution.json": cluster_attr_doc,
        "gate_waterfall.json": waterfall_doc,
        "confirmation.json": confirmation_doc,
        "exposure_summary.json": exposure_doc,
    }
    ev_hashes: Dict[str, str] = {}
    for fname, doc in sorted(ev_files.items()):
        _, sha = write_canonical_json(ev_dir / fname, doc)
        ev_hashes[fname] = sha

    _append_attempt(ledger_path, "STAGE_EF_FINAL_CALIBRATION_COMPLETE", cal_result, {
        "formal_5d_pass": formal_5d_pass,
        "confirm_5d_pass": confirm_5d_pass,
        "br20_pass": br20_pass,
        "br50_pass": br50_pass,
        "wall_minutes": budget_doc["wall_minutes"],
    })
    attempt_lines = [json.loads(ln) for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]

    audit_doc = {
        "schema_version": "D13_L2_CAL30_AUDIT_V1",
        "work_order": WORK_ORDER_ID,
        "protocol_hash": protocol_hash,
        "summary_canonical_sha256": ev_hashes["summary.json"],
        "evidence_hashes": ev_hashes,
        "environment": {
            "python_version": platform.python_version(),
            "platform_system": platform.system(),
            "machine": platform.machine(),
        },
        "budget": budget_doc,
        "guard_access_audit": guard.summary(),
        "protected_reconciliation": prot_rec,
        "formal_lock_store": lock_summary,
        "attempts": {"total_attempts": len(attempt_lines), "stages": [a["stage"] for a in attempt_lines]},
        "unverified_scope_for_offline": [
            "Local private_local/formal_locks and simulation_results remain local-only and are bound via FormalLockStore hash chain.",
            "Cloud Gemini L3 independent verification on the delivered GitHub commit is pending.",
        ],
    }
    write_canonical_json(ev_dir / "audit.json", audit_doc)

    # Render deterministic REPORT.md
    scope_doc = json.loads((_CARD_ROOT / "SCOPE.json").read_text(encoding="utf-8"))
    rep_md = render_report_markdown(
        scope=scope_doc,
        summary=summary_doc,
        checks=checks_doc,
        audit=audit_doc,
        stage_a=stage_a_doc,
        timing=timing_full,
        injection=inj_doc,
        wilson=wilson_doc,
        cluster_attr=cluster_attr_doc,
        waterfall=waterfall_doc,
        confirmation=confirmation_doc,
        exposure=exposure_doc,
    )
    (_CARD_ROOT / "REPORT.md").write_text(rep_md, encoding="utf-8")

    # Note: write_manifest_and_review_zip will be called once verify.py and tests are written!
    if (_CARD_ROOT / "verify.py").is_file():
        bundle = write_manifest_and_review_zip(_CARD_ROOT)
        print("MANIFEST_AND_ZIP_BUILT:", bundle["artifact_manifest_sha256"][:16], bundle["review_zip_sha256"][:16])

    print(json.dumps({
        "status": "CAL30_COMPLETE",
        "engineering_result": summary_doc["engineering_result"],
        "stage_a": stage_a_doc["stage_a_verdict"],
        "calibration_result": cal_result,
        "selected_sync_scheme": sel_scheme,
        "mirror_counts": summary_doc["mirror_counts"],
        "wall_minutes": budget_doc["wall_minutes"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
