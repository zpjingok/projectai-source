# INDEPENDENT_REVIEW_LOCAL · D13-L-FLARE-FUNNEL-1617-01 V1.0

- **Verdict**: `PASS`（初审发现的封包自漂移阻断项与测试注记第 `4` 项均已修复并复验通过；保留 `3` 条非阻断方法学注记）
- **Audit Scope**: 仅只读核查 `work/evo_d13_l_flare_funnel_1617_v1/`（`src/*.py`、`verify.py`、`tests/test_flare_funnel_1617.py`、`SCOPE.json`、`REPORT.md`、`FLARE_FUNNEL_TRUTH_TABLE_2016_2017.md`、`evidence/*.json`、`ARTIFACT_MANIFEST.json`、`DELIVERY.json`、`D13-L-FLARE-FUNNEL-1617-01_REVIEW.zip` 及 `private_local/`）

## 1. 4 项审计结论总表

| 审计项 | 结论 | 独立复核事实与量化依据 |
|---|---|---|
| 1. 硬时间锁与 D10 宇宙 | `PASS` | `6` 周期 parquet（`10m/15m/30m/60m/240m/1d`）`0` 行 `>= 1514764800`（`max_close_ts = 1514530800 / 1514534400`）；`stage1_flares_1617.parquet`（`16761` 行）与张量 `[16761, 64, 24]`（`float32` 全有限，SHA-256 `aa483f78ca8c797e...`）满足 `max_close_ts = 1514392200`、`max_fwd_close_ts = 1514530800 < 1514764800`；`NEW_OOS_BUDGET_USED = 0`；仅含 `6` 活跃 D10 品种，`CZCE.SA/DCE.lh/INE.sc/SHFE.sp` 核实 `0` 行，`TRANSFER_SYMBOLS_5` 零接触（`30m` 含 `3` 个 `2018` 合约的 `2017` 末预热段且 `is_active=False`、`0` 信号弹）。 |
| 2. 因果挂载与盲测零泄漏 | `PASS` | `src/stage2_features.py` 用 `searchsorted(..., side="right") - 1` 按 `htf_close_ts <= bar_close_ts` 挂载；全 `42` 活跃段 `HTF vs 15m` 复核（`60m`: `26130`、`240m`: `10639`、`1d`: `3251` 棒）未来收盘泄漏 `0` 次；真实 `30m+240m+1d` 前缀不变性与多空镜像实测 `max_abs_diff = 0.0`；`4` 项单测内存全过；跨年 `1483200000` 禁区剔除 `24/30/22/32`（共 `108`）边界样本，`yr16_leak = 0`、`yr17_leak = 0`，分位阈值 `q20..q80` 仅由训练年内部 OOF 生成；`30m` EXT 扣抵 `31284` 槽 `max_abs_err = 3.91e-14`、`atr60_max_abs_err = 4.55e-13`。 |
| 3. 6 章真数与证据对账 | `PASS` | 逐行核验 `FLARE_FUNNEL_TRUTH_TABLE_2016_2017.md`（第 `1-6` 章）及 `REPORT.md` 对 `ch1..ch5`、`flare_movie_tensor_meta.json`、`ext_deduction_parity_30m.json`、`summary.json`，差异 `0` 处；直读 `stage1_flares_1617.parquet` 复算 `ch1/ch4/ch5` 核心计数与均值，差异 `0` 处。 |
| 4. 代码配额、卫生与封包 | `PASS` | `total_py_lines = 2554 <= 2600`（`src` `2092` + `verify.py` `311` + `tests` `151`）；`val_share = 462 / 2554 = 0.1809 <= 0.25`；图像文件 `0`；宿主机路径泄漏 `0`；`REVIEW.zip` 零私有二进制；`10` 项篡改测试（`T01..T10`）全拦截。`ARTIFACT_MANIFEST.json`、`REVIEW.zip`、`DELIVERY.json` 与磁盘 `evidence/verify_report.json`（SHA-256 `3d4b4dc6a53ec90b...`）零漂移对齐。 |

## 2. 整改闭环复核（Remediation Verified）

1. **清单不动点对齐**：复核时 `ARTIFACT_MANIFEST.json`（`23` 项）、`REVIEW.zip`（`24` 成员）与磁盘 `evidence/verify_report.json` 逐文件 SHA-256 及字节数 `0` 偏差；写入本审计文件后须按同样不动点序列重封（`seal -> verify --local --public --tamper-test -> seal -> verify --local --public --tamper-test -> verify --public`）确保最终 `24` 文件清单零漂移。
2. **验证器加固**：`verify.py` 的 `check_real_prefix_score_invariance` 已同时覆盖 `["240m", "1d"]` 双 HTF 挂载（`feature_diff = 0.0`、`score_diff = 0.0`）；`T06_PREFIX_LOOKAHEAD` 已改为向 `extract_stage2_features_and_movies` 注入真实 `1` 棒未来收盘泄漏并验证门禁拦截。

## 3. 非阻断方法学注记（Non-Blocking Caveats）

1. **量纲与品种尺度代理**：`30m` Logit 第 `1` 正/负权重为 `g6_amp_ticks`（`+0.2887`）与 `g6_risk_ticks`（`-0.3913`）。原始跳数跨品种不可比（`DCE.p` 中位 `12.9t` vs `SHFE.sn` `49.2t`），同时编码了品种刻度代理与 `ATR20/R1` 比值，后续进实盘模型须改为纯无量纲比值。
2. **LOSO 非严格时间外推**：`LOSO` 跨品种折在 `2016-2017` 全时段同步训练与测试，受同板块（如 `CZCE.OI`/`DCE.p`）同期联动影响，仅能作跨品种泛化参考，不能替代 `2016->2017` 时间盲测。
3. **几何尺子边界**：`Y2` 跑手尺子为 `0` 成本/`0` 滑点，且跳空穿损按 `-1.0R`/`0.0R` 截断未计穿损；第 `1/2` 章 `Stage 1` 口径含 `108` 笔跨年禁区样本，而 `Stage 2` OOF 子集已剔除之。
