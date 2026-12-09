"""Extensible Plugin-Style Dynamic Regime Exit Router (`regime_exit_router.py`, v6.1).

Implements Section 5 of `SL-V6.1-P3-RELAY-20261208`:
- Open `REGIME_REGISTRY` contract (`RegimeSpec` + `ExitPolicySpec` + `RelayPolicySpec`) supporting
  zero-rewrite registration of future Regime IV / V+ specs with Gate R4 soft-capacity warning (`<= 6`).
- Built-in 3 Seed Regimes (calibrated strictly on `<= 2024-12-31` training folds):
  - `REGIME_I_RANGE_COUNTER_PULSE` (Priority 10): Counter-river or wall-blocked (`wall < 2.5 ATR`),
    100% take-profit at `clip(0.85 * wall_dist_r, 1.2R, 1.8R)`, 0% runner.
  - `REGIME_III_APEX_COMPRESSION_RUNNER` (Priority 20, fallback -> `REGIME_II`): Top-25%
    pre-entry `S_compression` & `S_river_space` (`wall >= 4.5 ATR`) AND Top-30% post-entry
    launch velocity `S_launch` at `k_launch`. Standard 2-lot splits 50% at `+2.0R` + 50% runner
    at `+0.15R` breakeven cushion + `1.8R` wide trail (`+6.0R` cap); 1-lot compat exits at `+2.8R`.
  - `REGIME_II_STANDARD_TREND_RELAY` (Priority 100, global default): 100% swing harvest at
    `+2.2R` (or fast-MA stall with unrealized `>= +1.4R`), 0% overnight naked runner.
- Strict causality: all intra-bar `-1.0R` / TP arbitrations use `D-75` 5m sub-bars and `C-05`
  limit-lock deferral; 100% long/short mirror symmetric and positive-scale invariant (`< 1e-10`).
"""
from __future__ import annotations

import warnings
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from ..data_guard import OHLCVSeries
from ..phase3_atlas.atlas_history_audit import (
    _arbitrate_bar_touch_order,
    _calibrate_subbar_break_profile,
    _defer_adverse_limit_lock_exit,
    _hours_to_trading_bars,
    _tf_to_minutes,
)
from ..phase3_atlas.wide_context_features import CORE_18_FEATURE_NAMES
from .cusum_changepoint import (
    CusumExitConfig,
    check_cusum_high_profit_decay_exit,
    compute_post_entry_decay_cusum_series,
)
from .compound_objective import assert_pre2025_boundary

F18 = {name: i for i, name in enumerate(CORE_18_FEATURE_NAMES)}

REGIME_I_ID = "REGIME_I_RANGE_COUNTER_PULSE"
REGIME_II_ID = "REGIME_II_STANDARD_TREND_RELAY"
REGIME_III_ID = "REGIME_III_APEX_COMPRESSION_RUNNER"

MAX_ACTIVE_REGIMES_SOFT_LIMIT = 6


class RegimeCapacityWarning(UserWarning):
    """Gate R4 warning raised when active regimes in REGIME_REGISTRY exceed soft cap (> 6)."""


@dataclass(frozen=True)
class ExitPolicySpec:
    policy_mode: str  # "wall_pulse" | "swing_harvest" | "apex_split" | "fixed_box"
    tp_r: float = 2.2
    tp_min_r: float = 1.2
    tp_max_r: float = 1.8
    wall_safety_mult: float = 0.85
    stall_exit_min_r: float = 1.4
    enable_stall_exit: bool = False
    split_ratio_base: float = 0.50
    split_tp1_r: float = 2.0
    runner_be_cushion_r: float = 0.15
    runner_trail_dist_r: float = 1.8
    runner_cap_r: float = 6.0
    one_lot_compat_tp_r: float = 2.8
    sl_r: float = -1.0
    max_hold_hours: int = 48
    enable_cusum_decay_exit: bool = False
    cusum_min_profit_r: float = 1.50
    cusum_kappa_decay: float = 0.25
    cusum_h_decay: float = 1.10

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RelayPolicySpec:
    """Wave-Relay re-entry contract (reserved & validated for Stage-2 integration)."""

    allow_relay: bool = False
    max_relay_legs: int = 3
    watch_slow_mult: float = 3.0
    min_realized_r: float = 1.2

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PreEntryRuleFn = Callable[[np.ndarray, Mapping[str, float]], bool]
LaunchConfirmFn = Callable[[Mapping[str, float], Mapping[str, float]], bool]


@dataclass(frozen=True)
class RegimeSpec:
    regime_id: str
    cn_name: str
    priority: int
    fallback_regime_id: str
    pre_entry_rule: PreEntryRuleFn
    launch_confirm_rule: LaunchConfirmFn | None
    exit_policy: ExitPolicySpec
    relay_policy: RelayPolicySpec
    scratch_slot: str
    is_default: bool = False
    max_free_params: int = 4


@dataclass(frozen=True)
class FoldRegimeQuantiles:
    q75_compression: float
    q75_river_space: float
    q70_launch: float
    q85_trend_age: float
    q85_extension_z: float
    n_fit_events: int
    max_fit_close_ts: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_pre_entry_scores(x18: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute dimensionless, mirror-symmetric `(S_river_space, S_compression, macro_wall_atr)`.

    Accepts `(18,)` or `(N, 18)` array of raw 18D pure-OHLC wide-context features.
    Note: `macro_wall_atr` uses `dist_to_macro_ma_wall_atr` as the structural space wall
    because `dist_to_swing_wall_atr` is a 5-bar micro-peak distance (global median 0.36 ATR;
    90.7% < 2.5 ATR on pullback entries) and is blended smoothly into `S_river_space` instead.
    """
    arr = np.asarray(x18, dtype=np.float64)
    single = arr.ndim == 1
    if single:
        arr = arr[None, :]

    h1 = arr[:, F18["htf1_trend_align"]]
    h2 = arr[:, F18["htf2_trend_align"]]
    d_macro = arr[:, F18["dist_to_macro_ma_wall_atr"]]
    d_swing = arr[:, F18["dist_to_swing_wall_atr"]]
    ext_z = arr[:, F18["htf_extension_z"]]
    comp = arr[:, F18["pre_break_comp_ratio"]]
    age = arr[:, F18["trend_age_log"]]
    asym = arr[:, F18["pullback_speed_asym"]]
    vol_pct = arr[:, F18["macro_vol_regime_pct"]]

    # Continuous dimensionless composite scores (zero look-ahead, zero scale dependence)
    s_river_space = (
        0.35 * h1
        + 0.35 * h2
        + 0.12 * np.clip(d_macro / 4.0, 0.0, 2.5)
        + 0.08 * np.clip(d_swing / 2.0, 0.0, 2.5)
        - 0.15 * np.abs(np.clip(ext_z, -4.0, 4.0))
    )
    s_compression = (
        0.35 * np.clip(comp, -3.0, 3.0)
        - 0.25 * np.clip(age, 0.0, 5.0)
        + 0.20 * np.clip(asym, -3.0, 3.0)
        + 0.20 * (1.0 - np.clip(vol_pct, 0.0, 1.0))
    )
    if single:
        return s_river_space[0:1], s_compression[0:1], d_macro[0:1]
    return s_river_space, s_compression, d_macro


def compute_launch_score(launch_velocity_r: float, fast_ma_support_atr: float) -> float:
    """Post-entry launch strength `S_launch` at `k_launch` (mirror-symmetric & scale-invariant)."""
    return float(0.60 * float(launch_velocity_r) + 0.40 * float(fast_ma_support_atr))


def fit_fold_regime_quantiles(
    x18_train: np.ndarray,
    launch_scores_train: np.ndarray | Sequence[float],
    close_ts_train: np.ndarray | Sequence[int],
    *,
    is_mt4: bool = False,
) -> FoldRegimeQuantiles:
    """Calibrate regime quantile thresholds strictly on `<= 2024-12-31` training fold."""
    ts = np.asarray(close_ts_train, dtype=np.int64)
    assert_pre2025_boundary(ts, is_mt4=is_mt4, context="fit_fold_regime_quantiles")

    arr = np.asarray(x18_train, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] == 0:
        return FoldRegimeQuantiles(
            q75_compression=0.5,
            q75_river_space=0.5,
            q70_launch=0.25,
            q85_trend_age=2.5,
            q85_extension_z=2.0,
            n_fit_events=0,
            max_fit_close_ts=0,
        )
    s_rs, s_comp, _ = compute_pre_entry_scores(arr)
    ls = np.asarray(launch_scores_train, dtype=np.float64)
    ls_valid = ls[np.isfinite(ls)]
    q70_l = float(np.percentile(ls_valid, 70.0)) if ls_valid.size > 0 else 0.25

    age = arr[:, F18["trend_age_log"]]
    ext = np.abs(arr[:, F18["htf_extension_z"]])
    return FoldRegimeQuantiles(
        q75_compression=round(float(np.percentile(s_comp, 75.0)), 6),
        q75_river_space=round(float(np.percentile(s_rs, 75.0)), 6),
        q70_launch=round(q70_l, 6),
        q85_trend_age=round(float(np.percentile(age, 85.0)), 6),
        q85_extension_z=round(float(np.percentile(ext, 85.0)), 6),
        n_fit_events=int(arr.shape[0]),
        max_fit_close_ts=int(np.max(ts)) if ts.size > 0 else 0,
    )


def _rule_regime_i(x18_row: np.ndarray, q: Mapping[str, float]) -> bool:
    h2 = float(x18_row[F18["htf2_trend_align"]])
    d_macro = float(x18_row[F18["dist_to_macro_ma_wall_atr"]])
    return (h2 <= 0.0) or (d_macro < 2.5)


def _rule_regime_iii_pre(x18_row: np.ndarray, q: Mapping[str, float]) -> bool:
    s_rs_a, s_comp_a, macro_wall_a = compute_pre_entry_scores(x18_row)
    s_rs = float(s_rs_a[0])
    s_comp = float(s_comp_a[0])
    macro_wall = float(macro_wall_a[0])
    return (
        macro_wall >= 4.5
        and s_comp >= float(q.get("q75_compression", 0.5))
        and s_rs >= float(q.get("q75_river_space", 0.5))
    )


def _rule_regime_iii_launch(psi_k: Mapping[str, float], q: Mapping[str, float]) -> bool:
    s_launch = compute_launch_score(
        float(psi_k.get("launch_velocity_r", -1e9)),
        float(psi_k.get("fast_ma_support_atr", -1e9)),
    )
    return s_launch >= float(q.get("q70_launch", 0.25))


def _rule_regime_ii_default(x18_row: np.ndarray, q: Mapping[str, float]) -> bool:
    return True


def build_seed_regime_specs() -> list[RegimeSpec]:
    """Return the 3 canonical Seed Regimes (I / III / II-default) per Section 5.1."""
    return [
        RegimeSpec(
            regime_id=REGIME_I_ID,
            cn_name="工况I·盘整/墙前快打",
            priority=10,
            fallback_regime_id=REGIME_I_ID,
            pre_entry_rule=_rule_regime_i,
            launch_confirm_rule=None,
            exit_policy=ExitPolicySpec(
                policy_mode="wall_pulse",
                tp_r=1.5,
                tp_min_r=1.2,
                tp_max_r=1.8,
                wall_safety_mult=0.85,
                enable_stall_exit=False,
                max_hold_hours=48,
            ),
            relay_policy=RelayPolicySpec(allow_relay=False, max_relay_legs=0),
            scratch_slot=REGIME_I_ID,
            is_default=False,
        ),
        RegimeSpec(
            regime_id=REGIME_III_ID,
            cn_name="工况III·顶级压缩极强起跑",
            priority=20,
            fallback_regime_id=REGIME_II_ID,
            pre_entry_rule=_rule_regime_iii_pre,
            launch_confirm_rule=_rule_regime_iii_launch,
            exit_policy=ExitPolicySpec(
                policy_mode="apex_split",
                split_ratio_base=0.50,
                split_tp1_r=2.0,
                runner_be_cushion_r=0.15,
                runner_trail_dist_r=1.8,
                runner_cap_r=6.0,
                one_lot_compat_tp_r=2.8,
                max_hold_hours=240,
            ),
            relay_policy=RelayPolicySpec(allow_relay=True, max_relay_legs=3, min_realized_r=1.2),
            scratch_slot=REGIME_III_ID,
            is_default=False,
        ),
        RegimeSpec(
            regime_id=REGIME_II_ID,
            cn_name="工况II·常规顺势波段",
            priority=100,
            fallback_regime_id=REGIME_II_ID,
            pre_entry_rule=_rule_regime_ii_default,
            launch_confirm_rule=None,
            exit_policy=ExitPolicySpec(
                policy_mode="swing_harvest",
                tp_r=2.2,
                stall_exit_min_r=1.4,
                enable_stall_exit=True,
                max_hold_hours=48,
            ),
            relay_policy=RelayPolicySpec(allow_relay=True, max_relay_legs=3, min_realized_r=1.2),
            scratch_slot=REGIME_II_ID,
            is_default=True,
        ),
    ]


class RegimeRegistry:
    """Ordered plugin registry for dynamic exit regimes with Gate R4 soft-capacity guard."""

    def __init__(
        self,
        specs: Sequence[RegimeSpec] | None = None,
        *,
        soft_capacity_limit: int = MAX_ACTIVE_REGIMES_SOFT_LIMIT,
    ) -> None:
        self.soft_capacity_limit = int(soft_capacity_limit)
        self._specs: dict[str, RegimeSpec] = {}
        self.capacity_warnings_emitted: int = 0
        for sp in (build_seed_regime_specs() if specs is None else specs):
            self.register(sp, replace=True)

    def register(self, spec: RegimeSpec, *, replace: bool = False) -> None:
        if not replace and spec.regime_id in self._specs:
            raise ValueError(f"Duplicate regime_id={spec.regime_id!r} in RegimeRegistry.")
        self._specs[spec.regime_id] = spec
        if len(self._specs) > self.soft_capacity_limit:
            self.capacity_warnings_emitted += 1
            warnings.warn(
                f"Gate R4 capacity soft limit exceeded: {len(self._specs)} active regimes "
                f"(soft limit <= {self.soft_capacity_limit}). Consider merging overlapping regimes.",
                RegimeCapacityWarning,
                stacklevel=2,
            )

    def unregister(self, regime_id: str) -> None:
        self._specs.pop(regime_id, None)

    def get(self, regime_id: str) -> RegimeSpec:
        return self._specs[regime_id]

    def ordered_specs(self) -> list[RegimeSpec]:
        return sorted(self._specs.values(), key=lambda s: (int(s.priority), s.regime_id))

    def active_regime_ids(self) -> list[str]:
        return [s.regime_id for s in self.ordered_specs()]

    def scratch_slots(self) -> list[str]:
        seen: list[str] = []
        for s in self.ordered_specs():
            if s.scratch_slot not in seen:
                seen.append(s.scratch_slot)
        return seen

    def default_spec(self) -> RegimeSpec:
        for s in self.ordered_specs():
            if s.is_default:
                return s
        return self.ordered_specs()[-1]

    def route_pre_entry(self, x18_row: np.ndarray, q_fold: FoldRegimeQuantiles | Mapping[str, float]) -> RegimeSpec:
        qm = q_fold.to_dict() if isinstance(q_fold, FoldRegimeQuantiles) else q_fold
        for sp in self.ordered_specs():
            if sp.pre_entry_rule(x18_row, qm):
                return sp
        return self.default_spec()

    def confirm_or_fallback_at_launch(
        self,
        pre_spec: RegimeSpec,
        psi_k: Mapping[str, float] | None,
        q_fold: FoldRegimeQuantiles | Mapping[str, float],
    ) -> tuple[RegimeSpec, bool]:
        """Confirm launch condition at `k_launch`; downgrade to `fallback_regime_id` if unmet.

        Returns `(final_spec, was_downgraded)`.
        """
        if pre_spec.launch_confirm_rule is None:
            return pre_spec, False
        qm = q_fold.to_dict() if isinstance(q_fold, FoldRegimeQuantiles) else q_fold
        if psi_k is not None and bool(pre_spec.launch_confirm_rule(psi_k, qm)):
            return pre_spec, False
        fb = self._specs.get(pre_spec.fallback_regime_id, self.default_spec())
        return fb, (fb.regime_id != pre_spec.regime_id)


REGIME_REGISTRY = RegimeRegistry()


@dataclass(frozen=True)
class SimulatedExitResult:
    regime_id: str
    was_downgraded: bool
    triggered_scratch: bool
    scratch_k: int
    exit_reason: str
    hold_bars: int
    exit_ts: int
    net_1t_2lot: float
    net_2t_2lot: float
    net_1t_1lot: float
    net_2t_1lot: float
    subbar_incomplete: bool
    hold_bars_1lot: int = 0
    exit_ts_1lot: int = 0
    exit_bar_idx: int = 0
    exit_bar_idx_1lot: int = 0
    breakeven_ts: int | None = None
    breakeven_bar_idx: int | None = None
    wave_extreme_px: float = 0.0
    runner_first_half_exited: bool = False
    runner_stop_r: float = -1.0


def _compute_sma_causal(arr: np.ndarray, period: int) -> np.ndarray:
    n = int(arr.shape[0])
    out = np.full(n, np.nan, dtype=np.float64)
    p = max(1, int(period))
    if n >= p:
        cs = np.cumsum(np.insert(arr, 0, 0.0))
        out[p - 1 :] = (cs[p:] - cs[:-p]) / float(p)
    return out


def _resolve_tp_for_policy(
    policy: ExitPolicySpec,
    *,
    min_wall_atr: float,
    atr14_t: float,
    r_struct: float,
) -> float:
    if policy.policy_mode == "wall_pulse":
        wall_dist_r = float(min_wall_atr) * (max(float(atr14_t), 1e-12) / max(float(r_struct), 1e-12))
        return float(np.clip(policy.wall_safety_mult * wall_dist_r, policy.tp_min_r, policy.tp_max_r))
    return float(policy.tp_r)


def simulate_regime_exit_trade(
    series: OHLCVSeries,
    t_idx: int,
    sgn: int,
    r_struct: float,
    f_period: int,
    atr14_t: float,
    min_wall_atr: float,
    *,
    regime_spec: RegimeSpec,
    was_downgraded: bool = False,
    scratch_decision_k: int | None = None,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    ma_fast_arr: np.ndarray | None = None,
) -> SimulatedExitResult:
    """Strictly causal single-trade execution under `RegimeSpec` + optional `scratch_decision_k`.

    Enforces:
    - Entry at `t_idx + 1` open (`next_open`).
    - Intra-bar SL/TP arbitration via `D-75` 5m sub-bars (`sub_series`) BEFORE close-bar decisions.
    - Scratch exit triggered at close of `t_idx + scratch_decision_k` executes at `t_idx + k + 1`
      open with `C-05` adverse limit-lock deferral.
    - Dual output for both 2-lot standard split and 1-lot conservative mode.
    """
    n = series.n
    d = float(sgn)
    entry_idx = min(t_idx + 1, n - 1)
    entry_px = float(series.open[entry_idx])
    c1_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)) / r_struct
    c2_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)) / r_struct

    tf_min = _tf_to_minutes(series.timeframe)
    policy = regime_spec.exit_policy
    max_bars = _hours_to_trading_bars(policy.max_hold_hours, tf_min)
    end_idx = min(n - 1, t_idx + max_bars)
    lock_dir = series.limit_lock_dir

    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1
    if sub_series is not None and sub_series.n > 0 and sub_profile is None:
        sub_profile = _calibrate_subbar_break_profile(sub_series, parent_series=series)

    def _sub_cov(bo: int, bc: int) -> bool:
        return sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts

    def _resolve_sl_defer(bar_j: int, fill_r: float, sl_lvl: float) -> tuple[float, int, int]:
        op_j = float(series.open[bar_j])
        o_r_j = d * (op_j - entry_px) / r_struct
        if o_r_j <= sl_lvl + 1e-12 and lock_dir is not None and int(lock_dir[bar_j]) == -int(sgn):
            ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, bar_j, op_j, sgn)
            return float(d * (ex_px - entry_px) / r_struct), int(series.close_ts[ex_i]), ex_i
        return float(fill_r), int(series.close_ts[bar_j]), bar_j

    def _next_open_exit(decision_bar_j: int) -> tuple[float, int, int]:
        nx = min(decision_bar_j + 1, n - 1)
        raw_px = float(series.open[nx]) if (decision_bar_j + 1) < n else float(series.close[decision_bar_j])
        ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, nx, raw_px, sgn)
        return float(d * (ex_px - entry_px) / r_struct), int(series.close_ts[ex_i]), ex_i

    if ma_fast_arr is None and policy.enable_stall_exit:
        ma_fast_arr = _compute_sma_causal(series.close, f_period)

    cusum_cfg: CusumExitConfig | None = None
    cusum_decay_arr: np.ndarray | None = None
    if policy.enable_cusum_decay_exit:
        cusum_cfg = CusumExitConfig(
            min_profit_lock_r=float(policy.cusum_min_profit_r),
            kappa_decay=float(policy.cusum_kappa_decay),
            h_decay=float(policy.cusum_h_decay),
        )
        cusum_decay_arr = compute_post_entry_decay_cusum_series(
            series, t_idx, end_idx, sgn, kappa_decay=float(policy.cusum_kappa_decay)
        )

    any_sb_inc = False

    # Case A: Single-lot or non-split policies ("wall_pulse", "swing_harvest", "fixed_box")
    if policy.policy_mode != "apex_split":
        tp_r = _resolve_tp_for_policy(policy, min_wall_atr=min_wall_atr, atr14_t=atr14_t, r_struct=r_struct)
        sl_r = float(policy.sl_r)

        # Default horizon timeout
        ex_i_to, ex_px_to, _ = _defer_adverse_limit_lock_exit(series, end_idx, float(series.close[end_idx]), sgn)
        raw_r = float(d * (ex_px_to - entry_px) / r_struct)
        exit_ts = int(series.close_ts[ex_i_to])
        exit_idx = ex_i_to
        reason = "timeout"
        trig_scratch = False
        used_k = 0
        wave_ext_px = entry_px

        for j in range(t_idx + 1, end_idx + 1):
            k_rel = j - t_idx
            bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
            if sgn == 1:
                wave_ext_px = max(wave_ext_px, float(series.high[j]))
            else:
                wave_ext_px = min(wave_ext_px, float(series.low[j]))
            out_c, fill_r, sb_inc = _arbitrate_bar_touch_order(
                bar_open_ts=bo,
                bar_close_ts=bc,
                bar_open=float(series.open[j]),
                bar_high=float(series.high[j]),
                bar_low=float(series.low[j]),
                entry_px=entry_px,
                r_struct=r_struct,
                sgn=sgn,
                sl_r=sl_r,
                tp_r=tp_r,
                sub_series=sub_series,
                sub_covers_bar=_sub_cov(bo, bc),
                sub_profile=sub_profile,
            )
            if sb_inc:
                any_sb_inc = True
            if out_c == "sl":
                raw_r, exit_ts, exit_idx = _resolve_sl_defer(j, fill_r, sl_r)
                reason = "sl"
                break
            if out_c == "tp":
                raw_r = float(fill_r)
                exit_ts = bc
                exit_idx = j
                reason = f"tp_{policy.policy_mode}"
                break

            # Close-bar scratch decision (ONLY if still alive after full bar j intra-bar check!)
            if scratch_decision_k is not None and k_rel == int(scratch_decision_k):
                raw_r, exit_ts, exit_idx = _next_open_exit(j)
                reason = f"scratch_k{k_rel}"
                trig_scratch = True
                used_k = k_rel
                break

            # Optional high-profit (`>= +1.50R` hard floor!) CUSUM momentum-decay harvest lock
            if cusum_cfg is not None and cusum_decay_arr is not None and (k_rel - 1) < cusum_decay_arr.shape[0]:
                cl_r_c = d * (float(series.close[j]) - entry_px) / r_struct
                if check_cusum_high_profit_decay_exit(
                    unrealized_close_r=cl_r_c,
                    decay_cusum_val=float(cusum_decay_arr[k_rel - 1]),
                    cfg=cusum_cfg,
                ):
                    raw_r, exit_ts, exit_idx = _next_open_exit(j)
                    reason = "cusum_high_profit_lock"
                    break

            # Optional swing_harvest fast-MA stall lock once unrealized >= +1.4R
            if policy.enable_stall_exit and ma_fast_arr is not None and j >= t_idx + 2:
                cl_r = d * (float(series.close[j]) - entry_px) / r_struct
                mf_now = float(ma_fast_arr[j])
                mf_prev = float(ma_fast_arr[j - 1])
                if np.isfinite(mf_now) and np.isfinite(mf_prev):
                    if cl_r >= float(policy.stall_exit_min_r) and (d * (mf_now - mf_prev) <= 0.0):
                        raw_r, exit_ts, exit_idx = _next_open_exit(j)
                        reason = "swing_stall_lock"
                        break

        hold_b = max(1, int(exit_idx - t_idx))
        return SimulatedExitResult(
            regime_id=regime_spec.regime_id,
            was_downgraded=bool(was_downgraded),
            triggered_scratch=trig_scratch,
            scratch_k=used_k,
            exit_reason=reason,
            hold_bars=hold_b,
            exit_ts=exit_ts,
            net_1t_2lot=float(raw_r - c1_r),
            net_2t_2lot=float(raw_r - c2_r),
            net_1t_1lot=float(raw_r - c1_r),
            net_2t_1lot=float(raw_r - c2_r),
            subbar_incomplete=any_sb_inc,
            hold_bars_1lot=hold_b,
            exit_ts_1lot=exit_ts,
            exit_bar_idx=exit_idx,
            exit_bar_idx_1lot=exit_idx,
            breakeven_ts=None,
            breakeven_bar_idx=None,
            wave_extreme_px=wave_ext_px,
            runner_first_half_exited=False,
            runner_stop_r=sl_r,
        )

    # Case B: `apex_split` (Regime III):
    # - 2-lot standard: 50% exits at +2.0R; remaining 50% moves SL to +0.15R BE + 1.8R trail (cap +6.0R)
    # - 1-lot compat: 100% exits at +2.8R (or SL / scratch) with its OWN exact exit_ts_1lot & hold_bars_1lot
    sl_r = float(policy.sl_r)
    w_base = float(policy.split_ratio_base)
    w_run = 1.0 - w_base
    tp1_r = float(policy.split_tp1_r)
    be_r = float(policy.runner_be_cushion_r)
    trail_d = float(policy.runner_trail_dist_r)
    cap_r = float(policy.runner_cap_r)
    tp_1lot = float(policy.one_lot_compat_tp_r)

    # Simulate 2-lot standard path
    leg1_done = False
    leg1_raw_r = 0.0
    runner_sl = sl_r
    best_close_r = 0.0
    trig_scratch = False
    used_k = 0
    be_ts_val: int | None = None
    be_bar_val: int | None = None
    wave_ext_px = entry_px

    ex_i_to, ex_px_to, _ = _defer_adverse_limit_lock_exit(series, end_idx, float(series.close[end_idx]), sgn)
    leg2_raw_r = float(d * (ex_px_to - entry_px) / r_struct)
    exit_ts_2 = int(series.close_ts[ex_i_to])
    exit_idx_2 = ex_i_to
    reason_2 = "apex_timeout"

    for j in range(t_idx + 1, end_idx + 1):
        k_rel = j - t_idx
        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        if sgn == 1:
            wave_ext_px = max(wave_ext_px, float(series.high[j]))
        else:
            wave_ext_px = min(wave_ext_px, float(series.low[j]))
        if not leg1_done:
            out_c, fill_r, sb_inc = _arbitrate_bar_touch_order(
                bar_open_ts=bo,
                bar_close_ts=bc,
                bar_open=float(series.open[j]),
                bar_high=float(series.high[j]),
                bar_low=float(series.low[j]),
                entry_px=entry_px,
                r_struct=r_struct,
                sgn=sgn,
                sl_r=sl_r,
                tp_r=tp1_r,
                sub_series=sub_series,
                sub_covers_bar=_sub_cov(bo, bc),
                sub_profile=sub_profile,
            )
            if sb_inc:
                any_sb_inc = True
            if out_c == "sl":
                sl_fill, exit_ts_2, exit_idx_2 = _resolve_sl_defer(j, fill_r, sl_r)
                leg1_raw_r = sl_fill
                leg2_raw_r = sl_fill
                leg1_done = True
                reason_2 = "sl"
                break
            if out_c == "tp":
                leg1_done = True
                leg1_raw_r = float(fill_r)
                cl_r = d * (float(series.close[j]) - entry_px) / r_struct
                # Causal same-bar post-TP1 check: if bar surged to +2R then reversed back below BE cushion,
                # close the runner conservatively at `be_r` on bar j rather than setting `runner_sl > cl_r`!
                same_bar_runner_stopped = False
                same_bar_runner_capped = False
                if sub_series is not None and _sub_cov(bo, bc):
                    lo_s = int(np.searchsorted(sub_series.open_ts, bo, side="left"))
                    hi_s = int(np.searchsorted(sub_series.open_ts, bc, side="left"))
                    tp1_seen = False
                    for ks in range(lo_s, hi_s):
                        sh_r = (float(sub_series.high[ks]) - entry_px) / r_struct if sgn == 1 else (entry_px - float(sub_series.low[ks])) / r_struct
                        sl_sr = (float(sub_series.low[ks]) - entry_px) / r_struct if sgn == 1 else (entry_px - float(sub_series.high[ks])) / r_struct
                        if not tp1_seen:
                            if sh_r >= tp1_r - 1e-12:
                                tp1_seen = True
                            else:
                                continue
                        if sl_sr <= be_r + 1e-12:
                            same_bar_runner_stopped = True
                            break
                        if sh_r >= cap_r - 1e-12:
                            same_bar_runner_capped = True
                            break
                elif cl_r <= be_r + 1e-12:
                    same_bar_runner_stopped = True

                if same_bar_runner_stopped:
                    leg2_raw_r = float(min(be_r, cl_r)) if cl_r < be_r - 1e-12 else float(be_r)
                    exit_ts_2 = bc
                    exit_idx_2 = j
                    reason_2 = "apex_runner_samebar_be"
                    break
                if same_bar_runner_capped:
                    leg2_raw_r = float(cap_r)
                    exit_ts_2 = bc
                    exit_idx_2 = j
                    reason_2 = "apex_runner_cap"
                    break

                best_close_r = max(tp1_r, cl_r)
                # Strictly clamp runner_sl < cl_r while guaranteeing >= be_r (cl_r > be_r verified above)
                runner_sl = max(be_r, min(cl_r - 1e-6, best_close_r - trail_d))
                be_ts_val = bc
                be_bar_val = j
                continue

            if scratch_decision_k is not None and k_rel == int(scratch_decision_k):
                sc_r, exit_ts_2, exit_idx_2 = _next_open_exit(j)
                leg1_raw_r = sc_r
                leg2_raw_r = sc_r
                leg1_done = True
                trig_scratch = True
                used_k = k_rel
                reason_2 = f"scratch_k{k_rel}"
                break
        else:
            out_c, fill_r, sb_inc = _arbitrate_bar_touch_order(
                bar_open_ts=bo,
                bar_close_ts=bc,
                bar_open=float(series.open[j]),
                bar_high=float(series.high[j]),
                bar_low=float(series.low[j]),
                entry_px=entry_px,
                r_struct=r_struct,
                sgn=sgn,
                sl_r=runner_sl,
                tp_r=cap_r,
                sub_series=sub_series,
                sub_covers_bar=_sub_cov(bo, bc),
                sub_profile=sub_profile,
            )
            if sb_inc:
                any_sb_inc = True
            if out_c == "sl":
                leg2_raw_r, exit_ts_2, exit_idx_2 = _resolve_sl_defer(j, fill_r, runner_sl)
                reason_2 = "apex_runner_trail"
                break
            if out_c == "tp":
                leg2_raw_r = float(fill_r)
                exit_ts_2 = bc
                exit_idx_2 = j
                reason_2 = "apex_runner_cap"
                break
            cl_r = d * (float(series.close[j]) - entry_px) / r_struct
            if cl_r > best_close_r:
                best_close_r = cl_r
            cand_sl = max(be_r, best_close_r - trail_d)
            if cand_sl > runner_sl and cl_r > runner_sl + 1e-6:
                runner_sl = min(cand_sl, cl_r - 1e-6)

    if not leg1_done:
        leg1_raw_r = leg2_raw_r

    raw_2lot = w_base * leg1_raw_r + w_run * leg2_raw_r

    # Simulate 1-lot conservative compat path (+2.8R TP / -1.0R SL / same scratch_decision_k) with OWN exit_ts & hold_bars
    ex_i_1, ex_px_1, _ = _defer_adverse_limit_lock_exit(series, end_idx, float(series.close[end_idx]), sgn)
    raw_1lot = float(d * (ex_px_1 - entry_px) / r_struct)
    exit_ts_1 = int(series.close_ts[ex_i_1])
    exit_idx_1 = ex_i_1
    for j in range(t_idx + 1, end_idx + 1):
        k_rel = j - t_idx
        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        out_c, fill_r, sb_inc = _arbitrate_bar_touch_order(
            bar_open_ts=bo,
            bar_close_ts=bc,
            bar_open=float(series.open[j]),
            bar_high=float(series.high[j]),
            bar_low=float(series.low[j]),
            entry_px=entry_px,
            r_struct=r_struct,
            sgn=sgn,
            sl_r=sl_r,
            tp_r=tp_1lot,
            sub_series=sub_series,
            sub_covers_bar=_sub_cov(bo, bc),
            sub_profile=sub_profile,
        )
        if sb_inc:
            any_sb_inc = True
        if out_c == "sl":
            raw_1lot, exit_ts_1, exit_idx_1 = _resolve_sl_defer(j, fill_r, sl_r)
            break
        if out_c == "tp":
            raw_1lot = float(fill_r)
            exit_ts_1 = bc
            exit_idx_1 = j
            break
        if scratch_decision_k is not None and k_rel == int(scratch_decision_k):
            raw_1lot, exit_ts_1, exit_idx_1 = _next_open_exit(j)
            break

    hold_b_2 = max(1, int(exit_idx_2 - t_idx))
    hold_b_1 = max(1, int(exit_idx_1 - t_idx))
    return SimulatedExitResult(
        regime_id=regime_spec.regime_id,
        was_downgraded=bool(was_downgraded),
        triggered_scratch=trig_scratch,
        scratch_k=used_k,
        exit_reason=reason_2,
        hold_bars=hold_b_2,
        exit_ts=exit_ts_2,
        net_1t_2lot=float(raw_2lot - c1_r),
        net_2t_2lot=float(raw_2lot - c2_r),
        net_1t_1lot=float(raw_1lot - c1_r),
        net_2t_1lot=float(raw_1lot - c2_r),
        subbar_incomplete=any_sb_inc,
        hold_bars_1lot=hold_b_1,
        exit_ts_1lot=exit_ts_1,
        exit_bar_idx=exit_idx_2,
        exit_bar_idx_1lot=exit_idx_1,
        breakeven_ts=be_ts_val,
        breakeven_bar_idx=be_bar_val,
        wave_extreme_px=wave_ext_px,
        runner_first_half_exited=(be_ts_val is not None),
        runner_stop_r=float(runner_sl),
    )


# =============================================================================
# Section 5.3: Wave-Relay Re-entry State Machine (`WaveRelayEngine`)
# =============================================================================

def upgrade_ma_ladder(fms: Sequence[int]) -> tuple[int, int, int]:
    """Scale-up MA gear for next wave-relay leg: (5,10,20)->(10,20,35)->(20,35,50)."""
    t = (int(fms[0]), int(fms[1]), int(fms[2]))
    if t == (5, 10, 20):
        return (10, 20, 35)
    if t == (10, 20, 35):
        return (20, 35, 50)
    return (20, 35, 50)


@dataclass
class WaveRelayWatchState:
    """Active `RELAY_WATCH` window for one `(symbol, direction)` after a profitable wave exit."""

    symbol: str
    direction: int
    source_regime_id: str
    prev_ladder: tuple[int, int, int]
    next_ladder: tuple[int, int, int]
    watch_start_idx: int
    watch_expire_idx: int
    prev_exit_ts: int
    wave_extreme_px: float
    leg_index: int  # 1 = after initial wave; next trigger opens leg 2 (max 3)
    max_relay_legs: int
    has_active_runner: bool
    runner_first_half_exited: bool
    runner_stop_r: float
    cost_2t_r: float
    active_base_risk_u: float  # 0.0 when flat or runner stop >= 0.0R + 2t


@dataclass(frozen=True)
class WaveRelayTrigger:
    symbol: str
    direction: int
    bar_idx: int
    decision_close_ts: int
    next_ladder: tuple[int, int, int]
    leg_index: int
    r_struct_relay: float
    relay_risk_u: float
    total_symbol_net_risk_u: float
    k_trigger_quality: float


class WaveRelayEngine:
    """Strictly causal Wave-Relay re-entry engine enforcing `same_symbol_net_risk_u <= 1.0u` (`UT-61-08`).

    - Regime I: `allow_relay=False` (never activates watch).
    - Regime II: requires 100% flat exit confirmation (`t_exit < t_reentry` and `active_base_risk_u == 0.0`).
    - Regime III: permits relay ONLY after first 50% leg took profit AND runner stop reached
      `>= 0.0R + cost_2t_r` (so naked base risk `== 0.0u`); total net risk strictly `<= 1.0u`.
    - Maximum `max_relay_legs = 3` per trend wave.
    """

    def __init__(self, registry: RegimeRegistry | None = None) -> None:
        self.registry = REGIME_REGISTRY if registry is None else registry
        self._watches: dict[tuple[str, int], WaveRelayWatchState] = {}

    def get_watch(self, symbol: str, direction: int) -> WaveRelayWatchState | None:
        return self._watches.get((str(symbol), int(direction)))

    def clear_watch(self, symbol: str, direction: int) -> None:
        self._watches.pop((str(symbol), int(direction)), None)

    def activate_watch(
        self,
        *,
        symbol: str,
        direction: int,
        regime_id: str,
        prev_ladder: tuple[int, int, int],
        exit_bar_idx: int,
        exit_ts: int,
        realized_r: float,
        wave_extreme_px: float,
        leg_index: int = 1,
        has_active_runner: bool = False,
        runner_first_half_exited: bool = False,
        runner_stop_r: float = -1.0,
        cost_2t_r: float = 0.04,
    ) -> WaveRelayWatchState | None:
        """Activate `RELAY_WATCH` upon profitable wave harvest (`R_realized >= min_realized_r`)."""
        spec = self.registry.get(regime_id)
        rp = spec.relay_policy
        if not rp.allow_relay:
            return None
        if int(leg_index) >= int(rp.max_relay_legs):
            return None
        if float(realized_r) < float(rp.min_realized_r) - 1e-12:
            return None

        # Compute naked base capital risk:
        #   - Flat (no runner): 0.0u
        #   - Active runner whose stop >= 0.0R + cost_2t_r AND first half exited: 0.0u
        #   - Active runner still exposed below breakeven: residual risk > 0.0u (blocks relay!)
        if not has_active_runner:
            base_risk_u = 0.0
        elif runner_first_half_exited and float(runner_stop_r) >= float(cost_2t_r) - 1e-12:
            base_risk_u = 0.0
        else:
            base_risk_u = max(0.5, 0.5 * max(0.0, float(cost_2t_r) - float(runner_stop_r)))

        next_lad = upgrade_ma_ladder(prev_ladder)
        w_bars = max(3, int(round(float(rp.watch_slow_mult) * int(prev_ladder[2]))))
        ws = WaveRelayWatchState(
            symbol=str(symbol),
            direction=int(direction),
            source_regime_id=regime_id,
            prev_ladder=(int(prev_ladder[0]), int(prev_ladder[1]), int(prev_ladder[2])),
            next_ladder=next_lad,
            watch_start_idx=int(exit_bar_idx),
            watch_expire_idx=int(exit_bar_idx) + w_bars,
            prev_exit_ts=int(exit_ts),
            wave_extreme_px=float(wave_extreme_px),
            leg_index=int(leg_index),
            max_relay_legs=int(rp.max_relay_legs),
            has_active_runner=bool(has_active_runner),
            runner_first_half_exited=bool(runner_first_half_exited),
            runner_stop_r=float(runner_stop_r),
            cost_2t_r=float(cost_2t_r),
            active_base_risk_u=float(base_risk_u),
        )
        self._watches[(str(symbol), int(direction))] = ws
        return ws

    def check_reentry_at_bar(
        self,
        series: OHLCVSeries,
        bar_idx: int,
        symbol: str,
        direction: int,
        *,
        atr14_arr: np.ndarray,
        ma_cache: Mapping[int, np.ndarray] | None = None,
        entry_prob: float = 1.0,
        min_entry_prob: float = 0.0,
        requested_relay_u: float = 1.0,
        current_bar_ts: int | None = None,
    ) -> WaveRelayTrigger | None:
        """Evaluate the 3 pure-OHLC causal Wave-Relay conditions + zero-risk-stacking lock at `bar_idx`."""
        key = (str(symbol), int(direction))
        ws = self._watches.get(key)
        if ws is None:
            return None

        t = int(bar_idx)
        if t > ws.watch_expire_idx:
            self._watches.pop(key, None)
            return None
        if t < ws.watch_start_idx + 2:
            # Condition 1a: at least >= 2 bars of pullback/digestion after prior wave exit
            return None

        bar_close_ts = int(series.close_ts[t]) if current_bar_ts is None else int(current_bar_ts)

        # Hard Zero-Overlap Risk Lock (Section 2.3 & UT-61-08):
        if not ws.has_active_runner:
            # Regime II: strict t_exit < t_reentry (entry fills at bar t+1 open > prev_exit_ts)
            next_open_ts = int(series.open_ts[t + 1]) if (t + 1) < series.n else bar_close_ts
            if next_open_ts <= ws.prev_exit_ts:
                return None
        else:
            # Regime III: first 50% must be exited AND runner stop >= 0.0R + 2t -> active_base_risk_u == 0.0
            if (not ws.runner_first_half_exited) or (ws.runner_stop_r < ws.cost_2t_r - 1e-12) or (ws.active_base_risk_u > 1e-12):
                return None

        if float(entry_prob) < float(min_entry_prob) - 1e-12:
            return None

        f_p, m_p, s_p = ws.next_ladder
        if t < s_p + 2 or t >= series.n:
            return None

        def _get_ma(period: int) -> np.ndarray:
            if ma_cache is not None and period in ma_cache:
                return ma_cache[period]
            return _compute_sma_causal(series.close[: t + 1], period)

        mf = _get_ma(f_p)
        mm = _get_ma(m_p)
        ms = _get_ma(s_p)

        a_t = max(float(atr14_arr[t]), 1e-12)
        d = float(direction)
        cl = float(series.close[t])
        op = float(series.open[t])
        hi = float(series.high[t])
        lo = float(series.low[t])

        if not (np.isfinite(mf[t]) and np.isfinite(mf[t - 1]) and np.isfinite(mm[t]) and np.isfinite(mm[t - 1]) and np.isfinite(ms[t])):
            return None

        # Condition 1: Spatial digestion (no chasing overheated extension; >= 2 bars pullback since watch_start)
        ext_to_mm = d * (cl - float(mm[t])) / a_t
        if ext_to_mm > 1.2 + 1e-12:
            return None
        # Verify genuine pullback/consolidation relative to wave_extreme_px
        pb_slice_lo = ws.watch_start_idx
        if direction == 1:
            dip_px = float(np.min(series.low[pb_slice_lo : t + 1]))
            pulled_back = dip_px < ws.wave_extreme_px - 0.1 * a_t
        else:
            dip_px = float(np.max(series.high[pb_slice_lo : t + 1]))
            pulled_back = dip_px > ws.wave_extreme_px + 0.1 * a_t
        if not pulled_back:
            return None

        # Condition 2: Upgraded mid/slow skeleton intact & dip stays above M_s' - 0.5 ATR
        if d * (float(mm[t]) - float(ms[t])) <= 0.0:
            return None
        if d * (float(mm[t]) - float(mm[t - 1])) <= 0.0:
            return None
        if d * (dip_px - float(ms[t])) < -0.5 * a_t - 1e-12:
            return None

        # Condition 3: Upgraded fast MA inflection + directional confirmation candle (`k_trigger_quality > 0`)
        if d * (float(mf[t]) - float(mf[t - 1])) <= 0.0:
            return None
        lo_inf = max(1, t - 5)
        had_non_pos = any(d * (float(mf[j]) - float(mf[j - 1])) <= 1e-12 * a_t for j in range(lo_inf, t))
        if not had_non_pos:
            return None

        bar_rng = max(hi - lo, 1e-12 * a_t)
        body_dir = d * (cl - op) / bar_rng
        close_loc = ((cl - lo) / bar_rng) if direction == 1 else ((hi - cl) / bar_rng)
        k_qual = float(0.6 * body_dir + 0.4 * (2.0 * close_loc - 1.0))
        if k_qual <= 0.0:
            return None

        # Tight structural stop R_0_relay from pullback dip
        tick = max(float(series.cost_spec.tick), 1e-12)
        struct_dist = (cl - dip_px + tick) if direction == 1 else (dip_px - cl + tick)
        r_relay = max(struct_dist, 0.5 * a_t, 10.0 * tick)

        # Enforce hard net risk cap `<= 1.0u`
        max_avail_u = max(0.0, 1.0 - ws.active_base_risk_u)
        relay_u = min(float(requested_relay_u), max_avail_u)
        if relay_u <= 1e-9:
            return None
        total_u = ws.active_base_risk_u + relay_u
        if total_u > 1.0 + 1e-9:
            raise AssertionError(f"WaveRelay risk stacking violation: total_u={total_u} > 1.0")

        # Consume watch upon trigger (new leg can re-activate another watch when it exits profitably)
        self._watches.pop(key, None)
        return WaveRelayTrigger(
            symbol=ws.symbol,
            direction=ws.direction,
            bar_idx=t,
            decision_close_ts=bar_close_ts,
            next_ladder=ws.next_ladder,
            leg_index=ws.leg_index + 1,
            r_struct_relay=float(r_relay),
            relay_risk_u=float(relay_u),
            total_symbol_net_risk_u=float(total_u),
            k_trigger_quality=k_qual,
        )
