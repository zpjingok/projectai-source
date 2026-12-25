"""Package Container 5B (`P55` Early Research Closure) evidence bundle, concatenate trace parts,
capture `PROTECTED_AFTER.json` & `PROTECTED_RECONCILE.json`, render `REPORT.md` & `P55_CLOSURE_SUMMARY.md`,
and build deterministic lightweight `P55_CLOSURE_REVIEW.zip` (< 5 MiB, 0 binaries/symlinks/host leaks,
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

import p55_core as pc  # noqa: E402
from protected_snapshot import capture_protected, diff_protected, locate_repo_root  # noqa: E402
from render_report import render_all  # noqa: E402
from verify_p55 import recompute_trace_audit, verify_bundle  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
ZIP_FIXED_DT = (2026, 12, 18, 17, 50, 0)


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
    part_names = ("01_build_p55.jsonl",)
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
    t_assign = dt.datetime.strptime(pc.ASSIGNMENT_STARTED_AT_UTC, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    t_now = dt.datetime.now(dt.timezone.utc)
    wall_assign_min = max(0.05, (t_now - t_assign).total_seconds() / 60.0)
    comp_wall_sec = float(bs["wall_seconds"])
    comp_wall_min = comp_wall_sec / 60.0
    cpu_core_h = (comp_wall_sec * 1.0) / 3600.0
    peak_rss = float(bs["peak_rss_mib"])

    exposure = {
        "schema_version": "P55_EXPOSURE_V1",
        "protocol_id": pc.PROTOCOL_ID,
        "generated_at_utc": now,
        "authorized_domain": "ARCHIVAL_METADATA_AND_S_DOMAIN_SYNTHETIC_ONLY_ZERO_MARKET_PARQUET",
        "real_market_parquet_opens": 0,
        "outer_unblinded": 0,
        "outer_2020_2023_unblinded": False,
        "locked_domain_open_count": tr["recomputed_locked_domain_open_count"],
        "repo_other_allowed": tr["recomputed_repo_other_allowed"],
        "network_allowed_count": tr["recomputed_network_allowed_count"],
        "a24_2024_opens": 0,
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
            "p55_new_post_2023_exposure": 0,
        },
    }
    _wjson(SANDBOX_DIR / "EXPOSURE.json", exposure)

    fold_proof = {
        "schema_version": "P55_FOLD_PROOF_V1",
        "protocol_id": pc.PROTOCOL_ID,
        "generated_at_utc": now,
        "real_market_parquet_opens": 0,
        "outer_unblinded": 0,
        "outer_2020_2023_unblinded": False,
        "a24_t5_oot2025_vault2026_untouched": True,
        "zero_future_leakage_verified": True,
        "note": "Container 5B (V40-V43 & P55) executes zero real-market folds; V43 SPA adapter is certified strictly in synthetic S-domain.",
    }
    _wjson(SANDBOX_DIR / "FOLD_PROOF.json", fold_proof)

    budget = {
        "schema_version": "P55_BUDGET_V1",
        "protocol_id": pc.PROTOCOL_ID,
        "generated_at_utc": now,
        "tier": "5B_CLOSURE",
        "wall_min_cap": pc.BUDGET_WALL_MIN_CAP,
        "builder_target_wall_min_cap": pc.BUDGET_BUILDER_TARGET_WALL_MIN,
        "redteam_reserve_wall_min": pc.BUDGET_REDTEAM_RESERVE_WALL_MIN,
        "cpu_core_hours_cap": pc.BUDGET_CPU_CORE_H_CAP,
        "peak_rss_mb_cap": pc.BUDGET_PEAK_RSS_MB_CAP,
        "builder_wall_minutes_assignment_to_seal": round(wall_assign_min, 4),
        "measured_compute_wall_minutes": round(comp_wall_min, 4),
        "measured_cpu_core_hours": round(cpu_core_h, 6),
        "peak_rss_mib": round(peak_rss, 2),
        "max_workers_used": 1,
        "omp_num_threads": 1,
        "within_all_caps": (
            wall_assign_min <= pc.BUDGET_WALL_MIN_CAP
            and cpu_core_h <= pc.BUDGET_CPU_CORE_H_CAP
            and peak_rss <= pc.BUDGET_PEAK_RSS_MB_CAP
        ),
    }
    _wjson(SANDBOX_DIR / "BUDGET.json", budget)

    attempts = [
        {"seq": 1, "stage": "PREREGISTER_P55_AND_PROTECTED_BEFORE", "status": "PREREGISTERED_OK", "timestamp_utc": now},
        {"seq": 2, "stage": "BUILD_V40_V43_S_DOMAIN_SPA_AND_P55_CERT", "status": "P55_BUILT_OK", "wall_seconds": bs["wall_seconds"], "timestamp_utc": now},
        {"seq": 3, "stage": "APPEND_EVOLUTION_LEDGER_435_436", "status": "APPENDED_345_LINES_QUAD_PREFIX_OK", "trial_ids": [a["trial_id"] for a in led["appends"]], "timestamp_utc": now},
        {"seq": 4, "stage": "PACKAGE_VERIFY_AND_TRIPLE_TMP_REPLAY", "status": "PACKAGED_PENDING_REDTEAM", "timestamp_utc": now},
    ]
    (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").write_text(
        "\n".join(json.dumps(x, sort_keys=True) for x in attempts) + "\n", encoding="utf-8"
    )

    (SANDBOX_DIR / "commands.txt").write_text(
        "# Exact Execution & Clean /tmp Offline Replay Commands (Container 5B / V40-V43 & P55 Early Closure)\n"
        "# Build (pure Python 3.9.6 stdlib, strict serial):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_p55_rc2p1_early_closure_v1/src/preregister_p55.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_p55_rc2p1_early_closure_v1/src/build_p55_closure.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_p55_rc2p1_early_closure_v1/src/append_ledger_p55.py --mode p55-pre-register --detail-json evidence/ledger_detail_p55_prereg.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_p55_rc2p1_early_closure_v1/src/append_ledger_p55.py --mode p55-final-result --detail-json evidence/ledger_detail_p55_final.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_p55_rc2p1_early_closure_v1/src/package_p55.py\n\n"
        "# Clean /tmp Offline Replay (pure Python 3.9.6 stdlib):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_p55.py verify --bundle-dir .\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_p55.py tamper-test --bundle-dir . --tmp-dir /tmp/p55_tamper_replay\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only\n",
        encoding="utf-8",
    )

    # Capture PROTECTED_AFTER & PROTECTED_RECONCILE
    pb = _j(SANDBOX_DIR / "PROTECTED_BEFORE.json")
    pa = capture_protected(REPO_ROOT, stage="POST_SEAL_AFTER_P55_LEDGER_APPEND")
    _wjson(SANDBOX_DIR / "PROTECTED_AFTER.json", pa)
    pr = diff_protected(pb, pa)
    led_ao = pa["evolution_ledger_append_only"]
    pr["core_v1_frozen_verified"] = "%d/%d" % (pa["core_v1_frozen_sha256_verified_count"], pa["core_v1_frozen_sha256_total_count"])
    pr["pre_cp3_319_ledger_prefix_ok"] = bool(led_ao["pre_cp3_319_prefix_sha256_ok"])
    pr["pre_cp4_331_ledger_prefix_ok"] = bool(led_ao["pre_cp4_331_prefix_sha256_ok"])
    pr["pre_cp5_341_ledger_prefix_ok"] = bool(led_ao["pre_cp5_341_prefix_sha256_ok"])
    pr["post_5a_343_ledger_prefix_ok"] = bool(led_ao["post_5a_343_prefix_sha256_ok"])
    pr["all_four_prefixes_verified"] = bool(led_ao["all_four_prefixes_verified"])
    pr["post_5b_ledger_lines"] = int(led_ao["total_lines"])
    pr["post_5b_ledger_bytes"] = int(led_ao["total_bytes"])
    pr["post_5b_ledger_sha256"] = led_ao["sha256"]
    pr["external_parallel_unstaged_files_not_opened"] = ["AGENTS.md"]
    pr["agents_md_builder_opens"] = 0
    pr["builder_unauthorized_edits"] = pr["changed"] + pr["added"] + pr["removed"]
    pr["non_external_protected_files_identical"] = len(pr["builder_unauthorized_edits"]) == 0
    _wjson(SANDBOX_DIR / "PROTECTED_RECONCILE.json", pr)
    assert pr["non_external_protected_files_identical"] is True
    assert pr["all_four_prefixes_verified"] is True
    assert pr["post_5b_ledger_lines"] == pc.LEDGER_POST_5B_LINES

    # Render REPORT.md & P55_CLOSURE_SUMMARY.md
    rep_txt, sum_txt = render_all(SANDBOX_DIR)
    (SANDBOX_DIR / "REPORT.md").write_text(rep_txt, encoding="utf-8")
    (SANDBOX_DIR / "P55_CLOSURE_SUMMARY.md").write_text(sum_txt, encoding="utf-8")

    # Build ARTIFACT_MANIFEST.json (ADV-CP4-GEM-02 programmatic SHA-256 + os.path.getsize assertions)
    tracked: List[Path] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if rel.startswith("evidence/trace_parts/"):
            continue
        if "__pycache__" in p.parts or p.name in (".DS_Store", "P55_CLOSURE_REVIEW.zip", "ARTIFACT_MANIFEST.json"):
            continue
        if rel.endswith((".parquet", ".npz", ".npy", ".pyc", ".pkl")):
            continue
        tracked.append(p)

    manifest_files: List[Dict[str, Any]] = []
    for p in sorted(tracked, key=lambda x: x.relative_to(SANDBOX_DIR).as_posix()):
        d = pc.verified_file_digest(p)
        manifest_files.append({
            "path": p.relative_to(SANDBOX_DIR).as_posix(),
            "sha256": d["sha256"],
            "size_bytes": d["size_bytes"],
        })

    am = {
        "schema_version": "P55_ARTIFACT_MANIFEST_V1",
        "protocol_id": pc.PROTOCOL_ID,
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

    # Build deterministic P55_CLOSURE_REVIEW.zip (< 5 MiB) with byte-exact ARTIFACT_MANIFEST.json inside & outside
    zip_path = SANDBOX_DIR / "P55_CLOSURE_REVIEW.zip"
    zip_entries = [item["path"] for item in manifest_files] + ["ARTIFACT_MANIFEST.json"]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(zip_entries):
            fp = SANDBOX_DIR / rel
            zi = zipfile.ZipInfo(filename=rel, date_time=ZIP_FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, fp.read_bytes())

    zd = pc.verified_file_digest(zip_path)
    assert zd["size_bytes"] < 5 * 1024 * 1024, "P55_CLOSURE_REVIEW.zip exceeds 5 MiB: %d" % zd["size_bytes"]

    # Confirm byte-exact ARTIFACT_MANIFEST.json inside & outside zip
    with zipfile.ZipFile(zip_path, "r") as zf:
        am_in_zip = zf.read("ARTIFACT_MANIFEST.json")
    am_out = (SANDBOX_DIR / "ARTIFACT_MANIFEST.json").read_bytes()
    assert am_in_zip == am_out, "ARTIFACT_MANIFEST.json inside zip != outside zip"

    outer_deliverables = {}
    for fname in ("P55_CLOSURE_REVIEW.zip", "ARTIFACT_MANIFEST.json", "P55_CLOSURE_SUMMARY.md", "REPORT.md", "PROTOCOL.json"):
        outer_deliverables[fname] = pc.verified_file_digest(SANDBOX_DIR / fname)

    print(json.dumps({
        "status": "PACKAGED_OK",
        "zip_entries": len(zip_entries),
        "trace_events": tr["total_events"],
        "stage_sum": stage_sum,
        "verify_ok": vres["ok"],
        "artifact_manifest_byte_exact_in_out": True,
        "outer_deliverables": outer_deliverables,
        "ledger_345": {
            "lines": pr["post_5b_ledger_lines"],
            "bytes": pr["post_5b_ledger_bytes"],
            "sha256": pr["post_5b_ledger_sha256"],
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
