#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Evaluate the revised 4-axis scoring model (per ZPJ & Claude review):
1. Pure one-sided scoring for 'bigger is better' (H / H_perp, V_open, R^2_f3, A_slow, min_vs_f)
   and 'smaller is better' (back-and-forth wiggle amplitude);
   symmetric distance ONLY for 'tempo' (W and close_bars / open_bars).
2. Smoothness axis uses back-and-forth acceleration reversal:
   wiggle_amp = max_{t} { min(|a_f[t]|, |a_f[t+1]|) if a_f[t] * a_f[t+1] < 0 else 0 }.
3. Combine 4 axes via minimum (barrel shortest-plank: min(S1, S2, S3, S4)) vs sum.
4. Report AUC on all 72 charts for H (uncorrected) vs H_perp (slope-corrected), and for each axis.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))

spec87 = importlib.util.spec_from_file_location(
    "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
)
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)

R92_DIR = ROOT / "e08_backtest/runs/2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity"
R93_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(R93_DIR))
from make_round7 import build_software_cut_bars
from s_curve_detector import MAS, check_s_trend_signal


def roc_auc(y_true: List[int], scores: List[float]) -> float:
    pos = [s for y, s in zip(y_true, scores) if y == 1]
    neg = [s for y, s in zip(y_true, scores) if y == 0]
    if not pos or not neg:
        return 0.5
    wins = 0.0
    for p in pos:
        for n in neg:
            if p > n:
                wins += 1.0
            elif p == n:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def calc_wiggle_amp(vf_seq: np.ndarray) -> float:
    """
    相邻两根快线加速度一正一负时，取两者绝对值中较小者作为一次“抖动”大小；取整段里最大的一次。
    """
    if len(vf_seq) < 3:
        return 0.0
    acc = np.diff(vf_seq)
    best = 0.0
    for a, b in zip(acc[:-1], acc[1:]):
        if a * b < 0.0:
            best = max(best, min(abs(float(a)), abs(float(b))))
    return best


def main() -> None:
    r6_keys = json.loads((R92_DIR / "round6_key.json").read_text())
    r6_lbls = {it["id"]: it for it in json.loads((R92_DIR / "round6_labels.json").read_text())["items"]}
    r7_keys = json.loads((R93_DIR / "round7_key.json").read_text())
    r7_lbls = {it["id"]: it for it in json.loads((R93_DIR / "round7_labels.json").read_text())["items"]}

    cache: Dict[Tuple[str, str], Any] = {}

    def get_s(sym: str, tf: str) -> Any:
        if (sym, tf) in cache:
            return cache[(sym, tf)]
        cid = f"tianqin:{sym}"
        if tf.startswith("s"):
            ser15 = get_s(sym, "15m")
            grp = {"s30m": 2, "s60m": 4, "s120m": 8}[tf]
            sbars = build_software_cut_bars(ser15["prep"]["_bars"], grp)
            ser = r87.build_series(sbars, set(MAS))
        else:
            ser = r87.load_series(cid, tf, set(MAS))
        cache[(sym, tf)] = ser
        return ser

    rows: List[Dict[str, Any]] = []
    for rnd, keys, lbls in [(6, r6_keys, r6_lbls), (7, r7_keys, r7_lbls)]:
        for k in keys:
            idx = int(k["id"])
            lb = lbls[idx]
            choice = lb["choice"]
            chips = lb.get("chips", [])

            only_entry_violent = (chips == ["入场K太猛/不敢追"])
            morph_ok = 1 if (choice in (None, "yes") or only_entry_violent) else 0
            overall_ok = 1 if (choice in (None, "yes") and "入场K太猛/不敢追" not in chips) else 0
            flat_chip = 1 if ("鼓包太小/太扁" in chips) else 0
            fold_chip = 1 if ("一阶段有折返/不顺" in chips or "不顺" in lb.get("note", "") or "放缓" in lb.get("note", "")) else 0

            ser = get_s(k["symbol"], k["tf"])
            f, s, side = int(k["pf"]), int(k["ps"]), int(k["direction"])
            J = int(k["J"])
            tc, t_peak, t_trough = int(k["tc"]), int(k["t_peak"]), int(k["t_trough"])
            pv = r87.PairView(ser, f, s, side)

            atr_med = float(np.median(pv.A[tc : J + 1]))
            g_bulge = np.array([float(pv.g[t]) for t in range(tc, t_trough + 1)])
            base_g = np.linspace(g_bulge[0], g_bulge[-1], len(g_bulge))

            # Uncorrected H vs Slope-corrected H_perp:
            H = float(np.max(g_bulge - base_g) / atr_med)
            W = float(t_trough - tc) / float(f)
            slope_s_intr = abs(float(ser["M"][s][t_trough] - ser["M"][s][tc]) / atr_med) / max(W, 1e-6)
            H_perp = float(H / np.sqrt(1.0 + slope_s_intr ** 2))

            g_tc = float(pv.g[tc])
            g_pk = float(pv.g[t_peak])
            g_tr = float(pv.g[t_trough])
            V_open = ((g_pk - g_tc) / atr_med) / ((t_peak - tc) / float(f))
            V_close = ((g_pk - g_tr) / atr_med) / ((t_trough - t_peak) / float(f))
            vs1_mean = float(np.mean(pv.vs[tc + 1 : t_peak + 1])) / atr_med
            vs2_mean = float(np.mean(pv.vs[t_peak + 1 : J + 1])) / atr_med
            A_slow = (vs2_mean - vs1_mean) * float(f)

            cb_ob = float(t_trough - t_peak) / float(t_peak - tc)
            vf_seg = np.array([float(pv.vf[t]) / atr_med for t in range(tc, J + 1)])
            vs_seg = np.array([float(pv.vs[t]) / atr_med for t in range(tc, J + 1)])

            # New back-and-forth wiggle metric:
            # Check on pre-entry [tc+1 .. J-1] (or Stage 1 + Stage 2 before J) and on full [tc+1 .. J]:
            wiggle_pre = calc_wiggle_amp(vf_seg[1:-1]) if len(vf_seg) > 3 else calc_wiggle_amp(vf_seg[1:])
            wiggle_all = calc_wiggle_amp(vf_seg[1:])
            # Also f-scaled wiggle (since 5/10 vf changes ~2x faster per bar than 10/20):
            wiggle_pre_f = wiggle_pre * (float(f) / 5.0)

            mf_seg = side * np.array(ser["M"][f][tc : J + 1], dtype=float) / atr_med
            t_x = np.linspace(0.0, 1.0, len(mf_seg))
            p_f3 = np.polyval(np.polyfit(t_x, mf_seg, 3), t_x)
            r2_f3 = 1.0 - float(np.sum((mf_seg - p_f3) ** 2)) / max(float(np.sum((mf_seg - np.mean(mf_seg)) ** 2)), 1e-9)

            min_vs_f = float(np.min(vs_seg[1:])) * float(f)

            C = ser["C"]
            O = [float(b["open"]) for b in ser["prep"]["_bars"]]
            body_J = float(side * (C[J] - O[J]) / atr_med)
            c_mf_J = float(side * (C[J] - ser["M"][f][J]) / atr_med)

            hard_recross_ok = bool(np.all(g_bulge[1:-1] > 0.0)) and float(pv.g[J] / atr_med) >= -0.02
            hard_vs_ok = float(np.min(vs_seg[1:])) > 0.0
            hard_contig_ok = (pv.contig[J] == pv.contig[tc] + (J - tc))
            hard_invariants_ok = hard_recross_ok and hard_vs_ok and hard_contig_ok

            res_b0, rsn_b0 = check_s_trend_signal(ser, pv, J, f, s, side, mode="bar0_preturn_filtered", max_entry_body_atr=1.45)
            res_m1, rsn_m1 = check_s_trend_signal(ser, pv, J - 1, f, s, side, mode="m1_preturn", max_entry_body_atr=1.45)
            res_std, rsn_std = check_s_trend_signal(ser, pv, J, f, s, side, mode="bar0_standard", max_entry_body_atr=3.50)
            hard_det_pass = 1 if (rsn_b0 == "OK" or rsn_m1 == "OK") else 0
            hard_det_morph_pass = 1 if (rsn_std == "OK" or rsn_b0 == "OK" or rsn_m1 == "OK") else 0

            rows.append({
                "tag": f"R{rnd}#{idx:02d}", "pair": f"{f}/{s}", "f": f, "s": s,
                "morph_ok": morph_ok, "overall_ok": overall_ok, "flat_chip": flat_chip, "fold_chip": fold_chip,
                "H": H, "H_perp": H_perp, "W": W, "V_open": V_open, "V_close": V_close, "A_slow": A_slow,
                "cb_ob": cb_ob, "wiggle_pre": wiggle_pre, "wiggle_all": wiggle_all, "wiggle_pre_f": wiggle_pre_f,
                "r2_f3": r2_f3, "min_vs_f": min_vs_f, "body_J": body_J, "c_mf_J": c_mf_J,
                "hard_invariants_ok": hard_invariants_ok,
                "hard_det_pass": hard_det_pass, "hard_det_morph_pass": hard_det_morph_pass,
            })

    # 1. Check H vs H_perp AUC on all 72 charts:
    print("=== 1. H (未修正铅锤高度) vs H_perp (按慢线斜度修正式) 在 72 张图上的 AUC ===")
    for lbl_name, col in [
        ("ZPJ 形态 OK (37 OK vs 35 NO, 全部72张)", "morph_ok"),
        ("ZPJ 总评 OK (33 OK vs 39 NO, 全部72张)", "overall_ok"),
    ]:
        y = [r[col] for r in rows]
        auc_h = roc_auc(y, [r["H"] for r in rows])
        auc_hp = roc_auc(y, [r["H_perp"] for r in rows])
        print(f"  {lbl_name}:")
        print(f"    未修正 H      AUC = {auc_h:.4f}")
        print(f"    斜度修正 H_perp AUC = {auc_hp:.4f} (差值 = {auc_hp - auc_h:+.4f})")

    sub_flat = [r for r in rows if r["morph_ok"] == 1 or r["flat_chip"] == 1]
    y_nf = [1 if r["flat_chip"] == 0 else 0 for r in sub_flat]
    print(f"  专项：区分『鼓包太小/太扁』(22扁 vs 37正): 未修正 H AUC = {roc_auc(y_nf, [r['H'] for r in sub_flat]):.4f} | 斜度修正 H_perp AUC = {roc_auc(y_nf, [r['H_perp'] for r in sub_flat]):.4f}")

    # 2. Compute OK medians & scales:
    ok_rows = [r for r in rows if r["morph_ok"] == 1]

    def med_and_scale(vals: List[float]) -> Tuple[float, float]:
        arr = np.array(vals, dtype=float)
        m = float(np.median(arr))
        mad = float(np.median(np.abs(arr - m))) * 1.4826
        std = float(np.std(arr))
        return m, max(mad, std * 0.5, 1e-6)

    cols = ["H", "H_perp", "V_open", "W", "cb_ob", "wiggle_pre", "wiggle_all", "r2_f3", "A_slow", "min_vs_f", "body_J", "c_mf_J"]
    stats = {c: med_and_scale([r[c] for r in ok_rows]) for c in cols}
    print("\n=== 2. ZPJ 形态 OK 图 (37张) 的各指标中位数与尺度 ===")
    for c in cols:
        print(f"  {c:12s}: median = {stats[c][0]:.4f}, scale = {stats[c][1]:.4f}")

    # Pure one-sided vs symmetric scoring functions:
    def score_one_sided_high(x: float, c: str) -> float:
        """越大越好：比 OK 中位数小才扣分，>= 中位数得满分 1.0"""
        m, sc = stats[c]
        if x >= m:
            return 1.0
        z = (m - x) / sc
        return float(1.0 / (1.0 + 0.5 * (z ** 2)))

    def score_one_sided_low(x: float, c: str) -> float:
        """越小越好（如来回抖动）：比 OK 中位数大才扣分，<= 中位数得满分 1.0"""
        m, sc = stats[c]
        if x <= m:
            return 1.0
        z = (x - m) / sc
        return float(1.0 / (1.0 + 0.5 * (z ** 2)))

    def score_sym(x: float, c: str) -> float:
        """两头都不好（火候类）：对称距离"""
        m, sc = stats[c]
        z = abs(x - m) / sc
        return float(1.0 / (1.0 + 0.5 * (z ** 2)))

    for r in rows:
        # 轴1：大小（分别算 H 单边、H_perp 单边、以及 H+V_open 单边）
        r["s1_H"] = score_one_sided_high(r["H"], "H")
        r["s1_H_perp"] = score_one_sided_high(r["H_perp"], "H_perp")
        r["s1_H_Vo"] = 0.5 * r["s1_H"] + 0.5 * score_one_sided_high(r["V_open"], "V_open")
        r["s1_Hp_Vo"] = 0.5 * r["s1_H_perp"] + 0.5 * score_one_sided_high(r["V_open"], "V_open")

        # 轴2：火候（对称距离：鼓包宽度 W + 收口/张口比 cb_ob）
        r["s2_tempo"] = 0.5 * score_sym(r["W"], "W") + 0.5 * score_sym(r["cb_ob"], "cb_ob")

        # 轴3：连贯（来回抖动 wiggle 单边 + 三次拟合 R² 单边）
        r["s3_wiggle_only"] = score_one_sided_low(r["wiggle_pre"], "wiggle_pre")
        r["s3_smooth_pre"] = 0.5 * score_one_sided_low(r["wiggle_pre"], "wiggle_pre") + 0.5 * score_one_sided_high(r["r2_f3"], "r2_f3")
        r["s3_smooth_all"] = 0.5 * score_one_sided_low(r["wiggle_all"], "wiggle_all") + 0.5 * score_one_sided_high(r["r2_f3"], "r2_f3")

        # 轴4：慢线托（慢线提速 A_slow 单边 + 慢线最低速 min_vs_f 单边）
        r["s4_slow"] = 0.5 * score_one_sided_high(r["A_slow"], "A_slow") + 0.5 * score_one_sided_high(r["min_vs_f"], "min_vs_f")

        # 四轴最低分（木桶短板）vs 四轴相加：
        if r["hard_invariants_ok"]:
            r["min4_H"] = min(r["s1_H"], r["s2_tempo"], r["s3_smooth_pre"], r["s4_slow"])
            r["min4_Hp"] = min(r["s1_H_perp"], r["s2_tempo"], r["s3_smooth_pre"], r["s4_slow"])
            r["min4_Hp_Vo"] = min(r["s1_Hp_Vo"], r["s2_tempo"], r["s3_smooth_pre"], r["s4_slow"])
            r["sum4_H"] = r["s1_H"] + r["s2_tempo"] + r["s3_smooth_pre"] + r["s4_slow"]
            r["sum4_Hp"] = r["s1_H_perp"] + r["s2_tempo"] + r["s3_smooth_pre"] + r["s4_slow"]
        else:
            r["min4_H"] = r["min4_Hp"] = r["min4_Hp_Vo"] = r["sum4_H"] = r["sum4_Hp"] = 0.0

        r["entry_score"] = 0.5 * score_sym(r["body_J"], "body_J") + 0.5 * score_sym(r["c_mf_J"], "c_mf_J")

    print("\n=== 3. 修正后各轴单独 AUC 与四轴『最低分 vs 相加』AUC (72张图) ===")
    for lbl_name, col in [
        ("ZPJ 形态 OK (37 OK vs 35 NO)", "morph_ok"),
        ("ZPJ 总评 OK (33 OK vs 39 NO，剔除4张入场K太猛)", "overall_ok"),
    ]:
        y = [r[col] for r in rows]
        print(f"\n--- {lbl_name} ---")
        print(f"  [硬门槛版] 含 bar0_std 形态放行:              AUC = {roc_auc(y, [r['hard_det_morph_pass'] for r in rows]):.4f}")
        print(f"  [硬门槛版] 仅 bar0_pre + m1_preturn:          AUC = {roc_auc(y, [r['hard_det_pass'] for r in rows]):.4f}")
        print(f"  [打分版·四轴取最低分 min] (用未修正 H):       AUC = {roc_auc(y, [r['min4_H'] for r in rows]):.4f}")
        print(f"  [打分版·四轴取最低分 min] (用斜度修正 H_perp): AUC = {roc_auc(y, [r['min4_Hp'] for r in rows]):.4f}")
        print(f"  [打分版·四轴取最低分 min] (大小含 H_perp+Vo): AUC = {roc_auc(y, [r['min4_Hp_Vo'] for r in rows]):.4f}")
        print(f"  [打分版·四轴相加 sum]     (用未修正 H):       AUC = {roc_auc(y, [r['sum4_H'] for r in rows]):.4f}")
        print(f"  [打分版·四轴相加 sum]     (用斜度修正 H_perp): AUC = {roc_auc(y, [r['sum4_Hp'] for r in rows]):.4f}")
        print("  [四个形态轴单独 AUC]:")
        print(f"    轴1·大小 (单边 H):                          AUC = {roc_auc(y, [r['s1_H'] for r in rows]):.4f}  (原始 H AUC = {roc_auc(y, [r['H'] for r in rows]):.4f})")
        print(f"    轴1·大小 (单边 H_perp):                     AUC = {roc_auc(y, [r['s1_H_perp'] for r in rows]):.4f}  (原始 H_perp AUC = {roc_auc(y, [r['H_perp'] for r in rows]):.4f})")
        print(f"    轴1·大小 (单边 H_perp + V_open):            AUC = {roc_auc(y, [r['s1_Hp_Vo'] for r in rows]):.4f}")
        print(f"    轴2·火候 (对称 W + 收口/张口比):            AUC = {roc_auc(y, [r['s2_tempo'] for r in rows]):.4f}")
        print(f"    轴3·连贯 (来回抖动 wiggle + R²_f3 单边):    AUC = {roc_auc(y, [r['s3_smooth_pre'] for r in rows]):.4f}  (纯 wiggle 单边 AUC = {roc_auc(y, [r['s3_wiggle_only'] for r in rows]):.4f}, 原始 -wiggle AUC = {roc_auc(y, [-r['wiggle_pre'] for r in rows]):.4f})")
        print(f"    轴4·慢线托 (慢线提速 + 慢线最低速 单边):    AUC = {roc_auc(y, [r['s4_slow'] for r in rows]):.4f}")
        print(f"    * 入场 K 单独分 (实体 + 离快线距离):        AUC = {roc_auc(y, [r['entry_score'] for r in rows]):.4f}")


if __name__ == "__main__":
    main()
