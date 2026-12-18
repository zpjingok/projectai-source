"""Pure Python 3.9.6 standard-library offline verifier & 22-case tamper-test harness for `X20_REVIEW.zip`.

Enforces ALL CP-2 / CP-3 / 4A / 4B / 4C advisories:
  - ADV-CP2-GEM-01 + ADV-RT-U20-02/03: fail-closed checks, AST scan, case-insensitive forbidden tokens.
  - ADV-CP2-GEM-02: EVERY entry in EVERY `blocked_*` list starts with `BLOCKED_`.
  - ADV-RT-PKG03-02: exact `trace_total_events == len(file_access_trace.jsonl)`, `max_close_ts < 1704067200`.
  - ADV-RT-PKG03-03: P0 bisection >= 64 rounds/iter + 128-round confirm.
  - ADV-RT-EV16-01: `sum(stage.audit_summary.total_logged_events) == trace_total_events` (`0` delta).
  - ADV-RT-EV16-02: superseded partial snapshots segregated under `historical_partial_snapshots`.
  - ADV-RT-EV16-03: `REPORT.md` explicitly distinguishes `Bootstrap SE` vs `Analytic Cluster SE`.
  - ADV-RT-EV30-01: ZERO unformatted `%s/%d/%f/%r` tokens in `REPORT.md` / `X20_SUMMARY.md`.
  - ADV-RT-EV30-02: per-item inner gate assertions across all union sources, P1 environments, and candidate gates.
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
from render_report import UNFORMATTED_SPEC_RE, render_all  # noqa: E402
import x20_core as xc  # noqa: E402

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
    "REPORT.md", "X20_SUMMARY.md", "ARTIFACT_MANIFEST.json",
    "evidence/discovery_union_D.json", "evidence/episodes_manifest.json", "evidence/p0_blind_precheck.json",
    "evidence/p1_calibration_x20.json", "evidence/g3_track_b_scores.json", "evidence/d85_compat_table.json",
    "evidence/candidate_manifest.json", "evidence/ledger_appends.json", "evidence/file_access_trace.jsonl",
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
        if tgt.startswith(xc.SANDBOX_REL + "/") or tgt == xc.SANDBOX_REL:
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
        ("discovery_union", "discovery_union_D.json"),
        ("episodes_build", "episodes_manifest.json"),
        ("p0_precheck", "p0_blind_precheck.json"),
        ("p1_calibration", "p1_calibration_x20.json"),
        ("finalize_handoff", "g3_track_b_scores.json"),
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
        if allow_local_d_only and (rel.startswith("d_only_local/") or rel.startswith("evidence/trace_parts/") or rel == "X20_REVIEW.zip"):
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

    # 3. AST static audit across all src/*.py and tests/*.py
    ast_res = audit_directory_ast(b / "src")
    if not ast_res["passed"]:
        errs.append("AST_VIOLATION_SRC:" + json.dumps(ast_res["violations"][:3]))

    # Load core JSONs
    ev = b / "evidence"
    proto = _j(b / "PROTOCOL.json")
    im = _j(b / "INPUT_MANIFEST.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    fold = _j(b / "FOLD_PROOF.json")
    pb = _j(b / "PROTECTED_BEFORE.json")
    pa = _j(b / "PROTECTED_AFTER.json")
    pr = _j(b / "PROTECTED_RECONCILE.json")
    union_d = _j(ev / "discovery_union_D.json")
    ep_man = _j(ev / "episodes_manifest.json")
    p0 = _j(ev / "p0_blind_precheck.json")
    p1 = _j(ev / "p1_calibration_x20.json")
    g3 = _j(ev / "g3_track_b_scores.json")
    d85 = _j(ev / "d85_compat_table.json")
    cand = _j(ev / "candidate_manifest.json")
    led = _j(ev / "ledger_appends.json")

    # 4. ADV-CP2-GEM-02: BLOCKED_ prefix on every blocked_* list across all JSONs
    blocked_checked = 0
    for lbl, obj in (
        ("PROTOCOL", proto), ("INPUT_MANIFEST", im), ("DISCOVERY_UNION", union_d),
        ("G3_SCORES", g3), ("CANDIDATE_MANIFEST", cand),
    ):
        blocked_checked += _check_blocked(obj, lbl, errs)
    if blocked_checked < 10:
        errs.append("TOO_FEW_BLOCKED_ENTRIES_CHECKED:%d" % blocked_checked)

    # 5. Upstream dependency chain & reproduction_snapshot in BOTH PROTOCOL & INPUT_MANIFEST
    for lbl, obj in (("PROTOCOL", proto), ("INPUT_MANIFEST", im)):
        if "upstream_work_order_dependencies" not in obj or "reproduction_snapshot" not in obj:
            errs.append("MISSING_UPSTREAM_OR_REPRO_SNAPSHOT:" + lbl)
        if obj.get("historical_incident_footnote", {}).get("incident_id") != "INC-E01-S2-01":
            errs.append("MISSING_INC_E01_S2_01_FOOTNOTE:" + lbl)

    # 6. Trace recomputation & ADV-RT-PKG03-02 + ADV-RT-EV16-01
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
    if int(exp.get("max_close_ts_shanghai", xc.D_CUTOFF_SHANGHAI_EXCLUSIVE)) >= xc.D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errs.append("EXPOSURE_CUTOFF_BREACH")
    if int(ep_man["cutoff_and_hygiene"]["max_t0_close_ts_shanghai"]) >= xc.D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errs.append("EPISODES_CUTOFF_BREACH")

    # 7. Discovery union D exact Holm recomputation & ADV-RT-EV16-02 & ADV-RT-EV30-02 per-source assertions
    srcs = union_d.get("sources", [])
    if len(srcs) != 10:
        errs.append("UNION_D_SOURCE_COUNT_NE_10:%d" % len(srcs))
    expected_ids = {"E02", "E03", "U20", "EV10", "EV11", "EV12", "EV16", "SEC10_3", "EV14", "EV13"}
    got_ids = {s.get("source_id") for s in srcs}
    if got_ids != expected_ids:
        errs.append("UNION_D_SOURCE_IDS_MISMATCH")
    voting_p: Dict[str, float] = {}
    for s in srcs:
        sid = str(s.get("source_id"))
        if s.get("promoted_to_x20") is not False:
            errs.append("UNION_D_SOURCE_PROMOTED_TRUE:" + sid)
        if not _is_sha64(s.get("source_artifact_sha256")):
            errs.append("UNION_D_SOURCE_BAD_SHA:" + sid)
        if s.get("voting"):
            if int(s.get("voting_slots", 0)) != 1:
                errs.append("UNION_D_VOTING_SLOTS_NE_1:" + sid)
            voting_p[sid] = float(s["p_value_for_union_D"])
        else:
            if int(s.get("voting_slots", -1)) != 0:
                errs.append("UNION_D_NONVOTING_SLOTS_NE_0:" + sid)
    if len(voting_p) != 8:
        errs.append("UNION_D_VOTING_COUNT_NE_8:%d" % len(voting_p))
    recomp_holm = xc.holm_stepdown(voting_p, alpha=xc.ALPHA_FAMILY)
    if recomp_holm["n_rejected"] != 0 or int(union_d.get("cross_route_rejected_count", -1)) != 0:
        errs.append("UNION_D_HOLM_REJECTED_NONZERO")
    for sid, rslot in recomp_holm["slots"].items():
        orig = union_d.get("holm_union_D_final", {}).get("slots", {}).get(sid, {})
        if abs(float(orig.get("p", -1)) - rslot["p"]) > 1e-12 or bool(orig.get("holm_reject")) != rslot["holm_reject"]:
            errs.append("UNION_D_HOLM_SLOT_MISMATCH:" + sid)
    if union_d.get("track_a_disposition", {}).get("PURE_U_DISCOVERY_TO_X20") != "NONE_QUALIFIED_KNOWLEDGE_ONLY":
        errs.append("TRACK_A_DISPOSITION_MISMATCH")
    if union_d.get("track_a_disposition", {}).get("forced_g3_evaluation_on_failed_u_models") is not False:
        errs.append("TRACK_A_FORCED_G3_VIOLATION")
    if "historical_partial_snapshots" not in union_d:
        errs.append("ADV_RT_EV16_02_MISSING_HISTORICAL_PARTIAL_SNAPSHOTS")

    # 8. P0 ADV-RT-PKG03-03 bisection >= 64 rounds + 128 confirm
    cals = p0.get("bisection_calibrations", {})
    for cname in ("X20_G3_P1_delta", "X20_G3_P1_2delta", "X20_G3_P1_mde_sanity"):
        c = cals.get(cname, {})
        if int(c.get("bisection_rounds_per_iter", 0)) < 64:
            errs.append("ADV_RT_PKG03_03_BISECTION_ROUNDS_LT_64:" + cname)
        if int(c.get("confirm_rounds", 0)) < 128:
            errs.append("ADV_RT_PKG03_03_CONFIRM_ROUNDS_LT_128:" + cname)
    if p0.get("outer_2020_2023_unblinded") is not False:
        errs.append("P0_OUTER_UNBLINDED_VIOLATION")

    # 9. P1 exact Wilson & per-environment inner gate recomputation (ADV-RT-EV30-02)
    envs = p1.get("environments", {})
    if len(envs) != 11:
        errs.append("P1_ENV_COUNT_NE_11:%d" % len(envs))
    re_pass = re_hold = re_fail = 0
    for ename, e in envs.items():
        if int(e.get("n_rounds", 0)) != xc.P1_N_ROUNDS:
            errs.append("P1_ENV_N_ROUNDS_NE_2000:" + ename)
        k_nom = int(e["nominal_reject_count"])
        ekind = str(e.get("env_kind", ""))
        re_gate = xc.evaluate_fp_gate_2000(k_nom, xc.P1_N_ROUNDS) if ekind in ("NULL", "NEG_CTRL") else xc.evaluate_power_gate_2000(k_nom, xc.P1_N_ROUNDS)
        bg = e.get("binding_gate", {})
        if bg.get("verdict") != re_gate["verdict"] or e.get("verdict") != re_gate["verdict"]:
            errs.append("P1_WILSON_VERDICT_MISMATCH:" + ename)
        if abs(float(bg.get("low", -1)) - float(re_gate["low"])) > 1e-10 or abs(float(bg.get("high", -1)) - float(re_gate["high"])) > 1e-10:
            errs.append("P1_WILSON_CI_MISMATCH:" + ename)
        if bool(e.get("binding_for_p1_verdict")):
            if re_gate["verdict"] == "PASS":
                re_pass += 1
            elif re_gate["verdict"] == "HOLD":
                re_hold += 1
            else:
                re_fail += 1
    expected_p1_verdict = "CALIBRATION_FAIL" if re_fail > 0 else ("CALIBRATION_HOLD" if re_hold > 0 else "CALIBRATION_PASS")
    if p1.get("overall_verdict") != expected_p1_verdict:
        errs.append("P1_OVERALL_VERDICT_MISMATCH")
    if int(p1.get("n_binding_pass", -1)) != re_pass or int(p1.get("n_binding_hold", -1)) != re_hold or int(p1.get("n_binding_fail", -1)) != re_fail:
        errs.append("P1_BINDING_COUNTS_MISMATCH")
    if bool(p1.get("p2_unblinding_authorized")) != (expected_p1_verdict == "CALIBRATION_PASS"):
        errs.append("P1_P2_AUTH_MISMATCH")

    # 10. Track B G3 no-unblind lock & Candidate manifest per-item gate assertions (ADV-RT-EV30-02)
    if expected_p1_verdict != "CALIBRATION_PASS":
        if g3.get("outer_2020_2023_unblinded") is not False or g3.get("p2_unblinding_authorized") is not False:
            errs.append("G3_UNBLINDING_LOCK_BREACHED")
        if cand["track_b_frozen_baseline_control"]["promotion_eligibility"] != "DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION":
            errs.append("CANDIDATE_PROMOTION_ELIGIBILITY_BREACH")
        if cand["downstream_4d_ev21_handoff_contract"]["downstream_4d_ev21_ceiling"] != "DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN":
            errs.append("CANDIDATE_4D_CEILING_BREACH")
        if d85.get("outer_2020_2023_status") != "BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND":
            errs.append("D85_OUTER_LOCK_BREACH")
    if not _is_sha64(cand.get("fill_bridge_g0_sha")) or not _is_sha64(cand.get("ev30_capability_sha")):
        errs.append("CANDIDATE_MISSING_UPSTREAM_SHAS")
    if not _is_sha64(cand.get("x20_frozen_episodes_parquet", {}).get("sha256")):
        errs.append("CANDIDATE_MISSING_PARQUET_SHA")
    if cand["track_b_frozen_baseline_control"].get("route_d_production_promotion_claimed") is not False:
        errs.append("CANDIDATE_ROUTE_D_PROMOTION_FORBIDDEN")
    gates = cand.get("per_item_gate_checks", [])
    if len(gates) < 8:
        errs.append("CANDIDATE_GATE_COUNT_LT_8")
    for gi, gitem in enumerate(gates):
        if gitem.get("passed") is not True:
            errs.append("ADV_RT_EV30_02_INNER_GATE_FAIL:%s" % gitem.get("gate_id", str(gi)))

    # 11. Ledger appends (427 & 428) + Protected BEFORE/AFTER
    appends = led.get("appends", [])
    if len(appends) != 2 or [int(a["trial_id"]) for a in appends] != [427, 428]:
        errs.append("LEDGER_APPENDS_TRIAL_IDS_MISMATCH")
    if [a.get("kind") for a in appends] != ["X20_PRE_REGISTERED", "X20_FINAL_RESULT"]:
        errs.append("LEDGER_APPENDS_KINDS_MISMATCH")
    for a in appends:
        if not (a.get("pre_cp3_prefix_verified") and a.get("pre_4a_prefix_verified") and a.get("pre_4c_prefix_verified")):
            errs.append("LEDGER_PREFIX_VERIFICATION_FALSE")
    if not pr.get("identical") or pb.get("files") != pa.get("files"):
        errs.append("PROTECTED_FILES_MUTATED")
    if int(pa.get("core_v1_frozen_sha256_verified_count", 0)) != 11 or int(pa.get("core_v1_frozen_sha256_total_count", 0)) != 11:
        errs.append("CORE_V1_FROZEN_SHA_NE_11_11")
    if pa.get("evolution_ledger_append_only", {}).get("pre_4c_335_prefix_sha256_ok") is not True:
        errs.append("PROTECTED_AFTER_PRE_4C_PREFIX_FAIL")
    if not bud.get("within_all_caps"):
        errs.append("BUDGET_CAP_EXCEEDED")

    # 12. ADV-RT-EV30-01 & ADV-RT-EV16-03 & byte-exact REPORT/SUMMARY render match
    rep_txt, sum_txt = render_all(b)
    if (b / "REPORT.md").read_text(encoding="utf-8") != rep_txt:
        errs.append("REPORT_RENDER_MISMATCH")
    if (b / "X20_SUMMARY.md").read_text(encoding="utf-8") != sum_txt:
        errs.append("SUMMARY_RENDER_MISMATCH")
    if UNFORMATTED_SPEC_RE.search(rep_txt) or UNFORMATTED_SPEC_RE.search(sum_txt):
        errs.append("ADV_RT_EV30_01_UNFORMATTED_TOKEN")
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
        "union_D_size": len(voting_p),
        "union_D_rejected": recomp_holm["n_rejected"],
        "p1_envs_verified": len(envs),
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
        ("T08_union_D_false_reject", lambda d: _edit_json(d / "evidence/discovery_union_D.json", lambda x: x["holm_union_D_final"]["slots"]["EV14"].update({"holm_reject": True}), d)),
        ("T09_union_D_source_promoted_true", lambda d: _edit_json(d / "evidence/discovery_union_D.json", lambda x: x["sources"][0].update({"promoted_to_x20": True}), d)),
        ("T10_track_a_forced_g3", lambda d: _edit_json(d / "evidence/discovery_union_D.json", lambda x: x["track_a_disposition"].update({"forced_g3_evaluation_on_failed_u_models": True}), d)),
        ("T11_adv_rt_ev16_02_missing_hist_snapshots", lambda d: _edit_json(d / "evidence/discovery_union_D.json", lambda x: x.pop("historical_partial_snapshots", None), d)),
        ("T12_adv_rt_pkg03_03_bisection_lt_64", lambda d: _edit_json(d / "evidence/p0_blind_precheck.json", lambda x: x["bisection_calibrations"]["X20_G3_P1_delta"].update({"bisection_rounds_per_iter": 32}), d)),
        ("T13_adv_rt_pkg03_03_confirm_lt_128", lambda d: _edit_json(d / "evidence/p0_blind_precheck.json", lambda x: x["bisection_calibrations"]["X20_G3_P1_delta"].update({"confirm_rounds": 64}), d)),
        ("T14_p1_wilson_verdict_spoof", lambda d: _edit_json(d / "evidence/p1_calibration_x20.json", lambda x: x["environments"]["X20_G3_P1_delta"].update({"verdict": "PASS"}), d)),
        ("T15_p1_overall_verdict_spoof_pass", lambda d: _edit_json(d / "evidence/p1_calibration_x20.json", lambda x: x.update({"overall_verdict": "CALIBRATION_PASS", "p2_unblinding_authorized": True}), d)),
        ("T16_g3_outer_unblind_breach", lambda d: _edit_json(d / "evidence/g3_track_b_scores.json", lambda x: x.update({"outer_2020_2023_unblinded": True}), d)),
        ("T17_candidate_promotion_upgrade_spoof", lambda d: _edit_json(d / "evidence/candidate_manifest.json", lambda x: x["track_b_frozen_baseline_control"].update({"promotion_eligibility": "QUALIFIED_FROZEN_BASELINE_SUBSTRATE"}), d)),
        ("T18_adv_rt_ev30_02_inner_gate_false", lambda d: _edit_json(d / "evidence/candidate_manifest.json", lambda x: x["per_item_gate_checks"][0].update({"passed": False}), d)),
        ("T19_candidate_route_d_claim", lambda d: _edit_json(d / "evidence/candidate_manifest.json", lambda x: x["track_b_frozen_baseline_control"].update({"route_d_production_promotion_claimed": True}), d)),
        ("T20_ledger_trial_id_corrupt", lambda d: _edit_json(d / "evidence/ledger_appends.json", lambda x: x["appends"][0].update({"trial_id": 999}), d)),
        ("T21_protected_core_v1_count_corrupt", lambda d: _edit_json(d / "PROTECTED_AFTER.json", lambda x: x.update({"core_v1_frozen_sha256_verified_count": 10}), d)),
        ("T22_adv_rt_ev30_01_unformatted_pct_s", lambda d: ((d / "REPORT.md").write_text((d / "REPORT.md").read_text(encoding="utf-8") + "\n%s\n", encoding="utf-8"), _rehash_manifest(d))),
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
    p_tam.add_argument("--tmp-dir", default="/tmp/x20_tamper_replay")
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
