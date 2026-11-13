#!/usr/bin/env python3
"""Run 75 (Claude), second look. look_22.py showed "any pair inverted" is true on ~90% of all bars, so it says nothing.
Here: fixed pair MA20/MA35. In each sample's marked window find the MA20 slope trough (fast line's weakest bar, fast still on
the trend side of slow). Report there: fast slope, slow slope, is slow faster than fast, did slow speed up over the 5 bars
before the trough, spread. Control: every MA20 slope trough (local min over +-5 bars) in the same series with spread > 0 and
slow slope > 0 -- the same numbers as base rates."""
import datetime as dt, glob, json, statistics as st, sys
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter
import e08_backtest.core_v1 as core

IDS = [("0012", s) for s in "0030 0321 0326 0328 0329 0330 0331 0332 0333 0334 0336 0337 0338 0339 0350 0372 0374 0375 0376".split()] + [("0015", s) for s in "0377 0379 0381".split()]
PF, PS = 20, 35
f = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%y-%m-%d %H:%M")


def feats(M, A, i, side):
    if i < 6 or not A[i] or any(M[p][k] is None for p in (PF, PS) for k in (i, i - 1, i - 5, i - 6)):
        return None
    a = A[i]
    sf = side * (M[PF][i] - M[PF][i - 1]) / a
    ss = side * (M[PS][i] - M[PS][i - 1]) / a
    ss5 = side * (M[PS][i - 5] - M[PS][i - 6]) / a
    return {"sf": sf, "ss": ss, "acc": ss - ss5, "sp": side * (M[PF][i] - M[PS][i]) / a}


rows, ctrl = [], []
print("sample             sym           tf   side trough          | fast slope | slow slope | slow>fast | slow accel(5) | spread | fast>=0")
for stid, sid in IDS:
    fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-{stid}*/系统记录/samples/S-{sid}.json"))[0]
    S = json.loads(Path(fp).read_text(encoding="utf-8"))
    sym = S["contract_id"].split(":", 1)[1]; tf = S["timeframe"]
    side = 1 if (S.get("direction") or S.get("evolution_direction")) == "long" else -1
    raw = data_adapter.bars(ROOT, sym, tf, limit=200000, contract_id=S["contract_id"], copy_result=False)["bars"]
    bb = [b for b in raw if b.get("is_complete", True)]
    p = core.prepare_series(bb, include_long_mas=True)
    M, A = p["M"], p["A"]
    segs = [s for s in (S.get("ma_segments") or []) if int(s["period"]) in (PF, PS)] or (S.get("ma_segments") or [])
    t0 = min(int(s["start_time"]) for s in segs); t1 = max(int(s["end_time"]) for s in segs)
    w = [(i, feats(M, A, i, side)) for i, b in enumerate(bb) if t0 <= int(b["time"]) <= t1]
    w = [(i, x) for i, x in w if x]
    cand = [(i, x) for i, x in w if x["sp"] > 0] or w
    name = f"STR-V2-{stid}/S-{sid}"
    if not cand:
        print(f"{name} {sym:<13} {tf:<5} no usable bars (series {len(bb)} bars)"); continue
    i, x = min(cand, key=lambda q: q[1]["sf"])
    print(f"{name} {sym:<13} {tf:<5}{side:+d} {f(bb[i]['time'])} | {x['sf']:+.3f} | {x['ss']:+.3f} | {'Y' if x['ss'] > x['sf'] else 'n'} | {x['acc']:+.3f} | {x['sp']:+.2f} | {'Y' if x['sf'] >= 0 else 'n'}")
    rows.append({"sample": name, "sym": sym, "tf": tf, "trough": f(bb[i]["time"]), **{k: round(v, 4) for k, v in x.items()}})
    # control: all MA20 slope troughs in trend in this series
    F = [None] * len(bb)
    for k in range(70, len(bb)):
        if M[PS][k] is None or M[PS][k - 1] is None:
            continue
        sd = 1 if M[PS][k] > M[PS][k - 1] else -1
        F[k] = feats(M, A, k, sd)
    for k in range(75, len(bb) - 5):
        x0 = F[k]
        if not x0 or x0["sp"] <= 0 or x0["ss"] <= 0:
            continue
        nb = [F[j]["sf"] for j in range(k - 5, k + 6) if j != k and F[j]]
        # neighbours' fast slope measured with their own side; only keep troughs whose side is stable
        if len(nb) == 10 and x0["sf"] < min(nb):
            ctrl.append(x0)


def summ(L, label):
    n = len(L)
    print(f"{label}: n={n}  slow>fast {sum(x['ss'] > x['sf'] for x in L) / n:.0%}  fast>=0 {sum(x['sf'] >= 0 for x in L) / n:.0%}  slow accel>0 {sum(x['acc'] > 0 for x in L) / n:.0%}  "
          f"median fast {st.median(x['sf'] for x in L):+.3f} slow {st.median(x['ss'] for x in L):+.3f} accel {st.median(x['acc'] for x in L):+.3f} spread {st.median(x['sp'] for x in L):+.2f}")


print()
summ(rows, "ZPJ samples (trough in marked window)")
summ(ctrl, "control: all MA20 slope troughs in trend, same series")
(Path(__file__).resolve().parent / "look_22b_results.json").write_text(json.dumps({"samples": rows, "control_n": len(ctrl)}, ensure_ascii=False, indent=1), encoding="utf-8")
