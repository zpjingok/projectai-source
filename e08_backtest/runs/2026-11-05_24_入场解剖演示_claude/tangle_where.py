"""Follow-up to tangle_then_fan.py: the OK examples are just as tangled. Check WHERE the tangle sits: a stall near
the top (no pullback yet) vs a pullback that already reached MA20. Bars t-10..t-1, values known at t."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"))
import kit  # noqa: E402


def fan_open(d, s, i):
    """Same definition as tangle_then_fan.py: 3>5>10, MA3/5/10/20 all moving with the trend, MA3-MA10 widening 2 bars."""
    m = d["ma"]
    sp = s * (m[3] - m[10])
    return (s * (m[3][i] - m[5][i]) > 0 and s * (m[5][i] - m[10][i]) > 0
            and all(s * (m[p][i] - m[p][i - 1]) > 0 for p in (3, 5, 10, 20)) and sp[i] > sp[i - 1] > sp[i - 2])


UTC = dt.timezone.utc
rev = json.loads((HERE / "zpj_review.json").read_text(encoding="utf-8"))
for r in rev["reviews"]:
    if r["verdict"] == "so-so":
        continue
    d = kit.load(r["contract_id"], r["tf"])
    s = 1 if r["dir"] == "long" else -1
    t = int(np.where(d["T"] == int(dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
    m, u0, H, L, C = d["ma"], float(d["u"][t]), d["H"], d["L"], d["C"]
    w = np.arange(t - 10, t)
    ext = L if s > 0 else H                                  # pullback side of each bar
    # closest approach of the pullback side to MA20 in the window (u; <=0 means it touched or pierced MA20)
    to20 = min(s * (ext[i] - m[20][i]) for i in w) / u0
    # how much the window retraced from the prior 30-bar extreme (u)
    top = H[t - 30:t].max() if s > 0 else L[t - 30:t].min()
    deep = ext[w].min() if s > 0 else ext[w].max()
    retr = s * (top - deep) / u0
    # entry close vs the window extreme: is the entry bar breaking out of the tangle?
    wtop = H[w].max() if s > 0 else L[w].min()
    brk = s * (C[t] - wtop) / u0
    # net drift of closes across the window (u): sideways at the top vs real move
    drift = s * (C[t - 1] - C[t - 10]) / u0
    print(f"{r['verdict']:4s} {r['tf']:4s} {r['time']}  closest to MA20 {to20:+5.2f}u  retrace from 30-bar extreme "
          f"{retr:4.2f}u  window drift {drift:+5.2f}u  entry close vs window extreme {brk:+5.2f}u")
    if r["verdict"] != "bad":
        continue
    # wait version: first bar after t whose pullback side comes within 0.4u of MA20, then the first fast fan after it
    touch = next((i for i in range(t + 1, t + 60) if s * (ext[i] - m[20][i]) / float(d["u"][i]) <= 0.4), None)
    if touch is None:
        print(f"{'':27s}no MA20 touch within 60 bars")
        continue
    fan = next((i for i in range(touch, touch + 40) if fan_open(d, s, i)), None)
    when = lambda i: dt.datetime.fromtimestamp(int(d["T"][i]), UTC).strftime("%m-%d %H:%M")
    if fan is None:
        print(f"{'':27s}touch MA20 at {when(touch)}, no fan within 40 bars after")
        continue
    u1 = float(d["u"][fan])
    nx = slice(fan + 1, fan + 21)
    fav = (H[nx].max() - C[fan]) if s > 0 else (C[fan] - L[nx].min())
    adv = (C[fan] - L[nx].min()) if s > 0 else (H[nx].max() - C[fan])
    print(f"{'':27s}touch MA20 at {when(touch)} (+{touch - t}), fan at {when(fan)} (+{fan - t}), price vs drawn "
          f"{s * (C[fan] - C[t]) / u0:+.2f}u, MA20 speed {s * (m[20][fan] - m[20][fan - 1]) / u1:+.2f}u/bar, "
          f"next 20 bars adverse {adv / u1:.2f}u favourable {fav / u1:.2f}u")
