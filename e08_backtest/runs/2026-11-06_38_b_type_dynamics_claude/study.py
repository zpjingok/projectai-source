"""Run 38 — ZPJ's words on the Type-B charts turned into measurable MA dynamics (not a backtest).

ZPJ 2026-11-06 on run 37's Type B examples: good = "MA20 started turning, MA35 too" / "long upper wick, price in the
MA35-MA60 vacuum, MA60 slope accelerating, MA20 turning, MA20 barely pulled during the bounce, a bit far from MA20 —
a further drop would drag MA20 into a turn"; doubtful = "MA10 steep but MA20 didn't follow, a bet that MA10 drags
MA20" / "MA20-MA35 relation trending badly". He: these relations are dynamic, not fixed — Claude induces them.

All direction-adjusted (up = with the trade), in u of the drawn bar t, bars <= t only:
  turn20 / turn35 / turn60  3-bar slope now minus its lowest value in the last 10 bars (how much the MA turned toward the trade)
  sync_slow                 min(turn20, turn35): both MA20 and MA35 turning together
  curv20                    3-bar slope of MA20 now minus 3 bars ago (MA20 bending)
  drag20                    zero-velocity extrapolation: if price just holds at this close, MA20 slope over the next 5 bars
                            (the closes that will drop out are already known, so this is arithmetic at t, not a forecast)
  lead10_20                 MA10 slope minus MA20 slope (MA10 running ahead of MA20)
  resilience                during the counter-move (best point of the last 20 bars -> deepest point after it), how far MA20
                            was pulled against the trade / how far price moved against (lower = MA20 held)
  vacuum                    where the close sits between MA35 (0) and MA60 (1); <0 = not yet below MA35, >1 = beyond MA60
  gap35_60                  MA35 - MA60 (room of the vacuum)
  accel60                   MA60 3-bar slope now minus 5 bars ago
  wick                      counter-side wick of the drawn bar / its range (upper wick for a short)
  dist20                    close - MA20
  gap20_35 / gap20_35_chg   MA20 - MA35 and its 5-bar change
Percentile vs ordinary in-trend bars of the same dataset and direction (50 = ordinary), per run-37 type.
Also builds label_b.html: 20 more Type-B charts (not the 6 already judged, one per move, up to the drawn bar only, no
numbers) for ZPJ to mark good / doubtful / bad. Writes results.json + REPORT.md (Chinese)."""
from __future__ import annotations

import html
import importlib.util
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent
spec = importlib.util.spec_from_file_location("run37", RUNS / "2026-11-06_37_sample_process_types_claude" / "study.py")
R37 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R37)
kit = R37.kit

FEATS = ["turn20", "turn35", "turn60", "sync_slow", "curv20", "drag20", "lead10_20", "resilience", "vacuum", "gap35_60",
         "accel60", "wick", "dist20", "gap20_35", "gap20_35_chg"]
LAB = {"turn20": "MA20 拐向顺势多少", "turn35": "MA35 拐向顺势多少", "turn60": "MA60 拐向顺势多少",
       "sync_slow": "MA20 和 MA35 一起拐（取小的那个）", "curv20": "MA20 在弯（3 根斜率变化）",
       "drag20": "价格不动时 MA20 会不会被拽着顺势走（零速外推）", "lead10_20": "MA10 比 MA20 陡多少（MA10 跑在前面）",
       "resilience": "回调时 MA20 被拉动 ÷ 价格回调（小 = MA20 硬）", "vacuum": "收盘在 MA35(0)~MA60(1) 之间的位置",
       "gap35_60": "MA35−MA60 间距（真空区多大）", "accel60": "MA60 斜率在加速", "wick": "推力 K 逆向影线占整根",
       "dist20": "收盘离 MA20", "gap20_35": "MA20−MA35", "gap20_35_chg": "MA20−MA35 5 根变化"}
N_LABEL = 20
SEED = 38


def features(d, s):
    n, u = d["n"], d["u"]
    C, O = s * d["C"], s * d["O"]
    fav = d["H"] if s > 0 else -d["L"]
    adv = d["L"] if s > 0 else -d["H"]
    M = {p: s * d["ma"][p] for p in (10, 20, 35, 60)}
    lag = lambda x, k: np.r_[np.full(k, np.nan), x[:-k]]
    sl3 = {p: (M[p] - lag(M[p], 3)) / 3 for p in M}
    F = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        for p in (20, 35, 60):
            mn = np.full(n, np.nan)
            for t in range(10, n):
                mn[t] = np.nanmin(sl3[p][t - 10:t + 1])
            F[f"turn{p}"] = (sl3[p] - mn) / u
        F["sync_slow"] = np.fmin(F["turn20"], F["turn35"])
        F["curv20"] = (sl3[20] - lag(sl3[20], 3)) / u
        # zero-velocity extrapolation: MA20[t+5] if the next 5 closes equal C[t]
        csum = np.r_[0.0, np.cumsum(np.nan_to_num(C))]
        drag = np.full(n, np.nan)
        for t in range(25, n):
            known = csum[t + 1] - csum[t + 1 - 15]          # closes t-14..t stay in the window
            fut = (known + 5 * C[t]) / 20
            drag[t] = (fut - M[20][t]) / 5
        F["drag20"] = drag / u
        F["lead10_20"] = (sl3[10] - sl3[20]) / u
        res = np.full(n, np.nan)
        for t in range(25, n):
            w0 = t - 20
            j = w0 + int(np.nanargmax(fav[w0:t + 1]))
            if j >= t:
                continue
            m = j + int(np.nanargmin(adv[j:t + 1]))
            price = fav[j] - adv[m]
            ma = M[20][j] - np.nanmin(M[20][j:t + 1])
            if price > 0:
                res[t] = ma / price
        F["resilience"] = res
        F["vacuum"] = (M[35] - C) / (M[35] - M[60])
        F["vacuum"][~((M[35] - M[60]) > 0)] = np.nan
        F["gap35_60"] = (M[35] - M[60]) / u
        F["accel60"] = (sl3[60] - lag(sl3[60], 5)) / u
        top = np.maximum(d["O"], d["C"]) if s < 0 else None
        rng_ = d["H"] - d["L"]
        wick = (d["H"] - np.maximum(d["O"], d["C"])) if s < 0 else (np.minimum(d["O"], d["C"]) - d["L"])
        F["wick"] = np.where(rng_ > 0, wick / rng_, np.nan)
        F["dist20"] = (C - M[20]) / u
        F["gap20_35"] = (M[20] - M[35]) / u
        F["gap20_35_chg"] = F["gap20_35"] - lag(F["gap20_35"], 5)
    return F


def pct(x, bg):
    bg = bg[np.isfinite(bg)]
    if not np.isfinite(x) or len(bg) < 50:
        return np.nan
    return 100.0 * ((bg < x).mean() + 0.5 * (bg == x).mean())


def main():
    res37 = json.loads((RUNS / "2026-11-06_37_sample_process_types_claude" / "results.json").read_text(encoding="utf-8"))
    typ = {}
    for t in res37["types"]:
        for m in t["members"]:
            typ[m] = t["name"][-1]
    fb = json.loads((RUNS / "2026-11-06_37_sample_process_types_claude" / "zpj_feedback_20261106.json").read_text(encoding="utf-8"))
    judged = {(x["id"], x["contract_id"]): x["verdict"] for x in fb["labels"]}
    sams = [r for r in kit.entry_samples() if r["study"] == "0012"]
    by_ds = defaultdict(list)
    for r in sams:
        by_ds[(r["contract_id"], r["tf"])].append(r)
    rows = []
    for (cid, tf), rs in sorted(by_ds.items()):
        d = kit.load(cid, tf)
        idx = {r["id"]: kit.bar_index(d, r["t"]) for r in rs}
        near = np.zeros(d["n"], bool)
        for i in idx.values():
            if i >= 0:
                near[max(0, i - 10):i + 11] = True
        for s in (1, -1):
            mine = [r for r in rs if r["s"] == s and f"{r['id']}|{cid}|{tf}" in typ]
            if not mine:
                continue
            F = features(d, s)
            bg = ~near & kit.in_trend(d, s)
            bg[:110] = False
            for r in mine:
                i = idx[r["id"]]
                row = {"id": r["id"], "cid": cid, "tf": tf, "s": s, "i": int(i), "type": typ[f"{r['id']}|{cid}|{tf}"],
                       "group": r["group"], "ev": "|".join(map(str, R37.event_key(r))), "zpj": judged.get((r["id"], cid))}
                for k in FEATS:
                    row[k] = float(F[k][i])
                    row[k + "@p"] = pct(F[k][i], F[k][bg])
                rows.append(row)
    return rows


def summarize(rows):
    out = {}
    for g in ["all", "A", "B", "C"]:
        rs = [r for r in rows if g == "all" or r["type"] == g]
        out[g] = {"n": len(rs)}
        for k in FEATS:
            v = np.array([r[k + "@p"] for r in rs], float)
            v = v[np.isfinite(v)]
            out[g][k] = {"pct": float(v.mean()) if len(v) else None, "se": float(28.87 / np.sqrt(max(len(v), 1))),
                         "median": float(np.nanmedian([r[k] for r in rs]))}
    return out


def label_page(rows):
    rng = np.random.default_rng(SEED)
    pool = [r for r in rows if r["type"] == "B" and r["zpj"] is None]
    seen, pick = set(), []
    for j in rng.permutation(len(pool)):
        r = pool[j]
        if r["ev"] in seen:
            continue
        seen.add(r["ev"])
        pick.append(r)
        if len(pick) == N_LABEL:
            break
    pick.sort(key=lambda r: (["1m-3m", "5m-15m", "30m-240m", "1d+"].index(r["group"]), r["id"]))
    cards = []
    for r in pick:
        d = kit.load(r["cid"], r["tf"])
        when = datetime.fromtimestamp(int(d["T"][r["i"]]), timezone.utc).strftime("%Y-%m-%d %H:%M")
        key = f"{r['id']} {r['cid'].split(':')[1]} {r['tf']} {when}"
        chart = R37.candle_chart(d, r["i"], r["s"], key, w=560, h=280, back=80)
        cards.append(f"<article class='card' data-key='{html.escape(key)}'>{chart}<div class='btns'>"
                     "<button data-v='good'>Good<span class='zhi'>好</span></button>"
                     "<button data-v='doubtful'>Doubtful<span class='zhi'>存疑</span></button>"
                     "<button data-v='bad'>Bad<span class='zhi'>不好</span></button></div>"
                     "<input type='text' placeholder='why (optional) · 为什么（可不填）'></article>")
    css = R37.CSS + """
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(520px,100%),1fr));gap:12px}
.card{background:var(--surface);border:1px solid var(--rule);border-radius:10px;padding:10px;display:grid;gap:8px}
.btns{display:flex;gap:8px;flex-wrap:wrap}button,input,textarea{font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--rule);border-radius:6px;padding:6px 10px}
button{cursor:pointer}button[aria-pressed=true]{background:var(--accent);color:#fff;border-color:var(--accent)}
button[aria-pressed=true] .zhi{color:inherit}input{width:100%}textarea{width:100%;min-height:150px;font-family:var(--f-data);font-size:12px}
.sticky{position:sticky;top:env(safe-area-inset-top,0px);background:var(--paper);padding-block:8px;z-index:2}
"""
    js = """
const KEY='run38_labels';let st={};try{st=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
const out=document.getElementById('out'),cnt=document.getElementById('cnt');
function save(){try{localStorage.setItem(KEY,JSON.stringify(st))}catch(e){}render()}
function render(){const lines=[];let n=0;document.querySelectorAll('.card').forEach(c=>{const k=c.dataset.key,v=st[k]||{};
c.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',v.v===b.dataset.v?'true':'false'));
const inp=c.querySelector('input');if(document.activeElement!==inp)inp.value=v.why||'';if(v.v){n++;lines.push(k+' | '+v.v+(v.why?' | '+v.why:''))}});
out.value=lines.join('\\n');cnt.textContent=n}
document.querySelectorAll('.card').forEach(c=>{const k=c.dataset.key;
c.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{st[k]=Object.assign({},st[k],{v:b.dataset.v});save()}));
c.querySelector('input').addEventListener('input',e=>{st[k]=Object.assign({},st[k],{why:e.target.value});save()})});
document.getElementById('copy').addEventListener('click',()=>{out.select();try{navigator.clipboard.writeText(out.value)}catch(e){document.execCommand('copy')}});
render();
"""
    legend = "".join(f'<span><span class="sw" style="background:var(--ma{p})"></span>MA{p}</span>' for p in (5, 10, 20, 35, 60))
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1, viewport-fit=cover'>"
            f"<title>Type B Labels</title><style>{css}</style></head><body><div class='wrap'><header>"
            "<h1>Type B — your call<span class='zh'>B 类再看 20 张：好 / 存疑 / 不好</span></h1>"
            "<p class='lede'>20 more Type-B entries you drew (one per move, none of the 6 you already judged). Each chart stops at the drawn bar; "
            "nothing after it, no numbers. Mark each one, add a few words if you like, then press Copy and paste the text into the chat. "
            "Your marks stay in this browser."
            "<span class='zh'>20 张你画过的 B 类入场（每次行情一张，不含已经评过的 6 张）。图只画到你画的那根，后面不显示，也不标数字。"
            "每张点一下，想写就写一句为什么，最后点“复制”，把文字贴回聊天。标记会留在这个浏览器里。</span></p>"
            f"<div class='legend'>{legend}<span>red = up K · green = down K<span class='zhi'>红涨绿跌</span></span></div></header>"
            f"<div class='cards'>{''.join(cards)}</div>"
            "<div class='sticky'><p class='lede'>Marked <b id='cnt'>0</b> / 20<span class='zhi'>已标</span> "
            "<button id='copy'>Copy<span class='zhi'>复制</span></button></p><textarea id='out' readonly></textarea></div>"
            f"</div><script>{js}</script></body></html>"), pick


def report(S, rows):
    L = ["# Run 38 — 把你对 B 类的话变成可以量的均线动态（不是回测）", "",
         "- 每个量都按做单方向翻正（顺势 = 正），单位 u，只用画的那根及之前。百分位 = 和同图同方向的普通趋势 K 比，50 = 普通。",
         f"- 样本 {S['all']['n']}（A {S['A']['n']} · B {S['B']['n']} · C {S['C']['n']}）。", "",
         "## 1. 你的样本 vs 普通趋势 K（百分位，± 约 1 个标准误）", "",
         "| 量 | 全部 | A 类 | B 类 | C 类 |", "|---|---|---|---|---|"]
    for k in FEATS:
        cells = [f"{S[g][k]['pct']:.0f} ±{S[g][k]['se']:.0f}" if S[g][k]["pct"] is not None else "—" for g in ("all", "A", "B", "C")]
        L.append(f"| {LAB[k]} | " + " | ".join(cells) + " |")
    L += ["", "## 2. 你评过的 6 张（数值 u；括号里是百分位）", "",
          "| 量 | " + " | ".join(f"{r['id']} {r['tf']} **{r['zpj']}**" for r in rows if r["zpj"]) + " |",
          "|---|" + "---|" * sum(1 for r in rows if r["zpj"])]
    for k in FEATS:
        L.append(f"| {LAB[k]} | " + " | ".join(f"{r[k]:+.2f}（{r[k + '@p']:.0f}）" if np.isfinite(r[k]) else "—" for r in rows if r["zpj"]) + " |")
    L += ["", "## 口径", "- 6 张只是看方向，不能下结论；20 张新标注回来后再一起看。", "- 标注页：`label_b.html`（离线）。"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    rows = main()
    S = summarize(rows)
    page, pick = label_page(rows)
    (HERE / "label_b.html").write_text(page, encoding="utf-8")
    (HERE / "results.json").write_text(json.dumps({"summary": S, "rows": rows, "label_set": [f"{r['id']}|{r['cid']}|{r['tf']}" for r in pick]},
                                                  ensure_ascii=False, indent=1))
    rep = report(S, rows)
    (HERE / "REPORT.md").write_text(rep, encoding="utf-8")
    print(rep)
