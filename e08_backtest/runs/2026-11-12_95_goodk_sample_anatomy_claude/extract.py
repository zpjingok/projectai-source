"""Run 95 (Claude): anatomy of STR-V2-0010 good-K samples.

Descriptive diagnostic, not a backtest.
- Reads every live sample (current-index.json) and its frozen dataset (content-addressed gz).
- For each sample box (entry_candles start..end) computes K-shape and MA-context features,
  using only bars up to the box's last bar close (no lookahead). Forward moves are computed
  separately and labelled as "after" (descriptive only).
- Builds controls from the same series: every same-length window within +-CTRL_SPAN bars,
  excluding windows overlapping any sample box of this strategy on that dataset.
- Writes features.json (samples + per-sample control percentiles) for report building.
"""
from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
STRAT = ROOT / "strategy-research-v2" / "STR-V2-0010_入场研究_K-好K"
OBJ = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
OUT = Path(__file__).resolve().parent
MAS = (3, 5, 10, 20, 35, 60, 120)
CTRL_SPAN = 600
ATR_N = 14


def underlying(cid: str) -> str:
    s = cid.split(":", 1)[1]
    s = s.split("@")[-1]
    ex, sym = s.split(".", 1)
    sym = re.sub(r"\d+$", "", sym)
    if sym in ("000852",) or sym == "IM":
        return "IM"
    return sym


def load_bars(sample):
    raw = (ROOT / sample["snapshot_path"]).read_bytes()
    ref = json.loads(raw)
    if ref.get("schema") == "frozen-dataset-ref/v1":
        data = json.load(gzip.open(OBJ / f"{ref['sha256']}.json.gz"))
    else:  # older samples keep the dataset inline in the snapshot file
        import hashlib
        data = ref
        ref = {"sha256": hashlib.sha256(raw).hexdigest()}
    bars = sorted(data["bars"], key=lambda b: b["time"])
    t = np.array([b["time"] for b in bars], dtype=np.int64)
    o = np.array([b["open"] for b in bars], float)
    h = np.array([b["high"] for b in bars], float)
    l = np.array([b["low"] for b in bars], float)
    c = np.array([b["close"] for b in bars], float)
    return ref["sha256"], t, o, h, l, c


def sma(x, n):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def series_arrays(o, h, l, c):
    prev_c = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, np.abs(h - prev_c), np.abs(l - prev_c)]), axis=0)
    tr[0] = h[0] - l[0]
    atr = sma(tr, ATR_N)
    ma = {n: sma(c, n) for n in MAS}
    return atr, ma


def window_features(s, e, d, o, h, l, c, atr, ma):
    """Features of window [s..e] for direction d (+1 long, -1 short). Uses bars <= e only,
    except fields prefixed fwd_ (after the decision close)."""
    n = e - s + 1
    if s < 64 or e >= len(c):
        return None
    A = atr[s - 1]  # ATR of the bars before the window
    if not np.isfinite(A) or A <= 0:
        return None
    f = {"n": n}
    seg_o, seg_h, seg_l, seg_c = o[s:e + 1], h[s:e + 1], l[s:e + 1], c[s:e + 1]
    hi, lo = seg_h.max(), seg_l.min()
    rng = hi - lo
    f["net_atr"] = d * (c[e] - o[s]) / A                 # window net move, trade direction
    f["net_from_prevclose_atr"] = d * (c[e] - c[s - 1]) / A
    f["range_atr"] = rng / A
    f["closeloc"] = ((c[e] - lo) / rng if d > 0 else (hi - c[e]) / rng) if rng > 0 else 0.5
    bodies = d * (seg_c - seg_o)
    f["frac_with_bars"] = float(np.mean(bodies > 0))
    f["last_body_atr"] = bodies[-1] / A
    f["max_body_atr"] = bodies.max() / A
    f["big_bar_pos"] = int(np.argmax(bodies)) + 1 - n     # 0 = biggest bar is the last bar
    lr = h[e] - l[e]
    f["last_closeloc"] = ((c[e] - l[e]) / lr if d > 0 else (h[e] - c[e]) / lr) if lr > 0 else 0.5
    # opposing wick of the last bar (wick against trade direction at the close end)
    f["last_tailwick"] = ((h[e] - max(o[e], c[e])) if d > 0 else (min(o[e], c[e]) - l[e])) / A
    f["gap_atr"] = d * (o[s] - c[s - 1]) / A
    # breaks prior N-bar extreme in trade direction
    for N in (5, 10, 20):
        ref = (h[s - N:s].max() if d > 0 else l[s - N:s].min())
        f[f"break{N}"] = float(d * (c[e] - ref) > 0)
    # MA position and crossing
    crossed = 0
    for m in MAS:
        me, mb = ma[m][e], ma[m][s - 1]
        f[f"pos{m}_atr"] = d * (c[e] - me) / A
        f[f"prepos{m}_atr"] = d * (c[s - 1] - mb) / A
        was_wrong = d * (c[s - 1] - mb) < 0 or d * (o[s] - mb) < 0
        now_right = d * (c[e] - me) > 0
        f[f"cross{m}"] = float(was_wrong and now_right)
        crossed += int(was_wrong and now_right)
        # slope over 3 bars, per ATR, trade direction; at the bar before the window and at e
        f[f"slope{m}_pre"] = d * (ma[m][s - 1] - ma[m][s - 4]) / A
        f[f"slope{m}_end"] = d * (ma[m][e] - ma[m][e - 3]) / A
    f["n_cross"] = crossed
    # MA order at end and before: fraction of adjacent pairs in trade-direction order
    chain = (5, 10, 20, 35, 60)
    for tag, k in (("end", e), ("pre", s - 1)):
        good = [d * (ma[a][k] - ma[b][k]) > 0 for a, b in zip(chain[:-1], chain[1:])]
        f[f"order_{tag}"] = float(np.mean(good))
    f["fan_5_20_end"] = d * (ma[5][e] - ma[20][e]) / A
    f["fan_5_20_pre"] = d * (ma[5][s - 1] - ma[20][s - 1]) / A
    f["fan_10_20_pre"] = d * (ma[10][s - 1] - ma[20][s - 1]) / A
    f["fan_20_60_pre"] = d * (ma[20][s - 1] - ma[60][s - 1]) / A
    # pullback before the window: last 20 bars before s
    L = 20
    if d < 0:
        k_ext = s - L + int(np.argmax(h[s - L:s]))  # counter extreme (high) for a short
        ce = h[k_ext]
        k_tr = (s - 40) + int(np.argmin(l[s - 40:k_ext + 1])) if k_ext + 1 > s - 40 else k_ext
        prior = l[k_tr]
    else:
        k_ext = s - L + int(np.argmin(l[s - L:s]))
        ce = l[k_ext]
        k_tr = (s - 40) + int(np.argmax(h[s - 40:k_ext + 1])) if k_ext + 1 > s - 40 else k_ext
        prior = h[k_tr]
    f["bars_since_counter_ext"] = s - k_ext          # how many bars from pullback extreme to window start
    f["pullback_depth_atr"] = abs(ce - prior) / A    # size of counter move into the window
    f["from_counter_ext_atr"] = d * (c[e] - ce) / A  # how far the window closed away from it
    # forward (after decision close) - descriptive only
    for k in (3, 5, 10, 20):
        f[f"fwd{k}_atr"] = (d * (c[min(e + k, len(c) - 1)] - c[e]) / A) if e + k < len(c) else np.nan
    w = slice(e + 1, min(e + 11, len(c)))
    if e + 1 >= len(c):
        f["mfe10_atr"] = f["mae10_atr"] = np.nan
        return f
    f["mfe10_atr"] = (d * ((h[w].max() if d > 0 else l[w].min()) - c[e]) / A) if e + 1 < len(c) else np.nan
    f["mae10_atr"] = (d * ((l[w].min() if d > 0 else h[w].max()) - c[e]) / A) if e + 1 < len(c) else np.nan
    return f


def main():
    idx = json.loads((STRAT / "系统记录" / "samples" / "current-index.json").read_text())
    samples = []
    for row in idx["samples"]:
        p = STRAT / row["sample_path"].split("/", 1)[0] / row["sample_path"].split("/", 1)[1] \
            if not row["sample_path"].startswith("系统记录") else STRAT / row["sample_path"]
        samples.append(json.loads(p.read_text()))
    cache = {}
    boxes_by_ds = {}
    for smp in samples:
        key = smp["snapshot_path"]
        if key not in cache:
            cache[key] = load_bars(smp)
        sha, t, *_ = cache[key]
        s = int(np.searchsorted(t, smp["entry_candles"]["start_time"]))
        e = int(np.searchsorted(t, smp["entry_candles"]["end_time"]))
        assert t[s] == smp["entry_candles"]["start_time"] and t[e] == smp["entry_candles"]["end_time"], smp["id"]
        smp["_se"] = (s, e)
        boxes_by_ds.setdefault((smp["contract_id"], smp["timeframe"]), []).append((t[s], t[e]))

    out = []
    for smp in samples:
        sha, t, o, h, l, c = cache[smp["snapshot_path"]]
        atr, ma = series_arrays(o, h, l, c)
        s, e = smp["_se"]
        d = 1 if smp["direction"] == "long" else -1
        f = window_features(s, e, d, o, h, l, c, atr, ma)
        rec = {
            "id": smp["id"], "full_id": f"STR-V2-0010/{smp['id']}", "contract": smp["contract_id"],
            "underlying": underlying(smp["contract_id"]), "tf": smp["timeframe"], "direction": smp["direction"],
            "outcome": smp["outcome"], "note": smp.get("note", ""), "start": int(t[s]), "end": int(t[e]),
            "n_bars_series": int(len(c)), "series_sha256": sha, "data_last_bar": int(t[-1]),
            "features": f,
        }
        if f is None:
            rec["skip"] = "not enough history before box or no bar after"
            out.append(rec)
            continue
        n = e - s + 1
        others = boxes_by_ds[(smp["contract_id"], smp["timeframe"])]
        ctrl = []
        for ee in range(max(64 + n, e - CTRL_SPAN), min(len(c) - 21, e + CTRL_SPAN)):
            ss = ee - n + 1
            if any(not (t[ee] < a or t[ss] > b) for a, b in others):
                continue
            # exclude windows within 3 bars of this sample box
            if abs(ee - e) <= n + 3:
                continue
            cf = window_features(ss, ee, d, o, h, l, c, atr, ma)
            if cf is not None:
                ctrl.append(cf)
        rec["n_ctrl"] = len(ctrl)
        rec["ctrl"] = {k: [cf[k] for cf in ctrl] for k in f}
        out.append(rec)
    (OUT / "features.json").write_text(json.dumps(out, ensure_ascii=False, default=float))
    print("samples", len(out), "skipped", sum(1 for r in out if r.get("skip")))


if __name__ == "__main__":
    main()
