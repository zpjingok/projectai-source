"""Stage 1 Zero-PnL Golden-Anchor Alignment for run48 (SOP v3.1, Channel A).

Strictly enforces:
- <= 2024-12-31 historical scan boundary (0 consumption of OOT_2025 / Vault_2026)
- Zero PnL / Zero outcome / Zero qualitative veto words (verified by assert_stage1_zero_pnl_and_veto)
- Pure OHLC 18D wide context + 32D causal process trajectory at locked scale (20, 35, 50), W=48
- Constitution Rule 12: neighborhood tolerance (|j| <= 3 bars) for golden anchor hit verification
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from live_monitor import run_strategy_adapter as rsa
from quant_lib.self_learner.data_guard import DESIGN_2025_START_TS
from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import (
    build_or_load_compact_bar_base_table,
)
from quant_lib.self_learner.phase3_atlas.sample_atlas import assert_no_post_2024_timestamps
from quant_lib.self_learner.phase3_atlas.sample_loader import (
    MarketSeriesResolver,
    strip_forbidden_outcome_fields,
)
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

TASK_ID = "run48_golden_30m_203550_stage1"
FMS = (20, 35, 50)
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
        "anchor_ts": 1796682600,  # 2026-12-08 06:30 BJT (main_judgment_time)
    },
    {
        "id": "S-0839",
        "path": REPO_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0839.json",
        "contract_id": "tianqin:KQ.i@SHFE.sp",
        "symbol": "KQ.i@SHFE.sp",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796652900,  # 2026-12-07 22:15 BJT (main_judgment_time)
    },
    {
        "id": "live_KQ_i_SHFE_sp_30m_1796642100_short",
        "path": REPO_ROOT / "strategy-research-v2/MR-模型复盘/run48_D3_Minimal_Combo_F2_anti_chop_X2_stag48_unlim_runner_Safe_Pyramiding/cards/live_KQ_i_SHFE_sp_30m_1796642100_short.json",
        "contract_id": "tianqin:KQ.i@SHFE.sp",
        "symbol": "KQ.i@SHFE.sp",
        "timeframe": "30m",
        "direction": -1,
        "anchor_ts": 1796642100,  # 2026-12-07 19:15 BJT (signal_time)
    },
]


def fmt_bjt(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def cache_to_run48_bars(cache: SeriesFeatureCache, start: int = 0, end: int | None = None) -> list[dict[str, Any]]:
    end_i = cache.n if end is None else min(cache.n, end)
    c0 = float(cache.c0)
    ts = cache.open_ts
    o = cache.o_rel * c0
    h = cache.h_rel * c0
    l = cache.l_rel * c0
    c = cache.c_rel * c0
    return [
        {
            "time": int(ts[i]),
            "open": float(o[i]),
            "high": float(h[i]),
            "low": float(l[i]),
            "close": float(c[i]),
        }
        for i in range(start, end_i)
    ]


def run_run48_signals(mod: Any, bars: list[dict[str, Any]], tick_size: float = 2.0) -> list[tuple[int, int, str]]:
    if len(bars) < 80:
        return []
    prep = mod.prepare_series(bars)
    idx_map = {i: [i] for i in range(len(bars))}
    sigs = mod.generate_clean_signals(
        prep,
        prep,
        bars,
        bars,
        idx_map,
        entry_mode="D3_Minimal_Combo",
        sideways_filter="F2_anti_chop",
        tick_size=float(tick_size),
    )
    out: list[tuple[int, int, str]] = []
    seen: set[tuple[int, int]] = set()
    for s in sigs:
        idx = int(s.get("entry_idx", s.get("micro_idx", s.get("idx", -1))))
        d_raw = s.get("side", s.get("direction", s.get("dir", 0)))
        d = 1 if d_raw in (1, "long", "LONG", "+1") else (-1 if d_raw in (-1, "short", "SHORT", "-1") else 0)
        if idx < 0 or idx >= len(bars) or d == 0:
            continue
        if (idx, d) in seen:
            continue
        seen.add((idx, d))
        role = str(s.get("branch", s.get("pair_role", s.get("rule", "D3_Minimal_Combo"))))
        out.append((idx, d, role))
    return out


def _load_index_30m_cache(symbol: str, timeframe: str = "30m") -> SeriesFeatureCache:
    import pandas as pd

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


def load_golden_anchors(mod: Any) -> list[dict[str, Any]]:
    results = []
    cache_map: dict[str, SeriesFeatureCache] = {}
    for spec in GOLDEN_SPECS:
        with open(spec["path"], "r", encoding="utf-8") as f:
            _ = strip_forbidden_outcome_fields(json.load(f))
        sym = spec["symbol"]
        if sym not in cache_map:
            cache_map[sym] = _load_index_30m_cache(sym, spec["timeframe"])
        cache = cache_map[sym]

        ts = np.asarray(cache.open_ts, dtype=np.int64)
        anchor_ts = int(spec["anchor_ts"])
        idx_candidates = np.where(ts <= anchor_ts)[0]
        if len(idx_candidates) == 0:
            raise ValueError(f"No bars <= anchor_ts for {spec['id']}")
        anchor_idx = int(idx_candidates[-1])

        vec18 = compute_wide_context_18d(cache, anchor_idx, spec["direction"], FMS)
        traj32 = compute_process_trajectory_32d(cache, anchor_idx, spec["direction"], FMS)

        # Check run48 hit within |j| <= 3 bar neighborhood (Constitution Rule 12)
        end_chk = min(cache.n, anchor_idx + 4)
        start_chk = max(0, anchor_idx - 250)
        sub_bars = cache_to_run48_bars(cache, start=start_chk, end=end_chk)
        sub_sigs = run_run48_signals(mod, sub_bars, tick_size=float(cache.tick or 2.0))
        local_anchor = anchor_idx - start_chk
        near_hits = [
            {
                "offset_bars": int(si - local_anchor),
                "bar_ts": int(ts[start_chk + si]),
                "bar_bjt": fmt_bjt(int(ts[start_chk + si])),
                "role": role,
            }
            for (si, sd, role) in sub_sigs
            if sd == spec["direction"] and abs(si - local_anchor) <= 3
        ]

        results.append(
            {
                "id": spec["id"],
                "symbol": spec["symbol"],
                "contract_id": spec["contract_id"],
                "timeframe": spec["timeframe"],
                "direction": spec["direction"],
                "anchor_ts": int(ts[anchor_idx]),
                "anchor_bjt": fmt_bjt(int(ts[anchor_idx])),
                "vec18": vec18,
                "traj32": traj32,
                "run48_hit_within_3bars": len(near_hits) > 0,
                "run48_near_hits": near_hits,
            }
        )
    return results


def main() -> None:
    mod, run48_path = rsa.load_run_module("48")
    print(f"[1/4] Loaded run48 from {run48_path}")

    anchors = load_golden_anchors(mod)
    for a in anchors:
        print(
            f"  Golden {a['id']} | {a['symbol']} {a['timeframe']} dir={a['direction']} "
            f"| t*={a['anchor_bjt']} | run48_hit(|j|<=3)={a['run48_hit_within_3bars']} {a['run48_near_hits']}"
        )

    seed_vec18 = np.nanmean(np.vstack([a["vec18"] for a in anchors]), axis=0)
    seed_traj32 = np.nanmean(np.vstack([a["traj32"] for a in anchors]), axis=0)

    print("[2/4] Loading <= 2024-12-31 compact OHLC bar table (dev_2y, 30m)...")
    table = build_or_load_compact_bar_base_table(
        window_mode="dev_2y",
        timeframes=("30m",),
        include_index=True,
        include_contracts=True,
        include_mt4=True,
    )
    print(f"  Loaded {len(table.entries)} 30m series in dev_2y (2023-2024)")

    raw_candidates: list[dict[str, Any]] = []
    total_run48_sigs = 0
    for entry in table.entries:
        cache = entry.cache
        ts = np.asarray(cache.open_ts, dtype=np.int64)
        assert_no_post_2024_timestamps(ts, context=f"stage1:{entry.symbol}:{entry.source_kind}")
        bars = cache_to_run48_bars(cache)
        sigs = run_run48_signals(mod, bars, tick_size=float(cache.tick or 2.0))
        total_run48_sigs += len(sigs)
        if not sigs:
            continue

        series_key = f"{entry.market}:{entry.source_kind}:{entry.symbol}:{entry.timeframe}"
        for idx, d, role in sigs:
            if idx < max(FMS[2] + 5, TRAJ_W + 5):
                continue
            if int(ts[idx]) >= DESIGN_2025_START_TS:
                continue
            v18 = compute_wide_context_18d(cache, idx, d, FMS)
            if not np.all(np.isfinite(v18)):
                continue
            raw_candidates.append(
                {
                    "series_key": series_key,
                    "source_kind": entry.source_kind,
                    "symbol": entry.symbol,
                    "contract_id": entry.contract_id,
                    "timeframe": entry.timeframe,
                    "bar_idx": int(idx),
                    "bar_ts": int(ts[idx]),
                    "bar_bjt": fmt_bjt(int(ts[idx])),
                    "direction": int(d),
                    "run48_role": role,
                    "vec18": v18,
                    "cache_ref": cache,
                }
            )

    print(f"[3/4] run48 native 30m signals in 2023-2024: total={total_run48_sigs}, valid_18d={len(raw_candidates)}")
    if not raw_candidates:
        raise RuntimeError("No valid run48 native signals found in 2023-2024.")

    V = np.vstack([c["vec18"] for c in raw_candidates])
    slope_idx = CORE_18_FEATURE_NAMES.index("f_slope_norm")
    curv_idx = CORE_18_FEATURE_NAMES.index("f_curv_norm")
    seed_slope = float(seed_vec18[slope_idx])
    seed_curv = float(seed_vec18[curv_idx])

    n_cand, n_feat = V.shape
    ranks = np.zeros_like(V)
    seed_ranks = np.zeros(n_feat, dtype=np.float64)
    for j in range(n_feat):
        col = V[:, j]
        order = np.argsort(col)
        r = np.empty(n_cand, dtype=np.float64)
        r[order] = np.linspace(0.0, 1.0, n_cand)
        ranks[:, j] = r
        seed_ranks[j] = float(np.mean(col <= seed_vec18[j]))

    d_wide_all = np.mean(np.abs(ranks - seed_ranks[None, :]), axis=1)

    passed_sign_indices: list[int] = []
    for i, c in enumerate(raw_candidates):
        c["d_wide_quantile"] = float(d_wide_all[i])
        ok_slope = (float(c["vec18"][slope_idx]) * seed_slope) >= -1e-6
        ok_curv = True if abs(seed_curv) < 0.12 else ((float(c["vec18"][curv_idx]) * seed_curv) >= -0.05)
        c["pass_sign_gate"] = bool(ok_slope and ok_curv)
        if c["pass_sign_gate"]:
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
        t32 = compute_process_trajectory_32d(c["cache_ref"], c["bar_idx"], c["direction"], FMS)
        d_traj = float(process_trajectory_distance(t32, seed_traj32, allow_elastic_band1=(rank_pos < 150)))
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
        t32 = compute_process_trajectory_32d(c["cache_ref"], c["bar_idx"], c["direction"], FMS)
        c["d_traj"] = float(process_trajectory_distance(t32, seed_traj32, allow_elastic_band1=False))
        c["d_final"] = float(0.55 * c["d_traj"] + 0.45 * c["d_wide_quantile"])
        noise_top10.append(c)
        if len(noise_top10) >= 10:
            break

    d15 = top20[14]["d_final"] if len(top20) >= 15 else 1.0
    scarce_flag = bool(len(top20) < 15 or d15 > 0.38)

    session_hash = hashlib.sha256(
        f"{TASK_ID}|{FMS}|{len(raw_candidates)}|{top20[0]['bar_ts'] if top20 else 0}".encode()
    ).hexdigest()[:12]

    def _pack_item(c: dict[str, Any], rank: int, bucket: str) -> dict[str, Any]:
        return {
            "rank": rank,
            "bucket": bucket,
            "symbol": c["symbol"],
            "contract_id": c["contract_id"],
            "source_kind": c["source_kind"],
            "timeframe": c["timeframe"],
            "direction": "long" if c["direction"] > 0 else "short",
            "anchor_ts": c["bar_ts"],
            "anchor_bjt": c["bar_bjt"],
            "highlight_window_bars": TRAJ_W,
            "fms": list(FMS),
            "run48_role": c["run48_role"],
            "d_final": round(c["d_final"], 4),
            "d_traj": round(c["d_traj"], 4),
            "d_wide_quantile": round(c["d_wide_quantile"], 4),
            "review_prompt": "这个位置我会做、会跳过，还是拿不准？",
        }

    queue_doc = {
        "schema_version": "sop_v31_stage1_alignment_queue_v1",
        "task_id": TASK_ID,
        "alignment_session_hash": session_hash,
        "channel": "A_strategy_native_golden_anchor",
        "strategy": "run48_D3_Minimal_Combo_F2_anti_chop_X2_stag48_unlim_runner_Safe_Pyramiding",
        "window_mode": "dev_2y",
        "scan_cutoff": "2024-12-31",
        "fms": list(FMS),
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
                "run48_hit_within_3bars": a["run48_hit_within_3bars"],
                "run48_near_hits": a["run48_near_hits"],
            }
            for a in anchors
        ],
        "funnel": {
            "total_run48_native_signals": total_run48_sigs,
            "valid_18d_signals": len(raw_candidates),
            "passed_direction_sign_gates": len(passed_sign_indices),
            "after_causal_non_overlap_dedup": len(dedup_indices),
            "top500_32d_reranked": len(top500_indices),
            "d_final_rank15": round(float(d15), 4),
            "insufficient_true_twins": scarce_flag,
        },
        "items": [_pack_item(c, idx + 1, "golden_twin_top20") for idx, c in enumerate(top20)]
        + [_pack_item(c, idx + 1, "run48_typical_noise_top10") for idx, c in enumerate(noise_top10)],
    }

    assert_stage1_zero_pnl_and_veto(queue_doc)

    DEFAULT_RESEARCH_QUEUES_DIR.mkdir(parents=True, exist_ok=True)
    queue_path = DEFAULT_RESEARCH_QUEUES_DIR / f"{TASK_ID}_alignment_queue.json"
    with open(queue_path, "w", encoding="utf-8") as f:
        json.dump(queue_doc, f, ensure_ascii=False, indent=2)

    top10_v = np.vstack([c["vec18"] for c in top20[:10]])
    geo_keys = ["f_slope_norm", "f_curv_norm", "fm_gap_norm"]
    geo_summary = {}
    for gk in geo_keys:
        gi = CORE_18_FEATURE_NAMES.index(gk)
        geo_summary[gk] = {
            "cn": CORE_18_CN_LABELS.get(gk, gk),
            "seed_mean": round(float(seed_vec18[gi]), 4),
            "top10_mean": round(float(np.mean(top10_v[:, gi])), 4),
        }
    geo_summary["d_traj_top10_mean"] = round(float(np.mean([c["d_traj"] for c in top20[:10]])), 4)

    summary_path = OUT_DIR / f"{TASK_ID}_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "task_id": TASK_ID,
                "alignment_session_hash": session_hash,
                "queue_path": str(queue_path),
                "golden_anchors": queue_doc["golden_anchors"],
                "funnel": queue_doc["funnel"],
                "geo_summary": geo_summary,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    print(f"[4/4] SUCCESS! Zero-PnL queue written to: {queue_path}")
    print(f"  Session Hash: {session_hash}")
    print(f"  Funnel: {queue_doc['funnel']}")
    print(f"  Geo Summary: {geo_summary}")


if __name__ == "__main__":
    main()
