#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
D-60 Layer ③: Dynamic Fan Relay & Trend-Tail Detector (`s_fan_relay.py`)
Evaluates dynamic progression of the orthogonal fan chain around and after an S-trend entry `(f, s)` at bar `J`:
1. Pre-entry fan opening times `t_open(a, b)` & inter-gear cascade lags (`<= J`), plus speed ratio `rho = v_b / v_a`.
2. Trend-tail / over-extension warning at `J`:
   - Outer gears (`35/60`, `60/120`) expanding while intermediate background gear (`10/20` or `20/35`) is already shrinking,
   - or extreme `dist(C, MA60) >= 3.2 ATR` with inner gear stalling (`dg3 < 0.05` or `rho >= 0.85`).
3. Post-entry delayed relay & `Safe_Pyramiding` (`t in [J+1 .. J+post_horizon]`):
   - First newly-opened orthogonal gear `(a, b)` after `J`,
   - Previous gear health check (`g_prev >= 0.15 ATR` and `dg3_prev >= -0.03 ATR`; if `dg3_prev < -0.05`, flag post-tail divergence),
   - `Safe_Pyramiding`: `prev_healthy == True` and `unrealized_atr >= 0.45` (prior layers move to breakeven so total unhedged risk does not increase).
"""
from __future__ import annotations

import glob
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from s_background_scorer_v2_frozen import (
    BG_MAS,
    ORTHO_GEARS,
    _check_pair_fan,
    _ensure_ma,
    _get_atr_array,
    score_s_background,
)


def find_fan_open_bar(
    ser: Dict[str, Any],
    a: int,
    b: int,
    side: int,
    t_eval: int,
    atr_norm: float,
    lookback: int = 50,
) -> Optional[int]:
    """Find the recent bar index where MA pair `(a, b)` began actively opening in trend direction."""
    ma_a = _ensure_ma(ser, a)
    ma_b = _ensure_ma(ser, b)
    if t_eval < 5 or not np.isfinite(ma_a[t_eval]) or not np.isfinite(ma_b[t_eval]):
        return None
    t0 = max(5, t_eval - lookback)
    g = np.array([side * float(ma_a[t] - ma_b[t]) / atr_norm for t in range(t0, t_eval + 1)], dtype=float)
    va = np.array([side * float(ma_a[t] - ma_a[t - 1]) / atr_norm for t in range(t0, t_eval + 1)], dtype=float)
    if np.isnan(g[-4:]).any() or float(g[-1]) < 0.05:
        return None

    k_open = 0
    for k in range(len(g) - 1, 0, -1):
        if not np.isfinite(g[k - 1]) or float(g[k - 1]) <= 0.02:
            k_open = k
            break
    t_cross = t0 + k_open
    valid_g = np.where(np.isfinite(g), g, 1e9)
    t_min = t0 + int(np.argmin(valid_g))
    t_start = max(t_cross, t_min)

    for t in range(max(t0 + 1, t_start), t_eval + 1):
        idx = t - t0
        if np.isfinite(g[idx]) and np.isfinite(g[idx - 1]) and g[idx] > 0.02 and (g[idx] - g[idx - 1]) > 0.01 and va[idx] > 0.0:
            return int(t)
    return int(t_start)


def _pair_speed_ratio(ser: Dict[str, Any], a: int, b: int, side: int, t: int, atr_norm: float) -> Optional[float]:
    """Compute speed ratio rho = v_b(t) / v_a(t) clipped to [0, 2.0]."""
    ma_a = _ensure_ma(ser, a)
    ma_b = _ensure_ma(ser, b)
    if t < 1 or not np.isfinite(ma_a[t]) or not np.isfinite(ma_b[t]) or not np.isfinite(ma_a[t - 1]) or not np.isfinite(ma_b[t - 1]):
        return None
    va = float(side * (ma_a[t] - ma_a[t - 1]) / atr_norm)
    vb = float(side * (ma_b[t] - ma_b[t - 1]) / atr_norm)
    if va <= 1e-4:
        return None
    return round(float(np.clip(vb / va, -1.0, 2.0)), 3)


def evaluate_fan_relay(
    ser: Dict[str, Any],
    J: int,
    f: int,
    s: int,
    side: int,
    tc: Optional[int] = None,
    t_peak: Optional[int] = None,
    bg_info: Optional[Dict[str, Any]] = None,
    atr_arr: Optional[np.ndarray] = None,
    post_horizon: int = 16,
) -> Dict[str, Any]:
    """
    Evaluate D-60 Layer ③ dynamic fan relay & trend-tail risk for signal `(f, s)` at `J`.
    """
    if atr_arr is None:
        atr_arr = _get_atr_array(ser)
    at_J = float(atr_arr[J]) if np.isfinite(atr_arr[J]) and atr_arr[J] > 0 else 1e-6
    if tc is not None:
        sl = atr_arr[max(0, tc) : J + 1]
        valid = sl[np.isfinite(sl) & (sl > 0)]
        atr_norm = float(np.median(valid)) if len(valid) > 0 else at_J
    else:
        atr_norm = at_J
    if not np.isfinite(atr_norm) or atr_norm <= 0:
        atr_norm = 1e-6

    # Build deduplicated chain starting from entry pair (f, s) followed by slower orthogonal gears
    slower_gears = [p for p in ORTHO_GEARS if p[0] >= s]
    chain: List[Tuple[int, int]] = [(f, s)] + [p for p in slower_gears if p != (f, s)]

    pre_chain: List[Dict[str, Any]] = []
    for a, b in chain:
        st = _check_pair_fan(ser, J, a, b, side, atr_norm)
        t_open = find_fan_open_bar(ser, a, b, side, J, atr_norm)
        rho_J = _pair_speed_ratio(ser, a, b, side, J, atr_norm)
        pre_chain.append({
            "pair": f"{a}/{b}",
            "a": a,
            "b": b,
            "t_open": t_open,
            "rel_open": (int(t_open - J) if t_open is not None else None),
            "fan_on_J": bool(st["fan_on"]),
            "g_J": st["g_J"],
            "dg3_J": st["dg3"],
            "rho_J": rho_J,
        })

    # Compute inter-gear lag bars across slower orthogonal gears that are open at J
    active_slower = [x for x in pre_chain if x["a"] >= s and x["fan_on_J"]]
    ordered_active_gears = [x for x in pre_chain if x["a"] >= s and x["t_open"] is not None]
    lags: List[Dict[str, Any]] = []
    non_decreasing_cascade = True
    for g0, g1 in zip(ordered_active_gears[:-1], ordered_active_gears[1:]):
        lag = int(g1["t_open"] - g0["t_open"])
        if lag < -2:
            non_decreasing_cascade = False
        lags.append({"from": g0["pair"], "to": g1["pair"], "lag_bars": lag})

    # Pre-entry trend-tail / over-extension check at J
    fan_map = {x["pair"]: x for x in pre_chain}
    for a, b in ORTHO_GEARS:
        k = f"{a}/{b}"
        if k not in fan_map:
            st = _check_pair_fan(ser, J, a, b, side, atr_norm)
            fan_map[k] = {
                "pair": k,
                "a": a,
                "b": b,
                "t_open": find_fan_open_bar(ser, a, b, side, J, atr_norm),
                "fan_on_J": bool(st["fan_on"]),
                "g_J": st["g_J"],
                "dg3_J": st["dg3"],
                "rho_J": _pair_speed_ratio(ser, a, b, side, J, atr_norm),
            }

    inner_bg_key = {5: "10/20", 10: "20/35", 20: "35/60"}.get(f, "35/60")
    inner_dg3 = fan_map[inner_bg_key]["dg3_J"]
    outer_keys = ("35/60", "60/120") if f < 20 else ("60/120",)
    outer_expanding = any(
        (fan_map[ok]["dg3_J"] is not None and float(fan_map[ok]["dg3_J"]) > 0.03)
        for ok in outer_keys
    )
    ma60 = _ensure_ma(ser, 60)
    C = np.asarray(ser["C"], dtype=float)
    dist60_J = float(side * (C[J] - ma60[J]) / atr_norm) if np.isfinite(ma60[J]) else 0.0
    stall_key = "20/35" if f < 20 else "35/60"
    inner_stalling = (
        fan_map[stall_key]["dg3_J"] is not None and float(fan_map[stall_key]["dg3_J"]) < 0.05
    ) or (
        fan_map[stall_key]["rho_J"] is not None and float(fan_map[stall_key]["rho_J"]) >= 0.85
    )

    tail_reasons: List[str] = []
    if outer_expanding and inner_dg3 is not None and float(inner_dg3) < -0.02:
        tail_reasons.append(f"outer_open_while_{inner_bg_key}_shrink({inner_dg3:+.2f})")
    if dist60_J >= 3.2 and inner_stalling:
        tail_reasons.append(f"overextended_dist60({dist60_J:+.2f})_{stall_key}_stall")
    tail_warning = len(tail_reasons) > 0

    # Pre-entry regime classification
    tc_ref = int(tc) if tc is not None else (J - 12)
    recent_slower = [x for x in active_slower if x["t_open"] is not None and int(x["t_open"]) >= J - 25]
    pre_tc_slower = [x for x in active_slower if x["t_open"] is not None and int(x["t_open"]) < tc_ref]
    if tail_warning:
        relay_regime = "TAIL_WARNING"
    elif len(recent_slower) >= 2 and non_decreasing_cascade:
        relay_regime = "FRESH_CASCADE"
    elif len(active_slower) >= 2 and len(pre_tc_slower) >= 1:
        relay_regime = "CRUISE_RAINBOW"
    elif len(active_slower) >= 2:
        relay_regime = "MULTI_FAN_ACTIVE"
    else:
        relay_regime = "EARLY_SEED"

    # Post-entry scan t in [J+1 .. J+post_horizon] for 2-step relay pyramiding & true tail divergence
    unopened_gears = [p for p in slower_gears if not fan_map[f"{p[0]}/{p[1]}"]["fan_on_J"]]
    bars_all = ser["prep"]["_bars"]
    ma3 = _ensure_ma(ser, 3)
    ma10 = _ensure_ma(ser, 10)
    armed_gears: Dict[Tuple[int, int], Tuple[int, Tuple[int, int]]] = {}
    rejected_gears = set()
    first_post_add: Optional[Dict[str, Any]] = None
    first_safe_add: Optional[Dict[str, Any]] = None
    first_post_tail: Optional[Dict[str, Any]] = None
    max_unrealized_post = 0.0

    t_end = min(int(ser["n"]) - 1, J + post_horizon)
    for t in range(J + 1, t_end + 1):
        rel = int(t - J)
        unreal_atr = float(side * (C[t] - C[J]) / atr_norm)
        max_unrealized_post = max(max_unrealized_post, unreal_atr)

        # Step A: Check newly-opened orthogonal gears for armed status vs true tail divergence
        for idx_g, p in enumerate(slower_gears):
            if p not in unopened_gears:
                continue
            st_cur = _check_pair_fan(ser, t, p[0], p[1], side, atr_norm)
            if not st_cur["fan_on"]:
                continue
            prev_p = (f, s) if idx_g == 0 else slower_gears[idx_g - 1]
            st_prev = _check_pair_fan(ser, t, prev_p[0], prev_p[1], side, atr_norm)
            g_prev_t = float(st_prev["g_J"]) if st_prev["g_J"] is not None else -99.0
            dg3_prev_t = float(st_prev["dg3"]) if st_prev["dg3"] is not None else -99.0
            va_prev_t = float(st_prev["va_J"]) if st_prev["va_J"] is not None else -99.0

            if p not in armed_gears and p not in rejected_gears:
                is_true_tail = bool(
                    prev_p[0] >= 10
                    and rel >= 3
                    and dg3_prev_t < -0.05
                    and (va_prev_t <= 0.02 or g_prev_t <= 0.35)
                )
                if is_true_tail:
                    rejected_gears.add(p)
                    tail_ev = {
                        "rel_bar": rel,
                        "t_bar": int(t),
                        "outer_pair": f"{p[0]}/{p[1]}",
                        "outer_dg3": st_cur["dg3"],
                        "prev_pair": f"{prev_p[0]}/{prev_p[1]}",
                        "prev_g": st_prev["g_J"],
                        "prev_dg3": st_prev["dg3"],
                        "unrealized_atr": round(unreal_atr, 2),
                    }
                    if first_post_tail is None:
                        first_post_tail = tail_ev
                    if first_post_add is None:
                        first_post_add = {
                            "rel_bar": rel,
                            "t_bar": int(t),
                            "arm_rel": None,
                            "pair": f"{p[0]}/{p[1]}",
                            "g_pair": st_cur["g_J"],
                            "dg3_pair": st_cur["dg3"],
                            "prev_pair": f"{prev_p[0]}/{prev_p[1]}",
                            "prev_g": st_prev["g_J"],
                            "prev_dg3": st_prev["dg3"],
                            "prev_healthy": False,
                            "post_tail_divergence": True,
                            "unrealized_atr": round(unreal_atr, 2),
                            "safe_to_add": False,
                        }
                elif g_prev_t >= 0.15 and dg3_prev_t >= -0.05:
                    armed_gears[p] = (rel, prev_p)
                    if first_post_add is None:
                        first_post_add = {
                            "rel_bar": rel,
                            "t_bar": int(t),
                            "arm_rel": rel,
                            "pair": f"{p[0]}/{p[1]}",
                            "g_pair": st_cur["g_J"],
                            "dg3_pair": st_cur["dg3"],
                            "prev_pair": f"{prev_p[0]}/{prev_p[1]}",
                            "prev_g": st_prev["g_J"],
                            "prev_dg3": st_prev["dg3"],
                            "prev_healthy": True,
                            "post_tail_divergence": False,
                            "unrealized_atr": round(unreal_atr, 2),
                            "safe_to_add": False,
                        }

        # Step B: Wait for post-arm pullback pause + MA3/MA5 turn or trend Good-K trigger (and no MA5/10 cap)
        if armed_gears and first_safe_add is None and rel >= 2 and t >= 3:
            b0, bm1, bm2 = bars_all[t], bars_all[t - 1], bars_all[t - 2]
            o0, h0, l0, c0 = float(b0["open"]), float(b0["high"]), float(b0["low"]), float(b0["close"])
            body0 = float(side * (c0 - o0) / atr_norm)
            bodym1 = float(side * (float(bm1["close"]) - float(bm1["open"])) / atr_norm)
            bodym2 = float(side * (float(bm2["close"]) - float(bm2["open"])) / atr_norm)
            anti_wick = ((h0 - max(o0, c0)) if side == -1 else (min(o0, c0) - l0)) / atr_norm
            close_near_ext = ((c0 - l0) if side == -1 else (h0 - c0)) / max(h0 - l0, 1e-9)

            ma5 = ser["M"][5]
            v3_0 = float(side * (ma3[t] - ma3[t - 1]) / atr_norm)
            v3_m1 = float(side * (ma3[t - 1] - ma3[t - 2]) / atr_norm)
            v3_m2 = float(side * (ma3[t - 2] - ma3[t - 3]) / atr_norm)
            dv3 = v3_0 - v3_m1
            v5_0 = float(side * (ma5[t] - ma5[t - 1]) / atr_norm) if np.isfinite(ma5[t]) else 0.0
            v5_m1 = float(side * (ma5[t - 1] - ma5[t - 2]) / atr_norm) if np.isfinite(ma5[t - 1]) else 0.0
            dv5 = v5_0 - v5_m1
            v10_0 = float(side * (ma10[t] - ma10[t - 1]) / atr_norm) if np.isfinite(ma10[t]) else 0.0
            g5_10 = float(side * (ma5[t] - ma10[t]) / atr_norm) if (np.isfinite(ma5[t]) and np.isfinite(ma10[t])) else 0.0
            dist10_close = float(side * (c0 - ma10[t]) / atr_norm) if np.isfinite(ma10[t]) else 0.0
            dist10_open = float(side * (o0 - ma10[t]) / atr_norm) if np.isfinite(ma10[t]) else 0.0

            # Fast/mid MAs must NOT form a counter-trend cap ("上盖/下盖", e.g. R03 +13 where v10 < 0 and g5/10 < 0)
            no_upper_cap = bool(v10_0 >= -0.01 and g5_10 >= -0.15)
            had_pullback = bool(v3_m1 <= 0.06 or v3_m2 <= 0.03 or bodym1 <= 0.0 or bodym2 <= 0.0)
            dist10_ok = bool(dist10_close <= 1.85 or dist10_open <= 1.15)

            # Pathway 1: Standard MA3 turn + trend body
            ma3_turn_ok = bool(
                v3_0 >= 0.10
                and dv3 >= 0.06
                and (v3_m1 <= 0.03 or bodym1 < 0.0)
                and 0.25 <= body0 <= 1.95
            )
            # Pathway 2: Pullback to MA10 with MA5 turning back in trend direction + trend body (e.g. R06 +8)
            ma5_turn_ok = bool(
                v5_0 >= 0.06
                and dv5 >= 0.06
                and v5_m1 <= 0.02
                and 0.25 <= body0 <= 1.35
                and close_near_ext <= 0.25
                and dist10_close <= 0.85
            )
            # Pathway 3: Trend Good-K (long rejection wick off MA5/10 closing near extreme, e.g. R05 +7)
            goodk_wick_ok = bool(
                anti_wick >= 0.65
                and close_near_ext <= 0.18
                and 0.12 <= body0 <= 1.35
                and dv3 >= 0.04
                and v5_0 >= 0.04
                and dist10_close <= 0.85
            )

            if no_upper_cap and had_pullback and dist10_ok and unreal_atr >= 0.45 and (ma3_turn_ok or ma5_turn_ok or goodk_wick_ok):
                for p, (arm_rel, prev_p) in armed_gears.items():
                    if rel < arm_rel or (rel == arm_rel and not (v3_m2 <= 0.0 or bodym2 < 0.0)):
                        continue
                    st_c = _check_pair_fan(ser, t, p[0], p[1], side, atr_norm)
                    st_p = _check_pair_fan(ser, t, prev_p[0], prev_p[1], side, atr_norm)
                    g_p = float(st_p["g_J"]) if st_p["g_J"] is not None else -99.0
                    dg3_p = float(st_p["dg3"]) if st_p["dg3"] is not None else -99.0
                    if st_c["fan_on"] and g_p >= 0.15 and dg3_p >= -0.05:
                        first_safe_add = {
                            "rel_bar": rel,
                            "t_bar": int(t),
                            "arm_rel": int(arm_rel),
                            "pair": f"{p[0]}/{p[1]}",
                            "g_pair": st_c["g_J"],
                            "dg3_pair": st_c["dg3"],
                            "prev_pair": f"{prev_p[0]}/{prev_p[1]}",
                            "prev_g": st_p["g_J"],
                            "prev_dg3": st_p["dg3"],
                            "prev_healthy": True,
                            "post_tail_divergence": False,
                            "unrealized_atr": round(unreal_atr, 2),
                            "body_atr": round(body0, 2),
                            "v3": round(v3_0, 3),
                            "dist10": round(dist10_close, 2),
                            "safe_to_add": True,
                        }
                        break

    bg_layers = int(bg_info["layers"]) if bg_info is not None else 1
    if tail_warning:
        initial_layers = min(bg_layers, 1) if bg_layers > 0 else 0
        max_layers = initial_layers
        relay_action = "TAIL_CAP"
    else:
        initial_layers = bg_layers
        if 0 < initial_layers < 3 and first_safe_add is not None:
            max_layers = initial_layers + 1
            relay_action = "SAFE_PYRAMID_ADD"
        elif first_post_tail is not None and (first_post_add is None or first_post_add["post_tail_divergence"]):
            max_layers = initial_layers
            relay_action = "POST_TAIL_REJECT"
        elif armed_gears:
            max_layers = initial_layers
            relay_action = "WAIT_SAFE_STOP"
        else:
            max_layers = initial_layers
            relay_action = "HOLD_INITIAL"

    return {
        "pair": f"{f}/{s}",
        "J": int(J),
        "atr_norm": round(atr_norm, 4),
        "dist60_J": round(dist60_J, 2),
        "pre_chain": pre_chain,
        "cascade_lags": lags,
        "non_decreasing_cascade": bool(non_decreasing_cascade),
        "tail_warning": bool(tail_warning),
        "tail_reasons": tail_reasons,
        "relay_regime": relay_regime,
        "unopened_gears": [f"{a}/{b}" for a, b in unopened_gears],
        "first_post_add": first_post_add,
        "first_safe_add": first_safe_add,
        "first_post_tail": first_post_tail,
        "max_unrealized_post": round(max_unrealized_post, 2),
        "bg_layers": bg_layers,
        "initial_layers_at_J": initial_layers,
        "max_layers_with_relay": max_layers,
        "relay_action": relay_action,
    }


if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[3]
    R93_DIR = Path(__file__).resolve().parent
    R92_DIR = ROOT / "e08_backtest/runs/2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity"
    sys.path.insert(0, str(R93_DIR))

    spec87 = importlib.util.spec_from_file_location(
        "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
    )
    r87 = importlib.util.module_from_spec(spec87)
    spec87.loader.exec_module(r87)

    spec76 = importlib.util.spec_from_file_location(
        "r76", ROOT / "e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/run.py"
    )
    r76 = importlib.util.module_from_spec(spec76)
    spec76.loader.exec_module(r76)

    from make_round7 import build_software_cut_bars
    from s_curve_detector import check_s_trend_signal

    benchmarks_out: List[Dict[str, Any]] = []
    print("=== 1. 6 Core Positive Benchmark Samples (Layer 3 Fan Relay) ===")
    for sid, f, s in [
        ("S-0005", 5, 10),
        ("S-0391", 5, 10),
        ("S-0388", 10, 20),
        ("S-0376", 10, 20),
        ("S-0393", 10, 20),
        ("S-0030", 20, 35),
    ]:
        fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-0012*/系统记录/samples/{sid}.json"))[0]
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        bars = r76.load_frozen_snapshot_bars(d.get("snapshot_path", ""))
        ser = r87.build_series(bars, set(BG_MAS))
        J = r87.find_bar(ser, int(d["main_judgment_time"]), exact=False)
        side = 1 if str(d.get("direction", "")).lower() == "long" else -1
        pv = r87.PairView(ser, f, s, side)
        s_res, s_rsn = check_s_trend_signal(ser, pv, J, f, s, side, mode="either", max_entry_body_atr=2.0)
        assert s_res is not None, f"{sid} failed Layer-1 S gate: {s_rsn}"
        bg = score_s_background(
            ser, J, f, s, side, s_res["tc"], s_res["t_peak"], s_res["t_trough"], s_gate_ok=True, atr_arr=pv.A
        )
        relay = evaluate_fan_relay(
            ser, J, f, s, side, tc=s_res["tc"], t_peak=s_res["t_peak"], bg_info=bg, atr_arr=pv.A, post_horizon=16
        )
        benchmarks_out.append({
            "sample_id": sid,
            "symbol": d.get("symbol", ""),
            "tf": d.get("timeframe", ""),
            "pair": f"{f}/{s}",
            "side": side,
            "J": J,
            "s_gate": s_res,
            "background": bg,
            "relay": relay,
        })
        opens = {x["pair"]: x["rel_open"] for x in relay["pre_chain"]}
        print(
            f"  {sid} ({f}/{s}, J={J}): regime={relay['relay_regime']} action={relay['relay_action']} "
            f"L={relay['bg_layers']}->{relay['initial_layers_at_J']}->{relay['max_layers_with_relay']} "
            f"dist60={relay['dist60_J']:+.2f} rel_open={opens} safe_add={relay['first_safe_add']}"
        )

    # Evaluate on all 72 charts of Round 6 + Round 7 + m2_fractal_v0 checks at J-2, J-1, J
    r6_keys = json.loads((R92_DIR / "round6_key.json").read_text(encoding="utf-8"))
    r6_lbls = {it["id"]: it for it in json.loads((R92_DIR / "round6_labels.json").read_text(encoding="utf-8"))["items"]}
    r7_keys = json.loads((R93_DIR / "round7_key.json").read_text(encoding="utf-8"))
    r7_lbls = {it["id"]: it for it in json.loads((R93_DIR / "round7_labels.json").read_text(encoding="utf-8"))["items"]}

    cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def get_s(sym: str, tf: str) -> Dict[str, Any]:
        if (sym, tf) not in cache:
            cid = f"tianqin:{sym}"
            if tf.startswith("s"):
                s15 = get_s(sym, "15m")
                grp = {"s30m": 2, "s60m": 4, "s120m": 8}[tf]
                ser = r87.build_series(build_software_cut_bars(s15["prep"]["_bars"], grp), set(BG_MAS))
            else:
                ser = r87.load_series(cid, tf, set(BG_MAS))
            cache[(sym, tf)] = ser
        return cache[(sym, tf)]

    charts_out: List[Dict[str, Any]] = []
    for rnd, keys, lbls in [(6, r6_keys, r6_lbls), (7, r7_keys, r7_lbls)]:
        for k in keys:
            idx = int(k["id"])
            lb = lbls[idx]
            chips = lb.get("chips", [])
            morph_ok = 1 if (lb["choice"] in (None, "yes") or chips == ["入场K太猛/不敢追"]) else 0
            overall_ok = 1 if (lb["choice"] in (None, "yes") and "入场K太猛/不敢追" not in chips) else 0
            ser = get_s(k["symbol"], k["tf"])
            f, s, side = int(k["pf"]), int(k["ps"]), int(k["direction"])
            J, tc, t_peak, t_trough = int(k["J"]), int(k["tc"]), int(k["t_peak"]), int(k["t_trough"])
            pv = r87.PairView(ser, f, s, side)

            # Layer 1 checks across bar0, m1(-1), m2_fractal_v0(-2..-0)
            _, rb0 = check_s_trend_signal(ser, pv, J, f, s, side, mode="bar0_preturn_filtered", max_entry_body_atr=1.45)
            _, rm1 = check_s_trend_signal(ser, pv, J - 1, f, s, side, mode="m1_preturn", max_entry_body_atr=1.45)
            m2_hits: Dict[str, Any] = {}
            for rel in (-2, -1, 0):
                res_m2, rsn_m2 = check_s_trend_signal(ser, pv, J + rel, f, s, side, mode="m2_fractal_v0")
                m2_hits[f"{rel:+d}"] = {"ok": res_m2 is not None, "reason": rsn_m2, "detail": res_m2}

            bg = score_s_background(ser, J, f, s, side, tc, t_peak, t_trough, s_gate_ok=True, atr_arr=pv.A)
            relay = evaluate_fan_relay(
                ser, J, f, s, side, tc=tc, t_peak=t_peak, bg_info=bg, atr_arr=pv.A, post_horizon=16
            )
            charts_out.append({
                "tag": f"R{rnd}#{idx:02d}",
                "round": rnd,
                "id": idx,
                "symbol": k["symbol"],
                "tf": k["tf"],
                "pair": f"{f}/{s}",
                "f": f,
                "s": s,
                "side": side,
                "J": J,
                "tc": tc,
                "t_peak": t_peak,
                "t_trough": t_trough,
                "morph_ok": morph_ok,
                "overall_ok": overall_ok,
                "s_gate_b0m1": (rb0 == "OK" or rm1 == "OK"),
                "m1_at_m1": (rm1 == "OK"),
                "m2_hits": m2_hits,
                "background": bg,
                "relay": relay,
            })

    ok_charts = [c for c in charts_out if c["morph_ok"] == 1]
    regime_cnt = Counter(c["relay"]["relay_regime"] for c in ok_charts)
    action_cnt = Counter(c["relay"]["relay_action"] for c in ok_charts)
    m2_ok_any = sum(1 for c in ok_charts if any(v["ok"] for v in c["m2_hits"].values()))
    m2_no_any = sum(1 for c in charts_out if c["morph_ok"] == 0 and any(v["ok"] for v in c["m2_hits"].values()))

    print("\n=== 2. Round 6 + Round 7 (37 morph_OK charts) Layer 3 Relay Distribution ===")
    print(f"  Regimes: {dict(regime_cnt)}")
    print(f"  Actions: {dict(action_cnt)}")
    print(f"  m2_fractal_v0 hits in [-2..0]: morph_ok={m2_ok_any}/{len(ok_charts)}, morph_no={m2_no_any}/{len(charts_out)-len(ok_charts)}")
    for act in ("SAFE_PYRAMID_ADD", "POST_TAIL_REJECT", "TAIL_CAP", "WAIT_SAFE_STOP"):
        tags = [c["tag"] for c in ok_charts if c["relay"]["relay_action"] == act]
        print(f"  {act}: {tags}")

    payload = {
        "benchmarks": benchmarks_out,
        "charts_72": charts_out,
        "summary_37_morph_ok": {
            "total": len(ok_charts),
            "regime_counts": dict(regime_cnt),
            "action_counts": dict(action_cnt),
            "m2_hits_in_morph_ok": m2_ok_any,
            "m2_hits_in_morph_no": m2_no_any,
        },
    }
    out_json = R93_DIR / "s_fan_relay_eval.json"
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved {out_json}")
