# E01 Step 2 授权与边界记录（`AUTHORIZATION_STEP2.md`）

- **签发人**：ZPJ
- **签发日期**：2026-12-16
- **前置签收**：
  - `E00`：`INTERFACE_PASS / CALIBRATION_NOT_RUN / ACCEPTED(E00_S_ENGINEERING_ONLY)`（`fa375034`）
  - `E01 Step 1`：`ACCEPT_E01_STEP1_PLAN`（`ag/e01-step1-data-bridge-review` @ `f7c0b5457bf23f87caa6c888359bd053461b6db2`，`E01_STEP1_REVIEW.zip` SHA-256 `5c1b7bb956d8f21799b4ab9ba682550207fc0b80b618a23df62239f27f2bc090`）
- **本单勾选范围**：`[x] Step 1（已签收保留只读）` / `[x] Step 2（本轮最小试点）` / `[ ] Step 3（未授权）`
- **唯一可写目录**：`work/e01_data_bridge_v1/`（原有 Step 1 封存文件与 `E01_STEP1_REVIEW.zip` 保持只读不动；Step 2 新增隔离产物）
- **本轮精确授权范围**：
  1. **方案 A 最小受控预裁试点**：仅针对 `Cohort_W2_A2_SB1_MainTF`（及其在 `w2b_v2_strict_outcomes.parquet` 中对应的 `< 1704067200` 成熟行）执行一次性字节区间预裁至本地只留存目录 `work/e01_data_bridge_v1/d_only_cache/`，落实 Gemini 护栏 2（ZIP Local File Header 偏移解析 + 仅白名单 5 键）与护栏 3（身份/时间最小列投影，先过滤 `< 1704067200` 再读结局列），产出 `evidence/precrop_audit_step2.json`；其余 3 份队列（`A1_ShortTF / B2_MainTF / d1`）不触碰。
  2. **方案 B & C 单品种单段试点**：仅对白名单首品种 `CZCE.OI` 的 `60m` 单个代表主力段（严格 `< 1704067200`）及其对应 `5m` 子棒运行新 PyArrow 下推适配器、双预热物理分表（`STRICT_SINGLE_CONTRACT_OWN_BARS` vs 360 棒 `LEGACY_RATIO_ANCHORED_PREWARM`）、`event_uid <-> ohlc_w128_sha16` 及旧成本/`ATR14`/净推进与新 `ATR60` 首达标签对拍（含 Gemini 护栏 1 `OBS-01b` 精确 `Fraction(sum_tr_60_ticks, 60)` 复核）、`0t/1t/2t` 逐腿成本对拍、6 项哨兵拒绝探针实跑、`test_core_v1.py` 12 项纯合成安全测试子集实跑、`OBS-02` 跨架构对拍及 10 品种 Step 3 吞吐外推。
- **硬禁令与停机红线**：
  - 严禁读取 `>= 1704067200` 行、`I_*/M_*` 键、其余 9 个品种、`T5` 5 品种、`SHFE.au/ag`、MT4、手绘卡或退役模型权重；
  - 严禁将 `d_only_cache/` 或任何 `.parquet/.npz/.npy`/原始 OHLC/子棒数组打入 `E01_STEP2_REVIEW.zip` 或推送至 GitHub；
  - 严禁运行 `test_core_v1.py` 的 5 个阻断测试（`test_01, 09, 15, 16, 17`），严禁宣称 `FILL_BRIDGE_G0` 已签收或进入 Step 3；
  - 最高允许结论：`E01_PILOT_PASS / CALIBRATION_NOT_RUN / FILL_BRIDGE_G0=PARTIAL_12_OF_17_SYNTHETIC_DIAG_ONLY_NOT_SIGNED / PENDING_INDEPENDENT_REVIEW`；完成后立即停机。
