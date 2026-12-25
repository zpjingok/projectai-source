#!/usr/bin/env python3
"""WO-2 Task C Single-Source-of-Truth Causal & Mirror-Symmetric Feature Kernel.

Implements F_t-measurable, 100% dimensionless, bilateral mirror-symmetric extraction for:
- Module F1 (163 cols):
  * 149 V2.3 MODEL_149 columns (zero V8_AUDIT_ONLY columns)
  * 2 dimensionless friction & stop geometry columns (`friction_r_2t`, `risk_atr60_ratio`)
  * 12 universal trend skeleton continuous margin columns (`univ_*`, zero strategy_tag leakage)
- Module F2 (12 cols):
  * 4 pair55 deep-squat false-break reclaim columns (`p55_reclaim_*`, `p55_true_rev_unreclaimed_frac`)
  * 8 dynamic hinge "Big S Nested Small S" & continuous coil tightness/expansion columns
- Module F3 (16 cols):
  * Two-level dynamic causal HTF pyramid bridge (`htf1_*` 4x-6x mother TF + `htf2_*` macro TF)
    using `eval_dynamic_htf_bridge` on `u25` `htf_anchor_cache.npz`
- Module F4 (6 cols):
  * De-thresholded causal `[j-1, j]` (NEVER `j+1`!) homologous reserve geometry features
- Sidecar 1 (`seq64`):
  * `[N, 64, 6]` `float32` causal relative trajectory tensor over `[j-63, j]` within `obs_block`
    plus `valid_len_64` (`int16`).

Used identically by bulk extraction (`run_task_c_s1_features.py`) and zero-trust Gates 1 & 2
(`verify_and_seal_wo2.py`) so untampered vs future-tampered and original (+1) vs inverted (-1)
exercise the exact same code path.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[3]
R2_ROOT = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"

for _p in (str(REPO_ROOT), str(R2_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (  # noqa: E402
    FORBIDDEN_SYMBOLS_T5,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    SHANGHAI_UTC_OFFSET_SEC,
)
from work.evo_d13_mt1_ext_v3_r2.src.canonical_session_aggregator import (  # noqa: E402
    aggregate_5m_to_canonical_session_bars,
)
from work.evo_d13_mt1_ext_v3_r2.src.contracts_mt1_v3 import (  # noqa: E402
    build_feature_arrow_schema,
    public_column_schema_list,
)
from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_conduction_rail_kernel import (  # noqa: E402
    ALL_MA_PAIRS_55,
    PAIR55_TO_IDX,
    STATE_ORDERED_AB,
    STATE_S_RELAY_AB,
    STATE_STEADY_CRUISE_AB,
    STATE_TRUE_REVERSED_BA,
    RailQuantileConfig,
    compute_pair55_conduction,
    compute_rail_geometry,
    compute_w_coil_tilde,
    phi_spread_var,
)
from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_ma11_kernel import (  # noqa: E402
    MA11BilateralResult,
    compute_ma11_bilateral_kernel,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_htf_bridge import (  # noqa: E402
    DynamicHTFPyramidResult,
    HTFAnchorCache,
    HTFBridgeResult,
    eval_dynamic_htf_bridge,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_stream_loader import (  # noqa: E402
    ObsBlockStream,
)
from work.evo_d13_mt1_ext_v3_r2.src.run_stage import (  # noqa: E402
    _build_pure_single_tf_arrow_batch,
)

from quant_lib.entries.ma2035_wedge_pullback.v1 import scan_wedge_pullback  # noqa: E402
from quant_lib.entries.s_curve.scurve_evolved_v2 import (  # noqa: E402
    DEDUP_COOLDOWN,
    ROUTE_IN_TREND_IT3,
    TIER_C_TRIADS,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    V2_PRIORITY,
    _causal_cooldown_dedup,
    eng_v2,
    eval_premature_5_10_20_guard,
    precompute_multi_s_v5_context,
    scan_multi_ma_s_v5_for_side,
    score_event_stack_v4,
)
from quant_lib.entries.s_curve.single_ma_scurve import scan_single_ma_scurve  # noqa: E402
from quant_lib.regimes.ma_primitives import (  # noqa: E402
    evaluate_bar_arc,
    evaluate_bar_line,
    precompute_ma_primitives_context,
)


# ---------------------------------------------------------------------------
# Self-Contained PRE20 Calendar & Contract Loader (Branch-Independent)
# ---------------------------------------------------------------------------


class Pre20TradingCalendar:
    """Official trading calendar strictly capped at < 2020-01-01."""

    def __init__(self, calendar_path: Path = ARCHIVE_ROOT / "manifests" / "trading_calendar.json") -> None:
        raw = json.loads(calendar_path.read_text(encoding="utf-8"))
        dates: List[str] = []
        for item in raw["dates"]:
            if isinstance(item, dict):
                if item.get("trading") is not True:
                    continue
                ds = str(item.get("date", ""))[:10]
            else:
                ds = str(item)[:10]
            if "2015-01-01" <= ds <= "2019-12-31":
                dates.append(ds)
        dates = sorted(set(dates))
        if len(dates) < 900:
            raise RuntimeError(f"TRADING_CALENDAR_PARSE_ERROR:only {len(dates)} trading days loaded")
        self.dates: List[str] = dates
        self.date_to_idx: Dict[str, int] = {d: i for i, d in enumerate(dates)}
        self.day_ordinals: List[int] = [dt.date.fromisoformat(d).toordinal() for d in dates]

    def bar_trading_date_and_idx(self, open_ts_bj: int, is_daily: bool = False) -> Tuple[str, int]:
        d_utc = dt.datetime.fromtimestamp(int(open_ts_bj), tz=dt.timezone.utc)
        cal_date = d_utc.date()
        if is_daily:
            ds = cal_date.isoformat()
            idx = self.date_to_idx.get(ds)
            if idx is not None:
                return ds, idx
            ord_v = cal_date.toordinal()
            pos = min(max(0, bisect.bisect_left(self.day_ordinals, ord_v)), len(self.dates) - 1)
            return self.dates[pos], pos
        hm = d_utc.hour * 60 + d_utc.minute
        ord_v = cal_date.toordinal()
        pos = bisect.bisect_right(self.day_ordinals, ord_v) if hm >= 18 * 60 else bisect.bisect_left(self.day_ordinals, ord_v)
        if pos >= len(self.dates):
            return "2020-01-02", len(self.dates)
        return self.dates[pos], pos


def resolve_pre20_contract_dir(sym_contracts_root: Path, contract_id: str, dom_start_date: str) -> Optional[Path]:
    cid_dir = contract_id.replace(".", "_")
    dom_year = int(dom_start_date[:4])
    best_gen: Optional[Path] = None
    best_dist = 999
    for gc in sorted(sym_contracts_root.glob(f"{cid_dir}__*")):
        if not gc.is_dir():
            continue
        m = re.search(r"__(\d{4})$", gc.name)
        if not m:
            continue
        gy = int(m.group(1))
        if gy <= 2020:
            dist = abs(gy - dom_year)
            if dist < best_dist:
                best_dist = dist
                best_gen = gc
    if best_gen is not None and (best_gen / "5m.parquet").is_file():
        return best_gen
    plain = sym_contracts_root / cid_dir
    if plain.is_dir() and (plain / "5m.parquet").is_file():
        return plain
    return None


def _bars_from_arrays(
    open_ts: np.ndarray,
    close_ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    cal: Pre20TradingCalendar,
    dom_dates_set: set[str],
    dom_end_date: str,
) -> Tuple[List[Dict[str, Any]], List[bool], int]:
    bars: List[Dict[str, Any]] = []
    in_dom: List[bool] = []
    max_cts = 0
    for i in range(len(close_ts)):
        cts_i = int(close_ts[i])
        if cts_i >= PRE20_CUTOFF_TS:
            break
        ots_i = int(open_ts[i])
        td, d_idx = cal.bar_trading_date_and_idx(ots_i, is_daily=False)
        if td > dom_end_date:
            break
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if not (math.isfinite(oi) and math.isfinite(hi) and math.isfinite(li) and math.isfinite(ci)):
            continue
        if li > hi or oi < li or oi > hi or ci < li or ci > hi or hi <= 0.0:
            continue
        if cts_i > max_cts:
            max_cts = cts_i
        bars.append({
            "time": ots_i,
            "close_ts": cts_i,
            "open": oi,
            "high": hi,
            "low": li,
            "close": ci,
            "trading_date": td,
            "d_idx": d_idx,
        })
        in_dom.append(td in dom_dates_set)
    return bars, in_dom, max_cts


def load_contract_pre20_bars_by_tf_5_60m(
    symbol: str,
    contract_id: str,
    cdir: Path,
    dom_dates_set: set[str],
    dom_end_date: str,
    cal: Pre20TradingCalendar,
) -> Tuple[Dict[str, List[Dict[str, Any]]], int]:
    if symbol in FORBIDDEN_SYMBOLS_T5:
        raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{symbol}")
    p5 = cdir / "5m.parquet"
    if not p5.is_file():
        return {}, 0
    tbl5 = pq.read_table(p5, columns=["datetime", "open", "high", "low", "close"])
    dts5 = tbl5["datetime"].to_numpy(zero_copy_only=False).astype(np.int64)
    ots5 = (dts5 // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
    cts5 = ots5 + 300
    m5 = cts5 < PRE20_CUTOFF_TS
    if not np.any(m5):
        return {}, 0
    ots5_p, cts5_p = ots5[m5], cts5[m5]
    op5 = tbl5["open"].to_numpy(zero_copy_only=False)[m5]
    hp5 = tbl5["high"].to_numpy(zero_copy_only=False)[m5]
    lp5 = tbl5["low"].to_numpy(zero_copy_only=False)[m5]
    cp5 = tbl5["close"].to_numpy(zero_copy_only=False)[m5]

    bars_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    b5, _, global_max_cts = _bars_from_arrays(ots5_p, cts5_p, op5, hp5, lp5, cp5, cal, dom_dates_set, dom_end_date)
    bars_by_tf["5m"] = b5
    cids_5 = [contract_id] * len(ots5_p)
    for tf in ("10m", "15m", "30m", "60m"):
        agg = aggregate_5m_to_canonical_session_bars(
            symbol=symbol,
            source_timeframe="5m",
            target_timeframe=tf,
            open_ts=ots5_p,
            close_ts=cts5_p,
            contract_id=cids_5,
            open_prices=op5,
            high_prices=hp5,
            low_prices=lp5,
            close_prices=cp5,
            cutoff_mode="reject",
            suppress_carry_flat=True,
            market_profile="CN_FUTURES",
        )
        if agg.n_bars > 0:
            btf, _, mxt = _bars_from_arrays(
                agg.open_ts,
                agg.close_ts,
                agg.open_int.astype(np.float64) / float(PRICE_SCALE),
                agg.high_int.astype(np.float64) / float(PRICE_SCALE),
                agg.low_int.astype(np.float64) / float(PRICE_SCALE),
                agg.close_int.astype(np.float64) / float(PRICE_SCALE),
                cal,
                dom_dates_set,
                dom_end_date,
            )
            bars_by_tf[tf] = btf
            global_max_cts = max(global_max_cts, mxt)
        else:
            bars_by_tf[tf] = []
    return bars_by_tf, global_max_cts

# ---------------------------------------------------------------------------
# Feature Schema Constants (149 + 2 + 12 + 12 + 16 + 6 = 197 Dimensionless Features)
# ---------------------------------------------------------------------------

ARROW_SCHEMA_192: pa.Schema = build_feature_arrow_schema()
PUBLIC_SPECS_192: List[Dict[str, Any]] = public_column_schema_list()
MODEL_149_SPECS: List[Dict[str, Any]] = [c for c in PUBLIC_SPECS_192 if c["prediction_input_allowed"]]
MODEL_149_COLS: Tuple[str, ...] = tuple(c["name"] for c in MODEL_149_SPECS)
MODEL_149_DTYPES: Dict[str, str] = {c["name"]: str(c["dtype"]) for c in MODEL_149_SPECS}
assert len(MODEL_149_COLS) == 149
assert all(c["view"] != "V8_AUDIT_ONLY" and c["dimensionless"] is True for c in MODEL_149_SPECS)

F1_FRICTION_COLS: Tuple[str, ...] = (
    "friction_r_2t",
    "risk_atr60_ratio",
)

F1_UNIV_COLS: Tuple[str, ...] = (
    "univ_dist_m10_atr",
    "univ_dist_m20_atr",
    "univ_dist_m35_atr",
    "univ_slope5_m20_atr",
    "univ_slope5_m60_atr",
    "univ_curv_m20_atr",
    "univ_fan_spread_20_35_atr",
    "univ_fan_spread_20_60_atr",
    "univ_fast_conv_3_5_10_atr",
    "univ_turn_sync_3_5_atr",
    "univ_pullback_tr_compress_3v12",
    "univ_overhead_heavy_ma_wall_atr",
)

F2_PAIR55_COLS: Tuple[str, ...] = (
    "p55_reclaim_max",
    "p55_reclaim_mean",
    "p55_reclaim_frac",
    "p55_true_rev_unreclaimed_frac",
    "p55_hinge_nested_max",
    "p55_hinge_best_log_scale",
    "p55_hinge_active_count",
    "p55_s_relay_band_frac",
    "coil_inner_5_10_20_min12",
    "coil_inner_5_10_20_expand12",
    "coil_outer_10_20_35_60_min12",
    "coil_outer_10_20_35_60_expand12",
)

F3_HTF_COLS: Tuple[str, ...] = (
    "htf1_c_minus_ma20_atr",
    "htf1_c_minus_ma60_atr",
    "htf1_vel_ma10_atr",
    "htf1_vel_ma20_atr",
    "htf1_vel_ma60_atr",
    "htf1_gap_10_20_atr",
    "htf1_gap_20_60_atr",
    "htf1_pro_aligned_score",
    "htf2_c_minus_ma20_atr",
    "htf2_c_minus_ma60_atr",
    "htf2_vel_ma10_atr",
    "htf2_vel_ma20_atr",
    "htf2_vel_ma60_atr",
    "htf2_gap_10_20_atr",
    "htf2_gap_20_60_atr",
    "htf2_pro_aligned_score",
)

F4_RESERVE_COLS: Tuple[str, ...] = (
    "res_scurve_evo2_hit_dir",
    "res_scurve_evo2_tier_score",
    "res_wedge2035_hit_dir",
    "res_wedge2035_pocket_atr",
    "res_lego_arc60_s20_hit_dir",
    "res_orbit2035_gap_ratio",
)

ENGINEERED_48_COLS: Tuple[str, ...] = (
    F1_FRICTION_COLS + F1_UNIV_COLS + F2_PAIR55_COLS + F3_HTF_COLS + F4_RESERVE_COLS
)
ALL_197_FEATURE_COLS: Tuple[str, ...] = MODEL_149_COLS + ENGINEERED_48_COLS
assert len(ENGINEERED_48_COLS) == 48
assert len(ALL_197_FEATURE_COLS) == 197

# Section 4.3 Dynamic Two-Level HTF Pyramid Mapping
HTF_PYRAMID_MAP: Dict[str, Tuple[str, str]] = {
    "5m": ("30m", "240m"),
    "10m": ("60m", "240m"),
    "15m": ("60m", "240m"),
    "30m": ("120m", "1d"),
    "60m": ("240m", "1d"),
}
HTF_BRIDGE_PERIODS_5: Tuple[int, ...] = (5, 10, 20, 35, 60)

# Section 4.2 Band Pairs: 1.4 <= p_b / p_a <= 4.5
P55_BAND_PAIRS: Tuple[Tuple[int, int, int], ...] = tuple(
    (pa_i, pb_i, PAIR55_TO_IDX[(pa_i, pb_i)])
    for pa_i, pb_i in ALL_MA_PAIRS_55
    if (1.4 - 1e-12) <= (float(pb_i) / float(pa_i)) <= (4.5 + 1e-12)
)
HINGE_CANDIDATES_5: Tuple[int, ...] = (10, 20, 35, 50, 60)
HINGE_INNER_PAIRS: Dict[int, Tuple[Tuple[int, int], ...]] = {
    pk: tuple(
        (pa_i, PAIR55_TO_IDX[(pa_i, pk)])
        for pa_i in MA_PERIODS_11
        if pa_i < pk and (1.5 - 1e-12) <= (float(pk) / float(pa_i)) <= (4.5 + 1e-12)
    )
    for pk in HINGE_CANDIDATES_5
}
HINGE_OUTER_PAIRS: Dict[int, Tuple[Tuple[int, int], ...]] = {
    pk: tuple(
        (pc_i, PAIR55_TO_IDX[(pk, pc_i)])
        for pc_i in MA_PERIODS_11
        if pc_i > pk and (1.6 - 1e-12) <= (float(pc_i) / float(pk)) <= (4.5 + 1e-12)
    )
    for pk in HINGE_CANDIDATES_5
}


def _clean_z(v: float) -> float:
    return 0.0 if v == 0.0 else float(v)


# ---------------------------------------------------------------------------
# Block Prefix Integer Sum & Warmup-Safe Coil Tightness Helpers
# ---------------------------------------------------------------------------


def _build_block_lookup(st: ObsBlockStream) -> Tuple[np.ndarray, Dict[int, np.ndarray]]:
    """Build bar_to_blk_start[n] and per-block exact int64 prefix sums of close_int."""
    n = st.n_bars
    blk_starts = np.full(n, -1, dtype=np.int64)
    pref_by_blk: Dict[int, np.ndarray] = {}
    ci = st.close_int
    for blk_s, blk_e in st.valid_blocks:
        if blk_e <= blk_s:
            continue
        blk_starts[blk_s:blk_e] = blk_s
        pref = np.empty(blk_e - blk_s + 1, dtype=np.int64)
        pref[0] = 0
        np.cumsum(ci[blk_s:blk_e], out=pref[1:])
        pref_by_blk[blk_s] = pref
    return blk_starts, pref_by_blk


def _compute_coil_with_early_fallback(st: ObsBlockStream, periods: Sequence[int]) -> np.ndarray:
    """Compute exact `compute_w_coil_tilde`, filling `q_max-1 <= obs_j < 60` causally with `safe_atr60_int`."""
    arr = compute_w_coil_tilde(st, periods)
    q_tuple = tuple(int(p) for p in periods)
    q_max = q_tuple[-1]
    if q_max - 1 >= 60:
        return arr

    m_pairs = len(q_tuple) - 1
    pair_scales = [
        (
            q_tuple[k],
            q_tuple[k + 1],
            float(q_tuple[k]) * float(q_tuple[k + 1]) * math.sqrt(phi_spread_var(q_tuple[k], q_tuple[k + 1])),
        )
        for k in range(m_pairs)
    ]
    ci = st.close_int
    denom = st.safe_atr60_int
    for blk_s, blk_e in st.valid_blocks:
        length = blk_e - blk_s
        lo = q_max - 1
        hi = min(60, length)
        if hi <= lo:
            continue
        pref = np.empty(hi + 1, dtype=np.int64)
        pref[0] = 0
        np.cumsum(ci[blk_s : blk_s + hi], out=pref[1:])
        a_v = denom[blk_s + lo : blk_s + hi]
        acc = np.zeros(hi - lo, dtype=np.float64)
        for qa, qb, scale_ab in pair_scales:
            sa = pref[lo + 1 : hi + 1] - pref[lo + 1 - qa : hi + 1 - qa]
            sb = pref[lo + 1 : hi + 1] - pref[lo + 1 - qb : hi + 1 - qb]
            acc += np.abs(qb * sa - qa * sb).astype(np.float64) / (scale_ab * a_v)
        arr[blk_s + lo : blk_s + hi] = acc / float(m_pairs)
    return arr


# ---------------------------------------------------------------------------
# Module F4 Causal Block Precomputation (Zero Future Lookahead, Exact Mirror)
# ---------------------------------------------------------------------------


def _fast_exact_gold_a_it_events(
    o_rel: np.ndarray,
    h_rel: np.ndarray,
    l_rel: np.ndarray,
    c_rel: np.ndarray,
    *,
    sides_needed: Tuple[int, ...],
    min_j: int = 0,
    cooldown: int = DEDUP_COOLDOWN,
) -> List[Dict[str, Any]]:
    """Bit-for-bit identical `scan_scurve_evolved_v2(mode='gold_a_it')` skipping unused `raw_fsm_t12`
    and evaluating only `sides_needed` (`+1` and/or `-1`).
    """
    n = len(c_rel)
    t_seq = np.arange(1, n + 1, dtype=np.int64) * 60
    ctx_v2 = eng_v2.precompute_engine_context(o_rel, h_rel, l_rel, c_rel, t_seq, tf_sec=60, shift_p0=True)
    ctx_reg = precompute_multi_s_v5_context(o_rel, h_rel, l_rel, c_rel)

    sides_set = set(sides_needed)
    v2_raw_bars: Dict[int, np.ndarray] = {sd: np.zeros(n, dtype=bool) for sd in sides_needed}
    v2_raw_events: List[Dict[str, Any]] = []
    scan_lo = max(0, int(min_j) - cooldown - 2)

    for scale_key, track_key, prio in V2_PRIORITY:
        scans = eng_v2.scan_series_dual_track(ctx_v2, scale_key=scale_key, min_j=scan_lo)
        for ev in scans[track_key]:
            sd = int(ev["side"])
            if sd not in sides_set:
                continue
            jv = int(ev["j"])
            v2_raw_bars[sd][jv] = True
            if jv >= int(min_j):
                v2_raw_events.append(
                    {"j": jv, "side": sd, "scale": scale_key, "track": track_key, "prio": prio}
                )

    v2_dedup = _causal_cooldown_dedup(v2_raw_events, cooldown=cooldown)
    v2_scores: Dict[Tuple[int, str], Dict[str, np.ndarray]] = {}
    for sd in sides_needed:
        for scale_key in ("10_20_35", "5_10_20"):
            idxs = [ev["j"] for ev in v2_dedup if ev["side"] == sd and ev["scale"] == scale_key]
            if idxs:
                v2_scores[(sd, scale_key)] = score_event_stack_v4(ctx_reg, sd, scale_key, idxs)

    tier_a: List[Dict[str, Any]] = []
    for ev in v2_dedup:
        jv = int(ev["j"])
        sd = int(ev["side"])
        scale_key = str(ev["scale"])
        track_key = str(ev["track"])
        sc = v2_scores[(sd, scale_key)]
        d_mask = int(sc["defect_mask"][jv])
        nd = int(sc["n_defects"][jv])
        ma_pos = int(sc["n_ma_pos"][jv])
        d4_d9 = (track_key == "track2_b5") and ((d_mask & (1 << 3)) != 0) and ((d_mask & (1 << 8)) != 0)
        eff_def = nd - (1 if d4_d9 else 0)
        is_prem = (scale_key == "5_10_20") and eval_premature_5_10_20_guard(ctx_reg, sd, jv)
        if not (is_prem or eff_def >= 2) and ma_pos >= 7:
            tier_a.append(
                {"j": jv, "side": sd, "prio": int(ev["prio"]), "n_ma_pos": ma_pos, "eff_defects": eff_def}
            )

    tier_c_raw: List[Dict[str, Any]] = []
    for sd in sides_needed:
        for tr_s, prio in TIER_C_TRIADS:
            v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
            mask = (
                (v5["state"] > 0)
                & (v5["source_route"] == ROUTE_IN_TREND_IT3)
                & ((v5["tier"] == TIER_T1_CORE) | (v5["tier"] == TIER_T2_GOOD))
            )
            for jf in np.where(mask)[0]:
                jf_i = int(jf)
                if jf_i < int(min_j) or np.any(v2_raw_bars[sd][max(0, jf_i - cooldown) : jf_i + 1]):
                    continue
                tier_c_raw.append(
                    {
                        "j": jf_i,
                        "side": sd,
                        "prio": prio,
                        "n_ma_pos": int(v5["n_ma_pos"][jf_i]),
                        "eff_defects": int(v5["n_defects"][jf_i]),
                    }
                )
    tier_c = _causal_cooldown_dedup(tier_c_raw, cooldown=cooldown)
    return _causal_cooldown_dedup(tier_a + tier_c, cooldown=cooldown)


def _precompute_f4_block_events(
    st: ObsBlockStream,
    target_js: Sequence[int],
    target_sides: Sequence[int],
) -> Dict[int, Dict[str, Any]]:
    """Precompute F4 reserve triggers strictly causally from `blk_s` up to `max_target_j` per block."""
    by_blk_max: Dict[int, int] = {}
    by_blk_min: Dict[int, int] = {}
    by_blk_sides: Dict[int, set[int]] = {}
    for blk_s, blk_e in st.valid_blocks:
        for j, sd in zip(target_js, target_sides):
            if blk_s <= j < blk_e:
                if blk_s not in by_blk_max or j > by_blk_max[blk_s]:
                    by_blk_max[blk_s] = j
                if blk_s not in by_blk_min or j < by_blk_min[blk_s]:
                    by_blk_min[blk_s] = j
                by_blk_sides.setdefault(blk_s, set()).add(int(sd))

    out: Dict[int, Dict[str, Any]] = {}
    for blk_s, max_j in by_blk_max.items():
        min_obs_j = by_blk_min[blk_s] - blk_s
        sides_needed = tuple(sorted(by_blk_sides[blk_s]))
        end_idx = max_j + 1
        len_sub = end_idx - blk_s
        p0_int = int(st.close_int[blk_s])
        o_rel = (st.open_int[blk_s:end_idx] - p0_int).astype(np.float64)
        h_rel = (st.high_int[blk_s:end_idx] - p0_int).astype(np.float64)
        l_rel = (st.low_int[blk_s:end_idx] - p0_int).astype(np.float64)
        c_rel = (st.close_int[blk_s:end_idx] - p0_int).astype(np.float64)

        evo2_hit_score: Dict[Tuple[int, int], float] = {}
        if len_sub >= 25:
            evo_min_j = max(0, min_obs_j - 80)
            evo_events = _fast_exact_gold_a_it_events(
                o_rel, h_rel, l_rel, c_rel, sides_needed=sides_needed, min_j=evo_min_j
            )
            for ev in evo_events:
                jev = int(ev["j"])
                sdev = int(ev["side"])
                ma_pos = float(ev.get("n_ma_pos", 6))
                eff_def = float(ev.get("eff_defects", 0))
                t_score = max(0.05, min(1.0, (ma_pos / 8.0) * (1.0 - 0.25 * eff_def)))
                prev = evo2_hit_score.get((jev, sdev), 0.0)
                if t_score > prev:
                    evo2_hit_score[(jev, sdev)] = t_score

        wedge_hits: set[Tuple[int, int]] = set()
        lego_hits: set[Tuple[int, int]] = set()
        if len_sub >= 42:
            prim_ctx = precompute_ma_primitives_context(
                o_rel, h_rel, l_rel, c_rel, periods=(3, 5, 10, 20, 35, 60)
            )
            side_arg = sides_needed[0] if len(sides_needed) == 1 else None
            for wh in scan_wedge_pullback(prim_ctx, variant="W2_DualForwardJaw", side=side_arg):
                wedge_hits.add((int(wh["j"]), int(wh["side"])))

            if len_sub >= 80:
                raw_s20 = scan_single_ma_scurve(prim_ctx, 20, side=side_arg, dedup_same_valley=True)
                for sg in raw_s20:
                    jsg = int(sg["sig_idx"])
                    if jsg < max(0, min_obs_j - 2):
                        continue
                    sdsg = int(sg["side"])
                    if (
                        bool(evaluate_bar_arc(prim_ctx, 60, jsg, side=sdsg, max_age_p=1.50)["is_arc_to_line_dir"])
                        and bool(evaluate_bar_line(prim_ctx, 35, jsg, side=sdsg)["is_line_dir"])
                    ):
                        lego_hits.add((jsg, sdsg))

        out[blk_s] = {
            "evo2_hit_score": evo2_hit_score,
            "wedge_hits": wedge_hits,
            "lego_hits": lego_hits,
        }
    return out


# ---------------------------------------------------------------------------
# Module F3 Causal HTF Extraction (with Exact Int64 Early-Contract Fallback)
# ---------------------------------------------------------------------------


def _extract_htf_level_8_at_bar(
    br: HTFBridgeResult,
    anchor: HTFAnchorCache,
    cid_anchor_pos: Optional[np.ndarray],
    j: int,
    direction: int,
) -> Tuple[float, float, float, float, float, float, float, float]:
    """Extract 8 dimensionless directional metrics for one HTF level at LTF bar `j`."""
    s = float(direction)

    def _get_dc_and_vel(p: int) -> Tuple[float, float, bool]:
        if bool(br.running_ready[p][j]):
            dc = _clean_z(s * float(br.dist_c_run[p][j]))
            vl = _clean_z(s * float(br.vel_run[p][j])) if bool(br.running_vel_ready[p][j]) else 0.0
            return dc, vl, bool(br.running_vel_ready[p][j])

        # Causal early-contract warmup fallback when u_last >= 0 has 1 <= streak_valid < max(p, 61)
        u = int(br.u_last[j])
        if u < 0 or not bool(br.htf_ready[j]):
            return 0.0, 0.0, False

        sv = int(anchor.streak_valid[u])
        a_prev = float(anchor.safe_atr60_int[u])
        if sv < 1 or not (math.isfinite(a_prev) and a_prev > 0.0):
            return 0.0, 0.0, False

        has_run = bool(br.has_running_htf[j]) and bool(br.ltf_window_clean[j])
        c_tau = int(br.run_close_int[j]) if has_run else int(anchor.close_int[u])

        if has_run:
            # Synthesize effective window of length p_eff = min(p, sv + 1) using confirmed closes + c_tau
            k_prev = min(p - 1, sv)
            # Note: anchor indices for this contract are contiguous inside its obs_block
            u_start = u - k_prev + 1
            if k_prev > 0 and int(anchor.obs_block_id[u_start]) == int(anchor.obs_block_id[u]):
                sum_prev_k = int(np.sum(anchor.close_int[u_start : u + 1]))
                p_eff = k_prev + 1
                sum_eff = sum_prev_k + c_tau
                dc = _clean_z(s * float(p_eff * c_tau - sum_eff) / (float(p_eff) * a_prev))
                c_roll = int(anchor.close_int[u_start])
                vl = _clean_z(s * float(c_tau - c_roll) / (float(p_eff) * a_prev))
                return dc, vl, True
            return 0.0, 0.0, False
        else:
            p_eff = min(p, sv)
            u_start = u - p_eff + 1
            if p_eff >= 2 and int(anchor.obs_block_id[u_start]) == int(anchor.obs_block_id[u]):
                sum_eff = int(np.sum(anchor.close_int[u_start : u + 1]))
                dc = _clean_z(s * float(p_eff * c_tau - sum_eff) / (float(p_eff) * a_prev))
                c_roll = int(anchor.close_int[u_start])
                vl = _clean_z(s * float(c_tau - c_roll) / (float(p_eff) * a_prev))
                return dc, vl, True
            return 0.0, 0.0, False

    _ = cid_anchor_pos
    dc5, v5, r5 = _get_dc_and_vel(5)
    dc10, v10, r10 = _get_dc_and_vel(10)
    dc20, v20, r20 = _get_dc_and_vel(20)
    dc35, v35, r35 = _get_dc_and_vel(35)
    dc60, v60, r60 = _get_dc_and_vel(60)
    _ = (dc5, dc35)

    # Exact int64-derived gap identity: s*(SMA_a - SMA_b)/ATR == s*(C - SMA_b)/ATR - s*(C - SMA_a)/ATR
    gap_10_20 = _clean_z(dc20 - dc10)
    gap_20_60 = _clean_z(dc60 - dc20)

    rdy_vels = [v for v, r in ((v5, r5), (v10, r10), (v20, r20), (v35, r35), (v60, r60)) if r]
    if rdy_vels:
        pro_score = float(sum(1 for v in rdy_vels if v > 0.0)) / float(len(rdy_vels))
    else:
        pro_score = 0.5

    return (
        dc20,
        dc60,
        v10,
        v20,
        v60,
        gap_10_20,
        gap_20_60,
        pro_score,
    )


# ---------------------------------------------------------------------------
# Unified Contract-Level Feature & Seq64 Extractor
# ---------------------------------------------------------------------------


def extract_all_features_for_contract_requests(
    st: ObsBlockStream,
    requests: Sequence[Dict[str, Any]],
    *,
    htf1_anchor: HTFAnchorCache,
    htf2_anchor: HTFAnchorCache,
    rail_cfg_10_20: Optional[RailQuantileConfig] = None,
    prejoined_model149_rows: Optional[Mapping[Tuple[int, int], Mapping[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], np.ndarray, np.ndarray]:
    """Extract all 197 dimensionless features + `[M, 64, 6]` `seq64` for `M` signal requests on one `(contract, tf)`.

    Each request dict must contain:
      `sample_hash_id`: str
      `close_ts`: int (entry_close_ts)
      `side`: int (+1 or -1)
      `tick_size`: float
      `risk_points`: float

    If `prejoined_model149_rows` is None (e.g. during Gate 1 Future-Tamper or Gate 2 Mirror-Symmetry),
    `MODEL_149` is computed directly in-memory from `(st, ma, cond55, w_coil_5_10_20, rail_cfg_10_20)`.
    """
    m_req = len(requests)
    if m_req == 0:
        return [], np.empty((0, 64, 6), dtype=np.float32), np.empty(0, dtype=np.int16)

    if st.max_close_ts is not None and st.max_close_ts >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"KERNEL_PRE20_BREACH:{st.max_close_ts}")

    # Map close_ts -> bar index j in ObsBlockStream
    cts_to_j: Dict[int, int] = {int(ts): idx for idx, ts in enumerate(st.close_ts.tolist())}
    req_js: List[int] = []
    for rq in requests:
        ts_q = int(rq["close_ts"])
        if ts_q not in cts_to_j:
            raise RuntimeError(f"SIGNAL_CLOSE_TS_NOT_FOUND_IN_U25_STREAM:{st.symbol}:{st.contract_id[0]}:{st.timeframe}:{ts_q}")
        req_js.append(cts_to_j[ts_q])

    ma: MA11BilateralResult = compute_ma11_bilateral_kernel(st)
    cond55 = compute_pair55_conduction(st, ma, pairs=ALL_MA_PAIRS_55)
    w_inner_5_10_20 = _compute_coil_with_early_fallback(st, (5, 10, 20))
    w_outer_10_20_35_60 = _compute_coil_with_early_fallback(st, (10, 20, 35, 60))

    # In-memory MODEL_149 fallback (used in Gate 1 & Gate 2 or verification cross-check)
    inmem_m149_by_j_dir: Dict[Tuple[int, int], Dict[str, Any]] = {}
    if prejoined_model149_rows is None:
        if rail_cfg_10_20 is None:
            raise ValueError("rail_cfg_10_20 required when prejoined_model149_rows is None")
        w_coil_raw = compute_w_coil_tilde(st, (5, 10, 20))
        rg_l = compute_rail_geometry(st, ma.long, (10, 20), rail_cfg_10_20)
        rg_s = compute_rail_geometry(st, ma.short, (10, 20), rail_cfg_10_20)
        batch = _build_pure_single_tf_arrow_batch(
            st=st,
            ma=ma,
            cond55=cond55,
            w_coil_5_10_20=w_coil_raw,
            rg_long=rg_l,
            rg_short=rg_s,
            arrow_schema=ARROW_SCHEMA_192,
        )
        # Bilateral batch stores n_bars (+1) followed by n_bars (-1)
        n_b = st.n_bars
        col_arrays = {col: batch.column(col) for col in MODEL_149_COLS}
        unique_j_dir = sorted({(req_js[i], int(requests[i]["side"])) for i in range(m_req)})
        for j_val, sd_val in unique_j_dir:
            row_pos = j_val if sd_val == 1 else (n_b + j_val)
            inmem_m149_by_j_dir[(j_val, sd_val)] = {
                col: col_arrays[col][row_pos].as_py() for col in MODEL_149_COLS
            }

    # Dynamic Two-Level HTF Pyramid Bridge
    pyr: DynamicHTFPyramidResult = eval_dynamic_htf_bridge(
        st, [htf1_anchor, htf2_anchor], periods=HTF_BRIDGE_PERIODS_5
    )
    br1 = pyr.level(htf1_anchor.timeframe)
    br2 = pyr.level(htf2_anchor.timeframe)

    # Block prefix integer sums & causal F4 events up to max(req_js) per block
    blk_starts, pref_by_blk = _build_block_lookup(st)
    req_sides = [int(rq["side"]) for rq in requests]
    f4_by_blk = _precompute_f4_block_events(st, req_js, req_sides)

    c_int = st.close_int
    o_int = st.open_int
    h_int = st.high_int
    l_int = st.low_int
    tr_int = st.tr_int
    a60_arr = st.safe_atr60_int
    tick_arr = st.tick_int_arr

    out_rows: List[Dict[str, Any]] = []
    seq64_out = np.zeros((m_req, 64, 6), dtype=np.float32)
    vlen64_out = np.zeros(m_req, dtype=np.int16)

    for idx_r, rq in enumerate(requests):
        j = req_js[idx_r]
        cts_q = int(rq["close_ts"])
        sd = int(rq["side"])
        s = float(sd)
        tk = float(rq["tick_size"])
        rk_pts = float(rq["risk_points"])

        blk_s = int(blk_starts[j])
        if blk_s < 0:
            raise RuntimeError(f"SIGNAL_ON_INVALID_OBS_BLOCK:{st.symbol}:{st.timeframe}:j={j}")
        obs_j = int(st.obs_idx_in_block[j])
        assert obs_j == j - blk_s
        pref = pref_by_blk[blk_s]

        def S(p: int, k: int) -> int:
            ok = k - blk_s
            return int(pref[ok + 1] - pref[ok + 1 - p])

        a60 = float(a60_arr[j])
        tk_int = int(tick_arr[j])

        # ------------------------------------------------------------------
        # 1. Module F1: MODEL_149 + Friction/Stop (2) + Universal Margins (12)
        # ------------------------------------------------------------------
        if prejoined_model149_rows is not None:
            m149 = prejoined_model149_rows.get((cts_q, sd))
            if m149 is None:
                raise RuntimeError(
                    f"MISSING_U25_MODEL149_JOIN:{st.symbol}:{st.contract_id[j]}:{st.timeframe}:ts={cts_q}:sd={sd}"
                )
        else:
            m149 = inmem_m149_by_j_dir[(j, sd)]

        row_dict: Dict[str, Any] = {"sample_hash_id": str(rq["sample_hash_id"])}
        for col in MODEL_149_COLS:
            row_dict[col] = m149[col]

        row_dict["friction_r_2t"] = np.float32((2.0 * tk) / rk_pts)
        row_dict["risk_atr60_ratio"] = np.float32((rk_pts * float(PRICE_SCALE)) / a60)

        cj_i = int(c_int[j])
        row_dict["univ_dist_m10_atr"] = np.float32(
            _clean_z(s * float(10 * cj_i - S(10, j)) / (10.0 * a60)) if obs_j >= 9 else 0.0
        )
        row_dict["univ_dist_m20_atr"] = np.float32(
            _clean_z(s * float(20 * cj_i - S(20, j)) / (20.0 * a60)) if obs_j >= 19 else 0.0
        )
        row_dict["univ_dist_m35_atr"] = np.float32(
            _clean_z(s * float(35 * cj_i - S(35, j)) / (35.0 * a60)) if obs_j >= 34 else 0.0
        )
        row_dict["univ_slope5_m20_atr"] = np.float32(
            _clean_z(s * float(S(20, j) - S(20, j - 5)) / (20.0 * a60)) if obs_j >= 24 else 0.0
        )
        if obs_j >= 64:
            slp60 = _clean_z(s * float(S(60, j) - S(60, j - 5)) / (60.0 * a60))
        elif obs_j >= 60:
            slp60 = _clean_z(
                s * float(S(60, j) - S(60, blk_s + 59)) * (5.0 / float(obs_j - 59)) / (60.0 * a60)
            )
        else:
            slp60 = 0.0
        row_dict["univ_slope5_m60_atr"] = np.float32(slp60)

        row_dict["univ_curv_m20_atr"] = np.float32(
            _clean_z(s * float(S(20, j) - 2 * S(20, j - 2) + S(20, j - 4)) / (20.0 * a60))
            if obs_j >= 23
            else 0.0
        )
        row_dict["univ_fan_spread_20_35_atr"] = np.float32(
            _clean_z(s * float(35 * S(20, j) - 20 * S(35, j)) / (700.0 * a60)) if obs_j >= 34 else 0.0
        )
        row_dict["univ_fan_spread_20_60_atr"] = np.float32(
            _clean_z(s * float(3 * S(20, j) - S(60, j)) / (60.0 * a60)) if obs_j >= 59 else 0.0
        )
        if obs_j >= 9:
            m3_30 = 10 * S(3, j)
            m5_30 = 6 * S(5, j)
            m10_30 = 3 * S(10, j)
            conv_3510 = float(max(m3_30, m5_30, m10_30) - min(m3_30, m5_30, m10_30)) / (30.0 * a60)
        else:
            conv_3510 = 0.0
        row_dict["univ_fast_conv_3_5_10_atr"] = np.float32(conv_3510)

        if obs_j >= 6:
            v3_u = s * float(cj_i - int(c_int[j - 3])) / (3.0 * a60)
            v5_u = s * float(cj_i - int(c_int[j - 5])) / (5.0 * a60)
            a3_u = s * float((cj_i - int(c_int[j - 3])) - (int(c_int[j - 1]) - int(c_int[j - 4]))) / (3.0 * a60)
            a5_u = s * float((cj_i - int(c_int[j - 5])) - (int(c_int[j - 1]) - int(c_int[j - 6]))) / (5.0 * a60)
            tsync = _clean_z(0.5 * (v3_u + v5_u) + 0.5 * min(a3_u, a5_u))
        else:
            tsync = 0.0
        row_dict["univ_turn_sync_3_5_atr"] = np.float32(tsync)

        if obs_j >= 15:
            tr3 = float(np.sum(tr_int[j - 3 : j])) / 3.0
            tr12 = max(float(np.sum(tr_int[j - 15 : j - 3])) / 12.0, float(tk_int))
            tr_comp = tr3 / tr12
        elif obs_j >= 5:
            tr3 = float(np.sum(tr_int[j - 2 : j])) / 2.0
            tr12 = max(float(np.mean(tr_int[blk_s + 1 : j - 2])), float(tk_int))
            tr_comp = tr3 / tr12
        else:
            tr_comp = 1.0
        row_dict["univ_pullback_tr_compress_3v12"] = np.float32(tr_comp)

        best_wall = 4.0
        for p_hv in (120, 168, 300, 600):
            if obs_j >= p_hv:
                vel_hv = s * float(cj_i - int(c_int[j - p_hv]))
                dist_ahead = s * float(S(p_hv, j) - p_hv * cj_i) / (float(p_hv) * a60)
                if vel_hv <= 0.0 and 0.0 < dist_ahead < best_wall:
                    best_wall = dist_ahead
        row_dict["univ_overhead_heavy_ma_wall_atr"] = np.float32(best_wall)

        # ------------------------------------------------------------------
        # 2. Module F2: pair55 Deep-Squat Reclaim (4) + Dynamic Hinge & Coil (8)
        # ------------------------------------------------------------------
        ma_sd = ma.side(sd)
        cd_sd = cond55.side(sd)

        def _reclaim_ab(pa_i: int, pb_i: int, p_idx: int) -> float:
            if int(ma_sd.l_act[pa_i][j]) != 1 or int(ma_sd.l_act[pb_i][j]) != 1:
                return 0.0
            g_v = float(cd_sd.gap_g[p_idx, j])
            if not (math.isfinite(g_v) and g_v > 0.0):
                return 0.0
            tab = int(ma_sd.tau_act_obs_idx[pb_i][j])
            tbk = int(cd_sd.tau_break_obs_idx[p_idx, j])
            taa = int(ma_sd.tau_act_obs_idx[pa_i][j])
            if 0 <= tab < tbk < taa <= obs_j:
                return math.exp(-float(obs_j - taa) / (0.5 * float(pa_i)))
            return 0.0

        rec_vals: List[float] = []
        n_band_ready = 0
        n_rec_pos = 0
        n_true_rev_unrec = 0
        n_s_relay_band = 0
        for pa_i, pb_i, p_idx in P55_BAND_PAIRS:
            st_c = int(cd_sd.state_code[p_idx, j])
            if st_c < 0:
                continue
            n_band_ready += 1
            rv = _reclaim_ab(pa_i, pb_i, p_idx)
            rec_vals.append(rv)
            if rv > 0.0:
                n_rec_pos += 1
            if st_c == STATE_TRUE_REVERSED_BA and rv == 0.0:
                n_true_rev_unrec += 1
            if st_c == STATE_S_RELAY_AB:
                n_s_relay_band += 1

        if n_band_ready > 0:
            row_dict["p55_reclaim_max"] = np.float32(max(rec_vals))
            row_dict["p55_reclaim_mean"] = np.float32(sum(rec_vals) / float(n_band_ready))
            row_dict["p55_reclaim_frac"] = np.float32(float(n_rec_pos) / float(n_band_ready))
            row_dict["p55_true_rev_unreclaimed_frac"] = np.float32(float(n_true_rev_unrec) / float(n_band_ready))
            row_dict["p55_s_relay_band_frac"] = np.float32(float(n_s_relay_band) / float(n_band_ready))
        else:
            row_dict["p55_reclaim_max"] = np.float32(0.0)
            row_dict["p55_reclaim_mean"] = np.float32(0.0)
            row_dict["p55_reclaim_frac"] = np.float32(0.0)
            row_dict["p55_true_rev_unreclaimed_frac"] = np.float32(0.0)
            row_dict["p55_s_relay_band_frac"] = np.float32(0.0)

        best_hinge_coup = 0.0
        best_hinge_pk = 20
        hinge_active_cnt = 0
        for pk in HINGE_CANDIDATES_5:
            # I_inner(p_k; j)
            i_in = 0.0
            for pa_i, p_idx in HINGE_INNER_PAIRS[pk]:
                st_ak = int(cd_sd.state_code[p_idx, j])
                if st_ak < 0:
                    continue
                rv_ak = _reclaim_ab(pa_i, pk, p_idx)
                if st_ak == STATE_S_RELAY_AB:
                    sc_in = 1.0
                elif rv_ak > 0.0:
                    sc_in = 0.85 * rv_ak
                elif st_ak in (STATE_ORDERED_AB, STATE_STEADY_CRUISE_AB):
                    zc_a = float(ma_sd.z_curv[pa_i][j])
                    zv_a = float(ma_sd.z_vel[pa_i][j])
                    if int(ma_sd.l_act[pa_i][j]) == 1 and math.isfinite(zc_a) and zc_a > 0.0 and math.isfinite(zv_a) and zv_a > 0.0:
                        sc_in = 0.6
                    else:
                        sc_in = 0.0
                else:
                    sc_in = 0.0
                if sc_in > i_in:
                    i_in = sc_in

            # I_outer(p_k; j) across all cross-interlayer ceiling MAs p_c
            i_out = 0.0
            if i_in > 0.0:
                for pc_i, p_idx in HINGE_OUTER_PAIRS[pk]:
                    if int(ma_sd.l_act[pc_i][j]) != 1:
                        continue
                    g_kc = float(cd_sd.gap_g[p_idx, j])
                    if not (math.isfinite(g_kc) and g_kc > 0.0):
                        continue
                    st_kc = int(cd_sd.state_code[p_idx, j])
                    if st_kc in (STATE_STEADY_CRUISE_AB, STATE_S_RELAY_AB, STATE_ORDERED_AB) or _reclaim_ab(pk, pc_i, p_idx) > 0.0:
                        th = math.tanh(g_kc)
                        if th > i_out:
                            i_out = th

            coup = i_in * i_out
            if coup > 0.0:
                hinge_active_cnt += 1
                if coup > best_hinge_coup:
                    best_hinge_coup = coup
                    best_hinge_pk = pk

        row_dict["p55_hinge_nested_max"] = np.float32(best_hinge_coup)
        row_dict["p55_hinge_best_log_scale"] = np.float32(
            _clean_z(math.log(float(best_hinge_pk) / 20.0)) if best_hinge_coup > 0.0 else 0.0
        )
        row_dict["p55_hinge_active_count"] = np.float32(float(hinge_active_cnt))

        w_lo = max(blk_s, j - 12)
        wi_seg = w_inner_5_10_20[w_lo : j + 1]
        wi_fin = wi_seg[np.isfinite(wi_seg)]
        if wi_fin.size > 0 and math.isfinite(float(w_inner_5_10_20[j])):
            wi_min = float(np.min(wi_fin))
            wi_exp = max(0.0, float(w_inner_5_10_20[j]) - wi_min)
        else:
            wi_min, wi_exp = 0.0, 0.0
        row_dict["coil_inner_5_10_20_min12"] = np.float32(wi_min)
        row_dict["coil_inner_5_10_20_expand12"] = np.float32(wi_exp)

        wo_seg = w_outer_10_20_35_60[w_lo : j + 1]
        wo_fin = wo_seg[np.isfinite(wo_seg)]
        if wo_fin.size > 0 and math.isfinite(float(w_outer_10_20_35_60[j])):
            wo_min = float(np.min(wo_fin))
            wo_exp = max(0.0, float(w_outer_10_20_35_60[j]) - wo_min)
        else:
            wo_min, wo_exp = 0.0, 0.0
        row_dict["coil_outer_10_20_35_60_min12"] = np.float32(wo_min)
        row_dict["coil_outer_10_20_35_60_expand12"] = np.float32(wo_exp)

        # ------------------------------------------------------------------
        # 3. Module F3: Two-Level Dynamic HTF Pyramid Bridge (16 cols)
        # ------------------------------------------------------------------
        h1_vals = _extract_htf_level_8_at_bar(br1, htf1_anchor, None, j, sd)
        h2_vals = _extract_htf_level_8_at_bar(br2, htf2_anchor, None, j, sd)
        for c_name, val in zip(F3_HTF_COLS[:8], h1_vals):
            row_dict[c_name] = np.float32(val)
        for c_name, val in zip(F3_HTF_COLS[8:], h2_vals):
            row_dict[c_name] = np.float32(val)

        # ------------------------------------------------------------------
        # 4. Module F4: De-Thresholded Causal [j-1, j] Reserve Geometry (6 cols)
        # ------------------------------------------------------------------
        f4_blk = f4_by_blk[blk_s]
        evo_map = f4_blk["evo2_hit_score"]
        wg_set = f4_blk["wedge_hits"]
        lg_set = f4_blk["lego_hits"]

        # Strictly causal left neighborhood [max(0, obs_j - 1), obs_j] — NEVER obs_j + 1!
        cand_obs = (obs_j,) if obs_j == 0 else (obs_j - 1, obs_j)
        evo_sc = max((evo_map.get((ok_i, sd), 0.0) for ok_i in cand_obs), default=0.0)
        row_dict["res_scurve_evo2_hit_dir"] = np.float32(1.0 if evo_sc > 0.0 else 0.0)
        row_dict["res_scurve_evo2_tier_score"] = np.float32(evo_sc)

        wg_hit = any((ok_i, sd) in wg_set for ok_i in cand_obs)
        row_dict["res_wedge2035_hit_dir"] = np.float32(1.0 if wg_hit else 0.0)

        if obs_j >= 34:
            x_adv_j = int(l_int[j]) if sd == 1 else int(h_int[j])
            # Signed pullback penetration into MA20 toward MA35 in ATR60 units
            pocket_v = _clean_z(s * float(S(20, j) - 20 * x_adv_j) / (20.0 * a60))
        else:
            pocket_v = 0.0
        row_dict["res_wedge2035_pocket_atr"] = np.float32(pocket_v)

        lg_hit = any((ok_i, sd) in lg_set for ok_i in cand_obs)
        row_dict["res_lego_arc60_s20_hit_dir"] = np.float32(1.0 if lg_hit else 0.0)

        if obs_j >= 43:
            g_cur = s * float(35 * S(20, j) - 20 * S(35, j))
            g_area10 = sum(abs(float(35 * S(20, j - u) - 20 * S(35, j - u))) for u in range(10)) / 10.0
            orb_ratio = _clean_z(g_cur / max(g_area10, 700.0 * float(tk_int)))
        elif obs_j >= 34:
            g_cur = s * float(35 * S(20, j) - 20 * S(35, j))
            orb_ratio = _clean_z(g_cur / max(abs(g_cur), 700.0 * float(tk_int)))
        else:
            orb_ratio = 0.0
        row_dict["res_orbit2035_gap_ratio"] = np.float32(orb_ratio)

        out_rows.append(row_dict)

        # ------------------------------------------------------------------
        # 5. Sidecar 1: Causal 64-Frame Trajectory Tensor [j-63 .. j]
        # ------------------------------------------------------------------
        vlen = min(64, obs_j + 1)
        vlen64_out[idx_r] = np.int16(vlen)
        for f_pos in range(64):
            back = 63 - f_pos
            tau = j - back
            if tau < blk_s:
                tau = blk_s
            obs_tau = tau - blk_s
            c_t = int(c_int[tau])
            o_t = int(o_int[tau])
            h_t = int(h_int[tau])
            l_t = int(l_int[tau])

            ch0 = _clean_z(s * float(c_t - cj_i) / a60)
            ch1 = float(h_t - l_t) / a60
            ch2 = _clean_z(s * float(c_t - o_t) / a60)

            p5_eff = min(5, obs_tau + 1)
            s5_t = int(pref[obs_tau + 1] - pref[obs_tau + 1 - p5_eff])
            ch3 = _clean_z(s * float(s5_t - p5_eff * cj_i) / (float(p5_eff) * a60))

            p20_eff = min(20, obs_tau + 1)
            s20_t = int(pref[obs_tau + 1] - pref[obs_tau + 1 - p20_eff])
            ch4 = _clean_z(s * float(s20_t - p20_eff * cj_i) / (float(p20_eff) * a60))

            p60_eff = min(60, obs_tau + 1)
            s60_t = int(pref[obs_tau + 1] - pref[obs_tau + 1 - p60_eff])
            ch5 = _clean_z(s * float(s60_t - p60_eff * cj_i) / (float(p60_eff) * a60))

            seq64_out[idx_r, f_pos, 0] = np.float32(ch0)
            seq64_out[idx_r, f_pos, 1] = np.float32(ch1)
            seq64_out[idx_r, f_pos, 2] = np.float32(ch2)
            seq64_out[idx_r, f_pos, 3] = np.float32(ch3)
            seq64_out[idx_r, f_pos, 4] = np.float32(ch4)
            seq64_out[idx_r, f_pos, 5] = np.float32(ch5)

    return out_rows, seq64_out, vlen64_out
