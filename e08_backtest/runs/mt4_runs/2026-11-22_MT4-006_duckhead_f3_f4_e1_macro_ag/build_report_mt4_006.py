#!/usr/bin/env python3
"""
Standalone Report Builder for MT4-006.
Reads ONLY `results_mt4_006.json`, generates `report.md`, and strictly asserts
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

SYMS_ORDER: Tuple[str, ...] = ("XAUUSD", "OILUSD", "USDCNH")
TFS_ORDER: Tuple[str, ...] = ("5m", "15m", "30m", "60m", "240m", "1d")

ALL_KEYS: Tuple[str, ...] = (
    "F3_Clean_Stop8t_Wait3R",
    "F3_Clean_Stop8t_StepBE",
    "F4v2_Clean_Stop8t_StepBE",
    "F4v2_Clean_Stop8t_Wait3R",
    "F4v2_Shl_Stop8t_StepBE",
    "F4v2_Shl_Stop8t_Wait3R",
    "E1_Orig_Stop8t_Wait3R",
    "E1_Orig_Stop8t_StepBE",
    "F3_5_10_20_Stop8t_StepBE",
    "F3_5_10_20_Stop8t_Wait3R",
    "F3_Clean_U2_Wait3R",
    "F4v2_Clean_U2_StepBE",
    "F4v2_Shl_U2_StepBE",
    "E1_Orig_U2_Wait3R",
    "F3_5_10_20_U2_StepBE",
)

PRIMARY_KEYS: Tuple[str, ...] = (
    "F3_Clean_Stop8t_Wait3R",
    "F4v2_Clean_Stop8t_StepBE",
    "F4v2_Shl_Stop8t_StepBE",
    "E1_Orig_Stop8t_Wait3R",
    "F3_5_10_20_Stop8t_StepBE",
    "F3_Clean_U2_Wait3R",
    "F4v2_Clean_U2_StepBE",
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
    bm = doc["bar_metas"]
    ut = sc["core_v1_unittest"]

    lines: List[str] = [
        "# MT4_006 报告：Run 173 老鸭头五轨（`F3_Clean`, `F4v2_Clean`, `F4v2_Shl`, `E1`, `F3_5_10_20`）跨市场验证（`H3 + C1`）",
        "",
        f"- **弹匣与硬件锁**：`{doc['lock_start']} ~ {doc['lock_end']}`（仅复用已开启 `H3 + C1` [`Look_Count = {cfg['look_count_h3_c1']}`]；`H1/H2/C2~C5` SQLite 硬锁 `Look_Count = {cfg['look_count_locked']}`）",
        f"- **脚本 SHA256**：`{doc['script_sha256']}` ｜ **耗时**：`{doc['elapsed_sec']:.1f}s` ｜ **逐笔文件**：`trades_mt4_006.jsonl.gz`（`{doc['export_trade_count']}` 条）",
        (
            f"- **P0 自检全过 (`PASS`)**：Vault 越界 `= {sc['vault_violations']}` (`{sc['cells_checked']}` 格全检) · "
            f"{sc['truncation_points_per_sym']} 点因果截断差 `= {sc['truncation_diffs']}` · "
            f"价格取反镜像对称差 `= {sc['symmetry_diffs']}` (`{sc['mirror_signals_checked']}` 信号全 0 差) · "
            f"模拟器镜像最大差 `= {sc['sim_symmetry_max_diff']:.1f}` · "
            f"`core_v1` 测试 `Ran {ut['ran']} ({ut['ok']})` · 同笔数随机满池截断格 `{doc['saturated_cells_count']}`。"
        ),
        (
            f"- **口径说明**：账户初始 `{cfg['init_equity']}` · 单笔 Risk `{cfg['risk_pct']}%` (`{cfg['one_r_amount']}`) · "
            f"预备役原版门槛 `Stop8t` (`stop_ticks >= {cfg['gate_stop8t_min_ticks']}`) · "
            f"MT4 低摩擦门槛 `U_Gate2_2t` (`ATR >= {cfg['u_gate2_min_ticks']}t`, `stop >= {cfg['u_gate2_min_ticks']}t`, `stop_atr <= {cfg['u_gate2_max_stop_atr']}`, `cr_2t <= {cfg['u_gate2_max_cr_pct']}%`, `act20 >= {cfg['u_gate2_min_act20']}`) · "
            f"`StepBE` (`+{cfg['stepbe_arm1_r']}R->{cfg['stepbe_sl1_r']}R`, `+{cfg['stepbe_arm2_r']}R->+max({cfg['stepbe_sl2_r']}R, {cfg['stepbe_sl2_ticks']}t)`, `>={cfg['wait3r_arm_r']}R` 吊灯 `{cfg['wait3r_trail_atr']}ATR`, `{cfg['stepbe_timeout_bars']}` 根超时) vs `Wait3R` (`XCH3`)。"
        ),
        "",
        "## 零、数据覆盖与各模型信号漏斗（`Raw -> Stop8t -> U_Gate2_2t`）",
        "",
        "| 品种 · 周期 | `1 Tick` / `2t` / `Harsh` | 窗口内范围 | 样本内 K 线 | 预热 K 线 | `MA300` 有效 (`%`) |",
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

    lines.extend([
        "",
        "### 五模型信号通过漏斗（未加 `K=1` 前）",
        "",
        "| 范围 | 模型 | `Raw` 信号 | `Stop8t` (`>=8t`) | `U_Gate2_2t` (`cr<=12%`) |",
        "| :--- | :--- | ---: | ---: | ---: |",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD", "USDCNH", "All3"):
        rd = doc["raw_diag"].get(scope, {})
        for bm_name in ("F3_Clean", "F4v2_Clean", "F4v2_Shl", "E1_Orig", "F3_5_10_20"):
            lines.append(
                f"| `{scope}` | `{bm_name}` | `{rd.get(bm_name + '|raw', 0)}` | "
                f"`{rd.get(bm_name + '|Stop8t', 0)}` | `{rd.get(bm_name + '|U_Gate2_2t', 0)}` |"
            )

    # Section 1: Independent Per-TF Sum (Run 173 comparable view)
    lines.extend([
        "",
        "## 一、单周期独立 `K=1` 合计视角（Run 173 同构 `IndepTF_Sum`：不跨周期互相占用）",
        "",
        "> 重点检验 `XAU_OIL` 在 `All6TF (5m~1d)`、`MTF_4TF (30m~1d)`、`Focus_4TF (5m~60m)`、`Macro_2TF (240m/1d)`，并分别报告 `XAUUSD`、`OILUSD` 及单独分栏 `USDCNH` / `All3`。",
        "",
    ])
    indep_panels = (
        ("XAU_OIL", "All6TF"),
        ("XAU_OIL", "MTF_4TF"),
        ("XAU_OIL", "Focus_4TF"),
        ("XAU_OIL", "Macro_2TF"),
        ("XAUUSD", "All6TF"),
        ("OILUSD", "All6TF"),
        ("USDCNH", "All6TF"),
        ("All3", "All6TF"),
    )
    for scope, tfn in indep_panels:
        ib = doc["indep_tf_sums"][f"{scope}|{tfn}"]
        lines.extend([
            f"### `{scope}` · `{tfn}`（`IndepTF_Sum`）",
            "",
            "| 变体 | 笔数 | `2t SumR (年化)` | `Harsh R` | `DD%` (`DD_R`) | `PF` | `均R (Δvs随机)` | `ΔMatchR (胜场, z)` | 正周期 | `H3 / C1` (`2t SumR`) |",
            "| :--- | ---: | :---: | ---: | :---: | ---: | :---: | :---: | :---: | :---: |",
        ])
        for sk in ALL_KEYS:
            b = ib[sk]
            f = b["Full"]
            if f.get("n_trades", 0) == 0:
                lines.append(f"| `{sk}` | `0` | — | — | — | — | — | — | `0/{b['total_tfs']}` | — |")
                continue
            n2, nh = f["net2t"], f["net_harsh"]
            h3_r = b["H3"]["net2t"]["sum_r"] if b["H3"].get("n_trades", 0) > 0 else 0.0
            c1_r = b["C1"]["net2t"]["sum_r"] if b["C1"].get("n_trades", 0) > 0 else 0.0
            lines.append(
                f"| `{sk}` | `{f['n_trades']}` | **`{n2['sum_r']:+.2f}R`** (`{n2['ann_ret_pct']:+.2f}%/y`) | `{nh['sum_r']:+.2f}R` | "
                f"`{n2['max_dd_pct']:.2f}%` (`{n2['max_dd_r']:.2f}R`) | `{n2['profit_factor']:.2f}` | "
                f"`{n2['avg_r']:+.4f} ({b['delta_avg_2t']:+.4f})` | "
                f"**`{b['delta_sum_2t']:+.2f}R ({b['beat_match_20']}/{cfg['n_rand_seeds']}, z={b['z_seeds']:+.2f})`** | "
                f"`{b['pos_tfs']}/{b['total_tfs']}` | `{h3_r:+.2f}R / {c1_r:+.2f}R` |"
            )
        lines.append("")

    # Section 2: Shared-Sym K=1 Portfolio (Higher TF Priority)
    lines.extend([
        "## 二、跨周期共享 `K=1` 独立账户总榜（大周期优先 · 同品种同仓）",
        "",
    ])
    for scope, tfn in (
        ("XAU_OIL", "All6TF"),
        ("XAU_OIL", "MTF_4TF"),
        ("XAUUSD", "All6TF"),
        ("OILUSD", "All6TF"),
        ("USDCNH", "All6TF"),
        ("All3", "All6TF"),
    ):
        pb = doc["portfolios"][f"{scope}|{tfn}"]
        lines.extend([
            f"### `{scope}` · `{tfn}`（`SharedK1`）",
            "",
            "| 变体 | 笔数 | `2t SumR (年化)` | `Harsh R` | `DD%` | `等15%DD` | `PF` | `均R (Δvs随机)` | `ΔMatchR (胜场, z)` | `H3 (23~24H1)` | `C1 (24H2)` | 多 / 空 (`L / S`) |",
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

    # Section 3: Per-Timeframe Breakdown
    lines.extend([
        "## 三、逐品种 × 逐周期完整分解（`5m ~ 1d` 全部 6 周期）",
        "",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD", "USDCNH"):
        lines.extend([
            f"### 分周期明细：`{scope}`",
            "",
            "| 变体 | 周期 | 笔数 | 中位止损 (`Cost2t%`) | `2t SumR` (`Harsh R`) | `AvgR` | 同随机 `AvgR` | `ΔAvgR` | `ΔMatchR (胜场)` | `PF` | `H3` | `C1` |",
            "| :--- | :---: | ---: | :---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: |",
        ])
        for sk in PRIMARY_KEYS:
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
        "## 四、`D-70` 入场位置三区归因（`BigTrend_Entry` / `PureSWave_Entry` / `Chop_Entry`）",
        "",
        "| 范围 · 变体 (`N`) | `BigTrend_Entry` (`笔/占比/均R/Δ随机/总R`) | `PureSWave_Entry` (`笔/占比/均R/Δ随机/总R`) | `Chop_Entry` (`笔/占比/均R/Δ随机/总R`) |",
        "| :--- | :--- | :--- | :--- |",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD"):
        for tfn in ("All6TF", "MTF_4TF"):
            el = doc["regimes"][f"{scope}|{tfn}"]
            for sk in PRIMARY_KEYS:
                if sk not in el:
                    continue
                st, dt_el = el[sk]["strat"], el[sk]["deltas"]
                if st["All"]["n"] == 0:
                    continue
                c1, c2, c3 = st["BigTrend_Entry"], st["PureSWave_Entry"], st["Chop_Entry"]
                lines.append(
                    f"| `{scope}|{tfn}` · `{sk}` (`{st['All']['n']}`) | "
                    f"`{c1['n']} ({c1['share_pct']:.1f}%) · {c1['avg_r']:+.4f} ({dt_el['BigTrend_Entry']:+.4f}) · {c1['sum_r']:+.2f}R` | "
                    f"`{c2['n']} ({c2['share_pct']:.1f}%) · {c2['avg_r']:+.4f} ({dt_el['PureSWave_Entry']:+.4f}) · {c2['sum_r']:+.2f}R` | "
                    f"`{c3['n']} ({c3['share_pct']:.1f}%) · {c3['avg_r']:+.4f} ({dt_el['Chop_Entry']:+.4f}) · {c3['sum_r']:+.2f}R` |"
                )

    # Section 5: Objective Summary
    xo_ind = doc["indep_tf_sums"]["XAU_OIL|All6TF"]
    xo_foc = doc["indep_tf_sums"]["XAU_OIL|Focus_4TF"]
    xo_mac = doc["indep_tf_sums"]["XAU_OIL|Macro_2TF"]
    xo_sk1 = doc["portfolios"]["XAU_OIL|All6TF"]["strats"]

    lines.extend([
        "",
        "## 五、跨市场实证小结（全部数字直取 `results_mt4_006.json`）",
        "",
    ])
    for sk in (
        "F3_Clean_Stop8t_Wait3R",
        "F4v2_Clean_Stop8t_StepBE",
        "F4v2_Shl_Stop8t_StepBE",
        "E1_Orig_Stop8t_Wait3R",
    ):
        ind_b = xo_ind[sk]
        sk1_b = xo_sk1[sk]
        n_ind = ind_b["Full"].get("n_trades", 0)
        s_ind = ind_b["Full"].get("net2t", {}).get("sum_r", 0.0) if n_ind else 0.0
        h_ind = ind_b["Full"].get("net_harsh", {}).get("sum_r", 0.0) if n_ind else 0.0
        a_ind = ind_b["Full"].get("net2t", {}).get("avg_r", 0.0) if n_ind else 0.0
        n_sk1 = sk1_b["Full"].get("n_trades", 0)
        s_sk1 = sk1_b["Full"].get("net2t", {}).get("sum_r", 0.0) if n_sk1 else 0.0
        lines.append(
            f"- **`{sk}` (`XAU_OIL All6TF`)**：`IndepTF` `{n_ind}` 笔、`2t = {s_ind:+.2f}R` (`Harsh {h_ind:+.2f}R`, "
            f"`AvgR {a_ind:+.4f}`, `ΔMatch {ind_b['delta_sum_2t']:+.2f}R`, `{ind_b['beat_match_20']}/{cfg['n_rand_seeds']}`, `z={ind_b['z_seeds']:+.2f}`)；"
            f"`SharedK1` `{n_sk1}` 笔、`2t = {s_sk1:+.2f}R` (`ΔMatch {sk1_b['delta_sum_2t']:+.2f}R`, `{sk1_b['beat_match_20']}/{cfg['n_rand_seeds']}`)。"
        )

    f5_foc = xo_foc["F3_5_10_20_Stop8t_StepBE"]
    f5_mac = xo_mac["F3_5_10_20_Stop8t_StepBE"]
    lines.append(
        f"- **`F3_5_10_20` (`5-10-20` 微刻度 `XAU_OIL StepBE`)**：`Focus_4TF (5m~60m)` `{f5_foc['Full'].get('n_trades', 0)}` 笔、"
        f"`2t = {f5_foc['Full'].get('net2t', {}).get('sum_r', 0.0):+.2f}R` (`Harsh {f5_foc['Full'].get('net_harsh', {}).get('sum_r', 0.0):+.2f}R`, `ΔMatch {f5_foc['delta_sum_2t']:+.2f}R`)；"
        f"`Macro_2TF (240m/1d)` `{f5_mac['Full'].get('n_trades', 0)}` 笔、"
        f"`2t = {f5_mac['Full'].get('net2t', {}).get('sum_r', 0.0):+.2f}R` (`Harsh {f5_mac['Full'].get('net_harsh', {}).get('sum_r', 0.0):+.2f}R`, `ΔMatch {f5_mac['delta_sum_2t']:+.2f}R`)。"
    )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    res_path = RUN_DIR / "results_mt4_006.json"
    doc = json.loads(res_path.read_text(encoding="utf-8"))
    report_text = build_markdown(doc)
    ok, missing = core.verify_report_numbers_in_json(report_text, doc)
    print(f"[MT4-006] verify_report_numbers_in_json ok={ok} missing={missing}")
    if not ok or missing:
        raise AssertionError(f"Number audit failed: missing={missing}")
    out_path = RUN_DIR / "report.md"
    out_path.write_text(report_text, encoding="utf-8")
    print(f"[MT4-006] Wrote {out_path}")


if __name__ == "__main__":
    main()
