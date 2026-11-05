"""Isolated real historical double event through production V2 read APIs."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
HERE=ROOT/'runtime/tests/dual-engine-v2-20261102/historical-double'
sys.path.insert(0,str(ROOT))
import json
import threading
from datetime import datetime,timezone
from urllib.request import build_opener,ProxyHandler
from e08_backtest.dual_engine import load_resources,load_dataset,detect_frame
from live_monitor_v2.monitor_daemon_v2 import process_frames
from live_monitor_v2.paper_ledger_v2 import PaperLedger
from live_monitor_v2.web_server_v2 import Workbench,MonitorHTTPServer


def save(name,value):
    (HERE/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')


def main():
    HERE.mkdir(parents=True,exist_ok=True)
    result=json.loads((Path(__file__).resolve().parent/'dual_engine_mtf_results.json').read_text(encoding='utf-8'))
    target=result['resonance_summary']['latest_verified_executed_example']
    resources=load_resources(ROOT)
    assert resources['model_sha256']==result['resources']['model_sha256']
    assert resources['k_bundle']['version']==result['resources']['k_template_version']
    small=load_dataset(ROOT,target['symbol'],target['timeframe'])
    small['bars']=small['bars'][:target['signal_index']+1]
    cutoff=target['signal_close_time']
    assert small['bars'][-1]['bar_close_time']==cutoff
    htf=load_dataset(ROOT,target['symbol'],'60m')
    htf['bars']=[r for r in htf['bars'] if r.get('bar_close_time') is not None and r['bar_close_time']<=cutoff]
    assert htf['bars'] and max(r['bar_close_time'] for r in htf['bars'])<=cutoff
    for ds in (small,htf):
        ds['model_provenance']={k:resources[k] for k in ('model_path','model_sha256')}
    frames={(target['symbol'],'5m'):detect_frame(small,resources,True),
            (target['symbol'],'60m'):detect_frame(htf,resources,True)}
    item={'symbol':target['symbol'],'contract_id':f"tianqin:{target['symbol']}",'name':'沪镍加权指数'}
    cfg={'symbols':[item],'timeframes':['5m'],'htf_mapping':{'5m':'60m'},'expected_slots_count':1}
    ledger=PaperLedger(HERE/'state')
    heartbeat=process_frames(cfg,ledger,frames,lookback_bars=1,mode='isolated_historical_double_case')
    signals=ledger.load_signals()
    assert len(signals)==1,[(s['engine_source'],s['signal_source_time']) for s in signals]
    signal=signals[0]
    assert signal['engine_source']=='double_resonance'
    assert signal['signal_source_time']==target['source_time']
    assert signal['signal_close_time']==cutoff
    workbench=Workbench(ROOT,HERE/'state')
    server=MonitorHTTPServer(('127.0.0.1',0),workbench)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        origin=f'http://127.0.0.1:{server.server_address[1]}'
        opener=build_opener(ProxyHandler({}))
        with opener.open(origin+'/api/live-monitor-v2/summary',timeout=10) as resp:
            summary_status=resp.status;summary=json.load(resp)
        summary.pop('csrf_token',None)
        with opener.open(origin+'/api/live-monitor-v2/signals/'+signal['signal_id'],timeout=10) as resp:
            detail_status=resp.status;detail=json.load(resp)
    finally:
        server.shutdown();thread.join(timeout=5);server.server_close()
    assert summary_status==detail_status==200
    assert len(detail['bars'])==300 and len(detail['ma'])==9
    assert {m['period'] for m in detail['ma_meta']}=={3,5,10,20,35,50,60,120,168}
    assert all(len(values)==300 for values in detail['ma'].values())
    assert all(r['bar_close_time']<=cutoff for r in detail['bars'])
    assert detail['bars'][-1]['bar_close_time']==detail['signal']['signal_close_time']==cutoff
    ctx=detail['signal']['mtf_context']
    assert ctx['htf_close_time']<=cutoff
    expected_tier='tier1_action' if ctx['htf_aligned'] else 'tier2_watch'
    assert detail['signal']['tier']==expected_tier
    evidence={'schema':'real-historical-double-case/v1','isolated_from_formal_replay':True,
              'reproduction_script':'e08_backtest/run_historical_double_v2_case.py',
              'formal_state_touched':False,'market':'KQ.i@SHFE.ni','timeframe':'5m',
              'asof_utc':datetime.fromtimestamp(cutoff,timezone.utc).isoformat(),
              'signal_source_time':target['source_time'],'signal_close_time':cutoff,
              'engine_source':signal['engine_source'],'tier':signal['tier'],
              'veto_reasons':signal['veto_reasons'],'mtf_context':ctx,
              'aesthetic_metrics':signal['aesthetic_metrics'],'e08_metrics':signal['e08_metrics'],
              'snapshot_bar_count':len(detail['bars']),'ma_count':len(detail['ma']),
              'ma_point_counts':{k:len(v) for k,v in detail['ma'].items()},
              'http_statuses':{'summary':summary_status,'detail':detail_status},
              'small_prefix_bar_count':len(small['bars']),'htf_completed_prefix_bar_count':len(htf['bars']),
              'signal_id':signal['signal_id'],'model_provenance':small['model_provenance'],
              'k_template_version':resources['k_bundle']['version'],
              'paper_positions':{k:len(v) for k,v in ledger.load_positions().items() if isinstance(v,list)}}
    save('summary-api.json',summary);save('detail-api.json',detail);save('evidence.json',evidence)
    print(json.dumps({k:evidence[k] for k in ('engine_source','tier','veto_reasons','asof_utc','snapshot_bar_count','ma_count','http_statuses','mtf_context')},ensure_ascii=False))


if __name__=='__main__':main()
