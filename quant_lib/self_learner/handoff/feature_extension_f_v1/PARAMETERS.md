# F v1 参数和口径

| 项目 | 冻结值和用法 |
| --- | --- |
| 样本源 | 与 Feature Extension v1 一致的 15 个国内期货指数 60m 面板。2016 年起至 2024 年底。 |
| 固定梯队 | `(5,10,20,35,50)` 算顺风占比，`(10,20,35)` 算单线和相邻线对。另报顺风占比也用三线的控制组。 |
| S 候选提名 | 固定梯队取 `(5,10,20)` 原生 S2/S3/S4 并集从无到有的首棒。为角色链额外提名这三根线进入 S3/S4 的各自首棒。角色链仅在提名棒按需执行，随后以 E 返回的活跃领头筛样本。这个候选框可漏掉三根提名线都无事件的独立慢线 S。 |
| 角色重合 | `p_next` 取演员前沿的紧邻慢线。真实托底与 `p_next` 重合时，用再慢一级作第 3 个推演槽，记 `shared_support_background_slot`。缺真实托底时也用背景，但另记 `unconfirmed_support_background_slot`。三个周期凑不齐的候选记缺失。角色侧最多计算相邻两对，模型只放领头与下一线这一对，第二对用于概率检验和形态分层。 |
| 维度裁定 | Ladder 明细合计 14 列。全列做相关诊断，训练折模型以 11 列为上限。去重按联合列优先和各组声明顺序保留，优先处理五个联合量，单线列最多六列。所有相关剔除和上限剔除逐折落盘。RoleChain 紧凑明细合计 12 列。 |
| 相对尺度 | `alpha ∈ (0.10, 0.20, 0.30, 0.50)`。单线用 `round(alpha*p)` 后限制至 `1..p-1`，半整数沿用 Python 取偶规则。 |
| 绝对尺度 | `k ∈ (1,2,3,4,5,8)`。所有线和线对比较同一个截止棒，`k>=p` 的投影记 `k_ge_p_degenerate`。梯队占比由仍有效的关键线计算。四臂对照中，若当场唯一单线基准自身退化或模型列缺失，该行无法参与配对。 |
| 机械分母 | 旧 cache 算术 ATR14，满窗并严格为正。单线与线对用 `t>=p+k-1` 热身，线对按慢周期。回归特征裁剪 `[-6,6]`，精确门槛与解析概率仍使用未裁剪值。 |
| 概率零模型 | 共享原稳健 60 棒 log TR 中位数与 `1e-8` 下限，乘现价获得价格波动尺度。未来均价方差按零漂移独立高斯价格增量解析计算。概率用于校准和接口输出。机械向量验证仿射镜像，概率中的 log TR 模型按其定义具有乘法尺度不变性，任意平移镜像会改变价格波动估计。 |
| 看盘情景 | 默认五线、3 棒，四个 ATR 偏移 `(-0.5,0,0.5,1.0)`。每个情景后续各棒收盘都采用同一假设价。 |
| 纯路径标签 | 固定 12 棒两套屏障。2020–2024 年五折，沿用 24 棒禁区。训练标签和机械真值须先于验证起点成熟，验证标签和机械真值先于该年结束，所有日期受 2024 年底硬锁。 |
| 评分 | 四臂共享同一批有限值候选。训练折单独选列和拟合 median/IQR scaler。路径概率使用 Brier 与 log loss，配对 CI 用同步 10 日历天块、1000 次重采样、种子 42。机械校准分 10 桶，每个线对按快线步长比较同一未来时点。 |
| 直观分层 | 联合顺风取占比至少 0.75 且第一相邻对走平张口为正。对照取领头顺风、中慢至少一线逆风且第一对走平收口。维持率按可用相邻对各自约定的未来端点顺排统计，指数净收益以标签内手续费估计及 1 tick 口径表示，单位为 sigma。 |

从项目根目录运行，指定新输出目录。

```sh
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python -B -m quant_lib.self_learner.phase3_atlas.feature_extension_f_audit \
  --archive market-data/tq-pro-archive \
  --output quant_lib/self_learner/handoff/feature_extension_f_recheck_v1

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m unittest -v \
  quant_lib.self_learner.phase3_atlas.tests.test_context_extension_f \
  quant_lib.self_learner.phase3_atlas.tests.test_context_extensions
```
