"""Scratch: look at sample metadata only (no forward bars)."""
import sys, collections, json
sys.path.insert(0, "/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude")
import kit
S = kit.entry_samples()
print(len(S))
print(collections.Counter((r["study"], r["group"]) for r in S))
print(sorted(collections.Counter((r["study"], r["tf"]) for r in S).items()))
c = collections.Counter((r["contract_id"]) for r in S); print(len(c), c.most_common(30))
for r in S:
    x = r["raw"]
    if x.get("note"): print("NOTE", r["study"], r["id"], x["note"][:200])
for r in [r for r in S if r["study"] == "0010"][:5]:
    print(r["id"], r["tf"], r["candles"], r["t"])
x = [r for r in S if r["study"] == "0012"][0]["raw"]
print(json.dumps({k: v for k, v in x.items() if k not in ("ma_config",)}, ensure_ascii=False, indent=1)[:4000])
