# `core_v2` 公共核心隔离与 17 项等价合同对照报告（`evidence/core_compatibility.md`）

## 1. 适用范围声明、旧套件受阻定性与历史脚注（诚实边界）

- **新版核心版本**：`core_v2.0.0`（独占隔离目录 `work/evo_ev02_02a_core_v2_v1/src/core_v2/`，`9` 个纯标准库模块）。
- **批准适用范围**：**仅限 `< 1704067200`（`2024-01-01 00:00:00+08:00` 右开）`D10` 十品种研究与 `EV03` 真实成交桥**；默认拒绝 `data_cutoff=None`、`>= 1704067200`、`T5`、非 `D10` 与未登记路径。
- **实盘 `live_monitor` 切换范围说明（`CORE_V1_SPEC.md` L59）**：`core_v2` **未**在 `2025/2026` 实盘数据上测试，也**未**导入或修改 `live_monitor/`；实盘切换属未授权独立事项，本报告不伪称已测 `live_monitor` 实盘 2026 数据。`test_16` 与 `test_17` 通过完全独立编写的规范参考实现 `src/spec_reference.py`（`0` 处 `core_v2` 内部导入）完成逐笔与逐位等价核验。
- **旧 `core_v1` 测试套件永久状态**：`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（本单仅对 `e08_backtest/core_v1/tests/test_core_v1.py` 执行静态文本与 AST 只读审计，`executed = False`，`imported = False`；`FROZEN.sha256` 全部 `11` 个文件字节零改动）。
- **旧测试静态 AST 审计定位**：`TestCoreV1Spec17.setUpClass`（L54–L64）硬编码 `2026-11-09T15:00:00+08:00` 与 `KQ.i@DCE.p`，阻塞全部 `17/17` 测试；直接受污测试含 `test_01`（`2025/2026` 日期 + `CFFEX.IM/GFEX.lc`）、`test_09`（`CFFEX.IM/GFEX.lc`）、`test_15`（`1710003600` 即 `2024` + `CFFEX.IM`）、`test_16`（`live_monitor`）与 `test_17`（`e08_backtest.engine` + `2026-11-09`）。
- **历史事故脚注永久保留**：`INC-E01-S2-01`（品种 `DCE.p`，定性 `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`，本单 `02a` 新增 `>= 2024` 暴露 `= 0`）。

## 2. `core_v1 -> core_v2` 模块级结构变更

| 模块 | 核心改动 | 工程影响 |
| :--- | :--- | :--- |
| `guard.py (NEW)` | Default-deny InputManifestGuard, D10 whitelist, cutoff!=None & <1704067200 lock, ADV-CP1-GEM-01 dual-lock raw Parquet reader, runtime zero-network & parent+child sys.addaudithook trace | Eliminates setUpClass 2026 leak, T5 access, outcome-column injection, and network exposure |
| `timeline.py` | Fixed infer_tf_label '585m'->'240m' on equal-trading-min session bars; preserved explicit bar_close_ts & enforced ADV-01C-RT-01 parent_available_ts <= micro_close_ts | Resolves active core_v1 test_02 defect while strengthening causal alignment |
| `data.py` | Removed research-ui/data_adapter.py import; routed all Parquet reads through guard.py; restricted universe to approved D10 with exact tick & multiplier; added pure-stdlib E01 session-bar aggregator | Zero legacy imports, zero T5 contamination, 10/10 exact cost_table.json parity |
| `portfolio.py` | Removed hardcoded CUT_2026_07; added SymbolRiskBook absorbing ADV-EV30-01 independent per-symbol held_symbols release | Zero hardcoded 2026 constants; multi-symbol concurrent close releases symbol immediately |
| `baselines.py` | Tightened Self-Check B from (n_seeds=8, tol=0.10) to (n_seeds=32, |mean_x2|<=0.05, |z_x2|<=2.5, |mean_nostop|<=1e-12) with fast bit-exact windowed antithetic simulator | Resolves active core_v1 test_14 0.1002 finite-sample noise WITHOUT loosening tolerance |
| `report.py` | CORE_VERSION='core_v2.0.0', build_core_manifest rejects cutoff=None & >=1704067200, removed data_adapter.py SHA256 coupling | 100% self-contained manifest & JSON-backed Markdown report verification |

## 3. 完整 17/17 合同逐条对照表（原断言 / 新夹具 / 差异 / 等价依据 / 负例变异）

| 编号 | 合同项 | 原 `core_v1` 状态与缺陷 | `core_v2` 合成 + `< 2024` `D10` 夹具 | 等价依据 | 负例变异拦截 | 结果 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `test_01` | `no_lookahead_truncation_invariance` | Blocked by setUpClass 2026-11-09; body hardcoded 2025/2026 dates & T5 symbols CFFEX.IM/GFEX.lc (L84-L89) | S: build_synthetic_dual_branch_series (900x4 bars <1704067200) 3 cutoffs + 1-bar lookahead shift ; D10: 5 D10 symbols ['CZCE.OI', 'DCE.p', 'INE.sc', 'SHFE.ni', 'DCE.jm'] x 5 pairs x 3 pre-2024 cutoffs + anchored entry/exit + single-contract CZCE.OI305 | Exact mathematical invariant: causal truncation at any t < 1704067200 with live tail produces 0 signal/exit/account diffs; T5 & post-2023 replaced by approved D10 pre-2024 | `1_bar_macro_lookahead_shift` (`caught=True`) | `PASS` |
| `test_02` | `macro_to_micro_causal_alignment_and_240m_inference` | Active core_v1 defect: AssertionError '585m' != '240m' on equal-trading-minute session bars; no parent_available_ts check | S: Synthetic CN-session equal-trading-min 240m (reproduces '585m' in v1, returns '240m' in v2) + overnight 240m + late-published parent ; D10: 5 real D10 regimes ['CZCE.OI', 'DCE.p', 'INE.sc', 'SHFE.ni', 'DCE.lh'] + 2 single-contract 1m->240m segments + ADV-01C-RT-01 late-publication probe | Strict upgrade over core_v1: fixes 585m bug via metadata/bar_minutes/break-stripped active span AND enforces both close_ts<=micro_open_ts and parent_available_ts<=micro_close_ts | `late_published_parent_available_ts_gt_micro_close_ts` (`caught=True`) | `PASS` |
| `test_03` | `mixed_timeframe_sorting_by_bar_close_timestamp` | Blocked by setUpClass 2026-11-09 | S: 15m (open+1800 -> close+2700) vs 60m (open+0 -> close+3600) at <1704067200 ; D10: Real <2024 CZCE.OI 5-pair mixed stream (449 accepted trades) | Identical sorting key (entry_close_ts, QUALITY_PRIO) verified on both synthetic inversion and real 5-pair stream | `open_ts_vs_close_ts_order_inversion` (`caught=True`) | `PASS` |
| `test_04` | `touch_ma_bounded_and_long_short_mirror` | Blocked by setUpClass 2026-11-09 | S: Normal pullback, waterfall below MA35, deep wick >0.5 ATR, and exact reflection around 200.0 ; D10: Real <2024 CZCE.OI signal bars (50 checked with exact reflection) | Identical formula; 0 mirror errors on both synthetic and real D10 bars | `waterfall_below_ma35_rejected` (`caught=True`) | `PASS` |
| `test_05` | `signed_dist_ma_opposite_signs` | Blocked by setUpClass 2026-11-09 | S: Long & Short +/-2.5 ATR extension vs break ; D10: Real <2024 CZCE.OI signal bars (50 checked) | Exact signed ATR normalization formula with zero-ATR ValueError guard | `zero_atr_raises_value_error` (`caught=True`) | `PASS` |
| `test_06` | `turn_sync_requires_all_four_elements` | Blocked by setUpClass 2026-11-09 | S: 4 individual ablation mutations on 9-bar MA fixture ; D10: Real <2024 CZCE.OI L0_Base signals (30 verified + partner-sync ablation) | Identical 4-element bend & sync contract verified on synthetic ablations and real L0_Base entries | `remove_partner_ma_sync_fails_trigger` (`caught=True`) | `PASS` |
| `test_07` | `same_bar_breakeven_arm_and_intrabar_retrace` | Blocked by setUpClass 2026-11-09 | S: Long & Short mirror same-bar +2R -> retrace bar (+1.15R exact) ; D10: Real <2024 5-symbol x 5-pair simulated trades (142 sl_intrabar_retrace events audited: 91 at +2R arm bar, 51 at +4R trail step-up bar) | Exact same-bar arm-then-retrace causal OHLC logic; all leg1_closed=True, breakeven_idx<=exit_idx, ret_r>=+1.15R, 0 mislabeled as sl_gap | `mislabeled_as_sl_gap_rejected` (`caught=True`) | `PASS` |
| `test_08` | `gap_stop_fills_at_open_price` | Blocked by setUpClass 2026-11-09 | S: Long gap open=84 < sl=90 -> exit_p=84.0, ret_r=-1.6R (not -1.0R) ; D10: Real <2024 5-symbol x 5-pair sl_gap trades (385 total, up to 100 verified exit_p == O[exit_idx]) | Exact open-fill gap stop execution verified across synthetic and real gap-stop fills | `clamping_gap_fill_to_sl_p_fails` (`caught=True`) | `PASS` |
| `test_09` | `per_symbol_real_d10_tick_and_multiplier` | Blocked by setUpClass 2026-11-09; body tested T5 symbols CFFEX.IM (L475) & GFEX.lc (L482, whose tick changed 50->20 in 2024-12) | S: All 10 D10 symbols + contract code regex (DCE.p2309, CZCE.OI305) + UNKNOWN.xyz KeyError + T5 CoreV2GuardError ; D10: 10/10 exact tick_size & multiplier cross-check against static cost_table.json (0 e08_backtest imports) | Exact tick/multiplier registry restricted strictly to D10 (10/10 verified vs cost_table.json) | `unknown_and_t5_symbols_rejected` (`caught=True`) | `PASS` |
| `test_10` | `branch_isolation_strict_min3_5ma_bounds` | Active core_v1 defect: AssertionError 0 not greater than 0 (empty Min3_5MA on short 2025-07..2026-11 window) | S: Synthetic dual-branch series (Min3_5MA=2, L0_Base=30, loose_leaks=3) ; D10: Multi-year 2016-2023 <1704067200 CZCE.OI & DCE.p 240m->60m (both non-zero, 0 overlap, loose mutation leaks >0) | Exact branch isolation bounds preserved; multi-year pre-2024 D10 + synthetic dual-branch ensure non-vacuous test + negative loose-threshold mutation | `strict_deep_fan_false_leaks_le12_into_min3` (`caught=True`) | `PASS` |
| `test_11` | `true_flip_same_bar_same_price_opposite_side` | Blocked by setUpClass 2026-11-09 | S: Synthetic 36 signals flipped 1:1 ; D10: Real <2024 CZCE.OI (104) & DCE.p (116) 240m->60m signals | 100% trade-for-trade entry_idx, entry_p, and negated side match | `unflipped_side_detected` (`caught=True`) | `PASS` |
| `test_12` | `unbiased_random_baseline_shuffle_before_cooldown` | Blocked by setUpClass 2026-11-09 | S: Synthetic env_pool 12 seeds exact repeatability ; D10: Real <2024 CZCE.OI 240m->60m (target_n=94, n_seeds=20, env_pool=4599) | Identical shuffle-before-cooldown unbiased sampler and seed determinism | `cooldown_lt_6_or_outside_env_pool_rejected` (`caught=True`) | `PASS` |
| `test_13` | `self_check_a_no_stop_long_plus_short_zero` | Blocked by setUpClass 2026-11-09 | S: Synthetic 60m bars max_abs_L+S < 1e-12 ; D10: Real <2024 CZCE.OI (26 pairs) & DCE.p (26 pairs) | Exact algebraic symmetry of unstopped L+S return before cost | `asymmetric_offset_breaks_1e_12` (`caught=True`) | `PASS` |
| `test_14` | `self_check_b_shuffled_increments_zero_mean` | Active core_v1 defect: AssertionError mean 0.1002 > 0.10 at n_seeds=8 on short 16m window (finite-sample SE ~ 0.07-0.11R) | S: Synthetic martingale n_seeds=32 (mean_x2=0.010222, se=0.03597, z=0.2842, mean_ns=0.00e+00) ; D10: Real <2024 CZCE.OI (mean_x2=0.013871, z=0.6541) & DCE.p (mean_x2=0.006753, z=0.2825) n_seeds=32 | STRICTLY TIGHTENED (never loosened): tol cut in half from 0.10 to 0.05 + |z|<=2.5 + |mean_nostop|<=1e-12 with n_seeds=32 + positive-drift mutation fails | `positive_drift_0_15_atr_fails_zero_mean` (`caught=True`) | `PASS` |
| `test_15` | `shared_account_cross_tf_dedup_max_total_r_and_adv_ev30_01` | Blocked by setUpClass 2026-11-09; body used t_close=1710003600 (2024) & CFFEX.IM (T5) & lacked ADV-EV30-01; portfolio.py had hardcoded CUT_2026_07 | S: D10-only <1704067200 6-candidate dedup + SymbolRiskBook ADV-EV30-01 independent release ; D10: Real <2024 5 D10 symbols x 5 pairs unified account (2169 accepted, max_total_r=3.0) | Preserves exact K=1 dedup & max_total_r cap, removes CUT_2026_07, and adds ADV-EV30-01 independent per-symbol release | `global_U_only_release_fails_adv_ev30_01` (`caught=True`) | `PASS` |
| `test_16` | `independent_spec_reference_trade_for_trade_parity` | Imported live_monitor (L715) and read unpinned 2026 live bars; forbidden under EV02 zero-legacy-import & <1704067200 boundary | S: Independent src/spec_reference.py (0 core_v2 imports) matches core_v2 100% trade-for-trade on synthetic 240m->60m ; D10: Independent src/spec_reference.py matches core_v2 100% trade-for-trade across CZCE.OI & DCE.p x (240m->60m, 60m->15m) <1704067200 | Honest equivalence within authorized scope (<1704067200 D10 research/fill bridge). Production live_monitor cutover is explicitly NOT tested on 2026 data and remains a separate unauthorized item per CORE_V1_SPEC.md L59. | `perturbed_exit_price_fails_parity` (`caught=True`) | `PASS` |
| `test_17` | `report_numbers_ast_sys_modules_and_prepare_series_parity` | Imported e08_backtest.engine (L791) and pinned 2026-11-09 in manifest (L802); blocked by setUpClass | S: AST 9 core_v2 files + sys.modules 0 forbidden + gap/invalid prepare_series ref parity + inline-backtick tamper test ; D10: Real <2024 CZCE.OI & DCE.p 60m (3000 bars) prepare_series 100% parity + core_v2 manifest (<1704067200) | Independent O(N*P) reference verifies bit-for-bit SMA{3..300}+ATR14 without importing e08_backtest.engine; report verification strictly tightened | `tampered_inline_backtick_numbers_caught` (`caught=True`) | `PASS` |

## 4. 三大历史缺陷单列深析（`test_02`、`test_10`、`test_14`）

### 4.1 `test_02`：等交易分钟 `240m` Session Bars `'585m'` 缺陷定量复现与根因修复

- **根因机理**：Equal-trading-minute 240m session bars on 23:00-night CN futures (345 trading min/day = 240m [21:00->11:15] + 105m remainder [11:15->15:00]) have open-to-open diffs alternating between 51,300s (855m) and 35,100s (585m). Every diff crosses a non-trading break, so core_v1's 10th-percentile open-diff lands at 35,100s (585m), exceeding +/-25% of 14,400s (240m) and falling through to f'{sec//60}m' = '585m'.
- **合成验证**：等交易分钟合成 `240m` 棒上 `core_v1` 朴素算法复现 `585m`，`core_v2` 返回 `240m`；合成跨夜 `240m` 棒返回 `240m`。
- **`ADV-01C-RT-01` 迟发父棒拦截**：在真实 `< 2024` `CZCE.OI` `240m->60m` 注入 `+4h` 发布延迟后，`core_v2.timeline.build_macro_to_micro_map` 实时拦截并回退 `3` 根微棒，确保 `parent_available_ts <= micro_close_ts`。

| `D10` 品种 | `240m` 棒数 | 开盘差 P10（分钟） | `core_v1` 朴素推断 | `core_v2`（带元数据） | `core_v2`（仅时间戳） | `60m` 推断 | 微棒因果违例 |
| :--- | ---: | ---: | :--- | :--- | :--- | :--- | ---: |
| `CZCE.OI` | 3775 | 615 | `615m` | `240m` | `240m` | `60m` | 0 |
| `DCE.lh` | 722 | 1440 | `1d` | `240m` | `1d` | `60m` | 0 |
| `DCE.p` | 3775 | 615 | `615m` | `240m` | `240m` | `60m` | 0 |
| `INE.sc` | 4007 | 240 | `240m` | `240m` | `240m` | `60m` | 0 |
| `SHFE.ni` | 3775 | 720 | `720m` | `240m` | `240m` | `60m` | 0 |

- **真实主力单合约 `1m -> 240m` 验证**：
  - `CZCE.OI305`（`CZCE.OI`，`295` 根 `240m` 棒）：`core_v1` 朴素推断 `585m` -> `core_v2` 带元数据 `240m` / 仅时间戳 `240m`。
  - `DCE.p2309`（`DCE.p`，`290` 根 `240m` 棒）：`core_v1` 朴素推断 `585m` -> `core_v2` 带元数据 `240m` / 仅时间戳 `240m`。

### 4.2 `test_10`：`Min3_5MA` 与 `L0_Base` 分支隔离与松阈值负例必败

- **旧缺陷成因**：Min3_5MA is a rare deep-fan branch (1.2 < dist_m20 <= 1.75) firing ~1-4 times per 2,000+ 60m bars. On data_adapter's short 16-month default window (2025-07-01..2026-11-09) on a single symbol DCE.p, Min3_5MA had 0 hits, causing `AssertionError: 0 not greater than 0`.
- **合成双分支夹具**：`Min3_5MA = 2`、`L0_Base = 30`、重叠 `= 0`；松阈值变异（`strict_min3_deep_fan=False`）立即向 `Min3_5MA` 泄漏 `3` 笔 `dist_m20 <= 1.2` 越界信号并触发必败。

| `< 2024` `D10` 真实夹具（`240m->60m`） | 总信号 | `Min3_5MA` 笔数 | `Min3_5MA` 区间 | `L0_Base` 笔数 | `L0_Base` 区间 | 重叠 | 松阈值泄漏（`<=1.2`） |
| :--- | ---: | ---: | :--- | ---: | :--- | ---: | ---: |
| `CZCE.OI` | 104 | 5 | (1.228, 1.502] | 87 | [-0.255, 1.192] | 0 | 7 |
| `DCE.p` | 116 | 6 | (1.248, 1.727] | 95 | [-0.264, 1.166] | 0 | 1 |

### 4.3 `test_14`：洗牌鞅零均值定量诊断与收紧容差验证（严禁放宽容差）

- **旧缺陷定量归因**：Under no_stop=True, antithetic post-entry reflection cancels pathwise to exact 0.0 (<=1e-12) for every pair. Under X2_stag48_unlim_runner, the stopping time is nonlinear and right-skewed (-1R stop vs +2R scale + unlimited runner), so although E[ret_r]=0 by Doob's Optional Stopping Theorem on a zero-drift martingale, each antithetic pair average 0.5*(X+X') retains substantial finite-sample variance (pair SD ~ 0.8-1.2R). On core_v1's short ~16-month (2,400-bar) window with only n_seeds=8, few signal pairs occur and SE ~ 0.110935R, making |mean|=0.1002 a routine ~1-1.5 sigma fluctuation rather than a lookahead/code bias.
- **短窗 `2400` 棒 × `8` 种子有限样本标准误复现（`< 2024` `DCE.p` 切片 `4` 次重复）**：平均 `SE(X2) = 0.110935`，证明 `0.1002` 属少种子非线性停时有限样本波动而非代码偏置。
- **收紧后 `core_v2` 硬门（严于 `core_v1` 的 `0.10`）**：`n_seeds = 32`，要求 `|mean_nostop_r| <= 1e-12`、`|mean_x2_r| <= 0.05` 且 `|z_x2| <= 2.5`。
- **正漂移负例变异（`+0.15 ATR/bar`）**：`mean_x2_r = 2.662236`、`z_x2 = 6.4026`，`passed = False`（`caught = True`）。

| 夹具（`n_seeds = 32`） | 配对数 `n_pairs` | 总笔数 | `mean_nostop_r` | `mean_x2_r` | `se_x2_r` | `z_x2` | 结果 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| 合成零漂移鞅 (`240m->60m`) | 577 | 1154 | 0.0 | 0.010222 | 0.03597 | 0.2842 | `PASS` |
| `< 2024` `CZCE.OI` (`240m->60m`) | 2201 | 4402 | 0.0 | 0.013871 | 0.021207 | 0.6541 | `PASS` |
| `< 2024` `DCE.p` (`240m->60m`) | 1809 | 3618 | 0.0 | 0.006753 | 0.023903 | 0.2825 | `PASS` |

## 5. 隔离、防篡改与开文件审计摘要

- **合成越界哨兵**：`14/14` 全通过（含 `cutoff=None`、`1704067200`、`2026-11-09`、`CFFEX.IM`、`GFEX.lc`、`SHFE.rb`、`T5` 路径、未登记路径、路径穿越、`ADV-CP1-GEM-01` 黑/白名单、子进程 `socket.connect`、子进程禁区 `open` 与 `os.listdir`）。
- **父+子进程 `sys.addaudithook` 轨迹（`evidence/file_access_trace.jsonl`）**：共记录 `85` 条事件（父进程 `44` 条，子进程 Parquet 工作器 `37` 条含 `36` 次获批 `< 2024` `D10` 只读开文件，哨兵实时拦截 `4` 次，生产非法打开 `= 0`，实际打开禁区文件 `= 0`）。
- **零旧包导入与零网络模块**：`src/core_v2/` 全部 `9` 文件与全包 `17` 文件 AST 违规 `= 0`，父进程运行末 `sys.modules` 禁用模块数 `= 0`。
