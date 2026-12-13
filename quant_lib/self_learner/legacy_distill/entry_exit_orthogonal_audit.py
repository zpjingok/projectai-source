"""WO-02B: Decoupled Entry MFE/MAE Purity Audit & 4-Arm L3 Exit Orthogonal Decomposition (Route-B).

Implements the locked 2-step decoupled research protocol strictly on `<= 2024-12-31`
`CONSTITUTIONAL_ALL_15` real domestic main single contracts (`0` OOT_2025 / Vault_2026 reads):

- **Step 1 (Zero-Exit-Coupling Entry Geometry Audit, 0 free fitting parameters)**:
  1. Scans `SB1_NoW25` (`10m, 15m, 30m, 60m, 120m, 240m`) and `Evo2 v2` sub-cores
     (`Evo2_Tier_A`, `Evo2_Tier_C_IT`, `Evo2_Tier_B` on `15m, 30m, 60m, 120m, 240m`) across
     full 9 years (`2016–2024`) in one pass on real domestic main contracts (`next_open`,
     `C-05` limit-lock filter, Warmup Hard Lock, post-dominant survival bars retained strictly
     for settlement).
  2. Deduplicates per `(core, symbol, contract_id, timeframe, side)` using causal fixed
     `cooldown = 16` bars (`N_indep`).
  3. Measures denominator-independent `Net_Excursion_ATR(H) = (MFE_H - cost_1t_price - MAE_H) / ATR14_entry`
     across `H in (8, 16, 32, 48)` with locked primary criterion
     `H_core = 0.5 * (Net_Excursion_ATR(16) + Net_Excursion_ATR(32))`, PLUS `5m` sub-bar
     arbitrated `[-1R, +2R]` and `[-1R, +3R]` first-touch net expectancy (`H_max = 48` timeout
     settled at `next_open`).
  4. Compares against 5-seed matched random baselines (same symbol, segment, timeframe,
     `RiverContext` / `Evo2` HTF allowed-direction mask, `cooldown = 16` frequency, and
     empirical `stop_dist / ATR14` quantile-matched stop distance per `(core, symbol, tf, split)`).
  5. **Anti-Pollution Promotion Gate**: strictly reads ONLY `Dev (2023–2024)` + `N_indep_9y`
     sample floor (`>= 150` for `10m..120m`; `>= 80` for `240m` tagged `LOW_N_240M` if `< 150`).
     `OOF (2016–2022)` is PHYSICALLY EXCLUDED from Step-1 promotion logic.

- **Step 2 (4-Arm Zero-Fit Orthogonal Exit Decomposition on Surviving Cores)**:
  Freezes surviving Step-1 `(core, tf)` entries and replays full portfolio (`next_open`, `5m`
  sub-bars, `C-05`, `<= 80%` proportional margin, `0.5%` risk, `K=1`, `1t/2t` costs) across:
    - `E0_Baseline_StepBECh3`: original `X-CH3_StepBE` (`1.4R/-0.35R`, `2.0R/BE`, `3.0R/3ATR`, 48b)
    - `E1_Pure_XCH3_NoStepBE`: no `1.4R/2.0R` tighten/BE; `3.0R/3ATR` + 48b stagnant
    - `E2_DelayedBE2p5R_Ch3`: no `1.4R`; `2.5R -> BE (+max(0.15R, 2t))` + `3.0R/3ATR` + 48b
    - `E3_MA20x35_After1R`: fixed `-1R` hard SL; NO StepBE, NO 3ATR trail, NO 48b stagnant;
      arms ONLY when `best_fav_r >= 1.0` AND `side * (MA20 - MA35) > 0`; once armed, closes
      strictly at `bar t+1 open` (with `C-05` deferral) after any completed close with
      `side * (MA20 - MA35) < 0`.
  Evaluates joint batch Studentized WRC / Hansen SPA against `runs/evolution_ledger.jsonl`,
  tracks `L1~L4` & `Top-5%` fat-tail migration, appends all trials honestly, and renders
  `runs/wo02b_entry_purity_and_exit_4arm_report.md` purely from JSON (Iron Rule 7).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import zlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from e08_backtest import core_v1 as core
from quant_lib.entries.sb1_trend_pullback import (
    SB1Config,
    assert_no_warmup_signals,
    prepare_sb1_context,
    scan_sb1_raw_candidates,
)
from quant_lib.exits.step_be_ch3 import (
    StepBECh3Config,
    compute_shadow_atr14,
    simulate_step_be_ch3_tradable,
)
from quant_lib.regimes.river_context import compute_river_state_from_ch, is_river_allowed
from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    OHLCVSeries,
    PROJECT_ROOT,
    get_or_build_cost_spec,
    load_cost_specs,
    normalize_code,
)
from quant_lib.self_learner.exit_learner import is_next_open_blocked_by_limit_lock
from quant_lib.self_learner.legacy_distill.ablation_distiller import (
    _build_synchronized_daily_r,
    _evaluate_batch_wrc_vs_c0,
    classify_losses_l1_l4,
)
from quant_lib.self_learner.legacy_distill.parity_replicator import (
    DEFAULT_ARCHIVE_ROOT,
    MainContractSegment,
    PortfolioPolicyConfig,
    TS_2023_START,
    TS_2025_START,
    _series_to_feature_cache,
    _strict_no_post2024_evo2_disk_guard,
    _synthesize_multiday_bars_from_1d,
    compute_constitutional_7_metrics,
    load_pre2025_domestic_index_bars,
    load_pre2025_main_contract_segments,
    replay_portfolio_from_raw_candidates,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    _calibrate_subbar_break_profile,
    _defer_adverse_limit_lock_exit,
    _verify_subbar_slice_integrity,
)
from quant_lib.self_learner.phase3_atlas.sample_atlas import assert_no_post_2024_timestamps
from quant_lib.self_learner.phase3_atlas.wide_context_features import compute_wide_context_18d
from quant_lib.self_learner.phase3_relay.wrc_ledger_gate import (
    DEFAULT_EVOLUTION_LEDGER,
    record_rule_or_probe_trial_to_ledger,
)
from quant_lib.self_learner.stats_gate import white_reality_check_stationary_bootstrap

DEFAULT_WO02B_RESULTS_JSON: Path = (
    PROJECT_ROOT / "runs" / "wo02b_entry_purity_and_exit_4arm_results.json"
)
DEFAULT_WO02B_REPORT_MD: Path = (
    PROJECT_ROOT / "runs" / "wo02b_entry_purity_and_exit_4arm_report.md"
)

HYPOTHESIS_ONE_SENTENCE: str = (
    "剥离 W25 止损宽度误杀与 StepBE (1.4R/2.0R) 小周期过早提损耦合后，在 15 品种真实主力单合约上，"
    "部分原生入场核在中周期（15m~240m）具备显著优于同频顺势随机基线的固定窗口净有利偏度；"
    "且针对 L3（曾达 >= +1.4R 终亏单）推迟提损或改用 >= +1.0R 武装后的 MA20/MA35 趋势结构破位离场，"
    "可在零新增拟合参数下于 1t/2t 双成本口径显著改善净期望与 MAR_R。"
)

SB1_TFS: tuple[str, ...] = ("10m", "15m", "30m", "60m", "120m", "240m")
EVO2_TFS: tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m")
ALL_SCAN_TFS: tuple[str, ...] = ("10m", "15m", "30m", "60m", "120m", "240m")
EVO2_PARENT_LOAD_TFS: tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")

ENTRY_CORES_ALL: tuple[str, ...] = (
    "SB1_NoW25",
    "Evo2_Tier_A",
    "Evo2_Tier_C_IT",
    "Evo2_Tier_B",
)
CORE_TIMEFRAMES: dict[str, tuple[str, ...]] = {
    "SB1_NoW25": SB1_TFS,
    "Evo2_Tier_A": EVO2_TFS,
    "Evo2_Tier_C_IT": EVO2_TFS,
    "Evo2_Tier_B": EVO2_TFS,
}
CORE_CN_NAMES: dict[str, str] = {
    "SB1_NoW25": "S-B1去W25入场核",
    "Evo2_Tier_A": "Evo2主趋势Tier_A",
    "Evo2_Tier_C_IT": "Evo2中继Tier_C_IT",
    "Evo2_Tier_B": "Evo2首浪反转Tier_B",
}

H_WINDOWS: tuple[int, ...] = (8, 16, 32, 48)
COOLDOWN_BARS: int = 16
H_MAX_BARRIER: int = 48
MIN_N_INDEP_STANDARD: int = 150
MIN_N_INDEP_240M: int = 80
N_RANDOM_SEEDS_DEFAULT: int = 5

STEP2_EXIT_ARMS: tuple[tuple[str, str, str], ...] = (
    ("E0_Baseline_StepBECh3", "E0 原版阶梯保本吊灯", "exit_e0"),
    ("E1_Pure_XCH3_NoStepBE", "E1 纯3ATR宽幅吊灯(无早提损)", "exit_e1"),
    ("E2_DelayedBE2p5R_Ch3", "E2 延迟保本2.5R+3ATR吊灯", "exit_e2"),
    ("E3_MA20x35_After1R", "E3 1R武装MA20/35破位次棒开盘离场", "exit_e3"),
)

CFG_E0_STEPBE = StepBECh3Config(
    tighten_r=1.4,
    tighten_sl_r=-0.35,
    be_trigger_r=2.0,
    be_offset_r=0.15,
    be_min_ticks=2.0,
    trail_trigger_r=3.0,
    trail_atr_mult=3.0,
    stagnant_bars=48,
    stagnant_req_r=2.0,
    enable_step_be=True,
)
CFG_E1_PURE_XCH3 = StepBECh3Config(
    enable_step_be=False,
    trail_trigger_r=3.0,
    trail_atr_mult=3.0,
    stagnant_bars=48,
    stagnant_req_r=2.0,
)
CFG_E2_DELAYED_BE25 = StepBECh3Config(
    tighten_r=1e9,
    tighten_sl_r=-1.0,
    be_trigger_r=2.5,
    be_offset_r=0.15,
    be_min_ticks=2.0,
    trail_trigger_r=3.0,
    trail_atr_mult=3.0,
    stagnant_bars=48,
    stagnant_req_r=2.0,
    enable_step_be=True,
)


@dataclass(frozen=True)
class Step1PromotionVerdict:
    core: str
    timeframe: str
    n_indep_9y: int
    n_indep_dev: int
    sample_floor_required: int
    low_n_240m_tag: bool
    passes_sample_floor: bool
    dev_delta_h_core_vs_rand: float
    dev_h_core_boot_p: float
    passes_h_core_dev: bool
    dev_e_r_barrier2_1t: float
    dev_delta_e_r_barrier2_vs_rand: float
    passes_barrier2_dev: bool
    promoted_to_step2: bool
    rejection_reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_causal_sma(close_arr: np.ndarray, period: int) -> np.ndarray:
    """Strictly causal simple moving average `SMA[t] = mean(close[t-p+1..t])` (NaN for `t < p-1`)."""
    c = np.asarray(close_arr, dtype=np.float64)
    n = c.size
    p = int(period)
    out = np.full(n, np.nan, dtype=np.float64)
    if p <= 0 or n < p:
        return out
    cs = np.concatenate(([0.0], np.cumsum(c)))
    out[p - 1 :] = (cs[p:] - cs[:-p]) / float(p)
    return out


def compute_fixed_window_excursions(
    series: OHLCVSeries,
    signal_idx: int,
    side: int,
    atr_entry: float,
    *,
    horizons: Sequence[int] = H_WINDOWS,
) -> dict[str, Any]:
    """Measure denominator-independent ATR-unit MFE/MAE & net excursion across fixed `H` bars.

    Entry occurs strictly at `entry_idx = signal_idx + 1` (`next_open`, subject to `C-05`).
    100% long/short mirror-symmetric; zero exit-rule coupling.
    """
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    t_idx = int(signal_idx)
    entry_idx = t_idx + 1
    if t_idx < 0 or entry_idx >= series.n:
        return {"executed": False, "skip_reason": "no_next_bar"}
    if is_next_open_blocked_by_limit_lock(series, t_idx, side):
        return {"executed": False, "skip_reason": "blocked_limit_lock"}

    entry_px = float(series.open[entry_idx])
    atr = float(atr_entry)
    if not (math.isfinite(entry_px) and entry_px > 0.0 and math.isfinite(atr) and atr > 0.0):
        return {"executed": False, "skip_reason": "invalid_price_or_atr"}

    c1_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    by_h: dict[int, dict[str, float | bool]] = {}
    h_arr = series.high
    l_arr = series.low
    n = series.n

    for h in horizons:
        hh = int(h)
        end_i = min(entry_idx + hh - 1, n - 1)
        truncated = bool(entry_idx + hh - 1 >= n)
        if side == 1:
            mfe_px = max(0.0, float(np.max(h_arr[entry_idx : end_i + 1])) - entry_px)
            mae_px = max(0.0, entry_px - float(np.min(l_arr[entry_idx : end_i + 1])))
        else:
            mfe_px = max(0.0, entry_px - float(np.min(l_arr[entry_idx : end_i + 1])))
            mae_px = max(0.0, float(np.max(h_arr[entry_idx : end_i + 1])) - entry_px)
        mfe_atr = mfe_px / atr
        mae_atr = mae_px / atr
        net_exc_atr = (mfe_px - c1_px - mae_px) / atr
        by_h[hh] = {
            "mfe_atr": float(mfe_atr),
            "mae_atr": float(mae_atr),
            "net_excursion_atr": float(net_exc_atr),
            "truncated": truncated,
        }

    h_core = 0.5 * (
        float(by_h[16]["net_excursion_atr"]) + float(by_h[32]["net_excursion_atr"])
    ) if (16 in by_h and 32 in by_h) else 0.0

    return {
        "executed": True,
        "entry_idx": entry_idx,
        "entry_px": entry_px,
        "atr_entry": atr,
        "cost_1t_price": c1_px,
        "by_h": by_h,
        "h_core": float(h_core),
    }


def simulate_fixed_barrier_first_touch(
    series: OHLCVSeries,
    signal_idx: int,
    side: int,
    *,
    explicit_sl_price: float,
    tp_r_mult: float = 2.0,
    max_bars: int = H_MAX_BARRIER,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    atr_eff_at_signal: float | None = None,
    use_risk_floor_half_atr: bool = False,
) -> dict[str, Any]:
    """Causal `[-1R, +tp_r_mult*R]` first-touch barrier with `5m` sub-bar sequencing & `H_max` `next_open` timeout.

    Conservative tie-break: whenever BOTH `-1R` SL and `+tp_r_mult*R` TP touch inside the SAME `5m`
    sub-bar (or when verified `5m` sub-bars are unavailable), `-1R` SL wins first.
    """
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    t_idx = int(signal_idx)
    entry_idx = t_idx + 1
    n = series.n
    if t_idx < 0 or entry_idx >= n:
        return {"executed": False, "skip_reason": "no_next_bar"}
    if is_next_open_blocked_by_limit_lock(series, t_idx, side):
        return {"executed": False, "skip_reason": "blocked_limit_lock"}

    d = float(side)
    tick = max(float(series.cost_spec.tick), 1e-12)
    entry_px = float(series.open[entry_idx])
    sl_raw = float(explicit_sl_price)
    if not (math.isfinite(entry_px) and entry_px > 0.0 and math.isfinite(sl_raw)):
        return {"executed": False, "skip_reason": "invalid_price"}
    if d * (entry_px - sl_raw) <= 0.5 * tick:
        return {"executed": False, "skip_reason": "entry_gap_beyond_sl"}

    stop_dist_exec = abs(entry_px - sl_raw)
    if use_risk_floor_half_atr and atr_eff_at_signal is not None and float(atr_eff_at_signal) > 0.0:
        rk = max(stop_dist_exec, 0.5 * float(atr_eff_at_signal), tick)
    else:
        rk = max(stop_dist_exec, tick)

    sl_px = entry_px - d * rk
    tp_px = entry_px + d * float(tp_r_mult) * rk
    c1_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)) / rk
    c2_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)) / rk

    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1
    if sub_series is not None and sub_series.n > 0 and sub_profile is None:
        sub_profile = _calibrate_subbar_break_profile(sub_series, parent_series=series)

    end_h = min(entry_idx + int(max_bars) - 1, n - 1)
    exit_idx = end_h
    exit_px = float(series.close[end_h])
    outcome = "timeout"
    hit_resolved = False

    for cur_i in range(entry_idx, end_h + 1):
        om = float(series.open[cur_i])
        hm = float(series.high[cur_i])
        lm = float(series.low[cur_i])
        fav_px = hm if side == 1 else lm
        adv_px = lm if side == 1 else hm

        # 1. Opening gap check (SL checked first conservatively)
        if d * (om - sl_px) <= 1e-12:
            exit_idx, exit_px, _ = _defer_adverse_limit_lock_exit(series, cur_i, om, side)
            outcome = "sl"
            hit_resolved = True
            break
        if d * (om - tp_px) >= -1e-12:
            exit_idx, exit_px = cur_i, om
            outcome = "tp"
            hit_resolved = True
            break

        hit_sl = d * (adv_px - sl_px) <= 1e-12
        hit_tp = d * (fav_px - tp_px) >= -1e-12
        if hit_sl and not hit_tp:
            exit_idx, exit_px, _ = _defer_adverse_limit_lock_exit(series, cur_i, sl_px, side)
            outcome = "sl"
            hit_resolved = True
            break
        if hit_tp and not hit_sl:
            exit_idx, exit_px = cur_i, tp_px
            outcome = "tp"
            hit_resolved = True
            break
        if hit_sl and hit_tp:
            # D-75 5m sub-bar sequencing; same-5m-bar double touch -> SL wins conservatively!
            resolved_sub = "sl"
            fill_sub = sl_px
            bo = int(series.open_ts[cur_i])
            bc = int(series.close_ts[cur_i])
            if sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts:
                lo_s = int(np.searchsorted(sub_series.open_ts, bo, side="left"))
                hi_s = int(np.searchsorted(sub_series.open_ts, bc, side="left"))
                if _verify_subbar_slice_integrity(
                    sub_series, lo_s, hi_s, bo, bc,
                    parent_high=hm, parent_low=lm, precomputed_profile=sub_profile,
                ):
                    for ks in range(lo_s, hi_s):
                        so = float(sub_series.open[ks])
                        sh = float(sub_series.high[ks])
                        sl_s = float(sub_series.low[ks])
                        s_fav = sh if side == 1 else sl_s
                        s_adv = sl_s if side == 1 else sh
                        if d * (so - sl_px) <= 1e-12:
                            resolved_sub, fill_sub = "sl", so
                            break
                        if d * (so - tp_px) >= -1e-12:
                            resolved_sub, fill_sub = "tp", so
                            break
                        s_hit_sl = d * (s_adv - sl_px) <= 1e-12
                        s_hit_tp = d * (s_fav - tp_px) >= -1e-12
                        if s_hit_sl:
                            # Same-5m-bar double touch -> conservative SL first!
                            resolved_sub, fill_sub = "sl", sl_px
                            break
                        if s_hit_tp:
                            resolved_sub, fill_sub = "tp", tp_px
                            break
            if resolved_sub == "sl":
                exit_idx, exit_px, _ = _defer_adverse_limit_lock_exit(series, cur_i, fill_sub, side)
                outcome = "sl"
            else:
                exit_idx, exit_px = cur_i, fill_sub
                outcome = "tp"
            hit_resolved = True
            break

    if not hit_resolved:
        # Unresolved at H_max=48 close -> settle strictly at bar `end_h + 1` open (with C-05 deferral)
        if end_h + 1 < n:
            nx = end_h + 1
            exit_idx, exit_px, _ = _defer_adverse_limit_lock_exit(
                series, nx, float(series.open[nx]), side
            )
        else:
            exit_idx, exit_px, _ = _defer_adverse_limit_lock_exit(
                series, end_h, float(series.close[end_h]), side
            )
        outcome = "timeout"

    raw_0t_r = float(d * (exit_px - entry_px) / rk)
    return {
        "executed": True,
        "outcome": outcome,
        "exit_idx": int(exit_idx),
        "exit_px": float(exit_px),
        "raw_0t_r": raw_0t_r,
        "net_1t_r": float(raw_0t_r - c1_r),
        "net_2t_r": float(raw_0t_r - c2_r),
    }


def simulate_ma20x35_after_1r_tradable(
    series: OHLCVSeries,
    signal_idx: int,
    side: int,
    *,
    explicit_sl_price: float,
    ma20_arr: np.ndarray | None = None,
    ma35_arr: np.ndarray | None = None,
    arm_mfe_r: float = 1.0,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    atr_eff_at_signal: float | None = None,
    max_hold_bars: int = 960,
    use_risk_floor_half_atr: bool = False,
) -> dict[str, Any]:
    """Zero-parameter causal `E3_MA20x35_After1R` tradable exit simulator (100% mirror-symmetric).

    Exact rules:
      1. Fixed `-1R` structural hard stop throughout (D-75 `5m` sub-bar arbitration + `C-05` deferral).
         NO `1.4R/2.0R` StepBE, NO `3*ATR` chandelier trail, NO 48-bar stagnant close.
      2. Arming lock `armed_e3` (starts `False`): after bar `cur_i` survives `-1R` SL, sets
         `armed_e3 = True` permanently once `best_fav_r >= arm_mfe_r (1.0)` AND
         `side * (MA20[cur_i] - MA35[cur_i]) > 0` (pro-trend alignment prerequisite prevents
         killing Wave-1 / deep-pullback entries on bar 1 when `MA20` is still opposite `MA35`).
      3. Once `armed_e3 == True`, on any completed bar `cur_i` closing with
         `side * (MA20[cur_i] - MA35[cur_i]) < 0`, exits strictly at **`bar cur_i + 1` `open`**
         (with `C-05` adverse limit-lock deferral) — NEVER fills at `Close[cur_i]`.
    """
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    t_idx = int(signal_idx)
    entry_idx = t_idx + 1
    end_lim = min(series.n - 1, t_idx + int(max_hold_bars))
    if t_idx < 0 or entry_idx > end_lim:
        return {"executed": False, "skip_reason": "no_next_bar"}
    if is_next_open_blocked_by_limit_lock(series, t_idx, side):
        return {"executed": False, "skip_reason": "blocked_limit_lock"}

    d = float(side)
    tick = max(float(series.cost_spec.tick), 1e-12)
    entry_px = float(series.open[entry_idx])
    sl_raw = float(explicit_sl_price)
    if not (math.isfinite(entry_px) and entry_px > 0.0 and math.isfinite(sl_raw)):
        return {"executed": False, "skip_reason": "invalid_price"}
    if d * (entry_px - sl_raw) <= 0.5 * tick:
        return {"executed": False, "skip_reason": "entry_gap_beyond_sl"}

    stop_dist_exec = abs(entry_px - sl_raw)
    if use_risk_floor_half_atr and atr_eff_at_signal is not None and float(atr_eff_at_signal) > 0.0:
        rk = max(stop_dist_exec, 0.5 * float(atr_eff_at_signal), tick)
    else:
        rk = max(stop_dist_exec, tick)
    init_sl_abs = entry_px - d * rk
    sl_rel = -rk

    c1_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)) / rk
    c2_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)) / rk

    m20 = ma20_arr if ma20_arr is not None else compute_causal_sma(series.close, 20)
    m35 = ma35_arr if ma35_arr is not None else compute_causal_sma(series.close, 35)

    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1
    if sub_series is not None and sub_series.n > 0 and sub_profile is None:
        sub_profile = _calibrate_subbar_break_profile(sub_series, parent_series=series)

    armed_e3 = False
    armed_idx: int | None = None
    trigger_close_idx: int | None = None
    best_fav = 0.0
    max_mae_r = 0.0
    mfe_by_bar: dict[int, float] = {}
    mae_by_bar: dict[int, float] = {}

    final_exit_px = float(series.close[end_lim])
    final_exit_idx = end_lim
    exit_reason = "contract_end_settle"
    deferred_limit_lock = False
    exited = False

    for cur_i in range(entry_idx, end_lim + 1):
        bo = int(series.open_ts[cur_i])
        bc = int(series.close_ts[cur_i])
        om = float(series.open[cur_i])
        hm = float(series.high[cur_i])
        lm = float(series.low[cur_i])
        cm = float(series.close[cur_i])

        o_rel = d * (om - entry_px)
        fav_rel = (hm - entry_px) if side == 1 else (entry_px - lm)
        adv_rel = (lm - entry_px) if side == 1 else (entry_px - hm)

        # 1. Opening gap past fixed -1R SL
        if o_rel <= sl_rel + 1e-12:
            ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(series, cur_i, om, side)
            final_exit_idx, final_exit_px = ex_i, ex_px
            deferred_limit_lock = deferred_limit_lock or was_def
            exit_reason = "sl_gap"
            max_mae_r = max(max_mae_r, max(0.0, -d * (ex_px - entry_px) / rk))
            exited = True
            break

        # 2. Intrabar fixed -1R SL hit with D-75 5m sub-bar sequencing for exact pre-stop MFE
        if adv_rel <= sl_rel + 1e-12:
            pre_stop_fav = max(0.0, o_rel)
            pre_stop_mae = max(0.0, -sl_rel / rk)
            fill_px = init_sl_abs
            if sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts:
                lo_s = int(np.searchsorted(sub_series.open_ts, bo, side="left"))
                hi_s = int(np.searchsorted(sub_series.open_ts, bc, side="left"))
                if _verify_subbar_slice_integrity(
                    sub_series, lo_s, hi_s, bo, bc,
                    parent_high=hm, parent_low=lm, precomputed_profile=sub_profile,
                ):
                    for ks in range(lo_s, hi_s):
                        so_r = d * (float(sub_series.open[ks]) - entry_px)
                        sf_r = (
                            (float(sub_series.high[ks]) - entry_px)
                            if side == 1
                            else (entry_px - float(sub_series.low[ks]))
                        )
                        sa_r = (
                            (float(sub_series.low[ks]) - entry_px)
                            if side == 1
                            else (entry_px - float(sub_series.high[ks]))
                        )
                        if so_r <= sl_rel + 1e-12:
                            fill_px = float(sub_series.open[ks])
                            break
                        if sa_r <= sl_rel + 1e-12:
                            fill_px = init_sl_abs
                            break
                        pre_stop_fav = max(pre_stop_fav, sf_r)
                        pre_stop_mae = max(pre_stop_mae, max(0.0, -sa_r / rk))
            if pre_stop_fav > best_fav:
                best_fav = pre_stop_fav
            max_mae_r = max(max_mae_r, pre_stop_mae, max(0.0, -d * (fill_px - entry_px) / rk))
            ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(series, cur_i, fill_px, side)
            final_exit_idx, final_exit_px = ex_i, ex_px
            deferred_limit_lock = deferred_limit_lock or was_def
            exit_reason = "sl_normal"
            exited = True
            break

        # 3. Bar survived -1R SL: update causal MFE/MAE
        if fav_rel > best_fav:
            best_fav = fav_rel
        max_mae_r = max(max_mae_r, max(0.0, -adv_rel / rk))
        bars_held = cur_i - t_idx
        if bars_held <= 8:
            mfe_by_bar[bars_held] = float(best_fav / rk)
            mae_by_bar[bars_held] = float(max_mae_r)

        # 4. E3 Arming lock + MA20/MA35 structural break -> strict `bar cur_i + 1` open settlement
        v20 = float(m20[cur_i]) if cur_i < len(m20) else float("nan")
        v35 = float(m35[cur_i]) if cur_i < len(m35) else float("nan")
        if math.isfinite(v20) and math.isfinite(v35):
            ma_diff = d * (v20 - v35)
            if not armed_e3:
                if (best_fav / rk) >= float(arm_mfe_r) - 1e-12 and ma_diff > 0.0:
                    armed_e3 = True
                    armed_idx = cur_i
            else:
                if ma_diff < 0.0:
                    trigger_close_idx = cur_i
                    if cur_i + 1 <= end_lim:
                        nx = cur_i + 1
                        ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(
                            series, nx, float(series.open[nx]), side
                        )
                        final_exit_idx, final_exit_px = ex_i, ex_px
                        deferred_limit_lock = deferred_limit_lock or was_def
                        exit_reason = "ma20x35_break_next_open"
                    else:
                        ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(
                            series, end_lim, cm, side
                        )
                        final_exit_idx, final_exit_px = ex_i, ex_px
                        deferred_limit_lock = deferred_limit_lock or was_def
                        exit_reason = "ma20x35_break_eod_cutoff"
                    exited = True
                    break

    if not exited:
        ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(
            series, end_lim, float(series.close[end_lim]), side
        )
        final_exit_idx, final_exit_px = ex_i, ex_px
        deferred_limit_lock = deferred_limit_lock or was_def

    raw_0t_r = float(d * (final_exit_px - entry_px) / rk)
    is_true_sl = exit_reason in ("sl_normal", "sl_gap")
    sl_overshoot_r = max(0.0, (-raw_0t_r) - 1.0) if is_true_sl else 0.0
    return {
        "executed": True,
        "skip_reason": None,
        "entry_idx": int(entry_idx),
        "entry_px": float(entry_px),
        "entry_ts": int(series.open_ts[entry_idx]),
        "signal_open_ts": int(series.open_ts[t_idx]),
        "signal_close_ts": int(series.close_ts[t_idx]),
        "exit_idx": int(final_exit_idx),
        "exit_px": float(final_exit_px),
        "exit_ts": int(series.close_ts[final_exit_idx]),
        "breakeven_idx": None,
        "breakeven_close_ts": None,
        "bars_held": max(1, int(final_exit_idx - t_idx)),
        "init_sl_p": float(init_sl_abs),
        "final_sl_p": float(init_sl_abs),
        "risk": float(rk),
        "stop_pct": float(rk / max(entry_px, 1e-12)),
        "stop_ticks": float(rk / tick),
        "cost_1t_r": float(c1_r),
        "cost_2t_r": float(c2_r),
        "raw_0t_r": raw_0t_r,
        "net_0t_r": raw_0t_r,
        "net_1t_r": float(raw_0t_r - c1_r),
        "net_2t_r": float(raw_0t_r - c2_r),
        "exit_reason": exit_reason,
        "is_true_sl": bool(is_true_sl),
        "sl_overshoot_r": float(sl_overshoot_r),
        "mfe_r": float(best_fav / rk),
        "mae_r": float(max_mae_r),
        "mfe_by_bar": mfe_by_bar,
        "mae_by_bar": mae_by_bar,
        "armed_e3": bool(armed_e3),
        "armed_idx": armed_idx,
        "trigger_close_idx": trigger_close_idx,
        "deferred_limit_lock": bool(deferred_limit_lock),
    }


def apply_causal_cooldown(
    records: Sequence[Mapping[str, Any]],
    *,
    cooldown_bars: int = COOLDOWN_BARS,
) -> list[dict[str, Any]]:
    """Causal non-overlapping deduplication (`sig_idx - last_idx >= cooldown_bars`) per `(contract_id, side)`."""
    ordered = sorted(records, key=lambda r: (int(r["entry_idx"]), int(r["side"])))
    last_by_key: dict[tuple[str, int], int] = {}
    out: list[dict[str, Any]] = []
    for rec in ordered:
        key = (str(rec.get("contract_id", "")), int(rec["side"]))
        idx = int(rec["entry_idx"])
        prev = last_by_key.get(key)
        if prev is not None and (idx - prev) < int(cooldown_bars):
            continue
        last_by_key[key] = idx
        out.append(dict(rec))
    return out


def sample_quantile_matched_ratios(
    emp_ratios: Sequence[float],
    k_need: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Draw `k_need` stop_dist/ATR14 ratios matching the empirical candidate quantile distribution."""
    arr = np.asarray([float(x) for x in emp_ratios if math.isfinite(float(x)) and float(x) > 0.0], dtype=np.float64)
    if arr.size == 0 or k_need <= 0:
        return np.full(max(0, int(k_need)), 1.5, dtype=np.float64)
    # Stratified empirical quantile grid shuffled without replacement -> exact marginal distribution match
    qs = (np.arange(int(k_need), dtype=np.float64) + 0.5) / float(k_need)
    matched = np.quantile(arr, qs)
    rng.shuffle(matched)
    return matched


def compute_step1_block_bootstrap_p(
    cand_events: Sequence[Mapping[str, Any]],
    rand_streams: Sequence[Sequence[Mapping[str, Any]]],
    *,
    metric_key: str = "h_core",
    avg_block_len: float = 5.0,
    n_boot: int = 2000,
    seed: int = 20261213,
) -> dict[str, Any]:
    """Trading-day stationary block-bootstrap one-sided p-value of candidate vs matched random `H_core`."""
    if not cand_events:
        return {"valid": False, "n_days": 0, "obs_excess_mean": 0.0, "p_value": 1.0, "studentized_t": 0.0}
    all_ts = [int(e["entry_close_ts"]) for e in cand_events]
    valid_rands = [rs for rs in rand_streams if rs]
    for rs in valid_rands:
        all_ts.extend(int(e["entry_close_ts"]) for e in rs)
    ts_arr = np.asarray(all_ts, dtype=np.int64)
    assert_no_post_2024_timestamps(ts_arr, context="wo02b_step1_boot")
    uniq_days = np.unique((ts_arr + 3 * 3600) // 86400)
    if uniq_days.size < 5 or not valid_rands:
        return {"valid": False, "n_days": int(uniq_days.size), "obs_excess_mean": 0.0, "p_value": 1.0, "studentized_t": 0.0}

    cand_day = _build_synchronized_daily_r(cand_events, uniq_days, metric_key=metric_key)
    rand_days = np.vstack([
        _build_synchronized_daily_r(rs, uniq_days, metric_key=metric_key)
        for rs in valid_rands
    ])
    mean_rand_n = float(np.mean([len(rs) for rs in valid_rands]))
    scale = float(len(cand_events)) / max(mean_rand_n, 1.0)
    excess_day = cand_day - np.mean(rand_days, axis=0) * scale

    wrc = white_reality_check_stationary_bootstrap(
        excess_day[None, :],
        avg_block_len=avg_block_len,
        n_boot=int(n_boot),
        seed=int(seed),
    )
    obs_mean = float(wrc.get("best_trial_mean") or 0.0)
    stud_t = float(wrc.get("best_trial_studentized_t") or 0.0)
    p_val = float(wrc.get("studentized_wrc_p_value") if wrc.get("studentized_wrc_p_value") is not None else 1.0)
    if obs_mean <= 0.0:
        p_val = max(p_val, 0.5)
    return {
        "valid": bool(wrc.get("valid", False)),
        "n_days": int(uniq_days.size),
        "obs_daily_excess_mean": round(obs_mean, 6),
        "studentized_t": round(stud_t, 4),
        "p_value": round(p_val, 5),
    }


def evaluate_step1_promotion_gate(
    *,
    core_name: str,
    timeframe: str,
    dev_summary: Mapping[str, Any],
    n_indep_9y: int,
) -> Step1PromotionVerdict:
    """Strict anti-pollution Step-1 promotion gate.

    PHYSICALLY ACCEPTS ONLY `dev_summary` (Dev 2023–2024) + `n_indep_9y` total sample count.
    `OOF (2016–2022)` MUST NEVER be passed to or read by this function!
    """
    tf = str(timeframe)
    n9 = int(n_indep_9y)
    n_dev = int(dev_summary.get("n_indep", 0))
    is_240m = tf == "240m"
    req_floor = MIN_N_INDEP_240M if is_240m else MIN_N_INDEP_STANDARD
    low_n_240m = bool(is_240m and MIN_N_INDEP_240M <= n9 < MIN_N_INDEP_STANDARD)
    pass_n = bool(n9 >= req_floor)

    delta_h = float(dev_summary.get("delta_h_core_vs_rand", 0.0))
    boot_p = float(dev_summary.get("h_core_boot_p_value", 1.0))
    pass_h = bool(delta_h > 0.0 and boot_p < 0.05)

    e_b2 = float(dev_summary.get("e_r_barrier2_1t", 0.0))
    delta_b2 = float(dev_summary.get("delta_e_r_barrier2_vs_rand", 0.0))
    pass_b2 = bool(e_b2 > 0.0 and delta_b2 > 0.0)

    reasons: list[str] = []
    if not pass_n:
        reasons.append(f"N_indep_9y={n9}<{req_floor}")
    if not pass_h:
        reasons.append(f"Dev_H_core(delta={delta_h:+.4f},p={boot_p:.4f})")
    if not pass_b2:
        reasons.append(f"Dev_B2(E={e_b2:+.4f},delta={delta_b2:+.4f})")

    return Step1PromotionVerdict(
        core=str(core_name),
        timeframe=tf,
        n_indep_9y=n9,
        n_indep_dev=n_dev,
        sample_floor_required=req_floor,
        low_n_240m_tag=low_n_240m,
        passes_sample_floor=pass_n,
        dev_delta_h_core_vs_rand=round(delta_h, 5),
        dev_h_core_boot_p=round(boot_p, 5),
        passes_h_core_dev=pass_h,
        dev_e_r_barrier2_1t=round(e_b2, 5),
        dev_delta_e_r_barrier2_vs_rand=round(delta_b2, 5),
        passes_barrier2_dev=pass_b2,
        promoted_to_step2=bool(pass_n and pass_h and pass_b2),
        rejection_reasons=tuple(reasons),
    )


def _extract_symbol_wo02b_worker(task: tuple[Any, ...]) -> dict[str, Any]:
    """Per-symbol parallel extractor: loads each `(symbol, tf)` main segment ONCE for Step 1 & Step 2."""
    sym, archive_root_str, start_date, end_date, n_random_seeds = task
    from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as evo2_v2

    code = normalize_code(sym)
    archive_root = Path(archive_root_str)
    specs = load_cost_specs()
    spec = get_or_build_cost_spec(code, cost_specs=specs)
    tick = float(spec.tick)
    sec = str(spec.sector)

    index_cache: dict[tuple[str, str], OHLCVSeries] = {}
    idx_htf_bars: dict[str, list[dict[str, Any]]] = {}

    # 1. Load pre-2025 index HTF bars once per symbol for Evo2 v2 multi-TF regime gate (causal <= 2024)
    with _strict_no_post2024_evo2_disk_guard():
        for htf in EVO2_PARENT_LOAD_TFS:
            try:
                w_start = "2013-01-01" if htf == "1d" else "2015-01-01"
                ser_i, b_i = load_pre2025_domestic_index_bars(
                    code, htf, start_date=w_start, end_date=end_date,
                    archive_root=archive_root, cost_specs=specs,
                )
                index_cache[(code, htf)] = ser_i
                idx_htf_bars[htf] = b_i
            except (FileNotFoundError, ValueError):
                continue
        if "1d" in idx_htf_bars and len(idx_htf_bars["1d"]) >= 16:
            idx_htf_bars["2d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 2)
            idx_htf_bars["4d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 4)
            idx_htf_bars["8d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 8)

    cfg_sb1 = SB1Config(timeframes=SB1_TFS, use_river_context=True, use_w25_risk_gate=False)

    # Outputs keyed by (core, tf)
    raw_exec_by_ct: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    indep_by_ct: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    rand_by_ct_seed: dict[tuple[str, str], list[list[dict[str, Any]]]] = {
        (c_k, tf_k): [[] for _ in range(int(n_random_seeds))]
        for c_k in ENTRY_CORES_ALL
        for tf_k in CORE_TIMEFRAMES[c_k]
    }
    seg_counts_by_tf: dict[str, int] = {}
    skip_stats: dict[str, int] = defaultdict(int)

    with _strict_no_post2024_evo2_disk_guard():
        for tf in ALL_SCAN_TFS:
            segs = load_pre2025_main_contract_segments(
                code, tf, start_date=start_date, end_date=end_date,
                archive_root=archive_root, cost_specs=specs, warmup_target_bars=360,
                load_subbar=True, index_cache=index_cache,
            )
            seg_counts_by_tf[tf] = len(segs)
            if not segs:
                continue

            # Keep per-segment prepared structures briefly in memory for Pass B (quantile-matched random)
            seg_ctx_list: list[dict[str, Any]] = []
            emp_ratios_by_core_split: dict[tuple[str, str], list[float]] = defaultdict(list)

            for seg in segs:
                if seg.series.n < 140:
                    continue
                atr14_arr = compute_shadow_atr14(seg.series.high, seg.series.low, seg.series.close)
                ma20_arr = compute_causal_sma(seg.series.close, 20)
                ma35_arr = compute_causal_sma(seg.series.close, 35)
                sc = _series_to_feature_cache(seg.series)
                ma120_arr = sc.get_sma(120)
                ma168_arr = sc.get_sma(168)
                ma300_arr = sc.get_sma(300)
                ch_river = {
                    "ma": {20: ma20_arr, 35: ma35_arr, 120: ma120_arr, 168: ma168_arr, 300: ma300_arr},
                    "atr_eff": atr14_arr,
                }

                # Helper to build full Step-1 + Step-2 candidate record
                def _eval_candidate(
                    core_name: str,
                    bar_idx: int,
                    side: int,
                    sl_price: float,
                    atr_sig: float,
                    extra_f3: tuple[float, float, float],
                    use_half_atr_floor: bool,
                ) -> dict[str, Any] | None:
                    # Enforce hard <= 2024-12-31 & Warmup Lock
                    o_ts_i = int(seg.series.open_ts[bar_idx])
                    c_ts_i = int(seg.series.close_ts[bar_idx])
                    if o_ts_i < seg.active_segment_start_ts or o_ts_i >= seg.active_segment_end_excl:
                        return None
                    if c_ts_i >= TS_2025_START:
                        raise LeakageGuardError(f"Post-2024 signal blocked: {code} {tf} {c_ts_i}")

                    atr_e = float(atr14_arr[bar_idx]) if (bar_idx < len(atr14_arr) and math.isfinite(float(atr14_arr[bar_idx])) and float(atr14_arr[bar_idx]) > 0.0) else float(atr_sig)
                    exc = compute_fixed_window_excursions(seg.series, bar_idx, side, atr_e, horizons=H_WINDOWS)
                    if not exc.get("executed"):
                        skip_stats[str(exc.get("skip_reason", "exc_skip"))] += 1
                        return None

                    b2 = simulate_fixed_barrier_first_touch(
                        seg.series, bar_idx, side,
                        explicit_sl_price=sl_price, tp_r_mult=2.0, max_bars=H_MAX_BARRIER,
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        atr_eff_at_signal=atr_sig, use_risk_floor_half_atr=use_half_atr_floor,
                    )
                    if not b2.get("executed"):
                        skip_stats[str(b2.get("skip_reason", "b2_skip"))] += 1
                        return None
                    b3 = simulate_fixed_barrier_first_touch(
                        seg.series, bar_idx, side,
                        explicit_sl_price=sl_price, tp_r_mult=3.0, max_bars=H_MAX_BARRIER,
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        atr_eff_at_signal=atr_sig, use_risk_floor_half_atr=use_half_atr_floor,
                    )

                    # Pre-simulate Step 2 4 zero-fit exit arms while segment & 5m sub-bars are hot in RAM
                    e0 = simulate_step_be_ch3_tradable(
                        seg.series, bar_idx, side,
                        explicit_sl_price=sl_price, atr14_arr=atr14_arr, atr_eff_at_signal=atr_sig,
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        config=CFG_E0_STEPBE, use_risk_floor_half_atr=use_half_atr_floor,
                    )
                    if not e0.get("executed"):
                        skip_stats[str(e0.get("skip_reason", "e0_skip"))] += 1
                        return None
                    e1 = simulate_step_be_ch3_tradable(
                        seg.series, bar_idx, side,
                        explicit_sl_price=sl_price, atr14_arr=atr14_arr, atr_eff_at_signal=atr_sig,
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        config=CFG_E1_PURE_XCH3, use_risk_floor_half_atr=use_half_atr_floor,
                    )
                    e2 = simulate_step_be_ch3_tradable(
                        seg.series, bar_idx, side,
                        explicit_sl_price=sl_price, atr14_arr=atr14_arr, atr_eff_at_signal=atr_sig,
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        config=CFG_E2_DELAYED_BE25, use_risk_floor_half_atr=use_half_atr_floor,
                    )
                    e3 = simulate_ma20x35_after_1r_tradable(
                        seg.series, bar_idx, side,
                        explicit_sl_price=sl_price, ma20_arr=ma20_arr, ma35_arr=ma35_arr,
                        arm_mfe_r=1.0, sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        atr_eff_at_signal=atr_sig, use_risk_floor_half_atr=use_half_atr_floor,
                    )

                    f18 = compute_wide_context_18d(sc, bar_idx, side, fms=(10, 20, 35))
                    f21 = np.concatenate([
                        np.asarray(f18, dtype=np.float64),
                        np.asarray(extra_f3, dtype=np.float64),
                    ])
                    f21 = np.where(np.isfinite(f21), f21, 0.0)

                    split_tag = "dev_2023_2024" if c_ts_i >= TS_2023_START else "oof_2016_2022"
                    stop_atr = float(e0["risk"]) / max(atr_e, 1e-12)
                    cid = f"{core_name}|{seg.contract_id}|{tf}|{o_ts_i}|{side}"
                    return {
                        "candidate_id": cid,
                        "core": core_name,
                        "symbol": code,
                        "underlying": code,
                        "contract_id": seg.contract_id,
                        "timeframe": tf,
                        "side": int(side),
                        "entry_idx": int(bar_idx),
                        "open_ts": o_ts_i,
                        "entry_close_ts": c_ts_i,
                        "split": split_tag,
                        "stop_atr_ratio": float(stop_atr),
                        "stop_pct": float(e0["stop_pct"]),
                        "h_core": float(exc["h_core"]),
                        "excursions": exc["by_h"],
                        "b2_outcome": str(b2["outcome"]),
                        "b2_net_1t_r": float(b2["net_1t_r"]),
                        "b2_net_2t_r": float(b2["net_2t_r"]),
                        "b3_outcome": str(b3["outcome"]),
                        "b3_net_1t_r": float(b3["net_1t_r"]),
                        "b3_net_2t_r": float(b3["net_2t_r"]),
                        "features_21": f21.tolist(),
                        "exit_e0": e0,
                        "exit_e1": e1,
                        "exit_e2": e2,
                        "exit_e3": e3,
                    }

                seg_total_counts: dict[tuple[str, str], int] = defaultdict(int)

                # --- Core 1: SB1_NoW25 (RiverContext ON, W25 OFF) ---
                sb1_sigs = scan_sb1_raw_candidates(
                    seg.bars_dicts, tf, tick,
                    symbol=code, contract_id=seg.contract_id, name=code, sector=sec,
                    active_segment_start_ts=seg.active_segment_start_ts,
                    active_segment_end_excl=seg.active_segment_end_excl,
                    config=cfg_sb1, include_filtered=False,
                )
                assert_no_warmup_signals(
                    sb1_sigs,
                    active_segment_start_ts=seg.active_segment_start_ts,
                    active_segment_end_excl=seg.active_segment_end_excl,
                    context=f"wo02b_sb1:{seg.contract_id}:{tf}",
                )
                sb1_seg_exec: list[dict[str, Any]] = []
                for s in sb1_sigs:
                    rec = _eval_candidate(
                        "SB1_NoW25",
                        int(s["entry_idx"]),
                        int(s["side"]),
                        float(s["sl_p"]),
                        float(s["atr_eff"]),
                        (
                            float(s["stop_atr_ratio"]) if math.isfinite(float(s["stop_atr_ratio"])) else 5.0,
                            float(s["tier"]),
                            1.0 if bool(s["m6_good_k"]) else 0.0,
                        ),
                        True,
                    )
                    if rec is not None:
                        sb1_seg_exec.append(rec)
                raw_exec_by_ct[("SB1_NoW25", tf)].extend(sb1_seg_exec)
                sb1_seg_indep = apply_causal_cooldown(sb1_seg_exec, cooldown_bars=COOLDOWN_BARS)
                indep_by_ct[("SB1_NoW25", tf)].extend(sb1_seg_indep)
                for r in sb1_seg_indep:
                    seg_total_counts[("SB1_NoW25", str(r["split"]))] += 1
                    emp_ratios_by_core_split[("SB1_NoW25", str(r["split"]))].append(float(r["stop_atr_ratio"]))

                # --- Cores 2..4: Evo2 v2 sub-cores (15m..240m) ---
                evo2_parent_contexts: list[dict[str, Any]] = []
                evo2_child_times_open: np.ndarray | None = None
                evo2_child_times_c: np.ndarray | None = None
                if tf in EVO2_TFS:
                    # Reuse strictly pre-2025 higher-TF index bars directly so `_PARENT_TB2_CACHE`
                    # hits 100% across segments; `_is_gold_vetoed_by_v1` aligns causally via
                    # `searchsorted(times_c_mono_p, child_close_ts, side='right') - 1`.
                    tf_rank_cur = int(evo2_v2.TF_RANK.get(tf, -1))
                    local_bars_by_tf: dict[str, list[dict[str, Any]]] = {tf: seg.bars_dicts}
                    for p_tf, p_list in idx_htf_bars.items():
                        if p_tf == tf or not p_list:
                            continue
                        if int(evo2_v2.TF_RANK.get(p_tf, -1)) > tf_rank_cur:
                            local_bars_by_tf[p_tf] = p_list
                    r_ctx = evo2_v2.REGIME_FN(code, tf, seg.bars_dicts, local_bars_by_tf)
                    raw_evo = evo2_v2.ENTRY_FN(code, tf, seg.bars_dicts, local_bars_by_tf) or []
                    gated_evo = [s for s in raw_evo if evo2_v2.REGIME_GATE_FN(s, r_ctx)]

                    # Cache parent TB2 contexts once for random-mask matching on Tier_A / Tier_C_IT
                    if r_ctx.get("ready"):
                        evo2_child_times_open = np.array([int(b["time"]) for b in seg.bars_dicts], dtype=np.int64)
                        evo2_child_times_c = r_ctx["times_c"]
                        max_c_ts = int(evo2_child_times_c[-1]) if len(evo2_child_times_c) > 0 else 0
                        p_map = evo2_v2._resolve_parent_bars_by_tf(code, tf, max_c_ts, local_bars_by_tf)
                        for tf_p, p_bars in p_map.items():
                            pctx = evo2_v2._get_parent_tb2_context(code, tf_p, p_bars)
                            if pctx is not None:
                                evo2_parent_contexts.append(pctx)

                    tier_to_core = {
                        int(evo2_v2.evo2.EVO_TIER_A_V2_ALIGNED): "Evo2_Tier_A",
                        int(evo2_v2.evo2.EVO_TIER_C_IT_REFINED): "Evo2_Tier_C_IT",
                        int(evo2_v2.evo2.EVO_TIER_B_V2_EARLY_REV): "Evo2_Tier_B",
                    }
                    evo_seg_exec_by_core: dict[str, list[dict[str, Any]]] = defaultdict(list)
                    for s in gated_evo:
                        cname = tier_to_core.get(int(s.get("evo_tier", 0)))
                        if cname is None:
                            continue
                        j_idx = int(s["sig_idx"])
                        side_i = int(s["side"])
                        sl_p = float(s["sl_price"])
                        atr_s = float(atr14_arr[j_idx]) if (j_idx < len(atr14_arr) and math.isfinite(float(atr14_arr[j_idx])) and float(atr14_arr[j_idx]) > 0.0) else float(s.get("risk", tick))
                        rec = _eval_candidate(
                            cname,
                            j_idx,
                            side_i,
                            sl_p,
                            atr_s,
                            (
                                float(s.get("risk", tick)) / max(atr_s, 1e-12),
                                float(s.get("evo_tier", 0)),
                                0.0,
                            ),
                            False,
                        )
                        if rec is not None:
                            evo_seg_exec_by_core[cname].append(rec)

                    for cname in ("Evo2_Tier_A", "Evo2_Tier_C_IT", "Evo2_Tier_B"):
                        c_exec = evo_seg_exec_by_core.get(cname, [])
                        if not c_exec:
                            continue
                        raw_exec_by_ct[(cname, tf)].extend(c_exec)
                        c_indep = apply_causal_cooldown(c_exec, cooldown_bars=COOLDOWN_BARS)
                        indep_by_ct[(cname, tf)].extend(c_indep)
                        for r in c_indep:
                            seg_total_counts[(cname, str(r["split"]))] += 1
                            emp_ratios_by_core_split[(cname, str(r["split"]))].append(float(r["stop_atr_ratio"]))

                if seg_total_counts:
                    seg_ctx_list.append({
                        "seg": seg,
                        "atr14_arr": atr14_arr,
                        "ch_river": ch_river,
                        "seg_total_counts": seg_total_counts,
                        "evo2_parent_contexts": evo2_parent_contexts,
                        "evo2_child_times_open": evo2_child_times_open,
                        "evo2_child_times_c": evo2_child_times_c,
                    })

            # Pass B: Sample 5-seed CAUSAL quantile-matched random baselines per (core, seg, split).
            # CRITICAL ANTI-LOOKAHEAD RULE: NEVER condition random direction on the candidate's
            # ex-post per-segment `(seg, side)` count (which leaks whether the 1~3 month contract
            # segment turned out to be a bull or bear trend!). Instead, match ONLY the undirected
            # segment frequency `k_tot = n_long + n_short` and draw uniformly over ALL causally
            # allowed `(bar_idx, side)` pairs permitted by the core's own causal regime mask.
            for sctx in seg_ctx_list:
                seg = sctx["seg"]
                atr14_arr = sctx["atr14_arr"]
                ch_river = sctx["ch_river"]
                seg_total_counts = sctx["seg_total_counts"]
                evo_pctx = sctx["evo2_parent_contexts"]
                evo_to = sctx["evo2_child_times_open"]
                evo_tc = sctx["evo2_child_times_c"]

                o_ts_arr = seg.series.open_ts
                c_ts_arr = seg.series.close_ts
                active_mask = (
                    (o_ts_arr >= seg.active_segment_start_ts)
                    & (o_ts_arr < seg.active_segment_end_excl)
                    & (c_ts_arr < TS_2025_START)
                )
                split_masks = {
                    "dev_2023_2024": active_mask & (c_ts_arr >= TS_2023_START),
                    "oof_2016_2022": active_mask & (c_ts_arr < TS_2023_START),
                }

                for (cname, sp_tag), k_tot in seg_total_counts.items():
                    if k_tot <= 0:
                        continue
                    sp_mask = split_masks[sp_tag]
                    lo_idx = max(125 if cname == "SB1_NoW25" else 60, seg.n_warmup_bars)
                    cand_bars = [
                        j for j in np.where(sp_mask)[0].tolist()
                        if lo_idx <= j < seg.series.n - 2
                        and math.isfinite(float(atr14_arr[j]))
                        and float(atr14_arr[j]) > 0.0
                    ]
                    if not cand_bars:
                        continue
                    pair_pool = [(j, sd) for j in cand_bars for sd in (1, -1)]
                    emp_r = emp_ratios_by_core_split.get((cname, sp_tag)) or [1.5]
                    use_half_floor = (cname == "SB1_NoW25")

                    for seed_i in range(int(n_random_seeds)):
                        det_seed = zlib.crc32(
                            f"WO02B_CAUSAL|{cname}|{seg.contract_id}|{tf}|{sp_tag}|{seed_i}".encode("utf-8")
                        ) & 0xFFFFFFFF
                        rng = np.random.default_rng(det_seed)
                        order = rng.permutation(len(pair_pool))
                        ratios = sample_quantile_matched_ratios(emp_r, k_tot, rng)

                        chosen_by_side: dict[int, list[int]] = {1: [], -1: []}
                        n_drawn = 0
                        for pos_idx in order.tolist():
                            if n_drawn >= k_tot:
                                break
                            j_r, side_i = pair_pool[pos_idx]
                            if any(abs(j_r - prev_j) < COOLDOWN_BARS for prev_j in chosen_by_side[side_i]):
                                continue
                            if is_next_open_blocked_by_limit_lock(seg.series, j_r, side_i):
                                continue
                            # Strictly causal regime-direction mask matching (zero ex-post seg-side peeking)
                            if cname == "SB1_NoW25":
                                if not is_river_allowed(compute_river_state_from_ch(ch_river, j_r, side_i)):
                                    continue
                            elif cname in ("Evo2_Tier_A", "Evo2_Tier_C_IT"):
                                if evo_pctx and evo_to is not None and evo_tc is not None:
                                    if evo2_v2._is_gold_vetoed_by_v1(j_r, side_i, evo_to, evo_tc, evo_pctx):
                                        continue
                            # Evaluate geometry + barrier with quantile-matched stop width
                            atr_r = float(atr14_arr[j_r])
                            exc_r = compute_fixed_window_excursions(seg.series, j_r, side_i, atr_r, horizons=H_WINDOWS)
                            if not exc_r.get("executed"):
                                continue
                            ratio_k = float(ratios[n_drawn])
                            stop_dist_r = max(ratio_k * atr_r, tick)
                            entry_px_r = float(exc_r["entry_px"])
                            sl_px_r = entry_px_r - float(side_i) * stop_dist_r

                            b2_r = simulate_fixed_barrier_first_touch(
                                seg.series, j_r, side_i,
                                explicit_sl_price=sl_px_r, tp_r_mult=2.0, max_bars=H_MAX_BARRIER,
                                sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                                atr_eff_at_signal=atr_r, use_risk_floor_half_atr=use_half_floor,
                            )
                            if not b2_r.get("executed"):
                                continue
                            b3_r = simulate_fixed_barrier_first_touch(
                                seg.series, j_r, side_i,
                                explicit_sl_price=sl_px_r, tp_r_mult=3.0, max_bars=H_MAX_BARRIER,
                                sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                                atr_eff_at_signal=atr_r, use_risk_floor_half_atr=use_half_floor,
                            )
                            chosen_by_side[side_i].append(j_r)
                            n_drawn += 1
                            rand_by_ct_seed[(cname, tf)][seed_i].append({
                                "symbol": code,
                                "contract_id": seg.contract_id,
                                "timeframe": tf,
                                "side": int(side_i),
                                "split": sp_tag,
                                "entry_close_ts": int(seg.series.close_ts[j_r]),
                                "stop_atr_ratio": float(stop_dist_r / max(atr_r, 1e-12)),
                                "h_core": float(exc_r["h_core"]),
                                "excursions": exc_r["by_h"],
                                "b2_outcome": str(b2_r["outcome"]),
                                "b2_net_1t_r": float(b2_r["net_1t_r"]),
                                "b3_outcome": str(b3_r["outcome"]),
                                "b3_net_1t_r": float(b3_r["net_1t_r"]),
                            })

    print(
        f"[WO-02B] {code} done: segs={dict(seg_counts_by_tf)}, "
        f"indep_total={sum(len(v) for v in indep_by_ct.values())}",
        flush=True,
    )
    return {
        "symbol": code,
        "seg_counts_by_tf": seg_counts_by_tf,
        "skip_stats": dict(skip_stats),
        "raw_exec_by_ct": dict(raw_exec_by_ct),
        "indep_by_ct": dict(indep_by_ct),
        "rand_by_ct_seed": rand_by_ct_seed,
    }


def _summarize_step1_cell(
    cand_rows: Sequence[Mapping[str, Any]],
    rand_streams: Sequence[Sequence[Mapping[str, Any]]],
    *,
    all_symbols: Sequence[str],
    compute_boot: bool = True,
    n_boot: int = 2000,
    seed: int = 20261213,
) -> dict[str, Any]:
    """Summarize Step-1 geometry & first-touch barrier metrics + matched random delta for one split."""
    n_c = len(cand_rows)
    if n_c == 0:
        return {
            "n_indep": 0,
            "mean_stop_atr": 0.0,
            "rand_mean_stop_atr": 0.0,
            "by_horizon": {},
            "h_core": 0.0,
            "rand_h_core": 0.0,
            "delta_h_core_vs_rand": 0.0,
            "h_core_boot_p_value": 1.0,
            "h_core_boot_t": 0.0,
            "p_tp_barrier2": 0.0,
            "e_r_barrier2_1t": 0.0,
            "rand_e_r_barrier2_1t": 0.0,
            "delta_e_r_barrier2_vs_rand": 0.0,
            "p_tp_barrier3": 0.0,
            "e_r_barrier3_1t": 0.0,
            "rand_e_r_barrier3_1t": 0.0,
            "delta_e_r_barrier3_vs_rand": 0.0,
            "median_15sym_delta_h_core": 0.0,
            "positive_symbols_delta_h_core": 0,
        }

    valid_rands = [rs for rs in rand_streams if rs]
    by_h: dict[str, dict[str, float]] = {}
    for h in H_WINDOWS:
        c_mfe = float(np.mean([float(r["excursions"][h]["mfe_atr"]) for r in cand_rows]))
        c_mae = float(np.mean([float(r["excursions"][h]["mae_atr"]) for r in cand_rows]))
        c_net = float(np.mean([float(r["excursions"][h]["net_excursion_atr"]) for r in cand_rows]))
        r_net = (
            float(np.mean([
                float(np.mean([float(x["excursions"][h]["net_excursion_atr"]) for x in rs]))
                for rs in valid_rands
            ]))
            if valid_rands
            else 0.0
        )
        by_h[str(h)] = {
            "mfe_atr": round(c_mfe, 5),
            "mae_atr": round(c_mae, 5),
            "net_excursion_atr": round(c_net, 5),
            "rand_net_excursion_atr": round(r_net, 5),
            "delta_net_excursion_atr": round(c_net - r_net, 5),
        }

    h_core_c = float(np.mean([float(r["h_core"]) for r in cand_rows]))
    h_core_r = (
        float(np.mean([float(np.mean([float(x["h_core"]) for x in rs])) for rs in valid_rands]))
        if valid_rands
        else 0.0
    )
    mean_sa_c = float(np.mean([float(r["stop_atr_ratio"]) for r in cand_rows]))
    mean_sa_r = (
        float(np.mean([float(np.mean([float(x["stop_atr_ratio"]) for x in rs])) for rs in valid_rands]))
        if valid_rands
        else 0.0
    )

    p_b2 = float(np.mean([1.0 if r["b2_outcome"] == "tp" else 0.0 for r in cand_rows]))
    e_b2_c = float(np.mean([float(r["b2_net_1t_r"]) for r in cand_rows]))
    e_b2_r = (
        float(np.mean([float(np.mean([float(x["b2_net_1t_r"]) for x in rs])) for rs in valid_rands]))
        if valid_rands
        else 0.0
    )

    p_b3 = float(np.mean([1.0 if r["b3_outcome"] == "tp" else 0.0 for r in cand_rows]))
    e_b3_c = float(np.mean([float(r["b3_net_1t_r"]) for r in cand_rows]))
    e_b3_r = (
        float(np.mean([float(np.mean([float(x["b3_net_1t_r"]) for x in rs])) for rs in valid_rands]))
        if valid_rands
        else 0.0
    )

    # 15-symbol median delta H_core
    sym_deltas: list[float] = []
    for sym in all_symbols:
        c_s = [float(r["h_core"]) for r in cand_rows if str(r["symbol"]) == sym]
        if not c_s:
            sym_deltas.append(0.0)
            continue
        r_s_means = []
        for rs in valid_rands:
            vals = [float(x["h_core"]) for x in rs if str(x["symbol"]) == sym]
            if vals:
                r_s_means.append(float(np.mean(vals)))
        r_s = float(np.mean(r_s_means)) if r_s_means else 0.0
        sym_deltas.append(float(np.mean(c_s)) - r_s)

    boot = (
        compute_step1_block_bootstrap_p(cand_rows, valid_rands, metric_key="h_core", n_boot=n_boot, seed=seed)
        if compute_boot
        else {"p_value": 1.0, "studentized_t": 0.0, "n_days": 0}
    )

    return {
        "n_indep": int(n_c),
        "rand_n_indep_mean": round(float(np.mean([len(rs) for rs in valid_rands])) if valid_rands else 0.0, 1),
        "mean_stop_atr": round(mean_sa_c, 4),
        "rand_mean_stop_atr": round(mean_sa_r, 4),
        "by_horizon": by_h,
        "h_core": round(h_core_c, 5),
        "rand_h_core": round(h_core_r, 5),
        "delta_h_core_vs_rand": round(h_core_c - h_core_r, 5),
        "h_core_boot_p_value": float(boot["p_value"]),
        "h_core_boot_t": float(boot.get("studentized_t", 0.0)),
        "h_core_boot_days": int(boot.get("n_days", 0)),
        "p_tp_barrier2": round(p_b2, 4),
        "e_r_barrier2_1t": round(e_b2_c, 5),
        "rand_e_r_barrier2_1t": round(e_b2_r, 5),
        "delta_e_r_barrier2_vs_rand": round(e_b2_c - e_b2_r, 5),
        "p_tp_barrier3": round(p_b3, 4),
        "e_r_barrier3_1t": round(e_b3_c, 5),
        "rand_e_r_barrier3_1t": round(e_b3_r, 5),
        "delta_e_r_barrier3_vs_rand": round(e_b3_c - e_b3_r, 5),
        "median_15sym_delta_h_core": round(float(np.median(sym_deltas)) if sym_deltas else 0.0, 5),
        "positive_symbols_delta_h_core": int(sum(1 for d_v in sym_deltas if d_v > 0.0)),
    }


def run_step1_and_step2_audit(
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    start_date: str = "2016-01-01",
    end_date: str = "2024-12-31",
    policy: PortfolioPolicyConfig | None = None,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    record_to_ledger: bool = True,
    n_random_seeds: int = N_RANDOM_SEEDS_DEFAULT,
    n_boot_step1: int = 2000,
    n_boot_wrc: int = 2000,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Execute full WO-02B 2-step decoupled audit strictly on `<= 2024-12-31` real main contracts."""
    if str(end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"WO-02B end_date={end_date} violates <= 2024-12-31 hard lock!")
    for sym in symbols:
        if normalize_code(sym) in ("SHFE.au", "SHFE.ag"):
            raise ValueError(f"Constitutional All_15 forbids {sym}")

    pol_cfg = policy or PortfolioPolicyConfig()
    tasks = [
        (sym, str(archive_root), start_date, end_date, int(n_random_seeds))
        for sym in symbols
    ]
    if max_workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=int(max_workers)) as pool:
            parts = list(pool.map(_extract_symbol_wo02b_worker, tasks))
    else:
        parts = [_extract_symbol_wo02b_worker(t) for t in tasks]

    raw_exec_by_ct: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    indep_by_ct: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    rand_by_ct_seed: dict[tuple[str, str], list[list[dict[str, Any]]]] = {
        (c_k, tf_k): [[] for _ in range(int(n_random_seeds))]
        for c_k in ENTRY_CORES_ALL
        for tf_k in CORE_TIMEFRAMES[c_k]
    }
    seg_totals_by_tf: dict[str, int] = defaultdict(int)
    skip_totals: dict[str, int] = defaultdict(int)

    for p in parts:
        for tf_k, cnt in p["seg_counts_by_tf"].items():
            seg_totals_by_tf[tf_k] += int(cnt)
        for sk, cnt in p["skip_stats"].items():
            skip_totals[sk] += int(cnt)
        for ct, rows in p["raw_exec_by_ct"].items():
            raw_exec_by_ct[ct].extend(rows)
        for ct, rows in p["indep_by_ct"].items():
            indep_by_ct[ct].extend(rows)
        for ct, s_lists in p["rand_by_ct_seed"].items():
            for si in range(int(n_random_seeds)):
                rand_by_ct_seed[ct][si].extend(s_lists[si])

    # =====================================================================
    # STEP 1: Pure Entry Geometry Audit + Anti-Pollution Dev-Only Promotion
    # =====================================================================
    step1_cells: list[dict[str, Any]] = []
    promoted_pairs: list[tuple[str, str, bool]] = []  # (core, tf, low_n_240m)

    for core_name in ENTRY_CORES_ALL:
        for tf in CORE_TIMEFRAMES[core_name]:
            ct = (core_name, tf)
            all_indep = indep_by_ct.get(ct, [])
            dev_indep = [r for r in all_indep if r["split"] == "dev_2023_2024"]
            oof_indep = [r for r in all_indep if r["split"] == "oof_2016_2022"]

            r_all = rand_by_ct_seed[ct]
            r_dev = [[x for x in rs if x["split"] == "dev_2023_2024"] for rs in r_all]
            r_oof = [[x for x in rs if x["split"] == "oof_2016_2022"] for rs in r_all]

            seed_cell = zlib.crc32(f"WO02B_BOOT|{core_name}|{tf}".encode("utf-8")) & 0xFFFFFFFF
            dev_sum = _summarize_step1_cell(
                dev_indep, r_dev, all_symbols=symbols, compute_boot=True, n_boot=n_boot_step1, seed=seed_cell
            )
            oof_sum = _summarize_step1_cell(
                oof_indep, r_oof, all_symbols=symbols, compute_boot=True, n_boot=n_boot_step1, seed=seed_cell + 1
            )
            full_sum = _summarize_step1_cell(
                all_indep, r_all, all_symbols=symbols, compute_boot=True, n_boot=n_boot_step1, seed=seed_cell + 2
            )

            # STRICT ANTI-POLLUTION LOCK: ONLY `dev_sum` + `len(all_indep)` passed to promotion gate!
            verdict = evaluate_step1_promotion_gate(
                core_name=core_name,
                timeframe=tf,
                dev_summary=dev_sum,
                n_indep_9y=len(all_indep),
            )
            if verdict.promoted_to_step2:
                promoted_pairs.append((core_name, tf, verdict.low_n_240m_tag))

            step1_cells.append({
                "core": core_name,
                "core_cn": CORE_CN_NAMES[core_name],
                "timeframe": tf,
                "n_raw_exec_9y": len(raw_exec_by_ct.get(ct, [])),
                "promotion": verdict.to_dict(),
                "dev_2023_2024": dev_sum,
                "oof_2016_2022": oof_sum,
                "full_2016_2024": full_sum,
            })

    # =====================================================================
    # STEP 2: 4-Arm Zero-Fit L3 Exit Decomposition (ONLY on Promoted Pairs!)
    # =====================================================================
    splits = ("dev_2023_2024", "oof_2016_2022", "full_2016_2024")
    promoted_by_core: dict[str, list[str]] = defaultdict(list)
    for c_name, tf_name, _low_tag in promoted_pairs:
        promoted_by_core[c_name].append(tf_name)

    step2_families: dict[str, Any] = {}
    global_excess_pairs: dict[str, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}
    wrc_global_dev_batch: dict[str, Any] | None = None

    if promoted_by_core:
        # Build per-surviving-family 4-arm portfolio replays + L1~L4 migration + joint batch WRC
        for core_name in ENTRY_CORES_ALL:
            surv_tfs = promoted_by_core.get(core_name)
            if not surv_tfs:
                continue
            fam_raw: list[dict[str, Any]] = []
            for tf_name in surv_tfs:
                fam_raw.extend(raw_exec_by_ct.get((core_name, tf_name), []))

            def _split_rows(rows: Sequence[Mapping[str, Any]], sp: str) -> list[dict[str, Any]]:
                if sp == "full_2016_2024":
                    return [dict(x) for x in rows]
                return [dict(x) for x in rows if str(x["split"]) == sp]

            fam_ports: dict[str, dict[str, dict[str, Any]]] = {}
            fam_metrics: dict[str, dict[str, dict[str, Any]]] = {}
            fam_l14: dict[str, dict[str, dict[str, Any]]] = {}

            # First run E0 baseline so control metrics & E0 Dev kNN reference exist for all 4 arms
            e0_arm_key = STEP2_EXIT_ARMS[0][0]
            e0_exit_field = STEP2_EXIT_ARMS[0][2]
            fam_ports[e0_arm_key] = {}
            fam_metrics[e0_arm_key] = {}
            fam_l14[e0_arm_key] = {}
            for sp in splits:
                p_sp = replay_portfolio_from_raw_candidates(
                    _split_rows(fam_raw, sp), policy=pol_cfg, exit_field=e0_exit_field
                )
                fam_ports[e0_arm_key][sp] = p_sp
                fam_metrics[e0_arm_key][sp] = compute_constitutional_7_metrics(
                    p_sp["accepted_trades"],
                    all_symbols=symbols,
                    peak_margin_pct=p_sp["peak_margin_pct"],
                )
            e0_dev_ref = fam_ports[e0_arm_key]["dev_2023_2024"]["accepted_trades"]
            for sp in splits:
                l14_sp = classify_losses_l1_l4(
                    fam_ports[e0_arm_key][sp]["accepted_trades"],
                    reference_trades=e0_dev_ref if sp != "dev_2023_2024" else None,
                )
                fam_l14[e0_arm_key][sp] = {
                    k: v for k, v in l14_sp.items() if k not in ("labels_by_id", "allowed_entry_neg_ids")
                }

            # Now run E1, E2, E3 from the EXACT SAME `fam_raw` stream
            cand_dev_trades_map: dict[str, list[dict[str, Any]]] = {}
            cand_oof_trades_map: dict[str, list[dict[str, Any]]] = {}
            cand_full_trades_map: dict[str, list[dict[str, Any]]] = {}
            for arm_key, _arm_cn, exit_field in STEP2_EXIT_ARMS[1:]:
                fam_ports[arm_key] = {}
                fam_metrics[arm_key] = {}
                fam_l14[arm_key] = {}
                for sp in splits:
                    p_sp = replay_portfolio_from_raw_candidates(
                        _split_rows(fam_raw, sp), policy=pol_cfg, exit_field=exit_field
                    )
                    fam_ports[arm_key][sp] = p_sp
                    fam_metrics[arm_key][sp] = compute_constitutional_7_metrics(
                        p_sp["accepted_trades"],
                        all_symbols=symbols,
                        control_metrics=fam_metrics[e0_arm_key][sp],
                        peak_margin_pct=p_sp["peak_margin_pct"],
                    )
                    # Measure L1~L4 on the EXACT SAME E0 Dev feature reference geometry
                    l14_sp = classify_losses_l1_l4(
                        p_sp["accepted_trades"],
                        reference_trades=e0_dev_ref,
                    )
                    fam_l14[arm_key][sp] = {
                        k: v for k, v in l14_sp.items() if k not in ("labels_by_id", "allowed_entry_neg_ids")
                    }
                trial_nm = f"WO02B_{core_name}_{arm_key}"
                cand_dev_trades_map[trial_nm] = fam_ports[arm_key]["dev_2023_2024"]["accepted_trades"]
                cand_oof_trades_map[trial_nm] = fam_ports[arm_key]["oof_2016_2022"]["accepted_trades"]
                cand_full_trades_map[trial_nm] = fam_ports[arm_key]["full_2016_2024"]["accepted_trades"]

            # Joint batch WRC/SPA across all 3 non-baseline arms {E1, E2, E3} vs E0 (NO n=1 splitting!)
            wrc_dev_batch = _evaluate_batch_wrc_vs_c0(
                cand_dev_trades_map, e0_dev_ref, ledger_path=ledger_path, n_boot=n_boot_wrc
            )
            wrc_oof_batch = _evaluate_batch_wrc_vs_c0(
                cand_oof_trades_map,
                fam_ports[e0_arm_key]["oof_2016_2022"]["accepted_trades"],
                ledger_path=ledger_path,
                n_boot=n_boot_wrc,
            )
            wrc_full_batch = _evaluate_batch_wrc_vs_c0(
                cand_full_trades_map,
                fam_ports[e0_arm_key]["full_2016_2024"]["accepted_trades"],
                ledger_path=ledger_path,
                n_boot=n_boot_wrc,
            )

            # Determine per-arm final promotion verdicts
            arm_verdicts: dict[str, dict[str, Any]] = {}
            arms_summary: dict[str, dict[str, Any]] = {}
            for arm_key, arm_cn, _ef in STEP2_EXIT_ARMS:
                arms_summary[arm_key] = {
                    "cn_name": arm_cn,
                    "dev_2023_2024": {
                        **fam_metrics[arm_key]["dev_2023_2024"],
                        "n_blocked_by_holding_overlap": fam_ports[arm_key]["dev_2023_2024"]["n_blocked_by_holding_overlap"],
                        "n_blocked_by_margin_cap": fam_ports[arm_key]["dev_2023_2024"]["n_blocked_by_margin_cap"],
                        "l1_l4": fam_l14[arm_key]["dev_2023_2024"],
                    },
                    "oof_2016_2022": {
                        **fam_metrics[arm_key]["oof_2016_2022"],
                        "n_blocked_by_holding_overlap": fam_ports[arm_key]["oof_2016_2022"]["n_blocked_by_holding_overlap"],
                        "n_blocked_by_margin_cap": fam_ports[arm_key]["oof_2016_2022"]["n_blocked_by_margin_cap"],
                        "l1_l4": fam_l14[arm_key]["oof_2016_2022"],
                    },
                    "full_2016_2024": {
                        **fam_metrics[arm_key]["full_2016_2024"],
                        "n_blocked_by_holding_overlap": fam_ports[arm_key]["full_2016_2024"]["n_blocked_by_holding_overlap"],
                        "n_blocked_by_margin_cap": fam_ports[arm_key]["full_2016_2024"]["n_blocked_by_margin_cap"],
                        "l1_l4": fam_l14[arm_key]["full_2016_2024"],
                    },
                }
                if arm_key == e0_arm_key:
                    arm_verdicts[arm_key] = {"verdict": "BASELINE", "reasons": []}
                    continue
                md = fam_metrics[arm_key]["dev_2023_2024"]
                mo = fam_metrics[arm_key]["oof_2016_2022"]
                mf = fam_metrics[arm_key]["full_2016_2024"]
                d_dev = float((md.get("delta_vs_control") or {}).get("delta_net_1t_r", 0.0))
                d_oof = float((mo.get("delta_vs_control") or {}).get("delta_net_1t_r", 0.0))
                pos_both_splits = bool(d_dev > 0.0 and d_oof > 0.0)
                pos_dual_cost = bool(
                    float(md["net_1t_r"]) > 0.0
                    and float(md["net_2t_r"]) > 0.0
                    and float(mo["net_1t_r"]) > 0.0
                    and float(mo["net_2t_r"]) > 0.0
                )
                med15_ok = bool(
                    float(mf["median_15sym_net_1t_r"]) >= 0.0
                    and float(mo["median_15sym_net_1t_r"]) >= 0.0
                )
                # Batch WRC gate: joint family batch must pass AND this arm must have positive excess
                wrc_ok = bool(wrc_dev_batch.get("gate_passed", False) and d_dev > 0.0)
                reasons_v: list[str] = []
                if not pos_both_splits:
                    reasons_v.append(f"delta_not_both_pos(Dev={d_dev:+.2f},OOF={d_oof:+.2f})")
                if not pos_dual_cost:
                    reasons_v.append(
                        f"dual_cost_neg(Dev={md['net_1t_r']:+.1f}/{md['net_2t_r']:+.1f},"
                        f"OOF={mo['net_1t_r']:+.1f}/{mo['net_2t_r']:+.1f})"
                    )
                if not med15_ok:
                    reasons_v.append(f"median15_neg(Full={mf['median_15sym_net_1t_r']:+.2f},OOF={mo['median_15sym_net_1t_r']:+.2f})")
                if not wrc_ok:
                    reasons_v.append(f"WRC_SPA_FAIL(spa_p={wrc_dev_batch.get('hansen_spa_p', 1.0):.4f})")
                arm_verdicts[arm_key] = {
                    "verdict": "PASS" if (pos_both_splits and pos_dual_cost and med15_ok and wrc_ok) else "REJECT",
                    "delta_dev_1t_r": round(d_dev, 4),
                    "delta_oof_1t_r": round(d_oof, 4),
                    "passes_same_dir_pos": pos_both_splits,
                    "passes_dual_cost_pos": pos_dual_cost,
                    "passes_median_15sym": med15_ok,
                    "passes_batch_wrc_dev": wrc_ok,
                    "reasons": reasons_v,
                }

            step2_families[core_name] = {
                "core": core_name,
                "core_cn": CORE_CN_NAMES[core_name],
                "surviving_timeframes": list(surv_tfs),
                "n_raw_candidates_9y": len(fam_raw),
                "wrc_dev_batch": wrc_dev_batch,
                "wrc_oof_batch": wrc_oof_batch,
                "wrc_full_batch": wrc_full_batch,
                "arms": arms_summary,
                "arm_verdicts": arm_verdicts,
            }

            # Accumulate per-(family, arm) vs family-E0 pairs for cross-family global WRC audit
            for k_tr, trs in cand_dev_trades_map.items():
                global_excess_pairs[k_tr] = (trs, e0_dev_ref)

        # Cross-family global joint WRC across ALL surviving families × {E1, E2, E3} simultaneously
        if global_excess_pairs:
            from quant_lib.self_learner.phase3_relay.wrc_ledger_gate import evaluate_multiple_testing_gate

            g_ts: list[int] = []
            for cand_trs, base_trs in global_excess_pairs.values():
                g_ts.extend(int(t.get("entry_close_ts", 0)) for t in cand_trs)
                g_ts.extend(int(t.get("entry_close_ts", 0)) for t in base_trs)
            if g_ts:
                g_ts_arr = np.asarray(g_ts, dtype=np.int64)
                assert_no_post_2024_timestamps(g_ts_arr, context="wo02b_global_wrc")
                g_days = np.unique((g_ts_arr + 3 * 3600) // 86400)
                g_day_ts = np.minimum(g_days * 86400 - 3 * 3600 + 54000, TS_2025_START - 60)
                g_excess_map = {
                    k_tr: (
                        _build_synchronized_daily_r(cand_trs, g_days, metric_key="net_1t_r")
                        - _build_synchronized_daily_r(base_trs, g_days, metric_key="net_1t_r")
                    )
                    for k_tr, (cand_trs, base_trs) in global_excess_pairs.items()
                }
                g_zero = np.zeros(g_days.size, dtype=np.float64)
                wrc_global_dev_batch = evaluate_multiple_testing_gate(
                    g_excess_map,
                    g_zero,
                    g_day_ts,
                    is_mt4=False,
                    ledger_path=ledger_path,
                    n_boot=int(n_boot_wrc),
                    winsorize_pct=None,
                ).to_dict()
                # Enforce global joint WRC gate onto per-arm verdicts (prevents cross-family splitting!)
                g_pass = bool(wrc_global_dev_batch.get("gate_passed", False))
                for fam in step2_families.values():
                    for ak, v in fam["arm_verdicts"].items():
                        if ak == STEP2_EXIT_ARMS[0][0]:
                            continue
                        v["passes_global_wrc_dev"] = bool(g_pass and float(v["delta_dev_1t_r"]) > 0.0)
                        if not v["passes_global_wrc_dev"] and v["verdict"] == "PASS":
                            v["verdict"] = "REJECT"
                            v["reasons"].append(
                                f"GLOBAL_WRC_FAIL(M={wrc_global_dev_batch.get('n_current_trials')},spa_p={wrc_global_dev_batch.get('hansen_spa_p', 1.0):.4f})"
                            )

    # =====================================================================
    # Honest Append-Only Recording to `runs/evolution_ledger.jsonl`
    # =====================================================================
    ledger_records: list[dict[str, Any]] = []
    if record_to_ledger:
        # 1. Record Step-1 family screening trials (one per core summarizing Dev/OOF survival).
        # Note: Step 1 is a pre-screen (does NOT run Step 2 WRC/SPA and does NOT promote a 19th
        # feature into frozen CORE_18), so `f3_pass=False` preserves `core_feature_dim == 18`.
        for core_name in ENTRY_CORES_ALL:
            c_cells = [c for c in step1_cells if c["core"] == core_name]
            prom_tfs = [c["timeframe"] for c in c_cells if c["promotion"]["promoted_to_step2"]]
            best_dev = max(c_cells, key=lambda c: float(c["dev_2023_2024"]["delta_h_core_vs_rand"]))
            d_dev = float(best_dev["dev_2023_2024"]["delta_h_core_vs_rand"])
            d_oof = float(best_dev["oof_2016_2022"]["delta_h_core_vs_rand"])
            prom_tag = f"晋级{len(prom_tfs)}/{len(c_cells)}:{','.join(prom_tfs)}" if prom_tfs else f"0/{len(c_cells)}晋级"
            entry = record_rule_or_probe_trial_to_ledger(
                formula_name=f"WO02B_Step1_{core_name}",
                cn_name=f"WO-02B Step1纯入场体检({CORE_CN_NAMES[core_name]}·{prom_tag})",
                seed_ids=[f"WO-02B:{core_name}"],
                f1_pass=True,
                f2_pass=True,
                f2_max_rho=None,
                f2_vif=None,
                f3_pass=False,
                f3_dom_contract_delta_auc=round(d_oof, 5),
                f3_dom_effect_dir=round(d_dev, 5),
                f3_mt4_effect_dir=None,
                f3_cross_market_consistent=bool((d_dev > 0.0 and d_oof > 0.0) or (d_dev < 0.0 and d_oof < 0.0)),
                wrc_verdict=None,
                source_run="wo02b_entry_purity_and_exit_4arm",
                ledger_path=ledger_path,
            )
            ledger_records.append(entry)

        # 2. Record ALL Step-2 exit arm comparisons (E1, E2, E3 per surviving core)
        for core_name, fam in step2_families.items():
            for arm_key, arm_cn, _ef in STEP2_EXIT_ARMS[1:]:
                v = fam["arm_verdicts"][arm_key]
                d_dev = float(v["delta_dev_1t_r"])
                d_oof = float(v["delta_oof_1t_r"])
                entry = record_rule_or_probe_trial_to_ledger(
                    formula_name=f"WO02B_Step2_{core_name}_{arm_key}",
                    cn_name=f"WO-02B Step2 {CORE_CN_NAMES[core_name]}×{arm_cn}",
                    seed_ids=[f"WO-02B:{core_name}:" + ",".join(fam["surviving_timeframes"])],
                    f1_pass=True,
                    f2_pass=True,
                    f2_max_rho=None,
                    f2_vif=None,
                    f3_pass=bool(v["verdict"] == "PASS"),
                    f3_dom_contract_delta_auc=round(d_oof, 4),
                    f3_dom_effect_dir=round(d_dev, 4),
                    f3_mt4_effect_dir=None,
                    f3_cross_market_consistent=bool((d_dev > 0.0 and d_oof > 0.0) or (d_dev < 0.0 and d_oof < 0.0)),
                    wrc_verdict=None,
                    source_run="wo02b_entry_purity_and_exit_4arm",
                    ledger_path=ledger_path,
                )
                ledger_records.append(entry)

    return {
        "schema": "wo02b_entry_purity_and_exit_4arm_v1",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "data_cutoff": "2024-12-31",
        "hypothesis": HYPOTHESIS_ONE_SENTENCE,
        "symbols": list(symbols),
        "policy": pol_cfg.to_dict(),
        "step1_config": {
            "sb1_tfs": list(SB1_TFS),
            "evo2_tfs": list(EVO2_TFS),
            "horizons": list(H_WINDOWS),
            "h_core_formula": "0.5 * (Net_Excursion_ATR(16) + Net_Excursion_ATR(32))",
            "cooldown_bars": COOLDOWN_BARS,
            "barrier_h_max": H_MAX_BARRIER,
            "n_random_seeds": int(n_random_seeds),
            "min_n_indep_standard": MIN_N_INDEP_STANDARD,
            "min_n_indep_240m": MIN_N_INDEP_240M,
            "promotion_uses_oof": False,
        },
        "segments_loaded_by_tf": dict(seg_totals_by_tf),
        "skip_stats": dict(skip_totals),
        "step1_entry_audit": {
            "cells": step1_cells,
            "n_cells_total": len(step1_cells),
            "n_promoted_to_step2": len(promoted_pairs),
            "promoted_pairs": [
                {"core": c, "timeframe": tf, "low_n_240m_tag": low_t}
                for c, tf, low_t in promoted_pairs
            ],
        },
        "step2_exit_4arm": {
            "executed": bool(len(step2_families) > 0),
            "wrc_global_dev_batch": wrc_global_dev_batch,
            "families": step2_families,
        },
        "ledger_trials_appended": len(ledger_records),
        "ledger_formula_names": [r["formula_name"] for r in ledger_records],
    }


def render_wo02b_report_md(results: Mapping[str, Any]) -> str:
    """Render `runs/wo02b_entry_purity_and_exit_4arm_report.md` purely from JSON (Iron Rule 7)."""
    s1 = results["step1_entry_audit"]
    s2 = results["step2_exit_4arm"]
    lines: list[str] = [
        "# WO-02B 审计报告：入场纯几何信息量体检与 L3 浮盈回吐 4 臂零拟合离场正交拆解",
        "",
        f"- **生成时间**：`{results['generated_at']}`",
        f"- **一句话核心假说**：{results['hypothesis']}",
        f"- **数据与品种硬锁**：`Route-B` 独立路由；严格锁死 `<= 2024-12-31`（国内 `< 1735689600`），`OOT_2025 / Vault_2026` 0 读取、0 消耗；宪法 15 品种真实主力单合约（不含 `SHFE.au / SHFE.ag`）；保留退主力后存续棒仅供自然平仓结算，Warmup 与退主力期 0 新开仓。",
        f"- **反污染铁律**：Step 1 晋级门禁物理隔绝 `OOF (2016–2022)`，仅读取 `Dev (2023–2024)` + 全 9 年独立样本量 `N_indep_9y`。",
        f"- **试次台账追加**：已向 `runs/evolution_ledger.jsonl` 如实记账 `{results['ledger_trials_appended']}` 条 WO-02B 试次。",
        "",
        "## 一、Step 1：零离场耦合纯入场几何信息量体检（2016–2024 全 9 年真实主力单合约）",
        "",
        f"- **晋级结果**：共测 `{s1['n_cells_total']}` 个 `(入场核, 周期)` 单元，严格按 `Dev (2023–2024)` + 样本量门槛晋级 Step 2 共 **`{s1['n_promoted_to_step2']}`** 个。",
        "- **口径说明**：`cooldown = 16` 棒独立去重；`H_core = 0.5 * (Net_Excursion_ATR(16) + Net_Excursion_ATR(32))`（ATR 单位，分母无关，扣双边 `1t` 摩擦）；随机基线为 5 种子同品种/同合约段/同周期/同方向允许掩码 + 经验 `stop_dist/ATR14` 同分位匹配。",
        "",
        "| 入场核 | 周期 | 9年独立笔数 | Dev H_core / 随机 / 增量 (p值) | Dev 首达+2R 1t期望 / 增量 | OOF H_core增量 (仅展示不筛人) | OOF 首达+2R 1t期望 | 15品种中位数增量(Full) | 晋级Step 2 |",
        "|---|---|---:|---|---|---|---:|---:|---|",
    ]

    for cell in s1["cells"]:
        pr = cell["promotion"]
        d = cell["dev_2023_2024"]
        o = cell["oof_2016_2022"]
        f = cell["full_2016_2024"]
        tag_s = "PASS (LOW_N_240M)" if (pr["promoted_to_step2"] and pr["low_n_240m_tag"]) else (
            "PASS" if pr["promoted_to_step2"] else f"FAIL ({'; '.join(pr['rejection_reasons'])})"
        )
        lines.append(
            f"| {cell['core_cn']} (`{cell['core']}`) | {cell['timeframe']} | {pr['n_indep_9y']} (Dev {pr['n_indep_dev']}) | "
            f"{d['h_core']:+.4f} / {d['rand_h_core']:+.4f} / {d['delta_h_core_vs_rand']:+.4f} (p={d['h_core_boot_p_value']:.4f}) | "
            f"{d['e_r_barrier2_1t']:+.4f} / {d['delta_e_r_barrier2_vs_rand']:+.4f} | "
            f"{o['delta_h_core_vs_rand']:+.4f} (p={o['h_core_boot_p_value']:.4f}) | "
            f"{o['e_r_barrier2_1t']:+.4f} | {f['median_15sym_delta_h_core']:+.4f} ({f['positive_symbols_delta_h_core']}/15) | {tag_s} |"
        )

    lines.extend([
        "",
        "### 1.1 Step 1 多窗口衰减曲线诊断（Full 2016–2024 净偏度增量 `Delta_Net_Excursion_ATR(H)` 与 `+3R` 首达）",
        "",
        "| 入场核 | 周期 | 止损/ATR (候选 vs 随机) | H=8 增量 | H=16 增量 | H=32 增量 | H=48 增量 | Full 首达+2R 1t期望(胜率) | Full 首达+3R 1t期望(胜率) |",
        "|---|---|---|---:|---:|---:|---:|---|---|",
    ])
    for cell in s1["cells"]:
        f = cell["full_2016_2024"]
        bh = f.get("by_horizon") or {}
        if not bh:
            continue
        lines.append(
            f"| `{cell['core']}` | {cell['timeframe']} | {f['mean_stop_atr']:.2f} vs {f['rand_mean_stop_atr']:.2f} | "
            f"{bh['8']['delta_net_excursion_atr']:+.4f} | {bh['16']['delta_net_excursion_atr']:+.4f} | "
            f"{bh['32']['delta_net_excursion_atr']:+.4f} | {bh['48']['delta_net_excursion_atr']:+.4f} | "
            f"{f['e_r_barrier2_1t']:+.4f} ({f['p_tp_barrier2']*100:.1f}%) | "
            f"{f['e_r_barrier3_1t']:+.4f} ({f['p_tp_barrier3']*100:.1f}%) |"
        )

    lines.extend(["", "## 二、Step 2：幸存入场核的 4 臂零拟合正交离场拆解（E0 / E1 / E2 / E3）", ""])
    if not s2["executed"]:
        lines.append("**结论**：全部 `(入场核, 周期)` 在 Step 1 `Dev (2023–2024)` 均未过关，依反污染硬规停在 Step 1，宣告所检入场核纯几何 edge 证伪，不执行 Step 2。")
        lines.append("")
        return "\n".join(lines)

    gw = s2.get("wrc_global_dev_batch")
    if gw:
        lines.extend([
            f"- **全幸存核族跨族联合 WRC/SPA 总门禁（`M={gw.get('n_current_trials')}`, `N_hist={gw.get('n_historical_ledger_trials')}`）**："
            f"`SPA p={float(gw.get('hansen_spa_p', 1.0)):.4f}`, `stud_WRC p={float(gw.get('studentized_wrc_p', 1.0)):.4f}`, "
            f"`alpha_adj={float(gw.get('alpha_cumulative_adjusted', 0.0)):.5f}`, `gate_passed={gw.get('gate_passed')}`（最优 `{gw.get('best_trial_name')}`）。",
            "",
        ])

    for core_name, fam in s2["families"].items():
        wd = fam["wrc_dev_batch"]
        wo = fam["wrc_oof_batch"]
        lines.extend([
            f"### 2.x 幸存核族：{fam['core_cn']} (`{core_name}` · 晋级周期 `{', '.join(fam['surviving_timeframes'])}` · 原始可执行候选 `{fam['n_raw_candidates_9y']}` 笔)",
            "",
            f"- **整批联合 WRC/SPA 门禁（`E1/E2/E3` 相对 `E0`，`M={wd.get('n_current_trials', 3)}` 臂联合，`N_hist={wd.get('n_historical_ledger_trials', 220)}`）**："
            f"Dev `SPA p={float(wd.get('hansen_spa_p', 1.0)):.4f}`, `stud_WRC p={float(wd.get('studentized_wrc_p', 1.0)):.4f}`, `alpha_adj={float(wd.get('alpha_cumulative_adjusted', 0.0)):.5f}`, `gate_passed={wd.get('gate_passed')}`（最优臂 `{wd.get('best_trial_name')}`）；"
            f"OOF 联合 `SPA p={float(wo.get('hansen_spa_p', 1.0)):.4f}`, `gate_passed={wo.get('gate_passed')}`。",
            "",
            "| 离场臂 | Dev 笔数 / 净1t / 净2t R | OOF 笔数 / 净1t / 净2t R | Full 笔数 / 净0t / 净1t / 净2t R | Full 胜率 / MaxDD / MAR | 剔Top5%净1t R / Top5%总R | 15品种中位数 / 剔Top2品种 | 真止损率 / 穿损 | L3 伪亏占比(笔数/总R) | 峰值保证金 | 终裁 |",
            "|---|---|---|---|---|---|---|---|---|---:|---|",
        ])
        for arm_key, _arm_cn, _ef in STEP2_EXIT_ARMS:
            a = fam["arms"][arm_key]
            md = a["dev_2023_2024"]
            mo = a["oof_2016_2022"]
            mf = a["full_2016_2024"]
            l3 = mf["l1_l4"]["buckets"]["L3_FADE_PSEUDO_LOSS"]
            v = fam["arm_verdicts"][arm_key]
            v_str = v["verdict"] if v["verdict"] in ("BASELINE", "PASS") else f"REJECT ({'; '.join(v['reasons'])})"
            lines.append(
                f"| {a['cn_name']} | {md['n_trades']} / {md['net_1t_r']:+.2f} / {md['net_2t_r']:+.2f} | "
                f"{mo['n_trades']} / {mo['net_1t_r']:+.2f} / {mo['net_2t_r']:+.2f} | "
                f"{mf['n_trades']} / {mf['net_0t_r']:+.2f} / {mf['net_1t_r']:+.2f} / {mf['net_2t_r']:+.2f} | "
                f"{mf['win_rate_1t_pct']:.1f}% / {mf['max_dd_1t_r']:.2f} / {mf['mar_1t_r']:.2f} | "
                f"{mf['net_1t_r_ex_top5pct']:+.2f} / {mf['top5pct_sum_1t_r']:+.2f} | "
                f"{mf['median_15sym_net_1t_r']:+.2f} / {mf['net_1t_r_ex_top2_symbols']:+.2f} | "
                f"{mf['true_sl_rate_pct']:.1f}% / {mf['mean_sl_overshoot_r']:.3f} | "
                f"{l3['pct_of_losses']:.1f}% ({l3['count']} / {l3['sum_1t_r']:+.1f}) | "
                f"{mf['peak_margin_pct']:.1f}% | {v_str} |"
            )

        # L1~L4 migration table + by-timeframe & by-year breakdown for this family
        lines.extend([
            "",
            f"#### `{core_name}` Full 9 年 `L1~L4` 亏单迁移对照（均基于 `E0 Dev` 同近邻参考几何）",
            "",
            "| 离场臂 | 亏单总数 | L1 结构废单 | L2 1~4棒失速 | L3 >=1.4R 浮盈回吐 | L4 急杀概率税 | 最长回撤(天 / 笔) |",
            "|---|---:|---:|---:|---:|---:|---|",
        ])
        for arm_key, _arm_cn, _ef in STEP2_EXIT_ARMS:
            a = fam["arms"][arm_key]
            mf = a["full_2016_2024"]
            b = mf["l1_l4"]["buckets"]
            lines.append(
                f"| {a['cn_name']} | {mf['l1_l4']['n_losses']} | "
                f"{b['L1_STRUCTURAL_WASTE']['count']} ({b['L1_STRUCTURAL_WASTE']['pct_of_losses']:.1f}%) | "
                f"{b['L2_STALL_DRIFT_1_4B']['count']} ({b['L2_STALL_DRIFT_1_4B']['pct_of_losses']:.1f}%) | "
                f"{b['L3_FADE_PSEUDO_LOSS']['count']} ({b['L3_FADE_PSEUDO_LOSS']['pct_of_losses']:.1f}%) | "
                f"{b['L4_INEVITABLE_TAX']['count']} ({b['L4_INEVITABLE_TAX']['pct_of_losses']:.1f}%) | "
                f"{mf['longest_dd_days_1t']:.1f}d / {mf['longest_dd_trades_1t']}t |"
            )

        lines.extend([
            "",
            f"#### `{core_name}` Full 9 年分周期 4 臂对比（净 1t / 净 2t R）",
            "",
            "| 周期 | E0 原版StepBE | E1 纯3ATR吊灯 | E2 延迟2.5R保本 | E3 1R武装MA20/35 |",
            "|---|---|---|---|",
        ])
        for tf_k in fam["surviving_timeframes"]:
            cols = []
            for arm_key, _acn, _ef in STEP2_EXIT_ARMS:
                tv = (fam["arms"][arm_key]["full_2016_2024"].get("by_timeframe") or {}).get(tf_k)
                cols.append(f"{tv['n']}t {tv['net_1t_r']:+.1f}/{tv['net_2t_r']:+.1f}" if tv else "-")
            lines.append(f"| {tf_k} | " + " | ".join(cols) + " |")

        lines.extend([
            "",
            f"#### `{core_name}` Full 9 年分年份 4 臂对比（净 1t R）",
            "",
            "| 年份 | E0 原版StepBE | E1 纯3ATR吊灯 | E2 延迟2.5R保本 | E3 1R武装MA20/35 |",
            "|---|---:|---:|---:|---:|",
        ])
        all_yrs = sorted({
            yr for ak, _, _ in STEP2_EXIT_ARMS
            for yr in (fam["arms"][ak]["full_2016_2024"].get("by_year") or {}).keys()
        })
        for yr in all_yrs:
            cols = []
            for arm_key, _acn, _ef in STEP2_EXIT_ARMS:
                yv = (fam["arms"][arm_key]["full_2016_2024"].get("by_year") or {}).get(yr)
                cols.append(f"{yv['net_1t_r']:+.1f}" if yv else "-")
            lines.append(f"| {yr} | " + " | ".join(cols) + " |")

        lines.extend([
            "",
            f"#### `{core_name}` Full 9 年分 15 品种 4 臂对比（净 1t R）",
            "",
            "| 品种 | E0 原版StepBE | E1 纯3ATR吊灯 | E2 延迟2.5R保本 | E3 1R武装MA20/35 |",
            "|---|---:|---:|---:|---:|",
        ])
        for sym_k in sorted(results["symbols"]):
            cols = []
            for arm_key, _acn, _ef in STEP2_EXIT_ARMS:
                sv = (fam["arms"][arm_key]["full_2016_2024"].get("by_symbol") or {}).get(sym_k)
                cols.append(f"{sv['net_1t_r']:+.1f}" if sv else "0.0")
            lines.append(f"| {sym_k} | " + " | ".join(cols) + " |")
        lines.append("")

    return "\n".join(lines)


def run_full_wo02b_pipeline(
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    results_json_path: Path | str = DEFAULT_WO02B_RESULTS_JSON,
    report_md_path: Path | str = DEFAULT_WO02B_REPORT_MD,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    record_to_ledger: bool = True,
    n_random_seeds: int = N_RANDOM_SEEDS_DEFAULT,
    n_boot_step1: int = 2000,
    n_boot_wrc: int = 2000,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Run full WO-02B pipeline and persist JSON + script-rendered Markdown report."""
    res = run_step1_and_step2_audit(
        symbols=symbols,
        archive_root=archive_root,
        start_date="2016-01-01",
        end_date="2024-12-31",
        ledger_path=ledger_path,
        record_to_ledger=record_to_ledger,
        n_random_seeds=n_random_seeds,
        n_boot_step1=n_boot_step1,
        n_boot_wrc=n_boot_wrc,
        max_workers=max_workers,
    )
    rp = Path(results_json_path)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    md = render_wo02b_report_md(res)
    mp = Path(report_md_path)
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(md, encoding="utf-8")
    return res


if __name__ == "__main__":
    import os
    n_w = min(8, max(4, (os.cpu_count() or 6)))
    out = run_full_wo02b_pipeline(max_workers=n_w)
    print(
        json.dumps(
            {
                "n_cells": out["step1_entry_audit"]["n_cells_total"],
                "n_promoted": out["step1_entry_audit"]["n_promoted_to_step2"],
                "promoted": out["step1_entry_audit"]["promoted_pairs"],
                "ledger_trials_appended": out["ledger_trials_appended"],
                "results_json": str(DEFAULT_WO02B_RESULTS_JSON),
                "report_md": str(DEFAULT_WO02B_REPORT_MD),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


__all__ = [
    "CFG_E0_STEPBE",
    "CFG_E1_PURE_XCH3",
    "CFG_E2_DELAYED_BE25",
    "COOLDOWN_BARS",
    "CORE_TIMEFRAMES",
    "DEFAULT_WO02B_REPORT_MD",
    "DEFAULT_WO02B_RESULTS_JSON",
    "ENTRY_CORES_ALL",
    "EVO2_TFS",
    "H_MAX_BARRIER",
    "H_WINDOWS",
    "HYPOTHESIS_ONE_SENTENCE",
    "SB1_TFS",
    "STEP2_EXIT_ARMS",
    "Step1PromotionVerdict",
    "apply_causal_cooldown",
    "compute_causal_sma",
    "compute_fixed_window_excursions",
    "compute_step1_block_bootstrap_p",
    "evaluate_step1_promotion_gate",
    "render_wo02b_report_md",
    "run_full_wo02b_pipeline",
    "run_step1_and_step2_audit",
    "sample_quantile_matched_ratios",
    "simulate_fixed_barrier_first_touch",
    "simulate_ma20x35_after_1r_tradable",
]
