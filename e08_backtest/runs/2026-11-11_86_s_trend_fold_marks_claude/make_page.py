#!/usr/bin/env python3
"""Run 86 (Claude): let ZPJ show where a moving average "folds". Not a backtest.
ZPJ 2026-11-11: smooth = "a moving average should not have many folds; the rise that opens the gap should be continuous
and the pullback should be continuous"; a fold is seen over a stretch of at least two bars, not at one point.
Claude could not find a number that matches this (Run 85 kinks_probe.json), so this page shows a few charts he tagged
"not smooth" (and two he said fit, for contrast) and lets him mark stretches on a chosen line. Several marks per chart.
Inputs: knowledge/s_trend_eye_labels.jsonl. Outputs: folds.html, folds_key.json."""
from __future__ import annotations

import html
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HISTORY, N_BAD, N_GOOD = 50, 6, 2


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r81 = _load("r81", HERE.parent / "2026-11-11_81_bulge_impulse_entry_claude" / "run.py")
MA_COL = {3: "#6D7C95", 5: "#3699B5", 10: "var(--ma10)", 20: "#E52DB7", 35: "#FF5400", 60: "#2D871B"}
BAND_COL = {3: "#6D7C95", 5: "#3699B5", 10: "#bbbbbb", 20: "#E52DB7"}

rows = [json.loads(x) for x in (ROOT / "knowledge" / "s_trend_eye_labels.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
rows = [r for r in rows if r["pair"] == "5/10"]
bad = [r for r in rows if "弧度不连贯" in r["reasons"]]
bad.sort(key=lambda r: (-r["round"], r["tag"]))          # newest round first: the ones he saw last
good = [r for r in rows if r["verdict"] == "fit" and "弧度不连贯" not in r["reasons"]]
good.sort(key=lambda r: (-r["round"], r["tag"]))
items = bad[:N_BAD] + good[:N_GOOD]


def chart(r):
    P = r81.r56.prepare_series(r81.load_series(f"KQ.i@{r['symbol']}", r["tf"]))
    O, H, L, C, M = P["O"], P["H"], P["L"], P["C"], P["M"]
    e, side = r["idx"], r["side"]
    a = max(0, e - HISTORY)
    idx = list(range(a, e + 1))
    W, Hh, pad_l, pad_r, pad_t, pad_b = 900, 420, 10, 90, 10, 10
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
    s = [f'<svg viewBox="0 0 {W} {Hh}" role="img" aria-label="chart up to the entry bar" data-w="{W}" data-padl="{pad_l}" data-step="{step:.4f}" data-n="{len(idx)}" data-top="{pad_t}" data-h="{Hh - pad_t - pad_b}">'
         f'<rect width="{W}" height="{Hh}" class="bg"/><g class="bands"></g>']
    for i in idx:
        cls = "up" if C[i] >= O[i] else "dn"
        s.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{y(H[i]):.1f}" y2="{y(L[i]):.1f}" class="{cls}"/>')
        y0, y1 = y(max(O[i], C[i])), y(min(O[i], C[i]))
        s.append(f'<rect x="{x(i) - bw / 2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(1.0, y1 - y0):.1f}" class="{cls} body"/>')
    for p, col in MA_COL.items():
        pts = " ".join(f"{x(i):.1f},{y(M[p][i]):.1f}" for i in idx if M[p][i] is not None)
        if pts:
            s.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="{3.0 if p in (5, 10) else 1.3}" opacity="{1 if p in (5, 10) else 0.7}"/>')
    ex = x(e)
    s.append(f'<line x1="{ex + step:.1f}" x2="{ex + step:.1f}" y1="{pad_t}" y2="{Hh - pad_b}" class="cut"/>')
    s.append(f'<text x="{ex + step + 6:.1f}" y="{pad_t + 14}" class="lab">entry here</text><text x="{ex + step + 6:.1f}" y="{pad_t + 28}" class="lab">入场在这根</text>'
             f'<text x="{ex + step + 6:.1f}" y="{pad_t + 46}" class="lab big">{"long 多" if side == 1 else "short 空"}</text>')
    s.append("</svg>")
    return "".join(s)


cards, key = [], []
for r in items:
    tag = r["tag"]
    said = "you said: not smooth 你说：弧度不连贯" if "弧度不连贯" in r["reasons"] else "you said: fits 你说：符合"
    key.append({"tag": tag, "symbol": r["symbol"], "tf": r["tf"], "idx": r["idx"], "side": r["side"], "verdict": r["verdict"], "reasons": r["reasons"]})
    lines = "".join(f'<button type="button" class="ln" data-ln="{p}">MA{p}</button>' for p in (3, 5, 10, 20))
    cards.append(f'<figure><figcaption><b>{tag}</b> · {r["tf"]} · {"long 多" if r["side"] == 1 else "short 空"} · {said}</figcaption>' + chart(r)
                 + f'<div class="fb" data-tag="{tag}"><div><span class="q">1. which line folds? <small>哪条线有折</small></span>{lines}</div>'
                 '<div><span class="q">2. then click the start and the end of the fold on the chart <small>然后在图上点折的起点和终点（至少 2 根）</small></span>'
                 '<button type="button" class="undo">undo last <small>撤销上一个</small></button><span class="mks"></span></div>'
                 '<div class="list"></div><textarea rows="2" placeholder="note 备注（可不填）"></textarea></div></figure>')

page = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Where does the line fold</title><style>
:root{--bg:#fff;--fg:#1c1c1c;--mut:#666;--line:#ddd;--card:#fafafa;--up:#d0342c;--dn:#1a8f4a;--ma10:#111}
@media (prefers-color-scheme:dark){:root{--bg:#16171a;--fg:#e8e8e8;--mut:#9aa;--line:#333;--card:#1d1f23;--up:#ef5a52;--dn:#3fbf74;--ma10:#e6e6e6}}
body{margin:0;padding:20px;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
h1{font-size:20px;margin:0 0 4px}small{font-weight:400;color:var(--mut);font-size:.8em;margin-left:6px}
p{max-width:900px;margin:6px 0}p.zh{color:var(--mut);font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(620px,1fr));gap:16px;margin-top:14px}
figure{margin:0;border:1px solid var(--line);border-radius:8px;background:var(--card);padding:10px;overflow-x:auto}
figcaption{font-size:14px;margin-bottom:6px}svg{width:100%;height:auto;min-width:520px;display:block;cursor:crosshair}.bg{fill:var(--card)}
.up{stroke:var(--up);fill:var(--up)}.dn{stroke:var(--dn);fill:var(--dn)}.body{stroke-width:0}.cut{stroke:var(--mut);stroke-dasharray:4 3}
.lab{font-size:11px;fill:var(--mut)}.lab.big{font-size:14px;fill:var(--fg);font-weight:600}
.legend span{display:inline-block;margin-right:14px;font-size:12px}.legend i{display:inline-block;width:18px;height:3px;vertical-align:middle;margin-right:4px}
.fb{margin-top:8px;border-top:1px solid var(--line);padding-top:8px}.fb .q{font-size:13px;margin-right:8px}
.fb button{font:inherit;font-size:12px;border:1px solid var(--line);background:var(--bg);color:var(--fg);border-radius:6px;padding:4px 10px;margin:0 6px 6px 0;cursor:pointer}
.fb button.on{border-color:var(--fg);background:var(--fg);color:var(--bg)}.fb button.on small{color:inherit;opacity:.85}
.fb .mks{font-size:12px;color:var(--mut)}.fb .list{font-size:12px;color:var(--mut);margin:2px 0 6px}
.fb textarea{width:100%;box-sizing:border-box;font:inherit;font-size:13px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);padding:6px}
.bar{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 0;margin:-20px 0 14px;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.bar button{font:inherit;border:1px solid var(--fg);background:var(--fg);color:var(--bg);border-radius:6px;padding:6px 12px;cursor:pointer}
.bar button.ghost{background:var(--bg);color:var(--fg);border-color:var(--line)}.bar span{color:var(--mut);font-size:13px}
#out{width:100%;box-sizing:border-box;font:12px/1.5 ui-monospace,Menlo,monospace;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);padding:8px;margin:0 0 14px}
</style></head><body>
<div class="bar"><button type="button" id="copy">Copy all marks <small>复制全部标记</small></button><button type="button" id="save" class="ghost">Download as file <small>下载成文件</small></button>
<button type="button" id="clear" class="ghost">Clear all <small>清空</small></button><span id="count"></span><span id="msg"></span></div>
<textarea id="out" rows="6" readonly hidden></textarea>
<h1>Where does the line fold? <small>均线的"折"在哪</small></h1>
<p>""" + str(len(items)) + """ charts you have already seen: """ + str(len(bad[:N_BAD])) + """ you called not smooth and """ + str(len(good[:N_GOOD])) + """ you said fit. On each, choose a line, then click where a fold starts and where it ends (two bars or more). You can mark several folds on one chart. If a chart has none, leave it empty.</p>
<p class="zh">一共 """ + str(len(items)) + """ 张你看过的图：""" + str(len(bad[:N_BAD])) + """ 张你说弧度不连贯，""" + str(len(good[:N_GOOD])) + """ 张你说符合。每张图：先点是哪条线，再在图上点"折"的起点和终点（至少 2 根 K）。一张图可以标好几处。没有折的图就空着。标错了点"撤销上一个"。</p>
<p class="legend">""" + "".join(f'<span><i style="background:{c}"></i>MA{p}</span>' for p, c in MA_COL.items()) + """</p>
<div class="grid">""" + "".join(cards) + """</div>
<script>
(function(){
  var KEY='s_trend_fold_marks_v1', state={}, COL=""" + json.dumps({str(k): v for k, v in BAND_COL.items()}) + """;
  try{state=JSON.parse(localStorage.getItem(KEY)||'{}')||{};}catch(e){state={};}
  function persist(){try{localStorage.setItem(KEY,JSON.stringify(state));}catch(e){}}
  var NS='http://www.w3.org/2000/svg';
  var boxes=[].slice.call(document.querySelectorAll('.fb'));
  function get(t){var st=state[t]=state[t]||{}; st.marks=st.marks||[]; return st;}
  function has(st){return st&&((st.marks&&st.marks.length)||st.n);}
  function paint(box){
    var t=box.dataset.tag, st=get(t), svg=box.parentNode.querySelector('svg'), g=svg.querySelector('.bands');
    var n=+svg.dataset.n, step=+svg.dataset.step, padl=+svg.dataset.padl;
    while(g.firstChild) g.removeChild(g.firstChild);
    st.marks.forEach(function(m){
      var r=document.createElementNS(NS,'rect'); r.setAttribute('x',padl+(n-1+m.a)*step); r.setAttribute('width',(m.b-m.a+1)*step);
      r.setAttribute('y',svg.dataset.top); r.setAttribute('height',svg.dataset.h); r.setAttribute('fill',COL[m.ln]||'#f1c40f'); r.setAttribute('opacity','0.28'); g.appendChild(r);
    });
    [].forEach.call(box.querySelectorAll('.ln'),function(b){b.classList.toggle('on',String(box._ln||5)===b.dataset.ln);});
    box.querySelector('.list').textContent=st.marks.map(function(m){return 'MA'+m.ln+' '+m.a+'~'+m.b;}).join('   ');
    var ta=box.querySelector('textarea'); if(document.activeElement!==ta) ta.value=st.n||'';
  }
  function text(){
    var lines=['Fold marks / 均线的折'];
    boxes.forEach(function(box){
      var t=box.dataset.tag, st=get(t);
      lines.push([t,st.marks.length?st.marks.map(function(m){return 'MA'+m.ln+' '+m.a+'~'+m.b;}).join('; '):'（没标）',(st.n||'').replace(/\\s+/g,' ')||'-'].join(' | '));
    });
    return lines.join('\\n');
  }
  function refresh(){document.getElementById('count').textContent=boxes.filter(function(b){return has(state[b.dataset.tag]);}).length+' / '+boxes.length+' charts marked 已标的图';}
  boxes.forEach(function(box){
    var t=box.dataset.tag; box._ln=5; box._first=null;
    box.addEventListener('click',function(ev){
      var b=ev.target.closest('button'); if(!b) return;
      if(b.classList.contains('ln')){box._ln=+b.dataset.ln; box._first=null; box.querySelector('.mks').textContent='';}
      else if(b.classList.contains('undo')){get(t).marks.pop(); box._first=null; box.querySelector('.mks').textContent=''; persist();}
      paint(box); refresh();
    });
    box.parentNode.querySelector('svg').addEventListener('click',function(ev){
      var svg=ev.currentTarget, rc=svg.getBoundingClientRect(), n=+svg.dataset.n, step=+svg.dataset.step, padl=+svg.dataset.padl;
      var xs=(ev.clientX-rc.left)/rc.width*(+svg.dataset.w), k=Math.max(0,Math.min(n-1,Math.floor((xs-padl)/step))), off=k-(n-1);
      if(box._first===null){box._first=off; box.querySelector('.mks').textContent='start '+off+' — now click the end 再点终点'; return;}
      var a=Math.min(box._first,off), b2=Math.max(box._first,off); box._first=null; box.querySelector('.mks').textContent='';
      get(t).marks.push({ln:box._ln,a:a,b:b2}); persist(); paint(box); refresh();
    });
    box.querySelector('textarea').addEventListener('input',function(ev){get(t).n=ev.target.value; persist(); refresh();});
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
    var a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([text()],{type:'text/plain;charset=utf-8'})); a.download='s_trend_fold_marks.txt';
    document.body.appendChild(a); a.click(); a.remove(); msg.textContent='saved to Downloads 已存到下载文件夹，把文件路径告诉 Claude';
  });
  var armed=false;
  document.getElementById('clear').addEventListener('click',function(){
    if(!armed){armed=true; msg.textContent='click Clear again to confirm 再点一次清空确认'; setTimeout(function(){armed=false;},4000); return;}
    state={}; persist(); boxes.forEach(function(b){b._first=null; paint(b);}); refresh(); out.hidden=true; msg.textContent='cleared 已清空'; armed=false;
  });
  refresh();
})();
</script></body></html>"""
(HERE / "folds.html").write_text(page, encoding="utf-8")
(HERE / "folds_key.json").write_text(json.dumps({"items": key}, ensure_ascii=False, indent=1), encoding="utf-8")
print("charts", [k["tag"] for k in key])
