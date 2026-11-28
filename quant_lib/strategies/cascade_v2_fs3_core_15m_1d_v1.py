r"""策略组装配方（D-73 预备役核心轨）：四灯级联 v2·三档渐进正向分工 `FS3` × `A1a` 分阶段离场 (`15m..1d`)。

定位、数学公式与实证依据（`Run 252` · `F-197` · `D-68 / D-72 / D-73 / D-75 / D-77 / D-78 / D-80`）：
  保留全部 25 个既有冻结模块 SHA12 零改动，将 `Run 252` 在 `Core_15m_1d` 胜出并首次攻克 `20` 种子同门控随机的
  **`FS3_ThreeGear_FS_F1_F2 × X2_A1a_StateOnly_Routed`** 封装为预备役前向观察配方：
  1. **状态门控层 (`REGIME_FN` + `REGIME_GATE_FN`)**：
     调用冻结 [`ma_cascade_v2.py`](../regimes/ma_cascade_progression_fsm/ma_cascade_v2.py) (`399916ce4957`,
     `F2_TriGenesis_FluxAndBridge`)：
     $$G_{\text{core}}(j, \sigma, \text{tf}) = \Big(E_{j,\sigma} \lor B_{j,\sigma} \lor G_{j,\sigma} \lor \big(\mathbb{I}(\text{tf} \in \mathcal{T}_{\text{swing}}) \land Q_{j,\sigma}\big)\Big)
       \land \Big(\neg\mathbb{I}(\text{tf}=\text{15m}) \lor \frac{\text{ATR}^{\text{eff}}_j}{\text{tick}} \ge 15\Big)
       \land \neg \text{Evo2\_PM2}_{j,\sigma}$$
     其中 $E, B, G, Q$ 分别为初成轨 `CSV2_3_Early_T1`、`60-120` 承接桥 `CSV2_5_T25`、`120-168` 大成轨 `CSV2_6_T3`
     与波段深蹲重启 `CSV2_7_CS6`，并因果剔除同级 `scurve_evolved_v2` `[j-2, j+2]` 重合点（`D-72`）。
  2. **三档渐进正向分工入场层 (`ENTRY_FN`, `fs3_three_gear_fasts_f1_f2`)**：
     $$\mathcal{E}_{\text{FS3}}(j, \sigma) = \begin{cases}
       \text{midtrend\_fast\_s\_v1}(j, \sigma), & S_j^{(\sigma)} = 3 \;(\text{Early\_T1}) \\
       \text{rail\_touch\_goodk\_v1:F1\_Pocket}(j, \sigma), & S_j^{(\sigma)} = 5 \;(\text{Bridge\_T2.5}) \\
       \text{rail\_touch\_goodk\_v1:F2\_TwoBar}(j, \sigma), & S_j^{(\sigma)} \in \{6, 7\} \;(\text{Grand\_T3 / Squat\_CS6})
     \end{cases}$$
     止损严格按各原子算子因果极值外 `1 tick` 且风险分母 $\ge 8\,\text{ticks}$、$\le 3.5\,\text{ATR}$。
  3. **按入场状态因果分阶段离场层 (`EXIT_FN`, `A1a`)**：
     调用冻结 [`orbit_rail_exit_v2.py`](../exits/orbit_rail_exit/orbit_rail_exit_v2.py) (`f21eb492e5d7`)：
     $$\text{Policy}(j, \sigma) = \begin{cases}
       \text{ORX1\_Wait3R\_SD2\_Ref}, & S_j^{(\sigma)} = 3 \\
       \text{ORX6\_OrbitHold\_PuffV1\_Baton}, & S_j^{(\sigma)} \in \{5, 6, 7\}
     \end{cases}$$
     针对 `live_monitor/incubator/runner.py` 剥离 `tr` 自定义字段的机制，在 `REGIME_FN` 预缓存
     `event_map[(entry_idx, side)] -> (casc_state, scale_f, scale_m, policy)`，实现零失真路由与在线未平仓追踪。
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

from e08_backtest import core_v1 as core  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (  # noqa: E402
    scan_midtrend_fast_s_entries,
)
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (  # noqa: E402
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    precompute_rail_touch_goodk_context,
    scan_rail_touch_goodk_entries,
)
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.entries.s_curve import v2_core  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (  # noqa: E402
    precompute_orbit_exit_v2_context,
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (  # noqa: E402
    CSV2_3_EARLY_T1_ORBIT_LEAD,
    CSV2_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
    precompute_ma_cascade_v2_context,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.strategies.midtrend_cascade_v2_orx6_v1 import (  # noqa: E402
    CASCADE_FORMULATION,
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

STRATEGY_ID = "cand_cascade_v2_fs3_core_15m_1d"
LABEL = "四灯级联v2·三档渐进FS3×A1a分阶离场(15m-1d)"
START_DATE = "2026-11-28"
TIMEFRAMES = ("15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "StageRouted_W3SD2_ORX6"

ROUTE_MODE = "pure_golden_route"
STAGE_SPEC_MODE = "fs3_three_gear_fasts_f1_f2"
EXIT_ROUTING_MODE = "stage_routed_a1_state_only"
MAX_RISK_ATR = 3.5

_BUNDLE_CACHE: "OrderedDict[tuple[Any, ...], dict[str, Any]]" = OrderedDict()
_BUNDLE_CACHE_MAX = 8


def _strict_close_ts_bar(bar: dict[str, Any], tf: str) -> int:
    t_open = int(bar["time"])
    t_base = t_open + int(v2_core._TF_SECONDS.get(tf.lstrip("s"), 3600))
    if tf != "2d":
        return t_base
    cands = [t_base]
    td = bar.get("trading_date")
    if isinstance(td, str) and len(td) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(f"{td[:10]}T00:00:00+08:00") + 86400)
    be = bar.get("bar_end")
    if isinstance(be, str) and len(be) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(be))
    return max(cands)


def _format_fs3_note(
    casc_state: int,
    scale_f: int,
    scale_m: int,
    stop_t: int,
    *,
    is_pocket_sleeve: bool,
) -> str:
    prefix = "级联P3袖珍" if is_pocket_sleeve else "级联FS3核心"
    sz = "0.35~0.5R" if is_pocket_sleeve else "1R"
    if casc_state == CSV2_3_EARLY_T1_ORBIT_LEAD:
        st_lbl = f"[初轨T1·快S严筛 {sz}]"
        ex_lbl = "W3+SD2"
    elif casc_state == CSV2_5_BRIDGE_60120_T25:
        st_lbl = f"[承接桥T2.5·口袋好K {sz}]"
        ex_lbl = "ORX6护轨升档"
    elif casc_state == CSV2_6_GRAND_120168_T3:
        st_lbl = f"[双慢底T3·双K贴轨 {sz}]"
        ex_lbl = "ORX6护轨升档"
    elif casc_state == CSV2_7_SQUAT_FLOOR_RESUME_CS6:
        st_lbl = f"[深蹲重启CS6·双K贴轨 {sz}]"
        ex_lbl = "ORX6护轨升档"
    else:
        st_lbl = f"[级联态{casc_state} {sz}]"
        ex_lbl = "ORX6"
    return f"{prefix}·{st_lbl}({scale_f}-{scale_m}) {ex_lbl} stop={stop_t}t"


def compute_cascade_fs3_scan_bundle(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    *,
    route_mode: str = ROUTE_MODE,
    stage_spec_mode: str = STAGE_SPEC_MODE,
    exit_routing_mode: str = EXIT_ROUTING_MODE,
    enforce_small_tf_snr: bool = True,
    is_pocket_sleeve: bool = False,
) -> dict[str, Any]:
    """Compute and LRU-cache full FS3 candidate stream, cascade gate keys, and exit context."""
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
        route_mode,
        stage_spec_mode,
        exit_routing_mode,
        bool(enforce_small_tf_snr),
        bool(is_pocket_sleeve),
    )
    cached = _BUNDLE_CACHE.get(cache_key)
    if cached is not None:
        _BUNDLE_CACHE.move_to_end(cache_key)
        return cached

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([_strict_close_ts_bar(b, tf) for b in bars], dtype=np.int64)

    sctx = precompute_four_layer_stack_v2_context(o_raw, h_raw, l_raw, c_raw)
    cctx = precompute_ma_cascade_v2_context(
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
        1: scan_ma_cascade_v2_for_side(cctx, 1, formulation=CASCADE_FORMULATION),
        -1: scan_ma_cascade_v2_for_side(cctx, -1, formulation=CASCADE_FORMULATION),
    }

    evs_fs = scan_midtrend_fast_s_entries(
        o_raw, h_raw, l_raw, c_raw,
        tick=tick, min_stop_ticks=MIN_STOP_TICKS, max_risk_atr=MAX_RISK_ATR,
        shared_sfsm_ctx=sctx["sfsm_ctx"],
    )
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

    for src_name, ev_list in (("fast_s", evs_fs), ("rtg_f1", evs_f1), ("rtg_f2", evs_f2)):
        for e in ev_list:
            j = int(e["j"])
            sd = int(e["side"])
            if not (0 <= j < n_bars):
                continue
            d_sd = d_by_sd[sd]
            st_j = int(d_sd["cascade_state"][j])
            w1_j = bool(d_sd["is_wave1_ded_armed"][j])
            act_src = select_stage_specialized_source(st_j, w1_j, stage_spec_mode=stage_spec_mode)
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
            pol = resolve_stage_routed_exit_policy(st_j, tf, exit_routing_mode=exit_routing_mode)
            note = _format_fs3_note(st_j, fp_i, mp_i, stop_t, is_pocket_sleeve=is_pocket_sleeve)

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
                    route_mode=route_mode,
                    enforce_small_tf_snr=enforce_small_tf_snr,
                    atr_ticks=atr_val / tick,
                    min_small_tf_atr_ticks=MIN_SMALL_TF_ATR_TICKS,
                ):
                    gated_keys.add((j, sd))

    signals = [merged_cands[k] for k in sorted(merged_cands.keys(), key=lambda x: (x[0], -x[1]))]
    bundle = {
        "ready": True,
        "symbol": symbol,
        "tf": tf,
        "route_mode": route_mode,
        "stage_spec_mode": stage_spec_mode,
        "exit_routing_mode": exit_routing_mode,
        "enforce_small_tf_snr": bool(enforce_small_tf_snr),
        "is_pocket_sleeve": bool(is_pocket_sleeve),
        "n_bars": n_bars,
        "o_raw": o_raw,
        "h_raw": h_raw,
        "l_raw": l_raw,
        "c_raw": c_raw,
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


def simulate_cascade_fs3_exit_from_bundle(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    regime_ctx: dict[str, Any] | None,
    *,
    route_mode: str = ROUTE_MODE,
    stage_spec_mode: str = STAGE_SPEC_MODE,
    exit_routing_mode: str = EXIT_ROUTING_MODE,
    enforce_small_tf_snr: bool = True,
    is_pocket_sleeve: bool = False,
) -> dict[str, Any]:
    """Execute causal stage-routed exit for `runner.py` (restoring stripped metadata from `event_map`)."""
    sym = str(tr.get("symbol") or tr.get("sym") or "")
    tf = str(tr.get("micro_tf") or "60m")
    n_bars = len(bars)
    if (
        regime_ctx is None
        or not regime_ctx.get("ready")
        or int(regime_ctx.get("n_bars", -1)) != n_bars
        or str(regime_ctx.get("symbol", "")) != sym
        or str(regime_ctx.get("tf", "")) != tf
        or str(regime_ctx.get("route_mode", "")) != route_mode
        or str(regime_ctx.get("exit_routing_mode", "")) != exit_routing_mode
    ):
        regime_ctx = compute_cascade_fs3_scan_bundle(
            sym,
            tf,
            bars,
            route_mode=route_mode,
            stage_spec_mode=stage_spec_mode,
            exit_routing_mode=exit_routing_mode,
            enforce_small_tf_snr=enforce_small_tf_snr,
            is_pocket_sleeve=is_pocket_sleeve,
        )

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
        scale_f = int(tr.get("scale_f", 5 if st_j == CSV2_3_EARLY_T1_ORBIT_LEAD else 10))
        scale_m = int(tr.get("scale_m", 10 if st_j == CSV2_3_EARLY_T1_ORBIT_LEAD else 20))
        pol = resolve_stage_routed_exit_policy(st_j, tf, exit_routing_mode=exit_routing_mode)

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


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    _ = bars_by_tf
    return compute_cascade_fs3_scan_bundle(
        symbol,
        tf,
        bars,
        route_mode=ROUTE_MODE,
        stage_spec_mode=STAGE_SPEC_MODE,
        exit_routing_mode=EXIT_ROUTING_MODE,
        enforce_small_tf_snr=True,
        is_pocket_sleeve=False,
    )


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
    bundle = compute_cascade_fs3_scan_bundle(
        symbol,
        tf,
        bars,
        route_mode=ROUTE_MODE,
        stage_spec_mode=STAGE_SPEC_MODE,
        exit_routing_mode=EXIT_ROUTING_MODE,
        enforce_small_tf_snr=True,
        is_pocket_sleeve=False,
    )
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
    return simulate_cascade_fs3_exit_from_bundle(
        tr,
        bars,
        regime_ctx,
        route_mode=ROUTE_MODE,
        stage_spec_mode=STAGE_SPEC_MODE,
        exit_routing_mode=EXIT_ROUTING_MODE,
        enforce_small_tf_snr=True,
        is_pocket_sleeve=False,
    )
