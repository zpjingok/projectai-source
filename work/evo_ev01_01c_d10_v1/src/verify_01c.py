"""Pure Python >= 3.9 stdlib offline bundle verifier and 16-case tamper test suite
for LC5-EVO-D1.2 / 01c / EV01 D10 expansion.

Requires ZERO third-party packages and ZERO local commercial market-data files,
so Subagent-RedTeam and cloud Gemini can run `verify` and `tamper-test` directly
under `/usr/bin/python3 -B` inside an isolated unzipped empty directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from ev01.core_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    DOMESTIC_ALLOWED_10,
    EV01Reject,
    NEW_9_D10_SYMBOLS,
    REUSED_01B_SYMBOL,
    SEGMENT_FIRST_REJECT_ORDER,
    audit_no_fake_zero_on_missing,
    audit_python_sources_ast,
    build_synthetic_d10_edge_twins,
    canonical_hash,
    compute_parametric_mde_d10,
    guard_clock_edges_columns,
    guard_cutoff_shanghai,
    guard_d10_symbol,
    guard_zero_y_columns,
    verify_conservation_bucket,
)
from render_report import render_report_markdown

FOLD_NAMES = ("train_2016_2019", "val_2020", "val_2021", "val_2022", "val_2023")
YEAR_NAMES = tuple(str(y) for y in range(2016, 2024))


def _verify_hash_field(doc: Dict[str, Any], hash_key: str, label: str) -> None:
    if hash_key not in doc:
        raise EV01Reject("MISSING_HASH_FIELD", f"{label}:{hash_key}")
    body = {k: v for k, v in doc.items() if k != hash_key}
    exp = canonical_hash(body)
    if doc[hash_key] != exp:
        raise EV01Reject("ARTIFACT_HASH_MISMATCH", f"{label}: stored={doc[hash_key]} != computed={exp}")


def verify_bundle(bundle_dir: Path) -> Dict[str, Any]:
    bdir = Path(bundle_dir).resolve()
    ev = bdir / "evidence"

    # 1. AST static audit of all python sources in bundle
    py_files = sorted((bdir / "src").rglob("*.py")) + sorted((bdir / "tests").rglob("*.py"))
    ast_res = audit_python_sources_ast(py_files)

    # 2. Load governance & evidence JSONs and verify internal canonical hashes
    proto_bytes = (bdir / "PROTOCOL.json").read_bytes()
    proto = json.loads(proto_bytes.decode("utf-8"))
    proto_sha = hashlib.sha256(proto_bytes).hexdigest()

    im_bytes = (bdir / "INPUT_MANIFEST.json").read_bytes()
    im = json.loads(im_bytes.decode("utf-8"))
    im_sha = hashlib.sha256(im_bytes).hexdigest()
    if im.get("protocol_sha256") != proto_sha:
        raise EV01Reject("PROTOCOL_SHA_MISMATCH", "INPUT_MANIFEST.protocol_sha256 != PROTOCOL.json")

    exp = json.loads((bdir / "EXPOSURE.json").read_text(encoding="utf-8"))
    fp = json.loads((bdir / "FOLD_PROOF.json").read_text(encoding="utf-8"))
    _verify_hash_field(fp, "fold_proof_hash", "FOLD_PROOF.json")

    chk = json.loads((ev / "checks.json").read_text(encoding="utf-8"))
    _verify_hash_field(chk, "checks_hash", "checks.json")
    if chk.get("protocol_sha256") != proto_sha or chk.get("input_manifest_sha256") != im_sha:
        raise EV01Reject("CHECKS_MANIFEST_SHA_MISMATCH", "checks.json SHA mismatch")
    if not chk.get("all_g0_checks_passed", False):
        raise EV01Reject("G0_GATE_FAILED", json.dumps(chk.get("gates", {})))

    cov = json.loads((ev / "coverage_by_fold.json").read_text(encoding="utf-8"))
    _verify_hash_field(cov, "coverage_hash", "coverage_by_fold.json")

    cea = json.loads((ev / "clock_edges_audit.json").read_text(encoding="utf-8"))
    _verify_hash_field(cea, "audit_hash", "clock_edges_audit.json")

    roll = json.loads((ev / "roll_window_audit.json").read_text(encoding="utf-8"))
    _verify_hash_field(roll, "audit_hash", "roll_window_audit.json")

    edges = json.loads((ev / "nine_new_symbols_edge_reconciliations.json").read_text(encoding="utf-8"))
    _verify_hash_field(edges, "reconciliation_hash", "nine_new_symbols_edge_reconciliations.json")

    mde = json.loads((ev / "detectable_effect.json").read_text(encoding="utf-8"))
    _verify_hash_field(mde, "mde_hash", "detectable_effect.json")

    cost = json.loads((ev / "cost_envelope.json").read_text(encoding="utf-8"))
    _verify_hash_field(cost, "cost_hash", "cost_envelope.json")

    # 3. Verify D10 10-symbol whitelist, cutoff < 1704067200, dual column guard (ADV-01B-RT-02), and DCE.p INC-E01-S2-01
    for s in cov.get("symbols", []):
        guard_d10_symbol(s)
    if tuple(cov.get("symbols", [])) != DOMESTIC_ALLOWED_10:
        raise EV01Reject("D10_SYMBOL_LIST_MISMATCH", str(cov.get("symbols")))
    for s in exp.get("symbols_accessed", []):
        guard_d10_symbol(s)
    if tuple(exp.get("symbols_accessed", [])) != DOMESTIC_ALLOWED_10:
        raise EV01Reject("EXPOSURE_D10_SYMBOL_LIST_MISMATCH", str(exp.get("symbols_accessed")))
    if exp.get("t5_symbols_accessed") or exp.get("non_d10_symbols_accessed"):
        raise EV01Reject("UNAUTHORIZED_SYMBOL_EXPOSURE", json.dumps(exp))
    if exp.get("y_labels_or_future_prices_accessed") or exp.get("w2_outcomes_or_scores_accessed"):
        raise EV01Reject("FORBIDDEN_Y_EXPOSURE", json.dumps(exp))
    guard_cutoff_shanghai(int(exp["max_timestamp_shanghai_accessed"]), "exposure_max_ts")
    guard_cutoff_shanghai(int(cea["max_close_ts"]), "clock_edges_max_close_ts")
    guard_clock_edges_columns(cea["columns"], require_exact_schema=True)

    inc = cea.get("historical_incident_inherited_dce_p") or {}
    if (
        inc.get("incident_id") != "INC-E01-S2-01"
        or inc.get("classification") != "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION"
        or int(inc.get("ev01_01c_new_post_2023_exposure", -1)) != 0
    ):
        raise EV01Reject("MISSING_DCE_P_INC_E01_S2_01_FOOTNOTE", json.dumps(inc))

    if (
        not cea.get("zero_duplicate_active_symbol_timestamps", False)
        or int(cea.get("unique_active_symbol_close_ts_count", -1)) != int(cov["d10_overall_2016_2023"]["active_main_source_bars"])
    ):
        raise EV01Reject("DUPLICATE_ACTIVE_CLOCK_KEY", "unique_active_symbol_close_ts_count != active_main_source_bars")

    access_rows = [
        json.loads(ln)
        for ln in (ev / "data_access_log.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    if len(access_rows) != 362:
        raise EV01Reject("ACCESS_LOG_COUNT_MISMATCH", f"got {len(access_rows)}, expected 362")
    for ar in access_rows:
        if ar["symbol"] != "D10_ALL_10_APPROVED":
            guard_d10_symbol(ar["symbol"])
        if int(ar.get("post_2023_rows_materialized", -1)) != 0:
            raise EV01Reject("POST_2023_ROWS_MATERIALIZED", json.dumps(ar))
        if int(ar.get("non_d10_rows_materialized", -1)) != 0:
            raise EV01Reject("NON_D10_ROWS_MATERIALIZED", json.dumps(ar))
        if ar.get("outcome_columns_projected"):
            raise EV01Reject("FORBIDDEN_Y_OR_OUTCOME_FIELD", json.dumps(ar))
        guard_zero_y_columns(ar.get("columns_projected", []))

    # 4. Verify mutually exclusive first-reject conservation across D10, 8 years, 5 folds, 10 symbols, and 331 segments
    ov = cov["d10_overall_2016_2023"]
    verify_conservation_bucket(ov, "D10_OVERALL")
    for y in YEAR_NAMES:
        verify_conservation_bucket(cov["d10_by_year"][y], f"D10_YEAR_{y}")
    for f in FOLD_NAMES:
        verify_conservation_bucket(cov["d10_by_fold"][f], f"D10_FOLD_{f}")
    for sym in DOMESTIC_ALLOWED_10:
        sb = cov["by_symbol"][sym]
        verify_conservation_bucket(sb["overall_2016_2023"], f"{sym}_OVERALL")
        for y in YEAR_NAMES:
            verify_conservation_bucket(sb["by_year"][y], f"{sym}_YEAR_{y}")
        for f in FOLD_NAMES:
            verify_conservation_bucket(sb["by_fold"][f], f"{sym}_FOLD_{f}")

        if sum(int(sb["by_year"][y]["segment_source_bars"]) for y in YEAR_NAMES) != int(sb["overall_2016_2023"]["segment_source_bars"]):
            raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"{sym} year sum != symbol overall")
        if sum(int(sb["by_fold"][f]["eligible_bars"]) for f in FOLD_NAMES) != int(sb["overall_2016_2023"]["eligible_bars"]):
            raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"{sym} fold sum != symbol overall")
        if sum(int(sb["by_fold"][f]["non_overlapping_32bar_blocks"]) for f in FOLD_NAMES) != int(
            sb["overall_2016_2023"]["non_overlapping_32bar_blocks"]
        ):
            raise EV01Reject("BLOCK_PARTITION_NOT_ADDITIVE", f"{sym} fold blocks != symbol blocks")

    for metric in ("segment_source_bars", "active_main_source_bars", "eligible_bars", "non_overlapping_32bar_blocks"):
        if sum(int(cov["d10_by_year"][y][metric]) for y in YEAR_NAMES) != int(ov[metric]):
            raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"D10 year sum {metric} != overall")
        if sum(int(cov["d10_by_fold"][f][metric]) for f in FOLD_NAMES) != int(ov[metric]):
            raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"D10 fold sum {metric} != overall")
        if sum(int(cov["by_symbol"][s]["overall_2016_2023"][metric]) for s in DOMESTIC_ALLOWED_10) != int(ov[metric]):
            raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"D10 symbol sum {metric} != overall")

    if int(fp.get("cross_fold_shared_block_ids_after_anchor_assignment", -1)) != 0:
        raise EV01Reject("CROSS_FOLD_BLOCK_OVERLAP", json.dumps(fp))

    seg_list = cea["segments"]
    if len(seg_list) != 331:
        raise EV01Reject("SEGMENT_COUNT_MISMATCH", str(len(seg_list)))
    for sg in seg_list:
        guard_d10_symbol(sg["symbol"])
        guard_cutoff_shanghai(int(sg["max_close_ts"]), f"seg_{sg['contract_id']}")
        s_tot = int(sg["n_segment_bars_lt2024"])
        s_sum = int(sg["n_eligible_u60_bars"]) + sum(int(sg["segment_first_rejects"][k]) for k in SEGMENT_FIRST_REJECT_ORDER)
        if s_tot != s_sum:
            raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"segment {sg['segment_key']}: {s_tot} != {s_sum}")
    if sum(int(sg["n_segment_bars_lt2024"]) for sg in seg_list) != int(ov["segment_source_bars"]):
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", "331 segments sum != D10 overall segment_source_bars")

    # 5. Verify E01 107,685 & 160/160 parity, 01b CZCE.OI slice parity, and E01/E02 18 HOLD slots preservation
    e01_p = cov["e01_exact_parity_verification"]
    if (
        int(ov["active_main_source_bars"]) != 107685
        or int(e01_p.get("ev01_01c_active_eval_bars_total", -1)) != 107685
        or int(e01_p.get("indicator_cells_verified", -1)) != 160
        or not e01_p.get("indicator_coverages_160_of_160_exact", False)
    ):
        raise EV01Reject("E01_PARITY_VERIFICATION_BROKEN", json.dumps(e01_p))

    oi_p = cov.get("czce_oi_01b_slice_exact_parity") or {}
    oi_ov = cov["by_symbol"][REUSED_01B_SYMBOL]["overall_2016_2023"]
    if (
        not oi_p.get("overall_2016_2023_exact_equal", False)
        or not oi_p.get("all_8_years_exact_equal", False)
        or not oi_p.get("all_5_folds_exact_equal", False)
        or int(oi_ov["active_main_source_bars"]) != 12375
        or int(oi_ov["eligible_bars"]) != 12315
        or int(oi_ov["non_overlapping_32bar_blocks"]) != 385
        or int(oi_ov["strict_interior_32bar_blocks_no_straddle"]) != 381
    ):
        raise EV01Reject("CZCE_OI_01B_PARITY_BROKEN", json.dumps(oi_p))

    hold_blk = cov["preserved_e01_e02_18_hold_slots"]
    if (
        not hold_blk.get("u_pool_backfill_forbidden_enforced", False)
        or int(hold_blk.get("n_hold_slots", -1)) != 18
        or len(hold_blk.get("hold_slots", [])) != 18
    ):
        raise EV01Reject("E01_18_HOLD_SLOTS_VIOLATION", json.dumps(hold_blk))

    # 6. Verify roll window +-8 audit across 321 switches
    if roll.get("future_y_or_d8_prices_read") is not False or int(roll.get("cross_contract_tr_spliced_count", -1)) != 0:
        raise EV01Reject("ROLL_WINDOW_SPLICE_OR_Y_BREACH", json.dumps(roll))
    if int(roll.get("total_d10_roll_transitions", -1)) != 321:
        raise EV01Reject("ROLL_COUNT_MISMATCH", str(roll.get("total_d10_roll_transitions")))

    # 7. Replay 4 synthetic D10 edge twins & verify all 9 newly added symbols x 3 real sanitized edges
    twins = build_synthetic_d10_edge_twins()
    if not all(v["passed"] for v in twins.values()):
        raise EV01Reject("SYNTHETIC_EDGE_REPLAY_FAILED")
    if edges.get("raw_commercial_ohlc_prices_included") is not False or edges.get("future_y_or_outcomes_included") is not False:
        raise EV01Reject("EDGE_RAW_PRICE_OR_Y_LEAK")
    if tuple(edges.get("newly_audited_9_d10_symbols", [])) != NEW_9_D10_SYMBOLS:
        raise EV01Reject("NINE_NEW_SYMBOLS_LIST_MISMATCH")

    for sym in NEW_9_D10_SYMBOLS:
        se = edges["by_new_symbol"][sym]
        e1_r = se["edge_01_contract_roll_switch"]["real_sanitized_sample"]
        if int(e1_r["cross_contract_bars_spliced"]) != 0 or not e1_r["strict_temporal_order_outgoing_close_le_incoming_open"]:
            raise EV01Reject("EDGE_01_ROLL_SPLICE_BREACH", sym)
        if e1_r["outgoing_last_active_bar"]["h32_within_dom_window_ub"] is not False:
            raise EV01Reject("EDGE_01_OUTGOING_DOM_MATURITY_BREACH", sym)

        e2_r = se["edge_02_late_or_unclosed_240m_parent_interception"]["real_sanitized_sample"]
        if not (
            e2_r["has_closed_parent_240m"] is True
            and e2_r["unclosed_240m_intercepted"] is True
            and int(e2_r["parent_240m_close_ts"]) <= int(e2_r["close_ts"]) < int(e2_r["intercepted_unclosed_240m_close_ts"])
        ):
            raise EV01Reject("UNCLOSED_PARENT_LOOKAHEAD", f"{sym}:{json.dumps(e2_r)}")

        e3_blk = se["edge_03_missing_atr240_ma300_ma600_subdomain_fallback"]
        e3_act = e3_blk["real_active_u_pool_sample"]
        e3_v0 = e3_blk["real_segment_atr240_missing_v0_fallback_sample"]
        audit_no_fake_zero_on_missing(
            {
                "eligible_in_u_pool": e3_act["eligible_u60"],
                "mask_atr60": e3_act["has_atr60_strict"],
                "mask_atr14": True,
                "mask_atr240": e3_act["has_atr240_strict"],
                "log_atr14_over_atr60": e3_act["log_atr14_over_atr60"],
                "log_atr60_over_atr240": e3_act["log_atr60_over_atr240"],
            }
        )
        audit_no_fake_zero_on_missing(
            {
                "eligible_in_u_pool": True,
                "mask_atr60": e3_v0["has_atr60_strict"],
                "mask_atr14": True,
                "mask_atr240": e3_v0["has_atr240_strict"],
                "log_atr14_over_atr60": e3_v0["log_atr14_over_atr60"],
                "log_atr60_over_atr240": e3_v0["log_atr60_over_atr240"],
            }
        )
        if (
            not e3_act["eligible_u60"]
            or int(e3_blk["hard_screen_deletions_from_u_count"]) != 0
            or int(e3_blk["fake_zero_imputations_count"]) != 0
        ):
            raise EV01Reject("SUBDOMAIN_MISSING_DROPPED_FROM_U_POOL", sym)

    # 8. Independently recompute pure S-domain parametric MDE + step-up (0.25d..3.0d) + §3.4 BLIND_STOP/HOLD rulings
    if mde.get("real_y_used") is not False or mde.get("formal_power_claimed") is not False:
        raise EV01Reject("MDE_CLAIMED_REAL_Y_OR_FORMAL_POWER")

    per_sym_cap_summary = {
        s: {
            "eligible_bars_total": int(cov["by_symbol"][s]["overall_2016_2023"]["eligible_bars"]),
            "blocks_32_total": int(cov["by_symbol"][s]["overall_2016_2023"]["non_overlapping_32bar_blocks"]),
            "min_fold_eligible_bars": min(int(cov["by_symbol"][s]["by_fold"][f]["eligible_bars"]) for f in FOLD_NAMES),
            "max_val_fold_blocks_32": max(
                int(cov["by_symbol"][s]["by_fold"][f]["non_overlapping_32bar_blocks"])
                for f in FOLD_NAMES
                if f.startswith("val_")
            ),
        }
        for s in DOMESTIC_ALLOWED_10
    }
    mde_re = compute_parametric_mde_d10(
        n_eligible_bars_by_fold={f: int(cov["d10_by_fold"][f]["eligible_bars"]) for f in FOLD_NAMES},
        blocks_32_anchor_by_fold={f: int(cov["d10_by_fold"][f]["non_overlapping_32bar_blocks"]) for f in FOLD_NAMES},
        blocks_32_strict_interior_by_fold={
            f: int(cov["d10_by_fold"][f]["strict_interior_32bar_blocks_no_straddle"]) for f in FOLD_NAMES
        },
        blocks_sym_30d_by_fold={
            f: int(cov["d10_by_fold"][f]["symbol_x_30d_calendar_blocks_anchor"]) for f in FOLD_NAMES
        },
        blocks_sync_30d_by_fold={
            f: int(cov["d10_by_fold"][f]["cross_symbol_sync_30d_calendar_blocks_anchor"]) for f in FOLD_NAMES
        },
        per_symbol_summary=per_sym_cap_summary,
        d10_layer1_hold_subdomains=cov["d10_60m_layer1_hold_subdomains_lt_60pct"],
        n_e01_layer2_hold_slots=int(hold_blk["n_hold_slots"]),
    )
    if mde_re["continuous_g3_mde_curves"] != mde["continuous_g3_mde_curves"]:
        raise EV01Reject("MDE_CONTINUOUS_CURVE_MISMATCH")
    if mde_re["binary_and_g1_auc_mde_curves"] != mde["binary_and_g1_auc_mde_curves"]:
        raise EV01Reject("MDE_BINARY_CURVE_MISMATCH")
    if mde_re["d12_sec3_4_capacity_gates_and_blind_stops"] != mde["d12_sec3_4_capacity_gates_and_blind_stops"]:
        raise EV01Reject("SEC3_4_BLIND_STOP_GATE_VIOLATION")

    # 9. Verify static cost envelope monotonicity across all 10 D10 symbols + D10 pooled & zero future prices
    if cost.get("future_prices_used") is not False:
        raise EV01Reject("COST_USED_FUTURE_PRICES")
    for sym in DOMESTIC_ALLOWED_10:
        s_cost = cost["by_symbol"][sym]
        bp = s_cost["static_cost_constants"]["buffered_roundtrip_price"]
        if not (0.0 < float(bp["0t"]) < float(bp["1t"]) < float(bp["2t"])):
            raise EV01Reject("COST_NON_MONOTONIC", f"{sym}:{json.dumps(bp)}")
        for q_blk in (s_cost["overall_2016_2023"]["cost_1t_over_atr60"], s_cost["overall_2016_2023"]["cost_2t_over_atr60"]):
            qs = [float(q_blk[k]) for k in ("min", "p05", "p25", "p50", "p75", "p95", "p99", "max")]
            if any(qs[i] > qs[i + 1] + 1e-12 for i in range(len(qs) - 1)):
                raise EV01Reject("COST_QUANTILE_ORDER_BROKEN", f"{sym}:{json.dumps(q_blk)}")

    for q_blk in (cost["d10_pooled_2016_2023"]["cost_1t_over_atr60"], cost["d10_pooled_2016_2023"]["cost_2t_over_atr60"]):
        qs = [float(q_blk[k]) for k in ("min", "p05", "p25", "p50", "p75", "p95", "p99", "max")]
        if any(qs[i] > qs[i + 1] + 1e-12 for i in range(len(qs) - 1)):
            raise EV01Reject("COST_QUANTILE_ORDER_BROKEN", "D10_POOLED")

    # 10. Re-render REPORT.md from JSONs and assert byte-exact match
    rep_path = ev / "REPORT.md"
    if not rep_path.is_file():
        raise EV01Reject("REPORT_MD_MISSING")
    expected_md = render_report_markdown(bdir)
    actual_md = rep_path.read_text(encoding="utf-8")
    if actual_md != expected_md:
        raise EV01Reject("REPORT_MD_DRIFT_FROM_JSON")

    return {
        "verified": True,
        "symbols_verified": len(DOMESTIC_ALLOWED_10),
        "ast_files_audited": len(ast_res["audited_files"]),
        "access_log_entries_verified": len(access_rows),
        "segments_verified": len(seg_list),
        "active_bars_verified": int(ov["active_main_source_bars"]),
        "eligible_u60_bars_verified": int(ov["eligible_bars"]),
        "blocks_32_anchor_verified": int(ov["non_overlapping_32bar_blocks"]),
        "blocks_32_strict_interior_verified": int(ov["strict_interior_32bar_blocks_no_straddle"]),
        "mde_grid_cells_recomputed": len(mde_re["continuous_g3_mde_curves"]) + len(mde_re["binary_and_g1_auc_mde_curves"]),
        "report_md_byte_exact": True,
    }


def _rehash_json(path: Path, hash_key: str, mutator: Callable[[Dict[str, Any]], None]) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    mutator(doc)
    body = {k: v for k, v in doc.items() if k != hash_key}
    doc[hash_key] = canonical_hash(body)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def run_tamper_suite(bundle_dir: Path, tmp_dir: Path) -> Dict[str, Any]:
    bdir = Path(bundle_dir).resolve()
    troot = Path(tmp_dir).resolve()
    if troot.exists():
        shutil.rmtree(troot)
    troot.mkdir(parents=True, exist_ok=True)

    def copy_min_bundle(case_id: str) -> Path:
        dst = troot / case_id
        dst.mkdir(parents=True, exist_ok=True)
        for fn in ("PROTOCOL.json", "INPUT_MANIFEST.json", "EXPOSURE.json", "FOLD_PROOF.json"):
            shutil.copy2(bdir / fn, dst / fn)
        shutil.copytree(bdir / "src", dst / "src")
        shutil.copytree(bdir / "tests", dst / "tests")
        shutil.copytree(bdir / "evidence", dst / "evidence")
        return dst

    cases: List[tuple[str, str, Callable[[Path], None]]] = [
        (
            "TAMP_01_CONSERVATION_OFF_BY_ONE",
            "CONSERVATION_IDENTITY_BROKEN",
            lambda d: _rehash_json(
                d / "evidence/coverage_by_fold.json",
                "coverage_hash",
                lambda x: x["d10_by_year"]["2021"].__setitem__("eligible_bars", x["d10_by_year"]["2021"]["eligible_bars"] - 1),
            ),
        ),
        (
            "TAMP_02_POST_2023_CUTOFF_LEAK",
            "POST_2023_CUTOFF_BREACH",
            lambda d: _rehash_json(
                d / "evidence/clock_edges_audit.json",
                "audit_hash",
                lambda x: x.__setitem__("max_close_ts", D_CUTOFF_SHANGHAI_SEC),
            ),
        ),
        (
            "TAMP_03_NON_D10_SYMBOL_RB_LEAK",
            "SYMBOL_NOT_IN_D_WHITELIST_10",
            lambda d: (d / "EXPOSURE.json").write_text(
                json.dumps({**json.loads((d / "EXPOSURE.json").read_text(encoding="utf-8")), "symbols_accessed": ["SHFE.rb"]}),
                encoding="utf-8",
            ),
        ),
        (
            "TAMP_04_T5_TRANSFER_SYMBOL_IM_LEAK",
            "FORBIDDEN_TRANSFER_T5_SYMBOL",
            lambda d: (d / "EXPOSURE.json").write_text(
                json.dumps({**json.loads((d / "EXPOSURE.json").read_text(encoding="utf-8")), "symbols_accessed": ["CFFEX.IM"]}),
                encoding="utf-8",
            ),
        ),
        (
            "TAMP_05_Y_OUTCOME_COLUMN_IN_CLOCK_EDGES",
            "FORBIDDEN_Y_OR_OUTCOME_FIELD",
            lambda d: _rehash_json(
                d / "evidence/clock_edges_audit.json",
                "audit_hash",
                lambda x: x["columns"].append("y_primary"),
            ),
        ),
        (
            "TAMP_06_UNWHITELISTED_COLUMN_IN_CLOCK_EDGES",
            "UNWHITELISTED_CLOCK_EDGES_COLUMN",
            lambda d: _rehash_json(
                d / "evidence/clock_edges_audit.json",
                "audit_hash",
                lambda x: x["columns"].append("raw_close_price_secret"),
            ),
        ),
        (
            "TAMP_07_ERASE_DCE_P_INC_E01_S2_01_FOOTNOTE",
            "MISSING_DCE_P_INC_E01_S2_01_FOOTNOTE",
            lambda d: _rehash_json(
                d / "evidence/clock_edges_audit.json",
                "audit_hash",
                lambda x: x["historical_incident_inherited_dce_p"].__setitem__("incident_id", "ERASED"),
            ),
        ),
        (
            "TAMP_08_CROSS_CONTRACT_SPLICE_IN_ROLL",
            "ROLL_WINDOW_SPLICE_OR_Y_BREACH",
            lambda d: _rehash_json(
                d / "evidence/roll_window_audit.json",
                "audit_hash",
                lambda x: x.__setitem__("cross_contract_tr_spliced_count", 1),
            ),
        ),
        (
            "TAMP_09_UNCLOSED_240M_PARENT_LOOKAHEAD",
            "UNCLOSED_PARENT_LOOKAHEAD",
            lambda d: _rehash_json(
                d / "evidence/nine_new_symbols_edge_reconciliations.json",
                "reconciliation_hash",
                lambda x: x["by_new_symbol"]["INE.sc"]["edge_02_late_or_unclosed_240m_parent_interception"][
                    "real_sanitized_sample"
                ].__setitem__(
                    "parent_240m_close_ts",
                    x["by_new_symbol"]["INE.sc"]["edge_02_late_or_unclosed_240m_parent_interception"][
                        "real_sanitized_sample"
                    ]["close_ts"]
                    + 3600,
                ),
            ),
        ),
        (
            "TAMP_10_FAKE_ZERO_ON_MISSING_ATR240",
            "FAKE_ZERO_ON_MISSING_ATR240",
            lambda d: _rehash_json(
                d / "evidence/nine_new_symbols_edge_reconciliations.json",
                "reconciliation_hash",
                lambda x: x["by_new_symbol"]["DCE.lh"]["edge_03_missing_atr240_ma300_ma600_subdomain_fallback"][
                    "real_segment_atr240_missing_v0_fallback_sample"
                ].__setitem__("log_atr60_over_atr240", 0.0),
            ),
        ),
        (
            "TAMP_11_DROP_MISSING_SUBDOMAIN_FROM_U_POOL",
            "SUBDOMAIN_MISSING_DROPPED_FROM_U_POOL",
            lambda d: _rehash_json(
                d / "evidence/nine_new_symbols_edge_reconciliations.json",
                "reconciliation_hash",
                lambda x: x["by_new_symbol"]["SHFE.ni"]["edge_03_missing_atr240_ma300_ma600_subdomain_fallback"][
                    "real_active_u_pool_sample"
                ].__setitem__("eligible_u60", False),
            ),
        ),
        (
            "TAMP_12_ERASE_E01_18_HOLD_SLOTS",
            "E01_18_HOLD_SLOTS_VIOLATION",
            lambda d: _rehash_json(
                d / "evidence/coverage_by_fold.json",
                "coverage_hash",
                lambda x: x["preserved_e01_e02_18_hold_slots"]["hold_slots"].pop(),
            ),
        ),
        (
            "TAMP_13_BREAK_01B_CZCE_OI_SLICE_PARITY",
            "CZCE_OI_01B_PARITY_BROKEN",
            lambda d: _rehash_json(
                d / "evidence/coverage_by_fold.json",
                "coverage_hash",
                lambda x: x["czce_oi_01b_slice_exact_parity"].__setitem__("overall_2016_2023_exact_equal", False),
            ),
        ),
        (
            "TAMP_14_MDE_CLAIMS_REAL_Y",
            "MDE_CLAIMED_REAL_Y_OR_FORMAL_POWER",
            lambda d: _rehash_json(
                d / "evidence/detectable_effect.json",
                "mde_hash",
                lambda x: x.__setitem__("real_y_used", True),
            ),
        ),
        (
            "TAMP_15_SUPPRESS_SYNC30D_SINGLE_YEAR_BLIND_STOP",
            "SEC3_4_BLIND_STOP_GATE_VIOLATION",
            lambda d: _rehash_json(
                d / "evidence/detectable_effect.json",
                "mde_hash",
                lambda x: x["d12_sec3_4_capacity_gates_and_blind_stops"][
                    "subbranch_blind_stops_and_scientific_holds"
                ][0].__setitem__("action", "PASS_UNCONDITIONAL"),
            ),
        ),
        (
            "TAMP_16_REPORT_MD_NUMBER_DRIFT",
            "REPORT_MD_DRIFT_FROM_JSON",
            lambda d: (d / "evidence/REPORT.md").write_text(
                (d / "evidence/REPORT.md").read_text(encoding="utf-8") + "\n<!-- tampered -->\n",
                encoding="utf-8",
            ),
        ),
    ]

    results: List[Dict[str, Any]] = []
    for cid, exp_code, mut_fn in cases:
        cdir = copy_min_bundle(cid)
        mut_fn(cdir)
        actual_code = "NONE"
        try:
            verify_bundle(cdir)
        except EV01Reject as e:
            actual_code = e.code
        results.append(
            {
                "tamper_id": cid,
                "expected_reject": exp_code,
                "actual_reject": actual_code,
                "passed": actual_code == exp_code,
            }
        )

    shutil.rmtree(troot)
    all_ok = all(r["passed"] for r in results)
    return {
        "schema_version": "EV01_01C_TAMPER_SUITE_V1",
        "n_cases": len(results),
        "n_passed": sum(1 for r in results if r["passed"]),
        "all_passed": all_ok,
        "cases": results,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Offline pure-stdlib verifier and tamper suite for EV01 01c.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bundle-dir", default=".")

    p_tmp = sub.add_parser("tamper-test")
    p_tmp.add_argument("--bundle-dir", default=".")
    p_tmp.add_argument("--tmp-dir", default="tmp/tamper_check")
    p_tmp.add_argument("--write-evidence", action="store_true")

    args = ap.parse_args(argv)
    bdir = Path(args.bundle_dir).resolve()
    if args.cmd == "verify":
        res = verify_bundle(bdir)
        print(json.dumps(res, indent=2))
        return 0
    if args.cmd == "tamper-test":
        res = run_tamper_suite(bdir, Path(args.tmp_dir))
        if args.write_evidence:
            (bdir / "evidence" / "tamper_test_results.json").write_text(
                json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        print(json.dumps(res, indent=2))
        return 0 if res["all_passed"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
