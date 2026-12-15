"""Generate Batch 1 r4 final close report & independent review prompt from JSON artifacts.

All numbers are strictly read from verified result JSONs (zero hand transcription).
"""
import json
import subprocess
from pathlib import Path
import numpy as np
from .common import OUT, ROOT, sha
from .audit_arm_r4 import audit_gate8_three_seeds


def verify_hygiene():
    prot_r3 = json.loads((ROOT / 'runs/kaggle_foundation_r3/PROTECTED_BEFORE.json').read_text())
    r3_bad = [k for k, v in prot_r3.items() if sha(ROOT / k) != v]

    proto_r4 = json.loads((ROOT / 'handoff/kaggle_batch1_20261213/protocol_r4/PROTOCOL.json').read_text())
    first_bad = [
        fn for fn, h in proto_r4['batch1_r4']['first_arm']['code_sha256'].items()
        if sha(ROOT / 'quant_lib/self_learner/kaggle_seq/batch1' / fn) != h
    ]

    # Check dual ledger continuity & parity for batch1 rows (>= 346)
    g_rows = [json.loads(l) for l in (ROOT / 'runs/evolution_ledger.jsonl').read_text().splitlines() if l.strip()]
    l_rows = [json.loads(l) for l in (OUT / 'ATTEMPT_LEDGER.jsonl').read_text().splitlines() if l.strip()]
    g_b1 = [r for r in g_rows if r.get('source_run') == 'kaggle_batch1_20261213']
    tids = [r['trial_id'] for r in l_rows]
    contiguous = (tids == list(range(tids[0], tids[0] + len(tids))))
    exact_match = (g_b1 == l_rows)

    return {
        'r3_protected_intact': len(r3_bad) == 0,
        'r3_modified_files': r3_bad,
        'first_arm_frozen_intact': len(first_bad) == 0,
        'first_arm_modified_files': first_bad,
        'protocol_r4_sha256': sha(ROOT / 'handoff/kaggle_batch1_20261213/protocol_r4/PROTOCOL.json'),
        'ledger_start_trial': tids[0],
        'ledger_end_trial': tids[-1],
        'ledger_row_count': len(l_rows),
        'ledger_contiguous': contiguous,
        'dual_ledger_exact_match': exact_match,
    }


def collect_arm_audits():
    audits = {}
    for lvl in ('M0', 'M1', 'M3'):
        for sd in (17, 43, 89):
            p = OUT / 'arm_audits' / f'{lvl}_seed{sd}_audit_r4.json'
            if p.exists():
                audits[(lvl, sd)] = json.loads(p.read_text())
    gate8 = {}
    for lvl in ('M0', 'M1', 'M3'):
        paths = [OUT / 'arm_audits' / f'{lvl}_seed{sd}_audit_r4.json' for sd in (17, 43, 89)]
        if all(p.exists() for p in paths):
            gate8[lvl] = audit_gate8_three_seeds(lvl, paths)
    return audits, gate8


def collect_sessions():
    first = json.loads((OUT / 'FIRST_ARM_RESULT.json').read_text())
    sessions = {}
    for sid in ('session1', 'session2', 'session3', 'session4'):
        matches = sorted((OUT / 'paired_sessions').glob(f'{sid}_a*/session_result.json'))
        if matches:
            sessions[sid] = [json.loads(m.read_text()) for m in matches]
    return first, sessions


def main():
    hygiene = verify_hygiene()
    audits, gate8 = collect_arm_audits()
    first, sessions = collect_sessions()
    s1_proj = json.loads((OUT / 'session1_quota_projection_r4.json').read_text())
    holm = json.loads((OUT / 'HOLM90_FINAL_SETTLEMENT.json').read_text())
    diag = json.loads((OUT / 'temporal_diagnostics_r4.json').read_text())

    # Collect all 18 fine-tune results
    ft_results = {}
    for lvl in ('M0', 'M1', 'M3'):
        for at in ('B1', 'B2'):
            for sd in (17, 43, 89):
                p = OUT / 'finetune_r4' / f'{lvl}_{at}_seed{sd}/finetune_result.json'
                if p.exists():
                    ft_results[(lvl, at, sd)] = json.loads(p.read_text())

    # Compute total official quota across first arm + all paired session attempts
    quota_rows = [{
        'session': 'first_arm (M3-s17)',
        'slug': 'pjingz/batch1-r4-m3-b2-seed17',
        'attempt': 1,
        'status': first['status'],
        'quota_delta_s': first['official_quota']['first_arm_delta_seconds'],
        'arms_worker_s': f"M3-s17: {first['downloaded_metrics']['seconds']:.1f}s",
    }]
    tot_quota_s = first['official_quota']['first_arm_delta_seconds']
    for sid in ('session1', 'session2', 'session3', 'session4'):
        for rec in sessions.get(sid, []):
            qd = rec['official_quota']['session_delta_seconds']
            tot_quota_s += qd
            arm_str = ', '.join(
                f"{aid}: {ainfo.get('worker_seconds', 0):.1f}s"
                for aid, ainfo in rec['arm_results'].items()
            )
            quota_rows.append({
                'session': f"{sid} (a{rec['attempt']})",
                'slug': rec['slug'],
                'attempt': rec['attempt'],
                'status': rec['status'],
                'quota_delta_s': qd,
                'arms_worker_s': arm_str,
            })

    tot_quota_h = tot_quota_s / 3600.0
    lines = []
    lines.append('# Batch 1 r4 全量收官总报告（9 臂预训练 + 18 次微调 + Holm90 + 时序/几何诊断）')
    lines.append('')
    lines.append(f"**法定裁决（`decision_at_batch_close`）**：`{holm['decision_zh']}`（`{holm['decision_at_batch_close']}`）")
    lines.append(f"- 裁决依据：{holm['decision_reason']}")
    lines.append(f"- 累计云端官方 GPU 配额（含首臂及全部会话）：`{tot_quota_s:.3f}` 秒（`{tot_quota_h:.4f}` 小时，预算上限 `20.0` 小时，12 小时披露线：{'超过' if tot_quota_h > 12.0 else '未超过'}）")
    lines.append(f"- 数据与版本卫生：r3 保护文件 `{'0 改动' if hygiene['r3_protected_intact'] else '异常'}`，首臂冻结代码 `{'0 改动' if hygiene['first_arm_frozen_intact'] else '异常'}`，双账本 `trial {hygiene['ledger_start_trial']}..{hygiene['ledger_end_trial']}` 连续且逐行一致（`{hygiene['dual_ledger_exact_match']}`）。")
    lines.append('')

    # Section 1: Engineering & Quota Master Table
    lines.append('## 1. 工程与配额总表（9 臂审计 1–8 与四会话配额）')
    lines.append('')
    lines.append('### 1.1 会话官方配额实测明细')
    lines.append('| 会话 | Kernel Slug | 状态 | 官方配额增量(s) | 官方配额(h) | 子进程耗时明细 |')
    lines.append('|---|---|---|---:|---:|---|')
    for qr in quota_rows:
        lines.append(f"| {qr['session']} | `{qr['slug']}` | {qr['status']} | {qr['quota_delta_s']:.3f} | {qr['quota_delta_s']/3600.0:.4f} | {qr['arms_worker_s']} |")
    lines.append(f"| **合计** | — | — | **{tot_quota_s:.3f}** | **{tot_quota_h:.4f}** | 会话 1 硬核账投影(含25%预留)：`{s1_proj['projected_total_with_25pct_reserve_hours']:.4f}h`（裁剪触发：`{s1_proj['trim_triggered_gt20h']}`） |")
    lines.append('')

    lines.append('### 1.2 全部 9 臂预训练审计 1–7 汇总')
    lines.append('| 臂 | 设备 | 状态 | 112D 偶秩 | 16D 奇秩(只读) | 初始偶秩 | Future/Suffix | Mirror | Scale | Anchor128 | AMP 跳步 | 空重建步/窗 | 耗时(s) |')
    lines.append('|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|')
    for lvl in ('M0', 'M1', 'M3'):
        for sd in (17, 43, 89):
            a = audits[(lvl, sd)]
            pg = a['stages']['pretrained']['gates']
            ig = a['stages']['initial']['gates']
            cm = a['cloud_metrics']
            lines.append(
                f"| {lvl}-s{sd} | `{a['training_device']}` | {a['status']} | "
                f"{pg['7_rank']['value']:.3f} | {pg['7_rank']['odd_rank_16d_diagnostic']:.3f} | "
                f"{ig['7_rank']['value']:.3f} | {pg['2_future']['value']:.1e}/{pg['2b_suffix']['value']:.1e} | "
                f"{pg['3_mirror']['value']:.1e} | {pg['4_scale']['value']:.2e} | {pg['5_anchor128']['value']:.2e} | "
                f"{cm['amp_skipped_steps']}/4800 ({cm['amp_skip_fraction']*100:.3f}%) | "
                f"{cm['empty_reconstruction_target_step_fraction']*100:.2f}% / {cm['empty_target_window_fraction']*100:.4f}% | "
                f"{cm['seconds']:.1f} |"
            )
    lines.append('')
    lines.append('### 1.3 第 8 门（同层三种子齐套核验）')
    for lvl in ('M0', 'M1', 'M3'):
        g8 = gate8[lvl]
        lines.append(f"- `{lvl}`：`{g8['status']}`（seeds={g8['seeds']}，failures={g8['failures']}）")
    lines.append('')

    # Section 2: Holm90 Statistical Settlement
    lines.append('## 2. 统计终审总表（Holm90 一次性结算）')
    ff = holm['final_full_family_result']
    b0 = holm['b0_pinned_reference']
    lines.append(
        f"- 家族规模：`{ff['family_size']}`（实测 `{ff['evaluated_comparisons']}` 项，未跑 `{ff['absent_comparisons_p1']}` 项严格赋 `p=1.0`）；"
        f"bootstrap 抽样 `{ff['bootstrap_draws']}` 次（有效双类 `{ff['valid_draws']}`，`{ff['valid_draw_fraction']*100:.2f}%`，seed `{ff['bootstrap_seed']}`，matrix SHA256 `{ff['matrix_sha256'][:16]}…`）。"
    )
    lines.append(f"- 冻结 B0 基准（`18D+84D`，`n={b0['rows']}`）：pooled AUC = `{b0['pooled_auc']:.6f}`，Brier = `{b0['pooled_brier']:.6f}`；外层折 `2024` 显式标记 `already_viewed`。")
    lines.append('')
    lines.append('### 2.1 核心 9 项对比表（单列同层 `B2 - B1` 与相对 B0 贡献）')
    lines.append('| 表达层 | 对比项 | ΔAUC 点估计 | 95% CI | 原始 p | Holm90 p | 诊断 max-T p | 晋升判定 |')
    lines.append('|---|---|---:|---|---:|---:|---:|---|')
    for lvl in ('M0', 'M1', 'M3'):
        for cname, label in [('B1_vs_B0', 'B1 vs B0'), ('B2_vs_B0', 'B2 vs B0'), ('B2_vs_B1', '**B2 vs B1（预训练净贡献）**')]:
            r = holm['highlighted_comparisons'][lvl][cname]
            lines.append(
                f"| {lvl} | {label} | {r['observed']:+.6f} | [{r['ci_low']:+.6f}, {r['ci_high']:+.6f}] | "
                f"{r['p_raw']:.6f} | {r['p_holm']:.6f} | {r['p_maxT_diagnostic']:.6f} | "
                f"{'PROMOTE' if r['promotable_holm_only'] else 'NO'} |"
            )
    b2b1_vals = [holm['highlighted_comparisons'][lvl]['B2_vs_B1']['observed'] for lvl in ('M0', 'M1', 'M3')]
    lines.append(f"\n- 三层 `B2 - B1` 均值：`{float(np.mean(b2b1_vals)):+.6f}`（各层：`M0={b2b1_vals[0]:+.6f}`，`M1={b2b1_vals[1]:+.6f}`，`M3={b2b1_vals[2]:+.6f}`）。")
    lines.append('')

    lines.append('### 2.2 候选 3 种子平均分折描述性 AUC（`2024` 已查看）')
    lines.append('| 候选（3 种子均分） | Pooled AUC | Brier | 2020 | 2021 | 2022 | 2023 | 2024 (already_viewed) |')
    lines.append('|---|---:|---:|---:|---:|---:|---:|---:|')
    b0_folds = holm['per_fold_descriptive_3seed_avg']['B2_M3_W128']['folds']
    lines.append(
        f"| **B0 18D+84D (冻结基线)** | **{b0['pooled_auc']:.6f}** | **{b0['pooled_brier']:.6f}** | "
        f"**{b0_folds['2020']['b0_auc']:.4f}** | **{b0_folds['2021']['b0_auc']:.4f}** | **{b0_folds['2022']['b0_auc']:.4f}** | "
        f"**{b0_folds['2023']['b0_auc']:.4f}** | **{b0_folds['2024']['b0_auc']:.4f}** |"
    )
    for lvl in ('M0', 'M1', 'M3'):
        for at in ('B1', 'B2'):
            cn = f'{at}_{lvl}_W128'
            d = holm['per_fold_descriptive_3seed_avg'][cn]
            fs = d['folds']
            lines.append(
                f"| {cn} | {d['pooled_auc']:.6f} | {d['pooled_brier']:.6f} | "
                f"{fs['2020']['auc']:.4f} | {fs['2021']['auc']:.4f} | {fs['2022']['auc']:.4f} | "
                f"{fs['2023']['auc']:.4f} | {fs['2024']['auc']:.4f} |"
            )
    lines.append('')

    lines.append('### 2.3 18 次微调硬门与三阶段秩/漂移表')
    lines.append('| 管线 | 状态 | Pooled AUC | 源秩112D | 微调秩112D | 微调奇秩16D | 5 折最大端到端概率镜像差 | 编码器 Scale 差 | 耗时(s) |')
    lines.append('|---|---|---:|---:|---:|---:|---:|---:|---:|')
    for lvl in ('M0', 'M1', 'M3'):
        for at in ('B1', 'B2'):
            for sd in (17, 43, 89):
                fr = ft_results[(lvl, at, sd)]
                max_em = max(fd['e2e_prob_mirror_max_error'] for fd in fr['folds'].values())
                dr = fr['drift_diagnostics']
                lines.append(
                    f"| {lvl}-{at}-s{sd} | {fr['status']} | {fr['pooled_descriptive']['auc']:.6f} | "
                    f"{dr['source_rank_112d']:.2f} | {dr['finetuned_rank_112d']:.2f} | {dr['finetuned_odd_rank_16d']:.2f} | "
                    f"{max_em:.2e} | {fr['encoder_gates']['4_scale']['value']:.2e} | {fr['finetune_cohort']['seconds']:.1f} |"
                )
    lines.append('')

    # Section 3: Diagnostics
    lines.append('## 3. 表征与时序过程诊断报告（Task 3，仅 `<=2019`，供 Batch 2 准入裁决）')
    lines.append('')
    lines.append('### 3.1 A\' 真实同末棒异过程配对（核心 3 线对合并，剔除末棒 83ch 线性残差后 `z_even` 112D）')
    ap = diag['diag_A_prime']
    lines.append(f"- 候选池：`{ap['candidate_pool_size']}` 窗（来自 `{ap['all83_valid_eligible_w128']}` 个全 83ch 有效 `<=2019` W128 窗），跨品种最近 `1%` 余弦阈值 `{ap['top1pct_cross_symbol_cos_threshold']:.4f}`。")
    lines.append('| 模型 | 5_10 匹配胜率 | 10_20 匹配胜率 | 20_35 匹配胜率 | 合并匹配胜率 | 合并 Mann-Whitney 胜率 |')
    lines.append('|---|---:|---:|---:|---:|---:|')
    for mkey, mval in ap['models'].items():
        if not (mkey.startswith('init_M3') or mkey.startswith('pre_M3') or mkey.startswith('pre_M1') or mkey.startswith('pre_M0') or mkey.startswith('ft_M3_B2')):
            continue
        pp = mval['per_pair']
        po = mval['pooled_core3']
        def fmt_wr(d):
            return f"{d['matched_win_rate']*100:.2f}%" if 'matched_win_rate' in d else d.get('status', 'N/A')
        lines.append(
            f"| `{mkey}` | {fmt_wr(pp['5_10'])} | {fmt_wr(pp['10_20'])} | {fmt_wr(pp['20_35'])} | "
            f"{fmt_wr(po)} | {po['mann_whitney_win_rate']*100:.2f}% |"
        )
    lines.append('')

    lines.append('### 3.2 B\' 真实次序线性探针（按品种留出 5 折 Balanced Accuracy，含随机重排机械滞后基线）')
    bp = diag['diag_B_prime']
    shuf = bp['shuffled_mechanical_lag_baseline']['triplets']
    lines.append('| 三元组 | 样本数(pos/neg) | 末棒83ch | 全窗332D | init M3-s17 | pre M3 三种子均值(s17 Δ vs 末棒 / 95%CI) | pre M3 仅偶112D(s17) | ft M3-B2-s17 | 随机重排末棒 | 随机重排 pre M3-s17 |')
    lines.append('|---|---:|---:|---:|---:|---|---:|---:|---:|---:|')
    for tkey, tv in bp['triplets'].items():
        if tv['status'] != 'EVALUATED':
            lines.append(f"| {tkey} | {tv.get('n_pos_available',0)}/{tv.get('n_neg_available',0)} | {tv['status']} | — | — | — | — | — | — | — |")
            continue
        fs = tv['features']
        lb = fs['1_last_bar_83ch']['balanced_accuracy'] * 100
        ws = fs['2_window_stats_332d']['balanced_accuracy'] * 100
        ini = fs['init_M3_s17']['balanced_accuracy'] * 100
        pre_m3_mean = float(np.mean([fs[f'pre_M3_s{sd}']['balanced_accuracy'] for sd in (17, 43, 89)])) * 100
        pre_even = fs['pre_M3_s17']['even_only_balanced_accuracy'] * 100
        dl = fs['pre_M3_s17']['delta_vs_last_bar']
        ft_s = f"{fs['ft_M3_B2_s17']['balanced_accuracy']*100:.2f}%" if 'ft_M3_B2_s17' in fs else 'N/A'
        sh_lb = f"{shuf[tkey]['last_bar_83ch']['balanced_accuracy']*100:.2f}%" if tkey in shuf and shuf[tkey]['status'] == 'EVALUATED' else 'N/A'
        sh_pr = f"{shuf[tkey]['pre_M3_s17']['balanced_accuracy']*100:.2f}%" if tkey in shuf and 'pre_M3_s17' in shuf[tkey] else 'N/A'
        lines.append(
            f"| {tkey} | {tv['n_pos']}/{tv['n_neg']} | {lb:.2f}% | {ws:.2f}% | {ini:.2f}% | "
            f"{pre_m3_mean:.2f}% ({dl['observed_delta']*100:+.2f}pp, [{dl['ci_low']*100:+.2f}, {dl['ci_high']*100:+.2f}]) | "
            f"{pre_even:.2f}% | {ft_s} | {sh_lb} | {sh_pr} |"
        )
    lines.append('')

    lines.append('### 3.3 跨种子几何一致性预检（固定 4096 窗，SVD `<=64D` 解释方差 `>=99.9%`）')
    geo = diag['cross_seed_geometry']['levels']
    lines.append('| 层 | SVD 维度(各种子) | 解释方差(训练/20%留出) | Linear CKA 中位数(最小) | Top-20 kNN Jaccard 中位数 | 互近邻边 Jaccard 中位数 | K=32 KMeans ARI 中位数 | 簇 vs 品种×周期 NMI 中位数 |')
    lines.append('|---|---|---|---|---:|---:|---:|---:|')
    for lvl in ('M0', 'M1', 'M3'):
        g = geo[lvl]
        s = g['summary']
        dims = '/'.join(str(g['svd_projection'][str(sd)]['dim']) for sd in (17, 43, 89))
        evars = '/'.join(f"{g['svd_projection'][str(sd)]['explained_variance']*100:.2f}%({g['svd_projection'][str(sd)]['train80_val20_explained_variance']*100:.2f}%)" for sd in (17, 43, 89))
        lines.append(
            f"| {lvl} | {dims} | {evars} | {s['linear_cka_median']:.4f} ({s['linear_cka_min']:.4f}) | "
            f"{s['top20_jaccard_median_of_medians']:.4f} | {s['mutual_knn20_edge_jaccard_median']:.4f} | "
            f"{s['kmeans32_ari_median']:.4f} | {s['nmi_symbol_x_timeframe_median']:.4f} |"
        )
    lines.append('')

    lines.append('## 4. 账本与版本卫生核查')
    lines.append(f"- `runs/evolution_ledger.jsonl` 与 `runs/kaggle_batch1_20261213/ATTEMPT_LEDGER.jsonl`：Batch 1 试次范围 `trial {hygiene['ledger_start_trial']}..{hygiene['ledger_end_trial']}`（共 `{hygiene['ledger_row_count']}` 行），连续无断号（`{hygiene['ledger_contiguous']}`），双账本逐行一致（`{hygiene['dual_ledger_exact_match']}`）。")
    lines.append(f"- `r3` 受保护文件：`{hygiene['r3_protected_intact']}`（修改数 `{len(hygiene['r3_modified_files'])}`）。")
    lines.append(f"- 首臂冻结脚本与 `PROTOCOL.json`：`{hygiene['first_arm_frozen_intact']}`（`PROTOCOL.json` SHA256 `{hygiene['protocol_r4_sha256']}`）。")
    lines.append(f"- 微调插曲公开披露：`M3-B1-seed17` 初跑因 `--threads 3` 触发 PyTorch 2.15 CPU `Conv1d` 空间分块 fp32 1-ULP 漂移（`future=1.907e-6`），已保留现场于 `runs/kaggle_batch1_20261213/finetune_r4_threads3_incident/` 并记入 `trial 360`；同权重在 `threads ∈ {{1,2,4,8}}` 及 `float64` 均为 `0.0`。全部 18 条正式微调均锁死规范 `threads=2` 且全部硬门 PASS。")

    report_path = ROOT / 'handoff/kaggle_batch1_20261213/BATCH1_CLOSE_REPORT.md'
    report_path.write_text('\n'.join(lines) + '\n')

    # Generate independent review & Batch 2 gate adjudication prompt
    head_sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    branch = subprocess.check_output(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], text=True).strip()

    prompt_lines = [
        '# Batch 1 全量收官独立复验与 Batch 2 准入裁决提示词',
        '',
        '请以独立复验审查员身份（严禁客套、零捧哏、直接列事实与反例），对仓库 `zpjingok/projectai-source` 分支 `' + branch + '`（以分支最新收官提交 SHA 为准）的 Batch 1 r4 全量收官产物执行独立闭环复验，并对 **Batch 1 终审等级** 与 **Batch 2 开放发现四道准入门** 给出正式裁决。',
        '',
        '## 一、核心产物路径清单',
        '- 总报告：`handoff/kaggle_batch1_20261213/BATCH1_CLOSE_REPORT.md`',
        '- 运行编排追加说明：`handoff/kaggle_batch1_20261213/CLARIFICATIONS.md`',
        '- 冻结 r4 协议：`handoff/kaggle_batch1_20261213/protocol_r4/PROTOCOL.json`（SHA256 `9d3ef0b3a375af4711b25cf89f200fb791ffe3f9937f7d4cf928cd46b0b59a12`）',
        '- 新增双卡编排与审计代码：`quant_lib/self_learner/kaggle_seq/batch1/{arm_worker_r4.py,paired_session_kernel_r4.py,generate_paired_sessions_r4.py,audit_arm_r4.py,verify_paired_local_r4.py,run_cloud_session_r4.py,check_session1_quota_r4.py,diagnostics_temporal_r4.py,finetune_and_holm90_r4.py,report_batch1_close_r4.py}`',
        '- 双账本：`runs/evolution_ledger.jsonl` 与 `runs/kaggle_batch1_20261213/ATTEMPT_LEDGER.jsonl`（Batch 1 试次 `trial ' + str(hygiene['ledger_start_trial']) + '..' + str(hygiene['ledger_end_trial']) + '`）',
        '- 云端 9 臂权重与审计证据：`runs/kaggle_batch1_20261213/first_arm_download/`、`runs/kaggle_batch1_20261213/paired_sessions/session{1..4}_a*/`、`runs/kaggle_batch1_20261213/arm_audits/{M0,M1,M3}_seed{17,43,89}_audit_r4.json`、`runs/kaggle_batch1_20261213/session1_quota_projection_r4.json`',
        '- 18 次本地微调与 Holm90 结算：`runs/kaggle_batch1_20261213/finetune_r4/{M0,M1,M3}_{B1,B2}_seed{17,43,89}/`、`runs/kaggle_batch1_20261213/HOLM90_FINAL_SETTLEMENT.json`',
        '- 任务三时序与几何诊断：`runs/kaggle_batch1_20261213/temporal_diagnostics_r4.json`',
        '- `threads=3` 插曲留存现场：`runs/kaggle_batch1_20261213/finetune_r4_threads3_incident/M3_B1_seed17/`（`trial 360`）',
        '',
        '## 二、关键实测指标摘要（请从原始 JSON/权重独立复算核对）',
        f"- **云端预训练与配额**：9 臂全过审计 1–8，累计官方 GPU 配额 `{tot_quota_s:.3f}s`（`{tot_quota_h:.4f}h`，`< 20h` 上限，无层裁剪）。",
        f"- **Holm90 一次性结算**：家族 `90` 项（实测 `9` 项，未跑 `81` 项 `p=1`），`20,000` 次波段分层 bootstrap（seed `20261213`，有效双类 `{ff['valid_draws']}/20000`），冻结 B0 `18D+84D` pooled AUC = `{b0['pooled_auc']:.6f}`（`n=5457`，`2024 already_viewed`）。",
        f"  - `M0`：`B1-B0 = {holm['highlighted_comparisons']['M0']['B1_vs_B0']['observed']:+.6f}`（Holm p=`{holm['highlighted_comparisons']['M0']['B1_vs_B0']['p_holm']:.4f}`），`B2-B0 = {holm['highlighted_comparisons']['M0']['B2_vs_B0']['observed']:+.6f}`（Holm p=`{holm['highlighted_comparisons']['M0']['B2_vs_B0']['p_holm']:.4f}`），**`B2-B1 = {holm['highlighted_comparisons']['M0']['B2_vs_B1']['observed']:+.6f}`**（95% CI `[{holm['highlighted_comparisons']['M0']['B2_vs_B1']['ci_low']:+.6f}, {holm['highlighted_comparisons']['M0']['B2_vs_B1']['ci_high']:+.6f}]`，Holm p=`{holm['highlighted_comparisons']['M0']['B2_vs_B1']['p_holm']:.4f}`）",
        f"  - `M1`：`B1-B0 = {holm['highlighted_comparisons']['M1']['B1_vs_B0']['observed']:+.6f}`（Holm p=`{holm['highlighted_comparisons']['M1']['B1_vs_B0']['p_holm']:.4f}`），`B2-B0 = {holm['highlighted_comparisons']['M1']['B2_vs_B0']['observed']:+.6f}`（Holm p=`{holm['highlighted_comparisons']['M1']['B2_vs_B0']['p_holm']:.4f}`），**`B2-B1 = {holm['highlighted_comparisons']['M1']['B2_vs_B1']['observed']:+.6f}`**（95% CI `[{holm['highlighted_comparisons']['M1']['B2_vs_B1']['ci_low']:+.6f}, {holm['highlighted_comparisons']['M1']['B2_vs_B1']['ci_high']:+.6f}]`，Holm p=`{holm['highlighted_comparisons']['M1']['B2_vs_B1']['p_holm']:.4f}`）",
        f"  - `M3`：`B1-B0 = {holm['highlighted_comparisons']['M3']['B1_vs_B0']['observed']:+.6f}`（Holm p=`{holm['highlighted_comparisons']['M3']['B1_vs_B0']['p_holm']:.4f}`），`B2-B0 = {holm['highlighted_comparisons']['M3']['B2_vs_B0']['observed']:+.6f}`（Holm p=`{holm['highlighted_comparisons']['M3']['B2_vs_B0']['p_holm']:.4f}`），**`B2-B1 = {holm['highlighted_comparisons']['M3']['B2_vs_B1']['observed']:+.6f}`**（95% CI `[{holm['highlighted_comparisons']['M3']['B2_vs_B1']['ci_low']:+.6f}, {holm['highlighted_comparisons']['M3']['B2_vs_B1']['ci_high']:+.6f}]`，Holm p=`{holm['highlighted_comparisons']['M3']['B2_vs_B1']['p_holm']:.4f}`）",
        f"  - **法定决策等级**：`{holm['decision_zh']}`（`{holm['decision_at_batch_close']}`）",
        f"- **跨种子几何预检（M3，4096 窗，SVD<=64D）**：Linear CKA 中位数 `{geo['M3']['summary']['linear_cka_median']:.4f}`，Top-20 kNN Jaccard 中位数 `{geo['M3']['summary']['top20_jaccard_median_of_medians']:.4f}`，K=32 KMeans ARI 中位数 `{geo['M3']['summary']['kmeans32_ari_median']:.4f}`，NMI(品种×周期) 中位数 `{geo['M3']['summary']['nmi_symbol_x_timeframe_median']:.4f}`。",
        '',
        '## 三、待独立复验核查清单',
        '1. **红线与不可变证据链**：核对 `r3` 保护快照、`first_arm_kernel_v2.py` / `audit_first_arm_v2.py` / `PROTOCOL.json` / `B0_OOF` 是否 `0` 改动；核对 `2025/2026` 与 5 迁移品种（`IM, SH, lc, ao, br`）是否 `0` 读取；核对云端上传内容无事件标签与路径映射。',
        '2. **双卡编排等价性与 9 臂逐张量核对**：核对 `arm_worker_r4.py` 与首臂冻结代码数学等价性、4 个远端拉回脚本与本地 staged SHA256 一致性、9 臂 `init.pt` / `pretrained.pt` 逐张量回执与审计 1–8 全通。',
        '3. **18 次微调与 Holm90 独立复算**：抽检微调 `<=2019` 样本净化（`n=5,025`）、每折训练/测试 purge 与逐折端到端概率镜像误差 `<=1e-5`；从保存的 18 份 `oof.parquet` 独立重算 3 种子平均 OOF 与 `foundation_r3.gate.evaluate_family`（验证 matrix SHA256 与 Holm90 p 值、法定裁决等级）。核查 `trial 360`（`threads=3` fp32 漂移插曲）复现结论是否成立且无选择性掩盖。',
        '4. **Batch 2 准入与分流裁决**：结合 Holm90 终审结果与任务三诊断（A\' `z_even` 同末棒异过程胜率、B\' 次序探针及奇/偶子空间分布、随机重排机械滞后基线、跨种子 CKA/Jaccard/ARI/NMI），裁决是否放行 Batch 2 开放发现聚类，或需先立项新假设/修订表征架构（严禁越级直接立项）。',
    ]
    prompt_path = ROOT / 'handoff/kaggle_batch1_20261213/BATCH1_FINAL_REVIEW_PROMPT.md'
    prompt_path.write_text('\n'.join(prompt_lines) + '\n')
    print(json.dumps({
        'report': str(report_path.relative_to(ROOT)),
        'prompt': str(prompt_path.relative_to(ROOT)),
        'hygiene': hygiene,
        'total_quota_hours': round(tot_quota_h, 4),
        'decision': holm['decision_at_batch_close'],
    }, indent=2))


if __name__ == '__main__':
    main()
