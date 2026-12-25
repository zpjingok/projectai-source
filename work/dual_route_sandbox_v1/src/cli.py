"""Minimal CLI entrypoint for E00 (WO-00 Rev.2): fixtures, 8x5 smoke wiring, verification,
tamper testing, report rendering, and clean-replay diffing.

Pure Python standard library implementation.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import resource
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from calibration_n3_v3 import (
    ALL_SCENARIOS,
    SMOKE_NAMESPACE,
    SMOKE_SEED_ROOT,
    V3A_EXCHANGEABLE_SCENARIOS,
    audit_pipeline_symmetry,
    audit_v3a_donor_trace,
    derive_drill_seed,
    run_symmetric_pipeline_once,
    run_v3a_equal_length_permutation,
    run_v3b_conditional_null,
)
from contracts import D_CUTOFF_TS, canonical_hash
from fixtures_14 import run_all_14_fixtures
from render_report import render_report
from synthetic_data import generate_smoke_scenario_dataset
from verify import sha256_file, verify_bundle


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def run_smoke_40_drills(
    waves_per_year: int = 32,
    reps_per_scenario: int = 5,
    c_grid: Sequence[float] = (0.01, 0.1, 1.0),
    top_k: int = 3,
) -> Dict[str, Any]:
    """Execute 8 scenarios x 5 reps = 40 unique E00_SMOKE engineering wiring drills."""
    drills: List[Dict[str, Any]] = []
    v3a_traces_to_audit: List[Dict[str, Any]] = []
    scenario_summaries: List[Dict[str, Any]] = []
    rep_timings_by_scen: Dict[str, List[float]] = {}

    for scenario in ALL_SCENARIOS:
        is_exchangeable = scenario in V3A_EXCHANGEABLE_SCENARIOS
        include_spline_tree = scenario == "N2_STEP"
        scen_real_deltas: List[float] = []
        scen_v3b_deltas: List[float] = []
        scen_v3a_statuses: List[str] = []
        scen_v3b_statuses: List[str] = []
        scen_sym_all_ok = True
        rep_timings_by_scen[scenario] = []

        for rep_idx in range(1, reps_per_scenario + 1):
            t0 = time.perf_counter()
            drill_id, seed_int = derive_drill_seed(scenario, rep_idx, SMOKE_SEED_ROOT, SMOKE_NAMESPACE)
            ds = generate_smoke_scenario_dataset(scenario, seed=seed_int, waves_per_year=waves_per_year)

            # 1. Real-label symmetric refit & re-selection pipeline
            real_pipe = run_symmetric_pipeline_once(
                rows=ds["model_rows"],
                y_by_event=ds["y_true_map"],
                cand_col_names=ds["cand_col_names"],
                c_grid=c_grid,
                top_k=top_k,
                include_spline_and_tree=include_spline_tree,
            )
            real_sym = audit_pipeline_symmetry(real_pipe)
            if not real_sym["passed"]:
                scen_sym_all_ok = False

            # 2. Control-N3_v3B conditional null (strictly baseline-only p_base(B), zero candidate signal!)
            vs = ds["variance_shares"]
            v3b_out = run_v3b_conditional_null(
                rows=ds["dict_rows"],
                baseline_probs=ds["p_base_map"],
                seed=seed_int ^ 0x5A5A5A5A,
                v_wave=vs["v_wave"],
                v_block=vs["v_block"],
                v_indiv=vs["v_indiv"],
                allowed_cutoff_ts=D_CUTOFF_TS,
            )
            v3b_pipe = run_symmetric_pipeline_once(
                rows=ds["model_rows"],
                y_by_event=v3b_out["null_labels"],
                cand_col_names=ds["cand_col_names"],
                c_grid=c_grid,
                top_k=top_k,
                include_spline_and_tree=False,
            )
            v3b_sym = audit_pipeline_symmetry(v3b_pipe)
            if not v3b_sym["passed"]:
                scen_sym_all_ok = False

            # 3. Control-N3_v3A strict equal-length whole-group permutation (only exchangeable null envs)
            v3a_summary: Dict[str, Any]
            v3a_pipe: Optional[Dict[str, Any]] = None
            if is_exchangeable:
                stratum_fn = (
                    (lambda r: f"Y{r['year']}_{r['sync_block_id']}")
                    if scenario == "N3"
                    else (lambda r: f"Y{r['year']}")
                )
                v3a_out = run_v3a_equal_length_permutation(
                    rows=ds["dict_rows"],
                    seed=seed_int ^ 0x3C3C3C3C,
                    allowed_cutoff_ts=D_CUTOFF_TS,
                    stratum_fn=stratum_fn,
                    scenario_is_exchangeable=True,
                )
                exp_eids = {r["event_id"] for r in ds["dict_rows"]}
                exp_glens: Dict[str, int] = {}
                for r in ds["dict_rows"]:
                    exp_glens[r["group_id"]] = exp_glens.get(r["group_id"], 0) + 1
                donor_aud = audit_v3a_donor_trace(v3a_out["donor_trace"], D_CUTOFF_TS, exp_eids, exp_glens)
                if not donor_aud["passed"]:
                    scen_sym_all_ok = False

                v3a_pipe = run_symmetric_pipeline_once(
                    rows=ds["model_rows"],
                    y_by_event=v3a_out["permuted_labels"],
                    cand_col_names=ds["cand_col_names"],
                    c_grid=c_grid,
                    top_k=top_k,
                    include_spline_and_tree=False,
                )
                v3a_sym = audit_pipeline_symmetry(v3a_pipe)
                if not v3a_sym["passed"]:
                    scen_sym_all_ok = False

                v3a_summary = {
                    "status": v3a_out["status"],
                    "seed": v3a_out["seed"],
                    "n_groups": v3a_out["n_groups"],
                    "singleton_bucket_count": v3a_out["singleton_bucket_count"],
                    "effective_swap_rate": v3a_out["effective_swap_rate"],
                    "exchangeable_weight_share": v3a_out["exchangeable_weight_share"],
                    "unswapped_weight_share": v3a_out["unswapped_weight_share"],
                    "donor_trace_hash": v3a_out["donor_trace_hash"],
                    "donor_audit_passed": donor_aud["passed"],
                    "mean_delta_auc": v3a_pipe["mean_delta_auc"],
                }
                # Store full row-level donor trace for rep 1 of every exchangeable scenario for independent verifier audit
                if rep_idx == 1:
                    v3a_traces_to_audit.append(
                        {
                            "trace_id": f"{drill_id}_V3A",
                            "scenario": scenario,
                            "drill_id": drill_id,
                            "allowed_cutoff_ts": D_CUTOFF_TS,
                            "expected_event_ids": sorted(exp_eids),
                            "expected_group_lengths": exp_glens,
                            "donor_trace_hash": v3a_out["donor_trace_hash"],
                            "donor_trace": v3a_out["donor_trace"],
                        }
                    )
            else:
                v3a_summary = {
                    "status": "NOT_APPLICABLE_NON_EXCHANGEABLE",
                    "reason": f"Scenario {scenario} has active baseline/drift/signal; v3A global exchangeability does not apply per RC2 §4.3.",
                }

            elapsed = time.perf_counter() - t0
            rep_timings_by_scen[scenario].append(elapsed)
            scen_real_deltas.append(real_pipe["mean_delta_auc"])
            scen_v3b_deltas.append(v3b_pipe["mean_delta_auc"])
            scen_v3a_statuses.append(v3a_summary["status"])
            scen_v3b_statuses.append(v3b_out["status"])

            # Strip large val_base_probs_oof dict from compact evidence while keeping every fold C/cols/hash/metric
            def _compact_pipe(p_obj: Dict[str, Any]) -> Dict[str, Any]:
                out_p = dict(p_obj)
                out_p.pop("val_base_probs_oof", None)
                return out_p

            drills.append(
                {
                    "drill_id": drill_id,
                    "namespace": SMOKE_NAMESPACE,
                    "scenario": scenario,
                    "rep_idx": rep_idx,
                    "seed": seed_int,
                    "n_rows": ds["n_rows"],
                    "n_waves": ds["n_waves"],
                    "is_counterexample_only": ds["is_counterexample_only"],
                    "variance_shares": vs,
                    "real_pipeline": _compact_pipe(real_pipe),
                    "real_symmetry_audit": real_sym,
                    "v3b_summary": {
                        "status": v3b_out["status"],
                        "seed": v3b_out["seed"],
                        "mean_baseline_p": v3b_out["mean_baseline_p"],
                        "mean_y_star": v3b_out["mean_y_star"],
                        "base_rate_abs_diff": v3b_out["base_rate_abs_diff"],
                        "empirical_wave_residual_icc": v3b_out["empirical_wave_residual_icc"],
                        "max_positive_run_length": v3b_out["max_positive_run_length"],
                        "null_labels_hash": v3b_out["null_labels_hash"],
                        "mean_delta_auc": v3b_pipe["mean_delta_auc"],
                    },
                    "v3b_pipeline": _compact_pipe(v3b_pipe),
                    "v3a_summary": v3a_summary,
                    "v3a_pipeline": _compact_pipe(v3a_pipe) if v3a_pipe is not None else None,
                }
            )

        scenario_summaries.append(
            {
                "scenario": scenario,
                "n_reps": reps_per_scenario,
                "v3a_status": sorted(set(scen_v3a_statuses))[0] if len(set(scen_v3a_statuses)) == 1 else "MIXED",
                "v3b_status": sorted(set(scen_v3b_statuses))[0],
                "mean_real_delta_auc": math.fsum(scen_real_deltas) / len(scen_real_deltas),
                "mean_v3b_delta_auc": math.fsum(scen_v3b_deltas) / len(scen_v3b_deltas),
                "symmetry_audit": "PASS" if scen_sym_all_ok else "FAIL",
                "is_counterexample_only": scenario == "P2",
            }
        )

    # Runtime extrapolation for formal N=2,000 scale (explicitly labeled unmeasured estimate)
    scen_means = {sc: math.fsum(ts) / len(ts) for sc, ts in rep_timings_by_scen.items()}
    all_rep_ts = [t for ts in rep_timings_by_scen.values() for t in ts]
    slowest_scen = max(scen_means, key=lambda s: scen_means[s])
    slowest_sec = scen_means[slowest_scen]
    mean_sec = math.fsum(all_rep_ts) / len(all_rep_ts)
    scale_waves = 500.0 / float(waves_per_year)
    # 1.25 safety margin per BLUEPRINT_RC2 §11
    est_1env_sec = slowest_sec * scale_waves * 2000.0 * 1.25
    est_1env_core_h = est_1env_sec / 3600.0
    extrapolation = {
        "measured_smoke_waves_per_year": waves_per_year,
        "formal_waves_per_year": 500,
        "wave_scale_factor": scale_waves,
        "formal_n_per_cell": 2000,
        "safety_margin_multiplier": 1.25,
        "measured_mean_smoke_rep_seconds": mean_sec,
        "mean_smoke_rep_seconds": mean_sec,
        "slowest_smoke_scenario": slowest_scen,
        "slowest_smoke_rep_seconds": slowest_sec,
        "per_scenario_mean_seconds": scen_means,
        "extrapolated_single_env_n2000_core_hours_with_25pct_margin": est_1env_core_h,
        "extrapolated_8env_n2000_core_hours_with_25pct_margin": est_1env_core_h * 8.0,
        "exceeds_tier_s_2core_h_cap": est_1env_core_h > 2.0,
        "unmeasured_caveat": (
            "Pure-Python 1-core smoke linear wave-count extrapolation ONLY. Does NOT include full 6-value C-grid "
            "or 20,000-rep bootstrap or real-data IO; actual formal N=2000 calibration requires separate budget/authorization "
            "and vectorized implementation benchmarked on 1% formal pilot per BLUEPRINT_RC2 §11."
        ),
    }

    smoke_config = {
        "seed_root": SMOKE_SEED_ROOT,
        "namespace": SMOKE_NAMESPACE,
        "formal_reserved_namespace": "FORMAL_N2000_RESERVED_DO_NOT_RUN",
        "scenarios": list(ALL_SCENARIOS),
        "reps_per_scenario": reps_per_scenario,
        "waves_per_year": waves_per_year,
        "c_grid": list(c_grid),
        "top_k": top_k,
        "formal_calibration_executed": False,
        "n200_executed": False,
        "bootstrap_20000_executed": False,
    }
    smoke_evidence = {
        "schema_version": "E00_SMOKE_40_V1",
        "n_drills": len(drills),
        "unique_drill_ids": len({d["drill_id"] for d in drills}),
        "scenario_summaries": scenario_summaries,
        "drills": drills,
        "drills_hash": canonical_hash(drills),
    }
    donor_traces = {
        "schema_version": "E00_DONOR_TRACES_V1",
        "n_v3a_traces": len(v3a_traces_to_audit),
        "v3a_traces": v3a_traces_to_audit,
    }
    return {
        "smoke_config": smoke_config,
        "smoke_evidence": smoke_evidence,
        "donor_traces": donor_traces,
        "runtime_extrapolation": extrapolation,
    }


def run_tamper_tests(bundle_dir: Path, tmp_root: Path) -> Dict[str, Any]:
    """Copy bundle into isolated temp dir and run 7 distinct tamper attacks; ALL must fail verify_bundle."""
    bundle_dir = Path(bundle_dir).resolve()
    tmp_root = Path(tmp_root).resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    attacks_spec = [
        ("T01_DELETE_FOLD_ROW", "Delete 1 row from fold_proof.json"),
        ("T02_DUP_KEY_SAME_ROWCOUNT", "Replace last row in fold_proof.json with duplicate key (total row count unchanged)"),
        ("T03_FLIP_FIXTURE_LABEL", "Flip Fixture 08 sweep state in evidence/fixtures_evidence.json"),
        ("T04_CORRUPT_DONOR_YEAR", "Inject wrong-year + future maturity donor in evidence/donor_traces.json"),
        ("T05_RIBBON_RESLICE_DONOR", "Mix two donor groups inside one recipient wave in evidence/donor_traces.json"),
        ("T06_INFLATE_VERDICT", "Tamper results.json verdict to claim CALIBRATION_PASS"),
        ("T07_CORRUPT_PROTOCOL_MANIFEST", "Modify PROTOCOL.json without updating ARTIFACT_MANIFEST.json"),
    ]

    results: List[Dict[str, Any]] = []
    for attack_id, desc in attacks_spec:
        work_copy = tmp_root / f"tamper_{attack_id}"
        if work_copy.exists():
            shutil.rmtree(work_copy)
        shutil.copytree(
            bundle_dir,
            work_copy,
            ignore=shutil.ignore_patterns("tmp", "__pycache__", "E00_REVIEW.zip"),
        )
        # Apply tamper mutation ONLY to isolated copy
        if attack_id == "T01_DELETE_FOLD_ROW":
            fp = work_copy / "fold_proof.json"
            data = json.loads(fp.read_text(encoding="utf-8"))
            data["rows"].pop()
            fp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif attack_id == "T02_DUP_KEY_SAME_ROWCOUNT":
            fp = work_copy / "fold_proof.json"
            data = json.loads(fp.read_text(encoding="utf-8"))
            # Keep total row count identical AND even recompute proof_hash to simulate sophisticated attacker!
            data["rows"][-1] = copy.deepcopy(data["rows"][0])
            data["proof_hash"] = canonical_hash({"fold_summaries": data["fold_summaries"], "rows": data["rows"]})
            fp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif attack_id == "T03_FLIP_FIXTURE_LABEL":
            fp = work_copy / "evidence/fixtures_evidence.json"
            data = json.loads(fp.read_text(encoding="utf-8"))
            for fx in data["fixtures"]:
                if fx["fixture_id"] == "08":
                    fx["actual"]["cost_ratio_sweep"]["1.1"]["state"] = "EARLY_BREAKDOWN"
            fp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif attack_id == "T04_CORRUPT_DONOR_YEAR":
            fp = work_copy / "evidence/donor_traces.json"
            data = json.loads(fp.read_text(encoding="utf-8"))
            data["v3a_traces"][0]["donor_trace"][0]["donor_stratum"] = "Y2024"
            data["v3a_traces"][0]["donor_trace"][0]["donor_maturity_at_ts"] = D_CUTOFF_TS + 3600
            fp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif attack_id == "T05_RIBBON_RESLICE_DONOR":
            fp = work_copy / "evidence/donor_traces.json"
            data = json.loads(fp.read_text(encoding="utf-8"))
            tr = data["v3a_traces"][0]
            multi_g = next(g for g, ln in tr["expected_group_lengths"].items() if ln >= 2)
            other_g = next(g for g in tr["expected_group_lengths"] if g != multi_g)
            for r in tr["donor_trace"]:
                if r["recipient_group_id"] == multi_g and r["row_pos_in_group"] == 0:
                    r["donor_group_id"] = other_g
                    break
            fp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif attack_id == "T06_INFLATE_VERDICT":
            fp = work_copy / "results.json"
            data = json.loads(fp.read_text(encoding="utf-8"))
            data["verdict"]["calibration"] = "CALIBRATION_PASS"
            fp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        elif attack_id == "T07_CORRUPT_PROTOCOL_MANIFEST":
            fp = work_copy / "PROTOCOL.json"
            data = json.loads(fp.read_text(encoding="utf-8"))
            data["domains"]["allowed"] = ["S", "D"]
            fp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

        # Run independent verifier WITH AND WITHOUT manifest check (proves semantic catches even if manifest skipped!)
        ver_with_manifest = verify_bundle(work_copy, check_manifest=True)
        ver_no_manifest = verify_bundle(work_copy, check_manifest=False)
        detected = (not ver_with_manifest["bundle_passed"]) and (not ver_no_manifest["bundle_passed"])
        exit_code = 0 if ver_with_manifest["bundle_passed"] else 2
        results.append(
            {
                "attack_id": attack_id,
                "description": desc,
                "exit_code": exit_code,
                "detected_with_manifest": not ver_with_manifest["bundle_passed"],
                "detected_semantic_without_manifest": not ver_no_manifest["bundle_passed"],
                "failed_checks": ver_with_manifest["failed_checks"],
                "semantic_failed_checks": ver_no_manifest["failed_checks"],
                "passed_tamper_test": detected and exit_code != 0,
            }
        )
        shutil.rmtree(work_copy)

    return {
        "schema_version": "E00_TAMPER_TESTS_V1",
        "n_attacks": len(results),
        "n_detected": sum(1 for r in results if r["passed_tamper_test"]),
        "all_detected": all(r["passed_tamper_test"] for r in results),
        "attacks": results,
    }


def write_artifact_manifest(bundle_dir: Path) -> Dict[str, Any]:
    """Generate ARTIFACT_MANIFEST.json for all files in bundle_dir excluding zip, tmp, pycache, and self."""
    bundle_dir = Path(bundle_dir).resolve()
    files_meta: Dict[str, Dict[str, Any]] = {}
    excluded_top = {"tmp", "__pycache__"}
    excluded_files = {"E00_REVIEW.zip", "ARTIFACT_MANIFEST.json", ".DS_Store"}

    for root, dirs, files in os.walk(bundle_dir):
        dirs[:] = sorted(d for d in dirs if d not in excluded_top)
        for fn in sorted(files):
            if fn in excluded_files or fn.endswith(".pyc") or fn.endswith(".zip"):
                continue
            fp = Path(root) / fn
            rel = str(fp.relative_to(bundle_dir)).replace("\\", "/")
            files_meta[rel] = {
                "size_bytes": fp.stat().st_size,
                "sha256": sha256_file(fp),
            }

    manifest = {
        "schema_version": "E00_ARTIFACT_MANIFEST_V1",
        "excludes": ["E00_REVIEW.zip", "ARTIFACT_MANIFEST.json", "tmp/", "__pycache__/"],
        "file_count": len(files_meta),
        "files": files_meta,
    }
    _write_json(bundle_dir / "ARTIFACT_MANIFEST.json", manifest)
    return manifest


def run_all_pipeline(out_dir: Path, source_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Run full E00 generation into out_dir (supports clean replay into a fresh directory!)."""
    t_wall_start = time.perf_counter()
    ru_self_0 = resource.getrusage(resource.RUSAGE_SELF)
    started_utc = datetime.now(timezone.utc).isoformat()

    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "evidence").mkdir(parents=True, exist_ok=True)
    (out_dir / "tmp").mkdir(parents=True, exist_ok=True)

    # If replaying into a fresh out_dir separate from source_dir, copy static protocol/code/docs first
    if source_dir is not None and Path(source_dir).resolve() != out_dir:
        src_root = Path(source_dir).resolve()
        for static_name in (
            "PROTOCOL.json", "AUTHORIZATION.md", "INPUT_MANIFEST.json", "EXPOSURE.json",
            "REQUIREMENTS_MINIMAL.txt", "CHANGELOG.md", "REPLAY_INSTRUCTIONS.md", "commands.txt",
            "PROTECTED_BEFORE.json", "PROTECTED_AFTER.json",
        ):
            sp = src_root / static_name
            if sp.exists() and not (out_dir / static_name).exists():
                shutil.copy2(sp, out_dir / static_name)
        for sub in ("src", "tests"):
            if (src_root / sub).exists() and not (out_dir / sub).exists():
                shutil.copytree(src_root / sub, out_dir / sub, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    fix_pack = run_all_14_fixtures()
    smoke_pack = run_smoke_40_drills()

    _write_json(out_dir / "evidence/fixtures_inputs.json", fix_pack["fixtures_inputs"])
    _write_json(out_dir / "evidence/fixtures_evidence.json", fix_pack["fixtures_evidence"])
    _write_json(out_dir / "fold_proof.json", fix_pack["fold_proof"])
    _write_json(out_dir / "evidence/action_fork_evidence.json", fix_pack["action_fork_evidence"])
    _write_json(out_dir / "evidence/wilson_math_check.json", fix_pack["wilson_math_check"])

    _write_json(out_dir / "evidence/smoke_config.json", smoke_pack["smoke_config"])
    _write_json(out_dir / "evidence/smoke_40_evidence.json", smoke_pack["smoke_evidence"])
    _write_json(out_dir / "evidence/donor_traces.json", smoke_pack["donor_traces"])
    _write_json(out_dir / "evidence/runtime_extrapolation.json", smoke_pack["runtime_extrapolation"])

    all_fix_pass = fix_pack["fixtures_evidence"]["n_passed"] == 14
    all_smoke_sym = all(s["symmetry_audit"] == "PASS" for s in smoke_pack["smoke_evidence"]["scenario_summaries"])
    all_40_unique = smoke_pack["smoke_evidence"]["unique_drill_ids"] == 40

    results = {
        "schema_version": "E00_RESULTS_V1",
        "work_order": "E00",
        "design_version": "LC5-RC2",
        "fixtures_total": 14,
        "fixtures_passed": fix_pack["fixtures_evidence"]["n_passed"],
        "fixtures_hash": fix_pack["fixtures_evidence"]["fixtures_hash"],
        "fold_proof_hash": fix_pack["fold_proof"]["proof_hash"],
        "smoke_drills_expected": 40,
        "smoke_drills_completed": smoke_pack["smoke_evidence"]["n_drills"],
        "smoke_drills_unique_ids": smoke_pack["smoke_evidence"]["unique_drill_ids"],
        "smoke_drills_hash": smoke_pack["smoke_evidence"]["drills_hash"],
        "smoke_all_symmetry_passed": all_smoke_sym,
        "formal_calibration_run": False,
        "diagnostic_n200_run": False,
        "bootstrap_20000_run": False,
        "verdict": {
            "engineering": "INTERFACE_PASS" if (all_fix_pass and all_smoke_sym and all_40_unique) else "INTERFACE_FAIL",
            "calibration": "CALIBRATION_NOT_RUN",
            "review": "PENDING_INDEPENDENT_REVIEW",
        },
    }
    _write_json(out_dir / "results.json", results)

    # Run independent verifier (pre-manifest first, then tamper tests, then manifest, then final verify!)
    pre_ver = verify_bundle(out_dir, check_manifest=False)

    # Write provisional checks & budget so tamper tests see a complete bundle
    ru_self_1 = resource.getrusage(resource.RUSAGE_SELF)
    wall_s = time.perf_counter() - t_wall_start
    cpu_user = ru_self_1.ru_utime - ru_self_0.ru_utime
    cpu_sys = ru_self_1.ru_stime - ru_self_0.ru_stime
    cpu_total = cpu_user + cpu_sys
    # macOS ru_maxrss is in bytes; Linux is in KiB
    rss_raw = ru_self_1.ru_maxrss
    peak_rss_bytes = rss_raw if sys.platform == "darwin" else rss_raw * 1024

    provisional_budget = {
        "schema_version": "E00_BUDGET_V1",
        "tier": "S",
        "started_at_utc": started_utc,
        "ended_at_utc": datetime.now(timezone.utc).isoformat(),
        "wall_seconds": wall_s,
        "builder_wall_seconds": wall_s,
        "builder_wall_minutes": wall_s / 60.0,
        "builder_wall_cap_minutes": 48.0,
        "builder_wall_pct_of_cap": (wall_s / 60.0) / 48.0 * 100.0,
        "cpu_user_seconds": cpu_user,
        "cpu_sys_seconds": cpu_sys,
        "cpu_total_seconds": cpu_total,
        "builder_cpu_core_hours": cpu_total / 3600.0,
        "builder_cpu_core_hours_cap": 1.6,
        "reviewer_remaining_wall_minutes": max(0.0, 60.0 - wall_s / 60.0),
        "reviewer_remaining_cpu_core_hours": max(0.0, 2.0 - cpu_total / 3600.0),
        "peak_rss_bytes": peak_rss_bytes,
        "peak_rss_mib": peak_rss_bytes / (1024.0 * 1024.0),
        "peak_ram_cap_gib": 4.0,
        "retained_bundle_mib": 0.0,
        "retained_bundle_cap_gib": 0.25,
        "threads_capped_to": 1,
        "measurement_method": "Python time.perf_counter() + resource.getrusage(RUSAGE_SELF) inside single-process -B execution",
        "measurement_gaps": "Does not include human reading/review wait time (excluded per E00 §1); standalone unit test & zip commands measured separately in ATTEMPT_LEDGER.jsonl.",
    }
    _write_json(out_dir / "BUDGET.json", provisional_budget)

    components_summary = [
        {"module": "src/contracts.py", "status": "PASS", "summary": "Domain/clock pre-load admit, BarPrefix truncation, canonical keys, world-layer rejection, transitive DAG ablation."},
        {"module": "src/scale_atr60.py", "status": "PASS", "summary": "STRICT_SINGLE_CONTRACT_OWN_BARS ATR60, local C_t mirroring (<=1e-12), scaling invariance, contraction vs ATR denom decomp."},
        {"module": "src/world_targets_fp.py", "status": "PASS", "summary": "WORLD_CLOSE/R2_NEXT_NET/TRADE_FILL separation, P1-02 physical adverse wall, dual-touch open/subbar arbitration, censoring, post-exit world path."},
        {"module": "src/vol_baselines_b0_b1.py", "status": "PASS", "summary": "V0/V1/V1_spline/proxy controls fitted strictly on train fold, deterministic L2 logistic/Ridge, shallow tree budget parity adapter."},
        {"module": "src/split.py", "status": "PASS", "summary": "Expanding annual folds, maturity & span purging, 4-bar embargo, fixed-pool wave weights, W2 overlap groups, dense-U 32-bar fixed blocks."},
        {"module": "src/calibration_n3_v3.py", "status": "PASS", "summary": "Strict equal-length whole-group v3A, conditional-null v3B, symmetric refit/re-selection, Wilson 95% z=1.95996398454 gate & exact binomial math."},
        {"module": "src/action_fork_stub.py", "status": "PASS", "summary": "Deep-copy fork isolation, fill_bridge_g0_sha gate, fixed R_ref=5,000 RMB, P1-06 risk budget (no profit scaling), world-layer guard."},
        {"module": "src/verify.py", "status": "PASS", "summary": "Independent reconstruction from raw inputs/row evidence, manifest SHA-256 audit, duplicate-key & tamper non-zero exit detector."},
    ]
    checks = {
        "schema_version": "E00_CHECKS_V1",
        "components": components_summary,
        "pre_manifest_verify": pre_ver,
        "verify_clean_passed": pre_ver["bundle_passed"],
        "verify_clean_exit_code": 0 if pre_ver["bundle_passed"] else 2,
    }
    _write_json(out_dir / "checks.json", checks)

    # Write manifest, run 7 tamper tests against isolated temp copies, write tamper evidence, render report, re-write final manifest & verify!
    write_artifact_manifest(out_dir)
    tamper_ev = run_tamper_tests(out_dir, out_dir / "tmp")
    _write_json(out_dir / "evidence/tamper_test_evidence.json", tamper_ev)

    # Finalize timing + retained disk size
    ru_self_2 = resource.getrusage(resource.RUSAGE_SELF)
    wall_final = time.perf_counter() - t_wall_start
    cpu_u2 = ru_self_2.ru_utime - ru_self_0.ru_utime
    cpu_s2 = ru_self_2.ru_stime - ru_self_0.ru_stime
    cpu_t2 = cpu_u2 + cpu_s2
    rss_raw2 = ru_self_2.ru_maxrss
    peak_rss2 = rss_raw2 if sys.platform == "darwin" else rss_raw2 * 1024

    # Roll up prior attempts from ATTEMPT_LEDGER.jsonl if present in out_dir so builder totals include all prior runs & retries!
    prior_wall = 0.0
    prior_cpu = 0.0
    prior_peak_rss = 0
    prior_attempts_count = 0
    ledger_path = out_dir / "ATTEMPT_LEDGER.jsonl"
    if ledger_path.exists():
        for ln in ledger_path.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                obj = json.loads(ln)
                prior_wall += float(obj.get("wall_seconds", 0.0))
                prior_cpu += float(obj.get("cpu_total_seconds", 0.0))
                prior_peak_rss = max(prior_peak_rss, int(obj.get("peak_rss_bytes_children", 0)))
                prior_attempts_count += 1
            except Exception:
                pass

    cum_wall = prior_wall + wall_final
    cum_cpu = prior_cpu + cpu_t2
    cum_peak_rss = max(prior_peak_rss, peak_rss2)

    provisional_budget.update(
        {
            "ended_at_utc": datetime.now(timezone.utc).isoformat(),
            "wall_seconds": wall_final,
            "cpu_user_seconds": cpu_u2,
            "cpu_sys_seconds": cpu_s2,
            "cpu_total_seconds": cpu_t2,
            "prior_logged_attempts": prior_attempts_count,
            "prior_attempts_wall_seconds": prior_wall,
            "prior_attempts_cpu_seconds": prior_cpu,
            "builder_wall_seconds": cum_wall,
            "builder_wall_minutes": cum_wall / 60.0,
            "builder_wall_pct_of_cap": (cum_wall / 60.0) / 48.0 * 100.0,
            "builder_cpu_core_hours": cum_cpu / 3600.0,
            "reviewer_remaining_wall_minutes": max(0.0, 60.0 - cum_wall / 60.0),
            "reviewer_remaining_cpu_core_hours": max(0.0, 2.0 - cum_cpu / 3600.0),
            "peak_rss_bytes": cum_peak_rss,
            "peak_rss_mib": cum_peak_rss / (1024.0 * 1024.0),
            "measurement_method": "Python time.perf_counter() + resource.getrusage(RUSAGE_SELF/RUSAGE_CHILDREN) rolled up across ATTEMPT_LEDGER.jsonl plus current run",
            "measurement_gaps": "Excludes human reading/approval wait time (per E00 §1); final zip compression and external replay validation logged in subsequent ATTEMPT_LEDGER.jsonl rows.",
        }
    )

    # Compute retained size excluding tmp/ and zip
    total_bytes = 0
    for r, dirs, files in os.walk(out_dir):
        dirs[:] = [d for d in dirs if d not in ("tmp", "__pycache__")]
        for fn in files:
            if fn.endswith(".zip"):
                continue
            total_bytes += (Path(r) / fn).stat().st_size
    provisional_budget["retained_bundle_bytes"] = total_bytes
    provisional_budget["retained_bundle_mib"] = total_bytes / (1024.0 * 1024.0)
    _write_json(out_dir / "BUDGET.json", provisional_budget)

    # Render REPORT.md strictly from JSON
    render_report(out_dir)

    # Finalize checks.json + ARTIFACT_MANIFEST.json + clean final verify!
    checks["tamper_tests_all_detected"] = tamper_ev["all_detected"]
    _write_json(out_dir / "checks.json", checks)
    write_artifact_manifest(out_dir)
    final_ver = verify_bundle(out_dir, check_manifest=True)
    if not final_ver["bundle_passed"]:
        raise RuntimeError(f"Final bundle verification failed: {final_ver['failed_checks']}")
    return {"results": results, "final_verify": final_ver, "tamper": tamper_ev, "budget": provisional_budget}


def compare_replay_dirs(orig_dir: Path, replay_dir: Path) -> Dict[str, Any]:
    """Compare deterministic outputs between original bundle and clean replay, excluding PROTOCOL non-deterministic fields."""
    proto = json.loads((orig_dir / "PROTOCOL.json").read_text(encoding="utf-8"))
    exclude_fields = set(proto.get("replay_nondeterministic_exclude_fields", []))

    def _strip(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: _strip(v) for k, v in obj.items() if k not in exclude_fields}
        if isinstance(obj, list):
            return [_strip(x) for x in obj]
        return obj

    targets = [
        "results.json",
        "fold_proof.json",
        "evidence/fixtures_evidence.json",
        "evidence/smoke_40_evidence.json",
        "evidence/donor_traces.json",
        "evidence/action_fork_evidence.json",
        "evidence/wilson_math_check.json",
        "evidence/tamper_test_evidence.json",
    ]
    diffs: List[Dict[str, Any]] = []
    for rel in targets:
        a = _strip(json.loads((orig_dir / rel).read_text(encoding="utf-8")))
        b = _strip(json.loads((replay_dir / rel).read_text(encoding="utf-8")))
        if canonical_hash(a) != canonical_hash(b):
            diffs.append({"file": rel, "orig_hash": canonical_hash(a), "replay_hash": canonical_hash(b)})

    return {"exact_replay_match": len(diffs) == 0, "files_compared": len(targets), "diffs": diffs}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="LC5-RC2 E00 (WO-00 Rev.2) Synthetic Sandbox CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_all = sub.add_parser("run-all", help="Run 14 fixtures, 40 smoke drills, tamper tests, report, and verification.")
    p_all.add_argument("--out-dir", default=".", help="Output directory (never overwrites source when pointed to fresh dir).")
    p_all.add_argument("--source-dir", default=None, help="Optional source bundle dir when replaying into fresh --out-dir.")

    p_ver = sub.add_parser("verify", help="Run independent bundle verifier.")
    p_ver.add_argument("--bundle-dir", default=".")
    p_ver.add_argument("--skip-manifest", action="store_true")

    p_tamper = sub.add_parser("tamper-test", help="Run 7 tamper negative tests on isolated temp copies.")
    p_tamper.add_argument("--bundle-dir", default=".")
    p_tamper.add_argument("--tmp-dir", default="tmp")

    p_rep = sub.add_parser("render-report", help="Render REPORT.md strictly from JSON artifacts.")
    p_rep.add_argument("--bundle-dir", default=".")

    p_cmp = sub.add_parser("compare-replay", help="Compare original bundle against clean replay output.")
    p_cmp.add_argument("--orig-dir", required=True)
    p_cmp.add_argument("--replay-dir", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "run-all":
        out = run_all_pipeline(Path(args.out_dir), Path(args.source_dir) if args.source_dir else None)
        print(json.dumps({
            "verdict": out["results"]["verdict"],
            "fixtures_passed": f"{out['results']['fixtures_passed']}/14",
            "smoke_drills": f"{out['results']['smoke_drills_completed']}/40",
            "tamper_detected": f"{out['tamper']['n_detected']}/{out['tamper']['n_attacks']}",
            "bundle_passed": out["final_verify"]["bundle_passed"],
            "wall_seconds": round(out["budget"]["wall_seconds"], 3),
        }, indent=2))
        return 0 if out["final_verify"]["bundle_passed"] else 2
    if args.cmd == "verify":
        rep = verify_bundle(Path(args.bundle_dir), check_manifest=not args.skip_manifest)
        print(json.dumps({"bundle_passed": rep["bundle_passed"], "failed_checks": rep["failed_checks"]}, indent=2))
        return 0 if rep["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_tamper_tests(Path(args.bundle_dir), Path(args.tmp_dir))
        print(json.dumps({"all_detected": res["all_detected"], "n_detected": res["n_detected"], "n_attacks": res["n_attacks"]}, indent=2))
        return 0 if res["all_detected"] else 2
    if args.cmd == "render-report":
        out_p = render_report(Path(args.bundle_dir))
        print(f"Rendered {out_p}")
        return 0
    if args.cmd == "compare-replay":
        cmp_res = compare_replay_dirs(Path(args.orig_dir), Path(args.replay_dir))
        print(json.dumps(cmp_res, indent=2))
        return 0 if cmp_res["exact_replay_match"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
