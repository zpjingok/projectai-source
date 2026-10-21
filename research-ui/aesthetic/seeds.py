"""Turn existing human judgments into starting labels.

Strategies are found through ``strategy-research-v2/index.json``: every
entry strategy with ``research_object == "ma"``.  Two sources, both read-only:

* user samples of the MA strategies (label ``like``): the decision bar is the
  user's main judgment / entry / confirmation time; samples without one are
  skipped instead of guessing.
* reviewed machine hits with an explicit shape verdict (``pattern_fit``
  match / mismatch / uncertain -> like / dislike / unsure).  Outcome-only
  feedback is not a shape verdict and is ignored.

The S line is the marked pullback-end MA whose slope bottom is closest at
or before the decision bar (the trigger).  Other marked lines still count
toward the several-MAs-in-S features.  If the user marked none, it is
inferred from the nearest candidate event and recorded as inferred.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from .candidates import is_event, make_candidate
from .features import S_LINES, _Swing, compute, prepare

TIME_FIELDS = ("main_judgment_time", "entry_time", "confirmation_time")
PATTERN_FIT_LABEL = {"match": "like", "mismatch": "dislike", "uncertain": "unsure"}
LOOKBACK_EVENT_BARS = 5


def _ma_folders(strategy_root: Path):
    """Folders of every registered entry strategy whose research object is MA."""
    index_path = strategy_root / "index.json"
    if not index_path.is_file():
        return []
    strategies = json.loads(index_path.read_text(encoding="utf-8")).get("strategies", {})
    folders = []
    for item in strategies.values():
        if item.get("purpose") != "entry" or item.get("research_object") != "ma" or not item.get("folder"):
            continue
        folder = strategy_root.parent / item["folder"]
        if folder.is_dir():
            folders.append(folder)
    return sorted(folders)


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


def _marked_s_periods(sample: dict[str, Any]) -> list[int]:
    periods = {s.get("period") for s in sample.get("ma_segments") or []
               if s.get("semantic_role") == "pullback_end_evidence"}
    return [p for p in S_LINES if p in periods]


def _s_from_marked(prep, direction: str, idx: int, marked: list[int]) -> int | None:
    """Among marked S lines, the one whose slope bottom is closest at or before idx.

    On a tie the faster (shorter-period) MA wins, matching the line the user
    times the 回调结束点 on.  If none have a recorded bottom by idx, fall back
    to the slowest marked line so the seed stays user-specified.
    """
    if not marked:
        return None
    d = 1.0 if direction == "long" else -1.0
    best = None  # (ago, period): smaller ago wins; on a tie, shorter period
    for p in marked:
        series = prep["ma"].get(p)
        if series is None:
            continue
        sw = _Swing()
        for i in range(idx + 1):
            sw.update(i, series, d)
        if not (sw.recovering or sw.neg_run > 0) or sw.pb_min_idx is None:
            continue
        cand = (sw.since_bottom(idx), p)
        if best is None or cand < best:
            best = cand
    return best[1] if best else marked[-1]


def _infer_s(prep, direction, idx):
    best = None
    for p in S_LINES:
        feats = compute(prep, direction, p)
        for back in range(LOOKBACK_EVENT_BARS + 1):
            j = idx - back
            if j >= 0 and feats[j] is not None and is_event(feats[j], None):
                if best is None or back < best[0]:
                    best = (back, p)
                break
    return best[1] if best else 10


def build_seeds(strategy_root: Path, timeframes: list[str], load: Callable[[str, str], dict[str, Any]]) -> dict[str, Any]:
    seeds, skipped, cache = [], [], {}

    def add(contract_id, timeframe, t0, direction, marked, label, ref):
        key = (contract_id, timeframe)
        if key not in cache:
            ds = load(*key)
            cache[key] = (ds, prepare(ds["bars"]))
        ds, prep = cache[key]
        idx = next((i for i, t in enumerate(prep["time"]) if t == int(t0)), None)
        if idx is None:
            skipped.append({**ref, "reason": "decision bar not in current data"}); return
        marked = list(marked or [])
        s_source = "user" if marked else "inferred"
        s_period = _s_from_marked(prep, direction, idx, marked) if marked else _infer_s(prep, direction, idx)
        f = compute(prep, direction, s_period)[idx]
        if f is None:
            skipped.append({**ref, "reason": "features unavailable at decision bar"}); return
        seeds.append({**make_candidate(contract_id, timeframe, ds.get("dataset_id"), t0, idx, direction, s_period, f),
                      "s_source": s_source, "label": label, "source": ref})

    for strategy, sample in iter_samples(strategy_root, timeframes):
        ref = {"kind": "user_sample", "strategy": strategy, "sample_id": sample.get("id"), "revision": sample.get("revision")}
        t0 = next((sample.get(k) for k in TIME_FIELDS if isinstance(sample.get(k), (int, float))), None)
        if t0 is None or sample.get("direction") not in ("long", "short"):
            skipped.append({**ref, "reason": "no decision time or direction"}); continue
        ref["pullback_end_periods"] = sorted({s.get("period") for s in sample.get("ma_segments") or []
                                              if s.get("semantic_role") == "pullback_end_evidence"} - {None})
        add(sample["contract_id"], sample["timeframe"], t0, sample["direction"], _marked_s_periods(sample), "like", ref)

    for strategy, m, fb, label in iter_reviewed_hits(strategy_root, timeframes):
        ref = {"kind": "reviewed_match", "strategy": strategy, "run_id": fb.get("run_id"),
               "match_id": fb.get("match_id"), "pattern_fit": fb.get("pattern_fit"), "fingerprint": fb.get("fingerprint")}
        add(m["contract_id"], m["timeframe"], m["signal_time"], m["direction"], None, label, ref)

    unique = {}
    for s in seeds:
        unique.setdefault(s["id"], s)
    return {"schema": "aesthetic-seeds/v1", "seeds": list(unique.values()), "skipped": skipped}
