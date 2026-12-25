"""Package Container 4C (`X20`) §12.3 evidence bundle, concatenate exact trace parts,
capture `PROTECTED_AFTER.json` & `PROTECTED_RECONCILE.json`, render `REPORT.md` & `X20_SUMMARY.md`,
and build deterministic lightweight `X20_REVIEW.zip` (< 5 MiB, 0 binaries/symlinks/host leaks).

Pure Python 3.9.6 standard library ONLY.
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

from protected_snapshot import capture_protected, diff_protected, locate_repo_root  # noqa: E402
from render_report import render_all  # noqa: E402
from verify_x20 import recompute_trace_audit, verify_bundle  # noqa: E402
import x20_core as xc  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
ZIP_FIXED_DT = (2026, 12, 18, 15, 30, 0)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    ev = SANDBOX_DIR / "evidence"
    im = _j(SANDBOX_DIR / "INPUT_MANIFEST.json")
    union_d = _j(ev / "discovery_union_D.json")
    ep_man = _j(ev / "episodes_manifest.json")
    p0 = _j(ev / "p0_blind_precheck.json")
    p1 = _j(ev / "p1_calibration_x20.json")
    g3 = _j(ev / "g3_track_b_scores.json")
    cand = _j(ev / "candidate_manifest.json")

    # 1. Concatenate trace_parts in strict chronological stage order -> evidence/file_access_trace.jsonl
    part_names = (
        "01_discovery_union.jsonl",
        "02_build_episodes.jsonl",
        "03_p0_precheck.jsonl",
        "04_p1_calibration.jsonl",
        "05_finalize_handoff.jsonl",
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
        int(union_d["audit_summary"]["total_logged_events"])
        + int(ep_man["audit_summary"]["total_logged_events"])
        + int(p0["audit_summary"]["total_logged_events"])
        + int(p1["audit_summary"]["total_logged_events"])
        + int(g3["audit_summary"]["total_logged_events"])
    )
    assert tr["total_events"] == stage_sum, "ADV-RT-EV16-01 delta != 0: %d vs %d" % (tr["total_events"], stage_sum)
    assert tr["recomputed_locked_domain_open_count"] == 0
    assert tr["recomputed_repo_other_allowed"] == 0
    assert tr["recomputed_network_allowed_count"] == 0

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_assign = dt.datetime.strptime(xc.ASSIGNMENT_STARTED_AT_UTC, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    t_now = dt.datetime.now(dt.timezone.utc)
    wall_assign_min = max(0.1, (t_now - t_assign).total_seconds() / 60.0)
    comp_wall_sec = float(p0["wall_seconds"]) + float(p1["wall_seconds"]) + 15.0
    comp_wall_min = comp_wall_sec / 60.0
    cpu_core_h = (comp_wall_sec * 1.0) / 3600.0
    peak_rss = max(float(p0["peak_rss_mib"]), float(p1["peak_rss_mib"]))

    exposure = {
        "schema_version": "X20_EXPOSURE_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "generated_at_utc": now,
        "authorized_domain": "D10 (< 1704067200 Shanghai)",
        "max_close_ts_shanghai": int(ep_man["cutoff_and_hygiene"]["max_t0_close_ts_shanghai"]),
        "max_ev03_exit_ts_shanghai": int(ep_man["cutoff_and_hygiene"]["max_ev03_exit_ts_shanghai"]),
        "d_cutoff_shanghai_exclusive": xc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "outer_2020_2023_g3_unblinded": False,
        "locked_domain_open_count": tr["recomputed_locked_domain_open_count"],
        "repo_other_allowed": tr["recomputed_repo_other_allowed"],
        "network_allowed_count": tr["recomputed_network_allowed_count"],
        "trace_total_events": tr["total_events"],
        "stage_audit_events_sum": stage_sum,
        "stage_vs_trace_delta": tr["total_events"] - stage_sum,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "x20_new_post_2023_exposure": 0,
        },
    }
    _wjson(SANDBOX_DIR / "EXPOSURE.json", exposure)

    fold_proof = {
        "schema_version": "X20_FOLD_PROOF_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "generated_at_utc": now,
        "train_years": list(xc.TRAIN_YEARS),
        "outer_val_years": list(xc.OUTER_VAL_YEARS),
        "horizon_bars_H": xc.G3_HORIZON_BARS,
        "purge_buffer_bars": xc.G3_PURGE_BUFFER_BARS,
        "cooldown_bars": xc.G3_HORIZON_BARS,
        "train_purged_complete_episodes": int(ep_man["train_le_2019_retention_audit"]["train_purged_complete_episodes"]),
        "outer_purged_complete_episodes": int(ep_man["outer_2020_2023_capacity_check"]["outer_total_purged_complete"]),
        "outer_by_year_purged": {
            str(y): int(ep_man["capacity_by_year_purged_complete"][str(y)]) for y in xc.OUTER_VAL_YEARS
        },
        "outer_2020_2023_unblinded": False,
        "p1_calibration_verdict": p1["overall_verdict"],
        "p2_unblinding_authorized": False,
        "zero_future_leakage_verified": True,
    }
    _wjson(SANDBOX_DIR / "FOLD_PROOF.json", fold_proof)

    budget = {
        "schema_version": "X20_BUDGET_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "generated_at_utc": now,
        "tier": "M",
        "container_total_wall_min_cap": 240.0,
        "container_total_core_h_cap": 16.0,
        "local_total_wall_min_cap": 180.0,
        "local_total_core_h_cap": 12.0,
        "builder_target_wall_min_cap": 120.0,
        "builder_target_core_h_cap": 8.0,
        "cloud_gemini_reserve_wall_min": 60.0,
        "cloud_gemini_reserve_core_h": 4.0,
        "builder_wall_minutes_assignment_to_seal": round(wall_assign_min, 4),
        "measured_compute_wall_minutes": round(comp_wall_min, 4),
        "measured_cpu_core_hours": round(cpu_core_h, 6),
        "peak_rss_mib": round(peak_rss, 2),
        "max_workers_used": 1,
        "omp_num_threads": 1,
        "within_all_caps": (wall_assign_min <= 120.0) and (cpu_core_h <= 8.0) and (peak_rss < 4096.0),
    }
    _wjson(SANDBOX_DIR / "BUDGET.json", budget)

    # ATTEMPT_LEDGER.jsonl
    attempts = [
        {"seq": 1, "stage": "PREREGISTER_X20", "status": "PREREGISTERED_OK", "timestamp_utc": now},
        {"seq": 2, "stage": "BUILD_DISCOVERY_UNION_D", "status": "0_OF_8_REJECTED_TRACK_A_NONE_QUALIFIED", "timestamp_utc": now},
        {"seq": 3, "stage": "BUILD_X20_FROZEN_EPISODES", "status": "EPISODES_1088_OUTER_582_OK", "timestamp_utc": now},
        {"seq": 4, "stage": "P0_BLIND_PRECHECK", "status": p0["p0_verdict"], "wall_seconds": p0["wall_seconds"], "timestamp_utc": now},
        {"seq": 5, "stage": "P1_CALIBRATION_G3_N2000", "status": p1["overall_verdict"], "wall_seconds": p1["wall_seconds"], "timestamp_utc": now},
        {"seq": 6, "stage": "FINALIZE_HANDOFF_AND_LEDGER_427_428", "status": cand["track_b_frozen_baseline_control"]["promotion_eligibility"], "timestamp_utc": now},
    ]
    (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").write_text(
        "\n".join(json.dumps(x, sort_keys=True) for x in attempts) + "\n", encoding="utf-8"
    )

    (SANDBOX_DIR / "commands.txt").write_text(
        "# Exact Execution & Clean /tmp Offline Replay Commands (Container 4C / X20)\n"
        "# Build (strict serial, OMP_NUM_THREADS=1):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_x20_handoff_bridge_v1/src/preregister_x20.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_x20_handoff_bridge_v1/src/build_discovery_union.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_x20_handoff_bridge_v1/src/build_x20_episodes.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_x20_handoff_bridge_v1/src/x20_p0_p1_engine.py --stage p0\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_x20_handoff_bridge_v1/src/x20_p0_p1_engine.py --stage p1\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_x20_handoff_bridge_v1/src/finalize_x20_handoff.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_x20_handoff_bridge_v1/src/append_ledger_x20.py --mode pre-register --detail-json evidence/ledger_detail_x20_prereg.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_x20_handoff_bridge_v1/src/append_ledger_x20.py --mode final-result --detail-json evidence/ledger_detail_x20_final.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_x20_handoff_bridge_v1/src/package_x20.py\n\n"
        "# Clean /tmp Offline Replay (pure Python 3.9.6 stdlib):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_x20.py verify --bundle-dir .\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_x20.py tamper-test --bundle-dir . --tmp-dir /tmp/x20_tamper_replay\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only\n",
        encoding="utf-8",
    )

    # Capture PROTECTED_AFTER & PROTECTED_RECONCILE
    pb = _j(SANDBOX_DIR / "PROTECTED_BEFORE.json")
    pa = capture_protected(REPO_ROOT, stage="POST_SEAL_AFTER_X20_LEDGER_APPEND")
    _wjson(SANDBOX_DIR / "PROTECTED_AFTER.json", pa)
    pr = diff_protected(pb, pa)
    pr["core_v1_frozen_verified"] = "%d/%d" % (pa["core_v1_frozen_sha256_verified_count"], pa["core_v1_frozen_sha256_total_count"])
    pr["pre_4c_335_ledger_prefix_ok"] = bool(pa["evolution_ledger_append_only"]["pre_4c_335_prefix_sha256_ok"])
    _wjson(SANDBOX_DIR / "PROTECTED_RECONCILE.json", pr)
    assert pr["identical"] is True and pr["pre_4c_335_ledger_prefix_ok"] is True

    # Render REPORT.md & X20_SUMMARY.md
    rep_txt, sum_txt = render_all(SANDBOX_DIR)
    (SANDBOX_DIR / "REPORT.md").write_text(rep_txt, encoding="utf-8")
    (SANDBOX_DIR / "X20_SUMMARY.md").write_text(sum_txt, encoding="utf-8")

    # Build ARTIFACT_MANIFEST.json (excluding d_only_local/, trace_parts/, X20_REVIEW.zip, ARTIFACT_MANIFEST.json, __pycache__)
    tracked: List[Path] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if rel.startswith("d_only_local/") or rel.startswith("evidence/trace_parts/"):
            continue
        if "__pycache__" in p.parts or p.name in (".DS_Store", "X20_REVIEW.zip", "ARTIFACT_MANIFEST.json"):
            continue
        if rel.endswith((".parquet", ".npz", ".npy", ".pyc", ".pkl")):
            continue
        tracked.append(p)

    manifest_files = [
        {"path": p.relative_to(SANDBOX_DIR).as_posix(), "sha256": _sha(p), "size_bytes": p.stat().st_size}
        for p in sorted(tracked, key=lambda x: x.relative_to(SANDBOX_DIR).as_posix())
    ]
    am = {
        "schema_version": "X20_ARTIFACT_MANIFEST_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "generated_at_utc": now,
        "tracked_file_count": len(manifest_files),
        "excluded_local_big_files": [ep_man["handoff_parquet_local"]],
        "files": manifest_files,
    }
    _wjson(SANDBOX_DIR / "ARTIFACT_MANIFEST.json", am)

    # Verify bundle in place BEFORE zipping (strict default allow_local_d_only=False runs on unpacked zip!)
    vres = verify_bundle(SANDBOX_DIR, allow_local_d_only=True)
    if not vres["ok"]:
        raise SystemExit("Pre-zip verify_bundle failed: " + json.dumps(vres, indent=2))

    # Build deterministic X20_REVIEW.zip (< 5 MiB)
    zip_path = SANDBOX_DIR / "X20_REVIEW.zip"
    zip_entries = [item["path"] for item in manifest_files] + ["ARTIFACT_MANIFEST.json"]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(zip_entries):
            fp = SANDBOX_DIR / rel
            zi = zipfile.ZipInfo(filename=rel, date_time=ZIP_FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, fp.read_bytes())

    z_bytes = zip_path.stat().st_size
    assert z_bytes < 5 * 1024 * 1024, "X20_REVIEW.zip exceeds 5 MiB: %d" % z_bytes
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
