"""Run 239: D-78 Gate 1 + Gate 2 Explore — `turtle_soup_state/v2` (No-S Long Vacuum + Multi-Bar Sweep).

Evaluates ZPJ's hypothesis on `Design_2025_2026 ONLY` (`15` contracts x `8` TFs `5m..1d`,
`Val_Look=0`, `MT4_Look=0`, ZERO trading backtests, ZERO exit simulations).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_239_turtle_soup_v2_nos_vacuum_gate12_ag_explore/run239_turtle_soup_v2_nos_vacuum_gate12.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import pathlib
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.data import get_symbol_tick  # noqa: E402
from quant_lib.entries.s_curve.scurve_evolved_v2 import scan_scurve_evolved_v2  # noqa: E402
from quant_lib.regimes.ma355060_orbit_fsm.v1 import compute_atr14  # noqa: E402
from quant_lib.regimes.turtle_soup_state.v1 import (  # noqa: E402
    classify_turtle_soup_for_side,
    precompute_turtle_soup_masks,
)
from quant_lib.regimes.turtle_soup_state.v2 import (  # noqa: E402
    classify_turtle_soup_v2_for_side,
    precompute_turtle_soup_v2,
)

RUN_DIR = pathlib.Path(__file__).resolve().parent
JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200
N_RAND_SEEDS = 20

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

TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")

TRACKS: Tuple[str, ...] = (
    "V1_SingleBar20",
    "F3_MultiBarSweep_Ctrl",
    "F3_NonF1",
    "F1_NoS_Kin",
    "F1_NoS_SCExact",
    "F1_NonF2",
    "F2_TwoLeg_NonSTrap",
)


def _sha12(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(hashlib.blake2b(f"{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(), "little")


def _dedup_min_gap(rows: Sequence[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], int(r["side"])), []).append(r)
    kept: List[Dict[str, Any]] = []
    for grp in by_bucket.values():
        grp.sort(key=lambda x: int(x["j_local"]))
        last_j = -(10**9)
        for r in grp:
            j = int(r["j_local"])
            if j - last_j >= min_gap:
                kept.append(r)
                last_j = j
    return kept


def _agg(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "ret5": 0.0,
            "ret10": 0.0,
            "ret20_mean": 0.0,
            "ret20_med": 0.0,
            "r20_10": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20": 0.0,
            "retrace20_mean": 0.0,
            "retrace20_med": 0.0,
            "pct_retrace_gt50": 0.0,
        }
    r5 = np.array([r["ret5"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10"] for r in rows], dtype=np.float64)
    r20 = np.array([r["ret20"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    rt = np.array([r.get("retrace20", 0.0) for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret5": round(float(np.mean(r5)), 4),
        "ret10": round(float(np.mean(r10)), 4),
        "ret20_mean": round(float(np.mean(r20)), 4),
        "ret20_med": round(float(np.median(r20)), 4),
        "r20_10": round(float(np.mean(r20 - r10)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20": round(float(np.mean(r20 > 0.0) * 100.0), 2),
        "retrace20_mean": round(float(np.mean(rt) * 100.0), 2),
        "retrace20_med": round(float(np.median(rt) * 100.0), 2),
        "pct_retrace_gt50": round(float(np.mean(rt >= 0.50) * 100.0), 2),
    }


def _subset_stats(
    rows: Sequence[Dict[str, Any]],
    rand_sums: Optional[np.ndarray] = None,
    rand_cnt: int = 0,
) -> Dict[str, Any]:
    all_st = _agg(rows)
    h1_st = _agg([r for r in rows if r["half"] == 1])
    h2_st = _agg([r for r in rows if r["half"] == 2])
    d20_st = _agg(_dedup_min_gap(rows, 20))
    out: Dict[str, Any] = {
        **all_st,
        "half1_n": h1_st["n"],
        "half1_ret20": h1_st["ret20_mean"],
        "half2_n": h2_st["n"],
        "half2_ret20": h2_st["ret20_mean"],
        "dedup20_n": d20_st["n"],
        "dedup20_ret20": d20_st["ret20_mean"],
        "dedup20_retrace_gt50": d20_st["pct_retrace_gt50"],
    }
    if rand_sums is not None and rand_cnt > 0 and all_st["n"] > 0:
        seed_means = rand_sums / float(rand_cnt)
        rm = float(np.mean(seed_means))
        rs = float(np.std(seed_means))
        beats = int(np.sum(all_st["ret20_mean"] > seed_means))
        out["rand20_mean"] = round(rm, 4)
        out["rand20_std"] = round(rs, 4)
        out["delta_rand"] = round(float(all_st["ret20_mean"] - rm), 4)
        out["beat_seeds"] = beats
    else:
        out["rand20_mean"] = 0.0
        out["rand20_std"] = 0.0
        out["delta_rand"] = 0.0
        out["beat_seeds"] = 0
    return out


def _make_fwd_row(
    sym: str,
    tf: str,
    j: int,
    sd: int,
    mid_local_j: int,
    t_sub: np.ndarray,
    h0: np.ndarray,
    l0: np.ndarray,
    c0: np.ndarray,
    atr: np.ndarray,
) -> Optional[Dict[str, Any]]:
    if j < 0 or j + 20 >= len(c0):
        return None
    bt = int(t_sub[j])
    if bt < DESIGN_START or bt > DESIGN_END:
        return None
    a = float(atr[j])
    if not np.isfinite(a) or a <= 0.0:
        return None
    ret5 = float(sd * (c0[j + 5] - c0[j]) / a)
    ret10 = float(sd * (c0[j + 10] - c0[j]) / a)
    ret20 = float(sd * (c0[j + 20] - c0[j]) / a)
    if sd == 1:
        mfe20 = float(np.max(h0[j + 1 : j + 21] - c0[j]) / a)
        mae20 = float(np.min(l0[j + 1 : j + 21] - c0[j]) / a)
        win_peak = float(np.max(h0[max(0, j - 45) : j + 1]))
        win_low = float(np.min(l0[max(0, j - 8) : j + 1]))
        post_fav = float(np.max(h0[j + 1 : j + 21]))
    else:
        mfe20 = float(np.max(c0[j] - l0[j + 1 : j + 21]) / a)
        mae20 = float(np.min(c0[j] - h0[j + 1 : j + 21]) / a)
        win_peak = float(np.max(-l0[max(0, j - 45) : j + 1]))
        win_low = float(np.min(-h0[max(0, j - 8) : j + 1]))
        post_fav = float(np.max(-l0[j + 1 : j + 21]))
    prior_span = max(win_peak - win_low, a)
    retrace20 = max(0.0, (post_fav - win_low) / prior_span)
    return {
        "sym": sym,
        "tf": tf,
        "side": int(sd),
        "j_local": int(j),
        "ts": bt,
        "half": 1 if j <= mid_local_j else 2,
        "ret5": ret5,
        "ret10": ret10,
        "ret20": ret20,
        "mfe20": mfe20,
        "mae20": mae20,
        "retrace20": retrace20,
    }


def _load_sliced_design(sym: str, tf: str) -> Dict[str, Any]:
    try:
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
    except Exception:
        return {"ok": False, "bars_design": 0, "max_ts": 0}
    if not bs:
        return {"ok": False, "bars_design": 0, "max_ts": 0}
    ts_all = np.array([int(b["time"]) for b in bs], dtype=np.int64)
    in_design = np.where((ts_all >= DESIGN_START) & (ts_all <= DESIGN_END))[0]
    if len(in_design) < 30:
        return {"ok": False, "bars_design": int(len(in_design)), "max_ts": int(ts_all[-1])}
    first_d = int(in_design[0])
    last_d = int(in_design[-1])
    off = max(0, first_d - WARMUP_BARS)
    sub = bs[off : last_d + 1]
    return {
        "ok": True,
        "bars_design": int(len(in_design)),
        "max_ts": int(ts_all[-1]),
        "sub": sub,
        "ts_sub": ts_all[off : last_d + 1],
        "min_local_j": int(first_d - off),
        "mid_local_j": int((first_d - off) + (last_d - first_d) // 2),
    }


def _process_symbol(sym: str) -> Dict[str, Any]:
    tick = float(get_symbol_tick(sym))
    min_atr = 1.0 * tick

    rows_by_track: Dict[str, List[Dict[str, Any]]] = {tr: [] for tr in TRACKS}
    rand_sums: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}
    sc_gate_rows: Dict[str, List[Dict[str, Any]]] = {}
    total_elig = 0
    max_ts_by_tf: Dict[str, int] = {}

    for tf in TFS:
        loaded = _load_sliced_design(sym, tf)
        max_ts_by_tf[tf] = int(loaded.get("max_ts", 0))
        if not loaded["ok"]:
            continue
        sub = loaded["sub"]
        t_sub = loaded["ts_sub"]
        min_j = int(loaded["min_local_j"])
        mid_j = int(loaded["mid_local_j"])
        n = len(sub)

        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        p0 = float(c[0])
        h0, l0, c0 = h - p0, l - p0, c - p0
        atr = compute_atr14(h0, l0, c0)

        elig_mask = np.zeros(n, dtype=bool)
        if n > min_j + 20:
            elig_mask[min_j : n - 20] = (
                (t_sub[min_j : n - 20] >= DESIGN_START)
                & (t_sub[min_j : n - 20] <= DESIGN_END)
                & np.isfinite(atr[min_j : n - 20])
                & (atr[min_j : n - 20] >= min_atr)
            )
        elig_idx = np.where(elig_mask)[0]
        if len(elig_idx) == 0:
            continue
        total_elig += len(elig_idx) * 2

        ts_v1 = precompute_turtle_soup_masks(o, h, l, c, lookback=20, min_age=3, hold_bars=12)
        v2_kin = precompute_turtle_soup_v2(o, h, l, c)

        sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it")
        ext_s_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        for ev in sc_res["events"]:
            ji = int(ev["j"])
            sd_ev = int(ev["side"])
            if 0 <= ji < n and sd_ev in (1, -1):
                ext_s_mask[sd_ev][ji] = True
        v2_sc = precompute_turtle_soup_v2(o, h, l, c, external_s_mask=ext_s_mask)

        # Anti-chase diagnostic on SC_evo2 events
        for ev in sc_res["events"]:
            ji = int(ev["j"])
            sd_ev = int(ev["side"])
            if not (0 <= ji < n and elig_mask[ji]):
                continue
            row_sc = _make_fwd_row(sym, tf, ji, sd_ev, mid_j, t_sub, h0, l0, c0, atr)
            if row_sc is None:
                continue
            tier = str(ev.get("evo_tier", ""))
            grp = "Gold_Core" if ("TIER_A" in tier or "TIER_C_IT" in tier) else "Tier_B"
            st_v1 = classify_turtle_soup_for_side(ts_v1, ji, sd_ev)
            st_f1 = classify_turtle_soup_v2_for_side(v2_kin, "F1_NoS_VacuumSweep", ji, sd_ev)
            st_f2 = classify_turtle_soup_v2_for_side(v2_kin, "F2_TwoLeg_NonSTrap", ji, sd_ev)
            for tag_g, st_val in (("V1", st_v1), ("F1", st_f1), ("F2", st_f2)):
                is_ag = st_val in ("TS_Against", "TS_Both")
                lbl = "Against" if is_ag else "Neutral"
                sc_gate_rows.setdefault(f"All_SC__{tag_g}__{lbl}", []).append(row_sc)
                sc_gate_rows.setdefault(f"{grp}__{tag_g}__{lbl}", []).append(row_sc)

        for sd in (1, -1):
            ret20_elig = sd * (c0[elig_idx + 20] - c0[elig_idx]) / atr[elig_idx]
            s_key = "bull_sweep" if sd == 1 else "bear_sweep"

            f3_js = [int(j) for j in np.where(v2_kin["modes"]["F3_MultiBarSweep_Ctrl"][s_key])[0] if elig_mask[j]]
            f1_js = [int(j) for j in np.where(v2_kin["modes"]["F1_NoS_VacuumSweep"][s_key])[0] if elig_mask[j]]
            f2_js = [int(j) for j in np.where(v2_kin["modes"]["F2_TwoLeg_NonSTrap"][s_key])[0] if elig_mask[j]]
            f1_sc_js = [int(j) for j in np.where(v2_sc["modes"]["F1_NoS_VacuumSweep"][s_key])[0] if elig_mask[j]]
            v1_js = [int(j) for j in np.where(ts_v1[s_key])[0] if elig_mask[j]]

            f1_set = set(f1_js)
            f2_set = set(f2_js)
            f3_non_f1_js = [j for j in f3_js if not any((j + d) in f1_set for d in (-2, -1, 0, 1, 2))]
            f1_non_f2_js = [j for j in f1_js if not any((j + d) in f2_set for d in (-2, -1, 0, 1, 2))]

            track_js = {
                "V1_SingleBar20": v1_js,
                "F3_MultiBarSweep_Ctrl": f3_js,
                "F3_NonF1": f3_non_f1_js,
                "F1_NoS_Kin": f1_js,
                "F1_NoS_SCExact": f1_sc_js,
                "F1_NonF2": f1_non_f2_js,
                "F2_TwoLeg_NonSTrap": f2_js,
            }
            for tr, j_list in track_js.items():
                valid_cnt = 0
                for j in j_list:
                    row = _make_fwd_row(sym, tf, j, sd, mid_j, t_sub, h0, l0, c0, atr)
                    if row is None:
                        continue
                    rows_by_track[tr].append(row)
                    valid_cnt += 1
                if valid_cnt > 0:
                    if tr not in rand_sums:
                        rand_sums[tr] = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                        rand_cnts[tr] = 0
                    rand_cnts[tr] += valid_cnt
                    replace = len(ret20_elig) < valid_cnt
                    tag = f"TS2|{sym}|{tf}|{sd}|{tr}"
                    for seed in range(N_RAND_SEEDS):
                        rng = np.random.default_rng(_det_seed(tag, seed))
                        picks = rng.choice(len(ret20_elig), size=valid_cnt, replace=replace)
                        rand_sums[tr][seed] += float(np.sum(ret20_elig[picks]))

    return {
        "sym": sym,
        "max_ts_by_tf": max_ts_by_tf,
        "total_elig": total_elig,
        "rows_by_track": rows_by_track,
        "rand_sums": {tr: arr.tolist() for tr, arr in rand_sums.items()},
        "rand_cnts": rand_cnts,
        "sc_gate_rows": sc_gate_rows,
    }


def _run_gate1_im_check() -> Dict[str, Any]:
    sym = "SSE.000852"
    detail: Dict[str, Any] = {}
    pass_all = True

    def _ts(t: int) -> str:
        return dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")

    for tf in ("15m", "60m", "120m"):
        bs = data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"]
        o = np.array([float(b["open"]) for b in bs])
        h = np.array([float(b["high"]) for b in bs])
        l = np.array([float(b["low"]) for b in bs])
        c = np.array([float(b["close"]) for b in bs])
        t_arr = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        res_v1 = precompute_turtle_soup_masks(o, h, l, c)
        res_v2 = precompute_turtle_soup_v2(o, h, l, c)

        v1_win = [_ts(t_arr[i]) for i in np.where(res_v1["bull_sweep"])[0] if "2026-11-26 09:30" <= _ts(t_arr[i]) <= "2026-11-27 10:00"]
        f1_win = [_ts(t_arr[i]) for i in np.where(res_v2["modes"]["F1_NoS_VacuumSweep"]["bull_sweep"])[0] if "2026-11-26 09:30" <= _ts(t_arr[i]) <= "2026-11-27 10:00"]
        f2_win = [_ts(t_arr[i]) for i in np.where(res_v2["modes"]["F2_TwoLeg_NonSTrap"]["bull_sweep"])[0] if "2026-11-26 09:30" <= _ts(t_arr[i]) <= "2026-11-27 10:00"]
        f2_hits = [_ts(t_arr[i]) for i in np.where(res_v2["modes"]["F2_TwoLeg_NonSTrap"]["bull_sweep"])[0]]
        if tf == "15m":
            false_leg1 = [s for s in f2_hits if "2026-11-18 13:00" <= s <= "2026-11-20 14:30"]
        else:
            false_leg1 = [s for s in f2_hits if "2026-11-17 14:00" <= s <= "2026-11-19 10:00"]
        ok_tf = bool(len(v1_win) == 0 and len(f1_win) >= 1 and len(f2_win) >= 1 and len(false_leg1) == 0)
        pass_all = pass_all and ok_tf
        detail[tf] = {
            "v1_1126_hits": v1_win,
            "f1_1126_hits": f1_win,
            "f2_1126_hits": f2_win,
            "f2_leg1_false": false_leg1,
            "ok": ok_tf,
        }
    return {"pass_all": pass_all, "detail": detail}


def _build_report_md(res: Dict[str, Any]) -> str:
    g1 = res["gate1"]
    v = res["verdicts"]
    lines: List[str] = [
        f"# Run {res['run_id']}: D-78 Gate 1 + Gate 2 Explore — `turtle_soup_state/v2` (No-S Long Vacuum + Multi-Bar Sweep)",
        "",
        f"- **Data Slice & Cutoff**: `Design_2025_2026` (`{DESIGN_START}..{DESIGN_END}`), `15` `KQ.i` contracts × `8` TFs (`5m..1d`), max `1d` ts=`{res['data_cutoff']['max_1d_ts']}`, `Val_Look=0, MT4_Look=0`, ZERO trading backtests / ZERO exits.",
        f"- **Module SHA12s**: `turtle_soup_state/v2.py={res['sha12']['ts_v2']}`, `v1.py={res['sha12']['ts_v1']}`, `scurve_evolved_v2.py={res['sha12']['scurve_evo2']}`, `run239={res['sha12']['run_script']}`, runtime=`{res['elapsed_sec']}s`.",
        f"- **Verdicts (`D-78` Gate 1+2)**: Gate 1=`{v['Gate1']}`, `H_TS1`=`{v['H_TS1']}`, `H_TS2`=`{v['H_TS2']}`, `H_TS3`=`{v['H_TS3']}`, `H_TS4`=`{v['H_TS4']}`.",
        "",
        "## 1. Gate 1 Multi-Bar Sweep vs Waterfall Audit (`tianqin:SSE.000852`)",
    ]
    for tf in ("15m", "60m", "120m"):
        d = g1["detail"][tf]
        lines.append(
            f"- `{tf}` (`ok={d['ok']}`): `V1_1126={d['v1_1126_hits']}`, `F1_1126={d['f1_1126_hits']}`, "
            f"`F2_1126={d['f2_1126_hits']}`, `F2_Leg1_False={d['f2_leg1_false']}`."
        )

    lines.extend([
        "",
        "## 2. All-8TF Event Return & Prior-Space Retracement Comparison (`5m..1d`)",
        "",
        "| Track | N | dedup20 N | ret5 | ret10 | ret20 | med20 | mae20 | h1 | h2 | dedup20 R | WR20% | Δrand | Beat/20 | RetrMean% | Retr>=50%% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for tr in TRACKS:
        st = res["tracks_all"][tr]
        lines.append(
            f"| `{tr}` | {st['n']} | {st['dedup20_n']} | {st['ret5']:+.4f} | {st['ret10']:+.4f} | {st['ret20_mean']:+.4f} | "
            f"{st['ret20_med']:+.4f} | {st['mae20']:+.4f} | {st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | "
            f"{st['dedup20_ret20']:+.4f} | {st['wr20']:.2f} | {st['delta_rand']:+.4f} | {st['beat_seeds']} | "
            f"{st['retrace20_mean']:.2f} | {st['pct_retrace_gt50']:.2f} |"
        )

    lines.extend([
        "",
        "## 3. Per-TF Breakdown (`V1_SingleBar20` vs `F3_NonF1` vs `F1_NoS_Kin` vs `F2_TwoLeg_NonSTrap`)",
        "",
        "| TF | V1 N | V1 ret20 | F3_NonF1 N | F3_NonF1 ret20 | F1_Kin N | F1_Kin ret20 | F1 Retr>=50%% | F2 N | F2 ret20 | F2 Retr>=50%% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for tf in TFS:
        sv1 = res["by_tf"][tf]["V1_SingleBar20"]
        sf3n = res["by_tf"][tf]["F3_NonF1"]
        sf1 = res["by_tf"][tf]["F1_NoS_Kin"]
        sf2 = res["by_tf"][tf]["F2_TwoLeg_NonSTrap"]
        lines.append(
            f"| `{tf}` | {sv1['n']} | {sv1['ret20_mean']:+.4f} | {sf3n['n']} | {sf3n['ret20_mean']:+.4f} | "
            f"{sf1['n']} | {sf1['ret20_mean']:+.4f} | {sf1['pct_retrace_gt50']:.2f} | "
            f"{sf2['n']} | {sf2['ret20_mean']:+.4f} | {sf2['pct_retrace_gt50']:.2f} |"
        )

    lines.extend([
        "",
        "## 4. `H_TS4` Anti-Chase Diagnostic on `SC_evo2` (`All_SC`, `Gold_Core`, `Tier_B`)",
        "",
        "| Group | Sensor | State | N | ret20 | h1 | h2 | dedup20 R | WR20% |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for grp in ("All_SC", "Gold_Core", "Tier_B"):
        for s_name in ("V1", "F1", "F2"):
            for lbl in ("Against", "Neutral"):
                st = res["sc_gate"][f"{grp}__{s_name}__{lbl}"]
                lines.append(
                    f"| `{grp}` | `{s_name}` | `{lbl}` | {st['n']} | {st['ret20_mean']:+.4f} | "
                    f"{st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | {st['dedup20_ret20']:+.4f} | {st['wr20']:.2f} |"
                )

    return "\n".join(lines) + "\n"


def _verify_report_numbers(md_text: str, res: Dict[str, Any]) -> bool:
    for tr in TRACKS:
        st = res["tracks_all"][tr]
        for val in (st["ret20_mean"], st["pct_retrace_gt50"], st["delta_rand"]):
            s_chk = f"{val:+.4f}" if isinstance(val, float) and val in (st["ret20_mean"], st["delta_rand"]) else f"{val:.2f}"
            if s_chk not in md_text:
                return False
    return True


def main() -> None:
    t0 = time.time()
    n_workers = min(8, os.cpu_count() or 4)
    with mp.Pool(n_workers) as pool:
        sym_results = pool.map(_process_symbol, CONTRACTS)

    gate1 = _run_gate1_im_check()

    all_rows: Dict[str, List[Dict[str, Any]]] = {tr: [] for tr in TRACKS}
    rsums: Dict[str, np.ndarray] = {}
    rcnts: Dict[str, int] = {}
    sc_gate_all: Dict[str, List[Dict[str, Any]]] = {}
    max_1d_ts = 0
    total_elig = 0

    for sr in sym_results:
        max_1d_ts = max(max_1d_ts, int(sr["max_ts_by_tf"].get("1d", 0)))
        total_elig += int(sr["total_elig"])
        for tr, rows in sr["rows_by_track"].items():
            all_rows[tr].extend(rows)
        for tr, arr in sr["rand_sums"].items():
            rsums[tr] = rsums.get(tr, np.zeros(N_RAND_SEEDS, dtype=np.float64)) + np.array(arr, dtype=np.float64)
        for tr, cnt in sr["rand_cnts"].items():
            rcnts[tr] = rcnts.get(tr, 0) + int(cnt)
        for gk, rows in sr["sc_gate_rows"].items():
            sc_gate_all.setdefault(gk, []).extend(rows)

    tracks_all: Dict[str, Any] = {}
    for tr in TRACKS:
        tracks_all[tr] = _subset_stats(all_rows[tr], rsums.get(tr), rcnts.get(tr, 0))

    by_tf: Dict[str, Any] = {}
    for tf in TFS:
        by_tf[tf] = {
            tr: _subset_stats([r for r in all_rows[tr] if r["tf"] == tf])
            for tr in TRACKS
        }

    sc_gate_stats: Dict[str, Any] = {}
    for grp in ("All_SC", "Gold_Core", "Tier_B"):
        for s_name in ("V1", "F1", "F2"):
            for lbl in ("Against", "Neutral"):
                k = f"{grp}__{s_name}__{lbl}"
                sc_gate_stats[k] = _subset_stats(sc_gate_all.get(k, []))

    # Evaluate Pre-Registered Gate-2 Verdicts
    sv1 = tracks_all["V1_SingleBar20"]
    sf1 = tracks_all["F1_NoS_Kin"]
    sf2 = tracks_all["F2_TwoLeg_NonSTrap"]
    sf3n = tracks_all["F3_NonF1"]
    sf1n = tracks_all["F1_NonF2"]

    def _beats_v1(st: Dict[str, Any]) -> bool:
        return (
            st["dedup20_n"] >= 150
            and st["half1_ret20"] > 0.0
            and st["half2_ret20"] > 0.0
            and st["delta_rand"] >= 0.10
            and st["beat_seeds"] >= 16
            and (st["ret20_mean"] - sv1["ret20_mean"]) >= 0.10
        )

    h_ts1 = _beats_v1(sf1) or _beats_v1(sf2)
    h_ts2 = (
        (sf1["ret20_mean"] - sf3n["ret20_mean"]) >= 0.08
        and sf1["half1_ret20"] > sf3n["half1_ret20"]
        and sf1["half2_ret20"] > sf3n["half2_ret20"]
        and sf1["pct_retrace_gt50"] > sf3n["pct_retrace_gt50"]
    )
    h_ts3 = (
        sf2["half1_ret20"] > sf1n["half1_ret20"]
        and sf2["half2_ret20"] > sf1n["half2_ret20"]
        and sf2["mae20"] > sf1n["mae20"]
    )

    def _anti_ok(grp: str, s_name: str) -> bool:
        st = sc_gate_stats[f"{grp}__{s_name}__Against"]
        return st["n"] >= 30 and st["half1_ret20"] < 0.0 and st["half2_ret20"] < 0.0

    h_ts4 = any(_anti_ok(g, s) for g in ("All_SC", "Gold_Core", "Tier_B") for s in ("F1", "F2"))

    elapsed = round(time.time() - t0, 2)
    result: Dict[str, Any] = {
        "run_id": 239,
        "elapsed_sec": elapsed,
        "total_elig_bar_sides": total_elig,
        "data_cutoff": {
            "design_start": DESIGN_START,
            "design_end": DESIGN_END,
            "max_1d_ts": max_1d_ts,
            "val_look": 0,
            "mt4_look": 0,
        },
        "sha12": {
            "ts_v2": _sha12(_ROOT / "quant_lib/regimes/turtle_soup_state/v2.py"),
            "ts_v1": _sha12(_ROOT / "quant_lib/regimes/turtle_soup_state/v1.py"),
            "scurve_evo2": _sha12(_ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py"),
            "run_script": _sha12(pathlib.Path(__file__)),
        },
        "gate1": gate1,
        "tracks_all": tracks_all,
        "by_tf": by_tf,
        "sc_gate": sc_gate_stats,
        "verdicts": {
            "Gate1": "PASS" if gate1["pass_all"] else "FAIL",
            "H_TS1": "PASS" if h_ts1 else "FAIL",
            "H_TS2": "PASS" if h_ts2 else "FAIL",
            "H_TS3": "PASS" if h_ts3 else "FAIL",
            "H_TS4": "PASS" if h_ts4 else "FAIL",
        },
    }

    md_text = _build_report_md(result)
    num_ok = _verify_report_numbers(md_text, result)
    result["report_num_verify"] = bool(num_ok)

    manifest = {
        "run_id": 239,
        "source": "ZPJ 2026-11-27 SSE.000852 15m/60m/120m multi-bar Turtle Soup",
        "samples_pool": "quant_lib/regimes/turtle_soup_state/samples_pool.json",
        "gate1": gate1,
        "verdicts": result["verdicts"],
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(md_text, encoding="utf-8")
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"verdicts": result["verdicts"], "report_num_verify": num_ok, "elapsed_sec": elapsed}, ensure_ascii=False))


if __name__ == "__main__":
    main()
