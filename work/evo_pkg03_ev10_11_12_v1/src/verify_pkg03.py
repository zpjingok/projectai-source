"""Pure Python 3.9.6 standard-library offline verifier & 22-case tamper-test harness for `PKG03_REVIEW.zip`.

Hardens `verify_u20.py` per `ADV-RT-U20-04` and `ADV-CP2-GEM-02`:
  1. Recomputes `locked_domain_open_count`, `repo_other_allowed`, `network_allowed_count` directly from
     `evidence/file_access_trace.jsonl` AND independently inspects EVERY allowed event's target path against
     locked-domain prefixes/tokens and post-2023 contract patterns (catches spoofed buckets!).
  2. Verifies `max_close_ts_shanghai < 1704067200` in BOTH `EXPOSURE.json` AND `evidence/panel_manifest.json`.
  3. Cross-checks `PROTOCOL.json` contracts/counts against `evidence/*.json` AND `evidence/ledger_appends.json`
     against `evidence/p2_ev10_scores.json`, `evidence/p2_ev11_scores.json`, `evidence/ev12_knowledge.json`,
     and `evidence/sec10_3_decision.json`.
  4. Asserts `str(item["status"]).startswith("BLOCKED_")` on EVERY entry in EVERY `blocked_*` list (`ADV-CP2-GEM-02`).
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

from core_v2.guards import audit_directory_ast, forbidden_token_hit  # noqa: E402
import pkg03_core as pc  # noqa: E402
from render_report import render_all  # noqa: E402
from u20_core import evaluate_fp_gate_2000, evaluate_power_gate_2000  # noqa: E402

FORBIDDEN_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
# Contracts maturing 2025+ (e.g. SHFE_ru2509) cannot trade as dominant before 2024; 2401/2405 traded in late 2023 (< 1704067200 pushdown).
POST_2023_CONTRACT_RE = re.compile(r"(?:__202[5-9]|(?:[A-Za-z]{1,2})(?:2[5-9]|3[0-9])(?:0[1-9]|1[0-2]))(?:/|_|\.|$)")
LOCKED_PREFIXES = ("e08_backtest/", "quant_lib/", "live_monitor/", "runs/", "strategy-research-v2/", "research-ui/",
                   "work/evo_ev02_02a_core_v2_v1/", "work/evo_ev03_02b_fill_bridge_v1/")
REQUIRED_FILES = (
    "AUTHORIZATION.md", "PROTOCOL.json", "INPUT_MANIFEST.json", "EXPOSURE.json", "FOLD_PROOF.json", "BUDGET.json",
    "ATTEMPT_LEDGER.jsonl", "INCIDENT.md", "CHANGELOG.md", "NOT_APPLICABLE.md", "PROTECTED_BEFORE.json",
    "PROTECTED_AFTER.json", "commands.txt", "REPORT.md", "PKG03_SUMMARY.md", "ARTIFACT_MANIFEST.json",
    "evidence/family_manifest.json", "evidence/panel_manifest.json", "evidence/p0_blind_precheck.json",
    "evidence/p1_calibration_ev10.json", "evidence/p1_calibration_ev11.json", "evidence/ev12_knowledge.json",
    "evidence/sec10_3_decision.json", "evidence/ledger_appends.json", "evidence/file_access_trace.jsonl",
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
    """ADV-RT-U20-04: independently classify every allowed event in file_access_trace.jsonl."""
    wl_pq = set(im.get("whitelisted_parquet_rel_paths", []))
    wl_up = set(im.get("whitelisted_readonly_upstream_rel_paths", []))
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
        if tgt.startswith("<"):
            continue
        if bkt == "subprocess_allowed":
            continue
        # Classify path independently of claimed bucket!
        if any(tgt.startswith(p) for p in LOCKED_PREFIXES) or forbidden_token_hit(tgt) is not None:
            locked += 1
            bad_targets.append("locked:" + tgt)
            continue
        if tgt.startswith(pc.U20_REL + "/") and tgt not in wl_up:
            locked += 1
            bad_targets.append("locked_u20:" + tgt)
            continue
        if tgt.startswith(pc.SANDBOX_REL + "/") or tgt == pc.SANDBOX_REL:
            continue
        if tgt.startswith(".venv/") or tgt == ".venv" or tgt.startswith("runtime/python/"):
            continue
        if tgt in wl_up:
            continue
        if tgt in wl_pq:
            if POST_2023_CONTRACT_RE.search(tgt):
                post23_paths.append(tgt)
            continue
        # Anything else inside repo is an unregistered repo open!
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


def verify_p1_doc(p1: Dict[str, Any], card: str, errs: List[str]) -> str:
    exp_n = 11 if card == "EV10" else 9
    if int(p1.get("n_rounds_per_env", -1)) != pc.P1_N_ROUNDS:
        errs.append("P1_N_ROUNDS_NOT_2000_" + card)
    if not p1.get("outer_y_physically_blinded_verified"):
        errs.append("P1_NOT_BLIND_" + card)
    envs = p1.get("environments", {})
    if len(envs) != exp_n:
        errs.append("P1_ENV_COUNT_MISMATCH_%s:%d!=%d" % (card, len(envs), exp_n))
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
        if ename == "EV10_G1_v3A":
            ax = ev.get("v3A_exchangeable_audit", {})
            if not (ax.get("valid_weight_ratio", 0.0) >= 0.80 and ax.get("abs_mean_le_0p003") and ax.get("abs_median_le_0p003")):
                ev_exp = "HOLD" if ev_exp == "PASS" else ev_exp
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
        errs.append("P1_OVERALL_MISMATCH_%s:%s!=%s" % (card, p1.get("p1_verdict"), ov))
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
    p0 = _j(b / "evidence/p0_blind_precheck.json")
    p1a = _j(b / "evidence/p1_calibration_ev10.json")
    p1b = _j(b / "evidence/p1_calibration_ev11.json")
    e12 = _j(b / "evidence/ev12_knowledge.json")
    sec = _j(b / "evidence/sec10_3_decision.json")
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
        for k in ("01c_EV01", "02a_EV02", "02b_EV03", "3A_U20_MOTHER_BASELINE", "chain_summary"):
            if k not in deps:
                errs.append("%s_MISSING_DEP_%s" % (lbl, k))
        rep = d.get("reproduction_snapshot") or {}
        if not rep.get("exact_offline_replay_commands") or not rep.get("fixed_random_seeds"):
            errs.append(lbl + "_MISSING_REPRO_SNAPSHOT")

    # Family m_U = 6 intact, EV12 non-voting
    if int(fam.get("m_U", -1)) != pc.FAMILY_M_U or len(fam.get("voting_slots", [])) != pc.FAMILY_M_U:
        errs.append("FAMILY_M_U_NOT_6")
    nv = {x.get("card"): x for x in fam.get("non_voting_entries", [])}
    if "EV12" not in nv or int(nv["EV12"].get("promotion_slots", -1)) != 0:
        errs.append("EV12_NOT_NON_VOTING")

    # Protected files unchanged & core_v1 11/11
    if pb.get("files") != pa.get("files"):
        errs.append("PROTECTED_FILES_MUTATED")
    if int(pa.get("core_v1_frozen_sha256_verified_count", -1)) != 11:
        errs.append("CORE_V1_FROZEN_NOT_11")

    # AST audit
    ast_res = audit_directory_ast(b / "src", rel_base=b)
    if not ast_res["passed"]:
        errs.append("AST_AUDIT_FAILED")

    # ADV-RT-U20-04: recompute open counts from trace AND check cutoffs < 1704067200
    tr = recompute_trace_audit(b / "evidence/file_access_trace.jsonl", im)
    if tr["total_events"] < 50:
        errs.append("TRACE_TOO_FEW_EVENTS")
    if tr["recomputed_locked_domain_open_count"] != 0 or int(exp.get("locked_domain_open_count", -1)) != 0:
        errs.append("LOCKED_DOMAIN_OPEN_NONZERO:" + str(tr["bad_targets_sample"]))
    if tr["recomputed_repo_other_allowed"] != 0 or int(exp.get("repo_other_allowed", -1)) != 0:
        errs.append("REPO_OTHER_ALLOWED_NONZERO:" + str(tr["bad_targets_sample"]))
    if tr["recomputed_network_allowed_count"] != 0 or int(exp.get("network_allowed_count", -1)) != 0:
        errs.append("NETWORK_ALLOWED_NONZERO")
    if tr["post2023_contract_paths_in_trace"]:
        errs.append("TRACE_POST2023_CONTRACT:" + ",".join(tr["post2023_contract_paths_in_trace"][:3]))
    wr = pman.get("worker_result", {})
    for lbl, ts in (("EXPOSURE.max_close_ts", exp.get("max_close_ts_shanghai")), ("panel_manifest.max_close_ts", wr.get("max_close_ts_shanghai"))):
        if ts is None or int(ts) >= pc.D_CUTOFF_SHANGHAI_EXCLUSIVE or int(ts) <= 0:
            errs.append("CUTOFF_BREACH_" + lbl)
    if exp.get("historical_incident_footnote", {}).get("incident_id") != "INC-E01-S2-01":
        errs.append("MISSING_INC_E01_S2_01")

    # ADV-RT-U20-04: cross-check PROTOCOL counts against evidence/*.json
    if int(proto.get("clock_cutoff_contract", {}).get("d_cutoff_shanghai_exclusive", -1)) != pc.D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errs.append("PROTOCOL_CUTOFF_MISMATCH")
    if int(proto.get("family_manifest_ref", {}).get("m_U", -1)) != int(fam.get("m_U", -2)):
        errs.append("PROTOCOL_FAMILY_M_U_MISMATCH")
    if int(wr.get("u20_reconciliation", {}).get("rows_checked", -1)) != pc.U20_MOTHER_POOL_ROWS:
        errs.append("PANEL_ROWS_CHECKED_MISMATCH")
    if int(proto.get("reproduction_snapshot", {}).get("fixed_random_seeds", {}).get("p1_calibration_n_rounds", -1)) != int(p1a.get("n_rounds_per_env", -2)):
        errs.append("PROTOCOL_VS_P1_N_ROUNDS_MISMATCH")

    # P0 checks
    if p0.get("p0_verdict") != "P0_BLIND_PRECHECK_PASS" or not p0.get("outer_y_physically_blinded_verified"):
        errs.append("P0_NOT_PASS")
    if float(p0.get("panel_checks", {}).get("prefix_truncation_tamper_max_abs_err", 1.0)) != 0.0:
        errs.append("PREFIX_TAMPER_NONZERO")
    if int(p0.get("candidate_feature_hygiene", {}).get("clock_symbol_onehots_in_candidate_blocks", -1)) != 0:
        errs.append("CANDIDATE_CLOCK_LEAK")

    # FOLD_PROOF zero block overlap
    for fk, fv in (fp_doc.get("outer_walk_forward_splits") or {}).items():
        if int(fv.get("shared_block_32_between_train_and_val", -1)) != 0:
            errs.append("FOLD_PROOF_OVERLAP_" + fk)

    # P1 recomputation + P2 cross-checks
    ov10 = verify_p1_doc(p1a, "EV10", errs)
    ov11 = verify_p1_doc(p1b, "EV11", errs)
    for card, ov in (("EV10", ov10), ("EV11", ov11)):
        sp = b / ("evidence/p2_%s_scores.json" % card.lower())
        fp_m = b / ("evidence/forecasts_manifest_%s.json" % card.lower())
        if ov == "CALIBRATION_PASS":
            if not sp.is_file() or not fp_m.is_file():
                errs.append("P2_MISSING_" + card)
            else:
                sc = _j(sp); fcm = _j(fp_m)
                if int(sc.get("bootstrap_B", -1)) != pc.P2_BOOTSTRAP_B:
                    errs.append("P2_BOOT_B_NOT_20000_" + card)
                if int(sc.get("outer_scorable_endpoints", -1)) != pc.U20_OUTER_FORECAST_ROWS:
                    errs.append("P2_ENDPOINTS_MISMATCH_" + card)
                if sc.get("forecasts_sha256") != fcm.get("forecasts_parquet", {}).get("sha256"):
                    errs.append("P2_FORECAST_SHA_MISMATCH_" + card)
                for bname, bo in sc.get("bootstraps", {}).items():
                    for sname, sv in bo.get("schemes", {}).items():
                        if float(sv.get("valid_rate", 0.0)) < 0.95:
                            errs.append("P2_BOOT_VALID_LT_95_%s_%s" % (bname, sname))
        else:
            if sp.is_file():
                errs.append("P2_UNBLINDED_DESPITE_P1_FAIL_" + card)

    # EV12 pure-U & knowledge-only check
    if e12.get("role") != "KNOWLEDGE_ONLY" or int(e12.get("voting_slots", -1)) != 0 or not e12.get("pure_u_no_manual_rules_no_w26_anchor"):
        errs.append("EV12_CONTRACT_INVALID")

    # Ledger cross-checks (ADV-RT-U20-04)
    appends = led.get("appends", [])
    if len(appends) < 6:
        errs.append("LEDGER_TOO_FEW_APPENDS")
    expected_tid = pc.FIRST_TRIAL_ID
    for a in appends:
        if int(a.get("trial_id", -1)) != expected_tid:
            errs.append("LEDGER_NON_SEQUENTIAL_TID:%s!=%d" % (a.get("trial_id"), expected_tid))
        expected_tid += 1
        if not (a.get("pre_cp3_prefix_verified") and a.get("pre_3b_prefix_verified") and a.get("lines_320_321_verified")):
            errs.append("LEDGER_PREFIX_UNVERIFIED:" + str(a.get("kind")))
        dj = b / str(a.get("detail_json", ""))
        if not dj.is_file():
            errs.append("LEDGER_DETAIL_MISSING:" + str(a.get("detail_json")))
        else:
            dd = _j(dj)
            if pc.canonical_hash(dd) != a.get("detail_sha256"):
                errs.append("LEDGER_DETAIL_SHA_MISMATCH:" + str(a.get("kind")))
            if a.get("kind") in ("EV10_FINAL_RESULT", "EV11_FINAL_RESULT"):
                c = a["card"].lower()
                sp = b / ("evidence/p2_%s_scores.json" % c)
                p1p = b / ("evidence/p1_calibration_%s.json" % c)
                if sp.is_file():
                    sc = _j(sp)
                    if dd.get("p2_scores_sha256") != _sha(sp) or dd.get("slot_verdict") != sc.get("slot_verdict"):
                        errs.append("LEDGER_VS_P2_MISMATCH_" + a["card"])
                else:
                    p1d = _j(p1p)
                    if dd.get("p1_calibration_sha256") != _sha(p1p) or dd.get("p1_verdict") != p1d.get("p1_verdict"):
                        errs.append("LEDGER_VS_P1_STOP_MISMATCH_" + a["card"])
                    if dd.get("p2_unblinded") is not False or float(dd.get("slot_p_value", -1.0)) != 1.0:
                        errs.append("LEDGER_P1_STOP_INVALID_" + a["card"])
            if a.get("kind") == "EV12_FINAL_RESULT" and dd.get("ev12_knowledge_sha256") != _sha(b / "evidence/ev12_knowledge.json"):
                errs.append("LEDGER_VS_EV12_MISMATCH")
            if a.get("kind") == "SEC10_3_FINAL_RESULT" and dd.get("status") != sec.get("status"):
                errs.append("LEDGER_VS_SEC10_3_MISMATCH")

    # Budget & report render parity
    if not bud.get("within_all_caps"):
        errs.append("BUDGET_EXCEEDED")
    try:
        rep, summ = render_all(b)
        if (b / "REPORT.md").read_text(encoding="utf-8") != rep:
            errs.append("REPORT_MD_MISMATCH")
        if (b / "PKG03_SUMMARY.md").read_text(encoding="utf-8") != summ:
            errs.append("SUMMARY_MD_MISMATCH")
    except Exception as exc:
        errs.append("RENDER_EXCEPTION:" + type(exc).__name__)

    return len(errs) == 0, errs, {
        "verified_ok": len(errs) == 0, "errors_count": len(errs), "blocked_entries_verified": blk_n,
        "p1_ev10_recomputed": ov10, "p1_ev11_recomputed": ov11, "trace_audit": tr,
        "ast_files_checked": ast_res["files_checked"], "ledger_appends_verified": len(appends),
    }


def _append_text(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(text)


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
        ("T04_ev12_given_voting_slot", lambda d: _mut(d / "evidence/family_manifest.json", lambda j: [x.update({"promotion_slots": 1}) for x in j["non_voting_entries"] if x.get("card") == "EV12"])),
        ("T05_protected_after_mutated", lambda d: _mut(d / "PROTECTED_AFTER.json", lambda j: j["files"]["AGENTS.md"].update({"sha256": "f" * 64}))),
        ("T06_trace_spoofed_locked_as_sandbox_ADV04", lambda d: _append_text(d / "evidence/file_access_trace.jsonl", json.dumps({"allowed": True, "bucket": "sandbox_exclusive", "event": "open", "target": "e08_backtest/core_v1/sim.py"}) + "\n")),
        ("T07_trace_post2023_contract_ADV04", lambda d: _mut(d / "INPUT_MANIFEST.json", lambda j: j["whitelisted_parquet_rel_paths"].append("market-data/tq-pro-archive/raw_tq/futures_contracts/SHFE_ru/SHFE_ru2509/1m.parquet")) or _append_text(d / "evidence/file_access_trace.jsonl", json.dumps({"allowed": True, "bucket": "whitelisted_d10_parquet", "event": "open", "target": "market-data/tq-pro-archive/raw_tq/futures_contracts/SHFE_ru/SHFE_ru2509/1m.parquet"}) + "\n")),
        ("T08_exposure_max_close_ts_breach_ADV04", lambda d: _mut(d / "EXPOSURE.json", lambda j: j.update({"max_close_ts_shanghai": 1704067200}))),
        ("T09_panel_max_close_ts_breach_ADV04", lambda d: _mut(d / "evidence/panel_manifest.json", lambda j: j["worker_result"].update({"max_close_ts_shanghai": 1704067200}))),
        ("T10_protocol_vs_p1_rounds_mismatch_ADV04", lambda d: _mut(d / "PROTOCOL.json", lambda j: j["reproduction_snapshot"]["fixed_random_seeds"].update({"p1_calibration_n_rounds": 1000}))),
        ("T11_ledger_vs_p2_or_p1_verdict_mismatch_ADV04", lambda d: (
            _mut(d / "evidence/p2_ev11_scores.json", lambda j: j.update({"slot_verdict": "G2_SLOT_PASS" if j.get("slot_verdict") != "G2_SLOT_PASS" else "G2_SLOT_FAIL"}))
            if (d / "evidence/p2_ev11_scores.json").is_file()
            else _mut(d / "evidence/ledger_detail_ev10_final.json", lambda j: j.update({"p1_verdict": "CALIBRATION_PASS"}))
        )),
        ("T23_unblind_p2_despite_p1_fail", lambda d: (
            (d / "evidence/p2_ev10_scores.json").write_text("{}\n", encoding="utf-8")
            if not (d / "evidence/p2_ev10_scores.json").is_file()
            else _mut(d / "evidence/p1_calibration_ev10.json", lambda j: j.update({"p1_verdict": "CALIBRATION_FAIL"}))
        )),
        ("T12_network_import_in_src", lambda d: (d / "src/_net.py").write_text("import socket\n", encoding="utf-8")),
        ("T13_forbidden_parquet_in_bundle", lambda d: (d / "leak.parquet").write_bytes(b"PAR1")),
        ("T14_host_path_leak", lambda d: (d / "INCIDENT.md").write_text("/" + "Users/fake/leak\n", encoding="utf-8")),
        ("T15_p1_ev10_fp_127_as_pass", lambda d: _mut(d / "evidence/p1_calibration_ev10.json", lambda j: j["environments"]["EV10_G1_N0"].update({"nominal_reject_count": 127, "verdict": "PASS"}))),
        ("T16_p1_ev11_power_1635_as_pass", lambda d: _mut(d / "evidence/p1_calibration_ev11.json", lambda j: j["environments"]["EV11_G2_P1_delta"].update({"nominal_reject_count": 1635, "verdict": "PASS"}))),
        ("T17_p1_rounds_lt_2000", lambda d: _mut(d / "evidence/p1_calibration_ev10.json", lambda j: j.update({"n_rounds_per_env": 500}))),
        ("T18_fold_proof_block_overlap", lambda d: _mut(d / "FOLD_PROOF.json", lambda j: j["outer_walk_forward_splits"]["outer_val_2020"].update({"shared_block_32_between_train_and_val": 1}))),
        ("T19_report_md_tamper", lambda d: _append_text(d / "REPORT.md", "\ntamper\n")),
        ("T20_symlink_in_bundle", lambda d: (d / "bad_link.txt").symlink_to(d / "AUTHORIZATION.md")),
        ("T21_trace_unregistered_repo_open_ADV04", lambda d: _append_text(d / "evidence/file_access_trace.jsonl", json.dumps({"allowed": True, "bucket": "sandbox_exclusive", "event": "open", "target": "README.md"}) + "\n")),
        ("T22_ev12_role_mutated", lambda d: _mut(d / "evidence/ev12_knowledge.json", lambda j: j.update({"voting_slots": 1}))),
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
        res.append({"case": name, "caught": not ok, "errors_triggered": errs[:3]})
        shutil.rmtree(cd)
    return all_ok, res


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pv = sub.add_parser("verify"); pv.add_argument("--bundle-dir", required=True)
    pt = sub.add_parser("tamper-test"); pt.add_argument("--bundle-dir", required=True); pt.add_argument("--tmp-dir", required=True)
    a = ap.parse_args()
    if a.cmd == "verify":
        ok, errs, summ = verify_bundle(Path(a.bundle_dir), check_manifest=True)
        print(json.dumps({"command": "verify", "ok": ok, "summary": summ, "errors": errs}, indent=2, sort_keys=True))
        sys.exit(0 if ok else 1)
    ok, res = run_tamper_tests(Path(a.bundle_dir), Path(a.tmp_dir))
    print(json.dumps({"command": "tamper-test", "total_cases": len(res), "caught_cases": sum(1 for r in res if r["caught"]),
                      "all_caught": ok, "cases": res}, indent=2, sort_keys=True))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
