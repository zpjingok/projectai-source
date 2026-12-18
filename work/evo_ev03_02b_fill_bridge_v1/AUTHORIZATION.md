# 单步书面授权登记 · `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`

- **预登记时间（早于任何行情 Parquet 读取与 1% 计时）**：`2026-12-18T02:11:39Z`
- **基线合同锚点与前件指纹**：
  - 合同锚点：`ac93aefb6fe14dd1941b3144b2221b010fc1f209` ｜ 当前 HEAD：`df29943beeeaf802469b59fcaa1273bd23842a56`
  - `CP-1`（`01b + 01c / EV01`）：云端 Gemini 正式终审放行 `ACCEPT_EV01_PACKAGE_01_BLIND_G0` @ `df29943b` 并解锁 `CP-2`
  - `02a / EV02`（`work/evo_ev02_02a_core_v2_v1/`）：通过全新空白上下文红队 `redteam-02a` 初审 `PASS_LOCAL_REDTEAM`（`EV02_02A_REVIEW.zip` SHA-256 `7de689b4bfcd4d9b0f211104c82be0bcd0c4abc6fe56c889333124127aa90413`，`INDEPENDENT_REVIEW_LOCAL.md` SHA-256 `c71d58a18052524f001192238e70eecf6b0e7b9123abf88192e6116c349c0289`）
  - `E01`：`ACCEPT_E01_DATA_BRIDGE`（`127101bd`，提供严格 `< 1704067200` `D10` `A2_SB1_MainTF` 基准键与 `331` 主力段清单，含 `INC-E01-S2-01` 永久历史脚注）
- **独占施工与绝对只读边界**：
  - **唯一新建与写入目录**：`work/evo_ev03_02b_fill_bridge_v1/`（行级 `d_only_local/fills_diff.parquet` 经 `.gitignore` 物理排除出 Git 与 `.zip`）；
  - **绝对只读保护区（67 项 0 改动）**：`work/evo_ev02_02a_core_v2_v1/`、`e08_backtest/core_v1/`（`FROZEN.sha256` `11/11 OK`）、`work/e01_data_bridge_v1/`、`work/evo_ev00..ev01*`、`AGENTS.md`、`NOW.md`、`handoff/`、`quant_lib/`、`live_monitor/`、`research-ui/`、`runs/evolution_ledger.jsonl`（319 行）及 6 份预存并行未暂存文档；
  - **严格数据域与全部 6 条上游备忘吸收**：
    - 时间截点严格 `< 1704067200`（上海 `2024-01-01 00:00:00+08:00` 右开）；仅限 `D10` 十品种；涉及 `DCE.p` 永久保留 `INC-E01-S2-01` 脚注（本单新暴露 `= 0`）；严禁 `>= 2024`、`T5`、非 `D10`、`MT4`、`H20`、`strategy-research-v2/`、`research-ui/data_adapter.py`、`live_monitor/`、`runs/wo_inc01_*`；
    - 完整吸收 `ADV-CP1-GEM-01`、`ADV-02A-RT-01`（严格显式目录/路径白名单，0 `repo_other_allowed`）、`ADV-02A-RT-02`（补全无下划线裸列名 `label / target / outcome`）、`ADV-02A-RT-03`（每根行情棒显式携带 `bar_minutes / close_ts`）、`ADV-02A-RT-05`（AST 同时拦截动态 `__import__ / importlib.import_module`）、`ADV-EV30-01`（账户层按品种独立释放 `held_symbols`）；
  - **预算硬顶**：本单 `02b` Builder 子预算上限 **`65.00 min` 墙钟 / `4.0000` 核时**（`<= 4` 核、`<= 8 GiB` RAM、`EV03_02B_REVIEW.zip <= 5 MB` 且 `0` `.parquet/.npz/.npy/.pkl`）；
  - **最高自报上限与绝对红线**：`FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE`；严禁评估新策略或输出任何交易择优/策略推荐结论；严禁启动 `U20` 或执行 `git push`。
