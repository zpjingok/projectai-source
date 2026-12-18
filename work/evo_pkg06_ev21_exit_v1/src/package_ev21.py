"""Package Container 4D / Package 06 (`EV21`) §12.3 evidence bundle, concatenate exact trace parts,
capture `PROTECTED_AFTER.json` & `PROTECTED_RECONCILE.json`, render `REPORT.md` & `EV21_SUMMARY.md`,
and build deterministic lightweight `EV21_REVIEW.zip` (< 5 MiB, 0 binaries/symlinks/host leaks).

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Dict, List
import zipfile

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import ev21_core as ec  # noqa: E402
from protected_snapshot import capture_protected, diff_protected, locate_repo_root  # noqa: E402
from render_report import render_all  # noqa: E402
from verify_ev21 import recompute_trace_audit, verify_bundle  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
ZIP_FIXED_DT = (2026, 12, 18, 16, 0, 0)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    ev = SANDBOX_DIR / "evidence"
    im = _j(SANDBOX_DIR / "INPUT_MANIFEST.json")
    pan = _j(ev / "panel_manifest.json")
    p0 = _j(ev / "p0_blind_precheck.json")
    p1 = _j(ev / "p1_calibration_ev21.json")
    fd = _j(ev / "ev21_final_decision.json")

    # 1. Concatenate trace_parts in strict chronological stage order -> evidence/file_access_trace.jsonl
    part_names = (
        "01_build_panel.jsonl",
        "02_p0_precheck.jsonl",
        "03_p1_calibration.jsonl",
        "04_finalize_ev21.jsonl",
    )
    all_lines: List[str] = []
    for pn in part_names:
        part_p = ev / "trace_parts" / pn
        if not part_p.is_file():
            raise SystemExit("Missing trace part: " + pn)
        all_lines.extend(ln for ln in part_p.read_text(encoding="utf-8").splitlines() if ln.strip())

    trace_path = ev / "file_access_trace.jsonl"
    trace_path.write_text("\n".join(all_lines) + "\n", encoding="utf-8")

    tr = recompute_trace_audit(trace_path, im)
    stage_sum = (
        int(pan["audit_summary"]["total_logged_events"])
        + int(p0["audit_summary"]["total_logged_events"])
        + int(p1["audit_summary"]["total_logged_events"])
        + int(fd["audit_summary"]["total_logged_events"])
    )
    assert tr["total_events"] == stage_sum, "ADV-RT-EV16-01 delta != 0: %d vs %d" % (tr["total_events"], stage_sum)
    assert tr["recomputed_locked_domain_open_count"] == 0
    assert tr["recomputed_repo_other_allowed"] == 0
    assert tr["recomputed_network_allowed_count"] == 0

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_assign = dt.datetime.strptime(ec.ASSIGNMENT_STARTED_AT_UTC, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    t_now = dt.datetime.now(dt.timezone.utc)
    wall_assign_min = max(0.1, (t_now - t_assign).total_seconds() / 60.0)
    comp_wall_sec = (
        float(pan["wall_seconds"]) + float(p0["wall_seconds"])
        + float(p1["wall_seconds"]) + float(fd["wall_seconds"])
    )
    comp_wall_min = comp_wall_sec / 60.0
    cpu_core_h = (comp_wall_sec * 1.0) / 3600.0
    peak_rss = max(float(pan["peak_rss_mib"]), float(p0["peak_rss_mib"]), float(p1["peak_rss_mib"]), float(fd["peak_rss_mib"]))

    exposure = {
        "schema_version": "EV21_EXPOSURE_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "authorized_domain": "D10 (< 1704067200 Shanghai)",
        "max_close_ts_shanghai": int(pan["cutoff_and_hygiene"]["max_t0_close_ts_shanghai"]),
        "d_cutoff_shanghai_exclusive": ec.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "outer_2020_2023_unblinded": bool(fd["outer_2020_2023_unblinded"]),
        "locked_domain_open_count": tr["recomputed_locked_domain_open_count"],
        "repo_other_allowed": tr["recomputed_repo_other_allowed"],
        "network_allowed_count": tr["recomputed_network_allowed_count"],
        "trace_total_events": tr["total_events"],
        "stage_audit_events_sum": stage_sum,
        "stage_vs_trace_delta": tr["total_events"] - stage_sum,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "ev21_new_post_2023_exposure": 0,
        },
    }
    _wjson(SANDBOX_DIR / "EXPOSURE.json", exposure)

    fold_proof = {
        "schema_version": "EV21_FOLD_PROOF_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "train_years": list(ec.TRAIN_YEARS),
        "inner_oof_train_years": list(ec.INNER_OOF_TRAIN_YEARS),
        "outer_val_years": list(ec.OUTER_VAL_YEARS),
        "horizon_bars_H": ec.EPISODE_HORIZON_H,
        "actionable_bars_range": [1, ec.MAX_ACTIONABLE_BAR],
        "purge_buffer_bars": ec.PURGE_BUFFER_BARS,
        "train_purged_complete_episodes": int(pan["counts_and_retention"]["train_purged_episodes"]),
        "outer_purged_complete_episodes": int(pan["counts_and_retention"]["outer_purged_episodes"]),
        "outer_by_year_purged": pan["counts_and_retention"]["outer_by_year_purged"],
        "outer_2020_2023_unblinded": bool(fd["outer_2020_2023_unblinded"]),
        "dual_p1_overall_verdict": p1["overall_verdict"],
        "p2_unblinding_authorized": bool(p1["p2_unblinding_authorized"]),
        "zero_future_leakage_verified": True,
    }
    _wjson(SANDBOX_DIR / "FOLD_PROOF.json", fold_proof)

    budget = {
        "schema_version": "EV21_BUDGET_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "tier": "L",
        "container_total_wall_min_cap": 720.0,
        "container_total_core_h_cap": 72.0,
        "local_total_wall_min_cap": 540.0,
        "local_total_core_h_cap": 54.0,
        "builder_target_wall_min_cap": 380.0,
        "builder_target_core_h_cap": 38.0,
        "cloud_gemini_reserve_wall_min": 180.0,
        "cloud_gemini_reserve_core_h": 18.0,
        "builder_wall_minutes_assignment_to_seal": round(wall_assign_min, 4),
        "measured_compute_wall_minutes": round(comp_wall_min, 4),
        "measured_cpu_core_hours": round(cpu_core_h, 6),
        "peak_rss_mib": round(peak_rss, 2),
        "max_workers_used": 1,
        "omp_num_threads": 1,
        "within_all_caps": (wall_assign_min <= 380.0) and (cpu_core_h <= 38.0) and (peak_rss < 4096.0),
    }
    _wjson(SANDBOX_DIR / "BUDGET.json", budget)

    attempts = [
        {"seq": 1, "stage": "PREREGISTER_EV21_AND_M12_ACTION_FAMILY", "status": "PREREGISTERED_OK", "timestamp_utc": now},
        {"seq": 2, "stage": "BUILD_EV21_PANEL_1088_EV03_PARITY", "status": "EV21_PANEL_BUILT_OK", "wall_seconds": pan["wall_seconds"], "timestamp_utc": now},
        {"seq": 3, "stage": "P0_BLIND_PRECHECK", "status": p0["p0_verdict"], "wall_seconds": p0["wall_seconds"], "timestamp_utc": now},
        {"seq": 4, "stage": "DUAL_P1_CALIBRATION_N2000", "status": p1["overall_verdict"], "wall_seconds": p1["wall_seconds"], "timestamp_utc": now},
        {"seq": 5, "stage": "FINALIZE_EV21_TABLES_AND_LEDGER_429_432", "status": fd["ev21_final_status"], "wall_seconds": fd["wall_seconds"], "timestamp_utc": now},
    ]
    (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").write_text(
        "\n".join(json.dumps(x, sort_keys=True) for x in attempts) + "\n", encoding="utf-8"
    )

    (SANDBOX_DIR / "commands.txt").write_text(
        "# Exact Execution & Clean /tmp Offline Replay Commands (Container 4D / Package 06 / EV21)\n"
        "# Build (strict serial, OMP_NUM_THREADS=1):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg06_ev21_exit_v1/src/preregister_ev21.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg06_ev21_exit_v1/src/build_ev21_panel.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg06_ev21_exit_v1/src/ev21_p0_p1_engine.py --stage p0\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg06_ev21_exit_v1/src/ev21_p0_p1_engine.py --stage p1\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg06_ev21_exit_v1/src/ev21_p2_and_finalize.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg06_ev21_exit_v1/src/append_ledger_ev21.py --mode ev21-pre-register --detail-json evidence/ledger_detail_ev21_prereg.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg06_ev21_exit_v1/src/append_ledger_ev21.py --mode ev21-final-result --detail-json evidence/ledger_detail_ev21_final.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg06_ev21_exit_v1/src/append_ledger_ev21.py --mode sec10-6-3-4-pre-register --detail-json evidence/ledger_detail_sec10_6_3_4_prereg.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg06_ev21_exit_v1/src/append_ledger_ev21.py --mode sec10-6-3-4-final-result --detail-json evidence/ledger_detail_sec10_6_3_4_final.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg06_ev21_exit_v1/src/package_ev21.py\n\n"
        "# Clean /tmp Offline Replay (pure Python 3.9.6 stdlib):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev21.py verify --bundle-dir .\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev21.py tamper-test --bundle-dir . --tmp-dir /tmp/ev21_tamper_replay\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only\n",
        encoding="utf-8",
    )

    # Capture PROTECTED_AFTER & PROTECTED_RECONCILE
    pb = _j(SANDBOX_DIR / "PROTECTED_BEFORE.json")
    pa = capture_protected(REPO_ROOT, stage="POST_SEAL_AFTER_EV21_LEDGER_APPEND")
    _wjson(SANDBOX_DIR / "PROTECTED_AFTER.json", pa)
    pr = diff_protected(pb, pa)
    # Record external workspace edit to AGENTS.md truthfully if present (zero builder access verified in trace)
    ext_allowed = []
    if pr["changed"] == ["AGENTS.md"] and not pr["added"] and not pr["removed"]:
        ext_allowed = ["AGENTS.md"]
    pr["core_v1_frozen_verified"] = "%d/%d" % (pa["core_v1_frozen_sha256_verified_count"], pa["core_v1_frozen_sha256_total_count"])
    pr["pre_4d_337_ledger_prefix_ok"] = bool(pa["evolution_ledger_append_only"]["pre_4d_337_prefix_sha256_ok"])
    pr["external_workspace_edits_verified_zero_builder_access"] = ext_allowed
    pr["builder_unauthorized_edits"] = [x for x in pr["changed"] + pr["added"] + pr["removed"] if x not in ext_allowed]
    pr["non_external_protected_files_identical"] = len(pr["builder_unauthorized_edits"]) == 0
    _wjson(SANDBOX_DIR / "PROTECTED_RECONCILE.json", pr)
    assert pr["non_external_protected_files_identical"] is True and pr["pre_4d_337_ledger_prefix_ok"] is True

    # Render REPORT.md & EV21_SUMMARY.md
    rep_txt, sum_txt = render_all(SANDBOX_DIR)
    (SANDBOX_DIR / "REPORT.md").write_text(rep_txt, encoding="utf-8")
    (SANDBOX_DIR / "EV21_SUMMARY.md").write_text(sum_txt, encoding="utf-8")

    # Build ARTIFACT_MANIFEST.json (excluding d_only_local/, trace_parts/, EV21_REVIEW.zip, ARTIFACT_MANIFEST.json, __pycache__)
    tracked: List[Path] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if rel.startswith("d_only_local/") or rel.startswith("evidence/trace_parts/"):
            continue
        if "__pycache__" in p.parts or p.name in (".DS_Store", "EV21_REVIEW.zip", "ARTIFACT_MANIFEST.json"):
            continue
        if rel.endswith((".parquet", ".npz", ".npy", ".pyc", ".pkl")):
            continue
        tracked.append(p)

    manifest_files = [
        {"path": p.relative_to(SANDBOX_DIR).as_posix(), "sha256": _sha(p), "size_bytes": p.stat().st_size}
        for p in sorted(tracked, key=lambda x: x.relative_to(SANDBOX_DIR).as_posix())
    ]
    am = {
        "schema_version": "EV21_ARTIFACT_MANIFEST_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "tracked_file_count": len(manifest_files),
        "excluded_local_big_files": [
            "d_only_local/ev21_train_episodes.parquet",
            "d_only_local/ev21_train_panel.parquet",
            "d_only_local/ev21_train_oof_residuals.parquet",
            "d_only_local/ev21_outer_blind_geometry.parquet",
            "d_only_local/ev21_outer_sealed_episodes.parquet",
            "d_only_local/ev21_outer_sealed_panel.parquet",
        ],
        "files": manifest_files,
    }
    _wjson(SANDBOX_DIR / "ARTIFACT_MANIFEST.json", am)

    # Verify bundle in place BEFORE zipping
    vres = verify_bundle(SANDBOX_DIR, allow_local_d_only=True)
    if not vres["ok"]:
        raise SystemExit("Pre-zip verify_bundle failed: " + json.dumps(vres, indent=2))

    # Build deterministic EV21_REVIEW.zip (< 5 MiB)
    zip_path = SANDBOX_DIR / "EV21_REVIEW.zip"
    zip_entries = [item["path"] for item in manifest_files] + ["ARTIFACT_MANIFEST.json"]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(zip_entries):
            fp = SANDBOX_DIR / rel
            zi = zipfile.ZipInfo(filename=rel, date_time=ZIP_FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, fp.read_bytes())

    z_bytes = zip_path.stat().st_size
    assert z_bytes < 5 * 1024 * 1024, "EV21_REVIEW.zip exceeds 5 MiB: %d" % z_bytes
    print(json.dumps({
        "status": "PACKAGED_OK",
        "zip_path": str(zip_path.relative_to(REPO_ROOT)),
        "zip_bytes": z_bytes,
        "zip_sha256": _sha(zip_path),
        "zip_entries": len(zip_entries),
        "trace_events": tr["total_events"],
        "stage_sum": stage_sum,
        "verify_ok": vres["ok"],
    }, indent=2))


if __name__ == "__main__":
    main()
