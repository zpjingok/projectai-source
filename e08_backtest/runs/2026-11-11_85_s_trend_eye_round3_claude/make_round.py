#!/usr/bin/env python3
"""Run 85 (Claude): S-trend eye, round 3, MA5/MA10 only. Same rule as round 2 (v2); new: ZPJ can mark on each chart where
the bulge is (two clicks) and say between which two lines it sits, because none of the numbers tried so far matches
what he calls a bulge. Not a backtest.
Shows ZPJ 40 machine-found entries as charts that STOP AT THE ENTRY BAR (nothing after it, no result, no symbol,
no date), so his "fits my eye / does not" is not coloured by how the trade ended. Half of the 40 pass the
conditions he described on 2026-11-11 ("ZPJ would take" in Run 82), half do not; the order is shuffled and the
page does not say which is which. Purpose: measure how well the current written rule matches his eye, and
collect his reasons for the next version of the rule.
Inputs: Run 82 features.csv (entries + the seven numbers). Outputs: round1.html, round1_key.json (the hidden part)."""
from __future__ import annotations

import csv
import html
import importlib.util
import json
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
RUNS = HERE.parent
ROUND, SEED, PER_SYMBOL = 3, 20261185, 3
TFS = ("15m", "30m", "60m", "120m", "240m")
HISTORY = 50   # MA5/MA10 shapes are short; 90 bars made them too small to see


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r81 = _load("r81", RUNS / "2026-11-11_81_bulge_impulse_entry_claude" / "run.py")
r56 = r81.r56
MA_COL = {3: "#6D7C95", 5: "#3699B5", 10: "var(--ma10)", 20: "#E52DB7", 35: "#FF5400", 60: "#2D871B"}

# ZPJ 2026-11-11: study one pair at a time -- MA5/MA10 first, then MA10/MA20, MA20/MA35, MA35/MA60.
# So this round only looks for the S trend on MA5 (fast) / MA10 (slow), whatever the other pairs are doing.
PAIR = (5, 10)
SHORTER, LONGER = 3, 20
r81.PAIRS = (PAIR,)
used = set()
for _f in ("2026-11-11_83_s_trend_eye_round1_claude/round1_key.json", "2026-11-11_84_s_trend_eye_round2_claude/round2_key.json"):
    used |= {(k["symbol"], k["tf"], k["idx"]) for k in json.loads((RUNS / _f).read_text(encoding="utf-8"))["items"]}
cache, rows = {}, []
for code in r81.COST:
    for tf in TFS:
        bb = r81.load_series(f"KQ.i@{code}", tf)
        if len(bb) < 400:
            continue
        P = r56.prepare_series(bb)
        cache[(code, tf)] = P
        M, A, C, O = P["M"], P["A"], P["C"], P["O"]
        pf, ps = PAIR
        for s in r81.new_signals(P, bb, r81.COST[code]["tick"]):
            i, side = s["entry_idx"], s["side"]
            if (code, tf, i) in used:
                continue
            v = lambda p, k: (side * (M[p][k] - M[p][k - 1]) / A[k]) if (k >= 1 and A[k] and M[p][k] is not None and M[p][k - 1] is not None) else 0.0
            k, age = i, 0
            while k >= 0 and M[pf][k] is not None and M[ps][k] is not None and side * (M[pf][k] - M[ps][k]) > 0:
                age += 1; k -= 1
            prev = C[max(0, i - 20):i]
            chase = side * (C[i] - O[i]) / A[i] >= 2.0 and bool(prev) and (C[i] > max(prev) if side == 1 else C[i] < min(prev))
            sp = [x for x in (v(pf, j) for j in range(i - 19, i + 1)) if x != 0]
            rows.append({"symbol": code, "tf": tf, "ts": s["entry_ts"], "idx": i, "side": side, "pair": f"{pf}/{ps}", "age": age / ps,
                         "K": "None" if s["K"] is None else s["K"], "vf": v(pf, i), "shorter_with": bool(v(SHORTER, i) > 0), "longer_with": bool(v(LONGER, i) > 0),
                         "chase": bool(chase), "flips": sum(1 for x, y in zip(sp, sp[1:]) if (x > 0) != (y > 0)), "peak_gap": s["peak_gap"], "gap_now": s["gap_now"], "n1": "None"})


def v1(r):
    """Rule version 1 (ZPJ's words of 2026-11-11): not run too long, slow line not slowed in the pullback, the next
    shorter and next longer MA both with the trade, not chasing a huge bar."""
    return r["age"] <= 0.90 and r["K"] != "None" and r["K"] >= 1 and r["shorter_with"] and r["longer_with"] and not r["chase"]


def v2(r):
    """Rule version 2 = version 1 plus three additions read off ZPJ's round-1 labels (10 liked, 9 disliked charts):
    fast line really turning (speed >= 0.10 ATR per bar), bulge not almost eaten (gap now >= 0.10 ATR),
    there was a bulge (peak gap before the pullback >= 0.5 ATR). This round is their first honest check."""
    return v1(r) and r["vf"] >= 0.10 and r["gap_now"] >= 0.10 and r["peak_gap"] >= 0.5


GROUPS = (("v2 放行", 24, v2), ("v1 放行但 v2 拒掉", 8, lambda r: v1(r) and not v2(r)))
pool = {g: sum(1 for r in rows if f(r)) for g, _, f in GROUPS}
rng = random.Random(SEED)
picked = []
for gname, gn, gfn in GROUPS:
    cand = [r for r in rows if gfn(r)]
    rng.shuffle(cand)
    cnt, out = {}, []
    for r in cand:
        if cnt.get(r["symbol"], 0) >= PER_SYMBOL:
            continue
        r["group"] = gname
        out.append(r); cnt[r["symbol"]] = cnt.get(r["symbol"], 0) + 1
        if len(out) == gn:
            break
    picked += out
rng.shuffle(picked)


def series(code, tf):
    return cache[(code, tf)]


def chart(r):
    P = series(r["symbol"], r["tf"])
    O, H, L, C, M = P["O"], P["H"], P["L"], P["C"], P["M"]
    e, side = int(float(r["idx"])), int(float(r["side"]))
    pair = tuple(int(x) for x in r["pair"].split("/"))   # the two lines the machine read as the S trend: drawn thick
    a = max(0, e - HISTORY)
    idx = list(range(a, e + 1))
    W, Hh, pad_l, pad_r, pad_t, pad_b = 780, 360, 10, 90, 10, 10
    lo = min(L[i] for i in idx); hi = max(H[i] for i in idx)
    for p in (20, 35, 60):
        vals = [M[p][i] for i in idx if M[p][i] is not None]
        if vals:
            lo, hi = min(lo, min(vals)), max(hi, max(vals))
    span = (hi - lo) or 1.0
    step = (W - pad_l - pad_r) / len(idx)
    x = lambda i: pad_l + (i - a + 0.5) * step
    y = lambda p: pad_t + (hi - p) * (Hh - pad_t - pad_b) / span
    bw = max(1.2, step * 0.62)
    s = [f'<svg viewBox="0 0 {W} {Hh}" role="img" aria-label="chart up to the entry bar" data-w="{W}" data-padl="{pad_l}" data-step="{step:.4f}" data-n="{len(idx)}">'
         f'<rect width="{W}" height="{Hh}" class="bg"/><rect class="band" x="0" y="{pad_t}" width="0" height="{Hh - pad_t - pad_b}"/>']
    for i in idx:
        cls = "up" if C[i] >= O[i] else "dn"
        s.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{y(H[i]):.1f}" y2="{y(L[i]):.1f}" class="{cls}"/>')
        y0, y1 = y(max(O[i], C[i])), y(min(O[i], C[i]))
        s.append(f'<rect x="{x(i) - bw / 2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(1.0, y1 - y0):.1f}" class="{cls} body"/>')
    for p, col in MA_COL.items():
        pts = " ".join(f"{x(i):.1f},{y(M[p][i]):.1f}" for i in idx if M[p][i] is not None)
        if pts:
            s.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="{3.0 if p in pair else 1.1}" opacity="{1 if p in pair else 0.6}"/>')
    ex = x(e)
    ty = y(L[e]) + 14 if side == 1 else y(H[e]) - 14
    tri = f"{ex - 6:.1f},{ty + 8:.1f} {ex + 6:.1f},{ty + 8:.1f} {ex:.1f},{ty - 4:.1f}" if side == 1 else f"{ex - 6:.1f},{ty - 8:.1f} {ex + 6:.1f},{ty - 8:.1f} {ex:.1f},{ty + 4:.1f}"
    s.append(f'<polygon points="{tri}" class="mark"/>')
    s.append(f'<line x1="{ex + step:.1f}" x2="{ex + step:.1f}" y1="{pad_t}" y2="{Hh - pad_b}" class="cut"/>')
    s.append(f'<text x="{ex + step + 6:.1f}" y="{pad_t + 14}" class="lab">entry here</text><text x="{ex + step + 6:.1f}" y="{pad_t + 28}" class="lab">入场在这根</text>'
             f'<text x="{ex + step + 6:.1f}" y="{pad_t + 46}" class="lab big">{"long 多" if side == 1 else "short 空"}</text>')
    s.append("</svg>")
    return "".join(s)


REASONS = (("old", "trend has run too long", "走了太久"), ("slowed", "slow line slowed in the pullback", "回调时慢线减缓"), ("flat", "fast line flat, did not turn", "快线走平没拐头"),
           ("shortma", "shorter MA pressing against", "短均线逆压"), ("bigma", "bigger MAs not helping", "大均线不配合"), ("chase", "chasing a huge bar", "追大 K"),
           ("jagged", "curve not smooth", "弧度不连贯"), ("early", "enter one bar earlier", "应早一根"), ("late", "enter one bar later", "应晚一根"),
           ("nobulge", "no bulge / gap too small", "没有鼓包"), ("other", "other", "其他"))


def feedback(tag):
    chips = "".join(f'<button type="button" class="chip" data-reason="{k}" data-zh="{html.escape(zh, quote=True)}">{en} <small>{zh}</small></button>' for k, en, zh in REASONS)
    return (f'<div class="fb" data-tag="{tag}"><div class="verdict">'
            '<button type="button" class="v" data-v="fit">fits my eye <small>符合</small></button>'
            '<button type="button" class="v" data-v="nofit">does not fit <small>不符合</small></button>'
            '<button type="button" class="v" data-v="unsure">not sure <small>不确定</small></button></div>'
            f'<div class="chips">{chips}</div>'
            '<div class="bulge"><span>where is the bulge? <small>鼓包在哪</small></span>'
            '<button type="button" class="bp" data-bp="5-10">MA5–MA10</button><button type="button" class="bp" data-bp="5-20">MA5–MA20</button>'
            '<button type="button" class="bp" data-bp="10-20">MA10–MA20</button><button type="button" class="bp" data-bp="other">other <small>其他</small></button>'
            '<button type="button" class="mk">mark it on the chart: click start, then end <small>在图上标出鼓包：先点起点，再点终点</small></button>'
            '<button type="button" class="mkc">clear mark <small>清除标记</small></button><span class="mks"></span></div>'
            '<textarea rows="2" placeholder="note 备注（可不填）"></textarea></div>')


key, cards = [], []
for k, r in enumerate(picked, 1):
    tag = f"R{ROUND}-{k:02d}"
    key.append({"tag": tag, "symbol": r["symbol"], "tf": r["tf"], "ts": int(float(r["ts"])), "idx": int(float(r["idx"])), "side": int(float(r["side"])), "pair": r["pair"],
                "rule_says": r["group"], "peak_gap": r["peak_gap"], "gap_now": r["gap_now"], "age": float(r["age"]), "K": None if r["K"] in ("", "None") else float(r["K"]), "vf": float(r["vf"]),
                "shorter_with": r["shorter_with"], "longer_with": r["longer_with"], "chase": r["chase"], "flips": int(float(r["flips"])),
                "hidden_net_R_chandelier": None if r["n1"] in ("", "None") else float(r["n1"])})
    pf, ps = r["pair"].split("/")
    cards.append(f'<figure><figcaption><b>{tag}</b> · {r["tf"]} · {"long 多" if int(float(r["side"])) == 1 else "short 空"}'
                 f' · machine reads the S trend on <b>MA{pf}</b> (fast) and <b>MA{ps}</b> (slow) <small>机器认的是 快线 MA{pf} / 慢线 MA{ps}，图上加粗的两条</small></figcaption>' + chart(r) + feedback(tag) + '</figure>')

page = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>S-trend eye — round """ + str(ROUND) + """</title><style>
:root{--bg:#fff;--fg:#1c1c1c;--mut:#666;--line:#ddd;--card:#fafafa;--up:#d0342c;--dn:#1a8f4a;--ma10:#111}
@media (prefers-color-scheme:dark){:root{--bg:#16171a;--fg:#e8e8e8;--mut:#9aa;--line:#333;--card:#1d1f23;--up:#ef5a52;--dn:#3fbf74;--ma10:#e6e6e6}}
body{margin:0;padding:20px;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
h1{font-size:20px;margin:0 0 4px}small{font-weight:400;color:var(--mut);font-size:.8em;margin-left:6px}
p{max-width:900px;margin:6px 0}p.zh{color:var(--mut);font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(520px,1fr));gap:16px;margin-top:14px}
figure{margin:0;border:1px solid var(--line);border-radius:8px;background:var(--card);padding:10px;overflow-x:auto}figure.done{border-color:var(--fg)}
figcaption{font-size:14px;margin-bottom:6px}svg{width:100%;height:auto;min-width:460px;display:block}.bg{fill:var(--card)}
.up{stroke:var(--up);fill:var(--up)}.dn{stroke:var(--dn);fill:var(--dn)}.body{stroke-width:0}.mark{fill:var(--fg)}.cut{stroke:var(--mut);stroke-dasharray:4 3}
.band{fill:#f1c40f;opacity:.22}svg.marking{cursor:crosshair}.bulge{margin:2px 0 6px}.bulge span{font-size:12px;color:var(--mut);margin-right:8px}
.lab{font-size:11px;fill:var(--mut)}.lab.big{font-size:14px;fill:var(--fg);font-weight:600}
.legend span{display:inline-block;margin-right:14px;font-size:12px}.legend i{display:inline-block;width:18px;height:3px;vertical-align:middle;margin-right:4px}
.fb{margin-top:8px;border-top:1px solid var(--line);padding-top:8px}
.fb button{font:inherit;font-size:12px;border:1px solid var(--line);background:var(--bg);color:var(--fg);border-radius:6px;padding:4px 8px;margin:0 6px 6px 0;cursor:pointer}
.fb button.on{border-color:var(--fg);background:var(--fg);color:var(--bg)}.fb button.on small{color:inherit;opacity:.85}
.fb button.v[data-v=nofit].on{background:#c0392b;border-color:#c0392b;color:#fff}.fb button.v[data-v=fit].on{background:#1e8449;border-color:#1e8449;color:#fff}
.fb textarea{width:100%;box-sizing:border-box;font:inherit;font-size:13px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);padding:6px}
.bar{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 0;margin:-20px 0 14px;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.bar button{font:inherit;border:1px solid var(--fg);background:var(--fg);color:var(--bg);border-radius:6px;padding:6px 12px;cursor:pointer}
.bar button.ghost{background:var(--bg);color:var(--fg);border-color:var(--line)}.bar span{color:var(--mut);font-size:13px}
#out{width:100%;box-sizing:border-box;font:12px/1.5 ui-monospace,Menlo,monospace;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);padding:8px;margin:0 0 14px}
</style></head><body>
<div class="bar"><button type="button" id="copy">Copy all notes <small>复制全部备注</small></button><button type="button" id="save" class="ghost">Download as file <small>下载成文件</small></button>
<button type="button" id="clear" class="ghost">Clear all <small>清空</small></button><span id="count"></span><span id="msg"></span></div>
<textarea id="out" rows="6" readonly hidden></textarea>
<h1>S-trend eye — round """ + str(ROUND) + """ · MA5 / MA10 only <small>只看 MA5 / MA10 · S trend 眼光 · 第 """ + str(ROUND) + """ 轮</small></h1>
<p><b>New this round:</b> on charts that fit, say between which two lines the bulge sits and mark it on the chart (click its start, then its end; a yellow band appears).</p>
<p>Each chart stops at the bar where the machine would enter. Nothing after it is shown, and there is no symbol, date or result. The caption names the two lines the machine read as the S trend (drawn thick). For each one: does the picture of those two lines fit what you call an S trend? Pick a reason if it does not.</p>
<p class="zh"><b>这一轮多一件事</b>：觉得符合的图，请点一下鼓包在哪两条线之间，再点"在图上标出鼓包"，然后在图上点两下（起点、终点），会出现一条黄色的带子。不符合的图不用标。</p>
<p class="zh">每张图只画到机器想入场的那一根，后面不画，也不写品种、日期和结果。标题里写了机器认的是哪两条均线（图上加粗）。只回答一件事：这两条线的动态，符不符合你说的 S trend？如果你觉得该看另外两条线，在备注里写一下。不符合的点一个原因。红涨绿跌。一共 """ + str(len(picked)) + """ 张，可以分几次看，备注存在浏览器里。</p>
<p class="legend">""" + "".join(f'<span><i style="background:{c}"></i>MA{p}</span>' for p, c in MA_COL.items()) + """</p>
<div class="grid">""" + "".join(cards) + """</div>
<script>
(function(){
  var KEY='s_trend_eye_round""" + str(ROUND) + """_ma5_ma10_v1', state={};
  try{state=JSON.parse(localStorage.getItem(KEY)||'{}')||{};}catch(e){state={};}
  function persist(){try{localStorage.setItem(KEY,JSON.stringify(state));}catch(e){}}
  var VZH={fit:'符合',nofit:'不符合',unsure:'不确定'};
  var boxes=[].slice.call(document.querySelectorAll('.fb'));
  function has(st){return st&&(st.v||(st.r&&st.r.length)||st.n||st.bp||st.band);}
  function paint(box){
    var t=box.dataset.tag, st=state[t]||{};
    [].forEach.call(box.querySelectorAll('.v'),function(b){b.classList.toggle('on',st.v===b.dataset.v);});
    [].forEach.call(box.querySelectorAll('.chip'),function(b){b.classList.toggle('on',(st.r||[]).indexOf(b.dataset.reason)>=0);});
    [].forEach.call(box.querySelectorAll('.bp'),function(b){b.classList.toggle('on',st.bp===b.dataset.bp);});
    var svg=box.parentNode.querySelector('svg'), band=svg.querySelector('.band'), n=+svg.dataset.n, step=+svg.dataset.step, padl=+svg.dataset.padl;
    if(st.band){var lo=Math.min(st.band[0],st.band[1]), hi=Math.max(st.band[0],st.band[1]); band.setAttribute('x',padl+(n-1+lo)*step); band.setAttribute('width',(hi-lo+1)*step);}
    else band.setAttribute('width',0);
    box.querySelector('.mks').textContent=st.band?('marked 已标: '+Math.min(st.band[0],st.band[1])+' ~ '+Math.max(st.band[0],st.band[1])):'';
    var ta=box.querySelector('textarea'); if(document.activeElement!==ta) ta.value=st.n||'';
    box.parentNode.classList.toggle('done',!!has(st));
  }
  function text(){
    var lines=['S-trend eye round """ + str(ROUND) + """ / S trend 眼光第 """ + str(ROUND) + """ 轮'];
    boxes.forEach(function(box){
      var t=box.dataset.tag, st=state[t]; if(!has(st)) return;
      var rs=(st.r||[]).map(function(k){var b=box.querySelector('.chip[data-reason="'+k+'"]');return b?b.dataset.zh:k;});
      var bd=st.band?(Math.min(st.band[0],st.band[1])+'~'+Math.max(st.band[0],st.band[1])):'-';
      lines.push([t,st.v?VZH[st.v]:'（没选）',rs.join('、')||'-','鼓包线对 '+(st.bp||'-'),'鼓包范围 '+bd,(st.n||'').replace(/\\s+/g,' ')||'-'].join(' | '));
    });
    return lines.join('\\n');
  }
  function refresh(){document.getElementById('count').textContent=boxes.filter(function(b){return has(state[b.dataset.tag]);}).length+' / '+boxes.length+' marked 已备注';}
  boxes.forEach(function(box){
    var t=box.dataset.tag;
    box.addEventListener('click',function(ev){
      var b=ev.target.closest('button'); if(!b) return;
      var st=state[t]=state[t]||{};
      if(b.classList.contains('v')) st.v=(st.v===b.dataset.v)?null:b.dataset.v;
      else if(b.classList.contains('chip')){st.r=st.r||[];var i=st.r.indexOf(b.dataset.reason);if(i>=0)st.r.splice(i,1);else st.r.push(b.dataset.reason);}
      else if(b.classList.contains('bp')) st.bp=(st.bp===b.dataset.bp)?null:b.dataset.bp;
      else if(b.classList.contains('mk')){box._first=null; box._marking=true; box.parentNode.querySelector('svg').classList.add('marking'); box.querySelector('.mks').textContent='click the start bar 点起点'; return;}
      else if(b.classList.contains('mkc')){st.band=null; box._marking=false; box.parentNode.querySelector('svg').classList.remove('marking');}
      persist(); paint(box); refresh();
    });
    box.parentNode.querySelector('svg').addEventListener('click',function(ev){
      if(!box._marking) return;
      var svg=ev.currentTarget, rc=svg.getBoundingClientRect(), n=+svg.dataset.n, step=+svg.dataset.step, padl=+svg.dataset.padl;
      var xs=(ev.clientX-rc.left)/rc.width*(+svg.dataset.w), k=Math.max(0,Math.min(n-1,Math.floor((xs-padl)/step))), off=k-(n-1);
      if(box._first===null||box._first===undefined){box._first=off; box.querySelector('.mks').textContent='now click the end bar 再点终点'; return;}
      (state[t]=state[t]||{}).band=[box._first,off]; box._first=null; box._marking=false; svg.classList.remove('marking');
      persist(); paint(box); refresh();
    });
    box.querySelector('textarea').addEventListener('input',function(ev){(state[t]=state[t]||{}).n=ev.target.value; persist(); box.parentNode.classList.add('done'); refresh();});
    paint(box);
  });
  var out=document.getElementById('out'), msg=document.getElementById('msg');
  document.getElementById('copy').addEventListener('click',function(){
    out.hidden=false; out.value=text(); out.focus(); out.select();
    var ok=false; try{ok=document.execCommand('copy');}catch(e){}
    var good='copied 已复制，粘贴给 Claude', bad='select the box below and copy 请手动复制下面的文字';
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(out.value).then(function(){msg.textContent=good;},function(){msg.textContent=ok?good:bad;});}
    else msg.textContent=ok?good:bad;
  });
  document.getElementById('save').addEventListener('click',function(){
    var a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([text()],{type:'text/plain;charset=utf-8'})); a.download='s_trend_eye_round""" + str(ROUND) + """_notes.txt';
    document.body.appendChild(a); a.click(); a.remove(); msg.textContent='saved to Downloads 已存到下载文件夹，把文件路径告诉 Claude';
  });
  var armed=false;
  document.getElementById('clear').addEventListener('click',function(){
    if(!armed){armed=true; msg.textContent='click Clear again to confirm 再点一次清空确认'; setTimeout(function(){armed=false;},4000); return;}
    state={}; persist(); boxes.forEach(paint); refresh(); out.hidden=true; msg.textContent='cleared 已清空'; armed=false;
  });
  refresh();
})();
</script></body></html>"""
(HERE / f"round{ROUND}.html").write_text(page, encoding="utf-8")
(HERE / f"round{ROUND}_key.json").write_text(json.dumps({"round": ROUND, "seed": SEED, "tfs": TFS, "note": "hidden from ZPJ until he has rated the round; MA5/MA10 only", "pool": pool, "items": key}, ensure_ascii=False, indent=1), encoding="utf-8")
from collections import Counter
print("pool", pool, "candidates", len(rows)); print("round", ROUND, "charts", len(key), Counter(k["rule_says"] for k in key), Counter(k["tf"] for k in key), Counter(k["pair"] for k in key))
