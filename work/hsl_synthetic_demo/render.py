"""Render only the synthetic test results. Local, offline, and dependency free."""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parent
result = json.loads((root/'result.json').read_text())
raw = (root/'model.json').read_bytes()
assert hashlib.sha256(raw).hexdigest() == result['model_sha256']
model = json.loads(raw)
assert result['scope'] == model['scope'] == 'SYNTHETIC_ONLY'
groups = {g['family']:g for g in model['families']}
queries = result['predictions']
bg = result['background']
absorbed = [b for b in bg if b['training_group']]
n = model['train_size']
z = result['accepted']


def plot(row, family):
    lines = [[p-points[0] for p in points] for points in (result['medoid_curves'][family],row['curve'])]
    lo = min(map(min,lines))
    hi = max(map(max,lines))
    def y(p):
        return 157 - 142*(p-lo)/max(hi-lo,1e-10)
    svg = ['<svg viewBox="0 0 600 188" role="img" aria-label="模拟收盘轨迹与训练代表对照">']
    for x in (8,154,300,446,592):
        svg.append(f'<path d="M{x} 12V164" stroke="#e2e9ed"/>')
    svg.append(f'<path d="M8 {y(0):.2f}H592" stroke="#a6b4be" stroke-dasharray="3 4"/>')
    for values, color, dash in zip(lines,('#bc5a12','#006b75'),('7 4','none')):
        points=' '.join(f'{8+584*i/(len(values)-1):.1f},{y(v):.2f}' for i,v in enumerate(values))
        svg.append(f'<polyline points="{points}" stroke="{color}" fill="none" stroke-width="2.6" stroke-dasharray="{dash}"/>')
    svg.append('<g fill="#526774" font-size="13"><text x="8" y="183">起点</text><text x="592" y="183" text-anchor="end">判定棒</text></g></svg>')
    return ''.join(svg)


def panel(row, background=False):
    if not row['comparisons']:
        return '<p>训练未成族，所有查询均暂不归类。</p>'
    nearest=row['comparisons'][0]
    family=nearest['family']
    idx='T'+str(row['index']+1) if background else row['id']
    title=('训练时归入 '+str(row['training_group'] or '未分组')) if background else '新记录'
    status=' / '.join(row['accepted']) or '暂不归类'
    badge='ok' if row['accepted'] else 'hold'
    cards=''
    for c in row['comparisons']:
        g=c['family']
        cards+=f"""<tr><th>{g}</th><td>{c['d_shape']:.3f}</td><td>{c['d_rhythm']:.3f}</td>
        <td><strong>{c['d_traj']:.3f}</strong></td><td>{c['radius']:.3f}</td>
        <td>{'内' if g in row['accepted'] else '外'}</td></tr>"""
    return f"""<article id="{idx}"><header><b>{idx}　{title}</b><strong class="{badge}">{'回代判定 · ' if background else ''}{status}</strong></header>
    <div class="body"><div><p class="legend"><b>━ 当前模拟记录</b>　<span>┅ 最近组 {family} 的代表 T{groups[family]['medoid']+1}</span></p>
    {plot(row,family)}</div><div><p>最近组距离 <b>{nearest['d_traj']:.3f}</b>，该组演示半径 <b>{nearest['radius']:.3f}</b>。</p>
    <p>与代表相比，归一化后单点绝对差最大的是<b>{nearest['max_gap_channel']}</b>，位于第 {nearest['phase']}/12 个采样点。此项仅定位差异。</p>
    <details><summary>查看各组距离</summary><table><thead><tr><th>组</th><th>形状</th><th>节奏</th><th>综合</th><th>半径</th><th>范围</th></tr></thead>
    <tbody>{cards}</tbody></table></details></div></div></article>"""


page=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>形态分组 ｜ 50 + 5 合成样机</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f1f5f6;color:#142f42;font:16px/1.65 "Microsoft YaHei","PingFang SC",sans-serif}}
main{{max-width:1140px;margin:auto;padding:36px 5% 80px}}h1{{font-size:clamp(25px,4vw,37px);margin:6px 0}}h2{{font-size:21px;margin:30px 0 10px}}
p{{margin:6px 0 12px}}.tag,.legend b,.ok{{color:#006b75}}.tag{{font-weight:bold;letter-spacing:1px}}
.hold,.legend span{{color:#a64d0e}}nav{{display:flex;flex-wrap:wrap;gap:8px;margin:20px 0}}
a{{text-decoration:none;color:#075e65;border:1px solid #afced0;background:white;border-radius:7px;padding:7px 14px}}
article{{margin:14px 0;background:white;border:1px solid #dae4e7;border-radius:14px;padding:18px 22px;scroll-margin:14px}}
article:target{{border-color:#147c86}}header{{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;border-bottom:1px solid #e0e8eb;padding-bottom:10px}}
.body{{display:grid;grid-template-columns:1.35fr 1fr;gap:25px;padding-top:12px;font-size:15px}}.body>div{{min-width:0}}
.legend,small{{font-size:14px}}svg{{width:100%;display:block}}summary{{cursor:pointer;color:#006b75;font-weight:bold}}
table{{font-size:13px;font-variant-numeric:tabular-nums;width:100%;margin-top:8px;border-collapse:collapse}}td,th{{padding:5px 1px;border-bottom:1px solid #eef1f4;text-align:center}}
aside{{background:#fff3e5;padding:16px;border-left:4px solid #bd5a10}}@media(max-width:820px){{.body{{grid-template-columns:1fr;gap:6px}}article{{padding:14px}}}}
</style><main>
<div class="tag">HSL　/　合成数据 · 仅验证工程接口</div><h1>让新记录先找同类，也可以暂不归类</h1>
<p>{n} 条模拟 OHLC 先分成 {len(groups)} 组。冻结后再输入 {len(queries)} 条新记录，{z} 条落入已有组的范围，{len(queries)-z} 条暂不归类。未读取手绘图卡或市场行情。</p>
<nav>{''.join('<a href="#'+q['id']+'">'+q['id']+' · '+(' / '.join(q['accepted']) or '暂不归类')+'</a>' for q in queries)}<a href="#noise">查训练误分</a></nav>
<aside>训练时有 {len(absorbed)} 条模拟随机背景被聚类吸收。若只看新记录的匹配结果，会漏掉这一问题。正式研究需要在独立背景池上测误收。</aside>
<h2>新记录与最近组的代表</h2>
<small>两条曲线绘制最后 120 根模拟收盘价相对各自起点的变化，纵轴在同一张图内共用，单位为模拟价格点。匹配使用 OHLC 导出的 84 维特征。组代表取组内总距离最小的原记录。</small>
{''.join(panel(q) for q in queries)}
<h2 id="noise">训练误分复查</h2>
<p>聚类看局部密度，匹配看离组代表多远。两种规则可能给出不同答案。下方是训练记录的回代检查，不能计入独立测试。</p>
{''.join(panel(b,True) for b in bg)}
<h2>如何读这次演示</h2>
<p>模拟器预设四类重复结构并加入随机背景。HDBSCAN 无需填写组数。模型按形状和节奏各占一半计算综合距离，演示半径取各组成员到代表的距离第 90 百分位，代表自身除外。没有一个组满足时暂不归类。此半径没有在真实样本上校准。</p>
<p>旧版 Atlas 在同一批模拟训练记录上选择了 {result['old_atlas']['k_opt']} 组。这里只验证旧接口可以调用，不能据此判断算法优劣。W1 的 194 维输出只做接口测试，未参与分组。</p>
<small>来源为本目录 probe.py 生成的 model.json 与 result.json。所有数据均由本地程序模拟。无交易结果、真实样本评分或生产准入权限。</small>
</main></html>"""
(root/'index.html').write_text(page,encoding='utf-8')
