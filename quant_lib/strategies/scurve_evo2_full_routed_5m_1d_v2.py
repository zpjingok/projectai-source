r"""策略组装配方：进化版 S-Curve v2·全双核 + V1 防大级双 K 假破门控 (`5m..1d`, D-73 预备役 v2)。

定位、数学公式与实证依据（`Run 236` Design + `Run 237` `Val_Pre2025 PASS` · `D-72 / D-73 / D-75 / D-77`）：
  1. **入场底座**（零改动调用冻结 [`scurve_evolved_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/scurve_evolved_v2.py), `sha12=9ce5cabe2cfb`, `mode="full_ab_it"`）：
     - **`Gold_Core_A_IT`（主趋势核）**：`EVO_TIER_A_V2_ALIGNED (1)`（`Evo-1` 全栈顺排）∪ `EVO_TIER_C_IT_REFINED (2)`（`InTrend IT3 ∩ M1` 成熟趋势中继；因果 `imax_idx` 回撤止损 `±1t`，`U_Gate2 >= 8t`）。
     - **`Tier_B`（辅助反转核）**：`EVO_TIER_B_V2_EARLY_REV (3)`（首浪早期反转；建议 `0.5R` 分仓权重）。
     - 周期边界依 `Run 227` 设 **`5m..1d`**。
  2. **V1 防大级双 K 假破门控 (`V1_Gold_HTF_OppTB2MA`)**（零 `MA100/175/300`、零日历时间参数 `D-75`）：
     - 仅作用于主趋势核 `Gold_Core_A_IT`（`evo_tier in {1, 2}`）；辅助反转核 **`Tier_B` 严格零拦截**（实证 `G8` 误拦 `Tier_B` 大盈单，不可跨核混用）。
     - 对信号在子周期 `tf_c` 的收盘完成时刻 $t_c = \text{strict\_close\_ts}(b_{j_v}, tf_c)$，设反方向 $\text{opp} = -\text{side}$。
     - 遍历所有严格高于 $tf_c$ 的大周期 $tf_p \in \{15\text{m}, 30\text{m}, 60\text{m}, 120\text{m}, 240\text{m}, 1\text{d}, 2\text{d}, 4\text{d}, 8\text{d}\}$（要求 `len(bars_p) >= 20`）：
       1. 零前视定位大周期已收盘索引：
          $$j_p = \max\{k : \text{strict\_close\_ts}(b_k^p, tf_p) \le t_c\}$$
       2. 因果交集起点对齐算实际周期倍比（防止历史起始日不同导致比率失真）：
          $$t_{\text{ov}} = \max(t^{\text{open}}_{0,c}, t^{\text{open}}_{0,p}), \quad c_{\text{lo}} = \min\{k : t^{\text{open}}_{k,c} \ge t_{\text{ov}}\}, \quad p_{\text{lo}} = \min\{k : t^{\text{open}}_{k,p} \ge t_{\text{ov}}\}$$
          $$n_c^{\text{causal}} = j_v - c_{\text{lo}} + 1, \quad n_p^{\text{causal}} = j_p - p_{\text{lo}} + 1, \quad k_{\text{bars}}^{\text{causal}} = \frac{n_c^{\text{causal}}}{n_p^{\text{causal}}}$$
       3. 当重叠倍比落入宽带 $k_{\text{bars}}^{\text{causal}} \in [3.5, 24.0]$（要求 $n_p^{\text{causal}} \ge 10$）时，检查大周期近 $2$ 根已完成 K 线窗口 $[ \max(0, j_p - 2), j_p ]$ 内是否出现带均线交互的反方向双 K 假破反包 `TB2_SweepReclaim(require_ma_interact=True, apply_cooldown=False)`（[`two_bar_k.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/kline_primitives/two_bar_k.py), `sha12=9b218bded52a`）。
       4. 若命中，则判定大周期刚出现反向流动性假破收回、禁止主趋势核顺势追单（`REGIME_GATE_FN` 返回 `False`）；否则放行（`True`）。
     - 白话解释：主趋势核 `Tier_A / Tier_C_IT` 准备顺势追单时，先看上一档至高两档（3.5~24 倍 K 线数）的大周期最近 2 根以内是否刚打掉前极值又立刻收回、且踩/挂在均线上形成反向“双 K 假破反包”；如果大周期已在反转假破，就拦下这笔顺势追单，减少 V 型反转直接止损；辅助反转核 `Tier_B` 本身专抓早期反转，保持原样完全不拦。
     - 双段回测实证：`Design_2025_2026` (`Run 236`) `Gold_Core` 拦 `84t` 仅 `WR 22.62% (-9.50R)`、`SplitBook_ShK1_Cap8` `+328.18R -> +361.34R (+33.16R)`、`MaxDD 18.02%`；`Val_Pre2025` (`Run 237` 闭卷 `PASS`) `Gold_Core` 拦 `48t` 仅 `WR 16.67% (-15.51R)`、`SplitBook_ShK1_Cap8` `+103.52R -> +118.20R (+14.68R)`、`MaxDD 18.76% -> 16.15%`。
  3. **离场分层路由**（零改动调用冻结 [`scurve_tier_routed_exit/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/v1.py), `sha12=08d62ae63ccb`）：
     - `Tier_A` / `Tier_C_IT` → `Wait3R_No48 + SD2_StallDiv_Ratchet`。
     - `Tier_B` → `StepBE_No48 + TB1r_Bar10_StallRatchet`。
"""
from __future__ import annotations

import math
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_RESEARCH_UI_DIR = _PROJECT_ROOT / "research-ui"
for _p in (_PROJECT_ROOT, _RESEARCH_UI_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.entries.s_curve import v2_core  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as _v1  # noqa: E402

STRATEGY_ID = "cand_scurve_evo2_full_routed_v2"
LABEL = "S弯Evo2·v2全双核+V1防大级双K假破(5m-1d)"
START_DATE = "2026-11-26"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "TierRouted_W3SD2_SBTB1r"

ENTRY_MODE = "full_ab_it"
MIN_STOP_TICKS = _v1.MIN_STOP_TICKS
GOLD_BASE_EXIT_MODE = _v1.GOLD_BASE_EXIT_MODE
GOLD_EXIT_POLICY = _v1.GOLD_EXIT_POLICY
TIER_B_BASE_EXIT_MODE = _v1.TIER_B_BASE_EXIT_MODE
TIER_B_EXIT_POLICY = _v1.TIER_B_EXIT_POLICY

BAND_WIDE_LO = 3.5
BAND_WIDE_HI = 24.0
HTF_TB2_LOOKBACK_BARS = 2
MIN_PARENT_TOTAL_BARS = 20
MIN_PARENT_OVERLAP_BARS = 10

ALL_LOAD_TFS: tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
PARENT_TFS: tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: dict[str, int] = {tf_name: idx for idx, tf_name in enumerate(ALL_LOAD_TFS)}
TF_SECONDS_EXT: dict[str, int] = {
    **v2_core._TF_SECONDS,
    "2d": 172800,
    "4d": 345600,
    "8d": 691200,
}

_DISK_HTF_CACHE: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
_DISK_HTF_CACHE_MAX = 32
_PARENT_TB2_CACHE: "OrderedDict[tuple[Any, ...], dict[str, Any]]" = OrderedDict()
_PARENT_TB2_CACHE_MAX = 64


def _strict_close_ts_bar_ext(bar: dict[str, Any], tf: str) -> int:
    """Zero-lookahead completed bar close timestamp across `5m..8d`."""
    t_open = int(bar["time"])
    t_base = t_open + int(TF_SECONDS_EXT.get(tf, 3600))
    if tf not in ("2d", "4d", "8d"):
        return t_base
    cands = [t_base]
    td = bar.get("trading_date")
    if isinstance(td, str) and len(td) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(f"{td[:10]}T00:00:00+08:00") + 86400)
    be = bar.get("bar_end")
    if isinstance(be, str) and len(be) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(be))
    return max(cands)


def _format_v2_signal_note(ev: dict[str, Any], stop_t: int, mode: str) -> str:
    """Format Workbench chart note clearly distinguishing v2 (`V1` gated) from v1."""
    scale_dash = str(ev["scale"]).replace("_", "-")
    tier_code = int(ev["evo_tier"])
    is_full = mode == "full_ab_it"
    if tier_code == evo2.EVO_TIER_A_V2_ALIGNED:
        tag = "Evo2v2全核·[主A全栈顺排·V1门控 1R]" if is_full else "Evo2v2单核·[主A全栈顺排·V1门控]"
        ex_lbl = "W3+SD2"
    elif tier_code == evo2.EVO_TIER_C_IT_REFINED:
        tag = "Evo2v2全核·[主C趋势中继·V1门控 1R]" if is_full else "Evo2v2单核·[主C趋势中继·V1门控]"
        ex_lbl = "W3+SD2"
    else:
        tag = "Evo2v2全核·[副B首浪反转 0.5R]"
        ex_lbl = "StepBE+TB1r"
    return f"{tag}({scale_dash}) {ex_lbl} stop={stop_t}t"


def _filter_valid_completed_bars(raw_bars: list[dict[str, Any]], *, keep_metadata: bool) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for row in raw_bars:
        if not isinstance(row, dict) or row.get("is_complete") is False:
            continue
        try:
            o = float(row["open"])
            h = float(row["high"])
            l = float(row["low"])
            c = float(row["close"])
            t_val = int(row["time"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(o) and math.isfinite(h) and math.isfinite(l) and math.isfinite(c)):
            continue
        if min(o, h, l, c) <= 0.0 or h < max(o, c, l) or l > min(o, c, h):
            continue
        if keep_metadata:
            cleaned.append(dict(row))
        else:
            cleaned.append({
                "time": t_val,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "is_complete": True,
                "gap_before": bool(row.get("gap_before") in (True, "True", "true", 1, "1")),
            })
    return cleaned


def _get_disk_htf_cache(symbol: str) -> dict[str, Any]:
    """Lazily load completed `1d/2d/4d/8d` disk bars (preserving `bar_end`/`trading_date`)."""
    cached = _DISK_HTF_CACHE.get(symbol)
    if cached is not None:
        _DISK_HTF_CACHE.move_to_end(symbol)
        return cached

    tfs_data: dict[str, list[dict[str, Any]]] = {}
    meta_by_open: dict[str, dict[int, tuple[Any, Any]]] = {}
    for htf in ("1d", "2d", "4d", "8d"):
        try:
            raw = data_adapter.bars(
                _PROJECT_ROOT, symbol, htf, limit=5000, contract_id=f"tianqin:{symbol}", copy_result=False
            ).get("bars") or []
        except Exception:
            raw = []
        valid = _filter_valid_completed_bars(raw, keep_metadata=True)
        tfs_data[htf] = valid
        meta_by_open[htf] = {
            int(b["time"]): (b.get("trading_date"), b.get("bar_end"))
            for b in valid
        }

    fp_1d = {int(b["time"]): round(float(b["close"]), 4) for b in tfs_data.get("1d", [])}
    entry = {"tfs": tfs_data, "meta_by_open": meta_by_open, "fp_1d": fp_1d}
    _DISK_HTF_CACHE[symbol] = entry
    while len(_DISK_HTF_CACHE) > _DISK_HTF_CACHE_MAX:
        _DISK_HTF_CACHE.popitem(last=False)
    return entry


def _is_live_real_bars(symbol: str, bars_by_tf: dict[str, list[dict[str, Any]]] | None) -> bool:
    """True only when caller supplied genuine multi-TF real market bars matching disk `1d`."""
    if not bars_by_tf or len(bars_by_tf) < 2:
        return False
    bars_1d = bars_by_tf.get("1d")
    if not bars_1d:
        return False
    fp_1d = _get_disk_htf_cache(symbol)["fp_1d"]
    if not fp_1d:
        return False
    first_b, last_b = bars_1d[0], bars_1d[-1]
    t0, t1 = int(first_b["time"]), int(last_b["time"])
    return (
        fp_1d.get(t0) == round(float(first_b["close"]), 4)
        and fp_1d.get(t1) == round(float(last_b["close"]), 4)
    )


def _restore_multiday_metadata(
    symbol: str,
    tf_p: str,
    p_bars: list[dict[str, Any]],
    disk_meta: dict[int, tuple[Any, Any]],
) -> list[dict[str, Any]]:
    """Restore `trading_date`/`bar_end` stripped by `normalize_completed_bars` for exact `2d..8d` close_ts."""
    if tf_p not in ("2d", "4d", "8d") or not p_bars or not disk_meta:
        return p_bars
    if any(b.get("bar_end") or b.get("trading_date") for b in p_bars[-2:]):
        return p_bars
    restored: list[dict[str, Any]] = []
    for b in p_bars:
        t_open = int(b["time"])
        meta = disk_meta.get(t_open)
        if meta is not None and (meta[0] is not None or meta[1] is not None):
            nb = dict(b)
            if meta[0] is not None:
                nb["trading_date"] = meta[0]
            if meta[1] is not None:
                nb["bar_end"] = meta[1]
            restored.append(nb)
        else:
            restored.append(b)
    return restored


def _resolve_parent_bars_by_tf(
    symbol: str,
    child_tf: str,
    max_child_close_ts: int,
    bars_by_tf: dict[str, list[dict[str, Any]]] | None,
) -> dict[str, list[dict[str, Any]]]:
    """Resolve strictly completed parent bars (`tf_p > child_tf`), restoring `4d/8d` only for live real bars."""
    if not bars_by_tf:
        return {}
    child_rank = TF_RANK.get(child_tf, -1)
    if child_rank < 0:
        return {}

    live_real = _is_live_real_bars(symbol, bars_by_tf)
    disk_cache = _get_disk_htf_cache(symbol) if live_real else None
    resolved: dict[str, list[dict[str, Any]]] = {}

    for tf_p in PARENT_TFS:
        if TF_RANK[tf_p] <= child_rank:
            continue
        cand = bars_by_tf.get(tf_p)
        if cand:
            if live_real and disk_cache is not None and tf_p in ("2d", "4d", "8d"):
                cand = _restore_multiday_metadata(
                    symbol, tf_p, cand, disk_cache["meta_by_open"].get(tf_p, {}),
                )
            resolved[tf_p] = cand
        elif live_real and disk_cache is not None and tf_p in ("4d", "8d"):
            disk_bars = disk_cache["tfs"].get(tf_p) or []
            filtered = [
                b for b in disk_bars
                if _strict_close_ts_bar_ext(b, tf_p) <= max_child_close_ts
            ]
            if filtered:
                resolved[tf_p] = filtered
    return resolved


def _get_parent_tb2_context(symbol: str, tf_p: str, p_bars: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Cached parent `TB2_SweepReclaim(require_ma_interact=True)` masks + causal timestamps."""
    n_p = len(p_bars)
    if n_p < MIN_PARENT_TOTAL_BARS:
        return None
    last_close_ts = _strict_close_ts_bar_ext(p_bars[-1], tf_p)
    cache_key = (
        symbol,
        tf_p,
        n_p,
        int(p_bars[0]["time"]),
        int(p_bars[-1]["time"]),
        last_close_ts,
        float(p_bars[0]["close"]),
        float(p_bars[-1]["high"]),
        float(p_bars[-1]["low"]),
        float(p_bars[-1]["close"]),
    )
    cached = _PARENT_TB2_CACHE.get(cache_key)
    if cached is not None:
        _PARENT_TB2_CACHE.move_to_end(cache_key)
        return cached

    times_open_p = np.array([int(b["time"]) for b in p_bars], dtype=np.int64)
    times_c_p = np.array([_strict_close_ts_bar_ext(b, tf_p) for b in p_bars], dtype=np.int64)
    times_c_mono_p = np.maximum.accumulate(times_c_p)

    mask_long = np.zeros(n_p, dtype=bool)
    mask_short = np.zeros(n_p, dtype=bool)
    hits = tbk.scan_two_bar_k(
        p_bars, symbol, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False,
    )
    for ev in hits:
        idx = int(ev["sig_idx"])
        if 0 <= idx < n_p:
            if int(ev["side"]) == 1:
                mask_long[idx] = True
            else:
                mask_short[idx] = True

    ctx = {
        "n_p": n_p,
        "times_open_p": times_open_p,
        "times_c_mono_p": times_c_mono_p,
        "tb_ma_mask": {1: mask_long, -1: mask_short},
    }
    _PARENT_TB2_CACHE[cache_key] = ctx
    while len(_PARENT_TB2_CACHE) > _PARENT_TB2_CACHE_MAX:
        _PARENT_TB2_CACHE.popitem(last=False)
    return ctx


def _is_gold_vetoed_by_v1(
    jv: int,
    side: int,
    child_times_open: np.ndarray,
    child_times_c: np.ndarray,
    parent_contexts: list[dict[str, Any]],
) -> bool:
    """Return True iff any causal `Band_Wide [3.5, 24.0]` parent shows opp `TB2_MA` in `[j_p-2, j_p]`."""
    tc = int(child_times_c[jv])
    opp = -int(side)
    for pctx in parent_contexts:
        j_p = int(np.searchsorted(pctx["times_c_mono_p"], tc, side="right")) - 1
        if j_p < 0:
            continue
        t_ov_start = max(int(child_times_open[0]), int(pctx["times_open_p"][0]))
        c_lo = int(np.searchsorted(child_times_open, t_ov_start, side="left"))
        p_lo = int(np.searchsorted(pctx["times_open_p"], t_ov_start, side="left"))
        n_c_causal = jv - c_lo + 1
        n_p_causal = j_p - p_lo + 1
        if n_p_causal < MIN_PARENT_OVERLAP_BARS or n_c_causal <= 0:
            continue
        k_bars_causal = float(n_c_causal) / float(n_p_causal)
        if BAND_WIDE_LO <= k_bars_causal <= BAND_WIDE_HI:
            lo_p = max(0, j_p - HTF_TB2_LOOKBACK_BARS)
            if bool(np.any(pctx["tb_ma_mask"][opp][lo_p : j_p + 1])):
                return True
    return False


def REGIME_FN_WITH_MODE(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    mode: str = ENTRY_MODE,
    min_stop_ticks: float = MIN_STOP_TICKS,
) -> dict[str, Any]:
    """Compute scan bundle + causal `V1_Gold_HTF_OppTB2MA` veto keys without mutating `v1` cache."""
    base_bundle = _v1._compute_scan_bundle(symbol, tf, bars, mode=mode, min_stop_ticks=min_stop_ticks)
    if not base_bundle.get("ready"):
        return dict(base_bundle, vetoed_keys=set())

    child_times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    child_times_c = base_bundle["times_c"]
    max_child_close_ts = int(child_times_c[-1]) if len(child_times_c) > 0 else 0

    parent_bars_map = _resolve_parent_bars_by_tf(symbol, tf, max_child_close_ts, bars_by_tf)
    parent_contexts: list[dict[str, Any]] = []
    for tf_p, p_bars in parent_bars_map.items():
        pctx = _get_parent_tb2_context(symbol, tf_p, p_bars)
        if pctx is not None:
            parent_contexts.append(pctx)

    vetoed_keys: set[tuple[int, int]] = set()
    if parent_contexts:
        for sig in base_bundle["signals"]:
            tier_code = int(sig["evo_tier"])
            if tier_code == evo2.EVO_TIER_B_V2_EARLY_REV:
                continue
            jv = int(sig["sig_idx"])
            sdv = int(sig["side"])
            if _is_gold_vetoed_by_v1(jv, sdv, child_times_open, child_times_c, parent_contexts):
                vetoed_keys.add((jv, sdv))

    ctx = dict(base_bundle)
    ctx["vetoed_keys"] = vetoed_keys
    ctx["stre_ctx_by_side"] = {}
    return ctx


def REGIME_GATE_FN(raw_sig: dict[str, Any], regime_ctx: dict[str, Any] | None) -> bool:
    """Gate `Gold_Core_A_IT` via `V1_Gold_HTF_OppTB2MA`; keep `Tier_B` 100% untouched."""
    if not regime_ctx or not regime_ctx.get("ready"):
        return False
    tier_code = int(raw_sig.get("evo_tier", 0))
    if tier_code == evo2.EVO_TIER_B_V2_EARLY_REV:
        return True
    key = (int(raw_sig["sig_idx"]), int(raw_sig["side"]))
    return key not in (regime_ctx.get("vetoed_keys") or set())


def ENTRY_FN_WITH_MODE(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    mode: str = ENTRY_MODE,
    min_stop_ticks: float = MIN_STOP_TICKS,
) -> list[dict[str, Any]]:
    """Return defensive copies of Evolved S-Curve v2 candidate signals with `v2` notes."""
    _ = bars_by_tf
    bundle = _v1._compute_scan_bundle(symbol, tf, bars, mode=mode, min_stop_ticks=min_stop_ticks)
    if not bundle.get("ready"):
        return []
    tick = float(bundle["tick"])
    out: list[dict[str, Any]] = []
    for sig in bundle["signals"]:
        sig_copy = dict(sig)
        stop_t = int(round(float(sig_copy["risk"]) / tick))
        sig_copy["note"] = _format_v2_signal_note(sig_copy, stop_t, mode)
        out.append(sig_copy)
    return out


def detect_gated_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    mode: str = ENTRY_MODE,
    min_stop_ticks: float = MIN_STOP_TICKS,
) -> list[dict[str, Any]]:
    """Convenience helper returning `ENTRY_FN` already filtered by `REGIME_GATE_FN`."""
    ctx = REGIME_FN_WITH_MODE(symbol, tf, bars, bars_by_tf, mode=mode, min_stop_ticks=min_stop_ticks)
    sigs = ENTRY_FN_WITH_MODE(symbol, tf, bars, bars_by_tf, mode=mode, min_stop_ticks=min_stop_ticks)
    return [s for s in sigs if REGIME_GATE_FN(s, ctx)]


def EXIT_FN_WITH_MODE(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
    *,
    mode: str = ENTRY_MODE,
    gold_base_mode: str = GOLD_BASE_EXIT_MODE,
    gold_policy: str = GOLD_EXIT_POLICY,
    tier_b_base_mode: str = TIER_B_BASE_EXIT_MODE,
    tier_b_policy: str = TIER_B_EXIT_POLICY,
) -> dict[str, Any]:
    """Delegate tier-routed exit simulation cleanly to `v1.EXIT_FN_WITH_MODE`."""
    return _v1.EXIT_FN_WITH_MODE(
        tr,
        bars,
        prep_micro,
        bars_by_tf,
        regime_ctx,
        mode=mode,
        gold_base_mode=gold_base_mode,
        gold_policy=gold_policy,
        tier_b_base_mode=tier_b_base_mode,
        tier_b_policy=tier_b_policy,
    )


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    return REGIME_FN_WITH_MODE(symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE)


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    return ENTRY_FN_WITH_MODE(symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE)


detect_signals = ENTRY_FN


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return EXIT_FN_WITH_MODE(tr, bars, prep_micro, bars_by_tf, regime_ctx, mode=ENTRY_MODE)
