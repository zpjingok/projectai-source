"""Pure Python 3.9.6 standard-library offline verifier & 24-case tamper-test harness for `EV21_REVIEW.zip`.

Enforces ALL redteam-x20 & prior advisories upfront:
  - ADV-RT-X20-01: ZERO literal `%%` or unformatted `%s/%d/%f/%r` in `REPORT.md` / `EV21_SUMMARY.md`.
  - ADV-RT-X20-02: Byte-exact report & summary re-render from live JSON evidence.
  - ADV-RT-X20-03: P1 informational sanity env `target_delta` harmonized with P0 calibration.
  - ADV-RT-X20-04: Static `is_static_locked_repo_rel()` blocks `runs/` & `e08_backtest/` + AST audit.
  - ADV-RT-X20-05: Asserts `m_action == 12 == len(slots) == holm_action_family["m"]`.
  - ADV-CP2-GEM-02: EVERY entry in EVERY `blocked_*` list starts with `BLOCKED_`.
  - ADV-RT-PKG03-02/03: Exact `trace_total_events == len(file_access_trace.jsonl) == stage_sum`,
    `max_close_ts < 1704067200`, `P0` bisection `>= 64` rounds + `128`-round confirm.
  - ADV-RT-EV16-01/02/03: `historical_partial_snapshots` namespace, `Bootstrap SE` vs `Analytic Cluster SE` distinction.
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

from core_v2.guards import (  # noqa: E402
    SEALED_SANDBOX_PREFIXES,
    audit_directory_ast,
    forbidden_token_hit,
    is_static_locked_repo_rel,
)
import ev21_core as ec  # noqa: E402
from render_report import UNFORMATTED_SPEC_RE, render_all  # noqa: E402

FORBIDDEN_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
HOST_LEAK_RE = re.compile(r"/Users/[^/\s]+|\\\\Users\\\\")
LOCKED_PREFIXES = (
    "e08_backtest/", "quant_lib/", "live_monitor/", "runs/", "strategy-research-v2/", "research-ui/",
    "work/evo_ev02_02a_core_v2_v1/", "work/evo_ev03_02b_fill_bridge_v1/",
)
REQUIRED_FILES = (
    "AUTHORIZATION.md", "PROTOCOL.json", "INPUT_MANIFEST.json", "EXPOSURE.json", "FOLD_PROOF.json",
    "BUDGET.json", "ATTEMPT_LEDGER.jsonl", "INCIDENT.md", "CHANGELOG.md", "NOT_APPLICABLE.md",
    "PROTECTED_BEFORE.json", "PROTECTED_AFTER.json", "PROTECTED_RECONCILE.json", "commands.txt",
    "REPORT.md", "EV21_SUMMARY.md", "ARTIFACT_MANIFEST.json",
    "evidence/action_family_manifest.json", "evidence/panel_manifest.json",
    "evidence/p0_blind_precheck.json", "evidence/p1_calibration_ev21.json",
    "evidence/ev21_tables.json", "evidence/ev21_final_decision.json",
    "evidence/ledger_appends.json", "evidence/file_access_trace.jsonl",
)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _is_sha64(val: Any) -> bool:
    return isinstance(val, str) and len(val) == 64 and all(c in "0123456789abcdef" for c in val)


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
    wl_ro = set(im.get("whitelisted_readonly_metadata_rel_paths", []))
    wl_all = wl_pq | wl_ro
    lines = [ln for ln in trace_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    locked = 0
    repo_other = 0
    net_allow = 0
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
        if any(tgt.startswith(sp) for sp in SEALED_SANDBOX_PREFIXES) and tgt not in wl_all:
            locked += 1
            bad_targets.append("locked_sealed:" + tgt)
            continue
        if tgt.startswith(ec.SANDBOX_REL + "/") or tgt == ec.SANDBOX_REL:
            continue
        if tgt.startswith(".venv/") or tgt == ".venv" or tgt.startswith("runtime/python/"):
            continue
        if tgt in wl_all:
            continue
        repo_other += 1
        bad_targets.append("repo_other:" + tgt)
    return {
        "total_events": len(lines),
        "recomputed_locked_domain_open_count": locked,
        "recomputed_repo_other_allowed": repo_other,
        "recomputed_network_allowed_count": net_allow,
        "bad_targets_sample": bad_targets[:5],
    }


def collect_stage_audit_sum(b: Path) -> Tuple[int, Dict[str, int]]:
    ev = b / "evidence"
    stages: Dict[str, int] = {}
    for name, fname in (
        ("build_panel", "panel_manifest.json"),
        ("p0_precheck", "p0_blind_precheck.json"),
        ("p1_calibration", "p1_calibration_ev21.json"),
        ("finalize_ev21", "ev21_final_decision.json"),
    ):
        stages[name] = int(_j(ev / fname).get("audit_summary", {}).get("total_logged_events", -1))
    return sum(stages.values()), stages


def verify_bundle(bundle_dir: Path, allow_local_d_only: bool = False) -> Dict[str, Any]:
    b = bundle_dir.resolve()
    errs: List[str] = []

    # 1. Required files, no forbidden binaries, no symlinks, no host-path leaks
    for rel in REQUIRED_FILES:
        if not (b / rel).is_file():
            errs.append("MISSING_REQUIRED_FILE:" + rel)
    for p in sorted(b.rglob("*")):
        if "__pycache__" in p.parts:
            continue
        rel = p.relative_to(b).as_posix()
        if allow_local_d_only and (rel.startswith("d_only_local/") or rel.startswith("evidence/trace_parts/") or rel == "EV21_REVIEW.zip"):
            continue
        if p.is_symlink():
            errs.append("SYMLINK_FORBIDDEN:" + rel)
        if p.is_file():
            if any(rel.lower().endswith(ext) for ext in FORBIDDEN_EXTS):
                errs.append("BINARY_OR_FORBIDDEN_EXT:" + rel)
            if rel.endswith((".json", ".jsonl", ".md", ".txt")) and rel != "ARTIFACT_MANIFEST.json":
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if HOST_LEAK_RE.search(txt):
                    errs.append("HOST_PATH_LEAK:" + rel)
    if errs:
        return {"ok": False, "error_count": len(errs), "errors": errs}

    # 2. ARTIFACT_MANIFEST exact SHA-256 & byte-size check
    am = _j(b / "ARTIFACT_MANIFEST.json")
    for item in am.get("files", []):
        rel = str(item["path"])
        fp = b / rel
        if not fp.is_file():
            errs.append("MANIFEST_MISSING_FILE:" + rel)
            continue
        if _sha(fp) != item["sha256"]:
            errs.append("MANIFEST_SHA_MISMATCH:" + rel)
        if fp.stat().st_size != int(item["size_bytes"]):
            errs.append("MANIFEST_SIZE_MISMATCH:" + rel)

    # 3. AST static audit across src/ & tests/ + ADV-RT-X20-04 static guard check
    ast_src = audit_directory_ast(b / "src")
    ast_tst = audit_directory_ast(b / "tests")
    if not ast_src["passed"]:
        errs.append("AST_VIOLATION_SRC:" + json.dumps(ast_src["violations"][:3]))
    if not ast_tst["passed"]:
        errs.append("AST_VIOLATION_TESTS:" + json.dumps(ast_tst["violations"][:3]))
    if not (is_static_locked_repo_rel("runs/evolution_ledger.jsonl") and is_static_locked_repo_rel("e08_backtest/core_v1/sim.py")):
        errs.append("ADV_RT_X20_04_STATIC_LOCK_MISSING")

    ev = b / "evidence"
    proto = _j(b / "PROTOCOL.json")
    im = _j(b / "INPUT_MANIFEST.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    fold = _j(b / "FOLD_PROOF.json")
    pb = _j(b / "PROTECTED_BEFORE.json")
    pa = _j(b / "PROTECTED_AFTER.json")
    pr = _j(b / "PROTECTED_RECONCILE.json")
    af = _j(ev / "action_family_manifest.json")
    pan = _j(ev / "panel_manifest.json")
    p0 = _j(ev / "p0_blind_precheck.json")
    p1 = _j(ev / "p1_calibration_ev21.json")
    tabs = _j(ev / "ev21_tables.json")
    fd = _j(ev / "ev21_final_decision.json")
    led = _j(ev / "ledger_appends.json")

    # 4. ADV-CP2-GEM-02: BLOCKED_ prefix on every blocked_* item
    blocked_checked = 0
    for lbl, obj in (
        ("PROTOCOL", proto), ("INPUT_MANIFEST", im), ("ACTION_FAMILY", af), ("FINAL_DECISION", fd),
    ):
        blocked_checked += _check_blocked(obj, lbl, errs)
    if blocked_checked < 15:
        errs.append("TOO_FEW_BLOCKED_ENTRIES_CHECKED:%d" % blocked_checked)

    # 5. Upstream dependency chain, reproduction_snapshot, and INC-E01-S2-01 in BOTH PROTOCOL & INPUT_MANIFEST
    for lbl, obj in (("PROTOCOL", proto), ("INPUT_MANIFEST", im)):
        if "upstream_work_order_dependencies" not in obj or "reproduction_snapshot" not in obj:
            errs.append("MISSING_UPSTREAM_OR_REPRO_SNAPSHOT:" + lbl)
        if obj.get("historical_incident_footnote", {}).get("incident_id") != "INC-E01-S2-01":
            errs.append("MISSING_INC_E01_S2_01_FOOTNOTE:" + lbl)

    # 6. Trace recomputation + ADV-RT-PKG03-02 + ADV-RT-EV16-01
    tr = recompute_trace_audit(ev / "file_access_trace.jsonl", im)
    stage_sum, stage_map = collect_stage_audit_sum(b)
    if tr["recomputed_locked_domain_open_count"] != 0:
        errs.append("LOCKED_DOMAIN_OPEN_DETECTED:%d" % tr["recomputed_locked_domain_open_count"])
    if tr["recomputed_repo_other_allowed"] != 0:
        errs.append("REPO_OTHER_OPEN_DETECTED:%d" % tr["recomputed_repo_other_allowed"])
    if tr["recomputed_network_allowed_count"] != 0:
        errs.append("NETWORK_OPEN_DETECTED:%d" % tr["recomputed_network_allowed_count"])
    if tr["total_events"] != int(exp.get("trace_total_events", -1)):
        errs.append("TRACE_COUNT_VS_EXPOSURE_MISMATCH:%d!=%s" % (tr["total_events"], exp.get("trace_total_events")))
    if stage_sum != tr["total_events"]:
        errs.append("ADV_RT_EV16_01_STAGE_SUM_MISMATCH:%d!=%d" % (stage_sum, tr["total_events"]))
    if int(exp.get("max_close_ts_shanghai", ec.D_CUTOFF_SHANGHAI_EXCLUSIVE)) >= ec.D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errs.append("EXPOSURE_CUTOFF_BREACH")
    if int(pan["cutoff_and_hygiene"]["max_t0_close_ts_shanghai"]) >= ec.D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errs.append("PANEL_CUTOFF_BREACH")

    # 7. ADV-RT-X20-05 & Action Family m_action == 12 == len(slots) == holm["m"] + ceiling lock
    slots = af.get("slots", [])
    if int(af.get("m_action", -1)) != 12 or len(slots) != 12:
        errs.append("ADV_RT_X20_05_M_ACTION_NE_12")
    holm_af = af.get("holm_action_family", {})
    if int(holm_af.get("m", -1)) != 12:
        errs.append("ADV_RT_X20_05_HOLM_M_NE_12")
    p_map = {str(s["card"]): float(s["p_value"]) for s in slots}
    recomp_holm = ec.holm_stepdown(p_map, alpha=ec.ALPHA_FAMILY)
    if int(recomp_holm["n_rejected"]) != int(holm_af.get("n_rejected", -1)):
        errs.append("ACTION_FAMILY_HOLM_REJECT_MISMATCH")
    for card, rslot in recomp_holm["slots"].items():
        orig = holm_af.get("slots", {}).get(card, {})
        if abs(float(orig.get("p", -1)) - rslot["p"]) > 1e-12 or bool(orig.get("holm_reject")) != rslot["holm_reject"]:
            errs.append("ACTION_FAMILY_HOLM_SLOT_MISMATCH:" + card)
    if af.get("ceiling_lock") != ec.INHERITED_4D_CEILING or af.get("route_d_production_promotion_claimed") is not False:
        errs.append("ACTION_FAMILY_CEILING_BREACH")
    if "historical_partial_snapshots" not in af:
        errs.append("ADV_RT_EV16_02_MISSING_HISTORICAL_PARTIAL_SNAPSHOTS")

    # 8. P0 ADV-RT-PKG03-03 bisection >= 64 rounds + 128 confirm + outer blind
    cals = p0.get("bisection_calibrations", {})
    for cname in ("EV21_G4_P1_delta", "EV21_G4_P1_2delta", "EV21_G4_P1_mde_sanity"):
        c = cals.get(cname, {})
        if int(c.get("bisection_rounds_per_iter", 0)) < 64:
            errs.append("ADV_RT_PKG03_03_BISECTION_ROUNDS_LT_64:" + cname)
        if int(c.get("confirm_rounds", 0)) < 128:
            errs.append("ADV_RT_PKG03_03_CONFIRM_ROUNDS_LT_128:" + cname)
    if p0.get("outer_2020_2023_unblinded") is not False:
        errs.append("P0_OUTER_UNBLINDED_VIOLATION")

    # 9. Dual P1 exact Wilson recomputation (Suite 1 Sequential + Suite 2 G4 N3_v3) + ADV-RT-X20-03
    s1 = p1.get("suite_1_sequential_false_exit", {})
    s1_envs = s1.get("environments", {})
    if len(s1_envs) != 4:
        errs.append("P1_SUITE1_ENV_COUNT_NE_4")
    s1_p = s1_h = s1_f = 0
    for ename, e in s1_envs.items():
        if int(e.get("n_rounds", 0)) != ec.P1_N_ROUNDS:
            errs.append("P1_S1_N_NE_2000:" + ename)
        kh = int(e["hit_count"])
        rg = ec.evaluate_fp_gate_2000(kh, ec.P1_N_ROUNDS) if e["env_kind"] == "SEQ_NULL" else ec.evaluate_power_gate_2000(kh, ec.P1_N_ROUNDS)
        if e.get("verdict") != rg["verdict"] or e.get("binding_gate", {}).get("verdict") != rg["verdict"]:
            errs.append("P1_S1_WILSON_VERDICT_MISMATCH:" + ename)
        if rg["verdict"] == "PASS":
            s1_p += 1
        elif rg["verdict"] == "HOLD":
            s1_h += 1
        else:
            s1_f += 1
    exp_s1_v = "CALIBRATION_FAIL" if s1_f > 0 else ("CALIBRATION_HOLD" if s1_h > 0 else "CALIBRATION_PASS")
    if s1.get("suite_verdict") != exp_s1_v:
        errs.append("P1_S1_VERDICT_MISMATCH")

    s2 = p1.get("suite_2_g4_control_n3_v3", {})
    s2_envs = s2.get("environments", {})
    if len(s2_envs) != 11:
        errs.append("P1_SUITE2_ENV_COUNT_NE_11")
    # ADV-RT-X20-03: verify MDE sanity target_delta harmonized with P0!
    p0_mde_t = float(cals.get("EV21_G4_P1_mde_sanity", {}).get("target_delta", -1.0))
    p1_mde_t = float(s2_envs.get("EV21_G4_P1_mde_sanity", {}).get("target_delta", -2.0))
    if abs(p0_mde_t - p1_mde_t) > 1e-12:
        errs.append("ADV_RT_X20_03_MDE_SANITY_TARGET_MISMATCH")
    s2_p = s2_h = s2_f = 0
    for ename, e in s2_envs.items():
        if int(e.get("n_rounds", 0)) != ec.P1_N_ROUNDS:
            errs.append("P1_S2_N_NE_2000:" + ename)
        km = int(e["reject_m12_count"])
        rg = ec.evaluate_fp_gate_2000(km, ec.P1_N_ROUNDS) if e["env_kind"] in ("NULL", "NEG_CTRL") else ec.evaluate_power_gate_2000(km, ec.P1_N_ROUNDS)
        if e.get("verdict") != rg["verdict"] or e.get("binding_gate", {}).get("verdict") != rg["verdict"]:
            errs.append("P1_S2_WILSON_VERDICT_MISMATCH:" + ename)
        if bool(e.get("binding_for_p1_verdict")):
            if rg["verdict"] == "PASS":
                s2_p += 1
            elif rg["verdict"] == "HOLD":
                s2_h += 1
            else:
                s2_f += 1
    exp_s2_v = "CALIBRATION_FAIL" if s2_f > 0 else ("CALIBRATION_HOLD" if s2_h > 0 else "CALIBRATION_PASS")
    if s2.get("suite_verdict") != exp_s2_v:
        errs.append("P1_S2_VERDICT_MISMATCH")
    exp_overall = "CALIBRATION_FAIL" if (exp_s1_v == "CALIBRATION_FAIL" or exp_s2_v == "CALIBRATION_FAIL") else (
        "CALIBRATION_HOLD" if (exp_s1_v == "CALIBRATION_HOLD" or exp_s2_v == "CALIBRATION_HOLD") else "CALIBRATION_PASS"
    )
    if p1.get("overall_verdict") != exp_overall:
        errs.append("P1_OVERALL_VERDICT_MISMATCH")
    if bool(p1.get("p2_unblinding_authorized")) != (exp_overall == "CALIBRATION_PASS"):
        errs.append("P1_P2_AUTH_MISMATCH")

    # 10. Hard P1 Stop Lock, Ceiling Inheritance, 6+1 Tables, and per-item gates
    if exp_overall != "CALIBRATION_PASS":
        if fd.get("outer_2020_2023_unblinded") is not False or fd.get("p2_unblinding_authorized") is not False:
            errs.append("P1_STOP_OUTER_UNBLIND_BREACH")
        for tname in ("hold_pairs", "live_prefix_replay", "kappa_selection", "first_alarm_null", "exit_reason", "winner_retention", "sec10_7_efficiency"):
            if tabs.get(tname, {}).get("outer_2020_2023") != "LOCKED_BY_P1_STOP":
                errs.append("TABLE_OUTER_NOT_LOCKED_BY_P1_STOP:" + tname)
    if fd.get("highest_legal_verdict_ceiling") != ec.INHERITED_4D_CEILING or fd.get("route_d_production_promotion_claimed") is not False:
        errs.append("FINAL_DECISION_CEILING_BREACH")
    if fold.get("outer_2020_2023_unblinded") != fd.get("outer_2020_2023_unblinded"):
        errs.append("FOLD_PROOF_UNBLIND_MISMATCH")
    gates = fd.get("per_item_gate_checks", [])
    if len(gates) < 8:
        errs.append("FINAL_GATE_COUNT_LT_8")
    for gi, gitem in enumerate(gates):
        if gitem.get("passed") is not True:
            errs.append("ADV_RT_EV30_02_INNER_GATE_FAIL:%s" % gitem.get("gate_id", str(gi)))

    # 11. Ledger appends (429, 430, 431, 432) + Protected BEFORE/AFTER + Budget
    appends = led.get("appends", [])
    if len(appends) != 4 or [int(a["trial_id"]) for a in appends] != [429, 430, 431, 432]:
        errs.append("LEDGER_APPENDS_TRIAL_IDS_MISMATCH")
    if [a.get("kind") for a in appends] != [
        "EV21_PRE_REGISTERED", "EV21_FINAL_RESULT",
        "SEC10_6_3_4_DEFERRED_PRE_REGISTERED", "SEC10_6_3_4_DEFERRED_FINAL_RESULT",
    ]:
        errs.append("LEDGER_APPENDS_KINDS_MISMATCH")
    for a in appends:
        if not (a.get("pre_cp3_prefix_verified") and a.get("pre_4a_prefix_verified") and a.get("pre_4c_prefix_verified") and a.get("pre_4d_prefix_verified")):
            errs.append("LEDGER_PREFIX_VERIFICATION_FALSE")
    # Protected BEFORE/AFTER check (allow ONLY documented external workspace AGENTS.md edit with 0 trace opens)
    ext_list = list(pr.get("external_workspace_edits_verified_zero_builder_access", []))
    if set(ext_list) - {"AGENTS.md"}:
        errs.append("UNEXPECTED_EXTERNAL_EDIT_ALLOWLIST")
    fb = pb.get("files", {})
    fa = pa.get("files", {})
    mutated = [k for k in set(fb.keys()) | set(fa.keys()) if fb.get(k) != fa.get(k) and k not in ext_list]
    if mutated or not pr.get("non_external_protected_files_identical"):
        errs.append("PROTECTED_FILES_MUTATED:" + ",".join(sorted(mutated)[:5]))
    if "AGENTS.md" in ext_list:
        trace_txt = (ev / "file_access_trace.jsonl").read_text(encoding="utf-8")
        if '"AGENTS.md"' in trace_txt:
            errs.append("BUILDER_TOUCHED_AGENTS_MD")
    if int(pa.get("core_v1_frozen_sha256_verified_count", 0)) != 11 or int(pa.get("core_v1_frozen_sha256_total_count", 0)) != 11:
        errs.append("CORE_V1_FROZEN_SHA_NE_11_11")
    if pa.get("evolution_ledger_append_only", {}).get("pre_4d_337_prefix_sha256_ok") is not True:
        errs.append("PROTECTED_AFTER_PRE_4D_PREFIX_FAIL")
    if not bud.get("within_all_caps"):
        errs.append("BUDGET_CAP_EXCEEDED")

    # 12. ADV-RT-X20-01 & ADV-RT-EV16-03 & byte-exact REPORT / EV21_SUMMARY render match
    rep_txt, sum_txt = render_all(b)
    if (b / "REPORT.md").read_text(encoding="utf-8") != rep_txt:
        errs.append("REPORT_RENDER_MISMATCH")
    if (b / "EV21_SUMMARY.md").read_text(encoding="utf-8") != sum_txt:
        errs.append("SUMMARY_RENDER_MISMATCH")
    if UNFORMATTED_SPEC_RE.search(rep_txt) or UNFORMATTED_SPEC_RE.search(sum_txt):
        errs.append("ADV_RT_X20_01_UNFORMATTED_OR_DOUBLE_PCT")
    if ("Bootstrap SE" not in rep_txt) or ("Analytic Cluster SE" not in rep_txt):
        errs.append("ADV_RT_EV16_03_MISSING_SE_DISTINCTION")

    return {
        "ok": len(errs) == 0,
        "error_count": len(errs),
        "errors": errs,
        "trace_events": tr["total_events"],
        "stage_audit_sum": stage_sum,
        "stage_map": stage_map,
        "blocked_entries_checked": blocked_checked,
        "m_action": int(af["m_action"]),
        "p1_suite1_verdict": exp_s1_v,
        "p1_suite2_verdict": exp_s2_v,
        "p1_overall_verdict": exp_overall,
        "ledger_trial_ids": [int(a["trial_id"]) for a in appends],
    }


def _rehash_manifest(b: Path) -> None:
    am_p = b / "ARTIFACT_MANIFEST.json"
    am = _j(am_p)
    for item in am["files"]:
        fp = b / item["path"]
        if fp.is_file():
            item["sha256"] = _sha(fp)
            item["size_bytes"] = fp.stat().st_size
    am_p.write_text(json.dumps(am, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _edit_json(p: Path, fn: Callable[[Dict[str, Any]], None], rehash_root: Path = None) -> None:
    d = _j(p)
    fn(d)
    p.write_text(json.dumps(d, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    if rehash_root is not None:
        _rehash_manifest(rehash_root)


def run_tamper_tests(bundle_dir: Path, tmp_dir: Path) -> Dict[str, Any]:
    src = bundle_dir.resolve()
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    cases: List[Tuple[str, Callable[[Path], None]]] = [
        ("T01_manifest_sha_drift", lambda d: (d / "REPORT.md").write_text((d / "REPORT.md").read_text(encoding="utf-8") + " ", encoding="utf-8")),
        ("T02_forbidden_parquet_injected", lambda d: (d / "evidence/rogue.parquet").write_bytes(b"PAR1")),
        ("T03_host_path_leak", lambda d: (d / "INCIDENT.md").write_text("leak /Users/alice/secret\n", encoding="utf-8")),
        ("T04_adv_cp2_gem_02_missing_blocked_prefix", lambda d: _edit_json(d / "PROTOCOL.json", lambda x: x["blocked_out_of_scope_and_locked_domains"][0].update({"status": "DENIED_NO_PREFIX"}), d)),
        ("T05_trace_locked_domain_open", lambda d: ((d / "evidence/file_access_trace.jsonl").write_text((d / "evidence/file_access_trace.jsonl").read_text(encoding="utf-8") + json.dumps({"allowed": True, "bucket": "whitelisted_d10_parquet", "event": "open", "target": "market-data/OOT_2025/x.parquet"}) + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T06_trace_drop_lines_stage_sum_mismatch", lambda d: ((d / "evidence/file_access_trace.jsonl").write_text("\n".join((d / "evidence/file_access_trace.jsonl").read_text(encoding="utf-8").splitlines()[:-3]) + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T07_cutoff_breach_exposure", lambda d: _edit_json(d / "EXPOSURE.json", lambda x: x.update({"max_close_ts_shanghai": 1704067200}), d)),
        ("T08_adv_rt_x20_05_m_action_shrink", lambda d: _edit_json(d / "evidence/action_family_manifest.json", lambda x: x.update({"m_action": 8}), d)),
        ("T09_adv_rt_x20_05_holm_m_mutate", lambda d: _edit_json(d / "evidence/action_family_manifest.json", lambda x: x["holm_action_family"].update({"m": 1}), d)),
        ("T10_action_family_ceiling_breach", lambda d: _edit_json(d / "evidence/action_family_manifest.json", lambda x: x.update({"route_d_production_promotion_claimed": True}), d)),
        ("T11_adv_rt_ev16_02_missing_hist_snapshots", lambda d: _edit_json(d / "evidence/action_family_manifest.json", lambda x: x.pop("historical_partial_snapshots", None), d)),
        ("T12_adv_rt_pkg03_03_bisection_lt_64", lambda d: _edit_json(d / "evidence/p0_blind_precheck.json", lambda x: x["bisection_calibrations"]["EV21_G4_P1_delta"].update({"bisection_rounds_per_iter": 32}), d)),
        ("T13_adv_rt_pkg03_03_confirm_lt_128", lambda d: _edit_json(d / "evidence/p0_blind_precheck.json", lambda x: x["bisection_calibrations"]["EV21_G4_P1_delta"].update({"confirm_rounds": 64}), d)),
        ("T14_adv_rt_x20_03_mde_target_drift", lambda d: _edit_json(d / "evidence/p1_calibration_ev21.json", lambda x: x["suite_2_g4_control_n3_v3"]["environments"]["EV21_G4_P1_mde_sanity"].update({"target_delta": 0.9999}), d)),
        ("T15_p1_suite1_verdict_spoof", lambda d: _edit_json(d / "evidence/p1_calibration_ev21.json", lambda x: x["suite_1_sequential_false_exit"]["environments"]["EV21_SEQ_N0_zero_drift"].update({"verdict": "FAIL"}), d)),
        ("T16_p1_suite2_wilson_spoof", lambda d: _edit_json(d / "evidence/p1_calibration_ev21.json", lambda x: x["suite_2_g4_control_n3_v3"]["environments"]["EV21_G4_P1_delta"].update({"verdict": "PASS"}), d)),
        ("T17_p1_overall_verdict_spoof_pass", lambda d: _edit_json(d / "evidence/p1_calibration_ev21.json", lambda x: x.update({"overall_verdict": "CALIBRATION_PASS", "p2_unblinding_authorized": True}), d)),
        ("T18_final_decision_outer_unblind_breach", lambda d: _edit_json(d / "evidence/ev21_final_decision.json", lambda x: x.update({"outer_2020_2023_unblinded": True}), d)),
        ("T19_final_decision_ceiling_upgrade_spoof", lambda d: _edit_json(d / "evidence/ev21_final_decision.json", lambda x: x.update({"highest_legal_verdict_ceiling": "ROUTE_D_PRODUCTION_PROMOTED"}), d)),
        ("T20_table_outer_unlock_spoof", lambda d: _edit_json(d / "evidence/ev21_tables.json", lambda x: x["winner_retention"].update({"outer_2020_2023": {"fake": 1}}), d)),
        ("T21_adv_rt_ev30_02_inner_gate_false", lambda d: _edit_json(d / "evidence/ev21_final_decision.json", lambda x: x["per_item_gate_checks"][0].update({"passed": False}), d)),
        ("T22_ledger_trial_id_corrupt", lambda d: _edit_json(d / "evidence/ledger_appends.json", lambda x: x["appends"][0].update({"trial_id": 999}), d)),
        ("T23_protected_core_v1_count_corrupt", lambda d: _edit_json(d / "PROTECTED_AFTER.json", lambda x: x.update({"core_v1_frozen_sha256_verified_count": 10}), d)),
        ("T24_adv_rt_x20_01_double_pct_literal", lambda d: ((d / "REPORT.md").write_text((d / "REPORT.md").read_text(encoding="utf-8") + "\n95%%\n", encoding="utf-8"), _rehash_manifest(d))),
    ]

    results: List[Dict[str, Any]] = []
    caught = 0
    for cid, mutate in cases:
        work_copy = tmp_dir / cid
        shutil.copytree(src, work_copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        mutate(work_copy)
        vr = verify_bundle(work_copy)
        is_caught = not vr["ok"]
        if is_caught:
            caught += 1
        results.append({"case_id": cid, "caught": is_caught, "first_error": (vr["errors"][0] if vr["errors"] else None)})
        shutil.rmtree(work_copy)

    return {
        "total_cases": len(cases),
        "caught_cases": caught,
        "all_caught": caught == len(cases),
        "results": results,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bundle-dir", default=".")
    p_tam = sub.add_parser("tamper-test")
    p_tam.add_argument("--bundle-dir", default=".")
    p_tam.add_argument("--tmp-dir", default="/tmp/ev21_tamper_replay")
    a = ap.parse_args()

    if a.cmd == "verify":
        res = verify_bundle(Path(a.bundle_dir))
        print(json.dumps(res, indent=2, sort_keys=True))
        if not res["ok"]:
            sys.exit(1)
    else:
        res = run_tamper_tests(Path(a.bundle_dir), Path(a.tmp_dir))
        print(json.dumps(res, indent=2, sort_keys=True))
        if not res["all_caught"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
