"""ZPJ reviewed the 'high score, not drawn' examples on 2026-11-05 (zpj_review.json).
Do the two he rejected (MA10/MA20 worsening, MA20 slowing) look different on MA20 health at the bar? Not a backtest."""
import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
RUN20 = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"
sys.path.insert(0, str(RUN20))
import kit  # noqa: E402

spec = importlib.util.spec_from_file_location("x2", RUN20 / "rooms" / "X2_ma_decay" / "score.py")
X2 = importlib.util.module_from_spec(spec); spec.loader.exec_module(X2)
UTC = dt.timezone.utc

rev = json.loads((HERE / "zpj_review.json").read_text(encoding="utf-8"))
print(f"{'example':44s} {'verdict':8s} {'MA20 v/peak20':>13s} {'MA20 v':>7s} {'MA10-20 gap now/peak':>21s} {'X2 S1':>6s}")
for r in rev["reviews"]:
    d = kit.load(r["contract_id"], r["tf"])
    s = 1 if r["dir"] == "long" else -1
    t = int(np.where(d["T"] == int(dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
    u = d["u"]
    v20 = s * (d["ma"][20] - np.r_[np.full(3, np.nan), d["ma"][20][:-3]]) / (3 * u)
    peak = np.nanmax(v20[t - 20:t + 1])
    gap = s * (d["ma"][10] - d["ma"][20]) / u
    gpeak = np.nanmax(gap[t - 20:t + 1])
    s1 = X2.scores(d, s)["S1_slow_sync_decel"][t]
    peak60 = np.nanmax(v20[t - 60:t + 1]); gpeak60 = np.nanmax(gap[t - 60:t + 1])
    # successive pullback lows of MA10-MA20 gap: is each dip deeper than the one before? (worsening evolution)
    lows = [np.nanmin(gap[a:a + 15]) for a in range(t - 59, t + 1, 15)]
    print(f"{r['contract_id'].split(':')[1] + ' ' + r['tf'] + ' ' + r['dir'] + ' ' + r['time']:44s} {r['verdict']:8s} "
          f"{v20[t] / peak if peak > 0 else float('nan'):13.2f} {v20[t]:7.3f} {gap[t]:9.2f} / {gpeak:5.2f}      {s1:6.2f}"
          f"   | v/peak60 {v20[t] / peak60:5.2f}  gap/peak60 {gap[t] / gpeak60:5.2f}  gap dips(60 bars, 15-bar blocks) {' '.join(f'{x:+.2f}' for x in lows)}")
