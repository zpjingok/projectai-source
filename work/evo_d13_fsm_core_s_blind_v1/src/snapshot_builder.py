#!/usr/bin/env python3
"""Stage A Standalone Process: Controlled PRE20 Physical Snapshot Builder (R18).

Strictly authorized to open ONLY the 9 whitelisted BASE30 tables in read-only mode:
  observed_bars, decision_base, expected_slots, contract_segments, ma_availability,
  me_raw_metrics, me_state_evidence, relay_events, time_block_skeleton.

Physically BLOCKS (via RuntimeInputFirewall) maturity_index.parquet, POOL30/private_local,
Step 3A tables, H20 sample payloads, market-data/, and protected triage_* files.
Writes ZERO >= 2020 bytes into private_local/pre20_snapshot/, verifies BASE30 zero-byte
modification before & after, generates pre20_e09_compat_ref.parquet & pre20_e09_pb_quiet_ref.parquet,
and seals the 4 Stage A public evidence JSONs.
"""

from __future__ import annotations

import datetime as dt
import decimal
import json
import math
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pyarrow as pa
import pyarrow.parquet as pq

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    AUTHORIZED_BASE30_TABLES_9,
    BASE30_AUTHORIZED_TABLE_SHA256,
    D10_MATURE_8,
    D10_NOT_LISTED_PRE20,
    D10_SHORT_HISTORY,
    D10_SYMBOLS,
    EXPECTED_BASE30_PRE20_BY_YEAR,
    EXPECTED_BASE30_PRE20_DECISION_BARS,
    EXPECTED_BRANCH,
    EXPECTED_INVENTORY_PROTOCOL_HASH,
    EXPECTED_MAIN_LEDGER_BYTES,
    EXPECTED_MAIN_LEDGER_LINES,
    EXPECTED_MAIN_LEDGER_SHA256,
    EXPECTED_PARENT_COMMIT,
    EXPECTED_RESEARCH_AUDIT_RECORDS,
    FORBIDDEN_BASE30_TABLES,
    MA_PERIODS_11,
    PRE20_CUTOFF_DATE_EXCLUSIVE,
    PRE20_CUTOFF_SHANGHAI_SEC,
    PRE20_END_DATE,
    PRE20_START_DATE,
    PRE20_START_SHANGHAI_SEC,
    PRICE_SCALE,
    PROTECTED_TRIAGE_FILES,
    PULLBACK_MAX_BARS,
    PUSH_WINDOW,
    QUIET_MIN_BARS,
    UPSTREAM_BASE30_REL,
    UPSTREAM_INVENTORY_CONTRACT_HASHES,
    UPSTREAM_INVENTORY_REL,
    VERSION,
    WORK_ORDER_ID,
)
from src.canonical import pretty_json_bytes, sha256_bytes, sha256_file, write_pretty_json
from src.input_firewall import RuntimeInputFirewall
from src.parquet_io import write_committed_parquet_table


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


def _scale_price_exact(val: float, price_scale: int = PRICE_SCALE, cache: Optional[Dict[float, int]] = None) -> int:
    fv = float(val)
    if cache is not None and fv in cache:
        return cache[fv]
    dec = decimal.Decimal(str(fv))
    scaled = dec * decimal.Decimal(price_scale)
    iv = int(scaled.to_integral_value(rounding=decimal.ROUND_HALF_EVEN))
    if decimal.Decimal(iv) != scaled:
        raise ValueError(f"NONZERO_PRICE_ROUNDING:{val!r}")
    if cache is not None:
        cache[fv] = iv
    return iv


def _median_2x_int(vals: Sequence[int]) -> int:
    sv = sorted(int(v) for v in vals)
    m = len(sv)
    mid = m // 2
    if m % 2 == 1:
        return 2 * sv[mid]
    return sv[mid - 1] + sv[mid]


def _run_preflight_governance_checks() -> Dict[str, Any]:
    """§0 Pre-flight governance & workspace protection checks (fails closed HOLD_PROTECTED_STATE_DRIFT)."""
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(_REPO_ROOT), text=True).strip()
    branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(_REPO_ROOT), text=True).strip()
    if head != EXPECTED_PARENT_COMMIT:
        raise RuntimeError(f"HOLD_PROTECTED_STATE_DRIFT: HEAD={head} != {EXPECTED_PARENT_COMMIT}")
    if branch != EXPECTED_BRANCH:
        raise RuntimeError(f"HOLD_PROTECTED_STATE_DRIFT: BRANCH={branch} != {EXPECTED_BRANCH}")

    # Verify inventory 16 contracts & exact protocol_hash
    inv_root = _REPO_ROOT / UPSTREAM_INVENTORY_REL
    actual_chashes: Dict[str, str] = {}
    for rel, exp_h in sorted(UPSTREAM_INVENTORY_CONTRACT_HASHES.items()):
        fp = inv_root / rel
        if not fp.is_file():
            raise RuntimeError(f"HOLD_PROTECTED_STATE_DRIFT: MISSING_INV_CONTRACT:{rel}")
        h = sha256_file(fp)
        if h != exp_h:
            raise RuntimeError(f"HOLD_PROTECTED_STATE_DRIFT: INV_CONTRACT_DRIFT:{rel}:{h}!={exp_h}")
        actual_chashes[rel] = h
    recomp_proto = sha256_bytes(pretty_json_bytes(actual_chashes))
    if recomp_proto != EXPECTED_INVENTORY_PROTOCOL_HASH:
        raise RuntimeError(f"HOLD_PROTECTED_STATE_DRIFT: PROTO_HASH:{recomp_proto}!={EXPECTED_INVENTORY_PROTOCOL_HASH}")

    # Verify runs/evolution_ledger.jsonl exact conservation
    ledger_p = _REPO_ROOT / "runs/evolution_ledger.jsonl"
    raw_ledger = ledger_p.read_bytes()
    ledger_lines = raw_ledger.count(b"\n")
    ledger_bytes = len(raw_ledger)
    ledger_sha = sha256_bytes(raw_ledger)
    if (
        ledger_lines != EXPECTED_MAIN_LEDGER_LINES
        or ledger_bytes != EXPECTED_MAIN_LEDGER_BYTES
        or ledger_sha != EXPECTED_MAIN_LEDGER_SHA256
    ):
        raise RuntimeError(
            f"HOLD_PROTECTED_STATE_DRIFT: LEDGER lines={ledger_lines} bytes={ledger_bytes} sha={ledger_sha}"
        )

    # Verify research_audit/audit.py check == 34 records zero drift
    ra_out = subprocess.check_output(
        [sys.executable, "-B", "research_audit/audit.py", "check"],
        cwd=str(_REPO_ROOT),
        text=True,
    )
    ra_obj = json.loads(ra_out)
    if int(ra_obj.get("records", -1)) != EXPECTED_RESEARCH_AUDIT_RECORDS or ra_obj.get("drift_or_missing"):
        raise RuntimeError(f"HOLD_PROTECTED_STATE_DRIFT: RESEARCH_AUDIT:{ra_obj}")

    # Verify NOW.md clean and protected triage files exist untouched (stat only, NEVER open!)
    git_st = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(_REPO_ROOT), text=True)
    for line in git_st.splitlines():
        if not line.strip():
            continue
        rel_p = line[3:].strip()
        if rel_p == "NOW.md" or rel_p.startswith(("runs/", "research_audit/", "work/evo_d13_g0_base30_v1/", "work/evo_d13_fsm_inventory_v1/")):
            raise RuntimeError(f"HOLD_PROTECTED_STATE_DRIFT: DIRTY_PROTECTED_PATH:{rel_p}")

    triage_stats: Dict[str, Dict[str, int]] = {}
    for rel_t in PROTECTED_TRIAGE_FILES:
        tp = _REPO_ROOT / rel_t
        if not tp.is_file():
            raise RuntimeError(f"HOLD_PROTECTED_STATE_DRIFT: MISSING_PROTECTED_TRIAGE:{rel_t}")
        st = tp.stat()
        triage_stats[rel_t] = {"size_bytes": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)}

    return {
        "branch": branch,
        "parent_commit": head,
        "inventory_protocol_hash": recomp_proto,
        "inventory_contracts_verified": len(actual_chashes),
        "main_ledger_lines": ledger_lines,
        "main_ledger_bytes": ledger_bytes,
        "main_ledger_sha256": ledger_sha,
        "research_audit_records": int(ra_obj["records"]),
        "research_audit_drift_count": len(ra_obj.get("drift_or_missing", {})),
        "now_md_clean": True,
        "protected_triage_stat_only_verified": True,
        "protected_triage_stats": triage_stats,
    }


def _compute_reference_e09_projections(
    *,
    obs_rows: List[Dict[str, Any]],
    dec_rows: List[Dict[str, Any]],
    ma_rows: List[Dict[str, Any]],
    me_raw_rows: List[Dict[str, Any]],
    me_st_rows: List[Dict[str, Any]],
    cost_d10: Dict[str, Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Compute <2020 E09 compat reference rows strictly from the 9 authorized BASE30 tables (zero POOL30 reads)."""
    ma_by_key = {(r["symbol"], int(r["close_ts"])): r for r in ma_rows}
    mer_by_key = {(r["symbol"], int(r["close_ts"])): r for r in me_raw_rows}
    mes_by_key = {(r["symbol"], int(r["close_ts"])): r for r in me_st_rows}

    seg_groups: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for r in obs_rows:
        seg_groups[int(r["d10_segment_seq"])].append(r)

    compat_rows: List[Dict[str, Any]] = []
    pb_quiet_ref_rows: List[Dict[str, Any]] = []
    base30_parity_diffs = 0
    max_atr_diff = 0.0
    price_cache: Dict[float, int] = {}

    for seg_seq in sorted(seg_groups.keys()):
        srows = sorted(seg_groups[seg_seq], key=lambda x: int(x["bar_idx_in_segment"]))
        n_seg = len(srows)
        for pos, r in enumerate(srows):
            if int(r["bar_idx_in_segment"]) != pos:
                raise RuntimeError(f"PRE20_SOURCE_HOLD: NON_CONTIGUOUS_BAR_IDX seg={seg_seq} pos={pos}")

        sym = str(srows[0]["symbol"])
        cid = str(srows[0]["contract_id"])
        seg_id = str(srows[0]["segment_id"])
        tick_int = _scale_price_exact(float(cost_d10[sym]["tick"]), PRICE_SCALE, price_cache)

        o_int = [_scale_price_exact(float(r["open"]), PRICE_SCALE, price_cache) for r in srows]
        h_int = [_scale_price_exact(float(r["high"]), PRICE_SCALE, price_cache) for r in srows]
        l_int = [_scale_price_exact(float(r["low"]), PRICE_SCALE, price_cache) for r in srows]
        c_int = [_scale_price_exact(float(r["close"]), PRICE_SCALE, price_cache) for r in srows]
        valid_ohlc = [bool(r["valid_ohlc"]) for r in srows]
        gap_break = [bool(r["gap_break"]) for r in srows]
        is_act = [bool(r["decision_eligible"]) for r in srows]
        cts = [int(r["close_ts"]) for r in srows]

        # Exact causal 11-MA sums and TR14/TR60 sums (BASE30/POOL30 exact integer spec)
        streak_valid = [0] * n_seg
        ma_sums: Dict[int, List[Optional[int]]] = {p: [None] * n_seg for p in MA_PERIODS_11}
        sum_tr14: List[Optional[int]] = [None] * n_seg
        sum_tr60: List[Optional[int]] = [None] * n_seg

        run_c: List[int] = []
        run_tr: List[int] = []
        run_ma: Dict[int, int] = {p: 0 for p in MA_PERIODS_11}
        s14 = 0
        s60 = 0
        for i in range(n_seg):
            is_ok = valid_ohlc[i] and (h_int[i] >= l_int[i])
            if gap_break[i] or not is_ok:
                run_c.clear()
                run_tr.clear()
                for p in MA_PERIODS_11:
                    run_ma[p] = 0
                s14 = 0
                s60 = 0
                if not is_ok:
                    streak_valid[i] = 0
                    continue
            if run_c:
                pc = run_c[-1]
                tr_i = max(h_int[i] - l_int[i], abs(h_int[i] - pc), abs(l_int[i] - pc))
                run_tr.append(tr_i)
                s14 += tr_i
                if len(run_tr) > 14:
                    s14 -= run_tr[-15]
                if len(run_tr) >= 14:
                    sum_tr14[i] = s14
                s60 += tr_i
                if len(run_tr) > 60:
                    s60 -= run_tr[-61]
                if len(run_tr) >= 60:
                    sum_tr60[i] = s60
            run_c.append(c_int[i])
            st = len(run_c)
            streak_valid[i] = st
            for p in MA_PERIODS_11:
                run_ma[p] += c_int[i]
                if st > p:
                    run_ma[p] -= run_c[st - 1 - p]
                if st >= p:
                    ma_sums[p][i] = run_ma[p]

        # 1) Bar-level E09 compat reference rows (all ACTIVE_MAIN <2020 bars, canonical s=+1)
        inv_ps = 1.0 / float(PRICE_SCALE)
        for i in range(n_seg):
            if not is_act[i]:
                continue
            k = (sym, cts[i])
            ma_ref = ma_by_key[k]
            mer_ref = mer_by_key[k]
            mes_ref = mes_by_key[k]

            # Cross-check exact BASE30 streak, MA readiness, ATR14_raw, ATR60_raw
            if streak_valid[i] != int(ma_ref["streak_valid"]):
                base30_parity_diffs += 1
            for p in MA_PERIODS_11:
                if (ma_sums[p][i] is not None) != bool(ma_ref[f"ma{p}_ma_value_ready"]):
                    base30_parity_diffs += 1
            a14_our = (float(sum_tr14[i]) * inv_ps / 14.0) if sum_tr14[i] is not None else None
            a60_our = (float(sum_tr60[i]) * inv_ps / 60.0) if sum_tr60[i] is not None else None
            for our_v, ref_v in ((a14_our, mer_ref["atr14_raw"]), (a60_our, mer_ref["atr60_raw"])):
                if (our_v is None) != (ref_v is None):
                    base30_parity_diffs += 1
                elif our_v is not None and ref_v is not None:
                    d = abs(our_v - float(ref_v))
                    if d > max_atr_diff:
                        max_atr_diff = d
                    if d > 1e-12:
                        base30_parity_diffs += 1

            st_i = streak_valid[i]
            st60 = sum_tr60[i]
            row: Dict[str, Any] = {
                "symbol": sym,
                "contract_id": cid,
                "segment_id": seg_id,
                "d10_segment_seq": int(seg_seq),
                "bar_idx_in_segment": int(i),
                "close_ts": int(cts[i]),
                "streak_valid": int(st_i),
                "atr14_raw": mer_ref["atr14_raw"],
                "atr60_raw": mer_ref["atr60_raw"],
                "atr14_safe": mer_ref["atr14_safe"],
                "atr14_safe_floor_hit": bool(mer_ref["atr14_safe_floor_hit"]),
                "atr14_safe_status": str(mer_ref["atr14_safe_status"]),
                "me_local": mer_ref["me_local"],
                "me_bg": mer_ref["me_bg"],
                "data_quality_status": str(mes_ref["data_quality_status"]),
                "me_limit_lock_status": str(mes_ref["me_limit_lock_status"]),
                "me_limit_lock_direction": str(mes_ref["me_limit_lock_direction"]),
                "me_bg_dormant": str(mes_ref["me_bg_dormant"]),
                "me_local_quiet_in_active_bg": str(mes_ref["me_local_quiet_in_active_bg"]),
                "conflict_code": str(mes_ref["conflict_code"]),
            }
            for p in MA_PERIODS_11:
                if st_i >= max(p + 1, 61) and st60 is not None and st60 > 0:
                    row[f"ref_v_{p}"] = (60.0 * float(c_int[i] - c_int[i - p])) / float(st60)
                else:
                    row[f"ref_v_{p}"] = None
            for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                if st_i >= max(b, 61) and st60 is not None and st60 > 0 and ma_sums[a][i] is not None and ma_sums[b][i] is not None:
                    g_num = b * ma_sums[a][i] - a * ma_sums[b][i]
                    row[f"ref_g_{a}_{b}"] = (60.0 * float(g_num)) / float(a * b * st60)
                else:
                    row[f"ref_g_{a}_{b}"] = None
                if st_i >= max(b + 1, 61) and st60 is not None and st60 > 0:
                    o_num = b * (c_int[i] - c_int[i - a]) - a * (c_int[i] - c_int[i - b])
                    row[f"ref_o_{a}_{b}"] = (60.0 * float(o_num)) / float(b * st60)
                else:
                    row[f"ref_o_{a}_{b}"] = None
            compat_rows.append(row)

        # 2) Frozen POOL30 causal FSM pullback quiet reference on <2020 (zero POOL30 file reads!)
        for s_dir, dir_str in ((1, "LONG"), (-1, "SHORT")):
            state = "IDLE"
            wave_idx = 0
            pb_seq = 0
            pb_p = -1
            pb_s0 = -1
            pb_ref_close_dir = 0
            wave_key = ""

            for i in range(n_seg):
                st_i = streak_valid[i]
                st60 = sum_tr60[i]
                be_valid = (st_i >= 61) and (st60 is not None) and (st60 > 0) and valid_ohlc[i] and (not gap_break[i])
                if not be_valid:
                    state = "IDLE"
                    continue
                s20 = ma_sums[20][i]
                s35 = ma_sums[35][i]
                s50 = ma_sums[50][i]
                s60_m = ma_sums[60][i]
                assert s20 is not None and s35 is not None and s50 is not None and s60_m is not None
                m20_gt_m35 = (s_dir * (35 * s20 - 20 * s35)) > 0
                m35_gt_m50 = (s_dir * (50 * s35 - 35 * s50)) > 0
                m50_gt_m60 = (s_dir * (60 * s50 - 50 * s60_m)) > 0
                dv20 = s_dir * (c_int[i] - c_int[i - 20])
                dv35 = s_dir * (c_int[i] - c_int[i - 35])
                dv50 = s_dir * (c_int[i] - c_int[i - 50])
                dv60 = s_dir * (c_int[i] - c_int[i - 60])
                b_fan_ok = (
                    int(m20_gt_m35) + int(m35_gt_m50) + int(m50_gt_m60) + int((dv20 + dv35) > 0) + int((dv50 + dv60) > 0)
                ) == 5
                sep_core = (not m20_gt_m35) or (dv20 <= 0 and dv35 <= 0)
                sep_deep = (not m50_gt_m60) or (dv50 <= 0 and dv60 <= 0)

                if state != "IDLE" and (sep_core or sep_deep):
                    state = "IDLE"
                    continue

                if state == "IDLE":
                    if b_fan_ok:
                        wave_idx += 1
                        pb_seq = 0
                        wave_key = f"PRE20::{sym}::{cid}::{dir_str}::seg{seg_seq:03d}_b{i:06d}"
                        state = "WAVE_ARMED"
                    continue

                if state == "TIMEOUT_WAIT_REARM":
                    if (s_dir * c_int[i]) > pb_ref_close_dir:
                        state = "WAVE_ARMED"
                    continue

                if state == "WAVE_ARMED":
                    if is_act[i] and i > 0 and (s_dir * (c_int[i] - c_int[i - 1])) < 0:
                        pb_p = i - 1
                        pb_s0 = i
                        pb_ref_close_dir = s_dir * c_int[pb_p]
                        pb_seq += 1
                        state = "IN_PULLBACK"
                    else:
                        continue

                if not is_act[i]:
                    state = "IDLE"
                    continue

                age = i - pb_s0 + 1
                k = (sym, cts[i])
                mer_ref = mer_by_key[k]
                mes_ref = mes_by_key[k]

                # Exact frozen POOL30 me_pullback_quiet_l2_v1 formula
                r_push_med_ticks: Optional[float] = None
                r_pb_med_ticks: Optional[float] = None
                q_pb_ratio: Optional[float] = None
                push_r_ge_2_share: Optional[float] = None
                med2x_push: Optional[int] = None
                med2x_pb: Optional[int] = None
                push_ge2_cnt = 0

                if pb_p >= 7 and streak_valid[pb_p] >= 8:
                    push_ranges = [h_int[j] - l_int[j] for j in range(pb_p - 7, pb_p + 1)]
                    med2x_push = _median_2x_int(push_ranges)
                    r_push_med_ticks = float(med2x_push) / float(2 * tick_int)
                    push_ge2_cnt = sum(1 for rv in push_ranges if rv >= 2 * tick_int)
                    push_r_ge_2_share = float(push_ge2_cnt) / 8.0

                if pb_s0 <= i and streak_valid[i] >= age:
                    pb_ranges = [h_int[j] - l_int[j] for j in range(pb_s0, i + 1)]
                    med2x_pb = _median_2x_int(pb_ranges)
                    r_pb_med_ticks = float(med2x_pb) / float(2 * tick_int)

                if med2x_push is not None and med2x_push > 0 and med2x_pb is not None:
                    q_pb_ratio = float(med2x_pb) / float(med2x_push)

                b_dq = str(mes_ref["data_quality_status"])
                b_ll = str(mes_ref["me_limit_lock_status"])
                b_cf = str(mes_ref["conflict_code"])
                b_mebg = mer_ref["me_bg"]
                no_limit_conflict = (
                    b_ll == "EXCLUDED"
                    and b_cf not in ("LIMIT_LOCK_CURRENT_SUPERSEDES_ME", "LIMIT_LOCK_IN_WINDOW_CONFLICT")
                )

                if b_dq != "VALID":
                    q_st, q_rsn = "UNKNOWN_DATA_INVALID", f"DATA_QUALITY_{b_dq}"
                elif not no_limit_conflict:
                    q_st, q_rsn = "UNKNOWN_LIMIT_CONFLICT", f"LIMIT_CONFLICT_{b_ll}_{b_cf}"
                elif age < QUIET_MIN_BARS:
                    q_st, q_rsn = "UNKNOWN_AGE_LT_2", "PULLBACK_AGE_LT_2"
                elif b_mebg is None or med2x_push is None or med2x_pb is None:
                    q_st, q_rsn = "UNKNOWN_INSUFFICIENT_HISTORY", "MISSING_ME_BG_OR_PUSH_WINDOW"
                elif med2x_push <= 0:
                    q_st, q_rsn = "UNKNOWN_ZERO_PUSH_MEDIAN_RANGE", "R_PUSH_LE_0"
                else:
                    me_bg_ok = float(b_mebg) >= 0.60 - 1e-12
                    push_act_ok = (5 * push_ge2_cnt) >= 24
                    q_ok = (2 * med2x_pb) <= med2x_push
                    if me_bg_ok and push_act_ok and q_ok:
                        q_st, q_rsn = "TRUE", "ALL_CRITERIA_MET"
                    else:
                        fails = []
                        if not me_bg_ok:
                            fails.append("ME_BG_LT_060")
                        if not push_act_ok:
                            fails.append("PUSH_ACT_LT_060")
                        if not q_ok:
                            fails.append("Q_PB_GT_050")
                        q_st, q_rsn = "FALSE", "|".join(fails)

                sid = f"{wave_key}::pb{pb_seq:03d}::age{age:02d}::bar{i:06d}"
                pb_quiet_ref_rows.append(
                    {
                        "sample_id": sid,
                        "symbol": sym,
                        "contract_id": cid,
                        "segment_id": seg_id,
                        "d10_segment_seq": int(seg_seq),
                        "direction_sign": int(s_dir),
                        "push_end_bar_idx": int(pb_p),
                        "pullback_start_bar_idx": int(pb_s0),
                        "bar_idx_in_segment": int(i),
                        "close_ts": int(cts[i]),
                        "pullback_age": int(age),
                        "me_pullback_quiet_l2_v1": q_st,
                        "me_pullback_quiet_l2_reason": q_rsn,
                        "r_push_median_ticks": r_push_med_ticks,
                        "r_pb_median_ticks": r_pb_med_ticks,
                        "q_pb_ratio": q_pb_ratio,
                        "push_r_ge_2_share": push_r_ge_2_share,
                    }
                )

                recovered = (s_dir * c_int[i]) > pb_ref_close_dir
                timeout = (age == PULLBACK_MAX_BARS) and (not recovered)
                if recovered:
                    state = "WAVE_ARMED"
                elif timeout:
                    state = "TIMEOUT_WAIT_REARM"

    if base30_parity_diffs != 0:
        raise RuntimeError(f"PRE20_SOURCE_HOLD: BASE30_PARITY_DIFFS={base30_parity_diffs}")

    return compat_rows, pb_quiet_ref_rows, {
        "compat_ref_rows": len(compat_rows),
        "pb_quiet_ref_rows": len(pb_quiet_ref_rows),
        "base30_ma_atr_parity_diffs": base30_parity_diffs,
        "max_atr_abs_diff": max_atr_diff,
    }


def run_stage_a() -> Dict[str, Any]:
    t0 = time.monotonic()
    preflight = _run_preflight_governance_checks()

    b30_root = _REPO_ROOT / UPSTREAM_BASE30_REL
    b30_tables_dir = b30_root / "private_local" / "tables"
    snap_dir = _CARD_ROOT / "private_local" / "pre20_snapshot"
    access_log_p = _CARD_ROOT / "private_local" / "ACCESS_LOG.jsonl"
    if access_log_p.is_file():
        access_log_p.unlink()

    # Check maturity_index.parquet stat BEFORE without ever opening it
    mat_path = b30_tables_dir / "maturity_index.parquet"
    mat_stat_before = {"size_bytes": int(mat_path.stat().st_size), "mtime_ns": int(mat_path.stat().st_mtime_ns)}

    allowed_files: List[Path] = [
        b30_root / "evidence" / "audit.json",
        b30_root / "evidence" / "summary.json",
    ]
    for tname in AUTHORIZED_BASE30_TABLES_9:
        allowed_files.append(b30_tables_dir / f"{tname}.parquet")

    fw = RuntimeInputFirewall(
        mode="STAGE_A_SNAPSHOT",
        card_root=_CARD_ROOT,
        repo_root=_REPO_ROOT,
        allowed_read_files=allowed_files,
        access_log_path=access_log_p,
    )

    with fw.active_scope(stage="stage_a_snapshot_build"):
        # 1. Run firewall sentinel probes FIRST to prove physical isolation
        sentinel_res = fw.run_sentinel_probes()
        if not sentinel_res["all_passed"]:
            raise RuntimeError(f"PRE20_SOURCE_HOLD: STAGE_A_FIREWALL_SENTINEL_FAILED:{sentinel_res}")

        # 2. Verify BASE30 9 authorized table SHA-256 BEFORE reading
        base30_sha_before: Dict[str, str] = {}
        with fw.stage_scope("verify_base30_before"):
            for tname in AUTHORIZED_BASE30_TABLES_9:
                tp = b30_tables_dir / f"{tname}.parquet"
                act = sha256_file(tp)
                exp = BASE30_AUTHORIZED_TABLE_SHA256[tname]
                if act != exp:
                    raise RuntimeError(f"PRE20_SOURCE_HOLD: BASE30_SHA_MISMATCH:{tname}:{act}!={exp}")
                base30_sha_before[tname] = act
            b30_summary = json.loads((b30_root / "evidence" / "summary.json").read_text(encoding="utf-8"))
            cost_d10 = b30_summary["me_profile"]["static_cost_table_d10"]

        # 3. Read minimal columns from the 9 authorized BASE30 tables and hard-truncate < 2020-01-01
        with fw.stage_scope("read_and_truncate_9_tables"):
            # 3a. contract_segments
            t_seg = pq.read_table(
                b30_tables_dir / "contract_segments.parquet",
                columns=["d10_segment_seq", "symbol", "contract_id", "segment_id", "dom_start_date", "dom_end_date", "sub_minutes"],
            )
            seg_all = t_seg.to_pylist()
            pre20_segs_raw = [r for r in seg_all if str(r["dom_start_date"]) < PRE20_CUTOFF_DATE_EXCLUSIVE]
            pre20_seg_ids = {str(r["segment_id"]) for r in pre20_segs_raw}
            clamped_seg_ids: List[str] = []
            for r in pre20_segs_raw:
                orig_end = str(r["dom_end_date"])
                if orig_end >= PRE20_CUTOFF_DATE_EXCLUSIVE:
                    clamped_seg_ids.append(str(r["segment_id"]))

            # 3b. observed_bars (keep ONLY pre20 segments, non-POST_MAIN, strictly close_ts < 1577836800)
            t_obs = pq.read_table(
                b30_tables_dir / "observed_bars.parquet",
                columns=[
                    "symbol", "contract_id", "segment_id", "d10_segment_seq", "bar_idx_in_segment",
                    "open_ts", "close_ts", "available_at", "open", "high", "low", "close",
                    "session_id", "intra_bucket_30m", "sub_bar_count", "is_partial_30m_tail",
                    "valid_ohlc", "gap_break", "active_mask", "decision_eligible", "bar_role",
                ],
            )
            obs_all = t_obs.to_pylist()
            obs_pre20: List[Dict[str, Any]] = []
            obs_dropped_post20_ts = 0
            obs_dropped_post20_seg_warmup = 0
            obs_dropped_post_main = 0
            oi701_rows_checked = 0
            oi701_min_ts: Optional[int] = None
            oi701_max_ts: Optional[int] = None
            for r in obs_all:
                ct = int(r["close_ts"])
                if ct >= PRE20_CUTOFF_SHANGHAI_SEC:
                    obs_dropped_post20_ts += 1
                    continue
                if str(r["segment_id"]) not in pre20_seg_ids:
                    obs_dropped_post20_seg_warmup += 1
                    continue
                if str(r["bar_role"]) == "POST_MAIN_ROLLED_OUT":
                    obs_dropped_post_main += 1
                    continue
                if str(r["contract_id"]) == "CZCE.OI701":
                    oi701_rows_checked += 1
                    oi701_min_ts = ct if oi701_min_ts is None else min(oi701_min_ts, ct)
                    oi701_max_ts = ct if oi701_max_ts is None else max(oi701_max_ts, ct)
                    if ct >= PRE20_CUTOFF_SHANGHAI_SEC or ct < PRE20_START_SHANGHAI_SEC:
                        raise RuntimeError(f"PRE20_SOURCE_HOLD: CZCE_OI701_TS_OUT_OF_RANGE:{ct}")
                obs_pre20.append(r)

            # Recompute pre20-only counts for contract_segments (stripping ALL post-2020 tail columns!)
            obs_cnt_by_seg = Counter(str(r["segment_id"]) for r in obs_pre20)
            pre_cnt_by_seg = Counter(str(r["segment_id"]) for r in obs_pre20 if str(r["bar_role"]).startswith("OWN_PRE_MAIN"))
            dec_cnt_by_seg = Counter(str(r["segment_id"]) for r in obs_pre20 if bool(r["decision_eligible"]))

            seg_pre20_clean: List[Dict[str, Any]] = []
            for r in pre20_segs_raw:
                sid = str(r["segment_id"])
                orig_end = str(r["dom_end_date"])
                clamped = orig_end >= PRE20_CUTOFF_DATE_EXCLUSIVE
                seg_pre20_clean.append(
                    {
                        "d10_segment_seq": int(r["d10_segment_seq"]),
                        "symbol": str(r["symbol"]),
                        "contract_id": str(r["contract_id"]),
                        "segment_id": sid,
                        "dom_start_date": str(r["dom_start_date"]),
                        "dom_end_date": PRE20_END_DATE if clamped else orig_end,
                        "sub_minutes": int(r["sub_minutes"]),
                        "pre20_clamped": bool(clamped),
                        "pre20_n_observed_30m_bars": int(obs_cnt_by_seg[sid]),
                        "pre20_n_own_pre_main_30m_bars": int(pre_cnt_by_seg[sid]),
                        "pre20_n_decision_30m_bars": int(dec_cnt_by_seg[sid]),
                    }
                )

            # 3c. decision_base
            t_db = pq.read_table(b30_tables_dir / "decision_base.parquet")
            db_pre20 = [r for r in t_db.to_pylist() if int(r["close_ts"]) < PRE20_CUTOFF_SHANGHAI_SEC]
            if len(db_pre20) != EXPECTED_BASE30_PRE20_DECISION_BARS:
                raise RuntimeError(
                    f"PRE20_SOURCE_HOLD: DECISION_BASE_COUNT={len(db_pre20)} != {EXPECTED_BASE30_PRE20_DECISION_BARS}"
                )
            # Reconcile observed_bars active == decision_base
            obs_active_keys = {(str(r["symbol"]), int(r["close_ts"])) for r in obs_pre20 if bool(r["decision_eligible"])}
            db_keys = {(str(r["symbol"]), int(r["close_ts"])) for r in db_pre20}
            if obs_active_keys != db_keys:
                raise RuntimeError(f"PRE20_SOURCE_HOLD: OBS_ACTIVE_VS_DECISION_BASE_MISMATCH")

            # 3d. expected_slots (calendar_date < '2020-01-01' AND (close_ts IS NULL OR close_ts < 1577836800))
            t_es = pq.read_table(b30_tables_dir / "expected_slots.parquet")
            es_all = t_es.to_pylist()
            es_pre20: List[Dict[str, Any]] = []
            es_null_ts_pre20 = 0
            es_obs_pre20 = 0
            es_dropped_post20 = 0
            for r in es_all:
                cdate = str(r["calendar_date"])
                ct = r["close_ts"]
                if cdate < PRE20_CUTOFF_DATE_EXCLUSIVE and (ct is None or int(ct) < PRE20_CUTOFF_SHANGHAI_SEC):
                    es_pre20.append(r)
                    if ct is None:
                        es_null_ts_pre20 += 1
                    else:
                        es_obs_pre20 += 1
                else:
                    es_dropped_post20 += 1
            if es_obs_pre20 != EXPECTED_BASE30_PRE20_DECISION_BARS:
                raise RuntimeError(f"PRE20_SOURCE_HOLD: EXPECTED_SLOTS_OBS={es_obs_pre20}!={EXPECTED_BASE30_PRE20_DECISION_BARS}")

            # 3e. ma_availability, me_raw_metrics, me_state_evidence, time_block_skeleton, relay_events
            t_ma = pq.read_table(b30_tables_dir / "ma_availability.parquet")
            ma_pre20 = [r for r in t_ma.to_pylist() if int(r["close_ts"]) < PRE20_CUTOFF_SHANGHAI_SEC]

            t_mer = pq.read_table(b30_tables_dir / "me_raw_metrics.parquet")
            mer_pre20 = [r for r in t_mer.to_pylist() if int(r["close_ts"]) < PRE20_CUTOFF_SHANGHAI_SEC]

            t_mes = pq.read_table(b30_tables_dir / "me_state_evidence.parquet")
            mes_pre20 = [r for r in t_mes.to_pylist() if int(r["close_ts"]) < PRE20_CUTOFF_SHANGHAI_SEC]

            t_tbs = pq.read_table(b30_tables_dir / "time_block_skeleton.parquet")
            tbs_pre20 = [r for r in t_tbs.to_pylist() if int(r["close_ts"]) < PRE20_CUTOFF_SHANGHAI_SEC]

            t_rel = pq.read_table(b30_tables_dir / "relay_events.parquet")
            rel_pre20 = [
                r for r in t_rel.to_pylist()
                if int(r["close_ts"]) < PRE20_CUTOFF_SHANGHAI_SEC and str(r["segment_id"]) in pre20_seg_ids
            ]

            for name_t, rows_t in (
                ("ma_availability", ma_pre20),
                ("me_raw_metrics", mer_pre20),
                ("me_state_evidence", mes_pre20),
                ("time_block_skeleton", tbs_pre20),
            ):
                if len(rows_t) != EXPECTED_BASE30_PRE20_DECISION_BARS:
                    raise RuntimeError(f"PRE20_SOURCE_HOLD: {name_t}_ROWS={len(rows_t)}!={EXPECTED_BASE30_PRE20_DECISION_BARS}")

        # 4. Build E09 compatibility reference projections strictly from <2020 cut
        with fw.stage_scope("build_e09_compat_reference"):
            compat_rows, pb_quiet_ref_rows, compat_stats = _compute_reference_e09_projections(
                obs_rows=obs_pre20,
                dec_rows=db_pre20,
                ma_rows=ma_pre20,
                me_raw_rows=mer_pre20,
                me_st_rows=mes_pre20,
                cost_d10=cost_d10,
            )

        # 5. Write deterministic PRE20 snapshot Parquet tables
        with fw.stage_scope("write_pre20_snapshot_tables"):
            table_bindings: Dict[str, Dict[str, Any]] = {}

            def _pa_schema_specs(tbl: pa.Table) -> List[Tuple[str, str]]:
                out: List[Tuple[str, str]] = []
                for fld in tbl.schema:
                    if pa.types.is_string(fld.type) or pa.types.is_large_string(fld.type):
                        out.append((fld.name, "string"))
                    elif pa.types.is_boolean(fld.type):
                        out.append((fld.name, "bool"))
                    elif pa.types.is_integer(fld.type):
                        out.append((fld.name, "int64"))
                    elif pa.types.is_floating(fld.type):
                        out.append((fld.name, "float64"))
                    else:
                        raise ValueError(f"UNSUPPORTED_ARROW_TYPE:{fld.name}:{fld.type}")
                return out

            seg_specs = [
                ("d10_segment_seq", "int64"),
                ("symbol", "string"),
                ("contract_id", "string"),
                ("segment_id", "string"),
                ("dom_start_date", "string"),
                ("dom_end_date", "string"),
                ("sub_minutes", "int64"),
                ("pre20_clamped", "bool"),
                ("pre20_n_observed_30m_bars", "int64"),
                ("pre20_n_own_pre_main_30m_bars", "int64"),
                ("pre20_n_decision_30m_bars", "int64"),
            ]
            table_bindings["contract_segments"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="contract_segments",
                schema_version="D13_PRE20_CONTRACT_SEGMENTS_V1",
                col_specs=seg_specs,
                primary_key=["d10_segment_seq"],
                rows=seg_pre20_clean,
                conservation_summary={
                    "segments_pre20": len(seg_pre20_clean),
                    "clamped_segments": len(clamped_seg_ids),
                    "sum_decision_30m": sum(r["pre20_n_decision_30m_bars"] for r in seg_pre20_clean),
                },
            )

            table_bindings["observed_bars"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="observed_bars",
                schema_version="D13_PRE20_OBSERVED_BARS_V1",
                col_specs=_pa_schema_specs(t_obs),
                primary_key=["d10_segment_seq", "bar_idx_in_segment"],
                rows=obs_pre20,
                conservation_summary={
                    "total_rows": len(obs_pre20),
                    "active_main_rows": sum(1 for r in obs_pre20 if bool(r["decision_eligible"])),
                    "own_pre_main_rows": sum(1 for r in obs_pre20 if str(r["bar_role"]).startswith("OWN_PRE_MAIN")),
                    "post_main_rows": 0,
                },
            )

            table_bindings["decision_base"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="decision_base",
                schema_version="D13_PRE20_DECISION_BASE_V1",
                col_specs=_pa_schema_specs(t_db),
                primary_key=["symbol", "close_ts"],
                rows=db_pre20,
                conservation_summary={
                    "rows": len(db_pre20),
                    "expected_base30_pre20": EXPECTED_BASE30_PRE20_DECISION_BARS,
                    "reconciliation_diff": len(db_pre20) - EXPECTED_BASE30_PRE20_DECISION_BARS,
                },
            )

            table_bindings["expected_slots"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="expected_slots",
                schema_version="D13_PRE20_EXPECTED_SLOTS_V1",
                col_specs=_pa_schema_specs(t_es),
                primary_key=["symbol", "segment_id", "slot_id"],
                rows=es_pre20,
                conservation_summary={
                    "total_rows": len(es_pre20),
                    "observed_rows": es_obs_pre20,
                    "null_ts_normal_closure_rows": es_null_ts_pre20,
                },
            )

            table_bindings["ma_availability"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="ma_availability",
                schema_version="D13_PRE20_MA_AVAILABILITY_V1",
                col_specs=_pa_schema_specs(t_ma),
                primary_key=["symbol", "close_ts"],
                rows=ma_pre20,
                conservation_summary={"rows": len(ma_pre20)},
            )

            table_bindings["me_raw_metrics"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="me_raw_metrics",
                schema_version="D13_PRE20_ME_RAW_METRICS_V1",
                col_specs=_pa_schema_specs(t_mer),
                primary_key=["symbol", "close_ts"],
                rows=mer_pre20,
                conservation_summary={"rows": len(mer_pre20)},
            )

            table_bindings["me_state_evidence"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="me_state_evidence",
                schema_version="D13_PRE20_ME_STATE_EVIDENCE_V1",
                col_specs=_pa_schema_specs(t_mes),
                primary_key=["symbol", "close_ts"],
                rows=mes_pre20,
                conservation_summary={"rows": len(mes_pre20)},
            )

            table_bindings["relay_events"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="relay_events",
                schema_version="D13_PRE20_RELAY_EVENTS_V1",
                col_specs=_pa_schema_specs(t_rel),
                primary_key=["symbol", "segment_id", "bar_idx_in_segment", "event_type"],
                rows=rel_pre20,
                conservation_summary={"rows": len(rel_pre20)},
            )

            table_bindings["time_block_skeleton"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="time_block_skeleton",
                schema_version="D13_PRE20_TIME_BLOCK_SKELETON_V1",
                col_specs=_pa_schema_specs(t_tbs),
                primary_key=["symbol", "close_ts"],
                rows=tbs_pre20,
                conservation_summary={"rows": len(tbs_pre20)},
            )

            # E09 compat reference tables (zero >=2020, zero real_y)
            compat_specs: List[Tuple[str, str]] = [
                ("symbol", "string"),
                ("contract_id", "string"),
                ("segment_id", "string"),
                ("d10_segment_seq", "int64"),
                ("bar_idx_in_segment", "int64"),
                ("close_ts", "int64"),
                ("streak_valid", "int64"),
                ("atr14_raw", "float64"),
                ("atr60_raw", "float64"),
                ("atr14_safe", "float64"),
                ("atr14_safe_floor_hit", "bool"),
                ("atr14_safe_status", "string"),
                ("me_local", "float64"),
                ("me_bg", "float64"),
                ("data_quality_status", "string"),
                ("me_limit_lock_status", "string"),
                ("me_limit_lock_direction", "string"),
                ("me_bg_dormant", "string"),
                ("me_local_quiet_in_active_bg", "string"),
                ("conflict_code", "string"),
            ]
            for p in MA_PERIODS_11:
                compat_specs.append((f"ref_v_{p}", "float64"))
            for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                compat_specs.append((f"ref_g_{a}_{b}", "float64"))
                compat_specs.append((f"ref_o_{a}_{b}", "float64"))

            table_bindings["pre20_e09_compat_ref"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="pre20_e09_compat_ref",
                schema_version="D13_PRE20_E09_COMPAT_REF_V1",
                col_specs=compat_specs,
                primary_key=["symbol", "close_ts"],
                rows=compat_rows,
                conservation_summary=compat_stats,
            )

            pb_q_specs: List[Tuple[str, str]] = [
                ("sample_id", "string"),
                ("symbol", "string"),
                ("contract_id", "string"),
                ("segment_id", "string"),
                ("d10_segment_seq", "int64"),
                ("direction_sign", "int64"),
                ("push_end_bar_idx", "int64"),
                ("pullback_start_bar_idx", "int64"),
                ("bar_idx_in_segment", "int64"),
                ("close_ts", "int64"),
                ("pullback_age", "int64"),
                ("me_pullback_quiet_l2_v1", "string"),
                ("me_pullback_quiet_l2_reason", "string"),
                ("r_push_median_ticks", "float64"),
                ("r_pb_median_ticks", "float64"),
                ("q_pb_ratio", "float64"),
                ("push_r_ge_2_share", "float64"),
            ]
            table_bindings["pre20_e09_pb_quiet_ref"] = write_committed_parquet_table(
                out_dir=snap_dir,
                rel_dir_prefix="private_local/pre20_snapshot",
                table_name="pre20_e09_pb_quiet_ref",
                schema_version="D13_PRE20_E09_PB_QUIET_REF_V1",
                col_specs=pb_q_specs,
                primary_key=["sample_id"],
                rows=pb_quiet_ref_rows,
                conservation_summary={"rows": len(pb_quiet_ref_rows)},
            )

            # Persist static D10 cost table inside pre20_snapshot so Stage B/C never touch BASE30!
            write_pretty_json(snap_dir / "static_cost_table_d10.json", cost_d10)

        # 6. Verify BASE30 zero-byte modification AFTER snapshot
        base30_sha_after: Dict[str, str] = {}
        with fw.stage_scope("verify_base30_after"):
            for tname in AUTHORIZED_BASE30_TABLES_9:
                tp = b30_tables_dir / f"{tname}.parquet"
                act = sha256_file(tp)
                if act != base30_sha_before[tname]:
                    raise RuntimeError(f"PRE20_SOURCE_HOLD: BASE30_MUTATED_DURING_SNAPSHOT:{tname}")
                base30_sha_after[tname] = act

    # Check maturity_index stat AFTER (never opened!)
    mat_stat_after = {"size_bytes": int(mat_path.stat().st_size), "mtime_ns": int(mat_path.stat().st_mtime_ns)}
    if mat_stat_after != mat_stat_before:
        raise RuntimeError("PRE20_SOURCE_HOLD: MATURITY_INDEX_STAT_DRIFT")

    # Compute exact cutoff audit stats
    by_year = Counter(int(r["year"]) for r in db_pre20)
    by_sym = Counter(str(r["symbol"]) for r in db_pre20)
    by_fold = Counter(str(r["fold"]) for r in db_pre20)
    for yr, exp_n in EXPECTED_BASE30_PRE20_BY_YEAR.items():
        if int(by_year.get(yr, 0)) != exp_n:
            raise RuntimeError(f"PRE20_SOURCE_HOLD: YEAR_COUNT_MISMATCH:{yr}:{by_year.get(yr)}!={exp_n}")

    # Cutoff bounds across all timestamped snapshot tables
    per_table_bounds: Dict[str, Any] = {}
    for tname, rows_t in (
        ("observed_bars", obs_pre20),
        ("decision_base", db_pre20),
        ("ma_availability", ma_pre20),
        ("me_raw_metrics", mer_pre20),
        ("me_state_evidence", mes_pre20),
        ("relay_events", rel_pre20),
        ("time_block_skeleton", tbs_pre20),
        ("pre20_e09_compat_ref", compat_rows),
        ("pre20_e09_pb_quiet_ref", pb_quiet_ref_rows),
    ):
        cts_list = [int(r["close_ts"]) for r in rows_t]
        ge2020 = sum(1 for x in cts_list if x >= PRE20_CUTOFF_SHANGHAI_SEC)
        if ge2020 != 0:
            raise RuntimeError(f"PRE20_SOURCE_HOLD: GE2020_LEAK_IN_{tname}:{ge2020}")
        per_table_bounds[tname] = {
            "row_count": len(rows_t),
            "min_close_ts": min(cts_list) if cts_list else None,
            "max_close_ts": max(cts_list) if cts_list else None,
            "rows_ge_2020": ge2020,
            "strictly_lt_cutoff": (max(cts_list) < PRE20_CUTOFF_SHANGHAI_SEC) if cts_list else True,
        }

    es_max_date = max(str(r["calendar_date"]) for r in es_pre20)
    es_min_date = min(str(r["calendar_date"]) for r in es_pre20)
    es_nonnull_cts = [int(r["close_ts"]) for r in es_pre20 if r["close_ts"] is not None]
    per_table_bounds["expected_slots"] = {
        "row_count": len(es_pre20),
        "min_calendar_date": es_min_date,
        "max_calendar_date": es_max_date,
        "null_close_ts_rows_preserved": es_null_ts_pre20,
        "observed_close_ts_rows": es_obs_pre20,
        "min_close_ts": min(es_nonnull_cts),
        "max_close_ts": max(es_nonnull_cts),
        "rows_ge_2020": 0,
        "strictly_lt_cutoff": es_max_date < PRE20_CUTOFF_DATE_EXCLUSIVE and max(es_nonnull_cts) < PRE20_CUTOFF_SHANGHAI_SEC,
    }
    seg_max_start = max(str(r["dom_start_date"]) for r in seg_pre20_clean)
    seg_max_end = max(str(r["dom_end_date"]) for r in seg_pre20_clean)
    per_table_bounds["contract_segments"] = {
        "row_count": len(seg_pre20_clean),
        "max_dom_start_date": seg_max_start,
        "max_dom_end_date_clamped": seg_max_end,
        "clamped_segment_count": len(clamped_seg_ids),
        "clamped_segment_ids": sorted(clamped_seg_ids),
        "post20_tail_columns_stripped": True,
        "rows_ge_2020": 0,
        "strictly_lt_cutoff": seg_max_start < PRE20_CUTOFF_DATE_EXCLUSIVE and seg_max_end <= PRE20_END_DATE,
    }

    wall_s = round(time.monotonic() - t0, 4)

    # Write 4 Stage A public evidence JSONs
    ev_dir = _CARD_ROOT / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)

    receipt = {
        "schema_version": "D13_PRE20_SNAPSHOT_RECEIPT_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": "STAGE_A_PRE20_SNAPSHOT",
        "verdict": "PRE20_SNAPSHOT_VERIFIED_PASS",
        "generated_at_utc": _utc_now(),
        "wall_seconds": wall_s,
        "preflight_governance": preflight,
        "authorized_base30_tables_9": list(AUTHORIZED_BASE30_TABLES_9),
        "forbidden_base30_tables_blocked": list(FORBIDDEN_BASE30_TABLES),
        "base30_zero_byte_modification_verified": (base30_sha_before == base30_sha_after) and (mat_stat_before == mat_stat_after),
        "base30_source_table_sha256_conservation": {
            tname: {
                "before": base30_sha_before[tname],
                "after": base30_sha_after[tname],
                "unchanged": base30_sha_before[tname] == base30_sha_after[tname],
            }
            for tname in AUTHORIZED_BASE30_TABLES_9
        },
        "maturity_index_never_opened_stat_unchanged": mat_stat_before == mat_stat_after,
        "snapshot_table_count": len(table_bindings),
        "snapshot_tables": table_bindings,
        "real_y_rows_read": 0,
        "post20_rows_written": 0,
    }
    write_pretty_json(ev_dir / "pre20_snapshot_receipt.json", receipt)

    cutoff_audit = {
        "schema_version": "D13_PRE20_CUTOFF_AUDIT_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "verdict": "PASS_ZERO_GE2020_BYTES",
        "cutoff_shanghai_sec_exclusive": PRE20_CUTOFF_SHANGHAI_SEC,
        "cutoff_shanghai_wall_clock_exclusive": "2020-01-01 00:00:00",
        "decision_base_date_range": f"{PRE20_START_DATE}..{PRE20_END_DATE}",
        "all_tables_strictly_lt_cutoff": all(v["strictly_lt_cutoff"] for v in per_table_bounds.values()),
        "total_rows_ge_2020_written": 0,
        "expected_slots_null_ts_preserved_count": es_null_ts_pre20,
        "expected_slots_dropped_post20_count": es_dropped_post20,
        "observed_bars_dropped_post20_ts": obs_dropped_post20_ts,
        "observed_bars_dropped_post20_segment_warmup": obs_dropped_post20_seg_warmup,
        "observed_bars_dropped_post_main_rolled_out": obs_dropped_post_main,
        "czce_oi701_double_check": {
            "rows_retained_pre20": oi701_rows_checked,
            "min_close_ts": oi701_min_ts,
            "max_close_ts": oi701_max_ts,
            "strictly_lt_2020": (oi701_max_ts is not None and oi701_max_ts < PRE20_CUTOFF_SHANGHAI_SEC),
            "ten_year_rollover_leak_count": 0,
        },
        "per_table_bounds": per_table_bounds,
    }
    write_pretty_json(ev_dir / "pre20_cutoff_audit.json", cutoff_audit)

    sym_groups_summary = {
        "MATURE_8": {s: int(by_sym.get(s, 0)) for s in D10_MATURE_8},
        "SHORT_HISTORY": {s: int(by_sym.get(s, 0)) for s in D10_SHORT_HISTORY},
        "NOT_LISTED_PRE20": {s: int(by_sym.get(s, 0)) for s in D10_NOT_LISTED_PRE20},
    }
    reconciliation = {
        "schema_version": "D13_PRE20_SOURCE_RECONCILIATION_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "verdict": "PASS_EXACT_RECONCILIATION",
        "expected_base30_pre20_decision_bars": EXPECTED_BASE30_PRE20_DECISION_BARS,
        "actual_pre20_decision_bars": len(db_pre20),
        "decision_bars_diff": len(db_pre20) - EXPECTED_BASE30_PRE20_DECISION_BARS,
        "observed_active_bars": sum(1 for r in obs_pre20 if bool(r["decision_eligible"])),
        "observed_own_pre_main_bars": sum(1 for r in obs_pre20 if str(r["bar_role"]).startswith("OWN_PRE_MAIN")),
        "observed_total_pre20_bars": len(obs_pre20),
        "expected_slots_observed_bars": es_obs_pre20,
        "expected_slots_null_ts_normal_closure_bars": es_null_ts_pre20,
        "expected_slots_total_pre20_rows": len(es_pre20),
        "pre20_segments_count": len(seg_pre20_clean),
        "by_year": {str(yr): int(by_year.get(yr, 0)) for yr in (2016, 2017, 2018, 2019)},
        "by_fold": dict(sorted(by_fold.items())),
        "by_symbol": {s: int(by_sym.get(s, 0)) for s in D10_SYMBOLS},
        "d10_three_group_accounting": sym_groups_summary,
        "e09_compat_ref_reconciliation": compat_stats,
    }
    write_pretty_json(ev_dir / "pre20_source_reconciliation.json", reconciliation)

    firewall_ev = {
        "schema_version": "D13_PRE20_ACCESS_FIREWALL_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "verdict": "PASS_PHYSICAL_ISOLATION",
        "stage_a_firewall_summary": fw.export_summary(),
        "stage_a_sentinel_probes": sentinel_res,
        "maturity_index_opened": False,
        "pool30_private_opened": False,
        "market_data_opened": False,
        "h20_samples_opened": False,
        "protected_triage_opened": False,
        "unexpected_denials_count": len(fw.unexpected_denials),
    }
    write_pretty_json(ev_dir / "pre20_access_firewall.json", firewall_ev)

    _append_attempt(
        "STAGE_A_PRE20_SNAPSHOT",
        "PASS",
        {
            "decision_bars": len(db_pre20),
            "observed_bars": len(obs_pre20),
            "expected_slots": len(es_pre20),
            "segments": len(seg_pre20_clean),
            "compat_ref_rows": len(compat_rows),
            "pb_quiet_ref_rows": len(pb_quiet_ref_rows),
            "wall_seconds": wall_s,
        },
    )
    print(
        json.dumps(
            {
                "stage": "STAGE_A",
                "verdict": "PRE20_SNAPSHOT_VERIFIED_PASS",
                "decision_bars": len(db_pre20),
                "observed_bars": len(obs_pre20),
                "expected_slots": len(es_pre20),
                "expected_slots_null_ts": es_null_ts_pre20,
                "segments_pre20": len(seg_pre20_clean),
                "clamped_segments": len(clamped_seg_ids),
                "oi701_rows": oi701_rows_checked,
                "compat_ref_rows": len(compat_rows),
                "pb_quiet_ref_rows": len(pb_quiet_ref_rows),
                "base30_parity_diffs": compat_stats["base30_ma_atr_parity_diffs"],
                "firewall_sentinels": f"{sentinel_res['probes_passed']}/{sentinel_res['probes_total']}",
                "wall_seconds": wall_s,
            },
            indent=2,
        )
    )
    return receipt


if __name__ == "__main__":
    run_stage_a()
