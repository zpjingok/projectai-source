"""Auditable nested inner boundaries; no action/window/hyperparameter selection executed."""
from ..foundation_v1.validation import fold_masks,wall_year

def inner_folds(events,outer_year):
    # Eligibility for any training/selection operation comes only from outer train.
    outer_train,_=fold_masks(events,outer_year)
    pool=events.loc[outer_train].copy();records=[]
    for validation_year in range(2018,outer_year):
        train,validate=fold_masks(pool,validation_year)
        a=pool.loc[train];b=pool.loc[validate];assert_scope(a,wall_year(validation_year),wall_year(outer_year));assert_scope(b,wall_year(validation_year+1),wall_year(outer_year))
        assert (b.decision_ts>=wall_year(validation_year)).all()
        assert not set(a.wave_id)&set(b.wave_id)
        records.append({'outer_test_year':outer_year,'inner_validate_year':validation_year,'train_indices':a.index.to_list(),'selection_indices':b.index.to_list(),'train_end_exclusive':wall_year(validation_year),'selection_end_exclusive':wall_year(validation_year+1),'train_count':len(a),'selection_count':len(b)})
    return records

def assert_scope(rows,operation_end,outer_end):
    if len(rows) and not ((rows.decision_ts<operation_end)&(rows.outcome_end_ts<operation_end)&(rows.available_at<=rows.decision_ts)&(rows.decision_ts<outer_end)&(rows.outcome_end_ts<outer_end)).all():raise ValueError('inner fit/selection exceeds permitted training interval')
    return True
