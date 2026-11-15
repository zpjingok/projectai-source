"""ZPJ 2026-11-15: tag the existing good-K samples (STR-V2-0010) by the number of bars in the entry box.
Does exactly what the workbench button 「按K线根数建议」 does (static/sample-batch.js suggestChange/mergeSuggestion):
count from GET /api/strategies/<id>/samples/<id>/candle-bars, tag K1/K2/K3/K>3, the new count tag replaces an
old count tag, other tags are kept; saved with PATCH + expected_revision, so every change is a new revision
(old revision stays in revisions/). Goes through the running workbench (8780); never writes sample files directly.

usage: python apply_kcount_tags.py [--strategy STR-V2-0013] [--apply]
  default STR-V2-0010 (good K, entry box; log kcount_tags_log.json); STR-V2-0013 = danger K, exit box
  (11-15 ZPJ ok; log kcount_tags_log_STR-V2-0013.json). Without --apply: dry run.
"""
import json
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

H = Path(__file__).resolve().parent
ROOT = H.parents[2]
is_kcount = lambda t: re.fullmatch(r"K(\d+|>\d+)", str(t), re.I) is not None


def call(url, body=None):
    req = urllib.request.Request(url, method="PATCH" if body is not None else "GET",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main(apply, sid_strat):
    BASE = f"http://127.0.0.1:8780/api/strategies/{sid_strat}/samples/"
    IDX = next((ROOT / "strategy-research-v2").glob(sid_strat + "_*")) / "系统记录" / "samples" / "current-index.json"
    box = "exit_candles" if call(f"http://127.0.0.1:8780/api/strategies/{sid_strat}").get("strategy", {}).get("purpose") == "exit" else "entry_candles"
    print(sid_strat, "box", box)
    ids = [r["id"] for r in json.loads(IDX.read_text())["samples"]]
    plan, log, tally = [], [], Counter()
    for sid in ids:
        s = call(BASE + sid)["sample"]
        if s.get("deleted"):
            tally["deleted, skipped"] += 1
            continue
        n = call(BASE + sid + "/candle-bars").get(box)
        if not n or n <= 0:
            tally["no box"] += 1
            continue
        tag = f"K{n}" if n <= 3 else "K>3"
        before = list((s.get("research_meta") or {}).get("groups") or [])
        want = [tag] + [t for t in before if not is_kcount(t) and t != tag]
        tally[tag] += 1
        if want == before:
            tally["already right"] += 1
            continue
        plan.append((sid, s["revision"], before, want, s.get("research_meta") or {}))
    print("samples", len(ids), dict(tally), "to change", len(plan))
    if not apply:
        for sid, rev, before, want, _ in plan[:10]:
            print(" ", sid, "r", rev, before, "->", want)
        return
    for sid, rev, before, want, rm in plan:
        out = call(BASE + sid, {"research_meta": {**rm, "groups": want}, "expected_revision": rev})
        new = out["sample"]
        assert new["research_meta"]["groups"] == want, sid
        log.append({"id": f"{sid_strat}/{sid}", "revision_before": rev, "revision_after": new["revision"],
                    "groups_before": before, "groups_after": want})
    (H / ("kcount_tags_log.json" if sid_strat == "STR-V2-0010" else f"kcount_tags_log_{sid_strat}.json")).write_text(json.dumps(log, ensure_ascii=False, indent=1))
    print("saved", len(log))


if __name__ == "__main__":
    a = sys.argv
    main("--apply" in a, a[a.index("--strategy") + 1] if "--strategy" in a else "STR-V2-0010")
