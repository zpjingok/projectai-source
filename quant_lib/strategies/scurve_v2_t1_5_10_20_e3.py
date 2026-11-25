"""策略组装配方：S弯v2·轨1稳加速 5-10-20 + E3 日内峰阻收紧（Run 196 V2 + Run 203/205 E3）。

定位：
  - 基于 D-72/D-73 模块化组装规范，将冻结 `Run 196 V2` 入场（`5-10-20`, `Track1_B4`, `min_stop_ticks=8.0`）
    与冻结 `Run 203/205 scurve_traj_river/v1.py` 的 `E3_PeakRejectTight` 动态出场（`StepBE_No48` 基座）解耦挂载。
  - 严格限定日内周期 `5m~120m`（依据 `Run 205 Val_Pre2025`：日内过关，`240m~2d` 负向排除），
    用于在预备役看板与既有 `cand_scurve_v2_t1_5_10_20` 同期对照前向表现。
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

from quant_lib.entries.s_curve import v2_core, v2_dual_track_engine as eng  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402

STRATEGY_ID = "cand_scurve_v2_t1_5_10_20_e3"
LABEL = "S弯v2·轨1稳加速5-10-20+E3日内"
START_DATE = "2026-11-25"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m")
EXIT_SCHEME = "StepBE_No48_E3"

SCALE_KEY = "5_10_20"
TRACK_KEY = "track1_b4"
MIN_STOP_TICKS = 8.0
BASE_EXIT_MODE = "StepBE_No48"
EXIT_POLICY = "E3_PeakRejectTight"


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Precompute causal OHLC arrays, close timestamps, and V2 S1-peak lookup map."""
    _ = bars_by_tf
    f, _m, s = eng.SCALES[SCALE_KEY]
    n_bars = len(bars)
    if n_bars < (s + 15):
        return {"ready": False}

    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return {"ready": False}

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tf_sec = int(v2_core._TF_SECONDS.get(tf, 3600))
    times_c = times_open + tf_sec

    ctx_v2 = eng.precompute_engine_context(
        o_raw, h_raw, l_raw, c_raw, times_open, tf_sec=tf_sec, shift_p0=True
    )
    hits = eng.scan_series_dual_track(ctx_v2, scale_key=SCALE_KEY, min_j=0)[TRACK_KEY]

    s1_peak_map: dict[tuple[int, int], float] = {}
    for hit in hits:
        j = int(hit["j"])
        side = int(hit["side"])
        t0 = int(hit["t0"])
        t_pk = int(hit["t_pk"])
        if 0 <= t0 <= t_pk <= j < n_bars:
            s1_pk = (
                float(np.max(h_raw[t0 : t_pk + 1]))
                if side == 1
                else float(np.min(l_raw[t0 : t_pk + 1]))
            )
            s1_peak_map[(j, side)] = s1_pk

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
        "f": int(f),
        "n_bars": n_bars,
        "o_raw": o_raw,
        "h_raw": h_raw,
        "l_raw": l_raw,
        "c_raw": c_raw,
        "times_c": times_c,
        "tick": tick,
        "cost_info": cost_info,
        "s1_peak_map": s1_peak_map,
        "ectx_by_side": {},
    }


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Run locked Run 196 V2 Track1 (5-10-20) entry scan."""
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
        zeros = np.zeros(int(regime_ctx["n_bars"]), dtype=bool)
        ectx = stex.precompute_exit_context(
            regime_ctx["o_raw"],
            regime_ctx["h_raw"],
            regime_ctx["l_raw"],
            regime_ctx["c_raw"],
            side,
            tick=float(regime_ctx["tick"]),
            f=5,
            m=10,
            cr_mask=zeros,
            dk_mask=zeros,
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
    """Run frozen E3_PeakRejectTight exit simulator on top of StepBE_No48."""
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

    s1_peak_raw = regime_ctx["s1_peak_map"].get((entry_idx, side))
    if s1_peak_raw is None:
        s1_peak_raw = float(bars[entry_idx]["high"]) if side == 1 else float(bars[entry_idx]["low"])

    ectx = _ensure_ectx(regime_ctx, side)
    sim_raw = stex.simulate_traj_river_exit_causal(
        ectx,
        entry_idx,
        n_bars - 1,
        side,
        sl_p,
        risk,
        float(s1_peak_raw),
        regime_ctx["cost_info"],
        regime_ctx["times_c"],
        tf=tf,
        scale_f=5,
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
