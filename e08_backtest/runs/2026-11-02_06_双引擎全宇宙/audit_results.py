"""Audit all final slices, frozen source identities, costs, clocks and summaries."""
from __future__ import annotations
import os
os.environ['PYTHONDONTWRITEBYTECODE']='1'
import sys
sys.dont_write_bytecode=True
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import argparse
import copy
import gzip
import json
import math
from collections import Counter
from datetime import datetime,timezone
from engine_adapter import MODES,TIMEFRAMES,PRODUCTION_TFS,EIGHT_TFS,MODE_LABELS,read_gzip,metrics,digest
from run import INDEX_SYMBOLS,SPECIFIC_SYMBOLS,save,build_report
from guard import verify


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--run-name',default='full-universe-v1');args=ap.parse_args()
    if Path(args.run_name).name!=args.run_name:raise ValueError('invalid run name')
    job=HERE/'runs'/args.run_name
    result=json.loads((job/'results.json').read_text(encoding='utf-8'))
    manifest=json.loads((job/'input_manifest.json').read_text(encoding='utf-8'))
    resources=json.loads((job/'frozen_resources.json').read_text(encoding='utf-8'))
    assert result['model']['model_sha256']==manifest['model_sha256']==resources['model_sha256']
    assert result['model']['k_template_version']==manifest['k_template_version']==resources['k_bundle']['version']
    config=manifest['production_config']
    assert set(config['timeframes'])==set(PRODUCTION_TFS)
    assert {x['symbol'] for x in config['symbols']}==set(INDEX_SYMBOLS)
    assert config['htf_mapping']=={'5m':'60m','10m':'60m','15m':'240m','30m':'240m'}
    assert config['mtf_policy']=='strict_aligned' and config['aesthetic_threshold']==.85
    for name,checksum in manifest['computation_source_hashes'].items():assert digest(ROOT/name)==checksum,name
    source_count=0
    for rel,identity in manifest['source_files'].items():
        path=ROOT/rel;st=path.stat()
        assert st.st_size==identity['size'] and st.st_mtime_ns==identity['mtime_ns'],rel
        assert digest(path)==identity['sha256'],rel
        source_count+=1
    expected={(s,tf) for s in INDEX_SYMBOLS+SPECIFIC_SYMBOLS for tf in TIMEFRAMES}
    seen=set();used_paths=set();pools={};counts=Counter();events=[];coverage=[];clock_methods=Counter()
    latest_double=None;clock_violations=0;mtf_checks=0;rejections=[]
    for s in INDEX_SYMBOLS+SPECIFIC_SYMBOLS:
        slug=s.replace('@','_').replace('.','_')
        group='indices_15' if s in INDEX_SYMBOLS else 'specific_6'
        for tf in TIMEFRAMES:
            d=read_gzip(job/'datasets'/slug/(tf+'.json.gz'))
            assert (d['symbol'],d['timeframe'])==(s,tf)
            key=(s,tf);assert key not in seen;seen.add(key)
            assert d['checkpoint_token']['dataset_id']==d['dataset_id'] and d['checkpoint_token']['bars']==d['bars']
            assert sum(d['clock_audit'].values())==d['bars'],key
            assert d['clock_audit'].get('unknown_or_invalid_clock',0)==0,key
            clock_methods.update(d['clock_audit'])
            assert all(path in manifest['source_files'] for path in d['source_paths']),key
            used_paths.update(d['source_paths'])
            coverage.append({k:v for k,v in d.items() if k not in ('modes','raw_double_events')})
            if d.get('status')=='not_admitted':
                assert not d['research_admission']['allowed'] and d['raw_double_events'] is None
                assert all(v['signal_count'] is None and v['summary'] is None for v in d['modes'].values())
                rejections.append(d)
                continue
            assert d['research_admission']['allowed'],key
            assert d['modes']['AND_only_A_and_B']['signal_count']==len(d['raw_double_events'])
            assert d['modes']['V2_entry_causal_e08_exit']['signal_count']==d['modes']['V2_entry_legacy_exact_exit']['signal_count']
            assert d['modes']['V2_entry_causal_e08_exit']['signal_sources']==d['modes']['V2_entry_legacy_exact_exit']['signal_sources']
            assert d['modes']['AND_only_strict_HTF']['signal_count']<=d['modes']['AND_only_A_and_B']['signal_count']
            for e in d['raw_double_events']:
                assert e['a_score']>=.85 and e['signal_close_time'] is not None
                events.append({'universe':group,'symbol':s,'timeframe':tf,**e})
                if latest_double is None or e['signal_close_time']>latest_double['signal_close_time']:
                    latest_double={'universe':group,'symbol':s,'timeframe':tf,**e}
            for mode,sim in d['modes'].items():
                counts['mode_signal_batches']+=1
                assert sum(sim['signal_sources'].values())==sim['signal_count']
                for cost,keycost in ((0,'summary'),(5,'cost_5bps'),(10,'cost_10bps')):
                    stats=metrics(sim['trades'],cost)
                    for key,value in stats.items():
                        saved=sim[keycost][key]
                        if isinstance(value,float):assert math.isclose(value,saved,abs_tol=1e-10),(s,tf,mode,key)
                        else:assert value==saved,(s,tf,mode,key)
                last_exit=-1
                for t in sim['trades']:
                    counts['trade_records']+=1
                    assert t['entry_bar']>t['sig_bar'] and t['sig_bar']>=last_exit,(s,tf,mode)
                    last_exit=t['exit_bar']
                    expected_return=t['s']*(t['exit_price']-t['entry_price'])/t['entry_price']
                    # Legacy source rounds stored prices to 2 decimals while
                    # computing returns from unrounded source OHLC. Check at
                    # that documented precision; primary retains exact prices.
                    tol=((.005+.005*abs(t['exit_price'])/t['entry_price'])/max(t['entry_price']-.005,1e-12)+1e-12) if 'legacy' in mode else 1e-12
                    assert math.isclose(t['return_pct'],expected_return,abs_tol=tol),(s,tf,mode,t)
                    if 'legacy' not in mode:
                        assert t['entry_time']>=t['signal_close_time'],(s,tf,mode)
                        assert t['exit_time_kind'] in ('bar_open','intrabar_stop_interval')
                        assert (t['exit_time'] is not None)==(t['exit_time_kind']=='bar_open')
                    else:clock_violations+=bool(t['legacy_entry_before_confirmed_close'])
                    if mode in ('V2_entry_causal_e08_exit','V2_entry_legacy_exact_exit','AND_only_strict_HTF') and tf in ('5m','10m','15m','30m'):
                        ctx=t['mtf_context'];mtf_checks+=1
                        assert ctx['htf_aligned'] and ctx['htf_close_time']<=t['signal_close_time']
                        assert ctx['htf_trend_dir']==('long' if t['s']==1 else 'short')
                pools.setdefault((group,mode),[]).extend(sim['trades'])
    assert seen==expected and len(seen)==378
    assert used_paths==set(manifest['source_files']),{'unused':list(set(manifest['source_files'])-used_paths)}
    assert result['universes']['indices_15']['bars']==sum(d['bars'] for d in coverage if d['symbol'] in INDEX_SYMBOLS)==1202827
    assert len(rejections)==9 and sum(d['bars'] for d in rejections)==1067
    assert result['universes']['specific_6']['bars']==sum(d['bars'] for d in coverage if d['symbol'] in SPECIFIC_SYMBOLS and d.get('status')!='not_admitted')==267906
    assert result['universes']['specific_6']['covered_bars']==268973
    assert result['universes']['specific_6']['datasets']==99
    for group,u in result['universes'].items():
        for mode in MODES:
            for cost,costkey in ((0,'gross'),(5,'cost_5bps'),(10,'cost_10bps')):
                stats=metrics(pools[(group,mode)],cost);saved=u['scopes']['all_18_research'][costkey][mode]
                for key,value in stats.items():
                    if isinstance(value,float):assert math.isclose(value,saved[key],abs_tol=1e-9),(group,mode,key)
                    else:assert value==saved[key],(group,mode,key)
                for label,tfs in (('production_6tf',set(PRODUCTION_TFS)),('previous_8tf',set(EIGHT_TFS))):
                    scoped=metrics([t for t in pools[(group,mode)] if t['timeframe'] in tfs],cost)
                    assert scoped['count']==u['scopes'][label][costkey][mode]['count']
                    assert math.isclose(scoped['sum_ret_pct'],u['scopes'][label][costkey][mode]['sum_ret_pct'],abs_tol=1e-9)
    comparison=result['comparisons'].get('prior_8tf_combo2',{})
    if comparison.get('same_frozen_model') and comparison.get('same_k_templates'):
        assert comparison['count_difference']==0 and abs(comparison['sum_return_difference'])<1e-10,comparison
    protection=verify();assert protection['unchanged'],protection
    audit={'schema':'dual-universe-output-audit/v1','verified_at':datetime.now(timezone.utc).isoformat(),
           'covered_datasets':len(seen),'admitted_datasets':len(seen)-len(rejections),'rejected_datasets':len(rejections),
           'source_csv_identities_verified':source_count,
           'index_bars':1202827,'specific_contract_admitted_bars':267906,'specific_contract_covered_bars':268973,
           'rejected_bars':1067,'clock_methods_by_bar_count':dict(clock_methods),
           **counts,'mtf_trade_records_checked':mtf_checks,'legacy_entry_clock_violation_records':clock_violations,
           'protection':protection,'model_and_template_identity':'frozen_and_equal',
           'raw_double_events':len(events),'latest_real_double_event':latest_double,
           'audit_source_sha256':digest(Path(__file__))}
    result['output_audit']=audit
    result['quality_rejections']=[{k:d.get(k) for k in ('symbol','timeframe','bars','status','review_flags','research_admission','original_rejection')} for d in rejections]
    for group in ('indices_15','specific_6'):
        result['universes'][group]['raw_double_events_previous_8tf']=sum(e['universe']==group and e['timeframe'] in EIGHT_TFS for e in events)
    strict=[t for t in pools[('indices_15','AND_only_strict_HTF')] if t['timeframe'] in PRODUCTION_TFS]
    largest=max(strict,key=lambda t:t['return_pct']) if strict else None
    sensitivity={'definition':'remove one largest gross winner from the fixed production-six-TF strict-AND trade sample; diagnostic only, no retuning',
                 'full_sample':metrics(strict),'removed_trade':largest,
                 'without_largest_winner':metrics([t for t in strict if t is not largest]) if largest else metrics([])}
    result['sample_sensitivity']=sensitivity
    result['legacy_terminal_count_definition']='terminal_marks counts explicit exit_reason=end_of_data only; last-bar MA cross/profit-retrace close fallback retains its original reason and is not included'
    save(job/'results.json',result);save(job/'output_audit.json',audit);save(job/'protection_verification.json',protection)
    text=build_report(result)
    prefix=['## 先看三组独立结果：V2与AND各自模拟','',
            '毛胜率按单笔毛收益>0统计；5/10bps胜率按每笔扣除对应往返价格成本后净收益>0统计。成本只做逐笔后扣，不改变成交路径、止损价格或交易笔数；单笔均益和PF采用同一成本口径。AND未经过HTF的独立策略与正式V2条件不同。','']
    fm=lambda x:'—' if x is None else f'{x:.3f}'
    for name,group,scope in (('15指数：当前生产六周期','indices_15','production_6tf'),
                             ('15指数：全18周期研究扩展','indices_15','all_18_research'),
                             ('6具体合约：全18周期独立研究','specific_6','all_18_research')):
        prefix.extend([f'### {name}','','| 策略 | 往返成本 | 笔数 | 对应口径胜率 | 单笔均益 | PF |','|---|---:|---:|---:|---:|---:|'])
        for mode in ('V2_entry_causal_e08_exit','AND_only_A_and_B','AND_only_strict_HTF'):
            for cost,key in ((0,'gross'),(5,'cost_5bps'),(10,'cost_10bps')):
                st=result['universes'][group]['scopes'][scope][key][mode]
                prefix.append(f"| {MODE_LABELS[mode]} | {cost}bps | {st['count']} | {st['win_rate']*100:.1f}% | {st['avg_ret_pct']*100:.3f}% | {fm(st['profit_factor'])} |")
        prefix.append('')
    prefix.extend(['**原样e08末端计数的边界：** `terminal_marks`只数明确`end_of_data`；最后一根逆交叉或收盘回撤因无下一open而回退close时仍保留原reason，未计入该字段。因此不能将terminal_marks称为全部末端回补数量。原始每笔reason与时段均保留在分片/逐笔中。','',
                   f"**前轮25次的分母：** 本轮15指数相同八周期未加HTF的原始A∩B仍为{result['universes']['indices_15']['raw_double_events_previous_8tf']}次；扩展至18周期后为{result['universes']['indices_15']['raw_double_events']}次。六具体合约可用99数据集另有{result['universes']['specific_6']['raw_double_events']}次，不能混算为15指数事件。AND独立策略从自己的空仓开始模拟，结果与并集按标签抽样不同。",'',
                   '**质量边界：** 已覆盖378份源，但策略计算只使用369份：15指数270份/1,202,827根；6合约可用99份/267,906根。CZCE.OI701的9份日线及派生周期共1,067根被原始质量门拒绝，未计算信号/胜率/PF，不是“无信号”。其源标记missing_daily_dates与calendar_audit_status:review_required不在准入白名单；没有放宽准入。具体合约覆盖总量108份/268,973根只用于完整性核对，不作策略统计分母。','',
                   '当前主表在完整历史前缀上调用正式V2检测规则；没有重建真实网络延迟、每次SDK有限1800柱窗口、历史故障和守护进程cursor。规则一致不等于历史上已实际发出这些监控信号。',''])
    if largest:
        prefix.extend([f"**小样本敏感性：** 生产六周期严格HTF AND独立策略共{sensitivity['full_sample']['count']}笔，毛PF {fm(sensitivity['full_sample']['profit_factor'])}；仅剔除最大盈利一笔（{largest['symbol']} {largest['timeframe']}、毛收益{largest['return_pct']*100:.4f}%）后，剩余{sensitivity['without_largest_winner']['count']}笔毛PF {fm(sensitivity['without_largest_winner']['profit_factor'])}。这是固定样本敏感性，不是改规则；高PF不能替代样本量。",''])
    first,rest=text.split('\n',1);text=first+'\n\n'+'\n'.join(prefix)+'\n'+rest
    text+='\n## 被拒源明细（未进入策略分母）\n\n| 合约 | 周期 | 未评估根数 | 原因 |\n|---|---|---:|---|\n'
    for d in rejections:text+=f"| {d['symbol']} | {d['timeframe']} | {d['bars']} | missing_daily_dates；calendar_audit_status:review_required；unapproved_review_flags |\n"
    text+='\n## 完整输出核对\n\n'+f"覆盖378份唯一源，其中369份完成策略计算、9份质量拒绝；{source_count}份源CSV身份及全部时钟核对通过。逐笔记录{counts['trade_records']}条，HTF平仓记录{mtf_checks}条。模型与模板冻结身份一致，旧e08文件及目录mtime/字节/摘要完全不变。详细检查见 `output_audit.json`。\n"
    (job/'REPORT_双引擎全宇宙回测.md').write_text(text,encoding='utf-8')
    print(json.dumps({'datasets':len(seen),'source_files':source_count,'trades':counts['trade_records'],'raw_double_events':len(events),
                      'index_double_events':result['universes']['indices_15']['raw_double_events'],
                      'specific_double_events':result['universes']['specific_6']['raw_double_events'],
                      'e08_unchanged':True},ensure_ascii=False))


if __name__=='__main__':main()
