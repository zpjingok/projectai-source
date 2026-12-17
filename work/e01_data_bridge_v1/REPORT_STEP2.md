# E01 Step 2 施工与异常封存报告（`REPORT_STEP2.md`）

> [!CAUTION]
> **工程自判结论：`INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK`**（`CALIBRATION_NOT_RUN` / `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` / `HALTED_PENDING_INDEPENDENT_INCIDENT_REVIEW`）。
> 在执行 `test_core_v1.py` 经 Step 1 静态审计标记为“安全”的 12 项测试子集时，发现 Step 1 AST 扫描漏检了类级夹具 `TestCoreV1Spec17.setUpClass()`（第 53–64 行），该夹具在任意一条测试运行前均无条件调用 `load_pair_data('KQ.i@DCE.p', '240m', '60m', data_cutoff='2026-11-09T15:00:00+08:00')`，导致 `pytest` 子进程意外读取了锁域 `DCE.p`（含 2024–2026）指数数据，且 12 项中 3 项（`test_02 / test_10 / test_14`）运行失败。本轮已按 `E01_ANTIGRAVITY.md` 硬约束 1/5 及 `BLUEPRINT_RC2.md` 第 4.2 节立刻封存报 `INVALID`，如实记入 `EXPOSURE_STEP2.json` 与 `data_access_log_step2.jsonl`，严禁冒报 `E01_PILOT_PASS`。

## 1. 分项状态总览（不隐瞒、不混账）

| 模块 | 实际状态 | 核心事实（全部由 JSON 实测生成） |
|---|---|---|
| **方案 A 预裁（仅 `Cohort_W2_A2_SB1_MainTF`）** | `CLEAN_PASS_ZERO_IM_ZERO_2024_BYTES` | 保留 D 域 `18056` / `20791` 行（剔除 2024 信号 `2735` 行；截尾跨 2024 `e1_exit_ts` `7` 行）；`I_*/M_*` 读取 `0` B；2024 特征读取 `0` B；LFH `local_extra_len=20` 实测命中（中央目录为 `0`）；零越界重叠证明 `True` |
| **方案 B 试点（仅 `CZCE.OI` `60m` 单段）** | `CLEAN_PASS_100PCT_SHA16_AND_PARITY` | 主力段 `CZCE.OI105|2020-12-16|2021-04-15`；`ohlc_w128_sha16` 精确匹配 `64/64`（`100.0%`）；`ATR14` 与 `H8/H16/H32/H48` 净推进最大误差 `0.0` / `0.0`；`d_only_cache` `R4`/`K5` float32 最大误差 `2.265e-07` / `5.852e-08`；8/8 哨兵探针通过；`OBS-01b` 与 `OBS-02` 通过 |
| **方案 C `test_core_v1.py` 12 项子集** | `INVALID_SETUPCLASS_LOADED_LOCKED_2026_DCE_P` | `pytest` 子进程触发 `TestCoreV1Spec17.setUpClass()` 读取锁域 `KQ.i@DCE.p`（至 `2026-11-09`），且结果仅 `9/12` 通过、`3/12` 失败（`test_02, test_10, test_14`）；全套 17 项均受类级夹具污染，列为 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA` |

## 2. 事故根因与暴露账（100% 透明披露）

- **发生位置**：`e08_backtest/core_v1/tests/test_core_v1.py::TestCoreV1Spec17.setUpClass (lines 53-64)`（调用 `load_pair_data('KQ.i@DCE.p', '240m', '60m', data_cutoff='2026-11-09T15:00:00+08:00')`）。
- **漏检原因**：Step 1 的静态 AST 扫描器仅遍历了名称以 `test_` 开头的函数节点，未向上检查所属测试类 `TestCoreV1Spec17` 的 `@classmethod def setUpClass(cls)`。
- **实际暴露边界**：子进程共执行 `2` 次（试点脚本 1 次 + 3 项失败诊断 1 次），加载源为 `market-data/curated/tianqin/` 下的 `KQ.i@DCE.p`（`240m / 60m`）。期间**未打印、未落盘、未查看任何 2024–2026 原始价格或策略指标**（stdout 仅输出 pytest 断言失败文本），且**未污染** `d_only_cache/` 与 `CZCE.OI` 单段试点结果。
- **受保护文件与全局账本**：`all_protected_unchanged = True`，`runs/evolution_ledger.jsonl` 新增 `0` 行（维持 317 行，SHA-256 `ce12cc2e...`），`E00_REVIEW.zip` 与 `E01_STEP1_REVIEW.zip` 字节零改动。

## 3. 方案 A 预裁审计（`Cohort_W2_A2_SB1_MainTF`）

- **Guardrail 3（Pass 1 最小列投影）**：仅投影 `13` 个身份/时间列，结局列投影数 `0`；Pass 2 按 PyArrow 谓词下推读取 `< 1704067200` 成熟行 `18056` 行，输出 `max(signal_close_ts) = 1703689200`、`max(outcome_end_ts) = 1703861100`、`max(e1_exit_ts) = 1703862000`（均 `< 1704067200`）。
- **Guardrail 2（ZIP LFH 字节寻址）**：实测证实原 `.npz` 5 个允许键的本地头 `local_extra_len = 20` 而中央目录 `central_dir_extra_len = 0`；逐成员从 `zi.header_offset` 实地解析本地头后精确命中 `\x93NUMPY`，将 F-order `W.npy`（`20791×194`）按列分块寻址转存为 C-order（`18056×194`），共登记 `1986` 个禁区区间、执行 `1995` 次寻址读、禁区重叠 `0` 次、`I_*/M_*` 读取 `0` B、2024 特征行读取 `0` B。
- **`w2b_v2_strict_outcomes`（仅 `A2_SB1_MainTF`）**：下推读取 `28963` 行，对跨 2024 视野（H8: `10`、H16: `20`、H32: `34`、H48: `50`、E1: `32`）全部置空截尾；与 `meta_D_only` 100% 关联（漏配 `0`、H32 最大差 `0.0`）。
- 其余 3 队列（`A1_ShortTF / B2_MainTF / d1`）未触碰；`d_only_cache/` 仅留本机，严格排除在 `E01_STEP2_REVIEW.zip` 与 Git 提交之外。

## 4. 方案 B 单段试点（`CZCE.OI` `60m` · `CZCE.OI105|2020-12-16|2021-04-15`）

- **双预热物理分表**：`STRICT_SINGLE_CONTRACT_OWN_BARS` 仅用合约自有 `880` 棒（主力前自有 `346` 棒、主力内 `474` 棒、主力后 `60` 棒，0 指数预热）；`LEGACY_RATIO_ANCHORED_PREWARM` 仅在合约首棒前拼接 `14` 棒 `< 1704038400` 指数预热且 `eval_window_mask = False` 通过校验；自有棒区段逐位一致；5m 子棒 `10116` 棒（最大收盘 `1619737200 < 1704067200`）。

| 指标（`CZCE.OI105` `60m`） | STRICT 全主力窗 (`474` 棒) | LEGACY 全主力窗 (`474` 棒) | STRICT A2 端点 (`64` 事件) | LEGACY A2 端点 (`64` 事件) | `< 60%` HOLD |
|---|---:|---:|---:|---:|---|
| `ATR60` | `100.00%` | `100.00%` | `100.00%` | `100.00%` | 否 |
| `ATR240` | `100.00%` | `100.00%` | `100.00%` | `100.00%` | 否 |
| `MA300` | `100.00%` | `100.00%` | `100.00%` | `100.00%` | 否 |
| `MA600` | `46.62%` | `49.58%` | `51.56%` | `56.25%` | **是（均 `< 60%` 标 HOLD）** |

- **旧事件与成本对拍**：`64/64` 精确命中 `ohlc_w128_sha16`；`ATR14` 最大差 `0.0`、`cost_2t` 最大差 `0.0`、`H8/16/32/48` 净推进最大差全为 `0.0`、成熟时间戳差全为 `0`；`d_only_cache` `R[:,4]` 最大差 `2.265e-07`、`K_phys[:,5]` 最大差 `5.852e-08`。`CZCE.OI` 真实 `0t = 0.412`、`1t = 1.412`、`2t = 2.412`，旧 `data_guard.py` 0t 陷阱检测 `True`（多计 `1.000`）。
- **新 `ATR60` 首达四态与退出后路径**：STRICT 与 LEGACY 分别出表，本段 `WORLD_CLOSE` 均为 `{'CLEAN_ADVANCE': 40, 'EARLY_BREAKDOWN': 24}`、`R2_NEXT_NET` 均为 `{'CLEAN_ADVANCE': 37, 'EARLY_BREAKDOWN': 27}`；`64` 笔含 E1 退出事件中世界路径被退出截断 `0` 笔。
- **Guardrail 1（`OBS-01b`）与 `OBS-02`**：真实段 `64/64` 事件的 `STRICT` `ATR60` 全部精确还原为整数 tick 分子分母（最接近边界事件 `sum_tr_60_ticks = 4021`、`atr60 = 4021/60`、`d_price = 4020/4021`、距墙裕度 `0.000249`，落入 `±1e-11` 窄带 `0` 条）；合成反例 `G-E01-ADV-3`（`k=3.7`）与 `G-E01-ADV-4`（`140/60 = 7/3`）均 100% 复现并精确裁决；`OBS-02` 跨架构对拍（容忍 `1e-12`、拦截 `5e-10` 与离散翻转）全部通过；哨兵探针 `8/8` 全部拦截；篡改反测 `6/6` 全检出（含防洗白 `INVALID -> PASS` 攻击）。

## 5. 资源消耗与 Step 3 吞吐外推

- **Step 2 实测消耗**：累计墙钟 `8.19 s`（`0.1365 min` / 192 min 上限）、CPU `0.000984` 核时（/ 12.8 核时上限）、峰值内存 `271.84 MiB`（/ 8 GiB 上限）、GPU `0.0`。
- **Step 3 全量 10 品种外推**：单段耗时 `0.2319 s`（加载 `0.1130 s` + 对账 `0.1189 s`）；按 Step 1 清单 D10 共 `331` 个 2016–2023 主力段计算，单核共享 1m 缓存约 `1.99 min`，最坏非共享 5 周期约 `6.46 min`（`0.1077` 核时），远低于 M 档上限。

## 6. 最小修复建议与当前停机状态

1. 将 Step 1 静态 AST 审计升级为递归检查类级 `setUpClass / setUp` 与模块夹具，正式将 `e08_backtest/core_v1/tests/test_core_v1.py` 全部 `17/17` 项登记为 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA`。
2. 待 ZPJ 与 Gemini 复核本次异常事故后，若签发 `E01 Step 2 Rev.2`：彻底移除对原 `test_core_v1.py` 的 `pytest` 子进程调用，改在 `work/e01_data_bridge_v1/tests/` 下以零外部 I/O 的纯合成夹具复验 `core_v1` 纯函数语义，保持 `FILL_BRIDGE_G0` 为独立专项（未签收前禁开 `A31–A35 / V41`）。
3. **当前已立即停机**，未进入 Step 3，未读取其余 9 品种。
