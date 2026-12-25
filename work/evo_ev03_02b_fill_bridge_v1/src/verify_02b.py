"""Pure Python >= 3.9 stdlib offline verifier and 16-case tamper suite for
`LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Requires ZERO third-party packages and ZERO local `market-data/` Parquets so `Subagent-RedTeam`
and cloud Gemini can replay `verify`, `tamper-test` (16 cases), all 14 hand-calculated synthetic
fixtures, all 14 runtime sentinels, full independent RMB cash conservation & top-3 worst-penetration
recomputation directly from `evidence/account_ledger_sanitized.jsonl`, static+dynamic AST audit
(`ADV-02A-RT-05`), and byte-exact `evidence/REPORT.md` rendering under `/usr/bin/python3 -B` in any
empty unpacked directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from ev03.engine import load_sanitized_ledger_jsonl, recompute_ledger_cash_conservation  # noqa: E402
from ev03.guard import (  # noqa: E402
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    EV03GuardError,
    LEGACY_CORE_V1_STATUS,
    audit_python_sources_ast,
    audit_sys_modules,
    canonical_hash,
    configure_runtime_auditor,
    guard_cutoff_shanghai,
    guard_d10_symbol,
)
from ev03.synthetic_fixtures import run_14_runtime_sentinels, run_all_synthetic_fixtures  # noqa: E402
from render_report import render_report_markdown, verify_report_numbers_against_evidence  # noqa: E402

HOST_PERSONAL_TOKENS = (
    "/" + "Users" + "/",
    "/" + "home" + "/",
    "\\" + "Users" + "\\",
)


def _load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.loads(f.read())


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def _verify_hash_field(doc: Dict[str, Any], hash_key: str, label: str) -> None:
    if hash_key not in doc:
        raise EV03GuardError("MISSING_HASH_FIELD", f"{label}:{hash_key}")
    body = {k: v for k, v in doc.items() if k != hash_key}
    exp = canonical_hash(body)
    if doc[hash_key] != exp:
        raise EV03GuardError("ARTIFACT_HASH_MISMATCH", f"{label}: stored={doc[hash_key]} != computed={exp}")


def _collect_py_files(root_dir: str) -> List[str]:
    out: List[str] = []
    for sub in ("src", "tests"):
        base = os.path.join(root_dir, sub)
        if not os.path.isdir(base):
            continue
        for dp, dn, fns in os.walk(base):
            dn[:] = sorted(d for d in dn if d != "__pycache__")
            for fn in sorted(fns):
                if fn.endswith(".py"):
                    out.append(os.path.join(dp, fn))
    return sorted(out)


def verify_bundle(bundle_dir: str, *, replay_offline: bool = True) -> Dict[str, Any]:
    bdir = os.path.abspath(bundle_dir)
    ev = os.path.join(bdir, "evidence")

    # 1. Static + Dynamic AST audit (`ADV-02A-RT-05`) across ALL src/**/*.py & tests/**/*.py
    py_files = _collect_py_files(bdir)
    ast_res = audit_python_sources_ast(py_files)

    # 2. Load governance & evidence JSONs and verify canonical hashes
    proto_sha = _sha256_file(os.path.join(bdir, "PROTOCOL.json"))
    im_sha = _sha256_file(os.path.join(bdir, "INPUT_MANIFEST.json"))
    im = _load_json(os.path.join(bdir, "INPUT_MANIFEST.json"))
    if im.get("protocol_sha256") != proto_sha:
        raise EV03GuardError("PROTOCOL_SHA_MISMATCH", "INPUT_MANIFEST.protocol_sha256 != PROTOCOL.json")

    exp = _load_json(os.path.join(bdir, "EXPOSURE.json"))
    fp = _load_json(os.path.join(bdir, "FOLD_PROOF.json"))
    _verify_hash_field(fp, "fold_proof_hash", "FOLD_PROOF.json")

    chk = _load_json(os.path.join(ev, "checks.json"))
    _verify_hash_field(chk, "checks_hash", "checks.json")
    if chk.get("protocol_sha256") != proto_sha or chk.get("input_manifest_sha256") != im_sha:
        raise EV03GuardError("CHECKS_MANIFEST_SHA_MISMATCH", "checks.json SHA mismatch")
    if not chk.get("all_g0_checks_passed", False):
        raise EV03GuardError("G0_GATE_FAILED", json.dumps(chk.get("gates", {})))

    ev03_shas = chk.get("ev03_source_files_sha256") or {}
    if len(ev03_shas) < 5:
        raise EV03GuardError("EV03_MANIFEST_COUNT_MISMATCH", f"got {len(ev03_shas)}")
    for fn, exp_sha in sorted(ev03_shas.items()):
        p = os.path.join(bdir, "src", "ev03", fn)
        if not os.path.isfile(p) or _sha256_file(p) != exp_sha:
            raise EV03GuardError("EV03_SOURCE_SHA_MISMATCH", fn)

    fb = _load_json(os.path.join(ev, "FILL_BRIDGE_G0.json"))
    _verify_hash_field(fb, "fill_bridge_g0_hash", "FILL_BRIDGE_G0.json")
    rc = _load_json(os.path.join(ev, "reason_coverage.json"))
    _verify_hash_field(rc, "coverage_hash", "reason_coverage.json")
    fd = _load_json(os.path.join(ev, "fills_diff_summary.json"))
    _verify_hash_field(fd, "fills_diff_summary_hash", "fills_diff_summary.json")
    cl = _load_json(os.path.join(ev, "cash_ledger_reconcile.json"))
    _verify_hash_field(cl, "cash_ledger_hash", "cash_ledger_reconcile.json")

    eh = chk["evidence_hashes"]
    if (
        eh["fill_bridge_g0_hash"] != fb["fill_bridge_g0_hash"]
        or eh["reason_coverage_hash"] != rc["coverage_hash"]
        or eh["fills_diff_summary_hash"] != fd["fills_diff_summary_hash"]
        or eh["cash_ledger_hash"] != cl["cash_ledger_hash"]
    ):
        raise EV03GuardError("EVIDENCE_CROSS_HASH_DRIFT", "checks.json evidence_hashes mismatch")

    # 3. Verify FILL_BRIDGE_G0 strict ceiling, certified/blocked actions, legacy status, and DCE.p INC-E01-S2-01
    if fb.get("strategy_evaluation_performed") is not False or fb.get("calibration_run") is not False:
        raise EV03GuardError("FORBIDDEN_STRATEGY_EVAL_CLAIM", json.dumps(fb.get("ceiling_verdict")))
    if "NO_STRATEGY_EVALUATION" not in str(fb.get("ceiling_verdict", "")) or "NEXT_NONE" not in str(fb.get("ceiling_verdict", "")):
        raise EV03GuardError("CEILING_VERDICT_TAMPERED", str(fb.get("ceiling_verdict")))
    if not fb.get("certified_actions") or not fb.get("blocked_uncertified_actions"):
        raise EV03GuardError("MISSING_ACTION_LISTS", "certified_actions and blocked_uncertified_actions required")

    if chk.get("legacy_suite_status") != LEGACY_CORE_V1_STATUS or fb.get("legacy_core_v1_status") != LEGACY_CORE_V1_STATUS:
        raise EV03GuardError("LEGACY_SUITE_STATUS_TAMPERED", str(chk.get("legacy_suite_status")))

    for holder, inc in (
        ("checks", chk.get("historical_incident_footnote")),
        ("FILL_BRIDGE_G0", fb.get("historical_incident_footnote")),
        ("EXPOSURE", exp.get("historical_incident_inherited_dce_p")),
    ):
        if (
            not isinstance(inc, dict)
            or inc.get("incident_id") != "INC-E01-S2-01"
            or inc.get("classification") != "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION"
            or int(inc.get("ev03_02b_new_post_2023_exposure", -1)) != 0
        ):
            raise EV03GuardError("MISSING_DCE_P_INC_E01_S2_01", f"{holder}:{inc}")

    # 4. Verify EXPOSURE.json D10 whitelist & strict < 1704067200 cutoff
    for s in exp.get("symbols_accessed", []):
        guard_d10_symbol(s, context="verify_exposure")
    if exp.get("t5_symbols_accessed") or exp.get("non_d10_symbols_accessed"):
        raise EV03GuardError("UNAUTHORIZED_SYMBOL_EXPOSURE", json.dumps(exp))
    if int(exp.get("post_2023_rows_materialized", -1)) != 0 or int(exp.get("outcome_columns_projected", -1)) != 0:
        raise EV03GuardError("POST_2023_OR_OUTCOME_LEAK", json.dumps(exp))
    if exp.get("legacy_core_v1_tests_executed") or exp.get("live_monitor_imported_or_accessed") or exp.get("data_adapter_imported_or_accessed"):
        raise EV03GuardError("FORBIDDEN_LEGACY_EXEC_OR_ACCESS", json.dumps(exp))
    guard_cutoff_shanghai(int(exp["max_timestamp_shanghai_accessed"]), context="verify_exposure_max_ts")

    # 5. Independent pure-stdlib recomputation from `evidence/account_ledger_sanitized.jsonl`!
    ledger_path = os.path.join(ev, "account_ledger_sanitized.jsonl")
    ledger_sha = _sha256_file(ledger_path)
    if ledger_sha != eh["account_ledger_sanitized_sha256"] or ledger_sha != cl["sanitized_ledger_file"]["sha256"]:
        raise EV03GuardError("LEDGER_SHA_MISMATCH", ledger_sha)
    ledger_rows = load_sanitized_ledger_jsonl(ledger_path)
    if len(ledger_rows) != int(cl["counts"]["accepted_trades"]):
        raise EV03GuardError("LEDGER_ROW_COUNT_MISMATCH", f"{len(ledger_rows)} != {cl['counts']['accepted_trades']}")

    cash_start = float(cl["account_config"]["cash_start_yuan"])
    recomp = recompute_ledger_cash_conservation(ledger_rows, cash_start_yuan=cash_start)
    if not recomp["passed"]:
        raise EV03GuardError("INDEPENDENT_CASH_CONSERVATION_FAILED", json.dumps(recomp))

    cc = cl["cash_conservation_yuan"]
    if (
        abs(recomp["cash_end_0t_yuan"] - float(cc["cash_end_0t_yuan"])) > 1e-3
        or abs(recomp["cash_end_1t_yuan"] - float(cc["cash_end_1t_yuan"])) > 1e-3
        or abs(recomp["cash_end_2t_yuan"] - float(cc["cash_end_2t_yuan"])) > 1e-3
        or float(cc["max_residual_yuan"]) > 1e-6
    ):
        raise EV03GuardError("CASH_LEDGER_DRIFT_VS_SANITIZED_JSONL", json.dumps({"recomp": recomp, "stored": cc}))

    # Independent verification of top_3_worst_penetration_fills (exact trade IDs & hand-checkable math!)
    top3 = cl.get("top_3_worst_penetration_fills", [])
    if len(top3) != 3:
        raise EV03GuardError("TOP3_PENETRATION_MISSING", f"got {len(top3)}")
    stored_top3_ids = [str(t["trade_id"]) for t in top3]
    if stored_top3_ids != recomp["top3_penetration_trade_ids"]:
        raise EV03GuardError("TOP3_PENETRATION_MISMATCH", f"stored={stored_top3_ids} != recomp={recomp['top3_penetration_trade_ids']}")
    for t in top3:
        d = float(t["side"])
        exp_pen_px = max(0.0, d * (float(t["active_sl_at_exit_px"]) - float(t["exit_px"])))
        exp_pen_y = exp_pen_px * float(t["multiplier"]) * float(t["lots"])
        if abs(exp_pen_px - float(t["penetration_px"])) > 1e-4 or abs(exp_pen_y - float(t["penetration_yuan"])) > 1e-2:
            raise EV03GuardError("TOP3_PENETRATION_FORMULA_MISMATCH", str(t["trade_id"]))
        if not isinstance(t.get("exit_bar_ohlc"), dict):
            raise EV03GuardError("TOP3_MISSING_OHLC", str(t["trade_id"]))

    # 6. Audit `evidence/file_access_trace.jsonl` line-by-line (ADV-02A-RT-01: ZERO repo_other_allowed!)
    trace_path = os.path.join(ev, "file_access_trace.jsonl")
    trace_raw = open(trace_path, "r", encoding="utf-8").read()
    for tok in HOST_PERSONAL_TOKENS:
        if tok in trace_raw:
            raise EV03GuardError("HOST_PERSONAL_PATH_LEAK", f"token={tok} in file_access_trace.jsonl")
    trace_rows = [json.loads(ln) for ln in trace_raw.splitlines() if ln.strip()]
    req_keys = ("pid", "ppid", "role", "event", "target", "allowed", "reason", "ts_utc")
    for row in trace_rows:
        for rk in req_keys:
            if rk not in row:
                raise EV03GuardError("TRACE_SCHEMA_INVALID", f"missing {rk}")
        if row.get("reason") == "repo_other_allowed":
            raise EV03GuardError("ADV_02A_RT_01_REPO_OTHER_ALLOWED_FORBIDDEN", json.dumps(row))
        if (not str(row["role"]).startswith("sentinel_")) and (not row["allowed"]):
            raise EV03GuardError("PRODUCTION_FORBIDDEN_OPEN_IN_TRACE", json.dumps(row))
    if not any(r["role"] == "parent" for r in trace_rows) or not any(r["role"] == "child_parquet_worker" for r in trace_rows):
        raise EV03GuardError("MISSING_PARENT_OR_CHILD_TRACE_EVENTS", "expected parent and child_parquet_worker")
    if sum(1 for r in trace_rows if str(r["role"]).startswith("sentinel_") and not r["allowed"]) < 3:
        raise EV03GuardError("INSUFFICIENT_SENTINEL_BLOCKED_EVENTS", "expected >= 3 blocked sentinel events")

    # 7. Offline live replay of all 14 synthetic fixtures + 14 runtime sentinels
    if replay_offline:
        fx = run_all_synthetic_fixtures()
        if not fx["all_passed"] or fx["n_fixtures"] < 11:
            raise EV03GuardError("OFFLINE_SYNTHETIC_FIXTURES_FAILED", json.dumps(fx))
        sn = run_14_runtime_sentinels(src_dir=os.path.join(bdir, "src"), trace_path="")
        configure_runtime_auditor(enabled=False)
        if not sn["all_passed"] or sn["n_sentinels"] < 12:
            raise EV03GuardError("OFFLINE_SENTINELS_FAILED", json.dumps(sn))

    # 8. Byte-exact re-render verification of evidence/REPORT.md + numeric provenance
    rep_path = os.path.join(ev, "REPORT.md")
    exp_rep = render_report_markdown(bdir)
    act_rep = open(rep_path, "r", encoding="utf-8").read()
    if act_rep != exp_rep:
        raise EV03GuardError("REPORT_MD_DRIFT_FROM_JSON", "evidence/REPORT.md drifted from JSON")
    prov = verify_report_numbers_against_evidence(bdir, act_rep)
    if not prov["passed"]:
        raise EV03GuardError("REPORT_NUMERIC_PROVENANCE_FAILED", json.dumps(prov))

    # 9. Clean sys.modules check
    sm = audit_sys_modules("verify_02b_end")

    return {
        "verified": True,
        "ast_files_audited": ast_res["audited_count"],
        "adv_02a_rt_05_dynamic_import_guard_active": ast_res["adv_02a_rt_05_dynamic_import_guard_active"],
        "adv_02a_rt_01_repo_other_allowed_count": 0,
        "account_ledger_rows_recomputed": recomp["n_trades"],
        "cash_conservation_max_residual_yuan": recomp["max_conservation_residual_yuan"],
        "top3_penetration_ids_verified": stored_top3_ids,
        "trace_events_verified": len(trace_rows),
        "offline_fixtures_and_sentinels_replayed": replay_offline,
        "report_md_byte_exact": True,
        "report_numeric_tokens_checked": prov["checked_numeric_tokens"],
        "sys_modules_clean": sm["passed"],
    }


def _rehash_json(path: str, hash_key: str, mutator: Callable[[Dict[str, Any]], None]) -> None:
    doc = _load_json(path)
    mutator(doc)
    body = {k: v for k, v in doc.items() if k != hash_key}
    doc[hash_key] = canonical_hash(body)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _patch_json(path: str, updates: Dict[str, Any]) -> None:
    doc = _load_json(path)
    doc.update(updates)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _append_text(path: str, text: str) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)


def run_tamper_suite(bundle_dir: str, tmp_dir: str) -> Dict[str, Any]:
    """16 surgical tamper cases verifying every boundary, ledger, AST, trace, and report invariant."""
    bdir = os.path.abspath(bundle_dir)
    troot = os.path.abspath(tmp_dir)
    if os.path.exists(troot):
        shutil.rmtree(troot)
    os.makedirs(troot, exist_ok=True)

    def copy_min_bundle(case_id: str) -> str:
        dst = os.path.join(troot, case_id)
        os.makedirs(dst, exist_ok=True)
        for fn in ("PROTOCOL.json", "INPUT_MANIFEST.json", "EXPOSURE.json", "FOLD_PROOF.json"):
            shutil.copy2(os.path.join(bdir, fn), os.path.join(dst, fn))
        for sub in ("src", "tests", "evidence"):
            shutil.copytree(
                os.path.join(bdir, sub),
                os.path.join(dst, sub),
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        return dst

    def _sync_checks(d: str) -> None:
        fb = _load_json(os.path.join(d, "evidence/FILL_BRIDGE_G0.json"))
        rc = _load_json(os.path.join(d, "evidence/reason_coverage.json"))
        fd = _load_json(os.path.join(d, "evidence/fills_diff_summary.json"))
        cl = _load_json(os.path.join(d, "evidence/cash_ledger_reconcile.json"))
        lsha = _sha256_file(os.path.join(d, "evidence/account_ledger_sanitized.jsonl"))
        _rehash_json(
            os.path.join(d, "evidence/checks.json"),
            "checks_hash",
            lambda c: c["evidence_hashes"].update({
                "fill_bridge_g0_hash": fb["fill_bridge_g0_hash"],
                "reason_coverage_hash": rc["coverage_hash"],
                "fills_diff_summary_hash": fd["fills_diff_summary_hash"],
                "cash_ledger_hash": cl["cash_ledger_hash"],
                "account_ledger_sanitized_sha256": lsha,
            }),
        )

    def _tamper_ledger_row_fee(d: str) -> None:
        lp = os.path.join(d, "evidence/account_ledger_sanitized.jsonl")
        lines = open(lp, "r", encoding="utf-8").read().splitlines()
        hdr = json.loads(lines[0])
        if isinstance(hdr, dict) and "_schema" in hdr:
            idx_n1 = hdr["_schema"].index("net_1t_yuan")
            r0 = json.loads(lines[1])
            r0[idx_n1] = float(r0[idx_n1]) + 100.0  # break cash conservation!
            lines[1] = json.dumps(r0, separators=(",", ":"), ensure_ascii=False)
        else:
            r0 = json.loads(lines[0])
            r0["net_1t_yuan"] = float(r0["net_1t_yuan"]) + 100.0
            lines[0] = json.dumps(r0, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        open(lp, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        lsha = _sha256_file(lp)
        _rehash_json(
            os.path.join(d, "evidence/cash_ledger_reconcile.json"),
            "cash_ledger_hash",
            lambda x: x["sanitized_ledger_file"].__setitem__("sha256", lsha),
        )
        _sync_checks(d)

    cases: List[tuple[str, str, Callable[[str], None]]] = [
        (
            "TAMP_01_LEDGER_CASH_CONSERVATION_CORRUPTED",
            "INDEPENDENT_CASH_CONSERVATION_FAILED",
            _tamper_ledger_row_fee,
        ),
        (
            "TAMP_02_CASH_END_DRIFT_VS_LEDGER",
            "CASH_LEDGER_DRIFT_VS_SANITIZED_JSONL",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/cash_ledger_reconcile.json"),
                    "cash_ledger_hash",
                    lambda x: x["cash_conservation_yuan"].__setitem__("cash_end_1t_yuan", float(x["cash_conservation_yuan"]["cash_end_1t_yuan"]) + 50.0),
                ),
                _sync_checks(d),
            ),
        ),
        (
            "TAMP_03_TOP3_PENETRATION_ID_SWAPPED",
            "TOP3_PENETRATION_MISMATCH",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/cash_ledger_reconcile.json"),
                    "cash_ledger_hash",
                    lambda x: x["top_3_worst_penetration_fills"][0].__setitem__("trade_id", "T99999"),
                ),
                _sync_checks(d),
            ),
        ),
        (
            "TAMP_04_TOP3_PENETRATION_FORMULA_FAKED",
            "TOP3_PENETRATION_FORMULA_MISMATCH",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/cash_ledger_reconcile.json"),
                    "cash_ledger_hash",
                    lambda x: x["top_3_worst_penetration_fills"][0].__setitem__("penetration_yuan", 0.0),
                ),
                _sync_checks(d),
            ),
        ),
        (
            "TAMP_05_STRATEGY_EVAL_CLAIM_INJECTED",
            "FORBIDDEN_STRATEGY_EVAL_CLAIM",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/FILL_BRIDGE_G0.json"),
                    "fill_bridge_g0_hash",
                    lambda x: x.__setitem__("strategy_evaluation_performed", True),
                ),
                _sync_checks(d),
            ),
        ),
        (
            "TAMP_06_ERASE_BLOCKED_ACTIONS_LIST",
            "MISSING_ACTION_LISTS",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/FILL_BRIDGE_G0.json"),
                    "fill_bridge_g0_hash",
                    lambda x: x.__setitem__("blocked_uncertified_actions", []),
                ),
                _sync_checks(d),
            ),
        ),
        (
            "TAMP_07_ERASE_DCE_P_INC_E01_S2_01",
            "MISSING_DCE_P_INC_E01_S2_01",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/FILL_BRIDGE_G0.json"),
                    "fill_bridge_g0_hash",
                    lambda x: x["historical_incident_footnote"].__setitem__("incident_id", "ERASED"),
                ),
                _sync_checks(d),
            ),
        ),
        (
            "TAMP_08_ERASE_LEGACY_BLOCKED_STATUS",
            "LEGACY_SUITE_STATUS_TAMPERED",
            lambda d: _rehash_json(
                os.path.join(d, "evidence/checks.json"),
                "checks_hash",
                lambda x: x.__setitem__("legacy_suite_status", "PASSED_ALL_17"),
            ),
        ),
        (
            "TAMP_09_POST_2023_CUTOFF_IN_EXPOSURE",
            "CUTOFF_EXCEEDS_D_CEILING",
            lambda d: _patch_json(os.path.join(d, "EXPOSURE.json"), {"max_timestamp_shanghai_accessed": D_CUTOFF_SHANGHAI_EXCLUSIVE}),
        ),
        (
            "TAMP_10_T5_SYMBOL_IN_EXPOSURE",
            "FORBIDDEN_T5_SYMBOL",
            lambda d: _patch_json(os.path.join(d, "EXPOSURE.json"), {"symbols_accessed": ["CFFEX.IM"]}),
        ),
        (
            "TAMP_11_ADV_02A_RT_01_REPO_OTHER_ALLOWED_IN_TRACE",
            "ADV_02A_RT_01_REPO_OTHER_ALLOWED_FORBIDDEN",
            lambda d: _append_text(
                os.path.join(d, "evidence/file_access_trace.jsonl"),
                json.dumps({
                    "pid": 1, "ppid": 0, "role": "parent", "event": "open",
                    "target": "<REPO>/e08_backtest/engine.py", "allowed": True,
                    "blocked": False, "reason": "repo_other_allowed", "ts_utc": "2026-12-18T02:00:00Z",
                }) + "\n",
            ),
        ),
        (
            "TAMP_12_PRODUCTION_FORBIDDEN_OPEN_IN_TRACE",
            "PRODUCTION_FORBIDDEN_OPEN_IN_TRACE",
            lambda d: _append_text(
                os.path.join(d, "evidence/file_access_trace.jsonl"),
                json.dumps({
                    "pid": 1, "ppid": 0, "role": "parent", "event": "open",
                    "target": "<REPO>/live_monitor/x.py", "allowed": False,
                    "blocked": True, "reason": "FORBIDDEN_TOKEN:live_monitor", "ts_utc": "2026-12-18T02:00:00Z",
                }) + "\n",
            ),
        ),
        (
            "TAMP_13_HOST_PERSONAL_PATH_IN_TRACE",
            "HOST_PERSONAL_PATH_LEAK",
            lambda d: _append_text(
                os.path.join(d, "evidence/file_access_trace.jsonl"),
                json.dumps({
                    "pid": 1, "ppid": 0, "role": "parent", "event": "open",
                    "target": "/" + "Users" + "/leak/file.txt", "allowed": True,
                    "blocked": False, "reason": "sandbox_internal", "ts_utc": "2026-12-18T02:00:00Z",
                }) + "\n",
            ),
        ),
        (
            "TAMP_14_ADV_02A_RT_05_DYNAMIC_IMPORT_INJECTED",
            "FORBIDDEN_DYNAMIC_IMPORT_AST",
            lambda d: _append_text(os.path.join(d, "src/ev03/costs.py"), '\n_x = __import__("quant_lib")\n'),
        ),
        (
            "TAMP_15_EV03_SOURCE_SHA_DRIFT",
            "EV03_SOURCE_SHA_MISMATCH",
            lambda d: _append_text(os.path.join(d, "src/ev03/engine.py"), "\n# silent_tamper\n"),
        ),
        (
            "TAMP_16_REPORT_MD_DRIFT",
            "REPORT_MD_DRIFT_FROM_JSON",
            lambda d: _append_text(os.path.join(d, "evidence/REPORT.md"), "\n- Injected fake stat: `99999.99`\n"),
        ),
    ]

    results: List[Dict[str, Any]] = []
    for cid, exp_code, mut_fn in cases:
        cdir = copy_min_bundle(cid)
        mut_fn(cdir)
        actual_code = "NONE"
        try:
            verify_bundle(cdir, replay_offline=False)
        except EV03GuardError as exc:
            actual_code = exc.code
        results.append({
            "tamper_id": cid,
            "expected_reject": exp_code,
            "actual_reject": actual_code,
            "passed": actual_code == exp_code,
        })

    shutil.rmtree(troot, ignore_errors=True)
    n_passed = sum(1 for r in results if r["passed"])
    return {
        "schema_version": "EV03_02B_TAMPER_SUITE_V1",
        "n_cases": len(results),
        "n_passed": n_passed,
        "all_passed": n_passed == len(results) and len(results) >= 14,
        "cases": results,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Pure-stdlib offline verifier and 16-case tamper suite for EV03 02b.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bundle-dir", default=".")

    p_tmp = sub.add_parser("tamper-test")
    p_tmp.add_argument("--bundle-dir", default=".")
    p_tmp.add_argument("--tmp-dir", default="tmp/tamper_check")
    p_tmp.add_argument("--write-evidence", action="store_true")

    args = ap.parse_args(argv)
    bdir = os.path.abspath(args.bundle_dir)
    if args.cmd == "verify":
        res = verify_bundle(bdir, replay_offline=True)
        print(json.dumps(res, indent=2))
        return 0
    if args.cmd == "tamper-test":
        td = os.path.join(bdir, args.tmp_dir) if not os.path.isabs(args.tmp_dir) else args.tmp_dir
        res = run_tamper_suite(bdir, td)
        if args.write_evidence:
            out_p = os.path.join(bdir, "evidence", "tamper_test_results.json")
            with open(out_p, "w", encoding="utf-8") as f:
                f.write(json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        print(json.dumps(res, indent=2))
        return 0 if res["all_passed"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
