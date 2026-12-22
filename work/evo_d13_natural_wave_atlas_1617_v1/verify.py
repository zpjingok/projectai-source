"""Strict independent verifier & 10 tamper-detection tests for D13-NATURAL-WAVE-ATLAS-1617-01 V1.0.

Rejects unknown keys, duplicate keys, illegal counts, timestamp boundary violations,
host-path leaks, image files, and falsified verdicts via bottom-up recomputation.
"""
from __future__ import annotations

import ast
import hashlib
import json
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
    RECALL_TARGET_RATE,
    STABILITY_ARI_MIN,
    STABILITY_CROSS_YEAR_ARI_MIN,
    STABILITY_LOSO_ARI_MIN,
    STABILITY_SILHOUETTE_MIN,
    START_TS,
    TIMEFRAMES,
    WORK_ORDER,
)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".svg", ".pdf", ".gif", ".webp"}
HOST_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)

ALLOWED_TOP_KEYS = {
    "SCOPE.json": {
        "schema_version", "work_order", "version", "mode", "branch", "parent_commit",
        "baseline_ancestor_required", "work_directory", "data_domain", "timeframes",
        "input", "direction", "time_lock", "authorizations", "protected_baselines",
    },
    "DELIVERY.json": {
        "schema_version", "work_order", "version", "mode", "branch", "parent_commit",
        "status", "data_domain", "cutoff_ts_utc_exclusive", "verdicts", "immutable_locks",
        "review_zip", "review_zip_sha256", "artifact_manifest_sha256",
        "independent_review_included", "reports",
    },
    "ARTIFACT_MANIFEST.json": {"schema_version", "work_order", "version", "public_file_count", "files"},
    "evidence/summary.json": {
        "schema_version", "work_order", "version", "parent_commit", "data_domain",
        "cutoff_ts_utc_exclusive", "elapsed_sec", "verdicts", "immutable_locks", "headline_metrics",
    },
    "evidence/universe_conservation.json": {
        "schema_version", "work_order", "version", "data_domain", "start_ts_utc_inclusive",
        "cutoff_ts_utc_exclusive", "active_symbols_1617", "unlisted_d10_symbols_1617",
        "forbidden_transfer_symbols_5_read", "core30_audit", "by_tf", "all_tfs_conservation_exact",
    },
    "evidence/synthetic_ground_truth.json": {
        "schema_version", "work_order", "version", "total_classes", "total_instances",
        "total_passed", "expected_match_rate", "discrete_mismatch_total",
        "bruteforce_parity_mismatch_total", "gate_pass", "classes",
    },
    "evidence/independent_algorithm_replay.json": {
        "schema_version", "work_order", "version", "replay_scope",
        "total_run_scale_pairs_replayed", "total_waves_replayed", "complete_waves_replayed",
        "boundary_waves_replayed", "symbols_covered", "timeframes_covered", "scales_covered",
        "directions_covered", "discrete_mismatches", "float_mismatches",
        "max_amplitude_abs_diff", "max_drawdown_abs_diff", "gate_pass", "by_tf_scale",
    },
    "evidence/wave_scale_distribution.json": {
        "schema_version", "work_order", "version", "total_waves_all_censoring",
        "total_complete_uncensored_waves", "by_tf_scale",
        "within_domain_relative_quantiles_s6_2", "pareto_frontier_s6_3",
    },
    "evidence/wave_hierarchy_audit.json": {
        "schema_version", "work_order", "version", "total_waves",
        "overall_containment_counts", "by_scale", "macro_nesting_with_internal_pullbacks",
    },
    "evidence/large_move_recall.json": {
        "schema_version", "work_order", "version", "frozen_criteria",
        "primary_ge8_confirmable_pooled_recall", "primary_ge8_confirmable_by_tf_recall",
        "all_4tf_meet_80pct_target", "large_move_coverage_verdict", "status_flag",
        "confirmable_non_censored", "all_including_boundary_censored",
    },
    "evidence/false_identification_audit.json": {
        "schema_version", "work_order", "version", "waves_deleted_by_audit",
        "frozen_flag_definitions", "large_waves_ge_4_atr", "large_waves_ge_8_atr",
    },
    "evidence/fragmentation_and_merge.json": {
        "schema_version", "work_order", "version", "benchmark_ge8_confirmable_summary",
        "benchmark_ge4_confirmable_summary", "wave_side_overmerge_audit_ge4_complete",
    },
    "evidence/cluster_stability.json": {
        "schema_version", "work_order", "version", "forbidden_fields_excluded",
        "fit_pool_definition", "frozen_stability_thresholds", "channel_a_scaler_robust",
        "channel_a_feature_redundancy", "channel_a", "channel_b", "cross_channel_agreement",
        "natural_taxonomy_verdict", "taxonomy_status_flag", "stable_discrete_type_count",
        "selected_descriptive_archetypes",
    },
    "evidence/random_path_control.json": {
        "schema_version", "work_order", "version", "seeds", "n_seeds",
        "control_a_description", "control_b_description", "real_market",
        "control_a_sign_flip_exact_vol", "control_b_permuted_iid", "real_vs_control_a_ratios",
    },
    "evidence/legacy_r2_disagreement.json": {
        "schema_version", "work_order", "version", "legacy_r2_h64_wide_parity",
        "definitions", "ge_4_atr", "ge_8_atr",
    },
    "evidence/causal_clock_audit.json": {
        "schema_version", "work_order", "version", "total_waves_checked",
        "complete_uncensored_waves", "end_confirmed_waves", "cutoff_ts_utc_exclusive",
        "max_extreme_ts_utc", "max_confirmed_ts_utc", "violations", "total_violations",
        "all_clock_invariants_exact",
    },
    "evidence/exposure_audit.json": {
        "schema_version", "work_order", "version", "generated_utc", "mode", "data_domain",
        "posthoc_geometry_authorized_2016_2017", "posthoc_future_price_exposed_2016_2017",
        "real_y_zero_claim", "real_y_zero_note", "predictive_search_executed",
        "strategy_or_pnl_optimization_executed", "val_2018_2019_rows_read",
        "outer_2020_2026_rows_read", "transfer_symbols_5_rows_read", "outer_tickets_new",
        "gpu_hours", "manual_chart_review_count", "max_close_ts_utc_across_all_tfs",
        "cutoff_ts_utc_exclusive", "strict_lt_cutoff_verified",
    },
}


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def load_json_no_dup_keys(text: str, label: str = "") -> dict:
    """Strictly parse JSON rejecting ANY duplicate object key at any nesting depth."""
    def _hook(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise AssertionError(f"Duplicate JSON key '{k}' in {label}")
            obj[k] = v
        return obj
    data = json.loads(text, object_pairs_hook=_hook)
    if not isinstance(data, dict):
        raise AssertionError(f"Expected JSON object in {label}")
    return data


def check_json_schemas_and_keys(card_dir: Path) -> dict:
    loaded = {}
    for rel, allowed in ALLOWED_TOP_KEYS.items():
        p = card_dir / rel
        if not p.exists():
            raise AssertionError(f"Missing required JSON file: {rel}")
        obj = load_json_no_dup_keys(p.read_text(encoding="utf-8"), label=rel)
        keys = set(obj.keys())
        unknown = keys - allowed
        missing = allowed - keys
        if unknown:
            raise AssertionError(f"Unknown top-level keys in {rel}: {sorted(unknown)}")
        if missing:
            raise AssertionError(f"Missing top-level keys in {rel}: {sorted(missing)}")
        loaded[rel] = obj

    # Also check private JSONs for duplicate keys
    for priv_rel in ("private_local/INPUT_MANIFEST.json", "private_local/EXPOSURE.json"):
        pp = card_dir / priv_rel
        if not pp.exists():
            raise AssertionError(f"Missing private JSON: {priv_rel}")
        load_json_no_dup_keys(pp.read_text(encoding="utf-8"), label=priv_rel)
    return loaded


def check_exposure_and_time_lock(card_dir: Path, jsons: dict) -> dict:
    exp = jsons["evidence/exposure_audit.json"]
    if exp["real_y_zero_claim"] is not False:
        raise AssertionError("EXPOSURE violation: post-hoc geometry MUST NOT claim real_y_zero_claim=True")
    if exp["posthoc_future_price_exposed_2016_2017"] is not True:
        raise AssertionError("EXPOSURE violation: posthoc_future_price_exposed_2016_2017 must be True")
    for zkey in ("val_2018_2019_rows_read", "outer_2020_2026_rows_read", "transfer_symbols_5_rows_read", "outer_tickets_new", "gpu_hours", "manual_chart_review_count"):
        if exp[zkey] != 0:
            raise AssertionError(f"EXPOSURE non-zero forbidden counter {zkey}={exp[zkey]}")
    if exp["max_close_ts_utc_across_all_tfs"] >= CUTOFF_TS:
        raise AssertionError("EXPOSURE timestamp >= CUTOFF_TS")

    priv = card_dir / "private_local"
    allowed_syms = set(ACTIVE_D10_SYMBOLS_1617)
    forbidden_syms = set(FORBIDDEN_TRANSFER_SYMBOLS_5)
    req_parquets = (
        "natural_waves.parquet",
        "wave_relations.parquet",
        "wave_descriptors.parquet",
        "wave_cluster_membership.parquet",
        "independent_reference_moves.parquet",
        "legacy_r2_comparison.parquet",
    )
    pq_stats = {}
    for name in req_parquets:
        p = priv / name
        if not p.exists():
            raise AssertionError(f"Missing private parquet: {name}")
        df = pq.read_table(p).to_pandas()
        if len(df) == 0:
            raise AssertionError(f"Empty private parquet: {name}")
        if "symbol" in df.columns:
            syms = set(df["symbol"].astype(str).unique())
            if syms & forbidden_syms:
                raise AssertionError(f"Forbidden transfer symbol in {name}: {sorted(syms & forbidden_syms)}")
            if syms - allowed_syms:
                raise AssertionError(f"Unexpected symbol in {name}: {sorted(syms - allowed_syms)}")
        for col in ("start_extreme_ts", "start_confirmed_ts", "end_extreme_ts", "end_confirmed_ts", "available_at", "start_ts", "end_ts"):
            if col in df.columns:
                vals = df[col].to_numpy(dtype=np.int64)
                pos = vals[vals >= 0]
                if len(pos) > 0:
                    if int(pos.max()) >= CUTOFF_TS:
                        raise AssertionError(f"Time-lock breach in {name}.{col}: max={int(pos.max())} >= {CUTOFF_TS}")
                    if int(pos.min()) < START_TS:
                        raise AssertionError(f"Lower time bound breach in {name}.{col}: min={int(pos.min())} < {START_TS}")
        pq_stats[name] = int(len(df))
    return pq_stats


def check_bottom_up_recomputation(card_dir: Path, jsons: dict) -> dict:
    """Recompute key verdicts & metrics bottom-up from raw parquets and base counts."""
    priv = card_dir / "private_local"
    waves = pq.read_table(priv / "natural_waves.parquet").to_pandas()
    rels = pq.read_table(priv / "wave_relations.parquet").to_pandas()
    desc = pq.read_table(priv / "wave_descriptors.parquet").to_pandas()
    memb = pq.read_table(priv / "wave_cluster_membership.parquet").to_pandas()
    bench = pq.read_table(priv / "independent_reference_moves.parquet").to_pandas()
    r2c = pq.read_table(priv / "legacy_r2_comparison.parquet").to_pandas()

    summ = jsons["evidence/summary.json"]
    clk = jsons["evidence/causal_clock_audit.json"]
    rec = jsons["evidence/large_move_recall.json"]
    fi = jsons["evidence/false_identification_audit.json"]
    cs = jsons["evidence/cluster_stability.json"]
    r2j = jsons["evidence/legacy_r2_disagreement.json"]
    syn = jsons["evidence/synthetic_ground_truth.json"]
    rep = jsons["evidence/independent_algorithm_replay.json"]
    cons = jsons["evidence/universe_conservation.json"]

    # 1. Row-count & conservation checks
    n_w = len(waves)
    if not (n_w == len(rels) == len(desc) == len(memb) == clk["total_waves_checked"] == summ["headline_metrics"]["total_waves_all_censoring"]):
        raise AssertionError(f"Wave count mismatch across tables: {n_w}")
    for tf, c in cons["by_tf"].items():
        if c["raw_parquet_rows"] != c["zero_active_future_rows_dropped"] + c["pre_main_warmup_rows"] + c["active_total_rows"]:
            raise AssertionError(f"Illegal conservation count in {tf}")
        if c["active_total_rows"] != c["valid_active_rows"] + c["unknown_active_rows"]:
            raise AssertionError(f"Illegal active count in {tf}")
        if any(v < 0 for v in (c["raw_parquet_rows"], c["valid_active_rows"], c["unknown_active_rows"])):
            raise AssertionError(f"Negative count in {tf}")

    # 2. Causal clock invariants directly on natural_waves.parquet
    if int((waves["start_extreme_at"] > waves["start_confirmed_at"]).sum()) > 0:
        raise AssertionError("Clock breach: start_extreme_at > start_confirmed_at")
    conf = waves[waves["is_end_confirmed"]]
    if int((conf["end_extreme_at"] > conf["end_confirmed_at"]).sum()) > 0:
        raise AssertionError("Clock breach: end_extreme_at > end_confirmed_at")
    if int((conf["available_at"] < conf["end_confirmed_ts"]).sum()) > 0:
        raise AssertionError("Clock breach: available_at < end_confirmed_ts")
    if int((waves["duration_bars"] <= 0).sum()) > 0:
        raise AssertionError("Illegal non-positive wave duration")
    if int((waves["amplitude_atr"] < waves["scale_theta"] - 1e-8).sum()) > 0:
        raise AssertionError("Illegal wave amplitude < theta")

    # 3. Bottom-up LARGE_MOVE_COVERAGE_VERDICT from independent_reference_moves.parquet
    b8 = bench[bench["in_dedup_ge8"] & bench["is_confirmable_non_censored"]]
    recomp_pool_rec = round(float(b8["best_single_hit"].mean()), 6)
    if abs(recomp_pool_rec - float(rec["primary_ge8_confirmable_pooled_recall"])) > 1e-6:
        raise AssertionError(f"Recall mismatch: bottom-up {recomp_pool_rec} vs JSON {rec['primary_ge8_confirmable_pooled_recall']}")
    tf_recs = {}
    tf_ns = {}
    for tf in TIMEFRAMES:
        sub = b8[b8["tf"] == tf]
        tf_ns[tf] = len(sub)
        tf_recs[tf] = round(float(sub["best_single_hit"].mean()), 6) if len(sub) else None
        if tf_recs[tf] != rec["primary_ge8_confirmable_by_tf_recall"][tf]:
            raise AssertionError(f"TF recall mismatch for {tf}: {tf_recs[tf]} vs {rec['primary_ge8_confirmable_by_tf_recall'][tf]}")
    exp_cov_v = (
        "INCONCLUSIVE" if min(tf_ns.values()) < 5
        else ("ESTABLISHED" if (recomp_pool_rec >= RECALL_TARGET_RATE and all(r >= RECALL_TARGET_RATE for r in tf_recs.values())) else "NOT_ESTABLISHED")
    )
    if rec["large_move_coverage_verdict"] != exp_cov_v or summ["verdicts"]["LARGE_MOVE_COVERAGE_VERDICT"] != exp_cov_v:
        raise AssertionError(f"Falsified LARGE_MOVE_COVERAGE_VERDICT: expected {exp_cov_v}, got {rec['large_move_coverage_verdict']}")

    # 4. Bottom-up 6 reverse false-ID shares from wave_descriptors.parquet
    ge4 = desc[desc["is_complete"] & (desc["amplitude_atr"] >= 4.0)]
    fi4 = fi["large_waves_ge_4_atr"]["pooled_all_4tf_4scales"]
    checks_fi = {
        "BOTTOM_ATR_DENOMINATOR_SHARE": float((ge4["start_atr_pct_rank"] <= 0.10).mean()),
        "SINGLE_BAR_DOMINATED_SHARE": float((ge4["largest_bar_contribution"] >= 0.50).mean()),
        "GAP_DOMINATED_SHARE": float((ge4["gap_contribution"] >= 0.50).mean()),
        "HIGH_DRAWDOWN_SHARE": float((ge4["dd_ratio"] >= 0.50).mean()),
        "DUPLICATE_WAVE_SHARE": float(ge4["is_duplicate_cross_scale_iou85"].mean()),
        "UNMATCHED_WAVE_SHARE": float((~ge4["wave_matched_benchmark_ge4"]).mean()),
    }
    for k, val in checks_fi.items():
        if abs(round(val, 6) - float(fi4[k])) > 1e-6:
            raise AssertionError(f"False-ID bottom-up mismatch on {k}: {val} vs {fi4[k]}")

    # 5. Bottom-up NATURAL_TAXONOMY_VERDICT from cluster_stability base by_k numbers
    def _any_pass(ch_obj: dict) -> bool:
        for k_s, v in ch_obj["by_k"].items():
            ok = (
                v["block_resample_ari_median"] >= STABILITY_ARI_MIN
                and v["all_clusters_meet_support_gate"]
                and v["cross_year_ari"] >= STABILITY_CROSS_YEAR_ARI_MIN
                and v["loso_ari_median"] >= STABILITY_LOSO_ARI_MIN
                and v["silhouette_score"] >= STABILITY_SILHOUETTE_MIN
            )
            if ok != v["passes_full_discrete_taxonomy_gate"]:
                raise AssertionError(f"Cluster gate flag mismatch at {ch_obj['channel_name']} K={k_s}")
            if ok:
                return True
        return False

    a_p = _any_pass(cs["channel_a"])
    b_p = _any_pass(cs["channel_b"])
    best_a_k = cs["channel_a"]["selected_k_unsupervised"]
    best_b_k = cs["channel_b"]["selected_k_unsupervised"]
    if cs["channel_a"]["fit_pool_n"] < 300:
        exp_tax = "INSUFFICIENT_SUPPORT"
        exp_cnt = 0
    elif a_p and b_p:
        exp_tax = "STABLE_TYPES_FOUND"
        exp_cnt = int(min(best_a_k, best_b_k))
    elif a_p or b_p:
        cc_k = str(best_a_k if a_p else best_b_k)
        if cs["cross_channel_agreement"][cc_k]["ari_a_vs_b"] >= 0.35:
            exp_tax = "STABLE_TYPES_FOUND"
            exp_cnt = int(best_a_k if a_p else best_b_k)
        else:
            exp_tax = "CONTINUOUS_SPECTRUM"
            exp_cnt = 0
    else:
        max_sil = max(
            max(v["silhouette_score"] for v in cs["channel_a"]["by_k"].values()),
            max(v["silhouette_score"] for v in cs["channel_b"]["by_k"].values()),
        )
        exp_tax = "CONTINUOUS_SPECTRUM" if max_sil < STABILITY_SILHOUETTE_MIN else "NOT_ESTABLISHED"
        exp_cnt = 0
    if cs["natural_taxonomy_verdict"] != exp_tax or summ["verdicts"]["NATURAL_TAXONOMY_VERDICT"] != exp_tax:
        raise AssertionError(f"Falsified NATURAL_TAXONOMY_VERDICT: expected {exp_tax}, got {cs['natural_taxonomy_verdict']}")
    if cs["stable_discrete_type_count"] != exp_cnt:
        raise AssertionError(f"Mismatched stable_discrete_type_count: expected {exp_cnt}, got {cs['stable_discrete_type_count']}")

    # 6. Bottom-up Legacy R2 waterfall sum & parity
    for tier_lbl, jkey in (("NAT_LARGE_GE_4_ATR", "ge_4_atr"), ("NAT_LARGE_GE_8_ATR", "ge_8_atr")):
        sub = r2c[(r2c["tier"] == tier_lbl) & r2c["r2_uncensored_at_a"]]
        a_cnt = int(sub["r2_hit_at_start_a"].sum())
        c_cnt = int((~sub["r2_hit_at_start_a"]).sum())
        jblk = r2j[jkey]["independent_wave_2x2_and_attribution"]["pooled_all_4tf"]
        if a_cnt != jblk["table_2x2_at_start_a"]["A_both_hit"] or c_cnt != jblk["table_2x2_at_start_a"]["C_nat_large_missed_by_r2_at_a"]:
            raise AssertionError(f"Legacy R2 bottom-up 2x2 mismatch on {tier_lbl}")
        if sum(jblk["type_c_sequential_waterfall_counts"].values()) != c_cnt:
            raise AssertionError(f"Legacy R2 waterfall sum != C on {tier_lbl}")

    # 7. Wave extraction & engineering verdicts + immutable locks
    exp_we = "PASS" if (syn["gate_pass"] and rep["gate_pass"] and clk["all_clock_invariants_exact"] and cons["all_tfs_conservation_exact"]) else "FAIL"
    if summ["verdicts"]["WAVE_EXTRACTION_VERDICT"] != exp_we:
        raise AssertionError(f"Falsified WAVE_EXTRACTION_VERDICT: expected {exp_we}")
    locks = summ["immutable_locks"]
    if (
        locks["PREDICTIVE_EDGE"] != "NOT_TESTED"
        or locks["TRADING_PROFITABILITY"] != "NOT_TESTED"
        or locks["OUTER_TICKETS_NEW"] != 0
        or locks["GPU_HOURS"] != 0
        or locks["NEXT_RESEARCH_AUTHORIZATION"] != "NOT_ISSUED"
    ):
        raise AssertionError(f"Immutable lock violation: {locks}")

    return {
        "waves_verified": int(n_w),
        "benchmark_ge8_confirmable_n": int(len(b8)),
        "bottom_up_ge8_recall": recomp_pool_rec,
        "bottom_up_coverage_verdict": exp_cov_v,
        "bottom_up_taxonomy_verdict": cs["natural_taxonomy_verdict"],
        "bottom_up_wave_extraction_verdict": exp_we,
    }


def check_ast_and_hygiene(card_dir: Path) -> dict:
    # Zero images
    imgs = [p.relative_to(card_dir).as_posix() for p in card_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    if imgs:
        raise AssertionError(f"Forbidden image files found: {imgs}")

    # AST: zero market-data references and zero import of w1_dc inside w1_bruteforce.py
    for p in sorted((card_dir / "src").glob("*.py")):
        txt = p.read_text(encoding="utf-8")
        tree = ast.parse(txt, filename=p.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if "market-data" in node.value or "tq-pro-archive" in node.value:
                    raise AssertionError(f"Unexpected market-data reference in {p.name}")
            if p.name == "w1_bruteforce.py":
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if "w1_dc" in alias.name:
                            raise AssertionError("w1_bruteforce.py imports w1_dc!")
                elif isinstance(node, ast.ImportFrom) and node.module and "w1_dc" in node.module:
                    raise AssertionError("w1_bruteforce.py imports from w1_dc!")

    # Manifest SHA256 + zero host paths + REVIEW.zip private isolation
    manifest = load_json_no_dup_keys((card_dir / "ARTIFACT_MANIFEST.json").read_text(encoding="utf-8"), "ARTIFACT_MANIFEST.json")
    for entry in manifest["files"]:
        fp = card_dir / entry["path"]
        if not fp.exists():
            raise AssertionError(f"Missing manifest file: {entry['path']}")
        if _sha256(fp) != entry["sha256"]:
            raise AssertionError(f"Manifest SHA256 mismatch on {entry['path']}")
        if HOST_RE.search(fp.read_text(encoding="utf-8", errors="replace")):
            raise AssertionError(f"Host path leak in {entry['path']}")

    zpath = card_dir / f"{WORK_ORDER}_REVIEW.zip"
    if not zpath.exists():
        raise AssertionError(f"Missing review zip: {zpath.name}")
    with zipfile.ZipFile(zpath, "r") as zf:
        for info in zf.infolist():
            if "private_local" in info.filename or info.filename.endswith((".parquet", ".npz", ".pkl")):
                raise AssertionError(f"Private artifact leaked into REVIEW.zip: {info.filename}")
            if HOST_RE.search(zf.read(info).decode("utf-8", errors="replace")):
                raise AssertionError(f"Host path leak inside REVIEW.zip member: {info.filename}")

    # Protected baselines untouched
    for rel, exp_sha in PROTECTED_BASELINES.items():
        act = _sha256(REPO_ROOT / rel)
        if act != exp_sha:
            raise AssertionError(f"Protected baseline altered: {rel} ({act} != {exp_sha})")

    # Report key-number parity against summary.json
    rep_txt = (card_dir / "REPORT.md").read_text(encoding="utf-8")
    atlas_txt = (card_dir / "NATURAL_WAVE_ATLAS.md").read_text(encoding="utf-8")
    r2_txt = (card_dir / "LEGACY_R2_FAILURE_ANALYSIS.md").read_text(encoding="utf-8")
    summ = json.loads((card_dir / "evidence/summary.json").read_text(encoding="utf-8"))
    for vkey in ("ENGINEERING_VERDICT", "WAVE_EXTRACTION_VERDICT", "LARGE_MOVE_COVERAGE_VERDICT", "NATURAL_TAXONOMY_VERDICT"):
        if summ["verdicts"][vkey] not in rep_txt:
            raise AssertionError(f"REPORT.md missing verdict {vkey}={summ['verdicts'][vkey]}")
    if str(summ["headline_metrics"]["total_complete_uncensored_waves"]) not in atlas_txt:
        raise AssertionError("NATURAL_WAVE_ATLAS.md missing total_complete_uncensored_waves")
    if "18606" not in r2_txt:
        raise AssertionError("LEGACY_R2_FAILURE_ANALYSIS.md missing R2 parity count 18606")

    return {
        "image_files": 0,
        "manifest_files_verified": len(manifest["files"]),
        "protected_baselines_intact": True,
        "bruteforce_isolated_from_w1_dc": True,
    }


def run_10_tamper_tests(card_dir: Path, jsons: dict) -> dict:
    """Isolated tamper suite in TMPDIR; all 10 violations MUST raise AssertionError."""
    res = {}
    with tempfile.TemporaryDirectory(prefix="d13_nwa_tamper_") as td:
        tmp = Path(td)

        def _expect_fail(name: str, fn) -> None:
            try:
                fn()
            except AssertionError as exc:
                res[name] = {"caught": True, "reason": str(exc)[:140]}
                return
            raise RuntimeError(f"Tamper test {name} FAILED to catch violation!")

        # T01: Unknown JSON key
        c1 = tmp / "c1"
        (c1 / "evidence").mkdir(parents=True)
        for rel, obj in jsons.items():
            p = c1 / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(obj), encoding="utf-8")
        (c1 / "private_local").mkdir()
        (c1 / "private_local/INPUT_MANIFEST.json").write_text("{}", encoding="utf-8")
        (c1 / "private_local/EXPOSURE.json").write_text("{}", encoding="utf-8")
        bad_s = dict(jsons["evidence/summary.json"]); bad_s["rogue_unknown_key"] = 123
        (c1 / "evidence/summary.json").write_text(json.dumps(bad_s), encoding="utf-8")
        _expect_fail("T01_UNKNOWN_KEY", lambda: check_json_schemas_and_keys(c1))

        # T02: Duplicate JSON key
        _expect_fail("T02_DUPLICATE_KEY", lambda: load_json_no_dup_keys('{"a": 1, "a": 2}', "dup.json"))

        # T03: Illegal conservation count
        j3 = json.loads(json.dumps(jsons))
        j3["evidence/universe_conservation.json"]["by_tf"]["5m"]["valid_active_rows"] += 1
        _expect_fail("T03_ILLEGAL_COUNT", lambda: check_bottom_up_recomputation(card_dir, j3))

        # T04: Timestamp >= CUTOFF_TS
        j4 = json.loads(json.dumps(jsons))
        j4["evidence/exposure_audit.json"]["max_close_ts_utc_across_all_tfs"] = CUTOFF_TS
        _expect_fail("T04_TIMESTAMP_OUT_OF_BOUNDS", lambda: check_exposure_and_time_lock(card_dir, j4))

        # T05: Transfer symbol injection in private parquet
        c5 = tmp / "c5"
        (c5 / "private_local").mkdir(parents=True)
        bad_df = pd.DataFrame({"symbol": ["SHFE.rb"], "start_extreme_ts": [1480000000]})
        for nm in (
            "natural_waves.parquet", "wave_relations.parquet", "wave_descriptors.parquet",
            "wave_cluster_membership.parquet", "independent_reference_moves.parquet", "legacy_r2_comparison.parquet",
        ):
            bad_df.to_parquet(c5 / "private_local" / nm, index=False)
        _expect_fail("T05_TRANSFER_SYMBOL", lambda: check_exposure_and_time_lock(c5, jsons))

        # T06: Forbidden real_y_zero_claim = True
        j6 = json.loads(json.dumps(jsons))
        j6["evidence/exposure_audit.json"]["real_y_zero_claim"] = True
        _expect_fail("T06_FALSE_REAL_Y_ZERO", lambda: check_exposure_and_time_lock(card_dir, j6))

        # T07: Falsified verdict caught by bottom-up recomputation
        j7 = json.loads(json.dumps(jsons))
        cur_v = j7["evidence/large_move_recall.json"]["large_move_coverage_verdict"]
        j7["evidence/large_move_recall.json"]["large_move_coverage_verdict"] = "NOT_ESTABLISHED" if cur_v == "ESTABLISHED" else "ESTABLISHED"
        _expect_fail("T07_FALSIFIED_VERDICT", lambda: check_bottom_up_recomputation(card_dir, j7))

        # T08: Forbidden image file
        c8 = tmp / "c8"; (c8 / "src").mkdir(parents=True)
        (c8 / "plot.png").write_bytes(b"\x89PNG")
        _expect_fail("T08_IMAGE_FILE", lambda: check_ast_and_hygiene(c8))

        # T09: Host path leak in manifest file
        c9 = tmp / "c9"; (c9 / "src").mkdir(parents=True)
        fake_host = "/" + "Users" + "/someone/secret\n"
        (c9 / "leak.txt").write_text(fake_host, encoding="utf-8")
        (c9 / "ARTIFACT_MANIFEST.json").write_text(
            json.dumps({"files": [{"path": "leak.txt", "sha256": _sha256(c9 / "leak.txt")}]}), encoding="utf-8"
        )
        _expect_fail("T09_HOST_PATH_LEAK", lambda: check_ast_and_hygiene(c9))

        # T10: Manifest SHA256 mismatch
        c10 = tmp / "c10"; (c10 / "src").mkdir(parents=True)
        (c10 / "ok.txt").write_text("clean\n", encoding="utf-8")
        (c10 / "ARTIFACT_MANIFEST.json").write_text(
            json.dumps({"files": [{"path": "ok.txt", "sha256": "0" * 64}]}), encoding="utf-8"
        )
        _expect_fail("T10_MANIFEST_TAMPER", lambda: check_ast_and_hygiene(c10))

    return res


def main() -> int:
    jsons = check_json_schemas_and_keys(CARD_DIR)
    pq_stats = check_exposure_and_time_lock(CARD_DIR, jsons)
    recomp = check_bottom_up_recomputation(CARD_DIR, jsons)
    hygiene = check_ast_and_hygiene(CARD_DIR)
    tampers = run_10_tamper_tests(CARD_DIR, jsons)

    report = {
        "schema_version": "D13_NATURAL_WAVE_VERIFY_V1",
        "work_order": WORK_ORDER,
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "json_schemas_verified": len(jsons),
        "private_parquet_rows": pq_stats,
        "bottom_up_recomputation": recomp,
        "hygiene_and_ast": hygiene,
        "tamper_tests_10": tampers,
        "verdict": "PASS_ALL_GATES_AND_10_TAMPER_TESTS",
    }
    (CARD_DIR / "evidence/verify_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "verdict": report["verdict"],
        "bottom_up": recomp,
        "manifest_files_verified": hygiene["manifest_files_verified"],
        "tamper_caught": len(tampers),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
