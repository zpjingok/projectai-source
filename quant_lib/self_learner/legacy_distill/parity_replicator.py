"""Three-Tier Legacy Parity Replicator & Real-Contract Execution Bridge (WO-02 / Route-B).

Produces three strictly separated ledgers for legacy shadow/incubator strategies
(`S-B1_StepBE_W25` Priority 1; `Evo2 v2` = `cand_scurve_evo2_full_routed_v2` Priority 2):

  - **Tier-1 `Legacy`**: Original shadow / incubator code on `2023–2024` identical domestic index bars.
  - **Tier-2 `Replica`**: Modularized `quant_lib` blocks on the exact same `2023–2024` input bars.
    Hard parity gate (raises `ParityGateFailureError` and blocks downstream execution if breached):
      * signal_time_match_rate == 100.0%
      * side_match_rate == 100.0%
      * max_init_sl_error < 1e-8
      * per_bar_trailing_stop_match_rate >= 99.5%
      * exit_reason_match_rate >= 99.5%
    Every discrepancy (including empty diff audit) is written to `runs/wo02_parity_diff.json`.
  - **Tier-3 `Tradable`**: Keeps verified strategy blocks untouched; switches ONLY the execution
    chassis to domestic real main single contracts (`CONSTITUTIONAL_ALL_15`, zero `SHFE.au`/`SHFE.ag`),
    `next_open` fill (`C-05` limit-lock check), `D-75` `5m` sub-bar arbitration, bilateral fee + `1t/2t`
    slippage, natural same-contract rollover settlement (zero price stitching), Warmup Hard Lock
    (`bar_open_ts >= active_segment_start_ts`), and causal account peak margin `<= 80%`.

All data access is physically locked to `<= 2024-12-31` (`DESIGN_2025_START_TS = 1735689600`).
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import math
import sys
import warnings
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

import numpy as np

from e08_backtest import core_v1 as core
from quant_lib.entries.sb1_trend_pullback import (
    SB1Config,
    WarmupSignalLeakError,
    assert_no_warmup_signals,
    prepare_sb1_context,
    scan_sb1_raw_candidates,
)
from quant_lib.exits.step_be_ch3 import (
    StepBECh3Config,
    compute_shadow_atr14,
    simulate_step_be_ch3_causal,
    simulate_step_be_ch3_tradable,
)
from quant_lib.self_learner.archive_audit import (
    _load_contract_bar_arrays,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    OHLCVSeries,
    PROJECT_ROOT,
    SHANGHAI_UTC_OFFSET_SEC,
    build_ohlc_series_from_arrays,
    clamp_session_close_ts,
    get_or_build_cost_spec,
    load_cost_specs,
    load_tq_archive_series,
    normalize_code,
    slice_ohlc_series_to_close_cutoff,
)
from quant_lib.self_learner.exit_learner import (
    _calibrate_subbar_break_profile,
    _verify_subbar_slice_integrity,
    compute_winsorized_top_pct_net_r,
    is_next_open_blocked_by_limit_lock,
    normalize_underlying_symbol,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    _defer_adverse_limit_lock_exit,
)
from quant_lib.self_learner.phase3_atlas.sample_atlas import assert_no_post_2024_timestamps
from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import resolve_strategy_adapter
from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache

DEFAULT_ARCHIVE_ROOT: Path = PROJECT_ROOT / "market-data" / "tq-pro-archive"
DEFAULT_PARITY_DIFF_PATH: Path = PROJECT_ROOT / "runs" / "wo02_parity_diff.json"

TS_2016_START: int = _parse_date_wall_start("2016-01-01")
TS_2023_START: int = _parse_date_wall_start("2023-01-01")
TS_2025_START: int = int(DESIGN_2025_START_TS)

TF_PRIORITY_DESC: dict[str, int] = {
    "2d": 0,
    "1d": 1,
    "240m": 2,
    "120m": 3,
    "60m": 4,
    "30m": 5,
    "15m": 6,
    "10m": 7,
    "5m": 8,
    "3m": 9,
}


class ParityGateFailureError(RuntimeError):
    """Raised when Tier-2 `Replica` breaches the WO-02 hard parity gate vs Tier-1 `Legacy`."""


@dataclass(frozen=True)
class PortfolioPolicyConfig:
    """Account risk & peak margin admission policy (`A0_K1_1R` + `<= 80%` peak margin cap)."""

    init_equity_rmb: float = 1_000_000.0
    risk_pct_per_trade: float = 0.005  # 1R = 5,000 RMB at 1M equity
    margin_rate: float = 0.12
    max_margin_pct: float = 0.80       # Hard <= 80% account margin utilization cap
    k1_per_symbol: bool = True
    k1_release_on_breakeven: bool = True
    enforce_margin_cap: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MainContractSegment:
    """One pre-2025 real main-contract segment with strictly isolated warmup prefix & 5m sub-bars."""

    symbol: str
    contract_id: str
    timeframe: str
    dom_start_date: str
    dom_end_date: str
    series: OHLCVSeries
    sub_series: OHLCVSeries | None
    sub_profile: tuple[float, frozenset[int], int, int] | None
    bars_dicts: list[dict[str, Any]]
    active_segment_start_ts: int
    active_segment_end_excl: int
    n_warmup_bars: int
    n_eval_bars: int
    n_post_main_bars: int
    synth_source: str
    n_index_warmup_prepended: int = 0


def _wall_ts_to_iso(ts_wall: int) -> str:
    return dt.datetime.fromtimestamp(int(ts_wall), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _series_to_bar_dicts(ser: OHLCVSeries, *, include_trading_date: bool = False) -> list[dict[str, Any]]:
    """Convert `OHLCVSeries` to shadow/incubator bar dicts preserving exact open_ts and close_ts."""
    out: list[dict[str, Any]] = []
    for i in range(ser.n):
        o_ts = int(ser.open_ts[i])
        c_ts = int(ser.close_ts[i])
        d_row: dict[str, Any] = {
            "time": o_ts,
            "close_time": c_ts,
            "source_time": _wall_ts_to_iso(o_ts),
            "open": float(ser.open[i]),
            "high": float(ser.high[i]),
            "low": float(ser.low[i]),
            "close": float(ser.close[i]),
            "is_complete": True,
            "gap_before": False,
        }
        if include_trading_date:
            # Close wall-clock timestamp minus 1s stays on same date
            d_str = dt.datetime.fromtimestamp(c_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
            d_row["trading_date"] = d_str
            d_row["bar_end"] = dt.datetime.fromtimestamp(c_ts, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+08:00")
        out.append(d_row)
    return out


def _series_to_feature_cache(ser: OHLCVSeries) -> SeriesFeatureCache:
    return SeriesFeatureCache.from_arrays(
        open_ts=ser.open_ts,
        close_ts=ser.close_ts,
        open_p=ser.open,
        high_p=ser.high,
        low_p=ser.low,
        close_p=ser.close,
        tf_seconds=int(ser.tf_seconds),
        tick=float(ser.cost_spec.tick),
        symbol=str(ser.code),
        timeframe=str(ser.timeframe),
    )


def _synthesize_multiday_bars_from_1d(bars_1d: Sequence[dict[str, Any]], factor: int) -> list[dict[str, Any]]:
    """Synthesize strictly pre-2025 `2d/4d/8d` bars by grouping non-overlapping `1d` bars."""
    k = max(2, int(factor))
    n = len(bars_1d)
    out: list[dict[str, Any]] = []
    for i in range(0, n - k + 1, k):
        grp = bars_1d[i : i + k]
        c_ts = int(grp[-1].get("close_time", int(grp[-1]["time"]) + 86400))
        d_str = dt.datetime.fromtimestamp(c_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        out.append({
            "time": int(grp[0]["time"]),
            "close_time": c_ts,
            "source_time": grp[0].get("source_time", _wall_ts_to_iso(int(grp[0]["time"]))),
            "trading_date": d_str,
            "bar_end": dt.datetime.fromtimestamp(c_ts, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "open": float(grp[0]["open"]),
            "high": max(float(b["high"]) for b in grp),
            "low": min(float(b["low"]) for b in grp),
            "close": float(grp[-1]["close"]),
            "is_complete": True,
            "gap_before": False,
        })
    return out


@contextlib.contextmanager
def _strict_no_post2024_evo2_disk_guard() -> Iterator[None]:
    """Hard runtime lock proving `scurve_evo2_full_routed_5m_1d_v2` NEVER reads post-2024 disk parquet."""
    from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as evo2_v2_mod

    orig_is_live = evo2_v2_mod._is_live_real_bars
    orig_get_disk = evo2_v2_mod._get_disk_htf_cache

    def _forbid_disk(symbol: str) -> dict[str, Any]:
        raise LeakageGuardError(
            f"Forbidden disk HTF backfill invoked inside WO-02 pre-2025 lock for {symbol}"
        )

    evo2_v2_mod._is_live_real_bars = lambda *_a, **_kw: False
    evo2_v2_mod._get_disk_htf_cache = _forbid_disk
    try:
        yield
    finally:
        evo2_v2_mod._is_live_real_bars = orig_is_live
        evo2_v2_mod._get_disk_htf_cache = orig_get_disk


def load_pre2025_domestic_index_bars(
    symbol: str,
    timeframe: str,
    *,
    start_date: str = "2022-06-01",
    end_date: str = "2024-12-31",
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    cost_specs: dict[str, Any] | None = None,
) -> tuple[OHLCVSeries, list[dict[str, Any]]]:
    """Load domestic `KQ.i@<SYM>` index series strictly `<= 2024-12-31` (raises on any >= 2025 bar)."""
    if str(end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"end_date={end_date} exceeds hard <= 2024-12-31 lock")
    code = normalize_code(symbol)
    if code in ("SHFE.au", "SHFE.ag"):
        raise ValueError(f"Constitutional All_15 forbids {code}")
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    cutoff_ts = min(_parse_date_wall_end_excl(end_date), TS_2025_START) - 1
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        ser = load_tq_archive_series(
            archive_root,
            code,
            timeframe,
            data_cutoff=cutoff_ts,
            cost_specs=specs,
            warmup_bars=0,
            train_start_year=2016,
            eval_end_year=2024,
            allow_pre2025_train=True,
        )
    ser = slice_ohlc_series_to_close_cutoff(ser, cutoff_ts)
    assert_no_post_2024_timestamps(ser.close_ts, context=f"index:{code}:{timeframe}")

    start_ts = _parse_date_wall_start(start_date)
    lo = int(np.searchsorted(ser.open_ts, start_ts, side="left"))
    if lo > 0 and lo < ser.n:
        ser = build_ohlc_series_from_arrays(
            symbol=ser.symbol,
            timeframe=ser.timeframe,
            open_ts=ser.open_ts[lo:],
            open_p=ser.open[lo:],
            high_p=ser.high[lo:],
            low_p=ser.low[lo:],
            close_p=ser.close[lo:],
            cost_spec=ser.cost_spec,
            close_ts=ser.close_ts[lo:],
            is_24x7=False,
            has_price_limits=True,
        )
    assert_no_post_2024_timestamps(ser.close_ts, context=f"index_sliced:{code}:{timeframe}")
    return ser, _series_to_bar_dicts(ser, include_trading_date=(timeframe == "1d"))


def load_pre2025_main_contract_segments(
    symbol: str,
    timeframe: str,
    *,
    start_date: str = "2023-01-01",
    end_date: str = "2024-12-31",
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    cost_specs: dict[str, Any] | None = None,
    warmup_target_bars: int = 360,
    load_subbar: bool = True,
    index_cache: dict[tuple[str, str], OHLCVSeries] | None = None,
) -> list[MainContractSegment]:
    """Load real domestic main-month contract segments strictly `<= 2024-12-31` with Warmup Hard Lock.

    Each segment:
      - Uses the contract's own real prices (ZERO cross-contract price stitching).
      - Prepends read-only ratio-anchored index warmup strictly BEFORE `contract.open_ts[0]` ONLY
        when the contract's own pre-main bars `< warmup_target_bars`, with `eval_window_mask=False`.
      - Sets `active_segment_start_ts` strictly at the first REAL bar inside `[dom_start_date, dom_end_date]`,
        and `active_segment_end_excl = min(dom_end_excl, DESIGN_2025_START_TS)`.
      - Retains real post-main bars (up to `DESIGN_2025_START_TS`) strictly for natural exit settlement.
      - Loads the SAME contract's `5m` (or `1m` when `timeframe == '5m'`) sub-bars strictly `< 2025-01-01`.
    """
    if str(end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"end_date={end_date} exceeds hard <= 2024-12-31 lock")
    root = Path(archive_root)
    code = normalize_code(symbol)
    if code in ("SHFE.au", "SHFE.ag"):
        raise ValueError(f"Constitutional All_15 forbids {code}")
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    spec = get_or_build_cost_spec(code, cost_specs=specs)
    cutoff_ts = min(_parse_date_wall_end_excl(end_date), TS_2025_START)

    segs = load_cont_quote_segments(root, code, start_date=start_date, end_date=end_date)
    if not segs:
        return []

    contracts_sym_root = root / "raw_tq" / "futures_contracts" / code.replace(".", "_")
    if not contracts_sym_root.is_dir():
        return []

    # Load pre-2025 index once purely for ratio-anchored read-only warmup when a contract lacks 360 pre-main bars
    idx_ser: OHLCVSeries | None = None
    if index_cache is not None and (code, timeframe) in index_cache:
        idx_ser = index_cache[(code, timeframe)]
    else:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                idx_ser = load_tq_archive_series(
                    root,
                    code,
                    timeframe,
                    data_cutoff=TS_2025_START - 1,
                    cost_specs=specs,
                    warmup_bars=0,
                    train_start_year=2016,
                    eval_end_year=2024,
                    allow_pre2025_train=True,
                )
            idx_ser = slice_ohlc_series_to_close_cutoff(idx_ser, TS_2025_START - 1)
            assert_no_post_2024_timestamps(idx_ser.close_ts, context=f"warmup_idx:{code}:{timeframe}")
            if index_cache is not None:
                index_cache[(code, timeframe)] = idx_ser
        except Exception:
            idx_ser = None

    sub_tf = "1m" if timeframe == "5m" else "5m"
    tf_sec = int(core.TF_SECONDS.get(timeframe, 1800))
    sub_tf_sec = int(core.TF_SECONDS.get(sub_tf, 300))
    out: list[MainContractSegment] = []

    for contract_code, dom_start, dom_end in segs:
        cdir = resolve_contract_dir(contracts_sym_root, contract_code, dom_start, dom_end)
        if cdir is None:
            continue
        try:
            o_ts, c_ts, o, h, l, c, synth_src = _load_contract_bar_arrays(cdir, timeframe, code)
        except (FileNotFoundError, ValueError):
            continue
        if o_ts.size == 0:
            continue
        if c_ts is None:
            c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)

        keep_pre25 = c_ts < cutoff_ts
        if not bool(np.any(keep_pre25)):
            continue
        o_ts = o_ts[keep_pre25]
        c_ts = c_ts[keep_pre25]
        o, h, l, c = o[keep_pre25], h[keep_pre25], l[keep_pre25], c[keep_pre25]
        assert_no_post_2024_timestamps(c_ts, context=f"contract:{contract_code}:{timeframe}")

        dom_start_ts = _parse_date_wall_start(dom_start)
        dom_end_excl = min(_parse_date_wall_end_excl(dom_end), cutoff_ts)
        ew_mask = (o_ts >= dom_start_ts) & (o_ts < dom_end_excl)
        if not bool(np.any(ew_mask)):
            continue

        c_ser = build_ohlc_series_from_arrays(
            symbol=contract_code,
            timeframe=timeframe,
            open_ts=o_ts,
            open_p=o,
            high_p=h,
            low_p=l,
            close_p=c,
            cost_spec=spec,
            close_ts=c_ts,
            is_24x7=False,
            has_price_limits=True,
            eval_window_mask=ew_mask,
        )
        merged_ser, _n_prep = _prepend_ratio_anchored_index_warmup(
            c_ser, idx_ser, target_pre_bars=int(warmup_target_bars)
        )
        assert_no_post_2024_timestamps(merged_ser.close_ts, context=f"merged:{contract_code}:{timeframe}")

        ev_pos = np.where(np.asarray(merged_ser.eval_window_mask, dtype=bool))[0]
        if ev_pos.size == 0:
            continue
        first_ev_idx = int(ev_pos[0])
        last_ev_idx = int(ev_pos[-1])
        active_start = int(merged_ser.open_ts[first_ev_idx])
        n_warmup = first_ev_idx
        n_eval = int(ev_pos.size)
        n_post_main = int(merged_ser.n - 1 - last_ev_idx)

        sub_ser: OHLCVSeries | None = None
        sub_prof: tuple[float, frozenset[int], int, int] | None = None
        if load_subbar:
            f_sub = cdir / f"{sub_tf}.parquet"
            if f_sub.is_file():
                try:
                    so_ts, sc_ts, so, sh, sl_a, sc, _ = _load_contract_bar_arrays(cdir, sub_tf, code)
                    if so_ts.size > 0:
                        if sc_ts is None:
                            sc_ts = clamp_session_close_ts(so_ts, sub_tf_sec, code, is_24x7=False)
                        k_sub = sc_ts < cutoff_ts
                        if bool(np.any(k_sub)):
                            so_ts, sc_ts = so_ts[k_sub], sc_ts[k_sub]
                            so, sh, sl_a, sc = so[k_sub], sh[k_sub], sl_a[k_sub], sc[k_sub]
                            assert_no_post_2024_timestamps(sc_ts, context=f"sub:{contract_code}:{sub_tf}")
                            sub_ser = build_ohlc_series_from_arrays(
                                symbol=contract_code,
                                timeframe=sub_tf,
                                open_ts=so_ts,
                                open_p=so,
                                high_p=sh,
                                low_p=sl_a,
                                close_p=sc,
                                cost_spec=spec,
                                close_ts=sc_ts,
                                is_24x7=False,
                                has_price_limits=True,
                            )
                            sub_prof = _calibrate_subbar_break_profile(sub_ser, parent_series=merged_ser)
                except Exception:
                    sub_ser = None
                    sub_prof = None

        out.append(
            MainContractSegment(
                symbol=code,
                contract_id=str(contract_code),
                timeframe=str(timeframe),
                dom_start_date=str(dom_start),
                dom_end_date=str(dom_end),
                series=merged_ser,
                sub_series=sub_ser,
                sub_profile=sub_prof,
                bars_dicts=_series_to_bar_dicts(merged_ser, include_trading_date=(timeframe == "1d")),
                active_segment_start_ts=active_start,
                active_segment_end_excl=dom_end_excl,
                n_warmup_bars=n_warmup,
                n_eval_bars=n_eval,
                n_post_main_bars=n_post_main,
                synth_source=str(synth_src),
                n_index_warmup_prepended=int(_n_prep),
            )
        )
    return out


def replay_portfolio_from_raw_candidates(
    candidates: Sequence[Mapping[str, Any]],
    *,
    policy: PortfolioPolicyConfig | None = None,
    exit_field: str | None = None,
) -> dict[str, Any]:
    """Replay full causal holding-window (`K=1`) + peak margin (`<= 80%`) simulation from raw candidates.

    CRITICAL ANTI-GHOST-IMPROVEMENT LOCK:
      Always replays from unfiltered candidates so removing an earlier trade frees the holding slot
      and margin budget for subsequent overlapping candidates.
    """
    cfg = policy or PortfolioPolicyConfig()

    def _extract_sim(c: Mapping[str, Any]) -> Mapping[str, Any]:
        if exit_field is not None:
            return c[exit_field]
        return c

    def _sort_key(item: tuple[int, Mapping[str, Any]]) -> tuple[int, int, str, int, int]:
        orig_i, c = item
        sim = _extract_sim(c)
        e_ts = int(c.get("entry_close_ts", sim.get("signal_close_ts", c.get("close_ts", 0))))
        tf_s = str(c.get("timeframe", c.get("micro_tf", "30m")))
        sym_s = str(c.get("symbol", c.get("sym", "")))
        sd = int(c.get("side", 1))
        return (e_ts, TF_PRIORITY_DESC.get(tf_s, 99), sym_s, -sd, orig_i)

    ordered = [c for _, c in sorted(enumerate(candidates), key=_sort_key)]

    accepted: list[dict[str, Any]] = []
    skipped_holding_ids: list[str] = []
    skipped_margin_ids: list[str] = []
    active: list[dict[str, Any]] = []

    cur_equity_rmb = float(cfg.init_equity_rmb)
    peak_margin_pct = 0.0
    max_concurrent = 0
    max_unprotected_sym = 0

    for cand in ordered:
        sim = _extract_sim(cand)
        if not bool(sim.get("executed", True)):
            continue
        e_ts = int(cand.get("entry_close_ts", sim.get("signal_close_ts", cand.get("close_ts", 0))))
        ex_ts = int(sim.get("exit_ts", sim.get("exit_close_ts", e_ts)))
        be_ts_raw = sim.get("breakeven_close_ts")
        be_ts = int(be_ts_raw) if be_ts_raw is not None else None
        sym = normalize_underlying_symbol(str(cand.get("symbol") or cand.get("sym") or ""))
        sid = str(cand.get("candidate_id") or cand.get("signal_id") or f"{sym}_{e_ts}")

        # 1. Release all closed positions strictly before `e_ts`, settling realized PnL into equity
        still_active: list[dict[str, Any]] = []
        for pos in active:
            if int(pos["exit_ts"]) < e_ts:
                cur_equity_rmb += float(pos["realized_rmb"])
            else:
                still_active.append(pos)
        active = still_active
        eff_equity = max(0.20 * float(cfg.init_equity_rmb), cur_equity_rmb)

        # 2. Holding-window K=1 check per underlying symbol
        if cfg.k1_per_symbol:
            if cfg.k1_release_on_breakeven:
                blocking = [
                    p for p in active
                    if p["underlying"] == sym
                    and not (p["breakeven_close_ts"] is not None and int(p["breakeven_close_ts"]) < e_ts)
                ]
            else:
                blocking = [p for p in active if p["underlying"] == sym]
            if len(blocking) >= 1:
                skipped_holding_ids.append(sid)
                continue

        # 3. Account margin utilization cap (`<= 80%`) using proportional `risk_pct_per_trade` equity sizing
        stop_pct = float(sim.get("stop_pct", 0.0))
        if stop_pct <= 1e-9:
            ep = float(sim.get("entry_px", cand.get("entry_p", 1.0)))
            rk = float(sim.get("risk", cand.get("risk", 1.0)))
            stop_pct = max(rk / max(ep, 1e-12), 1e-6)
        trade_one_r_rmb = eff_equity * float(cfg.risk_pct_per_trade)
        cand_margin_rmb = (trade_one_r_rmb / max(stop_pct, 1e-6)) * float(cfg.margin_rate)
        cur_margin_rmb = sum(float(p["margin_rmb"]) for p in active)
        new_margin_pct = (cur_margin_rmb + cand_margin_rmb) / eff_equity

        if cfg.enforce_margin_cap and new_margin_pct > float(cfg.max_margin_pct) + 1e-12:
            skipped_margin_ids.append(sid)
            continue

        # 4. Admit trade
        net_1t = float(sim.get("net_1t_r", 0.0))
        pos_rec = {
            "underlying": sym,
            "exit_ts": ex_ts,
            "breakeven_close_ts": be_ts,
            "margin_rmb": cand_margin_rmb,
            "realized_rmb": net_1t * trade_one_r_rmb,
        }
        active.append(pos_rec)
        peak_margin_pct = max(peak_margin_pct, new_margin_pct * 100.0)
        max_concurrent = max(max_concurrent, len(active))
        sym_unprot = sum(
            1 for p in active
            if p["underlying"] == sym
            and not (p["breakeven_close_ts"] is not None and int(p["breakeven_close_ts"]) < e_ts)
        )
        max_unprotected_sym = max(max_unprotected_sym, sym_unprot)

        merged_tr = dict(cand)
        if exit_field is not None:
            merged_tr.update(sim)
        merged_tr["underlying"] = sym
        merged_tr["entry_close_ts"] = e_ts
        merged_tr["exit_ts"] = ex_ts
        merged_tr["margin_rmb"] = round(cand_margin_rmb, 2)
        merged_tr["equity_before_rmb"] = round(eff_equity, 2)
        merged_tr["margin_util_after_pct"] = round(new_margin_pct * 100.0, 2)
        accepted.append(merged_tr)

    # Settle remaining open positions into final equity
    for pos in active:
        cur_equity_rmb += float(pos["realized_rmb"])

    return {
        "accepted_trades": accepted,
        "accepted_ids": {
            str(t.get("candidate_id") or t.get("signal_id")) for t in accepted
        },
        "skipped_holding_ids": set(skipped_holding_ids),
        "skipped_margin_ids": set(skipped_margin_ids),
        "n_candidates_in": len(ordered),
        "n_accepted": len(accepted),
        "n_blocked_by_holding_overlap": len(skipped_holding_ids),
        "n_blocked_by_margin_cap": len(skipped_margin_ids),
        "peak_margin_pct": round(peak_margin_pct, 2),
        "max_concurrent_positions": int(max_concurrent),
        "max_unprotected_per_symbol": int(max_unprotected_sym),
        "final_equity_rmb": round(cur_equity_rmb, 2),
        "policy": cfg.to_dict(),
    }


def _dd_stats(r_arr: np.ndarray, ts_arr: np.ndarray) -> tuple[float, int, float]:
    """Return `(max_dd_r, longest_dd_trades, longest_dd_calendar_days)`."""
    n = int(r_arr.size)
    if n == 0:
        return 0.0, 0, 0.0
    eq = np.cumsum(r_arr, dtype=np.float64)
    peak = 0.0
    peak_i = -1
    peak_ts = int(ts_arr[0])
    max_dd = 0.0
    longest_tr = 0
    longest_days = 0.0
    for i in range(n):
        v = float(eq[i])
        t_i = int(ts_arr[i])
        if v >= peak - 1e-12:
            peak = v
            peak_i = i
            peak_ts = t_i
        else:
            dd = peak - v
            if dd > max_dd:
                max_dd = dd
            longest_tr = max(longest_tr, i - peak_i)
            longest_days = max(longest_days, max(0.0, float(t_i - peak_ts) / 86400.0))
    return float(max_dd), int(longest_tr), float(longest_days)


def compute_constitutional_7_metrics(
    trades: Sequence[Mapping[str, Any]],
    *,
    all_symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    control_metrics: Mapping[str, Any] | None = None,
    peak_margin_pct: float | None = None,
) -> dict[str, Any]:
    """Compute all 7 Constitutional mandatory backtest metrics from a deduplicated trade stream."""
    ordered = sorted(
        trades,
        key=lambda t: (
            int(t.get("exit_ts", t.get("exit_close_ts", t.get("entry_close_ts", 0)))),
            int(t.get("entry_close_ts", t.get("signal_close_ts", 0))),
            str(t.get("symbol", "")),
        ),
    )
    n = len(ordered)
    if n == 0:
        return {
            "n_trades": 0,
            "net_0t_r": 0.0,
            "net_1t_r": 0.0,
            "net_2t_r": 0.0,
            "avg_1t_r": 0.0,
            "avg_2t_r": 0.0,
            "win_rate_1t_pct": 0.0,
            "win_rate_2t_pct": 0.0,
            "payoff_ratio_1t": 0.0,
            "payoff_ratio_2t": 0.0,
            "max_dd_1t_r": 0.0,
            "max_dd_2t_r": 0.0,
            "mar_1t_r": 0.0,
            "mar_2t_r": 0.0,
            "longest_dd_trades_1t": 0,
            "longest_dd_days_1t": 0.0,
            "top5pct_count": 0,
            "top5pct_sum_1t_r": 0.0,
            "net_1t_r_ex_top5pct": 0.0,
            "net_2t_r_ex_top5pct": 0.0,
            "winsorized_95_1t_r": 0.0,
            "winsorized_95_2t_r": 0.0,
            "true_sl_count": 0,
            "true_sl_rate_pct": 0.0,
            "mean_sl_overshoot_r": 0.0,
            "max_sl_overshoot_r": 0.0,
            "net_1t_r_ex_top2_symbols": 0.0,
            "net_2t_r_ex_top2_symbols": 0.0,
            "median_15sym_net_1t_r": 0.0,
            "median_15sym_net_2t_r": 0.0,
            "positive_symbols_1t": 0,
            "by_symbol": {},
            "by_timeframe": {},
            "by_symbol_tf": {},
            "by_year": {},
            "peak_margin_pct": peak_margin_pct,
            "delta_vs_control": None,
        }

    r0 = np.array([float(t.get("raw_0t_r", t.get("ret_r", 0.0))) for t in ordered], dtype=np.float64)
    r1 = np.array([float(t.get("net_1t_r", 0.0)) for t in ordered], dtype=np.float64)
    r2 = np.array([float(t.get("net_2t_r", 0.0)) for t in ordered], dtype=np.float64)
    ex_ts = np.array(
        [int(t.get("exit_ts", t.get("exit_close_ts", t.get("entry_close_ts", 0)))) for t in ordered],
        dtype=np.int64,
    )

    net0 = float(np.sum(r0))
    net1 = float(np.sum(r1))
    net2 = float(np.sum(r2))
    w1 = r1[r1 > 0.0]
    l1 = r1[r1 <= 0.0]
    w2 = r2[r2 > 0.0]
    l2 = r2[r2 <= 0.0]
    wr1 = float(w1.size / n * 100.0)
    wr2 = float(w2.size / n * 100.0)
    payoff1 = float(np.mean(w1) / abs(np.mean(l1))) if (w1.size > 0 and l1.size > 0 and abs(np.mean(l1)) > 1e-12) else 0.0
    payoff2 = float(np.mean(w2) / abs(np.mean(l2))) if (w2.size > 0 and l2.size > 0 and abs(np.mean(l2)) > 1e-12) else 0.0

    dd1, dd_tr1, dd_days1 = _dd_stats(r1, ex_ts)
    dd2, _dd_tr2, _dd_days2 = _dd_stats(r2, ex_ts)
    mar1 = float(net1 / dd1) if dd1 > 1e-9 else (float("inf") if net1 > 0 else 0.0)
    mar2 = float(net2 / dd2) if dd2 > 1e-9 else (float("inf") if net2 > 0 else 0.0)

    k_top = max(1, int(math.ceil(0.05 * n)))
    top_idx1 = np.argsort(r1)[::-1][:k_top]
    top_idx2 = np.argsort(r2)[::-1][:k_top]
    top5_sum1 = float(np.sum(r1[top_idx1]))
    ex_top5_1 = float(net1 - top5_sum1)
    ex_top5_2 = float(net2 - float(np.sum(r2[top_idx2])))
    win95_1 = float(compute_winsorized_top_pct_net_r(r1, top_pct=0.05))
    win95_2 = float(compute_winsorized_top_pct_net_r(r2, top_pct=0.05))

    # Metric 4: True initial SL rate & mean SL overshoot (distinguish true -1R stop from profitable trailing stops!)
    true_sl_flags = [
        bool(t["is_true_sl"])
        if ("is_true_sl" in t and t["is_true_sl"] is not None)
        else (
            str(t.get("exit_reason", "")) in ("sl_normal", "sl_gap")
            and float(t.get("raw_0t_r", t.get("ret_r", 0.0))) <= -0.95
        )
        for t in ordered
    ]
    sl_overs = [
        float(t.get("sl_overshoot_r", max(0.0, (-float(t.get("raw_0t_r", t.get("ret_r", 0.0)))) - 1.0)))
        for t, is_sl in zip(ordered, true_sl_flags)
        if is_sl
    ]
    n_true_sl = len(sl_overs)
    true_sl_rate = float(n_true_sl / n * 100.0)
    mean_overshoot = float(np.mean(sl_overs)) if sl_overs else 0.0
    max_overshoot = float(np.max(sl_overs)) if sl_overs else 0.0

    # Metric 5: Symbol x Timeframe breakdown
    sym_buckets: dict[str, list[tuple[float, float]]] = {s: [] for s in all_symbols}
    tf_buckets: dict[str, list[tuple[float, float]]] = defaultdict(list)
    sym_tf_buckets: dict[str, list[tuple[float, float]]] = defaultdict(list)
    yr_buckets: dict[str, list[tuple[float, float]]] = defaultdict(list)

    for t, v1, v2 in zip(ordered, r1.tolist(), r2.tolist()):
        sym = normalize_underlying_symbol(str(t.get("underlying") or t.get("symbol") or t.get("sym") or ""))
        tf_s = str(t.get("timeframe") or t.get("micro_tf") or "")
        e_ts = int(t.get("entry_close_ts", t.get("signal_close_ts", t.get("close_ts", 0))))
        yr = str(dt.datetime.fromtimestamp(e_ts, tz=dt.timezone.utc).year) if e_ts > 0 else "unknown"
        sym_buckets.setdefault(sym, []).append((v1, v2))
        tf_buckets[tf_s].append((v1, v2))
        sym_tf_buckets[f"{sym}|{tf_s}"].append((v1, v2))
        yr_buckets[yr].append((v1, v2))

    def _pack_bucket(rows: list[tuple[float, float]]) -> dict[str, Any]:
        if not rows:
            return {"n": 0, "net_1t_r": 0.0, "net_2t_r": 0.0, "win_rate_1t_pct": 0.0}
        a1 = np.array([x[0] for x in rows], dtype=np.float64)
        a2 = np.array([x[1] for x in rows], dtype=np.float64)
        return {
            "n": len(rows),
            "net_1t_r": round(float(np.sum(a1)), 4),
            "net_2t_r": round(float(np.sum(a2)), 4),
            "win_rate_1t_pct": round(float(np.mean(a1 > 0.0) * 100.0), 2),
        }

    by_symbol = {s: _pack_bucket(sym_buckets[s]) for s in sorted(sym_buckets.keys())}
    by_timeframe = {tf_k: _pack_bucket(tf_buckets[tf_k]) for tf_k in sorted(tf_buckets.keys())}
    by_symbol_tf = {k: _pack_bucket(sym_tf_buckets[k]) for k in sorted(sym_tf_buckets.keys())}
    by_year = {yr_k: _pack_bucket(yr_buckets[yr_k]) for yr_k in sorted(yr_buckets.keys())}

    sym_nets_1t = sorted((by_symbol[s]["net_1t_r"] for s in by_symbol), reverse=True)
    sym_nets_2t = sorted((by_symbol[s]["net_2t_r"] for s in by_symbol), reverse=True)
    ex_top2_1t = float(sum(sym_nets_1t[2:])) if len(sym_nets_1t) > 2 else 0.0
    ex_top2_2t = float(sum(sym_nets_2t[2:])) if len(sym_nets_2t) > 2 else 0.0
    all15_1t = [by_symbol.get(s, {}).get("net_1t_r", 0.0) for s in all_symbols]
    all15_2t = [by_symbol.get(s, {}).get("net_2t_r", 0.0) for s in all_symbols]
    med15_1t = float(np.median(all15_1t)) if all15_1t else 0.0
    med15_2t = float(np.median(all15_2t)) if all15_2t else 0.0
    pos_syms_1t = sum(1 for v in all15_1t if v > 0.0)

    delta_ctrl = None
    if control_metrics is not None:
        delta_ctrl = {
            "delta_n_trades": int(n - int(control_metrics.get("n_trades", 0))),
            "delta_net_1t_r": round(net1 - float(control_metrics.get("net_1t_r", 0.0)), 4),
            "delta_net_2t_r": round(net2 - float(control_metrics.get("net_2t_r", 0.0)), 4),
            "delta_max_dd_1t_r": round(dd1 - float(control_metrics.get("max_dd_1t_r", 0.0)), 4),
            "delta_win_rate_1t_pct": round(wr1 - float(control_metrics.get("win_rate_1t_pct", 0.0)), 2),
        }

    return {
        "n_trades": int(n),
        "net_0t_r": round(net0, 4),
        "net_1t_r": round(net1, 4),
        "net_2t_r": round(net2, 4),
        "avg_1t_r": round(net1 / n, 4),
        "avg_2t_r": round(net2 / n, 4),
        "win_rate_1t_pct": round(wr1, 2),
        "win_rate_2t_pct": round(wr2, 2),
        "payoff_ratio_1t": round(payoff1, 3),
        "payoff_ratio_2t": round(payoff2, 3),
        "max_dd_1t_r": round(dd1, 4),
        "max_dd_2t_r": round(dd2, 4),
        "mar_1t_r": round(mar1, 3) if math.isfinite(mar1) else 999.0,
        "mar_2t_r": round(mar2, 3) if math.isfinite(mar2) else 999.0,
        "longest_dd_trades_1t": int(dd_tr1),
        "longest_dd_days_1t": round(dd_days1, 1),
        "top5pct_count": int(k_top),
        "top5pct_sum_1t_r": round(top5_sum1, 4),
        "net_1t_r_ex_top5pct": round(ex_top5_1, 4),
        "net_2t_r_ex_top5pct": round(ex_top5_2, 4),
        "winsorized_95_1t_r": round(win95_1, 4),
        "winsorized_95_2t_r": round(win95_2, 4),
        "true_sl_count": int(n_true_sl),
        "true_sl_rate_pct": round(true_sl_rate, 2),
        "mean_sl_overshoot_r": round(mean_overshoot, 4),
        "max_sl_overshoot_r": round(max_overshoot, 4),
        "net_1t_r_ex_top2_symbols": round(ex_top2_1t, 4),
        "net_2t_r_ex_top2_symbols": round(ex_top2_2t, 4),
        "median_15sym_net_1t_r": round(med15_1t, 4),
        "median_15sym_net_2t_r": round(med15_2t, 4),
        "positive_symbols_1t": int(pos_syms_1t),
        "by_symbol": by_symbol,
        "by_timeframe": by_timeframe,
        "by_symbol_tf": by_symbol_tf,
        "by_year": by_year,
        "peak_margin_pct": round(float(peak_margin_pct), 2) if peak_margin_pct is not None else None,
        "delta_vs_control": delta_ctrl,
    }


def _trace_legacy_shadow_stepbe_stops(
    tr: Mapping[str, Any],
    prep_micro: Mapping[str, Any],
) -> tuple[list[tuple[int, float, float]], dict[str, Any]]:
    """Independent per-bar stop tracer reproducing `shadow_exit_ledger.py#L387-L521` for bar-by-bar parity audit."""
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    A_m = prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = int(prep_micro["n"])

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    risk = float(tr["risk"])
    tick_size = float(tr.get("tick_size", 1.0))
    sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)
    best_fav = 0.0
    breakeven_idx: int | None = None
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"
    exited = False
    end_idx = min(entry_idx + 9999, n_micro - 1)
    trace: list[tuple[int, float, float]] = []

    for cur_i in range(entry_idx + 1, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        active_sl = sl_p
        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p, final_exit_idx, exit_reason, exited = om, cur_i, "sl_gap", True
            trace.append((cur_i, active_sl, active_sl))
            break
        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p, final_exit_idx, exit_reason, exited = active_sl, cur_i, "sl_normal", True
            trace.append((cur_i, active_sl, active_sl))
            break
        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav
        bars_held = cur_i - entry_idx
        final_exit_p, final_exit_idx = cm, cur_i
        if best_fav < 2.0 * risk and bars_held >= 48:
            exit_reason, exited = "stagnant_no2r_48", True
            trace.append((cur_i, active_sl, active_sl))
            break
        if best_fav >= 2.0 * risk:
            be_offset = max(0.15 * risk, 2.0 * tick_size)
            cand_be = (entry_p - be_offset) if side == -1 else (entry_p + be_offset)
            sl_p = min(sl_p, cand_be) if side == -1 else max(sl_p, cand_be)
            if breakeven_idx is None and ((side == -1 and sl_p <= entry_p) or (side == 1 and sl_p >= entry_p)):
                breakeven_idx = cur_i
        elif best_fav >= 1.4 * risk:
            cand_half = (entry_p + 0.35 * risk) if side == -1 else (entry_p - 0.35 * risk)
            sl_p = min(sl_p, cand_half) if side == -1 else max(sl_p, cand_half)
        at_cur = A_m[cur_i]
        if best_fav >= 3.0 * risk and at_cur is not None and at_cur > 0:
            best_p = (entry_p - best_fav) if side == -1 else (entry_p + best_fav)
            cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
            new_sl = min(sl_p, cand_sl) if side == -1 else max(sl_p, cand_sl)
            if new_sl != sl_p:
                if breakeven_idx is None and ((side == -1 and new_sl <= entry_p) or (side == 1 and new_sl >= entry_p)):
                    breakeven_idx = cur_i
                sl_p = new_sl
        trace.append((cur_i, active_sl, sl_p))

    still_open = bool((not exited) and final_exit_idx == (n_micro - 1))
    return trace, {
        "exit_idx": final_exit_idx,
        "exit_price": round(final_exit_p, 4),
        "breakeven_idx": breakeven_idx,
        "exit_reason": "open_live_tail" if still_open else exit_reason,
    }


def _evaluate_parity_gate(
    strategy_id: str,
    legacy_trades: Sequence[Mapping[str, Any]],
    replica_trades: Sequence[Mapping[str, Any]],
    *,
    sl_tol: float = 1e-8,
    min_stop_trace_match_rate: float = 0.995,
    min_exit_reason_match_rate: float = 0.995,
) -> dict[str, Any]:
    """Compare Tier-1 Legacy vs Tier-2 Replica trade-by-trade and bar-by-bar against hard WO-02 gates."""
    leg_by_key: dict[tuple[str, str, int, int], Mapping[str, Any]] = {}
    rep_by_key: dict[tuple[str, str, int, int], Mapping[str, Any]] = {}
    leg_by_time: dict[tuple[str, str, int], list[Mapping[str, Any]]] = defaultdict(list)
    rep_by_time: dict[tuple[str, str, int], list[Mapping[str, Any]]] = defaultdict(list)

    for tr in legacy_trades:
        sym = str(tr["symbol"])
        tf = str(tr["timeframe"])
        ts = int(tr["signal_time"])
        sd = int(tr["side"])
        leg_by_key[(sym, tf, ts, sd)] = tr
        leg_by_time[(sym, tf, ts)].append(tr)

    for tr in replica_trades:
        sym = str(tr["symbol"])
        tf = str(tr["timeframe"])
        ts = int(tr["signal_time"])
        sd = int(tr["side"])
        rep_by_key[(sym, tf, ts, sd)] = tr
        rep_by_time[(sym, tf, ts)].append(tr)

    all_time_keys = sorted(set(leg_by_time.keys()) | set(rep_by_time.keys()))
    all_full_keys = sorted(set(leg_by_key.keys()) | set(rep_by_key.keys()))
    matched_time = sum(1 for k in all_time_keys if k in leg_by_time and k in rep_by_time)
    matched_full = sum(1 for k in all_full_keys if k in leg_by_key and k in rep_by_key)

    time_match_rate = float(matched_time / len(all_time_keys)) if all_time_keys else 1.0
    side_match_rate = float(matched_full / len(all_full_keys)) if all_full_keys else 1.0

    diffs: list[dict[str, Any]] = []
    for k in all_full_keys:
        if k not in leg_by_key:
            diffs.append({"kind": "replica_only_signal", "key": list(k)})
        elif k not in rep_by_key:
            diffs.append({"kind": "legacy_only_signal", "key": list(k)})

    max_sl_err = 0.0
    max_ret_r_err = 0.0
    exit_reason_matches = 0
    total_compared_trades = 0
    total_stop_bars = 0
    matched_stop_bars = 0

    for k in all_full_keys:
        if k not in leg_by_key or k not in rep_by_key:
            continue
        total_compared_trades += 1
        lt = leg_by_key[k]
        rt = rep_by_key[k]
        sl_err = abs(float(lt["init_sl_p"]) - float(rt["init_sl_p"]))
        if sl_err > max_sl_err:
            max_sl_err = sl_err
        ret_err = abs(float(lt["ret_r"]) - float(rt["ret_r"]))
        if ret_err > max_ret_r_err:
            max_ret_r_err = ret_err

        reason_ok = str(lt["exit_reason"]) == str(rt["exit_reason"]) and int(lt["exit_idx"]) == int(rt["exit_idx"])
        if reason_ok:
            exit_reason_matches += 1
        else:
            diffs.append({
                "kind": "exit_mismatch",
                "key": list(k),
                "legacy": {"exit_idx": lt["exit_idx"], "exit_reason": lt["exit_reason"], "ret_r": lt["ret_r"]},
                "replica": {"exit_idx": rt["exit_idx"], "exit_reason": rt["exit_reason"], "ret_r": rt["ret_r"]},
            })

        if sl_err >= sl_tol:
            diffs.append({
                "kind": "init_sl_mismatch",
                "key": list(k),
                "legacy_init_sl": lt["init_sl_p"],
                "replica_init_sl": rt["init_sl_p"],
                "abs_err": sl_err,
            })

        l_trace = lt.get("stop_trace") or []
        r_trace = rt.get("stop_trace") or []
        n_b = max(len(l_trace), len(r_trace))
        total_stop_bars += n_b
        if len(l_trace) == len(r_trace):
            for (li, la, ln), (ri, ra, rn) in zip(l_trace, r_trace):
                if li == ri and abs(float(la) - float(ra)) < 1e-8 and abs(float(ln) - float(rn)) < 1e-8:
                    matched_stop_bars += 1
                else:
                    diffs.append({
                        "kind": "stop_bar_mismatch",
                        "key": list(k),
                        "legacy_bar": [li, la, ln],
                        "replica_bar": [ri, ra, rn],
                    })
        else:
            diffs.append({
                "kind": "stop_trace_len_mismatch",
                "key": list(k),
                "legacy_len": len(l_trace),
                "replica_len": len(r_trace),
            })

    stop_match_rate = float(matched_stop_bars / total_stop_bars) if total_stop_bars > 0 else 1.0
    exit_reason_match_rate = float(exit_reason_matches / total_compared_trades) if total_compared_trades > 0 else 1.0

    passed = bool(
        time_match_rate >= 1.0 - 1e-12
        and side_match_rate >= 1.0 - 1e-12
        and max_sl_err < sl_tol
        and stop_match_rate >= min_stop_trace_match_rate
        and exit_reason_match_rate >= min_exit_reason_match_rate
    )

    return {
        "strategy_id": strategy_id,
        "parity_passed": passed,
        "n_legacy_trades": len(legacy_trades),
        "n_replica_trades": len(replica_trades),
        "signal_time_match_rate": round(time_match_rate, 6),
        "side_match_rate": round(side_match_rate, 6),
        "max_init_sl_error": float(max_sl_err),
        "max_ret_r_error": float(max_ret_r_err),
        "per_bar_trailing_stop_match_rate": round(stop_match_rate, 6),
        "matched_stop_bars": int(matched_stop_bars),
        "total_stop_bars": int(total_stop_bars),
        "exit_reason_match_rate": round(exit_reason_match_rate, 6),
        "n_diffs": len(diffs),
        "diffs": diffs[:200],
    }


def _write_parity_diff_file(diff_path: Path | str, section_key: str, payload: Mapping[str, Any]) -> None:
    p = Path(diff_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc: dict[str, Any] = {}
    if p.is_file():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                doc = loaded
        except Exception:
            doc = {}
    doc[section_key] = dict(payload)
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def _sb1_parity_symbol_worker(
    args: tuple[str, tuple[str, ...], str, str, str, str, bool],
) -> dict[str, Any]:
    """Per-symbol worker for `run_sb1_three_tier_parity` (Tier-1 Legacy, Tier-2 Replica, optional Tier-3 Tradable)."""
    from live_monitor import shadow_exit_ledger as sel
    from live_monitor import shadow_strategy_ledger as ssl

    sym, timeframes, start_date, end_date, warmup_start_date, archive_root_str, run_tradable = args
    archive_root = Path(archive_root_str)
    specs = load_cost_specs()
    sig_start_ts = _parse_date_wall_start(start_date)
    sig_end_excl = min(_parse_date_wall_end_excl(end_date), TS_2025_START)
    cfg_sb1 = SB1Config(timeframes=timeframes, use_river_context=True, use_w25_risk_gate=True)
    cfg_exit = StepBECh3Config(enable_step_be=True)

    code = normalize_code(sym)
    tick = float(get_or_build_cost_spec(code, cost_specs=specs).tick)
    sec = core.get_symbol_sector(code)
    index_cache: dict[tuple[str, str], OHLCVSeries] = {}
    legacy_raw: list[dict[str, Any]] = []
    replica_raw: list[dict[str, Any]] = []

    for tf in timeframes:
        try:
            ser, bars = load_pre2025_domestic_index_bars(
                code, tf, start_date=warmup_start_date, end_date=end_date, archive_root=archive_root, cost_specs=specs
            )
        except (FileNotFoundError, ValueError):
            continue
        index_cache[(code, tf)] = ser
        if len(bars) < 140:
            continue
        min_idx = next((i for i, b in enumerate(bars) if int(b["time"]) >= sig_start_ts), len(bars))
        if min_idx >= len(bars):
            continue
        m2M = list(range(len(bars)))
        tf_sec = int(core.TF_SECONDS.get(tf, 1800))

        # Tier-1 Legacy
        ctx_leg = ssl._prepare_micro_lego_ctx(bars, tick)
        prep_leg = ctx_leg["prep"]
        sb1_raw_leg = ssl._scan_sb1_raw_items_live(ctx_leg, tf, min_sig_idx=min_idx)
        sigs_leg = ssl._scan_sb1_stepbe_w25_live(ctx_leg, sb1_raw_leg, tf, code, code, sec)
        for s in sigs_leg:
            if int(s["entry_ts"]) >= sig_end_excl:
                continue
            sim_l = sel.simulate_shadow_exit(
                s, "X-CH3_StepBE", prep_leg, bars, prep_leg, m2M, enable_live_tail=True
            )
            l_trace, l_check = _trace_legacy_shadow_stepbe_stops(s, prep_leg)
            if (
                int(l_check["exit_idx"]) != int(sim_l["exit_idx"])
                or str(l_check["exit_reason"]) != str(sim_l["exit_reason"])
                or abs(float(l_check["exit_price"]) - float(sim_l["exit_price"])) > 1e-3
            ):
                raise RuntimeError(
                    f"Internal legacy tracer mismatch vs shadow_exit_ledger on {s['signal_id']}: "
                    f"{l_check} vs {sim_l}"
                )
            init_sl_l = float(s["entry_p"]) - float(s["side"]) * float(s["risk"])
            legacy_raw.append({
                **s,
                **sim_l,
                "symbol": code,
                "timeframe": tf,
                "init_sl_p": init_sl_l,
                "sl_box_p": float(s["sl_p"]),
                "exit_ts": int(sim_l["exit_close_ts"]),
                "stop_trace": l_trace,
            })

        # Tier-2 Replica
        ctx_rep = prepare_sb1_context(bars, tick)
        prep_rep = ctx_rep["prep"]
        sigs_rep = scan_sb1_raw_candidates(
            bars, tf, tick,
            symbol=code, contract_id=f"KQ.i@{code}", name=code, sector=sec,
            min_sig_idx=min_idx,
            active_segment_start_ts=sig_start_ts, active_segment_end_excl=sig_end_excl,
            config=cfg_sb1, include_filtered=False, ctx=ctx_rep,
        )
        for s in sigs_rep:
            sim_r = simulate_step_be_ch3_causal(
                open_arr=prep_rep["O"], high_arr=prep_rep["H"], low_arr=prep_rep["L"], close_arr=prep_rep["C"],
                atr_arr=prep_rep["A"], entry_idx=int(s["entry_idx"]), entry_p=float(s["entry_p"]),
                side=int(s["side"]), risk=float(s["risk"]), tick_size=tick, sl_p=float(s["sl_p"]),
                use_explicit_sl=False, valid_mask=prep_rep["valid"], enable_live_tail=True,
                config=cfg_exit, record_stop_trace=True,
            )
            e_idx = int(s["entry_idx"])
            ex_idx = int(sim_r["exit_idx"])
            be_idx = sim_r["breakeven_idx"]
            e_close_ts = int(bars[e_idx]["time"]) + tf_sec
            ex_close_ts = int(bars[ex_idx]["time"]) + tf_sec
            be_close_ts = (int(bars[be_idx]["time"]) + tf_sec) if be_idx is not None else None
            replica_raw.append({
                **s,
                **sim_r,
                "symbol": code,
                "timeframe": tf,
                "signal_time": int(s["entry_ts"]),
                "entry_close_ts": e_close_ts,
                "exit_close_ts": ex_close_ts,
                "exit_ts": ex_close_ts,
                "breakeven_close_ts": be_close_ts,
                "sl_box_p": float(s["sl_p"]),
            })

    tradable_cands: list[dict[str, Any]] = []
    n_segments = 0
    n_skipped_ll = 0
    n_skipped_gap = 0
    n_skipped_no_next = 0
    n_sub_inc = 0

    if run_tradable:
        for tf in timeframes:
            segs = load_pre2025_main_contract_segments(
                code, tf, start_date=start_date, end_date=end_date,
                archive_root=archive_root, cost_specs=specs, warmup_target_bars=360,
                load_subbar=True, index_cache=index_cache,
            )
            for seg in segs:
                n_segments += 1
                if seg.series.n < 140:
                    continue
                atr14_arr = compute_shadow_atr14(seg.series.high, seg.series.low, seg.series.close)
                sigs = scan_sb1_raw_candidates(
                    seg.bars_dicts, tf, tick,
                    symbol=code, contract_id=seg.contract_id, name=code, sector=sec,
                    active_segment_start_ts=seg.active_segment_start_ts,
                    active_segment_end_excl=seg.active_segment_end_excl,
                    config=cfg_sb1, include_filtered=False,
                )
                assert_no_warmup_signals(
                    sigs, active_segment_start_ts=seg.active_segment_start_ts,
                    active_segment_end_excl=seg.active_segment_end_excl,
                    context=f"tradable:{seg.contract_id}:{tf}",
                )
                for s in sigs:
                    sim_t = simulate_step_be_ch3_tradable(
                        seg.series, int(s["entry_idx"]), int(s["side"]),
                        explicit_sl_price=float(s["sl_p"]), atr14_arr=atr14_arr,
                        atr_eff_at_signal=float(s["atr_eff"]),
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        config=cfg_exit, use_risk_floor_half_atr=True,
                    )
                    if not sim_t.get("executed"):
                        sr = sim_t.get("skip_reason")
                        if sr == "blocked_limit_lock":
                            n_skipped_ll += 1
                        elif sr == "entry_gap_beyond_sl":
                            n_skipped_gap += 1
                        else:
                            n_skipped_no_next += 1
                        continue
                    if sim_t.get("subbar_incomplete"):
                        n_sub_inc += 1
                    tradable_cands.append({
                        **s,
                        **sim_t,
                        "candidate_id": f"{seg.contract_id}_{tf}_{s['entry_ts']}_{s['side']}",
                        "symbol": code,
                        "contract_id": seg.contract_id,
                        "timeframe": tf,
                        "entry_close_ts": int(sim_t["signal_close_ts"]),
                    })

    return {
        "legacy_raw": legacy_raw,
        "replica_raw": replica_raw,
        "tradable_cands": tradable_cands,
        "n_segments": n_segments,
        "n_skipped_ll": n_skipped_ll,
        "n_skipped_gap": n_skipped_gap,
        "n_skipped_no_next": n_skipped_no_next,
        "n_sub_inc": n_sub_inc,
    }


def run_sb1_three_tier_parity(
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    timeframes: Sequence[str] = ("30m", "15m", "10m"),
    start_date: str = "2023-01-01",
    end_date: str = "2024-12-31",
    warmup_start_date: str = "2022-06-01",
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    diff_path: Path | str = DEFAULT_PARITY_DIFF_PATH,
    policy: PortfolioPolicyConfig | None = None,
    run_tradable: bool = True,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Run Tier-1 Legacy vs Tier-2 Replica (with hard gate) + Tier-3 Real-Contract Tradable for `S-B1_StepBE_W25`."""
    if str(end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"end_date={end_date} > 2024-12-31")

    tfs_tuple = tuple(timeframes)
    tasks = [
        (str(sym), tfs_tuple, start_date, end_date, warmup_start_date, str(archive_root), bool(run_tradable))
        for sym in symbols
    ]
    if int(max_workers) > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=min(int(max_workers), len(tasks))) as pool:
            parts = list(pool.map(_sb1_parity_symbol_worker, tasks))
    else:
        parts = [_sb1_parity_symbol_worker(t) for t in tasks]

    legacy_raw_trades: list[dict[str, Any]] = []
    replica_raw_trades: list[dict[str, Any]] = []
    tradable_cands: list[dict[str, Any]] = []
    n_segments = 0
    n_skipped_limit_lock = 0
    n_skipped_gap_beyond_sl = 0
    n_skipped_no_next_bar = 0
    n_subbar_incomplete = 0
    for p in parts:
        legacy_raw_trades.extend(p["legacy_raw"])
        replica_raw_trades.extend(p["replica_raw"])
        tradable_cands.extend(p["tradable_cands"])
        n_segments += int(p["n_segments"])
        n_skipped_limit_lock += int(p["n_skipped_ll"])
        n_skipped_gap_beyond_sl += int(p["n_skipped_gap"])
        n_skipped_no_next_bar += int(p["n_skipped_no_next"])
        n_subbar_incomplete += int(p["n_sub_inc"])

    # Pre-portfolio raw trade parity audit
    raw_parity = _evaluate_parity_gate("S-B1_StepBE_W25_raw", legacy_raw_trades, replica_raw_trades)

    # Portfolio K=1 parity audit (A0_K1_1R matching shadow_strategy_ledger.py)
    leg_k1, _ = core.filter_risk_budget_portfolio(
        [dict(t, stop_trace=None) for t in legacy_raw_trades],
        scheme="A0_K1_1R",
        small_min_stop_ticks=14.0,
        skip_counter_river="none",
    )
    leg_by_sid = {str(t["signal_id"]): t for t in legacy_raw_trades}
    leg_k1_full = [leg_by_sid[str(t["signal_id"])] for t in leg_k1 if str(t["signal_id"]) in leg_by_sid]

    rep_k1, _ = core.filter_risk_budget_portfolio(
        [dict(t, stop_trace=None) for t in replica_raw_trades],
        scheme="A0_K1_1R",
        small_min_stop_ticks=14.0,
        skip_counter_river="none",
    )
    rep_by_sid = {str(t["signal_id"]): t for t in replica_raw_trades}
    rep_k1_full = [rep_by_sid[str(t["signal_id"])] for t in rep_k1 if str(t["signal_id"]) in rep_by_sid]

    k1_parity = _evaluate_parity_gate("S-B1_StepBE_W25_k1", leg_k1_full, rep_k1_full)
    parity_summary = {
        "raw_signals": raw_parity,
        "k1_portfolio": k1_parity,
        "parity_passed": bool(raw_parity["parity_passed"] and k1_parity["parity_passed"]),
    }
    _write_parity_diff_file(diff_path, "S-B1_StepBE_W25", parity_summary)

    if not parity_summary["parity_passed"]:
        raise ParityGateFailureError(
            f"S-B1_StepBE_W25 failed WO-02 parity gate! Inspect {diff_path}. "
            f"raw={raw_parity['parity_passed']}, k1={k1_parity['parity_passed']}"
        )

    legacy_metrics = compute_constitutional_7_metrics(leg_k1_full, all_symbols=symbols)
    replica_metrics = compute_constitutional_7_metrics(
        rep_k1_full, all_symbols=symbols, control_metrics=legacy_metrics
    )

    result: dict[str, Any] = {
        "strategy_id": "S-B1_StepBE_W25",
        "window": f"{start_date}..{end_date}",
        "symbols": list(symbols),
        "timeframes": list(timeframes),
        "parity_gate": parity_summary,
        "tier1_legacy": legacy_metrics,
        "tier2_replica": replica_metrics,
        "tier3_tradable": None,
        "tradable_audit": None,
    }

    if not run_tradable:
        return result

    pol_cfg = policy or PortfolioPolicyConfig()
    port_res = replay_portfolio_from_raw_candidates(tradable_cands, policy=pol_cfg)
    tradable_metrics = compute_constitutional_7_metrics(
        port_res["accepted_trades"],
        all_symbols=symbols,
        control_metrics=replica_metrics,
        peak_margin_pct=port_res["peak_margin_pct"],
    )
    result["tier3_tradable"] = tradable_metrics
    result["tradable_audit"] = {
        "n_contract_segments": n_segments,
        "n_tradable_raw_executed": len(tradable_cands),
        "n_accepted": port_res["n_accepted"],
        "n_blocked_by_holding_overlap": port_res["n_blocked_by_holding_overlap"],
        "n_blocked_by_margin_cap": port_res["n_blocked_by_margin_cap"],
        "n_skipped_limit_lock": n_skipped_limit_lock,
        "n_skipped_gap_beyond_sl": n_skipped_gap_beyond_sl,
        "n_skipped_no_next_bar": n_skipped_no_next_bar,
        "n_subbar_incomplete": n_subbar_incomplete,
        "peak_margin_pct": port_res["peak_margin_pct"],
        "max_concurrent_positions": port_res["max_concurrent_positions"],
        "final_equity_rmb": port_res["final_equity_rmb"],
    }
    return result


def _simulate_evo2_exit_tradable(
    series: OHLCVSeries,
    signal_idx: int,
    side: int,
    sl_price: float,
    evo_tier: int,
    scale_str: str,
    *,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    ectx_precomputed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Tier-3 Real-Contract `Tradable` executor for `Evo2 v2` preserving native tiered routing.

    Applies `next_open` entry (`C-05`), `D-75` `5m` sub-bar stop verification, `C-05` adverse
    limit-lock deferral, bilateral fees + `1t/2t` costs, and exact `scurve_tier_routed_exit/v1` rules:
      - Gold (`Tier_A` / `Tier_C_IT`): `Wait3R_No48 + SD2_StallDiv_Ratchet`
      - `Tier_B`: `StepBE_No48 + TB1r_Bar10_StallRatchet`
    """
    from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2
    from quant_lib.exits.scurve_tier_routed_exit import v1 as stre

    n = series.n
    t_idx = int(signal_idx)
    entry_idx = t_idx + 1
    if t_idx < 0 or entry_idx >= n:
        return {"executed": False, "skip_reason": "no_next_bar"}
    if is_next_open_blocked_by_limit_lock(series, t_idx, side):
        return {"executed": False, "skip_reason": "blocked_limit_lock"}

    d = float(side)
    tick = max(float(series.cost_spec.tick), 1e-12)
    entry_px = float(series.open[entry_idx])
    if d * (entry_px - float(sl_price)) <= 0.5 * tick:
        return {"executed": False, "skip_reason": "entry_gap_beyond_sl"}

    r_denom = max(abs(entry_px - float(sl_price)), tick)
    ectx = (
        ectx_precomputed
        if ectx_precomputed is not None
        else stre.precompute_tier_exit_context(series.open, series.high, series.low, series.close, side)
    )
    p0 = float(ectx["p0"])
    o_arr = ectx["o0_m"]
    h_arr = ectx["h0_m"]
    l_arr = ectx["l0_m"]
    c_arr = ectx["c0_m"]
    atr_eff = ectx["atr_eff"]
    atr_j = float(atr_eff[t_idx]) if np.isfinite(atr_eff[t_idx]) and atr_eff[t_idx] > 0.0 else 1.0

    scale_parts = [int(x) for x in str(scale_str).split("_")]
    scale_f, scale_m = scale_parts[0], scale_parts[1]
    is_tier_b = int(evo_tier) == int(evo2.EVO_TIER_B_V2_EARLY_REV)
    use_stepbe = is_tier_b
    policy = "TB1r_Bar10_StallRatchet" if is_tier_b else "SD2_StallDiv_Ratchet"

    ep_m = (entry_px - p0) if side == 1 else (p0 - entry_px)
    sl_m = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    be_net = ep_m + max(0.15 * r_denom, 2.0 * tick)
    c1_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    c2_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))

    ma_10 = ectx["ma_by_p"][10]
    ut_10 = ectx["ut_by_p"][10]
    ut_20 = ectx["ut_by_p"][20]
    ut_m = ectx["ut_by_p"][scale_m]

    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1

    best_fav = 0.0
    be_idx: int | None = None
    sl_stage = "init"
    final_px = float(series.close[n - 1])
    final_idx = n - 1
    reason = "contract_end_settle"
    exited = False

    pk_ut10 = float(ut_10[t_idx]) if np.isfinite(ut_10[t_idx]) else 0.0
    pk_ut20 = float(ut_20[t_idx]) if np.isfinite(ut_20[t_idx]) else 0.0
    stalled_ma10 = False
    fav_at_stall = 0.0
    end_lim = min(t_idx + 9999, n - 1)

    for cur_i in range(entry_idx, end_lim + 1):
        om = float(o_arr[cur_i])
        hm = float(h_arr[cur_i])
        lm = float(l_arr[cur_i])
        cm = float(c_arr[cur_i])
        at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j
        active_sl_abs = (p0 + sl_m) if side == 1 else (p0 - sl_m)

        if om <= sl_m + 1e-12:
            raw_px = float(series.open[cur_i])
            ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, cur_i, raw_px, side)
            final_idx, final_px, reason, exited = ex_i, ex_px, ("sl_gap" if sl_stage == "init" else f"{sl_stage}_gap"), True
            break

        if lm <= sl_m + 1e-12:
            fill_px = active_sl_abs
            bo, bc = int(series.open_ts[cur_i]), int(series.close_ts[cur_i])
            if sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts:
                lo_s = int(np.searchsorted(sub_series.open_ts, bo, side="left"))
                hi_s = int(np.searchsorted(sub_series.open_ts, bc, side="left"))
                if _verify_subbar_slice_integrity(
                    sub_series, lo_s, hi_s, bo, bc,
                    parent_high=float(series.high[cur_i]), parent_low=float(series.low[cur_i]),
                    precomputed_profile=sub_profile,
                ):
                    for ks in range(lo_s, hi_s):
                        so_m = (float(sub_series.open[ks]) - p0) if side == 1 else (p0 - float(sub_series.open[ks]))
                        sl_sm = (float(sub_series.low[ks]) - p0) if side == 1 else (p0 - float(sub_series.high[ks]))
                        if so_m <= sl_m + 1e-12:
                            fill_px = float(sub_series.open[ks])
                            break
                        if sl_sm <= sl_m + 1e-12:
                            fill_px = active_sl_abs
                            break
            ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, cur_i, fill_px, side)
            final_idx, final_px, reason, exited = ex_i, ex_px, ("sl_normal" if sl_stage == "init" else f"{sl_stage}_sl"), True
            break

        fav = hm - ep_m
        if fav > best_fav:
            best_fav = fav
        final_idx = cur_i
        final_px = float(series.close[cur_i])

        if use_stepbe:
            if best_fav >= 2.0 * r_denom and be_net > sl_m:
                sl_m = be_net
                sl_stage = "be_lock"
                if be_idx is None:
                    be_idx = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = ep_m - 0.35 * r_denom
                if cand_half > sl_m:
                    sl_m = cand_half
                    if sl_stage == "init":
                        sl_stage = "tighten_035"

        if best_fav >= 3.0 * r_denom:
            cand_sl = (ep_m + best_fav) - 3.0 * at_cur
            if cand_sl > sl_m:
                sl_m = cand_sl
                sl_stage = "trail_ch3"
                if be_idx is None and sl_m >= ep_m:
                    be_idx = cur_i

        bars_held = cur_i - t_idx
        in_net_profit = (cm - ep_m) > c2_px

        if policy == "SD2_StallDiv_Ratchet":
            u10_cur = float(ut_10[cur_i]) if np.isfinite(ut_10[cur_i]) else 0.0
            u10_prev = float(ut_10[cur_i - 1]) if np.isfinite(ut_10[cur_i - 1]) else u10_cur
            u20_cur = float(ut_20[cur_i]) if np.isfinite(ut_20[cur_i]) else 0.0
            pk_ut10 = max(pk_ut10, u10_cur)
            pk_ut20 = max(pk_ut20, u20_cur)
            if stalled_ma10 and pk_ut10 > 0.0 and u10_cur >= 0.75 * pk_ut10:
                stalled_ma10 = False
            if (not stalled_ma10) and bars_held >= 20 and best_fav >= 3.0 * r_denom and pk_ut10 >= 1.25:
                if u10_cur <= 0.35 * pk_ut10:
                    stalled_ma10 = True
                    fav_at_stall = best_fav
            if stalled_ma10:
                m10_cur = float(ma_10[cur_i])
                dc10 = (cm - m10_cur) / at_cur if np.isfinite(m10_cur) else 0.0
                if (
                    (best_fav > fav_at_stall)
                    and (dc10 >= 0.80)
                    and in_net_profit
                    and (u10_cur < 0.60 * pk_ut10)
                    and (u10_cur <= u10_prev)
                    and (u20_cur < pk_ut20)
                ):
                    prev_l = float(l_arr[cur_i - 1])
                    cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                    if cand_r > sl_m and cand_r < cm:
                        sl_m = cand_r
                        sl_stage = "sd2_ratchet"
                        if be_idx is None and sl_m >= ep_m:
                            be_idx = cur_i
        elif policy == "TB1r_Bar10_StallRatchet" and bars_held >= 10:
            um_cur = float(ut_m[cur_i]) if np.isfinite(ut_m[cur_i]) else 0.0
            if um_cur < 0.35 and best_fav >= 1.0 * r_denom:
                prev_l = float(l_arr[cur_i - 1])
                cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                if cand_r > sl_m and cand_r < cm:
                    sl_m = cand_r
                    sl_stage = "tb1r_ratchet"
                    if be_idx is None and sl_m >= ep_m:
                        be_idx = cur_i

    if not exited:
        ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, end_lim, float(series.close[end_lim]), side)
        final_idx, final_px = ex_i, ex_px

    raw_0t_r = float(d * (final_px - entry_px) / r_denom)
    c1_r = c1_px / r_denom
    c2_r = c2_px / r_denom
    is_true_sl = reason in ("sl_normal", "sl_gap")
    return {
        "executed": True,
        "entry_idx": int(entry_idx),
        "entry_px": float(entry_px),
        "signal_close_ts": int(series.close_ts[t_idx]),
        "exit_idx": int(final_idx),
        "exit_px": float(final_px),
        "exit_ts": int(series.close_ts[final_idx]),
        "breakeven_idx": int(be_idx) if be_idx is not None else None,
        "breakeven_close_ts": int(series.close_ts[be_idx]) if be_idx is not None else None,
        "bars_held": max(1, int(final_idx - t_idx)),
        "risk": float(r_denom),
        "stop_pct": float(r_denom / max(entry_px, 1e-12)),
        "raw_0t_r": raw_0t_r,
        "net_1t_r": float(raw_0t_r - c1_r),
        "net_2t_r": float(raw_0t_r - c2_r),
        "exit_reason": reason,
        "is_true_sl": bool(is_true_sl),
        "sl_overshoot_r": max(0.0, (-raw_0t_r) - 1.0) if is_true_sl else 0.0,
        "best_fav_r": float(best_fav / r_denom),
    }


def _trace_evo2_tier_exit_stops(
    tr: Mapping[str, Any],
    bars: list[dict[str, Any]],
    regime_ctx: Mapping[str, Any],
    *,
    ectx_cache: dict[int, dict[str, Any]] | None = None,
) -> list[tuple[int, float, float]]:
    """Trace bar-by-bar trailing stops for `Evo2 v2` (`scurve_tier_routed_exit/v1`) for parity check."""
    from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2
    from quant_lib.exits.scurve_tier_routed_exit import v1 as stre

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    sl_p = float(tr["sl_price"])
    risk = float(tr["risk"])
    tick = float(regime_ctx["tick"])
    r_denom = max(risk, tick)
    meta = (regime_ctx.get("event_map") or {}).get((entry_idx, side), {})
    tier_code = int(tr.get("evo_tier", meta.get("evo_tier", evo2.EVO_TIER_A_V2_ALIGNED)))
    scale_str = str(tr.get("scale", meta.get("scale", "10_20_35")))
    scale_parts = [int(x) for x in scale_str.split("_")]
    scale_m = scale_parts[1]
    is_b = tier_code == int(evo2.EVO_TIER_B_V2_EARLY_REV)
    ectx = ectx_cache.get(side) if ectx_cache is not None else None
    if ectx is None:
        ectx = stre.precompute_tier_exit_context(
            regime_ctx["o_raw"], regime_ctx["h_raw"], regime_ctx["l_raw"], regime_ctx["c_raw"], side
        )
        if ectx_cache is not None:
            ectx_cache[side] = ectx
    p0 = float(ectx["p0"])
    o_arr, h_arr, l_arr, c_arr, atr_eff = ectx["o0_m"], ectx["h0_m"], ectx["l0_m"], ectx["c0_m"], ectx["atr_eff"]
    atr_j = float(atr_eff[entry_idx]) if np.isfinite(atr_eff[entry_idx]) and atr_eff[entry_idx] > 0.0 else 1.0
    ep_m = float(c_arr[entry_idx])
    sl_m = (sl_p - p0) if side == 1 else (p0 - sl_p)
    be_net = ep_m + max(0.15 * r_denom, 2.0 * tick)
    pure_2t = float(regime_ctx["cost_info"]["pure_2t_price"])
    ma_10, ut_10, ut_20, ut_m = ectx["ma_by_p"][10], ectx["ut_by_p"][10], ectx["ut_by_p"][20], ectx["ut_by_p"][scale_m]

    best_fav = 0.0
    pk_ut10 = float(ut_10[entry_idx]) if np.isfinite(ut_10[entry_idx]) else 0.0
    pk_ut20 = float(ut_20[entry_idx]) if np.isfinite(ut_20[entry_idx]) else 0.0
    stalled = False
    fav_at_stall = 0.0
    trace: list[tuple[int, float, float]] = []
    end_lim = min(entry_idx + 9999, len(bars) - 1)

    for cur_i in range(entry_idx + 1, end_lim + 1):
        om, hm, lm, cm = float(o_arr[cur_i]), float(h_arr[cur_i]), float(l_arr[cur_i]), float(c_arr[cur_i])
        at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j
        active_abs = (p0 + sl_m) if side == 1 else (p0 - sl_m)
        if om <= sl_m or lm <= sl_m:
            trace.append((cur_i, active_abs, active_abs))
            break
        fav = hm - ep_m
        if fav > best_fav:
            best_fav = fav
        if is_b:
            if best_fav >= 2.0 * r_denom and be_net > sl_m:
                sl_m = be_net
            elif best_fav >= 1.4 * r_denom:
                sl_m = max(sl_m, ep_m - 0.35 * r_denom)
        if best_fav >= 3.0 * r_denom:
            sl_m = max(sl_m, (ep_m + best_fav) - 3.0 * at_cur)
        bars_held = cur_i - entry_idx
        if not is_b:
            u10_cur = float(ut_10[cur_i]) if np.isfinite(ut_10[cur_i]) else 0.0
            u10_prev = float(ut_10[cur_i - 1]) if np.isfinite(ut_10[cur_i - 1]) else u10_cur
            u20_cur = float(ut_20[cur_i]) if np.isfinite(ut_20[cur_i]) else 0.0
            pk_ut10, pk_ut20 = max(pk_ut10, u10_cur), max(pk_ut20, u20_cur)
            if stalled and pk_ut10 > 0.0 and u10_cur >= 0.75 * pk_ut10:
                stalled = False
            if (not stalled) and bars_held >= 20 and best_fav >= 3.0 * r_denom and pk_ut10 >= 1.25:
                if u10_cur <= 0.35 * pk_ut10:
                    stalled, fav_at_stall = True, best_fav
            if stalled:
                m10_c = float(ma_10[cur_i])
                dc10 = (cm - m10_c) / at_cur if np.isfinite(m10_c) else 0.0
                if (
                    (best_fav > fav_at_stall) and (dc10 >= 0.80) and ((cm - ep_m) > pure_2t)
                    and (u10_cur < 0.60 * pk_ut10) and (u10_cur <= u10_prev) and (u20_cur < pk_ut20)
                ):
                    cand_r = max(be_net, min(float(l_arr[cur_i - 1]), lm) - 2.0 * tick)
                    if cand_r > sl_m and cand_r < cm:
                        sl_m = cand_r
        elif bars_held >= 10:
            um_cur = float(ut_m[cur_i]) if np.isfinite(ut_m[cur_i]) else 0.0
            if um_cur < 0.35 and best_fav >= 1.0 * r_denom:
                cand_r = max(be_net, min(float(l_arr[cur_i - 1]), lm) - 2.0 * tick)
                if cand_r > sl_m and cand_r < cm:
                    sl_m = cand_r
        next_abs = (p0 + sl_m) if side == 1 else (p0 - sl_m)
        trace.append((cur_i, active_abs, next_abs))
    return trace


def _evo2_parity_symbol_worker(
    args: tuple[str, tuple[str, ...], str, str, str, str, bool],
) -> dict[str, Any]:
    """Per-symbol worker for `run_evo2_v2_three_tier_parity` with cached `ectx_by_side`."""
    from quant_lib.exits.scurve_tier_routed_exit import v1 as stre
    from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as evo2_v2

    sym, timeframes, start_date, end_date, warmup_start_date, archive_root_str, run_tradable = args
    archive_root = Path(archive_root_str)
    specs = load_cost_specs()
    sig_start_ts = _parse_date_wall_start(start_date)
    sig_end_excl = min(_parse_date_wall_end_excl(end_date), TS_2025_START)
    adapter = resolve_strategy_adapter("cand_scurve_evo2_full_routed_v2")
    if not adapter.has_regime_gate or adapter.emit_signals_multitf is None or adapter.exit_fn is None:
        raise ParityGateFailureError("Evo2 v2 distiller adapter missing REGIME_GATE_FN / multi-TF / EXIT_FN!")

    code = normalize_code(sym)
    index_cache: dict[tuple[str, str], OHLCVSeries] = {}
    legacy_trades: list[dict[str, Any]] = []
    replica_trades: list[dict[str, Any]] = []
    tradable_cands: list[dict[str, Any]] = []
    n_bare = 0
    n_vetoed = 0
    n_segments = 0
    n_skipped_ll = 0
    n_skipped_gap = 0

    with _strict_no_post2024_evo2_disk_guard():
        bars_by_tf: dict[str, list[dict[str, Any]]] = {}
        caches_by_tf: dict[str, SeriesFeatureCache] = {}
        for tf in timeframes:
            try:
                if tf in ("120m", "240m", "1d"):
                    w_start = "2020-01-01"
                elif tf in ("30m", "60m"):
                    w_start = "2022-09-01"
                else:
                    w_start = "2022-11-01"
                ser, b_list = load_pre2025_domestic_index_bars(
                    code, tf, start_date=w_start, end_date=end_date, archive_root=archive_root, cost_specs=specs
                )
            except (FileNotFoundError, ValueError):
                continue
            index_cache[(code, tf)] = ser
            bars_by_tf[tf] = b_list
            caches_by_tf[tf] = _series_to_feature_cache(ser)

        if "1d" in bars_by_tf and len(bars_by_tf["1d"]) >= 16:
            bars_by_tf["2d"] = _synthesize_multiday_bars_from_1d(bars_by_tf["1d"], 2)
            bars_by_tf["4d"] = _synthesize_multiday_bars_from_1d(bars_by_tf["1d"], 4)
            bars_by_tf["8d"] = _synthesize_multiday_bars_from_1d(bars_by_tf["1d"], 8)

        for tf in timeframes:
            bars = bars_by_tf.get(tf)
            sc = caches_by_tf.get(tf)
            if not bars or sc is None or len(bars) < 60:
                continue
            tf_sec = int(core.TF_SECONDS.get(tf, 3600))
            prep_m: dict[str, Any] = {}

            # Tier-1 Legacy
            r_ctx_leg = evo2_v2.REGIME_FN(code, tf, bars, bars_by_tf)
            raw_leg = evo2_v2.ENTRY_FN(code, tf, bars, bars_by_tf) or []
            gated_leg = [s for s in raw_leg if evo2_v2.REGIME_GATE_FN(s, r_ctx_leg)]
            n_bare += sum(1 for s in raw_leg if sig_start_ts <= int(bars[int(s["sig_idx"])]["time"]) < sig_end_excl)
            n_vetoed += sum(
                1 for s in raw_leg
                if (sig_start_ts <= int(bars[int(s["sig_idx"])]["time"]) < sig_end_excl)
                and not evo2_v2.REGIME_GATE_FN(s, r_ctx_leg)
            )
            leg_ectx_cache: dict[int, dict[str, Any]] = {}
            for s in gated_leg:
                idx = int(s["sig_idx"])
                o_ts = int(bars[idx]["time"])
                if not (sig_start_ts <= o_ts < sig_end_excl):
                    continue
                tr_in = {
                    **s, "sym": code, "symbol": code, "micro_tf": tf, "entry_idx": idx,
                    "entry_p": float(s["entry_p"]), "sl_p": float(s["sl_price"]), "risk": float(s["risk"]),
                }
                ex_l = evo2_v2.EXIT_FN(tr_in, bars, prep_m, bars_by_tf, r_ctx_leg)
                tr_trace = _trace_evo2_tier_exit_stops(tr_in, bars, r_ctx_leg, ectx_cache=leg_ectx_cache)
                legacy_trades.append({
                    "symbol": code, "timeframe": tf, "signal_time": o_ts,
                    "entry_close_ts": int(bars[idx].get("close_time", o_ts + tf_sec)),
                    "side": int(s["side"]), "init_sl_p": float(s["sl_price"]), "risk": float(s["risk"]),
                    "exit_idx": int(ex_l["exit_idx"]),
                    "exit_ts": int(bars[int(ex_l["exit_idx"])].get("close_time", int(ex_l["exit_time"]) + tf_sec)),
                    "breakeven_close_ts": (
                        int(bars[int(ex_l["breakeven_idx"])].get("close_time", int(bars[int(ex_l["breakeven_idx"])]["time"]) + tf_sec))
                        if ex_l.get("breakeven_idx") is not None else None
                    ),
                    "exit_reason": str(ex_l["exit_reason"]), "ret_r": float(ex_l["ret_r"]),
                    "raw_0t_r": float(ex_l["ret_r"]), "net_1t_r": float(ex_l["net_1t_r"]),
                    "net_2t_r": float(ex_l["net_2t_r"]), "stop_trace": tr_trace,
                })

            # Tier-2 Replica
            r_ctx_rep = adapter.regime_fn(code, tf, bars, bars_by_tf) if callable(adapter.regime_fn) else None
            emitted_rep = adapter.emit_signals_multitf(code, tf, sc, bars_by_tf)
            rep_ectx_cache: dict[int, dict[str, Any]] = {}
            for idx, side, sl_p in emitted_rep:
                o_ts = int(bars[idx]["time"])
                if not (sig_start_ts <= o_ts < sig_end_excl) or sl_p is None:
                    continue
                ep = float(bars[idx]["close"])
                rk = abs(ep - float(sl_p))
                tr_rep = {
                    "sym": code, "symbol": code, "micro_tf": tf, "side": int(side),
                    "entry_idx": int(idx), "entry_p": ep, "sl_p": float(sl_p), "sl_price": float(sl_p), "risk": rk,
                }
                ex_r = adapter.exit_fn(tr_rep, bars, prep_m, bars_by_tf, r_ctx_rep)
                rep_trace = _trace_evo2_tier_exit_stops(tr_rep, bars, r_ctx_rep, ectx_cache=rep_ectx_cache)
                replica_trades.append({
                    "symbol": code, "timeframe": tf, "signal_time": o_ts,
                    "entry_close_ts": int(bars[idx].get("close_time", o_ts + tf_sec)),
                    "side": int(side), "init_sl_p": float(sl_p), "risk": rk,
                    "exit_idx": int(ex_r["exit_idx"]),
                    "exit_ts": int(bars[int(ex_r["exit_idx"])].get("close_time", int(ex_r["exit_time"]) + tf_sec)),
                    "breakeven_close_ts": (
                        int(bars[int(ex_r["breakeven_idx"])].get("close_time", int(bars[int(ex_r["breakeven_idx"])]["time"]) + tf_sec))
                        if ex_r.get("breakeven_idx") is not None else None
                    ),
                    "exit_reason": str(ex_r["exit_reason"]), "ret_r": float(ex_r["ret_r"]),
                    "raw_0t_r": float(ex_r["ret_r"]), "net_1t_r": float(ex_r["net_1t_r"]),
                    "net_2t_r": float(ex_r["net_2t_r"]), "stop_trace": rep_trace,
                })

        if run_tradable:
            idx_htf_bars = {k: v for k, v in bars_by_tf.items() if k in ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")}
            for tf in timeframes:
                segs = load_pre2025_main_contract_segments(
                    code, tf, start_date=start_date, end_date=end_date,
                    archive_root=archive_root, cost_specs=specs, warmup_target_bars=320,
                    load_subbar=True, index_cache=index_cache,
                )
                for seg in segs:
                    n_segments += 1
                    if seg.series.n < 60:
                        continue
                    local_bars_by_tf: dict[str, list[dict[str, Any]]] = {tf: seg.bars_dicts}
                    for p_tf, p_list in idx_htf_bars.items():
                        if p_tf == tf:
                            continue
                        if p_list:
                            local_bars_by_tf[p_tf] = p_list
                    r_ctx = evo2_v2.REGIME_FN(code, tf, seg.bars_dicts, local_bars_by_tf)
                    raw_s = evo2_v2.ENTRY_FN(code, tf, seg.bars_dicts, local_bars_by_tf) or []
                    gated_s = [s for s in raw_s if evo2_v2.REGIME_GATE_FN(s, r_ctx)]
                    if not gated_s:
                        continue
                    seg_ectx_by_side: dict[int, dict[str, Any]] = {}
                    for s in gated_s:
                        idx = int(s["sig_idx"])
                        o_ts = int(seg.series.open_ts[idx])
                        if o_ts < seg.active_segment_start_ts or o_ts >= seg.active_segment_end_excl:
                            continue
                        sd_s = int(s["side"])
                        ec = seg_ectx_by_side.get(sd_s)
                        if ec is None:
                            ec = stre.precompute_tier_exit_context(
                                seg.series.open, seg.series.high, seg.series.low, seg.series.close, sd_s
                            )
                            seg_ectx_by_side[sd_s] = ec
                        sim_t = _simulate_evo2_exit_tradable(
                            seg.series, idx, sd_s, float(s["sl_price"]), int(s["evo_tier"]), str(s["scale"]),
                            sub_series=seg.sub_series, sub_profile=seg.sub_profile, ectx_precomputed=ec,
                        )
                        if not sim_t.get("executed"):
                            if sim_t.get("skip_reason") == "blocked_limit_lock":
                                n_skipped_ll += 1
                            elif sim_t.get("skip_reason") == "entry_gap_beyond_sl":
                                n_skipped_gap += 1
                            continue
                        tradable_cands.append({
                            **sim_t,
                            "candidate_id": f"evo2_{seg.contract_id}_{tf}_{o_ts}_{sd_s}",
                            "symbol": code, "contract_id": seg.contract_id, "timeframe": tf,
                            "side": sd_s, "evo_tier": int(s["evo_tier"]), "scale": str(s["scale"]),
                            "entry_close_ts": int(sim_t["signal_close_ts"]),
                        })

    return {
        "legacy_trades": legacy_trades,
        "replica_trades": replica_trades,
        "tradable_cands": tradable_cands,
        "n_bare": n_bare,
        "n_vetoed": n_vetoed,
        "n_segments": n_segments,
        "n_skipped_ll": n_skipped_ll,
        "n_skipped_gap": n_skipped_gap,
    }


def run_evo2_v2_three_tier_parity(
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    timeframes: Sequence[str] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d"),
    start_date: str = "2023-01-01",
    end_date: str = "2024-12-31",
    warmup_start_date: str = "2022-01-01",
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    diff_path: Path | str = DEFAULT_PARITY_DIFF_PATH,
    policy: PortfolioPolicyConfig | None = None,
    run_tradable: bool = True,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Run Tier-1 Legacy vs Tier-2 Distiller-Adapter Replica + Tier-3 Real-Contract Tradable for `Evo2 v2`."""
    if str(end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"end_date={end_date} > 2024-12-31")

    tfs_tuple = tuple(timeframes)
    tasks = [
        (str(sym), tfs_tuple, start_date, end_date, warmup_start_date, str(archive_root), bool(run_tradable))
        for sym in symbols
    ]
    if int(max_workers) > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=min(int(max_workers), len(tasks))) as pool:
            parts = list(pool.map(_evo2_parity_symbol_worker, tasks))
    else:
        parts = [_evo2_parity_symbol_worker(t) for t in tasks]

    legacy_trades: list[dict[str, Any]] = []
    replica_trades: list[dict[str, Any]] = []
    tradable_cands: list[dict[str, Any]] = []
    n_bare_entry_signals = 0
    n_vetoed_by_regime_gate = 0
    n_segments = 0
    n_skipped_ll = 0
    n_skipped_gap = 0
    for p in parts:
        legacy_trades.extend(p["legacy_trades"])
        replica_trades.extend(p["replica_trades"])
        tradable_cands.extend(p["tradable_cands"])
        n_bare_entry_signals += int(p["n_bare"])
        n_vetoed_by_regime_gate += int(p["n_vetoed"])
        n_segments += int(p["n_segments"])
        n_skipped_ll += int(p["n_skipped_ll"])
        n_skipped_gap += int(p["n_skipped_gap"])

    parity_evo2 = _evaluate_parity_gate("Evo2_v2", legacy_trades, replica_trades)
    parity_evo2["n_bare_entry_signals"] = int(n_bare_entry_signals)
    parity_evo2["n_vetoed_by_regime_gate"] = int(n_vetoed_by_regime_gate)
    _write_parity_diff_file(diff_path, "Evo2_v2", parity_evo2)

    if not parity_evo2["parity_passed"]:
        raise ParityGateFailureError(
            f"Evo2 v2 failed WO-02 parity gate! Inspect {diff_path}."
        )

    pol_cfg = policy or PortfolioPolicyConfig()
    leg_port = replay_portfolio_from_raw_candidates(
        legacy_trades, policy=PortfolioPolicyConfig(enforce_margin_cap=False, k1_per_symbol=True, k1_release_on_breakeven=True)
    )
    rep_port = replay_portfolio_from_raw_candidates(
        replica_trades, policy=PortfolioPolicyConfig(enforce_margin_cap=False, k1_per_symbol=True, k1_release_on_breakeven=True)
    )
    leg_metrics = compute_constitutional_7_metrics(leg_port["accepted_trades"], all_symbols=symbols)
    rep_metrics = compute_constitutional_7_metrics(
        rep_port["accepted_trades"], all_symbols=symbols, control_metrics=leg_metrics
    )

    out: dict[str, Any] = {
        "strategy_id": "cand_scurve_evo2_full_routed_v2",
        "window": f"{start_date}..{end_date}",
        "symbols": list(symbols),
        "timeframes": list(timeframes),
        "parity_gate": parity_evo2,
        "tier1_legacy": leg_metrics,
        "tier2_replica": rep_metrics,
        "tier3_tradable": None,
        "tradable_audit": None,
    }

    if not run_tradable:
        return out

    port_t = replay_portfolio_from_raw_candidates(tradable_cands, policy=pol_cfg)
    trad_metrics = compute_constitutional_7_metrics(
        port_t["accepted_trades"],
        all_symbols=symbols,
        control_metrics=rep_metrics,
        peak_margin_pct=port_t["peak_margin_pct"],
    )
    out["tier3_tradable"] = trad_metrics
    out["tradable_audit"] = {
        "n_contract_segments": n_segments,
        "n_tradable_raw_executed": len(tradable_cands),
        "n_accepted": port_t["n_accepted"],
        "n_blocked_by_holding_overlap": port_t["n_blocked_by_holding_overlap"],
        "n_blocked_by_margin_cap": port_t["n_blocked_by_margin_cap"],
        "n_skipped_limit_lock": n_skipped_ll,
        "n_skipped_gap_beyond_sl": n_skipped_gap,
        "peak_margin_pct": port_t["peak_margin_pct"],
        "max_concurrent_positions": port_t["max_concurrent_positions"],
        "final_equity_rmb": port_t["final_equity_rmb"],
    }
    return out


__all__ = [
    "DEFAULT_ARCHIVE_ROOT",
    "DEFAULT_PARITY_DIFF_PATH",
    "MainContractSegment",
    "ParityGateFailureError",
    "PortfolioPolicyConfig",
    "compute_constitutional_7_metrics",
    "load_pre2025_domestic_index_bars",
    "load_pre2025_main_contract_segments",
    "replay_portfolio_from_raw_candidates",
    "run_evo2_v2_three_tier_parity",
    "run_sb1_three_tier_parity",
]
