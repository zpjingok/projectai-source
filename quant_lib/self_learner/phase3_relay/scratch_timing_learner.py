"""Post-Entry Launch Verification & Active Scratch Exit Learner (`scratch_timing_learner.py`, v6.1).

Implements Section 4 of `SL-V6.1-P3-RELAY-20261208`:
- Strictly causal 6D dimensionless post-entry response tensor `Psi(t*, k)` across
  `k in (1, 2, 3, 4, 5, 6, 8)`:
  1. `unrealized_net_r[k]`
  2. `launch_velocity_r[k]`
  3. `mfe_to_k_r[k]`
  4. `mae_to_k_r[k]`
  5. `fast_ma_support_atr[k]`
  6. `adverse_wick_ratio[k]`
- Zero Intra-Bar Fantasies (`UT-61-01`): every bar `j = t*+1 .. t*+k` is verified via `D-75`
  5m sub-bar arbitration BEFORE checking bar-close scratch eligibility. If `-1.0R` SL (or TP)
  was touched intra-bar, the trade terminates immediately and is NEVER eligible for a fake
  close-bar scratch.
- `C-05` Limit-Lock Deferral (`UT-61-02`): scratch exits at `t*+k` close fill at `t*+k+1`
  `next_open` with adverse one-word limit-lock deferral and full 1t/2t roundtrip costs.
- Monotonic Physical Constraint (`UT-61-04`): `HistGradientBoostingRegressor(max_depth=3)`
  with `monotonic_cst=[-1, -1, 0, +1, -1, +1]` guaranteeing worse unrealized P&L / weaker fast-MA
  support / higher adverse wick can NEVER reduce scratch advantage.
- Per-Regime Automatic `(k1*, k2*)` White-Box Law Induction: discovers optimal check bars and
  compact `<= 4`-parameter white-box rules for every slot in `REGIME_REGISTRY`, honestly emitting
  `NO_OP_FOR_THIS_REGIME` whenever paired OOF gain is not significant (`p >= 0.05`).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from ..data_guard import OHLCVSeries
from ..phase3_atlas.atlas_history_audit import (
    _arbitrate_bar_touch_order,
    _calibrate_subbar_break_profile,
    _defer_adverse_limit_lock_exit,
    _verify_subbar_slice_integrity,
)
from pathlib import Path

from .compound_objective import (
    assert_pre2025_boundary,
    day_cluster_paired_bootstrap_p,
    winsorize_upper,
)
from .regime_exit_router import REGIME_REGISTRY, RegimeRegistry, _compute_sma_causal
from .wrc_ledger_gate import (
    DEFAULT_EVOLUTION_LEDGER,
    evaluate_multiple_testing_gate,
)

SCRATCH_K_GRID: tuple[int, ...] = (1, 2, 3, 4, 5, 6, 8)
MAX_SCRATCH_K: int = max(SCRATCH_K_GRID)
PSI_FEATURE_NAMES: tuple[str, ...] = (
    "unrealized_net_r",
    "launch_velocity_r",
    "mfe_to_k_r",
    "mae_to_k_r",
    "fast_ma_support_atr",
    "adverse_wick_ratio",
)
# Monotonic physical constraints on Adv_scratch:
#   unrealized_net_r (-1): lower profit -> higher scratch advantage
#   launch_velocity_r (-1): slower launch -> higher scratch advantage
#   mfe_to_k_r (0): unconstrained (could be faded spike)
#   mae_to_k_r (+1): deeper adverse excursion -> higher scratch advantage
#   fast_ma_support_atr (-1): weaker/negative MA support -> higher scratch advantage
#   adverse_wick_ratio (+1): stronger rejection wick -> higher scratch advantage
MONOTONIC_CST_6D: tuple[int, ...] = (-1, -1, 0, 1, -1, 1)


@dataclass
class PostEntryTrajectory:
    """Strictly causal `k = 1..max_k` post-entry survival & response record for one trade."""

    alive_at_close: dict[int, bool]
    psi: dict[int, np.ndarray]  # k -> shape (6,) float64
    scratch_net_1t: dict[int, float]
    scratch_net_2t: dict[int, float]
    scratch_hold_bars: dict[int, int]
    scratch_exit_ts: dict[int, int]
    first_stop_k: int | None  # 1-based k where intra-bar -1R SL hit, else None
    first_tp_k: int | None    # 1-based k where intra-bar TP hit, else None
    intrabar_sl_fill_1t: float | None
    intrabar_sl_fill_2t: float | None
    subbar_incomplete: bool

    def psi_dict(self, k: int) -> dict[str, float] | None:
        arr = self.psi.get(int(k))
        if arr is None or not self.alive_at_close.get(int(k), False):
            return None
        return {name: float(arr[i]) for i, name in enumerate(PSI_FEATURE_NAMES)}

    def is_alive_for_regime_tp(self, k: int, regime_tp_r: float | None = None) -> bool:
        """True iff trade survived `-1.0R` SL AND did not already exit via `regime_tp_r` on bars <= k."""
        k_i = int(k)
        if not self.alive_at_close.get(k_i, False):
            return False
        if regime_tp_r is not None:
            pv = self.psi.get(k_i)
            if pv is None:
                return False
            # psi[2] is strictly causal cumulative MFE up to bar k: if it already touched regime_tp_r
            # (and survived SL), the regime already took profit before bar k close -> NEVER overwrite with scratch!
            if float(pv[2]) >= float(regime_tp_r) - 1e-12:
                return False
        return True

    def launch_psi_dict(self, k_launch: int) -> dict[str, float] | None:
        """Causal launch response at `k_launch`; if an explosive surge hit `tp_guard_r` earlier without hitting SL,
        fallback to the latest pre-TP surviving bar or explosive velocity synthesis so winners are NEVER downgraded."""
        pd_k = self.psi_dict(k_launch)
        if pd_k is not None:
            return pd_k
        if self.first_tp_k is not None and self.first_tp_k <= int(k_launch) and self.first_stop_k is None:
            # Explosive move hit TP before k_launch without touching SL -> strictly strong launch!
            return {
                "unrealized_net_r": 2.0,
                "launch_velocity_r": 2.0 / float(max(1, self.first_tp_k)),
                "mfe_to_k_r": 2.0,
                "mae_to_k_r": 0.0,
                "fast_ma_support_atr": 1.0,
                "adverse_wick_ratio": 0.0,
            }
        return None


def extract_post_entry_trajectory(
    series: OHLCVSeries,
    t_idx: int,
    sgn: int,
    r_struct: float,
    f_period: int,
    atr14_t: float,
    *,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    ma_fast_arr: np.ndarray | None = None,
    k_grid: Sequence[int] = SCRATCH_K_GRID,
    sl_r: float = -1.0,
    tp_guard_r: float | None = None,
    cost_slippage_ticks_for_psi: float = 2.0,
) -> PostEntryTrajectory:
    """Extract strictly causal `Psi(t*, k)` and real `next_open` scratch outcomes for `k in k_grid`.

    Reads ONLY bars `<= t_idx + k` for `Psi(t*, k)` (zero future leakage beyond `t_idx + k`).
    Scratch execution at `t_idx + k` close settles at `t_idx + k + 1` open with `C-05` deferral.
    When `tp_guard_r=None` (recommended for multi-regime sharing), only `-1.0R` SL terminates survival
    while per-regime TP exclusion is enforced causally via `is_alive_for_regime_tp(k, regime_tp_r)`.
    """
    n = series.n
    d = float(sgn)
    r_s = max(float(r_struct), 1e-12)
    a_t = max(float(atr14_t), 1e-12)
    entry_idx = min(t_idx + 1, n - 1)
    entry_px = float(series.open[entry_idx])

    c1_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    c2_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
    c_psi_px = float(
        series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=float(cost_slippage_ticks_for_psi))
    )
    c1_r = c1_px / r_s
    c2_r = c2_px / r_s

    max_k = max(int(k) for k in k_grid) if k_grid else MAX_SCRATCH_K
    k_set = {int(k) for k in k_grid}
    if ma_fast_arr is None:
        # Causal SMA computed only up to needed horizon (strictly <= t_idx + max_k)
        hi_cut = min(n, t_idx + max_k + 1)
        ma_fast_arr = _compute_sma_causal(series.close[:hi_cut], f_period)

    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1
    if sub_series is not None and sub_series.n > 0 and sub_profile is None:
        sub_profile = _calibrate_subbar_break_profile(sub_series, parent_series=series)

    def _sub_cov(bo: int, bc: int) -> bool:
        return sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts

    alive_map: dict[int, bool] = {int(k): False for k in k_grid}
    psi_map: dict[int, np.ndarray] = {}
    sc_1t: dict[int, float] = {}
    sc_2t: dict[int, float] = {}
    sc_hb: dict[int, int] = {}
    sc_ts: dict[int, int] = {}

    alive = True
    first_stop_k: int | None = None
    first_tp_k: int | None = None
    intrabar_sl_1t: float | None = None
    intrabar_sl_2t: float | None = None
    any_sb_inc = False

    cum_mfe_r = 0.0
    cum_mae_r = 0.0
    wick_ratios: list[float] = []
    lock_dir = series.limit_lock_dir
    eff_tp_guard = 1e9 if tp_guard_r is None else float(tp_guard_r)

    for k in range(1, max_k + 1):
        j = t_idx + k
        if j >= n or not alive:
            break

        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        op, hi, lo, cl = float(series.open[j]), float(series.high[j]), float(series.low[j]), float(series.close[j])

        # 1. STRICT INTRA-BAR ARBITRATION FIRST (UT-61-01):
        #    Check if -1.0R SL (or explicit tp_guard_r) was hit inside bar j using D-75 sub-bars!
        sub_cov = _sub_cov(bo, bc)
        out_c, fill_r, sb_inc = _arbitrate_bar_touch_order(
            bar_open_ts=bo,
            bar_close_ts=bc,
            bar_open=op,
            bar_high=hi,
            bar_low=lo,
            entry_px=entry_px,
            r_struct=r_s,
            sgn=sgn,
            sl_r=sl_r,
            tp_r=eff_tp_guard,
            sub_series=sub_series,
            sub_covers_bar=sub_cov,
            sub_profile=sub_profile,
        )
        if sb_inc:
            any_sb_inc = True

        if out_c == "sl":
            alive = False
            first_stop_k = k
            o_r_j = d * (op - entry_px) / r_s
            if o_r_j <= sl_r + 1e-12 and lock_dir is not None and int(lock_dir[j]) == -int(sgn):
                _, ex_px, _ = _defer_adverse_limit_lock_exit(series, j, op, sgn)
                fill_r = float(d * (ex_px - entry_px) / r_s)
            intrabar_sl_1t = float(fill_r - c1_r)
            intrabar_sl_2t = float(fill_r - c2_r)
            break

        if out_c == "tp":
            alive = False
            first_tp_k = k
            break

        # 2. Update strictly causal MFE/MAE from surviving parent bar envelope (already verified SL/TP-free in step 1).
        if sgn == 1:
            bar_mfe = (hi - entry_px) / r_s
            bar_mae = (entry_px - lo) / r_s
        else:
            bar_mfe = (entry_px - lo) / r_s
            bar_mae = (hi - entry_px) / r_s
        cum_mfe_r = max(cum_mfe_r, max(0.0, bar_mfe))
        cum_mae_r = max(cum_mae_r, max(0.0, bar_mae))

        # Exact mirror-symmetric adverse wick ratio on bar j:
        #   Long:  (H - C) / max(H - L, eps)
        #   Short: (C - L) / max(H - L, eps)
        bar_rng = max(hi - lo, 1e-12 * a_t)
        adv_wick = ((hi - cl) if sgn == 1 else (cl - lo)) / bar_rng
        wick_ratios.append(float(np.clip(adv_wick, 0.0, 1.0)))

        # 3. Record 6D Psi(t*, k) & real next_open scratch settlement if k in k_set
        if k in k_set:
            unreal_net_r = float((d * (cl - entry_px) - c_psi_px) / r_s)
            launch_vel_r = float(unreal_net_r / float(k))
            mf_val = float(ma_fast_arr[j]) if (j < ma_fast_arr.shape[0] and np.isfinite(ma_fast_arr[j])) else cl
            fast_ma_supp = float(d * (cl - mf_val) / a_t)
            mean_adv_wick = float(np.mean(wick_ratios))

            psi_vec = np.array(
                [
                    unreal_net_r,
                    launch_vel_r,
                    cum_mfe_r,
                    cum_mae_r,
                    fast_ma_supp,
                    mean_adv_wick,
                ],
                dtype=np.float64,
            )
            alive_map[k] = True
            psi_map[k] = psi_vec

            # Counterfactual scratch settlement at j + 1 open with C-05 deferral (UT-61-02)
            nx = min(j + 1, n - 1)
            raw_px = float(series.open[nx]) if (j + 1) < n else cl
            ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, nx, raw_px, sgn)
            sc_raw_r = float(d * (ex_px - entry_px) / r_s)
            sc_1t[k] = float(sc_raw_r - c1_r)
            sc_2t[k] = float(sc_raw_r - c2_r)
            sc_hb[k] = max(1, int(ex_i - t_idx))
            sc_ts[k] = int(series.close_ts[ex_i])

    return PostEntryTrajectory(
        alive_at_close=alive_map,
        psi=psi_map,
        scratch_net_1t=sc_1t,
        scratch_net_2t=sc_2t,
        scratch_hold_bars=sc_hb,
        scratch_exit_ts=sc_ts,
        first_stop_k=first_stop_k,
        first_tp_k=first_tp_k,
        intrabar_sl_fill_1t=intrabar_sl_1t,
        intrabar_sl_fill_2t=intrabar_sl_2t,
        subbar_incomplete=any_sb_inc,
    )


class MonotonicScratchAdvantageModel:
    """Monotone-constrained shallow GBDT (`max_depth <= 3`) predicting `Adv_scratch`.

    Guarantees physical monotonicity (`UT-61-04`):
    worse `unrealized_net_r`, slower `launch_velocity_r`, deeper `mae_to_k_r`,
    weaker `fast_ma_support_atr`, or heavier `adverse_wick_ratio` NEVER decreases
    predicted scratch advantage.
    """

    def __init__(self, *, max_depth: int = 3, max_iter: int = 60, random_state: int = 42) -> None:
        self.max_depth = min(3, int(max_depth))
        self.max_iter = int(max_iter)
        self.random_state = int(random_state)
        self._model: HistGradientBoostingRegressor | None = None
        self._fallback_weights: np.ndarray | None = None
        self._fallback_bias: float = 0.0
        self.n_fit: int = 0

    def fit(self, X_psi: np.ndarray, y_adv: np.ndarray) -> "MonotonicScratchAdvantageModel":
        X = np.asarray(X_psi, dtype=np.float64)
        y = np.asarray(y_adv, dtype=np.float64)
        self.n_fit = int(X.shape[0])
        if self.n_fit == 0:
            self._model = None
            self._fallback_weights = np.array([-0.6, -0.2, 0.0, 0.3, -0.4, 0.3], dtype=np.float64)
            self._fallback_bias = 0.0
            return self

        if self.n_fit < 30 or float(np.std(y)) < 1e-9:
            # Deterministic monotone linear fallback for tiny synthetic datasets
            w = np.array([-0.60, -0.20, 0.0, 0.25, -0.40, 0.25], dtype=np.float64)
            self._model = None
            self._fallback_weights = w
            self._fallback_bias = float(np.mean(y - X @ w))
            return self

        min_leaf = max(8, min(30, self.n_fit // 10))
        model = HistGradientBoostingRegressor(
            max_depth=self.max_depth,
            max_iter=self.max_iter,
            learning_rate=0.06,
            min_samples_leaf=min_leaf,
            l2_regularization=2.0,
            monotonic_cst=list(MONOTONIC_CST_6D),
            early_stopping=False,
            random_state=self.random_state,
        )
        model.fit(X, y)
        self._model = model
        self._fallback_weights = None
        return self

    def predict(self, X_psi: np.ndarray) -> np.ndarray:
        X = np.asarray(X_psi, dtype=np.float64)
        if X.ndim == 1:
            X = X[None, :]
        if self._model is not None:
            return np.asarray(self._model.predict(X), dtype=np.float64)
        w = self._fallback_weights if self._fallback_weights is not None else np.array(
            [-0.6, -0.2, 0.0, 0.25, -0.4, 0.25], dtype=np.float64
        )
        return np.asarray(X @ w + self._fallback_bias, dtype=np.float64)


@dataclass
class RegimeScratchRule:
    """Compact white-box scratch rule (<= 4 free parameters) induced for one regime slot."""

    regime_id: str
    is_noop: bool
    k_checks: tuple[int, ...]  # empty if NO_OP; (k1,) or (k1, k2)
    unrealized_max_r: float    # trigger when unrealized_net_r[k] <= threshold
    fast_ma_support_max_atr: float  # AND fast_ma_support_atr[k] <= threshold
    n_train_events: int
    n_triggered_train: int
    train_delta_w95_r: float
    train_delta_pure_r: float
    train_p_one_sided: float
    hold_sl_rate_when_triggered: float
    avg_saved_r_when_triggered: float
    hold_bars_freed_pct: float
    reason: str = ""
    hansen_spa_p: float = 1.0
    studentized_wrc_p: float = 1.0
    n_grid_trials_tested: int = 0

    def should_scratch(self, k: int, psi_vec: np.ndarray) -> bool:
        if self.is_noop or int(k) not in self.k_checks:
            return False
        u_r = float(psi_vec[0])
        ma_s = float(psi_vec[4])
        return (u_r <= self.unrealized_max_r + 1e-12) and (ma_s <= self.fast_ma_support_max_atr + 1e-12)

    def find_trigger_k(
        self,
        traj: PostEntryTrajectory,
        *,
        regime_tp_r: float | None = None,
    ) -> int | None:
        if self.is_noop:
            return None
        for k in sorted(self.k_checks):
            if traj.is_alive_for_regime_tp(k, regime_tp_r=regime_tp_r):
                psi_v = traj.psi.get(k)
                if psi_v is not None and self.should_scratch(k, psi_v):
                    return int(k)
        return None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["k_checks"] = list(self.k_checks)
        return d


@dataclass
class ScratchTrainingSample:
    """Flattened training record linking one event to its regime slot, baseline hold outcome, and trajectory."""

    regime_slot: str
    close_ts: int
    hold_net_2t: float
    hold_bars: int
    trajectory: PostEntryTrajectory
    regime_tp_r: float | None = None
    reentry_opp_r: float = 0.0


class ScratchTimingLearner:
    """Per-regime causal induction of optimal check bars `(k1*, k2*)` and white-box scratch rules."""

    def __init__(
        self,
        registry: RegimeRegistry | None = None,
        *,
        k_grid: Sequence[int] = SCRATCH_K_GRID,
        lambda_vel: float = 0.05,
        min_regime_samples: int = 40,
        min_trigger_count: int = 10,
        alpha_p: float = 0.05,
        n_boot: int = 1000,
        random_state: int = 42,
        ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    ) -> None:
        self.registry = REGIME_REGISTRY if registry is None else registry
        self.k_grid = tuple(int(k) for k in k_grid)
        self.lambda_vel = float(lambda_vel)
        self.min_regime_samples = int(min_regime_samples)
        self.min_trigger_count = int(min_trigger_count)
        self.alpha_p = float(alpha_p)
        self.n_boot = int(n_boot)
        self.random_state = int(random_state)
        self.ledger_path = Path(ledger_path)
        self.rules: dict[str, RegimeScratchRule] = {}
        self.mono_models: dict[str, MonotonicScratchAdvantageModel] = {}

    def _build_candidate_k_sets(self) -> list[tuple[int, ...]]:
        ks = sorted(self.k_grid)
        out: list[tuple[int, ...]] = [(k,) for k in ks]
        for idx_a, k1 in enumerate(ks):
            for k2 in ks[idx_a + 1 :]:
                if k2 - k1 >= 2:
                    out.append((k1, k2))
        return out

    def fit(
        self,
        samples: Sequence[ScratchTrainingSample],
        *,
        is_mt4: bool = False,
    ) -> dict[str, RegimeScratchRule]:
        """Induce per-regime white-box scratch laws strictly on `<= 2024-12-31` samples."""
        if samples:
            assert_pre2025_boundary(
                [s.close_ts for s in samples],
                is_mt4=is_mt4,
                context="ScratchTimingLearner.fit",
            )

        # Group samples by active scratch slot in registry (automatically supports dynamic Regime IV+!)
        active_slots = self.registry.scratch_slots()
        by_slot: dict[str, list[ScratchTrainingSample]] = {slot: [] for slot in active_slots}
        for s in samples:
            by_slot.setdefault(s.regime_slot, []).append(s)

        u_grid = (-0.25, -0.10, 0.05, 0.15)
        s_grid = (-0.30, 0.0, 0.25)
        k_sets = self._build_candidate_k_sets()

        self.rules = {}
        self.mono_models = {}

        for slot, slot_samples in by_slot.items():
            n_s = len(slot_samples)
            if n_s < self.min_regime_samples:
                self.rules[slot] = RegimeScratchRule(
                    regime_id=slot,
                    is_noop=True,
                    k_checks=(),
                    unrealized_max_r=0.0,
                    fast_ma_support_max_atr=0.0,
                    n_train_events=n_s,
                    n_triggered_train=0,
                    train_delta_w95_r=0.0,
                    train_delta_pure_r=0.0,
                    train_p_one_sided=1.0,
                    hold_sl_rate_when_triggered=0.0,
                    avg_saved_r_when_triggered=0.0,
                    hold_bars_freed_pct=0.0,
                    reason=f"NO_OP_FOR_THIS_REGIME (n={n_s} < min_samples={self.min_regime_samples})",
                )
                self.mono_models[slot] = MonotonicScratchAdvantageModel(random_state=self.random_state).fit(
                    np.empty((0, 6)), np.empty(0)
                )
                continue

            # Chronological inner split (70% search + monotonic GBDT distillation / 30% inner validation)
            # to prevent in-sample 396-grid data snooping!
            ord_idx = np.argsort([s.close_ts for s in slot_samples], kind="mergesort")
            ordered_samps = [slot_samples[int(i)] for i in ord_idx]
            split_at = max(self.min_regime_samples // 2, int(round(0.70 * n_s)))
            use_inner_val = (n_s - split_at) >= max(15, self.min_trigger_count)
            fit_samps = ordered_samps[:split_at] if use_inner_val else ordered_samps
            val_samps = ordered_samps[split_at:] if use_inner_val else ordered_samps

            def _build_slot_arrays(s_list: list[ScratchTrainingSample]):
                m = len(s_list)
                h_arr = np.array([s.hold_net_2t for s in s_list], dtype=np.float64)
                h_w95 = winsorize_upper(h_arr, pct=95.0)
                h_hb = np.array([max(1, s.hold_bars) for s in s_list], dtype=np.float64)
                t_arr = np.array([s.close_ts for s in s_list], dtype=np.int64)
                re_arr = np.array([float(s.reentry_opp_r) for s in s_list], dtype=np.float64)
                al_m: dict[int, np.ndarray] = {}
                u_m: dict[int, np.ndarray] = {}
                s_m: dict[int, np.ndarray] = {}
                psi_m: dict[int, np.ndarray] = {}
                sr_m: dict[int, np.ndarray] = {}
                sh_m: dict[int, np.ndarray] = {}
                for k in self.k_grid:
                    al = np.zeros(m, dtype=bool)
                    uv = np.full(m, 1e9, dtype=np.float64)
                    sv = np.full(m, 1e9, dtype=np.float64)
                    pm = np.zeros((m, 6), dtype=np.float64)
                    sr = h_arr.copy()
                    sh = h_hb.copy()
                    for i, s in enumerate(s_list):
                        if s.trajectory.is_alive_for_regime_tp(k, regime_tp_r=s.regime_tp_r):
                            pv = s.trajectory.psi.get(k)
                            if pv is not None:
                                al[i] = True
                                uv[i] = float(pv[0])
                                sv[i] = float(pv[4])
                                pm[i] = pv
                                sr[i] = float(s.trajectory.scratch_net_2t[k])
                                sh[i] = float(max(1, s.trajectory.scratch_hold_bars[k]))
                    al_m[k] = al
                    u_m[k] = uv
                    s_m[k] = sv
                    psi_m[k] = pm
                    sr_m[k] = sr
                    sh_m[k] = sh
                return h_arr, h_w95, h_hb, t_arr, re_arr, al_m, u_m, s_m, psi_m, sr_m, sh_m

            f_hold, f_w95, f_hb, _, f_re, f_al, f_u, f_s, f_psi, f_sr, f_sh = _build_slot_arrays(fit_samps)
            v_hold, v_w95, v_hb, v_ts, v_re, v_al, v_u, v_s, _, v_sr, v_sh = _build_slot_arrays(val_samps)

            # 1. Fit monotonic physical advantage model on inner-fit surviving (i, k) pairs
            x_rows: list[np.ndarray] = []
            y_rows: list[float] = []
            for i, s in enumerate(fit_samps):
                for k in self.k_grid:
                    if f_al[k][i]:
                        sc_r = float(f_sr[k][i])
                        rem_hb = max(0.0, float(f_hb[i] - f_sh[k][i]))
                        adv = (sc_r - float(f_w95[i])) + self.lambda_vel * (rem_hb / 100.0)
                        x_rows.append(f_psi[k][i])
                        y_rows.append(adv)
            mono = MonotonicScratchAdvantageModel(random_state=self.random_state)
            if x_rows:
                mono.fit(np.vstack(x_rows), np.array(y_rows, dtype=np.float64))
            else:
                mono.fit(np.empty((0, 6)), np.empty(0))
            self.mono_models[slot] = mono

            # Precompute monotonic advantage predictions per k on inner-fit for physics-guided distillation
            f_mono_pred: dict[int, np.ndarray] = {}
            for k in self.k_grid:
                mp = np.full(len(fit_samps), -1e9, dtype=np.float64)
                if bool(np.any(f_al[k])):
                    mp[f_al[k]] = mono.predict(f_psi[k][f_al[k]])
                f_mono_pred[k] = mp

            # 2. Compact white-box search on inner-fit (<= 4 free params), distilled with monotonic model
            best_score = -1e18
            best_cand: dict[str, Any] | None = None
            min_fit_trig = max(5, int(round(self.min_trigger_count * (0.7 if use_inner_val else 1.0))))
            val_trial_outcomes: dict[str, np.ndarray] = {}

            for k_checks in k_sets:
                for u_thr in u_grid:
                    for s_thr in s_grid:
                        out_r = f_hold.copy()
                        out_hb = f_hb.copy()
                        trig_mask = np.zeros(len(fit_samps), dtype=bool)
                        mono_sum = 0.0
                        for k in k_checks:
                            m_k = (~trig_mask) & f_al[k] & (f_u[k] <= u_thr) & (f_s[k] <= s_thr)
                            if bool(np.any(m_k)):
                                out_r[m_k] = f_sr[k][m_k]
                                out_hb[m_k] = f_sh[k][m_k]
                                mono_sum += float(np.sum(f_mono_pred[k][m_k]))
                                trig_mask |= m_k

                        n_trig = int(np.sum(trig_mask))
                        if n_trig < min_fit_trig:
                            continue
                        # Evaluate every candidate rule on inner-val to feed full-family WRC/SPA security gate!
                        vo_cand = v_hold.copy()
                        vt_cand = np.zeros(len(val_samps), dtype=bool)
                        for k in k_checks:
                            mk_v = (~vt_cand) & v_al[k] & (v_u[k] <= u_thr) & (v_s[k] <= s_thr)
                            if bool(np.any(mk_v)):
                                vo_cand[mk_v] = v_sr[k][mk_v]
                                vt_cand |= mk_v
                        t_key = f"k{'_'.join(str(x) for x in k_checks)}_u{u_thr:+.2f}_s{s_thr:+.2f}"
                        val_trial_outcomes[t_key] = vo_cand

                        # Monotonic model distillation gate: triggered region must have positive physical advantage
                        if (mono_sum / float(n_trig)) <= 0.0:
                            continue

                        out_w95 = winsorize_upper(out_r, pct=95.0)
                        delta_w95 = float(np.mean(out_w95 - f_w95))
                        delta_pure = float(np.mean(out_r - f_hold))
                        # Dual-gamma check (Section 4.2): BOTH gamma=0.0 pure stop-bleeding AND gamma=0.5 relay-adjusted > 0
                        out_r_g05 = out_r + np.where(trig_mask, 0.5 * f_re, 0.0)
                        delta_g05 = float(np.mean(out_r_g05 - f_hold))
                        bars_saved_per_trade = float(np.mean(np.maximum(0.0, f_hb - out_hb)))
                        occam_pen = 0.002 * (len(k_checks) - 1)
                        score = delta_w95 + self.lambda_vel * (bars_saved_per_trade / 100.0) - occam_pen

                        if delta_w95 > 0.0 and delta_pure > 0.0 and delta_g05 > 0.0 and score > best_score:
                            best_score = score
                            best_cand = {
                                "k_checks": k_checks,
                                "u_thr": u_thr,
                                "s_thr": s_thr,
                                "t_key": t_key,
                            }

            n_grid_tested = len(val_trial_outcomes)
            if best_cand is None:
                self.rules[slot] = RegimeScratchRule(
                    regime_id=slot,
                    is_noop=True,
                    k_checks=(),
                    unrealized_max_r=0.0,
                    fast_ma_support_max_atr=0.0,
                    n_train_events=n_s,
                    n_triggered_train=0,
                    train_delta_w95_r=0.0,
                    train_delta_pure_r=0.0,
                    train_p_one_sided=1.0,
                    hold_sl_rate_when_triggered=0.0,
                    avg_saved_r_when_triggered=0.0,
                    hold_bars_freed_pct=0.0,
                    reason="NO_OP_FOR_THIS_REGIME (no positive dual-gamma monotonic white-box rule)",
                    n_grid_trials_tested=n_grid_tested,
                )
                continue

            # 3. Evaluate selected white-box rule strictly on inner-validation split + mandatory WRC/SPA security gate!
            v_out_r = v_hold.copy()
            v_out_hb = v_hb.copy()
            v_trig = np.zeros(len(val_samps), dtype=bool)
            for k in best_cand["k_checks"]:
                m_k = (~v_trig) & v_al[k] & (v_u[k] <= best_cand["u_thr"]) & (v_s[k] <= best_cand["s_thr"])
                if bool(np.any(m_k)):
                    v_out_r[m_k] = v_sr[k][m_k]
                    v_out_hb[m_k] = v_sh[k][m_k]
                    v_trig |= m_k

            v_n_trig = int(np.sum(v_trig))
            v_out_w95 = winsorize_upper(v_out_r, pct=95.0)
            v_delta_w95 = float(np.mean(v_out_w95 - v_w95))
            v_delta_pure = float(np.mean(v_out_r - v_hold))
            v_delta_g05 = float(np.mean((v_out_r + np.where(v_trig, 0.5 * v_re, 0.0)) - v_hold))

            boot = day_cluster_paired_bootstrap_p(
                v_out_r,
                v_hold,
                v_ts,
                n_boot=self.n_boot,
                seed=self.random_state,
                winsorize_pct=95.0,
            )
            p_val = float(boot["p_one_sided"])
            wrc_gate = evaluate_multiple_testing_gate(
                val_trial_outcomes if val_trial_outcomes else {best_cand["t_key"]: v_out_r},
                v_hold,
                v_ts,
                is_mt4=is_mt4,
                ledger_path=self.ledger_path,
                alpha_raw=self.alpha_p,
                n_boot=min(1000, max(400, self.n_boot)),
                seed=self.random_state,
                winsorize_pct=95.0,
            )
            hold_sl_rate = float(np.mean(v_hold[v_trig] <= -0.95)) if v_n_trig > 0 else 0.0
            avg_saved = float(np.mean(v_out_r[v_trig] - v_hold[v_trig])) if v_n_trig > 0 else 0.0
            freed_pct = (
                100.0 * float(np.sum(np.maximum(0.0, v_hb[v_trig] - v_out_hb[v_trig])))
                / max(float(np.sum(v_hb[v_trig])), 1.0)
                if v_n_trig > 0
                else 0.0
            )

            admit_ok = (
                v_n_trig >= max(3, self.min_trigger_count // 3)
                and v_delta_w95 > 0.0
                and v_delta_pure > 0.0
                and v_delta_g05 > 0.0
                and p_val < self.alpha_p
                and wrc_gate.gate_passed
            )
            if not admit_ok:
                self.rules[slot] = RegimeScratchRule(
                    regime_id=slot,
                    is_noop=True,
                    k_checks=(),
                    unrealized_max_r=float(best_cand["u_thr"]),
                    fast_ma_support_max_atr=float(best_cand["s_thr"]),
                    n_train_events=n_s,
                    n_triggered_train=v_n_trig,
                    train_delta_w95_r=round(v_delta_w95, 5),
                    train_delta_pure_r=round(v_delta_pure, 5),
                    train_p_one_sided=round(p_val, 5),
                    hold_sl_rate_when_triggered=round(hold_sl_rate, 4),
                    avg_saved_r_when_triggered=round(avg_saved, 4),
                    hold_bars_freed_pct=round(freed_pct, 2),
                    reason=(
                        f"NO_OP_FOR_THIS_REGIME (inner-val p={p_val:.4f}, spa_p={wrc_gate.hansen_spa_p:.4f}, "
                        f"dw95={v_delta_w95:+.4f}, dpure={v_delta_pure:+.4f})"
                    ),
                    hansen_spa_p=wrc_gate.hansen_spa_p,
                    studentized_wrc_p=wrc_gate.studentized_wrc_p,
                    n_grid_trials_tested=n_grid_tested,
                )
            else:
                self.rules[slot] = RegimeScratchRule(
                    regime_id=slot,
                    is_noop=False,
                    k_checks=tuple(int(x) for x in best_cand["k_checks"]),
                    unrealized_max_r=float(best_cand["u_thr"]),
                    fast_ma_support_max_atr=float(best_cand["s_thr"]),
                    n_train_events=n_s,
                    n_triggered_train=v_n_trig,
                    train_delta_w95_r=round(v_delta_w95, 5),
                    train_delta_pure_r=round(v_delta_pure, 5),
                    train_p_one_sided=round(p_val, 5),
                    hold_sl_rate_when_triggered=round(hold_sl_rate, 4),
                    avg_saved_r_when_triggered=round(avg_saved, 4),
                    hold_bars_freed_pct=round(freed_pct, 2),
                    reason="ADMITTED_SIGNIFICANT_WHITEBOX_LAW",
                    hansen_spa_p=wrc_gate.hansen_spa_p,
                    studentized_wrc_p=wrc_gate.studentized_wrc_p,
                    n_grid_trials_tested=n_grid_tested,
                )

        return self.rules


def render_scratch_laws_report_md(
    *,
    domestic_rules: Mapping[str, RegimeScratchRule],
    mt4_rules: Mapping[str, RegimeScratchRule] | None,
    oof_paired_tests: Mapping[str, Any],
    data_cutoff: str = "2024-12-31",
    registry: RegimeRegistry | None = None,
) -> str:
    """Render human-readable white-box `scratch_laws_report.md` purely from script outputs."""
    reg = REGIME_REGISTRY if registry is None else registry
    lines = [
        "# `self_learner v6.1` 起跑验真主动离场（Scratch Exit）白盒规律报告",
        "",
        f"- **训练截点**：`<= {data_cutoff}`（严格 `0` 消耗 2025/2026 过桥与闭卷弹匣）",
        "- **执行口径**：入场 `next_open`，盘中先行 `D-75` 5 分钟子线触损核验，主动平推按 `t* + k + 1` 开盘含 `C-05` 一字板顺延与 2 跳成本结算。",
        "",
        "## 1. 国内真实主力合约（2016–2024 终折）各工况自动归纳规律表",
        "",
        "| 工况档位 | 状态 | 最优观察棒 `k*` | 触发判据（必须同时满足） | 训练触发数 / 样本数 | 若死守打满 `-1R` 比例 | 触发单平均挽回 | 释放持仓时长 | 配对 `p` 值 |",
        "| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for rid, rule in domestic_rules.items():
        cn = reg.get(rid).cn_name if rid in reg.active_regime_ids() else rid
        if rule.is_noop:
            status = "不启用（NO_OP）"
            k_str = "—"
            cond = rule.reason
        else:
            status = "启用白盒律"
            k_str = ", ".join(str(x) for x in rule.k_checks)
            cond = f"净浮盈 `<= {rule.unrealized_max_r:+.2f}R` 且 相对快线支撑 `<= {rule.fast_ma_support_max_atr:+.2f}` 倍 ATR"
        lines.append(
            f"| {cn} (`{rid}`) | {status} | `{k_str}` | {cond} | "
            f"`{rule.n_triggered_train}/{rule.n_train_events}` | "
            f"`{rule.hold_sl_rate_when_triggered * 100:.1f}%` | "
            f"`{rule.avg_saved_r_when_triggered:+.3f}R` | "
            f"`{rule.hold_bars_freed_pct:.1f}%` | `{rule.train_p_one_sided:.4f}` |"
        )

    if mt4_rules:
        lines += [
            "",
            "## 2. MT4 外盘（2021–2024）独立归纳对照表",
            "",
            "| 工况档位 | 状态 | 最优观察棒 `k*` | 触发数 / 样本数 | 触发单平均挽回 | 释放持仓时长 | 配对 `p` 值 |",
            "| :--- | :--- | :--- | ---: | ---: | ---: | ---: |",
        ]
        for rid, rule in mt4_rules.items():
            cn = reg.get(rid).cn_name if rid in reg.active_regime_ids() else rid
            status = "不启用（NO_OP）" if rule.is_noop else "启用白盒律"
            k_str = "—" if rule.is_noop else ", ".join(str(x) for x in rule.k_checks)
            lines.append(
                f"| {cn} (`{rid}`) | {status} | `{k_str}` | "
                f"`{rule.n_triggered_train}/{rule.n_train_events}` | "
                f"`{rule.avg_saved_r_when_triggered:+.3f}R` | "
                f"`{rule.hold_bars_freed_pct:.1f}%` | `{rule.train_p_one_sided:.4f}` |"
            )

    lines += [
        "",
        "## 3. Purged OOF 样本外配对真增益检验（Gate 3）",
        "",
        "| 评估轨 | 相对仅工况分流的缩尾均值增量 | 相对纯宽吊灯的缩尾均值增量 | 单侧块自举 `p` 值（vs 仅工况分流） | 有效交易日 |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for track_name, info in oof_paired_tests.items():
        lines.append(
            f"| {track_name} | `{info.get('delta_w95_vs_regime_only', 0.0):+.5f}R` | "
            f"`{info.get('delta_w95_vs_trail3p', 0.0):+.5f}R` | "
            f"`{info.get('p_one_sided_vs_regime_only', 1.0):.4f}` | "
            f"`{info.get('n_days', 0)}` |"
        )

    return "\n".join(lines) + "\n"
