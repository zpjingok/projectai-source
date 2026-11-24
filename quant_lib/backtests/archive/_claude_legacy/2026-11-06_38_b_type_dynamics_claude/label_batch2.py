"""Run 38, labeling batch 2: fresh charts to confirm or kill the two candidates from labels_check.py.

Candidates (picked as the best of 23 quantities on 25 marks, so not yet trusted):
  C1 MA20 - MA35 gap at the drawn bar (good had +0.80u vs +0.23u, AUC 0.77)
  C2 pullback low vs MA60 over the last 15 bars (AUC 0.64)
Prediction, written before ZPJ marks anything: on the new charts, good entries have the larger MA20-MA35 gap.
Proposed reading (Claude's, told to ZPJ): C1 'holds' if AUC >= 0.65 on batch 2; C2 reported alongside.
Selection: 0012 samples of types A / B / C (7 / 7 / 6), none of the 25 already marked and no move (event) already
marked; inside each type half from the top third of the C1 gap and half from the bottom third, one per move.
Order shuffled; the page shows no numbers. Writes label_batch2.html + batch2_set.json (the hidden values)."""
from __future__ import annotations

import html
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


R38 = _load("run38", HERE / "study.py")
LC = _load("labels_check", HERE / "labels_check.py")
R37, kit = R38.R37, R38.kit
PER_TYPE = {"A": 7, "B": 7, "C": 6}
SEED = 382


def main():
    res = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    rows = res["rows"]
    marked = json.loads((HERE / "labels_check.json").read_text(encoding="utf-8"))["rows"]
    marked_ids = {x["id"] for x in marked}
    marked_ev = {r["ev"] for r in rows if r["id"] in marked_ids}
    rng = np.random.default_rng(SEED)
    pick = []
    for typ, k in PER_TYPE.items():
        pool = [r for r in rows if r["type"] == typ and r["id"] not in marked_ids and r["ev"] not in marked_ev and np.isfinite(r["gap20_35"])]
        g = np.array([r["gap20_35"] for r in pool])
        lo_t, hi_t = np.quantile(g, [1 / 3, 2 / 3])
        for side, cond, need in (("wide", lambda v: v >= hi_t, (k + 1) // 2), ("narrow", lambda v: v <= lo_t, k // 2)):
            cand = [r for r in pool if cond(r["gap20_35"])]
            seen = {p["ev"] for p in pick}
            for j in rng.permutation(len(cand)):
                r = cand[j]
                if r["ev"] in seen:
                    continue
                seen.add(r["ev"])
                d = kit.load(r["cid"], r["tf"])
                pick.append({**r, "half": side, "pull_vs60": LC.extra(d, r["s"], r["i"])["pull_vs60"]})
                if sum(1 for p in pick if p["type"] == typ and p["half"] == side) == need:
                    break
    order = rng.permutation(len(pick))
    pick = [pick[j] for j in order]
    cards = []
    for r in pick:
        d = kit.load(r["cid"], r["tf"])
        when = datetime.fromtimestamp(int(d["T"][r["i"]]), timezone.utc).strftime("%Y-%m-%d %H:%M")
        r["key"] = f"{r['id']} {r['cid'].split(':')[1]} {r['tf']} {when}"
        chart = R37.candle_chart(d, r["i"], r["s"], r["key"], w=560, h=280, back=80)
        cards.append(f"<article class='card' data-key='{html.escape(r['key'])}'>{chart}<div class='btns'>"
                     "<button data-v='good'>Good<span class='zhi'>好</span></button>"
                     "<button data-v='doubtful'>Doubtful<span class='zhi'>存疑</span></button>"
                     "<button data-v='bad'>Bad<span class='zhi'>不好</span></button></div>"
                     "<input type='text' placeholder='why (optional) · 为什么（可不填）'></article>")
    page = (R38_PAGE.replace("__CARDS__", "".join(cards)).replace("__N__", str(len(pick)))
            .replace("__CSS__", R37.CSS + R38_CSS)
            .replace("__LEGEND__", "".join(f'<span><span class="sw" style="background:var(--ma{p})"></span>MA{p}</span>' for p in (5, 10, 20, 35, 60))))
    (HERE / "label_batch2.html").write_text(page, encoding="utf-8")
    keep = ("key", "id", "cid", "tf", "s", "type", "half", "gap20_35", "pull_vs60")
    (HERE / "batch2_set.json").write_text(json.dumps({"prediction": "good entries have the larger MA20-MA35 gap; holds if AUC >= 0.65",
                                                      "set": [{k: r[k] for k in keep} for r in pick]}, ensure_ascii=False, indent=1))
    for r in pick:
        print(r["key"], r["type"], r["half"], f"{r['gap20_35']:+.2f}")


R38_CSS = """
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(520px,100%),1fr));gap:12px}
.card{background:var(--surface);border:1px solid var(--rule);border-radius:10px;padding:10px;display:grid;gap:8px}
.btns{display:flex;gap:8px;flex-wrap:wrap}button,input,textarea{font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--rule);border-radius:6px;padding:6px 10px}
button{cursor:pointer}button[aria-pressed=true]{background:var(--accent);color:#fff;border-color:var(--accent)}
button[aria-pressed=true] .zhi{color:inherit}input{width:100%}textarea{width:100%;min-height:150px;font-family:var(--f-data);font-size:12px}
.sticky{position:sticky;top:env(safe-area-inset-top,0px);background:var(--paper);padding-block:8px;z-index:2}
"""

R38_PAGE = """<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1, viewport-fit=cover'>
<title>Entry Labels 2</title><style>__CSS__</style></head><body><div class='wrap'><header>
<h1>Batch 2 — your call<span class='zh'>第 2 批：好 / 存疑 / 不好</span></h1>
<p class='lede'>__N__ more entries you drew, all new moves (types A, B and C mixed, order shuffled). Each chart stops at the drawn bar; nothing after it,
no numbers. Mark each one, add a few words if you like, then press Copy and paste the text into the chat. Your marks stay in this browser.
<span class='zh'>__N__ 张你画过、但还没评过的入场（A/B/C 三类混在一起，顺序打乱）。图只画到你画的那根，不显示后面，也不标数字。
每张点一下，想写就写一句为什么，最后点“复制”，把文字贴回聊天。</span></p>
<div class='legend'>__LEGEND__<span>red = up K · green = down K<span class='zhi'>红涨绿跌</span></span></div></header>
<div class='cards'>__CARDS__</div>
<div class='sticky'><p class='lede'>Marked <b id='cnt'>0</b> / __N__<span class='zhi'>已标</span>
<button id='copy'>Copy<span class='zhi'>复制</span></button></p><textarea id='out' readonly></textarea></div></div>
<script>
const KEY='run38_batch2';let st={};try{st=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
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
</script></body></html>"""


if __name__ == "__main__":
    main()
