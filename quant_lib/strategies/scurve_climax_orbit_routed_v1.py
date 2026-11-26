"""策略组装配方：S弯v2 + 爆冲离轨/轨道状态路由离场（`climax_orbit_fsm/v1` + `climax_ma3_exit/v1`）。

定位：
  - 基于 D-72/D-75/D-77 模块化隔离规范，将冻结 `Run 196 V2` 入场（`10-20-35` / `5-10-20`）
    与 `quant_lib/regimes/climax_orbit_fsm/v1.py`（`R3_CLIMAX_DETACH` vs `R2_STEADY_ORBIT`）及
    `quant_lib/exits/climax_ma3_exit/v1.py`（`CX1_Climax_MA3Cross` on `Wait3R_No48`）薄组装。
  - 仅作研究组装与回测对比配方，暂不接入 `live_monitor/` 预备役或正式影子。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.entries.s_curve import v2_core  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.exits.climax_ma3_exit import v1 as cx_exit  # noqa: E402
from quant_lib.regimes.climax_orbit_fsm import v1 as co_fsm  # noqa: E402

STRATEGY_ID = "strat_scurve_climax_orbit_routed_v1"
LABEL = "S弯v2+爆冲离轨MA3快收/轨道死拿(v1)"
START_DATE = "2026-11-25"
TIMEFRAMES = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "Wait3R_No48_CX1"

SCALE_KEY = "10_20_35"
TRACK_KEY = "track1_b4"
MIN_STOP_TICKS = 8.0
BASE_EXIT_MODE = "Wait3R_No48"
EXIT_POLICY = "CX1_Climax_MA3Cross"


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Precompute causal OHLC arrays, close timestamps, and `climax_orbit_fsm` regime context."""
    _ = bars_by_tf
    n_bars = len(bars)
    if n_bars < 50:
        return {"ready": False}
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return {"ready": False}

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tf_sec = int(v2_core._TF_SECONDS.get(tf, 3600))
    times_c = times_open + tf_sec

    reg_ctx = co_fsm.precompute_climax_orbit_context(o_raw, h_raw, l_raw, c_raw)
    co_fsm.scan_climax_orbit_fsm(reg_ctx)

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
        "n_bars": n_bars,
        "o_raw": o_raw,
        "h_raw": h_raw,
        "l_raw": l_raw,
        "c_raw": c_raw,
        "times_c": times_c,
        "tick": tick,
        "cost_info": cost_info,
        "reg_ctx": reg_ctx,
        "ectx_by_side": {},
    }


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Run locked Run 196 V2 entry scan."""
    _ = bars_by_tf
    return v2_core.scan_scurve_v2(
        bars,
        symbol,
        tf=tf,
        scale_key=SCALE_KEY,
        track_key=TRACK_KEY,
        min_stop_ticks=MIN_STOP_TICKS,
    )


detect_signals = ENTRY_FN


def _ensure_ectx(regime_ctx: dict[str, Any], side: int) -> dict[str, Any]:
    ectx_by_side: dict[int, dict[str, Any]] = regime_ctx["ectx_by_side"]
    ectx = ectx_by_side.get(side)
    if ectx is None:
        ectx = cx_exit.precompute_climax_exit_context(
            regime_ctx["o_raw"],
            regime_ctx["h_raw"],
            regime_ctx["l_raw"],
            regime_ctx["c_raw"],
            side,
            reg_ctx=regime_ctx["reg_ctx"],
        )
        ectx_by_side[side] = ectx
    return ectx


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run decoupled `climax_ma3_exit` simulator routed by `climax_orbit_fsm`."""
    _ = prep_micro
    sym = str(tr.get("symbol") or tr.get("sym") or "")
    tf = str(tr.get("micro_tf") or "60m")
    if regime_ctx is None or not regime_ctx.get("ready") or int(regime_ctx.get("n_bars", -1)) != len(bars):
        regime_ctx = REGIME_FN(sym, tf, bars, bars_by_tf)

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    sl_p = float(tr["sl_p"])
    risk = float(tr["risk"])
    tick = float(regime_ctx["tick"])
    n_bars = len(bars)

    ectx = _ensure_ectx(regime_ctx, side)
    sim_raw = cx_exit.simulate_climax_ma3_exit_causal(
        ectx,
        entry_idx,
        n_bars - 1,
        side,
        sl_p,
        risk,
        regime_ctx["cost_info"],
        regime_ctx["times_c"],
        base_exit_mode=BASE_EXIT_MODE,
        policy=EXIT_POLICY,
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
