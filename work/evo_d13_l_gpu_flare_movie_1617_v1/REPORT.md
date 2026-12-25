# `D13-L-GPU-FLARE-MOVIE-1617-01` V1.0+V1.1 施工总报告

- **执行路线**：`LOCAL_MPS`（`device=mps`，`uploaded_to_cloud=false`，`NEW_OOS_BUDGET_USED=0`）
- **实测总耗时**：`5968.05s`（探针加权外推 `5733.88s` / 上界 `7021.08s`）
- **上游张量核验**：SHA-256 吻合 `aa483f78ca8c797e0b6a0a6d00bb9c6f1ed1b40d433311476e4eec598fc43181`，`16,761` 行 100% `< 1514764800`
- **刻度去污**：`ARM_0_CLEAN_TABULAR` 用上游 `66` 维无量纲特征（`0` 跳数列）；`C_ctx` `14` 维（`risk_atr_ratio == R_1/ATR20`，误差 `8.88e-16`）
- **OOF 与脱敏包**：`oof_predictions.parquet`（`rows=166746`，`sha256=15e117a32f4bbe7f498e85a84e4a451c927088ccfdad7ee52518ce69fe609e9a`）；`gpu_flare_movie_1617_bundle.zip`（`sha256=cb797b57bb6761fd8f2e27555a9cd6911549c369b50fe8a314f1ad736b40456f`）
- **六章完整真数表**：见 `GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md`（全部 `Mean_R` 为毛 R，未扣手续费/滑点）。
