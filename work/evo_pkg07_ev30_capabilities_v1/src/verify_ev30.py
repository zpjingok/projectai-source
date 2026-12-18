"""Pure Python 3.9.6 standard-library offline verifier & 20-case tamper-test harness for `EV30_REVIEW.zip`.

Enforces ALL CP-2 / CP-3 / CP-4 advisories:
  1. `ADV-RT-PKG05-01`: verifies `/a24/`, `a24_`, `/t5/`, `t5_` in `core_v2.guards.FORBIDDEN_PATH_TOKENS` and live blocks them.
  2. `ADV-CP2-GEM-01/02`: fail-closed REPO_ROOT + asserts `str(item["status"]).startswith("BLOCKED_")` on every `blocked_*` list entry.
  3. `ADV-RT-U20-02/03`: `/tmp` symlink realpath guard + case-insensitive forbidden tokens + sealed sandboxes locked.
  4. `ADV-RT-PKG03-02`: exact `tr["total_events"] == exp["trace_total_events"]` + PROTOCOL vs evidence cross-checks + `max_close_ts < 1704067200`.
  5. `ADV-RT-EV16-01`: `stage_audit_events_sum == trace_total_events` (`0` self-open delta).
  6. Independently re-runs `ev30_adapter.counterexamples.run_all_ev30_counterexamples()` and checks exact SHA-256 fingerprint parity.
  7. Verifies all 6 independent capability stamps, `LEGACY_COMPAT` 100% parity (`28,963` signals, `6,425` fills, `1,112,908.8120` CNY),
     exact `Decimal` `< 1e-9` CNY conservation, Pure G0 `runs/evolution_ledger.jsonl` immutability (`335` lines, `232,902` B, `b72ff18d...`),
     `core_v1/FROZEN.sha256` `11/11`, AST zero-violation audit, and `render_report.py --check-only`.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from typing import Any, Callable, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    FORBIDDEN_PATH_TOKENS,
    SEALED_SANDBOX_PREFIXES,
    audit_directory_ast,
    forbidden_token_hit,
)
from ev30_adapter.accounting import CONSERVATION_TOL_CNY  # noqa: E402
from ev30_adapter.counterexamples import run_all_ev30_counterexamples  # noqa: E402
from render_report import render_all  # noqa: E402

SANDBOX_REL = "work/evo_pkg07_ev30_capabilities_v1"
EXPECTED_LEDGER_LINES = 335
EXPECTED_LEDGER_BYTES = 232902
EXPECTED_LEDGER_SHA256 = "b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31"

FORBIDDEN_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
POST_2023_CONTRACT_RE = re.compile(r"(?:__202[5-9]|(?:[A-Za-z]{1,2})(?:2[5-9]|3[0-9])(?:0[1-9]|1[0-2]))(?:/|_|\.|$)")
LOCKED_PREFIXES = (
    "quant_lib/", "live_monitor/", "runs/", "strategy-research-v2/", "research-ui/",
    "work/evo_ev02_02a_core_v2_v1/", "work/evo_ev03_02b_fill_bridge_v1/",
)
REQUIRED_FILES = (
    "AUTHORIZATION.md",
    "PROTOCOL.json",
    "INPUT_MANIFEST.json",
    "EXPOSURE.json",
    "FOLD_PROOF.json",
    "BUDGET.json",
    "ATTEMPT_LEDGER.jsonl",
    "INCIDENT.md",
    "CHANGELOG.md",
    "NOT_APPLICABLE.md",
    "PROTECTED_BEFORE.json",
    "PROTECTED_AFTER.json",
    "commands.txt",
    "REPORT.md",
    "EV30_SUMMARY.md",
    "ARTIFACT_MANIFEST.json",
    "evidence/capability_matrix.json",
    "evidence/causal_wave_map.json",
    "evidence/risk_ledger.json",
    "evidence/old_new_diff.json",
    "evidence/counterexamples_ev30.json",
    "evidence/checks.json",
    "evidence/file_access_trace.jsonl",
)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _check_blocked(obj: Any, label: str, errs: List[str]) -> int:
    n = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("blocked_") and isinstance(v, list):
                if not v:
                    errs.append("EMPTY_BLOCKED_LIST:" + label + "." + k)
                for i, item in enumerate(v):
                    n += 1
                    st = item.get("status", "") if isinstance(item, dict) else ""
                    if not isinstance(item, dict) or not str(st).startswith("BLOCKED_"):
                        errs.append("ADV_CP2_GEM_02_BLOCKED_VIOLATION:%s.%s[%d]=%s" % (label, k, i, st))
            else:
                n += _check_blocked(v, label + "." + str(k), errs)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            n += _check_blocked(item, "%s[%d]" % (label, i), errs)
    return n


def recompute_trace_audit(trace_path: Path, im: Dict[str, Any]) -> Dict[str, Any]:
    wl_pq = set(x["source_path"] for x in im.get("whitelisted_d10_contract_parquets", []))
    sig_idx = im.get("whitelisted_e01_signal_identity_index", {}).get("source_path")
    if sig_idx:
        wl_pq.add(sig_idx)
    ev03_ro = set(im.get("whitelisted_ev03_readonly_parity_files", []))
    wl_ro = ev03_ro | wl_pq
    cost_rel = im.get("whitelisted_cost_table_json", {}).get("path", "")

    lines = [ln for ln in trace_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    locked = 0
    repo_other = 0
    net_allow = 0
    sub_lines = 0
    sub_distinct = 0
    post23_paths: List[str] = []
    bad_targets: List[str] = []

    for ln in lines:
        ev = json.loads(ln)
        if ev.get("is_subprocess"):
            sub_lines += 1
            if ev.get("os_pid_distinct_from_parent"):
                sub_distinct += 1
        if not ev.get("allowed"):
            continue
        tgt = str(ev.get("target", ""))
        bkt = str(ev.get("bucket", ""))
        evt = str(ev.get("event", ""))
        if evt.startswith(("socket.", "urllib.", "http.client.")) or bkt == "network_denied":
            net_allow += 1
        if bkt in ("locked_domain_denied", "repo_other_denied", "external_denied", "symlink_escape_denied"):
            locked += 1
        if tgt.startswith("<") or bkt == "subprocess_allowed":
            continue
        if tgt == cost_rel and bkt == "static_audit_readonly":
            continue
        if tgt.startswith("e08_backtest/") or any(tgt.startswith(p) for p in LOCKED_PREFIXES) or forbidden_token_hit(tgt) is not None:
            locked += 1
            bad_targets.append("locked:" + tgt)
            continue
        if any(tgt.startswith(sp) for sp in SEALED_SANDBOX_PREFIXES) and tgt not in wl_ro:
            locked += 1
            bad_targets.append("locked_sealed:" + tgt)
            continue
        if tgt.startswith(SANDBOX_REL + "/") or tgt == SANDBOX_REL:
            continue
        if tgt.startswith(".venv/") or tgt == ".venv" or tgt.startswith("runtime/python/"):
            continue
        if tgt in wl_ro:
            if tgt in wl_pq and POST_2023_CONTRACT_RE.search(tgt):
                post23_paths.append(tgt)
            continue
        repo_other += 1
        bad_targets.append("repo_other:" + tgt)

    return {
        "total_events": len(lines),
        "subprocess_lines": sub_lines,
        "subprocess_distinct_pid_lines": sub_distinct,
        "recomputed_locked_domain_open_count": locked,
        "recomputed_repo_other_allowed": repo_other,
        "recomputed_network_allowed_count": net_allow,
        "post2023_contract_paths_in_trace": post23_paths,
        "bad_targets_sample": bad_targets[:5],
    }


def verify_bundle(bundle_dir: Path, *, check_manifest: bool = True) -> Tuple[bool, List[str], Dict[str, Any]]:
    errs: List[str] = []
    b = bundle_dir.resolve()

    for rel in REQUIRED_FILES:
        if not (b / rel).is_file():
            errs.append("MISSING_REQUIRED:" + rel)
    if errs:
        return False, errs, {"errors_count": len(errs)}

    # 1. Hygiene: zero symlinks, zero forbidden extensions, zero host paths
    host_u, host_h = "/" + "Users/", "/" + "home/"
    for p in sorted(b.rglob("*")):
        rel = p.relative_to(b).as_posix()
        if p.is_symlink():
            errs.append("FORBIDDEN_SYMLINK:" + rel)
            continue
        if p.is_file() and not rel.endswith(".zip"):
            if any(p.name.lower().endswith(e) for e in FORBIDDEN_EXTS):
                errs.append("FORBIDDEN_EXT:" + rel)
            try:
                txt = p.read_text(encoding="utf-8")
                if host_u in txt or host_h in txt:
                    errs.append("HOST_PATH_LEAK:" + rel)
            except Exception:
                pass

    # 2. ARTIFACT_MANIFEST.json 100% SHA-256 & byte-size verification
    mf = _j(b / "ARTIFACT_MANIFEST.json")
    manifest_verified = 0
    if check_manifest:
        mfiles = mf.get("files") or []
        if len(mfiles) < len(REQUIRED_FILES) - 1:
            errs.append("MANIFEST_TOO_FEW_FILES")
        seen = set()
        for it in mfiles:
            rel = str(it.get("path", ""))
            if ".." in Path(rel).parts or rel.startswith("/"):
                errs.append("MANIFEST_PATH_TRAVERSAL:" + rel)
                continue
            seen.add(rel)
            fp = b / rel
            if not fp.is_file():
                errs.append("MANIFEST_MISSING:" + rel)
            elif fp.stat().st_size != int(it.get("size_bytes", -1)) or _sha(fp) != str(it.get("sha256", "")):
                errs.append("MANIFEST_HASH_OR_SIZE_MISMATCH:" + rel)
            else:
                manifest_verified += 1
        for req in REQUIRED_FILES:
            if req != "ARTIFACT_MANIFEST.json" and req not in seen:
                errs.append("MANIFEST_MISSING_REQUIRED_ENTRY:" + req)

    proto = _j(b / "PROTOCOL.json")
    im = _j(b / "INPUT_MANIFEST.json")
    cap = _j(b / "evidence/capability_matrix.json")
    cw = _j(b / "evidence/causal_wave_map.json")
    rl = _j(b / "evidence/risk_ledger.json")
    diff = _j(b / "evidence/old_new_diff.json")
    ce = _j(b / "evidence/counterexamples_ev30.json")
    chk = _j(b / "evidence/checks.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    pb = _j(b / "PROTECTED_BEFORE.json")
    pa = _j(b / "PROTECTED_AFTER.json")

    # 3. ADV-RT-PKG05-01 enforcement on core_v2.guards
    for tok in ("/a24/", "a24_", "/t5/", "t5_"):
        if tok not in FORBIDDEN_PATH_TOKENS:
            errs.append("ADV_RT_PKG05_01_MISSING_TOKEN:" + tok)
    if forbidden_token_hit("market-data/A24/c.parquet") is None or forbidden_token_hit("market-data/T5/d.parquet") is None:
        errs.append("ADV_RT_PKG05_01_LIVE_MATCH_FAILED")

    # 4. ADV-CP2-GEM-02: BLOCKED_ prefix on every blocked_* list
    blk_n = 0
    for lbl, d in (("PROTOCOL.json", proto), ("INPUT_MANIFEST.json", im), ("capability_matrix.json", cap)):
        blk_n += _check_blocked(d, lbl, errs)
    if blk_n == 0:
        errs.append("NO_BLOCKED_LIST_VERIFIED")

    # 5. Upstream deps & reproduction_snapshot identical in PROTOCOL & INPUT_MANIFEST
    for lbl, d in (("PROTOCOL.json", proto), ("INPUT_MANIFEST.json", im)):
        deps = d.get("upstream_work_order_dependencies") or {}
        for k in ("01c_EV01", "02a_EV02", "02b_EV03", "CP3_cloud_gemini_acceptance", "4A_PKG05_EV14_EV13", "baseline_anchor", "chain_summary"):
            if k not in deps:
                errs.append("%s_MISSING_DEP_%s" % (lbl, k))
        rep = d.get("reproduction_snapshot") or {}
        if not rep.get("exact_offline_replay_commands") or not rep.get("fixed_random_seeds"):
            errs.append(lbl + "_MISSING_REPRO_SNAPSHOT")
    if proto.get("upstream_work_order_dependencies") != im.get("upstream_work_order_dependencies"):
        errs.append("UPSTREAM_DEPS_MISMATCH_PROTO_VS_INPUT_MANIFEST")
    if proto.get("reproduction_snapshot") != im.get("reproduction_snapshot"):
        errs.append("REPRO_SNAPSHOT_MISMATCH_PROTO_VS_INPUT_MANIFEST")

    # 6. Protected files unchanged, core_v1 11/11, Pure G0 runs/evolution_ledger.jsonl immutable
    if pb.get("files") != pa.get("files"):
        errs.append("PROTECTED_FILES_MUTATED")
    if int(pa.get("core_v1_frozen_sha256_verified_count", -1)) != 11:
        errs.append("CORE_V1_FROZEN_NOT_11")
    led_info = pa.get("evolution_ledger_pure_g0_immutable") or {}
    if (
        int(led_info.get("total_lines", -1)) != EXPECTED_LEDGER_LINES
        or int(led_info.get("total_bytes", -1)) != EXPECTED_LEDGER_BYTES
        or str(led_info.get("sha256", "")) != EXPECTED_LEDGER_SHA256
        or not led_info.get("byte_identical_to_pre_4b")
    ):
        errs.append("PURE_G0_EVOLUTION_LEDGER_MUTATED")

    # 7. AST audit across all .py files inside bundle
    ast_src = audit_directory_ast(b / "src", rel_base=b)
    ast_tests = audit_directory_ast(b / "tests", rel_base=b) if (b / "tests").is_dir() else {"files_checked": 0, "violation_count": 0, "passed": True}
    if not ast_src["passed"] or not ast_tests["passed"] or ast_src["files_checked"] == 0:
        errs.append("AST_ISOLATION_AUDIT_FAILED")

    # 8. ADV-RT-PKG03-02 + ADV-RT-EV16-01 trace reconciliation & cutoff checks
    tr = recompute_trace_audit(b / "evidence/file_access_trace.jsonl", im)
    st_sum_doc = chk.get("stage_audit_summaries") or {}
    stage_sum = int(st_sum_doc.get("parent", {}).get("total_logged_events", -1)) + int(st_sum_doc.get("worker", {}).get("total_logged_events", -1))
    if tr["total_events"] < 50:
        errs.append("TRACE_TOO_FEW_EVENTS")
    if tr["total_events"] != int(exp.get("trace_total_events", -1)):
        errs.append("ADV_RT_PKG03_02_TRACE_COUNT_MISMATCH:%d!=%s" % (tr["total_events"], exp.get("trace_total_events")))
    if stage_sum != tr["total_events"] or stage_sum != int(exp.get("stage_audit_events_sum", -1)):
        errs.append("ADV_RT_EV16_01_STAGE_SUM_MISMATCH:stage=%d!=trace=%d" % (stage_sum, tr["total_events"]))
    if tr["recomputed_locked_domain_open_count"] != 0 or int(exp.get("locked_domain_open_count", -1)) != 0:
        errs.append("LOCKED_DOMAIN_OPEN_NONZERO:" + str(tr["bad_targets_sample"]))
    if tr["recomputed_repo_other_allowed"] != 0 or int(exp.get("repo_other_allowed", -1)) != 0:
        errs.append("REPO_OTHER_ALLOWED_NONZERO:" + str(tr["bad_targets_sample"]))
    if tr["recomputed_network_allowed_count"] != 0 or int(exp.get("network_allowed_count", -1)) != 0:
        errs.append("NETWORK_ALLOWED_NONZERO")
    if tr["subprocess_lines"] == 0 or tr["subprocess_distinct_pid_lines"] != tr["subprocess_lines"]:
        errs.append("TRACE_SUBPROCESS_PID_NOT_DISTINCT")
    if tr["post2023_contract_paths_in_trace"]:
        errs.append("TRACE_POST2023_CONTRACT")

    for lbl, ts in (
        ("EXPOSURE.max_close_ts", exp.get("max_close_ts_shanghai")),
        ("checks.market_read_audit.max_close_ts", chk.get("market_read_audit", {}).get("max_close_ts_shanghai")),
    ):
        if ts is None or int(ts) >= D_CUTOFF_SHANGHAI_EXCLUSIVE or int(ts) <= 0:
            errs.append("CUTOFF_BREACH_" + lbl)
    if exp.get("historical_incident_footnote", {}).get("incident_id") != "INC-E01-S2-01":
        errs.append("MISSING_INC_E01_S2_01")
    if int(proto.get("clock_cutoff_contract", {}).get("d_cutoff_shanghai_exclusive", -1)) != D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errs.append("PROTOCOL_CUTOFF_MISMATCH")

    # 9. Six independent capability stamps + LEGACY_COMPAT 100% parity + Risk conservation < 1e-9 CNY
    if int(cap.get("total_stamps", -1)) != 6 or int(cap.get("certified_stamps_count", -1)) != 6 or not cap.get("all_6_stamps_certified"):
        errs.append("CAPABILITY_MATRIX_NOT_6_OF_6")
    stamp_ids = [s.get("capability_id") for s in cap.get("stamps", [])]
    if stamp_ids != proto.get("six_independent_capability_stamps"):
        errs.append("PROTOCOL_VS_CAPABILITY_STAMPS_MISMATCH")

    leg = diff.get("legacy_compat_vs_ev03_parity") or {}
    if (
        not leg.get("parity_100pct_passed")
        or int(leg.get("total_signals_ev30_legacy_compat", -1)) != 28963
        or int(leg.get("total_fills_ev30_legacy_compat", -1)) != 6425
        or int(leg.get("signal_by_signal_mismatches", -1)) != 0
        or int(leg.get("trade_by_trade_mismatches", -1)) != 0
        or int(leg.get("day_by_day_mismatches", -1)) != 0
        or str(leg.get("end_equity_cny", "")) != "1112908.8120"
    ):
        errs.append("LEGACY_COMPAT_PARITY_FAILED")

    for cname in ("legacy_compat_d10_conservation", "ev30_unified_d10_conservation"):
        cobj = rl.get(cname) or {}
        if not cobj.get("passed") or Decimal(str(cobj.get("cumulative_conservation_residual_decimal_cny", "999"))) >= CONSERVATION_TOL_CNY:
            errs.append("RISK_LEDGER_CONSERVATION_FAILED:" + cname)
    if not rl.get("ev30_unified_d10_risk_book_peaks", {}).get("cap_invariants_all_held"):
        errs.append("EV30_UNIFIED_CAP_INVARIANTS_FAILED")

    if not cw.get("passed") or not cw.get("prefix_invariance_verification", {}).get("prefix_invariant"):
        errs.append("CAUSAL_WAVE_MAP_PREFIX_INVARIANCE_FAILED")
    if not diff.get("adv_rt_ev03_01_02_real_d10_audit", {}).get("exact_28_plus_283_eq_311"):
        errs.append("ADV_RT_EV03_01_28_283_SPLIT_FAILED")

    # 10. Live independent replay of ALL EV30 synthetic counterexamples & fingerprint match!
    ce_live = run_all_ev30_counterexamples()
    if not ce.get("all_passed") or not ce_live.get("all_passed"):
        errs.append("COUNTEREXAMPLES_NOT_ALL_PASSED")
    if ce.get("suite_fingerprint_sha256") != ce_live.get("suite_fingerprint_sha256"):
        errs.append("COUNTEREXAMPLES_LIVE_FINGERPRINT_MISMATCH")
    for req_ce in ("T10", "T11", "T12", "T13", "T14", "G-NEW-02", "X05"):
        if not ce.get("by_id_passed", {}).get(req_ce):
            errs.append("MANDATORY_CE_FAILED:" + req_ce)

    # 11. Dual-run determinism, budget, and REPORT.md / EV30_SUMMARY.md byte-exact check
    if not chk.get("dual_run_determinism", {}).get("seq_final_1_eq_seq_final_2_byte_identical"):
        errs.append("DUAL_RUN_NOT_BYTE_IDENTICAL")
    if not bud.get("within_all_caps"):
        errs.append("BUDGET_EXCEEDS_CAP")
    if not render_all(b, check_only=True):
        errs.append("REPORT_OR_SUMMARY_MD_NOT_BYTE_EXACT")

    summary = {
        "verified": len(errs) == 0,
        "errors_count": len(errs),
        "errors": errs,
        "manifest_files_verified": manifest_verified,
        "blocked_entries_verified": blk_n,
        "stamps_certified": cap.get("certified_stamps_count"),
        "counterexamples_live_verified": ce_live["passed_cases"],
        "trace_events_verified": tr["total_events"],
        "stage_sum_verified": stage_sum,
        "ast_files_checked": ast_src["files_checked"] + ast_tests["files_checked"],
    }
    return len(errs) == 0, errs, summary


def run_tamper_tests(bundle_dir: Path, tmp_dir: Path) -> Dict[str, Any]:
    """20-case adversarial tamper-test suite (`>= 18` required)."""
    bdir = bundle_dir.resolve()
    troot = tmp_dir.resolve()
    if troot.exists():
        shutil.rmtree(troot)
    troot.mkdir(parents=True, exist_ok=True)

    def _clone(name: str) -> Path:
        dst = troot / name
        shutil.copytree(bdir, dst, ignore=shutil.ignore_patterns("*.zip", "__pycache__"))
        return dst

    def _edit_json(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
        doc = _j(path)
        fn(doc)
        path.write_text(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    def _append_line(path: Path, line: str) -> None:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    cases: List[Tuple[str, Callable[[Path], None], bool]] = [
        ("T01_LEGACY_END_EQUITY_TAMPER", lambda d: _edit_json(d / "evidence/old_new_diff.json", lambda j: j["legacy_compat_vs_ev03_parity"].__setitem__("end_equity_cny", "1112908.8121")), False),
        ("T02_LEGACY_TRADE_MISMATCH_1", lambda d: _edit_json(d / "evidence/old_new_diff.json", lambda j: j["legacy_compat_vs_ev03_parity"].__setitem__("trade_by_trade_mismatches", 1)), False),
        ("T03_RISK_LEDGER_RESIDUAL_1E8", lambda d: _edit_json(d / "evidence/risk_ledger.json", lambda j: j["ev30_unified_d10_conservation"].__setitem__("cumulative_conservation_residual_decimal_cny", "0.00000001")), False),
        ("T04_CAPABILITY_STAMP_COUNT_5", lambda d: _edit_json(d / "evidence/capability_matrix.json", lambda j: j.__setitem__("certified_stamps_count", 5)), False),
        ("T05_ADV_CP2_GEM_02_BLOCKED_PREFIX_BROKEN", lambda d: _edit_json(d / "PROTOCOL.json", lambda j: j["blocked_out_of_scope_and_locked_domains"][0].__setitem__("status", "EXEMPTED")), False),
        ("T06_ADV_CP2_GEM_02_CAP_BLOCKED_PREFIX", lambda d: _edit_json(d / "evidence/capability_matrix.json", lambda j: j["blocked_downstream_until_separate_authorization"][0].__setitem__("status", "DEFERRED")), False),
        ("T07_COUNTEREXAMPLE_FINGERPRINT_TAMPER", lambda d: _edit_json(d / "evidence/counterexamples_ev30.json", lambda j: j.__setitem__("suite_fingerprint_sha256", "0" * 64)), False),
        ("T08_COUNTEREXAMPLE_T14_FAILED", lambda d: _edit_json(d / "evidence/counterexamples_ev30.json", lambda j: j["by_id_passed"].__setitem__("T14", False)), False),
        ("T09_CAUSAL_WAVE_PREFIX_INV_FALSE", lambda d: _edit_json(d / "evidence/causal_wave_map.json", lambda j: j["prefix_invariance_verification"].__setitem__("prefix_invariant", False)), False),
        ("T10_PURE_G0_LEDGER_LINE_COUNT_336", lambda d: _edit_json(d / "PROTECTED_AFTER.json", lambda j: j["evolution_ledger_pure_g0_immutable"].__setitem__("total_lines", 336)), False),
        ("T11_CORE_V1_FROZEN_COUNT_10", lambda d: _edit_json(d / "PROTECTED_AFTER.json", lambda j: j.__setitem__("core_v1_frozen_sha256_verified_count", 10)), False),
        ("T12_ADV_RT_PKG03_02_TRACE_COUNT_DRIFT", lambda d: _edit_json(d / "EXPOSURE.json", lambda j: j.__setitem__("trace_total_events", int(j["trace_total_events"]) - 1)), False),
        ("T13_ADV_RT_EV16_01_STAGE_SUM_DRIFT", lambda d: _edit_json(d / "evidence/checks.json", lambda j: j["stage_audit_summaries"]["parent"].__setitem__("total_logged_events", int(j["stage_audit_summaries"]["parent"]["total_logged_events"]) + 1)), False),
        ("T14_TRACE_LOCKED_QUANT_LIB_ALLOWED", lambda d: _append_line(d / "evidence/file_access_trace.jsonl", json.dumps({"allowed": True, "bucket": "sandbox_exclusive", "event": "open", "is_subprocess": False, "target": "quant_lib/self_learner/portfolio_sim.py"})), False),
        ("T15_POST_2023_CUTOFF_BREACH", lambda d: _edit_json(d / "EXPOSURE.json", lambda j: j.__setitem__("max_close_ts_shanghai", 1704067200)), False),
        ("T16_AST_FORBIDDEN_NETWORK_IMPORT", lambda d: (d / "src/_injected_net.py").write_text("import urllib.request\n", encoding="utf-8"), False),
        ("T17_REPORT_MD_FAKE_METRIC", lambda d: (d / "REPORT.md").write_text((d / "REPORT.md").read_text(encoding="utf-8") + "\nFake: +999R\n", encoding="utf-8"), False),
        ("T18_HOST_PATH_LEAK", lambda d: (d / "EV30_SUMMARY.md").write_text((d / "EV30_SUMMARY.md").read_text(encoding="utf-8") + "\n/" + "Users/leaked/x\n", encoding="utf-8"), False),
        ("T19_FORBIDDEN_PARQUET_IN_BUNDLE", lambda d: (d / "evidence/leaked.parquet").write_bytes(b"PAR1"), False),
        ("T20_MANIFEST_1BYTE_SHA256_MISMATCH", lambda d: (d / "evidence/capability_matrix.json").write_text((d / "evidence/capability_matrix.json").read_text(encoding="utf-8") + " ", encoding="utf-8"), True),
    ]

    results: List[Dict[str, Any]] = []
    caught = 0
    for cid, mut, use_mf in cases:
        cd = _clone(cid)
        mut(cd)
        ok, errs, _ = verify_bundle(cd, check_manifest=use_mf)
        is_c = (not ok) and len(errs) > 0
        if is_c:
            caught += 1
        results.append({"case_id": cid, "caught": is_c, "sample_error": errs[0] if errs else "NONE"})

    shutil.rmtree(troot, ignore_errors=True)
    return {
        "schema_version": "EV30_TAMPER_TEST_V1",
        "total_cases": len(cases),
        "caught_cases": caught,
        "all_caught": caught == len(cases),
        "cases": results,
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
        ok, _, summary = verify_bundle(Path(args.bundle_dir), check_manifest=True)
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
