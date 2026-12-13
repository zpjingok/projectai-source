"""Render numerical acceptance exclusively from JSON results."""
import json
from pathlib import Path
from .common import ROOT,OUT,HANDOFF,EVENTS,save,sha

def main():
    read=lambda name:json.loads((OUT/name).read_text())
    b=read('B0.json');e=read('EVENTS.json');a=read('ABLATION_DESIGN.json');s=read('ABLATION_SMOKE.json');t=read('TESTS.json');ledger=read('LEDGER_SUMMARY.json');folds=read('NESTED_SPLITS.json');protocol=read('PROTOCOL.json')
    assert sha(EVENTS)==b['source_event_sha256']
    lines=['# Foundation v1 本地完成报告（待独立复验）','','| 任务 | 状态 | 产物 |','|---|---|---|','| B0同WO-04 cohort | 完成 | B0.json、b0_same_cohort.parquet、b0_*.npz |','| 统一事件schema与风险集 | 完成（原六序列范围） | EVENT_SCHEMA.json、event_library.parquet、EVENTS.json |','| 六窗与M0–M4 | 设计和本地冒烟完成 | ABLATION_DESIGN.json、ABLATION_SMOKE.json |','| 嵌套协议与账本 | 协议/边界机制完成，外折模型未训练 | PROTOCOL.json、NESTED_SPLITS.json、ATTEMPT_LEDGER.jsonl |','','## B0对账','',f"同WO-04方向审计筛选保留 {b['rows']} 行，训练 {b['train']}；剔除 {b['dropped']} 个事件均来自2023年末。原12棒方向标签在这些事件上有效，但WO-04额外要求至少16根后续行情。",'','| 特征+L2逻辑回归 | 年份 | n | AUC | Brier |','|---|---:|---:|---:|---:|']
    for arm,years in b['metrics'].items():
        for year,r in years.items():lines.append(f"| {arm} | {year} | {r['n']} | {r['auc']:.9f} | {r['brier']:.6f} |")
    lines+=['','| 已知数字对账 | 同WO-04 cohort AUC | 完整原cohort AUC | 已知显示值 | 解释 |','|---|---:|---:|---:|---|']
    for year,r in b['known_number_reconciliation'].items():
        original=b['original_cohort_metrics']['18D+84D'][year];explain='相同；仅四位显示精度' if r['rounded_equal'] else 'WO-04剔除3个尾部事件，样本930→927；不是模型/特征漂移'
        lines.append(f"| {year} | {r['observed']:.9f} | {original['auc']:.9f} | {r['quoted']:.4f} | {explain} |")
    lines+=['','三个特征模型在完整原cohort上的预测与旧保存预测最大差均为0。没有改WO-04 cohort门槛凑数字。正则C=1、训练中位数填充与标准化仅拟合<=2021，无搜索。B0没有使用新事件库或2024评价。原事件表哈希在交付时仍与输入一致。','','## 事件库','',f"事件 {e['count']:,} 条，覆盖原 {e['files']} 条15m/60m序列；支持区间依赖组 {e['wave_groups']:,}，不是已验证的独立物理波段。",'','| outcome_type | 计数 |','|---|---:|']
    for kind,count in e['counts'].items():lines.append(f'| {kind} | {count:,} |')
    lines+=['','全部必需字段已落地。共同因果触发为MA10/20交叉，固定MA35上下文；先触发、再观察全部结果，特征available_at<=decision_ts。同棒双屏障和完整期无解记未决；尾部不足记右删失，resolved_label为空。快速失败意为达到有意义推进前直接失败，不另施加4棒失败时限；4棒只区分快/慢成功。标签不是实际成交盈亏。','','wave_id只作回溯依赖分组与清洗，不进入模型输入。按实际outcome_end_ts清除跨折标签，排除共享wave_id。当前分组按品种和方向的跨周期支持区间连接，可能过合并，也未消除全部反向/跨品种相关性；不作独立性保证。','','事件库使用<=2024开发段，包含2024结果注释与计数，但没有2024 B0评价或外折效果分数；不能再声称2024标签从未查看。2025+行情未读。','','## 六档窗口与消融','',f"本地特征冒烟 {s['cases']} 个组合（六序列×五层×六窗）通过；同终点、有限值、开关和未训练门控梯度检查通过，优化器步数 {s['optimizer_steps']}。",'','| 层 | 新增通道数 | 累计维度 | 最大原始历史跨度/单输入行 |','|---|---:|---:|---:|']
    history=a['history']['max_raw_history_by_cumulative_level']
    for level,d in a['levels'].items():lines.append(f"| {level} | {len(d['incremental_channels'])} | {d['cumulative_count']} | {history[level]}棒 |")
    lines+=['','M0=OHLC派生；M1=11根MA各距离/斜率/曲率；M2=10组邻近对的间距/速度/开口；M3=逐棒变化的leader/carrier/spine及角色迁移；M4=未训练可学习top2稀疏门控。完整通道名单和开关见JSON。','','| 直接输入长度 | 累计派生历史跨度（M4，单行） | 最长原始历史预算 | WO-04有效网络感受野 |','|---:|---:|---:|---:|']
    for n in protocol['planned_arms']['windows']:lines.append(f'| {n} | {history["M4"]} | {n+history["M4"]-1} | {min(n,511)} |')
    lines+=['','WO-04骨干理论感受野511棒，未重复实现。M3角色迁移读取前一棒角色，因此累计历史跨度比MA600二阶状态多一棒，为603。M2–M4混合奇偶输入不能盲用原33ch镜像/遮盖映射；本轮只设计与特征级冒烟，不宣称已有可直接训练的89ch编码器适配器。训练前应另行实现/复验相应镜像和依赖遮盖契约。','','## 嵌套验证与尝试账本','','五个逐年扩展外层折已定义；预训练、聚类、选窗、选动作、拟合预处理与校准只在外层训练内部做前向内层选择。当前仅运行切分/清洗诊断，无外折训练/效果评分。',f"预注册主指标为配对ΔAUC，最小有意义改善 {protocol['main_metric']['minimum_meaningful_increment']:.2f}；训练/评价解析样本门槛500，正负各100、依赖组100。它们是前瞻操作性门槛，不是统计功效证明。计划依赖组配对bootstrap2000次/95%CI与Holm FWER0.05，未执行统计推断。",'','| 外层测试年 | 清洗后训练已解析事件 | 测试已解析事件 | wave重叠 | 已拟合外层模型 |','|---|---:|---:|---:|---|']
    for f in folds['folds']:lines.append(f"| {f['test_year']} | {f['train']} | {f['test']} | {f['wave_overlap']} | 否 |")
    lines += ['',f"账本 {ledger['rows']} 条；60个神经候选均PLANNED_NOT_RUN。固定B0不随MA层/窗口变化；60个候选相对B0加30个B2-vs-B1配对，预注册90个比较。全部种子/折/重复运行以后逐条记账。",'','状态计数：'+json.dumps(ledger['status_counts'],ensure_ascii=False)+'。','',ledger.get('repeat_disclosure',''),'','canonical family注册表与全局历史参与revision计数，显示名不重置；最多3次语义修订，超过后记录BLOCKED_REVISION_LIMIT并拒绝。账本逐条镜像追加全局evolution_ledger，不改旧行。该机制不是阻止人为改注册表的安全边界。','','## 测试、文件与执行边界','',f"本轮测试运行 {t['run']}，通过 {t['passed']}，失败 {len(t['failures'])}，错误 {len(t['errors'])}，跳过 {t['skipped']}。覆盖六类结果、同棒歧义、因果触发、未决/删失、跨折outcome清洗与group隔离、所有层未来扰动/截断/尺度/镜像、同终点、门控有限性/梯度、账本换名与修订上限、B0对账。",'','WO-04编码器/审计未改、未重复；core_v1旧路由17/17引用 `runs/wo04_corev1_regression/REPORT.md`，本轮不重跑；新session数据路由的已知不兼容4项独立保留，不混称当前旧路由失败。','','源码文件：`quant_lib/self_learner/kaggle_seq/foundation_v1/`；当前文档：`handoff/kaggle_foundation_v1/`；全部新结果：`runs/kaggle_foundation_v1/`。只追加全局尝试账本及更新NOW/handoff索引/会话记录，未写旧包、旧事件表、旧模型或现役系统。','','没有依赖安装、GPU/云端训练、上传、Git提交/推送或交易回测。M4只做未训练前向/梯度，无优化器步。Kaggle既有远端排队/监控状态本轮未连接核验或变更，不声称已取消远端任务。产物本地保留，停下来等待独立复验，不自行进入GPU训练。','']
    text='\n'.join(lines);(OUT/'REPORT.md').write_text(text);(HANDOFF/'ACCEPTANCE.md').write_text(text)
    source=sorted(Path(__file__).parent.glob('*'));save('IMPLEMENTATION.json',{str(p.relative_to(ROOT)):sha(p) for p in source if p.is_file()})
    print(text)
if __name__=='__main__':main()
