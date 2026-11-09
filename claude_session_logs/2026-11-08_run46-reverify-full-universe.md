# 2026-11-08 · 复验 Run 46（antigravity）+ 全宇宙 + debug

**ZPJ 要的**：把 Run 46 的策略在全宇宙重跑一遍，只复验、不改代码；找要改进的地方，debug，给后续研究建议。

## 做了什么
- 新文件夹：`e08_backtest/runs/2026-11-08_47_run46_reverify_full_universe_claude/`（Run 46 文件夹没动）。
- `run46_original.py` = Run 46 `run.py` 逐字节拷贝（sha256 相同）。原样重跑 → `run46_results.json` 和原版**逐字段 0 差异**（约 26 秒）。
- `reverify_full_universe.py`：只 import 原函数，14 个 KQ.i 指数（curated/tianqin）+ sn 附录 × 6 周期对 × 13 阶梯，约 100 秒。
- 报告 `report.md`，全部表 `tables.md`，离场原因 `exit_reasons.json`。README 加了一行。
- 跑法：`cd` 进该文件夹，`PYTHONDONTWRITEBYTECODE=1 ../../../.venv/bin/python -B reverify_full_universe.py`，然后 `summarize.py`、`probe_exit_reasons.py`。

## 关键数字（D3_Minimal_Combo_X2Exit，Safe_Pyramiding，14 品种合计，样本内零成本）
- 240m->60m +180.4R（721 笔，11/14 盈利）· 120m->60m +174.0R · 120m->30m +82.3R · 120m->10m +69.9R · 60m->15m +113.4R · 60m->10m +36.4R。合计 +656R / 4597 笔。
- 每年都为正（2022~2026）。Run 46 没看过的 7 品种（IM SH lh lc sc ao br）+316.8R，看过的 7 个 +339.4R。
- 棕榈油一个品种 +177.7R（27%）。共享账户里 OI/SA/ao 亏。
- 同门控随机（中位数加总）：触发器在 6 对上多赚 +24~+118R；但单品种格只有 0~2/14 个 p<0.05。
- 真反手 6 对全负 → 模拟器没对称 bug。次根开盘 −9%~+13%，结论不变。
- 每笔毛利：60m 微观 ≈ 5~6 tick；10m 微观 ≈ 0.8~1.3 tick（扣成本难活）。棕榈油止损中位 24 点（10m）~70 点（60m）。
- **离场：48 根时间到期占 5.8% 的单，贡献 +844R > 总利润**；MA20 宽轨只占 4.1%（+526R）。

## Debug 发现（Run 46 的问题，按影响排）
1. 利润靠未测过的 `hold_bars_max=48` 时钟。
2. "OOS"标错：pre-2607 和"剔除棕榈 7 品种"都不是样本外（D1/D2 看完 8 品种后才定；10m 只有 2025-11 起的数据）。
3. 事件研究 P2 只测 dist_m20>1.2，但 D1 也会在 dist≤1.2 + 共振没过时触发（207/600 笔，更弱 +0.090R）。
4. D3 一次改 3 样（D1+D2+X2），缺 D1+X2 / D2+X2 单步。分支归因：L0_Base / Min3 / M35 三支 avgR 都在 +0.13~+0.15 → D1/D2 是多给同样质量的单。
5. D3 没跑随机；随机抽样偏历史前半段（排序后取前 target_n）。
6. 共享账户用开盘时间戳排序（应用收盘）。修正后 +284.9 → +307.9R，没虚高。
7. tick_size 全品种写死 2.0（`UNIVERSE_INSTRUMENTS` 有正确 tick 但没传）。影响小。
8. `LOO_Drop_E2` ≡ `L4`（E3 开时 E2 是死代码）。
9. 全宇宙共享账户里 Safe_Pyramiding ≈ Single_Pos（+284.9 vs +281.8R），"叠单多赚 15%"只在棕榈油上成立。

## 下一步（等 ZPJ 点头）
1. 单变量测 `hold_bars_max`（24/48/96/192/不限），并解剖 265 笔时间到期单在第 48 根时的 MA 状态，用"趋势衰竭"代替时钟（= ZPJ 缺的离场规则）。
2. 新开一轮修第 2~8 条工程问题（不动 Run 46 文件夹）。
3. 门 → 连续分数，看分数单调性。
4. SA/ao/OI 亏 = 编码没抓住，先看亏在哪种大周期状态。
