"""Pure-stdlib causal L-Stage2 wave / pullback / separation FSM and 4-layer deduplication (§5, §8).

Implements:
- Exact §5.4 7-step deterministic same-bar state transition priority.
- Exact §5.3 5-level support/separation taxonomy & lower-wick piercing flags.
- Layer 1 (observation_trace), Layer 2 (wave_index), Layer 3 (subopportunity_index),
  Layer 4A (l4_common_age4 with shared per-symbol H8 cooldown and ZERO age-5 carryover +
  l1_equal_weight with w_ij = 1/|E_j|), and Layer 4B (arm_replay_index).
- Zero dependence on ME or L3/L4 columns for candidate identity (verified by Unit Test E).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    COMMON_ANCHOR_AGE,
    PRIMARY_HORIZON,
    PULLBACK_MAX_BARS,
    PUSH_WINDOW,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
)
from .l2_features import compute_all_67_features_at_bar
from .l2_kinematics import (
    SegmentBaseSeries,
    compute_o_ab,
    compute_z_vector,
    eval_a_price_push,
    eval_b_fan_and_separation,
)


def classify_support_state_5(
    *,
    base: SegmentBaseSeries,
    s: int,
    p: int,
    t: int,
    l_pb_dir_int: int,
    b_eval_t: Dict[str, Any],
) -> Tuple[str, bool, bool]:
    """Classify 5-level support/separation state (§5.3) and wick-pierce flags (100% mirror-invariant)."""
    if b_eval_t["sep_deep"]:
        return "DEEP_SEPARATED", False, False
    if b_eval_t["sep_core"]:
        return "CORE_SEPARATED", False, False

    s20_p = base.ma_sums[20][p]
    s35_p = base.ma_sums[35][p]
    s20_t = base.ma_sums[20][t]
    s35_t = base.ma_sums[35][t]
    assert s20_p is not None and s35_p is not None and s20_t is not None and s35_t is not None

    lt_star = base.l_int[t] if s == 1 else -base.h_int[t]
    pt_dir = s * base.c_int[t]

    # Exact integer comparisons:
    # L_pb < B35 <=> 35 * L_pb_dir_int < s * s35_p
    # L_pb <= B20 <=> 20 * L_pb_dir_int <= s * s20_p
    # L_t* < M35(t) <=> 35 * lt_star < s * s35_t
    # L_t* <= M20(t) <=> 20 * lt_star <= s * s20_t
    below_b35 = (35 * l_pb_dir_int) < (s * s35_p)
    below_m35_t = (35 * lt_star) < (s * s35_t)
    touch_b20 = (20 * l_pb_dir_int) <= (s * s20_p)
    touch_m20_t = (20 * lt_star) <= (s * s20_t)

    wick_pierce_ma20 = ((20 * lt_star) < (s * s20_t)) and ((20 * pt_dir) >= (s * s20_t))
    wick_pierce_ma35 = ((35 * lt_star) < (s * s35_t)) and ((35 * pt_dir) >= (s * s35_t))

    if (not b_eval_t["v20_pos"]) or (not b_eval_t["v35_pos"]) or below_b35 or below_m35_t:
        return "CORE_WEAKENING", wick_pierce_ma20, wick_pierce_ma35
    if touch_b20 or touch_m20_t:
        return "CORE_TOUCH", wick_pierce_ma20, wick_pierce_ma35
    return "SURFACE_ONLY", wick_pierce_ma20, wick_pierce_ma35


@dataclass
class SegmentFSMOutput:
    observations: List[Dict[str, Any]]
    feature_rows: List[Dict[str, Any]]
    waves: List[Dict[str, Any]]
    subopportunities: List[Dict[str, Any]]
    ab_4cell_active_dir_counts: Dict[str, int]
    total_b_confirmed_waves_including_no_pb: int


def run_segment_l2_fsm(
    *,
    source_snapshot: str,
    symbol: str,
    contract_id: str,
    segment_id: str,
    d10_segment_seq: int,
    base: SegmentBaseSeries,
    open_ts: Sequence[int],
    close_ts: Sequence[int],
    available_at: Sequence[int],
    is_active_main: Sequence[bool],
    bar_years: Sequence[int],
    bar_folds: Sequence[str],
    symbol_decision_bar_idx_by_pos: Sequence[Optional[int]],
) -> SegmentFSMOutput:
    """Run causal L-Stage2 FSM over one segment (OWN_PRE_MAIN + ACTIVE_MAIN only; zero POST_MAIN).

    Processes LONG (+1) and SHORT (-1) independently with exact mirror symmetry.
    """
    n = base.n
    observations: List[Dict[str, Any]] = []
    feature_rows: List[Dict[str, Any]] = []
    waves: List[Dict[str, Any]] = []
    subopportunities: List[Dict[str, Any]] = []
    ab_counts: Dict[str, int] = {
        "A_TRUE_B_TRUE": 0,
        "A_TRUE_B_FALSE": 0,
        "A_FALSE_B_TRUE": 0,
        "A_FALSE_B_FALSE": 0,
        "A_OR_B_UNKNOWN": 0,
    }
    total_b_waves_all = 0

    for s, dir_str in ((1, "LONG"), (-1, "SHORT")):
        z_series: List[Optional[Tuple[float, ...]]] = [compute_z_vector(base, i, s) for i in range(n)]
        b_evals: List[Dict[str, Any]] = [eval_b_fan_and_separation(base, i, s) for i in range(n)]
        a_states: List[str] = [eval_a_price_push(base, i, s)[0] for i in range(n)]

        # 4-cell A x B cross-tab on all ACTIVE_MAIN bars (bar x direction)
        for i in range(n):
            if not is_active_main[i]:
                continue
            be = b_evals[i]
            ast = a_states[i]
            if (not be["valid"]) or ast == "UNKNOWN":
                ab_counts["A_OR_B_UNKNOWN"] += 1
            elif ast == "TRUE" and be["b_fan_ok"]:
                ab_counts["A_TRUE_B_TRUE"] += 1
            elif ast == "TRUE" and (not be["b_fan_ok"]):
                ab_counts["A_TRUE_B_FALSE"] += 1
            elif ast == "FALSE" and be["b_fan_ok"]:
                ab_counts["A_FALSE_B_TRUE"] += 1
            else:
                ab_counts["A_FALSE_B_FALSE"] += 1

        # Causal FSM state variables
        state = "IDLE"  # IDLE | WAVE_ARMED | IN_PULLBACK | TIMEOUT_WAIT_REARM
        cur_wave: Optional[Dict[str, Any]] = None
        cur_sub: Optional[Dict[str, Any]] = None
        pb_p: int = -1
        pb_s0: int = -1
        pb_ref_close_dir: int = 0
        pb_l_min_dir: int = 0

        def _finalize_subopp(end_reason: str) -> None:
            nonlocal cur_sub
            if cur_sub is None:
                return
            cur_sub["end_reason"] = end_reason
            if not cur_sub["reached_age4"]:
                if end_reason == "REARMED":
                    cur_sub["l4_common_status"] = "REJECT_PRE_AGE4_REARMED"
                elif end_reason.startswith("WAVE_SEP") or end_reason == "GAP_BREAK":
                    cur_sub["l4_common_status"] = "REJECT_PRE_AGE4_SEPARATED"
                else:
                    cur_sub["l4_common_status"] = "REJECT_PRE_AGE4_SEGMENT_END"
            subopportunities.append(cur_sub)
            cur_sub = None

        def _close_wave(end_bar_idx: int, reason: str) -> None:
            nonlocal state, cur_wave
            if cur_sub is not None:
                _finalize_subopp(f"WAVE_{reason}" if reason.startswith("SEP") else reason)
            if cur_wave is not None:
                cur_wave["wave_end_bar_idx"] = int(end_bar_idx)
                cur_wave["wave_end_close_ts"] = int(close_ts[end_bar_idx])
                cur_wave["termination_reason"] = reason
                if cur_wave["n_observations"] > 0:
                    cur_wave["spans_multiple_folds"] = len(cur_wave["_folds_seen"]) > 1
                    waves.append(cur_wave)
                cur_wave = None
            state = "IDLE"

        for i in range(n):
            # Priority 1: Segment / clock / validity / gap_break check
            be = b_evals[i]
            if base.gap_break[i] or (not base.valid_ohlc[i]) or (not be["valid"]):
                if state != "IDLE":
                    _close_wave(i, "GAP_BREAK" if base.gap_break[i] else "DATA_INVALID")
                continue

            # Priority 2: SEP_CORE / SEP_DEEP check on active wave
            if state != "IDLE":
                if be["sep_core"] or be["sep_deep"]:
                    if be["sep_core"] and be["sep_deep"]:
                        sep_rsn = "SEP_BOTH"
                    elif be["sep_deep"]:
                        sep_rsn = "SEP_DEEP"
                    else:
                        sep_rsn = "SEP_CORE"
                    _close_wave(i, sep_rsn)
                    # Note: cannot simultaneously confirm B on a separated bar
                    continue

            # State transitions when wave is IDLE
            if state == "IDLE":
                if be["b_fan_ok"]:
                    total_b_waves_all += 1
                    first_bar_id = f"seg{d10_segment_seq:03d}_b{i:06d}"
                    wkey = f"{source_snapshot}::{symbol}::{contract_id}::{dir_str}::{first_bar_id}"
                    cur_wave = {
                        "causal_wave_key": wkey,
                        "source_snapshot": source_snapshot,
                        "symbol": symbol,
                        "contract_id": contract_id,
                        "segment_id": segment_id,
                        "d10_segment_seq": int(d10_segment_seq),
                        "direction": dir_str,
                        "direction_sign": int(s),
                        "first_confirmed_push_bar_idx": int(i),
                        "first_confirmed_push_bar_id": first_bar_id,
                        "first_confirmed_open_ts": int(open_ts[i]),
                        "first_confirmed_close_ts": int(close_ts[i]),
                        "first_confirmed_year": int(bar_years[i]),
                        "first_confirmed_fold": str(bar_folds[i]),
                        "first_obs_close_ts": -1,
                        "first_obs_fold": "",
                        "last_obs_close_ts": -1,
                        "last_obs_fold": "",
                        "spans_multiple_folds": False,
                        "wave_end_bar_idx": -1,
                        "wave_end_close_ts": -1,
                        "termination_reason": "",
                        "n_subopportunities": 0,
                        "n_observations": 0,
                        "n_valid_observations": 0,
                        "n_l4_common_age4": 0,
                        "_folds_seen": {str(bar_folds[i])},
                    }
                    state = "WAVE_ARMED"
                continue

            # If waiting for rearm after age==8 timeout (§5.4 step 7)
            if state == "TIMEOUT_WAIT_REARM":
                if (s * base.c_int[i]) > pb_ref_close_dir:
                    state = "WAVE_ARMED"
                continue

            # If WAVE_ARMED, check whether a new pullback starts on ACTIVE_MAIN bar i (§5.1)
            if state == "WAVE_ARMED":
                assert cur_wave is not None
                if is_active_main[i] and i > 0 and (s * (base.c_int[i] - base.c_int[i - 1])) < 0:
                    # Open pullback observation and freeze push snapshot at p = i - 1
                    pb_p = i - 1
                    pb_s0 = i
                    pb_ref_close_dir = s * base.c_int[pb_p]
                    pb_l_min_dir = base.l_int[i] if s == 1 else -base.h_int[i]

                    cur_wave["n_subopportunities"] += 1
                    pb_seq = int(cur_wave["n_subopportunities"])
                    sub_id = f"{cur_wave['causal_wave_key']}::pb{pb_seq:03d}"

                    # Compute W=8 push profile over [p-7, p]
                    w_start = max(0, pb_p - (PUSH_WINDOW - 1))
                    w_indices = list(range(w_start, pb_p + 1))
                    f_vals = [float(b_evals[j]["fan_score_f"]) for j in w_indices]
                    b_ok_vals = [1.0 if b_evals[j]["b_fan_ok"] else 0.0 for j in w_indices]
                    o20_vals = [v for v in (compute_o_ab(base, j, 20, 35, s) for j in w_indices) if v is not None]
                    o50_vals = [v for v in (compute_o_ab(base, j, 50, 60, s) for j in w_indices) if v is not None]

                    cur_sub = {
                        "subopportunity_id": sub_id,
                        "causal_wave_key": cur_wave["causal_wave_key"],
                        "pullback_seq": pb_seq,
                        "symbol": symbol,
                        "contract_id": contract_id,
                        "segment_id": segment_id,
                        "d10_segment_seq": int(d10_segment_seq),
                        "direction": dir_str,
                        "direction_sign": int(s),
                        "push_start_bar_idx": int(pb_p - (PUSH_WINDOW - 1)),
                        "push_end_bar_idx": int(pb_p),
                        "pullback_start_bar_idx": int(pb_s0),
                        "s0_close_ts": int(close_ts[i]),
                        "s0_year": int(bar_years[i]),
                        "s0_fold": str(bar_folds[i]),
                        "push_fan_score_mean_w8": sum(f_vals) / float(len(f_vals)) if f_vals else None,
                        "push_b_fan_ok_share_w8": sum(b_ok_vals) / float(len(b_ok_vals)) if b_ok_vals else None,
                        "push_o20_35_mean_w8": sum(o20_vals) / float(len(o20_vals)) if o20_vals else None,
                        "push_o50_60_mean_w8": sum(o50_vals) / float(len(o50_vals)) if o50_vals else None,
                        "a_price_push_at_p": a_states[pb_p],
                        "n_obs_bars": 0,
                        "n_valid_obs_bars": 0,
                        "max_age_reached": 0,
                        "end_reason": "",
                        "reached_age4": False,
                        "l4_common_status": "PENDING",
                        "l4_common_sample_id": "",
                    }
                    state = "IN_PULLBACK"
                else:
                    continue

            # Now state == "IN_PULLBACK" (includes bar i == s0 on the bar pullback opened!)
            assert cur_wave is not None and cur_sub is not None
            if not is_active_main[i]:
                # Active segment ended (should not happen since POST_MAIN excluded, defensive guard)
                _close_wave(i, "SEGMENT_END")
                continue

            # Priority 3: Compute pullback age (1..8) and update L_pb(t)
            age = i - pb_s0 + 1
            li_dir = base.l_int[i] if s == 1 else -base.h_int[i]
            if li_dir < pb_l_min_dir:
                pb_l_min_dir = li_dir

            # Priority 4: Compute blind features & emit Layer-1 observation record
            sup_state, wick_20, wick_35 = classify_support_state_5(
                base=base, s=s, p=pb_p, t=i, l_pb_dir_int=pb_l_min_dir, b_eval_t=be
            )
            feat_res = compute_all_67_features_at_bar(
                base=base,
                z_series=z_series,
                s=s,
                p=pb_p,
                s0=pb_s0,
                t=i,
                l_pb_dir_int=pb_l_min_dir,
            )
            sym_dec_idx = symbol_decision_bar_idx_by_pos[i]
            assert sym_dec_idx is not None

            sample_id = f"{cur_sub['subopportunity_id']}::age{age:02d}::bar{i:06d}"
            recovered_on_bar = (s * base.c_int[i]) > pb_ref_close_dir
            timeout_on_bar = (age == PULLBACK_MAX_BARS) and (not recovered_on_bar)

            obs_row: Dict[str, Any] = {
                "sample_id": sample_id,
                "causal_wave_key": cur_wave["causal_wave_key"],
                "subopportunity_id": cur_sub["subopportunity_id"],
                "pullback_seq": cur_sub["pullback_seq"],
                "symbol": symbol,
                "contract_id": contract_id,
                "segment_id": segment_id,
                "d10_segment_seq": int(d10_segment_seq),
                "direction": dir_str,
                "direction_sign": int(s),
                "bar_idx_in_segment": int(i),
                "symbol_decision_bar_idx": int(sym_dec_idx),
                "open_ts": int(open_ts[i]),
                "close_ts": int(close_ts[i]),
                "available_at": int(available_at[i]),
                "year": int(bar_years[i]),
                "fold": str(bar_folds[i]),
                "push_start_bar_idx": int(pb_p - (PUSH_WINDOW - 1)),
                "push_end_bar_idx": int(pb_p),
                "pullback_start_bar_idx": int(pb_s0),
                "pullback_age": int(age),
                "support_state": sup_state,
                "wick_pierce_ma20": bool(wick_20),
                "wick_pierce_ma35": bool(wick_35),
                "recovered_push_close_on_bar": bool(recovered_on_bar),
                "timeout_on_bar": bool(timeout_on_bar),
                "a_price_push_at_p": str(cur_sub["a_price_push_at_p"]),
                "all_core_features_valid": bool(feat_res["all_core_features_valid"]),
                "missing_core_feature_reason": str(feat_res["missing_core_feature_reason"]),
                "pi_core_small_denom": bool(feat_res["pi_core_small_denom"]),
                "pi_fan_small_denom": bool(feat_res["pi_fan_small_denom"]),
                "order_perm_status": str(feat_res["order_perm_status"]),
                "l4_common_age4_eligible": False,
                "l4_common_age4_status": "NOT_AGE4" if age != COMMON_ANCHOR_AGE else "PENDING_AGE4",
            }
            observations.append(obs_row)

            f_row: Dict[str, Any] = {
                "sample_id": sample_id,
                "symbol": symbol,
                "close_ts": int(close_ts[i]),
                "fold": str(bar_folds[i]),
                "pullback_age_int": int(age),
                "all_core_features_valid": bool(feat_res["all_core_features_valid"]),
                "order_perm_status": str(feat_res["order_perm_status"]),
            }
            f_row.update(feat_res["features"])
            feature_rows.append(f_row)

            # Update wave & subopportunity counters
            cur_sub["n_obs_bars"] += 1
            if feat_res["all_core_features_valid"]:
                cur_sub["n_valid_obs_bars"] += 1
                cur_wave["n_valid_observations"] += 1
            cur_sub["max_age_reached"] = age
            if age == COMMON_ANCHOR_AGE:
                cur_sub["reached_age4"] = True
                cur_sub["l4_common_sample_id"] = sample_id

            if cur_wave["n_observations"] == 0:
                cur_wave["first_obs_close_ts"] = int(close_ts[i])
                cur_wave["first_obs_fold"] = str(bar_folds[i])
            cur_wave["last_obs_close_ts"] = int(close_ts[i])
            cur_wave["last_obs_fold"] = str(bar_folds[i])
            cur_wave["n_observations"] += 1
            cur_wave["_folds_seen"].add(str(bar_folds[i]))

            # Priority 6: Check recovery P_t > P_p (same bar completed steps 4-5, then REARMED)
            if recovered_on_bar:
                _finalize_subopp("REARMED")
                state = "WAVE_ARMED"
            # Priority 7: Age == 8 unrecovered -> OBSERVE_TIMEOUT, wait for rearm before new subopp
            elif timeout_on_bar:
                _finalize_subopp("OBSERVE_TIMEOUT")
                state = "TIMEOUT_WAIT_REARM"

        # End of segment: close any open wave cleanly
        if state != "IDLE":
            _close_wave(n - 1, "SEGMENT_END")

    return SegmentFSMOutput(
        observations=observations,
        feature_rows=feature_rows,
        waves=waves,
        subopportunities=subopportunities,
        ab_4cell_active_dir_counts=ab_counts,
        total_b_confirmed_waves_including_no_pb=total_b_waves_all,
    )


def apply_l4_common_age4_and_l1_weights(
    *,
    observations: List[Dict[str, Any]],
    feature_rows_by_id: Dict[str, Dict[str, Any]],
    waves_by_key: Dict[str, Dict[str, Any]],
    subopps_by_id: Dict[str, Dict[str, Any]],
    maturity_by_sym_ts: Dict[Tuple[str, int], Dict[str, Any]],
) -> Dict[str, Any]:
    """Apply Layer 4A L4_COMMON_AGE4 H8 shared cooldown (ZERO age-5 carryover) and L1_SUBOPP_EQUAL_WEIGHT (§8.4)."""
    # Group age==4 observations chronologically per symbol (long + short shared cooldown clock!)
    age4_obs_by_sym: Dict[str, List[Dict[str, Any]]] = {}
    for obs in observations:
        if obs["pullback_age"] == COMMON_ANCHOR_AGE:
            age4_obs_by_sym.setdefault(obs["symbol"], []).append(obs)

    l4_accepted_obs: List[Dict[str, Any]] = []
    for sym, sym_obs in sorted(age4_obs_by_sym.items()):
        sym_obs.sort(key=lambda r: (int(r["symbol_decision_bar_idx"]), int(r["close_ts"]), r["sample_id"]))
        last_accepted_idx: Optional[int] = None
        for obs in sym_obs:
            sub = subopps_by_id[obs["subopportunity_id"]]
            if not obs["all_core_features_valid"]:
                obs["l4_common_age4_eligible"] = False
                obs["l4_common_age4_status"] = "REJECT_AGE4_MISSING_CORE_FEATURE"
                sub["l4_common_status"] = "REJECT_AGE4_MISSING_CORE_FEATURE"
                continue
            cur_idx = int(obs["symbol_decision_bar_idx"])
            if last_accepted_idx is not None and cur_idx < last_accepted_idx + PRIMARY_HORIZON:
                obs["l4_common_age4_eligible"] = False
                obs["l4_common_age4_status"] = "COMMON_COOLDOWN_REJECT"
                sub["l4_common_status"] = "COMMON_COOLDOWN_REJECT"
                continue
            obs["l4_common_age4_eligible"] = True
            obs["l4_common_age4_status"] = "ACCEPTED_L4_COMMON_AGE4"
            sub["l4_common_status"] = "ACCEPTED_L4_COMMON_AGE4"
            last_accepted_idx = cur_idx
            l4_accepted_obs.append(obs)

    # Count accepted L4 events per wave for wave_equal_weight
    l4_count_by_wave: Dict[str, int] = {}
    for obs in l4_accepted_obs:
        wk = obs["causal_wave_key"]
        l4_count_by_wave[wk] = l4_count_by_wave.get(wk, 0) + 1
    for wk, cnt in l4_count_by_wave.items():
        waves_by_key[wk]["n_l4_common_age4"] = cnt

    # Build l4_common_age4 table rows
    l4_rows: List[Dict[str, Any]] = []
    for obs in l4_accepted_obs:
        sid = obs["sample_id"]
        frow = feature_rows_by_id[sid]
        mat = maturity_by_sym_ts[(obs["symbol"], int(obs["close_ts"]))]
        l2_01_active = any(abs(float(frow[c])) > 1e-12 for c in SLOT_L2_01_COLUMNS)
        l2_02_active = any(abs(float(frow[c])) > 1e-12 for c in SLOT_L2_02_COLUMNS)
        n_w = l4_count_by_wave[obs["causal_wave_key"]]
        l4_rows.append(
            {
                "sample_id": sid,
                "causal_wave_key": obs["causal_wave_key"],
                "subopportunity_id": obs["subopportunity_id"],
                "symbol": obs["symbol"],
                "contract_id": obs["contract_id"],
                "segment_id": obs["segment_id"],
                "d10_segment_seq": int(obs["d10_segment_seq"]),
                "direction": obs["direction"],
                "direction_sign": int(obs["direction_sign"]),
                "bar_idx_in_segment": int(obs["bar_idx_in_segment"]),
                "symbol_decision_bar_idx": int(obs["symbol_decision_bar_idx"]),
                "open_ts": int(obs["open_ts"]),
                "close_ts": int(obs["close_ts"]),
                "available_at": int(obs["available_at"]),
                "year": int(obs["year"]),
                "fold": obs["fold"],
                "pullback_age": int(obs["pullback_age"]),
                "weight_uniform": 1.0,
                "weight_wave_equal": 1.0 / float(n_w),
                "m0_valid": True,
                "m1_unordered_valid": True,
                "m1_l2_01_valid": True,
                "m1_l2_02_valid": True,
                "l2_01_order_active": bool(l2_01_active),
                "l2_02_order_active": bool(l2_02_active),
                "h4_same_contract_ok": bool(mat["h4_same_contract_ok"]),
                "h8_same_contract_ok": bool(mat["h8_same_contract_ok"]),
                "h12_same_contract_ok": bool(mat["h12_same_contract_ok"]),
                "h16_same_contract_ok": bool(mat["h16_same_contract_ok"]),
                "h20_same_contract_ok": bool(mat["h20_same_contract_ok"]),
                "h4_dom_window_ok": bool(mat["h4_dom_window_ok"]),
                "h8_dom_window_ok": bool(mat["h8_dom_window_ok"]),
                "h12_dom_window_ok": bool(mat["h12_dom_window_ok"]),
                "h16_dom_window_ok": bool(mat["h16_dom_window_ok"]),
                "h20_dom_window_ok": bool(mat["h20_dom_window_ok"]),
            }
        )

    # Build L1_SUBOPP_EQUAL_WEIGHT and Layer 4B arm_replay_index over all core-valid observations
    valid_obs_per_sub: Dict[str, int] = {}
    for obs in observations:
        if obs["all_core_features_valid"]:
            sub_id = obs["subopportunity_id"]
            valid_obs_per_sub[sub_id] = valid_obs_per_sub.get(sub_id, 0) + 1

    l1_rows: List[Dict[str, Any]] = []
    arm_rows: List[Dict[str, Any]] = []
    for obs in observations:
        if not obs["all_core_features_valid"]:
            continue
        sid = obs["sample_id"]
        sub_id = obs["subopportunity_id"]
        cnt_sub = valid_obs_per_sub[sub_id]
        mat = maturity_by_sym_ts[(obs["symbol"], int(obs["close_ts"]))]
        l1_rows.append(
            {
                "sample_id": sid,
                "causal_wave_key": obs["causal_wave_key"],
                "subopportunity_id": sub_id,
                "symbol": obs["symbol"],
                "contract_id": obs["contract_id"],
                "segment_id": obs["segment_id"],
                "direction": obs["direction"],
                "direction_sign": int(obs["direction_sign"]),
                "symbol_decision_bar_idx": int(obs["symbol_decision_bar_idx"]),
                "close_ts": int(obs["close_ts"]),
                "year": int(obs["year"]),
                "fold": obs["fold"],
                "pullback_age": int(obs["pullback_age"]),
                "subopp_valid_endpoint_count": int(cnt_sub),
                "subopp_equal_weight": 1.0 / float(cnt_sub),
                "m0_valid": True,
                "m1_unordered_valid": True,
                "m1_l2_01_valid": True,
                "m1_l2_02_valid": True,
                "h8_same_contract_ok": bool(mat["h8_same_contract_ok"]),
                "h12_same_contract_ok": bool(mat["h12_same_contract_ok"]),
                "h8_dom_window_ok": bool(mat["h8_dom_window_ok"]),
                "h12_dom_window_ok": bool(mat["h12_dom_window_ok"]),
            }
        )
        arm_rows.append(
            {
                "sample_id": sid,
                "causal_wave_key": obs["causal_wave_key"],
                "subopportunity_id": sub_id,
                "symbol": obs["symbol"],
                "contract_id": obs["contract_id"],
                "segment_id": obs["segment_id"],
                "direction": obs["direction"],
                "direction_sign": int(obs["direction_sign"]),
                "bar_idx_in_segment": int(obs["bar_idx_in_segment"]),
                "symbol_decision_bar_idx": int(obs["symbol_decision_bar_idx"]),
                "open_ts": int(obs["open_ts"]),
                "close_ts": int(obs["close_ts"]),
                "available_at": int(obs["available_at"]),
                "year": int(obs["year"]),
                "fold": obs["fold"],
                "pullback_age": int(obs["pullback_age"]),
                "in_l4_common_age4": bool(obs["l4_common_age4_eligible"]),
                "h4_same_contract_ok": bool(mat["h4_same_contract_ok"]),
                "h8_same_contract_ok": bool(mat["h8_same_contract_ok"]),
                "h12_same_contract_ok": bool(mat["h12_same_contract_ok"]),
                "h16_same_contract_ok": bool(mat["h16_same_contract_ok"]),
                "h20_same_contract_ok": bool(mat["h20_same_contract_ok"]),
                "h8_dom_window_ok": bool(mat["h8_dom_window_ok"]),
                "h12_dom_window_ok": bool(mat["h12_dom_window_ok"]),
            }
        )

    return {
        "l4_common_age4_rows": l4_rows,
        "l1_equal_weight_rows": l1_rows,
        "arm_replay_index_rows": arm_rows,
        "valid_subopportunities_count": len(valid_obs_per_sub),
    }
