"""Run 95 part 5 (Claude, 2026-11-15): good-K geometry split by the K-count tag (K1 / K2 / K3 / K>3).
ZPJ asked to study the good-K samples by tag. Tags on disk are empty (0/142, checked 11-15), so tags are
computed: K-count = bars in the entry box (same as the workbench button); fractal / with-trend type is
mechanical (Chan containment + 3-bar fractal), stated below.

Everything is mirrored to the long side: short bars use (-o, -l, -h, -c) and -MA, so "open-side wick" is the
lower wick, "close-side wick" the upper wick, the pullback goes down, the counter extreme is a low.
Controls: same chart, +-600 bars, sample boxes +-3 excluded, mirrored up bar whose body/ATR is within +-25%
of the sample's last bar; for K>=2 the control box is the same length ending at that bar.
u = percentile of the sample among its controls (0.5 = no difference); z over events (analyze.events).
Writes kgroup_geometry.json. Descriptive only, no P&L.
"""
import json
from collections import Counter
from pathlib import Path

import numpy as np

import extract as X
from analyze import events, pct, summarize

HERE = Path(__file__).resolve().parent
SPAN, W, CHAN_BACK = 600, 10, 30


def group_of(n):
    return "K1" if n == 1 else "K2" if n == 2 else "K3" if n == 3 else "K>3"


def chan_merge(H, L, a, b):
    """Chan containment on bars a..b. Returns [hi, lo, first_idx, last_idx] per merged bar."""
    m = []
    for i in range(a, b + 1):
        hi, lo = H[i], L[i]
        if m and ((hi <= m[-1][0] and lo >= m[-1][1]) or (hi >= m[-1][0] and lo <= m[-1][1])):
            up = len(m) < 2 or m[-1][0] > m[-2][0]
            if up:
                m[-1][0], m[-1][1] = max(m[-1][0], hi), max(m[-1][1], lo)
            else:
                m[-1][0], m[-1][1] = min(m[-1][0], hi), min(m[-1][1], lo)
            m[-1][3] = i
        else:
            m.append([hi, lo, i, i])
    return m


def feats(s, e, O, H, L, C, atr, ma):
    n = e - s + 1
    a = atr[e - 1]
    r = H[e] - L[e]
    if e < CHAN_BACK + W or not (np.isfinite(a) and a > 0 and r > 0):
        return None
    f = {"t_body": (C[e] - O[e]) / a,
         "t_R1": (min(O[e], C[e]) - L[e]) / r,          # open-side wick / range
         "t_R4": (H[e] - max(O[e], C[e])) / r}          # close-side wick / range
    f["h19"] = float(0.1 <= f["t_R1"] <= 0.5 and 0 < f["t_R4"] <= 0.10)
    if n >= 2:
        bh, bl = H[s:e + 1].max(), L[s:e + 1].min()
        br = bh - bl
        prev = np.abs(C[s:e] - O[s:e])
        f["b_body"] = (C[e] - O[s]) / a
        f["b_R1"] = (min(O[s], C[e]) - bl) / br
        f["b_R4"] = (bh - max(O[s], C[e])) / br
        f["dom"] = min((C[e] - O[e]) / max(prev.max(), 0.02 * a), 20.0)   # last body / largest earlier body
        f["t_share"] = r / br
        f["counter_share"] = float(np.mean(C[s:e] < O[s:e]))
        f["break_box"] = float(C[e] > H[s:e].max())
    lo = e - W + 1 + int(np.argmin(L[e - W + 1:e + 1]))
    f["trough_lag"] = float(e - lo)
    f["rebound"] = (C[e] - L[lo]) / a
    for k in (1, 2, 3):
        f[f"close_above_{k}"] = float(C[e] > H[e - k:e].max())
    f["new_high3"] = float(H[e] >= H[e - 2:e + 1].max())
    m = chan_merge(H, L, e - CHAN_BACK, e)
    f["chan_now"] = float(len(m) >= 3 and m[-2][1] < m[-3][1] and m[-2][1] < m[-1][1])
    cb = 0.0
    for j in range(len(m) - 2, 0, -1):
        if m[j + 1][3] < s:
            break
        if m[j][1] < m[j - 1][1] and m[j][1] < m[j + 1][1]:
            cb = 1.0
            break
    f["chan_box"] = cb
    f["pierce"] = float(sum(L[lo] <= ma[p][lo] for p in (5, 10, 20)))
    f["close_above_ma"] = float(sum(C[e] > ma[p][e] for p in (5, 10, 20)))
    f["fan"] = float(ma[5][e] > ma[10][e] > ma[20][e])
    return f


def kind(f):
    """Mutually exclusive structure type (mirrored long)."""
    if f["trough_lag"] == 0:
        return "spike: last bar is its own pullback low"
    if f["chan_now"]:
        return "fractal: last bar completes a bottom fractal"
    if f["chan_box"]:
        return "fractal earlier in box"
    if f["trough_lag"] >= 4:
        return "with-trend: no pullback low in last 4 bars"
    return "other"


# Combined conditions (thresholds = H-19 shape and plain MA facts, not tuned here). Hit rate on samples vs
# the share of same-size controls that also satisfy them.
COMBOS = {
    "shape": lambda f: f["h19"] == 1,
    "shape+fan": lambda f: f["h19"] == 1 and f["fan"] == 1,
    "shape+fan+close beyond MA5/10/20": lambda f: f["h19"] == 1 and f["fan"] == 1 and f["close_above_ma"] == 3,
    "fan+close beyond MA5/10/20": lambda f: f["fan"] == 1 and f["close_above_ma"] == 3,
    "fractal in box": lambda f: f["chan_box"] == 1,
    "fractal+fan+close beyond MA5/10/20": lambda f: f["chan_box"] == 1 and f["fan"] == 1 and f["close_above_ma"] == 3,
    "fractal+fan+close beyond+last close-side wick<=0.15": lambda f: f["chan_box"] == 1 and f["fan"] == 1
    and f["close_above_ma"] == 3 and f["t_R4"] <= 0.15,
}


def continuous_id(cid):
    """tianqin:CZCE.SA701 -> tianqin:KQ.i@CZCE.SA; KQ.i / index ids stay as they are."""
    body = cid.split(":", 1)[1]
    if body.startswith("KQ.i@") or body.startswith("SSE.") or body.startswith("SZSE."):
        return cid
    ex, code = body.split(".", 1)
    return f"tianqin:KQ.i@{ex}.{code.rstrip('0123456789')}"


_CONT = {}


def continuous_controls(s, n, f, d, t_end, t_cut, ut_boxes):
    """Fallback when the frozen chart is too short: same underlying + timeframe from the continuous series,
    bars up to the chart's last bar time (pinned cutoff), +-SPAN bars around the sample time,
    every sample box of that underlying/timeframe +-3 bars excluded. Features are ATR-scaled, so the
    continuous series' price level does not matter."""
    import sys
    sys.path.insert(0, str(X.ROOT / "research-ui"))
    import data_adapter as D
    cid, tf = continuous_id(s["contract_id"]), s["timeframe"]
    key = (cid, tf)
    if key not in _CONT:
        try:
            bars = D.bars(X.ROOT, cid.split(":")[-1], tf, 0, cid, copy_result=False)["bars"]
        except Exception:
            bars = []
        _CONT[key] = bars
    bars = [b for b in _CONT[key] if b["time"] <= t_cut]
    if len(bars) < 60:
        return []
    t = np.array([b["time"] for b in bars], np.int64)
    o, h, l, c = (np.array([b[x] for b in bars], float) for x in ("open", "high", "low", "close"))
    atr, ma = X.series_arrays(o, h, l, c)
    if d > 0:
        O, H, L, C, M = o, h, l, c, ma
    else:
        O, H, L, C, M = -o, -l, -h, -c, {p: -v for p, v in ma.items()}
    bad = np.zeros(len(t), bool)
    for x, y in ut_boxes.get(key, []):
        i, j = int(np.searchsorted(t, x)), int(np.searchsorted(t, y))
        bad[max(0, i - 3):j + 4] = True
    e = int(np.searchsorted(t, t_end))
    out = []
    for k in range(max(CHAN_BACK + W, e - SPAN), min(len(c), e + SPAN)):
        if bad[k] or C[k] <= O[k] or not atr[k - 1] > 0:
            continue
        if not abs((C[k] - O[k]) / atr[k - 1] - f["t_body"]) <= 0.25 * f["t_body"]:
            continue
        cf = feats(k - n + 1, k, O, H, L, C, atr, M)
        if cf:
            out.append(cf)
    return out


KINDS = ["spike: last bar is its own pullback low", "fractal: last bar completes a bottom fractal",
         "fractal earlier in box", "with-trend: no pullback low in last 4 bars", "other"]


def main():
    idx = json.loads((X.STRAT / "系统记录" / "samples" / "current-index.json").read_text())
    samples = [json.loads((X.STRAT / r["sample_path"]).read_text()) for r in idx["samples"]]
    tags_on_disk = sum(bool((s.get("research_meta") or {}).get("groups")) for s in samples)
    cache, boxes, ut_boxes = {}, {}, {}
    for s in samples:
        k = s["snapshot_path"]
        if k not in cache:
            _, t, o, h, l, c = X.load_bars(s)
            atr, ma = X.series_arrays(o, h, l, c)
            cache[k] = (t, o, h, l, c, atr, ma)
        t = cache[k][0]
        s["_se"] = (int(np.searchsorted(t, s["entry_candles"]["start_time"])),
                    int(np.searchsorted(t, s["entry_candles"]["end_time"])))
        boxes.setdefault(k, []).append(s["_se"])
        ut_boxes.setdefault((continuous_id(s["contract_id"]), s["timeframe"]), []).append(
            (int(s["entry_candles"]["start_time"]), int(s["entry_candles"]["end_time"])))
    recs, skipped = [], Counter()
    for s in samples:
        a, e = s["_se"]
        n = e - a + 1
        key = s["snapshot_path"]
        t, o, h, l, c, atr, ma = cache[key]
        d = 1 if s["direction"] == "long" else -1
        if d > 0:
            O, H, L, C, M = o, h, l, c, ma
        else:
            O, H, L, C, M = -o, -l, -h, -c, {p: -v for p, v in ma.items()}
        f = feats(a, e, O, H, L, C, atr, M)
        if f is None:
            skipped["short history"] += 1
            continue
        if f["t_body"] <= 0:
            skipped["last bar not with-trend"] += 1
            continue
        ctrl = []
        for k in range(max(CHAN_BACK + W, e - SPAN), min(len(c), e + SPAN)):
            if any(x - 3 <= k <= y + 3 for x, y in boxes[key]) or C[k] <= O[k] or k - n + 1 < 0:
                continue
            b = (C[k] - O[k]) / atr[k - 1] if atr[k - 1] > 0 else np.nan
            if not abs(b - f["t_body"]) <= 0.25 * f["t_body"]:
                continue
            cf = feats(k - n + 1, k, O, H, L, C, atr, M)
            if cf:
                ctrl.append(cf)
        src = "chart"
        if len(ctrl) < 20:
            ctrl = continuous_controls(s, n, f, d, int(t[e]), int(t[-1]), ut_boxes)
            src = "continuous"
        if len(ctrl) < 20:
            skipped["<20 controls"] += 1
            continue
        recs.append({"full_id": f"STR-V2-0010/{s['id']}", "tf": s["timeframe"], "direction": s["direction"],
                     "underlying": X.underlying(s["contract_id"]), "start": int(t[a]), "end": int(t[e]),
                     "n": n, "ctrl_source": src, "n_ctrl": len(ctrl), "group": group_of(n), "f": f, "kind": kind(f),
                     "u": {q: pct(f[q], [x[q] for x in ctrl]) for q in f},
                     "ctrl_mean": {q: float(np.mean([x[q] for x in ctrl])) for q in f},
                     "ctrl_med": {q: float(np.median([x[q] for x in ctrl])) for q in f},
                     "ctrl_kind": {kk: float(np.mean([kind(x) == kk for x in ctrl])) for kk in KINDS},
                     "ctrl_lag": [float(np.mean([x["trough_lag"] == g for x in ctrl])) for g in range(W)],
                     "ctrl_pierce": [float(np.mean([x["pierce"] == g for x in ctrl])) for g in range(4)],
                     "combo": {q: float(fn(f)) for q, fn in COMBOS.items()},
                     "ctrl_combo": {q: float(np.mean([fn(x) for x in ctrl])) for q, fn in COMBOS.items()}})
    ev = events(recs)
    for r, x in zip(recs, ev):
        r["event"] = x
    out = {"tags_on_disk": tags_on_disk, "n": len(recs), "skipped": dict(skipped),
           "count_by_n": dict(Counter(r["n"] for r in recs)),
           "ctrl_source": dict(Counter(r["ctrl_source"] for r in recs)), "groups": {}}
    gsel = {"K1": lambda r: r["n"] == 1, "K2": lambda r: r["n"] == 2, "K3": lambda r: r["n"] == 3,
            "K>3": lambda r: r["n"] >= 4, "K>=2": lambda r: r["n"] >= 2}
    for g, sel in gsel.items():
        rs = [r for r in recs if sel(r)]
        evs = [r["event"] for r in rs]
        rows = {}
        for q in rs[0]["f"]:
            have = [r for r in rs if q in r["f"]]
            rows[q] = {"sample_med": float(np.median([r["f"][q] for r in have])),
                       "sample_mean": float(np.mean([r["f"][q] for r in have])),
                       "ctrl_med": float(np.median([r["ctrl_med"][q] for r in have])),
                       "ctrl_mean": float(np.mean([r["ctrl_mean"][q] for r in have])),
                       "u": summarize([r["u"][q] for r in have], [r["event"] for r in have])}
        out["groups"][g] = {
            "n": len(rs), "events": len(set(evs)),
            "long": sum(r["direction"] == "long" for r in rs), "rows": rows,
            "combo_sample": {q: float(np.mean([r["combo"][q] for r in rs])) for q in COMBOS},
            "combo_ctrl": {q: float(np.mean([r["ctrl_combo"][q] for r in rs])) for q in COMBOS},
            "kind_sample": {kk: float(np.mean([r["kind"] == kk for r in rs])) for kk in KINDS},
            "kind_ctrl": {kk: float(np.mean([r["ctrl_kind"][kk] for r in rs])) for kk in KINDS},
            "lag_sample": [float(np.mean([r["f"]["trough_lag"] == x for r in rs])) for x in range(W)],
            "lag_ctrl": [float(np.mean([r["ctrl_lag"][x] for r in rs])) for x in range(W)],
            "pierce_sample": [float(np.mean([r["f"]["pierce"] == x for r in rs])) for x in range(4)],
            "pierce_ctrl": [float(np.mean([r["ctrl_pierce"][x] for r in rs])) for x in range(4)]}
    out["samples"] = [{k: r[k] for k in ("full_id", "tf", "direction", "n", "group", "kind", "f")} for r in recs]
    (HERE / "kgroup_geometry.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("tags on disk", tags_on_disk, "| n", out["n"], "skipped", out["skipped"], "by n", sorted(out["count_by_n"].items()), out["ctrl_source"])
    for g, G in out["groups"].items():
        print(f"\n== {g}: n {G['n']} events {G['events']} long {G['long']}")
        for kk in KINDS:
            print(f"  {kk:48s} {G['kind_sample'][kk]:.0%} vs {G['kind_ctrl'][kk]:.0%}")
        for q in COMBOS:
            print(f"  [combo] {q:52s} {G['combo_sample'][q]:.0%} vs {G['combo_ctrl'][q]:.1%}")
        print("  lag  ", " ".join(f"{x:.0%}" for x in G["lag_sample"]), "|", " ".join(f"{x:.0%}" for x in G["lag_ctrl"]))
        print("  pierce", " ".join(f"{x:.0%}" for x in G["pierce_sample"]), "|", " ".join(f"{x:.0%}" for x in G["pierce_ctrl"]))
        for q, v in G["rows"].items():
            u = v["u"] or {}
            print(f"  {q:16s} med {v['sample_med']:.2f} vs {v['ctrl_med']:.2f}  mean {v['sample_mean']:.2f} vs {v['ctrl_mean']:.2f}"
                  f"  u {u.get('u_event_mean', float('nan')):.2f} z {u.get('z_event') if u.get('z_event') is None else round(u['z_event'], 1)}")


if __name__ == "__main__":
    main()
