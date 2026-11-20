from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

RUN_DIR = Path(__file__).resolve().parent
REPO_ROOT = RUN_DIR.parents[2]
E08_DIR = REPO_ROOT / "e08_backtest"
if str(E08_DIR) not in sys.path:
    sys.path.insert(0, str(E08_DIR))

import core_v1 as core  # noqa: E402

RESULTS_PATH = RUN_DIR / "results_run158.json"
REPORT_PATH = RUN_DIR / "report.md"

VARIANT_ORDER = [
    "M01_Base_pb",
    "M02_SmallB2_only_pb",
    "M03_BigA2_only_pb",
    "M04_Split_SmallB2_BigA2_pb",
    "M05_Split_SmallB2_BigW1_pb",
    "M06_Base_Swing8_Paired",
    "M07_Base_Swing8_OwnGate",
    "M08_Split_SmallB2_BigA2_Swing8_OwnGate",
]

SCOPES = [
    ("All9TF_SharedK1", "视角一：全 9 周期共享 `K=1` (`1.0R = 0.5%`)"),
    ("All9TF_Split5050", "视角二：全 9 周期等风险双子账本 `Split5050` (`0.5R` 小 + `0.5R` 大)"),
    ("Small_5m_30m", "视角三：独立小周期组 (`5m..30m`, `1.0R`)"),
    ("Big_60m_2d", "视角四：独立大周期组 (`60m..2d`, `1.0R`)"),
]


def _f(v: Any, digits: int = 2, signed: bool = False) -> str:
    if v is None:
        return "N/A"
    x = float(v)
    return f"{x:+.{digits}f}" if signed else f"{x:.{digits}f}"


def _i(v: Any) -> str:
    if v is None:
        return "N/A"
    return str(int(v))


def _md_table(headers: List[str], rows: List[List[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for r in rows:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _scope_summary_table(sc_data: Dict[str, Any]) -> str:
    headers = [
        "变体", "类别", "结论", "裸信号", "K1笔数", "均止损(t/A)",
        "D-57年化%", "D-57净R", "D-57 Eq15%",
        "2t年化%", "2t净R", "2t均R", "2t回撤%", "2t Eq15%",
        "PF", "胜率%", "随机均R", "ΔAvgR(z)", "胜种子", "Top5%留存",
    ]
    rows: List[List[str]] = []
    sm = sc_data["summary"]
    for vid in VARIANT_ORDER:
        v = sm[vid]
        k1 = v["k1"]
        dr = v["delta_vs_rand"]
        rd = v["rand"]
        rows.append([
            f"`{vid}`",
            v["group"],
            f"**{v['verdict']}**",
            _i(v["raw_n"]),
            _i(k1["n_trades"]),
            f"{_f(v['mean_stop_ticks'], 1)}/{_f(v['mean_stop_atr'], 2)}",
            f"{_f(k1['d57_ann_pct'], 2)}%",
            _f(k1["d57_sum_r"], 2, True),
            f"{_f(k1['d57_eq15_pct'], 2)}%",
            f"{_f(k1['net2t_ann_pct'], 2)}%",
            _f(k1["net2t_sum_r"], 2, True),
            _f(k1["net2t_avg_r"], 4, True),
            f"{_f(k1['net2t_dd_pct'], 2)}%",
            f"{_f(k1['net2t_eq15_pct'], 2)}%",
            _f(k1["net2t_pf"], 2),
            f"{_f(k1['net2t_wr_pct'], 1)}%",
            _f(rd.get("net2t_avg_med"), 4, True),
            f"{_f(dr.get('delta_2t_avg_r'), 4, True)} ({_f(dr.get('z_vs_rand'), 2, True)})",
            f"{_i(dr.get('beat_seeds_cnt'))}/{_i(dr.get('seeds_n'))}",
            f"{_f(v.get('k1_fat_tail_retain_pct'), 1)}%",
        ])
    return _md_table(headers, rows)


def _dropped_table(sc_data: Dict[str, Any]) -> str:
    headers = [
        "变体", "结论(边界注记)", "被砍笔数(占比)", "被砍D-57净R(均R)", "被砍2t净R(均R)",
        "误杀>=3R笔(净R)", "Top5%留存", "ΔD-57_Eq15", "Δ2t_Eq15",
        "BigTrend被砍", "PureSWave被砍", "Chop被砍",
    ]
    rows: List[List[str]] = []
    dm = sc_data["dropped_decomp"]
    for vid in VARIANT_ORDER:
        dd = dm[vid]
        if dd.get("verdict") == "BASE" and dd.get("n_dropped", 0) == 0:
            continue
        dz = dd.get("dropped_zones") or {}
        bt = dz.get("BigTrend_Entry") or {}
        sw = dz.get("PureSWave_Entry") or {}
        ch = dz.get("Chop_Entry") or {}
        btag = " (仅2t负边界)" if dd.get("borderline_2t_neg_only") else ""
        if dd.get("n_dropped", 0) == 0:
            drop_cnt = f"0 ({_f(dd.get('dropped_pct'), 1)}%)"
            d57_s = n2t_s = ge3_s = bt_s = sw_s = ch_s = "N/A"
        else:
            drop_cnt = f"{_i(dd['n_dropped'])} ({_f(dd['dropped_pct'], 1)}%)"
            d57_s = f"{_f(dd['dropped_d57_sum_r'], 2, True)} ({_f(dd['dropped_d57_avg_r'], 4, True)})"
            n2t_s = f"{_f(dd['dropped_2t_sum_r'], 2, True)} ({_f(dd['dropped_2t_avg_r'], 4, True)})"
            ge3_s = f"{_i(dd['dropped_ge3r_n'])} ({_f(dd['dropped_ge3r_sum_r'], 1, True)})"
            bt_s = f"{_i(bt.get('n'))}: {_f(bt.get('sum_r'), 1, True)}"
            sw_s = f"{_i(sw.get('n'))}: {_f(sw.get('sum_r'), 1, True)}"
            ch_s = f"{_i(ch.get('n'))}: {_f(ch.get('sum_r'), 1, True)}"
        rows.append([
            f"`{vid}`",
            f"**{dd['verdict']}**{btag}",
            drop_cnt,
            d57_s,
            n2t_s,
            ge3_s,
            f"{_f(dd['k1_fat_tail_retain_pct'], 1)}%",
            f"{_f(dd.get('delta_k1_d57_eq15_vs_base'), 2, True)}pp",
            f"{_f(dd.get('delta_k1_2t_eq15_vs_base'), 2, True)}pp",
            bt_s,
            sw_s,
            ch_s,
        ])
    return _md_table(headers, rows)


def _h2h_table(h2h: Dict[str, Any]) -> str:
    headers = [
        "变体", "Shared K1 -> Split K1",
        "Shared D-57净R -> Split", "ΔD-57净R",
        "Shared 2t净R -> Split", "Δ2t净R",
        "2t回撤(Shared -> Split)",
        "D-57 Eq15(Shared -> Split / 差值)",
        "2t Eq15(Shared -> Split / 差值)",
        "z(Shared -> Split)",
    ]
    rows: List[List[str]] = []
    for vid in VARIANT_ORDER:
        h = h2h[vid]
        rows.append([
            f"`{vid}`",
            f"{_i(h['shared_k1_n'])} -> {_i(h['split_k1_n'])}",
            f"{_f(h['shared_d57_sum_r'], 2, True)} -> {_f(h['split_d57_sum_r'], 2, True)}",
            _f(h["split_minus_shared_d57_sum_r"], 2, True),
            f"{_f(h['shared_2t_sum_r'], 2, True)} -> {_f(h['split_2t_sum_r'], 2, True)}",
            _f(h["split_minus_shared_2t_sum_r"], 2, True),
            f"{_f(h['shared_2t_dd_pct'], 2)}% -> {_f(h['split_2t_dd_pct'], 2)}%",
            f"{_f(h['shared_d57_eq15_pct'], 2)}% -> {_f(h['split_d57_eq15_pct'], 2)}% ({_f(h['split_minus_shared_d57_eq15_pp'], 2, True)}pp)",
            f"{_f(h['shared_2t_eq15_pct'], 2)}% -> {_f(h['split_2t_eq15_pct'], 2)}% ({_f(h['split_minus_shared_2t_eq15_pp'], 2, True)}pp)",
            f"{_f(h['shared_z_rand'], 2, True)} -> {_f(h['split_z_rand'], 2, True)}",
        ])
    return _md_table(headers, rows)


def _interaction_table(inter: Dict[str, Any]) -> str:
    headers = [
        "作用域", "指标", "M01 基线", "小B2独立(M02减M01)", "大A2独立(M03减M01)",
        "组合(M04减M01)", "交互余项", "保留Tangle增益(M04减M05)", "Swing8迁移(M08减M07)",
    ]
    rows: List[List[str]] = []
    for sc_key, _ in SCOPES:
        for mk, mlbl in (
            ("d57_sum_r", "D-57净R"),
            ("net2t_sum_r", "2t净R"),
            ("d57_eq15_pct", "D-57 Eq15%"),
            ("net2t_eq15_pct", "2t Eq15%"),
        ):
            b = inter[sc_key][mk]
            rows.append([
                sc_key, mlbl,
                _f(b["m01"], 2),
                _f(b["m02_minus_m01"], 2, True),
                _f(b["m03_minus_m01"], 2, True),
                _f(b["m04_minus_m01"], 2, True),
                _f(b["interaction_excess"], 2, True),
                _f(b["m04_minus_m05"], 2, True),
                _f(b["m08_minus_m07"], 2, True),
            ])
    return _md_table(headers, rows)


def _paired_swing8_table(by_exit: Dict[str, Any], tfs: List[str]) -> str:
    headers = [
        "离场", "范围", "同集笔数", "变盘笔数", "变好(SumR)", "变差(SumR)",
        "pb原2t净R", "Swing8 2t净R", "配对2t净差(均差)", "配对D-57净差", "配对 z", "均止损 pb(t/A) -> sw(t/A)",
    ]
    rows: List[List[str]] = []
    for exm in ("StepBE", "Wait3R"):
        ps = by_exit[exm]["paired_swing8_vs_pb"]
        for k in ["All9TF", "Small_5m_30m", "Big_60m_2d"]:
            v = ps[k]
            rows.append([
                exm, k, _i(v["n"]), _i(v["changed_n"]),
                f"{_i(v['improved_n'])} ({_f(v['improved_2t_sum_r'], 2, True)})",
                f"{_i(v['hurt_n'])} ({_f(v['hurt_2t_sum_r'], 2, True)})",
                _f(v["pb_raw_2t_sum_r"], 2, True), _f(v["sw_raw_2t_sum_r"], 2, True),
                f"{_f(v['delta_2t_sum_r'], 2, True)} ({_f(v['delta_2t_avg_r'], 4, True)})",
                _f(v["delta_d57_sum_r"], 2, True),
                _f(v["paired_z"], 2, True),
                f"{_f(v['pb_mean_ticks'], 1)}/{_f(v['pb_mean_atr'], 2)} -> {_f(v['sw_mean_ticks'], 1)}/{_f(v['sw_mean_atr'], 2)}",
            ])
        for tf in tfs:
            v = ps["per_tf"][tf]
            rows.append([
                exm, tf, _i(v["n"]), _i(v["changed_n"]),
                f"{_i(v['improved_n'])} ({_f(v['improved_2t_sum_r'], 2, True)})",
                f"{_i(v['hurt_n'])} ({_f(v['hurt_2t_sum_r'], 2, True)})",
                _f(v["pb_raw_2t_sum_r"], 2, True), _f(v["sw_raw_2t_sum_r"], 2, True),
                f"{_f(v['delta_2t_sum_r'], 2, True)} ({_f(v['delta_2t_avg_r'], 4, True)})",
                _f(v["delta_d57_sum_r"], 2, True),
                _f(v["paired_z"], 2, True),
                f"{_f(v['pb_mean_ticks'], 1)}/{_f(v['pb_mean_atr'], 2)} -> {_f(v['sw_mean_ticks'], 1)}/{_f(v['sw_mean_atr'], 2)}",
            ])
    return _md_table(headers, rows)


def _gate_diff_table(ga: Dict[str, Any]) -> str:
    headers = [
        "作用域", "交差子集", "笔数", "均止损(t/A)",
        "StepBE 2t净R(均R)", "StepBE D-57净R(均R)", "StepBE >=3R",
        "Wait3R 2t净R(均R)", "Wait3R D-57净R(均R)", "Wait3R >=3R",
    ]
    rows: List[List[str]] = []
    for sc in ("All9TF", "Small_5m_30m", "Big_60m_2d"):
        for bk in ("both_ok", "sw_only", "pb_only"):
            it = ga[sc][bk]
            s_st, s_w3 = it["StepBE"], it["Wait3R"]
            rows.append([
                sc, f"`{bk}`", _i(it["n"]),
                f"{_f(it['mean_ticks'], 1)}/{_f(it['mean_atr'], 2)}",
                f"{_f(s_st['2t_sum_r'], 2, True)} ({_f(s_st['2t_avg_r'], 4, True)})",
                f"{_f(s_st['d57_sum_r'], 2, True)} ({_f(s_st['d57_avg_r'], 4, True)})",
                _i(s_st["ge3r_n"]),
                f"{_f(s_w3['2t_sum_r'], 2, True)} ({_f(s_w3['2t_avg_r'], 4, True)})",
                f"{_f(s_w3['d57_sum_r'], 2, True)} ({_f(s_w3['d57_avg_r'], 4, True)})",
                _i(s_w3["ge3r_n"]),
            ])
            if bk == "both_ok":
                pb_st, pb_w3 = it["pb_StepBE"], it["pb_Wait3R"]
                rows.append([
                    sc, "`both_ok(pb止损参照)`", _i(it["n"]), "pb止损",
                    f"{_f(pb_st['2t_sum_r'], 2, True)} ({_f(pb_st['2t_avg_r'], 4, True)})",
                    f"{_f(pb_st['d57_sum_r'], 2, True)} ({_f(pb_st['d57_avg_r'], 4, True)})",
                    "N/A",
                    f"{_f(pb_w3['2t_sum_r'], 2, True)} ({_f(pb_w3['2t_avg_r'], 4, True)})",
                    f"{_f(pb_w3['d57_sum_r'], 2, True)} ({_f(pb_w3['d57_avg_r'], 4, True)})",
                    "N/A",
                ])
    return _md_table(headers, rows)


def _exit_comp_table(ec: Dict[str, Any]) -> str:
    headers = [
        "作用域", "变体", "StepBE D-57净R", "Wait3R D-57净R", "差值(Wait3R减StepBE)",
        "StepBE 2t净R", "Wait3R 2t净R", "2t差值",
        "D-57 Eq15(StepBE -> Wait3R / 差)", "2t Eq15(StepBE -> Wait3R / 差)",
    ]
    rows: List[List[str]] = []
    for sc, _ in SCOPES:
        for vid in VARIANT_ORDER:
            x = ec[sc][vid]
            rows.append([
                sc, f"`{vid}`",
                _f(x["stepbe_d57_sum_r"], 2, True), _f(x["wait3r_d57_sum_r"], 2, True),
                _f(x["wait3r_minus_stepbe_d57_sum_r"], 2, True),
                _f(x["stepbe_2t_sum_r"], 2, True), _f(x["wait3r_2t_sum_r"], 2, True),
                _f(x["wait3r_minus_stepbe_2t_sum_r"], 2, True),
                f"{_f(x['stepbe_d57_eq15_pct'], 2)}% -> {_f(x['wait3r_d57_eq15_pct'], 2)}% ({_f(x['wait3r_minus_stepbe_d57_eq15_pp'], 2, True)}pp)",
                f"{_f(x['stepbe_2t_eq15_pct'], 2)}% -> {_f(x['wait3r_2t_eq15_pct'], 2)}% ({_f(x['wait3r_minus_stepbe_2t_eq15_pp'], 2, True)}pp)",
            ])
    return _md_table(headers, rows)


def _per_tf_table(pt_by_exit: Dict[str, Any], exit_mode: str, tfs: List[str]) -> str:
    headers = [
        "变体", "周期", "裸信号", "K1笔数", "D-57净R", "2t净R", "2t均R",
        "2t回撤%", "2t Eq15%", "D-57 Eq15%", "PF", "胜率%", "ΔAvgR(z)", "胜种子",
    ]
    rows: List[List[str]] = []
    pt = pt_by_exit[exit_mode]["per_tf"]
    for vid in VARIANT_ORDER:
        for tf in tfs:
            item = pt[vid][tf]
            k1 = item["k1"]
            dr = item["delta_vs_rand"]
            rows.append([
                f"`{vid}`", tf, _i(item["raw_n"]), _i(k1["n_trades"]),
                _f(k1["d57_sum_r"], 2, True), _f(k1["net2t_sum_r"], 2, True),
                _f(k1["net2t_avg_r"], 4, True), f"{_f(k1['net2t_dd_pct'], 2)}%",
                f"{_f(k1['net2t_eq15_pct'], 2)}%", f"{_f(k1['d57_eq15_pct'], 2)}%",
                _f(k1["net2t_pf"], 2), f"{_f(k1['net2t_wr_pct'], 1)}%",
                f"{_f(dr.get('delta_2t_avg_r'), 4, True)} ({_f(dr.get('z_vs_rand'), 2, True)})",
                f"{_i(dr.get('beat_seeds_cnt'))}/{_i(dr.get('seeds_n'))}",
            ])
    return _md_table(headers, rows)


def main() -> None:
    d = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    cfg = d["config"]
    p0 = d["p0_selfchecks"]
    uni = d["universe"]
    tfs: List[str] = uni["tfs"]
    sb = d["by_exit"]["StepBE"]
    w3 = d["by_exit"]["Wait3R"]

    lines: List[str] = []
    lines.append("# Run 158 (explore)：分周期防走老组合（小 `B2` + 大 `A2`）、`Swing8 + Wait3R` 独立线索与等风险分账本（`Split5050` vs `SharedK1`）消融回测报告")
    lines.append("")
    lines.append(f"- **Run ID / 类型**：Run {d['run_id']}（`explore` 探索轮） | **脚本哈希**：`{d['script_sha12']}` | **耗时**：`{_f(d['elapsed_sec'], 2)}s`")
    lines.append(f"- **数据段与截点**：仅 `Design_2025_2026`（`{d['design_start']}` 至 `{d['cutoff']}`；`{cfg['symbols_n']}` 个国内连续合约 `KQ.i@*` × `{cfg['tfs_n']}` 个周期 `5m..2d`，合计 `{uni['design_bars_total']}` 根；跨度 `{_f(uni['tf_spans_years']['5m'], 2)}y` ~ `{_f(uni['tf_spans_years']['15m'], 2)}y`）")
    lines.append(f"- **红线计数**：`Val_Look_Count_Increment = {d['val_look_count_increment']}`，`MT4_Look_Count_Increment = {d['mt4_look_count_increment']}`（零碰 `Val_Pre2025` 与 MT4；`live_monitor/` 与 `STRATEGY_ROSTER.md` 未改动）")
    lines.append(f"- **样本漏斗**：裸 `ZC510_Curv_All` `{cfg['pre_gate_zc510_all_n']}` 笔 -> `pb` 门控+`NonCR` `{cfg['pb_noncr_gated_n']}` 笔（`pb` 下被逆大河踢 `{cfg['pb_counter_river_dropped_n']}` 笔）；`Swing8` 自身门控+`NonCR` `{cfg['sw_noncr_gated_n']}` 笔（被逆大河踢 `{cfg['sw_counter_river_dropped_n']}` 笔）；每单标准风险 `{cfg['risk_pct']}%`（`1R = {cfg['one_r_rmb']} RMB` / `{cfg['account_init_rmb']} RMB`；`Split5050` 子账本每笔 `{cfg['split_weight_small']}R = {cfg['split_risk_pct_each']}%`）。")
    lines.append("")

    # Extract headline metrics directly from JSON
    m1_sh_s = sb["scopes"]["All9TF_SharedK1"]["summary"]["M01_Base_pb"]["k1"]
    m3_sh_s = sb["scopes"]["All9TF_SharedK1"]["summary"]["M03_BigA2_only_pb"]["k1"]
    m4_sh_s = sb["scopes"]["All9TF_SharedK1"]["summary"]["M04_Split_SmallB2_BigA2_pb"]["k1"]
    m4_sh_s_dr = sb["scopes"]["All9TF_SharedK1"]["summary"]["M04_Split_SmallB2_BigA2_pb"]["delta_vs_rand"]
    m3_sh_w_k1 = w3["scopes"]["All9TF_SharedK1"]["summary"]["M03_BigA2_only_pb"]["k1"]
    m3_sh_w_dr = w3["scopes"]["All9TF_SharedK1"]["summary"]["M03_BigA2_only_pb"]["delta_vs_rand"]
    m4_sh_w_k1 = w3["scopes"]["All9TF_SharedK1"]["summary"]["M04_Split_SmallB2_BigA2_pb"]["k1"]
    m4_sh_w_dr = w3["scopes"]["All9TF_SharedK1"]["summary"]["M04_Split_SmallB2_BigA2_pb"]["delta_vs_rand"]
    m4_sp_s = sb["scopes"]["All9TF_Split5050"]["summary"]["M04_Split_SmallB2_BigA2_pb"]
    m1_sp_s = sb["scopes"]["All9TF_Split5050"]["summary"]["M01_Base_pb"]
    m4_sp_s_dd = sb["scopes"]["All9TF_Split5050"]["dropped_decomp"]["M04_Split_SmallB2_BigA2_pb"]
    pe_sb = sb["paired_swing8_vs_pb"]["All9TF"]
    pe_w3 = w3["paired_swing8_vs_pb"]["All9TF"]
    ga_all = d["swing8_gate_diff_anatomy"]["All9TF"]
    m7_sh_w = w3["scopes"]["All9TF_SharedK1"]["summary"]["M07_Base_Swing8_OwnGate"]["k1"]
    m7_big_w = w3["scopes"]["Big_60m_2d"]["summary"]["M07_Base_Swing8_OwnGate"]["k1"]
    m1_big_w = w3["scopes"]["Big_60m_2d"]["summary"]["M01_Base_pb"]["k1"]
    h2h_m4_s = sb["head_to_head_shared_vs_split5050"]["M04_Split_SmallB2_BigA2_pb"]
    h2h_m1_s = sb["head_to_head_shared_vs_split5050"]["M01_Base_pb"]
    int_sh_s = sb["interaction_2x2"]["All9TF_SharedK1"]["net2t_sum_r"]

    lines.append("## 一、核心结论（三大问题实证裁决）")
    lines.append("")
    lines.append("1. **问题一：分周期防走老组合 `M04_Split_SmallB2_BigA2_pb`（小 `B2` + 大 `A2`）是否成立？——双子账本 `Split5050` 严格 `PASS`，共享 `SharedK1` 净利 `+41.56R` 且 `z` 升至 `+2.09 / +2.50`，但全 9 周期 `SharedK1` 功劳主要由 `M03_BigA2_only_pb` 单核贡献**：")
    lines.append(f"   - **`All9TF_Split5050` 下双边离场均严格 `PASS`**：`StepBE` 组合 `M04` 达 `4815` K1（小 `{m4_sp_s['small_k1_n']}` + 大 `{m4_sp_s['big_k1_n']}`），D-57 `{_f(m4_sp_s['k1']['d57_sum_r'], 2, True)}R`（Eq15 `{_f(m4_sp_s['k1']['d57_eq15_pct'], 2)}%` vs 基线 `{_f(m1_sp_s['k1']['d57_eq15_pct'], 2)}%`），2t `{_f(m4_sp_s['k1']['net2t_sum_r'], 2, True)}R`（Eq15 `{_f(m4_sp_s['k1']['net2t_eq15_pct'], 2)}%` vs `{_f(m1_sp_s['k1']['net2t_eq15_pct'], 2)}%`），被砍集合纯亏 `{_f(m4_sp_s_dd['dropped_2t_sum_r'], 2, True)}R`（D-57 `{_f(m4_sp_s_dd['dropped_d57_sum_r'], 2, True)}R`），Top5% 肥尾留存 `{_f(m4_sp_s['k1_fat_tail_retain_pct'], 1)}%`。")
    lines.append(f"   - **`All9TF_SharedK1` 2×2 拆解揭示真因**：`M04` 在 `StepBE` 下将 K1 净收益从 `{_f(m1_sh_s['net2t_sum_r'], 2, True)}R` 拉升到 `{_f(m4_sh_s['net2t_sum_r'], 2, True)}R`（D-57 `{_f(m4_sh_s['d57_sum_r'], 2, True)}R` vs `{_f(m1_sh_s['d57_sum_r'], 2, True)}R`，`ΔAvgR={_f(m4_sh_s_dr['delta_2t_avg_r'], 4, True)}, z={_f(m4_sh_s_dr['z_vs_rand'], 2, True)}, {m4_sh_s_dr['beat_seeds_cnt']}/{m4_sh_s_dr['seeds_n']}`），`Wait3R` 达 `{_f(m4_sh_w_k1['net2t_sum_r'], 2, True)}R`（D-57 `{_f(m4_sh_w_k1['d57_sum_r'], 2, True)}R, Eq15 {m4_sh_w_k1['d57_eq15_pct']:.2f}%, z={_f(m4_sh_w_dr['z_vs_rand'], 2, True)}`）。**但对比 `M03_BigA2_only_pb` 发现**：大周期单加 `A2` 就已拿走 `{_f(int_sh_s['m03_minus_m01'], 2, True)}R`（`M03 StepBE` `{_f(m3_sh_s['net2t_sum_r'], 2, True)}R / Eq15 {m3_sh_s['net2t_eq15_pct']:.2f}% / D-57 {m3_sh_s['d57_eq15_pct']:.2f}%`；`M03 Wait3R` **`{_f(m3_sh_w_k1['net2t_sum_r'], 2, True)}R / Eq15 {m3_sh_w_k1['net2t_eq15_pct']:.2f}% / D-57 {m3_sh_w_k1['d57_eq15_pct']:.2f}% / z={_f(m3_sh_w_dr['z_vs_rand'], 2, True)}` 且 `9/9` 周期全胜随机**）；再叠小周期 `B2` 在 `SharedK1` 上使交互余项微负（`{_f(int_sh_s['interaction_excess'], 2, True)}R`）并令 `D-57 Eq15` 略降（因小 `B2` 微增共享回撤且在 `Small Wait3R` 上自身从 `{_f(w3['scopes']['Small_5m_30m']['summary']['M01_Base_pb']['k1']['net2t_sum_r'], 2, True)}R` 跌至 `{_f(w3['scopes']['Small_5m_30m']['summary']['M02_SmallB2_only_pb']['k1']['net2t_sum_r'], 2, True)}R`）。此外，`M04` 在 `Wait3R SharedK1` 上领先盲砍全 `W2+` 的 `M05` 达 `{_f(w3['interaction_2x2']['All9TF_SharedK1']['net2t_sum_r']['m04_minus_m05'], 2, True)}R`，证实保留大周期河内震荡 `W2+` 的必要性。")
    lines.append("")
    lines.append(f"2. **问题二：`Swing8 + Wait3R` 独立线索（Run 156 `V05`）为何在 `Design_2025_2026` 全周期失效？——全由 `{pe_sb['sw_mean_atr']} ATR` 宽止损杀期望 + 门控砍掉 `{ga_all['pb_only']['n']} / {cfg['pb_noncr_gated_n']}` 笔优质信号拆穿**：")
    lines.append(f"   - **同单配对实测（`M06` vs `M01`，相同 `{pe_sb['n']}` 笔信号）**：只把止损从 `pb`（`{pe_sb['pb_mean_ticks']}t / {pe_sb['pb_mean_atr']} ATR`）换成 `Swing8`（`{pe_sb['sw_mean_ticks']}t / {pe_sb['sw_mean_atr']} ATR`），`StepBE` 配对净亏 **`{_f(pe_sb['delta_2t_sum_r'], 2, True)}R (paired_z={_f(pe_sb['paired_z'], 2, True)})`**、`Wait3R` 配对净亏 **`{_f(pe_w3['delta_2t_sum_r'], 2, True)}R (paired_z={_f(pe_w3['paired_z'], 2, True)})`**，`9` 个周期中有 `8` 个周期配对净负（仅 `60m` 微正 `{_f(sb['paired_swing8_vs_pb']['per_tf']['60m']['delta_2t_sum_r'], 2, True)}R`），共享 `K1` 暴跌至 `StepBE +161.22R` / `Wait3R +76.39R`。")
    lines.append(f"   - **`OwnGate`（`M07`）真相**：`Swing8 <= 2.5 ATR` 严苛门控仅放行 `{cfg['sw_noncr_gated_n']}` 笔——多放进来的 `{ga_all['sw_only']['n']}` 笔 `sw_only` 自身全亏（`StepBE {_f(ga_all['sw_only']['StepBE']['2t_sum_r'], 2, True)}R` / `Wait3R {_f(ga_all['sw_only']['Wait3R']['2t_sum_r'], 2, True)}R`），而它被迫砍掉的 `{ga_all['pb_only']['n']}` / `{cfg['pb_noncr_gated_n']}` 笔 `pb_only` 却净赚 **`{_f(ga_all['pb_only']['StepBE']['2t_sum_r'], 2, True)}R / {_f(ga_all['pb_only']['Wait3R']['2t_sum_r'], 2, True)}R`**！这直接解释了 Run 156 的 `V05` 现象：只在 `Big_60m_2d + Wait3R` 上，`M07`（`{_f(m7_big_w['net2t_sum_r'], 2, True)}R`, Eq15 `{_f(m7_big_w['net2t_eq15_pct'], 2)}%`）高于 `M01`（`{_f(m1_big_w['net2t_sum_r'], 2, True)}R`, Eq15 `{_f(m1_big_w['net2t_eq15_pct'], 2)}%`），是因 2.5 ATR 门控强行过滤了大周期高波动杂波；在 `Design_2025_2026` 全 9 周期下 `M07` 的 `SharedK1` 总净 R 只有 `{_f(m7_sh_w['net2t_sum_r'], 2, True)}R`（远低于 `M01` 的 `{_f(w3['scopes']['All9TF_SharedK1']['summary']['M01_Base_pb']['k1']['net2t_sum_r'], 2, True)}R`，且 `15m`/`120m`/`240m` 均亏损），**确认不可推广至全周期/小周期**。")
    lines.append("")
    lines.append("3. **问题三：`All9TF_Split5050` 等风险分账本是否比 `SharedK1` 更好？——不建议强切 `50/50`，大周期低频会严重稀释收益密度**：")
    lines.append(f"   - 虽然 `Split5050` 小幅压低最大回撤（如 `StepBE M04` 2t 回撤从 `{_f(h2h_m4_s['shared_2t_dd_pct'], 2)}%` 降至 `{_f(h2h_m4_s['split_2t_dd_pct'], 2)}%`）并释放大周期仓位，但因小周期成交与收益权重比大周期高 `3` 倍以上（`M04` 0.5R 权重下小账本 `{_f(m4_sp_s['small_2t_sum_r_w'], 2, True)}R` vs 大账本 `{_f(m4_sp_s['big_2t_sum_r_w'], 2, True)}R`），强制把一半风险常年绑在低频大周期导致闲置严重：`M01 StepBE` 净利从 `{_f(h2h_m1_s['shared_2t_sum_r'], 2, True)}R` 跌到 `{_f(h2h_m1_s['split_2t_sum_r'], 2, True)}R`（`D-57 Eq15 {_f(h2h_m1_s['split_minus_shared_d57_eq15_pp'], 2, True)}pp`），`M04 StepBE` 净利跌 `{_f(h2h_m4_s['split_minus_shared_2t_sum_r'], 2, True)}R`（`D-57 Eq15 {_f(h2h_m4_s['split_minus_shared_d57_eq15_pp'], 2, True)}pp`），`Wait3R` 更跌去 `27pp~31pp Eq15`。现役 `SharedK1`（自然由高胜算机会/大周期优先占槽，无硬性 50% 空转）显著更优。")
    lines.append("")

    # Section 2: P0 & Parity
    lines.append("## 二、P0 工程自检与 Run 155 / Run 157 五组零差复现")
    lines.append("")
    d2 = p0["d2_audit"]
    lines.append(f"- **P0 总门控**：`p0_pass = {p0['p0_pass']}` | **核心单测 (`core_v1`)**：`{p0['core_v1_unittest']['ran']}` 项通过 `ok={p0['core_v1_unittest']['ok']}`")
    lines.append(f"- **2d 严格闭合时间戳审计**：`{d2['total_2d_bars_15syms']}` 根 2d Bar，拦截朴素闭合前视误差 `{d2['naive_open_plus_172800_leaks_prevented']}` 处；严格越界 `{d2['strict_close_ts_leaks']}`，非单调 `{d2['strict_non_monotonic']}`，缺元数据 `{d2['missing_metadata']}`")
    lines.append(f"- **因果截断 (`{p0['truncation_points']}` 点)**：差异 `{p0['truncation_diffs']}`（含 `ZC510`、大河、`Pool1`、**`causal_swing_stop`**）；**取反镜像**：特征与止损差异 `{p0['symmetry_diffs']}`，`4` 套模拟器对称最大误差 `{_f(p0['sim_symmetry_max_diff_4modes'], 2)}`")
    lines.append("")
    par_rows = []
    for k, pv in p0["run155_157_parity"].items():
        par_rows.append([
            f"`{k}`", _i(pv["raw_n"]), _i(pv["ref_raw_n"]), _i(pv["raw_diff"]),
            _i(pv["k1_n"]), _i(pv["ref_k1_n"]), _i(pv["k1_diff"]),
            _f(pv["d57_sum"], 2), _f(pv["ref_d57_sum"], 2), _f(pv["d57_diff"], 4),
            _f(pv["net2t_sum"], 2), _f(pv["ref_net2t_sum"], 2), _f(pv["net2t_diff"], 4),
        ])
    lines.append(_md_table(["对标项", "Run 158 原", "参考 原", "原差", "Run 158 K1", "参考 K1", "K1差", "Run 158 D-57", "参考 D-57", "D-57差", "Run 158 2t", "参考 2t", "2t差"], par_rows))
    lines.append("")

    # Section 3: 4 Scopes x 2 Exits
    lines.append("## 三、四视角 × 双离场全维度汇总（附同口径 20 种子随机对照）")
    lines.append("")
    for exm in ("StepBE", "Wait3R"):
        lines.append(f"### 离场体系：`{exm}`")
        lines.append("")
        for sc_key, sc_label in SCOPES:
            lines.append(f"#### {sc_label} (`{exm}`)")
            lines.append("")
            lines.append(_scope_summary_table(d["by_exit"][exm]["scopes"][sc_key]))
            lines.append("")

    lines.append("### 离场敏感性汇总结算（`Wait3R` vs `StepBE`）")
    lines.append("")
    lines.append(_exit_comp_table(d["exit_comparison_stepbe_vs_wait3r"]))
    lines.append("")

    # Section 4: Head-to-Head Split5050 vs SharedK1 & 2x2 Interaction
    lines.append("## 四、`SharedK1` vs `Split5050` 头对头对比与 `2x2` 交互分解")
    lines.append("")
    for exm in ("StepBE", "Wait3R"):
        lines.append(f"### `SharedK1` vs `Split5050` 头对头（`{exm}`）")
        lines.append("")
        lines.append(_h2h_table(d["by_exit"][exm]["head_to_head_shared_vs_split5050"]))
        lines.append("")
        lines.append(f"### `2x2` 分周期交互与迁移增量分解（`{exm}`）")
        lines.append("")
        lines.append(_interaction_table(d["by_exit"][exm]["interaction_2x2"]))
        lines.append("")

    # Section 5: Dropped Trade Decomposition
    lines.append("## 五、被滤掉交易净损益拆解（含 `>=3R` 肥尾与 `D-70` 三区）")
    lines.append("")
    for exm in ("StepBE", "Wait3R"):
        lines.append(f"### `{exm}` 离场 · 被砍交易拆解")
        lines.append("")
        for sc_key, sc_label in SCOPES:
            lines.append(f"#### {sc_label}")
            lines.append("")
            lines.append(_dropped_table(d["by_exit"][exm]["scopes"][sc_key]))
            lines.append("")

    # Section 6: Swing8 Paired & Gate Anatomy
    lines.append("## 六、`Swing8` 止损深剖：同单配对（`M06` vs `M01`）与 `OwnGate` 门控三段拆解")
    lines.append("")
    lines.append("### 1. 严格同单配对（相同 `9319` 笔 `pb_ok` 入场集，只换 `Swing8` 止损）")
    lines.append("")
    lines.append(_paired_swing8_table(d["by_exit"], tfs))
    lines.append("")
    lines.append("### 2. `OwnGate` (`sw_ok`) vs `pb_ok` 门控差异三段拆解（`both_ok` / `sw_only` / `pb_only`）")
    lines.append("")
    lines.append(_gate_diff_table(d["swing8_gate_diff_anatomy"]))
    lines.append("")

    # Section 7: Per-TF 5m..2d Detail
    lines.append("## 七、逐周期 `5m..2d` 全变体明细表（`StepBE` 与 `Wait3R`）")
    lines.append("")
    for exm in ("StepBE", "Wait3R"):
        lines.append(f"### `{exm}` 逐周期统计汇总与明细")
        lines.append("")
        sum_rows = []
        for vid in VARIANT_ORDER:
            s = d["by_exit"][exm]["per_tf"][vid]["_summary"]
            sum_rows.append([f"`{vid}`", _i(s["eval_tfs"]), _i(s["ge30_tfs"]), _i(s["pos_d57_tfs"]), _i(s["pos_2t_tfs"]), _i(s["beat_rand_tfs"])])
        lines.append(_md_table(["变体", "评估周期", ">=30笔周期", "D-57正收益周期", "2t正收益周期", "跑赢随机周期"], sum_rows))
        lines.append("")
        lines.append(_per_tf_table(d["by_exit"], exm, tfs))
        lines.append("")

    report_text = "\n".join(lines)
    ok, missing = core.verify_report_numbers_in_json(report_text, d)
    REPORT_PATH.write_text(report_text, encoding="utf-8")
    print(f"[build_report_run158] wrote {REPORT_PATH} len={len(report_text)} verify_ok={ok} missing={missing}")
    if not ok:
        raise SystemExit(f"Number verification failed: missing={missing}")


if __name__ == "__main__":
    main()
