# ProjectAI · E00 (WO-00 Rev.2) 合成工程与接线自测报告

- **工单 / 设计版本**: `E00` (`WO-00 Rev.2`) · `LC5-RC2`
- **基线代码提交**: `codex/stop-r2p1-closure-archive` @ `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93`
- **最高允许结论**: `INTERFACE_PASS` / `CALIBRATION_NOT_RUN` / `PENDING_INDEPENDENT_REVIEW`
- **数据域与隔离**: 仅 `S` 域；真实行情读取 `0` 次；生产模块导入 `0` 个；正式校准种子消耗 `0` 个。

## 1. 8 个公共组件交付与独立验证

| 组件 | 状态 | 说明 |
|---|---|---|
| `src/contracts.py` | `PASS` | Domain/clock pre-load admit, BarPrefix truncation, canonical keys, world-layer rejection, transitive DAG ablation. |
| `src/scale_atr60.py` | `PASS` | STRICT_SINGLE_CONTRACT_OWN_BARS ATR60, local C_t mirroring (<=1e-12), scaling invariance, contraction vs ATR denom decomp. |
| `src/world_targets_fp.py` | `PASS` | WORLD_CLOSE/R2_NEXT_NET/TRADE_FILL separation, P1-02 physical adverse wall, dual-touch open/subbar arbitration, censoring, post-exit world path. |
| `src/vol_baselines_b0_b1.py` | `PASS` | V0/V1/V1_spline/proxy controls fitted strictly on train fold, deterministic L2 logistic/Ridge, shallow tree budget parity adapter. |
| `src/split.py` | `PASS` | Expanding annual folds, maturity & span purging, 4-bar embargo, fixed-pool wave weights, W2 overlap groups, dense-U 32-bar fixed blocks. |
| `src/calibration_n3_v3.py` | `PASS` | Strict equal-length whole-group v3A, conditional-null v3B, symmetric refit/re-selection, Wilson 95% z=1.95996398454 gate & exact binomial math. |
| `src/action_fork_stub.py` | `PASS` | Deep-copy fork isolation, fill_bridge_g0_sha gate, fixed R_ref=5,000 RMB, P1-06 risk budget (no profit scaling), world-layer guard. |
| `src/verify.py` | `PASS` | Independent reconstruction from raw inputs/row evidence, manifest SHA-256 audit, duplicate-key & tamper non-zero exit detector. |

## 2. 14 组正反验收夹具逐项结论（01–14）

| 编号 | 夹具名 | 结论 | 最大误差 | 触发反例/保护码 |
|---|---|---|---:|---|
| `01` | `future_bar_and_unclosed_htf_invariance` | `PASS` | `0.00e+00` | `UNCLOSED_OR_FUTURE_HTF_BAR, FUTURE_BAR_ACCESS_DENIED` |
| `02` | `future_val_and_neighbor_tamper_invariance` | `PASS` | `0.00e+00` | `VALIDATION_ROW_IN_FIT` |
| `03` | `simulated_2024_isolation_and_cutoff_rejection` | `PASS` | `0.00e+00` | `admit:SEGMENT_EXCEEDS_CUTOFF, domain:FORBIDDEN_DOMAIN_ACCESS, split:POST_CUTOFF_EVENT_IN_SPLIT, v3A:V3A_POST_CUTOFF_DONOR` |
| `04` | `local_ohlc_mirror_symmetry_and_positive_domain` | `PASS` | `6.81e-15` | `MIRROR_NONPOSITIVE_PRICE_DOMAIN` |
| `05` | `proportional_scale_invariance` | `PASS` | `6.22e-15` | `UNSCALED_COST_RATIO_DRIFT` |
| `06` | `degenerate_bars_prewarm_and_contract_roll_guards` | `PASS` | `0.00e+00` | `ZERO_ATR, PREWARM_INSUFFICIENT, CONTRACT_BREAK, NON_FINITE_OHLC` |
| `07` | `contraction_geom_vs_atr_denom_and_cause_separation` | `PASS` | `0.00e+00` | `DENOM_ONLY_ATR_EXPANSION, RAIL_BREAK` |
| `08` | `first_passage_physical_wall_and_cost_boundary_p1_02` | `PASS` | `0.00e+00` | `WORLD_CLOSE_NONZERO_COST, COST_AT_OR_ABOVE_WALL_AT_ENTRY` |
| `09` | `same_bar_dual_touch_and_unresolved_sensitivity` | `PASS` | `0.00e+00` | `SUBBAR_OUTSIDE_PARENT_SPAN` |
| `10` | `right_censoring_and_post_exit_world_continuation` | `PASS` | `0.00e+00` | `TRUNCATED_HORIZON, CROSS_FOLD_CUTOFF_CENSORED, CONTRACT_ROLL_CENSORED` |
| `11` | `wave_grouping_weight_conservation_and_dense_u_blocks` | `PASS` | `0.00e+00` | `DUPLICATE_PRIMARY_KEY, PURGED_UNMATURED_LABEL, PURGED_EMBARGO_4BAR` |
| `12` | `world_isolation_transitive_ablation_fork_and_p1_06_risk` | `PASS` | `0.00e+00` | `world_dict:FORBIDDEN_ACCOUNT_FIELD_IN_WORLD_LAYER, u_enum:FORBIDDEN_ACCOUNT_FIELD_IN_WORLD_LAYER, world_snap:ACTION_SNAPSHOT_PASSED_TO_WORLD_SCORER, bridge:MISSING_FILL_BRIDGE_G0_SHA` |
| `13` | `null_wiring_cheat_interception_and_wilson_fpr_cutoffs` | `PASS` | `0.00e+00` | `ASYMMETRIC_C_BUDGET, FROZEN_TOPK_CHEAT, FUTURE_OR_POST_CUTOFF_DONOR, INSUFFICIENT_C_GRID` |
| `14` | `p1_signal_wiring_replay_determinism_and_wilson_power_cutoffs` | `PASS` | `0.00e+00` | `DUPLICATE_REP_IDS_DETECTED, FORMAL_SEED_NAMESPACE_LOCKED` |

- **14 组汇总**: `14/14` 通过，`fixtures_hash = a173fad9eb991caf...`

## 3. 8 场景 × 5 次（共 40 次）工程接线演练汇总

> 本表仅为 `E00_SMOKE` 工程接线与数据流验证，**不构成统计功效或误报率校准结论**（`CALIBRATION_NOT_RUN`）。

| 场景 | 演练次数 | v3A 状态 | v3B 状态 | 实标均值 ΔAUC (5次均值) | v3B 零标均值 ΔAUC (5次均值) | 对称审计 |
|---|---:|---|---|---:|---:|---|
| `N0` | 5 | `OK` | `OK` | `-0.0024` | `-0.0019` | `PASS` |
| `N1` | 5 | `OK` | `OK` | `+0.0030` | `-0.0173` | `PASS` |
| `N2` | 5 | `NOT_APPLICABLE_NON_EXCHANGEABLE` | `OK` | `+0.0116` | `-0.0052` | `PASS` |
| `N2_STEP` | 5 | `NOT_APPLICABLE_NON_EXCHANGEABLE` | `OK` | `+0.0157` | `+0.0196` | `PASS` |
| `N3` | 5 | `HOLD_LOW_EXCHANGEABILITY` | `OK` | `-0.0104` | `-0.0006` | `PASS` |
| `N4` | 5 | `NOT_APPLICABLE_NON_EXCHANGEABLE` | `OK` | `-0.0172` | `-0.0045` | `PASS` |
| `P1` | 5 | `NOT_APPLICABLE_NON_EXCHANGEABLE` | `OK` | `+0.1217` | `-0.0003` | `PASS` |
| `P2` | 5 | `NOT_APPLICABLE_NON_EXCHANGEABLE` | `OK` | `-0.0217` | `-0.0066` | `PASS` |

- **唯一演练 ID 数**: `40/40`，全部来自 `E00_SMOKE` 命名空间，正式保留种子 `0` 消耗。

## 4. Wilson 95% 统计门与物理逆墙数学对拍（纯数学夹具，非统计实绩）

- 双侧 Wilson 95% 取精确 `z = 1.95996398454`；`N=2000` 临界四元组 `floors['2000'] = [126, 174, 1564, 1636]`。
- `N=200, k=10` 上界 = `8.9578%`；真误报率 `5%` 下 `N=200, k<=7` 过门率 = `21.3305%`；`k>=18 / >=19` 单侧精确 p = `0.012089 / 0.005824`；真 `10%` 检出率 = `62.7581%`。
- `N=2000` 真 `5%` 误报过门率 = `99.5743%`；真 `10%` 误报拒判率 = `97.7579%`；真 `85%` 功效过门率 = `99.9959%`；`-1.3` 阶跃总体 OLS `R^2 = 61.97%`。

| 门类 (N=2000 数学夹具) | k | Wilson 下界 | Wilson 上界 | 数学判界 | 允许作为正式统计 PASS |
|---|---:|---:|---:|---|---|
| `FPR` | 126 | `5.3167%` | `7.4509%` | `PASS` | `False` |
| `FPR` | 127 | `5.3627%` | `7.5047%` | `HOLD` | `False` |
| `FPR` | 173 | `7.4959%` | `9.9626%` | `HOLD` | `False` |
| `FPR` | 174 | `7.5426%` | `10.0157%` | `FAIL` | `False` |
| `POWER` | 1564 | `76.3373%` | `79.9545%` | `FAIL` | `False` |
| `POWER` | 1565 | `76.3887%` | `80.0029%` | `HOLD` | `False` |
| `POWER` | 1635 | `79.9969%` | `83.3814%` | `HOLD` | `False` |
| `POWER` | 1636 | `80.0486%` | `83.4295%` | `PASS` | `False` |

## 5. 篡改反测与独立验证结果

- 原始包 `verify.py` 退出码 = `0`（`bundle_passed = True`）。
- 篡改反测 `7/7` 项全部返回非零退出码：

| 攻击编号 | 攻击类型 | 退出码 | 检出项 |
|---|---|---:|---|
| `T01_DELETE_FOLD_ROW` | `Delete 1 row from fold_proof.json` | `2` | `artifact_manifest, fold_proof_integrity` |
| `T02_DUP_KEY_SAME_ROWCOUNT` | `Replace last row in fold_proof.json with duplicate key (total row count unchanged)` | `2` | `artifact_manifest, fold_proof_integrity` |
| `T03_FLIP_FIXTURE_LABEL` | `Flip Fixture 08 sweep state in evidence/fixtures_evidence.json` | `2` | `artifact_manifest, wilson_and_fp_math, fixtures_14_integrity` |
| `T04_CORRUPT_DONOR_YEAR` | `Inject wrong-year + future maturity donor in evidence/donor_traces.json` | `2` | `artifact_manifest, smoke_40_and_donors` |
| `T05_RIBBON_RESLICE_DONOR` | `Mix two donor groups inside one recipient wave in evidence/donor_traces.json` | `2` | `artifact_manifest, smoke_40_and_donors` |
| `T06_INFLATE_VERDICT` | `Tamper results.json verdict to claim CALIBRATION_PASS` | `2` | `artifact_manifest, protocol_and_verdict` |
| `T07_CORRUPT_PROTOCOL_MANIFEST` | `Modify PROTOCOL.json without updating ARTIFACT_MANIFEST.json` | `2` | `artifact_manifest, protocol_and_verdict` |

## 6. 正式 N=2,000 规模耗时外推（未运行，仅测速外推）

- 实测单次 E00_SMOKE（32 波/年 × 8 年，1 核纯 Python）最慢场景均值 = `8.0639 s/rep`，均值 = `3.2620 s/rep`。
- 按波数比例（500/32 = `15.625×`）+ `25%` 余量粗略线性外推单环境 `N=2000`（单核纯 Python）≈ `87.50 CPU 核时`，8 环境合计 ≈ `699.99 CPU 核时`。
- **未测声明**: Pure-Python 1-core smoke linear wave-count extrapolation ONLY. Does NOT include full 6-value C-grid or 20,000-rep bootstrap or real-data IO; actual formal N=2000 calibration requires separate budget/authorization and vectorized implementation benchmarked on 1% formal pilot per BLUEPRINT_RC2 §11.

## 7. 资源消耗、预算余量与受保护文件对账

- **本轮单次重建墙钟 / CPU**: `154.41 s`（`2.5735 min`） / `0.042390 core-h`。
- **累计施工总墙钟（含前序试次与自测修复）**: `385.52 s`（`6.4254 min` / 上限 `48 min`，占用 `13.39%`）。
- **累计施工总 CPU 核时**: `0.105363 core-h`（上限 `1.6 core-h`，为 Gemini 复验保留 `53.57 min` 与 `1.8946 core-h`）。
- **峰值内存 / 保留体积**: `43.09 MiB`（上限 `4096 MiB`） / `3.296 MiB`（上限 `256 MiB`）。
- **计量方式与缺口**: Python time.perf_counter() + resource.getrusage(RUSAGE_SELF/RUSAGE_CHILDREN) rolled up across ATTEMPT_LEDGER.jsonl plus current run；缺口：Excludes human reading/approval wait time (per E00 §1); post-seal clean zip replay verification measured separately (~2.7 min) and reported in delivery note without mutating sealed ATTEMPT_LEDGER.jsonl.

