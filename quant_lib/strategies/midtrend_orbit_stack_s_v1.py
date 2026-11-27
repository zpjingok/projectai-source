"""策略薄组装配方：四层趋势轨道叠加（`ma2035_orbit_v2`）× 中途轻装快 S 弯+好 K（`midtrend_fast_s_v1`）× 轨道离场（`orbit_rail_exit_v1`）。

定位与模块解耦（D-72 / D-75 / D-78 / D-80）：
  1. `REGIME_FN` / `REGIME_GATE_FN`：调用 `quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py`
     （`50/60` 窄底 + `120/168` 窄底 + `35` 成轨/成S + `20-35` 轨道 `F2_LinearParallel_Channel`），并标记同级 `Evo2` 重合点。
  2. `ENTRY_FN`：调用 `quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py`
     （`SMA5_GK ∪ SMA10_SYNC_GK`，微回调极值外 `1t` 因果止损 `>= 8t`）。
  3. `EXIT_FN`：调用 `quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v1.py`（默认 `ORX3_Post15R_RailBreak_Ratchet`，可配置）。
  4. 仅作研究组合与 Gate 3 沙盒配方，未获 ZPJ 授权前不接入 `live_monitor/`。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (
    scan_midtrend_fast_s_entries,
)
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2
from quant_lib.entries.s_curve import v2_core
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v1 import (
    precompute_orbit_exit_context,
    simulate_orbit_rail_exit_causal,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    STK_T3_DUAL_FLOOR_ORBIT,
    precompute_four_layer_stack_v2_context,
    scan_four_layer_stack_v2_for_side,
)

STRATEGY_ID = "strat_midtrend_orbit_stack_s_v1"
LABEL = "四层轨道叠加·中途快S弯好K(v1)"
START_DATE = "2026-11-27"
TIMEFRAMES = ("15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "ORBIT_RAIL_RATCHET_V1"

STACK_GATE_MODE = "stacked_t2_t3"  # "dual_floor_t3" | "stacked_t2_t3" | "any_orbit_t1_t3"
EXIT_POLICY = "ORX3_Post15R_RailBreak_Ratchet"
EXCLUDE_EVO2_PM2 = True
MIN_STOP_TICKS = 8.0


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    _ = bars_by_tf
    n = len(bars)
    if n < 190:
        return {"ready": False}
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return {"ready": False}

    o, h, l, c = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tf_sec = int(v2_core._TF_SECONDS.get(tf, 3600))
    times_c = times_open + tf_sec

    sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
    ox_ctx = precompute_orbit_exit_context(o, h, l, c, shared_orb_v2_ctx=sctx["orb2035_ctx"])

    evo_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    if EXCLUDE_EVO2_PM2:
        evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=20)
        for ev in evo_res["events"]:
            jv, sdv = int(ev["j"]), int(ev["side"])
            lo = max(0, jv - 2)
            hi = min(n, jv + 3)
            evo_mask[sdv][lo:hi] = True

    cost_info = {
        "tick": tick,
        "pure_1t_price": tick,
        "pure_2t_price": 2.0 * tick,
        "d57_price": tick,
        "d57_on_price": tick,
    }
    return {
        "ready": True,
        "symbol": symbol,
        "tf": tf,
        "n": n,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "times_open": times_open,
        "times_c": times_c,
        "tick": tick,
        "cost_info": cost_info,
        "stack_ctx": sctx,
        "ox_ctx": ox_ctx,
        "evo_pm2_mask": evo_mask,
    }


def REGIME_GATE_FN(raw_sig: dict[str, Any], regime_ctx: dict[str, Any]) -> bool:
    if not regime_ctx.get("ready"):
        return False
    j = int(raw_sig["sig_idx"])
    sd = int(raw_sig["side"])
    if EXCLUDE_EVO2_PM2 and bool(regime_ctx["evo_pm2_mask"][sd][j]):
        return False
    d = scan_four_layer_stack_v2_for_side(
        regime_ctx["stack_ctx"], sd, formulation="F2_LinearParallel_Channel"
    )
    if STACK_GATE_MODE == "dual_floor_t3":
        return int(d["stack_tier"][j]) == STK_T3_DUAL_FLOOR_ORBIT
    if STACK_GATE_MODE == "any_orbit_t1_t3":
        return bool(d["is_any_orbit_trend"][j])
    return bool(d["is_stacked_trend"][j])


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    if len(bars) < 190:
        return []
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return []
    o, h, l, c = bars_to_ohlc(bars)
    evs = scan_midtrend_fast_s_entries(o, h, l, c, tick=tick, min_stop_ticks=MIN_STOP_TICKS)
    out: list[dict[str, Any]] = []
    for e in evs:
        j = int(e["j"])
        out.append({
            "sig_idx": j,
            "side": int(e["side"]),
            "entry_price": float(c[j]),
            "stop_price": float(e["sl_price"]),
            "scale_f": int(e["scale_f"]),
            "scale_m": int(e["scale_m"]),
            "trig": str(e["trig_kind"]),
        })
    return out


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _ = (bars, prep_micro, bars_by_tf)
    assert regime_ctx is not None and regime_ctx.get("ready")
    j = int(tr["sig_idx"])
    sd = int(tr["side"])
    sl_p = float(tr["stop_price"])
    c_j = float(regime_ctx["c"][j])
    rk = abs(c_j - sl_p)
    return simulate_orbit_rail_exit_causal(
        regime_ctx["ox_ctx"],
        j,
        int(regime_ctx["n"]) - 1,
        sd,
        sl_p,
        rk,
        regime_ctx["cost_info"],
        regime_ctx["times_c"],
        policy=EXIT_POLICY,
        scale_f=int(tr.get("scale_f", 5)),
        scale_m=int(tr.get("scale_m", 10)),
    )
