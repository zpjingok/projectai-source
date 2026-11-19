"""Within-box sequence and fixed-SMA counterfactual, design-set diagnostics only.

After inspecting the labeled bars, retain two nested descriptions of the connected
pattern. Controls are past windows on the same frozen chart with comparable
terminal body, chart direction, length and pre-window SMA20 slope sign.
"""
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STUDY = next((ROOT / "strategy-research-v2").glob("STR-V2-0010_*"))
OBJECTS = ROOT / "strategy-research-v2/_objects/datasets/v1/sha256"
PERIODS = (3, 5, 10, 20)


def read_prices(sample):
    ref = json.loads((ROOT / sample["snapshot_path"]).read_bytes())
    if ref.get("schema") == "frozen-dataset-ref/v1":
        with gzip.open(OBJECTS / (ref["sha256"] + ".json.gz")) as stream:
            ref = json.load(stream)
    bars = sorted(ref["bars"], key=lambda bar: bar["time"])
    times = {bar["time"]: i for i, bar in enumerate(bars)}
    assert len(times) == len(bars)
    return bars, times


def indicators(bars, start, end, direction):
    # 21 preceding closes supply both SMA20 slopes before the window.
    if start < 21:
        return None
    if any(b.get("is_complete") is False for b in bars[start-21:end+1]):
        return None
    window = bars[start:end+1]
    moves = [direction * (b["close"] - b["open"]) for b in window]
    tr = [max(bars[j]["high"], bars[j-1]["close"]) - min(bars[j]["low"], bars[j-1]["close"])
          for j in range(end-14, end)]
    atr = mean(tr)
    if atr <= 0:
        return None
    first, last = window[0], window[-1]
    both = len(moves) >= 3 and moves[0] > 0 and moves[-1] > 0
    wave = both and min(moves[1:-1]) < 0
    reclaim = direction * (last["close"] - first["open"]) / atr
    turns = {}
    for p in PERIODS:
        prev = direction * (bars[end-1]["close"] - bars[end-p-1]["close"])
        flat = direction * (last["open"] - bars[end-p]["close"])
        actual = direction * (last["close"] - bars[end-p]["close"])
        pivot = mean(b["close"] for b in bars[end-p+1:end])
        body_cross = direction * (last["open"] - pivot) <= 0 < direction * (last["close"] - pivot)
        turns[str(p)] = {"body_cross": body_cross, "was_nonpositive": prev <= 0, "actual_turn": prev <= 0 < actual,
                         "body_necessary": prev <= 0 and flat <= 0 < actual,
                         "actual_slope_atr": actual / (p * atr),
                         "flat_body_slope_atr": flat / (p * atr)}
    return {"n": len(moves), "sequence": "".join("+" if x > 0 else "-" if x < 0 else "0" for x in moves),
            "ends": both, "wave": wave, "reclaim_atr": reclaim, "bridge": wave and reclaim >= 0,
            "terminal_body_atr": moves[-1] / atr,
            "pre_trend": direction * (bars[start-1]["close"] - bars[start-21]["close"]) > 0,
            "turns": turns}


def main():
    audit = json.loads((HERE / "evidence.json").read_bytes())
    matched = {r["id"]: r["matched_control"] for r in audit["samples"]}
    samples = []
    marked = defaultdict(list)
    for p in sorted((STUDY / "系统记录/samples").glob("S-*.json")):
        sample = json.loads(p.read_bytes())
        if sample.get("deleted"):
            continue
        tags = [t for t in sample.get("research_meta", {}).get("groups", []) if not t.lower().startswith("ai:")]
        box = sample["entry_candles"]
        key = sample["contract_id"], sample["timeframe"]
        marked[key].append((box["start_time"], box["end_time"]))
        samples.append((sample, tags, key))

    cache = {}
    rows = []
    for sample, tags, key in samples:
        if not {"顶底连k", "let_ma_拐头", "穿越均线"}.intersection(tags):
            continue
        file = sample["snapshot_path"]
        if file not in cache:
            cache[file] = read_prices(sample)
        bars, times = cache[file]
        box = sample["entry_candles"]
        start, end = (times[box[k]] for k in ("start_time", "end_time"))
        direction = 1 if sample["direction"] == "long" else -1
        feat = indicators(bars, start, end, direction)
        row = {"id": "STR-V2-0010/" + sample["id"], "tags": tags, "features": feat,
               "contract": key[0], "period": key[1], "start": box["start_time"], "end": box["end_time"]}
        control = matched[row["id"]]
        if control:
            row["paired_features"] = indicators(bars, times[control["start_open"]], times[control["end_open"]], direction)
        rows.append(row)
        if feat is None or "顶底连k" not in tags:
            continue
        candidates = []
        for j in range(max(21 + end - start, start-600), start):
            i = j - (end - start)
            if any(a <= bars[j]["time"] and b >= bars[i]["time"] for a, b in marked[key]):
                continue
            other = indicators(bars, i, j, direction)
            if other is None or other["pre_trend"] != feat["pre_trend"]:
                continue
            if abs(other["terminal_body_atr"] - feat["terminal_body_atr"]) > abs(feat["terminal_body_atr"]) * 0.25:
                continue
            candidates.append({"end": bars[j]["time"], "ends": other["ends"], "wave": other["wave"],
                               "bridge": other["bridge"]})
        row["controls"] = candidates
    run95 = next((ROOT / "e08_backtest/runs").glob("*95_goodk_sample*"))
    logged_adds = set()
    for name in ("kcount_tags_log", "fractal_tags_log", "fractal_tags_v2_log_k12", "fractal_tags_v2_log_top_before_box"):
        for entry in json.loads((run95 / (name + ".json")).read_bytes()):
            for tag in set(entry["groups_after"]) - set(entry["groups_before"]):
                logged_adds.add((entry["id"], entry["revision_after"], tag))
    provenance = defaultdict(list)
    for sample, tags, _ in samples:
        sid = "STR-V2-0010/" + sample["id"]
        for tag in tags:
            added = [item["revision"] for item in sample.get("correction_history", [])
                     for change in item.get("changes", []) if change["field"] == "research_meta"
                     and tag in set((change.get("new") or {}).get("groups", [])) - set((change.get("old") or {}).get("groups", []))]
            if (sid, max(added, default=1), tag) in logged_adds:
                provenance[tag].append(sid)
    out = {"known_batch_added": provenance, "design": "Connected sequence inferred after viewing its tagged cases. No outcome data used. "
           "Primary turn is SMA5 at box end. SMA3 and SMA10 are separate sensitivity views. SMA20 added after inspecting the S-0539 counterexample.",
           "n_active": len(samples), "tag_count": dict(Counter(t for _,tags,_ in samples for t in tags)),
           "rows": rows}
    (HERE / "sequence.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
