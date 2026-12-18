"""Baselines and anti-bias self-checks for `core_v2`:
1. Same-environment random entry baseline (`run_same_env_random_baseline`)
2. True same-bar opposite-side flip baseline (`run_true_flip_baseline`)
3. Self-Check A (`run_self_check_a_no_stop_symmetry`): exact `|L + S| < 1e-12`
4. Self-Check B (`run_self_check_b_shuffled_returns_zero_mean`):
   - Tightened contract (stricter than `core_v1`'s `0.10`): deterministic `n_seeds=32` with
     antithetic post-entry pairing, verifying `|mean_nostop_r| <= 1e-12`, `|mean_x2_r| <= 0.05`,
     and `|z_x2| <= 2.5` (with exact pair-level SE and seed-clustered SE reporting).
   - Fast windowed antithetic recomputation (bit-for-bit identical to full `prepare_series`!).
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple

from .data import prepare_series
from .features import generate_d3_minimal_combo_signals
from .portfolio import compute_r_metrics, filter_portfolio_mode
from .sim import simulate_exit_x2
from .timeline import TF_SECONDS, bar_close_ts, build_macro_to_micro_map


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

        flip_tr = {
            **sig,
            "side": flip_side,
            "entry_idx": idx_m,
            "entry_p": ep,
            "sl_p": sl_p,
            "risk": rk,
            "tick_size": tick_f,
        }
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
        seed_results.append({
            "seed": actual_seed,
            "picked_n": len(picked),
            "picked_entries": [list(c) for c in picked],
            "n": len(rs),
            "sumR": round(sr, 2),
            "avgR": round(ar, 3),
            "z_vs_strat": round(z_seed, 3),
        })

    sorted_sum = sorted(sum_rs)
    sorted_avg = sorted(avg_rs)
    p5_idx = int(0.05 * n_seeds)
    p50_idx = int(0.50 * n_seeds)
    p95_idx = int(0.95 * n_seeds)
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
    """Self-Check A (Test 13): Without stop-loss (`no_stop=True`), L + S == 0.0R."""
    if ds_micro is None:
        ds_micro = prep_micro.get("_bars")
    n = prep_micro["n"]
    C_m, A_m = prep_micro["C"], prep_micro["A"]
    if entry_indices is None:
        entry_indices = [
            i
            for i in range(65, max(66, n - hold_bars_max - 1), max(1, (n - 120) // 25))
            if prep_micro["valid"][i]
        ]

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
    """Permute and sign-symmetrize bar-to-bar price increments to build a zero-drift martingale."""
    if len(bars) <= 2:
        return list(bars)
    rng = random.Random(seed)
    deltas: List[Tuple[float, float, float, float]] = []
    for i in range(1, len(bars)):
        prev_c = float(bars[i - 1]["close"])
        o = float(bars[i]["open"])
        h = float(bars[i]["high"])
        l = float(bars[i]["low"])
        c = float(bars[i]["close"])
        gap_o = 0.0 if abs(o - prev_c) > 500.0 else (o - prev_c)
        deltas.append((gap_o, h - max(o, c), min(o, c) - l, c - o))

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


def _invert_bars_from_anchor(
    bars: List[Dict[str, Any]],
    anchor_idx: int,
    *,
    drift_per_bar: float = 0.0,
) -> List[Dict[str, Any]]:
    """Construct antithetic post-entry path where bars `<= anchor_idx` are unchanged
    and bar increments strictly after `anchor_idx` are reflected across `close[anchor_idx]`.
    """
    out = [dict(b) for b in bars[: anchor_idx + 1]]
    cur_c = float(bars[anchor_idx]["close"])
    for i in range(anchor_idx + 1, len(bars)):
        prev_c = float(bars[i - 1]["close"])
        o = float(bars[i]["open"])
        h = float(bars[i]["high"])
        l = float(bars[i]["low"])
        c = float(bars[i]["close"])
        gap_o = o - prev_c
        body = c - o
        up_wick = h - max(o, c)
        dn_wick = min(o, c) - l
        new_o = cur_c - gap_o + drift_per_bar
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


def _simulate_antithetic_windowed(
    tr: Dict[str, Any],
    shuf_micro: List[Dict[str, Any]],
    *,
    hold_bars_max: int = 48,
    drift_signed: float = 0.0,
    window_bars: int = 320,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fast windowed antithetic exit simulator bit-for-bit identical to full `prepare_series(anti_bars)`.

    Only constructs reflected bars on `[max(0, entry_idx - 25) .. min(n, entry_idx + window_bars)]`
    (expanding to full tail if a runner trade stays open at the end of the window).
    """
    n = len(shuf_micro)
    entry_idx = int(tr["entry_idx"])
    pre_start = max(0, entry_idx - 25)
    local_entry = entry_idx - pre_start

    win = window_bars
    while True:
        end_excl = min(n, entry_idx + win + 1)
        sub = shuf_micro[pre_start:end_excl]
        anti_sub = _invert_bars_from_anchor(sub, local_entry, drift_per_bar=drift_signed)
        pm_anti = prepare_series(anti_sub, include_long_mas=False)
        tr_local = {**tr, "entry_idx": local_entry}
        sim_x2_anti = simulate_exit_x2(
            tr_local, pm_anti, anti_sub, hold_bars_max=hold_bars_max, exit_mode="X2_stag48_unlim_runner"
        )
        # If exited before the artificial window edge OR we already reached the true series end, stop!
        if end_excl == n or sim_x2_anti["exit_idx"] < len(anti_sub) - 1:
            sim_ns_anti = simulate_exit_x2(tr_local, pm_anti, anti_sub, hold_bars_max=hold_bars_max, no_stop=True)
            return sim_x2_anti, sim_ns_anti
        win = n  # expand to full remaining length


def _apply_post_entry_drift(
    bars: List[Dict[str, Any]],
    anchor_idx: int,
    drift_signed: float,
) -> List[Dict[str, Any]]:
    """Helper for negative mutation test: add constant signed drift after `anchor_idx`."""
    out = [dict(b) for b in bars[: anchor_idx + 1]]
    cum = 0.0
    for i in range(anchor_idx + 1, len(bars)):
        cum += drift_signed
        b = dict(bars[i])
        b["open"] = float(b["open"]) + cum
        b["high"] = float(b["high"]) + cum
        b["low"] = float(b["low"]) + cum
        b["close"] = float(b["close"]) + cum
        out.append(b)
    return out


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
    tol_x2: float = 0.05,
    tol_z: float = 2.5,
    tol_nostop: float = 1e-12,
    drift_atr_per_bar: float = 0.0,
) -> Dict[str, Any]:
    """Self-Check B (Test 14): Zero-drift shuffled increment martingale with antithetic post-entry pairing.

    Strictly tighter than `core_v1`:
      - default `n_seeds = 32`
      - `|mean_nostop_r| <= 1e-12`
      - `|mean_x2_r| <= 0.05` (half of `core_v1`'s `0.10`!)
      - `|z_x2| <= 2.5`
    """
    ratio = max(1, TF_SECONDS.get(macro_tf, 14400) // max(1, TF_SECONDS.get(micro_tf, 3600)))
    pair_avgs_x2: List[float] = []
    pair_avgs_ns: List[float] = []
    seed_means_x2: List[float] = []
    all_rs_x2: List[float] = []
    all_rs_nostop: List[float] = []

    for s in range(n_seeds):
        shuf_micro = shuffle_bars_preserving_increments(ds_micro, base_seed + s)
        shuf_macro: List[Dict[str, Any]] = []
        for k in range(0, len(shuf_micro) - ratio + 1, ratio):
            chunk = shuf_micro[k : k + ratio]
            shuf_macro.append({
                "time": int(chunk[0]["time"]),
                "open_ts": int(chunk[0]["time"]),
                "close_ts": bar_close_ts(chunk[-1], micro_tf),
                "available_ts": bar_close_ts(chunk[-1], micro_tf),
                "tf_label": macro_tf,
                "source_time": chunk[0].get("source_time", ""),
                "open": chunk[0]["open"],
                "high": max(float(x["high"]) for x in chunk),
                "low": min(float(x["low"]) for x in chunk),
                "close": chunk[-1]["close"],
                "gap_before": False,
                "is_complete": True,
            })
        exec_M, mp_shuf, _ = build_macro_to_micro_map(
            shuf_macro, shuf_micro, macro_tf, enable_live_tail=False, micro_tf=micro_tf
        )
        pM = prepare_series(exec_M, include_long_mas=True)
        pm = prepare_series(shuf_micro, include_long_mas=True)
        sigs, _ = generate_d3_minimal_combo_signals(
            pM, pm, exec_M, shuf_micro, mp_shuf, macro_tf, micro_tf, tick_size=tick_size
        )

        seed_pairs: List[float] = []
        for tr in sigs:
            e_idx = int(tr["entry_idx"])
            side = int(tr["side"])
            drift_signed = float(drift_atr_per_bar) * float(pm["A"][e_idx] or tr["risk"]) * side

            if abs(drift_signed) > 0.0:
                pre_start = max(0, e_idx - 25)
                sub_pos = _apply_post_entry_drift(shuf_micro[pre_start:], e_idx - pre_start, drift_signed)
                pm_pos = prepare_series(sub_pos, include_long_mas=False)
                tr_loc = {**tr, "entry_idx": e_idx - pre_start}
                sim_x2 = simulate_exit_x2(tr_loc, pm_pos, sub_pos, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
                sim_ns = simulate_exit_x2(tr_loc, pm_pos, sub_pos, hold_bars_max=48, no_stop=True)
            else:
                sim_x2 = simulate_exit_x2(tr, pm, shuf_micro, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
                sim_ns = simulate_exit_x2(tr, pm, shuf_micro, hold_bars_max=48, no_stop=True)

            sim_x2_anti, sim_ns_anti = _simulate_antithetic_windowed(
                tr, shuf_micro, hold_bars_max=48, drift_signed=drift_signed
            )

            r_x2_1, r_x2_2 = float(sim_x2["ret_r"]), float(sim_x2_anti["ret_r"])
            r_ns_1, r_ns_2 = float(sim_ns["ret_r"]), float(sim_ns_anti["ret_r"])
            all_rs_x2.extend([r_x2_1, r_x2_2])
            all_rs_nostop.extend([r_ns_1, r_ns_2])
            p_x2 = 0.5 * (r_x2_1 + r_x2_2)
            p_ns = 0.5 * (r_ns_1 + r_ns_2)
            pair_avgs_x2.append(p_x2)
            pair_avgs_ns.append(p_ns)
            seed_pairs.append(p_x2)

        if seed_pairs:
            seed_means_x2.append(sum(seed_pairs) / len(seed_pairs))

    n_pairs = len(pair_avgs_x2)
    mean_x2 = (sum(pair_avgs_x2) / n_pairs) if n_pairs > 0 else 0.0
    mean_ns = (sum(pair_avgs_ns) / n_pairs) if n_pairs > 0 else 0.0
    max_abs_pair_ns = max((abs(x) for x in pair_avgs_ns), default=0.0)

    if n_pairs > 1:
        var_pair = sum((x - mean_x2) ** 2 for x in pair_avgs_x2) / (n_pairs - 1)
        se_pair = math.sqrt(var_pair / n_pairs)
    else:
        se_pair = 0.0

    if len(seed_means_x2) > 1:
        sm_mean = sum(seed_means_x2) / len(seed_means_x2)
        var_seed = sum((x - sm_mean) ** 2 for x in seed_means_x2) / (len(seed_means_x2) - 1)
        se_seed = math.sqrt(var_seed / len(seed_means_x2))
    else:
        se_seed = se_pair

    eff_se = max(se_pair, se_seed)
    z_x2 = (mean_x2 / eff_se) if eff_se > 1e-12 else 0.0

    passed = (
        n_pairs > 0
        and abs(mean_ns) <= tol_nostop
        and abs(mean_x2) <= tol_x2
        and abs(z_x2) <= tol_z
    )
    return {
        "n_seeds": int(n_seeds),
        "n_seeds_with_signals": len(seed_means_x2),
        "n_pairs": n_pairs,
        "total_trades": len(all_rs_x2),
        "mean_ret_r": round(mean_x2, 6),
        "mean_x2_r": round(mean_x2, 6),
        "mean_nostop_r": float(mean_ns),
        "max_abs_pair_nostop_r": float(max_abs_pair_ns),
        "se_x2_pair_r": round(se_pair, 6),
        "se_x2_seed_r": round(se_seed, 6),
        "se_x2_r": round(eff_se, 6),
        "z_x2": round(z_x2, 4),
        "tol_x2": tol_x2,
        "tol_z": tol_z,
        "tol_nostop": tol_nostop,
        "passed": passed,
    }
