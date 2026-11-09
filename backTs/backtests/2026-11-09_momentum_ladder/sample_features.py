"""Extract point-in-time MA geometry at main_judgment_time for user samples (no future data used for features)."""
import json, sys
from pathlib import Path
import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录")
PER = [3, 5, 10, 20, 35, 50, 60, 120, 168, 300]
LONGS = [10, 20, 35, 50, 60, 120, 168, 300]


sys.path.insert(0, "/Users/zpjing/Downloads/ProjectAI/S_Research/research-ui")
import data_adapter as da  # noqa: E402

PROJ = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")


def load(sid):
    s = json.loads((ROOT / "samples" / f"{sid}.json").read_text())
    cid = s["contract_id"]
    r = da.bars(PROJ, cid.split(":", 1)[1], s["timeframe"], limit=20000, contract_id=cid)
    return s, [b for b in r["bars"] if b.get("is_complete") is not False]


def feats(sid):
    s, bars = load(sid)
    side = 1 if s["direction"] == "long" else -1
    t = np.array([b["time"] for b in bars]); c = np.array([b["close"] for b in bars], float)
    h = np.array([b["high"] for b in bars], float); l = np.array([b["low"] for b in bars], float)
    v = np.array([b.get("volume") or 0 for b in bars], float)
    i = int(np.where(t == s["main_judgment_time"])[0][0])
    c, h, l, v = c[: i + 1], h[: i + 1], l[: i + 1], v[: i + 1]  # hard cut: nothing after the judgment bar
    tr = np.maximum(h[1:], c[:-1]) - np.minimum(l[1:], c[:-1])
    atr = tr[-14:].mean()
    ma = {p: (np.convolve(c, np.ones(p) / p, "valid") if len(c) >= p + 5 else None) for p in PER}
    val = {p: ma[p][-1] for p in PER if ma[p] is not None}
    slope = {p: side * (ma[p][-1] - ma[p][-4]) / atr for p in PER if ma[p] is not None}  # 3-bar slope, ATR units
    # K: longest run from MA10 outward that is in trend order AND slope with trend
    avail = [p for p in LONGS if p in val]
    k = 0
    ord20 = [p for p in avail if p>=20]
    k20 = 0
    for a, b in zip(ord20, ord20[1:]):
        if side * (val[a] - val[b]) > 0 and slope[a] > 0 and slope[b] > 0:
            k20 = k20 + 1 if k20 else 2
        else:
            break
    for a, b in zip(avail, avail[1:]):
        if side * (val[a] - val[b]) > 0 and slope[a] > 0 and slope[b] > 0:
            k = k + 1 if k else 2
        else:
            break
    k_any = sum(1 for p in avail if slope[p] > 0)
    gaps = [side * (val[a] - val[b]) / atr for a, b in zip(avail, avail[1:])]
    # pullback: deepest MA the lows/highs touched in last 8 bars
    w = 8
    ext = l[-w:].min() if side == 1 else h[-w:].max()
    touched = [p for p in LONGS if p in val and side * (ext - val[p]) <= 0]
    surge = side * (c[-1] - c[-30]) / atr if len(c) > 30 else None
    return dict(
        id=sid, tf=s["timeframe"], dir=s["direction"], atr=round(atr, 2), atr_pct=round(100 * atr / c[-1], 2),
        K_ordered=k, K20=k20, slope10=round(slope[10],2), sp3_5=round(abs(val[3]-val[5])/atr,2), K_sloped=k_any, n_avail=len(avail),
        gaps=[round(g, 2) for g in gaps], d20=round(side * (c[-1] - val[20]) / atr, 2),
        slope20=round(slope[20], 2), slope60=round(slope.get(60, np.nan), 2), slope120=round(slope.get(120, np.nan), 2),
        deepest_touch=touched[-1] if touched else None, surge30=round(surge, 1) if surge is not None else None,
        vol_med20=float(np.median(v[-20:])), vol_zero20=int((v[-20:] == 0).sum()),
    )


if __name__ == "__main__":
    for sid in sys.argv[1:]:
        print(feats(sid))
