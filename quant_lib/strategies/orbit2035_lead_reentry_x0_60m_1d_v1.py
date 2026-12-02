r"""策略组装配方（D-73 / D-81 独立波段预备役轨）：`orbit2035_lead_reentry_v1 × X0_StepBE_Base`（限定 `60m..1d`）。

定位、数学公式与实证依据（`Run 271 H4B` · `F-216`）：
  1. **入场层**：调用 [`orbit2035_lead_reentry_v1.py`](../entries/midtrend_orbit_scurve/orbit2035_lead_reentry_v1.py)，
     在 20/35 均线顺排同步推进的中段轨道内，等前一根 K 线 `MA3` 跌破/反穿 `MA5` 蓄力，随后以 7 条纯序零魔数不等式
     （`MA3` 抬头重站 `MA5` 顺侧 + `MA5` 加速 + 收盘站稳 `MA3/MA5` + 顺向实体 + `Signed CLV > 0`）触发顺势再入场。
  2. **离场层（纯 1 手全进全出）**：调用 [`dualspeed_rail_fast_exit_v3.py`](../exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v3.py)
     中的 `X0_StepBE_Base`（阶梯保本追踪，保留波段肥尾）。
  3. **Design_2025_2026 实证基准（15 品种去金银 × 波段 `60m..1d`）**：
     - 独立 `Cap3`: `297t`, `D-57 +80.85R / 2t +76.83R`, `DD 20.65R`, `MAR 1.941`, `ExTop2 +41.18R (D57 +44.77R)`, `11/15` 品种正, 中位 `+4.37R`。
     - 独立 `Cap8`: `792t`, `D-57 +183.43R / 2t +172.34R`, `DD 34.75R`, `MAR 2.588`, `11/15` 品种正, 中位 `+12.44R`。
  4. **适用范围硬边界**：严格限定 `60m, 120m, 240m, 1d`；禁止扩展到 `3m..30m` 短周期。
"""
from __future__ import annotations

from collections import OrderedDict
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
if str(_PROJECT_ROOT / "live_monitor") not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT / "live_monitor"))

from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve.orbit2035_lead_reentry_v1 import (  # noqa: E402
    precompute_orbit2035_lead_reentry_context,
    scan_orbit2035_lead_reentry_both_sides,
)
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v3 import (  # noqa: E402
    X0_STEPBE_BASE,
    precompute_dualspeed_exit_v3_context,
    simulate_dualspeed_exit_v3_causal,
)

STRATEGY_ID = "cand_orbit2035_lead_reentry_x0_60m_1d"
LABEL = "cand_orbit2035_lead_reentry_x0_60m_1d"
START_DATE = "2026-12-02"
TIMEFRAMES = ("60m", "120m", "240m", "1d")
EXIT_SCHEME = "DualSpeedV3_X0_StepBE"
WARMUP_BARS = 80

_BUNDLE_CACHE: "OrderedDict[Tuple[Any, ...], Dict[str, Any]]" = OrderedDict()
_BUNDLE_CACHE_MAX = 12


def _close_ts_arr(bars: List[Dict[str, Any]], tf: str) -> np.ndarray:
    return np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)


def compute_orbit2035_scan_bundle(
    symbol: str,
    tf: str,
    bars: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute and LRU-cache entry + X0_StepBE exit contexts for `orbit2035_lead_reentry_v1`."""
    n_bars = len(bars)
    tick_fallback = float(safe_tick(symbol, bars)) if bars else 1.0
    if not (math.isfinite(tick_fallback) and tick_fallback > 0.0):
        tick_fallback = 1.0
    if n_bars < WARMUP_BARS + 5 or tf not in TIMEFRAMES:
        return {"ready": False, "tick": tick_fallback, "signals": [], "gated_keys": set(), "event_map": {}}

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

    o, h, l, c = bars_to_ohlc(bars)
    times_c = _close_ts_arr(bars, tf)
    tick = tick_fallback

    o_ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
    raw_ev = scan_orbit2035_lead_reentry_both_sides(o_ctx, tick=tick)
    ds_ctx = precompute_dualspeed_exit_v3_context(o, h, l, c, tick=tick)

    signals: List[Dict[str, Any]] = []
    gated_keys = set()
    event_map: Dict[Tuple[int, int], Dict[str, Any]] = {}

    for ev in raw_ev:
        j = int(ev["j"])
        if j < WARMUP_BARS or j >= n_bars:
            continue
        side = int(ev["side"])
        entry_p = float(ev["entry_p"])
        sl_p = float(ev["sl_p"])
        risk = float(ev["risk"])
        sig = {
            "sig_idx": j,
            "entry_idx": j,
            "side": side,
            "entry_p": entry_p,
            "sl_p": sl_p,
            "risk": risk,
            "scale_f": 20,
            "scale_m": 35,
            "sub_source": "ORBIT2035_REENTRY",
            "signal_time": int(bars[j]["time"]),
        }
        signals.append(sig)
        gated_keys.add((j, side))
        event_map[(j, side)] = ev

    cost_info = {"tick": tick, "comm_r": 0.0, "slip_1t_r": 0.0, "slip_2t_r": 0.0}
    bundle = {
        "ready": True,
        "symbol": symbol,
        "tf": tf,
        "n_bars": n_bars,
        "tick": tick,
        "times_c": times_c,
        "ds_ctx": ds_ctx,
        "cost_info": cost_info,
        "signals": signals,
        "gated_keys": gated_keys,
        "event_map": event_map,
    }
    _BUNDLE_CACHE[cache_key] = bundle
    if len(_BUNDLE_CACHE) > _BUNDLE_CACHE_MAX:
        _BUNDLE_CACHE.popitem(last=False)
    return bundle


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: List[Dict[str, Any]],
    bars_by_tf: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    _ = bars_by_tf
    return compute_orbit2035_scan_bundle(symbol, tf, bars)


def REGIME_GATE_FN(raw_sig: Dict[str, Any], regime_ctx: Optional[Dict[str, Any]]) -> bool:
    if not regime_ctx or not regime_ctx.get("ready"):
        return False
    key = (int(raw_sig["sig_idx"]), int(raw_sig["side"]))
    return key in (regime_ctx.get("gated_keys") or set())


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: List[Dict[str, Any]],
    bars_by_tf: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    _ = bars_by_tf
    bundle = compute_orbit2035_scan_bundle(symbol, tf, bars)
    return [dict(s) for s in bundle["signals"]]


def EXIT_FN(
    tr: Dict[str, Any],
    bars: List[Dict[str, Any]],
    prep_micro: Dict[str, Any],
    bars_by_tf: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    regime_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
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
        regime_ctx = compute_orbit2035_scan_bundle(sym, tf, bars)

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
        policy=X0_STEPBE_BASE,
        scale_f=20,
        scale_m=35,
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


detect_signals = ENTRY_FN
