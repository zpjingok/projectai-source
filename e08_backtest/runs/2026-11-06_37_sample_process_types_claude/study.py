"""Run 37 — Study 2 (not a backtest): the process before ZPJ's entry, and the setup types inside his samples.

ZPJ 2026-11-06: study the samples, not backtests. Run 34 looked at two snapshots (drawn bar, bar before). Here each
0012 sample becomes a 40-bar timeline before the drawn bar (direction-adjusted, in u of the drawn bar):
  pos20   close - MA20          low20  pullback-side extreme - MA20 (did the dip reach MA20?)
  width   fan width MA5..MA60   sfan   MA5 - MA20 (short fan)    lfan   MA20 - MA60 (long fan)
  slope20 MA20 slope per bar
Clustering uses the bars BEFORE the drawn one only (lags 1..40), so the shared push K doesn't drive the types:
5 series x 8 lags + pullback depth / age + prior push height, robust-scaled, k-means (numpy, 60 inits),
silhouette for k = 2..6; k is the best silhouette among 3..6 (ZPJ: what happens before entry "is not fixed").
Background = ordinary in-trend bars of the same datasets and direction (>10 bars from drawn bars), same timeline.
Event weights: one move drawn on several TFs counts once in 'events' (ZPJ draws several TFs on purpose).
Writes results.json, REPORT.md (Chinese) and process_types.html (offline, bilingual, system fonts)."""
from __future__ import annotations

import html
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-11-04_20_学生归纳入场离场_claude"))
sys.dont_write_bytecode = True
import kit  # noqa: E402

LAGS = 40
CL_LAGS = [40, 30, 20, 12, 8, 5, 3, 1]
SERIES = ["pos20", "low20", "width", "sfan", "lfan", "slope20"]
CL_SERIES = ["pos20", "width", "sfan", "lfan", "slope20"]
FAN = (5, 10, 20, 35, 60)
BG_PER = 150
SEED = 37
S_LAB = {"pos20": ("Close − MA20", "收盘离 MA20"), "low20": ("Dip − MA20", "回调那头离 MA20"),
         "width": ("Fan width MA5–60", "扇子宽度"), "sfan": ("Short fan MA5−MA20", "短扇"),
         "lfan": ("Long fan MA20−MA60", "长扇"), "slope20": ("MA20 slope / bar", "MA20 斜率")}


def timelines(d, s, idx):
    """(len(idx), LAGS+1, series) array; column 0 = lag 0 (drawn bar), column k = k bars before."""
    M = {p: s * d["ma"][p] for p in FAN}
    C = s * d["C"]
    X = d["L"] if s > 0 else -d["H"]
    stack = np.vstack([M[p] for p in FAN])
    width = stack.max(0) - stack.min(0)
    width[np.isnan(stack).any(0)] = np.nan
    raw = {"pos20": C - M[20], "low20": X - M[20], "width": width, "sfan": M[5] - M[20], "lfan": M[20] - M[60],
           "slope20": np.r_[np.nan, np.diff(M[20])]}
    lag_ix = idx[:, None] - np.arange(LAGS + 1)[None, :]
    u = d["u"][idx][:, None]
    return np.stack([raw[k][lag_ix] / u for k in SERIES], axis=2)


def cluster_features(TL):
    si = {k: i for i, k in enumerate(SERIES)}
    cols, names = [], []
    for k in CL_SERIES:
        for lg in CL_LAGS:
            cols.append(TL[:, lg, si[k]]); names.append(f"{k}@{lg}")
    low = TL[:, 1:16, si["low20"]]
    cols.append(np.nanmin(low, 1)); names.append("pull_depth")
    cols.append(1 + np.nanargmin(np.where(np.isnan(low), np.inf, low), 1).astype(float)); names.append("pull_age")
    cols.append(np.nanmax(TL[:, 5:41, si["pos20"]], 1)); names.append("prior_push")
    return np.column_stack(cols), names


def robust_scale(X):
    med = np.nanmedian(X, 0)
    iqr = np.nanpercentile(X, 75, 0) - np.nanpercentile(X, 25, 0)
    iqr[iqr <= 1e-12] = 1.0
    Z = np.clip((X - med) / iqr, -4, 4)
    return np.nan_to_num(Z), med, iqr


def kmeans(Z, k, rng, inits=60, iters=100):
    best = (np.inf, None, None)
    for _ in range(inits):
        cen = Z[rng.choice(len(Z), 1)]
        for _ in range(k - 1):                           # k-means++
            d2 = ((Z[:, None, :] - cen[None]) ** 2).sum(2).min(1)
            cen = np.vstack([cen, Z[rng.choice(len(Z), p=d2 / d2.sum())]])
        for _ in range(iters):
            lab = ((Z[:, None, :] - cen[None]) ** 2).sum(2).argmin(1)
            new = np.vstack([Z[lab == j].mean(0) if (lab == j).any() else cen[j] for j in range(k)])
            if np.allclose(new, cen):
                break
            cen = new
        inertia = ((Z - cen[lab]) ** 2).sum()
        if inertia < best[0]:
            best = (inertia, lab, cen)
    return best[1], best[2]


def silhouette(Z, lab):
    D = np.sqrt(((Z[:, None, :] - Z[None]) ** 2).sum(2))
    s = np.zeros(len(Z))
    for i in range(len(Z)):
        same = lab == lab[i]
        if same.sum() <= 1:
            continue
        a = D[i, same].sum() / (same.sum() - 1)
        b = min(D[i, lab == j].mean() for j in set(lab) if j != lab[i])
        s[i] = (b - a) / max(a, b)
    return float(s.mean())


def event_key(r):
    c = r["contract_id"].split(":")[1].replace("KQ.i@", "")
    return (c.split(".")[-1].rstrip("0123456789").upper(), r["s"], int(r["t"]) // (6 * 3600))


def load_all():
    sams = [r for r in kit.entry_samples() if r["study"] == "0012"]
    by_ds = defaultdict(list)
    for r in sams:
        by_ds[(r["contract_id"], r["tf"])].append(r)
    rng = np.random.default_rng(SEED)
    keep, TLs, bg = [], [], []
    for (cid, tf), rs in sorted(by_ds.items()):
        d = kit.load(cid, tf)
        idx = {r["id"]: kit.bar_index(d, r["t"]) for r in rs}
        near = np.zeros(d["n"], bool)
        for i in idx.values():
            if i >= 0:
                near[max(0, i - 10):i + 11] = True
        for s in (1, -1):
            mine = [r for r in rs if r["s"] == s and idx[r["id"]] >= 110]
            if mine:
                ii = np.array([idx[r["id"]] for r in mine])
                TL = timelines(d, s, ii)
                for r, i, tl in zip(mine, ii, TL):
                    if np.isfinite(tl[:, :]).all():
                        keep.append({**{k: r[k] for k in ("id", "contract_id", "tf", "group", "s", "t")}, "i": int(i)})
                        TLs.append(tl)
            pool = np.where(~near & kit.in_trend(d, s) & (np.arange(d["n"]) >= 110))[0]
            if len(pool) and any(r["s"] == s for r in rs):
                pick = rng.choice(pool, size=min(BG_PER, len(pool)), replace=False)
                tb = timelines(d, s, pick)
                bg.append(tb[np.isfinite(tb).all((1, 2))])
    return keep, np.array(TLs), np.concatenate(bg)


def describe(TL, BG, members):
    """Plain-language facts about one type vs the background (medians)."""
    si = {k: i for i, k in enumerate(SERIES)}
    m = lambda arr, k, lg: float(np.median(arr[:, lg, si[k]]))
    t = TL[members]
    f = {"pull_depth": float(np.median(np.min(t[:, 1:16, si["low20"]], 1))),
         "bg_pull_depth": float(np.median(np.min(BG[:, 1:16, si["low20"]], 1))),
         "width20": m(t, "width", 20), "width1": m(t, "width", 1), "bg_width20": m(BG, "width", 20), "bg_width1": m(BG, "width", 1),
         "lfan20": m(t, "lfan", 20), "lfan1": m(t, "lfan", 1), "bg_lfan1": m(BG, "lfan", 1),
         "sfan20": m(t, "sfan", 20), "sfan1": m(t, "sfan", 1), "sfan0": m(t, "sfan", 0), "bg_sfan1": m(BG, "sfan", 1),
         "slope20_20": m(t, "slope20", 20), "slope20_1": m(t, "slope20", 1), "bg_slope20_1": m(BG, "slope20", 1),
         "pos20_1": m(t, "pos20", 1), "pos20_0": m(t, "pos20", 0), "bg_pos20_1": m(BG, "pos20", 1),
         "prior_push": float(np.median(np.max(t[:, 5:41, si["pos20"]], 1))),
         "bg_prior_push": float(np.median(np.max(BG[:, 5:41, si["pos20"]], 1)))}
    return f


def words(f):
    en, zh = [], []
    pd = f["pull_depth"]
    if pd < -0.6:
        en.append(f"the dip went clearly through MA20 ({pd:+.1f}u)"); zh.append(f"回调明显穿过 MA20（{pd:+.1f}u）")
    elif pd < 0.35:
        en.append(f"the dip came to MA20 ({pd:+.1f}u)"); zh.append(f"回调到了 MA20 附近（{pd:+.1f}u）")
    else:
        en.append(f"the dip stayed above MA20 ({pd:+.1f}u)"); zh.append(f"回调停在 MA20 上方（{pd:+.1f}u）")
    dw = f["width1"] - f["width20"]
    en.append(f"fan width {f['width20']:.1f}→{f['width1']:.1f}u over the last 20 bars (ordinary trend bar: {f['bg_width1']:.1f}u)")
    zh.append(f"扇子宽度 20 根前 {f['width20']:.1f}u → 前一根 {f['width1']:.1f}u（普通趋势 K {f['bg_width1']:.1f}u），"
              + ("在收拢" if dw < -0.3 else "在张开" if dw > 0.3 else "差不多"))
    en.append(f"long fan {f['lfan20']:+.1f}→{f['lfan1']:+.1f}u (ordinary {f['bg_lfan1']:+.1f}u)")
    zh.append(f"长扇 MA20−MA60 {f['lfan20']:+.1f} → {f['lfan1']:+.1f}u（普通 {f['bg_lfan1']:+.1f}u）")
    en.append(f"short fan before the push {f['sfan1']:+.2f}u, after it {f['sfan0']:+.2f}u")
    zh.append(f"短扇 MA5−MA20 推力 K 前 {f['sfan1']:+.2f}u，推完 {f['sfan0']:+.2f}u")
    en.append(f"MA20 slope {f['slope20_20']:+.2f}→{f['slope20_1']:+.2f}u/bar (ordinary {f['bg_slope20_1']:+.2f})")
    zh.append(f"MA20 斜率 {f['slope20_20']:+.2f} → {f['slope20_1']:+.2f}u/根（普通 {f['bg_slope20_1']:+.2f}）")
    en.append(f"earlier push reached {f['prior_push']:+.1f}u above MA20 (ordinary {f['bg_prior_push']:+.1f}u)")
    zh.append(f"之前那一段最远离 MA20 {f['prior_push']:+.1f}u（普通 {f['bg_prior_push']:+.1f}u）")
    return en, zh


# ---------------------------------------------------------------- SVG
def line_panel(TL, BG, members, key, w=230, h=96):
    si = SERIES.index(key)
    lg = np.arange(LAGS, -1, -1)
    t = TL[members][:, ::-1, si]
    b = BG[:, ::-1, si]
    med, q1, q3 = np.median(t, 0), np.percentile(t, 25, 0), np.percentile(t, 75, 0)
    bm = np.median(b, 0)
    lo, hi = float(min(q1.min(), bm.min(), 0)), float(max(q3.max(), bm.max(), 0))
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    X = lambda k: 4 + (w - 8) * k / LAGS
    Y = lambda v: 4 + (h - 18) * (hi - v) / (hi - lo)
    pts = lambda arr: " ".join(f"{X(k):.1f},{Y(v):.1f}" for k, v in enumerate(arr))
    band = " ".join(f"{X(k):.1f},{Y(v):.1f}" for k, v in enumerate(q3)) + " " + \
           " ".join(f"{X(k):.1f},{Y(v):.1f}" for k, v in reversed(list(enumerate(q1))))
    en, zh = S_LAB[key]
    return (f'<figure class="mini"><svg viewBox="0 0 {w} {h}" role="img" aria-label="{en}">'
            f'<line x1="4" x2="{w-4}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" class="zero"/>'
            f'<polygon points="{band}" class="band"/><polyline points="{pts(bm)}" class="bgline"/>'
            f'<polyline points="{pts(med)}" class="medline"/>'
            f'<line x1="{X(LAGS):.1f}" x2="{X(LAGS):.1f}" y1="4" y2="{h-14}" class="now"/>'
            f'<text x="4" y="{h-3}" class="ax">−40</text><text x="{w-4}" y="{h-3}" class="ax" text-anchor="end">drawn bar</text>'
            f'</svg><figcaption>{en}<span class="zhi">{zh}</span></figcaption></figure>')


def candle_chart(d, i, s, title, w=380, h=210, back=60):
    a = max(0, i - back)
    O, H, L, C = d["O"][a:i + 1], d["H"][a:i + 1], d["L"][a:i + 1], d["C"][a:i + 1]
    mas = {p: d["ma"][p][a:i + 1] for p in FAN}
    vals = np.r_[H, L, *[x[np.isfinite(x)] for x in mas.values()]]
    lo, hi = float(np.nanmin(vals)), float(np.nanmax(vals))
    pad = (hi - lo) * 0.05 or 1
    lo, hi = lo - pad, hi + pad
    n = len(C)
    cw = (w - 10) / n
    X = lambda k: 5 + cw * (k + 0.5)
    Y = lambda v: 6 + (h - 24) * (hi - v) / (hi - lo)
    parts = []
    for k in range(n):
        cls = "up" if C[k] >= O[k] else "dn"
        parts.append(f'<line x1="{X(k):.1f}" x2="{X(k):.1f}" y1="{Y(H[k]):.1f}" y2="{Y(L[k]):.1f}" class="wick {cls}"/>')
        y0, y1 = sorted((Y(O[k]), Y(C[k])))
        parts.append(f'<rect x="{X(k) - cw * 0.35:.1f}" y="{y0:.1f}" width="{cw * 0.7:.1f}" height="{max(y1 - y0, 0.8):.1f}" class="body {cls}"/>')
    for p, x in mas.items():
        seg = " ".join(f"{X(k):.1f},{Y(v):.1f}" for k, v in enumerate(x) if np.isfinite(v))
        parts.append(f'<polyline points="{seg}" class="ma ma{p}"/>')
    parts.append(f'<line x1="{X(n - 1):.1f}" x2="{X(n - 1):.1f}" y1="4" y2="{h - 16}" class="now"/>')
    parts.append(f'<text x="{X(n - 1) - 3:.1f}" y="{h - 4}" class="ax" text-anchor="end">{"long 多" if s > 0 else "short 空"} ▲ drawn</text>')
    return (f'<figure class="cc"><svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}">{"".join(parts)}</svg>'
            f'<figcaption class="mono">{html.escape(title)}</figcaption></figure>')


CSS = """
:root{color-scheme:light;--paper:#f3f4f7;--surface:#fff;--ink:#1a1e26;--ink-2:#555c69;--ink-3:#8a909c;--rule:#dce0e6;
--accent:#3446c4;--up:#d23c3c;--down:#1f8a4c;--ma5:#3699b5;--ma10:#1a1e26;--ma20:#e52db7;--ma35:#ff5400;--ma60:#2d871b;
--f-display:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,"Songti SC",serif;
--f-body:-apple-system,BlinkMacSystemFont,"Segoe UI","Helvetica Neue",Arial,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
--f-data:"SF Mono",Menlo,Consolas,"Liberation Mono",monospace}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--paper:#111318;--surface:#191c22;--ink:#e9ebef;--ink-2:#a6adb9;
--ink-3:#737a87;--rule:#2b3039;--accent:#95a1ff;--up:#f06b6b;--down:#43bb7a;--ma10:#e9ebef;--ma60:#52b843}}
*{box-sizing:border-box}html,body{margin:0}
body{background:var(--paper);color:var(--ink);font:14px/1.5 var(--f-body);padding-inline:max(16px,env(safe-area-inset-left,0px));padding-block:20px 48px}
.wrap{max-width:1240px;margin:0 auto;display:grid;gap:18px}
h1{font:600 28px/1.2 var(--f-display);margin:0}h2{font:600 21px/1.25 var(--f-display);margin:0}
.zh{display:block;font-size:.8em;color:var(--ink-2);font-weight:400}.zhi{font-size:.8em;color:var(--ink-2);margin-left:6px}
.lede{color:var(--ink-2);max-width:86ch;margin:0}.mono{font-family:var(--f-data);font-variant-numeric:tabular-nums}
section.type{background:var(--surface);border:1px solid var(--rule);border-radius:10px;padding:14px 16px;display:grid;gap:12px}
.facts{margin:0;padding-left:18px;color:var(--ink);max-width:95ch}.facts li{margin:2px 0}
.minis{display:flex;flex-wrap:wrap;gap:10px}.mini{margin:0;width:230px;max-width:100%}
.mini figcaption{font-size:12px;color:var(--ink-2)}.mini svg,.cc svg{width:100%;height:auto;display:block}
.ccs{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px}.cc{margin:0}
.cc figcaption{font-size:11px;color:var(--ink-2)}
.zero{stroke:var(--rule);stroke-width:1}.band{fill:var(--accent);opacity:.14}.medline{fill:none;stroke:var(--accent);stroke-width:2}
.bgline{fill:none;stroke:var(--ink-3);stroke-width:1.5;stroke-dasharray:4 3}.now{stroke:var(--ink-3);stroke-dasharray:3 3}
.ax{font:10px var(--f-data);fill:var(--ink-3)}.wick{stroke-width:1}.wick.up{stroke:var(--up)}.wick.dn{stroke:var(--down)}
.body.up{fill:var(--up)}.body.dn{fill:var(--down)}.ma{fill:none;stroke-width:1.3}
.ma5{stroke:var(--ma5)}.ma10{stroke:var(--ma10)}.ma20{stroke:var(--ma20);stroke-width:1.8}.ma35{stroke:var(--ma35)}.ma60{stroke:var(--ma60)}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--ink-2)}.sw{display:inline-block;width:16px;height:3px;vertical-align:middle;margin-right:4px}
.ask{margin:0;padding:10px 12px;border-left:3px solid var(--ma35);background:var(--paper);border-radius:6px;max-width:95ch}
.tbl{overflow-x:auto}table{border-collapse:collapse;font-size:13px}th,td{border-bottom:1px solid var(--rule);padding:4px 10px;text-align:left}
"""


def page(types, k, sil, n, n_ev, tfmix):
    legend = ('<div class="legend"><span><span class="sw" style="background:var(--accent)"></span>this type, median (band = middle half)'
              '<span class="zhi">这一类中位数（色带 = 中间一半）</span></span><span><span class="sw" style="background:var(--ink-3)"></span>'
              'ordinary in-trend bar<span class="zhi">普通趋势 K</span></span>'
              + "".join(f'<span><span class="sw" style="background:var(--ma{p})"></span>MA{p}</span>' for p in FAN) + "</div>")
    rows = "".join(f"<tr><td>{t['name']}</td><td class='mono'>{t['n']} / {t['n_ev']:.0f}</td><td class='mono'>{t['mix']}</td></tr>" for t in types)
    out = ["<!doctype html><html lang='en'><head><meta charset='utf-8'>"
           "<meta name='viewport' content='width=device-width, initial-scale=1, viewport-fit=cover'>"
           f"<title>Entry Process Types</title><style>{CSS}</style></head><body><div class='wrap'><header>"
           "<h1>Entry process types<span class='zh'>入场前的过程：你的样本分成几类</span></h1>"
           f"<p class='lede'>STR-V2-0012, {n} drawn entries ({n_ev:.0f} moves). Each entry = the 40 bars before the drawn bar, "
           "flipped so up = the trade side, in u. Types come from the bars <em>before</em> the drawn bar only. "
           f"k = {k}, silhouette {sil:.2f} (above ~0.25 = clearly separated; below ~0.15 = types blend into each other). "
           "Charts show only up to the drawn bar — nothing after it."
           "<span class='zh'>每个入场 = 画的那根之前 40 根，做空翻过来看，单位 u。分类只用画的那根之前的 K。"
           "K 线图只画到画的那根为止，后面不显示。请你给每一类起个名字，或者说哪一类混了不该在一起的。</span></p>"
           f"{legend}<div class='tbl'><table><tr><th>Type 类</th><th>samples / moves 样本 / 行情</th><th>timeframes 周期</th></tr>{rows}</table></div></header>"]
    for t in types:
        out.append(f"<section class='type'><h2>{t['name']} · {t['n']} samples / {t['n_ev']:.0f} moves"
                   f"<span class='zh'>{t['name_zh']} · {t['n']} 个样本 / {t['n_ev']:.0f} 次行情 · {t['mix']}</span></h2>"
                   "<ul class='facts'>" + "".join(f"<li>{e}<span class='zh'>{z}</span></li>" for e, z in zip(t["en"], t["zh"])) + "</ul>"
                   + (f"<p class='ask'>{t['note'][0]}<span class='zh'>{t['note'][1]}</span></p>" if t.get("note") else "") +
                   f"<div class='minis'>{''.join(t['minis'])}</div><div class='ccs'>{''.join(t['charts'])}</div></section>")
    out.append("<p class='lede'>Descriptive only: no outcomes, no backtest. Generated by run 37 study.py."
               "<span class='zh'>只是描述你的样本，不看结果、不回测。</span></p></div></body></html>")
    return "".join(out)


def main():
    keep, TL, BG = load_all()
    X, names = cluster_features(TL)
    Z, _, _ = robust_scale(X)
    rng = np.random.default_rng(SEED)
    sil, fits = {}, {}
    for k in range(2, 7):
        lab, cen = kmeans(Z, k, rng)
        fits[k] = (lab, cen)
        sil[k] = silhouette(Z, lab)
    k = max(range(3, 7), key=lambda j: sil[j])
    lab, cen = fits[k]
    ev = Counter(event_key(r) for r in keep)
    w = np.array([1.0 / ev[event_key(r)] for r in keep])
    order = sorted(range(k), key=lambda j: -(lab == j).sum())
    types, letters = [], "ABCDEF"
    for rank, j in enumerate(order):
        mem = np.where(lab == j)[0]
        f = describe(TL, BG, mem)
        en, zh = words(f)
        mix = Counter(keep[m]["group"] for m in mem)
        mixs = " · ".join(f"{g} {mix[g]}" for g in kit.GROUPS if mix[g])
        dist = ((Z[mem] - cen[j]) ** 2).sum(1)
        charts, seen = [], set()
        for m in mem[np.argsort(dist)]:
            r = keep[m]
            if event_key(r) in seen:
                continue
            seen.add(event_key(r))
            d = kit.load(r["contract_id"], r["tf"])
            when = datetime.fromtimestamp(int(d["T"][r["i"]]), timezone.utc).strftime("%Y-%m-%d %H:%M")
            sl = TL[m, 1, SERIES.index("slope20")]
            dip = float(np.min(TL[m, 1:16, SERIES.index("low20")]))
            charts.append(candle_chart(d, r["i"], r["s"], f"{r['id']} · {r['contract_id'].split(':')[1]} {r['tf']} · {when}"
                                       f" · MA20 slope {sl:+.2f}u/bar · dip {dip:+.1f}u vs MA20"))
            if len(charts) == 6:
                break
        sl1 = TL[mem, 1, SERIES.index("slope20")]
        note = None
        if f["slope20_1"] <= 0.02:
            note = (f"Question for ZPJ: in this type MA20 has gone flat before the entry — {np.mean(sl1 <= 0.03):.0%} have MA20 slope ≤ +0.03u/bar "
                    f"on the bar before, {np.mean(sl1 < 0):.0%} even slightly against the trade. You called 'MA10 flat too long → MA20 flattens' a bad "
                    "evolution (2026-11-05), yet you drew these. What makes them OK — the long fan MA20−MA60 still held, the dip already went deep, "
                    "or something else? The slope and dip are under each chart.",
                    f"问你：这一类进场前 MA20 已经走平——{np.mean(sl1 <= 0.03):.0%} 的样本前一根 MA20 斜率 ≤ +0.03u/根，{np.mean(sl1 < 0):.0%} 甚至略微逆向。"
                    "你 11-05 说过“MA10 走平太久、MA20 跟着走平 = 劣性演变”，可这些是你画的入场。是什么让它们还能做——长扇 MA20−MA60 撑住了？回调已经够深？"
                    "还是别的？每张图下面写了 MA20 斜率和回调深度。")
        types.append({"name": f"Type {letters[rank]}", "name_zh": f"{letters[rank]} 类", "n": int(len(mem)), "n_ev": float(w[mem].sum()), "note": note,
                      "mix": mixs, "facts": f, "en": en, "zh": zh, "members": [keep[m]["id"] + "|" + keep[m]["contract_id"] + "|" + keep[m]["tf"] for m in mem],
                      "minis": [line_panel(TL, BG, mem, s) for s in ("pos20", "low20", "width", "sfan", "lfan", "slope20")],
                      "charts": charts})
    (HERE / "process_types.html").write_text(page(types, k, sil[k], len(keep), w.sum(), None), encoding="utf-8")
    res = {"n": len(keep), "n_events": float(w.sum()), "n_background": int(len(BG)), "silhouette": sil, "k": k,
           "types": [{kk: v for kk, v in t.items() if kk not in ("minis", "charts")} for t in types]}
    (HERE / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    L = [f"# Run 37 — 研究 2：入场前的过程，样本分几类（不是回测）", "",
         f"- 样本 {len(keep)} 个（{w.sum():.0f} 次行情），背景 = 同图同方向普通趋势 K {len(BG)} 根。只用画的那根**之前** 40 根分类。",
         f"- 轮廓系数（越高分得越开，>0.25 清楚，<0.15 类之间是连着的）：" + "，".join(f"k={kk} {v:.2f}" for kk, v in sil.items()) + f"；选 k = {k}。",
         "- 页面：`process_types.html`（离线，双语，K 线只画到画的那根）。", ""]
    for t in types:
        L += [f"## {t['name_zh']}：{t['n']} 个样本 / {t['n_ev']:.0f} 次行情（{t['mix']}）", ""] + [f"- {z}" for z in t["zh"]] + [""]
    (HERE / "REPORT.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
