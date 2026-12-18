# `LC5-EVO-D1.2 / CP-2 / 02a / EV02` 包外摘要（`EV02_02A_SUMMARY.md`）

## 1. 工程结论与包校验指纹

- **状态结论**：`CORE_V2_QUALIFICATION_PASS_PENDING_REVIEW`（`all_g0_checks_passed = true`，`NEXT_NONE`；未启动 `02b / EV03`，未执行 `git commit / git push`）
- **独占施工目录**：`work/evo_ev02_02a_core_v2_v1/`
- **审包路径与大小**：`work/evo_ev02_02a_core_v2_v1/EV02_02A_REVIEW.zip`（`183,213` 字节 = `0.175 MiB` `<< 5.0 MiB` 上限；共 `39` 项文件，含 `ARTIFACT_MANIFEST.json`；`0` 个 `.parquet/.npz/.npy/.pt/.pkl/.csv/.pyc`、`0` 个软链接、`0` 处宿主个人路径）
- **外层审包 SHA-256**：`7de689b4bfcd4d9b0f211104c82be0bcd0c4abc6fe56c889333124127aa90413`
- **清单 `ARTIFACT_MANIFEST.json` SHA-256**：`141d6076f5390a8782cbc6153dc1d6bb26d6670b4b3fc226639f8bea287cd13a`
- **核心证据校验指纹**：
  - `checks.json` (`checks_hash`): `7d4469a96bdb944774f5a5c920fd0a641773120c1ed182f69faa10c37a54f89c`
  - `assertions_17.json` (`assertions_hash`): `fb2b607945f77b81926772ad98b5ae340255a709664f526d71a5c4be5aebd523`
  - `regression_diff.json` (`regression_hash`): `913c22c30d5ed75d3a12321218010e1e75950e9ce464495db007b1f8ba4bba69`
  - `FOLD_PROOF.json` (`fold_proof_hash`): `8202a0dc8576f5389baa764443093b4d40294b4122c42b8aace561d8d406c8c7`
  - `PROTOCOL.json` SHA-256: `45c6808af1582d9acd7a6d7d4be34a7f14d6c4fae1441a06f4b55f536a5931b0`
  - `INPUT_MANIFEST.json` SHA-256: `6ef83404d4add897f3101abbb4d090a8ebe5e6fbb9b8560fd88b88a4b8ddf7fa`

## 2. 核心门禁与验收指标

| 核查维度 | 实测结果 | 状态 |
| :--- | :--- | :--- |
| 17 项等价合同（合成 `S` + `< 1704067200` `D10` 真实夹具 + 负例变异） | `17/17` 全通过（`tests/test_ev02_02a.py` 离线 `18/18` 通过） | `PASS` |
| 合成越界哨兵（含子进程实时 `socket.connect`、`open`、`os.listdir` 拦截） | `14/14` 全通过（`>= 12` 硬要求） | `PASS` |
| 防篡改回归测试（`verify_02a.py tamper-test`） | `15/15` 精确码拒收（`>= 12` 硬要求） | `PASS` |
| 父+子进程 `sys.addaudithook` 轨迹（`evidence/file_access_trace.jsonl`） | `85` 条事件（父 `44` + 子 Parquet 工作器 `37` 含 `36` 次获批 `D10` 开文件 + 哨兵拦截 `4`）；生产非法打开 `= 0`；禁区实际打开 `= 0` | `PASS` |
| `ADV-CP1-GEM-01` 双锁 Parquet 读取 | `36` 次下推读取；最大上海时间戳 `1703862000` (`< 1704067200`)；`>= 2024` 行物化 `= 0`；禁用结局列投影 `= 0` | `PASS` |
| 零旧包导入与零网络模块 | `src/core_v2/` `9` 文件与全 `src/` `17` 文件 AST 违规 `= 0`；父进程运行末 `sys.modules` 禁用模块 `= 0` | `PASS` |
| 只读保护区核验（`PROTECTED_BEFORE` vs `PROTECTED_AFTER`） | `51/51` 字节零改动（含 `e08_backtest/core_v1/FROZEN.sha256` `11/11`、`319` 行 `evolution_ledger.jsonl` 与 `6` 份并行未暂存文档） | `PASS` |
| 本地双次完整重跑确定性（`seq=5` vs `seq=6`） | `5/5` 确定性 JSON 字节级 `100%` 一致（`mismatches = []`） | `PASS` |

## 3. 三大历史缺陷单列深析与诚实边界声明

1. **`test_02`（`'585m'` 根因修复 + `ADV-01C-RT-01`）**：在等交易分钟 `240m` 合成棒及真实 `< 2024` 主力单合约 `CZCE.OI305`（`295` 根）、`DCE.p2309`（`290` 根）上复现 `core_v1` 朴素算法返回 `'585m'`（指数合约 `CZCE.OI`/`DCE.p` 返回 `'615m'`、`SHFE.ni` `'720m'`、`DCE.lh` `'1d'`）；`core_v2.timeline.infer_tf_label` 全部精确返回 `'240m'`；注入 `+4h` 父棒迟发延迟后实时拦截并回退 `3` 根微棒，确保 `parent_available_ts <= micro_close_ts`，`55,966` 根微棒因果违例 `= 0`。
2. **`test_10`（双分支隔离 + 松阈值负例必败）**：多年 `< 2024` `D10` `240m->60m` 夹具上 `CZCE.OI`（`Min3_5MA = 5` 笔 `[1.228, 1.502]`、`L0_Base = 87` 笔 `[-0.255, 1.192]`，`0` 重叠，松阈值变异泄漏 `7` 笔）、`DCE.p`（`Min3_5MA = 6` 笔 `[1.248, 1.727]`、`L0_Base = 95` 笔 `[-0.264, 1.166]`，`0` 重叠，松阈值变异泄漏 `1` 笔）与合成双分支夹具（`Min3_5MA = 2`、`L0_Base = 30`，泄漏 `3` 笔）均非空严格隔离。
3. **`test_14`（严禁放宽容差，定量归因并收紧一倍）**：`< 2024` `DCE.p` `2400` 棒 × `8` 种子短窗 `4` 次诊断测得 `mean_se_x2_r = 0.110935`（直接复现 `+0.1044` / `+0.1348` 的 `~1.1 sigma` 有限样本波动，同期 `mean_nostop_r == 0.0`），证明 `core_v1` 的 `0.1002` 为少种子非线性停时有限样本方差。`core_v2` 收紧容差至 `n_seeds = 32`、`|mean_nostop_r| <= 1e-12`、`|mean_x2_r| <= 0.05`（严于旧版 `0.10`）、`|z_x2| <= 2.5`：合成鞅（`577` 对：`+0.010222`, `z=+0.2842`）、`CZCE.OI`（`2201` 对：`+0.013871`, `z=+0.6541`）、`DCE.p`（`1809` 对：`+0.006753`, `z=+0.2825`）全过；`+0.15 ATR/bar` 正漂移负例变异得 `mean_x2_r = +2.662236, z = +6.4026` 必败。
4. **`test_15`（`ADV-EV30-01` + 去 `2026` 硬编码）**：移除 `CUT_2026_07`；`SymbolRiskBook` 在真实 `5` 品种 × `5` 周期联合账户（`2,169` 笔，`peak_port_unbe_r = 3.0`，`0` 违例）实测 `1,956` 次单品种独立释放持仓。
5. **`test_16` & `test_17`（诚实适用边界）**：`0` 处 `live_monitor` / `e08_backtest.engine` 导入，通过完全独立编写的 `src/spec_reference.py` 验证 `506/506` 笔真实交易 `100%` 逐笔一致与 `3,000/3,000` 根真实 K 线 `prepare_series` 逐位一致。明确声明 `core_v2` 仅适用于 `< 1704067200` `D10` 研究与 `EV03` 成交桥；`live_monitor` 实盘切换按 `CORE_V1_SPEC.md` L59 属未授权独立事项。
6. **永久保留历史状态与脚注**：旧套件永久保持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（本单仅静态只读 AST 审计，`executed = false`）；永久保留 `DCE.p` 历史脚注 `INC-E01-S2-01`（定性 `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`，本单新增 `>= 2024` 暴露 `= 0`）。

## 4. 预算实耗（`BUDGET.json`）

- **子预算上限（`02a` Builder）**：墙钟 `50.00 min` / 核时 `3.0000 core-h` / `<= 4` 核 / `<= 8 GiB` RAM / 审包 `<= 5 MiB`
- **最终权威闭环（`seq=5` 主跑 + `seq=6` 复验 + 离线校验）**：墙钟 `4.5902 min`（`seq=5: 140.42s, cpu=128.19s`；`seq=6: 119.99s, cpu=115.60s`），实测核时 `0.0719 core-h`
- **全生命周期累计（含 `seq=0..seq=6` 全部试次与故障修复）**：生命周期墙钟 `45.03 min`（`seq=0 -> 封包` `37.62 min`），累计计算墙钟 `11.2502 min`，保守累计核时 `0.1881 core-h`（2 核保守上限 `0.3861 core-h`），峰值内存 `1.1034 GiB`，最大并发核数 `2`，全部严守上限。

## 5. 云端 / RedTeam 空目录零依赖离线重放命令（纯 `/usr/bin/python3 -B`）

```bash
unzip -q EV02_02A_REVIEW.zip -d /tmp/ev02_02a_check && cd /tmp/ev02_02a_check
PYTHONPATH=src /usr/bin/python3 -B -m unittest discover -s tests -v
PYTHONPATH=src /usr/bin/python3 -B src/verify_02a.py verify --bundle-dir .
PYTHONPATH=src /usr/bin/python3 -B src/verify_02a.py tamper-test --bundle-dir . --tmp-dir tmp/tamper_replay
mkdir -p tmp && PYTHONPATH=src /usr/bin/python3 -B src/render_report.py --bundle-dir . --stdout-report > tmp/REPORT_REPLAY.md && diff -u evidence/REPORT.md tmp/REPORT_REPLAY.md && PYTHONPATH=src /usr/bin/python3 -B src/render_report.py --bundle-dir . --stdout-compat > tmp/COMPAT_REPLAY.md && diff -u evidence/core_compatibility.md tmp/COMPAT_REPLAY.md && rm -rf tmp
```
