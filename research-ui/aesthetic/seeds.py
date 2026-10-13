"""Turn existing human judgments into starting labels.

Two sources, both read-only:

* user samples of the MA strategies (label ``like``): the decision bar is the
  user's main judgment / entry / confirmation time; samples without one are
  skipped instead of guessing.
* reviewed machine hits with an explicit shape verdict (``pattern_fit``
  match / mismatch / uncertain -> like / dislike / unsure).  Outcome-only
  feedback is not a shape verdict and is ignored.

The short pair comes from user-marked pullback-end segments when present,
otherwise it is inferred from the nearest candidate event and recorded as
inferred.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from .candidates import candidate_id, is_event
from .features import SHORT_PAIRS, compute, prepare

MA_STRATEGY_PREFIXES = ("STR-V2-0002", "STR-V2-0003", "STR-V2-0005", "STR-V2-0006",
                        "STR-V2-0007", "STR-V2-0008", "STR-V2-0009")
TIME_FIELDS = ("main_judgment_time", "entry_time", "confirmation_time")
PATTERN_FIT_LABEL = {"match": "like", "mismatch": "dislike", "uncertain": "unsure"}
LOOKBACK_EVENT_BARS = 5


def _ma_folders(strategy_root: Path):
    return [f for f in sorted(strategy_root.iterdir()) if f.is_dir() and f.name.startswith(MA_STRATEGY_PREFIXES)]


def iter_samples(strategy_root: Path, timeframes: list[str]):
    for folder in _ma_folders(strategy_root):
        index_path = folder / "系统记录" / "samples" / "current-index.json"
        if not index_path.is_file():
            continue
        index = json.loads(index_path.read_text(encoding="utf-8"))
        for item in index.get("samples", []):
            if item.get("timeframe") not in timeframes:
                continue
            sample = json.loads((folder / item["sample_path"]).read_text(encoding="utf-8"))
            if sample.get("deleted") or sample.get("deleted_at"):
                continue
            yield folder.name, sample


def iter_reviewed_hits(strategy_root: Path, timeframes: list[str]):
    for folder in _ma_folders(strategy_root):
        path = folder / "当前研究" / "已评价命中.json"
        if not path.is_file():
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        for run in doc.get("runs", []):
            matches = {m.get("match_id"): m for m in run.get("matches", [])}
            for fb in run.get("latest_feedback", []):
                label = PATTERN_FIT_LABEL.get(fb.get("pattern_fit"))
                m = matches.get(fb.get("match_id"))
                if label is None or m is None or m.get("timeframe") not in timeframes:
                    continue
                yield folder.name, m, fb, label


def _pair_from_segments(sample: dict[str, Any]) -> tuple[int, int] | None:
    periods = {s.get("period") for s in sample.get("ma_segments") or []
               if s.get("semantic_role") == "pullback_end_evidence"}
    for pair in SHORT_PAIRS:
        if set(pair) <= periods:
            return pair
    return None


def _infer_pair(prep, direction, idx):
    best = None
    for p in SHORT_PAIRS:
        feats = compute(prep, direction, p)
        for back in range(LOOKBACK_EVENT_BARS + 1):
            j = idx - back
            if j >= 0 and feats[j] is not None and is_event(feats[j], None):
                if best is None or back < best[0]:
                    best = (back, p)
                break
    return best[1] if best else (5, 10)


def build_seeds(strategy_root: Path, timeframes: list[str], load: Callable[[str, str], dict[str, Any]]) -> dict[str, Any]:
    seeds, skipped, cache = [], [], {}

    def add(contract_id, timeframe, t0, direction, pair, label, ref):
        key = (contract_id, timeframe)
        if key not in cache:
            ds = load(*key)
            cache[key] = (ds, prepare(ds["bars"]))
        ds, prep = cache[key]
        idx = next((i for i, t in enumerate(prep["time"]) if t == int(t0)), None)
        if idx is None:
            skipped.append({**ref, "reason": "decision bar not in current data"}); return
        pair_source = "user" if pair else "inferred"
        pair = pair or _infer_pair(prep, direction, idx)
        f = compute(prep, direction, pair)[idx]
        if f is None:
            skipped.append({**ref, "reason": "features unavailable at decision bar"}); return
        seeds.append({
            "id": candidate_id(contract_id, timeframe, int(t0), direction, pair),
            "contract_id": contract_id, "timeframe": timeframe, "dataset_id": ds.get("dataset_id"),
            "time": int(t0), "index": idx, "direction": direction, "pair": list(pair),
            "pair_source": pair_source, "features": f, "label": label, "source": ref,
        })

    for strategy, sample in iter_samples(strategy_root, timeframes):
        ref = {"kind": "user_sample", "strategy": strategy, "sample_id": sample.get("id"), "revision": sample.get("revision")}
        t0 = next((sample.get(k) for k in TIME_FIELDS if isinstance(sample.get(k), (int, float))), None)
        if t0 is None or sample.get("direction") not in ("long", "short"):
            skipped.append({**ref, "reason": "no decision time or direction"}); continue
        add(sample["contract_id"], sample["timeframe"], t0, sample["direction"], _pair_from_segments(sample), "like", ref)

    for strategy, m, fb, label in iter_reviewed_hits(strategy_root, timeframes):
        ref = {"kind": "reviewed_match", "strategy": strategy, "run_id": fb.get("run_id"),
               "match_id": fb.get("match_id"), "pattern_fit": fb.get("pattern_fit"), "fingerprint": fb.get("fingerprint")}
        add(m["contract_id"], m["timeframe"], m["signal_time"], m["direction"], None, label, ref)

    unique = {}
    for s in seeds:
        unique.setdefault(s["id"], s)
    return {"schema": "aesthetic-seeds/v1", "seeds": list(unique.values()), "skipped": skipped}
