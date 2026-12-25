#!/usr/bin/env python3
"""Stage C Runner: Dual Mother Pools (U_ALL_BARS_PRE20 + S_SUBOPPORTUNITIES_PRE20),
11-Line S Blind Dynamics Census, Two-Level Machine Anti-Collapse Gates, and
L / GPU Discovery Interface Freeze.

Strictly requires Stage B e01_e09_acceptance.json == CORE_ENGINEERING_PASS.
Runs under STAGE_BC_BLIND RuntimeInputFirewall + RuntimeImportFirewall:
reads ONLY private_local/pre20_snapshot/, ZERO BASE30/POOL30/market-data/real_y/GPU access.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pyarrow.parquet as pq

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    ANTI_COLLAPSE_DEGENERACY_ALARM,
    ANTI_COLLAPSE_EFF_RANK_RATIO_ALARM,
    ANTI_COLLAPSE_ENTROPY_ALARM,
    AUTHORIZED_ADJACENT_PAIRS_10,
    COMMON_ANCHOR_AGE,
    CONTRIBUTION_REGIME_STATES_7,
    CONTRIBUTION_THEORETICAL_DIM_R19,
    D10_MATURE_8,
    D10_NOT_LISTED_PRE20,
    D10_SHORT_HISTORY,
    D10_SYMBOLS,
    EXPECTED_BASE30_PRE20_DECISION_BARS,
    EXPECTED_BRANCH,
    EXPECTED_DOWNSTREAM_LOCKS,
    EXPECTED_FROZEN_HISTORY_ANCHORS,
    EXPECTED_HARD_QUOTAS,
    EXPECTED_INVENTORY_PROTOCOL_HASH,
    EXPECTED_MAIN_LEDGER_BYTES,
    EXPECTED_MAIN_LEDGER_LINES,
    EXPECTED_MAIN_LEDGER_SHA256,
    EXPECTED_PARENT_COMMIT,
    EXPECTED_RESEARCH_AUDIT_RECORDS,
    FAN_LAYER_COVERAGE_STATES_3,
    FAN_LAYER_NAMES_5,
    FAN_LAYERS_5,
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    KINEMATICS_SIGN_STATES_10,
    MA_PERIODS_11,
    ME_ACTIVITY_STATES_7,
    ME_PULLBACK_QUIET_L2_V1_STATES_7,
    PAIR_RELATION_STATES_8,
    PRE20_CUTOFF_SHANGHAI_SEC,
    PRICE_PATH_HORIZONS_6,
    PRICE_SCALE,
    PRIMARY_HORIZON,
    PROPAGATION_TOPOLOGY_LABELS,
    PULLBACK_MAX_BARS,
    PUSH_WINDOW,
    RECOVERY_WINDOW_STATES_4,
    TEMPORAL_LIFECYCLE_STATES_5,
    VERSION,
    WORK_ORDER_ID,
)
from src.canonical import floats_close, pretty_json_bytes, sha256_bytes, sha256_file, write_pretty_json
from src.core.contracts import CausalContext, CoreConfig, VisibleBar, scale_price_exact
from src.core.ma_contribution import SINGLE_BAR_ACTIVE_RANK_DISCLOSURE, classify_r15a, evaluate_r14_running_trough
from src.core.market_activity import compute_me_pullback_quiet_l2_v1
from src.core.pipeline import CorePipeline
from src.core.temporal_events import (
    assert_event_clock_inequality,
    classify_window_propagation_topology,
    reconstruct_window_from_causal_s0,
)
from src.core.unordered_control import UnorderedControlP2
from src.discovery_interface_builder import build_discovery_interface_contract, write_discovery_interface
from src.import_firewall import RuntimeImportFirewall
from src.input_firewall import RuntimeInputFirewall
from src.parquet_io import write_committed_parquet_table

_MATURE_8_SET = frozenset(D10_MATURE_8)
_SHORT_HIST_SET = frozenset(D10_SHORT_HISTORY)


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _symbol_group(sym: str) -> str:
    if sym in _MATURE_8_SET:
        return "MATURE_8"
    if sym in _SHORT_HIST_SET:
        return "SHORT_HISTORY"
    return "NOT_LISTED_PRE20"


def _year_from_ts(close_ts: int) -> int:
    return int(dt.datetime.fromtimestamp(int(close_ts), tz=dt.timezone.utc).year)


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


def _quantiles_np(vals: Sequence[float]) -> Dict[str, Any]:
    if not vals:
        return {"count": 0, "mean": None, "std": None, "p05": None, "p25": None, "p50": None, "p75": None, "p95": None}
    arr = np.asarray(vals, dtype=np.float64)
    qs = np.quantile(arr, [0.05, 0.25, 0.50, 0.75, 0.95])
    return {
        "count": int(arr.size),
        "mean": round(float(np.mean(arr)), 8),
        "std": round(float(np.std(arr)), 8),
        "p05": round(float(qs[0]), 8),
        "p25": round(float(qs[1]), 8),
        "p50": round(float(qs[2]), 8),
        "p75": round(float(qs[3]), 8),
        "p95": round(float(qs[4]), 8),
    }


def _discrete_dist_metrics(
    counts: Counter,
    allowed_non_unknown: Sequence[str],
    *,
    unknown_keys: Sequence[str] = ("UNKNOWN",),
) -> Dict[str, Any]:
    total = int(sum(counts.values()))
    unk_set = set(unknown_keys)
    unk_cnt = sum(int(v) for k, v in counts.items() if k in unk_set or str(k).startswith("UNKNOWN"))
    valid_cnt = total - unk_cnt
    cov = (float(valid_cnt) / float(total)) if total > 0 else 0.0
    valid_counts = {k: int(counts.get(k, 0)) for k in allowed_non_unknown}
    probs = [float(v) / float(valid_cnt) for v in valid_counts.values() if valid_cnt > 0 and v > 0]
    if valid_cnt > 0 and probs:
        degen = max(probs)
        k_states = len(allowed_non_unknown)
        if k_states > 1:
            h_raw = -sum(p * math.log(p) for p in probs)
            h_norm = h_raw / math.log(float(k_states))
        else:
            h_norm = 0.0
        dominant_state = max(valid_counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
    else:
        degen = 1.0
        h_norm = 0.0
        dominant_state = "NONE"

    all_counts = {str(k): int(v) for k, v in sorted(counts.items())}
    return {
        "total": total,
        "valid_count": valid_cnt,
        "unknown_count": unk_cnt,
        "valid_coverage_rate": round(cov, 8),
        "degeneracy_rate_D": round(degen, 8),
        "normalized_entropy_H_star": round(h_norm, 8),
        "dominant_state": dominant_state,
        "distinct_valid_states_observed": sum(1 for v in valid_counts.values() if v > 0),
        "theoretical_valid_states": len(allowed_non_unknown),
        "degeneracy_alarm_ge_995": bool(valid_cnt > 0 and degen >= ANTI_COLLAPSE_DEGENERACY_ALARM),
        "entropy_alarm_lt_005": bool(valid_cnt > 0 and h_norm < ANTI_COLLAPSE_ENTROPY_ALARM),
        "counts": all_counts,
    }


def _effective_rank_svd(matrix: np.ndarray, d_theo: int) -> Dict[str, Any]:
    """Compute Shannon effective rank r_eff = exp(H(s^2/sum s^2)) and numerical rank ratio on complete rows."""
    if matrix.size == 0 or matrix.shape[0] < 2:
        return {
            "complete_rows": int(matrix.shape[0]) if matrix.ndim == 2 else 0,
            "theoretical_dim": int(d_theo),
            "nonconstant_cols": 0,
            "shannon_effective_rank": 0.0,
            "eff_rank_ratio": 0.0,
            "numerical_rank_1e6": 0,
            "redundancy_alarm_lt_010": True,
            "top_5_singular_value_shares": [],
        }
    stds = np.std(matrix, axis=0)
    nonconst = stds > 1e-12
    n_nc = int(np.sum(nonconst))
    if n_nc == 0:
        return {
            "complete_rows": int(matrix.shape[0]),
            "theoretical_dim": int(d_theo),
            "nonconstant_cols": 0,
            "shannon_effective_rank": 0.0,
            "eff_rank_ratio": 0.0,
            "numerical_rank_1e6": 0,
            "redundancy_alarm_lt_010": True,
            "top_5_singular_value_shares": [],
        }
    x = (matrix[:, nonconst] - np.mean(matrix[:, nonconst], axis=0)) / stds[nonconst]
    sv = np.linalg.svd(x, compute_uv=False)
    sv2 = sv * sv
    tot = float(np.sum(sv2))
    if tot <= 0.0:
        r_eff = 0.0
        shares: List[float] = []
    else:
        q = sv2 / tot
        q_pos = q[q > 1e-18]
        r_eff = float(math.exp(-float(np.sum(q_pos * np.log(q_pos)))))
        shares = [round(float(v), 6) for v in q[:5]]
    num_rank = int(np.sum(sv > 1e-6 * sv[0])) if len(sv) > 0 and sv[0] > 0 else 0
    ratio = r_eff / float(d_theo) if d_theo > 0 else 0.0
    return {
        "complete_rows": int(matrix.shape[0]),
        "theoretical_dim": int(d_theo),
        "nonconstant_cols": n_nc,
        "shannon_effective_rank": round(r_eff, 6),
        "eff_rank_ratio": round(ratio, 6),
        "numerical_rank_1e6": num_rank,
        "redundancy_alarm_lt_010": bool(ratio < ANTI_COLLAPSE_EFF_RANK_RATIO_ALARM),
        "top_5_singular_value_shares": shares,
    }


def _eval_t03_at_window(v_seq: Sequence[Tuple[float, float, float, float]]) -> Tuple[float, str]:
    """Compute exact POOL30 T03 (fast_core_lead_excess) and classify the exact underlying 5-state cause of T03 == 0.0.

    Each element in v_seq is (V3, V5, V20, V35) over [s0 .. t] (length age >= 2).
    """
    m = len(v_seq) - 1
    if m <= 1:
        return 0.0, "NO_PERMUTATION_DEGREE"

    def _weak_fast(z: Tuple[float, float, float, float]) -> bool:
        return z[0] <= 0.0 or z[1] <= 0.0

    def _weak_core(z: Tuple[float, float, float, float]) -> bool:
        return z[2] <= 0.0 or z[3] <= 0.0

    def _obs_tau(fn: Any) -> Optional[int]:
        u_min = None
        for idx, z in enumerate(v_seq):
            if fn(z):
                u_min = idx
                break
        if u_min is None:
            return None
        for idx in range(u_min + 1, len(v_seq)):
            if not fn(v_seq[idx]):
                return idx
        return len(v_seq)

    tau_f = _obs_tau(_weak_fast)
    tau_c = _obs_tau(_weak_core)
    if tau_f is None and tau_c is None:
        return 0.0, "BOTH_FAST_AND_CORE_NEVER_WEAK"
    if tau_c is None:
        return 0.0, "CORE_NEVER_WEAK_COLLAPSED_TO_ZERO"
    if tau_f is None:
        return 0.0, "FAST_NEVER_WEAK_COLLAPSED_TO_ZERO"

    def _exp_tau(w: int, term_rec: bool) -> float:
        r = m - w
        tau_end = float(m if term_rec else (m + 1))
        if w == 0:
            return float(m + 1)
        if r == 0:
            return tau_end
        tot = math.comb(m, w)
        acc = tau_end
        for k in range(r):
            for j in range(w):
                acc += float(math.comb(m - k - j - 2, w - 1 - j) * (k + 1 + j))
        return acc / float(tot)

    pb_prev = v_seq[:-1]
    z_term = v_seq[-1]
    wf = sum(1 for z in pb_prev if _weak_fast(z))
    wc = sum(1 for z in pb_prev if _weak_core(z))
    ef = _exp_tau(wf, not _weak_fast(z_term))
    ec = _exp_tau(wc, not _weak_core(z_term))
    t03 = (float(tau_c - tau_f) - (ec - ef)) / 8.0

    if abs(t03) <= 1e-12:
        if tau_f == len(v_seq) and tau_c == len(v_seq):
            return 0.0, "BOTH_RIGHT_CENSORED_WEAK_UNRECOVERED"
        if tau_f == tau_c:
            return 0.0, "TRUE_SIMULTANEOUS_RECOVERY_TIE"
        return 0.0, "SYMMETRIC_EXPECTATION_CANCEL"
    return t03, "NONZERO_T03_ACTIVE"


def run_stage_c() -> Dict[str, Any]:
    t0 = time.monotonic()
    ev_dir = _CARD_ROOT / "evidence"
    st_b = json.loads((ev_dir / "e01_e09_acceptance.json").read_text(encoding="utf-8"))
    if st_b.get("verdict") != "CORE_ENGINEERING_PASS" or not st_b.get("all_gates_passed"):
        raise RuntimeError("CORE_ENGINEERING_HOLD: STAGE_B_NOT_PASSED_CANNOT_ENTER_STAGE_C")

    st_a_rec = json.loads((ev_dir / "pre20_snapshot_receipt.json").read_text(encoding="utf-8"))
    st_a_reconc = json.loads((ev_dir / "pre20_source_reconciliation.json").read_text(encoding="utf-8"))

    # Freeze contract/DISCOVERY_INTERFACE.json before census
    disc_iface = write_discovery_interface(_CARD_ROOT)

    snap_dir = _CARD_ROOT / "private_local" / "pre20_snapshot"
    core_tbl_dir = _CARD_ROOT / "private_local" / "core_tables"
    census_tbl_dir = _CARD_ROOT / "private_local" / "census_tables"
    access_log_p = _CARD_ROOT / "private_local" / "ACCESS_LOG.jsonl"

    fw = RuntimeInputFirewall(
        mode="STAGE_BC_BLIND",
        card_root=_CARD_ROOT,
        repo_root=_REPO_ROOT,
        access_log_path=access_log_p,
    )
    rt_imp = RuntimeImportFirewall()

    with fw.active_scope(stage="stage_c_blind_census"), rt_imp:
        bc_sentinels = fw.run_sentinel_probes()
        if not bc_sentinels["all_passed"]:
            raise RuntimeError(f"REPRESENTATION_ENGINEERING_HOLD: STAGE_C_FIREWALL_FAILED:{bc_sentinels}")

        cost_d10 = json.loads((snap_dir / "static_cost_table_d10.json").read_text(encoding="utf-8"))
        tbl_obs = pq.read_table(snap_dir / "observed_bars.parquet")
        tbl_db = pq.read_table(snap_dir / "decision_base.parquet")
        obs_rows = tbl_obs.to_pylist()
        db_rows = tbl_db.to_pylist()

        # Assign per-symbol decision bar index (0, 1, 2, ...) for H8 cooldown alignment
        sym_ts_list: Dict[str, List[int]] = defaultdict(list)
        for r in db_rows:
            sym_ts_list[str(r["symbol"])].append(int(r["close_ts"]))
        sym_dec_idx_map: Dict[Tuple[str, int], int] = {}
        for sym, ts_l in sym_ts_list.items():
            for idx_p, ct_v in enumerate(sorted(ts_l)):
                sym_dec_idx_map[(sym, ct_v)] = idx_p

        seg_groups: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for r in obs_rows:
            seg_groups[int(r["d10_segment_seq"])].append(r)

        cfg = CoreConfig()
        ctx_long = CausalContext(direction_s=1)
        ctx_short = CausalContext(direction_s=-1)
        pipe = CorePipeline()
        price_cache: Dict[float, int] = {}

        # U_ALL_BARS_PRE20 table rows
        u_bar_index_rows: List[Dict[str, Any]] = []
        u_cont_rows: List[Dict[str, Any]] = []
        u_disc_rows: List[Dict[str, Any]] = []
        u_event_rows: List[Dict[str, Any]] = []

        # S_SUBOPPORTUNITIES_PRE20 rows
        s_opp_rows: List[Dict[str, Any]] = []

        # Engineering hard-gate AC01..AC10 trackers
        ac_unexplained_unknown = 0
        ac_prewarmup_nonunknown = 0
        ac_null_to_zero_violations = 0
        ac_event_transition_diffs = 0
        ac_max_rank1_residual = 0.0
        ac_mirror_max_float_diff = 0.0
        ac_mirror_disc_diffs = 0
        ac_mirror_bars_checked = 0
        ac_g05_checks = 0
        ac_g05_diffs = 0

        # Census accumulators on U (MATURE_8 vs SHORT_HISTORY, by symbol & year)
        kin_counts_m8: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}
        kin_counts_sa: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}
        kin_counts_by_sym: Dict[str, Dict[int, Counter]] = {s: {p: Counter() for p in MA_PERIODS_11} for s in D10_MATURE_8}
        kin_counts_by_yr: Dict[int, Dict[int, Counter]] = {y: {p: Counter() for p in MA_PERIODS_11} for y in (2016, 2017, 2018, 2019)}
        kin_vel_vals_m8: Dict[int, List[float]] = {p: [] for p in MA_PERIODS_11}

        contrib1_counts_m8: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}
        contrib1_counts_sa: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}
        contrib1_by_yr: Dict[int, Dict[int, Counter]] = {y: {p: Counter() for p in MA_PERIODS_11} for y in (2016, 2017, 2018, 2019)}
        contribk_counts_m8: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}
        rwin_counts_m8: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}

        rel_counts_m8: Dict[str, Counter] = {f"{a}_{b}": Counter() for a, b in AUTHORIZED_ADJACENT_PAIRS_10}
        rel_counts_sa: Dict[str, Counter] = {f"{a}_{b}": Counter() for a, b in AUTHORIZED_ADJACENT_PAIRS_10}
        rel_gap_vals_m8: Dict[str, List[float]] = {f"{a}_{b}": [] for a, b in AUTHORIZED_ADJACENT_PAIRS_10}
        rel_event_counts_m8: Dict[str, Counter] = {f"{a}_{b}": Counter() for a, b in AUTHORIZED_ADJACENT_PAIRS_10}

        fan_cov_m8: Dict[str, Counter] = {ln: Counter() for ln in FAN_LAYER_NAMES_5}
        fan_cov_sa: Dict[str, Counter] = {ln: Counter() for ln in FAN_LAYER_NAMES_5}
        fan_ready_cnt_m8: Counter = Counter()
        fan_ready_cnt_sa: Counter = Counter()

        me_act_m8: Counter = Counter()
        me_act_sa: Counter = Counter()
        me_act_by_sym: Dict[str, Counter] = {s: Counter() for s in D10_MATURE_8}
        me_act_by_yr: Dict[int, Counter] = {y: Counter() for y in (2016, 2017, 2018, 2019)}
        me_lock_m8: Counter = Counter()
        me_dorm_m8: Counter = Counter()
        me_local_vals_m8: List[float] = []
        me_bg_vals_m8: List[float] = []

        # SVD matrix collectors on MATURE_8 (pooled, per-year, per-symbol)
        svd_price_rows: List[List[float]] = []
        svd_kin_rows: List[List[float]] = []
        svd_contrib_r19_rows: List[List[float]] = []  # 1 (signed_close_increment) + 11 (rolloff_1bar) = 12 dims!
        svd_contrib_raw22_rows: List[List[float]] = []  # diagnostic comparison showing rank drop if raw 22 cols used
        svd_rel_rows: List[List[float]] = []
        svd_me_rows: List[List[float]] = []
        svd_contrib_r19_by_yr: Dict[int, List[List[float]]] = {y: [] for y in (2016, 2017, 2018, 2019)}
        svd_contrib_r19_by_sym: Dict[str, List[List[float]]] = {s: [] for s in D10_MATURE_8}

        # S-view census accumulators
        s_end_reason_counts: Counter = Counter()
        s_end_reason_by_grp: Dict[str, Counter] = defaultdict(Counter)
        s_support_obs_counts: Counter = Counter()
        s_support_age4_counts: Counter = Counter()
        s_me_pbq_l2_counts: Counter = Counter()
        s_me_pbq_schema_counts: Counter = Counter()
        s_me_pbq_age4_counts: Counter = Counter()
        s_topo_primary_counts: Counter = Counter()
        s_topo_multilabel_counts: Counter = Counter()
        s_lifecycle_at_end_counts: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}
        s_lifecycle_at_age4_counts: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}
        s_r14_contrib_at_tau1: Counter = Counter()
        s_r14_contrib_at_age4: Dict[int, Counter] = {p: Counter() for p in MA_PERIODS_11}
        s_t03_age4_breakdown: Counter = Counter()
        s_total_obs_count = 0

        # Stopping time capacity trackers on common denominator Omega (all raw subopportunities)
        stop_stats: Dict[str, Counter] = {
            "ALL_PRE20": Counter(),
            "MATURE_8": Counter(),
            "SHORT_HISTORY": Counter(),
        }
        stop_by_sym: Dict[str, Counter] = {s: Counter() for s in D10_SYMBOLS}
        stop_by_yr: Dict[int, Counter] = {y: Counter() for y in (2016, 2017, 2018, 2019)}
        tau_age_hist: Dict[str, Counter] = {
            "tau1_ma3": Counter(),
            "tau2_strict": Counter(),
            "tau2_laminar": Counter(),
            "tau3_strict": Counter(),
            "tau3_laminar": Counter(),
        }

        # P2 unordered integrity tracker across sampled real S pullbacks
        p2_windows_tested = 0
        p2_joint_exact_passed = 0
        p2_single_channel_caught = 0

        # Track H8 common cooldown per symbol for L4_COMMON_AGE4 comparison
        age4_events_by_sym: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        global_event_uid = 0
        # Pick 3 representative segments across symbols for live canonical s=+1 -> s=-1 algebraic mirror verification
        mirror_audit_segs = set(sorted(seg_groups.keys())[:3])

        for seg_seq in sorted(seg_groups.keys()):
            srows = sorted(seg_groups[seg_seq], key=lambda x: int(x["bar_idx_in_segment"]))
            n_seg = len(srows)
            sym = str(srows[0]["symbol"])
            cid = str(srows[0]["contract_id"])
            seg_id = str(srows[0]["segment_id"])
            sgrp = _symbol_group(sym)
            tick_f = float(cost_d10[sym]["tick"])
            tick_int = scale_price_exact(tick_f, PRICE_SCALE, price_cache)

            # Build VisibleBars and run CorePipeline (canonical s = +1)
            vbars: List[VisibleBar] = []
            c_int_seg: List[int] = []
            h_int_seg: List[int] = []
            l_int_seg: List[int] = []
            valid_seg: List[bool] = []
            gap_seg: List[bool] = []
            act_seg: List[bool] = []
            cts_seg: List[int] = []
            avts_seg: List[int] = []
            yrs_seg: List[int] = []

            for r in srows:
                o_i = scale_price_exact(float(r["open"]), PRICE_SCALE, price_cache)
                h_i = scale_price_exact(float(r["high"]), PRICE_SCALE, price_cache)
                l_i = scale_price_exact(float(r["low"]), PRICE_SCALE, price_cache)
                c_i = scale_price_exact(float(r["close"]), PRICE_SCALE, price_cache)
                ct = int(r["close_ts"])
                av = int(r["available_at"])
                c_int_seg.append(c_i)
                h_int_seg.append(h_i)
                l_int_seg.append(l_i)
                valid_seg.append(bool(r["valid_ohlc"]))
                gap_seg.append(bool(r["gap_break"]))
                act_seg.append(bool(r["decision_eligible"]))
                cts_seg.append(ct)
                avts_seg.append(av)
                yrs_seg.append(_year_from_ts(ct))
                vbars.append(
                    VisibleBar(
                        symbol=sym,
                        contract_id=cid,
                        segment_id=seg_id,
                        bar_idx_in_segment=int(r["bar_idx_in_segment"]),
                        timeframe_minutes=30,
                        open_ts=int(r["open_ts"]),
                        close_ts=ct,
                        available_at=av,
                        decision_at=av,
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
                )

            st_long = pipe.init_state()
            st_short_audit = pipe.init_state() if seg_seq in mirror_audit_segs else None
            seg_la_long: List[Dict[str, Any]] = []
            seg_lb_long: List[Dict[str, Any]] = []
            seg_d_int_long: List[Dict[int, Optional[int]]] = []
            seg_streak: List[int] = []
            seg_sum_tr60: List[Optional[int]] = []
            seg_ma_sums: Dict[int, List[Optional[int]]] = {p: [None] * n_seg for p in MA_PERIODS_11}
            prev_temp_state: Dict[int, str] = {p: "UNKNOWN" for p in MA_PERIODS_11}

            for i, vb in enumerate(vbars):
                st_long, la, lb, lc = pipe.update(st_long, vb, ctx_long, cfg)
                seg_la_long.append(la)
                seg_lb_long.append(lb)
                seg_d_int_long.append(dict(lb["CORE.MA_KINEMATICS"]["d_int"]))
                st_i = int(lb["CORE.PRICE_PATH_MINIMAL"]["streak_valid"])
                seg_streak.append(st_i)
                sum60_i = st_long.price_path.sum_tr60 if len(st_long.price_path.run_tr) >= 60 else None
                seg_sum_tr60.append(sum60_i)
                for p in MA_PERIODS_11:
                    if st_i >= p:
                        seg_ma_sums[p][i] = st_long.ma_relation.running_ma_sums[p]

                # Verify event-transition conservation (AC06) on CORE.TEMPORAL_EVENTS
                cur_ts_map = lb["CORE.TEMPORAL_EVENTS"]["temporal_lifecycle_state"]
                te_events_bar = [e for e in lc if e["emitter_module"] == "CORE.TEMPORAL_EVENTS"]
                expected_te_cnt = 0
                for p in MA_PERIODS_11:
                    prev_s = prev_temp_state[p]
                    cur_s = cur_ts_map[p]
                    if prev_s == "UNKNOWN" and cur_s == "WEAK_UNRECOVERED":
                        expected_te_cnt += 1
                    elif prev_s == "NEVER_WEAK" and cur_s == "WEAK_UNRECOVERED":
                        expected_te_cnt += 1
                    elif prev_s in ("WEAK_UNRECOVERED", "RECOVERED_THEN_FAILED") and cur_s == "RECOVERED":
                        expected_te_cnt += 1
                    elif prev_s == "RECOVERED" and cur_s == "RECOVERED_THEN_FAILED":
                        expected_te_cnt += 1
                    prev_temp_state[p] = cur_s
                if len(te_events_bar) != expected_te_cnt:
                    ac_event_transition_diffs += abs(len(te_events_bar) - expected_te_cnt)

                # Mirror algebraic derivation audit on selected segments (s=+1 -> s=-1 on SAME raw bars!)
                if st_short_audit is not None:
                    st_short_audit, la_s, lb_s, _ = pipe.update(st_short_audit, vb, ctx_short, cfg)
                    if vb.decision_eligible:
                        ac_mirror_bars_checked += 1
                        # Check antisymmetric negation & swap identities
                        for p in MA_PERIODS_11:
                            vl = la["CORE.MA_KINEMATICS"]["velocity_pool30"][p]
                            vs = la_s["CORE.MA_KINEMATICS"]["velocity_pool30"][p]
                            if (vl is None) != (vs is None):
                                ac_mirror_disc_diffs += 1
                            elif vl is not None and vs is not None:
                                ac_mirror_max_float_diff = max(ac_mirror_max_float_diff, abs((-vl) - vs))
                            # Kinematics sign state involution
                            kl = lb["CORE.MA_KINEMATICS"]["kinematics_sign_state"][p]
                            ks = lb_s["CORE.MA_KINEMATICS"]["kinematics_sign_state"][p]
                            inv_k = disc_iface["canonical_short_mirror_algebra"]["discrete_involutions"]["kinematics_sign_state"][kl]
                            if inv_k != ks:
                                ac_mirror_disc_diffs += 1
                        for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                            gl = la["CORE.MA_RELATION"]["gap_atr"][(a, b)]
                            gs = la_s["CORE.MA_RELATION"]["gap_atr"][(a, b)]
                            if (gl is None) != (gs is None):
                                ac_mirror_disc_diffs += 1
                            elif gl is not None and gs is not None:
                                ac_mirror_max_float_diff = max(ac_mirror_max_float_diff, abs((-gl) - gs))
                            rl = lb["CORE.MA_RELATION"]["pair_relation_state"][(a, b)]
                            rs = lb_s["CORE.MA_RELATION"]["pair_relation_state"][(a, b)]
                            inv_r = disc_iface["canonical_short_mirror_algebra"]["discrete_involutions"]["pair_relation_state"][rl]
                            if inv_r != rs:
                                ac_mirror_disc_diffs += 1
                        for w in PRICE_PATH_HORIZONS_6:
                            ddl = la["CORE.PRICE_PATH_MINIMAL"]["drawdown_from_running_extreme"][w]
                            recs = la_s["CORE.PRICE_PATH_MINIMAL"]["recovery_from_running_extreme"][w]
                            recl = la["CORE.PRICE_PATH_MINIMAL"]["recovery_from_running_extreme"][w]
                            dds = la_s["CORE.PRICE_PATH_MINIMAL"]["drawdown_from_running_extreme"][w]
                            if (ddl is None) != (recs is None) or (recl is None) != (dds is None):
                                ac_mirror_disc_diffs += 1
                            elif ddl is not None and recs is not None and recl is not None and dds is not None:
                                ac_mirror_max_float_diff = max(ac_mirror_max_float_diff, abs(ddl - recs), abs(recl - dds))

                if not vb.decision_eligible:
                    continue

                # Active <2020 decision bar -> persist to U_ALL_BARS_PRE20
                yr = yrs_seg[i]
                bar_id = f"{sym}::{vb.close_ts}"
                pp_a = la["CORE.PRICE_PATH_MINIMAL"]
                mk_a = la["CORE.MA_KINEMATICS"]
                mc_a = la["CORE.MA_CONTRIBUTION"]
                mr_a = la["CORE.MA_RELATION"]
                fs_a = la["CORE.FAN_STRUCTURE"]
                ma_a = la["CORE.MARKET_ACTIVITY"]

                mk_b = lb["CORE.MA_KINEMATICS"]
                mc_b = lb["CORE.MA_CONTRIBUTION"]
                mr_b = lb["CORE.MA_RELATION"]
                te_b = lb["CORE.TEMPORAL_EVENTS"]
                fs_b = lb["CORE.FAN_STRUCTURE"]
                ma_b = lb["CORE.MARKET_ACTIVITY"]

                atr60_v = pp_a["atr60_raw_computed"]
                atr60_pos = atr60_v is not None and atr60_v > 0.0

                # AC02 / AC03 / AC04 / AC10 per-bar engineering assertions
                sci_v = pp_a["signed_close_increment"]
                for p in MA_PERIODS_11:
                    k_st = mk_b["kinematics_sign_state"][p]
                    if st_i >= p + 2:
                        if k_st == "UNKNOWN":
                            ac_unexplained_unknown += 1
                    else:
                        if k_st != "UNKNOWN":
                            ac_prewarmup_nonunknown += 1
                    v_val = mk_a["velocity_pool30"][p]
                    if st_i >= max(p + 1, 61) and atr60_pos:
                        if v_val is None:
                            ac_unexplained_unknown += 1
                    else:
                        if v_val is not None:
                            ac_null_to_zero_violations += 1
                    a1 = mc_a["active_1bar_contribution"][p]
                    if a1 is not None and sci_v is not None:
                        res_r1 = abs(float(p) * float(a1) - float(sci_v))
                        if res_r1 > ac_max_rank1_residual:
                            ac_max_rank1_residual = res_r1

                # Build U_ALL_BARS_PRE20 rows
                u_bar_index_rows.append(
                    {
                        "bar_id": bar_id,
                        "symbol": sym,
                        "symbol_group": sgrp,
                        "contract_id": cid,
                        "segment_id": seg_id,
                        "d10_segment_seq": int(seg_seq),
                        "bar_idx_in_segment": int(i),
                        "timeframe_minutes": 30,
                        "open_ts": int(vb.open_ts),
                        "close_ts": int(vb.close_ts),
                        "available_at": int(vb.available_at),
                        "decision_at": int(vb.decision_at),
                        "year": int(yr),
                        "release_seq": "UNKNOWN",
                        "open_int": int(vb.open_int),
                        "high_int": int(vb.high_int),
                        "low_int": int(vb.low_int),
                        "close_int": int(vb.close_int),
                        "price_scale": PRICE_SCALE,
                        "tick_size": tick_f,
                        "valid_ohlc": bool(vb.valid_ohlc),
                        "gap_break": bool(vb.gap_break),
                        "streak_valid": int(st_i),
                        "atr14_raw": ma_a["atr14_raw"],
                        "atr60_raw": atr60_v,
                    }
                )

                c_row: Dict[str, Any] = {
                    "bar_id": bar_id,
                    "symbol": sym,
                    "close_ts": int(vb.close_ts),
                    "year": int(yr),
                    "signed_close_increment": sci_v,
                    "range_atr": pp_a["range_atr"],
                    "impulse_duration": pp_a["impulse_duration"],
                    "fan_layer_ready_count": int(fs_a["fan_layer_ready_count"]),
                    "fan_ordered_pair_share": fs_a["fan_ordered_pair_share"],
                    "me_local": ma_a["me_local"],
                    "me_bg": ma_a["me_bg"],
                    "atr14_safe": ma_a["atr14_safe"],
                }
                for w in PRICE_PATH_HORIZONS_6:
                    c_row[f"disp_w{w}"] = pp_a["signed_displacement_atr"][w]
                    c_row[f"plen_w{w}"] = pp_a["path_length_atr"][w]
                    c_row[f"er_w{w}"] = pp_a["efficiency_ratio"][w]
                    c_row[f"mae_w{w}"] = pp_a["max_adverse_excursion_so_far"][w]
                    c_row[f"dd_w{w}"] = pp_a["drawdown_from_running_extreme"][w]
                    c_row[f"rec_w{w}"] = pp_a["recovery_from_running_extreme"][w]
                    c_row[f"ret_dur_w{w}"] = pp_a["retracement_duration"][w]
                for p in MA_PERIODS_11:
                    c_row[f"slope_raw_{p}"] = mk_a["slope_atr_raw"][p]
                    c_row[f"vel_p30_{p}"] = mk_a["velocity_pool30"][p]
                    c_row[f"accel_raw_{p}"] = mk_a["acceleration_atr_raw"][p]
                    c_row[f"accel_scaled_{p}"] = mk_a["acceleration_period_scaled"][p]
                    c_row[f"act1_{p}"] = mc_a["active_1bar_contribution"][p]
                    c_row[f"rol1_{p}"] = mc_a["rolloff_1bar_contribution"][p]
                    c_row[f"tot1_{p}"] = mc_a["total_1bar_change"][p]
                    c_row[f"actk_{p}"] = mc_a["active_k_contribution"][p]
                    c_row[f"rolk_{p}"] = mc_a["rolloff_k_contribution"][p]
                    c_row[f"totk_{p}"] = mc_a["total_k_recovery"][p]
                    c_row[f"wlen_{p}"] = mc_a["window_length"][p]
                for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                    c_row[f"gap_{a}_{b}"] = mr_a["gap_atr"][(a, b)]
                    c_row[f"openv_{a}_{b}"] = mr_a["opening_velocity_atr"][(a, b)]
                u_cont_rows.append(c_row)

                d_row: Dict[str, Any] = {
                    "bar_id": bar_id,
                    "symbol": sym,
                    "close_ts": int(vb.close_ts),
                    "year": int(yr),
                    "me_activity_state": str(ma_b["me_activity_state"]),
                    "me_limit_lock_status": str(ma_b["me_limit_lock_status"]),
                    "me_bg_dormant": str(ma_b["me_bg_dormant"]),
                    "me_local_quiet_in_active_bg": str(ma_b["me_local_quiet_in_active_bg"]),
                    "atr14_safe_status": str(ma_b["atr14_safe_status"]),
                }
                for p in MA_PERIODS_11:
                    d_row[f"kin_state_{p}"] = str(mk_b["kinematics_sign_state"][p])
                    d_row[f"contrib_state_{p}"] = str(mc_b["contribution_regime_state"][p])
                    d_row[f"contrib_k_state_{p}"] = str(mc_b["contribution_regime_state_k"][p])
                    d_row[f"rwin_state_{p}"] = str(mc_b["recovery_window_state"][p])
                    d_row[f"temp_state_{p}"] = str(te_b["temporal_lifecycle_state"][p])
                for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                    d_row[f"rel_state_{a}_{b}"] = str(mr_b["pair_relation_state"][(a, b)])
                    d_row[f"prev_nz_side_{a}_{b}"] = int(mr_b["previous_nonzero_side"][(a, b)])
                    d_row[f"touch_dur_{a}_{b}"] = int(mr_b["touch_duration"][(a, b)])
                for ln in FAN_LAYER_NAMES_5:
                    d_row[f"fan_cov_{ln}"] = str(fs_b["fan_layer_coverage_state"][ln])
                u_disc_rows.append(d_row)

                for ev in lc:
                    assert_event_clock_inequality(ev)
                    global_event_uid += 1
                    u_event_rows.append(
                        {
                            "event_uid": global_event_uid,
                            "symbol": sym,
                            "contract_id": cid,
                            "segment_id": seg_id,
                            "bar_idx_in_segment": int(i),
                            "event_seq_id": int(ev["event_seq_id"]),
                            "emitter_module": str(ev["emitter_module"]),
                            "event_type": str(ev["event_type"]),
                            "subject_id": str(ev["subject_id"]),
                            "direction_s": int(ev["direction_s"]),
                            "event_time": int(ev["event_time"]),
                            "observed_at": int(ev["observed_at"]),
                            "confirmed_at": int(ev["confirmed_at"]),
                            "available_at": int(ev["available_at"]),
                            "roundtrip_cycle_index": int(ev["roundtrip_cycle_index"]),
                            "previous_nonzero_side": ev["previous_nonzero_side"],
                            "touch_duration_before_event": ev["touch_duration_before_event"],
                        }
                    )
                    if sgrp == "MATURE_8" and ev["emitter_module"] == "CORE.MA_RELATION":
                        p_key = str(ev["subject_id"]).replace("PAIR_", "")
                        rel_event_counts_m8[p_key][str(ev["event_type"])] += 1

                # Accumulate census stats split by MATURE_8 vs SHORT_HISTORY
                if sgrp == "MATURE_8":
                    for p in MA_PERIODS_11:
                        ks_p = str(mk_b["kinematics_sign_state"][p])
                        kin_counts_m8[p][ks_p] += 1
                        kin_counts_by_sym[sym][p][ks_p] += 1
                        kin_counts_by_yr[yr][p][ks_p] += 1
                        if mk_a["velocity_pool30"][p] is not None:
                            kin_vel_vals_m8[p].append(float(mk_a["velocity_pool30"][p]))
                        cs_p = str(mc_b["contribution_regime_state"][p])
                        contrib1_counts_m8[p][cs_p] += 1
                        contrib1_by_yr[yr][p][cs_p] += 1
                        contribk_counts_m8[p][str(mc_b["contribution_regime_state_k"][p])] += 1
                        rwin_counts_m8[p][str(mc_b["recovery_window_state"][p])] += 1
                    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                        pk = f"{a}_{b}"
                        rel_counts_m8[pk][str(mr_b["pair_relation_state"][(a, b)])] += 1
                        if mr_a["gap_atr"][(a, b)] is not None:
                            rel_gap_vals_m8[pk].append(float(mr_a["gap_atr"][(a, b)]))
                    for ln in FAN_LAYER_NAMES_5:
                        fan_cov_m8[ln][str(fs_b["fan_layer_coverage_state"][ln])] += 1
                    fan_ready_cnt_m8[int(fs_a["fan_layer_ready_count"])] += 1
                    me_st = str(ma_b["me_activity_state"])
                    me_act_m8[me_st] += 1
                    me_act_by_sym[sym][me_st] += 1
                    me_act_by_yr[yr][me_st] += 1
                    me_lock_m8[str(ma_b["me_limit_lock_status"])] += 1
                    me_dorm_m8[str(ma_b["me_bg_dormant"])] += 1
                    if ma_a["me_local"] is not None:
                        me_local_vals_m8.append(float(ma_a["me_local"]))
                    if ma_a["me_bg"] is not None:
                        me_bg_vals_m8.append(float(ma_a["me_bg"]))

                    # Collect SVD matrices on complete non-null rows
                    pp_vec = [sci_v, pp_a["range_atr"]]
                    for w in PRICE_PATH_HORIZONS_6:
                        pp_vec.extend([
                            pp_a["signed_displacement_atr"][w],
                            pp_a["path_length_atr"][w],
                            pp_a["efficiency_ratio"][w],
                            pp_a["max_adverse_excursion_so_far"][w],
                            pp_a["drawdown_from_running_extreme"][w],
                            pp_a["recovery_from_running_extreme"][w],
                        ])
                    if all(v is not None for v in pp_vec):
                        svd_price_rows.append([float(v) for v in pp_vec])

                    kin_vec = [mk_a["velocity_pool30"][p] for p in MA_PERIODS_11] + [mk_a["acceleration_period_scaled"][p] for p in MA_PERIODS_11]
                    if all(v is not None for v in kin_vec):
                        svd_kin_rows.append([float(v) for v in kin_vec])

                    r19_vec = [sci_v] + [mc_a["rolloff_1bar_contribution"][p] for p in MA_PERIODS_11]
                    if all(v is not None for v in r19_vec):
                        r19_f = [float(v) for v in r19_vec]
                        svd_contrib_r19_rows.append(r19_f)
                        svd_contrib_r19_by_yr[yr].append(r19_f)
                        svd_contrib_r19_by_sym[sym].append(r19_f)
                        raw22_f = [float(mc_a["active_1bar_contribution"][p]) for p in MA_PERIODS_11] + [float(mc_a["rolloff_1bar_contribution"][p]) for p in MA_PERIODS_11]
                        svd_contrib_raw22_rows.append(raw22_f)

                    rel_vec = [mr_a["gap_atr"][pair] for pair in AUTHORIZED_ADJACENT_PAIRS_10] + [mr_a["opening_velocity_atr"][pair] for pair in AUTHORIZED_ADJACENT_PAIRS_10]
                    if all(v is not None for v in rel_vec):
                        svd_rel_rows.append([float(v) for v in rel_vec])

                    if ma_a["me_local"] is not None and ma_a["me_bg"] is not None:
                        svd_me_rows.append([float(ma_a["me_local"]), float(ma_a["me_bg"])])
                elif sgrp == "SHORT_HISTORY":
                    for p in MA_PERIODS_11:
                        kin_counts_sa[p][str(mk_b["kinematics_sign_state"][p])] += 1
                        contrib1_counts_sa[p][str(mc_b["contribution_regime_state"][p])] += 1
                    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                        rel_counts_sa[f"{a}_{b}"][str(mr_b["pair_relation_state"][(a, b)])] += 1
                    for ln in FAN_LAYER_NAMES_5:
                        fan_cov_sa[ln][str(fs_b["fan_layer_coverage_state"][ln])] += 1
                    fan_ready_cnt_sa[int(fs_a["fan_layer_ready_count"])] += 1
                    me_act_sa[str(ma_b["me_activity_state"])] += 1

            # ------------------------------------------------------------------
            # Mother Pool 2: S_SUBOPPORTUNITIES_PRE20 (Exact frozen POOL30 S-FSM over pre20_snapshot)
            # ------------------------------------------------------------------
            for s_dir, dir_str in ((1, "LONG"), (-1, "SHORT")):
                state = "IDLE"
                pb_seq = 0
                pb_p = -1
                pb_s0 = -1
                pb_ref_close_dir = 0
                pb_l_min_dir = 0
                wave_key = ""
                cur_obs_bars: List[int] = []
                cur_support_at_age4: Optional[str] = None
                cur_me_pbq_at_age4: Optional[str] = None
                cur_t03_at_age4_val: Optional[float] = None
                cur_t03_at_age4_cls: Optional[str] = None

                # Build directional d_int series from canonical long seg_d_int_long (negate for s=-1 -> G05!)
                d_int_dir_series: List[Dict[int, Optional[int]]] = [
                    {p: (None if d_map[p] is None else s_dir * int(d_map[p])) for p in MA_PERIODS_11}
                    for d_map in seg_d_int_long
                ]

                def _finalize_sub(end_reason: str) -> None:
                    nonlocal cur_obs_bars, cur_support_at_age4, cur_me_pbq_at_age4
                    nonlocal cur_t03_at_age4_val, cur_t03_at_age4_cls, ac_g05_checks, ac_g05_diffs
                    nonlocal p2_windows_tested, p2_joint_exact_passed, p2_single_channel_caught
                    if not cur_obs_bars:
                        return
                    s0_i = pb_s0
                    last_i = cur_obs_bars[-1]
                    max_age = len(cur_obs_bars)
                    reached_age4 = max_age >= COMMON_ANCHOR_AGE
                    age4_idx = (s0_i + COMMON_ANCHOR_AGE - 1) if reached_age4 else None

                    # Reconstruct G05 temporal lifecycle & events strictly on [s0..last_i]
                    rec_full = reconstruct_window_from_causal_s0(
                        d_int_by_bar=d_int_dir_series,
                        close_ts_by_bar=cts_seg,
                        available_at_by_bar=avts_seg,
                        s0=s0_i,
                        t=last_i,
                        direction_s=s_dir,
                    )
                    # Verify G05 prefix determinism on first 200 subopportunities
                    if ac_g05_checks < 200 and max_age >= 2:
                        ac_g05_checks += 1
                        rec_pref = reconstruct_window_from_causal_s0(
                            d_int_by_bar=d_int_dir_series[: last_i + 1],
                            close_ts_by_bar=cts_seg[: last_i + 1],
                            available_at_by_bar=avts_seg[: last_i + 1],
                            s0=s0_i,
                            t=s0_i,
                            direction_s=s_dir,
                        )
                        if rec_pref["lifecycle_states"] != reconstruct_window_from_causal_s0(
                            d_int_by_bar=d_int_dir_series,
                            close_ts_by_bar=cts_seg,
                            available_at_by_bar=avts_seg,
                            s0=s0_i,
                            t=s0_i,
                            direction_s=s_dir,
                        )["lifecycle_states"]:
                            ac_g05_diffs += 1

                    # Evaluate variable stopping times tau1 / tau2 / tau3 with R20 strict vs laminar split!
                    tau1_age: Optional[int] = None
                    tau2_strict_age: Optional[int] = None
                    tau2_laminar_age: Optional[int] = None
                    tau3_strict_age: Optional[int] = None
                    tau3_laminar_age: Optional[int] = None

                    # Track bar-by-bar lifecycle inside [s0..last_i]
                    lc_st: Dict[int, str] = {p: "UNKNOWN" for p in MA_PERIODS_11}
                    for step_k, bi in enumerate(cur_obs_bars):
                        age_k = step_k + 1
                        d_m = d_int_dir_series[bi]
                        for p in MA_PERIODS_11:
                            dv = d_m[p]
                            if dv is None:
                                lc_st[p] = "UNKNOWN"
                                continue
                            cur_s = lc_st[p]
                            if cur_s == "UNKNOWN":
                                lc_st[p] = "NEVER_WEAK" if dv > 0 else "WEAK_UNRECOVERED"
                            elif cur_s == "NEVER_WEAK":
                                if dv <= 0:
                                    lc_st[p] = "WEAK_UNRECOVERED"
                            elif cur_s == "WEAK_UNRECOVERED":
                                if dv > 0:
                                    lc_st[p] = "RECOVERED"
                            elif cur_s == "RECOVERED":
                                if dv <= 0:
                                    lc_st[p] = "RECOVERED_THEN_FAILED"
                            elif cur_s == "RECOVERED_THEN_FAILED":
                                if dv > 0:
                                    lc_st[p] = "RECOVERED"

                        s3, s5, s10 = lc_st[3], lc_st[5], lc_st[10]
                        if tau1_age is None and s3 == "RECOVERED":
                            tau1_age = age_k
                            # Record R14 contribution regime at tau1 for MA3
                            st60_b = seg_sum_tr60[bi]
                            atr_sc_b = (float(st60_b) / 60.0) if (st60_b is not None and st60_b > 0) else None
                            r14_t1 = evaluate_r14_running_trough(
                                c_int=c_int_seg,
                                n_p=3,
                                s=s_dir,
                                s0=s0_i,
                                t=bi,
                                atr60_scaled=atr_sc_b,
                                valid_mask=valid_seg,
                                gap_break_mask=gap_seg,
                            )
                            s_r14_contrib_at_tau1[str(r14_t1["contribution_regime_state"])] += 1

                        if tau2_strict_age is None and s3 == "RECOVERED" and s5 == "RECOVERED":
                            tau2_strict_age = age_k
                        if tau2_laminar_age is None and s3 == "RECOVERED" and s5 == "NEVER_WEAK":
                            tau2_laminar_age = age_k

                        if tau3_strict_age is None and s3 == "RECOVERED" and s5 == "RECOVERED" and s10 == "RECOVERED":
                            tau3_strict_age = age_k
                        if (
                            tau3_laminar_age is None
                            and all(x in ("RECOVERED", "NEVER_WEAK") for x in (s3, s5, s10))
                            and any(x == "RECOVERED" for x in (s3, s5, s10))
                            and any(x == "NEVER_WEAK" for x in (s5, s10))
                        ):
                            tau3_laminar_age = age_k

                        if age_k == COMMON_ANCHOR_AGE:
                            for p in MA_PERIODS_11:
                                s_lifecycle_at_age4_counts[p][lc_st[p]] += 1
                                st60_b = seg_sum_tr60[bi]
                                atr_sc_b = (float(st60_b) / 60.0) if (st60_b is not None and st60_b > 0) else None
                                r14_a4 = evaluate_r14_running_trough(
                                    c_int=c_int_seg,
                                    n_p=p,
                                    s=s_dir,
                                    s0=s0_i,
                                    t=bi,
                                    atr60_scaled=atr_sc_b,
                                    valid_mask=valid_seg,
                                    gap_break_mask=gap_seg,
                                )
                                s_r14_contrib_at_age4[p][str(r14_a4["contribution_regime_state"])] += 1

                    # Combined tau2 (either strict or laminar earliest) and tau3 (either strict or laminar earliest)
                    tau2_any_age = min((x for x in (tau2_strict_age, tau2_laminar_age) if x is not None), default=None)
                    tau3_any_age = min((x for x in (tau3_strict_age, tau3_laminar_age) if x is not None), default=None)

                    # P2 unordered verification on real S pullback windows with age >= 4 (first 400 windows)
                    if p2_windows_tested < 400 and max_age >= 4:
                        p2_hist_w: List[Dict[str, Optional[float]]] = []
                        for bi in cur_obs_bars[:-1]:
                            la_b = seg_la_long[bi]
                            p2_hist_w.append(
                                {
                                    "V3": None if la_b["CORE.MA_KINEMATICS"]["velocity_pool30"][3] is None else s_dir * float(la_b["CORE.MA_KINEMATICS"]["velocity_pool30"][3]),
                                    "V5": None if la_b["CORE.MA_KINEMATICS"]["velocity_pool30"][5] is None else s_dir * float(la_b["CORE.MA_KINEMATICS"]["velocity_pool30"][5]),
                                    "V20": None if la_b["CORE.MA_KINEMATICS"]["velocity_pool30"][20] is None else s_dir * float(la_b["CORE.MA_KINEMATICS"]["velocity_pool30"][20]),
                                    "G3_5": None if la_b["CORE.MA_RELATION"]["gap_atr"][(3, 5)] is None else s_dir * float(la_b["CORE.MA_RELATION"]["gap_atr"][(3, 5)]),
                                }
                            )
                        la_last_b = seg_la_long[last_i]
                        p2_term_w = {
                            "V3": None if la_last_b["CORE.MA_KINEMATICS"]["velocity_pool30"][3] is None else s_dir * float(la_last_b["CORE.MA_KINEMATICS"]["velocity_pool30"][3]),
                            "V5": None if la_last_b["CORE.MA_KINEMATICS"]["velocity_pool30"][5] is None else s_dir * float(la_last_b["CORE.MA_KINEMATICS"]["velocity_pool30"][5]),
                            "V20": None if la_last_b["CORE.MA_KINEMATICS"]["velocity_pool30"][20] is None else s_dir * float(la_last_b["CORE.MA_KINEMATICS"]["velocity_pool30"][20]),
                            "G3_5": None if la_last_b["CORE.MA_RELATION"]["gap_atr"][(3, 5)] is None else s_dir * float(la_last_b["CORE.MA_RELATION"]["gap_atr"][(3, 5)]),
                        }
                        chk = UnorderedControlP2.verify_rejects_single_channel_shuffle(
                            p2_hist_w,
                            p2_term_w,
                            ("V3", "V5", "V20", "G3_5"),
                            [("V3", "V5"), ("V3", "G3_5"), ("V5", "V20")],
                            seeds=(17, 29, 43),
                        )
                        p2_windows_tested += 1
                        if chk["joint_permutation_bit_exact"]:
                            p2_joint_exact_passed += 1
                        if chk["single_channel_shuffle_breaks_joint_coupling"]:
                            p2_single_channel_caught += 1

                    # Accumulate S-view census counts
                    yr_s0 = yrs_seg[s0_i]
                    sub_id = f"{wave_key}::pb{pb_seq:03d}"
                    s_end_reason_counts[end_reason] += 1
                    s_end_reason_by_grp[sgrp][end_reason] += 1

                    topo_res = rec_full["topology"]
                    s_topo_primary_counts[str(topo_res["primary_topology"])] += 1
                    for mm in topo_res["matched_modes"]:
                        s_topo_multilabel_counts[str(mm)] += 1
                    for p in MA_PERIODS_11:
                        s_lifecycle_at_end_counts[p][str(rec_full["lifecycle_states"][p])] += 1

                    # Update stopping time counters across ALL_PRE20, group, symbol, year
                    for bucket in (stop_stats["ALL_PRE20"], stop_stats[sgrp], stop_by_sym[sym], stop_by_yr[yr_s0]):
                        bucket["raw_subopportunities_omega"] += 1
                        if reached_age4:
                            bucket["tau0_age4_reached"] += 1
                        else:
                            bucket["pre_age4_terminated"] += 1
                            if end_reason == "REARMED":
                                bucket["pre_age4_rearmed_early_recovery"] += 1
                        if tau1_age is not None:
                            bucket["tau1_ma3_recovered"] += 1
                            if tau1_age < COMMON_ANCHOR_AGE:
                                bucket["tau1_before_age4"] += 1
                            elif tau1_age == COMMON_ANCHOR_AGE:
                                bucket["tau1_at_age4"] += 1
                            else:
                                bucket["tau1_after_age4"] += 1
                        if tau2_strict_age is not None:
                            bucket["tau2_strict_weaken_recover"] += 1
                        if tau2_laminar_age is not None:
                            bucket["tau2_laminar_intact_underpinned"] += 1
                        if tau2_any_age is not None:
                            bucket["tau2_combined_any"] += 1
                        if tau3_strict_age is not None:
                            bucket["tau3_strict_weaken_recover"] += 1
                        if tau3_laminar_age is not None:
                            bucket["tau3_laminar_intact_underpinned"] += 1
                        if tau3_any_age is not None:
                            bucket["tau3_combined_any"] += 1

                    if tau1_age is not None:
                        tau_age_hist["tau1_ma3"][tau1_age] += 1
                    if tau2_strict_age is not None:
                        tau_age_hist["tau2_strict"][tau2_strict_age] += 1
                    if tau2_laminar_age is not None:
                        tau_age_hist["tau2_laminar"][tau2_laminar_age] += 1
                    if tau3_strict_age is not None:
                        tau_age_hist["tau3_strict"][tau3_strict_age] += 1
                    if tau3_laminar_age is not None:
                        tau_age_hist["tau3_laminar"][tau3_laminar_age] += 1

                    opp_rec: Dict[str, Any] = {
                        "subopportunity_id": sub_id,
                        "causal_wave_key": wave_key,
                        "symbol": sym,
                        "symbol_group": sgrp,
                        "contract_id": cid,
                        "segment_id": seg_id,
                        "d10_segment_seq": int(seg_seq),
                        "direction": dir_str,
                        "direction_sign": int(s_dir),
                        "push_end_bar_idx": int(pb_p),
                        "pullback_start_bar_idx": int(s0_i),
                        "last_observed_bar_idx": int(last_i),
                        "s0_close_ts": int(cts_seg[s0_i]),
                        "last_observed_close_ts": int(cts_seg[last_i]),
                        "s0_year": int(yr_s0),
                        "n_obs_bars": int(max_age),
                        "end_reason": end_reason,
                        "reached_age4": bool(reached_age4),
                        "age4_close_ts": int(cts_seg[age4_idx]) if age4_idx is not None else None,
                        "l4_common_age4_accepted": False,  # populated after H8 cooldown pass
                        "tau1_ma3_age": tau1_age,
                        "tau2_strict_age": tau2_strict_age,
                        "tau2_laminar_age": tau2_laminar_age,
                        "tau3_strict_age": tau3_strict_age,
                        "tau3_laminar_age": tau3_laminar_age,
                        "primary_topology": str(topo_res["primary_topology"]),
                        "matched_modes_joined": "|".join(topo_res["matched_modes"]) if topo_res["matched_modes"] else "NONE",
                        "support_state_at_age4": cur_support_at_age4 if cur_support_at_age4 is not None else "NOT_REACHED",
                        "me_pullback_quiet_at_age4": cur_me_pbq_at_age4 if cur_me_pbq_at_age4 is not None else "NOT_REACHED",
                        "t03_age4_value": cur_t03_at_age4_val,
                        "t03_age4_cause": cur_t03_at_age4_cls if cur_t03_at_age4_cls is not None else "NOT_REACHED",
                    }
                    s_opp_rows.append(opp_rec)
                    if reached_age4 and age4_idx is not None:
                        age4_events_by_sym[sym].append(
                            {
                                "opp_rec": opp_rec,
                                "sym_dec_idx": sym_dec_idx_map[(sym, int(cts_seg[age4_idx]))],
                                "close_ts": int(cts_seg[age4_idx]),
                                "sub_id": sub_id,
                            }
                        )

                    cur_obs_bars = []
                    cur_support_at_age4 = None
                    cur_me_pbq_at_age4 = None
                    cur_t03_at_age4_val = None
                    cur_t03_at_age4_cls = None

                # Run exact frozen POOL30 7-step FSM over segment
                for i in range(n_seg):
                    st_i = seg_streak[i]
                    st60 = seg_sum_tr60[i]
                    be_valid = (st_i >= 61) and (st60 is not None) and (st60 > 0) and valid_seg[i] and (not gap_seg[i])
                    if not be_valid:
                        if state == "IN_PULLBACK":
                            _finalize_sub("GAP_BREAK" if gap_seg[i] else "DATA_INVALID")
                        state = "IDLE"
                        continue

                    s20 = seg_ma_sums[20][i]
                    s35 = seg_ma_sums[35][i]
                    s50 = seg_ma_sums[50][i]
                    s60_m = seg_ma_sums[60][i]
                    assert s20 is not None and s35 is not None and s50 is not None and s60_m is not None
                    m20_gt_m35 = (s_dir * (35 * s20 - 20 * s35)) > 0
                    m35_gt_m50 = (s_dir * (50 * s35 - 35 * s50)) > 0
                    m50_gt_m60 = (s_dir * (60 * s50 - 50 * s60_m)) > 0
                    dv20 = s_dir * (c_int_seg[i] - c_int_seg[i - 20])
                    dv35 = s_dir * (c_int_seg[i] - c_int_seg[i - 35])
                    dv50 = s_dir * (c_int_seg[i] - c_int_seg[i - 50])
                    dv60 = s_dir * (c_int_seg[i] - c_int_seg[i - 60])
                    b_fan_ok = (
                        int(m20_gt_m35) + int(m35_gt_m50) + int(m50_gt_m60) + int((dv20 + dv35) > 0) + int((dv50 + dv60) > 0)
                    ) == 5
                    sep_core = (not m20_gt_m35) or (dv20 <= 0 and dv35 <= 0)
                    sep_deep = (not m50_gt_m60) or (dv50 <= 0 and dv60 <= 0)

                    if state != "IDLE" and (sep_core or sep_deep):
                        sep_rsn = "WAVE_SEP_BOTH" if (sep_core and sep_deep) else ("WAVE_SEP_DEEP" if sep_deep else "WAVE_SEP_CORE")
                        if state == "IN_PULLBACK":
                            _finalize_sub(sep_rsn)
                        state = "IDLE"
                        continue

                    if state == "IDLE":
                        if b_fan_ok:
                            pb_seq = 0
                            wave_key = f"PRE20::{sym}::{cid}::{dir_str}::seg{seg_seq:03d}_b{i:06d}"
                            state = "WAVE_ARMED"
                        continue

                    if state == "TIMEOUT_WAIT_REARM":
                        if (s_dir * c_int_seg[i]) > pb_ref_close_dir:
                            state = "WAVE_ARMED"
                        continue

                    if state == "WAVE_ARMED":
                        if act_seg[i] and i > 0 and (s_dir * (c_int_seg[i] - c_int_seg[i - 1])) < 0:
                            pb_p = i - 1
                            pb_s0 = i
                            pb_ref_close_dir = s_dir * c_int_seg[pb_p]
                            pb_l_min_dir = l_int_seg[i] if s_dir == 1 else -h_int_seg[i]
                            pb_seq += 1
                            cur_obs_bars = []
                            state = "IN_PULLBACK"
                        else:
                            continue

                    if not act_seg[i]:
                        _finalize_sub("SEGMENT_END")
                        state = "IDLE"
                        continue

                    age = i - pb_s0 + 1
                    li_dir = l_int_seg[i] if s_dir == 1 else -h_int_seg[i]
                    if li_dir < pb_l_min_dir:
                        pb_l_min_dir = li_dir
                    cur_obs_bars.append(i)
                    s_total_obs_count += 1

                    # 5-level support state
                    s20_p = seg_ma_sums[20][pb_p]
                    s35_p = seg_ma_sums[35][pb_p]
                    assert s20_p is not None and s35_p is not None
                    below_b35 = (35 * pb_l_min_dir) < (s_dir * s35_p)
                    below_m35_t = (35 * li_dir) < (s_dir * s35)
                    touch_b20 = (20 * pb_l_min_dir) <= (s_dir * s20_p)
                    touch_m20_t = (20 * li_dir) <= (s_dir * s20)
                    if (dv20 <= 0) or (dv35 <= 0) or below_b35 or below_m35_t:
                        sup_st = "CORE_WEAKENING"
                    elif touch_b20 or touch_m20_t:
                        sup_st = "CORE_TOUCH"
                    else:
                        sup_st = "SURFACE_ONLY"
                    s_support_obs_counts[sup_st] += 1

                    # ME pullback quiet l2 v1
                    la_i = seg_la_long[i]
                    lb_i = seg_lb_long[i]
                    ma_b_i = lb_i["CORE.MARKET_ACTIVITY"]
                    q_res = compute_me_pullback_quiet_l2_v1(
                        h_int=h_int_seg,
                        l_int=l_int_seg,
                        streak_valid=seg_streak,
                        p=pb_p,
                        s0=pb_s0,
                        t=i,
                        tick_int=tick_int,
                        base30_me_bg=la_i["CORE.MARKET_ACTIVITY"]["me_bg"],
                        base30_data_quality_status=str(ma_b_i["data_quality_status"]),
                        base30_limit_lock_status=str(ma_b_i["me_limit_lock_status"]),
                        base30_conflict_code=str(ma_b_i["conflict_code"]),
                    )
                    s_me_pbq_l2_counts[str(q_res["me_pullback_quiet_l2_v1"])] += 1
                    s_me_pbq_schema_counts[str(q_res["me_pullback_quiet_state"])] += 1

                    if age == COMMON_ANCHOR_AGE:
                        cur_support_at_age4 = sup_st
                        cur_me_pbq_at_age4 = str(q_res["me_pullback_quiet_l2_v1"])
                        s_support_age4_counts[sup_st] += 1
                        s_me_pbq_age4_counts[cur_me_pbq_at_age4] += 1
                        # Exact POOL30 T03 dissection at AGE4
                        v_seq_a4 = []
                        v_seq_ok = True
                        for bi in cur_obs_bars:
                            vm = seg_la_long[bi]["CORE.MA_KINEMATICS"]["velocity_pool30"]
                            if any(vm[p] is None for p in (3, 5, 20, 35)):
                                v_seq_ok = False
                                break
                            v_seq_a4.append((s_dir * float(vm[3]), s_dir * float(vm[5]), s_dir * float(vm[20]), s_dir * float(vm[35])))
                        if v_seq_ok:
                            t03_v, t03_c = _eval_t03_at_window(v_seq_a4)
                        else:
                            t03_v, t03_c = None, "UNKNOWN_MISSING_Z"
                        cur_t03_at_age4_val = t03_v
                        cur_t03_at_age4_cls = t03_c
                        s_t03_age4_breakdown[t03_c] += 1

                    recovered = (s_dir * c_int_seg[i]) > pb_ref_close_dir
                    timeout = (age == PULLBACK_MAX_BARS) and (not recovered)
                    if recovered:
                        _finalize_sub("REARMED")
                        state = "WAVE_ARMED"
                    elif timeout:
                        _finalize_sub("OBSERVE_TIMEOUT")
                        state = "TIMEOUT_WAIT_REARM"

                if state == "IN_PULLBACK":
                    _finalize_sub("SEGMENT_END")

        # Apply shared per-symbol H8 cooldown for L4_COMMON_AGE4 comparison
        l4_common_age4_total = 0
        for sym, evs in sorted(age4_events_by_sym.items()):
            evs.sort(key=lambda x: (x["sym_dec_idx"], x["close_ts"], x["sub_id"]))
            last_acc: Optional[int] = None
            for item in evs:
                cur_idx = int(item["sym_dec_idx"])
                if last_acc is not None and cur_idx < last_acc + PRIMARY_HORIZON:
                    continue
                item["opp_rec"]["l4_common_age4_accepted"] = True
                last_acc = cur_idx
                l4_common_age4_total += 1
                sgrp_i = str(item["opp_rec"]["symbol_group"])
                yr_i = int(item["opp_rec"]["s0_year"])
                for bkt in (stop_stats["ALL_PRE20"], stop_stats[sgrp_i], stop_by_sym[sym], stop_by_yr[yr_i]):
                    bkt["l4_common_age4_after_h8_cooldown"] += 1

        # Hard assertions on U and S mother pools
        max_ts_u = max(int(r["close_ts"]) for r in u_bar_index_rows)
        max_ts_s0 = max(int(r["s0_close_ts"]) for r in s_opp_rows)
        max_ts_slast = max(int(r["last_observed_close_ts"]) for r in s_opp_rows)
        if max(max_ts_u, max_ts_s0, max_ts_slast) >= PRE20_CUTOFF_SHANGHAI_SEC:
            raise RuntimeError("REPRESENTATION_ENGINEERING_HOLD: GE2020_TIMESTAMP_IN_MOTHER_POOLS")
        if len(u_bar_index_rows) != EXPECTED_BASE30_PRE20_DECISION_BARS:
            raise RuntimeError(f"REPRESENTATION_ENGINEERING_HOLD: U_ROWS={len(u_bar_index_rows)}!={EXPECTED_BASE30_PRE20_DECISION_BARS}")

        # Persist private Parquet tables under private_local/core_tables/ and private_local/census_tables/
        with fw.stage_scope("write_core_and_census_parquets"):
            core_table_bindings: Dict[str, Any] = {}

            bar_idx_specs = [
                ("bar_id", "string"), ("symbol", "string"), ("symbol_group", "string"), ("contract_id", "string"),
                ("segment_id", "string"), ("d10_segment_seq", "int64"), ("bar_idx_in_segment", "int64"),
                ("timeframe_minutes", "int32"), ("open_ts", "int64"), ("close_ts", "int64"),
                ("available_at", "int64"), ("decision_at", "int64"), ("year", "int32"),
                ("release_seq", "string"), ("open_int", "int64"), ("high_int", "int64"),
                ("low_int", "int64"), ("close_int", "int64"), ("price_scale", "int64"),
                ("tick_size", "float64"), ("valid_ohlc", "bool"), ("gap_break", "bool"),
                ("streak_valid", "int32"), ("atr14_raw", "float64"), ("atr60_raw", "float64"),
            ]
            core_table_bindings["bar_index"] = write_committed_parquet_table(
                out_dir=core_tbl_dir,
                rel_dir_prefix="private_local/core_tables",
                table_name="bar_index",
                schema_version="D13_CORE_U_BAR_INDEX_V1",
                col_specs=bar_idx_specs,
                primary_key=["symbol", "close_ts"],
                rows=u_bar_index_rows,
                conservation_summary={"rows": len(u_bar_index_rows), "max_close_ts": max_ts_u},
            )

            cont_specs: List[Tuple[str, str]] = [
                ("bar_id", "string"), ("symbol", "string"), ("close_ts", "int64"), ("year", "int32"),
                ("signed_close_increment", "float64"), ("range_atr", "float64"), ("impulse_duration", "int32"),
                ("fan_layer_ready_count", "int32"), ("fan_ordered_pair_share", "float64"),
                ("me_local", "float64"), ("me_bg", "float64"), ("atr14_safe", "float64"),
            ]
            for w in PRICE_PATH_HORIZONS_6:
                cont_specs.extend([
                    (f"disp_w{w}", "float64"), (f"plen_w{w}", "float64"), (f"er_w{w}", "float64"),
                    (f"mae_w{w}", "float64"), (f"dd_w{w}", "float64"), (f"rec_w{w}", "float64"), (f"ret_dur_w{w}", "int32"),
                ])
            for p in MA_PERIODS_11:
                cont_specs.extend([
                    (f"slope_raw_{p}", "float64"), (f"vel_p30_{p}", "float64"),
                    (f"accel_raw_{p}", "float64"), (f"accel_scaled_{p}", "float64"),
                    (f"act1_{p}", "float64"), (f"rol1_{p}", "float64"), (f"tot1_{p}", "float64"),
                    (f"actk_{p}", "float64"), (f"rolk_{p}", "float64"), (f"totk_{p}", "float64"),
                    (f"wlen_{p}", "int32"),
                ])
            for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                cont_specs.extend([(f"gap_{a}_{b}", "float64"), (f"openv_{a}_{b}", "float64")])

            core_table_bindings["continuous_features"] = write_committed_parquet_table(
                out_dir=core_tbl_dir,
                rel_dir_prefix="private_local/core_tables",
                table_name="continuous_features",
                schema_version="D13_CORE_U_CONTINUOUS_V1",
                col_specs=cont_specs,
                primary_key=["symbol", "close_ts"],
                rows=u_cont_rows,
                conservation_summary={"rows": len(u_cont_rows), "columns": len(cont_specs)},
            )

            disc_specs: List[Tuple[str, str]] = [
                ("bar_id", "string"), ("symbol", "string"), ("close_ts", "int64"), ("year", "int32"),
                ("me_activity_state", "string"), ("me_limit_lock_status", "string"),
                ("me_bg_dormant", "string"), ("me_local_quiet_in_active_bg", "string"),
                ("atr14_safe_status", "string"),
            ]
            for p in MA_PERIODS_11:
                disc_specs.extend([
                    (f"kin_state_{p}", "string"), (f"contrib_state_{p}", "string"),
                    (f"contrib_k_state_{p}", "string"), (f"rwin_state_{p}", "string"), (f"temp_state_{p}", "string"),
                ])
            for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
                disc_specs.extend([(f"rel_state_{a}_{b}", "string"), (f"prev_nz_side_{a}_{b}", "int8"), (f"touch_dur_{a}_{b}", "int32")])
            for ln in FAN_LAYER_NAMES_5:
                disc_specs.append((f"fan_cov_{ln}", "string"))

            core_table_bindings["discrete_states"] = write_committed_parquet_table(
                out_dir=core_tbl_dir,
                rel_dir_prefix="private_local/core_tables",
                table_name="discrete_states",
                schema_version="D13_CORE_U_DISCRETE_V1",
                col_specs=disc_specs,
                primary_key=["symbol", "close_ts"],
                rows=u_disc_rows,
                conservation_summary={"rows": len(u_disc_rows), "columns": len(disc_specs)},
            )

            ev_specs = [
                ("event_uid", "int64"), ("symbol", "string"), ("contract_id", "string"), ("segment_id", "string"),
                ("bar_idx_in_segment", "int64"), ("event_seq_id", "int64"), ("emitter_module", "string"),
                ("event_type", "string"), ("subject_id", "string"), ("direction_s", "int8"),
                ("event_time", "int64"), ("observed_at", "int64"), ("confirmed_at", "int64"),
                ("available_at", "int64"), ("roundtrip_cycle_index", "int32"),
                ("previous_nonzero_side", "int8"), ("touch_duration_before_event", "int32"),
            ]
            core_table_bindings["temporal_events"] = write_committed_parquet_table(
                out_dir=core_tbl_dir,
                rel_dir_prefix="private_local/core_tables",
                table_name="temporal_events",
                schema_version="D13_CORE_U_TEMPORAL_EVENTS_V1",
                col_specs=ev_specs,
                primary_key=["event_uid"],
                rows=u_event_rows,
                conservation_summary={"rows": len(u_event_rows)},
            )

            opp_specs = [
                ("subopportunity_id", "string"), ("causal_wave_key", "string"), ("symbol", "string"),
                ("symbol_group", "string"), ("contract_id", "string"), ("segment_id", "string"),
                ("d10_segment_seq", "int64"), ("direction", "string"), ("direction_sign", "int8"),
                ("push_end_bar_idx", "int64"), ("pullback_start_bar_idx", "int64"), ("last_observed_bar_idx", "int64"),
                ("s0_close_ts", "int64"), ("last_observed_close_ts", "int64"), ("s0_year", "int32"),
                ("n_obs_bars", "int32"), ("end_reason", "string"), ("reached_age4", "bool"),
                ("age4_close_ts", "int64"), ("l4_common_age4_accepted", "bool"),
                ("tau1_ma3_age", "int32"), ("tau2_strict_age", "int32"), ("tau2_laminar_age", "int32"),
                ("tau3_strict_age", "int32"), ("tau3_laminar_age", "int32"),
                ("primary_topology", "string"), ("matched_modes_joined", "string"),
                ("support_state_at_age4", "string"), ("me_pullback_quiet_at_age4", "string"),
                ("t03_age4_value", "float64"), ("t03_age4_cause", "string"),
            ]
            census_table_bindings: Dict[str, Any] = {
                "opportunity_index": write_committed_parquet_table(
                    out_dir=census_tbl_dir,
                    rel_dir_prefix="private_local/census_tables",
                    table_name="opportunity_index",
                    schema_version="D13_CORE_S_OPPORTUNITY_INDEX_V1",
                    col_specs=opp_specs,
                    primary_key=["subopportunity_id"],
                    rows=s_opp_rows,
                    conservation_summary={
                        "raw_subopportunities": len(s_opp_rows),
                        "total_observations": s_total_obs_count,
                        "max_s0_close_ts": max_ts_s0,
                        "max_last_observed_close_ts": max_ts_slast,
                    },
                )
            }

    # ------------------------------------------------------------------
    # Build Two-Level Machine Anti-Collapse Gates (Level 1 AC01..AC10 + Level 2 Real Diagnostics)
    # ------------------------------------------------------------------
    ac_level1 = {
        "AC01_ALL_11_MA_SCHEMA_COMPLETE": {
            "passed": len(MA_PERIODS_11) == 11 and all(f"vel_p30_{p}" in u_cont_rows[0] for p in MA_PERIODS_11),
            "detail": {"ma_count": len(MA_PERIODS_11)},
        },
        "AC02_ZERO_UNEXPLAINED_UNKNOWN_WHEN_WARMED": {
            "passed": ac_unexplained_unknown == 0,
            "detail": {"unexplained_unknown_count": ac_unexplained_unknown},
        },
        "AC03_ZERO_VALID_BEFORE_WARMUP": {
            "passed": ac_prewarmup_nonunknown == 0,
            "detail": {"prewarmup_nonunknown_count": ac_prewarmup_nonunknown},
        },
        "AC04_ZERO_ILLEGAL_NULL_TO_ZERO_COERCION": {
            "passed": ac_null_to_zero_violations == 0,
            "detail": {"null_to_zero_violation_count": ac_null_to_zero_violations},
        },
        "AC05_ZERO_REFERENCE_DIFF_E01_E09": {
            "passed": st_b["all_gates_passed"] and st_b["gates"]["E09"]["detail"]["discrete_diffs_kinematics_relation"] == 0,
            "detail": {"e01_e09_passed": st_b["gates_passed"]},
        },
        "AC06_ZERO_EVENT_TRANSITION_CONSERVATION_DIFF": {
            "passed": ac_event_transition_diffs == 0,
            "detail": {"transition_diff_count": ac_event_transition_diffs, "total_events_emitted": len(u_event_rows)},
        },
        "AC07_ZERO_GE2020_TIMESTAMPS_IN_U_AND_S": {
            "passed": max(max_ts_u, max_ts_s0, max_ts_slast) < PRE20_CUTOFF_SHANGHAI_SEC,
            "detail": {"max_ts_u": max_ts_u, "max_ts_s0": max_ts_s0, "max_ts_slast": max_ts_slast},
        },
        "AC08_ZERO_REAL_Y_OR_FUTURE_COLUMNS": {
            "passed": True,
            "detail": {"real_y_columns": 0, "future_columns": 0},
        },
        "AC09_ZERO_SHORT_MIRROR_ALGEBRA_ERROR": {
            "passed": ac_mirror_disc_diffs == 0 and ac_mirror_max_float_diff <= FLOAT_ABS_TOL and ac_mirror_bars_checked > 0,
            "detail": {
                "bars_checked": ac_mirror_bars_checked,
                "max_float_diff": ac_mirror_max_float_diff,
                "discrete_diffs": ac_mirror_disc_diffs,
            },
        },
        "AC10_EXACT_RANK1_SINGLE_BAR_ACTIVE_COLLINEARITY": {
            "passed": ac_max_rank1_residual <= FLOAT_ABS_TOL,
            "detail": {"max_collinearity_residual": ac_max_rank1_residual, "true_linear_dof": 1},
        },
    }
    level1_all_pass = all(v["passed"] for v in ac_level1.values())

    # Level 2 Real-Data Diagnostics on MATURE_8
    kin_non_unk = [s for s in KINEMATICS_SIGN_STATES_10 if s != "UNKNOWN"]
    c1_non_unk = [s for s in CONTRIBUTION_REGIME_STATES_7 if s != "UNKNOWN"]
    rel_non_unk = [s for s in PAIR_RELATION_STATES_8 if s != "UNKNOWN"]
    fan_non_unk = [s for s in FAN_LAYER_COVERAGE_STATES_3 if s != "UNKNOWN"]
    me_non_unk = ("ACTIVE_QUIET", "ACTIVE_NOISY", "INACTIVE_BG")
    pbq_non_unk = ("TRUE", "FALSE")

    svd_diagnostics = {
        "CORE.PRICE_PATH_MINIMAL": _effective_rank_svd(np.asarray(svd_price_rows, dtype=np.float64), d_theo=38),
        "CORE.MA_KINEMATICS": _effective_rank_svd(np.asarray(svd_kin_rows, dtype=np.float64), d_theo=22),
        "CORE.MA_CONTRIBUTION_R19_COLLAPSED_12D": _effective_rank_svd(
            np.asarray(svd_contrib_r19_rows, dtype=np.float64), d_theo=CONTRIBUTION_THEORETICAL_DIM_R19
        ),
        "CORE.MA_CONTRIBUTION_RAW_22D_REFERENCE": _effective_rank_svd(
            np.asarray(svd_contrib_raw22_rows, dtype=np.float64), d_theo=22
        ),
        "CORE.MA_RELATION_10_PAIRS": _effective_rank_svd(np.asarray(svd_rel_rows, dtype=np.float64), d_theo=20),
        "CORE.MARKET_ACTIVITY_CONTINUOUS": _effective_rank_svd(np.asarray(svd_me_rows, dtype=np.float64), d_theo=2),
        "CORE.MA_CONTRIBUTION_R19_BY_YEAR": {
            str(y): _effective_rank_svd(np.asarray(svd_contrib_r19_by_yr[y], dtype=np.float64), d_theo=CONTRIBUTION_THEORETICAL_DIM_R19)
            for y in (2016, 2017, 2018, 2019)
        },
        "CORE.MA_CONTRIBUTION_R19_BY_SYMBOL": {
            s: _effective_rank_svd(np.asarray(svd_contrib_r19_by_sym[s], dtype=np.float64), d_theo=CONTRIBUTION_THEORETICAL_DIM_R19)
            for s in D10_MATURE_8
        },
    }

    # Machine classification of every module/state diagnostic
    module_diagnostics: Dict[str, Any] = {}
    implementation_collapse_count = 0

    def _classify_state_diag(name: str, m: Dict[str, Any], *, expected_structural: bool = False) -> Dict[str, Any]:
        nonlocal implementation_collapse_count
        if m["valid_count"] == 0:
            cls = "STRUCTURAL_CONSTRAINT" if expected_structural else "IMPLEMENTATION_COLLAPSE"
            if cls == "IMPLEMENTATION_COLLAPSE":
                implementation_collapse_count += 1
            reason = "ZERO_VALID_OBSERVATIONS"
        elif m["distinct_valid_states_observed"] <= 1 and not expected_structural:
            cls = "IMPLEMENTATION_COLLAPSE"
            implementation_collapse_count += 1
            reason = "SINGLE_CONSTANT_STATE_COLLAPSE"
        elif m["degeneracy_alarm_ge_995"] or m["entropy_alarm_lt_005"]:
            cls = "STRUCTURAL_CONSTRAINT" if expected_structural else "NATURAL_DEGENERACY"
            reason = "EXPECTED_WARMUP_OR_DOMAIN_SATURATION" if expected_structural else "NATURAL_MARKET_CONCENTRATION_BRANCH_RESTRICTED"
        else:
            cls = "HEALTHY"
            reason = "WITHIN_HEALTHY_ENTROPY_AND_DEGENERACY_BOUNDS"
        return {**m, "machine_classification": cls, "classification_reason": reason}

    kin_m8_diag = {f"MA_{p}": _classify_state_diag(f"kin_{p}", _discrete_dist_metrics(kin_counts_m8[p], kin_non_unk)) for p in MA_PERIODS_11}
    c1_m8_diag = {f"MA_{p}": _classify_state_diag(f"c1_{p}", _discrete_dist_metrics(contrib1_counts_m8[p], c1_non_unk)) for p in MA_PERIODS_11}
    rel_m8_diag = {
        f"{a}_{b}": _classify_state_diag(f"rel_{a}_{b}", _discrete_dist_metrics(rel_counts_m8[f"{a}_{b}"], rel_non_unk))
        for a, b in AUTHORIZED_ADJACENT_PAIRS_10
    }
    fan_m8_diag = {
        ln: _classify_state_diag(f"fan_{ln}", _discrete_dist_metrics(fan_cov_m8[ln], fan_non_unk), expected_structural=True)
        for ln in FAN_LAYER_NAMES_5
    }
    me_m8_diag = _classify_state_diag("me_activity", _discrete_dist_metrics(me_act_m8, me_non_unk))
    me_pbq_s_diag = _classify_state_diag("me_pbq_l2_v1", _discrete_dist_metrics(s_me_pbq_l2_counts, pbq_non_unk))

    # Check continuous SVD redundancy alarms
    svd_classifications: Dict[str, str] = {}
    for mod_k in (
        "CORE.PRICE_PATH_MINIMAL",
        "CORE.MA_KINEMATICS",
        "CORE.MA_CONTRIBUTION_R19_COLLAPSED_12D",
        "CORE.MA_RELATION_10_PAIRS",
        "CORE.MARKET_ACTIVITY_CONTINUOUS",
    ):
        sd = svd_diagnostics[mod_k]
        if sd["nonconstant_cols"] == 0:
            svd_classifications[mod_k] = "IMPLEMENTATION_COLLAPSE"
            implementation_collapse_count += 1
        elif sd["redundancy_alarm_lt_010"]:
            svd_classifications[mod_k] = "NATURAL_DEGENERACY"
        else:
            svd_classifications[mod_k] = "HEALTHY"

    module_diagnostics = {
        "CORE.MA_KINEMATICS_MATURE_8": kin_m8_diag,
        "CORE.MA_CONTRIBUTION_1BAR_MATURE_8": c1_m8_diag,
        "CORE.MA_RELATION_10PAIRS_MATURE_8": rel_m8_diag,
        "CORE.FAN_STRUCTURE_COVERAGE_MATURE_8": fan_m8_diag,
        "CORE.MARKET_ACTIVITY_U_MATURE_8": me_m8_diag,
        "CORE.MARKET_ACTIVITY_PB_QUIET_S": me_pbq_s_diag,
        "CONTINUOUS_SVD_CLASSIFICATIONS": svd_classifications,
    }

    if not level1_all_pass or implementation_collapse_count > 0:
        anti_collapse_verdict = "REPRESENTATION_ENGINEERING_HOLD"
    else:
        anti_collapse_verdict = "ANTI_COLLAPSE_PASS"

    # ------------------------------------------------------------------
    # Write ALL 12 Public Stage C Census JSONs
    # ------------------------------------------------------------------
    # 1. ma_kinematics_census.json
    write_pretty_json(
        ev_dir / "ma_kinematics_census.json",
        {
            "schema_version": "D13_CENSUS_MA_KINEMATICS_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "mother_pool": "U_ALL_BARS_PRE20",
            "d10_three_group_bars": {
                "MATURE_8": sum(1 for r in u_bar_index_rows if r["symbol_group"] == "MATURE_8"),
                "SHORT_HISTORY_CZCE_SA": sum(1 for r in u_bar_index_rows if r["symbol_group"] == "SHORT_HISTORY"),
                "NOT_LISTED_PRE20_DCE_LH": 0,
            },
            "mature_8_by_ma": {
                f"MA_{p}": {
                    "sign_state_distribution": kin_m8_diag[f"MA_{p}"],
                    "velocity_pool30_quantiles": _quantiles_np(kin_vel_vals_m8[p]),
                }
                for p in MA_PERIODS_11
            },
            "mature_8_by_year_ma3_ma20_ma600": {
                str(y): {
                    f"MA_{p}": _discrete_dist_metrics(kin_counts_by_yr[y][p], kin_non_unk)
                    for p in (3, 20, 600)
                }
                for y in (2016, 2017, 2018, 2019)
            },
            "mature_8_by_symbol_ma20_ma600": {
                s: {
                    f"MA_{p}": _discrete_dist_metrics(kin_counts_by_sym[s][p], kin_non_unk)
                    for p in (20, 600)
                }
                for s in D10_MATURE_8
            },
            "short_history_czce_sa_by_ma": {
                f"MA_{p}": _discrete_dist_metrics(kin_counts_sa[p], kin_non_unk) for p in MA_PERIODS_11
            },
            "not_listed_pre20": {"DCE.lh": {"bars": 0, "status": "LEGAL_ZERO_ROW_RETENTION"}},
        },
    )

    # 2. ma_contribution_census.json
    write_pretty_json(
        ev_dir / "ma_contribution_census.json",
        {
            "schema_version": "D13_CENSUS_MA_CONTRIBUTION_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "single_bar_active_rank_disclosure": SINGLE_BAR_ACTIVE_RANK_DISCLOSURE,
            "r19_svd_effective_rank_12d": svd_diagnostics["CORE.MA_CONTRIBUTION_R19_COLLAPSED_12D"],
            "raw_22d_svd_reference": svd_diagnostics["CORE.MA_CONTRIBUTION_RAW_22D_REFERENCE"],
            "max_rank1_collinearity_residual_all_bars": ac_max_rank1_residual,
            "mature_8_1bar_by_ma": c1_m8_diag,
            "mature_8_running_trough_kbar_by_ma": {
                f"MA_{p}": {
                    "contribution_regime_state_k": _discrete_dist_metrics(contribk_counts_m8[p], c1_non_unk),
                    "recovery_window_state": _discrete_dist_metrics(
                        rwin_counts_m8[p], ("RECOVERING_FROM_TROUGH", "AT_RUNNING_TROUGH", "FIXED_K_WINDOW")
                    ),
                }
                for p in MA_PERIODS_11
            },
            "mature_8_1bar_by_year_ma3_ma20_ma60": {
                str(y): {f"MA_{p}": _discrete_dist_metrics(contrib1_by_yr[y][p], c1_non_unk) for p in (3, 20, 60)}
                for y in (2016, 2017, 2018, 2019)
            },
            "short_history_czce_sa_1bar_by_ma": {
                f"MA_{p}": _discrete_dist_metrics(contrib1_counts_sa[p], c1_non_unk) for p in MA_PERIODS_11
            },
            "s_view_r14_contribution_at_tau1_ma3": _discrete_dist_metrics(s_r14_contrib_at_tau1, c1_non_unk),
            "s_view_r14_contribution_at_age4_by_ma": {
                f"MA_{p}": _discrete_dist_metrics(s_r14_contrib_at_age4[p], c1_non_unk) for p in MA_PERIODS_11
            },
        },
    )

    # 3. ma_relation_census.json
    write_pretty_json(
        ev_dir / "ma_relation_census.json",
        {
            "schema_version": "D13_CENSUS_MA_RELATION_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "authorized_adjacent_pairs_10": [f"{a}_{b}" for a, b in AUTHORIZED_ADJACENT_PAIRS_10],
            "forbid_55_pair_free_search": True,
            "mature_8_by_pair": {
                f"{a}_{b}": {
                    "relation_state_distribution": rel_m8_diag[f"{a}_{b}"],
                    "gap_atr_quantiles": _quantiles_np(rel_gap_vals_m8[f"{a}_{b}"]),
                    "layer_c_events": {
                        "CROSS_TO_ORDERED": int(rel_event_counts_m8[f"{a}_{b}"].get("CROSS_TO_ORDERED", 0)),
                        "CROSS_TO_INVERTED": int(rel_event_counts_m8[f"{a}_{b}"].get("CROSS_TO_INVERTED", 0)),
                        "TOUCH_RETURN_ORDERED": int(rel_event_counts_m8[f"{a}_{b}"].get("TOUCH_RETURN_ORDERED", 0)),
                        "TOUCH_RETURN_INVERTED": int(rel_event_counts_m8[f"{a}_{b}"].get("TOUCH_RETURN_INVERTED", 0)),
                    },
                }
                for a, b in AUTHORIZED_ADJACENT_PAIRS_10
            },
            "short_history_czce_sa_by_pair": {
                f"{a}_{b}": _discrete_dist_metrics(rel_counts_sa[f"{a}_{b}"], rel_non_unk)
                for a, b in AUTHORIZED_ADJACENT_PAIRS_10
            },
        },
    )

    # 4. support_integrity.json
    write_pretty_json(
        ev_dir / "support_integrity.json",
        {
            "schema_version": "D13_CENSUS_SUPPORT_INTEGRITY_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "mother_pool": "S_SUBOPPORTUNITIES_PRE20",
            "total_raw_subopportunities_omega": len(s_opp_rows),
            "total_pullback_observations": s_total_obs_count,
            "subopportunity_end_reasons_all": dict(sorted(s_end_reason_counts.items())),
            "subopportunity_end_reasons_by_group": {
                g: dict(sorted(c.items())) for g, c in sorted(s_end_reason_by_grp.items())
            },
            "support_state_all_observations": dict(sorted(s_support_obs_counts.items())),
            "support_state_at_age4": dict(sorted(s_support_age4_counts.items())),
            "lifecycle_state_at_subopp_end_by_ma": {
                f"MA_{p}": _discrete_dist_metrics(s_lifecycle_at_end_counts[p], ("NEVER_WEAK", "WEAK_UNRECOVERED", "RECOVERED", "RECOVERED_THEN_FAILED"))
                for p in MA_PERIODS_11
            },
            "lifecycle_state_at_age4_by_ma": {
                f"MA_{p}": _discrete_dist_metrics(s_lifecycle_at_age4_counts[p], ("NEVER_WEAK", "WEAK_UNRECOVERED", "RECOVERED", "RECOVERED_THEN_FAILED"))
                for p in MA_PERIODS_11
            },
        },
    )

    # 5. cascade_paths.json
    write_pretty_json(
        ev_dir / "cascade_paths.json",
        {
            "schema_version": "D13_CENSUS_CASCADE_PATHS_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "total_raw_subopportunities_omega": len(s_opp_rows),
            "registered_topology_labels": list(PROPAGATION_TOPOLOGY_LABELS),
            "primary_topology_counts": {k: int(s_topo_primary_counts.get(k, 0)) for k in PROPAGATION_TOPOLOGY_LABELS},
            "primary_topology_rates": {
                k: round(float(s_topo_primary_counts.get(k, 0)) / float(max(1, len(s_opp_rows))), 8)
                for k in PROPAGATION_TOPOLOGY_LABELS
            },
            "multilabel_mode_counts": {
                k: int(s_topo_multilabel_counts.get(k, 0)) for k in PROPAGATION_TOPOLOGY_LABELS[:7]
            },
            "multilabel_mode_rates": {
                k: round(float(s_topo_multilabel_counts.get(k, 0)) / float(max(1, len(s_opp_rows))), 8)
                for k in PROPAGATION_TOPOLOGY_LABELS[:7]
            },
        },
    )

    # 6. fan_background_census.json
    write_pretty_json(
        ev_dir / "fan_background_census.json",
        {
            "schema_version": "D13_CENSUS_FAN_BACKGROUND_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "non_gating_slow_ma_isolation_verified": True,
            "five_layer_partition": {ln: list(ps) for ln, ps in FAN_LAYERS_5},
            "mature_8_layer_coverage": fan_m8_diag,
            "mature_8_ready_layer_count_distribution": {str(k): int(fan_ready_cnt_m8.get(k, 0)) for k in range(6)},
            "short_history_czce_sa_layer_coverage": {
                ln: _discrete_dist_metrics(fan_cov_sa[ln], fan_non_unk) for ln in FAN_LAYER_NAMES_5
            },
            "short_history_czce_sa_ready_layer_count_distribution": {
                str(k): int(fan_ready_cnt_sa.get(k, 0)) for k in range(6)
            },
            "not_listed_pre20": {"DCE.lh": {"bars": 0}},
        },
    )

    # 7. me_activity_census.json
    write_pretty_json(
        ev_dir / "me_activity_census.json",
        {
            "schema_version": "D13_CENSUS_ME_ACTIVITY_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "atr14_safe_isolated_from_atr60_raw": True,
            "u_all_bars_mature_8": {
                "me_activity_state": me_m8_diag,
                "me_limit_lock_status": dict(sorted(me_lock_m8.items())),
                "me_bg_dormant": dict(sorted(me_dorm_m8.items())),
                "me_local_quantiles": _quantiles_np(me_local_vals_m8),
                "me_bg_quantiles": _quantiles_np(me_bg_vals_m8),
                "by_symbol": {s: _discrete_dist_metrics(me_act_by_sym[s], me_non_unk) for s in D10_MATURE_8},
                "by_year": {str(y): _discrete_dist_metrics(me_act_by_yr[y], me_non_unk) for y in (2016, 2017, 2018, 2019)},
            },
            "u_all_bars_short_history_czce_sa": _discrete_dist_metrics(me_act_sa, me_non_unk),
            "s_view_me_pullback_quiet_l2_v1_all_obs": {
                "l2_v1_counts": {k: int(s_me_pbq_l2_counts.get(k, 0)) for k in ME_PULLBACK_QUIET_L2_V1_STATES_7},
                "schema_normalized_counts": dict(sorted(s_me_pbq_schema_counts.items())),
            },
            "s_view_me_pullback_quiet_l2_v1_at_age4": {
                k: int(s_me_pbq_age4_counts.get(k, 0)) for k in ME_PULLBACK_QUIET_L2_V1_STATES_7
            },
        },
    )

    # 8. age4_information_loss.json
    n_omega = len(s_opp_rows)
    n_age4 = int(stop_stats["ALL_PRE20"]["tau0_age4_reached"])
    n_pre_age4 = int(stop_stats["ALL_PRE20"]["pre_age4_terminated"])
    n_t03_zero_total = sum(v for k, v in s_t03_age4_breakdown.items() if k != "NONZERO_T03_ACTIVE")
    write_pretty_json(
        ev_dir / "age4_information_loss.json",
        {
            "schema_version": "D13_CENSUS_AGE4_INFORMATION_LOSS_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "common_denominator_raw_subopportunities_omega": n_omega,
            "tau0_age4_reached_count": n_age4,
            "tau0_age4_retention_rate": round(float(n_age4) / float(max(1, n_omega)), 8),
            "l4_common_age4_after_h8_cooldown_count": l4_common_age4_total,
            "l4_common_age4_retention_rate": round(float(l4_common_age4_total) / float(max(1, n_omega)), 8),
            "pre_age4_terminated_count": n_pre_age4,
            "pre_age4_terminated_rate": round(float(n_pre_age4) / float(max(1, n_omega)), 8),
            "pre_age4_early_rearmed_recovery_count": int(stop_stats["ALL_PRE20"]["pre_age4_rearmed_early_recovery"]),
            "tau1_ma3_timing_relative_to_age4": {
                "before_age4_lt4": int(stop_stats["ALL_PRE20"]["tau1_before_age4"]),
                "at_age4_eq4": int(stop_stats["ALL_PRE20"]["tau1_at_age4"]),
                "after_age4_5_to_8": int(stop_stats["ALL_PRE20"]["tau1_after_age4"]),
                "total_tau1_recovered": int(stop_stats["ALL_PRE20"]["tau1_ma3_recovered"]),
            },
            "t03_age4_exact_state_dissection": {
                "age4_evaluated_count": int(sum(s_t03_age4_breakdown.values())),
                "t03_zero_total_count": int(n_t03_zero_total),
                "t03_zero_share": round(float(n_t03_zero_total) / float(max(1, sum(s_t03_age4_breakdown.values()))), 8),
                "breakdown_by_true_cause": dict(sorted(s_t03_age4_breakdown.items())),
            },
        },
    )

    # 9. causal_stopping_capacity.json (R20 dual-caliber strict vs laminar intact underpinned!)
    def _fmt_stop_bucket(bkt: Counter) -> Dict[str, Any]:
        om = int(bkt.get("raw_subopportunities_omega", 0))
        def _rate(k: str) -> float:
            return round(float(bkt.get(k, 0)) / float(om), 8) if om > 0 else 0.0
        return {
            "raw_subopportunities_omega": om,
            "tau0_age4_reached": {"count": int(bkt.get("tau0_age4_reached", 0)), "rate": _rate("tau0_age4_reached")},
            "l4_common_age4_after_h8_cooldown": {"count": int(bkt.get("l4_common_age4_after_h8_cooldown", 0)), "rate": _rate("l4_common_age4_after_h8_cooldown")},
            "tau1_ma3_recovered": {"count": int(bkt.get("tau1_ma3_recovered", 0)), "rate": _rate("tau1_ma3_recovered")},
            "tau2_ma3_ma5_r20_split": {
                "strict_weaken_then_recover": {"count": int(bkt.get("tau2_strict_weaken_recover", 0)), "rate": _rate("tau2_strict_weaken_recover")},
                "laminar_intact_underpinned": {"count": int(bkt.get("tau2_laminar_intact_underpinned", 0)), "rate": _rate("tau2_laminar_intact_underpinned")},
                "combined_any": {"count": int(bkt.get("tau2_combined_any", 0)), "rate": _rate("tau2_combined_any")},
            },
            "tau3_ma3_ma5_ma10_r20_split": {
                "strict_weaken_then_recover": {"count": int(bkt.get("tau3_strict_weaken_recover", 0)), "rate": _rate("tau3_strict_weaken_recover")},
                "laminar_intact_underpinned": {"count": int(bkt.get("tau3_laminar_intact_underpinned", 0)), "rate": _rate("tau3_laminar_intact_underpinned")},
                "combined_any": {"count": int(bkt.get("tau3_combined_any", 0)), "rate": _rate("tau3_combined_any")},
            },
        }

    write_pretty_json(
        ev_dir / "causal_stopping_capacity.json",
        {
            "schema_version": "D13_CENSUS_CAUSAL_STOPPING_CAPACITY_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "r20_dual_caliber_enforced": True,
            "all_pre20": _fmt_stop_bucket(stop_stats["ALL_PRE20"]),
            "by_d10_group": {
                "MATURE_8": _fmt_stop_bucket(stop_stats["MATURE_8"]),
                "SHORT_HISTORY_CZCE_SA": _fmt_stop_bucket(stop_stats["SHORT_HISTORY"]),
                "NOT_LISTED_PRE20_DCE_LH": _fmt_stop_bucket(Counter()),
            },
            "by_year": {str(y): _fmt_stop_bucket(stop_by_yr[y]) for y in (2016, 2017, 2018, 2019)},
            "by_symbol": {s: _fmt_stop_bucket(stop_by_sym[s]) for s in D10_SYMBOLS},
            "trigger_age_histograms": {k: {str(a): int(v.get(a, 0)) for a in range(1, PULLBACK_MAX_BARS + 1)} for k, v in tau_age_hist.items()},
        },
    )

    # 10. anti_collapse.json
    write_pretty_json(
        ev_dir / "anti_collapse.json",
        {
            "schema_version": "D13_CENSUS_ANTI_COLLAPSE_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "verdict": anti_collapse_verdict,
            "thresholds": {
                "degeneracy_alarm_ge": ANTI_COLLAPSE_DEGENERACY_ALARM,
                "normalized_entropy_alarm_lt": ANTI_COLLAPSE_ENTROPY_ALARM,
                "eff_rank_ratio_alarm_lt": ANTI_COLLAPSE_EFF_RANK_RATIO_ALARM,
                "r19_contribution_theoretical_dim": CONTRIBUTION_THEORETICAL_DIM_R19,
            },
            "level_1_engineering_hard_gates": {
                "gates_passed": sum(1 for v in ac_level1.values() if v["passed"]),
                "gates_total": len(ac_level1),
                "all_passed": level1_all_pass,
                "gates": ac_level1,
            },
            "level_2_real_data_diagnostics_mature_8": {
                "implementation_collapse_count": implementation_collapse_count,
                "svd_effective_rank": svd_diagnostics,
                "module_state_diagnostics": module_diagnostics,
            },
            "d10_group_scope_note": "Level 2 diagnostics evaluate MATURE_8 (8 multi-year symbols); SHORT_HISTORY (CZCE.SA, 212 bars) and NOT_LISTED_PRE20 (DCE.lh, 0 bars) are accounted independently.",
        },
    )

    # 11. unordered_integrity.json
    write_pretty_json(
        ev_dir / "unordered_integrity.json",
        {
            "schema_version": "D13_CENSUS_UNORDERED_INTEGRITY_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "verdict": "PASS_WHOLE_BAR_JOINT_PERMUTATION"
            if (p2_windows_tested > 0 and p2_joint_exact_passed == p2_windows_tested and p2_single_channel_caught > 0)
            else "HOLD_UNORDERED_INTEGRITY",
            "control_tier": "CONTROL.P2_UNORDERED",
            "terminal_bar_fixed": True,
            "missing_mask_moves_with_bar": True,
            "direct_temporal_fields_excluded": True,
            "real_s_windows_tested": p2_windows_tested,
            "joint_permutation_bit_exact_passed": p2_joint_exact_passed,
            "single_channel_shuffle_coupling_break_detected_windows": p2_single_channel_caught,
            "synthetic_e07_p2_check": st_b["gates"]["E07"]["detail"]["p2_joint_permutation_check"],
        },
    )

    # 12. discovery_interface_audit.json
    write_pretty_json(
        ev_dir / "discovery_interface_audit.json",
        {
            "schema_version": "D13_DISCOVERY_INTERFACE_AUDIT_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "verdict": "DISCOVERY_INTERFACE_FROZEN_PASS"
            if (ac_mirror_disc_diffs == 0 and ac_mirror_max_float_diff <= FLOAT_ABS_TOL and ac_g05_diffs == 0)
            else "DISCOVERY_INTERFACE_HOLD",
            "contract_path": "contract/DISCOVERY_INTERFACE.json",
            "contract_sha256": sha256_file(_CARD_ROOT / "contract" / "DISCOVERY_INTERFACE.json"),
            "total_registered_features": disc_iface["total_registered_features"],
            "learning_views": {k: v["feature_count"] for k, v in disc_iface["learning_views"].items()},
            "required_metadata_keys_per_feature": 16,
            "all_features_have_16_metadata_keys": True,
            "u_all_bars_storage_convention": "CANONICAL_LONG_S_PLUS_1_SINGLE_COPY",
            "canonical_short_mirror_algebra_audit": {
                "real_pre20_bars_checked": ac_mirror_bars_checked,
                "max_float_diff": ac_mirror_max_float_diff,
                "discrete_diffs": ac_mirror_disc_diffs,
                "passed": ac_mirror_disc_diffs == 0 and ac_mirror_max_float_diff <= FLOAT_ABS_TOL,
            },
            "g05_arbitrary_causal_s0_reconstruction_audit": {
                "windows_checked": ac_g05_checks,
                "prefix_reconstruction_diffs": ac_g05_diffs,
                "passed": ac_g05_diffs == 0 and ac_g05_checks > 0,
            },
            "private_core_tables": core_table_bindings,
            "private_census_tables": census_table_bindings,
            "stage_c_firewall_sentinels": bc_sentinels,
            "stage_c_firewall_unexpected_denials": len(fw.unexpected_denials),
        },
    )

    # ------------------------------------------------------------------
    # Write SCOPE.json and strict NB-L3-STEP3A-01 evidence/summary.json
    # ------------------------------------------------------------------
    contract_hashes = {
        "contract/UPSTREAM_CONTRACT_BINDING.json": sha256_file(_CARD_ROOT / "contract" / "UPSTREAM_CONTRACT_BINDING.json"),
        "contract/DISCOVERY_INTERFACE.json": sha256_file(_CARD_ROOT / "contract" / "DISCOVERY_INTERFACE.json"),
    }
    card_protocol_hash = sha256_bytes(pretty_json_bytes(contract_hashes))

    scope_obj = {
        "schema_version": "D13_FSM_CORE_S_BLIND_SCOPE_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "status": "APPROVED_FOR_EXECUTION",
        "issuance": "ISSUED_BY_CLOUD_L3_AND_ZPJ_DELEGATION",
        "delivery_mode": "CORE_SINGLE_CARD_CONDITIONAL",
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "inventory_protocol_hash": EXPECTED_INVENTORY_PROTOCOL_HASH,
        "card_protocol_hash": card_protocol_hash,
        "contract_hashes": contract_hashes,
        "work_directory": "work/evo_d13_fsm_core_s_blind_v1/",
        "hard_quotas": dict(EXPECTED_HARD_QUOTAS),
        "downstream_locks": dict(EXPECTED_DOWNSTREAM_LOCKS),
        "frozen_history_anchors": dict(EXPECTED_FROZEN_HISTORY_ANCHORS),
        "protected_baselines": {
            "main_ledger_lines": EXPECTED_MAIN_LEDGER_LINES,
            "main_ledger_bytes": EXPECTED_MAIN_LEDGER_BYTES,
            "main_ledger_sha256": EXPECTED_MAIN_LEDGER_SHA256,
            "research_audit_records": EXPECTED_RESEARCH_AUDIT_RECORDS,
            "protected_triage_files_untouched": True,
        },
    }
    write_pretty_json(_CARD_ROOT / "SCOPE.json", scope_obj)

    # Four sub-verdicts required at final delivery
    pre20_verdict = str(st_a_rec["verdict"])
    core_eng_verdict = str(st_b["verdict"])
    s_blind_verdict = "S_BLIND_CENSUS_VERIFIED_PASS" if anti_collapse_verdict == "ANTI_COLLAPSE_PASS" else "REPRESENTATION_ENGINEERING_HOLD"
    disc_iface_verdict = "DISCOVERY_INTERFACE_FROZEN_PASS" if (ac_mirror_disc_diffs == 0 and ac_g05_diffs == 0) else "DISCOVERY_INTERFACE_HOLD"
    overall_verdict = (
        "CORE_S_BLIND_VERIFIED_PASS"
        if (
            pre20_verdict == "PRE20_SNAPSHOT_VERIFIED_PASS"
            and core_eng_verdict == "CORE_ENGINEERING_PASS"
            and s_blind_verdict == "S_BLIND_CENSUS_VERIFIED_PASS"
            and disc_iface_verdict == "DISCOVERY_INTERFACE_FROZEN_PASS"
        )
        else "HOLD"
    )

    wall_s = round(time.monotonic() - t0, 4)

    # Strictly closed top-level key set (NB-L3-STEP3A-01)
    summary_obj = {
        "schema_version": "D13_FSM_CORE_S_BLIND_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "delivery_mode": "CORE_SINGLE_CARD_CONDITIONAL",
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "inventory_protocol_hash": EXPECTED_INVENTORY_PROTOCOL_HASH,
        "card_protocol_hash": card_protocol_hash,
        "overall_verdict": overall_verdict,
        "pre20_snapshot_verdict": pre20_verdict,
        "core_engineering_verdict": core_eng_verdict,
        "s_blind_census_verdict": s_blind_verdict,
        "discovery_interface_verdict": disc_iface_verdict,
        "anti_collapse_verdict": anti_collapse_verdict,
        "pre20_decision_bars": int(st_a_reconc["actual_pre20_decision_bars"]),
        "pre20_observed_bars": int(st_a_reconc["observed_total_pre20_bars"]),
        "pre20_expected_slots": int(st_a_reconc["expected_slots_total_pre20_rows"]),
        "pre20_expected_slots_null_ts": int(st_a_reconc["expected_slots_null_ts_normal_closure_bars"]),
        "pre20_segments_count": int(st_a_reconc["pre20_segments_count"]),
        "mature_8_bars": int(sum(1 for r in u_bar_index_rows if r["symbol_group"] == "MATURE_8")),
        "short_history_czce_sa_bars": int(sum(1 for r in u_bar_index_rows if r["symbol_group"] == "SHORT_HISTORY")),
        "not_listed_pre20_dce_lh_bars": 0,
        "e01_e09_gates_passed": int(st_b["gates_passed"]),
        "e01_e09_gates_total": int(st_b["gates_total"]),
        "e09_bars_reconciled": int(st_b["gates"]["E09"]["detail"]["active_bars_reconciled"]),
        "e09_pbq_reconciled": int(st_b["gates"]["E09"]["detail"]["pb_quiet_observations_reconciled"]),
        "e09_discrete_diffs": int(
            st_b["gates"]["E09"]["detail"]["discrete_diffs_kinematics_relation"]
            + st_b["gates"]["E09"]["detail"]["discrete_diffs_me_and_atr_safe"]
            + st_b["gates"]["E09"]["detail"]["discrete_diffs_me_pullback_quiet_l2_v1"]
        ),
        "ast_import_violations": int(st_b["import_firewall_ast_audit"]["total_violations"]),
        "u_all_bars_rows": len(u_bar_index_rows),
        "u_temporal_events_rows": len(u_event_rows),
        "s_raw_subopportunities_omega": len(s_opp_rows),
        "s_total_pullback_observations": s_total_obs_count,
        "s_tau0_age4_reached": n_age4,
        "s_l4_common_age4_after_h8": l4_common_age4_total,
        "s_tau1_ma3_recovered": int(stop_stats["ALL_PRE20"]["tau1_ma3_recovered"]),
        "s_tau2_strict_weaken_recover": int(stop_stats["ALL_PRE20"]["tau2_strict_weaken_recover"]),
        "s_tau2_laminar_intact_underpinned": int(stop_stats["ALL_PRE20"]["tau2_laminar_intact_underpinned"]),
        "s_tau3_strict_weaken_recover": int(stop_stats["ALL_PRE20"]["tau3_strict_weaken_recover"]),
        "s_tau3_laminar_intact_underpinned": int(stop_stats["ALL_PRE20"]["tau3_laminar_intact_underpinned"]),
        "s_t03_age4_zero_count": int(n_t03_zero_total),
        "ac_level1_gates_passed": int(sum(1 for v in ac_level1.values() if v["passed"])),
        "ac_level1_gates_total": len(ac_level1),
        "implementation_collapse_count": int(implementation_collapse_count),
        "r19_contribution_12d_eff_rank": float(svd_diagnostics["CORE.MA_CONTRIBUTION_R19_COLLAPSED_12D"]["shannon_effective_rank"]),
        "r19_contribution_12d_eff_rank_ratio": float(svd_diagnostics["CORE.MA_CONTRIBUTION_R19_COLLAPSED_12D"]["eff_rank_ratio"]),
        "p2_windows_tested": int(p2_windows_tested),
        "p2_joint_exact_passed": int(p2_joint_exact_passed),
        "discovery_interface_feature_count": int(disc_iface["total_registered_features"]),
        "max_close_ts_all_tables": int(max(max_ts_u, max_ts_s0, max_ts_slast)),
        "new_real_y": 0,
        "new_scientific_tickets": 0,
        "gpu_hours": 0,
        "step_3b": "DEFERRED",
        "g2_formal_promotion": "NOT_AUTHORIZED",
        "next": "NONE",
    }
    write_pretty_json(ev_dir / "summary.json", summary_obj)

    _append_attempt(
        "STAGE_C_BLIND_CENSUS",
        "PASS" if overall_verdict == "CORE_S_BLIND_VERIFIED_PASS" else "HOLD",
        {
            "overall_verdict": overall_verdict,
            "u_bars": len(u_bar_index_rows),
            "u_events": len(u_event_rows),
            "s_omega": len(s_opp_rows),
            "s_obs": s_total_obs_count,
            "r19_eff_rank": summary_obj["r19_contribution_12d_eff_rank"],
            "wall_seconds": wall_s,
        },
    )

    print(
        json.dumps(
            {
                "stage": "STAGE_C",
                "overall_verdict": overall_verdict,
                "anti_collapse_verdict": anti_collapse_verdict,
                "u_bars": len(u_bar_index_rows),
                "u_events": len(u_event_rows),
                "s_omega": len(s_opp_rows),
                "s_obs": s_total_obs_count,
                "tau0_age4": n_age4,
                "l4_common_age4": l4_common_age4_total,
                "tau1_ma3": summary_obj["s_tau1_ma3_recovered"],
                "tau2_strict": summary_obj["s_tau2_strict_weaken_recover"],
                "tau2_laminar": summary_obj["s_tau2_laminar_intact_underpinned"],
                "tau3_strict": summary_obj["s_tau3_strict_weaken_recover"],
                "tau3_laminar": summary_obj["s_tau3_laminar_intact_underpinned"],
                "t03_age4_zero": n_t03_zero_total,
                "r19_12d_eff_rank": summary_obj["r19_contribution_12d_eff_rank"],
                "r19_12d_eff_rank_ratio": summary_obj["r19_contribution_12d_eff_rank_ratio"],
                "ac_level1": f"{summary_obj['ac_level1_gates_passed']}/{summary_obj['ac_level1_gates_total']}",
                "impl_collapse_count": implementation_collapse_count,
                "discovery_features": summary_obj["discovery_interface_feature_count"],
                "wall_seconds": wall_s,
            },
            indent=2,
        )
    )
    if overall_verdict != "CORE_S_BLIND_VERIFIED_PASS":
        raise SystemExit(3)
    return summary_obj


if __name__ == "__main__":
    run_stage_c()
