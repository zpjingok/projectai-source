"""Modular decomposition of `S-B1_StepBE_W25` entry pipeline (`STrendSetup` + `B1Trigger` + `W25RiskGate` + `RiverContext`).

WO-02 / Route-B clean extraction:
  - Emits the COMPLETE unfiltered `raw_candidates` stream BEFORE any holding-window or margin
    deduplication, tagging whether each candidate passes `RiverContext` and `W25RiskGate`.
  - Enforces the Warmup Hard Lock (`bar_open_ts >= active_segment_start_ts` and
    `< active_segment_end_excl`) so main-contract warmup prefix bars NEVER emit tradable signals.
  - Exposes explicit boolean toggles (`use_river_context`, `use_w25_risk_gate`) so ablation arms
    `C0`, `C1` (remove RiverContext), and `C4` (remove W25) reuse the exact same causal scanner.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from e08_backtest import core_v1 as core
from quant_lib.regimes.river_context import classify_tier_1to4, is_river_allowed

VERSION = "1.0.0-wo02-sb1-trend-pullback"

SMALL_TIMEFRAMES: frozenset[str] = frozenset({"3m", "5m", "10m", "15m", "30m"})
DEFAULT_SB1_TIMEFRAMES: tuple[str, ...] = ("30m", "15m", "10m")


class WarmupSignalLeakError(RuntimeError):
    """Raised whenever a candidate signal falls inside a contract's read-only warmup prefix."""


@dataclass(frozen=True)
class SB1Config:
    """Explicit parameter & module-switch ledger for `S-B1_StepBE_W25`."""

    timeframes: tuple[str, ...] = DEFAULT_SB1_TIMEFRAMES
    use_river_context: bool = True
    use_w25_risk_gate: bool = True
    w25_max_atr_mult: float = 2.5
    min_stop_ticks_small: float = 14.0
    min_bar_idx: int = 125

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _get_legacy_s_trend_deps() -> dict[str, Any]:
    """Reuse read-only frozen Run 116/118/121/124/125/134 primitives without copying 2000 lines of legacy code."""
    from live_monitor import shadow_strategy_ledger as ssl

    return ssl._get_frozen_scan_deps()


def assert_no_warmup_signals(
    candidates: Sequence[Mapping[str, Any]],
    *,
    active_segment_start_ts: int | None = None,
    active_segment_end_excl: int | None = None,
    context: str = "",
) -> None:
    """Hard assertion that ZERO emitted candidates lie inside warmup (`< active_segment_start_ts`) or post-segment."""
    for c in candidates:
        ts = int(c.get("entry_ts", c.get("open_ts", 0)))
        if active_segment_start_ts is not None and ts < int(active_segment_start_ts):
            raise WarmupSignalLeakError(
                f"Warmup signal leak in {context or 'sb1'}: signal open_ts={ts} < "
                f"active_segment_start_ts={int(active_segment_start_ts)}"
            )
        if active_segment_end_excl is not None and ts >= int(active_segment_end_excl):
            raise WarmupSignalLeakError(
                f"Post-segment signal leak in {context or 'sb1'}: signal open_ts={ts} >= "
                f"active_segment_end_excl={int(active_segment_end_excl)}"
            )


def prepare_sb1_context(
    bars: list[dict[str, Any]],
    tick_size: float,
) -> dict[str, Any]:
    """Prepare shared `S-Trend` + `RiverContext` chart arrays once per `(contract, timeframe)`."""
    deps = _get_legacy_s_trend_deps()
    prep = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch = deps["prepare_chart_arrays"](bars)
    deps["r124"].ensure_extra_mas(ch, periods=deps["r125"].EXTRA_SPINE_MAS)
    for p_l in (120, 168, 300):
        ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
    deps["r134"]._ensure_ma50(ch)
    return {
        "bars": bars,
        "prep": prep,
        "ch": ch,
        "tick": float(tick_size),
    }


def check_w25_risk_gate(stop_dist: float, atr_eff: float, *, max_atr_mult: float = 2.5) -> bool:
    """W25 dimensionless risk-width gate: `atr_eff > 0` and `stop_dist <= 2.5 * atr_eff`."""
    if not (math.isfinite(stop_dist) and math.isfinite(atr_eff) and atr_eff > 0.0):
        return False
    return bool(float(stop_dist) <= float(max_atr_mult) * float(atr_eff))


def scan_sb1_raw_candidates(
    bars: list[dict[str, Any]],
    tf: str,
    tick_size: float,
    *,
    symbol: str = "",
    contract_id: str = "",
    name: str = "",
    sector: str = "",
    min_sig_idx: int = 0,
    active_segment_start_ts: int | None = None,
    active_segment_end_excl: int | None = None,
    config: SB1Config | None = None,
    include_filtered: bool = True,
    ctx: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run modular `STrendSetup -> B1Trigger -> RiverContext + W25RiskGate` with Warmup Hard Lock.

    When `include_filtered=True`, emits every `B1Trigger` candidate (after `min_stop_ticks_small`
    and warmup bounds) with explicit `passes_river`, `passes_w25`, `is_sb1_w25_eligible` flags so
    downstream ablations (`C0 / C1 / C4`) replay from ONE unified raw candidate stream.
    When `include_filtered=False`, applies `config.use_river_context` and `config.use_w25_risk_gate`.
    """
    cfg = config or SB1Config()
    if cfg.timeframes and tf not in cfg.timeframes:
        return []

    n = len(bars)
    start_j = max(int(cfg.min_bar_idx), int(min_sig_idx))
    if start_j >= n:
        return []

    local_ctx = ctx if ctx is not None else prepare_sb1_context(bars, tick_size)
    ch = local_ctx["ch"]
    tk = float(tick_size) if float(tick_size) > 0.0 else 1.0
    deps = _get_legacy_s_trend_deps()

    er15 = deps["r116_p1"].compute_er15(ch["c"])
    kser = deps["kbar_frozen"].prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    is_small = tf in SMALL_TIMEFRAMES
    m6_memo: dict[tuple[int, int], bool] = {}

    def _get_m6(sd: int, jj: int) -> bool:
        if jj < 35 or jj >= n:
            return False
        key = (sd, int(jj))
        val = m6_memo.get(key)
        if val is None:
            val = bool(deps["r118"].check_m6_d62(kser, jj, sd))
            m6_memo[key] = val
        return val

    tf_sec = int(core.TF_SECONDS.get(tf, 1800))
    out: list[dict[str, Any]] = []

    for side in (1, -1):
        # Module 1: STrendSetup (Run 118 unified pullback masks)
        scans, masks = deps["r118"].build_unified_masks(ch, er15, side, min_j=38)
        u2_mask = masks["e2_all"] | masks["shallow"]
        cand_js = [int(x) for x in (np.where(u2_mask[start_j:n])[0] + start_j)]

        for j_c in cand_js:
            bar_j = bars[j_c]
            open_ts = int(bar_j["time"])
            # HARD WARMUP LOCK: never emit signals on warmup prefix or post-dominant tail
            if active_segment_start_ts is not None and open_ts < int(active_segment_start_ts):
                continue
            if active_segment_end_excl is not None and open_ts >= int(active_segment_end_excl):
                continue

            # Module 2: B1Trigger (FixOppK + MA35 + small-TF stop_dist >= 14 ticks)
            m6_flag = _get_m6(side, j_c)
            g = deps["r121"].gate_b0_b3(
                "B1_FixOppK_MA35",
                j_c,
                side,
                ch,
                scans,
                masks,
                m6_flag,
                tk,
                is_small=is_small,
            )
            if g is None:
                continue
            fp, _w, sl_box, risk, stop_dist = g
            if is_small and (float(stop_dist) / tk) + 1e-9 < float(cfg.min_stop_ticks_small):
                continue

            atr_j = float(ch["atr_eff"][j_c])
            # Module 3: RiverContext (`quant_lib.regimes.river_context`)
            tier, rv = classify_tier_1to4(ch["c"], ch["ma"], ch["atr_eff"], j_c, side)
            passes_river = is_river_allowed(rv)
            # Module 4: W25RiskGate (`stop_dist <= 2.5 * atr_eff`)
            passes_w25 = check_w25_risk_gate(float(stop_dist), atr_j, max_atr_mult=cfg.w25_max_atr_mult)

            if not include_filtered:
                if cfg.use_river_context and not passes_river:
                    continue
                if cfg.use_w25_risk_gate and not passes_w25:
                    continue

            cm = float(ch["c"][j_c])
            close_ts = int(bar_j.get("close_time", open_ts + tf_sec))
            fp_lbl = f"{fp[0]}/{fp[1]}"
            out.append({
                "sym": symbol,
                "symbol": symbol,
                "contract_id": contract_id or symbol,
                "name": name or symbol,
                "sector": sector,
                "side": int(side),
                "entry_idx": int(j_c),
                "entry_ts": open_ts,
                "open_ts": open_ts,
                "close_ts": close_ts,
                "entry_time": bar_j.get("source_time", ""),
                "entry_p": cm,
                "sl_p": float(sl_box),
                "risk": float(risk),
                "stop_dist": float(stop_dist),
                "stop_ticks": float(stop_dist) / tk,
                "atr_eff": atr_j,
                "stop_atr_ratio": (float(stop_dist) / atr_j) if atr_j > 0.0 else float("inf"),
                "tick_size": tk,
                "pair": f"S-B1_W25:{tf}",
                "macro_tf": tf,
                "micro_tf": tf,
                "timeframe": tf,
                "tier": int(tier),
                "fired_pair": fp_lbl,
                "branch": f"B1_W25({fp_lbl})",
                "river_state": str(rv),
                "m6_good_k": bool(m6_flag),
                "passes_river": bool(passes_river),
                "passes_w25": bool(passes_w25),
                "blocked_by_river": bool(not passes_river),
                "blocked_by_w25": bool(not passes_w25),
                "is_sb1_w25_eligible": bool(passes_river and passes_w25),
                "signal_id": f"{symbol}_SB1W25_{tf}_{open_ts}_{side}",
            })

    assert_no_warmup_signals(
        out,
        active_segment_start_ts=active_segment_start_ts,
        active_segment_end_excl=active_segment_end_excl,
        context=f"{contract_id or symbol}:{tf}",
    )
    return out


__all__ = [
    "VERSION",
    "SMALL_TIMEFRAMES",
    "DEFAULT_SB1_TIMEFRAMES",
    "WarmupSignalLeakError",
    "SB1Config",
    "assert_no_warmup_signals",
    "prepare_sb1_context",
    "check_w25_risk_gate",
    "scan_sb1_raw_candidates",
]
