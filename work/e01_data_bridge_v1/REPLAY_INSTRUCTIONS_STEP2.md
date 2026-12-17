# E01 Step 2 独立复验重放指南（`CODE_AND_SYNTHETIC_FULL_REPLAY + REAL_PILOT_ARTIFACT_ONLY`）

1. 在干净隔离目录解压 `E01_STEP2_REVIEW.zip`（零 `.parquet/.npz/.npy`、零 `d_only_cache/`、零原始 OHLC/子棒数组、零个人绝对路径、零符号链接）。
2. 运行全部 14 项纯标准库单测（Step 1 7 项 + Step 2 Gemini 护栏 1/2/3 与 `OBS-01b`/`OBS-02` 7 项）：
   ```bash
   PYTHONPATH=src python3 -B -m unittest discover -s tests -v
   ```
3. 运行独立包校验与 6 项防篡改/防洗白反测：
   ```bash
   PYTHONPATH=src python3 -B src/e01_step2_verify.py verify --bundle-dir .
   PYTHONPATH=src python3 -B src/e01_step2_verify.py tamper-test --bundle-dir . --tmp-dir tmp
   ```
4. 校验 `REPORT_STEP2.md` 由 JSON 逐字节确定性重建：
   ```bash
   mkdir -p tmp && PYTHONPATH=src python3 -B src/render_step2_report.py --bundle-dir . > tmp/REPORT_STEP2_REPLAY.md && diff -u REPORT_STEP2.md tmp/REPORT_STEP2_REPLAY.md
   ```
