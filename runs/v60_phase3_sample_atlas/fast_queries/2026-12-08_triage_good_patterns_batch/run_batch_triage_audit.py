"""Batch `<= 2024-12-31` Dual-Track Fast-Query Audit of All Remaining Good Pattern Families
(plus `late_overextended_ma5_spoon_chase` negative pack) in `quant_lib/diagnostics/triage_samples_pool.json`.

Strict Compliance (`AGENTS.md` + `docs/AGENT_SAMPLE_EVOLUTION_SOP.md`):
- Reads ONLY frozen `pre2025_fast_cache.npz`, `scaler_2016_2024.json`, `centroids_2016_2024_pure.json`.
- Physically strips all post-entry outcome fields and truncates `triage_bars` strictly `<= window_end_idx`.
- Zero `OOT_2025` or `Vault_2026` consumption (`0` cartridges).
- Core 18D features remain frozen (`N_trials = 6` unchanged).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    load_pre2025_fast_cache,
    load_triage_pool_samples,
    render_fast_query_report_md,
    run_fast_seed_query,
)


def main() -> None:
    t0 = time.time()
    out_root = Path(__file__).resolve().parent
    out_root.mkdir(parents=True, exist_ok=True)

    cache = load_pre2025_fast_cache(
        REPO_ROOT / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz",
        scaler_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/scaler_2016_2024.json",
        pure_bank_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json",
    )
    pool_json = REPO_ROOT / "quant_lib/diagnostics/triage_samples_pool.json"
    ledger_path = REPO_ROOT / "runs/evolution_ledger.jsonl"
    raw_items = json.loads(pool_json.read_text(encoding="utf-8"))["items"]

    # Build clean deterministic ID lists for each positive morphology group
    orbit_other_ids = [
        it["id"]
        for it in raw_items
        if it.get("category") == "orbit_rail_arc_bg"
        and it.get("family") not in ("good_ma_smooth_arc_benchmark", "macro_rail_big_ma10_s_ma3x20")
    ] + ["TRG-0046", "TRG-0047", "TRG-0048", "TRG-0049"]

    tight_scurve_ids = [
        it["id"]
        for it in raw_items
        if it.get("category") == "scurve_entry"
        and it.get("issue_type") != "suspected_bug"
        and it.get("family")
        not in (
            "two_ma_scurve_goodk_cotrigger",
            "two_ma_scurve_20_35_fast_exit",
            "two_ma_scurve_10_20_fast_exit",
        )
    ]

    packs: list[dict[str, Any]] = [
        {
            "slug": "good_ma_smooth_arc_benchmark_4",
            "cn_label": "圆弧均线正向标杆",
            "role": "positive_entry",
            "families": ("good_ma_smooth_arc_benchmark",),
            "sample_ids": None,
        },
        {
            "slug": "macro_rail_big_ma10_s_4",
            "cn_label": "大均线细轨加十均线大S弯",
            "role": "positive_entry",
            "families": ("macro_rail_big_ma10_s_ma3x20",),
            "sample_ids": None,
        },
        {
            "slug": "tight_waist_and_standard_scurve_9",
            "cn_label": "紧腰黏合与二十三十五标准S弯",
            "role": "positive_entry",
            "families": None,
            "sample_ids": tight_scurve_ids,
        },
        {
            "slug": "two_ma_scurve_goodk_cotrigger_5",
            "cn_label": "双线S弯加好K共振触发",
            "role": "positive_entry",
            "families": (
                "two_ma_scurve_goodk_cotrigger",
                "two_ma_scurve_20_35_fast_exit",
                "two_ma_scurve_10_20_fast_exit",
            ),
            "sample_ids": None,
        },
        {
            "slug": "youth_orbit_rail_cascade_17",
            "cn_label": "年轻初生大河细轨与级联圆弧",
            "role": "positive_entry",
            "families": None,
            "sample_ids": orbit_other_ids,
        },
        {
            "slug": "fluent_k_laminar_wave_2",
            "cn_label": "K线层流顺畅推进波",
            "role": "positive_entry",
            "families": ("fluent_k_laminar_wave",),
            "sample_ids": None,
        },
        {
            "slug": "late_overextended_ma5_spoon_chase_4",
            "cn_label": "末期过热五均线勺子追高(负例收口)",
            "role": "negative_avoid",
            "families": ("late_overextended_ma5_spoon_chase",),
            "sample_ids": None,
        },
    ]

    summary_rows: list[dict[str, Any]] = []
    for pk in packs:
        loaded = load_triage_pool_samples(
            pool_json,
            repo_root=REPO_ROOT,
            families=pk["families"],
            sample_ids=pk["sample_ids"],
        )
        res = run_fast_seed_query(
            cache,
            loaded["records"],
            query_label=pk["cn_label"],
            role=pk["role"],
            skipped_samples=loaded["skipped"],
            ledger_path=ledger_path,
            k_nn=80,
        )
        sub_dir = out_root / pk["slug"]
        sub_dir.mkdir(parents=True, exist_ok=True)
        (sub_dir / "fast_query_result.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (sub_dir / "fast_query_report.md").write_text(
            render_fast_query_report_md(res), encoding="utf-8"
        )

        rr = res["regime_recognition"]
        tw = res["twin_recall_pre2025"]
        dom_all = tw["domestic_all15_15m_120m"]["trail3p"]
        dom_sw = tw["domestic_all15_60m_120m"]["trail3p"]
        dom_sh = tw["domestic_lowcost6_5m_10m"]["steplock"]
        mt4_tr = tw["mt4_xau_oil"]["trail3p"]

        top3_cn = " / ".join(
            f"{s['cn_name']}{s['z_shift']:+.2f}" for s in rr["top5_feature_shifts"][:3]
        )
        summary_rows.append(
            {
                "slug": pk["slug"],
                "cn_label": pk["cn_label"],
                "role": pk["role"],
                "n_aligned": res["sample_summary"]["n_aligned"],
                "n_unique": res["sample_summary"]["n_unique_symbol_day_events"],
                "cohesion": rr["cohesion_label"],
                "median_cosine": rr["median_cosine_to_family_centroid"],
                "nearest_proto": rr["nearest_pure_pre2025_prototype"],
                "top3_portrait_cn": top3_cn,
                "dom_all15_2t_r": dom_all["mean_2t_r"],
                "dom_swing_60_120_2t_r": dom_sw["mean_2t_r"],
                "dom_swing_win95_r": dom_sw["winsorized_95_net_2t_r"],
                "dom_swing_ex_top2_r": dom_sw["ex_top2_symbols_net_2t_r"],
                "dom_swing_fat3r_pct": round(dom_sw["p_mfe_ge_3r"] * 100.0, 1),
                "dom_short_5m10m_2t_r": dom_sh["mean_2t_r"],
                "mt4_2t_r": mt4_tr["mean_2t_r"],
                "verdict": res["verdict"],
                "verdict_reason": res["verdict_reason"],
                "report_rel_path": f"{pk['slug']}/fast_query_report.md",
            }
        )

    batch_doc = {
        "schema": "triage_good_patterns_batch_audit_v1",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 3),
        "history_end_date": "2024-12-31",
        "vault_cartridge_consumption": 0,
        "core_feature_dim": 18,
        "cumulative_trials": 6,
        "groups": summary_rows,
    }
    (out_root / "batch_summary_result.json").write_text(
        json.dumps(batch_doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines: list[str] = [
        "# 收件池（`triage_samples_pool.json`）其余正向好形态族（附勺子追高负例）2024 年前双轨批量体检总报告",
        "",
        f"> **生成时间**：`{batch_doc['generated_at']}`｜**总耗时**：`{batch_doc['elapsed_seconds']}s`｜"
        f"**历史截点**：`<= {batch_doc['history_end_date']}`｜**核心特征**：`{batch_doc['core_feature_dim']}` 维冻结｜"
        f"**2025/2026 弹匣消耗**：`{batch_doc['vault_cartridge_consumption']}`",
        "",
        "## 1. 七大形态组 18 维识别一致性与 Top-80 九年真实成交孪生对照总表",
        "| 形态族中文名 | 角色 | 对齐/独立 | 簇内一致性(余弦) | 最近纯原型 | 机器眼中 Top-3 几何特征画像 | 十五品种15~120m两跳 | 十五品种60+120m两跳(缩尾/去前二) | 低摩擦5/10m阶梯锁利 | 外盘金油两跳 | 综合裁定 |",
        "| :--- | :---: | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in summary_rows:
        role_cn = "正向入场" if r["role"] == "positive_entry" else "负向禁入"
        lines.append(
            f"| [{r['cn_label']}]({r['report_rel_path']}) | {role_cn} | `{r['n_aligned']}`/`{r['n_unique']}` | "
            f"`{r['cohesion']}` (`{r['median_cosine']:.2f}`) | `{r['nearest_proto']}` | {r['top3_portrait_cn']} | "
            f"`{r['dom_all15_2t_r']:+.4f}R` | **`{r['dom_swing_60_120_2t_r']:+.4f}R`** (`{r['dom_swing_win95_r']:+.1f}R` / `{r['dom_swing_ex_top2_r']:+.1f}R`) | "
            f"`{r['dom_short_5m10m_2t_r']:+.4f}R` | **`{r['mt4_2t_r']:+.4f}R`** | `{r['verdict']}` |"
        )

    lines.extend(
        [
            "",
            "## 2. 各族逐条机器裁定说明与独立报告索引",
        ]
    )
    for r in summary_rows:
        lines.append(
            f"- **[{r['cn_label']}]({r['report_rel_path']})**（`{r['n_aligned']}` 条，`60/120m` 肥尾率 `{r['dom_swing_fat3r_pct']}%`）：{r['verdict_reason']}"
        )

    lines.extend(
        [
            "",
            "## 3. 防窥探与试次账本声明",
            "- 全部统计严格锁定 `<= 2024-12-31` 只读离线缓存（国内十五标准品种次棒开盘真实主力合约 + 外盘金油次棒开盘），事后结局物理剥离，缩放器未重算，2025/2026 样本外弹匣消耗 `0`。",
            "- 核心广角特征维持 `18 / 24` 维冻结，`runs/evolution_ledger.jsonl` 累计试次维持 `N_trials = 6`。",
        ]
    )
    (out_root / "batch_summary_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[BATCH DONE] groups={len(summary_rows)} elapsed={batch_doc['elapsed_seconds']}s -> {out_root / 'batch_summary_report.md'}")


if __name__ == "__main__":
    main()
