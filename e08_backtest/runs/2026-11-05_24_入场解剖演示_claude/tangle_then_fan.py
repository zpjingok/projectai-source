"""ZPJ 2026-11-05: MA20 speed at the entry bar did not change. What makes 04-23 'not good' is, over the 10 bars before
the entry bar, (a) the MA10/MA20 relationship change, (b) K bars tangled around the MAs, (c) MA3/MA5 tangled.
Such an entry usually meets a pullback first. He waits, then takes the next MA3/MA5/MA10 fan-out (better if MA20
keeps its slope).
Part 1: measure (a)(b)(c) at the drawn bar on the 7 reviewed examples (bars <= t only).
Part 2: for the 2 'not good' ones, find the first later bar where the fast fan opens, and show what happened from
the drawn bar vs from that fan bar (descriptive, 2 examples, not a backtest)."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"))
import kit  # noqa: E402

UTC = dt.timezone.utc
W = 10


def fmt(d, i):
    return dt.datetime.fromtimestamp(int(d["T"][i]), UTC).strftime("%m-%d %H:%M")


def tangle(d, s, t):
    """All measures use bars t-W..t-1 (the 10 bars before the entry bar) and values known at t."""
    m, u0, O, H, L, C = d["ma"], float(d["u"][t]), d["O"], d["H"], d["L"], d["C"]
    w = np.arange(t - W, t)
    g35 = np.sign(s * (m[3][t - W - 1:t] - m[5][t - W - 1:t]))
    g1020 = s * (m[10] - m[20]) / u0
    return {
        # (c) MA3/MA5 tangle
        "MA3xMA5 crossings": int(np.sum(g35[1:] != g35[:-1])),
        "bars MA3 on wrong side of MA5": int(np.sum(g35[1:] < 0)),
        # (b) K tangle: bar range touches MA5 / MA10; body straddles MA5
        "bars whose range touches MA5": int(sum(L[i] <= m[5][i] <= H[i] for i in w)),
        "bars whose range touches MA10": int(sum(L[i] <= m[10][i] <= H[i] for i in w)),
        "bars whose body straddles MA5": int(sum(min(O[i], C[i]) <= m[5][i] <= max(O[i], C[i]) for i in w)),
        "close side flips vs MA5": int(np.sum(np.diff(np.sign(C[w] - m[5][w])) != 0)),
        # (a) MA10/MA20 relationship
        "MA10-MA20 gap at t (u)": g1020[t],
        "MA10-MA20 gap t / max in window": g1020[t] / np.nanmax(g1020[t - W:t]),
        "MA10-MA20 gap change over window (u)": g1020[t] - g1020[t - W],
        "MA10 speed / MA20 speed (window mean)": np.mean(s * np.diff(m[10][t - W:t + 1])) / np.mean(s * np.diff(m[20][t - W:t + 1])),
    }


def fan_open(d, s, i):
    """Fast fan opens at bar i: 3>5>10 in trend order, all three moving with the trend, MA3-MA10 spread widened on
    each of the last 2 bars, and MA20 still moving with the trend."""
    m = d["ma"]
    order = s * (m[3][i] - m[5][i]) > 0 and s * (m[5][i] - m[10][i]) > 0
    moving = all(s * (m[p][i] - m[p][i - 1]) > 0 for p in (3, 5, 10, 20))
    sp = s * (m[3] - m[10])
    widen = sp[i] > sp[i - 1] > sp[i - 2]
    return order and moving and widen


def path(d, s, i, n=20):
    """From the close of bar i: worst adverse and best favourable move over the next n bars, in u at bar i."""
    u0, C = float(d["u"][i]), d["C"][i]
    hi, lo = d["H"][i + 1:i + 1 + n], d["L"][i + 1:i + 1 + n]
    fav = (hi.max() - C) if s > 0 else (C - lo.min())
    adv = (C - lo.min()) if s > 0 else (hi.max() - C)
    return adv / u0, fav / u0


rev = json.loads((HERE / "zpj_review.json").read_text(encoding="utf-8"))
rows = []
for r in rev["reviews"]:
    if r["verdict"] == "so-so":
        continue
    d = kit.load(r["contract_id"], r["tf"])
    s = 1 if r["dir"] == "long" else -1
    t = int(np.where(d["T"] == int(dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
    rows.append((r, d, s, t, tangle(d, s, t)))

print("PART 1  10 bars before the entry bar")
print(f"{'measure':40s} " + " ".join(f"{(r['verdict'] + ' ' + r['tf'] + ' ' + r['time'][5:10]):>15s}" for r, *_ in rows))
for k in rows[0][4]:
    vals = [c[k] for *_, c in rows]
    ok = [c[k] for r, *_, c in rows if r["verdict"] == "ok"]
    bad = [c[k] for r, *_, c in rows if r["verdict"] == "bad"]
    flag = "  <- both bad outside ok range" if (min(bad) > max(ok) or max(bad) < min(ok)) else (
        "  <- 04-23 outside ok range" if (bad[0] > max(ok) or bad[0] < min(ok)) else "")
    print(f"{k:40s} " + " ".join(f"{v:15.2f}" if isinstance(v, float) else f"{v:15d}" for v in vals) + flag)

print("\nPART 2  not-good examples: drawn bar vs next fast-fan bar (20-bar path, u at that bar)")
for r, d, s, t, _ in rows:
    if r["verdict"] != "bad":
        continue
    adv, fav = path(d, s, t)
    print(f"{r['tf']} {r['time']}  drawn bar      adverse {adv:5.2f}u  favourable {fav:5.2f}u")
    for i in range(t + 1, t + 41):
        if fan_open(d, s, i):
            adv2, fav2 = path(d, s, i)
            px = s * (d["C"][i] - d["C"][t]) / float(d["u"][t])
            print(f"{'':22s}fan at {fmt(d, i)} (+{i - t} bars, price {px:+.2f}u vs drawn)  "
                  f"adverse {adv2:5.2f}u  favourable {fav2:5.2f}u")
            break
    else:
        print(f"{'':22s}no fan within 40 bars")
    lo = min(range(t + 1, t + 21), key=lambda i: s * d["C"][i])
    print(f"{'':22s}deepest close in next 20 bars: {fmt(d, lo)} ({s * (d['C'][lo] - d['C'][t]) / float(d['u'][t]):+.2f}u)")
