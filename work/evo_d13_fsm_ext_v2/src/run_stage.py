#!/usr/bin/env python3
"""Stage execution entrypoint for D13-FSM-EXT-V2-01 (V1.1).

Implements Stage 0 (--stage S0) through Stage 4 (--stage S4):
- S0: Pre/post dual SHA-256 verification, firewall probes, stream alignment & <= 1e-12 reconciliation.
- S1: 11-MA equal-weight bilateral dynamics Parquet (182,048 x 117), observed-bar local kinematics .npz,
      and 4 acceptance gates -> evidence/s1_ma11_dynamics_audit.json.
- S2: 55-pair compact cross-clock tensor (.npz <= 25 MB), 10-adjacent-pair bilateral conduction Parquet
      (182,048 x 51), and acceptance gates 1a/1b/2/3 -> evidence/s2_pair55_audit.json.
- S3: Variable-K (2..11) parametric MA cascade & elastic phase-warp engine + 4 acceptance gates
      -> evidence/s3_parametric_engine_audit.json.
- S4: Frozen contracts, SCOPE.json, REPORT.md, ARTIFACT_MANIFEST.json, DELIVERY.json, commands.txt
      -> evidence/s4_closeout_summary.json.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding_v2 import (
    ALL_MA_PAIRS_55,
    AUTHORIZED_ADJACENT_PAIRS_10,
    CARD_ROOT,
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_DECISION_BARS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_SEGMENTS,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    REPO_ROOT,
    S0_MAX_RSS_MB,
    S0_MAX_WALLCLOCK_SEC,
    UPSTREAM_PATHS,
    UPSTREAM_SHA256_10,
    VERSION,
    WORK_ORDER_ID,
    RuntimeInputFirewall,
    verify_dual_sha256_match,
    verify_upstream_sha256,
)
from src.contracts_v2 import run_stage4_closeout
from src.ma11_line_dynamics_v2 import build_and_audit_stage1
from src.pair55_and_adj10_v2 import build_and_audit_stage2
from src.parametric_cascade_engine_v2 import run_stage3_audit
from src.segment_stream_loader import reconcile_stage0_stream


def get_peak_rss_mb() -> float:
    """Return process peak RSS in MiB (handling macOS bytes vs Linux KiB)."""
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if platform.system() == "Darwin":
        return raw / (1024.0 * 1024.0)
    return raw / 1024.0


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_stage0(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
    receipt_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute Stage 0 under RuntimeInputFirewall and emit s0_upstream_binding_receipt.json."""
    repo_root = Path(repo_root).resolve()
    card_root = Path(card_root).resolve()
    out_path = receipt_path if receipt_path is not None else (card_root / "evidence" / "s0_upstream_binding_receipt.json")

    started_utc = _utc_now_iso()
    t0 = time.perf_counter()

    firewall = RuntimeInputFirewall(card_root=card_root, repo_root=repo_root)

    with firewall.active_scope(stage="S0"):
        # 1. Pre-run 10-file SHA-256 verification
        sha_pre = verify_upstream_sha256(repo_root, phase="pre")

        # 2. Mandatory blacklist & confinement sentinel probes
        firewall_probes = firewall.run_blacklist_probes()
        if not firewall_probes["all_passed"]:
            raise RuntimeError(f"S0_FIREWALL_PROBE_FAILED:{firewall_probes}")

        # 3. Validate upstream contract JSONs through firewall
        with open(repo_root / UPSTREAM_PATHS["discovery_interface_v2"], "r", encoding="utf-8") as fh:
            di_doc = json.load(fh)
        with open(repo_root / UPSTREAM_PATHS["ext_table_schemas"], "r", encoding="utf-8") as fh:
            schema_doc = json.load(fh)
        contracts_summary = {
            "discovery_interface_field_count": len(di_doc.get("field_registry", {})),
            "ext_table_schemas_version": schema_doc.get("schema_version"),
            "ext_physical_table_count": schema_doc.get("physical_table_count"),
            "passed": (
                len(di_doc.get("field_registry", {})) > 0
                and schema_doc.get("physical_table_count") == 5
            ),
        }
        if not contracts_summary["passed"]:
            raise RuntimeError(f"S0_CONTRACT_SANITY_FAILED:{contracts_summary}")

        # 4. Full 106-segment stream alignment & <= 1e-12 reconciliation
        stream_reconciliation = reconcile_stage0_stream(repo_root=repo_root, firewall=firewall)
        if not stream_reconciliation["all_passed"]:
            raise RuntimeError("S0_STREAM_RECONCILIATION_FAILED")

        # 5. Post-run 10-file SHA-256 verification (pre == post == frozen expected)
        sha_post = verify_upstream_sha256(repo_root, phase="post")
        sha_dual = verify_dual_sha256_match(sha_pre, sha_post)

        # 6. Runtime resource & firewall cleanliness checks
        elapsed_sec = time.perf_counter() - t0
        peak_rss_mb = get_peak_rss_mb()
        wallclock_ok = elapsed_sec <= S0_MAX_WALLCLOCK_SEC
        rss_ok = peak_rss_mb <= S0_MAX_RSS_MB
        unexpected_denials_ok = len(firewall.unexpected_denials) == 0
        all_10_opened = len(firewall.opened_whitelisted_files) == len(UPSTREAM_SHA256_10)

        overall_passed = (
            sha_dual["all_passed"]
            and firewall_probes["all_passed"]
            and contracts_summary["passed"]
            and stream_reconciliation["all_passed"]
            and wallclock_ok
            and rss_ok
            and unexpected_denials_ok
            and all_10_opened
        )

        receipt: Dict[str, Any] = {
            "schema_version": "D13_FSM_EXT_V2_S0_RECEIPT_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "stage": "S0",
            "started_utc": started_utc,
            "finished_utc": _utc_now_iso(),
            "constants_locked": {
                "PRICE_SCALE": PRICE_SCALE,
                "PRE20_CUTOFF_TS": PRE20_CUTOFF_TS,
                "EXPECTED_DECISION_BARS": EXPECTED_DECISION_BARS,
                "EXPECTED_BILATERAL_ROWS": EXPECTED_BILATERAL_ROWS,
                "EXPECTED_OBSERVED_BARS": EXPECTED_OBSERVED_BARS,
                "EXPECTED_SEGMENTS": EXPECTED_SEGMENTS,
                "MA_PERIODS_11": list(MA_PERIODS_11),
                "AUTHORIZED_ADJACENT_PAIRS_10_COUNT": len(AUTHORIZED_ADJACENT_PAIRS_10),
                "ALL_MA_PAIRS_55_COUNT": len(ALL_MA_PAIRS_55),
                "FLOAT_ABS_TOL": FLOAT_ABS_TOL,
            },
            "upstream_sha256_dual_check": {
                "summary": sha_dual,
                "pre": sha_pre,
                "post": sha_post,
            },
            "runtime_input_firewall": {
                "blacklist_probes": firewall_probes,
                "opened_whitelisted_file_count": len(firewall.opened_whitelisted_files),
                "opened_whitelisted_files": sorted(firewall.opened_whitelisted_files),
                "all_10_upstream_files_accessed_via_firewall": all_10_opened,
                "unexpected_denial_count": len(firewall.unexpected_denials),
                "unexpected_denials": firewall.unexpected_denials,
                "passed": firewall_probes["all_passed"] and unexpected_denials_ok and all_10_opened,
            },
            "upstream_contracts": contracts_summary,
            "stream_reconciliation": stream_reconciliation,
            "performance": {
                "wallclock_sec": round(elapsed_sec, 4),
                "wallclock_budget_sec": S0_MAX_WALLCLOCK_SEC,
                "wallclock_within_budget": wallclock_ok,
                "peak_rss_mb": round(peak_rss_mb, 2),
                "peak_rss_budget_mb": S0_MAX_RSS_MB,
                "peak_rss_within_budget": rss_ok,
                "passed": wallclock_ok and rss_ok,
            },
            "overall_passed": overall_passed,
        }

        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
        out_path.write_text(payload, encoding="utf-8")

        if not overall_passed:
            raise RuntimeError(
                f"S0_RECEIPT_FAILED: wallclock={elapsed_sec:.3f}s (ok={wallclock_ok}), "
                f"rss={peak_rss_mb:.2f}MB (ok={rss_ok}), unexpected_denials={len(firewall.unexpected_denials)}"
            )

    return receipt


def run_stage1(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
    audit_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute Stage 1 under RuntimeInputFirewall and emit s1_ma11_dynamics_audit.json."""
    repo_root = Path(repo_root).resolve()
    card_root = Path(card_root).resolve()
    out_path = audit_path if audit_path is not None else (card_root / "evidence" / "s1_ma11_dynamics_audit.json")

    started_utc = _utc_now_iso()
    t0 = time.perf_counter()

    firewall = RuntimeInputFirewall(card_root=card_root, repo_root=repo_root)

    with firewall.active_scope(stage="S1"):
        # 1. Pre-run 10-file SHA-256 verification
        sha_pre = verify_upstream_sha256(repo_root, phase="pre")

        # 2. Firewall blacklist probes
        firewall_probes = firewall.run_blacklist_probes()
        if not firewall_probes["all_passed"]:
            raise RuntimeError(f"S1_FIREWALL_PROBE_FAILED:{firewall_probes}")

        # 3. Build Stage 1 Parquet + .npz and run all 4 acceptance gates
        s1_result = build_and_audit_stage1(
            repo_root=repo_root,
            card_root=card_root,
            firewall=firewall,
        )

        # 4. Post-run 10-file SHA-256 verification
        sha_post = verify_upstream_sha256(repo_root, phase="post")
        sha_dual = verify_dual_sha256_match(sha_pre, sha_post)

        elapsed_sec = time.perf_counter() - t0
        peak_rss_mb = get_peak_rss_mb()
        unexpected_denials_ok = len(firewall.unexpected_denials) == 0

        overall_passed = (
            sha_dual["all_passed"]
            and firewall_probes["all_passed"]
            and unexpected_denials_ok
            and s1_result["all_passed"]
        )

        audit: Dict[str, Any] = {
            "schema_version": "D13_FSM_EXT_V2_S1_AUDIT_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "stage": "S1",
            "started_utc": started_utc,
            "finished_utc": _utc_now_iso(),
            "upstream_sha256_dual_check": sha_dual,
            "runtime_input_firewall": {
                "blacklist_probes_passed": firewall_probes["probes_passed"],
                "blacklist_probes_total": firewall_probes["probes_total"],
                "all_probes_passed": firewall_probes["all_passed"],
                "unexpected_denial_count": len(firewall.unexpected_denials),
                "unexpected_denials": firewall.unexpected_denials,
                "passed": firewall_probes["all_passed"] and unexpected_denials_ok,
            },
            "outputs": s1_result["outputs"],
            "gate1_slope_active_drop_identity": s1_result["gate1_slope_active_drop_identity"],
            "gate2_bilateral_mirror_and_short_nonlinearity": s1_result["gate2_bilateral_mirror_and_short_nonlinearity"],
            "gate3_zero_amplitude_and_finiteness": s1_result["gate3_zero_amplitude_and_finiteness"],
            "gate4_causal_prefix_tampering_zero_diff": s1_result["gate4_causal_prefix_tampering_zero_diff"],
            "upstream_ext_v1_cross_check": s1_result["upstream_ext_v1_cross_check"],
            "performance": {
                "wallclock_sec": round(elapsed_sec, 4),
                "peak_rss_mb": round(peak_rss_mb, 2),
            },
            "overall_passed": overall_passed,
        }

        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
        out_path.write_text(payload, encoding="utf-8")

        if not overall_passed:
            raise RuntimeError(f"S1_AUDIT_FAILED: overall_passed={overall_passed}")

    return audit


def run_stage2(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
    audit_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute Stage 2 under RuntimeInputFirewall and emit s2_pair55_audit.json."""
    repo_root = Path(repo_root).resolve()
    card_root = Path(card_root).resolve()
    out_path = audit_path if audit_path is not None else (card_root / "evidence" / "s2_pair55_audit.json")

    started_utc = _utc_now_iso()
    t0 = time.perf_counter()

    firewall = RuntimeInputFirewall(card_root=card_root, repo_root=repo_root)

    with firewall.active_scope(stage="S2"):
        # 1. Pre-run 10-file SHA-256 verification
        sha_pre = verify_upstream_sha256(repo_root, phase="pre")

        # 2. Firewall blacklist probes
        firewall_probes = firewall.run_blacklist_probes()
        if not firewall_probes["all_passed"]:
            raise RuntimeError(f"S2_FIREWALL_PROBE_FAILED:{firewall_probes}")

        # 3. Build Stage 2 55-pair .npz + 10-adjacent Parquet and run all acceptance gates
        s2_result = build_and_audit_stage2(
            repo_root=repo_root,
            card_root=card_root,
            firewall=firewall,
        )

        # 4. Post-run 10-file SHA-256 verification
        sha_post = verify_upstream_sha256(repo_root, phase="post")
        sha_dual = verify_dual_sha256_match(sha_pre, sha_post)

        elapsed_sec = time.perf_counter() - t0
        peak_rss_mb = get_peak_rss_mb()
        unexpected_denials_ok = len(firewall.unexpected_denials) == 0

        overall_passed = (
            sha_dual["all_passed"]
            and firewall_probes["all_passed"]
            and unexpected_denials_ok
            and s2_result["all_passed"]
        )

        audit: Dict[str, Any] = {
            "schema_version": "D13_FSM_EXT_V2_S2_AUDIT_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "stage": "S2",
            "started_utc": started_utc,
            "finished_utc": _utc_now_iso(),
            "upstream_sha256_dual_check": sha_dual,
            "runtime_input_firewall": {
                "blacklist_probes_passed": firewall_probes["probes_passed"],
                "blacklist_probes_total": firewall_probes["probes_total"],
                "all_probes_passed": firewall_probes["all_passed"],
                "unexpected_denial_count": len(firewall.unexpected_denials),
                "unexpected_denials": firewall.unexpected_denials,
                "passed": firewall_probes["all_passed"] and unexpected_denials_ok,
            },
            "outputs": s2_result["outputs"],
            "gate1a_flat_step_gap_benchmark": s2_result["gate1a_flat_step_gap_benchmark"],
            "gate1b_symmetric_v_bottom_benchmark": s2_result["gate1b_symmetric_v_bottom_benchmark"],
            "gate2_pair55_completeness_size_and_mirror": s2_result["gate2_pair55_completeness_size_and_mirror"],
            "gate3_causal_prefix_tampering_zero_leakage": s2_result["gate3_causal_prefix_tampering_zero_leakage"],
            "performance": {
                "wallclock_sec": round(elapsed_sec, 4),
                "peak_rss_mb": round(peak_rss_mb, 2),
            },
            "overall_passed": overall_passed,
        }

        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
        out_path.write_text(payload, encoding="utf-8")

        if not overall_passed:
            raise RuntimeError(f"S2_AUDIT_FAILED: overall_passed={overall_passed}")

    return audit


def run_stage3(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
    audit_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute Stage 3 under RuntimeInputFirewall and emit s3_parametric_engine_audit.json."""
    repo_root = Path(repo_root).resolve()
    card_root = Path(card_root).resolve()
    out_path = audit_path if audit_path is not None else (card_root / "evidence" / "s3_parametric_engine_audit.json")

    started_utc = _utc_now_iso()
    t0 = time.perf_counter()

    firewall = RuntimeInputFirewall(card_root=card_root, repo_root=repo_root)

    with firewall.active_scope(stage="S3"):
        # 1. Pre-run 10-file SHA-256 verification
        sha_pre = verify_upstream_sha256(repo_root, phase="pre")

        # 2. Firewall blacklist probes
        firewall_probes = firewall.run_blacklist_probes()
        if not firewall_probes["all_passed"]:
            raise RuntimeError(f"S3_FIREWALL_PROBE_FAILED:{firewall_probes}")

        # 3. Run Stage 3 parametric engine & 4 acceptance gates
        s3_result = run_stage3_audit(
            repo_root=repo_root,
            card_root=card_root,
            firewall=firewall,
            get_rss_mb_fn=get_peak_rss_mb,
        )

        # 4. Post-run 10-file SHA-256 verification
        sha_post = verify_upstream_sha256(repo_root, phase="post")
        sha_dual = verify_dual_sha256_match(sha_pre, sha_post)

        elapsed_sec = time.perf_counter() - t0
        peak_rss_mb = get_peak_rss_mb()
        unexpected_denials_ok = len(firewall.unexpected_denials) == 0
        rss_ok = peak_rss_mb <= 950.0

        overall_passed = (
            sha_dual["all_passed"]
            and firewall_probes["all_passed"]
            and unexpected_denials_ok
            and rss_ok
            and s3_result["all_passed"]
        )

        audit: Dict[str, Any] = {
            "schema_version": "D13_FSM_EXT_V2_S3_AUDIT_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "stage": "S3",
            "started_utc": started_utc,
            "finished_utc": _utc_now_iso(),
            "upstream_sha256_dual_check": sha_dual,
            "runtime_input_firewall": {
                "blacklist_probes_passed": firewall_probes["probes_passed"],
                "blacklist_probes_total": firewall_probes["probes_total"],
                "all_probes_passed": firewall_probes["all_passed"],
                "unexpected_denial_count": len(firewall.unexpected_denials),
                "unexpected_denials": firewall.unexpected_denials,
                "passed": firewall_probes["all_passed"] and unexpected_denials_ok,
            },
            "coherent_tuple_enumeration": s3_result["coherent_tuple_enumeration"],
            "gate1_variable_k_zero_nan_latency_memory": s3_result["gate1_variable_k_zero_nan_latency_memory"],
            "gate2_elastic_phase_alignment": s3_result["gate2_elastic_phase_alignment"],
            "gate3_slot1_vs_slot6_variance_balance": s3_result["gate3_slot1_vs_slot6_variance_balance"],
            "gate4_abort_ebb_mirror_and_tampering": s3_result["gate4_abort_ebb_mirror_and_tampering"],
            "performance": {
                "wallclock_sec": round(elapsed_sec, 4),
                "peak_rss_mb": round(peak_rss_mb, 2),
                "peak_rss_budget_mb": 950.0,
                "peak_rss_within_budget": rss_ok,
            },
            "overall_passed": overall_passed,
        }

        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
        out_path.write_text(payload, encoding="utf-8")

        if not overall_passed:
            raise RuntimeError(f"S3_AUDIT_FAILED: overall_passed={overall_passed}, rss={peak_rss_mb:.2f}MB")

    return audit


def run_stage4(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
) -> Dict[str, Any]:
    """Execute Stage 4 closeout (contracts, SCOPE, REPORT.md, manifest, delivery seal)."""
    return run_stage4_closeout(
        repo_root=repo_root,
        card_root=card_root,
        get_rss_mb_fn=get_peak_rss_mb,
    )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="D13-FSM-EXT-V2-01 Stage runner (S0..S4).")
    parser.add_argument("--stage", required=True, help="Stage identifier to execute (S0, S1, S2, S3, or S4).")
    args = parser.parse_args(argv)

    stage = str(args.stage).strip().upper()
    if stage == "S0":
        receipt = run_stage0()
        summary = {
            "work_order_id": receipt["work_order_id"],
            "version": receipt["version"],
            "stage": receipt["stage"],
            "overall_passed": receipt["overall_passed"],
            "sha256_dual_10_files": receipt["upstream_sha256_dual_check"]["summary"]["all_passed"],
            "firewall_probes_passed": (
                f"{receipt['runtime_input_firewall']['blacklist_probes']['probes_passed']}/"
                f"{receipt['runtime_input_firewall']['blacklist_probes']['probes_total']}"
            ),
            "segments": receipt["stream_reconciliation"]["cardinalities"]["segments"],
            "observed_bars": receipt["stream_reconciliation"]["cardinalities"]["observed_bars"],
            "decision_bars": receipt["stream_reconciliation"]["cardinalities"]["decision_bars"],
            "dist_close_max_abs_error": receipt["stream_reconciliation"]["dist_close_reconciliation_11"]["overall_max_abs_error"],
            "er_max_abs_error": receipt["stream_reconciliation"]["er_reconciliation_10"]["overall_max_abs_error"],
            "wallclock_sec": receipt["performance"]["wallclock_sec"],
            "peak_rss_mb": receipt["performance"]["peak_rss_mb"],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if stage == "S1":
        audit = run_stage1()
        summary = {
            "work_order_id": audit["work_order_id"],
            "version": audit["version"],
            "stage": audit["stage"],
            "overall_passed": audit["overall_passed"],
            "parquet_rows": audit["outputs"]["parquet_rows"],
            "parquet_columns": audit["outputs"]["parquet_columns"],
            "npz_observed_bars": audit["outputs"]["npz_observed_bars"],
            "gate1_max_err": audit["gate1_slope_active_drop_identity"]["overall_max_abs_error"],
            "gate1_violations": audit["gate1_slope_active_drop_identity"]["violation_count"],
            "gate2_segments": audit["gate2_bilateral_mirror_and_short_nonlinearity"]["segments_tested_count"],
            "gate2_cont_max_err": audit["gate2_bilateral_mirror_and_short_nonlinearity"]["continuous_max_abs_error"],
            "gate2_int_bool_diff": (
                audit["gate2_bilateral_mirror_and_short_nonlinearity"]["int_mismatch_count"]
                + audit["gate2_bilateral_mirror_and_short_nonlinearity"]["bool_mismatch_count"]
            ),
            "gate3_ready_nan_inf": (
                audit["gate3_zero_amplitude_and_finiteness"]["parquet_ready_nan_count"]
                + audit["gate3_zero_amplitude_and_finiteness"]["parquet_ready_inf_count"]
                + audit["gate3_zero_amplitude_and_finiteness"]["npz_nan_count"]
                + audit["gate3_zero_amplitude_and_finiteness"]["npz_inf_count"]
            ),
            "gate4_cutoffs": audit["gate4_causal_prefix_tampering_zero_diff"]["cutoffs_tested"],
            "gate4_max_diff": max(
                audit["gate4_causal_prefix_tampering_zero_diff"]["bilateral_prefix_max_abs_diff"],
                audit["gate4_causal_prefix_tampering_zero_diff"]["npz_prefix_max_abs_diff"],
            ),
            "wallclock_sec": audit["performance"]["wallclock_sec"],
            "peak_rss_mb": audit["performance"]["peak_rss_mb"],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if stage == "S2":
        audit = run_stage2()
        summary = {
            "work_order_id": audit["work_order_id"],
            "version": audit["version"],
            "stage": audit["stage"],
            "overall_passed": audit["overall_passed"],
            "pair55_npz_size_mb": audit["outputs"]["pair55_npz_size_mb"],
            "adj10_parquet_rows": audit["outputs"]["adj10_parquet_rows"],
            "adj10_parquet_columns": audit["outputs"]["adj10_parquet_columns"],
            "gate1a_passed": audit["gate1a_flat_step_gap_benchmark"]["passed"],
            "gate1b_passed": audit["gate1b_symmetric_v_bottom_benchmark"]["passed"],
            "gate2_segments": audit["gate2_pair55_completeness_size_and_mirror"]["segments_tested_count"],
            "gate2_clock55_diff": audit["gate2_pair55_completeness_size_and_mirror"]["pair55_clock_tensor_diff_count"],
            "gate2_cont_max_err": audit["gate2_pair55_completeness_size_and_mirror"]["conduction_continuous_max_abs_error"],
            "gate3_cutoffs": audit["gate3_causal_prefix_tampering_zero_leakage"]["cutoffs_tested"],
            "gate3_clock55_diff": audit["gate3_causal_prefix_tampering_zero_leakage"]["pair55_clock_prefix_diff_count"],
            "gate3_adj10_max_diff": audit["gate3_causal_prefix_tampering_zero_leakage"]["adj10_continuous_prefix_max_abs_diff"],
            "wallclock_sec": audit["performance"]["wallclock_sec"],
            "peak_rss_mb": audit["performance"]["peak_rss_mb"],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if stage == "S3":
        audit = run_stage3()
        g1 = audit["gate1_variable_k_zero_nan_latency_memory"]
        g2 = audit["gate2_elastic_phase_alignment"]
        g3 = audit["gate3_slot1_vs_slot6_variance_balance"]
        g4 = audit["gate4_abort_ebb_mirror_and_tampering"]
        summary = {
            "work_order_id": audit["work_order_id"],
            "version": audit["version"],
            "stage": audit["stage"],
            "overall_passed": audit["overall_passed"],
            "coherent_tuples_total": audit["coherent_tuple_enumeration"]["total_tuples"],
            "workspace_arrays_mb": g1["workspace_arrays_mb"],
            "workspace_rss_delta_mb": g1["workspace_rss_delta_mb"],
            "mean_eval_ms": g1["mean_eval_cascade_ms"],
            "mean_phase_warp_ms": g1["mean_phase_warp_ms"],
            "gate1_nan_inf": g1["total_nan_count"] + g1["total_inf_count"],
            "gate2_cos_fast_vs_slow": g2["phase_warp_cosine_fast_vs_slow"],
            "gate2_cos_uniform_base": g2["uniform_window_baseline_cosine"],
            "gate3_passed": g3["passed"],
            "gate4_mirror_f64_err": g4["bilateral_mirror_check"]["float64_feature_max_abs_error"],
            "gate4_mirror_f32_err": g4["bilateral_mirror_check"]["float32_tensor_max_abs_error"],
            "gate4_tamper_max_diff": max(
                g4["causal_prefix_tampering_30"]["eval_prefix_max_abs_diff"],
                g4["causal_prefix_tampering_30"]["tensor_prefix_max_abs_diff"],
            ),
            "wallclock_sec": audit["performance"]["wallclock_sec"],
            "peak_rss_mb": audit["performance"]["peak_rss_mb"],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if stage == "S4":
        summary_doc = run_stage4()
        out = {
            "work_order_id": summary_doc["work_order_id"],
            "version": summary_doc["version"],
            "stage": summary_doc["stage"],
            "overall_passed": summary_doc["overall_passed"],
            "card_protocol_hash": summary_doc["card_protocol_hash"],
            "upstream_sha256_dual_10": summary_doc["upstream_sha256_dual_check"]["all_passed"],
            "main_ledger_untouched": summary_doc["main_ledger_check"]["untouched"],
            "physical_parquet_tables": summary_doc["artifacts_summary"]["physical_parquet_table_count"],
            "materialized_features": summary_doc["artifacts_summary"]["materialized_non_identity_feature_count"],
            "contracts_v2_src_ratio": summary_doc["code_budget"]["contracts_v2_src_ratio"],
            "total_python_lines": summary_doc["code_budget"]["total_python_lines"],
            "wallclock_sec": summary_doc["performance"]["wallclock_sec"],
            "peak_rss_mb": summary_doc["performance"]["peak_rss_mb"],
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    raise SystemExit(f"ERROR: Unknown stage '{stage}'. Valid values: S0, S1, S2, S3, S4.")


if __name__ == "__main__":
    raise SystemExit(main())
