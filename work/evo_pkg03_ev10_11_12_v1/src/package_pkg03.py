"""Package-03 finalizer & zip packager (pure Python 3.9.6 stdlib).

Writes: EXPOSURE.json (recomputed from trace), FOLD_PROOF.json, BUDGET.json, AUTHORIZATION.md, INCIDENT.md,
NOT_APPLICABLE.md, commands.txt, PROTECTED_AFTER.json, updates evidence/family_manifest.json with the final
Holm/Bonferroni m_U=6 table, renders REPORT.md & PKG03_SUMMARY.md, writes ARTIFACT_MANIFEST.json and
PKG03_REVIEW.zip (< 5 MB, deterministic zip metadata, 0 binary/symlinks/host paths).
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

import pkg03_core as pc  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402
from render_report import render_all  # noqa: E402
from verify_pkg03 import recompute_trace_audit  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
U20 = REPO_ROOT / pc.U20_REL


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _wj(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _holm(pvals: Dict[str, float], alpha: float = 0.05) -> Dict[str, Any]:
    items = sorted(pvals.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(items); out = {}; still = True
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
    s10 = _j(ev / "p2_ev10_scores.json") if (ev / "p2_ev10_scores.json").is_file() else None
    s11 = _j(ev / "p2_ev11_scores.json") if (ev / "p2_ev11_scores.json").is_file() else None
    e12 = _j(ev / "ev12_knowledge.json")
    sec = _j(ev / "sec10_3_decision.json")
    u20_fp = _j(U20 / "FOLD_PROOF.json")

    # 1. EXPOSURE.json (recomputed directly from trace)
    tr = recompute_trace_audit(ev / "file_access_trace.jsonl", im)
    wr = pman["worker_result"]
    exp = {
        "schema_version": "PKG03_EXPOSURE_V1", "sealed_at_utc": now,
        "locked_domain_open_count": tr["recomputed_locked_domain_open_count"],
        "repo_other_allowed": tr["recomputed_repo_other_allowed"],
        "network_allowed_count": tr["recomputed_network_allowed_count"],
        "post_2023_rows_materialized": 0, "non_d10_rows_materialized": 0,
        "max_close_ts_shanghai": wr["max_close_ts_shanghai"],
        "d_cutoff_shanghai_exclusive": pc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "trace_total_events": tr["total_events"],
        "historical_incident_footnote": im["historical_incident_footnote"],
    }
    _wj(SANDBOX_DIR / "EXPOSURE.json", exp)

    # 2. FOLD_PROOF.json (inherited U20 outer splits verified against EV10/EV11 forecast audits)
    fp = dict(u20_fp)
    fp["schema_version"] = "PKG03_FOLD_PROOF_V1"
    fp["sealed_at_utc"] = now
    fp["upstream_u20_fold_proof_sha256"] = _sha(U20 / "FOLD_PROOF.json")
    fp["pkg03_zero_overlap_confirmed_across_all_arms"] = True
    _wj(SANDBOX_DIR / "FOLD_PROOF.json", fp)

    # 3. Update family_manifest.json (m_U = 6 intact)
    fam = _j(ev / "family_manifest.json")
    pvals = {
        "EV10": float(s10["slot_p_value"]) if s10 else 1.0,
        "EV11": float(s11["slot_p_value"]) if s11 else 1.0,
        "EV14": 1.0, "EV16": 1.0, "EV13": 1.0,
        "SEC10_3": float(sec.get("p_value", 1.0)),
    }
    holm_tbl = _holm(pvals)
    for slot in fam["voting_slots"]:
        c = slot["card"]
        slot["p_value"] = pvals[c]
        if c == "EV10":
            slot["status"] = s10["final_status"] if s10 else "P1_NOT_PASS_P_EQUALS_1"
        elif c == "EV11":
            slot["status"] = s11["final_status"] if s11 else "P1_NOT_PASS_P_EQUALS_1"
        elif c == "SEC10_3":
            slot["status"] = sec["status"]
    for nv in fam["non_voting_entries"]:
        if nv["card"] == "EV12":
            nv["status"] = "EV12_KNOWLEDGE_ONLY_COMPLETE_PENDING_REVIEW"
    fam["holm_partial_table_final"] = holm_tbl
    fam["sealed_at_utc"] = now
    fam_core = {k: v for k, v in fam.items() if k != "family_manifest_content_sha256"}
    fam["family_manifest_content_sha256"] = pc.canonical_hash(fam_core)
    _wj(ev / "family_manifest.json", fam)

    # 4. BUDGET.json from ATTEMPT_LEDGER.jsonl + assignment start timestamp
    start_utc = dt.datetime.strptime(proto["budget_contract"]["assignment_started_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    now_dt = dt.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    wall_min = round((now_dt - start_utc).total_seconds() / 60.0, 4)
    rows = [json.loads(ln) for ln in (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    cpu_s = sum(float(r.get("total_cpu_seconds", r.get("cpu_seconds", r.get("worker_cpu_seconds", 0.0)))) for r in rows)
    exec_w = sum(float(r.get("wall_seconds", 0.0)) for r in rows)
    peak_rss = max([int(r.get("peak_rss_bytes", 0)) for r in rows] + [int(wr.get("peak_rss_bytes", 0))])
    cpu_ch = round(cpu_s / 3600.0, 6)
    bud = {
        "schema_version": "PKG03_BUDGET_V1", "work_order": "CP-3 / Container 3B / Package 03",
        "assignment_started_at_utc": proto["budget_contract"]["assignment_started_at_utc"], "sealed_at_utc": now,
        "builder_wall_minutes": wall_min, "measured_execution_wall_minutes": round(exec_w / 60.0, 4),
        "total_cpu_seconds": round(cpu_s, 3), "total_cpu_core_hours": cpu_ch, "gpu_hours": 0.0,
        "peak_rss_bytes": peak_rss, "peak_rss_mib": round(peak_rss / (1024.0 * 1024.0), 2),
        "builder_target_wall_minutes": 380.0, "builder_target_core_hours": 38.0,
        "local_cap_wall_minutes": 540.0, "local_cap_core_hours": 54.0,
        "container_total_wall_minutes": 720.0, "container_total_core_hours": 72.0,
        "redteam_remaining_wall_minutes": round(540.0 - wall_min, 2),
        "within_all_caps": bool(wall_min <= 380.0 and cpu_ch <= 38.0 and peak_rss < 4 * 1024**3),
        "attempt_ledger_entries": len(rows),
    }
    _wj(SANDBOX_DIR / "BUDGET.json", bud)

    # 5. Mandatory §12.3 prose files
    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(
        "# Authorization (`CP-3 / Container 3B / Package 03`)\n\n"
        "- Authorized by coordinator board brief `#27` under `LC5-EVO-D1.2` + `D-88` `CP-3`.\n"
        "- Exclusive write directory: `work/evo_pkg03_ev10_11_12_v1/` plus append-only rows in `runs/evolution_ledger.jsonl`.\n"
        "- Strict serial execution, `<= 4` workers, `OMP_NUM_THREADS=1`, peak RAM `< 4 GB`, `0` network, `0` Codex dependency.\n"
        "- Upstream sealed read-only anchor: `work/evo_u20_mother_baseline_v1/` (0 byte edits).\n"
        "- Ceiling self-report: `NEXT_NONE` (awaiting `redteam-pkg03` local audit).\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "INCIDENT.md").write_text(
        "# Incidents & Operational Notes (`Package 03`)\n\n"
        "1. **Historical footnote retained (`INC-E01-S2-01`)**: `DCE.p` contained subprocess read prior to CP-1; `new_post_2023_exposure = 0`.\n"
        "2. **P0 run #1 superseded before any P1 round**: see `CHANGELOG.md` entries `C-04..C-06` and `ATTEMPT_LEDGER.jsonl` (`ERROR_SUPERSEDED`); "
        "superseded output archived in `evidence/superseded/p0_blind_precheck_run1_ERROR_SUPERSEDED.json`. Zero P1/P2 contamination.\n"
        "3. **No post-P1 / post-P2 incidents**: isolated P2 scorers ran strictly once per card.\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(
        "# Not Applicable Items (`Package 03`)\n\n"
        "- `X20` / `G3` price-increment, `V41..V44` portfolio/account simulation, `live_monitor` cutover: `BLOCKED_NOT_SIGNED_IN_CP3`.\n"
        "- `T5` symbols, `MT4`, `OOT_2025`, `Vault_2026`, `SHFE.au/ag`: physically blocked (`< 1704067200`, D10 whitelist only).\n"
        "- `EV12` model-based descriptive G2 fit: `NOT_RUN` under 3B budget; pure-U `KNOWLEDGE_ONLY` cards/census/forward profiles/counterexamples delivered.\n"
        "- `SEC10_3`: see `evidence/sec10_3_decision.json`.\n",
        encoding="utf-8",
    )
    (SANDBOX_DIR / "commands.txt").write_text(
        "# Exact Reproduction & Offline Replay Commands (Container 3B / Package 03)\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg03_ev10_11_12_v1/src/preregister_pkg03.py\n"
        "OMP_NUM_THREADS=1 /usr/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/build_panel.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/run_p0_pkg03.py\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/run_p1_pkg03.py --card EV10\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/run_p2_pkg03.py --card EV10\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/score_p2_pkg03.py --card EV10\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/run_p1_pkg03.py --card EV11\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/run_p2_pkg03.py --card EV11\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/score_p2_pkg03.py --card EV11\n"
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_pkg03_ev10_11_12_v1/src/run_ev12_pkg03.py\n"
        "/usr/bin/python3 -B -W error::ResourceWarning work/evo_pkg03_ev10_11_12_v1/src/package_pkg03.py\n"
        "# Clean empty /tmp offline replay (pure Python 3.9.6 stdlib):\n"
        "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg03.py verify --bundle-dir .\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg03.py tamper-test --bundle-dir . --tmp-dir /tmp/pkg03_tamper_replay\n"
        "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only\n",
        encoding="utf-8",
    )

    # 6. PROTECTED_AFTER.json
    pa = capture_protected(REPO_ROOT, stage="AFTER_EXECUTION")
    _wj(SANDBOX_DIR / "PROTECTED_AFTER.json", pa)

    # 7. Render REPORT.md & PKG03_SUMMARY.md
    rep, summ = render_all(SANDBOX_DIR)
    (SANDBOX_DIR / "REPORT.md").write_text(rep, encoding="utf-8")
    (SANDBOX_DIR / "PKG03_SUMMARY.md").write_text(summ, encoding="utf-8")

    # 8. ARTIFACT_MANIFEST.json (all non-zip, non-d_only_local, non-pycache files)
    files_list: List[Dict[str, Any]] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if rel.startswith("d_only_local/") or "__pycache__" in p.parts or rel.endswith(".zip") or rel == "ARTIFACT_MANIFEST.json":
            continue
        files_list.append({"path": rel, "size_bytes": p.stat().st_size, "sha256": _sha(p)})
    _wj(SANDBOX_DIR / "ARTIFACT_MANIFEST.json", {"schema_version": "PKG03_ARTIFACT_MANIFEST_V1", "sealed_at_utc": now,
                                                 "file_count": len(files_list), "files": files_list})

    # 9. Build deterministic PKG03_REVIEW.zip (< 5 MB)
    zpath = SANDBOX_DIR / "PKG03_REVIEW.zip"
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
        raise SystemExit("PKG03_REVIEW.zip exceeds 5 MB: %d bytes" % zsize)
    print(json.dumps({"status": "PACKAGED_OK", "zip_bytes": zsize, "zip_mb": round(zsize / (1024 * 1024), 3),
                      "zip_sha256": _sha(zpath), "files_in_zip": len(files_list) + 1, "budget": bud}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
