#!/usr/bin/env python3
"""
Build Workbench Research Queue (`research_queues`) for MT4-007
representative 10/20/35 losing trades (`net_2t_r <= -0.95R`) on XAUUSD & OILUSD (30m & 60m, H3+C1).

Strict Vault Lock (D-69):
  - Reads ONLY `trades_mt4_007.jsonl.gz` and `m1.load_mt4_bars_locked(sym, tf)` (`<= 2024-12-31 23:59:59`).
  - Does NOT touch `C2~C5` or mutate any prior Run / live_monitor files.
  - Attaches exact causal local `[t0, j]` `MA(10, 20, 35)` `machine_pens` segments.

Outputs:
  - strategy-research-v2/MR-模型复盘/research_queues/mt4_007_102035_xau_oil_30m_60m_losses.json
  - <MT4-007 run dir>/workbench_queue_mt4_007_102035_xau_oil_30m_60m_losses.json
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import numpy as np

RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
QUEUES_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘" / "research_queues"

MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"
MT4_002_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity"
MT4_003_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-003_wta_seat23_24_validation_and_regime_attribution_antigravity"
RUN147_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
)
RUN191_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-24_191_scurve_dual_track_engine_ag_explore"

for p in (PROJECT_ROOT, RESEARCH_UI_DIR, MT4_001_DIR, MT4_002_DIR, MT4_003_DIR, RUN147_DIR, RUN191_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import model_review as mr_mod  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_003_wta_seat23_24_validation as m3  # noqa: E402
import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import scurve_dual_track_engine as eng  # noqa: E402

QUEUE_ID = "mt4_007_102035_xau_oil_30m_60m_losses"
NAME_MAP = {"XAUUSD": "黄金", "OILUSD": "原油"}
TF_OFF = {"30m": 1800, "60m": 3600}
STRAT_SHORT = {
    "Track1_B4_10_Stop8t_Wait3R": "Track1_B4_10",
    "Track2_b5_10_Stop8t_Wait3R": "Track2_b5_10",
}

# Stratified quota totaling 20 cards (8 centered on XAUUSD 30m epicenter)
CELL_QUOTAS: Tuple[Tuple[str, str, str, int], ...] = (
    ("Track1_B4_10_Stop8t_Wait3R", "XAUUSD", "30m", 4),
    ("Track2_b5_10_Stop8t_Wait3R", "XAUUSD", "30m", 4),
    ("Track1_B4_10_Stop8t_Wait3R", "XAUUSD", "60m", 2),
    ("Track2_b5_10_Stop8t_Wait3R", "XAUUSD", "60m", 2),
    ("Track1_B4_10_Stop8t_Wait3R", "OILUSD", "30m", 2),
    ("Track2_b5_10_Stop8t_Wait3R", "OILUSD", "30m", 2),
    ("Track1_B4_10_Stop8t_Wait3R", "OILUSD", "60m", 2),
    ("Track2_b5_10_Stop8t_Wait3R", "OILUSD", "60m", 2),
)


def _loc_prio(loc: str) -> int:
    # Ensure BigTrend_Entry & Chop_Entry & PureSWave_Entry all surface
    if loc == "BigTrend_Entry":
        return 0
    if loc == "Chop_Entry":
        return 1
    return 2


def main() -> None:
    m1._patch_h25_exact()
    gz_path = RUN_DIR / "trades_mt4_007.jsonl.gz"
    all_rows = [json.loads(line) for line in gzip.open(gz_path, "rt", encoding="utf-8")]

    u2_pass_keys: Set[Tuple[str, str, int, int]] = {
        (r["sym"], r["tf"], int(r["entry_open_ts"]), int(r["side"]))
        for r in all_rows
        if r["strat"] == "Combo_Base_10_U2_Wait3R"
    }

    cands = [
        r
        for r in all_rows
        if r["tf"] in ("30m", "60m")
        and r["sym"] in ("XAUUSD", "OILUSD")
        and r["strat"] in STRAT_SHORT
        and float(r["net_2t_r"]) <= -0.95
    ]

    selected: List[Dict[str, Any]] = []
    seen_bar_keys: Set[Tuple[str, str, int]] = set()
    used_j_by_cell: Dict[Tuple[str, str], List[int]] = {
        (sym, tf): [] for sym in ("XAUUSD", "OILUSD") for tf in ("30m", "60m")
    }

    for strat, sym, tf, quota in CELL_QUOTAS:
        pool = [
            r
            for r in cands
            if r["strat"] == strat
            and r["sym"] == sym
            and r["tf"] == tf
            and (r["sym"], r["tf"], int(r["entry_open_ts"])) not in seen_bar_keys
        ]
        if not pool:
            continue

        picked_locs: Set[str] = set()
        picked_sides: Set[int] = set()
        picked_u2: Set[bool] = set()

        for _ in range(quota):
            avail = [
                r
                for r in pool
                if (r["sym"], r["tf"], int(r["entry_open_ts"])) not in seen_bar_keys
                and all(abs(int(r["j_entry"]) - pj) >= 20 for pj in used_j_by_cell[(sym, tf)])
            ]
            if not avail:
                avail = [
                    r
                    for r in pool
                    if (r["sym"], r["tf"], int(r["entry_open_ts"])) not in seen_bar_keys
                ]
            if not avail:
                break

            def _rank(x: Dict[str, Any]) -> Tuple[int, int, int, int, float, int]:
                loc = str(x["entry_loc_2l"])
                sd = int(x["side"])
                in_u2 = (x["sym"], x["tf"], int(x["entry_open_ts"]), sd) in u2_pass_keys
                new_loc = 0 if (loc not in picked_locs) else 1
                new_side = 0 if (sd not in picked_sides) else 1
                new_u2 = 0 if (in_u2 not in picked_u2) else 1
                return (new_loc, new_side, new_u2, _loc_prio(loc), float(x["net_2t_r"]), int(x["entry_open_ts"]))

            avail.sort(key=_rank)
            chosen = avail[0]
            selected.append(chosen)
            seen_bar_keys.add((chosen["sym"], chosen["tf"], int(chosen["entry_open_ts"])))
            used_j_by_cell[(sym, tf)].append(int(chosen["j_entry"]))
            picked_locs.add(str(chosen["entry_loc_2l"]))
            picked_sides.add(int(chosen["side"]))
            picked_u2.add((chosen["sym"], chosen["tf"], int(chosen["entry_open_ts"]), int(chosen["side"])) in u2_pass_keys)

    assert len(selected) == 20, f"Expected 20 selected cards, got {len(selected)}"

    # Preload strictly vault-locked bars + engine hits to attach exact causal [t0, j] machine_pens
    locked_ctx: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for sym in ("XAUUSD", "OILUSD"):
        tick = float(m1.MT4_SPECS[sym]["tick"])
        cinfo = m1.make_mt4_cost_info(sym)
        for tf in ("30m", "60m"):
            bs, _, meta = m1.load_mt4_bars_locked(sym, tf)
            assert int(bs[-1]["time"]) <= m1.TS_2024_END, f"Vault lock violation on {sym} {tf}"
            tmap = {int(b["time"]): idx for idx, b in enumerate(bs)}
            o = np.array([float(b["open"]) for b in bs], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bs], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bs], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bs], dtype=np.float64)
            times = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            tf_sec = int(core.TF_SECONDS[tf])
            ctx = eng.precompute_engine_context(o, h, l, c, times, tf_sec=tf_sec, shift_p0=True)
            sc10 = eng.scan_series_dual_track(ctx, scale_key="10_20_35", min_j=0)

            prep = core.prepare_series(bs, include_long_mas=True)
            ch, _ = r147._prepare_full_ch(bs, prep)
            act20 = m3.r149.compute_active20_ratio(ch, tick)
            atr_arr = np.asarray(ch["atr"], dtype=float)

            hit_map_t1 = {(int(x["j"]), int(x["side"])): x for x in sc10["track1_b4"]}
            hit_map_t2 = {(int(x["j"]), int(x["side"])): x for x in sc10["track2_b5"]}

            locked_ctx[(sym, tf)] = {
                "bars": bs,
                "tmap": tmap,
                "tick": tick,
                "cinfo": cinfo,
                "act20": act20,
                "atr_arr": atr_arr,
                "hit_map_t1": hit_map_t1,
                "hit_map_t2": hit_map_t2,
            }

    signals: List[Dict[str, Any]] = []
    positions: List[Dict[str, Any]] = []

    for r in selected:
        sym = str(r["sym"])
        tf = str(r["tf"])
        side = int(r["side"])
        direction = "long" if side == 1 else "short"
        dir_cn = "多" if side == 1 else "空"
        lc = locked_ctx[(sym, tf)]
        bs = lc["bars"]
        tmap = lc["tmap"]
        tick = lc["tick"]
        cinfo = lc["cinfo"]
        off = TF_OFF[tf]
        e_ts = int(r["entry_open_ts"])
        ex_open_ts = int(r["exit_close_ts"]) - off

        assert e_ts <= m1.TS_2024_END, f"Selected card exceeds H3+C1 lock: {e_ts}"
        if e_ts not in tmap or ex_open_ts not in tmap:
            raise RuntimeError(f"Timestamp mismatch for {sym} {tf} e={e_ts} ex={ex_open_ts}")

        e_idx = tmap[e_ts]
        ex_idx = tmap[ex_open_ts]
        assert e_idx == int(r["j_entry"]), f"Index mismatch: {e_idx} != {r['j_entry']}"

        is_t1 = r["strat"].startswith("Track1_")
        hit = (lc["hit_map_t1"] if is_t1 else lc["hit_map_t2"]).get((e_idx, side))
        assert hit is not None, f"Engine scan hit not found for {sym} {tf} idx={e_idx} side={side}"

        t0_idx = int(hit["t0"])
        tpk_idx = int(hit["t_pk"])
        t0_ts = int(bs[t0_idx]["time"])
        s1_len = tpk_idx - t0_idx
        s2_len = e_idx - tpk_idx

        entry_p = float(bs[e_idx]["close"])
        risk = float(r["stop_ticks"]) * tick
        sl_p = (entry_p - risk) if side == 1 else (entry_p + risk)
        bars_held = max(1, ex_idx - e_idx)

        atr_v = float(lc["atr_arr"][e_idx])
        act_v = float(lc["act20"][e_idx])
        u2_pass = bool(m3._passes_gate("U_Gate2_2t", tf, risk, tick, atr_v, cinfo, act_v))
        cr_2t_pct = round(float(cinfo["pure_2t_price"]) / max(risk, 1e-12) * 100.0, 2)

        tag_short = STRAT_SHORT[r["strat"]]
        sid = f"MT4007_{tag_short}_{sym}_{tf}_{e_ts}_{direction}"
        dt_str = dt.datetime.fromtimestamp(e_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        u2_tag = "U2✅" if u2_pass else "U2❌"
        role = (
            f"[{tag_short}] {NAME_MAP[sym]} {tf} {dir_cn} | "
            f"{float(r['net_2t_r']):+.2f}R | {r['entry_loc_2l']} · {u2_tag}"
        )

        machine_pens = [
            {"period": 10, "start_time": t0_ts, "end_time": e_ts, "role": "pullback_end_evidence"},
            {"period": 20, "start_time": t0_ts, "end_time": e_ts, "role": "trend_context"},
            {"period": 35, "start_time": t0_ts, "end_time": e_ts, "role": "macro_carrier"},
        ]

        signals.append({
            "signal_id": sid,
            "symbol": sym,
            "contract_id": f"mt4:{sym}",
            "name": NAME_MAP[sym],
            "timeframe": tf,
            "micro_tf": tf,
            "macro_tf": tf,
            "signal_time": e_ts,
            "direction": direction,
            "pair_role": role,
            "entry_price": round(entry_p, 4),
            "sl_price": round(sl_p, 4),
            "risk_points": round(risk, 4),
            "tick_size": tick,
            "stop_ticks": float(r["stop_ticks"]),
            "highlight_mas": {"micro": [10, 20, 35]},
            "machine_pens": machine_pens,
            "strategy_id": r["strat"],
            "metrics": {
                "strategy_id": r["strat"],
                "track": tag_short,
                "triad": "10/20/35",
                "trigger_utc": dt_str,
                "net_2t_r": float(r["net_2t_r"]),
                "net_harsh_r": float(r["net_harsh_r"]),
                "mfe_r": float(r["mfe_r"]),
                "stop_ticks": float(r["stop_ticks"]),
                "stop_atr": float(r["stop_atr"]),
                "cr_2t_pct": cr_2t_pct,
                "act20": round(act_v, 3),
                "u_gate2_passed": u2_pass,
                "s1_len": int(s1_len),
                "s2_len": int(s2_len),
                "river_state": str(r["river_state"]),
                "entry_loc_2l": str(r["entry_loc_2l"]),
            },
        })
        positions.append({
            "signal_id": sid,
            "_status": "closed",
            "entry_price": round(entry_p, 4),
            "sl_price": round(sl_p, 4),
            "risk_points": round(risk, 4),
            "exit_time": ex_open_ts,
            "bars_held": int(bars_held),
            "ret_2t_r": float(r["net_2t_r"]),
            "ret_r": float(r["net_2t_r"]),
            "exit_reason": f"MT4_007 {float(r['net_2t_r']):+.2f}R ({r['entry_loc_2l']} | {u2_tag})",
        })

    payload = {
        "queue_id": QUEUE_ID,
        "title": "MT4-007 10/20/35 黄金原油 30m/60m 亏单形态复盘（20例 · H3+C1）",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "MT4-007 H3+C1 (2023-2024) XAUUSD & OILUSD 30m/60m representative losing trades for Track1_B4_10 & Track2_b5_10 (Stop8t Wait3R).",
        "signals": signals,
        "positions": positions,
    }

    QUEUES_DIR.mkdir(parents=True, exist_ok=True)
    out_queue = QUEUES_DIR / f"{QUEUE_ID}.json"
    out_copy = RUN_DIR / f"workbench_queue_{QUEUE_ID}.json"
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    out_queue.write_text(text, encoding="utf-8")
    out_copy.write_text(text, encoding="utf-8")

    # Verify via Workbench ModelReview
    store = mr_mod.ModelReview(PROJECT_ROOT, PROJECT_ROOT / "strategy-research-v2")
    q_list = store.list_research_queues()["queues"]
    assert any(q["id"] == QUEUE_ID and q["count"] == len(signals) for q in q_list), "Queue missing in list_research_queues"
    cards_res = store.research_queue_cards(QUEUE_ID)
    assert len(cards_res["cards"]) == len(signals), "Card count mismatch"

    for idx_chk in (0, len(signals) // 2, len(signals) - 1):
        c_chk = store.research_queue_card(QUEUE_ID, cards_res["cards"][idx_chk]["id"])
        assert len(c_chk["datasets"]["micro"]["bars"]) > 0
        assert len(c_chk["event"]["machine_pens"]) == 3

    print(f"[MT4-007 Queue] Wrote & verified {len(signals)} cards -> {out_queue}")
    for i, c in enumerate(cards_res["cards"], 1):
        sig = next(x for x in signals if x["signal_id"] == c["id"])
        mt = sig["metrics"]
        print(
            f"  #{i:02d} {c['symbol']:6s} {c['micro_tf']:3s} {c['direction']:5s} "
            f"{mt['track']:12s} {mt['trigger_utc']} "
            f"R={mt['net_2t_r']:+.2f} MFE={mt['mfe_r']:.2f} "
            f"stop={mt['stop_ticks']:.1f}t({mt['stop_atr']:.2f}ATR) "
            f"cr={mt['cr_2t_pct']:.1f}% U2={mt['u_gate2_passed']} "
            f"s1/s2={mt['s1_len']}/{mt['s2_len']} {mt['entry_loc_2l']}"
        )


if __name__ == "__main__":
    main()
