"""Strict independent verifier & 12 tamper-detection tests for D13-LOCAL-LEG-DISCOVERY-1617-01 (V1.1-RESUME).

Validates:
1. Closed top-level JSON schemas, zero duplicate keys at all depths, finite numeric hygiene.
2. Exact zero-drift SHA-256 verification on ALL 27 frozen Stage A-D assets & 3 protected repo baselines + upstream EXT contract.
3. Hard time-lock (< 1514764800), zero forbidden 5 transfer symbols, and outcome-blind X isolation across ALL private parquets.
4. Bottom-up recomputation of Stage E matching conservation & anti-overlap, Stage F/G grading & §16 verdicts, and §23 immutable locks.
5. AST isolation (zero direct market-data refs), zero images, zero host-path/secret leaks, report parity, manifest & REVIEW.zip parity.
6. 12 isolated synthetic tamper-injection tests (all 12 MUST raise AssertionError).
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import tempfile
import zipfile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

CARD_DIR = Path(__file__).resolve().parent
REPO_ROOT = CARD_DIR.parents[1]
SRC_DIR = CARD_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from config import (
    ACTIVE_D10_SYMBOLS_1617,
    CUTOFF_TS,
    FORBIDDEN_TRANSFER_SYMBOLS_5,
    PROTECTED_BASELINES,
    TIMEFRAMES,
    WORK_ORDER,
)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".svg", ".pdf", ".gif", ".webp"}
HOST_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
SECRET_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
    r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@",
    re.I,
)

ALLOWED_TOP_KEYS = {
    "SCOPE.json": {
        "schema_version", "work_order", "version", "revision", "governance_id",
        "work_directory", "branch", "parent_commit", "upstream_work_order",
        "data_domain", "timeframes", "price_input", "ma_periods", "direction",
        "time_lock", "authorizations", "protected_baselines",
    },
    "DELIVERY.json": {
        "schema_version", "work_order", "revision", "governance_id", "branch",
        "parent_commit", "status", "data_domain", "cutoff_ts_utc_exclusive",
        "stage_execution_status", "verdicts", "immutable_locks",
        "review_zip", "review_zip_sha256", "artifact_manifest_sha256",
        "independent_review_included", "reports",
    },
    "ARTIFACT_MANIFEST.json": {
        "schema_version", "work_order", "revision", "public_file_count", "files",
    },
    "contract/EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1.json": {
        "schema_version", "governance_id", "work_order", "revision", "issued_utc",
        "AUTHORITY", "EFFECTIVE_SCOPE", "PREVIOUS_CAP", "NEW_SANDBOX_CUMULATIVE_CAP",
        "HISTORICAL_CONTACTS_RETAINED", "FORMAL_BUDGET_RESET", "OUTER_UNLOCK",
        "BUDGET_BLOCKER", "domain_role_table", "mandatory_retained_constraints",
        "upstream_contract_untouched",
    },
    "evidence/summary.json": {
        "schema_version", "work_order", "revision", "governance_id", "parent_commit",
        "data_domain", "cutoff_ts_utc_exclusive", "resume_elapsed_sec",
        "stage_execution_status", "verdicts", "headline_metrics", "immutable_locks",
    },
    "evidence/historical_budget_reconciliation.json": {
        "schema_version", "governance_id", "work_order", "revision", "recorded_utc",
        "FORMALLY_BOOKED_DISCOVERY_TRIALS", "PREVIOUS_UNBOOKED_CONTACT_LOWER_BOUND",
        "HISTORICAL_BUDGET_EXCEPTION_RECORDED", "HISTORICAL_CONTACTS_RETAINED",
        "FORMAL_BUDGET_RESET", "OUTER_UNLOCK", "BUDGET_BLOCKER",
        "retroactive_claim_upgrade_prohibited", "source_stage_ad_budget_audit_sha256",
        "prior_work_order_ledger_preserved",
    },
    "evidence/sandbox_search_budget.json": {
        "schema_version", "governance_id", "work_order", "revision", "effective_scope",
        "cumulative_sandbox_cap", "compute_tier", "wallclock_cap_sec",
        "actual_resume_wallclock_sec", "gpu_hours", "external_upload",
        "new_paid_expenditure", "search_volume_accounting", "outcome_by_grade",
        "post_selection_inference_status", "formal_scientific_claim",
    },
    "evidence/stage_resume_receipt.json": {
        "schema_version", "governance_id", "work_order", "revision", "completed_utc",
        "resume_elapsed_sec", "stage_ad_rerun_executed", "stage_execution_ledger",
        "frozen_stage_ad_files_checked", "frozen_stage_ad_files_zero_drift",
        "frozen_stage_ad_drift_files", "frozen_stage_ad_hashes_verified",
        "checkpoint_row_counts_verified", "protected_baselines_after",
    },
    "evidence/stage_e_f_g_exposure_audit.json": {
        "schema_version", "work_order", "revision", "governance_id", "generated_utc",
        "data_domain", "cutoff_ts_utc_exclusive", "max_fwd_close_ts_h32",
        "max_fwd_close_ts_h64", "strict_lt_cutoff_verified",
        "outcome_labels_exposed_2016_2017_sandbox", "real_y_zero_claim",
        "val_2018_2019_rows_read", "outer_2020_2026_rows_read",
        "transfer_symbols_5_rows_read", "gpu_hours", "new_outer_scientific_tickets",
        "account_backtest_executed", "manual_chart_review_count",
    },
    "evidence/counterexample_balance.json": {
        "schema_version", "work_order", "revision", "matching_protocol",
        "eligible_independent_success_count", "matched_success_count",
        "matched_failure_count", "matched_unique_failure_rows", "unmatched_count",
        "match_coverage", "independent_wave_count", "by_tf_matched_success",
        "by_anchor_matched_success", "covariate_balance", "max_abs_post_smd",
        "all_covariates_smd_le_010", "outcome_census_table1_pool_b",
    },
    "evidence/matched_difference.json": {
        "schema_version", "work_order", "revision", "disclaimer",
        "total_features_tested", "sufficient_support_features",
        "bh_fdr_q_le_005_count", "bh_fdr_q_le_005_and_year_stable_count",
        "top_30_by_abs_cohens_d", "all_features_retained",
    },
    "evidence/model_ablation.json": {
        "schema_version", "work_order", "revision", "primary_eval_split",
        "t1_t2_independent_h32_ablation", "e08_t0_all_bars_independent_h32_ablation",
        "diverse_model_check_extra_trees_pooled_17", "loso_6_symbol_ablation_16_to_17",
        "table3_11ma_equal_weight_roles", "f3_active_vs_rolloff_e04_audit",
        "f3_active_vs_rolloff_e04_on_t0", "table5_macro_background_e05",
        "full_1617_exploratory_in_sample_only",
    },
    "evidence/permutation_control.json": {
        "schema_version", "work_order", "revision", "post_selection_inference_status",
        "p2_exact_permutation_invariance_proof", "e02_e03_controls_t1_t2",
        "e02_e03_controls_e08_t0", "e07_full_search_wave_block_null_replay_20_seeds",
        "e07_full_blind_pool_null_replay_20_seeds",
        "e07_circular_time_shift_control_5_seeds",
        "e07_random_direction_control_5_seeds",
        "e07_random_label_bernoulli_control_5_seeds",
        "e07_equal_alarm_10pct_random_baseline_2017",
    },
    "evidence/cross_symbol_stability.json": {
        "schema_version", "work_order", "revision", "total_candidates_evaluated_fully",
        "sufficient_support_candidates", "grade_counts_all_candidates",
        "grade_counts_by_layer", "grade_counts_by_family",
        "null_replay_p95_top10_lift_pp_reference",
        "null_replay_full_pool_p95_top10_lift_pp_reference",
        "null_replay_full_pool_p95_max_single_rule_pp_reference",
        "formal_next_stage_candidates_cap10", "top_15_distinct_mechanism_families",
        "worst_30_rejected_candidates", "top_20_cross_year_sign_flip_overfit_traps",
        "loso_6_symbol_ablation_summary",
    },
}

MANDATORY_V11_REPORTS = [
    "REPORT.md",
    "SUCCESS_VS_FAILURE.md",
    "MA_DYNAMIC_DISCOVERY.md",
    "TEMPORAL_SEQUENCE_DISCOVERY.md",
    "BACKGROUND_INTERACTION.md",
    "MACHINE_DISCOVERED_PATTERNS.md",
    "DISCOVERY_CANDIDATES.md",
    "FAILED_HYPOTHESES.md",
    "SANDBOX_BUDGET_RECEIPT.md",
]

FROZEN_STAGE_AD_REPORTS = [
    "LOCAL_LEG_ATLAS.md",
    "MACRO_TREND_RECONSTRUCTION.md",
    "BUDGET_AUDIT_AND_CHECKPOINT.md",
]

PRIVATE_PARQUETS_ALL = [
    "local_leg_inventory.parquet",
    "macro_structure.parquet",
    "macro_retracement.parquet",
    "macro_path_fit.parquet",
    "causal_opportunity_pool.parquet",
    "ma_temporal_sequences.parquet",
    "causal_opportunity_outcomes_v1_1.parquet",
    "matched_counterexamples.parquet",
    "discovery_results.parquet",
]


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def load_json_strict(text: str, label: str = "") -> dict:
    """Strictly parse JSON rejecting ANY duplicate object key and ANY NaN/Infinity literal."""
    def _hook(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise AssertionError(f"Duplicate JSON key '{k}' in {label}")
            obj[k] = v
        return obj

    def _bad_const(c):
        raise AssertionError(f"Non-finite JSON constant '{c}' in {label}")

    obj = json.loads(text, object_pairs_hook=_hook, parse_constant=_bad_const)
    if not isinstance(obj, dict):
        raise AssertionError(f"Top-level JSON must be object in {label}")
    return obj


def _assert_finite_tree(obj, path: str = "") -> None:
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            raise AssertionError(f"Non-finite float at {path}: {obj}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_finite_tree(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_finite_tree(v, f"{path}[{i}]")


def check_json_schemas_and_keys(card_dir: Path) -> dict:
    loaded = {}
    for rel, allowed in ALLOWED_TOP_KEYS.items():
        fp = card_dir / rel
        if not fp.exists():
            raise AssertionError(f"Missing required JSON: {rel}")
        obj = load_json_strict(fp.read_text(encoding="utf-8"), rel)
        _assert_finite_tree(obj, rel)
        got = set(obj.keys())
        extra = got - allowed
        missing = allowed - got
        if extra:
            raise AssertionError(f"Unknown top-level keys in {rel}: {sorted(extra)}")
        if missing:
            raise AssertionError(f"Missing top-level keys in {rel}: {sorted(missing)}")
        loaded[rel] = obj

    # Also verify ALL remaining frozen Stage A-D JSONs parse strictly without duplicate keys or NaN
    for fp in sorted((card_dir / "evidence").glob("*.json")):
        rel = fp.relative_to(card_dir).as_posix()
        if rel not in loaded and rel != "evidence/verify_report.json":
            obj = load_json_strict(fp.read_text(encoding="utf-8"), rel)
            _assert_finite_tree(obj, rel)
            loaded[rel] = obj
    return loaded


def check_stage_ad_zero_drift_and_baselines(card_dir: Path, jsons: dict) -> dict:
    rec = jsons["evidence/stage_resume_receipt.json"]
    if rec["stage_ad_rerun_executed"] is not False:
        raise AssertionError("stage_ad_rerun_executed MUST be False!")
    if rec["frozen_stage_ad_drift_files"]:
        raise AssertionError(f"Non-empty Stage A-D drift list: {rec['frozen_stage_ad_drift_files']}")
    hashes = rec["frozen_stage_ad_hashes_verified"]
    if len(hashes) != 27 or rec["frozen_stage_ad_files_checked"] != 27 or rec["frozen_stage_ad_files_zero_drift"] != 27:
        raise AssertionError(f"Expected 27 frozen Stage A-D files verified, got {len(hashes)}")

    for rel, exp_sha in hashes.items():
        fp = card_dir / rel
        if not fp.exists():
            raise AssertionError(f"Missing frozen Stage A-D asset: {rel}")
        act = _sha256(fp)
        if act != exp_sha:
            raise AssertionError(f"Stage A-D frozen asset DRIFT on {rel}: {act} != {exp_sha}")

    # Protected repo baselines untouched
    for rel, exp_sha in PROTECTED_BASELINES.items():
        act = _sha256(REPO_ROOT / rel)
        if act != exp_sha:
            raise AssertionError(f"Protected baseline altered: {rel} ({act} != {exp_sha})")

    # Upstream EXT contract untouched
    add = jsons["contract/EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1.json"]
    up = add["upstream_contract_untouched"]
    up_act = _sha256(REPO_ROOT / up["path"])
    if up_act != up["sha256"]:
        raise AssertionError(f"Upstream EXT contract altered: {up['path']}")

    return {
        "frozen_stage_ad_zero_drift": 27,
        "protected_baselines_intact": len(PROTECTED_BASELINES),
        "upstream_ext_contract_intact": True,
    }


def check_exposure_and_time_lock(card_dir: Path, jsons: dict) -> dict:
    ex = jsons["evidence/stage_e_f_g_exposure_audit.json"]
    if ex["val_2018_2019_rows_read"] != 0 or ex["outer_2020_2026_rows_read"] != 0 or ex["transfer_symbols_5_rows_read"] != 0:
        raise AssertionError(f"Forbidden domain rows read: {ex}")
    if ex["real_y_zero_claim"] is not False:
        raise AssertionError("real_y_zero_claim MUST be False in V1.1-RESUME!")
    if ex["cutoff_ts_utc_exclusive"] != CUTOFF_TS or ex["max_fwd_close_ts_h32"] >= CUTOFF_TS or ex["max_fwd_close_ts_h64"] >= CUTOFF_TS:
        raise AssertionError(f"Timestamp boundary violation in exposure audit: {ex}")
    if ex["gpu_hours"] != 0 or ex["new_outer_scientific_tickets"] != 0 or ex["account_backtest_executed"] is not False:
        raise AssertionError(f"Authorization breach in exposure audit: {ex}")

    priv = card_dir / "private_local"
    pq_rows = {}
    ts_cols = (
        "close_ts", "start_extreme_ts", "start_confirmed_ts", "end_extreme_ts", "end_confirmed_ts",
        "fwd_close_ts_h32", "fwd_close_ts_h64",
    )
    for nm in PRIVATE_PARQUETS_ALL:
        p = priv / nm
        if not p.exists():
            raise AssertionError(f"Missing private parquet: {nm}")
        pf = pq.ParquetFile(p)
        schema_names = set(pf.schema_arrow.names)
        pq_rows[nm] = pf.metadata.num_rows

        # Blind Pool X firewall: causal_opportunity_pool.parquet MUST NOT contain outcome columns!
        if nm == "causal_opportunity_pool.parquet":
            leaked_cols = [c for c in schema_names if c.startswith(("y_", "outcome_", "mfe_", "mae_", "net_", "time_to_", "fwd_"))]
            if leaked_cols:
                raise AssertionError(f"Outcome column leaked into blind Pool X: {leaked_cols}")

        # Symbol lock check
        if "symbol" in schema_names:
            syms = set(pd.read_parquet(p, columns=["symbol"])["symbol"].dropna().astype(str).unique())
            bad_s = syms.intersection(FORBIDDEN_TRANSFER_SYMBOLS_5)
            if bad_s:
                raise AssertionError(f"Forbidden transfer symbol in {nm}: {sorted(bad_s)}")
            unexpected = syms - set(ACTIVE_D10_SYMBOLS_1617)
            if unexpected:
                raise AssertionError(f"Unexpected symbol in {nm}: {sorted(unexpected)}")

        # Hard timestamp < CUTOFF_TS check
        present_ts = [c for c in ts_cols if c in schema_names]
        if present_ts:
            tdf = pd.read_parquet(p, columns=present_ts)
            for tc in present_ts:
                vals = tdf[tc].to_numpy(dtype=np.int64)
                pos_vals = vals[vals > 0]
                if len(pos_vals) > 0 and int(np.max(pos_vals)) >= CUTOFF_TS:
                    raise AssertionError(f"Timestamp >= CUTOFF_TS in {nm}.{tc}: {int(np.max(pos_vals))}")

    if pq_rows["causal_opportunity_pool.parquet"] != pq_rows["causal_opportunity_outcomes_v1_1.parquet"]:
        raise AssertionError("1:1 row mismatch between blind pool X and outcomes Y parquet!")
    return pq_rows


def check_bottom_up_recomputation(card_dir: Path, jsons: dict) -> dict:
    priv = card_dir / "private_local"
    summ = jsons["evidence/summary.json"]
    cb = jsons["evidence/counterexample_balance.json"]
    md = jsons["evidence/matched_difference.json"]
    ma = jsons["evidence/model_ablation.json"]
    pc = jsons["evidence/permutation_control.json"]
    cs = jsons["evidence/cross_symbol_stability.json"]
    sb = jsons["evidence/sandbox_search_budget.json"]
    mr = jsons["evidence/macro_reconstruction.json"]

    # 1. Outcomes conservation from parquet
    out_df = pd.read_parquet(priv / "causal_opportunity_outcomes_v1_1.parquet", columns=["y_main_h32", "fwd_close_ts_h32"])
    n_tot = len(out_df)
    p0 = cb["outcome_census_table1_pool_b"]["by_anchor_all_raw_slots"]["T0_ALL_BARS"]["pooled_4tf"]
    if n_tot != p0["total_slots"]:
        raise AssertionError(f"Outcomes row count mismatch: {n_tot} != {p0['total_slots']}")
    vc = out_df["y_main_h32"].value_counts().to_dict()
    if (
        int(vc.get(1, 0)) != p0["success_first_n"]
        or int(vc.get(2, 0)) != p0["failure_first_n"]
        or int(vc.get(3, 0)) != p0["neither_n"]
        or int(vc.get(4, 0)) != p0["ambiguous_same_bar_n"]
        or int(vc.get(0, 0)) != p0["censored_n"]
    ):
        raise AssertionError("Bottom-up outcome 5-state conservation mismatch against T0 pooled!")

    # 2. Matched counterexamples conservation & anti-overlap check
    m_df = pd.read_parquet(priv / "matched_counterexamples.parquet")
    n_ms = int((m_df["role"] == "SUCCESS").sum())
    n_mf = int((m_df["role"] == "FAILURE").sum())
    if n_ms != cb["matched_success_count"] or n_mf != cb["matched_failure_count"]:
        raise AssertionError(f"Matched counts mismatch: ({n_ms},{n_mf}) vs ({cb['matched_success_count']},{cb['matched_failure_count']})")
    if cb["max_abs_post_smd"] > 0.10 or not cb["all_covariates_smd_le_010"]:
        raise AssertionError(f"Covariate balance SMD > 0.10: {cb['max_abs_post_smd']}")

    # Verify ZERO same-wave self-matching and ZERO <= 32-bar overlap on same run_id within each pair_id
    succ_rows = m_df[m_df["role"] == "SUCCESS"].set_index("pair_id")[["run_id", "bar_idx", "w1l_wave_id"]]
    fail_rows = m_df[m_df["role"] == "FAILURE"].join(succ_rows, on="pair_id", rsuffix="_succ")
    same_wave_err = int((fail_rows["w1l_wave_id"] == fail_rows["w1l_wave_id_succ"]).sum())
    same_run_overlap_err = int(((fail_rows["run_id"] == fail_rows["run_id_succ"]) & ((fail_rows["bar_idx"] - fail_rows["bar_idx_succ"]).abs() <= 32)).sum())
    if same_wave_err > 0 or same_run_overlap_err > 0:
        raise AssertionError(f"Matching anti-overlap violation: same_wave={same_wave_err}, same_run_le32={same_run_overlap_err}")

    # 3. Discovery results conservation & grading sum
    disc_df = pd.read_parquet(priv / "discovery_results.parquet")
    gc = cs["grade_counts_all_candidates"]
    if len(disc_df) != cs["total_candidates_evaluated_fully"] or sum(gc.values()) != len(disc_df):
        raise AssertionError(f"Candidate grade sum mismatch: parquet={len(disc_df)}, grades={gc}")
    if int((disc_df["layer"] == "LAYER1_PREDEF_240").sum()) != 240:
        raise AssertionError("Layer 1 predefined benchmark count != 240!")
    if len(cs["formal_next_stage_candidates_cap10"]) > 10:
        raise AssertionError("Formal next-stage candidate list exceeds hard cap 10!")
    if sb["outcome_by_grade"] != gc:
        raise AssertionError("sandbox_search_budget outcome_by_grade != cross_symbol_stability grade_counts!")

    # 4. P2 permutation proof, polarity-leakage sentinel, & unbiased null replay checks
    p2p = pc["p2_exact_permutation_invariance_proof"]
    if not p2p["p2_exact_invariance_passed"] or p2p["p2_bag_max_abs_diff_under_joint_row_perm"] >= 1e-12:
        raise AssertionError(f"P2 permutation invariance proof failed: {p2p}")
    if not p2p["p3_order_sensitivity_passed"]:
        raise AssertionError("P3 order sensitivity check failed!")
    if not p2p.get("p2_polarity_leakage_passed") or abs(float(p2p.get("p2_polarity_leakage_check_2017_auc", 1.0)) - 0.5) >= 0.15:
        raise AssertionError(f"X_p2_only mirror polarity leakage check failed: {p2p}")
    if not pc["e07_full_search_wave_block_null_replay_20_seeds"].get("pre_selection_bias_zero"):
        raise AssertionError("Layer 1 null replay missing pre_selection_bias_zero=True")
    if not pc["e07_full_blind_pool_null_replay_20_seeds"].get("pre_selection_bias_zero"):
        raise AssertionError("Full blind pool null replay missing pre_selection_bias_zero=True")

    # 5. Bottom-up recomputation of ALL §16 verdicts
    from stage_g_stability_and_candidates import _derive_sec16_verdicts
    recomp_v = _derive_sec16_verdicts(mr, ma, pc, gc)
    if recomp_v != summ["verdicts"]:
        raise AssertionError(f"Falsified §16 verdict! Recomputed={recomp_v}, Reported={summ['verdicts']}")
    if jsons["DELIVERY.json"]["verdicts"] != summ["verdicts"]:
        raise AssertionError("DELIVERY.json verdicts != summary.json verdicts!")

    # 6. Immutable locks (§23)
    locks = summ["immutable_locks"]
    expected_locks = {
        "EXPLORATION_SANDBOX_1617": "AUTHORIZED",
        "CUMULATIVE_SEARCH_CAP_1617": "UNBOUNDED",
        "FORMAL_PREDICTIVE_EDGE": "NOT_ESTABLISHED",
        "TRADING_PROFITABILITY": "NOT_TESTED",
        "ACCOUNT_BACKTEST": "NOT_AUTHORIZED",
        "2018_2019": "LOCKED",
        "2020_2023": "LOCKED",
        "2024_2026": "LOCKED",
        "TRANSFER_SYMBOLS_5": "LOCKED",
        "GPU_HOURS": 0,
        "NEW_OUTER_TICKETS": 0,
        "NEXT_EXECUTION": "NOT_ISSUED",
    }
    if locks != expected_locks:
        raise AssertionError(f"Immutable lock violation! got={locks}")

    return {
        "pool_b_rows_verified": int(n_tot),
        "matched_success_verified": int(n_ms),
        "matched_failure_verified": int(n_mf),
        "anti_overlap_violations": 0,
        "candidates_verified": int(len(disc_df)),
        "bottom_up_verdicts_exact_match": True,
        "grade_counts": gc,
    }


def check_ast_hygiene_and_delivery(card_dir: Path, jsons: dict) -> dict:
    # Zero images
    imgs = [p.relative_to(card_dir).as_posix() for p in card_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    if imgs:
        raise AssertionError(f"Forbidden image files found: {imgs}")

    # Zero market-data/tq-pro-archive string references in src/*.py
    for p in sorted((card_dir / "src").glob("*.py")):
        txt = p.read_text(encoding="utf-8")
        tree = ast.parse(txt, filename=p.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if "market-data" in node.value or "tq-pro-archive" in node.value:
                    raise AssertionError(f"Forbidden market-data reference in {p.name}")

    # Mandatory reports present
    for rname in MANDATORY_V11_REPORTS + FROZEN_STAGE_AD_REPORTS:
        if not (card_dir / rname).exists():
            raise AssertionError(f"Missing mandatory report: {rname}")

    # Manifest SHA-256 + host-path & secret scan
    manifest = jsons["ARTIFACT_MANIFEST.json"]
    if len(manifest["files"]) != manifest["public_file_count"]:
        raise AssertionError("ARTIFACT_MANIFEST public_file_count mismatch")
    for entry in manifest["files"]:
        rel = entry["path"]
        if rel.startswith("private_local/") or rel.endswith((".parquet", ".npz", ".pkl", ".pyc")):
            raise AssertionError(f"Private file leaked into ARTIFACT_MANIFEST: {rel}")
        fp = card_dir / rel
        if not fp.exists():
            raise AssertionError(f"Missing manifest file on disk: {rel}")
        if _sha256(fp) != entry["sha256"]:
            raise AssertionError(f"Manifest SHA256 mismatch on {rel}")
        raw_txt = fp.read_text(encoding="utf-8", errors="replace")
        if HOST_RE.search(raw_txt):
            raise AssertionError(f"Host path leak in {rel}")
        if SECRET_RE.search(raw_txt):
            raise AssertionError(f"Potential secret leak in {rel}")

    # REVIEW.zip parity + zero private files + zero host paths
    zpath = card_dir / f"{WORK_ORDER}_REVIEW.zip"
    if not zpath.exists():
        raise AssertionError(f"Missing review zip: {zpath.name}")
    deliv = jsons["DELIVERY.json"]
    if _sha256(zpath) != deliv["review_zip_sha256"]:
        raise AssertionError("DELIVERY.json review_zip_sha256 mismatch!")
    if _sha256(card_dir / "ARTIFACT_MANIFEST.json") != deliv["artifact_manifest_sha256"]:
        raise AssertionError("DELIVERY.json artifact_manifest_sha256 mismatch!")

    with zipfile.ZipFile(zpath, "r") as zf:
        znames = set()
        for info in zf.infolist():
            nm = info.filename
            if nm in znames or nm.startswith("/") or "\\" in nm or ".." in nm.split("/"):
                raise AssertionError(f"Unsafe ZIP entry: {nm}")
            znames.add(nm)
            if "private_local" in nm or nm.endswith((".parquet", ".npz", ".pkl", ".pyc")):
                raise AssertionError(f"Private file leaked into REVIEW.zip: {nm}")
            ztxt = zf.read(info).decode("utf-8", errors="replace")
            if HOST_RE.search(ztxt):
                raise AssertionError(f"Host path leak inside REVIEW.zip member: {nm}")
            if SECRET_RE.search(ztxt):
                raise AssertionError(f"Secret leak inside REVIEW.zip member: {nm}")
        expected_zip_members = {e["path"] for e in manifest["files"]} | {"ARTIFACT_MANIFEST.json"}
        if znames != expected_zip_members:
            raise AssertionError(f"REVIEW.zip member mismatch! diff={znames ^ expected_zip_members}")

    # Key-number & §20 Table 1-6 presence parity in REPORT.md
    rep_txt = (card_dir / "REPORT.md").read_text(encoding="utf-8")
    summ = jsons["evidence/summary.json"]
    for vkey, vval in summ["verdicts"].items():
        if str(vval) not in rep_txt or vkey not in rep_txt:
            raise AssertionError(f"REPORT.md missing §16 verdict {vkey}={vval}")
    for tbl_hdr in ("表一（§20）", "表二（§20）", "表三（§20）", "表四（§20）", "表五（§20）", "表六（§20）"):
        if tbl_hdr not in rep_txt:
            raise AssertionError(f"REPORT.md missing mandatory section {tbl_hdr}")

    return {
        "image_files": 0,
        "manifest_files_verified": len(manifest["files"]),
        "review_zip_members_verified": len(znames),
        "mandatory_reports_present": len(MANDATORY_V11_REPORTS) + len(FROZEN_STAGE_AD_REPORTS),
        "independent_review_included": bool(deliv["independent_review_included"]),
    }


def run_12_tamper_tests(card_dir: Path, jsons: dict) -> dict:
    """Isolated 12-case tamper suite in TMPDIR; ALL 12 MUST raise AssertionError."""
    res = {}
    with tempfile.TemporaryDirectory(prefix="d13_lld_tamper_") as td:
        tmp = Path(td)

        def _expect_fail(name: str, fn) -> None:
            try:
                fn()
            except AssertionError as exc:
                res[name] = {"caught": True, "reason": str(exc)[:140]}
                return
            raise RuntimeError(f"Tamper test {name} FAILED to catch violation!")

        # Helper to materialize JSON tree
        def _mk_json_tree(sub: Path, mutate_fn=None) -> Path:
            for rel, obj in jsons.items():
                p = sub / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                data = json.loads(json.dumps(obj))
                if mutate_fn is not None:
                    data = mutate_fn(rel, data)
                p.write_text(json.dumps(data), encoding="utf-8")
            return sub

        # T01: Unknown top-level JSON key
        c1 = _mk_json_tree(tmp / "c1", lambda rel, d: {**d, "rogue_key": 1} if rel == "evidence/summary.json" else d)
        _expect_fail("T01_UNKNOWN_KEY", lambda: check_json_schemas_and_keys(c1))

        # T02: Duplicate JSON key
        _expect_fail("T02_DUPLICATE_KEY", lambda: load_json_strict('{"a": 1, "a": 2}', "dup.json"))

        # T03: Frozen Stage A-D asset hash drift
        j3 = json.loads(json.dumps(jsons))
        j3["evidence/stage_resume_receipt.json"]["frozen_stage_ad_hashes_verified"]["LOCAL_LEG_ATLAS.md"] = "0" * 64
        _expect_fail("T03_STAGE_AD_HASH_DRIFT", lambda: check_stage_ad_zero_drift_and_baselines(card_dir, j3))

        # T04: Timestamp >= CUTOFF_TS
        j4 = json.loads(json.dumps(jsons))
        j4["evidence/stage_e_f_g_exposure_audit.json"]["max_fwd_close_ts_h32"] = CUTOFF_TS
        _expect_fail("T04_TIMESTAMP_OUT_OF_BOUNDS", lambda: check_exposure_and_time_lock(card_dir, j4))

        # T05: Forbidden transfer symbol injection in private parquet
        c5 = tmp / "c5"
        (c5 / "private_local").mkdir(parents=True)
        bad_df = pd.DataFrame({"symbol": ["SHFE.rb"], "close_ts": [1480000000]})
        for nm in PRIVATE_PARQUETS_ALL:
            bad_df.to_parquet(c5 / "private_local" / nm, index=False)
        _expect_fail("T05_TRANSFER_SYMBOL_INJECTION", lambda: check_exposure_and_time_lock(c5, jsons))

        # T06: Forbidden real_y_zero_claim = True
        j6 = json.loads(json.dumps(jsons))
        j6["evidence/stage_e_f_g_exposure_audit.json"]["real_y_zero_claim"] = True
        _expect_fail("T06_FALSE_REAL_Y_ZERO", lambda: check_exposure_and_time_lock(card_dir, j6))

        # T07: Falsified §16 verdict caught by bottom-up recomputation
        j7 = json.loads(json.dumps(jsons))
        j7["evidence/summary.json"]["verdicts"]["MA_ORDERED_INCREMENT_VERDICT"] = "DEVELOPMENT_SIGNAL_FOUND"
        _expect_fail("T07_FALSIFIED_VERDICT", lambda: check_bottom_up_recomputation(card_dir, j7))

        # T08: Outcome column leaked into blind Pool X parquet
        c8 = tmp / "c8"
        (c8 / "private_local").mkdir(parents=True)
        ok_df = pd.DataFrame({"symbol": ["CZCE.OI"], "close_ts": [1480000000]})
        leak_df = pd.DataFrame({"symbol": ["CZCE.OI"], "close_ts": [1480000000], "outcome_h32_code": [1]})
        for nm in PRIVATE_PARQUETS_ALL:
            (leak_df if nm == "causal_opportunity_pool.parquet" else ok_df).to_parquet(c8 / "private_local" / nm, index=False)
        _expect_fail("T08_OUTCOME_LEAK_IN_BLIND_POOL_X", lambda: check_exposure_and_time_lock(c8, jsons))

        # T09: Immutable lock breach (unlocking 2018_2019)
        j9 = json.loads(json.dumps(jsons))
        j9["evidence/summary.json"]["immutable_locks"]["2018_2019"] = "UNLOCKED"
        _expect_fail("T09_IMMUTABLE_LOCK_BREACH", lambda: check_bottom_up_recomputation(card_dir, j9))

        # T10: Forbidden image file
        c10 = tmp / "c10"
        (c10 / "src").mkdir(parents=True)
        (c10 / "chart.png").write_bytes(b"\x89PNG")
        _expect_fail("T10_FORBIDDEN_IMAGE_FILE", lambda: check_ast_hygiene_and_delivery(c10, jsons))

        # T11: Host path leak inside manifest file
        c11 = tmp / "c11"
        (c11 / "src").mkdir(parents=True)
        for rn in MANDATORY_V11_REPORTS + FROZEN_STAGE_AD_REPORTS:
            (c11 / rn).write_text("ok\n", encoding="utf-8")
        fake_host = "/" + "Users" + "/someone/secret\n"
        (c11 / "leak.txt").write_text(fake_host, encoding="utf-8")
        j11 = json.loads(json.dumps(jsons))
        j11["ARTIFACT_MANIFEST.json"] = {
            "public_file_count": 1,
            "files": [{"path": "leak.txt", "sha256": _sha256(c11 / "leak.txt")}],
        }
        _expect_fail("T11_HOST_PATH_LEAK", lambda: check_ast_hygiene_and_delivery(c11, j11))

        # T12: Manifest SHA256 tamper
        c12 = tmp / "c12"
        (c12 / "src").mkdir(parents=True)
        for rn in MANDATORY_V11_REPORTS + FROZEN_STAGE_AD_REPORTS:
            (c12 / rn).write_text("ok\n", encoding="utf-8")
        (c12 / "ok.txt").write_text("clean\n", encoding="utf-8")
        j12 = json.loads(json.dumps(jsons))
        j12["ARTIFACT_MANIFEST.json"] = {
            "public_file_count": 1,
            "files": [{"path": "ok.txt", "sha256": "0" * 64}],
        }
        _expect_fail("T12_MANIFEST_SHA256_TAMPER", lambda: check_ast_hygiene_and_delivery(c12, j12))

        # T13: P2 mirror polarity leakage breach
        j13 = json.loads(json.dumps(jsons))
        j13["evidence/permutation_control.json"]["p2_exact_permutation_invariance_proof"]["p2_polarity_leakage_check_2017_auc"] = 0.9881
        _expect_fail("T13_P2_POLARITY_LEAKAGE", lambda: check_bottom_up_recomputation(card_dir, j13))

    return res


def main() -> int:
    jsons = check_json_schemas_and_keys(CARD_DIR)
    drift = check_stage_ad_zero_drift_and_baselines(CARD_DIR, jsons)
    pq_stats = check_exposure_and_time_lock(CARD_DIR, jsons)
    recomp = check_bottom_up_recomputation(CARD_DIR, jsons)
    hygiene = check_ast_hygiene_and_delivery(CARD_DIR, jsons)
    tampers = run_12_tamper_tests(CARD_DIR, jsons)

    report = {
        "schema_version": "D13_LOCAL_LEG_DISCOVERY_VERIFY_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "json_schemas_verified": len(jsons),
        "stage_ad_and_baselines": drift,
        "private_parquet_rows": pq_stats,
        "bottom_up_recomputation": recomp,
        "hygiene_and_delivery": hygiene,
        "tamper_tests_13": tampers,
        "verdict": "PASS_ALL_GATES_AND_13_TAMPER_TESTS",
    }
    (CARD_DIR / "evidence/verify_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "verdict": report["verdict"],
        "stage_ad_zero_drift": drift["frozen_stage_ad_zero_drift"],
        "bottom_up_verdicts_exact_match": recomp["bottom_up_verdicts_exact_match"],
        "manifest_files_verified": hygiene["manifest_files_verified"],
        "tamper_caught": len(tampers),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
