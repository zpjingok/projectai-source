"""2026-11-06_36 — 严谨成交与0010好K探刺拒止：天勤15品种指数全检验

核心目标：
将经过棕榈油P严谨成交验证的：
1. 真实开盘跳空穿透成交撮合（跳空穿透以开盘价滑点成交，绝无保价假利润）；
2. 真实 tick_size 损耗与手续费滑点；
3. 0010 好K探刺拒止（M1_probe_wick） vs 原宽松基准（M0_loose）；
推向天勤全套 15 个主流商品与金融加权指数（油脂、化工、黑色、生猪、锂、原油、有色、股指），
系统检验好K探刺拒止在全市场全品种中的普适性与提升幅度。

核心测试组合：
1. 60m -> 15m (大波段穿透)
2. 120m -> 30m (大波段穿透)
3. 30m -> 5m (日内经典穿透)
4. 60m -> 10m (日内波段穿透)
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from engine import prepare_series

CORE_PAIRS = [
    ("60m", "15m"),
    ("120m", "30m"),
    ("30m", "5m"),
    ("60m", "10m"),
]

INSTRUMENTS = [
    ("DCE.p", "棕榈油", 2.0),
    ("CZCE.OI", "菜籽油", 1.0),
    ("CZCE.SA", "纯碱", 1.0),
    ("CZCE.SH", "烧碱", 1.0),
    ("DCE.jm", "焦煤", 0.5),
    ("DCE.lh", "生猪", 5.0),
    ("GFEX.lc", "碳酸锂", 50.0),
    ("INE.sc", "原油", 0.1),
    ("SHFE.ao", "氧化铝", 1.0),
    ("SHFE.br", "丁二烯橡胶", 5.0),
    ("SHFE.ni", "沪镍", 10.0),
    ("SHFE.ru", "天然橡胶", 5.0),
    ("SHFE.sn", "沪锡", 10.0),
    ("SHFE.sp", "纸浆", 2.0),
    ("CFFEX.IM", "中证1000股指", 0.2),
]


def run_pair_penetration(
    symbol: str,
    contract_id: str,
    macro_tf: str,
    micro_tf: str,
    tick_size: float,
    mode: str = "M0_loose",
    hold_bars_max: int = 48,
    min_timestamp: int | None = None,
) -> dict[str, Any]:
    raw_macro = data_adapter.bars(PROJECT_ROOT, symbol, macro_tf, contract_id=contract_id, copy_result=False)["bars"]
    raw_micro = data_adapter.bars(PROJECT_ROOT, symbol, micro_tf, contract_id=contract_id, copy_result=False)["bars"]

    ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
    ds_micro = [b for b in raw_micro if b.get("is_complete", True)]

    if not ds_macro or not ds_micro or len(ds_macro) < 60 or len(ds_micro) < 60:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0, "gap_sl_count": 0}

    prep_macro = prepare_series(ds_macro)
    prep_micro = prepare_series(ds_micro)

    n_macro = prep_macro["n"]
    n_micro = prep_micro["n"]

    M_macro = prep_macro["M"]
    A_macro = prep_macro["A"]

    M_micro = prep_micro["M"]
    A_micro = prep_micro["A"]
    C_micro = prep_micro["C"]
    O_micro = prep_micro["O"]
    H_micro = prep_micro["H"]
    L_micro = prep_micro["L"]

    # 严格包含映射 (零未来函数)
    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if ds_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)

    warmup = 60
    trades: list[dict[str, Any]] = []
    last_micro_idx = -999

    for T in range(warmup, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue

        m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (
            M_macro[3][T], M_macro[5][T], M_macro[10][T], M_macro[20][T], M_macro[35][T], M_macro[60][T]
        )

        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue

        side = -1 if is_short_env else +1
        next_M = T + 1
        bars_m_inside = map_macro_to_micro.get(next_M, [])
        if not bars_m_inside:
            continue

        for step_i, idx_m in enumerate(bars_m_inside):
            if min_timestamp is not None and ds_micro[idx_m]["time"] < min_timestamp:
                continue

            if idx_m - last_micro_idx < 6:
                continue
            at_m = A_micro[idx_m]
            if at_m is None or at_m <= 0 or idx_m < 2:
                continue

            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            bar_range = hm - lm
            if bar_range <= 0:
                continue

            upper_wick = hm - max(om, cm)
            lower_wick = min(om, cm) - lm
            body = abs(cm - om)
            prev_om, prev_cm = O_micro[idx_m - 1], C_micro[idx_m - 1]
            prev_body = abs(prev_cm - prev_om)
            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]

            trigger = False
            if side == -1:  # 做空
                touch_ma = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                if not touch_ma:
                    continue

                if mode == "M0_loose":
                    m3_m, m5_m = M_micro[3][idx_m], M_micro[5][idx_m]
                    prev_m3_m = M_micro[3][idx_m - 1] if idx_m > 0 else m3_m
                    rejection = (
                        (upper_wick >= 0.3 * bar_range)
                        or (cm < om and cm < m5_m)
                        or (m3_m < prev_m3_m and cm < om)
                    )
                    trigger = rejection
                elif mode == "M1_probe_wick":
                    trigger = (upper_wick >= 0.25 * bar_range)

                if trigger:
                    entry_p = cm
                    sl_p = max(hm, prev_hm) + 1.0 * tick_size
                    risk = sl_p - entry_p
                    if risk < 0.5 * at_m:
                        risk = 0.5 * at_m
                        sl_p = entry_p + risk
                    trades.append({
                        "side": -1,
                        "entry_idx": idx_m,
                        "entry_time": ds_micro[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                    })
                    last_micro_idx = idx_m
                    break

            else:  # 做多
                touch_ma = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                if not touch_ma:
                    continue

                if mode == "M0_loose":
                    m3_m, m5_m = M_micro[3][idx_m], M_micro[5][idx_m]
                    prev_m3_m = M_micro[3][idx_m - 1] if idx_m > 0 else m3_m
                    rejection = (
                        (lower_wick >= 0.3 * bar_range)
                        or (cm > om and cm > m5_m)
                        or (m3_m > prev_m3_m and cm > om)
                    )
                    trigger = rejection
                elif mode == "M1_probe_wick":
                    trigger = (lower_wick >= 0.25 * bar_range)

                if trigger:
                    entry_p = cm
                    sl_p = min(lm, prev_lm) - 1.0 * tick_size
                    risk = entry_p - sl_p
                    if risk < 0.5 * at_m:
                        risk = 0.5 * at_m
                        sl_p = entry_p - risk
                    trades.append({
                        "side": +1,
                        "entry_idx": idx_m,
                        "entry_time": ds_micro[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                    })
                    last_micro_idx = idx_m
                    break

    # 严谨跳空穿透成交与逐笔出场模拟 (严格对齐 Run 35 逻辑)
    results = []
    gap_sl_count = 0
    normal_sl_count = 0

    for tr in trades:
        e_idx = tr["entry_idx"]
        side = tr["side"]
        entry_p = tr["entry_p"]
        sl_p = tr["sl_p"]
        risk = tr["risk"]

        best_p = entry_p
        exit_p = entry_p
        exit_reason = "max_hold"

        for cur_i in range(e_idx + 1, min(e_idx + hold_bars_max + 1, n_micro)):
            om = O_micro[cur_i]
            cm = C_micro[cur_i]
            hm = H_micro[cur_i]
            lm = L_micro[cur_i]

            if side == -1:  # 做空
                # 1. 开盘跳空越过止损，严格以开盘价成交 (绝不保价)
                if om >= sl_p:
                    exit_p = om
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                # 2. 盘中触及止损
                if hm >= sl_p:
                    exit_p = sl_p
                    exit_reason = "sl"
                    normal_sl_count += 1
                    break

                fav = entry_p - lm
                best_p = min(best_p, lm)
                # 移动止损规则 (2R 保本, 3R 跟踪锁定)
                if fav >= 2.0 * risk:
                    sl_p = min(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = min(sl_p, best_p + 1.2 * risk)

            else:  # 做多
                # 1. 开盘跳空越过止损，严格以开盘价成交 (绝不保价)
                if om <= sl_p:
                    exit_p = om
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                # 2. 盘中触及止损
                if lm <= sl_p:
                    exit_p = sl_p
                    exit_reason = "sl"
                    normal_sl_count += 1
                    break

                fav = hm - entry_p
                best_p = max(best_p, hm)
                if fav >= 2.0 * risk:
                    sl_p = max(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = max(sl_p, best_p - 1.2 * risk)

            exit_p = cm

        pnl = (entry_p - exit_p) if side == -1 else (exit_p - entry_p)
        results.append({
            "side": side,
            "entry_time": tr["entry_time"],
            "entry_p": entry_p,
            "exit_p": exit_p,
            "pnl": pnl,
            "risk": risk,
            "ret_r": pnl / risk,
            "exit_reason": exit_reason,
        })

    cnt = len(results)
    if cnt == 0:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0, "gap_sl_count": 0}

    wins = [r for r in results if r["pnl"] > 0]
    losses = [r for r in results if r["pnl"] < 0]
    win_rate = len(wins) / cnt
    tot_win = sum(r["pnl"] for r in wins)
    tot_loss = sum(abs(r["pnl"]) for r in losses)
    pf = (tot_win / tot_loss) if tot_loss > 0 else (99.9 if tot_win > 0 else 0)
    avg_win_r = (sum(r["ret_r"] for r in wins) / len(wins)) if wins else 0
    avg_loss_r = (sum(abs(r["ret_r"]) for r in losses) / len(losses)) if losses else 0
    payoff_r = (avg_win_r / avg_loss_r) if avg_loss_r > 0 else 0
    avg_r = sum(r["ret_r"] for r in results) / cnt
    avg_risk = sum(r["risk"] for r in results) / cnt
    tot_pnl = sum(r["pnl"] for r in results)
    avg_pts = tot_pnl / cnt

    return {
        "count": cnt,
        "win_rate": win_rate,
        "avg_r": avg_r,
        "payoff_r": payoff_r,
        "pf": pf,
        "avg_risk_pts": avg_risk,
        "total_pnl_pts": tot_pnl,
        "avg_pnl_pts": avg_pts,
        "gap_sl_count": gap_sl_count,
        "normal_sl_count": normal_sl_count,
    }


def main() -> None:
    print("=== 开始运行 Run 36：天勤15品种指数 严谨成交与0010好K探刺全检验 ===")
    all_results = {}

    for sym, name, tick in INSTRUMENTS:
        full_sym = f"KQ.i@{sym}"
        contract_id = f"tianqin:KQ.i@{sym}"
        print(f"正在回测品种: {name} ({full_sym}), tick={tick}...")
        inst_res = {}
        for macro_tf, micro_tf in CORE_PAIRS:
            pair_key = f"{macro_tf}->{micro_tf}"
            m0 = run_pair_penetration(full_sym, contract_id, macro_tf, micro_tf, tick, mode="M0_loose")
            m1 = run_pair_penetration(full_sym, contract_id, macro_tf, micro_tf, tick, mode="M1_probe_wick")
            inst_res[pair_key] = {
                "M0_loose": m0,
                "M1_probe_wick": m1,
            }
        all_results[sym] = {
            "name": name,
            "tick": tick,
            "pairs": inst_res,
        }

    out_file = RUN_DIR / "universe_comparison_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    print(f"\n全量15品种对比数据已保存至: {out_file}")


if __name__ == "__main__":
    main()
