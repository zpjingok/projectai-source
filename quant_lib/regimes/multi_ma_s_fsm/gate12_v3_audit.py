"""Gate-2 Exit-Free Design_2025_2026 Audit for `multi_ma_s_fsm.v3` (D-78 / Zero Backtest / Zero Val Look).

Pre-registered Hypothesis (locked BEFORE running):
  1. Monotonic tier ordering on full Design_2025_2026 (`1735689600..1795140000`, 15x10):
     `T1_CORE > T2_GOOD > T3_WATCH ≈ T4_REJECT`, and `T1_CORE` `ret20` exceeds `v2 W1` full baseline.
  2. Fail criterion: on Design_2025_2026 overall, `T1_CORE ret20 <= v2 W1 baseline`, OR first-half and
     second-half increments (`T1 - T3/T4` or `T1+T2 - T3/T4`) flip to opposite signs.
  3. Pre-registered diagnostics (diagnostic ONLY, for ZPJ's decision on opening a separate
     counter-trend first-wave / consolidation-ignition route; `v3.0` tiers stay strictly unchanged):
     `T3_zero_def` (tier==3 & n_def==0), `T3_only_D8` (tier==3 & defect_mask==(1<<7)), `T3_other`,
     plus `T3_by_macro` & `T1_T2_by_macro` across `MACRO_STATES` (`M0..M4`).
  Thresholds in `V3_RULES` are strictly frozen regardless of output; results are generated solely from
  `gate12_v3_result.json`.

Usage:
    .venv/bin/python quant_lib/regimes/multi_ma_s_fsm/gate12_v3_audit.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import multiprocessing as mp
import pathlib
import sys
from typing import Any, Dict, List, Tuple

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.regimes.macro_context_fsm.v1 import (  # noqa: E402
    MACRO_STATES,
    STATE_M4_RANGE_EDGE_CHASE,
    scan_macro_context_for_side,
)
from quant_lib.regimes.multi_ma_s_fsm import (  # noqa: E402
    DEFAULT_TRIADS,
    STATE_MS3_S_TURN_CONFIRM,
    SUBTYPE_DEEP_S,
    TIER_NAMES,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    TIER_T3_WATCH,
    TIER_T4_REJECT,
    V3_RULES,
    precompute_multi_s_v3_context,
    scan_multi_ma_s_v3_fsm,
)

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200

CONTRACTS: Tuple[str, ...] = (
    "KQ.i@CFFEX.IM",
    "KQ.i@CZCE.OI",
    "KQ.i@CZCE.SA",
    "KQ.i@CZCE.SH",
    "KQ.i@DCE.jm",
    "KQ.i@DCE.lh",
    "KQ.i@DCE.p",
    "KQ.i@GFEX.lc",
    "KQ.i@INE.sc",
    "KQ.i@SHFE.ao",
    "KQ.i@SHFE.br",
    "KQ.i@SHFE.ni",
    "KQ.i@SHFE.ru",
    "KQ.i@SHFE.sn",
    "KQ.i@SHFE.sp",
)
TIMEFRAMES: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
TRIADS: Tuple[str, ...] = ("5_10_20", "10_20_35", "20_35_60")

JSON_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/gate12_v3_result.json"
MD_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/GATE12_V3_AUDIT.md"


def _sha12(rel_path: str) -> str:
    return hashlib.sha256((_ROOT / rel_path).read_bytes()).hexdigest()[:12]


def _process_series(task: Tuple[str, str]) -> Dict[str, Any]:
    sym, tf = task
    cid = f"tianqin:{sym}"
    try:
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=cid)["bars"])
    except Exception:
        return {"sym": sym, "tf": tf, "bars_design": 0, "max_ts": 0, "events": []}
    if not bs:
        return {"sym": sym, "tf": tf, "bars_design": 0, "max_ts": 0, "events": []}

    ts_all = np.array([int(b["time"]) for b in bs], dtype=np.int64)
    in_design = np.where((ts_all >= DESIGN_START) & (ts_all <= DESIGN_END))[0]
    if len(in_design) < 30:
        return {"sym": sym, "tf": tf, "bars_design": len(in_design), "max_ts": int(ts_all[-1]), "events": []}

    first_d = int(in_design[0])
    last_d = int(in_design[-1])
    off = max(0, first_d - WARMUP_BARS)
    sub = bs[off : last_d + 1]
    min_local_j = first_d - off
    mid_local_j = min_local_j + (last_d - first_d) // 2

    o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
    h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
    l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
    c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
    t_sub = ts_all[off : last_d + 1]

    ctx = precompute_multi_s_v3_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
    atr = ctx["atr"]
    mac_cache = {1: scan_macro_context_for_side(ctx, 1), -1: scan_macro_context_for_side(ctx, -1)}

    evs: List[Dict[str, Any]] = []
    for tk in TRIADS:
        fm = scan_multi_ma_s_v3_fsm(ctx, triad=tk)
        for sd in (1, -1):
            sub_ms = fm[sd]
            mac_st = mac_cache[sd]["state"]
            idxs = np.where(
                (sub_ms["state"] == STATE_MS3_S_TURN_CONFIRM) & (sub_ms["coupled_wave_num"] == 1)
            )[0]
            for j_raw in idxs:
                j = int(j_raw)
                if j < min_local_j or j + 20 >= len(c):
                    continue
                bt = int(t_sub[j])
                if bt < DESIGN_START or bt > DESIGN_END:
                    continue
                a = max(float(atr[j]), 1e-9)
                ret5 = float(sd * (c[j + 5] - c[j]) / a)
                ret10 = float(sd * (c[j + 10] - c[j]) / a)
                ret20 = float(sd * (c[j + 20] - c[j]) / a)
                if sd == 1:
                    mfe20 = float(np.max(h[j + 1 : j + 21] - c[j]) / a)
                    mae20 = float(np.min(l[j + 1 : j + 21] - c[j]) / a)
                else:
                    mfe20 = float(np.max(c[j] - l[j + 1 : j + 21]) / a)
                    mae20 = float(np.min(c[j] - h[j + 1 : j + 21]) / a)

                sub_code = int(sub_ms["subtype"][j])
                gms = float(sub_ms["gap_ms"][j])
                old_wb_keep = (
                    tk in ("10_20_35", "5_10_20")
                    and int(mac_st[j]) != STATE_M4_RANGE_EDGE_CHASE
                    and not (sub_code == SUBTYPE_DEEP_S and gms >= 1.20)
                )
                evs.append({
                    "sym": sym,
                    "tf": tf,
                    "triad": tk,
                    "side": int(sd),
                    "j_local": j,
                    "ts": bt,
                    "half": 1 if j <= mid_local_j else 2,
                    "tier": int(sub_ms["tier"][j]),
                    "n_def": int(sub_ms["n_defects"][j]),
                    "defect_mask": int(sub_ms["defect_mask"][j]),
                    "macro": int(mac_st[j]),
                    "n_ma_pos": int(sub_ms["n_ma_pos"][j]),
                    "charge": int(sub_ms["charge_tag"][j]) == 1,
                    "old_wb_keep": bool(old_wb_keep),
                    "ret5": ret5,
                    "ret10": ret10,
                    "ret20": ret20,
                    "mfe20": mfe20,
                    "mae20": mae20,
                })
    return {
        "sym": sym,
        "tf": tf,
        "bars_design": len(in_design),
        "max_ts": int(ts_all[-1]),
        "events": evs,
    }


def _agg(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0, "ret5": 0.0, "ret10": 0.0, "ret20_mean": 0.0, "ret20_med": 0.0, "mfe20": 0.0, "mae20": 0.0, "wr20": 0.0}
    r5 = np.array([r["ret5"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10"] for r in rows], dtype=np.float64)
    r20 = np.array([r["ret20"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret5": round(float(np.mean(r5)), 4),
        "ret10": round(float(np.mean(r10)), 4),
        "ret20_mean": round(float(np.mean(r20)), 4),
        "ret20_med": round(float(np.median(r20)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20": round(float(np.mean(r20 > 0.0) * 100.0), 2),
    }


def _dedup_events(rows: List[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    triad_rank = {"10_20_35": 0, "5_10_20": 1, "20_35_60": 2}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], r["side"]), []).append(r)
    kept: List[Dict[str, Any]] = []
    for _, grp in by_bucket.items():
        grp.sort(key=lambda x: (x["j_local"], triad_rank.get(x["triad"], 9)))
        last_j = -10**9
        for r in grp:
            if r["j_local"] - last_j >= min_gap:
                kept.append(r)
                last_j = r["j_local"]
    return kept


def generate_markdown(result: Dict[str, Any]) -> str:
    """Render `GATE12_V3_AUDIT.md` strictly from `gate12_v3_result.json`."""
    lines: List[str] = []
    sha = result["sha12"]
    lines.append("# `multi_ma_s_fsm/v3` 闸门 2 全量审计报告（`Design_2025_2026` · 零离场 · `D-78`）\n")
    lines.append(
        f"- **数据范围与截点**：`15` 主连 × `10` 周期（`3m..2d`），严格限制触发点落在 `Design_2025_2026` "
        f"(`{result['design_start']}..{result['design_end']}`，共 `{result['total_design_bars']:,}` 棒 + `200` 棒前置 warmup)，"
        f"全集最大时间戳 `{result['data_cutoff_ts']}`（**`Val_Look=0, MT4_Look=0`**）。"
    )
    lines.append(
        f"- **冻结校验 SHA12**：`v3={sha['v3']}` / `v2={sha['v2']}` / `v1={sha['v1']}` / "
        f"`single_v1={sha['single_v1']}` / `macro_v1={sha['macro_v1']}`。"
    )
    lines.append(
        f"- **事前预测与失败标准**：预测 `T1_CORE > T2_GOOD > T3_WATCH ≈ T4_REJECT` 且 `T1 ret20 > v2 W1 全集`；"
        f"失败标准为 `T1 ret20 <= v2 全集` 或前后半段方向相反。结果：**`{result['verdict']}`**。\n"
    )

    def _tbl(headers: List[str], rows_data: List[List[str]]) -> None:
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("|" + "|".join(["---:" if i > 0 else "---" for i in range(len(headers))]) + "|")
        for rd in rows_data:
            lines.append("| " + " | ".join(rd) + " |")
        lines.append("")

    def _row(label: str, st: Dict[str, Any]) -> List[str]:
        return [
            label,
            f"{st['n']:,}",
            f"{st['ret5']:+.4f}",
            f"{st['ret10']:+.4f}",
            f"{st['ret20_mean']:+.4f}",
            f"{st['ret20_med']:+.4f}",
            f"{st['mfe20']:+.3f}",
            f"{st['mae20']:+.3f}",
            f"{st['wr20']:.2f}%",
        ]

    hdr = ["分组", "N", "ret5", "ret10", "ret20均", "ret20中位", "MFE20", "MAE20", "WR20"]
    ov = result["overall"]
    lines.append("## 一、全集 `v2 W1` 基线 vs `v3` Tier 分级 & 旧 Workbench 过滤器对照\n")
    _tbl(
        hdr,
        [
            _row("`v2_W1_All` (全三线组基线)", ov["v2_all"]),
            _row("`T1_CORE` (0瑕 & 7-8/8)", ov["T1_CORE"]),
            _row("`T2_GOOD` (1瑕 & 7-8/8)", ov["T2_GOOD"]),
            _row("**`T1 + T2` (v3 核准放行区)**", ov["T1_T2"]),
            _row("`T1 + T2 + 蓄力(atr_comp<0.85)`", ov["T1_T2_CHARGE"]),
            _row("`T3_WATCH` (<=1瑕 & <=6/8)", ov["T3_WATCH"]),
            _row("`T4_REJECT` (>=2瑕)", ov["T4_REJECT"]),
            _row("`T3 + T4` (v3 拒绝/降级区)", ov["T3_T4"]),
            _row("`Old_WB_Filter` (10&5 · 去M4+深劈)", ov["OLD_WB_FILTER"]),
        ],
    )

    lines.append("## 二、前后半段稳健性（按序列内部 `Design` 中点 bar 切分）\n")
    hs = result["halves"]
    _tbl(
        hdr,
        [
            _row("前半段 `v2_All`", hs["half1"]["v2_all"]),
            _row("前半段 `T1_CORE`", hs["half1"]["T1_CORE"]),
            _row("前半段 `T2_GOOD`", hs["half1"]["T2_GOOD"]),
            _row("前半段 `T1+T2`", hs["half1"]["T1_T2"]),
            _row("前半段 `T3+T4`", hs["half1"]["T3_T4"]),
            _row("后半段 `v2_All`", hs["half2"]["v2_all"]),
            _row("后半段 `T1_CORE`", hs["half2"]["T1_CORE"]),
            _row("后半段 `T2_GOOD`", hs["half2"]["T2_GOOD"]),
            _row("后半段 `T1+T2`", hs["half2"]["T1_T2"]),
            _row("后半段 `T3+T4`", hs["half2"]["T3_T4"]),
        ],
    )

    lines.append("## 三、按三线组拆分（`5_10_20 / 10_20_35 / 20_35_60`）\n")
    tr_rows: List[List[str]] = []
    for tk in TRIADS:
        tb = result["by_triad"][tk]
        for key in ("v2_all", "T1_CORE", "T2_GOOD", "T1_T2", "T3_WATCH", "T4_REJECT"):
            tr_rows.append(_row(f"`{tk}` · {key}", tb[key]))
    _tbl(hdr, tr_rows)

    lines.append("## 四、按 `10` 个周期拆分（`T1+T2` vs `T3+T4` & `T1` vs `v2`）\n")
    tf_hdr = ["周期", "v2 N", "v2 ret20", "T1 N", "T1 ret20", "T1+T2 N", "T1+T2 ret20", "T3+T4 N", "T3+T4 ret20", "Δ(T1+T2 - T3+T4)"]
    tf_rows: List[List[str]] = []
    for tf in TIMEFRAMES:
        bt = result["by_tf"][tf]
        diff = bt["T1_T2"]["ret20_mean"] - bt["T3_T4"]["ret20_mean"]
        tf_rows.append([
            f"`{tf}`",
            f"{bt['v2_all']['n']:,}",
            f"{bt['v2_all']['ret20_mean']:+.4f}",
            f"{bt['T1_CORE']['n']:,}",
            f"{bt['T1_CORE']['ret20_mean']:+.4f}",
            f"{bt['T1_T2']['n']:,}",
            f"{bt['T1_T2']['ret20_mean']:+.4f}",
            f"{bt['T3_T4']['n']:,}",
            f"{bt['T3_T4']['ret20_mean']:+.4f}",
            f"{diff:+.4f}",
        ])
    _tbl(tf_hdr, tf_rows)

    lines.append("## 五、同向 20 根去重后表现（跨三线组去重，`gap >= 20`）\n")
    dd = result["dedup20"]
    _tbl(
        hdr,
        [
            _row("去重 `v2_All`", dd["v2_all"]),
            _row("去重 `T1_CORE`", dd["T1_CORE"]),
            _row("去重 `T2_GOOD`", dd["T2_GOOD"]),
            _row("去重 `T1+T2`", dd["T1_T2"]),
            _row("去重 `T3_WATCH`", dd["T3_WATCH"]),
            _row("去重 `T4_REJECT`", dd["T4_REJECT"]),
            _row("去重 `T3+T4`", dd["T3_T4"]),
        ],
    )

    lines.append("## 六、T3 拆分与大背景交叉（诊断，不改 `v3.0` 分级）\n")
    _tbl(
        hdr,
        [
            _row("`T3_zero_def` (`0`瑕且 `<=6/8`)", ov["T3_zero_def"]),
            _row("`T3_only_D8` (仅顶大均线墙且 `<=6/8`)", ov["T3_only_D8"]),
            _row("`T3_other` (`T3` 其余单瑕)", ov["T3_other"]),
        ]
        + [_row(f"`T3` × `{mname}`", ov["T3_by_macro"][mname]) for mname in MACRO_STATES]
        + [_row(f"`T1+T2` × `{mname}`", ov["T1_T2_by_macro"][mname]) for mname in MACRO_STATES],
    )
    return "\n".join(lines)


def main() -> int:
    tasks = [(sym, tf) for sym in CONTRACTS for tf in TIMEFRAMES]
    with mp.Pool(processes=min(8, mp.cpu_count() or 4)) as pool:
        results = pool.map(_process_series, tasks)

    total_bars = sum(int(r["bars_design"]) for r in results)
    max_ts = max(int(r["max_ts"]) for r in results)
    all_evs: List[Dict[str, Any]] = []
    for r in results:
        all_evs.extend(r["events"])

    def _bucket_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        t3_rows = [x for x in rows if x["tier"] == TIER_T3_WATCH]
        t12_rows = [x for x in rows if x["tier"] in (TIER_T1_CORE, TIER_T2_GOOD)]
        return {
            "v2_all": _agg(rows),
            "T1_CORE": _agg([x for x in rows if x["tier"] == TIER_T1_CORE]),
            "T2_GOOD": _agg([x for x in rows if x["tier"] == TIER_T2_GOOD]),
            "T1_T2": _agg(t12_rows),
            "T1_T2_CHARGE": _agg([x for x in t12_rows if x["charge"]]),
            "T3_WATCH": _agg(t3_rows),
            "T4_REJECT": _agg([x for x in rows if x["tier"] == TIER_T4_REJECT]),
            "T3_T4": _agg([x for x in rows if x["tier"] in (TIER_T3_WATCH, TIER_T4_REJECT)]),
            "OLD_WB_FILTER": _agg([x for x in rows if x["old_wb_keep"]]),
            "T3_zero_def": _agg([x for x in t3_rows if x["n_def"] == 0]),
            "T3_only_D8": _agg([x for x in t3_rows if x["defect_mask"] == (1 << 7)]),
            "T3_other": _agg([x for x in t3_rows if x["n_def"] != 0 and x["defect_mask"] != (1 << 7)]),
            "T3_by_macro": {
                mname: _agg([x for x in t3_rows if x["macro"] == mcode])
                for mcode, mname in enumerate(MACRO_STATES)
            },
            "T1_T2_by_macro": {
                mname: _agg([x for x in t12_rows if x["macro"] == mcode])
                for mcode, mname in enumerate(MACRO_STATES)
            },
        }

    overall = _bucket_stats(all_evs)
    h1_rows = [x for x in all_evs if x["half"] == 1]
    h2_rows = [x for x in all_evs if x["half"] == 2]
    halves = {"half1": _bucket_stats(h1_rows), "half2": _bucket_stats(h2_rows)}
    by_triad = {tk: _bucket_stats([x for x in all_evs if x["triad"] == tk]) for tk in TRIADS}
    by_tf = {tf: _bucket_stats([x for x in all_evs if x["tf"] == tf]) for tf in TIMEFRAMES}
    dedup_rows = _dedup_events(all_evs, min_gap=20)
    dedup20 = _bucket_stats(dedup_rows)

    t1_gt_v2 = overall["T1_CORE"]["ret20_mean"] > overall["v2_all"]["ret20_mean"]
    h1_pos = halves["half1"]["T1_T2"]["ret20_mean"] > halves["half1"]["T3_T4"]["ret20_mean"]
    h2_pos = halves["half2"]["T1_T2"]["ret20_mean"] > halves["half2"]["T3_T4"]["ret20_mean"]
    verdict = "PASS" if (t1_gt_v2 and h1_pos and h2_pos) else "FAIL"

    payload = {
        "schema": "multi_ma_s_v3_gate2_v1",
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "design_start": DESIGN_START,
        "design_end": DESIGN_END,
        "warmup_bars": WARMUP_BARS,
        "total_design_bars": total_bars,
        "data_cutoff_ts": max_ts,
        "verdict": verdict,
        "sha12": {
            "v3": _sha12("quant_lib/regimes/multi_ma_s_fsm/v3.py"),
            "v2": _sha12("quant_lib/regimes/multi_ma_s_fsm/v2.py"),
            "v1": _sha12("quant_lib/regimes/multi_ma_s_fsm/v1.py"),
            "single_v1": _sha12("quant_lib/regimes/single_ma_s_fsm/v1.py"),
            "macro_v1": _sha12("quant_lib/regimes/macro_context_fsm/v1.py"),
        },
        "v3_rules": {k: (list(v) if isinstance(v, tuple) else v) for k, v in V3_RULES.items()},
        "overall": overall,
        "halves": halves,
        "by_triad": by_triad,
        "by_tf": by_tf,
        "dedup20": dedup20,
    }
    JSON_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(generate_markdown(payload), encoding="utf-8")

    print(f"Gate-2 Design_2025_2026 Audit Verdict: {verdict}")
    print(f"v2_all N={overall['v2_all']['n']} ret20={overall['v2_all']['ret20_mean']:+.4f}")
    print(f"T1     N={overall['T1_CORE']['n']} ret20={overall['T1_CORE']['ret20_mean']:+.4f}")
    print(f"T2     N={overall['T2_GOOD']['n']} ret20={overall['T2_GOOD']['ret20_mean']:+.4f}")
    print(f"T1+T2  N={overall['T1_T2']['n']} ret20={overall['T1_T2']['ret20_mean']:+.4f}")
    print(f"T3     N={overall['T3_WATCH']['n']} ret20={overall['T3_WATCH']['ret20_mean']:+.4f}")
    print(f"T4     N={overall['T4_REJECT']['n']} ret20={overall['T4_REJECT']['ret20_mean']:+.4f}")
    print(f"Wrote {JSON_OUT} and {MD_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
