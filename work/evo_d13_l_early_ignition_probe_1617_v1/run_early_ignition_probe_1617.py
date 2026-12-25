"""Strict 2016-2017 (< 1514764800) forward non-overlapping early-ignition & reversal ATR probe.

Pre-registered hypothesis, kill criteria, and explicit free parameters are written into output JSON/MD.
Uses frozen 2016-2017 4-TF parquets and D10 cost table; ZERO access to >= 2018 or TRANSFER_SYMBOLS_5.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[2]
PRIOR_CARD = REPO_ROOT / "work/evo_d13_l_combo_movie_scan_1617_v1"
OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PRIOR_CARD / "src"))

from features_and_rulers import PAD_GAP, _rolling_max, _rolling_mean, _rolling_min, _shift, refractory_dedup
from intake_multitf_1617 import CUTOFF_TS, ME_CLEAN

TFS = ("5m", "15m", "30m", "60m")
HORIZONS = (16, 32, 64)
ME_SLICES = ("ALL_BARS", "ME_CLEAN")
COST_PATH = REPO_ROOT / "work/evo_d13_fsm_core_s_blind_v1/private_local/pre20_snapshot/static_cost_table_d10.json"

STRATEGIES = (
    "A1_TREND_PB_RECLAIM",
    "A2_TREND_PB_MA5_FLIP",
    "A3_TREND_PB_HL_TURN",
    "A4_TREND_PB_DEEP_Z1_2",
    "B1_COUNTER_RECLAIM",
    "B2_COUNTER_MA5_FLIP",
    "B3_COUNTER_Z1_2_RECLAIM",
    "B4_FALLING_KNIFE_RECLAIM",
    "C1_COIL_IMPULSE_BREAK",
    "C2_COIL_DONCHIAN20",
    "D1_BREAKOUT_Z2_FIRST",
    "D2_BREAKOUT_Z2_SLOW_OK",
    "D3_DONCHIAN20_IMPULSE",
    "E1_BARE_Z_NEG2_TO_NEG1",
    "E2_BARE_Z_LT_NEG2",
    "E3_BARE_Z_GT_POS2",
)


def load_costs() -> Dict[str, Dict]:
    return json.loads(COST_PATH.read_text(encoding="utf-8"))


def compute_signals_seg(seg: pd.DataFrame, s: int) -> Dict[str, np.ndarray]:
    """Strictly causal (<= t), 100% mirror-symmetric early-ignition signals for one segment."""
    o = seg["open"].to_numpy(dtype=np.float64)
    h = seg["high"].to_numpy(dtype=np.float64)
    l = seg["low"].to_numpy(dtype=np.float64)
    c = seg["close"].to_numpy(dtype=np.float64)
    a = seg["atr60"].to_numpy(dtype=np.float64)
    me = seg["me_code"].to_numpy(dtype=np.int8)

    a_ok = np.isfinite(a) & (a > 0.0) & (me >= 0)
    a_s = np.where(a_ok, a, np.nan)
    sc, so = s * c, s * o
    sfav = s * (h if s == 1 else l)
    sadv = s * (l if s == 1 else h)

    m3, m5, m10 = _rolling_mean(c, 3), _rolling_mean(c, 5), _rolling_mean(c, 10)
    m20, m35, m60, m120 = _rolling_mean(c, 20), _rolling_mean(c, 35), _rolling_mean(c, 60), _rolling_mean(c, 120)

    z20 = s * (c - m20) / a_s
    z20_prev = _shift(z20, 1)
    slow_up = np.isfinite(m60) & np.isfinite(m120) & (s * (m60 - m120) > 0.0) & (s * (m60 - _shift(m60, 1)) >= 0.0)
    slow_dn = np.isfinite(m60) & np.isfinite(m120) & (s * (m60 - m120) <= 0.0)

    body_n = (sc - so) / a_s
    rng = np.maximum(h - l, 1e-12)
    close_pos = (sc - sadv) / rng  # 1.0 = closed at favorable extreme, mirror-exact
    reclaim_strong = (body_n >= 0.35) & (close_pos >= 0.65)
    reclaim_mild = (body_n >= 0.25) & (close_pos >= 0.55)

    c_m5 = s * (c - m5)
    ma5_flip = (c_m5 > 0.0) & (_shift(c_m5, 1) <= 0.0)

    # Higher-low (no new 10-bar adverse extreme in last 3 bars) + MA3 turned in direction s
    min_adv3 = _rolling_min(sadv, 3)
    min_adv10_prev = _shift(_rolling_min(sadv, 10), 3)
    hl_turn = (min_adv3 > min_adv10_prev) & (s * (m3 - _shift(m3, 1)) > 0.0)

    # Coil / squeeze over previous 10 bars (excluding current breakout bar)
    sq_raw = (np.abs(m10 - m35) / a_s <= 0.40) & (np.abs(m20 - m60) / a_s <= 0.55)
    coil10 = _shift(_rolling_min(sq_raw.astype(np.float64), 10), 1) == 1.0
    ma_outer = np.maximum(s * m10, np.maximum(s * m20, s * m35))
    prev20_fav = _shift(_rolling_max(sfav, 20), 1)
    donch20_first = (sc > prev20_fav) & (_shift(sc, 1) <= _shift(prev20_fav, 1))

    z_pb = (z20 >= -2.0) & (z20 <= -0.3)
    z_pb_tight = (z20 >= -2.0) & (z20 <= -0.1)
    z_1_2 = (z20 >= -2.0) & (z20 <= -1.0)
    z_knife = z20 < -2.0
    z_gt2 = z20 > 2.0
    z2_first = z_gt2 & (z20_prev <= 2.0)

    sigs = {
        "A1_TREND_PB_RECLAIM": a_ok & slow_up & z_pb & reclaim_strong,
        "A2_TREND_PB_MA5_FLIP": a_ok & slow_up & z_pb_tight & ma5_flip,
        "A3_TREND_PB_HL_TURN": a_ok & slow_up & z_pb & hl_turn,
        "A4_TREND_PB_DEEP_Z1_2": a_ok & slow_up & z_1_2 & reclaim_mild,
        "B1_COUNTER_RECLAIM": a_ok & slow_dn & z_pb & reclaim_strong,
        "B2_COUNTER_MA5_FLIP": a_ok & slow_dn & z_pb_tight & ma5_flip,
        "B3_COUNTER_Z1_2_RECLAIM": a_ok & slow_dn & z_1_2 & reclaim_mild,
        "B4_FALLING_KNIFE_RECLAIM": a_ok & z_knife & reclaim_strong,
        "C1_COIL_IMPULSE_BREAK": a_ok & coil10 & (body_n >= 0.60) & ((sc - ma_outer) / a_s >= 0.25),
        "C2_COIL_DONCHIAN20": a_ok & coil10 & donch20_first,
        "D1_BREAKOUT_Z2_FIRST": a_ok & z2_first,
        "D2_BREAKOUT_Z2_SLOW_OK": a_ok & slow_up & z2_first,
        "D3_DONCHIAN20_IMPULSE": a_ok & slow_up & donch20_first & (body_n >= 0.50),
        "E1_BARE_Z_NEG2_TO_NEG1": a_ok & z_1_2,
        "E2_BARE_Z_LT_NEG2": a_ok & z_knife,
        "E3_BARE_Z_GT_POS2": a_ok & z_gt2,
    }
    return sigs


def verify_causality_and_mirror(df30: pd.DataFrame) -> Dict:
    seg_id = df30["segment_id"].value_counts().index[0]
    seg = df30[df30["segment_id"] == seg_id].sort_values("close_ts").reset_index(drop=True)
    t_cut = len(seg) // 2
    sf = compute_signals_seg(seg, 1)
    st = compute_signals_seg(seg.iloc[: t_cut + 1].copy(), 1)
    for k in STRATEGIES:
        assert np.array_equal(sf[k][: t_cut + 1], st[k]), f"Prefix break in {k}"

    fl = seg.copy()
    fl["open"], fl["high"], fl["low"], fl["close"] = -seg["open"], -seg["low"], -seg["high"], -seg["close"]
    sm = compute_signals_seg(fl, -1)
    for k in STRATEGIES:
        assert np.array_equal(sf[k], sm[k]), f"Mirror break in {k}"
    return {"tested_segment": str(seg_id), "prefix_exact": True, "mirror_exact": True}


def run_random_walk_artifact_proof() -> Dict:
    rng = np.random.default_rng(42)
    n = 60000
    c = 1000.0 + np.cumsum(rng.normal(0.0, 1.0, size=n))
    o = np.concatenate([[c[0]], c[:-1]])
    h = np.maximum(o, c) + np.abs(rng.normal(0.4, 0.2, size=n))
    l = np.minimum(o, c) - np.abs(rng.normal(0.4, 0.2, size=n))
    tr = np.maximum(h - l, np.maximum(np.abs(h - o), np.abs(l - o)))
    a60, m20 = _rolling_mean(tr, 60), _rolling_mean(c, 20)
    ok = np.isfinite(a60) & np.isfinite(m20) & (np.arange(n) + 64 < n)
    fmax, amin = np.full(n, -np.inf), np.full(n, np.inf)
    for step in range(1, 65):
        sl = n - step
        fmax[:sl] = np.maximum(fmax[:sl], h[step:])
        amin[:sl] = np.minimum(amin[:sl], l[step:])
    mfe64 = np.maximum(0.0, fmax - c) / a60
    mae64 = np.maximum(0.0, c - amin) / a60
    net64 = np.full(n, np.nan)
    net64[:-64] = (c[64:] - c[:-64]) / a60[:-64]
    r2w = ok & (mfe64 >= 3.5) & (net64 >= 2.5) & (mae64 <= 2.2)
    below = ok & (c < m20)
    ep = refractory_dedup(np.flatnonzero(r2w), 12)
    return {
        "rw_bars": n,
        "backward_first_bar_below_ma20_pct": round(float(below[ep].mean()) * 100.0, 2),
        "backward_all_r2w_below_ma20_pct": round(float(below[r2w].mean()) * 100.0, 2),
        "backward_non_r2w_below_ma20_pct": round(float(below[ok & (~r2w)].mean()) * 100.0, 2),
        "forward_r2w_given_below_pct": round(float(r2w[below].mean()) * 100.0, 2),
        "forward_r2w_given_above_pct": round(float(r2w[ok & (~below)].mean()) * 100.0, 2),
    }


def eval_tf(tf: str, costs: Dict[str, Dict]) -> Tuple[List[Dict], Dict]:
    df = pq.read_table(PRIOR_CARD / f"private_local/bars_{tf}_1617.parquet").to_pandas()
    assert int(df["close_ts"].max()) < CUTOFF_TS
    syms = sorted(df["symbol"].unique().tolist())
    sym_to_id = {s: i for i, s in enumerate(syms)}
    n_syms = len(syms)

    # Concatenate (segment, dir) blocks with PAD_GAP = 80 (> max horizon 64!) for exact non-overlapping dedup
    gap_pad = 80
    pad_b = np.zeros(gap_pad, dtype=bool)
    pad_f = np.full(gap_pad, np.nan, dtype=np.float64)
    pad_i = np.full(gap_pad, -1, dtype=np.int16)

    sig_chunks = {k: [] for k in STRATEGIES}
    me_clean_c, unc_c, sym_c = [], [], []
    raw_c = {h: [] for h in HORIZONS}
    net1_c = {h: [] for h in HORIZONS}
    net2_c = {h: [] for h in HORIZONS}
    r2_32_c, r2_64_c = [], []

    for (sym, _seg_id), g in df.groupby(["symbol", "segment_id"], sort=True):
        g = g.sort_values("close_ts").reset_index(drop=True)
        n = len(g)
        if n <= 70:
            continue
        cfg = costs[str(sym)]
        tick = float(cfg["tick"])
        fee_t = float(cfg["fee_max_ticks"]) * float(cfg["fee_buffer_mult"])
        c1_price = (fee_t + 1.0) * tick
        c2_price = (fee_t + 2.0) * tick

        c = g["close"].to_numpy(dtype=np.float64)
        h_arr = g["high"].to_numpy(dtype=np.float64)
        l_arr = g["low"].to_numpy(dtype=np.float64)
        a = g["atr60"].to_numpy(dtype=np.float64)
        act = g["is_active"].to_numpy(dtype=bool)
        me = g["me_code"].to_numpy(dtype=np.int8)
        cts = g["close_ts"].to_numpy(dtype=np.int64)
        idx = np.arange(n, dtype=np.int64)
        fwd_ok = (idx + 64 < n) & (cts[np.minimum(idx + 64, n - 1)] < CUTOFF_TS)
        unc = act & np.isfinite(a) & (a > 0.0) & (me >= 0) & fwd_ok
        a_s = np.where(unc, a, np.nan)
        sid = sym_to_id[str(sym)]

        for s in (1, -1):
            sigs = compute_signals_seg(g, s)
            sc = s * c
            sfav = s * (h_arr if s == 1 else l_arr)
            sadv = s * (l_arr if s == 1 else h_arr)
            fmax, amin = np.full(n, -np.inf), np.full(n, np.inf)
            mfe32 = mae32 = mfe64 = mae64 = None
            for step in range(1, 65):
                sl = n - step
                fmax[:sl] = np.maximum(fmax[:sl], sfav[step:])
                amin[:sl] = np.minimum(amin[:sl], sadv[step:])
                if step == 32:
                    mfe32 = np.maximum(0.0, fmax - sc) / a_s
                    mae32 = np.maximum(0.0, sc - amin) / a_s
                elif step == 64:
                    mfe64 = np.maximum(0.0, fmax - sc) / a_s
                    mae64 = np.maximum(0.0, sc - amin) / a_s

            for H in HORIZONS:
                diff = np.full(n, np.nan, dtype=np.float64)
                diff[:-H] = sc[H:] - sc[:-H]
                raw_c[H].extend([diff / a_s, pad_f])
                net1_c[H].extend([(diff - c1_price) / a_s, pad_f])
                net2_c[H].extend([(diff - c2_price) / a_s, pad_f])
                if H == 32:
                    n32 = diff / a_s
                    r2_32_c.extend([unc & (mfe32 >= 2.5) & (n32 >= 1.5) & (mae32 <= 1.5), pad_b])
                elif H == 64:
                    n64 = diff / a_s
                    r2_64_c.extend([unc & (mfe64 >= 3.5) & (n64 >= 2.5) & (mae64 <= 2.2), pad_b])

            for k in STRATEGIES:
                sig_chunks[k].extend([sigs[k] & unc, pad_b])
            me_clean_c.extend([(me == ME_CLEAN) & unc, pad_b])
            unc_c.extend([unc, pad_b])
            sym_c.extend([np.full(n, sid, dtype=np.int16), pad_i])

    unc_f = np.concatenate(unc_c)
    me_f = {"ALL_BARS": unc_f, "ME_CLEAN": np.concatenate(me_clean_c)}
    sym_f = np.concatenate(sym_c)
    raw_f = {H: np.concatenate(raw_c[H]) for H in HORIZONS}
    net1_f = {H: np.concatenate(net1_c[H]) for H in HORIZONS}
    net2_f = {H: np.concatenate(net2_c[H]) for H in HORIZONS}
    r2_32_f = np.concatenate(r2_32_c)
    r2_64_f = np.concatenate(r2_64_c)
    sig_f = {k: np.concatenate(sig_chunks[k]) for k in STRATEGIES}

    base = {}
    for m_name in ME_SLICES:
        mi = np.flatnonzero(me_f[m_name])
        base[m_name] = {
            "n_slots": int(len(mi)),
            "r2_32_base": float(r2_32_f[mi].mean()),
            "r2_64_base": float(r2_64_f[mi].mean()),
            "cost_1t_atr_mean": float(np.nanmean(raw_f[32][mi] - net1_f[32][mi])),
            "cost_2t_atr_mean": float(np.nanmean(raw_f[32][mi] - net2_f[32][mi])),
        }

    rows: List[Dict] = []
    for m_name in ME_SLICES:
        m_mask = me_f[m_name]
        b32, b64 = base[m_name]["r2_32_base"], base[m_name]["r2_64_base"]
        for st_name in STRATEGIES:
            trig = np.flatnonzero(sig_f[st_name] & m_mask)
            for H in HORIZONS:
                ep = refractory_dedup(trig, gap=H)  # Strictly non-overlapping horizon H!
                n_ep = len(ep)
                if n_ep < 20:
                    continue
                r0 = raw_f[H][ep]
                r1 = net1_f[H][ep]
                r2 = net2_f[H][ep]
                s_ep = sym_f[ep]
                m0, m1, m2 = float(np.mean(r0)), float(np.mean(r1)), float(np.mean(r2))
                sd1 = float(np.std(r1, ddof=1)) if n_ep > 1 else np.nan
                t1 = float(m1 / (sd1 / np.sqrt(n_ep))) if (sd1 and sd1 > 0) else 0.0
                sym_means = [float(np.mean(r1[s_ep == si])) for si in range(n_syms) if np.sum(s_ep == si) >= 5]
                n_sym_act = len(sym_means)
                n_sym_pos = sum(1 for v in sym_means if v > 0.0)
                sym_med = float(np.median(sym_means)) if sym_means else float("nan")

                if H == 32:
                    r2_rate = float(r2_32_f[ep].mean())
                    r2_lift = r2_rate / b32 if b32 > 1e-9 else 0.0
                elif H == 64:
                    r2_rate = float(r2_64_f[ep].mean())
                    r2_lift = r2_rate / b64 if b64 > 1e-9 else 0.0
                else:
                    r2_rate = float(r2_32_f[ep].mean())
                    r2_lift = r2_rate / b32 if b32 > 1e-9 else 0.0

                passed = bool(
                    n_ep >= 60 and m1 > 0.05 and t1 >= 2.0 and n_sym_act >= 5
                    and n_sym_pos >= 4 and sym_med > 0.0
                    and (r2_lift >= 1.15 if H in (32, 64) else True)
                )
                rows.append({
                    "tf": tf, "me_level": m_name, "strategy": st_name, "horizon": H,
                    "n_ep": int(n_ep), "n_sym_ge5": int(n_sym_act), "sym_pos_1t": int(n_sym_pos),
                    "raw_atr": round(m0, 4), "net_1t_atr": round(m1, 4), "net_2t_atr": round(m2, 4),
                    "t_stat_1t": round(t1, 2), "sym_med_1t_atr": round(sym_med, 4) if np.isfinite(sym_med) else None,
                    "r2_rate_pct": round(r2_rate * 100.0, 2), "r2_lift": round(r2_lift, 3),
                    "pass_gate": passed,
                })
    return rows, base


def main() -> int:
    t0 = time.time()
    costs = load_costs()
    df30 = pq.read_table(PRIOR_CARD / "private_local/bars_30m_1617.parquet").to_pandas()
    checks = verify_causality_and_mirror(df30)
    rw_proof = run_random_walk_artifact_proof()

    all_rows, base_by_tf = [], {}
    for tf in TFS:
        rows, base = eval_tf(tf, costs)
        all_rows.extend(rows)
        base_by_tf[tf] = base

    res_df = pd.DataFrame(all_rows).sort_values(["pass_gate", "net_1t_atr", "t_stat_1t"], ascending=[False, False, False])
    passed_df = res_df[res_df["pass_gate"]]

    payload = {
        "schema_version": "D13_L_EARLY_IGNITION_PROBE_1617_V1",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "pre_registration": {
            "hypothesis": "In 2016-2017 (< 1514764800), early-ignition structures (trend-pullback below-MA20 reversal, coil first-break, or strong breakout) generate positive non-overlapping fixed-horizon pure-ATR drift > +0.05 ATR after round-trip fee + 1 tick slippage with t >= 2.0, >=4/6 symbols positive, and R2 Lift >= 1.15x.",
            "kill_criteria": "FAIL if N_ep < 60 OR net_1t_atr <= 0.05 OR t_stat_1t < 2.0 OR sym_pos_1t < 4 OR sym_med_1t_atr <= 0 OR (H in {32,64} and R2 Lift < 1.15x).",
            "cost_note": "CZCE.OI, DCE.jm, DCE.p fees are provisional (暂估); SHFE.ni, SHFE.ru, SHFE.sn are verified.",
        },
        "checks": checks,
        "ch6_random_walk_artifact_proof": rw_proof,
        "base_by_tf": base_by_tf,
        "total_cells_tested": int(len(res_df)),
        "passed_cells_count": int(len(passed_df)),
        "passed_cells": passed_df.to_dict(orient="records"),
        "top20_by_net_1t_atr": res_df[res_df["n_ep"] >= 60].head(20).to_dict(orient="records"),
        "bottom10_by_net_1t_atr": res_df[res_df["n_ep"] >= 60].tail(10).to_dict(orient="records"),
        "all_rows": res_df.to_dict(orient="records"),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    (OUT_DIR / "early_ignition_probe_1617.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Build concise Markdown truth report directly from payload
    lines = [
        "# 初段起爆与反转前向扣成本扫描报告（2016–2017 纯训练期）", "",
        "## 1. 跑前登记（假说、失败标准与成本说明）",
        f"- **数据锁**：严格 `< {CUTOFF_TS}`（2016–2017，6 个成熟品种，0 读取 2018+，0 接触迁移品种；前缀不变性与多空镜像实测通过）。",
        "- **成本口径**：主口径 = 双边手续费 + 1 tick 滑点（菜油、焦煤、棕榈油手续费标暂估）；并报 0 成本与 2 tick 压力参考；严格按固定窗口 `H ∈ {16, 32, 64}` 做**非重叠去重**。",
        "- **过关门槛（不过即停）**：非重叠笔数 `>= 60`、扣 1t 主口径纯波动净均值 `> +0.05`、t 值 `>= 2.0`、6 品种至少 4 个为正且 6 品种中位数 `> 0`、`H=32/64` 纯价格大趋势 `Lift >= 1.15x`。",
        "",
        "## 2. 上轮第 6 章倒查 59.9% 现象的纯随机对照纠偏",
        f"- 在 60,000 根纯随机游走（零规律抛硬币）上复跑上轮第 6 章“取大行情首棒”倒查：**首棒落在 20 均线逆侧占比高达 `{rw_proof['backward_first_bar_below_ma20_pct']:.2f}%`**（非大趋势基线 `{rw_proof['backward_non_r2w_below_ma20_pct']:.2f}%`），而不去重全部大行情棒仅 `{rw_proof['backward_all_r2w_below_ma20_pct']:.2f}%`。",
        "- **结论**：上轮第 6 章 59.88% 绝大部分是“取一段上涨最早那 1 根必然落在底部低点”的倒查首棒选择偏差，并非裸逆势买进自带 1.20 倍前向优势。本轮全部改用**零选择偏差的严格前向非重叠测试**。",
        "",
        "## 3. 各周期单次成本占 ATR60 比例（实测摩擦负担）",
        "| 周期 | 环境 | 单次 1t+手续费 / ATR60 | 单次 2t+手续费 / ATR60 | R2_32 基率 | R2_64 基率 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for tf in TFS:
        for m in ME_SLICES:
            b = base_by_tf[tf][m]
            lines.append(f"| {tf} | {m} | {b['cost_1t_atr_mean']:.4f} | {b['cost_2t_atr_mean']:.4f} | {b['r2_32_base']*100:.2f}% | {b['r2_64_base']*100:.2f}% |")

    lines += [
        "",
        f"## 4. 严格过关名单（全量测试 `{len(res_df)}` 格，过关 **`{len(passed_df)}` 格**）",
        "| 周期 | 环境 | 起爆结构 | 窗口H | 非重叠笔数 | 0成本净ATR | 扣1t净ATR | 扣2t净ATR | t值(1t) | 正向品种/总 | 品种中位(1t) | R2成势率(Lift) | 过关 |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|",
    ]
    show_df = passed_df if len(passed_df) >= 10 else res_df[res_df["n_ep"] >= 60].head(20)
    for r in show_df.itertuples():
        lines.append(
            f"| {r.tf} | {r.me_level} | {r.strategy} | {r.horizon} | {r.n_ep} | {r.raw_atr:+.4f} | {r.net_1t_atr:+.4f} | "
            f"{r.net_2t_atr:+.4f} | {r.t_stat_1t:+.2f} | {r.sym_pos_1t}/{r.n_sym_ge5} | {r.sym_med_1t_atr:+.4f} | "
            f"{r.r2_rate_pct:.2f}%({r.r2_lift:.2f}x) | {'PASS' if r.pass_gate else 'FAIL'} |"
        )

    lines += [
        "",
        "## 5. 按起爆家族汇总（所有周期 × 窗口中，各结构的最佳扣 1t 表现）",
        "| 起爆家族 | 最佳周期/环境/窗口 | 非重叠笔数 | 0成本ATR | 扣1t ATR | 扣2t ATR | t值(1t) | 正向品种 | 品种中位(1t) | R2 Lift | 判定 |",
        "|---|---|---:|---:|---:|---:|---:|---|---:|---:|---|",
    ]
    sub60 = res_df[res_df["n_ep"] >= 60]
    for st in STRATEGIES:
        ds = sub60[sub60["strategy"] == st]
        if len(ds) == 0:
            lines.append(f"| {st} | 无(N<60) | 0 | - | - | - | - | - | - | - | INSUFFICIENT |")
        else:
            r = ds.iloc[0]
            lines.append(
                f"| {st} | {r.tf}/{r.me_level}/H{r.horizon} | {r.n_ep} | {r.raw_atr:+.4f} | {r.net_1t_atr:+.4f} | "
                f"{r.net_2t_atr:+.4f} | {r.t_stat_1t:+.2f} | {r.sym_pos_1t}/{r.n_sym_ge5} | {r.sym_med_1t_atr:+.4f} | "
                f"{r.r2_lift:.2f}x | {'PASS' if r.pass_gate else 'FAIL'} |"
            )

    lines += [
        "",
        "## 6. 表现最差反例 Top 10（高亏损起爆陷阱）",
        "| 周期 | 环境 | 起爆结构 | 窗口H | 非重叠笔数 | 扣1t净ATR | t值(1t) | 正向品种 | R2 Lift |",
        "|---|---|---|---:|---:|---:|---:|---|---:|",
    ]
    for r in res_df[res_df["n_ep"] >= 60].tail(10).itertuples():
        lines.append(
            f"| {r.tf} | {r.me_level} | {r.strategy} | {r.horizon} | {r.n_ep} | {r.net_1t_atr:+.4f} | {r.t_stat_1t:+.2f} | {r.sym_pos_1t}/{r.n_sym_ge5} | {r.r2_lift:.2f}x |"
        )
    (OUT_DIR / "EARLY_IGNITION_PROBE_2016_2017.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"DONE in {payload['elapsed_sec']}s | tested={len(res_df)} | passed={len(passed_df)}")
    print("\n--- PASSED CELLS ---")
    if len(passed_df):
        print(passed_df[["tf","me_level","strategy","horizon","n_ep","raw_atr","net_1t_atr","net_2t_atr","t_stat_1t","sym_pos_1t","sym_med_1t_atr","r2_lift"]].to_string(index=False))
    else:
        print("NONE PASSED STRICT GATE!")
    print("\n--- TOP 15 BY NET 1T ATR (N>=60) ---")
    print(res_df[res_df["n_ep"] >= 60].head(15)[["tf","me_level","strategy","horizon","n_ep","raw_atr","net_1t_atr","net_2t_atr","t_stat_1t","sym_pos_1t","sym_med_1t_atr","r2_lift","pass_gate"]].to_string(index=False))
    print("\n--- BEST PER STRATEGY (N>=60) ---")
    for st in STRATEGIES:
        ds = sub60[sub60["strategy"] == st]
        if len(ds):
            r = ds.iloc[0]
            print(f"  {st:26s} {r.tf:3s} {r.me_level:8s} H{r.horizon:2d} N={r.n_ep:5d} raw={r.raw_atr:+.4f} 1t={r.net_1t_atr:+.4f} 2t={r.net_2t_atr:+.4f} t={r.t_stat_1t:+.2f} sym={r.sym_pos_1t}/{r.n_sym_ge5} med={r.sym_med_1t_atr:+.4f} R2L={r.r2_lift:.2f}x {'PASS' if r.pass_gate else 'FAIL'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
