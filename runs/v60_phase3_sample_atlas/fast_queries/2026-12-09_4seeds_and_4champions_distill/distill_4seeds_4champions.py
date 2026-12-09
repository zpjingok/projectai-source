#!/usr/bin/env python3
"""Read-only <=2024 distillation audit for user's 4 live picks + 4 champion shadow strategies.

Strict compliance:
- All >=2025-01-01 signals are strictly stripped of outcome/pnl/exit fields (causal OHLC anchor only).
- All performance evaluation uses read-only <=2024-12-31 caches (0 OOT_2025 / 0 Vault_2026 consumption).
- All numbers in the generated markdown report are computed strictly from output JSONs.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
sys.path.insert(0, str(REPO))

from quant_lib.self_learner.phase3_atlas.fsm_runner_stop_dissector import (
    load_adhoc_market_anchor_sample,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    FastSeedSample,
    load_pre2025_fast_cache,
    render_fast_query_report_md,
    run_fast_seed_query,
)

OUT = REPO / "runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill"
CACHE_NPZ = REPO / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz"
FSM11_NPZ = REPO / "runs/v60_phase3_sample_atlas/pre2025_fsm11_states_cache.npz"
LEDGER_PATH = REPO / "runs/evolution_ledger.jsonl"
ARCHIVE_PATH = REPO / "live_monitor/state/shadow_forward_archive.json"


def ts_to_bj_str(ts: int) -> str:
    return datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")


def adhoc_to_fast_seed(sample_obj: Any, family: str) -> FastSeedSample:
    feat = getattr(sample_obj, "features_18", None)
    if feat is None:
        feat = getattr(sample_obj, "feat_18", None)
    if feat is None:
        feat = getattr(sample_obj, "x18", None)
    return FastSeedSample(
        sample_id=str(getattr(sample_obj, "sample_id", "seed")),
        family=family,
        symbol=str(getattr(sample_obj, "symbol", "")),
        timeframe=str(getattr(sample_obj, "timeframe", "")),
        sgn=int(getattr(sample_obj, "sgn", 1)),
        fms=tuple(int(x) for x in getattr(sample_obj, "fms", (5, 10, 20))),
        fms_source="adhoc_causal",
        anchor_idx=int(getattr(sample_obj, "anchor_idx", 0)),
        anchor_mode=str(getattr(sample_obj, "anchor_mode", "exact")),
        anchor_shift_bars=int(getattr(sample_obj, "anchor_shift_bars", 0)),
        anchor_ts=int(getattr(sample_obj, "anchor_ts", 0)),
        bars_before_anchor=int(getattr(sample_obj, "bars_before_anchor", 700)),
        features_18=np.asarray(feat, dtype=np.float64),
    )


def main() -> None:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    cache = load_pre2025_fast_cache(CACHE_NPZ)
    print(f"Loaded pre2025_fast_cache in {time.time()-t0:.2f}s")

    # 1. User's 4 live picks (causal OHLC anchor only; zero outcome fields)
    user_specs = [
        ("seed1_p_15m", "KQ.i@DCE.p", "15m", "2026-12-08 13:30", "short", "bar_open"),
        ("seed2_lh_30m_1203", "KQ.i@DCE.lh", "30m", "2026-12-03 09:30", "short", "bar_open"),
        ("seed3_lh_30m_1204", "KQ.i@DCE.lh", "30m", "2026-12-04 14:30", "short", "bar_close"),
        ("seed4_lh_30m_1209", "KQ.i@DCE.lh", "30m", "2026-12-09 09:30", "short", "bar_open"),
    ]
    user_records: list[FastSeedSample] = []
    user_skipped: list[dict[str, Any]] = []
    for lbl, sym, tf, tm, d, tref in user_specs:
        try:
            s = load_adhoc_market_anchor_sample(
                symbol=sym,
                timeframe=tf,
                anchor_time=tm,
                direction=d,
                market="domestic",
                time_ref=tref,
                domestic_archive=REPO / "market-data/tq-pro-archive",
                allow_stale=True,
            )
            user_records.append(adhoc_to_fast_seed(s, "user_4_picks"))
        except Exception as exc:
            user_skipped.append({"sample_id": lbl, "symbol": sym, "tf": tf, "time": tm, "reason": str(exc)})

    all_results: dict[str, Any] = {}

    res_u4 = run_fast_seed_query(
        cache,
        user_records,
        query_label="user_4_picks",
        role="positive_entry",
        skipped_samples=user_skipped,
        ledger_path=LEDGER_PATH,
        k_nn=80,
    )
    (OUT / "fast_query_user_4_picks").mkdir(parents=True, exist_ok=True)
    (OUT / "fast_query_user_4_picks/fast_query_result.json").write_text(
        json.dumps(res_u4, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "fast_query_user_4_picks/fast_query_report.md").write_text(
        render_fast_query_report_md(res_u4), encoding="utf-8"
    )
    all_results["user_4_picks"] = res_u4
    print(f"[user_4_picks] aligned={len(user_records)} skipped={len(user_skipped)} verdict={res_u4.get('role_verdict', {}).get('verdict')}")

    # 2. 4 champion strategies from shadow_forward_archive.json (x0, strictly stripped of outcome/pnl/exit)
    arc = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    x0 = arc["x0"]
    tf_re = re.compile(r"(?:->|_|:)(3m|5m|10m|15m|30m|60m|120m|240m|1d)(?:_|$)")

    strat_list = ["NR-P1_B3B_X1d", "P-G10m", "P-G10m_StepBE_W25", "P-G10m_Char1v2_R2", "S-B1_Intra"]
    for strat in strat_list:
        trades = x0.get(strat, {})
        recs: list[FastSeedSample] = []
        skips: list[dict[str, Any]] = []
        # Deduplicate by (symbol, tf, entry_ts, direction) and cap at 120 most recent to keep fast
        items = []
        for sig_id, t in trades.items():
            if not isinstance(t, dict):
                continue
            sym = t.get("symbol")
            ts = t.get("entry_ts") or t.get("signal_time")
            close_ts = t.get("entry_close_ts")
            d = t.get("direction")
            m = tf_re.search(sig_id)
            tf = t.get("tf") or t.get("timeframe") or (m.group(1) if m else None)
            if not (sym and ts and d and tf):
                continue
            items.append((int(ts), int(close_ts) if close_ts else None, sym, tf, d, sig_id))
        items.sort(key=lambda x: x[0], reverse=True)
        # Try up to 40 distinct recent signals per strategy for fast, clean geometry projection
        for ts, close_ts, sym, tf, d, sig_id in items[:40]:
            try:
                t_str = ts_to_bj_str(close_ts if close_ts else ts)
                t_ref = "bar_close" if close_ts else "bar_open"
                s = load_adhoc_market_anchor_sample(
                    symbol=sym,
                    timeframe=tf,
                    anchor_time=t_str,
                    direction=d,
                    market="domestic",
                    time_ref=t_ref,
                    domestic_archive=REPO / "market-data/tq-pro-archive",
                    allow_stale=True,
                )
                recs.append(adhoc_to_fast_seed(s, strat))
            except Exception as exc:
                skips.append({"sample_id": sig_id, "symbol": sym, "tf": tf, "reason": str(exc)[:120]})

        res = run_fast_seed_query(
            cache,
            recs,
            query_label=strat,
            role="positive_entry",
            skipped_samples=skips,
            ledger_path=LEDGER_PATH,
            k_nn=80,
        )
        sdir = OUT / f"fast_query_{strat}"
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "fast_query_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        if res.get("n_aligned", 0) > 0:
            (sdir / "fast_query_report.md").write_text(render_fast_query_report_md(res), encoding="utf-8")
        all_results[strat] = res
        print(f"[{strat}] aligned={len(recs)} skipped={len(skips)} verdict={res.get('role_verdict', {}).get('verdict')}")

    # Compact summary dump
    summary = {}
    for k, res in all_results.items():
        if res.get("n_aligned", 0) == 0:
            summary[k] = {"n_aligned": 0, "n_skipped": res.get("n_skipped", 0)}
            continue
        ss = res["sample_summary"]
        reg = res["regime_recognition"]
        dom = res["domestic_pre2025"]
        mt4 = res["mt4_pre2025"]
        summary[k] = {
            "n_aligned": ss["n_aligned"],
            "n_skipped": ss["n_skipped"],
            "cohesion_median_dist": reg["cluster_cohesion"]["median_dist_to_centroid"],
            "cohesion_tight_ratio": reg["cluster_cohesion"]["within_tight_core_ratio"],
            "cohesion_verdict": reg["cluster_cohesion"]["cohesion_verdict"],
            "nearest_prototype": reg["nearest_pure_prototype"]["prototype_id"],
            "nearest_prototype_dist": reg["nearest_pure_prototype"]["mahal_dist"],
            "prototype_status": reg["nearest_pure_prototype"]["regime_status"],
            "nearest_ref_cluster": reg["nearest_ref_cluster"]["cluster_id"],
            "top_features": [
                {"name": f["cn_name"], "z_shift": f["z_shift_from_market_median"]}
                for f in reg["top_shifted_features"][:5]
            ],
            "dom_all15_alltf": dom.get("all15_all_tf_knn"),
            "dom_all15_60_120": dom.get("all15_swing_60_120_knn"),
            "dom_lowcost6_5_10": dom.get("lowcost6_5m_10m_step_lock_knn"),
            "mt4_knn": mt4.get("mt4_all_knn"),
            "role_verdict": res.get("role_verdict"),
            "ledger_stats": res.get("evolution_ledger_stats"),
        }
    (OUT / "combined_distill_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ALL DONE in {time.time()-t0:.2f}s -> {OUT / 'combined_distill_summary.json'}")


if __name__ == "__main__":
    main()
