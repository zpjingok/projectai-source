#!/usr/bin/env python3
"""
Build Workbench Research Queue (`图形识别` / `research_queues`) for MT4-006
representative big-loss trades on 30m & 60m (XAUUSD & OILUSD, H3+C1).

Outputs:
  - strategy-research-v2/MR-模型复盘/research_queues/mt4_006_30m_60m_big_losses.json
  - <MT4-006 run dir>/workbench_queue_mt4_006_30m_60m_big_losses.json
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
QUEUES_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘" / "research_queues"

for p in (PROJECT_ROOT, RESEARCH_UI_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import model_review as mr_mod  # noqa: E402
import model_review_engine as mre  # noqa: E402

QUEUE_ID = "mt4_006_30m_60m_big_losses"
TICK_MAP = {"XAUUSD": 0.10, "OILUSD": 0.015}
NAME_MAP = {"XAUUSD": "黄金", "OILUSD": "原油"}
TF_OFF = {"30m": 1800, "60m": 3600}
STRAT_SHORT = {
    "F3_Clean_Stop8t_Wait3R": "F3_Clean(Wait3R)",
    "F4v2_Clean_Stop8t_StepBE": "F4v2_Clean(StepBE)",
}


def main() -> None:
    gz_path = RUN_DIR / "trades_mt4_006.jsonl.gz"
    all_rows = [json.loads(line) for line in gzip.open(gz_path, "rt", encoding="utf-8")]
    cands = [
        r
        for r in all_rows
        if r["tf"] in ("30m", "60m")
        and r["sym"] in ("XAUUSD", "OILUSD")
        and r["strat"] in ("F3_Clean_Stop8t_Wait3R", "F4v2_Clean_Stop8t_StepBE")
        and float(r["net_2t_r"]) <= -0.95
    ]

    # Pick 2 distinct representative big-loss trades per (strat, sym, tf) = 16 total:
    # Slot 1: absolute worst loss in cell; Slot 2: worst loss from a complementary D-70 location or opposite side.
    selected: List[Dict[str, Any]] = []
    seen_bar_keys = set()

    for strat in ("F3_Clean_Stop8t_Wait3R", "F4v2_Clean_Stop8t_StepBE"):
        for sym in ("XAUUSD", "OILUSD"):
            for tf in ("30m", "60m"):
                pool = [
                    r
                    for r in cands
                    if r["strat"] == strat
                    and r["sym"] == sym
                    and r["tf"] == tf
                    and (r["sym"], r["tf"], int(r["entry_open_ts"])) not in seen_bar_keys
                ]
                pool.sort(key=lambda x: (float(x["net_2t_r"]), int(x["entry_open_ts"])))
                if not pool:
                    continue
                first = pool[0]
                selected.append(first)
                seen_bar_keys.add((first["sym"], first["tf"], int(first["entry_open_ts"])))

                # Pick second trade maximizing contrast (different entry_loc_2l or opposite side)
                rest = [
                    r
                    for r in pool[1:]
                    if (r["sym"], r["tf"], int(r["entry_open_ts"])) not in seen_bar_keys
                ]
                if rest:
                    rest.sort(
                        key=lambda x: (
                            0 if (x["entry_loc_2l"] != first["entry_loc_2l"] and int(x["side"]) != int(first["side"])) else (
                                1 if x["entry_loc_2l"] != first["entry_loc_2l"] else (
                                    2 if int(x["side"]) != int(first["side"]) else 3
                                )
                            ),
                            float(x["net_2t_r"]),
                        )
                    )
                    second = rest[0]
                    selected.append(second)
                    seen_bar_keys.add((second["sym"], second["tf"], int(second["entry_open_ts"])))

    # Preload complete bars for exact entry/exit price & index alignment
    bars_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], Dict[int, int]]] = {}
    for sym in ("XAUUSD", "OILUSD"):
        for tf in ("30m", "60m"):
            bs = mre.complete_bars(str(PROJECT_ROOT), sym, tf, f"mt4:{sym}")["bars"]
            tmap = {int(b["time"]): idx for idx, b in enumerate(bs)}
            bars_cache[(sym, tf)] = (bs, tmap)

    signals: List[Dict[str, Any]] = []
    positions: List[Dict[str, Any]] = []

    for r in selected:
        sym = r["sym"]
        tf = r["tf"]
        side = int(r["side"])
        direction = "long" if side == 1 else "short"
        dir_cn = "多" if side == 1 else "空"
        tick = TICK_MAP[sym]
        off = TF_OFF[tf]
        e_ts = int(r["entry_open_ts"])
        ex_open_ts = int(r["exit_close_ts"]) - off

        bs, tmap = bars_cache[(sym, tf)]
        if e_ts not in tmap or ex_open_ts not in tmap:
            raise RuntimeError(f"Timestamp mismatch for {sym} {tf} e={e_ts} ex={ex_open_ts}")
        e_idx = tmap[e_ts]
        ex_idx = tmap[ex_open_ts]
        entry_p = float(bs[e_idx]["close"])
        risk = float(r["stop_ticks"]) * tick
        sl_p = (entry_p - risk) if side == 1 else (entry_p + risk)
        bars_held = max(1, ex_idx - e_idx)

        sid = f"MT4006_{r['strat'].split('_')[0]}_{sym}_{tf}_{e_ts}_{direction}"
        dt_str = dt.datetime.fromtimestamp(e_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        role = (
            f"[{STRAT_SHORT[r['strat']]}] {NAME_MAP[sym]} {tf} {dir_cn} | "
            f"{float(r['net_2t_r']):+.2f}R | {r['entry_loc_2l']} · {r['river_state']}"
        )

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
            "highlight_mas": {"micro": [5, 10, 20, 35, 120]},
            "strategy_id": r["strat"],
            "metrics": {
                "strategy_id": r["strat"],
                "triad": "10-20-35",
                "trigger_utc": dt_str,
                "net_2t_r": float(r["net_2t_r"]),
                "net_harsh_r": float(r["net_harsh_r"]),
                "mfe_r": float(r["mfe_r"]),
                "stop_ticks": float(r["stop_ticks"]),
                "stop_atr": float(r["stop_atr"]),
                "river_state": r["river_state"],
                "entry_loc_2l": r["entry_loc_2l"],
                "note": r.get("note", ""),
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
            "exit_reason": f"MT4_006 {float(r['net_2t_r']):+.2f}R ({r['entry_loc_2l']})",
        })

    payload = {
        "queue_id": QUEUE_ID,
        "title": "MT4-006 30m/60m 老鸭头大亏样本诊断（16例）",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "MT4-006 H3+C1 (2023-2024) XAUUSD & OILUSD 30m/60m big-loss sample gallery for F3_Clean(Wait3R) & F4v2_Clean(StepBE).",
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
    assert any(q["id"] == QUEUE_ID and q["count"] == len(signals) for q in q_list), "Queue missing from list_research_queues"
    cards_res = store.research_queue_cards(QUEUE_ID)
    assert len(cards_res["cards"]) == len(signals), "Card count mismatch"
    # Spot-check loading first and last card (freeze + dataset alignment)
    c0 = store.research_queue_card(QUEUE_ID, cards_res["cards"][0]["id"])
    c_last = store.research_queue_card(QUEUE_ID, cards_res["cards"][-1]["id"])
    assert len(c0["datasets"]["micro"]["bars"]) > 0 and len(c_last["datasets"]["micro"]["bars"]) > 0

    print(f"[MT4-006 Queue] Wrote {len(signals)} cards -> {out_queue}")
    for i, c in enumerate(cards_res["cards"], 1):
        sig = next(x for x in signals if x["signal_id"] == c["id"])
        print(
            f"  #{i:02d} {c['symbol']:6s} {c['micro_tf']:3s} {c['direction']:5s} "
            f"{sig['strategy_id']:24s} {sig['metrics']['trigger_utc']} "
            f"R={sig['metrics']['net_2t_r']:+.2f} MFE={sig['metrics']['mfe_r']:.2f} "
            f"{sig['metrics']['entry_loc_2l']} | {sig['metrics']['river_state']}"
        )


if __name__ == "__main__":
    main()
