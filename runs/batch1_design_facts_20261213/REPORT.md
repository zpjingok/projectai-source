# Batch 1 设计事实调查（只读，2026-12-13）

## 1. wo04/train_kernel.py（270行）
- B1=随机初始化直接保存、无优化器更新：docstring L5，train_one L170-173；B1通道数走else=33（L161），无5ch B1。B2-P=5ch、B2-M=33ch（L6-7,L161）。
- 配置：epochs8/steps600/batch256（L242-244），Adam lr1e-3（L174），CosineAnnealingLR（L175-176），AMP autocast+GradScaler（L177,L194,L203-207），clip1.0（L205）。单device cuda:0（L249），无DDP；双卡靠外部两进程（smoke报告L10）。
- 目标：end遮盖（末4-12行 L126-128）重建 +0.5*VICReg（L200）；双视图=end vs 15%块（L186-187）；依赖闭包遮盖（L22-28,L133-143）；重建损失只在hidden&valid（L197）；VICReg=25inv+25var+cov（L71-80）。
- 窗口每步随机六档（L18,L184）；端点end>=63且>=length-1，有放回（L99-110）。
- anchor 32个×384、seed20261212（L224-232）；B1不导出anchor。
- cutoff硬编码1640995200只记录不验数据（L166）；指纹=文件名+逐文件sha256聚合只记录（L102-106）。
- 输出：safetensors/pt权重、anchors.npy、anchor_inputs.npz、training_metrics.json（L146-155,L231-232,L263-264）。
- EncoderWO04：Conv1d(ch*2,64,1)+8层膨胀因果+projection128+重建头（L45-68）；112偶/16奇（L65-66）；mirror奇偶33ch专用（L34-42）。

## 2. wo04/representation_audit.py（356行）
- 硬编码路径OLD_PACKAGE/v3 manifest/B0_EVENTS（L17-19）；cutoff常量L20-21；channels=5 if B2-P else 33（L179,L338）；旧channels/mirror/window（L13）；窗口384（L74,L209,L269-270）；manifest须2021-12-31/279/指纹等（L151-175）。
- 八门禁（L131-148，阈值L23-30）：1 cutoff<=1640995200+manifest；2 future<=1e-6；2b suffix<=1e-6；3 mirror<=1e-5；4 scale x10<=1e-5；5 anchor<=1e-5；6 all-masked finite；7 rank>=45；8 seeds>=3。任一失败FAIL exit1（L342-352）。
- 有效秩：2022下游cohort shape子空间z[:,:112]（L299），特征值熵（L54-59），阈值45硬编码L144无来源注释。
- 下游：旧direction cohort end>=383（L254-265）；task1 direction、task2 barrier(next_open,+1.8/-1ATR,16棒,同棒双触0，L223-245)、task3 kNN proxy；2022/2023，Scaler+LogReg C=1（L279）。与正式事件库OOF不同cohort。

## 3. foundation_v1 ablation/validation/protocol
- CHANNELS M0=5 M1=33 M2=30 M3=15 M4=6累计89（ablation.py L7-11）；SparseGate可学习Linear(3,1)等初始化top2（L13-24），bank默认未训练gate no_grad算M4（L42-44）。跨度M0=15,M1/M2/M4=602,M3=603（L52）。
- fold_masks purge/wave/resolved（validation.py L7-17）；内折v=2018..outer-1（v1/protocol.py L5；v2/inner.py L4-18）。
- 停止原文：no inner-fold AUC increment >=0.02: no scale-up（protocol.py L14）；r3: no meaningful inner increment -> do not scale（PROTOCOL.json:194）。pretraining属training_only_operations（protocol.py L6）。

## 4. adapter v2/r3
- contract 89名序/parity/permutation/horizons（foundation_v2/adapter.py L10-20）；masked_view闭包（L26-33）；features89吃OHLC、M3并列1e-9取最小序号（L35-50）。
- Encoder89硬要求89维（L52-55），继承骨干只覆盖镜像（L52-62），无按层开关。
- r3仅加数值域守卫|price|/ATR<=1e5（foundation_r3/adapter.py L5-15）。

## 5. gate/statistics r3
- 90家族60 vs B0+30 B2-vs-B1，缺失p=1，未知候选拒绝（gate.py L7-24）。
- bootstrap20000/seed20261213/外折分层wave共享矩阵（statistics.py L7-8,L34-45）；有效>=95%（L52）；晋升Δ>=0.02且CI>0且Holm<=0.05（L73-77）。
- 种子恰{17,43,89}逐事件平均（v2 statistics L70-79；r3 L29-32）；sample_gate每折500/100/100（v2 L46-53）。

## 6. ledger
- r3写入器硬编码source_run/OUT（foundation_r3/ledger.py L4-15），trial=max+1（L7）。
- 全局213行max345；PLANNED_NOT_RUN 60条trial105-223非连续，revision全0。
- revision>3 BLOCKED并拒绝，alias不重置（v1/ledger.py L12-19；v2/ledger.py L11-18）。

## 7. PROTOCOL.json r3
- version foundation_protocol_r3 L2，revision_from_v1=3 L3；execution L202 local-only原文；adapter L200 no optimizer steps；sample_minimum L74；inner_folds L53；family_scope L176；transfer_symbols L13起5个。无pretraining专条。

## 8. 事件计数复核（10969行）
- decision<2020 resolved=5055，outcome跨2020共1，available>decision共0。
- 2020 train=5054（0:3283/1:1771）test=983；train end<127共29。
- OOF pooled=5457，end<127共0；wave共享0。
- 五外折train/test：5054/983,6038/1104,7144/1093,8239/1156,9395/1121。
- dataset.window不完整raise（dataset.py L23-25）。

## 9. 60/90构成
- PAIRS=M0-M4×六窗口，COMPARISONS=60+30（foundation_v2/freeze.py L5-6）；B2-vs-B1同层同窗口（gate.py L17-18）。

## 10. smoke（runs/kaggle_smoke_20261213/REPORT.md）
- 双进程各一卡各60步（L10）；5ch 0.101731s/step 2516/s、33ch 0.583852s/step 438/s（L39-40），混合窗口非W128非双33ch并发（L42）。
- quota差91.394s剩余约29.93h，计量近session wall（L80）。AMP跳步无记录。
- 审计rank12.44/21.70与seeds1 FAIL exit1（L57-61）；账本例外披露（L94）。
