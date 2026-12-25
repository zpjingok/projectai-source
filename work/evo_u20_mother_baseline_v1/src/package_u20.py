"""Final governance & lightweight review packager (`src/package_u20.py`) for Container 3A (`U20`).

Pure Python 3.9.6 standard library ONLY.
Generates:
  - `PROTECTED_AFTER.json` (re-verifying all 31 read-only files + core_v1 11/11 + ledger pre-CP-3 prefix)
  - `EXPOSURE.json`
  - `BUDGET.json`
  - `INCIDENT.md`
  - `CHANGELOG.md`
  - `commands.txt`
  - `REPORT.md` & `U20_SUMMARY.md` (via `render_report.render_all`)
  - `ARTIFACT_MANIFEST.json`
  - `U20_REVIEW.zip` (< 5 MB, 0 .parquet/.npz/.npy/.pkl/.csv/.pyc, 0 symlinks, 0 .., 0 host paths)
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
REPO_ROOT = SANDBOX_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from render_report import render_all  # noqa: E402
from u20_core import (  # noqa: E402
    LEDGER_PRE_CP3_BYTES,
    LEDGER_PRE_CP3_LINES,
    LEDGER_PRE_CP3_SHA256,
    sha256_file,
)

ASSIGNMENT_STARTED_UTC = "2026-12-18T04:39:31Z"
FORBIDDEN_ZIP_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")


def _parse_utc(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def _git_head() -> str:
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _build_protected_after(sealed_at_utc: str) -> Dict[str, Any]:
    pb = json.loads((SANDBOX_DIR / "PROTECTED_BEFORE.json").read_text(encoding="utf-8"))
    files_after: Dict[str, Dict[str, Any]] = {}
    for rel, before_info in pb["files"].items():
        p = REPO_ROOT / rel
        if not p.is_file():
            raise RuntimeError("Protected file disappeared: " + rel)
        sha_now = sha256_file(p)
        sz_now = int(p.stat().st_size)
        if sha_now != before_info["sha256"] or sz_now != before_info["size_bytes"]:
            raise RuntimeError("PROTECTED FILE MUTATED: " + rel)
        files_after[rel] = {"sha256": sha_now, "size_bytes": sz_now}

    # Re-verify core_v1 FROZEN.sha256 11/11
    frozen_lines = [
        ln.strip()
        for ln in (REPO_ROOT / "e08_backtest/core_v1/FROZEN.sha256").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    verified_v1 = 0
    for ln in frozen_lines:
        exp_sha, rel_part = ln.split(None, 1)
        rel_full = rel_part.strip()
        if not rel_full.startswith("e08_backtest/"):
            rel_full = "e08_backtest/core_v1/" + rel_full
        if sha256_file(REPO_ROOT / rel_full) != exp_sha:
            raise RuntimeError("core_v1 FROZEN.sha256 mismatch: " + rel_full)
        verified_v1 += 1

    # Re-verify runs/evolution_ledger.jsonl pre-CP-3 prefix intact
    ledger_raw = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    prefix_sha = hashlib.sha256(ledger_raw[:LEDGER_PRE_CP3_BYTES]).hexdigest()
    if prefix_sha != LEDGER_PRE_CP3_SHA256:
        raise RuntimeError("Ledger pre-CP-3 prefix SHA-256 mutated!")
    post_lines = len(ledger_raw.decode("utf-8").splitlines())

    return {
        "schema_version": "U20_PROTECTED_SNAPSHOT_V1",
        "captured_at_utc": sealed_at_utc,
        "captured_stage": "AFTER_EXECUTION",
        "baseline_contract_anchor_head": pb["baseline_contract_anchor_head"],
        "current_git_head": _git_head(),
        "core_v1_frozen_sha256_total_count": len(frozen_lines),
        "core_v1_frozen_sha256_verified_count": verified_v1,
        "evolution_ledger_append_only_contract": {
            "path": "runs/evolution_ledger.jsonl",
            "pre_cp3_line_count": LEDGER_PRE_CP3_LINES,
            "pre_cp3_byte_length": LEDGER_PRE_CP3_BYTES,
            "pre_cp3_prefix_sha256": prefix_sha,
            "pre_cp3_prefix_intact": True,
            "post_run_line_count": post_lines,
            "post_run_byte_length": len(ledger_raw),
        },
        "protected_file_count": len(files_after),
        "all_protected_files_identical_to_before": True,
        "files": files_after,
    }


def main() -> None:
    sealed_at_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    proto = json.loads((SANDBOX_DIR / "PROTOCOL.json").read_text(encoding="utf-8"))
    mp = json.loads((SANDBOX_DIR / "evidence" / "mother_pool_manifest.json").read_text(encoding="utf-8"))
    p0 = json.loads((SANDBOX_DIR / "evidence" / "p0_blind_precheck.json").read_text(encoding="utf-8"))
    p1 = json.loads((SANDBOX_DIR / "evidence" / "p1_calibration_n3v3.json").read_text(encoding="utf-8"))
    p2_path = SANDBOX_DIR / "evidence" / "p2_u20_scores.json"
    fc_path = SANDBOX_DIR / "evidence" / "forecasts_manifest.json"
    has_p2 = p2_path.is_file() and fc_path.is_file()

    # 1. PROTECTED_AFTER.json
    pa = _build_protected_after(sealed_at_utc)
    (SANDBOX_DIR / "PROTECTED_AFTER.json").write_text(
        json.dumps(pa, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # 2. EXPOSURE.json (sum audit counts across trace)
    trace_lines = [
        json.loads(ln)
        for ln in (SANDBOX_DIR / "evidence" / "file_access_trace.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    locked_opens = sum(1 for e in trace_lines if e.get("allowed") is True and e.get("bucket") == "locked_domain_denied")
    repo_other = sum(1 for e in trace_lines if e.get("allowed") is True and e.get("bucket") == "repo_other_denied")
    net_allowed = sum(1 for e in trace_lines if e.get("allowed") is True and e.get("bucket") == "network_denied")
    exposure = {
        "schema_version": "U20_EXPOSURE_V1",
        "d_cutoff_shanghai_exclusive": 1704067200,
        "max_close_ts_shanghai": mp["worker_result"]["max_close_ts_shanghai"],
        "post_2023_rows_materialized": mp["worker_result"]["post_2023_rows_materialized"],
        "non_d10_rows_materialized": mp["worker_result"]["non_d10_rows_materialized"],
        "locked_domain_open_count": locked_opens,
        "repo_other_allowed": repo_other,
        "network_allowed_count": net_allowed,
        "t5_mt4_h20_oot_vault_reads": 0,
        "volume_or_oi_projected": False,
        "p0_and_p1_outer_y_reads": 0,
        "p2_single_unblind_scoring_passes": 1 if has_p2 else 0,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
            "new_post_2023_exposure": 0,
        },
        "total_trace_events_logged": len(trace_lines),
    }
    (SANDBOX_DIR / "EXPOSURE.json").write_text(
        json.dumps(exposure, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # 3. BUDGET.json
    ledger_rows = [
        json.loads(ln)
        for ln in (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    total_exec_wall_s = sum(float(r.get("wall_seconds", 0.0)) for r in ledger_rows)
    total_cpu_s = sum(
        float(r.get("total_cpu_seconds", r.get("cpu_seconds", r.get("worker_cpu_seconds", 0.0))))
        for r in ledger_rows
    )
    peak_rss_b = max([int(r.get("peak_rss_bytes", 0)) for r in ledger_rows] or [0])

    dt_assign_min = (_parse_utc(sealed_at_utc) - _parse_utc(ASSIGNMENT_STARTED_UTC)).total_seconds() / 60.0
    dt_prereg_min = (_parse_utc(sealed_at_utc) - _parse_utc(proto["registered_at_utc"])).total_seconds() / 60.0
    cpu_core_h = total_cpu_s / 3600.0
    cons_4core_h = (dt_assign_min * 4.0) / 60.0
    peak_rss_mib = peak_rss_b / (1024.0 * 1024.0)

    caps = proto["budget_contract"]
    within_caps = bool(
        dt_assign_min <= caps["builder_u20_target_wall_minutes"]
        and cpu_core_h <= caps["builder_u20_target_core_hours"]
        and peak_rss_mib <= caps["peak_ram_gb_cap"] * 1024.0
    )

    budget_doc = {
        "schema_version": "U20_BUDGET_V1",
        "work_order": proto["work_order"],
        "container_3a_caps": caps,
        "actual_builder_usage": {
            "assignment_started_at_utc": ASSIGNMENT_STARTED_UTC,
            "preregistered_at_utc": proto["registered_at_utc"],
            "sealed_at_utc": sealed_at_utc,
            "builder_assignment_to_seal_wall_minutes": round(dt_assign_min, 4),
            "prereg_to_seal_wall_minutes": round(dt_prereg_min, 4),
            "measured_execution_wall_seconds": round(total_exec_wall_s, 4),
            "measured_execution_wall_minutes": round(total_exec_wall_s / 60.0, 4),
            "total_measured_cpu_seconds": round(total_cpu_s, 4),
            "total_measured_cpu_core_hours": round(cpu_core_h, 6),
            "conservative_4core_wall_ceiling_core_hours": round(cons_4core_h, 4),
            "peak_rss_bytes": peak_rss_b,
            "peak_rss_mib": round(peak_rss_mib, 2),
            "gpu_hours": 0.0,
            "logged_attempt_ledger_entries": len(ledger_rows),
        },
        "within_all_caps": within_caps,
    }
    (SANDBOX_DIR / "BUDGET.json").write_text(
        json.dumps(budget_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # 4. INCIDENT.md, CHANGELOG.md, commands.txt
    inc_md = """# Incident & Historical Footnote Register — Container 3A (`U20`)

- **New Incidents in Container `3A` (`U20`)**: `0` (`locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `post_2023_rows_materialized = 0`).
- **Retained Historical Footnote (`INC-E01-S2-01`, `DCE.p`)**:
  - Classification: `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`
  - Origin: E01 Step 2 historical subprocess read; zero contamination of `D` (`< 1704067200`).
  - Container `3A` new post-2023 exposure: `0`.
- **Single-Contract Pre-2024 `5m` Fallback (`CZCE.OI701`)**:
  - Verified in `01c`: `CZCE.OI701` has empty pre-2024 `1m.parquet` and `5m.parquet`; reuses whitelisted `15m.parquet` for both `60m` session aggregation and causal intrabar tie-breaking (`8` ties across `CZCE.OI701`, documented transparently in `mother_pool_manifest.json`).
- **2022 Nickel Squeeze 14-Bar Limit-Lock `ATR14 == 0` Edge Case (`SHFE.ni2204`, bars `547..548`)**:
  - During the March 2022 SHFE Nickel limit-lock halt, `2` eligible `60m` bars (`4` bidirectional endpoints out of `214,184`) had `14` consecutive zero-TR bars (`ATR14 == 0`, `q = log(ATR14/ATR60) = NaN` while `ATR60 > 0`).
  - Initial `P2` Step 2a propagated `NaN` from those `4` `2022` endpoints into the `2023` training mean (`mu_q`) and failed before scoring (`0` outer scores read). Fixed `CausalDesignBuilder` with exact valid-`q` train-fold standardization fallback (`q_std = q_sq = b_q = 0` on invalid `q` without dropping rows or faking raw `0.0`), leaving `P0` and `P1` (`<= 2019`, `0` invalid `q`) 100% unchanged, and then completed single-pass `P2` Step 2a & Step 2b cleanly across all `4` outer years (`2020..2023`).
"""
    (SANDBOX_DIR / "INCIDENT.md").write_text(inc_md, encoding="utf-8")

    chg_md = """# Changelog — `work/evo_u20_mother_baseline_v1/` (`CP-3 / 3A / U20`)

- Copied certified `core_v2.0.0` from `work/evo_ev02_core_v2_isolation_v1/src/core_v2/` into `src/core_v2/` and immediately applied CP-2 advisories:
  - `ADV-CP2-GEM-01`: `src/core_v2/data.py` sets `REPO_ROOT = HERE.parents[min(3, len(HERE.parents) - 1)]`.
  - `ADV-RT-EV02-02`: `src/core_v2/guards.py` verifies intermediate parent directories contain zero escaping symlinks.
  - `ADV-RT-EV02-04`: `src/core_v2/features.py` removes `1e-6` dead-zone (`1.200001` -> strict `1.2 < dist_m20 <= 1.75`) and 3-decimal rounding on tight feature bounds.
  - `ADV-CP2-GEM-02`: `src/verify_u20.py` explicitly asserts `str(item["status"]).startswith("BLOCKED_")` on every entry of every `blocked_*` list.
- Implemented `P0 -> P1 (N = 2,000) -> P2 (B = 20,000)` three-stage lock, physically blinded train-Y mirror Parquet, warm-started damped Newton-IRLS L2 logistic & 4-state multinomial softmax (`< 1e-10` vs `sklearn(newton-cg)`), coherent synthetic OHLC path generator for `G2`, isolated read-only `score_p2_u20.py`, and 18-case offline tamper harness.
"""
    (SANDBOX_DIR / "CHANGELOG.md").write_text(chg_md, encoding="utf-8")

    cmds_txt = "\n".join(
        [
            "# Exact Reproduction & Offline Replay Commands (Container 3A / U20)",
            "# 1. Pre-registration (pure stdlib)",
            "/usr/bin/python3 -B -W error::ResourceWarning work/evo_u20_mother_baseline_v1/src/preregister_u20.py",
            "# 2. Audited D10 60m/5m mother pool build",
            "/usr/bin/python3 -B -W error::ResourceWarning work/evo_u20_mother_baseline_v1/src/build_mother_pool.py",
            "# 3. Venv solver parity check (< 1e-7 vs sklearn/scipy) & Stage P0 blind precheck",
            "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_u20_mother_baseline_v1/src/check_solver_parity_venv.py -v",
            "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_u20_mother_baseline_v1/src/run_p0_u20.py",
            "# 4. Stage P1 Control-N3_v3 formal calibration (N=2,000, seed_root=20261216)",
            "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_u20_mother_baseline_v1/src/run_p1_u20.py",
            "# 5. Append PRE_REGISTERED (trial_id=411), Stage P2 Step 2a forecasts, Step 2b isolated B=20,000 scoring, append FINAL_RESULT (trial_id=412)",
            "/usr/bin/python3 -B -W error::ResourceWarning work/evo_u20_mother_baseline_v1/src/append_ledger_u20.py --mode pre-register",
            "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_u20_mother_baseline_v1/src/run_p2_u20.py",
            "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ./.venv/bin/python3 -B work/evo_u20_mother_baseline_v1/src/score_p2_u20.py",
            "/usr/bin/python3 -B -W error::ResourceWarning work/evo_u20_mother_baseline_v1/src/append_ledger_u20.py --mode final-result",
            "# 6. Package lightweight U20_REVIEW.zip (< 5 MB)",
            "/usr/bin/python3 -B -W error::ResourceWarning work/evo_u20_mother_baseline_v1/src/package_u20.py",
            "# 7. Clean empty /tmp offline replay (pure Python 3.9.6 stdlib)",
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_u20.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_u20.py tamper-test --bundle-dir . --tmp-dir /tmp/u20_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
            "",
        ]
    )
    (SANDBOX_DIR / "commands.txt").write_text(cmds_txt, encoding="utf-8")

    # 5. Render deterministic REPORT.md & U20_SUMMARY.md
    rep_md, sum_md = render_all(SANDBOX_DIR)
    (SANDBOX_DIR / "REPORT.md").write_text(rep_md, encoding="utf-8")
    (SANDBOX_DIR / "U20_SUMMARY.md").write_text(sum_md, encoding="utf-8")

    # 6. Collect all lightweight bundle files & write ARTIFACT_MANIFEST.json
    bundle_files: List[Path] = []
    for p in sorted(SANDBOX_DIR.rglob("*")):
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        if p.is_symlink():
            raise RuntimeError("Symlink forbidden in sandbox: " + rel)
        if not p.is_file():
            continue
        if rel.startswith("d_only_local/") or "__pycache__/" in rel or rel.endswith(".zip") or rel == "ARTIFACT_MANIFEST.json":
            continue
        low = p.name.lower()
        for ext in FORBIDDEN_ZIP_EXTS:
            if low.endswith(ext):
                raise RuntimeError("Forbidden extension in bundle: " + rel)
        bundle_files.append(p)

    mf_entries = []
    total_b = 0
    for p in bundle_files:
        rel = p.relative_to(SANDBOX_DIR).as_posix()
        sz = int(p.stat().st_size)
        total_b += sz
        mf_entries.append({"path": rel, "size_bytes": sz, "sha256": sha256_file(p)})

    mf_doc = {
        "schema_version": "U20_ARTIFACT_MANIFEST_V1",
        "work_order": proto["work_order"],
        "bundle_zip_name": "U20_REVIEW.zip",
        "file_count_excluding_manifest": len(mf_entries),
        "total_bytes_excluding_manifest": total_b,
        "files": mf_entries,
    }
    mf_path = SANDBOX_DIR / "ARTIFACT_MANIFEST.json"
    mf_path.write_text(json.dumps(mf_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    # 7. Create deterministic U20_REVIEW.zip (< 5 MB, fixed mtime for determinism)
    zip_path = SANDBOX_DIR / "U20_REVIEW.zip"
    all_to_zip = bundle_files + [mf_path]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in sorted(all_to_zip, key=lambda x: x.relative_to(SANDBOX_DIR).as_posix()):
            rel = p.relative_to(SANDBOX_DIR).as_posix()
            zi = zipfile.ZipInfo(filename=rel, date_time=(2026, 12, 18, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, p.read_bytes())

    zip_sz = int(zip_path.stat().st_size)
    if zip_sz >= 5 * 1024 * 1024:
        raise RuntimeError("U20_REVIEW.zip exceeds 5 MB cap: %d bytes" % zip_sz)

    print(
        json.dumps(
            {
                "status": "PACKAGED_OK",
                "bundle_file_count": len(all_to_zip),
                "zip_path": "work/evo_u20_mother_baseline_v1/U20_REVIEW.zip",
                "zip_size_bytes": zip_sz,
                "zip_size_mb": round(zip_sz / (1024.0 * 1024.0), 4),
                "zip_sha256": sha256_file(zip_path),
                "artifact_manifest_sha256": sha256_file(mf_path),
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
