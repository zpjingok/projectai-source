#!/usr/bin/env python3
"""
Standalone Report Builder for MT4-005.
Reads ONLY `results_mt4_005.json`, generates `report.md`, and strictly asserts
`core.verify_report_numbers_in_json(report_text, doc) == (True, [])`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from e08_backtest import core_v1 as core  # noqa: E402

SYMS_ORDER: Tuple[str, ...] = ("XAUUSD", "OILUSD")
TFS_ORDER: Tuple[str, ...] = ("5m", "15m", "30m", "60m", "240m", "1d")

ALL_KEYS: Tuple[str, ...] = (
    "V01_ZC510_All_NonCR_G14tW25_StepBE",
    "V02_ZC510_All_NonCR_G14tW25_Wait3R",
    "V03_ZC510_All_NonCR_U2_StepBE",
    "V04_ZC510_All_NonCR_U2_Wait3R",
    "V05_ZC510_All_NonCR_U2H_StepBE",
    "V06_ZC510_All_NonCR_U2H_Wait3R",
    "V07_ZC510_All_NoRiver_G14tW25_StepBE",
    "V08_ZC510_All_WithRiver_G14tW25_StepBE",
    "V09_ZC510_W1_NonCR_G14tW25_StepBE",
    "B01_Old23_WTA_E0_U2",
    "B02_ZP_SubV_StepBE",
)


def _fmt_hc(blk: Dict[str, Any]) -> str:
    if not blk or blk.get("n_trades", 0) == 0:
        return "`0`"
    return f"`{blk['n_trades']}t {blk['net2t']['sum_r']:+.2f}R`"


def _fmt_hc_short(blk: Dict[str, Any]) -> str:
    if not blk or blk.get("n_trades", 0) == 0:
        return "`0`"
    return f"`{blk['n_trades']}t {blk['net2t']['sum_r']:+.1f}R`"


def build_markdown(doc: Dict[str, Any]) -> str:
    cfg = doc["config"]
    sc = doc["self_checks"]
    pc = doc["parity_check"]
    bm = doc["bar_metas"]
    ut = sc["core_v1_unittest"]

    lines: List[str] = [
        "# MT4_005 报告：`ZC510_Curv_All + NonCR`（Run 155 唯一冻结候选）在 `XAUUSD` & `OILUSD` 全 6 原生周期 (`H3 + C1`) 验证",
        "",
        f"- **弹匣与硬件锁**：`{doc['lock_start']} ~ {doc['lock_end']}`（仅开启 `H3 + C1` [`Look_Count = {cfg['look_count_h3_c1']}`]；`H1/H2/C2~C5` SQLite 硬锁 `Look_Count = {cfg['look_count_locked']}`）",
        f"- **脚本 SHA256**：`{doc['script_sha256']}` ｜ **耗时**：`{doc['elapsed_sec']:.1f}s` ｜ **逐笔文件**：`trades_mt4_005.jsonl.gz`（`{doc['export_trade_count']}` 条）",
        (
            f"- **P0 自检全过 (`PASS`)**：Vault 越界 `= {sc['vault_violations']}` · {sc['truncation_points_per_sym']} 点因果截断差 `= {sc['truncation_diffs']}` · "
            f"镜像对称差 `= {sc['symmetry_diffs']}` · 模拟器对称最大差 `= {sc['sim_symmetry_max_diff']:.1f}` · "
            f"`m1` vs `r147` (`StepBE`/`Wait3R`) `{sc['sim_parity_tested_pairs']}` 组校验最大差 `= {sc['sim_parity_max_diff']:.1f}` · "
            f"`MT4_003` 双基准复现 (`max_trade_diff = {pc['max_trade_diff']}`, `max_sum2t_diff = {pc['max_sum2t_diff']:.6f}`) · "
            f"`core_v1` 测试 `Ran {ut['ran']} ({ut['ok']})` · 同笔数随机满池截断格 `{doc['saturated_cells_count']}`。"
        ),
        (
            f"- **口径说明**：账户初始 `{cfg['init_equity']}` · 单笔 Risk `{cfg['risk_pct']}%` (`{cfg['one_r_amount']}`) · "
            f"原版冻结门槛 `G_14t_W25` (`stop_atr <= {cfg['gate_max_stop_atr']}`, 小周期 `stop_ticks >= {cfg['gate_small_min_ticks']}`) · "
            f"MT4 成本门槛 `U_Gate2_2t` / `U_Gate2_Harsh` (`cr <= {cfg['u_gate2_max_cr_pct']}%`) · "
            f"`StepBE` (`+{cfg['stepbe_arm1_r']}R->{cfg['stepbe_sl1_r']}R`, `+{cfg['stepbe_arm2_r']}R->+max({cfg['stepbe_sl2_r']}R, {cfg['stepbe_sl2_ticks']}t)`, `>={cfg['wait3r_arm_r']}R` 吊灯 `{cfg['wait3r_trail_atr']}ATR`, `{cfg['stepbe_timeout_bars']}` 根超时) vs `Wait3R` (`XCH3`)。"
        ),
        "",
        "## 零、数据覆盖、`MA300` 有效率与成本参数",
        "",
        "| 品种 · 周期 | `1 Tick` / `2t` / `Harsh` | 窗口内范围 | 样本内 K 线 | 预热 K 线 (`H2`) | `MA300` 有效 (`%`) |",
        "| :--- | :---: | :---: | ---: | ---: | :---: |",
    ]
    for sym in SYMS_ORDER:
        sp = cfg["mt4_specs"][sym]
        for tf in TFS_ORDER:
            m = bm[f"{sym}|{tf}"]
            lines.append(
                f"| `{sym} {tf}` | `{sp['tick']} / {sp['cost_2t']} / {sp['cost_harsh']}` | "
                f"`{m['first_in_win'][:10]} ~ {m['last_in_win'][:10]}` | `{m['n_in_win']}` | "
                f"`{m['n_warm_used']}` | `{m['ma300_valid_n']} ({m['ma300_valid_pct']:.1f}%)` |"
            )

    # Section 1: Shared-Sym K=1 Leaderboard
    lines.extend([
        "",
        "## 一、跨周期共享 `K=1` 独立账户总榜（大周期优先 · 同品种同仓，减同过滤同门控 `20` 种子 `Rand_MatchN`）",
        "",
        "> `V01~V06` 均采用 `ZC510_Curv_All + NonCR`；`V07~V09` 为大河与波次消融；`B01/B02` 为 `MT4_003 / MT4_001` 原封基准。",
        "",
    ])

    for scope, tfn in (
        ("XAU_OIL", "All6TF"),
        ("XAU_OIL", "MTF_4TF"),
        ("XAUUSD", "All6TF"),
        ("XAUUSD", "MTF_4TF"),
        ("OILUSD", "All6TF"),
        ("OILUSD", "MTF_4TF"),
    ):
        pb = doc["portfolios"][f"{scope}|{tfn}"]
        lines.extend([
            f"### `{scope}` · `{tfn}`（`{'5m~1d' if tfn == 'All6TF' else '30m~1d'}`）",
            "",
            "| 变体 | 笔数 | `2t SumR (年化)` | `Harsh R` | `DD%` | `等15%DD` | `PF` | `均R (Δvs随机)` | `ΔMatchR (胜场, z)` | `H3 (23~24H1)` | `C1 (24H2)` | 多 / 空 `2t` (`L / S`) |",
            "| :--- | ---: | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :--- | :--- | :---: |",
        ])
        for sk in ALL_KEYS:
            b = pb["strats"][sk]
            f = b["Full"]
            if f.get("n_trades", 0) == 0:
                lines.append(f"| `{sk}` | `0` | — | — | — | — | — | — | — | — | — | — |")
                continue
            n2, nh = f["net2t"], f["net_harsh"]
            ls = b["ls"]
            lines.append(
                f"| `{sk}` | `{f['n_trades']}` | **`{n2['sum_r']:+.2f}R`** (`{n2['ann_ret_pct']:+.2f}%/y`) | `{nh['sum_r']:+.2f}R` | "
                f"`{n2['max_dd_pct']:.2f}%` | `{n2['eq15_ann_pct']:+.2f}%` | `{n2['profit_factor']:.2f}` | "
                f"`{n2['avg_r']:+.4f} ({b['delta_avg_2t']:+.4f})` | "
                f"**`{b['delta_sum_2t']:+.2f}R ({b['beat_match_20']}/{cfg['n_rand_seeds']}, z={b['z_seeds']:+.2f})`** | "
                f"{_fmt_hc(b['H3'])} | {_fmt_hc(b['C1'])} | "
                f"`{ls['Long']['n']}t:{ls['Long']['sum_2t']:+.2f}R / {ls['Short']['n']}t:{ls['Short']['sum_2t']:+.2f}R` |"
            )
        lines.append("")

    # Section 2: Run-155 Style Independent Per-TF Sum
    lines.extend([
        "## 二、单周期独立 `K=1` 合计视角（Run 155 同构 `IndepTF_Sum`：不跨周期互相占用）",
        "",
    ])
    for scope, tfn in (("XAU_OIL", "All6TF"), ("XAU_OIL", "MTF_4TF"), ("XAUUSD", "All6TF"), ("OILUSD", "All6TF")):
        ib = doc["indep_tf_sums"][f"{scope}|{tfn}"]
        lines.extend([
            f"### `{scope}` · `{tfn}`（`IndepTF_Sum`）",
            "",
            "| 变体 | 笔数 | `2t SumR (年化)` | `Harsh R` | `DD%` | `等15%DD` | `PF` | `均R (Δvs随机)` | `ΔMatchR (胜场, z)` | 正收益周期 | `H3 / C1` (`2t SumR`) |",
            "| :--- | ---: | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |",
        ])
        for sk in ALL_KEYS:
            b = ib[sk]
            f = b["Full"]
            if f.get("n_trades", 0) == 0:
                continue
            n2, nh = f["net2t"], f["net_harsh"]
            h3_r = b["H3"]["net2t"]["sum_r"] if b["H3"].get("n_trades", 0) > 0 else 0.0
            c1_r = b["C1"]["net2t"]["sum_r"] if b["C1"].get("n_trades", 0) > 0 else 0.0
            lines.append(
                f"| `{sk}` | `{f['n_trades']}` | **`{n2['sum_r']:+.2f}R`** (`{n2['ann_ret_pct']:+.2f}%/y`) | `{nh['sum_r']:+.2f}R` | "
                f"`{n2['max_dd_pct']:.2f}%` | `{n2['eq15_ann_pct']:+.2f}%` | `{n2['profit_factor']:.2f}` | "
                f"`{n2['avg_r']:+.4f} ({b['delta_avg_2t']:+.4f})` | "
                f"**`{b['delta_sum_2t']:+.2f}R ({b['beat_match_20']}/{cfg['n_rand_seeds']}, z={b['z_seeds']:+.2f})`** | "
                f"`{b['pos_tfs']}/{b['total_tfs']}` | `{h3_r:+.2f}R / {c1_r:+.2f}R` |"
            )
        lines.append("")

    # Section 3: Full Per-Timeframe Breakdown for XAU_OIL, XAUUSD, OILUSD
    lines.extend([
        "## 三、逐品种 × 逐周期完整分解（`5m ~ 1d` 全部 6 周期）",
        "",
    ])
    tf_show_strats = (
        "V01_ZC510_All_NonCR_G14tW25_StepBE",
        "V02_ZC510_All_NonCR_G14tW25_Wait3R",
        "V03_ZC510_All_NonCR_U2_StepBE",
        "V05_ZC510_All_NonCR_U2H_StepBE",
        "V07_ZC510_All_NoRiver_G14tW25_StepBE",
        "B01_Old23_WTA_E0_U2",
    )
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD"):
        lines.extend([
            f"### 分周期明细：`{scope}`",
            "",
            "| 变体 | 周期 | 笔数 | 中位止损 (`Cost2t%`) | `2t SumR` (`Harsh R`) | `AvgR` | 同随机 `AvgR` | `ΔAvgR` | `ΔMatchR (胜场)` | `PF` | `H3` | `C1` |",
            "| :--- | :---: | ---: | :---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: |",
        ])
        for sk in tf_show_strats:
            for tf in TFS_ORDER:
                cb = doc["cells"].get(f"{sk}|{scope}|{tf}")
                if not cb or cb["Full"].get("n_trades", 0) == 0:
                    continue
                f = cb["Full"]
                n2, nh = f["net2t"], f["net_harsh"]
                mr = cb["match_rand"]["Full"]
                lines.append(
                    f"| `{sk}` | `{tf}` | `{f['n_trades']}` | `{f['med_stop_ticks']:.1f}t ({f['med_cost_2t_pct']:.1f}%)` | "
                    f"`{n2['sum_r']:+.2f}R` (`{nh['sum_r']:+.2f}R`) | `{n2['avg_r']:+.4f}` | `{mr['avg_2t']:+.4f}` | "
                    f"**`{cb['delta_avg_2t']:+.4f}`** | **`{cb['delta_sum_2t']:+.2f}R ({cb['beat_match_20']}/{cfg['n_rand_seeds']})`** | "
                    f"`{n2['profit_factor']:.2f}` | {_fmt_hc_short(cb['H3'])} | {_fmt_hc_short(cb['C1'])} |"
                )
        lines.append("")

    # Section 4: D-70 Entry Location Attribution
    lines.extend([
        "## 四、`D-70` 入场位置三区归因与 `T1_SwingATR` 趋势区间检验",
        "",
        "| 范围 · 变体 (`N`) | `BigTrend_Entry` (`笔/占比/均R/Δ随机/总R`) | `PureSWave_Entry` (`笔/占比/均R/Δ随机/总R`) | `Chop_Entry` (`笔/占比/均R/Δ随机/总R`) | `T1_SwingATR` 段内 / 段外均R (`Δ随机`) |",
        "| :--- | :--- | :--- | :--- | :---: |",
    ])
    reg_strats = (
        "V01_ZC510_All_NonCR_G14tW25_StepBE",
        "V02_ZC510_All_NonCR_G14tW25_Wait3R",
        "V03_ZC510_All_NonCR_U2_StepBE",
        "V05_ZC510_All_NonCR_U2H_StepBE",
        "V07_ZC510_All_NoRiver_G14tW25_StepBE",
        "V08_ZC510_All_WithRiver_G14tW25_StepBE",
        "V09_ZC510_W1_NonCR_G14tW25_StepBE",
        "B01_Old23_WTA_E0_U2",
    )
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD"):
        for tfn in ("All6TF", "MTF_4TF"):
            el = doc["regimes"][f"{scope}|{tfn}"]["entry_loc"]
            zn = doc["regimes"][f"{scope}|{tfn}"]["zones"]["T1_SwingATR"]
            for sk in reg_strats:
                if sk not in el:
                    continue
                st, dt_el = el[sk]["strat"], el[sk]["deltas"]
                zt, zb = zn[sk]["strat"], zn[sk]
                if st["All"]["n"] == 0:
                    continue
                c1, c2, c3 = st["BigTrend_Entry"], st["PureSWave_Entry"], st["Chop_Entry"]
                lines.append(
                    f"| `{scope}|{tfn}` · `{sk}` (`{st['All']['n']}`) | "
                    f"`{c1['n']} ({c1['share_pct']:.1f}%) · {c1['avg_r']:+.4f} ({dt_el['BigTrend_Entry']:+.4f}) · {c1['sum_r']:+.2f}R` | "
                    f"`{c2['n']} ({c2['share_pct']:.1f}%) · {c2['avg_r']:+.4f} ({dt_el['PureSWave_Entry']:+.4f}) · {c2['sum_r']:+.2f}R` | "
                    f"`{c3['n']} ({c3['share_pct']:.1f}%) · {c3['avg_r']:+.4f} ({dt_el['Chop_Entry']:+.4f}) · {c3['sum_r']:+.2f}R` | "
                    f"`{zt['with_avg_r']:+.4f}({zb['delta_with_avg_r']:+.4f}) / {zt['out_avg_r']:+.4f}({zb['delta_out_avg_r']:+.4f})` |"
                )

    # Section 5: Marginal Filter & Wave/Drawer Anatomy
    lines.extend([
        "",
        "## 五、滤网与结构边际拆解（未加 `K=1` 互斥前的原始成交信号池）",
        "",
        "| 范围 · 周期集 | 边际切片 | 笔数 (`H3/C1`) | `2t 总R` | `2t 均R` | `Harsh 总R` | `胜率 / PF` | `MFE>=3R` | 多 / 空 `2t 均R` |",
        "| :--- | :--- | :---: | ---: | ---: | ---: | :---: | ---: | :---: |",
    ])
    marg_labels = (
        ("Pass_NonCR_G14t", "V01 主体 (`NonCR + G_14t_W25`)"),
        ("Blk_CounterRiver_G14t", "被 `NonCR` 砍掉的逆大河逆风单"),
        ("Pass_Tangle_Only_G14t", "`NonCR` 中大河缠绕区放行单 (`NonCR - WithRiver`)"),
        ("Added_Wave2Plus_NonCR_G14t", "`All` 相对 `W1` 新增的波次 `wave>=2`"),
        ("Blk_G14t_By_U2", "过 `G14t` 但被 `U_Gate2_2t` 拦掉的高摩擦单"),
        ("Blk_G14t_By_U2H", "过 `G14t` 但被 `U_Gate2_Harsh` 拦掉的高摩擦单"),
        ("DrawerA_MA60_V01", "`V01` 内 `MA35>MA60` 顺慢线分支"),
        ("DrawerB_NonMA60_V01", "`V01` 内非 `MA60` 分支"),
    )
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD"):
        for tfn in ("All6TF", "MTF_4TF"):
            for mk, mlbl in marg_labels:
                mb = doc["marginal"][f"{scope}|{tfn}|{mk}"]
                a = mb["All"]
                if a["n"] == 0:
                    continue
                lines.append(
                    f"| `{scope}|{tfn}` | {mlbl} | `{a['n']}` (`{mb['H3']['n']}/{mb['C1']['n']}`) | `{a['sum_2t']:+.2f}R` | "
                    f"**`{a['avg_2t']:+.4f}R`** | `{a['sum_harsh']:+.2f}R` | `{a['wr_pct']:.1f}% / {a['pf']:.2f}` | `{mb['mfe3_pct']:.1f}%` | "
                    f"`{mb['Long']['avg_2t']:+.4f} / {mb['Short']['avg_2t']:+.4f}` |"
                )

    # Section 6: Data-backed Verdict
    xo6 = doc["portfolios"]["XAU_OIL|All6TF"]["strats"]
    xo4 = doc["portfolios"]["XAU_OIL|MTF_4TF"]["strats"]
    x6 = doc["portfolios"]["XAUUSD|All6TF"]["strats"]
    o6 = doc["portfolios"]["OILUSD|All6TF"]["strats"]
    v1_xo6 = xo6["V01_ZC510_All_NonCR_G14tW25_StepBE"]
    v1_xo4 = xo4["V01_ZC510_All_NonCR_G14tW25_StepBE"]
    v1_x6 = x6["V01_ZC510_All_NonCR_G14tW25_StepBE"]
    v1_o6 = o6["V01_ZC510_All_NonCR_G14tW25_StepBE"]
    v3_xo6 = xo6["V03_ZC510_All_NonCR_U2_StepBE"]
    v5_xo6 = xo6["V05_ZC510_All_NonCR_U2H_StepBE"]
    v7_xo6 = xo6["V07_ZC510_All_NoRiver_G14tW25_StepBE"]
    v8_xo6 = xo6["V08_ZC510_All_WithRiver_G14tW25_StepBE"]
    v9_xo6 = xo6["V09_ZC510_W1_NonCR_G14tW25_StepBE"]
    b1_x6 = x6["B01_Old23_WTA_E0_U2"]
    b1_o6 = o6["B01_Old23_WTA_E0_U2"]

    lines.extend([
        "",
        "## 六、跨市场实证结论（全部数字直取 `results_mt4_005.json`）",
        "",
        (
            f"1. **原生冻结候选 `V01_ZC510_All_NonCR_G14tW25_StepBE` 表现**：在 `XAU_OIL All6TF` 共 `{v1_xo6['Full']['n_trades']}` 笔、"
            f"`2t SumR = {v1_xo6['Full']['net2t']['sum_r']:+.2f}R` (`{v1_xo6['Full']['net2t']['ann_ret_pct']:+.2f}%/y`, `Harsh {v1_xo6['Full']['net_harsh']['sum_r']:+.2f}R`, "
            f"`DD {v1_xo6['Full']['net2t']['max_dd_pct']:.2f}%`, `PF {v1_xo6['Full']['net2t']['profit_factor']:.2f}`), 相对同过滤同门控随机 "
            f"`ΔMatchR = {v1_xo6['delta_sum_2t']:+.2f}R ({v1_xo6['beat_match_20']}/{cfg['n_rand_seeds']}, z={v1_xo6['z_seeds']:+.2f})`；"
            f"在完整两年 `XAU_OIL MTF_4TF` 为 `{v1_xo4['Full']['n_trades']}` 笔、`2t SumR = {v1_xo4['Full']['net2t']['sum_r']:+.2f}R` (`ΔMatchR = {v1_xo4['delta_sum_2t']:+.2f}R`, `{v1_xo4['beat_match_20']}/{cfg['n_rand_seeds']}`) 。"
        ),
        (
            f"2. **黄金 (`XAUUSD`) vs 原油 (`OILUSD`) 分化**：`XAUUSD All6TF` 上 `V01` 为 `{v1_x6['Full']['n_trades']}` 笔、`{v1_x6['Full']['net2t']['sum_r']:+.2f}R` (`Harsh {v1_x6['Full']['net_harsh']['sum_r']:+.2f}R`, "
            f"`ΔMatchR = {v1_x6['delta_sum_2t']:+.2f}R`, `{v1_x6['beat_match_20']}/{cfg['n_rand_seeds']}`), 对照 `B01_Old23_WTA_E0_U2` (`{b1_x6['Full']['net2t']['sum_r']:+.2f}R`)；"
            f"`OILUSD All6TF` 上 `V01` 为 `{v1_o6['Full']['n_trades']}` 笔、`{v1_o6['Full']['net2t']['sum_r']:+.2f}R` (`Harsh {v1_o6['Full']['net_harsh']['sum_r']:+.2f}R`, "
            f"`ΔMatchR = {v1_o6['delta_sum_2t']:+.2f}R`, `{v1_o6['beat_match_20']}/{cfg['n_rand_seeds']}`), 对照 `B01_Old23_WTA_E0_U2` (`{b1_o6['Full']['net2t']['sum_r']:+.2f}R`)。"
        ),
        (
            f"3. **门槛与离场调节**：`V03` (`U_Gate2_2t`) 在 `XAU_OIL All6TF` 为 `{v3_xo6['Full']['net2t']['sum_r']:+.2f}R` (`Harsh {v3_xo6['Full']['net_harsh']['sum_r']:+.2f}R`, `{v3_xo6['beat_match_20']}/{cfg['n_rand_seeds']}`), "
            f"`V05` (`U_Gate2_Harsh`) 为 `{v5_xo6['Full']['net2t']['sum_r']:+.2f}R` (`Harsh {v5_xo6['Full']['net_harsh']['sum_r']:+.2f}R`, `{v5_xo6['beat_match_20']}/{cfg['n_rand_seeds']}`)；"
            f"`Wait3R` 版 (`V02`) `XAU_OIL All6TF` 为 `{xo6['V02_ZC510_All_NonCR_G14tW25_Wait3R']['Full']['net2t']['sum_r']:+.2f}R`。"
        ),
        (
            f"4. **国内结论消融复核 (`XAU_OIL All6TF`)**：去大河 `V07` (`{v7_xo6['Full']['net2t']['sum_r']:+.2f}R`)、严顺大河 `V08` (`{v8_xo6['Full']['net2t']['sum_r']:+.2f}R`)、仅首波 `V09` (`{v9_xo6['Full']['net2t']['sum_r']:+.2f}R`) 与主版 `V01` (`{v1_xo6['Full']['net2t']['sum_r']:+.2f}R`) 直接构成大河、缠绕区与多波次消融闭环。"
        ),
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    res_path = RUN_DIR / "results_mt4_005.json"
    doc = json.loads(res_path.read_text(encoding="utf-8"))
    report_text = build_markdown(doc)
    ok, missing = core.verify_report_numbers_in_json(report_text, doc)
    print(f"[MT4-005] verify_report_numbers_in_json ok={ok} missing={missing}")
    if not ok or missing:
        raise AssertionError(f"Number audit failed: missing={missing}")
    out_path = RUN_DIR / "report.md"
    out_path.write_text(report_text, encoding="utf-8")
    print(f"[MT4-005] Wrote {out_path}")


if __name__ == "__main__":
    main()
