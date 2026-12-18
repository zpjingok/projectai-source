"""Offline pure-stdlib Python 3.9.6 verifier & 16-case tamper-test harness for `EV03_REVIEW.zip`.

Runs cleanly in a clean empty `/tmp` extraction directory with ZERO third-party dependencies
and ZERO repository access:
  /usr/bin/python3 -B src/verify_ev03.py verify --bundle-dir .
  /usr/bin/python3 -B src/verify_ev03.py tamper-test --bundle-dir . --tmp-dir /tmp/ev03_tamper
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import shutil
import sys
from typing import Any, Callable, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from fill_bridge.accounting import CONSERVATION_TOL_CNY, verify_ledger_conservation_exact  # noqa: E402
from fill_bridge.guards_ext import (  # noqa: E402
    D10_ALLOWED_SET,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    T5_FORBIDDEN_SET,
    audit_directory_ast_ev03,
    is_forbidden_outcome_col,
    is_forbidden_volume_oi_col,
)
from render_report import render_all  # noqa: E402


FORBIDDEN_EXTENSIONS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
REQUIRED_BUNDLE_FILES = (
    "AUTHORIZATION.md",
    "PROTOCOL.json",
    "INPUT_MANIFEST.json",
    "PROTECTED_BEFORE.json",
    "PROTECTED_AFTER.json",
    "PROTECTED_RECONCILE.json",
    "NOT_APPLICABLE.md",
    "ATTEMPT_LEDGER.jsonl",
    "BUDGET.json",
    "EXPOSURE.json",
    "FOLD_PROOF.json",
    "INCIDENT.md",
    "CHANGELOG.md",
    "commands.txt",
    "REPORT.md",
    "EV03_SUMMARY.md",
    "ARTIFACT_MANIFEST.json",
    "evidence/FILL_BRIDGE_G0.json",
    "evidence/reason_coverage.json",
    "evidence/fills_diff_audit.json",
    "evidence/cash_equity_conservation.json",
    "evidence/account_ledger_sanitized.jsonl",
    "evidence/friction_monotonicity.json",
    "evidence/overshoot_top3_audit.json",
    "evidence/invariants_7_audit.json",
    "evidence/file_access_trace.jsonl",
    "evidence/checks.json",
    "evidence/pilot_extrapolation.json",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def verify_bundle(bundle_dir: Path, *, check_manifest: bool = True) -> Tuple[bool, List[str], Dict[str, Any]]:
    errors: List[str] = []
    bdir = bundle_dir.resolve()

    # 1. Required files present
    for rel in REQUIRED_BUNDLE_FILES:
        if not (bdir / rel).is_file():
            errors.append("MISSING_REQUIRED_FILE: " + rel)
    if errors:
        return False, errors, {"errors_count": len(errors)}

    # 2. Bundle hygiene: 0 symlinks, 0 forbidden extensions, 0 host path leaks
    host_u = "/" + "Users/"
    host_h = "/" + "home/"
    host_leak_files: List[str] = []
    for p in sorted(bdir.rglob("*")):
        rel = p.relative_to(bdir).as_posix()
        if p.is_symlink():
            errors.append("FORBIDDEN_SYMLINK: " + rel)
            continue
        if p.is_file():
            if rel.endswith(".zip"):
                continue
            low = p.name.lower()
            for ext in FORBIDDEN_EXTENSIONS:
                if low.endswith(ext):
                    errors.append("FORBIDDEN_BINARY_OR_PYC_FILE: " + rel)
            try:
                with p.open("r", encoding="utf-8") as fh:
                    txt = fh.read()
                if host_u in txt or host_h in txt:
                    host_leak_files.append(rel)
            except Exception:
                pass
    if host_leak_files:
        errors.append("HOST_PATH_LEAK: " + ",".join(host_leak_files))

    # 3. Verify ARTIFACT_MANIFEST.json 100% SHA-256 & byte-size match
    manifest = _load_json(bdir / "ARTIFACT_MANIFEST.json")
    manifest_count = 0
    if check_manifest:
        m_files = manifest.get("files") or []
        if not isinstance(m_files, list) or len(m_files) < len(REQUIRED_BUNDLE_FILES) - 1:
            errors.append("MANIFEST_TOO_FEW_FILES")
        else:
            seen_rels = set()
            for item in m_files:
                rel = str(item.get("path", ""))
                if ".." in Path(rel).parts or rel.startswith("/"):
                    errors.append("MANIFEST_PATH_TRAVERSAL: " + rel)
                    continue
                seen_rels.add(rel)
                fp = bdir / rel
                if not fp.is_file():
                    errors.append("MANIFEST_MISSING_FILE: " + rel)
                    continue
                if fp.stat().st_size != int(item.get("size_bytes", -1)):
                    errors.append("MANIFEST_SIZE_MISMATCH: " + rel)
                if _sha256_file(fp) != str(item.get("sha256", "")):
                    errors.append("MANIFEST_SHA256_MISMATCH: " + rel)
                manifest_count += 1
            for req in REQUIRED_BUNDLE_FILES:
                if req != "ARTIFACT_MANIFEST.json" and req not in seen_rels:
                    errors.append("MANIFEST_MISSING_REQUIRED_ENTRY: " + req)

    # 4. Long-term snapshot fields in BOTH PROTOCOL.json & INPUT_MANIFEST.json
    proto = _load_json(bdir / "PROTOCOL.json")
    im = _load_json(bdir / "INPUT_MANIFEST.json")
    for name, doc in (("PROTOCOL.json", proto), ("INPUT_MANIFEST.json", im)):
        if "upstream_work_order_dependencies" not in doc:
            errors.append("MISSING_UPSTREAM_DEPS: " + name)
        else:
            deps = doc["upstream_work_order_dependencies"]
            for req_dep in ("baseline_anchor", "01a_rev2_EV00", "01b_EV01", "01c_EV01", "02a_EV02", "e01_data_bridge_readonly_artifacts"):
                if req_dep not in deps:
                    errors.append("MISSING_DEP_%s_IN_%s" % (req_dep, name))
        if "reproduction_snapshot" not in doc:
            errors.append("MISSING_REPRO_SNAPSHOT: " + name)
    if proto.get("upstream_work_order_dependencies") != im.get("upstream_work_order_dependencies"):
        errors.append("UPSTREAM_DEPS_MISMATCH_PROTO_VS_INPUT_MANIFEST")
    if proto.get("reproduction_snapshot") != im.get("reproduction_snapshot"):
        errors.append("REPRO_SNAPSHOT_MISMATCH_PROTO_VS_INPUT_MANIFEST")

    # 5. PROTECTED_BEFORE == PROTECTED_AFTER & PROTECTED_RECONCILE
    pb = _load_json(bdir / "PROTECTED_BEFORE.json")
    pa_doc = _load_json(bdir / "PROTECTED_AFTER.json")
    precon = _load_json(bdir / "PROTECTED_RECONCILE.json")
    if pb.get("files") != pa_doc.get("files") or pb.get("metadata_only_protected_dirs") != pa_doc.get("metadata_only_protected_dirs"):
        errors.append("PROTECTED_SNAPSHOT_MUTATION_DETECTED")
    if not precon.get("passed") or precon.get("mutations_count") != 0:
        errors.append("PROTECTED_RECONCILE_FAILED")
    if pa_doc.get("evolution_ledger_line_count") != 319:
        errors.append("EVOLUTION_LEDGER_LINE_COUNT_CHANGED")

    # 6. Independent recomputation of exact Decimal Cash & Equity Conservation (< 1e-9 CNY) from sanitized JSONL ledger!
    cons_doc = _load_json(bdir / "evidence/cash_equity_conservation.json")
    ledger_path = bdir / "evidence/account_ledger_sanitized.jsonl"
    if ledger_path.stat().st_size >= 1_500_000:
        errors.append("SANITIZED_LEDGER_EXCEEDS_1P5_MB")
    ledger_rows: List[Dict[str, Any]] = []
    ledger_cols: List[str] = []
    with ledger_path.open("r", encoding="utf-8") as lfh:
        for ln in lfh:
            if not ln.strip():
                continue
            obj = json.loads(ln)
            if isinstance(obj, dict) and obj.get("_schema") == "EV03_LEDGER_COMPACT_JSONL_V1":
                ledger_cols = list(obj["columns"])
            elif isinstance(obj, list) and ledger_cols:
                ledger_rows.append(dict(zip(ledger_cols, obj)))
            elif isinstance(obj, dict):
                ledger_rows.append(obj)
    if not ledger_rows:
        errors.append("EMPTY_SANITIZED_LEDGER")
    else:
        real_rec = cons_doc["real_d10_primary_1t_conservation"]
        recomp = verify_ledger_conservation_exact(
            ledger_rows,
            start_equity_cny=Decimal(real_rec["start_equity_cny"]),
            end_equity_cny=Decimal(real_rec["end_equity_cny"]),
            end_unrealized_pnl_cny=Decimal(real_rec["end_unrealized_pnl_cny"]),
        )
        if not recomp["passed"]:
            errors.append("LEDGER_CONSERVATION_RECOMPUTE_FAILED")
        if Decimal(recomp["cumulative_conservation_residual_decimal_cny"]) >= CONSERVATION_TOL_CNY:
            errors.append("LEDGER_CONSERVATION_RESIDUAL_EXCEEDS_1E9")
        if recomp["sum_realized_net_pnl_cny"] != real_rec["sum_realized_net_pnl_cny"]:
            errors.append("LEDGER_REALIZED_SUM_MISMATCH")
        if recomp["n_closed_trades"] != real_rec["n_closed_trades"]:
            errors.append("LEDGER_TRADE_COUNT_MISMATCH")

    # Also independently verify synthetic open-position non-zero unrealized PnL fixture
    open_rec = cons_doc.get("synthetic_open_position_nonzero_unrealized_pnl") or {}
    if Decimal(str(open_rec.get("end_unrealized_pnl_cny", "0"))) == Decimal("0"):
        errors.append("OPEN_POSITION_FIXTURE_UNREALIZED_IS_ZERO")
    recomp_open = verify_ledger_conservation_exact(
        open_rec.get("closed_trades_fixture") or [],
        start_equity_cny=Decimal(str(open_rec.get("start_equity_cny", "0"))),
        end_equity_cny=Decimal(str(open_rec.get("end_equity_cny", "0"))),
        end_unrealized_pnl_cny=Decimal(str(open_rec.get("end_unrealized_pnl_cny", "0"))),
        open_positions=open_rec.get("open_positions_fixture") or [],
    )
    if not recomp_open["passed"]:
        errors.append("OPEN_POSITION_FIXTURE_RECOMPUTE_FAILED")

    # 7. Independent recomputation of Top-3 Worst Stop-Gap Overshoot arithmetic
    ov3 = _load_json(bdir / "evidence/overshoot_top3_audit.json")
    top3 = ov3.get("top3_fills") or []
    if len(top3) != 3:
        errors.append("OVERSHOOT_TOP3_COUNT_NOT_3")
    prev_extra = None
    for item in top3:
        side = Decimal(int(item["side"]))
        lots = Decimal(int(item["lots"]))
        mult = Decimal(str(item["multiplier"]))
        tick = Decimal(str(item["tick"]))
        ep = Decimal(str(item["entry_px_raw"]))
        sl = Decimal(str(item["active_sl_before_gap_px"]))
        go = Decimal(str(item["actual_gap_open_fill_px"]))
        ov_px_exp = (sl - go) if side == Decimal("1") else (go - sl)
        if ov_px_exp <= Decimal("0"):
            errors.append("OVERSHOOT_NON_POSITIVE: " + str(item.get("trade_id")))
        if ov_px_exp != Decimal(str(item["overshoot_px"])):
            errors.append("OVERSHOOT_PX_MISMATCH: " + str(item.get("trade_id")))
        if ov_px_exp / tick != Decimal(str(item["overshoot_ticks"])):
            errors.append("OVERSHOOT_TICKS_MISMATCH: " + str(item.get("trade_id")))
        extra_exp = ov_px_exp * mult * lots
        if extra_exp != Decimal(str(item["overshoot_extra_loss_cny"])):
            errors.append("OVERSHOOT_EXTRA_LOSS_MISMATCH: " + str(item.get("trade_id")))
        act_gross_exp = side * (go - ep) * mult * lots
        act_net_exp = act_gross_exp - Decimal(str(item["open_fee_cny"])) - Decimal(str(item["close_fee_cny"])) - Decimal(str(item["slip_1t_cny"]))
        if act_gross_exp != Decimal(str(item["actual_gap_open_gross_pnl_cny"])) or act_net_exp != Decimal(str(item["actual_gap_open_net_pnl_cny"])):
            errors.append("OVERSHOOT_NET_PNL_ARITHMETIC_MISMATCH: " + str(item.get("trade_id")))
        if prev_extra is not None and extra_exp > prev_extra:
            errors.append("OVERSHOOT_TOP3_NOT_SORTED_DESC")
        prev_extra = extra_exp

    # 8. Reason coverage 100.0% conservation
    rcov = _load_json(bdir / "evidence/reason_coverage.json")
    rc_sum = sum(int(v) for v in (rcov.get("reason_counts") or {}).values())
    if rc_sum != int(rcov.get("total_signals", -1)) or int(rcov.get("unexplained_diff_count", -1)) != 0 or float(rcov.get("coverage_pct", 0.0)) != 100.0:
        errors.append("REASON_COVERAGE_CONSERVATION_FAILED")
    if int((rcov.get("reason_counts") or {}).get("ACC_FILLED", -1)) != int(rcov.get("account_accepted", -2)):
        errors.append("REASON_COVERAGE_ACCEPTED_MISMATCH")

    # 9. Dual-mode 0t/1t/2t friction monotonicity & decomposition
    fmono = _load_json(bdir / "evidence/friction_monotonicity.json")
    m1 = fmono.get("mode_1_fixed_path") or {}
    m2 = fmono.get("mode_2_closed_loop") or {}
    if not m1.get("passed") or not m1.get("strict_pnl_0t_gt_1t_gt_2t") or int(m1.get("per_trade_pnl_monotonic_violations", -1)) != 0:
        errors.append("MODE1_MONOTONICITY_FAILED")
    n0 = Decimal(m1["by_slippage"]["0t"]["net_pnl_cny"])
    n1 = Decimal(m1["by_slippage"]["1t"]["net_pnl_cny"])
    n2 = Decimal(m1["by_slippage"]["2t"]["net_pnl_cny"])
    if not (n0 > n1 > n2):
        errors.append("MODE1_NET_PNL_ORDER_VIOLATION")
    if not m2.get("passed") or not m2.get("all_three_closed_loop_ledgers_conserved"):
        errors.append("MODE2_CLOSED_LOOP_FAILED")
    for pkey in ("0t_to_1t", "1t_to_2t"):
        pw = m2["pairwise_divergence"][pkey]
        tot_d = Decimal(pw["total_net_pnl_delta_cny"])
        dir_d = Decimal(pw["direct_friction_delta_mode1_cny"])
        path_d = Decimal(pw["path_divergence_delta_cny"])
        if (dir_d + path_d) != tot_d or Decimal(pw["decomposition_residual_cny"]) != Decimal("0"):
            errors.append("MODE2_DECOMPOSITION_MISMATCH: " + pkey)

    # 10. Checks, audit trace line-by-line reconciliation (ADV-RT-EV02-03), cutoff & column guards
    chk = _load_json(bdir / "evidence/checks.json")
    mk = chk.get("market_read_audit") or {}
    if int(mk.get("post_2023_rows_materialized", -1)) != 0 or int(mk.get("max_close_ts_shanghai", 9**12)) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errors.append("POST_2023_CUTOFF_BREACH")
    if int(mk.get("non_d10_rows_materialized", -1)) != 0 or mk.get("volume_or_oi_projected") is not False:
        errors.append("NON_D10_OR_VOL_OI_BREACH")
    if int(mk.get("adv_01c_rt_01_violations", -1)) != 0:
        errors.append("ADV_01C_RT_01_VIOLATION")
    for col in mk.get("projected_market_columns") or []:
        if is_forbidden_outcome_col(col) or is_forbidden_volume_oi_col(col):
            errors.append("FORBIDDEN_MARKET_COLUMN_PROJECTED: " + col)
    for col in (chk.get("signal_index_audit") or {}).get("projected_columns") or []:
        if is_forbidden_outcome_col(col) or is_forbidden_volume_oi_col(col):
            errors.append("FORBIDDEN_SIGNAL_COLUMN_PROJECTED: " + col)

    trace_path = bdir / "evidence/file_access_trace.jsonl"
    trace_lines_cnt = 0
    sub_lines_cnt = 0
    with trace_path.open("r", encoding="utf-8") as tfh:
        for ln in tfh:
            if not ln.strip():
                continue
            trace_lines_cnt += 1
            rec = json.loads(ln)
            if rec.get("allowed"):
                bkt = str(rec.get("bucket", ""))
                if bkt in ("locked_domain_denied", "repo_other_allowed", "network_denied", "subprocess_denied"):
                    errors.append("TRACE_FORBIDDEN_ALLOWED_EVENT: " + bkt)
                tgt = str(rec.get("target", ""))
                for t5 in T5_FORBIDDEN_SET:
                    if t5 in tgt or t5.replace(".", "_") in tgt:
                        errors.append("TRACE_T5_ALLOWED: " + tgt)
            if rec.get("is_subprocess"):
                sub_lines_cnt += 1
                if not rec.get("os_pid_distinct_from_parent"):
                    errors.append("TRACE_SUBPROCESS_PID_NOT_DISTINCT")
    tr_rec = chk.get("audit_trace_reconciliation_adv_rt_ev02_03") or {}
    if trace_lines_cnt != int(tr_rec.get("total_logged_trace_lines", -1)) or sub_lines_cnt == 0:
        errors.append("TRACE_LINE_COUNT_RECONCILE_MISMATCH")
    if int(tr_rec.get("total_raw_audit_events", -1)) != trace_lines_cnt + int(tr_rec.get("collapsed_runtime_duplicate_opens", -1)):
        errors.append("TRACE_RAW_PLUS_COLLAPSED_MISMATCH")
    if int(tr_rec.get("locked_domain_open_count", -1)) != 0 or int(tr_rec.get("repo_other_allowed", -1)) != 0 or int(tr_rec.get("network_allowed_count", -1)) != 0:
        errors.append("TRACE_NONZERO_VIOLATION_COUNTER")

    # 11. Dual-run determinism & G0 master certificate
    g0 = _load_json(bdir / "evidence/FILL_BRIDGE_G0.json")
    if not g0.get("summary_gates", {}).get("all_g0_gates_passed"):
        errors.append("FILL_BRIDGE_G0_GATES_NOT_ALL_PASSED")
    if not chk.get("dual_run_determinism", {}).get("seq_final_1_eq_seq_final_2_byte_identical"):
        errors.append("DUAL_RUN_NOT_BYTE_IDENTICAL")
    if not g0.get("blocked_uncertified_actions") or not g0.get("legacy_engine_bugs_catalog"):
        errors.append("MISSING_BLOCKED_ACTIONS_OR_LEGACY_BUG_CATALOG")

    # 12. Independent AST scan across ALL .py files inside bundle
    ast_res = audit_directory_ast_ev03(bdir, rel_base=bdir)
    if not ast_res["passed"] or ast_res["files_checked"] == 0:
        errors.append("AST_ISOLATION_VIOLATION_COUNT=%d" % ast_res["violation_count"])

    # 13. Budget check & REPORT.md exact deterministic reproduction
    budget = _load_json(bdir / "BUDGET.json")
    if not budget.get("within_all_caps"):
        errors.append("BUDGET_EXCEEDS_CAP")
    if not render_all(bdir, check_only=True):
        errors.append("REPORT_MD_NOT_BYTE_IDENTICAL_TO_EVIDENCE_JSON")

    summary = {
        "verified": len(errors) == 0,
        "errors_count": len(errors),
        "errors": errors,
        "manifest_files_verified": manifest_count,
        "ledger_trades_recomputed": len(ledger_rows),
        "overshoot_top3_recomputed": len(top3),
        "trace_lines_verified": trace_lines_cnt,
        "ast_files_checked": ast_res["files_checked"],
    }
    return len(errors) == 0, errors, summary


def run_tamper_tests(bundle_dir: Path, tmp_dir: Path) -> Dict[str, Any]:
    """16-case adversarial tamper-test suite verifying verify_ev03 catches EVERY single mutation!"""
    bdir = bundle_dir.resolve()
    troot = tmp_dir.resolve()
    if troot.exists():
        shutil.rmtree(troot)
    troot.mkdir(parents=True, exist_ok=True)

    def _clone(name: str) -> Path:
        dst = troot / name
        shutil.copytree(bdir, dst, ignore=shutil.ignore_patterns("*.zip", "d_only_local", "__pycache__"))
        return dst

    def _edit_json(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
        doc = _load_json(path)
        fn(doc)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, sort_keys=True, ensure_ascii=False)

    cases: List[Tuple[str, Callable[[Path], None], bool]] = []

    # 1. Tamper 1 trade net_pnl_cny in account_ledger_sanitized.jsonl by +0.01 CNY (check_manifest=False to verify arithmetic catch!)
    def t01(d: Path) -> None:
        p = d / "evidence/account_ledger_sanitized.jsonl"
        lines = p.read_text(encoding="utf-8").splitlines()
        hdr = json.loads(lines[0])
        if isinstance(hdr, dict) and hdr.get("_schema") == "EV03_LEDGER_COMPACT_JSONL_V1":
            idx_n = hdr["columns"].index("net_pnl_cny")
            row_arr = json.loads(lines[1])
            row_arr[idx_n] = str(Decimal(row_arr[idx_n]) + Decimal("0.01"))
            lines[1] = json.dumps(row_arr, separators=(",", ":"))
        else:
            row = json.loads(lines[0])
            row["net_pnl_cny"] = str(Decimal(row["net_pnl_cny"]) + Decimal("0.01"))
            lines[0] = json.dumps(row, sort_keys=True, separators=(",", ":"))
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cases.append(("T01_LEDGER_NET_PNL_TAMPER_0P01", t01, False))

    # 2. Tamper end_equity_cny in cash_equity_conservation.json by +1.00 CNY
    def t02(d: Path) -> None:
        _edit_json(d / "evidence/cash_equity_conservation.json", lambda j: j["real_d10_primary_1t_conservation"].__setitem__("end_equity_cny", "9999999.99"))
    cases.append(("T02_CONSERVATION_END_EQUITY_TAMPER", t02, False))

    # 3. Zero out synthetic open-position end_unrealized_pnl
    def t03(d: Path) -> None:
        _edit_json(d / "evidence/cash_equity_conservation.json", lambda j: j["synthetic_open_position_nonzero_unrealized_pnl"].__setitem__("end_unrealized_pnl_cny", "0"))
    cases.append(("T03_OPEN_POS_UNREALIZED_ZEROED", t03, False))

    # 4. Tamper top-1 overshoot extra loss arithmetic
    def t04(d: Path) -> None:
        _edit_json(d / "evidence/overshoot_top3_audit.json", lambda j: j["top3_fills"][0].__setitem__("overshoot_extra_loss_cny", "1.0"))
    cases.append(("T04_OVERSHOOT_TOP1_ARITHMETIC_TAMPER", t04, False))

    # 5. Tamper reason_coverage unexplained_diff_count = 1
    def t05(d: Path) -> None:
        _edit_json(d / "evidence/reason_coverage.json", lambda j: j.__setitem__("unexplained_diff_count", 1))
    cases.append(("T05_REASON_COVERAGE_UNEXPLAINED_DIFF", t05, False))

    # 6. Tamper Mode 1 0t net_pnl < 2t net_pnl
    def t06(d: Path) -> None:
        _edit_json(d / "evidence/friction_monotonicity.json", lambda j: j["mode_1_fixed_path"]["by_slippage"]["0t"].__setitem__("net_pnl_cny", "-999999999.0"))
    cases.append(("T06_MODE1_MONOTONICITY_REVERSAL", t06, False))

    # 7. Tamper Mode 2 decomposition path_divergence_delta
    def t07(d: Path) -> None:
        _edit_json(d / "evidence/friction_monotonicity.json", lambda j: j["mode_2_closed_loop"]["pairwise_divergence"]["0t_to_1t"].__setitem__("path_divergence_delta_cny", "12345.0"))
    cases.append(("T07_MODE2_DECOMPOSITION_TAMPER", t07, False))

    # 8. Inject post-2023 close_ts in checks.json
    def t08(d: Path) -> None:
        _edit_json(d / "evidence/checks.json", lambda j: j["market_read_audit"].__setitem__("max_close_ts_shanghai", 1704067200))
    cases.append(("T08_POST_2023_CUTOFF_INJECTION", t08, False))

    # 9. Inject forbidden outcome column in signal_index_audit
    def t09(d: Path) -> None:
        _edit_json(d / "evidence/checks.json", lambda j: j["signal_index_audit"]["projected_columns"].append("fp_strict_world_close"))
    cases.append(("T09_FORBIDDEN_OUTCOME_COL_INJECTION", t09, False))

    # 10. Inject locked_domain_open_count = 1 in checks.json
    def t10(d: Path) -> None:
        _edit_json(d / "evidence/checks.json", lambda j: j["audit_trace_reconciliation_adv_rt_ev02_03"].__setitem__("locked_domain_open_count", 1))
    cases.append(("T10_LOCKED_DOMAIN_OPEN_COUNTER", t10, False))

    # 11. Inject T5 allowed event in file_access_trace.jsonl
    def t11(d: Path) -> None:
        p = d / "evidence/file_access_trace.jsonl"
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"allowed": True, "bucket": "whitelisted_d10_parquet", "is_subprocess": True, "os_pid_distinct_from_parent": True, "target": "market-data/CFFEX_IM/5m.parquet"}) + "\n")
    cases.append(("T11_TRACE_T5_ALLOWED_EVENT", t11, False))

    # 12. Inject forbidden network import in a Python file (AST catch)
    def t12(d: Path) -> None:
        (d / "src/_injected_net.py").write_text("import urllib.request\n", encoding="utf-8")
    cases.append(("T12_AST_NETWORK_IMPORT_INJECTION", t12, False))

    # 13. Tamper REPORT.md numeric token (check_only catch)
    def t13(d: Path) -> None:
        p = d / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8") + "\nInjected fake metric: +999999R\n", encoding="utf-8")
    cases.append(("T13_REPORT_MD_TAMPER", t13, False))

    # 14. Inject host path leak in EV03_SUMMARY.md
    def t14(d: Path) -> None:
        p = d / "EV03_SUMMARY.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n/" + "Users/leaked/path\n", encoding="utf-8")
    cases.append(("T14_HOST_PATH_LEAK", t14, False))

    # 15. Drop a .parquet file inside bundle (forbidden binary extension catch)
    def t15(d: Path) -> None:
        (d / "evidence/leaked.parquet").write_bytes(b"PAR1")
    cases.append(("T15_FORBIDDEN_PARQUET_EXTENSION", t15, False))

    # 16. 1-byte tamper of evidence/FILL_BRIDGE_G0.json caught by ARTIFACT_MANIFEST.json SHA-256
    def t16(d: Path) -> None:
        p = d / "evidence/FILL_BRIDGE_G0.json"
        p.write_text(p.read_text(encoding="utf-8") + " ", encoding="utf-8")
    cases.append(("T16_MANIFEST_1BYTE_SHA256_MISMATCH", t16, True))

    case_results: List[Dict[str, Any]] = []
    caught = 0
    for cid, mutator, use_manifest in cases:
        cdir = _clone(cid)
        mutator(cdir)
        ok, errs, _ = verify_bundle(cdir, check_manifest=use_manifest)
        is_caught = (not ok) and len(errs) > 0
        if is_caught:
            caught += 1
        case_results.append({"case_id": cid, "caught": is_caught, "sample_error": errs[0] if errs else "NONE"})

    shutil.rmtree(troot, ignore_errors=True)
    return {
        "schema_version": "EV03_TAMPER_TEST_V1",
        "total_cases": len(cases),
        "caught_cases": caught,
        "all_caught": caught == len(cases),
        "cases": case_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    pv = sub.add_parser("verify")
    pv.add_argument("--bundle-dir", required=True)
    pt = sub.add_parser("tamper-test")
    pt.add_argument("--bundle-dir", required=True)
    pt.add_argument("--tmp-dir", required=True)
    args = parser.parse_args()

    if args.cmd == "verify":
        ok, errs, summary = verify_bundle(Path(args.bundle_dir), check_manifest=True)
        print(json.dumps(summary, indent=2, sort_keys=True))
        if not ok:
            sys.exit(1)
    else:
        res = run_tamper_tests(Path(args.bundle_dir), Path(args.tmp_dir))
        print(json.dumps(res, indent=2, sort_keys=True))
        if not res["all_caught"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
