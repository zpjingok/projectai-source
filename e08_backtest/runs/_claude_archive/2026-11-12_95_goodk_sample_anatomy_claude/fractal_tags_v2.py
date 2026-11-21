"""v2 of fractal_tags.py (Claude 2026-11-15, after ZPJ: K1 / K2 cannot be 顶/底分型 — a fractal needs 3+ bars, and the
tag describes the K group he drew). v1 counted a fractal whose left / middle bars were BEFORE the box.
v2 rule: 顶分型 (short) / 底分型 (long) only if a complete 3-bar fractal (after Chan containment) lies inside the box:
its left merged bar starts at or after the box's first bar. 顺势K unchanged from v1. Everything else: no tag.
Dry run prints the diff against the tags now on disk; --apply rewrites only the three tags, only on samples whose
current 分型/顺势 tag is still exactly what v1 saved (fractal_tags_log.json), so hand edits are never overwritten.
Log fractal_tags_v2_log.json.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

import extract as X
from apply_kcount_tags import call
from fractal_tags import BACK, TAGS, classify
from kgroup_geometry import chan_merge

H = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8780/api/strategies/STR-V2-0010/samples/"


def inside_fractal(s, bars):
    _, t, o, h, l, c = bars
    a = int(np.searchsorted(t, s["entry_candles"]["start_time"]))
    e = int(np.searchsorted(t, s["entry_candles"]["end_time"]))
    d = 1 if s["direction"] == "long" else -1
    H_, L_ = (h, l) if d > 0 else (-l, -h)
    m = chan_merge(H_, L_, max(0, e - BACK), e)
    return any(m[j - 1][2] >= a and m[j][1] < m[j - 1][1] and m[j][1] < m[j + 1][1] for j in range(1, len(m) - 1))


def main(apply):
    idx = json.loads((X.STRAT / "系统记录" / "samples" / "current-index.json").read_text())
    v1 = {r["id"]: r for r in json.loads((H / "fractal_tags_log.json").read_text())}
    cache, plan = {}, []
    for r in idx["samples"]:
        s = json.loads((X.STRAT / r["sample_path"]).read_text())
        if s["snapshot_path"] not in cache:
            cache[s["snapshot_path"]] = X.load_bars(s)
        bars = cache[s["snapshot_path"]]
        kind, v1_tag, n, _ = classify(s, bars)
        ins = inside_fractal(s, bars)
        tag = ("顶分型" if s["direction"] == "short" else "底分型") if ins else ("顺势K" if v1_tag == "顺势K" else None)
        fid = f"STR-V2-0010/{s['id']}"
        now = [g for g in (s.get("research_meta") or {}).get("groups") or [] if g in TAGS]
        plan.append({"id": fid, "n_bars": n, "direction": s["direction"], "v1_kind": kind, "inside_fractal": ins,
                     "now": now, "want": [tag] if tag else []})
    grp = lambda n: "K1" if n == 1 else "K2" if n == 2 else "K3" if n == 3 else "K>3"
    change = [p for p in plan if p["now"] != p["want"]]
    out = {"by_tag_kgroup": dict(Counter(f"{(p['want'] or ['(none)'])[0]} | {grp(p['n_bars'])}" for p in plan)),
           "changes": dict(Counter(f"{grp(p['n_bars'])}: {p['now'] or ['(none)']} -> {p['want'] or ['(none)']}" for p in change)),
           "n_change": len(change), "plan": plan}
    (H / "fractal_tags_v2_plan.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("v2 tags by group", sorted(out["by_tag_kgroup"].items()))
    print("changes", len(change), sorted(out["changes"].items()))
    if not apply:
        return
    log = []
    ids = set(sys.argv[sys.argv.index("--ids") + 1].split(",")) if "--ids" in sys.argv else None   # 11-15: the 10 whose fractal top is before the box
    only12 = "--k12-only" in sys.argv   # 11-15: ZPJ flagged K1/K2 only; K3+ waits for his call
    for p in change:
        if only12 and p["n_bars"] > 2:
            continue
        if ids and p["id"].split("/")[1] not in ids:
            continue
        sid = p["id"].split("/")[1]
        smp = call(BASE + sid)["sample"]
        rm = smp.get("research_meta") or {}
        before = list(rm.get("groups") or [])
        cur = [g for g in before if g in TAGS]
        if p["id"] not in v1 or cur != [g for g in v1[p["id"]]["groups_after"] if g in TAGS]:
            continue   # not set by v1, or ZPJ changed it by hand since: leave it
        want = [g for g in before if g not in TAGS] + p["want"]
        new = call(BASE + sid, {"research_meta": {**rm, "groups": want}, "expected_revision": smp["revision"]})["sample"]
        assert new["research_meta"]["groups"] == want, sid
        log.append({"id": p["id"], "revision_before": smp["revision"], "revision_after": new["revision"],
                    "groups_before": before, "groups_after": want})
    (H / ("fractal_tags_v2_log_k12.json" if only12 else "fractal_tags_v2_log_top_before_box.json" if ids else "fractal_tags_v2_log.json")).write_text(json.dumps(log, ensure_ascii=False, indent=1))
    print("saved", len(log))


if __name__ == "__main__":
    main("--apply" in sys.argv)
