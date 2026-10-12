"""Compare real process-rule matcher outputs on complete and anchor-truncated prefixes."""
from __future__ import annotations
import json, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[1]
STRATEGY=PROJECT/'STR-V2-0006_入场研究_S2-M35M60'
sys.path.insert(0,str(PROJECT.parent/'research-ui'))
from process_rule_engine import scan_dataset, validate_rule
from snapshot_resolver import load_verified_snapshot

def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def sig(hit):
    return {
        'signal_time':hit.get('signal_time'), 'signal_source_time':hit.get('signal_source_time'),
        'signal_index':hit.get('signal_index'), 'direction':hit.get('direction'),
        'overall_range':hit.get('overall_range'),
        'process_stages':[{k:s.get(k) for k in ('id','name','box','conditions_evaluated','failures')} for s in hit.get('process_stages',[])],
        'component_results':hit.get('component_results')
    }
def main():
    rule=validate_rule(read(HERE/'候选规则.json')['rule'])
    receipt=read(HERE/'平台验收'/'official-development-runs.json')
    samples={sid:read(STRATEGY/'系统记录'/'samples'/f'{sid}.json') for sid in ('S-0001','S-0002','S-0003')}
    evidence=[]
    for run in receipt['runs']:
        sid=run['sample_id']; sample=samples[sid]
        if run.get('status')!='completed' or run.get('engine_version')!='process-rule-engine/v1.1':
            raise SystemExit(f'unexpected official development run for {sid}')
        manifest=read(run['manifest_path'])
        official=read(run['matches_path'])
        if manifest.get('run_id')!=run['run_id'] or manifest.get('rule_id')!=rule['rule_id'] or manifest.get('rule_version')!=rule['version']:
            raise SystemExit(f'official run metadata does not match current candidate: {sid}')
        resolved,snapshot=load_verified_snapshot(PROJECT.parent,STRATEGY,sample)
        if snapshot.get('dataset_id')!=run.get('dataset_id') or snapshot.get('timeframe')!=run.get('timeframe'):
            raise SystemExit(f'official run snapshot identity mismatch: {sid}')
        bars=snapshot['bars']; anchor=sample['decision_time']
        ai=next((i for i,b in enumerate(bars) if b.get('time')==anchor),None)
        if ai is None: raise SystemExit(f'anchor does not identify a frozen complete bar: {sid}')
        lo=manifest['from_time']
        full_hits,full_errors=scan_dataset(rule,snapshot,from_time=lo,to_time=anchor,quality_context={'admitted':True})
        prefix={**snapshot,'bars':bars[:ai+1]}
        if isinstance(snapshot.get('conflicts'),list):
            prefix['conflicts']=[c for c in snapshot['conflicts'] if c.get('time') is not None and c['time']<=anchor]
        prefix_hits,prefix_errors=scan_dataset(rule,prefix,from_time=lo,to_time=anchor,quality_context={'admitted':True})
        if full_errors or prefix_errors: raise SystemExit(f'matcher returned errors for {sid}: {full_errors or prefix_errors}')
        full_sig=[sig(h) for h in full_hits if h['signal_time']<=anchor]
        prefix_sig=[sig(h) for h in prefix_hits if h['signal_time']<=anchor]
        official_sig=[sig(h) for h in official if h['signal_time']<=anchor]
        agrees=(full_sig==prefix_sig==official_sig)
        evidence.append({
            'sample_id':sid,'revision':sample.get('revision'),'timeframe':run['timeframe'],
            'dataset_id':run['dataset_id'],'verified_snapshot_path':str(resolved),
            'official_run_id':run['run_id'],'engine_version':manifest['engine_version'],
            'official_from_time':lo,'full_dataset_rows':len(bars),'anchor_index':ai,'anchor_time_key':anchor,
            'anchor_source_time':bars[ai].get('source_time'),'prefix_rows':ai+1,
            'official_hits_through_anchor':[{'signal_time':h['signal_time'],'signal_source_time':h.get('signal_source_time'),'signal_index':h['signal_index']} for h in official if h['signal_time']<=anchor],
            'full_scan_hits_through_anchor':[{'signal_time':h['signal_time'],'signal_source_time':h.get('signal_source_time'),'signal_index':h['signal_index']} for h in full_hits if h['signal_time']<=anchor],
            'prefix_scan_hits_through_anchor':[{'signal_time':h['signal_time'],'signal_source_time':h.get('signal_source_time'),'signal_index':h['signal_index']} for h in prefix_hits if h['signal_time']<=anchor],
            'full_equals_prefix_equals_official_through_anchor':agrees,
            'compared_complete_stage_boxes_conditions_and_values':True
        })
        if not agrees: raise SystemExit(f'prefix signal mismatch for {sid}')
    result={'schema':'str-v2-0006.prefix-causality/v1','rule_id':rule['rule_id'],'rule_version':rule['version'],
            'matcher':'research-ui/process_rule_engine.scan_dataset','engine_version':'process-rule-engine/v1.1',
            'method':'For each selected sample, scan the verified full frozen snapshot with output bounded by the official development from_time and user decision bar; then scan the same snapshot truncated after that bar. Compare all matched signals through the decision bar, including complete stage boxes, evaluated feature values and booleans, to each other and to the completed official Store run.',
            'samples':evidence,'all_three_prefix_checks_passed':all(x['full_equals_prefix_equals_official_through_anchor'] for x in evidence),
            'limitations':['This is an implementation causality check on three development samples, not an independent test, accuracy estimate, or proof of market predictiveness.','Only official development scan scopes and each sample decision-time prefix are compared.']}
    out=HERE/'S2-M35M60_prefix_causality.json';out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'wrote {out}; samples={len(evidence)}; passed={result["all_three_prefix_checks_passed"]}')
if __name__=='__main__':main()
