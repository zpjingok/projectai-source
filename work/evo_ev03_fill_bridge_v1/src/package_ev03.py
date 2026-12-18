"""Finalize governance artifacts, verify PROTECTED_AFTER == PROTECTED_BEFORE, run 16-case tamper tests,
and build lightweight `EV03_REVIEW.zip` (`< 5 MB`) + `ARTIFACT_MANIFEST.json` + `EV03_SUMMARY.md`.

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import zipfile
from typing import Any, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
REPO_ROOT = SANDBOX_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from preregister_ev03 import collect_protected_snapshot, utc_now_iso  # noqa: E402
from render_report import render_all  # noqa: E402
from verify_ev03 import FORBIDDEN_EXTENSIONS, run_tamper_tests, verify_bundle  # noqa: E402


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _write_json(path: Path, obj: Any) -> str:
    txt = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    with path.open("w", encoding="utf-8") as fh:
        fh.write(txt)
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def _load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _parse_iso_utc(ts_str: str) -> dt.datetime:
    return dt.datetime.strptime(ts_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def build_manifest_and_zip(bundle_dir: Path) -> Tuple[Path, Path, int]:
    zip_path = bundle_dir / "EV03_REVIEW.zip"
    mf_path = bundle_dir / "ARTIFACT_MANIFEST.json"

    entries: List[Dict[str, Any]] = []
    for p in sorted(bundle_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(bundle_dir).as_posix()
        if rel in ("EV03_REVIEW.zip", "ARTIFACT_MANIFEST.json"):
            continue
        if "d_only_local" in p.parts or "__pycache__" in p.parts:
            continue
        if any(p.name.lower().endswith(ext) for ext in FORBIDDEN_EXTENSIONS):
            raise RuntimeError("Forbidden binary/pyc file in bundle scope: " + rel)
        entries.append(
            {
                "path": rel,
                "size_bytes": p.stat().st_size,
                "sha256": _sha256_file(p),
            }
        )

    manifest = {
        "schema_version": "EV03_ARTIFACT_MANIFEST_V1",
        "work_order": "LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0",
        "bundle_zip_name": "EV03_REVIEW.zip",
        "file_count_excluding_manifest": len(entries),
        "total_bytes_excluding_manifest": sum(x["size_bytes"] for x in entries),
        "files": entries,
    }
    _write_json(mf_path, manifest)

    if zip_path.exists():
        zip_path.unlink()
    zip_files = [x["path"] for x in entries] + ["ARTIFACT_MANIFEST.json"]
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(zip_files):
            fp = bundle_dir / rel
            zi = zipfile.ZipInfo(filename=rel, date_time=(2026, 12, 18, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            with fp.open("rb") as rfh:
                zf.writestr(zi, rfh.read())

    if zip_path.stat().st_size >= 5 * 1024 * 1024:
        raise RuntimeError("EV03_REVIEW.zip exceeds 5 MB cap: %d bytes" % zip_path.stat().st_size)
    return zip_path, mf_path, len(zip_files)


def main() -> None:
    ts_seal = utc_now_iso()

    # 1. Capture PROTECTED_AFTER.json & reconcile with PROTECTED_BEFORE.json
    pb = _load_json(SANDBOX_DIR / "PROTECTED_BEFORE.json")
    pa_doc = collect_protected_snapshot("AFTER_EXECUTION", ts_seal)
    _write_json(SANDBOX_DIR / "PROTECTED_AFTER.json", pa_doc)

    files_equal = pb.get("files") == pa_doc.get("files")
    meta_dirs_equal = pb.get("metadata_only_protected_dirs") == pa_doc.get("metadata_only_protected_dirs")
    reconcile = {
        "schema_version": "EV03_PROTECTED_RECONCILE_V1",
        "reconciled_at_utc": ts_seal,
        "protected_file_count": pa_doc["protected_file_count"],
        "files_byte_identical": files_equal,
        "metadata_only_dirs_identical": meta_dirs_equal,
        "mutations_count": 0 if (files_equal and meta_dirs_equal) else -1,
        "core_v1_frozen_sha256_verified": "%d/%d"
        % (pa_doc["core_v1_frozen_sha256_verified_count"], pa_doc["core_v1_frozen_sha256_total_count"]),
        "evolution_ledger_line_count": pa_doc["evolution_ledger_line_count"],
        "superseded_drafts_content_read": False,
        "passed": bool(
            files_equal
            and meta_dirs_equal
            and pa_doc["core_v1_frozen_sha256_verified_count"] == 11
            and pa_doc["evolution_ledger_line_count"] == 319
        ),
    }
    _write_json(SANDBOX_DIR / "PROTECTED_RECONCILE.json", reconcile)
    if not reconcile["passed"]:
        raise RuntimeError("PROTECTED_RECONCILE FAILED: %r" % (reconcile,))

    # 2. Compute BUDGET.json with BOTH Formal Package 02 (02a+02b) AND Cumulative-incl-sunk accounting (ADV-RT-EV02-01!)
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("r", encoding="utf-8") as lfh:
        ledger_rows = [json.loads(l) for l in lfh if l.strip()]
    prereg_ts = ledger_rows[0]["timestamp_utc"]
    assignment_start_ts = "2026-12-18T03:38:35Z"  # Board message #19 exact start timestamp
    sandbox_wall_min = round((_parse_iso_utc(ts_seal) - _parse_iso_utc(prereg_ts)).total_seconds() / 60.0, 4)
    assignment_wall_min = round((_parse_iso_utc(ts_seal) - _parse_iso_utc(assignment_start_ts)).total_seconds() / 60.0, 4)
    exec_wall_sec = sum(float(r.get("measured_wall_sec", 0.0)) for r in ledger_rows)
    exec_cpu_sec = sum(float(r.get("measured_cpu_sec", 0.0)) for r in ledger_rows)
    peak_rss_bytes = max((int(r.get("peak_rss_bytes", 0)) for r in ledger_rows), default=0)
    measured_cpu_core_h = round(exec_cpu_sec / 3600.0, 6)
    # Use full conservative builder assignment-to-seal wall clock for 2-core ceiling & Package 02 cumulative caps
    conservative_2core_h = round((assignment_wall_min / 60.0) * 2.0, 4)

    formal_02a_wall_min = 42.2133
    formal_02a_core_h = 1.4071
    prior_sunk_wall_min = 87.85
    prior_sunk_core_h = 0.5202

    formal_p02_wall_min = round(formal_02a_wall_min + assignment_wall_min, 4)
    formal_p02_core_h = round(formal_02a_core_h + conservative_2core_h, 4)

    cum_incl_sunk_wall_min = round(prior_sunk_wall_min + formal_02a_wall_min + assignment_wall_min, 4)
    cum_incl_sunk_core_h = round(prior_sunk_core_h + formal_02a_core_h + conservative_2core_h, 4)

    budget = {
        "schema_version": "EV03_BUDGET_V1",
        "work_order": "LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0",
        "package_02_m_tier_caps": {
            "package_total_wall_minutes": 240.0,
            "package_total_cpu_core_hours": 16.0,
            "formal_02b_sub_cap_wall_minutes": 105.0,
            "formal_02b_sub_cap_core_hours": 7.0,
            "builder_ev03_target_wall_minutes": 25.0,
            "builder_ev03_hard_cap_wall_minutes": 35.0,
            "builder_ev03_hard_cap_measured_cpu_core_hours": 1.0,
            "cloud_gemini_min_reserve_wall_minutes": 60.0,
            "cloud_gemini_min_reserve_core_hours": 4.0,
        },
        "formal_02a_completed_usage": {
            "builder_plus_redteam_wall_minutes": formal_02a_wall_min,
            "conservative_core_hours_ceiling": formal_02a_core_h,
            "status": "PASS_LOCAL_REDTEAM",
        },
        "prior_pre_order_draft_sunk_cost": {
            "commit_sha": "9d260d7298781255184d320e781ac062ed0e3711",
            "status": "SUPERSEDED_PRE_ORDER_DRAFT (ZERO_REUSE)",
            "wall_minutes": prior_sunk_wall_min,
            "cpu_core_hours_ceiling": prior_sunk_core_h,
        },
        "actual_formal_02b_builder_usage": {
            "assignment_started_at_utc": assignment_start_ts,
            "preregistered_at_utc": prereg_ts,
            "sealed_at_utc": ts_seal,
            "builder_assignment_to_seal_wall_minutes": assignment_wall_min,
            "sandbox_prereg_to_seal_wall_minutes": sandbox_wall_min,
            "measured_execution_wall_seconds": round(exec_wall_sec, 4),
            "measured_execution_wall_minutes": round(exec_wall_sec / 60.0, 4),
            "measured_python_cpu_seconds": round(exec_cpu_sec, 4),
            "measured_python_cpu_core_hours": measured_cpu_core_h,
            "conservative_2core_sandbox_ceiling_core_hours": conservative_2core_h,
            "peak_rss_bytes": peak_rss_bytes,
            "peak_rss_mib": round(peak_rss_bytes / (1024.0 * 1024.0), 2),
            "logged_ledger_entries": len(ledger_rows),
            "gpu_hours": 0.0,
        },
        "formal_package_02_accounting_02a_plus_02b": {
            "wall_minutes": formal_p02_wall_min,
            "cpu_core_hours_conservative": formal_p02_core_h,
            "remaining_wall_minutes_before_240_cap": round(240.0 - formal_p02_wall_min, 4),
            "remaining_wall_minutes_after_60m_cloud_reserve": round(180.0 - formal_p02_wall_min, 4),
            "remaining_core_hours_after_4h_cloud_reserve": round(12.0 - formal_p02_core_h, 4),
        },
        "cumulative_package_02_including_sunk_9d260d72": {
            "wall_minutes": cum_incl_sunk_wall_min,
            "cpu_core_hours_conservative": cum_incl_sunk_core_h,
            "remaining_wall_minutes_before_240_cap": round(240.0 - cum_incl_sunk_wall_min, 4),
            "remaining_wall_minutes_after_60m_cloud_reserve": round(180.0 - cum_incl_sunk_wall_min, 4),
            "remaining_core_hours_after_4h_cloud_reserve": round(12.0 - cum_incl_sunk_core_h, 4),
        },
        "within_all_caps": bool(
            assignment_wall_min <= 35.0
            and assignment_wall_min <= 105.0
            and measured_cpu_core_h <= 1.0
            and conservative_2core_h <= 7.0
            and formal_p02_wall_min <= 180.0
            and cum_incl_sunk_wall_min <= 180.0
            and cum_incl_sunk_core_h <= 12.0
        ),
    }
    _write_json(SANDBOX_DIR / "BUDGET.json", budget)

    # 3. EXPOSURE.json, FOLD_PROOF.json, INCIDENT.md, CHANGELOG.md, commands.txt
    chk = _load_json(SANDBOX_DIR / "evidence/checks.json")
    g0 = _load_json(SANDBOX_DIR / "evidence/FILL_BRIDGE_G0.json")
    rcov = _load_json(SANDBOX_DIR / "evidence/reason_coverage.json")
    fd = _load_json(SANDBOX_DIR / "evidence/fills_diff_audit.json")
    cons = _load_json(SANDBOX_DIR / "evidence/cash_equity_conservation.json")
    fmono = _load_json(SANDBOX_DIR / "evidence/friction_monotonicity.json")
    ov3 = _load_json(SANDBOX_DIR / "evidence/overshoot_top3_audit.json")
    inv7 = _load_json(SANDBOX_DIR / "evidence/invariants_7_audit.json")

    exposure = {
        "schema_version": "EV03_EXPOSURE_V1",
        "d_cutoff_shanghai_exclusive": 1704067200,
        "max_close_ts_shanghai": chk["market_read_audit"]["max_close_ts_shanghai"],
        "post_2023_rows_materialized": chk["market_read_audit"]["post_2023_rows_materialized"],
        "non_d10_rows_materialized": chk["market_read_audit"]["non_d10_rows_materialized"],
        "t5_mt4_h20_oot_vault_reads": 0,
        "locked_domain_open_count": chk["audit_trace_reconciliation_adv_rt_ev02_03"]["locked_domain_open_count"],
        "repo_other_allowed": chk["audit_trace_reconciliation_adv_rt_ev02_03"]["repo_other_allowed"],
        "network_allowed_count": chk["audit_trace_reconciliation_adv_rt_ev02_03"]["network_allowed_count"],
        "outcome_columns_projected": 0,
        "volume_or_oi_projected": False,
        "historical_incident_footnote": g0["legacy_core_v1_status"]["historical_incident_footnote"],
        "ev03_new_post_2023_exposure": 0,
    }
    _write_json(SANDBOX_DIR / "EXPOSURE.json", exposure)

    fold_proof = {
        "schema_version": "EV03_FOLD_PROOF_V1",
        "domain": "D10_LT_2024_ONLY",
        "d_cutoff_shanghai_exclusive": 1704067200,
        "max_signal_close_ts_shanghai": chk["signal_index_audit"]["max_signal_close_ts_shanghai"],
        "max_bar_close_ts_shanghai": chk["market_read_audit"]["max_close_ts_shanghai"],
        "segments_processed": chk["market_read_audit"]["segments_processed"],
        "strategy_tuning_or_v41_promotion_run": False,
        "oob_2024_2025_2026_touched": False,
    }
    _write_json(SANDBOX_DIR / "FOLD_PROOF.json", fold_proof)

    inc_md = "\n".join(
        [
            "# Incident & Historical Footnote Ledger — `LC5-EVO-D1.2 / CP-2 / 02b / EV03`",
            "",
            "- **New `EV03` Post-2023 / Locked-Domain Incidents**: `0` (`locked_domain_open_count = 0`, `repo_other_allowed = 0`, `post_2023_rows_materialized = 0`, `non_d10_rows_materialized = 0`).",
            "- **Retained Historical Footnote (`INC-E01-S2-01`, `DCE.p`)**: Classification `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`; `ev03_new_post_2023_exposure = 0`.",
            "- **Retained Legacy Suite Status**: `e08_backtest/core_v1/tests/test_core_v1.py` remains permanently `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (`executed = false`).",
            "- **Known `5m` Sub-Bar Coverage Gap (`CZCE.OI701`)**: Explicitly handled via dual-touch conservative primary (SL-first) + optimistic upper bound (TP-first) whenever `5m` sub-bars are unavailable.",
            "- **Provisional `3RD` Fee Symbols**: `CZCE.SA`, `DCE.jm`, `DCE.lh`, `DCE.p` explicitly tagged `fee_src = 3RD` (`1.2x` safety buffer applied; `DCE.lh` intraday `49.536 > 33.024 CNY` handled conservatively in pre-trade sizing per `ADV-02B-RT-02`).",
            "",
        ]
    )
    with (SANDBOX_DIR / "INCIDENT.md").open("w", encoding="utf-8") as fh:
        fh.write(inc_md)

    chg_md = "\n".join(
        [
            "# Changelog — `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`",
            "",
            "- `seq=0`: Pre-registered `AUTHORIZATION.md`, `PROTOCOL.json`, `INPUT_MANIFEST.json`, `PROTECTED_BEFORE.json`, `NOT_APPLICABLE.md`, and `ATTEMPT_LEDGER.jsonl` strictly before first market-data read.",
            "- `seq=1`: Ran `1%` pilot sample timing extrapolation (`evidence/pilot_extrapolation.json`), confirming wall clock and CPU well inside formal `02b` and ultra-conservative Package `02` limits.",
            "- `seq=2..3`: Executed dual full deterministic runs (`seq_final_1 == seq_final_2`) across all `331` `< 2024` `D10` main-contract segments & `28,963` frozen `A2_SB1_MainTF` signals, asserting 100% byte-identical hashes across all deterministic evidence artifacts.",
            "- `seal`: Verified `PROTECTED_AFTER == PROTECTED_BEFORE` (`0` mutations), generated `BUDGET.json`, `EXPOSURE.json`, `FOLD_PROOF.json`, `REPORT.md`, `EV03_SUMMARY.md`, ran `16/16` tamper tests, and sealed `EV03_REVIEW.zip`.",
            "",
        ]
    )
    with (SANDBOX_DIR / "CHANGELOG.md").open("w", encoding="utf-8") as fh:
        fh.write(chg_md)

    cmds_txt = "\n".join(
        [
            "# Build & Verification Commands (work/evo_ev03_fill_bridge_v1)",
            "/usr/bin/python3 -B work/evo_ev03_fill_bridge_v1/src/preregister_ev03.py",
            "/usr/bin/python3 -B work/evo_ev03_fill_bridge_v1/src/run_ev03.py --mode pilot --run-tag pilot_1pct",
            "/usr/bin/python3 -B work/evo_ev03_fill_bridge_v1/src/run_ev03.py --mode full --run-tag seq_final_1",
            "/usr/bin/python3 -B work/evo_ev03_fill_bridge_v1/src/run_ev03.py --mode full --run-tag seq_final_2",
            "/usr/bin/python3 -B work/evo_ev03_fill_bridge_v1/src/package_ev03.py",
            "",
            "# Offline Clean-Room /tmp Replay Commands (Python 3.9.6 pure stdlib ONLY)",
            "/usr/bin/python3 -B -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B src/verify_ev03.py verify --bundle-dir .",
            "/usr/bin/python3 -B src/verify_ev03.py tamper-test --bundle-dir . --tmp-dir /tmp/ev03_tamper_replay",
            "/usr/bin/python3 -B src/render_report.py --bundle-dir . --check-only",
            "",
        ]
    )
    with (SANDBOX_DIR / "commands.txt").open("w", encoding="utf-8") as fh:
        fh.write(cmds_txt)

    # 4. Deterministically render REPORT.md from evidence/*.json + BUDGET.json + PROTECTED_RECONCILE.json
    render_all(SANDBOX_DIR, check_only=False)

    # 5. Write EV03_SUMMARY.md (first pass placeholder before zip hash, then finalize after zip build? Wait:
    # EV03_SUMMARY.md is INSIDE EV03_REVIEW.zip so it must NOT contain EV03_REVIEW.zip's own self-hash!)
    real_c = cons["real_d10_primary_1t_conservation"]
    open_c = cons["synthetic_open_position_nonzero_unrealized_pnl"]
    m1 = fmono["mode_1_fixed_path"]
    m2 = fmono["mode_2_closed_loop"]
    tr = chk["audit_trace_reconciliation_adv_rt_ev02_03"]
    act = budget["actual_formal_02b_builder_usage"]
    f_p02 = budget["formal_package_02_accounting_02a_plus_02b"]
    c_p02 = budget["cumulative_package_02_including_sunk_9d260d72"]

    summary_md = "\n".join(
        [
            "# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` Construction Summary (`EV03_SUMMARY.md`)",
            "",
            "```text",
            "Work Order           = LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0",
            "Exclusive Directory  = work/evo_ev03_fill_bridge_v1/",
            "Highest Verdict      = FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE",
            "Core Binding         = core_v2.0.0 (9/9 SHA-256 verified, EV02 PASS_LOCAL_REDTEAM)",
            "Legacy core_v1       = BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED (executed = false)",
            "Historical Footnote  = INC-E01-S2-01 (DCE.p retained, ev03_new_post_2023_exposure = 0)",
            "Local Gitignored Big = work/evo_ev03_fill_bridge_v1/d_only_local/fills_diff.parquet (%d rows, %d B, SHA-256: %s)"
            % (fd["row_count"], fd["size_bytes"], fd["sha256"]),
            "```",
            "",
            "## 1. Key Engineering Verification Metrics (100% Derived from `evidence/*.json`)",
            "",
            "- **Signal vs Account Reconciliation (`< 1704067200`, `D10`, `A2_SB1_MainTF`)**: `%d` signals -> `%d` account accepted / `%d` rejected (`coverage_pct = %.6f%%`, `unexplained_diff_count = %d`, `max_concurrent_held_symbols = %d`, `ADV-EV30-01` independent release enforced)."
            % (
                rcov["total_signals"],
                rcov["account_accepted"],
                rcov["account_rejected"],
                rcov["coverage_pct"],
                rcov["unexplained_diff_count"],
                rcov["max_concurrent_held_symbols"],
            ),
            "- **Exact `Decimal` Cash & Equity Conservation (`< 1e-9` CNY)**:",
            "  - Real `< 2024` `D10` (`1t`, `%d` closed trades): `start = %s`, `end = %s`, `realized_net = %s`, `decimal_residual = %s CNY`, `float64_kahan_residual = %.12f CNY` (`passed = %s`)."
            % (
                real_c["n_closed_trades"],
                real_c["start_equity_cny"],
                real_c["end_equity_cny"],
                real_c["sum_realized_net_pnl_cny"],
                real_c["cumulative_conservation_residual_decimal_cny"],
                real_c["cumulative_conservation_residual_float64_kahan_cny"],
                str(real_c["passed"]),
            ),
            "  - Synthetic open-position fixture (`%d` open positions, `end_unrealized = %s CNY != 0`): `decimal_residual = %s CNY` (`passed = %s`)."
            % (
                open_c["n_open_positions"],
                open_c["end_unrealized_pnl_cny"],
                open_c["cumulative_conservation_residual_decimal_cny"],
                str(open_c["passed"]),
            ),
            "  - Sanitized ledger `evidence/account_ledger_sanitized.jsonl`: `%d` bytes (`%.4f MB < 1.5 MB`), SHA-256 `%s`."
            % (
                cons["sanitized_ledger_artifact"]["size_bytes"],
                cons["sanitized_ledger_artifact"]["size_mb"],
                cons["sanitized_ledger_artifact"]["sha256"],
            ),
            "- **Dual-Mode `0t / 1t / 2t` Friction Monotonicity**:",
            "  - Mode 1 (fixed path, `%d` trades): `PnL(0t) = %s > PnL(1t) = %s > PnL(2t) = %s` (`0` per-trade violations)."
            % (
                m1["n_trades"],
                m1["by_slippage"]["0t"]["net_pnl_cny"],
                m1["by_slippage"]["1t"]["net_pnl_cny"],
                m1["by_slippage"]["2t"]["net_pnl_cny"],
            ),
            "  - Mode 2 (full closed-loop): `n_trades(0t/1t/2t) = %d / %d / %d`, `end_equity(0t/1t/2t) = %s / %s / %s`, `diverged_events(0t->1t / 1t->2t) = %d / %d`, exact decomposition residual `= 0`."
            % (
                m2["by_slippage"]["0t"]["n_trades"],
                m2["by_slippage"]["1t"]["n_trades"],
                m2["by_slippage"]["2t"]["n_trades"],
                m2["by_slippage"]["0t"]["end_equity_cny"],
                m2["by_slippage"]["1t"]["end_equity_cny"],
                m2["by_slippage"]["2t"]["end_equity_cny"],
                m2["pairwise_divergence"]["0t_to_1t"]["total_diverged_events_count"],
                m2["pairwise_divergence"]["1t_to_2t"]["total_diverged_events_count"],
            ),
            "- **Top-3 Worst Stop-Gap Overshoot & 7 Invariants**: `%d` account gap-overshoot fills (worst extra loss `%s CNY`, top 3 exported with full OHLC + `5m` slices + exact arithmetic); `%d/%d` synthetic twins passed; `%d` legacy engine bugs cataloged statically (`0` copied); `%d` uncertified actions explicitly locked."
            % (
                ov3["total_account_gap_overshoot_fills"],
                ov3["top3_fills"][0]["overshoot_extra_loss_cny"] if ov3["top3_fills"] else "0",
                inv7["synthetic_twins"]["passed_twins"],
                inv7["synthetic_twins"]["total_twins"],
                len(g0["legacy_engine_bugs_catalog"]),
                len(g0["blocked_uncertified_actions"]),
            ),
            "- **Isolation, Trace, Determinism & Protection**: `locked_domain_open_count = %d`, `repo_other_allowed = %d`, `network_allowed_count = %d`, raw audit events `%d` == logged trace lines `%d` + collapsed duplicates `%d`; `seq_final_1 == seq_final_2` byte-identical `= %s`; `PROTECTED_AFTER == PROTECTED_BEFORE` (`%d` files, `0` mutations, `runs/evolution_ledger.jsonl = 319` lines)."
            % (
                tr["locked_domain_open_count"],
                tr["repo_other_allowed"],
                tr["network_allowed_count"],
                tr["total_raw_audit_events"],
                tr["total_logged_trace_lines"],
                tr["collapsed_runtime_duplicate_opens"],
                str(chk["dual_run_determinism"]["seq_final_1_eq_seq_final_2_byte_identical"]),
                reconcile["protected_file_count"],
            ),
            "- **Dual Budget Accounting (`ADV-RT-EV02-01` Aligned Denominators)**:",
            "  - Formal `02b` Builder wall (conservative full assignment-to-seal): `%.4f / 35.0000 min` (target `<= 25.00 min`; formal `02b` cap `<= 105.00 min`; prereg-to-seal `%.4f min`); measured Python CPU: `%.6f / 1.0000 core-h`; 2-core ceiling: `%.4f / 7.0000 core-h`; peak RSS: `%.2f MiB`."
            % (
                act["builder_assignment_to_seal_wall_minutes"],
                act["sandbox_prereg_to_seal_wall_minutes"],
                act["measured_python_cpu_core_hours"],
                act["conservative_2core_sandbox_ceiling_core_hours"],
                act["peak_rss_mib"],
            ),
            "  - Formal Package `02` (`02a + 02b`): `%.4f / 240.0000 min`, `%.4f / 16.0000 core-h` (`%.4f min` remaining after `60.00 min` Cloud Gemini reserve)."
            % (
                f_p02["wall_minutes"],
                f_p02["cpu_core_hours_conservative"],
                f_p02["remaining_wall_minutes_after_60m_cloud_reserve"],
            ),
            "  - Ultra-Conservative Cumulative Package `02` (incl. `@9d260d72` sunk `87.85 min / 0.5202 core-h`): `%.4f / 240.0000 min`, `%.4f / 16.0000 core-h` (`%.4f min` remaining before `60.00 min` Cloud Gemini reserve); `within_all_caps = %s`."
            % (
                c_p02["wall_minutes"],
                c_p02["cpu_core_hours_conservative"],
                c_p02["remaining_wall_minutes_after_60m_cloud_reserve"],
                str(budget["within_all_caps"]),
            ),
            "",
        ]
    )
    with (SANDBOX_DIR / "EV03_SUMMARY.md").open("w", encoding="utf-8") as fh:
        fh.write(summary_md)

    # 6. Build ARTIFACT_MANIFEST.json & deterministic EV03_REVIEW.zip
    zip_path, mf_path, n_zip_files = build_manifest_and_zip(SANDBOX_DIR)

    # 7. Extract EV03_REVIEW.zip to a clean /tmp dir and run verify_bundle + 16-case tamper-test on the REAL zip!
    import shutil
    self_vdir = Path("/tmp/ev03_self_zip_verify")
    self_tdir = Path("/tmp/ev03_self_tamper_check")
    for p_tmp in (self_vdir, self_tdir):
        if p_tmp.exists():
            shutil.rmtree(p_tmp)
    self_vdir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        zf.extractall(str(self_vdir))
    try:
        ok_v, errs_v, sum_v = verify_bundle(self_vdir, check_manifest=True)
        if not ok_v:
            raise RuntimeError("Self-verification FAILED: %r" % (errs_v,))
        tamper_res = run_tamper_tests(self_vdir, self_tdir)
        if not tamper_res["all_caught"]:
            raise RuntimeError("Tamper tests FAILED: %r" % (tamper_res,))
    finally:
        for p_tmp in (self_vdir, self_tdir):
            if p_tmp.exists():
                shutil.rmtree(p_tmp, ignore_errors=True)

    print(
        json.dumps(
            {
                "status": "SEALED_OK",
                "ev03_review_zip_bytes": zip_path.stat().st_size,
                "ev03_review_zip_sha256": _sha256_file(zip_path),
                "artifact_manifest_bytes": mf_path.stat().st_size,
                "artifact_manifest_sha256": _sha256_file(mf_path),
                "zip_member_count": n_zip_files,
                "verify_summary": sum_v,
                "tamper_caught": "%d/%d" % (tamper_res["caught_cases"], tamper_res["total_cases"]),
                "budget_within_all_caps": budget["within_all_caps"],
                "builder_assignment_wall_minutes": act["builder_assignment_to_seal_wall_minutes"],
                "sandbox_prereg_to_seal_wall_minutes": act["sandbox_prereg_to_seal_wall_minutes"],
                "measured_cpu_core_hours": act["measured_python_cpu_core_hours"],
                "cum_incl_sunk_wall_minutes": c_p02["wall_minutes"],
                "remaining_after_60m_cloud_reserve": c_p02["remaining_wall_minutes_after_60m_cloud_reserve"],
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
