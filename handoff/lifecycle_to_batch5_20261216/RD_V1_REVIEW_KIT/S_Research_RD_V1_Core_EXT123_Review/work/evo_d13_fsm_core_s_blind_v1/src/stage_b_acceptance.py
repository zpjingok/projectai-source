#!/usr/bin/env python3
"""Stage B Dynamic Acceptance Runner: E01..E09 + CR-13/14 AST/Import Firewall.

Runs under STAGE_BC_BLIND RuntimeInputFirewall (reads ONLY private_local/pre20_snapshot/).
Fails closed returning CORE_ENGINEERING_HOLD if ANY gate fails, physically blocking Stage C.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pyarrow.parquet as pq

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    EXPECTED_BASE30_PRE20_DECISION_BARS,
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    MA_PERIODS_11,
    PRE20_CUTOFF_SHANGHAI_SEC,
    PRICE_SCALE,
    VERSION,
    WORK_ORDER_ID,
)
from src.canonical import floats_close, write_pretty_json
from src.core.contracts import CausalContext, CoreConfig, VisibleBar, scale_price_exact
from src.core.market_activity import compute_me_pullback_quiet_l2_v1
from src.core.pipeline import CorePipeline
from src.import_firewall import RuntimeImportFirewall, audit_card_source_tree
from src.input_firewall import RuntimeInputFirewall
from src.stage_b_fixtures import run_e01_e08_deterministic_suite


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append_attempt(stage: str, status: str, detail: Dict[str, Any]) -> None:
    lp = _CARD_ROOT / "private_local" / "ATTEMPT_LEDGER.jsonl"
    lp.parent.mkdir(parents=True, exist_ok=True)
    seq = sum(1 for _ in lp.open("rb")) if lp.is_file() else 0
    rec = {
        "seq": seq,
        "timestamp_utc": _utc_now(),
        "work_order": WORK_ORDER_ID,
        "stage": stage,
        "status": status,
        "detail": detail,
    }
    with lp.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")


def _compare_opt_float(a: Optional[float], b: Optional[float]) -> Tuple[float, int]:
    if a is None and b is None:
        return 0.0, 0
    if (a is None) != (b is None):
        return float("inf"), 1
    assert a is not None and b is not None
    fa, fb = float(a), float(b)
    d = abs(fa - fb)
    return (d, 0) if floats_close(fa, fb, FLOAT_ABS_TOL, FLOAT_REL_TOL) else (d, 1)


def run_stage_b() -> Dict[str, Any]:
    t0 = time.monotonic()

    # Check Stage A receipt exists & passed
    ev_dir = _CARD_ROOT / "evidence"
    st_a_receipt = json.loads((ev_dir / "pre20_snapshot_receipt.json").read_text(encoding="utf-8"))
    if st_a_receipt.get("verdict") != "PRE20_SNAPSHOT_VERIFIED_PASS":
        raise RuntimeError("PRE20_SOURCE_HOLD: STAGE_A_NOT_PASSED")

    # 1. CR-13/14 & DUP_09/10 static AST + runtime import firewall
    ast_audit = audit_card_source_tree(_CARD_ROOT)
    rt_imp_fw = RuntimeImportFirewall()
    rt_imp_probes = rt_imp_fw.run_sentinel_probes()
    if not ast_audit["all_passed"] or not rt_imp_probes["all_passed"]:
        raise RuntimeError(f"CORE_ENGINEERING_HOLD: IMPORT_FIREWALL_FAILED ast={ast_audit['total_violations']} rt={rt_imp_probes}")

    # 2. Run E01..E08 deterministic zero-private-data suite under RuntimeImportFirewall
    with rt_imp_fw:
        gates = run_e01_e08_deterministic_suite()

    # 3. Run E09 on private_local/pre20_snapshot/ strictly under STAGE_BC_BLIND RuntimeInputFirewall
    snap_dir = _CARD_ROOT / "private_local" / "pre20_snapshot"
    access_log_p = _CARD_ROOT / "private_local" / "ACCESS_LOG.jsonl"
    fw = RuntimeInputFirewall(
        mode="STAGE_BC_BLIND",
        card_root=_CARD_ROOT,
        repo_root=_REPO_ROOT,
        access_log_path=access_log_p,
    )

    with fw.active_scope(stage="stage_b_e09_reconciliation"), rt_imp_fw:
        bc_sentinels = fw.run_sentinel_probes()
        if not bc_sentinels["all_passed"]:
            raise RuntimeError(f"CORE_ENGINEERING_HOLD: STAGE_BC_FIREWALL_SENTINELS_FAILED:{bc_sentinels}")

        cost_d10 = json.loads((snap_dir / "static_cost_table_d10.json").read_text(encoding="utf-8"))
        tbl_obs = pq.read_table(snap_dir / "observed_bars.parquet")
        tbl_ref = pq.read_table(snap_dir / "pre20_e09_compat_ref.parquet")
        tbl_pbq = pq.read_table(snap_dir / "pre20_e09_pb_quiet_ref.parquet")

        obs_rows = tbl_obs.to_pylist()
        ref_rows = tbl_ref.to_pylist()
        pbq_rows = tbl_pbq.to_pylist()

        # Verify strict <2020 and zero real_y columns
        all_cols = set(tbl_obs.column_names) | set(tbl_ref.column_names) | set(tbl_pbq.column_names)
        real_y_cols = [c for c in all_cols if "real_y" in c.lower() or "future_" in c.lower() or "first_passage" in c.lower()]
        max_ts_obs = max(int(r["close_ts"]) for r in obs_rows)
        max_ts_ref = max(int(r["close_ts"]) for r in ref_rows)
        max_ts_pbq = max(int(r["close_ts"]) for r in pbq_rows)
        if real_y_cols or max(max_ts_obs, max_ts_ref, max_ts_pbq) >= PRE20_CUTOFF_SHANGHAI_SEC:
            raise RuntimeError("CORE_ENGINEERING_HOLD: PRE20_OR_REAL_Y_VIOLATION_IN_E09")

        ref_by_key = {(str(r["symbol"]), int(r["close_ts"])): r for r in ref_rows}
        pbq_by_seg: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for pr in pbq_rows:
            pbq_by_seg[int(pr["d10_segment_seq"])].append(pr)

        seg_groups: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for r in obs_rows:
            seg_groups[int(r["d10_segment_seq"])].append(r)

        cfg = CoreConfig()
        ctx = CausalContext(direction_s=1)
        pipe = CorePipeline()
        price_cache: Dict[float, int] = {}

        bars_reconciled = 0
        max_err_v = 0.0
        max_err_g = 0.0
        max_err_o = 0.0
        max_err_atr = 0.0
        max_err_me = 0.0
        max_err_pbq_ratio = 0.0
        disc_diffs_bar = 0
        disc_diffs_me = 0
        disc_diffs_pbq = 0
        pbq_reconciled = 0

        for seg_seq in sorted(seg_groups.keys()):
            srows = sorted(seg_groups[seg_seq], key=lambda x: int(x["bar_idx_in_segment"]))
            sym = str(srows[0]["symbol"])
            tick_f = float(cost_d10[sym]["tick"])
            tick_int = scale_price_exact(tick_f, PRICE_SCALE, price_cache)

            st = pipe.init_state()
            h_int_seg: List[int] = []
            l_int_seg: List[int] = []
            streak_seg: List[int] = []
            me_bg_seg: List[Optional[float]] = []
            dq_seg: List[str] = []
            ll_seg: List[str] = []
            cf_seg: List[str] = []

            for r in srows:
                o_i = scale_price_exact(float(r["open"]), PRICE_SCALE, price_cache)
                h_i = scale_price_exact(float(r["high"]), PRICE_SCALE, price_cache)
                l_i = scale_price_exact(float(r["low"]), PRICE_SCALE, price_cache)
                c_i = scale_price_exact(float(r["close"]), PRICE_SCALE, price_cache)
                h_int_seg.append(h_i)
                l_int_seg.append(l_i)
                ct = int(r["close_ts"])
                vb = VisibleBar(
                    symbol=sym,
                    contract_id=str(r["contract_id"]),
                    segment_id=str(r["segment_id"]),
                    bar_idx_in_segment=int(r["bar_idx_in_segment"]),
                    timeframe_minutes=30,
                    open_ts=int(r["open_ts"]),
                    close_ts=ct,
                    available_at=int(r["available_at"]),
                    decision_at=int(r["available_at"]),
                    release_seq="UNKNOWN",
                    open_int=o_i,
                    high_int=h_i,
                    low_int=l_i,
                    close_int=c_i,
                    price_scale=PRICE_SCALE,
                    tick_size=tick_f,
                    valid_ohlc=bool(r["valid_ohlc"]),
                    gap_break=bool(r["gap_break"]),
                    is_placeholder_or_halt=False,
                    active_mask=bool(r["active_mask"]),
                    decision_eligible=bool(r["decision_eligible"]),
                    bar_role=str(r["bar_role"]),
                    tick_int=tick_int,
                )
                st, la, lb, _ = pipe.update(st, vb, ctx, cfg)
                streak_seg.append(int(lb["CORE.PRICE_PATH_MINIMAL"]["streak_valid"]))
                me_bg_seg.append(la["CORE.MARKET_ACTIVITY"]["me_bg"])
                dq_seg.append(str(lb["CORE.MARKET_ACTIVITY"]["data_quality_status"]))
                ll_seg.append(str(lb["CORE.MARKET_ACTIVITY"]["me_limit_lock_status"]))
                cf_seg.append(str(lb["CORE.MARKET_ACTIVITY"]["conflict_code"]))

                if not vb.decision_eligible:
                    continue
                ref = ref_by_key[(sym, ct)]
                bars_reconciled += 1

                # Reconcile streak
                if int(lb["CORE.PRICE_PATH_MINIMAL"]["streak_valid"]) != int(ref["streak_valid"]):
                    disc_diffs_bar += 1

                # Reconcile 11 velocity_pool30
                v_map = la["CORE.MA_KINEMATICS"]["velocity_pool30"]
                for p in MA_PERIODS_11:
                    d, dd = _compare_opt_float(v_map[p], ref[f"ref_v_{p}"])
                    if d > max_err_v:
                        max_err_v = d
                    disc_diffs_bar += dd

                # Reconcile 10 pairs G_ab and O_ab
                g_map = la["CORE.MA_RELATION"]["gap_atr"]
                o_map = la["CORE.MA_RELATION"]["opening_velocity_atr"]
                for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                    dg, ddg = _compare_opt_float(g_map[(a, b)], ref[f"ref_g_{a}_{b}"])
                    do, ddo = _compare_opt_float(o_map[(a, b)], ref[f"ref_o_{a}_{b}"])
                    if dg > max_err_g:
                        max_err_g = dg
                    if do > max_err_o:
                        max_err_o = do
                    disc_diffs_bar += ddg + ddo

                # Reconcile ATR60_raw, ATR14_raw, ATR14_safe, ME continuous & discrete states
                for our_v, ref_v in (
                    (la["CORE.PRICE_PATH_MINIMAL"]["atr60_raw_computed"], ref["atr60_raw"]),
                    (la["CORE.MARKET_ACTIVITY"]["atr14_raw"], ref["atr14_raw"]),
                    (la["CORE.MARKET_ACTIVITY"]["atr14_safe"], ref["atr14_safe"]),
                ):
                    da, dda = _compare_opt_float(our_v, ref_v)
                    if da > max_err_atr:
                        max_err_atr = da
                    disc_diffs_me += dda

                for our_v, ref_v in (
                    (la["CORE.MARKET_ACTIVITY"]["me_local"], ref["me_local"]),
                    (la["CORE.MARKET_ACTIVITY"]["me_bg"], ref["me_bg"]),
                ):
                    dm, ddm = _compare_opt_float(our_v, ref_v)
                    if dm > max_err_me:
                        max_err_me = dm
                    disc_diffs_me += ddm

                ma_b = lb["CORE.MARKET_ACTIVITY"]
                for col_s in (
                    "data_quality_status",
                    "me_limit_lock_status",
                    "me_limit_lock_direction",
                    "me_bg_dormant",
                    "me_local_quiet_in_active_bg",
                    "conflict_code",
                    "atr14_safe_status",
                ):
                    if str(ma_b[col_s]) != str(ref[col_s]):
                        disc_diffs_me += 1
                if bool(ma_b["atr14_safe_floor_hit"]) != bool(ref["atr14_safe_floor_hit"]):
                    disc_diffs_me += 1

            # Reconcile every S pullback observation me_pullback_quiet_l2_v1 in this segment
            for pr in pbq_by_seg.get(seg_seq, []):
                t_idx = int(pr["bar_idx_in_segment"])
                res_q = compute_me_pullback_quiet_l2_v1(
                    h_int=h_int_seg,
                    l_int=l_int_seg,
                    streak_valid=streak_seg,
                    p=int(pr["push_end_bar_idx"]),
                    s0=int(pr["pullback_start_bar_idx"]),
                    t=t_idx,
                    tick_int=tick_int,
                    base30_me_bg=me_bg_seg[t_idx],
                    base30_data_quality_status=dq_seg[t_idx],
                    base30_limit_lock_status=ll_seg[t_idx],
                    base30_conflict_code=cf_seg[t_idx],
                )
                pbq_reconciled += 1
                if (
                    res_q["me_pullback_quiet_l2_v1"] != str(pr["me_pullback_quiet_l2_v1"])
                    or res_q["me_pullback_quiet_l2_reason"] != str(pr["me_pullback_quiet_l2_reason"])
                ):
                    disc_diffs_pbq += 1
                dq_r, ddq_r = _compare_opt_float(res_q["q_pb_ratio"], pr["q_pb_ratio"])
                if dq_r > max_err_pbq_ratio:
                    max_err_pbq_ratio = dq_r
                disc_diffs_pbq += ddq_r

        e09_pass = (
            bars_reconciled == EXPECTED_BASE30_PRE20_DECISION_BARS
            and pbq_reconciled == len(pbq_rows)
            and disc_diffs_bar == 0
            and disc_diffs_me == 0
            and disc_diffs_pbq == 0
            and max(max_err_v, max_err_g, max_err_o, max_err_atr, max_err_me, max_err_pbq_ratio) <= FLOAT_ABS_TOL
            and bc_sentinels["all_passed"]
            and len(fw.unexpected_denials) == 0
        )

        gates["E09"] = {
            "gate_id": "E09",
            "name": "BASE30/POOL30 Compatibility Reconciliation & PRE20 Physical Isolation",
            "passed": e09_pass,
            "detail": {
                "active_bars_reconciled": bars_reconciled,
                "expected_active_bars": EXPECTED_BASE30_PRE20_DECISION_BARS,
                "pb_quiet_observations_reconciled": pbq_reconciled,
                "max_abs_err_velocity_pool30": max_err_v,
                "max_abs_err_gap_atr": max_err_g,
                "max_abs_err_opening_velocity_atr": max_err_o,
                "max_abs_err_atr_raw_safe": max_err_atr,
                "max_abs_err_me_metrics": max_err_me,
                "max_abs_err_q_pb_ratio": max_err_pbq_ratio,
                "discrete_diffs_kinematics_relation": disc_diffs_bar,
                "discrete_diffs_me_and_atr_safe": disc_diffs_me,
                "discrete_diffs_me_pullback_quiet_l2_v1": disc_diffs_pbq,
                "max_close_ts_observed": max_ts_obs,
                "max_close_ts_compat_ref": max_ts_ref,
                "max_close_ts_pb_quiet_ref": max_ts_pbq,
                "strictly_lt_1577836800": max(max_ts_obs, max_ts_ref, max_ts_pbq) < PRE20_CUTOFF_SHANGHAI_SEC,
                "real_y_columns_detected": len(real_y_cols),
                "stage_bc_firewall_sentinels": bc_sentinels,
                "stage_bc_firewall_unexpected_denials": len(fw.unexpected_denials),
            },
        }

    all_9_passed = all(gates[f"E{i:02d}"]["passed"] for i in range(1, 10))
    verdict = "CORE_ENGINEERING_PASS" if (all_9_passed and ast_audit["all_passed"] and rt_imp_probes["all_passed"]) else "CORE_ENGINEERING_HOLD"
    wall_s = round(time.monotonic() - t0, 4)

    payload = {
        "schema_version": "D13_FSM_CORE_E01_E09_ACCEPTANCE_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": "STAGE_B_CORE_ENGINEERING",
        "verdict": verdict,
        "generated_at_utc": _utc_now(),
        "wall_seconds": wall_s,
        "float_tolerance_rule": "|x - y| <= 1e-12 + 1e-12 * |y|",
        "discrete_tolerance": 0,
        "gates_passed": sum(1 for i in range(1, 10) if gates[f"E{i:02d}"]["passed"]),
        "gates_total": 9,
        "all_gates_passed": all_9_passed,
        "import_firewall_ast_audit": ast_audit,
        "import_firewall_runtime_probes": rt_imp_probes,
        "gates": {f"E{i:02d}": gates[f"E{i:02d}"] for i in range(1, 10)},
    }
    write_pretty_json(ev_dir / "e01_e09_acceptance.json", payload)
    _append_attempt(
        "STAGE_B_E01_E09_ACCEPTANCE",
        "PASS" if verdict == "CORE_ENGINEERING_PASS" else "HOLD",
        {
            "verdict": verdict,
            "gates_passed": payload["gates_passed"],
            "e09_bars": gates["E09"]["detail"]["active_bars_reconciled"],
            "e09_pbq": gates["E09"]["detail"]["pb_quiet_observations_reconciled"],
            "wall_seconds": wall_s,
        },
    )

    print(
        json.dumps(
            {
                "stage": "STAGE_B",
                "verdict": verdict,
                "gates_passed": f"{payload['gates_passed']}/9",
                "ast_violations": ast_audit["total_violations"],
                "runtime_import_probes": f"{rt_imp_probes['probes_passed']}/{rt_imp_probes['probes_total']}",
                "e09_bars_reconciled": gates["E09"]["detail"]["active_bars_reconciled"],
                "e09_pbq_reconciled": gates["E09"]["detail"]["pb_quiet_observations_reconciled"],
                "e09_max_err_v": gates["E09"]["detail"]["max_abs_err_velocity_pool30"],
                "e09_max_err_g": gates["E09"]["detail"]["max_abs_err_gap_atr"],
                "e09_max_err_o": gates["E09"]["detail"]["max_abs_err_opening_velocity_atr"],
                "e09_max_err_me": gates["E09"]["detail"]["max_abs_err_me_metrics"],
                "e09_disc_diffs": (
                    gates["E09"]["detail"]["discrete_diffs_kinematics_relation"]
                    + gates["E09"]["detail"]["discrete_diffs_me_and_atr_safe"]
                    + gates["E09"]["detail"]["discrete_diffs_me_pullback_quiet_l2_v1"]
                ),
                "wall_seconds": wall_s,
            },
            indent=2,
        )
    )
    if verdict != "CORE_ENGINEERING_PASS":
        raise SystemExit(2)
    return payload


if __name__ == "__main__":
    run_stage_b()
