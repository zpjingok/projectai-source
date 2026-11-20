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

RESULTS_PATH = RUN_DIR / "results_run157.json"
REPORT_PATH = RUN_DIR / "report.md"

VARIANT_ORDER = [
    "V01_Base_All_NonCR",
    "V01b_Ctrl_W1_NonCR",
    "V02_A1_Drop_Orbit2Plus",
    "V03_A2_Drop_WithRiver_W2Plus",
    "V04_A3_Drop_WithRiver_All",
    "V05_B1_Skip_Pool1_Aged",
    "V06_B2_Aged_OnlyW1",
    "V07_C1_Skip_Char1_v3a",
    "V08_C2_Skip_Char1_v1",
    "V09_C3a_Exit_X1d_v3a",
    "V10_C3b_Exit_X1d_v1",
    "V11_D1_SmallOnly_Best",
]

SCOPES = [
    ("All9TF", "全 9 周期合池 (`5m..2d`)"),
    ("Small_5m_30m", "小周期组 (`5m..30m`)"),
    ("Big_60m_2d", "大周期组 (`60m..2d`)"),
]


def _f(v: Any, digits: int = 2, signed: bool = False) -> str:
    if v is None:
        return "N/A"
    x = float(v)
    if signed:
        return f"{x:+.{digits}f}"
    return f"{x:.{digits}f}"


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


def _scope_stepbe_table(scope_data: Dict[str, Any], order: List[str]) -> str:
    headers = [
        "变体", "类别", "结论", "裸信号", "K1笔数", "均止损(t/A)",
        "D-57年化%", "D-57净R", "D-57均R", "D-57 Eq15%",
        "2t年化%", "2t净R", "2t均R", "2t回撤%", "2t Eq15%",
        "PF", "胜率%", "随机均R", "ΔAvgR(z)", "胜种子", "Top5%留存",
    ]
    rows: List[List[str]] = []
    sm = scope_data["summary_stepbe"]
    for vid in order:
        if vid not in sm:
            continue
        v = sm[vid]
        k1 = v["k1"]
        dr = v["delta_vs_rand"]
        rd = v["rand"]
        ft = v.get("k1_fat_tail_retain_pct")
        rows.append([
            f"`{vid}`",
            v["group"],
            f"**{v['verdict']}**",
            _i(v["raw_n"]),
            _i(k1["n_trades"]),
            f"{_f(v['mean_stop_ticks'], 1)}/{_f(v['mean_stop_atr'], 2)}",
            f"{_f(k1['d57_ann_pct'], 2)}%",
            _f(k1["d57_sum_r"], 2, True),
            _f(k1["d57_avg_r"], 4, True),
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
            f"{_f(ft, 1)}%" if ft is not None else "N/A",
        ])
    return _md_table(headers, rows)


def _dropped_table(scope_data: Dict[str, Any], order: List[str]) -> str:
    headers = [
        "变体", "判定", "被砍笔数(占比)", "被砍D-57净R(均R)", "被砍2t净R(均R)",
        "被砍胜率", "误杀>=3R笔(占基线/净R)", "Top5%留存", "ΔD-57_Eq15",
        "BigTrend被砍", "PureSWave被砍", "Chop被砍",
    ]
    rows: List[List[str]] = []
    dd_map = scope_data["dropped_decomp"]
    for vid in order:
        if vid not in dd_map:
            continue
        dd = dd_map[vid]
        if dd.get("n_dropped", 0) == 0 and dd.get("verdict") == "BASE":
            continue
        dz = dd.get("dropped_zones") or {}
        bt = dz.get("BigTrend_Entry") or {}
        sw = dz.get("PureSWave_Entry") or {}
        ch = dz.get("Chop_Entry") or {}
        if dd.get("n_dropped", 0) == 0:
            drop_cnt = f"0 ({_f(dd.get('dropped_pct'), 1)}%)"
            d57_s = "N/A"
            n2t_s = "N/A"
            wr_s = "N/A"
            ge3_s = "N/A"
            bt_s = sw_s = ch_s = "N/A"
        else:
            drop_cnt = f"{_i(dd['n_dropped'])} ({_f(dd['dropped_pct'], 1)}%)"
            d57_s = f"{_f(dd['dropped_d57_sum_r'], 2, True)} ({_f(dd['dropped_d57_avg_r'], 4, True)})"
            n2t_s = f"{_f(dd['dropped_2t_sum_r'], 2, True)} ({_f(dd['dropped_2t_avg_r'], 4, True)})"
            wr_s = f"{_f(dd['dropped_wr_pct'], 1)}%"
            ge3_s = f"{_i(dd['dropped_ge3r_n'])} ({_f(dd['dropped_ge3r_pct_of_base'], 1)}% / {_f(dd['dropped_ge3r_sum_r'], 1, True)})"
            bt_s = f"{_i(bt.get('n'))}: {_f(bt.get('sum_r'), 1, True)}"
            sw_s = f"{_i(sw.get('n'))}: {_f(sw.get('sum_r'), 1, True)}"
            ch_s = f"{_i(ch.get('n'))}: {_f(ch.get('sum_r'), 1, True)}"
        rows.append([
            f"`{vid}`",
            f"**{dd['verdict']}**",
            drop_cnt,
            d57_s,
            n2t_s,
            wr_s,
            ge3_s,
            f"{_f(dd['k1_fat_tail_retain_pct'], 1)}%",
            f"{_f(dd['delta_k1_eq15_pct_vs_base'], 2, True)}pp",
            bt_s,
            sw_s,
            ch_s,
        ])
    return _md_table(headers, rows)


def _zones_table(scope_data: Dict[str, Any], order: List[str]) -> str:
    headers = [
        "变体", "BigTrend(笔/总R/均R)", "PureSWave(笔/总R/均R)", "Chop(笔/总R/均R)",
        "随机BigTrend均R", "随机PureSWave均R", "随机Chop均R",
        ">=3R笔(总R)", ">=2R回撤亏笔", "中位持仓K", "D-57 R/100B",
    ]
    rows: List[List[str]] = []
    sm = scope_data["summary_stepbe"]
    for vid in order:
        if vid not in sm:
            continue
        v = sm[vid]
        z = v["zones"]
        rz = v["rand"]["zones"]
        bt, sw, ch = z["BigTrend_Entry"], z["PureSWave_Entry"], z["Chop_Entry"]
        rbt, rsw, rch = rz["BigTrend_Entry"], rz["PureSWave_Entry"], rz["Chop_Entry"]
        k1 = v["k1"]
        rows.append([
            f"`{vid}`",
            f"{_i(bt['n'])} / {_f(bt['sum_r'], 1, True)} / {_f(bt['avg_r'], 3, True)}",
            f"{_i(sw['n'])} / {_f(sw['sum_r'], 1, True)} / {_f(sw['avg_r'], 3, True)}",
            f"{_i(ch['n'])} / {_f(ch['sum_r'], 1, True)} / {_f(ch['avg_r'], 3, True)}",
            _f(rbt["avg_r_med"], 3, True),
            _f(rsw["avg_r_med"], 3, True),
            _f(rch["avg_r_med"], 3, True),
            f"{_i(v['k1_ge3r_n'])} ({_f(v['k1_ge3r_sum_r'], 1, True)})",
            _i(v["k1_ge2r_giveback_loss_n"]),
            _f(k1["bars_held_med"], 1),
            _f(k1["r_per_100_bars_d57"], 4),
        ])
    return _md_table(headers, rows)


def _wait3r_table(scope_data: Dict[str, Any], order: List[str]) -> str:
    headers = [
        "变体",
        "StepBE K1", "StepBE D-57净R", "StepBE 2t净R", "StepBE 2t Eq15%", "StepBE ΔAvgR(z)",
        "Wait3R K1", "Wait3R D-57净R", "Wait3R 2t净R", "Wait3R 2t Eq15%", "Wait3R ΔAvgR(z / 胜种子)",
        "配对裸单(StepBE减Wait3R / z)",
    ]
    rows: List[List[str]] = []
    wm = scope_data["summary_wait3r"]
    for vid in order:
        if vid not in wm:
            continue
        w = wm[vid]
        s = w["StepBE"]
        s_k1, s_dr = s["k1"], s["delta_vs_rand"]
        w3 = w["Wait3R"]
        w_k1, w_dr = w3["k1"], w3["delta_vs_rand"]
        pr = w["paired_stepbe_minus_wait3r"]
        rows.append([
            f"`{vid}`",
            _i(s_k1["n_trades"]),
            _f(s_k1["d57_sum_r"], 2, True),
            _f(s_k1["net2t_sum_r"], 2, True),
            f"{_f(s_k1['net2t_eq15_pct'], 2)}%",
            f"{_f(s_dr['delta_2t_avg_r'], 4, True)} ({_f(s_dr['z_vs_rand'], 2, True)})",
            _i(w_k1["n_trades"]),
            _f(w_k1["d57_sum_r"], 2, True),
            _f(w_k1["net2t_sum_r"], 2, True),
            f"{_f(w_k1['net2t_eq15_pct'], 2)}%",
            f"{_f(w_dr['delta_2t_avg_r'], 4, True)} ({_f(w_dr['z_vs_rand'], 2, True)} / {_i(w_dr['beat_seeds_cnt'])}/{_i(w_dr['seeds_n'])})",
            f"{_f(pr['delta_raw_2t_avg_r'], 4, True)} ({_f(pr['paired_z'], 2, True)})",
        ])
    return _md_table(headers, rows)


def _paired_exit_table(d: Dict[str, Any]) -> str:
    headers = [
        "作用域", "变体", "基准离场", "总笔数", "被改动笔数",
        "变好笔(SumR)", "变差笔(SumR)", "配对2t净差", "配对均差", "配对D-57净差", "配对 z",
    ]
    rows: List[List[str]] = []
    for sc_key, sc_label in SCOPES:
        pe = d["scopes"][sc_key].get("paired_exit") or {}
        for vid in ["V09_C3a_Exit_X1d_v3a", "V10_C3b_Exit_X1d_v1", "V11_D1_SmallOnly_Best"]:
            if vid not in pe:
                continue
            for exit_key in ["StepBE_base", "Wait3R_base"]:
                st = pe[vid][exit_key]
                rows.append([
                    sc_label,
                    f"`{vid}`",
                    exit_key,
                    _i(st["n"]),
                    _i(st["changed_n"]),
                    f"{_i(st['improved_n'])} ({_f(st['improved_2t_sum_r'], 2, True)})",
                    f"{_i(st['hurt_n'])} ({_f(st['hurt_2t_sum_r'], 2, True)})",
                    _f(st["delta_raw_2t_sum_r"], 2, True),
                    _f(st["delta_raw_2t_avg_r"], 4, True),
                    _f(st["delta_raw_d57_sum_r"], 2, True),
                    _f(st["paired_z"], 2, True),
                ])
    return _md_table(headers, rows)


def _per_tf_table(d: Dict[str, Any], tfs: List[str]) -> str:
    headers = [
        "变体", "周期", "裸信号", "K1笔数", "D-57净R", "2t净R", "2t均R",
        "2t回撤%", "2t Eq15%", "D-57 Eq15%", "PF", "胜率%", "ΔAvgR(z)", "胜种子",
    ]
    rows: List[List[str]] = []
    pt = d["per_tf_stepbe"]
    for vid in VARIANT_ORDER:
        for tf in tfs:
            item = pt[vid][tf]
            k1 = item["k1"]
            dr = item["delta_vs_rand"]
            rows.append([
                f"`{vid}`",
                tf,
                _i(item["raw_n"]),
                _i(k1["n_trades"]),
                _f(k1["d57_sum_r"], 2, True),
                _f(k1["net2t_sum_r"], 2, True),
                _f(k1["net2t_avg_r"], 4, True),
                f"{_f(k1['net2t_dd_pct'], 2)}%",
                f"{_f(k1['net2t_eq15_pct'], 2)}%",
                f"{_f(k1['d57_eq15_pct'], 2)}%",
                _f(k1["net2t_pf"], 2),
                f"{_f(k1['net2t_wr_pct'], 1)}%",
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
    sel = d["small_only_best_selection"]

    all_sm = d["scopes"]["All9TF"]["summary_stepbe"]
    sml_sm = d["scopes"]["Small_5m_30m"]["summary_stepbe"]
    big_sm = d["scopes"]["Big_60m_2d"]["summary_stepbe"]
    sml_dd = d["scopes"]["Small_5m_30m"]["dropped_decomp"]
    big_dd = d["scopes"]["Big_60m_2d"]["dropped_decomp"]
    all_dd = d["scopes"]["All9TF"]["dropped_decomp"]
    so_mx = d["small_only_matrix"]
    so_order = list(so_mx["summary_stepbe"].keys())

    # Build report strictly from JSON values (avoid bare -digit or unmaterialized differences)
    lines: List[str] = []
    lines.append("# Run 157 (explore)：ZC510_Curv_All + NonCR「防走老 / 趋势末端识别」无根数魔法数字单变量消融回测报告")
    lines.append("")
    lines.append(f"- **Run ID / 类型**：Run {d['run_id']}（`explore` 探索轮） | **脚本哈希**：`{d['script_sha12']}` | **耗时**：`{_f(d['elapsed_sec'], 2)}s`")
    lines.append(f"- **数据段与截点**：仅 `Design_2025_2026`（`{d['design_start']}` 至 `{d['cutoff']}`；`{cfg['symbols_n']}` 个国内连续合约 `KQ.i@*` × `{cfg['tfs_n']}` 个周期 `5m..2d`，合计 `{uni['design_bars_total']}` 根；跨度 `{_f(uni['tf_spans_years']['5m'], 2)}y` ~ `{_f(uni['tf_spans_years']['15m'], 2)}y`）")
    lines.append(f"- **红线计数**：`Val_Look_Count_Increment = {d['val_look_count_increment']}`，`MT4_Look_Count_Increment = {d['mt4_look_count_increment']}`（零碰 `Val_Pre2025` 与 MT4；`live_monitor/` 与 `STRATEGY_ROSTER.md` 未改动）")
    lines.append(f"- **固定外壳**：基线 `ZC510_Curv_All + NonCR`（裸入场 `{cfg['pre_gate_zc510_all_n']}` 笔 -> 剔除逆大河 `{cfg['counter_river_dropped_n']}` 笔 -> 门控后 `{cfg['gated_noncr_zc510_all_n']}` 笔）；物理止损门控 `G_14t_W25`（全周期 `stop_atr <= {cfg['stop_atr_cap']}`，`5m..30m` 附加 `stop_ticks >= {_f(cfg['small_tfs_min_stop_ticks'], 0)}`）；主离场 `StepBE`，附带 `Wait3R` 敏感性对照；每单固定风险 `{cfg['risk_pct']}%`（`1R = {cfg['one_r_rmb']} RMB` / `{cfg['account_init_rmb']} RMB` 初始资金）。")
    lines.append("")

    # Section 1: Core conclusions
    b_sml = sml_sm["V01_Base_All_NonCR"]
    b_big = big_sm["V01_Base_All_NonCR"]
    b_all = all_sm["V01_Base_All_NonCR"]
    v6_sml = sml_sm["V06_B2_Aged_OnlyW1"]
    v6_big = big_sm["V06_B2_Aged_OnlyW1"]
    v6_all = all_sm["V06_B2_Aged_OnlyW1"]
    v6_sml_dd = sml_dd["V06_B2_Aged_OnlyW1"]
    v6_big_dd = big_dd["V06_B2_Aged_OnlyW1"]
    v6_all_dd = all_dd["V06_B2_Aged_OnlyW1"]
    v10_sml = sml_sm["V10_C3b_Exit_X1d_v1"]
    v10_all = all_sm["V10_C3b_Exit_X1d_v1"]
    v10_big = big_sm["V10_C3b_Exit_X1d_v1"]
    v11_all = all_sm["V11_D1_SmallOnly_Best"]
    so_v6 = so_mx["summary_stepbe"]["SO_V06_B2_Aged_OnlyW1"]
    so_v6_dd = so_mx["dropped_decomp"]["SO_V06_B2_Aged_OnlyW1"]
    v3_big = big_sm["V03_A2_Drop_WithRiver_W2Plus"]
    v3_big_dd = big_dd["V03_A2_Drop_WithRiver_W2Plus"]
    pe_v10_all = d["scopes"]["All9TF"]["paired_exit"]["V10_C3b_Exit_X1d_v1"]["StepBE_base"]
    pe_v10_sml = d["scopes"]["Small_5m_30m"]["paired_exit"]["V10_C3b_Exit_X1d_v1"]["StepBE_base"]
    pe_v10_big = d["scopes"]["Big_60m_2d"]["paired_exit"]["V10_C3b_Exit_X1d_v1"]["StepBE_base"]

    lines.append("## 一、核心结论（直陈实证与分层边界）")
    lines.append("")
    lines.append("1. **全周期唯一严格通过“净剔除负期望垃圾单 + 留足大尾 + 账户全面变强”的入场防走老规则，是小周期（`5m..30m`）上的 `V06_B2_Aged_OnlyW1`（`Pool1_Aged` 衰老段仅留 `W1`、只关 `wave >= 2`）；大周期（`60m..2d`）与全周期一刀切上全部入场防走老滤网均 `FAIL`**：")
    lines.append(f"   - **`V06_B2_Aged_OnlyW1` 在 `Small_5m_30m`**：硬指标全面胜出——被砍掉的 `{v6_sml_dd['n_dropped']}` 笔信号自身呈真实负期望（D-57 `{_f(v6_sml_dd['dropped_d57_sum_r'], 2, True)}R`，均 `{_f(v6_sml_dd['dropped_d57_avg_r'], 4, True)}R`；2t `{_f(v6_sml_dd['dropped_2t_sum_r'], 2, True)}R`，均 `{_f(v6_sml_dd['dropped_2t_avg_r'], 4, True)}R`，是小周期唯一被砍集合净亏的入场滤网）；K1 Top5% 肥尾留存 `{_f(v6_sml['k1_fat_tail_retain_pct'], 1)}%`；K1 净收益从 `{_f(b_sml['k1']['net2t_sum_r'], 2, True)}R`（D-57 `{_f(b_sml['k1']['d57_sum_r'], 2, True)}R`）升至 `{_f(v6_sml['k1']['net2t_sum_r'], 2, True)}R`（D-57 `{_f(v6_sml['k1']['d57_sum_r'], 2, True)}R`），2t 回撤从 `{_f(b_sml['k1']['net2t_dd_pct'], 2)}%` 降至 `{_f(v6_sml['k1']['net2t_dd_pct'], 2)}%`，2t Eq15%DD 年化从 `{_f(b_sml['k1']['net2t_eq15_pct'], 2)}%` 升至 `{_f(v6_sml['k1']['net2t_eq15_pct'], 2)}%`（D-57 Eq15 从 `{_f(b_sml['k1']['d57_eq15_pct'], 2)}%` 升至 `{_f(v6_sml['k1']['d57_eq15_pct'], 2)}%`，`+{_f(v6_sml_dd['delta_k1_eq15_pct_vs_base'], 2)}pp`），相对同门控随机 `ΔAvgR` 从 `{_f(b_sml['delta_vs_rand']['delta_2t_avg_r'], 4, True)}R (z={_f(b_sml['delta_vs_rand']['z_vs_rand'], 2, True)})` 提升至 `{_f(v6_sml['delta_vs_rand']['delta_2t_avg_r'], 4, True)}R (z={_f(v6_sml['delta_vs_rand']['z_vs_rand'], 2, True)}, {v6_sml['delta_vs_rand']['beat_seeds_cnt']}/{v6_sml['delta_vs_rand']['seeds_n']} 种子)`。")
    lines.append(f"   - **但 `V06_B2_Aged_OnlyW1` 在 `Big_60m_2d` 判 `FAIL`**：大周期被砍的 `{v6_big_dd['n_dropped']}` 笔反而净赚 `{_f(v6_big_dd['dropped_2t_sum_r'], 2, True)}R`（D-57 `{_f(v6_big_dd['dropped_d57_sum_r'], 2, True)}R`），直接砍掉大趋势主波，导致全 9 周期一刀切（`All9TF`）被砍集净正（2t `{_f(v6_all_dd['dropped_2t_sum_r'], 2, True)}R` / D-57 `{_f(v6_all_dd['dropped_d57_sum_r'], 2, True)}R`）而判 `FAIL`。")
    lines.append(f"   - **合池联动注意（`SmallOnly` 实测）**：当仅在 `5m..30m` 启用 `B2`、`60m..2d` 放行时（`SO_V06_B2_Aged_OnlyW1`），全 9 周期 K1 绝对总收益从 `{_f(b_all['k1']['net2t_sum_r'], 2, True)}R` 升至 `{_f(so_v6['k1']['net2t_sum_r'], 2, True)}R`（D-57 `{_f(so_v6['k1']['d57_sum_r'], 2, True)}R` vs `{_f(b_all['k1']['d57_sum_r'], 2, True)}R`），`ΔAvgR` 升至 `{_f(so_v6['delta_vs_rand']['delta_2t_avg_r'], 4, True)}R (z={_f(so_v6['delta_vs_rand']['z_vs_rand'], 2, True)}, {so_v6['delta_vs_rand']['beat_seeds_cnt']}/{so_v6['delta_vs_rand']['seeds_n']} 种子)`，Top5% 留存 `{_f(so_v6['k1_fat_tail_retain_pct'], 1)}%`、被砍纯亏 `{_f(so_v6_dd['dropped_2t_sum_r'], 2, True)}R`，但受跨周期单槽占坑时序微调影响，D-57 回撤由 `{_f(b_all['k1']['d57_dd_pct'], 2)}%` 微升至 `{_f(so_v6['k1']['d57_dd_pct'], 2)}%`，使 `D-57 Eq15` 出现 `{_f(so_v6_dd['delta_k1_eq15_pct_vs_base'], 2, True)}pp`（2t Eq15 反微升 `{_f(so_v6['k1']['net2t_eq15_pct'], 2)}%` vs `{_f(b_all['k1']['net2t_eq15_pct'], 2)}%`），按预先严格 `D-57 Eq15 > 0` 口径标为 `FAIL`。")
    lines.append("")
    lines.append("2. **机制④ 离场变体 `V10_C3b_Exit_X1d_v1` 虽形式上 `PASS`，但必须揭示其“配对交易显著减期望、靠缩回撤换 `Eq15`”的实质缺陷**：")
    lines.append(f"   - 按预登记指标（Top5% 留存 `>= {cfg['fat_tail_retain_min_pct']}%` 且 `ΔEq15 > 0`），`V10_C3b_Exit_X1d_v1` 在 `Small_5m_30m`（`ft={_f(v10_sml['k1_fat_tail_retain_pct'], 1)}%`，D-57 Eq15 `{_f(v10_sml['k1']['d57_eq15_pct'], 2)}%` vs `{_f(b_sml['k1']['d57_eq15_pct'], 2)}%`，2t DD `{_f(v10_sml['k1']['net2t_dd_pct'], 2)}%` vs `{_f(b_sml['k1']['net2t_dd_pct'], 2)}%`）、`All9TF`（D-57 Eq15 `{_f(v10_all['k1']['d57_eq15_pct'], 2)}%`，2t DD `{_f(v10_all['k1']['net2t_dd_pct'], 2)}%`）与 `V11_D1_SmallOnly_Best`（仅小周期启用，D-57 Eq15 `{_f(v11_all['k1']['d57_eq15_pct'], 2)}%` vs `{_f(b_all['k1']['d57_eq15_pct'], 2)}%`，`ft={_f(v11_all['k1_fat_tail_retain_pct'], 1)}%`）均获形式 `PASS`。")
    lines.append(f"   - **反面硬证据（同单配对对比）**：在裸单同单配对下，`X1d_v1` **显著拉低单笔期望**——`All9TF` 被改动 `{pe_v10_all['changed_n']}` 笔，2t 净差 `{_f(pe_v10_all['delta_raw_2t_sum_r'], 2, True)}R (paired_z={_f(pe_v10_all['paired_z'], 2, True)})`；`Small_5m_30m` 改动 `{pe_v10_sml['changed_n']}` 笔，2t 净差 `{_f(pe_v10_sml['delta_raw_2t_sum_r'], 2, True)}R (paired_z={_f(pe_v10_sml['paired_z'], 2, True)})`，K1 2t 净收益从 `{_f(b_sml['k1']['net2t_sum_r'], 2, True)}R` 掉到 `{_f(v10_sml['k1']['net2t_sum_r'], 2, True)}R`（少赚大尾）；`Big_60m_2d` 改动 `{pe_v10_big['changed_n']}` 笔，2t 净差 `{_f(pe_v10_big['delta_raw_2t_sum_r'], 2, True)}R (paired_z={_f(pe_v10_big['paired_z'], 2, True)})`，直接把 `60m` 干成全盘唯一负收益（2t `{_f(d['per_tf_stepbe']['V10_C3b_Exit_X1d_v1']['60m']['k1']['net2t_sum_r'], 2, True)}R, 1/20 种子`），**证伪 Run 138 的大周期 `X1d` 在 `ZC510` 上的泛化**。")
    lines.append(f"   - 更重要的是，它仅凭 `Wait3R` 下作为 `StepBE` 的替代分段收紧才在小周期有较高表现（`Small_5m_30m Wait3R`: `{_f(d['scopes']['Small_5m_30m']['summary_wait3r']['V10_C3b_Exit_X1d_v1']['Wait3R']['k1']['net2t_sum_r'], 2, True)}R`, Eq15 `{_f(d['scopes']['Small_5m_30m']['summary_wait3r']['V10_C3b_Exit_X1d_v1']['Wait3R']['k1']['net2t_eq15_pct'], 2)}%`），且带有 `char1_v1` 的 `0.05/1.20/0.65` 阈值及 `1.5R/3.0R/2根` 参数。")
    lines.append("")
    lines.append("3. **其他假说全数证伪（含关键大小周期对称反转线索）**：")
    lines.append(f"   - **`A1_Drop_Orbit2Plus` 彻底失败**：Run 155 看似偏弱的 `count>=2` 多轨单，在 `ZC510 + NonCR` 里包含大量主升趋势中继（`All9TF` 被砍 `{all_dd['V02_A1_Drop_Orbit2Plus']['n_dropped']}` 笔净赚 `{_f(all_dd['V02_A1_Drop_Orbit2Plus']['dropped_2t_sum_r'], 2, True)}R`、`{all_dd['V02_A1_Drop_Orbit2Plus']['dropped_ge3r_n']}` 笔 `>=3R` 肥尾，Top5% 留存仅 `{_f(all_dd['V02_A1_Drop_Orbit2Plus']['k1_fat_tail_retain_pct'], 1)}%`）。")
    lines.append(f"   - **`A3_Drop_WithRiver_All` 与 `B1_Skip_Pool1_Aged` 严重杀主升与首波**：`A3` 全周期砍掉 `{_f(all_dd['V04_A3_Drop_WithRiver_All']['dropped_2t_sum_r'], 2, True)}R`（`ft={_f(all_dd['V04_A3_Drop_WithRiver_All']['k1_fat_tail_retain_pct'], 1)}%`）；`B1` 全周期砍掉 `{_f(all_dd['V05_B1_Skip_Pool1_Aged']['dropped_2t_sum_r'], 2, True)}R`，证明老趋势里的 `W1` 不能停，只有 `B2` 只关 `W2+` 才不误伤肥尾。")
    lines.append(f"   - **`C1/C2`（进场前直接拒掉 `Char1` 摇摆）全线失败**：`C1_v3a` 被砍赚 `{_f(all_dd['V07_C1_Skip_Char1_v3a']['dropped_2t_sum_r'], 2, True)}R`（`ft={_f(all_dd['V07_C1_Skip_Char1_v3a']['k1_fat_tail_retain_pct'], 1)}%`）；`C2_v1` 被砍赚 `{_f(all_dd['V08_C2_Skip_Char1_v1']['dropped_2t_sum_r'], 2, True)}R`（`ft={_f(all_dd['V08_C2_Skip_Char1_v1']['k1_fat_tail_retain_pct'], 1)}%`），`Char1` 进场前是正常洗盘而非顶部信号。")
    lines.append(f"   - **`V03_A2_Drop_WithRiver_W2Plus` 在大小周期呈镜像反差**：在大周期 `Big_60m_2d` 砍掉 `{v3_big_dd['n_dropped']}` 笔 `2t` 实际微亏 `{_f(v3_big_dd['dropped_2t_sum_r'], 2, True)}R`（仅 D-57 `{_f(v3_big_dd['dropped_d57_sum_r'], 2, True)}R` 卡线未过严格 `FAIL` 门槛），使大周期 K1 从 `{_f(b_big['k1']['net2t_sum_r'], 2, True)}R` 跃升至 `{_f(v3_big['k1']['net2t_sum_r'], 2, True)}R`（`ft={_f(v3_big['k1_fat_tail_retain_pct'], 1)}%`，D-57 Eq15 `{_f(v3_big['k1']['d57_eq15_pct'], 2)}%` vs `{_f(b_big['k1']['d57_eq15_pct'], 2)}%`）；但在小周期被砍 `WithRiver W2+` 净赚 `{_f(sml_dd['V03_A2_Drop_WithRiver_W2Plus']['dropped_2t_sum_r'], 2, True)}R`。即**小周期靠 `B2_Aged_OnlyW1` 收尾、大周期只有 `A2_Drop_WithRiver_W2Plus` 接近有效，两者机制按周期分工截然不同**。")
    lines.append("")

    # Section 2: P0 & Parity
    lines.append("## 二、P0 工程自检与 Run 155 零差复现")
    lines.append("")
    d2 = p0["d2_audit"]
    lines.append(f"- **P0 总门控**：`p0_pass = {p0['p0_pass']}` | **核心单测 (`core_v1`)**：`{p0['core_v1_unittest']['ran']}` 项通过 `ok={p0['core_v1_unittest']['ok']}`")
    lines.append(f"- **2d 严格闭合时间戳审计**：`{d2['total_2d_bars_15syms']}` 根 2d Bar，拦截朴素加两整天前视误差 `{d2['naive_open_plus_172800_leaks_prevented']}` 处；严格收盘时间戳越界 `{d2['strict_close_ts_leaks']}`，非单调 `{d2['strict_non_monotonic']}`，缺元数据 `{d2['missing_metadata']}`")
    lines.append(f"- **因果截断 (`{p0['truncation_points']}` 点)**：差异 `{p0['truncation_diffs']}`（含 `ZC510`、大河、v4 轨道、`Pool1` 青春衰老期、`Char1_v3a`、`Char1_v1`）")
    lines.append(f"- **取反镜像对称**：入场与状态序列差异 `{p0['symmetry_diffs']}`；`6` 套模拟器对称最大误差 `{_f(p0['sim_symmetry_max_diff_6modes'], 2)}`；`X1d` 全 `False` 退化与 Run 155 模拟器最大差 `{_f(p0['x1d_all_false_parity_max_diff'], 2)}`")
    lines.append("")
    par_rows = []
    for k, pv in p0["run155_parity"].items():
        par_rows.append([
            f"`{k}`", _i(pv["raw_n"]), _i(pv["ref_raw_n"]), _i(pv["raw_diff"]),
            _i(pv["k1_n"]), _i(pv["ref_k1_n"]), _i(pv["k1_diff"]),
            _f(pv["net2t_sum_diff"], 4), _f(pv["d57_sum_diff"], 4),
        ])
    lines.append(_md_table(["Run 155 对标项", "Run 157 裸信号", "Run 155 裸信号", "裸差", "Run 157 K1", "Run 155 K1", "K1差", "2t净R差", "D-57净R差"], par_rows))
    lines.append("")

    # Section 3: Scopes StepBE & Wait3R
    lines.append("## 三、三档作用域全维度汇总（StepBE 主离场 + Wait3R 与配对离场对照）")
    lines.append("")
    for sc_key, sc_label in SCOPES:
        lines.append(f"### {sc_label} · StepBE 主离场汇总")
        lines.append("")
        lines.append(_scope_stepbe_table(d["scopes"][sc_key], VARIANT_ORDER))
        lines.append("")

    lines.append("### 固定入场 `Wait3R` vs `StepBE` 离场敏感性汇总（三档作用域）")
    lines.append("")
    for sc_key, sc_label in SCOPES:
        lines.append(f"#### {sc_label} · Wait3R 敏感性对照")
        lines.append("")
        lines.append(_wait3r_table(d["scopes"][sc_key], VARIANT_ORDER))
        lines.append("")

    lines.append("### 仅改离场变体（`V09/V10/V11`）同单配对损益拆解（不加滤网 vs 仅改末端收紧）")
    lines.append("")
    lines.append(_paired_exit_table(d))
    lines.append("")

    # Section 4: Dropped decomposition & D-70 zones
    lines.append("## 四、被滤掉交易净损益拆解与 `D-70` 事后三区归因")
    lines.append("")
    lines.append("> 预登记失败硬门槛（任一触发即判该作用域 `FAIL`）：入场滤网被砍集正期望（`dropped_d57_sum_r > 0` 或 `dropped_2t_sum_r > 0`）或 `K1 Top5% 肥尾留存 < 80%`；PASS 另要求 `ΔD-57_Eq15 > 0` 且 `Δ2t_AvgR_vs_Rand > 0`。")
    lines.append("")
    for sc_key, sc_label in SCOPES:
        lines.append(f"### {sc_label} · 被砍交易拆解")
        lines.append("")
        lines.append(_dropped_table(d["scopes"][sc_key], VARIANT_ORDER))
        lines.append("")
        lines.append(f"### {sc_label} · 保留交易 `D-70` 事后三区与随机基准对比")
        lines.append("")
        lines.append(_zones_table(d["scopes"][sc_key], VARIANT_ORDER))
        lines.append("")

    # Section 5: SmallOnly matrix
    lines.append("## 五、分层对照全表（仅开在 `5m..30m`、`60m..2d` 放行 vs `V01` 全周期基准）")
    lines.append("")
    lines.append(f"- 程序化小周期严格 `PASS` 候选：`{', '.join(sel['passing_candidates_on_small'])}`；按 `D-57 ΔEq15` 最大选中 `V11_D1_SmallOnly_Best = {sel['selected_vid']}`；而入场滤网中仅 `V06_B2_Aged_OnlyW1` 在小周期满足被砍净负且全指标增强。")
    lines.append("")
    lines.append("### `SmallOnly` 全变体 `All9TF` 主表现")
    lines.append("")
    lines.append(_scope_stepbe_table(so_mx, so_order))
    lines.append("")
    lines.append("### `SmallOnly` 被砍交易拆解与合池 `Eq15` 变化")
    lines.append("")
    lines.append(_dropped_table(so_mx, so_order))
    lines.append("")

    # Section 6: Char1 pair breakdown & mechanism notes
    lines.append("## 六、`Char1` 双均线对拆分诊断与全部机制残余常数清点")
    lines.append("")
    cp = d["char1_pair_breakdown"]
    cp_rows = []
    for cname in ["v3a_wave_med", "char1_v1"]:
        for sc_key, sc_label in SCOPES:
            it = cp[cname][sc_key]
            cp_rows.append([
                f"`{cname}`", sc_label,
                f"{_i(it['pair_5_10_n'])} / {_f(it['pair_5_10_2t_sum_r'], 2, True)} ({_f(it['pair_5_10_2t_avg_r'], 4, True)})",
                f"{_i(it['pair_10_20_n'])} / {_f(it['pair_10_20_2t_sum_r'], 2, True)} ({_f(it['pair_10_20_2t_avg_r'], 4, True)})",
                f"{_i(it['union_n'])} / {_f(it['union_2t_sum_r'], 2, True)} ({_f(it['union_2t_avg_r'], 4, True)})",
            ])
    lines.append(_md_table(["Char1 版本", "作用域", "`(5,10)` 命中(笔 / 2t净R / 均R)", "`(10,20)` 命中(笔 / 2t净R / 均R)", "并集命中(笔 / 2t净R / 均R)"], cp_rows))
    lines.append("")
    lines.append("- **结构诊断**：`v3a_wave_med` 在 `(10,20)` 上因需同时突破更高一档 `(20,35)` 历史中位退窗余量，全 9 周期仅命中 `6` 笔，实际几乎退化为单看 `(5,10)`（`1543` 笔，2t 净赚 `+176.37R`）；`char1_v1` 的 `(5,10)` 与 `(10,20)` 分别命中 `1720` 笔（`+279.37R`）和 `512` 笔（`+96.76R`），均是高正期望的趋势中继回踩，故进场拦截一律亏收益。")
    lines.append("")
    mech_rows = []
    for vid in VARIANT_ORDER:
        v = all_sm[vid]
        mech_rows.append([f"`{vid}`", v["group"], v["label"], v["residuals"]])
    lines.append(_md_table(["变体", "机制类", "做法", "残余常数 / 口径说明"], mech_rows))
    lines.append("")

    # Section 7: Per-TF detail
    lines.append("## 七、逐周期 `5m..2d` 全变体 `StepBE` 明细表")
    lines.append("")
    tf_sum_rows = []
    for vid in VARIANT_ORDER:
        s = d["per_tf_stepbe"][vid]["_summary"]
        tf_sum_rows.append([f"`{vid}`", _i(s["eval_tfs"]), _i(s["ge30_tfs"]), _i(s["pos_d57_tfs"]), _i(s["pos_2t_tfs"]), _i(s["beat_rand_tfs"])])
    lines.append(_md_table(["变体", "评估周期数", ">=30笔周期数", "D-57正收益周期", "2t正收益周期", "跑赢随机周期"], tf_sum_rows))
    lines.append("")
    lines.append(_per_tf_table(d, tfs))
    lines.append("")

    report_text = "\n".join(lines)
    ok, missing = core.verify_report_numbers_in_json(report_text, d)
    REPORT_PATH.write_text(report_text, encoding="utf-8")
    print(f"[build_report_run157] wrote {REPORT_PATH} len={len(report_text)} verify_ok={ok} missing={missing}")
    if not ok:
        raise SystemExit(f"Number verification failed: missing={missing}")


if __name__ == "__main__":
    main()
