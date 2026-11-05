"""Run a new frozen 15-index/6-contract by 18-level universe without source edits."""
from __future__ import annotations
import os
os.environ['PYTHONDONTWRITEBYTECODE']='1'
os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('OMP_NUM_THREADS','1')
import sys
sys.dont_write_bytecode=True
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import argparse
import gzip
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor,as_completed
from datetime import datetime,timezone
from guard import ensure_baseline,verify
from engine_adapter import (TIMEFRAMES,PRODUCTION_TFS,EIGHT_TFS,MODES,MODE_LABELS,
                            data_adapter,load_resources,run_symbol,read_gzip,metrics,digest)

INDEX_SYMBOLS=('KQ.i@CFFEX.IM','KQ.i@CZCE.OI','KQ.i@CZCE.SA','KQ.i@CZCE.SH','KQ.i@DCE.jm','KQ.i@DCE.lh',
               'KQ.i@DCE.p','KQ.i@GFEX.lc','KQ.i@INE.sc','KQ.i@SHFE.ao','KQ.i@SHFE.br','KQ.i@SHFE.ni',
               'KQ.i@SHFE.ru','KQ.i@SHFE.sp','SSE.000852')
SPECIFIC_SYMBOLS=('CZCE.OI701','CZCE.SA701','CZCE.SH611','CZCE.SH701','DCE.p2701','SHFE.sp2701')


def save(path,value):
    temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)),encoding='utf-8');temp.replace(path)


def now():return datetime.now(timezone.utc).isoformat()


def frozen_setup(job,contracts):
    resource_path=job/'frozen_resources.json';manifest_path=job/'input_manifest.json'
    files=[ROOT/'e08_backtest/dual_engine.py',ROOT/'e08_backtest/scorer_v5.py',ROOT/'e08_backtest/dual_simulation.py',
           ROOT/'e08_backtest/engine.py',ROOT/'e08_backtest/run_p_fixed_comparison.py',
           ROOT/'live_monitor_v2/dual_signal_detector.py',ROOT/'live_monitor_v2/monitor_daemon_v2.py',
           ROOT/'live_monitor_v2/config_v2.json',HERE/'engine_adapter.py']
    signature={str(p.relative_to(ROOT)):digest(p) for p in files}
    if manifest_path.exists():
        manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
        if manifest['computation_source_hashes']!=signature:raise RuntimeError('Calculation code/config changed since frozen run; use a new run name')
        resources=json.loads(resource_path.read_text(encoding='utf-8'))
        return resources,manifest
    resources=load_resources(ROOT);resources.pop('project',None)
    catalog=json.loads((ROOT/'market-data/catalog/tianqin-index.json').read_text(encoding='utf-8'))
    rows=catalog.get('datasets',[])
    symbols={c['symbol'] for c in contracts};paths=set()
    for row in rows:
        if row.get('symbol') in symbols and row.get('frequency') in TIMEFRAMES and row.get('path'):
            paths.add(ROOT/row['path'])
    source_files={}
    for p in sorted(paths):
        st=p.stat();source_files[str(p.relative_to(ROOT))]={'size':st.st_size,'mtime_ns':st.st_mtime_ns,'sha256':digest(p)}
    manifest={'schema':'dual-universe-frozen-input/v1','created_at':now(),'computation_source_hashes':signature,
              'model_path':resources['model_path'],'model_sha256':resources['model_sha256'],
              'model_trained_at':resources['model'].get('trained_at'),'k_template_version':resources['k_bundle'].get('version'),
              'k_template_count':len(resources['k_bundle'].get('templates',[])),
              'production_config':json.loads((ROOT/'live_monitor_v2/config_v2.json').read_text(encoding='utf-8')),
              'contracts':contracts,'source_files':source_files,'timeframes':list(TIMEFRAMES)}
    save(resource_path,resources);save(manifest_path,manifest)
    return json.loads(resource_path.read_text(encoding='utf-8')),manifest


def table(mapping,modes=MODES):
    out=['| 策略 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |','|---|---:|---:|---:|---:|---:|---:|']
    f=lambda v:'—' if v is None else f'{v:.3f}'
    for mode in modes:
        s=mapping[mode];out.append(f"| {MODE_LABELS[mode]} | {s['count']} | {s['win_rate']*100:.1f}% | {s['avg_ret_pct']*100:.3f}% | {s['sum_ret_pct']*100:.2f}% | {f(s['profit_factor'])} | {f(s['payoff_ratio'])} |")
    return '\n'.join(out)


def build_report(result):
    main='V2_entry_causal_e08_exit';idx=result['universes']['indices_15'];specific=result['universes']['specific_6']
    pf=lambda s:'未定义' if s['profit_factor'] is None else f"{s['profit_factor']:.3f}"
    p6=idx['scopes']['production_6tf']['gross'][main]
    out=['# 独立全宇宙回测：V2真实入场与e08离场','',
         f"生成时间：{result['generated_at']}。指数可运行{idx['datasets']}/270数据集、{idx['bars']:,}根；具体合约覆盖{specific.get('covered_datasets',specific['datasets'])}/108，可运行{specific['datasets']}份、{specific['bars']:,}根。两个宇宙独立统计；被拒数据不进入策略结果分母。",'',
         f"**主结论：生产六周期的V2真实入场、因果化e08离场共{p6['count']}笔，胜率{p6['win_rate']*100:.1f}%，单笔均益{p6['avg_ret_pct']*100:.3f}%，毛PF {pf(p6)}。** 全18周期为研究扩展，不能称为当前生产监控覆盖。",'',
         '## 口径和可作出的判断','',
         '- 这是全新计算，未复用旧回测结果/候选缓存。模型与K模板在开始时冻结；模型训练时间晚于历史行情，模板也含事后创建的标注，因此是历史探索，不是时间样本外或可交易盈利证据。',
         '- V2正式入场直接调用当前 `live_monitor_v2.dual_signal_detector.signals_from_frame` 的行动级规则：A≥0.85或B；5m/10m→60m、15m/30m→240m严格同方向HTF；同柱双向冲突降级。没有使用上一轮Combo3的小周期A≥0.90。',
         '- 当前生产仅5m/15m/30m/60m/120m/240m六周期。10m虽有60m映射，但未被当前生产配置启用；1m/3m没有HTF映射，只按基础信号研究；1d及更大级别无配置HTF映射，均属假设扩展。它们单列且不混入生产主表。六个具体合约也不在生产15指数范围，属于独立交割合约研究。',
         '- 主表沿用e08经济退出规则：-5%价格止损；最高浮盈达到2%后保留50%浮盈；MA3反穿MA5。进入柱止损只用之前完整柱的最高浮盈；当柱收盘回撤/逆交叉等待之后可执行open。恰好2%时与旧代码一致，保留1%浮盈。',
         '- 主表因果化执行：只能在已确认收盘之后的后续open成交，open时钟不得早于信号close；等待入场遇gap/非法柱取消，不跨洞补单；持仓遇gap/非法柱冻结为未决；末尾无可执行open保留pending/未决，不按末bar close伪造平仓。',
         '- 原样对照直接调用只读 `engine.simulate_trades(..., exit_mode="default_plus_ma3x5")`，使用同一批V2信号。其名义下一行open、忽略标记gap、末端close强平及收盘退出末尾close回退均原样保留，并报告差异。原样对照不能一概声称真实时钟无前视。',
         '- 跨周期对齐使用UTC收盘时间。原始bar_start/bar_end直接优先使用；原生分钟周期按start+duration保守确认；原生日线按trading_date上海15:00。供应商日线午夜open为名义标签，历史时段仍review_required，不能宣称精确夜盘成交。',
         '- 毛表不含成本；5/10bps是统一往返价格成本假设，不代表具体合约真实费用。PF为盈利归一收益之和/亏损归一收益绝对和；无亏损时为null。收益相加不是账户复利；跨周期持仓并行，未施加组合资金约束。指数不可直接成交，具体合约也未包含乘数/保证金/换月与容量模型。',
         '- A且B事件计数、AND-only独立策略、严格HTF AND-only策略分别计算。AND-only从自己的空仓状态模拟，不是从并集成交记录按标签截取。低频样本不作有效性推断。','',
         '## 15指数：当前生产六周期主表','',table(idx['scopes']['production_6tf']['gross']),'',
         '### 六周期往返5bps','',table(idx['scopes']['production_6tf']['cost_5bps']),'',
         '### 六周期往返10bps','',table(idx['scopes']['production_6tf']['cost_10bps']),'',
         '## 15指数：18周期研究扩展','',table(idx['scopes']['all_18_research']['gross']),'',
         '## 15指数：与上一轮同口径八周期','',table(idx['scopes']['previous_8tf']['gross']),'',
         '## 非生产周期单列（指数）','']
    for sc in ('noise_1m_3m_no_mapping','extension_10m_with_htf','extension_daily_plus_no_mapping'):
        out.extend([f'### {sc}','',table(idx['scopes'][sc]['gross']),''])
    out.extend(['## 六个具体合约：18周期独立表','',table(specific['scopes']['all_18_research']['gross']),''])
    for universe in ('indices_15','specific_6'):
        u=result['universes'][universe]
        out.extend([f'## {universe} 按周期（毛收益）',''])
        for tf,mapping in u['by_timeframe'].items():out.extend([f'### {tf}','',table(mapping),''])
        out.extend([f'## {universe} 按品种（18周期毛收益）',''])
        for symbol,mapping in u['by_symbol'].items():out.extend([f'### {symbol}','',table(mapping),''])
    out.extend(['## 同柱双引擎事件与独立AND策略',''])
    for label,u in result['universes'].items():
        out.append(f"{label}：未加HTF的全18周期原始A∩B事件 **{u['raw_double_events']}** 次；生产六周期对应事件 **{u['raw_double_events_production_tf']}** 次。")
    out.extend(['','全部事件和独立策略逐笔数据位于 `trades.jsonl.gz`、`double_events.jsonl` 及每数据集gzip检查点。','',
                '## 对照与执行差异','',json.dumps(result['comparisons'],ensure_ascii=False,indent=2),'',
                '原样对照的端点强平、提前名义open与gap穿越计数和主表未决记录，见 `results.json` 的 execution_audit；不能把差异全归因于入场策略。','',
                '## 复现、恢复与证据','',
                '`PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B dual_engine_universe_backtest/run.py --workers 3`',
                '', '重复同一命令会复用本次已冻结输入及已完成检查点；源版本或计算源码变化时拒绝混用，须使用新run-name。旧回测文件、目录mtime及内容哈希在运行前后逐项检查，结果见 `protection_verification.json`。',
                '', '模型/模板与配置快照、每个源CSV身份及版本见运行目录 input_manifest.json；378个数据集的时段、来源、准入、时钟与诊断见 coverage.json。没有更改任何旧源文件或生产状态。'])
    return '\n'.join(out)+'\n'


def aggregate(job,contracts,manifest,partial=False):
    data=[]
    for c in contracts:
        slug=c['symbol'].replace('@','_').replace('.','_')
        for tf in TIMEFRAMES:
            path=job/'datasets'/slug/(tf+'.json.gz')
            if not path.exists():raise RuntimeError('missing dataset checkpoint: '+str(path))
            data.append(read_gzip(path))
    result={'schema':'dual-engine-universe/v1','generated_at':now(),'run_directory':str(job.relative_to(HERE)),
            'model':{k:manifest[k] for k in ('model_path','model_sha256','model_trained_at','k_template_version','k_template_count')},
            'universes':{},'comparisons':{},'execution_audit':{},'coverage':[],'research_only':True}
    groups={'indices_15':set(INDEX_SYMBOLS),'specific_6':set(SPECIFIC_SYMBOLS)}
    scopes={'all_18_research':set(TIMEFRAMES),'production_6tf':set(PRODUCTION_TFS),'previous_8tf':set(EIGHT_TFS),
            'noise_1m_3m_no_mapping':{'1m','3m'},'extension_10m_with_htf':{'10m'},
            'extension_daily_plus_no_mapping':set(TIMEFRAMES)-set(PRODUCTION_TFS)-{'1m','3m','10m'}}
    for label,symbols in groups.items():
        covered=[d for d in data if d['symbol'] in symbols]
        ds=[d for d in covered if d.get('status')!='not_admitted']
        blocked=[d for d in covered if d.get('status')=='not_admitted']
        def trades(m,tfs=None,sym=None):
            return [t for d in ds if (tfs is None or d['timeframe'] in tfs) and (sym is None or d['symbol']==sym) for t in d['modes'][m]['trades']]
        u={'datasets':len(ds),'bars':sum(d['bars'] for d in ds),'covered_datasets':len(covered),'covered_bars':sum(d['bars'] for d in covered),
           'rejected_datasets':len(blocked),'rejected_bars':sum(d['bars'] for d in blocked),'scopes':{},'by_timeframe':{},'by_symbol':{},
           'raw_double_events':sum(len(d['raw_double_events']) for d in ds),
           'raw_double_events_production_tf':sum(len(d['raw_double_events']) for d in ds if d['timeframe'] in PRODUCTION_TFS)}
        for scope,tfs in scopes.items():
            u['scopes'][scope]={key:{m:metrics(trades(m,tfs),cost) for m in MODES}
                                for key,cost in (('gross',0),('cost_5bps',5),('cost_10bps',10))}
        u['by_timeframe']={tf:{m:metrics(trades(m,{tf})) for m in MODES} for tf in TIMEFRAMES}
        u['by_symbol']={sym:{m:metrics(trades(m,sym=sym)) for m in MODES} for sym in sorted(symbols) if any(d['symbol']==sym for d in ds)}
        u['double_events_by_timeframe']={tf:sum(len(d['raw_double_events']) for d in ds if d['timeframe']==tf) for tf in TIMEFRAMES}
        u['double_events_by_symbol']={sym:sum(len(d['raw_double_events']) for d in ds if d['symbol']==sym) for sym in sorted(symbols)}
        result['universes'][label]=u
        result['execution_audit'][label]={}
        for m in MODES:
            allsim=[d['modes'][m] for d in ds]
            result['execution_audit'][label][m]={k:sum(len(s.get(k,[])) if isinstance(s.get(k,[]),list) else s.get(k,0) for s in allsim)
               for k in ('pending_entries','cancelled_entries','unresolved_positions','direction_conflicts_skipped','signals_ignored_during_position',
                         'legacy_entry_clock_violations','legacy_marked_gap_crossings','terminal_marks')}
    result['coverage']=[{k:v for k,v in d.items() if k not in ('modes','raw_double_events')} for d in data]
    old_path=ROOT/'e08_backtest/runs/2026-11-02_05_双引擎多周期/dual_engine_mtf_results.json'
    if old_path.exists():
        old=json.loads(old_path.read_text(encoding='utf-8'))
        oldstats=old['summary']['Combo_2_MTF_Highway_Filter'];newstats=result['universes']['indices_15']['scopes']['previous_8tf']['gross']['V2_entry_causal_e08_exit']
        result['comparisons']['prior_8tf_combo2']={'old':oldstats,'new':newstats,
             'same_frozen_model':old['resources']['model_sha256']==manifest['model_sha256'],
             'same_k_templates':old['resources']['k_template_version']==manifest['k_template_version'],
             'count_difference':newstats['count']-oldstats['count'],'sum_return_difference':newstats['sum_ret_pct']-oldstats['sum_ret_pct']}
    old_b_path=ROOT/'e08_backtest/runs/2026-10-30_03_天勤15品种/full_tianqin_15symbols_results.json'
    if old_b_path.exists():
        old=json.loads(old_b_path.read_text(encoding='utf-8'))
        result['comparisons']['original_e08_variant6']={'old_index_bars':old['total_bars_15_indices'],
             'old_index_stats':old['index_15_overall']['6_adaptive_depth_sync'],
             'new_index_bars':result['universes']['indices_15']['bars'],
             'new_index_stats':result['universes']['indices_15']['scopes']['all_18_research']['gross']['B_e08_legacy_exact_reference'],
             'note':'原B算法和原样离场；若行情版本/样本根数变化，不能把数值差异归因于策略。'}
    with gzip.open(job/'trades.jsonl.gz','wt',encoding='utf-8') as f:
        for d in data:
            for m,sim in d['modes'].items():
                for t in sim['trades']:f.write(json.dumps({'universe':'indices_15' if d['symbol'] in INDEX_SYMBOLS else 'specific_6','mode':m,'scope':d['scope'],**t},ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
    with (job/'double_events.jsonl').open('w',encoding='utf-8') as f:
        for d in data:
            for e in d['raw_double_events'] or []:f.write(json.dumps({'symbol':d['symbol'],'timeframe':d['timeframe'],'scope':d['scope'],**e},ensure_ascii=False,allow_nan=False)+'\n')
    save(job/'results.json',result);save(job/'coverage.json',result['coverage'])
    (job/'REPORT_双引擎全宇宙回测.md').write_text(build_report(result),encoding='utf-8')
    return result


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--workers',type=int,default=3);ap.add_argument('--run-name',default='full-universe-v1')
    ap.add_argument('--symbols',nargs='*');ap.add_argument('--max-bars',type=int,default=0)
    args=ap.parse_args()
    if Path(args.run_name).name!=args.run_name:ap.error('run-name must be a local name')
    if (args.symbols or args.max_bars) and args.run_name=='full-universe-v1':ap.error('small tests require a distinct run-name')
    ensure_baseline();job=HERE/'runs'/args.run_name;job.mkdir(parents=True,exist_ok=True)
    catalog={c['symbol']:c for c in data_adapter.contracts(ROOT) if c['source']=='Tianqin'}
    symbols=args.symbols or list(INDEX_SYMBOLS+SPECIFIC_SYMBOLS)
    contracts=[{**catalog[s],'contract_id':catalog[s]['id']} for s in symbols]
    if any(set(c['timeframes'])!=set(TIMEFRAMES) for c in contracts):raise RuntimeError('required full 18-period coverage missing')
    resources,manifest=frozen_setup(job,contracts);started=time.monotonic();done=[];errors=[]
    with ProcessPoolExecutor(max_workers=max(1,min(3,args.workers))) as pool:
        futures={pool.submit(run_symbol,c,resources,str(job),args.max_bars):c['symbol'] for c in contracts}
        for future in as_completed(futures):
            answer=future.result();done.append(answer);errors.extend(answer['errors'])
            save(job/'progress.json',{'updated_at':now(),'completed_symbols':len(done),'total_symbols':len(contracts),'results':done,'errors':errors})
            print(f"completed {answer['symbol']} ({len(done)}/{len(contracts)})",flush=True)
    if errors:
        from finalize import quality_placeholders
        rejected=quality_placeholders(job,contracts,errors)
        save(job/'quality_rejections.json',rejected)
    result=aggregate(job,contracts,manifest,partial=bool(args.symbols or args.max_bars))
    if not args.symbols and not args.max_bars:
        assert result['universes']['indices_15']['datasets']==270 and result['universes']['specific_6']['covered_datasets']==108
        assert result['universes']['indices_15']['bars']==1202827,result['universes']['indices_15']['bars']
        assert result['universes']['specific_6']['covered_bars']==268973,result['universes']['specific_6']['covered_bars']
    protection=verify();save(job/'protection_verification.json',protection)
    if not protection['unchanged']:raise RuntimeError('Protected e08 tree was changed')
    print(json.dumps({'output':str(job.relative_to(ROOT)),'elapsed_seconds':time.monotonic()-started,
                      'indices_bars':result['universes']['indices_15']['bars'],'specific_bars':result['universes']['specific_6']['bars'],
                      'e08_unchanged':protection['unchanged']},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
