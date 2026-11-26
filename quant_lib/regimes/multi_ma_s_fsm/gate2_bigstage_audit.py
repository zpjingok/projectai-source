"""Gate-2 Exit-Free Big-Stage Audit (`FIRST / RELAY / FISH / COUNTER`) on `multi_ma_s_fsm.v3` (D-78).

Default Scope & Definitions (Zero Backtest / Zero Val Look / Zero Freeze Edits):
  - Macro big-stage proxy uses same-timeframe slow MAs: primary `Pb = 60` (`MA60`),
    robustness `Pb = 120` (`MA120`); does NOT read higher-TF bar streams.
  - `FISH` (fishtail / 鱼尾) is defined strictly by `single_ma_s_fsm(Pb)` being in deceleration
    without turning (`state in {2: S2_DECEL_ARC1, 3: S3_PRE_TURN_ARC2}` while `u_b > 0`), without wave count.
  - Sequential stage assignment on each `v2 MS3 W1` bar `j` (scoped to `5_10_20` & `10_20_35` `T1+T2`;
    all `v2 W1` also recorded as reference background):
      1. `NA`      if `not np.isfinite(u_b)`
      2. `COUNTER` if `u_b <= 0`
      3. `FISH`    if `state in (2, 3)`
      4. `RELAY`   if `state in (4, 5)` or `(state == 1 and wave_num >= 1)`
      5. `FIRST`   if `state in (0, 1)` and `wave_num == 0`

Pre-Registered Hypotheses (locked BEFORE execution; rules/thresholds will NOT be altered post-hoc):
  - P1: `FISH` `ret10 > 0` AND `ret20_minus_ret10 < 0`; AND `FISH` `giveback20` and `share_mfe_in_first10`
        are both higher than `RELAY` and `FIRST`.
  - P2: `RELAY` `ret20_minus_ret10 > 0` AND `FIRST` `ret20_minus_ret10 > 0`.
  - Fail criterion: `FISH.ret20_minus_ret10 >= RELAY.ret20_minus_ret10` OR `>= FIRST.ret20_minus_ret10`,
        OR half1 vs half2 signs flip on key stage difference.
  - Sample floor (`INSUFFICIENT`): any main `stage60` group (`FIRST/RELAY/FISH/COUNTER`) `N < 100`
        OR `NA > 20%` of `T1+T2`.

Usage:
    .venv/bin/python quant_lib/regimes/multi_ma_s_fsm/gate2_bigstage_audit.py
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
from quant_lib.regimes.ma_primitives import ensure_period  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import (  # noqa: E402
    STATE_MS3_S_TURN_CONFIRM,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    precompute_multi_s_v3_context,
    scan_multi_ma_s_v3_fsm,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm  # noqa: E402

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
TRIADS: Tuple[str, ...] = ("5_10_20", "10_20_35")
STAGES: Tuple[str, ...] = ("FIRST", "RELAY", "FISH", "COUNTER", "NA")
TF_BUCKETS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("3m-15m", ("3m", "5m", "10m", "15m")),
    ("30m-120m", ("30m", "60m", "120m")),
    ("240m-2d", ("240m", "1d", "2d")),
)

JSON_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/gate2_bigstage_result.json"
MD_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/GATE2_BIGSTAGE_AUDIT.md"


def _sha12(rel_path: str) -> str:
    return hashlib.sha256((_ROOT / rel_path).read_bytes()).hexdigest()[:12]


def _classify_stage(u_b: float, st: int, wn: int) -> str:
    if not np.isfinite(u_b):
        return "NA"
    if u_b <= 0.0:
        return "COUNTER"
    if st in (2, 3):
        return "FISH"
    if st in (4, 5) or (st == 1 and wn >= 1):
        return "RELAY"
    return "FIRST"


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
    sf60_all = scan_single_ma_s_fsm(ctx, 60)
    sf120_all = scan_single_ma_s_fsm(ctx, 120)
    vt60 = ensure_period(ctx, 60)["v_tilde"]
    vt120 = ensure_period(ctx, 120)["v_tilde"]

    evs: List[Dict[str, Any]] = []
    for tk in TRIADS:
        fm = scan_multi_ma_s_v3_fsm(ctx, triad=tk)
        for sd in (1, -1):
            sub_ms = fm[sd]
            sf60 = sf60_all[sd]
            sf120 = sf120_all[sd]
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
                    fav_path = (h[j + 1 : j + 21] - c[j]) / a
                    mae20 = float(np.min(l[j + 1 : j + 21] - c[j]) / a)
                else:
                    fav_path = (c[j] - l[j + 1 : j + 21]) / a
                    mae20 = float(np.min(c[j] - h[j + 1 : j + 21]) / a)

                mfe_idx0 = int(np.argmax(fav_path))
                mfe20 = float(fav_path[mfe_idx0])
                bars_to_mfe = mfe_idx0 + 1
                giveback20 = float(mfe20 - ret20)

                u60 = float(sd * vt60[j]) if np.isfinite(vt60[j]) else float("nan")
                u120 = float(sd * vt120[j]) if np.isfinite(vt120[j]) else float("nan")
                st60 = _classify_stage(u60, int(sf60["state"][j]), int(sf60["wave_num"][j]))
                st120 = _classify_stage(u120, int(sf120["state"][j]), int(sf120["wave_num"][j]))

                evs.append({
                    "sym": sym,
                    "tf": tf,
                    "triad": tk,
                    "side": int(sd),
                    "j_local": j,
                    "ts": bt,
                    "half": 1 if j <= mid_local_j else 2,
                    "tier": int(sub_ms["tier"][j]),
                    "stage60": st60,
                    "stage120": st120,
                    "ret5": ret5,
                    "ret10": ret10,
                    "ret20": ret20,
                    "mfe20": mfe20,
                    "mae20": mae20,
                    "bars_to_mfe": bars_to_mfe,
                    "giveback20": giveback20,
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
        return {
            "n": 0,
            "ret5": 0.0,
            "ret10": 0.0,
            "ret20_mean": 0.0,
            "ret20_med": 0.0,
            "ret20_minus_ret10": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "bars_to_mfe_med": 0.0,
            "bars_to_mfe_mean": 0.0,
            "giveback20_mean": 0.0,
            "share_mfe_in_first10": 0.0,
            "wr20": 0.0,
        }
    r5 = np.array([r["ret5"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10"] for r in rows], dtype=np.float64)
    r20 = np.array([r["ret20"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    btm = np.array([r["bars_to_mfe"] for r in rows], dtype=np.float64)
    gb = np.array([r["giveback20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret5": round(float(np.mean(r5)), 4),
        "ret10": round(float(np.mean(r10)), 4),
        "ret20_mean": round(float(np.mean(r20)), 4),
        "ret20_med": round(float(np.median(r20)), 4),
        "ret20_minus_ret10": round(float(np.mean(r20 - r10)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "bars_to_mfe_med": round(float(np.median(btm)), 2),
        "bars_to_mfe_mean": round(float(np.mean(btm)), 2),
        "giveback20_mean": round(float(np.mean(gb)), 4),
        "share_mfe_in_first10": round(float(np.mean(btm <= 10.0) * 100.0), 2),
        "wr20": round(float(np.mean(r20 > 0.0) * 100.0), 2),
    }


def _dedup_events(rows: List[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    triad_rank = {"10_20_35": 0, "5_10_20": 1}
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


def _stage_table(rows: List[Dict[str, Any]], field: str) -> Dict[str, Any]:
    out = {st: _agg([x for x in rows if x[field] == st]) for st in STAGES}
    out["ALL"] = _agg(rows)
    return out


def generate_markdown(res: Dict[str, Any]) -> str:
    """Render `GATE2_BIGSTAGE_AUDIT.md` strictly from `gate2_bigstage_result.json`."""
    lines: List[str] = []
    sha = res["sha12"]
    ev = res["evaluation"]
    lines.append("# `multi_ma_s_fsm/v3` 闸门 2 大级别阶段分组审计报告（第一波 / 中继 / 鱼尾 · 零离场 · `D-78`）\n")
    lines.append(
        f"- **范围与默认口径**：`15` 主连 × `10` 周期（`3m..2d`），`5_10_20` + `10_20_35` `T1+T2`（`Design_2025_2026` "
        f"`{res['design_start']}..{res['design_end']}`，共 `{res['total_design_bars']:,}` 棒 + `200` 棒 warmup，截点 `{res['data_cutoff_ts']}`，**`Val_Look=0, MT4_Look=0`**）。"
    )
    lines.append(
        f"- **默认口径说明**：大级别使用同周期大均线近似（主口径 **`MA60`**，稳健性口径 **`MA120`**，不读大一级周期 K 线）；"
        f"`FISH` 仅由慢均线处于 `S2_DECEL_ARC1 / S3_PRE_TURN_ARC2`（且 `u_b > 0`）定义，暂不叠加波次计数。"
    )
    lines.append(
        f"- **冻结校验 SHA12**：`v3={sha['v3']}` / `v2={sha['v2']}` / `single_v1={sha['single_v1']}`。"
    )
    lines.append(
        f"- **事前预测与判定**：**`{res['verdict']}`**（`P1_ret10>0={ev['p1_fish_ret10_pos']}`, "
        f"`P1_ret20-ret10<0={ev['p1_fish_decay']}`, `P1_gb_max={ev['p1_fish_gb_highest']}`, "
        f"`P1_early10_max={ev['p1_fish_early10_highest']}`, `P2_RELAY={ev['p2_relay_gt0']}`, "
        f"`P2_FIRST={ev['p2_first_gt0']}`, `FAIL_order={ev['fail_decay_not_worse']}`, "
        f"`FAIL_halves={ev['fail_halves_opposite']}`）。\n"
    )

    hdr = [
        "分组", "N", "ret5", "ret10", "ret20均(中位)", "ret20−ret10",
        "MFE20", "MAE20", "MFE峰根(中位/均)", "回吐giveback", "前10根见顶%", "WR20"
    ]

    def _tbl(rows_data: List[List[str]]) -> None:
        lines.append("| " + " | ".join(hdr) + " |")
        lines.append("|" + "|".join(["---:" if i > 0 else "---" for i in range(len(hdr))]) + "|")
        for rd in rows_data:
            lines.append("| " + " | ".join(rd) + " |")
        lines.append("")

    def _row(lbl: str, s: Dict[str, Any]) -> List[str]:
        return [
            lbl,
            f"{s['n']:,}",
            f"{s['ret5']:+.4f}",
            f"{s['ret10']:+.4f}",
            f"{s['ret20_mean']:+.4f} ({s['ret20_med']:+.3f})",
            f"{s['ret20_minus_ret10']:+.4f}",
            f"{s['mfe20']:+.3f}",
            f"{s['mae20']:+.3f}",
            f"{s['bars_to_mfe_med']:.1f} / {s['bars_to_mfe_mean']:.2f}",
            f"{s['giveback20_mean']:+.4f}",
            f"{s['share_mfe_in_first10']:.2f}%",
            f"{s['wr20']:.2f}%",
        ]

    lines.append("## 一、主口径 `stage60`（`T1+T2`）与稳健口径 `stage120` & 全 `v2 W1` 背景对照\n")
    rows1 = [_row(f"`stage60` · **{st}**", res["stage60_overall"][st]) for st in ("FIRST", "RELAY", "FISH", "COUNTER", "NA", "ALL")]
    rows1 += [_row(f"`stage120` · **{st}**", res["stage120_overall"][st]) for st in ("FIRST", "RELAY", "FISH", "COUNTER", "NA")]
    rows1 += [_row(f"`v2_W1_Bg` (`stage60`全集) · {st}", res["v2_all_bg_stage60"][st]) for st in ("FIRST", "RELAY", "FISH", "COUNTER", "ALL")]
    _tbl(rows1)

    lines.append("## 二、`stage60` × 前后半段\n")
    rows2 = []
    for h_key, h_cn in (("half1", "前半段"), ("half2", "后半段")):
        for st in ("FIRST", "RELAY", "FISH", "COUNTER"):
            rows2.append(_row(f"{h_cn} · {st}", res["stage60_halves"][h_key][st]))
    _tbl(rows2)

    lines.append("## 三、`stage60` × 三线组 & Tier & 周期桶 & 20 根去重\n")
    rows3 = []
    for tk in TRIADS:
        for st in ("FIRST", "RELAY", "FISH", "COUNTER"):
            rows3.append(_row(f"`{tk}` · {st}", res["stage60_by_triad"][tk][st]))
    for tn in ("T1_CORE", "T2_GOOD"):
        for st in ("FIRST", "RELAY", "FISH", "COUNTER"):
            rows3.append(_row(f"`{tn}` · {st}", res["stage60_by_tier"][tn][st]))
    for bname, _ in TF_BUCKETS:
        for st in ("FIRST", "RELAY", "FISH", "COUNTER"):
            rows3.append(_row(f"`{bname}` · {st}", res["stage60_by_tf_bucket"][bname][st]))
    for st in ("FIRST", "RELAY", "FISH", "COUNTER", "ALL"):
        rows3.append(_row(f"去重20b · {st}", res["stage60_dedup20"][st]))
    _tbl(rows3)

    return "\n".join(lines)


def main() -> int:
    tasks = [(sym, tf) for sym in CONTRACTS for tf in TIMEFRAMES]
    with mp.Pool(processes=min(8, mp.cpu_count() or 4)) as pool:
        results = pool.map(_process_series, tasks)

    total_bars = sum(int(r["bars_design"]) for r in results)
    max_ts = max(int(r["max_ts"]) for r in results)
    all_v2: List[Dict[str, Any]] = []
    for r in results:
        all_v2.extend(r["events"])

    t12 = [x for x in all_v2 if x["tier"] in (TIER_T1_CORE, TIER_T2_GOOD)]

    s60 = _stage_table(t12, "stage60")
    s120 = _stage_table(t12, "stage120")
    v2_bg = _stage_table(all_v2, "stage60")
    halves = {
        "half1": _stage_table([x for x in t12 if x["half"] == 1], "stage60"),
        "half2": _stage_table([x for x in t12 if x["half"] == 2], "stage60"),
    }
    by_triad = {tk: _stage_table([x for x in t12 if x["triad"] == tk], "stage60") for tk in TRIADS}
    by_tier = {
        "T1_CORE": _stage_table([x for x in t12 if x["tier"] == TIER_T1_CORE], "stage60"),
        "T2_GOOD": _stage_table([x for x in t12 if x["tier"] == TIER_T2_GOOD], "stage60"),
    }
    by_tf_b = {
        bname: _stage_table([x for x in t12 if x["tf"] in tfs], "stage60")
        for bname, tfs in TF_BUCKETS
    }
    dedup20 = _stage_table(_dedup_events(t12, min_gap=20), "stage60")

    # Evaluate pre-registered predictions
    min_n = min(s60[k]["n"] for k in ("FIRST", "RELAY", "FISH", "COUNTER"))
    na_pct = s60["NA"]["n"] / max(len(t12), 1)

    p1_ret10 = s60["FISH"]["ret10"] > 0.0
    p1_decay = s60["FISH"]["ret20_minus_ret10"] < 0.0
    p1_gb = (s60["FISH"]["giveback20_mean"] > s60["RELAY"]["giveback20_mean"]) and (
        s60["FISH"]["giveback20_mean"] > s60["FIRST"]["giveback20_mean"]
    )
    p1_e10 = (s60["FISH"]["share_mfe_in_first10"] > s60["RELAY"]["share_mfe_in_first10"]) and (
        s60["FISH"]["share_mfe_in_first10"] > s60["FIRST"]["share_mfe_in_first10"]
    )
    p2_relay = s60["RELAY"]["ret20_minus_ret10"] > 0.0
    p2_first = s60["FIRST"]["ret20_minus_ret10"] > 0.0

    fail_order = (
        s60["FISH"]["ret20_minus_ret10"] >= s60["RELAY"]["ret20_minus_ret10"]
        or s60["FISH"]["ret20_minus_ret10"] >= s60["FIRST"]["ret20_minus_ret10"]
    )
    h1_f = halves["half1"]["FISH"]["ret20_minus_ret10"]
    h2_f = halves["half2"]["FISH"]["ret20_minus_ret10"]
    h1_r = halves["half1"]["RELAY"]["ret20_minus_ret10"]
    h2_r = halves["half2"]["RELAY"]["ret20_minus_ret10"]
    h1_1 = halves["half1"]["FIRST"]["ret20_minus_ret10"]
    h2_1 = halves["half2"]["FIRST"]["ret20_minus_ret10"]
    # Opposite-sign check on the core differential (FISH vs RELAY/FIRST) and FISH decay
    d_h1_fr = h1_f - h1_r
    d_h2_fr = h2_f - h2_r
    d_h1_f1 = h1_f - h1_1
    d_h2_f1 = h2_f - h2_1
    fail_halves = (d_h1_fr * d_h2_fr < 0) or (d_h1_f1 * d_h2_f1 < 0)

    if min_n < 100 or na_pct > 0.20:
        verdict = "INSUFFICIENT"
    elif fail_order or fail_halves:
        verdict = "FAIL"
    elif p1_ret10 and p1_decay and p1_gb and p1_e10 and p2_relay and p2_first:
        verdict = "PASS"
    else:
        verdict = "PARTIAL"

    evaluation = {
        "min_main_group_n": min_n,
        "na_share": round(na_pct, 4),
        "p1_fish_ret10_pos": p1_ret10,
        "p1_fish_decay": p1_decay,
        "p1_fish_gb_highest": p1_gb,
        "p1_fish_early10_highest": p1_e10,
        "p2_relay_gt0": p2_relay,
        "p2_first_gt0": p2_first,
        "fail_decay_not_worse": fail_order,
        "fail_halves_opposite": fail_halves,
        "half_diffs_fish_minus_relay": [round(d_h1_fr, 4), round(d_h2_fr, 4)],
        "half_diffs_fish_minus_first": [round(d_h1_f1, 4), round(d_h2_f1, 4)],
    }

    payload = {
        "schema": "multi_ma_s_v3_gate2_bigstage_v1",
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "design_start": DESIGN_START,
        "design_end": DESIGN_END,
        "warmup_bars": WARMUP_BARS,
        "total_design_bars": total_bars,
        "data_cutoff_ts": max_ts,
        "triads": list(TRIADS),
        "tier_scope": "T1_CORE + T2_GOOD",
        "stage_rules_text": (
            "1.NA(not finite u_b) -> 2.COUNTER(u_b<=0) -> 3.FISH(state in {2,3}) -> "
            "4.RELAY(state in {4,5} or (state==1 and wave_num>=1)) -> 5.FIRST(state in {0,1} and wave_num==0)"
        ),
        "preregistered_predictions": {
            "P1": "FISH ret10>0, ret20-ret10<0, giveback20>RELAY&FIRST, share_mfe_in_first10>RELAY&FIRST",
            "P2": "RELAY ret20-ret10>0 and FIRST ret20-ret10>0",
            "FAIL": "FISH ret20-ret10 >= RELAY or FIRST, or halves flip sign",
            "INSUFFICIENT": "any main stage60 group N<100 or NA>20%",
        },
        "verdict": verdict,
        "evaluation": evaluation,
        "sha12": {
            "v3": _sha12("quant_lib/regimes/multi_ma_s_fsm/v3.py"),
            "v2": _sha12("quant_lib/regimes/multi_ma_s_fsm/v2.py"),
            "single_v1": _sha12("quant_lib/regimes/single_ma_s_fsm/v1.py"),
        },
        "stage60_overall": s60,
        "stage120_overall": s120,
        "v2_all_bg_stage60": v2_bg,
        "stage60_halves": halves,
        "stage60_by_triad": by_triad,
        "stage60_by_tier": by_tier,
        "stage60_by_tf_bucket": by_tf_b,
        "stage60_dedup20": dedup20,
    }
    JSON_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(generate_markdown(payload), encoding="utf-8")

    print(f"Gate-2 Big-Stage Verdict: {verdict} (T1+T2 N={len(t12)}, v2_bg N={len(all_v2)})")
    for st in ("FIRST", "RELAY", "FISH", "COUNTER", "NA"):
        r = s60[st]
        print(f"  s60 {st:7s}: N={r['n']:4d} | r5={r['ret5']:+.4f} r10={r['ret10']:+.4f} r20={r['ret20_mean']:+.4f} r20-10={r['ret20_minus_ret10']:+.4f} | b2mfe={r['bars_to_mfe_med']:.1f}/{r['bars_to_mfe_mean']:.2f} gb={r['giveback20_mean']:+.4f} e10={r['share_mfe_in_first10']:.1f}%")
    print(f"Wrote {JSON_OUT} and {MD_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
