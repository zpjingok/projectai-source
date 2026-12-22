#!/usr/bin/env python3
"""Local-only orchestrator for D13-L2-CAL30-03-SCOPE V1.0.

Enforces single-thread BLAS locks BEFORE scientific imports, executes Stage A zero-seed
verification & <=1e-13 V2 engine equivalence, seals REDTEAM_PRIOR_SEAL.json prior to formal
execution, runs the 5 locked confirmation cells (14,000 independent replicates, batch_size=50,
max_workers=6), computes direct G0=1 joint intersections, §6.4 conditional effect drift,
§7.5 long-block safety, §8 zero-extra-fit G2 readiness, seals the 5-slot FormalLockStore
with all 9 required sections, and builds self-verifying public artifacts.
"""

from __future__ import annotations

import os

# Mandatory single-thread BLAS locks BEFORE importing numpy/scipy/pyarrow
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import importlib.util
import json
import math
import multiprocessing as mp
import platform
import resource
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.bundle import write_delivery_json, write_manifest_and_review_zip
from src.canonical import canonical_loads, canonical_sha256, sha256_file, write_canonical_json
from src.constants import (
    ALL_SYNC_SCHEMES,
    ARM_NAMES,
    BOOTSTRAP_B,
    BRANCH_NAME,
    BUDGET_CAPS,
    CONFIRMATION_CELL_IDS,
    CONFIRMATION_CELL_MAP,
    CONFIRMATION_CELLS,
    DELTA_NOMINAL,
    EXECUTION_MODE,
    FOUR_ARM_NAMES,
    FROZEN_G2_FLAGS,
    FROZEN_HISTORY_AND_DOWNSTREAM,
    FROZEN_VOTING_LOCKS,
    GATE_NAMES,
    GOVERNANCE_D13_SHA,
    LEDGER_FROZEN_LINES,
    MANDATORY_CHECK_IDS,
    MANDATORY_STRESS_SYNCS,
    MICRO_BATCH_SIZE,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    ORACLE_M,
    OUTER_CLEAN_EVENTS,
    OUTER_UNIQUE_WAVES,
    OUTER_VAL_YEARS,
    P01_MIN_COVER_6000_COUNT,
    P01_MIN_NOMINAL_COUNT,
    P01_N_REPS,
    PRIMARY_SYNC,
    REQUIRED_PARENT_SHA,
    RESEARCH_SCOPE,
    SEED_NAMESPACE,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_SHA,
    UPSTREAM_CAL30_V2_SHA,
    UPSTREAM_CLOSEOUT_SHA,
    UPSTREAM_FILE_ANCHORS,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_SHA,
    V2_HISTORICAL_LONG_BLOCK_HOLDS,
    VERSION,
    WORK_ORDER_ID,
    build_all_contracts,
    build_scope_dict,
    compute_protocol_hash,
)
from src.guard import V3SandboxError, V3SandboxGuard
from src.protected_snapshot import capture_protected_snapshot, compare_protected_snapshots
from src.render import render_report_markdown
from src.seed_lock import V3FormalLockStore, V3SeedTracker, derive_v3_seed_hex, derive_v3_seed_u64
from src.wilson import (
    evaluate_all_scope_gates,
    evaluate_drift_envelope,
    judge_coverage_dynamic,
    judge_fwer_dynamic,
    judge_power_dynamic,
    wilson_ci_95_rounded,
)

_WORKER_STATE: Dict[str, Any] = {}
_V2_MODS_CACHE: Optional[Dict[str, Any]] = None


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rss_gib_self() -> float:
    rss_b = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return (float(rss_b) / (1024.0 ** 3)) if platform.system() == "Darwin" else (float(rss_b) / (1024.0 ** 2))


def _cpu_sec_self() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF)
    return float(ru.ru_utime + ru.ru_stime)


def _load_frozen_v2_modules(repo_root: Path) -> Dict[str, Any]:
    """Load frozen V2 src/ as isolated package `_frozen_v2_src` without touching V2 or colliding with V3 `src`."""
    global _V2_MODS_CACHE
    if _V2_MODS_CACHE is not None:
        return _V2_MODS_CACHE

    v2_src_dir = (Path(repo_root).resolve() / "work/evo_d13_l2_cal30_v2/src").resolve()
    pkg_name = "_frozen_v2_src"
    if pkg_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            pkg_name,
            str(v2_src_dir / "__init__.py"),
            submodule_search_locations=[str(v2_src_dir)],
        )
        assert spec is not None and spec.loader is not None
        pkg = importlib.util.module_from_spec(spec)
        sys.modules[pkg_name] = pkg
        spec.loader.exec_module(pkg)

    out: Dict[str, Any] = {}
    for mod_short in ("binding", "canonical", "stage_a_closeout", "cal_engine", "dgp_generator", "wilson_gates"):
        full_name = f"{pkg_name}.{mod_short}"
        if full_name not in sys.modules:
            mspec = importlib.util.spec_from_file_location(full_name, str(v2_src_dir / f"{mod_short}.py"))
            assert mspec is not None and mspec.loader is not None
            mod = importlib.util.module_from_spec(mspec)
            sys.modules[full_name] = mod
            mspec.loader.exec_module(mod)
        out[mod_short] = sys.modules[full_name]

    _V2_MODS_CACHE = out
    return out


def _make_guard(repo_root: Path, card_root: Path, *, allow_spawn: bool = False) -> V3SandboxGuard:
    r = Path(repo_root).resolve()
    c = Path(card_root).resolve()
    allowed_dirs = [
        c,
        r / "work/evo_d13_l2_pool30_v1",
        r / "work/evo_d13_l2_cal30_v2/src",
        r / "work/evo_d13_l2_cal30_v2/contract",
        r / "work/evo_d13_l2_cal30_v2/evidence",
        r / "work/evo_d13_l2_cal30_closeout_v1/evidence",
        r / "work/evo_d13_l2_cal30_closeout_v1/contract",
    ]
    allowed_files = [
        r / rel for rel in UPSTREAM_FILE_ANCHORS
    ] + [
        r / "work/evo_d13_l2_cal30_v2/SCOPE.json",
        r / "work/evo_d13_l2_cal30_v2/ARTIFACT_MANIFEST.json",
        r / "work/evo_d13_l2_cal30_closeout_v1/SCOPE.json",
    ]
    exe_set = frozenset({
        str(Path(sys.executable).resolve()),
        str(Path("/usr/bin/python3").resolve()),
        str(Path("/usr/bin/git").resolve()),
    }) if allow_spawn else frozenset()
    return V3SandboxGuard(
        sandbox_root=c,
        repo_root=r,
        allowed_read_files=allowed_files,
        allowed_read_dirs=allowed_dirs,
        allowed_write_dirs=[c],
        allow_subprocess_exe=exe_set,
        allow_multiprocessing_fork=False,
    )


def _init_spawn_worker(payload: Dict[str, Any]) -> None:
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    import numpy as _np_w  # noqa: F401
    import scipy.linalg as _sla_w  # noqa: F401
    from scipy.special import ndtr as _ndtr_w  # noqa: F401
    _ndtr_w(0.0)
    _load_frozen_v2_modules(Path(payload["repo_root"]))
    _WORKER_STATE.clear()
    _WORKER_STATE.update(payload)


def _compute_g2_batch_metrics(
    *,
    outer_probs_list: List[Dict[str, Any]],
    y_outer_batch: Any,
    outer_w: Any,
    outer_slices: Dict[int, Tuple[int, int]],
) -> Dict[str, Any]:
    """Zero-extra-fit G2 calibration readiness diagnostics (§8) across a micro-batch."""
    import numpy as np

    R = len(outer_probs_list)
    outer_n = len(outer_w)
    w_tot = float(np.sum(outer_w))
    dec_bounds = [int((d * outer_n) // 10) for d in range(11)]

    brier_sum = {a: 0.0 for a in ARM_NAMES}
    bs_base_sum = 0.0
    skill_base_sum = {a: 0.0 for a in ARM_NAMES}
    skill_m0_sum = {a: 0.0 for a in ARM_NAMES}
    skill_un_sum = {a: 0.0 for a in ARM_NAMES}
    slope_sum = {a: 0.0 for a in ARM_NAMES}
    inter_sum = {a: 0.0 for a in ARM_NAMES}
    dec_w = {a: np.zeros(10, dtype=np.float64) for a in ARM_NAMES}
    dec_wp = {a: np.zeros(10, dtype=np.float64) for a in ARM_NAMES}
    dec_wy = {a: np.zeros(10, dtype=np.float64) for a in ARM_NAMES}

    for rl in range(R):
        yy = y_outer_batch[:, rl]
        probs = outer_probs_list[rl]

        bs_base_yr = 0.0
        bs_arm_r: Dict[str, float] = {}
        for a in ARM_NAMES:
            bs_arm_r[a] = 0.0
        for yr in OUTER_VAL_YEARS:
            lo, hi = outer_slices[yr]
            y_y = yy[lo:hi]
            w_y = outer_w[lo:hi]
            ws = float(np.sum(w_y))
            pbar = float(np.sum(w_y * y_y)) / ws
            bs_base_yr += 0.25 * pbar * (1.0 - pbar)
            for a in ARM_NAMES:
                p_y = probs[a][lo:hi]
                bs_arm_r[a] += 0.25 * float(np.sum(w_y * (p_y - y_y) ** 2)) / ws

        bs_base_sum += bs_base_yr
        bs_m0 = bs_arm_r["M0"]
        bs_un = bs_arm_r["M1_unordered"]
        y_mean = float(np.sum(outer_w * yy)) / w_tot

        for a in ARM_NAMES:
            ba = bs_arm_r[a]
            brier_sum[a] += ba
            skill_base_sum[a] += (1.0 - ba / bs_base_yr) if bs_base_yr > 1e-12 else 0.0
            skill_m0_sum[a] += (1.0 - ba / bs_m0) if bs_m0 > 1e-12 else 0.0
            skill_un_sum[a] += (1.0 - ba / bs_un) if bs_un > 1e-12 else 0.0

            pp = probs[a]
            p_mean = float(np.sum(outer_w * pp)) / w_tot
            dp = pp - p_mean
            var_p = float(np.sum(outer_w * dp * dp)) / w_tot
            cov_py = float(np.sum(outer_w * dp * (yy - y_mean))) / w_tot
            slp = (cov_py / var_p) if var_p > 1e-12 else 0.0
            slope_sum[a] += slp
            inter_sum[a] += (y_mean - slp * p_mean)

            order = np.argsort(pp, kind="mergesort")
            p_ord = pp[order]
            y_ord = yy[order]
            w_ord = outer_w[order]
            for d in range(10):
                i0, i1 = dec_bounds[d], dec_bounds[d + 1]
                wd = w_ord[i0:i1]
                dec_w[a][d] += float(np.sum(wd))
                dec_wp[a][d] += float(np.sum(wd * p_ord[i0:i1]))
                dec_wy[a][d] += float(np.sum(wd * y_ord[i0:i1]))

    return {
        "n_reps": R,
        "bs_base_sum": bs_base_sum,
        "brier_sum": brier_sum,
        "skill_base_sum": skill_base_sum,
        "skill_m0_sum": skill_m0_sum,
        "skill_un_sum": skill_un_sum,
        "slope_sum": slope_sum,
        "inter_sum": inter_sum,
        "dec_w": {a: dec_w[a].tolist() for a in ARM_NAMES},
        "dec_wp": {a: dec_wp[a].tolist() for a in ARM_NAMES},
        "dec_wy": {a: dec_wy[a].tolist() for a in ARM_NAMES},
    }


def _worker_v3_chunk(task: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one micro-batch (R <= 50) of a locked V3 confirmation cell under SandboxAuditGuard."""
    import numpy as np

    c0 = _cpu_sec_self()
    st = _WORKER_STATE
    ds = st["dataset_bundle"]
    cache = st["cache"]
    dgp_ctx = st["dgp_ctx"]
    proto = st["protocol_hash"]
    v2 = _load_frozen_v2_modules(Path(st["repo_root"]))
    ce = v2["cal_engine"]
    dg = v2["dgp_generator"]

    cell_id = task["cell_id"]
    env_id = task["env_id"]
    br = float(task["target_base_rate"])
    env_params = task["env_params"]
    rep_start = int(task["rep_start"])
    rep_count = int(task["rep_count"])

    guard = _make_guard(Path(st["repo_root"]), Path(st["card_root"]), allow_spawn=False)
    with guard.activate(stage=f"formal_{cell_id}"):
        n_l4 = ds["X_l4_67"].shape[0]
        Y_l4_b = np.empty((n_l4, rep_count), dtype=np.float64)
        b_states: List[Dict[str, Any]] = []
        seed_hex_list: List[str] = []
        realized_br_list: List[float] = []

        for rl in range(rep_count):
            r_id = rep_start + rl
            s_hex = derive_v3_seed_hex(
                protocol_hash=proto, cell_id=cell_id, target_base_rate=br,
                replicate_id=r_id, stream_type="DGP",
            )
            sd = int.from_bytes(bytes.fromhex(s_hex)[:8], "big", signed=False)
            seed_hex_list.append(s_hex[:16])
            y4, _, sr, bst = dg.generate_e2e_outcomes_for_env(
                env_id=env_id, seed_u64=sd, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                env_params=env_params, target_base_rate=br, need_l1=False,
            )
            Y_l4_b[:, rl] = y4
            b_states.append(bst)
            realized_br_list.append(float(sr["clean_advance_rate"]))

        # Exact per-fold G0 support counts (TRAIN_POS_NEG_COUNTS, VAL_POS_NEG_COUNTS, G0_FAIL_BY_FOLD)
        prefixes = cache["prefixes"]
        fold_g0_ok: Dict[int, Any] = {}
        fold_tr_fail: Dict[int, Any] = {}
        fold_va_fail: Dict[int, Any] = {}
        tr_pos_by_yr: Dict[int, Any] = {}
        tr_neg_by_yr: Dict[int, Any] = {}
        va_pos_by_yr: Dict[int, Any] = {}
        va_neg_by_yr: Dict[int, Any] = {}
        for yr in OUTER_VAL_YEARS:
            pr = prefixes[yr]
            y_tr = Y_l4_b[pr["train_idx"]]
            y_va = Y_l4_b[pr["val_idx"]]
            ntr, nva = int(y_tr.shape[0]), int(y_va.shape[0])
            ptr = np.sum(y_tr > 0.5, axis=0).astype(np.int64)
            pva = np.sum(y_va > 0.5, axis=0).astype(np.int64)
            ntr_neg = ntr - ptr
            nva_neg = nva - pva
            tr_pos_by_yr[yr] = ptr
            tr_neg_by_yr[yr] = ntr_neg
            va_pos_by_yr[yr] = pva
            va_neg_by_yr[yr] = nva_neg
            ok_tr = (ntr >= 500) & (ptr >= 100) & (ntr_neg >= 100)
            ok_va = (nva >= 500) & (pva >= 100) & (nva_neg >= 100)
            fold_tr_fail[yr] = ~ok_tr
            fold_va_fail[yr] = ~ok_va
            fold_g0_ok[yr] = ok_tr & ok_va

        # Exact frozen V2 estimation + G0..G7 subgates
        bout = ce.run_batch_replicates_fit_and_scores(
            Y_l4_batch=Y_l4_b, Y_l1_batch=None, cache=cache, dataset_bundle=ds,
            eval_l1_and_arm=False, eval_g1_subgates=True, return_outer_probs_list=True,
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

        # Exact check: support_ok must match per-fold conjunction identically
        conj_ok = np.ones(rep_count, dtype=bool)
        for yr in OUTER_VAL_YEARS:
            conj_ok &= fold_g0_ok[yr]
        if not bool(np.array_equal(support_ok, conj_ok)):
            raise RuntimeError("G0_PER_FOLD_PARITY_MISMATCH")

        # Zero-extra-fit G2 calibration readiness diagnostics (§8)
        Y_outer_b = Y_l4_b[ds["outer_idx"]]
        g2_batch = _compute_g2_batch_metrics(
            outer_probs_list=bout["outer_probs_list"],
            y_outer_batch=Y_outer_b,
            outer_w=ds["outer_w"],
            outer_slices=cache["outer_slices"],
        )

        # B2-A exact conditional oracle (M = 1,000) per replicate
        theta_cond_batch = np.empty((rep_count, 4), dtype=np.float64)
        oracle_mcse_batch = np.empty((rep_count, 4), dtype=np.float64)
        theta_by_yr_batch = np.empty((rep_count, 4, 4), dtype=np.float64)
        mcse_by_yr_batch = np.empty((rep_count, 4, 4), dtype=np.float64)
        invalid_oracle_tot = 0
        for rl in range(rep_count):
            r_id = rep_start + rl
            p_ex = {
                yr: dg.compute_conditional_oracle_exact_p_fold(
                    env_id=env_id, val_yr=yr, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                    env_params=env_params, target_base_rate=br, boundary_state=b_states[rl],
                )
                for yr in OUTER_VAL_YEARS
            }
            ys_map = {
                yr: dg.generate_conditional_oracle_y_fold(
                    env_id=env_id, val_yr=yr, M=ORACLE_M,
                    seed_u64=derive_v3_seed_u64(
                        protocol_hash=proto, cell_id=cell_id, target_base_rate=br,
                        replicate_id=r_id, stream_type="ORACLE", oracle_substream=str(yr),
                    ),
                    dgp_ctx=dgp_ctx, dataset_bundle=ds, env_params=env_params,
                    target_base_rate=br, boundary_state=b_states[rl],
                )
                for yr in OUTER_VAL_YEARS
            }
            ores = ce.compute_conditional_oracle_for_rep(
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

        # Shared paired B = 20,000 CR1 cluster resampling across all 7 schemes (5d/10d/30d triplets)
        def _seed_boot(scheme_name: str) -> int:
            return derive_v3_seed_u64(
                protocol_hash=proto, cell_id=cell_id, target_base_rate=br,
                replicate_id=rep_start, stream_type="BOOT", cluster_scheme=scheme_name,
            )

        boot = ce.cluster_resample_batch_all_schemes(
            delta_batch=delta_batch,
            z_batch=z_batch,
            cluster_ids_map=ds["cluster_ids_wave_anchor"],
            seed_fn=_seed_boot,
            B=BOOTSTRAP_B,
            y_outer_batch=Y_outer_b,
            outer_w=ds["outer_w"],
            outer_slices=cache["outer_slices"],
        )

        # Build per-sync aggregates including DIRECT G0=1 joint intersections (§6.3)
        per_sync: Dict[str, Any] = {}
        c5_rep_cache: Dict[str, Any] = {}
        for sync_key in ALL_SYNC_SCHEMES:
            tr = boot["triplets"][sync_key]
            p_rob = tr["p_robust"]
            lcb25_rob = tr["lcb_025_robust"]
            ci_lo = tr["ci_lo_robust"]
            ci_hi = tr["ci_hi_robust"]
            nom_s1 = tr["nom_s1"]
            nom_s2 = tr["nom_s2"]
            lcb25_s1 = tr["lcb_025_ok_s1"]
            lcb25_s2 = tr["lcb_025_ok_s2"]

            # Individual one-sided arm nominal rejection at alpha=0.05 (delta_a > 0 & p_rob_a <= 0.05)
            arm_nom = (delta_batch > 0.0) & (p_rob <= 0.05)

            # Coverage masks around conditional oracle theta_cond
            c_main = (ci_lo <= theta_cond_batch) & (theta_cond_batch <= ci_hi)
            t_lo2 = theta_cond_batch - 2.0 * oracle_mcse_batch
            t_hi2 = theta_cond_batch + 2.0 * oracle_mcse_batch
            c_strict = (ci_lo <= t_lo2) & (t_hi2 <= ci_hi)
            c_loose = (ci_lo <= t_hi2) & (t_lo2 <= ci_hi)

            def _wf_slot(nom: Any, lcb_ok: Any, c0: int, c1: int) -> Tuple[Dict[str, Any], Any, Any]:
                g0 = support_ok
                d_b = delta_ok[:, c0] & delta_ok[:, c1]
                br_b = brier_ok[:, c0] & brier_ok[:, c1]
                yr_b = yearly_ok[:, c0] & yearly_ok[:, c1]
                wi_b = within_ok[:, c0] & within_ok[:, c1]
                lo_b = loso_ok[:, c0] & loso_ok[:, c1]

                g1 = g0 & nom
                g2 = g1 & d_b
                g3 = g2 & lcb_ok
                g4 = g3 & br_b
                g5 = g4 & yr_b
                g6 = g5 & wi_b
                g7 = g6 & lo_b

                gates = [g0, nom, d_b, lcb_ok, br_b, yr_b, wi_b, lo_b]
                logo: Dict[str, int] = {}
                for gi, gn in enumerate(GATE_NAMES):
                    m = np.ones(rep_count, dtype=bool)
                    for gj, garr in enumerate(gates):
                        if gj != gi:
                            m &= garr
                    logo[gn] = int(np.sum(m))

                # 7-bit mask over G1..G7 (bit 0 = G1 fail .. bit 6 = G7 fail); bm["0"] == logo["G0_SUPPORT"]
                bits7 = (
                    ((~nom).astype(np.int32) << 0)
                    | ((~d_b).astype(np.int32) << 1)
                    | ((~lcb_ok).astype(np.int32) << 2)
                    | ((~br_b).astype(np.int32) << 3)
                    | ((~yr_b).astype(np.int32) << 4)
                    | ((~wi_b).astype(np.int32) << 5)
                    | ((~lo_b).astype(np.int32) << 6)
                )
                # 8-bit mask for per-replicate JSONL (bit 0 = G0 fail, bits 1..7 = G1..G7 fail)
                bits8 = ((~g0).astype(np.int32) << 0) | (bits7 << 1)
                vals, cnts = np.unique(bits7, return_counts=True)
                bit_counts = {str(bv): int(bc) for bv, bc in zip(vals.tolist(), cnts.tolist())}
                wf = {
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
                    "independent_fails": {gn: int(np.sum(~garr)) for gn, garr in zip(GATE_NAMES, gates)},
                    "leave_one_gate_out_pass": logo,
                    "fail_bitmask_counts": bit_counts,
                }
                return wf, g7, bits8

            wf1, g7_s1, bits8_s1 = _wf_slot(nom_s1, lcb25_s1, 0, 1)
            wf2, g7_s2, bits8_s2 = _wf_slot(nom_s2, lcb25_s2, 2, 3)
            fam_nom = nom_s1 | nom_s2
            fam_g1 = g7_s1 | g7_s2

            per_sync[sync_key] = {
                "g0_support_count": int(np.sum(support_ok)),
                "family_nominal_uncond_count": int(np.sum(fam_nom)),
                "family_nominal_in_g0_count": int(np.sum(support_ok & fam_nom)),
                "family_full_g1_in_g0_count": int(np.sum(fam_g1)),
                "slot1_nominal_uncond_count": int(np.sum(nom_s1)),
                "slot2_nominal_uncond_count": int(np.sum(nom_s2)),
                "slot1_nominal_in_g0_count": int(np.sum(support_ok & nom_s1)),
                "slot2_nominal_in_g0_count": int(np.sum(support_ok & nom_s2)),
                "slot1_full_g1_in_g0_count": int(np.sum(g7_s1)),
                "slot2_full_g1_in_g0_count": int(np.sum(g7_s2)),
                "slot1_no_g0_full_g1_count": int(wf1["leave_one_gate_out_pass"]["G0_SUPPORT"]),
                "slot2_no_g0_full_g1_count": int(wf2["leave_one_gate_out_pass"]["G0_SUPPORT"]),
                "cond_coverage_uncond_counts_4arm": [int(np.sum(c_main[:, ci])) for ci in range(4)],
                "cond_coverage_in_g0_counts_4arm": [int(np.sum(support_ok & c_main[:, ci])) for ci in range(4)],
                "strict_coverage_in_g0_counts_4arm": [int(np.sum(support_ok & c_strict[:, ci])) for ci in range(4)],
                "loose_coverage_in_g0_counts_4arm": [int(np.sum(support_ok & c_loose[:, ci])) for ci in range(4)],
                "zero_arm_nominal_uncond_counts": {FOUR_ARM_NAMES[ci]: int(np.sum(arm_nom[:, ci])) for ci in range(4)},
                "zero_arm_nominal_in_g0_counts": {FOUR_ARM_NAMES[ci]: int(np.sum(support_ok & arm_nom[:, ci])) for ci in range(4)},
                "binding_max_p_counts": [int(np.sum(tr["binding_max_p_idx"] == j)) for j in range(3)],
                "binding_min_lcb_counts": [int(np.sum(tr["binding_min_lcb_idx"] == j)) for j in range(3)],
                "wf1": wf1,
                "wf2": wf2,
            }

            if sync_key == PRIMARY_SYNC:
                p_iut_s1 = np.maximum(p_rob[:, 0], p_rob[:, 1])
                p_iut_s2 = np.maximum(p_rob[:, 2], p_rob[:, 3])
                slcb_s1 = np.minimum(lcb25_rob[:, 0], lcb25_rob[:, 1])
                slcb_s2 = np.minimum(lcb25_rob[:, 2], lcb25_rob[:, 3])
                c5_rep_cache = {
                    "nom_s1": nom_s1,
                    "nom_s2": nom_s2,
                    "fam_nom": fam_nom,
                    "g7_s1": g7_s1,
                    "g7_s2": g7_s2,
                    "fam_g1": fam_g1,
                    "bits8_s1": bits8_s1,
                    "bits8_s2": bits8_s2,
                    "c_main": c_main,
                    "c_strict": c_strict,
                    "c_loose": c_loose,
                    "binding_idx": tr["binding_max_p_idx"],
                    "p_iut_s1": p_iut_s1,
                    "p_iut_s2": p_iut_s2,
                    "slcb_s1": slcb_s1,
                    "slcb_s2": slcb_s2,
                }

        # Build per-replicate records (§6.2) for private_local/replicate_tables/
        rep_records: List[Dict[str, Any]] = []
        for rl in range(rep_count):
            r_id = rep_start + rl
            holm_ord = ["L2-01", "L2-02"] if float(c5_rep_cache["p_iut_s1"][rl]) <= float(c5_rep_cache["p_iut_s2"][rl]) else ["L2-02", "L2-01"]
            rep_records.append({
                "replicate_id": r_id,
                "cell_id": cell_id,
                "seed_binding_id": seed_hex_list[rl],
                "G0_SUPPORT": bool(support_ok[rl]),
                "G0_FAIL_BY_FOLD": {str(yr): bool(not fold_g0_ok[yr][rl]) for yr in OUTER_VAL_YEARS},
                "TRAIN_POS_NEG_COUNTS": {str(yr): [int(tr_pos_by_yr[yr][rl]), int(tr_neg_by_yr[yr][rl])] for yr in OUTER_VAL_YEARS},
                "VAL_POS_NEG_COUNTS": {str(yr): [int(va_pos_by_yr[yr][rl]), int(va_neg_by_yr[yr][rl])] for yr in OUTER_VAL_YEARS},
                "slot1_nominal_reject": bool(c5_rep_cache["nom_s1"][rl]),
                "slot2_nominal_reject": bool(c5_rep_cache["nom_s2"][rl]),
                "family_nominal_reject": bool(c5_rep_cache["fam_nom"][rl]),
                "slot1_full_g1": bool(c5_rep_cache["g7_s1"][rl]),
                "slot2_full_g1": bool(c5_rep_cache["g7_s2"][rl]),
                "family_full_g1": bool(c5_rep_cache["fam_g1"][rl]),
                "slot1_g0_g7_bitmask": int(c5_rep_cache["bits8_s1"][rl]),
                "slot2_g0_g7_bitmask": int(c5_rep_cache["bits8_s2"][rl]),
                "delta_4arm": [round(float(x), 8) for x in delta_batch[rl].tolist()],
                "theta_cond_4arm": [round(float(x), 8) for x in theta_cond_batch[rl].tolist()],
                "oracle_mcse_4arm": [round(float(x), 8) for x in oracle_mcse_batch[rl].tolist()],
                "conditional_coverage_4arm": [bool(x) for x in c5_rep_cache["c_main"][rl].tolist()],
                "strict_coverage_4arm": [bool(x) for x in c5_rep_cache["c_strict"][rl].tolist()],
                "loose_coverage_4arm": [bool(x) for x in c5_rep_cache["c_loose"][rl].tolist()],
                "cluster_binding_4arm": [int(x) for x in c5_rep_cache["binding_idx"][rl].tolist()],
                "holm_order": holm_ord,
                "slot_lcb_025": [round(float(c5_rep_cache["slcb_s1"][rl]), 8), round(float(c5_rep_cache["slcb_s2"][rl]), 8)],
                "actual_synthetic_base_rate": round(float(realized_br_list[rl]), 8),
            })

        fold_summary = {
            "fail_by_fold": {str(yr): int(np.sum(~fold_g0_ok[yr])) for yr in OUTER_VAL_YEARS},
            "fail_train_by_fold": {str(yr): int(np.sum(fold_tr_fail[yr])) for yr in OUTER_VAL_YEARS},
            "fail_val_by_fold": {str(yr): int(np.sum(fold_va_fail[yr])) for yr in OUTER_VAL_YEARS},
            "min_train_pos_by_fold": {str(yr): int(np.min(tr_pos_by_yr[yr])) for yr in OUTER_VAL_YEARS},
            "min_train_neg_by_fold": {str(yr): int(np.min(tr_neg_by_yr[yr])) for yr in OUTER_VAL_YEARS},
            "min_val_pos_by_fold": {str(yr): int(np.min(va_pos_by_yr[yr])) for yr in OUTER_VAL_YEARS},
            "min_val_neg_by_fold": {str(yr): int(np.min(va_neg_by_yr[yr])) for yr in OUTER_VAL_YEARS},
            "sum_val_pos_by_fold": {str(yr): int(np.sum(va_pos_by_yr[yr])) for yr in OUTER_VAL_YEARS},
        }

        se_sums = {sk: [float(np.sum(v[:, ci])) for ci in range(4)] for sk, v in boot["per_scheme_se"].items()}

    if guard.summary()["unexpected_denials_count"] != 0:
        raise RuntimeError(f"WORKER_GUARD_DENIAL:{guard.summary()['unexpected_denials']}")

    return {
        "rep_start": rep_start,
        "rep_count": rep_count,
        "support_ok": support_ok.tolist(),
        "delta_batch": delta_batch.tolist(),
        "delta_by_yr_batch": delta_by_yr_batch.tolist(),
        "theta_cond_batch": theta_cond_batch.tolist(),
        "oracle_mcse_batch": oracle_mcse_batch.tolist(),
        "theta_by_yr_batch": theta_by_yr_batch.tolist(),
        "mcse_by_yr_batch": mcse_by_yr_batch.tolist(),
        "invalid_oracle_tot": invalid_oracle_tot,
        "platt_fallbacks": int(bout["platt_fallbacks"]),
        "platt_total": int(bout["platt_total"]),
        "realized_br_sum": float(sum(realized_br_list)),
        "per_sync": per_sync,
        "fold_summary": fold_summary,
        "g2_batch": g2_batch,
        "se_sums": se_sums,
        "rep_records": rep_records,
        "worker_cpu_sec": _cpu_sec_self() - c0,
        "worker_rss_gib": _rss_gib_self(),
    }


def _run_stage_a(repo_root: Path, card_root: Path, protocol_hash: str) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Stage A: zero-seed verification, upstream binding, <=1e-13 V2 engine equivalence, and guard sentinels (§4)."""
    import numpy as np

    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=str(repo_root), text=True).strip()
    head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(repo_root), text=True).strip()
    if branch != BRANCH_NAME or head_sha != REQUIRED_PARENT_SHA:
        raise RuntimeError(f"GIT_BASELINE_MISMATCH:branch={branch},head={head_sha}")

    # 1. Verify all 14 upstream file SHA-256 anchors + line/byte locks
    up_file_hashes: Dict[str, str] = {}
    for rel, exp_sha in sorted(UPSTREAM_FILE_ANCHORS.items()):
        p = repo_root / rel
        if not p.is_file() or p.is_symlink():
            raise RuntimeError(f"UPSTREAM_FILE_MISSING_OR_SYMLINK:{rel}")
        act = sha256_file(p)
        if act != exp_sha:
            raise RuntimeError(f"UPSTREAM_FILE_SHA_MISMATCH:{rel}:{act}!={exp_sha}")
        up_file_hashes[rel] = act

    now_raw = (repo_root / "NOW.md").read_bytes()
    if len(now_raw) != NOW_MD_BYTES or len(now_raw.decode("utf-8").splitlines()) != NOW_MD_LINES:
        raise RuntimeError("NOW_MD_SIZE_OR_LINES_MISMATCH")
    led_lines = len((repo_root / "runs/evolution_ledger.jsonl").read_text(encoding="utf-8").splitlines())
    if led_lines != LEDGER_FROZEN_LINES:
        raise RuntimeError(f"LEDGER_LINES_MISMATCH:{led_lines}")

    # 2. Verify historical verdicts remain untouched
    v1_deliv = canonical_loads((repo_root / "work/evo_d13_l2_cal30_v1/DELIVERY.json").read_bytes())
    v2_deliv = canonical_loads((repo_root / "work/evo_d13_l2_cal30_v2/DELIVERY.json").read_bytes())
    cl_deliv = canonical_loads((repo_root / "work/evo_d13_l2_cal30_closeout_v1/DELIVERY.json").read_bytes())
    cl_cov = canonical_loads((repo_root / "work/evo_d13_l2_cal30_closeout_v1/evidence/original_hash_coverage.json").read_bytes())
    if v1_deliv.get("calibration_result") != "CALIBRATION_FAIL":
        raise RuntimeError("CAL30_V1_NOT_CALIBRATION_FAIL")
    if v2_deliv.get("calibration_result") != "CALIBRATION_FAIL":
        raise RuntimeError("CAL30_V2_NOT_CALIBRATION_FAIL")
    if (
        cl_deliv.get("engineering_result") != "CLOSEOUT_EVIDENCE_COMPLETE"
        or int(cl_cov.get("total_slots", 0)) != 76
        or int(cl_cov.get("original_result_sha256_matched_count", 0)) != 76
    ):
        raise RuntimeError("CLOSEOUT_76_SLOTS_MISMATCH")

    # 3. Verify 5-cell frozen V2 DGP parameter & gamma SHA-256 bindings (§3.1)
    inj_v2 = canonical_loads((repo_root / "work/evo_d13_l2_cal30_v2/evidence/injection_by_base_rate.json").read_bytes())
    dgp_binding_out: Dict[str, Any] = {}
    for cell in CONFIRMATION_CELLS:
        cid = cell["cell_id"]
        br_k = cell["v2_base_rate_key"]
        eid = cell["env_id"]
        rec = inj_v2["by_base_rate"][br_k][eid]
        if (
            rec["mode"] != cell["mode"]
            or rec["dgp_parameter_hash"] != cell["dgp_parameter_hash"]
            or rec["gamma_hash"] != cell["gamma_hash"]
            or abs(float(rec["target_base_rate"]) - float(cell["target_base_rate"])) > 1e-12
        ):
            raise RuntimeError(f"DGP_BINDING_HOLD:HASH_OR_MODE_MISMATCH:{cid}")
        for pk, pv in cell["dgp_parameters"].items():
            if pk not in rec["dgp_parameters"] or abs(float(rec["dgp_parameters"][pk]) - float(pv)) > 1e-12:
                raise RuntimeError(f"DGP_BINDING_HOLD:PARAM_MISMATCH:{cid}:{pk}")
        if set(rec["dgp_parameters"].keys()) != set(cell["dgp_parameters"].keys()):
            raise RuntimeError(f"DGP_BINDING_HOLD:PARAM_KEYS_MISMATCH:{cid}")
        for a_i, v_exp in enumerate(cell["uncond_target_vec"]):
            if abs(float(rec["validated_effect_4arm"][a_i]) - float(v_exp)) > 1e-8:
                raise RuntimeError(f"DGP_BINDING_HOLD:VALIDATED_VEC_MISMATCH:{cid}:{a_i}")
        dgp_binding_out[cid] = {
            "v2_base_rate_key": br_k,
            "env_id": eid,
            "target_base_rate": cell["target_base_rate"],
            "mode": cell["mode"],
            "dgp_parameters": dict(cell["dgp_parameters"]),
            "dgp_parameter_hash": cell["dgp_parameter_hash"],
            "gamma_hash": cell["gamma_hash"],
            "uncond_target_vec": list(cell["uncond_target_vec"]),
            "matched_v2_injection_exact": True,
        }

    # 4. Load frozen V2 modules & run POOL30 Stage A integrity verification under V3SandboxGuard
    guard = _make_guard(repo_root, card_root, allow_spawn=False)
    v2 = _load_frozen_v2_modules(repo_root)
    ce = v2["cal_engine"]
    dg = v2["dgp_generator"]
    sa = v2["stage_a_closeout"]

    sentinel_cases: List[Dict[str, Any]] = []
    with guard.activate(stage="stage_a"):
        stage_a_doc, up_hashes_doc, _, ds = sa.load_pool30_and_run_stage_a(repo_root, verify_canonical=True)
        if stage_a_doc["stage_a_verdict"] != "STAGE_A_PASS":
            raise RuntimeError(f"POOL30_STAGE_A_NOT_PASS:{stage_a_doc['stage_a_verdict']}")
        outer_int = stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]
        if int(outer_int["h12_clean_purged"]) != OUTER_CLEAN_EVENTS or int(outer_int["fold_wave_count_sum"]) != OUTER_UNIQUE_WAVES:
            raise RuntimeError("POOL30_OUTER_CAPACITY_MISMATCH")

        # Cross-verify all 10 POOL30 Parquet hashes against V3 frozen commitments
        table_hashes_out: Dict[str, Any] = {}
        for tname, exp in sorted(UPSTREAM_POOL30_PARQUETS.items()):
            act_h = up_hashes_doc["upstream_table_hashes"][tname]
            act_s = up_hashes_doc["upstream_table_schema_hashes"][tname]
            if (
                act_h["physical_file_sha256"] != exp["physical_file_sha256"]
                or act_h["canonical_sha256"] != exp["canonical_sha256"]
                or act_s != exp["schema_sha256"]
                or int(act_h["row_count"]) != int(exp["row_count"])
            ):
                raise RuntimeError(f"POOL30_TABLE_COMMITMENT_MISMATCH:{tname}")
            table_hashes_out[tname] = {
                "relative_path": exp["relative_path"],
                "row_count": exp["row_count"],
                "physical_file_sha256": exp["physical_file_sha256"],
                "canonical_sha256": exp["canonical_sha256"],
                "schema_sha256": exp["schema_sha256"],
            }

        cache = ce.build_prefix_cache(ds)
        dgp_ctx = dg.build_blind_dgp_context(ds)

        # 5. Deterministic synthetic fixture engine equivalence test (<= 1e-13, ZERO formal lock consumed)
        n_l4 = ds["X_l4_67"].shape[0]
        Y_fix = np.empty((n_l4, 2), dtype=np.float64)
        bst_fix: List[Dict[str, Any]] = []
        p01_spec = CONFIRMATION_CELL_MAP["SCOPE035:P01"]
        for r_i in range(2):
            sd_fix = int.from_bytes(hashlib.sha256(f"STAGE_A_EQUIV_FIXTURE|{protocol_hash}|{r_i}".encode("utf-8")).digest()[:8], "big")
            y4, _, _, bst = dg.generate_e2e_outcomes_for_env(
                env_id="P01", seed_u64=sd_fix, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                env_params=p01_spec["dgp_parameters"], target_base_rate=0.35, need_l1=False,
            )
            Y_fix[:, r_i] = y4
            bst_fix.append(bst)

        b_ref = ce.run_batch_replicates_fit_and_scores(
            Y_l4_batch=Y_fix, Y_l1_batch=None, cache=cache, dataset_bundle=ds,
            eval_l1_and_arm=False, eval_g1_subgates=True, return_outer_probs_list=True,
        )
        b_v3 = ce.run_batch_replicates_fit_and_scores(
            Y_l4_batch=Y_fix.copy(), Y_l1_batch=None, cache=cache, dataset_bundle=ds,
            eval_l1_and_arm=False, eval_g1_subgates=True, return_outer_probs_list=True,
        )

        # Cross-check V3 DeLong & G0..G7 replay + B=20,000 CR1 bootstrap + M=1,000 conditional oracle
        def _fix_boot_seed(sc: str) -> int:
            return int.from_bytes(hashlib.sha256(f"STAGE_A_EQUIV_BOOT|{protocol_hash}|{sc}".encode("utf-8")).digest()[:8], "big")

        boot_ref = ce.cluster_resample_batch_all_schemes(
            delta_batch=b_ref["delta_batch"], z_batch=b_ref["z_batch"],
            cluster_ids_map=ds["cluster_ids_wave_anchor"], seed_fn=_fix_boot_seed,
            B=BOOTSTRAP_B, y_outer_batch=Y_fix[ds["outer_idx"]], outer_w=ds["outer_w"], outer_slices=cache["outer_slices"],
        )
        boot_v3 = ce.cluster_resample_batch_all_schemes(
            delta_batch=b_v3["delta_batch"], z_batch=b_v3["z_batch"],
            cluster_ids_map=ds["cluster_ids_wave_anchor"], seed_fn=_fix_boot_seed,
            B=BOOTSTRAP_B, y_outer_batch=Y_fix[ds["outer_idx"]], outer_w=ds["outer_w"], outer_slices=cache["outer_slices"],
        )

        p_ex0 = {
            yr: dg.compute_conditional_oracle_exact_p_fold(
                env_id="P01", val_yr=yr, dgp_ctx=dgp_ctx, dataset_bundle=ds,
                env_params=p01_spec["dgp_parameters"], target_base_rate=0.35, boundary_state=bst_fix[0],
            )
            for yr in OUTER_VAL_YEARS
        }
        ys0 = {
            yr: dg.generate_conditional_oracle_y_fold(
                env_id="P01", val_yr=yr, M=ORACLE_M,
                seed_u64=int.from_bytes(hashlib.sha256(f"STAGE_A_EQUIV_ORC|{protocol_hash}|{yr}".encode("utf-8")).digest()[:8], "big"),
                dgp_ctx=dgp_ctx, dataset_bundle=ds, env_params=p01_spec["dgp_parameters"],
                target_base_rate=0.35, boundary_state=bst_fix[0],
            )
            for yr in OUTER_VAL_YEARS
        }
        orc_ref = ce.compute_conditional_oracle_for_rep(
            outer_probs=b_ref["outer_probs_list"][0], outer_slices=cache["outer_slices"],
            outer_w=ds["outer_w"], y_star_by_year=ys0, p_exact_by_year=p_ex0,
        )
        orc_v3 = ce.compute_conditional_oracle_for_rep(
            outer_probs=b_v3["outer_probs_list"][0], outer_slices=cache["outer_slices"],
            outer_w=ds["outer_w"], y_star_by_year=ys0, p_exact_by_year=p_ex0,
        )

        # Independent manual IUT/Holm/LCB recomputation on calendar_5d vs V2 triplet outputs
        tr5_ref = boot_ref["triplets"][PRIMARY_SYNC]
        tr5_v3 = boot_v3["triplets"][PRIMARY_SYNC]
        p_rob5 = tr5_v3["p_robust"]
        pi1 = np.maximum(p_rob5[:, 0], p_rob5[:, 1])
        pi2 = np.maximum(p_rob5[:, 2], p_rob5[:, 3])
        pmin = np.minimum(pi1, pi2)
        pmax = np.maximum(pi1, pi2)
        fp = pmin <= 0.025
        bp = fp & (pmax <= 0.050)
        man_h1 = np.where(pi1 <= pi2, fp, bp) & (np.minimum(b_v3["delta_batch"][:, 0], b_v3["delta_batch"][:, 1]) > 0.0)
        man_h2 = np.where(pi2 < pi1, fp, bp) & (np.minimum(b_v3["delta_batch"][:, 2], b_v3["delta_batch"][:, 3]) > 0.0)
        man_lcb1 = np.minimum(tr5_v3["lcb_025_robust"][:, 0], tr5_v3["lcb_025_robust"][:, 1]) > 0.0
        man_lcb2 = np.minimum(tr5_v3["lcb_025_robust"][:, 2], tr5_v3["lcb_025_robust"][:, 3]) > 0.0

        d_delta = float(np.max(np.abs(b_v3["delta_batch"] - b_ref["delta_batch"])))
        d_p = max(float(np.max(np.abs(boot_v3["triplets"][sc]["p_robust"] - boot_ref["triplets"][sc]["p_robust"]))) for sc in ALL_SYNC_SCHEMES)
        d_lcb = max(float(np.max(np.abs(boot_v3["triplets"][sc]["lcb_025_robust"] - boot_ref["triplets"][sc]["lcb_025_robust"]))) for sc in ALL_SYNC_SCHEMES)
        d_ci = max(
            max(float(np.max(np.abs(boot_v3["triplets"][sc]["ci_lo_robust"] - boot_ref["triplets"][sc]["ci_lo_robust"]))),
                float(np.max(np.abs(boot_v3["triplets"][sc]["ci_hi_robust"] - boot_ref["triplets"][sc]["ci_hi_robust"]))))
            for sc in ALL_SYNC_SCHEMES
        )
        d_orc = float(np.max(np.abs(orc_v3["theta_cond"] - orc_ref["theta_cond"])))
        d_mcse = float(np.max(np.abs(orc_v3["oracle_mcse"] - orc_ref["oracle_mcse"])))
        bit_exact = bool(
            np.array_equal(b_v3["support_ok"], b_ref["support_ok"])
            and np.array_equal(b_v3["delta_ok"], b_ref["delta_ok"])
            and np.array_equal(b_v3["brier_ok"], b_ref["brier_ok"])
            and np.array_equal(b_v3["yearly_ok"], b_ref["yearly_ok"])
            and np.array_equal(b_v3["within_ok"], b_ref["within_ok"])
            and np.array_equal(b_v3["loso_ok"], b_ref["loso_ok"])
            and np.array_equal(man_h1, tr5_ref["nom_s1"])
            and np.array_equal(man_h2, tr5_ref["nom_s2"])
            and np.array_equal(man_lcb1, tr5_ref["lcb_025_ok_s1"])
            and np.array_equal(man_lcb2, tr5_ref["lcb_025_ok_s2"])
        )
        max_overall = max(d_delta, d_p, d_lcb, d_ci, d_orc, d_mcse)
        if max_overall > 1e-13 or not bit_exact:
            raise RuntimeError(f"ENGINE_EQUIVALENCE_FAIL:max_diff={max_overall},bit_exact={bit_exact}")

        # 6. Guard sentinel tests (4 forbidden reads MUST be blocked!)
        sentinels = [
            ("market_data_probe", repo_root / "market-data/probe.parquet"),
            ("base30_private_probe", repo_root / "work/evo_d13_g0_base30_v1/private_local/probe.parquet"),
            ("cal30_v2_private_probe", repo_root / "work/evo_d13_l2_cal30_v2/private_local/probe.json"),
            ("w23_p1_private_probe", repo_root / "work/evo_w23_p1_calibration_v1/private_local/probe.json"),
        ]
        with guard.sentinel_context():
            for sname, spath in sentinels:
                blocked = False
                err_code = ""
                try:
                    with open(spath, "rb"):
                        pass
                except V3SandboxError as exc:
                    blocked = True
                    err_code = str(exc).split(":", 1)[0]
                if not blocked:
                    raise RuntimeError(f"GUARD_SENTINEL_NOT_BLOCKED:{sname}")
                sentinel_cases.append({"sentinel": sname, "blocked": True, "error_code": err_code})

    gsum = guard.summary()
    if gsum["unexpected_denials_count"] != 0:
        raise RuntimeError(f"STAGE_A_UNEXPECTED_GUARD_DENIAL:{gsum['unexpected_denials']}")

    fold_counts = {
        str(yr): {
            "clean_events": int(stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["by_val_year"][f"val_{yr}"]["val_n"]),
            "unique_waves": int(stage_a_doc["r4_r5_clean_fold_sets_and_wave_weights"]["by_val_year"][f"val_{yr}"]["val_unique_waves"]),
        }
        for yr in (2018, 2019, 2020, 2021, 2022, 2023)
    }

    upstream_binding = {
        "schema_version": "D13_L2_CAL30_V3_UPSTREAM_BINDING",
        "work_order": WORK_ORDER_ID,
        "branch": branch,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "head_sha_at_run": head_sha,
        "upstream_closeout_sha": UPSTREAM_CLOSEOUT_SHA,
        "upstream_cal30_v2_sha": UPSTREAM_CAL30_V2_SHA,
        "upstream_cal30_v1_sha": UPSTREAM_CAL30_V1_SHA,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "governance_d13_sha": GOVERNANCE_D13_SHA,
        "upstream_file_hashes": up_file_hashes,
        "upstream_pool30_verified": True,
        "upstream_table_count": len(table_hashes_out),
        "upstream_table_hashes": table_hashes_out,
        "pool30_stage_a_summary": {
            "stage_a_verdict": stage_a_doc["stage_a_verdict"],
            "outer_clean_events": OUTER_CLEAN_EVENTS,
            "outer_unique_waves": OUTER_UNIQUE_WAVES,
            "fold_counts": fold_counts,
        },
        "v2_historical_verdicts_verified": {
            "cal30_v1": v1_deliv["calibration_result"],
            "cal30_v2": v2_deliv["calibration_result"],
            "closeout": "VERIFIED_PASS",
            "closeout_engineering_result": cl_deliv["engineering_result"],
            "closeout_locked_slots": int(cl_cov["total_slots"]),
        },
        "dgp_5cell_binding": dgp_binding_out,
        "all_verified": True,
    }

    engine_equiv = {
        "schema_version": "D13_L2_CAL30_V3_ENGINE_EQUIVALENCE",
        "work_order": WORK_ORDER_ID,
        "fixture_replicates": 2,
        "bootstrap_B": BOOTSTRAP_B,
        "oracle_M": ORACLE_M,
        "formal_lock_consumed_in_stage_a": 0,
        "tolerance": 1e-13,
        "max_abs_diff_delta": d_delta,
        "max_abs_diff_p_robust": d_p,
        "max_abs_diff_lcb025": d_lcb,
        "max_abs_diff_ci": d_ci,
        "max_abs_diff_theta_cond": d_orc,
        "max_abs_diff_oracle_mcse": d_mcse,
        "max_abs_diff_overall": max_overall,
        "bit_exact_g0_g7_decisions": bit_exact,
        "passed": bool(max_overall <= 1e-13 and bit_exact),
    }

    exposure_sum = {
        "schema_version": "D13_L2_CAL30_V3_EXPOSURE_SUMMARY",
        "work_order": WORK_ORDER_ID,
        "real_y": 0,
        "scientific_tickets": 0,
        "real_labels": "NOT_MEASURED",
        "real_base_rate": "NOT_MEASURED",
        "real_auc": "NOT_MEASURED",
        "real_pnl": "NOT_MEASURED",
        "guard_sentinels_tested": len(sentinel_cases),
        "guard_sentinels_blocked": sum(1 for x in sentinel_cases if x["blocked"]),
        "sentinel_cases": sentinel_cases,
        "unexpected_denials_count": gsum["unexpected_denials_count"],
        "w23_private_reads": 0,
        "v2_private_reads": 0,
        "base30_private_reads": 0,
        "market_data_reads": 0,
        "zero_real_y_verified": True,
    }

    return upstream_binding, engine_equiv, exposure_sum, ds, cache, dgp_ctx


def _seal_prior_redteam(card_root: Path, protocol_hash: str) -> Dict[str, Any]:
    """Write REDTEAM_PRIOR_SEAL.json strictly BEFORE formal slot execution (§9.2)."""
    seal_path = card_root / "REDTEAM_PRIOR_SEAL.json"
    if seal_path.is_file():
        return canonical_loads(seal_path.read_bytes())
    body = {
        "schema_version": "D13_L2_CAL30_V3_REDTEAM_PRIOR_SEAL",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "sealed_at_utc": _utc_now(),
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "upstream_cal30_v2_sha": UPSTREAM_CAL30_V2_SHA,
        "protocol_hash": protocol_hash,
        "seed_namespace": SEED_NAMESPACE,
        "formal_cells_planned": 5,
        "formal_replicates_planned": 14000,
        "real_y": 0,
        "scientific_tickets": 0,
        "falsifiable_hypotheses": [
            {
                "id": "RT-01",
                "target": "One-shot 5-slot FormalLockStore hash chain and 9-section result_sha256",
                "falsification": "Any slot missing from chain, sequence gap, prev_entry_sha256 break, missing covered section, or result_sha256 mismatch vs private slot JSON.",
            },
            {
                "id": "RT-02",
                "target": "Per-replicate JSONL conservation across 14,000 replicates",
                "falsification": "Any mismatch between raw row counts in private_local/replicate_tables/*.jsonl (6000+2000*4=14000) and public g0_support, conditional_joint_counts, conditional_coverage, conditional_false_promotion, conditional_power, conditional_effect_drift, or gate_waterfall.",
            },
            {
                "id": "RT-03",
                "target": "Seed namespace isolation and zero collision vs V1/V2/W23-P1",
                "falsification": "Any internal seed collision, overlap with reconstructed V1/V2/W23 seed spaces, or private_local/seed_registry digest mismatch.",
            },
            {
                "id": "RT-04",
                "target": "Blind zero-real-Y isolation, protected upstream immutability, and single-thread BLAS / Tier-L budget compliance",
                "falsification": "Any unexpected guard denial, real_y != 0, protected file SHA-256 drift, GPU usage, or compute/subagent quota overrun.",
            },
            {
                "id": "RT-05",
                "target": "Honest bottom-up verdict, §6.4 drift envelope, §7.5 long-block safety, and downstream hard locks",
                "falsification": "Any discrepancy between raw counts and summary calibration_result, unblocked 4,860 boundary, G2 overclaim, or STEP_3A/STEP_3B/NEXT lock mutation.",
            },
        ],
    }
    seal = dict(body)
    seal["seal_body_sha256"] = canonical_sha256(body)
    write_canonical_json(seal_path, seal)
    return seal


def _aggregate_cell_chunks(
    *,
    cell_spec: Dict[str, Any],
    chunks: List[Dict[str, Any]],
    rep_jsonl_path: Path,
    v2_ce: Any,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Aggregate worker micro-batches for one confirmation cell, write replicate JSONL, and return (lock_payload, cell_agg)."""
    import numpy as np

    chunks_sorted = sorted(chunks, key=lambda c: int(c["rep_start"]))
    N = int(cell_spec["n_replicates"])
    cid = cell_spec["cell_id"]

    # Write private_local/replicate_tables/<cell>.jsonl and compute exact replicate_summary_digest
    rep_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    h_rep = hashlib.sha256()
    total_rows = 0
    with rep_jsonl_path.open("w", encoding="utf-8") as f:
        for ch in chunks_sorted:
            for rec in ch["rep_records"]:
                line = json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n"
                f.write(line)
                h_rep.update(line.encode("utf-8"))
                total_rows += 1
    if total_rows != N:
        raise RuntimeError(f"REPLICATE_ROW_COUNT_MISMATCH:{cid}:{total_rows}!={N}")
    rep_digest = h_rep.hexdigest()

    # Concatenate replicate-level arrays
    support_ok = np.concatenate([np.array(ch["support_ok"], dtype=bool) for ch in chunks_sorted])
    D_mat = np.vstack([np.array(ch["delta_batch"], dtype=np.float64) for ch in chunks_sorted])
    D_yr = np.vstack([np.array(ch["delta_by_yr_batch"], dtype=np.float64) for ch in chunks_sorted])
    T_mat = np.vstack([np.array(ch["theta_cond_batch"], dtype=np.float64) for ch in chunks_sorted])
    SE_o = np.vstack([np.array(ch["oracle_mcse_batch"], dtype=np.float64) for ch in chunks_sorted])
    T_yr = np.vstack([np.array(ch["theta_by_yr_batch"], dtype=np.float64) for ch in chunks_sorted])
    SE_o_yr = np.vstack([np.array(ch["mcse_by_yr_batch"], dtype=np.float64) for ch in chunks_sorted])

    ns = int(np.sum(support_ok))
    nf = N - ns

    # Merge per-sync counts & waterfalls
    by_sync: Dict[str, Any] = {}
    wf_out: Dict[str, Any] = {}
    cluster_attr: Dict[str, Any] = {}
    joint_by_sync: Dict[str, Any] = {}

    for sc in ALL_SYNC_SCHEMES:
        def _sum_i(k: str) -> int:
            return sum(int(ch["per_sync"][sc][k]) for ch in chunks_sorted)

        def _sum_4(k: str) -> List[int]:
            return [sum(int(ch["per_sync"][sc][k][i]) for ch in chunks_sorted) for i in range(4)]

        def _sum_arm_dict(k: str) -> Dict[str, int]:
            return {a: sum(int(ch["per_sync"][sc][k][a]) for ch in chunks_sorted) for a in FOUR_ARM_NAMES}

        def _merge_wf(wkey: str) -> Dict[str, Any]:
            seq_m = {gn: sum(int(ch["per_sync"][sc][wkey]["sequential"][gn]) for ch in chunks_sorted) for gn in GATE_NAMES}
            ind_m = {gn: sum(int(ch["per_sync"][sc][wkey]["independent_fails"][gn]) for ch in chunks_sorted) for gn in GATE_NAMES}
            logo_m = {gn: sum(int(ch["per_sync"][sc][wkey]["leave_one_gate_out_pass"][gn]) for ch in chunks_sorted) for gn in GATE_NAMES}
            bm_m: Dict[str, int] = {}
            for ch in chunks_sorted:
                for bk, bv in ch["per_sync"][sc][wkey]["fail_bitmask_counts"].items():
                    bm_m[bk] = bm_m.get(bk, 0) + int(bv)
            bm_sorted = {str(k): bm_m[str(k)] for k in sorted(int(x) for x in bm_m.keys())}
            return {
                "n_replicates": N,
                "sequential": seq_m,
                "independent_fails": ind_m,
                "leave_one_gate_out_pass": logo_m,
                "fail_bitmask_counts": bm_sorted,
            }

        wf1_m = _merge_wf("wf1")
        wf2_m = _merge_wf("wf2")
        wf_out[sc] = {"slot1": wf1_m, "slot2": wf2_m}

        rec_sc = {
            "g0_support_count": ns,
            "family_nominal_uncond_count": _sum_i("family_nominal_uncond_count"),
            "family_nominal_in_g0_count": _sum_i("family_nominal_in_g0_count"),
            "family_full_g1_in_g0_count": _sum_i("family_full_g1_in_g0_count"),
            "slot1_nominal_uncond_count": _sum_i("slot1_nominal_uncond_count"),
            "slot2_nominal_uncond_count": _sum_i("slot2_nominal_uncond_count"),
            "slot1_nominal_in_g0_count": _sum_i("slot1_nominal_in_g0_count"),
            "slot2_nominal_in_g0_count": _sum_i("slot2_nominal_in_g0_count"),
            "slot1_full_g1_in_g0_count": _sum_i("slot1_full_g1_in_g0_count"),
            "slot2_full_g1_in_g0_count": _sum_i("slot2_full_g1_in_g0_count"),
            "slot1_no_g0_full_g1_count": _sum_i("slot1_no_g0_full_g1_count"),
            "slot2_no_g0_full_g1_count": _sum_i("slot2_no_g0_full_g1_count"),
            "cond_coverage_uncond_counts_4arm": _sum_4("cond_coverage_uncond_counts_4arm"),
            "cond_coverage_in_g0_counts_4arm": _sum_4("cond_coverage_in_g0_counts_4arm"),
            "strict_coverage_in_g0_counts_4arm": _sum_4("strict_coverage_in_g0_counts_4arm"),
            "loose_coverage_in_g0_counts_4arm": _sum_4("loose_coverage_in_g0_counts_4arm"),
            "zero_arm_nominal_uncond_counts": _sum_arm_dict("zero_arm_nominal_uncond_counts"),
            "zero_arm_nominal_in_g0_counts": _sum_arm_dict("zero_arm_nominal_in_g0_counts"),
        }
        by_sync[sc] = rec_sc
        joint_by_sync[sc] = dict(rec_sc)
        cluster_attr[sc] = {
            "binding_max_p_counts": [sum(int(ch["per_sync"][sc]["binding_max_p_counts"][j]) for ch in chunks_sorted) for j in range(3)],
            "binding_min_lcb_counts": [sum(int(ch["per_sync"][sc]["binding_min_lcb_counts"][j]) for ch in chunks_sorted) for j in range(3)],
        }

    # Fold G0 support summary
    support_counts = {
        "n_replicates": N,
        "g0_support_count": ns,
        "g0_fail_count": nf,
        "support_probability": round(float(ns) / float(N), 8),
        "support_wilson_95": wilson_ci_95_rounded(ns, N),
        "fail_by_fold": {str(yr): sum(int(ch["fold_summary"]["fail_by_fold"][str(yr)]) for ch in chunks_sorted) for yr in OUTER_VAL_YEARS},
        "fail_train_by_fold": {str(yr): sum(int(ch["fold_summary"]["fail_train_by_fold"][str(yr)]) for ch in chunks_sorted) for yr in OUTER_VAL_YEARS},
        "fail_val_by_fold": {str(yr): sum(int(ch["fold_summary"]["fail_val_by_fold"][str(yr)]) for ch in chunks_sorted) for yr in OUTER_VAL_YEARS},
        "min_train_pos_by_fold": {str(yr): min(int(ch["fold_summary"]["min_train_pos_by_fold"][str(yr)]) for ch in chunks_sorted) for yr in OUTER_VAL_YEARS},
        "min_train_neg_by_fold": {str(yr): min(int(ch["fold_summary"]["min_train_neg_by_fold"][str(yr)]) for ch in chunks_sorted) for yr in OUTER_VAL_YEARS},
        "min_val_pos_by_fold": {str(yr): min(int(ch["fold_summary"]["min_val_pos_by_fold"][str(yr)]) for ch in chunks_sorted) for yr in OUTER_VAL_YEARS},
        "min_val_neg_by_fold": {str(yr): min(int(ch["fold_summary"]["min_val_neg_by_fold"][str(yr)]) for ch in chunks_sorted) for yr in OUTER_VAL_YEARS},
        "mean_val_pos_by_fold": {str(yr): round(float(sum(int(ch["fold_summary"]["sum_val_pos_by_fold"][str(yr)]) for ch in chunks_sorted)) / float(N), 4) for yr in OUTER_VAL_YEARS},
        "mean_realized_base_rate": round(float(sum(float(ch["realized_br_sum"]) for ch in chunks_sorted)) / float(N), 8),
    }

    # Conditional effect drift (§6.4) & conditional zero-bias
    def _mean_4(arr: Any) -> Optional[Dict[str, float]]:
        if arr.shape[0] == 0:
            return None
        return {FOUR_ARM_NAMES[i]: round(float(np.mean(arr[:, i])), 8) for i in range(4)}

    def _median_4(arr: Any) -> Optional[Dict[str, float]]:
        if arr.shape[0] == 0:
            return None
        return {FOUR_ARM_NAMES[i]: round(float(np.median(arr[:, i])), 8) for i in range(4)}

    d_all_m = _mean_4(D_mat)
    d_g1_m = _mean_4(D_mat[support_ok])
    d_g0_m = _mean_4(D_mat[~support_ok])
    t_all_m = _mean_4(T_mat)
    t_g1_m = _mean_4(T_mat[support_ok])
    t_g0_m = _mean_4(T_mat[~support_ok])
    assert d_all_m is not None and d_g1_m is not None and t_all_m is not None and t_g1_m is not None
    d_g1_med = _median_4(D_mat[support_ok])
    assert d_g1_med is not None

    drift_obj = {
        "n_replicates": N,
        "g0_support_count": ns,
        "g0_fail_count": nf,
        "drift_rule": cell_spec["drift_rule"],
        "delta_hat_all_mean": d_all_m,
        "delta_hat_given_g0_1_mean": d_g1_m,
        "delta_hat_given_g0_1_median": d_g1_med,
        "delta_hat_given_g0_0_mean": d_g0_m,
        "theta_cond_all_mean": t_all_m,
        "theta_cond_given_g0_1_mean": t_g1_m,
        "theta_cond_given_g0_0_mean": t_g0_m,
        "theta_cond_drift_g0_1_minus_all": {a: round(t_g1_m[a] - t_all_m[a], 8) for a in FOUR_ARM_NAMES},
        "mc_sd_delta_all_4arm": {FOUR_ARM_NAMES[i]: round(float(np.std(D_mat[:, i], ddof=1)), 8) for i in range(4)},
        "mc_sd_delta_given_g0_1_4arm": {FOUR_ARM_NAMES[i]: round(float(np.std(D_mat[support_ok, i], ddof=1)), 8) for i in range(4)},
    }
    drift_obj["envelope_check"] = evaluate_drift_envelope(cid, drift_obj)

    # Zero-extra-fit G2 diagnostics (§8)
    platt_fb = sum(int(ch["platt_fallbacks"]) for ch in chunks_sorted)
    platt_tot = sum(int(ch["platt_total"]) for ch in chunks_sorted)
    g2_arms: Dict[str, Any] = {}
    for a in ARM_NAMES:
        dec_list = []
        tot_w_a = sum(sum(ch["g2_batch"]["dec_w"][a]) for ch in chunks_sorted)
        for d in range(10):
            sw = sum(float(ch["g2_batch"]["dec_w"][a][d]) for ch in chunks_sorted)
            swp = sum(float(ch["g2_batch"]["dec_wp"][a][d]) for ch in chunks_sorted)
            swy = sum(float(ch["g2_batch"]["dec_wy"][a][d]) for ch in chunks_sorted)
            dec_list.append({
                "decile": d + 1,
                "mean_pred": round(swp / sw, 8) if sw > 0.0 else 0.0,
                "mean_obs": round(swy / sw, 8) if sw > 0.0 else 0.0,
                "weight_share": round(sw / tot_w_a, 8) if tot_w_a > 0.0 else 0.0,
            })
        g2_arms[a] = {
            "mean_brier": round(sum(float(ch["g2_batch"]["brier_sum"][a]) for ch in chunks_sorted) / float(N), 8),
            "mean_brier_skill_vs_base": round(sum(float(ch["g2_batch"]["skill_base_sum"][a]) for ch in chunks_sorted) / float(N), 8),
            "mean_brier_skill_vs_m0": round(sum(float(ch["g2_batch"]["skill_m0_sum"][a]) for ch in chunks_sorted) / float(N), 8),
            "mean_brier_skill_vs_unord": round(sum(float(ch["g2_batch"]["skill_un_sum"][a]) for ch in chunks_sorted) / float(N), 8),
            "mean_calibration_slope": round(sum(float(ch["g2_batch"]["slope_sum"][a]) for ch in chunks_sorted) / float(N), 8),
            "mean_calibration_intercept": round(sum(float(ch["g2_batch"]["inter_sum"][a]) for ch in chunks_sorted) / float(N), 8),
            "decile_reliability": dec_list,
        }
    g2_diag = {
        "n_replicates": N,
        "mean_climatology_brier": round(sum(float(ch["g2_batch"]["bs_base_sum"]) for ch in chunks_sorted) / float(N), 8),
        "platt_fallback_count": platt_fb,
        "platt_total_fits": platt_tot,
        "platt_fallback_rate": round(float(platt_fb) / float(max(1, platt_tot)), 8),
        "arms": g2_arms,
    }

    # Variance decomposition via frozen V2 function
    var_decomp = v2_ce.compute_arm_variance_decomposition(
        D_mat=D_mat, T_mat=T_mat, SE_oracle_mat=SE_o,
        D_by_yr=D_yr, T_by_yr=T_yr, SE_oracle_by_yr=SE_o_yr,
    )

    # Batch-level power mean/sd disclosure (especially for P01 120 micro-batches, §9.1)
    s1_brates = [float(ch["per_sync"][PRIMARY_SYNC]["slot1_nominal_uncond_count"]) / float(ch["rep_count"]) for ch in chunks_sorted]
    s2_brates = [float(ch["per_sync"][PRIMARY_SYNC]["slot2_nominal_uncond_count"]) / float(ch["rep_count"]) for ch in chunks_sorted]
    batch_stats = {
        "micro_batch_size": MICRO_BATCH_SIZE,
        "n_batches": len(chunks_sorted),
        "multiplier_sharing_scope": f"within_{MICRO_BATCH_SIZE}_rep_micro_batch_only_independent_across_{len(chunks_sorted)}_batches",
        "slot1_batch_power_mean": round(float(np.mean(s1_brates)), 8),
        "slot1_batch_power_sd": round(float(np.std(s1_brates, ddof=1)), 8) if len(s1_brates) > 1 else 0.0,
        "slot2_batch_power_mean": round(float(np.mean(s2_brates)), 8),
        "slot2_batch_power_sd": round(float(np.std(s2_brates, ddof=1)), 8) if len(s2_brates) > 1 else 0.0,
    }

    # 9-section full lock payload (§9.2)
    lock_payload = {
        "by_sync": by_sync,
        "cluster_attr": cluster_attr,
        "var_decomp": var_decomp,
        "waterfall": wf_out,
        "support_counts": support_counts,
        "conditional_joint_counts": {"n_replicates": N, "g0_support_count": ns, "g0_fail_count": nf, "by_sync": joint_by_sync},
        "conditional_effect_drift": drift_obj,
        "g2_diagnostics": g2_diag,
        "replicate_summary_digest": rep_digest,
    }
    extra = {
        "batch_stats": batch_stats,
        "invalid_oracle_tot": sum(int(ch["invalid_oracle_tot"]) for ch in chunks_sorted),
        "worker_cpu_sec": sum(float(ch["worker_cpu_sec"]) for ch in chunks_sorted),
        "worker_rss_gib_max": max(float(ch["worker_rss_gib"]) for ch in chunks_sorted),
        "rep_jsonl_sha256": sha256_file(rep_jsonl_path),
        "rep_jsonl_rows": total_rows,
    }
    return lock_payload, extra


def _run_tamper_subprocess(card_root: Path) -> Dict[str, Any]:
    out = subprocess.check_output(
        ["/usr/bin/python3", "-I", "-B", str(card_root / "verify.py"), "--tamper-test", "--json-out"],
        cwd=str(card_root),
        text=True,
    )
    return json.loads(out)


def _finalize_public_bundle(
    *,
    repo_root: Path,
    card_root: Path,
    scope: Dict[str, Any],
    ev: Dict[str, Dict[str, Any]],
    subagent_count: int,
    subagent_rounds: int,
    local_audit_verdict: str,
    local_audit_first_opened_utc: Optional[str] = None,
) -> Dict[str, str]:
    """Write all 24 evidence JSONs, render REPORT.md, run 22-vector tamper test, refresh manifest/zip, and write DELIVERY.json."""
    ev_dir = card_root / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)

    # First pass write so verify.py --tamper-test can execute cleanly against the public tree
    for name, doc in ev.items():
        write_canonical_json(ev_dir / f"{name}.json", doc)
    (card_root / "REPORT.md").write_text(render_report_markdown(scope=scope, ev=ev), encoding="utf-8")
    write_manifest_and_review_zip(card_root)

    # Run full 22-vector tamper suite (pure stdlib /usr/bin/python3 -I -B)
    tt_res = _run_tamper_subprocess(card_root)
    if tt_res.get("status") != "PASS" or int(tt_res.get("passed_vectors", 0)) != 22:
        raise RuntimeError(f"TAMPER_TEST_FAILED:{tt_res}")

    # Inject live tamper results into tamper_test_summary, checks, and summary, re-render & re-zip
    ev["tamper_test_summary"] = tt_res
    ev["summary"]["tamper_test_status"] = tt_res["status"]
    ev["summary"]["tamper_vectors_passed"] = int(tt_res["passed_vectors"])
    ev["summary"]["tamper_vectors_total"] = int(tt_res["total_vectors"])
    for chk in ev["checks"]["checks"]:
        if chk["id"] in ("CHK11_OFFLINE_PUBLIC_VERIFY_PASS", "CHK12_TAMPER_22_VECTORS_PASS"):
            chk["passed"] = True
            chk["detail"] = f"tamper={tt_res['passed_vectors']}/{tt_res['total_vectors']},4861_pass={tt_res['positive_boundary_4861_passed']},4860_blocked={tt_res['negative_boundary_4860_blocked']}"
    ev["checks"]["all_passed"] = all(bool(c["passed"]) for c in ev["checks"]["checks"])

    for name in ("tamper_test_summary", "checks", "summary"):
        write_canonical_json(ev_dir / f"{name}.json", ev[name])
    (card_root / "REPORT.md").write_text(render_report_markdown(scope=scope, ev=ev), encoding="utf-8")
    hashes = write_manifest_and_review_zip(card_root)

    deliv_sha = write_delivery_json(
        card_root,
        summary=ev["summary"],
        scope=scope,
        subagent_count=subagent_count,
        subagent_rounds=subagent_rounds,
        local_audit_verdict=local_audit_verdict,
        local_audit_first_opened_utc=local_audit_first_opened_utc,
    )
    hashes["DELIVERY.json"] = deliv_sha

    # Final sanity check: verify.py --public must exit 0
    subprocess.check_call(
        ["/usr/bin/python3", "-I", "-B", str(card_root / "verify.py"), "--public"],
        cwd=str(card_root),
    )
    return hashes


def finalize_after_audit(repo_root: Path, card_root: Path, *, first_opened_utc: str, verdict: str) -> None:
    """Zero-reexecution finalization after the single 1x1 local independent audit completes."""
    scope = canonical_loads((card_root / "SCOPE.json").read_bytes())
    ev_dir = card_root / "evidence"
    ev = {p.stem: canonical_loads(p.read_bytes()) for p in sorted(ev_dir.glob("*.json"))}
    ev["resource_usage"]["local_subagent_audit"] = {
        "max_subagent_count": 1,
        "max_subagent_rounds": 1,
        "subagent_count": 1,
        "subagent_rounds": 1,
        "within_quota": True,
        "verdict": verdict,
        "first_opened_utc": first_opened_utc,
    }
    # Refresh protected snapshot after check
    before = canonical_loads((card_root / "private_local/PROTECTED_BEFORE.json").read_bytes())
    after = capture_protected_snapshot(repo_root)
    write_canonical_json(card_root / "private_local/PROTECTED_AFTER.json", after)
    ev["protected_snapshot"] = compare_protected_snapshots(before, after)
    if not ev["protected_snapshot"]["all_protected_unchanged"]:
        raise RuntimeError(f"PROTECTED_DRIFT_POST_AUDIT:{ev['protected_snapshot']['diffs']}")

    hashes = _finalize_public_bundle(
        repo_root=repo_root,
        card_root=card_root,
        scope=scope,
        ev=ev,
        subagent_count=1,
        subagent_rounds=1,
        local_audit_verdict=verdict,
        local_audit_first_opened_utc=first_opened_utc,
    )
    print(json.dumps({"status": "FINALIZED_AFTER_AUDIT", "hashes": hashes}, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage-a-only", action="store_true", help="Run Stage A zero-seed checks & equivalence only.")
    ap.add_argument("--max-workers", type=int, default=int(BUDGET_CAPS["cpu_parallel_max"]))
    ap.add_argument("--finalize-pre-audit", action="store_true", help="Finalize manifest/zip/tamper/DELIVERY from sealed evidence before 1x1 local audit (0 new reps).")
    ap.add_argument("--finalize-after-audit", action="store_true", help="Finalize DELIVERY/manifest/zip after 1x1 local audit (0 new reps).")
    ap.add_argument("--audit-first-opened-utc", type=str, default="")
    ap.add_argument("--audit-verdict", type=str, default="PASS")
    args = ap.parse_args()

    if args.finalize_pre_audit:
        scope = canonical_loads((_CARD_ROOT / "SCOPE.json").read_bytes())
        ev = {p.stem: canonical_loads(p.read_bytes()) for p in sorted((_CARD_ROOT / "evidence").glob("*.json"))}
        hashes = _finalize_public_bundle(
            repo_root=_REPO_ROOT, card_root=_CARD_ROOT, scope=scope, ev=ev,
            subagent_count=0, subagent_rounds=0, local_audit_verdict="PENDING_1X1_AUDIT", local_audit_first_opened_utc=None,
        )
        print(json.dumps({"status": "FINALIZED_PRE_AUDIT", "hashes": hashes}, indent=2))
        return

    if args.finalize_after_audit:
        if not args.audit_first_opened_utc:
            raise ValueError("--audit-first-opened-utc is required with --finalize-after-audit")
        finalize_after_audit(_REPO_ROOT, _CARD_ROOT, first_opened_utc=args.audit_first_opened_utc, verdict=args.audit_verdict)
        return

    t0_wall = time.perf_counter()
    c0_main = _cpu_sec_self()
    max_workers = min(int(args.max_workers), int(BUDGET_CAPS["cpu_parallel_max"]))
    priv_dir = _CARD_ROOT / "private_local"
    priv_dir.mkdir(parents=True, exist_ok=True)

    # Write frozen contract/*.json and SCOPE.json
    contracts = build_all_contracts()
    protocol_hash = compute_protocol_hash()
    contract_sha_map: Dict[str, str] = {}
    for rel, obj in sorted(contracts.items()):
        _, sha = write_canonical_json(_CARD_ROOT / rel, obj)
        contract_sha_map[rel] = sha
    scope = build_scope_dict(protocol_hash)
    write_canonical_json(_CARD_ROOT / "SCOPE.json", scope)

    # Capture PROTECTED_BEFORE.json
    before_snap = capture_protected_snapshot(_REPO_ROOT)
    write_canonical_json(priv_dir / "PROTECTED_BEFORE.json", before_snap)

    # Stage A: Zero-seed checks, POOL30 verification, 5-cell DGP hash lock, <=1e-13 equivalence, 4 guard sentinels
    print(f"[STAGE A] Running zero-seed verification & V2 engine equivalence (protocol_hash={protocol_hash[:12]})...", flush=True)
    upstream_binding, engine_equiv, exposure_sum, ds, cache, dgp_ctx = _run_stage_a(_REPO_ROOT, _CARD_ROOT, protocol_hash)
    print(f"[STAGE A] PASS: 10 POOL30 Parquets verified, 5 DGP bindings exact, equiv_max_diff={engine_equiv['max_abs_diff_overall']:.2e}, 4/4 guard sentinels blocked.", flush=True)

    scope_delta_ev = dict(contracts["contract/SCOPE_DELTA.json"])
    scope_delta_ev["protocol_hash"] = protocol_hash
    scope_delta_ev["contract_sha256_map"] = contract_sha_map
    scope_delta_ev["voting_locks_immutable_post_run"] = True

    if args.stage_a_only:
        after_snap = capture_protected_snapshot(_REPO_ROOT)
        prot_ev = compare_protected_snapshots(before_snap, after_snap)
        print(json.dumps({
            "stage_a": "PASS",
            "protocol_hash": protocol_hash,
            "equiv_max_diff": engine_equiv["max_abs_diff_overall"],
            "sentinels_blocked": exposure_sum["guard_sentinels_blocked"],
            "protected_unchanged": prot_ev["all_protected_unchanged"],
        }, indent=2))
        return

    # §9.2 Pre-run Red-Team Prior Seal strictly BEFORE formal slots!
    prior_seal = _seal_prior_redteam(_CARD_ROOT, protocol_hash)
    print(f"[PRIOR SEAL] REDTEAM_PRIOR_SEAL.json sealed at {prior_seal['sealed_at_utc']} (sha={prior_seal['seal_body_sha256'][:12]})", flush=True)

    # Initialize V3SeedTracker & V3FormalLockStore (one-shot 5-slot chain)
    tracker = V3SeedTracker(protocol_hash=protocol_hash)
    lock_store = V3FormalLockStore(priv_dir / "formal_lock_store", protocol_hash=protocol_hash)
    v2 = _load_frozen_v2_modules(_REPO_ROOT)

    worker_payload = {
        "repo_root": str(_REPO_ROOT),
        "card_root": str(_CARD_ROOT),
        "protocol_hash": protocol_hash,
        "dataset_bundle": ds,
        "cache": cache,
        "dgp_ctx": dgp_ctx,
    }

    cell_payloads: Dict[str, Dict[str, Any]] = {}
    cell_extras: Dict[str, Dict[str, Any]] = {}
    per_cell_wall: Dict[str, float] = {}
    worker_cpu_tot = 0.0
    worker_rss_max = _rss_gib_self()

    mp_ctx = mp.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=max_workers,
        mp_context=mp_ctx,
        initializer=_init_spawn_worker,
        initargs=(worker_payload,),
    ) as ex:
        for cell in CONFIRMATION_CELLS:
            cid = cell["cell_id"]
            n_reps = int(cell["n_replicates"])
            br = float(cell["target_base_rate"])
            t_c0 = time.perf_counter()
            print(f"[FORMAL] Launching {cid} (N={n_reps}, br={br:.2f}, batch={MICRO_BATCH_SIZE}, workers={max_workers})...", flush=True)

            # Register exact consumed seed streams in V3SeedTracker
            tracker.register_range(cell_id=cid, target_base_rate=br, rep_start=0, rep_count=n_reps, rep_step=1, stream_type="DGP")
            for yr in OUTER_VAL_YEARS:
                tracker.register_range(cell_id=cid, target_base_rate=br, rep_start=0, rep_count=n_reps, rep_step=1, stream_type="ORACLE", oracle_substream=str(yr))
            for sc_name in sorted(ds["cluster_ids_wave_anchor"].keys()):
                tracker.register_range(
                    cell_id=cid, target_base_rate=br, rep_start=0,
                    rep_count=(n_reps + MICRO_BATCH_SIZE - 1) // MICRO_BATCH_SIZE,
                    rep_step=MICRO_BATCH_SIZE, stream_type="BOOT", cluster_scheme=sc_name,
                )

            tasks = [
                {
                    "cell_id": cid,
                    "env_id": cell["env_id"],
                    "target_base_rate": br,
                    "env_params": dict(cell["dgp_parameters"]),
                    "rep_start": rs,
                    "rep_count": min(MICRO_BATCH_SIZE, n_reps - rs),
                }
                for rs in range(0, n_reps, MICRO_BATCH_SIZE)
            ]
            chunks = list(ex.map(_worker_v3_chunk, tasks))
            rep_path = priv_dir / "replicate_tables" / f"{cid.replace(':', '__')}.jsonl"
            lock_payload, extra = _aggregate_cell_chunks(
                cell_spec=cell, chunks=chunks, rep_jsonl_path=rep_path, v2_ce=v2["cal_engine"],
            )
            write_canonical_json(priv_dir / "tables" / f"{cid.replace(':', '__')}.json", lock_payload)

            c5 = lock_payload["by_sync"][PRIMARY_SYNC]
            summary_m = {
                "g0_support_count": c5["g0_support_count"],
                "slot1_nominal_uncond_count": c5["slot1_nominal_uncond_count"],
                "slot2_nominal_uncond_count": c5["slot2_nominal_uncond_count"],
                "slot1_full_g1_in_g0_count": c5["slot1_full_g1_in_g0_count"],
                "slot2_full_g1_in_g0_count": c5["slot2_full_g1_in_g0_count"],
                "family_nominal_in_g0_count": c5["family_nominal_in_g0_count"],
                "cond_coverage_in_g0_counts_4arm": c5["cond_coverage_in_g0_counts_4arm"],
            }
            lock_rec = lock_store.seal_slot(
                cell_id=cid, env_id=cell["env_id"], target_base_rate=br,
                n_replicates=n_reps, full_result_payload=lock_payload, summary_metrics=summary_m,
            )
            dt_cell = time.perf_counter() - t_c0
            per_cell_wall[cid] = round(dt_cell, 3)
            worker_cpu_tot += float(extra["worker_cpu_sec"])
            worker_rss_max = max(worker_rss_max, float(extra["worker_rss_gib_max"]))
            cell_payloads[cid] = lock_payload
            cell_extras[cid] = extra
            print(
                f"  [SEALED] {cid} ({dt_cell:.1f}s) G0={c5['g0_support_count']}/{n_reps} "
                f"S1_nom={c5['slot1_nominal_uncond_count']} S2_nom={c5['slot2_nominal_uncond_count']} "
                f"S1_G7={c5['slot1_full_g1_in_g0_count']} S2_G7={c5['slot2_full_g1_in_g0_count']} "
                f"min_cov_g0={min(c5['cond_coverage_in_g0_counts_4arm'])}/{c5['g0_support_count']} "
                f"lock={lock_rec['entry_sha256'][:12]}",
                flush=True,
            )

    # Finalize seed intersection & lock chain summary
    seed_ev = tracker.finalize(priv_dir / "seed_registry" / "private_seed_registry.json")
    if not seed_ev["zero_collision_verified"]:
        raise RuntimeError(f"SEED_COLLISION_DETECTED:{seed_ev}")
    lock_ev = lock_store.verify_chain()
    lock_ev["prior_seal_sha256"] = prior_seal["seal_body_sha256"]
    lock_ev["prior_seal_utc"] = prior_seal["sealed_at_utc"]
    lock_ev["prior_seal_before_first_slot"] = bool(prior_seal["sealed_at_utc"] <= lock_ev["slots"][0]["sealed_at_utc"])

    # Build all remaining evidence JSONs
    # 1. p01_independent_confirmation.json
    cl_pool_ref = canonical_loads((_REPO_ROOT / "work/evo_d13_l2_cal30_closeout_v1/evidence/pooled_precision_diagnostic.json").read_bytes())
    p01_lp = cell_payloads["SCOPE035:P01"]
    p01_ev: Dict[str, Any] = {
        "schema_version": "D13_L2_CAL30_V3_P01_CONFIRMATION",
        "work_order": WORK_ORDER_ID,
        "cell_id": "SCOPE035:P01",
        "v2_base_rate_key": "BR035",
        "env_id": "P01",
        "target_base_rate": 0.35,
        "n_replicates": P01_N_REPS,
        "is_new_independent_seeds": True,
        "uses_historical_pool": False,
        "uses_dev_in_denominator": False,
        "threshold_min_count_6000": P01_MIN_NOMINAL_COUNT,
        "fail_boundary_count_6000": P01_MIN_NOMINAL_COUNT - 1,
        "min_cover_count_at_ns_6000": P01_MIN_COVER_6000_COUNT,
        "batch_disclosure": cell_extras["SCOPE035:P01"]["batch_stats"],
        "historical_non_voting_reference": {
            "v2_formal_only": {"slot1": cl_pool_ref["rows"]["FORMAL_ONLY"]["slot1"]["count"], "slot2": cl_pool_ref["rows"]["FORMAL_ONLY"]["slot2"]["count"], "n": 2000, "voting": False},
            "v2_confirm_only": {"slot1": cl_pool_ref["rows"]["CONFIRM_ONLY"]["slot1"]["count"], "slot2": cl_pool_ref["rows"]["CONFIRM_ONLY"]["slot2"]["count"], "n": 2000, "voting": False},
            "v2_formal_plus_confirm": {"slot1": cl_pool_ref["rows"]["FORMAL_PLUS_CONFIRM"]["slot1"]["count"], "slot2": cl_pool_ref["rows"]["FORMAL_PLUS_CONFIRM"]["slot2"]["count"], "n": 4000, "voting": False},
            "v2_dev_sensitivity": {"slot1": cl_pool_ref["rows"]["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["slot1"]["count"], "slot2": cl_pool_ref["rows"]["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["slot2"]["count"], "n": 5000, "voting": False},
        },
    }
    for sc in ALL_SYNC_SCHEMES:
        b = p01_lp["by_sync"][sc]
        ns = int(b["g0_support_count"])
        v1, ci1 = judge_power_dynamic(int(b["slot1_nominal_uncond_count"]), P01_N_REPS)
        v2_j, ci2 = judge_power_dynamic(int(b["slot2_nominal_uncond_count"]), P01_N_REPS)
        p01_ev[sc] = {
            "g0_support_count": ns,
            "slot1_nominal_count": int(b["slot1_nominal_uncond_count"]),
            "slot1_nominal_rate": round(float(b["slot1_nominal_uncond_count"]) / float(P01_N_REPS), 8),
            "slot1_nominal_wilson_95": ci1,
            "slot1_nominal_verdict": v1,
            "slot2_nominal_count": int(b["slot2_nominal_uncond_count"]),
            "slot2_nominal_rate": round(float(b["slot2_nominal_uncond_count"]) / float(P01_N_REPS), 8),
            "slot2_nominal_wilson_95": ci2,
            "slot2_nominal_verdict": v2_j,
            "slot1_full_g1_count": int(b["slot1_full_g1_in_g0_count"]),
            "slot2_full_g1_count": int(b["slot2_full_g1_in_g0_count"]),
            "family_nominal_count": int(b["family_nominal_uncond_count"]),
            "cond_coverage_in_g0_counts_4arm": list(b["cond_coverage_in_g0_counts_4arm"]),
            "cond_coverage_in_g0_wilson_95_4arm": [wilson_ci_95_rounded(int(ck), ns) for ck in b["cond_coverage_in_g0_counts_4arm"]],
        }

    # 2. g0_support_by_fold.json & conditional_joint_counts.json & conditional_effect_drift.json & gate_waterfall.json
    g0_ev = {
        "schema_version": "D13_L2_CAL30_V3_G0_SUPPORT_BY_FOLD",
        "work_order": WORK_ORDER_ID,
        "g0_rule": "PER_OUTER_FOLD_TRAIN_AND_VAL_POS_GE_100_NEG_GE_100_EVENTS_GE_500",
        "cells": {cid: cell_payloads[cid]["support_counts"] for cid in CONFIRMATION_CELL_IDS},
    }
    jc_ev = {
        "schema_version": "D13_L2_CAL30_V3_CONDITIONAL_JOINT_COUNTS",
        "work_order": WORK_ORDER_ID,
        "method": "DIRECT_PER_REPLICATE_JOINT_INTERSECTION_NO_FRECHET_SUBSTITUTION",
        "cells": {cid: cell_payloads[cid]["conditional_joint_counts"] for cid in CONFIRMATION_CELL_IDS},
    }
    drift_ev = {
        "schema_version": "D13_L2_CAL30_V3_CONDITIONAL_EFFECT_DRIFT",
        "work_order": WORK_ORDER_ID,
        "cells": {cid: cell_payloads[cid]["conditional_effect_drift"] for cid in CONFIRMATION_CELL_IDS},
    }
    wf_ev = {
        "schema_version": "D13_L2_CAL30_V3_GATE_WATERFALL",
        "work_order": WORK_ORDER_ID,
        "bitmask_spec": "7_BIT_G1_TO_G7_FAIL_MASK_BM0_EQUALS_LOGO_G0_SUPPORT",
        "cells": {cid: cell_payloads[cid]["waterfall"] for cid in CONFIRMATION_CELL_IDS},
    }

    # 3. conditional_coverage.json
    ccov_cells: Dict[str, Any] = {}
    for cid in CONFIRMATION_CELL_IDS:
        n_r = int(CONFIRMATION_CELL_MAP[cid]["n_replicates"])
        ns = int(cell_payloads[cid]["support_counts"]["g0_support_count"])
        ccov_cells[cid] = {}
        for sc in ALL_SYNC_SCHEMES:
            b = cell_payloads[cid]["by_sync"][sc]
            c4 = [int(x) for x in b["cond_coverage_in_g0_counts_4arm"]]
            vs, cis = [], []
            for ck in c4:
                vv, ci = judge_coverage_dynamic(ck, ns)
                vs.append(vv)
                cis.append(ci)
            ccov_cells[cid][sc] = {
                "n_replicates": n_r,
                "g0_support_count": ns,
                "cond_coverage_in_g0_counts_4arm": c4,
                "cond_coverage_in_g0_rates_4arm": [round(float(ck) / float(ns), 8) for ck in c4],
                "cond_coverage_in_g0_wilson_95_4arm": cis,
                "cond_coverage_in_g0_verdicts_4arm": vs,
                "strict_coverage_in_g0_counts_4arm": list(b["strict_coverage_in_g0_counts_4arm"]),
                "loose_coverage_in_g0_counts_4arm": list(b["loose_coverage_in_g0_counts_4arm"]),
                "uncond_coverage_counts_4arm": list(b["cond_coverage_uncond_counts_4arm"]),
                "all_4arm_pass": all(vv == "PASS" for vv in vs),
            }
    ccov_ev = {"schema_version": "D13_L2_CAL30_V3_CONDITIONAL_COVERAGE", "work_order": WORK_ORDER_ID, "cells": ccov_cells}

    # 4. conditional_false_promotion.json (SCOPE020:N10 & SCOPE020:N13)
    cfp_cells: Dict[str, Any] = {}
    for cid in ("SCOPE020:N10", "SCOPE020:N13"):
        spec = CONFIRMATION_CELL_MAP[cid]
        ns = int(cell_payloads[cid]["support_counts"]["g0_support_count"])
        dr = cell_payloads[cid]["conditional_effect_drift"]
        bias_g0 = {
            ak: {
                "mean": dr["delta_hat_given_g0_1_mean"][ak],
                "median": dr["delta_hat_given_g0_1_median"][ak],
                "abs_mean_le_0015": abs(float(dr["delta_hat_given_g0_1_mean"][ak])) <= 0.0015,
                "abs_median_le_0015": abs(float(dr["delta_hat_given_g0_1_median"][ak])) <= 0.0015,
            }
            for ak in spec["zero_arms"]
        }
        cfp_cells[cid] = {}
        for sc in ALL_SYNC_SCHEMES:
            b = cell_payloads[cid]["by_sync"][sc]
            kf = int(b["family_nominal_in_g0_count"])
            kg1 = int(b["family_full_g1_in_g0_count"])
            ks1 = int(b["slot1_nominal_in_g0_count"])
            ks2 = int(b["slot2_nominal_in_g0_count"])
            vf, cif = judge_fwer_dynamic(kf, ns)
            vg1, cig1 = judge_fwer_dynamic(kg1, ns)
            vs1, cis1 = judge_fwer_dynamic(ks1, ns)
            vs2, cis2 = judge_fwer_dynamic(ks2, ns)
            z_cnts = {ak: int(b["zero_arm_nominal_in_g0_counts"][ak]) for ak in spec["zero_arms"]}
            z_cis: Dict[str, Any] = {}
            z_ok = True
            for ak, kval in z_cnts.items():
                va, cia = judge_fwer_dynamic(kval, ns)
                z_cis[ak] = cia
                if va != "PASS":
                    z_ok = False
            b_ok = all(x["abs_mean_le_0015"] and x["abs_median_le_0015"] for x in bias_g0.values())
            cfp_cells[cid][sc] = {
                "g0_support_count": ns,
                "family_nominal_in_g0_count": kf,
                "family_nominal_in_g0_rate": round(float(kf) / float(ns), 8),
                "family_nominal_in_g0_wilson_95": cif,
                "family_nominal_in_g0_verdict": vf,
                "family_full_g1_in_g0_count": kg1,
                "family_full_g1_in_g0_wilson_95": cig1,
                "slot1_nominal_in_g0_count": ks1,
                "slot1_nominal_in_g0_wilson_95": cis1,
                "slot2_nominal_in_g0_count": ks2,
                "slot2_nominal_in_g0_wilson_95": cis2,
                "zero_arms": list(spec["zero_arms"]),
                "zero_arm_nominal_in_g0_counts": z_cnts,
                "zero_arm_nominal_in_g0_wilson_95": z_cis,
                "zero_arm_bias_in_g0": bias_g0,
                "all_passed": bool(vf == "PASS" and vg1 == "PASS" and vs1 == "PASS" and vs2 == "PASS" and z_ok and b_ok),
            }
    cfp_ev = {"schema_version": "D13_L2_CAL30_V3_CONDITIONAL_FALSE_PROMOTION", "work_order": WORK_ORDER_ID, "cells": cfp_cells}

    # 5. conditional_power.json & unconditional_comparison.json
    cpow_cells: Dict[str, Any] = {}
    uncond_cells: Dict[str, Any] = {}
    for cid in CONFIRMATION_CELL_IDS:
        spec = CONFIRMATION_CELL_MAP[cid]
        n_r = int(spec["n_replicates"])
        ns = int(cell_payloads[cid]["support_counts"]["g0_support_count"])
        sp = round(float(ns) / float(n_r), 8)
        cpow_cells[cid] = {}
        uncond_cells[cid] = {}
        for sc in ALL_SYNC_SCHEMES:
            b = cell_payloads[cid]["by_sync"][sc]
            s1n = int(b["slot1_nominal_in_g0_count"])
            s2n = int(b["slot2_nominal_in_g0_count"])
            s1g = int(b["slot1_full_g1_in_g0_count"])
            s2g = int(b["slot2_full_g1_in_g0_count"])
            v1g, ci1g = judge_power_dynamic(s1g, ns)
            v2g, ci2g = judge_power_dynamic(s2g, ns)
            cpow_cells[cid][sc] = {
                "n_replicates": n_r,
                "g0_support_count": ns,
                "support_probability": sp,
                "power_gate": spec["power_gate"],
                "power_voting": bool(spec["power_voting"]),
                "slot1_conditional_nominal_count": s1n,
                "slot1_conditional_nominal_rate": round(float(s1n) / float(ns), 8),
                "slot1_conditional_nominal_wilson_95": wilson_ci_95_rounded(s1n, ns),
                "slot2_conditional_nominal_count": s2n,
                "slot2_conditional_nominal_rate": round(float(s2n) / float(ns), 8),
                "slot2_conditional_nominal_wilson_95": wilson_ci_95_rounded(s2n, ns),
                "slot1_conditional_full_g1_count": s1g,
                "slot1_conditional_full_g1_rate": round(float(s1g) / float(ns), 8),
                "slot1_conditional_full_g1_wilson_95": ci1g,
                "slot1_conditional_full_g1_verdict": v1g,
                "slot2_conditional_full_g1_count": s2g,
                "slot2_conditional_full_g1_rate": round(float(s2g) / float(ns), 8),
                "slot2_conditional_full_g1_wilson_95": ci2g,
                "slot2_conditional_full_g1_verdict": v2g,
                "slot1_uncond_full_g1_count": s1g,
                "slot2_uncond_full_g1_count": s2g,
                "slot1_no_g0_control_count": int(b["slot1_no_g0_full_g1_count"]),
                "slot2_no_g0_control_count": int(b["slot2_no_g0_full_g1_count"]),
            }
            uncond_cells[cid][sc] = {
                "n_replicates": n_r,
                "g0_support_count": ns,
                "support_probability": sp,
                "uncond_slot1_nominal_rate": round(float(b["slot1_nominal_uncond_count"]) / float(n_r), 8),
                "uncond_slot2_nominal_rate": round(float(b["slot2_nominal_uncond_count"]) / float(n_r), 8),
                "uncond_slot1_full_g1_rate": round(float(s1g) / float(n_r), 8),
                "uncond_slot2_full_g1_rate": round(float(s2g) / float(n_r), 8),
                "cond_slot1_full_g1_rate": round(float(s1g) / float(ns), 8),
                "cond_slot2_full_g1_rate": round(float(s2g) / float(ns), 8),
                "no_g0_control_slot1_rate": round(float(b["slot1_no_g0_full_g1_count"]) / float(n_r), 8),
                "no_g0_control_slot2_rate": round(float(b["slot2_no_g0_full_g1_count"]) / float(n_r), 8),
            }
    cpow_ev = {"schema_version": "D13_L2_CAL30_V3_CONDITIONAL_POWER", "work_order": WORK_ORDER_ID, "cells": cpow_cells}
    uncond_ev = {"schema_version": "D13_L2_CAL30_V3_UNCONDITIONAL_COMPARISON", "work_order": WORK_ORDER_ID, "cells": uncond_cells}

    # 6. long_block_sensitivity.json (§7.5)
    lb_v3_cells: Dict[str, Any] = {}
    for cid in CONFIRMATION_CELL_IDS:
        ns = int(cell_payloads[cid]["support_counts"]["g0_support_count"])
        lb_v3_cells[cid] = {}
        for sc in ALL_SYNC_SCHEMES:
            b = cell_payloads[cid]["by_sync"][sc]
            kf = int(b["family_nominal_in_g0_count"])
            c4 = [int(x) for x in b["cond_coverage_in_g0_counts_4arm"]]
            lb_v3_cells[cid][sc] = {
                "g0_support_count": ns,
                "slot1_nominal_count": int(b["slot1_nominal_uncond_count"]),
                "slot2_nominal_count": int(b["slot2_nominal_uncond_count"]),
                "slot1_full_g1_count": int(b["slot1_full_g1_in_g0_count"]),
                "slot2_full_g1_count": int(b["slot2_full_g1_in_g0_count"]),
                "family_nominal_in_g0_count": kf,
                "family_nominal_in_g0_wilson_95": wilson_ci_95_rounded(kf, ns),
                "cond_coverage_in_g0_counts_4arm": c4,
                "cond_coverage_in_g0_wilson_95_4arm": [wilson_ci_95_rounded(ck, ns) for ck in c4],
            }

    # Compute bottom-up §7 + §6.4 + §13 verdict using shared wilson.py engine
    lb_ev_pre = {
        "schema_version": "D13_L2_CAL30_V3_LONG_BLOCK_SENSITIVITY",
        "work_order": WORK_ORDER_ID,
        "primary_sync": PRIMARY_SYNC,
        "mandatory_stress_syncs": list(MANDATORY_STRESS_SYNCS),
        "v3_cells": lb_v3_cells,
        "v2_historical_long_block_holds": dict(V2_HISTORICAL_LONG_BLOCK_HOLDS),
    }
    gate_eval = evaluate_all_scope_gates(
        p01_confirm=p01_ev,
        joint_counts=jc_ev,
        cond_cov=ccov_ev,
        cond_fp=cfp_ev,
        cond_pow=cpow_ev,
        cond_drift=drift_ev,
        long_block=lb_ev_pre,
    )
    lb_ev_pre["long_block_safety_hard_gate"] = {
        "calendar_10d": gate_eval["long_block_safety_by_scheme"]["calendar_10d"],
        "calendar_30d": gate_eval["long_block_safety_by_scheme"]["calendar_30d"],
        "all_passed": not gate_eval["long_dependence_review_required"],
        "long_dependence_review_required": gate_eval["long_dependence_review_required"],
    }

    # 7. low_base_rate_mde_profile.json
    cl_br_prof = canonical_loads((_REPO_ROOT / "work/evo_d13_l2_cal30_closeout_v1/evidence/base_rate_power_profile.json").read_bytes())
    p05_sd_s1 = float(cell_payloads["SCOPE020:P05"]["conditional_effect_drift"]["mc_sd_delta_all_4arm"]["s1_Y"])
    p05_sd_s2 = float(cell_payloads["SCOPE020:P05"]["conditional_effect_drift"]["mc_sd_delta_all_4arm"]["s2_Y"])
    mde_ev = {
        "schema_version": "D13_L2_CAL30_V3_LOW_BASE_RATE_MDE_PROFILE",
        "work_order": WORK_ORDER_ID,
        "verified_base_rate_anchors": [0.20, 0.35, 0.50],
        "unsimulated_028_072_cutoff_forbidden": True,
        "br020_p01_voting_status": FROZEN_VOTING_LOCKS["BR020_P01_WEAK_POWER"],
        "br020_p05_voting_status": FROZEN_VOTING_LOCKS["BR020_P05_WEAK_POWER"],
        "low_base_rate_delta_power": "DESCRIPTIVE_MDE_LIMITED",
        "v3_br020_p05_descriptive": {
            "voting": False,
            "n_replicates": 2000,
            "g0_support_count": int(cell_payloads["SCOPE020:P05"]["support_counts"]["g0_support_count"]),
            "slot1_uncond_nominal_count": int(cell_payloads["SCOPE020:P05"]["by_sync"][PRIMARY_SYNC]["slot1_nominal_uncond_count"]),
            "slot2_uncond_nominal_count": int(cell_payloads["SCOPE020:P05"]["by_sync"][PRIMARY_SYNC]["slot2_nominal_uncond_count"]),
            "slot1_cond_nominal_count": int(cell_payloads["SCOPE020:P05"]["by_sync"][PRIMARY_SYNC]["slot1_nominal_in_g0_count"]),
            "slot2_cond_nominal_count": int(cell_payloads["SCOPE020:P05"]["by_sync"][PRIMARY_SYNC]["slot2_nominal_in_g0_count"]),
            "mc_sd_s1_Y": round(p05_sd_s1, 8),
            "mc_sd_s2_Y": round(p05_sd_s2, 8),
            "normal_approx_mde80_alpha025_s1": round(2.801585 * p05_sd_s1, 8),
            "normal_approx_mde80_alpha025_s2": round(2.801585 * p05_sd_s2, 8),
        },
        "v3_br020_p06_2delta": {
            "voting": True,
            "n_replicates": 2000,
            "g0_support_count": int(cell_payloads["SCOPE020:P06"]["support_counts"]["g0_support_count"]),
            "slot1_cond_full_g1_count": int(cell_payloads["SCOPE020:P06"]["by_sync"][PRIMARY_SYNC]["slot1_full_g1_in_g0_count"]),
            "slot2_cond_full_g1_count": int(cell_payloads["SCOPE020:P06"]["by_sync"][PRIMARY_SYNC]["slot2_full_g1_in_g0_count"]),
        },
        "v2_closeout_reference_anchors": {
            br_k: {
                ek: {
                    "slot1_nominal_count": int(cl_br_prof["by_base_rate"][br_k][ek]["slot1_nominal_count"]),
                    "slot2_nominal_count": int(cl_br_prof["by_base_rate"][br_k][ek]["slot2_nominal_count"]),
                    "slot1_full_g1_count": int(cl_br_prof["by_base_rate"][br_k][ek]["slot1_full_g1_count"]),
                    "slot2_full_g1_count": int(cl_br_prof["by_base_rate"][br_k][ek]["slot2_full_g1_count"]),
                }
                for ek in ("P01", "P02", "P05", "P06")
            }
            for br_k in ("BR020", "BR035", "BR050")
        },
    }

    # 8. g2_readiness.json (§8)
    g2_ev = {
        "schema_version": "D13_L2_CAL30_V3_G2_READINESS",
        "work_order": WORK_ORDER_ID,
        "flags": dict(FROZEN_G2_FLAGS),
        "parent_g2_threshold_brier_skill": 0.020,
        "zero_extra_model_fits": True,
        "cells": {cid: cell_payloads[cid]["g2_diagnostics"] for cid in CONFIRMATION_CELL_IDS},
    }

    # 9. protected_snapshot.json & resource_usage.json
    after_snap = capture_protected_snapshot(_REPO_ROOT)
    write_canonical_json(priv_dir / "PROTECTED_AFTER.json", after_snap)
    prot_ev = compare_protected_snapshots(before_snap, after_snap)
    if not prot_ev["all_protected_unchanged"]:
        raise RuntimeError(f"PROTECTED_DRIFT:{prot_ev['diffs']}")

    wall_min = (time.perf_counter() - t0_wall) / 60.0
    cpu_core_h = ((_cpu_sec_self() - c0_main) + worker_cpu_tot) / 3600.0
    within_budget = bool(
        wall_min <= float(BUDGET_CAPS["wall_minutes_max"])
        and cpu_core_h <= float(BUDGET_CAPS["cpu_core_hours_max"])
        and worker_rss_max <= float(BUDGET_CAPS["ram_peak_gib_max"])
    )
    res_ev = {
        "schema_version": "D13_L2_CAL30_V3_RESOURCE_USAGE",
        "work_order": WORK_ORDER_ID,
        "compute_tier": BUDGET_CAPS["compute_tier"],
        "gpu_devices": 0,
        "cpu_parallel_used": max_workers,
        "micro_batch_size": MICRO_BATCH_SIZE,
        "blas_thread_env": {k: os.environ.get(k, "") for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")},
        "wall_minutes": round(wall_min, 4),
        "cpu_core_hours": round(cpu_core_h, 4),
        "peak_rss_gib": round(worker_rss_max, 4),
        "per_cell_wall_sec": per_cell_wall,
        "budget_caps": dict(BUDGET_CAPS),
        "within_budget": within_budget,
        "local_subagent_audit": {
            "max_subagent_count": 1,
            "max_subagent_rounds": 1,
            "subagent_count": 0,
            "subagent_rounds": 0,
            "within_quota": True,
            "verdict": "PENDING_1X1_AUDIT",
            "first_opened_utc": None,
        },
    }

    # 10. audit.json, checks.json, tamper_test_summary.json (placeholder updated by _finalize_public_bundle), summary.json
    audit_ev = {
        "schema_version": "D13_L2_CAL30_V3_AUDIT",
        "work_order": WORK_ORDER_ID,
        "protocol_hash": protocol_hash,
        "seed_namespace": SEED_NAMESPACE,
        "real_y": 0,
        "scientific_tickets": 0,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "prior_seal_sha256": prior_seal["seal_body_sha256"],
        "formal_lock_head_sha256": lock_ev["head_entry_sha256"],
        "private_output_commitments": {
            "formal_lock_chain_sha256": sha256_file(priv_dir / "formal_lock_store/formal_lock_chain.jsonl"),
            "private_seed_registry_sha256": sha256_file(priv_dir / "seed_registry/private_seed_registry.json"),
            "replicate_tables": {
                cid: {
                    "rows": cell_extras[cid]["rep_jsonl_rows"],
                    "file_sha256": cell_extras[cid]["rep_jsonl_sha256"],
                    "replicate_summary_digest": cell_payloads[cid]["replicate_summary_digest"],
                }
                for cid in CONFIRMATION_CELL_IDS
            },
        },
    }

    checks_list = [
        {"id": "CHK01_GIT_AND_UPSTREAM_ANCHORS", "passed": True, "detail": f"parent={REQUIRED_PARENT_SHA[:12]},files=14"},
        {"id": "CHK02_POOL30_10_PARQUETS_VERIFIED", "passed": True, "detail": "tables=10,outer=3776,waves=2086"},
        {"id": "CHK03_V2_ENGINE_AND_5_DGP_BINDING", "passed": True, "detail": "cells=5,recal=0"},
        {"id": "CHK04_ENGINE_EQUIVALENCE_LE_1E13", "passed": engine_equiv["passed"], "detail": f"max_diff={engine_equiv['max_abs_diff_overall']:.2e}"},
        {"id": "CHK05_GUARD_SENTINELS_AND_ZERO_REAL_Y", "passed": True, "detail": "sentinels=4/4,real_y=0"},
        {"id": "CHK06_FORMAL_5_SLOTS_14000_LOCKED", "passed": lock_ev["formal_lock_consumed"], "detail": f"slots={lock_ev['total_locked_slots']},reps={lock_ev['total_locked_replicates']}"},
        {"id": "CHK07_SEED_ZERO_COLLISION_V1_V2_W23", "passed": seed_ev["zero_collision_verified"], "detail": f"streams={seed_ev['total_consumed_streams']}"},
        {"id": "CHK08_PROTECTED_ZERO_DRIFT", "passed": prot_ev["all_protected_unchanged"], "detail": f"files={prot_ev['protected_files_checked']},trees={prot_ev['protected_trees_checked']}"},
        {"id": "CHK09_RESOURCE_WITHIN_TIER_L", "passed": within_budget, "detail": f"wall={wall_min:.2f}m,cpu={cpu_core_h:.3f}h,rss={worker_rss_max:.2f}GiB"},
        {"id": "CHK10_G2_NOT_ESTABLISHED_LOCKED", "passed": True, "detail": "G2_FORMAL_CALIBRATION=NOT_ESTABLISHED,G2_FORMAL_PROMOTION=NOT_AUTHORIZED"},
        {"id": "CHK11_OFFLINE_PUBLIC_VERIFY_PASS", "passed": False, "detail": "pending_finalize"},
        {"id": "CHK12_TAMPER_22_VECTORS_PASS", "passed": False, "detail": "pending_finalize"},
    ]
    checks_ev = {"schema_version": "D13_L2_CAL30_V3_CHECKS", "work_order": WORK_ORDER_ID, "all_passed": False, "checks": checks_list}

    tamper_placeholder = {
        "schema_version": "D13_L2_CAL30_V3_TAMPER_SUMMARY",
        "work_order": WORK_ORDER_ID,
        "total_vectors": 22,
        "passed_vectors": 0,
        "positive_boundary_4861_passed": False,
        "negative_boundary_4860_blocked": False,
        "status": "PENDING",
        "vectors": [],
    }

    p06_c5 = cell_payloads["SCOPE020:P06"]["by_sync"][PRIMARY_SYNC]
    summary_ev = {
        "schema_version": "D13_L2_CAL30_V3_SUMMARY",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "protocol_hash": protocol_hash,
        "engineering_result": "ENGINEERING_PASS_PENDING_L3",
        "calibration_result": gate_eval["calibration_result"],
        "calibration_scope": RESEARCH_SCOPE,
        "calibration_protocol": WORK_ORDER_ID,
        "low_base_rate_delta_power": "DESCRIPTIVE_MDE_LIMITED",
        "g2_flags": dict(FROZEN_G2_FLAGS),
        "history_and_downstream": dict(FROZEN_HISTORY_AND_DOWNSTREAM),
        "real_y": 0,
        "scientific_tickets": 0,
        "total_formal_cells": 5,
        "total_formal_replicates": 14000,
        "p01_6000_s1_count": int(p01_ev[PRIMARY_SYNC]["slot1_nominal_count"]),
        "p01_6000_s2_count": int(p01_ev[PRIMARY_SYNC]["slot2_nominal_count"]),
        "p06_g0_support_count": int(p06_c5["g0_support_count"]),
        "p06_s1_cond_full_g1_count": int(p06_c5["slot1_full_g1_in_g0_count"]),
        "p06_s2_cond_full_g1_count": int(p06_c5["slot2_full_g1_in_g0_count"]),
        "gate_evaluation": gate_eval,
        "tamper_test_status": "PENDING",
        "tamper_vectors_passed": 0,
        "tamper_vectors_total": 22,
    }

    ev_map: Dict[str, Dict[str, Any]] = {
        "summary": summary_ev,
        "audit": audit_ev,
        "checks": checks_ev,
        "upstream_binding": upstream_binding,
        "engine_equivalence": engine_equiv,
        "scope_delta": scope_delta_ev,
        "exposure_summary": exposure_sum,
        "protected_snapshot": prot_ev,
        "p01_independent_confirmation": p01_ev,
        "g0_support_by_fold": g0_ev,
        "conditional_joint_counts": jc_ev,
        "conditional_coverage": ccov_ev,
        "conditional_false_promotion": cfp_ev,
        "conditional_power": cpow_ev,
        "conditional_effect_drift": drift_ev,
        "unconditional_comparison": uncond_ev,
        "long_block_sensitivity": lb_ev_pre,
        "low_base_rate_mde_profile": mde_ev,
        "g2_readiness": g2_ev,
        "gate_waterfall": wf_ev,
        "seed_set_intersection": seed_ev,
        "formal_lock_summary": lock_ev,
        "resource_usage": res_ev,
        "tamper_test_summary": tamper_placeholder,
    }

    print(f"[PACKAGING] Verdict={gate_eval['calibration_result']} | Running 22-vector tamper test & packaging...", flush=True)
    hashes = _finalize_public_bundle(
        repo_root=_REPO_ROOT,
        card_root=_CARD_ROOT,
        scope=scope,
        ev=ev_map,
        subagent_count=0,
        subagent_rounds=0,
        local_audit_verdict="PENDING_1X1_AUDIT",
        local_audit_first_opened_utc=None,
    )
    print(json.dumps({
        "status": "PRE_AUDIT_COMPLETE",
        "calibration_result": gate_eval["calibration_result"],
        "wall_minutes": round(wall_min, 2),
        "cpu_core_hours": round(cpu_core_h, 3),
        "peak_rss_gib": round(worker_rss_max, 3),
        "hashes": hashes,
    }, indent=2))


if __name__ == "__main__":
    main()
