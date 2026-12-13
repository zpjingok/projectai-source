"""Save nested split counts and attempt records; no nested model fitting."""
import json
import pandas as pd
from .common import ROOT,OUT,save,sha
from .protocol import PROTOCOL
from .validation import audit_nested,wall_year,fold_masks
from .ledger import TrialLedger,FAMILIES

def main():
    save('PROTOCOL.json',PROTOCOL)
    e=pd.read_parquet(OUT/'event_library.parquet');folds=audit_nested(e);save('NESTED_SPLITS.json',{'status':'PASS','folds':folds,'metrics_evaluated':False,'note':'row counts/purge diagnostics only, not outer-fold scores'})
    path=OUT/'ATTEMPT_LEDGER.jsonl'
    if path.exists():raise RuntimeError('attempt ledger exists; never overwrite')
    ledger=TrialLedger(path,ROOT/'runs/evolution_ledger.jsonl')
    reference={'protocol':'foundation_v1','train_end':2021,'direction_horizon':12,'C':1,'hypothesis':'same frozen cohort and preprocessing reproduce reference probabilities'}
    for arm in ('18D','84D','18D+84D'):ledger.append(family='baseline_engineering',alias=arm,config=reference,candidate={'feature_arm':arm},status='PASS',kind='executed')
    ledger.append(family='baseline_engineering',alias='WO04_vs_original_end_filter',config=reference,status='COHORT_DIFFERENCE_EXPLAINED',kind='diagnostic',reason='WO04 16bar eligibility drops3 late2023 events; old12bar label remains valid; both metrics reported')
    ledger.append(family='event_schema_engineering',alias='MA10_20_cross_complete_risk_set',config=PROTOCOL['engineering_parameters']['outcome'],status='PASS',kind='executed')
    for layer in ('M0','M1','M2','M3','M4'):
        for window in (64,128,200,256,300,384):ledger.append(family='ablation_engineering',alias=f'{layer}_W{window}',config={'channel_design':'foundation_v1'},candidate={'layer':layer,'window':window},status='PASS',kind='feature_smoke',reason='shape and same endpoint checked on six files, no optimizer/model fitting')
    semantic={'hypothesis':'MA expression improves direction-task representation relative to fixed B0','main_metric':PROTOCOL['main_metric'],'data_max':'2024-12-31','protocol':'foundation_v1'}
    for rep in ('B1','B2'):
        for layer in ('M0','M1','M2','M3','M4'):
            for window in (64,128,200,256,300,384):ledger.append(family='representation_increment',alias=f'{rep}_{layer}_W{window}',config=semantic,candidate={'representation':rep,'layer':layer,'window':window},status='PLANNED_NOT_RUN',kind='candidate')
    for fold in folds:ledger.append(family='validation_engineering',alias=f"outer_{fold['test_year']}",config={'protocol':'five_forward_nested_folds_v1'},candidate={'test_year':fold['test_year']},status='SPLIT_CHECK_ONLY',kind='engineering',reason='no outer evaluation metric or fitting executed')
    # Replays performed during implementation are recorded as separate engineering attempts, not hidden by aliasing.
    for arm in ('18D','84D','18D+84D'):
        ledger.append(family='baseline_engineering',alias=arm+'_initial_replay',config=reference,candidate={'feature_arm':arm,'execution':'initial before cohort discrepancy diagnostics'},status='PASS_REPEATED_ENGINEERING',kind='executed',reason='same fit config, no tuning')
    for layer in ('M0','M1','M2','M3','M4'):
        for window in (64,128,200,256,300,384):
            ledger.append(family='ablation_engineering',alias=f'{layer}_W{window}_initial_smoke',config={'channel_design':'foundation_v1'},candidate={'layer':layer,'window':window},status='PASS_REPEATED_ENGINEERING',kind='feature_smoke',reason='same numeric features;603-bar dependency documentation corrected')
    save('LEDGER_SUMMARY.json',{'status':'PASS','rows':len(ledger.records()),'status_counts':pd.Series([r['status'] for r in ledger.records()]).value_counts().to_dict(),'canonical_families':FAMILIES,'global_mirror':'runs/evolution_ledger.jsonl','max_semantic_revisions':3,'variant_not_revision':'pre-registered layer/window variants live in candidate field; changing canonical hypothesis/config consumes a revision; aliases do not reset count','code_adapter_gate':'M2-M4 cannot reuse original33-channel mirror/mask blindly; no GPU training authorized'})
if __name__=='__main__':main()
