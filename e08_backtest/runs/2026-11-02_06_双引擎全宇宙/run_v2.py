"""Independent full recalculation with frozen V1 prices/model and role policy."""
from __future__ import annotations
import os
os.environ['PYTHONDONTWRITEBYTECODE']='1'
os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('OMP_NUM_THREADS','1')
import sys
sys.dont_write_bytecode=True
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import argparse
import gzip
import json
import math
import shutil
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor,as_completed
from datetime import datetime,timezone
from engine_adapter_v2 import (MODES,STRATEGIES,LABELS,ROLE_STRATEGIES,worker,policy,
                               TIMEFRAMES,PRODUCTION_TFS,EIGHT_TFS,metrics,read_gzip)
from engine_adapter import digest
from run import save,INDEX_SYMBOLS,SPECIFIC_SYMBOLS
from guard import tree_manifest

V1=HERE/'runs/full-universe-v1'
MAIN='role_ma_order__causal'
SCOPES={'production_6tf':set(PRODUCTION_TFS),'previous_8tf':set(EIGHT_TFS),
        'common_16tf':set(TIMEFRAMES)-{'1m','3m'},'coverage_18tf':set(TIMEFRAMES),
        'noise_1m_3m':{'1m','3m'}}


def setup(job,symbols,max_bars):
    # A round-boundary preexisting pyc is retained; never repair timestamps or
    # rewrite the V1 protection baseline to hide that historical difference.
    current_e08=tree_manifest(ROOT/'e08_backtest')
    round_path=ROOT/'runtime/tests/v2-role-revision-20261103T042819Z/protected-before.json'
    round_snapshot=json.loads(round_path.read_text(encoding='utf-8'))
    approved={}
    for name,value in round_snapshot.items():
        if name=='e08_backtest' or name.startswith('e08_backtest/'):
            v={k:x for k,x in value.items() if k!='sha256' or x is not None}
            if v['kind']=='dir':v['kind']='directory'
            approved[name]=v
    if current_e08!=approved:raise RuntimeError('e08 changed since this round pre-action snapshot')
    e08_path=job/'round_e08_protection.json'
    if e08_path.exists():
        if json.loads(e08_path.read_text(encoding='utf-8'))!=current_e08:raise RuntimeError('e08 changed during this V2 run')
    else:save(e08_path,current_e08)
    old=json.loads((V1/'input_manifest.json').read_text(encoding='utf-8'))
    for rel,identity in old['source_files'].items():
        p=ROOT/rel;st=p.stat()
        if (st.st_size,st.st_mtime_ns)!=(identity['size'],identity['mtime_ns']) or digest(p)!=identity['sha256']:
            raise RuntimeError('Frozen V1 source drift: '+rel)
    files=[Path(__file__),HERE/'engine_adapter_v2.py',HERE/'engine_adapter.py',ROOT/'research-ui/data_adapter.py',ROOT/'live_monitor_v2/strategy_policy_v3.py',
           ROOT/'e08_backtest/dual_engine.py',ROOT/'e08_backtest/scorer_v5.py',ROOT/'e08_backtest/dual_simulation.py',
           ROOT/'e08_backtest/engine.py',ROOT/'e08_backtest/run_p_fixed_comparison.py',
           ROOT/'research-ui/aesthetic/features.py',ROOT/'research-ui/aesthetic/candidates.py',
           ROOT/'research-ui/aesthetic/scorer.py',ROOT/'research-ui/aesthetic/k_evidence.py',ROOT/'research-ui/quality.py']
    signature={str(p.relative_to(ROOT)):digest(p) for p in files}
    requested={'symbols':symbols,'max_bars':max_bars}
    path=job/'input_manifest.json'
    if path.exists():
        m=json.loads(path.read_text(encoding='utf-8'))
        if m['calculation_sources']!=signature or m['requested']!=requested:raise RuntimeError('Frozen V2 configuration/source mismatch; choose a new run-name')
    else:
        m={'schema':'role-split-frozen-universe/v2','created_at':datetime.now(timezone.utc).isoformat(),
           'policy_version':policy.POLICY_VERSION,'requested':requested,'calculation_sources':signature,
           'model_path':old['model_path'],'model_sha256':old['model_sha256'],'model_trained_at':old['model_trained_at'],
           'k_template_version':old['k_template_version'],'k_template_count':old['k_template_count'],
           'v1_resources_sha256':digest(V1/'frozen_resources.json'),'v1_manifest_sha256':digest(V1/'input_manifest.json'),
           'source_files':old['source_files'],'contracts':old['contracts'],'timeframes':list(TIMEFRAMES),
           'production_scope':list(PRODUCTION_TFS),'roles':{'B':sorted(policy.SMALL_TIMEFRAMES),'A':sorted(policy.LARGE_TIMEFRAMES),'not_applicable':['1m','3m']},
           'round_protection_source':str(round_path.relative_to(ROOT)),
           'preexisting_between_rounds_difference':'dual_engine.cpython-312.pyc and pycache directory mtime predate this round; preserved, not repaired',
           'new_htf_rule':'latest closed; 60 contiguous valid; s*deltaMA20_lag3>0; s*(MA20-MA35)>0; s*(MA35-MA60)>0; no close-side/high-score gate'}
        save(path,m);shutil.copyfile(V1/'frozen_resources.json',job/'frozen_resources.json')
        save(job/'v1_outputs_protection.json',tree_manifest(V1))
    if digest(job/'frozen_resources.json')!=m['v1_resources_sha256']:raise RuntimeError('Frozen V1 model/template snapshot mismatch')
    return json.loads((job/'frozen_resources.json').read_text(encoding='utf-8')),m


def table(values,modes):
    lines=['| 策略 | 适用数据集/柱数 | 笔数 | 胜率 | 均益 | 收益相加 | PF |','|---|---:|---:|---:|---:|---:|---:|']
    for mode in modes:
        v=values[mode];s=v['gross']
        if s is None:
            lines.append(f"| {LABELS[mode.split('__')[0]]} | 不适用 | 不适用 | 不适用 | 不适用 | 不适用 | 不适用 |")
            continue
        pf='—' if s['profit_factor'] is None else f"{s['profit_factor']:.3f}"
        lines.append(f"| {LABELS[mode.split('__')[0]]} | {v['applicable_datasets']}/{v['applicable_bars']:,} | {s['count']} | {s['win_rate']*100:.1f}% | {s['avg_ret_pct']*100:.3f}% | {s['sum_ret_pct']*100:.2f}% | {pf} |")
    return '\n'.join(lines)


def report(r):
    modes=[s+'__causal' for s in STRATEGIES]
    idx=r['universes']['indices_15'];spec=r['universes']['specific_6']
    out=['# 职责分工与MA顺序跑道：独立全宇宙回测v2','',
         f"生成时间：{r['generated_at']}；policy `{r['policy_version']}`。锁定上轮相同模型、81个完整模板向量及378份源身份，全新检测与独立模拟。",'',
         '## 先看生产六周期（15指数）','',table(idx['scopes']['production_6tf'],modes),'',
         '### 成本口径与主模式','',
         '胜率/均益/PF均使用该表注明的毛或净收益口径；5/10bps在每笔结果后扣，不改变路径或笔数。主模式为“纯小B/大A：MA顺序跑道”，基础A/B和旧规则不因新职责被关闭。','',
         '| 范围 | 策略 | 笔数 | 毛PF | 5bps PF | 10bps PF |','|---|---|---:|---:|---:|---:|']
    fmt=lambda s:'—' if s['profit_factor'] is None else f"{s['profit_factor']:.3f}"
    for group,label,scope in (('indices_15','指数生产6TF','production_6tf'),('indices_15','指数共同16TF','common_16tf'),('specific_6','合约共同16TF','common_16tf')):
        for strategy in ('old_v2_strict','role_no_htf','role_ma_order','resonance_ma_order','smallB_largeUnion_reference'):
            v=r['universes'][group]['scopes'][scope][strategy+'__causal']
            out.append(f"| {label} | {LABELS[strategy]} | {v['gross']['count']} | {fmt(v['gross'])} | {fmt(v['cost_5bps'])} | {fmt(v['cost_10bps'])} |")
    out.extend(['','## 规则与边界','',
        '- 5m/10m/15m/30m只允许B触发；60m/120m/240m和1d以上只允许A触发。非主引擎只提供诊断；同向A+B可标double，但不扩大触发集合。1m/3m在职责策略中not_applicable，不能表述为零信号；原始B和A保留研究对照。生产仍只有5m/15m/30m/60m/120m/240m，10m和日线以上都是扩展。',
        '- 新HTF只读close≤small_close的最新已完成柱，连续60根合法无gap；方向s要求s*(MA20[T]-MA20[T-3])>0、s*(MA20-MA35)>0、s*(MA35-MA60)>0。严格相等/平坡/缺失/不准入不通过。无close侧要求，也不要求近期高审美分。60m以上不再叠加HTF。',
        '- 与生产共用strategy_policy_v3的detect_frame、mtf_context、event_decision和冲突resolver。只有同柱两个方向均角色合格且HTF通过才同时否决；反向非主引擎观察不否决。',
        '- 旧V2用旧e08跑道复算，未调用已换规则的生产适配器；A、B与旧V2逐数据集复现上轮笔数/信号数/收益才接受本轮结果。旧高分窗口实际是最近8根（T-7至T），不是“改掉7根”的新实验。',
        '- 新MA跑道与旧“近期高分或结构”跑道不互为集合包含。报告称MA顺序跑道，不能先验称其更宽；B事件旧/新通过转换四格是事件统计，不是新增净利润。',
        '- 主退出仍是因果化e08 default_plus_ma3x5：-5%止损、达2%后50%利润回撤、MA3反穿MA5。只在确认后的可执行open入场/收盘退出；gap等待取消、持仓gap未决；末端不虚构close平仓。所有策略另用相同信号直接调用原样e08退出作独立对照。原样的gap/末端close回退不能称严格执行因果；terminal_marks只数显式end_of_data。',
        '- 事后冻结模型/模板不构成时间样本外验证；本轮没有重训、调参或优化阈值。指数不可直接交易，成本只是后扣假设，未含保证金/乘数/容量/组合资金约束。源历史时段仍待复核，日线供应商午夜open为名义标签。',
        '- 覆盖指数270份/1,202,827根；合约108份源中99份/267,906根可运行，OI701日线及派生9份/1,067根继续not_admitted、不进策略分母。18周期覆盖，职责策略16周期适用；共同16表才是角色策略的公平同范围比较。','',
        '## 宣传数字独立复算','',
        json.dumps(r['claim_recalculation'],ensure_ascii=False,indent=2),'',
        '1993笔配方是小B＋大周期A或B，不是纯小B＋大A。此处是不同策略与同范围的实际复算，不作为未来收益承诺。',''])
    for group,u in r['universes'].items():
        for scope in ('previous_8tf','common_16tf','coverage_18tf','noise_1m_3m'):
            out.extend([f'## {group} / {scope}','',table(u['scopes'][scope],modes),''])
        out.extend([f'## {group}：原样e08退出对照（生产6TF）','',table(u['scopes']['production_6tf'],[s+'__legacy' for s in STRATEGIES]),''])
        out.extend([f'## {group}：B事件旧/新HTF转换（映射四周期）','',
                    '| 旧通过/新通过 | 旧通过/新拒绝 | 旧拒绝/新通过 | 旧拒绝/新拒绝 |','|---:|---:|---:|---:|',
                    '| '+' | '.join(str(u['b_gate_transitions'].get(k,0)) for k in ('old_pass__new_pass','old_pass__new_fail','old_fail__new_pass','old_fail__new_fail'))+' |',''])
        out.extend([f'## {group} 按周期（毛收益）',''])
        for tf,vm in u['by_timeframe'].items():out.extend([f'### {tf}','',table(vm,modes),''])
        out.extend([f'## {group} 按品种（共同16TF）',''])
        for symbol,vm in u['by_symbol'].items():out.extend([f'### {symbol}','',table(vm,modes),''])
    out.extend(['## 复现与证据','',
        '`PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B dual_engine_universe_backtest/run_v2.py --workers 3`','',
        'results.json含每策略适用分母、毛/5/10bps、事件与成交、原样退出差异；trades.jsonl.gz为独立逐笔，datasets分片供恢复。frozen_resources.json逐字复制旧完整资源，input_manifest.json记录旧源身份和策略源码。output_audit.json验证所有源、旧结果保护与每份旧基线复现。旧v1命令可能因生产适配器更新发生语义漂移，本轮旧基线请用本入口old_v2_strict复现，旧v1源码及产物未改写。'])
    return '\n'.join(out)+'\n'


def publish(job,contracts,manifest,smoke=False):
    chunks=[]
    for c in contracts:
        slug=c['symbol'].replace('@','_').replace('.','_')
        for tf in TIMEFRAMES:chunks.append(read_gzip(job/'datasets'/slug/(tf+'.json.gz')))
    r={'schema':'role-split-universe-results/v2','generated_at':datetime.now(timezone.utc).isoformat(),
       'policy_version':policy.POLICY_VERSION,'frozen_model':{k:manifest[k] for k in ('model_sha256','model_trained_at','k_template_version')},
       'universes':{},'execution_audit':{},'research_only':True}
    for group,symbols in (('indices_15',set(INDEX_SYMBOLS)),('specific_6',set(SPECIFIC_SYMBOLS))):
        covered=[d for d in chunks if d['symbol'] in symbols];ds=[d for d in covered if d['status']=='evaluated']
        u={'covered_datasets':len(covered),'covered_bars':sum(d['bars'] for d in covered),'admitted_datasets':len(ds),
           'admitted_bars':sum(d['bars'] for d in ds),'rejected_datasets':len(covered)-len(ds),
           'scopes':{},'by_timeframe':{},'by_symbol':{},'b_gate_transitions':dict(sum((Counter(d['b_gate_transitions']) for d in ds),Counter()))}
        def summary(tfs,symbol=None):
            result={}
            for m in MODES:
                applicable=[d for d in ds if d['timeframe'] in tfs and (symbol is None or d['symbol']==symbol) and d['modes'][m]['status']=='evaluated']
                ts=[t for d in applicable for t in d['modes'][m]['trades']]
                result[m]={'status':'evaluated' if applicable else 'not_applicable_timeframe',
                           'applicable_datasets':len(applicable),'applicable_bars':sum(d['bars'] for d in applicable),
                           'signal_count':sum(d['modes'][m]['signal_count'] for d in applicable) if applicable else None,
                           'gross':metrics(ts) if applicable else None,'cost_5bps':metrics(ts,5) if applicable else None,'cost_10bps':metrics(ts,10) if applicable else None}
            return result
        u['scopes']={s:summary(tfs) for s,tfs in SCOPES.items()}
        u['by_timeframe']={tf:summary({tf}) for tf in TIMEFRAMES}
        u['by_symbol']={s:summary(SCOPES['common_16tf'],s) for s in sorted(symbols) if any(d['symbol']==s for d in ds)}
        r['universes'][group]=u
        r['execution_audit'][group]={m:{k:sum(len(d['modes'][m].get(k,[])) if isinstance(d['modes'][m].get(k,[]),list) else d['modes'][m].get(k,0) for d in ds)
            for k in ('unresolved_positions','pending_entries','cancelled_entries','terminal_marks','legacy_entry_clock_violations','legacy_marked_gap_crossings')} for m in MODES}
    r['claim_recalculation']={name:r['universes']['indices_15']['scopes']['previous_8tf'][mode]
        for name,mode in (('pure_smallB_largeA_no_htf','role_no_htf__causal'),('smallB_largeUnion_no_htf','smallB_largeUnion_reference__causal'),('new_ma_order','role_ma_order__causal'))}
    r['coverage']=[{k:v for k,v in d.items() if k not in ('modes','raw_double_events')} for d in chunks]
    with gzip.open(job/'trades.jsonl.gz','wt',encoding='utf-8') as f:
        for d in chunks:
            for m,sim in d['modes'].items():
                for t in sim['trades']:f.write(json.dumps({'universe':'indices_15' if d['symbol'] in INDEX_SYMBOLS else 'specific_6','mode':m,**t},ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
    # Audits use source identities and both protected trees; no production write.
    expected={(c['symbol'],tf) for c in contracts for tf in TIMEFRAMES}
    assert {(d['symbol'],d['timeframe']) for d in chunks}==expected and len(chunks)==len(expected)
    trade_checks=0;mtf_checks=0
    for d in chunks:
        assert sum(d['clock_audit'].values())==d['bars']
        if d['status']=='not_admitted':
            assert not d['research_admission']['allowed'] and all(v['summary'] is None for v in d['modes'].values());continue
        assert all(v=='passed' for v in d['v1_fresh_parity'].values())
        for s in STRATEGIES:
            a=d['modes'][s+'__causal'];b=d['modes'][s+'__legacy']
            assert a['signal_input_sha256']==b['signal_input_sha256']
        for m,sim in d['modes'].items():
            if sim['status']!='evaluated':continue
            assert sim['summary']['count']==len(sim['trades'])
            for cost,key in ((0,'summary'),(5,'cost_5bps'),(10,'cost_10bps')):
                calc=metrics(sim['trades'],cost)
                assert calc['count']==sim[key]['count'] and math.isclose(calc['sum_ret_pct'],sim[key]['sum_ret_pct'],abs_tol=1e-10)
            for t in sim['trades']:
                trade_checks+=1
                if m.endswith('__causal'):assert t['entry_time']>=t['signal_close_time']
                if m in ('role_ma_order__causal','resonance_ma_order__causal') and d['timeframe'] in policy.SMALL_TIMEFRAMES:
                    ctx=t['mtf_context'];mtf_checks+=1
                    assert ctx['htf_aligned'] and ctx['htf_close_time']<=t['signal_close_time'] and ctx['contiguous_valid_bars']>=60
                    assert t['s']*ctx['htf_ma20_slope']>0 and t['s']*(ctx['htf_ma20']-ctx['htf_ma35'])>0 and t['s']*(ctx['htf_ma35']-ctx['htf_ma60'])>0
    for rel,identity in manifest['source_files'].items():
        p=ROOT/rel;st=p.stat();assert st.st_size==identity['size'] and st.st_mtime_ns==identity['mtime_ns'] and digest(p)==identity['sha256']
    for rel,h in manifest['calculation_sources'].items():assert digest(ROOT/rel)==h,'calculation source changed during run: '+rel
    assert tree_manifest(V1)==json.loads((job/'v1_outputs_protection.json').read_text(encoding='utf-8')),'V1 outputs changed'
    protected={'unchanged':tree_manifest(ROOT/'e08_backtest')==json.loads((job/'round_e08_protection.json').read_text(encoding='utf-8'))}
    assert protected['unchanged']
    if not smoke:
        assert r['universes']['indices_15']['admitted_datasets']==270 and r['universes']['indices_15']['admitted_bars']==1202827
        assert r['universes']['specific_6']['admitted_datasets']==99 and r['universes']['specific_6']['admitted_bars']==267906
        assert r['universes']['specific_6']['rejected_datasets']==9
    audit={'status':'passed','dataset_coverage':len(chunks),'evaluated_datasets':sum(d['status']=='evaluated' for d in chunks),
           'source_files_verified':len(manifest['source_files']),'trade_records_checked':trade_checks,'ma_htf_trade_records_checked':mtf_checks,
           'v1_outputs_unchanged':True,'e08_unchanged':protected['unchanged'],'model_templates_copied_from_v1':True,
           'fresh_A_B_oldV2_parity':'all evaluated datasets passed','policy_source_frozen':True}
    r['output_audit']=audit;save(job/'results.json',r);save(job/'output_audit.json',audit);save(job/'coverage.json',r['coverage'])
    (job/'REPORT_职责分工与MA顺序跑道.md').write_text(report(r),encoding='utf-8')
    return r


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--run-name',default='full-universe-v2');ap.add_argument('--workers',type=int,default=3)
    ap.add_argument('--symbols',nargs='*');ap.add_argument('--max-bars',type=int,default=0);a=ap.parse_args()
    if Path(a.run_name).name!=a.run_name or ((a.symbols or a.max_bars) and a.run_name=='full-universe-v2'):ap.error('smoke needs independent run-name')
    symbols=a.symbols or list(INDEX_SYMBOLS+SPECIFIC_SYMBOLS);job=HERE/'runs'/a.run_name;job.mkdir(parents=True,exist_ok=True)
    resources,manifest=setup(job,symbols,a.max_bars)
    contracts=[c for c in manifest['contracts'] if c['symbol'] in symbols]
    if len(contracts)!=len(symbols):raise RuntimeError('Unknown symbol')
    t0=time.monotonic();done=[];errors=[]
    with ProcessPoolExecutor(max_workers=max(1,min(a.workers,3))) as pool:
        fs={pool.submit(worker,c,resources,str(job),a.max_bars):c['symbol'] for c in contracts}
        for f in as_completed(fs):
            answer=f.result();done.append(answer);errors.extend(answer['errors'])
            save(job/'progress.json',{'completed_symbols':len(done),'total_symbols':len(contracts),'results':done,'errors':errors})
            print(f"completed {answer['symbol']} ({len(done)}/{len(contracts)})",flush=True)
    if errors:raise RuntimeError('Incomplete independent recalculation: '+repr(errors))
    r=publish(job,contracts,manifest,smoke=bool(a.symbols or a.max_bars))
    print(json.dumps({'directory':str(job.relative_to(ROOT)),'elapsed_seconds':time.monotonic()-t0,'audit':r['output_audit']},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
