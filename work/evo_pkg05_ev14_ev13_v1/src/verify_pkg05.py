"""Pure Python 3.9.6 standard-library offline verifier & 24-case tamper-test harness for `PKG05_REVIEW.zip`.

Enforces ALL CP-2 / CP-3 / CP-4 advisories:
  1. ADV-CP2-GEM-01 + ADV-RT-U20-02/03: fail-closed REPO_ROOT, /tmp symlink realpath guard, case-insensitive tokens.
  2. ADV-CP2-GEM-02: asserts `str(item["status"]).startswith("BLOCKED_")` on EVERY entry in EVERY `blocked_*` list.
  3. ADV-RT-PKG03-02: asserts EXACT `tr["total_events"] == int(exp["trace_total_events"])` + PROTOCOL vs evidence counts
     + `max_close_ts < 1704067200` in EXPOSURE, panel_manifest, and parent_child_map.
  4. ADV-RT-PKG03-03: asserts P0 bisection used `>= 64` rounds/iter + `128`-round confirmation.
  5. ADV-RT-EV16-01: asserts `sum(stage.audit_summary.total_logged_events) == tr["total_events"]` (`0` self-open delta).
  6. ADV-RT-EV16-02: asserts superseded CP-3 partial Holm snapshots live ONLY under `historical_partial_snapshots`.
  7. ADV-RT-EV16-03: asserts `REPORT.md` explicitly distinguishes Bootstrap SE vs analytic cluster SE.
"""
from __future__ import annotations

import argparse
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

from core_v2.guards import SEALED_SANDBOX_PREFIXES, audit_directory_ast, forbidden_token_hit  # noqa: E402
import pkg05_core as pc  # noqa: E402
from render_report import render_all  # noqa: E402
from u20_core import evaluate_fp_gate_2000, evaluate_power_gate_2000  # noqa: E402

FORBIDDEN_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
POST_2023_CONTRACT_RE = re.compile(r"(?:__202[5-9]|(?:[A-Za-z]{1,2})(?:2[5-9]|3[0-9])(?:0[1-9]|1[0-2]))(?:/|_|\.|$)")
LOCKED_PREFIXES = (
    "e08_backtest/", "quant_lib/", "live_monitor/", "runs/", "strategy-research-v2/", "research-ui/",
    "work/evo_ev02_02a_core_v2_v1/", "work/evo_ev03_02b_fill_bridge_v1/",
)
REQUIRED_FILES = (
    "AUTHORIZATION.md", "PROTOCOL.json", "INPUT_MANIFEST.json", "EXPOSURE.json", "FOLD_PROOF.json", "BUDGET.json",
    "ATTEMPT_LEDGER.jsonl", "INCIDENT.md", "CHANGELOG.md", "NOT_APPLICABLE.md", "PROTECTED_BEFORE.json",
    "PROTECTED_AFTER.json", "commands.txt", "REPORT.md", "PKG05_SUMMARY.md", "ARTIFACT_MANIFEST.json",
    "evidence/family_manifest.json", "evidence/panel_manifest.json", "evidence/parent_child_map.json",
    "evidence/intrabar_order.json", "evidence/p0_blind_precheck.json", "evidence/ev13_conditional_decision.json",
    "evidence/ledger_appends.json", "evidence/file_access_trace.jsonl",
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
    wl_pq = set(im.get("whitelisted_parquet_rel_paths", []))
    wl_cal = set(im.get("whitelisted_calendar_rel_paths", []))
    wl_meta = set(im.get("whitelisted_readonly_metadata_rel_paths", []))
    wl_ro = wl_cal | wl_meta
    lines = [ln for ln in trace_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    locked = 0
    repo_other = 0
    net_allow = 0
    post23_paths: List[str] = []
    bad_targets: List[str] = []
    for ln in lines:
        ev = json.loads(ln)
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
        if any(tgt.startswith(p) for p in LOCKED_PREFIXES) or forbidden_token_hit(tgt) is not None:
            locked += 1
            bad_targets.append("locked:" + tgt)
            continue
        if any(tgt.startswith(sp) for sp in SEALED_SANDBOX_PREFIXES) and tgt not in wl_ro:
            locked += 1
            bad_targets.append("locked_sealed:" + tgt)
            continue
        if tgt.startswith(pc.SANDBOX_REL + "/") or tgt == pc.SANDBOX_REL:
            continue
        if tgt.startswith(".venv/") or tgt == ".venv" or tgt.startswith("runtime/python/"):
            continue
        if tgt in wl_ro:
            continue
        if tgt in wl_pq:
            if POST_2023_CONTRACT_RE.search(tgt):
                post23_paths.append(tgt)
            continue
        repo_other += 1
        bad_targets.append("repo_other:" + tgt)
    return {
        "total_events": len(lines),
        "recomputed_locked_domain_open_count": locked,
        "recomputed_repo_other_allowed": repo_other,
        "recomputed_network_allowed_count": net_allow,
        "post2023_contract_paths_in_trace": post23_paths,
        "bad_targets_sample": bad_targets[:5],
    }


def collect_stage_audit_sum(b: Path) -> Tuple[int, Dict[str, int]]:
    ev = b / "evidence"
    pman = _j(ev / "panel_manifest.json")
    stages: Dict[str, int] = {
        "panel_parent": int(pman.get("parent_audit_summary", {}).get("total_logged_events", -1)),
        "panel_worker": int(pman.get("worker_result", {}).get("audit_summary", {}).get("total_logged_events", -1)),
        "p0": int(_j(ev / "p0_blind_precheck.json").get("audit_summary", {}).get("total_logged_events", -1)),
    }
    for name, rel in (
        ("p1", "evidence/p1_calibration_ev14.json"),
        ("p2_forecasts", "evidence/forecasts_manifest_ev14.json"),
        ("p2_scorer", "evidence/p2_ev14_scores.json"),
    ):
        fp = b / rel
        if fp.is_file():
            stages[name] = int(_j(fp).get("audit_summary", {}).get("total_logged_events", -1))
    return sum(stages.values()), stages


def verify_p1_doc(p1: Dict[str, Any], errs: List[str]) -> str:
    if int(p1.get("n_rounds_per_env", p1.get("n_rounds", -1))) != pc.P1_N_ROUNDS:
        errs.append("P1_N_ROUNDS_NOT_2000")
    if not p1.get("outer_y_physically_blinded_verified"):
        errs.append("P1_NOT_BLIND")
    envs = p1.get("environments", {})
    if len(envs) != 9:
        errs.append("P1_ENV_COUNT_MISMATCH:%d!=9" % len(envs))
    rp = rh = rf = 0
    for ename, ev in envs.items():
        nr = int(ev.get("n_rounds", -1))
        if nr != pc.P1_N_ROUNDS:
            errs.append("P1_ENV_N_NOT_2000_" + ename)
            continue
        if ename.endswith("P1_delta"):
            g = evaluate_power_gate_2000(int(ev["nominal_reject_count"]), nr)
        elif ename.endswith("P1_2delta"):
            g = evaluate_power_gate_2000(int(ev["full_promotion_count"]), nr)
        else:
            g = evaluate_fp_gate_2000(int(ev["nominal_reject_count"]), nr)
        ev_exp = g["verdict"]
        if ev.get("verdict") != ev_exp:
            errs.append("P1_VERDICT_MISMATCH_%s:%s!=%s" % (ename, ev.get("verdict"), ev_exp))
        if ev_exp == "PASS":
            rp += 1
        elif ev_exp == "HOLD":
            rh += 1
        else:
            rf += 1
    ov = "CALIBRATION_FAIL" if rf > 0 else ("CALIBRATION_HOLD" if rh > 0 else "CALIBRATION_PASS")
    if p1.get("p1_verdict") != ov:
        errs.append("P1_OVERALL_MISMATCH:%s!=%s" % (p1.get("p1_verdict"), ov))
    return ov


def verify_bundle(bundle_dir: Path, *, check_manifest: bool = True) -> Tuple[bool, List[str], Dict[str, Any]]:
    errs: List[str] = []
    b = bundle_dir.resolve()
    for rel in REQUIRED_FILES:
        if not (b / rel).is_file():
            errs.append("MISSING_REQUIRED:" + rel)
    if errs:
        return False, errs, {"errors_count": len(errs)}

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

    mf = _j(b / "ARTIFACT_MANIFEST.json")
    if check_manifest:
        mfiles = mf.get("files") or []
        if len(mfiles) < len(REQUIRED_FILES) - 1:
            errs.append("MANIFEST_TOO_FEW_FILES")
        for it in mfiles:
            rel = str(it.get("path", ""))
            if ".." in Path(rel).parts or rel.startswith("/"):
                errs.append("MANIFEST_PATH_TRAVERSAL:" + rel)
                continue
            fp = b / rel
            if not fp.is_file():
                errs.append("MANIFEST_MISSING:" + rel)
            elif fp.stat().st_size != int(it.get("size_bytes", -1)) or _sha(fp) != str(it.get("sha256", "")):
                errs.append("MANIFEST_HASH_OR_SIZE_MISMATCH:" + rel)

    proto = _j(b / "PROTOCOL.json")
    im = _j(b / "INPUT_MANIFEST.json")
    fam = _j(b / "evidence/family_manifest.json")
    pman = _j(b / "evidence/panel_manifest.json")
    pcm = _j(b / "evidence/parent_child_map.json")
    p0 = _j(b / "evidence/p0_blind_precheck.json")
    ev13 = _j(b / "evidence/ev13_conditional_decision.json")
    led = _j(b / "evidence/ledger_appends.json")
    exp = _j(b / "EXPOSURE.json")
    fp_doc = _j(b / "FOLD_PROOF.json")
    bud = _j(b / "BUDGET.json")
    pb = _j(b / "PROTECTED_BEFORE.json")
    pa = _j(b / "PROTECTED_AFTER.json")

    # ADV-CP2-GEM-02
    blk_n = 0
    for lbl, d in (("PROTOCOL.json", proto), ("INPUT_MANIFEST.json", im), ("p0_blind_precheck.json", p0)):
        blk_n += _check_blocked(d, lbl, errs)
    if blk_n == 0:
        errs.append("NO_BLOCKED_LIST_VERIFIED")

    # Upstream deps & repro snapshot
    for lbl, d in (("PROTOCOL.json", proto), ("INPUT_MANIFEST.json", im)):
        deps = d.get("upstream_work_order_dependencies") or {}
        for k in ("01c_EV01", "02a_EV02", "02b_EV03", "3A_U20_MOTHER_BASELINE", "3B_PKG03_EV10_11_12",
                  "3C_PKG04_EV16", "CP3_cloud_gemini_acceptance", "chain_summary"):
            if k not in deps:
                errs.append("%s_MISSING_DEP_%s" % (lbl, k))
        rep = d.get("reproduction_snapshot") or {}
        if not rep.get("exact_offline_replay_commands") or not rep.get("fixed_random_seeds"):
            errs.append(lbl + "_MISSING_REPRO_SNAPSHOT")

    # Family m_U = 6 + ADV-RT-EV16-02 historical_partial_snapshots
    if int(fam.get("m_U", -1)) != pc.FAMILY_M_U or len(fam.get("voting_slots", [])) != pc.FAMILY_M_U:
        errs.append("FAMILY_M_U_NOT_6")
    for legacy_k in ("holm_partial_table", "holm_partial_table_final", "holm_master_table_cp3"):
        if legacy_k in fam:
            errs.append("ADV_RT_EV16_02_LEGACY_TOPLEVEL_KEY:" + legacy_k)
    if "historical_partial_snapshots" not in fam or "holm_master_table_cp4" not in fam:
        errs.append("FAMILY_MISSING_CP4_OR_HISTORICAL_NS")
    slot_map = {s.get("card"): s for s in fam.get("voting_slots", [])}
    for req_c in ("EV10", "EV11", "EV14", "EV16", "EV13", "SEC10_3"):
        if req_c not in slot_map:
            errs.append("FAMILY_MISSING_SLOT_" + req_c)
    for c_cp3, p_cp3 in pc.CP3_SLOT_P.items():
        if c_cp3 in slot_map and abs(float(slot_map[c_cp3].get("p_value", -1.0)) - p_cp3) > 1e-12:
            errs.append("FAMILY_CP3_P_MISMATCH_" + c_cp3)
    for nv in fam.get("non_voting_entries", []):
        if int(nv.get("promotion_slots", -1)) != 0 or nv.get("voting") is not False:
            errs.append("NON_VOTING_ENTRY_CORRUPTED:" + str(nv.get("card")))

    # Protected files unchanged & core_v1 11/11
    if pb.get("files") != pa.get("files"):
        errs.append("PROTECTED_FILES_MUTATED")
    if int(pa.get("core_v1_frozen_sha256_verified_count", -1)) != 11:
        errs.append("CORE_V1_FROZEN_NOT_11")

    # AST audit
    ast_res = audit_directory_ast(b / "src", rel_base=b)
    if not ast_res["passed"]:
        errs.append("AST_AUDIT_FAILED")

    # ADV-RT-PKG03-02 + ADV-RT-EV16-01: exact trace line count AND stage audit sum == trace total
    tr = recompute_trace_audit(b / "evidence/file_access_trace.jsonl", im)
    stage_sum, stage_map = collect_stage_audit_sum(b)
    if tr["total_events"] < 50:
        errs.append("TRACE_TOO_FEW_EVENTS")
    if tr["total_events"] != int(exp.get("trace_total_events", -1)):
        errs.append("TRACE_TOTAL_EVENTS_MISMATCH:%d!=%s" % (tr["total_events"], exp.get("trace_total_events")))
    if stage_sum != tr["total_events"] or stage_sum != int(exp.get("stage_audit_events_sum", -1)):
        errs.append("ADV_RT_EV16_01_STAGE_SUM_MISMATCH:stage=%d!=trace=%d" % (stage_sum, tr["total_events"]))
    if tr["recomputed_locked_domain_open_count"] != 0 or int(exp.get("locked_domain_open_count", -1)) != 0:
        errs.append("LOCKED_DOMAIN_OPEN_NONZERO:" + str(tr["bad_targets_sample"]))
    if tr["recomputed_repo_other_allowed"] != 0 or int(exp.get("repo_other_allowed", -1)) != 0:
        errs.append("REPO_OTHER_ALLOWED_NONZERO:" + str(tr["bad_targets_sample"]))
    if tr["recomputed_network_allowed_count"] != 0 or int(exp.get("network_allowed_count", -1)) != 0:
        errs.append("NETWORK_ALLOWED_NONZERO")
    if tr["post2023_contract_paths_in_trace"]:
        errs.append("TRACE_POST2023_CONTRACT:" + ",".join(tr["post2023_contract_paths_in_trace"][:3]))

    wr = pman.get("worker_result", {})
    for lbl, ts in (
        ("EXPOSURE.max_close_ts", exp.get("max_close_ts_shanghai")),
        ("panel_manifest.max_close_ts", wr.get("max_close_ts_shanghai")),
        ("parent_child_map.max_close_ts", pcm.get("max_close_ts_shanghai")),
    ):
        if ts is None or int(ts) >= pc.D_CUTOFF_SHANGHAI_EXCLUSIVE or int(ts) <= 0:
            errs.append("CUTOFF_BREACH_" + lbl)
    if exp.get("historical_incident_footnote", {}).get("incident_id") != "INC-E01-S2-01":
        errs.append("MISSING_INC_E01_S2_01")

    # Cross-check PROTOCOL vs evidence
    if int(proto.get("clock_cutoff_contract", {}).get("d_cutoff_shanghai_exclusive", -1)) != pc.D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errs.append("PROTOCOL_CUTOFF_MISMATCH")
    if int(proto.get("family_manifest_ref", {}).get("m_U", -1)) != int(fam.get("m_U", -2)):
        errs.append("PROTOCOL_FAMILY_M_U_MISMATCH")
    if int(wr.get("checks", {}).get("clock_edges_parent_close_mismatch", -1)) != 0:
        errs.append("CLOCK_EDGES_PARENT_MISMATCH")
    if float(wr.get("checks", {}).get("parent_child_ohlc_max_abs_err", 1.0)) != 0.0:
        errs.append("PARENT_CHILD_OHLC_ERR")

    # P0 checks + ADV-RT-PKG03-03 >= 64 bisection rounds
    if not p0.get("outer_y_physically_blinded_verified"):
        errs.append("P0_NOT_BLIND")
    if not p0.get("t02_x01_synthetic_counterexamples", {}).get("all_passed"):
        errs.append("P0_T02_X01_FAILED")
    if int(p0.get("candidate_feature_hygiene", {}).get("clock_symbol_onehots_in_candidate_delta", -1)) != 0:
        errs.append("CANDIDATE_CLOCK_LEAK")
    p0_ver = p0.get("p0_verdict")
    if p0_ver == "P0_BLIND_PRECHECK_PASS":
        cals = p0.get("p1_signal_gamma_calibrations", {})
        for ck_nm in ("EV14_delta_0p020", "EV14_2delta_0p040"):
            if int(cals.get(ck_nm, {}).get("rounds_per_iter", 0)) < 64:
                errs.append("ADV_RT_PKG03_03_BISECTION_LT_64_" + ck_nm)
            if int(cals.get(ck_nm, {}).get("confirm_rounds", 0)) < 128:
                errs.append("ADV_RT_PKG03_03_CONFIRM_LT_128_" + ck_nm)

    # FOLD_PROOF zero overlap
    for fk, fv in (fp_doc.get("ev14_outer_walk_forward_splits") or {}).items():
        if int(fv.get("shared_block_8_between_train_and_val", -1)) != 0:
            errs.append("FOLD_PROOF_OVERLAP_" + fk)

    # P1 & P2 & lead_lag & EV13 conditional gate
    p1_p = b / "evidence/p1_calibration_ev14.json"
    sp = b / "evidence/p2_ev14_scores.json"
    fp_m = b / "evidence/forecasts_manifest_ev14.json"
    ll_p = b / "evidence/lead_lag.json"
    ov14 = "NOT_RUN"
    ev14_passed_full = False
    if p1_p.is_file():
        p1 = _j(p1_p)
        if int(proto.get("reproduction_snapshot", {}).get("fixed_random_seeds", {}).get("p1_calibration_n_rounds", -1)) != int(p1.get("n_rounds_per_env", -2)):
            errs.append("PROTOCOL_VS_P1_N_ROUNDS_MISMATCH")
        ov14 = verify_p1_doc(p1, errs)
        if ov14 == "CALIBRATION_PASS":
            if not (sp.is_file() and fp_m.is_file() and ll_p.is_file()):
                errs.append("P2_OR_LEAD_LAG_MISSING")
            else:
                sc = _j(sp); fcm = _j(fp_m); ll = _j(ll_p)
                if int(sc.get("bootstrap_B", -1)) != pc.P2_BOOTSTRAP_B:
                    errs.append("P2_BOOT_B_NOT_20000")
                if sc.get("forecasts_sha256") != fcm.get("forecasts_parquet", {}).get("sha256"):
                    errs.append("P2_FORECAST_SHA_MISMATCH")
                if sc.get("lead_lag_sha256") != _sha(ll_p):
                    errs.append("P2_LEAD_LAG_SHA_MISMATCH")
                if float(sc.get("missing_child_fallback_max_abs_diff_C_vs_B", 1.0)) != 0.0:
                    errs.append("MISSING_CHILD_FALLBACK_NONZERO_DELTA")
                for bname, bo in sc.get("bootstraps", {}).items():
                    for sname, sv in bo.get("schemes", {}).items():
                        if float(sv.get("valid_rate", 0.0)) < 0.95:
                            errs.append("P2_BOOT_VALID_LT_95_%s_%s" % (bname, sname))
                if ll.get("role") != "DIAGNOSTIC_ONLY_NO_EXTRA_SLOT" or ll.get("consumes_voting_slot") is not False:
                    errs.append("LEAD_LAG_NON_VOTING_CONTRACT_FAIL")
                if "EV14" in slot_map and abs(float(slot_map["EV14"].get("p_value", -1.0)) - float(sc.get("slot_p_value", -2.0))) > 1e-12:
                    errs.append("FAMILY_EV14_P_MISMATCH")
                ev14_passed_full = sc.get("slot_verdict") == "G2_SLOT_PASS"
        else:
            if sp.is_file():
                errs.append("P2_UNBLINDED_DESPITE_P1_FAIL")

    # EV13 conditional gate enforcement
    if not ev14_passed_full:
        if ev13.get("ev13_unlocked") is not False or ev13.get("final_status") != "DEFERRED_NO_UPSTREAM_U_POSITIVE":
            errs.append("EV13_SHOULD_BE_DEFERRED_NO_UPSTREAM_U_POSITIVE")
        if abs(float(ev13.get("p_value", -1.0)) - 1.0) > 1e-12:
            errs.append("EV13_DEFERRED_P_NOT_1")
        if "EV13" in slot_map and abs(float(slot_map["EV13"].get("p_value", -1.0)) - 1.0) > 1e-12:
            errs.append("FAMILY_EV13_DEFERRED_P_NOT_1")

    # Ledger cross-checks (trial_id 423..426)
    appends = led.get("appends", [])
    if len(appends) != 4:
        errs.append("LEDGER_APPEND_COUNT_NOT_4:%d" % len(appends))
    expected_tid = pc.FIRST_TRIAL_ID
    for a in appends:
        if int(a.get("trial_id", -1)) != expected_tid:
            errs.append("LEDGER_NON_SEQUENTIAL_TID:%s!=%d" % (a.get("trial_id"), expected_tid))
        expected_tid += 1
        if not (a.get("pre_cp3_prefix_verified") and a.get("pre_4a_prefix_verified") and a.get("lines_320_331_verified")):
            errs.append("LEDGER_PREFIX_UNVERIFIED:" + str(a.get("kind")))
        dj = b / str(a.get("detail_json", ""))
        if not dj.is_file():
            errs.append("LEDGER_DETAIL_MISSING:" + str(a.get("detail_json")))
        else:
            dd = _j(dj)
            if pc.canonical_hash(dd) != a.get("detail_sha256"):
                errs.append("LEDGER_DETAIL_SHA_MISMATCH:" + str(a.get("kind")))
            if a.get("kind") == "EV14_FINAL_RESULT" and sp.is_file():
                sc = _j(sp)
                if dd.get("p2_scores_sha256") != _sha(sp) or dd.get("slot_verdict") != sc.get("slot_verdict"):
                    errs.append("LEDGER_VS_P2_EV14_MISMATCH")

    # Budget & report render parity + ADV-RT-EV16-03 explicit SE labels
    if not bud.get("within_all_caps"):
        errs.append("BUDGET_EXCEEDED")
    try:
        rep, summ = render_all(b)
        rep_disk = (b / "REPORT.md").read_text(encoding="utf-8")
        if rep_disk != rep:
            errs.append("REPORT_MD_MISMATCH")
        if (b / "PKG05_SUMMARY.md").read_text(encoding="utf-8") != summ:
            errs.append("SUMMARY_MD_MISMATCH")
        if sp.is_file() and ("Bootstrap SE" not in rep_disk or "analytic cluster SE" not in rep_disk):
            errs.append("ADV_RT_EV16_03_MISSING_SE_LABELS")
    except Exception as exc:
        errs.append("RENDER_EXCEPTION:" + type(exc).__name__)

    return len(errs) == 0, errs, {
        "verified_ok": len(errs) == 0, "errors_count": len(errs), "blocked_entries_verified": blk_n,
        "p1_ev14_recomputed": ov14, "trace_audit": tr, "stage_audit_events_sum": stage_sum,
        "stage_audit_events_map": stage_map, "ast_files_checked": ast_res["files_checked"],
        "ledger_appends_verified": len(appends),
    }


def _append_text(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(text)


def _delete_trailing_lines(path: Path, n_del: int) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(lines[:-n_del]), encoding="utf-8")


def _mut(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
    d = _j(path)
    fn(d)
    path.write_text(json.dumps(d, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def run_tamper_tests(bundle_dir: Path, tmp_dir: Path) -> Tuple[bool, List[Dict[str, Any]]]:
    src = bundle_dir.resolve()
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    cases: List[Tuple[str, Callable[[Path], None]]] = [
        ("T01_manifest_sha256", lambda d: _mut(d / "ARTIFACT_MANIFEST.json", lambda j: j["files"][0].update({"sha256": "0" * 64}))),
        ("T02_adv_cp2_gem_02_blocked_status_bypass", lambda d: _mut(d / "PROTOCOL.json", lambda j: j["blocked_out_of_scope_and_locked_domains"][0].update({"status": "ALLOWED"}))),
        ("T03_shrink_family_m_u", lambda d: _mut(d / "evidence/family_manifest.json", lambda j: j.update({"m_U": 5}))),
        ("T04_adv_rt_ev16_02_legacy_holm_key_toplevel", lambda d: _mut(d / "evidence/family_manifest.json", lambda j: j.update({"holm_partial_table": {"EV14": "PENDING"}}))),
        ("T05_protected_after_mutated", lambda d: _mut(d / "PROTECTED_AFTER.json", lambda j: j["files"]["AGENTS.md"].update({"sha256": "f" * 64}))),
        ("T06_trace_delete_5_benign_lines_ADV_RT_PKG03_02", lambda d: _delete_trailing_lines(d / "evidence/file_access_trace.jsonl", 5)),
        ("T07_adv_rt_ev16_01_stage_sum_delta_plus1", lambda d: _mut(d / "evidence/p0_blind_precheck.json", lambda j: j["audit_summary"].update({"total_logged_events": int(j["audit_summary"]["total_logged_events"]) + 1}))),
        ("T08_trace_spoofed_locked_as_sandbox", lambda d: _append_text(d / "evidence/file_access_trace.jsonl", json.dumps({"allowed": True, "bucket": "sandbox_exclusive", "event": "open", "target": "e08_backtest/core_v1/sim.py"}) + "\n")),
        ("T09_trace_post2023_contract", lambda d: _mut(d / "INPUT_MANIFEST.json", lambda j: j["whitelisted_parquet_rel_paths"].append("market-data/tq-pro-archive/raw_tq/futures_contracts/SHFE_ru/SHFE_ru2509/1m.parquet")) or _append_text(d / "evidence/file_access_trace.jsonl", json.dumps({"allowed": True, "bucket": "whitelisted_d10_parquet", "event": "open", "target": "market-data/tq-pro-archive/raw_tq/futures_contracts/SHFE_ru/SHFE_ru2509/1m.parquet"}) + "\n")),
        ("T10_exposure_max_close_ts_breach", lambda d: _mut(d / "EXPOSURE.json", lambda j: j.update({"max_close_ts_shanghai": 1704067200}))),
        ("T11_panel_max_close_ts_breach", lambda d: _mut(d / "evidence/panel_manifest.json", lambda j: j["worker_result"].update({"max_close_ts_shanghai": 1704067200}))),
        ("T12_protocol_vs_p1_rounds_mismatch", lambda d: _mut(d / "PROTOCOL.json", lambda j: j["reproduction_snapshot"]["fixed_random_seeds"].update({"p1_calibration_n_rounds": 1000}))),
        ("T13_p0_bisection_lt_64_ADV_RT_PKG03_03", lambda d: _mut(d / "evidence/p0_blind_precheck.json", lambda j: j["p1_signal_gamma_calibrations"]["EV14_delta_0p020"].update({"rounds_per_iter": 16}))),
        ("T14_ledger_vs_p2_verdict_mismatch", lambda d: _mut(d / "evidence/p2_ev14_scores.json", lambda j: j.update({"slot_verdict": "G2_SLOT_PASS" if j.get("slot_verdict") != "G2_SLOT_PASS" else "G2_SLOT_FAIL"}))),
        ("T15_unblind_p2_despite_p1_fail", lambda d: _mut(d / "evidence/p1_calibration_ev14.json", lambda j: j.update({"p1_verdict": "CALIBRATION_FAIL"}))),
        ("T16_missing_child_fallback_nonzero", lambda d: _mut(d / "evidence/p2_ev14_scores.json", lambda j: j.update({"missing_child_fallback_max_abs_diff_C_vs_B": 0.001}))),
        ("T17_ev13_unlocked_despite_ev14_fail", lambda d: _mut(d / "evidence/ev13_conditional_decision.json", lambda j: j.update({"ev13_unlocked": True, "final_status": "UNLOCKED"}))),
        ("T18_lead_lag_given_voting_slot", lambda d: _mut(d / "evidence/lead_lag.json", lambda j: j.update({"consumes_voting_slot": True}))),
        ("T19_network_import_in_src", lambda d: (d / "src/_net.py").write_text("import socket\n", encoding="utf-8")),
        ("T20_forbidden_parquet_in_bundle", lambda d: (d / "leak.parquet").write_bytes(b"PAR1")),
        ("T21_host_path_leak", lambda d: (d / "INCIDENT.md").write_text("/" + "Users/fake/leak\n", encoding="utf-8")),
        ("T22_p1_fp_127_as_pass", lambda d: _mut(d / "evidence/p1_calibration_ev14.json", lambda j: j["environments"]["EV14_G2_N0"].update({"nominal_reject_count": 127, "verdict": "PASS"}))),
        ("T23_p1_power_1635_as_pass", lambda d: _mut(d / "evidence/p1_calibration_ev14.json", lambda j: j["environments"]["EV14_G2_P1_delta"].update({"nominal_reject_count": 1635, "verdict": "PASS"}))),
        ("T24_symlink_in_bundle", lambda d: (d / "bad_link.txt").symlink_to(d / "AUTHORIZATION.md")),
    ]
    res = []
    all_ok = True
    for name, fn in cases:
        cd = tmp_dir / name
        shutil.copytree(src, cd, ignore=shutil.ignore_patterns("*.zip", "d_only_local", "__pycache__"))
        fn(cd)
        ok, errs, _ = verify_bundle(cd, check_manifest=(name == "T01_manifest_sha256"))
        if ok:
            all_ok = False
        res.append({"case": name, "caught": not ok, "first_error": errs[0] if errs else None})
    shutil.rmtree(tmp_dir)
    return all_ok, res


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("verify")
    p1.add_argument("--bundle-dir", required=True)
    p2 = sub.add_parser("tamper-test")
    p2.add_argument("--bundle-dir", required=True)
    p2.add_argument("--tmp-dir", required=True)
    a = ap.parse_args()
    if a.cmd == "verify":
        ok, errs, summ = verify_bundle(Path(a.bundle_dir))
        print(json.dumps({"command": "verify", "ok": ok, "errors": errs, "summary": summ}, indent=2, sort_keys=True))
        sys.exit(0 if ok else 1)
    ok, res = run_tamper_tests(Path(a.bundle_dir), Path(a.tmp_dir))
    print(json.dumps({"command": "tamper-test", "all_caught": ok, "cases_total": len(res),
                      "cases_caught": sum(1 for r in res if r["caught"]), "results": res}, indent=2, sort_keys=True))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
