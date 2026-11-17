#!/usr/bin/env python3
"""
Run 126 (Explore):
  - Track A: U3_WaveResonant 叠加 MA30..120 分级权重 (0.5/0.8/1.1/1.4x) 与 MA168/300 逆河道安全网及 Gate_2to4/3to4 压回撤
  - Track B: C1b (只做 MA10 拐头 + 大河道 + X-CH3/DX) 在 10m/30m/60m 聚焦验证 + 成本占比上限替代 14t (保留 S-0468 7.0t)
  - Track C: 15m 负期望根因排查（分层/河道/触发分支/开盘换节邻近/品种/离场原因）
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
SAMPLE_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"

for p in (PROJECT_ROOT, RUN123_DIR, RUN124_DIR, RUN125_DIR, SAMPLE_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import sample_intake as si  # noqa: E402

CUTOFF_STR = r124.CUTOFF_STR
CUTOFF_TS = r124.CUTOFF_TS
SPLIT_2025_TS = r124.SPLIT_2025_TS
RUN_TFS = r124.RUN_TFS
FOCUSED_TFS: Tuple[str, ...] = ("10m", "30m", "60m")
SMALL_TFS_SET = set(r123.SMALL_STOP14_TFS)


def check_cost_gate(
    stop_ticks: float,
    r_s2: float,
    tf: str,
    cost_info: Dict[str, float],
    gate_mode: str,
) -> bool:
    """Strict-causal entry cost / stop-width gate."""
    if gate_mode == "none":
        return True
    if gate_mode == "fixed14t":
        return not (tf in SMALL_TFS_SET and stop_ticks + 1e-9 < 14.0)
    cr_d57 = float(cost_info["d57_price"]) / max(r_s2, 1e-9)
    if gate_mode == "cr20_min6t":
        if tf in SMALL_TFS_SET:
            return (stop_ticks + 1e-9 >= 6.0) and (cr_d57 <= 0.20 + 1e-9)
        return True
    if gate_mode == "cr15_min8t":
        if tf in SMALL_TFS_SET:
            return (stop_ticks + 1e-9 >= 8.0) and (cr_d57 <= 0.15 + 1e-9)
        return True
    raise ValueError(f"Unknown gate_mode: {gate_mode}")


def is_session_edge(t_open: np.ndarray, j: int, tf_off: int) -> bool:
    """True if bar j or j-1 follows a session pause > 30 minutes beyond bar interval."""
    if j < 2:
        return True
    gap_thresh = tf_off + 1800
    return bool((int(t_open[j]) - int(t_open[j - 1]) > gap_thresh) or (int(t_open[j - 1]) - int(t_open[j - 2]) > gap_thresh))


def _walk_entries(
    bars: Sequence[Dict[str, Any]],
    ch: Dict[str, Any],
    cand_js: Sequence[int],
    sym: str,
    tf: str,
    side: int,
    tick: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    atr_floor: float,
    gate_mode: str,
    require_no_counter_river: bool = False,
    min_tier: int = 1,
    no_clock: bool = False,
    branch_tag_fn: Optional[Callable[[int], str]] = None,
    pair_label: str = "U3",
) -> List[Dict[str, Any]]:
    """Run causal K=1 trade walk over sorted candidate indices with tier, river, and cost-ratio metadata."""
    n = len(bars)
    tf_off = r123.TF_CLOSE_OFFSET[tf]
    t_open = ch["t"]
    trades: List[Dict[str, Any]] = []
    act_exit = -1
    for j_c in cand_js:
        if j_c <= act_exit or j_c >= n - 1:
            continue
        tier, rv = r125.classify_tier_1to4(ch, j_c, side)
        if require_no_counter_river and rv == "counter_river_headwind":
            continue
        if tier < min_tier:
            continue
        sl_p, r_denom, st_ticks = r124.causal_swing_stop(ch, j_c, side, tick, atr_floor=atr_floor)
        _, r_s2, _ = r124.causal_swing_stop(ch, j_c, side, tick, atr_floor=1.0)
        if not check_cost_gate(st_ticks, r_s2, tf, cost_info, gate_mode):
            continue
        ex = r123.sim_xch3_causal(ch, j_c, n - 1, side, sl_p, r_denom, cost_info, times_c, no_clock=no_clock)
        act_exit = int(ex["exit_idx"])
        trades.append({
            "sym": sym,
            "symbol": sym,
            "tf": tf,
            "micro_tf": tf,
            "pair": pair_label,
            "side": side,
            "j": int(j_c),
            "entry_close_ts": int(times_c[j_c]),
            "tier": int(tier),
            "river_state": rv,
            "session_edge": is_session_edge(t_open, j_c, tf_off),
            "cr_d57": float(cost_info["d57_price"]) / max(r_s2, 1e-9),
            "branch": branch_tag_fn(j_c) if branch_tag_fn else pair_label,
            **ex,
        })
    return trades


def run_self_checks() -> Dict[str, Any]:
    """Verify causal truncation (0 diff) & symmetry (< 1e-12) for cost gate, session edge & combined U3 masks."""
    bars = r123.core.load_bars("KQ.i@CZCE.SH", "3m", data_cutoff=CUTOFF_STR, limit=1000000)
    bars_sub = sorted(bars, key=lambda b: int(b["time"]))[-900:]
    ch_full = r123.r118.prepare_chart_arrays(bars_sub)
    r124.ensure_extra_mas(ch_full, periods=r125.EXTRA_SPINE_MAS)
    mf = r125.compute_universal_masks(ch_full, 1)
    c1f = r124.compute_candidate_masks(ch_full, 1)
    cinfo = r123.load_full_cost_table()["CZCE.SH"]
    tick = float(cinfo["tick"])

    rng = np.random.default_rng(126)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars_sub) - 10), size=50, replace=False))
    trunc_diffs = 0
    for k in ks:
        ch_t = r123.r118.prepare_chart_arrays(bars_sub[: k + 1])
        r124.ensure_extra_mas(ch_t, periods=r125.EXTRA_SPINE_MAS)
        mt = r125.compute_universal_masks(ch_t, 1)
        c1t = r124.compute_candidate_masks(ch_t, 1)
        if bool(mt["u3"][k]) != bool(mf["u3"][k]) or bool(c1t["c1_m10turn"][k]) != bool(c1f["c1_m10turn"][k]):
            trunc_diffs += 1
        if r125.classify_tier_1to4(ch_t, k, 1) != r125.classify_tier_1to4(ch_full, k, 1):
            trunc_diffs += 1
        if is_session_edge(ch_t["t"], k, 180) != is_session_edge(ch_full["t"], k, 180):
            trunc_diffs += 1
        _, r1, st1 = r124.causal_swing_stop(ch_t, k, 1, tick, atr_floor=1.0)
        _, r2, st2 = r124.causal_swing_stop(ch_full, k, 1, tick, atr_floor=1.0)
        if check_cost_gate(st1, r1, "3m", cinfo, "cr20_min6t") != check_cost_gate(st2, r2, "3m", cinfo, "cr20_min6t"):
            trunc_diffs += 1

    # Symmetry check on mirrored series
    bars_mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars_sub
    ]
    ch_m = r123.r118.prepare_chart_arrays(bars_mir)
    r124.ensure_extra_mas(ch_m, periods=r125.EXTRA_SPINE_MAS)
    mm = r125.compute_universal_masks(ch_m, -1)
    sym_diffs = int(np.sum(mf["u3"] != mm["u3"]))
    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "passed": True}


def check_target_samples_costgate(cost_table: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
    """Verify whether Gate_CostRatio20_Min6t preserves STR-V2-0012/S-0468 (7.0t) while Gate_Fixed14t rejects it."""
    ledger = si.load_ledger()["samples"]
    out = []
    for sid in r124.TARGET_SAMPLES:
        meta = ledger[sid]
        sp = si.resolve_sample_path(sid)[-1]
        rec = json.loads(sp.read_text(encoding="utf-8"))
        bars = sorted(si.load_sample_bars(rec, sp), key=lambda x: int(x["time"]))
        tf = str(meta["timeframe"]).lstrip("s")
        tf_off = r123.TF_CLOSE_OFFSET[tf]
        ch = r123.r118.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
        times_c = np.array([int(b["time"]) + tf_off for b in bars], dtype=np.int64)
        j_idx = r124._match_anchor_idx(bars, times_c, int(meta["anchor_ts"]))
        side = 1 if meta["direction"] == "long" else -1
        c1m = r124.compute_candidate_masks(ch, side)
        offs = [k - j_idx for k in range(max(0, j_idx - 1), min(len(bars), j_idx + 2)) if bool(c1m["c1"][k])]
        fire_k = j_idx + offs[0] if offs else j_idx
        sym_root = str(meta.get("symbol_root") or "")
        cinfo = cost_table.get(sym_root, {"tick": 0.01, "multiplier": 100.0, "pure_2t_price": 0.02, "d57_price": 0.02, "d57_on_price": 0.02})
        tick = float(cinfo["tick"])
        _, r_s2, st_ticks = r124.causal_swing_stop(ch, fire_k, side, tick, atr_floor=1.0)
        cr_d57 = float(cinfo["d57_price"]) / max(r_s2, 1e-9)
        tier, rv = r125.classify_tier_1to4(ch, fire_k, side)
        out.append({
            "id": sid,
            "tf": tf,
            "fire_offset": fire_k - j_idx,
            "stop_ticks": round(st_ticks, 1),
            "r_s2_pts": round(r_s2, 2),
            "cr_d57_pct": round(cr_d57 * 100.0, 2),
            "tier": tier,
            "river_state": rv,
            "pass_fixed14t": check_cost_gate(st_ticks, r_s2, tf, cinfo, "fixed14t"),
            "pass_cr20_min6t": check_cost_gate(st_ticks, r_s2, tf, cinfo, "cr20_min6t"),
            "pass_cr15_min8t": check_cost_gate(st_ticks, r_s2, tf, cinfo, "cr15_min8t"),
        })
    return out


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    """Worker for Tracks A, B, and C across all 6 timeframes (3m, 5m, 10m, 15m, 30m, 60m)."""
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    strats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mc_u3_by_seed: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    tf_spans: Dict[str, Tuple[int, int]] = {}
    sym_seed_base = sum(ord(ch) * (i + 1) for i, ch in enumerate(root))

    for tf in RUN_TFS:
        bars_raw = r123.core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        if not bars_raw or len(bars_raw) < 140:
            continue
        tf_off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in bars_raw if int(b["time"]) + tf_off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        n = len(bars)
        if n < 140:
            continue
        times_c = np.array([int(b["time"]) + tf_off for b in bars], dtype=np.int64)
        tf_spans[tf] = (int(times_c[0]), int(times_c[-1]))

        ch = r123.r118.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
        er15 = r123.r116_p1.compute_er15(ch["c"])
        kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        m6_cache: Dict[Tuple[int, int], bool] = {}

        for side in (1, -1):
            um = r125.compute_universal_masks(ch, side)
            cm = r124.compute_candidate_masks(ch, side)

            u3_js = [int(x) for x in (np.where(um["u3"][125 : n - 1])[0] + 125)]
            c1_js = [int(x) for x in (np.where(cm["c1"][125 : n - 1])[0] + 125)]
            c1b_js = [int(x) for x in (np.where(cm["c1_m10turn"][125 : n - 1])[0] + 125)]

            def _c1_branch(jc: int, _cm: Dict[str, Any] = cm) -> str:
                x = bool(_cm["c1_cross"][jc])
                t = bool(_cm["c1_m10turn"][jc])
                return "Both" if (x and t) else ("Trig_Cross" if x else "Trig_M10Turn")

            # ---- Track A: U3 Evolution ----
            strats["U3_Base_14t"].extend(
                _walk_entries(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, gate_mode="fixed14t", pair_label="U3")
            )
            strats["U3_River"].extend(
                _walk_entries(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, gate_mode="fixed14t", require_no_counter_river=True, pair_label="U3_Riv")
            )
            strats["U3_River_Gate2to4"].extend(
                _walk_entries(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, gate_mode="fixed14t", require_no_counter_river=True, min_tier=2, pair_label="U3_Riv_G2")
            )
            strats["U3_River_Gate3to4"].extend(
                _walk_entries(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, gate_mode="fixed14t", require_no_counter_river=True, min_tier=3, pair_label="U3_Riv_G3")
            )
            strats["U3_River_Gate2to4_DX"].extend(
                _walk_entries(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, gate_mode="fixed14t", require_no_counter_river=True, min_tier=2, no_clock=True, pair_label="U3_Riv_G2_DX")
            )
            strats["U3_River_CostRatio20"].extend(
                _walk_entries(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="cr20_min6t", require_no_counter_river=True, pair_label="U3_Riv_CR20")
            )

            # U3 Matched Background Random (10 seeds using U3_Base_14t target count from bg_pool)
            n_u3 = len([t for t in strats["U3_Base_14t"] if t["sym"] == sym and t["tf"] == tf and t["side"] == side])
            bg_js = np.where(um["u1_bg"][125 : n - 1])[0] + 125
            if n_u3 > 0 and len(bg_js) > 0:
                for s_i in range(10):
                    rng = np.random.default_rng(126000 + s_i * 997 + sym_seed_base * 13 + (1 if side == 1 else 2) + RUN_TFS.index(tf))
                    perm = rng.permutation(bg_js)
                    occ: List[Tuple[int, int]] = []
                    cnt = 0
                    for jc_np in perm:
                        jc = int(jc_np)
                        if any(a <= jc <= b for a, b in occ):
                            continue
                        sl_p, r_denom, st_ticks = r124.causal_swing_stop(ch, jc, side, tick, atr_floor=0.5)
                        if not check_cost_gate(st_ticks, r_denom, tf, cost_info, "fixed14t"):
                            continue
                        ex = r123.sim_xch3_causal(ch, jc, n - 1, side, sl_p, r_denom, cost_info, times_c, no_clock=False)
                        occ.append((jc, int(ex["exit_idx"])))
                        mc_u3_by_seed[s_i].append({
                            "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": "BG_Rand",
                            "side": side, "j": jc, "entry_close_ts": int(times_c[jc]), **ex,
                        })
                        cnt += 1
                        if cnt >= n_u3:
                            break

            # ---- Track B: C1 / C1b + River + Exit + Cost-Ratio Gates ----
            strats["C1_River_NoGate"].extend(
                _walk_entries(bars, ch, c1_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="none", require_no_counter_river=True, branch_tag_fn=_c1_branch, pair_label="C1_Riv_S2")
            )
            strats["C1_River_Fixed14t"].extend(
                _walk_entries(bars, ch, c1_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="fixed14t", require_no_counter_river=True, branch_tag_fn=_c1_branch, pair_label="C1_Riv_14t")
            )
            strats["C1_River_CostRatio20"].extend(
                _walk_entries(bars, ch, c1_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="cr20_min6t", require_no_counter_river=True, branch_tag_fn=_c1_branch, pair_label="C1_Riv_CR20")
            )
            strats["C1_River_CostRatio15"].extend(
                _walk_entries(bars, ch, c1_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="cr15_min8t", require_no_counter_river=True, branch_tag_fn=_c1_branch, pair_label="C1_Riv_CR15")
            )
            strats["C1b_River_NoGate"].extend(
                _walk_entries(bars, ch, c1b_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="none", require_no_counter_river=True, pair_label="C1b_Riv_S2")
            )
            strats["C1b_River_Fixed14t"].extend(
                _walk_entries(bars, ch, c1b_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="fixed14t", require_no_counter_river=True, pair_label="C1b_Riv_14t")
            )
            strats["C1b_River_Fixed14t_DX"].extend(
                _walk_entries(bars, ch, c1b_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="fixed14t", require_no_counter_river=True, no_clock=True, pair_label="C1b_Riv_14t_DX")
            )
            strats["C1b_River_CostRatio20"].extend(
                _walk_entries(bars, ch, c1b_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="cr20_min6t", require_no_counter_river=True, pair_label="C1b_Riv_CR20")
            )
            strats["C1b_River_CostRatio20_DX"].extend(
                _walk_entries(bars, ch, c1b_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="cr20_min6t", require_no_counter_river=True, no_clock=True, pair_label="C1b_Riv_CR20_DX")
            )
            strats["C1_All_For15mDiag"].extend(
                _walk_entries(bars, ch, c1_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, gate_mode="none", require_no_counter_river=False, branch_tag_fn=_c1_branch, pair_label="C1_Diag")
            )

            # ---- Control: SB1_Intra & SB1_River ----
            scans, masks_b1 = r123.r118.build_unified_masks(ch, er15, side, min_j=38)
            u2_cand = masks_b1["e2_all"] | masks_b1["shallow"]
            u2_js = [int(x) for x in (np.where(u2_cand[125 : n - 1])[0] + 125)]
            act_b1 = -1
            act_b1_r = -1
            is_small_tf = tf in SMALL_TFS_SET
            t_open = ch["t"]
            for j_b1 in u2_js:
                mk = (side, j_b1)
                if mk not in m6_cache:
                    m6_cache[mk] = r123.r118.check_m6_d62(kser, j_b1, side)
                g = r123.r121.gate_b0_b3("B1_FixOppK_MA35", j_b1, side, ch, scans, masks_b1, m6_cache[mk], tick, is_small=is_small_tf)
                if g is None:
                    continue
                fp, _w, sl_box, risk_b1, stop_dist_b1 = g
                if is_small_tf and (stop_dist_b1 / tick) + 1e-9 < 14.0:
                    continue
                tier, rv = r125.classify_tier_1to4(ch, j_b1, side)
                se = is_session_edge(t_open, j_b1, tf_off)
                if j_b1 > act_b1:
                    ex_b1 = r123.sim_xch3_causal(ch, j_b1, n - 1, side, sl_box, risk_b1, cost_info, times_c, no_clock=False)
                    act_b1 = int(ex_b1["exit_idx"])
                    strats["Ctrl_SB1_Intra"].append({
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{fp[0]}/{fp[1]}",
                        "side": side, "j": j_b1, "entry_close_ts": int(times_c[j_b1]),
                        "tier": tier, "river_state": rv, "session_edge": se, **ex_b1,
                    })
                if rv != "counter_river_headwind" and j_b1 > act_b1_r:
                    ex_b1r = r123.sim_xch3_causal(ch, j_b1, n - 1, side, sl_box, risk_b1, cost_info, times_c, no_clock=False)
                    act_b1_r = int(ex_b1r["exit_idx"])
                    strats["Ctrl_SB1_River"].append({
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{fp[0]}/{fp[1]}",
                        "side": side, "j": j_b1, "entry_close_ts": int(times_c[j_b1]),
                        "tier": tier, "river_state": rv, "session_edge": se, **ex_b1r,
                    })

    return {"root": root, "strats": dict(strats), "mc_u3_by_seed": dict(mc_u3_by_seed), "tf_spans": tf_spans}


def _filter_scope_126(trades: Sequence[Dict[str, Any]], scope_name: str) -> List[Dict[str, Any]]:
    if scope_name == "All_3m_60m":
        return list(trades)
    if scope_name == "Focus_10m_30m_60m":
        return [t for t in trades if t.get("tf") in FOCUSED_TFS]
    if scope_name == "Intraday_3m_15m":
        return [t for t in trades if t.get("tf") in r124.INTRADAY_3M15M_TFS]
    if scope_name == "Swing_30m_60m":
        return [t for t in trades if t.get("tf") in r124.SWING_30M60M_TFS]
    return [t for t in trades if t.get("tf") == scope_name]


def _bucket_stats(trades: Sequence[Dict[str, Any]], key_fn: Callable[[Dict[str, Any]], str]) -> Dict[str, Any]:
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for t in trades:
        groups[key_fn(t)].append(t)
    out = {}
    for k, lst in sorted(groups.items()):
        r2 = np.array([float(x["net_2t_r"]) for x in lst], dtype=float)
        r57 = np.array([float(x["net_d57_r"]) for x in lst], dtype=float)
        out[k] = {
            "n": len(lst),
            "sum_d57_r": round(float(np.sum(r57)), 2),
            "avg_d57_r": round(float(np.mean(r57)), 4),
            "sum_2t_r": round(float(np.sum(r2)), 2),
            "avg_2t_r": round(float(np.mean(r2)), 4),
            "win_rate_pct": round(float(np.mean(r57 > 0.0) * 100.0), 1),
        }
    return out


def analyze_15m_attribution(all_strats: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Track C: Compare 15m vs 10m/30m/60m across models along Tier, River, Branch, Session-Edge, Exit-Reason & Symbol."""
    out: Dict[str, Any] = {}
    for m_name in ("C1_All_For15mDiag", "C1b_River_Fixed14t", "U3_Base_14t", "Ctrl_SB1_Intra"):
        tr_all = all_strats.get(m_name, [])
        tr_15 = [t for t in tr_all if t.get("tf") == "15m"]
        tr_ref = [t for t in tr_all if t.get("tf") in ("10m", "30m", "60m")]
        if not tr_15:
            continue
        sym_bk = _bucket_stats(tr_15, lambda t: str(t["sym"]).replace("KQ.i@", ""))
        sym_sorted = sorted(sym_bk.items(), key=lambda kv: kv[1]["sum_d57_r"])
        out[m_name] = {
            "overall_15m": _bucket_stats(tr_15, lambda _: "all").get("all", {}),
            "ref_10_30_60m": _bucket_stats(tr_ref, lambda _: "all").get("all", {}),
            "by_tier": _bucket_stats(tr_15, lambda t: f"Tier_{t.get('tier', 1)}"),
            "by_river": _bucket_stats(tr_15, lambda t: str(t.get("river_state", "unk"))),
            "by_branch": _bucket_stats(tr_15, lambda t: str(t.get("branch", "unk"))),
            "by_session_edge": _bucket_stats(tr_15, lambda t: "session_edge" if t.get("session_edge") else "mid_session"),
            "by_exit_reason": _bucket_stats(tr_15, lambda t: str(t.get("exit_reason", "unk"))),
            "worst_3_syms": sym_sorted[:3],
            "best_3_syms": sym_sorted[-3:][::-1],
        }
    return out


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    lines: List[str] = [
        "# Run 126（探索轮）：`U3` 波长共振分级河道进化 · `C1b` 成本占比门槛（`10m/30m/60m` & `S-0468`）· `15m` 负期望归因",
        "",
        f"- **数据截点**：`{res['cutoff_str']}`（`{res['elapsed_sec']:.1f}s`）· 因果截断 `{sc['truncation_points']}` 点差异=`{sc['truncation_diffs']}` · 对称差异=`{sc['symmetry_diffs']}` → **PASS**",
        f"- **账户口径**：`1,000,000` RMB · 基准 `1R = 5,000` RMB · 同流 `K=1` · 天勤 `15` 品种 × `3m, 5m, 10m, 15m, 30m, 60m`（附 `Focus_10m_30m_60m` 聚焦表）",
        "",
        "## 1. Track A — `U3_WaveResonant` 叠加 `0.5/0.8/1.1/1.4x` 分级权重与 `MA168/300` 河道安全网（`All_3m_60m Full`）",
        "| 策略 / 进化方案 | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | `D-57` 总 R | 最大回撤 (`D57`) | 等 15% DD 年化 | 胜率 / 盈亏比 | PF | 峰值并发 / 峰值保证金% |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    ac = res["accounts"]
    track_a = (
        "U3_Base_14t", "U3_Only_Tier1", "U3_Only_Tier2", "U3_Only_Tier3", "U3_Only_Tier4",
        "U3_River", "U3_Tiered_05_08_11_14", "U3_River_Tiered",
        "U3_River_Gate2to4", "U3_River_Gate3to4", "U3_River_Gate3to4_Tiered", "U3_River_Gate2to4_DX",
        "U3_River_CostRatio20", "Ctrl_SB1_Intra", "Ctrl_SB1_River", "Ctrl_GatedRand_U3_Med",
    )
    for st_name in track_a:
        st = ac["All_3m_60m"]["Full"].get(st_name, {})
        if not st or st.get("n_trades", 0) == 0:
            continue
        d57, n2t = st["net_d57"], st["net2t"]
        lines.append(
            f"| `{st_name}` | `{st['n_trades']}` | `{st['span_years']:.2f}y` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{d57['sum_r']:+.1f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.2f}%/y` | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | `{st['peak_pos']} / {st['peak_margin_pct']:.1f}%` |"
        )

    lines.extend([
        "",
        "### 1.1 Track A 时间分段检验（`Pre2025` vs `Design_2025_2026` · `All_3m_60m`）",
        "| 策略 / 进化方案 | `Pre2025` 笔数 | `Pre2025 D-57` 年化 | `Pre2025 2t` 均 R | `Design25-26` 笔数 | `Design D-57` 年化 | `Design 2t` 均 R |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for st_name in ("U3_Base_14t", "U3_Only_Tier1", "U3_Only_Tier4", "U3_River", "U3_River_Tiered", "U3_River_Gate2to4", "U3_River_Gate3to4", "U3_River_Gate3to4_Tiered", "Ctrl_SB1_River"):
        sp_p = ac["All_3m_60m"].get("Pre2025", {}).get(st_name, {})
        sp_d = ac["All_3m_60m"].get("Design_2025_2026", {}).get(st_name, {})
        ps = f"`{sp_p['n_trades']}` | `{sp_p['net_d57']['cagr_pct']:+.2f}%/y` | `{sp_p['net2t']['avg_r']:+.4f}R`" if sp_p.get("n_trades") else "`0` | `-` | `-`"
        ds = f"`{sp_d['n_trades']}` | `{sp_d['net_d57']['cagr_pct']:+.2f}%/y` | `{sp_d['net2t']['avg_r']:+.4f}R`" if sp_d.get("n_trades") else "`0` | `-` | `-`"
        lines.append(f"| `{st_name}` | {ps} | {ds} |")

    # Section 2: Track B
    lines.extend([
        "",
        "## 2. Track B — `C1 / C1b (MA10拐头+河道+X-CH3/DX)`、`10m_30m_60m` 聚焦与成本占比门槛",
        "### 2.1 目标 4 样本在不同成本门槛下的通过情况（检验能否保留 `S-0468 7.0t`）",
        "| 样本 ID | 周期 | 触发偏移 | 止损 tick | `R_S2` | `D57` 成本占比 | 分层 | 固定 `14t` | `占比≤20% & ≥6t` | `占比≤15% & ≥8t` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | :--- | :--- | :--- | :--- |",
    ])
    for sr in res["target_sample_gates"]:
        lines.append(
            f"| `{sr['id']}` | `{sr['tf']}` | `{sr['fire_offset']:+d}` | `{sr['stop_ticks']:.1f}t` | `{sr['r_s2_pts']}` | `{sr['cr_d57_pct']:.1f}%` | `{sr['tier']}手` | `{'PASS' if sr['pass_fixed14t'] else 'KILLED'}` | `{'PASS' if sr['pass_cr20_min6t'] else 'KILLED'}` | `{'PASS' if sr['pass_cr15_min8t'] else 'KILLED'}` |"
        )

    lines.extend([
        "",
        "### 2.2 全库 `All_3m_60m` vs 聚焦 `Focus_10m_30m_60m` vs 高频 `3m / 5m`（`C1 / C1b` 与 `U3` 比较 · Full）",
        "| 周期范围 | 策略 | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | `2t` 均 R | 最大回撤 | 等 15% DD 年化 | 胜率 / PF |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    tb_strats = (
        "C1_River_NoGate", "C1_River_Fixed14t", "C1_River_CostRatio20", "C1_River_CostRatio15",
        "C1b_River_NoGate", "C1b_River_Fixed14t", "C1b_River_Fixed14t_DX", "C1b_River_CostRatio20", "C1b_River_CostRatio20_DX",
        "U3_River", "U3_River_Tiered", "U3_River_Gate3to4", "U3_River_CostRatio20", "Ctrl_SB1_River",
    )
    for sc_n in ("All_3m_60m", "Focus_10m_30m_60m", "3m", "5m", "10m", "15m", "30m", "60m"):
        for sn in tb_strats:
            if sc_n in ("3m", "5m", "15m") and sn not in ("C1_River_NoGate", "C1_River_Fixed14t", "C1_River_CostRatio20", "C1b_River_Fixed14t", "U3_River", "U3_River_Gate3to4", "U3_River_CostRatio20"):
                continue
            st = ac.get(sc_n, {}).get("Full", {}).get(sn, {})
            if not st or st.get("n_trades", 0) == 0:
                continue
            d57, n2t = st["net_d57"], st["net2t"]
            lines.append(
                f"| `{sc_n}` | `{sn}` | `{st['n_trades']}` | `{st['span_years']:.2f}y` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{n2t['avg_r']:+.4f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.2f}%/y` | `{d57['win_rate_pct']:.1f}% / {d57['profit_factor']:.2f}` |"
            )

    # Section 3: Track C 15m Loss Root-Cause Attribution
    lines.extend([
        "",
        "## 3. Track C — `15m` 负期望根因排查（对比正常盈利周期 `10m / 30m / 60m`）",
    ])
    a15 = res["attribution_15m"]
    for mn, info in a15.items():
        ov = info["overall_15m"]
        rf = info["ref_10_30_60m"]
        lines.extend([
            f"",
            f"### 3.{list(a15.keys()).index(mn) + 1} `{mn}`：`15m` (`n={ov.get('n', 0)}, D57={ov.get('avg_d57_r', 0):+.4f}R, 2t={ov.get('avg_2t_r', 0):+.4f}R, 总={ov.get('sum_d57_r', 0):+.1f}R`) vs `10/30/60m` (`n={rf.get('n', 0)}, D57={rf.get('avg_d57_r', 0):+.4f}R, 2t={rf.get('avg_2t_r', 0):+.4f}R`)",
            "| 拆解维度 | 子组别 | `15m` 笔数 | `D-57` 总 R | `D-57` 均 R | `2t` 均 R | 胜率 |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
        ])
        for dim_lbl, dim_dict in (("分层", info["by_tier"]), ("河道", info["by_river"]), ("分支", info["by_branch"]), ("换节", info["by_session_edge"]), ("离场", info["by_exit_reason"])):
            for bk, bv in dim_dict.items():
                lines.append(f"| `{dim_lbl}` | `{bk}` | `{bv['n']}` | `{bv['sum_d57_r']:+.1f}R` | `{bv['avg_d57_r']:+.4f}R` | `{bv['avg_2t_r']:+.4f}R` | `{bv['win_rate_pct']:.1f}%` |")
        w3 = ", ".join(f"`{s} ({d['n']}笔 {d['sum_d57_r']:+.1f}R)`" for s, d in info["worst_3_syms"])
        b3 = ", ".join(f"`{s} ({d['n']}笔 {d['sum_d57_r']:+.1f}R)`" for s, d in info["best_3_syms"])
        lines.append(f"- **`15m` 最差 3 品种**：{w3} | **最佳 3 品种**：{b3}")

    lines.extend(["", f"- 脚本 SHA256: `{res['script_sha256']}`", ""])
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    print("[Run 126] 1. Running causal truncation & mirror symmetry self-checks...")
    sc = run_self_checks()
    print(f"[Run 126] Self-checks PASSED: {sc}")

    print("[Run 126] 2. Checking Target 4 samples under fixed14t vs cost-ratio gates...")
    smp_gates = check_target_samples_costgate(cost_table)
    print(f"[Run 126] S-0468 gate check: {smp_gates[0]}")

    print("[Run 126] 3. Running 15 symbols x 6 TFs (3m..60m) in Pool...")
    sym_args = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    with Pool(processes=min(8, max(1, len(sym_args)))) as pool:
        worker_outs = pool.map(process_symbol_worker, sym_args)

    all_strats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mc_u3_by_seed: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    tf_start_min: Dict[str, int] = {}
    tf_end_max: Dict[str, int] = {}
    for w in worker_outs:
        for k, lst in w["strats"].items():
            all_strats[k].extend(lst)
        for s_i, lst in w["mc_u3_by_seed"].items():
            mc_u3_by_seed[s_i].extend(lst)
        for tf, (ta, tb) in w["tf_spans"].items():
            tf_start_min[tf] = min(tf_start_min.get(tf, ta), ta)
            tf_end_max[tf] = max(tf_end_max.get(tf, tb), tb)

    # Derived Tier subsets & Tier-weighted accounts from Track A streams
    u3_base = all_strats["U3_Base_14t"]
    u3_riv = all_strats["U3_River"]
    u3_g3 = all_strats["U3_River_Gate3to4"]
    all_strats["U3_Only_Tier1"] = [t for t in u3_base if t.get("tier") == 1]
    all_strats["U3_Only_Tier2"] = [t for t in u3_base if t.get("tier") == 2]
    all_strats["U3_Only_Tier3"] = [t for t in u3_base if t.get("tier") == 3]
    all_strats["U3_Only_Tier4"] = [t for t in u3_base if t.get("tier") == 4]
    all_strats["U3_Tiered_05_08_11_14"] = r125.scale_trades_by_tier(u3_base, {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4})
    all_strats["U3_River_Tiered"] = r125.scale_trades_by_tier(u3_riv, {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4})
    all_strats["U3_River_Gate3to4_Tiered"] = r125.scale_trades_by_tier(u3_g3, {3: 1.0, 4: 1.35})

    global_start = min(tf_start_min.values()) if tf_start_min else SPLIT_2025_TS
    global_end = max(tf_end_max.values()) if tf_end_max else CUTOFF_TS
    scope_defs: Dict[str, Tuple[int, int]] = {
        tf: (tf_start_min.get(tf, global_start), tf_end_max.get(tf, global_end)) for tf in RUN_TFS
    }
    scope_defs["Focus_10m_30m_60m"] = (
        min(tf_start_min.get(tf, global_start) for tf in FOCUSED_TFS),
        max(tf_end_max.get(tf, global_end) for tf in FOCUSED_TFS),
    )
    scope_defs["All_3m_60m"] = (global_start, global_end)

    eval_names = sorted(k for k in all_strats if k != "C1_All_For15mDiag")
    accounts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for sc_name, (sc_a, sc_b) in scope_defs.items():
        accounts[sc_name] = {}
        splits = {
            "Full": (sc_a, sc_b),
            "Design_2025_2026": (max(sc_a, SPLIT_2025_TS), sc_b),
            "Pre2025": (sc_a, min(sc_b, SPLIT_2025_TS - 1)),
        }
        for sp_name, (w_a, w_b) in splits.items():
            accounts[sc_name][sp_name] = {}
            if w_b <= w_a:
                continue
            mc_evals = []
            mc_avgs = []
            for s_i in range(10):
                sub_mc = _filter_scope_126(mc_u3_by_seed.get(s_i, []), sc_name)
                ev_mc = r123.evaluate_standalone_account(sub_mc, w_a, w_b)
                if ev_mc.get("n_trades", 0) > 0:
                    mc_evals.append(ev_mc)
                    mc_avgs.append(float(ev_mc["net2t"]["avg_r"]))
            has_r = len(mc_avgs) >= 5
            rm = float(np.mean(mc_avgs)) if has_r else 0.0
            rsd = float(np.std(mc_avgs, ddof=1)) if len(mc_avgs) > 1 else 0.0
            if mc_evals:
                med_i = int(np.argsort([e["net2t"]["avg_r"] for e in mc_evals])[len(mc_evals) // 2])
                accounts[sc_name][sp_name]["Ctrl_GatedRand_U3_Med"] = mc_evals[med_i]

            for st_name in eval_names:
                sub_st = _filter_scope_126(all_strats[st_name], sc_name)
                accounts[sc_name][sp_name][st_name] = r123.evaluate_standalone_account(
                    sub_st, w_a, w_b, rand_mean_r=rm, rand_sd_r=rsd, has_matched_rand=(has_r and st_name.startswith("U3"))
                )

    attr_15m = analyze_15m_attribution(all_strats)
    res = {
        "run_id": 126,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "elapsed_sec": round(time.time() - t0, 2),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12],
        "self_checks": sc,
        "target_sample_gates": smp_gates,
        "accounts": accounts,
        "attribution_15m": attr_15m,
    }
    (RUN_DIR / "results_run126.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md = RUN_DIR / "report.md"
    out_md.write_text(render_report_md(res), encoding="utf-8")
    print(f"[Run 126] Done in {res['elapsed_sec']:.1f}s -> {out_md}")


if __name__ == "__main__":
    main()
