#!/usr/bin/env python3
"""
Run 87: S-trend 第一阶段（均线开始拉开）几何量化 · A 关「认眼光」
====================================================================
依据：本文件夹 plan.md（ZPJ 2026-11-12 批准；第 8 节为批准时的决定）。
治理：
1. 跑前已在 RUN_REGISTRY.md 登记 Run 87。
2. 数据截点钉死 DATA_CUTOFF = 2026-11-11T15:00:00+08:00；天勤原生切法；行情经 research-ui/data_adapter.py。
3. 不碰 live_monitor/config.json（sha256[:12] = a3fb45951b97），只读样本 JSON，不改其他 run 文件。
4. 只做描述 / 区分度（AUC），不产生交易；report.md 全部数字由 results.json 生成并经 core.verify_report_numbers_in_json 校验。
"""

from __future__ import annotations

import bisect
import datetime as dt
import gzip
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

sys.dont_write_bytecode = True

RUN_DIR = Path(__file__).resolve().parent
ROOT = RUN_DIR.parents[2]
for p in (ROOT, ROOT / "research-ui"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter  # noqa: E402
import e08_backtest.core_v1 as core  # noqa: E402
from e08_backtest.core_v1.timeline import TF_SECONDS  # noqa: E402

DATA_CUTOFF = "2026-11-11T15:00:00+08:00"
CUTOFF_TS = int(core.parse_data_cutoff(DATA_CUTOFF)[0] or 0)
RNG_SEED = 20261112
BOOTSTRAP_B = 1000
BG_CAP_PER_COMBO = 5000
LOOKBACK_MULT = 3          # 样本：判断点前回看 3*s 根找交叉；第一阶段终点最多找 3*s 根
PRE_MIN_CONTIG_MULT = 2    # 交叉那根之前至少连续 2*s+2 根
END_MODES = ("E1", "E2", "E3", "E4")
KAPPA = {"E1": 0.5, "E3": 0.75}
MAIN_END = "E1"
BASE_ER_V = 0.5
BASE_HUB_CROSSES = 3

SAMPLES_0012_DIR = ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume" / "系统记录" / "samples"
SAMPLES_0015_DIR = ROOT / "strategy-research-v2" / "STR-V2-0015_行情演变研究_NiceTrend" / "系统记录" / "samples"
OBJ_SHA256_DIR = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
LABELS_PATH = ROOT / "knowledge" / "s_trend_eye_labels.jsonl"
LIVE_CONFIG_PATH = ROOT / "live_monitor" / "config.json"

A0_SAMPLES = ["S-0386", "S-0388", "S-0391", "S-0392"]
A0_OTHER_CONV = {"S-0388": 1.057, "S-0391": 0.675, "S-0392": 1.972}  # 对话 1beebe50 临时计算的 g_max/ATR_J（s 切法）

MEASURES = ["M1a", "M1b", "M2", "M3a", "M3b", "M3c", "M4", "M5", "M6", "C1", "C2", "C3"]
MAIN_HYP = ["M1a", "M1b", "M3a", "M4", "M5"]
MEASURE_CN = {
    "M1a": "拉开幅度（ATR·√(f/5) 尺子）",
    "M1b": "拉开幅度（交叉前收益去均值σ·√Σw² 尺子）",
    "M2": "拉开时钟 (t_e−t_c+1)/f",
    "M3a": "慢线起步（v_s(t_e)>0 且 > v_s(t_c)）",
    "M3b": "慢线跟随度 v_s(t_e) ÷ 快线峰值速度（只描述）",
    "M3c": "慢线速度增量 ÷ 快线峰值速度",
    "M4": "拉开段快线速度锯齿率（单峰之外的来回跳动 ÷ 总变差，越小越连贯）",
    "M5": "大 K 集中度（最大一根顺势 K ÷ 全部顺势涨幅，越小越匀）",
    "M6": "慢线顺风（掉出窗口的旧 K，÷ 快线峰值速度）",
    "C1": "对照：峰值间距 ÷ ATR",
    "C2": "对照：快线峰值速度 ÷ ATR",
    "C3": "对照：交叉后根数 t_e−t_c",
}
SCALE_TF_PAIRS = [("5m", "10m"), ("15m", "30m"), ("30m", "60m"), ("60m", "120m"), ("120m", "240m"),
                  ("1d", "2d"), ("2d", "4d"), ("4d", "8d")]


# ==============================================================================
# 1. 工具
# ==============================================================================
def r4(x: Any) -> Any:
    if x is None:
        return None
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    xf = float(x)
    if not math.isfinite(xf):
        return None
    return round(xf, 4)


def normalize_symbol_root(contract_id: str) -> str:
    raw = str(contract_id or "").replace("tianqin:", "").replace("KQ.i@", "").strip()
    if raw == "SSE.000852":
        return "CFFEX.IM"
    m = re.match(r"^([A-Z]+\.[a-zA-Z]+)", raw)
    return m.group(1) if m else raw


def iso_week(ts: int) -> str:
    # 行情 time 字段是"上海墙钟当 UTC"的秒数（与 Run 76 一致按 UTC 解）
    d = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def adjacent_weeks(ts: int) -> list[str]:
    return [iso_week(int(ts) + k * 7 * 86400) for k in (-1, 0, 1)]


def native_tf(tf: str) -> str:
    return tf[1:] if tf.startswith("s") and tf[1:] in TF_SECONDS else tf


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def kernel_sqrt_sumsq(f: int, s: int) -> float:
    w = []
    for i in range(0, s - 1):
        if i <= f - 1:
            w.append((i + 1) * (1.0 / f - 1.0 / s))
        else:
            w.append((s - 1 - i) / s)
    return math.sqrt(sum(x * x for x in w))


# ==============================================================================
# 2. 行情加载与序列准备
# ==============================================================================
_SERIES: dict[tuple[str, str], dict[str, Any] | None] = {}


def _filter_bars(bars: list[dict[str, Any]], tf: str) -> list[dict[str, Any]]:
    tf_sec = TF_SECONDS.get(tf)
    out = []
    for b in bars:
        if not b.get("is_complete", True):
            continue
        t = int(b["time"])
        if t > CUTOFF_TS:
            continue
        if tf_sec is not None and tf_sec < 86400 and t + tf_sec > CUTOFF_TS:
            continue
        out.append(b)
    return out


def build_series(bars: list[dict[str, Any]], periods: set[int]) -> dict[str, Any]:
    prep = core.prepare_series(bars, include_long_mas=False)
    extra = tuple(sorted(p for p in periods if p not in prep["M"]))
    if extra:
        core.ensure_long_mas(prep, extra)
    n = prep["n"]
    valid = np.asarray(prep["valid"], dtype=bool)
    resets = np.asarray(prep["resets"], dtype=bool)
    C = np.asarray(prep["C"], dtype=float)
    C[~valid] = np.nan
    A = np.asarray([np.nan if a is None else a for a in prep["A"]], dtype=float)
    M = {p: np.asarray([np.nan if v is None else v for v in prep["M"][p]], dtype=float) for p in prep["M"]}
    times = np.asarray([int(b["time"]) for b in bars], dtype=np.int64)
    dC = np.full(n, np.nan)
    dC[1:] = C[1:] - C[:-1]
    bad = ~valid | resets
    dC[bad] = np.nan
    dC[1:][bad[:-1]] = np.nan
    return {"n": n, "C": C, "A": A, "M": M, "times": times, "dC": dC,
            "contig": np.asarray(prep["contig_run"], dtype=np.int64), "prep": prep}


def load_series(cid: str, tf: str, periods: set[int]) -> dict[str, Any] | None:
    key = (cid, tf)
    if key in _SERIES:
        ser = _SERIES[key]
        if ser is not None:
            miss = {p for p in periods if p not in ser["M"]}
            if miss:
                core.ensure_long_mas(ser["prep"], tuple(sorted(miss)))
                for p in miss:
                    ser["M"][p] = np.asarray([np.nan if v is None else v for v in ser["prep"]["M"][p]], dtype=float)
        return ser
    sym = cid.replace("tianqin:", "")
    try:
        res = data_adapter.bars(ROOT, sym, tf, limit=0, contract_id=cid, copy_result=False)
        bars = _filter_bars(list(res.get("bars") or []), tf)
    except Exception:
        bars = []
    if len(bars) < 50:
        _SERIES[key] = None
        return None
    ser = build_series(bars, set(periods))
    ser["cid"], ser["tf"] = cid, tf
    _SERIES[key] = ser
    return ser


def load_frozen_snapshot_bars(snap_rel: str) -> list[dict[str, Any]]:
    if not snap_rel:
        return []
    p = ROOT / snap_rel
    if not p.is_file():
        return []
    raw = gzip.open(p, "rt", encoding="utf-8").read() if str(p).endswith(".gz") else p.read_text(encoding="utf-8")
    d = json.loads(raw)
    if d.get("schema") == "frozen-dataset-ref/v1":
        gz = OBJ_SHA256_DIR / f"{d['sha256']}.json.gz"
        if gz.is_file():
            d = json.loads(gzip.open(gz, "rt", encoding="utf-8").read())
    bars = d.get("bars") or (d.get("dataset_snapshot") or {}).get("bars") or []
    return [b for b in bars if b.get("is_complete", True) and int(b["time"]) <= CUTOFF_TS]


# ==============================================================================
# 3. 第一阶段几何
# ==============================================================================
class PairView:
    """一条序列 × 一对均线 × 一个方向 上的全部派生数组。"""

    def __init__(self, ser: dict[str, Any], f: int, s: int, side: int):
        self.ser, self.f, self.s, self.side = ser, f, s, side
        Mf, Ms = ser["M"][f], ser["M"][s]
        self.n = ser["n"]
        self.g = side * (Mf - Ms)
        self.vf = np.full(self.n, np.nan)
        self.vs = np.full(self.n, np.nan)
        self.vf[1:] = side * (Mf[1:] - Mf[:-1])
        self.vs[1:] = side * (Ms[1:] - Ms[:-1])
        self.r = side * ser["dC"]
        self.C, self.A, self.contig = ser["C"], ser["A"], ser["contig"]
        self.sqrtW = kernel_sqrt_sumsq(f, s)

    def crosses(self) -> np.ndarray:
        g = self.g
        ok = np.isfinite(g[1:]) & np.isfinite(g[:-1])
        idx = np.nonzero(ok & (g[1:] > 0) & (g[:-1] <= 0))[0] + 1
        return idx

    def stage1(self, tc: int, mode: str) -> tuple[dict[str, Any] | None, str]:
        f, s = self.f, self.s
        g, vf, vs, r, C, A = self.g, self.vf, self.vs, self.r, self.C, self.A
        n = self.n
        if tc - s - 1 < 0 or self.contig[tc] < PRE_MIN_CONTIG_MULT * s + 2:
            return None, "history_short"
        if not (np.isfinite(A[tc]) and A[tc] > 0):
            return None, "atr_nan"
        te = None
        conf = None
        run_max = -np.inf
        for k in range(tc, min(tc + LOOKBACK_MULT * s, n - 3) + 1):
            if not np.isfinite(g[k]) or not np.isfinite(vf[k]):
                return None, "nan_in_stage"
            if k > tc and g[k] <= 0:
                return None, "recross_before_end"
            if mode in KAPPA:
                # 减缓确认：快线速度跌到本段峰值的 κ 倍以下（含回头）；t_e = 确认那根，收盘即知
                if k > tc and run_max > 0 and vf[k] <= KAPPA[mode] * run_max:
                    te, conf = k, k
                    break
                run_max = max(run_max, vf[k])
            elif mode == "E4":
                if np.isfinite(vf[k + 2]) and vf[k + 1] < vf[k] and vf[k + 2] < vf[k + 1]:
                    te, conf = k, k + 2
                    break
            elif mode == "E2":
                if np.isfinite(g[k + 1]) and g[k + 1] - g[k] <= 0:
                    te, conf = k, k + 1
                    break
        if te is None:
            return None, "no_end"
        if self.contig[conf] != self.contig[tc] + (conf - tc):
            return None, "gap_in_stage"
        seg = slice(tc, te + 1)
        atr = float(A[tc])
        gmax = float(np.nanmax(g[seg]))
        vf_seg = vf[seg]
        vfmax = float(np.nanmax(vf_seg))
        pre_r = r[tc - s: tc]  # s 根收益（带方向；std 与方向无关）
        if np.isnan(pre_r).any():
            return None, "nan_pre"
        sig = float(np.std(pre_r, ddof=1)) if len(pre_r) > 1 else float("nan")
        out: dict[str, Any] = {"tc": int(tc), "te": int(te), "conf": int(conf)}
        out["M1a"] = gmax / (atr * math.sqrt(f / 5.0))
        out["M1b"] = gmax / (sig * self.sqrtW) if sig > 0 else float("nan")
        out["M2"] = (te - tc + 1) / f
        out["M3a"] = 1.0 if (vs[te] > 0 and vs[te] > vs[tc]) else 0.0
        out["M3b"] = float(vs[te] / vfmax) if vfmax > 0 else float("nan")
        out["M3c"] = float((vs[te] - vs[tc]) / vfmax) if vfmax > 0 else float("nan")
        # M4 快线速度锯齿率：理想的拉开段快线速度是"先升后降"的单峰；
        # 单峰路径的最小总变差 = (峰 − 起点) + (峰 − 终点)，多出来的来回跳动占总变差的比例 ∈ [0,1)
        if te - tc >= 2:
            tvar = float(np.abs(np.diff(vf_seg)).sum())
            tvmin = (vfmax - vf[tc]) + (vfmax - vf[te])
            out["M4"] = float((tvar - tvmin) / tvar) if tvar > 0 else 0.0
        else:
            out["M4"] = float("nan")
        # M5 大 K 集中度：最大一根顺势 K 占快线窗口起点到 t_e 全部顺势涨幅的比例 ∈ (0,1]
        rr = r[tc - f + 1: te + 1]
        up = float(np.maximum(rr, 0.0).sum()) if not np.isnan(rr).any() else float("nan")
        out["M5"] = float(np.max(rr) / up) if (up and up > 0) else float("nan")
        ex = r[te + 1 - s: te + f + 1 - s]
        out["M6"] = float((-ex.sum() / s) / vfmax) if (vfmax > 0 and not np.isnan(ex).any()) else float("nan")
        out["C1"] = gmax / atr
        out["C2"] = vfmax / atr
        out["C3"] = float(te - tc)
        # 底子
        c0, c1 = C[tc - 1 - s], C[tc - 1]
        net = self.side * (c1 - c0)
        path = float(np.nansum(np.abs(self.ser["dC"][tc - s: tc])))
        er = abs(c1 - c0) / path if path > 0 else 0.0
        gw = g[tc - s: tc]
        sg = np.where(gw > 0, 1, -1)
        ncross = int(np.sum(sg[1:] != sg[:-1]))
        if er >= BASE_ER_V and net < 0:
            base = "V"
        elif ncross >= BASE_HUB_CROSSES:
            base = "hub"
        else:
            base = "quiet"
        out.update({"base": base, "base_er": er, "base_netz": net / (atr * math.sqrt(s)), "base_ncross": ncross})
        return out, "ok"


# ==============================================================================
# 4. 加权 AUC 与聚类自助
# ==============================================================================
class AucEngine:
    def __init__(self, xp, cp, xb, wb, cb, draws_p, draws_b):
        mp, mb = np.isfinite(xp), np.isfinite(xb)
        self.xp, self.cp = xp[mp], cp[mp]
        xb, wb, cb = xb[mb], wb[mb], cb[mb]
        order = np.argsort(xb, kind="mergesort")
        self.xs, self.ws, self.cs = xb[order], wb[order], cb[order]
        self.lo = np.searchsorted(self.xs, self.xp, "left")
        self.hi = np.searchsorted(self.xs, self.xp, "right")
        self.draws_p, self.draws_b = draws_p, draws_b
        self.n_pos, self.n_bg = int(len(self.xp)), int(len(self.xs))

    def _auc(self, wp, ws):
        cw = np.concatenate([[0.0], np.cumsum(ws)])
        tot_b, tot_p = cw[-1], wp.sum()
        if tot_b <= 0 or tot_p <= 0:
            return float("nan")
        below = cw[self.lo]
        eq = cw[self.hi] - cw[self.lo]
        return float(np.sum(wp * (below + 0.5 * eq)) / (tot_p * tot_b))

    def point(self):
        if self.n_pos == 0 or self.n_bg == 0:
            return float("nan")
        return self._auc(np.ones(self.n_pos), self.ws)

    def boot(self):
        if self.n_pos == 0 or self.n_bg == 0:
            return np.full(self.draws_p.shape[0], np.nan)
        out = np.empty(self.draws_p.shape[0])
        for b in range(self.draws_p.shape[0]):
            out[b] = self._auc(self.draws_p[b][self.cp].astype(float), self.ws * self.draws_b[b][self.cs])
        return out


def wquantile(x: np.ndarray, w: np.ndarray, q: float) -> float:
    m = np.isfinite(x)
    x, w = x[m], w[m]
    if len(x) == 0:
        return float("nan")
    o = np.argsort(x)
    x, w = x[o], w[o]
    cw = np.cumsum(w) / w.sum()
    return float(x[min(len(x) - 1, np.searchsorted(cw, q))])


def summarize_auc(eng: AucEngine) -> dict[str, Any]:
    a = eng.point()
    bs = eng.boot()
    bs = bs[np.isfinite(bs)]
    sd = float(np.std(bs, ddof=1)) if len(bs) > 2 else float("nan")
    z = (a - 0.5) / sd if sd and sd > 0 else float("nan")
    return {"auc": r4(a), "z": r4(z), "ci95": [r4(np.percentile(bs, 2.5)) if len(bs) else None,
                                                r4(np.percentile(bs, 97.5)) if len(bs) else None],
            "n_pos": eng.n_pos, "n_bg": eng.n_bg, "_boot": bs, "_point": a}


def simple_auc(xp: np.ndarray, xn: np.ndarray, rng: np.random.Generator, B: int = BOOTSTRAP_B) -> dict[str, Any]:
    xp, xn = xp[np.isfinite(xp)], xn[np.isfinite(xn)]
    if len(xp) == 0 or len(xn) == 0:
        return {"auc": None, "z": None, "n_pos": int(len(xp)), "n_neg": int(len(xn))}

    def auc(a, b):
        cmp = (a[:, None] > b[None, :]).sum() + 0.5 * (a[:, None] == b[None, :]).sum()
        return cmp / (len(a) * len(b))

    a0 = auc(xp, xn)
    bs = np.array([auc(rng.choice(xp, len(xp)), rng.choice(xn, len(xn))) for _ in range(B)])
    sd = float(np.std(bs, ddof=1))
    return {"auc": r4(a0), "z": r4((a0 - 0.5) / sd) if sd > 0 else None,
            "n_pos": int(len(xp)), "n_neg": int(len(xn)),
            "median_pos": r4(np.median(xp)), "median_neg": r4(np.median(xn))}


# ==============================================================================
# 5. SVG 图（A0 编码核对用）
# ==============================================================================
def svg_figure(path: Path, title: str, t: list[int], panels: list[dict[str, Any]], marks: dict[str, int]) -> None:
    W, PH, PADL, PADT = 980, 170, 60, 30
    H = PADT + PH * len(panels) + 30
    n = len(t)
    xs = lambda i: PADL + (W - PADL - 20) * (i / max(1, n - 1))  # noqa: E731
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="11">',
             f'<rect width="{W}" height="{H}" fill="white"/>', f'<text x="{PADL}" y="18" font-size="13">{title}</text>']
    colors = ["#000000", "#E52DB7", "#3699B5", "#FF5400"]
    for pi, pan in enumerate(panels):
        y0 = PADT + pi * PH
        vals = [v for ln in pan["lines"] for v in ln[1] if v is not None and math.isfinite(v)]
        if pan.get("zero"):
            vals.append(0.0)
        lo, hi = (min(vals), max(vals)) if vals else (0, 1)
        if hi - lo < 1e-12:
            hi = lo + 1
        ys = lambda v: y0 + PH - 15 - (PH - 30) * ((v - lo) / (hi - lo))  # noqa: E731,B023
        parts.append(f'<rect x="{PADL}" y="{y0 + 5}" width="{W - PADL - 20}" height="{PH - 15}" fill="none" stroke="#ccc"/>')
        parts.append(f'<text x="5" y="{y0 + 20}">{pan["name"]}</text>')
        if pan.get("zero") and lo < 0 < hi:
            parts.append(f'<line x1="{PADL}" x2="{W - 20}" y1="{ys(0):.1f}" y2="{ys(0):.1f}" stroke="#999" stroke-dasharray="3,3"/>')
        for li, (nm, arr) in enumerate(pan["lines"]):
            pts = [f"{xs(i):.1f},{ys(v):.1f}" for i, v in enumerate(arr) if v is not None and math.isfinite(v)]
            if pts:
                parts.append(f'<polyline fill="none" stroke="{colors[li % 4]}" stroke-width="1.5" points="{" ".join(pts)}"/>')
            parts.append(f'<text x="{PADL + 5 + 90 * li}" y="{y0 + 18}" fill="{colors[li % 4]}">{nm}</text>')
    for nm, i in marks.items():
        if i is None or i < 0 or i >= n:
            continue
        col = {"t_c": "#2a9d8f", "t_e": "#e76f51", "J": "#264653"}.get(nm, "#888")
        parts.append(f'<line x1="{xs(i):.1f}" x2="{xs(i):.1f}" y1="{PADT}" y2="{H - 30}" stroke="{col}" stroke-width="1.2"/>')
        parts.append(f'<text x="{xs(i) + 2:.1f}" y="{H - 15}" fill="{col}">{nm}</text>')
    parts.append(f'<text x="{PADL}" y="{H - 2}" fill="#666">{fmt_ts(t[0])} … {fmt_ts(t[-1])}</text></svg>')
    path.write_text("\n".join(parts), encoding="utf-8")


# ==============================================================================
# 6. 主流程
# ==============================================================================
def find_bar(ser: dict[str, Any], ts: int, exact: bool) -> int | None:
    times = ser["times"]
    i = int(np.searchsorted(times, ts, "right")) - 1
    if i < 0:
        return None
    if exact and times[i] != ts:
        return None
    return i


def sample_stage1(pv: PairView, J: int, mode: str) -> tuple[dict[str, Any] | None, str]:
    cr = pv.crosses()
    cr = cr[(cr <= J) & (cr >= J - LOOKBACK_MULT * pv.s)]
    if len(cr) == 0:
        return None, "no_cross_in_lookback"
    tc = int(cr[-1])
    st, why = pv.stage1(tc, mode)
    if st is None:
        return None, why
    if st["conf"] > J:
        return None, "end_after_J"
    vfw = pv.vf[st["te"]: J + 1]
    mn = float(np.nanmin(vfw))
    st["A4_type"] = "decel_only" if mn > 0 else "turn_back"
    vfmax = float(np.nanmax(pv.vf[st["tc"]: st["te"] + 1]))
    st["A4_d"] = mn / vfmax if vfmax > 0 else float("nan")
    st["g_at_J_pos"] = bool(pv.g[J] > 0)
    st["J"] = int(J)
    return st, "ok"


def main() -> None:
    t0 = time.time()
    cfg_sha = hashlib.sha256(LIVE_CONFIG_PATH.read_bytes()).hexdigest()[:12]
    assert cfg_sha == "a3fb45951b97", f"live_monitor/config.json changed: {cfg_sha}"
    rng = np.random.default_rng(RNG_SEED)

    # ---------- 6.1 正例 ----------
    pos_raw: list[dict[str, Any]] = []
    skip_reasons: Counter = Counter()
    n_files = n_deleted = 0
    for fp in sorted(SAMPLES_0012_DIR.glob("S-*.json")):
        n_files += 1
        d = json.loads(fp.read_text(encoding="utf-8"))
        if d.get("deleted"):
            n_deleted += 1
            continue
        sid = f"STR-V2-0012/{d['id']}"
        if d.get("main_judgment_time") is None or d.get("direction") not in ("long", "short"):
            skip_reasons["no_judgment_or_direction"] += 1
            continue
        segs = d.get("ma_segments") or []
        fast_ps = [int(x["period"]) for x in segs if x.get("semantic_role") == "pullback_end_evidence"]
        slow_ps = [int(x["period"]) for x in segs if x.get("semantic_role") == "trend_context"]
        if not fast_ps or not slow_ps:
            skip_reasons["missing_role"] += 1
            continue
        f, s = max(fast_ps), min(slow_ps)
        if s <= f:
            skip_reasons["slow_le_fast"] += 1
            continue
        ev = (d.get("research_meta") or {}).get("event_id") or sid
        pos_raw.append({"sample_id": sid, "short_id": d["id"], "cid": d["contract_id"], "tf_raw": d["timeframe"],
                        "tf": native_tf(d["timeframe"]), "side": 1 if d["direction"] == "long" else -1,
                        "jt": int(d["main_judgment_time"]), "f": f, "s": s, "event": ev,
                        "root": normalize_symbol_root(d["contract_id"]), "snapshot_path": d.get("snapshot_path") or ""})

    periods_by_series: dict[tuple[str, str], set[int]] = defaultdict(set)
    for p in pos_raw:
        periods_by_series[(p["cid"], p["tf"])].update({p["f"], p["s"]})

    pos_by_mode: dict[str, list[dict[str, Any]]] = {m: [] for m in END_MODES}
    pos_fail: dict[str, Counter] = {m: Counter() for m in END_MODES}
    for p in pos_raw:
        ser = load_series(p["cid"], p["tf"], periods_by_series[(p["cid"], p["tf"])])
        if ser is None:
            for m in END_MODES:
                pos_fail[m]["series_missing"] += 1
            continue
        J = find_bar(ser, p["jt"], exact=(p["tf_raw"] == p["tf"]))
        if J is None:
            for m in END_MODES:
                pos_fail[m]["judgment_bar_missing"] += 1
            continue
        pv = PairView(ser, p["f"], p["s"], p["side"])
        for m in END_MODES:
            st, why = sample_stage1(pv, J, m)
            if st is None:
                pos_fail[m][why] += 1
                continue
            pos_by_mode[m].append({**p, **st, "combo": (p["cid"], p["tf"], p["f"], p["s"], p["side"]),
                                   "t_c_time": int(ser["times"][st["tc"]])})

    excl_weeks: dict[str, set[str]] = defaultdict(set)
    for p in pos_raw:
        excl_weeks[p["root"]].update(adjacent_weeks(p["jt"]))

    # ---------- 6.2 对照：同 contract × 周期 × 均线对 × 方向 的全部交叉 ----------
    def background_for(combo, mode, exclude=True, cap=BG_CAP_PER_COMBO, seed_off=0):
        cid, tf, f, s, side = combo
        ser = load_series(cid, tf, {f, s})
        if ser is None:
            return [], Counter()
        pv = PairView(ser, f, s, side)
        cr = pv.crosses()
        root = normalize_symbol_root(cid)
        if exclude:
            keep = [int(i) for i in cr if iso_week(int(ser["times"][i])) not in excl_weeks[root]]
        else:
            keep = [int(i) for i in cr]
        n_all = len(keep)
        if len(keep) > cap:
            hseed = int(hashlib.sha256(repr(combo).encode()).hexdigest()[:8], 16)
            sub = np.random.default_rng(RNG_SEED + seed_off + hseed).choice(len(keep), cap, replace=False)
            keep = [keep[i] for i in sorted(sub)]
        rows, fails = [], Counter()
        for tc in keep:
            st, why = pv.stage1(tc, mode)
            if st is None:
                fails[why] += 1
                continue
            t_tc = int(ser["times"][tc])
            st.update({"cluster": f"{root}__{iso_week(t_tc)}", "combo": combo, "t_c_time": t_tc})
            rows.append(st)
        fails["_n_cross_after_excl"] = n_all
        return rows, fails

    results_A1: dict[str, Any] = {}
    draws_cache: dict[str, Any] = {}
    bg_store: dict[str, list[dict[str, Any]]] = {}
    for m in END_MODES:
        pos = pos_by_mode[m]
        n_pos_combo = Counter(p["combo"] for p in pos)
        bg_rows: list[dict[str, Any]] = []
        bg_fail = Counter()
        for combo in sorted(n_pos_combo, key=str):
            rows, fails = background_for(combo, m)
            if not rows:
                continue
            w = n_pos_combo[combo] / len(rows)
            for rw in rows:
                rw["w"] = w
            bg_rows.extend(rows)
            bg_fail.update(fails)
        # 去掉没有对照的组合里的正例
        combos_with_bg = {r["combo"] for r in bg_rows}
        pos = [p for p in pos if p["combo"] in combos_with_bg]
        bg_store[m] = bg_rows
        pev = sorted({p["event"] for p in pos})
        pev_i = {e: i for i, e in enumerate(pev)}
        bcl = sorted({r["cluster"] for r in bg_rows})
        bcl_i = {c: i for i, c in enumerate(bcl)}
        cp = np.asarray([pev_i[p["event"]] for p in pos])
        cb = np.asarray([bcl_i[r["cluster"]] for r in bg_rows])
        wb = np.asarray([r["w"] for r in bg_rows])
        Kp, Kb = len(pev), len(bcl)
        draws_p = np.stack([np.bincount(rng.integers(0, Kp, Kp), minlength=Kp) for _ in range(BOOTSTRAP_B)])
        draws_b = np.stack([np.bincount(rng.integers(0, Kb, Kb), minlength=Kb) for _ in range(BOOTSTRAP_B)])
        draws_cache[m] = (draws_p, draws_b)

        def col(rows, k):
            return np.asarray([np.nan if rw.get(k) is None else float(rw[k]) for rw in rows], dtype=float)

        auc_tab: dict[str, Any] = {}
        for k in MEASURES:
            eng = AucEngine(col(pos, k), cp, col(bg_rows, k), wb, cb, draws_p, draws_b)
            sm = summarize_auc(eng)
            sm.pop("_boot")
            sm.pop("_point")
            sm["median_pos"] = r4(np.nanmedian(col(pos, k))) if len(pos) else None
            sm["wmedian_bg"] = r4(wquantile(col(bg_rows, k), wb, 0.5))
            auc_tab[k] = sm
        # 成对差：M1a/M1b 对 C1
        diffs = {}
        for k in ("M1a", "M1b"):
            # 需相同正例/对照集合：M1a/C1 同定义域；M1b 可能多 NaN → 在共同掩码上重算
            xp1, xp0 = col(pos, k), col(pos, "C1")
            xb1, xb0 = col(bg_rows, k), col(bg_rows, "C1")
            mp_ = np.isfinite(xp1) & np.isfinite(xp0)
            mb_ = np.isfinite(xb1) & np.isfinite(xb0)
            e1 = AucEngine(xp1[mp_], cp[mp_], xb1[mb_], wb[mb_], cb[mb_], draws_p, draws_b)
            e0 = AucEngine(xp0[mp_], cp[mp_], xb0[mb_], wb[mb_], cb[mb_], draws_p, draws_b)
            d0 = e1.point() - e0.point()
            dbs = e1.boot() - e0.boot()
            dbs = dbs[np.isfinite(dbs)]
            sd = float(np.std(dbs, ddof=1)) if len(dbs) > 2 else float("nan")
            diffs[f"{k}_minus_C1"] = {"diff": r4(d0), "z": r4(d0 / sd) if sd > 0 else None,
                                      "auc_k": r4(e1.point()), "auc_C1": r4(e0.point())}
        # 按周期
        by_tf = {}
        for tf in sorted({p["tf"] for p in pos}, key=lambda x: TF_SECONDS.get(x, 10**9)):
            pi = [i for i, p in enumerate(pos) if p["tf"] == tf]
            bi = [i for i, r in enumerate(bg_rows) if r["combo"][1] == tf]
            row = {"tf": tf, "n_pos": len(pi), "n_bg": len(bi)}
            for k in MAIN_HYP + ["C1"]:
                e = AucEngine(col(pos, k)[pi], cp[pi], col(bg_rows, k)[bi], wb[bi], cb[bi], draws_p[:1], draws_b[:1])
                row[k] = r4(e.point())
            by_tf[tf] = row
        tf_dir = {}
        for k in MAIN_HYP + ["C1"]:
            vals = [v[k] for v in by_tf.values() if v[k] is not None]
            tf_dir[k] = {"n_tf": len(vals), "n_above_half": int(sum(1 for v in vals if v > 0.5))}
        # 按底子
        by_base = {}
        for bname in ("quiet", "hub", "V"):
            pi = np.asarray([i for i, p in enumerate(pos) if p["base"] == bname], dtype=int)
            bi = np.asarray([i for i, r in enumerate(bg_rows) if r["base"] == bname], dtype=int)
            row = {"n_pos": int(len(pi)), "n_bg": int(len(bi)),
                   "pos_share": r4(len(pi) / len(pos)) if pos else None,
                   "bg_wshare": r4(wb[bi].sum() / wb.sum()) if len(bi) else 0.0}
            for k in MAIN_HYP + ["C1"]:
                if len(pi) >= 5 and len(bi) >= 5:
                    e = AucEngine(col(pos, k)[pi], cp[pi], col(bg_rows, k)[bi], wb[bi], cb[bi], draws_p, draws_b)
                    sm = summarize_auc(e)
                    row[k] = {"auc": sm["auc"], "z": sm["z"], "n_pos": sm["n_pos"]}
                else:
                    row[k] = None
            by_base[bname] = row
        # P2：尾部
        tails = {}
        for k in ("M1a", "M1b"):
            xb_, xp_ = col(bg_rows, k), col(pos, k)
            q20, q80 = wquantile(xb_, wb, 0.2), wquantile(xb_, wb, 0.8)
            mpk = np.isfinite(xp_)
            lo_i = (xp_[mpk] < q20).astype(float)
            hi_i = (xp_[mpk] > q80).astype(float)
            cpk = cp[mpk]
            lo_b = np.array([(lo_i * dp[cpk]).sum() / max(1, dp[cpk].sum()) for dp in draws_p])
            hi_b = np.array([(hi_i * dp[cpk]).sum() / max(1, dp[cpk].sum()) for dp in draws_p])
            sl, sh = lo_i.mean(), hi_i.mean()
            tails[k] = {"bg_q20": r4(q20), "bg_q80": r4(q80), "pos_share_below_q20": r4(sl),
                        "z_below": r4((sl - 0.2) / np.std(lo_b, ddof=1)) if np.std(lo_b) > 0 else None,
                        "pos_share_above_q80": r4(sh),
                        "z_above": r4((sh - 0.2) / np.std(hi_b, ddof=1)) if np.std(hi_b) > 0 else None}
        # M3b 描述
        m3b = {"pos": {f"p{int(q * 100)}": r4(np.nanquantile(col(pos, "M3b"), q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)},
               "bg_weighted": {f"p{int(q * 100)}": r4(wquantile(col(bg_rows, "M3b"), wb, q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)}}
        m3a_share = {"pos": r4(np.nanmean(col(pos, "M3a"))),
                     "bg_weighted": r4(np.nansum(col(bg_rows, "M3a") * wb) / wb[np.isfinite(col(bg_rows, "M3a"))].sum())}
        results_A1[m] = {
            "n_pos": len(pos), "n_pos_events": Kp, "n_bg": len(bg_rows), "n_bg_clusters": Kb,
            "n_combos": len(combos_with_bg), "pos_fail": dict(pos_fail[m]), "bg_fail": dict(bg_fail),
            "auc": auc_tab, "paired_diff_vs_C1": diffs, "by_tf": by_tf, "tf_direction": tf_dir,
            "by_base": by_base, "tails_P2": tails, "M3b_quantiles": m3b, "M3a_share": m3a_share,
        }
        if m == MAIN_END:
            pos_main = pos
        print(f"[A1 {m}] pos={len(pos)} bg={len(bg_rows)} t={time.time() - t0:.0f}s", flush=True)

    # ---------- 6.3 A4：只减缓占比（主版本） ----------
    A4 = {"n": len(pos_main),
          "n_decel_only": int(sum(1 for p in pos_main if p["A4_type"] == "decel_only")),
          "n_turn_back": int(sum(1 for p in pos_main if p["A4_type"] == "turn_back")),
          "n_g_at_J_nonpos": int(sum(1 for p in pos_main if not p["g_at_J_pos"]))}
    A4["share_decel_only"] = r4(A4["n_decel_only"] / A4["n"]) if A4["n"] else None
    dvals = np.asarray([p["A4_d"] for p in pos_main], dtype=float)
    A4["d_quantiles"] = {f"p{int(q * 100)}": r4(np.nanquantile(dvals, q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)}
    A4["by_mode_share_decel_only"] = {
        m: r4(sum(1 for p in pos_by_mode[m] if p["A4_type"] == "decel_only") / max(1, len(pos_by_mode[m]))) for m in END_MODES}

    # ---------- 6.4 A0：编码核对 ----------
    A0 = []
    for sid in A0_SAMPLES:
        prw = next((p for p in pos_raw if p["short_id"] == sid), None)
        if prw is None:
            A0.append({"sample_id": f"STR-V2-0012/{sid}", "status": "not_in_positives"})
            continue
        rec: dict[str, Any] = {"sample_id": prw["sample_id"], "tf_raw": prw["tf_raw"], "tf_native": prw["tf"],
                               "pair": f"{prw['f']}/{prw['s']}", "side": prw["side"]}
        ser = load_series(prw["cid"], prw["tf"], {prw["f"], prw["s"]})
        J = find_bar(ser, prw["jt"], exact=(prw["tf_raw"] == prw["tf"])) if ser else None
        hit = next((p for p in pos_main if p["sample_id"] == prw["sample_id"]), None)
        if ser is None or J is None:
            rec["status"] = "series_or_bar_missing"
        else:
            pv = PairView(ser, prw["f"], prw["s"], prw["side"])
            st, why = sample_stage1(pv, J, MAIN_END)
            rec["status_native"] = why
            if st:
                rec["native"] = {k: r4(st[k]) for k in MEASURES}
                rec["native"].update({"t_c": fmt_ts(ser["times"][st["tc"]]), "t_e": fmt_ts(ser["times"][st["te"]]),
                                      "J": fmt_ts(ser["times"][J]), "bars_tc_to_J": int(J - st["tc"]),
                                      "base": st["base"], "A4_type": st["A4_type"]})
                lo_i, hi_i = max(0, st["tc"] - 2 * prw["s"]), min(ser["n"] - 1, J + 5)
                rng_i = range(lo_i, hi_i + 1)
                tt = [int(ser["times"][i]) for i in rng_i]
                atr = float(ser["A"][st["tc"]])
                svg_figure(RUN_DIR / "figs" / f"A0_{sid}_native_{prw['tf']}.svg",
                           f"{prw['sample_id']} native {prw['tf']} MA{prw['f']}/MA{prw['s']} side={prw['side']}",
                           tt,
                           [{"name": "价格/均线", "lines": [("close", [float(ser['C'][i]) for i in rng_i]),
                                                          (f"MA{prw['f']}", [float(ser['M'][prw['f']][i]) for i in rng_i]),
                                                          (f"MA{prw['s']}", [float(ser['M'][prw['s']][i]) for i in rng_i])]},
                            {"name": "间距g/ATR", "zero": True, "lines": [("g", [float(pv.g[i]) / atr for i in rng_i])]},
                            {"name": "速度/ATR", "zero": True, "lines": [("v_f", [float(pv.vf[i]) / atr for i in rng_i]),
                                                                       ("v_s", [float(pv.vs[i]) / atr for i in rng_i])]}],
                           {"t_c": st["tc"] - lo_i, "t_e": st["te"] - lo_i, "J": J - lo_i})
            rec["in_main_stats"] = hit is not None
        # s 切法快照复算（与对话 1beebe50 的数对账）
        if prw["tf_raw"] != prw["tf"] and prw["snapshot_path"]:
            sb = load_frozen_snapshot_bars(prw["snapshot_path"])
            if sb:
                sser = build_series(sb, {prw["f"], prw["s"]})
                Js = find_bar(sser, prw["jt"], exact=True)
                if Js is not None:
                    spv = PairView(sser, prw["f"], prw["s"], prw["side"])
                    sst, swhy = sample_stage1(spv, Js, MAIN_END)
                    snap = {"status": swhy}
                    cr = spv.crosses()
                    cr = cr[(cr <= Js) & (cr >= Js - LOOKBACK_MULT * prw["s"])]
                    if len(cr):
                        tc = int(cr[-1])
                        gm = float(np.nanmax(spv.g[tc: Js + 1]))
                        snap["gmax_tc_to_J_over_ATR_J"] = r4(gm / float(sser["A"][Js]))
                        snap["other_conv_value"] = A0_OTHER_CONV.get(sid)
                        snap["t_c"] = fmt_ts(sser["times"][tc])
                    if sst:
                        snap.update({k: r4(sst[k]) for k in MEASURES})
                        snap["t_e"] = fmt_ts(sser["times"][sst["te"]])
                    rec["s_cut_snapshot"] = snap
        A0.append(rec)

    # ---------- 6.5 A2：眼光标注（MA5/MA10） ----------
    lab_rows = [json.loads(x) for x in LABELS_PATH.read_text(encoding="utf-8").splitlines() if x.strip()]
    lab_rows = [x for x in lab_rows if x.get("pair") == "5/10"]
    lab_vals = []
    lab_fail = Counter()
    for x in lab_rows:
        cid = f"tianqin:KQ.i@{x['symbol']}"
        ser = load_series(cid, x["tf"], {5, 10})
        if ser is None:
            lab_fail["series_missing"] += 1
            continue
        J = find_bar(ser, int(x["ts"]), exact=True)
        if J is None:
            lab_fail["bar_missing"] += 1
            continue
        pv = PairView(ser, 5, 10, int(x["side"]))
        st, why = sample_stage1(pv, J, MAIN_END)
        if st is None:
            lab_fail[why] += 1
            continue
        lab_vals.append({"tag": x["tag"], "verdict": x.get("verdict"), "reasons": x.get("reasons") or [], **st})
    A2: dict[str, Any] = {"n_label_rows": len(lab_rows), "n_measured": len(lab_vals), "fail": dict(lab_fail),
                          "n_fit": sum(1 for v in lab_vals if v["verdict"] == "fit"),
                          "n_nofit": sum(1 for v in lab_vals if v["verdict"] == "nofit"),
                          "n_nobulge": sum(1 for v in lab_vals if "没有鼓包" in v["reasons"]),
                          "n_incoherent": sum(1 for v in lab_vals if "弧度不连贯" in v["reasons"]),
                          "tests": {}}
    fitv = [v for v in lab_vals if v["verdict"] == "fit"]
    groups = {"fit_vs_nofit": [v for v in lab_vals if v["verdict"] == "nofit"],
              "fit_vs_nobulge": [v for v in lab_vals if "没有鼓包" in v["reasons"]],
              "fit_vs_incoherent": [v for v in lab_vals if "弧度不连贯" in v["reasons"]]}
    for gname, neg in groups.items():
        A2["tests"][gname] = {}
        for k in MEASURES:
            xp = np.asarray([np.nan if v.get(k) is None else v[k] for v in fitv], dtype=float)
            xn = np.asarray([np.nan if v.get(k) is None else v[k] for v in neg], dtype=float)
            A2["tests"][gname][k] = simple_auc(xp, xn, rng)
    print(f"[A2] measured={len(lab_vals)} t={time.time() - t0:.0f}s", flush=True)

    # ---------- 6.6 A3a：样本里的跨周期等价对 ----------
    tf_rank = {a: b for a, b in SCALE_TF_PAIRS}
    A3a = []
    by_ev = defaultdict(list)
    for p in pos_main:
        by_ev[p["event"]].append(p)
    for ev, lst in by_ev.items():
        for a in lst:
            for b in lst:
                if tf_rank.get(a["tf"]) == b["tf"] and a["f"] == 2 * b["f"] and a["s"] == 2 * b["s"] and a["side"] == b["side"]:
                    row = {"a": a["sample_id"], "b": b["sample_id"], "a_tf_pair": f"{a['tf']} {a['f']}/{a['s']}",
                           "b_tf_pair": f"{b['tf']} {b['f']}/{b['s']}"}
                    for k in ("M1a", "M1b", "C1", "M2", "M3b", "M4", "M5"):
                        va, vb = a.get(k), b.get(k)
                        row[k] = [r4(va), r4(vb)]
                        row[f"abslog_{k}"] = r4(abs(math.log(va / vb))) if (va and vb and va > 0 and vb > 0) else None
                    A3a.append(row)

    # ---------- 6.7 A3b：对照全体上的跨周期不变性（10/20@tf vs 5/10@2tf） ----------
    roots_idx = sorted({p["cid"] for p in pos_raw if "KQ.i@" in p["cid"]})
    A3b_rows = []
    inv_keys = ("M1a", "M1b", "C1", "C2", "M2", "M4", "M5", "M3b")
    for cid in roots_idx:
        for ta, tb in SCALE_TF_PAIRS:
            meds = {}
            okk = True
            for (tf, f, s) in ((ta, 10, 20), (tb, 5, 10)):
                vals = defaultdict(list)
                for side in (1, -1):
                    rows, _ = background_for((cid, tf, f, s, side), MAIN_END, exclude=False, cap=2000, seed_off=7)
                    for rw in rows:
                        for k in inv_keys:
                            if rw.get(k) is not None and math.isfinite(rw[k]):
                                vals[k].append(rw[k])
                if len(vals["C1"]) < 200:
                    okk = False
                    break
                meds[tf] = {k: float(np.median(vals[k])) for k in inv_keys}
                meds[tf]["n"] = len(vals["C1"])
            if not okk:
                continue
            row = {"cid": cid, "tf_a": ta, "tf_b": tb, "n_a": meds[ta]["n"], "n_b": meds[tb]["n"]}
            for k in inv_keys:
                va, vb = meds[ta][k], meds[tb][k]
                row[k] = [r4(va), r4(vb)]
                row[f"abslog_{k}"] = r4(abs(math.log(va / vb))) if (va > 0 and vb > 0) else None
            A3b_rows.append(row)
    A3b_summary = {}
    for k in inv_keys:
        v = [r[f"abslog_{k}"] for r in A3b_rows if r[f"abslog_{k}"] is not None]
        A3b_summary[k] = {"median_abslog": r4(np.median(v)) if v else None, "n": len(v)}
    print(f"[A3b] rows={len(A3b_rows)} t={time.time() - t0:.0f}s", flush=True)

    # ---------- 6.8 外部测试：STR-V2-0015 ----------
    ext = []
    for fp in sorted(SAMPLES_0015_DIR.glob("S-*.json")):
        d = json.loads(fp.read_text(encoding="utf-8"))
        pbs = d.get("pullback_end_points") or []
        if not pbs or d.get("deleted"):
            continue
        segs = d.get("ma_segments") or []
        fast_ps = [int(x["period"]) for x in segs if x.get("semantic_role") == "pullback_end_evidence"]
        slow_ps = [int(x["period"]) for x in segs if x.get("semantic_role") == "trend_context"]
        f, s = (max(fast_ps), min(slow_ps)) if (fast_ps and slow_ps and min(slow_ps) > max(fast_ps)) else (5, 10)
        dirs = str(d.get("direction") or d.get("evolution_direction") or "long")
        side = 1 if dirs in ("long", "up") else -1
        tf = native_tf(str(d["timeframe"]))
        cid = str(d["contract_id"])
        ser = load_series(cid, tf, {f, s})
        for pi_, pb in enumerate(pbs, start=1):
            rec = {"sample_id": f"STR-V2-0015/{d['id']}", "point": pi_, "tf": tf, "pair": f"{f}/{s}",
                   "pair_from_roles": bool(fast_ps and slow_ps)}
            if ser is None:
                rec["status"] = "series_missing"
                ext.append(rec)
                continue
            J = find_bar(ser, int(pb["time"]), exact=(tf == d["timeframe"]))
            if J is None:
                rec["status"] = "bar_missing"
                ext.append(rec)
                continue
            pv = PairView(ser, f, s, side)
            st, why = sample_stage1(pv, J, MAIN_END)
            rec["status"] = why
            if st:
                bg, _ = background_for((cid, tf, f, s, side), MAIN_END, exclude=True, cap=BG_CAP_PER_COMBO, seed_off=11)
                for k in MAIN_HYP + ["C1", "M2", "M3b"]:
                    xb = np.asarray([rw[k] for rw in bg if rw.get(k) is not None and math.isfinite(rw[k])])
                    v = st.get(k)
                    rec[k] = r4(v)
                    rec[f"pct_{k}"] = r4((xb < v).mean()) if (len(xb) and v is not None and math.isfinite(v)) else None
                rec["n_bg"] = len(bg)
                rec["A4_type"] = st["A4_type"]
            ext.append(rec)

    # ---------- 6.9 预测判定 ----------
    A1m = results_A1[MAIN_END]
    au = A1m["auc"]
    dif = A1m["paired_diff_vs_C1"]

    def p1_one(k):
        a, z = au[k]["auc"], au[k]["z"]
        better = dif[f"{k}_minus_C1"]["diff"] is not None and dif[f"{k}_minus_C1"]["diff"] > 0
        if a is not None and z is not None and a >= 0.60 and z >= 2 and better:
            return "pass"
        if a is None or a < 0.55 or not better:
            return "fail"
        return "inconclusive"

    p1 = {k: p1_one(k) for k in ("M1a", "M1b")}
    p1v = "pass" if "pass" in p1.values() else ("fail" if all(v == "fail" for v in p1.values()) else "inconclusive")
    tl = A1m["tails_P2"]
    p2 = {}
    for k in ("M1a", "M1b"):
        zb, za = tl[k]["z_below"], tl[k]["z_above"]
        if za is not None and za >= 2:
            p2[k] = "overturned_bigger_is_better"
        elif zb is not None and zb <= -2:
            p2[k] = "pass"
        else:
            p2[k] = "fail"
    p3 = "pass" if (au["M3a"]["z"] is not None and au["M3a"]["z"] >= 2) else "fail"
    p4 = {k: ("pass" if (au[k]["z"] is not None and au[k]["z"] <= -2) else
              ("reversed" if (au[k]["z"] is not None and au[k]["z"] >= 2) else "fail")) for k in ("M4", "M5")}
    c1m = A3b_summary["C1"]["median_abslog"]
    p5 = {k: ("pass" if (A3b_summary[k]["median_abslog"] is not None and c1m is not None
                         and A3b_summary[k]["median_abslog"] < 0.5 * c1m) else "fail") for k in ("M1a", "M1b")}
    sh = A4["share_decel_only"]
    p6 = "pass" if (sh is not None and sh >= 0.15) else ("fail" if (sh is not None and sh < 0.05) else "middle")
    overall_hits = [k for k in ("M1a", "M1b", "M3a") if au[k]["z"] is not None and au[k]["z"] >= 2]
    overall_hits += [k for k in ("M4", "M5") if au[k]["z"] is not None and au[k]["z"] <= -2]
    verdicts = {"P1": {"per_measure": p1, "verdict": p1v}, "P2": p2, "P3": p3, "P4": p4, "P5": p5, "P6": p6,
                "overall": {"hits_predicted_direction_z2": overall_hits,
                            "verdict": "pass" if overall_hits else "fail"}}

    # ---------- 6.10 输出 ----------
    pos_list = sorted({p["sample_id"] for p in pos_main})
    results = {
        "run": "Run 87",
        "title": "S趋势第一阶段拉开几何（A关认眼光）",
        "manifest": core.build_core_manifest(data_cutoff=DATA_CUTOFF),
        "config": {"data_cutoff": DATA_CUTOFF, "rng_seed": RNG_SEED, "bootstrap_B": BOOTSTRAP_B,
                   "bg_cap_per_combo": BG_CAP_PER_COMBO, "lookback_mult": LOOKBACK_MULT,
                   "pre_min_contig_mult": PRE_MIN_CONTIG_MULT, "base_er_v": BASE_ER_V, "base_hub_crosses": BASE_HUB_CROSSES,
                   "end_modes": {"E1": "快线速度跌到本段峰值0.5倍以下那根（减缓确认，含回头）", "E2": "间距峰值（Δg首次≤0）",
                                 "E3": "同E1但0.75倍", "E4": "旧定义：快线速度连续2根下降的起点（A0发现过早，只作对照）"},
                   "kappa": KAPPA,
                   "main_end": MAIN_END, "consts": [0, 1, 2, 3, 4, 5, 10, 20, 80, 95, 0.75, 0.2, 0.8, 0.5, 0.55, 0.6, 0.15, 0.05, 2, 87],
                   "measure_cn": MEASURE_CN, "live_config_sha12": cfg_sha},
        "positives": {"n_files": n_files, "n_deleted": n_deleted, "n_active": n_files - n_deleted,
                      "n_with_pair": len(pos_raw), "skip": dict(skip_reasons),
                      "pairs": {f"{a}/{b}": c for (a, b), c in Counter((p["f"], p["s"]) for p in pos_raw).most_common()},
                      "n_s_cut": sum(1 for p in pos_raw if p["tf_raw"] != p["tf"]),
                      "pair_periods": sorted({p["f"] for p in pos_raw} | {p["s"] for p in pos_raw}),
                      "main_list": pos_list},
        "A0": A0, "A1": results_A1, "A2": A2, "A3a": A3a, "A3b": {"rows": A3b_rows, "summary": A3b_summary},
        "A4": A4, "external_0015": ext, "verdicts": verdicts,
        "elapsed_sec": r4(time.time() - t0),
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    md = build_report(results)
    # 校验时只屏蔽样本 / 研究编号 STR-V2-xxxx（是标识符不是数字），其余数字全部核对
    md_chk = re.sub(r"STR-V2-\d{4}", " ", md)
    ok, missing = core.verify_report_numbers_in_json(md_chk, json.loads(json.dumps(results, default=str)))
    results["report_number_check"] = {"ok": bool(ok), "n_missing": len(missing), "missing_head": missing[:30]}
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(md, encoding="utf-8")
    print(f"report numbers verified: {ok}; missing={missing[:30]}")
    print(f"done in {time.time() - t0:.0f}s")


# ==============================================================================
# 7. 报告（全部数字取自 results）
# ==============================================================================
def build_report(R: dict[str, Any]) -> str:
    L: list[str] = []
    a = L.append
    A1 = R["A1"][R["config"]["main_end"]]
    V = R["verdicts"]
    cn = {"pass": "过关", "fail": "未过", "inconclusive": "不确定", "middle": "中间", "reversed": "反向",
          "overturned_bigger_is_better": "推翻（越大越好）"}

    def f4(x):
        return "—" if x is None else f"{x:.4f}"

    def fz(x):
        return "—" if x is None else f"{x:+.4f}"

    a(f"# Run 87 · S趋势第一阶段拉开几何（A 关认眼光）")
    a("")
    a(f"> 数据截点 `{R['config']['data_cutoff']}`；天勤原生切法；`core_v1`；只做区分度描述，不产生交易（宪法第 3 条不适用，B 关再报）。数字全部由 `results.json` 生成。未经第二人复验。")
    a("")
    a("## 结论")
    a("")
    a(f"- **总判定：{cn[V['overall']['verdict']]}**。按预测方向、聚类 |z| ≥ 2 的主假设：{', '.join(V['overall']['hits_predicted_direction_z2']) or '无'}。")
    a(f"- P1 拉开幅度：M1a {cn[V['P1']['per_measure']['M1a']]}，M1b {cn[V['P1']['per_measure']['M1b']]}；P2 尾部：M1a {cn[V['P2']['M1a']]}，M1b {cn[V['P2']['M1b']]}；P3 慢线起步 {cn[V['P3']]}；P4 连贯：M4 {cn[V['P4']['M4']]}，M5 {cn[V['P4']['M5']]}；P5 跨周期不变：M1a {cn[V['P5']['M1a']]}，M1b {cn[V['P5']['M1b']]}；P6 只减缓占比 {cn[V['P6']]}。")
    a("")
    P = R["positives"]
    a("## 样本与对照")
    a("")
    a(f"- `STR-V2-0012` 文件 `{P['n_files']}` 个，已删 `{P['n_deleted']}`，有效 `{P['n_active']}`；能定出均线对的 `{P['n_with_pair']}`（其中 s 切法 `{P['n_s_cut']}` 个，按原生切法量）。")
    a(f"- 主版本 E1 进统计正例 `{A1['n_pos']}` 个（事件 `{A1['n_pos_events']}`），对照交叉 `{A1['n_bg']}` 个（簇 `{A1['n_bg_clusters']}`，组合 `{A1['n_combos']}`）。")
    a(f"- 正例未进统计原因：" + "，".join(f"{k} `{v}`" for k, v in A1["pos_fail"].items()))
    a(f"- 均线对分布：" + "，".join(f"`{k}` {v}" for k, v in list(P["pairs"].items())[:12]))
    a("")
    a("## A1 · 正例 vs 同条件全部交叉（E1，环境匹配加权 AUC，事件/周簇自助）")
    a("")
    a("| 量 | 含义 | AUC | z | 95%区间 | 正例中位数 | 对照加权中位数 | n正例 |")
    a("|---|---|---|---|---|---|---|---|")
    for k in MEASURES:
        x = A1["auc"][k]
        a(f"| {k} | {R['config']['measure_cn'][k]} | {f4(x['auc'])} | {fz(x['z'])} | {f4(x['ci95'][0])}~{f4(x['ci95'][1])} | {f4(x['median_pos'])} | {f4(x['wmedian_bg'])} | {x['n_pos']} |")
    a("")
    for k, d in A1["paired_diff_vs_C1"].items():
        a(f"- 成对差 {k}：ΔAUC `{fz(d['diff'])}`（z `{fz(d['z'])}`；{f4(d['auc_k'])} 对 {f4(d['auc_C1'])}）")
    a(f"- M3a 比例：正例 `{f4(A1['M3a_share']['pos'])}`，对照加权 `{f4(A1['M3a_share']['bg_weighted'])}`")
    for k, t in A1["tails_P2"].items():
        a(f"- P2 {k}：低于对照 20% 分位（{f4(t['bg_q20'])}）的正例占 `{f4(t['pos_share_below_q20'])}`（z `{fz(t['z_below'])}`）；高于 80% 分位（{f4(t['bg_q80'])}）的占 `{f4(t['pos_share_above_q80'])}`（z `{fz(t['z_above'])}`）")
    q = A1["M3b_quantiles"]
    a(f"- M3b（ρ_e，只描述）正例 p10/p25/p50/p75/p90 = {' / '.join(f4(q['pos'][k]) for k in ('p10','p25','p50','p75','p90'))}；对照 = {' / '.join(f4(q['bg_weighted'][k]) for k in ('p10','p25','p50','p75','p90'))}")
    a("")
    a("### 按周期（AUC 点估计）")
    a("")
    a("| 周期 | n正例 | n对照 | M1a | M1b | M3a | M4 | M5 | C1 |")
    a("|---|---|---|---|---|---|---|---|---|")
    for tf, r in A1["by_tf"].items():
        a(f"| {tf} | {r['n_pos']} | {r['n_bg']} | {f4(r['M1a'])} | {f4(r['M1b'])} | {f4(r['M3a'])} | {f4(r['M4'])} | {f4(r['M5'])} | {f4(r['C1'])} |")
    a("")
    a("周期同向（AUC > 0.5 的周期数 / 有值周期数）：" + "，".join(f"{k} {v['n_above_half']}/{v['n_tf']}" for k, v in A1["tf_direction"].items()))
    a("")
    a("### 按底子")
    a("")
    a("| 底子 | n正例 | 正例占比 | 对照加权占比 | M1a AUC(z) | M3a AUC(z) | M4 AUC(z) | M5 AUC(z) |")
    a("|---|---|---|---|---|---|---|---|")
    for b, r in A1["by_base"].items():
        def cell(k):
            c = r.get(k)
            return "—" if not c else f"{f4(c['auc'])} ({fz(c['z'])})"
        a(f"| {b} | {r['n_pos']} | {f4(r['pos_share'])} | {f4(r['bg_wshare'])} | {cell('M1a')} | {cell('M3a')} | {cell('M4')} | {cell('M5')} |")
    a("")
    a("### 终点定义逐层（只换终点定义）")
    a("")
    a("| 版本 | n正例 | M1a | M1b | M3a | M4 | M5 | C1 |")
    a("|---|---|---|---|---|---|---|---|")
    for m in END_MODES:
        x = R["A1"][m]
        a(f"| {m} | {x['n_pos']} | " + " | ".join(f"{f4(x['auc'][k]['auc'])} ({fz(x['auc'][k]['z'])})" for k in ("M1a", "M1b", "M3a", "M4", "M5", "C1")) + " |")
    a("")
    A4 = R["A4"]
    a("## A4 · 只减缓占比（检验 ZPJ 第 ① 条与 Run 81 漏洞）")
    a("")
    a(f"- E1 正例 `{A4['n']}` 个：只减缓 `{A4['n_decel_only']}`（占 `{f4(A4['share_decel_only'])}`），回头 `{A4['n_turn_back']}`；判断点时间距 ≤ 0 的 `{A4['n_g_at_J_nonpos']}` 个。")
    a(f"- 减缓深度 d 分位 p10/p25/p50/p75/p90 = {' / '.join(f4(A4['d_quantiles'][k]) for k in ('p10','p25','p50','p75','p90'))}")
    a(f"- 各终点版本的只减缓占比：" + "，".join(f"{m} `{f4(v)}`" for m, v in A4["by_mode_share_decel_only"].items()))
    a("")
    A2 = R["A2"]
    a("## A2 · 眼光标注（MA5/MA10，旁证）")
    a("")
    a(f"> 限制：候选全部来自 Run 81 规则（要求快线回头），且样本少。标注 `{A2['n_label_rows']}` 行，量出 `{A2['n_measured']}` 行（符合 `{A2['n_fit']}`、不符合 `{A2['n_nofit']}`、点了没有鼓包 `{A2['n_nobulge']}`、点了弧度不连贯 `{A2['n_incoherent']}`）；失败原因：" + "，".join(f"{k} `{v}`" for k, v in A2["fail"].items()))
    a("")
    a("| 量 | 符合 vs 不符合 AUC(z) | 符合 vs 没有鼓包 AUC(z) | 符合 vs 弧度不连贯 AUC(z) |")
    a("|---|---|---|---|")
    for k in MEASURES:
        cells = []
        for g in ("fit_vs_nofit", "fit_vs_nobulge", "fit_vs_incoherent"):
            t = A2["tests"][g][k]
            cells.append("—" if t["auc"] is None else f"{f4(t['auc'])} ({fz(t['z'])})")
        a(f"| {k} | " + " | ".join(cells) + " |")
    a("")
    a("## A3 · 跨周期不变性")
    a("")
    a("对照全体：同一指数品种 `10/20@周期` 对 `5/10@两倍周期`，各量中位数的 |log 比值| 的中位数（越小越不随周期变）：")
    a("")
    a("| 量 | 中位 |log 比| | 行数 |")
    a("|---|---|---|")
    for k, v in R["A3b"]["summary"].items():
        a(f"| {k} | {f4(v['median_abslog'])} | {v['n']} |")
    a("")
    a(f"样本内同事件等价对 `{len(R['A3a'])}` 对：")
    for r in R["A3a"]:
        a(f"- {r['a']}（{r['a_tf_pair']}）↔ {r['b']}（{r['b_tf_pair']}）：|log| M1a {f4(r['abslog_M1a'])}，M1b {f4(r['abslog_M1b'])}，C1 {f4(r['abslog_C1'])}，M2 {f4(r['abslog_M2'])}")
    a("")
    a("## A0 · 编码核对")
    a("")
    for r in R["A0"]:
        a(f"- **{r['sample_id']}**（{r.get('tf_raw')} → {r.get('tf_native')}，{r.get('pair')}）：原生切法 `{r.get('status_native')}`，进主统计 `{r.get('in_main_stats')}`")
        nat = r.get("native")
        if nat:
            a(f"  - t_c {nat['t_c']}，t_e {nat['t_e']}，J {nat['J']}（t_c→J {nat['bars_tc_to_J']} 根），底子 {nat['base']}，{nat['A4_type']}；M1a {f4(nat['M1a'])}，M2 {f4(nat['M2'])}，M3b {f4(nat['M3b'])}，M4 {f4(nat['M4'])}，C1 {f4(nat['C1'])}")
        sc = r.get("s_cut_snapshot")
        if sc:
            a(f"  - s 切法快照：`{sc.get('status')}`；t_c {sc.get('t_c')}；交叉→J 峰值间距 ÷ ATR_J = {f4(sc.get('gmax_tc_to_J_over_ATR_J'))}（对话 1beebe50：{f4(sc.get('other_conv_value'))}）")
    a("")
    a("图：`figs/A0_*.svg`（竖线 t_c / t_e / J）。")
    a("")
    a("## 外部测试 · STR-V2-0015（不进主统计）")
    a("")
    a("| 点 | 周期 | 均线对 | 状态 | M1a 分位 | M3a | M4 分位 | M5 分位 |")
    a("|---|---|---|---|---|---|---|---|")
    for e in R["external_0015"]:
        a(f"| {e['sample_id']}#{e['point']} | {e['tf']} | {e['pair']} | {e['status']} | {f4(e.get('pct_M1a'))} | {f4(e.get('M3a'))} | {f4(e.get('pct_M4'))} | {f4(e.get('pct_M5'))} |")
    a("")
    a("## 局限")
    a("")
    a("- 正例是 ZPJ 事后画的成功样本；本关只回答“第一阶段几何能不能把它们和普通交叉分开”，不回答赚不赚钱。")
    a("- 对照按“正例数 ÷ 对照数”在 contract×周期×均线对×方向 上加权；同一 contract 的对照与正例剔除了同品种前后各一周。")
    a("- 第一阶段终点 E1 = 快线速度跌到本段峰值 0.5 倍以下那根（κ 事先定，未调）；E2（间距峰值）、E3（0.75 倍）、E4（旧定义，A0 发现过早）给出敏感性。")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
