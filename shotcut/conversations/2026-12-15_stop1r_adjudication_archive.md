# 裁决归档：Batch 1.5r2 (`Stop-1R`) 独立交叉复验与正式放行对齐

- **归档日期**：2026-12-15
- **独立审查与裁决员**：Gemini（代码级 + 密码学哈希级 + 洁净导出环境实跑算术复验）
- **被审分支与提交**：`codex/batch1-5-r2-branch0-repair`（完整代码与结果提交 `c174336be40c3b4fe2001ba34bcc22d51aa6c0a3`，分支顶端 `d624b6643d30f7b6a22ec5c567630c4bca60b003`；原 `batch15_r2` 已封账目录保持 0 改动只读冻结）

## 1. 已锁定正式裁决结论

1. **工程与算术独立复验**：**`PASS`**（洁净导出实跑 `cloud_recompute_verify_r2`：`RECOMPUTED_PASS=7, ARTIFACT_ONLY=4, LOCAL_REQUIRED=3, FAIL=0`；`test_batch15_r2` `13/13 OK`；Block F `14/14 OK`；`runs/evolution_ledger.jsonl` 前 295 行只读基线逐字节一致，`trial 387..396` 连续无篡改；GPU `0.0000h`）。
2. **Stop-1R 唯一正式分流裁决**：**`STOP_TEST_INVALID`**。
   - 永久废止 `A''` 32 棒逐时刻余弦三元组作为编码器生死考题（`V4` 对称三元组下 `S0 = 51.69%`、`V5 64D = 58.38% < 65.0%`）；严禁继续修补或重跑 `A''`。
   - 白盒语法 `W1` 定位于路线 1/2 的显式可解释基线（`WO-INC-01` 中的 `W` 组），严禁宣称非顺序几何已独立学会过程，严禁用 `W1` 提前剪枝路线 3 全 K 线开放发现空间。
3. **路线 2 数据卫生门禁**：**有条件解冻**（限 0 GPU、`LE_2023_STRICT` 严格滚动窗口，`W2-B v2` `122252/122252` `ohlc_w128_sha16` 100% 匹配且跨 2024 泄漏数为 `0`；严禁用 2024 拟合参数、严禁触碰 2025/2026 及 5 个迁移品种、严禁做策略盈亏回测）。
4. **当前 Batch 1 `M3` 编码器两级封存令**：
   - 第 1 级（立即永久生效）：对 Stage 3 GPU 扩训与路线 3 开放发现聚类**永久封存**（不再追加任何 GPU）。
   - 第 2 级（交由 0 GPU `WO-INC-01` 最终裁决）：检验在规则/截面/白盒/原始轨迹 `T` 全部在场下，冻结 `M3` 能否提供超越 `T` 与随机初始化 `I` 的条件信号筛选增量。

## 2. 放行指令与已完工 `WO-INC-01` 对齐核查

- **核心要求 100% 提前满足**：`codex/wo-inc01-zero-gpu` 已从 `d624b664` 切出；`runs/evolution_ledger.jsonl` 前 305 行（`trial 1..396`）逐字节未变，动态追加 `trial 397..403`；Step 0 只读复用 `w2_phase_b_unseal_v2` 逻辑生成本地 `.gitignore` 缓存 `runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet`（122252 行，3 池 H32 均值最大误差 `0.0`）；`WO-INC-01` 已全量完工并停靠 Stop-INC01（提交 `3e9ab764`）。
- **2 项非阻断卫生细节已同步补齐（零实验重跑、零代码/数据修改）**：
  1. 刷新 `handoff/wo_inc01_20261215/FREEZE_INC01.json` 内 `code_inc01_sha256`（8/8 `.py` 文件与磁盘 100% 一致）与 `deliverable_artifacts_sha256`（17/17 产物 100% 一致）；
  2. 将 `handoff/wo_inc01_20261215/REVIEW_PROMPT_INC01.md` 中的 `unittest` 命令统一改为 Python 3.11 兼容模块点号路径 `quant_lib.self_learner.kaggle_seq.wo_inc01.test_wo_inc01`。
