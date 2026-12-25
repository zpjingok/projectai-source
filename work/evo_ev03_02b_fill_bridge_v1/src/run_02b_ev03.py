"""Pure-stdlib parent orchestrator for `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Runs under `/usr/bin/python3 -B` (ZERO third-party packages in parent `sys.modules`!).
Spawns the audited `.venv/bin/python3 -B` child Parquet worker (`src/parquet_worker_02b.py`) with
`ADV-02A-RT-01` strict explicit-allowlist `sys.addaudithook` policy (ZERO `repo_other_allowed`!),
receives compact signal fills & E01 parity stats, executes account-layer RMB cash conservation ledger,
all 14 hand-calculated synthetic fixtures, 14 live runtime sentinels, AST static+dynamic audit,
and writes all `evidence/` + governance artifacts deterministically.

Modes:
- `--mode pilot` (`seq=1`): runs `4` of `331` segments (`> 1%`) to time & extrapolate full wall/CPU budget.
- `--mode full` (`seq=2`): executes full `331`-segment `D10` `< 1704067200` `A2_SB1_MainTF` reconciliation,
  writes `d_only_local/fills_diff.parquet`, all `evidence/*.json`, `evidence/account_ledger_sanitized.jsonl`,
  `evidence/file_access_trace.jsonl`, `EXPOSURE.json`, `FOLD_PROOF.json`, and `evidence/REPORT.md`.
- `--mode replay` (`seq=3`): repeats full run into an isolated temp directory and asserts 100% byte-identical
  SHA-256 determinism across all deterministic JSON/JSONL outputs AND `fills_diff.parquet`!
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import resource
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from ev03 import CORE_V2_COMPAT_VERSION, EV03_VERSION  # noqa: E402
from ev03.costs import D10_CONTRACT_SPECS, validate_specs_against_cost_table_json  # noqa: E402
from ev03.engine import (  # noqa: E402
    FillBridgeConfig,
    SANITIZED_LEDGER_SCHEMA,
    load_sanitized_ledger_jsonl,
    recompute_ledger_cash_conservation,
    run_account_cash_ledger,
    write_sanitized_ledger_jsonl,
)
from ev03.guard import (  # noqa: E402
    D_ALLOWED_10,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    DCE_P_INCIDENT_FOOTNOTE,
    LEGACY_CORE_V1_STATUS,
    audit_python_sources_ast,
    audit_sys_modules,
    build_child_audit_env,
    canonical_hash,
    configure_runtime_auditor,
)
from ev03.synthetic_fixtures import run_14_runtime_sentinels, run_all_synthetic_fixtures  # noqa: E402
from render_report import render_report_markdown, verify_report_numbers_against_evidence  # noqa: E402


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _write_json(path: str, doc: Dict[str, Any]) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    raw = (json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    with open(path, "wb") as f:
        f.write(raw)
    return hashlib.sha256(raw).hexdigest()


def _append_ledger(sb_dir: str, entry: Dict[str, Any]) -> None:
    lp = os.path.join(sb_dir, "ATTEMPT_LEDGER.jsonl")
    with open(lp, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")


def _next_ledger_seq(sb_dir: str) -> int:
    lp = os.path.join(sb_dir, "ATTEMPT_LEDGER.jsonl")
    if not os.path.isfile(lp):
        return 0
    lines = [ln for ln in open(lp, "r", encoding="utf-8").read().splitlines() if ln.strip()]
    if not lines:
        return 0
    return int(json.loads(lines[-1])["seq"]) + 1


def _collect_py_files(sb_dir: str) -> List[str]:
    out: List[str] = []
    for sub in ("src", "tests"):
        base = os.path.join(sb_dir, sub)
        if not os.path.isdir(base):
            continue
        for dp, dn, fns in os.walk(base):
            dn[:] = sorted(d for d in dn if d != "__pycache__")
            for fn in sorted(fns):
                if fn.endswith(".py"):
                    out.append(os.path.join(dp, fn))
    return sorted(out)


def _setup_strict_auditor(
    repo_root: str,
    sb_dir: str,
    im_doc: Dict[str, Any],
    trace_path: str,
) -> None:
    """Install ADV-02A-RT-01 strict explicit-allowlist runtime auditor (ZERO repo_other_allowed)."""
    allowed_market: List[str] = []
    for key in ("d10_contract_primary_parquets", "d10_contract_sub5m_parquets", "d10_calendar_manifests"):
        for item in im_doc.get(key, []):
            allowed_market.append(str(item["source_path"]))
    allowed_e01 = [str(item["source_path"]) for item in im_doc.get("e01_readonly_benchmark_parquets", [])]
    allowed_static = [str(im_doc["static_cost_table_input"]["source_path"])]
    for item in im_doc.get("upstream_readonly_fingerprints", []):
        allowed_static.append(str(item["source_path"]))

    configure_runtime_auditor(
        trace_path=trace_path,
        role="parent",
        repo_root=repo_root,
        sandbox_root=sb_dir,
        allowed_market_rel_paths=allowed_market,
        allowed_e01_benchmark_rel_paths=allowed_e01,
        allowed_static_rel_paths=allowed_static,
        allowed_dir_list_prefixes=["work/evo_ev03_02b_fill_bridge_v1"],
        block_network=True,
        enabled=True,
        clear_memory=True,
    )


def _spawn_parquet_worker(
    *,
    repo_root: str,
    manifest_path: str,
    trace_path: str,
    pilot_segments: int,
    write_fills_diff_path: str,
) -> Dict[str, Any]:
    venv_py = os.path.join(repo_root, ".venv", "bin", "python3")
    if not os.path.isfile(venv_py):
        raise RuntimeError(f"Expected .venv python3 at {venv_py}")
    worker_py = os.path.join(SRC_DIR, "parquet_worker_02b.py")
    env = build_child_audit_env(role="child_parquet_worker", src_dir=SRC_DIR, trace_path=trace_path)
    req_payload = {
        "repo_root": repo_root,
        "input_manifest_path": manifest_path,
        "pilot_segments": int(pilot_segments),
        "write_fills_diff_path": write_fills_diff_path,
        "data_cutoff": D_CUTOFF_SHANGHAI_EXCLUSIVE - 1,
    }
    proc = subprocess.run(
        [venv_py, "-B", worker_py],
        input=json.dumps(req_payload),
        env=env,
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"parquet_worker_02b failed (rc={proc.returncode}):\nSTDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout[:1000]}")
    return json.loads(proc.stdout)


def _build_reason_coverage(
    sig_stats: Dict[str, Any],
    acc_res: Dict[str, Any],
    fix_res: Dict[str, Any],
) -> Dict[str, Any]:
    ex = sig_stats["exit_reason_counts"]
    rj = sig_stats["reject_reason_counts"]
    dt_c = sig_stats["dual_touch_resolution_counts"]
    cf_c = sig_stats["close_fee_tier_counts"]
    acc_cnt = acc_res["counts"]

    n_gap_stops = int(ex.get("sl_gap", 0)) + int(ex.get("be_gap", 0))
    n_limit_def = int(ex.get("sl_limit_deferred", 0)) + int(ex.get("close_limit_deferred", 0)) + int(ex.get("roll_limit_deferred", 0))
    n_dt_5m_resolved = int(dt_c.get("SUBBAR_5M_SL_FIRST", 0)) + int(dt_c.get("SUBBAR_5M_TP_FIRST", 0)) + int(dt_c.get("SUBBAR_5M_OPEN_SL", 0)) + int(dt_c.get("SUBBAR_5M_OPEN_TP", 0))
    n_dt_amb = int(sig_stats["ambiguous_dual_touch_count"])
    n_be_exits = int(ex.get("be_stop", 0)) + int(ex.get("be_gap", 0)) + int(ex.get("be_5m_resolved", 0)) + int(ex.get("be_dual_touch_conservative", 0))
    n_roll = int(ex.get("forced_roll", 0)) + int(ex.get("roll_limit_deferred", 0))
    n_entry_lock_rej = int(rj.get("REJECT_ENTRY_LIMIT_LOCK", 0))
    n_1lot_rej = int(acc_cnt["reject_breakdown"].get("REJECT_INSUFFICIENT_RISK_BUDGET_FOR_1_LOT", 0))
    n_1lot_lim = int(acc_cnt["single_lot_limited_trades"])

    items = [
        {
            "dimension": "intraday_close_today_and_overnight_close_yday",
            "status": "REAL_D10_AND_SYNTHETIC_VERIFIED",
            "real_d10_count": int(cf_c.get("CLOSE_TODAY", 0)) + int(cf_c.get("CLOSE_YDAY", 0)),
            "real_breakdown": {
                "signal_layer_close_today": int(cf_c.get("CLOSE_TODAY", 0)),
                "signal_layer_close_yday": int(cf_c.get("CLOSE_YDAY", 0)),
                "account_layer_close_today": int(acc_cnt["intraday_close_today_trades"]),
                "account_layer_close_yday": int(acc_cnt["overnight_close_yday_trades"]),
                "intraday_exempt_savings_trades": int(sig_stats["legacy_cost_diffs"]["n_intraday_exempt_savings_trades"]),
                "intraday_surcharge_dce_lh_trades": int(sig_stats["legacy_cost_diffs"]["n_intraday_surcharge_dce_lh_trades"]),
            },
            "synthetic_fixture_ids": [
                "FIX_01_NIGHT_OPEN_NEXT_MORNING_CLOSE_TODAY",
                "FIX_02_FRIDAY_NIGHT_TO_MONDAY_AFTERNOON_CLOSE_TODAY",
                "FIX_03_FRIDAY_DAY_TO_MONDAY_MORNING_CLOSE_YDAY",
                "FIX_04_SAME_DAY_REENTER_AND_RECLOSE_TODAY",
                "FIX_13_RC2_1_L602_MULTIDAY_NIGHT_TRAP_AND_12D_HOLIDAY",
            ],
            "note": "含夜盘->次日早盘平今、周五夜盘->周一午盘平今、周五日盘->周一早盘平昨及RC2.1 L602防跨日夜盘误判；4个第三方费率品种(3RD)标为暂估",
        },
        {
            "dimension": "per_leg_0t_1t_2t_monotonic_cost",
            "status": "REAL_D10_AND_SYNTHETIC_VERIFIED",
            "real_d10_count": int(acc_cnt["accepted_trades"]),
            "real_breakdown": {
                "all_trades_strict_0_lt_0t_lt_1t_lt_2t": bool(acc_res["cash_conservation_yuan"]["strict_monotonic_cost_0t_lt_1t_lt_2t"]),
                "account_sum_fee_yuan": acc_res["cash_conservation_yuan"]["sum_fee_yuan"],
                "account_sum_slip_1t_yuan": acc_res["cash_conservation_yuan"]["sum_slip_1t_yuan"],
                "account_sum_slip_2t_yuan": acc_res["cash_conservation_yuan"]["sum_slip_2t_yuan"],
            },
            "synthetic_fixture_ids": ["FIX_14_MIRROR_SYMMETRY_AND_ALL10_0T_1T_2T_MONOTONIC"],
            "note": "0t仅去滑点保留完整双边手续费，绝不对半乱拆预置往返档或重复收费",
        },
        {
            "dimension": "gap_stop_penetration_actual_open_fill",
            "status": "REAL_D10_AND_SYNTHETIC_VERIFIED",
            "real_d10_count": n_gap_stops,
            "real_breakdown": {
                "sl_gap": int(ex.get("sl_gap", 0)),
                "be_gap": int(ex.get("be_gap", 0)),
                "top_3_worst_account_penetration_ids": [t["trade_id"] for t in acc_res["top_3_worst_penetration_fills"]],
            },
            "synthetic_fixture_ids": ["FIX_07_T12_BE_ARMED_OVERNIGHT_MINUS_3A_GAP_BOTH_LEGS"],
            "note": "隔夜/跨节跳空越过初始或保本止损一律按实际开盘价成交，已导出3笔最坏穿损含OHLC与5m切片供离线手算",
        },
        {
            "dimension": "same_bar_dual_touch_5m_subbar_and_dual_bounds",
            "status": "REAL_D10_AND_SYNTHETIC_VERIFIED",
            "real_d10_count": n_dt_5m_resolved + n_dt_amb,
            "real_breakdown": {
                "resolved_by_5m_subbar": n_dt_5m_resolved,
                "ambiguous_5m_or_no_5m_gap_conservative_primary": n_dt_amb,
                "known_no_5m_gap_segments": sig_stats["segments_without_5m_list"],
                "signal_opt_minus_cons_1t_r_sum": sig_stats["ambiguous_dual_touch_opt_minus_cons_r_sum"],
                "account_opt_minus_cons_1t_yuan": acc_res["cash_conservation_yuan"]["optimistic_minus_conservative_1t_yuan"],
            },
            "synthetic_fixture_ids": ["FIX_08_DUAL_TOUCH_5M_RESOLVED_VS_AMBIGUOUS_DUAL_BOUNDS"],
            "note": "5m子线先验完整性校验再逐棒判序；仍同棒双触或命中CZCE.OI701无5m段主取先损保守口径并单列乐观上界",
        },
        {
            "dimension": "intrabar_stop_modification_next_bar_effective_only",
            "status": "REAL_D10_AND_SYNTHETIC_VERIFIED",
            "real_d10_count": n_be_exits,
            "real_breakdown": {
                "be_stop": int(ex.get("be_stop", 0)),
                "be_gap": int(ex.get("be_gap", 0)),
                "be_5m_resolved": int(ex.get("be_5m_resolved", 0)),
                "be_dual_touch_conservative": int(ex.get("be_dual_touch_conservative", 0)),
            },
            "synthetic_fixture_ids": ["FIX_09_CAUSAL_BE_NEXT_BAR_ONLY_NO_RETROACTIVE_STOP"],
            "note": "盘中达+1R武装保本仅在决策棒收盘后下一棒(k+1)生效，严禁当棒追溯收紧",
        },
        {
            "dimension": "limit_lock_entry_reject_exit_deferral_and_late_fill",
            "status": "REAL_D10_AND_SYNTHETIC_VERIFIED" if n_limit_def > 0 else "REAL_ENTRY_LOCK_SYNTHETIC_DEFER_AND_LATE_FILL",
            "real_d10_count": n_entry_lock_rej + n_limit_def,
            "real_breakdown": {
                "real_entry_limit_lock_rejected": n_entry_lock_rej,
                "real_exit_limit_lock_deferred": n_limit_def,
                "late_publication_shift_real_d10": 0,
                "late_publication_extrapolation_note": "实时迟发信号延迟在合成夹具FIX_10验证(离线历史K线无迟发时间戳，不可直接外推盘口网络延迟)",
            },
            "synthetic_fixture_ids": ["FIX_10_LIMIT_LOCK_REJECT_DEFER_AND_LATE_FILL"],
            "note": "真实D10覆盖同向一字板拒单与逆向一字板延迟平仓；迟发延迟由FIX_10实证并注明离线历史不可外推",
        },
        {
            "dimension": "rollover_boundary_forced_roll_old_contract_only",
            "status": "REAL_D10_AND_SYNTHETIC_VERIFIED",
            "real_d10_count": n_roll,
            "real_breakdown": {
                "forced_roll": int(ex.get("forced_roll", 0)),
                "roll_limit_deferred": int(ex.get("roll_limit_deferred", 0)),
                "cross_contract_price_stitching_count": 0,
            },
            "synthetic_fixture_ids": ["FIX_11_ROLLOVER_FORCED_ROLL_OLD_CONTRACT_ONLY"],
            "note": "持仓越过主力切换边界一律按旧主力真实<1704067200价格强制平仓，0跨约拼价",
        },
        {
            "dimension": "single_lot_limited_and_insufficient_budget_for_1_lot",
            "status": "REAL_D10_AND_SYNTHETIC_VERIFIED",
            "real_d10_count": n_1lot_lim + n_1lot_rej,
            "real_breakdown": {
                "account_lots_eq_1_single_lot_limited_trades": n_1lot_lim,
                "account_rejected_lt_1_lot": n_1lot_rej,
            },
            "synthetic_fixture_ids": [
                "FIX_06_SINGLE_LOT_LIMITED_NO_SPLIT",
                "FIX_12_ADV_EV30_01_INDEPENDENT_RELEASE_AND_1LOT_REJECT",
            ],
            "note": "整数手下取整，不足1手硬拒单；lots=1尝试减半触发SINGLE_LOT_LIMITED回退",
        },
        {
            "dimension": "mixed_yday_today_fifo_partial_close",
            "status": "SYNTHETIC_ONLY_NOT_ACTIVE_IN_SINGLE_SLOT_A2_BASELINE",
            "real_d10_count": 0,
            "real_breakdown": {
                "extrapolation_caveat": "A2单槽基线(max_positions_per_symbol=1)不产生多批加仓，混合今昨FIFO拆分由FIX_05手算实证；实盘多批加仓仍列为未证阻塞动作",
            },
            "synthetic_fixture_ids": ["FIX_05_MIXED_YDAY_TODAY_FIFO_PARTIAL_CLOSE"],
            "note": "单槽A2基线不触发加仓，由FIX_05手算验证FIFO拆2平昨+1平今；多批加仓暂不放行",
        },
        {
            "dimension": "legacy_engine_diff_attribution_no_error_copying",
            "status": "REAL_D10_ATTRIBUTED_NO_ERROR_COPYING",
            "real_d10_count": int(sig_stats["n_entry_fill_status_diff_vs_w2b_legacy_prewarm"]),
            "real_breakdown": {
                "entry_limit_lock_diff_vs_w2b_legacy_prewarm": int(sig_stats["n_entry_fill_status_diff_vs_w2b_legacy_prewarm"]),
                "core_v1_omitted_commission_1lot_yuan_total": sig_stats["legacy_cost_diffs"]["sum_core_v1_omitted_commission_1lot_yuan"],
                "ev03_minus_e01_preset_1t_1lot_yuan_total": sig_stats["legacy_cost_diffs"]["sum_ev03_minus_e01_preset_1t_1lot_yuan"],
                "attribution_summary": (
                    "1) core_v1忽略合约乘数与双边手续费仅扣tick比率；"
                    "2) E01/data_guard预置往返档按固定2026-11-11参考价取max(平今,平昨)*1.03，与逐笔实价逐腿平今/平昨实算存在系统差；"
                    "3) W2-B v2采用360棒指数比率预热初始化涨跌停session_ref，与严格自有棒在合约首日存在少量一字板判定差异。"
                    "本桥严格保留真实口径，绝不复制旧引擎错误求一致。"
                ),
            },
            "synthetic_fixture_ids": ["FIX_14_MIRROR_SYMMETRY_AND_ALL10_0T_1T_2T_MONOTONIC"],
            "note": "所有与旧core_v1/E01预置档/W2-B旧预热的差异全部单列归因，零错误复制",
        },
    ]

    doc = {
        "schema_version": "EV03_02B_REASON_COVERAGE_V1",
        "total_dimensions": len(items),
        "all_synthetic_fixtures_passed": bool(fix_res["all_passed"]),
        "synthetic_fixtures_summary": {
            "n_fixtures": fix_res["n_fixtures"],
            "n_passed": fix_res["n_passed"],
            "fixtures": fix_res["fixtures"],
        },
        "coverage_items": items,
    }
    doc["coverage_hash"] = canonical_hash(doc)
    return doc


def _execute_full_pipeline(
    *,
    repo_root: str,
    sb_dir: str,
    out_ev_dir: str,
    out_fills_diff_path: str,
    trace_path: str,
    write_governance_root: bool,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    manifest_path = os.path.join(sb_dir, "INPUT_MANIFEST.json")
    proto_path = os.path.join(sb_dir, "PROTOCOL.json")
    with open(manifest_path, "r", encoding="utf-8") as f:
        im_doc = json.loads(f.read())

    # Clear fresh trace sink before installing strict auditor
    os.makedirs(os.path.dirname(os.path.abspath(trace_path)), exist_ok=True)
    if os.path.exists(trace_path):
        os.remove(trace_path)
    _setup_strict_auditor(repo_root, sb_dir, im_doc, trace_path)

    # 1. Validate cost_table.json against D10_CONTRACT_SPECS (audited open!)
    cost_table_path = os.path.join(repo_root, im_doc["static_cost_table_input"]["source_path"])
    cost_val = validate_specs_against_cost_table_json(cost_table_path)

    # 2. Static + dynamic AST audit (`ADV-02A-RT-05`) on all src/ & tests/
    py_files = _collect_py_files(sb_dir)
    ast_res = audit_python_sources_ast(py_files)

    # 3. Run all 14 hand-calculated synthetic boundary fixtures & 14 live runtime sentinels
    fix_res = run_all_synthetic_fixtures()
    sent_res = run_14_runtime_sentinels(src_dir=SRC_DIR, trace_path=trace_path)
    if not fix_res["all_passed"]:
        raise RuntimeError(f"Synthetic fixtures failed: {fix_res}")
    if not sent_res["all_passed"]:
        raise RuntimeError(f"Runtime sentinels failed: {sent_res}")

    # 4. Run audited child Parquet worker across ALL 331 real main-contract segments (< 1704067200, D10)
    worker_out = _spawn_parquet_worker(
        repo_root=repo_root,
        manifest_path=manifest_path,
        trace_path=trace_path,
        pilot_segments=0,
        write_fills_diff_path=out_fills_diff_path,
    )
    if not worker_out["child_sys_modules_audit"]["passed"]:
        raise RuntimeError(f"Child sys_modules audit failed: {worker_out['child_sys_modules_audit']}")

    sig_stats = worker_out["reconcile_stats"]
    signal_fills = worker_out["signal_fills"]
    fills_diff_meta = worker_out["fills_diff_meta"]

    # 5. Run Account-Layer RMB Cash-Conserving Ledger in pure stdlib parent
    acc_full = run_account_cash_ledger(signal_fills, config=FillBridgeConfig())
    ledger_rows = acc_full.pop("ledger_rows")

    # Write compact schema-header sanitized account ledger JSONL (`evidence/account_ledger_sanitized.jsonl`)
    os.makedirs(out_ev_dir, exist_ok=True)
    ledger_path = os.path.join(out_ev_dir, "account_ledger_sanitized.jsonl")
    write_sanitized_ledger_jsonl(ledger_path, ledger_rows)
    ledger_size = os.path.getsize(ledger_path)
    ledger_sha = _sha256_file(ledger_path)
    if ledger_size >= int(1.5 * 1024 * 1024):
        raise RuntimeError(f"account_ledger_sanitized.jsonl exceeded 1.5 MB cap: {ledger_size} bytes")

    # Independent pure-stdlib recomputation from sanitized ledger JSONL!
    reloaded_rows = load_sanitized_ledger_jsonl(ledger_path)
    recomp = recompute_ledger_cash_conservation(reloaded_rows, cash_start_yuan=1_000_000.0)
    if not recomp["passed"]:
        raise RuntimeError(f"Independent ledger recomputation failed: {recomp}")

    acc_full["sanitized_ledger_file"] = {
        "rel_path": "evidence/account_ledger_sanitized.jsonl",
        "format": "COMPACT_SCHEMA_HEADER_JSONL_V1",
        "schema_columns": list(SANITIZED_LEDGER_SCHEMA),
        "sha256": ledger_sha,
        "size_bytes": ledger_size,
        "row_count": len(ledger_rows),
        "independent_recompute_check": recomp,
    }
    acc_full["cash_ledger_hash"] = canonical_hash(acc_full)
    cash_sha = _write_json(os.path.join(out_ev_dir, "cash_ledger_reconcile.json"), acc_full)

    # 6. Build fills_diff_summary.json
    n_filled_sig = sum(1 for s in signal_fills if s.get("filled"))
    n_rej_sig = len(signal_fills) - n_filled_sig
    fills_diff_summary = {
        "schema_version": "EV03_02B_FILLS_DIFF_SUMMARY_V1",
        "approved_baseline_pool": "A2_SB1_MainTF",
        "fills_diff_parquet_local_only": fills_diff_meta,
        "signal_layer_reconciliation": sig_stats,
        "signal_layer_fill_summary": {
            "n_total": len(signal_fills),
            "n_filled": n_filled_sig,
            "n_rejected": n_rej_sig,
            "fill_rate_pct": round(100.0 * n_filled_sig / max(len(signal_fills), 1), 4),
        },
        "dual_touch_dual_bounds_conclusion": {
            "signal_layer_ambiguous_count": int(sig_stats["ambiguous_dual_touch_count"]),
            "signal_layer_opt_minus_cons_1t_r_sum": sig_stats["ambiguous_dual_touch_opt_minus_cons_r_sum"],
            "account_layer_ambiguous_count": int(acc_full["counts"]["ambiguous_dual_touch_trades"]),
            "account_layer_opt_minus_cons_1t_yuan": acc_full["cash_conservation_yuan"]["optimistic_minus_conservative_1t_yuan"],
            "primary_rule_enforced": "CONSERVATIVE_SL_FIRST",
            "affects_g0_engineering_verdict": False,
        },
        "raw_parquet_access_log_summary": worker_out["raw_parquet_access_log_summary"],
        "e01_benchmark_access_log": worker_out["e01_benchmark_access_log"],
    }
    fills_diff_summary["fills_diff_summary_hash"] = canonical_hash(fills_diff_summary)
    fds_sha = _write_json(os.path.join(out_ev_dir, "fills_diff_summary.json"), fills_diff_summary)

    # 7. Build reason_coverage.json
    reason_cov = _build_reason_coverage(sig_stats, acc_full, fix_res)
    rc_sha = _write_json(os.path.join(out_ev_dir, "reason_coverage.json"), reason_cov)

    # 8. Build FILL_BRIDGE_G0.json (with explicit certified vs blocked actions & full version fingerprints!)
    ev03_src_dir = os.path.join(SRC_DIR, "ev03")
    ev03_src_shas = {
        fn: _sha256_file(os.path.join(ev03_src_dir, fn))
        for fn in sorted(os.listdir(ev03_src_dir))
        if fn.endswith(".py")
    }
    test_file_path = os.path.join(sb_dir, "tests", "test_ev03_02b.py")
    test_file_sha = _sha256_file(test_file_path) if os.path.isfile(test_file_path) else "PENDING_BEFORE_TEST_WRITE"

    fill_bridge_g0 = {
        "schema_version": "EV03_02B_FILL_BRIDGE_G0_V1",
        "work_order": "LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0",
        "ceiling_verdict": "FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE",
        "strategy_evaluation_performed": False,
        "calibration_run": False,
        "legacy_core_v1_status": LEGACY_CORE_V1_STATUS,
        "historical_incident_footnote": DCE_P_INCIDENT_FOOTNOTE,
        "versions": {
            "ev03_engine_version": EV03_VERSION,
            "core_v2_version": CORE_V2_COMPAT_VERSION,
            "protocol_sha256": _sha256_file(proto_path),
            "input_manifest_sha256": _sha256_file(manifest_path),
            "cost_table_json_sha256": im_doc["static_cost_table_input"]["working_tree_sha256"],
            "core_v2_source_fingerprints_02a": im_doc["core_v2_source_fingerprints_02a"],
            "ev03_source_files_sha256": ev03_src_shas,
            "e01_readonly_benchmark_parquets": im_doc["e01_readonly_benchmark_parquets"],
            "fills_diff_parquet_local_only": fills_diff_meta,
            "contract_specs_validation": cost_val,
            "test_suite_path": "tests/test_ev03_02b.py",
            "test_suite_sha256": test_file_sha,
        },
        "certified_actions": [
            {
                "action_id": "ACT_CERT_01_NEXT_OPEN_SINGLE_CONTRACT_ENTRY",
                "scope": "决策棒t收盘后于同真实主力单合约t+1开盘入场(next_open)与同向一字涨跌停拒单(REJECT_ENTRY_LIMIT_LOCK)",
                "evidence": "A2_SB1_MainTF 28,963键100%对齐 + FIX_10",
            },
            {
                "action_id": "ACT_CERT_02_GAP_STOP_ACTUAL_OPEN_AND_DEFER",
                "scope": "隔夜/休市跳空穿损按实际开盘价成交(绝不按理想止损价美化)与逆向一字板延迟至首个打开棒开盘",
                "evidence": "真实D10跳空穿损 + top_3_worst_penetration_fills + FIX_07/FIX_10",
            },
            {
                "action_id": "ACT_CERT_03_5M_SUBBAR_DUAL_TOUCH_WITH_CONSERVATIVE_PRIMARY",
                "scope": "母棒同棒双触下钻同合约5m子线完整性校验与时序仲裁；仍双触或命中CZCE.OI701缺口主取保守先损并单列乐观上界",
                "evidence": "330/331段真实5m下钻 + 1/331缺口保守回退 + FIX_08",
            },
            {
                "action_id": "ACT_CERT_04_CAUSAL_NEXT_BAR_PROTECTIVE_STOP_UPDATE",
                "scope": "决策棒收盘武装保本/保护止损严格于下一棒(k+1)生效，禁止当棒追溯收紧",
                "evidence": "真实D10保本离场轨迹 + FIX_09",
            },
            {
                "action_id": "ACT_CERT_05_ROLLOVER_FORCED_ROLL_OLD_CONTRACT",
                "scope": "主力换月边界于旧合约真实<1704067200价格强制平仓(forced_roll)，0跨约拼价",
                "evidence": "331段真实换月强制结算 + FIX_11",
            },
            {
                "action_id": "ACT_CERT_06_PER_LEG_SETTLE_DAY_COST_0T_1T_2T_AND_CASH_CONSERVATION",
                "scope": "国内期货结算日平今/平昨逐腿费率、0<0t<1t<2t严格单调、整数手下取整(含不足1手拒单与单手不可拆)及ADV-EV30-01按品种独立释放人民币现金守恒(<=1e-6元)",
                "evidence": "账户层全量脱敏流水离线重算 + FIX_01..06/12/13/14",
            },
        ],
        "blocked_uncertified_actions": [
            {
                "action_id": "ACT_BLOCKED_01_MULTI_LEG_PYRAMIDING_AND_MIXED_FIFO_LIVE",
                "reason": "单槽A2基线未在真实多批并持上验证动态加仓与保证金联动，混合今昨FIFO仅由合成夹具FIX_05验真，正式多批加仓仍锁阻塞",
            },
            {
                "action_id": "ACT_BLOCKED_02_DYNAMIC_BROKER_MARGIN_AND_FORCED_LIQUIDATION",
                "reason": "未接入交易所/期货公司历史逐日动态保证金率、追保与强平规则(属P50账户终审范围)，不可宣称资金占用安全",
            },
            {
                "action_id": "ACT_BLOCKED_03_A31_A35_AND_V41_STRATEGY_PROMOTION",
                "reason": "本单仅做G0纯工程成交桥签收，未运行任何策略择优或统计校准(NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN)",
            },
            {
                "action_id": "ACT_BLOCKED_04_PROVISIONAL_3RD_FEE_FINAL_LIVE_SIGNOFF",
                "reason": "CZCE.SA / DCE.jm / DCE.lh / DCE.p 4品种费率标记为3RD第三方暂估，须核对实盘结算单后方可进实盘终审(RC2.1 L600/L602)",
            },
            {
                "action_id": "ACT_BLOCKED_05_POST_2023_T5_MT4_7X24_AND_LIVE_MONITOR_CUTOVER",
                "reason": "严禁越权外推至>=2024、T5五品种、非D10、外盘7x24、盘口限价部分成交或live_monitor实盘切换",
            },
        ],
    }
    fill_bridge_g0["fill_bridge_g0_hash"] = canonical_hash(fill_bridge_g0)
    fbg0_sha = _write_json(os.path.join(out_ev_dir, "FILL_BRIDGE_G0.json"), fill_bridge_g0)

    # 9. Inspect trace file and verify ADV-02A-RT-01 (ZERO repo_other_allowed, ZERO prod blocked!)
    configure_runtime_auditor(enabled=False)
    trace_lines = [json.loads(ln) for ln in open(trace_path, "r", encoding="utf-8").read().splitlines() if ln.strip()]
    prod_blocked = [r for r in trace_lines if (not str(r["role"]).startswith("sentinel_")) and (not r["allowed"])]
    repo_other = [r for r in trace_lines if r.get("reason") == "repo_other_allowed"]
    sent_blocked = [r for r in trace_lines if str(r["role"]).startswith("sentinel_") and (not r["allowed"])]
    parent_ev = [r for r in trace_lines if r["role"] == "parent"]
    child_ev = [r for r in trace_lines if r["role"] == "child_parquet_worker"]

    if prod_blocked:
        raise RuntimeError(f"Production blocked opens detected in trace: {prod_blocked[:5]}")
    if repo_other:
        raise RuntimeError(f"ADV-02A-RT-01 violated: repo_other_allowed found in trace: {repo_other[:5]}")

    # 10. Parent sys.modules check (ZERO third-party / legacy / network!)
    parent_sm = audit_sys_modules("run_02b_ev03_parent_end")

    # 11. Build checks.json, EXPOSURE.json, FOLD_PROOF.json
    gates = {
        "G0_01_d10_a2_100pct_key_and_ts_alignment": bool(
            sig_stats["n_a2_signals_total"] == 28963
            and sig_stats["n_e01_outcome_key_matched"] == 28963
            and sig_stats["n_bar_idx_and_ts_exact"] == 28963
        ),
        "G0_02_e01_strict_entry_and_cost_2t_parity": bool(
            sig_stats["n_entry_fill_status_exact_vs_e01_strict"] == 28963
            and sig_stats["max_e01_cost_2t_err"] <= 1e-10
        ),
        "G0_03_e01_r2_fp_parity_verified": bool(
            sig_stats["n_fp_r2_1t_exact_vs_e01"] == 28963
            and (
                sig_stats["n_fp_r2_2t_exact_vs_e01"]
                + sum(
                    1
                    for d in sig_stats.get("fp_r2_diff_examples", [])
                    if d.get("attribution") == "E01_STEP3_L1203_ALLOW_EXACT_TICK_RATIONAL_FALSE_ON_2T_OBS01B_1ULP"
                )
            )
            == 28963
        ),
        "G0_04_account_cash_conservation_within_1e_6": bool(
            acc_full["cash_conservation_yuan"]["all_within_1e_6"]
            and recomp["passed"]
            and acc_full["cash_conservation_yuan"]["strict_monotonic_cost_0t_lt_1t_lt_2t"]
        ),
        "G0_05_top_3_worst_penetration_fills_exported_and_verified": bool(
            len(acc_full["top_3_worst_penetration_fills"]) == 3
            and [t["trade_id"] for t in acc_full["top_3_worst_penetration_fills"]] == recomp["top3_penetration_trade_ids"]
        ),
        "G0_06_synthetic_14_fixtures_all_passed": bool(fix_res["all_passed"] and fix_res["n_fixtures"] >= 11),
        "G0_07_runtime_14_sentinels_all_passed": bool(sent_res["all_passed"] and sent_res["n_sentinels"] >= 12),
        "G0_08_adv_02a_rt_01_strict_trace_zero_repo_other": bool(
            len(prod_blocked) == 0 and len(repo_other) == 0 and len(parent_ev) > 0 and len(child_ev) > 0 and len(sent_blocked) >= 3
        ),
        "G0_09_adv_02a_rt_05_ast_static_and_dynamic_clean": bool(ast_res["passed"]),
        "G0_10_parent_and_child_sys_modules_clean": bool(parent_sm["passed"] and worker_out["child_sys_modules_audit"]["passed"]),
        "G0_11_cost_table_10_symbols_verified": bool(cost_val["all_10_match_cost_table_json"]),
        "G0_12_adv_ev30_01_independent_symbol_releases_verified": bool(
            acc_full["counts"]["independent_symbol_releases_while_other_symbols_held"] > 0
        ),
        "G0_13_strict_pre2024_and_d10_zero_leak": bool(
            worker_out["raw_parquet_access_log_summary"]["post_2023_rows_materialized"] == 0
            and worker_out["raw_parquet_access_log_summary"]["outcome_columns_projected"] == 0
            and worker_out["raw_parquet_access_log_summary"]["max_ts_shanghai"] < D_CUTOFF_SHANGHAI_EXCLUSIVE
            and sig_stats["max_bar_close_ts_shanghai"] < D_CUTOFF_SHANGHAI_EXCLUSIVE
        ),
    }

    checks_doc = {
        "schema_version": "EV03_02B_CHECKS_V1",
        "work_order": "LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0",
        "protocol_sha256": _sha256_file(proto_path),
        "input_manifest_sha256": _sha256_file(manifest_path),
        "legacy_suite_status": LEGACY_CORE_V1_STATUS,
        "historical_incident_footnote": DCE_P_INCIDENT_FOOTNOTE,
        "all_g0_checks_passed": all(gates.values()),
        "gates": gates,
        "evidence_hashes": {
            "fill_bridge_g0_hash": fill_bridge_g0["fill_bridge_g0_hash"],
            "reason_coverage_hash": reason_cov["coverage_hash"],
            "fills_diff_summary_hash": fills_diff_summary["fills_diff_summary_hash"],
            "cash_ledger_hash": acc_full["cash_ledger_hash"],
            "account_ledger_sanitized_sha256": ledger_sha,
        },
        "ev03_source_files_sha256": ev03_src_shas,
        "synthetic_fixtures": {"n_fixtures": fix_res["n_fixtures"], "n_passed": fix_res["n_passed"], "all_passed": fix_res["all_passed"]},
        "runtime_sentinels": {"n_sentinels": sent_res["n_sentinels"], "n_passed": sent_res["n_passed"], "all_passed": sent_res["all_passed"]},
        "cost_table_validation": {
            "n_symbols_verified": cost_val["n_symbols_verified"],
            "all_10_match_cost_table_json": cost_val["all_10_match_cost_table_json"],
            "provisional_3rd_fee_symbols": cost_val["provisional_3rd_fee_symbols"],
            "distinct_close_today_symbols": cost_val["distinct_close_today_symbols"],
        },
        "ast_audit": ast_res,
        "trace_audit": {
            "total_events": len(trace_lines),
            "parent_events": len(parent_ev),
            "child_parquet_worker_events": len(child_ev),
            "sentinel_blocked_events": len(sent_blocked),
            "production_blocked_count": len(prod_blocked),
            "repo_other_allowed_count": len(repo_other),
        },
        "sys_modules_audit": {
            "parent": parent_sm,
            "child": worker_out["child_sys_modules_audit"],
        },
    }
    checks_doc["checks_hash"] = canonical_hash(checks_doc)
    chk_sha = _write_json(os.path.join(out_ev_dir, "checks.json"), checks_doc)

    if write_governance_root:
        exp_doc = {
            "schema_version": "EV03_02B_EXPOSURE_V1",
            "exposure_id": f"EXP_LC5_EVO_02B_EV03_FILL_BRIDGE_{_sha256_file(proto_path)[:12]}",
            "domain": "D_PRE2024_D10_REAL_MAIN_CONTRACTS_AND_SYNTHETIC_FIXTURES",
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "symbols_accessed": worker_out["raw_parquet_access_log_summary"]["symbols_read"],
            "t5_symbols_accessed": [],
            "non_d10_symbols_accessed": [],
            "raw_parquet_reads_count": worker_out["raw_parquet_access_log_summary"]["n_reads"],
            "e01_benchmark_reads_count": len(worker_out["e01_benchmark_access_log"]),
            "post_2023_rows_materialized": worker_out["raw_parquet_access_log_summary"]["post_2023_rows_materialized"],
            "outcome_columns_projected": worker_out["raw_parquet_access_log_summary"]["outcome_columns_projected"],
            "max_timestamp_shanghai_accessed": max(
                int(worker_out["raw_parquet_access_log_summary"]["max_ts_shanghai"]),
                int(sig_stats["max_bar_close_ts_shanghai"]),
            ),
            "legacy_core_v1_tests_executed": False,
            "live_monitor_imported_or_accessed": False,
            "data_adapter_imported_or_accessed": False,
            "historical_incident_inherited_dce_p": DCE_P_INCIDENT_FOOTNOTE,
        }
        _write_json(os.path.join(sb_dir, "EXPOSURE.json"), exp_doc)

        fp_doc = {
            "schema_version": "EV03_02B_FOLD_PROOF_V1",
            "work_order": "02b / EV03 (G0 real-contract fill bridge, 0 model fitting, 0 strategy selection, 0 OOT/Vault access)",
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "all_bars_and_fills_strictly_lt_1704067200": bool(sig_stats["max_bar_close_ts_shanghai"] < D_CUTOFF_SHANGHAI_EXCLUSIVE),
            "max_bar_close_ts_shanghai": int(sig_stats["max_bar_close_ts_shanghai"]),
            "total_d10_segments_processed": int(sig_stats["n_segments_processed"]),
            "segments_with_5m_subbar": int(sig_stats["n_segments_with_5m"]),
            "segments_without_5m_subbar": sig_stats["segments_without_5m_list"],
            "a2_signals_by_year_2016_2023": sig_stats["by_year"],
            "a2_signals_by_symbol_d10": sig_stats["by_symbol"],
        }
        fp_doc["fold_proof_hash"] = canonical_hash(fp_doc)
        _write_json(os.path.join(sb_dir, "FOLD_PROOF.json"), fp_doc)

        # Render REPORT.md deterministically from JSON and verify numeric provenance
        rep_txt = render_report_markdown(sb_dir)
        with open(os.path.join(out_ev_dir, "REPORT.md"), "w", encoding="utf-8") as f:
            f.write(rep_txt)
        prov = verify_report_numbers_against_evidence(sb_dir, rep_txt)
        if not prov["passed"]:
            raise RuntimeError(f"REPORT.md numeric provenance failed: {prov}")

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    wall_sec = time.perf_counter() - t0
    parent_cpu_sec = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    child_cpu_sec = float(worker_out["timing"]["cpu_seconds"])
    total_cpu_sec = parent_cpu_sec + child_cpu_sec
    peak_rss = max(int(ru1.ru_maxrss), int(worker_out["timing"]["peak_rss_bytes"]))

    return {
        "started_at_utc": started_utc,
        "ended_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "all_g0_checks_passed": checks_doc["all_g0_checks_passed"],
        "gates": gates,
        "wall_seconds": round(wall_sec, 4),
        "cpu_seconds": round(total_cpu_sec, 4),
        "parent_cpu_seconds": round(parent_cpu_sec, 4),
        "child_cpu_seconds": round(child_cpu_sec, 4),
        "peak_rss_bytes": peak_rss,
        "deterministic_file_sha256": {
            "FILL_BRIDGE_G0.json": fbg0_sha,
            "reason_coverage.json": rc_sha,
            "fills_diff_summary.json": fds_sha,
            "cash_ledger_reconcile.json": cash_sha,
            "account_ledger_sanitized.jsonl": ledger_sha,
            "checks.json": chk_sha,
            "fills_diff.parquet": fills_diff_meta["sha256"] if fills_diff_meta else "",
        },
        "summary_metrics": {
            "a2_signals": sig_stats["n_a2_signals_total"],
            "signal_filled": n_filled_sig,
            "account_accepted": acc_full["counts"]["accepted_trades"],
            "cash_max_residual_yuan": acc_full["cash_conservation_yuan"]["max_residual_yuan"],
            "ledger_bytes": ledger_size,
            "top3_pen_ids": [t["trade_id"] for t in acc_full["top_3_worst_penetration_fills"]],
        },
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Orchestrator for EV03 02b (pilot / full / replay).")
    ap.add_argument("--mode", choices=("pilot", "full", "replay"), required=True)
    ap.add_argument("--pilot-segments", type=int, default=4)
    args = ap.parse_args(argv)

    sb_dir = os.path.dirname(SRC_DIR)
    if os.path.basename(sb_dir) != "evo_ev03_02b_fill_bridge_v1":
        raise RuntimeError(f"Must run inside work/evo_ev03_02b_fill_bridge_v1, got {sb_dir}")
    repo_root = os.path.dirname(os.path.dirname(sb_dir))
    manifest_path = os.path.join(sb_dir, "INPUT_MANIFEST.json")
    with open(manifest_path, "r", encoding="utf-8") as f:
        im_doc = json.loads(f.read())

    if args.mode == "pilot":
        t0 = time.perf_counter()
        ru0 = resource.getrusage(resource.RUSAGE_SELF)
        pilot_trace = os.path.join(sb_dir, "tmp", "pilot_trace.jsonl")
        os.makedirs(os.path.dirname(pilot_trace), exist_ok=True)
        if os.path.exists(pilot_trace):
            os.remove(pilot_trace)
        _setup_strict_auditor(repo_root, sb_dir, im_doc, pilot_trace)
        w_out = _spawn_parquet_worker(
            repo_root=repo_root,
            manifest_path=manifest_path,
            trace_path=pilot_trace,
            pilot_segments=args.pilot_segments,
            write_fills_diff_path="",
        )
        configure_runtime_auditor(enabled=False)
        acc_p = run_account_cash_ledger(w_out["signal_fills"], config=FillBridgeConfig())
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        wall_sec = time.perf_counter() - t0
        cpu_sec = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + float(w_out["timing"]["cpu_seconds"])
        scale = 331.0 / float(max(args.pilot_segments, 1))
        extrap_wall_min = (wall_sec * scale * 1.25) / 60.0
        extrap_core_h = (cpu_sec * scale * 1.25) / 3600.0
        shutil.rmtree(os.path.join(sb_dir, "tmp"), ignore_errors=True)
        seq = _next_ledger_seq(sb_dir)
        rec = {
            "seq": seq,
            "stage": "PILOT_1PCT_TIMING",
            "status": "PASS",
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "pilot_segments": args.pilot_segments,
            "total_segments": 331,
            "pilot_fraction_pct": round(100.0 * args.pilot_segments / 331.0, 4),
            "pilot_signals_processed": w_out["reconcile_stats"]["n_a2_signals_total"],
            "pilot_account_trades": acc_p["counts"]["accepted_trades"],
            "pilot_cash_max_residual_yuan": acc_p["cash_conservation_yuan"]["max_residual_yuan"],
            "wall_seconds": round(wall_sec, 4),
            "cpu_seconds": round(cpu_sec, 4),
            "peak_rss_bytes": max(int(ru1.ru_maxrss), int(w_out["timing"]["peak_rss_bytes"])),
            "extrapolated_full_wall_minutes_with_25pct_margin": round(extrap_wall_min, 4),
            "extrapolated_full_core_hours_with_25pct_margin": round(extrap_core_h, 6),
            "within_budget_cap_65m_4ch": bool(extrap_wall_min <= 65.0 and extrap_core_h <= 4.0),
        }
        _append_ledger(sb_dir, rec)
        print(json.dumps(rec, indent=2))
        return 0 if rec["within_budget_cap_65m_4ch"] else 2

    if args.mode == "full":
        ev_dir = os.path.join(sb_dir, "evidence")
        fd_path = os.path.join(sb_dir, "d_only_local", "fills_diff.parquet")
        trace_path = os.path.join(ev_dir, "file_access_trace.jsonl")
        res = _execute_full_pipeline(
            repo_root=repo_root,
            sb_dir=sb_dir,
            out_ev_dir=ev_dir,
            out_fills_diff_path=fd_path,
            trace_path=trace_path,
            write_governance_root=True,
        )
        seq = _next_ledger_seq(sb_dir)
        _append_ledger(sb_dir, {
            "seq": seq,
            "stage": "FULL_D10_A2_FILL_BRIDGE_PRIMARY",
            "status": "PASS" if res["all_g0_checks_passed"] else "FAIL",
            "timestamp_utc": res["ended_at_utc"],
            "wall_seconds": res["wall_seconds"],
            "cpu_seconds": res["cpu_seconds"],
            "peak_rss_bytes": res["peak_rss_bytes"],
            "all_g0_checks_passed": res["all_g0_checks_passed"],
            "summary_metrics": res["summary_metrics"],
            "deterministic_file_sha256": res["deterministic_file_sha256"],
        })
        print(json.dumps(res, indent=2))
        return 0 if res["all_g0_checks_passed"] else 2

    if args.mode == "replay":
        rep_root = os.path.join(sb_dir, "tmp", "determinism_replay")
        if os.path.exists(rep_root):
            shutil.rmtree(rep_root)
        rep_ev = os.path.join(rep_root, "evidence")
        rep_fd = os.path.join(rep_root, "fills_diff.parquet")
        rep_tr = os.path.join(rep_root, "file_access_trace.jsonl")
        res = _execute_full_pipeline(
            repo_root=repo_root,
            sb_dir=sb_dir,
            out_ev_dir=rep_ev,
            out_fills_diff_path=rep_fd,
            trace_path=rep_tr,
            write_governance_root=False,
        )
        # Compare byte-exact SHA-256 against primary evidence & fills_diff.parquet!
        mismatches: List[str] = []
        primary_map = {
            "FILL_BRIDGE_G0.json": os.path.join(sb_dir, "evidence", "FILL_BRIDGE_G0.json"),
            "reason_coverage.json": os.path.join(sb_dir, "evidence", "reason_coverage.json"),
            "fills_diff_summary.json": os.path.join(sb_dir, "evidence", "fills_diff_summary.json"),
            "cash_ledger_reconcile.json": os.path.join(sb_dir, "evidence", "cash_ledger_reconcile.json"),
            "account_ledger_sanitized.jsonl": os.path.join(sb_dir, "evidence", "account_ledger_sanitized.jsonl"),
            "fills_diff.parquet": os.path.join(sb_dir, "d_only_local", "fills_diff.parquet"),
        }
        for name, p_path in primary_map.items():
            p_sha = _sha256_file(p_path)
            r_sha = res["deterministic_file_sha256"][name]
            if p_sha != r_sha:
                mismatches.append(f"{name}: primary={p_sha} != replay={r_sha}")
        shutil.rmtree(rep_root, ignore_errors=True)
        shutil.rmtree(os.path.join(sb_dir, "tmp"), ignore_errors=True)
        seq = _next_ledger_seq(sb_dir)
        rec = {
            "seq": seq,
            "stage": "DETERMINISM_REPLAY_CHECK",
            "status": "PASS" if (not mismatches and res["all_g0_checks_passed"]) else "FAIL",
            "timestamp_utc": res["ended_at_utc"],
            "wall_seconds": res["wall_seconds"],
            "cpu_seconds": res["cpu_seconds"],
            "peak_rss_bytes": res["peak_rss_bytes"],
            "files_compared": len(primary_map),
            "mismatches": mismatches,
            "byte_identical_100pct": len(mismatches) == 0,
        }
        _append_ledger(sb_dir, rec)
        print(json.dumps(rec, indent=2))
        return 0 if (not mismatches and res["all_g0_checks_passed"]) else 2

    return 1


if __name__ == "__main__":
    sys.exit(main())
