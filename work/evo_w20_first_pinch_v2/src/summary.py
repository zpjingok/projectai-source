"""Deterministic public reductions over mutually exclusive bins only."""
from statistics import NormalDist
from .pinch import SPEED, require
from .census import STATES, METRICS, DIAG, YEARS, SIDES, cell
from .folds import REASONS, design, BLOCKS

SYMBOLS='CZCE.OI CZCE.SA DCE.jm DCE.lh DCE.p INE.sc SHFE.ni SHFE.ru SHFE.sn SHFE.sp'.split()
NOT='NOT_MEASURED'


def check_counts(xs):
    require(all(type(x) is int and x>=0 for x in xs),'count type or range')


def sum_keys(seq,keys):
    rows=list(seq)
    return {k:sum(d[k] for d in rows) for k in keys}


def conserve(c):
    check_counts(c.values())
    require(c['arm']+c['opening']==c['trigger']+c['ending']+c['segment_cancel']+c['break_cancel'],
            'state conservation')
    require(c['bars']==c['prefix_missing']+sum(c[k] for k in STATES),'partition')
    require(c['repeat']==0 and c['a_valid']<=c['trigger'] and c['slopes_not_all_positive']<=c['trigger']
            and c['history_240_missing']<=c['trigger'] and c['break_and_shrink']<=c['disordered']+c['break_cancel']
            and c['no_expansion_proxy']<=c['idle'],'diagnostic bounds')


def details(d,c):
    check_counts(d.values())
    n=c['trigger']
    require(set(d)==set(DIAG),'diagnostic schema')
    for keys in (SPEED, DIAG[3:6], DIAG[6:9], DIAG[9:13], DIAG[13:15], DIAG[15:17]):
        require(sum(d[k] for k in keys)==n,'diagnostic partition')
    require(d['a_missing']+d['a_zero']==d['geometry_unavailable']==n-c['a_valid'],'A')
    return {k:d[k]/n if n else None for k in SPEED}


def scenario(n):
    est={}
    for p in (2,5,8):
        yes=n*p/10
        no=n*(10-p)/10
        est[str(p/10)]=dict(positive=yes,negative=no,margin_positive=yes-100,margin_negative=no-100)
    return dict(n=n,expected=est,feasible=[100/n,1-100/n] if n>=200 else [])


def plan(m):
    require(type(m) is int and m>=15,'family')
    z=NormalDist().inv_cdf
    return .010/(z(1-.05/m)+z(.80))


def reduce(state,cover,commitments):
    cells={cell(k,s,y) for k in SYMBOLS for s in SIDES for y in YEARS}
    require(set(state)==cells and set(cover)==set(design()),'lost bins')
    per_cell={}
    for k in SYMBOLS:
        for s in SIDES:
            prior=0
            for y in YEARS:
                key=cell(k,s,y)
                row=state[key]
                require(set(row)=={'counts','months','diagnostics'},'schema')
                c=row['counts']
                require(set(c)==set(METRICS) and c['opening']==prior,'opening')
                conserve(c)
                prior=c['ending']
                opposite=state[cell(k,-s,y)]['counts']
                for field in ('bars','prefix_missing','roll_resets','gap_resets'):
                    require(c[field]==opposite[field],'direction parity')
                check_counts(row['months'])
                require(len(row['months'])==12 and sum(row['months'])==c['trigger'],'months')
                per_cell[key]=details(row['diagnostics'],c)
    by_fold={}
    gap={}
    funnel={}
    scenarios={}
    thin=[]
    for label,(first,last,role) in design().items():
        parts=cover[label]
        bins=parts['cells']
        keys=[cell(k,s,y) for k in SYMBOLS for s in SIDES for y in YEARS if first<=y<=last]
        require(set(bins)==set(keys),'fold cells')
        for key in keys:
            b=bins[key]
            require(set(b)==set(REASONS),'rejection schema')
            check_counts(b.values())
            c=state[key]['counts']
            require(sum(b.values())==c['trigger'] and b['A_missing']==c['trigger']-c['a_valid'],'events')
            require(sum(b[x] for x in REASONS[:4])==sum(cover['inventory']['cells'][key][x] for x in REASONS[:4]),'left join')
        c=sum_keys((state[key]['counts'] for key in keys),METRICS)
        for field,y in [('opening',first),('ending',last)]:
            c[field]=sum(state[cell(k,s,y)]['counts'][field] for k in SYMBOLS for s in SIDES)
        conserve(c)
        d=sum_keys((state[key]['diagnostics'] for key in keys),DIAG)
        by_fold[label]=dict(counts=c,speed_share=details(d,c),months=[sum(state[key]['months'][i] for key in keys) for i in range(12)])
        gap[label]=d
        b=sum_keys(bins.values(),REASONS)
        n=c['trigger']
        a=n-b['A_missing']
        h=a-sum(b[x] for x in REASONS[1:4])
        inyear=h-b['H32_cross_year']
        clean=b['complete'] if role=='train' else inyear
        bars=c['bars']//2
        prefix=c['bars']-c['prefix_missing']
        rejected=dict(prefix_missing=c['prefix_missing'],
                      non_events={x:c[x] for x in STATES if x!='trigger'},
                      A_missing=b['A_missing'],H32={x:b[x] for x in REASONS[1:4]},
                      boundary={x:b[x] for x in REASONS[4:9 if role=='train' else 5]})
        require(2*bars==prefix+rejected['prefix_missing'] and prefix==n+sum(rejected['non_events'].values())
                and n==a+b['A_missing'] and a==h+sum(rejected['H32'].values())
                and h==clean+sum(rejected['boundary'].values()),'funnel')
        for name in ('sync30','disjoint30'):
            check_counts(parts[name])
            require(len(parts[name])==BLOCKS,'blocks')
        check_counts(parts['disjoint_by_symbol'].values())
        require(set(parts['disjoint_by_symbol'])==set(SYMBOLS),'symbols')
        require(all(x<=y for x,y in zip(parts['disjoint30'],parts['sync30'])),'overlap')
        disjoint=sum(parts['disjoint30'])
        require(sum(parts['sync30'])==clean and disjoint==sum(parts['disjoint_by_symbol'].values()),'capacity')
        funnel[label]=dict(years=[first,last],role=role,physical=dict(N_bars=bars,geometry_ready=prefix//2),
                           directions=dict(N_endpoints=2*bars,N_prefix=prefix,N_opp=n,N_A=a,N_H32=h,
                                           H32_in_period=inyear,H36_in_period=b['complete'],N_fold=clean),
                           first_refusals=rejected,nonoverlap=disjoint,
                           occupied_synchronous_blocks=sum(v>0 for v in parts['sync30']),
                           independent_groups=NOT)
        scenarios[label]=scenario(clean)
        if role!='inventory' and clean<500:
            thin.append(label)
    return dict(w20_state_counts=by_fold,cell_speed_share=per_cell,funnel=funnel,
        gap_decomposition=gap,coverage=cover,annual_cells=state,capacity_scenarios=scenarios,
        planning=dict(m_registered='PENDING',SE_max={str(m):plan(m) for m in (15,30,60)},
                      variance=NOT,power=NOT,lower_scenario=15),
        exclusions={k:row['first_refusals'] for k,row in funnel.items()},
        commitments=commitments,position_coverage_status='NOT_MEASURED_NO_POSITION_SOURCE',
        unmeasured=dict.fromkeys(['classes','win_rate','AUC','MFE','net_return','independent_groups','power'],NOT),
        capacity='HOLD_CAPACITY' if thin else 'P0_REVIEW_ONLY',below_500=thin,
        engineering='BUILDER_CHECKS_ONLY_PENDING_INDEPENDENT_REVIEW',next='NEXT_NONE',
        conventions=dict(anchor='WORLD_CLOSE',family='W20 first pinch only',clock='E01/01c Shanghai 60m',
            blocks='30 calendar days from 2016-01-01 Shanghai, synchronized, include zero blocks',
            extension='32+4 required for train only; validation H32 inside year; 36 separate',
            state='Annual rows indexed by symbol|side|year. Fold opening/ending use first/last year only.',
            gap='E01 contract switch or intervening missing listed trading date. Normal recesses retained.',
            slopes='all three directed MA changes strictly positive vs other; aligned not required',
            proxy='Immediate prior two rises and unarmed ordered shrink are diagnostics only, not W23.',
            prior_history='240 TR availability tracked separately; no exclusion',
            note='DCE.p INC-E01-S2-01 retained. Overlapping roles are never summed.'))


def render(summary):
    s=summary
    c=s['w20_state_counts']['inventory']['counts']
    f=s['funnel']
    a=f['inventory']['directions']
    g=s['gap_decomposition']['inventory']
    lines=[
        '# W20 首次内轨缩口盲盘点',
        '',
        '**'+s['capacity']+' · NEXT_NONE**',
        '',
        '本单只清点自然事件。工程自测与独立审查分列，独立结论见包外签核。',
        '',
        f"在役 60 分钟棒 {f['inventory']['physical']['N_bars']:,} 根。武装 {c['arm']:,} 次，首次缩口 {c['trigger']:,} 次，破轨取消 {c['break_cancel']} 次，断段取消 {c['segment_cancel']} 次，期末等待 {c['ending']} 次。",
        '',
        f"其中 {a['N_A']:,} 次具备当时标尺，{a['N_H32']:,} 次有连续 32 棒时钟覆盖。同品种双向锁至第 32 棒后剩 {f['inventory']['nonoverlap']:,} 次，仅作敏感性参考。",
        '',
        f"快、中线有向速度同正 {g[SPEED[0]]} 次，同负 {g[SPEED[1]]} 次，其余含零 {g[SPEED[2]]} 次。此前两次扩张代理不等于 W23 冲刺。",
        '',
        '| 外折 | 训练含缓冲 | 验证原数 | 验证年内 H32 | 验证年内 H36 | 距 500 缺口 |',
        '|---|---:|---:|---:|---:|---:|']
    for y in range(2020,2024):
        k='outer'+str(y)
        train=f[k+'.train']['directions']['N_fold']
        v=f[k+'.validation']['directions']
        n=v['N_fold']
        lines.append(f"| {y} | {train} | {v['N_opp']} | {n} | {v['H36_in_period']} | {max(500-n,0)} |")
    lines+=['','训练段截止前须成熟并留 4 棒。验证只要求当年 H32。各折有重叠，不能相加。',
            '',('必需折未达到 500 次上界要求。该来源暂停，不能据此判定预测能力。' if s['below_500'] else
                '仅具备申请 P0 复核的容量条件。'),
            '', '未测真实类别、独立组数、功效、胜率、AUC、MFE 和净收益。持仓无授权，仅交合成接口，附项部分验收。',
            '', '来源为 E01/01c 同源 D10 真实单合约，2016–2023 上海时钟。保留 DCE.p 历史注记 INC-E01-S2-01。']
    return ('\n'.join(lines)+'\n').encode('utf8')
