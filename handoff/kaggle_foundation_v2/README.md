# Foundation v2 — 条件项修复，待独立复验

当前验收见 [ACCEPTANCE.md](ACCEPTANCE.md)。当前冻结协议是 [r2](protocol_r2/PROTOCOL.md)，机器定义 [JSON](protocol_r2/PROTOCOL.json)，哈希与时间 [FREEZE.json](protocol_r2/FREEZE.json)。根目录 PROTOCOL.md/json/FREEZE.json 是不可覆盖的 r1 历史版本。运行结果在 `runs/kaggle_foundation_v2/`，源码全部新增在 `quant_lib/self_learner/kaggle_seq/foundation_v2/`。

## P1：2024 决策落实

2024明确为“已查看外层折”，不再称闭卷/未查看。最终证据结构调整为：嵌套外层折（含标注已查看的2024）+五个未训练正式品种迁移+未来未触碰数据。五个迁移品种为 CFFEX.IM、CZCE.SH、GFEX.lc、SHFE.ao、SHFE.br；本轮没有读取其行情或执行迁移。2025/2026继续锁定，未来未触碰数据需另按授权取用。

接受既有查看并如实标注，不推翻旧事件库、不重建cohort。2024本轮仅用于既有事件注释/计数及冻结B0外层折，不用于阈值/超参/模型参照选择。

## P2：同 cohort B0 与统计门禁

主指标现为 **事件库 barrier resolved_label 上候选相对同cohort固定18D+84D B0的配对ΔAUC**。旧direction B0只作独立次级参照，不能混比cohort或标签。本轮18D/84D/18D+84D均用既有冻结函数，C=1不搜索，中位数填充/标准化仅拟合各purge后训练行。未决/右删失不进拟合/AUC；覆盖率同时披露“原日历年全部事件”与“折边界清洗后全部eligible事件”两种分母。

v1旧事件表原样保留；新事件表只移除active_ma_set中名义MA35，另外附加特征和warmup诊断字段。旧ID、trigger/decision/available、wave、类别、resolved_label和outcome_end均不变。

统计代码实现了：配对ΔAUC、分外折的wave组配对bootstrap2000次/95%CI、中心化单尾p、固定90比较的Holm FWER0.05、样本门槛拒绝路径。60候选pooled-vs-B0加30匹配B2-vs-B1为主家族，逐折/逐种子只描述；固定17/43/89三个种子先按事件平均概率，不挑最佳种子；缺失比较p=1，不缩小家族。真实候选没有训练/预测，所以没有真实候选门禁通过声明。

20个内层划分由代码生成，训练和选择范围都按实际outcome_end严格限制在对应内层/外层训练期。当前没有执行选窗、选动作、校准或候选训练。

## 冻结时序与r2修订

r1在本轮第一次外层B0拟合前冻结；每个拟合开始/结束均记账，测试验证时间先后。v1所谓“预注册先于拟合”缺证据，不追认、不回填时间。r1机器文件与文档分别哈希，冻结事件写入本地+全局尝试账本。

首轮89通道尺度冒烟失败：真实数据中M3 leader的数学并列分数因浮点消去而换线。失败日志和ADAPTER_INITIAL_FAILURE.json保留。仅在新适配层增加确定性数值并列处理：atol=rtol=1e-9内取最小MA池序号，不搜索/拟合容差；v1不改。

这项细化作为r2新版本再次冻结并记revision；r1文件不覆盖。r2只新增该数值规则与修订说明，主指标/统计家族/门槛/B0定义均与r1相同。B0按r1完成，不能把r2较晚时间伪称B0拟合前；不因纯适配细化重拟合B0。后续任何协议变更仍必须新版本+revision，不能改现有协议文件。

## 89通道适配器与warmup

Encoder89继承现有EncoderWO04，只覆盖89通道镜像组合，复用原input/backbone/projection/reconstruction模块，输出112维偶+16维奇。不改WO-04、现役model.py。逐通道排列/奇偶/依赖跨度表在ADAPTER_CONTRACT.json：M3角色选择保守依赖602，前一棒角色迁移603；mask数值与可见性一起传播。模型主动将不可见输入置零；target/target_mask仅作损失。

真实本地前缀的36个窗口（六序列×六长度）全部valid_fraction<1，保留MA600/ATR warmup缺口。只做CPU前向/反向有限性检查，无优化器步、无参数训练；未来扰动、镜像偶/奇、尺度、隐藏OHLC依赖传播均有测试。数值并列r2会改变少量M3选线及派生transition，这是修复尺度不稳定所需的显式差异；旧89通道特征产物未改。

B0的冻结特征函数使用因果partial mean/clamp/clip，输出非有限值不等于warmup完全充足。报告分开披露原始非有限率与全历史不足率；保留全部cohort行，不为暖机丢样本。

## P3/P4小项

active_ma_set改为[10,20]，只列实际触发参与线。原35棒起扫floor保留以维持cohort，非声称MA35参与触发；18D/84D自身fms10/20/35不变。ATR定义为ATR14[t]=mean(TR[t-13:t+1])，TR=max(H-L,|H-prevC|,|L-prevC|)，首棒prevC=C0；写入新EVENT_SCHEMA与冻结协议。

新Ledger在全局账本加锁、按全局最大既有trial_id+1分配，再精确镜像本地，所以本轮新ID连续唯一。v1历史跳号来自local+global长度双计，旧行不改、不补号。账本是审计约束，不是阻止人为改代码/假说的安全边界。

## 文件入口与执行边界

- EVENT_B0.json、B0_OOF.parquet、B0_*.npz：逐折/pooled指标、OOF概率、拟合参数。
- event_library_features.parquet、EVENT_SCHEMA.json：同cohort新事件元数据与特征。
- COVERAGE_WARMUP_AUDIT.json、INNER_SPLITS_AUDIT.json：分母、暖机和20内层切分。
- ADAPTER_CONTRACT.json、ADAPTER_SMOKE.json、ADAPTER_INITIAL_FAILURE.json：适配表、最终通过与初次失败记录。
- TESTS.json、tests.log、ATTEMPT_LEDGER.jsonl：测试与全部拟合/冻结/失败记录。
- PROTECTED_BEFORE.json、PRESERVATION.json：保护性哈希对账。

使用项目.venv/bin/python与PYTHONDONTWRITEBYTECODE=1。freeze/amend_protocol拒绝覆盖已存在协议；event_b0拒绝覆盖已完成B0；不要运行旧v1 finalize。当前版本已验收，未来修复新编号，不用复现入口覆盖本轮结果。

没有安装依赖、连接/上传Kaggle、GPU/云端训练、神经网络优化、Git提交/推送、交易回测或读取2025+行情。core_v1旧路由17/17只引用既有证据，不重跑。v1产物、WO04、现役model/core及旧事件表均未改。执行到此停止，等待独立复验；不自动进入GPU训练。
