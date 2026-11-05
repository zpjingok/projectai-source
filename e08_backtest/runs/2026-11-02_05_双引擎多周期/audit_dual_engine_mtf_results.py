"""Validate completed experiment arithmetic/clocks and summarize real resonance.

Writes only the new experiment's JSON/report, never source or production data.
The latest reproducible example is selected from actual union-mode trades;
it is not asserted to be the latest unfilled/dropped event in the full universe.
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
import json
import math
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dual_engine import ROOT,load_resources,load_dataset,detect_frame
from dual_simulation import summarize
from run_dual_engine_mtf_backtest import MODES,EXPECTED_SYMBOLS,TIMEFRAMES,report as render_report


def main():
    path=Path(__file__).resolve().parent/'dual_engine_mtf_results.json'
    data=json.loads(path.read_text(encoding='utf-8'))
    assert not data['errors'],data['errors']
    expected={(s,tf) for s in EXPECTED_SYMBOLS for tf in TIMEFRAMES}
    actual=[(c['symbol'],c['timeframe']) for c in data['coverage']]
    assert len(actual)==120 and set(actual)==expected and len(set(actual))==120
    assert data['completed_datasets']==120
    assert sum(c['bars'] for c in data['coverage'])==data['total_bars']
    resonance_by_symbol=Counter();resonance_by_tf=Counter();resonance_by_dataset=[]
    for cov in data['coverage']:
        count=cov['events_by_source_tier'].get('double_resonance/tier1_action',0)
        resonance_by_symbol[cov['symbol']]+=count;resonance_by_tf[cov['timeframe']]+=count
        resonance_by_dataset.append({'symbol':cov['symbol'],'timeframe':cov['timeframe'],'action_event_count':count})
    mode_source_counts={m:Counter() for m in MODES}
    pool={m:[] for m in MODES};latest_candidates=[];checked=0;checked_mtf=0
    for dataset in data['datasets']:
        for tf,variants in dataset['by_timeframe'].items():
            assert variants[MODES[2]]['signal_count'] <= variants[MODES[0]]['signal_count']+variants[MODES[1]]['signal_count']
            assert variants[MODES[4]]['signal_count']<=variants[MODES[3]]['signal_count']<=variants[MODES[2]]['signal_count']
            if tf not in ('5m','10m','15m','30m'):
                assert variants[MODES[2]]['trades']==variants[MODES[3]]['trades']==variants[MODES[4]]['trades']
            for mode,sim in variants.items():
                mode_source_counts[mode].update(sim['signal_sources'])
                assert sum(sim['signal_sources'].values())==sim['signal_count']
                previous_exit=-1
                for trade in sim['trades']:
                    checked+=1
                    assert trade['entry_time']>=trade['signal_close_time']
                    assert trade['entry_bar']>trade['sig_bar']
                    assert trade['sig_bar']>=previous_exit
                    previous_exit=trade['exit_bar']
                    assert math.isclose(trade['return_pct'],trade['s']*(trade['exit_price']-trade['entry_price'])/trade['entry_price'],abs_tol=1e-12)
                    if trade['exit_time_kind']=='bar_open':assert trade['exit_time'] is not None
                    else:assert trade['exit_time'] is None and len(trade['exit_time_interval'])==2
                    if mode in MODES[3:] and tf in ('5m','10m','15m','30m'):
                        ctx=trade['mtf_context'];checked_mtf+=1
                        assert ctx['htf_aligned'] and ctx['htf_close_time']<=trade['signal_close_time']
                        assert ctx['htf_trend_dir']==('long' if trade['s']==1 else 'short')
                    pool[mode].append(trade)
                    if mode==MODES[2] and trade['engine_source']=='double_resonance':latest_candidates.append(trade)
                for pos in sim['unresolved_positions']:
                    assert pos['entry_time']>=pos['signal_close_time']
    for mode,trades in pool.items():
        stats=summarize(trades)
        for k,v in stats.items():
            saved=data['summary'][mode][k]
            if isinstance(v,float):assert math.isclose(v,saved,abs_tol=1e-10)
            else:assert v==saved
        for cost,variants in data['cost_sensitivity'].items():
            expected_sum=stats['sum_ret_pct']-stats['count']*float(cost)/10000
            assert math.isclose(expected_sum,variants[mode]['sum_ret_pct'],abs_tol=1e-9)
    latest=max(latest_candidates,key=lambda t:t['signal_close_time']) if latest_candidates else None
    verified=None
    if latest:
        resources=load_resources()
        assert resources['model_sha256']==data['resources']['model_sha256'],'Model changed since experiment'
        assert resources['k_bundle']['version']==data['resources']['k_template_version'],'Templates changed since experiment'
        ds=load_dataset(ROOT,latest['symbol'],latest['timeframe'])
        ds['bars']=ds['bars'][:latest['sig_bar']+1]
        f=detect_frame(ds,resources,True)
        event=f['events'][(latest['sig_bar'],latest['s'])]
        assert event['a_action'] and event['b_action']
        assert event['engine_source']=='double_resonance'
        assert event['bar_close_time']==latest['signal_close_time']
        verified={'selection_scope':'latest_double_resonance_executed_in_union_mode',
                  'symbol':latest['symbol'],'timeframe':latest['timeframe'],'signal_index':latest['sig_bar'],
                  'source_time':ds['bars'][-1].get('source_time'),'signal_close_time':event['bar_close_time'],
                  'signal_close_utc':datetime.fromtimestamp(event['bar_close_time'],timezone.utc).isoformat(),
                  'direction':event['direction'],'aesthetic_metrics':event['aesthetic_metrics'],
                  'e08_metrics':event['e08_metrics'],'candidate':event['candidate'],'verified_by_full_prefix':True,
                  'model_sha256':resources['model_sha256'],'k_template_version':resources['k_bundle']['version']}
    data['resonance_summary']={'definition':'same completed bar and same direction; both A V5 action>=0.85 and existing B variant6 action true; before MTF filtering/position suppression',
                               'total_action_events':sum(resonance_by_symbol.values()),
                               'by_symbol':dict(resonance_by_symbol),'by_timeframe':dict(resonance_by_tf),
                               'by_dataset':resonance_by_dataset,
                               'post_mode_signal_sources':{m:dict(c) for m,c in mode_source_counts.items()},
                               'latest_verified_executed_example':verified}
    data['execution_buckets']={bucket:{m:summarize([t for t in pool[m] if t['timeframe'] in tfs]) for m in MODES}
                               for bucket,tfs in {'small_5m_30m':{'5m','10m','15m','30m'},
                                                 'large_60m_1d':{'60m','120m','240m','1d'}}.items()}
    data['independent_output_audit']={'checked_closed_trades_across_five_modes':checked,
                                     'checked_mtf_closed_trades':checked_mtf,'unique_datasets':120,
                                     'clock_arithmetic_summary_and_cost_checks':'passed',
                                     'verified_at':datetime.now(timezone.utc).isoformat()}
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    json.loads(path.read_text(encoding='utf-8'))
    report=Path(__file__).resolve().parent/'README_回测报告_双引擎与多周期联立.md'
    marker='\n## 真实同柱双引擎共振与输出核对\n'
    text=render_report(data)+marker+'\n'
    text+=f"共检测到 **{sum(resonance_by_symbol.values())}** 个同柱同方向双引擎行动事件（未加MTF及持仓抑制）。该数不能与双引擎已成交笔数混同。\n\n"
    text+='| 周期 | 双引擎行动事件 |\n|---|---:|\n'
    text+='\n'.join(f'| {tf} | {resonance_by_tf[tf]} |' for tf in TIMEFRAMES)+'\n\n'
    text+='| 品种 | 双引擎行动事件 |\n|---|---:|\n'
    text+='\n'.join(f'| {s} | {resonance_by_symbol[s]} |' for s in EXPECTED_SYMBOLS)+'\n\n'
    if verified:
        text+=f"并集模式已成交记录中最近的真实共振示例：`{verified['symbol']}` `{verified['timeframe']}`，源柱 `{verified['source_time']}`，方向 `{verified['direction']}`。已用该数据集到当柱为止的完整前缀重新核对，A与B均真，V5分 `{verified['aesthetic_metrics']['v5_score']:.6f}`。它是已成交记录中最近的一例；未声称为所有未成交信号中最近。\n\n"
    text+=f"独立输出核对通过：120个唯一数据集、五模式共{checked}条平仓记录、其中{checked_mtf}条小周期MTF平仓记录；逐笔入场不早于判定时钟、HTF关闭不晚于小周期判定、方向、收益公式、汇总及成本敏感性一致。盘内止损没有虚构精确秒。\n"
    report.write_text(text,encoding='utf-8')
    print(json.dumps({'audit':data['independent_output_audit'],'resonance_events':sum(resonance_by_symbol.values()),
                      'latest_example':{k:verified[k] for k in ('symbol','timeframe','source_time','direction')} if verified else None},ensure_ascii=False))


if __name__=='__main__':main()
