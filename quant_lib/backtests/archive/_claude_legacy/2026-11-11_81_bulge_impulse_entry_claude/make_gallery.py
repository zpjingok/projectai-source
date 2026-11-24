#!/usr/bin/env python3
"""Run 81 (Claude): one offline HTML page with small charts of 30 trades of the new entry (N), for ZPJ to look at
and say which ones he would not have taken and why. Reads trades.csv; writes gallery.html and gallery_picks.json.
Picks (15m-120m only, at most 2 per symbol in each group, fixed rule, no hand picking):
  A. 10 stopped-out trades with the largest bulge (peak gap) before the pullback
  B. 10 stopped-out trades with the largest impulse bar (body / ATR)
  C. 10 best trades under the chandelier exit"""
from __future__ import annotations

import csv
import datetime as dt
import html
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r81 = _load("r81", HERE / "run.py")
r56 = r81.r56
TFS = ("15m", "30m", "60m", "120m")
MA_COL = {3: "#6D7C95", 5: "#3699B5", 10: "var(--ma10)", 20: "#E52DB7", 35: "#FF5400"}
fmt = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")

rows = []
for r in csv.DictReader((HERE / "trades.csv").open(encoding="utf-8")):
    if r["src"] != "N" or r["tf"] not in TFS or r["E1"] in ("", "None") or r["E3"] in ("", "None"):
        continue
    for k in ("E1", "E3", "c1", "body", "peak_gap", "risk", "entry_p", "stop_atr"):
        r[k] = float(r[k])
    for k in ("idx", "side", "ts", "E1_bars", "E3_bars"):
        r[k] = int(float(r[k]))
    rows.append(r)


def pick(cands, key, n=10, per_symbol=2):
    out, cnt = [], {}
    for r in sorted(cands, key=key, reverse=True):
        if cnt.get(r["symbol"], 0) >= per_symbol or any(r is x for x in out):
            continue
        out.append(r); cnt[r["symbol"]] = cnt.get(r["symbol"], 0) + 1
        if len(out) == n:
            break
    return out


stopped = [r for r in rows if r["E1"] <= -0.95 and r["E3"] <= -0.95]
A = pick(stopped, lambda r: r["peak_gap"])
B = pick([r for r in stopped if all(r is not x for x in A)], lambda r: abs(r["body"]))
C = pick(rows, lambda r: r["E3"])
GROUPS = (("A", "Biggest bulge, then stopped out", "鼓包最大，结果止损", A),
          ("B", "Biggest impulse bar, then stopped out", "影响力 K 最大，结果止损", B),
          ("C", "Best trades with the chandelier exit", "吊灯出场赚得最多的", C))

cache = {}


def series(code, tf):
    if (code, tf) not in cache:
        bb = r81.load_series(f"KQ.i@{code}", tf)
        cache[(code, tf)] = (bb, r56.prepare_series(bb))
    return cache[(code, tf)]


def chart(r):
    bb, P = series(r["symbol"], r["tf"])
    O, H, L, C, M, n = P["O"], P["H"], P["L"], P["C"], P["M"], P["n"]
    e, side = r["idx"], r["side"]
    last_exit = e + max(r["E1_bars"], r["E3_bars"])
    a, b = max(0, e - 45), min(n - 1, max(e + 40, last_exit + 10))
    b = min(b, a + 150)
    W, Hh, pad_l, pad_r, pad_t, pad_b = 620, 280, 8, 56, 8, 18
    idx = list(range(a, b + 1))
    lo = min(L[i] for i in idx); hi = max(H[i] for i in idx)
    sl = r["entry_p"] - side * r["risk"]
    lo, hi = min(lo, sl), max(hi, sl)
    span = (hi - lo) or 1.0
    x = lambda i: pad_l + (i - a + 0.5) * (W - pad_l - pad_r) / len(idx)
    y = lambda p: pad_t + (hi - p) * (Hh - pad_t - pad_b) / span
    bw = max(1.0, (W - pad_l - pad_r) / len(idx) * 0.62)
    s = [f'<svg viewBox="0 0 {W} {Hh}" role="img" aria-label="chart {html.escape(r["symbol"])} {r["tf"]}">',
         f'<rect x="0" y="0" width="{W}" height="{Hh}" class="bg"/>']
    for i in idx:
        up = C[i] >= O[i]
        cls = "up" if up else "dn"
        s.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{y(H[i]):.1f}" y2="{y(L[i]):.1f}" class="{cls}"/>')
        y0, y1 = y(max(O[i], C[i])), y(min(O[i], C[i]))
        s.append(f'<rect x="{x(i) - bw / 2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(1.0, y1 - y0):.1f}" class="{cls} body"/>')
    for p, col in MA_COL.items():
        pts = " ".join(f"{x(i):.1f},{y(M[p][i]):.1f}" for i in idx if M[p][i] is not None and lo <= M[p][i] <= hi)
        if pts:
            s.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="1.4"/>')
    s.append(f'<line x1="{x(e):.1f}" x2="{W - pad_r}" y1="{y(sl):.1f}" y2="{y(sl):.1f}" class="stop"/>')
    s.append(f'<text x="{W - pad_r + 3}" y="{y(sl) + 4:.1f}" class="lab">stop 止损</text>')
    s.append(f'<line x1="{x(e):.1f}" x2="{x(e):.1f}" y1="{pad_t}" y2="{Hh - pad_b}" class="entry"/>')
    s.append(f'<text x="{x(e) + 3:.1f}" y="{pad_t + 10}" class="lab">entry 入场 {"long 多" if side == 1 else "short 空"}</text>')
    for k, name, cls in (("E1_bars", "MA3×MA5", "x1"), ("E3_bars", "chandelier 吊灯", "x3")):
        i = e + r[k]
        if a <= i <= b:
            s.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{pad_t + (14 if cls == "x3" else 26)}" y2="{Hh - pad_b}" class="{cls}"/>')
            s.append(f'<text x="{x(i) + 3:.1f}" y="{pad_t + (24 if cls == "x3" else 36)}" class="lab {cls}t">{name}</text>')
    s.append(f'<text x="{W - pad_r + 3}" y="{pad_t + 10}" class="lab">{hi:g}</text><text x="{W - pad_r + 3}" y="{Hh - pad_b}" class="lab">{lo:g}</text>')
    s.append(f'<text x="{pad_l}" y="{Hh - 4}" class="lab">{fmt(bb[a]["time"])}</text><text x="{W - pad_r - 96}" y="{Hh - 4}" class="lab">{fmt(bb[b]["time"])}</text>')
    s.append("</svg>")
    return "".join(s)


REASONS = (("late", "too late / end of trend", "位置太晚 / 趋势末端"), ("tangle", "MAs tangled", "均线缠绕"), ("nobg", "no trend behind it", "背景趋势不足"),
           ("deep", "pullback too deep", "回调太深"), ("short", "pullback too short", "回调太短"), ("badk", "entry bar not good", "入场 K 不好"),
           ("stop", "stop too tight", "止损太近"), ("other", "other", "其他"))


def feedback(tag, r):
    info = html.escape(f'{r["symbol"]} {r["tf"]} {fmt(r["ts"])} {"long" if r["side"] == 1 else "short"}', quote=True)
    chips = "".join(f'<button type="button" class="chip" data-reason="{k}" data-zh="{html.escape(zh, quote=True)}">{en} <small>{zh}</small></button>' for k, en, zh in REASONS)
    return (f'<div class="fb" data-tag="{tag}" data-info="{info}"><div class="verdict">'
            '<button type="button" class="v" data-v="take">I would take it <small>我会做</small></button>'
            '<button type="button" class="v" data-v="skip">I would NOT take it <small>我不会做</small></button>'
            '<button type="button" class="v" data-v="unsure">not sure <small>不确定</small></button></div>'
            f'<div class="chips">{chips}</div>'
            '<textarea rows="2" placeholder="note 备注（可不填）"></textarea></div>')


picks, cards = [], []
for g, en, zh, items in GROUPS:
    cards.append(f'<h2>{g}. {en} <small>{zh}</small></h2><div class="grid">')
    for k, r in enumerate(items, 1):
        tag = f"{g}{k}"
        picks.append({"tag": tag, "symbol": r["symbol"], "tf": r["tf"], "entry_time": fmt(r["ts"]), "side": r["side"], "pair": r["pair"], "trigger": r["trig"],
                      "body_atr": round(r["body"], 2), "peak_gap_atr": round(r["peak_gap"], 2), "stop_atr": round(r["stop_atr"], 2),
                      "E1_gross_R": round(r["E1"], 2), "E3_gross_R": round(r["E3"], 2), "cost_R_1tick": round(r["c1"], 3)})
        cards.append('<figure><figcaption><b>' + tag + f'</b> · {html.escape(r["symbol"])} · {r["tf"]} · {fmt(r["ts"])} · {"long 多" if r["side"] == 1 else "short 空"}'
                     f'<span>pair 均线对 MA{html.escape(r["pair"])} · trigger 触发 {"big body 大实体" if r["trig"] == "body" else "long wick 长影线"} ({r["body"]:+.2f} ATR)'
                     f' · bulge 鼓包 {r["peak_gap"]:.2f} ATR · stop 止损 {r["stop_atr"]:.2f} ATR</span>'
                     f'<span>result 结果: MA3×MA5 {r["E1"]:+.2f}R ({r["E1_bars"]} bars 根) · chandelier 吊灯 {r["E3"]:+.2f}R ({r["E3_bars"]} bars 根) · cost 成本 {r["c1"]:.2f}R</span>'
                     '</figcaption>' + chart(r) + feedback(tag, r) + '</figure>')
    cards.append("</div>")

page = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Run 81 trade gallery</title><style>
:root{--bg:#fff;--fg:#1c1c1c;--mut:#666;--line:#ddd;--card:#fafafa;--up:#d0342c;--dn:#1a8f4a;--ma10:#111}
@media (prefers-color-scheme:dark){:root{--bg:#16171a;--fg:#e8e8e8;--mut:#9aa;--line:#333;--card:#1d1f23;--up:#ef5a52;--dn:#3fbf74;--ma10:#e6e6e6}}
body{margin:0;padding:20px;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 10px}small{font-weight:400;color:var(--mut);font-size:.8em;margin-left:8px}
p{max-width:900px;margin:6px 0;color:var(--fg)}p.zh{color:var(--mut);font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:14px}
figure{margin:0;border:1px solid var(--line);border-radius:8px;background:var(--card);padding:10px;overflow-x:auto}
figcaption{font-size:13px;margin-bottom:6px}figcaption span{display:block;color:var(--mut);font-size:12px}
svg{width:100%;height:auto;min-width:380px;display:block}.bg{fill:var(--card)}
.up{stroke:var(--up);fill:var(--up)}.dn{stroke:var(--dn);fill:var(--dn)}.body{stroke-width:0}
.stop{stroke:var(--mut);stroke-dasharray:4 3}.entry{stroke:var(--fg);stroke-width:1.2}.x1{stroke:#3699B5;stroke-dasharray:2 2}.x3{stroke:#FF5400;stroke-dasharray:2 2}
.lab{font-size:9px;fill:var(--mut)}.x1t{fill:#3699B5}.x3t{fill:#FF5400}
.legend span{display:inline-block;margin-right:14px;font-size:12px}.legend i{display:inline-block;width:18px;height:3px;vertical-align:middle;margin-right:4px}
.fb{margin-top:8px;border-top:1px solid var(--line);padding-top:8px}
.fb button{font:inherit;font-size:12px;border:1px solid var(--line);background:var(--bg);color:var(--fg);border-radius:6px;padding:4px 8px;margin:0 6px 6px 0;cursor:pointer}
.fb button small{margin-left:4px}.fb button.on{border-color:var(--fg);background:var(--fg);color:var(--bg)}.fb button.on small{color:var(--bg)}
.fb button.v[data-v=skip].on{background:#c0392b;border-color:#c0392b;color:#fff}.fb button.v[data-v=take].on{background:#1e8449;border-color:#1e8449;color:#fff}
.fb button.on small{color:inherit;opacity:.85}
.fb textarea{width:100%;box-sizing:border-box;font:inherit;font-size:13px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);padding:6px}
figure.done{border-color:var(--fg)}
.bar{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 0;margin:-20px 0 14px;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.bar button{font:inherit;border:1px solid var(--fg);background:var(--fg);color:var(--bg);border-radius:6px;padding:6px 12px;cursor:pointer}
.bar button.ghost{background:var(--bg);color:var(--fg);border-color:var(--line)}.bar span{color:var(--mut);font-size:13px}
#out{width:100%;box-sizing:border-box;font:12px/1.5 ui-monospace,Menlo,monospace;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);padding:8px;margin:0 0 14px}
</style></head><body>
<div class="bar"><button type="button" id="copy">Copy all notes <small>复制全部备注</small></button><button type="button" id="save" class="ghost">Download as file <small>下载成文件</small></button>
<button type="button" id="clear" class="ghost">Clear all <small>清空</small></button><span id="count"></span><span id="msg"></span></div>
<textarea id="out" rows="6" readonly hidden></textarea>
<h1>Run 81 — 30 trades of the "bulge + impulse bar" entry <small>鼓包 + 影响力 K 入场的 30 笔交易</small></h1>
<p>Each chart shows the bars around one machine-found entry. Red candle = up, green = down (Chinese convention). Tell Claude the tag (A1, B7 …) of any trade you would <b>not</b> have taken, and why.</p>
<p class="zh">每张图是机器找到的一笔入场前后的 K 线。红涨绿跌。看到你<b>不会做</b>的，把编号（A1、B7……）和原因告诉 Claude。挑选规则是固定的，没有人工挑：只取 15m~120m，每组每个品种最多 2 笔。数据是加权指数、天勤原生切法。</p>
<p class="legend">""" + "".join(f'<span><i style="background:{c}"></i>MA{p}</span>' for p, c in MA_COL.items()) + """</p>
""" + "".join(cards) + """
<script>
(function(){
  var KEY='run81_gallery_notes_v1', state={};
  try{state=JSON.parse(localStorage.getItem(KEY)||'{}')||{};}catch(e){state={};}
  function persist(){try{localStorage.setItem(KEY,JSON.stringify(state));}catch(e){}}
  var VZH={take:'会做',skip:'不会做',unsure:'不确定'};
  var boxes=[].slice.call(document.querySelectorAll('.fb'));
  function paint(box){
    var t=box.dataset.tag, st=state[t]||{};
    [].forEach.call(box.querySelectorAll('.v'),function(b){b.classList.toggle('on',st.v===b.dataset.v);});
    [].forEach.call(box.querySelectorAll('.chip'),function(b){b.classList.toggle('on',(st.r||[]).indexOf(b.dataset.reason)>=0);});
    var ta=box.querySelector('textarea'); if(document.activeElement!==ta) ta.value=st.n||'';
    box.parentNode.classList.toggle('done',!!(st.v||(st.r&&st.r.length)||st.n));
  }
  function text(){
    var lines=['Run 81 gallery notes / 看图备注'];
    boxes.forEach(function(box){
      var t=box.dataset.tag, st=state[t]; if(!st||!(st.v||(st.r&&st.r.length)||st.n)) return;
      var rs=(st.r||[]).map(function(k){var b=box.querySelector('.chip[data-reason="'+k+'"]');return b?b.dataset.zh:k;});
      lines.push([t,box.dataset.info,st.v?VZH[st.v]:'（没选）',rs.join('、')||'-',(st.n||'').replace(/\\s+/g,' ')||'-'].join(' | '));
    });
    return lines.join('\\n');
  }
  function refresh(){
    var n=boxes.filter(function(b){var st=state[b.dataset.tag];return st&&(st.v||(st.r&&st.r.length)||st.n);}).length;
    document.getElementById('count').textContent=n+' / '+boxes.length+' marked 已备注';
  }
  boxes.forEach(function(box){
    var t=box.dataset.tag;
    box.addEventListener('click',function(ev){
      var b=ev.target.closest('button'); if(!b) return;
      var st=state[t]=state[t]||{};
      if(b.classList.contains('v')) st.v=(st.v===b.dataset.v)?null:b.dataset.v;
      else if(b.classList.contains('chip')){st.r=st.r||[];var i=st.r.indexOf(b.dataset.reason);if(i>=0)st.r.splice(i,1);else st.r.push(b.dataset.reason);}
      persist(); paint(box); refresh();
    });
    box.querySelector('textarea').addEventListener('input',function(ev){(state[t]=state[t]||{}).n=ev.target.value; persist(); box.parentNode.classList.add('done'); refresh();});
    paint(box);
  });
  var out=document.getElementById('out'), msg=document.getElementById('msg');
  document.getElementById('copy').addEventListener('click',function(){
    out.hidden=false; out.value=text(); out.focus(); out.select();
    var ok=false; try{ok=document.execCommand('copy');}catch(e){}
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(out.value).then(function(){msg.textContent='copied 已复制，粘贴给 Claude';},function(){msg.textContent=ok?'copied 已复制，粘贴给 Claude':'select the box below and copy 请手动复制下面的文字';});}
    else msg.textContent=ok?'copied 已复制，粘贴给 Claude':'select the box below and copy 请手动复制下面的文字';
  });
  document.getElementById('save').addEventListener('click',function(){
    var a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([text()],{type:'text/plain;charset=utf-8'})); a.download='run81_gallery_notes.txt';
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
(HERE / "gallery.html").write_text(page, encoding="utf-8")
(HERE / "gallery_picks.json").write_text(json.dumps(picks, ensure_ascii=False, indent=1), encoding="utf-8")
print("gallery:", len(picks), "trades;", {g: len(i) for g, _, _, i in GROUPS})
for p in picks[:3] + picks[10:12] + picks[20:22]:
    print(p)
