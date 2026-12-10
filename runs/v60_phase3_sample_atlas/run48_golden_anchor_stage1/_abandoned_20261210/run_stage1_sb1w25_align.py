"""Stage 1 Zero-PnL Golden-Anchor Alignment for S-B1_W25 (SOP v3.1, Channel A).

Fixes applied after ZPJ review:
1. Uses exact native strategy `S-B1_W25` (`A1_SingleChart_River x B2_SB1 (B1_FixOppK_MA35) x C1_W25`)
   from `live_monitor/shadow_strategy_ledger.py` instead of `run48/run.py`.
2. Scans `futures_index` (`tianqin:KQ.i@<EXCH>.<SYM>`) from `market-data/tq-pro-archive/session_bars/futures_index/`
   plus MT4 (`mt4:XAUUSD`, `mt4:OILUSD`) so 100% of cards open cleanly in Workbench (Constitution Rule 11).
3. Combines BOTH `(10, 20, 35)` (MA10 pullback-end evidence) and `(20, 35, 50)` (trend backbone)
   18D wide context + 32D causal process trajectories, and highlights `[10, 20, 35, 50, 60]` on Workbench cards.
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

from live_monitor import shadow_strategy_ledger as ssl
from quant_lib.self_learner.data_guard import DESIGN_2025_START_TS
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

TASK_ID = "sb1w25_golden_30m_10203550_stage1"
FMS_FAST = (10, 20, 35)
FMS_MAIN = (20, 35, 50)
TRAJ_W = 48
OUT_DIR = Path(__file__).resolve().parent

GOLDEN_SPECS = [
    {
        "id": "S-0837",
        "path": REPO_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0837.json",
        "contract_id": "tianqin:KQ.i@CZCE.OI",
        "symbol": "KQ.i@CZCE.OI",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796682600,
    },
    {
        "id": "S-0839",
        "path": REPO_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0839.json",
        "contract_id": "tianqin:KQ.i@SHFE.sp",
        "symbol": "KQ.i@SHFE.sp",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796652900,
    },
    {
        "id": "live_KQ_i_SHFE_sp_30m_1796642100_short",
        "path": REPO_ROOT / "strategy-research-v2/MR-模型复盘/run48_D3_Minimal_Combo_F2_anti_chop_X2_stag48_unlim_runner_Safe_Pyramiding/cards/live_KQ_i_SHFE_sp_30m_1796642100_short.json",
        "contract_id": "tianqin:KQ.i@SHFE.sp",
        "symbol": "KQ.i@SHFE.sp",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796642100,
    },
]


def fmt_bjt(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def _load_index_30m_cache(symbol: str, timeframe: str = "30m") -> SeriesFeatureCache:
    folder = symbol.replace("KQ.i@", "").replace(".", "_")
    pq = REPO_ROOT / "market-data" / "tq-pro-archive" / "session_bars" / "futures_index" / folder / f"{timeframe}.parquet"
    if not pq.is_file():
        raise FileNotFoundError(f"Missing index parquet: {pq}")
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


def load_golden_anchors() -> list[dict[str, Any]]:
    results = []
    cache_map: dict[str, SeriesFeatureCache] = {}
    sig_map: dict[str, list[tuple[int, int, str]]] = {}
    for spec in GOLDEN_SPECS:
        with open(spec["path"], "r", encoding="utf-8") as f:
            _ = strip_forbidden_outcome_fields(json.load(f))
        sym = spec["symbol"]
        if sym not in cache_map:
            cache_map[sym] = _load_index_30m_cache(sym, spec["timeframe"])
            # Run S-B1_W25 on last 500 bars for fast anchor verification
            c_full = cache_map[sym]
            s0 = max(0, c_full.n - 500)
            c_sub = SeriesFeatureCache.from_arrays(
                open_ts=c_full.open_ts[s0:],
                close_ts=c_full.close_ts[s0:],
                open_p=c_full.c0 + c_full.o_rel[s0:],
                high_p=c_full.c0 + c_full.h_rel[s0:],
                low_p=c_full.c0 + c_full.l_rel[s0:],
                close_p=c_full.c0 + c_full.c_rel[s0:],
                symbol=sym,
                timeframe=spec["timeframe"],
                tf_seconds=1800,
                tick=2.0,
            )
            sub_sigs = run_sb1w25_signals(c_sub, sym, spec["timeframe"])
            sig_map[sym] = [(s0 + idx, d, br) for (idx, d, br) in sub_sigs]

        cache = cache_map[sym]
        ts = np.asarray(cache.open_ts, dtype=np.int64)
        # Workbench domestic sample timestamps are BJT-as-UTC (+28800s vs real UTC open_ts in tq-pro-archive)
        anchor_ts = int(spec["anchor_ts"]) - 28800
        idx_candidates = np.where(ts <= anchor_ts)[0]
        anchor_idx = int(idx_candidates[-1])

        v18_fast = compute_wide_context_18d(cache, anchor_idx, spec["direction"], FMS_FAST)
        v18_main = compute_wide_context_18d(cache, anchor_idx, spec["direction"], FMS_MAIN)
        t32_fast = compute_process_trajectory_32d(cache, anchor_idx, spec["direction"], FMS_FAST)
        t32_main = compute_process_trajectory_32d(cache, anchor_idx, spec["direction"], FMS_MAIN)

        near_hits = [
            {"offset_bars": int(si - anchor_idx), "bar_ts": int(ts[si]), "bar_bjt": fmt_bjt(int(ts[si])), "branch": br}
            for (si, sd, br) in sig_map[sym]
            if sd == spec["direction"] and abs(si - anchor_idx) <= 5
        ]
        results.append(
            {
                "id": spec["id"],
                "symbol": sym,
                "contract_id": spec["contract_id"],
                "timeframe": spec["timeframe"],
                "direction": spec["direction"],
                "anchor_ts": int(ts[anchor_idx]),
                "anchor_bjt": fmt_bjt(int(ts[anchor_idx])),
                "v18_fast": v18_fast,
                "v18_main": v18_main,
                "t32_fast": t32_fast,
                "t32_main": t32_main,
                "sb1w25_hit_within_5bars": len(near_hits) > 0,
                "sb1w25_near_hits": near_hits,
            }
        )
    return results


def main() -> None:
    print("[1/4] Verifying 3 golden anchors with native S-B1_W25 (MA10/20/35 + MA20/35/50)...")
    anchors = load_golden_anchors()
    for a in anchors:
        print(
            f"  Golden {a['id']} | {a['symbol']} 30m dir={a['direction']} "
            f"| t*={a['anchor_bjt']} | S-B1_W25_hit(|j|<=5)={a['sb1w25_hit_within_5bars']} {a['sb1w25_near_hits']}"
        )

    seed_v18_fast = np.nanmean(np.vstack([a["v18_fast"] for a in anchors]), axis=0)
    seed_v18_main = np.nanmean(np.vstack([a["v18_main"] for a in anchors]), axis=0)
    seed_t32_fast = np.nanmean(np.vstack([a["t32_fast"] for a in anchors]), axis=0)
    seed_t32_main = np.nanmean(np.vstack([a["t32_main"] for a in anchors]), axis=0)

    print("[2/4] Loading <= 2024-12-31 compact OHLC table (dev_2y, 30m, futures_index + MT4 only for Workbench)...")
    table = build_or_load_compact_bar_base_table(
        window_mode="dev_2y",
        timeframes=("30m",),
        include_index=True,
        include_contracts=False,
        include_mt4=True,
    )
    print(f"  Loaded {len(table.entries)} Workbench-openable 30m series in dev_2y (2023-2024)")

    raw_candidates: list[dict[str, Any]] = []
    total_sigs = 0
    for entry in table.entries:
        cache = entry.cache
        ts = np.asarray(cache.open_ts, dtype=np.int64)
        assert_no_post_2024_timestamps(ts, context=f"stage1:{entry.symbol}:{entry.source_kind}")
        sigs = run_sb1w25_signals(cache, entry.symbol, entry.timeframe)
        total_sigs += len(sigs)
        if not sigs:
            continue

        cid = str(entry.contract_id)
        if entry.market == "mt4":
            cid = f"mt4:{entry.symbol}"
        elif not cid.startswith("tianqin:"):
            cid = f"tianqin:{cid}"

        series_key = f"{entry.market}:{entry.source_kind}:{entry.symbol}:{entry.timeframe}"
        for idx, d, br in sigs:
            if idx < max(FMS_MAIN[2] + 5, TRAJ_W + 5):
                continue
            if int(ts[idx]) >= DESIGN_2025_START_TS:
                continue
            v_fast = compute_wide_context_18d(cache, idx, d, FMS_FAST)
            v_main = compute_wide_context_18d(cache, idx, d, FMS_MAIN)
            if not (np.all(np.isfinite(v_fast)) and np.all(np.isfinite(v_main))):
                continue
            raw_candidates.append(
                {
                    "series_key": series_key,
                    "market": entry.market,
                    "source_kind": entry.source_kind,
                    "symbol": entry.symbol,
                    "contract_id": cid,
                    "timeframe": entry.timeframe,
                    "bar_idx": int(idx),
                    "bar_ts": int(ts[idx]),
                    "bar_bjt": fmt_bjt(int(ts[idx])),
                    "direction": int(d),
                    "branch": br,
                    "v_fast": v_fast,
                    "v_main": v_main,
                    "cache_ref": cache,
                }
            )

    print(f"[3/4] S-B1_W25 native 30m signals in 2023-2024: total={total_sigs}, valid={len(raw_candidates)}")
    if not raw_candidates:
        raise RuntimeError("No valid S-B1_W25 native signals found.")

    V_fast = np.vstack([c["v_fast"] for c in raw_candidates])
    V_main = np.vstack([c["v_main"] for c in raw_candidates])
    V_both = np.hstack([V_fast, V_main])
    seed_both = np.concatenate([seed_v18_fast, seed_v18_main])

    n_cand, n_feat = V_both.shape
    ranks = np.zeros_like(V_both)
    seed_ranks = np.zeros(n_feat, dtype=np.float64)
    for j in range(n_feat):
        col = V_both[:, j]
        order = np.argsort(col)
        r = np.empty(n_cand, dtype=np.float64)
        r[order] = np.linspace(0.0, 1.0, n_cand)
        ranks[:, j] = r
        seed_ranks[j] = float(np.mean(col <= seed_both[j]))
    d_wide_all = np.mean(np.abs(ranks - seed_ranks[None, :]), axis=1)

    slope_idx = CORE_18_FEATURE_NAMES.index("f_slope_norm")
    curv_idx = CORE_18_FEATURE_NAMES.index("f_curv_norm")
    seed_slope = float(seed_v18_main[slope_idx])
    seed_curv = float(seed_v18_main[curv_idx])

    passed_sign_indices: list[int] = []
    for i, c in enumerate(raw_candidates):
        c["d_wide_quantile"] = float(d_wide_all[i])
        ok_slope = (float(c["v_main"][slope_idx]) * seed_slope) >= -1e-6
        ok_curv = True if abs(seed_curv) < 0.12 else ((float(c["v_main"][curv_idx]) * seed_curv) >= -0.05)
        if ok_slope and ok_curv:
            passed_sign_indices.append(i)

    passed_sorted = sorted(passed_sign_indices, key=lambda i: raw_candidates[i]["d_wide_quantile"])
    dedup_indices: list[int] = []
    used_bars: dict[tuple[str, int], list[int]] = {}
    for i in passed_sorted:
        c = raw_candidates[i]
        k = (c["series_key"], c["direction"])
        prev = used_bars.setdefault(k, [])
        if any(abs(c["bar_idx"] - p) < 12 for p in prev):
            continue
        prev.append(c["bar_idx"])
        dedup_indices.append(i)

    top500_indices = dedup_indices[:500]
    for rank_pos, i in enumerate(top500_indices):
        c = raw_candidates[i]
        t_fast = compute_process_trajectory_32d(c["cache_ref"], c["bar_idx"], c["direction"], FMS_FAST)
        t_main = compute_process_trajectory_32d(c["cache_ref"], c["bar_idx"], c["direction"], FMS_MAIN)
        el = rank_pos < 150
        d_tf = float(process_trajectory_distance(t_fast, seed_t32_fast, allow_elastic_band1=el))
        d_tm = float(process_trajectory_distance(t_main, seed_t32_main, allow_elastic_band1=el))
        d_traj = 0.50 * d_tf + 0.50 * d_tm
        c["d_traj"] = d_traj
        c["d_final"] = float(0.55 * d_traj + 0.45 * c["d_wide_quantile"])

    top500_ranked = sorted(top500_indices, key=lambda i: raw_candidates[i]["d_final"])
    top20 = [raw_candidates[i] for i in top500_ranked[:20]]

    noise_sorted = sorted(range(len(raw_candidates)), key=lambda i: raw_candidates[i]["d_wide_quantile"], reverse=True)
    noise_top10: list[dict[str, Any]] = []
    noise_used: dict[tuple[str, int], list[int]] = {}
    for i in noise_sorted:
        c = raw_candidates[i]
        k = (c["series_key"], c["direction"])
        prev = noise_used.setdefault(k, [])
        if any(abs(c["bar_idx"] - p) < 24 for p in prev):
            continue
        prev.append(c["bar_idx"])
        t_fast = compute_process_trajectory_32d(c["cache_ref"], c["bar_idx"], c["direction"], FMS_FAST)
        t_main = compute_process_trajectory_32d(c["cache_ref"], c["bar_idx"], c["direction"], FMS_MAIN)
        d_traj = 0.50 * float(process_trajectory_distance(t_fast, seed_t32_fast)) + 0.50 * float(process_trajectory_distance(t_main, seed_t32_main))
        c["d_traj"] = d_traj
        c["d_final"] = float(0.55 * d_traj + 0.45 * c["d_wide_quantile"])
        noise_top10.append(c)
        if len(noise_top10) >= 10:
            break

    d15 = top20[14]["d_final"] if len(top20) >= 15 else 1.0
    scarce_flag = bool(len(top20) < 15 or d15 > 0.38)
    session_hash = hashlib.sha256(
        f"{TASK_ID}|{len(raw_candidates)}|{top20[0]['bar_ts'] if top20 else 0}".encode()
    ).hexdigest()[:12]

    def _to_signal(c: dict[str, Any], rank: int, bucket: str) -> dict[str, Any]:
        bucket_cn = "同形态近邻" if bucket == "golden_twin_top20" else "S-B1_W25典型杂单"
        dir_str = "long" if c["direction"] > 0 else "short"
        # CompactBarBaseTable open_ts already matches Workbench display epoch (domestic=BJT-as-UTC, MT4=UTC)
        wb_ts = int(c["bar_ts"])
        sym_wb = c["contract_id"].split(":", 1)[1] if c["contract_id"].startswith("tianqin:") else c["symbol"]
        c_entry = float(c["cache_ref"].c0 + c["cache_ref"].c_rel[c["bar_idx"]])
        sid = f"SB1W25_S1_{bucket[:4].upper()}_{rank:02d}_{sym_wb.replace('.', '_').replace('@', '_')}_{c['timeframe']}_{wb_ts}_{dir_str}"
        return {
            "signal_id": sid,
            "symbol": sym_wb,
            "contract_id": c["contract_id"],
            "name": sym_wb,
            "timeframe": c["timeframe"],
            "micro_tf": c["timeframe"],
            "macro_tf": c["timeframe"],
            "signal_time": wb_ts,
            "direction": dir_str,
            "entry_price": round(c_entry, 4),
            "pair_role": f"#{rank} {bucket_cn} | 距={c['d_final']:.3f} | 均线10/20/35/50/60 | {c['branch']}",
            "highlight_mas": {"micro": [10, 20, 35, 50, 60]},
            "strategy_id": TASK_ID,
            "metrics": {
                "rank": int(rank),
                "bucket": bucket,
                "d_final": round(float(c["d_final"]), 4),
                "d_traj": round(float(c["d_traj"]), 4),
                "d_wide_quantile": round(float(c["d_wide_quantile"]), 4),
                "highlight_window_bars": TRAJ_W,
            },
        }

    signals = [_to_signal(c, idx + 1, "golden_twin_top20") for idx, c in enumerate(top20)] + [
        _to_signal(c, idx + 1, "sb1w25_typical_noise_top10") for idx, c in enumerate(noise_top10)
    ]

    wb_doc = {
        "queue_id": TASK_ID,
        "title": "S-B1_W25 黄金锚点 30m (10/20/35/50/60) 阶段 1 眼机对齐队列（零盈亏 · Top20近邻+Top10杂单）",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "SOP v3.1 阶段 1 物理零盈亏核图队列（<=2024-12-31，全指数+MT4，100%可点开）：前 20 条为同形态近邻，后 10 条为 S-B1_W25 典型杂单。",
        "alignment_session_hash": session_hash,
        "channel": "A_strategy_native_golden_anchor",
        "strategy": "S-B1_W25 (A1_SingleChart_River x B2_SB1 B1_FixOppK_MA35 x C1_W25)",
        "window_mode": "dev_2y",
        "scan_cutoff": "2024-12-31",
        "fms_scales": [list(FMS_FAST), list(FMS_MAIN)],
        "traj_window_bars": TRAJ_W,
        "fsm_preset_for_stage2": "core4_plus_native",
        "golden_anchors": [
            {
                "id": a["id"],
                "symbol": a["symbol"],
                "timeframe": a["timeframe"],
                "direction": "short" if a["direction"] < 0 else "long",
                "anchor_ts": a["anchor_ts"],
                "anchor_bjt": a["anchor_bjt"],
                "sb1w25_hit_within_5bars": a["sb1w25_hit_within_5bars"],
                "sb1w25_near_hits": a["sb1w25_near_hits"],
            }
            for a in anchors
        ],
        "funnel": {
            "total_sb1w25_native_signals": total_sigs,
            "valid_signals": len(raw_candidates),
            "passed_direction_sign_gates": len(passed_sign_indices),
            "after_causal_non_overlap_dedup": len(dedup_indices),
            "top500_32d_reranked": len(top500_indices),
            "d_final_rank15": round(float(d15), 4),
            "insufficient_true_twins": scarce_flag,
        },
        "signals": signals,
        "positions": [],
    }

    assert_stage1_zero_pnl_and_veto(wb_doc)

    DEFAULT_RESEARCH_QUEUES_DIR.mkdir(parents=True, exist_ok=True)
    queue_path = DEFAULT_RESEARCH_QUEUES_DIR / f"{TASK_ID}_alignment_queue.json"
    queue_path.write_text(json.dumps(wb_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # Remove old broken run48 queue file? No, Constitution Rule 10 says ask before deleting files. Keep it untouched.
    print(f"[4/4] SUCCESS! Zero-PnL queue written to: {queue_path}")
    print(f"  Session Hash: {session_hash} | signals={len(signals)} | first_cid={signals[0]['contract_id']}")
    print(f"  Funnel: {wb_doc['funnel']}")


if __name__ == "__main__":
    main()
