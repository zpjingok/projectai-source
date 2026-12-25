"""Third Gate (§8.3 Independent Real-Market Benchmark) & Fourth Gate (§8.4 False-ID & Random-Path Control)."""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
import pandas as pd

from config import (
    BENCH_AMP_TIERS,
    BENCH_WINDOWS,
    RANDOM_CONTROL_SEEDS,
    RECALL_ADV_RET_MIN,
    RECALL_COV_MIN,
    RECALL_IOU_MIN,
    RECALL_TARGET_RATE,
    SCALE_NAMES,
    SCALES,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
)
from data_intake import ContinuousRun, compute_exact_atr60_raw_int
from w1_dc import RawWave, extract_dc_waves_exact


def extract_window_max_moves_exact(
    c_int: np.ndarray,
    atr60: np.ndarray,
    tick_size: float,
    direction: int,
    window: int,
    min_amp_atr: float = 4.0,
) -> Dict[Tuple[int, int], Tuple[int, float]]:
    """Pure-price independent benchmark (§8.3): M+ = max_{i<j}(C_j - C_i), M- = max_{i<j}(C_i - C_j).

    Frozen tie-break rule inside each length-W window [t0, t0+W-1]:
      - latest j attaining max raw directional advance
      - latest i < j attaining the preceding minimum directional close
    Normalized strictly by causal start V_i = atr60[i].
    Returns unique (i, j) -> (raw_adv_ticks, amp_atr) for all moves with amp_atr >= min_amp_atr.
    """
    n = len(c_int)
    if n < 2:
        return {}
    w = min(window, n)
    x = (direction * c_int).astype(np.int64)
    n_win = n - w + 1
    found: Dict[Tuple[int, int], Tuple[int, float]] = {}

    chunk = 4096
    for t_start in range(0, n_win, chunk):
        t_end = min(n_win, t_start + chunk)
        sub_x = x[t_start : t_end + w - 1]
        sub_atr = atr60[t_start : t_end + w - 1]
        win_x = sliding_window_view(sub_x, w)
        win_atr = sliding_window_view(sub_atr, w)

        run_min = np.minimum.accumulate(win_x, axis=1)
        adv = win_x - run_min  # int64 ticks
        max_adv = np.max(adv, axis=1)
        min_atr_win = np.min(win_atr, axis=1)

        # Exact lossless upper-bound filter: max_adv * tick_size / min_atr_win >= min_amp_atr
        cand_rows = np.flatnonzero((max_adv > 0) & ((max_adv.astype(np.float64) * tick_size) >= (min_amp_atr - 1e-12) * min_atr_win))
        if len(cand_rows) == 0:
            continue

        for r in cand_rows:
            row_adv = adv[r]
            m_val = int(max_adv[r])
            # Frozen tie-break: latest j achieving exact max_adv
            j_rel = w - 1 - int(np.argmax(row_adv[::-1]))
            min_target = int(win_x[r, j_rel]) - m_val
            # Frozen tie-break: latest i < j_rel achieving exact min_target
            prefix = win_x[r, :j_rel]
            i_rel = j_rel - 1 - int(np.argmax((prefix == min_target)[::-1]))
            gi = int(t_start + r + i_rel)
            gj = int(t_start + r + j_rel)
            key = (gi, gj)
            if key in found:
                continue
            amp = (float(m_val) * tick_size) / float(atr60[gi])
            if amp >= min_amp_atr:
                found[key] = (m_val, amp)
    return found


def deduplicate_benchmark_candidates(
    candidates: List[Tuple[int, int, int, float, int]],
    overlap_thr: float = 0.50,
) -> List[Tuple[int, int, int, float, int]]:
    """Deterministic greedy dedup of same-direction overlapping events.

    Each tuple is (i, j, raw_adv_ticks, amp_atr, min_window).
    Sorted deterministically by (-raw_adv_ticks, -amp_atr, i, j).
    """
    if not candidates:
        return []
    ordered = sorted(candidates, key=lambda x: (-x[2], -x[3], x[0], x[1]))
    kept: List[Tuple[int, int, int, float, int]] = []
    for cand in ordered:
        ci, cj = cand[0], cand[1]
        c_len = cj - ci
        dup = False
        for ki, kj, _, _, _ in kept:
            inter = min(cj, kj) - max(ci, ki)
            if inter > 0:
                if float(inter) / float(min(c_len, kj - ki)) >= overlap_thr:
                    dup = True
                    break
        if not dup:
            kept.append(cand)
    kept.sort(key=lambda x: (x[0], x[1]))
    return kept


def build_independent_reference_moves(
    tf_runs: Dict[str, List[ContinuousRun]],
) -> pd.DataFrame:
    """Build §8.3 pure-price independent benchmark moves (>=4, >=8, >=16 ATR) across all 4 TFs."""
    rows: List[Dict] = []
    ev_counter = 0

    for tf in TIMEFRAMES:
        for run in tf_runs[tf]:
            n = len(run.c_int)
            c_f = run.c_int.astype(np.float64) * run.tick_size
            atr = run.atr60_raw
            for direction in (1, -1):
                # Gather unique (i, j) across all 6 frozen windows
                pair_best: Dict[Tuple[int, int], Tuple[int, float, int]] = {}
                for w in BENCH_WINDOWS:
                    w_found = extract_window_max_moves_exact(
                        run.c_int, atr, run.tick_size, direction, w, min_amp_atr=4.0
                    )
                    for (gi, gj), (raw_t, amp) in w_found.items():
                        if (gi, gj) not in pair_best:
                            pair_best[(gi, gj)] = (raw_t, amp, w)
                        else:
                            # Keep smallest window capturing (gi, gj)
                            prev_raw, prev_amp, prev_w = pair_best[(gi, gj)]
                            if w < prev_w:
                                pair_best[(gi, gj)] = (raw_t, amp, w)

                all_cands_4 = [(gi, gj, raw_t, amp, mw) for (gi, gj), (raw_t, amp, mw) in pair_best.items()]
                dedup_4 = deduplicate_benchmark_candidates(all_cands_4, overlap_thr=0.50)

                # Also independently deduplicate >=8 and >=16 subsets so a >=16 move is never suppressed by a wider 4..7 move
                cands_8 = [c for c in all_cands_4 if c[3] >= 8.0]
                dedup_8 = deduplicate_benchmark_candidates(cands_8, overlap_thr=0.50)
                cands_16 = [c for c in all_cands_4 if c[3] >= 16.0]
                dedup_16 = deduplicate_benchmark_candidates(cands_16, overlap_thr=0.50)

                set_8 = {(c[0], c[1]) for c in dedup_8}
                set_16 = {(c[0], c[1]) for c in dedup_16}
                merged_map: Dict[Tuple[int, int], Tuple[int, int, int, float, int, bool, bool, bool]] = {}
                for c in dedup_4:
                    k = (c[0], c[1])
                    merged_map[k] = (*c, True, k in set_8, k in set_16)
                for c in dedup_8:
                    k = (c[0], c[1])
                    if k not in merged_map:
                        merged_map[k] = (*c, False, True, k in set_16)
                for c in dedup_16:
                    k = (c[0], c[1])
                    if k not in merged_map:
                        merged_map[k] = (*c, False, False, True)

                x_full = float(direction) * c_f
                for (gi, gj), (_, _, raw_t, amp, min_w, in_d4, in_d8, in_d16) in sorted(merged_map.items()):
                    # Pure-price boundary confirmation availability (independent of W1 state machine!)
                    # Left pre-history: max prior drop into gi in [0..gi] normalized by atr[0..gi]
                    if gi > 0:
                        left_peak = float(np.max(x_full[:gi]))
                        left_move_atr = max(0.0, left_peak - x_full[gi]) / float(atr[gi])
                    else:
                        left_move_atr = 0.0
                    # Right reversal after gj inside same run (before run end / CUTOFF_TS)
                    if gj < n - 1:
                        right_trough = float(np.min(x_full[gj + 1 :]))
                        right_rev_atr = max(0.0, x_full[gj] - right_trough) / float(atr[gj])
                    else:
                        right_rev_atr = 0.0

                    # Confirmable non-censored definition: has left history >= 1.0 ATR and right reversal >= 2.0 ATR inside run
                    has_left_1 = left_move_atr >= 1.0
                    has_right_1 = right_rev_atr >= 1.0
                    has_right_2 = right_rev_atr >= 2.0
                    has_right_4 = right_rev_atr >= 4.0
                    is_confirmable_non_censored = bool(has_left_1 and has_right_2)

                    # Internal drawdown of the benchmark move itself
                    x_sub = x_full[gi : gj + 1]
                    mdd_b = float(np.max(np.maximum.accumulate(x_sub) - x_sub)) / float(atr[gi])
                    path_b = float(np.sum(np.abs(np.diff(c_f[gi : gj + 1]))))
                    er_b = abs(float(c_f[gj] - c_f[gi])) / path_b if path_b > 0.0 else float("nan")

                    ev_counter += 1
                    rows.append({
                        "bench_id": f"BM|{tf}|{ev_counter:07d}",
                        "tf": tf,
                        "symbol": run.symbol,
                        "contract_id": run.contract_id,
                        "segment_id": run.segment_id,
                        "run_id": run.run_id,
                        "direction": direction,
                        "start_bar": gi,
                        "end_bar": gj,
                        "duration_bars": gj - gi,
                        "start_ts": int(run.close_ts[gi]),
                        "end_ts": int(run.close_ts[gj]),
                        "raw_adv_ticks": int(raw_t),
                        "amplitude_atr": float(amp),
                        "max_dd_atr": mdd_b,
                        "dd_ratio": mdd_b / float(amp),
                        "efficiency_ratio": er_b,
                        "min_window_bars": int(min_w),
                        "in_dedup_ge4": bool(in_d4),
                        "in_dedup_ge8": bool(in_d8),
                        "in_dedup_ge16": bool(in_d16),
                        "left_move_atr": left_move_atr,
                        "right_rev_atr": right_rev_atr,
                        "has_left_1atr": has_left_1,
                        "has_right_1atr": has_right_1,
                        "has_right_2atr": has_right_2,
                        "has_right_4atr": has_right_4,
                        "is_confirmable_non_censored": is_confirmable_non_censored,
                    })

    return pd.DataFrame(rows)


def evaluate_recall_fragmentation_and_merge(
    tf_runs: Dict[str, List[ContinuousRun]],
    bench_df: pd.DataFrame,
    waves_df: pd.DataFrame,
    desc_df: pd.DataFrame,
    run_scale_waves: Dict[Tuple[str, str], List[Tuple[int, RawWave]]],
) -> Tuple[pd.DataFrame, Dict, Dict]:
    """Cross-check §8.3 benchmark moves against W1 natural waves; compute recall, fragmentation, and wrong-merge."""
    run_map = {r.run_id: r for tf in TIMEFRAMES for r in tf_runs[tf]}
    n_b = len(bench_df)

    best_single_cov = np.zeros(n_b, dtype=np.float64)
    best_single_iou = np.zeros(n_b, dtype=np.float64)
    best_single_adv_ret = np.zeros(n_b, dtype=np.float64)
    best_single_bnd_err = np.full(n_b, -1, dtype=np.int64)
    best_single_scale = np.full(n_b, "", dtype=object)
    best_single_wave_id = np.full(n_b, "", dtype=object)
    best_single_hit = np.zeros(n_b, dtype=bool)
    best_single_any_cens_cov = np.zeros(n_b, dtype=np.float64)

    union_4scale_cov = np.zeros(n_b, dtype=np.float64)
    best_same_scale_union_cov = np.zeros(n_b, dtype=np.float64)
    best_same_scale_frags = np.zeros(n_b, dtype=np.int64)
    outcome_cat = np.full(n_b, "OUTSIDE_ALGORITHM_DEFINITION", dtype=object)

    # Per-scale best single-wave metrics
    per_scale_hit: Dict[str, np.ndarray] = {sn: np.zeros(n_b, dtype=bool) for sn in SCALE_NAMES}
    per_scale_union_cov: Dict[str, np.ndarray] = {sn: np.zeros(n_b, dtype=np.float64) for sn in SCALE_NAMES}
    per_scale_frags: Dict[str, np.ndarray] = {sn: np.zeros(n_b, dtype=np.int64) for sn in SCALE_NAMES}

    wave_id_arr = waves_df["wave_id"].to_numpy()
    # Group benchmark indices by run_id for fast matching
    bench_by_run = bench_df.groupby("run_id", sort=False).indices

    for run_id, b_indices in bench_by_run.items():
        run = run_map[str(run_id)]
        c_f = run.c_int.astype(np.float64) * run.tick_size

        # Pre-split waves by (scale, direction, confirmed vs all)
        scale_dir_conf: Dict[Tuple[str, int], List[Tuple[int, int, int]]] = {}
        scale_dir_all: Dict[Tuple[str, int], List[Tuple[int, int, int]]] = {}
        for sn in SCALE_NAMES:
            for d_val in (1, -1):
                scale_dir_conf[(sn, d_val)] = []
                scale_dir_all[(sn, d_val)] = []
            for g_idx, w in run_scale_waves[(str(run_id), sn)]:
                item = (w.start_extreme_at, w.end_extreme_at, g_idx)
                scale_dir_all[(sn, w.direction)].append(item)
                if w.censoring_status == "UNCENSORED":
                    scale_dir_conf[(sn, w.direction)].append(item)

        for bi in b_indices:
            gi = int(bench_df["start_bar"].iat[bi])
            gj = int(bench_df["end_bar"].iat[bi])
            s = int(bench_df["direction"].iat[bi])
            b_len = gj - gi
            b_net = float(s) * (c_f[gj] - c_f[gi])
            is_conf_non_cens = bool(bench_df["is_confirmable_non_censored"].iat[bi])

            # Track union across all 4 scales using a tiny boolean bar-increment mask over [0..b_len-1]
            u4_mask = np.zeros(b_len, dtype=bool)
            b_best_iou = -1.0
            b_best_cov = 0.0
            b_best_adv = 0.0
            b_best_err = -1
            b_best_sn = ""
            b_best_wid = ""
            b_hit = False
            b_any_cens_cov = 0.0

            best_u_same = 0.0
            best_u_frags = 0

            for sn in SCALE_NAMES:
                u_s_mask = np.zeros(b_len, dtype=bool)
                n_frags_s = 0
                sn_hit = False
                for a, d, g_idx in scale_dir_conf[(sn, s)]:
                    if d <= gi:
                        continue
                    if a >= gj:
                        break
                    ov_lo = max(gi, a)
                    ov_hi = min(gj, d)
                    inter = ov_hi - ov_lo
                    if inter <= 0:
                        continue
                    union_len = max(gj, d) - min(gi, a)
                    cov = float(inter) / float(b_len)
                    iou = float(inter) / float(union_len)
                    adv_ret = (float(s) * (c_f[ov_hi] - c_f[ov_lo])) / b_net
                    bnd_err = abs(a - gi) + abs(d - gj)

                    u_s_mask[ov_lo - gi : ov_hi - gi] = True
                    u4_mask[ov_lo - gi : ov_hi - gi] = True
                    if cov >= 0.05:
                        n_frags_s += 1

                    is_hit = (cov >= RECALL_COV_MIN) and (iou >= RECALL_IOU_MIN) and (adv_ret >= RECALL_ADV_RET_MIN)
                    if is_hit:
                        sn_hit = True
                    # Prefer hitting wave, then highest IoU, then Coverage, then AdvanceRetention
                    better = False
                    if is_hit and not b_hit:
                        better = True
                    elif is_hit == b_hit:
                        if iou > b_best_iou + 1e-12:
                            better = True
                        elif abs(iou - b_best_iou) <= 1e-12 and cov > b_best_cov + 1e-12:
                            better = True
                    if better:
                        b_hit = is_hit
                        b_best_iou = iou
                        b_best_cov = cov
                        b_best_adv = adv_ret
                        b_best_err = bnd_err
                        b_best_sn = sn
                        b_best_wid = str(wave_id_arr[g_idx])

                # Also check censored waves (LEFT/RIGHT) to diagnose boundary-censored misses cleanly
                for a, d, _ in scale_dir_all[(sn, s)]:
                    if d <= gi:
                        continue
                    if a >= gj:
                        break
                    inter = min(gj, d) - max(gi, a)
                    if inter > 0:
                        c_cov = float(inter) / float(b_len)
                        if c_cov > b_any_cens_cov:
                            b_any_cens_cov = c_cov

                u_cov_s = float(np.mean(u_s_mask))
                per_scale_hit[sn][bi] = sn_hit
                per_scale_union_cov[sn][bi] = u_cov_s
                per_scale_frags[sn][bi] = n_frags_s
                if u_cov_s > best_u_same:
                    best_u_same = u_cov_s
                    best_u_frags = n_frags_s

            u4_cov = float(np.mean(u4_mask))
            best_single_cov[bi] = b_best_cov
            best_single_iou[bi] = max(0.0, b_best_iou)
            best_single_adv_ret[bi] = b_best_adv
            best_single_bnd_err[bi] = b_best_err
            best_single_scale[bi] = b_best_sn
            best_single_wave_id[bi] = b_best_wid
            best_single_hit[bi] = b_hit
            best_single_any_cens_cov[bi] = b_any_cens_cov
            union_4scale_cov[bi] = u4_cov
            best_same_scale_union_cov[bi] = best_u_same
            best_same_scale_frags[bi] = best_u_frags

            # Mutually exclusive 5-category partition (§8.3)
            if b_hit:
                outcome_cat[bi] = "COVERED_SINGLE_WAVE"
            elif (not is_conf_non_cens) or (b_any_cens_cov >= RECALL_COV_MIN and b_best_cov < RECALL_COV_MIN):
                outcome_cat[bi] = "BOUNDARY_CENSORED"
            elif b_best_cov >= RECALL_COV_MIN and b_best_adv >= RECALL_ADV_RET_MIN and max(0.0, b_best_iou) < RECALL_IOU_MIN:
                outcome_cat[bi] = "OVER_MERGED"
            elif u4_cov >= RECALL_COV_MIN or (best_u_same >= RECALL_COV_MIN and best_u_frags >= 2):
                outcome_cat[bi] = "FRAGMENTED"
            else:
                outcome_cat[bi] = "OUTSIDE_ALGORITHM_DEFINITION"

    bench_out = bench_df.copy()
    bench_out["best_single_cov"] = best_single_cov
    bench_out["best_single_iou"] = best_single_iou
    bench_out["best_single_adv_ret"] = best_single_adv_ret
    bench_out["best_single_bnd_err"] = best_single_bnd_err
    bench_out["best_single_scale"] = best_single_scale
    bench_out["best_single_wave_id"] = best_single_wave_id
    bench_out["best_single_hit"] = best_single_hit
    bench_out["best_same_scale_union_cov"] = best_same_scale_union_cov
    bench_out["best_same_scale_frags"] = best_same_scale_frags
    bench_out["union_4scale_cov"] = union_4scale_cov
    bench_out["outcome_category"] = outcome_cat

    def _summarize_slice(sub: pd.DataFrame) -> Dict:
        n = len(sub)
        if n == 0:
            return {"n_events": 0, "single_wave_recall": None}
        cats = {
            c: int((sub["outcome_category"] == c).sum())
            for c in ("COVERED_SINGLE_WAVE", "FRAGMENTED", "OVER_MERGED", "BOUNDARY_CENSORED", "OUTSIDE_ALGORITHM_DEFINITION")
        }
        return {
            "n_events": int(n),
            "single_wave_recall": round(float(sub["best_single_hit"].mean()), 6),
            "union_4scale_cov_ge80_rate": round(float((sub["union_4scale_cov"] >= RECALL_COV_MIN).mean()), 6),
            "same_scale_union_cov_ge80_rate": round(float((sub["best_same_scale_union_cov"] >= RECALL_COV_MIN).mean()), 6),
            "best_single_cov_p50": round(float(sub["best_single_cov"].median()), 4),
            "best_single_iou_p50": round(float(sub["best_single_iou"].median()), 4),
            "best_single_adv_ret_p50": round(float(sub["best_single_adv_ret"].median()), 4),
            "best_single_bnd_err_p50": round(float(sub.loc[sub["best_single_bnd_err"] >= 0, "best_single_bnd_err"].median()), 2)
            if (sub["best_single_bnd_err"] >= 0).any() else None,
            "fragmentation_rate": round(cats["FRAGMENTED"] / float(n), 6),
            "over_merge_rate": round(cats["OVER_MERGED"] / float(n), 6),
            "boundary_censored_rate": round(cats["BOUNDARY_CENSORED"] / float(n), 6),
            "outside_definition_rate": round(cats["OUTSIDE_ALGORITHM_DEFINITION"] / float(n), 6),
            "outcome_counts": cats,
            "per_scale_single_wave_recall": {
                sn: round(float(per_scale_hit[sn][sub.index.to_numpy()].mean()), 6) for sn in SCALE_NAMES
            },
            "per_scale_union_cov_ge80_rate": {
                sn: round(float((per_scale_union_cov[sn][sub.index.to_numpy()] >= RECALL_COV_MIN).mean()), 6) for sn in SCALE_NAMES
            },
            "per_scale_avg_fragments": {
                sn: round(float(per_scale_frags[sn][sub.index.to_numpy()].mean()), 4) for sn in SCALE_NAMES
            },
        }

    # Build recall summary across tiers (4, 8, 16 ATR), confirmable vs all, and by TF
    by_tier_confirmable: Dict[str, Dict] = {}
    by_tier_all: Dict[str, Dict] = {}
    for tier_lbl, col_flag in (("ge_4_atr", "in_dedup_ge4"), ("ge_8_atr", "in_dedup_ge8"), ("ge_16_atr", "in_dedup_ge16")):
        m_tier = bench_out[col_flag].to_numpy(dtype=bool)
        m_conf = m_tier & bench_out["is_confirmable_non_censored"].to_numpy(dtype=bool)
        by_tier_confirmable[tier_lbl] = {
            "pooled_all_4tf": _summarize_slice(bench_out[m_conf]),
            "by_tf": {tf: _summarize_slice(bench_out[m_conf & (bench_out["tf"] == tf)]) for tf in TIMEFRAMES},
        }
        by_tier_all[tier_lbl] = {
            "pooled_all_4tf": _summarize_slice(bench_out[m_tier]),
            "by_tf": {tf: _summarize_slice(bench_out[m_tier & (bench_out["tf"] == tf)]) for tf in TIMEFRAMES},
        }

    # Official §8.3 verdict on confirmable non-censored >= 8 ATR events: requires >= 80% pooled AND per TF
    ge8_conf = by_tier_confirmable["ge_8_atr"]
    pooled_rec_8 = ge8_conf["pooled_all_4tf"]["single_wave_recall"]
    tf_recs_8 = {tf: ge8_conf["by_tf"][tf]["single_wave_recall"] for tf in TIMEFRAMES}
    tf_counts_8 = {tf: ge8_conf["by_tf"][tf]["n_events"] for tf in TIMEFRAMES}
    all_tfs_pass = all((r is not None and r >= RECALL_TARGET_RATE) for r in tf_recs_8.values())
    pooled_pass = (pooled_rec_8 is not None and pooled_rec_8 >= RECALL_TARGET_RATE)
    if min(tf_counts_8.values()) < 5:
        coverage_verdict = "INCONCLUSIVE"
    elif pooled_pass and all_tfs_pass:
        coverage_verdict = "ESTABLISHED"
    else:
        coverage_verdict = "NOT_ESTABLISHED"

    large_move_recall = {
        "schema_version": "D13_NATURAL_WAVE_LARGE_MOVE_RECALL_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "frozen_criteria": {
            "same_direction": True,
            "coverage_min": RECALL_COV_MIN,
            "iou_min": RECALL_IOU_MIN,
            "advance_retention_min": RECALL_ADV_RET_MIN,
            "target_single_wave_recall": RECALL_TARGET_RATE,
            "benchmark_windows": list(BENCH_WINDOWS),
            "dedup_overlap_threshold": 0.50,
            "confirmable_non_censored_rule": "left_move_atr >= 1.0 AND right_rev_atr >= 2.0 inside same continuous run (< 1514764800)",
        },
        "primary_ge8_confirmable_pooled_recall": pooled_rec_8,
        "primary_ge8_confirmable_by_tf_recall": tf_recs_8,
        "all_4tf_meet_80pct_target": bool(all_tfs_pass),
        "large_move_coverage_verdict": coverage_verdict,
        "status_flag": "LARGE_MOVE_COVERAGE_ESTABLISHED" if coverage_verdict == "ESTABLISHED" else "LARGE_MOVE_COVERAGE_NOT_ESTABLISHED",
        "confirmable_non_censored": by_tier_confirmable,
        "all_including_boundary_censored": by_tier_all,
    }

    # --- Fragmentation & Merge dedicated audit (benchmark-side + wave-side wrong-merge) ---
    # Wave-side wrong-merge check: how many complete large waves (>=4 ATR, >=8 ATR) span >=2 disjoint benchmark moves of same dir
    # OR contain extreme internal stall/drawdown (dd_ratio >= 0.50 or ER < 0.15)
    wave_merge_by_tf_scale: Dict[str, Dict[str, Dict]] = {tf: {} for tf in TIMEFRAMES}
    bench_ge4_by_run_dir: Dict[Tuple[str, int], List[Tuple[int, int]]] = {}
    b4_only = bench_out[bench_out["in_dedup_ge4"]]
    for (rid, d_val), g in b4_only.groupby(["run_id", "direction"], sort=False):
        bench_ge4_by_run_dir[(str(rid), int(d_val))] = list(zip(g["start_bar"].tolist(), g["end_bar"].tolist()))

    w_multi_bench_flags = np.zeros(len(waves_df), dtype=bool)
    w_has_bench_match_flags = np.zeros(len(waves_df), dtype=bool)
    for row in waves_df.itertuples(index=True):
        if not row.is_complete or row.amplitude_atr < 4.0:
            continue
        b_list = bench_ge4_by_run_dir.get((str(row.run_id), int(row.direction)), [])
        if not b_list:
            continue
        a, d = int(row.start_extreme_at), int(row.end_extreme_at)
        n_matched_b = 0
        any_iou30 = False
        for bi_s, bi_e in b_list:
            inter = min(d, bi_e) - max(a, bi_s)
            if inter <= 0:
                continue
            union = max(d, bi_e) - min(a, bi_s)
            if float(inter) / float(union) >= 0.30 or float(inter) / float(d - a) >= 0.50:
                any_iou30 = True
            if float(inter) / float(bi_e - bi_s) >= 0.50:
                n_matched_b += 1
        w_has_bench_match_flags[row.Index] = any_iou30
        if n_matched_b >= 2:
            w_multi_bench_flags[row.Index] = True

    desc_df["wave_multi_bench_absorbed"] = w_multi_bench_flags
    desc_df["wave_matched_benchmark_ge4"] = w_has_bench_match_flags

    for tf in TIMEFRAMES:
        for sn in SCALE_NAMES:
            sub = desc_df[(desc_df["tf"] == tf) & (desc_df["scale_name"] == sn) & desc_df["is_complete"] & (desc_df["amplitude_atr"] >= 4.0)]
            n = len(sub)
            wave_merge_by_tf_scale[tf][sn] = {
                "complete_ge4_waves": int(n),
                "absorbed_ge2_disjoint_bench_moves": int(sub["wave_multi_bench_absorbed"].sum()),
                "absorbed_ge2_bench_share": round(float(sub["wave_multi_bench_absorbed"].mean()), 6) if n else 0.0,
                "low_er_lt015_share": round(float((sub["efficiency_ratio"] < 0.15).mean()), 6) if n else 0.0,
                "high_dd_ratio_ge050_share": round(float((sub["dd_ratio"] >= 0.50).mean()), 6) if n else 0.0,
            }

    fragmentation_and_merge = {
        "schema_version": "D13_NATURAL_WAVE_FRAGMENTATION_AND_MERGE_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "benchmark_ge8_confirmable_summary": {
            "pooled_fragmentation_rate": ge8_conf["pooled_all_4tf"]["fragmentation_rate"],
            "pooled_over_merge_rate": ge8_conf["pooled_all_4tf"]["over_merge_rate"],
            "pooled_single_wave_recall": ge8_conf["pooled_all_4tf"]["single_wave_recall"],
            "pooled_union_4scale_cov_ge80": ge8_conf["pooled_all_4tf"]["union_4scale_cov_ge80_rate"],
            "union_minus_single_gap_pp": round(
                100.0 * (ge8_conf["pooled_all_4tf"]["union_4scale_cov_ge80_rate"] - ge8_conf["pooled_all_4tf"]["single_wave_recall"]),
                3,
            ) if ge8_conf["pooled_all_4tf"]["single_wave_recall"] is not None else None,
            "by_tf": {
                tf: {
                    "n_events": ge8_conf["by_tf"][tf]["n_events"],
                    "single_wave_recall": ge8_conf["by_tf"][tf]["single_wave_recall"],
                    "union_4scale_cov_ge80": ge8_conf["by_tf"][tf]["union_4scale_cov_ge80_rate"],
                    "fragmentation_rate": ge8_conf["by_tf"][tf]["fragmentation_rate"],
                    "over_merge_rate": ge8_conf["by_tf"][tf]["over_merge_rate"],
                }
                for tf in TIMEFRAMES
            },
        },
        "benchmark_ge4_confirmable_summary": {
            "pooled_fragmentation_rate": by_tier_confirmable["ge_4_atr"]["pooled_all_4tf"]["fragmentation_rate"],
            "pooled_over_merge_rate": by_tier_confirmable["ge_4_atr"]["pooled_all_4tf"]["over_merge_rate"],
            "pooled_single_wave_recall": by_tier_confirmable["ge_4_atr"]["pooled_all_4tf"]["single_wave_recall"],
            "pooled_union_4scale_cov_ge80": by_tier_confirmable["ge_4_atr"]["pooled_all_4tf"]["union_4scale_cov_ge80_rate"],
        },
        "wave_side_overmerge_audit_ge4_complete": wave_merge_by_tf_scale,
    }

    return bench_out, large_move_recall, fragmentation_and_merge


def run_false_identification_audit(
    waves_df: pd.DataFrame,
    desc_df: pd.DataFrame,
    run_scale_waves: Dict[Tuple[str, str], List[Tuple[int, RawWave]]],
) -> Dict:
    """Fourth Gate (§8.4): Compute all 6 reverse false-ID shares WITHOUT deleting any wave."""
    # Compute cross-scale duplicate flag (same run, same direction, IoU >= 0.85 with another scale's complete wave)
    n_w = len(waves_df)
    is_dup_cross_scale = np.zeros(n_w, dtype=bool)
    for (run_id, sname), entries in run_scale_waves.items():
        other_scales = [sn for sn in SCALE_NAMES if sn != sname]
        # Build quick intervals by direction for other scales
        other_by_dir: Dict[int, List[Tuple[int, int]]] = {1: [], -1: []}
        for osn in other_scales:
            for _, ow in run_scale_waves[(run_id, osn)]:
                if ow.censoring_status == "UNCENSORED":
                    other_by_dir[ow.direction].append((ow.start_extreme_at, ow.end_extreme_at))
        for g_idx, w in entries:
            if w.censoring_status != "UNCENSORED":
                continue
            a, d = w.start_extreme_at, w.end_extreme_at
            for oa, od in other_by_dir[w.direction]:
                if od <= a or oa >= d:
                    continue
                inter = min(d, od) - max(a, oa)
                union = max(d, od) - min(a, oa)
                if float(inter) / float(union) >= 0.85:
                    is_dup_cross_scale[g_idx] = True
                    break

    desc_df["is_duplicate_cross_scale_iou85"] = is_dup_cross_scale

    def _six_shares(sub: pd.DataFrame) -> Dict:
        n = len(sub)
        if n == 0:
            return {"n_waves": 0}
        b_atr = sub["start_atr_pct_rank"] <= 0.10
        s_bar = sub["largest_bar_contribution"] >= 0.50
        gap_d = sub["gap_contribution"] >= 0.50
        hi_dd = sub["dd_ratio"] >= 0.50
        dup_w = sub["is_duplicate_cross_scale_iou85"]
        unm_w = ~sub["wave_matched_benchmark_ge4"]
        any_flag = b_atr | s_bar | gap_d | hi_dd
        return {
            "n_waves": int(n),
            "BOTTOM_ATR_DENOMINATOR_SHARE": round(float(b_atr.mean()), 6),
            "SINGLE_BAR_DOMINATED_SHARE": round(float(s_bar.mean()), 6),
            "GAP_DOMINATED_SHARE": round(float(gap_d.mean()), 6),
            "HIGH_DRAWDOWN_SHARE": round(float(hi_dd.mean()), 6),
            "DUPLICATE_WAVE_SHARE": round(float(dup_w.mean()), 6),
            "UNMATCHED_WAVE_SHARE": round(float(unm_w.mean()), 6),
            "CLEAN_NON_ARTIFACT_SHARE": round(float((~any_flag).mean()), 6),
            "counts": {
                "bottom_atr_p10": int(b_atr.sum()),
                "single_bar_ge50pct": int(s_bar.sum()),
                "gap_ge50pct": int(gap_d.sum()),
                "high_dd_ratio_ge50pct": int(hi_dd.sum()),
                "duplicate_cross_scale_iou85": int(dup_w.sum()),
                "unmatched_benchmark_ge4": int(unm_w.sum()),
            },
        }

    comp = desc_df[desc_df["is_complete"]]
    ge4 = comp[comp["amplitude_atr"] >= 4.0]
    ge8 = comp[comp["amplitude_atr"] >= 8.0]

    return {
        "schema_version": "D13_NATURAL_WAVE_FALSE_ID_AUDIT_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "waves_deleted_by_audit": 0,
        "frozen_flag_definitions": {
            "BOTTOM_ATR_DENOMINATOR_SHARE": "start_atr_pct_rank <= 0.10 within (tf, symbol)",
            "SINGLE_BAR_DOMINATED_SHARE": "largest_bar_contribution >= 0.50",
            "GAP_DOMINATED_SHARE": "gap_contribution >= 0.50",
            "HIGH_DRAWDOWN_SHARE": "dd_ratio >= 0.50",
            "DUPLICATE_WAVE_SHARE": "same-run same-direction IoU >= 0.85 with another scale's complete wave",
            "UNMATCHED_WAVE_SHARE": "no overlapping >=4 ATR benchmark move with IoU >= 0.30 or wave-coverage >= 0.50",
        },
        "large_waves_ge_4_atr": {
            "pooled_all_4tf_4scales": _six_shares(ge4),
            "by_tf": {tf: _six_shares(ge4[ge4["tf"] == tf]) for tf in TIMEFRAMES},
            "by_scale": {sn: _six_shares(ge4[ge4["scale_name"] == sn]) for sn in SCALE_NAMES},
        },
        "large_waves_ge_8_atr": {
            "pooled_all_4tf_4scales": _six_shares(ge8),
            "by_tf": {tf: _six_shares(ge8[ge8["tf"] == tf]) for tf in TIMEFRAMES},
            "by_scale": {sn: _six_shares(ge8[ge8["scale_name"] == sn]) for sn in SCALE_NAMES},
        },
    }


def run_random_path_controls(
    tf_runs: Dict[str, List[ContinuousRun]],
    desc_df: pd.DataFrame,
) -> Dict:
    """Fourth Gate (§8.4): Magnitude-preserving random-direction synthetic path controls (5 fixed seeds).

    Control A (sign_flip_exact_vol): flips (gap_i, body_i) jointly by i.i.d. Rademacher eps_i in {-1, +1};
      preserves exact bar-by-bar TR_i and exact ATR60_raw(t) (100% volatility-clustering matched, zero directional mechanism).
    Control B (permuted_iid_increments): randomly permutes bar increments within each run AND flips signs
      (recomputes exact causal ATR60_raw on permuted OHLC; zero vol clustering & zero trend mechanism).
    """
    def _eval_wave_batch(runs_list: List[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]]) -> Dict[str, Dict]:
        # runs_list items: (o_int, h_int, l_int, c_int, sum_tr60_int, tick_size)
        out: Dict[str, Dict] = {}
        total_bars = sum(len(x[3]) for x in runs_list)
        for sname, _, th2 in SCALES:
            amps: List[float] = []
            durs: List[int] = []
            ddrs: List[float] = []
            ers: List[float] = []
            lbcs: List[float] = []
            for oi, _, _, ci, st60, tk in runs_list:
                ws, unk = extract_dc_waves_exact(ci, st60, 60, th2)
                if unk:
                    continue
                c_f = ci.astype(np.float64) * tk
                atr_f = (st60.astype(np.float64) * tk) / 60.0
                for w in ws:
                    if w.censoring_status != "UNCENSORED":
                        continue
                    a, d, s = w.start_extreme_at, w.end_extreme_at, w.direction
                    va = float(atr_f[a])
                    sf = float(s)
                    c_seg = c_f[a : d + 1]
                    net = sf * (c_seg[-1] - c_seg[0])
                    amp = net / va
                    x = sf * c_seg
                    mdd = float(np.max(np.maximum.accumulate(x) - x)) / va
                    path = float(np.sum(np.abs(np.diff(c_seg))))
                    er = abs(net) / path if path > 0 else float("nan")
                    lbc = float(np.max(sf * np.diff(c_seg))) / net
                    amps.append(amp)
                    durs.append(d - a)
                    ddrs.append(mdd / amp)
                    ers.append(er)
                    lbcs.append(lbc)
            arr_a = np.asarray(amps, dtype=np.float64)
            arr_d = np.asarray(durs, dtype=np.float64)
            arr_ddr = np.asarray(ddrs, dtype=np.float64)
            arr_er = np.asarray(ers, dtype=np.float64)
            arr_lbc = np.asarray(lbcs, dtype=np.float64)
            n_w = len(arr_a)
            out[sname] = {
                "complete_waves": int(n_w),
                "waves_per_1000_bars": round(1000.0 * n_w / max(total_bars, 1), 4),
                "ge_4_atr_count": int((arr_a >= 4.0).sum()),
                "ge_8_atr_count": int((arr_a >= 8.0).sum()),
                "ge_16_atr_count": int((arr_a >= 16.0).sum()),
                "ge_4_atr_per_1000_bars": round(1000.0 * float((arr_a >= 4.0).sum()) / max(total_bars, 1), 4),
                "ge_8_atr_per_1000_bars": round(1000.0 * float((arr_a >= 8.0).sum()) / max(total_bars, 1), 4),
                "ge_16_atr_per_1000_bars": round(1000.0 * float((arr_a >= 16.0).sum()) / max(total_bars, 1), 4),
                "amp_p50": round(float(np.median(arr_a)), 4) if n_w else None,
                "amp_p90": round(float(np.percentile(arr_a, 90)), 4) if n_w else None,
                "dur_p50": round(float(np.median(arr_d)), 2) if n_w else None,
                "dd_ratio_p50": round(float(np.median(arr_ddr)), 4) if n_w else None,
                "er_p50": round(float(np.nanmedian(arr_er)), 4) if n_w else None,
                "largest_bar_c_p50": round(float(np.median(arr_lbc)), 4) if n_w else None,
            }
        return out

    # Real summary directly from desc_df
    comp = desc_df[desc_df["is_complete"]]
    real_by_tf: Dict[str, Dict] = {}
    ctrl_a_by_tf: Dict[str, Dict] = {}
    ctrl_b_by_tf: Dict[str, Dict] = {}
    ratio_vs_ctrl_a: Dict[str, Dict] = {}

    for tf in TIMEFRAMES:
        runs = tf_runs[tf]
        total_bars = sum(len(r.c_int) for r in runs)
        real_by_tf[tf] = {}
        for sname in SCALE_NAMES:
            sub = comp[(comp["tf"] == tf) & (comp["scale_name"] == sname)]
            n_w = len(sub)
            real_by_tf[tf][sname] = {
                "complete_waves": int(n_w),
                "waves_per_1000_bars": round(1000.0 * n_w / max(total_bars, 1), 4),
                "ge_4_atr_count": int((sub["amplitude_atr"] >= 4.0).sum()),
                "ge_8_atr_count": int((sub["amplitude_atr"] >= 8.0).sum()),
                "ge_16_atr_count": int((sub["amplitude_atr"] >= 16.0).sum()),
                "ge_4_atr_per_1000_bars": round(1000.0 * float((sub["amplitude_atr"] >= 4.0).sum()) / max(total_bars, 1), 4),
                "ge_8_atr_per_1000_bars": round(1000.0 * float((sub["amplitude_atr"] >= 8.0).sum()) / max(total_bars, 1), 4),
                "ge_16_atr_per_1000_bars": round(1000.0 * float((sub["amplitude_atr"] >= 16.0).sum()) / max(total_bars, 1), 4),
                "amp_p50": round(float(sub["amplitude_atr"].median()), 4) if n_w else None,
                "amp_p90": round(float(sub["amplitude_atr"].quantile(0.90)), 4) if n_w else None,
                "dur_p50": round(float(sub["duration_bars"].median()), 2) if n_w else None,
                "dd_ratio_p50": round(float(sub["dd_ratio"].median()), 4) if n_w else None,
                "er_p50": round(float(sub["efficiency_ratio"].median()), 4) if n_w else None,
                "largest_bar_c_p50": round(float(sub["largest_bar_contribution"].median()), 4) if n_w else None,
            }

        seed_res_a: List[Dict[str, Dict]] = []
        seed_res_b: List[Dict[str, Dict]] = []
        for seed in RANDOM_CONTROL_SEEDS:
            rng = np.random.default_rng(seed + TIMEFRAMES.index(tf) * 97)
            syn_runs_a = []
            syn_runs_b = []
            for r in runs:
                n = len(r.c_int)
                if n < 62:
                    continue
                dc = np.diff(r.c_int)
                gap = r.o_int[1:] - r.c_int[:-1]
                body = r.c_int[1:] - r.o_int[1:]
                uwick = r.h_int[1:] - np.maximum(r.o_int[1:], r.c_int[1:])
                lwick = np.minimum(r.o_int[1:], r.c_int[1:]) - r.l_int[1:]

                # Control A: exact-vol sign flip (preserves TR_i & sum_tr60_int bit-for-bit!)
                eps = rng.choice(np.array([-1, 1], dtype=np.int64), size=n - 1)
                c_a = np.empty(n, dtype=np.int64)
                c_a[0] = r.c_int[0]
                c_a[1:] = r.c_int[0] + np.cumsum(eps * dc)
                o_a = np.empty(n, dtype=np.int64)
                o_a[0] = r.o_int[0]
                o_a[1:] = c_a[:-1] + eps * gap
                syn_runs_a.append((o_a, o_a, o_a, c_a, r.sum_tr60_int, r.tick_size))

                # Control B: permuted bar increments + random sign flip, recomputed causal ATR60_raw
                perm = rng.permutation(n - 1)
                eps_b = rng.choice(np.array([-1, 1], dtype=np.int64), size=n - 1)
                g_p = eps_b * gap[perm]
                b_p = eps_b * body[perm]
                uw_p = np.where(eps_b == 1, uwick[perm], lwick[perm])
                lw_p = np.where(eps_b == 1, lwick[perm], uwick[perm])
                c_b = np.empty(n, dtype=np.int64)
                o_b = np.empty(n, dtype=np.int64)
                h_b = np.empty(n, dtype=np.int64)
                l_b = np.empty(n, dtype=np.int64)
                # Keep large positive offset so c_b > 0 strictly
                base_off = max(int(r.c_int[0]), 1_000_000)
                c_b[0] = base_off
                o_b[0] = base_off
                h_b[0] = base_off + int(r.h_int[0] - r.l_int[0])
                l_b[0] = base_off
                c_b[1:] = base_off + np.cumsum(g_p + b_p)
                o_b[1:] = c_b[:-1] + g_p
                h_b[1:] = np.maximum(o_b[1:], c_b[1:]) + uw_p
                l_b[1:] = np.minimum(o_b[1:], c_b[1:]) - lw_p
                v_ok = np.ones(n, dtype=bool)
                gb = np.zeros(n, dtype=bool)
                st60_b, _ = compute_exact_atr60_raw_int(o_b, h_b, l_b, c_b, v_ok, gb, r.tick_size)
                # Keep valid positive slice starting from index 60
                valid_b = st60_b > 0
                if np.any(valid_b):
                    first_v = int(np.flatnonzero(valid_b)[0])
                    if np.all(st60_b[first_v:] > 0):
                        syn_runs_b.append((o_b[first_v:], h_b[first_v:], l_b[first_v:], c_b[first_v:], st60_b[first_v:], r.tick_size))

            seed_res_a.append(_eval_wave_batch(syn_runs_a))
            seed_res_b.append(_eval_wave_batch(syn_runs_b))

        def _agg_seeds(s_list: List[Dict[str, Dict]]) -> Dict[str, Dict]:
            res = {}
            metrics = (
                "complete_waves", "waves_per_1000_bars", "ge_4_atr_count", "ge_8_atr_count", "ge_16_atr_count",
                "ge_4_atr_per_1000_bars", "ge_8_atr_per_1000_bars", "ge_16_atr_per_1000_bars",
                "amp_p50", "amp_p90", "dur_p50", "dd_ratio_p50", "er_p50", "largest_bar_c_p50",
            )
            for sname in SCALE_NAMES:
                res[sname] = {}
                for mk in metrics:
                    vals = [sd[sname][mk] for sd in s_list if sd[sname][mk] is not None]
                    res[sname][mk] = round(float(np.mean(vals)), 4) if vals else None
                    res[sname][f"{mk}_std"] = round(float(np.std(vals)), 4) if vals else None
            return res

        ctrl_a_by_tf[tf] = _agg_seeds(seed_res_a)
        ctrl_b_by_tf[tf] = _agg_seeds(seed_res_b)
        ratio_vs_ctrl_a[tf] = {}
        for sn in SCALE_NAMES:
            r_s = real_by_tf[tf][sn]
            a_s = ctrl_a_by_tf[tf][sn]
            ratio_vs_ctrl_a[tf][sn] = {
                "waves_per_1k_ratio": round(r_s["waves_per_1000_bars"] / max(a_s["waves_per_1000_bars"], 1e-9), 4),
                "ge_4_atr_rate_ratio": round(r_s["ge_4_atr_per_1000_bars"] / max(a_s["ge_4_atr_per_1000_bars"], 1e-9), 4),
                "ge_8_atr_rate_ratio": round(r_s["ge_8_atr_per_1000_bars"] / max(a_s["ge_8_atr_per_1000_bars"], 1e-9), 4),
                "ge_16_atr_rate_ratio": round(r_s["ge_16_atr_per_1000_bars"] / max(a_s["ge_16_atr_per_1000_bars"], 1e-9), 4)
                if a_s["ge_16_atr_per_1000_bars"] and a_s["ge_16_atr_per_1000_bars"] > 0 else None,
                "amp_p50_ratio": round(r_s["amp_p50"] / max(a_s["amp_p50"], 1e-9), 4) if r_s["amp_p50"] and a_s["amp_p50"] else None,
                "er_p50_diff": round(r_s["er_p50"] - a_s["er_p50"], 4) if r_s["er_p50"] is not None and a_s["er_p50"] is not None else None,
                "dur_p50_ratio": round(r_s["dur_p50"] / max(a_s["dur_p50"], 1e-9), 4) if r_s["dur_p50"] and a_s["dur_p50"] else None,
            }

    return {
        "schema_version": "D13_NATURAL_WAVE_RANDOM_PATH_CONTROL_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "seeds": list(RANDOM_CONTROL_SEEDS),
        "n_seeds": len(RANDOM_CONTROL_SEEDS),
        "control_a_description": "Exact-volatility sign-flip random walk: i.i.d. Rademacher signs on (gap_i, body_i), exact bar-by-bar ATR60_raw preserved",
        "control_b_description": "Permuted-increment random walk: random permutation of bar increments within run + random signs, causal ATR60_raw recomputed",
        "real_market": real_by_tf,
        "control_a_sign_flip_exact_vol": ctrl_a_by_tf,
        "control_b_permuted_iid": ctrl_b_by_tf,
        "real_vs_control_a_ratios": ratio_vs_ctrl_a,
    }
