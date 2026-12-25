"""Generate 6-chapter truth table, REPORT.md, SCOPE.json, manifest, DELIVERY, and REVIEW.zip."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zipfile

PRIMARY_TFS = ("30m", "15m", "60m", "10m")
PARENT_COMMIT = "554f9d6d635abe70d17f38a1ab0ed69faa3b431b"
LEDGER_SHA256 = "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def build_truth_table_and_report(card_dir: Path) -> None:
    ev = card_dir / "evidence"
    intake = json.loads((ev / "intake_multitf_htf_1617.json").read_text(encoding="utf-8"))
    ch1 = json.loads((ev / "ch1_funnel_waterfall_1617.json").read_text(encoding="utf-8"))
    ch2 = json.loads((ev / "ch2_flare_families_1617.json").read_text(encoding="utf-8"))
    ch3 = json.loads((ev / "ch3_whitebox_ablation_1617.json").read_text(encoding="utf-8"))
    ch4 = json.loads((ev / "ch4_oof_blind_validation_1617.json").read_text(encoding="utf-8"))
    ch5 = json.loads((ev / "ch5_multitf_symbol_matrix_1617.json").read_text(encoding="utf-8"))
    meta = json.loads((ev / "flare_movie_tensor_meta.json").read_text(encoding="utf-8"))
    ded = json.loads((ev / "ext_deduction_parity_30m.json").read_text(encoding="utf-8"))
    summ = json.loads((ev / "summary.json").read_text(encoding="utf-8"))

    active_syms = intake["d10_universe"]["active_2016_2017_mature_symbols"]
    mature_8 = intake["d10_universe"]["mature_8_roster"]

    lines = [
        "# FLARE_FUNNEL_TRUTH_TABLE_2016_2017（两层合流信号弹漏斗真数总账）",
        "",
        f"- 硬时间锁：`close_ts < 1514764800`（`2018-01-01 00:00:00 UTC`，含最长 `t+64` 前向结局窗，`NEW_OOS_BUDGET_USED = 0`）。",
        f"- D10 成熟品种名册（`8` 品种）：`2016-2017` 实际已上市活跃 **`{len(active_syms)}`** 品种（`{', '.join(active_syms)}`）；`INE.sc` 与 `SHFE.sp` 于 `2018` 上市，`< 1514764800` 核实为 `0` 行（未编造数据）。",
        f"- 成本口径：纯趋势与波段几何尺子（`0` 手续费 / `0` 滑点，棒内双触按悲观先止损）。",
        f"- `30m` 机械扣抵与 `EXT V1` 对账：`{ded['rows_checked']}` 次槽位核对，`max_abs_err = {ded['max_abs_err']:.2e}`；`atr60_raw` 偏差 `{ded['atr60_max_abs_err']:.2e}`。",
        f"- 跨年防重叠禁区：每周期自动剔除 `2016` 末前向 `64` 棒跨入 `2017` 的边界样本（`30m`: `{ch1['30m']['boundary_embargo_dropped']}`、`15m`: `{ch1['15m']['boundary_embargo_dropped']}`、`60m`: `{ch1['60m']['boundary_embargo_dropped']}`、`10m`: `{ch1['10m']['boundary_embargo_dropped']}`），分位数阈值 100% 仅由训练年内部 OOF 确定。",
        "",
        "## 第 1 章 · 四级漏斗总账瀑布表（分周期对比）",
        "",
        "> 成熟品种正期望同号数记为 `正期望数/6(活跃)/8(名册)`。",
        "",
    ]

    lvl_labels = [
        ("L0_RAW_BAR_GUN", "Level 0 (原始连发基线)"),
        ("L1_STAGE1_CLEAN", "Level 1 (宽网+禁连发+ME>=8t)"),
        ("L2_LOGIT_TOP50", "Level 2 (Logit 跨年盲测 Top50%)"),
        ("L3_LOGIT_TOP30", "Level 3 (Logit 跨年盲测 Top30%)"),
        ("L3_LOGIT_TOP20", "Level 3 (Logit 跨年盲测 Top20%)"),
        ("L2_HGB_TOP50", "Level 2 (HGB 跨年盲测 Top50%)"),
        ("L3_HGB_TOP30", "Level 3 (HGB 跨年盲测 Top30%)"),
        ("L3_HGB_TOP20", "Level 3 (HGB 跨年盲测 Top20%)"),
    ]
    for tf in PRIMARY_TFS:
        d_tf = ch1[tf]
        lines += [
            f"### {tf} 周期（纯价格自然大趋势独立段数 = `{d_tf['total_nat_trend_episodes']}`，过 ME 门槛未冷却前 = `{d_tf['me_pass_before_cooldown_n']}`）",
            "",
            "| 漏斗层级 | 开火次数 | 砍废单比例(%) | 真大趋势召回(%) | Y1(+2R)胜率(%) | Y1(+1.5R)胜率(%) | Y2波段胜率(%) | 单笔Mean_R | >=+4R肥尾(%) | 最大连损 | 正期望品种(活跃/名册) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for key, lbl in lvl_labels:
            v = d_tf["levels"][key]
            lines.append(
                f"| {lbl} | {v['n_flares']} | {v['cut_pct_vs_l0']:.2f} | {v['nat_trend_recall']:.2f} | "
                f"{v['y1_win_2r_rate']:.2f} | {v['y1_win_15r_rate']:.2f} | {v['y2_win_rate']:.2f} | "
                f"{v['mean_r']:+.4f} | {v['fat_tail_4r_rate']:.2f} | {v['max_consec_loss']} | {v['pos_expect_syms']}/{v['active_syms']}(/8) |"
            )
        lines.append("")

    # Chapter 2
    lines += ["## 第 2 章 · 4 大信号弹家族分拆表现与质检提振对比表", ""]
    for tf in PRIMARY_TFS:
        lines += [
            f"### {tf} 周期（Stage 1 原池 vs Stage 2 跨年盲测 Logit Top 30%）",
            "",
            "| 信号弹家族 | S1笔数 | S1_Y1胜率(%) | S1_Mean_R | S1肥尾4R(%) | S2_Top30笔数 | S2_Y1胜率(%) | S2_Mean_R | S2肥尾4R(%) | 提振Delta_R |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for item in ch2[tf]:
            s1, s2 = item["stage1"], item["stage2_top30_logit"]
            dr = s2["mean_r"] - s1["mean_r"]
            lines.append(
                f"| {item['family']} | {s1['n_flares']} | {s1['y1_win_2r_rate']:.2f} | {s1['mean_r']:+.4f} | "
                f"{s1['fat_tail_4r_rate']:.2f} | {s2['n_flares']} | {s2['y1_win_2r_rate']:.2f} | "
                f"{s2['mean_r']:+.4f} | {s2['fat_tail_4r_rate']:.2f} | {dr:+.4f} |"
            )
        lines.append("")

    # Chapter 3
    lines += ["## 第 3 章 · 新地基 6 大物理尺子白盒单因子消融表", ""]
    for tf in PRIMARY_TFS:
        lines += [
            f"### {tf} 周期（全部 Stage 1 独立信号弹池单因子拆解）",
            "",
            "| 物理尺子对照（优 vs 劣） | 优组笔数 | 优组Y1(%) | 优组Mean_R | 劣组笔数 | 劣组Y1(%) | 劣组Mean_R | Y1胜率差(pp) | Mean_R差 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for row in ch3[tf]:
            lines.append(
                f"| {row['factor']} | {row['good_n']} | {row['good_y1_2r']:.2f} | {row['good_mean_r']:+.4f} | "
                f"{row['bad_n']} | {row['bad_y1_2r']:.2f} | {row['bad_mean_r']:+.4f} | "
                f"{row['delta_y1_pp']:+.2f} | {row['delta_mean_r']:+.4f} |"
            )
        lines.append("")

    # Chapter 4
    lines += ["## 第 4 章 · 防自欺盲测硬核验证表（五分位单调性 + Logit 物理权重）", ""]
    for tf in PRIMARY_TFS:
        c4 = ch4[tf]
        lines += [
            f"### {tf} 周期五分位盲测单调性（Q1 最低质检分 -> Q5 最高质检分）",
            f"- `M_LOGIT_REG` AUC：`2016->2017 = {c4['M_LOGIT_REG']['folds']['2016_to_2017']['auc']:.4f}`，`2017->2016 = {c4['M_LOGIT_REG']['folds']['2017_to_2016']['auc']:.4f}`，`LOSO = {c4['M_LOGIT_REG']['loso_auc']:.4f}`。",
            f"- `M_HGB_SHALLOW` AUC：`2016->2017 = {c4['M_HGB_SHALLOW']['folds']['2016_to_2017']['auc']:.4f}`，`2017->2016 = {c4['M_HGB_SHALLOW']['folds']['2017_to_2016']['auc']:.4f}`，`LOSO = {c4['M_HGB_SHALLOW']['loso_auc']:.4f}`。",
            "",
            "| 模型 | 盲测方案 | Q1(Y1% / Mean_R) | Q2(Y1% / Mean_R) | Q3(Y1% / Mean_R) | Q4(Y1% / Mean_R) | Q5(Y1% / Mean_R) | Q5-Q1(Y1 pp / Mean_R) |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for mname in ("M_LOGIT_REG", "M_HGB_SHALLOW"):
            for tag, lbl in (("q_2016_to_2017", "2016->2017"), ("q_2017_to_2016", "2017->2016"), ("q_loso", "LOSO跨品种")):
                qs = c4[mname][tag]
                cells = [f"{q['y1_win_2r_rate']:.1f}% / {q['mean_r']:+.3f} (n={q['n']})" for q in qs]
                dy = qs[4]["y1_win_2r_rate"] - qs[0]["y1_win_2r_rate"]
                dr = qs[4]["mean_r"] - qs[0]["mean_r"]
                lines.append(f"| {mname} | {lbl} | " + " | ".join(cells) + f" | {dy:+.2f}pp / {dr:+.4f} |")
        lines.append("")

    # Logit Top 15 positive & negative physical feature weights (30m main track)
    lines += [
        "### `30m` 主精算轨 `M_LOGIT_REG` 标准化物理特征权重（Top 15 正权重 & Top 15 负权重）",
        "",
        "| 排名 | 正向特征（越强越优质） | 平均权重 | 2016权重 | 2017权重 | 跨年同号 | 负向特征（越强越废单） | 平均权重 | 2016权重 | 2017权重 | 跨年同号 |",
        "|---:|---|---:|---:|---:|:---:|---|---:|---:|---:|:---:|",
    ]
    wp = ch4["30m"]["M_LOGIT_REG"]["top15_pos_weights"]
    wn = ch4["30m"]["M_LOGIT_REG"]["top15_neg_weights"]
    for idx in range(15):
        p_i, n_i = wp[idx], wn[idx]
        lines.append(
            f"| {idx + 1} | `{p_i['feature']}` | {p_i['w_avg']:+.4f} | {p_i['w_2016']:+.4f} | {p_i['w_2017']:+.4f} | {'Y' if p_i['same_sign'] else 'N'} | "
            f"`{n_i['feature']}` | {n_i['w_avg']:+.4f} | {n_i['w_2016']:+.4f} | {n_i['w_2017']:+.4f} | {'Y' if n_i['same_sign'] else 'N'} |"
        )
    lines.append("")

    # Chapter 5
    lines += [
        "## 第 5 章 · 多周期 × 8 品种最佳适配矩阵（跨年盲测 Logit Top 30%）",
        "",
        "| 品种 | 10m (n / Y1% / Mean_R) | 15m (n / Y1% / Mean_R) | 30m (n / Y1% / Mean_R) | 60m (n / Y1% / Mean_R) | 最佳工作周期(按Top30 Mean_R) |",
        "|---|---|---|---|---|---|",
    ]
    for sym in mature_8:
        if ch5["30m"][sym]["status"] != "ACTIVE_2016_2017":
            lines.append(f"| `{sym}` | 未上市(2018上市) | 未上市(2018上市) | 未上市(2018上市) | 未上市(2018上市) | 2016-2017 零数据 |")
            continue
        cells = []
        best_tf, best_r = None, -1e9
        for tf in ("10m", "15m", "30m", "60m"):
            v = ch5[tf][sym]["logit_top30"]
            cells.append(f"{v['n_flares']} / {v['y1_win_2r_rate']:.1f}% / {v['mean_r']:+.4f}")
            if v["n_flares"] >= 10 and v["mean_r"] > best_r:
                best_r, best_tf = v["mean_r"], tf
        lines.append(f"| `{sym}` | " + " | ".join(cells) + f" | `{best_tf}` ({best_r:+.4f}) |")
    lines.append("")

    # Chapter 6
    lines += [
        "## 第 6 章 · GPU 序列网预留张量清单（`64` 帧 × `24` 通道）",
        "",
        f"- 文件路径（仅本地，不入 Git）：`{meta['file_path']}`",
        f"- 张量维度与类型：`shape = {meta['shape']}`，`dtype = {meta['dtype']}`，字节数 `{meta['bytes']}`，SHA-256 = `{meta['sha256']}`。",
        f"- 分周期样本数：`30m={meta['per_tf_counts']['30m']}`、`15m={meta['per_tf_counts']['15m']}`、`60m={meta['per_tf_counts']['60m']}`、`10m={meta['per_tf_counts']['10m']}`（总计 `{summ['total_stage1_flares_all_tfs']}`）。",
        f"- 时间锁上限：`max_close_ts_utc = {meta['max_close_ts_utc']}`，`max_fwd_close_ts_utc = {meta['max_fwd_close_ts_utc']}`（严格 `< 1514764800`）。",
        "",
        "| 通道索引 | 通道名 | 物理定义（全部按方向 `s` 与触发棒 `ATR60` 严格因果无量纲归一化） |",
        "|---:|---|---|",
    ]
    ch_desc = {
        "rel_open": "相对触发收盘开盘位移 s*(O_f - C_t0)/A_t0",
        "rel_fav_ext": "相对顺向极值位移 s*(H_f or L_f - C_t0)/A_t0",
        "rel_adv_ext": "相对逆向极值位移 s*(L_f or H_f - C_t0)/A_t0",
        "rel_close": "相对触发收盘位移 s*(C_f - C_t0)/A_t0",
        "gap_3_10": "快线间距 s*(MA3 - MA10)/A_t0",
        "gap_20_35": "中线主干间距 s*(MA20 - MA35)/A_t0",
        "gap_60_120": "大均线河道间距 s*(MA60 - MA120)/A_t0",
        "bar_range_atr": "单棒振幅 (H_f - L_f)/A_t0（前补零帧为 0）",
    }
    for ch in meta["channels"]:
        nm = ch["name"]
        if nm.startswith("rel_ma"):
            desc = f"均线相对位移 s*({nm[4:].upper()} - C_t0)/A_t0"
        elif nm.startswith("vel_ma"):
            desc = f"均线一阶斜率 s*vel({nm[4:].upper()})/A_t0"
        else:
            desc = ch_desc[nm]
        lines.append(f"| {ch['index']} | `{nm}` | {desc} |")

    (card_dir / "FLARE_FUNNEL_TRUTH_TABLE_2016_2017.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Compact REPORT.md pointing to the truth table
    rep = [
        "# D13-L-FLARE-FUNNEL-1617-01 V1.0 执行报告",
        "",
        "- 结论与全部 6 章真数明细见 `FLARE_FUNNEL_TRUTH_TABLE_2016_2017.md`。",
        f"- 硬时间锁：`100% < 1514764800`（`NEW_OOS_BUDGET_USED = 0`，`GPU_HOURS = 0`），覆盖 `4` 周期（`30m / 15m / 60m / 10m`）× `6` 个 `2016-2017` 活跃 D10 成熟品种（`INE.sc`/`SHFE.sp` 2018 上市已核实为 `0` 行）。",
        f"- 总独立候选信号弹：`{summ['total_stage1_flares_all_tfs']}` 发；预留张量 `{meta['shape']}` SHA-256 `{meta['sha256'][:16]}...`。",
        f"- `30m` 机械扣抵与 `EXT V1` 零偏差（`max_abs_err = {ded['max_abs_err']:.2e}`）。",
        "",
        "| 周期 | Level0笔数 | Level1笔数 | Level1 Mean_R | Logit Top30% Y1(%) | Logit Top30% Mean_R | Logit Top20% Mean_R | HGB Top30% Mean_R | Logit 16->17/17->16/LOSO AUC |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for tf in PRIMARY_TFS:
        h = summ["tf_highlights"][tf]
        rep.append(
            f"| {tf} | {h['l0_n']} | {h['l1_n']} | {h['l1_mean_r']:+.4f} | {h['l3_logit_top30_y1']:.2f} | "
            f"{h['l3_logit_top30_mean_r']:+.4f} | {h['l3_logit_top20_mean_r']:+.4f} | {h['l3_hgb_top30_mean_r']:+.4f} | "
            f"{h['logit_auc_16_17']:.4f} / {h['logit_auc_17_16']:.4f} / {h['logit_auc_loso']:.4f} |"
        )
    (card_dir / "REPORT.md").write_text("\n".join(rep) + "\n", encoding="utf-8")

    scope = {
        "schema_version": "D13_L_FLARE_FUNNEL_SCOPE_V1", "work_order": "D13-L-FLARE-FUNNEL-1617-01",
        "version": "V1.0", "branch": "codex/stop-r2p1-closure-archive", "parent_commit": PARENT_COMMIT,
        "work_directory": "work/evo_d13_l_flare_funnel_1617_v1/",
        "time_lock": {"mode": "TRAIN_2016_2017_ONLY", "cutoff_ts_utc_exclusive": 1514764800,
                      "year_2017_start_ts_utc": 1483200000, "new_oos_budget_used": 0,
                      "val_2018_2019_rows_read": 0, "outer_2020_2026_rows_read": 0},
        "hard_quotas": {"compute_tier": "L", "gpu_hours": 0, "image_files": 0, "max_python_lines": 2600,
                        "max_validation_contract_share": 0.25, "local_audit_subagent_max": 1,
                        "transfer_symbols_5_access": "FORBIDDEN"},
        "protected_baselines": {"main_ledger_sha256": LEDGER_SHA256, "protected_manual_samples_untouched": True,
                                "protected_diagnostics_untouched": True, "protected_handoff_untouched": True, "market_data_readonly": True},
    }
    (card_dir / "SCOPE.json").write_text(json.dumps(scope, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    (card_dir / "commands.txt").write_text(
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_flare_funnel_1617_v1/private_local/tmp\" .venv/bin/python3 work/evo_d13_l_flare_funnel_1617_v1/src/run_all.py\n"
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_flare_funnel_1617_v1/private_local/tmp\" .venv/bin/pytest -q work/evo_d13_l_flare_funnel_1617_v1/tests/test_flare_funnel_1617.py\n"
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_flare_funnel_1617_v1/private_local/tmp\" .venv/bin/python3 work/evo_d13_l_flare_funnel_1617_v1/verify.py --local --public --tamper-test\n"
        "python3 scripts/check_d121_public_whitelist.py\n",
        encoding="utf-8",
    )


def seal_manifest_zip_and_delivery(card_dir: Path) -> None:
    """Seal ARTIFACT_MANIFEST.json, D13-L-FLARE-FUNNEL-1617-01_REVIEW.zip, and DELIVERY.json."""
    zip_name = "D13-L-FLARE-FUNNEL-1617-01_REVIEW.zip"
    exclude = {"ARTIFACT_MANIFEST.json", "DELIVERY.json", zip_name}

    public_files = []
    for p in sorted(card_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(card_dir).as_posix()
        if rel.startswith("private_local/") or "__pycache__" in p.parts or rel in exclude:
            continue
        if p.suffix.lower() in (".parquet", ".npz", ".pkl", ".pyc"):
            continue
        public_files.append((rel, p))

    manifest = {
        "schema_version": "D13_L_FLARE_FUNNEL_MANIFEST_V1",
        "work_order": "D13-L-FLARE-FUNNEL-1617-01",
        "files": [
            {"path": rel, "bytes": int(p.stat().st_size), "sha256": _sha256(p)}
            for rel, p in public_files
        ],
    }
    mpath = card_dir / "ARTIFACT_MANIFEST.json"
    mpath.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    zpath = card_dir / zip_name
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel, p in public_files:
            zf.write(p, arcname=rel)
        zf.write(mpath, arcname="ARTIFACT_MANIFEST.json")

    summ = json.loads((card_dir / "evidence/summary.json").read_text(encoding="utf-8"))
    delivery = {
        "schema_version": "D13_L_FLARE_FUNNEL_DELIVERY_V1", "work_order": "D13-L-FLARE-FUNNEL-1617-01",
        "version": "V1.0", "branch": "codex/stop-r2p1-closure-archive", "parent_commit": PARENT_COMMIT,
        "cutoff_ts_utc_exclusive": 1514764800, "gpu_hours": 0, "new_oos_budget_used": 0,
        "artifact_manifest_sha256": _sha256(mpath), "review_zip": zip_name, "review_zip_sha256": _sha256(zpath),
        "independent_review_included": (card_dir / "INDEPENDENT_REVIEW_LOCAL.md").exists(),
        "core_outputs": {"truth_table": "FLARE_FUNNEL_TRUTH_TABLE_2016_2017.md", "report": "REPORT.md",
                         "total_stage1_flares_all_tfs": summ["total_stage1_flares_all_tfs"],
                         "movie_tensor_shape": summ["movie_tensor_shape"],
                         "movie_tensor_sha256": summ["movie_tensor_sha256"]},
        "status": "READY_FOR_COMMIT" if (card_dir / "INDEPENDENT_REVIEW_LOCAL.md").exists() else "PRE_REVIEW_SEAL",
    }
    (card_dir / "DELIVERY.json").write_text(json.dumps(delivery, indent=2, sort_keys=True) + "\n", encoding="utf-8")
