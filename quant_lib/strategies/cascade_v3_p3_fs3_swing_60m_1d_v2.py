r"""策略组装配方（D-73 / D-81 预备役波段轨 v2）：四灯级联 v3 (`F1`) · 波段中后段 `P3_FS3` + `ORX6` (`60m..1d`)。

定位、数学公式与实证依据（`Run 257` · `F-202` · `D-72 / D-73 / D-75 / D-77 / D-78 / D-80 / D-81`）：
  在 15 品种非贵金属主池（剔除 `SHFE.au / ag`）`Design_2025_2026` 固定 `RTG_v1` 入场与 `ORX6` 离场的
  正交单变量消融中全面通过 `D-81` 验收（`Swing Cap8 +286.07R [+28.19R]`, `MaxDD 49.10R [-8.89R]`,
  `MAR_R 3.093`, `ExTop2 +127.87R`, `Symbol_Median +16.27R`, `Bucket_D 99.8%`）。
  相比 `v1` (`cascade_v2_p3_fs3_swing_60m_1d_v1.py`) 仅升级状态层至冻结 `ma_cascade_v3.py`
  (`F1_ConflictRelease_CoilClean`, 零新增滞回参数)：
  1. **全阶段屏蔽未突破压缩箱体 (`use_full_coil_block`)**：任意阶段处于 `BC1_ACTIVE_COIL` 时暂停发射信号，
     将 `Swing` 箱内磨损单从 `94` 笔清零至 `0` 笔；
  2. **滞后 `120/168` 假冲突因果解锁 (`use_conflict_release`)**：对面 `50/60` 压制消失且 `act_2035` 激活、
     $\sigma(C_t - \text{MA}_{60,t}) > 0 \land \sigma(\text{MA}_{20,t} - \text{MA}_{60,t}) > 0 \land u_{35,t} > 0$ 时释放假冲突；
  3. **门控集 (`midbridge_t25_t3_cs6`)**：
     $$G_{\text{p3,v3}}(j, \sigma) = \big(B_{j,\sigma} \lor G_{j,\sigma} \lor Q_{j,\sigma}\big) \land \neg \text{Coil}_{j} \land \neg \text{Evo2\_PM2}_{j,\sigma}$$
     其中 $S_j=5 \to \text{RTG\_F1\_Pocket}$，$S_j \in \{6, 7\} \to \text{RTG\_F2\_TwoBar}$，统一挂载 `ORX6_OrbitHold_PuffV1_Baton`。
"""
from __future__ import annotations

from collections import OrderedDict
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (  # noqa: E402
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    precompute_rail_touch_goodk_context,
    scan_rail_touch_goodk_entries,
)
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (  # noqa: E402
    precompute_orbit_exit_v2_context,
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v3 import (  # noqa: E402
    CSV3_5_BRIDGE_60120_T25,
    CSV3_6_GRAND_120168_T3,
    CSV3_7_SQUAT_FLOOR_RESUME_CS6,
    precompute_ma_cascade_v3_context,
    scan_ma_cascade_v3_for_side,
)
from quant_lib.strategies.cascade_v2_fs3_core_15m_1d_v1 import (  # noqa: E402
    MAX_RISK_ATR,
    STAGE_SPEC_MODE,
    _strict_close_ts_bar,
)
from quant_lib.strategies.midtrend_cascade_v2_orx6_v1 import (  # noqa: E402
    MIN_SMALL_TF_ATR_TICKS,
    MIN_STOP_TICKS,
    evaluate_cascade_v2_route_bar,
)
from quant_lib.strategies.midtrend_cascade_v2_routed_exit_rtg_v1 import (  # noqa: E402
    resolve_stage_routed_exit_policy,
)
from quant_lib.strategies.midtrend_cascade_v2_stage_spec_v1 import (  # noqa: E402
    select_stage_specialized_source,
)

STRATEGY_ID = "cand_cascade_v3_p3_fs3_swing_60m_1d_v2"
LABEL = "cand_cascade_v3_p3_fs3_swing_60m_1d_v2"
START_DATE = "2026-12-01"
TIMEFRAMES = ("60m", "120m", "240m", "1d")
EXIT_SCHEME = "OrbitRail_ORX6_Baton"

CASCADE_V3_FORMULATION = "F1_ConflictRelease_CoilClean"
ROUTE_MODE = "midbridge_t25_t3_cs6"
EXIT_ROUTING_MODE = "uniform_orx6"

_BUNDLE_CACHE: "OrderedDict[tuple[Any, ...], dict[str, Any]]" = OrderedDict()
_BUNDLE_CACHE_MAX = 8


def _format_v3_note(casc_state: int, scale_f: int, scale_m: int, stop_t: int) -> str:
    if casc_state == CSV3_5_BRIDGE_60120_T25:
        st_lbl = "[T2.5_Bridge RTG_F1]"
    elif casc_state == CSV3_6_GRAND_120168_T3:
        st_lbl = "[T3_Grand RTG_F2]"
    elif casc_state == CSV3_7_SQUAT_FLOOR_RESUME_CS6:
        st_lbl = "[CS6_Squat RTG_F2]"
    else:
        st_lbl = f"[S{casc_state}]"
    return f"CascV3_F1 {st_lbl}({scale_f}-{scale_m}) ORX6 stop={stop_t}t"


def compute_cascade_v3_p3_scan_bundle(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute and LRU-cache `CascV3_F1 × RTG_v1 × ORX6` (`midbridge_t25_t3_cs6`) scan bundle."""
    n_bars = len(bars)
    tick_fallback = float(safe_tick(symbol, bars)) if bars else 1.0
    if not (math.isfinite(tick_fallback) and tick_fallback > 0.0):
        tick_fallback = 1.0
    if n_bars < 190:
        return {"ready": False, "tick": tick_fallback, "signals": [], "gated_keys": set(), "event_map": {}}
    tick = tick_fallback

    cache_key = (
        symbol,
        tf,
        n_bars,
        int(bars[0]["time"]),
        int(bars[-1]["time"]),
        float(bars[0]["close"]),
        float(bars[-1]["high"]),
        float(bars[-1]["low"]),
        float(bars[-1]["close"]),
    )
    cached = _BUNDLE_CACHE.get(cache_key)
    if cached is not None:
        _BUNDLE_CACHE.move_to_end(cache_key)
        return cached

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([_strict_close_ts_bar(b, tf) for b in bars], dtype=np.int64)

    sctx = precompute_four_layer_stack_v2_context(o_raw, h_raw, l_raw, c_raw)
    cctx = precompute_ma_cascade_v3_context(
        o_raw, h_raw, l_raw, c_raw, shared_stack_v2_ctx=sctx, include_ablations=False
    )
    ox2_ctx = precompute_orbit_exit_v2_context(o_raw, h_raw, l_raw, c_raw, shared_stack_v2_ctx=sctx)
    rtg_ctx = precompute_rail_touch_goodk_context(o_raw, h_raw, l_raw, c_raw)
    atr_eff = ox2_ctx["v1_ctx"]["stre_by_side"][1]["atr_eff"]

    evo_mask = {1: np.zeros(n_bars, dtype=bool), -1: np.zeros(n_bars, dtype=bool)}
    evo_res = evo2.scan_scurve_evolved_v2(o_raw, h_raw, l_raw, c_raw, times=times_open, mode="full_ab_it", min_j=20)
    for ev in evo_res["events"]:
        jv, sdv = int(ev["j"]), int(ev["side"])
        evo_mask[sdv][max(0, jv - 2) : min(n_bars, jv + 3)] = True

    d_by_sd = {
        1: scan_ma_cascade_v3_for_side(cctx, 1, formulation=CASCADE_V3_FORMULATION),
        -1: scan_ma_cascade_v3_for_side(cctx, -1, formulation=CASCADE_V3_FORMULATION),
    }

    evs_f1 = scan_rail_touch_goodk_entries(
        o_raw, h_raw, l_raw, c_raw,
        tick=tick, formulation=RTG_F1_RAIL_POCKET, min_stop_ticks=MIN_STOP_TICKS,
        max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
    )
    evs_f2 = scan_rail_touch_goodk_entries(
        o_raw, h_raw, l_raw, c_raw,
        tick=tick, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=MIN_STOP_TICKS,
        max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
    )

    merged_cands: dict[tuple[int, int], dict[str, Any]] = {}
    gated_keys: set[tuple[int, int]] = set()
    event_map: dict[tuple[int, int], dict[str, Any]] = {}

    for src_name, ev_list in (("rtg_f1", evs_f1), ("rtg_f2", evs_f2)):
        for e in ev_list:
            j = int(e["j"])
            sd = int(e["side"])
            if not (0 <= j < n_bars):
                continue
            d_sd = d_by_sd[sd]
            st_j = int(d_sd["cascade_state"][j])
            w1_j = bool(d_sd["is_wave1_ded_armed"][j])
            act_src = select_stage_specialized_source(st_j, w1_j, stage_spec_mode=STAGE_SPEC_MODE)
            if act_src != src_name:
                continue

            entry_p = float(c_raw[j])
            sl_p = float(e["sl_price"])
            risk = float(e["risk_denom"])
            if not (math.isfinite(entry_p) and entry_p > 0.0 and math.isfinite(sl_p) and sl_p > 0.0 and risk > 0.0):
                continue

            fp_i = int(e["scale_f"])
            mp_i = int(e["scale_m"])
            stop_t = int(round(risk / tick))
            pol = resolve_stage_routed_exit_policy(st_j, tf, exit_routing_mode=EXIT_ROUTING_MODE)
            note = _format_v3_note(st_j, fp_i, mp_i, stop_t)

            merged_cands[(j, sd)] = {
                "sig_idx": j,
                "entry_idx": j,
                "side": sd,
                "entry_p": entry_p,
                "sl_price": sl_p,
                "sl_p": sl_p,
                "risk": risk,
                "scale_f": fp_i,
                "scale_m": mp_i,
                "casc_state": st_j,
                "trig": f"{src_name}:{e['trig_kind']}",
                "note": note,
            }
            event_map[(j, sd)] = {
                "casc_state": st_j,
                "scale_f": fp_i,
                "scale_m": mp_i,
                "policy": pol,
            }

            atr_val = float(atr_eff[j])
            if (not bool(evo_mask[sd][j])) and math.isfinite(atr_val) and atr_val > 0.0:
                if evaluate_cascade_v2_route_bar(
                    d_sd,
                    j,
                    tf,
                    route_mode=ROUTE_MODE,
                    enforce_small_tf_snr=False,
                    atr_ticks=atr_val / tick,
                    min_small_tf_atr_ticks=MIN_SMALL_TF_ATR_TICKS,
                ):
                    gated_keys.add((j, sd))

    signals = [merged_cands[k] for k in sorted(merged_cands.keys(), key=lambda x: (x[0], -x[1]))]
    bundle = {
        "ready": True,
        "symbol": symbol,
        "tf": tf,
        "n_bars": n_bars,
        "times_c": times_c,
        "tick": tick,
        "cost_info": {
            "tick": tick,
            "pure_1t_price": tick,
            "pure_2t_price": 2.0 * tick,
            "d57_price": 1.2 * tick,
            "d57_on_price": 1.5 * tick,
        },
        "ox2_ctx": ox2_ctx,
        "d_by_sd": d_by_sd,
        "signals": signals,
        "gated_keys": gated_keys,
        "event_map": event_map,
    }
    _BUNDLE_CACHE[cache_key] = bundle
    while len(_BUNDLE_CACHE) > _BUNDLE_CACHE_MAX:
        _BUNDLE_CACHE.popitem(last=False)
    return bundle


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    _ = bars_by_tf
    return compute_cascade_v3_p3_scan_bundle(symbol, tf, bars)


def REGIME_GATE_FN(raw_sig: dict[str, Any], regime_ctx: dict[str, Any] | None) -> bool:
    if not regime_ctx or not regime_ctx.get("ready"):
        return False
    key = (int(raw_sig["sig_idx"]), int(raw_sig["side"]))
    return key in (regime_ctx.get("gated_keys") or set())


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    _ = bars_by_tf
    bundle = compute_cascade_v3_p3_scan_bundle(symbol, tf, bars)
    return [dict(s) for s in bundle["signals"]]


detect_signals = ENTRY_FN


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _ = (prep_micro, bars_by_tf)
    sym = str(tr.get("symbol") or tr.get("sym") or "")
    tf = str(tr.get("micro_tf") or "60m")
    n_bars = len(bars)
    if (
        regime_ctx is None
        or not regime_ctx.get("ready")
        or int(regime_ctx.get("n_bars", -1)) != n_bars
        or str(regime_ctx.get("symbol", "")) != sym
        or str(regime_ctx.get("tf", "")) != tf
    ):
        regime_ctx = compute_cascade_v3_p3_scan_bundle(sym, tf, bars)

    side = int(tr["side"])
    entry_idx = int(tr.get("entry_idx", tr.get("sig_idx", 0)))
    entry_p = float(tr.get("entry_p", tr.get("entry_price", bars[entry_idx]["close"])))
    sl_p = float(tr.get("sl_p", tr.get("sl_price", tr.get("stop_price"))))

    if entry_idx >= n_bars - 1:
        return {
            "exit_idx": entry_idx,
            "exit_time": int(bars[entry_idx]["time"]),
            "exit_price": round(entry_p, 4),
            "bars_held": 0,
            "breakeven_idx": None,
            "ret_r": 0.0,
            "net_1t_r": 0.0,
            "net_2t_r": 0.0,
            "exit_reason": "open_live_tail",
            "still_open": True,
            "status": "OPEN",
        }

    tick = float(regime_ctx.get("tick") or safe_tick(sym, bars))
    risk = float(tr.get("risk", max(tick, abs(entry_p - sl_p))))

    meta = (regime_ctx.get("event_map") or {}).get((entry_idx, side))
    if meta is not None:
        scale_f = int(meta["scale_f"])
        scale_m = int(meta["scale_m"])
        pol = str(meta["policy"])
    else:
        st_j = int(regime_ctx["d_by_sd"][side]["cascade_state"][entry_idx])
        scale_f = int(tr.get("scale_f", 10))
        scale_m = int(tr.get("scale_m", 20))
        pol = resolve_stage_routed_exit_policy(st_j, tf, exit_routing_mode=EXIT_ROUTING_MODE)

    strict_ts = tr.get("_strict_close_ts")
    times_c = (
        np.asarray(strict_ts, dtype=np.int64)
        if strict_ts is not None and len(strict_ts) == n_bars
        else regime_ctx["times_c"]
    )

    sim_raw = simulate_orbit_rail_exit_v2_causal(
        regime_ctx["ox2_ctx"],
        entry_idx,
        n_bars - 1,
        side,
        sl_p,
        risk,
        regime_ctx["cost_info"],
        times_c,
        policy=pol,
        scale_f=scale_f,
        scale_m=scale_m,
    )

    exit_idx = int(sim_raw["exit_idx"])
    reason = str(sim_raw["exit_reason"])
    still_open = bool(reason == "end_horizon" and exit_idx == (n_bars - 1))
    r_denom = max(risk, tick)
    gross_r = float(sim_raw["gross_r"])
    raw_exit_p = float(entry_p + side * gross_r * r_denom)

    return {
        "exit_idx": exit_idx,
        "exit_time": int(bars[exit_idx]["time"]),
        "exit_price": round(raw_exit_p, 4),
        "bars_held": int(sim_raw["bars_held"]),
        "breakeven_idx": sim_raw["breakeven_idx"],
        "ret_r": round(gross_r, 4),
        "net_1t_r": round(float(sim_raw["net_1t_r"]), 4),
        "net_2t_r": round(float(sim_raw["net_2t_r"]), 4),
        "exit_reason": "open_live_tail" if still_open else reason,
        "still_open": still_open,
        "status": "OPEN" if still_open else "CLOSED",
    }
