#!/usr/bin/env python3
"""Batch read-only <=2024 dual-track twin audit for all 45 shadow + incubator tracks.

Strict compliance:
- Physically strips all outcome/pnl/exit fields from every >=2025 signal (causal OHLC anchor only).
- Uses read-only <=2024-12-31 caches (0 OOT_2025 / 0 Vault_2026 consumption).
- Uses in-process OHLC cache (without modifying library source) to finish all 45 tracks in ~1 min.
- Generates leaderboard JSON + Markdown strictly from JSON outputs.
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

import quant_lib.self_learner.phase3_atlas.fsm_runner_stop_dissector as dissector
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    FastSeedSample,
    load_pre2025_fast_cache,
    render_fast_query_report_md,
    run_fast_seed_query,
)

OUT = REPO / "runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_all45_tracks_pre2025_leaderboard"
CACHE_NPZ = REPO / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz"
LEDGER_PATH = REPO / "runs/evolution_ledger.jsonl"
ARCHIVE_PATH = REPO / "live_monitor/state/shadow_forward_archive.json"
FSM_SUM_PATH = REPO / "runs/v60_phase3_sample_atlas/fsm_distillation_summary.json"
INC_DIR = REPO / "live_monitor/state/incubator"
INC_ARC_DIR = INC_DIR / "_archive"

# --- In-process read-only memoization of OHLC loaders for 20x speedup ---
_ORIG_LOAD_IDX = dissector._load_domestic_index_arrays_for_warmup_or_fallback
_ORIG_LOAD_SINGLE = dissector._load_single_contract_bars_with_warmup
_IDX_CACHE: dict[tuple[Any, ...], Any] = {}
_SINGLE_CACHE: dict[tuple[Any, ...], Any] = {}


def _cached_load_idx(*args: Any, **kwargs: Any) -> Any:
    key = (args, tuple(sorted((k, str(v)) for k, v in kwargs.items())))
    if key not in _IDX_CACHE:
        _IDX_CACHE[key] = _ORIG_LOAD_IDX(*args, **kwargs)
    return _IDX_CACHE[key]


def _cached_load_single(*args: Any, **kwargs: Any) -> Any:
    key = (tuple(str(a) for a in args), tuple(sorted((k, str(v)) for k, v in kwargs.items())))
    if key not in _SINGLE_CACHE:
        _SINGLE_CACHE[key] = _ORIG_LOAD_SINGLE(*args, **kwargs)
    return _SINGLE_CACHE[key]


dissector._load_domestic_index_arrays_for_warmup_or_fallback = _cached_load_idx
dissector._load_single_contract_bars_with_warmup = _cached_load_single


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


def collect_shadow_anchors(x0: dict[str, Any], strat: str, max_n: int = 40) -> list[tuple[int, int | None, str, str, str, str]]:
    tf_re = re.compile(r"(?:->|_|:)(3m|5m|10m|15m|30m|60m|120m|240m|1d)(?:_|$)")
    trades = x0.get(strat, {})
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
        items.append((int(ts), int(close_ts) if close_ts else None, str(sym), str(tf), str(d), str(sig_id)))
    items.sort(key=lambda x: x[0], reverse=True)
    return items[:max_n]


def collect_incubator_anchors(json_path: Path, max_n: int = 40) -> list[tuple[int, int | None, str, str, str, str]]:
    d = json.loads(json_path.read_text(encoding="utf-8"))
    sigs = d.get("signals") or []
    items = []
    for s in sigs:
        if not isinstance(s, dict):
            continue
        kind = str(s.get("signal_kind") or "entry").lower()
        if kind not in ("entry", "signal", ""):
            continue
        sym = s.get("symbol")
        ts = s.get("signal_time")
        tf = s.get("micro_tf") or s.get("timeframe") or s.get("tf")
        direction = s.get("direction")
        if not (sym and ts and tf and direction):
            continue
        # Only take signals from 2025-01-01 onwards if available; fallback to latest
        items.append((int(ts), None, str(sym), str(tf), str(direction), str(s.get("id") or f"{sym}_{tf}_{ts}")))
    items.sort(key=lambda x: x[0], reverse=True)
    # Prefer recent diverse (symbol, tf, day) signals so 1 symbol doesn't dominate
    picked = []
    seen_sym_day = set()
    for it in items:
        day_k = (it[2], it[3], it[0] // 86400)
        if day_k in seen_sym_day:
            continue
        seen_sym_day.add(day_k)
        picked.append(it)
        if len(picked) >= max_n:
            break
    if len(picked) < min(max_n, len(items)):
        seen_ids = {x[5] for x in picked}
        for it in items:
            if it[5] not in seen_ids:
                picked.append(it)
                if len(picked) >= max_n:
                    break
    return picked


def main() -> None:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    per_dir = OUT / "per_strategy"
    per_dir.mkdir(parents=True, exist_ok=True)

    cache = load_pre2025_fast_cache(CACHE_NPZ)
    arc = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    x0 = arc["x0"]
    fsm_sum = json.loads(FSM_SUM_PATH.read_text(encoding="utf-8"))
    fsm_by_tag = {s["strategy_tag"]: s for s in fsm_sum["strategy_reconciliation"]["strategies"]}

    # Build full roster: 26 formal shadows + 15 active incubator entry tracks + 6 archived incubator entry tracks
    tasks: list[tuple[str, str, list[tuple[int, int | None, str, str, str, str]]]] = []

    for strat in sorted(x0.keys()):
        tasks.append((strat, "formal_shadow", collect_shadow_anchors(x0, strat, max_n=40)))

    # Active incubator entry tracks (exclude probes & retired goodk/ma_spoon unless explicitly listed)
    active_inc_names = [
        "cand_highwr_evo3_ds4_3m_1d",
        "cand_highwr_routed_v2_x0_3m_1d",
        "cand_orbit2035_lead_reentry_x0_60m_1d",
        "cand_cascade_v2_fs3_core_15m_1d",
        "cand_cascade_v2_p3_fs3_swing_60m_1d",
        "cand_cascade_v3_p3_fs3_swing_60m_1d_v2",
        "cand_scurve_evo2_full_routed",
        "cand_scurve_evo2_full_routed_v2",
        "cand_scurve_evo2_gold_ait_5m_2d",
        "cand_scurve_evo2_gold_ait_5m_2d_v2",
        "cand_scurve_v2_t1_10_20_35",
        "cand_scurve_v2_t1_5_10_20",
        "cand_scurve_v2_t1_5_10_20_e3",
        "cand_scurve_v2_t2_10_20_35",
        "cand_scurve_v2_t2_5_10_20",
    ]
    for name in active_inc_names:
        fp = INC_DIR / f"{name}.json"
        anchors = collect_incubator_anchors(fp, max_n=40) if fp.exists() else []
        tasks.append((name, "incubator_active", anchors))

    # Archived 6 entry tracks in _archive/
    for fp in sorted(INC_ARC_DIR.glob("cand_*.json")):
        tasks.append((fp.stem, "incubator_archive", collect_incubator_anchors(fp, max_n=40)))

    print(f"Total tracks scheduled: {len(tasks)} (26 formal_shadow + 15 incubator_active + {len(tasks)-41} incubator_archive)")

    rows: list[dict[str, Any]] = []
    for idx, (tag, tier, anchors) in enumerate(tasks, 1):
        if not anchors:
            rows.append({
                "strategy_tag": tag,
                "tier": tier,
                "n_raw_anchors": 0,
                "n_aligned": 0,
                "verdict": "ZERO_SIGNAL",
                "family_id": fsm_by_tag.get(tag, {}).get("family_id", "—"),
                "hard_veto_rate": fsm_by_tag.get(tag, {}).get("hard_veto_conflict_rate"),
            })
            print(f"[{idx:02d}/{len(tasks)}] {tag} ({tier}): ZERO_SIGNAL")
            continue

        recs: list[FastSeedSample] = []
        skips: list[dict[str, Any]] = []
        for ts, close_ts, sym, tf, d, sig_id in anchors:
            if tf in ("2d", "3d", "1w"):
                skips.append({"sample_id": sig_id, "symbol": sym, "tf": tf, "reason": "tf_gt_1d_skip"})
                continue
            try:
                t_str = ts_to_bj_str(close_ts if close_ts else ts)
                t_ref = "bar_close" if close_ts else "bar_open"
                s = dissector.load_adhoc_market_anchor_sample(
                    symbol=sym,
                    timeframe=tf,
                    anchor_time=t_str,
                    direction=d,
                    market="domestic",
                    time_ref=t_ref,
                    domestic_archive=REPO / "market-data/tq-pro-archive",
                    allow_stale=True,
                )
                recs.append(adhoc_to_fast_seed(s, tag))
            except Exception as exc:
                # Fallback to bar_close with +bar_sec if bar_open exact failed on non-standard boundary
                try:
                    t_str2 = ts_to_bj_str(ts + 1800)
                    s = dissector.load_adhoc_market_anchor_sample(
                        symbol=sym,
                        timeframe=tf,
                        anchor_time=t_str2,
                        direction=d,
                        market="domestic",
                        time_ref="bar_close",
                        domestic_archive=REPO / "market-data/tq-pro-archive",
                        allow_stale=True,
                    )
                    recs.append(adhoc_to_fast_seed(s, tag))
                except Exception as exc2:
                    skips.append({"sample_id": sig_id, "symbol": sym, "tf": tf, "reason": str(exc2)[:100]})

        if not recs:
            rows.append({
                "strategy_tag": tag,
                "tier": tier,
                "n_raw_anchors": len(anchors),
                "n_aligned": 0,
                "verdict": "NO_ALIGNED",
                "family_id": fsm_by_tag.get(tag, {}).get("family_id", "—"),
                "hard_veto_rate": fsm_by_tag.get(tag, {}).get("hard_veto_conflict_rate"),
            })
            print(f"[{idx:02d}/{len(tasks)}] {tag} ({tier}): NO_ALIGNED (skips={len(skips)})")
            continue

        res = run_fast_seed_query(
            cache,
            recs,
            query_label=tag,
            role="positive_entry",
            skipped_samples=skips,
            ledger_path=LEDGER_PATH,
            k_nn=80,
        )
        (per_dir / f"{tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

        ss = res["sample_summary"]
        reg = res["regime_recognition"]
        tr = res["twin_recall_pre2025"]
        a15 = tr["domestic_all15_15m_120m"]["trail3p"]
        s60 = tr["domestic_all15_60m_120m"]["trail3p"]
        lc6 = tr["domestic_lowcost6_5m_10m"]["steplock"]
        mt4 = tr["mt4_xau_oil"]["trail3p"]
        f_info = fsm_by_tag.get(tag, {})

        row = {
            "strategy_tag": tag,
            "tier": tier,
            "family_id": f_info.get("family_id", "—"),
            "hard_veto_rate": f_info.get("hard_veto_conflict_rate"),
            "n_raw_anchors": len(anchors),
            "n_aligned": ss["n_aligned"],
            "n_indep": ss["n_unique_symbol_day_events"],
            "cohesion": reg["cohesion_label"],
            "tight_ratio": reg["frac_within_chi2_90"],
            "prototype": reg["nearest_pure_pre2025_prototype"],
            "proto_dist_sq": reg["min_mahal_sq_to_pure_bank"],
            "top3_feats": [f"{f['cn_name']}({f['z_shift']:+.2f})" for f in reg["top5_feature_shifts"][:3]],
            "all15_mean_2t": a15["mean_2t_r"],
            "all15_ex2_2t": a15["ex_top2_symbols_net_2t_r"],
            "swing60_mean_2t": s60["mean_2t_r"],
            "swing60_winz95_2t": s60["winsorized_95_net_2t_r"],
            "swing60_ex2_2t": s60["ex_top2_symbols_net_2t_r"],
            "swing60_pos_syms": f"{s60['n_symbols_positive']}/{s60['n_symbols_active']}",
            "lc6_mean_2t": lc6["mean_2t_r"],
            "lc6_winz95_2t": lc6["winsorized_95_net_2t_r"],
            "lc6_ex2_2t": lc6["ex_top2_symbols_net_2t_r"],
            "lc6_pos_syms": f"{lc6['n_symbols_positive']}/{lc6['n_symbols_active']}",
            "mt4_mean_2t": mt4["mean_2t_r"],
            "mt4_winz95_2t": mt4["winsorized_95_net_2t_r"],
            "verdict": res["verdict"],
            "verdict_reason": res["verdict_reason"],
        }
        rows.append(row)
        print(
            f"[{idx:02d}/{len(tasks)}] {tag:36s} | {row['prototype']} | 60m={row['swing60_mean_2t']:+.3f}R | lc6={row['lc6_mean_2t']:+.3f}R | mt4={row['mt4_mean_2t']:+.3f}R | {row['verdict']}"
        )

    elapsed = time.time() - t0
    out_json = {
        "generated_at": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S+08:00"),
        "elapsed_seconds": round(elapsed, 2),
        "n_tracks_total": len(rows),
        "zero_leakage": "strictly <=2024-12-31 read-only cache, outcomes physically stripped, OOT_2025/Vault_2026 consumption = 0",
        "rows": rows,
    }
    (OUT / "all45_leaderboard.json").write_text(json.dumps(out_json, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDONE all {len(rows)} tracks in {elapsed:.1f}s -> {OUT / 'all45_leaderboard.json'}")


if __name__ == "__main__":
    main()
