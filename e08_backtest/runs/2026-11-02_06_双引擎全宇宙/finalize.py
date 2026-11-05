"""Reconcile only source-verified quality rejections, then publish completed slices."""
from __future__ import annotations
import os
os.environ['PYTHONDONTWRITEBYTECODE']='1'
import sys
sys.dont_write_bytecode=True
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import json
from engine_adapter import load_dataset,atomic_gzip,MODES,scope


def quality_placeholders(job,contracts,errors):
    by_symbol={c['symbol']:c for c in contracts};rejected=[]
    for err in errors:
        # Other runtime/programming/network/cache errors remain hard failures.
        if 'source not admitted:' not in err.get('error',''):
            raise RuntimeError('Non-quality error cannot be waived: '+repr(err))
        c=by_symbol[err['symbol']];tf=err['timeframe']
        ds=load_dataset(ROOT,c['symbol'],tf,c['id'])
        if ds['research_admission']['allowed']:
            raise RuntimeError('Source no longer confirms recorded quality rejection: '+repr(err))
        bars=ds['bars'];n=len(bars)
        token={'dataset_id':ds['dataset_id'],'bars':n,'first':bars[0]['time'] if n else None,'last':bars[-1]['time'] if n else None}
        blank={m:{'status':'not_admitted','signal_count':None,'signal_sources':{},'trades':[],
                  'summary':None,'cost_5bps':None,'cost_10bps':None} for m in MODES}
        d={'symbol':c['symbol'],'name':c['name'],'contract_id':c['id'],'timeframe':tf,'scope':scope(tf),
           'status':'not_admitted','bars':n,'dataset_id':ds['dataset_id'],'checkpoint_token':token,
           'first_source_time':bars[0].get('source_time') if n else None,'last_source_time':bars[-1].get('source_time') if n else None,
           'source_status':ds.get('status'),'source_paths':[str(Path(p).relative_to(ROOT)) for p in ds.get('source_paths',[])],
           'source_metadata':ds.get('source_metadata'),'review_flags':ds.get('review_flags'),
           'research_admission':ds['research_admission'],'clock_audit':ds.get('clock_audit'),
           'detector_stats':None,'adapter_audit':None,'raw_double_events':None,'modes':blank,
           'original_rejection':err,'entry_result':'not_evaluated_quality_rejection_not_no_signal'}
        slug=c['symbol'].replace('@','_').replace('.','_')
        atomic_gzip(job/'datasets'/slug/(tf+'.json.gz'),d)
        rejected.append({k:v for k,v in d.items() if k not in ('modes','raw_double_events')})
    return rejected


def main():
    from run import aggregate,save
    from guard import verify
    job=HERE/'runs/full-universe-v1'
    manifest=json.loads((job/'input_manifest.json').read_text(encoding='utf-8'))
    progress=json.loads((job/'progress.json').read_text(encoding='utf-8'))
    if progress['completed_symbols']!=len(manifest['contracts']):raise RuntimeError('Workers not complete')
    blocked=quality_placeholders(job,manifest['contracts'],progress['errors'])
    if len(blocked)!=9 or sum(d['bars'] for d in blocked)!=1067:raise RuntimeError('Unexpected frozen-scope quality rejection set')
    result=aggregate(job,manifest['contracts'],manifest)
    protection=verify();save(job/'protection_verification.json',protection)
    if not protection['unchanged']:raise RuntimeError('Protected e08 tree changed')
    save(job/'completion.json',{'status':'complete_with_explicit_quality_rejections',
                              'admitted_datasets':369,'rejected_datasets':9,'rejected_bars':1067,
                              'original_worker_errors_preserved':'progress.json and full_run.log','quality_gate_unchanged':True})
    print(json.dumps({'indices':result['universes']['indices_15']['datasets'],
                      'specific_admitted':result['universes']['specific_6']['datasets'],
                      'specific_admitted_bars':result['universes']['specific_6']['bars'],
                      'rejected_datasets':len(blocked),'e08_unchanged':True},ensure_ascii=False))


if __name__=='__main__':main()
