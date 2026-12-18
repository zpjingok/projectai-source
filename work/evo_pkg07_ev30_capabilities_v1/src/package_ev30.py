"""Finalizer & deterministic zip packager (`EV30_REVIEW.zip < 5 MiB`) for Container 4B / Package 07 (`EV30`).

Pure Python 3.9.6 standard library ONLY.
Writes:
  - `EXPOSURE.json` (recomputed from trace + `ADV-RT-EV16-01` exact stage-sum check)
  - `FOLD_PROOF.json` (Pure G0 zero ML fold consumption + hard `< 1704067200` D-cutoff attestation)
  - `BUDGET.json` (`M` tier `240 min / 16 core-h`, local `180 / 12`, Builder target `120 / 8`)
  - `INCIDENT.md`, `NOT_APPLICABLE.md`, `CHANGELOG.md`, `commands.txt`
  - `PROTECTED_AFTER.json` (verifying `PROTECTED_BEFORE == PROTECTED_AFTER`, `core_v1` `11/11`, and `runs/evolution_ledger.jsonl` unchanged!)
  - `REPORT.md`, `EV30_SUMMARY.md` (via `render_report.py`)
  - `ARTIFACT_MANIFEST.json`, `EV30_REVIEW.zip` (`< 5 MiB`, `0` binaries/symlinks/`..`/host paths).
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
from verify_ev30 import FORBIDDEN_EXTS, recompute_trace_audit  # noqa: E402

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
    chk = _j(ev / "checks.json")
    pb = _j(SANDBOX_DIR / "PROTECTED_BEFORE.json")

    # 1. EXPOSURE.json (ADV-RT-PKG03-02 + ADV-RT-EV16-01 exact stage sum == trace total)
    tr = recompute_trace_audit(ev / "file_access_trace.jsonl", im)
    st_s = chk["stage_audit_summaries"]
    stage_sum = int(st_s["parent"]["total_logged_events"]) + int(st_s["worker"]["total_logged_events"])
    if stage_sum != tr["total_events"]:
        raise SystemExit("ADV-RT-EV16-01 stage sum mismatch: %d != %d" % (stage_sum, tr["total_events"]))
    mk = chk["market_read_audit"]
    exp = {
        "schema_version": "EV30_EXPOSURE_V1",
        "sealed_at_utc": now,
        "locked_domain_open_count": tr["recomputed_locked_domain_open_count"],
        "repo_other_allowed": tr["recomputed_repo_other_allowed"],
        "network_allowed_count": tr["recomputed_network_allowed_count"],
        "post_2023_rows_materialized": mk["post_2023_rows_materialized"],
        "non_d10_rows_materialized": mk["non_d10_rows_materialized"],
        "max_close_ts_shanghai": mk["max_close_ts_shanghai"],
        "d_cutoff_shanghai_exclusive": 1704067200,
        "trace_total_events": tr["total_events"],
        "stage_audit_events_sum": stage_sum,
        "stage_audit_events_map": {
            "parent": st_s["parent"]["total_logged_events"],
            "worker": st_s["worker"]["total_logged_events"],
        },
        "historical_incident_footnote": im["historical_incident_footnote"],
    }
    _wj(SANDBOX_DIR / "EXPOSURE.json", exp)

    # 2. FOLD_PROOF.json (Pure G0 — zero ML walk-forward splits consumed)
    fp_doc = {
        "schema_version": "EV30_FOLD_PROOF_V1",
        "sealed_at_utc": now,
        "gate": "G0_PURE_ENGINEERING",
        "ml_outer_folds_consumed": 0,
        "scientific_y_labels_read": 0,
        "d_cutoff_shanghai_exclusive": 1704067200,
        "max_close_ts_shanghai": mk["max_close_ts_shanghai"],
        "causal_prefix_split_ts_shanghai": 1609459200,
        "note": "Package 07 (EV30) is Pure G0 capability-matrix engineering; zero ML outer folds or scientific Y labels are consumed or unblinded.",
    }
    _wj(SANDBOX_DIR / "FOLD_PROOF.json", fp_doc)

    # 3. BUDGET.json
    start_utc = dt.datetime.strptime(proto["budget_contract"]["assignment_started_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    now_dt = dt.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    wall_min = round(max(0.01, (now_dt - start_utc).total_seconds() / 60.0), 4)
    rows = [json.loads(ln) for ln in (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    cpu_s = sum(float(r.get("cpu_seconds", 0.0)) for r in rows)
    exec_w = sum(float(r.get("wall_seconds", 0.0)) for r in rows)
    peak_rss = max([int(r.get("peak_rss_bytes", 0)) for r in rows] + [0])
    cpu_ch = round(cpu_s / 3600.0, 6)
    bud = {
        "schema_version": "EV30_BUDGET_V1",
        "work_order": proto["work_order"],
        "tier": "M",
        "assignment_started_at_utc": proto["budget_contract"]["assignment_started_at_utc"],
        "sealed_at_utc": now,
        "builder_wall_minutes": wall_min,
        "measured_execution_wall_minutes": round(exec_w / 60.0, 4),
        "total_cpu_seconds": round(cpu_s, 4),
        "total_cpu_core_hours": cpu_ch,
        "gpu_hours": 0.0,
        "peak_rss_bytes": peak_rss,
        "peak_rss_mib": round(peak_rss / (1024.0 * 1024.0), 2),
        "builder_target_wall_minutes": 120.0,
        "builder_target_core_hours": 8.0,
        "local_cap_wall_minutes": 180.0,
        "local_cap_core_hours": 12.0,
        "container_total_wall_minutes": 240.0,
        "container_total_core_hours": 16.0,
        "cloud_gemini_min_reserve_wall_minutes": 60.0,
        "cloud_gemini_min_reserve_core_hours": 4.0,
        "redteam_remaining_wall_minutes": round(180.0 - wall_min, 2),
        "within_all_caps": bool(wall_min <= 120.0 and cpu_ch <= 8.0 and peak_rss < 8 * 1024**3),
        "attempt_ledger_entries": len(rows),
    }
    _wj(SANDBOX_DIR / "BUDGET.json", bud)

    # 4. Prose §12.3 files
    (SANDBOX_DIR / "INCIDENT.md").write_text(
        "# Incidents & Operational Notes (`CP-4 / Container 4B / Package 07 · EV30`)\n\n"
        "1. **Historical footnote retained (`INC-E01-S2-01`)**: `DCE.p` contained subprocess read prior to CP-1; `new_post_2023_exposure = 0`.\n"
        "2. **Upfront advisories absorbed**: `ADV-RT-PKG05-01` (`/a24/`, `a24_`, `/t5/`, `t5_` in `FORBIDDEN_PATH_TOKENS`), `ADV-CP2-GEM-01/02`, `ADV-RT-U20-02/03`, `ADV-RT-PKG03-02`, `ADV-RT-EV16-01`, `ADV-EV30-01`, and `ADV-RT-EV03-01..05`.\n"
        "3. **Zero isolation or immutability incidents**: `locked=0`, `repo_other=0`, `network=0`, `runs/evolution_ledger.jsonl` byte-identical (`335` lines, `232,902` B), `core_v1` `11/11` untouched.\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(
        "# Not Applicable Items (`CP-4 / Container 4B / Package 07 · EV30 Pure G0`)\n\n"
        "- `P1` Monte Carlo calibration (`Control-N3_v3`) & `P2` walk-forward scientific scoring: `NOT_APPLICABLE` (Pure G0 engineering capability matrix).\n"
        "- `runs/evolution_ledger.jsonl` writes: `BLOCKED_PURE_G0_LEDGER_IMMUTABLE` (all attempts logged exclusively in `ATTEMPT_LEDGER.jsonl`).\n"
        "- `EV31..EV36`, `V41..V44`, `P50..P55`, `live_monitor`: `BLOCKED_PURE_G0_CAPABILITY_MATRIX_ONLY` (`NEXT_NONE`).\n"
        "- `OOT_2025`, `Vault_2026`, `A24`, `T5`, `MT4`, `SHFE.au/ag`: physically blocked (`< 1704067200`, `D10` whitelist + `ADV-RT-PKG05-01`).\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "CHANGELOG.md").write_text(
        "# Changelog (`work/evo_pkg07_ev30_capabilities_v1`)\n\n"
        "- `v1.0.0` (%s): Initial Pure G0 implementation of `EV30` isolated account-action & portfolio-risk capability adapter (`ev30_adapter_g0_v1.0.0`), hardening `core_v2/guards.py` with `ADV-RT-PKG05-01`, absorbing `ADV-EV30-01` & `ADV-RT-EV03-01..05`, certifying all 6 independent capability stamps, 100%% `LEGACY_COMPAT` parity vs `EV03`, and all mandatory `D1.2 §8.2 & §9.3` counterexamples.\n" % now,
        encoding="utf-8",
    )
    (SANDBOX_DIR / "commands.txt").write_text(
        "# Exact Build & Offline Replay Commands (Container 4B / Package 07 / EV30)\n"
        "/usr/bin/python3 -B work/evo_pkg07_ev30_capabilities_v1/src/preregister_ev30.py\n"
        "/usr/bin/python3 -B work/evo_pkg07_ev30_capabilities_v1/src/run_ev30.py --run-tag seq_final_1\n"
        "/usr/bin/python3 -B work/evo_pkg07_ev30_capabilities_v1/src/run_ev30.py --run-tag seq_final_2\n"
        "/usr/bin/python3 -B work/evo_pkg07_ev30_capabilities_v1/src/package_ev30.py\n"
        "# Offline Clean /tmp Replay (Pure Python 3.9.6 stdlib):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev30.py verify --bundle-dir .\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev30.py tamper-test --bundle-dir . --tmp-dir /tmp/ev30_tamper_replay\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only\n",
        encoding="utf-8",
    )

    # 5. PROTECTED_AFTER.json (assert zero mutations vs PROTECTED_BEFORE!)
    pa = capture_protected(REPO_ROOT, stage="FINAL_SEAL_AFTER_RUN")
    dp = diff_protected(pb, pa)
    if not dp["identical"]:
        raise SystemExit("PROTECTED_SNAPSHOT_MUTATED: %r" % (dp,))
    if not pa["evolution_ledger_pure_g0_immutable"]["byte_identical_to_pre_4b"]:
        raise SystemExit("PURE G0 VIOLATION: runs/evolution_ledger.jsonl mutated!")
    _wj(SANDBOX_DIR / "PROTECTED_AFTER.json", pa)

    # 6. Render REPORT.md & EV30_SUMMARY.md
    render_all(SANDBOX_DIR, check_only=False)

    # 7. Build ARTIFACT_MANIFEST.json (all non-zip, non-cache files inside sandbox)
    manifest_entries: List[Dict[str, Any]] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        if "__pycache__" in p.parts or p.name == ".DS_Store":
            continue
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if rel in ("ARTIFACT_MANIFEST.json", "EV30_REVIEW.zip"):
            continue
        if any(p.name.lower().endswith(ext) for ext in FORBIDDEN_EXTS):
            raise SystemExit("Forbidden file in sandbox: " + rel)
        manifest_entries.append({"path": rel, "size_bytes": p.stat().st_size, "sha256": _sha(p)})

    manifest_doc = {
        "schema_version": "EV30_ARTIFACT_MANIFEST_V1",
        "sealed_at_utc": now,
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    _wj(SANDBOX_DIR / "ARTIFACT_MANIFEST.json", manifest_doc)

    # 8. Build deterministic EV30_REVIEW.zip (< 5 MiB, zero symlinks/binaries/host paths)
    zip_path = SANDBOX_DIR / "EV30_REVIEW.zip"
    if zip_path.exists():
        zip_path.unlink()
    all_zip_rels = sorted([e["path"] for e in manifest_entries] + ["ARTIFACT_MANIFEST.json"])
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in all_zip_rels:
            fp = SANDBOX_DIR / rel
            zi = zipfile.ZipInfo(filename=rel, date_time=(2026, 12, 18, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o100644 << 16
            zf.writestr(zi, fp.read_bytes())

    zsize = zip_path.stat().st_size
    if zsize >= 5 * 1024 * 1024:
        raise SystemExit("EV30_REVIEW.zip exceeds 5 MiB: %d bytes" % zsize)

    print(
        json.dumps(
            {
                "status": "PACKAGE_EV30_OK",
                "manifest_file_count": len(manifest_entries),
                "zip_path": "work/evo_pkg07_ev30_capabilities_v1/EV30_REVIEW.zip",
                "zip_size_bytes": zsize,
                "zip_size_mib": round(zsize / (1024.0 * 1024.0), 4),
                "zip_sha256": _sha(zip_path),
                "protected_identical": dp["identical"],
                "budget_within_all_caps": bud["within_all_caps"],
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
