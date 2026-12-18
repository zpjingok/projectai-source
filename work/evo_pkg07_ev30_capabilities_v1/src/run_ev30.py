"""Parent orchestrator (`/usr/bin/python3 -B`, Python 3.9.6 pure stdlib) for
`LC5-EVO-D1.2 / D-88 CP-4 / Container 4B / Package 07 (EV30 Account Action & Risk Capability Matrix · Pure G0)`.

Executes:
  1. Runtime `sys.addaudithook` installation & live sentinel probes (including `ADV-RT-PKG05-01` A24/T5,
     OOT_2025, Vault_2026, quant_lib, e08_backtest/core_v1, network lock).
  2. Audited subprocess `ev30_worker.py` (`./.venv/bin/python3 -B`) replaying EV03's `< 1704067200` D10
     `A2_SB1_MainTF` stream (`28,963` signals -> `6,425` fills) in `LEGACY_COMPAT` & `EV30_UNIFIED_PORTFOLIO_1R`.
  3. Pure-stdlib `ev30_adapter` mandatory counterexample suite (`T10..T14`, `G-NEW-02`, `X05`, `L704`,
     partial fill/cancel, duplicate signal/double stop, `ADV-EV30-01`, `ADV-RT-EV03-01..04`, legacy `BLOCKED`).
  4. Independent certification of all 6 capability stamps (NEVER letting one PASS unlock another!).
  5. Deterministic evidence JSON generation (`capability_matrix.json`, `causal_wave_map.json`,
     `risk_ledger.json`, `old_new_diff.json`, `counterexamples_ev30.json`, `checks.json`) +
     `file_access_trace.jsonl` (`ADV-RT-EV16-01`: `parent_events + worker_events == trace_total_events`).
"""
from __future__ import annotations

import argparse
import datetime as dt
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import core_v2.guards as guards  # noqa: E402
from core_v2.data import require_repo_root  # noqa: E402
from ev30_adapter import __version__ as ADAPTER_VERSION  # noqa: E402
from ev30_adapter.config import (  # noqa: E402
    FROZEN_PORTFOLIO_RISK_CONFIG,
    PORTFOLIO_SIM_STATIC_PROVENANCE,
)
from ev30_adapter.counterexamples import run_all_ev30_counterexamples  # noqa: E402

REPO_ROOT = require_repo_root()


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rss_bytes() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def write_json_canonical(path: Path, obj: Any) -> str:
    txt = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(txt, encoding="utf-8")
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def run_parent_sentinel_probes(ctrl: guards.RuntimeAuditController) -> Dict[str, bool]:
    """Verify runtime guards & `ADV-RT-PKG05-01` actively block locked domains & forbidden tokens."""
    probes = {
        "blocked_adv_rt_pkg05_01_a24_dir": False,
        "blocked_adv_rt_pkg05_01_t5_dir": False,
        "blocked_oot_2025": False,
        "blocked_vault_2026": False,
        "blocked_quant_lib_runtime_open": False,
        "blocked_core_v1_runtime_open": False,
        "blocked_runs_evolution_ledger": False,
        "blocked_sealed_pkg05_unregistered": False,
    }
    with ctrl.sentinel_probe_context():
        # ADV-RT-PKG05-01 path token checks (poisoned whitelist test)
        try:
            guards.validate_input_path("market-data/A24/probe.parquet", ["market-data/A24/probe.parquet"], REPO_ROOT)
        except guards.LockedDomainViolationError:
            probes["blocked_adv_rt_pkg05_01_a24_dir"] = True
        try:
            guards.validate_input_path("market-data/T5/probe.parquet", ["market-data/T5/probe.parquet"], REPO_ROOT)
        except guards.LockedDomainViolationError:
            probes["blocked_adv_rt_pkg05_01_t5_dir"] = True
        try:
            guards.validate_input_path("market-data/OOT_2025/probe.parquet", ["market-data/OOT_2025/probe.parquet"], REPO_ROOT)
        except guards.LockedDomainViolationError:
            probes["blocked_oot_2025"] = True
        try:
            guards.validate_input_path("market-data/Vault_2026/probe.parquet", ["market-data/Vault_2026/probe.parquet"], REPO_ROOT)
        except guards.LockedDomainViolationError:
            probes["blocked_vault_2026"] = True

        # Live runtime hook open attempts against locked domains
        for key, rel in (
            ("blocked_quant_lib_runtime_open", "quant_lib/self_learner/portfolio_sim.py"),
            ("blocked_core_v1_runtime_open", "e08_backtest/core_v1/sim.py"),
            ("blocked_runs_evolution_ledger", "runs/evolution_ledger.jsonl"),
            ("blocked_sealed_pkg05_unregistered", "work/evo_pkg05_ev14_ev13_v1/PROTOCOL.json"),
        ):
            try:
                with (REPO_ROOT / rel).open("r", encoding="utf-8"):
                    pass
            except guards.LockedDomainViolationError:
                probes[key] = True
    return probes


def build_capability_matrix(
    proto: Dict[str, Any],
    wres: Dict[str, Any],
    ce_doc: Dict[str, Any],
) -> Dict[str, Any]:
    """Independently certify all 6 EV30 capability stamps (ZERO cross-unlock!)."""
    leg = wres["legacy_compat_parity"]
    by_ce = {c["id"]: c for c in ce_doc["cases"]}

    def _ce_ok(cid: str) -> bool:
        return bool(by_ce.get(cid, {}).get("passed", False))

    stamps: List[Dict[str, Any]] = [
        {
            "capability_id": "LEGACY_COMPAT",
            "independent_gate_passed": bool(leg["parity_100pct_passed"] and _ce_ok("CE_ADV_EV30_01_AND_RT_EV03_01_04_AND_LEGACY_BLOCKED")),
            "status": "CERTIFIED_G0_PENDING_REVIEW" if leg["parity_100pct_passed"] else "FAIL",
            "adapter_version": ADAPTER_VERSION,
            "mother_pool": "A2_SB1_MainTF (D10 < 1704067200)",
            "allowed_actions": ["EV03_EXACT_COMPAT_SINGLE_SLOT_ENTRY_AND_EXIT"],
            "cutoff_shanghai_exclusive": 1704067200,
            "does_not_unlock": ["INITIAL_SIZE", "REOPEN_SAME_WAVE", "ADD_PROTECTED", "PARTIAL", "SPLIT_SLEEVE", "PRIORITY"],
            "legacy_restricted_actions_disposition": "EXPLICIT_BLOCKED_NEVER_ZERO_EFFECT",
            "verification_summary": {
                "signals_matched": "%d/%d" % (leg["total_signals_ev30_legacy_compat"] - leg["signal_by_signal_mismatches"], leg["total_signals_ev03"]),
                "trades_matched": "%d/%d" % (leg["total_fills_ev30_legacy_compat"] - leg["trade_by_trade_mismatches"], leg["total_fills_ev03"]),
                "days_matched": "%d/%d" % (leg["trading_days_compared"] - leg["day_by_day_mismatches"], leg["trading_days_compared"]),
                "end_equity_cny": leg["end_equity_cny"],
                "conservation_residual_cny": leg["conservation"]["cumulative_conservation_residual_decimal_cny"],
            },
        },
        {
            "capability_id": "INITIAL_SIZE",
            "independent_gate_passed": bool(_ce_ok("T10") and _ce_ok("CE_L704_ARITH") and _ce_ok("CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP") and wres["ev30_unified_replay"]["conservation"]["passed"]),
            "status": "CERTIFIED_G0_PENDING_REVIEW" if (_ce_ok("T10") and _ce_ok("CE_L704_ARITH") and _ce_ok("CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP")) else "FAIL",
            "adapter_version": ADAPTER_VERSION,
            "mother_pool": "D10 (< 1704067200) + Synthetic D1.2 §9.3 L704 & §8.2 T10",
            "allowed_actions": ["INITIAL_TIER_0_0P25_0P50_0P75_1P0_WITH_0P25_GATE_BEFORE_INT_FLOOR"],
            "cutoff_shanghai_exclusive": 1704067200,
            "does_not_unlock": ["REOPEN_SAME_WAVE", "ADD_PROTECTED", "PARTIAL", "SPLIT_SLEEVE", "PRIORITY"],
            "legacy_mode_status": "BLOCKED_LEGACY_RESTRICTION_INITIAL_SIZE",
            "verification_summary": {
                "request_tiers": ["0", "0.25", "0.50", "0.75", "1.0"],
                "min_request_gate_before_floor": "0.25",
                "rounding_slack_refunded": False,
                "l704_full_lots": by_ce["CE_L704_ARITH"]["observed"]["full_lots"],
                "l704_half_lots": by_ce["CE_L704_ARITH"]["observed"]["scenario_a_stop_90"]["half_lots"],
                "l704_episode_stop90_cny": by_ce["CE_L704_ARITH"]["observed"]["scenario_a_stop_90"]["episode_net_cny"],
                "l704_episode_gap89_cny": by_ce["CE_L704_ARITH"]["observed"]["scenario_b_gap_89"]["episode_net_cny"],
                "l704_full_then_trim_reopen_status": by_ce["CE_L704_ARITH"]["observed"]["full_reopen_status"],
            },
        },
        {
            "capability_id": "REOPEN_SAME_WAVE",
            "independent_gate_passed": bool(_ce_ok("T10") and _ce_ok("T11") and _ce_ok("T12") and _ce_ok("CE_L704_ARITH") and _ce_ok("CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP") and wres["causal_wave_map"]["passed"]),
            "status": "CERTIFIED_G0_PENDING_REVIEW" if (_ce_ok("T11") and _ce_ok("T12") and wres["causal_wave_map"]["passed"]) else "FAIL",
            "adapter_version": ADAPTER_VERSION,
            "mother_pool": "D10 (< 1704067200) causal wave stream + Synthetic T10/T11/T12/L704",
            "allowed_actions": ["AUTHORIZED_PRIMARY_SUCCESSOR_REOPEN_ON_CAUSAL_WAVE_LE_1R"],
            "cutoff_shanghai_exclusive": 1704067200,
            "does_not_unlock": ["ADD_PROTECTED", "PARTIAL", "SPLIT_SLEEVE", "PRIORITY"],
            "legacy_mode_status": "BLOCKED_LEGACY_RESTRICTION_REOPEN_SAME_WAVE",
            "verification_summary": {
                "causal_wave_prefix_invariant": wres["causal_wave_map"]["prefix_invariance_verification"]["prefix_invariant"],
                "wave_spoofing_rejected": by_ce["T11"]["observed"]["wave_spoof_status"],
                "reopen_after_1r_breakeven_rejected": by_ce["T11"]["observed"]["reopen_after_1r_status"],
                "duplicate_signal_rejected": by_ce["CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP"]["observed"]["duplicate_signal_status"],
                "double_stop_third_entry_rejected": by_ce["CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP"]["observed"]["double_stop_third_entry_status"],
            },
        },
        {
            "capability_id": "ADD_PROTECTED",
            "independent_gate_passed": bool(_ce_ok("X05")),
            "status": "CERTIFIED_G0_PENDING_REVIEW" if _ce_ok("X05") else "FAIL",
            "adapter_version": ADAPTER_VERSION,
            "mother_pool": "Synthetic X05 dual-leg protected add & next-open gap overshoot stress",
            "allowed_actions": ["SAME_DIRECTION_SECOND_LEG_AFTER_ACTIVE_IN_FORCE_COST_PROTECTED_STOP"],
            "cutoff_shanghai_exclusive": 1704067200,
            "does_not_unlock": ["REOPEN_SAME_WAVE", "PARTIAL", "SPLIT_SLEEVE", "PRIORITY"],
            "legacy_mode_status": "BLOCKED_LEGACY_RESTRICTION_ADD_PROTECTED",
            "verification_summary": {
                "pending_stop_modify_rejected": by_ce["X05"]["observed"]["pending_stop_add_status"],
                "active_stop_add_capped_at_remaining_u": by_ce["X05"]["observed"]["active_stop_add_allocated_u"],
                "joint_gap_stress_cny": by_ce["X05"]["observed"]["joint_gap_stress_cny"],
                "dual_leg_actual_gap_net_pnl_cny": by_ce["X05"]["observed"]["dual_leg_actual_gap_net_pnl_cny"],
                "three_tier_active_weights": {"lt_0p08R": "1.0", "ge_0p08R": "0.50", "ge_1p00R": "0.35"},
            },
        },
        {
            "capability_id": "PARTIAL_AND_SPLIT_SLEEVE",
            "independent_gate_passed": bool(_ce_ok("T13") and _ce_ok("G-NEW-02")),
            "status": "CERTIFIED_G0_PENDING_REVIEW" if (_ce_ok("T13") and _ce_ok("G-NEW-02")) else "FAIL",
            "adapter_version": ADAPTER_VERSION,
            "mother_pool": "Synthetic T13 & G-NEW-02 (separately gated PARTIAL_TRIM and SPLIT_SLEEVE)",
            "allowed_actions": [
                "PARTIAL_TRIM_FLOOR_HALF_WITH_RESTRICTED_1LOT_FALLBACK",
                "SPLIT_SLEEVE_0P50_CORE_0P25_TACTICAL_0P25_RESERVE_NO_BUDGET_RECYCLE",
            ],
            "cutoff_shanghai_exclusive": 1704067200,
            "does_not_unlock": ["REOPEN_SAME_WAVE", "ADD_PROTECTED", "PRIORITY"],
            "legacy_mode_status": {
                "PARTIAL": "BLOCKED_LEGACY_RESTRICTION_PARTIAL_TRIM",
                "SPLIT_SLEEVE": "BLOCKED_LEGACY_RESTRICTION_SPLIT_SLEEVE",
            },
            "sub_stamps": {
                "PARTIAL_TRIM": {
                    "passed": bool(_ce_ok("G-NEW-02") and by_ce["T13"]["observed"]["one_lot_trim_status"] == "RESTRICTED_1LOT"),
                    "one_lot_fallback_tag": by_ce["T13"]["observed"]["one_lot_trim_status"],
                    "g_new_02_mixed_mean_exact": by_ce["G-NEW-02"]["observed"]["mixed_mean_exact"],
                    "g_new_02_endpoint_mean_exact": by_ce["G-NEW-02"]["observed"]["endpoint_hold_mean"],
                    "zero_double_fee": by_ce["G-NEW-02"]["observed"]["zero_double_fee"],
                },
                "SPLIT_SLEEVE": {
                    "passed": bool(_ce_ok("T13")),
                    "core_lots": by_ce["T13"]["observed"]["split_core_lots"],
                    "tactical_lots": by_ce["T13"]["observed"]["split_tactical_lots"],
                    "deployed_after_tactical_exit": by_ce["T13"]["observed"]["deployed_after_tactical_exit"],
                    "remaining_reserve_after_tactical_exit": by_ce["T13"]["observed"]["remaining_reserve_after_tactical_exit"],
                    "second_reenter_after_1r_status": by_ce["T13"]["observed"]["second_reenter_after_1r_status"],
                },
            },
        },
        {
            "capability_id": "PRIORITY",
            "independent_gate_passed": bool(_ce_ok("T14") and _ce_ok("X05")),
            "status": "CERTIFIED_G0_PENDING_REVIEW" if (_ce_ok("T14") and _ce_ok("X05")) else "FAIL",
            "adapter_version": ADAPTER_VERSION,
            "mother_pool": "Synthetic T14 & X05 multi-symbol contention queue",
            "allowed_actions": ["DETERMINISTIC_SAME_TS_CONTENTION_QUEUE_NO_EARLY_EXIT_RELEASE_NO_FUTURE_PEEK"],
            "cutoff_shanghai_exclusive": 1704067200,
            "does_not_unlock": ["REOPEN_SAME_WAVE", "ADD_PROTECTED", "PARTIAL", "SPLIT_SLEEVE"],
            "legacy_mode_status": "BLOCKED_LEGACY_RESTRICTION_PRIORITY",
            "verification_summary": {
                "unfilled_exit_no_early_release": Decimal(by_ce["T14"]["observed"]["score_desc"]["unprot_before_batch"]) == Decimal("4.0"),
                "score_desc_winner": by_ce["T14"]["observed"]["score_desc"]["accepted_uids"],
                "reverse_order_winner": by_ce["T14"]["observed"]["reverse_order"]["accepted_uids"],
                "future_orders_unseen": by_ce["T14"]["observed"]["score_desc"]["future_unseen"],
                "displacement_counted_strictly_once": by_ce["T14"]["observed"]["counted_strictly_once"],
            },
        },
    ]

    all_6_passed = all(bool(s["independent_gate_passed"]) for s in stamps)
    return {
        "schema_version": "EV30_CAPABILITY_MATRIX_V1",
        "work_order": proto["work_order"],
        "gate": "G0",
        "adapter_version": ADAPTER_VERSION,
        "independent_certification_policy": "EACH_STAMP_CERTIFIED_INDEPENDENTLY_ZERO_CROSS_UNLOCK",
        "legacy_restriction_reporting_policy": "ZERO_FILLS_UNDER_LEGACY_RESTRICTIONS_RECORDED_AS_BLOCKED_NEVER_ZERO_EFFECT",
        "total_stamps": len(stamps),
        "certified_stamps_count": sum(1 for s in stamps if s["independent_gate_passed"]),
        "all_6_stamps_certified": all_6_passed,
        "stamps": stamps,
        "blocked_downstream_until_separate_authorization": [
            {
                "item_id": "EV31_EV32_EV33_EV34_EV35_EV36_SCIENTIFIC_EVAL",
                "status": "BLOCKED_REQUIRES_SEPARATE_WORK_ORDER_AND_X20_QUALIFICATION",
            },
            {
                "item_id": "V41_V43_V44_P50_LIVE_MONITOR_CUTOVER",
                "status": "BLOCKED_PURE_G0_ENGINEERING_ONLY_NEXT_NONE",
            },
            {
                "item_id": "OOT_2025_VAULT_2026_A24_T5_MT4",
                "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_D10_WHITELIST",
            },
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-tag", required=True)
    args = parser.parse_args()

    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    ts_start = utc_now_iso()

    proto = json.loads((SANDBOX_DIR / "PROTOCOL.json").read_text(encoding="utf-8"))
    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))

    # Install parent sys.addaudithook BEFORE running sentinel probes or subprocess worker
    ctrl = guards.install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel="work/evo_pkg07_ev30_capabilities_v1",
        proc_tag="parent_" + args.run_tag,
        is_subprocess=False,
        parent_os_pid=os.getpid(),
        allowed_parquet_rels=(),
        allowed_metadata_rels=(),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=["work/evo_pkg07_ev30_capabilities_v1/src/ev30_worker.py"],
        allow_subprocess_spawn=True,
        mode="production",
    )

    sentinel_probes = run_parent_sentinel_probes(ctrl)

    venv_py = REPO_ROOT / ".venv/bin/python3"
    worker_script = SANDBOX_DIR / "src/ev30_worker.py"
    sub_trace_tmp = SANDBOX_DIR / ("evidence/_sub_trace_" + args.run_tag + ".jsonl")
    sub_result_tmp = SANDBOX_DIR / ("evidence/_sub_result_" + args.run_tag + ".json")

    worker_req = {
        "parent_os_pid": os.getpid(),
        "worker_tag": "worker_" + args.run_tag,
        "trace_out": str(sub_trace_tmp),
        "result_json_out": str(sub_result_tmp),
    }
    proc = subprocess.run(
        [str(venv_py), "-B", str(worker_script)],
        input=json.dumps(worker_req, sort_keys=True),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("ev30_worker failed (rc=%d): %s\n%s" % (proc.returncode, proc.stderr, proc.stdout))

    wres = json.loads(sub_result_tmp.read_text(encoding="utf-8"))
    sub_trace_lines = [ln.strip() for ln in sub_trace_tmp.read_text(encoding="utf-8").splitlines() if ln.strip()]
    sub_trace_tmp.unlink()
    sub_result_tmp.unlink()

    # Run pure-stdlib EV30 synthetic counterexamples & independent AST scan
    ce_doc = run_all_ev30_counterexamples()
    ast_src = guards.audit_directory_ast(SANDBOX_DIR / "src", rel_base=SANDBOX_DIR)
    ast_tests = (
        guards.audit_directory_ast(SANDBOX_DIR / "tests", rel_base=SANDBOX_DIR)
        if (SANDBOX_DIR / "tests").is_dir()
        else {"files_checked": 0, "checked_files": [], "violation_count": 0, "violations": [], "passed": True}
    )
    combined_ast = {
        "files_checked": ast_src["files_checked"] + ast_tests["files_checked"],
        "checked_files": ast_src["checked_files"] + ast_tests["checked_files"],
        "violation_count": ast_src["violation_count"] + ast_tests["violation_count"],
        "violations": ast_src["violations"] + ast_tests["violations"],
        "passed": bool(ast_src["passed"] and ast_tests["passed"]),
    }

    ev_dir = SANDBOX_DIR / "evidence"
    cap_matrix = build_capability_matrix(proto, wres, ce_doc)
    causal_wave_doc = wres["causal_wave_map"]

    risk_ledger_doc = {
        "schema_version": "EV30_RISK_LEDGER_V1",
        "frozen_portfolio_risk_config": FROZEN_PORTFOLIO_RISK_CONFIG.to_frozen_dict(),
        "portfolio_sim_static_provenance": PORTFOLIO_SIM_STATIC_PROVENANCE,
        "dual_cap_formula": {
            "cap_loss_open_inflight": "max(0, 1 - L - U - Q)",
            "cap_cum_deployed_inflight": "max(0, 1 - cumulative_filled_deployed - Q)",
            "effective_remaining": "min(seg_cap_1, seg_cap_2, wave_cap_1, wave_cap_2)",
            "profits_and_breakeven_refund_deployed": False,
            "rounding_slack_refunded_to_wave": False,
            "cancel_releases_only_unfilled_Q": True,
        },
        "legacy_compat_d10_conservation": wres["legacy_compat_parity"]["conservation"],
        "ev30_unified_d10_conservation": wres["ev30_unified_replay"]["conservation"],
        "ev30_unified_d10_risk_book_peaks": {
            "total_committed_units": wres["ev30_unified_replay"]["total_committed_units"],
            "total_actual_integer_risk_units": wres["ev30_unified_replay"]["total_actual_integer_risk_units"],
            "total_rounding_slack_discarded_units": wres["ev30_unified_replay"]["total_rounding_slack_discarded_units"],
            "peak_open_unprotected_units": wres["ev30_unified_replay"]["peak_open_unprotected_units"],
            "peak_open_gross_units": wres["ev30_unified_replay"]["peak_open_gross_units"],
            "peak_open_by_sector_units": wres["ev30_unified_replay"]["peak_open_by_sector_units"],
            "peak_open_by_pair_units": wres["ev30_unified_replay"]["peak_open_by_pair_units"],
            "cap_invariants_all_held": wres["ev30_unified_replay"]["cap_invariants_all_held"],
        },
        "d1_2_sec9_3_l704_exact_arithmetic": [c for c in ce_doc["cases"] if c["id"] == "CE_L704_ARITH"][0]["observed"],
        "all_ledgers_conserved_lt_1e9": bool(
            wres["legacy_compat_parity"]["conservation"]["passed"]
            and wres["ev30_unified_replay"]["conservation"]["passed"]
            and wres["ev30_unified_replay"]["cap_invariants_all_held"]
        ),
    }

    old_new_diff_doc = {
        "schema_version": "EV30_OLD_NEW_DIFF_V1",
        "legacy_compat_vs_ev03_parity": {
            k: v for k, v in wres["legacy_compat_parity"].items() if k != "conservation"
        },
        "legacy_compat_vs_ev30_unified_d10_attribution": {
            "legacy_compat_fills": wres["legacy_compat_parity"]["total_fills_ev30_legacy_compat"],
            "ev30_unified_fills": wres["ev30_unified_replay"]["account_accepted"],
            "fills_delta_ev30_minus_legacy": (
                wres["ev30_unified_replay"]["account_accepted"]
                - wres["legacy_compat_parity"]["total_fills_ev30_legacy_compat"]
            ),
            "legacy_compat_end_equity_cny": wres["legacy_compat_parity"]["end_equity_cny"],
            "ev30_unified_end_equity_cny": wres["ev30_unified_replay"]["conservation"]["end_equity_cny"],
            "equity_delta_ev30_minus_legacy_cny": str(
                Decimal(wres["ev30_unified_replay"]["conservation"]["end_equity_cny"])
                - Decimal(wres["legacy_compat_parity"]["end_equity_cny"])
            ),
            "legacy_reason_counts": wres["legacy_compat_parity"]["reason_counts"],
            "ev30_unified_reason_counts": wres["ev30_unified_replay"]["reason_counts"],
            "diff_drivers": [
                "Fixed R_ref=5,000 CNY vs EV03 compounding 0.5% * cash_cny",
                "Causal scale-isomorphic wave dedup (non-primary events gated)",
                "Correlated pair cap <= 1.0u (DCE.p/CZCE.OI, SHFE.ni/SHFE.sn)",
                "Sector residual cap <= 2.0u & total unprotected cap <= 5.0u (vs EV03 flat 8-slot cap)",
                "ADV-RT-EV03-01 sl_open_exact vs sl_gap_overshoot & ADV-RT-EV03-02 exit-side adverse limit-lock deferral",
            ],
        },
        "adv_rt_ev03_01_02_real_d10_audit": wres["adv_rt_ev03_01_legacy_311_split"],
        "adv_rt_ev03_05_paasche_laspeyres_anchor_convention": {
            "anchor_path": "path_1t",
            "0t_to_1t_decomposition": "Paasche_anchored_at_path_1t: total_delta = direct_friction_mode1 + path_divergence_delta",
            "1t_to_2t_decomposition": "Laspeyres_anchored_at_path_1t: total_delta = direct_friction_mode1 + path_divergence_delta",
        },
        "legacy_restricted_actions_explicit_blocked": [
            c for c in ce_doc["cases"] if c["id"] == "CE_ADV_EV30_01_AND_RT_EV03_01_04_AND_LEGACY_BLOCKED"
        ][0]["observed"]["legacy_blocked_statuses"],
    }

    det_hashes = {
        "evidence/capability_matrix.json": write_json_canonical(ev_dir / "capability_matrix.json", cap_matrix),
        "evidence/causal_wave_map.json": write_json_canonical(ev_dir / "causal_wave_map.json", causal_wave_doc),
        "evidence/risk_ledger.json": write_json_canonical(ev_dir / "risk_ledger.json", risk_ledger_doc),
        "evidence/old_new_diff.json": write_json_canonical(ev_dir / "old_new_diff.json", old_new_diff_doc),
        "evidence/counterexamples_ev30.json": write_json_canonical(ev_dir / "counterexamples_ev30.json", ce_doc),
    }

    # Check prior seq_final_1 hashes in ATTEMPT_LEDGER.jsonl BEFORE capturing parent audit summary!
    prior_det_hashes = None
    ledger_lines_existing = (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").read_text(encoding="utf-8").splitlines()
    for ln in ledger_lines_existing:
        if not ln.strip():
            continue
        lr = json.loads(ln)
        if lr.get("phase") == "FULL_RUN" and lr.get("run_tag") == "seq_final_1":
            prior_det_hashes = lr.get("deterministic_evidence_sha256")
    dual_run_byte_identical = (prior_det_hashes == det_hashes) if prior_det_hashes is not None else None

    # ADV-RT-EV16-01: Capture parent audit_summary & events STRICTLY BEFORE writing file_access_trace.jsonl!
    parent_audit_summary = ctrl.summary()
    parent_trace_lines = [json.dumps(e, sort_keys=True, ensure_ascii=False) for e in ctrl.events]
    worker_audit_summary = wres["audit_summary"]

    combined_lines = parent_trace_lines + sub_trace_lines
    stage_sum = int(parent_audit_summary["total_logged_events"]) + int(worker_audit_summary["total_logged_events"])
    assert stage_sum == len(combined_lines), "ADV-RT-EV16-01 stage sum mismatch: %d != %d" % (stage_sum, len(combined_lines))

    # Write trace and checks.json after capturing parent snapshot (zero self-open delta!)
    (ev_dir / "file_access_trace.jsonl").write_text("\n".join(combined_lines) + "\n", encoding="utf-8")

    all_passed = bool(
        cap_matrix["all_6_stamps_certified"]
        and causal_wave_doc["passed"]
        and risk_ledger_doc["all_ledgers_conserved_lt_1e9"]
        and ce_doc["all_passed"]
        and wres["legacy_compat_parity"]["parity_100pct_passed"]
        and wres["adv_rt_ev03_01_legacy_311_split"]["exact_28_plus_283_eq_311"]
        and combined_ast["passed"]
        and all(sentinel_probes.values())
        and parent_audit_summary["locked_domain_open_count"] == 0
        and parent_audit_summary["repo_other_allowed"] == 0
        and parent_audit_summary["network_allowed_count"] == 0
        and worker_audit_summary["locked_domain_open_count"] == 0
        and worker_audit_summary["repo_other_allowed"] == 0
        and worker_audit_summary["network_allowed_count"] == 0
        and (dual_run_byte_identical is not False)
    )

    checks_doc = {
        "schema_version": "EV30_CHECKS_V1",
        "adapter_version": ADAPTER_VERSION,
        "market_read_audit": wres["market_read_audit"],
        "cost_table_verify": wres["cost_verify"],
        "parent_sentinel_probes": sentinel_probes,
        "ast_static_and_dynamic_audit": combined_ast,
        "stage_audit_summaries": {
            "parent": parent_audit_summary,
            "worker": worker_audit_summary,
            "stage_audit_events_sum": stage_sum,
            "trace_total_events": len(combined_lines),
            "adv_rt_ev16_01_zero_self_open_delta": (stage_sum == len(combined_lines)),
        },
        "deterministic_evidence_sha256": det_hashes,
        "dual_run_determinism": {
            "seq_final_1_recorded": prior_det_hashes is not None or args.run_tag == "seq_final_1",
            "seq_final_2_verified": args.run_tag == "seq_final_2",
            "seq_final_1_eq_seq_final_2_byte_identical": dual_run_byte_identical,
        },
        "all_checks_passed": all_passed,
    }
    checks_sha = write_json_canonical(ev_dir / "checks.json", checks_doc)

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    parent_cpu = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    wall_sec = round(time.perf_counter() - t0, 4)
    total_cpu_sec = round(parent_cpu + float(wres["cpu_sec"]), 4)
    peak_rss = max(_rss_bytes(), int(wres["peak_rss_bytes"]))

    next_seq = sum(1 for ln in ledger_lines_existing if ln.strip())
    entry = {
        "seq": next_seq,
        "phase": "FULL_RUN",
        "run_tag": args.run_tag,
        "timestamp_utc": ts_start,
        "wall_seconds": wall_sec,
        "cpu_seconds": total_cpu_sec,
        "peak_rss_bytes": peak_rss,
        "all_6_stamps_certified": cap_matrix["all_6_stamps_certified"],
        "legacy_compat_parity_100pct": wres["legacy_compat_parity"]["parity_100pct_passed"],
        "counterexamples_passed": "%d/%d" % (ce_doc["passed_cases"], ce_doc["total_cases"]),
        "dual_run_byte_identical": dual_run_byte_identical,
        "deterministic_evidence_sha256": det_hashes,
        "checks_json_sha256": checks_sha,
        "status": "PASS" if all_passed else "FAIL",
    }
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")

    print(
        json.dumps(
            {
                "status": "FULL_RUN_OK" if all_passed else "FULL_RUN_FAILED",
                "run_tag": args.run_tag,
                "wall_sec": wall_sec,
                "cpu_sec": total_cpu_sec,
                "peak_rss_mib": round(peak_rss / (1024.0 * 1024.0), 2),
                "all_6_stamps_certified": cap_matrix["all_6_stamps_certified"],
                "legacy_parity_passed": wres["legacy_compat_parity"]["parity_100pct_passed"],
                "counterexamples_passed": "%d/%d" % (ce_doc["passed_cases"], ce_doc["total_cases"]),
                "adv_rt_ev03_01_28_283": wres["adv_rt_ev03_01_legacy_311_split"]["exact_28_plus_283_eq_311"],
                "stage_sum": stage_sum,
                "trace_total_events": len(combined_lines),
                "dual_run_byte_identical": dual_run_byte_identical,
            },
            indent=2,
            sort_keys=True,
        )
    )
    if not all_passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
