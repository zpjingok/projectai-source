"""ZPJ 2026-11-05: '研究下 MA20 的斜率变化'. For the 8 examples ZPJ reviewed, export MA10/MA20/MA35/MA60 speed
(u per bar, signed by trade direction) from 60 bars before to 20 bars after the drawn bar, plus the frozen-price
projection of MA20 speed (what is already decided at the drawn bar if price stops moving). Writes ma20_slope.html
(one offline bilingual file). Not a backtest."""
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
BEFORE, AFTER = 60, 20

rev = json.loads((HERE / "zpj_review.json").read_text(encoding="utf-8"))
out = []
for r in rev["reviews"]:
    d = kit.load(r["contract_id"], r["tf"])
    s = 1 if r["dir"] == "long" else -1
    t = int(np.where(d["T"] == int(dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
    C, m, u0 = d["C"], d["ma"], float(d["u"][t])
    lo, hi = t - BEFORE, min(d["n"], t + AFTER + 1)
    sp = {}
    for p in (10, 20, 35, 60):
        v = np.r_[np.nan, s * np.diff(m[p]) / u0]
        sp[str(p)] = [None if not np.isfinite(x) else round(float(x), 4) for x in v[lo:hi]]
    frozen = [round(float(s * (C[t] - C[t + h - 20]) / 20 / u0), 4) for h in range(1, 21)]
    out.append({"contract": r["contract_id"].split(":")[1], "tf": r["tf"], "dir": r["dir"], "time": r["time"],
                "verdict": r["verdict"], "note": r["note"], "at": t - lo, "speed": sp, "frozen20": frozen, "u": round(u0, 1)})

html = (HERE / "ma20_slope_template.html").read_text(encoding="utf-8").replace("__DATA__", json.dumps(out, ensure_ascii=False))
(HERE / "ma20_slope.html").write_text(html, encoding="utf-8")
print(len(out), "examples")
