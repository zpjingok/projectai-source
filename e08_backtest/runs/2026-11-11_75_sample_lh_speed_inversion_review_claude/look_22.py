#!/usr/bin/env python3
"""Run 75 (Claude): read-only look at 22 ZPJ samples. For each: at the marked pullback end (or entry box),
and across the marked MA window, is there "speed inversion" (fast MA on trend side of slow MA, slow slope > 0,
slow slope > fast slope)? Also the base rate of the same condition over all bars of the same series."""
import datetime as dt, glob, json, sys
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter
import e08_backtest.core_v1 as core

IDS = [("0012", s) for s in "0030 0321 0326 0328 0329 0330 0331 0332 0333 0334 0336 0337 0338 0339 0350 0372 0374 0375 0376".split()] + [("0015", s) for s in "0377 0379 0381".split()]
PAIRS = [(5, 10), (10, 20), (20, 35), (35, 60)]
f = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%y-%m-%d %H:%M")


def si(M, A, i, side, pf, ps):
    """returns (inverted?, SI, fast slope, slow slope, spread) at bar i, all in ATR."""
    if i < 1 or any(M[p][k] is None for p in (pf, ps) for k in (i, i - 1)) or not A[i]:
        return None
    a = A[i]
    sf = side * (M[pf][i] - M[pf][i - 1]) / a
    ss = side * (M[ps][i] - M[ps][i - 1]) / a
    sp = side * (M[pf][i] - M[ps][i]) / a
    return (sp > 0 and ss > 0 and ss > sf), ss - sf, sf, ss, sp


out = []
print("sample            sym        tf   side point            | at point: pairs inverted (SI, fast slope, slow slope, spread)            | in window: share of bars with any pair inverted | base rate any pair")
for st, sid in IDS:
    fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-{st}*/系统记录/samples/S-{sid}.json"))[0]
    S = json.loads(Path(fp).read_text(encoding="utf-8"))
    sym = S["contract_id"].split(":", 1)[1]; tf = S["timeframe"]
    side = 1 if (S.get("direction") or S.get("evolution_direction")) == "long" else -1
    pts = [int(p["time"]) for p in (S.get("pullback_end_points") or [])]
    src = "PB"
    if not pts and S.get("entry_candles"):
        pts = [int(S["entry_candles"]["start_time"])]; src = "entry"
    segs = S.get("ma_segments") or []
    raw = data_adapter.bars(ROOT, sym, tf, limit=200000, contract_id=S["contract_id"], copy_result=False)["bars"]
    bb = [b for b in raw if b.get("is_complete", True)]
    p = core.prepare_series(bb, include_long_mas=True)
    M, A = p["M"], p["A"]
    tix = {int(b["time"]): i for i, b in enumerate(bb)}
    # base rate over the whole series, side taken from the sign of the slow slope of each pair
    base_any = base_n = 0
    for i in range(70, len(bb)):
        hit = False
        for pf, ps in PAIRS:
            if M[ps][i] is None or M[ps][i - 1] is None:
                continue
            sd = 1 if M[ps][i] > M[ps][i - 1] else -1
            r = si(M, A, i, sd, pf, ps)
            hit = hit or bool(r and r[0])
        base_n += 1; base_any += hit
    base = base_any / max(base_n, 1)
    win_share = None
    if segs:
        t0 = min(int(s["start_time"]) for s in segs); t1 = max(int(s["end_time"]) for s in segs)
        w = [i for t, i in tix.items() if t0 <= t <= t1]
        if w:
            win_share = sum(any((r := si(M, A, i, side, pf, ps)) and r[0] for pf, ps in PAIRS) for i in w) / len(w)
    if not pts:
        print(f"STR-V2-{st}/S-{sid} {sym:<13}{tf:<5}{side:+d}  (no marked point) | - | {win_share if win_share is None else round(win_share, 2)} | {base:.2f}")
        out.append({"sample": f"STR-V2-{st}/S-{sid}", "point": None, "window_share": win_share, "base_rate": base})
        continue
    for t in pts:
        i = tix.get(t)
        if i is None:
            print(f"STR-V2-{st}/S-{sid} point {f(t)} not in data"); continue
        cells, inv_now, inv_3 = [], [], []
        for pf, ps in PAIRS:
            r = si(M, A, i, side, pf, ps)
            if r is None:
                continue
            near = any((q := si(M, A, k, side, pf, ps)) and q[0] for k in range(i - 2, i + 1))
            if r[0]:
                inv_now.append(f"{pf}/{ps}")
            if near:
                inv_3.append(f"{pf}/{ps}")
            cells.append(f"{pf}/{ps}{'*' if r[0] else ' '}SI{r[1]:+.2f} f{r[2]:+.2f} s{r[3]:+.2f} sp{r[4]:+.2f}")
        print(f"STR-V2-{st}/S-{sid} {sym:<13}{tf:<5}{side:+d} {src} {f(t)} | " + " ; ".join(cells) + f" | win {win_share if win_share is None else round(win_share, 2)} | base {base:.2f}")
        out.append({"sample": f"STR-V2-{st}/S-{sid}", "sym": sym, "tf": tf, "side": side, "point": f(t), "src": src, "inverted_at_point": inv_now, "inverted_within_3": inv_3, "window_share": win_share, "base_rate": base})
n = [o for o in out if o.get("point")]
print(f"\npoints {len(n)}; any pair inverted at point: {sum(bool(o['inverted_at_point']) for o in n)}; within last 3 bars: {sum(bool(o['inverted_within_3']) for o in n)}; mean base rate {sum(o['base_rate'] for o in n) / max(len(n), 1):.2f}")
(Path(__file__).resolve().parent / "look_22_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
