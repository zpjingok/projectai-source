# E01 Step 3 独立终验重放指南（`CODE_AND_SYNTHETIC_FULL_REPLAY + REAL_D10_ARTIFACT_ONLY`）

1. 在干净隔离目录解压 `E01_REVIEW.zip`（零 `.parquet/.npz/.npy/.pt/.csv`、零 `d_only_cache/`、零原始 OHLC/子棒数组、零个人绝对路径、零符号链接）。
2. 运行全部 26 项纯标准库单测（Step 1 7 项 + Step 2 7 项 + Step 2 Rev.2 8 项 + Step 3 `S3-G1/S3-G2/S3-G3` 4 项）：
   ```bash
   PYTHONPATH=src python3 -B -m unittest discover -s tests -v
   ```
3. 运行独立包校验与 8 项防篡改反测：
   ```bash
   PYTHONPATH=src python3 -B src/e01_step3_verify.py verify --bundle-dir .
   PYTHONPATH=src python3 -B src/e01_step3_verify.py tamper-test --bundle-dir . --tmp-dir tmp
   ```
4. 校验 `REPORT_STEP3.md` 由 JSON 逐字节确定性重建：
   ```bash
   mkdir -p tmp && PYTHONPATH=src python3 -B src/render_step3_report.py --bundle-dir . > tmp/REPORT_STEP3_REPLAY.md && diff -u REPORT_STEP3.md tmp/REPORT_STEP3_REPLAY.md
   ```
