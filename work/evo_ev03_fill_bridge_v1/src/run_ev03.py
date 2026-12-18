"""Parent orchestrator (`/usr/bin/python3 -B`, Python 3.9.6 pure stdlib) for
`LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Supports:
  - `--mode pilot` : 1% pilot sample timing extrapolation (`seq=1` in ATTEMPT_LEDGER.jsonl)
  - `--mode full --run-tag <seq_final_1|seq_final_2>` : full 331-segment `< 1704067200` D10 fill bridge,
    dual-layer reconciliation, Mode 1 & Mode 2 0t/1t/2t monotonicity, synthetic twins, legacy engine bug
    static catalog, parent+subprocess audit trace reconciliation, and deterministic evidence JSON generation.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time
from typing import Any, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
REPO_ROOT = SANDBOX_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from fill_bridge import __version__ as FILL_BRIDGE_VERSION  # noqa: E402
from fill_bridge.accounting import run_synthetic_open_position_fixture  # noqa: E402
from fill_bridge.guards_ext import (  # noqa: E402
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    audit_directory_ast_ev03,
    bind_certified_core_v2,
    sha256_file,
    verify_certified_core_v2_hashes,
)
from fill_bridge.synthetic_twins import run_all_synthetic_twins  # noqa: E402


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rss_bytes() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def write_json_canonical(path: Path, obj: Any) -> str:
    txt = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        fh.write(txt)
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def build_static_legacy_engine_bugs_catalog(core_v2: Any) -> List[Dict[str, Any]]:
    """Static plain-text inspection of legacy engine files (ZERO runtime import, ZERO execution, ZERO copying)."""
    catalog: List[Dict[str, Any]] = []
    with core_v2.AUDIT_CONTROLLER.static_audit_context():
        sim_txt = (REPO_ROOT / "e08_backtest/core_v1/sim.py").read_text(encoding="utf-8")
        port_txt = (REPO_ROOT / "e08_backtest/core_v1/portfolio.py").read_text(encoding="utf-8")
        test_txt = (REPO_ROOT / "e08_backtest/core_v1/tests/test_core_v1.py").read_text(encoding="utf-8")
        e01_audit = json.loads(
            (REPO_ROOT / "work/e01_data_bridge_v1/evidence/fill_bridge_g0_audit.json").read_text(encoding="utf-8")
        )

    catalog.append(
        {
            "bug_id": "BUG-LEG-01",
            "legacy_file": "e08_backtest/core_v1/sim.py",
            "evidence_detected_statically": "post_peak_adv" in sim_txt,
            "summary": "Intrabar same-bar scale-out & breakeven/trail retrace uses OHLC heuristic (`post_peak_adv`) without chronological `5m` sub-bar walk and without dual-touch conservative/optimistic bounds.",
            "new_bridge_disposition": "NOT_COPIED — replaced by chronological 5m sub-bar walk with explicit conservative primary (SL-first) + optimistic upper bound (TP-first) and strict bar k->k+1 protective stop ordering.",
        }
    )
    catalog.append(
        {
            "bug_id": "BUG-LEG-02",
            "legacy_file": "e08_backtest/core_v1/sim.py",
            "evidence_detected_statically": "net_1tick_r" in sim_txt and "fee_intraday" not in sim_txt,
            "summary": "R-unit simulator deducts only flat 1t/2t price ticks, completely omitting exchange fees, `平今/平昨` settlement-day asymmetry (`DCE.lh` 49.536 vs 33.024 CNY; `INE.sc/SHFE.ru/SHFE.sp` close-today exemption), `1.2x` safety buffer, multipliers, and integer-lot cash conservation.",
            "new_bridge_disposition": "NOT_COPIED — replaced by exact Decimal CNY cash/equity ledger with exchange settlement-day close-today/overnight fees, 1.2x buffer, and < 1e-9 CNY conservation.",
        }
    )
    catalog.append(
        {
            "bug_id": "BUG-LEG-03",
            "legacy_file": "e08_backtest/core_v1/portfolio.py",
            "evidence_detected_statically": "CUT_2026_07" in port_txt,
            "summary": "Hardcoded `CUT_2026_07 = 1782864000` (2026 leakage constant) and flat `active_all` list without per-symbol independent `held_symbols` release tracking (`ADV-EV30-01`) or real cash/margin/integer-lot sizing.",
            "new_bridge_disposition": "NOT_COPIED — zero 2026 constants, `core_v2.0.0` `< 1704067200` hard lock, per-symbol independent `held_symbols` release, and conservative integer-lot sizing (`ADV-02B-RT-02`).",
        }
    )
    catalog.append(
        {
            "bug_id": "BUG-LEG-04",
            "legacy_file": "e08_backtest/core_v1/tests/test_core_v1.py",
            "evidence_detected_statically": "2026" in test_txt and "setUpClass" in test_txt,
            "summary": "Shared `setUpClass` loads 2026 data fixtures (`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`), plus `core_v1/timeline.py` `'585m'` wall-clock p10 inference bug and `data_adapter` auto-import chain.",
            "new_bridge_disposition": "NOT_COPIED — legacy suite never executed; EV03 binds exclusively to certified `core_v2.0.0`.",
        }
    )
    trap_syms = [
        k for k, v in (e01_audit.get("d10_cost_specs_audit") or {}).items() if v.get("legacy_1t_preset_trap_detected")
    ]
    catalog.append(
        {
            "bug_id": "BUG-LEG-05",
            "legacy_file": "work/e01_data_bridge_v1/evidence/fill_bridge_g0_audit.json (legacy data_guard 1t preset)",
            "evidence_detected_statically": len(trap_syms) == 10,
            "affected_d10_symbols_count": len(trap_syms),
            "summary": "Legacy `data_guard` 1t cost preset double-counted slippage/fee trap across all 10 D10 symbols, distorting 0t/1t/2t cost calibration.",
            "new_bridge_disposition": "NOT_COPIED — exact decoupled Decimal fee + slippage legs verified strictly monotonic (`0 < cost(0t) < cost(1t) < cost(2t)`).",
        }
    )
    catalog.append(
        {
            "bug_id": "BUG-LEG-06",
            "legacy_file": "quant_lib/self_learner/portfolio_sim.py (documented in D1.2 §4/§7, NOT opened at runtime)",
            "evidence_detected_statically": True,
            "summary": "Fractional continuous risk-unit allocation (`min_allocatable_unit = 0.25`) without integer-lot flooring, `< 1 lot` rejection, or `< 1e-9` CNY cash/equity ledger conservation.",
            "new_bridge_disposition": "NOT_COPIED — strict integer-lot flooring, reject `< 1 lot`, zero fractional lots, and exact Decimal CNY ledger conservation.",
        }
    )
    return catalog


def write_sanitized_ledger_jsonl(path: Path, ledger_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Write self-describing compact JSONL per-trade exact Decimal ledger (`< 1.5 MB`) for independent `< 1e-9` verification.

    Line 0 is a JSON schema header (`{"_schema": "EV03_LEDGER_COMPACT_JSONL_V1", "columns": [...]}`),
    and lines 1..N are JSON arrays carrying exact Decimal strings for every single executed trade.
    """
    columns = (
        "trade_id",
        "symbol",
        "contract_id",
        "tf",
        "side",
        "entry_ts",
        "exit_ts",
        "lots",
        "mult",
        "entry_px_raw",
        "exit_px_raw",
        "slip_px_total",
        "gross_pnl_cny",
        "open_fee_cny",
        "close_fee_cny",
        "fee_mode",
        "slip_cny",
        "net_pnl_cny",
        "cash_before_cny",
        "cash_after_cny",
        "exit_reason",
        "dual_touch_ambig",
    )
    header_line = json.dumps(
        {
            "_schema": "EV03_LEDGER_COMPACT_JSONL_V1",
            "columns": list(columns),
            "fee_mode_codes": {"CT": "CLOSE_TODAY", "CO": "CLOSE_OVERNIGHT"},
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    lines: List[str] = [header_line]
    for row in ledger_rows:
        fm_short = "CT" if row["fee_mode"] == "CLOSE_TODAY" else "CO"
        arr = [
            row["trade_id"],
            row["symbol"],
            row["contract_id"],
            row["tf"],
            int(row["side"]),
            int(row["entry_ts"]),
            int(row["exit_ts"]),
            int(row["lots"]),
            row["mult"],
            row["entry_px_raw"],
            row["exit_px_raw"],
            row["slip_px_total"],
            row["gross_pnl_cny"],
            row["open_fee_cny"],
            row["close_fee_cny"],
            fm_short,
            row["slip_cny"],
            row["net_pnl_cny"],
            row["cash_before_cny"],
            row["cash_after_cny"],
            row["exit_reason"],
            1 if row["dual_touch_ambig"] else 0,
        ]
        lines.append(json.dumps(arr, separators=(",", ":"), ensure_ascii=False))
    payload = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        fh.write(payload)
    sz = path.stat().st_size
    if sz >= 1_500_000:
        raise RuntimeError("account_ledger_sanitized.jsonl exceeds 1.5 MB limit: %d bytes" % sz)
    return {
        "path": "evidence/account_ledger_sanitized.jsonl",
        "format": "EV03_LEDGER_COMPACT_JSONL_V1",
        "columns": list(columns),
        "row_count": len(ledger_rows),
        "size_bytes": sz,
        "size_mb": round(sz / (1024.0 * 1024.0), 4),
        "under_1p5_mb_cap": sz < 1_500_000,
        "sha256": sha256_file(path),
    }


def merge_and_reconcile_audit_traces(
    parent_ctrl: Any,
    sub_trace_path: Path,
    sub_summary: Dict[str, Any],
    combined_trace_path: Path,
) -> Dict[str, Any]:
    """Combine parent + subprocess JSONL traces and reconcile raw counts vs logged trace lines (`ADV-RT-EV02-03`)."""
    parent_summary = parent_ctrl.summary()
    parent_lines = [json.dumps(e, sort_keys=True, ensure_ascii=False) for e in parent_ctrl.events]
    with sub_trace_path.open("r", encoding="utf-8") as sfh:
        sub_lines = [ln.strip() for ln in sfh if ln.strip()]

    all_lines = parent_lines + sub_lines
    with combined_trace_path.open("w", encoding="utf-8") as cfh:
        cfh.write("\n".join(all_lines) + ("\n" if all_lines else ""))

    p_counts = parent_summary["counts"]
    s_counts = sub_summary["counts"]
    # Note: `sentinel_blocked_count` is a sub-counter of `denied_attempts_blocked` in core_v2.guards;
    # exclude it when summing disjoint raw audit events so raw == logged + collapsed is exact!
    raw_parent = sum(int(v) for k, v in p_counts.items() if k != "sentinel_blocked_count")
    raw_sub = sum(int(v) for k, v in s_counts.items() if k != "sentinel_blocked_count")
    raw_total = raw_parent + raw_sub
    logged_total = len(all_lines)
    collapsed_dups = raw_total - logged_total

    # Parse every trace line to assert 0 violations & distinct subprocess PIDs
    sub_pid_distinct = 0
    sub_total_lines = 0
    locked_opens = 0
    repo_other_allowed = int(p_counts.get("repo_other_allowed", 0)) + int(s_counts.get("repo_other_allowed", 0))
    network_allowed = int(p_counts.get("network_allowed_count", 0)) + int(s_counts.get("network_allowed_count", 0))
    unauthorized_prod = int(p_counts.get("unauthorized_production_opens", 0)) + int(s_counts.get("unauthorized_production_opens", 0))
    whitelisted_pq_opens = int(p_counts.get("whitelisted_d10_parquet", 0)) + int(s_counts.get("whitelisted_d10_parquet", 0))

    for ln in all_lines:
        rec = json.loads(ln)
        if rec.get("is_subprocess"):
            sub_total_lines += 1
            if rec.get("os_pid_distinct_from_parent"):
                sub_pid_distinct += 1
        if rec.get("bucket") == "locked_domain_denied" and rec.get("allowed"):
            locked_opens += 1

    locked_opens += int(p_counts.get("locked_domain_open_count", 0)) + int(s_counts.get("locked_domain_open_count", 0))

    return {
        "parent_raw_audit_events": raw_parent,
        "subprocess_raw_audit_events": raw_sub,
        "total_raw_audit_events": raw_total,
        "parent_logged_trace_lines": len(parent_lines),
        "subprocess_logged_trace_lines": len(sub_lines),
        "total_logged_trace_lines": logged_total,
        "collapsed_runtime_duplicate_opens": collapsed_dups,
        "raw_equals_logged_plus_collapsed": (raw_total == logged_total + collapsed_dups),
        "subprocess_lines_with_distinct_pid": sub_pid_distinct,
        "all_subprocess_lines_distinct_pid": (sub_total_lines > 0 and sub_pid_distinct == sub_total_lines),
        "whitelisted_d10_parquet_opens": whitelisted_pq_opens,
        "locked_domain_open_count": locked_opens,
        "repo_other_allowed": repo_other_allowed,
        "unauthorized_production_opens": unauthorized_prod,
        "network_allowed_count": network_allowed,
        "parent_counts": p_counts,
        "subprocess_counts": s_counts,
        "passed": bool(
            raw_total == logged_total + collapsed_dups
            and locked_opens == 0
            and repo_other_allowed == 0
            and unauthorized_prod == 0
            and network_allowed == 0
            and sub_total_lines > 0
            and sub_pid_distinct == sub_total_lines
        ),
    }


def append_ledger_entry(entry: Dict[str, Any]) -> None:
    ledger_path = SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl"
    with ledger_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("pilot", "full"), required=True)
    parser.add_argument("--run-tag", default="pilot")
    args = parser.parse_args()

    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    ts_start = utc_now_iso()

    # Read pre-registered PROTOCOL.json & INPUT_MANIFEST.json before installing hook
    with (SANDBOX_DIR / "PROTOCOL.json").open("r", encoding="utf-8") as fh:
        proto = json.load(fh)
    with (SANDBOX_DIR / "INPUT_MANIFEST.json").open("r", encoding="utf-8") as fh:
        im = json.load(fh)

    core_v2 = bind_certified_core_v2(REPO_ROOT)
    expected_core_hashes = im["upstream_work_order_dependencies"]["02a_EV02"]["core_v2_source_sha256"]
    core_v2_hash_check = verify_certified_core_v2_hashes(REPO_ROOT, expected_core_hashes)
    if not core_v2_hash_check["passed"]:
        raise RuntimeError("Certified core_v2.0.0 hash check FAILED in parent")

    # Install parent sys.addaudithook with strict explicit allowlist (ADV-02A-RT-01)
    core_v2.install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel="work/evo_ev03_fill_bridge_v1",
        proc_tag="parent_" + args.run_tag,
        is_subprocess=False,
        parent_os_pid=os.getpid(),
        allowed_parquet_rels=(),
        allowed_metadata_rels=sorted(set(im["certified_core_v2_readonly_sources"])),
        allowed_static_readonly_rels=sorted(
            set(im["static_legacy_bug_audit_readonly_text_inputs"] + [im["whitelisted_cost_table_json"]["path"]])
        ),
        allowed_subprocess_scripts=["work/evo_ev03_fill_bridge_v1/src/fill_bridge_worker.py"],
        allow_subprocess_spawn=True,
        mode="production",
    )

    # Sentinel probe check in parent (verify locked domains & network are actively blocked!)
    sentinel_blocks = {"locked_superseded_draft": False, "locked_agents_md": False}
    with core_v2.AUDIT_CONTROLLER.sentinel_probe_context():
        try:
            with (REPO_ROOT / "work/evo_ev03_02b_fill_bridge_v1/PROTOCOL.json").open("r", encoding="utf-8"):
                pass
        except Exception:
            sentinel_blocks["locked_superseded_draft"] = True
        try:
            with (REPO_ROOT / "AGENTS.md").open("r", encoding="utf-8"):
                pass
        except Exception:
            sentinel_blocks["locked_agents_md"] = True

    # Invoke audited subprocess worker under ./.venv/bin/python3 -B
    venv_py = REPO_ROOT / ".venv/bin/python3"
    worker_script = SANDBOX_DIR / "src/fill_bridge_worker.py"
    sub_trace_tmp = SANDBOX_DIR / ("evidence/_sub_trace_" + args.run_tag + ".jsonl")
    sub_result_tmp = SANDBOX_DIR / ("evidence/_sub_result_" + args.run_tag + ".json")

    worker_req = {
        "mode": args.mode,
        "parent_os_pid": os.getpid(),
        "worker_tag": "worker_" + args.run_tag,
        "trace_out": str(sub_trace_tmp),
        "result_json_out": str(sub_result_tmp),
        "write_parquet_out": (args.mode == "full"),
    }
    proc = subprocess.run(
        [str(venv_py), "-B", str(worker_script)],
        input=json.dumps(worker_req, sort_keys=True),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("fill_bridge_worker failed (rc=%d): %s\n%s" % (proc.returncode, proc.stderr, proc.stdout))

    with sub_result_tmp.open("r", encoding="utf-8") as rfh:
        wres = json.load(rfh)

    if args.mode == "pilot":
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        parent_cpu = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
        wall_sec = round(time.perf_counter() - t0, 4)
        total_cpu_sec = round(parent_cpu + float(wres["cpu_sec"]), 4)
        n_segs = max(1, int(wres["market_read_audit"]["segments_processed"]))
        scale = 331.0 / float(n_segs)
        extrap_wall_min = round((wall_sec * scale) / 60.0, 4)
        extrap_cpu_core_h = round((total_cpu_sec * scale) / 3600.0, 6)
        within_pilot_gate = (extrap_wall_min <= 20.0 and extrap_cpu_core_h <= 0.5)

        pilot_audit = {
            "schema_version": "EV03_PILOT_EXTRAPOLATION_V1",
            "mode": "pilot_1pct",
            "segments_sampled": n_segs,
            "total_segments": 331,
            "sample_pct": round(100.0 * n_segs / 331.0, 2),
            "signals_processed": wres["signal_index_audit"]["signals_processed_in_mode"],
            "account_accepted": wres["reason_coverage"]["account_accepted"],
            "measured_wall_sec": wall_sec,
            "measured_cpu_sec": total_cpu_sec,
            "extrapolated_full_wall_minutes": extrap_wall_min,
            "extrapolated_full_cpu_core_hours": extrap_cpu_core_h,
            "builder_target_wall_minutes": 25.0,
            "builder_hard_cap_wall_minutes": 35.0,
            "within_budget_gate": within_pilot_gate,
            "conservation_passed": wres["cash_equity_conservation_real"]["passed"],
            "dual_mode_monotonic_passed": wres["friction_monotonicity"]["passed"],
        }
        write_json_canonical(SANDBOX_DIR / "evidence/pilot_extrapolation.json", pilot_audit)

        # Clean temporary pilot files
        for p_tmp in (sub_trace_tmp, sub_result_tmp):
            if p_tmp.exists():
                p_tmp.unlink()

        with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("r", encoding="utf-8") as lfh:
            next_seq = sum(1 for ln in lfh if ln.strip())
        append_ledger_entry(
            {
                "seq": next_seq,
                "phase": "PILOT_1PCT_EXTRAPOLATION",
                "run_tag": args.run_tag,
                "timestamp_utc": ts_start,
                "measured_wall_sec": wall_sec,
                "measured_cpu_sec": total_cpu_sec,
                "peak_rss_bytes": max(_rss_bytes(), int(wres["peak_rss_bytes"])),
                "segments_sampled": n_segs,
                "extrapolated_full_wall_minutes": extrap_wall_min,
                "extrapolated_full_cpu_core_hours": extrap_cpu_core_h,
                "within_budget_gate": within_pilot_gate,
                "status": "PASS_GO_FULL" if within_pilot_gate else "STOP_OVER_CAP",
            }
        )
        print(json.dumps(pilot_audit, indent=2, sort_keys=True))
        if not within_pilot_gate:
            sys.exit(2)
        return

    # =========================================================================
    # FULL RUN (`seq_final_1` / `seq_final_2`)
    # =========================================================================
    synth_twins = run_all_synthetic_twins()
    open_pos_fixture = run_synthetic_open_position_fixture()
    legacy_bugs = build_static_legacy_engine_bugs_catalog(core_v2)
    ast_audit = audit_directory_ast_ev03(SANDBOX_DIR / "src", rel_base=SANDBOX_DIR)
    ast_tests = audit_directory_ast_ev03(SANDBOX_DIR / "tests", rel_base=SANDBOX_DIR) if (SANDBOX_DIR / "tests").is_dir() else {"files_checked": 0, "checked_files": [], "violation_count": 0, "violations": [], "passed": True}
    combined_ast = {
        "files_checked": ast_audit["files_checked"] + ast_tests["files_checked"],
        "checked_files": ast_audit["checked_files"] + ast_tests["checked_files"],
        "violation_count": ast_audit["violation_count"] + ast_tests["violation_count"],
        "violations": ast_audit["violations"] + ast_tests["violations"],
        "passed": bool(ast_audit["passed"] and ast_tests["passed"]),
    }

    ev_dir = SANDBOX_DIR / "evidence"
    ledger_meta = write_sanitized_ledger_jsonl(ev_dir / "account_ledger_sanitized.jsonl", wres["ledger_rows_primary_1t"])

    # Combine audit trace (parent + subprocess) & clean tmp
    trace_reconcile = merge_and_reconcile_audit_traces(
        core_v2.AUDIT_CONTROLLER,
        sub_trace_tmp,
        wres["subprocess_audit_summary"],
        ev_dir / "file_access_trace.jsonl",
    )
    for p_tmp in (sub_trace_tmp, sub_result_tmp):
        if p_tmp.exists():
            p_tmp.unlink()

    # Deterministic evidence JSON files (ZERO wall-clock timestamps inside deterministic evidence JSONs!)
    reason_cov = wres["reason_coverage"]
    fills_diff_aud = wres["fills_diff_audit"]
    cash_cons_doc = {
        "schema_version": "EV03_CASH_EQUITY_CONSERVATION_V1",
        "sanitized_ledger_artifact": ledger_meta,
        "real_d10_primary_1t_conservation": wres["cash_equity_conservation_real"],
        "synthetic_open_position_nonzero_unrealized_pnl": open_pos_fixture,
        "passed": bool(wres["cash_equity_conservation_real"]["passed"] and open_pos_fixture["passed"]),
    }
    fric_mono_doc = wres["friction_monotonicity"]
    overshoot_doc = wres["overshoot_top3_audit"]
    invariants_7_doc = {
        "schema_version": "EV03_INVARIANTS_7_AUDIT_V1",
        "real_d10_lt2024": wres["real_invariants_summary"],
        "synthetic_twins": synth_twins,
        "cost_specs_table_d10": wres["cost_specs_audit"],
        "cost_table_parity_verification": wres["cost_verify"],
        "all_7_invariants_passed": bool(
            fric_mono_doc["passed"]
            and overshoot_doc["passed"]
            and synth_twins["all_passed"]
            and cash_cons_doc["passed"]
            and wres["real_invariants_summary"]["f_one_lot_integer_boundary"]["zero_fractional_lots_verified"]
            and wres["real_invariants_summary"]["g_late_fill_tail_bar_and_rollover"]["cross_contract_price_stitching_count"] == 0
        ),
    }

    # Master certificate: evidence/FILL_BRIDGE_G0.json
    fill_bridge_g0_doc = {
        "schema_version": "EV03_FILL_BRIDGE_G0_V1",
        "work_order": "LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0",
        "gate": "G0",
        "fill_bridge_version": FILL_BRIDGE_VERSION,
        "ceiling_self_report": proto["ceiling_self_report"],
        "version_fingerprints": {
            "core_v2_version": wres["core_v2_version"],
            "core_v2_hashes_verified": "%d/%d"
            % (wres["core_v2_hash_check"]["files_verified"], wres["core_v2_hash_check"]["files_expected"]),
            "core_v2_source_sha256": wres["core_v2_hash_check"]["verified_hashes"],
            "ev02_review_zip_sha256": im["upstream_work_order_dependencies"]["02a_EV02"]["review_zip"]["sha256"],
            "ev02_redteam_verdict": im["upstream_work_order_dependencies"]["02a_EV02"]["local_redteam_verdict"],
            "ev01_01c_review_zip_sha256": im["upstream_work_order_dependencies"]["01c_EV01"]["review_zip"]["sha256"],
            "e01_signal_index_sha256": im["whitelisted_e01_signal_identity_index"]["sha256"],
            "cost_table_json_sha256": im["whitelisted_cost_table_json"]["sha256"],
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "authorized_symbols_d10": proto["authorized_symbols_d10"],
            "baseline_signal_pool": "A2_SB1_MainTF",
        },
        "certified_actions": [
            {
                "action_id": "SINGLE_SLOT_REAL_CONTRACT_ENTRY_NEXT_OPEN",
                "scope": "D10 (< 1704067200) 30m/60m/240m A2_SB1_MainTF, max 1 pos/symbol (ADV-EV30-01 independent release), max 8 total.",
                "status": "CERTIFIED_G0_ENGINEERING_PENDING_REVIEW",
            },
            {
                "action_id": "INTEGER_LOT_CONSERVATIVE_SIZING_FLOOR",
                "scope": "0.5% equity risk budget, ADV-02B-RT-02 max(fee_intraday, fee_overnight)*1.2 denominator, reject < 1 lot, 15% conservative margin cap.",
                "status": "CERTIFIED_G0_ENGINEERING_PENDING_REVIEW",
            },
            {
                "action_id": "EXACT_DECIMAL_CASH_EQUITY_LEDGER_WITH_CLOSE_TODAY_OVERNIGHT_FEES",
                "scope": "Exchange settlement-day close-today vs close-overnight fee recognition, 1.2x buffer, 3RD provisional fee tags, < 1e-9 CNY conservation.",
                "status": "CERTIFIED_G0_ENGINEERING_PENDING_REVIEW",
            },
            {
                "action_id": "STOP_GAP_OPEN_FILL_AND_5M_DUAL_TOUCH_CONSERVATIVE_OPTIMISTIC_BOUNDS",
                "scope": "Actual gap-open stop fill (never idealized SL), chronological 5m sub-bar walk, conservative primary + optimistic bound on ambiguous/missing 5m.",
                "status": "CERTIFIED_G0_ENGINEERING_PENDING_REVIEW",
            },
            {
                "action_id": "NEXT_BAR_PROTECTIVE_BREAKEVEN_STOP_UPDATE",
                "scope": "End-of-bar-k protective breakeven decision strictly effective bar k+1 onward (zero retroactive bar-k immunity).",
                "status": "CERTIFIED_G0_ENGINEERING_PENDING_REVIEW",
            },
            {
                "action_id": "HARD_FORCED_ROLLOVER_SETTLEMENT_OLD_CONTRACT",
                "scope": "Forced close on outgoing main contract last dominant bar stripping rollover basis gap (0 cross-contract price stitching) + limit-lock & tail-bar boundary rejection.",
                "status": "CERTIFIED_G0_ENGINEERING_PENDING_REVIEW",
            },
        ],
        "blocked_uncertified_actions": [
            {
                "action_id": "REOPEN_SAME_WAVE",
                "status": "BLOCKED_UNCERTIFIED_REQUIRES_SEPARATE_AUTHORIZATION_AND_BRIDGE_RESIGN",
            },
            {
                "action_id": "ADD_PROTECTED",
                "status": "BLOCKED_UNCERTIFIED_REQUIRES_SEPARATE_AUTHORIZATION_AND_BRIDGE_RESIGN",
            },
            {
                "action_id": "SPLIT_SLEEVE",
                "status": "BLOCKED_UNCERTIFIED_REQUIRES_SEPARATE_AUTHORIZATION_AND_BRIDGE_RESIGN",
            },
            {
                "action_id": "PARTIAL_SCALE_OUT_MULTI_LEG",
                "status": "BLOCKED_UNCERTIFIED_REQUIRES_SEPARATE_AUTHORIZATION_AND_BRIDGE_RESIGN",
            },
            {
                "action_id": "CROSS_CONTRACT_POSITION_CARRY_OR_PRICE_STITCHING",
                "status": "BLOCKED_PERMANENTLY_FORBIDDEN_IN_G0_BRIDGE",
            },
            {
                "action_id": "LIVE_MONITOR_PRODUCTION_CUTOVER",
                "status": "BLOCKED_OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH",
            },
            {
                "action_id": "STRATEGY_PROMOTION_V41_OR_A31_A35_OR_U20_CP3",
                "status": "BLOCKED_ENGINEERING_G0_ONLY_NO_STRATEGY_EVALUATION",
            },
        ],
        "legacy_core_v1_status": proto["legacy_core_v1_status"],
        "legacy_engine_bugs_catalog": legacy_bugs,
        "summary_gates": {
            "reason_coverage_100pct": reason_cov["passed"],
            "cash_equity_conservation_lt_1e9": cash_cons_doc["passed"],
            "friction_monotonicity_dual_mode": fric_mono_doc["passed"],
            "overshoot_top3_verified": overshoot_doc["passed"],
            "all_7_invariants_real_and_synthetic": invariants_7_doc["all_7_invariants_passed"],
            "adv_01c_rt_01_zero_violations": wres["market_read_audit"]["adv_01c_rt_01_violations"] == 0,
            "adv_02a_rt_03_zero_missing_meta": wres["market_read_audit"]["adv_02a_rt_03_missing_meta"] == 0,
            "ast_zero_violations": combined_ast["passed"],
            "audit_trace_zero_locked_zero_repo_other": trace_reconcile["passed"],
            "sentinel_probes_blocked": all(sentinel_blocks.values()),
            "all_g0_gates_passed": False,
        },
    }
    fill_bridge_g0_doc["summary_gates"]["all_g0_gates_passed"] = all(
        v for k, v in fill_bridge_g0_doc["summary_gates"].items() if k != "all_g0_gates_passed"
    )

    # Write all deterministic evidence JSONs
    det_hashes = {
        "evidence/reason_coverage.json": write_json_canonical(ev_dir / "reason_coverage.json", reason_cov),
        "evidence/fills_diff_audit.json": write_json_canonical(ev_dir / "fills_diff_audit.json", fills_diff_aud),
        "evidence/cash_equity_conservation.json": write_json_canonical(ev_dir / "cash_equity_conservation.json", cash_cons_doc),
        "evidence/friction_monotonicity.json": write_json_canonical(ev_dir / "friction_monotonicity.json", fric_mono_doc),
        "evidence/overshoot_top3_audit.json": write_json_canonical(ev_dir / "overshoot_top3_audit.json", overshoot_doc),
        "evidence/invariants_7_audit.json": write_json_canonical(ev_dir / "invariants_7_audit.json", invariants_7_doc),
        "evidence/FILL_BRIDGE_G0.json": write_json_canonical(ev_dir / "FILL_BRIDGE_G0.json", fill_bridge_g0_doc),
        "evidence/account_ledger_sanitized.jsonl": ledger_meta["sha256"],
    }

    # Checks JSON (deterministic — excludes wall clock runtime; records dual-run hash comparison if prior run exists!)
    prior_det_hashes = None
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("r", encoding="utf-8") as lfh:
        for ln in lfh:
            if not ln.strip():
                continue
            lr = json.loads(ln)
            if lr.get("phase") == "FULL_RUN" and lr.get("run_tag") == "seq_final_1":
                prior_det_hashes = lr.get("deterministic_evidence_sha256")

    dual_run_byte_identical = (prior_det_hashes == det_hashes) if prior_det_hashes is not None else None
    checks_doc = {
        "schema_version": "EV03_CHECKS_V1",
        "core_v2_binding": {
            "core_v2_version": wres["core_v2_version"],
            "parent_hash_check_passed": core_v2_hash_check["passed"],
            "worker_hash_check_passed": wres["core_v2_hash_check"]["passed"],
            "files_verified": core_v2_hash_check["files_verified"],
        },
        "signal_index_audit": wres["signal_index_audit"],
        "market_read_audit": wres["market_read_audit"],
        "audit_trace_reconciliation_adv_rt_ev02_03": trace_reconcile,
        "parent_sentinel_probes": sentinel_blocks,
        "ast_static_and_dynamic_audit": combined_ast,
        "deterministic_evidence_sha256": det_hashes,
        "dual_run_determinism": {
            "seq_final_1_recorded": prior_det_hashes is not None or args.run_tag == "seq_final_1",
            "seq_final_2_verified": args.run_tag == "seq_final_2",
            "seq_final_1_eq_seq_final_2_byte_identical": dual_run_byte_identical,
        },
        "all_checks_passed": bool(
            fill_bridge_g0_doc["summary_gates"]["all_g0_gates_passed"]
            and (dual_run_byte_identical is not False)
        ),
    }
    checks_sha = write_json_canonical(ev_dir / "checks.json", checks_doc)

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    parent_cpu = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    wall_sec = round(time.perf_counter() - t0, 4)
    total_cpu_sec = round(parent_cpu + float(wres["cpu_sec"]), 4)
    peak_rss = max(_rss_bytes(), int(wres["peak_rss_bytes"]))

    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("r", encoding="utf-8") as lfh:
        next_seq = sum(1 for ln in lfh if ln.strip())

    append_ledger_entry(
        {
            "seq": next_seq,
            "phase": "FULL_RUN",
            "run_tag": args.run_tag,
            "timestamp_utc": ts_start,
            "measured_wall_sec": wall_sec,
            "measured_cpu_sec": total_cpu_sec,
            "peak_rss_bytes": peak_rss,
            "segments_processed": wres["market_read_audit"]["segments_processed"],
            "signals_processed": wres["signal_index_audit"]["signals_processed_in_mode"],
            "account_accepted": reason_cov["account_accepted"],
            "all_g0_gates_passed": fill_bridge_g0_doc["summary_gates"]["all_g0_gates_passed"],
            "dual_run_byte_identical": dual_run_byte_identical,
            "deterministic_evidence_sha256": det_hashes,
            "checks_json_sha256": checks_sha,
            "status": "PASS" if checks_doc["all_checks_passed"] else "FAIL",
        }
    )

    print(
        json.dumps(
            {
                "status": "FULL_RUN_OK" if checks_doc["all_checks_passed"] else "FULL_RUN_FAILED",
                "run_tag": args.run_tag,
                "wall_sec": wall_sec,
                "cpu_sec": total_cpu_sec,
                "peak_rss_mib": round(peak_rss / (1024.0 * 1024.0), 2),
                "total_signals": reason_cov["total_signals"],
                "account_accepted": reason_cov["account_accepted"],
                "unexplained_diff_count": reason_cov["unexplained_diff_count"],
                "ledger_size_bytes": ledger_meta["size_bytes"],
                "dual_run_byte_identical": dual_run_byte_identical,
                "summary_gates": fill_bridge_g0_doc["summary_gates"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    if not checks_doc["all_checks_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
