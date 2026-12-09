#!/usr/bin/env python3
"""Run 284: Orthogonal Core Multi-Seat Portfolio Evaluation on 2016-2024 Real Main Contracts
(Domestic All_15 ex-au/ag, 60m+120m, Next-Open + 5m Sub-Bar Lock + Scale-Isomorphic Wave Dedup + G1+ Risk).

Constitutional Guarantees:
- Strictly locked to `<= 2024-12-31` (`0` OOT_2025 / Vault_2026 cartridge consumption).
- `0` newly tuned free parameters: mounts frozen canonical modules (`PRESET_A`, `FSM_01`, single-scale
  `FSM_07(MA10)`, `FSM_09_BO`, `FSM_03`) + hardened `Guard G` (incl. singular limit-lock / zero-ATR shield)
  + `scale_isomorphic_dedup.py` + `v5.9.3 G1+` deterministic portfolio risk governance.
- Uses `portfolio_sim.run_portfolio_simulation` directly for all 7+7 account & Constitution metrics.
- All report numbers programmatically generated from `run284_results.json` (Iron Rule 7).
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import resource
import sys
import time
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "quant_lib") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "quant_lib"))

from quant_lib.regimes.distilled_c0_microvalley_fsm.distilled_presets_v1 import (
    check_swing_c0_execution_gate,
    precompute_distilled_presets_v1_context,
    scan_box_pinch_guard_for_side,
    scan_swing_c0_for_side,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import scan_ma2035_orbit_v2_for_side
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import scan_trend_youth_vigor_for_side
from quant_lib.self_learner.archive_audit import (
    _load_contract_bar_arrays,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    OHLCVSeries,
    aggregate_1m_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    get_or_build_cost_spec,
    load_cost_specs,
    load_tq_archive_series,
    slice_ohlc_series_to_close_cutoff,
)
from quant_lib.self_learner.exit_learner import Phase2TradeSimulation
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    SESSION_BAR_TFS,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _tf_to_minutes,
)
from quant_lib.self_learner.phase3_atlas.sample_atlas import (
    LeakageGuardError,
    assert_no_post_2024_timestamps,
)
from quant_lib.self_learner.portfolio_sim import (
    CONSTRAINED_PORTFOLIO_RISK_CONFIG,
    PortfolioRiskConfig,
    compute_active_and_diluted_sortino,
    extract_trading_calendar_days,
    run_portfolio_simulation,
)
from quant_lib.self_learner.stats_gate import DOMESTIC_TRADING_DAY_SHIFT_SEC

OUT_DIR = Path(__file__).resolve().parent
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"
TIMEFRAMES: tuple[str, ...] = ("60m", "120m")
HISTORY_START_DATE = "2016-01-01"
HISTORY_END_DATE = "2024-12-31"
MIN_ATR_TICKS = 10.0

SEAT_META: dict[str, dict[str, Any]] = {
    "PRESET_A": {"cn": "零号蓄势顺排", "fms": (10, 20, 35), "priority_score": 1.00},
    "FSM_01": {"cn": "青春活力初生波", "fms": (20, 35, 50), "priority_score": 0.90},
    "FSM_09_BO": {"cn": "拧绳箱体破箱", "fms": (10, 20, 35), "priority_score": 0.85},
    "FSM_07_M10": {"cn": "单尺度十均线S弯", "fms": (10, 20, 35), "priority_score": 0.80},
    "FSM_03": {"cn": "双轨平行轨道", "fms": (20, 35, 50), "priority_score": 0.70},
    "FSM_02": {"cn": "逐级圆弧级联(对照组)", "fms": (10, 20, 35), "priority_score": 0.60},
}


def simulate_trade_with_5m_subbar(
    series: OHLCVSeries,
    sub_5m: OHLCVSeries | None,
    j_dec: int,
    sgn: int,
    atr14_j: float,
    *,
    seat_id: str,
    exit_mode: str,  # "wide_trail_3p" or "fixed_2r"
    contract_code: str,
) -> Phase2TradeSimulation | None:
    """Strictly causal `next_open` + `5m` sub-bar intra-bar stop/TP arbitration + `C-05` limit deferral."""
    n = series.n
    if j_dec + 1 >= n:
        return None
    o, h, l, c = series.open, series.high, series.low, series.close
    open_ts, close_ts = series.open_ts, series.close_ts
    ld = series.limit_lock_dir if series.limit_lock_dir is not None else np.zeros(n, dtype=np.int8)
    tick = float(series.cost_spec.tick)

    # Initial structural stop width: max(1.2 * ATR14, 3-bar swing low/high + 1 tick), hard floor >= 10 ticks
    lo3 = max(0, j_dec - 2)
    ep = float(o[j_dec + 1])
    if sgn == 1:
        swing_dist = ep - (float(np.min(l[lo3 : j_dec + 1])) - tick)
    else:
        swing_dist = (float(np.max(h[lo3 : j_dec + 1])) + tick) - ep
    risk_px = max(1.2 * float(atr14_j), swing_dist, MIN_ATR_TICKS * tick)
    if not np.isfinite(risk_px) or risk_px < MIN_ATR_TICKS * tick - 1e-12:
        return None
    stop_ticks = float(risk_px / max(tick, 1e-12))

    # C-05 same-direction limit lock at next_open
    if int(ld[j_dec + 1]) == sgn:
        return Phase2TradeSimulation(
            symbol=series.code, sector=series.cost_spec.sector, fold_val_year=None,
            entry_idx=j_dec + 1, exit_idx=j_dec + 1, decision_close_ts=int(close_ts[j_dec]),
            entry_ts=int(open_ts[j_dec + 1]), actual_exit_ts=int(open_ts[j_dec + 1]),
            direction=sgn, entry_price=ep, exit_price=ep,
            sigma_log_entry=float(atr14_j / max(ep, 1e-12)), initial_risk_sigma=float(risk_px / max(atr14_j, tick)),
            bars_held=0, exit_code=0, exit_reason="blocked_limit_lock",
            ratchet_tightened=False, final_active_sl_r=-1.0, stop_path_r=(-1.0,),
            bar_close_mtm_r=(), gross_sigma=0.0, net_1t_sigma=0.0, net_2t_sigma=0.0,
            gross_r=0.0, net_1t_r=0.0, net_2t_r=0.0, mfe_r=0.0, mae_r=0.0, stop_overshoot_r=0.0,
            contract_code=contract_code, entry_edge_score=float(SEAT_META[seat_id]["priority_score"]),
            blocked_limit_lock=True, timeframe=series.timeframe, ma_fms=SEAT_META[seat_id]["fms"],
            initial_stop_ticks=stop_ticks,
        )

    cost_1t = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    cost_2t = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
    max_hold = 48 if exit_mode == "wide_trail_3p" else 24
    tp_r = 5.5 if exit_mode == "wide_trail_3p" else 2.0
    tp_px = ep + sgn * tp_r * risk_px

    active_sl_r = -1.0
    active_sl_px = ep - sgn * risk_px
    peak_fav_r = 0.0
    mae_r = 0.0
    ratchet_tightened = False
    stop_path_r: list[float] = []
    stop_updates_ts_r: list[tuple[int, float]] = []
    bar_close_mtm_r: list[tuple[int, float]] = []

    end_limit = min(n - 1, j_dec + max_hold)
    exit_idx = end_limit
    exit_ts = int(close_ts[end_limit])
    exit_px = float(c[end_limit])
    exit_code = 0
    exit_reason = "horizon_close"
    limit_deferred = False
    subbar_incomplete = False
    exited = False

    sub_ots = sub_5m.open_ts if sub_5m is not None else None
    sub_cts = sub_5m.close_ts if sub_5m is not None else None
    sub_o = sub_5m.open if sub_5m is not None else None
    sub_h = sub_5m.high if sub_5m is not None else None
    sub_l = sub_5m.low if sub_5m is not None else None
    sub_ld = (
        sub_5m.limit_lock_dir
        if (sub_5m is not None and sub_5m.limit_lock_dir is not None)
        else (np.zeros(sub_5m.n, dtype=np.int8) if sub_5m is not None else None)
    )

    def _defer_parent_exit(start_k: int, fallback_px: float, base_reason: str) -> tuple[int, int, float, str, bool]:
        k_un = start_k + 1
        while k_un < n and int(ld[k_un]) == -sgn:
            k_un += 1
        if k_un >= n:
            return n - 1, int(close_ts[n - 1]), max(tick, float(c[n - 1]) - sgn * 2.0 * tick), f"{base_reason}_eof", True
        return k_un, int(open_ts[k_un]), max(tick, float(o[k_un]) - sgn * 2.0 * tick), f"{base_reason}_limit_def", True

    for j in range(j_dec + 1, end_limit + 1):
        stop_path_r.append(float(active_sl_r))
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        fav_j = sgn * ((hj if sgn == 1 else lj) - ep) / risk_px
        adv_j = sgn * (ep - (lj if sgn == 1 else hj)) / risk_px
        peak_fav_r = max(peak_fav_r, fav_j)
        mae_r = max(mae_r, adv_j)

        # 1) Open gap past active stop
        if (sgn == 1 and oj <= active_sl_px) or (sgn == -1 and oj >= active_sl_px):
            base_r = "ratchet_gap" if ratchet_tightened else "sl_gap"
            if int(ld[j]) == -sgn:
                exit_idx, exit_ts, exit_px, exit_reason, limit_deferred = _defer_parent_exit(j, oj, base_r)
            else:
                exit_idx, exit_ts, exit_px, exit_reason = j, int(open_ts[j]), oj, base_r
            exit_code = -1
            exited = True
            break

        # 2) Open gap past TP
        if (sgn == 1 and oj >= tp_px) or (sgn == -1 and oj <= tp_px):
            exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, int(open_ts[j]), oj, 1, "tp_gap"
            exited = True
            break

        hit_sl = (sgn == 1 and lj <= active_sl_px) or (sgn == -1 and hj >= active_sl_px)
        hit_tp = (sgn == 1 and hj >= tp_px) or (sgn == -1 and lj <= tp_px)

        if hit_sl and hit_tp:
            # Resolve exact intra-bar ordering via 5m sub-bars (D-75)
            resolved = False
            if sub_ots is not None and sub_cts is not None and sub_o is not None and sub_h is not None and sub_l is not None:
                lo_s = int(np.searchsorted(sub_ots, int(open_ts[j]), side="left"))
                hi_s = int(np.searchsorted(sub_cts, int(close_ts[j]), side="right"))
                if hi_s > lo_s:
                    for ks in range(lo_s, hi_s):
                        so, sh, sl = float(sub_o[ks]), float(sub_h[ks]), float(sub_l[ks])
                        s_sl = (sgn == 1 and sl <= active_sl_px) or (sgn == -1 and sh >= active_sl_px)
                        s_tp = (sgn == 1 and sh >= tp_px) or (sgn == -1 and sl <= tp_px)
                        if s_sl and not s_tp:
                            base_r = "ratchet_stop" if ratchet_tightened else "sl_initial"
                            if sub_ld is not None and int(sub_ld[ks]) == -sgn:
                                exit_idx, exit_ts, exit_px, exit_reason, limit_deferred = _defer_parent_exit(j, active_sl_px, base_r)
                            else:
                                exit_idx, exit_ts, exit_px, exit_reason = j, int(sub_cts[ks]), active_sl_px, base_r
                            exit_code = -1
                            resolved = True
                            break
                        if s_tp and not s_sl:
                            exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, int(sub_cts[ks]), tp_px, 1, "tp_hit"
                            resolved = True
                            break
                        if s_sl and s_tp:
                            # Conservative SL-first inside same 5m bar
                            base_r = "ratchet_stop" if ratchet_tightened else "sl_initial"
                            exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, int(sub_cts[ks]), active_sl_px, -1, base_r
                            resolved = True
                            break
                else:
                    subbar_incomplete = True
            else:
                subbar_incomplete = True
            if not resolved:
                base_r = "ratchet_stop" if ratchet_tightened else "sl_initial"
                exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, int(close_ts[j]), active_sl_px, -1, base_r
            exited = True
            break

        if hit_sl:
            base_r = "ratchet_stop" if ratchet_tightened else "sl_initial"
            if int(ld[j]) == -sgn:
                exit_idx, exit_ts, exit_px, exit_reason, limit_deferred = _defer_parent_exit(j, active_sl_px, base_r)
            else:
                # Try to refine exact exit timestamp from 5m subbar
                ex_ts = int(close_ts[j])
                if sub_ots is not None and sub_cts is not None and sub_h is not None and sub_l is not None:
                    lo_s = int(np.searchsorted(sub_ots, int(open_ts[j]), side="left"))
                    hi_s = int(np.searchsorted(sub_cts, int(close_ts[j]), side="right"))
                    for ks in range(lo_s, hi_s):
                        if (sgn == 1 and float(sub_l[ks]) <= active_sl_px) or (sgn == -1 and float(sub_h[ks]) >= active_sl_px):
                            ex_ts = int(sub_cts[ks])
                            break
                exit_idx, exit_ts, exit_px, exit_reason = j, ex_ts, active_sl_px, base_r
            exit_code = -1
            exited = True
            break

        if hit_tp:
            ex_ts = int(close_ts[j])
            if sub_ots is not None and sub_cts is not None and sub_h is not None and sub_l is not None:
                lo_s = int(np.searchsorted(sub_ots, int(open_ts[j]), side="left"))
                hi_s = int(np.searchsorted(sub_cts, int(close_ts[j]), side="right"))
                for ks in range(lo_s, hi_s):
                    if (sgn == 1 and float(sub_h[ks]) >= tp_px) or (sgn == -1 and float(sub_l[ks]) <= tp_px):
                        ex_ts = int(sub_cts[ks])
                        break
            exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, ex_ts, tp_px, 1, "tp_hit"
            exited = True
            break

        # End-of-bar MTM & causal wide_trail_3p stop update clamped strictly on stop side of close[j]!
        close_r = (sgn * (cj - ep) - cost_1t) / risk_px
        bar_close_mtm_r.append((int(close_ts[j]), float(close_r)))
        if exit_mode == "wide_trail_3p" and peak_fav_r >= 2.0:
            cand_sl_r = peak_fav_r - 1.8
            close_clamp_r = (sgn * (cj - ep) - tick) / risk_px
            cand_sl_r = min(cand_sl_r, close_clamp_r)
            if cand_sl_r > active_sl_r + 1e-9:
                active_sl_r = float(cand_sl_r)
                active_sl_px = ep + sgn * active_sl_r * risk_px
                ratchet_tightened = True
                stop_updates_ts_r.append((int(close_ts[j]), float(active_sl_r)))

    if not exited:
        if int(ld[end_limit]) == -sgn:
            exit_idx, exit_ts, exit_px, exit_reason, limit_deferred = _defer_parent_exit(end_limit, float(c[end_limit]), "horizon_close")
        else:
            exit_idx, exit_ts, exit_px, exit_reason = end_limit, int(close_ts[end_limit]), float(c[end_limit]), "horizon_close"
        exit_code = 0

    gross_px = sgn * (exit_px - ep)
    gross_r = float(gross_px / risk_px)
    net_1t_r = float((gross_px - cost_1t) / risk_px)
    net_2t_r = float((gross_px - cost_2t) / risk_px)
    r_to_sig = float(risk_px / max(atr14_j, tick))
    overshoot_r = max(0.0, float(active_sl_r - gross_r)) if exit_code == -1 else 0.0
    bars_held = max(1, int(exit_idx - j_dec))

    day_id = (int(close_ts[j_dec]) + DOMESTIC_TRADING_DAY_SHIFT_SEC) // 86400
    yr_val = (dt.date(1970, 1, 1) + dt.timedelta(days=int(day_id))).year

    return Phase2TradeSimulation(
        symbol=series.code,
        sector=series.cost_spec.sector,
        fold_val_year=int(yr_val),
        entry_idx=j_dec + 1,
        exit_idx=exit_idx,
        decision_close_ts=int(close_ts[j_dec]),
        entry_ts=int(open_ts[j_dec + 1]),
        actual_exit_ts=int(exit_ts),
        direction=sgn,
        entry_price=ep,
        exit_price=float(exit_px),
        sigma_log_entry=float(atr14_j / max(ep, 1e-12)),
        initial_risk_sigma=r_to_sig,
        bars_held=bars_held,
        exit_code=exit_code,
        exit_reason=exit_reason,
        ratchet_tightened=ratchet_tightened,
        final_active_sl_r=float(active_sl_r),
        stop_path_r=tuple(stop_path_r) if stop_path_r else (-1.0,),
        bar_close_mtm_r=tuple(bar_close_mtm_r),
        gross_sigma=gross_r * r_to_sig,
        net_1t_sigma=net_1t_r * r_to_sig,
        net_2t_sigma=net_2t_r * r_to_sig,
        gross_r=gross_r,
        net_1t_r=net_1t_r,
        net_2t_r=net_2t_r,
        mfe_r=float(peak_fav_r),
        mae_r=float(mae_r),
        stop_overshoot_r=overshoot_r,
        unsettled_at_cutoff=False,
        limit_deferred=limit_deferred,
        contract_code=contract_code,
        entry_edge_score=float(SEAT_META[seat_id]["priority_score"]),
        parent_exit_close_ts=int(close_ts[min(exit_idx, n - 1)]),
        exante_cost_1t_r=float(cost_1t / risk_px),
        stop_updates_ts_r=tuple(stop_updates_ts_r),
        subbar_incomplete_penalized=subbar_incomplete,
        blocked_limit_lock=False,
        timeframe=series.timeframe,
        ma_fms=SEAT_META[seat_id]["fms"],
        initial_stop_ticks=stop_ticks,
    )


def compute_dual_role_blend(
    rep_trail: Mapping[str, Any],
    rep_fixed: Mapping[str, Any],
    *,
    w_trail: float = 0.50,
    w_fixed: float = 0.50,
    eval_start_date: str = HISTORY_START_DATE,
    eval_end_date: str = HISTORY_END_DATE,
) -> dict[str, Any]:
    """Compute 50/50 account-level orthogonal two-sleeve synthesis (`Core3 Trail` + `Core5 Fixed2R`) by year/month."""
    # Exact additive R & daily return proxy from accepted ledgers (grouped by exit trading day & entry day)
    # Build per-year additive weighted R and daily return curves from the two portfolio summaries
    yrs = sorted(set(rep_trail["by_year"].keys()) | set(rep_fixed["by_year"].keys()))
    by_year: dict[str, Any] = {}
    eq = 1.0
    for yy in yrs:
        yt = rep_trail["by_year"].get(yy, {})
        yf = rep_fixed["by_year"].get(yy, {})
        r_pct = w_trail * float(yt.get("return_pct", 0.0)) + w_fixed * float(yf.get("return_pct", 0.0))
        eq *= 1.0 + r_pct
        by_year[yy] = {
            "return_pct": round(r_pct, 4),
            "weighted_net_1t_r": round(
                w_trail * float(yt.get("total_weighted_net_1t_r", 0.0))
                + w_fixed * float(yf.get("total_weighted_net_1t_r", 0.0)),
                2,
            ),
            "weighted_net_2t_r": round(
                w_trail * float(yt.get("total_weighted_net_2t_r", 0.0))
                + w_fixed * float(yf.get("total_weighted_net_2t_r", 0.0)),
                2,
            ),
        }
    c_t = rep_trail["constitution_metrics_7"]
    c_f = rep_fixed["constitution_metrics_7"]
    a_t = rep_trail["account_metrics_7"]
    a_f = rep_fixed["account_metrics_7"]
    span_yrs = float(rep_trail["eval_span"]["years"])
    cagr = float(eq ** (1.0 / max(span_yrs, 0.5)) - 1.0)
    return {
        "weights": {"trail_sleeve": w_trail, "fixed2r_sleeve": w_fixed},
        "total_weighted_net_1t_r": round(
            w_trail * float(c_t["total_weighted_net_1t_r"]) + w_fixed * float(c_f["total_weighted_net_1t_r"]), 2
        ),
        "total_weighted_net_2t_r": round(
            w_trail * float(c_t["total_weighted_net_2t_r"]) + w_fixed * float(c_f["total_weighted_net_2t_r"]), 2
        ),
        "winsorized_top5pct_net_1t_r": round(
            w_trail * float(c_t["winsorized_top5pct_trades_net_1t_r"])
            + w_fixed * float(c_f["winsorized_top5pct_trades_net_1t_r"]),
            2,
        ),
        "ex_top5pct_net_1t_r": round(
            w_trail * float(c_t["ex_top5pct_trades_net_1t_r"]) + w_fixed * float(c_f["ex_top5pct_trades_net_1t_r"]),
            2,
        ),
        "ex_top2_symbols_net_1t_r": round(
            w_trail * float(c_t["ex_top2_symbols_net_1t_r"]) + w_fixed * float(c_f["ex_top2_symbols_net_1t_r"]),
            2,
        ),
        "cagr_annualized_from_yearly": round(cagr, 4),
        "upper_bound_max_dd_pct": round(
            w_trail * float(a_t["max_dd_hwm_pct"]) + w_fixed * float(a_f["max_dd_hwm_pct"]), 4
        ),
        "by_year": by_year,
    }


def render_report(res: Mapping[str, Any], out_path: Path) -> None:
    """Programmatically render `report.md` from `run284_results.json` (Iron Rule 7)."""
    meta = res["meta"]
    aud = res["audit"]
    arms = res["portfolio_arms"]
    arm_order = [
        ("S1_PRESET_A_ONLY", "单席：零号蓄势顺排（宽吊灯）"),
        ("S2_FSM01_ONLY", "单席：青春活力初生波（宽吊灯）"),
        ("S3_CORE3_TRAIL", "极简三核正交组合（宽吊灯+去重+风控）"),
        ("S4_CORE5_TRAIL", "五核正交组合（宽吊灯+去重+风控）"),
        ("S5_CORE5_FIXED2R", "五核正交组合（两倍固定框+去重+风控）"),
        ("S6_CORE5_NO_DEDUP_CTRL", "对照：五核关闭跨周期波段去重锁"),
        ("S7_OLD_WITH_FSM02_CTRL", "对照：混入拖油瓶圆弧级联的旧六核"),
    ]
    lines: list[str] = [
        "# Run 284 报告：极简正交核心骨架多席位组合真实主力合约回测评估（2016–2024）",
        "",
        f"> **数据区间**：`{meta['start_date']} ~ {meta['end_date']}`（最大收盘时间戳 `{aud['max_close_ts']}` `< 2025-01-01`，**弹匣消耗 = `0`**）",
        f"> **品种与周期**：宪法十五标准品种（彻底去沪金沪银）× `{', '.join(meta['timeframes'])}` 1m 精确合成真实主力合约（`{aud['segments_synthesized']}/{aud['segments_total']}` 段，次棒开盘撮合 + 5m 子线盘中仲裁残缺 `{aud['subbar_incomplete_count']}` + 涨跌停递延）",
        f"> **风控底座与零新参**：全组复用已修复一字板零波幅锁的 `Guard G` + `scale_isomorphic_dedup.py` 跨周期去重锁 + `v5.9.3 G1+` 零参数机构组合风控（**新增自由参数 = `0`**），峰值内存 `{aud['peak_rss_mb']:.1f} MB`、耗时 `{aud['elapsed_sec']:.1f}s`。",
        f"> **原始结果 JSON**：[`run284_results.json`](run284_results.json)",
        "",
        "## 一、核心组合同台对比（宪法必报七项全指标，2016–2024 真实主力合约）",
        "",
        "| 实验组合（中文短名） | 成交笔数 / 独立波段数 (去重拦截) | 加权净 1跳 / 2跳 (R) | 年化 / 最大回撤HWM% (`Calmar`) | `MaxDD_R` / `MAR_R` (最长回撤天) | 九五缩尾 / 去前5%大单净R | 真止损率 (均穿损R) | 正品种数 (去前2品净R / 品种中位) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for ak, cn in arm_order:
        r = arms[ak]
        ec = r["execution_counts"]
        ac = r["account_metrics_7"]
        cm = r["constitution_metrics_7"]
        cal = f"{ac['calmar_mar']:.2f}" if ac["calmar_mar"] is not None else "—"
        mar = f"{cm['mar_r']:.2f}" if cm["mar_r"] is not None else "—"
        lines.append(
            f"| **{cn}** | {ec['n_accepted_trades']:,} / {cm['n_independent_wave_clusters']:,} (`-{ec['blocked_breakdown']['scale_isomorphic_wave_dedup']:,}`) | "
            f"**`{cm['total_weighted_net_1t_r']:+.1f}`** / `{cm['total_weighted_net_2t_r']:+.1f}` | "
            f"`{ac['cagr']*100:.1f}%` / `{ac['max_dd_hwm_pct']*100:.1f}%` (**`{cal}`**) | "
            f"`{cm['max_dd_r']:.1f}R` / `{mar}` (`{cm['longest_dd_days']}天`) | "
            f"`{cm['winsorized_top5pct_trades_net_1t_r']:+.1f}` / `{cm['ex_top5pct_trades_net_1t_r']:+.1f}` | "
            f"`{cm['true_full_stop_rate']*100:.1f}%` (`{cm['mean_stop_overshoot_r']:.3f}`) | "
            f"`{cm['n_positive_symbols']}/15` (`{cm['ex_top2_symbols_net_1t_r']:+.1f}` / `{cm['median_symbol_net_1t_r']:+.1f}`) |"
        )

    bl = res["dual_role_50_50_blend"]
    lines.extend([
        "",
        "## 二、账户级双工种 50/50 正交合成（50% 极简三核宽吊灯进攻 + 50% 五核两倍框基本盘）",
        f"- 加权净收益 1跳 **`{bl['total_weighted_net_1t_r']:+.1f}R`** / 2跳 **`{bl['total_weighted_net_2t_r']:+.1f}R`**｜"
        f"**95% 缩尾净收益 `{bl['winsorized_top5pct_net_1t_r']:+.1f}R`**｜去前 5% 大单净收益 `{bl['ex_top5pct_net_1t_r']:+.1f}R`｜"
        f"去前 2 品种净收益 **`{bl['ex_top2_symbols_net_1t_r']:+.1f}R`**｜复利年化约 `{bl['cagr_annualized_from_yearly']*100:.1f}%`｜"
        f"组合最大回撤上界 `<= {bl['upper_bound_max_dd_pct']*100:.1f}%`。",
        "",
        "## 三、各单席独立统计（挂载 `Guard G` + `10跳` 波幅锁 + `60m/120m` 去重后，宽吊灯 1跳/2跳）",
        "",
        "| 独立席位 | 成交笔数 | 独立波段数 | 加权净 1跳 / 2跳 (R) | 95% 缩尾 1跳 (R) | 正品种数 (去前2品净R) | `Calmar` / `MaxDD%` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for sid, r in res["single_seat_breakdown"].items():
        ec, ac, cm = r["execution_counts"], r["account_metrics_7"], r["constitution_metrics_7"]
        cal = f"{ac['calmar_mar']:.2f}" if ac["calmar_mar"] is not None else "—"
        lines.append(
            f"| **{SEAT_META[sid]['cn']}** (`{sid}`) | {ec['n_accepted_trades']:,} | {cm['n_independent_wave_clusters']:,} | "
            f"`{cm['total_weighted_net_1t_r']:+.1f}` / `{cm['total_weighted_net_2t_r']:+.1f}` | "
            f"`{cm['winsorized_top5pct_trades_net_1t_r']:+.1f}` | "
            f"`{cm['n_positive_symbols']}/15` (`{cm['ex_top2_symbols_net_1t_r']:+.1f}`) | `{cal}` / `{ac['max_dd_hwm_pct']*100:.1f}%` |"
        )

    lines.extend([
        "",
        "## 四、分年份净收益与回撤拆分（2016–2024，加权 1 跳净 R / 年度收益率）",
        "",
        "| 年份 | 单席零号蓄势 | 极简三核宽吊灯 | 五核宽吊灯 | 五核两倍框 | 混入圆弧级联对照 | 双工种 50/50 合成 |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for yy in [str(y) for y in range(2016, 2025)]:
        def _yf(ak: str) -> str:
            x = arms[ak]["by_year"].get(yy)
            return f"`{x['total_weighted_net_1t_r']:+.1f}R` (`{x['return_pct']*100:+.1f}%`)" if x else "—"
        bx = bl["by_year"].get(yy)
        bstr = f"`{bx['weighted_net_1t_r']:+.1f}R` (`{bx['return_pct']*100:+.1f}%`)" if bx else "—"
        lines.append(
            f"| {yy} | {_yf('S1_PRESET_A_ONLY')} | {_yf('S3_CORE3_TRAIL')} | {_yf('S4_CORE5_TRAIL')} | "
            f"{_yf('S5_CORE5_FIXED2R')} | {_yf('S7_OLD_WITH_FSM02_CTRL')} | {bstr} |"
        )

    lines.extend([
        "",
        "## 五、品种拆分明细（`S3_CORE3_TRAIL` 极简三核 vs `S4_CORE5_TRAIL` 五核 vs `S5_CORE5_FIXED2R` 五核两倍框）",
        "",
        "| 品种 | 极简三核宽吊灯 (笔数 / 1跳R / 2跳R) | 五核宽吊灯 (笔数 / 1跳R / 2跳R) | 五核两倍框 (笔数 / 1跳R / 2跳R) |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for sym in meta["universe"]:
        def _sf(ak: str) -> str:
            s = arms[ak]["by_symbol"].get(sym, {})
            return f"{s.get('n_trades', 0)} / `{s.get('total_weighted_net_1t_r', 0.0):+.1f}` / `{s.get('total_weighted_net_2t_r', 0.0):+.1f}`"
        lines.append(f"| `{sym}` | {_sf('S3_CORE3_TRAIL')} | {_sf('S4_CORE5_TRAIL')} | {_sf('S5_CORE5_FIXED2R')} |")

    lines.extend([
        "",
        "## 六、分周期拆分明细（`60m` vs `120m` 成交笔数与 1跳/2跳净 R）",
        "",
        "| 组合 | `60m` 笔数 (1跳R / 2跳R) | `120m` 笔数 (1跳R / 2跳R) |",
        "| :--- | :---: | :---: |",
    ])
    for ak, cn in arm_order:
        tfd = res["arm_tf_breakdown"][ak]
        t60 = tfd.get("60m", {"n": 0, "r1": 0.0, "r2": 0.0})
        t120 = tfd.get("120m", {"n": 0, "r1": 0.0, "r2": 0.0})
        lines.append(
            f"| **{cn}** | {t60['n']:,} (`{t60['r1']:+.1f}` / `{t60['r2']:+.1f}`) | "
            f"{t120['n']:,} (`{t120['r1']:+.1f}` / `{t120['r2']:+.1f}`) |"
        )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    t0 = time.perf_counter()
    if HISTORY_END_DATE > "2024-12-31":
        raise LeakageGuardError("HISTORY_END_DATE violates <= 2024-12-31 vault lock!")
    cutoff_ts = _parse_date_wall_end_excl(HISTORY_END_DATE)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError("cutoff_ts exceeds DESIGN_2025_START_TS!")

    specs = load_cost_specs()
    data_cutoff = f"{HISTORY_END_DATE} 23:59:59"

    sims_trail_by_seat: dict[str, list[Phase2TradeSimulation]] = {s: [] for s in SEAT_META}
    sims_fixed_by_seat: dict[str, list[Phase2TradeSimulation]] = {s: [] for s in SEAT_META}
    all_cal_ts: list[np.ndarray] = []
    max_close_ts = 0
    audit_counts = {
        "segments_total": 0,
        "segments_synthesized": 0,
        "subbar_incomplete_count": 0,
        "singular_flat_blocked_bars": 0,
        "sub10tick_atr_blocked_signals": 0,
    }

    for sym in CONSTITUTIONAL_ALL_15:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        try:
            segs = load_cont_quote_segments(ARCHIVE_ROOT, sym, start_date=HISTORY_START_DATE, end_date=HISTORY_END_DATE)
        except FileNotFoundError:
            continue
        c_sym_root = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if not c_sym_root.is_dir():
            continue

        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in TIMEFRAMES:
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    ARCHIVE_ROOT, sym, tf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                    cost_specs=specs, train_start_year=2015, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=700,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        for contract_code, d0, d1 in segs:
            audit_counts["segments_total"] += 1
            cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
            if cdir is None:
                continue
            seg_start_ts = _parse_date_wall_start(d0)
            seg_end_ts = min(_parse_date_wall_end_excl(d1), cutoff_ts)
            if seg_end_ts <= seg_start_ts:
                continue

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
            if (cdir / "5m.parquet").is_file():
                try:
                    so_ts, sc_ts, so_p, sh_p, sl_p, sc_p, _ = _load_contract_bar_arrays(cdir, "5m", sym)
                    sub_5m_ser = build_ohlc_series_from_arrays(
                        symbol=contract_code, timeframe="5m", open_ts=so_ts, open_p=so_p,
                        high_p=sh_p, low_p=sl_p, close_p=sc_p, cost_spec=spec, close_ts=sc_ts,
                        is_24x7=False, has_price_limits=True,
                    )
                    sub_5m_ser = slice_ohlc_series_to_close_cutoff(sub_5m_ser, cutoff_ts)
                except (FileNotFoundError, ValueError, DataBoundaryViolation):
                    sub_5m_ser = None

            seg_had_synth = False
            for tf in TIMEFRAMES:
                tf_min = _tf_to_minutes(tf)
                o_ts = c_ts = o = h = l = c = None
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
                if ser_c.n < 80:
                    continue

                ew_mask = ser_c.eval_window_mask.copy()
                ew_mask[:70] = False
                if not bool(np.any(ew_mask)):
                    continue
                max_close_ts = max(max_close_ts, int(np.max(ser_c.close_ts[ew_mask])))
                all_cal_ts.append(ser_c.close_ts[ew_mask])

                # ONE shared context covers Guard G, Preset A, FSM_01, FSM_03, FSM_07(MA10), FSM_09_BO + FSM_02 control!
                dctx = precompute_distilled_presets_v1_context(ser_c.open, ser_c.high, ser_c.low, ser_c.close)
                sac_ctx = precompute_seq_arc_cascade_v2_context(
                    ser_c.open, ser_c.high, ser_c.low, ser_c.close,
                    shared_prim_ctx=dctx["pctx"], shared_box_ctx=dctx["box_ctx"],
                )
                atr14 = dctx["kin_cache"]["atr14_sma"]
                singular_flat = dctx["kin_cache"]["is_singular_flat_veto"]
                audit_counts["singular_flat_blocked_bars"] += int(np.sum(singular_flat & ew_mask))

                sf10 = scan_single_ma_s_fsm(dctx["sfsm_ctx"], 10)
                rng_bar = np.maximum(ser_c.high - ser_c.low, 1e-12)
                tick = float(spec.tick)

                for sgn in (1, -1):
                    g = scan_box_pinch_guard_for_side(dctx, sgn, carrier_pair=(10, 20))
                    allow_g = g["allow"]
                    sc0 = scan_swing_c0_for_side(dctx, sgn, fms=(10, 20, 35))
                    tyv = scan_trend_youth_vigor_for_side(dctx["tyv_ctx"], sgn, scale="POOL_20_35_50")
                    orb = scan_ma2035_orbit_v2_for_side(dctx["orb2035_ctx"], sgn)
                    sac = scan_seq_arc_cascade_v2_for_side(sac_ctx, sgn)

                    # Directional Good-K confirmation trigger (prevents blind catching falling knives)
                    if sgn == 1:
                        p_dir = (ser_c.close - ser_c.low) / rng_bar
                        s_body = (ser_c.close - ser_c.open) / rng_bar
                        w_rev = (np.minimum(ser_c.open, ser_c.close) - ser_c.low) / rng_bar
                    else:
                        p_dir = (ser_c.high - ser_c.close) / rng_bar
                        s_body = (ser_c.open - ser_c.close) / rng_bar
                        w_rev = (ser_c.high - np.maximum(ser_c.open, ser_c.close)) / rng_bar
                    good_k = ((ser_c.high - ser_c.low) > 1e-12) & (p_dir >= 0.62) & ((s_body >= 0.35) | (w_rev >= 0.35))

                    seat_states: dict[str, np.ndarray] = {
                        "PRESET_A": np.asarray(sc0["is_active"], dtype=bool),
                        "FSM_01": np.asarray(tyv["is_youth_vigor"], dtype=bool) & allow_g,
                        "FSM_09_BO": np.asarray(g["is_box_breakout"], dtype=bool) & allow_g,
                        "FSM_07_M10": (np.asarray(sf10[sgn]["state"], dtype=np.int32) >= 2) & allow_g,
                        "FSM_03": (np.asarray(orb["active"], dtype=bool) | np.asarray(orb["is_cruise"], dtype=bool)) & allow_g,
                        "FSM_02": (
                            (np.asarray(sac["state"], dtype=np.int32) >= 1)
                            | np.asarray(sac["is_wave12_cascade"], dtype=bool)
                            | np.asarray(sac["is_dome35_branch"], dtype=bool)
                        ) & allow_g,
                    }

                    for seat_id, st_arr in seat_states.items():
                        prev_st = np.empty_like(st_arr)
                        prev_st[0] = False
                        prev_st[1:] = st_arr[:-1]
                        # Rising-edge entry confirmed by directional good-K (or first good-K within fresh activation)
                        trig = st_arr & (~prev_st) & good_k & ew_mask
                        idxs = np.flatnonzero(trig)
                        for j_bar in idxs.tolist():
                            a14_val = float(atr14[j_bar])
                            if not check_swing_c0_execution_gate(a14_val, tick, min_atr_ticks=MIN_ATR_TICKS)["passed"]:
                                audit_counts["sub10tick_atr_blocked_signals"] += 1
                                continue
                            sim_tr = simulate_trade_with_5m_subbar(
                                ser_c, sub_5m_ser, j_bar, sgn, a14_val,
                                seat_id=seat_id, exit_mode="wide_trail_3p", contract_code=contract_code,
                            )
                            if sim_tr is not None:
                                if sim_tr.subbar_incomplete_penalized:
                                    audit_counts["subbar_incomplete_count"] += 1
                                sims_trail_by_seat[seat_id].append(sim_tr)
                            sim_fx = simulate_trade_with_5m_subbar(
                                ser_c, sub_5m_ser, j_bar, sgn, a14_val,
                                seat_id=seat_id, exit_mode="fixed_2r", contract_code=contract_code,
                            )
                            if sim_fx is not None:
                                sims_fixed_by_seat[seat_id].append(sim_fx)
                del ser_c, dctx, sac_ctx
            if seg_had_synth:
                audit_counts["segments_synthesized"] += 1
            del df_1m, sub_5m_ser
        del idx_by_tf
        gc.collect()

    assert_no_post_2024_timestamps(np.array([max_close_ts], dtype=np.int64), context="run284_portfolio_eval")
    audit_counts["max_close_ts"] = int(max_close_ts)

    cal_days = extract_trading_calendar_days(
        all_cal_ts, start_date=HISTORY_START_DATE, end_date=HISTORY_END_DATE, codes=CONSTITUTIONAL_ALL_15
    )

    cfg_g1_dedup = CONSTRAINED_PORTFOLIO_RISK_CONFIG
    cfg_g1_nodedup = replace(CONSTRAINED_PORTFOLIO_RISK_CONFIG, enable_scale_isomorphic_dedup=False)

    def _run_port(sims: Sequence[Phase2TradeSimulation], cfg: PortfolioRiskConfig) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        rep = run_portfolio_simulation(
            sims,
            config=cfg,
            trading_calendar_days=cal_days,
            eval_start_date=HISTORY_START_DATE,
            eval_end_date=HISTORY_END_DATE,
            universe_symbols=CONSTITUTIONAL_ALL_15,
            include_accepted_ledger=True,
        )
        tf_bd: dict[str, dict[str, Any]] = {tf: {"n": 0, "r1": 0.0, "r2": 0.0} for tf in TIMEFRAMES}
        for row in rep.get("_accepted_ledger", []):
            tf_k = row.get("timeframe", "")
            if tf_k in tf_bd:
                tf_bd[tf_k]["n"] += 1
                tf_bd[tf_k]["r1"] += float(row["weighted_net_1t_r"])
                tf_bd[tf_k]["r2"] += float(row["weighted_net_2t_r"])
        for tf_k in tf_bd:
            tf_bd[tf_k]["r1"] = round(tf_bd[tf_k]["r1"], 2)
            tf_bd[tf_k]["r2"] = round(tf_bd[tf_k]["r2"], 2)
        rep.pop("_accepted_ledger", None)
        return rep, tf_bd

    core3_seats = ("PRESET_A", "FSM_01", "FSM_09_BO")
    core5_seats = ("PRESET_A", "FSM_01", "FSM_09_BO", "FSM_07_M10", "FSM_03")
    old6_seats = ("PRESET_A", "FSM_01", "FSM_09_BO", "FSM_07_M10", "FSM_03", "FSM_02")

    def _pool(src: Mapping[str, list[Phase2TradeSimulation]], seats: Sequence[str]) -> list[Phase2TradeSimulation]:
        out_l: list[Phase2TradeSimulation] = []
        for s in seats:
            out_l.extend(src[s])
        return out_l

    arm_specs: list[tuple[str, list[Phase2TradeSimulation], PortfolioRiskConfig]] = [
        ("S1_PRESET_A_ONLY", sims_trail_by_seat["PRESET_A"], cfg_g1_dedup),
        ("S2_FSM01_ONLY", sims_trail_by_seat["FSM_01"], cfg_g1_dedup),
        ("S3_CORE3_TRAIL", _pool(sims_trail_by_seat, core3_seats), cfg_g1_dedup),
        ("S4_CORE5_TRAIL", _pool(sims_trail_by_seat, core5_seats), cfg_g1_dedup),
        ("S5_CORE5_FIXED2R", _pool(sims_fixed_by_seat, core5_seats), cfg_g1_dedup),
        ("S6_CORE5_NO_DEDUP_CTRL", _pool(sims_trail_by_seat, core5_seats), cfg_g1_nodedup),
        ("S7_OLD_WITH_FSM02_CTRL", _pool(sims_trail_by_seat, old6_seats), cfg_g1_dedup),
    ]

    portfolio_arms: dict[str, Any] = {}
    arm_tf_breakdown: dict[str, Any] = {}
    for ak, s_list, cfg in arm_specs:
        rep, tf_bd = _run_port(s_list, cfg)
        portfolio_arms[ak] = rep
        arm_tf_breakdown[ak] = tf_bd

    single_seat_breakdown: dict[str, Any] = {}
    for sid in SEAT_META:
        rep_s, _ = _run_port(sims_trail_by_seat[sid], cfg_g1_dedup)
        single_seat_breakdown[sid] = rep_s

    dual_blend = compute_dual_role_blend(
        portfolio_arms["S3_CORE3_TRAIL"],
        portfolio_arms["S5_CORE5_FIXED2R"],
        w_trail=0.50,
        w_fixed=0.50,
    )

    rss_raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    audit_counts["peak_rss_mb"] = round(
        (rss_raw / (1024.0 * 1024.0)) if sys.platform == "darwin" else (rss_raw / 1024.0), 2
    )
    audit_counts["elapsed_sec"] = round(float(time.perf_counter() - t0), 2)

    results = {
        "schema": "run284_orthogonal_core_portfolio_eval_v1",
        "meta": {
            "run_id": "284",
            "date": "2026-12-08",
            "universe": list(CONSTITUTIONAL_ALL_15),
            "timeframes": list(TIMEFRAMES),
            "start_date": HISTORY_START_DATE,
            "end_date": HISTORY_END_DATE,
            "cartridges_consumed": {"domestic_oot_2025": 0, "domestic_vault_2026": 0, "mt4_oot_2025": 0, "mt4_vault_2026": 0},
            "new_free_params": 0,
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
        "audit": audit_counts,
        "portfolio_arms": portfolio_arms,
        "arm_tf_breakdown": arm_tf_breakdown,
        "single_seat_breakdown": single_seat_breakdown,
        "dual_role_50_50_blend": dual_blend,
    }

    json_path = OUT_DIR / "run284_results.json"
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    render_report(results, OUT_DIR / "report.md")
    print(
        f"[Run 284 OK] segs={audit_counts['segments_synthesized']}/{audit_counts['segments_total']} "
        f"subbar_inc={audit_counts['subbar_incomplete_count']} singular_blocked={audit_counts['singular_flat_blocked_bars']} "
        f"elapsed={audit_counts['elapsed_sec']}s peak_rss={audit_counts['peak_rss_mb']}MB -> {json_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
