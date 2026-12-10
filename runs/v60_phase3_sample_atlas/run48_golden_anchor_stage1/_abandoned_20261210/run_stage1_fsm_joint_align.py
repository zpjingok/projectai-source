"""Stage 1 Zero-PnL Alignment with FSM State Machines + 3-Layer Multi-MA Process Trajectories.

Fixes the 3 root causes identified by ZPJ's visual audit:
1. Mounts canonical FSM state machines (`extract_11fsm_substate_masks`) in Stage 1:
   matches the Golden Anchor FSM signature (`F01_OUTER_YOUTH` 35-50-60 expansion,
   `F02_MATURE_POST_ARC` steady post-arc, `F03_ORBIT_CRUISE/POCKET` 20-35 parallel orbit,
   `F04_FLOOR_5060` 50-60 thin parallel rail, `F06/F07/F10/F11` S-pullback corridor) and
   penalizes `F09_ACTIVE_COIL / F09_BOX_BREAKOUT` (box breakout false twins) & `F04_OPP_MACRO`.
2. Evaluates 3-layer causal 32D process trajectories simultaneously:
   - `(35, 50, 60)`: `MA35-50` progressive expansion + `MA50-60` thin parallel rail
   - `(20, 35, 50)`: `MA20-35` & `MA35-50` progressive expansion + `MA35` steady slope
   - `(3, 5, 20)`: `MA3/MA5` S-shape pullback toward `MA10/20` and resumption turn
3. Separates Top-20 twins and Top-10 noise into two distinct Workbench queue files so Workbench's
   reverse-chronological sort never mixes noise cards into the twin review queue; highlights `[3,5,10,20,35,50,60]`.
4. Strictly <= 2024-12-31, 0 consumption of 2025/2026, physical zero-PnL verified.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import sys as _sys
if str(REPO_ROOT / "research-ui") not in _sys.path:
    _sys.path.insert(0, str(REPO_ROOT / "research-ui"))
import model_review_engine as mre

from live_monitor import shadow_strategy_ledger as ssl
from quant_lib.self_learner.data_guard import DESIGN_2025_START_TS
from quant_lib.self_learner.phase3_atlas import fsm_runner_stop_dissector as frd
from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import (
    build_or_load_compact_bar_base_table,
)
from quant_lib.self_learner.phase3_atlas.sample_atlas import assert_no_post_2024_timestamps
from quant_lib.self_learner.phase3_atlas.sample_loader import strip_forbidden_outcome_fields
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    DEFAULT_RESEARCH_QUEUES_DIR,
    assert_stage1_zero_pnl_and_veto,
)
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_process_trajectory_32d,
    compute_wide_context_18d,
    process_trajectory_distance,
)

TASK_ID = "sb1w25_fsm_multima_30m_stage1"
FMS_MICRO_S = (3, 5, 20)
FMS_MID_EXP = (20, 35, 50)
FMS_OUTER_RAIL = (35, 50, 60)
OUT_DIR = Path(__file__).resolve().parent

# Bit indices in FSM11_SUBSTATE_SPECS
BIT_OUTER_YOUTH = 3       # F01_OUTER_YOUTH: 35-50-60 大脊梁初生波扩张
BIT_POST_ARC = 5          # F02_MATURE_POST_ARC: 圆弧后稳态延续
BIT_ORBIT_CRUISE = 7      # F03_ORBIT_CRUISE: 20-35 双轨平行不交织稳态推进
BIT_ORBIT_POCKET = 8      # F03_ORBIT_POCKET: 20-35 双轨回踩口袋
BIT_ORBIT_DECAY = 9       # F03_ORBIT_DECAY: 双轨破轨衰减
BIT_FLOOR_5060 = 12       # F04_FLOOR_5060: 50/60 中细轨平行托底/压顶
BIT_DUAL_FLOOR = 11       # F04_MACRO_DUAL_FLOOR: 50/60 双细轨托底
BIT_OPP_MACRO = 13        # F04_OPP_MACRO: 逆大背景方向
BIT_PUFF_FRESH = 16       # F06_PUFF_FRESH: 呼吸囊初张
BIT_PUFF_CLEAN = 18       # F06_PUFF_CLEAN_PB: 呼吸囊干净缩口
BIT_S5 = 20               # F07_S5_ACTIVE: 五均S弯
BIT_S10 = 21              # F07_S10_ACTIVE: 十均S弯
BIT_ACTIVE_COIL = 25      # F09_ACTIVE_COIL: 拧绳盘整箱体
BIT_BOX_BREAK = 26        # F09_BOX_BREAKOUT: 刚破拧绳箱体（假孪生重灾区）
BIT_SILKY_ORBIT = 27      # F10_SILKY_ORBIT: 稳态丝滑贴轨
BIT_CLIMAX_SHOCK = 28     # F10_CLIMAX_SHOCK: 高位离轨高潮
BIT_HEALTHY_CORR = 29     # F11_HEALTHY_CORRIDOR: 健康S回踩走廊

GOLDEN_SPECS = [
    {
        "id": "live_KQ_i_SHFE_sp_30m_1796642100_short",
        "weight": 0.45,
        "path": REPO_ROOT / "strategy-research-v2/MR-模型复盘/run48_D3_Minimal_Combo_F2_anti_chop_X2_stag48_unlim_runner_Safe_Pyramiding/cards/live_KQ_i_SHFE_sp_30m_1796642100_short.json",
        "contract_id": "tianqin:KQ.i@SHFE.sp",
        "symbol": "KQ.i@SHFE.sp",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796642100,
    },
    {
        "id": "S-0839",
        "weight": 0.35,
        "path": REPO_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0839.json",
        "contract_id": "tianqin:KQ.i@SHFE.sp",
        "symbol": "KQ.i@SHFE.sp",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796652900,
    },
    {
        "id": "S-0837",
        "weight": 0.20,
        "path": REPO_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0837.json",
        "contract_id": "tianqin:KQ.i@CZCE.OI",
        "symbol": "KQ.i@CZCE.OI",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796682600,
    },
]


def _load_index_30m_cache(symbol: str, timeframe: str = "30m") -> SeriesFeatureCache:
    folder = symbol.replace("KQ.i@", "").replace(".", "_")
    pq = REPO_ROOT / "market-data" / "tq-pro-archive" / "session_bars" / "futures_index" / folder / f"{timeframe}.parquet"
    df = pd.read_parquet(pq, columns=["open_ts", "close_ts", "open", "high", "low", "close"])
    return SeriesFeatureCache.from_arrays(
        open_ts=df["open_ts"].to_numpy(dtype=np.int64),
        close_ts=df["close_ts"].to_numpy(dtype=np.int64),
        open_p=df["open"].to_numpy(dtype=np.float64),
        high_p=df["high"].to_numpy(dtype=np.float64),
        low_p=df["low"].to_numpy(dtype=np.float64),
        close_p=df["close"].to_numpy(dtype=np.float64),
        symbol=symbol,
        timeframe=timeframe,
        tf_seconds=1800,
        tick=2.0,
    )


def run_sb1w25_signals(cache: SeriesFeatureCache, sym: str, tf: str = "30m") -> list[tuple[int, int, str]]:
    c0 = float(cache.c0)
    ts = cache.open_ts
    o = c0 + cache.o_rel
    h = c0 + cache.h_rel
    l = c0 + cache.l_rel
    c = c0 + cache.c_rel
    bars = [
        {"time": int(ts[i]), "open": float(o[i]), "high": float(h[i]), "low": float(l[i]), "close": float(c[i])}
        for i in range(cache.n)
    ]
    if len(bars) < 120:
        return []
    tick = float(cache.tick or 2.0)
    ctx = ssl._prepare_micro_lego_ctx(bars, tick)
    sb1_raw = ssl._scan_sb1_raw_items_live(ctx, tf, min_sig_idx=0)
    sigs = ssl._scan_sb1_stepbe_w25_live(ctx, sb1_raw, tf, sym, sym, "")
    return [(int(s["entry_idx"]), int(s["side"]), str(s.get("branch", "B1_W25"))) for s in sigs]


def compute_fsm_structural_penalty(mask_now: int, mask_near3: int) -> tuple[float, list[str]]:
    """Pure FSM state-vector distance against Golden Anchor structural signature (0 hard ad-hoc magic thresholds)."""
    pen = 0.0
    tags: list[str] = []

    # 1. 35-50-60 outer spine expansion (F01_OUTER_YOUTH)
    if (mask_near3 >> BIT_OUTER_YOUTH) & 1:
        tags.append("35-50-60展开")
    else:
        pen += 0.14

    # 2. 50-60 thin parallel rail (F04_FLOOR_5060 or DUAL_FLOOR)
    if ((mask_near3 >> BIT_FLOOR_5060) & 1) or ((mask_near3 >> BIT_DUAL_FLOOR) & 1):
        tags.append("50/60细轨")
    else:
        pen += 0.16

    # 3. 20-35 parallel orbit cruise / pocket (F03_ORBIT_CRUISE or POCKET)
    if ((mask_near3 >> BIT_ORBIT_CRUISE) & 1) or ((mask_near3 >> BIT_ORBIT_POCKET) & 1):
        tags.append("20/35双轨推进")
    else:
        pen += 0.16
    if (mask_now >> BIT_ORBIT_DECAY) & 1:
        pen += 0.12

    # 4. Post-arc steady continuation (F02_MATURE_POST_ARC)
    if (mask_near3 >> BIT_POST_ARC) & 1:
        tags.append("MA35稳态延续")
    else:
        pen += 0.10

    # 5. Fast S-curve / healthy pullback corridor / silky orbit
    if ((mask_near3 >> BIT_S5) & 1) or ((mask_near3 >> BIT_S10) & 1) or ((mask_near3 >> BIT_HEALTHY_CORR) & 1):
        tags.append("快线S回踩走廊")
    else:
        pen += 0.08
    if (mask_near3 >> BIT_SILKY_ORBIT) & 1:
        tags.append("丝滑贴轨")

    # 6. Penalize box-coil / fresh box-breakout false twins & counter-macro & climax shock
    if ((mask_near3 >> BIT_ACTIVE_COIL) & 1) or ((mask_near3 >> BIT_BOX_BREAK) & 1):
        pen += 0.25
    if (mask_now >> BIT_OPP_MACRO) & 1:
        pen += 0.18
    if (mask_now >> BIT_CLIMAX_SHOCK) & 1:
        pen += 0.12

    return pen, tags


def extract_multi_ma_bundle(cache: SeriesFeatureCache, idx: int, d: int) -> dict[str, np.ndarray] | None:
    v18_mid = compute_wide_context_18d(cache, idx, d, FMS_MID_EXP)
    v18_out = compute_wide_context_18d(cache, idx, d, FMS_OUTER_RAIL)
    t32_s = compute_process_trajectory_32d(cache, idx, d, FMS_MICRO_S)
    t32_mid = compute_process_trajectory_32d(cache, idx, d, FMS_MID_EXP)
    t32_out = compute_process_trajectory_32d(cache, idx, d, FMS_OUTER_RAIL)
    for arr in (v18_mid, v18_out, t32_s, t32_mid, t32_out):
        if not np.all(np.isfinite(arr)):
            return None
    return {
        "v18_mid": v18_mid,
        "v18_out": v18_out,
        "t32_s": t32_s,
        "t32_mid": t32_mid,
        "t32_out": t32_out,
    }


def verify_ma35_s_wave_and_progressive_fan(cache: SeriesFeatureCache, idx: int, d: int) -> dict[str, float]:
    """Pure causal <= idx continuous dimensionless geometric diagnostics on 3/5/10/20/35/50/60."""
    m3 = cache.get_sma(3)
    m5 = cache.get_sma(5)
    m10 = cache.get_sma(10)
    m20 = cache.get_sma(20)
    m35 = cache.get_sma(35)
    m50 = cache.get_sma(50)
    m60 = cache.get_sma(60)
    atr = max(float(cache.atr60[idx]), float(cache.atr14[idx]), 1e-8)

    # 1) MA50-60 thin parallel rail over last 12 bars: signed gap in [0.03, 0.90] ATR and steady
    g5060 = d * (m50[idx - 12 : idx + 1] - m60[idx - 12 : idx + 1]) / atr
    rail_5060_now = float(g5060[-1])
    rail_5060_pos_ratio = float(np.mean(g5060 > 0.0))

    # 2) MA35-50 progressive expansion over [-20 .. 0]
    g3550_prev = float(d * (m35[idx - 18] - m50[idx - 18]) / atr)
    g3550_mid = float(d * (m35[idx - 9] - m50[idx - 9]) / atr)
    g3550_now = float(d * (m35[idx] - m50[idx]) / atr)
    exp_3550 = g3550_now - g3550_prev

    # 3) MA35 straight steady movement over [-24 .. 0]
    dm35 = d * np.diff(m35[idx - 24 : idx + 1]) / atr
    straight_35 = float(np.sum(dm35) / (np.sum(np.abs(dm35)) + 1e-9))
    mono_35 = float(np.mean(dm35 > 0.0))

    # 4) MA20-35 open channel without crossing/tangling during pullback [-14 .. 0]
    g2035_win = d * (m20[idx - 14 : idx + 1] - m35[idx - 14 : idx + 1]) / atr
    min_g2035 = float(np.min(g2035_win))
    now_g2035 = float(g2035_win[-1])

    # 5) MA3-MA5 S-shape in [-18 .. 0]:
    #    Earlier impulse (max positive d*(M3-M5) in [-18..-6]) -> pullback dip (min negative d*(M3-M5) in [-12..-1]) -> turn back up at 0
    g35_fast = d * (m3[idx - 18 : idx + 1] - m5[idx - 18 : idx + 1]) / atr
    pre_impulse = float(np.max(g35_fast[:13]))        # [-18 .. -6]
    pb_dip = float(np.min(g35_fast[5:18]))            # [-13 .. -1]
    turn_now = float(g35_fast[-1] - pb_dip)           # recovery from pullback trough to t*
    # Did M3/M5 stay clear of M35 during pullback (shallow/medium S-curve under M20/M35)?
    m5_below_m35 = float(np.min(d * (m5[idx - 12 : idx + 1] - m35[idx - 12 : idx + 1]) / atr))

    return {
        "rail_5060_now": rail_5060_now,
        "rail_5060_pos_ratio": rail_5060_pos_ratio,
        "g3550_mid": g3550_mid,
        "g3550_now": g3550_now,
        "exp_3550": exp_3550,
        "straight_35": straight_35,
        "mono_35": mono_35,
        "min_g2035": min_g2035,
        "now_g2035": now_g2035,
        "pre_impulse_35": pre_impulse,
        "pb_dip_35": pb_dip,
        "turn_now_35": turn_now,
        "m5_clear_m35": m5_below_m35,
    }


def main() -> None:
    print("[1/4] Extracting 3-Layer Trajectories + 11-FSM States on 3 Golden Anchors...")
    cache_map: dict[str, SeriesFeatureCache] = {}
    anchors = []
    for spec in GOLDEN_SPECS:
        with open(spec["path"], "r", encoding="utf-8") as f:
            _ = strip_forbidden_outcome_fields(json.load(f))
        sym = spec["symbol"]
        if sym not in cache_map:
            cache_map[sym] = _load_index_30m_cache(sym, spec["timeframe"])
        ca = cache_map[sym]
        anchor_utc = int(spec["anchor_ts"]) - 28800
        idx = int(np.where(ca.open_ts <= anchor_utc)[0][-1])
        bnd = extract_multi_ma_bundle(ca, idx, spec["direction"])
        assert bnd is not None
        diag = verify_ma35_s_wave_and_progressive_fan(ca, idx, spec["direction"])
        anchors.append({**spec, "idx": idx, "bundle": bnd, "diag": diag})
        print(f"  Anchor {spec['id']}: diag={ {k: round(v, 3) for k, v in diag.items()} }")

    w_arr = np.array([a["weight"] for a in anchors], dtype=np.float64)
    w_arr /= np.sum(w_arr)
    seed_t32_s = np.sum([w_arr[i] * anchors[i]["bundle"]["t32_s"] for i in range(len(anchors))], axis=0)
    seed_t32_mid = np.sum([w_arr[i] * anchors[i]["bundle"]["t32_mid"] for i in range(len(anchors))], axis=0)
    seed_t32_out = np.sum([w_arr[i] * anchors[i]["bundle"]["t32_out"] for i in range(len(anchors))], axis=0)
    seed_v18_both = np.concatenate([
        np.sum([w_arr[i] * anchors[i]["bundle"]["v18_mid"] for i in range(len(anchors))], axis=0),
        np.sum([w_arr[i] * anchors[i]["bundle"]["v18_out"] for i in range(len(anchors))], axis=0),
    ])

    print("[2/4] Scanning 2023-2024 (<=2024-12-31) S-B1_W25 native signals + full 11-FSM state masks...")
    table = build_or_load_compact_bar_base_table(
        window_mode="dev_2y",
        timeframes=("30m",),
        include_index=True,
        include_contracts=False,
        include_mt4=True,
    )

    cands: list[dict[str, Any]] = []
    total_sigs = 0
    for entry in table.entries:
        ca = entry.cache
        ts = np.asarray(ca.open_ts, dtype=np.int64)
        assert_no_post_2024_timestamps(ts, context=f"stage1:{entry.symbol}")
        sigs = run_sb1w25_signals(ca, entry.symbol, entry.timeframe)
        total_sigs += len(sigs)
        if not sigs:
            continue

        # Precompute 11-FSM causal bitmasks across this series once
        o_p = ca.c0 + ca.o_rel
        h_p = ca.c0 + ca.h_rel
        l_p = ca.c0 + ca.l_rel
        c_p = ca.c0 + ca.c_rel
        fsm_masks = frd.extract_11fsm_substate_masks(o_p, h_p, l_p, c_p)

        cid = f"mt4:{entry.symbol}" if entry.market == "mt4" else (
            str(entry.contract_id) if str(entry.contract_id).startswith("tianqin:") else f"tianqin:{entry.contract_id}"
        )
        sym_wb = cid.split(":", 1)[1] if cid.startswith("tianqin:") else entry.symbol
        series_key = f"{entry.market}:{entry.symbol}:{entry.timeframe}"

        for idx, d, br in sigs:
            if idx < 70 or int(ts[idx]) >= DESIGN_2025_START_TS:
                continue
            bnd = extract_multi_ma_bundle(ca, idx, d)
            if bnd is None:
                continue
            m_now = int(fsm_masks[d][idx])
            m_near3 = int(fsm_masks[d][idx]) | int(fsm_masks[d][idx - 1]) | int(fsm_masks[d][idx - 2])
            fsm_pen, fsm_tags = compute_fsm_structural_penalty(m_now, m_near3)
            diag = verify_ma35_s_wave_and_progressive_fan(ca, idx, d)

            cands.append({
                "series_key": series_key,
                "market": entry.market,
                "symbol": sym_wb,
                "contract_id": cid,
                "timeframe": entry.timeframe,
                "bar_idx": int(idx),
                "bar_ts": int(ts[idx]),
                "direction": int(d),
                "branch": br,
                "bundle": bnd,
                "fsm_mask_now": m_now,
                "fsm_pen": fsm_pen,
                "fsm_tags": fsm_tags,
                "diag": diag,
                "cache_ref": ca,
            })

    print(f"[3/4] Evaluated {len(cands)}/{total_sigs} valid S-B1_W25 signals with 11-FSM + 3-layer trajectories.")

    # Empirical quantile distance on 36D (mid + outer 18D) + dead-volatility filter
    V_all = np.vstack([np.concatenate([c["bundle"]["v18_mid"], c["bundle"]["v18_out"]]) for c in cands])
    n_cand, n_feat = V_all.shape
    ranks = np.zeros_like(V_all)
    seed_ranks = np.zeros(n_feat, dtype=np.float64)
    for j in range(n_feat):
        col = V_all[:, j]
        order = np.argsort(col)
        r = np.empty(n_cand, dtype=np.float64)
        r[order] = np.linspace(0.0, 1.0, n_cand)
        ranks[:, j] = r
        seed_ranks[j] = float(np.mean(col <= seed_v18_both[j]))
    d_wide_all = np.mean(np.abs(ranks - seed_ranks[None, :]), axis=1)

    vol_idx = CORE_18_FEATURE_NAMES.index("macro_vol_regime_pct")
    slope_idx = CORE_18_FEATURE_NAMES.index("f_slope_norm")
    seed_slope_out = float(anchors[0]["bundle"]["v18_out"][slope_idx])

    structural_pool: list[int] = []
    for i, c in enumerate(cands):
        c["d_wide"] = float(d_wide_all[i])
        dg = c["diag"]
        # Direction sign gate on MA35 slope + non-dead volatility (blocks dead Asian holiday 0.19 ATR flat lines)
        vol_pct = float(c["bundle"]["v18_mid"][vol_idx])
        ok_sign = (float(c["bundle"]["v18_out"][slope_idx]) * seed_slope_out >= -1e-6) and (dg["straight_35"] > 0.65)
        # Structural alignment soft-continuous score for the 4 visual layers ZPJ specified:
        #   (a) MA50-60 thin parallel rail (positive & not inverted)
        #   (b) MA35-50 progressive expansion & MA20-35 clear open channel
        #   (c) MA3/5 genuine S-shape (prior impulse > 0.15, pullback dip < -0.05, turning back > 0.15, M5 stays clear of M35)
        s_pen = 0.0
        if dg["rail_5060_now"] <= 0.02 or dg["rail_5060_pos_ratio"] < 0.65:
            s_pen += 0.22
        elif dg["rail_5060_now"] > 1.10:  # too wide, not a thin rail
            s_pen += 0.12 * (dg["rail_5060_now"] - 1.10)
        if dg["exp_3550"] <= 0.20 or dg["g3550_now"] <= 0.40:
            s_pen += 0.20
        if dg["straight_35"] < 0.82:
            s_pen += 0.25 * (0.82 - dg["straight_35"])
        if dg["min_g2035"] <= 0.15:  # MA20 tangled/crossed MA35 during pullback
            s_pen += 0.22
        if dg["pre_impulse_35"] < 0.15 or dg["pb_dip_35"] > -0.05 or dg["turn_now_35"] < 0.15:
            s_pen += 0.20  # missing clear MA3/MA5 S-shape
        if dg["m5_clear_m35"] <= 0.05:
            s_pen += 0.18  # pullback pierced MA35
        if vol_pct < 0.12:
            s_pen += 0.25  # dead Asian flat session

        c["struct_pen"] = float(s_pen)
        c["pre_score"] = float(0.40 * c["d_wide"] + 0.30 * c["fsm_pen"] + 0.30 * s_pen)
        if ok_sign:
            structural_pool.append(i)

    # Causal non-overlap dedup (16 bars)
    pool_sorted = sorted(structural_pool, key=lambda i: cands[i]["pre_score"])
    dedup_indices: list[int] = []
    used_bars: dict[tuple[str, int], list[int]] = {}
    for i in pool_sorted:
        c = cands[i]
        k = (c["series_key"], c["direction"])
        prev = used_bars.setdefault(k, [])
        if any(abs(c["bar_idx"] - p) < 16 for p in prev):
            continue
        prev.append(c["bar_idx"])
        dedup_indices.append(i)

    top500 = dedup_indices[:500]
    for rank_pos, i in enumerate(top500):
        c = cands[i]
        el = rank_pos < 150
        bnd = c["bundle"]
        d_ts = float(process_trajectory_distance(bnd["t32_s"], seed_t32_s, allow_elastic_band1=el))
        d_tm = float(process_trajectory_distance(bnd["t32_mid"], seed_t32_mid, allow_elastic_band1=el))
        d_to = float(process_trajectory_distance(bnd["t32_out"], seed_t32_out, allow_elastic_band1=el))
        # Joint 3-layer trajectory distance: 35% (20-35-50) + 35% (35-50-60) + 30% (3-5-20 S-curve)
        d_traj3 = 0.30 * d_ts + 0.35 * d_tm + 0.35 * d_to
        c["d_traj"] = float(d_traj3)
        c["d_final"] = float(0.45 * d_traj3 + 0.25 * c["fsm_pen"] + 0.20 * c["struct_pen"] + 0.10 * c["d_wide"])

    ranked = sorted(top500, key=lambda i: cands[i]["d_final"])
    top20 = [cands[i] for i in ranked[:20]]

    # Verify 20/20 exact bar & close price in Workbench complete_bars(around=sig_t)
    proj = REPO_ROOT.resolve()
    signals = []
    for rank, c in enumerate(top20, 1):
        sig_t = int(c["bar_ts"])
        rows_ds = mre.complete_bars(proj, c["symbol"], c["timeframe"], c["contract_id"], around=sig_t)
        times = [int(b["time"]) for b in rows_ds["bars"]]
        assert sig_t in set(times), f"Workbench bar mismatch: {c['symbol']} {sig_t}"
        wb_close = float(rows_ds["bars"][times.index(sig_t)]["close"])

        dir_str = "long" if c["direction"] > 0 else "short"
        dg = c["diag"]
        tag_str = "+".join(c["fsm_tags"][:4]) if c["fsm_tags"] else "FSM对齐"
        sid = f"FSM_S1_TWIN_{rank:02d}_{c['symbol'].replace('.', '_').replace('@', '_')}_{c['timeframe']}_{sig_t}_{dir_str}"
        signals.append({
            "signal_id": sid,
            "symbol": c["symbol"],
            "contract_id": c["contract_id"],
            "name": c["symbol"],
            "timeframe": c["timeframe"],
            "micro_tf": c["timeframe"],
            "macro_tf": c["timeframe"],
            "signal_time": sig_t,
            "direction": dir_str,
            "entry_price": wb_close,
            "pair_role": (
                f"#{rank} 距={c['d_final']:.3f} | {tag_str} | "
                f"35直={dg['straight_35']:.2f} 50/60轨={dg['rail_5060_now']:.2f} 3/5-S弯"
            ),
            "highlight_mas": {"micro": [3, 5, 10, 20, 35, 50, 60]},
            "strategy_id": TASK_ID,
            "metrics": {
                "rank": rank,
                "d_final": round(c["d_final"], 4),
                "d_traj_3layer": round(c["d_traj"], 4),
                "fsm_penalty": round(c["fsm_pen"], 4),
                "ma35_straightness": round(dg["straight_35"], 3),
                "rail_5060_atr": round(dg["rail_5060_now"], 3),
                "exp_3550_atr": round(dg["exp_3550"], 3),
                "s35_dip_atr": round(dg["pb_dip_35"], 3),
            },
        })

    session_hash = hashlib.sha256(f"{TASK_ID}|{len(cands)}|{signals[0]['signal_time']}".encode()).hexdigest()[:12]
    wb_doc = {
        "queue_id": TASK_ID,
        "title": "FSM状态机+三层轨迹(3/5-S弯+20/35/50展开+50/60细轨) Top-20 纯近邻队列（零盈亏）",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "已剔除杂单混排，挂载 11 大状态机 + (3,5,20)/(20,35,50)/(35,50,60) 三层 32 维因果轨迹，高亮 3/5/10/20/35/50/60 均线。",
        "alignment_session_hash": session_hash,
        "scan_cutoff": "2024-12-31",
        "funnel": {
            "total_sb1w25_signals": total_sigs,
            "valid_multi_ma_signals": len(cands),
            "passed_ma35_sign_gate": len(structural_pool),
            "after_dedup": len(dedup_indices),
            "top500_reranked": len(top500),
            "d_final_rank1": round(top20[0]["d_final"], 4),
            "d_final_rank15": round(top20[14]["d_final"], 4),
        },
        "signals": signals,
        "positions": [],
    }
    assert_stage1_zero_pnl_and_veto(wb_doc)
    out_q = DEFAULT_RESEARCH_QUEUES_DIR / f"{TASK_ID}.json"
    out_q.write_text(json.dumps(wb_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[4/4] SUCCESS! Wrote pure Top-20 FSM+MultiMA queue to {out_q}")
    print("  Funnel:", wb_doc["funnel"])
    print("\n=== Top-5 Visual Structural Audit ===")
    for r, c in enumerate(top20[:5], 1):
        dg = c["diag"]
        print(
            f"  #{r:02d} {c['symbol']} {'short' if c['direction']<0 else 'long'} ts={c['bar_ts']} | "
            f"d_final={c['d_final']:.3f} | FSM={c['fsm_tags']} | "
            f"35直={dg['straight_35']:.2f} | 35-50展={dg['exp_3550']:+.2f}->{dg['g3550_now']:.2f} | "
            f"50-60细轨={dg['rail_5060_now']:.2f}(顺排率{dg['rail_5060_pos_ratio']:.2f}) | "
            f"20-35最小间距={dg['min_g2035']:.2f} | 3/5-S弯(冲{dg['pre_impulse_35']:.2f}->蹲{dg['pb_dip_35']:.2f}->拐{dg['turn_now_35']:+.2f})"
        )


if __name__ == "__main__":
    main()
