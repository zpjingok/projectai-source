# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` 独立工程验收报告

## 1. 工程裁决与最高自报边界

- **最高自报上限**：`FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE`（`all_g0_checks_passed = true`）
- **工程引擎版本**：`ev03.0.0-fill-bridge-g0`（依赖 `core_v2`: `core_v2.0.0`，协议 ID `LC5-EVO-D1.2-CP2-02B-EV03-FILL-BRIDGE-G0-V1`）
- **严格数据域**：仅 `D10` 十品种（`10` 品种），严格 `< 1704067200`（实测最大时间戳 `1703862000`，`>= 2024` 行物化 `= 0`，原始读取结局列投影 `= 0`）
- **永久历史脚注保留**：`INC-E01-S2-01`（品种 `DCE.p`，定性 `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`，本单新增 `>= 2024` 暴露 `= 0`）；旧套件永久保持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（`executed = false`）
- **本地行级大表（已排除出 Git 与 `.zip`）**：`work/evo_ev03_02b_fill_bridge_v1/d_only_local/fills_diff.parquet`，行数 `28963`，列数 `57`，大小 `2848198` 字节，SHA-256 `1a8e80476a0f80dbaa2c551359f8530e7e52db381747973772703c7968ecabaf`

## 2. 上游 6 项备忘吸收与核心门禁总表

| 门禁 / 备忘编号 | 实测核验结果 | 状态 |
| :--- | :--- | :--- |
| `ADV-CP1-GEM-01` & `ADV-02A-RT-02`（原始 Parquet 双锁 + 裸列名拦截） | 原始读取 `661` 次；`>= 2024` 物化 `0`；结局列投影 `0`；`label/target/outcome` 均硬拒 | `PASS` |
| `ADV-02A-RT-01`（运行期 `sys.addaudithook` 显式白名单） | 审计轨迹 `702` 条；`repo_other_allowed = 0`；生产非法打开 `0` | `PASS` |
| `ADV-02A-RT-03`（显式 `bar_minutes / close_ts` 元数据） | 全量 `331` 段母棒与 `330` 段 `5m` 子线均通过 `validate_bar_metadata` 硬校验 | `PASS` |
| `ADV-02A-RT-05`（静态 + 动态 AST 零旧包零网络审计） | 审计 `12` 个 `.py` 文件；静态违例 `0`；动态违例 `0` | `PASS` |
| `ADV-EV30-01`（账户层按品种独立释放 `held_symbols`） | 实测独立释放 `11440` 次（他品种仍在持期间释放 `10486` 次） | `PASS` |
| 手算合成边界夹具 & 运行期哨兵 | 合成夹具 `14/14` 通过；运行期哨兵 `14/14` 通过 | `PASS` |
| `cost_table.json` 10 品种 specs 一致性 | `10/10` 品种完全匹配；暂估 (`3RD`) 品种 `4` 个已单列标注 | `PASS` |

## 3. 信号层逐键对账（`A2_SB1_MainTF` `< 1704067200` `D10` 全量）

| 对账维度 | 数值 |
| :--- | ---: |
| 信号总数（`30m / 60m / 240m`） | `28963` |
| 处理主力段数（有 `5m` / 无 `5m` 缺口段） | `331` (`330` / `1`) |
| `E01` `event_uid` 与 `w2b_v2` 键命中 | `28963` |
| `bar_idx_strict` 与 `signal_open_ts / close_ts` 逐棒精确匹配 | `28963` |
| `E01` `R2_NEXT_NET` `1t` / `2t` 路径首触一致数 | `28963` / `28962` |
| `E01` 遗留 `cost_2t_price` 最大绝对误差 | `0.0` |
| 严格自有棒入场状态与 `E01` 严口径一致数 | `28963` |
| 与 `W2-B v2` 旧预热版入场涨跌停差异笔数（已单列归因） | `11` |
| 信号层可成交笔数 / 拒单笔数 | `28851` / `112` |
| 同棒双触未解清笔数（保守 vs 乐观 `1t` 净差合计 `R`） | `44` (`+84.059354R`) |

### 3.1 分周期与分品种信号层拆表

| 周期 | 信号数 | 可成交笔数 | 拒单笔数 |
| :--- | ---: | ---: | ---: |
| `240m` | `2520` | `2476` | `44` |
| `30m` | `17378` | `17334` | `44` |
| `60m` | `9065` | `9041` | `24` |

| 品种 | 信号数 | 可成交 | 拒单 | 平今笔数 | 平昨笔数 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `CZCE.OI` | `3326` | `3317` | `9` | `2049` | `1268` |
| `CZCE.SA` | `1570` | `1565` | `5` | `1059` | `506` |
| `DCE.jm` | `2950` | `2937` | `13` | `1938` | `999` |
| `DCE.lh` | `1019` | `1015` | `4` | `445` | `570` |
| `DCE.p` | `3360` | `3356` | `4` | `2080` | `1276` |
| `INE.sc` | `4229` | `4191` | `38` | `2854` | `1337` |
| `SHFE.ni` | `4296` | `4281` | `15` | `3020` | `1261` |
| `SHFE.ru` | `2999` | `2985` | `14` | `1960` | `1025` |
| `SHFE.sn` | `3425` | `3421` | `4` | `2571` | `850` |
| `SHFE.sp` | `1789` | `1783` | `6` | `1115` | `668` |

## 4. 账户层现金守恒对账（纯工程账本，非策略评优）

| 现金账本项 | 数值（人民币元 / 笔） |
| :--- | ---: |
| 初始现金 / 单笔固定风险预算（`0.5%`） | `1000000.00` / `5000.00` |
| 输入信号 / 账户层实际成交 / 拒单总数 | `28963` / `11440` / `17523` |
| 不足 1 手拒单 (`REJECT_INSUFFICIENT_RISK_BUDGET_FOR_1_LOT`) | `777` |
| 同品种占槽拒单 (`REJECT_SYMBOL_SLOT_OCCUPIED`) | `16634` |
| 账户层平今 / 平昨 / 单手不可再拆 (`lots=1`) 笔数 | `7652` / `3788` / `1647` |
| 账户层毛盈亏合计（元） | `955680.000000` |
| 逐腿手续费合计（开仓 / 平仓 / 合计，元） | `296116.535600` / `257757.156200` / `553873.691800` |
| 滑点合计（`0t` / `1t` / `2t`，元） | `0.000000` / `1735530.000000` / `3471060.000000` |
| 期末现金（`0t` / `1t` / `2t`，元） | `1401806.308200` / `-333723.691800` / `-2069253.691800` |
| 现金守恒最大残差（硬门 `<= 1e-6` 元） | `5.3551048040390015e-09` (`all_within_1e_6 = true`) |
| 账户层同棒双触未解清笔数（乐观减保守 `1t` 差，元） | `13` (`92210.756000`) |

## 5. 三笔最坏跳空穿损成交明细（`top_3_worst_penetration_fills`）

| 序号 | `trade_id` | 品种 / 周期 | 方向 / 手数 | 有效止损价 | 实际成交价 | 穿损点数 / `R` / 元 | 逐腿费 / `1t` 滑点（元） | 离场原因 | `5m` 子线条数 |
| ---: | :--- | :--- | :--- | ---: | ---: | :--- | :--- | :--- | ---: |
| `1` | `T09217` | `DCE.p` `30m` | `-1` / `6` | `7174.0` | `7748.0` | `574.0` / `7.9722R` / `34440.00` | `30.00` / `120.00` | `sl_gap` | `6` |
| `2` | `T03896` | `INE.sc` `60m` | `-1` / `1` | `420.5` | `434.7` | `14.2` / `3.3023R` / `14200.00` | `40.00` / `100.00` | `sl_gap` | `12` |
| `3` | `T01320` | `SHFE.ni` `30m` | `1` / `12` | `86020.0` | `84850.0` | `1170.0` / `3.0789R` / `14040.00` | `72.00` / `120.00` | `sl_gap` | `6` |

## 6. 机制覆盖矩阵（`reason_coverage.json`）

| 机制维度 | 覆盖状态 | 真实 `D10` 样本数 | 合成夹具 | 备注与外推边界 |
| :--- | :--- | ---: | :--- | :--- |
| `intraday_close_today_and_overnight_close_yday` | `REAL_D10_AND_SYNTHETIC_VERIFIED` | `28851` | `FIX_01_NIGHT_OPEN_NEXT_MORNING_CLOSE_TODAY, FIX_02_FRIDAY_NIGHT_TO_MONDAY_AFTERNOON_CLOSE_TODAY, FIX_03_FRIDAY_DAY_TO_MONDAY_MORNING_CLOSE_YDAY, FIX_04_SAME_DAY_REENTER_AND_RECLOSE_TODAY, FIX_13_RC2_1_L602_MULTIDAY_NIGHT_TRAP_AND_12D_HOLIDAY` | 含夜盘->次日早盘平今、周五夜盘->周一午盘平今、周五日盘->周一早盘平昨及RC2.1 L602防跨日夜盘误判；4个第三方费率品种(3RD)标为暂估 |
| `per_leg_0t_1t_2t_monotonic_cost` | `REAL_D10_AND_SYNTHETIC_VERIFIED` | `11440` | `FIX_14_MIRROR_SYMMETRY_AND_ALL10_0T_1T_2T_MONOTONIC` | 0t仅去滑点保留完整双边手续费，绝不对半乱拆预置往返档或重复收费 |
| `gap_stop_penetration_actual_open_fill` | `REAL_D10_AND_SYNTHETIC_VERIFIED` | `1677` | `FIX_07_T12_BE_ARMED_OVERNIGHT_MINUS_3A_GAP_BOTH_LEGS` | 隔夜/跨节跳空越过初始或保本止损一律按实际开盘价成交，已导出3笔最坏穿损含OHLC与5m切片供离线手算 |
| `same_bar_dual_touch_5m_subbar_and_dual_bounds` | `REAL_D10_AND_SYNTHETIC_VERIFIED` | `448` | `FIX_08_DUAL_TOUCH_5M_RESOLVED_VS_AMBIGUOUS_DUAL_BOUNDS` | 5m子线先验完整性校验再逐棒判序；仍同棒双触或命中CZCE.OI701无5m段主取先损保守口径并单列乐观上界 |
| `intrabar_stop_modification_next_bar_effective_only` | `REAL_D10_AND_SYNTHETIC_VERIFIED` | `4235` | `FIX_09_CAUSAL_BE_NEXT_BAR_ONLY_NO_RETROACTIVE_STOP` | 盘中达+1R武装保本仅在决策棒收盘后下一棒(k+1)生效，严禁当棒追溯收紧 |
| `limit_lock_entry_reject_exit_deferral_and_late_fill` | `REAL_ENTRY_LOCK_SYNTHETIC_DEFER_AND_LATE_FILL` | `43` | `FIX_10_LIMIT_LOCK_REJECT_DEFER_AND_LATE_FILL` | 真实D10覆盖同向一字板拒单与逆向一字板延迟平仓；迟发延迟由FIX_10实证并注明离线历史不可外推 |
| `rollover_boundary_forced_roll_old_contract_only` | `REAL_D10_AND_SYNTHETIC_VERIFIED` | `168` | `FIX_11_ROLLOVER_FORCED_ROLL_OLD_CONTRACT_ONLY` | 持仓越过主力切换边界一律按旧主力真实<1704067200价格强制平仓，0跨约拼价 |
| `single_lot_limited_and_insufficient_budget_for_1_lot` | `REAL_D10_AND_SYNTHETIC_VERIFIED` | `2424` | `FIX_06_SINGLE_LOT_LIMITED_NO_SPLIT, FIX_12_ADV_EV30_01_INDEPENDENT_RELEASE_AND_1LOT_REJECT` | 整数手下取整，不足1手硬拒单；lots=1尝试减半触发SINGLE_LOT_LIMITED回退 |
| `mixed_yday_today_fifo_partial_close` | `SYNTHETIC_ONLY_NOT_ACTIVE_IN_SINGLE_SLOT_A2_BASELINE` | `0` | `FIX_05_MIXED_YDAY_TODAY_FIFO_PARTIAL_CLOSE` | 单槽A2基线不触发加仓，由FIX_05手算验证FIFO拆2平昨+1平今；多批加仓暂不放行 |
| `legacy_engine_diff_attribution_no_error_copying` | `REAL_D10_ATTRIBUTED_NO_ERROR_COPYING` | `11` | `FIX_14_MIRROR_SYMMETRY_AND_ALL10_0T_1T_2T_MONOTONIC` | 所有与旧core_v1/E01预置档/W2-B旧预热的差异全部单列归因，零错误复制 |

## 7. 已证准入动作 vs 未证仍锁阻塞动作清单（`FILL_BRIDGE_G0.json`）

### 7.1 已证准入动作（`certified_actions`，仅限 `< 1704067200` `D10` 研究/成交桥）
- `ACT_CERT_01_NEXT_OPEN_SINGLE_CONTRACT_ENTRY`：决策棒t收盘后于同真实主力单合约t+1开盘入场(next_open)与同向一字涨跌停拒单(REJECT_ENTRY_LIMIT_LOCK)（证据：`A2_SB1_MainTF 28,963键100%对齐 + FIX_10`）
- `ACT_CERT_02_GAP_STOP_ACTUAL_OPEN_AND_DEFER`：隔夜/休市跳空穿损按实际开盘价成交(绝不按理想止损价美化)与逆向一字板延迟至首个打开棒开盘（证据：`真实D10跳空穿损 + top_3_worst_penetration_fills + FIX_07/FIX_10`）
- `ACT_CERT_03_5M_SUBBAR_DUAL_TOUCH_WITH_CONSERVATIVE_PRIMARY`：母棒同棒双触下钻同合约5m子线完整性校验与时序仲裁；仍双触或命中CZCE.OI701缺口主取保守先损并单列乐观上界（证据：`330/331段真实5m下钻 + 1/331缺口保守回退 + FIX_08`）
- `ACT_CERT_04_CAUSAL_NEXT_BAR_PROTECTIVE_STOP_UPDATE`：决策棒收盘武装保本/保护止损严格于下一棒(k+1)生效，禁止当棒追溯收紧（证据：`真实D10保本离场轨迹 + FIX_09`）
- `ACT_CERT_05_ROLLOVER_FORCED_ROLL_OLD_CONTRACT`：主力换月边界于旧合约真实<1704067200价格强制平仓(forced_roll)，0跨约拼价（证据：`331段真实换月强制结算 + FIX_11`）
- `ACT_CERT_06_PER_LEG_SETTLE_DAY_COST_0T_1T_2T_AND_CASH_CONSERVATION`：国内期货结算日平今/平昨逐腿费率、0<0t<1t<2t严格单调、整数手下取整(含不足1手拒单与单手不可拆)及ADV-EV30-01按品种独立释放人民币现金守恒(<=1e-6元)（证据：`账户层全量脱敏流水离线重算 + FIX_01..06/12/13/14`）

### 7.2 未证仍锁阻塞动作（`blocked_uncertified_actions`）
- `ACT_BLOCKED_01_MULTI_LEG_PYRAMIDING_AND_MIXED_FIFO_LIVE`：单槽A2基线未在真实多批并持上验证动态加仓与保证金联动，混合今昨FIFO仅由合成夹具FIX_05验真，正式多批加仓仍锁阻塞
- `ACT_BLOCKED_02_DYNAMIC_BROKER_MARGIN_AND_FORCED_LIQUIDATION`：未接入交易所/期货公司历史逐日动态保证金率、追保与强平规则(属P50账户终审范围)，不可宣称资金占用安全
- `ACT_BLOCKED_03_A31_A35_AND_V41_STRATEGY_PROMOTION`：本单仅做G0纯工程成交桥签收，未运行任何策略择优或统计校准(NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN)
- `ACT_BLOCKED_04_PROVISIONAL_3RD_FEE_FINAL_LIVE_SIGNOFF`：CZCE.SA / DCE.jm / DCE.lh / DCE.p 4品种费率标记为3RD第三方暂估，须核对实盘结算单后方可进实盘终审(RC2.1 L600/L602)
- `ACT_BLOCKED_05_POST_2023_T5_MT4_7X24_AND_LIVE_MONITOR_CUTOVER`：严禁越权外推至>=2024、T5五品种、非D10、外盘7x24、盘口限价部分成交或live_monitor实盘切换
