"""Nested boundary mechanics; no folds are trained or evaluated by this module."""
import numpy as np
import pandas as pd

def wall_year(year):return int(pd.Timestamp(f'{year}-01-01').value//10**9)

def fold_masks(events,test_year,require_resolved=True):
    boundary=wall_year(test_year);end=wall_year(test_year+1)
    train=(events.decision_ts>=wall_year(2016))&(events.decision_ts<boundary)&(events.outcome_end_ts<boundary)&(events.available_at<=events.decision_ts)
    test=(events.decision_ts>=boundary)&(events.decision_ts<end)&(events.outcome_end_ts<end)&(events.available_at<=events.decision_ts)
    train &= events.outcome_end_ts.notna();test &= events.outcome_end_ts.notna()
    # Entire retrospective support groups excluded if shared across the boundary.
    test_groups=set(events.loc[(events.decision_ts>=boundary)&(events.decision_ts<end),'wave_id'])
    train &= ~events.wave_id.isin(test_groups)
    if require_resolved:
        train &= events.resolved_label.notna();test &= events.resolved_label.notna()
    return train.to_numpy(bool),test.to_numpy(bool)

def operation_scope(available_at,train_end):
    if np.any(np.asarray(available_at)>=int(train_end)):raise ValueError('fit/selection data cross training boundary')
    return True

def audit_nested(events):
    results=[]
    for year in range(2020,2025):
        train,test=fold_masks(events,year)
        assert not set(events.loc[train,'wave_id'])&set(events.loc[test,'wave_id'])
        result={'test_year':year,'train':int(train.sum()),'test':int(test.sum()),'train_outcomes_before_test':bool((events.loc[train,'outcome_end_ts']<wall_year(year)).all()),'wave_overlap':0,'fit_executed':False}
        results.append(result)
    return results
