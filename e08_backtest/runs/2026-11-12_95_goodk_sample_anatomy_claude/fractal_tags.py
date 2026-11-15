"""ZPJ 2026-11-15: proposed 顶分型 / 底分型 / 顺势K tags for the good-K samples (STR-V2-0010), from the same mechanical
definition as kgroup_geometry.py (mirrored to long; Chan containment over the 30 bars before the box end, 3-bar fractal).
  - last bar completes a fractal, or a fractal is completed inside the box -> short: 顶分型, long: 底分型
  - no fractal in the box and the 10-bar counter extreme is >= 4 bars back -> 顺势K
  - last bar is itself the 10-bar counter extreme (one-bar spike) / other -> no tag (listed for ZPJ)
Computed on the frozen chart ZPJ drew on; uses whatever history the chart has (no controls needed).
Dry run writes fractal_tags_plan.json. --apply saves through the workbench (PATCH + expected_revision), keeps all
other tags, and skips any sample that already has one of the three tags (hand tags win). Log fractal_tags_log.json.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

import extract as X
from apply_kcount_tags import call
from kgroup_geometry import chan_merge

H = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8780/api/strategies/STR-V2-0010/samples/"
TAGS = ("顶分型", "底分型", "顺势K")
W, BACK = 10, 30


def classify(s, bars):
    _, t, o, h, l, c = bars
    a = int(np.searchsorted(t, s["entry_candles"]["start_time"]))
    e = int(np.searchsorted(t, s["entry_candles"]["end_time"]))
    d = 1 if s["direction"] == "long" else -1
    H_, L_ = (h, l) if d > 0 else (-l, -h)
    w0 = max(0, e - W + 1)
    lag = e - (w0 + int(np.argmin(L_[w0:e + 1])))
    m = chan_merge(H_, L_, max(0, e - BACK), e)
    now = len(m) >= 3 and m[-2][1] < m[-3][1] and m[-2][1] < m[-1][1]
    box = False
    for j in range(len(m) - 2, 0, -1):
        if m[j + 1][3] < a:
            break
        if m[j][1] < m[j - 1][1] and m[j][1] < m[j + 1][1]:
            box = True
            break
    if lag == 0:
        kind = "spike"
    elif now:
        kind = "fractal_now"
    elif box:
        kind = "fractal_box"
    elif lag >= 4:
        kind = "with_trend"
    else:
        kind = "other"
    tag = {"fractal_now": "顶分型" if d < 0 else "底分型", "fractal_box": "顶分型" if d < 0 else "底分型",
           "with_trend": "顺势K"}.get(kind)
    return kind, tag, e - a + 1, e - max(0, e - BACK)


def main(apply):
    idx = json.loads((X.STRAT / "系统记录" / "samples" / "current-index.json").read_text())
    cache, plan = {}, []
    for r in idx["samples"]:
        s = json.loads((X.STRAT / r["sample_path"]).read_text())
        if s["snapshot_path"] not in cache:
            cache[s["snapshot_path"]] = X.load_bars(s)
        kind, tag, n, hist = classify(s, cache[s["snapshot_path"]])
        plan.append({"id": f"STR-V2-0010/{s['id']}", "direction": s["direction"], "tf": s["timeframe"], "n_bars": n,
                     "kind": kind, "tag": tag, "history_bars_used": hist})
    grp = lambda n: "K1" if n == 1 else "K2" if n == 2 else "K3" if n == 3 else "K>3"
    out = {"by_tag": dict(Counter(p["tag"] or f"(none: {p['kind']})" for p in plan)),
           "by_tag_dir": dict(Counter(f"{p['tag'] or '(none: ' + p['kind'] + ')'} | {p['direction']}" for p in plan)),
           "by_tag_kgroup": dict(Counter(f"{p['tag'] or '(none: ' + p['kind'] + ')'} | {grp(p['n_bars'])}" for p in plan)),
           "short_history": [p["id"] for p in plan if p["history_bars_used"] < BACK], "plan": plan}
    (H / "fractal_tags_plan.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for k in ("by_tag", "by_tag_dir", "by_tag_kgroup"):
        print(k, sorted(out[k].items()))
    print("short history (<30 bars before box end):", out["short_history"])
    if not apply:
        return
    log = []
    for p in plan:
        if not p["tag"]:
            continue
        sid = p["id"].split("/")[1]
        smp = call(BASE + sid)["sample"]
        rm = smp.get("research_meta") or {}
        before = list(rm.get("groups") or [])
        if any(t in before for t in TAGS):
            continue
        want = before + [p["tag"]]
        new = call(BASE + sid, {"research_meta": {**rm, "groups": want}, "expected_revision": smp["revision"]})["sample"]
        assert new["research_meta"]["groups"] == want, sid
        log.append({"id": p["id"], "revision_before": smp["revision"], "revision_after": new["revision"],
                    "groups_before": before, "groups_after": want, "kind": p["kind"]})
    (H / "fractal_tags_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1))
    print("saved", len(log))


if __name__ == "__main__":
    main("--apply" in sys.argv)
