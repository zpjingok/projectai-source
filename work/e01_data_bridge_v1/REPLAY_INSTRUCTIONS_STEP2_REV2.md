# E01 Step 2 Rev.2 独立复验重放指南（`CODE_AND_SYNTHETIC_FULL_REPLAY + REAL_PILOT_ARTIFACT_ONLY`）

1. 在干净隔离目录解压 `E01_STEP2_REV2_REVIEW.zip`（零 `.parquet/.npz/.npy/.pt`、零 `d_only_cache/`、零原始 OHLC/子棒数组、零个人绝对路径、零符号链接）。
2. 运行全部 22 项纯标准库单测（Step 1 7 项 + Step 2 7 项 + Step 2 Rev.2 递归 AST / Pass 1 四列门 / `sys.modules` 隔离 / 5 项零 I/O 合成桥接契约 8 项）：
   ```bash
   PYTHONPATH=src python3 -B -m unittest discover -s tests -v
   ```
3. 运行独立包校验（含 Rev.2 源码 AST 零禁止导入扫描、永久 `INC-E01-S2-01` 继承校验与全契约现场重算）及 7 项防篡改反测：
   ```bash
   PYTHONPATH=src python3 -B src/e01_step2_rev2_verify.py verify --bundle-dir .
   PYTHONPATH=src python3 -B src/e01_step2_rev2_verify.py tamper-test --bundle-dir . --tmp-dir tmp
   ```
4. 校验 `REPORT_STEP2_REV2.md` 由 JSON 逐字节确定性重建：
   ```bash
   mkdir -p tmp && PYTHONPATH=src python3 -B src/render_step2_rev2_report.py --bundle-dir . > tmp/REPORT_STEP2_REV2_REPLAY.md && diff -u REPORT_STEP2_REV2.md tmp/REPORT_STEP2_REV2_REPLAY.md
   ```
