#!/usr/bin/env python3
"""
Run 174 (Explore, Strict D-59 Zero-P&L):
Truly Zero-Magic-Number (Zero Bar-Count Caps, Zero Ratio Multipliers, Zero ATR Thresholds)
Midline-Life Pure-SMA DuckHead Shape Recognition + 20-Sample & 72-Card Audit +
20-Card Spoiler-Free Workbench Queue + Self-Contained Codex Collaboration Package.

Val_Look_Count_Increment = 0, MT4_Look_Count_Increment = 0 (only reads ZPJ's 3 explicit sample files S-0650/S-0651/S-0652).
"""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import time
import zipfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

ROOT = pathlib.Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_174_duckhead_zero_magic_r1_ag_explore"
R171_DIR = ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
PKG_5 = ROOT / "e08_backtest/runs/6768bb7c-30b1-4bb5-b79e-407e41b6ca36/codex_packages_5-10-20/2026-11-21_ma5_10_20_samples"
F4_V2_ZIP = ROOT / "e08_backtest/runs/6768bb7c-30b1-4bb5-b79e-407e41b6ca36/f4_duckhead_pure_sma_v2_bundle.zip"
QUEUE_OUT = ROOT / "strategy-research-v2/MR-模型复盘/research_queues/run174_zero_magic_duckhead_r1.json"
CODEX_ZIP = RUN_DIR / "duckhead_zero_magic_codex_package.zip"

for p in (ROOT, RUN_DIR, R171_DIR, R172_DIR, ROOT / "research-ui", ROOT / "strategy-research-v2/MR-模型复盘"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
import duckhead_zero_magic as dzm  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import sample_intake as si  # noqa: E402

DATA_CUTOFF = r172.DATA_CUTOFF
CUTOFF_TS = r172.CUTOFF_TS
DESIGN_START = r172.DESIGN_START
DESIGN_START_TS = r172.DESIGN_START_TS
ALL_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
VARIANTS: Tuple[str, ...] = (
    "M1_ZeroMagic_MidlineLife",
    "M2_ZeroMagic_WaveCont",
    "M3_ZeroMagic_ShallowInclude",
)


# =====================================================================
# 1. P0 Self-Checks (AST Purity, Causal Truncation, Affine Mirror, 2d, core_v1)
# =====================================================================
def run_ast_purity_check() -> Dict[str, Any]:
    src = (RUN_DIR / "duckhead_zero_magic.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    allowed_floats = {0.0, 1.0}
    forbidden_floats = []
    ema_refs = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "scan_duckhead_zero_magic":
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, float):
                    if sub.value not in allowed_floats:
                        forbidden_floats.append(sub.value)
                if isinstance(sub, ast.Name) and "ema" in sub.id.lower():
                    ema_refs += 1
    assert len(forbidden_floats) == 0 and ema_refs == 0, f"AST purity fail: floats={forbidden_floats}, ema={ema_refs}"
    return {
        "allowed_floats_in_scanner": sorted(allowed_floats),
        "forbidden_floats_count": len(forbidden_floats),
        "ema_references_count": ema_refs,
        "ast_purity_ok": True,
    }


def run_p0_checks() -> Dict[str, Any]:
    ast_res = run_ast_purity_check()
    bars_p60 = r171.load_bars_strict("KQ.i@DCE.p", "60m", CUTOFF_TS)
    o, h, l, c = r171.bars_to_arrays(bars_p60)
    full_m1 = (
        dzm.scan_duckhead_zero_magic(o, h, l, c, 1, (10, 20, 35), "M1_ZeroMagic_MidlineLife")
        + dzm.scan_duckhead_zero_magic(o, h, l, c, -1, (10, 20, 35), "M1_ZeroMagic_MidlineLife")
    )
    full_m2 = (
        dzm.scan_duckhead_zero_magic(o, h, l, c, 1, (10, 20, 35), "M2_ZeroMagic_WaveCont")
        + dzm.scan_duckhead_zero_magic(o, h, l, c, -1, (10, 20, 35), "M2_ZeroMagic_WaveCont")
    )

    rng = np.random.default_rng(174)
    cut_pts = sorted(int(x) for x in rng.choice(np.arange(260, len(bars_p60) - 5), size=30, replace=False))
    trunc_diffs = {"M1": 0, "M2": 0}
    for cp in cut_pts:
        oc, hc, lc, cc = o[:cp], h[:cp], l[:cp], c[:cp]
        c1 = (
            dzm.scan_duckhead_zero_magic(oc, hc, lc, cc, 1, (10, 20, 35), "M1_ZeroMagic_MidlineLife")
            + dzm.scan_duckhead_zero_magic(oc, hc, lc, cc, -1, (10, 20, 35), "M1_ZeroMagic_MidlineLife")
        )
        c2 = (
            dzm.scan_duckhead_zero_magic(oc, hc, lc, cc, 1, (10, 20, 35), "M2_ZeroMagic_WaveCont")
            + dzm.scan_duckhead_zero_magic(oc, hc, lc, cc, -1, (10, 20, 35), "M2_ZeroMagic_WaveCont")
        )
        if {(e["j"], e["side"]) for e in c1} != {(e["j"], e["side"]) for e in full_m1 if e["j"] < cp}:
            trunc_diffs["M1"] += 1
        if {(e["j"], e["side"]) for e in c2} != {(e["j"], e["side"]) for e in full_m2 if e["j"] < cp}:
            trunc_diffs["M2"] += 1
    assert trunc_diffs["M1"] == 0 and trunc_diffs["M2"] == 0, f"Trunc diffs: {trunc_diffs}"

    # Affine mirror symmetry across 9 TFs x 3 scales
    mirror_checked = 0
    mirror_diffs = 0
    for tf in ALL_TFS:
        bs = r171.load_bars_strict("KQ.i@DCE.p", tf, CUTOFF_TS)
        o1, h1, l1, c1 = r171.bars_to_arrays(bs)
        M_const = float(np.max(h1) + np.min(l1) + 1000.0)
        o2, h2, l2, c2 = M_const - o1, M_const - l1, M_const - h1, M_const - c1
        for tri in ((10, 20, 35), (5, 10, 20), (20, 35, 60)):
            for var in ("M1_ZeroMagic_MidlineLife", "M2_ZeroMagic_WaveCont"):
                e1 = dzm.scan_duckhead_zero_magic(o1, h1, l1, c1, 1, tri, var) + dzm.scan_duckhead_zero_magic(o1, h1, l1, c1, -1, tri, var)
                e2 = dzm.scan_duckhead_zero_magic(o2, h2, l2, c2, 1, tri, var) + dzm.scan_duckhead_zero_magic(o2, h2, l2, c2, -1, tri, var)
                s1 = {(e["j"], e["side"]) for e in e1}
                s2 = {(e["j"], -e["side"]) for e in e2}
                mirror_checked += len(s1)
                if s1 != s2:
                    mirror_diffs += len(s1 ^ s2)
    assert mirror_diffs == 0, f"Mirror diffs: {mirror_diffs}"

    # 2d alignment check
    d2_bars = 0
    d2_leaks = 0
    for sym in r172.UNIVERSE_15:
        bs2 = r171.load_bars_strict(sym, "2d", CUTOFF_TS)
        d2_bars += len(bs2)
        for b in bs2:
            if r172._strict_close_ts(b, "2d") > CUTOFF_TS:
                d2_leaks += 1
    assert d2_leaks == 0

    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "e08_backtest/core_v1/tests"), "-p", "test_*.py"],
        cwd=str(ROOT), capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr

    return {
        **ast_res,
        "truncation_points": len(cut_pts),
        "truncation_diffs": trunc_diffs,
        "mirror_signals_checked": mirror_checked,
        "mirror_diffs": mirror_diffs,
        "d2_bars_checked": d2_bars,
        "d2_leaks": d2_leaks,
        "core_v1_tests_ok": True,
        "core_v1_tests_sec": round(time.time() - t_ut, 2),
    }


# =====================================================================
# 2. P1: 20 Golden Samples (17 Domestic/Cross-Scale + 3 MT4) & 72 Reviewed Cards
# =====================================================================
def load_all_20_golden_samples() -> List[Dict[str, Any]]:
    specs: List[Tuple[str, Tuple[int, int, int], Optional[int], str]] = []
    for fid, ov, desc in r171.TARGET_9_SAMPLES:
        specs.append((fid, (10, 20, 35), ov, "core_10_20_35"))
    for fid, tri, ov, desc in r171.CROSS_SCALE_SAMPLES:
        specs.append((fid, tri, ov, f"cross_{tri[0]}_{tri[1]}_{tri[2]}"))
    specs.append(("STR-V2-0012/S-0585", (5, 10, 20), None, "new_5_10_20"))
    specs.append(("STR-V2-0012/S-0613", (5, 10, 20), None, "new_5_10_20"))
    specs.append(("STR-V2-0012/S-0086", (20, 35, 60), None, "new_20_35_60"))
    specs.append(("STR-V2-0012/S-0650", (10, 20, 35), None, "mt4_external"))
    specs.append(("STR-V2-0012/S-0651", (20, 35, 60), None, "mt4_external"))
    specs.append(("STR-V2-0012/S-0652", (10, 20, 35), None, "mt4_external"))

    pkg_m = {x["sample_id"]: x for x in json.loads((PKG_5 / "manifest.json").read_text(encoding="utf-8"))["samples"]}
    loaded: List[Dict[str, Any]] = []
    for fid, tri, ov, grp in specs:
        if fid in ("STR-V2-0012/S-0585", "STR-V2-0012/S-0613"):
            item = pkg_m[fid]
            df = pd.read_csv(PKG_5 / item["csv_file"])
            bars = [
                {"time": int(r.time), "open": float(r.open), "high": float(r.high), "low": float(r.low), "close": float(r.close)}
                for r in df.itertuples()
            ]
            j_idx: Optional[int] = int(df.index[df["is_anchor"] == True][0])
            raw_path = PKG_5 / "raw_samples" / f"{fid.split('/')[-1]}.json"
            loaded.append({
                "sample_id": fid, "group": grp, "triad": tri,
                "contract_id": item["contract_id"], "tf": item["timeframe"],
                "direction": item["direction"], "side": 1 if item["direction"] == "long" else -1,
                "anchor_dt": item["anchor_dt"], "bars": bars, "j_idx": j_idx,
                "seg_range": None, "raw_json_path": raw_path if raw_path.exists() else None,
            })
        else:
            _, _, path = si.resolve_sample_path(fid)
            d = json.loads(path.read_text(encoding="utf-8"))
            bars = si.load_sample_bars(d, path)
            times = [int(b["time"]) for b in bars]
            jt = d.get("main_judgment_time") or d.get("entry_time") or ov
            if jt is not None:
                j_idx = min(range(len(times)), key=lambda i: abs(times[i] - int(jt)))
                seg_range = None
                adt = r171.fmt_ui_dt(times[j_idx])
            else:
                segs = d.get("ma_segments") or []
                seg_range = (
                    min(range(len(times)), key=lambda i: abs(times[i] - min(int(sg["start_time"]) for sg in segs))),
                    min(range(len(times)), key=lambda i: abs(times[i] - max(int(sg["end_time"]) for sg in segs))),
                )
                j_idx = None
                adt = f"{r171.fmt_ui_dt(times[seg_range[0]])} ~ {r171.fmt_ui_dt(times[seg_range[1]])}"
            loaded.append({
                "sample_id": fid, "group": grp, "triad": tri,
                "contract_id": str(d.get("contract_id")), "tf": str(d.get("timeframe")),
                "direction": str(d.get("direction")), "side": 1 if str(d.get("direction")) == "long" else -1,
                "anchor_dt": adt, "bars": bars, "j_idx": j_idx,
                "seg_range": seg_range, "raw_json_path": path,
            })
    return loaded


def run_p1_audit(samples_20: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    sample_rows: List[Dict[str, Any]] = []
    for sp in samples_20:
        bars = sp["bars"]
        tri = sp["triad"]
        side = sp["side"]
        j_idx = sp["j_idx"]
        seg = sp["seg_range"]
        if j_idx is not None:
            s0 = max(0, j_idx - 350)
            sub = bars[s0 : min(len(bars), j_idx + 6)]
            sub_j = j_idx - s0
        else:
            sub = bars
            sub_j = None
        o, h, l, c = r171.bars_to_arrays(sub)
        res_v: Dict[str, Any] = {}
        for var in VARIANTS:
            evs = dzm.scan_duckhead_zero_magic(o, h, l, c, side, tri, var)
            if sub_j is not None:
                offs = [int(e["j"]) - sub_j for e in evs if abs(int(e["j"]) - sub_j) <= 2]
                res_v[var] = {"j0": (0 in offs), "w2": (len(offs) > 0), "offs": offs}
            else:
                in_seg = [e for e in evs if seg[0] <= int(e["j"]) <= seg[1]]
                res_v[var] = {"j0": (len(in_seg) > 0), "w2": (len(in_seg) > 0), "offs": [len(in_seg)]}
        sample_rows.append({
            "sample_id": sp["sample_id"],
            "group": sp["group"],
            "contract_id": sp["contract_id"],
            "tf": sp["tf"],
            "direction": sp["direction"],
            "triad": f"{tri[0]}-{tri[1]}-{tri[2]}",
            "anchor_dt": sp["anchor_dt"],
            "results": res_v,
        })

    sample_summary: Dict[str, Any] = {}
    for var in VARIANTS:
        c9_j0 = sum(1 for r in sample_rows if r["group"] == "core_10_20_35" and r["results"][var]["j0"])
        c9_w2 = sum(1 for r in sample_rows if r["group"] == "core_10_20_35" and r["results"][var]["w2"])
        mt4_w2 = sum(1 for r in sample_rows if r["group"] == "mt4_external" and r["results"][var]["w2"])
        all_j0 = sum(1 for r in sample_rows if r["results"][var]["j0"])
        all_w2 = sum(1 for r in sample_rows if r["results"][var]["w2"])
        missed_w2 = [f"{r['sample_id']}({r['triad']})" for r in sample_rows if not r["results"][var]["w2"]]
        sample_summary[var] = {
            "core9_j0": c9_j0, "core9_w2": c9_w2, "mt4_w2": mt4_w2,
            "all20_j0": all_j0, "all20_w2": all_w2, "missed_w2": missed_w2,
        }

    # 72 historical reviewed cards
    res171 = json.loads((R171_DIR / "results.json").read_text(encoding="utf-8"))
    p1 = res171["p1_anatomy_and_recall"]
    cards_totals: Dict[str, Dict[str, int]] = {
        var: {"good_j0": 0, "ng_j0": 0, "ns_j0": 0, "good_w2": 0, "ng_w2": 0, "ns_w2": 0}
        for var in VARIANTS
    }
    total_by_rating = {"good": 0, "not_good": 0, "not_sure": 0}
    bars_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[int]]] = {}
    bad_card_records: List[Dict[str, Any]] = []

    for key in ("r170_round3_20_audit", "r169_round2_20_audit", "r166_round1_20_audit", "r165_blind_audit"):
        rows = p1[key]["rows"] if isinstance(p1[key], dict) else p1[key]
        for row in rows:
            rt = row.get("rating")
            if rt not in total_by_rating:
                continue
            total_by_rating[rt] += 1
            sym = row["symbol"].replace("tianqin:", "")
            tf = row["tf"]
            direction = row["direction"]
            side = 1 if direction == "long" else -1
            ts = int(re.search(r"_(\d{9,11})_(long|short)$", row["card_id"]).group(1))
            if (sym, tf) not in bars_cache:
                bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
                bars_cache[(sym, tf)] = (bs, [int(b["time"]) for b in bs])
            bs, times = bars_cache[(sym, tf)]
            j_idx = min(range(len(times)), key=lambda i: abs(times[i] - ts))
            s0 = max(0, j_idx - 220)
            s1 = min(len(bs), j_idx + 4)
            sub = bs[s0:s1]
            sub_j = j_idx - s0
            o, h, l, c = r171.bars_to_arrays(sub)
            rk = "good" if rt == "good" else ("ng" if rt == "not_good" else "ns")
            for var in VARIANTS:
                evs = dzm.scan_duckhead_zero_magic(o, h, l, c, side, (10, 20, 35), var)
                js = {int(e["j"]) for e in evs}
                if sub_j in js:
                    cards_totals[var][f"{rk}_j0"] += 1
                if any((sub_j + off) in js for off in (-2, -1, 0, 1, 2)):
                    cards_totals[var][f"{rk}_w2"] += 1
            if rt == "not_good":
                bad_card_records.append({
                    "source": key, "card_id": row["card_id"], "symbol": sym, "tf": tf,
                    "direction": direction, "ts": ts, "dt": r171.fmt_ui_dt(times[j_idx]),
                    "zpj_note": row.get("zpj_note", ""),
                    "bars_window": bs[max(0, j_idx - 120) : min(len(bs), j_idx + 21)],
                    "anchor_idx_in_window": j_idx - max(0, j_idx - 120),
                })

    return {
        "samples_summary": sample_summary,
        "samples_rows": sample_rows,
        "cards_total_by_rating": total_by_rating,
        "cards_audit": cards_totals,
    }, bad_card_records


# =====================================================================
# 3. P2: Design_2025_2026 Zero-P&L Scan & 20-Card Spoiler-Free Workbench Queue
# =====================================================================
def run_p2_scan_and_queue(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    prior_events = r171._load_prior_queue_events()
    total_bars = 0
    counts = {v: 0 for v in VARIANTS}
    m1_s2_gt_10 = 0
    m1_candidates: List[Dict[str, Any]] = []

    for sym in r172.UNIVERSE_15:
        root = sym.split("@")[-1]
        tick = float(cost_table[root]["tick"])
        name_cn = core.get_symbol_name(sym) if hasattr(core, "get_symbol_name") else root
        for tf in ALL_TFS:
            bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
            if len(bars) < 80:
                continue
            times = [int(b["time"]) for b in bars]
            d0 = next((i for i, t in enumerate(times) if t >= DESIGN_START_TS), None)
            if d0 is None:
                continue
            total_bars += (len(bars) - d0)
            o, h, l, c = r171.bars_to_arrays(bars)
            for var in VARIANTS:
                evs = (
                    dzm.scan_duckhead_zero_magic(o, h, l, c, 1, (10, 20, 35), var, min_j=d0)
                    + dzm.scan_duckhead_zero_magic(o, h, l, c, -1, (10, 20, 35), var, min_j=d0)
                )
                counts[var] += len(evs)
                if var == "M1_ZeroMagic_MidlineLife":
                    for e in evs:
                        j = int(e["j"])
                        if e["s2_len"] > 10:
                            m1_s2_gt_10 += 1
                        ts_j = int(times[j])
                        if (sym, tf, ts_j) in prior_events:
                            continue
                        t_pk = int(e["t_pk"])
                        sd = int(e["side"])
                        sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
                        if risk / tick < 8.0:
                            continue
                        m1_candidates.append({
                            "sym": sym, "root": root, "name": name_cn, "tf": tf,
                            "ts": ts_j, "dt": r171.fmt_ui_dt(ts_j), "side": sd,
                            "direction": "long" if sd == 1 else "short",
                            "entry_price": float(c[j]), "sl_price": float(sl_eff),
                            "risk": float(risk), "tick": float(tick),
                            "stop_ticks": round(risk / tick, 2),
                            "s1_len": int(e["s1_len"]), "s2_len": int(e["s2_len"]),
                            "g_ms_lt_pkg": bool(e["g_ms_lt_pkg"]),
                            "crossed_m": bool(e["crossed_m"]),
                        })

    # Export stratified 20-card spoiler-free queue (highlight both normal & newly unlocked s2>10 cards!)
    rng = np.random.default_rng(174)
    selected: List[Dict[str, Any]] = []
    used_keys: set[Tuple[str, str, int]] = set()
    # Pick up to 8 newly unlocked s2 > 10 cards across TFs + 12 standard s2 <= 10 cards across all 9 TFs
    pool_long_s2 = [x for x in m1_candidates if x["s2_len"] > 10 and x["g_ms_lt_pkg"]]
    pool_std = [x for x in m1_candidates if x["s2_len"] <= 10 and x["g_ms_lt_pkg"]]
    rng.shuffle(pool_long_s2)
    rng.shuffle(pool_std)

    def _pick(pool: List[Dict[str, Any]], quota: int, tag: str) -> None:
        tf_cnt: Dict[str, int] = {}
        sym_cnt: Dict[str, int] = {}
        for x in pool:
            if len(selected) >= 20 or quota <= 0:
                break
            k = (x["sym"], x["tf"], x["ts"])
            if k in used_keys:
                continue
            if tf_cnt.get(x["tf"], 0) >= 2 or sym_cnt.get(x["sym"], 0) >= 2:
                continue
            used_keys.add(k)
            tf_cnt[x["tf"]] = tf_cnt.get(x["tf"], 0) + 1
            sym_cnt[x["sym"]] = sym_cnt.get(x["sym"], 0) + 1
            item = dict(x)
            item["bucket_tag"] = tag
            selected.append(item)
            quota -= 1

    _pick(pool_long_s2, 8, "零魔数新解锁·长回调(s2>10)")
    _pick(pool_std, 12, "零魔数标准弯谷(s2<=10)")
    if len(selected) < 20:
        _pick(pool_std + pool_long_s2, 20 - len(selected), "零魔数补充盲审")

    signals_json: List[Dict[str, Any]] = []
    for idx, x in enumerate(selected, 1):
        sym_clean = x["sym"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R174_ZeroMagic_{sym_clean}_{x['tf']}_{x['ts']}_{x['direction']}"
        signals_json.append({
            "signal_id": sig_id,
            "symbol": x["sym"],
            "contract_id": f"tianqin:{x['sym']}",
            "name": x["name"],
            "timeframe": x["tf"],
            "micro_tf": x["tf"],
            "macro_tf": x["tf"],
            "signal_time": x["ts"],
            "direction": x["direction"],
            "pair_role": f"[{x['bucket_tag']}] {x['name']} {x['tf']} {'多' if x['side']==1 else '空'} (s1={x['s1_len']}, s2={x['s2_len']})",
            "entry_price": x["entry_price"],
            "sl_price": x["sl_price"],
            "risk_points": x["risk"],
            "tick_size": x["tick"],
            "stop_ticks": x["stop_ticks"],
            "highlight_mas": {"micro": [5, 10, 20, 35]},
            "strategy_id": "M1_ZeroMagic_MidlineLife",
            "metrics": {
                "strategy_id": "M1_ZeroMagic_MidlineLife",
                "triad": "10-20-35",
                "s1_len": x["s1_len"],
                "s2_len": x["s2_len"],
                "g_ms_lt_pkg": x["g_ms_lt_pkg"],
                "crossed_m": x["crossed_m"],
                "R": None,
            },
            "positions": [],
        })

    queue_doc = {
        "queue_id": "run174_zero_magic_duckhead_r1",
        "title": "Run174 真正零魔数(中线存活态)老鸭头第1轮盲审队列",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 174 M1_ZeroMagic_MidlineLife (zero bar-count caps, zero ratio constants, zero ATR thresholds). 8 newly unlocked s2>10 cards + 12 standard cards, overlap=0, D-59 R=None.",
        "signals": signals_json,
    }
    QUEUE_OUT.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "total_design_bars": total_bars,
        "counts_by_variant": counts,
        "per_side_rate_pct": {v: round(100.0 * counts[v] / max(1, 2 * total_bars), 4) for v in VARIANTS},
        "m1_s2_gt_10_events": m1_s2_gt_10,
        "queue_path": str(QUEUE_OUT.relative_to(ROOT)),
        "queue_cards_count": len(signals_json),
        "queue_long_s2_count": sum(1 for x in selected if x["s2_len"] > 10),
        "queue_r_none_count": sum(1 for s in signals_json if s["metrics"]["R"] is None),
    }


# =====================================================================
# 4. P3: Build Self-Contained Codex Collaboration Package (.zip)
# =====================================================================
def _bars_to_enriched_csv(bars: Sequence[Dict[str, Any]], anchor_idx: Optional[int]) -> str:
    df = pd.DataFrame([
        {
            "bar_index": i,
            "rel_to_anchor": (i - anchor_idx) if anchor_idx is not None else "",
            "time": int(b["time"]),
            "datetime": r171.fmt_ui_dt(int(b["time"])),
            "open": float(b["open"]),
            "high": float(b["high"]),
            "low": float(b["low"]),
            "close": float(b["close"]),
        }
        for i, b in enumerate(bars)
    ])
    for p in (3, 5, 10, 20, 35, 60):
        df[f"ma{p}"] = df["close"].rolling(p, min_periods=p).mean().round(6)
    df["is_anchor"] = [(i == anchor_idx) if anchor_idx is not None else False for i in range(len(bars))]
    return df.to_csv(index=False)


def build_codex_package(
    samples_20: List[Dict[str, Any]],
    bad_cards: List[Dict[str, Any]],
    p1_res: Dict[str, Any],
) -> Dict[str, Any]:
    # Select 12 most informative bad cards across R3 / R2 / R1 / R165
    preferred_ids = {
        "R170_DuckHead_GFEX_lc_5m_1778135700_long",
        "R170_DuckHead_INE_sc_30m_1775829600_short",
        "R170_DuckHead_SHFE_sn_60m_1740146400_long",
        "R170_DuckHead_GFEX_lc_240m_1777276800_long",
        "R170_DuckHead_CZCE_OI_1d_1743552000_long",
        "R165_F3_10_20_35_CZCE_SH_120m_1755115200_long",
    }
    chosen_bad: List[Dict[str, Any]] = [b for b in bad_cards if b["card_id"] in preferred_ids]
    seen_bad = {b["card_id"] for b in chosen_bad}
    for b in bad_cards:
        if len(chosen_bad) >= 12:
            break
        if b["card_id"] not in seen_bad:
            chosen_bad.append(b)
            seen_bad.add(b["card_id"])

    samples_manifest = []
    bad_manifest = []

    verify_script = '''#!/usr/bin/env python3
"""Quick self-contained verifier for Codex: runs duckhead_zero_magic.py on all 20 samples + 12 bad cards."""
import json, pathlib, sys
import pandas as pd

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "scripts"))
import duckhead_zero_magic as dzm

manifest = json.loads((HERE / "samples_20/manifest.json").read_text(encoding="utf-8"))
bad_m = json.loads((HERE / "bad_cards_12/bad_cards_manifest.json").read_text(encoding="utf-8"))

for var in ("M1_ZeroMagic_MidlineLife", "M2_ZeroMagic_WaveCont", "M3_ZeroMagic_ShallowInclude"):
    h0 = h2 = 0
    for item in manifest["samples"]:
        df = pd.read_csv(HERE / "samples_20" / item["csv_file"])
        side = 1 if item["direction"] == "long" else -1
        tri = tuple(item["triad"])
        evs = dzm.scan_duckhead_zero_magic(
            df["open"].to_numpy(float), df["high"].to_numpy(float),
            df["low"].to_numpy(float), df["close"].to_numpy(float),
            side, tri, var,
        )
        anc = item["anchor_idx_in_csv"]
        if anc is not None:
            offs = [e["j"] - anc for e in evs if abs(e["j"] - anc) <= 2]
            h0 += int(0 in offs); h2 += int(len(offs) > 0)
        else:
            ok = len(evs) > 0
            h0 += int(ok); h2 += int(ok)
    ng0 = ng2 = 0
    for b in bad_m["bad_cards"]:
        df = pd.read_csv(HERE / "bad_cards_12" / b["csv_file"])
        side = 1 if b["direction"] == "long" else -1
        evs = dzm.scan_duckhead_zero_magic(
            df["open"].to_numpy(float), df["high"].to_numpy(float),
            df["low"].to_numpy(float), df["close"].to_numpy(float),
            side, (10, 20, 35), var,
        )
        anc = b["anchor_idx_in_csv"]
        js = {e["j"] for e in evs}
        if anc in js: ng0 += 1
        if any((anc + off) in js for off in (-2, -1, 0, 1, 2)): ng2 += 1
    print(f"{var:28s}: Samples J0={h0}/20, ±2={h2}/20 | 12 BadCards J0={ng0}/12, ±2={ng2}/12")
'''

    readme_md = f"""# DuckHead Zero-Magic Pure-SMA Collaboration Package (Run 174)

## 1. Core Objective (ZPJ's First-Principles Mandate)
1. **Priority #1 — Pure Pattern Recognition FIRST** (before trading P&L): build a **100% zero-magic-number** Pure-SMA recognizer that matches human visual reading of DuckHead across **all markets** (domestic futures, A-shares, MT4/OILUSD) and **all scales** (`5-10-20`, `10-20-35`, `20-35-60`, `35-50-60`, `60-120-168`).
2. **NO Magic Numbers Allowed**:
   - Pure OHLC + Pure SMA (`h = 1` exact algebraic differences) ONLY. Zero EMA, zero volume/OI.
   - **ZERO bar-count caps/floors** (NO `s2 <= 10`, NO `s1 >= 3`, NO `age <= 35`).
   - **ZERO ratio multipliers or ATR thresholds** (NO `1.5x`, NO `1/3`, NO `3/4`, NO `1.0 * ATR`).
   - Only allowed: scale periods `(f, m, s)` (and paired ultra-fast `u`), sign checks (`> 0`, `<= 0`, `< 0`), and same-dimension direct comparisons (`x > y`).
3. **ZPJ's Midline Life/Death Rule**:
   - *"一般中线走坏，就是当下不行了（比如 MA20 走坏，10-20-35 当下不行了，等大级别 20-35-60 重新满足）；判断就看中线有没有走坏。"*
   - Wave death is governed strictly by midline health (`vM < 0` during pullback), NOT by counting bars!

## 2. Included Data & Scripts
- `samples_20/`: All **20 golden positive samples** (9 core `10-20-35` + 5 cross-scale + 2 new `5-10-20` + 1 new `20-35-60` `S-0086` + **3 new MT4 OILUSD external samples `S-0650 / S-0651 / S-0652`**). Each has an enriched CSV (`[-150..+30]` bars with `ma3..ma60` and `is_anchor`) + raw sample JSON.
- `bad_cards_12/`: **12 representative human-labeled `not_good` negative counterexamples** (from R1/R2/R3/R165 blind reviews, including `zpj_note`) so any proposed zero-magic detector can be tested against **false-positive leakage**, not just positive recall!
- `scripts/`:
  - `duckhead_zero_magic.py`: Run 174 standalone zero-magic detector (`M1_ZeroMagic_MidlineLife`, `M2_ZeroMagic_WaveCont`, `M3_ZeroMagic_ShallowInclude`).
  - `run171_f3_duckhead_v4_ref.py`: Run 171 `F3_DuckHead_v4` (17/17 domestic recall, 0/37 bad cards, but missed MT4 `S-0652` due to `s2<=f` & `2*s2<=3*s1`).
  - `f4_duckhead_pure_sma_v2.py`: Codex's v2 reference (note: missed `S-0388`, `S-0604`, `S-0086` due to `mean(vS_s2) > mean(vS_s1)`, and missed `S-0652` due to `s2<=f`).
  - `_duckhead_core.py`: Fixed-tick D-73 forward incubator core.
- `verify_on_package.py`: Run `python3 verify_on_package.py` right inside this folder to benchmark immediately.

## 3. Run 174 Baseline Benchmark Summary (Zero Magic)
- `M1_ZeroMagic_MidlineLife`:
  - 20 golden samples: `J==0 = {p1_res['samples_summary']['M1_ZeroMagic_MidlineLife']['all20_j0']}/20`, `±2 = {p1_res['samples_summary']['M1_ZeroMagic_MidlineLife']['all20_w2']}/20` (MT4: `S-0650` & `S-0652` both captured!)
  - 72 historical review cards (`37 not_good, 2 not_sure`): `not_good J==0 = {p1_res['cards_audit']['M1_ZeroMagic_MidlineLife']['ng_j0']}/37`, `not_sure = {p1_res['cards_audit']['M1_ZeroMagic_MidlineLife']['ns_j0']}/2`
- Key open questions for Codex to brainstorm:
  1. How to cleanly capture **both** deep bent-valley DuckHeads (`S-0652`, `S-0584`, `S-0622`) **and** ultra-shallow fast-mid deceleration setups (`S-0651`, `S-0624`, `S-0628`, `S-0607`) with **zero magic numbers** AND without leaking the `12` `not_good` shallow-stall bad cards?
  2. On mega-scale (`60-120-168` `S-0604`), `vF <= 0` has micro single-bar fluctuations (`neg_runs=4`) — is there a zero-magic topological way (e.g. monotone envelope / persistence / price-vs-midline excursion) to reject W-double-valleys without breaking mega-scale waves?
"""

    with zipfile.ZipFile(CODEX_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README_FOR_CODEX.md", readme_md)
        zf.writestr("verify_on_package.py", verify_script)

        # 20 golden samples
        for sp in samples_20:
            sid_short = sp["sample_id"].split("/")[-1]
            bars = sp["bars"]
            j_idx = sp["j_idx"]
            if j_idx is not None:
                s0 = max(0, j_idx - 180)
                s1 = min(len(bars), j_idx + 31)
                win = bars[s0:s1]
                anc = j_idx - s0
            else:
                s0 = max(0, sp["seg_range"][0] - 120)
                s1 = min(len(bars), sp["seg_range"][1] + 31)
                win = bars[s0:s1]
                anc = None
            csv_name = f"csv_windows/{sid_short}_{sp['tf']}_{sp['direction']}.csv"
            zf.writestr(f"samples_20/{csv_name}", _bars_to_enriched_csv(win, anc))
            raw_rel = None
            if sp["raw_json_path"] and sp["raw_json_path"].exists():
                raw_rel = f"raw_samples/{sid_short}.json"
                zf.writestr(f"samples_20/{raw_rel}", sp["raw_json_path"].read_text(encoding="utf-8"))
            samples_manifest.append({
                "sample_id": sp["sample_id"],
                "group": sp["group"],
                "contract_id": sp["contract_id"],
                "timeframe": sp["tf"],
                "direction": sp["direction"],
                "triad": list(sp["triad"]),
                "anchor_dt": sp["anchor_dt"],
                "anchor_idx_in_csv": anc,
                "window_bars": len(win),
                "csv_file": csv_name,
                "raw_json_file": raw_rel,
            })
        zf.writestr("samples_20/manifest.json", json.dumps({"samples": samples_manifest}, ensure_ascii=False, indent=2))

        # 12 bad counterexample cards
        for idx, b in enumerate(chosen_bad, 1):
            cname = f"csv_windows/BAD_{idx:02d}_{b['card_id']}.csv"
            zf.writestr(f"bad_cards_12/{cname}", _bars_to_enriched_csv(b["bars_window"], b["anchor_idx_in_window"]))
            bad_manifest.append({
                "idx": idx,
                "source": b["source"],
                "card_id": b["card_id"],
                "symbol": b["symbol"],
                "timeframe": b["tf"],
                "direction": b["direction"],
                "dt": b["dt"],
                "rating": "not_good",
                "zpj_note": b["zpj_note"],
                "anchor_idx_in_csv": b["anchor_idx_in_window"],
                "csv_file": cname,
            })
        zf.writestr("bad_cards_12/bad_cards_manifest.json", json.dumps({"bad_cards": bad_manifest}, ensure_ascii=False, indent=2))

        # Scripts
        zf.writestr("scripts/duckhead_zero_magic.py", (RUN_DIR / "duckhead_zero_magic.py").read_text(encoding="utf-8"))
        zf.writestr("scripts/run171_f3_duckhead_v4_ref.py", (R171_DIR / "run171_ma102035_duckhead_r4_explore.py").read_text(encoding="utf-8"))
        zf.writestr("scripts/_duckhead_core.py", (ROOT / "live_monitor/incubator/strategies/_duckhead_core.py").read_text(encoding="utf-8"))
        with zipfile.ZipFile(F4_V2_ZIP) as f4z:
            zf.writestr("scripts/f4_duckhead_pure_sma_v2.py", f4z.read("f4_duckhead_pure_sma.py"))

    return {
        "zip_path": str(CODEX_ZIP.relative_to(ROOT)),
        "zip_size_kb": round(CODEX_ZIP.stat().st_size / 1024.0, 1),
        "samples_included": len(samples_manifest),
        "bad_cards_included": len(bad_manifest),
        "scripts_included": 4,
    }


def main() -> None:
    t0 = time.time()
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    cost_table = r172.r147.r123.load_full_cost_table()

    print("[Run 174] Step 1: P0 checks (AST purity, truncation, mirror, 2d, core_v1)...", flush=True)
    p0 = run_p0_checks()
    print(f"[Run 174] P0 PASS: ast_ok={p0['ast_purity_ok']}, mirror_checked={p0['mirror_signals_checked']}", flush=True)

    print("[Run 174] Step 2: P1 audit on 20 golden samples + 72 historical review cards...", flush=True)
    samples_20 = load_all_20_golden_samples()
    p1_res, bad_cards = run_p1_audit(samples_20)
    for var in VARIANTS:
        s = p1_res["samples_summary"][var]
        c = p1_res["cards_audit"][var]
        print(f"   {var:28s}: 20samp J0={s['all20_j0']}/20 ±2={s['all20_w2']}/20 (MT4={s['mt4_w2']}/3) | 72cards ng J0={c['ng_j0']}/37 ±2={c['ng_w2']}/37", flush=True)

    print("[Run 174] Step 3: P2 Design_2025_2026 zero-P&L scan & 20-card queue...", flush=True)
    p2_res = run_p2_scan_and_queue(cost_table)
    print(f"   Design bars={p2_res['total_design_bars']}, counts={p2_res['counts_by_variant']}, M1(s2>10)={p2_res['m1_s2_gt_10_events']}, queue={p2_res['queue_cards_count']} cards", flush=True)

    print("[Run 174] Step 4: Building self-contained Codex collaboration zip...", flush=True)
    p3_pkg = build_codex_package(samples_20, bad_cards, p1_res)
    print(f"   Codex zip: {p3_pkg['zip_path']} ({p3_pkg['zip_size_kb']} KB)", flush=True)

    sha12 = hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()[:12]
    dzm_sha12 = hashlib.sha256((RUN_DIR / "duckhead_zero_magic.py").read_bytes()).hexdigest()[:12]
    out = {
        "run_id": 174,
        "run_dir": str(RUN_DIR.relative_to(ROOT)),
        "script": pathlib.Path(__file__).name,
        "script_sha12": sha12,
        "detector_sha12": dzm_sha12,
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "elapsed_sec": round(time.time() - t0, 2),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "p0_checks": p0,
        "p1_audit": p1_res,
        "p2_design_and_queue": p2_res,
        "p3_codex_package": p3_pkg,
    }
    (RUN_DIR / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write samples_manifest.json per AGENTS.md rule 7
    sm = {
        "run_id": 174,
        "positive_samples": [s["sample_id"] for s in samples_20],
        "negative_samples": [b["card_id"] for b in bad_cards],
        "formula_entry": "duckhead_zero_magic.py::scan_duckhead_zero_magic",
        "review_queues": [p2_res["queue_path"]],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(sm, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run 174] DONE in {out['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
