"""Track 2: Nine-Year (2016–2024) Dual-Track Truth Audit (Domestic Continuous Index +
v5.9.3 Real Main-Contract Synthesizer + MT4), 2R Fixed vs 3p Wide-Trail Chandelier &
Winsorized_95% Baseline, Three Quadrants Matrix, and Runner vs Fade vs Stop Diagnostics (`v6.0.2`).

Strictly reuses v5.9.3 frozen execution locks (read-only):
- `D-75` self-calibrated `5m` sub-bar slice integrity lock (`_calibrate_subbar_break_profile`, `_verify_subbar_slice_integrity`)
- `C-01` single-underlying cross-rollover causal non-overlap (`normalize_underlying_symbol`, `same_symbol_open == 0`)
- `C-05` `next_open` one-word limit-lock rejection (`is_next_open_blocked_by_limit_lock`)
- `compute_winsorized_top_pct_net_r(..., top_pct=0.05, cap_r=1.90)`
- Strict `< 2025-01-01` physical boundary lock (`LeakageGuardError` on any >= 2025 timestamp).
"""
from __future__ import annotations

import datetime as dt
import gc
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.mixture import GaussianMixture

from e08_backtest.core_v1.timeline import TF_SECONDS
from ..archive_audit import (
    _load_contract_bar_arrays,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from ..data_guard import (
    ARCHIVE_CORE_28,
    DESIGN_2025_START_TS,
    MT4_2021_START_UTC,
    MT4_2025_START_UTC,
    OHLCVSeries,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    aggregate_1m_df_to_session_bars,
    aggregate_intraday_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    get_or_build_cost_spec,
    load_cost_specs,
    load_mt4_sqlite_series,
    load_tq_archive_series,
    slice_ohlc_series_to_close_cutoff,
)
from ..exit_learner import (
    _calibrate_subbar_break_profile,
    _verify_subbar_slice_integrity,
    compute_winsorized_top_pct_net_r,
    is_next_open_blocked_by_limit_lock,
    normalize_underlying_symbol,
)
from . import LeakageGuardError
from .sample_atlas import CHI2_18_900, FittedAtlasModel, assert_no_post_2024_timestamps
from .wide_context_features import (
    CORE_18_CN_LABELS,
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    SubSeriesCache,
    UpperSeriesCache,
    compute_wide_and_probes_22d,
)

HORIZON_HOURS: tuple[int, ...] = (4, 12, 24, 48, 96)
WIDE_APERTURE_LADDERS: tuple[tuple[int, int, int], ...] = (
    (5, 10, 20),
    (10, 20, 35),
    (20, 35, 50),
)
_UPPER_TF_DOM: dict[str, str] = {
    "5m": "30m",
    "10m": "30m",
    "15m": "60m",
    "30m": "120m",
    "60m": "240m",
    "120m": "1d",
    "240m": "1d",
}
_UPPER_TF_MT4: dict[str, str] = {"30m": "120m", "60m": "240m", "240m": "1d"}

# Constitutional D-81 15 standard domestic live/shadow symbols (strictly ZERO gold SHFE.au / silver SHFE.ag)
CONSTITUTIONAL_ALL_15: tuple[str, ...] = (
    "CFFEX.IM",
    "CZCE.OI",
    "CZCE.SA",
    "CZCE.SH",
    "DCE.jm",
    "DCE.lh",
    "DCE.p",
    "GFEX.lc",
    "INE.sc",
    "SHFE.ao",
    "SHFE.br",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)

# Short-TF LowCost6 symbols from Run 133/135 (lowest cost-to-ATR friction in All_15)
LOWCOST6_SYMBOLS: tuple[str, ...] = (
    "CFFEX.IM",
    "GFEX.lc",
    "INE.sc",
    "SHFE.br",
    "SHFE.ni",
    "SHFE.sn",
)

# 25 pure non-gold/silver/oil domestic symbols for homologous-asset-desensitized cross-market check vs MT4 XAUUSD/OILUSD
EX_GOLD_OIL_25: tuple[str, ...] = tuple(
    s for s in ARCHIVE_CORE_28 if s not in ("SHFE.au", "SHFE.ag", "INE.sc")
)

# Unified 33-symbol single-pass domestic scan covering Core_28 + All_15 simultaneously
DOMESTIC_MERGED_33: tuple[str, ...] = tuple(
    dict.fromkeys(list(ARCHIVE_CORE_28) + list(CONSTITUTIONAL_ALL_15))
)


def _tf_to_minutes(tf: str) -> int:
    s = str(tf).strip().lower()
    if s.endswith("m"):
        return int(s[:-1])
    if s.endswith("h"):
        return int(s[:-1]) * 60
    if s.endswith("d"):
        return int(s[:-1]) * 1440
    return max(1, int(TF_SECONDS.get(tf, 1800)) // 60)


def _hours_to_trading_bars(hours: int, tf_minutes: int) -> int:
    return max(1, int(round(float(hours) * 60.0 / float(max(1, tf_minutes)))))


@dataclass
class HistoricalEventPool:
    """Memory-compact column store for 2016–2024 historical candidate events (RSS-safe on 8GB M1)."""

    track_name: str                       # "domestic_index" | "domestic_contract" | "mt4"
    features_18: np.ndarray               # float32 (N, 18)
    probes_4: np.ndarray                  # float32 (N, 4)
    probe_avail: np.ndarray               # uint8 (N, 4)
    open_ts: np.ndarray                   # int64 (N,)
    close_ts: np.ndarray                  # int64 (N,)
    entry_ts: np.ndarray                  # int64 (N,)  (bar t+1 open_ts)
    sgn: np.ndarray                       # int8 (N,)
    stop_ticks: np.ndarray                # float32 (N,)
    ret_h_1t: np.ndarray                  # float32 (N, 5) for 4h/12h/24h/48h/96h
    ret_h_2t: np.ndarray                  # float32 (N, 5)
    mfe_48h_r: np.ndarray                 # float32 (N,)
    mae_48h_r: np.ndarray                 # float32 (N,)
    hit_3r_before_sl: np.ndarray          # bool (N,)
    fade_1p5r_to_0r: np.ndarray           # bool (N,)
    instant_stop: np.ndarray              # bool (N,)
    fixed2r_net_1t: np.ndarray            # float32 (N,)
    fixed2r_net_2t: np.ndarray            # float32 (N,)
    fixed2r_exit_ts: np.ndarray           # int64 (N,)
    trail3p_net_1t: np.ndarray            # float32 (N,)
    trail3p_net_2t: np.ndarray            # float32 (N,)
    trail3p_exit_ts: np.ndarray           # int64 (N,)
    blocked_limit_lock: np.ndarray        # bool (N,)
    subbar_incomplete: np.ndarray         # bool (N,)
    sym_idx: np.ndarray                   # int32 (N,)
    contract_idx: np.ndarray              # int32 (N,)
    tf_idx: np.ndarray                    # int16 (N,)
    ladder_idx: np.ndarray                # int8 (N,)
    symbols: list[str]
    contracts: list[str]
    timeframes: list[str]
    ladders: list[tuple[int, int, int]]
    audit_counts: dict[str, Any]
    steplock_net_1t: np.ndarray | None = None
    steplock_net_2t: np.ndarray | None = None
    steplock_exit_ts: np.ndarray | None = None
    cost_1t_r_arr: np.ndarray | None = None
    gap_open_r: np.ndarray | None = None

    @property
    def n(self) -> int:
        return int(self.close_ts.shape[0])

    def underlying_symbols(self) -> np.ndarray:
        return np.array([self.symbols[i] for i in self.sym_idx.tolist()], dtype=object)

    def timeframe_labels(self) -> np.ndarray:
        return np.array([self.timeframes[i] for i in self.tf_idx.tolist()], dtype=object)


class _EventPoolBuilder:
    def __init__(self, track_name: str) -> None:
        self.track_name = track_name
        self._sym_map: dict[str, int] = {}
        self._con_map: dict[str, int] = {}
        self._tf_map: dict[str, int] = {}
        self.symbols: list[str] = []
        self.contracts: list[str] = []
        self.timeframes: list[str] = []
        self.ladders: list[tuple[int, int, int]] = list(WIDE_APERTURE_LADDERS)
        self._lad_map = {lad: i for i, lad in enumerate(self.ladders)}

        self._f18: list[np.ndarray] = []
        self._p4: list[np.ndarray] = []
        self._pa: list[list[int]] = []
        self._open_ts: list[int] = []
        self._close_ts: list[int] = []
        self._entry_ts: list[int] = []
        self._sgn: list[int] = []
        self._st: list[float] = []
        self._rh1: list[list[float]] = []
        self._rh2: list[list[float]] = []
        self._mfe: list[float] = []
        self._mae: list[float] = []
        self._h3r: list[bool] = []
        self._fade: list[bool] = []
        self._istop: list[bool] = []
        self._f2_1t: list[float] = []
        self._f2_2t: list[float] = []
        self._f2_ex: list[int] = []
        self._t3_1t: list[float] = []
        self._t3_2t: list[float] = []
        self._t3_ex: list[int] = []
        self._slk_1t: list[float] = []
        self._slk_2t: list[float] = []
        self._slk_ex: list[int] = []
        self._c1_r: list[float] = []
        self._gap_r: list[float] = []
        self._blk: list[bool] = []
        self._sbi: list[bool] = []
        self._si: list[int] = []
        self._ci: list[int] = []
        self._ti: list[int] = []
        self._li: list[int] = []
        self.audit_counts: dict[str, Any] = {
            "segments_total": 0,
            "segments_synthesized": 0,
            "segments_without_5m": 0,
            "filtered_stop_ticks_lt_10": 0,
            "blocked_limit_lock": 0,
            "subbar_incomplete_count": 0,
        }

    def _intern(self, mp: dict[str, int], arr: list[str], val: str) -> int:
        idx = mp.get(val)
        if idx is None:
            idx = len(arr)
            arr.append(val)
            mp[val] = idx
        return idx

    def append(
        self,
        *,
        symbol: str,
        contract: str,
        timeframe: str,
        ladder: tuple[int, int, int],
        f18: np.ndarray,
        p4: np.ndarray,
        pflags: Mapping[str, bool],
        open_ts: int,
        close_ts: int,
        entry_ts: int,
        sgn: int,
        stop_ticks: float,
        ret_h_1t: list[float],
        ret_h_2t: list[float],
        mfe_48h_r: float,
        mae_48h_r: float,
        hit_3r_before_sl: bool,
        fade_1p5r_to_0r: bool,
        instant_stop: bool,
        fixed2r_net_1t: float,
        fixed2r_net_2t: float,
        fixed2r_exit_ts: int,
        trail3p_net_1t: float,
        trail3p_net_2t: float,
        trail3p_exit_ts: int,
        blocked_limit_lock: bool,
        subbar_incomplete: bool,
        steplock_net_1t: float = 0.0,
        steplock_net_2t: float = 0.0,
        steplock_exit_ts: int = 0,
        cost_1t_r: float = 0.0,
        gap_open_r: float = 0.0,
    ) -> None:
        self._f18.append(np.asarray(f18, dtype=np.float32))
        self._p4.append(np.asarray(p4, dtype=np.float32))
        self._pa.append(
            [
                int(bool(pflags.get("p1_available", False))),
                int(bool(pflags.get("p2_available", False))),
                int(bool(pflags.get("p3_available", False))),
                int(bool(pflags.get("p4_available", False))),
            ]
        )
        self._open_ts.append(int(open_ts))
        self._close_ts.append(int(close_ts))
        self._entry_ts.append(int(entry_ts))
        self._sgn.append(int(sgn))
        self._st.append(float(stop_ticks))
        self._rh1.append(ret_h_1t)
        self._rh2.append(ret_h_2t)
        self._mfe.append(float(mfe_48h_r))
        self._mae.append(float(mae_48h_r))
        self._h3r.append(bool(hit_3r_before_sl))
        self._fade.append(bool(fade_1p5r_to_0r))
        self._istop.append(bool(instant_stop))
        self._f2_1t.append(float(fixed2r_net_1t))
        self._f2_2t.append(float(fixed2r_net_2t))
        self._f2_ex.append(int(fixed2r_exit_ts))
        self._t3_1t.append(float(trail3p_net_1t))
        self._t3_2t.append(float(trail3p_net_2t))
        self._t3_ex.append(int(trail3p_exit_ts))
        self._slk_1t.append(float(steplock_net_1t))
        self._slk_2t.append(float(steplock_net_2t))
        self._slk_ex.append(int(steplock_exit_ts if steplock_exit_ts > 0 else fixed2r_exit_ts))
        self._c1_r.append(float(cost_1t_r))
        self._gap_r.append(float(gap_open_r))
        self._blk.append(bool(blocked_limit_lock))
        self._sbi.append(bool(subbar_incomplete))
        self._si.append(self._intern(self._sym_map, self.symbols, normalize_underlying_symbol(symbol)))
        self._ci.append(self._intern(self._con_map, self.contracts, str(contract)))
        self._ti.append(self._intern(self._tf_map, self.timeframes, str(timeframe)))
        self._li.append(self._lad_map.get(ladder, 1))

    def build(self) -> HistoricalEventPool:
        n = len(self._close_ts)
        if n == 0:
            return HistoricalEventPool(
                track_name=self.track_name,
                features_18=np.empty((0, 18), dtype=np.float32),
                probes_4=np.empty((0, 4), dtype=np.float32),
                probe_avail=np.empty((0, 4), dtype=np.uint8),
                open_ts=np.empty(0, dtype=np.int64),
                close_ts=np.empty(0, dtype=np.int64),
                entry_ts=np.empty(0, dtype=np.int64),
                sgn=np.empty(0, dtype=np.int8),
                stop_ticks=np.empty(0, dtype=np.float32),
                ret_h_1t=np.empty((0, 5), dtype=np.float32),
                ret_h_2t=np.empty((0, 5), dtype=np.float32),
                mfe_48h_r=np.empty(0, dtype=np.float32),
                mae_48h_r=np.empty(0, dtype=np.float32),
                hit_3r_before_sl=np.empty(0, dtype=bool),
                fade_1p5r_to_0r=np.empty(0, dtype=bool),
                instant_stop=np.empty(0, dtype=bool),
                fixed2r_net_1t=np.empty(0, dtype=np.float32),
                fixed2r_net_2t=np.empty(0, dtype=np.float32),
                fixed2r_exit_ts=np.empty(0, dtype=np.int64),
                trail3p_net_1t=np.empty(0, dtype=np.float32),
                trail3p_net_2t=np.empty(0, dtype=np.float32),
                trail3p_exit_ts=np.empty(0, dtype=np.int64),
                blocked_limit_lock=np.empty(0, dtype=bool),
                subbar_incomplete=np.empty(0, dtype=bool),
                sym_idx=np.empty(0, dtype=np.int32),
                contract_idx=np.empty(0, dtype=np.int32),
                tf_idx=np.empty(0, dtype=np.int16),
                ladder_idx=np.empty(0, dtype=np.int8),
                symbols=self.symbols,
                contracts=self.contracts,
                timeframes=self.timeframes,
                ladders=self.ladders,
                audit_counts=dict(self.audit_counts),
                steplock_net_1t=np.empty(0, dtype=np.float32),
                steplock_net_2t=np.empty(0, dtype=np.float32),
                steplock_exit_ts=np.empty(0, dtype=np.int64),
                cost_1t_r_arr=np.empty(0, dtype=np.float32),
                gap_open_r=np.empty(0, dtype=np.float32),
            )
        return HistoricalEventPool(
            track_name=self.track_name,
            features_18=np.vstack(self._f18).astype(np.float32, copy=False),
            probes_4=np.vstack(self._p4).astype(np.float32, copy=False),
            probe_avail=np.asarray(self._pa, dtype=np.uint8),
            open_ts=np.asarray(self._open_ts, dtype=np.int64),
            close_ts=np.asarray(self._close_ts, dtype=np.int64),
            entry_ts=np.asarray(self._entry_ts, dtype=np.int64),
            sgn=np.asarray(self._sgn, dtype=np.int8),
            stop_ticks=np.asarray(self._st, dtype=np.float32),
            ret_h_1t=np.asarray(self._rh1, dtype=np.float32),
            ret_h_2t=np.asarray(self._rh2, dtype=np.float32),
            mfe_48h_r=np.asarray(self._mfe, dtype=np.float32),
            mae_48h_r=np.asarray(self._mae, dtype=np.float32),
            hit_3r_before_sl=np.asarray(self._h3r, dtype=bool),
            fade_1p5r_to_0r=np.asarray(self._fade, dtype=bool),
            instant_stop=np.asarray(self._istop, dtype=bool),
            fixed2r_net_1t=np.asarray(self._f2_1t, dtype=np.float32),
            fixed2r_net_2t=np.asarray(self._f2_2t, dtype=np.float32),
            fixed2r_exit_ts=np.asarray(self._f2_ex, dtype=np.int64),
            trail3p_net_1t=np.asarray(self._t3_1t, dtype=np.float32),
            trail3p_net_2t=np.asarray(self._t3_2t, dtype=np.float32),
            trail3p_exit_ts=np.asarray(self._t3_ex, dtype=np.int64),
            blocked_limit_lock=np.asarray(self._blk, dtype=bool),
            subbar_incomplete=np.asarray(self._sbi, dtype=bool),
            sym_idx=np.asarray(self._si, dtype=np.int32),
            contract_idx=np.asarray(self._ci, dtype=np.int32),
            tf_idx=np.asarray(self._ti, dtype=np.int16),
            ladder_idx=np.asarray(self._li, dtype=np.int8),
            symbols=self.symbols,
            contracts=self.contracts,
            timeframes=self.timeframes,
            ladders=self.ladders,
            audit_counts=dict(self.audit_counts),
            steplock_net_1t=np.asarray(self._slk_1t, dtype=np.float32),
            steplock_net_2t=np.asarray(self._slk_2t, dtype=np.float32),
            steplock_exit_ts=np.asarray(self._slk_ex, dtype=np.int64),
            cost_1t_r_arr=np.asarray(self._c1_r, dtype=np.float32),
            gap_open_r=np.asarray(self._gap_r, dtype=np.float32),
        )


def _detect_wide_aperture_candidates(
    cache: SeriesFeatureCache,
    eval_mask: np.ndarray,
    *,
    min_warmup: int = 260,
    dedup_bars: int = 4,
) -> list[tuple[int, int, tuple[int, int, int]]]:
    """Wide-aperture 3-condition skeleton candidate generator (Section 5 Track 2.1).

    Returns list of `(bar_idx, sgn, best_fms_ladder)`, deduplicated within `dedup_bars` per direction.
    """
    n = cache.n
    if n <= min_warmup + 2:
        return []
    ew = np.asarray(eval_mask, dtype=bool)
    c_rel = cache.c_rel
    o_rel = cache.o_rel
    atr = np.maximum(cache.atr14, 1e-12)

    # Candidate dict: (bar_idx, sgn) -> (best_fan_score, best_ladder)
    raw_hits: dict[tuple[int, int], tuple[float, tuple[int, int, int]]] = {}

    for lad in WIDE_APERTURE_LADDERS:
        f_p, m_p, s_p = lad
        mf = cache.get_sma(f_p)
        mm = cache.get_sma(m_p)
        ms = cache.get_sma(s_p)

        dmf = np.empty(n, dtype=np.float64)
        dmf[0] = 0.0
        dmf[1:] = mf[1:] - mf[:-1]
        dmm2 = np.zeros(n, dtype=np.float64)
        dmm2[2:] = mm[2:] - mm[:-2]

        for sgn in (1, -1):
            d = float(sgn)
            # Cond 1: mid MA directional slope > 0
            c1 = (d * dmm2) > 0.0
            # Cond 2: fast MA turns positive now AND had <= 0 within prior 1..6 bars
            pos_now = (d * dmf) > 0.0
            had_dip = np.zeros(n, dtype=bool)
            neg_dmf = (d * dmf) <= 0.0
            for lag in range(1, 7):
                had_dip[lag:] |= neg_dmf[:-lag]
            c2 = pos_now & had_dip
            # Cond 3: close on trend side of fast MA AND directional body
            c3 = (d * (c_rel - mf) > 0.0) & (d * (c_rel - o_rel) > 0.0)

            hit = ew & c1 & c2 & c3
            hit[:min_warmup] = False
            hit[-2:] = False  # need >= 1 forward bar
            idxs = np.where(hit)[0]
            for i in idxs.tolist():
                fan = d * (float(mm[i] - ms[i])) / float(atr[i])
                key = (i, sgn)
                prev = raw_hits.get(key)
                if prev is None or fan > prev[0]:
                    raw_hits[key] = (fan, lad)

    # Deduplicate same direction within `dedup_bars`
    out: list[tuple[int, int, tuple[int, int, int]]] = []
    last_by_sgn: dict[int, int] = {-1: -999999, 1: -999999}
    for (i, sgn) in sorted(raw_hits.keys()):
        if i - last_by_sgn[sgn] < int(dedup_bars):
            continue
        last_by_sgn[sgn] = i
        out.append((i, sgn, raw_hits[(i, sgn)][1]))
    return out


def _arbitrate_bar_touch_order(
    *,
    bar_open_ts: int,
    bar_close_ts: int,
    bar_open: float,
    bar_high: float,
    bar_low: float,
    entry_px: float,
    r_struct: float,
    sgn: int,
    sl_r: float,
    tp_r: float,
    sub_series: OHLCVSeries | None,
    sub_profile: tuple[float, frozenset[int], int, int] | None,
    sub_covers_bar: bool,
) -> tuple[str, float, bool]:
    """Resolve bar-level SL vs TP touch order with D-75 5m sub-bar verification (`UT-7`, `UT-10`).

    Returns `(outcome, fill_r, subbar_incomplete_flag)` where outcome in `("sl", "tp", "none")`.
    Conservative SL-first fallback whenever sub-bars are unavailable or fail `_verify_subbar_slice_integrity`.
    """
    d = float(sgn)
    o_r = d * (bar_open - entry_px) / r_struct
    h_r = (bar_high - entry_px) / r_struct if sgn == 1 else (entry_px - bar_low) / r_struct
    l_r = (bar_low - entry_px) / r_struct if sgn == 1 else (entry_px - bar_high) / r_struct

    # 1. Opening gap fills immediately (no intra-bar ambiguity)
    if o_r <= sl_r + 1e-12:
        return "sl", float(o_r), False
    if o_r >= tp_r - 1e-12:
        return "tp", float(min(o_r, tp_r)), False

    hit_sl = l_r <= sl_r + 1e-12
    hit_tp = h_r >= tp_r - 1e-12
    if not hit_sl and not hit_tp:
        return "none", 0.0, False
    if hit_sl and not hit_tp:
        return "sl", float(sl_r), False
    if hit_tp and not hit_sl:
        return "tp", float(tp_r), False

    # Dual touch inside same parent bar -> D-75 sub-bar verification
    if sub_series is not None and sub_covers_bar:
        lo_s = int(np.searchsorted(sub_series.open_ts, int(bar_open_ts), side="left"))
        hi_s = int(np.searchsorted(sub_series.open_ts, int(bar_close_ts), side="left"))
        ok_sub = _verify_subbar_slice_integrity(
            sub_series,
            lo_s,
            hi_s,
            int(bar_open_ts),
            int(bar_close_ts),
            parent_high=bar_high,
            parent_low=bar_low,
            precomputed_profile=sub_profile,
        )
        if not ok_sub:
            return "sl", float(sl_r), True
        for k in range(lo_s, hi_s):
            so_r = d * (float(sub_series.open[k]) - entry_px) / r_struct
            sh_r = (float(sub_series.high[k]) - entry_px) / r_struct if sgn == 1 else (entry_px - float(sub_series.low[k])) / r_struct
            sl_sub_r = (float(sub_series.low[k]) - entry_px) / r_struct if sgn == 1 else (entry_px - float(sub_series.high[k])) / r_struct
            if so_r <= sl_r + 1e-12:
                return "sl", float(so_r), False
            if so_r >= tp_r - 1e-12:
                return "tp", float(min(so_r, tp_r)), False
            s_sl = sl_sub_r <= sl_r + 1e-12
            s_tp = sh_r >= tp_r - 1e-12
            if s_sl and s_tp:
                return "sl", float(sl_r), False  # conservative inside single 5m bar
            if s_sl:
                return "sl", float(sl_r), False
            if s_tp:
                return "tp", float(tp_r), False
        return "sl", float(sl_r), False
    # No sub-bar coverage (e.g. early MT4 before 2024-07): strict conservative SL-first
    return "sl", float(sl_r), False


def _defer_adverse_limit_lock_exit(
    series: OHLCVSeries,
    idx_now: int,
    raw_px: float,
    sgn: int,
) -> tuple[int, float, bool]:
    """Defer stop-gap or horizon-close exit when bar `idx_now` is adversely limit-locked (`lock_dir == -sgn`).

    Matches `exit_learner.py` `C-05` execution truth: fills at `open[k_un] - sgn * 2 * tick` on first unlocked bar.
    Returns `(fill_bar_idx, fill_px, was_deferred)`.
    """
    lock_dir = series.limit_lock_dir
    if lock_dir is None or idx_now >= series.n or int(lock_dir[idx_now]) != -int(sgn):
        return idx_now, float(raw_px), False
    d = float(sgn)
    tick = max(float(series.cost_spec.tick), 1e-12)
    n = series.n
    k_un = idx_now + 1
    while k_un < n and int(lock_dir[k_un]) == -int(sgn):
        k_un += 1
    if k_un >= n:
        e_idx = max(0, n - 1)
        return e_idx, max(tick, float(series.close[e_idx]) - d * 2.0 * tick), True
    return k_un, max(tick, float(series.open[k_un]) - d * 2.0 * tick), True


def simulate_candidate_event_outcomes(
    series: OHLCVSeries,
    t_idx: int,
    sgn: int,
    r_struct: float,
    *,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    fill_mode: str = "next_open",
) -> dict[str, Any]:
    """Compute multi-horizon returns (4h..96h), 48h uncapped MFE/MAE & Runner/Fade/Stop flags,
    fixed +2.0R box, v5.9.3 3p wide chandelier (+5.5R cap, >=2.0R -> 1.8R trail with close-side clamping),
    and short-TF step profit-lock (`>=1.5R -> +0.35R`, `>=2.5R -> 1.2R trail`) strictly causally (`v6.0.3` `next_open`)."""
    n = series.n
    d = float(sgn)
    sig_close_px = float(series.close[t_idx])
    if fill_mode == "next_open" and (t_idx + 1) < n:
        entry_px = float(series.open[t_idx + 1])
    else:
        entry_px = sig_close_px
    gap_open_r = float(d * (entry_px - sig_close_px) / r_struct)
    tick = max(float(series.cost_spec.tick), 1e-12)
    tick_r = tick / r_struct
    lock_dir = series.limit_lock_dir
    tf_min = _tf_to_minutes(series.timeframe)

    c1_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    c2_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
    cost_1t_r = c1_px / r_struct
    cost_2t_r = c2_px / r_struct

    # 1. Multi-horizon raw net returns (4h, 12h, 24h, 48h, 96h) from actual fill `entry_px`
    ret_h_1t: list[float] = []
    ret_h_2t: list[float] = []
    for hr in HORIZON_HOURS:
        hb = _hours_to_trading_bars(hr, tf_min)
        end_i = min(n - 1, t_idx + hb)
        _, ex_px, _ = _defer_adverse_limit_lock_exit(series, end_i, float(series.close[end_i]), sgn)
        raw_r = d * (ex_px - entry_px) / r_struct
        ret_h_1t.append(float(raw_r - cost_1t_r))
        ret_h_2t.append(float(raw_r - cost_2t_r))

    h48_bars = _hours_to_trading_bars(48, tf_min)
    h96_bars = _hours_to_trading_bars(96, tf_min)
    end_48 = min(n - 1, t_idx + h48_bars)
    end_96 = min(n - 1, t_idx + h96_bars)
    end_slk = min(n - 1, t_idx + min(36, h48_bars))

    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1
    if sub_series is not None and sub_series.n > 0 and sub_profile is None:
        sub_profile = _calibrate_subbar_break_profile(sub_series, parent_series=series)

    def _sub_covers(bo: int, bc: int) -> bool:
        return sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts

    # 2. Uncapped 48h survival path (MFE, MAE, hit_3r_before_sl, fade_1p5r_to_0r, instant_stop)
    mfe_before_sl = 0.0
    mae_48 = 0.0
    hit_sl_48 = False
    hit_3r_before_sl = False
    reached_1p5r = False
    fade_1p5r_to_0r = False
    any_subbar_inc = False

    for j in range(t_idx + 1, end_48 + 1):
        bo = int(series.open_ts[j])
        bc = int(series.close_ts[j])
        op, hi, lo, cl = float(series.open[j]), float(series.high[j]), float(series.low[j]), float(series.close[j])
        o_r = d * (op - entry_px) / r_struct
        h_r = (hi - entry_px) / r_struct if sgn == 1 else (entry_px - lo) / r_struct
        l_r = (lo - entry_px) / r_struct if sgn == 1 else (entry_px - hi) / r_struct
        mae_48 = min(mae_48, l_r)

        if not hit_sl_48:
            if o_r <= -1.0 + 1e-12:
                hit_sl_48 = True
                continue
            if l_r <= -1.0 + 1e-12:
                if h_r >= 1.5 - 1e-12:
                    sub_cov = _sub_covers(bo, bc)
                    if sub_series is not None and sub_cov:
                        lo_s = int(np.searchsorted(sub_series.open_ts, bo, side="left"))
                        hi_s = int(np.searchsorted(sub_series.open_ts, bc, side="left"))
                        if not _verify_subbar_slice_integrity(
                            sub_series, lo_s, hi_s, bo, bc, parent_high=hi, parent_low=lo, precomputed_profile=sub_profile
                        ):
                            any_subbar_inc = True
                            hit_sl_48 = True
                            continue
                        for k in range(lo_s, hi_s):
                            so_r = d * (float(sub_series.open[k]) - entry_px) / r_struct
                            sh_r = (float(sub_series.high[k]) - entry_px) / r_struct if sgn == 1 else (entry_px - float(sub_series.low[k])) / r_struct
                            sl_sr = (float(sub_series.low[k]) - entry_px) / r_struct if sgn == 1 else (entry_px - float(sub_series.high[k])) / r_struct
                            if so_r <= -1.0 + 1e-12:
                                hit_sl_48 = True
                                break
                            if sl_sr <= -1.0 + 1e-12:
                                hit_sl_48 = True
                                break
                            if sh_r > mfe_before_sl:
                                mfe_before_sl = sh_r
                            if mfe_before_sl >= 3.0 - 1e-12:
                                hit_3r_before_sl = True
                            if mfe_before_sl >= 1.5 - 1e-12:
                                reached_1p5r = True
                            if reached_1p5r and not hit_3r_before_sl and sl_sr <= 0.0:
                                fade_1p5r_to_0r = True
                    else:
                        hit_sl_48 = True
                else:
                    hit_sl_48 = True
            else:
                if h_r > mfe_before_sl:
                    mfe_before_sl = h_r
                if mfe_before_sl >= 3.0 - 1e-12:
                    hit_3r_before_sl = True
                if mfe_before_sl >= 1.5 - 1e-12:
                    reached_1p5r = True
                if reached_1p5r and not hit_3r_before_sl and l_r <= 0.0:
                    fade_1p5r_to_0r = True

    instant_stop = bool(hit_sl_48 and mfe_before_sl < 0.8)

    def _resolve_sl_gap_deferral(bar_j: int, fill_r_val: float, active_sl_val: float) -> tuple[float, int]:
        """If bar_j opened at/past active_sl_val while adversely limit-locked, defer stop fill to unlock."""
        op_j = float(series.open[bar_j])
        o_r_j = d * (op_j - entry_px) / r_struct
        if o_r_j <= active_sl_val + 1e-12 and lock_dir is not None and int(lock_dir[bar_j]) == -int(sgn):
            ex_idx, ex_px, _ = _defer_adverse_limit_lock_exit(series, bar_j, op_j, sgn)
            return float(d * (ex_px - entry_px) / r_struct), int(series.close_ts[ex_idx])
        return float(fill_r_val), int(series.close_ts[bar_j])

    # 3. Arm A: Fixed +2.0R box / -1.0R SL / 48h timeout (with limit-lock deferral)
    ex_i48, ex_px48, _ = _defer_adverse_limit_lock_exit(series, end_48, float(series.close[end_48]), sgn)
    f2_raw_r = d * (ex_px48 - entry_px) / r_struct
    f2_exit_ts = int(series.close_ts[ex_i48])
    for j in range(t_idx + 1, end_48 + 1):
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
            sl_r=-1.0,
            tp_r=2.0,
            sub_series=sub_series,
            sub_profile=sub_profile,
            sub_covers_bar=_sub_covers(bo, bc),
        )
        if sb_inc:
            any_subbar_inc = True
        if out_c != "none":
            if out_c == "sl":
                f2_raw_r, f2_exit_ts = _resolve_sl_gap_deferral(j, fill_r, -1.0)
            else:
                f2_raw_r, f2_exit_ts = float(fill_r), bc
            break

    # 4. Arm B: v5.9.3 3p Wide Chandelier (`tp_cap=+5.5R`, once closed-bar mfe>=+2.0R -> trail 1.8R, clamped <= close_r - tick_r)
    ex_i96, ex_px96, _ = _defer_adverse_limit_lock_exit(series, end_96, float(series.close[end_96]), sgn)
    t3_raw_r = d * (ex_px96 - entry_px) / r_struct
    t3_exit_ts = int(series.close_ts[ex_i96])
    active_sl = -1.0
    peak_r_causal = 0.0
    for j in range(t_idx + 1, end_96 + 1):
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
            sl_r=active_sl,
            tp_r=5.5,
            sub_series=sub_series,
            sub_profile=sub_profile,
            sub_covers_bar=_sub_covers(bo, bc),
        )
        if sb_inc:
            any_subbar_inc = True
        if out_c != "none":
            if out_c == "sl":
                t3_raw_r, t3_exit_ts = _resolve_sl_gap_deferral(j, fill_r, active_sl)
            else:
                t3_raw_r, t3_exit_ts = float(fill_r), bc
            break
        # Strictly causal end-of-bar stop update for bar j+1 WITH close-side clamping (`v6.0.3` Fix #3)
        hi_j = float(series.high[j])
        lo_j = float(series.low[j])
        cl_j = float(series.close[j])
        h_r = (hi_j - entry_px) / r_struct if sgn == 1 else (entry_px - lo_j) / r_struct
        close_r_j = d * (cl_j - entry_px) / r_struct
        if h_r > peak_r_causal:
            peak_r_causal = h_r
        if peak_r_causal >= 2.0 - 1e-12:
            cand_sl = min(peak_r_causal - 1.8, close_r_j - tick_r)
            active_sl = max(active_sl, cand_sl)

    # 5. Arm C: Short-TF Step Profit-Lock (`>=+1.5R -> lock +0.35R`, `>=+2.5R -> trail 1.2R`, `+4.5R` cap, 36-bar max hold)
    ex_islk, ex_pxslk, _ = _defer_adverse_limit_lock_exit(series, end_slk, float(series.close[end_slk]), sgn)
    slk_raw_r = d * (ex_pxslk - entry_px) / r_struct
    slk_exit_ts = int(series.close_ts[ex_islk])
    slk_sl = -1.0
    slk_peak = 0.0
    for j in range(t_idx + 1, end_slk + 1):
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
            sl_r=slk_sl,
            tp_r=4.5,
            sub_series=sub_series,
            sub_profile=sub_profile,
            sub_covers_bar=_sub_covers(bo, bc),
        )
        if sb_inc:
            any_subbar_inc = True
        if out_c != "none":
            if out_c == "sl":
                slk_raw_r, slk_exit_ts = _resolve_sl_gap_deferral(j, fill_r, slk_sl)
            else:
                slk_raw_r, slk_exit_ts = float(fill_r), bc
            break
        hi_j = float(series.high[j])
        lo_j = float(series.low[j])
        cl_j = float(series.close[j])
        h_r = (hi_j - entry_px) / r_struct if sgn == 1 else (entry_px - lo_j) / r_struct
        close_r_j = d * (cl_j - entry_px) / r_struct
        if h_r > slk_peak:
            slk_peak = h_r
        if slk_peak >= 2.5 - 1e-12:
            cand_sl = min(max(0.35, slk_peak - 1.2), close_r_j - tick_r)
            slk_sl = max(slk_sl, cand_sl)
        elif slk_peak >= 1.5 - 1e-12:
            cand_sl = min(0.35, close_r_j - tick_r)
            slk_sl = max(slk_sl, cand_sl)

    return {
        "ret_h_1t": ret_h_1t,
        "ret_h_2t": ret_h_2t,
        "mfe_48h_r": float(mfe_before_sl),
        "mae_48h_r": float(mae_48),
        "hit_3r_before_sl": bool(hit_3r_before_sl),
        "fade_1p5r_to_0r": bool(fade_1p5r_to_0r),
        "instant_stop": bool(instant_stop),
        "fixed2r_net_1t": float(f2_raw_r - cost_1t_r),
        "fixed2r_net_2t": float(f2_raw_r - cost_2t_r),
        "fixed2r_exit_ts": int(f2_exit_ts),
        "trail3p_net_1t": float(t3_raw_r - cost_1t_r),
        "trail3p_net_2t": float(t3_raw_r - cost_2t_r),
        "trail3p_exit_ts": int(t3_exit_ts),
        "steplock_net_1t": float(slk_raw_r - cost_1t_r),
        "steplock_net_2t": float(slk_raw_r - cost_2t_r),
        "steplock_exit_ts": int(slk_exit_ts),
        "cost_1t_r": float(cost_1t_r),
        "gap_open_r": float(gap_open_r),
        "subbar_incomplete": bool(any_subbar_inc),
    }


def _scan_single_series_into_builder(
    builder: _EventPoolBuilder,
    series: OHLCVSeries,
    *,
    contract_label: str,
    cutoff_close_ts: int,
    upper_cache: UpperSeriesCache | None = None,
    sub_series: OHLCVSeries | None = None,
    sub_cache_for_probe: SubSeriesCache | None = None,
    min_warmup: int = 260,
    min_stop_ticks: float = 10.0,
) -> None:
    """Scan a single strictly pre-2025 OHLCVSeries into `_EventPoolBuilder`."""
    if series.n <= min_warmup + 2:
        return
    if int(series.close_ts[-1]) > int(cutoff_close_ts):
        raise LeakageGuardError(
            f"Series {series.symbol} {series.timeframe} close_ts={int(series.close_ts[-1])} exceeds cutoff={int(cutoff_close_ts)}"
        )

    cache = SeriesFeatureCache.from_series(series)
    ew = np.asarray(series.eval_window_mask, dtype=bool)
    cands = _detect_wide_aperture_candidates(cache, ew, min_warmup=min_warmup, dedup_bars=4)
    if not cands:
        return

    sub_profile = (
        _calibrate_subbar_break_profile(sub_series, parent_series=series)
        if (sub_series is not None and sub_series.n > 0)
        else None
    )
    probe_sub = sub_cache_for_probe if sub_cache_for_probe is not None else (
        SubSeriesCache.from_series(sub_series) if (sub_series is not None and sub_series.n > 0) else None
    )

    tick = max(float(series.cost_spec.tick), 1e-12)
    for t_idx, sgn, lad in cands:
        if int(series.close_ts[t_idx]) > int(cutoff_close_ts):
            raise LeakageGuardError(f"Candidate close_ts={int(series.close_ts[t_idx])} exceeded cutoff!")
        f_p = lad[0]
        lo_st = max(0, t_idx - f_p - 2)
        c_t = float(series.close[t_idx])
        if sgn == 1:
            struct_dist = c_t - float(np.min(series.low[lo_st : t_idx + 1])) + tick
        else:
            struct_dist = float(np.max(series.high[lo_st : t_idx + 1])) - c_t + tick
        r_struct = max(struct_dist, 0.5 * float(cache.atr14[t_idx]))
        stop_ticks = r_struct / tick
        if stop_ticks < float(min_stop_ticks):
            builder.audit_counts["filtered_stop_ticks_lt_10"] += 1
            continue

        blocked = bool(
            is_next_open_blocked_by_limit_lock(series, t_idx, sgn)
            if bool(series.limit_lock_dir is not None and np.any(series.limit_lock_dir != 0))
            else False
        )
        if blocked:
            builder.audit_counts["blocked_limit_lock"] += 1

        x18, p4, pflags = compute_wide_and_probes_22d(
            cache, t_idx, sgn, fms=lad, upper_cache=upper_cache, sub_cache=probe_sub
        )
        if not bool(np.all(np.isfinite(x18))):
            continue

        sim = simulate_candidate_event_outcomes(
            series,
            t_idx,
            sgn,
            r_struct,
            sub_series=sub_series,
            sub_profile=sub_profile,
        )
        if sim["subbar_incomplete"]:
            builder.audit_counts["subbar_incomplete_count"] += 1

        builder.append(
            symbol=series.code,
            contract=contract_label,
            timeframe=series.timeframe,
            ladder=lad,
            f18=x18,
            p4=p4,
            pflags=pflags,
            open_ts=int(series.open_ts[t_idx]),
            close_ts=int(series.close_ts[t_idx]),
            entry_ts=int(series.open_ts[t_idx + 1]),
            sgn=sgn,
            stop_ticks=stop_ticks,
            ret_h_1t=sim["ret_h_1t"],
            ret_h_2t=sim["ret_h_2t"],
            mfe_48h_r=sim["mfe_48h_r"],
            mae_48h_r=sim["mae_48h_r"],
            hit_3r_before_sl=sim["hit_3r_before_sl"],
            fade_1p5r_to_0r=sim["fade_1p5r_to_0r"],
            instant_stop=sim["instant_stop"],
            fixed2r_net_1t=sim["fixed2r_net_1t"],
            fixed2r_net_2t=sim["fixed2r_net_2t"],
            fixed2r_exit_ts=sim["fixed2r_exit_ts"],
            trail3p_net_1t=sim["trail3p_net_1t"],
            trail3p_net_2t=sim["trail3p_net_2t"],
            trail3p_exit_ts=sim["trail3p_exit_ts"],
            steplock_net_1t=sim["steplock_net_1t"],
            steplock_net_2t=sim["steplock_net_2t"],
            steplock_exit_ts=sim["steplock_exit_ts"],
            cost_1t_r=sim["cost_1t_r"],
            gap_open_r=sim["gap_open_r"],
            blocked_limit_lock=blocked,
            subbar_incomplete=sim["subbar_incomplete"],
        )


def scan_domestic_index_history(
    archive_root: Path | str,
    *,
    symbols: Sequence[str] = ARCHIVE_CORE_28,
    timeframes: Sequence[str] = ("15m", "30m", "60m", "120m"),
    history_end_date: str = "2024-12-31",
) -> HistoricalEventPool:
    """Scan domestic Core_28 continuous index (`KQ.i@`) strictly `<= history_end_date (< 2025-01-01)`."""
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"history_end_date={history_end_date} violates <= 2024-12-31 vault lock!")
    cutoff_ts = _parse_date_wall_end_excl(history_end_date)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError(f"cutoff_ts={cutoff_ts} exceeds DESIGN_2025_START_TS={DESIGN_2025_START_TS}")

    root = Path(archive_root)
    specs = load_cost_specs()
    builder = _EventPoolBuilder("domestic_index")
    data_cutoff = f"{history_end_date} 23:59:59"

    for sym in symbols:
        # Load 5m sub-series ONCE per symbol for D-75 arbitration & P3/P4
        sub_5m: OHLCVSeries | None = None
        sub_5m_cache: SubSeriesCache | None = None
        try:
            sub_5m = load_tq_archive_series(
                root, sym, "5m", source="raw_tq", allow_2026=False, data_cutoff=data_cutoff,
                cost_specs=specs, train_start_year=2016, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=0,
            )
            sub_5m_cache = SubSeriesCache.from_series(sub_5m)
        except (FileNotFoundError, DataBoundaryViolation):
            sub_5m = None
            sub_5m_cache = None

        # Preload upper-TF caches needed by requested timeframes
        needed_uppers = sorted({_UPPER_TF_DOM[tf] for tf in timeframes if tf in _UPPER_TF_DOM})
        upper_map: dict[str, UpperSeriesCache] = {}
        for utf in needed_uppers:
            try:
                user = load_tq_archive_series(
                    root, sym, utf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                    cost_specs=specs, train_start_year=2016, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=300,
                )
                upper_map[utf] = UpperSeriesCache.from_series(user)
                del user
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        for tf in timeframes:
            try:
                ser = load_tq_archive_series(
                    root, sym, tf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                    cost_specs=specs, train_start_year=2016, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=600,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue

            sub_probe = sub_5m_cache
            if tf == "15m":
                # Spec P3: 15m uses 1m sub-bars if available (fall back to 5m if 1m missing)
                try:
                    sub_1m = load_tq_archive_series(
                        root, sym, "1m", source="raw_tq", allow_2026=False, data_cutoff=data_cutoff,
                        cost_specs=specs, train_start_year=2016, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=0,
                    )
                    sub_probe = SubSeriesCache.from_series(sub_1m)
                    del sub_1m
                except (FileNotFoundError, DataBoundaryViolation):
                    sub_probe = sub_5m_cache

            _scan_single_series_into_builder(
                builder,
                ser,
                contract_label=f"KQ.i@{sym}",
                cutoff_close_ts=cutoff_ts,
                upper_cache=upper_map.get(_UPPER_TF_DOM.get(tf, "")),
                sub_series=sub_5m,
                sub_cache_for_probe=sub_probe,
            )
            del ser
            if tf == "15m" and sub_probe is not sub_5m_cache:
                del sub_probe

        del sub_5m, sub_5m_cache, upper_map
        gc.collect()

    return builder.build()


def scan_domestic_real_contract_history(
    archive_root: Path | str,
    *,
    symbols: Sequence[str] = ARCHIVE_CORE_28,
    timeframes: Sequence[str] = ("15m", "30m", "60m", "120m"),
    history_end_date: str = "2024-12-31",
    start_date: str = "2016-01-01",
    min_stop_ticks: float = 10.0,
    track_name: str = "domestic_contract",
) -> HistoricalEventPool:
    """Scan domestic real main-contract segments (`start_date .. history_end_date`) reusing v5.9.3 synthesis +
    `D-75` 5m/1m sub-bar lock + `C-05` limit-lock rejection, reading `1m.parquet` ONCE per segment."""
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"history_end_date={history_end_date} violates <= 2024-12-31 vault lock!")
    cutoff_ts = _parse_date_wall_end_excl(history_end_date)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError(f"cutoff_ts={cutoff_ts} exceeds DESIGN_2025_START_TS={DESIGN_2025_START_TS}")

    root = Path(archive_root)
    specs = load_cost_specs()
    builder = _EventPoolBuilder(track_name)
    data_cutoff = f"{history_end_date} 23:59:59"
    start_year = max(2015, int(str(start_date)[:4]) - 1)
    need_1m_subbar = any(tf in ("5m", "10m") for tf in timeframes)

    for sym in symbols:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        try:
            segs = load_cont_quote_segments(root, sym, start_date=start_date, end_date=history_end_date)
        except FileNotFoundError:
            continue
        c_sym_root = root / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if not c_sym_root.is_dir():
            continue

        # Load index series per tf ONCE per symbol for ratio-anchored pre-listing warmup ONLY
        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in timeframes:
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    root, sym, tf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                    cost_specs=specs, train_start_year=start_year, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=700,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        # Upper-TF index caches for P2/P4 (strictly <= 2024-12-31, scale-invariant so index & contract ratios match)
        needed_uppers = sorted({_UPPER_TF_DOM[tf] for tf in timeframes if tf in _UPPER_TF_DOM})
        upper_map: dict[str, UpperSeriesCache] = {}
        for utf in needed_uppers:
            try:
                user = load_tq_archive_series(
                    root, sym, utf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                    cost_specs=specs, train_start_year=start_year, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=300,
                )
                upper_map[utf] = UpperSeriesCache.from_series(user)
                del user
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        for contract_code, d0, d1 in segs:
            builder.audit_counts["segments_total"] += 1
            cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
            if cdir is None:
                continue
            seg_start_ts = _parse_date_wall_start(d0)
            seg_end_ts = min(_parse_date_wall_end_excl(d1), cutoff_ts)
            if seg_end_ts <= seg_start_ts:
                continue

            # Load 1m and 5m ONCE per contract segment (saves ~4x disk I/O across 15m/30m/60m/120m!)
            df_1m: pd.DataFrame | None = None
            f_1m = cdir / "1m.parquet"
            if f_1m.is_file():
                try:
                    tmp1 = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                    if not tmp1.empty:
                        df_1m = tmp1
                except Exception:
                    df_1m = None

            sub_5m_ser: OHLCVSeries | None = None
            sub_5m_cache: SubSeriesCache | None = None
            f_5m = cdir / "5m.parquet"
            if f_5m.is_file():
                try:
                    so_ts, sc_ts, so_p, sh_p, sl_p, sc_p, _ = _load_contract_bar_arrays(cdir, "5m", sym)
                    sub_5m_ser = build_ohlc_series_from_arrays(
                        symbol=contract_code, timeframe="5m", open_ts=so_ts, open_p=so_p,
                        high_p=sh_p, low_p=sl_p, close_p=sc_p, cost_spec=spec, close_ts=sc_ts,
                        is_24x7=False, has_price_limits=True,
                    )
                    sub_5m_ser = slice_ohlc_series_to_close_cutoff(sub_5m_ser, cutoff_ts)
                    sub_5m_cache = SubSeriesCache.from_series(sub_5m_ser)
                except (FileNotFoundError, ValueError, DataBoundaryViolation):
                    sub_5m_ser = None
                    sub_5m_cache = None
            else:
                builder.audit_counts["segments_without_5m"] += 1

            sub_1m_ser: OHLCVSeries | None = None
            sub_1m_cache: SubSeriesCache | None = None
            if df_1m is not None and (need_1m_subbar or "15m" in timeframes):
                try:
                    dv1 = df_1m["datetime"].to_numpy(dtype=np.int64)
                    o1_ts = (dv1 // 1_000_000_000 if abs(int(dv1[0])) >= 10**15 else dv1) + SHANGHAI_UTC_OFFSET_SEC
                    c1_ts = o1_ts + 60
                    keep1 = c1_ts <= cutoff_ts
                    if bool(np.any(keep1)):
                        o1_k = df_1m["open"].to_numpy(dtype=np.float64)[keep1]
                        h1_k = df_1m["high"].to_numpy(dtype=np.float64)[keep1]
                        l1_k = df_1m["low"].to_numpy(dtype=np.float64)[keep1]
                        c1_k = df_1m["close"].to_numpy(dtype=np.float64)[keep1]
                        if need_1m_subbar:
                            sub_1m_ser = build_ohlc_series_from_arrays(
                                symbol=contract_code, timeframe="1m", open_ts=o1_ts[keep1], open_p=o1_k,
                                high_p=h1_k, low_p=l1_k, close_p=c1_k, cost_spec=spec, close_ts=c1_ts[keep1],
                                is_24x7=False, has_price_limits=True,
                            )
                        sub_1m_cache = SubSeriesCache.from_arrays(
                            open_ts=o1_ts[keep1],
                            close_ts=c1_ts[keep1],
                            open_p=o1_k,
                            high_p=h1_k,
                            low_p=l1_k,
                            close_p=c1_k,
                            timeframe="1m",
                        )
                except Exception:
                    sub_1m_ser = None
                    sub_1m_cache = None

            seg_had_synth = False
            for tf in timeframes:
                tf_min = _tf_to_minutes(tf)
                o_ts: np.ndarray | None = None
                c_ts: np.ndarray | None = None
                o = h = l = c = None
                used_sb = ""

                if tf in SESSION_BAR_TFS and df_1m is not None:
                    agg = aggregate_1m_df_to_session_bars(df_1m, tf_min)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        o = agg["open"].to_numpy(dtype=np.float64)
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
                        used_sb = "1m"
                if o_ts is None:
                    try:
                        o_ts, c_ts, o, h, l, c, used_sb = _load_contract_bar_arrays(cdir, tf, sym)
                    except (FileNotFoundError, ValueError):
                        continue
                if used_sb:
                    seg_had_synth = True

                ser_c = build_ohlc_series_from_arrays(
                    symbol=contract_code, timeframe=tf, open_ts=o_ts, open_p=o, high_p=h, low_p=l, close_p=c,
                    cost_spec=spec, close_ts=c_ts, is_24x7=False, has_price_limits=True,
                )
                try:
                    ser_c = slice_ohlc_series_to_close_cutoff(ser_c, cutoff_ts)
                except DataBoundaryViolation:
                    continue

                ew_seg = (ser_c.open_ts >= seg_start_ts) & (ser_c.close_ts <= seg_end_ts)
                if not bool(np.any(ew_seg)):
                    continue
                ser_c = OHLCVSeries(
                    symbol=ser_c.symbol, code=sym, timeframe=ser_c.timeframe, tf_seconds=ser_c.tf_seconds,
                    open_ts=ser_c.open_ts, close_ts=ser_c.close_ts, open=ser_c.open, high=ser_c.high,
                    low=ser_c.low, close=ser_c.close, is_limit_lock=ser_c.is_limit_lock,
                    cost_spec=ser_c.cost_spec, limit_lock_dir=ser_c.limit_lock_dir, eval_window_mask=ew_seg,
                )
                ser_c, _ = _prepend_ratio_anchored_index_warmup(ser_c, idx_by_tf.get(tf), target_pre_bars=600)

                use_1m_sub = tf in ("5m", "10m") and sub_1m_ser is not None
                _scan_single_series_into_builder(
                    builder,
                    ser_c,
                    contract_label=contract_code,
                    cutoff_close_ts=cutoff_ts,
                    upper_cache=upper_map.get(_UPPER_TF_DOM.get(tf, "")),
                    sub_series=(sub_1m_ser if use_1m_sub else sub_5m_ser),
                    sub_cache_for_probe=(sub_1m_cache if (tf in ("5m", "10m", "15m") and sub_1m_cache is not None) else sub_5m_cache),
                    min_stop_ticks=min_stop_ticks,
                )
                del ser_c

            if seg_had_synth:
                builder.audit_counts["segments_synthesized"] += 1
            del df_1m, sub_5m_ser, sub_5m_cache, sub_1m_ser, sub_1m_cache

        del idx_by_tf, upper_map
        gc.collect()

    return builder.build()


def scan_mt4_history(
    mt4_sqlite: Path | str,
    *,
    symbols: Sequence[str] = ("XAUUSD", "OILUSD"),
    timeframes: Sequence[str] = ("30m", "60m", "240m"),
    history_end_date: str = "2024-12-31",
) -> HistoricalEventPool:
    """Scan MT4 `XAUUSD / OILUSD` strictly in `2021-01-01 .. 2024-12-31` (`0` OOT_2025/Vault_2026 consumption)."""
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"MT4 history_end_date={history_end_date} violates <= 2024-12-31 vault lock!")
    end_d = dt.date.fromisoformat(str(history_end_date)[:10]) + dt.timedelta(days=1)
    end_utc = int(dt.datetime(end_d.year, end_d.month, end_d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    if end_utc > MT4_2025_START_UTC:
        raise LeakageGuardError(f"MT4 end_utc={end_utc} exceeds MT4_2025_START_UTC={MT4_2025_START_UTC}")

    db_path = Path(mt4_sqlite)
    builder = _EventPoolBuilder("mt4")

    for sym in symbols:
        sub_5m: OHLCVSeries | None = None
        sub_5m_cache: SubSeriesCache | None = None
        try:
            sub_5m = load_mt4_sqlite_series(
                db_path, sym, "5m", eval_start_ts=MT4_2021_START_UTC, eval_end_ts=end_utc, warmup_bars=0,
            )
            sub_5m_cache = SubSeriesCache.from_series(sub_5m)
        except DataBoundaryViolation:
            sub_5m = None
            sub_5m_cache = None

        needed_uppers = sorted({_UPPER_TF_MT4[tf] for tf in timeframes if tf in _UPPER_TF_MT4})
        upper_map: dict[str, UpperSeriesCache] = {}
        for utf in needed_uppers:
            try:
                user = load_mt4_sqlite_series(
                    db_path, sym, utf, eval_start_ts=MT4_2021_START_UTC, eval_end_ts=end_utc, warmup_bars=300,
                )
                upper_map[utf] = UpperSeriesCache.from_series(user)
                del user
            except DataBoundaryViolation:
                continue

        for tf in timeframes:
            try:
                ser = load_mt4_sqlite_series(
                    db_path, sym, tf, eval_start_ts=MT4_2021_START_UTC, eval_end_ts=end_utc, warmup_bars=600,
                )
            except DataBoundaryViolation:
                continue
            _scan_single_series_into_builder(
                builder,
                ser,
                contract_label=sym,
                cutoff_close_ts=end_utc,
                upper_cache=upper_map.get(_UPPER_TF_MT4.get(tf, "")),
                sub_series=sub_5m,
                sub_cache_for_probe=sub_5m_cache,
            )
            del ser

        del sub_5m, sub_5m_cache, upper_map
        gc.collect()

    return builder.build()


def apply_causal_non_overlap_mask(
    pool: HistoricalEventPool,
    *,
    arm: str = "fixed_2r",
) -> tuple[np.ndarray, dict[str, int]]:
    """Enforce `C-01` single-underlying causal non-overlap across rollover segments per `(underlying_symbol, tf)`.

    Rejected `blocked_limit_lock` orders never occupy a position slot (`C-05`).
    Verifies `same_symbol_open == 0` via exact interval overlap sweep!
    """
    n = pool.n
    if n == 0:
        return np.empty(0, dtype=bool), {"n_admitted": 0, "n_overlap_blocked": 0, "n_limit_blocked": 0, "same_symbol_open_violations": 0}

    if arm == "fixed_2r":
        exit_arr = pool.fixed2r_exit_ts
    elif arm == "step_lock_short" and pool.steplock_exit_ts is not None and pool.steplock_exit_ts.size == n:
        exit_arr = pool.steplock_exit_ts
    else:
        exit_arr = pool.trail3p_exit_ts
    # Map every symbol string to canonical underlying code (C-01 cross-rollover lock: rb2405 == rb2410 -> SHFE.rb)
    canon_sym_by_idx: dict[int, str] = {
        i: normalize_underlying_symbol(s) for i, s in enumerate(pool.symbols)
    }
    canon_ids = np.array([hash(canon_sym_by_idx[int(si)]) for si in pool.sym_idx], dtype=np.int64)
    order = np.lexsort((pool.entry_ts, pool.close_ts, pool.tf_idx, canon_ids))
    admit = np.zeros(n, dtype=bool)
    last_exit: dict[tuple[str, int], int] = {}
    n_limit = 0
    n_overlap = 0

    for idx in order.tolist():
        if bool(pool.blocked_limit_lock[idx]):
            n_limit += 1
            continue
        key = (canon_sym_by_idx[int(pool.sym_idx[idx])], int(pool.tf_idx[idx]))
        prev_ex = last_exit.get(key)
        e_ts = int(pool.entry_ts[idx])
        if prev_ex is not None and e_ts < prev_ex:
            n_overlap += 1
            continue
        admit[idx] = True
        last_exit[key] = int(exit_arr[idx])

    # Explicit independent verification that same_symbol_open_violations == 0
    violations = 0
    check_last: dict[tuple[str, int], int] = {}
    for idx in order.tolist():
        if not admit[idx]:
            continue
        key = (canon_sym_by_idx[int(pool.sym_idx[idx])], int(pool.tf_idx[idx]))
        e_ts = int(pool.entry_ts[idx])
        if key in check_last and e_ts < check_last[key]:
            violations += 1
        check_last[key] = int(exit_arr[idx])

    return admit, {
        "n_admitted": int(np.sum(admit)),
        "n_overlap_blocked": int(n_overlap),
        "n_limit_blocked": int(n_limit),
        "same_symbol_open_violations": int(violations),
    }


def _compute_symbol_concentration_metrics(
    pool: HistoricalEventPool,
    admitted_mask: np.ndarray,
    net_1t_full: np.ndarray,
    net_2t_full: np.ndarray,
) -> dict[str, Any]:
    """Constitutional symbol robustness metrics: ex-Top-2 symbols net R & across-symbol median mean R."""
    m = np.asarray(admitted_mask, dtype=bool)
    if int(np.sum(m)) == 0:
        return {
            "n_active_symbols": 0,
            "n_positive_symbols_2t": 0,
            "ex_top2_symbols_net_1t_r": 0.0,
            "ex_top2_symbols_net_2t_r": 0.0,
            "median_symbol_mean_2t_r": 0.0,
        }
    s_idx = pool.sym_idx[m]
    r1 = net_1t_full[m].astype(np.float64)
    r2 = net_2t_full[m].astype(np.float64)
    uniq_syms = np.unique(s_idx)
    sym_tot_1t: list[float] = []
    sym_tot_2t: list[float] = []
    sym_mean_2t: list[float] = []
    for u in uniq_syms.tolist():
        sm = s_idx == u
        sym_tot_1t.append(float(np.sum(r1[sm])))
        t2 = float(np.sum(r2[sm]))
        sym_tot_2t.append(t2)
        sym_mean_2t.append(float(np.mean(r2[sm])))
    n_act = len(uniq_syms)
    s1_sorted = sorted(sym_tot_1t, reverse=True)
    s2_sorted = sorted(sym_tot_2t, reverse=True)
    ex2_1t = float(sum(s1_sorted[2:])) if n_act > 2 else 0.0
    ex2_2t = float(sum(s2_sorted[2:])) if n_act > 2 else 0.0
    return {
        "n_active_symbols": int(n_act),
        "n_positive_symbols_2t": int(sum(1 for v in sym_tot_2t if v > 0.0)),
        "ex_top2_symbols_net_1t_r": round(ex2_1t, 2),
        "ex_top2_symbols_net_2t_r": round(ex2_2t, 2),
        "median_symbol_mean_2t_r": round(float(np.median(sym_mean_2t)), 4),
    }


def _build_universe_mask(pool: HistoricalEventPool | None, allowed_symbols: Sequence[str]) -> np.ndarray:
    """Boolean mask selecting events whose canonical underlying symbol belongs to `allowed_symbols`."""
    if pool is None or pool.n == 0:
        return np.empty(0, dtype=bool)
    allowed_canon = {normalize_underlying_symbol(s) for s in allowed_symbols}
    ok_by_idx = np.array(
        [normalize_underlying_symbol(s) in allowed_canon for s in pool.symbols],
        dtype=bool,
    )
    return ok_by_idx[pool.sym_idx]


def _summarize_pool_slice(
    pool: HistoricalEventPool,
    mask: np.ndarray,
    admit_2r: np.ndarray,
    admit_trail: np.ndarray,
    admit_steplock: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute multi-horizon, uncapped 48h survival, 2R vs 3p wide-trail vs step-lock, Winsorized_95%, and ex-Top-2 symbol metrics."""
    m = np.asarray(mask, dtype=bool)
    n_raw = int(np.sum(m))
    if n_raw == 0:
        return {"n_events": 0, "n_2r_nonoverlap": 0, "n_trail_nonoverlap": 0}

    m_2r = m & admit_2r
    m_tr = m & admit_trail
    n_2r = int(np.sum(m_2r))
    n_tr = int(np.sum(m_tr))

    horizons_1t = {f"{hr}h": round(float(np.mean(pool.ret_h_1t[m, i])), 4) for i, hr in enumerate(HORIZON_HOURS)}
    horizons_2t = {f"{hr}h": round(float(np.mean(pool.ret_h_2t[m, i])), 4) for i, hr in enumerate(HORIZON_HOURS)}

    f2_1t = pool.fixed2r_net_1t[m_2r].astype(np.float64)
    f2_2t = pool.fixed2r_net_2t[m_2r].astype(np.float64)
    tr_1t = pool.trail3p_net_1t[m_tr].astype(np.float64)
    tr_2t = pool.trail3p_net_2t[m_tr].astype(np.float64)

    sym_conc_2r = _compute_symbol_concentration_metrics(pool, m_2r, pool.fixed2r_net_1t, pool.fixed2r_net_2t)
    sym_conc_tr = _compute_symbol_concentration_metrics(pool, m_tr, pool.trail3p_net_1t, pool.trail3p_net_2t)

    out: dict[str, Any] = {
        "n_events": n_raw,
        "n_2r_nonoverlap": n_2r,
        "n_trail_nonoverlap": n_tr,
        "mean_gap_open_r": (
            round(float(np.mean(pool.gap_open_r[m])), 4)
            if (pool.gap_open_r is not None and pool.gap_open_r.size == pool.n)
            else 0.0
        ),
        "horizon_mean_1t_r": horizons_1t,
        "horizon_mean_2t_r": horizons_2t,
        "survival_48h": {
            "mean_mfe_r": round(float(np.mean(pool.mfe_48h_r[m])), 4),
            "median_mfe_r": round(float(np.median(pool.mfe_48h_r[m])), 4),
            "mean_mae_r": round(float(np.mean(pool.mae_48h_r[m])), 4),
            "p_mfe_ge_3r_before_sl": round(float(np.mean(pool.hit_3r_before_sl[m])), 4),
            "p_fade_1p5r_to_0r": round(float(np.mean(pool.fade_1p5r_to_0r[m])), 4),
            "p_instant_stop": round(float(np.mean(pool.instant_stop[m])), 4),
        },
        "fixed_2r": {
            "n_trades": n_2r,
            "mean_1t_r": round(float(np.mean(f2_1t)), 4) if n_2r > 0 else 0.0,
            "mean_2t_r": round(float(np.mean(f2_2t)), 4) if n_2r > 0 else 0.0,
            "total_1t_r": round(float(np.sum(f2_1t)), 2) if n_2r > 0 else 0.0,
            "total_2t_r": round(float(np.sum(f2_2t)), 2) if n_2r > 0 else 0.0,
            "win_rate_1t": round(float(np.mean(f2_1t > 0.0)), 4) if n_2r > 0 else 0.0,
            "winsorized_95_net_1t_r": round(float(compute_winsorized_top_pct_net_r(f2_1t, top_pct=0.05, cap_r=1.90)), 2) if n_2r > 0 else 0.0,
            "winsorized_95_net_2t_r": round(float(compute_winsorized_top_pct_net_r(f2_2t, top_pct=0.05, cap_r=1.90)), 2) if n_2r > 0 else 0.0,
            **sym_conc_2r,
        },
        "wide_trail_3p": {
            "n_trades": n_tr,
            "mean_1t_r": round(float(np.mean(tr_1t)), 4) if n_tr > 0 else 0.0,
            "mean_2t_r": round(float(np.mean(tr_2t)), 4) if n_tr > 0 else 0.0,
            "total_1t_r": round(float(np.sum(tr_1t)), 2) if n_tr > 0 else 0.0,
            "total_2t_r": round(float(np.sum(tr_2t)), 2) if n_tr > 0 else 0.0,
            "win_rate_1t": round(float(np.mean(tr_1t > 0.0)), 4) if n_tr > 0 else 0.0,
            "winsorized_95_net_1t_r": round(float(compute_winsorized_top_pct_net_r(tr_1t, top_pct=0.05, cap_r=1.90)), 2) if n_tr > 0 else 0.0,
            "winsorized_95_net_2t_r": round(float(compute_winsorized_top_pct_net_r(tr_2t, top_pct=0.05, cap_r=1.90)), 2) if n_tr > 0 else 0.0,
            **sym_conc_tr,
        },
    }

    if (
        admit_steplock is not None
        and pool.steplock_net_1t is not None
        and pool.steplock_net_2t is not None
        and pool.steplock_net_1t.size == pool.n
    ):
        m_sl = m & admit_steplock
        n_sl = int(np.sum(m_sl))
        sl1 = pool.steplock_net_1t[m_sl].astype(np.float64)
        sl2 = pool.steplock_net_2t[m_sl].astype(np.float64)
        sym_conc_sl = _compute_symbol_concentration_metrics(pool, m_sl, pool.steplock_net_1t, pool.steplock_net_2t)
        out["step_lock_short"] = {
            "n_trades": n_sl,
            "mean_1t_r": round(float(np.mean(sl1)), 4) if n_sl > 0 else 0.0,
            "mean_2t_r": round(float(np.mean(sl2)), 4) if n_sl > 0 else 0.0,
            "total_1t_r": round(float(np.sum(sl1)), 2) if n_sl > 0 else 0.0,
            "total_2t_r": round(float(np.sum(sl2)), 2) if n_sl > 0 else 0.0,
            "win_rate_1t": round(float(np.mean(sl1 > 0.0)), 4) if n_sl > 0 else 0.0,
            "winsorized_95_net_1t_r": round(float(compute_winsorized_top_pct_net_r(sl1, top_pct=0.05, cap_r=1.90)), 2) if n_sl > 0 else 0.0,
            "winsorized_95_net_2t_r": round(float(compute_winsorized_top_pct_net_r(sl2, top_pct=0.05, cap_r=1.90)), 2) if n_sl > 0 else 0.0,
            **sym_conc_sl,
        }
    return out


def _purged_5fold_oof_auc(
    X: np.ndarray,
    y: np.ndarray,
    timestamps: np.ndarray,
    *,
    n_folds: int = 5,
    embargo_frac: float = 0.02,
    use_hgb: bool = False,
) -> float:
    """Time-ordered 5-fold Purged OOF ROC-AUC (with chronological embargo gap between train & val)."""
    n = int(y.shape[0])
    if n < 40 or int(np.sum(y == 1)) < 10 or int(np.sum(y == 0)) < 10:
        return 0.5
    order = np.argsort(timestamps, kind="mergesort")
    Xs = np.asarray(X[order], dtype=np.float64)
    ys = np.asarray(y[order], dtype=np.int32)

    fold_sizes = np.full(n_folds, n // n_folds, dtype=np.int64)
    fold_sizes[: n % n_folds] += 1
    bounds = np.concatenate([[0], np.cumsum(fold_sizes)])
    embargo = max(5, int(round(embargo_frac * n)))

    oof_pred = np.full(n, np.nan, dtype=np.float64)
    for f in range(n_folds):
        v0, v1 = int(bounds[f]), int(bounds[f + 1])
        tr_mask = np.ones(n, dtype=bool)
        tr_mask[max(0, v0 - embargo) : min(n, v1 + embargo)] = False
        if int(np.sum(tr_mask)) < 20:
            continue
        y_tr = ys[tr_mask]
        if int(np.sum(y_tr == 1)) < 5 or int(np.sum(y_tr == 0)) < 5:
            continue
        X_tr = Xs[tr_mask]
        X_va = Xs[v0:v1]
        if use_hgb:
            clf = HistGradientBoostingClassifier(max_depth=3, max_iter=80, min_samples_leaf=25, l2_regularization=5.0, random_state=42 + f)
        else:
            clf = LogisticRegression(C=0.25, max_iter=300, random_state=42 + f)
        try:
            clf.fit(X_tr, y_tr)
            oof_pred[v0:v1] = clf.predict_proba(X_va)[:, 1]
        except Exception:
            continue

    valid = np.isfinite(oof_pred)
    if int(np.sum(valid)) < 20 or len(set(ys[valid].tolist())) < 2:
        return 0.5
    return float(roc_auc_score(ys[valid], oof_pred[valid]))


def build_track2_truth_audit(
    model: FittedAtlasModel,
    track1_summary: Mapping[str, Any],
    *,
    dom_index_pool: HistoricalEventPool,
    dom_contract_pool: HistoricalEventPool | None,
    mt4_pool: HistoricalEventPool | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run Track 2 dual-track truth audit, Three Quadrants matrix, and Runner vs Fade vs Stop diagnostics.

    Strictly verifies `< 2025-01-01` across all input pools (raises `LeakageGuardError` if breached).
    Returns `(three_quadrants_summary, runner_vs_fade_diagnostics)`.
    """
    assert_no_post_2024_timestamps(dom_index_pool.close_ts, context="track2_dom_index")
    if dom_contract_pool is not None:
        assert_no_post_2024_timestamps(dom_contract_pool.close_ts, context="track2_dom_contract")
    if mt4_pool is not None:
        assert_no_post_2024_timestamps(mt4_pool.close_ts, markets=["mt4"] * mt4_pool.n, context="track2_mt4")

    def _project_pool(pool: HistoricalEventPool | None) -> dict[str, Any]:
        if pool is None or pool.n == 0:
            return {
                "pool": pool,
                "Z": np.empty((0, 18)),
                "labels": np.empty(0, dtype=np.int32),
                "d2": np.empty(0),
                "admit_2r": np.empty(0, dtype=bool),
                "admit_tr": np.empty(0, dtype=bool),
                "admit_sl": None,
                "c01_2r": {},
                "c01_tr": {},
                "mask_all15": np.empty(0, dtype=bool),
                "mask_ex_go25": np.empty(0, dtype=bool),
                "mask_core28": np.empty(0, dtype=bool),
            }
        Z = model.scaler.transform(pool.features_18.astype(np.float64))
        lbl, _, d2, _ = model.predict_with_mahalanobis(Z)
        a2r, c01_2r = apply_causal_non_overlap_mask(pool, arm="fixed_2r")
        atr, c01_tr = apply_causal_non_overlap_mask(pool, arm="wide_trail_3p")
        asl: np.ndarray | None = None
        if pool.steplock_exit_ts is not None and pool.steplock_exit_ts.size == pool.n:
            asl, _ = apply_causal_non_overlap_mask(pool, arm="step_lock_short")
        return {
            "pool": pool,
            "Z": Z,
            "labels": lbl,
            "d2": d2,
            "admit_2r": a2r,
            "admit_tr": atr,
            "admit_sl": asl,
            "c01_2r": c01_2r,
            "c01_tr": c01_tr,
            "mask_all15": _build_universe_mask(pool, CONSTITUTIONAL_ALL_15),
            "mask_ex_go25": _build_universe_mask(pool, EX_GOLD_OIL_25),
            "mask_core28": _build_universe_mask(pool, ARCHIVE_CORE_28),
        }

    p_idx = _project_pool(dom_index_pool)
    p_con = _project_pool(dom_contract_pool)
    p_mt4 = _project_pool(mt4_pool)

    # Overall track summaries + by timeframe (with optional symbol-universe mask)
    def _track_overall(proj: dict[str, Any], base_mask: np.ndarray | None = None) -> dict[str, Any]:
        pool: HistoricalEventPool | None = proj["pool"]
        if pool is None or pool.n == 0:
            return {"n_events": 0}
        all_m = np.ones(pool.n, dtype=bool) if base_mask is None else np.asarray(base_mask, dtype=bool)
        if not bool(np.any(all_m)):
            return {"n_events": 0}
        by_tf = {}
        for t_i, tf_name in enumerate(pool.timeframes):
            by_tf[tf_name] = _summarize_pool_slice(
                pool, all_m & (pool.tf_idx == t_i), proj["admit_2r"], proj["admit_tr"], proj["admit_sl"]
            )
        return {
            "overall": _summarize_pool_slice(pool, all_m, proj["admit_2r"], proj["admit_tr"], proj["admit_sl"]),
            "by_timeframe": by_tf,
            "c01_nonoverlap_2r": proj["c01_2r"],
            "c01_nonoverlap_trail3p": proj["c01_tr"],
            "audit_counts": pool.audit_counts,
        }

    overall_idx = _track_overall(p_idx, p_idx["mask_core28"] if bool(np.any(p_idx["mask_core28"])) else None)
    overall_con = _track_overall(p_con, p_con["mask_core28"] if bool(np.any(p_con["mask_core28"])) else None)
    overall_con_all15 = _track_overall(p_con, p_con["mask_all15"]) if (dom_contract_pool is not None and bool(np.any(p_con["mask_all15"]))) else {"n_events": 0}
    overall_con_ex25 = _track_overall(p_con, p_con["mask_ex_go25"]) if (dom_contract_pool is not None and bool(np.any(p_con["mask_ex_go25"]))) else {"n_events": 0}
    overall_mt4 = _track_overall(p_mt4)

    # Per-cluster dual-track truth table & Three Quadrants classification
    t1_by_k = {int(c["cluster_id"]): c for c in track1_summary.get("clusters", [])}
    cluster_rows: list[dict[str, Any]] = []
    quadrant_1: list[dict[str, Any]] = []
    quadrant_2: list[dict[str, Any]] = []
    quadrant_3: list[dict[str, Any]] = []

    idx_u_mask = p_idx["mask_core28"] if bool(np.any(p_idx["mask_core28"])) else np.ones(dom_index_pool.n, dtype=bool)
    con_u_mask = (
        p_con["mask_core28"]
        if (dom_contract_pool is not None and bool(np.any(p_con["mask_core28"])))
        else (np.ones(dom_contract_pool.n, dtype=bool) if dom_contract_pool is not None else np.empty(0, dtype=bool))
    )

    for k in range(model.k_opt):
        t1_c = t1_by_k.get(k, {})
        m_idx = ((p_idx["labels"] == k) & idx_u_mask) if dom_index_pool.n > 0 else np.empty(0, dtype=bool)
        s_idx = _summarize_pool_slice(dom_index_pool, m_idx, p_idx["admit_2r"], p_idx["admit_tr"], p_idx["admit_sl"]) if dom_index_pool.n > 0 else {"n_events": 0}

        if dom_contract_pool is not None and dom_contract_pool.n > 0:
            m_con_raw = p_con["labels"] == k
            s_con = _summarize_pool_slice(dom_contract_pool, m_con_raw & con_u_mask, p_con["admit_2r"], p_con["admit_tr"], p_con["admit_sl"])
            s_con_all15 = (
                _summarize_pool_slice(dom_contract_pool, m_con_raw & p_con["mask_all15"], p_con["admit_2r"], p_con["admit_tr"], p_con["admit_sl"])
                if bool(np.any(p_con["mask_all15"]))
                else {"n_events": 0}
            )
            s_con_ex25 = (
                _summarize_pool_slice(dom_contract_pool, m_con_raw & p_con["mask_ex_go25"], p_con["admit_2r"], p_con["admit_tr"], p_con["admit_sl"])
                if bool(np.any(p_con["mask_ex_go25"]))
                else {"n_events": 0}
            )
            # Also slice 60m+120m medium/large TFs on All_15 (excluding 15m/30m friction drag)
            tf_labels_con = dom_contract_pool.timeframe_labels()
            m_60_120 = np.isin(tf_labels_con, ["60m", "120m", "240m"])
            s_con_all15_60_120 = (
                _summarize_pool_slice(
                    dom_contract_pool,
                    m_con_raw & p_con["mask_all15"] & m_60_120,
                    p_con["admit_2r"],
                    p_con["admit_tr"],
                    p_con["admit_sl"],
                )
                if bool(np.any(p_con["mask_all15"] & m_60_120))
                else {"n_events": 0}
            )
        else:
            s_con = {"n_events": 0}
            s_con_all15 = {"n_events": 0}
            s_con_ex25 = {"n_events": 0}
            s_con_all15_60_120 = {"n_events": 0}

        if mt4_pool is not None and mt4_pool.n > 0:
            m_mt4 = p_mt4["labels"] == k
            s_mt4 = _summarize_pool_slice(mt4_pool, m_mt4, p_mt4["admit_2r"], p_mt4["admit_tr"], p_mt4["admit_sl"])
        else:
            s_mt4 = {"n_events": 0}

        # Contract / index retention on 2R & wide_trail_3p (1t)
        idx_2r_1t = float(s_idx.get("fixed_2r", {}).get("mean_1t_r", 0.0))
        con_2r_1t = float(s_con.get("fixed_2r", {}).get("mean_1t_r", 0.0))
        idx_tr_1t = float(s_idx.get("wide_trail_3p", {}).get("mean_1t_r", 0.0))
        con_tr_1t = float(s_con.get("wide_trail_3p", {}).get("mean_1t_r", 0.0))
        ret_2r = round(con_2r_1t / idx_2r_1t, 4) if abs(idx_2r_1t) > 1e-6 else None
        ret_tr = round(con_tr_1t / idx_tr_1t, 4) if abs(idx_tr_1t) > 1e-6 else None

        # Primary real-contract 2t expectancy + strict Q1 gate (`v6.0.3` Fix #4: eliminates false-Q1 C3!)
        use_con = s_con.get("n_events", 0) > 0
        pri_src = s_con_all15 if s_con_all15.get("n_events", 0) >= 30 else (s_con if use_con else s_idx)
        pri_2r_2t = float(pri_src.get("fixed_2r", {}).get("mean_2t_r", 0.0))
        pri_tr_2t = float(pri_src.get("wide_trail_3p", {}).get("mean_2t_r", 0.0))
        best_dom_2t = max(pri_2r_2t, pri_tr_2t)
        mt4_2r_2t = float(s_mt4.get("fixed_2r", {}).get("mean_2t_r", 0.0)) if s_mt4.get("n_events", 0) > 0 else None
        mt4_tr_2t = float(s_mt4.get("wide_trail_3p", {}).get("mean_2t_r", 0.0)) if s_mt4.get("n_events", 0) > 0 else None
        best_mt4_2t = max(mt4_2r_2t, mt4_tr_2t) if (mt4_2r_2t is not None and mt4_tr_2t is not None) else None

        # Require >= 70% contract-to-index retention whenever real-contract & positive index baseline exist, AND strict MT4 > 0
        ret_ok = True
        if use_con and idx_tr_1t > 0.01 and ret_tr is not None and pri_tr_2t >= pri_2r_2t:
            ret_ok = bool(ret_tr >= 0.70)
        elif use_con and idx_2r_1t > 0.01 and ret_2r is not None and pri_2r_2t > pri_tr_2t:
            ret_ok = bool(ret_2r >= 0.70)

        man_share = float(t1_c.get("manual_share", 0.0))
        sh_share = float(t1_c.get("shadow_share", 0.0))
        if best_dom_2t > 0.0 and ret_ok and (best_mt4_2t is None or best_mt4_2t > 0.0):
            quad = "Q1_CORE_GOLDMINE" if man_share >= 0.08 else "Q3_MACHINE_DISCOVERED_GOLDMINE"
        else:
            quad = "Q2_ILLUSION_OR_NOISE_BAN"

        row = {
            "cluster_id": int(k),
            "quadrant": quad,
            "portrait_cn": t1_c.get("portrait_cn", ""),
            "n_manual": int(t1_c.get("n_manual", 0)),
            "manual_share": man_share,
            "n_shadow": int(t1_c.get("n_shadow", 0)),
            "shadow_share": sh_share,
            "domestic_index": s_idx,
            "domestic_contract": s_con,
            "domestic_contract_all15": s_con_all15,
            "domestic_contract_all15_60m_120m": s_con_all15_60_120,
            "domestic_contract_ex_gold_oil_25": s_con_ex25,
            "mt4": s_mt4,
            "contract_to_index_retention_2r_1t": ret_2r,
            "contract_to_index_retention_trail3p_1t": ret_tr,
            "retention_gate_70pct_pass": bool(ret_ok),
            "best_domestic_2t_r": round(best_dom_2t, 4),
            "best_mt4_2t_r": (None if best_mt4_2t is None else round(best_mt4_2t, 4)),
        }
        cluster_rows.append(row)
        if quad == "Q1_CORE_GOLDMINE":
            quadrant_1.append(row)
        elif quad == "Q2_ILLUSION_OR_NOISE_BAN":
            quadrant_2.append(row)
        else:
            quadrant_3.append(row)

    # Quadrant III Discovery: mine un-drawn historical regions outside manual envelope (`d^2 > chi2(18, 0.90)`)
    undrawn_discoveries: list[dict[str, Any]] = []
    ref_proj = p_con if (dom_contract_pool is not None and dom_contract_pool.n > 0) else p_idx
    ref_pool: HistoricalEventPool = ref_proj["pool"]
    if ref_pool is not None and ref_pool.n >= 200:
        out_mask = ref_proj["d2"] > CHI2_18_900
        n_out = int(np.sum(out_mask))
        if n_out >= 120:
            Z_out = ref_proj["Z"][out_mask]
            # Fit compact 3-cluster GMM on un-drawn region to surface any neglected goldmines
            k_bg = 3 if n_out >= 300 else 2
            gmm_bg = GaussianMixture(n_components=k_bg, covariance_type="diag", reg_covar=1e-2, n_init=3, random_state=42)
            bg_lbl = gmm_bg.fit_predict(Z_out)
            out_indices = np.where(out_mask)[0]
            for j_bg in range(k_bg):
                sub_mask = np.zeros(ref_pool.n, dtype=bool)
                sub_mask[out_indices[bg_lbl == j_bg]] = True
                st_bg = _summarize_pool_slice(ref_pool, sub_mask, ref_proj["admit_2r"], ref_proj["admit_tr"])
                # Also project MT4 events outside manual envelope into this bg cluster
                mt4_bg_st: dict[str, Any] = {"n_events": 0}
                if mt4_pool is not None and mt4_pool.n > 0:
                    mt4_out = p_mt4["d2"] > CHI2_18_900
                    if bool(np.any(mt4_out)):
                        mt4_bg_pred = gmm_bg.predict(p_mt4["Z"][mt4_out])
                        mt4_sub = np.zeros(mt4_pool.n, dtype=bool)
                        mt4_sub[np.where(mt4_out)[0][mt4_bg_pred == j_bg]] = True
                        mt4_bg_st = _summarize_pool_slice(mt4_pool, mt4_sub, p_mt4["admit_2r"], p_mt4["admit_tr"])
                b_dom = max(
                    float(st_bg.get("fixed_2r", {}).get("mean_2t_r", 0.0)),
                    float(st_bg.get("wide_trail_3p", {}).get("mean_2t_r", 0.0)),
                )
                b_mt4 = (
                    max(
                        float(mt4_bg_st.get("fixed_2r", {}).get("mean_2t_r", 0.0)),
                        float(mt4_bg_st.get("wide_trail_3p", {}).get("mean_2t_r", 0.0)),
                    )
                    if mt4_bg_st.get("n_events", 0) > 0
                    else None
                )
                c_bg = gmm_bg.means_[j_bg]
                top_dims = np.argsort(np.abs(c_bg))[::-1][:3]
                portrait = " / ".join(f"{CORE_18_CN_LABELS[CORE_18_FEATURE_NAMES[d]]}({c_bg[d]:+.2f})" for d in top_dims)
                disc = {
                    "undrawn_cluster_id": f"BG_{j_bg}",
                    "portrait_cn": portrait,
                    "domestic_stats": st_bg,
                    "mt4_stats": mt4_bg_st,
                    "best_domestic_2t_r": round(b_dom, 4),
                    "best_mt4_2t_r": (None if b_mt4 is None else round(b_mt4, 4)),
                    "is_goldmine_candidate": bool(b_dom > 0.02 and (b_mt4 is None or b_mt4 > 0.0)),
                }
                undrawn_discoveries.append(disc)
                if disc["is_goldmine_candidate"]:
                    quadrant_3.append(disc)

    # ---------------- Runner vs Fade vs Stop Diagnostics ----------------
    def _runner_fade_anatomy(proj: dict[str, Any], name: str) -> dict[str, Any]:
        pool: HistoricalEventPool | None = proj["pool"]
        if pool is None or pool.n < 60:
            return {"pool": name, "n_events": 0}
        Z = proj["Z"]
        run_m = pool.hit_3r_before_sl
        fade_m = pool.fade_1p5r_to_0r & (~run_m)
        stop_m = pool.instant_stop

        # Feature Cohen's d: Runner vs Stop, Runner vs Fade
        rs_effects: list[dict[str, Any]] = []
        rf_effects: list[dict[str, Any]] = []
        for j, fname in enumerate(CORE_18_FEATURE_NAMES):
            def _cohen_d(m_a: np.ndarray, m_b: np.ndarray) -> float:
                if int(np.sum(m_a)) < 10 or int(np.sum(m_b)) < 10:
                    return 0.0
                xa, xb = Z[m_a, j], Z[m_b, j]
                sd = float(np.sqrt(0.5 * (np.var(xa) + np.var(xb))))
                return float((np.mean(xa) - np.mean(xb)) / max(sd, 1e-6))

            d_rs = _cohen_d(run_m, stop_m)
            d_rf = _cohen_d(run_m, fade_m)
            rs_effects.append({"feature": fname, "cn_name": CORE_18_CN_LABELS[fname], "cohen_d": round(d_rs, 4)})
            rf_effects.append({"feature": fname, "cn_name": CORE_18_CN_LABELS[fname], "cohen_d": round(d_rf, 4)})

        rs_effects.sort(key=lambda r: -abs(r["cohen_d"]))
        rf_effects.sort(key=lambda r: -abs(r["cohen_d"]))

        # 5-fold Purged OOF AUC: Block I (6D) vs Full 18D (Logistic & HGB)
        # Task 1: Runner vs Stop; Task 2: Runner vs Fade
        def _eval_pair_auc(m_pos: np.ndarray, m_neg: np.ndarray) -> dict[str, Any]:
            sel = m_pos | m_neg
            n_s = int(np.sum(sel))
            if n_s < 60:
                return {"n": n_s, "auc_6d_log": 0.5, "auc_18d_log": 0.5, "delta_auc_log": 0.0, "auc_6d_hgb": 0.5, "auc_18d_hgb": 0.5, "delta_auc_hgb": 0.0}
            X_sub = Z[sel]
            y_sub = m_pos[sel].astype(np.int32)
            t_sub = pool.close_ts[sel]
            # Subsample deterministically if huge (> 40k) for M1 speed without breaking time order
            if n_s > 40000:
                step = max(1, n_s // 40000)
                X_sub, y_sub, t_sub = X_sub[::step], y_sub[::step], t_sub[::step]
            a6_l = _purged_5fold_oof_auc(X_sub[:, :6], y_sub, t_sub, use_hgb=False)
            a18_l = _purged_5fold_oof_auc(X_sub, y_sub, t_sub, use_hgb=False)
            a6_h = _purged_5fold_oof_auc(X_sub[:, :6], y_sub, t_sub, use_hgb=True)
            a18_h = _purged_5fold_oof_auc(X_sub, y_sub, t_sub, use_hgb=True)
            return {
                "n": int(y_sub.shape[0]),
                "n_pos": int(np.sum(y_sub == 1)),
                "n_neg": int(np.sum(y_sub == 0)),
                "auc_6d_log": round(a6_l, 4),
                "auc_18d_log": round(a18_l, 4),
                "delta_auc_log": round(a18_l - a6_l, 4),
                "auc_6d_hgb": round(a6_h, 4),
                "auc_18d_hgb": round(a18_h, 4),
                "delta_auc_hgb": round(a18_h - a6_h, 4),
            }

        by_cluster_auc: list[dict[str, Any]] = []
        for k in range(model.k_opt):
            cm = proj["labels"] == k
            by_cluster_auc.append(
                {
                    "cluster_id": int(k),
                    "n_events": int(np.sum(cm)),
                    "p_runner": round(float(np.mean(run_m[cm])), 4) if np.any(cm) else 0.0,
                    "p_fade": round(float(np.mean(fade_m[cm])), 4) if np.any(cm) else 0.0,
                    "p_stop": round(float(np.mean(stop_m[cm])), 4) if np.any(cm) else 0.0,
                    "runner_vs_stop": _eval_pair_auc(run_m & cm, stop_m & cm),
                    "runner_vs_fade": _eval_pair_auc(run_m & cm, fade_m & cm),
                }
            )

        return {
            "pool": name,
            "n_events": pool.n,
            "counts": {
                "n_runner": int(np.sum(run_m)),
                "n_fade": int(np.sum(fade_m)),
                "n_stop": int(np.sum(stop_m)),
            },
            "overall_runner_vs_stop": _eval_pair_auc(run_m, stop_m),
            "overall_runner_vs_fade": _eval_pair_auc(run_m, fade_m),
            "top_effects_runner_vs_stop": rs_effects[:10],
            "top_effects_runner_vs_fade": rf_effects[:10],
            "by_cluster": by_cluster_auc,
        }

    rf_dom_con = _runner_fade_anatomy(p_con, "domestic_contract") if (dom_contract_pool is not None and dom_contract_pool.n > 0) else _runner_fade_anatomy(p_idx, "domestic_index")
    rf_dom_idx = _runner_fade_anatomy(p_idx, "domestic_index")
    rf_mt4 = _runner_fade_anatomy(p_mt4, "mt4") if (mt4_pool is not None and mt4_pool.n > 0) else {"pool": "mt4", "n_events": 0}

    three_quadrants_summary = {
        "schema": "self_learner_v603_track2_three_quadrants_summary",
        "execution_fill_mode": "next_open_with_c05_deferral_and_close_clamped_trail",
        "overall_tracks": {
            "domestic_index": overall_idx,
            "domestic_contract": overall_con,
            "domestic_contract_all15": overall_con_all15,
            "domestic_contract_ex_gold_oil_25": overall_con_ex25,
            "mt4": overall_mt4,
        },
        "clusters_dual_track": cluster_rows,
        "three_quadrants": {
            "Q1_CORE_GOLDMINE_ids": [r["cluster_id"] for r in quadrant_1],
            "Q2_ILLUSION_OR_NOISE_BAN_ids": [r["cluster_id"] for r in quadrant_2],
            "Q3_MACHINE_DISCOVERED_GOLDMINE_ids": [r.get("cluster_id", r.get("undrawn_cluster_id")) for r in quadrant_3],
        },
        "undrawn_region_discoveries": undrawn_discoveries,
    }

    runner_vs_fade_diagnostics = {
        "schema": "self_learner_v603_track2_runner_vs_fade_diagnostics",
        "primary_domestic": rf_dom_con,
        "domestic_index": rf_dom_idx,
        "mt4": rf_mt4,
    }
    return three_quadrants_summary, runner_vs_fade_diagnostics


def audit_short_tf_5m10m_and_shadow_wins(
    model: FittedAtlasModel,
    *,
    short_tf_contract_pool: HistoricalEventPool | None,
    shadow_records: Sequence[Any] = (),
    outcome_side_table: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Dedicated `v6.0.3` anatomy of `3m~10m` short-timeframe profitable shadow signals &
    `2021–2024` `All_15` (`LowCost6` vs `Other9`) `5m/10m` real-contract `next_open` verification.

    Strictly read-only diagnostic join on `outcome_side_table` for forward shadow signals;
    historical verification strictly enforces `close_ts < 2025-01-01`.
    """
    # Part 1: Forward Shadow & Incubator `3m/5m/10m` Win vs Loss 18D Geometric Contrast
    short_tfs = {"3m", "5m", "10m"}
    side_tbl = outcome_side_table or {}
    win_Z: list[np.ndarray] = []
    loss_Z: list[np.ndarray] = []
    by_strat: dict[str, dict[str, Any]] = {}

    if shadow_records:
        X_all = np.vstack([r.features_18 for r in shadow_records])
        Z_all = model.scaler.transform(X_all)
        lbl_all, _, _, _ = model.predict_with_mahalanobis(Z_all)
        for i, rec in enumerate(shadow_records):
            if rec.timeframe not in short_tfs:
                continue
            diag = side_tbl.get(rec.record_id)
            if diag is None or diag.get("is_positive") is None:
                continue
            # Prefer closed trades for settled win/loss contrast; include all if closed flag absent
            is_pos = bool(diag["is_positive"])
            r_val = float(diag.get("primary_net_r") or 0.0)
            st = rec.strategy_tag
            bucket = by_strat.setdefault(
                st,
                {
                    "strategy_tag": st,
                    "native_fms": list(rec.fms),
                    "n_signals": 0,
                    "n_win": 0,
                    "n_loss": 0,
                    "sum_net_r": 0.0,
                    "cluster_counts": {f"C{k}": 0 for k in range(model.k_opt)},
                    "win_cluster_counts": {f"C{k}": 0 for k in range(model.k_opt)},
                },
            )
            bucket["n_signals"] += 1
            bucket["sum_net_r"] = round(float(bucket["sum_net_r"]) + r_val, 2)
            ck = f"C{int(lbl_all[i])}"
            bucket["cluster_counts"][ck] += 1
            if is_pos:
                bucket["n_win"] += 1
                bucket["win_cluster_counts"][ck] += 1
                win_Z.append(Z_all[i])
            else:
                bucket["n_loss"] += 1
                loss_Z.append(Z_all[i])

    win_vs_loss_18d: list[dict[str, Any]] = []
    if len(win_Z) >= 10 and len(loss_Z) >= 10:
        Zw = np.vstack(win_Z)
        Zl = np.vstack(loss_Z)
        for j, fname in enumerate(CORE_18_FEATURE_NAMES):
            xw, xl = Zw[:, j], Zl[:, j]
            sd = float(np.sqrt(0.5 * (np.var(xw) + np.var(xl))))
            d_eff = float((np.mean(xw) - np.mean(xl)) / max(sd, 1e-6))
            win_vs_loss_18d.append(
                {
                    "feature": fname,
                    "cn_name": CORE_18_CN_LABELS[fname],
                    "win_mean_z": round(float(np.mean(xw)), 4),
                    "loss_mean_z": round(float(np.mean(xl)), 4),
                    "cohen_d_win_minus_loss": round(d_eff, 4),
                }
            )
        win_vs_loss_18d.sort(key=lambda x: -abs(x["cohen_d_win_minus_loss"]))

    strat_rows = sorted(by_strat.values(), key=lambda r: -float(r["sum_net_r"]))
    for sr in strat_rows:
        n_s = max(1, int(sr["n_signals"]))
        sr["win_rate"] = round(float(sr["n_win"]) / float(n_s), 4)
        sr["mean_net_r"] = round(float(sr["sum_net_r"]) / float(n_s), 4)

    # Part 2: 2021–2024 `All_15` `5m/10m` Real-Contract `next_open` Verification (`LowCost6` vs `Other9`)
    hist_verdict: dict[str, Any] = {"enabled": False, "n_events": 0}
    if short_tf_contract_pool is not None and short_tf_contract_pool.n > 0:
        pool = short_tf_contract_pool
        assert_no_post_2024_timestamps(pool.close_ts, context="short_tf_5m10m_contract_pool")
        Z_s = model.scaler.transform(pool.features_18.astype(np.float64))
        lbl_s, _, _, _ = model.predict_with_mahalanobis(Z_s)
        a2r, _ = apply_causal_non_overlap_mask(pool, arm="fixed_2r")
        atr, _ = apply_causal_non_overlap_mask(pool, arm="wide_trail_3p")
        asl, _ = apply_causal_non_overlap_mask(pool, arm="step_lock_short")

        m_lc6 = _build_universe_mask(pool, LOWCOST6_SYMBOLS)
        m_other9 = _build_universe_mask(pool, [s for s in CONSTITUTIONAL_ALL_15 if s not in LOWCOST6_SYMBOLS])
        m_stop14 = pool.stop_ticks >= 14.0
        m_low_cr = (
            (pool.cost_1t_r_arr <= 0.18)
            if (pool.cost_1t_r_arr is not None and pool.cost_1t_r_arr.size == pool.n)
            else m_stop14
        )
        # Native (5, 10, 20) fast micro-valley gear index (0 in WIDE_APERTURE_LADDERS)
        fms510_idx = next((i for i, lad in enumerate(pool.ladders) if tuple(lad) == (5, 10, 20)), 0)
        m_gear510 = pool.ladder_idx == fms510_idx

        by_cluster_lc6: list[dict[str, Any]] = []
        for k in range(model.k_opt):
            mk = (lbl_s == k) & m_lc6 & m_stop14 & m_low_cr
            by_cluster_lc6.append(
                {
                    "cluster_id": int(k),
                    "stats": _summarize_pool_slice(pool, mk, a2r, atr, asl),
                }
            )

        hist_verdict = {
            "enabled": True,
            "window": "2021-01-01..2024-12-31",
            "n_events": int(pool.n),
            "subbar_incomplete_1m": int(pool.audit_counts.get("subbar_incomplete_count", 0)),
            "all15_unfiltered_ge8t": _summarize_pool_slice(pool, np.ones(pool.n, dtype=bool), a2r, atr, asl),
            "all15_stop_ge14t_low_cr18": _summarize_pool_slice(pool, m_stop14 & m_low_cr, a2r, atr, asl),
            "lowcost6_stop_ge14t_low_cr18": _summarize_pool_slice(pool, m_lc6 & m_stop14 & m_low_cr, a2r, atr, asl),
            "lowcost6_gear510_stop_ge14t_low_cr18": _summarize_pool_slice(
                pool, m_lc6 & m_gear510 & m_stop14 & m_low_cr, a2r, atr, asl
            ),
            "other9_stop_ge14t_low_cr18": _summarize_pool_slice(pool, m_other9 & m_stop14 & m_low_cr, a2r, atr, asl),
            "other9_unfiltered_ge8t": _summarize_pool_slice(pool, m_other9, a2r, atr, asl),
            "by_timeframe_lc6_ge14t": {
                tf_n: _summarize_pool_slice(pool, (pool.tf_idx == t_i) & m_lc6 & m_stop14 & m_low_cr, a2r, atr, asl)
                for t_i, tf_n in enumerate(pool.timeframes)
            },
            "by_cluster_lc6_ge14t": by_cluster_lc6,
        }

    return {
        "schema": "self_learner_v603_short_tf_5m10m_anatomy",
        "forward_3m_10m_shadow_summary": {
            "n_win_signals": len(win_Z),
            "n_loss_signals": len(loss_Z),
            "top_18d_win_vs_loss_contrast": win_vs_loss_18d[:10],
            "by_strategy": strat_rows,
        },
        "historical_2021_2024_5m10m_real_contract_audit": hist_verdict,
    }
