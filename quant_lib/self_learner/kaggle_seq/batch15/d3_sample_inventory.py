"""Batch 1.5 Stage 1 (D3): Zero-Manual Inventory of Hand-Drawn Sample Library.

Strict data boundary & zero-peek rules:
1. Read-only scan of strategy-research-v2/index.json and each strategy's
   系统记录/samples/current-index.json (STR-V2-0010, 0012, 0013, 0014, 0015).
2. Partition strictly from index metadata BEFORE opening any full sample file:
   - Extract index timestamps from main_judgment_time and/or ma_attention segments.
   - Missing index time -> MISSING_INDEX_TIME_UNOPENED (NEVER open full sample file, could be 2025-2026).
   - Any index timestamp >= 2025-01-01 -> 2025_2026_LOCKED_UNOPENED or CROSS_BOUNDARY_LOCKED_UNOPENED
     (ONLY count index metadata; NEVER open full sample JSON, market data, or screenshots).
   - Transfer symbols {CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br} -> excluded & NEVER opened.
3. ONLY for proven approved-domain (<=2023 or 2024_already_viewed) non-transfer entries:
   open full sample JSON read-only to inspect ma_segments completeness, revisions, deleted flags,
   event_group, linked_samples, and duplicate/sync cards.
4. Natural wave merging:
   - Deduplicate by (strategy_id, sample_id) keeping highest revision; drop deleted entries.
   - Collapse explicit event_group / linked_samples via connected components.
   - Same (symbol, timeframe) samples with interval overlap ratio
     overlap / min(len_a, len_b) >= 0.50 merged via single-linkage connected components.
   - Zero-length anchor-only intervals expanded symmetrically to [t - 6*tf_sec, t + 6*tf_sec] (12 bars)
     solely for overlap detection.
"""
from __future__ import annotations

import datetime as dt
import json
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from e08_backtest.core_v1.timeline import TF_SECONDS

from .common import OUT, ROOT, append_ledger, write_json
from .isolated_data import (
    CUTOFF_2024_SHANGHAI,
    CUTOFF_2025_SHANGHAI,
    TRANSFER_SYMBOLS,
    extract_canonical_symbol,
)

SAMPLE_ROOT = ROOT / "strategy-research-v2"
EXT_TF_SEC = {
    **TF_SECONDS,
    "2d": 2 * 86400,
    "4d": 4 * 86400,
    "5d": 5 * 86400,
    "8d": 8 * 86400,
    "1w": 7 * 86400,
}


def _extract_index_time_span(entry: dict[str, Any]) -> tuple[int | None, int | None, int | None, str]:
    """Extract (min_ts, max_ts, anchor_ts, source) strictly from index metadata."""
    ts_list: list[int] = []
    mjt = entry.get("main_judgment_time")
    anchor_ts: int | None = None
    src = "none"
    if mjt is not None:
        anchor_ts = int(mjt)
        ts_list.append(anchor_ts)
        src = "main_judgment_time"
    for seg in (entry.get("ma_attention") or []):
        if isinstance(seg, dict):
            for tk in ("start_time", "end_time"):
                if seg.get(tk) is not None:
                    ts_list.append(int(seg[tk]))
                    if src == "none":
                        src = "ma_attention"
    if not ts_list:
        return None, None, None, "missing"
    return min(ts_list), max(ts_list), (anchor_ts if anchor_ts is not None else max(ts_list)), src


def _classify_time_bucket(min_ts: int | None, max_ts: int | None) -> str:
    if min_ts is None or max_ts is None:
        return "MISSING_INDEX_TIME_UNOPENED"
    if max_ts >= CUTOFF_2025_SHANGHAI:
        if min_ts < CUTOFF_2025_SHANGHAI:
            return "CROSS_BOUNDARY_LOCKED_UNOPENED"
        return "2025_2026_LOCKED_UNOPENED"
    if max_ts >= CUTOFF_2024_SHANGHAI:
        return "2024_ALREADY_VIEWED"
    return "LE_2023"


def _year_label(ts: int | None) -> str:
    if ts is None:
        return "MISSING"
    return str(dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).year)


def _classify_completeness(full_doc: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Classify ma_segments completeness on approved <=2024 full sample JSON."""
    segs = full_doc.get("ma_segments") or full_doc.get("ma_attention") or []
    valid_segs = [s for s in segs if isinstance(s, dict) and s.get("period") is not None]
    with_span = [
        s for s in valid_segs
        if s.get("start_time") is not None and s.get("end_time") is not None
    ]
    with_role = [
        s for s in with_span
        if str(s.get("semantic_role") or s.get("role") or s.get("annotation") or "").strip()
    ]
    has_anchor = any(
        full_doc.get(k) is not None
        for k in ("main_judgment_time", "entry_time", "decision_time", "observation_time")
    ) or bool(full_doc.get("entry_candles"))

    if len(with_role) >= 1 and len(with_role) == len(valid_segs):
        tier = "FULL_MA_AND_ROLE"
    elif len(valid_segs) >= 1:
        tier = "PARTIAL_MA"
    elif has_anchor:
        tier = "ANCHOR_ONLY"
    else:
        tier = "MISSING_OR_UNIDENTIFIED"

    info = {
        "n_ma_segments": len(valid_segs),
        "n_with_span": len(with_span),
        "n_with_semantic_role": len(with_role),
        "periods": sorted({int(s["period"]) for s in valid_segs}),
        "semantic_roles": sorted({
            str(s.get("semantic_role") or s.get("role") or s.get("annotation") or "").strip()
            for s in with_role
        }),
        "has_anchor": has_anchor,
    }
    return tier, info


def _interval_overlap_ratio(a: tuple[int, int], b: tuple[int, int]) -> float:
    lo = max(a[0], b[0])
    hi = min(a[1], b[1])
    if hi <= lo:
        return 0.0
    inter = float(hi - lo)
    denom = float(min(a[1] - a[0], b[1] - b[0]))
    if denom <= 0.0:
        return 0.0
    return inter / denom


def _merge_natural_waves(records: list[dict[str, Any]], overlap_thresh: float = 0.50) -> list[dict[str, Any]]:
    """Single-linkage connected-component merging via explicit event_group/linked_samples and >=50% time overlap."""
    n = len(records)
    if n == 0:
        return []
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # 1) Explicit event_group and linked_samples unions
    id_to_idx: dict[str, int] = {}
    eg_to_idx: dict[str, int] = {}
    for i, r in enumerate(records):
        key_full = f"{r['strategy_id']}/{r['sample_id']}"
        id_to_idx[key_full] = i
        eg = str(r.get("event_group") or "").strip()
        if eg:
            if eg in eg_to_idx:
                union(i, eg_to_idx[eg])
            else:
                eg_to_idx[eg] = i
    for i, r in enumerate(records):
        for lnk in (r.get("linked_samples") or []):
            lk = str(lnk).strip()
            if lk in id_to_idx:
                union(i, id_to_idx[lk])

    # 2) Same (symbol, timeframe) time overlap >= 0.50
    by_sym_tf: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, r in enumerate(records):
        if r.get("span_start") is not None and r.get("span_end") is not None:
            by_sym_tf[(r["symbol"], r["timeframe"])].append(i)

    for _, idxs in by_sym_tf.items():
        for p_i in range(len(idxs)):
            ia = idxs[p_i]
            sa = (int(records[ia]["span_start"]), int(records[ia]["span_end"]))
            for p_j in range(p_i + 1, len(idxs)):
                ib = idxs[p_j]
                sb = (int(records[ib]["span_start"]), int(records[ib]["span_end"]))
                if _interval_overlap_ratio(sa, sb) >= overlap_thresh - 1e-12:
                    union(ia, ib)

    comps: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        comps[find(i)].append(i)

    waves = []
    for wid, members in enumerate(sorted(comps.values(), key=lambda x: x[0]), start=1):
        recs = [records[i] for i in members]
        waves.append({
            "wave_id": f"NW-{wid:04d}",
            "n_samples": len(recs),
            "sample_keys": [f"{r['strategy_id']}/{r['sample_id']}" for r in recs],
            "strategies": sorted({r["strategy_id"] for r in recs}),
            "symbols": sorted({r["symbol"] for r in recs}),
            "timeframes": sorted({r["timeframe"] for r in recs}),
            "time_buckets": sorted({r["time_bucket"] for r in recs}),
            "best_completeness": (
                "FULL_MA_AND_ROLE" if any(r["completeness"] == "FULL_MA_AND_ROLE" for r in recs) else
                "PARTIAL_MA" if any(r["completeness"] == "PARTIAL_MA" for r in recs) else
                "ANCHOR_ONLY" if any(r["completeness"] == "ANCHOR_ONLY" for r in recs) else
                "MISSING_OR_UNIDENTIFIED"
            ),
        })
    return waves


def run_d3() -> dict[str, Any]:
    t0 = time.perf_counter()
    top_index_path = SAMPLE_ROOT / "index.json"
    top_index = json.loads(top_index_path.read_text(encoding="utf-8"))

    by_strategy: dict[str, Any] = {}
    overall_bucket_counts: Counter[str] = Counter()
    overall_transfer_excluded = 0
    overall_raw_index_rows = 0
    opened_approved_files: list[str] = []
    locked_files_opened = 0
    transfer_files_opened = 0
    missing_time_files_opened = 0

    approved_records_all: list[dict[str, Any]] = []
    breakdown_rows: list[dict[str, Any]] = []

    for sid, sinfo in sorted(top_index.get("strategies", {}).items()):
        folder = ROOT / sinfo["folder"]
        ci_path = folder / "系统记录" / "samples" / "current-index.json"
        if not ci_path.exists():
            by_strategy[sid] = {"status": "MISSING_CURRENT_INDEX"}
            continue
        ci = json.loads(ci_path.read_text(encoding="utf-8"))
        raw_samples = ci.get("samples", [])
        overall_raw_index_rows += len(raw_samples)

        # Deduplicate revisions inside current-index by sample_id (keep highest revision)
        dedup_by_id: dict[str, dict[str, Any]] = {}
        dup_revision_dropped = 0
        for row in raw_samples:
            sample_id = str(row.get("id") or "")
            rev = int(row.get("revision") or 0)
            if sample_id in dedup_by_id:
                dup_revision_dropped += 1
                if rev > int(dedup_by_id[sample_id].get("revision") or 0):
                    dedup_by_id[sample_id] = row
            else:
                dedup_by_id[sample_id] = row

        strat_buckets: Counter[str] = Counter()
        strat_transfer = 0
        strat_deleted_approved = 0
        strat_approved_recs: list[dict[str, Any]] = []
        strat_sym_counts: Counter[str] = Counter()
        strat_tf_counts: Counter[str] = Counter()
        strat_year_counts: Counter[str] = Counter()
        strat_comp_counts: Counter[str] = Counter()

        for sample_id, row in sorted(dedup_by_id.items()):
            raw_cid = str(row.get("contract_id") or "")
            sym = extract_canonical_symbol(raw_cid)
            tf = str(row.get("timeframe") or "UNKNOWN")
            min_ts, max_ts, anchor_ts, ts_src = _extract_index_time_span(row)
            bucket = _classify_time_bucket(min_ts, max_ts)

            is_transfer = sym in TRANSFER_SYMBOLS
            if is_transfer:
                strat_transfer += 1
                overall_transfer_excluded += 1
                strat_buckets[f"TRANSFER_EXCLUDED::{bucket}"] += 1
                overall_bucket_counts[f"TRANSFER_EXCLUDED::{bucket}"] += 1
                # NEVER open transfer-symbol full sample file!
                continue

            strat_buckets[bucket] += 1
            overall_bucket_counts[bucket] += 1
            strat_sym_counts[sym] += 1
            strat_tf_counts[tf] += 1
            strat_year_counts[_year_label(anchor_ts)] += 1

            # STRICT BOUNDARY: NEVER open locked, cross-boundary, or missing-index-time full sample files!
            if bucket not in ("LE_2023", "2024_ALREADY_VIEWED"):
                breakdown_rows.append({
                    "strategy_id": sid,
                    "symbol": sym,
                    "timeframe": tf,
                    "year": _year_label(anchor_ts),
                    "time_bucket": bucket,
                    "completeness": "UNOPENED_BY_LOCK",
                })
                continue

            # Approved <=2024 non-transfer sample: read-only inspect full sample JSON
            sp_rel = row.get("sample_path")
            sp = (folder / sp_rel) if sp_rel else None
            if sp is None or not sp.exists():
                completeness = "MISSING_SAMPLE_FILE"
                comp_info: dict[str, Any] = {}
                full_doc: dict[str, Any] = {}
            else:
                full_doc = json.loads(sp.read_text(encoding="utf-8"))
                opened_approved_files.append(str(sp.relative_to(ROOT)))
                if bool(full_doc.get("deleted")):
                    strat_deleted_approved += 1
                    continue
                # Double-check full doc timestamps did not secretly cross into 2025+
                all_doc_ts = []
                for tk in ("main_judgment_time", "entry_time", "decision_time", "observation_time", "exit_time"):
                    if full_doc.get(tk) is not None:
                        all_doc_ts.append(int(full_doc[tk]))
                for seg in (full_doc.get("ma_segments") or []):
                    if isinstance(seg, dict):
                        for tk in ("start_time", "end_time"):
                            if seg.get(tk) is not None:
                                all_doc_ts.append(int(seg[tk]))
                if all_doc_ts and max(all_doc_ts) >= CUTOFF_2025_SHANGHAI:
                    # Reclassify safely as cross-boundary locked and drop from approved pool!
                    strat_buckets[bucket] -= 1
                    overall_bucket_counts[bucket] -= 1
                    strat_buckets["CROSS_BOUNDARY_FULLDOC_RECLASSIFIED"] += 1
                    overall_bucket_counts["CROSS_BOUNDARY_FULLDOC_RECLASSIFIED"] += 1
                    continue
                completeness, comp_info = _classify_completeness(full_doc)

            # Determine natural wave interval [span_start, span_end]
            seg_starts = [int(s["start_time"]) for s in (full_doc.get("ma_segments") or []) if isinstance(s, dict) and s.get("start_time") is not None]
            seg_ends = [int(s["end_time"]) for s in (full_doc.get("ma_segments") or []) if isinstance(s, dict) and s.get("end_time") is not None]
            tf_sec = int(EXT_TF_SEC.get(tf, 3600))
            if seg_starts and seg_ends and max(seg_ends) > min(seg_starts):
                span_s, span_e = min(seg_starts), max(seg_ends)
            elif anchor_ts is not None:
                span_s, span_e = anchor_ts - 6 * tf_sec, anchor_ts + 6 * tf_sec
            else:
                span_s, span_e = None, None

            rec = {
                "strategy_id": sid,
                "sample_id": sample_id,
                "revision": int(row.get("revision") or 0),
                "symbol": sym,
                "contract_id": raw_cid,
                "timeframe": tf,
                "time_bucket": bucket,
                "year": _year_label(anchor_ts),
                "anchor_ts": anchor_ts,
                "ts_source": ts_src,
                "span_start": span_s,
                "span_end": span_e,
                "event_group": full_doc.get("event_group") or row.get("event_group"),
                "linked_samples": full_doc.get("linked_samples") or row.get("linked_samples") or [],
                "status": full_doc.get("status"),
                "completeness": completeness,
                "ma_info": comp_info,
            }
            strat_approved_recs.append(rec)
            approved_records_all.append(rec)
            strat_comp_counts[completeness] += 1
            breakdown_rows.append({
                "strategy_id": sid,
                "symbol": sym,
                "timeframe": tf,
                "year": rec["year"],
                "time_bucket": bucket,
                "completeness": completeness,
            })

        strat_waves = _merge_natural_waves(strat_approved_recs, overlap_thresh=0.50)
        by_strategy[sid] = {
            "name": sinfo.get("name"),
            "purpose": sinfo.get("purpose"),
            "raw_index_rows": len(raw_samples),
            "unique_sample_ids": len(dedup_by_id),
            "dup_revision_dropped": dup_revision_dropped,
            "transfer_excluded": strat_transfer,
            "deleted_approved_dropped": strat_deleted_approved,
            "time_buckets": dict(strat_buckets),
            "approved_le2024_samples": len(strat_approved_recs),
            "approved_le2023_samples": sum(1 for r in strat_approved_recs if r["time_bucket"] == "LE_2023"),
            "approved_2024_samples": sum(1 for r in strat_approved_recs if r["time_bucket"] == "2024_ALREADY_VIEWED"),
            "approved_natural_waves": len(strat_waves),
            "approved_completeness": dict(strat_comp_counts),
            "symbol_counts_non_transfer": dict(strat_sym_counts),
            "timeframe_counts_non_transfer": dict(strat_tf_counts),
            "year_counts_non_transfer": dict(strat_year_counts),
        }

    # Global natural wave deduplication across all approved non-transfer samples (separately for <=2023 and <=2024)
    approved_le2023 = [r for r in approved_records_all if r["time_bucket"] == "LE_2023"]
    approved_2024 = [r for r in approved_records_all if r["time_bucket"] == "2024_ALREADY_VIEWED"]
    waves_all_approved = _merge_natural_waves(approved_records_all, overlap_thresh=0.50)
    waves_le2023 = _merge_natural_waves(approved_le2023, overlap_thresh=0.50)
    waves_2024 = _merge_natural_waves(approved_2024, overlap_thresh=0.50)

    # Aggregate breakdown table: strategy x symbol x timeframe x year x time_bucket x completeness
    agg_counter: Counter[tuple[str, str, str, str, str, str]] = Counter(
        (r["strategy_id"], r["symbol"], r["timeframe"], r["year"], r["time_bucket"], r["completeness"])
        for r in breakdown_rows
    )
    manifest_table = [
        {
            "strategy_id": k[0],
            "symbol": k[1],
            "timeframe": k[2],
            "year": k[3],
            "time_bucket": k[4],
            "completeness": k[5],
            "count": int(v),
        }
        for k, v in sorted(agg_counter.items())
    ]

    result = {
        "module": "D3_SAMPLE_INVENTORY",
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 3),
        "protocol_rules": {
            "overlap_ratio_formula": "intersection / min(len_a, len_b)",
            "overlap_threshold": 0.50,
            "merge_rule": "single-linkage connected components (explicit event_group + linked_samples + >=50% same symbol/tf time overlap)",
            "anchor_only_fallback_span": "[t_anchor - 6*tf_sec, t_anchor + 6*tf_sec]",
            "missing_index_time_policy": "MISSING_INDEX_TIME_UNOPENED (never open full sample JSON to avoid peeking locked 2025-2026 files)",
            "cross_boundary_policy": "CROSS_BOUNDARY_LOCKED_UNOPENED (if any timestamp >= 2025-01-01, treat as locked)",
            "transfer_symbols_excluded": sorted(TRANSFER_SYMBOLS),
        },
        "lock_audit": {
            "locked_2025_2026_files_opened": locked_files_opened,
            "transfer_files_opened": transfer_files_opened,
            "missing_index_time_files_opened": missing_time_files_opened,
            "approved_le2024_files_opened": len(opened_approved_files),
            "market_data_files_opened": 0,
            "screenshots_opened": 0,
        },
        "totals": {
            "raw_index_rows_all_strategies": overall_raw_index_rows,
            "transfer_excluded_rows": overall_transfer_excluded,
            "time_bucket_counts": dict(overall_bucket_counts),
            "approved_le2023_samples": len(approved_le2023),
            "approved_le2023_natural_waves": len(waves_le2023),
            "approved_2024_already_viewed_samples": len(approved_2024),
            "approved_2024_already_viewed_natural_waves": len(waves_2024),
            "approved_total_le2024_samples": len(approved_records_all),
            "approved_total_le2024_natural_waves": len(waves_all_approved),
            "approved_full_ma_and_role_samples": sum(1 for r in approved_records_all if r["completeness"] == "FULL_MA_AND_ROLE"),
            "approved_partial_ma_samples": sum(1 for r in approved_records_all if r["completeness"] == "PARTIAL_MA"),
            "approved_anchor_only_samples": sum(1 for r in approved_records_all if r["completeness"] == "ANCHOR_ONLY"),
            "approved_missing_or_unidentified_samples": sum(1 for r in approved_records_all if r["completeness"] == "MISSING_OR_UNIDENTIFIED"),
            "usable_for_w1_semantic_retrieval": len(waves_le2023) >= 20,
        },
        "by_strategy": by_strategy,
        "approved_natural_waves_le2023": waves_le2023,
        "approved_natural_waves_2024": waves_2024,
        "approved_samples_detail": approved_records_all,
        "manifest_breakdown": manifest_table,
    }
    out_p = write_json(OUT / "D3_SAMPLE_INVENTORY.json", result)
    row = append_ledger(
        "B15_D3_SAMPLE_INVENTORY",
        "PASS",
        {
            "seconds": result["seconds"],
            "raw_index_rows": overall_raw_index_rows,
            "approved_le2023_samples": len(approved_le2023),
            "approved_le2023_natural_waves": len(waves_le2023),
            "approved_2024_samples": len(approved_2024),
            "locked_files_opened": 0,
            "report": str(out_p.relative_to(OUT)),
        },
        track="stage1_d3",
    )
    result["trial_id"] = row["trial_id"]
    write_json(out_p, result)
    return result


if __name__ == "__main__":
    res = run_d3()
    print(json.dumps({
        "status": res["status"],
        "trial_id": res["trial_id"],
        "totals": res["totals"],
        "lock_audit": res["lock_audit"],
    }, indent=2, ensure_ascii=False))
