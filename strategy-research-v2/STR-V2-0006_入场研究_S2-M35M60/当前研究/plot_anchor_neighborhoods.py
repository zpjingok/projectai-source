"""Plot only three sample decision neighborhoods and already observed development matches."""
from __future__ import annotations
import json, math
from pathlib import Path
from xml.sax.saxutils import escape
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
SAMPLES=ROOT/'STR-V2-0006_入场研究_S2-M35M60'/'系统记录'/'samples'
DATA=ROOT/'STR-V2-0006_入场研究_S2-M35M60'/'datasets'
OUT=HERE/'S2-M35M60_anchor_neighborhoods.svg'
FILES={
 'S-0001':DATA/'tianqin_KQ.i@CFFEX.IM_30m_b9d1a5158053d6e6293e-b6aabd28388a155b240e9d80.json',
 'S-0002':DATA/'tianqin_KQ.i@CZCE.SH_240m_8b873913f085580d4e07-9fb7c100c966fa3f2c1a325a.json',
 'S-0003':DATA/'tianqin_KQ.i@CZCE.SH_2d_88fd21e22f8c2fa798c0-2009bb99f8900655f35f505a.json'}
ANCHORS={'S-0001':1791451800,'S-0002':1764705600,'S-0003':1768262400}
PERIODS=(3,5,10,20,35,50,60)

def read(p): return json.loads(p.read_text(encoding='utf-8'))
def finite(v): return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def load_development_confirmations():
    receipt=read(HERE/'平台验收'/'official-development-runs.json')
    hits={sid:set() for sid in ('S-0001','S-0002','S-0003')}
    for run in receipt.get('runs',[]):
        if run.get('status')!='completed' or run.get('engine_version')!='process-rule-engine/v1.1':
            raise ValueError('development receipt contains an uncompleted or unexpected engine run')
        manifest=read(Path(run['manifest_path']))
        matches=read(Path(run['matches_path']))
        if manifest.get('run_id')!=run.get('run_id') or manifest.get('rule_id')!='str-v2-0006-s2-m35m60-ma10-return' or manifest.get('rule_version')!='v1':
            raise ValueError('development scan evidence does not match the frozen rule')
        if len(matches)!=run.get('match_count'):
            raise ValueError('development receipt match count mismatch')
        for hit in matches:
            hits[run['sample_id']].add(hit['signal_time'])
    return hits
def main():
    ai=load_development_confirmations()
    width,height=1200,1530; panel_h=490; left,right=160,45; x0,x1=left,width-right
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<style>text{font-family:"Microsoft YaHei","微软雅黑",sans-serif;fill:#202124}.grid{stroke:#e6e8eb;stroke-width:1}.line{fill:none;stroke-width:1.7}.small{font-size:11px}.axis{stroke:#7b8088;stroke-width:1}</style>',
           '<text x="100" y="30" font-size="20" font-weight="700">S2-M35M60｜人工锚点与开发扫描确认</text>',
           '<text x="100" y="49" font-size="12">仅显示决策邻域完成柱；红虚线=用户样本锚点，紫线/点=开发扫描AI确认，锚点后灰底。</text>']
    for row,sid in enumerate(('S-0001','S-0002','S-0003')):
        ds=read(FILES[sid]); bars=ds['bars']; idx=next(i for i,b in enumerate(bars) if b.get('time')==ANCHORS[sid]); a=max(0,idx-18); z=min(len(bars)-1,idx+5); subset=bars[a:z+1]
        sample=read(SAMPLES/f'{sid}.json'); colors={int(m['period']):m['color'] for m in sample.get('ma_config',[]) if m.get('period')}
        top=60+row*panel_h; plot_y0=top+58; plot_y1=top+294; d_y0=top+336; d_y1=top+420; spread_y0=top+438; spread_y1=top+475
        x=lambda j:x0+(j-a)/max(z-a,1)*(x1-x0)
        parts.append(f'<text x="{left}" y="{top+22}" font-size="16" font-weight="700">{sid} · {escape(ds.get("timeframe",""))} · anchor index {idx}</text>')
        # shade the period strictly after the user decision anchor
        parts.append(f'<rect x="{x(idx+1):.2f}" y="{plot_y0}" width="{max(0,x(z)-x(idx+1)):.2f}" height="{spread_y1-plot_y0}" fill="#eef0f3"/>')
        allvals=[float(b[f'ma{p}']) for b in subset for p in PERIODS if finite(b.get(f'ma{p}'))]
        ymin,ymax=min(allvals),max(allvals); pad=max((ymax-ymin)*.06,1); ymin-=pad; ymax+=pad
        Y=lambda v:plot_y1-(v-ymin)/(ymax-ymin)*(plot_y1-plot_y0)
        for q in range(5):
            frac=q/4; yy=plot_y1-frac*(plot_y1-plot_y0); val=ymin+frac*(ymax-ymin)
            parts.append(f'<line class="grid" x1="{x0}" y1="{yy:.2f}" x2="{x1}" y2="{yy:.2f}"/>')
            parts.append(f'<text x="{x0-7}" y="{yy+4:.2f}" text-anchor="end" class="small">{val:.1f}</text>')
        parts.append(f'<text x="8" y="{plot_y0+5}" class="small">均线价（点）</text>')
        for pi,p in enumerate(PERIODS):
            vals=[]; color=colors.get(p,'#555555')
            for j in range(a,z+1):
                b=bars[j]; v=b.get(f'ma{p}')
                if j>a and str(b.get('gap_before','0')).casefold() not in ('0','false','none',''): 
                    if len(vals)>1: parts.append(f'<polyline class="line" stroke="{color}" points="{" ".join(f"{xx:.2f},{yy:.2f}" for xx,yy in vals)}"/>')
                    vals=[]
                if finite(v): vals.append((x(j),Y(float(v))))
                else:
                    if len(vals)>1: parts.append(f'<polyline class="line" stroke="{color}" points="{" ".join(f"{xx:.2f},{yy:.2f}" for xx,yy in vals)}"/>')
                    vals=[]
            if len(vals)>1: parts.append(f'<polyline class="line" stroke="{color}" points="{" ".join(f"{xx:.2f},{yy:.2f}" for xx,yy in vals)}"/>')
            parts.append(f'<line x1="{left+pi*85}" y1="{top+40}" x2="{left+pi*85+16}" y2="{top+40}" stroke="{color}" stroke-width="3"/><text class="small" x="{left+pi*85+21}" y="{top+44}">MA{p}</text>')
        # MA10 first differences and MA35-MA60 spacing, only between adjacent gap-free points.
        dslope=[]; gaps=[]
        for j in range(a+1,z+1):
            b,prev=bars[j],bars[j-1]
            if str(b.get('gap_before','0')).casefold() in ('0','false','none','') and finite(b.get('ma10')) and finite(prev.get('ma10')): dslope.append((j,float(b['ma10'])-float(prev['ma10'])))
            if str(b.get('gap_before','0')).casefold() in ('0','false','none','') and finite(b.get('ma35')) and finite(b.get('ma60')): gaps.append((j,float(b['ma35'])-float(b['ma60'])))
        def draw_series(data,y0,y1,color,unit_label):
            if not data:return
            lo=min(v for _,v in data); hi=max(v for _,v in data); pad=max((hi-lo)*.08,.1); lo-=pad;hi+=pad
            yy=lambda v:y1-(v-lo)/(hi-lo)*(y1-y0)
            for q in range(5):
                frac=q/4; val=lo+frac*(hi-lo); gy=y1-frac*(y1-y0)
                parts.append(f'<line class="grid" x1="{x0}" y1="{gy:.2f}" x2="{x1}" y2="{gy:.2f}"/>')
                parts.append(f'<text x="{x0-7}" y="{gy+4:.2f}" text-anchor="end" class="small">{val:.1f}</text>')
            if lo<=0<=hi: parts.append(f'<line x1="{x0}" y1="{yy(0):.2f}" x2="{x1}" y2="{yy(0):.2f}" stroke="#4b5563" stroke-width="1.6"/>')
            parts.append(f'<polyline class="line" stroke="{color}" points="{" ".join(f"{x(j):.2f},{yy(v):.2f}" for j,v in data)}"/>')
            parts.append(f'<text x="8" y="{y0+5}" class="small">{unit_label}</text>')
        draw_series(dslope,d_y0,d_y1,'#7b2cbf','dMA10（点/柱）')
        draw_series(gaps,spread_y0,spread_y1,'#00897b','MA35−60（点）')
        # anchor + already observed AI matches
        for j in range(a,z+1):
            xx=x(j)
            if j==idx:
                parts.append(f'<line x1="{xx:.2f}" y1="{plot_y0}" x2="{xx:.2f}" y2="{spread_y1}" stroke="#c62828" stroke-width="2" stroke-dasharray="6 4"/><text x="{xx+3:.2f}" y="{plot_y0+12}" fill="#c62828" font-size="10">user anchor</text>')
            if bars[j].get('time') in ai[sid]:
                if j != idx:
                    parts.append(f'<line x1="{xx:.2f}" y1="{plot_y0}" x2="{xx:.2f}" y2="{spread_y1}" stroke="#7b2cbf" stroke-width="1.7"/>')
                    label = 'AI'
                else:
                    label = 'AI=anchor'
                parts.append(f'<circle cx="{xx:.2f}" cy="{plot_y0+18}" r="4" fill="#7b2cbf"/><text x="{xx+3:.2f}" y="{plot_y0+31}" fill="#7b2cbf" font-size="10">{label}</text>')
        for j in range(a,z+1):
            if j==a or j==idx or j==z or j%3==0:
                parts.append(f'<text x="{x(j):.2f}" y="{top+panel_h-12}" text-anchor="middle" class="small">{j-idx:+d}</text>')
    parts.append('</svg>'); OUT.write_text('\n'.join(parts),encoding='utf-8'); print(f'wrote {OUT}')
if __name__=='__main__': main()
