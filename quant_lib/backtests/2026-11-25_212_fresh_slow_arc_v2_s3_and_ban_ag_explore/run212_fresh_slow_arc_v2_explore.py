#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 212 (Explore · Decoupled Regime Gate v2 · D-72 / D-75 / D-77):
  Test `quant_lib/regimes/fresh_slow_arc_first_wave/v2.py` (慢线圆弧首浪 + 慢线同向 S3 中继 + 逆慢线/S2未完门控)
  on frozen `Run 196 V2` (`ab137549843c`) across domestic `Design_2025_2026 ONLY`
  (`15 x 9`, `Val_Look=0`, `MT4_Look=0`, 8-core `fork` parallel per SOP Section VI),
  plus 5-sample STR-V2-0012 window check & 16-card ZPJ f3-blocked review audit.
"""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
import math
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 212
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402
from quant_lib.regimes.fresh_slow_arc_first_wave import v2 as fsa2  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_TFS: Tuple[str, ...] = tuple(r189.FOCUS_TFS)
MACRO_TFS: Tuple[str, ...] = tuple(tf for tf in ALL_TFS if tf not in r189.FOCUS_TFS)
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)

POLICIES: Tuple[str, ...] = fsa2.V2_POLICIES
FSA2_PATH = PROJECT_ROOT / "quant_lib/regimes/fresh_slow_arc_first_wave/v2.py"
SAMPLES_POOL_PATH = PROJECT_ROOT / "quant_lib/regimes/fresh_slow_arc_first_wave/samples_pool.json"
REVIEW_QUEUE_PATH = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/research_queues/f3_blocked_20_intraday_review.json"

TRACK_SPECS: Tuple[Tuple[str, str, str, Tuple[Tuple[str, str, str], ...]], ...] = (
    ("t1_5", "5_10_20", "track1_b4", (("StepBE_No48", "StepBE_No48", "Base"), ("StepBE_No48_E3", "StepBE_No48", "E3_PeakRejectTight"))),
    ("t2_10", "10_20_35", "track2_b5", (("Wait3R_No48", "Wait3R_No48", "Base"),)),
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _ts_utc(s: str) -> int:
    fmt = "%Y-%m-%d %H:%M" if " " in s else "%Y-%m-%d"
    return int(dt.datetime.strptime(s, fmt).replace(tzinfo=dt.timezone.utc).timestamp())


def run_p0_checks() -> Dict[str, Any]:
    v2_sha12 = _sha12(Path(eng2.__file__))
    stex_sha12 = _sha12(Path(stex.__file__))
    assert v2_sha12 == "ab137549843c", f"Frozen V2 sha12 changed: {v2_sha12}"
    assert stex_sha12 == "76aefdd6065b", f"Frozen stex sha12 changed: {stex_sha12}"

    tree = ast.parse(FSA2_PATH.read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    nums = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))}
    assert "max_gap" not in names and 86400 not in nums

    mask_groups = (
        "slow_s3_by_scale",
        "opp_ban_by_scale",
        "s2_stall_by_scale",
        "active_union_by_scale",
        "active_cycle_by_scale",
    )

    trunc_cuts = 0
    trunc_diffs = 0
    mirror_checks = 0
    mirror_diffs = 0

    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@INE.sc", "15m"), ("KQ.i@GFEX.lc", "240m"), ("KQ.i@DCE.jm", "15m")):
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        tail_n = min(1400, len(c))
        o0, h0, l0, c0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        if k_ref <= float(np.max(h0)) + 50.0:
            k_ref = float(np.max(h0)) + 100.0
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        ctx_o = fsa2.precompute_fresh_arc_v2_context(o0, h0, l0, c0)
        ctx_m = fsa2.precompute_fresh_arc_v2_context(om, hm, lm, cm)
        for mg in mask_groups:
            for sk in ("5_10_20", "10_20_35"):
                for sd in (1, -1):
                    mirror_checks += 1
                    if not np.array_equal(ctx_o[mg][sk][sd], ctx_m[mg][sk][-sd]):
                        mirror_diffs += 1

        if sym in ("KQ.i@DCE.p", "KQ.i@INE.sc"):
            for off in range(1, 7):
                k_end = tail_n - off * 5
                trunc_cuts += 1
                ctx_sub = fsa2.precompute_fresh_arc_v2_context(o0[:k_end], h0[:k_end], l0[:k_end], c0[:k_end])
                for mg in mask_groups:
                    for sk in ("5_10_20", "10_20_35"):
                        for sd in (1, -1):
                            if not np.array_equal(ctx_o[mg][sk][sd][:k_end], ctx_sub[mg][sk][sd]):
                                trunc_diffs += 1

    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"
    assert trunc_diffs == 0, f"Trunc diffs={trunc_diffs}"

    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ut_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and ut_ran >= 17

    return {
        "p0_all_pass": True,
        "v2_sha12": v2_sha12,
        "stex_sha12": stex_sha12,
        "fsa2_sha12": _sha12(FSA2_PATH),
        "truncation_cuts": int(trunc_cuts),
        "truncation_diffs": int(trunc_diffs),
        "mirror_checks": int(mirror_checks),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": True, "tests_ran": int(ut_ran), "elapsed_sec": round(time.time() - t_ut, 2)},
    }


def inspect_zpj_5_samples() -> List[Dict[str, Any]]:
    specs = [
        ("STR_V2_0012/S-0733 (fresh)", "tianqin:KQ.i@INE.sc", "KQ.i@INE.sc", "15m", -1, "2026-11-04 21:15", "2026-11-05 00:00", "5_10_20"),
        ("STR_V2_0012/S-0005", "tianqin:KQ.i@GFEX.lc", "KQ.i@GFEX.lc", "240m", 1, "2025-09-22 12:00", "2025-10-22 08:00", "5_10_20"),
        ("STR_V2_0012/S-0607", "tianqin:KQ.i@DCE.jm", "KQ.i@DCE.jm", "15m", 1, "2026-11-18 14:15", "2026-11-19 21:15", "5_10_20"),
        ("STR_V2_0012/S-0479", "mt4:OILUSD", "OILUSD", "240m", -1, "2026-10-26 04:00", "2026-11-04 08:00", "10_20_35"),
        ("STR_V2_0012/S-0027", "tianqin:KQ.i@DCE.p", "KQ.i@DCE.p", "2d", 1, "2025-12-12", "2026-03-18", "10_20_35"),
    ]
    out: List[Dict[str, Any]] = []
    for label, cid, sym, tf, sd, w_start, w_end, sk in specs:
        raw = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=8000, contract_id=cid, copy_result=False).get("bars") or []
        bars = normalize_completed_bars(raw, max_bars=8000)
        ts_lo, ts_hi = _ts_utc(w_start), _ts_utc(w_end)
        o, h, l, c = r171.bars_to_arrays(bars)
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        ctx = fsa2.precompute_fresh_arc_v2_context(o, h, l, c)
        idxs = [i for i, tv in enumerate(times) if ts_lo <= tv <= ts_hi]
        act_m = ctx["active_union_by_scale"][sk][sd]
        ban_m = ctx["opp_ban_by_scale"][sk][sd]
        out.append({
            "label": label,
            "bars_in_win": int(len(idxs)),
            "active_bars": int(sum(1 for i in idxs if bool(act_m[i]))),
            "opp_ban_bars": int(sum(1 for i in idxs if bool(ban_m[i]))),
        })
    return out


def inspect_zpj_16_review_cards(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    rq = json.loads(REVIEW_QUEUE_PATH.read_text(encoding="utf-8"))
    pool = json.loads(SAMPLES_POOL_PATH.read_text(encoding="utf-8"))
    rescue_ids = {s["sample_id"] for s in pool.get("missed_or_blocked_samples", []) if str(s["sample_id"]).startswith("F3Block_")}
    hard_neg_ids = {s["sample_id"] for s in pool.get("hard_negative_samples", []) if str(s["sample_id"]).startswith("F3Block_")}
    big_win_ids = {
        "F3Block_KQ_i_DCE_lh_15m_1790172000_short",
        "F3Block_KQ_i_SHFE_ru_30m_1787137200_long",
        "F3Block_KQ_i_SHFE_ru_15m_1793918700_short",
    }
    annotated_ids = rescue_ids | hard_neg_ids

    bars_memo: Dict[Tuple[str, str], Dict[str, Any]] = {}
    cards_out: List[Dict[str, Any]] = []

    for sig in rq["signals"]:
        cid_s = str(sig["signal_id"])
        if cid_s not in annotated_ids:
            continue
        sym = str(sig["symbol"])
        tf = str(sig["micro_tf"])
        sig_t = int(sig["signal_time"])
        sd = 1 if sig["direction"] == "long" else -1
        net_2t = float((sig.get("metrics") or {}).get("net_2t_r") or 0.0)

        if (sym, tf) not in bars_memo:
            raw = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=3000, contract_id=f"tianqin:{sym}", copy_result=False).get("bars") or []
            bars = normalize_completed_bars(raw, max_bars=3000)
            tick = float(cost_table[sym.split("@", 1)[1]]["tick"])
            o, h, l, c = r171.bars_to_arrays(bars)
            times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            v2_ctx = fsa2.precompute_fresh_arc_v2_context(o, h, l, c)
            ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
            sc = eng2.scan_series_dual_track(ctx_v2, scale_key="5_10_20", min_j=0)["track1_b4"]
            evs: List[Dict[str, Any]] = []
            for e in sc:
                j = int(e["j"])
                esd = int(e["side"])
                t_pk = int(e["t_pk"])
                if not (0 <= t_pk <= j < len(bars)):
                    continue
                _, risk = r172.compute_unified_stop(h, l, c, t_pk, j, esd, tick)
                if float(risk / tick) < U_GATE2_TICKS:
                    continue
                evs.append({"j": j, "side": esd})
            evs.sort(key=lambda x: (x["j"], x["side"]))
            pol_sets: Dict[str, set[Tuple[int, int]]] = {}
            for pol in POLICIES:
                km = fsa2.filter_signals_by_v2_policy(evs, v2_ctx, "5_10_20", pol)
                pol_sets[pol] = {(evs[i]["j"], evs[i]["side"]) for i, k in enumerate(km) if k}
            t_to_idx = {int(b["time"]): i for i, b in enumerate(bars)}
            bars_memo[(sym, tf)] = {"v2_ctx": v2_ctx, "pol_sets": pol_sets, "t_to_idx": t_to_idx}

        info = bars_memo[(sym, tf)]
        j = info["t_to_idx"][sig_t]
        v2_ctx = info["v2_ctx"]
        keeps = {pol: ((j, sd) in info["pol_sets"][pol]) for pol in POLICIES}
        role_grp = "big_win" if cid_s in big_win_ids else ("rescue_other" if cid_s in rescue_ids else "hard_neg")
        cards_out.append({
            "signal_id": cid_s,
            "symbol": sym,
            "tf": tf,
            "direction": sig["direction"],
            "net_2t_r": round(net_2t, 2),
            "role": role_grp,
            "fresh_arc": bool(v2_ctx["v1_ctx"]["fresh_by_scale"]["5_10_20"][sd][j]),
            "slow_s3": bool(v2_ctx["slow_s3_by_scale"]["5_10_20"][sd][j]),
            "opp_ban": bool(v2_ctx["opp_ban_by_scale"]["5_10_20"][sd][j]),
            "s2_stall": bool(v2_ctx["s2_stall_by_scale"]["5_10_20"][sd][j]),
            "keeps": keeps,
        })

    summary: Dict[str, Any] = {}
    big_wins = [c for c in cards_out if c["role"] == "big_win"]
    rescues = [c for c in cards_out if c["role"] in ("big_win", "rescue_other")]
    hard_negs = [c for c in cards_out if c["role"] == "hard_neg"]
    for pol in POLICIES:
        bw_k = [c for c in big_wins if c["keeps"][pol]]
        rc_k = [c for c in rescues if c["keeps"][pol]]
        hn_blk = [c for c in hard_negs if not c["keeps"][pol]]
        summary[pol] = {
            "big3_rescued_n": len(bw_k),
            "big3_rescued_r": round(sum(c["net_2t_r"] for c in bw_k), 2),
            "rescue6_kept_n": len(rc_k),
            "hard_neg10_blocked_n": len(hn_blk),
            "hard_neg10_avoided_r": round(-sum(c["net_2t_r"] for c in hn_blk), 2),
        }
    return {"cards": cards_out, "summary": summary}


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    out_streams: Dict[str, List[Dict[str, Any]]] = {k: [] for k, _, _, _ in TRACK_SPECS}
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 70:
        return {"sym": sym, "tf": tf, "streams": out_streams}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "streams": out_streams}

    n = len(bars)
    o, h, l, c = r171.bars_to_arrays(bars)
    dummy_false = np.zeros(n, dtype=bool)
    fsa2_ctx = fsa2.precompute_fresh_arc_v2_context(o, h, l, c)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)

    for key_lbl, sk, tk_raw, exit_specs in TRACK_SPECS:
        f_p, m_p, _ = eng2.SCALES[sk]
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=max(0, int(d0) - 60))[tk_raw]
        evs = [e for e in sc if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1]
        evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
        if not evs:
            continue
        ectx_sd = {
            sd: stex.precompute_exit_context(
                o, h, l, c, sd, tick=tick, f=f_p, m=m_p, cr_mask=dummy_false, dk_mask=dummy_false
            )
            for sd in (1, -1)
        }
        built: List[Dict[str, Any]] = []
        for e in evs:
            j = int(e["j"])
            sd = int(e["side"])
            t0_i, t_pk = int(e["t0"]), int(e["t_pk"])
            sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            if float(risk / tick) < U_GATE2_TICKS:
                continue
            s1_pk = float(np.max(h[t0_i : t_pk + 1])) if sd == 1 else float(np.min(l[t0_i : t_pk + 1]))
            ex_map: Dict[str, Dict[str, Any]] = {}
            for ek, bm, ep in exit_specs:
                raw = stex.simulate_traj_river_exit_causal(
                    ectx_sd[sd], j, n - 1, sd, sl_eff, risk, s1_pk, cost_info, times_c,
                    tf=tf, scale_f=f_p, base_exit_mode=bm, policy=ep,
                )
                ex_map[ek] = {
                    "exit_close_ts": int(raw["exit_close_ts"]),
                    "breakeven_close_ts": raw["breakeven_close_ts"],
                    "net_1t_r": float(raw["net_1t_r"]),
                    "net_2t_r": float(raw["net_2t_r"]),
                }
            built.append({
                "sym": sym,
                "tf": tf,
                "j": j,
                "side": sd,
                "entry_close_ts": int(times_c[j]),
                "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                "exits": ex_map,
            })

        keeps = {pol: fsa2.filter_signals_by_v2_policy(built, fsa2_ctx, sk, pol) for pol in POLICIES}
        for idx_r, r in enumerate(built):
            r["keep"] = {pol: bool(keeps[pol][idx_r]) for pol in POLICIES}
        out_streams[key_lbl] = built

    return {"sym": sym, "tf": tf, "streams": out_streams}


def _eval_stream(recs: Sequence[Dict[str, Any]], ek: str, tfs: Tuple[str, ...]) -> Dict[str, Any]:
    tf_set = set(tfs)
    sub = [r for r in recs if r["tf"] in tf_set]
    base_ind = r189._filter_indep_tf_union(sub, ek, tfs)
    base_ind_vals = [float(r["exits"][ek]["net_2t_r"]) for r in base_ind]
    pos_base = sorted([v for v in base_ind_vals if v > 0.0], reverse=True)
    top5_k = max(1, int(math.ceil(0.05 * len(base_ind_vals)))) if base_ind_vals else 0
    base_top5 = sum(pos_base[:top5_k]) if pos_base else 0.0

    def _mdd(ordered: Sequence[Dict[str, Any]]) -> float:
        cum = pk = mdd = 0.0
        for r in ordered:
            cum += float(r["exits"][ek]["net_2t_r"])
            if cum > pk:
                pk = cum
            if pk - cum > mdd:
                mdd = pk - cum
        return mdd

    out: Dict[str, Any] = {}
    for pol in POLICIES:
        kept_raw = [r for r in sub if r["keep"][pol]]
        ind_kept = sorted(
            r189._filter_indep_tf_union(kept_raw, ek, tfs),
            key=lambda r: (int(r["exits"][ek]["exit_close_ts"]), int(r["entry_close_ts"])),
        )
        kv = [float(r["exits"][ek]["net_2t_r"]) for r in ind_kept]
        k_wins = sum(1 for v in kv if v > 0.0)
        k_pos = sorted([v for v in kv if v > 0.0], reverse=True)
        k_top5 = sum(k_pos[:top5_k]) if k_pos else 0.0

        kept_ids = {(r["sym"], r["tf"], int(r["entry_close_ts"]), int(r["side"])) for r in kept_raw}
        blk_1to1 = [
            r for r in base_ind
            if (r["sym"], r["tf"], int(r["entry_close_ts"]), int(r["side"])) not in kept_ids
        ]
        bv = [float(r["exits"][ek]["net_2t_r"]) for r in blk_1to1]
        drop_w1 = (sum(bv) - min(bv)) if bv else 0.0
        b_h1 = sum(float(r["exits"][ek]["net_2t_r"]) for r in blk_1to1 if r["year_bucket"] == "H1_2025")
        b_h2 = sum(float(r["exits"][ek]["net_2t_r"]) for r in blk_1to1 if r["year_bucket"] == "H2_2026")

        sk_kept = sorted(
            r189._k1_filter_shared_cross_tf(kept_raw, ek),
            key=lambda r: (int(r["exits"][ek]["exit_close_ts"]), int(r["entry_close_ts"])),
        )
        sv = [float(r["exits"][ek]["net_2t_r"]) for r in sk_kept]

        out[pol] = {
            "ind_n": int(len(kv)),
            "ind_wr_pct": round(100.0 * k_wins / max(len(kv), 1), 1),
            "ind_sum_2t_r": round(sum(kv), 2),
            "ind_avg_2t_r": round(sum(kv) / max(len(kv), 1), 4),
            "ind_mdd_2t_r": round(_mdd(ind_kept), 2),
            "blk_n": int(len(bv)),
            "blk_pct": round(100.0 * len(bv) / max(len(base_ind), 1), 1),
            "blk_sum_2t_r": round(sum(bv), 2),
            "blk_drop_worst1_2t_r": round(drop_w1, 2),
            "blk_h1_2t_r": round(b_h1, 2),
            "blk_h2_2t_r": round(b_h2, 2),
            "top5_kept_pct": round(100.0 * k_top5 / base_top5, 1) if base_top5 > 0.0 else 100.0,
            "sk_n": int(len(sv)),
            "sk_sum_2t_r": round(sum(sv), 2),
            "sk_mdd_2t_r": round(_mdd(sk_kept), 2),
        }
    return out


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines = [
        f"# Run {RUN_ID}：慢线圆弧 + 慢线同向 S3 中继 + 逆慢线/S2未完门控（`v2` `Design_2025_2026` 消融）",
        "",
        f"- **口径**：国内 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，`Val_Look=0, MT4_Look=0`），冻结 `Run 196 V2`（`{p0['v2_sha12']}`）+ `scurve_traj_river/v1`（`{p0['stex_sha12']}`）+ `fsa v2`（`{p0['fsa2_sha12']}`），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`。",
        f"- **P0 校验**：`truncation_diffs={p0['truncation_diffs']}`（`{p0['truncation_cuts']}` 刀）、`mirror_diffs={p0['mirror_diffs']}`（`{p0['mirror_checks']}` 项）、`core_v1={p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        "",
        "## 1. ZPJ `16` 张人工复盘卡片横评（`f3_blocked_20_intraday_review`）",
        "",
        "| 规则 | 3大赢单救回 (`N/3`, 净R) | 全部6笔合理/漏单保留 (`N/6`) | 10笔确认坏单拦截 (`N/10`, 避损R) |",
        "|---|---:|---:|---:|",
    ]
    z16 = res["zpj_16_review"]["summary"]
    for pol in POLICIES:
        s = z16[pol]
        lines.append(
            f"| `{pol}` | {s['big3_rescued_n']}/3 ({s['big3_rescued_r']:+.2f}R) | {s['rescue6_kept_n']}/6 | "
            f"{s['hard_neg10_blocked_n']}/10 ({s['hard_neg10_avoided_r']:+.2f}R) |"
        )

    lines.extend(["", "## 2. 5 大 `STR_V2_0012` 慢线圆弧窗口验证", "", "| 样本 | 窗口 K 数 | Active (`Arc|S3`) 棒数 | 逆慢线禁止棒数 |", "|---|---:|---:|---:|"])
    for c in res["zpj_5_samples"]:
        lines.append(f"| {c['label']} | {c['bars_in_win']} | {c['active_bars']} | {c['opp_ban_bars']} |")

    sections = (
        ("t1_5__StepBE_No48__Focus_5m_120m", "5_10_20 Track1_B4 (StepBE_No48) · Focus 5m~120m"),
        ("t1_5__StepBE_No48_E3__Focus_5m_120m", "5_10_20 Track1_B4 (StepBE_No48 + E3) · Focus 5m~120m"),
        ("t1_5__StepBE_No48__All_9TF", "5_10_20 Track1_B4 (StepBE_No48) · All 9TF"),
        ("t1_5__StepBE_No48__Macro_240m_2d", "5_10_20 Track1_B4 (StepBE_No48) · Macro 240m~2d"),
        ("t2_10__Wait3R_No48__All_9TF", "10_20_35 Track2_b5 (Wait3R_No48) · All 9TF"),
    )
    for sec_key, sec_title in sections:
        lines.extend([
            "",
            f"## 3. {sec_title}",
            "",
            "| 规则 | `Ind N` (WR%) | `Ind 2t R` (`均R` / `DD`) | 被拦 `N (%)` | 被拦 `2t R` (`去最差1`) | `H1 / H2` 被拦 | 肥尾 | `ShK1 N / 2t R / DD` |",
            "|---|---:|---|---:|---|---|---:|---|",
        ])
        tbl = res["results_by_section"][sec_key]
        for pol in POLICIES:
            s = tbl[pol]
            lines.append(
                f"| `{pol}` | {s['ind_n']} ({s['ind_wr_pct']}%) | "
                f"{s['ind_sum_2t_r']:+.2f} ({s['ind_avg_2t_r']:+.4f} / {s['ind_mdd_2t_r']:.2f}R) | "
                f"{s['blk_n']} ({s['blk_pct']}%) | "
                f"{s['blk_sum_2t_r']:+.2f} ({s['blk_drop_worst1_2t_r']:+.2f}) | "
                f"{s['blk_h1_2t_r']:+.2f} / {s['blk_h2_2t_r']:+.2f} | "
                f"{s['top5_kept_pct']}% | "
                f"{s['sk_n']} / {s['sk_sum_2t_r']:+.2f}R / {s['sk_mdd_2t_r']:.2f}R |"
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    zpj_5 = inspect_zpj_5_samples()
    zpj_16 = inspect_zpj_16_review_cards(cost_table)

    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    all_streams: Dict[str, List[Dict[str, Any]]] = {k: [] for k, _, _, _ in TRACK_SPECS}
    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for res_w in pool.map(_process_sym_tf_worker, tasks):
            for k_lbl, recs in res_w["streams"].items():
                all_streams[k_lbl].extend(recs)

    results_by_section = {
        "t1_5__StepBE_No48__Focus_5m_120m": _eval_stream(all_streams["t1_5"], "StepBE_No48", FOCUS_TFS),
        "t1_5__StepBE_No48_E3__Focus_5m_120m": _eval_stream(all_streams["t1_5"], "StepBE_No48_E3", FOCUS_TFS),
        "t1_5__StepBE_No48__Macro_240m_2d": _eval_stream(all_streams["t1_5"], "StepBE_No48", MACRO_TFS),
        "t1_5__StepBE_No48__All_9TF": _eval_stream(all_streams["t1_5"], "StepBE_No48", ALL_TFS),
        "t2_10__Wait3R_No48__All_9TF": _eval_stream(all_streams["t2_10"], "Wait3R_No48", ALL_TFS),
    }

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "scale_periods": [1, 2, 5, 9, 10, 15, 20, 35, 50, 60, 120, 240],
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "zpj_5_samples": zpj_5,
        "zpj_16_review": zpj_16,
        "results_by_section": results_by_section,
    }
    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps({
        "run_id": RUN_ID,
        "topic": "Slow-MA Fresh Arc + Slow-MA S3 Relay + Opp-Ban / S2-Stall Regime Gate v2",
        "val_look_increment": 0,
        "mt4_look": 0,
        "formula_entry": "quant_lib/regimes/fresh_slow_arc_first_wave/v2.py",
        "formula_sha12": p0["fsa2_sha12"],
        "samples_pool": "quant_lib/regimes/fresh_slow_arc_first_wave/samples_pool.json",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num}")
    print("ZPJ16 SUMMARY:", json.dumps(zpj_16["summary"], ensure_ascii=False))
    for k in ("t1_5__StepBE_No48__Focus_5m_120m", "t1_5__StepBE_No48_E3__Focus_5m_120m", "t1_5__StepBE_No48__All_9TF", "t2_10__Wait3R_No48__All_9TF"):
        print("SECTION:", k)
        for pol in POLICIES:
            s = results_by_section[k][pol]
            print(f"  {pol:25s}: Ind={s['ind_n']:4d} {s['ind_sum_2t_r']:+7.2f}R DD={s['ind_mdd_2t_r']:5.2f} | Blk={s['blk_n']:3d} {s['blk_sum_2t_r']:+7.2f}R | ShK1={s['sk_n']:4d} {s['sk_sum_2t_r']:+7.2f}R DD={s['sk_mdd_2t_r']:5.2f}")


if __name__ == "__main__":
    main()
