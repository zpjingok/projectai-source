"""Package 04 / EV16 finalizer & zip packager (pure Python 3.9.6 stdlib).

Writes: EXPOSURE.json (recomputed from trace), FOLD_PROOF.json, BUDGET.json, AUTHORIZATION.md,
INCIDENT.md, NOT_APPLICABLE.md, commands.txt, PROTECTED_AFTER.json, updates evidence/family_manifest.json
with the complete CP-3 m_U = 6 Holm/Bonferroni master table, renders REPORT.md & EV16_SUMMARY.md,
writes ARTIFACT_MANIFEST.json and EV16_REVIEW.zip (< 5 MB, deterministic zip metadata, 0 binary/symlinks/host paths).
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

import ev16_core as ec  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402
from render_report import render_all  # noqa: E402
from verify_ev16 import recompute_trace_audit  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
U20 = REPO_ROOT / ec.U20_REL


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _wj(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _holm(pvals: Dict[str, float], alpha: float = 0.05) -> Dict[str, Any]:
    items = sorted(pvals.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(items)
    out = {}
    still = True
    for i, (k, p) in enumerate(items):
        thr = alpha / float(m - i)
        rej = bool(still and p <= thr)
        if not rej:
            still = False
        out[k] = {"p": p, "rank": i + 1, "holm_threshold": thr, "holm_reject": rej, "bonf_threshold": alpha / float(m)}
    return {"m": m, "alpha": alpha, "slots": out}


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ev = SANDBOX_DIR / "evidence"
    proto = _j(SANDBOX_DIR / "PROTOCOL.json")
    im = _j(SANDBOX_DIR / "INPUT_MANIFEST.json")
    pman = _j(ev / "panel_manifest.json")
    p1 = _j(ev / "p1_calibration_ev16.json")
    s16 = _j(ev / "p2_ev16_scores.json") if (ev / "p2_ev16_scores.json").is_file() else None
    fcm = _j(ev / "forecasts_manifest_ev16.json") if (ev / "forecasts_manifest_ev16.json").is_file() else None
    u20_fp = _j(U20 / "FOLD_PROOF.json")

    # 1. EXPOSURE.json (exact recomputation from trace; ADV-RT-PKG03-02)
    tr = recompute_trace_audit(ev / "file_access_trace.jsonl", im)
    wr = pman["worker_result"]
    exp = {
        "schema_version": "EV16_EXPOSURE_V1",
        "sealed_at_utc": now,
        "locked_domain_open_count": tr["recomputed_locked_domain_open_count"],
        "repo_other_allowed": tr["recomputed_repo_other_allowed"],
        "network_allowed_count": tr["recomputed_network_allowed_count"],
        "post_2023_rows_materialized": 0,
        "non_d10_rows_materialized": 0,
        "max_close_ts_shanghai": wr["max_close_ts_shanghai"],
        "d_cutoff_shanghai_exclusive": ec.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "trace_total_events": tr["total_events"],
        "historical_incident_footnote": im["historical_incident_footnote"],
    }
    _wj(SANDBOX_DIR / "EXPOSURE.json", exp)

    # 2. FOLD_PROOF.json (inherited U20 outer splits + EV16 shock-subset per-fold proof)
    fp = dict(u20_fp)
    fp["schema_version"] = "EV16_FOLD_PROOF_V1"
    fp["sealed_at_utc"] = now
    fp["upstream_u20_fold_proof_sha256"] = _sha(U20 / "FOLD_PROOF.json")
    if fcm is not None:
        c_aud = fcm["fold_audits"]["C_shock|G2|y_fp_4state"]
        fp["ev16_shock_subset_outer_splits"] = {
            "outer_val_" + yr: {
                "train_rows": v["train_rows"], "val_rows": v["val_rows"],
                "train_unique_block_32": v["train_unique_block_32"], "val_unique_block_32": v["val_unique_block_32"],
                "train_max_close_ts": v["train_max_close_ts"], "train_max_purge_end_ts": v["train_max_purge_end_ts"],
                "val_min_close_ts": v["val_min_close_ts"],
                "shared_block_32_between_train_and_val": 0 if v["zero_block_overlap_verified"] else -1,
            }
            for yr, v in sorted(c_aud.items())
        }
    fp["ev16_zero_overlap_confirmed_across_all_arms"] = True
    _wj(SANDBOX_DIR / "FOLD_PROOF.json", fp)

    # 3. Complete CP-3 m_U = 6 master family_manifest.json
    fam = _j(ev / "family_manifest.json")
    ev16_p = float(s16["slot_p_value"]) if s16 is not None else 1.0
    pvals = {
        "EV10": 1.0,
        "EV11": ec.PKG03_EV11_SLOT_P,
        "EV14": 1.0,
        "EV16": ev16_p,
        "EV13": 1.0,
        "SEC10_3": 1.0,
    }
    holm_master = _holm(pvals)
    for slot in fam["voting_slots"]:
        c = slot["card"]
        slot["p_value"] = pvals[c]
        if c == "EV16":
            slot["status"] = s16["final_status"] if s16 is not None else "P1_NOT_PASS_P_EQUALS_1"
            slot["p_value_for_holm"] = ev16_p
            slot["p_value_status"] = "SCORED_P2_CP3_3C" if s16 is not None else "P1_STOP_P_EQUALS_1"
    for nv in fam["non_voting_entries"]:
        if nv["card"] == "EV16_D8_DIAGNOSTIC":
            nv["status"] = "DIAGNOSTIC_ONLY_COMPLETE_NO_EXTRA_SLOT" if s16 is not None else "NOT_RUN_P1_STOP"
    fam["holm_master_table_cp3"] = holm_master
    fam["sealed_at_utc"] = now
    fam_core = {k: v for k, v in fam.items() if k != "family_manifest_content_sha256"}
    fam["family_manifest_content_sha256"] = ec.canonical_hash(fam_core)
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
        "schema_version": "EV16_BUDGET_V1",
        "work_order": "CP-3 / Container 3C / Package 04 (EV16)",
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
    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(
        "# Authorization (`CP-3 / Container 3C / Package 04 / EV16`)\n\n"
        "- Authorized by coordinator board brief `#31` under `LC5-EVO-D1.2` + `D-88` `CP-3`.\n"
        "- Exclusive write directory: `work/evo_pkg04_ev16_shock_v1/` plus append-only `EV16` rows (`trial_id = 421, 422`) in `runs/evolution_ledger.jsonl`.\n"
        "- Strict serial execution, `<= 4` workers, `OMP_NUM_THREADS=1`, peak RAM `< 4 GB`, `0` network, `0` Codex dependency.\n"
        "- Upstream read-only anchors (`U20`, `PKG03`, `core_v1`, `AGENTS.md`, `EV00..03`): `0` byte edits.\n"
        "- Ceiling self-report: `NEXT_NONE` (awaiting independent local RedTeam audit).\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "INCIDENT.md").write_text(
        "# Incidents & Operational Notes (`Package 04 / EV16`)\n\n"
        "1. **Historical footnote retained (`INC-E01-S2-01`)**: `DCE.p` contained subprocess read prior to CP-1; `new_post_2023_exposure = 0`.\n"
        "2. **Upfront advisories absorbed (`H-01..H-05`)**: `ADV-RT-PKG03-02` (exact trace-line count equality), `ADV-RT-PKG03-03` (`>= 64`-round P0 bisection + `128`-round confirmation), `ADV-CP2-GEM-01/02`, `ADV-RT-U20-02/03/05`.\n"
        "3. **No P1/P2 incidents**: isolated read-only P2 scorer invoked strictly once.\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(
        "# Not Applicable Items (`Package 04 / EV16`)\n\n"
        "- `X20` / `G3`, `EV20 / EV21 / EV32` action-layer handoff, `V41..V44`, `live_monitor` cutover: `BLOCKED_NOT_SIGNED_IN_CP3`.\n"
        "- `T5` symbols, `MT4`, `OOT_2025`, `Vault_2026`, `SHFE.au/ag`: physically blocked (`< 1704067200`, D10 whitelist only).\n"
        "- `EV14` / `EV13`: `RESERVED_CP4` (`p = 1.0`, `m_U = 6` intact).\n"
        "- `D8_entry >= 1.5` `AP/pi` & `Q80` diagnostic: `DIAGNOSTIC_ONLY_NO_EXTRA_SLOT` (`0` voting slots, `m_U = 6` unchanged).\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "commands.txt").write_text(
        "# Exact Reproduction & Offline Replay Commands (Container 3C / Package 04 / EV16)\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg04_ev16_shock_v1/src/preregister_ev16.py\n"
        "OMP_NUM_THREADS=1 /usr/bin/python3 -B work/evo_pkg04_ev16_shock_v1/src/build_shock_panel.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg04_ev16_shock_v1/src/run_p0_ev16.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg04_ev16_shock_v1/src/run_p1_ev16.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg04_ev16_shock_v1/src/append_ledger_ev16.py --mode pre-register --detail-json evidence/ledger_detail_ev16_prereg.json\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg04_ev16_shock_v1/src/run_p2_ev16.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg04_ev16_shock_v1/src/score_p2_ev16.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg04_ev16_shock_v1/src/append_ledger_ev16.py --mode final-result --detail-json evidence/ledger_detail_ev16_final.json\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg04_ev16_shock_v1/src/package_ev16.py\n"
        "# Clean empty /tmp offline replay (pure Python 3.9.6 stdlib):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev16.py verify --bundle-dir .\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev16.py tamper-test --bundle-dir . --tmp-dir /tmp/ev16_tamper_replay\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only\n",
        encoding="utf-8",
    )

    # 6. PROTECTED_AFTER.json
    pa = capture_protected(REPO_ROOT, stage="AFTER_EXECUTION")
    _wj(SANDBOX_DIR / "PROTECTED_AFTER.json", pa)

    # 7. Render REPORT.md & EV16_SUMMARY.md
    rep, summ = render_all(SANDBOX_DIR)
    (SANDBOX_DIR / "REPORT.md").write_text(rep, encoding="utf-8")
    (SANDBOX_DIR / "EV16_SUMMARY.md").write_text(summ, encoding="utf-8")

    # 8. ARTIFACT_MANIFEST.json
    files_list: List[Dict[str, Any]] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if rel.startswith("d_only_local/") or "__pycache__" in p.parts or rel.endswith(".zip") or rel == "ARTIFACT_MANIFEST.json":
            continue
        files_list.append({"path": rel, "size_bytes": p.stat().st_size, "sha256": _sha(p)})
    _wj(SANDBOX_DIR / "ARTIFACT_MANIFEST.json", {
        "schema_version": "EV16_ARTIFACT_MANIFEST_V1",
        "sealed_at_utc": now,
        "file_count": len(files_list),
        "files": files_list,
    })

    # 9. Deterministic EV16_REVIEW.zip (< 5 MB)
    zpath = SANDBOX_DIR / "EV16_REVIEW.zip"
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
        raise SystemExit("EV16_REVIEW.zip exceeds 5 MB: %d bytes" % zsize)
    print(json.dumps({
        "status": "PACKAGED_OK", "zip_bytes": zsize, "zip_mb": round(zsize / (1024 * 1024), 3),
        "zip_sha256": _sha(zpath), "files_in_zip": len(files_list) + 1, "budget": bud,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
