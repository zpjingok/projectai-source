"""Coverage/warmup and refined inner-boundary audit, no additional fits."""
import json
import pandas as pd
from ..foundation_v1.validation import fold_masks,wall_year
from .inner import inner_folds
from .common import OUT,save

def main():
    e=pd.read_parquet(OUT/'event_library_features.parquet');coverage=[];warm=[];inner=[]
    for year in range(2020,2025):
        train,test=fold_masks(e,year);_,eligible=fold_masks(e,year,False);raw=(e.decision_ts>=wall_year(year))&(e.decision_ts<wall_year(year+1));resolved=e.resolved_label.notna()
        coverage.append({'year':year,'raw_calendar_events':int(raw.sum()),'raw_resolved':int((raw&resolved).sum()),'raw_resolved_coverage':float((raw&resolved).sum()/raw.sum()),'post_purge_eligible_events':int(eligible.sum()),'resolved_eligible':int(test.sum()),'eligible_coverage':float(test.sum()/eligible.sum()),'outcome_boundary_excluded':int(raw.sum()-eligible.sum())})
        for name,min_index in [('18D',262),('84D',128),('18D+84D',262)]:
            for split,mask in [('train',train),('test',test)]:warm.append({'year':year,'model':name,'split':split,'rows':int(mask.sum()),'full_history_bound_bars':min_index+1,'partial_history_rows':int(((e.end<min_index)&mask).sum()),'partial_history_rate':float(((e.end<min_index)&mask).sum()/mask.sum()),'processing':'preserve frozen library causal partial means, clipping and index clamping; no row removed; generic nonfinite imputation only if needed'})
        inner.extend(inner_folds(e,year))
    save('COVERAGE_WARMUP_AUDIT.json',{'coverage':coverage,'warmup':warm,'definition':'full-history sufficiency 18D263 includes250-bar ATR14 rank history;84D129 includes84 lookback +10 slow velocity lag +MA35 warmup','missing_nonfinite_is_distinct_from_partial_warmup':True})
    save('INNER_SPLITS_AUDIT.json',{'status':'PASS','folds':inner,'select_end':'inner validation year end, strictly within outer training','selection_executed':False})
if __name__=='__main__':main()
