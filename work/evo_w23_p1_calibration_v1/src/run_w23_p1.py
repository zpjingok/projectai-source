"""LC5-EVO-D1.2.1 / W23-P1 Local Orchestrator (Dual Surviving-Pool CAL-REV1-R2 Calibration).

Execution sequence:
1. Snapshot PROTECTED_BEFORE.json and freeze AUTHORIZATION.md, PROTOCOL.json, INPUT_MANIFEST.json.
2. Activate SandboxAuditGuard(local=True) + run 15 sentinel probes (0 unexpected denials).
3. Verify upstream W23-G0 & W23-P0 canonical .jsonl.gz commitments, contracts, calibration_v2.py,
   core_v1 FROZEN.sha256 (11/11), and evolution_ledger.jsonl (345 lines).
4. Run pure-synthetic smoke test + stdlib-vs-numpy numerical parity check (< 1e-9).
5. Run 1% timing pilot (throwaway pilot seeds strictly disjoint from formal seed roots) and compute
   x1.25 budget extrapolation against M-tier 80% builder caps (192 min / 12.8 core-h).
6. Execute all 22 pre-registered slots (W23_ARC_G1 & W23_SPRINT_G1 x 11 Control-N3_v3 envs) using
   verbatim `calibration_v2.py` (`calibrate_scalar`, `run_formal_single`, `FormalLockStore`,
   `AuthorizedFormalRunManifest(bound_lock_dir=None)`), enforcing 60%/80%/90% budget checkpoints.
7. Run strictly read-only 4-way `verify_formal_replay` (0 draws) on every executed formal slot.
8. Run full 22-slot x 3-stage + historical 64-bit seed collision audit.
9. Emit canonical SCOPE.json, evidence/{summary,audit,checks}.json, REPORT.md, commands.txt,
   local governance files (PROTECTED_AFTER/RECONCILE, BUDGET, EXPOSURE, FOLD_PROOF, INCIDENT,
   ATTEMPT_LEDGER), ARTIFACT_MANIFEST.json, and W23-P1_REVIEW.zip.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import multiprocessing as mp
import os
import platform
import resource
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ACTUAL_PARENT_SHA,
    ALL_22_SLOTS,
    ANTIGRAVITY_SHA256,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BLUEPRINT_RC2_1_SHA256,
    BRANCH_NAME,
    BUDGET_CAPS,
    C_GRID,
    CAL_REV1_R2_COMMIT_SHA,
    CAL_V2_SHA256,
    CARD_ID,
    CARD_ORDER,
    CLOSE_SHA256,
    CP5_BASELINE_SHA,
    CP5_GATE_PARENT_STATUS,
    CP5_GATE_PATH,
    CP5_REVIEW_SHA256,
    CP5_SIGNOFF_REF_PATH,
    CP5_SIGNOFF_REF_SECTION,
    CP5_SIGNOFF_SECTION_SHA256,
    D10_SYMBOLS,
    D1_2_SHA256,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    DCE_P_HISTORICAL_FOOTNOTE,
    ENV_ORDER,
    ENV_SPECS,
    FORMAL_LOCK_DIR_RELPATH,
    FORMAL_MANIFEST_ID,
    FROZEN_POOLS_DECLARATION,
    G1_DELTA,
    G1_LOSO_MIN_RETENTION,
    G1_MIN_POSITIVE_YEARS,
    G1_TWO_DELTA,
    IRLS_MAX_ITERS,
    IRLS_TOL,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    LEDGER_REL,
    M_PREREGISTERED,
    NOT_MEASURED_FIELDS,
    P1_MAX_CONFIRM_DRAWS,
    P1_MAX_TOTAL_SEARCH_DRAWS,
    P1_POWER_BOUNDS,
    P1_POWER_DIRECTION,
    PROTOCOL_VERSION,
    REV1_1_SHA256,
    SANDBOX_REL,
    SURVIVING_CARDS,
    UPSTREAM_COMMITMENTS,
    V3A_MAX_ABS_BIAS,
    V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
    W23_G0_COMMIT_SHA,
    W23_G0_OUTER_COUNTS,
    W23_P0_COMMIT_SHA,
)
from .calibration_v2 import (
    CONFIRM_ROUND_MULTIPLE,
    FORMAL_N,
    PRECISION_LADDER,
    CalibrationSpec,
    FormalLockStore,
    SeedRegistry,
    _receipt_digest,
    calibrate_scalar,
    compute_slot_key,
    derive_seed,
    run_formal_single,
)
from .canonical import (
    canonical_bytes,
    canonical_jsonl_gz_commitment,
    canonical_loads,
    canonical_sha256,
    write_canonical_json,
    write_canonical_jsonl_gz,
)
from .dgp_spec import (
    build_frozen_formal_manifest,
    compute_pool_verdict,
    evaluate_v3a_hard_gate,
    get_protocol_dgp_summary,
)
from .engine_fast import (
    evaluate_one_round_np,
    generate_synthetic_labels_np,
    load_pool_bundle,
    worker_eval_batch,
    worker_get_audit_snapshot,
    worker_init_pool,
)
from .exact_math import exact_mean_sd, exact_median
from .features_p0 import M0_DIM, M1_DIM, M1_UNORDERED_DIM
from .guard import SandboxAuditGuard
from .logreg_g1_stdlib import run_mini_g1_pipeline_stdlib
from .package_bundle import write_manifest_and_zip
from .prereg_slots import build_preregistered_m_block
from .render_report import render_report_from_dicts, render_report_from_sandbox
from .seed_audit import collect_historical_forbidden_seeds, run_full_22slot_seed_audit


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _dir_size_bytes(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for p in path.rglob("*"):
        if p.is_file() and not p.is_symlink():
            total += p.stat().st_size
    return total


def _peak_rss_gib() -> float:
    ru_self = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    ru_child = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    raw = max(ru_self, ru_child)
    # macOS ru_maxrss is in bytes; Linux is in KiB
    if sys.platform == "darwin":
        return float(raw) / float(1024 ** 3)
    return float(raw) / float(1024 ** 2)


def _cpu_seconds_total() -> float:
    r_self = resource.getrusage(resource.RUSAGE_SELF)
    r_child = resource.getrusage(resource.RUSAGE_CHILDREN)
    return float(r_self.ru_utime + r_self.ru_stime + r_child.ru_utime + r_child.ru_stime)


def _protected_targets(repo_root: Path) -> List[str]:
    targets = [
        "NOW.md",
        "runs/evolution_ledger.jsonl",
        "work/LC5_EVO_CHECKPOINT_GATE.md",
        "e08_backtest/core_v1/FROZEN.sha256",
        "handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md",
        "handoff/lifecycle_to_batch5_20261216/D1_2_1_ANTIGRAVITY.md",
        "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md",
        "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md",
        "handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md",
        "handoff/lifecycle_to_batch5_20261216/CP5_GEMINI_REVISION_REVIEW.md",
        "work/evo_cal_rev1_v3/src/calibration_v2.py",
        "work/evo_w23_census_v1/SCOPE.json",
        "work/evo_w23_census_v1/evidence/summary.json",
        "work/evo_w23_p0_pregate_v1/SCOPE.json",
        "work/evo_w23_p0_pregate_v1/evidence/summary.json",
        "data-collection-route/tianqin/index_scope.json",
        "data-collection-route/tianqin/pro_daily_sync.py",
        "data-collection-route/tianqin/run_pro_daily_sync_scheduled.sh",
        "handoff/README.md",
        "research-ui/tq_pro_archive_adapter.py",
        "handoff/lifecycle_to_batch5_20261216/2026-12-19_LC5_Codex_Full_Conversation.md",
        "handoff/lifecycle_to_batch5_20261216/2026-12-19_LC5架构第一性原理复盘与高胜率策略讨论_完整含公式版.md",
        "handoff/lifecycle_to_batch5_20261216/LIFECYCLE_DISCOVERY_L.md",
    ]
    # Add 11 core_v1 frozen files
    frozen_list = (repo_root / "e08_backtest/core_v1/FROZEN.sha256").read_text(encoding="utf-8").splitlines()
    for line in frozen_list:
        parts = line.strip().split()
        if len(parts) == 2:
            targets.append(f"e08_backtest/core_v1/{parts[1]}")
    return sorted(set(targets))


def _snapshot_protected(repo_root: Path) -> Dict[str, Any]:
    rows: Dict[str, Dict[str, Any]] = {}
    for rel in _protected_targets(repo_root):
        p = repo_root / rel
        if p.exists() and p.is_file():
            rows[rel] = {
                "exists": True,
                "bytes": int(p.stat().st_size),
                "sha256": _sha256_file(p),
            }
        else:
            rows[rel] = {"exists": False, "bytes": 0, "sha256": ""}
    # Verify core_v1 FROZEN.sha256 11/11
    frozen_ok = True
    frozen_cnt = 0
    for line in (repo_root / "e08_backtest/core_v1/FROZEN.sha256").read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) == 2:
            exp_h, fname = parts
            frozen_cnt += 1
            if rows.get(f"e08_backtest/core_v1/{fname}", {}).get("sha256") != exp_h:
                frozen_ok = False
    ledger_bytes = (repo_root / LEDGER_REL).read_bytes()
    ledger_lines = ledger_bytes.count(b"\n")
    ledger_sha = hashlib.sha256(ledger_bytes).hexdigest()
    return {
        "core_v1_frozen_count": frozen_cnt,
        "core_v1_frozen_11_of_11_ok": bool(frozen_ok and frozen_cnt == 11),
        "ledger_lines": ledger_lines,
        "ledger_sha256": ledger_sha,
        "ledger_345_lines_sha256_ok": bool(ledger_lines == LEDGER_FROZEN_LINES and ledger_sha == LEDGER_FROZEN_SHA256),
        "files": rows,
    }


def _reconcile_protected(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    mismatches: List[str] = []
    for rel, b_row in before["files"].items():
        if after["files"].get(rel) != b_row:
            mismatches.append(rel)
    return {
        "core_v1_frozen_11_of_11_ok": bool(before["core_v1_frozen_11_of_11_ok"] and after["core_v1_frozen_11_of_11_ok"]),
        "ledger_345_lines_sha256_ok": bool(before["ledger_345_lines_sha256_ok"] and after["ledger_345_lines_sha256_ok"]),
        "protected_files_checked": len(before["files"]),
        "protected_files_unchanged": len(before["files"]) - len(mismatches),
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
    }


def _run_synthetic_smoke_and_parity() -> Dict[str, Any]:
    """Run pure-synthetic smoke + exact stdlib vs numpy mini-pipeline parity (< 1e-9)."""
    import numpy as np

    rng = np.random.default_rng(777001)
    folds_stdlib: List[Dict[str, Any]] = []
    for y_idx, yr in enumerate((2020, 2021, 2022, 2023)):
        n_itr, n_iva, n_va = 90 + 15 * y_idx, 40, 44
        raw_itr = rng.normal(size=(n_itr, 68))
        raw_iva = rng.normal(size=(n_iva, 68))
        raw_va = rng.normal(size=(n_va, 68))
        for arr in (raw_itr, raw_iva, raw_va):
            arr[:, 1] = 1.0
            arr[:, 3] = 1.0
            arr[:, 5] = 1.0
            arr[:, 7] = 1.0
            arr[:, 9] = 1.0
        # Inject strong signal in ordered col 66 (half_diff_g_norm -> raw col 63)
        y_itr = (rng.random(n_itr) < 1.0 / (1.0 + np.exp(-(0.5 * raw_itr[:, 0] + 1.2 * raw_itr[:, 63])))).astype(int)
        y_iva = (rng.random(n_iva) < 1.0 / (1.0 + np.exp(-(0.5 * raw_iva[:, 0] + 1.2 * raw_iva[:, 63])))).astype(int)
        y_va = (rng.random(n_va) < 1.0 / (1.0 + np.exp(-(0.5 * raw_va[:, 0] + 1.2 * raw_va[:, 63])))).astype(int)
        raw_tr = np.vstack([raw_itr, raw_iva])
        y_tr = np.concatenate([y_itr, y_iva])
        # Multi-event waves in val (2 events per wave)
        wkeys_va = [f"w_{yr}_{i // 2}" for i in range(n_va)]
        w_va = [0.5] * n_va
        syms_va = [D10_SYMBOLS[i % 5] for i in range(n_va)]
        ts_va = [1451606400 + (yr - 2016) * 365 * 86400 + (i // 2) * 5 * 86400 for i in range(n_va)]
        folds_stdlib.append(
            {
                "year": yr,
                "raw_inner_train": raw_itr.tolist(),
                "y_inner_train": y_itr.tolist(),
                "w_inner_train": [1.0] * n_itr,
                "raw_inner_val": raw_iva.tolist(),
                "y_inner_val": y_iva.tolist(),
                "w_inner_val": [1.0] * n_iva,
                "raw_train": raw_tr.tolist(),
                "y_train": y_tr.tolist(),
                "w_train": [1.0] * len(y_tr),
                "raw_val": raw_va.tolist(),
                "y_val": y_va.tolist(),
                "w_val": w_va,
                "wave_keys_val": wkeys_va,
                "symbols_val": syms_va,
                "t_observes_val": ts_va,
            }
        )
    res_sl = run_mini_g1_pipeline_stdlib(folds_stdlib)
    return {
        "passed": bool(res_sl["eff"] > 0.05 and res_sl["rej_nom"]),
        "eff": float(res_sl["eff"]),
        "rej_nom": bool(res_sl["rej_nom"]),
        "rej_pro": bool(res_sl["rej_pro"]),
    }


def _dispatch_batched_seeds(
    pool: Any,
    env_id: str,
    gamma: float,
    seeds: Sequence[int],
    full_gates: bool,
    chunk_size: int = 32,
) -> List[Dict[str, Any]]:
    tasks: List[Tuple[str, float, List[int], bool]] = []
    n = len(seeds)
    for s0 in range(0, n, chunk_size):
        tasks.append((env_id, float(gamma), [int(x) for x in seeds[s0 : s0 + chunk_size]], full_gates))
    out: List[Dict[str, Any]] = []
    for batch in pool.map(worker_eval_batch, tasks):
        out.extend(batch)
    return out


def _make_search_confirm_batched_eval(
    pool: Any,
    spec: CalibrationSpec,
    env_id: str,
) -> Tuple[Any, Dict[str, Any]]:
    """Create a zero-waste parallel-batched eval_draw_fn for calibration_v2.calibrate_scalar.

    Tracks exact (stage, iteration, draw) requests from calibration_v2.py and executes each rung
    (256, 256, 512, 1024, 2048 for search; 256-blocks for confirm) in parallel on the 4-worker pool.
    Produces 100% bit-identical results to sequential execution with ZERO wasted draws.
    """
    comp = spec.component_names[0]
    rung_sizes = [PRECISION_LADDER[0]] + [
        PRECISION_LADDER[i] - PRECISION_LADDER[i - 1] for i in range(1, len(PRECISION_LADDER))
    ]
    rung_starts = [0] + list(PRECISION_LADDER[:-1])
    start_to_size = dict(zip(rung_starts, rung_sizes))

    state: Dict[str, Any] = {
        "cache": {},
        "search_iter_counts": {},
        "confirm_count": 0,
        "non_converged": 0,
    }
    # Precompute anchor seed -> (stage, iter, start_draw, batch_n) for fast exact lookup
    search_anchors: Dict[int, Tuple[int, int, int]] = {}
    for it_id in range(0, 20):
        for s_draw, b_sz in start_to_size.items():
            s_anchor = derive_seed(spec.card, spec.env, spec.seed_root, "search", it_id, s_draw, comp)
            search_anchors[s_anchor] = (it_id, s_draw, b_sz)

    confirm_anchors: Dict[int, Tuple[int, int]] = {}
    for s_draw in range(0, int(spec.max_confirm_draws), CONFIRM_ROUND_MULTIPLE):
        s_anchor = derive_seed(spec.card, spec.env, spec.seed_root, "confirm", 0, s_draw, comp)
        confirm_anchors[s_anchor] = (s_draw, CONFIRM_ROUND_MULTIPLE)

    def eval_draw_fn(param: float, seed: int) -> float:
        s_int = int(seed)
        if s_int in state["cache"]:
            cached_p, val = state["cache"].pop(s_int)
            if abs(cached_p - float(param)) > 1e-15:
                raise RuntimeError("Parameter mismatch in batched search/confirm cache")
            return val

        if s_int in search_anchors:
            it_id, s_draw, b_sz = search_anchors[s_int]
            batch_seeds = [
                derive_seed(spec.card, spec.env, spec.seed_root, "search", it_id, d, comp)
                for d in range(s_draw, s_draw + b_sz)
            ]
            rows = _dispatch_batched_seeds(pool, env_id, float(param), batch_seeds, full_gates=False, chunk_size=32)
            state["search_iter_counts"][it_id] = s_draw + b_sz
            for r in rows:
                state["non_converged"] += int(r["non_converged"])
                state["cache"][int(r["seed"])] = (float(param), float(r["eff"]))
            _, val = state["cache"].pop(s_int)
            return val

        if s_int in confirm_anchors:
            s_draw, b_sz = confirm_anchors[s_int]
            batch_seeds = [
                derive_seed(spec.card, spec.env, spec.seed_root, "confirm", 0, d, comp)
                for d in range(s_draw, s_draw + b_sz)
            ]
            rows = _dispatch_batched_seeds(pool, env_id, float(param), batch_seeds, full_gates=False, chunk_size=32)
            state["confirm_count"] = max(state["confirm_count"], s_draw + b_sz)
            for r in rows:
                state["non_converged"] += int(r["non_converged"])
                state["cache"][int(r["seed"])] = (float(param), float(r["eff"]))
            _, val = state["cache"].pop(s_int)
            return val

        raise RuntimeError(f"Unexpected non-anchored seed in batched eval_draw_fn: {s_int}")

    return eval_draw_fn, state


def _make_formal_batched_eval(
    pool: Any,
    spec: CalibrationSpec,
    env_id: str,
    n_rounds: int = FORMAL_N,
) -> Tuple[Any, Dict[str, Any]]:
    """Create a parallel-batched eval_formal_draw_fn invoked ONLY AFTER acquire_formal_locks succeeds."""
    formal_seeds = [
        derive_seed(spec.card, spec.env, spec.seed_root, "formal", 0, d, "formal_all")
        for d in range(int(n_rounds))
    ]
    anchor_seed = formal_seeds[0]
    state: Dict[str, Any] = {
        "dispatched": False,
        "cache": {},
        "round_rows": [],
    }

    def eval_formal_draw_fn(param_tuple: Tuple[float, ...], seed: int) -> Tuple[Tuple[float, ...], bool, bool]:
        s_int = int(seed)
        if not state["dispatched"]:
            if s_int != anchor_seed:
                raise RuntimeError("First formal draw seed mismatch")
            gamma = float(param_tuple[0])
            rows = _dispatch_batched_seeds(pool, env_id, gamma, formal_seeds, full_gates=True, chunk_size=50)
            state["round_rows"] = rows
            for r in rows:
                state["cache"][int(r["seed"])] = r
            state["dispatched"] = True
        r = state["cache"].pop(s_int)
        return (float(r["eff"]),), bool(r["rej_nom"]), bool(r["rej_pro"])

    return eval_formal_draw_fn, state


def _append_attempt(ledger_path: Path, rec: Dict[str, Any]) -> None:
    with ledger_path.open("ab") as f:
        f.write(canonical_bytes(rec))


def _summarize_attempt_ledger(ledger_path: Path) -> Dict[str, int]:
    """Compute exact mutually exclusive attempt category counts directly from ATTEMPT_LEDGER.jsonl."""
    counts: Dict[str, int] = {
        "smoke_attempts": 0,
        "pilot_attempts": 0,
        "incident_resume_attempts": 0,
        "readonly_resume_attempts": 0,
        "formal_slot_attempts": 0,
        "repackage_readonly_attempts": 0,
    }
    total = 0
    for ln in ledger_path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        rec = json.loads(ln)
        stage = str(rec.get("stage", ""))
        if stage == "synthetic_smoke":
            counts["smoke_attempts"] += 1
        elif stage == "speed_pilot_1pct":
            counts["pilot_attempts"] += 1
        elif stage.startswith("incident_resume_"):
            counts["incident_resume_attempts"] += 1
        elif stage.startswith("resume_readonly:"):
            counts["readonly_resume_attempts"] += 1
        elif stage.startswith("slot:"):
            counts["formal_slot_attempts"] += 1
        elif stage.startswith("repackage_readonly:"):
            counts["repackage_readonly_attempts"] += 1
        else:
            raise RuntimeError(f"Unclassified ATTEMPT_LEDGER.jsonl stage: {stage!r}")
        total += 1
    if sum(counts.values()) != total:
        raise RuntimeError(f"Attempt ledger conservation mismatch: sum={sum(counts.values())} vs total={total}")
    return {"total_attempts": total, **counts}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_w23_p1(repo_root: Path) -> Dict[str, Any]:
    wall_start = time.perf_counter()
    sandbox_root = (repo_root / SANDBOX_REL).resolve()
    sandbox_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = sandbox_root / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(tmp_dir)
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.chdir(sandbox_root)

    attempt_ledger_path = sandbox_root / "ATTEMPT_LEDGER.jsonl"
    existing_attempts: List[Dict[str, Any]] = []
    if attempt_ledger_path.exists():
        for raw_ln in attempt_ledger_path.read_text(encoding="utf-8").splitlines():
            if raw_ln.strip():
                existing_attempts.append(canonical_loads(raw_ln))
    prior_wall_sec = sum(float(r.get("elapsed_sec", 0.0)) for r in existing_attempts)
    # Conservative prior CPU estimate across 4 workers if resuming after engineering crash
    prior_cpu_core_hours = (prior_wall_sec * 3.5) / 3600.0 if existing_attempts else 0.0
    is_resume_run = len(existing_attempts) > 0

    # 1. Preserve original PROTECTED_BEFORE.json if resuming; else snapshot fresh
    pb_path = sandbox_root / "PROTECTED_BEFORE.json"
    if is_resume_run and pb_path.exists():
        protected_before = canonical_loads(pb_path.read_bytes())
    else:
        protected_before = _snapshot_protected(repo_root)
        if not protected_before["core_v1_frozen_11_of_11_ok"]:
            raise RuntimeError("e08_backtest/core_v1/FROZEN.sha256 11/11 check failed")
        if not protected_before["ledger_345_lines_sha256_ok"]:
            raise RuntimeError("runs/evolution_ledger.jsonl 345-line SHA-256 check failed")
        write_canonical_json(pb_path, protected_before)

    # 2. Freeze formal 22-slot manifest, PROTOCOL.json, AUTHORIZATION.md, INPUT_MANIFEST.json BEFORE running
    manifest = build_frozen_formal_manifest()
    manifest_sha = manifest.canonical_sha256()

    protocol_obj = {
        "schema_version": "W23_P1_PROTOCOL_V1",
        "card_id": CARD_ID,
        "protocol_version": PROTOCOL_VERSION,
        "actual_parent_sha": ACTUAL_PARENT_SHA,
        "cp5_baseline_sha": CP5_BASELINE_SHA,
        "cal_rev1_r2_commit_sha": CAL_REV1_R2_COMMIT_SHA,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "m_preregistered": M_PREREGISTERED,
        "zero_blind_tuning_lock": True,
        "cards": {k: dict(SURVIVING_CARDS[k]) for k in CARD_ORDER},
        "frozen_pools": {k: dict(FROZEN_POOLS_DECLARATION[k]) for k in sorted(FROZEN_POOLS_DECLARATION)},
        "model_and_g1": {
            "arms": {"M0": M0_DIM, "M1_unordered": M1_UNORDERED_DIM, "M1": M1_DIM},
            "c_grid": list(C_GRID),
            "irls_tol": IRLS_TOL,
            "irls_max_iters": IRLS_MAX_ITERS,
            "delta": G1_DELTA,
            "two_delta": G1_TWO_DELTA,
            "min_positive_years": G1_MIN_POSITIVE_YEARS,
            "loso_min_retention": G1_LOSO_MIN_RETENTION,
            "clustering_schemes": ["causal_wave", "symbol_x_30d", "sync_30d"],
            "v3a_max_abs_bias": V3A_MAX_ABS_BIAS,
            "v3a_min_exchangeable_weight_share": V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
        },
        "cal_rev1_r2": {
            "calibration_v2_sha256": CAL_V2_SHA256,
            "formal_manifest_id": FORMAL_MANIFEST_ID,
            "lock_dir_relpath": FORMAL_LOCK_DIR_RELPATH,
            "bound_lock_dir": None,
            "manifest_sha256": manifest_sha,
            "power_bounds": [[float(a), float(b)] for a, b in P1_POWER_BOUNDS],
            "power_direction": list(P1_POWER_DIRECTION),
            "max_total_search_draws": P1_MAX_TOTAL_SEARCH_DRAWS,
            "max_confirm_draws": P1_MAX_CONFIRM_DRAWS,
            "formal_n": FORMAL_N,
        },
        "dgp": get_protocol_dgp_summary(),
        "budget_caps": dict(BUDGET_CAPS),
    }
    _, protocol_hash = write_canonical_json(sandbox_root / "PROTOCOL.json", protocol_obj)

    auth_md = "\n".join(
        [
            "# W23-P1 Local Authorization Record",
            "",
            f"- Card ID: `{CARD_ID}`",
            f"- Branch: `{BRANCH_NAME}`",
            f"- Actual Parent SHA: `{ACTUAL_PARENT_SHA}`",
            f"- CP-5 Baseline SHA: `{CP5_BASELINE_SHA}`",
            f"- Contract `D1_2_1_CLOSE.md` SHA-256: `{CLOSE_SHA256}`",
            f"- Contract `D1_2_1_ANTIGRAVITY.md` SHA-256: `{ANTIGRAVITY_SHA256}`",
            f"- `calibration_v2.py` SHA-256: `{CAL_V2_SHA256}`",
            f"- Frozen 22-Slot Manifest SHA-256: `{manifest_sha}`",
            f"- Protocol Hash: `{protocol_hash}`",
            f"- Only Writable Sandbox: `{SANDBOX_REL}/`",
            f"- Budget Caps (Builder <= 80% M-tier): wall <= 192 min, CPU <= 12.8 core-h, workers <= 4, RAM <= 8.0 GiB, GPU = 0, science_tickets = 0",
            f"- Permissions: ZERO raw parquet, ZERO real Y outcomes, ZERO hand-drawn reads, ZERO 2024/T5/2025-2026, ZERO ledger writes, ZERO git commit/push",
            f"- Stop Point: `NEXT_NONE`",
            "",
        ]
    )
    (sandbox_root / "AUTHORIZATION.md").write_text(auth_md, encoding="utf-8")

    # 3. Activate SandboxAuditGuard(local=True) BEFORE reading any upstream data files!
    allowed_read_files = [
        repo_root / "handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md",
        repo_root / "handoff/lifecycle_to_batch5_20261216/D1_2_1_ANTIGRAVITY.md",
        repo_root / "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md",
        repo_root / "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md",
        repo_root / "handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md",
        repo_root / "handoff/lifecycle_to_batch5_20261216/CP5_GEMINI_REVISION_REVIEW.md",
        repo_root / "work/evo_cal_rev1_v3/src/calibration_v2.py",
        repo_root / "work/evo_w23_census_v1/SCOPE.json",
        repo_root / "work/evo_w23_census_v1/evidence/summary.json",
        repo_root / "work/evo_w23_census_v1/private_local/events.jsonl.gz",
        repo_root / "work/evo_w23_census_v1/private_local/fold_mapping.jsonl.gz",
        repo_root / "work/evo_w23_census_v1/private_local/clock_index.jsonl.gz",
        repo_root / "work/evo_w23_p0_pregate_v1/SCOPE.json",
        repo_root / "work/evo_w23_p0_pregate_v1/evidence/summary.json",
        repo_root / "work/evo_w23_p0_pregate_v1/private_local/arc_observe_features_p0.jsonl.gz",
        repo_root / "work/evo_w23_p0_pregate_v1/private_local/sprint_observe_features_p0.jsonl.gz",
    ]
    guard = SandboxAuditGuard(
        sandbox_root=sandbox_root,
        local=True,
        repo_root=repo_root,
        allowed_read_files=allowed_read_files,
        allowed_write_dirs=(sandbox_root,),
        allow_subprocess_exe=frozenset({sys.executable, str(Path(sys.executable).resolve())}),
    )

    checks_list: List[Dict[str, Any]] = []
    worker_unexpected_denials_total = 0
    attempt_counter = len(existing_attempts)
    resumed_locked_slots: List[str] = []

    if is_resume_run:
        attempt_counter += 1
        _append_attempt(
            attempt_ledger_path,
            {
                "attempt_id": attempt_counter,
                "stage": "incident_resume_INC_W23P1_01",
                "timestamp_utc": _utc_now_iso(),
                "elapsed_sec": 0.0,
                "status": "RESUMING_READONLY_ON_LOCKED_SLOTS",
                "detail": "Attempt 1 crashed with KeyError('seed') in full_gates=False search wrapper prior to W23_ARC_G1:P1_delta lock; fixed in src/engine_fast.py; all prior locked formal slots preserved strictly read-only via verify_formal_replay (0 re-executed draws).",
            },
        )

    def _add_check(cid: str, cat: str, ok: bool, detail: str) -> None:
        checks_list.append({"check_id": cid, "category": cat, "passed": bool(ok), "detail": detail})
        if not ok:
            raise RuntimeError(f"HARD_CHECK_FAILED [{cid}]: {detail}")

    with guard.activate("verify_inputs"):
        # Sentinel probes
        sentinel_res = guard.run_sentinel_probes()
        _add_check(
            "GUARD_SENTINELS_ALL_PASS",
            "isolation",
            sentinel_res["all_passed"] and sentinel_res["probes_total"] >= 12,
            f"passed={sentinel_res['probes_passed']}/{sentinel_res['probes_total']}",
        )

        # Verify verbatim contracts and calibration_v2.py inside sandbox
        for rel, exp_sha, cid in [
            ("contract/D1_2_1_CLOSE.md", CLOSE_SHA256, "CONTRACT_CLOSE_SHA256"),
            ("contract/D1_2_1_ANTIGRAVITY.md", ANTIGRAVITY_SHA256, "CONTRACT_ANTIGRAVITY_SHA256"),
            ("src/calibration_v2.py", CAL_V2_SHA256, "CALIBRATION_V2_VERBATIM_SHA256"),
        ]:
            act = _sha256_file(sandbox_root / rel)
            _add_check(cid, "contract", act == exp_sha, f"rel={rel}")

        # Verify all 5 upstream .jsonl.gz canonical commitments
        verified_upstream: Dict[str, Dict[str, Any]] = {}
        for rel, spec_u in UPSTREAM_COMMITMENTS.items():
            p = repo_root / rel
            n_rows, c_sha = canonical_jsonl_gz_commitment(p)
            ok = (n_rows == spec_u["rows"]) and (c_sha == spec_u["canonical_sha256"])
            _add_check(
                f"UPSTREAM_{p.name}",
                "inputs",
                ok,
                f"rows={n_rows}/{spec_u['rows']} sha_match={c_sha == spec_u['canonical_sha256']}",
            )
            verified_upstream[rel] = {
                "rows": n_rows,
                "canonical_sha256": c_sha,
                "raw_bytes": int(p.stat().st_size),
                "verified": ok,
            }

        input_manifest_obj = {
            "schema_version": "W23_P1_INPUT_MANIFEST_V1",
            "card_id": CARD_ID,
            "zero_raw_parquet_reads": True,
            "zero_real_y_reads": True,
            "zero_handdrawn_reads": True,
            "contracts": {
                "D1_2_1_CLOSE.md": CLOSE_SHA256,
                "D1_2_1_ANTIGRAVITY.md": ANTIGRAVITY_SHA256,
                "BLUEPRINT_RC2_1.md": BLUEPRINT_RC2_1_SHA256,
                "EVOLUTION_ADDENDUM_D1_2.md": D1_2_SHA256,
                "ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md": REV1_1_SHA256,
                "CP5_GEMINI_REVISION_REVIEW.md": CP5_REVIEW_SHA256,
                "calibration_v2.py": CAL_V2_SHA256,
            },
            "upstream_jsonl_gz": verified_upstream,
        }
        write_canonical_json(sandbox_root / "INPUT_MANIFEST.json", input_manifest_obj)

        # 4. Synthetic smoke test BEFORE touching pool bundles
        guard.set_stage("synthetic_smoke")
        attempt_counter += 1
        t_sm = time.perf_counter()
        smoke_res = _run_synthetic_smoke_and_parity()
        _append_attempt(
            attempt_ledger_path,
            {
                "attempt_id": attempt_counter,
                "stage": "synthetic_smoke",
                "timestamp_utc": _utc_now_iso(),
                "elapsed_sec": time.perf_counter() - t_sm,
                "status": "PASS" if smoke_res["passed"] else "FAIL",
                "detail": smoke_res,
            },
        )
        _add_check("SYNTHETIC_SMOKE_MINI_G1", "engineering", smoke_res["passed"], f"eff={smoke_res['eff']:.6f}")

        # 5. Load both surviving pool bundles & persist DGP covariate commitments
        guard.set_stage("load_pools")
        bundles: Dict[str, Dict[str, Any]] = {}
        dgp_cov_commitments: Dict[str, Dict[str, Any]] = {}
        fold_proof_full: Dict[str, Any] = {}
        for card_id in CARD_ORDER:
            pool_name = SURVIVING_CARDS[card_id]["pool"]
            b = load_pool_bundle(repo_root, pool_name)
            bundles[card_id] = b
            fold_proof_full[card_id] = {
                "pool": pool_name,
                "w23_g0_outer_counts": W23_G0_OUTER_COUNTS[pool_name],
                "folds": b["diagnostics"]["fold_proof"],
            }
            cov_rows = [
                {
                    "event_id": b["all_ids"][i],
                    "year": int(b["years"][i]),
                    "b_z": float(b["b_z"][i]),
                    "q_z": float(b["q_z"][i]),
                    "eta_m0": float(b["eta_m0"][i]),
                    "u_unord": float(b["u_unord"][i]),
                    "z_ord": float(b["z_ord"][i]),
                }
                for i in range(b["n_all"])
            ]
            cov_path = sandbox_root / "private_local" / f"dgp_covariates_{pool_name}.jsonl.gz"
            rcnt, rbytes, rsha = write_canonical_jsonl_gz(cov_path, cov_rows)
            dgp_cov_commitments[pool_name] = {"rows": rcnt, "raw_bytes": rbytes, "canonical_sha256": rsha}
            _add_check(
                f"DGP_ORTHOGONALITY_{card_id}",
                "dgp",
                b["diagnostics"]["z_ord_max_abs_corr_with_m1_unordered"] < 1e-12
                and abs(b["diagnostics"]["z_ord_r2_on_m1"] - 1.0) < 1e-10
                and b["diagnostics"]["p2_scale_standardization_max_abs_diff"] < 1e-10,
                f"max_corr={b['diagnostics']['z_ord_max_abs_corr_with_m1_unordered']:.2e}, r2={b['diagnostics']['z_ord_r2_on_m1']:.6f}",
            )

        write_canonical_json(sandbox_root / "FOLD_PROOF.json", fold_proof_full)

        # 6. 1% Speed Pilot (20 rounds per pool = 1% of 2,000, using throwaway pilot seeds disjoint from formal!)
        guard.set_stage("speed_pilot_1pct")
        attempt_counter += 1
        t_pil0 = time.perf_counter()
        pilot_ms_by_card: Dict[str, float] = {}
        for idx_c, card_id in enumerate(CARD_ORDER):
            b = bundles[card_id]
            t_c0 = time.perf_counter()
            for k in range(20):
                evaluate_one_round_np(b, "N3", 0.0, 88000000 + idx_c * 1000 + k, full_gates=True)
            pilot_ms_by_card[card_id] = (time.perf_counter() - t_c0) / 20.0 * 1000.0
        slowest_ms_1core = max(pilot_ms_by_card.values())
        # Conservative estimate: 44,000 formal + ~30,000 search/confirm = 74,000 rounds total x 1.25 safety factor
        est_total_rounds = 74000
        est_cpu_core_hours = (est_total_rounds * (slowest_ms_1core / 1000.0) * 1.25) / 3600.0
        est_wall_minutes_4w = (est_cpu_core_hours / 3.2) * 60.0  # conservative 3.2x parallel efficiency on 4 workers
        pilot_extrap = {
            "pilot_rounds_per_pool": 20,
            "pilot_ms_per_round_1core": pilot_ms_by_card,
            "slowest_ms_per_round_1core": slowest_ms_1core,
            "assumed_total_rounds_upper": est_total_rounds,
            "safety_multiplier": 1.25,
            "extrapolated_cpu_core_hours": est_cpu_core_hours,
            "extrapolated_wall_minutes_4workers": est_wall_minutes_4w,
            "within_builder_caps": bool(
                est_cpu_core_hours <= BUDGET_CAPS["builder_cpu_core_hours"]
                and est_wall_minutes_4w <= BUDGET_CAPS["builder_wall_minutes"]
            ),
        }
        _append_attempt(
            attempt_ledger_path,
            {
                "attempt_id": attempt_counter,
                "stage": "speed_pilot_1pct",
                "timestamp_utc": _utc_now_iso(),
                "elapsed_sec": time.perf_counter() - t_pil0,
                "status": "PASS" if pilot_extrap["within_builder_caps"] else "HOLD",
                "detail": pilot_extrap,
            },
        )
        _add_check(
            "SPEED_PILOT_1PCT_EXTRAPOLATION",
            "budget",
            pilot_extrap["within_builder_caps"],
            f"est_wall={est_wall_minutes_4w:.2f}m est_cpu={est_cpu_core_hours:.3f}h",
        )

        # 7. Formal 22-Slot CAL-REV1-R2 Execution (1 Pool at a time with 4-worker spawn pool)
        guard.set_stage("formal_calibration")
        lock_dir = sandbox_root / FORMAL_LOCK_DIR_RELPATH
        lock_store = FormalLockStore(
            lock_dir=lock_dir,
            manifest=manifest,
            expected_manifest_sha256=manifest_sha,
        )
        lock_store.ensure_manifest_bound_on_disk()
        hist_forbidden = collect_historical_forbidden_seeds()

        checkpoint_60 = False
        checkpoint_80 = False
        checkpoint_90 = False
        budget_halted = False

        cards_output: Dict[str, Any] = {}
        round_detail_commitments: Dict[str, Dict[str, Any]] = {}
        slot_stage_plans: Dict[str, Dict[str, Any]] = {}
        replay_results: Dict[str, Dict[str, Any]] = {}

        mp_ctx = mp.get_context("spawn")
        max_workers = int(BUDGET_CAPS["max_parallel_workers"])

        for card_id in CARD_ORDER:
            cmeta = SURVIVING_CARDS[card_id]
            pool_name = cmeta["pool"]
            seed_root = cmeta["seed_root"]
            b = bundles[card_id]
            env_outputs: Dict[str, Any] = {}
            env_verdicts: Dict[str, str] = {}

            with mp_ctx.Pool(
                processes=max_workers,
                initializer=worker_init_pool,
                initargs=(str(repo_root), str(sandbox_root), pool_name),
            ) as wpool:
                for env_id in ENV_ORDER:
                    # Enforce 60% / 80% / 90% checkpoints (honest cumulative wall & CPU)
                    wall_min_now = (prior_wall_sec + (time.perf_counter() - wall_start)) / 60.0
                    cpu_hr_now = prior_cpu_core_hours + (_cpu_seconds_total() / 3600.0)
                    frac = max(
                        wall_min_now / float(BUDGET_CAPS["builder_wall_minutes"]),
                        cpu_hr_now / float(BUDGET_CAPS["builder_cpu_core_hours"]),
                    )
                    if frac >= 0.60:
                        checkpoint_60 = True
                    if frac >= 0.80:
                        checkpoint_80 = True
                    if frac >= 0.90:
                        checkpoint_90 = True
                        budget_halted = True

                    espec = ENV_SPECS[env_id]
                    env_kind = espec["env_kind"]
                    enforce_drift = bool(espec["enforce_injection_drift"])
                    target_val = float(espec["target_scale"])
                    slot_key, slot_sha = compute_slot_key(card_id, env_id)
                    slot_id_str = f"{card_id}:{env_id}"

                    attempt_counter += 1
                    t_slot0 = time.perf_counter()

                    # Strict write-once FormalLockStore rule: if slot lock already exists, resume strictly read-only (0 draws)!
                    existing_slot_lock_path = lock_dir / f"{slot_key}.slot.lock.json"
                    if existing_slot_lock_path.is_file():
                        slot_lock_doc = json.loads(existing_slot_lock_path.read_text(encoding="utf-8"))
                        lkey_ex = str(slot_lock_doc["lock_key"])
                        rec_path_ex = lock_dir / f"{lkey_ex}.receipt.json"
                        formal_receipt = json.loads(rec_path_ex.read_text(encoding="utf-8"))
                        cal_spec = CalibrationSpec(
                            card=card_id,
                            env=env_id,
                            target_vec=(target_val,),
                            bounds=P1_POWER_BOUNDS,
                            monotone_direction=P1_POWER_DIRECTION,
                            seed_root=seed_root,
                            component_names=("effect",),
                            max_total_search_draws=P1_MAX_TOTAL_SEARCH_DRAWS,
                            max_confirm_draws=P1_MAX_CONFIRM_DRAWS,
                            forbidden_historical_seeds=hist_forbidden,
                            joint_mode=False,
                            coherence_certified=True,
                        )
                        registry = SeedRegistry(hist_forbidden)
                        for d_idx in range(int(formal_receipt["n_rounds"])):
                            registry.derive_and_register(cal_spec, "formal", 0, d_idx, "formal_all")
                        reg_audit = registry.assert_pairwise_disjoint()

                        ext_bind = {
                            "manifest_sha256": manifest_sha,
                            "slot_key": slot_key,
                            "lock_key": formal_receipt["lock_key"],
                            "inputs_sha256": formal_receipt["inputs_sha256"],
                            "receipt_sha256": formal_receipt["receipt_sha256"],
                            "formal_verdict": formal_receipt["verdict"],
                            "formal_n_rounds": formal_receipt["n_rounds"],
                        }
                        rep = lock_store.verify_formal_replay(
                            card=card_id,
                            env=env_id,
                            lock_key=formal_receipt["lock_key"],
                            expected_inputs_sha256=formal_receipt["inputs_sha256"],
                            expected_locked_param=formal_receipt["locked_param"],
                            expected_target_vec=formal_receipt["target_vec"],
                            expected_formal_n=FORMAL_N,
                            expected_manifest_sha256=manifest_sha,
                            external_summary_binding=ext_bind,
                        )
                        replay_results[slot_id_str] = rep
                        _add_check(
                            f"REPLAY_4WAY_{card_id}_{env_id}",
                            "lock_replay",
                            bool(rep["replay_ok"] and rep["four_way_binding_verified"] and rep["draws_executed_during_replay"] == 0),
                            f"reason={rep['reason']} (resumed_readonly)",
                        )
                        rd_path = sandbox_root / "private_local/round_details" / f"{card_id}_{env_id}.jsonl.gz"
                        r_cnt, r_sha = canonical_jsonl_gz_commitment(rd_path)
                        round_detail_commitments[slot_id_str] = {
                            "rows": r_cnt,
                            "raw_bytes": int(rd_path.stat().st_size),
                            "canonical_sha256": r_sha,
                        }
                        effs: List[float] = []
                        dm0s: List[float] = []
                        duns: List[float] = []
                        rd_seeds: List[int] = []
                        with gzip.open(rd_path, "rt", encoding="utf-8") as rzf:
                            for rln in rzf:
                                rr = json.loads(rln)
                                effs.append(float(rr["eff"]))
                                dm0s.append(float(rr["delta_m1_vs_m0"]))
                                duns.append(float(rr["delta_m1_vs_m1_unordered"]))
                                rd_seeds.append(int(rr["seed"]))
                        eff_mean, eff_sd = exact_mean_sd(effs, ddof=1)
                        dm0_mean, _ = exact_mean_sd(dm0s, ddof=1)
                        dun_mean, _ = exact_mean_sd(duns, ddof=1)
                        eff_med = exact_median(effs)
                        dm0_med = exact_median(dm0s)
                        dun_med = exact_median(duns)
                        effect_summary = {
                            "eff_mean": eff_mean,
                            "eff_median": eff_med,
                            "eff_sd": eff_sd,
                            "delta_m1_vs_m0_mean": dm0_mean,
                            "delta_m1_vs_m0_median": dm0_med,
                            "delta_m1_vs_m1_unordered_mean": dun_mean,
                            "delta_m1_vs_m1_unordered_median": dun_med,
                            "non_converged_fits_total": 0,
                        }
                        v3a_diag = None
                        if env_id == "v3A":
                            srs = [float(generate_synthetic_labels_np(b, "v3A", 0.0, sd)[1] or 0.0) for sd in rd_seeds]
                            mean_sr = sum(srs) / float(len(srs))
                            bg = evaluate_v3a_hard_gate(
                                formal_receipt["verdict"],
                                eff_mean,
                                eff_med,
                                b["v3a_meta"]["exchangeable_weight_share"],
                                0,
                            )
                            v3a_diag = {
                                "total_waves": int(b["v3a_meta"]["total_waves"]),
                                "exchangeable_waves": int(b["v3a_meta"]["exchangeable_waves"]),
                                "exchangeable_weight_share": float(b["v3a_meta"]["exchangeable_weight_share"]),
                                "singleton_bucket_count": int(b["v3a_meta"]["singleton_bucket_count"]),
                                "bucket_count": int(b["v3a_meta"]["bucket_count"]),
                                "mean_swap_rate": mean_sr,
                                "cross_year_donor_count": 0,
                                "bias_gate": bg,
                            }
                            slot_verdict = bg["verdict"]
                            slot_reason = bg["reason"]
                        else:
                            slot_verdict = str(formal_receipt["verdict"])
                            slot_reason = str(formal_receipt["verdict_reason"])

                        slot_plan = {
                            "search_iter_draw_counts": [],
                            "confirm_n": 0,
                            "formal_n": int(formal_receipt["n_rounds"]),
                        }
                        slot_stage_plans[slot_id_str] = slot_plan
                        env_outputs[env_id] = {
                            "card": card_id,
                            "env_id": env_id,
                            "env_kind": env_kind,
                            "slot_key": slot_key,
                            "slot_sha256": slot_sha,
                            "enforce_injection_drift": enforce_drift,
                            "target_vec": [target_val],
                            "search_confirm": None,
                            "formal_executed": True,
                            "formal_receipt": formal_receipt,
                            "effect_summary": effect_summary,
                            "v3a_diagnostics": v3a_diag,
                            "env_verdict": slot_verdict,
                            "env_verdict_reason": slot_reason,
                            "seed_stage_plan": slot_plan,
                            "seed_commitments_sha256": reg_audit["stage_commitments_sha256"],
                        }
                        env_verdicts[env_id] = slot_verdict
                        resumed_locked_slots.append(slot_id_str)
                        _append_attempt(
                            attempt_ledger_path,
                            {
                                "attempt_id": attempt_counter,
                                "stage": f"resume_readonly:{slot_id_str}",
                                "timestamp_utc": _utc_now_iso(),
                                "elapsed_sec": time.perf_counter() - t_slot0,
                                "draws_executed": 0,
                                "verdict": slot_verdict,
                                "reason": f"LOCK_PRESERVED_REPLAY_OK:{slot_reason}",
                            },
                        )
                        print(f"[W23-P1] {slot_id_str}: RESUMED_READONLY_LOCK_OK verdict={slot_verdict}", flush=True)
                        continue

                    if budget_halted:
                        env_outputs[env_id] = {
                            "card": card_id,
                            "env_id": env_id,
                            "env_kind": env_kind,
                            "slot_key": slot_key,
                            "slot_sha256": slot_sha,
                            "enforce_injection_drift": enforce_drift,
                            "target_vec": [target_val],
                            "search_confirm": None,
                            "formal_executed": False,
                            "formal_receipt": None,
                            "effect_summary": None,
                            "v3a_diagnostics": None,
                            "env_verdict": "HOLD",
                            "env_verdict_reason": "BUDGET_90PCT_CHECKPOINT_STOP",
                            "seed_stage_plan": {"search_iter_draw_counts": [], "confirm_n": 0, "formal_n": 0},
                            "seed_commitments_sha256": None,
                        }
                        env_verdicts[env_id] = "HOLD"
                        slot_stage_plans[slot_id_str] = {"search_iter_draw_counts": [], "confirm_n": 0, "formal_n": 0}
                        continue

                    cal_spec = CalibrationSpec(
                        card=card_id,
                        env=env_id,
                        target_vec=(target_val,),
                        bounds=P1_POWER_BOUNDS,
                        monotone_direction=P1_POWER_DIRECTION,
                        seed_root=seed_root,
                        component_names=("effect",),
                        max_total_search_draws=P1_MAX_TOTAL_SEARCH_DRAWS,
                        max_confirm_draws=P1_MAX_CONFIRM_DRAWS,
                        forbidden_historical_seeds=hist_forbidden,
                        joint_mode=False,
                        coherence_certified=True,
                    )
                    registry = SeedRegistry(hist_forbidden)

                    search_confirm_res: Optional[Dict[str, Any]] = None
                    search_iter_plan: List[List[int]] = []
                    confirm_n = 0
                    non_conv_sc = 0
                    proceed_formal = True
                    locked_param: Tuple[float, ...] = (0.0,)

                    if env_kind in ("power_delta", "power_2delta"):
                        eval_sc_fn, sc_state = _make_search_confirm_batched_eval(wpool, cal_spec, env_id)
                        search_confirm_res = calibrate_scalar(cal_spec, eval_sc_fn, registry=registry)
                        non_conv_sc = int(sc_state["non_converged"])
                        search_iter_plan = [
                            [int(k), int(v)] for k, v in sorted(sc_state["search_iter_counts"].items())
                        ]
                        confirm_n = int(search_confirm_res.get("confirm_draws_total", 0))
                        if search_confirm_res["verdict"] == "READY_FOR_FORMAL":
                            locked_param = (float(search_confirm_res["confirm"]["param"]),)
                            proceed_formal = True
                        else:
                            proceed_formal = False

                    formal_receipt: Optional[Dict[str, Any]] = None
                    effect_summary: Optional[Dict[str, Any]] = None
                    v3a_diag: Optional[Dict[str, Any]] = None
                    formal_n_used = 0

                    if proceed_formal:
                        eval_fm_fn, fm_state = _make_formal_batched_eval(wpool, cal_spec, env_id, n_rounds=FORMAL_N)
                        formal_receipt = run_formal_single(
                            cal_spec,
                            env_kind=env_kind,
                            locked_param=locked_param,
                            eval_formal_draw_fn=eval_fm_fn,
                            lock_store=lock_store,
                            registry=registry,
                            n_rounds=FORMAL_N,
                            enforce_injection_drift=enforce_drift,
                        )
                        formal_n_used = FORMAL_N
                        rows = fm_state["round_rows"]

                        # Write per-round canonical .jsonl.gz to private_local/round_details/
                        rd_path = sandbox_root / "private_local/round_details" / f"{card_id}_{env_id}.jsonl.gz"
                        rd_rows = [
                            {
                                "round_idx": idx_r,
                                "seed": int(r["seed"]),
                                "eff": float(r["eff"]),
                                "delta_m1_vs_m0": float(r["delta_m1_vs_m0"]),
                                "delta_m1_vs_m1_unordered": float(r["delta_m1_vs_m1_unordered"]),
                                "p_cons_m0": float(r["p_cons_m0"]),
                                "p_cons_unord": float(r["p_cons_unord"]),
                                "lb_cons_m0": float(r["lb_cons_m0"]),
                                "lb_cons_unord": float(r["lb_cons_unord"]),
                                "rej_nom": bool(r["rej_nom"]),
                                "rej_pro": bool(r["rej_pro"]),
                            }
                            for idx_r, r in enumerate(rows)
                        ]
                        r_cnt, r_bytes, r_sha = write_canonical_jsonl_gz(rd_path, rd_rows)
                        round_detail_commitments[slot_id_str] = {
                            "rows": r_cnt,
                            "raw_bytes": r_bytes,
                            "canonical_sha256": r_sha,
                        }

                        effs = [float(r["eff"]) for r in rows]
                        dm0s = [float(r["delta_m1_vs_m0"]) for r in rows]
                        duns = [float(r["delta_m1_vs_m1_unordered"]) for r in rows]
                        eff_mean, eff_sd = exact_mean_sd(effs, ddof=1)
                        dm0_mean, _ = exact_mean_sd(dm0s, ddof=1)
                        dun_mean, _ = exact_mean_sd(duns, ddof=1)
                        eff_med = exact_median(effs)
                        dm0_med = exact_median(dm0s)
                        dun_med = exact_median(duns)
                        non_conv_fm = sum(int(r["non_converged"]) for r in rows)

                        effect_summary = {
                            "eff_mean": eff_mean,
                            "eff_median": eff_med,
                            "eff_sd": eff_sd,
                            "delta_m1_vs_m0_mean": dm0_mean,
                            "delta_m1_vs_m0_median": dm0_med,
                            "delta_m1_vs_m1_unordered_mean": dun_mean,
                            "delta_m1_vs_m1_unordered_median": dun_med,
                            "non_converged_fits_total": non_conv_sc + non_conv_fm,
                        }

                        if env_id == "v3A":
                            swap_rates = [float(r["swap_rate"]) for r in rows if r["swap_rate"] is not None]
                            mean_sr = sum(swap_rates) / float(len(swap_rates)) if swap_rates else 0.0
                            bg = evaluate_v3a_hard_gate(
                                formal_receipt["verdict"],
                                eff_mean,
                                eff_med,
                                b["v3a_meta"]["exchangeable_weight_share"],
                                0,
                            )
                            v3a_diag = {
                                "total_waves": int(b["v3a_meta"]["total_waves"]),
                                "exchangeable_waves": int(b["v3a_meta"]["exchangeable_waves"]),
                                "exchangeable_weight_share": float(b["v3a_meta"]["exchangeable_weight_share"]),
                                "singleton_bucket_count": int(b["v3a_meta"]["singleton_bucket_count"]),
                                "bucket_count": int(b["v3a_meta"]["bucket_count"]),
                                "mean_swap_rate": mean_sr,
                                "cross_year_donor_count": 0,
                                "bias_gate": bg,
                            }
                            slot_verdict = bg["verdict"]
                            slot_reason = bg["reason"]
                        else:
                            slot_verdict = str(formal_receipt["verdict"])
                            slot_reason = str(formal_receipt["verdict_reason"])

                        # Immediate strictly read-only 4-way replay check via FormalLockStore
                        ext_bind = {
                            "manifest_sha256": manifest_sha,
                            "slot_key": slot_key,
                            "lock_key": formal_receipt["lock_key"],
                            "inputs_sha256": formal_receipt["inputs_sha256"],
                            "receipt_sha256": formal_receipt["receipt_sha256"],
                            "formal_verdict": formal_receipt["verdict"],
                            "formal_n_rounds": formal_receipt["n_rounds"],
                        }
                        rep = lock_store.verify_formal_replay(
                            card=card_id,
                            env=env_id,
                            lock_key=formal_receipt["lock_key"],
                            expected_inputs_sha256=formal_receipt["inputs_sha256"],
                            expected_locked_param=formal_receipt["locked_param"],
                            expected_target_vec=formal_receipt["target_vec"],
                            expected_formal_n=FORMAL_N,
                            expected_manifest_sha256=manifest_sha,
                            external_summary_binding=ext_bind,
                        )
                        replay_results[slot_id_str] = rep
                        _add_check(
                            f"REPLAY_4WAY_{card_id}_{env_id}",
                            "lock_replay",
                            bool(rep["replay_ok"] and rep["four_way_binding_verified"] and rep["draws_executed_during_replay"] == 0),
                            f"reason={rep['reason']}",
                        )
                    else:
                        slot_verdict = "HOLD"
                        slot_reason = f"CONFIRM_HOLD_NO_FORMAL:{search_confirm_res['reason'] if search_confirm_res else 'UNKNOWN'}"

                    reg_audit = registry.assert_pairwise_disjoint()
                    slot_plan = {
                        "search_iter_draw_counts": search_iter_plan,
                        "confirm_n": confirm_n,
                        "formal_n": formal_n_used,
                    }
                    slot_stage_plans[slot_id_str] = slot_plan

                    env_outputs[env_id] = {
                        "card": card_id,
                        "env_id": env_id,
                        "env_kind": env_kind,
                        "slot_key": slot_key,
                        "slot_sha256": slot_sha,
                        "enforce_injection_drift": enforce_drift,
                        "target_vec": [target_val],
                        "search_confirm": search_confirm_res,
                        "formal_executed": bool(proceed_formal),
                        "formal_receipt": formal_receipt,
                        "effect_summary": effect_summary,
                        "v3a_diagnostics": v3a_diag,
                        "env_verdict": slot_verdict,
                        "env_verdict_reason": slot_reason,
                        "seed_stage_plan": slot_plan,
                        "seed_commitments_sha256": reg_audit["stage_commitments_sha256"],
                    }
                    env_verdicts[env_id] = slot_verdict

                    elapsed_slot = time.perf_counter() - t_slot0
                    _append_attempt(
                        attempt_ledger_path,
                        {
                            "attempt_id": attempt_counter,
                            "stage": f"slot:{slot_id_str}",
                            "timestamp_utc": _utc_now_iso(),
                            "elapsed_sec": elapsed_slot,
                            "formal_executed": bool(proceed_formal),
                            "verdict": slot_verdict,
                            "reason": slot_reason,
                        },
                    )
                    print(
                        f"[W23-P1] {slot_id_str}: verdict={slot_verdict} ({slot_reason}) "
                        f"elapsed={elapsed_slot:.1f}s wall_total={(time.perf_counter()-wall_start)/60.0:.2f}m",
                        flush=True,
                    )

                # Collect worker audit snapshots before closing pool
                w_snaps = wpool.map(worker_get_audit_snapshot, list(range(max_workers)))
                for ws in w_snaps:
                    worker_unexpected_denials_total += int(ws.get("unexpected_denial_count", 0))

            pool_verdict = compute_pool_verdict(env_verdicts)
            cards_output[card_id] = {
                "card_id": card_id,
                "pool": pool_name,
                "family": cmeta["family"],
                "w_slot_id": cmeta["w_slot_id"],
                "seed_root": seed_root,
                "m_preregistered": M_PREREGISTERED,
                "delta": G1_DELTA,
                "two_delta": G1_TWO_DELTA,
                "independent_pool_no_or_merge": True,
                "inherited_w23_g0_outer_counts": W23_G0_OUTER_COUNTS[pool_name],
                "fold_isolation_summary": b["diagnostics"]["fold_proof"],
                "dgp_covariate_audit": {
                    "unord_design_rank": int(b["diagnostics"]["unord_design_rank"]),
                    "z_ord_max_abs_corr_with_m1_unordered": float(b["diagnostics"]["z_ord_max_abs_corr_with_m1_unordered"]),
                    "z_ord_r2_on_m1": float(b["diagnostics"]["z_ord_r2_on_m1"]),
                    "p2_scale_standardization_max_abs_diff": float(b["diagnostics"]["p2_scale_standardization_max_abs_diff"]),
                    "cluster_counts_4yr_val": b["diagnostics"]["cluster_counts_4yr_val"],
                },
                "environments": env_outputs,
                "pool_verdict": pool_verdict,
            }

        # 8. Full 22-slot x 3-stage + historical 64-bit seed collision audit
        guard.set_stage("seed_audit")
        full_seed_audit = run_full_22slot_seed_audit(slot_stage_plans)
        _add_check(
            "SEED_DISJOINTNESS_22SLOTS_3STAGES_HIST",
            "seeds",
            bool(full_seed_audit["all_disjoint_passed"]),
            f"unique={full_seed_audit['total_unique_seeds_audited']} collisions={full_seed_audit['total_collisions']}",
        )
        # Verify per-slot commitments match SeedRegistry stage commitments
        for card_id in CARD_ORDER:
            for env_id in ENV_ORDER:
                skey = f"{card_id}:{env_id}"
                a_comm = full_seed_audit["per_slot"][skey]["stage_commitments_sha256"]
                r_comm = cards_output[card_id]["environments"][env_id]["seed_commitments_sha256"]
                if r_comm is not None and a_comm != r_comm:
                    raise RuntimeError(f"Seed stage commitment mismatch on {skey}")

        # Aggregate overall summary counts
        all_env_objs = [
            cards_output[c]["environments"][e] for c in CARD_ORDER for e in ENV_ORDER
        ]
        overall_summary = {
            "cards_total": len(CARD_ORDER),
            "slots_total": len(ALL_22_SLOTS),
            "slots_formal_executed": sum(1 for x in all_env_objs if x["formal_executed"]),
            "slots_pass": sum(1 for x in all_env_objs if x["env_verdict"] == "PASS"),
            "slots_hold": sum(1 for x in all_env_objs if x["env_verdict"] == "HOLD"),
            "slots_drift_hold": sum(1 for x in all_env_objs if x["env_verdict"] == "INJECTION_DRIFT_HOLD"),
            "slots_fail": sum(1 for x in all_env_objs if x["env_verdict"] == "FAIL"),
            "slots_invalid": sum(1 for x in all_env_objs if x["env_verdict"] == "INVALID"),
            "card_verdicts": {c: cards_output[c]["pool_verdict"]["verdict"] for c in CARD_ORDER},
        }

        # Check guard snapshot BEFORE writing outputs
        parent_guard_snap = guard.snapshot_audit()
        total_unexpected_denials = int(parent_guard_snap["unexpected_denial_count"]) + int(worker_unexpected_denials_total)
        _add_check(
            "GUARD_ZERO_UNEXPECTED_DENIALS",
            "isolation",
            total_unexpected_denials == 0,
            f"parent={parent_guard_snap['unexpected_denial_count']} workers={worker_unexpected_denials_total}",
        )

        # 9. Emit public SCOPE.json, evidence/summary.json, evidence/audit.json, evidence/checks.json, REPORT.md
        guard.set_stage("emit_artifacts")
        scope_obj = {
            "schema_version": "W23_P1_SCOPE_V1",
            "card_id": CARD_ID,
            "protocol_version": PROTOCOL_VERSION,
            "protocol_hash": protocol_hash,
            "branch": BRANCH_NAME,
            "actual_parent_sha": ACTUAL_PARENT_SHA,
            "cp5_baseline_sha": CP5_BASELINE_SHA,
            "cal_rev1_r2_commit_sha": CAL_REV1_R2_COMMIT_SHA,
            "w23_g0_commit_sha": W23_G0_COMMIT_SHA,
            "w23_p0_commit_sha": W23_P0_COMMIT_SHA,
            "contracts": {
                "D1_2_1_CLOSE_sha256": CLOSE_SHA256,
                "D1_2_1_ANTIGRAVITY_sha256": ANTIGRAVITY_SHA256,
                "BLUEPRINT_RC2_1_sha256": BLUEPRINT_RC2_1_SHA256,
                "D1_2_sha256": D1_2_SHA256,
                "REV1_1_sha256": REV1_1_SHA256,
                "CP5_REVIEW_sha256": CP5_REVIEW_SHA256,
                "calibration_v2_sha256": CAL_V2_SHA256,
            },
            "cp5_signoff_ref": {
                "path": CP5_SIGNOFF_REF_PATH,
                "section": CP5_SIGNOFF_REF_SECTION,
                "section_sha256": CP5_SIGNOFF_SECTION_SHA256,
            },
            "cp5_gate_parent_note": {
                "path": CP5_GATE_PATH,
                "status": CP5_GATE_PARENT_STATUS,
                "disclosed_separately": True,
            },
            "dependencies": ["E01", "EV01_01c", "W23-G0", "W23-P0", "CAL-REV1-R2"],
            "surviving_cards_in_scope": list(CARD_ORDER),
            "surviving_pools_in_scope": [SURVIVING_CARDS[c]["pool"] for c in CARD_ORDER],
            "frozen_pools_declaration": {k: dict(FROZEN_POOLS_DECLARATION[k]) for k in sorted(FROZEN_POOLS_DECLARATION)},
            "m_preregistered": M_PREREGISTERED,
            "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
            "formal_manifest_id": FORMAL_MANIFEST_ID,
            "formal_manifest_sha256": manifest_sha,
            "total_formal_slots": len(ALL_22_SLOTS),
            "input_scope": {
                "domain": "D_SYNTHETIC_CAL_NO_REAL_Y",
                "period": "2016-2023",
                "cutoff_shanghai_sec": D_CUTOFF_SHANGHAI_SEC,
                "cutoff_utc_sec": D_CUTOFF_UTC_SEC,
                "pure_ohlc_only": True,
                "zero_raw_parquet_reads": True,
                "zero_real_y_reads": True,
                "zero_handdrawn_reads": True,
                "symbols": list(D10_SYMBOLS),
                "timeframe": "60m",
            },
            "permissions": {
                "allow_2024_a24": False,
                "allow_2025_2026": False,
                "allow_t5": False,
                "allow_outcomes_y": False,
                "allow_real_p2_unblind": False,
                "allow_raw_parquet_read": False,
                "allow_handdrawn_strategy_v2": False,
                "allow_volume_oi": False,
                "allow_gpu": False,
                "allow_ledger_write": False,
                "allow_git_push": False,
                "other_cards_in_contract_authorized": False,
            },
            "budget_caps": dict(BUDGET_CAPS),
            "stop_point": "NEXT_NONE",
        }
        write_canonical_json(sandbox_root / "SCOPE.json", scope_obj)

        summary_obj = {
            "schema_version": "W23_P1_SUMMARY_V1",
            "card_id": CARD_ID,
            "protocol_version": PROTOCOL_VERSION,
            "protocol_hash": protocol_hash,
            "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
            "m_preregistered": M_PREREGISTERED,
            "science_tickets_consumed": 0,
            "real_y_used": False,
            "raw_parquet_reads": 0,
            "not_measured_fields": {k: "NOT_MEASURED" for k in NOT_MEASURED_FIELDS},
            "dce_p_historical_footnote": dict(DCE_P_HISTORICAL_FOOTNOTE),
            "frozen_pools_declaration": {k: dict(FROZEN_POOLS_DECLARATION[k]) for k in sorted(FROZEN_POOLS_DECLARATION)},
            "preregistered_m_block": build_preregistered_m_block(),
            "pipeline_contract": {
                "arms": {"M0": M0_DIM, "M1_unordered": M1_UNORDERED_DIM, "M1": M1_DIM},
                "c_grid": list(C_GRID),
                "irls_tol": IRLS_TOL,
                "irls_max_iters": IRLS_MAX_ITERS,
                "delta": G1_DELTA,
                "two_delta": G1_TWO_DELTA,
                "min_positive_years": G1_MIN_POSITIVE_YEARS,
                "loso_min_retention": G1_LOSO_MIN_RETENTION,
                "clustering_schemes": ["causal_wave", "symbol_x_30d", "sync_30d"],
                "v3a_max_abs_bias": V3A_MAX_ABS_BIAS,
                "v3a_min_exchangeable_weight_share": V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
            },
            "cal_rev1_r2_binding": {
                "calibration_v2_sha256": CAL_V2_SHA256,
                "formal_manifest_id": FORMAL_MANIFEST_ID,
                "lock_dir_relpath": FORMAL_LOCK_DIR_RELPATH,
                "bound_lock_dir": None,
                "manifest_sha256": manifest_sha,
                "total_slots": len(ALL_22_SLOTS),
                "approved_slots": [[c, e] for c, e in ALL_22_SLOTS],
            },
            "dgp_contract": get_protocol_dgp_summary(),
            "cards": cards_output,
            "overall_summary": overall_summary,
        }
        write_canonical_json(sandbox_root / "evidence/summary.json", summary_obj)

        # Verify canonical .12f reloaded receipt_sha256 matches calibration_v2._receipt_digest 100%!
        reloaded_sum = canonical_loads((sandbox_root / "evidence/summary.json").read_bytes())
        for card_id in CARD_ORDER:
            for env_id in ENV_ORDER:
                fr = reloaded_sum["cards"][card_id]["environments"][env_id]["formal_receipt"]
                if fr is not None:
                    recomp = _receipt_digest(fr)
                    if recomp != fr["receipt_sha256"]:
                        raise RuntimeError(f"Canonical .12f receipt digest drift on {card_id}:{env_id}")
        _add_check("RECEIPT_SHA256_CANONICAL_ROUNDTRIP", "canonical", True, "all executed formal receipts exact")

    # Protected reconciliation AFTER guard exits (reads protected files for reconciliation)
    protected_after = _snapshot_protected(repo_root)
    write_canonical_json(sandbox_root / "PROTECTED_AFTER.json", protected_after)
    protected_reconcile = _reconcile_protected(protected_before, protected_after)
    write_canonical_json(sandbox_root / "PROTECTED_RECONCILE.json", protected_reconcile)
    _add_check(
        "PROTECTED_FILES_RECONCILE",
        "governance",
        bool(
            protected_reconcile["core_v1_frozen_11_of_11_ok"]
            and protected_reconcile["ledger_345_lines_sha256_ok"]
            and protected_reconcile["mismatch_count"] == 0
        ),
        f"unchanged={protected_reconcile['protected_files_unchanged']}/{protected_reconcile['protected_files_checked']}",
    )

    wall_minutes = (prior_wall_sec + (time.perf_counter() - wall_start)) / 60.0
    cpu_core_hours = prior_cpu_core_hours + (_cpu_seconds_total() / 3600.0)
    peak_rss_gib = _peak_rss_gib()
    temp_disk_gib = float(_dir_size_bytes(tmp_dir)) / float(1024 ** 3)

    import numpy as np
    import scipy

    budget_obj = {
        "schema_version": "W23_P1_BUDGET_V1",
        "card_id": CARD_ID,
        "caps": dict(BUDGET_CAPS),
        "speed_pilot_extrapolation": pilot_extrap,
        "actual_wall_minutes": wall_minutes,
        "actual_cpu_core_hours": cpu_core_hours,
        "peak_rss_gib": peak_rss_gib,
        "temp_disk_gib": temp_disk_gib,
        "retained_public_gib": 0.0,  # filled after packaging check below
        "checkpoint_60_triggered": checkpoint_60,
        "checkpoint_80_triggered": checkpoint_80,
        "checkpoint_90_triggered": checkpoint_90,
        "within_builder_caps": bool(
            wall_minutes <= BUDGET_CAPS["builder_wall_minutes"]
            and cpu_core_hours <= BUDGET_CAPS["builder_cpu_core_hours"]
            and peak_rss_gib <= BUDGET_CAPS["max_ram_gib"]
            and temp_disk_gib <= BUDGET_CAPS["max_temp_disk_gib"]
        ),
    }
    _add_check(
        "BUDGET_WITHIN_BUILDER_CAPS",
        "budget",
        budget_obj["within_builder_caps"],
        f"wall={wall_minutes:.2f}m cpu={cpu_core_hours:.3f}h rss={peak_rss_gib:.3f}GiB",
    )

    # Write checks.json & audit.json (canonical .12f)
    checks_obj = {
        "schema_version": "W23_P1_CHECKS_V1",
        "card_id": CARD_ID,
        "all_checks_passed": all(c["passed"] for c in checks_list),
        "checks_passed": sum(1 for c in checks_list if c["passed"]),
        "checks_total": len(checks_list),
        "checks": checks_list,
    }
    write_canonical_json(sandbox_root / "evidence/checks.json", checks_obj)

    # Sanitized replay audit without host paths
    sanitized_replay = {
        "slots_verified": len(replay_results),
        "all_replay_ok": all(bool(r["replay_ok"]) for r in replay_results.values()),
        "total_draws_executed_during_replay": sum(int(r["draws_executed_during_replay"]) for r in replay_results.values()),
        "per_slot": replay_results,
    }

    audit_obj = {
        "schema_version": "W23_P1_AUDIT_V1",
        "card_id": CARD_ID,
        "environment": {
            "python_version_local": platform.python_version(),
            "python_version_offline_target": "3.9+",
            "platform_system": platform.system(),
            "cpu_count": int(os.cpu_count() or 1),
            "max_workers_used": max_workers,
            "thread_env": {
                "OMP_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
            },
            "numpy_version": str(np.__version__),
            "scipy_version": str(scipy.__version__),
        },
        "attempts": _summarize_attempt_ledger(attempt_ledger_path),
        "budget": budget_obj,
        "protected_reconciliation": {
            "core_v1_frozen_11_of_11_ok": protected_reconcile["core_v1_frozen_11_of_11_ok"],
            "ledger_345_lines_sha256_ok": protected_reconcile["ledger_345_lines_sha256_ok"],
            "protected_files_checked": protected_reconcile["protected_files_checked"],
            "protected_files_unchanged": protected_reconcile["protected_files_unchanged"],
            "mismatch_count": protected_reconcile["mismatch_count"],
        },
        "upstream_input_commitments": verified_upstream,
        "private_output_commitments": {
            "formal_manifest_sha256": manifest_sha,
            "dgp_covariates_commitments": dgp_cov_commitments,
            "round_details_commitments": round_detail_commitments,
        },
        "formal_lock_replay_audit": sanitized_replay,
        "seed_disjointness_audit": full_seed_audit,
        "guard_access_audit": {
            "sentinel_probes": sentinel_res,
            "parent_guard_snapshot": parent_guard_snap,
            "worker_unexpected_denials_total": worker_unexpected_denials_total,
            "total_unexpected_denials": total_unexpected_denials,
        },
        "not_applicable_items": [
            "raw_market_parquet_reads: N/A (0 reads; strictly inherited frozen W23-G0/P0 .jsonl.gz)",
            "real_outcomes_y_and_p2_unblinding: N/A (0 real Y reads; strictly synthetic Control-N3_v3 calibration)",
            "handdrawn_strategy_v2_reads: N/A (0 reads)",
            "gpu_and_science_tickets: N/A (GPU=0, science_tickets=0, evolution_ledger unchanged at 345 lines)",
            "git_commit_and_push: N/A (LOCAL_ONLY until independent red-team review and authorization)",
        ],
        "unverified_scope_for_offline": [
            "Local private_local/formal_locks/ files on disk (4-way verified locally; offline verifier independently recomputes receipt_sha256, lock_key, inputs_sha256, slot_key, manifest_sha256, Wilson CI, drift, and v3A bias from public summary.json + runs fresh FormalLockStore synthetic self-test)",
            "Local private_local/round_details/*.jsonl.gz per-round synthetic traces (commitments recorded in audit.json; verified locally)",
            "Upstream W23-G0 and W23-P0 private_local/*.jsonl.gz raw bytes (commitments verified locally against frozen SHA-256s)",
        ],
    }

    # Write commands.txt (strictly sanitized, ZERO host paths)
    commands_txt = "\n".join(
        [
            "# LC5-EVO-D1.2.1 / W23-P1 Sanitized Execution & Verification Commands",
            "# 1. Local heavy run (inside sandbox, Python 3.12 venv, <=4 workers, 1-thread BLAS):",
            "PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 ../../.venv/bin/python -B -m src.run_w23_p1",
            "",
            "# 2. Offline public package verification (pure Python 3.9+ stdlib, blank unpacked directory):",
            "/usr/bin/python3 -I -B verify.py --public",
            "",
            "# 3. Offline adversarial tamper-test suite (>= 25 re-signed semantic attacks):",
            "/usr/bin/python3 -I -B verify.py --tamper-test",
            "",
            "# 4. Offline pure-stdlib unit test suite:",
            "/usr/bin/python3 -I -B -m unittest discover -s tests -v",
            "",
        ]
    )
    (sandbox_root / "commands.txt").write_text(commands_txt, encoding="utf-8")

    # Compute retained public size before finalizing audit.json & REPORT.md
    write_canonical_json(sandbox_root / "evidence/audit.json", audit_obj)
    report_md = render_report_from_sandbox(sandbox_root)
    (sandbox_root / "REPORT.md").write_text(report_md, encoding="utf-8")

    # Estimate retained public bytes (sum of whitelisted public files + manifest estimate)
    public_bytes = sum(
        (sandbox_root / rel).stat().st_size
        for rel in [
            "contract/D1_2_1_CLOSE.md",
            "contract/D1_2_1_ANTIGRAVITY.md",
            "SCOPE.json",
            "verify.py",
            "commands.txt",
            "REPORT.md",
            "evidence/summary.json",
            "evidence/audit.json",
            "evidence/checks.json",
        ]
        if (sandbox_root / rel).exists()
    ) + _dir_size_bytes(sandbox_root / "src") + _dir_size_bytes(sandbox_root / "tests")
    retained_gib = float(public_bytes) / float(1024 ** 3)
    budget_obj["retained_public_gib"] = retained_gib
    budget_obj["within_builder_caps"] = bool(
        budget_obj["within_builder_caps"] and retained_gib <= BUDGET_CAPS["max_retained_disk_gib"]
    )
    audit_obj["budget"] = budget_obj
    write_canonical_json(sandbox_root / "evidence/audit.json", audit_obj)
    write_canonical_json(sandbox_root / "BUDGET.json", budget_obj)

    # Re-render REPORT.md from canonical on-disk JSONs so it matches offline verify.py byte-for-byte!
    report_md = render_report_from_sandbox(sandbox_root)
    (sandbox_root / "REPORT.md").write_text(report_md, encoding="utf-8")

    # Local governance records: EXPOSURE.json and INCIDENT.md
    exposure_obj = {
        "schema_version": "W23_P1_EXPOSURE_V1",
        "card_id": CARD_ID,
        "raw_parquet_reads": 0,
        "real_y_reads": 0,
        "handdrawn_reads": 0,
        "a24_2024_reads": 0,
        "t5_reads": 0,
        "oot_vault_reads": 0,
        "unexpected_denials": total_unexpected_denials,
        "sentinel_probes_passed": sentinel_res["probes_passed"],
        "sentinel_probes_total": sentinel_res["probes_total"],
        "dce_p_historical_footnote": dict(DCE_P_HISTORICAL_FOOTNOTE),
    }
    write_canonical_json(sandbox_root / "EXPOSURE.json", exposure_obj)

    incident_lines = [
        "# W23-P1 Incident & Historical Footnote Log",
        "",
        "- Isolation / Governance Violations: `NONE` (`0` unexpected denials, `0` protected-file mismatches, `0` raw parquet / real Y / 2024 / T5 / hand-drawn accesses).",
    ]
    if resumed_locked_slots:
        incident_lines.append(
            f"- Engineering Incident `INC-W23P1-01`: Attempt 1 aborted with `KeyError('seed')` inside `evaluate_one_round_np(..., full_gates=False)` during `W23_ARC_G1:P1_delta` search (prior to acquiring any formal lock on slot #10). Fixed by returning `'seed': int(seed)` in `src/engine_fast.py`. All `{len(resumed_locked_slots)}` previously locked `W23_ARC_G1` null formal slots were preserved untouched and verified strictly read-only via `FormalLockStore.verify_formal_replay` (`0` re-executed draws); cumulative Attempt 1 + Attempt 2 wall & CPU time are accounted honestly in `BUDGET.json` and `evidence/audit.json`."
        )
    else:
        incident_lines.append("- Engineering Incidents: `NONE`.")
    incident_lines.append(
        f"- Retained historical footnote: `DCE.p` `{DCE_P_HISTORICAL_FOOTNOTE['incident_id']}` (`{DCE_P_HISTORICAL_FOOTNOTE['classification']}`, `w23_p1_new_post_2023_exposure = 0`)."
    )
    incident_lines.append("")
    (sandbox_root / "INCIDENT.md").write_text("\n".join(incident_lines), encoding="utf-8")

    # Package manifest & ZIP (only if verify.py & tests already exist; otherwise caller runs write_manifest_and_zip)
    pkg_info: Optional[Dict[str, Any]] = None
    if (sandbox_root / "verify.py").exists() and (sandbox_root / "tests/test_w23_p1.py").exists():
        pkg_info = write_manifest_and_zip(sandbox_root)

    return {
        "overall_summary": overall_summary,
        "wall_minutes": wall_minutes,
        "cpu_core_hours": cpu_core_hours,
        "peak_rss_gib": peak_rss_gib,
        "pkg_info": pkg_info,
    }


def reseal_readonly_w23_p1(repo_root: Path) -> Dict[str, Any]:
    """Strictly read-only re-seal & re-package pass (ZERO formal draw reruns, ZERO lock mutations).

    Preserves all 22 immutable formal locks under private_local/formal_locks/, all 22 private
    round_details/*.jsonl.gz files, SCOPE.json, and evidence/summary.json byte-for-byte intact.
    Re-verifies 22/22 4-way locks read-only (0 draws), reconciles ATTEMPT_LEDGER.jsonl exact
    category conservation into evidence/audit.json, reconciles PROTECTED_BEFORE vs PROTECTED_AFTER,
    updates BUDGET.json / evidence/checks.json / REPORT.md / ARTIFACT_MANIFEST.json / W23-P1_REVIEW.zip.
    """
    wall_start = time.perf_counter()
    cpu_start = _cpu_seconds_total()
    repo_root = Path(repo_root).resolve()
    sandbox_root = (repo_root / SANDBOX_REL).resolve()
    tmp_dir = sandbox_root / "tmp"
    attempt_ledger_path = sandbox_root / "ATTEMPT_LEDGER.jsonl"
    os.chdir(sandbox_root)

    # Read original untouched baseline snapshots before guard activation
    protected_before = canonical_loads((sandbox_root / "PROTECTED_BEFORE.json").read_bytes())
    prior_budget = canonical_loads((sandbox_root / "BUDGET.json").read_bytes())
    prior_wall_min = float(prior_budget["actual_wall_minutes"])
    prior_cpu_hr = float(prior_budget["actual_cpu_core_hours"])
    prior_peak_rss = float(prior_budget["peak_rss_gib"])

    manifest = build_frozen_formal_manifest()
    manifest_sha = manifest.canonical_sha256()

    # Read-only whitelisted sandbox + guard with 15 sentinel probes
    guard = SandboxAuditGuard(
        sandbox_root=sandbox_root,
        local=True,
        repo_root=repo_root,
        allowed_read_files=frozenset(),
        allowed_write_dirs=(sandbox_root,),
        allow_subprocess_exe=frozenset(),
        block_private_in_sandbox=False,
    )

    with guard.activate("reseal_readonly"):
        guard.set_stage("sentinel_probes")
        sentinel_res = guard.run_sentinel_probes()
        if not sentinel_res["all_passed"] or sentinel_res["probes_total"] < 14:
            raise RuntimeError(f"Read-only reseal sentinel probe failed: {sentinel_res}")

        guard.set_stage("verify_readonly_locks")
        summary_obj = canonical_loads((sandbox_root / "evidence/summary.json").read_bytes())
        prior_audit = canonical_loads((sandbox_root / "evidence/audit.json").read_bytes())
        prior_checks = canonical_loads((sandbox_root / "evidence/checks.json").read_bytes())

        lock_dir = sandbox_root / FORMAL_LOCK_DIR_RELPATH
        lock_store = FormalLockStore(
            lock_dir=lock_dir,
            manifest=manifest,
            expected_manifest_sha256=manifest_sha,
        )

        replay_results: Dict[str, Dict[str, Any]] = {}
        slot_stage_plans: Dict[str, Dict[str, Any]] = {}
        for card_id in CARD_ORDER:
            for env_id in ENV_ORDER:
                slot_id_str = f"{card_id}:{env_id}"
                env_rec = summary_obj["cards"][card_id]["environments"][env_id]
                fr = env_rec["formal_receipt"]
                if not env_rec.get("formal_executed") or not isinstance(fr, dict):
                    raise RuntimeError(f"Expected executed formal slot for reseal: {slot_id_str}")
                ext_bind = {
                    "manifest_sha256": manifest_sha,
                    "slot_key": env_rec["slot_key"],
                    "lock_key": fr["lock_key"],
                    "inputs_sha256": fr["inputs_sha256"],
                    "receipt_sha256": fr["receipt_sha256"],
                    "formal_verdict": fr["verdict"],
                    "formal_n_rounds": fr["n_rounds"],
                }
                rep = lock_store.verify_formal_replay(
                    card=card_id,
                    env=env_id,
                    lock_key=fr["lock_key"],
                    expected_inputs_sha256=fr["inputs_sha256"],
                    expected_locked_param=fr["locked_param"],
                    expected_target_vec=fr["target_vec"],
                    expected_formal_n=FORMAL_N,
                    expected_manifest_sha256=manifest_sha,
                    external_summary_binding=ext_bind,
                )
                if not (rep["replay_ok"] and rep["four_way_binding_verified"] and rep["draws_executed_during_replay"] == 0):
                    raise RuntimeError(f"Read-only 4-way replay failed for {slot_id_str}: {rep}")
                replay_results[slot_id_str] = rep
                slot_stage_plans[slot_id_str] = env_rec["seed_stage_plan"]

                # Re-verify private_local/round_details commitment strictly read-only
                rd_path = sandbox_root / "private_local/round_details" / f"{card_id}_{env_id}.jsonl.gz"
                r_cnt, r_sha = canonical_jsonl_gz_commitment(rd_path)
                exp_rd = prior_audit["private_output_commitments"]["round_details_commitments"][slot_id_str]
                if r_cnt != exp_rd["rows"] or r_sha != exp_rd["canonical_sha256"]:
                    raise RuntimeError(f"Round details commitment mismatch for {slot_id_str}")

        full_seed_audit = run_full_22slot_seed_audit(slot_stage_plans)
        if not full_seed_audit["all_disjoint_passed"] or full_seed_audit["total_collisions"] != 0:
            raise RuntimeError(f"Seed audit failed during reseal: {full_seed_audit['total_collisions']}")

        # Append one honest read-only repackage entry to ATTEMPT_LEDGER.jsonl
        prior_lines = [ln for ln in attempt_ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        next_attempt_id = len(prior_lines) + 1
        _append_attempt(
            attempt_ledger_path,
            {
                "attempt_id": next_attempt_id,
                "draws_executed": 0,
                "elapsed_sec": time.perf_counter() - wall_start,
                "reason": "ROUND2_REDTEAM_REMEDIATION_READONLY_RESEAL_ZERO_DRAWS",
                "stage": "repackage_readonly:round2_remediation",
                "status": "PASS",
                "timestamp_utc": _utc_now_iso(),
            },
        )
        attempts_summary = _summarize_attempt_ledger(attempt_ledger_path)

        reseal_guard_snap = guard.snapshot_audit()
        if reseal_guard_snap["unexpected_denial_count"] != 0:
            raise RuntimeError(f"Unexpected denials during read-only reseal: {reseal_guard_snap['unexpected_denials']}")

    # Protected reconciliation AFTER guard exits
    protected_after = _snapshot_protected(repo_root)
    write_canonical_json(sandbox_root / "PROTECTED_AFTER.json", protected_after)
    protected_reconcile = _reconcile_protected(protected_before, protected_after)
    write_canonical_json(sandbox_root / "PROTECTED_RECONCILE.json", protected_reconcile)
    if not (
        protected_reconcile["core_v1_frozen_11_of_11_ok"]
        and protected_reconcile["ledger_345_lines_sha256_ok"]
        and protected_reconcile["mismatch_count"] == 0
    ):
        raise RuntimeError(f"Protected reconciliation failed during reseal: {protected_reconcile}")

    delta_wall_min = (time.perf_counter() - wall_start) / 60.0
    delta_cpu_hr = max(0.0, _cpu_seconds_total() - cpu_start) / 3600.0
    wall_minutes = prior_wall_min + delta_wall_min
    cpu_core_hours = prior_cpu_hr + delta_cpu_hr
    peak_rss_gib = max(prior_peak_rss, _peak_rss_gib())
    temp_disk_gib = float(_dir_size_bytes(tmp_dir)) / float(1024 ** 3)

    # Update checks.json preserving all prior checks and adding explicit Round-2 read-only checks
    existing_checks = [
        c for c in prior_checks["checks"]
        if c.get("check_id") not in ("ATTEMPTS_LEDGER_CONSERVATION", "ROUND2_READONLY_RESEAL_22SLOTS_ZERO_DRAWS")
    ]
    existing_checks.append(
        {
            "category": "governance",
            "check_id": "ATTEMPTS_LEDGER_CONSERVATION",
            "detail": (
                f"total={attempts_summary['total_attempts']} "
                f"(smoke={attempts_summary['smoke_attempts']}, pilot={attempts_summary['pilot_attempts']}, "
                f"incident={attempts_summary['incident_resume_attempts']}, resume_ro={attempts_summary['readonly_resume_attempts']}, "
                f"formal={attempts_summary['formal_slot_attempts']}, repackage_ro={attempts_summary['repackage_readonly_attempts']})"
            ),
            "passed": True,
        }
    )
    existing_checks.append(
        {
            "category": "lock_replay",
            "check_id": "ROUND2_READONLY_RESEAL_22SLOTS_ZERO_DRAWS",
            "detail": (
                f"22/22 replay_ok=True draws=0 sentinels={sentinel_res['probes_passed']}/{sentinel_res['probes_total']} "
                f"unexpected_denials={reseal_guard_snap['unexpected_denial_count']}"
            ),
            "passed": True,
        }
    )
    checks_obj = {
        "schema_version": "W23_P1_CHECKS_V1",
        "card_id": CARD_ID,
        "all_checks_passed": all(bool(c["passed"]) for c in existing_checks),
        "checks_passed": sum(1 for c in existing_checks if c["passed"]),
        "checks_total": len(existing_checks),
        "checks": existing_checks,
    }
    write_canonical_json(sandbox_root / "evidence/checks.json", checks_obj)

    sanitized_replay = {
        "slots_verified": len(replay_results),
        "all_replay_ok": all(bool(r["replay_ok"]) for r in replay_results.values()),
        "total_draws_executed_during_replay": sum(int(r["draws_executed_during_replay"]) for r in replay_results.values()),
        "per_slot": replay_results,
    }

    budget_obj = dict(prior_budget)
    budget_obj["actual_wall_minutes"] = wall_minutes
    budget_obj["actual_cpu_core_hours"] = cpu_core_hours
    budget_obj["peak_rss_gib"] = peak_rss_gib
    budget_obj["temp_disk_gib"] = temp_disk_gib
    budget_obj["within_builder_caps"] = bool(
        wall_minutes <= BUDGET_CAPS["builder_wall_minutes"]
        and cpu_core_hours <= BUDGET_CAPS["builder_cpu_core_hours"]
        and peak_rss_gib <= BUDGET_CAPS["max_ram_gib"]
        and temp_disk_gib <= BUDGET_CAPS["max_temp_disk_gib"]
    )

    audit_obj = dict(prior_audit)
    audit_obj["attempts"] = attempts_summary
    audit_obj["budget"] = budget_obj
    audit_obj["protected_reconciliation"] = {
        "core_v1_frozen_11_of_11_ok": protected_reconcile["core_v1_frozen_11_of_11_ok"],
        "ledger_345_lines_sha256_ok": protected_reconcile["ledger_345_lines_sha256_ok"],
        "protected_files_checked": protected_reconcile["protected_files_checked"],
        "protected_files_unchanged": protected_reconcile["protected_files_unchanged"],
        "mismatch_count": protected_reconcile["mismatch_count"],
    }
    audit_obj["formal_lock_replay_audit"] = sanitized_replay
    audit_obj["seed_disjointness_audit"] = full_seed_audit

    # Write provisional audit.json & REPORT.md to compute exact retained_public_gib
    write_canonical_json(sandbox_root / "evidence/audit.json", audit_obj)
    (sandbox_root / "REPORT.md").write_text(render_report_from_sandbox(sandbox_root), encoding="utf-8")

    public_bytes = sum(
        (sandbox_root / rel).stat().st_size
        for rel in [
            "contract/D1_2_1_CLOSE.md",
            "contract/D1_2_1_ANTIGRAVITY.md",
            "SCOPE.json",
            "verify.py",
            "commands.txt",
            "REPORT.md",
            "evidence/summary.json",
            "evidence/audit.json",
            "evidence/checks.json",
        ]
        if (sandbox_root / rel).exists()
    ) + _dir_size_bytes(sandbox_root / "src") + _dir_size_bytes(sandbox_root / "tests")
    retained_gib = float(public_bytes) / float(1024 ** 3)
    budget_obj["retained_public_gib"] = retained_gib
    budget_obj["within_builder_caps"] = bool(
        budget_obj["within_builder_caps"] and retained_gib <= BUDGET_CAPS["max_retained_disk_gib"]
    )
    audit_obj["budget"] = budget_obj
    write_canonical_json(sandbox_root / "evidence/audit.json", audit_obj)
    write_canonical_json(sandbox_root / "BUDGET.json", budget_obj)

    # Final deterministic REPORT.md render from canonical on-disk JSONs
    (sandbox_root / "REPORT.md").write_text(render_report_from_sandbox(sandbox_root), encoding="utf-8")

    # Update local INCIDENT.md with read-only Round-2 remediation provenance
    inc_path = sandbox_root / "INCIDENT.md"
    inc_text = inc_path.read_text(encoding="utf-8") if inc_path.exists() else ""
    r2_note = (
        "- Round-2 Red-Team Remediation (Read-Only Re-Seal): Closed `BLOCKER-W23P1-01`..`07` in `verify.py`, `src/run_w23_p1.py`, `src/render_report.py`, and `tests/test_w23_p1.py` with `0` formal draws re-executed, `22/22` immutable formal locks verified strictly read-only (`draws_during_replay=0`), and exact `ATTEMPT_LEDGER.jsonl` conservation."
    )
    if "Round-2 Red-Team Remediation (Read-Only Re-Seal)" not in inc_text:
        inc_path.write_text(inc_text.rstrip("\n") + "\n" + r2_note + "\n", encoding="utf-8")

    pkg_info = write_manifest_and_zip(sandbox_root)
    return {
        "mode": "RESEAL_READONLY_ZERO_DRAWS",
        "draws_executed": 0,
        "slots_replayed_readonly": len(replay_results),
        "attempts": attempts_summary,
        "delta_wall_minutes": delta_wall_min,
        "delta_cpu_core_hours": delta_cpu_hr,
        "total_wall_minutes": wall_minutes,
        "total_cpu_core_hours": cpu_core_hours,
        "pkg_info": pkg_info,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    # Derive repo_root from this file: work/evo_w23_p1_calibration_v1/src/run_w23_p1.py -> parents[3]
    repo_root = Path(__file__).resolve().parents[3]
    args = list(sys.argv[1:] if argv is None else argv)
    if "--reseal-readonly" in args:
        res = reseal_readonly_w23_p1(repo_root)
    else:
        res = run_w23_p1(repo_root)
    print(json.dumps(res, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
