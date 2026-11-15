"""Run 96 (Claude, 2026-11-15) shared helpers. Reads samples (read-only) of a K study with their tags, the frozen
chart each was drawn on, and collects same-chart comparison windows. Reuses Run 95 loaders (same ATR / MA code).
All geometry is mirrored to "long": for route A the trade direction, for route B the position direction.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
R95 = ROOT / "e08_backtest" / "runs" / "2026-11-12_95_goodk_sample_anatomy_claude"
sys.path.insert(0, str(R95))
sys.path.insert(0, str(ROOT / "research-ui"))
import extract as X  # noqa: E402
from analyze import pct, summarize, tf_seconds  # noqa: E402,F401
from kgroup_geometry import chan_merge, continuous_id  # noqa: E402,F401

SPAN = 600
KCOUNT = re.compile(r"K(\d+|>\d+)$", re.I)


def underlying(cid):
    """Run 95's version returned '' for SSE.000852 (digits stripped before the index check); fixed here."""
    s = cid.split(":", 1)[1].split("@")[-1]
    sym = s.split(".", 1)[1]
    if sym in ("000852", "IM"):
        return "IM"
    return re.sub(r"\d+$", "", sym)


def kgroup(n):
    return "K1" if n == 1 else "K2" if n == 2 else "K3" if n == 3 else "K>3"


def load_study(strategy_id, box_key):
    folder = next((ROOT / "strategy-research-v2").glob(strategy_id + "_*"))
    idx = json.loads((folder / "系统记录" / "samples" / "current-index.json").read_text())
    cache, out = {}, []
    for r in idx["samples"]:
        s = json.loads((folder / r["sample_path"]).read_text())
        k = s["snapshot_path"]
        if k not in cache:
            _, t, o, h, l, c = X.load_bars(s)
            atr, ma = X.series_arrays(o, h, l, c)
            cache[k] = {"t": t, "o": o, "h": h, "l": l, "c": c, "atr": atr, "ma": ma}
        ch = cache[k]
        box = s[box_key]
        a = int(np.searchsorted(ch["t"], box["start_time"]))
        e = int(np.searchsorted(ch["t"], box["end_time"]))
        tags = list((s.get("research_meta") or {}).get("groups") or [])
        out.append({"full_id": f"{strategy_id}/{s['id']}", "id": s["id"], "revision": s["revision"],
                    "contract": s["contract_id"], "tf": s["timeframe"], "direction": s["direction"],
                    "d": 1 if s["direction"] == "long" else -1, "underlying": underlying(s["contract_id"]),
                    "chart": k, "a": a, "e": e, "n": e - a + 1, "start": int(box["start_time"]), "end": int(box["end_time"]),
                    "t_last": int(ch["t"][-1]), "tags": tags, "struct": [x for x in tags if not KCOUNT.match(x)],
                    "note": s.get("note") or "", "_ch": ch})
    return out


def mirrored(ch, d):
    if d > 0:
        return ch["o"], ch["h"], ch["l"], ch["c"], ch["ma"]
    return -ch["o"], -ch["l"], -ch["h"], -ch["c"], {p: -v for p, v in ch["ma"].items()}


def events(recs):
    """Same underlying + same direction + overlapping time (any timeframe) = one event (union-find)."""
    parent = list(range(len(recs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, a in enumerate(recs):
        for j in range(i + 1, len(recs)):
            b = recs[j]
            if a["underlying"] != b["underlying"] or a["direction"] != b["direction"]:
                continue
            if a["start"] <= b["end"] + tf_seconds(b["tf"]) and b["start"] <= a["end"] + tf_seconds(a["tf"]):
                parent[find(i)] = find(j)
    return [find(i) for i in range(len(recs))]


_CONT = {}


def _continuous(sample):
    import data_adapter as D
    cid = continuous_id(sample["contract"])
    key = (cid, sample["tf"])
    if key not in _CONT:
        try:
            bars = D.bars(ROOT, cid.split(":")[-1], sample["tf"], 0, cid, copy_result=False)["bars"]
        except Exception:
            bars = []
        _CONT[key] = bars
    bars = [b for b in _CONT[key] if b["time"] <= sample["t_last"]]   # pinned cutoff: the chart's last bar
    if len(bars) < 80:
        return None
    t = np.array([b["time"] for b in bars], np.int64)
    o, h, l, c = (np.array([b[x] for b in bars], float) for x in ("open", "high", "low", "close"))
    atr, ma = X.series_arrays(o, h, l, c)
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "atr": atr, "ma": ma}


def controls(sample, f, feat_fn, size_key, all_samples, lo=45, min_n=20):
    """Windows of the same length on the same chart (+-SPAN bars, every sample box of this study +-3 excluded) whose
    `size_key` is within +-25% of the sample's. If fewer than min_n, use the continuous series of the same underlying
    and timeframe up to the chart's last bar. Returns (list of feature dicts, source)."""
    n, d = sample["n"], sample["d"]

    def scan(ch, e, bad):
        O, H, L, C, M = mirrored(ch, d)
        out = []
        for k in range(max(lo, e - SPAN), min(len(C), e + SPAN)):
            if bad[k] or k - n + 1 < 0:
                continue
            cf = feat_fn(k - n + 1, k, O, H, L, C, ch["atr"], M)
            if cf and abs(cf[size_key] - f[size_key]) <= 0.25 * abs(f[size_key]):
                out.append(cf)
        return out
    ch = sample["_ch"]
    bad = np.zeros(len(ch["t"]), bool)
    for s in all_samples:
        if s["chart"] == sample["chart"]:
            bad[max(0, s["a"] - 3):s["e"] + 4] = True
    got = scan(ch, sample["e"], bad)
    if len(got) >= min_n:
        return got, "chart"
    cc = _continuous(sample)
    if cc is None:
        return got, "chart"
    bad = np.zeros(len(cc["t"]), bool)
    for s in all_samples:
        if s["underlying"] == sample["underlying"] and s["tf"] == sample["tf"]:
            i, j = int(np.searchsorted(cc["t"], s["start"])), int(np.searchsorted(cc["t"], s["end"]))
            bad[max(0, i - 3):j + 4] = True
    got2 = scan(cc, int(np.searchsorted(cc["t"], sample["end"])), bad)
    return (got2, "continuous") if len(got2) > len(got) else (got, "chart")


def ma_dynamics(a, e, ma, A, k=3):
    """MA dynamics at the decision bar e (mirrored: with trend > 0), all in ATR.
    slope5/10: k-bar change; acc5: slope5 now minus slope5 k bars earlier (speeding up > 0);
    gap510 / gap1020: MA5-MA10, MA10-MA20; dgap*: k-bar change of the gap (opening > 0);
    slope5_pre: MA5 slope just before the box (was the fast line already turning back?)."""
    g = lambda p, i: ma[p][i]
    return {"slope5": (g(5, e) - g(5, e - k)) / A, "slope10": (g(10, e) - g(10, e - k)) / A,
            "acc5": (g(5, e) - 2 * g(5, e - k) + g(5, e - 2 * k)) / A,
            "gap510": (g(5, e) - g(10, e)) / A, "dgap510": ((g(5, e) - g(10, e)) - (g(5, e - k) - g(10, e - k))) / A,
            "gap1020": (g(10, e) - g(20, e)) / A, "dgap1020": ((g(10, e) - g(20, e)) - (g(10, e - k) - g(20, e - k))) / A,
            "slope5_pre": (g(5, a - 1) - g(5, a - 1 - k)) / A}
