"""策略组装配方：`C8_MacroOrC2` + 仅限 `3m` 早段暴冲（`EC4_Early6_Pre3R_MA3Cross`）快收 / 余下周期 `Base` 死拿。

定位：
  - 基于 Run 225 实证与 ZPJ 拍板（`1 ok, 2 no`）：
    仅在 `tf == "3m"` 时路由到 `climax_ma3_exit/v2` 早段暴冲 `MA3` 快收（默认 `EC4_Early6_Pre3R_MA3Cross`，可选 `EC2_Early6_OppOrMA3`），
    禁止扩展到 `10m/30m` 及其他 `>= 5m` 周期（全部严格保持 `"Base"` 零改动）。
  - 薄组装层仅作模块接线与研究回测/复验用，未经 ZPJ 授权不直接挂入 `live_monitor/` 实盘/影子账本。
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

from quant_lib.entries.s_curve import c8_macro_or_c2 as c8_eng, v2_core  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.exits.climax_ma3_exit import v2 as ec_exit  # noqa: E402
from quant_lib.regimes.climax_orbit_fsm import v1 as co_fsm  # noqa: E402

STRATEGY_ID = "strat_scurve_c8_3m_early_climax_v1"
LABEL = "C8_MacroOrC2 + 仅3m早段暴冲MA3快收(v1)"
START_DATE = "2026-11-25"
TIMEFRAMES = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "Wait3R_No48_Routed3mEC4"

C8_VARIANT = "C8_MacroOrC2"
MIN_STOP_TICKS = 8.0
BASE_EXIT_MODE = "Wait3R_No48"
EARLY_EXIT_POLICY_3M = "EC4_Early6_Pre3R_MA3Cross"


def resolve_policy_for_tf(tf: str, *, policy_3m: str = EARLY_EXIT_POLICY_3M) -> str:
    """Restrict early-climax MA3 exit strictly to `3m`; all `>=5m` timeframes keep `Base`."""
    return str(policy_3m) if str(tf) == "3m" else "Base"


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Precompute continuous OHLC arrays, close timestamps, and `climax_orbit_fsm` states."""
    _ = bars_by_tf
    n_bars = len(bars)
    if n_bars < 70:
        return {"ready": False}
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return {"ready": False}

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tf_sec = int(v2_core._TF_SECONDS.get(tf, 180 if tf == "3m" else 3600))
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
    """Run causal `C8_MacroOrC2` multi-scale entry scanner."""
    _ = bars_by_tf
    n_bars = len(bars)
    if n_bars < 70:
        return []
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return []
    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    hits = c8_eng.scan_c8_macro_or_c2(
        o_raw, h_raw, l_raw, c_raw, tf, tick=tick, min_stop_ticks=MIN_STOP_TICKS, variant=C8_VARIANT
    )
    out: list[dict[str, Any]] = []
    for ev in hits:
        j = int(ev["j"])
        out.append({
            "symbol": symbol,
            "micro_tf": tf,
            "side": int(ev["side"]),
            "entry_idx": j,
            "entry_time": int(bars[j]["time"]),
            "entry_p": float(ev["entry_p"]),
            "sl_p": float(ev["sl_p"]),
            "risk": float(ev["risk"]),
            "stop_ticks": round(float(ev["stop_ticks"]), 2),
            "scale_key": str(ev["scale_key"]),
            "variant": str(ev["variant"]),
            "macro_pos": str(ev["macro_pos"]),
            "wave_causal": int(ev["wave_causal"]),
            "is_c2_cons": bool(ev["is_c2_cons"]),
        })
    return out


detect_signals = ENTRY_FN


def _ensure_ectx(regime_ctx: dict[str, Any], side: int) -> dict[str, Any]:
    ectx_by_side: dict[int, dict[str, Any]] = regime_ctx["ectx_by_side"]
    ectx = ectx_by_side.get(side)
    if ectx is None:
        ectx = ec_exit.precompute_climax_exit_context(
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
    """Route `3m` to `EC4_Early6_Pre3R_MA3Cross` and all `>=5m` timeframes strictly to `Base`."""
    _ = prep_micro
    sym = str(tr.get("symbol") or tr.get("sym") or "")
    tf = str(tr.get("micro_tf") or "3m")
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
    policy = resolve_policy_for_tf(tf, policy_3m=EARLY_EXIT_POLICY_3M)
    sim_raw = ec_exit.simulate_early_climax_ma3_exit_causal(
        ectx,
        entry_idx,
        n_bars - 1,
        side,
        sl_p,
        risk,
        regime_ctx["cost_info"],
        regime_ctx["times_c"],
        base_exit_mode=BASE_EXIT_MODE,
        policy=policy,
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
        "routed_policy": policy,
    }
