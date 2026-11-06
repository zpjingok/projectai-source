"""2026-11-05_21 — 多周期穿透：30m 均线结构 + 5m 盘中拒止扣扳机回测

核心机制：
1. 大级别 30m 管趋势结构与均线阻力带（严格基于已走完的 30m 均线，杜绝未来函数）。
2. 小级别 5m 管盘中微观拒止（摸 30m 均线带 + 5m 出现上影线/反包/快线拐头）。
3. 比较两种执行模式：
   - A. 传统模式：死等 30m Bar Close 收盘确认入场，止损设在 30m 结构高点；
   - B. 5m 穿透微观抢跑：在 30m 盘中 5m 出现拒止时立即进场，止损直接钉在 5m 冲高尖端（极窄结构止损）。
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

# 路径定位
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from engine import E08Params, prepare_series


def run_intrabar_penetration_test(symbol: str, contract_id: str) -> dict[str, Any]:
    # 1. 加载 30m 与 5m K线
    ds_30m = data_adapter.bars(PROJECT_ROOT, symbol, "30m", contract_id=contract_id, copy_result=False)["bars"]
    ds_5m = data_adapter.bars(PROJECT_ROOT, symbol, "5m", contract_id=contract_id, copy_result=False)["bars"]

    prep_30m = prepare_series(ds_30m)
    prep_5m = prepare_series(ds_5m)

    n_30m = prep_30m["n"]
    n_5m = prep_5m["n"]

    # 建立 30m 时间区间索引映射到 5m K 线
    # 30m bar 的有效时段是 (time_prev, time_curr]
    t_30m_list = [b["time"] for b in ds_30m]
    
    # 预计算 5m 上的均线与 ATR
    M_5m = prep_5m["M"]
    A_5m = prep_5m["A"]
    C_5m = prep_5m["C"]
    O_5m = prep_5m["O"]
    H_5m = prep_5m["H"]
    L_5m = prep_5m["L"]

    # 预计算 30m 上的均线与 ATR
    M_30m = prep_30m["M"]
    A_30m = prep_30m["A"]
    C_30m = prep_30m["C"]
    O_30m = prep_30m["O"]
    H_30m = prep_30m["H"]
    L_30m = prep_30m["L"]

    trades_trad: list[dict[str, Any]] = []
    trades_micro: list[dict[str, Any]] = []

    # 遍历每个已走完的 30m K 线 T，并对下一个正在进行的 30m K 线 T+1 实施 5m 穿透监测
    last_trad_30m_idx = -999
    last_micro_5m_idx = -999

    # 辅助匹配 5m 柱在哪个 30m 区间
    # 将 5m 按所属 30m 分组
    map_30m_to_5m: dict[int, list[int]] = {i: [] for i in range(n_30m)}
    idx_30 = 0
    for idx_5 in range(n_5m):
        t5 = ds_5m[idx_5]["time"]
        while idx_30 < n_30m and ds_30m[idx_30]["time"] < t5:
            idx_30 += 1
        if idx_30 < n_30m:
            map_30m_to_5m[idx_30].append(idx_5)

    warmup = 60
    for T in range(warmup, n_30m - 1):
        # 严格使用 T 刻已完成的数据做背景判定 (不使用未来的 T+1)
        at_30 = A_30m[T]
        if at_30 is None or at_30 <= 0:
            continue
        if any(M_30m[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue

        m3_30, m5_30, m10_30, m20_30, m35_30, m60_30 = (
            M_30m[3][T], M_30m[5][T], M_30m[10][T], M_30m[20][T], M_30m[35][T], M_30m[60][T]
        )

        # 30m 趋势背景判定
        # 空头排列：MA20 < MA35 且 MA60 倾斜向下
        is_short_env = (m20_30 < m35_30) and (m35_30 <= M_30m[35][T - 3])
        # 多头排列：MA20 > MA35 且 MA60 倾斜向上
        is_long_env = (m20_30 > m35_30) and (m35_30 >= M_30m[35][T - 3])

        if not (is_short_env or is_long_env):
            continue

        side = -1 if is_short_env else +1
        next_30 = T + 1
        bars_5m_inside = map_30m_to_5m.get(next_30, [])
        if not bars_5m_inside:
            continue

        # -------------------------------------------------------------
        # 模式 B：5m 盘中穿透微观扣扳机 (Intra-bar Rejection Entry)
        # -------------------------------------------------------------
        found_micro = False
        for step_i, idx_5 in enumerate(bars_5m_inside):
            if idx_5 - last_micro_5m_idx < 6:  # 冷却 6 根 5m (30分钟)
                continue
            at_5 = A_5m[idx_5]
            if at_5 is None or at_5 <= 0:
                continue
            o5, h5, l5, c5 = O_5m[idx_5], H_5m[idx_5], L_5m[idx_5], C_5m[idx_5]
            m3_5, m5_5 = M_5m[3][idx_5], M_5m[5][idx_5]
            prev_m3_5 = M_5m[3][idx_5 - 1] if idx_5 > 0 else m3_5

            if side == -1:  # 做空
                # 摸均线带：5m 最高价接近或触及 30m 的 MA5、MA10 或 MA20
                touch_ma = (h5 >= m5_30 - 0.2 * at_30) or (h5 >= m10_30 - 0.2 * at_30) or (h5 >= m20_30 - 0.4 * at_30)
                # 5m 微观拒止：上影线明显，或 5m 阴线反包，或 5m MA3 拐头
                upper_wick = h5 - max(o5, c5)
                bar_range = h5 - l5
                rejection = (
                    (upper_wick >= 0.3 * bar_range and bar_range > 0)
                    or (c5 < o5 and c5 < m5_5)
                    or (m3_5 < prev_m3_5 and c5 < o5)
                )
                if touch_ma and rejection:
                    # 触发微观做空！
                    entry_p = c5
                    # 极窄结构止损：5m 尖端高点 + 1 tick
                    sl_p = max(h5, H_5m[idx_5 - 1] if idx_5 > 0 else h5) + 1.0
                    risk = sl_p - entry_p
                    if risk < 0.2 * at_5:
                        risk = 0.5 * at_5
                    
                    trades_micro.append({
                        "type": "micro_5m",
                        "side": -1,
                        "entry_t_5m": idx_5,
                        "time_str": ds_5m[idx_5].get("source_time"),
                        "entry_price": entry_p,
                        "sl_price": sl_p,
                        "risk_pts": risk,
                        "risk_r": risk / at_5,
                        "step_in_30m": step_i + 1,  # 第几根 5m 入场 (1~6)
                        "at_5": at_5,
                    })
                    last_micro_5m_idx = idx_5
                    found_micro = True
                    break

            else:  # 做多
                # 摸均线带：5m 最低价接近或触及 30m 的 MA5、MA10 或 MA20
                touch_ma = (l5 <= m5_30 + 0.2 * at_30) or (l5 <= m10_30 + 0.2 * at_30) or (l5 <= m20_30 + 0.4 * at_30)
                lower_wick = min(o5, c5) - l5
                bar_range = h5 - l5
                rejection = (
                    (lower_wick >= 0.3 * bar_range and bar_range > 0)
                    or (c5 > o5 and c5 > m5_5)
                    or (m3_5 > prev_m3_5 and c5 > o5)
                )
                if touch_ma and rejection:
                    entry_p = c5
                    sl_p = min(l5, L_5m[idx_5 - 1] if idx_5 > 0 else l5) - 1.0
                    risk = entry_p - sl_p
                    if risk < 0.2 * at_5:
                        risk = 0.5 * at_5
                    
                    trades_micro.append({
                        "type": "micro_5m",
                        "side": +1,
                        "entry_t_5m": idx_5,
                        "time_str": ds_5m[idx_5].get("source_time"),
                        "entry_price": entry_p,
                        "sl_price": sl_p,
                        "risk_pts": risk,
                        "risk_r": risk / at_5,
                        "step_in_30m": step_i + 1,
                        "at_5": at_5,
                    })
                    last_micro_5m_idx = idx_5
                    found_micro = True
                    break

        # -------------------------------------------------------------
        # 模式 A：传统 30m 等收盘确认入场 (Traditional 30m Bar Close)
        # -------------------------------------------------------------
        if T - last_trad_30m_idx >= 3:
            c30_curr = C_30m[next_30]
            o30_curr = O_30m[next_30]
            h30_curr = H_30m[next_30]
            l30_curr = L_30m[next_30]

            if side == -1 and c30_curr < o30_curr and c30_curr < m5_30:
                # 30m 收阴且跌破均线，收盘确认进场
                entry_p = c30_curr
                sl_p = h30_curr + 1.0  # 30m 结构高点止损
                risk = sl_p - entry_p
                if risk < 0.2 * at_30:
                    risk = 0.5 * at_30
                # 对应 5m 时间索引 (最后那根 5m 的结束)
                end_5m_idx = bars_5m_inside[-1]
                trades_trad.append({
                    "type": "trad_30m",
                    "side": -1,
                    "entry_t_5m": end_5m_idx,
                    "time_str": ds_30m[next_30].get("source_time"),
                    "entry_price": entry_p,
                    "sl_price": sl_p,
                    "risk_pts": risk,
                    "risk_r": risk / at_30,
                    "at_30": at_30,
                })
                last_trad_30m_idx = T
            elif side == +1 and c30_curr > o30_curr and c30_curr > m5_30:
                entry_p = c30_curr
                sl_p = l30_curr - 1.0
                risk = entry_p - sl_p
                if risk < 0.2 * at_30:
                    risk = 0.5 * at_30
                end_5m_idx = bars_5m_inside[-1]
                trades_trad.append({
                    "type": "trad_30m",
                    "side": +1,
                    "entry_t_5m": end_5m_idx,
                    "time_str": ds_30m[next_30].get("source_time"),
                    "entry_price": entry_p,
                    "sl_price": sl_p,
                    "risk_pts": risk,
                    "risk_r": risk / at_30,
                    "at_30": at_30,
                })
                last_trad_30m_idx = T

    # 3. 统一使用 5m 逐根模拟后续追踪与平仓（保证模拟颗粒度完全相同）
    def simulate_forward_5m(trades: list[dict[str, Any]], hold_bars_max: int = 48) -> list[dict[str, Any]]:
        results = []
        for tr in trades:
            e_idx = tr["entry_t_5m"]
            side = tr["side"]
            entry_p = tr["entry_price"]
            sl_p = tr["sl_price"]
            risk = tr["risk_pts"]

            mfe_pts = 0.0
            mae_pts = 0.0
            exit_price = entry_p
            exit_reason = "max_hold"
            exit_idx = min(e_idx + hold_bars_max, n_5m - 1)

            # 跟踪移动止盈止损：若顺势拉开 2R，移动保本；若拉开 3R，移动跟踪回撤 1R
            trail_active = False
            best_p = entry_p

            for cur_i in range(e_idx + 1, min(e_idx + hold_bars_max + 1, n_5m)):
                c_now = C_5m[cur_i]
                h_now = H_5m[cur_i]
                l_now = L_5m[cur_i]

                if side == -1:  # 空头
                    fav = entry_p - l_now
                    adv = h_now - entry_p
                    mfe_pts = max(mfe_pts, fav)
                    mae_pts = max(mae_pts, adv)
                    best_p = min(best_p, l_now)

                    # 检查硬止损
                    if h_now >= sl_p:
                        exit_price = sl_p
                        exit_reason = "stop_loss"
                        exit_idx = cur_i
                        break
                    # 移动保本
                    if fav >= 2.0 * risk:
                        sl_p = min(sl_p, entry_p)  # 移至成本
                    # 移动跟踪
                    if fav >= 3.0 * risk:
                        sl_p = min(sl_p, best_p + 1.2 * risk)
                else:  # 多头
                    fav = h_now - entry_p
                    adv = entry_p - l_now
                    mfe_pts = max(mfe_pts, fav)
                    mae_pts = max(mae_pts, adv)
                    best_p = max(best_p, h_now)

                    if l_now <= sl_p:
                        exit_price = sl_p
                        exit_reason = "stop_loss"
                        exit_idx = cur_i
                        break
                    if fav >= 2.0 * risk:
                        sl_p = max(sl_p, entry_p)
                    if fav >= 3.0 * risk:
                        sl_p = max(sl_p, best_p - 1.2 * risk)

                exit_price = c_now
                exit_idx = cur_i

            pnl_pts = (entry_p - exit_price) if side == -1 else (exit_price - entry_p)
            ret_r = pnl_pts / risk
            mfe_r = mfe_pts / risk
            mae_r = mae_pts / risk
            ret_pct = pnl_pts / entry_p

            results.append({
                **tr,
                "exit_price": exit_price,
                "exit_reason": exit_reason,
                "hold_bars_5m": exit_idx - e_idx,
                "pnl_pts": pnl_pts,
                "ret_r": ret_r,
                "mfe_r": mfe_r,
                "mae_r": mae_r,
                "ret_pct": ret_pct,
            })
        return results

    res_trad = simulate_forward_5m(trades_trad)
    res_micro = simulate_forward_5m(trades_micro)

    def summarize_results(tr_list: list[dict[str, Any]]) -> dict[str, Any]:
        if not tr_list:
            return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk": 0}
        cnt = len(tr_list)
        wins = [t for t in tr_list if t["pnl_pts"] > 0]
        losses = [t for t in tr_list if t["pnl_pts"] < 0]
        win_rate = len(wins) / cnt
        tot_win = sum(t["pnl_pts"] for t in wins)
        tot_loss = sum(abs(t["pnl_pts"]) for t in losses)
        pf = (tot_win / tot_loss) if tot_loss > 0 else (99.9 if tot_win > 0 else 0)
        avg_win_r = (sum(t["ret_r"] for t in wins) / len(wins)) if wins else 0
        avg_loss_r = (sum(abs(t["ret_r"]) for t in losses) / len(losses)) if losses else 0
        payoff_r = (avg_win_r / avg_loss_r) if avg_loss_r > 0 else 0
        avg_r = sum(t["ret_r"] for t in tr_list) / cnt
        avg_risk = sum(t["risk_pts"] for t in tr_list) / cnt

        return {
            "count": cnt,
            "win_rate": win_rate,
            "avg_r": avg_r,
            "payoff_r": payoff_r,
            "pf": pf,
            "avg_risk_pts": avg_risk,
            "total_pnl_pts": sum(t["pnl_pts"] for t in tr_list),
            "trades": tr_list,
        }

    return {
        "symbol": symbol,
        "contract_id": contract_id,
        "traditional_30m": summarize_results(res_trad),
        "micro_penetration_5m": summarize_results(res_micro),
    }


def main():
    print("=== 开始运行多周期穿透 (30m结构 + 5m微观盘中拒止) 实验 ===")
    
    # 测试两个数据集：棕榈油主力指数 P 与 活跃合约 p2701
    targets = [
        ("KQ.i@DCE.p", "tianqin:KQ.i@DCE.p", "棕榈油指数主力"),
        ("DCE.p2701", "tianqin:DCE.p2701", "棕榈油2701活跃合约"),
    ]

    all_out = {}
    for sym, cid, name in targets:
        print(f"\n>>> 正在测算: {name} ({sym}) ...")
        out = run_intrabar_penetration_test(sym, cid)
        all_out[sym] = out
        
        st_trad = out["traditional_30m"]
        st_micro = out["micro_penetration_5m"]

        print(f"--- {name} 表现对照 ---")
        print(f"模式                      | 笔数 | 胜率   | 平均R乘数 | 盈亏比(R) | 获利因子(PF) | 平均止损点数 | 累计总点数")
        print(f"A. 传统 30m 收盘等确认     | {st_trad['count']:4d} | {st_trad['win_rate']*100:5.1f}% | {st_trad['avg_r']:+7.2f}R | {st_trad['payoff_r']:8.2f} | {st_trad['pf']:11.2f} | {st_trad['avg_risk_pts']:11.1f}点 | {st_trad['total_pnl_pts']:+10.1f}点")
        print(f"B. 5m 穿透微观盘中拒止抢跑 | {st_micro['count']:4d} | {st_micro['win_rate']*100:5.1f}% | {st_micro['avg_r']:+7.2f}R | {st_micro['payoff_r']:8.2f} | {st_micro['pf']:11.2f} | {st_micro['avg_risk_pts']:11.1f}点 | {st_micro['total_pnl_pts']:+10.1f}点")

        # 检查 S-0272 (2026-11-04 22:30) 命中情况
        print("\n--- S-0272 (2026-11-04 22:30) 识别与逐笔诊断 ---")
        matched_s0272 = [t for t in st_micro["trades"] if "2026-11-04T22:30" in str(t.get("time_str")) or "2026-11-04 22:30" in str(t.get("time_str"))]
        if matched_s0272:
            tr = matched_s0272[0]
            print(f"  ✅ 完美命中 S-0272！")
            print(f"     入场时刻: {tr['time_str']}, 方向: {'做空' if tr['side']==-1 else '做多'}")
            print(f"     入场价格: {tr['entry_price']:.1f}, 5m尖端止损: {tr['sl_price']:.1f}, 单笔风险仅: {tr['risk_pts']:.1f}点!")
            print(f"     在 30m 中第几根 5m 扣扳机: 第 {tr['step_in_30m']} 根 5m")
            print(f"     最终实现盈亏: {tr['pnl_pts']:+.1f}点, 盈亏比R乘数: {tr['ret_r']:+.2f}R, 最大潜盈(MFE): {tr['mfe_r']:.2f}R!")
        else:
            # 搜索附近 30m 内是否有微观入场
            near = [t for t in st_micro["trades"] if "2026-11-04T22:" in str(t.get("time_str"))]
            if near:
                print(f"  ⚠️ 在 22 点区间找到微观触发: {near[0]['time_str']}, 价格: {near[0]['entry_price']}, 风险: {near[0]['risk_pts']:.1f}点")
            else:
                print(f"  ❌ 未在 22:30 直接匹配到")

    # 保存 JSON
    out_file = RUN_DIR / "penetration_results.json"
    # 去除不能序列化的部分
    clean_out = {}
    for k, v in all_out.items():
        clean_out[k] = {
            "symbol": v["symbol"],
            "contract_id": v["contract_id"],
            "traditional_30m": {k1: v1 for k1, v1 in v["traditional_30m"].items() if k1 != "trades"},
            "micro_penetration_5m": {k1: v1 for k1, v1 in v["micro_penetration_5m"].items() if k1 != "trades"},
        }
    out_file.write_text(json.dumps(clean_out, indent=2))
    print(f"\n回测明细已成功保存至: {out_file}")


if __name__ == "__main__":
    main()
