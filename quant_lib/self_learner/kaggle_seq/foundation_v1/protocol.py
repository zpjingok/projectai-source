"""Pre-register design before fitting/smoke; no outer evaluation is executed."""
from .common import save
PROTOCOL={
 'version':'foundation_v1','status':'preregistered_engineering_only','data_max':'2024-12-31 Shanghai wall; B0 eval through 2023 only',
 'outer_folds':[{'id':f'outer_{year}','train_start':2016,'train_end':year-1,'test_year':year,'inner_folds':[{'train_start':2016,'train_end':inner-1,'validate_year':inner} for inner in range(2018,year)]} for year in range(2020,2025)],
 'training_only_operations':['pretraining','clustering','imputation','scaling','window selection','MA feature selection','gate fitting','action selection','calibration'],
 'purge':'training decision and actual outcome_end must be strictly before validation/test boundary; outcome_end missing is not fit-eligible; exclude shared wave groups; evaluation outcomes must end inside test year',
 'selection':'inner forward folds only; freeze selected configuration before outer test; no selecting using pooled outer results; final2024 never retroactively blind after inspection',
 'main_metric':{'name':'paired AUC increment vs frozen B0 on direction task','minimum_meaningful_increment':0.02,'origin':'prospective operational threshold, not estimated from outer outcomes'},
 'secondary_metrics':['Brier','log_loss','calibration by year','resolved/censored coverage','event count and wave count'],
 'minimum_samples':{'training_resolved':500,'evaluation_resolved_per_year':500,'each_class':100,'independent_wave_groups':100,'missing_gate':'INSUFFICIENT_EVIDENCE; never count censored/unresolved as failures'},
 'uncertainty':{'method':'paired wave-group bootstrap, 2000 draws, 95% CI; report per-year and aggregate','multiplicity':'all planned comparisons; Holm FWER 0.05; exploration labels remain exploration'},
 'planned_arms':{'representations':['B1','B2'],'fixed_reference':'B0 18D+84D; does not vary with MA layer/window','MA_layers':['M0','M1','M2','M3','M4'],'windows':[64,128,200,256,300,384],'candidate_count':60,'comparison_count':90,'selection_note':'60 B1/B2 layer/window candidates vs fixedB0, plus30 matched B2-vs-B1 comparisons; every seed/fold/rerun logged; no search executed here'},
 'stop_conditions':['any lookahead/mirror/scale/data-boundary failure: stop and invalidate affected output','fewer than sample minima: insufficient evidence, no champion','no inner-fold AUC increment >=0.02: no scale-up','paired lower 95% CI <=0 or multiplicity gate fails: no efficacy claim','material calibration degradation: pause promotion','reconstruction improves without downstream increment: stop enlarging model','maximum3 semantic hypothesis revisions; new name cannot reset revision counter'],
 'engineering_parameters':{'trigger':{'fast_ma':10,'slow_ma':20},'outcome':{'success_atr':1.8,'failure_atr':1.0,'max_bars':16,'quick_success_bars':4,'progress_before_failure_atr':0.5},'gate':{'top_k':2,'initialization':'equal score coefficients; untrained local smoke only'}},
 'causal_contract':'event available_at refers only to causal trigger features; outcome availability is separate outcome_end_ts; wave_id is retrospective dependency grouping, never a feature',
 'cohort_contract':'B0 direction audit uses exact WO04 rows after end>=383 and end+16<len(pre2024 frame). New MA-cross event library is a separate task/cohort; never compare its metrics to old B0 numbers.',
 'no_claims':['no cloud training','no trading backtest','no account efficacy','no actual independent-wave identification claim','no nested fold scores generated']}
def main():save('PROTOCOL.json',PROTOCOL)
if __name__=='__main__':main()
