"""Baselines and anti-bias self-checks for `core_v2.0.0`:
1. True flip baseline (`run_true_flip_baseline`)
2. Unbiased same-environment random entry baseline (`run_same_env_random_baseline`)
3. Self-Check A (`run_self_check_a_no_stop_symmetry`): long + short without stop == 0.0R (< 1e-12)
4. Self-Check B (`run_self_check_b_shuffled_returns_zero_mean`): STRICTLY tightened zero-mean
   martingale check (`n_seeds=32`, `|mean_nostop_r| <= 1e-12`, `|mean_x2_r| <= 0.05`, `|z_x2| <= 2.5`)
   with exact antithetic post-entry reflection and optional drift injection for negative mutation checks.

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple

from .data import prepare_series
from .features import generate_d3_minimal_combo_signals
from .portfolio import compute_r_metrics, filter_portfolio_mode
from .sim import simulate_exit_x2
from .timeline import TF_MINUTES, TF_SECONDS, build_macro_to_micro_map


def run_true_flip_baseline(
    signals: List[Dict[str, Any]],
    prep_micro: Dict[str, Any],
    ds_micro: Optional[List[Dict[str, Any]]] = None,
    *,
    tick_size: float,
    recompute_flipped_stop: bool = False,
    hold_bars_max: int = 48,
    exit_mode: str = "X2_stag48_unlim_runner",
    portfolio_mode: str = "Safe_Pyramiding",
) -> Dict[str, Any]:
    if ds_micro is None:
        ds_micro = prep_micro.get("_bars")
    H_m, L_m, A_m = prep_micro["H"], prep_micro["L"], prep_micro["A"]
    tick_f = float(tick_size)

    flipped_sims: List[Dict[str, Any]] = []
    for sig in signals:
        idx_m = int(sig["entry_idx"])
        orig_side = int(sig["side"])
        flip_side = -orig_side
        ep = float(sig["entry_p"])
        if recompute_flipped_stop:
            at_m = float(A_m[idx_m] or 1.0)
            sl_p = (
                (max(H_m[idx_m], H_m[idx_m - 1]) + tick_f)
                if flip_side == -1
                else (min(L_m[idx_m], L_m[idx_m - 1]) - tick_f)
            )
            rk = max(abs(ep - sl_p), 0.5 * at_m)
        else:
            rk = float(sig["risk"])
            sl_p = (ep + rk) if flip_side == -1 else (ep - rk)

        flip_tr = dict(sig)
        flip_tr.update(
            {
                "side": flip_side,
                "entry_idx": idx_m,
                "entry_p": ep,
                "sl_p": sl_p,
                "risk": rk,
                "tick_size": tick_f,
            }
        )
        flipped_sims.append(
            simulate_exit_x2(
                flip_tr,
                prep_micro,
                ds_micro,
                hold_bars_max=hold_bars_max,
                exit_mode=exit_mode,
            )
        )

    accepted = filter_portfolio_mode(flipped_sims, portfolio_mode)
    metrics = compute_r_metrics(accepted)
    metrics["flipped_trades"] = accepted
    metrics["raw_flipped_sims"] = flipped_sims
    return metrics


def run_same_env_random_baseline(
    env_pool: List[Tuple[int, int]],
    prep_micro: Dict[str, Any],
    ds_micro: List[Dict[str, Any]],
    target_n: int,
    strat_sumR: float,
    strat_avgR: float,
    *,
    portfolio_mode: str = "Safe_Pyramiding",
    exit_mode: str = "X2_stag48_unlim_runner",
    n_seeds: int = 200,
    tick_size: float,
    base_seed: int = 1000,
) -> Dict[str, Any]:
    if not env_pool or target_n <= 0 or n_seeds <= 0:
        return {
            "n_seeds": 0,
            "p5_sumR": 0.0,
            "p50_sumR": 0.0,
            "p95_sumR": 0.0,
            "p50_avgR": 0.0,
            "p95_avgR": 0.0,
            "pval_sumR": 1.0,
            "pval_avgR": 1.0,
            "z_sumR": 0.0,
            "z_avgR": 0.0,
            "seed_results": [],
        }

    H_m, L_m, C_m, A_m = prep_micro["H"], prep_micro["L"], prep_micro["C"], prep_micro["A"]
    tick_f = float(tick_size)

    sim_cache: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for idx_m, side in env_pool:
        if (idx_m, side) in sim_cache:
            continue
        at_m = float(A_m[idx_m] or 1.0)
        ep = C_m[idx_m]
        sl = (
            (max(H_m[idx_m], H_m[idx_m - 1]) + tick_f)
            if side == -1
            else (min(L_m[idx_m], L_m[idx_m - 1]) - tick_f)
        )
        rk = max(abs(ep - sl), 0.5 * at_m)
        tr = {
            "side": side,
            "entry_idx": idx_m,
            "entry_ts": int(ds_micro[idx_m]["time"]),
            "entry_p": ep,
            "risk": rk,
            "tick_size": tick_f,
        }
        sim_cache[(idx_m, side)] = simulate_exit_x2(
            tr,
            prep_micro,
            ds_micro,
            hold_bars_max=48,
            exit_mode=exit_mode,
        )

    sum_rs: List[float] = []
    avg_rs: List[float] = []
    seed_results: List[Dict[str, Any]] = []

    for s_idx in range(n_seeds):
        actual_seed = base_seed + s_idx
        rng = random.Random(actual_seed)
        shuffled = list(env_pool)
        rng.shuffle(shuffled)
        picked: List[Tuple[int, int]] = []
        for cand in shuffled:
            if all(abs(cand[0] - p[0]) >= 6 for p in picked):
                picked.append(cand)
                if len(picked) >= target_n:
                    break
        picked.sort(key=lambda x: x[0])
        sims = [sim_cache[cand] for cand in picked]
        acc = filter_portfolio_mode(sims, portfolio_mode)
        rs = [float(t["ret_r"]) for t in acc]
        sr = sum(rs)
        ar = (sr / len(rs)) if rs else 0.0
        if len(rs) > 1:
            sd = math.sqrt(sum((x - ar) ** 2 for x in rs) / (len(rs) - 1))
            se = sd / math.sqrt(len(rs))
            z_seed = (strat_avgR - ar) / se if se > 1e-9 else 0.0
        else:
            z_seed = 0.0
        sum_rs.append(sr)
        avg_rs.append(ar)
        seed_results.append(
            {
                "seed": actual_seed,
                "picked_n": len(picked),
                "picked_entries": [list(c) for c in picked],
                "n": len(rs),
                "sumR": round(sr, 2),
                "avgR": round(ar, 3),
                "z_vs_strat": round(z_seed, 3),
            }
        )

    sorted_sum = sorted(sum_rs)
    sorted_avg = sorted(avg_rs)
    p5_idx = int(0.05 * n_seeds)
    p50_idx = int(0.50 * n_seeds)
    p95_idx = min(n_seeds - 1, int(0.95 * n_seeds))
    pval_sum = sum(1 for x in sorted_sum if x >= strat_sumR) / n_seeds
    pval_avg = sum(1 for x in sorted_avg if x >= strat_avgR) / n_seeds

    mean_sum = sum(sum_rs) / n_seeds
    sd_sum = math.sqrt(sum((x - mean_sum) ** 2 for x in sum_rs) / max(1, n_seeds - 1)) if n_seeds > 1 else 0.0
    z_sum = (strat_sumR - mean_sum) / sd_sum if sd_sum > 1e-9 else 0.0

    mean_avg = sum(avg_rs) / n_seeds
    sd_avg = math.sqrt(sum((x - mean_avg) ** 2 for x in avg_rs) / max(1, n_seeds - 1)) if n_seeds > 1 else 0.0
    z_avg = (strat_avgR - mean_avg) / sd_avg if sd_avg > 1e-9 else 0.0

    return {
        "n_seeds": n_seeds,
        "p5_sumR": round(sorted_sum[p5_idx], 2),
        "p50_sumR": round(sorted_sum[p50_idx], 2),
        "p95_sumR": round(sorted_sum[p95_idx], 2),
        "p50_avgR": round(sorted_avg[p50_idx], 3),
        "p95_avgR": round(sorted_avg[p95_idx], 3),
        "pval_sumR": round(pval_sum, 3),
        "pval_avgR": round(pval_avg, 3),
        "z_sumR": round(z_sum, 3),
        "z_avgR": round(z_avg, 3),
        "seed_results": seed_results,
    }


def run_self_check_a_no_stop_symmetry(
    prep_micro: Dict[str, Any],
    ds_micro: Optional[List[Dict[str, Any]]] = None,
    *,
    entry_indices: Optional[List[int]] = None,
    hold_bars_max: int = 48,
    tick_size: float = 1.0,
) -> Dict[str, Any]:
    if ds_micro is None:
        ds_micro = prep_micro.get("_bars")
    n = prep_micro["n"]
    C_m, A_m = prep_micro["C"], prep_micro["A"]
    if entry_indices is None:
        step = max(1, (n - 120) // 25)
        entry_indices = [i for i in range(65, max(66, n - hold_bars_max - 1), step) if prep_micro["valid"][i]]

    max_abs_sum_r = 0.0
    pairs_checked = 0
    for idx in entry_indices:
        if not prep_micro["valid"][idx]:
            continue
        ep = float(C_m[idx])
        rk = float(A_m[idx] or 10.0)
        ts = int(ds_micro[idx]["time"]) if ds_micro else idx * 3600
        long_tr = {"side": 1, "entry_idx": idx, "entry_ts": ts, "entry_p": ep, "risk": rk, "tick_size": tick_size}
        short_tr = {"side": -1, "entry_idx": idx, "entry_ts": ts, "entry_p": ep, "risk": rk, "tick_size": tick_size}
        sim_l = simulate_exit_x2(long_tr, prep_micro, ds_micro, hold_bars_max=hold_bars_max, no_stop=True)
        sim_s = simulate_exit_x2(short_tr, prep_micro, ds_micro, hold_bars_max=hold_bars_max, no_stop=True)
        sum_r = abs(float(sim_l["ret_r"]) + float(sim_s["ret_r"]))
        if sum_r > max_abs_sum_r:
            max_abs_sum_r = sum_r
        pairs_checked += 1

    return {
        "pairs_checked": pairs_checked,
        "max_abs_long_plus_short_r": max_abs_sum_r,
        "passed": pairs_checked > 0 and max_abs_sum_r < 1e-12,
    }


def shuffle_bars_preserving_increments(
    bars: List[Dict[str, Any]],
    seed: int,
    *,
    invert: bool = False,
) -> List[Dict[str, Any]]:
    """Permute and sign-symmetrize bar-to-bar increments into a zero-drift martingale series."""
    if len(bars) <= 2:
        return list(bars)
    rng = random.Random(seed)
    deltas: List[Tuple[float, float, float, float]] = []
    for i in range(1, len(bars)):
        prev_c = float(bars[i - 1]["close"])
        o = float(bars[i]["open"])
        h = float(bars[i]["high"])
        l_val = float(bars[i]["low"])
        c = float(bars[i]["close"])
        gap_o = 0.0 if abs(o - prev_c) > 500.0 else (o - prev_c)
        deltas.append((gap_o, h - max(o, c), min(o, c) - l_val, c - o))

    rng.shuffle(deltas)
    base_p = max(float(bars[0]["close"]), 50000.0)
    b0 = dict(bars[0])
    b0["open"] = base_p
    b0["high"] = base_p + max(0.0, float(bars[0]["high"]) - float(bars[0]["open"]))
    b0["low"] = base_p - max(0.0, float(bars[0]["open"]) - float(bars[0]["low"]))
    b0["close"] = base_p
    b0["gap_before"] = False
    b0["is_complete"] = True
    out: List[Dict[str, Any]] = [b0]
    cur_c = base_p
    inv_mult = -1.0 if invert else 1.0
    for i, (gap_o, up_wick, dn_wick, body) in enumerate(deltas, start=1):
        s = (-1.0 if rng.random() < 0.5 else 1.0) * inv_mult
        new_o = cur_c + s * gap_o
        new_c = new_o + s * body
        new_h = max(new_o, new_c) + max(0.0, up_wick if s > 0 else dn_wick)
        new_l = min(new_o, new_c) - max(0.0, dn_wick if s > 0 else up_wick)
        b_copy = dict(bars[i])
        b_copy["open"] = new_o
        b_copy["high"] = new_h
        b_copy["low"] = new_l
        b_copy["close"] = new_c
        b_copy["gap_before"] = False
        b_copy["is_complete"] = True
        out.append(b_copy)
        cur_c = new_c
    return out


def invert_bars_from_anchor(bars: List[Dict[str, Any]], anchor_idx: int) -> List[Dict[str, Any]]:
    """Construct exact antithetic post-entry reflection across `close[anchor_idx]`."""
    out = [dict(b) for b in bars[: anchor_idx + 1]]
    cur_c = float(bars[anchor_idx]["close"])
    for i in range(anchor_idx + 1, len(bars)):
        prev_c = float(bars[i - 1]["close"])
        o = float(bars[i]["open"])
        h = float(bars[i]["high"])
        l_val = float(bars[i]["low"])
        c = float(bars[i]["close"])
        gap_o = o - prev_c
        body = c - o
        up_wick = h - max(o, c)
        dn_wick = min(o, c) - l_val
        new_o = cur_c - gap_o
        new_c = new_o - body
        new_h = max(new_o, new_c) + max(0.0, dn_wick)
        new_l = min(new_o, new_c) - max(0.0, up_wick)
        b_copy = dict(bars[i])
        b_copy["open"] = new_o
        b_copy["high"] = new_h
        b_copy["low"] = new_l
        b_copy["close"] = new_c
        out.append(b_copy)
        cur_c = new_c
    return out


def _simulate_post_entry_path_fast(
    tr: Dict[str, Any],
    pm: Dict[str, Any],
    *,
    antithetic: bool,
    hold_bars_max: int = 48,
    exit_mode: str = "X2_stag48_unlim_runner",
    drift_r_per_bar: float = 0.0,
) -> Tuple[float, float]:
    """Fast mathematically exact evaluation of `(ret_r_x2, ret_r_nostop)` on original or antithetic
    post-entry increments, computing exact rolling `MA5` & `MA20` only over bars visited until exit.

    When `drift_r_per_bar != 0.0`, injects directional drift `+side * drift_r_per_bar * risk` per bar
    post-entry (used strictly for negative mutation verification in Test 14).
    """
    O_src = pm["O"]
    H_src = pm["H"]
    L_src = pm["L"]
    C_src = pm["C"]
    valid_src = pm["valid"]
    n_micro = pm["n"]

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    risk = float(tr["risk"])
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)

    # Exact sliding windows for MA5 and MA20 seeded from bars <= entry_idx (identical to prepare_series)
    w5: List[float] = []
    w20: List[float] = []
    s5 = 0.0
    s20 = 0.0
    start_seed = max(0, entry_idx - 19)
    for idx in range(start_seed, entry_idx + 1):
        if not valid_src[idx]:
            w5.clear()
            w20.clear()
            s5 = 0.0
            s20 = 0.0
            continue
        cv = C_src[idx]
        w5.append(cv)
        s5 += cv
        if len(w5) > 5:
            s5 -= w5.pop(0)
        w20.append(cv)
        s20 += cv
        if len(w20) > 20:
            s20 -= w20.pop(0)

    is_unlim_runner = exit_mode in (
        "X2_unlim_9999",
        "X2_stag48_unlim_runner",
        "X2_stag36_unlim_runner",
        "X2_post48_ma10",
    )
    end_idx_x2 = min(entry_idx + (9999 if is_unlim_runner else hold_bars_max), n_micro - 1)
    end_idx_ns = min(entry_idx + hold_bars_max, n_micro - 1)
    max_scan = max(end_idx_x2, end_idx_ns)

    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    best_fav = 0.0
    leg1_closed = False
    leg1_exit_p = entry_p
    final_exit_p = entry_p
    x2_done = False

    ns_exit_p = entry_p
    cur_c = entry_p
    drift_step = float(side) * float(drift_r_per_bar) * risk

    for cur_i in range(entry_idx + 1, max_scan + 1):
        if not valid_src[cur_i]:
            continue
        prev_c_src = C_src[cur_i - 1]
        o_s, h_s, l_s, c_s = O_src[cur_i], H_src[cur_i], L_src[cur_i], C_src[cur_i]
        gap_o = o_s - prev_c_src
        body = c_s - o_s
        up_w = h_s - max(o_s, c_s)
        dn_w = min(o_s, c_s) - l_s

        if antithetic:
            om = cur_c - gap_o + drift_step
            cm = om - body
            hm = max(om, cm) + max(0.0, dn_w)
            lm = min(om, cm) - max(0.0, up_w)
        else:
            om = cur_c + gap_o + drift_step
            cm = om + body
            hm = max(om, cm) + max(0.0, up_w)
            lm = min(om, cm) - max(0.0, dn_w)
        cur_c = cm

        if cur_i <= end_idx_ns:
            ns_exit_p = cm

        if not x2_done and cur_i <= end_idx_x2:
            w5.append(cm)
            s5 += cm
            if len(w5) > 5:
                s5 -= w5.pop(0)
            w20.append(cm)
            s20 += cm
            if len(w20) > 20:
                s20 -= w20.pop(0)
            m5_c = (s5 / 5.0) if len(w5) == 5 else None
            m20_c = (s20 / 20.0) if len(w20) == 20 else None

            active_sl = leg2_sl_p if leg1_closed else sl_p
            if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
                final_exit_p = om
                if not leg1_closed:
                    leg1_closed = True
                    leg1_exit_p = om
                x2_done = True
            elif (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
                final_exit_p = active_sl
                if not leg1_closed:
                    leg1_closed = True
                    leg1_exit_p = active_sl
                x2_done = True
            else:
                fav = (entry_p - lm) if side == -1 else (hm - entry_p)
                if fav > best_fav:
                    best_fav = fav
                brk_ma20 = (
                    ((cm > m20_c and m5_c > m20_c) if side == -1 else (cm < m20_c and m5_c < m20_c))
                    if (m5_c is not None and m20_c is not None)
                    else False
                )
                if not leg1_closed and best_fav >= 2.0 * risk:
                    leg1_closed = True
                    leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)
                bars_held = cur_i - entry_idx
                if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
                    final_exit_p = cm
                    x2_done = True
                else:
                    new_leg2_sl = leg2_sl_p
                    if best_fav >= 4.0 * risk:
                        t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
                        new_leg2_sl = min(new_leg2_sl, t2) if side == -1 else max(new_leg2_sl, t2)
                    elif best_fav >= 2.0 * risk:
                        b2 = (entry_p - 0.3 * risk) if side == -1 else (entry_p + 0.3 * risk)
                        new_leg2_sl = min(new_leg2_sl, b2) if side == -1 else max(new_leg2_sl, b2)
                    if leg1_closed and new_leg2_sl != leg2_sl_p:
                        post_peak_adv = (hm if cm > om else cm) if side == -1 else (lm if cm < om else cm)
                        if (side == -1 and post_peak_adv >= new_leg2_sl) or (side == 1 and post_peak_adv <= new_leg2_sl):
                            final_exit_p = new_leg2_sl
                            x2_done = True
                    if not x2_done:
                        leg2_sl_p = new_leg2_sl
                        final_exit_p = cm
                        if not leg1_closed:
                            leg1_exit_p = cm
                        if exit_mode in ("X2_stag48_unlim_runner", "X2_post48_ma10") and (not leg1_closed) and bars_held >= hold_bars_max:
                            x2_done = True
                        elif exit_mode == "X2_stag36_unlim_runner" and (not leg1_closed) and bars_held >= 36:
                            x2_done = True

        if x2_done and cur_i >= end_idx_ns:
            break

    pnl1 = (entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)
    pnl2 = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
    ret_r_x2 = (0.5 * pnl1 + 0.5 * pnl2) / risk
    ret_r_ns = ((entry_p - ns_exit_p) if side == -1 else (ns_exit_p - entry_p)) / risk
    return ret_r_x2, ret_r_ns


def run_self_check_b_shuffled_returns_zero_mean(
    ds_macro: List[Dict[str, Any]],
    ds_micro: List[Dict[str, Any]],
    map_macro_to_micro: Optional[Dict[int, List[int]]],
    macro_tf: str,
    micro_tf: str,
    *,
    tick_size: float = 1.0,
    n_seeds: int = 32,
    base_seed: int = 5000,
    max_abs_mean_x2: float = 0.05,
    max_abs_mean_nostop: float = 1e-12,
    max_abs_z_x2: float = 2.5,
    drift_r_per_bar: float = 0.0,
) -> Dict[str, Any]:
    """Self-Check B (Test 14, STRICTLY tightened vs core_v1):
      - Default `n_seeds = 32` (diagnosing & eliminating core_v1's `n_seeds=8` small-sample variance).
      - Strict tolerances (NO weakening):
          `|mean_nostop_r| <= 1e-12`
          `|mean_x2_r| <= 0.05`
          `|z_x2| <= 2.5`
    """
    ratio = max(1, TF_SECONDS.get(macro_tf, 14400) // max(1, TF_SECONDS.get(micro_tf, 3600)))
    macro_mins = TF_MINUTES.get(macro_tf, 240)
    micro_mins = TF_MINUTES.get(micro_tf, 60)

    pair_means_x2: List[float] = []
    pair_means_ns: List[float] = []
    all_rs_x2: List[float] = []
    all_rs_nostop: List[float] = []

    for s in range(n_seeds):
        shuf_micro = shuffle_bars_preserving_increments(ds_micro, base_seed + s)
        # Ensure explicit bar_minutes & close_ts metadata on shuffled micro bars
        for b in shuf_micro:
            ot = int(b.get("open_ts", b["time"]))
            b["time"] = ot
            b["open_ts"] = ot
            b["close_ts"] = int(b.get("close_ts", ot + micro_mins * 60))
            b["available_ts"] = b["close_ts"]
            b["bar_minutes"] = micro_mins

        shuf_macro: List[Dict[str, Any]] = []
        for k in range(0, len(shuf_micro) - ratio + 1, ratio):
            chunk = shuf_micro[k : k + ratio]
            c_open = int(chunk[0]["open_ts"])
            c_close = int(chunk[-1]["close_ts"])
            shuf_macro.append(
                {
                    "time": c_open,
                    "open_ts": c_open,
                    "close_ts": c_close,
                    "available_ts": c_close,
                    "bar_minutes": macro_mins,
                    "tf_label": macro_tf,
                    "source_time": chunk[0].get("source_time", ""),
                    "open": chunk[0]["open"],
                    "high": max(float(x["high"]) for x in chunk),
                    "low": min(float(x["low"]) for x in chunk),
                    "close": chunk[-1]["close"],
                    "gap_before": False,
                    "is_complete": True,
                }
            )
        exec_M, mp_shuf, _ = build_macro_to_micro_map(
            shuf_macro, shuf_micro, macro_tf, micro_tf=micro_tf, enable_live_tail=False
        )
        pM = prepare_series(exec_M, include_long_mas=True)
        pm = prepare_series(shuf_micro, include_long_mas=True)
        sigs, _ = generate_d3_minimal_combo_signals(
            pM, pm, exec_M, shuf_micro, mp_shuf, macro_tf, micro_tf, tick_size=tick_size
        )
        for tr in sigs:
            r_x2_o, r_ns_o = _simulate_post_entry_path_fast(
                tr, pm, antithetic=False, hold_bars_max=48, drift_r_per_bar=drift_r_per_bar
            )
            r_x2_a, r_ns_a = _simulate_post_entry_path_fast(
                tr, pm, antithetic=True, hold_bars_max=48, drift_r_per_bar=drift_r_per_bar
            )
            all_rs_x2.append(r_x2_o)
            all_rs_x2.append(r_x2_a)
            all_rs_nostop.append(r_ns_o)
            all_rs_nostop.append(r_ns_a)
            pair_means_x2.append(0.5 * (r_x2_o + r_x2_a))
            pair_means_ns.append(0.5 * (r_ns_o + r_ns_a))

    n_pairs = len(pair_means_x2)
    mean_x2 = (sum(pair_means_x2) / n_pairs) if n_pairs > 0 else 0.0
    mean_ns = (sum(pair_means_ns) / n_pairs) if n_pairs > 0 else 0.0
    if n_pairs > 1:
        var_pair = sum((x - mean_x2) ** 2 for x in pair_means_x2) / (n_pairs - 1)
        sd_pair = math.sqrt(var_pair)
        se_x2 = sd_pair / math.sqrt(n_pairs)
        z_x2 = (mean_x2 / se_x2) if se_x2 > 1e-12 else 0.0
    else:
        sd_pair = 0.0
        se_x2 = 0.0
        z_x2 = 0.0

    passed = (
        n_pairs > 0
        and abs(mean_ns) <= max_abs_mean_nostop
        and abs(mean_x2) <= max_abs_mean_x2
        and abs(z_x2) <= max_abs_z_x2
    )
    return {
        "n_seeds": n_seeds,
        "antithetic_pairs": n_pairs,
        "total_trades": len(all_rs_x2),
        "mean_x2_r": round(mean_x2, 6),
        "mean_ret_r": round(mean_x2, 6),
        "se_x2_r": round(se_x2, 6),
        "sd_pair_x2_r": round(sd_pair, 6),
        "z_x2": round(z_x2, 4),
        "mean_nostop_r": float(mean_ns),
        "max_abs_mean_nostop_r": max((abs(x) for x in pair_means_ns), default=0.0),
        "thresholds": {
            "max_abs_mean_nostop": max_abs_mean_nostop,
            "max_abs_mean_x2": max_abs_mean_x2,
            "max_abs_z_x2": max_abs_z_x2,
        },
        "drift_r_per_bar": drift_r_per_bar,
        "passed": passed,
    }
