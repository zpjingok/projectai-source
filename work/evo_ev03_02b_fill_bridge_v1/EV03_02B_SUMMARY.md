# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` 包外摘要（`EV03_02B_SUMMARY.md`）

## 1. 工程结论与包校验指纹

- **状态结论**：`FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE`（`all_g0_checks_passed = true`；`0` 策略择优、未启动 `U20`、未执行 `git commit / git push`）
- **独占施工目录**：`work/evo_ev03_02b_fill_bridge_v1/`
- **审包路径与大小**：`work/evo_ev03_02b_fill_bridge_v1/EV03_02B_REVIEW.zip`（`447,904` 字节 = `0.427 MiB << 5.0 MiB` 上限；共 `35` 项文件，含 `ARTIFACT_MANIFEST.json`；`0` 个 `.parquet/.npz/.npy/.pt/.pkl/.csv/.pyc`、`0` 个软链接、`0` 处宿主个人路径）
- **外层审包 SHA-256**：`d5442117712987cdd27eea5f964e51df0985ab967b14e5385c9118ce1d1dba3a`
- **清单 `ARTIFACT_MANIFEST.json` SHA-256**：`9cf58564bbadfa5d416edda1b87e96ed46eb3211887843bd632eec59ac46477d`
- **本地全量行级对账表（`.gitignore` 且不入包）**：`work/evo_ev03_02b_fill_bridge_v1/d_only_local/fills_diff.parquet`
  - 行数 / 列数 / 大小：`28,963` 行 × `57` 列 / `2,848,198` 字节（`2.72 MiB`）
  - SHA-256：`1a8e80476a0f80dbaa2c551359f8530e7e52db381747973772703c7968ecabaf`
- **核心包内证据 SHA-256 / 哈希**：
  - `PROTOCOL.json` SHA-256：`0b73c2cf25ec99c886186cbad77e4bb194ec0dcda17980c2fbf8cb8ba7e9b6c7`
  - `INPUT_MANIFEST.json` SHA-256：`3ebcc7fb63b2abaa1373a9cba5c8e35906f491ca9dc36f049002e17cd12116e1`
  - `evidence/FILL_BRIDGE_G0.json` SHA-256：`4c31f62ccb2de2eb841988893bcb9e2d11756ee5fe1675534dd713f89a883010`（`fill_bridge_g0_hash`: `ca7d1e37cd8bc3e7417d90cba8740854160c214d914fd81397db81bdd6904c6f`）
  - `evidence/checks.json` SHA-256：`12e74b27c32b6739fbe123c88d6a833ea9b5d7fbb36c294efa0b84b79422ef48`（`checks_hash`: `e556a74dba564b7f5b71f73e6d32403583ca76fe9df27d7e00e47f73917b0760`）
  - `evidence/cash_ledger_reconcile.json` SHA-256：`41098e51362155badee758b3b0bdbbb0697bd727428bb88287b5f1495efa5ef6`（`cash_ledger_hash`: `730f9dacdef8105d613faacaba6fe6712dea7854cb76834bf3a72451fe358300`）
  - `evidence/fills_diff_summary.json` SHA-256：`53354d7a3cbb17339b100dfe0beb8ef10b78cc35a6a630a31d2c29291b027753`（`fills_diff_summary_hash`: `1531db98b9311a1f29945e55a9a65ecdf4010039ade1ccbe78fb6d361dc1c068`）
  - `evidence/reason_coverage.json` SHA-256：`92244ff2fe4f9b9317843856151a852c9f0e9801856f65636815512f47e908fb`（`coverage_hash`: `fb25e0d11741e8cd3c6945ae1269f36dd38402ff1204975f57b1ad97aac166c3`）
  - `evidence/account_ledger_sanitized.jsonl` SHA-256：`3e285b2f8df4063c80ec333d332f4f1e3417ff7122743d08b43c29b357b7938b`（`11,440` 笔，`1,133,153` 字节 = `1.08 MiB < 1.5 MB`）

## 2. 核心门禁与双层对账指标

| 核查维度 | 实测结果 | 状态 |
| :--- | :--- | :--- |
| G0 综合门禁 / 离线合成夹具 / 越界哨兵 / 防篡改 | `13/13` G0、`14/14` 边界夹具、`14/14` 哨兵、`17/17` 离线单测、`16/16` 防篡改精确拒收 | `PASS` |
| 信号层逐键对账（`< 1704067200` `D10` `A2_SB1_MainTF` `331` 段） | `28,963/28,963` 键/棒号/时间戳/E01严格入场 `100%` 精确；成交 `28,851`、拒单 `112`（含 `43` 一字板、`2` 截点、`66` 换月止新、`1` 缺 ATR60）；`R2` `1t=28,963/28,963`，`2t=28,962/28,963`（唯一 `1` 笔归因 `E01` `L1203` `OBS-01b` 1-ULP）；旧预热一字板差 `11` 笔已单列归因 | `PASS` |
| `5m` 子线与同棒双触双界（`330/331` 段有 `5m`） | 信号层 `404` 笔由 `5m` 解清（`277` 先盈/`127` 先损），`44` 笔模糊（`39` 仍双触 + `5` 命中已知 `CZCE.OI701` 无 `5m` 缺口），主取保守先损，乐观减保守差 `+84.059354 R`（账户层 `13` 笔差 `+92,210.756` 元），均不影响 G0 工程签收 | `PASS` |
| 账户层人民币现金精确守恒（初始 `1,000,000.00` 元，单笔 `0.5%`） | 接纳 `11,440` 笔（平今 `7,652` / 平昨 `3,788` / 单手受限 `1,647`），拒单 `17,523` 笔（含 `777` 不足 `1` 手）；毛盈亏 `+955,680.00` 元、手续费 `553,873.6918` 元、`1t` 滑点 `1,735,530.00` 元、`2t` 滑点 `3,471,060.00` 元；`0 < 0t < 1t < 2t` 全数严格单调；期末现金 `0t=1,401,806.3082`、`1t=-333,723.6918`、`2t=-2,069,253.6918` 元；最大守恒残差 `5.3551e-09` 元（离线 JSONL 独立重算 `4.8894e-09` 元 `<< 1e-6` 元） | `PASS` |
| 6 项上游备忘吸收（`ADV-CP1-GEM-01` + `02A-RT-01..05` + `EV30-01`） | `661` 次原始 Parquet 下推物化 `18,221,023` 行（`>=2024` 行 `= 0`、结局列 `= 0`、最大 ts `1703862000`）；`702` 条审计轨迹 `repo_other_allowed = 0`、生产阻断 `= 0`；每棒显式 `bar_minutes/close_ts`；`12/12` 文件静态+动态 AST 违规 `= 0`；`ADV-EV30-01` 独立释放 `11,440` 次（`10,486` 次持他品时释放，峰值并发 `9` 品种） | `PASS` |
| 只读保护区与确定性复验 | `PROTECTED_BEFORE` vs `PROTECTED_AFTER` `67/67` 文件 `0` 改动（含 `core_v1/FROZEN.sha256` `11/11`、`319` 行 `evolution_ledger.jsonl` 与 `6` 份并行未暂存文档）；`seq=4` vs `seq=5` `6/6` 核心产出 `100%` 字节一致 | `PASS` |

## 3. 3 笔最坏跳空穿损成交（`top_3_worst_penetration_fills`，均附 OHLC 与 `5m` 切片供离线手算）

| 排名 | 匿名编号 | 合约与周期 | 方向 / 手数 | 有效止损 -> 实际跳空开盘 | 穿损点数 / R / 元 | 毛盈亏 / 手续费 / `1t` 滑点 / `1t` 净盈亏（元） | `5m` 切片数 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `1` | `T09217` | `DCE.p2301` (`30m`) | 空 `-1` / `6` 手 | `7174.0 -> 7748.0` | `574.0` / `7.972222R` / `34,440.00` | `-38,760.00` / `30.00` / `120.00` / `-38,910.00` | `6` |
| `2` | `T03896` | `INE.sc1907` (`60m`) | 空 `-1` / `1` 手 | `420.5 -> 434.7` | `14.2` / `3.302326R` / `14,200.00` | `-18,500.00` / `40.00` / `100.00` / `-18,640.00` | `12` |
| `3` | `T01320` | `SHFE.ni1709` (`30m`) | 多 `+1` / `12` 手 | `86020.0 -> 84850.0` | `1170.0` / `3.078947R` / `14,040.00` | `-18,600.00` / `72.00` / `120.00` / `-18,792.00` | `6` |

## 4. 已证准入动作 vs 未证仍锁动作（`evidence/FILL_BRIDGE_G0.json`）

- **已证准入动作（`6` 项，`certified_actions`）**：
  1. `ACT_CERT_01_NEXT_OPEN_SINGLE_CONTRACT_ENTRY`（同主力单合约 `next_open` 入场 + 同向一字板拒单）
  2. `ACT_CERT_02_GAP_STOP_ACTUAL_OPEN_AND_DEFER`（跳空穿损按实际开盘价成交 + 逆向一字板延迟至首个打开棒）
  3. `ACT_CERT_03_5M_SUBBAR_DUAL_TOUCH_WITH_CONSERVATIVE_PRIMARY`（`5m` 子线完整性与时序仲裁 + 模糊/无 `5m` 缺口保守先损主口径与乐观上界）
  4. `ACT_CERT_04_CAUSAL_NEXT_BAR_PROTECTIVE_STOP_UPDATE`（盘中保护/保本更新仅在决策棒收盘后下一棒生效）
  5. `ACT_CERT_05_ROLLOVER_FORCED_ROLL_OLD_CONTRACT`（换月边界旧主力真实价格 `forced_roll`，`0` 跨约拼价）
  6. `ACT_CERT_06_PER_LEG_SETTLE_DAY_COST_0T_1T_2T_AND_CASH_CONSERVATION`（国内结算日平今/平昨逐腿费率、`0<0t<1t<2t` 单调、整数手下取整/单手不可拆、`ADV-EV30-01` 独立释放与人民币现金守恒）
- **未证仍锁动作（`5` 项，`blocked_uncertified_actions`）**：
  1. `ACT_BLOCKED_01_MULTI_LEG_PYRAMIDING_AND_MIXED_FIFO_LIVE`（单槽基线未实盘验真多批加仓；混合今昨 FIFO 仅由合成 `FIX_05` 验证）
  2. `ACT_BLOCKED_02_DYNAMIC_BROKER_MARGIN_AND_FORCED_LIQUIDATION`（未接入逐日动态保证金率、追保与强平规则）
  3. `ACT_BLOCKED_03_A31_A35_AND_V41_STRATEGY_PROMOTION`（未进行任何策略评估、择优或统计校准）
  4. `ACT_BLOCKED_04_PROVISIONAL_3RD_FEE_FINAL_LIVE_SIGNOFF`（`CZCE.SA / DCE.jm / DCE.lh / DCE.p` 4 品种为 `3RD` 暂估费率，须实盘结算单验真）
  5. `ACT_BLOCKED_05_POST_2023_T5_MT4_7X24_AND_LIVE_MONITOR_CUTOVER`（禁止外推至 `>= 2024`、`T5`、非 `D10`、外盘 `7x24`、盘口限价部分成交或 `live_monitor` 实盘切换）
- **永久保留历史脚注**：`DCE.p` 历史事件 `INC-E01-S2-01`（`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`，本单新增 `>= 2024` 暴露 `= 0`）；旧 `core_v1` 测试套件状态 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（`0` 执行、`0` 改动）。

## 5. 预算实耗（`BUDGET.json`）

- **子预算上限（`02b` Builder）**：墙钟 `65.00 min` / 核时 `4.0000 core-h` / `<= 4` 核 / `<= 8 GiB` RAM / 审包 `<= 5 MiB`
- **最终权威闭环（`seq=4` 主跑 + `seq=5` 复验 + 离线核验）**：墙钟 `1.4287 min`（`seq=4: 38.43s, cpu=34.88s`；`seq=5: 35.29s, cpu=33.01s`），实测核时 `0.0216 core-h`
- **全生命周期累计（含 `seq=0..seq=5` 全部试次与两次诚实自检失败修复）**：生命周期墙钟 `27.20 min`（`seq=0 -> 封包` `15.85 min`），累计计算墙钟 `2.8218 min`，实测累计核时 `0.0432 core-h`（`2` 核保守上限 `0.0941 core-h`），峰值内存 `0.3587 GiB`，最大并发核数 `2`，全部严守上限。

## 6. 云端 / RedTeam 空目录零依赖离线重放命令（纯 `/usr/bin/python3 -B`）

```bash
unzip -q EV03_02B_REVIEW.zip -d /tmp/ev03_02b_check && cd /tmp/ev03_02b_check
PYTHONPATH=src /usr/bin/python3 -B -m unittest discover -s tests -v
PYTHONPATH=src /usr/bin/python3 -B src/verify_02b.py verify --bundle-dir .
PYTHONPATH=src /usr/bin/python3 -B src/verify_02b.py tamper-test --bundle-dir . --tmp-dir tmp/tamper_replay
mkdir -p tmp && PYTHONPATH=src /usr/bin/python3 -B src/render_report.py --bundle-dir . --stdout > tmp/REPORT_REPLAY.md && diff -u evidence/REPORT.md tmp/REPORT_REPLAY.md && rm -rf tmp
```
