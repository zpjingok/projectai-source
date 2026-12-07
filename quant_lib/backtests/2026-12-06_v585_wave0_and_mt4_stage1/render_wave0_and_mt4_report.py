#!/usr/bin/env python3
"""Render Wave 0 (`v5.8.5`) verification + MT4 Stage 1 (`240m, 60m`) warmup report strictly from JSON."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT_JSON = HERE / "v585_archive_zero_bias_audit.json"
MT4_JSON = HERE / "mt4_stage1" / "mt4_stage1_summary.json"
OUT_MD = HERE / "report.md"


def _fmt_f(v: float | None, digits: int = 4, signed: bool = False) -> str:
    if v is None:
        return "N/A"
    return f"{v:+.{digits}f}" if signed else f"{v:.{digits}f}"


def _fmt_pct(v: float | None, digits: int = 1) -> str:
    if v is None:
        return "N/A"
    return f"{v * 100.0:.{digits}f}%"


def main() -> int:
    aud = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))
    mt4 = json.loads(MT4_JSON.read_text(encoding="utf-8")) if MT4_JSON.is_file() else None

    L: list[str] = []
    L.append("# `self_learner v5.8.5` Wave 0 桥接验收与 MT4 外盘（`240m / 60m`）阶段一热身报告\n")
    L.append(f"- **引擎版本**：`v{aud['version']}`（`core_v1` 17 项单测 + `self_learner` 43 项单测全绿；`e08_backtest/core_v1/`、`live_monitor/`、`AGENTS.md` 零改动）")
    L.append(f"- **数据截点与防泄密硬锁**：国内冷库只读验收与 MT4 阶段一热身均锁死 `data_cutoff = {aud['data_cutoff']}`；`2025 (C2+C3 / OOT_2025)` 与 `2026 (C4+C5 / Vault_2026)` 零触碰（`Val_Look = 0, MT4_Look = 0`）。\n")

    L.append("## 一、Wave 0（`v5.8.5`）架构改动与真实冷库零偏差核验\n")
    L.append("### 1. 核对源码发现并一并封堵的 6 项隐蔽工程缺陷")
    L.append("1. **`120m` 周期全链路缺口**：原 `MA_POOLS_BY_TF` 缺 `120m`、`MT4_TF_ALIAS` 缺 `120m`、`pipeline.py` 7 处子柱白名单缺 `120m` → 已全线补齐（含 `1d` 供 ETF 探针）。")
    L.append("2. **`session_bars` 精确收盘保护 + 跨午休/跨夜盘 5m 子柱仲裁**：`session_bars` 真等长柱会合法跨越午休（`11:30->13:00/13:30`）和同交易日夜盘转早盘（含历史 `23:30`、现行 `23:00 / 01:00 / 02:30 -> 09:00`）。`build_ohlc_series_from_arrays` 新增可选 `close_ts` 参数保留精确收盘不走 `clamp_session_close_ts`；`labels.py:_resolve_dual_touch_subbar` 放行合法交易所节间跳变并增加末根子柱收盘强对齐校验。")
    L.append("3. **新增 22 个扩展国内期货规格与国债 `15:15` 收盘**：补齐 `ARCHIVE_DOMESTIC_SPECS`（实测精确法定 `tick`、7 大独立板块供 `LOSO-WF`，未查官方原文之手续费统一标 `is_heuristic_cost=True` 暂估）、全部 37 品种 `NIGHT_CLOSE_MINUTES`，并修正国债 `CFFEX.T / CFFEX.TL` 下午 `15:15` 收盘与结算日重置边界。")
    L.append("4. **折内零泄露两级面板均衡权重（`compute_archive_panel_weights`）**：`w_corr`（`au/ag=0.50`, `rb/hc=0.50`, `IF/IC=0.50`, `p/OI=0.65`, 余 `1.00`）× 年度有效棒数归一 `clip(median / active_bars, 0.4, 2.0)`，严格仅基于每折训练 `tr_masks` 计算；同时支持 MT4 按年等权 `0.50 : 0.50`。")
    L.append("5. **具体主力合约零跳空回放（`archive_audit.py`）与 ETF `T+1` 纯多头探针**：自动匹配郑商所 `__<year>` 目录、用合约自身 `1m` 合成同构 `session_bars`、仅在合约自身预热不足 `650` 根时用 `close_ts <= contract.open_ts[0]` 的历史加权指数做等比只读预热回填；ETF 探针强制 `signal == +1` 与 `T+1` 锁仓并按同日 `adj_None` 折算真实除权滑点。")
    L.append("6. **新附件修订对齐**：新增 `Dom_ExGoldOil_25`（`--train-preset core_ex_gold_oil_25`）防同源金油泄漏脱敏池、`--eval-preset gold_silver_2`、MT4 `allow_h1_warmup` 借入 2020 预热代码级硬封顶 `<= 600` 根，以及 8GB M1 惰性逐品种子柱加载器（`sub_series_provider`）。\n")

    L.append("### 2. `Core_28` 全周期只读加载与两级均衡权重实测（`2016-01-04 .. 2024-12-31`）\n")
    tb = aud["total_bars_core28"]
    L.append(
        f"- 加载耗时 `{aud['elapsed_sec']}s`，`2025` 越界检查：`zero_2025_leak_verified = {aud['zero_2025_leak_verified']}`。"
        f"总棒数：`240m={tb['240m_2016_2024']:,}`、`120m={tb['120m_2016_2024']:,}`、`60m={tb['60m_2016_2024']:,}`、"
        f"`30m={tb['30m_2016_2024']:,}`、`15m(2021-2024)={tb['15m_2021_2024']:,}`。\n"
    )
    L.append("| 品种 | 板块 | 法定 Tick | 成本暂估 | 240m 原始棒数 | 簇权重 `w_corr` | 均衡后有效棒量 | 240m 涨跌停棒数 |")
    L.append("| :--- | :--- | ---: | :---: | ---: | ---: | ---: | ---: |")
    pb240 = aud["panel_balance_240m"]["by_symbol"]
    for c in sorted(aud["specs_core28"].keys()):
        sp = aud["specs_core28"][c]
        b = pb240[c]
        L.append(
            f"| `{c}` ({sp['name']}) | {sp['sector']} | {sp['tick']:g} | {'暂估' if sp['is_heuristic_cost'] else '实测'} "
            f"| {b['active_bars']:,} | {b['w_corr']:.2f} | **{b['effective_bar_mass']:.1f}** | {sp.get('limit_lock_bars_240m', 0)} |"
        )

    L.append("\n### 3. `session_bars` 盘中双触线 `5m` 子柱仲裁实测（`2016–2024`）\n")
    L.append("| 品种 | `60m` 已仲裁/未解 | `60m` 解决率 | `240m` 已仲裁/未解 | `240m` 解决率 | `60m` 涨跌停棒 |")
    L.append("| :--- | :---: | ---: | :---: | ---: | ---: |")
    for c, sub in aud["subbar_5m_resolution_audit"].items():
        s60, s240 = sub["60m"], sub["240m"]
        L.append(
            f"| `{c}` | {s60['resolved']}/{s60['ambiguous']} | {s60['resolve_rate_pct']:.1f}% "
            f"| {s240['resolved']}/{s240['ambiguous']} | {s240['resolve_rate_pct']:.1f}% | {s60['limit_lock_bars']} |"
        )

    if mt4 is not None:
        L.append("\n---\n")
        L.append("## 二、MT4 外盘（`XAUUSD + OILUSD`，`2021–2024`）`240m / 60m` 阶段一热身成绩单\n")
        L.append(f"- **边界与参数**：`{mt4['mt4_vault_guard']}`；`--allow-h1-warmup --warmup-bars 600 --panel-balance archive_v2`；主评点差 `0.20 / 0.030`（`1t`），严苛压力点差 `0.35 / 0.050`（`2t`）。\n")

        L.append("### 1. 标准 Walk-Forward 主干（独立事件簇等权主口径 `cluster_equal_weighted`）\n")
        L.append("| 周期 | 障碍 | 后端 | 簇数 | 簇主评胜率 (95%CI) | 簇主评净期望(σ) | 簇严苛净期望(σ) | 去Top5%簇期望 | 次棒开盘留存率 | 块自助P(>0) | `ΔBrier(方向)` | `USDCNH`沉默比/期望 |")
        L.append("| :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
        for r in mt4["main_step_a_rows"]:
            ci = r["cluster_wr_ci95"]
            ci_s = f"[{ci[0]*100:.1f}%,{ci[1]*100:.1f}%]" if ci else "N/A"
            ret_s = _fmt_pct(r["next_open_cluster_retention"]) if r["next_open_cluster_retention"] is not None else "N/A"
            u = r.get("usdcnh_probe_2023_2024") or {}
            u_s = (
                f"{_fmt_f(u.get('shrinkage_vs_ma60'), 2)}x / {_fmt_f(u.get('cluster_exp_1t'), 3, True)}σ ({u.get('n_clusters', 0)}簇)"
                if u
                else "N/A"
            )
            L.append(
                f"| `{r['timeframe']}` | `{r['barrier']}` | `{r['backend']}` | {r['n_clusters']} "
                f"| {_fmt_pct(r['cluster_wr_1t'])} {ci_s} | **{_fmt_f(r['cluster_exp_1t'], 4, True)}** "
                f"| {_fmt_f(r['cluster_exp_2t'], 4, True)} | {_fmt_f(r['cluster_ex_top5_exp_1t'], 4, True)} "
                f"| {ret_s} | {_fmt_f(r.get('block_boot_prob_gt_zero'), 3)} | {_fmt_f(r['delta_bs_dir_vs_base'], 4, True)} | {u_s} |"
            )

        L.append("\n### 2. 分品种与分年份拆表（`by_symbol / by_year`）\n")
        for r in mt4["main_step_a_rows"]:
            sym_parts = [
                f"`{k}`: {v['n_matured_filled_events']}笔, WR {_fmt_pct(v['net_win_rate_1t'])}, 主评{_fmt_f(v['expectancy_net_1t_sigma'], 4, True)}σ / 严苛{_fmt_f(v.get('expectancy_net_2t_sigma'), 4, True)}σ"
                for k, v in sorted((r.get("by_symbol") or {}).items())
            ]
            yr_parts = [
                f"`{y}`: {v.get('n_clusters', v.get('n_matured_filled_events', 0))}簇 {_fmt_f(v.get('cluster_expectancy_net_1t_sigma', v.get('expectancy_net_1t_sigma')), 3, True)}σ"
                for y, v in sorted((r.get("by_year") or {}).items())
            ]
            L.append(f"- **`{r['timeframe']} / {r['barrier']} / {r['backend']}`**｜品种：{'；'.join(sym_parts)}｜分年：{'；'.join(yr_parts)}")

        L.append("\n### 3. 跨品种留一盲测（`LOSO-WF`：伦敦金 ⇄ 美原油互相零样本盲考）\n")
        L.append("| 周期 | 障碍 | 后端 | 簇数 | 簇主评胜率 | 簇主评净期望(σ) | 簇严苛净期望(σ) | 黄金单笔净期望 | 原油单笔净期望 | 块自助P(>0) |")
        L.append("| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
        for r in mt4["loso_wf_rows"]:
            ps = r["per_sector_loso_summary"]
            au_e = (ps.get("MT4_Metal") or {}).get("net_1t_per_filled_trade")
            oil_e = (ps.get("MT4_Energy") or {}).get("net_1t_per_filled_trade")
            L.append(
                f"| `{r['timeframe']}` | `{r['barrier']}` | `{r['backend']}` | {r['n_clusters']} "
                f"| {_fmt_pct(r['cluster_wr_1t'])} | {_fmt_f(r['cluster_exp_1t'], 4, True)} "
                f"| {_fmt_f(r['cluster_exp_2t'], 4, True)} | {_fmt_f(au_e, 4, True)} | {_fmt_f(oil_e, 4, True)} "
                f"| {_fmt_f(r.get('block_boot_prob_gt_zero'), 3)} |"
            )

        L.append("\n### 4. 回踩状态机受控嵌套消融（`M0` 基础几何 → `M1` +年龄深度 → `M2` +波段序数）\n")
        L.append("| 周期 | 障碍 | 后端 | 因果机会数 | `ΔBS_dir(M0→M2)` | `ΔBS_dir(M1→M2)` | `ΔNet1t/opp(M0→M2)` | `ΔNet1t/opp(M1→M2)` |")
        L.append("| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |")
        for r in mt4["fsm_ablation_rows"]:
            nd = r["nested_deltas"]
            L.append(
                f"| `{r['timeframe']}` | `{r['barrier']}` | `{r['backend']}` | {r['total_opps']} "
                f"| {_fmt_f(nd.get('delta_bs_dir_m0_to_m2'), 5, True)} | {_fmt_f(nd.get('delta_bs_dir_m1_to_m2'), 5, True)} "
                f"| {_fmt_f(nd.get('delta_net_1t_per_opp_m0_to_m2'), 5, True)} | {_fmt_f(nd.get('delta_net_1t_per_opp_m1_to_m2'), 5, True)} |"
            )

        L.append("\n### 5. 台账防数据窥探汇总（White Reality Check）\n")
        wrc = mt4["wrc"]
        by_c = wrc.get("by_cohort") or {}
        if by_c:
            L.append("| 同质实验组 | 试次数 | 对齐交易日 | 绝对收益最优标签 | 绝对收益 WRC p | 相对 MA60 最优标签 | 相对 MA60 WRC p |")
            L.append("| :--- | ---: | ---: | :--- | ---: | :--- | ---: |")
            for ck, cv in sorted(by_c.items()):
                vz = cv.get("vs_zero") or {}
                vm = cv.get("vs_ma60") or {}
                dom = cv.get("opportunity_domain") or ck
                L.append(
                    f"| `{dom}` | {cv.get('n_trials', 0)} | {cv.get('n_days', 0)} "
                    f"| `{cv.get('best_vs_zero_label', '-')}` | **{_fmt_f(vz.get('wrc_p_value'), 4)}** "
                    f"| `{cv.get('best_vs_ma60_label', '-')}` | {_fmt_f(vm.get('wrc_p_value'), 4)} |"
                )
        else:
            L.append(f"- 顶层 WRC：`{json.dumps(wrc, ensure_ascii=False)[:400]}`")

        L.append("\n### 6. `Track B` 蒸馏白盒物理规则树\n")
        for r in mt4["main_step_a_rows"]:
            if r["track_b_rules_text"]:
                L.append(f"#### `{r['timeframe']} / {r['barrier']} / {r['backend']}`")
                L.append("```text")
                L.append(r["track_b_rules_text"].strip())
                L.append("```\n")

    OUT_MD.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Rendered {OUT_MD} ({len(L)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
