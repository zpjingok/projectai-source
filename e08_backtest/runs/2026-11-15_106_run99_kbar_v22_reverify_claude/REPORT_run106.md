# Run 106 · 复验 Run 99（K 线识别器 v2 → v2.2 终版）

> Claude 2026-11-15。不是回测，没有盈亏。数字由 `make_report.py` 从本文件夹 JSON 读出。

## 结论
- **能复现**：`run99_self_check.py`（`70016745e0d5`）配 Round 1 识别器（`47b3d49eae9c`，Run 99 当时用的就是它）、按 `samples/revisions/` 还原到 Run 99 跑的那一刻（STR-V2-0010 142 个、0013 52 个）重跑，`run99_results.json` 差 0 处；`run99_round1_calibration.py`（`381ff6d887a8`）重跑，`run99_round1_calibration.json` 差 0 处。
- **终版 v2.2 补跑了偷看检查，没问题**：Run 99 文件夹里的截断 / 埋错自检只覆盖 Round 1 版；NOW 里写的"终版 3,437 点 / 10,308 次 / 3,418 次埋错"在文件夹里找不到对应 JSON。本次把同一个自检脚本换上终版 `d35d7df6fd17`、用今天的样本重跑：3478 个决策点、10431 次完整特征截断比对，不一致 0 处；3461 次故意埋入 +1 根偷看，抓到 3461 次。
- **"和 ZPJ 眼光 100% 一致"大部分是按同一批卡片调出来的**：v2.1 的规则来自第 1 轮卡片的批注，v2.2 的 Step 4 / 5 来自第 2 轮的 #07、#17、#23、#25——所以"第 1 轮 9/9 拦住""第 2 轮 5/5 拦住、15/15 放行"都是样本内。唯一干净的样本外数字：**v2.1 冻结（`f9d6a6de9483`）之后抽的第 2 轮 20 张新卡，ZPJ 认可 15/20**。v2.2 还没有样本外检验，下一轮新卡才算。
- **代价**：每加一步规则，样本认出率都在降。单根（67 个 K1 样本）38 → 36，千根触发 31.11‰ → 23.69‰；多根（77 个）56 → 51，50.71‰ → 37.59‰。Step 5（`实体 ≥1.85 ATR 且离 MA10 ≥2.20 ATR`）只根据 1 张卡（#25）定的门槛，多砍了单根 1 个、多根 2 个样本，过拟合风险最高。
- 不还原样本、直接用今天的样本重跑（`passA_round1/`）会差约 1000 处：ZPJ 之后又加了好 K 样本（现在 147 个），K 线总数 233153 → 241516；S-trend 候选池不受影响（一字不差）。

## 小问题
- `review_pages/scripts/make_kbar_strend_round1.py` 每次运行都会把当前的 `s_kbar_recognizers_v2.py` 拷贝覆盖成 `s_kbar_recognizers_v2_round1_frozen.py`（`_freeze_recognizers_snapshot`）。现在 v2 已是终版，**再跑一次那个页面脚本，Round 1 的冻结快照就会被终版覆盖**，Run 99 的 Round 1 结果就再也复现不了。建议 antigravity 把它改成"文件已存在就不覆盖"或把冻结快照设为只读。
- `run99_results.json` 是 06:13 用 Round 1 版跑的，`s_kbar_recognizers_v2.py` 08:08 才改成终版；报告里两种版本的数字放在一起，看的时候要分清（每张表都标了版本的除外）。

## 文件
- 拷贝：`run99_self_check.py`、`run99_round1_calibration.py`、三个冻结识别器、两轮 key / labels；`s_kbar_recognizers_v2.py` 在 pass A 时 = Round 1 冻结版，pass B / C 时 = 终版。
- `orig/`：Run 99 原输出拷贝；`passA_snapshot/`、`passA_round1/`、`passB_final/`、`passC_calib/`：各次重跑输出。
