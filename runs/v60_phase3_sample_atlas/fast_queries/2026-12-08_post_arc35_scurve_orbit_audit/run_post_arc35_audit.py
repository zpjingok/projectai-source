"""Read-only `<= 2024-12-31` Dual-Track Audit of ZPJ's Two-Stage Post-Arc Entry Mechanism:
`MA35 Reversal Arc Setup (arc.py)` -> `Delayed (10,20,35) S-Curve OR (20,35) Dual-Rail Pullback Entry`
vs `Naked Counter-Trend Arc Direct Entry` vs `No-Arc V-Reversal Early S-Curve/Orbit`.

Strict Compliance (`AGENTS.md` + `docs/AGENT_SAMPLE_EVOLUTION_SOP.md`):
- 100% locked to `<= 2024-12-31` real main contracts (`CONSTITUTIONAL_ALL_15`, zero `au/ag`) + `MT4` (`XAUUSD/OILUSD`).
- `OOT_2025` and `Vault_2026` cartridge consumption = 0.
- Uses ONLY existing canonical base modules (`ma_primitives/arc.py`, `single_ma_s_fsm/v1.py`, `ma2035_orbit_v2.py`).
- Every number in `post_arc35_report.md` is generated directly from `post_arc35_result.json`.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    STATE_O3_POCKET_HOLD,
    precompute_ma2035_orbit_v2_context,
    scan_ma2035_orbit_v2_for_side,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    STATE_S3_PRE_TURN_ARC2,
    STATE_S4_TURN_CONFIRM,
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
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
    MT4_2021_START_UTC,
    MT4_2025_START_UTC,
    OHLCVSeries,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    aggregate_1m_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    get_or_build_cost_spec,
    load_cost_specs,
    load_mt4_sqlite_series,
    load_tq_archive_series,
    slice_ohlc_series_to_close_cutoff,
)
from quant_lib.self_learner.exit_learner import compute_winsorized_top_pct_net_r
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    _tf_to_minutes,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    CachedPoolView,
    load_pre2025_fast_cache,
)


def _eval_series_arc_and_confirm_flags(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray
) -> dict[int, dict[str, np.ndarray]]:
    """Compute strictly causal `MA35` / `MA20` reversal-arc history (`arc.py`), `(10,20,35)` S-curve
    confirmation (`single_ma_s_fsm`), and `(20,35)` dual-rail pullback (`ma2035_orbit_v2`) for `sgn in {+1, -1}`."""
    pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
    sf_ctx = precompute_s_fsm_context(o, h, l, c, periods=(5, 10, 20, 35))
    orb_ctx = precompute_ma2035_orbit_v2_context(
        o, h, l, c, pair=(20, 35), shared_prim_ctx=pctx, shared_sfsm_ctx=sf_ctx
    )

    a20 = scan_ma_arc(pctx, 20, max_age_p=2.0)
    a35 = scan_ma_arc(pctx, 35, max_age_p=2.2)
    sf10 = scan_single_ma_s_fsm(sf_ctx, 10)
    sf20 = scan_single_ma_s_fsm(sf_ctx, 20)

    k10 = ensure_period(pctx, 10)
    k20 = ensure_period(pctx, 20)
    k35 = ensure_period(pctx, 35)
    atr_safe = np.where(np.isfinite(pctx["atr"]) & (pctx["atr"] > 1e-12), pctx["atr"], 1.0)

    out: dict[int, dict[str, np.ndarray]] = {}
    for sgn in (1, -1):
        d = float(sgn)
        bsr35 = a35["bars_since_rev_up" if sgn == 1 else "bars_since_rev_dn"]
        bsr20 = a20["bars_since_rev_up" if sgn == 1 else "bars_since_rev_dn"]
        rev35_now = a35["rev_arc_up" if sgn == 1 else "rev_arc_dn"]
        rev20_now = a20["rev_arc_up" if sgn == 1 else "rev_arc_dn"]

        g10_20 = d * (k10["ma_rel"] - k20["ma_rel"]) / atr_safe
        g20_35 = d * (k20["ma_rel"] - k35["ma_rel"]) / atr_safe
        u10 = d * k10["v_bar"]
        u20 = d * k20["v_bar"]
        u35 = d * k35["v_bar"]

        fan_102035_aligned = (g10_20 > 0.0) & (g20_35 > 0.0) & (u20 > 0.0) & (u35 > -0.02)
        st10 = np.asarray(sf10[sgn]["state"], dtype=np.int32)
        st20 = np.asarray(sf20[sgn]["state"], dtype=np.int32)
        s_turn_10_or_20 = np.isin(st10, [STATE_S3_PRE_TURN_ARC2, STATE_S4_TURN_CONFIRM]) | np.isin(
            st20, [STATE_S3_PRE_TURN_ARC2, STATE_S4_TURN_CONFIRM]
        )

        orb_d = scan_ma2035_orbit_v2_for_side(orb_ctx, sgn)
        orb_active = np.asarray(orb_d["active"], dtype=bool) | np.asarray(orb_d["is_cruise"], dtype=bool)
        orb_state = np.asarray(orb_d["state"], dtype=np.int32)
        # Dual-rail pullback re-entry: 20-35 orbit established AND either in O3 pocket hold or fast MA10 dipped/re-turning on rail
        dual_rail_pullback = orb_active & ((orb_state == STATE_O3_POCKET_HOLD) | (g10_20 <= 0.60)) & (u10 > 0.0)

        # Had recent MA35 reversal bottom/top arc (`0 <= bsr35 <= 77`)
        has_ma35_arc_bg = (bsr35 >= 0) & (bsr35 <= 77)
        # Naked premature arc entry (entering right at counter-trend arc before 10-20-35 fan or 20-35 orbit forms!)
        naked_arc_no_confirm = (rev35_now | rev20_now | ((bsr35 >= 0) & (bsr35 <= 8)) | ((bsr20 >= 0) & (bsr20 <= 6))) & (
            (g10_20 <= 0.0) | (g20_35 <= 0.0)
        )

        out[sgn] = {
            "has_ma35_arc_bg": has_ma35_arc_bg,
            "naked_arc_no_confirm": naked_arc_no_confirm,
            "scurve_102035_confirm": fan_102035_aligned & s_turn_10_or_20,
            "dual_rail_2035_pullback": dual_rail_pullback,
        }
    return out


def _scan_domestic_c01_events(pool: CachedPoolView, archive_root: Path) -> dict[str, np.ndarray]:
    cutoff_ts = _parse_date_wall_end_excl("2024-12-31")
    if cutoff_ts > DESIGN_2025_START_TS:
        raise RuntimeError("cutoff > 2024-12-31")
    n = pool.z_18.shape[0]
    res_flags = {
        "matched": np.zeros(n, dtype=bool),
        "has_ma35_arc_bg": np.zeros(n, dtype=bool),
        "naked_arc_no_confirm": np.zeros(n, dtype=bool),
        "scurve_102035_confirm": np.zeros(n, dtype=bool),
        "dual_rail_2035_pullback": np.zeros(n, dtype=bool),
    }

    by_ct_tf: dict[tuple[str, str], list[int]] = {}
    for r_i in np.flatnonzero(pool.c01_trail3p).tolist():
        cn = pool.contracts[int(pool.contract_idx[r_i])]
        tf = pool.timeframes[int(pool.tf_idx[r_i])]
        by_ct_tf.setdefault((cn, tf), []).append(r_i)

    specs = load_cost_specs()
    timeframes = tuple(pool.timeframes)

    for sym in CONSTITUTIONAL_ALL_15:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        try:
            segs = load_cont_quote_segments(archive_root, sym, start_date="2016-01-01", end_date="2024-12-31")
        except FileNotFoundError:
            continue
        c_sym_root = archive_root / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if not c_sym_root.is_dir():
            continue
        needed_ct = {c for c, _, _ in segs if any((c, tf) in by_ct_tf for tf in timeframes)}
        if not needed_ct:
            continue

        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in timeframes:
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    archive_root, sym, tf, source="auto", allow_2026=False,
                    data_cutoff="2024-12-31 23:59:59", cost_specs=specs,
                    train_start_year=2015, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=700,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        for contract_code, d0, d1 in segs:
            if contract_code not in needed_ct:
                continue
            if not any((contract_code, tf) in by_ct_tf for tf in timeframes):
                continue
            cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
            if cdir is None:
                continue
            seg_start_ts = _parse_date_wall_start(d0)
            seg_end_ts = min(_parse_date_wall_end_excl(d1), cutoff_ts)
            if seg_end_ts <= seg_start_ts:
                continue

            df_1m: pd.DataFrame | None = None
            if any((contract_code, tf) in by_ct_tf and tf in SESSION_BAR_TFS for tf in timeframes):
                f_1m = cdir / "1m.parquet"
                if f_1m.is_file():
                    try:
                        tmp1 = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                        if not tmp1.empty:
                            df_1m = tmp1
                    except Exception:
                        df_1m = None

            for tf in timeframes:
                rows = by_ct_tf.get((contract_code, tf))
                if not rows:
                    continue
                tf_min = _tf_to_minutes(tf)
                o_ts = c_ts = o = h = l = c = None
                if tf in SESSION_BAR_TFS and df_1m is not None:
                    agg = aggregate_1m_df_to_session_bars(df_1m, tf_min)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        o = agg["open"].to_numpy(dtype=np.float64)
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
                if o_ts is None:
                    try:
                        o_ts, c_ts, o, h, l, c, _ = _load_contract_bar_arrays(cdir, tf, sym)
                    except (FileNotFoundError, ValueError):
                        continue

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
                fl_map = _eval_series_arc_and_confirm_flags(ser_c.open, ser_c.high, ser_c.low, ser_c.close)

                for r_i in rows:
                    if res_flags["matched"][r_i]:
                        continue
                    t_open = int(pool.open_ts[r_i])
                    pos = int(np.searchsorted(ser_c.open_ts, t_open, side="left"))
                    if pos < ser_c.open_ts.size and int(ser_c.open_ts[pos]) == t_open:
                        if seg_start_ts <= t_open and int(ser_c.close_ts[pos]) <= seg_end_ts:
                            sgn_i = int(pool.sgn[r_i])
                            d_s = fl_map[sgn_i]
                            res_flags["matched"][r_i] = True
                            for fk in ("has_ma35_arc_bg", "naked_arc_no_confirm", "scurve_102035_confirm", "dual_rail_2035_pullback"):
                                res_flags[fk][r_i] = bool(d_s[fk][pos])
    return res_flags


def _scan_mt4_c01_events(pool: CachedPoolView, mt4_sqlite: Path) -> dict[str, np.ndarray]:
    end_utc = MT4_2025_START_UTC
    n = pool.z_18.shape[0]
    res_flags = {
        "matched": np.zeros(n, dtype=bool),
        "has_ma35_arc_bg": np.zeros(n, dtype=bool),
        "naked_arc_no_confirm": np.zeros(n, dtype=bool),
        "scurve_102035_confirm": np.zeros(n, dtype=bool),
        "dual_rail_2035_pullback": np.zeros(n, dtype=bool),
    }
    for s_idx, sym in enumerate(pool.symbols):
        for t_idx, tf in enumerate(pool.timeframes):
            rows = np.flatnonzero(pool.c01_trail3p & (pool.sym_idx == s_idx) & (pool.tf_idx == t_idx)).tolist()
            if not rows:
                continue
            try:
                ser = load_mt4_sqlite_series(
                    mt4_sqlite, sym, tf, eval_start_ts=MT4_2021_START_UTC, eval_end_ts=end_utc, warmup_bars=600
                )
            except DataBoundaryViolation:
                continue
            fl_map = _eval_series_arc_and_confirm_flags(ser.open, ser.high, ser.low, ser.close)
            for r_i in rows:
                t_open = int(pool.open_ts[r_i])
                pos = int(np.searchsorted(ser.open_ts, t_open, side="left"))
                if pos < ser.open_ts.size and int(ser.open_ts[pos]) == t_open:
                    sgn_i = int(pool.sgn[r_i])
                    d_s = fl_map[sgn_i]
                    res_flags["matched"][r_i] = True
                    for fk in ("has_ma35_arc_bg", "naked_arc_no_confirm", "scurve_102035_confirm", "dual_rail_2035_pullback"):
                        res_flags[fk][r_i] = bool(d_s[fk][pos])
    return res_flags


def _stat_arm(pool: CachedPoolView, mask: np.ndarray, *, split_exit: bool = False) -> dict[str, Any]:
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return {"n": 0, "mean_1t_r": 0.0, "mean_2t_r": 0.0, "net_1t_r": 0.0, "net_2t_r": 0.0, "win95_2t_r": 0.0, "fat3r_pct": 0.0, "fast_stop_pct": 0.0}
    # 12h independent-event dedup by (symbol, sgn)
    order = idx[np.argsort(pool.entry_ts[idx], kind="mergesort")]
    last_ts: dict[tuple[int, int], int] = {}
    keep: list[int] = []
    for i in order.tolist():
        key = (int(pool.sym_idx[i]), int(pool.sgn[i]))
        ets = int(pool.entry_ts[i])
        prev = last_ts.get(key)
        if prev is not None and (ets - prev) < 12 * 3600:
            continue
        keep.append(i)
        last_ts[key] = ets
    sel = np.array(keep, dtype=np.int64)

    if split_exit:
        r1 = 0.5 * pool.fixed2r_net_1t[sel].astype(float) + 0.5 * pool.trail3p_net_1t[sel].astype(float)
        r2 = 0.5 * pool.fixed2r_net_2t[sel].astype(float) + 0.5 * pool.trail3p_net_2t[sel].astype(float)
    else:
        r1 = pool.trail3p_net_1t[sel].astype(float)
        r2 = pool.trail3p_net_2t[sel].astype(float)

    w95_2t = float(compute_winsorized_top_pct_net_r(r2, top_pct=0.05, cap_r=1.90))
    by_sym = {}
    for i_k, orig_i in enumerate(sel.tolist()):
        s_name = pool.symbols[int(pool.sym_idx[orig_i])]
        by_sym[s_name] = by_sym.get(s_name, 0.0) + float(r2[i_k])
    s_vals = sorted(by_sym.values(), reverse=True)
    ex_top2 = float(sum(s_vals[2:])) if len(s_vals) > 2 else 0.0
    pos_sym = f"{sum(1 for v in by_sym.values() if v > 0)}/{len(by_sym)}"

    return {
        "n": int(sel.size),
        "mean_1t_r": round(float(np.mean(r1)), 4),
        "mean_2t_r": round(float(np.mean(r2)), 4),
        "net_1t_r": round(float(np.sum(r1)), 2),
        "net_2t_r": round(float(np.sum(r2)), 2),
        "win95_2t_r": round(w95_2t, 2),
        "ex_top2_2t_r": round(ex_top2, 2),
        "pos_symbols_2t": pos_sym,
        "fat3r_pct": round(float(np.mean(pool.hit_3r_before_sl[sel])) * 100.0, 1),
        "fast_stop_pct": round(float(np.mean(pool.instant_stop[sel])) * 100.0, 1),
    }


def main() -> None:
    t0 = time.time()
    out_dir = Path(__file__).resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)

    cache = load_pre2025_fast_cache(
        REPO_ROOT / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz",
        scaler_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/scaler_2016_2024.json",
        pure_bank_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json",
    )
    dom = cache.dom_all15
    mt4 = cache.mt4
    assert mt4 is not None

    dom_fl = _scan_domestic_c01_events(dom, REPO_ROOT / "market-data/tq-pro-archive")
    mt4_fl = _scan_mt4_c01_events(mt4, REPO_ROOT / "market-data/curated/mt4/live-bars/closed_bars.sqlite3")

    def _build_slice_table(pool: CachedPoolView, fl: dict[str, np.ndarray], tf_tuple: Sequence[str], *, split_exit: bool = False) -> dict[str, Any]:
        base = pool.c01_trail3p & fl["matched"] & pool.tf_mask(tf_tuple)
        htf2 = pool.features_18[:, 13]
        pre_river = htf2 < 0.50  # Macro MA120-250 river NOT yet aligned (early reversal wave 1/2!)

        arc_bg = fl["has_ma35_arc_bg"]
        naked_arc = fl["naked_arc_no_confirm"]
        scurve = fl["scurve_102035_confirm"]
        orbit_pb = fl["dual_rail_2035_pullback"]

        return {
            "arm0_naked_counter_arc_direct_entry": _stat_arm(pool, base & pre_river & naked_arc, split_exit=split_exit),
            "arm1_pre_river_ma35_arc_then_102035_scurve": _stat_arm(pool, base & pre_river & arc_bg & scurve, split_exit=split_exit),
            "arm2_pre_river_ma35_arc_then_2035_orbit_pullback": _stat_arm(pool, base & pre_river & arc_bg & orbit_pb, split_exit=split_exit),
            "arm3_pre_river_no_arc_vturn_102035_scurve": _stat_arm(pool, base & pre_river & (~arc_bg) & scurve, split_exit=split_exit),
            "arm4_pre_river_no_arc_vturn_2035_orbit_pullback": _stat_arm(pool, base & pre_river & (~arc_bg) & orbit_pb, split_exit=split_exit),
            "arm5_all_waves_ma35_arc_then_102035_scurve": _stat_arm(pool, base & arc_bg & scurve, split_exit=split_exit),
            "arm6_all_waves_ma35_arc_then_2035_orbit_pullback": _stat_arm(pool, base & arc_bg & orbit_pb, split_exit=split_exit),
        }

    slices = {
        "dom_60m_120m_trail3p": _build_slice_table(dom, dom_fl, ("60m", "120m"), split_exit=False),
        "dom_15m_30m_trail3p": _build_slice_table(dom, dom_fl, ("15m", "30m"), split_exit=False),
        "mt4_60m_240m_split": _build_slice_table(mt4, mt4_fl, ("60m", "240m"), split_exit=True),
        "mt4_30m_240m_split": _build_slice_table(mt4, mt4_fl, ("30m", "60m", "240m"), split_exit=True),
    }

    doc = {
        "schema": "post_ma35_arc_scurve_and_orbit_two_stage_audit_v1",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 3),
        "history_end_date": "2024-12-31",
        "vault_cartridge_consumption": 0,
        "slices": slices,
    }
    (out_dir / "post_arc35_result.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    arm_cn = [
        ("arm0_naked_counter_arc_direct_entry", "错误口径对照：大河未顺时仅靠圆弧裸进（未等S弯/双轨）"),
        ("arm1_pre_river_ma35_arc_then_102035_scurve", "**两段式A（早段逆大河）：MA35圆弧后 → 10-20-35 S弯入场**"),
        ("arm3_pre_river_no_arc_vturn_102035_scurve", "反面无圆弧对照（早段逆大河）：无MA35圆弧(V反硬折) → 10-20-35 S弯"),
        ("arm2_pre_river_ma35_arc_then_2035_orbit_pullback", "**两段式B（早段逆大河）：MA35圆弧后 → 20-35 双轨回踩入场**"),
        ("arm4_pre_river_no_arc_vturn_2035_orbit_pullback", "反面无圆弧对照（早段逆大河）：无MA35圆弧(V反硬折) → 20-35 双轨回踩"),
        ("arm5_all_waves_ma35_arc_then_102035_scurve", "全阶段汇总：MA35圆弧后 → 10-20-35 S弯入场"),
        ("arm6_all_waves_ma35_arc_then_2035_orbit_pullback", "全阶段汇总：MA35圆弧后 → 20-35 双轨回踩入场"),
    ]

    lines = [
        "# 「前置 MA35 圆弧筑底 → 后置 10-20-35 S 弯 / 20-35 双轨回踩」两段式入场 vs 裸抄圆弧 2024 年前双轨实证报告",
        "",
        f"> **生成时间**：`{doc['generated_at']}`｜**耗时**：`{doc['elapsed_seconds']}s`｜"
        f"**历史截点**：`<= 2024-12-31`｜**2025/2026 弹匣消耗**：`0`",
        "",
    ]
    for sl_key, sl_title in (
        ("dom_60m_120m_trail3p", "1. 国内十五标准品种 `60m + 120m`（真实主力合约 · 次棒开盘 · 3p宽吊灯）"),
        ("dom_15m_30m_trail3p", "2. 国内十五标准品种 `15m + 30m`（真实主力合约 · 次棒开盘 · 3p宽吊灯）"),
        ("mt4_60m_240m_split", "3. 外盘金油 `60m + 240m`（半仓2R + 半仓宽吊灯）"),
        ("mt4_30m_240m_split", "4. 外盘金油 `30m ~ 240m`（半仓2R + 半仓宽吊灯）"),
    ):
        lines.extend(
            [
                f"## {sl_title}",
                "| 入场条件组（12h + C-01 独立事件去重） | 笔数 | 1跳均值 (总净R) | 2跳均值 (总净R) | 95%缩尾2跳总R | 去前二品种2跳R (正品种) | 肥尾率(>=3R) | 速死率 |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        tb = slices[sl_key]
        for ak, albl in arm_cn:
            st = tb[ak]
            lines.append(
                f"| {albl} | `{st['n']}` | `{st['mean_1t_r']:+.4f}R` (`{st['net_1t_r']:+.1f}R`) "
                f"| **`{st['mean_2t_r']:+.4f}R`** (`{st['net_2t_r']:+.1f}R`) | `{st['win95_2t_r']:+.1f}R` "
                f"| `{st['ex_top2_2t_r']:+.1f}R` (`{st['pos_symbols_2t']}`) | `{st['fat3r_pct']:.1f}%` | `{st['fast_stop_pct']:.1f}%` |"
            )
        lines.append("")

    md_p = out_dir / "post_arc35_report.md"
    md_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[POST-ARC35 AUDIT DONE] elapsed={doc['elapsed_seconds']}s -> {md_p}", flush=True)


if __name__ == "__main__":
    main()
