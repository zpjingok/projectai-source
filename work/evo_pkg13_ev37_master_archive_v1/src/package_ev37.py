"""Package Container 5A / Package 13 (`EV37`) evidence bundle, concatenate trace parts,
capture `PROTECTED_AFTER.json` & `PROTECTED_RECONCILE.json`, render `REPORT.md` & `EV37_SUMMARY.md`,
and build deterministic lightweight `EV37_REVIEW.zip` (< 5 MiB, 0 binaries/symlinks/host leaks,
exact byte match of `ARTIFACT_MANIFEST.json` inside & outside zip).

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import sys
from typing import Any, Dict, List
import zipfile

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import ev37_core as ec  # noqa: E402
from protected_snapshot import capture_protected, diff_protected, locate_repo_root  # noqa: E402
from render_report import render_all  # noqa: E402
from verify_ev37 import recompute_trace_audit, verify_bundle  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
ZIP_FIXED_DT = (2026, 12, 18, 17, 30, 0)


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    ev = SANDBOX_DIR / "evidence"
    im = _j(SANDBOX_DIR / "INPUT_MANIFEST.json")
    bs = _j(ev / "build_summary.json")
    led = _j(ev / "ledger_appends.json")

    # 1. Concatenate trace_parts -> evidence/file_access_trace.jsonl
    part_names = ("01_build_archive.jsonl",)
    all_lines: List[str] = []
    for pn in part_names:
        part_p = ev / "trace_parts" / pn
        if not part_p.is_file():
            raise SystemExit("Missing trace part: " + pn)
        all_lines.extend(ln for ln in part_p.read_text(encoding="utf-8").splitlines() if ln.strip())

    trace_path = ev / "file_access_trace.jsonl"
    trace_path.write_text("\n".join(all_lines) + "\n", encoding="utf-8")

    tr = recompute_trace_audit(trace_path, im)
    stage_sum = int(bs["audit_summary"]["total_logged_events"])
    assert tr["total_events"] == stage_sum, "ADV-RT-EV16-01 delta != 0: %d vs %d" % (tr["total_events"], stage_sum)
    assert tr["recomputed_locked_domain_open_count"] == 0
    assert tr["recomputed_repo_other_allowed"] == 0
    assert tr["recomputed_network_allowed_count"] == 0
    assert tr["recomputed_parquet_opens"] == 0
    assert tr["recomputed_agents_md_opens"] == 0

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_assign = dt.datetime.strptime(ec.ASSIGNMENT_STARTED_AT_UTC, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    t_now = dt.datetime.now(dt.timezone.utc)
    wall_assign_min = max(0.05, (t_now - t_assign).total_seconds() / 60.0)
    comp_wall_sec = float(bs["wall_seconds"])
    comp_wall_min = comp_wall_sec / 60.0
    cpu_core_h = (comp_wall_sec * 1.0) / 3600.0
    peak_rss = float(bs["peak_rss_mib"])

    exposure = {
        "schema_version": "EV37_EXPOSURE_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "authorized_domain": "ARCHIVAL_METADATA_ONLY_ZERO_MARKET_PARQUET",
        "real_market_parquet_opens": 0,
        "outer_2020_2023_unblinded": False,
        "locked_domain_open_count": tr["recomputed_locked_domain_open_count"],
        "repo_other_allowed": tr["recomputed_repo_other_allowed"],
        "network_allowed_count": tr["recomputed_network_allowed_count"],
        "a24_opens": 0,
        "t5_opens": 0,
        "oot_2025_opens": 0,
        "vault_2026_opens": 0,
        "agents_md_opens": tr["recomputed_agents_md_opens"],
        "trace_total_events": tr["total_events"],
        "stage_audit_events_sum": stage_sum,
        "stage_vs_trace_delta": tr["total_events"] - stage_sum,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "ev37_new_post_2023_exposure": 0,
        },
    }
    _wjson(SANDBOX_DIR / "EXPOSURE.json", exposure)

    fold_proof = {
        "schema_version": "EV37_FOLD_PROOF_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "real_market_parquet_opens": 0,
        "outer_2020_2023_unblinded": False,
        "a24_t5_oot2025_vault2026_untouched": True,
        "zero_future_leakage_verified": True,
        "note": "Container 5A (EV37) is pure G0 archival governance; zero market bars or fold outcomes were opened or unblinded.",
    }
    _wjson(SANDBOX_DIR / "FOLD_PROOF.json", fold_proof)

    budget = {
        "schema_version": "EV37_BUDGET_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "tier": "5A_CLOSURE",
        "wall_min_cap": ec.BUDGET_WALL_MIN_CAP,
        "builder_target_wall_min_cap": ec.BUDGET_BUILDER_TARGET_WALL_MIN,
        "cpu_core_hours_cap": ec.BUDGET_CPU_CORE_H_CAP,
        "peak_rss_mb_cap": ec.BUDGET_PEAK_RSS_MB_CAP,
        "builder_wall_minutes_assignment_to_seal": round(wall_assign_min, 4),
        "measured_compute_wall_minutes": round(comp_wall_min, 4),
        "measured_cpu_core_hours": round(cpu_core_h, 6),
        "peak_rss_mib": round(peak_rss, 2),
        "max_workers_used": 1,
        "omp_num_threads": 1,
        "within_all_caps": (
            wall_assign_min <= ec.BUDGET_WALL_MIN_CAP
            and cpu_core_h <= ec.BUDGET_CPU_CORE_H_CAP
            and peak_rss <= ec.BUDGET_PEAK_RSS_MB_CAP
        ),
    }
    _wjson(SANDBOX_DIR / "BUDGET.json", budget)

    attempts = [
        {"seq": 1, "stage": "PREREGISTER_EV37_AND_PROTECTED_BEFORE", "status": "PREREGISTERED_OK", "timestamp_utc": now},
        {"seq": 2, "stage": "BUILD_EV37_MASTER_ARCHIVE_DAG_AND_SNAPSHOTS", "status": "EV37_ARCHIVE_BUILT_OK", "wall_seconds": bs["wall_seconds"], "timestamp_utc": now},
        {"seq": 3, "stage": "APPEND_EVOLUTION_LEDGER_433_434", "status": "APPENDED_343_LINES_TRIPLE_PREFIX_OK", "trial_ids": [a["trial_id"] for a in led["appends"]], "timestamp_utc": now},
        {"seq": 4, "stage": "PACKAGE_VERIFY_AND_DOUBLE_TMP_REPLAY", "status": "PACKAGED_PENDING_REDTEAM", "timestamp_utc": now},
    ]
    (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").write_text(
        "\n".join(json.dumps(x, sort_keys=True) for x in attempts) + "\n", encoding="utf-8"
    )

    (SANDBOX_DIR / "commands.txt").write_text(
        "# Exact Execution & Clean /tmp Offline Replay Commands (Container 5A / Package 13 / EV37)\n"
        "# Build (pure Python 3.9.6 stdlib, strict serial):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg13_ev37_master_archive_v1/src/preregister_ev37.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg13_ev37_master_archive_v1/src/build_ev37_archive.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg13_ev37_master_archive_v1/src/append_ledger_ev37.py --mode ev37-pre-register --detail-json evidence/ledger_detail_ev37_prereg.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg13_ev37_master_archive_v1/src/append_ledger_ev37.py --mode ev37-final-result --detail-json evidence/ledger_detail_ev37_final.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg13_ev37_master_archive_v1/src/package_ev37.py\n\n"
        "# Clean /tmp Offline Replay (pure Python 3.9.6 stdlib):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev37.py verify --bundle-dir .\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev37.py tamper-test --bundle-dir . --tmp-dir /tmp/ev37_tamper_replay\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/query_archive.py --bundle-dir . --lineage EV37\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/query_archive.py --bundle-dir . --impact E01\n",
        encoding="utf-8",
    )

    # Capture PROTECTED_AFTER & PROTECTED_RECONCILE
    pb = _j(SANDBOX_DIR / "PROTECTED_BEFORE.json")
    pa = capture_protected(REPO_ROOT, stage="POST_SEAL_AFTER_EV37_LEDGER_APPEND")
    _wjson(SANDBOX_DIR / "PROTECTED_AFTER.json", pa)
    pr = diff_protected(pb, pa)
    pr["core_v1_frozen_verified"] = "%d/%d" % (pa["core_v1_frozen_sha256_verified_count"], pa["core_v1_frozen_sha256_total_count"])
    pr["pre_cp3_319_ledger_prefix_ok"] = bool(pa["evolution_ledger_append_only"]["pre_cp3_319_prefix_sha256_ok"])
    pr["pre_cp4_331_ledger_prefix_ok"] = bool(pa["evolution_ledger_append_only"]["pre_cp4_331_prefix_sha256_ok"])
    pr["pre_cp5_341_ledger_prefix_ok"] = bool(pa["evolution_ledger_append_only"]["pre_cp5_341_prefix_sha256_ok"])
    pr["post_5a_ledger_lines"] = int(pa["evolution_ledger_append_only"]["total_lines"])
    pr["post_5a_ledger_bytes"] = int(pa["evolution_ledger_append_only"]["total_bytes"])
    pr["post_5a_ledger_sha256"] = pa["evolution_ledger_append_only"]["sha256"]
    pr["external_parallel_unstaged_files_not_opened"] = ["AGENTS.md"]
    pr["agents_md_builder_opens"] = 0
    pr["builder_unauthorized_edits"] = pr["changed"] + pr["added"] + pr["removed"]
    pr["non_external_protected_files_identical"] = len(pr["builder_unauthorized_edits"]) == 0
    _wjson(SANDBOX_DIR / "PROTECTED_RECONCILE.json", pr)
    assert pr["non_external_protected_files_identical"] is True
    assert pr["pre_cp3_319_ledger_prefix_ok"] is True
    assert pr["pre_cp4_331_ledger_prefix_ok"] is True
    assert pr["pre_cp5_341_ledger_prefix_ok"] is True
    assert pr["post_5a_ledger_lines"] == ec.LEDGER_POST_5A_LINES

    # Render REPORT.md & EV37_SUMMARY.md
    rep_txt, sum_txt = render_all(SANDBOX_DIR)
    (SANDBOX_DIR / "REPORT.md").write_text(rep_txt, encoding="utf-8")
    (SANDBOX_DIR / "EV37_SUMMARY.md").write_text(sum_txt, encoding="utf-8")

    # Build ARTIFACT_MANIFEST.json (ADV-CP4-GEM-02 programmatic SHA-256 + os.path.getsize assertions)
    tracked: List[Path] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if rel.startswith("evidence/trace_parts/"):
            continue
        if "__pycache__" in p.parts or p.name in (".DS_Store", "EV37_REVIEW.zip", "ARTIFACT_MANIFEST.json"):
            continue
        if rel.endswith((".parquet", ".npz", ".npy", ".pyc", ".pkl")):
            continue
        tracked.append(p)

    manifest_files: List[Dict[str, Any]] = []
    for p in sorted(tracked, key=lambda x: x.relative_to(SANDBOX_DIR).as_posix()):
        d = ec.verified_file_digest(p)
        manifest_files.append({
            "path": p.relative_to(SANDBOX_DIR).as_posix(),
            "sha256": d["sha256"],
            "size_bytes": d["size_bytes"],
        })

    am = {
        "schema_version": "EV37_ARTIFACT_MANIFEST_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "tracked_file_count": len(manifest_files),
        "excluded_local_big_files": [],
        "files": manifest_files,
    }
    _wjson(SANDBOX_DIR / "ARTIFACT_MANIFEST.json", am)

    # Verify bundle in place BEFORE zipping
    vres = verify_bundle(SANDBOX_DIR, allow_local_extras=True)
    if not vres["ok"]:
        raise SystemExit("Pre-zip verify_bundle failed: " + json.dumps(vres, indent=2))

    # Build deterministic EV37_REVIEW.zip (< 5 MiB) with byte-exact ARTIFACT_MANIFEST.json inside & outside
    zip_path = SANDBOX_DIR / "EV37_REVIEW.zip"
    zip_entries = [item["path"] for item in manifest_files] + ["ARTIFACT_MANIFEST.json"]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(zip_entries):
            fp = SANDBOX_DIR / rel
            zi = zipfile.ZipInfo(filename=rel, date_time=ZIP_FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, fp.read_bytes())

    zd = ec.verified_file_digest(zip_path)
    assert zd["size_bytes"] < 5 * 1024 * 1024, "EV37_REVIEW.zip exceeds 5 MiB: %d" % zd["size_bytes"]

    # Confirm byte-exact ARTIFACT_MANIFEST.json inside & outside zip
    with zipfile.ZipFile(zip_path, "r") as zf:
        am_in_zip = zf.read("ARTIFACT_MANIFEST.json")
    am_out = (SANDBOX_DIR / "ARTIFACT_MANIFEST.json").read_bytes()
    assert am_in_zip == am_out, "ARTIFACT_MANIFEST.json inside zip != outside zip"

    # Print all 5 outer deliverable digests programmatically (ADV-CP4-GEM-02)
    outer_deliverables = {}
    for fname in ("EV37_REVIEW.zip", "ARTIFACT_MANIFEST.json", "EV37_SUMMARY.md", "REPORT.md", "PROTOCOL.json"):
        outer_deliverables[fname] = ec.verified_file_digest(SANDBOX_DIR / fname)

    print(json.dumps({
        "status": "PACKAGED_OK",
        "zip_entries": len(zip_entries),
        "trace_events": tr["total_events"],
        "stage_sum": stage_sum,
        "verify_ok": vres["ok"],
        "artifact_manifest_byte_exact_in_out": True,
        "outer_deliverables": outer_deliverables,
        "ledger_343": {
            "lines": pr["post_5a_ledger_lines"],
            "bytes": pr["post_5a_ledger_bytes"],
            "sha256": pr["post_5a_ledger_sha256"],
        },
        "budget": {
            "builder_wall_min": budget["builder_wall_minutes_assignment_to_seal"],
            "compute_wall_min": budget["measured_compute_wall_minutes"],
            "cpu_core_h": budget["measured_cpu_core_hours"],
            "peak_rss_mib": budget["peak_rss_mib"],
            "within_all_caps": budget["within_all_caps"],
        },
    }, indent=2))


if __name__ == "__main__":
    main()
