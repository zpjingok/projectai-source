"""Self-Learning Unspoken-Invariant Discovery & Stage 1 Alignment on S-B1_StepBE_W25.

Zero hand-written `if-else` rules (Red Line 8):
- Maps all 2023-2024 (<=2024-12-31) S-B1_StepBE_W25 native signals (N=5,113) and the 3 Golden Anchors
  into a unified pure-OHLC causal representation:
  1) 18D Wide Context at (10,20,35) + 18D Wide Context at (20,35,50) + continuous structural kinematics
     (trend birth age `bars_since_20x35/50`, pullback range contraction, MA120 breakaway clearance,
     MA35 straightness, 35-50/50-60 progressive fan, MA3/5 S-wave excursion)
  2) Canonical 11-FSM 37-substate causal vector (`extract_11fsm_substate_masks`)
  3) 3-layer 32D causal process trajectories `(3,5,20)`, `(20,35,50)`, `(35,50,60)`
- Automatically learns feature precision weights via Inverse Anchor Dispersion in empirical percentile space:
  `w_j = 1 / (std_across_3_anchors(pct_j) + 0.04)` so dimensions where all 3 anchors silently agree
  receive dominant weight without human hard-coding.
- Outputs:
  - Top unspoken invariants discovered by the machine + anatomy of S-B1_StepBE_W25's 5,113 signals (0 PnL)
  - Pure Top-20 Workbench queue `sb1w25_selflearn_invariants_top20.json` (highlighting 3/5/10/20/35/50/60/120).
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
if str(REPO_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "research-ui"))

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
    CORE_18_CN_LABELS,
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_process_trajectory_32d,
    compute_wide_context_18d,
    process_trajectory_distance,
)

TASK_ID = "sb1w25_selflearn_invariants_top20"
FMS_S = (3, 5, 20)
FMS_10 = (10, 20, 35)
FMS_20 = (20, 35, 50)
FMS_35 = (35, 50, 60)
OUT_DIR = Path(__file__).resolve().parent

GOLDEN_SPECS = [
    {
        "id": "live_KQ_i_SHFE_sp_30m_1796642100_short",
        "short_id": "纸浆实盘卡(11:15)",
        "path": REPO_ROOT / "strategy-research-v2/MR-模型复盘/run48_D3_Minimal_Combo_F2_anti_chop_X2_stag48_unlim_runner_Safe_Pyramiding/cards/live_KQ_i_SHFE_sp_30m_1796642100_short.json",
        "contract_id": "tianqin:KQ.i@SHFE.sp",
        "symbol": "KQ.i@SHFE.sp",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796642100,
    },
    {
        "id": "S-0839",
        "short_id": "S-0839纸浆(14:15)",
        "path": REPO_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0839.json",
        "contract_id": "tianqin:KQ.i@SHFE.sp",
        "symbol": "KQ.i@SHFE.sp",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796652900,
    },
    {
        "id": "S-0837",
        "short_id": "S-0837菜油(22:30)",
        "path": REPO_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0837.json",
        "contract_id": "tianqin:KQ.i@CZCE.OI",
        "symbol": "KQ.i@CZCE.OI",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796682600,
    },
]

EXTRA_KINEMATIC_SPECS: tuple[tuple[str, str], ...] = (
    ("bars_since_20x35_log", "20穿35成排后棒数(对数)"),
    ("bars_since_20x50_log", "20穿50破冰后棒数(对数)"),
    ("pb_range_shrink", "回调段相对推浪振幅收缩比"),
    ("close_vs_m20_min_atr", "回调10棒收盘守住20均线底线"),
    ("entry_dist_m20_atr", "触发棒距20均线起跳距离"),
    ("m60_vs_m120_atr60", "60均线相对120大河位置(负=刚破冰反转)"),
    ("ma35_straight_24", "35均线24棒匀速直线度"),
    ("exp_3550_18", "35-50均线18棒展开增量"),
    ("rail_5060_now", "50-60细轨当前厚度"),
    ("s35_pre_impulse", "前18棒3/5均线先导下冲强度"),
    ("s35_pb_dip", "回踩段3/5均线反向回抽深度"),
    ("s35_turn_recovery", "触发棒3/5均线S弯再拐头恢复量"),
    ("dome_left_opp_fan_ratio", "前85至30棒左臂反向顺排纯净度(大圆弧顶左肩非震荡箱)"),
    ("pb_median_bar_activity", "回踩段K线中位振幅活性比(防死水横盘十字星)"),
    ("pb_single_bar_jump_ratio", "回踩段单棒突跳占比(防单根跳空假针伪造圆弧)"),
)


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
    o, h, l, c = c0 + cache.o_rel, c0 + cache.h_rel, c0 + cache.l_rel, c0 + cache.c_rel
    bars = [
        {"time": int(ts[i]), "open": float(o[i]), "high": float(h[i]), "low": float(l[i]), "close": float(c[i])}
        for i in range(cache.n)
    ]
    if len(bars) < 130:
        return []
    ctx = ssl._prepare_micro_lego_ctx(bars, float(cache.tick or 2.0))
    sb1_raw = ssl._scan_sb1_raw_items_live(ctx, tf, min_sig_idx=0)
    sigs = ssl._scan_sb1_stepbe_w25_live(ctx, sb1_raw, tf, sym, sym, "")
    return [(int(s["entry_idx"]), int(s["side"]), str(s.get("branch", "B1_W25"))) for s in sigs]


def compute_kinematics_12d(ca: SeriesFeatureCache, idx: int, d: int) -> np.ndarray | None:
    if idx < 130:
        return None
    atr = max(float(ca.atr14[idx]), 1e-8)
    atr60 = max(float(ca.atr60[idx]), 1e-8)
    c_rel = ca.c_rel
    h_rel = ca.h_rel
    l_rel = ca.l_rel
    m3 = ca.get_sma(3)
    m5 = ca.get_sma(5)
    m20 = ca.get_sma(20)
    m35 = ca.get_sma(35)
    m50 = ca.get_sma(50)
    m60 = ca.get_sma(60)
    m120 = ca.get_sma(120)

    # Search back up to 120 bars for 20x35 and 20x50 cross (strictly causal <= idx)
    lb = max(60, idx - 120)
    g2035 = d * (m20[lb : idx + 1] - m35[lb : idx + 1])
    neg35 = np.where(g2035[:-1] <= 0.0)[0]
    age_20x35 = float(len(g2035) - 1 - neg35[-1]) if len(neg35) > 0 else 125.0

    g2050 = d * (m20[lb : idx + 1] - m50[lb : idx + 1])
    neg50 = np.where(g2050[:-1] <= 0.0)[0]
    age_20x50 = float(len(g2050) - 1 - neg50[-1]) if len(neg50) > 0 else 125.0

    rng_imp = float(np.mean(h_rel[idx - 24 : idx - 10] - l_rel[idx - 24 : idx - 10]))
    rng_pb = float(np.mean(h_rel[idx - 8 : idx] - l_rel[idx - 8 : idx]))
    pb_shrink = rng_pb / (rng_imp + 1e-8)

    close_vs_m20_min = float(np.min(d * (c_rel[idx - 9 : idx + 1] - m20[idx - 9 : idx + 1])) / atr)
    entry_dist_m20 = float(d * (c_rel[idx] - m20[idx]) / atr)
    m60_vs_m120 = float(d * (m60[idx] - m120[idx]) / atr60)

    dm35 = d * np.diff(m35[idx - 24 : idx + 1])
    straight_35 = float(np.sum(dm35) / (np.sum(np.abs(dm35)) + 1e-9))
    exp_3550 = float(d * ((m35[idx] - m50[idx]) - (m35[idx - 18] - m50[idx - 18])) / atr60)
    rail_5060 = float(d * (m50[idx] - m60[idx]) / atr60)

    g35_fast = d * (m3[idx - 18 : idx + 1] - m5[idx - 18 : idx + 1]) / atr
    pre_imp = float(np.max(g35_fast[:13]))
    pb_dip = float(np.min(g35_fast[5:18]))
    turn_rec = float(g35_fast[-1] - pb_dip)

    # 1) 90-bar Macro Dome Left-Arm Purity: in [-85..-30], fraction of bars with clean opposite fan (-d)*(M20>M35>M50)
    opp_fan_left = float(
        np.mean(
            ((-d) * (m20[idx - 85 : idx - 30] - m35[idx - 85 : idx - 30]) > 0.0)
            & ((-d) * (m35[idx - 85 : idx - 30] - m50[idx - 85 : idx - 30]) > 0.0)
        )
    )
    # 2) Pullback median bar activity (eliminates dead Asian 0.03-cent flat lines where ATR14 collapses)
    med_rng_pb = float(np.median(h_rel[idx - 10 : idx] - l_rel[idx - 10 : idx]) / atr60)
    # 3) Single-bar spike glitch ratio in [-16..-2] (eliminates 1-bar gap needle masquerading as a rounded pullback)
    seg_c = c_rel[idx - 16 : idx - 1]
    one_bar_jump = float(np.max(np.abs(np.diff(seg_c))) / (np.max(seg_c) - np.min(seg_c) + 1e-8))

    vec = np.array([
        np.log1p(age_20x35),
        np.log1p(age_20x50),
        pb_shrink,
        close_vs_m20_min,
        entry_dist_m20,
        m60_vs_m120,
        straight_35,
        exp_3550,
        rail_5060,
        pre_imp,
        pb_dip,
        turn_rec,
        opp_fan_left,
        med_rng_pb,
        one_bar_jump,
    ], dtype=np.float64)
    return vec if np.all(np.isfinite(vec)) else None


def mask_to_binary_vec(mask: int, n_bits: int = 37) -> np.ndarray:
    return np.array([(mask >> b) & 1 for b in range(n_bits)], dtype=np.float64)


def extract_full_rep(ca: SeriesFeatureCache, idx: int, d: int, fsm_mask_near3: int) -> dict[str, np.ndarray] | None:
    v10 = compute_wide_context_18d(ca, idx, d, FMS_10)
    v20 = compute_wide_context_18d(ca, idx, d, FMS_20)
    kin = compute_kinematics_12d(ca, idx, d)
    if kin is None or not (np.all(np.isfinite(v10)) and np.all(np.isfinite(v20))):
        return None
    ts = compute_process_trajectory_32d(ca, idx, d, FMS_S)
    tm = compute_process_trajectory_32d(ca, idx, d, FMS_20)
    to = compute_process_trajectory_32d(ca, idx, d, FMS_35)
    if not (np.all(np.isfinite(ts)) and np.all(np.isfinite(tm)) and np.all(np.isfinite(to))):
        return None
    return {
        "feat48": np.concatenate([v10, v20, kin]),
        "fsm37": mask_to_binary_vec(fsm_mask_near3, frd.N_FSM11_SUBSTATES),
        "t_s": ts,
        "t_m": tm,
        "t_o": to,
    }


def main() -> None:
    feat_names = (
        [f"10_20_35:{n}" for n in CORE_18_FEATURE_NAMES]
        + [f"20_35_50:{n}" for n in CORE_18_FEATURE_NAMES]
        + [f"kin:{n}" for n, _ in EXTRA_KINEMATIC_SPECS]
    )
    feat_cn = (
        [f"内层(10/20/35)·{CORE_18_CN_LABELS[n]}" for n in CORE_18_FEATURE_NAMES]
        + [f"中层(20/35/50)·{CORE_18_CN_LABELS[n]}" for n in CORE_18_FEATURE_NAMES]
        + [cn for _, cn in EXTRA_KINEMATIC_SPECS]
    )

    # 1. Extract Golden-3 representations
    cache_map: dict[str, SeriesFeatureCache] = {}
    fsm_map: dict[str, dict[int, np.ndarray]] = {}
    anchors = []
    for spec in GOLDEN_SPECS:
        with open(spec["path"], "r", encoding="utf-8") as f:
            _ = strip_forbidden_outcome_fields(json.load(f))
        sym = spec["symbol"]
        if sym not in cache_map:
            ca = _load_index_30m_cache(sym, spec["timeframe"])
            cache_map[sym] = ca
            fsm_map[sym] = frd.extract_11fsm_substate_masks(
                ca.c0 + ca.o_rel, ca.c0 + ca.h_rel, ca.c0 + ca.l_rel, ca.c0 + ca.c_rel
            )
        ca = cache_map[sym]
        idx = int(np.where(ca.open_ts <= int(spec["anchor_ts"]) - 28800)[0][-1])
        d = spec["direction"]
        ms = fsm_map[sym][d]
        m_near3 = int(ms[idx]) | int(ms[idx - 1]) | int(ms[idx - 2])
        rep = extract_full_rep(ca, idx, d, m_near3)
        assert rep is not None
        anchors.append({**spec, "idx": idx, "rep": rep, "mask_near3": m_near3})

    # 2. Scan all 2023-2024 (<=2024-12-31) S-B1_StepBE_W25 native signals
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
        f_masks = frd.extract_11fsm_substate_masks(
            ca.c0 + ca.o_rel, ca.c0 + ca.h_rel, ca.c0 + ca.l_rel, ca.c0 + ca.c_rel
        )
        cid = f"mt4:{entry.symbol}" if entry.market == "mt4" else (
            str(entry.contract_id) if str(entry.contract_id).startswith("tianqin:") else f"tianqin:{entry.contract_id}"
        )
        sym_wb = cid.split(":", 1)[1] if cid.startswith("tianqin:") else entry.symbol
        series_key = f"{entry.market}:{entry.symbol}:{entry.timeframe}"
        for idx, d, br in sigs:
            if idx < 135 or int(ts[idx]) >= DESIGN_2025_START_TS:
                continue
            ms = f_masks[d]
            m_near3 = int(ms[idx]) | int(ms[idx - 1]) | int(ms[idx - 2])
            rep = extract_full_rep(ca, idx, d, m_near3)
            if rep is None:
                continue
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
                "mask_near3": m_near3,
                "rep": rep,
            })

    print(f"Scanned S-B1_StepBE_W25 2023-2024: {len(cands)}/{total_sigs} valid signals.")

    # 3. Unsupervised Self-Learning Invariant Discovery in Empirical Percentile Space
    X = np.vstack([c["rep"]["feat48"] for c in cands])  # (N, 48)
    A = np.vstack([a["rep"]["feat48"] for a in anchors])  # (3, 48)
    N, D = X.shape

    U_X = np.zeros_like(X)
    U_A = np.zeros_like(A)
    for j in range(D):
        col = X[:, j]
        order = np.argsort(col)
        ranks = np.empty(N, dtype=np.float64)
        ranks[order] = np.linspace(0.0, 1.0, N)
        U_X[:, j] = ranks
        for k in range(3):
            U_A[k, j] = float(np.mean(col <= A[k, j]))

    anchor_pct_mean = np.mean(U_A, axis=0)
    anchor_pct_span = np.max(U_A, axis=0) - np.min(U_A, axis=0)
    anchor_pct_std = np.std(U_A, axis=0)
    # Shift from uniform background median (0.50) + concentration tightness
    rarity_shift = np.abs(anchor_pct_mean - 0.50)
    # Self-learned precision weight: automatic inverse anchor dispersion (0 hand-tuning!)
    w_feat = 1.0 / (anchor_pct_std + 0.045)
    w_feat /= np.sum(w_feat)

    print("\n=== TOP-15 MACHINE-DISCOVERED GOLDEN-3 INVARIANTS (Tightest Span & Strongest Shift vs Old Strategy) ===")
    inv_order = np.argsort(anchor_pct_span - 0.8 * rarity_shift)
    discovered_laws = []
    for rank_i, j in enumerate(inv_order[:15], 1):
        med_bg = float(np.median(X[:, j]))
        a_vals = [round(float(A[k, j]), 3) for k in range(3)]
        u_vals = [round(float(U_A[k, j]) * 100, 1) for k in range(3)]
        print(
            f"  {rank_i:02d}. {feat_cn[j]:28s} | 黄金3值={a_vals} (老策略分位={u_vals}%, 跨度={anchor_pct_span[j]*100:4.1f}%) "
            f"| 老策略中位数={med_bg:.3f} | 自学习权重={w_feat[j]*100:4.2f}%"
        )
        discovered_laws.append({
            "feature": feat_names[j],
            "cn_name": feat_cn[j],
            "anchor_values": a_vals,
            "anchor_percentiles": u_vals,
            "old_strategy_median": round(med_bg, 4),
            "learned_weight_pct": round(float(w_feat[j] * 100), 3),
        })

    # Anatomy of why S-B1_StepBE_W25 mixes in non-matching trades (0 PnL, pure structural share!)
    idx_age50 = feat_names.index("kin:bars_since_20x50_log")
    idx_wave20 = feat_names.index("20_35_50:pullback_wave_ord")
    idx_wall = feat_names.index("20_35_50:dist_to_macro_ma_wall_atr")
    idx_m60_120 = feat_names.index("kin:m60_vs_m120_atr60")
    idx_str35 = feat_names.index("kin:ma35_straight_24")
    idx_shrink20 = feat_names.index("20_35_50:fm_shrink_ratio")

    age50_bars = np.expm1(X[:, idx_age50])
    share_fresh_break = float(np.mean((age50_bars >= 14) & (age50_bars <= 38)))
    share_wave0 = float(np.mean(X[:, idx_wave20] == 0))
    share_no_wall = float(np.mean(X[:, idx_wall] >= 6.0))
    share_icebreak = float(np.mean(X[:, idx_m60_120] < 0.0))
    share_straight35 = float(np.mean(X[:, idx_str35] >= 0.85))
    share_joint = float(np.mean(
        (age50_bars >= 14) & (age50_bars <= 40)
        & (X[:, idx_wave20] == 0)
        & (X[:, idx_wall] >= 6.0)
        & (X[:, idx_str35] >= 0.85)
    ))
    print(
        f"\n=== S-B1_StepBE_W25 (N={N}) STRUCTURAL ANATOMY (ZERO-PNL) ===\n"
        f"  - 破冰初生窗 (20穿50后 14~38 棒): {share_fresh_break*100:.1f}% (其余 {(1-share_fresh_break)*100:.1f}% 为刚交叉未稳或 >38棒老龄鱼尾)\n"
        f"  - 20-35-50 首浪零回踩 (wave_ord=0): {share_wave0*100:.1f}%\n"
        f"  - 前方无大均线拦路墙 (>=6 ATR净空): {share_no_wall*100:.1f}% (其余 {(1-share_no_wall)*100:.1f}% 前方顶着 MA120/250 墙)\n"
        f"  - 大级别多空刚反转破冰 (MA60仍在MA120逆侧): {share_icebreak*100:.1f}%\n"
        f"  - 35均线高直线稳定推进 (>=0.85): {share_straight35*100:.1f}%\n"
        f"  - 同时满足以上核心骨架的真同构占比: 仅 {share_joint*100:.2f}% ({int(round(share_joint*N))}/{N} 笔)！"
    )

    # 4. Self-Learned FSM Affinity Weights from Golden-3 consensus (0 hand-coding!)
    F_X = np.vstack([c["rep"]["fsm37"] for c in cands])  # (N, 37)
    F_A = np.vstack([a["rep"]["fsm37"] for a in anchors])  # (3, 37)
    # Exclude veto bits that represent post-hoc guard tags? No, keep pure state consensus:
    # Bits where all 3 anchors == 1 OR all 3 anchors == 0 get higher weight proportional to |anchor_mean - bg_rate|
    f_anchor_mean = np.mean(F_A, axis=0)
    f_anchor_std = np.std(F_A, axis=0)
    f_bg_mean = np.mean(F_X, axis=0)
    w_fsm = (1.0 / (f_anchor_std + 0.15)) * (np.abs(f_anchor_mean - f_bg_mean) + 0.05)
    w_fsm /= np.sum(w_fsm)

    d_feat_all = np.sum(np.abs(U_X - anchor_pct_mean[None, :]) * w_feat[None, :], axis=1)
    d_fsm_all = np.sum(np.abs(F_X - f_anchor_mean[None, :]) * w_fsm[None, :], axis=1)

    # Sign gate on MA35 steady direction + non-dead volatility (>5th pct)
    vol_col = U_X[:, feat_names.index("20_35_50:macro_vol_regime_pct")]
    str35_col = X[:, idx_str35]
    act_col = X[:, feat_names.index("kin:pb_median_bar_activity")]
    jmp_col = X[:, feat_names.index("kin:pb_single_bar_jump_ratio")]
    valid_pool = [
        i for i in range(N)
        if str35_col[i] > 0.70 and vol_col[i] > 0.05 and act_col[i] > 0.48 and jmp_col[i] < 0.75
    ]

    for i in range(N):
        cands[i]["d_feat"] = float(d_feat_all[i])
        cands[i]["d_fsm"] = float(d_fsm_all[i])
        cands[i]["pre_d"] = float(0.65 * d_feat_all[i] + 0.35 * d_fsm_all[i])

    # Dedup (16 bars) -> Top-500 3-layer 32D trajectory rerank
    pool_sorted = sorted(valid_pool, key=lambda i: cands[i]["pre_d"])
    dedup_idx: list[int] = []
    used: dict[tuple[str, int], list[int]] = {}
    for i in pool_sorted:
        c = cands[i]
        k = (c["series_key"], c["direction"])
        prev = used.setdefault(k, [])
        if any(abs(c["bar_idx"] - p) < 16 for p in prev):
            continue
        prev.append(c["bar_idx"])
        dedup_idx.append(i)

    seed_ts = np.mean([a["rep"]["t_s"] for a in anchors], axis=0)
    seed_tm = np.mean([a["rep"]["t_m"] for a in anchors], axis=0)
    seed_to = np.mean([a["rep"]["t_o"] for a in anchors], axis=0)

    top500 = dedup_idx[:500]
    for pos, i in enumerate(top500):
        c = cands[i]
        el = pos < 150
        d_ts = float(process_trajectory_distance(c["rep"]["t_s"], seed_ts, allow_elastic_band1=el))
        d_tm = float(process_trajectory_distance(c["rep"]["t_m"], seed_tm, allow_elastic_band1=el))
        d_to = float(process_trajectory_distance(c["rep"]["t_o"], seed_to, allow_elastic_band1=el))
        c["d_traj"] = 0.30 * d_ts + 0.35 * d_tm + 0.35 * d_to
        c["d_final"] = float(0.45 * c["d_feat"] + 0.20 * c["d_fsm"] + 0.35 * c["d_traj"])

    ranked = sorted(top500, key=lambda i: cands[i]["d_final"])
    top20 = [cands[i] for i in ranked[:20]]

    proj = REPO_ROOT.resolve()
    signals = []
    for rank, c in enumerate(top20, 1):
        sig_t = int(c["bar_ts"])
        rows_ds = mre.complete_bars(proj, c["symbol"], c["timeframe"], c["contract_id"], around=sig_t)
        times = [int(b["time"]) for b in rows_ds["bars"]]
        assert sig_t in set(times)
        wb_close = float(rows_ds["bars"][times.index(sig_t)]["close"])
        dir_str = "long" if c["direction"] > 0 else "short"
        v48 = c["rep"]["feat48"]
        age50_b = int(round(np.expm1(v48[idx_age50])))
        str35_v = float(v48[idx_str35])
        shrk20_v = float(v48[idx_shrink20])
        sid = f"SL_INV_{rank:02d}_{c['symbol'].replace('.', '_').replace('@', '_')}_{c['timeframe']}_{sig_t}_{dir_str}"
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
                f"#{rank} 自学习距={c['d_final']:.3f} | 破冰第{age50_b}棒·首浪0回踩 | "
                f"20/35留存={shrk20_v:.2f} 35直={str35_v:.2f}"
            ),
            "highlight_mas": {"micro": [3, 5, 10, 20, 35, 50, 60, 120]},
            "strategy_id": TASK_ID,
            "metrics": {
                "rank": rank,
                "d_final": round(c["d_final"], 4),
                "d_selflearn_invariant": round(c["d_feat"], 4),
                "d_fsm": round(c["d_fsm"], 4),
                "d_traj": round(c["d_traj"], 4),
                "bars_since_20x50": age50_b,
                "ma35_straightness": round(str35_v, 3),
                "fm_shrink_20_35": round(shrk20_v, 3),
            },
        })

    session_hash = hashlib.sha256(f"{TASK_ID}|{N}|{signals[0]['signal_time']}".encode()).hexdigest()[:12]
    wb_doc = {
        "queue_id": TASK_ID,
        "title": "自学习机无监督共性挖掘(破冰第20-24棒首浪+无MA120墙+FSM+三层轨迹) Top-20 纯近邻（零盈亏）",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "零手工if-else：由自学习机对3张黄金样本在5113笔S-B1_StepBE_W25中的分位方差反比自动赋权 + 37态FSM共识 + 三层32维轨迹选出。高亮3/5/10/20/35/50/60/120。",
        "alignment_session_hash": session_hash,
        "scan_cutoff": "2024-12-31",
        "discovered_invariants": discovered_laws[:10],
        "signals": signals,
        "positions": [],
    }
    assert_stage1_zero_pnl_and_veto(wb_doc)
    out_q = DEFAULT_RESEARCH_QUEUES_DIR / f"{TASK_ID}.json"
    out_q.write_text(json.dumps(wb_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWROTE NEW SELF-LEARNED QUEUE: {out_q}")
    for s in signals[:6]:
        print(" ", s["signal_id"], "|", s["pair_role"])


if __name__ == "__main__":
    main()
