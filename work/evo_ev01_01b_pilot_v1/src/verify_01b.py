"""Pure Python >= 3.9 stdlib offline bundle verifier and 12-case tamper test suite
for LC5-EVO-D1.2 / 01b / EV01.

Requires ZERO third-party packages and ZERO local commercial market-data files,
so cloud Gemini can run `verify` and `tamper-test` directly inside an unzipped empty directory.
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
    AUTHORIZED_01B_SYMBOL,
    D_CUTOFF_SHANGHAI_SEC,
    EV01Reject,
    SEGMENT_FIRST_REJECT_ORDER,
    audit_no_fake_zero_on_missing,
    audit_python_sources_ast,
    build_synthetic_three_edge_twins,
    canonical_hash,
    compute_parametric_mde_grid,
    guard_01b_symbol,
    guard_cutoff_shanghai,
    guard_zero_y_columns,
    verify_conservation_bucket,
)
from render_report import render_report_markdown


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

    ces = json.loads((ev / "clock_edges_summary.json").read_text(encoding="utf-8"))
    _verify_hash_field(ces, "summary_hash", "clock_edges_summary.json")

    roll = json.loads((ev / "roll_window_audit.json").read_text(encoding="utf-8"))
    _verify_hash_field(roll, "audit_hash", "roll_window_audit.json")

    edges = json.loads((ev / "three_edge_reconciliations.json").read_text(encoding="utf-8"))
    _verify_hash_field(edges, "reconciliation_hash", "three_edge_reconciliations.json")

    mde = json.loads((ev / "detectable_effect.json").read_text(encoding="utf-8"))
    _verify_hash_field(mde, "mde_hash", "detectable_effect.json")

    cost = json.loads((ev / "cost_envelope.json").read_text(encoding="utf-8"))
    _verify_hash_field(cost, "cost_hash", "cost_envelope.json")

    # 3. Verify single-symbol CZCE.OI, cutoff < 1704067200, and ZERO Y/outcome access
    guard_01b_symbol(cov["symbol"])
    for s in exp.get("symbols_accessed", []):
        guard_01b_symbol(s)
    if exp.get("other_d10_symbols_accessed") or exp.get("t5_symbols_accessed") or exp.get("non_d10_symbols_accessed"):
        raise EV01Reject("UNAUTHORIZED_SYMBOL_EXPOSURE", json.dumps(exp))
    if exp.get("y_labels_or_future_prices_accessed") or exp.get("w2_outcomes_or_scores_accessed"):
        raise EV01Reject("FORBIDDEN_Y_EXPOSURE", json.dumps(exp))
    guard_cutoff_shanghai(int(exp["max_timestamp_shanghai_accessed"]), "exposure_max_ts")
    guard_cutoff_shanghai(int(ces["max_close_ts"]), "clock_edges_max_close_ts")
    guard_zero_y_columns(ces["columns"])

    access_rows = [
        json.loads(ln)
        for ln in (ev / "data_access_log.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    if not access_rows:
        raise EV01Reject("EMPTY_ACCESS_LOG")
    for ar in access_rows:
        guard_01b_symbol(ar["symbol"])
        if int(ar.get("post_2023_rows_materialized", -1)) != 0:
            raise EV01Reject("POST_2023_ROWS_MATERIALIZED", json.dumps(ar))
        if int(ar.get("non_czce_oi_rows_materialized", -1)) != 0:
            raise EV01Reject("NON_CZCE_OI_ROWS_MATERIALIZED", json.dumps(ar))
        if ar.get("outcome_columns_projected"):
            raise EV01Reject("FORBIDDEN_Y_OR_OUTCOME_FIELD", json.dumps(ar))
        guard_zero_y_columns(ar.get("columns_projected", []))

    # 4. Verify mutually exclusive first-reject conservation across overall, 8 years, 5 folds, and 25 segments
    ov = cov["overall_2016_2023"]
    verify_conservation_bucket(ov, "OVERALL")
    for yr, bkt in sorted(cov["by_year"].items()):
        verify_conservation_bucket(bkt, f"YEAR_{yr}")
    for fd, bkt in sorted(cov["by_fold"].items()):
        verify_conservation_bucket(bkt, f"FOLD_{fd}")

    if sum(int(cov["by_year"][y]["segment_source_bars"]) for y in cov["by_year"]) != int(ov["segment_source_bars"]):
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", "year sum segment_source_bars != overall")
    if sum(int(cov["by_year"][y]["eligible_bars"]) for y in cov["by_year"]) != int(ov["eligible_bars"]):
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", "year sum eligible_bars != overall")
    if sum(int(cov["by_fold"][f]["eligible_bars"]) for f in cov["by_fold"]) != int(ov["eligible_bars"]):
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", "fold sum eligible_bars != overall")
    if sum(int(cov["by_year"][y]["non_overlapping_32bar_blocks"]) for y in cov["by_year"]) != int(ov["non_overlapping_32bar_blocks"]):
        raise EV01Reject("BLOCK_PARTITION_NOT_ADDITIVE", "year sum non_overlapping_32bar_blocks != overall")
    if sum(int(cov["by_fold"][f]["non_overlapping_32bar_blocks"]) for f in cov["by_fold"]) != int(ov["non_overlapping_32bar_blocks"]):
        raise EV01Reject("BLOCK_PARTITION_NOT_ADDITIVE", "fold sum non_overlapping_32bar_blocks != overall")
    if int(fp.get("cross_fold_shared_block_ids_after_anchor_assignment", -1)) != 0:
        raise EV01Reject("CROSS_FOLD_BLOCK_OVERLAP", json.dumps(fp))

    seg_list = ces["segments"]
    if len(seg_list) != 25:
        raise EV01Reject("SEGMENT_COUNT_MISMATCH", str(len(seg_list)))
    for sg in seg_list:
        guard_cutoff_shanghai(int(sg["max_close_ts"]), f"seg_{sg['contract_id']}")
        s_tot = int(sg["n_segment_bars_lt2024"])
        s_sum = int(sg["n_eligible_u60_bars"]) + sum(int(sg["segment_first_rejects"][k]) for k in SEGMENT_FIRST_REJECT_ORDER)
        if s_tot != s_sum:
            raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"segment {sg['segment_key']}: {s_tot} != {s_sum}")
    if sum(int(sg["n_segment_bars_lt2024"]) for sg in seg_list) != int(ov["segment_source_bars"]):
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", "segments sum != overall segment_source_bars")

    # 5. Verify E01 18 HOLD slots preservation & zero backfill
    hold_blk = cov["preserved_e01_e02_18_hold_slots"]
    if (
        not hold_blk.get("u_pool_backfill_forbidden_enforced", False)
        or int(hold_blk.get("n_hold_slots", -1)) != 18
        or len(hold_blk.get("hold_slots", [])) != 18
    ):
        raise EV01Reject("E01_18_HOLD_SLOTS_VIOLATION", json.dumps(hold_blk))

    # 6. Verify roll window audit
    if roll.get("future_y_or_d8_prices_read") is not False or int(roll.get("cross_contract_tr_spliced_count", -1)) != 0:
        raise EV01Reject("ROLL_WINDOW_SPLICE_OR_Y_BREACH", json.dumps(roll))
    if int(roll.get("n_roll_transitions", -1)) != 24:
        raise EV01Reject("ROLL_COUNT_MISMATCH", str(roll.get("n_roll_transitions")))

    # 7. Replay synthetic edge twins & verify 3 real sanitized CZCE.OI edge reconciliations
    twins = build_synthetic_three_edge_twins()
    if not all(v["passed"] for v in twins.values()):
        raise EV01Reject("SYNTHETIC_EDGE_REPLAY_FAILED")
    if edges.get("raw_commercial_ohlc_prices_included") is not False or edges.get("future_y_or_outcomes_included") is not False:
        raise EV01Reject("EDGE_RAW_PRICE_OR_Y_LEAK")

    e1_real = edges["edge_01_contract_roll_switch"]["real_czce_oi_sample"]
    if int(e1_real["cross_contract_bars_spliced"]) != 0 or not e1_real["strict_temporal_order_outgoing_close_le_incoming_open"]:
        raise EV01Reject("EDGE_01_ROLL_SPLICE_BREACH")
    if e1_real["outgoing_last_active_bar"]["h32_within_dom_window_ub"] is not False:
        raise EV01Reject("EDGE_01_OUTGOING_DOM_MATURITY_BREACH")

    e2_real = edges["edge_02_late_or_unclosed_240m_parent_interception"]["real_czce_oi_sample"]
    if not (
        e2_real["has_closed_parent_240m"] is True
        and e2_real["unclosed_240m_intercepted"] is True
        and int(e2_real["parent_240m_close_ts"]) <= int(e2_real["close_ts"]) < int(e2_real["intercepted_unclosed_240m_close_ts"])
    ):
        raise EV01Reject("UNCLOSED_PARENT_LOOKAHEAD", json.dumps(e2_real))

    e3_real = edges["edge_03_insufficient_atr240_history_subdomain_fallback"]["real_czce_oi_sample"]
    audit_no_fake_zero_on_missing(
        {
            "eligible_in_u_pool": e3_real["eligible_u60"],
            "mask_atr60": e3_real["has_atr60_strict"],
            "mask_atr14": True,
            "mask_atr240": e3_real["has_atr240_strict"],
            "log_atr14_over_atr60": e3_real["log_atr14_over_atr60"],
            "log_atr60_over_atr240": e3_real["log_atr60_over_atr240"],
        }
    )
    if (
        not e3_real["eligible_u60"]
        or e3_real["has_atr240_strict"] is not False
        or int(edges["edge_03_insufficient_atr240_history_subdomain_fallback"]["hard_screen_deletions_from_u_count"]) != 0
        or int(edges["edge_03_insufficient_atr240_history_subdomain_fallback"]["fake_zero_imputations_count"]) != 0
    ):
        raise EV01Reject("SUBDOMAIN_MISSING_DROPPED_OR_FAKE_ZERO")

    # 8. Independently recompute parametric MDE curves from blind counts & assert exact match
    if mde.get("real_y_used") is not False or mde.get("formal_power_claimed") is not False:
        raise EV01Reject("MDE_CLAIMED_REAL_Y_OR_FORMAL_POWER")
    mde_re = compute_parametric_mde_grid(
        n_eligible_bars_total=int(ov["eligible_bars"]),
        n_blocks_32_total=int(ov["non_overlapping_32bar_blocks"]),
        n_blocks_32_by_fold={k: int(cov["by_fold"][k]["non_overlapping_32bar_blocks"]) for k in cov["by_fold"]},
        n_eligible_bars_by_fold={k: int(cov["by_fold"][k]["eligible_bars"]) for k in cov["by_fold"]},
    )
    if mde_re["continuous_g3_mde_curves"] != mde["continuous_g3_mde_curves"]:
        raise EV01Reject("MDE_CONTINUOUS_CURVE_MISMATCH")
    if mde_re["binary_and_g1_auc_mde_curves"] != mde["binary_and_g1_auc_mde_curves"]:
        raise EV01Reject("MDE_BINARY_CURVE_MISMATCH")

    # 9. Verify static cost envelope monotonicity & zero future prices
    if cost.get("future_prices_used") is not False:
        raise EV01Reject("COST_USED_FUTURE_PRICES")
    bp = cost["static_cost_constants"]["buffered_roundtrip_price"]
    if not (0.0 < float(bp["0t"]) < float(bp["1t"]) < float(bp["2t"])):
        raise EV01Reject("COST_NON_MONOTONIC", json.dumps(bp))
    for q_blk in [cost["overall_2016_2023"]["cost_1t_over_atr60"], cost["overall_2016_2023"]["cost_2t_over_atr60"]]:
        qs = [float(q_blk[k]) for k in ("min", "p05", "p25", "p50", "p75", "p95", "p99", "max")]
        if any(qs[i] > qs[i + 1] + 1e-12 for i in range(len(qs) - 1)):
            raise EV01Reject("COST_QUANTILE_ORDER_BROKEN", json.dumps(q_blk))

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
        "symbol": AUTHORIZED_01B_SYMBOL,
        "ast_files_audited": len(ast_res["audited_files"]),
        "access_log_entries_verified": len(access_rows),
        "segments_verified": len(seg_list),
        "active_bars_verified": int(ov["active_main_source_bars"]),
        "eligible_u60_bars_verified": int(ov["eligible_bars"]),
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
                lambda x: x["by_year"]["2020"].__setitem__("eligible_bars", x["by_year"]["2020"]["eligible_bars"] - 1),
            ),
        ),
        (
            "TAMP_02_POST_2023_CUTOFF_LEAK",
            "POST_2023_CUTOFF_BREACH",
            lambda d: _rehash_json(
                d / "evidence/clock_edges_summary.json",
                "summary_hash",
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
            "TAMP_04_OTHER_D10_SYMBOL_SCOPE_LEAK",
            "OUT_OF_01B_SINGLE_SYMBOL_SCOPE",
            lambda d: (d / "EXPOSURE.json").write_text(
                json.dumps({**json.loads((d / "EXPOSURE.json").read_text(encoding="utf-8")), "symbols_accessed": ["CZCE.SA"]}),
                encoding="utf-8",
            ),
        ),
        (
            "TAMP_05_Y_OUTCOME_COLUMN_IN_CLOCK_EDGES",
            "FORBIDDEN_Y_OR_OUTCOME_FIELD",
            lambda d: _rehash_json(
                d / "evidence/clock_edges_summary.json",
                "summary_hash",
                lambda x: x["columns"].append("y_primary"),
            ),
        ),
        (
            "TAMP_06_CROSS_CONTRACT_SPLICE_IN_ROLL",
            "ROLL_WINDOW_SPLICE_OR_Y_BREACH",
            lambda d: _rehash_json(
                d / "evidence/roll_window_audit.json",
                "audit_hash",
                lambda x: x.__setitem__("cross_contract_tr_spliced_count", 1),
            ),
        ),
        (
            "TAMP_07_UNCLOSED_240M_PARENT_LOOKAHEAD",
            "UNCLOSED_PARENT_LOOKAHEAD",
            lambda d: _rehash_json(
                d / "evidence/three_edge_reconciliations.json",
                "reconciliation_hash",
                lambda x: x["edge_02_late_or_unclosed_240m_parent_interception"]["real_czce_oi_sample"].__setitem__(
                    "parent_240m_close_ts",
                    x["edge_02_late_or_unclosed_240m_parent_interception"]["real_czce_oi_sample"]["close_ts"] + 3600,
                ),
            ),
        ),
        (
            "TAMP_08_FAKE_ZERO_ON_MISSING_ATR240",
            "FAKE_ZERO_ON_MISSING_ATR240",
            lambda d: _rehash_json(
                d / "evidence/three_edge_reconciliations.json",
                "reconciliation_hash",
                lambda x: x["edge_03_insufficient_atr240_history_subdomain_fallback"]["real_czce_oi_sample"].__setitem__(
                    "log_atr60_over_atr240", 0.0
                ),
            ),
        ),
        (
            "TAMP_09_DROP_MISSING_ATR240_FROM_U_POOL",
            "SUBDOMAIN_MISSING_DROPPED_FROM_U_POOL",
            lambda d: _rehash_json(
                d / "evidence/three_edge_reconciliations.json",
                "reconciliation_hash",
                lambda x: x["edge_03_insufficient_atr240_history_subdomain_fallback"]["real_czce_oi_sample"].__setitem__(
                    "eligible_u60", False
                ),
            ),
        ),
        (
            "TAMP_10_ERASE_E01_18_HOLD_SLOTS",
            "E01_18_HOLD_SLOTS_VIOLATION",
            lambda d: _rehash_json(
                d / "evidence/coverage_by_fold.json",
                "coverage_hash",
                lambda x: x["preserved_e01_e02_18_hold_slots"]["hold_slots"].pop(),
            ),
        ),
        (
            "TAMP_11_MDE_CLAIMS_REAL_Y",
            "MDE_CLAIMED_REAL_Y_OR_FORMAL_POWER",
            lambda d: _rehash_json(
                d / "evidence/detectable_effect.json",
                "mde_hash",
                lambda x: x.__setitem__("real_y_used", True),
            ),
        ),
        (
            "TAMP_12_REPORT_MD_NUMBER_DRIFT",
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
        "schema_version": "EV01_01B_TAMPER_SUITE_V1",
        "n_cases": len(results),
        "n_passed": sum(1 for r in results if r["passed"]),
        "all_passed": all_ok,
        "cases": results,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Offline pure-stdlib verifier and tamper suite for EV01 01b.")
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
