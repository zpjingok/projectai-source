r"""策略组装配方（D-73 / D-81 预备役高收益肥尾轨）：`ROUTED_v2 × X0_StepBE_Base` (`3m..1d` 去 `15m`)。

定位、数学公式与实证依据（`Run 262 / 263 / 265 / 270` · `F-207 / F-208 / F-210 / F-215`）：
  1. **入场层（零改冻结模块）**：挂载 `EVO3_v2_F3`（双线 S 弯主力）与非重叠 `ICR_v2_F3`（空中加油）+ `SCS_v2_F3`（陡峭同拐），
     按冻结 [`highwr_evo3_icr_scs_dualspeed_v1.py`](highwr_evo3_icr_scs_dualspeed_v1.py) 的分周期正交路由 `route_highwr_entries_for_tf`
     与周期护盾 `tf_shield_params` 生成严格因果信号（跳过全市场负期望 `15m`）。
  2. **离场层（纯 1 手全进全出）**：调用 [`dualspeed_rail_fast_exit_v3.py`](../exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v3.py)
     中的 `X0_StepBE_Base`（阶梯保本追踪，保留 `+5R~+15R` 肥尾）。
  3. **Design_2025_2026 实证基准（15 品种去金银 × 活跃 8 周期）**：
     `Cap8`: `3,024t (1,578t/yr)`, `WR_1t 35.3% / WR_2t 32.6%`, `Net_2t +502.88R (1t +642.52R, D57 +604.35R)`,
     `H1 +151.06R / H2 +351.82R`, `DD 59.0R`, `MAR 4.448`, `ExTop2 +316.02R`, `中位 +27.96R`, `11/15` 品种正。
"""
from __future__ import annotations

from collections import OrderedDict
import math
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
if str(_PROJECT_ROOT / "live_monitor") not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT / "live_monitor"))

from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from quant_lib.entries.inflight_curv_rainbow.inflight_curv_rainbow_v2 import (  # noqa: E402
    ICR_V2_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_v2_context,
    scan_inflight_curv_rainbow_v2_entries,
)
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.entries.steep_corridor_sync.steep_corridor_sync_v2 import (  # noqa: E402
    SCS_V2_F3_PRORAIL_HIGHWR,
    precompute_steep_corridor_sync_v2_context,
    scan_steep_corridor_sync_v2_entries,
)
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v3 import (  # noqa: E402
    X0_STEPBE_BASE,
    precompute_dualspeed_exit_v3_context,
    simulate_dualspeed_exit_v3_causal,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import precompute_seq_arc_cascade_v2_context  # noqa: E402
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import precompute_trend_youth_vigor_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import precompute_window_queue_pinch_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import precompute_window_queue_pinch_v2_context  # noqa: E402
from quant_lib.strategies.highwr_evo3_icr_scs_dualspeed_v1 import (  # noqa: E402
    route_highwr_entries_for_tf,
    tf_shield_params,
)

STRATEGY_ID = "cand_highwr_routed_v2_x0_3m_1d"
LABEL = "cand_highwr_routed_v2_x0_3m_1d"
START_DATE = "2026-12-02"
TIMEFRAMES = ("3m", "5m", "10m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "DualSpeedV3_X0_StepBE"
WARMUP_BARS = 140

_BUNDLE_CACHE: "OrderedDict[Tuple[Any, ...], Dict[str, Any]]" = OrderedDict()
_BUNDLE_CACHE_MAX = 12


def _close_ts_arr(bars: List[Dict[str, Any]], tf: str) -> np.ndarray:
    if tf == "3m":
        return np.array([int(b["time"]) + 180 for b in bars], dtype=np.int64)
    return np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)


def compute_highwr_scan_bundle(
    symbol: str,
    tf: str,
    bars: List[Dict[str, Any]],
    *,
    entry_mode: str = "ROUTED",
    exit_policy: str = X0_STEPBE_BASE,
) -> Dict[str, Any]:
    """Compute and LRU-cache shared regime/entry/exit contexts for `ROUTED` or `EVO3` modes."""
    n_bars = len(bars)
    tick_fallback = float(safe_tick(symbol, bars)) if bars else 1.0
    if not (math.isfinite(tick_fallback) and tick_fallback > 0.0):
        tick_fallback = 1.0
    if n_bars < WARMUP_BARS + 5:
        return {"ready": False, "tick": tick_fallback, "signals": [], "gated_keys": set(), "event_map": {}}

    cache_key = (
        entry_mode,
        exit_policy,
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

    o, h, l, c = bars_to_ohlc(bars)
    times_c = _close_ts_arr(bars, tf)
    tick = tick_fallback

    pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
    bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
    sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
    tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
    wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
    wqp2_ctx = precompute_window_queue_pinch_v2_context(
        o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
    )
    ds_ctx = precompute_dualspeed_exit_v3_context(
        o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_wqp_v1_ctx=wqp1_ctx
    )

    min_evo, min_fast, enf_youth, apply_wqp = tf_shield_params(tf)

    evo3_ctx = precompute_scurve_evo3_v2_context(
        o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
    )
    evo_raw: List[Dict[str, Any]] = []
    for sd in (1, -1):
        evo_raw.extend(
            scan_scurve_evo3_v2_entries(
                evo3_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR,
                min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
            )
        )
    evo_raw = [s for s in evo_raw if WARMUP_BARS <= int(s["j"]) < n_bars]

    if entry_mode == "EVO3":
        chosen_raw = [dict(s, sub_source="EVO3") for s in evo_raw]
    elif entry_mode == "ROUTED":
        icr_ctx = precompute_inflight_curv_rainbow_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        scs_ctx = precompute_steep_corridor_sync_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        icr_raw: List[Dict[str, Any]] = []
        scs_raw: List[Dict[str, Any]] = []
        for sd in (1, -1):
            icr_raw.extend(
                scan_inflight_curv_rainbow_v2_entries(
                    icr_ctx, sd, tick=tick, formulation=ICR_V2_F3_SHIELDED_HIGHWR,
                    min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
                )
            )
            scs_raw.extend(
                scan_steep_corridor_sync_v2_entries(
                    scs_ctx, sd, tick=tick, formulation=SCS_V2_F3_PRORAIL_HIGHWR,
                    min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
                )
            )
        icr_raw = [s for s in icr_raw if WARMUP_BARS <= int(s["j"]) < n_bars]
        scs_raw = [s for s in scs_raw if WARMUP_BARS <= int(s["j"]) < n_bars]
        chosen_raw = route_highwr_entries_for_tf(tf, evo_raw, icr_raw, scs_raw)
    else:
        raise ValueError(f"Unknown entry_mode: {entry_mode!r}")

    signals: List[Dict[str, Any]] = []
    gated_keys: set[Tuple[int, int]] = set()
    event_map: Dict[Tuple[int, int], Dict[str, Any]] = {}

    for e in sorted(chosen_raw, key=lambda r: (int(r["j"]), -int(r["side"]))):
        j = int(e["j"])
        sd = int(e["side"])
        entry_p = float(c[j])
        sl_p = float(e.get("sl_p", e.get("sl_price")))
        risk = float(e.get("risk", e.get("risk_denom", abs(entry_p - sl_p))))
        if not (math.isfinite(entry_p) and entry_p > 0.0 and math.isfinite(sl_p) and sl_p > 0.0 and risk > 0.0):
            continue
        sf = int(e.get("scale_f", 10))
        sm = int(e.get("scale_m", 20))
        src = str(e.get("sub_source", entry_mode))
        stop_t = int(round(risk / tick))
        sig_dict = {
            "sig_idx": j,
            "entry_idx": j,
            "side": sd,
            "entry_p": entry_p,
            "sl_price": sl_p,
            "sl_p": sl_p,
            "risk": risk,
            "scale_f": sf,
            "scale_m": sm,
            "trig": f"{src}:{e.get('trig_kind', 'F3')}",
            "note": f"HighWR_{entry_mode} [{src}]({sf}-{sm}) {exit_policy} stop={stop_t}t",
        }
        signals.append(sig_dict)
        gated_keys.add((j, sd))
        event_map[(j, sd)] = {"scale_f": sf, "scale_m": sm, "policy": exit_policy}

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
            "d57_price": 1.25 * tick,
            "d57_on_price": 1.40 * tick,
        },
        "ds_ctx": ds_ctx,
        "signals": signals,
        "gated_keys": gated_keys,
        "event_map": event_map,
    }
    _BUNDLE_CACHE[cache_key] = bundle
    while len(_BUNDLE_CACHE) > _BUNDLE_CACHE_MAX:
        _BUNDLE_CACHE.popitem(last=False)
    return bundle


def make_highwr_hooks(
    *, entry_mode: str, exit_policy: str
) -> Tuple[Callable[..., Any], Callable[..., bool], Callable[..., List[Dict[str, Any]]], Callable[..., Dict[str, Any]]]:
    """Factory returning decoupled `(REGIME_FN, REGIME_GATE_FN, ENTRY_FN, EXIT_FN)` for `incubator`."""

    def _regime_fn(
        symbol: str,
        tf: str,
        bars: List[Dict[str, Any]],
        bars_by_tf: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> Dict[str, Any]:
        _ = bars_by_tf
        return compute_highwr_scan_bundle(symbol, tf, bars, entry_mode=entry_mode, exit_policy=exit_policy)

    def _regime_gate_fn(raw_sig: Dict[str, Any], regime_ctx: Optional[Dict[str, Any]]) -> bool:
        if not regime_ctx or not regime_ctx.get("ready"):
            return False
        key = (int(raw_sig["sig_idx"]), int(raw_sig["side"]))
        return key in (regime_ctx.get("gated_keys") or set())

    def _entry_fn(
        symbol: str,
        tf: str,
        bars: List[Dict[str, Any]],
        bars_by_tf: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> List[Dict[str, Any]]:
        _ = bars_by_tf
        bundle = compute_highwr_scan_bundle(symbol, tf, bars, entry_mode=entry_mode, exit_policy=exit_policy)
        return [dict(s) for s in bundle["signals"]]

    def _exit_fn(
        tr: Dict[str, Any],
        bars: List[Dict[str, Any]],
        prep_micro: Dict[str, Any],
        bars_by_tf: Optional[Dict[str, List[Dict[str, Any]]]] = None,
        regime_ctx: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        _ = (prep_micro, bars_by_tf)
        sym = str(tr.get("symbol") or tr.get("sym") or "")
        tf = str(tr.get("micro_tf") or "5m")
        n_bars = len(bars)
        if (
            regime_ctx is None
            or not regime_ctx.get("ready")
            or int(regime_ctx.get("n_bars", -1)) != n_bars
            or str(regime_ctx.get("symbol", "")) != sym
            or str(regime_ctx.get("tf", "")) != tf
        ):
            regime_ctx = compute_highwr_scan_bundle(sym, tf, bars, entry_mode=entry_mode, exit_policy=exit_policy)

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
        sf = int(meta["scale_f"]) if meta else int(tr.get("scale_f", 10))
        sm = int(meta["scale_m"]) if meta else int(tr.get("scale_m", 20))

        strict_ts = tr.get("_strict_close_ts")
        times_c = (
            np.asarray(strict_ts, dtype=np.int64)
            if strict_ts is not None and len(strict_ts) == n_bars
            else regime_ctx["times_c"]
        )

        sim_raw = simulate_dualspeed_exit_v3_causal(
            regime_ctx["ds_ctx"],
            entry_idx,
            n_bars - 1,
            side,
            sl_p,
            risk,
            regime_ctx["cost_info"],
            times_c,
            policy=exit_policy,
            scale_f=sf,
            scale_m=sm,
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

    return _regime_fn, _regime_gate_fn, _entry_fn, _exit_fn


REGIME_FN, REGIME_GATE_FN, ENTRY_FN, EXIT_FN = make_highwr_hooks(
    entry_mode="ROUTED",
    exit_policy=X0_STEPBE_BASE,
)
detect_signals = ENTRY_FN
