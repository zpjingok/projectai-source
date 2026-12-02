r"""策略组装配方（D-72 / D-78 / D-80 / D-81 研究配方 v1）：高胜率分周期路由 `EVO3_v2 + ICR_v2 + SCS_v2` × 1手双速离场 (`3m..1d` 去 `15m`)。

数学与工程定义：
  1. **状态底座（`quant_lib/regimes/`）**：
     - `seq_arc_cascade_v2` (`SAC2_F2_DualRelay_Dome35_102035Fan`)
     - `trend_youth_vigor_v1` (`TYV_F2` on `<=60m` / `TYV_F1` on `>60m`)
     - `window_queue_pinch_v2` (`WQP2_F2_CarrierDecoupled_VirginWave0Exempt` on `<=30m`)
  2. **分周期正交入场路由（`route_highwr_entries_for_tf`，剔除 `15m` 跳空负收益带）**：
     - `3m`：`SCS_v2_F3` 优先 $\cup$ `ICR_v2_F3`（`EVO3` 在 `3m` 休眠）；
     - `5m, 30m`：`EVO3_v2_F3` 优先，非 `EVO3` 窗口（$|j - j_{\text{evo}}| > 4$）挂载 `SCS_v2_F3` $\cup$ `ICR_v2_F3` 补频；
     - `10m, 60m, 1d`：仅运行高纯度 `EVO3_v2_F3`（避免 `ICR` 在 `10m/60m` 摊薄单笔均值）；
     - `120m, 240m`：`EVO3_v2_F3` 优先，非 `EVO3` 窗口挂载 `SCS_v2_F3`。
  3. **1 手全进全出双速离场（`dualspeed_rail_fast_exit_v1`）**：
     - 具备 `50/60+20/35` 双轨、`120/168/300` 顺大河或 `SAC2_F2` 先后圆弧主升（`ever_grand_runner=True`）时保留 `ORX6` 宽呼吸空间吃肥尾；
     - 无外轨局部波（`ever_grand_runner=False`）早锁净保本并在超伸失速点（`ext20>=2A & brk_pk5 & stall`）快收兑现胜率。
"""
from __future__ import annotations

from collections import OrderedDict
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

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
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v1 import (  # noqa: E402
    DS1_DUALSPEED_BALANCED,
    precompute_dualspeed_exit_context,
    simulate_dualspeed_exit_causal,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import precompute_seq_arc_cascade_v2_context  # noqa: E402
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import precompute_trend_youth_vigor_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import precompute_window_queue_pinch_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import precompute_window_queue_pinch_v2_context  # noqa: E402
from quant_lib.strategies.cascade_v2_fs3_core_15m_1d_v1 import _strict_close_ts_bar  # noqa: E402

STRATEGY_ID = "highwr_evo3_icr_scs_dualspeed_v1"
LABEL = "highwr_evo3_icr_scs_dualspeed_v1"
START_DATE = "2026-12-01"
TIMEFRAMES = ("3m", "5m", "10m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = DS1_DUALSPEED_BALANCED

_BUNDLE_CACHE: "OrderedDict[tuple[Any, ...], dict[str, Any]]" = OrderedDict()
_BUNDLE_CACHE_MAX = 8


def tf_shield_params(tf: str) -> tuple[float, float, bool, bool]:
    """Return `(min_stop_evo3, min_stop_fast, enforce_youth_cap, apply_wqp_veto)` per timeframe."""
    if tf in ("3m", "5m", "10m", "15m", "30m"):
        return 10.0, 8.0, True, True
    if tf == "60m":
        return 8.0, 8.0, True, False
    return 8.0, 8.0, False, False


def route_highwr_entries_for_tf(
    tf: str,
    evo_sigs: list[dict[str, Any]],
    icr_sigs: list[dict[str, Any]],
    scs_sigs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Combine `EVO3_v2`, `ICR_v2`, and `SCS_v2` according to `Run 261/262` orthogonal TF specialization."""
    if tf == "15m":
        return []
    if tf == "3m":
        by_js: dict[tuple[int, int], dict[str, Any]] = {}
        for src_tag, lst in (("SCS", scs_sigs), ("ICR", icr_sigs)):
            for s in lst:
                ks = (int(s["j"]), int(s["side"]))
                if ks not in by_js:
                    d = dict(s)
                    d["sub_source"] = src_tag
                    by_js[ks] = d
        return [by_js[k] for k in sorted(by_js.keys(), key=lambda x: (x[0], -x[1]))]

    out: list[dict[str, Any]] = []
    evo_anchors = [(int(s["j"]), int(s["side"])) for s in evo_sigs]
    seen: set[tuple[int, int]] = set()
    for s in evo_sigs:
        ks = (int(s["j"]), int(s["side"]))
        if ks not in seen:
            seen.add(ks)
            d = dict(s)
            d["sub_source"] = "EVO3"
            out.append(d)

    def _far_from_evo(jc: int, sc: int) -> bool:
        return not any(se == sc and abs(jc - je) <= 4 for je, se in evo_anchors)

    if tf in ("5m", "30m"):
        for src_tag, lst in (("SCS", scs_sigs), ("ICR", icr_sigs)):
            for s in lst:
                ks = (int(s["j"]), int(s["side"]))
                if ks not in seen and _far_from_evo(ks[0], ks[1]):
                    seen.add(ks)
                    d = dict(s)
                    d["sub_source"] = src_tag
                    out.append(d)
    elif tf in ("120m", "240m"):
        for s in scs_sigs:
            ks = (int(s["j"]), int(s["side"]))
            if ks not in seen and _far_from_evo(ks[0], ks[1]):
                seen.add(ks)
                d = dict(s)
                d["sub_source"] = "SCS"
                out.append(d)

    out.sort(key=lambda s: (int(s["j"]), -int(s["side"])))
    return out


def compute_highwr_dualspeed_bundle(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute and LRU-cache `highwr_evo3_icr_scs_dualspeed_v1` bundle on `(symbol, tf, bars)`."""
    n_bars = len(bars)
    tick_fb = float(safe_tick(symbol, bars)) if bars else 1.0
    if not (math.isfinite(tick_fb) and tick_fb > 0.0):
        tick_fb = 1.0
    if n_bars < 90 or tf not in TIMEFRAMES:
        return {"ready": False, "tick": tick_fb, "signals": [], "gated_keys": set()}
    tick = tick_fb

    cache_key = (
        symbol,
        tf,
        n_bars,
        int(bars[0]["time"]),
        int(bars[-1]["time"]),
        float(bars[0]["close"]),
        float(bars[-1]["close"]),
    )
    cached = _BUNDLE_CACHE.get(cache_key)
    if cached is not None:
        _BUNDLE_CACHE.move_to_end(cache_key)
        return cached

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_c = np.array([_strict_close_ts_bar(b, tf) for b in bars], dtype=np.int64)

    pctx = precompute_ma_primitives_context(o_raw, h_raw, l_raw, c_raw, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
    bctx = precompute_box_ma_comp_context(o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx)
    sac2_ctx = precompute_seq_arc_cascade_v2_context(o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx, shared_box_ctx=bctx)
    tyv_ctx = precompute_trend_youth_vigor_context(o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx, shared_box_ctx=bctx)
    wqp1_ctx = precompute_window_queue_pinch_context(o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx)
    wqp2_ctx = precompute_window_queue_pinch_v2_context(
        o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
    )

    evo_ctx = precompute_scurve_evo3_v2_context(
        o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
    )
    icr_ctx = precompute_inflight_curv_rainbow_v2_context(
        o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
    )
    scs_ctx = precompute_steep_corridor_sync_v2_context(
        o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
    )
    ds_ctx = precompute_dualspeed_exit_context(
        o_raw, h_raw, l_raw, c_raw, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_wqp_v1_ctx=wqp1_ctx
    )

    min_evo, min_fast, enf_y, app_w = tf_shield_params(tf)
    evo_sigs = [
        s
        for sd in (1, -1)
        for s in scan_scurve_evo3_v2_entries(
            evo_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_evo, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
        )
    ]
    icr_sigs = [
        s
        for sd in (1, -1)
        for s in scan_inflight_curv_rainbow_v2_entries(
            icr_ctx, sd, tick=tick, formulation=ICR_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_fast, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
        )
    ]
    scs_sigs = [
        s
        for sd in (1, -1)
        for s in scan_steep_corridor_sync_v2_entries(
            scs_ctx, sd, tick=tick, formulation=SCS_V2_F3_PRORAIL_HIGHWR, min_stop_ticks=min_fast, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
        )
    ]

    routed = route_highwr_entries_for_tf(tf, evo_sigs, icr_sigs, scs_sigs)
    signals: list[dict[str, Any]] = []
    gated_keys: set[tuple[int, int]] = set()
    for e in routed:
        j = int(e["j"])
        sd = int(e["side"])
        ep = float(e["entry_p"])
        sl = float(e["sl_p"])
        rk = float(e["risk"])
        sf = int(e.get("scale_f", 5))
        sm = int(e.get("scale_m", 10))
        sub = str(e["sub_source"])
        gated_keys.add((j, sd))
        signals.append(
            {
                "sig_idx": j,
                "entry_idx": j,
                "side": sd,
                "entry_p": ep,
                "sl_price": sl,
                "sl_p": sl,
                "risk": rk,
                "scale_f": sf,
                "scale_m": sm,
                "sub_source": sub,
                "trig": f"{sub}:{e['branch']}",
                "note": f"HighWR[{sub}:{e['branch']}]({sf}-{sm}) {EXIT_SCHEME} stop={round(rk/tick)}t",
            }
        )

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
        "ds_ctx": ds_ctx,
        "signals": signals,
        "gated_keys": gated_keys,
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
    return compute_highwr_dualspeed_bundle(symbol, tf, bars)


def REGIME_GATE_FN(raw_sig: dict[str, Any], regime_ctx: dict[str, Any] | None) -> bool:
    if not regime_ctx or not regime_ctx.get("ready"):
        return False
    return (int(raw_sig["sig_idx"]), int(raw_sig["side"])) in (regime_ctx.get("gated_keys") or set())


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    _ = bars_by_tf
    bundle = compute_highwr_dualspeed_bundle(symbol, tf, bars)
    return [dict(s) for s in bundle["signals"]]


detect_signals = ENTRY_FN


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
    *,
    policy: str = EXIT_SCHEME,
) -> dict[str, Any]:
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
        regime_ctx = compute_highwr_dualspeed_bundle(sym, tf, bars)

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
    sf = int(tr.get("scale_f", 5))
    sm = int(tr.get("scale_m", 10))

    sim_raw = simulate_dualspeed_exit_causal(
        regime_ctx["ds_ctx"],
        entry_idx,
        n_bars - 1,
        side,
        sl_p,
        risk,
        regime_ctx["cost_info"],
        regime_ctx["times_c"],
        policy=policy,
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
