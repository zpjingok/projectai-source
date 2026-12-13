"""One-shot prospective freeze. Refuse overwrite; metadata external to hashed protocol."""
import json
from .common import ROOT,OUT,HANDOFF,save,sha,utcnow,protected_snapshot
from .ledger import Ledger
PAIRS=[(m,w) for m in ('M0','M1','M2','M3','M4') for w in (64,128,200,256,300,384)]
COMPARISONS=[f'{r}_{m}_W{w}_vs_B0' for r in ('B1','B2') for m,w in PAIRS]+[f'B2_vs_B1_{m}_W{w}' for m,w in PAIRS]
PROTOCOL={
 'version':'foundation_v2_protocol_r1','revision_from_v1':1,'primary_task':'event-library barrier resolved_label; paired candidate AUC minus same-cohort B0 18D+84D','secondary_reference':'old direction B0 remains secondary, separate cohort; never mix scores',
 'data_boundary':'<=2024-12-31 only;2025/2026 remain locked',
 '2024_status':'already_viewed_outer_fold; not blind/unseen; never used for threshold/hyperparameter selection',
 'final_validation':['nested outer folds including explicitly already-viewed2024','transfer to five never-trained official symbols','future untouched data with separate authorization;2025/2026 stay locked'],
 'transfer_symbols':['CFFEX.IM','CZCE.SH','GFEX.lc','SHFE.ao','SHFE.br'],'transfer_executed':False,
 'outer_folds':[{'train_start':2016,'train_end':y-1,'test_year':y,'status':'already_viewed' if y==2024 else 'historical_outer'} for y in range(2020,2025)],
 'inner_folds':'2016..(v-1) train -> v validate for v=2018..outer_test_year-1; purge actual outcome_end_ts and shared wave_id; all learned preprocessing/selection inside outer training',
 'b0':{'feature_sets':['18D','84D','18D+84D'],'fixed_primary_reference':'18D+84D','fms':[10,20,35],'preprocessing':'training-only median imputation (empty columns0), StandardScaler','C':1.0,'penalty':'L2','max_iter':1000,'search':False,'missing_rows':'keep every cohort row; disclose raw feature nonfinite cells/rows and incomplete source warmup; train-only imputation; never drop rows to improve score'},
 'minimum_increment':.02,'sample_minimum':{'training_resolved':500,'evaluation_resolved_per_fold':500,'each_class':100,'wave_groups':100},
 'coverage':'resolved/all after identical fold/time/wave eligibility; unresolved/right_censored excluded from fit/AUC, never labeled0; report counts and boundary exclusions',
 'pooled':'concatenate out-of-fold predictions across five folds in chronological order; no refit on pooled outcomes; resolved conditional AUC; not guaranteed calibrated across fold prevalence',
 'seed_aggregation':'candidate training seeds fixed17/43/89 before candidate training; average their out-of-fold probabilities per event to one pre-specified candidate prediction, no best seed selection; per-seed results descriptive only',
 'primary_family':COMPARISONS,'family_size':90,'family_scope':'60 candidate pooled-vs-B0 and30 pooled B2-vs-B1; per-fold and per-seed results descriptive, not additional primary tests; missing hypotheses use p=1; no winner selected from pooled outer scores',
 'bootstrap':{'draws':2000,'confidence':.95,'seed':20261213,'unit':'wave_id paired resampling, stratified by outer fold; same sampled event rows for candidate and comparator','auc':'pooled sampled rows, skip one-class replicates; require >=95% valid draws','one_sided_p':'centered bootstrap null of delta<=0, (1+count(delta_star-delta_hat>=delta_hat))/(1+valid_draws)','caveat':'support groups are dependence proxies, not proof of independence'},
 'holm':{'alpha':.05,'method':'step-down Holm, all90 fixed hypotheses incl absent p=1'},
 'promotion':'enough resolved samples/class/groups in training and every outer fold; pooled_delta>=.02 AND lower95%CI>0 AND Holm adjusted_p<=.05; no unresolved coercion; otherwise no efficacy/promotion claim',
 'stops':['leakage/parity/scale failure invalidates affected output','sample minimum failure -> INSUFFICIENT_EVIDENCE','no meaningful inner increment -> do not scale','no downstream increment despite reconstruction improvement -> stop enlargement','max3 semantic hypothesis revisions; new protocol version/hash required for any future protocol edit'],
 'event_schema_change':'remove nominalMA35 from active_ma_set; keep original event IDs/trigger times/labels and warmup floor unchanged;18D/84D features still use frozen fms10/20/35',
 'ATR':'ATR14[t]=mean(TR[t-13:t+1]), TR=max(H-L,abs(H-prevC),abs(L-prevC)); first prevC=C0; no volume',
 'adapter':'same WO04 backbone via subclass, override89ch parity/mask only;112 even+16 odd, no optimizer steps; conservative M3 horizon603, missing history retained',
 'prospective_scope':'freeze before new event-cohort outer B0 fits and any candidate training; v1 historical preregistration timing is unproven and not retroactively claimed; v1 outcomes/cohort not rebuilt',
 'execution':'local fits and forward/backward smoke only; no Kaggle connection/upload, cloud/GPU training, trading backtest or new dependencies'}
DOC='''# Foundation v2 冻结协议 r1

主指标：事件库 barrier resolved_label 上，候选相对同cohort的固定18D+84D B0的配对ΔAUC；旧direction B0仅为独立的次级参照，禁止混比。

2024正式降级为已查看外层折，不再称闭卷/未查看。最终证据由嵌套外层折（标注2024已查看）+五个未训练正式品种迁移+未来未触碰数据构成。2025/2026继续锁定，本轮不执行迁移或未来数据检验。

外层2016–2019→2020逐年扩展至2016–2023→2024；所有预处理、聚类、预训练、选窗、选动作和校准在外层训练内部选择。内层逐年前向2016..v-1→v，v=2018..外层测试年前一年。purge严格按实际outcome_end_ts及wave隔离。2024分数仅用于已查看外层描述，不做阈值/超参选择。

B0复用冻结18D/84D定义，fms10/20/35，C=1不搜索；未决/右删失不进入拟合/AUC，必须报告resolved/全部事件覆盖率。缺失行保留，训练中位数填充、全空列0、训练内标准化；披露原始非有限值及源warmup缺口，不静默丢行。

最小有意义ΔAUC=0.02。训练resolved>=500、各评价折resolved>=500、每类>=100、依赖组>=100。wave是依赖代理，不是独立性保证。配对wave bootstrap2000次、95%CI、固定随机种子20261213，按外折分层抽组并对两模型使用完全相同抽样。单尾p使用中心化bootstrap零假设。有效双类重抽样须>=95%。主门禁同时要求样本、增量、CI下界和Holm通过。

主家族固定90个：60候选pooled-vs-B0 +30匹配B2-vs-B1，逐折只描述。候选种子17/43/89先对每事件平均概率成一个候选，不选最佳种子；逐种子仅描述。缺失比较p=1，不缩小家族。pooled是五折OOF概率拼接，不对pooled标签重拟合/挑模型。

所有协议修改必须新版本、记revision并重新冻结；原文件不原地改。v1预注册时序缺证据，不补造证明。本协议冻结事件在新账本记录，实际机器SHA256与时间在FREEZE.json。

active_ma_set移除名义MA35，触发仍MA10/20；旧ID/cohort/标签不重建，原warmup floor35仅为保持旧cohort。18D/84D自身仍按既有fms使用MA35。ATR14为14棒TR均值，TR=max(H-L,|H-prevC|,|L-prevC|)，首棒prevC=C0。

仅本地外层B0及89通道前向/梯度冒烟，优化器0步；不改WO04或现役模型，不连接Kaggle、不上传、不读2025+、不训练候选、不交易回测。完成即停等独立复验。
'''
def main():
    if (OUT/'FREEZE.json').exists() or (OUT/'PROTOCOL.json').exists():raise RuntimeError('frozen protocol exists; new version required')
    save('PROTECTED_BEFORE.json',protected_snapshot())
    for base in (OUT,HANDOFF):
        with (base/'PROTOCOL.json').open('x') as f:f.write(json.dumps(PROTOCOL,indent=2,ensure_ascii=False))
        with (base/'PROTOCOL.md').open('x') as f:f.write(DOC)
    freeze={'version':PROTOCOL['version'],'frozen_at_utc':utcnow(),'sha256_json':sha(OUT/'PROTOCOL.json'),'sha256_md':sha(OUT/'PROTOCOL.md'),'scope':'prospective v2; v1 historical preregistration unproven'}
    save('FREEZE.json',freeze)
    with (HANDOFF/'FREEZE.json').open('x') as f:f.write(json.dumps(freeze,indent=2))
    Ledger().append('PROTOCOL_FREEZE','FROZEN',freeze,family='representation_increment',config={'version':PROTOCOL['version'],'protocol_sha256':freeze['sha256_json'],'task':'same-cohort barrier delta AUC'})
if __name__=='__main__':main()
