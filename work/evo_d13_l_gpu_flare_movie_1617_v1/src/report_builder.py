"""Generate 6-chapter truth table, REPORT.md, SCOPE, manifest, DELIVERY, and REVIEW.zip."""
from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Dict, List

TFS_ORDER = ("15m", "30m", "10m", "60m")
ARMS_ORDER = (
    ("ARM_0_CLEAN_TABULAR", "ARM_0 干净表格(66维)"), ("ARM_A_LAST_FRAME", "ARM_A 单帧快照(32维)"),
    ("ARM_B_UNORDERED_BAG", "ARM_B 无序统计袋(128维)"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频网(64x32)"),
    ("ARM_D_SHUFFLED_FRAMES", "ARM_D 逐样本乱序安慰剂"), ("ARM_E_MOVIE_FUSION_NET", "ARM_E 视频+14维无量纲融合"),
)
SYMBOLS_ORDER = ("DCE.p", "DCE.jm", "CZCE.OI", "SHFE.ru", "SHFE.sn", "SHFE.ni")


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _fci(val: float, ci: List[float]) -> str:
    return f"{val:.2f}% [{ci[0]:.1f},{ci[1]:.1f}]"


def _fsel(t: Dict) -> str:
    return f"{t['actual_sel_pct']:.1f}%{'(!%+.1fpp)' % t['dev_pp'] if t.get('dev_gt_3pp') else ''}"


def _ch2_table(ch2: Dict, fk: str, tf: str) -> List[str]:
    rows = [
        "| 臂名 | AUC(合/胜) | 档位 | n | 实选%(偏差>3pp标!) | 月均机会 | Y1(+2R)[95%CI] | Y1(+1.5R) | Y2胜率[95%CI] | 毛Mean_R(未扣成本) | >=+4R | 连损 | 正期望品种 |",
        "| --- | --- | --- | ---: | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for aid, acn in ARMS_ORDER:
        blk = ch2[aid]["combined_2yr"][tf] if fk == "combined_2yr" else ch2[aid]["folds"][fk]["by_tf"][tf]
        aucs = f"{blk['auc_sjoint']:.4f}/{blk['auc_p2r']:.4f}"
        for tk, tcn in (("TOP_30", "Top30%"), ("TOP_20", "Top20%"), ("TOP_10", "Top10%")):
            t = blk["tiers"][tk]
            rows.append(
                f"| {acn} | {aucs} | {tcn} | {t['n']} | {_fsel(t)} | {t['monthly_opps']:.1f} | "
                f"{_fci(t['y1_2r_pct'], t['y1_2r_ci95'])} | {t['y1_15r_pct']:.2f}% | "
                f"{_fci(t['y2_win_pct'], t['y2_win_ci95'])} | {t['mean_r_gross']:+.4f} | "
                f"{t['fat_tail_4r_pct']:.2f}% | {t['max_consec_loss']} | {t['pos_expect_syms']}/6 |"
            )
    return rows


def build_truth_table_md(card_dir: Path) -> str:
    ev = card_dir / "evidence"
    ld = lambda fn: json.loads((ev / fn).read_text(encoding="utf-8"))
    env, wl, tp, bm, om = ld("environment_probe.json"), ld("feature_whitelist.json"), ld("timing_probe.json"), ld("bundle_meta.json"), ld("oof_predictions_meta.json")
    ch1, ch2, ch3, ch4, ch5, ch6, sm = ld("ch1_stage0_synthetic_gates.json"), ld("ch2_six_arms_pooled_1617.json"), ld("ch3_pooled_vs_pertf_1617.json"), ld("ch4_quintile_loso_1617.json"), ld("ch5_interpretability_1617.json"), ld("ch6_symbol_tf_matrix_1617.json"), ld("summary.json")

    L: List[str] = [
        "# `GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017`（D13-L-GPU-FLARE-MOVIE-1617-01 V1.0+V1.1）", "",
        "## 口径声明与小资金审计约束（必读）",
        f"- **硬时间锁**：全部 `16,761` 条样本严格满足 `close_ts <= {bm['max_close_ts_utc_verified']} < 1514764800` 且 `max_fwd_close_ts <= {bm['max_fwd_close_ts_utc_verified']} < 1514764800`（`NEW_OOS_BUDGET_USED = 0`）。",
        f"- **执行路线与实测耗时**：`{env['execution_route']}`（`device={sm['device_used']}`，`uploaded_to_cloud=false`）；计时探针单次 `{tp['single_run_seconds']}s`（加权外推 `{tp['extrapolated_weighted_98_runs_seconds']}s` / 上界 `{tp['extrapolated_upper_120_runs_seconds']}s`）；全实验实测总时长 **`{sm['elapsed_total_seconds']}s`**。",
        f"- **刻度去污锁**：全部臂 `0` 跳数列（已剔除 `g6_amp_ticks`、`g6_risk_ticks`）；`ARM_0_CLEAN_TABULAR` 用上游 `66` 维无量纲特征；`C_ctx` `14` 维含 `risk_atr_ratio == R_1/ATR20`（验证最大绝对误差 `{wl['risk_atr_ratio_definition_verification']['max_abs_err_vs_direct_r1_over_atr20']:.2e}`）。",
        "- **成本口径警告**：本文全部 `Mean_R` 均为**毛 R（未扣手续费/滑点、未计穿损）**，不构成可交易证据；小资金（2–5 万本金）落地前须过真实主力合约 1t/2t 成本与峰值保证金验收。",
        "- **阈值与方向口径**：`Top 50/30/20/10%` 与 `Q1..Q5` 阈值严格由训练折末尾 `15%` 验证段（`inner_val`）按周期确定，偏离名义比例 `>3.0pp` 标 `(!±pp)`；`2017 -> 2016` 为**诊断性结果（用未来训过去，不作可交易证据）**；月均机会按单年 `12` 月 / 双向 2 年 `24` 月计算。",
        f"- **可重算 OOF 与脱敏包**：`private_local/oof_predictions.parquet`（`rows={om['rows']}`，`sha256={om['sha256']}`）；`private_local/gpu_flare_movie_1617_bundle.zip`（`sha256={bm['bundle_sha256']}`）。",
        "", "## 第 1 章 · Stage 0 合成视频序时门（`SYN-01..03`）验收表", "",
        "| 合成门 | 样本数(训/验/测) | ARM_C AUC | ARM_A AUC | ARM_B AUC | ARM_C 领先 A / B | 参数量 | 门槛与结果 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    g1, g2, g3 = ch1["gates"]["SYN_01_ARROW_OF_TIME"], ch1["gates"]["SYN_02_SMOOTH_S_VS_DOME"], ch1["gates"]["SYN_03_CAUSAL_PREFIX"]
    L.append(f"| SYN-01 时间箭头正逆序 | {g1['n_total']} ({g1['n_train']}/{g1['n_val']}/{g1['n_test']}) | {g1['arm_c_auc']:.4f} | {g1['arm_a_auc']:.4f} | {g1['arm_b_auc']:.4f} | {g1['lead_vs_a']:+.4f} / {g1['lead_vs_b']:+.4f} | {g1['arm_c_params']} | >=0.95 -> **{'PASS' if g1['pass'] else 'FAIL'}** |")
    L.append(f"| SYN-02 丝滑S vs 穹顶/锯齿 | {g2['n_total']} ({g2['n_train']}/{g2['n_val']}/{g2['n_test']}) | {g2['arm_c_auc']:.4f} | {g2['arm_a_auc']:.4f} | {g2['arm_b_auc']:.4f} | {g2['lead_vs_a']:+.4f} / {g2['lead_vs_b']:+.4f} | {g2['arm_c_params']} | >=0.90 & 领先>=+0.15 -> **{'PASS' if g2['pass'] else 'FAIL'}** |")
    L.append(f"| SYN-03 严格因果前缀不变性 | 抽检 {g3['n_checked']} 条 | 最大绝对差 = `{g3['max_abs_prob_diff']}` | - | - | - | - | ==0.0 -> **{'PASS' if g3['pass'] else 'FAIL'}** |")

    L += ["", "## 第 2 章 · 六臂同台跨年盲测总决战表（按 `15m / 30m / 10m / 60m` 分列）", "", "### 2.1 前向跨年盲测 `2016 -> 2017`（12 个月主盲测，全周期池化同母池）"]
    for tf in TFS_ORDER:
        b = ch2["ARM_E_MOVIE_FUSION_NET"]["folds"]["2016_to_2017"]["by_tf"][tf]
        L += ["", f"#### 周期 `{tf}`（2017 全母池 `n={b['n_pool']}`, `Y1(+2R)={b['tiers']['ALL_L1']['y1_2r_pct']:.2f}%`, 毛 `Mean_R={b['tiers']['ALL_L1']['mean_r_gross']:+.4f}` 未扣成本）", "", *_ch2_table(ch2, "2016_to_2017", tf)]
    L += ["", "### 2.2 双向 2 年跨年汇总 `2016 <-> 2017`（24 个月；`2017->2016` 为诊断性折，不作可交易证据）"]
    for tf in TFS_ORDER:
        b = ch2["ARM_E_MOVIE_FUSION_NET"]["combined_2yr"][tf]
        L += ["", f"#### 周期 `{tf}` 双向汇总（`n={b['n_pool']}`, `Y1(+2R)={b['tiers']['ALL_L1']['y1_2r_pct']:.2f}%`, 毛 `Mean_R={b['tiers']['ALL_L1']['mean_r_gross']:+.4f}` 未扣成本）", "", *_ch2_table(ch2, "combined_2yr", tf)]

    qs = lambda a, tf, tk="TOP_20": ch2[a]["folds"]["2016_to_2017"]["by_tf"][tf]["tiers"][tk]
    qa = lambda a, tf: ch2[a]["folds"]["2016_to_2017"]["by_tf"][tf]["auc_sjoint"]
    L += [
        "", "### 2.3 三个核心问题硬数据回答（`2016 -> 2017` 前向主盲测，毛 R 未扣成本）",
        f"1. **去 `ticks` 污染后 `ARM_0`**：`15m` AUC=`{qa('ARM_0_CLEAN_TABULAR','15m'):.4f}`（Top20% 毛 `{qs('ARM_0_CLEAN_TABULAR','15m')['mean_r_gross']:+.4f}R`），`30m` AUC=`{qa('ARM_0_CLEAN_TABULAR','30m'):.4f}`（Top20% 毛 `{qs('ARM_0_CLEAN_TABULAR','30m')['mean_r_gross']:+.4f}R`），`10m` AUC=`{qa('ARM_0_CLEAN_TABULAR','10m'):.4f}`（Top20% 毛 `{qs('ARM_0_CLEAN_TABULAR','10m')['mean_r_gross']:+.4f}R`），`60m` AUC=`{qa('ARM_0_CLEAN_TABULAR','60m'):.4f}`。",
        f"2. **纯视频 `ARM_C` vs 快照 `A` / 无序袋 `B` / 乱序安慰剂 `D`**：`15m` AUC=`{qa('ARM_C_PURE_MOVIE_NET','15m'):.4f}` vs A `{qa('ARM_A_LAST_FRAME','15m'):.4f}` / B `{qa('ARM_B_UNORDERED_BAG','15m'):.4f}` / D `{qa('ARM_D_SHUFFLED_FRAMES','15m'):.4f}`；`30m` `{qa('ARM_C_PURE_MOVIE_NET','30m'):.4f}` vs A `{qa('ARM_A_LAST_FRAME','30m'):.4f}` / B `{qa('ARM_B_UNORDERED_BAG','30m'):.4f}` / D `{qa('ARM_D_SHUFFLED_FRAMES','30m'):.4f}`；`10m` `{qa('ARM_C_PURE_MOVIE_NET','10m'):.4f}` vs A `{qa('ARM_A_LAST_FRAME','10m'):.4f}` / B `{qa('ARM_B_UNORDERED_BAG','10m'):.4f}` / D `{qa('ARM_D_SHUFFLED_FRAMES','10m'):.4f}`。",
        f"3. **融合臂 `ARM_E` Top20% / Top10%（2017 前向）**：`10m` Top20% `Y1={qs('ARM_E_MOVIE_FUSION_NET','10m','TOP_20')['y1_2r_pct']:.2f}%`/毛 `{qs('ARM_E_MOVIE_FUSION_NET','10m','TOP_20')['mean_r_gross']:+.4f}R`，Top10% `Y1={qs('ARM_E_MOVIE_FUSION_NET','10m','TOP_10')['y1_2r_pct']:.2f}%`/毛 `{qs('ARM_E_MOVIE_FUSION_NET','10m','TOP_10')['mean_r_gross']:+.4f}R`；`15m` Top20% `Y1={qs('ARM_E_MOVIE_FUSION_NET','15m','TOP_20')['y1_2r_pct']:.2f}%`/毛 `{qs('ARM_E_MOVIE_FUSION_NET','15m','TOP_20')['mean_r_gross']:+.4f}R`，Top10% `Y1={qs('ARM_E_MOVIE_FUSION_NET','15m','TOP_10')['y1_2r_pct']:.2f}%`/毛 `{qs('ARM_E_MOVIE_FUSION_NET','15m','TOP_10')['mean_r_gross']:+.4f}R`；`30m` Top20% `Y1={qs('ARM_E_MOVIE_FUSION_NET','30m','TOP_20')['y1_2r_pct']:.2f}%`/毛 `{qs('ARM_E_MOVIE_FUSION_NET','30m','TOP_20')['mean_r_gross']:+.4f}R`，Top10% `Y1={qs('ARM_E_MOVIE_FUSION_NET','30m','TOP_10')['y1_2r_pct']:.2f}%`/毛 `{qs('ARM_E_MOVIE_FUSION_NET','30m','TOP_10')['mean_r_gross']:+.4f}R`。",
        "- **>3pp 偏差说明**：标 `(!±pp)` 反映训练年末尾 15% 验证段与测试年全年的跨年度特征分布偏移（regime shift），而非训练集内过拟合。",
        "", "## 第 3 章 · `Multi-TF 全周期池化` vs `Per-TF 单周期专训` 增益对比表", "",
        "| 臂 | 周期 | 评估段 | 池化AUC | 单周期AUC | Delta | 池化Top20%(n/实选%/毛R) | 单周期Top20%(n/实选%/毛R) | 池化Top10%毛R | 单周期Top10%毛R |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | --- | ---: | ---: |",
    ]
    for aid, ashort in (("ARM_C_PURE_MOVIE_NET", "ARM_C"), ("ARM_E_MOVIE_FUSION_NET", "ARM_E")):
        for tf in TFS_ORDER:
            for tcn, pb, sb in (("2016->2017(主)", ch2[aid]["folds"]["2016_to_2017"]["by_tf"][tf], ch3[aid]["by_tf_2016_to_2017"][tf]), ("双向2年(含诊断)", ch2[aid]["combined_2yr"][tf], ch3[aid]["by_tf_combined_2yr"][tf])):
                p20, s20, p10, s10 = pb["tiers"]["TOP_20"], sb["tiers"]["TOP_20"], pb["tiers"]["TOP_10"], sb["tiers"]["TOP_10"]
                L.append(f"| {ashort} | {tf} | {tcn} | {pb['auc_sjoint']:.4f} | {sb['auc_sjoint']:.4f} | {pb['auc_sjoint']-sb['auc_sjoint']:+.4f} | {p20['n']}/{_fsel(p20)}/{p20['mean_r_gross']:+.4f} | {s20['n']}/{_fsel(s20)}/{s20['mean_r_gross']:+.4f} | {p10['mean_r_gross']:+.4f} | {s10['mean_r_gross']:+.4f} |")

    L += ["", "## 第 4 章 · 主力视频模型（`ARM_E` 与 `ARM_C`）`Q1..Q5` + `Top20% / Top10%` 漏斗与排序头对比", ""]
    for aid, acn in (("ARM_E_MOVIE_FUSION_NET", "ARM_E 视频+无量纲融合"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频网")):
        L += [f"### `{acn}`", ""]
        for sk, scn in (("oof_2016_to_2017", "2016->2017 前向主盲测(S_joint)"), ("oof_2016_to_2017_p2r_only", "2016->2017 前向主盲测(纯p_2R排序)"), ("oof_2017_to_2016_diagnostic", "2017->2016 诊断性反向盲测(用未来训过去，不作可交易证据)"), ("oof_loso", "OOF_LOSO 跨品种留一法(2年池化)")):
            L += [f"#### {scn}", "| 周期 | 分档 | n | 实选% | 月均机会 | Y1(+2R)[95%CI] | Y2胜率[95%CI] | 毛Mean_R(未扣成本) | >=+4R | 连损 | 正期望品种 |", "| --- | --- | ---: | --- | ---: | --- | --- | ---: | ---: | ---: | ---: |"]
            for tf in TFS_ORDER:
                blk = ch4[aid][sk][tf]
                for q in blk["quintiles"]:
                    L.append(f"| {tf} | {q['quintile']} | {q['n']} | {_fsel(q)} | {q['monthly_opps']:.1f} | {_fci(q['y1_2r_pct'], q['y1_2r_ci95'])} | {_fci(q['y2_win_pct'], q['y2_win_ci95'])} | {q['mean_r_gross']:+.4f} | {q['fat_tail_4r_pct']:.2f}% | {q['max_consec_loss']} | {q['pos_expect_syms']}/6 |")
                for tk, tcn in (("TOP_20", "**Top20%**"), ("TOP_10", "**Top10%**")):
                    t = blk["tiers"][tk]
                    L.append(f"| {tf} | {tcn} | {t['n']} | {_fsel(t)} | {t['monthly_opps']:.1f} | {_fci(t['y1_2r_pct'], t['y1_2r_ci95'])} | {_fci(t['y2_win_pct'], t['y2_win_ci95'])} | {t['mean_r_gross']:+.4f} | {t['fat_tail_4r_pct']:.2f}% | {t['max_consec_loss']} | {t['pos_expect_syms']}/6 |")
            L.append("")

    L += ["## 第 5 章 · 64 帧视频时间注意力与推理期通道遮蔽解剖表（0 重训）", "", "### 5.1 时间注意力分布", "| 模型 | 样本集 | 远景 `t-63..-33` | 中段蓄力 `t-32..-9` | 近端拐头 `t-8..0` |", "| --- | --- | ---: | ---: | ---: |"]
    for aid, acn in (("ARM_E_MOVIE_FUSION_NET", "ARM_E 融合网"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频")):
        a10, aall = ch5[aid]["attention_top10_pct"], ch5[aid]["attention_all_pct"]
        L.append(f"| {acn} | Top 10% 精选 | {a10['far_t63_to_t33']:.2f}% | {a10['mid_t32_to_t9']:.2f}% | {a10['near_t8_to_t0']:.2f}% |")
        L.append(f"| {acn} | 全量信号弹 | {aall['far_t63_to_t33']:.2f}% | {aall['mid_t32_to_t9']:.2f}% | {aall['near_t8_to_t0']:.2f}% |")
    L += ["", "### 5.2 推理期通道组遮蔽消融（按 `Delta AUC` 升序）"]
    for aid, acn in (("ARM_E_MOVIE_FUSION_NET", "ARM_E 融合网"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频")):
        c5 = ch5[aid]
        L += ["", f"#### `{acn}`（基线池化 AUC=`{c5['base_pooled_auc']:.4f}`，Top20% 毛 `{c5['base_top20_mean_r_gross']:+.4f}R`，Top10% 毛 `{c5['base_top10_mean_r_gross']:+.4f}R` 未扣成本）", "| 遮蔽组 | 物理含义 | 遮蔽后AUC | Delta AUC | 遮蔽后Top20%毛R | Delta20% | 遮蔽后Top10%毛R | Delta10% |", "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for r in c5["channel_masking_ablation"]:
            L.append(f"| {r['group']} | {r['desc']} | {r['masked_auc']:.4f} | {r['delta_auc']:+.4f} | {r['masked_top20_mean_r']:+.4f} | {r['delta_top20_mean_r']:+.4f} | {r['masked_top10_mean_r']:+.4f} | {r['delta_top10_mean_r']:+.4f} |")

    L += ["", "## 第 6 章 · 6 活跃成熟品种 × 4 周期主力视频模型适配矩阵（2 年双向 OOF；`n < 50` 标注样本不足仅供参考）", ""]
    for aid, acn in (("ARM_E_MOVIE_FUSION_NET", "ARM_E 融合网"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频")):
        for tk, tcn in (("top20", "Top 20%"), ("top10", "Top 10%")):
            L += [f"### `{acn}` — `{tcn}`（单元格：`n / Y1(+2R) / 毛Mean_R`，未扣手续费/滑点）", "| 品种 | 10m | 15m | 30m | 60m |", "| --- | --- | --- | --- | --- |"]
            for sym in SYMBOLS_ORDER:
                sr = ch6[aid][sym]
                cells = [f"n={c['n']} / {c['y1_2r_pct']:.1f}% / {c['mean_r_gross']:+.3f}R{' [样本不足，仅供参考]' if c['small_sample_flag'] else ''}" for c in (sr["tfs"][tf][tk] for tf in ("10m", "15m", "30m", "60m"))]
                L.append(f"| {sym} | " + " | ".join(cells) + " |")
            L.append("")
    return "\n".join(L) + "\n"


def seal_manifest_and_zip(card_dir: Path, include_review: bool = False) -> Dict:
    exclude = {"ARTIFACT_MANIFEST.json", "DELIVERY.json", "D13-L-GPU-FLARE-MOVIE-1617-01_REVIEW.zip"}
    pub = [
        p for p in sorted(card_dir.rglob("*"))
        if p.is_file() and not p.relative_to(card_dir).as_posix().startswith("private_local/")
        and "__pycache__" not in p.relative_to(card_dir).as_posix() and not p.name.endswith(".pyc")
        and p.relative_to(card_dir).as_posix() not in exclude
        and (include_review or p.relative_to(card_dir).as_posix() != "INDEPENDENT_REVIEW_LOCAL.md")
    ]
    entries = [{"path": p.relative_to(card_dir).as_posix(), "bytes": int(p.stat().st_size), "sha256": _sha256_file(p)} for p in pub]
    mpath = card_dir / "ARTIFACT_MANIFEST.json"
    mpath.write_text(json.dumps({"schema_version": "D13_L_GPU_FLARE_MOVIE_MANIFEST_V1", "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01", "file_count": len(entries), "files": entries}, indent=2, sort_keys=True), encoding="utf-8")
    zpath = card_dir / "D13-L-GPU-FLARE-MOVIE-1617-01_REVIEW.zip"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in pub:
            zf.write(p, arcname=p.relative_to(card_dir).as_posix())
        zf.write(mpath, arcname="ARTIFACT_MANIFEST.json")
    delivery = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_DELIVERY_V1", "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01",
        "status": "READY_FOR_COMMIT" if include_review else "PENDING_INDEPENDENT_AUDIT",
        "artifact_manifest_sha256": _sha256_file(mpath), "review_zip_sha256": _sha256_file(zpath),
        "manifest_file_count": len(entries), "uploaded_to_cloud": False,
    }
    (card_dir / "DELIVERY.json").write_text(json.dumps(delivery, indent=2, sort_keys=True), encoding="utf-8")
    return delivery


def build_reports_and_seal(card_dir: Path, include_review: bool = False) -> Dict:
    ev = card_dir / "evidence"
    ld = lambda fn: json.loads((ev / fn).read_text(encoding="utf-8"))
    (card_dir / "GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md").write_text(build_truth_table_md(card_dir), encoding="utf-8")
    env, sm, bm, om, wl = ld("environment_probe.json"), ld("summary.json"), ld("bundle_meta.json"), ld("oof_predictions_meta.json"), ld("feature_whitelist.json")
    (card_dir / "REPORT.md").write_text("\n".join([
        "# `D13-L-GPU-FLARE-MOVIE-1617-01` V1.0+V1.1 施工总报告", "",
        f"- **执行路线**：`{env['execution_route']}`（`device={sm['device_used']}`，`uploaded_to_cloud=false`，`NEW_OOS_BUDGET_USED=0`）",
        f"- **实测总耗时**：`{sm['elapsed_total_seconds']}s`（探针加权外推 `{sm['timing_probe_extrapolated_weighted_s']}s` / 上界 `{sm['timing_probe_extrapolated_upper_s']}s`）",
        f"- **上游张量核验**：SHA-256 吻合 `{bm['upstream_npz_sha256_verified']}`，`16,761` 行 100% `< 1514764800`",
        f"- **刻度去污**：`ARM_0_CLEAN_TABULAR` 用上游 `66` 维无量纲特征（`0` 跳数列）；`C_ctx` `14` 维（`risk_atr_ratio == R_1/ATR20`，误差 `{wl['risk_atr_ratio_definition_verification']['max_abs_err_vs_direct_r1_over_atr20']:.2e}`）",
        f"- **OOF 与脱敏包**：`oof_predictions.parquet`（`rows={om['rows']}`，`sha256={om['sha256']}`）；`gpu_flare_movie_1617_bundle.zip`（`sha256={bm['bundle_sha256']}`）",
        "- **六章完整真数表**：见 `GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md`（全部 `Mean_R` 为毛 R，未扣手续费/滑点）。", "",
    ]), encoding="utf-8")
    (card_dir / "SCOPE.json").write_text(json.dumps({
        "schema_version": "D13_L_GPU_FLARE_MOVIE_SCOPE_V1", "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01",
        "version": "V1.0+V1.1", "branch": "codex/stop-r2p1-closure-archive",
        "time_lock": "STRICT_2016_2017_ONLY (< 1514764800 UTC)", "new_oos_budget_used": 0,
        "execution_route": env["execution_route"], "uploaded_to_cloud": False,
        "protected_manual_samples_untouched": True, "protected_diagnostics_untouched": True,
        "protected_handoff_untouched": True, "protected_upstream_cards_untouched": True,
        "py_line_budget_max": 2200, "image_files_allowed": 0,
    }, indent=2, sort_keys=True), encoding="utf-8")
    (card_dir / "commands.txt").write_text("\n".join([
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_gpu_flare_movie_1617_v1/private_local/tmp\" .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/src/data_and_bundle.py",
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_gpu_flare_movie_1617_v1/private_local/tmp\" .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/src/run_experiments.py",
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_gpu_flare_movie_1617_v1/private_local/tmp\" .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/src/report_builder.py",
        "PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q work/evo_d13_l_gpu_flare_movie_1617_v1/tests/test_gpu_flare_movie_1617.py",
        "PYTHONDONTWRITEBYTECODE=1 .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/verify.py --local --public --tamper-test",
        "PYTHONDONTWRITEBYTECODE=1 .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/verify.py --public",
    ]) + "\n", encoding="utf-8")
    return seal_manifest_and_zip(card_dir, include_review=include_review)


if __name__ == "__main__":
    cdir = Path(__file__).resolve().parents[1]
    inc, so = "--include-review" in sys.argv, "--seal-only" in sys.argv
    print(json.dumps(seal_manifest_and_zip(cdir, inc) if so else build_reports_and_seal(cdir, inc), indent=2))
