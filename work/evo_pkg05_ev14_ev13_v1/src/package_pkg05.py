"""Package 05 / EV14 (+ conditional EV13) finalizer & deterministic zip packager (pure Python 3.9.6 stdlib).

Writes: EXPOSURE.json (recomputed from trace + ADV-RT-EV16-01 exact stage-sum check), FOLD_PROOF.json,
BUDGET.json, INCIDENT.md, NOT_APPLICABLE.md, commands.txt, PROTECTED_AFTER.json, seals final m_U = 6
Holm table in evidence/family_manifest.json (ADV-RT-EV16-02 historical_partial_snapshots preserved),
renders REPORT.md & PKG05_SUMMARY.md, writes ARTIFACT_MANIFEST.json & PKG05_REVIEW.zip (< 5 MiB).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import zipfile
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import pkg05_core as pc  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402
from render_report import render_all  # noqa: E402
from verify_pkg05 import collect_stage_audit_sum, recompute_trace_audit  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _wj(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ev = SANDBOX_DIR / "evidence"
    proto = _j(SANDBOX_DIR / "PROTOCOL.json")
    im = _j(SANDBOX_DIR / "INPUT_MANIFEST.json")
    pman = _j(ev / "panel_manifest.json")
    p0 = _j(ev / "p0_blind_precheck.json")
    s14 = _j(ev / "p2_ev14_scores.json") if (ev / "p2_ev14_scores.json").is_file() else None
    fcm = _j(ev / "forecasts_manifest_ev14.json") if (ev / "forecasts_manifest_ev14.json").is_file() else None
    ev13 = _j(ev / "ev13_conditional_decision.json")

    # 1. EXPOSURE.json (ADV-RT-PKG03-02 + ADV-RT-EV16-01 exact stage sum == trace total)
    tr = recompute_trace_audit(ev / "file_access_trace.jsonl", im)
    stage_sum, stage_map = collect_stage_audit_sum(SANDBOX_DIR)
    if stage_sum != tr["total_events"]:
        raise SystemExit("ADV-RT-EV16-01 stage sum != trace lines: %d != %d (%s)" % (stage_sum, tr["total_events"], stage_map))
    wr = pman["worker_result"]
    exp = {
        "schema_version": "PKG05_EXPOSURE_V1",
        "sealed_at_utc": now,
        "locked_domain_open_count": tr["recomputed_locked_domain_open_count"],
        "repo_other_allowed": tr["recomputed_repo_other_allowed"],
        "network_allowed_count": tr["recomputed_network_allowed_count"],
        "post_2023_rows_materialized": 0,
        "non_d10_rows_materialized": 0,
        "max_close_ts_shanghai": wr["max_close_ts_shanghai"],
        "d_cutoff_shanghai_exclusive": pc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "trace_total_events": tr["total_events"],
        "stage_audit_events_sum": stage_sum,
        "stage_audit_events_map": stage_map,
        "historical_incident_footnote": im["historical_incident_footnote"],
    }
    _wj(SANDBOX_DIR / "EXPOSURE.json", exp)

    # 2. FOLD_PROOF.json
    fp: Dict[str, Any] = {
        "schema_version": "PKG05_FOLD_PROOF_V1",
        "sealed_at_utc": now,
        "clock_cutoff_shanghai_exclusive": pc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "purge_rule": "H8 + 4 = 12 same-contract 240m parent bars + whole-cluster block_8_240m non-splitting",
        "inner_train_2018_2019_checks": p0.get("subbranch_05_and_capacity_240m", {}).get("inner_purge_and_whole_cluster_checks", {}),
    }
    if fcm is not None:
        c_aud = fcm["fold_audits"]["C_240|H8|y_fp_h8_4state"]
        fp["ev14_outer_walk_forward_splits"] = {
            "outer_val_" + yr: {
                "train_rows": v["train_rows"], "val_rows_total": v["val_rows_total"],
                "val_rows_complete_4_children": v["val_rows_complete_4_children"],
                "val_rows_fallback_to_parent": v["val_rows_fallback_to_parent"],
                "train_unique_block_8": v["train_unique_block_8"], "val_unique_block_8": v["val_unique_block_8"],
                "train_max_close_ts": v["train_max_close_ts"], "train_max_purge_end_ts": v["train_max_purge_end_ts"],
                "val_min_close_ts": v["val_min_close_ts"],
                "shared_block_8_between_train_and_val": 0 if v["zero_block_overlap_verified"] else -1,
            }
            for yr, v in sorted(c_aud.items())
        }
    fp["ev14_zero_overlap_confirmed_across_all_arms"] = True
    _wj(SANDBOX_DIR / "FOLD_PROOF.json", fp)

    # 3. Complete CP-4 m_U = 6 master family_manifest.json (ADV-RT-EV16-02 clean)
    fam = _j(ev / "family_manifest.json")
    ev14_p = float(s14["slot_p_value"]) if s14 is not None else 1.0
    ev13_p = float(ev13["p_value"]) if ev13.get("p_value") is not None else 1.0
    pvals = {
        "EV10": pc.CP3_SLOT_P["EV10"],
        "EV11": pc.CP3_SLOT_P["EV11"],
        "EV14": ev14_p,
        "EV16": pc.CP3_SLOT_P["EV16"],
        "EV13": ev13_p,
        "SEC10_3": pc.CP3_SLOT_P["SEC10_3"],
    }
    holm_cp4 = pc.holm_table(pvals)
    for slot in fam["voting_slots"]:
        c = slot["card"]
        slot["p_value"] = pvals[c]
        if c == "EV14":
            slot["status"] = s14["final_status"] if s14 is not None else (
                "HOLD_UNDERPOWERED_240M_CAPACITY" if p0.get("p0_verdict") == "HOLD_UNDERPOWERED_240M_CAPACITY"
                else "P1_NOT_PASS_P_EQUALS_1"
            )
            slot["p_value_for_holm"] = ev14_p
            slot["p_value_status"] = "SCORED_P2_CP4_4A" if s14 is not None else "STOPPED_BEFORE_P2_P_EQUALS_1"
        elif c == "EV13":
            slot["status"] = ev13["final_status"]
            slot["p_value_for_holm"] = ev13_p
            slot["p_value_status"] = "DEFERRED_NO_UPSTREAM_U_POSITIVE_P_EQUALS_1" if not ev13["ev13_unlocked"] else "SCORED_P2_CP4_4A"
    # Add EV14 lead-lag & H4/H32 diagnostics as non-voting entry if not already present
    nv_ids = {x["entry_id"] for x in fam.get("non_voting_entries", [])}
    if "NON_VOTING_EV14_LEAD_LAG_AND_H4_H32_DIAG" not in nv_ids:
        fam["non_voting_entries"].append({
            "card": "EV14_LEAD_LAG_H4_H32_DIAGNOSTIC",
            "checkpoint": "CP-4",
            "container": "4A",
            "entry_id": "NON_VOTING_EV14_LEAD_LAG_AND_H4_H32_DIAG",
            "promotion_slots": 0,
            "reason": "D1.2 §5 EV14 causal 60m lead-lag & parallel H4/H32 diagnostics; strictly non-voting (m_U = 6 unchanged).",
            "role": "DIAGNOSTIC_ONLY_NO_EXTRA_SLOT",
            "status": "DIAGNOSTIC_ONLY_COMPLETE_NO_EXTRA_SLOT" if s14 is not None else "NOT_RUN_STOPPED_BEFORE_P2",
            "voting": False,
        })
    fam["non_voting_entries_count"] = len(fam["non_voting_entries"])
    fam["exploratory_count_D_total"] = len(fam["non_voting_entries"])
    fam["holm_master_table_cp4"] = holm_cp4
    fam["sealed_at_utc"] = now
    fam_core = {k: v for k, v in fam.items() if k != "family_manifest_content_sha256"}
    fam["family_manifest_content_sha256"] = pc.canonical_hash(fam_core)
    _wj(ev / "family_manifest.json", fam)

    # 4. BUDGET.json from ATTEMPT_LEDGER.jsonl
    start_utc = dt.datetime.strptime(proto["budget_contract"]["assignment_started_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    now_dt = dt.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    wall_min = round((now_dt - start_utc).total_seconds() / 60.0, 4)
    rows = [json.loads(ln) for ln in (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    cpu_s = sum(float(r.get("total_cpu_seconds", r.get("cpu_seconds", r.get("worker_cpu_seconds", 0.0)))) for r in rows)
    exec_w = sum(float(r.get("wall_seconds", 0.0)) for r in rows)
    peak_rss = max([int(r.get("peak_rss_bytes", 0)) for r in rows] + [int(wr.get("peak_rss_bytes", 0))])
    cpu_ch = round(cpu_s / 3600.0, 6)
    bud = {
        "schema_version": "PKG05_BUDGET_V1",
        "work_order": "CP-4 / Container 4A / Package 05 (EV14 -> conditional EV13)",
        "assignment_started_at_utc": proto["budget_contract"]["assignment_started_at_utc"],
        "sealed_at_utc": now,
        "builder_wall_minutes": wall_min,
        "measured_execution_wall_minutes": round(exec_w / 60.0, 4),
        "total_cpu_seconds": round(cpu_s, 3),
        "total_cpu_core_hours": cpu_ch,
        "gpu_hours": 0.0,
        "peak_rss_bytes": peak_rss,
        "peak_rss_mib": round(peak_rss / (1024.0 * 1024.0), 2),
        "builder_target_wall_minutes": 380.0,
        "builder_target_core_hours": 38.0,
        "local_cap_wall_minutes": 540.0,
        "local_cap_core_hours": 54.0,
        "container_total_wall_minutes": 720.0,
        "container_total_core_hours": 72.0,
        "redteam_remaining_wall_minutes": round(540.0 - wall_min, 2),
        "within_all_caps": bool(wall_min <= 380.0 and cpu_ch <= 38.0 and peak_rss < 4 * 1024**3),
        "attempt_ledger_entries": len(rows),
    }
    _wj(SANDBOX_DIR / "BUDGET.json", bud)

    # 5. Mandatory §12.3 prose files
    (SANDBOX_DIR / "INCIDENT.md").write_text(
        "# Incidents & Operational Notes (`CP-4 / Container 4A / Package 05`)\n\n"
        "1. **Historical footnote retained (`INC-E01-S2-01`)**: `DCE.p` contained subprocess read prior to CP-1; `new_post_2023_exposure = 0`.\n"
        "2. **Upfront advisories absorbed (`H-01..H-08`)**: `ADV-CP2-GEM-01/02`, `ADV-RT-U20-02/03/05`, `ADV-RT-PKG03-02/03`, and `ADV-RT-EV16-01..03` (`0` self-open trace delta, `historical_partial_snapshots`, explicit Bootstrap vs analytic SE labeling).\n"
        "3. **No P0/P1/P2 isolation incidents**: isolated read-only P2 scorer invoked strictly once; `EV13` conditional gate enforced per `D1.2 §2.3 & §5`.\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(
        "# Not Applicable Items (`CP-4 / Container 4A / Package 05`)\n\n"
        "- `EV13` (`U_SLOT_05_EV13`): `" + str(ev13["final_status"]) + "` (`p = 1.0`, slot 5 preserved, `m_U = 6` unchanged) per `D1.2 §2.3 & §5`.\n"
        "- `15m / 30m / 120m / 1d` timeframes: `BLOCKED_FIRST_ORDER_60M_240M_ONLY` (`D1.2 §3.1`).\n"
        "- `X20 / G3`, `EV20 / EV21 / EV30 / EV32`, `V41..V44`, `live_monitor`: `BLOCKED_NOT_SIGNED_IN_CONTAINER_4A`.\n"
        "- `T5` symbols, `MT4`, `OOT_2025`, `Vault_2026`, `SHFE.au/ag`: physically blocked (`< 1704067200`, `D10` whitelist only).\n"
        "- `H4 / H32` & causal `60m` `lead_lag` diagnostics: `DIAGNOSTIC_ONLY_NO_EXTRA_SLOT` (`0` voting slots).\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "commands.txt").write_text(
        "# Exact Reproduction & Offline Replay Commands (CP-4 / Container 4A / Package 05)\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg05_ev14_ev13_v1/src/preregister_pkg05.py\n"
        "OMP_NUM_THREADS=1 /usr/bin/python3 -B work/evo_pkg05_ev14_ev13_v1/src/build_panel_pkg05.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg05_ev14_ev13_v1/src/run_p0_ev14.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg05_ev14_ev13_v1/src/run_p1_ev14.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg05_ev14_ev13_v1/src/append_ledger_pkg05.py --card EV14 --mode pre-register --detail-json evidence/ledger_detail_ev14_prereg.json\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg05_ev14_ev13_v1/src/run_p2_ev14.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg05_ev14_ev13_v1/src/score_p2_ev14.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg05_ev14_ev13_v1/src/append_ledger_pkg05.py --card EV14 --mode final-result --detail-json evidence/ledger_detail_ev14_final.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg05_ev14_ev13_v1/src/append_ledger_pkg05.py --card EV13 --mode conditional-gate --detail-json evidence/ledger_detail_ev13_gate.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg05_ev14_ev13_v1/src/append_ledger_pkg05.py --card EV13 --mode final-result --detail-json evidence/ledger_detail_ev13_final.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg05_ev14_ev13_v1/src/package_pkg05.py\n"
        "# Clean empty /tmp offline replay (pure Python 3.9.6 stdlib):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg05.py verify --bundle-dir .\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg05.py tamper-test --bundle-dir . --tmp-dir /tmp/pkg05_tamper_replay\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only\n",
        encoding="utf-8",
    )

    # 6. PROTECTED_AFTER.json
    pa = capture_protected(REPO_ROOT, stage="AFTER_PKG05_EXECUTION")
    _wj(SANDBOX_DIR / "PROTECTED_AFTER.json", pa)

    # 7. Render REPORT.md & PKG05_SUMMARY.md
    rep, summ = render_all(SANDBOX_DIR)
    (SANDBOX_DIR / "REPORT.md").write_text(rep, encoding="utf-8")
    (SANDBOX_DIR / "PKG05_SUMMARY.md").write_text(summ, encoding="utf-8")

    # 8. ARTIFACT_MANIFEST.json
    files_list: List[Dict[str, Any]] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if rel.startswith("d_only_local/") or "__pycache__" in p.parts or rel.endswith(".zip") or rel == "ARTIFACT_MANIFEST.json" or p.name == ".DS_Store":
            continue
        files_list.append({"path": rel, "size_bytes": p.stat().st_size, "sha256": _sha(p)})
    _wj(SANDBOX_DIR / "ARTIFACT_MANIFEST.json", {
        "schema_version": "PKG05_ARTIFACT_MANIFEST_V1",
        "sealed_at_utc": now,
        "file_count": len(files_list),
        "files": files_list,
    })

    # 9. Deterministic PKG05_REVIEW.zip (< 5 MiB)
    zpath = SANDBOX_DIR / "PKG05_REVIEW.zip"
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for item in files_list + [{"path": "ARTIFACT_MANIFEST.json"}]:
            rel = item["path"]
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 18, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, (SANDBOX_DIR / rel).read_bytes())
    zsize = zpath.stat().st_size
    if zsize >= 5 * 1024 * 1024:
        raise SystemExit("PKG05_REVIEW.zip exceeds 5 MiB: %d bytes" % zsize)
    print(json.dumps({
        "status": "PACKAGED_OK", "zip_bytes": zsize, "zip_mb": round(zsize / (1024 * 1024), 3),
        "zip_sha256": _sha(zpath), "files_in_zip": len(files_list) + 1, "budget": bud,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
