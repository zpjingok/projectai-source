"""Loose candidate generation over the configured contracts and timeframes.

A candidate is a completed bar where, for one direction and one S line,
the S line's pullback slope bends back toward the trend, or the S line
resumes trend-direction slope after a pullback, or some shorter MA crosses
the S line in trend direction, while at least one longer
MA slopes with the trend.  The rule is deliberately loose; ranking is the
scorer's job.
"""
from __future__ import annotations

import hashlib
import random
from typing import Any, Callable

from .features import FEATURES_VERSION, MIN_RUN, S_LINES, compute, cross_period, prepare

DIRECTIONS = ("long", "short")
DEDUP_BARS = 3
# Per contract and level, keep a random subset so the daily pool stays a manageable size;
# the subset changes with the pool date, so every candidate gets its turn over time.
POOL_CAP_PER_DATASET = 60
CANDIDATE_GENERATOR_VERSION = "loose-events-v2"

_DATASET_CANDIDATES_CACHE: dict[tuple[str, str, str, int], list[dict[str, Any]]] = {}


def candidate_id(contract_id: str, timeframe: str, time: int, direction: str, s_period: int) -> str:
    raw = f"{contract_id}|{timeframe}|{int(time)}|{direction}|S{s_period}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def is_event(cur: dict[str, float], prev: dict[str, float] | None) -> bool:
    if cur["trend_count"] < 1:
        return False
    resumed = cur["s_recovery_len"] == 1 and cur["s_pullback_len"] >= MIN_RUN
    crossed = cur["cross_recent"] == 1 and cur["cross_bars_ago"] == 0
    bent = cur["s_turning"] == 1 and cur["s_since_bottom"] == 1
    return resumed or crossed or bent


def make_candidate(contract_id, timeframe, dataset_id, time, index, direction, s_period, features) -> dict[str, Any]:
    return {
        "id": candidate_id(contract_id, timeframe, time, direction, s_period),
        "contract_id": contract_id, "timeframe": timeframe, "dataset_id": dataset_id,
        "time": int(time), "index": index, "direction": direction, "s_period": s_period,
        "cross_period": cross_period(s_period, features["cross_gap"]), "features": features,
    }


def dataset_candidates(dataset: dict[str, Any]) -> list[dict[str, Any]]:
    rows = dataset.get("bars") or []
    prep = prepare(rows)
    cid, tf = dataset["contract_id"], dataset["timeframe"]
    out = []
    for direction in DIRECTIONS:
        for s in S_LINES:
            feats = compute(prep, direction, s)
            last = None
            for i, f in enumerate(feats):
                if f is None or not is_event(f, feats[i - 1] if i else None):
                    continue
                if last is not None and i - last <= DEDUP_BARS:
                    continue
                last = i
                out.append(make_candidate(cid, tf, dataset.get("dataset_id"), prep["time"][i], i, direction, s, f))
    out.sort(key=lambda c: (c["time"], c["direction"], c["s_period"]))
    return out


def build_pool(contract_ids: list[str], timeframes: list[str], load: Callable[[str, str], dict[str, Any]],
               *, sample_key: str = "") -> dict[str, Any]:
    candidates, sources = [], []
    for cid in contract_ids:
        for tf in timeframes:
            try:
                ds = load(cid, tf)
            except Exception as exc:  # unavailable timeframe for this contract
                sources.append({"contract_id": cid, "timeframe": tf, "error": str(exc)})
                continue
            if not ds.get("bars"):
                sources.append({"contract_id": cid, "timeframe": tf, "error": "no bars"})
                continue
            did = ds.get("dataset_id")
            cache_key = (str(did or ""), FEATURES_VERSION, CANDIDATE_GENERATOR_VERSION, DEDUP_BARS)
            if did and cache_key in _DATASET_CANDIDATES_CACHE:
                found = _DATASET_CANDIDATES_CACHE[cache_key]
            else:
                found = dataset_candidates(ds)
                if did:
                    _DATASET_CANDIDATES_CACHE[cache_key] = found
            kept = found
            if len(found) > POOL_CAP_PER_DATASET:
                kept = random.Random(f"{sample_key}|{cid}|{tf}").sample(found, POOL_CAP_PER_DATASET)
            candidates.extend(kept)
            sources.append({"contract_id": cid, "timeframe": tf, "dataset_id": ds.get("dataset_id"),
                            "bars": len(ds["bars"]), "candidates": len(found), "kept": len(kept)})
    return {"schema": "aesthetic-candidate-pool/v9", "sources": sources, "candidates": candidates}
