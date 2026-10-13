"""Loose candidate generation over the configured contracts and timeframes.

A candidate is a completed bar where, for one direction and one short pair,
either the slow line resumes trend-direction slope after a pullback, or the
fast line crosses the slow line in trend direction, while at least one longer
MA slopes with the trend.  The rule is deliberately loose; ranking is the
scorer's job.
"""
from __future__ import annotations

import hashlib
from typing import Any, Callable

from .features import SHORT_PAIRS, compute, prepare

DIRECTIONS = ("long", "short")
DEDUP_BARS = 3


def candidate_id(contract_id: str, timeframe: str, time: int, direction: str, pair: tuple[int, int]) -> str:
    raw = f"{contract_id}|{timeframe}|{int(time)}|{direction}|{pair[0]}-{pair[1]}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def is_event(cur: dict[str, float], prev: dict[str, float] | None) -> bool:
    if cur["trend_count"] < 1:
        return False
    resumed = cur["s_recovery_len"] == 1 and cur["s_pullback_len"] >= 2
    crossed = cur["cross_recent"] == 1 and cur["cross_bars_ago"] == 0
    return resumed or crossed


def dataset_candidates(dataset: dict[str, Any]) -> list[dict[str, Any]]:
    rows = dataset.get("bars") or []
    prep = prepare(rows)
    cid, tf = dataset["contract_id"], dataset["timeframe"]
    out = []
    for direction in DIRECTIONS:
        for pair in SHORT_PAIRS:
            feats = compute(prep, direction, pair)
            last = None
            for i, f in enumerate(feats):
                if f is None or not is_event(f, feats[i - 1] if i else None):
                    continue
                if last is not None and i - last <= DEDUP_BARS:
                    continue
                last = i
                t = int(prep["time"][i])
                out.append({
                    "id": candidate_id(cid, tf, t, direction, pair),
                    "contract_id": cid, "timeframe": tf, "dataset_id": dataset.get("dataset_id"),
                    "time": t, "index": i, "direction": direction, "pair": list(pair),
                    "features": f,
                })
    out.sort(key=lambda c: (c["time"], c["direction"], c["pair"]))
    return out


def build_pool(contract_ids: list[str], timeframes: list[str], load: Callable[[str, str], dict[str, Any]]) -> dict[str, Any]:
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
            found = dataset_candidates(ds)
            candidates.extend(found)
            sources.append({"contract_id": cid, "timeframe": tf, "dataset_id": ds.get("dataset_id"),
                            "bars": len(ds["bars"]), "candidates": len(found)})
    return {"schema": "aesthetic-candidate-pool/v1", "sources": sources, "candidates": candidates}
