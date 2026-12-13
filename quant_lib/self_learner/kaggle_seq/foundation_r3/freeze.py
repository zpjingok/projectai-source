"""Freeze explicit allowed r3 diffs before all synthetic benchmark/validation runs."""
import copy,json
import pandas as pd
import numpy,sklearn,scipy
from .common import ROOT,OUT,HANDOFF,V2,sha,save,now,snapshot
from .ledger import append

def field_diff(a,b,prefix=''):
    result={}
    for key in sorted(set(a)|set(b)):
        path=prefix+key
        if key not in a:result[path]={'old':None,'new':b[key]}
        elif key not in b:result[path]={'old':a[key],'new':None}
        elif isinstance(a[key],dict) and isinstance(b[key],dict):result.update(field_diff(a[key],b[key],path+'.'))
        elif a[key]!=b[key]:result[path]={'old':a[key],'new':b[key]}
    return result

def main():
    if (OUT/'FREEZE.json').exists():raise RuntimeError('r3 already frozen; refuse overwrite')
    save('PROTECTED_BEFORE.json',snapshot());source=V2/'B0_OOF.parquet';table=pd.read_parquet(source);folder=OUT/'references';folder.mkdir(exist_ok=False);refs={}
    for model in ('18D','84D','18D+84D'):
        label=model.replace('+','_');pooled=table[table.model==model].drop(columns='model').sort_values(['fold','event_index'],kind='stable').reset_index(drop=True);assert pooled.event_id.is_unique
        entries={}
        for name,frame in [('pooled',pooled)]+[(str(y),pooled[pooled.fold==y].reset_index(drop=True)) for y in range(2020,2025)]:
            path=folder/f'{label}_{name}.parquet';frame.to_parquet(path,index=False);entries[name]={'file':str(path.relative_to(OUT)),'sha256':sha(path),'rows':len(frame)}
        refs[model]=entries
    p=copy.deepcopy(json.loads((V2/'protocol_r2/PROTOCOL.json').read_text()));p['version']='foundation_protocol_r3';p['revision_from_v1']=3;p['amendment']='r3 pinned saved OOF;20000 draws; diagnostic-only Romano-Wolf; explicit P4 contracts, no refit/retraining'
    p['bootstrap']['draws']=20000
    p['b0_reference']={'primary':'18D+84D saved pooled OOF and corresponding fold files, unique and immutable','source_file':'runs/kaggle_foundation_v2/B0_OOF.parquet','source_sha256':sha(source),'files':refs,'replacement':'never replace reference with any refit, regardless of refit score','secondary':['18D','84D']}
    p['b0_refit_audit_only']={'feature_order':'x0..x17 for18D, x18..x101 for84D, x0..x101 for102D; rows follow original event_index; float64','layout':'original C-order102 feature matrix; x=features[:,ordered_columns]; boolean training row slice x[train]; no implicit column reorder','scope':'purged outer train only, original row order, median imputer keep_empty_features=True then StandardScaler, both fit train only','C':1.0,'solver':'lbfgs','tol':1e-4,'max_iter':1000,'random_state':42,'known_auc_drift':'about0.001; observed maximum0.001027 under layout/tolerance changes','refit_auc_absolute_tolerance':.002,'rule':'engineering check only; threshold frozen now, never loosen post hoc; never substitute refit OOF','runtime':{'numpy':numpy.__version__,'sklearn':sklearn.__version__,'scipy':scipy.__version__}}
    p['diagnostic_maxT']={'decision_role':'record only; Holm alone controls promotion; future switch requires new amendment applicable only to future candidates','definition':'one-sided Romano-Wolf stepdown, fixed bootstrap-SD studentization per hypothesis; order descending observedT; centeredT*=(delta*-observed_delta)/SD; max over remaining hypotheses, cumulative max adjusted p','zero_variance':'observedT=+inf/-inf for positive/negative effect,0 forzero; centeredT*=0','draws':20000,'shared_matrix':'same stratified wave counts for all90 hypotheses, Holm raw p, CI and maxT','validation':{'null_repetitions':200,'n_events':200,'folds':5,'wave_size':4,'unique_correlated_score_pairs':3,'hypotheses':90,'data_seed':68031,'resampling_seed':20261213,'interpretation':'MonteCarlo rejection fraction and binomial uncertainty reported, not a finite-sample theorem'},'benchmark':{'n_events':1000,'folds':5,'wave_size':5,'unique_comparisons':90,'draws':20000,'seed':20261213}}
    p['P4_contract']={'18D_full_history_bars':264,'minimum_end':263,'cohort_end262_count_expected':0,'pairing':'event IDs,labels,order,folds must match exactly; duplicates,one-class,nonfinite or mismatches raise ValueError','seed_aggregation':'reject same event_id appearing in multiple folds','numerical_domain':{'max_abs_price_over_ATR14':100000.0,'zero_ATR_after_warmup':'explicit error','warmup':'first13 bars not assessed; validity masks retained','caveat':'engineering supported domain, not universal numerical-invariance proof; cohort scale tests still required; real-data review observed<=2.4e-7'},'ATR_distinction':'event:TR0=max(H0-L0,abs(H0-C0),abs(L0-C0)),prevC0=C0; frozen18D/84D feature library:TR0=max(0,H0-L0), later TR max range/prev-close; preserve both definitions'}
    old=json.loads((V2/'protocol_r2/PROTOCOL.json').read_text());diff=field_diff(old,p);allowed=('version','revision_from_v1','amendment','bootstrap.draws','b0_reference','b0_refit_audit_only','diagnostic_maxT','P4_contract')
    assert all(any(k==a or k.startswith(a+'.') for a in allowed) for k in diff)
    doc='''# Foundation r3 amendment（冻结）

本协议继承r2，唯一允许变化：保存B0 OOF哈希钉死、bootstrap提升20000、仅记录的Romano-Wolf/max-T定义、P4历史界/对齐/数值范围/ATR文字。主指标、0.02增量、CI>0、Holm<=0.05、样本门槛、90家族、C1/其他拟合超参和2024已查看身份不变。r1/r2不修改，未重拟合B0，未训练候选。

主参照唯一为本JSON b0_reference中18D+84D pooled及逐折OOF哈希对应文件；18D/84D仅次级参照。所有保存概率从旧OOF精确筛出，不重算概率。复拟合只可工程核对，lbfgs/tol1e-4布局敏感漂移约0.001AUC，预设绝对容差0.002，不能替代主参照或事后放宽。

Holm仍唯一晋升门禁。20000次同一批外折分层wave配对抽样同时供95%CI、中心化单尾p和max-T；固定seed20261213，缺失比较p1，家族不缩小。max-T采用固定bootstrap SD学生化，一侧stepdown按observedT降序、每步剩余centeredT*取max，再单调化p；零方差明确定义。max-T只记录，任何未来切换需新amendment且只适用于新一批候选。

18D历史界改264棒/min end263，本cohort无end262故不改计数/指标。配对要求event/label/order/fold完全一致，单类或不匹配报错；种子聚合拒绝同event跨fold。89ch特征工程支持abs(price)/ATR14<=1e5；超过或暖机后ATR0显式报错，非全域数值保证。事件ATR与冻结特征库TR首棒按JSON分别声明，不重定义旧特征。

合成数据先行定义并冻结：90比较×20000耗时测量；200次非退化全零效应试验（200event、5fold、4row/wave、3个独立score pair重复成90相关hypotheses），报告实际FWER和MonteCarlo不确定性；不挑种子/门禁，不使用真实候选。证据只支持本构造，不代替所有分布下的FWER证明。

禁止Kaggle连接/上传、GPU/云端训练、依赖安装、B0复拟合、候选训练、交易回测、2025+行情读取或Git提交/推送。完成即停待独立复验。
'''
    for base in (OUT,HANDOFF):
        with (base/'PROTOCOL.json').open('x') as f:f.write(json.dumps(p,indent=2,ensure_ascii=False))
        with (base/'PROTOCOL.md').open('x') as f:f.write(doc)
    save('PROTOCOL_DIFF.json',diff);metadata={'version':p['version'],'frozen_at_utc':now(),'sha256_json':sha(OUT/'PROTOCOL.json'),'sha256_md':sha(OUT/'PROTOCOL.md'),'parent_sha256':sha(V2/'protocol_r2/PROTOCOL.json')};save('FREEZE.json',metadata)
    (HANDOFF/'FREEZE.json').write_text(json.dumps(metadata,indent=2));(HANDOFF/'DIFF.json').write_text(json.dumps(diff,indent=2,ensure_ascii=False));append('R3_FREEZE','FROZEN',metadata,freeze=True)
if __name__=='__main__':main()
