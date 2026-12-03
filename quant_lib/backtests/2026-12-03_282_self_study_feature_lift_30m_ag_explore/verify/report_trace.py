import json,re
D='/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/'
j=json.load(open(D+'run282_result.json')); md=open(D+'report.md').read()
vals=set()
def walk(x):
    if isinstance(x,dict): [walk(v) for v in x.values()]; [walk(k) for k in x.keys()]
    elif isinstance(x,list): [walk(v) for v in x]
    elif isinstance(x,bool): pass
    elif isinstance(x,(int,float)): vals.add(round(float(x),6))
    elif isinstance(x,str):
        for m in re.findall(r'-?\d+\.?\d*',x): vals.add(round(float(m),6))
walk(j)
nums=[float(m) for m in re.findall(r'(?<![\w.])-?\d+\.\d+|(?<![\w.])\d+(?![\w])',md)]
miss=sorted({n for n in nums if round(n,6) not in vals})
print('numbers in report:',len(nums),'not found in JSON:',miss)
# derived checks
w=[f for f in j['features'] if f['tier']=='WATCH']
print('max lift_h1', max(f['lift_h1'] for f in j['features']), 'n lift_h1>1', sum(f['lift_h1']>1 for f in j['features']))
print('watch both halves', sum(f['both_halves_gt1'] for f in w), [ (f['feature'],f['n_sym_lift_gt1_full']) for f in w])
for f in w: print(f['feature'], 'H1 curve', f['lift_h1_curve'][0], f['lift_h1_curve'][-1], 'H2', f['lift_h2_curve'][0], f['lift_h2_curve'][-1], 'h2 yA pct', round(j['base_pooled']['H2']['yA']*f['lift_h2']*100,2))
