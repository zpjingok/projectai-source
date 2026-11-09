"""Run 43 — Model Review page mockup v4 (not a backtest).

Builds one offline HTML (model_review_mockup.html) for ZPJ to look at before
anything is built in the workbench. v4 (2026-11-08) merges the live signal
review (实时信号复盘) into Model Review:

- Source "Live" = the V1 live monitor's own signals and paper ledger
  (live_monitor/state). Entry / stop / exit / R on a card are the ledger's
  numbers, not a re-implementation. The ledger is re-simulated here with the
  same run 43 code only as a consistency check (printed, and noted in the page).
- Source "History" = raw run 43 engine signals (S4B_pure_sync + F2_anti_chop)
  from before the live ledger starts, exits by the same run 43 X1_mfe_decel.
- Source "Batches" = a few of ZPJ's own STR-V2-0012 entries (single-timeframe
  samples), to show how a one-timeframe card looks (reference macro on top).
- Gate strips = run 43's own entry layers evaluated on every micro bar up to the
  trigger (pass / fail), with the same thresholds as generate_clean_signals.
- Re-marked entries are scored with run 43's simulate_single_exit_trajectory
  (X1_mfe_decel, hold 48) for every bar, precomputed here; the page only looks
  the numbers up.

The run 43 engine is loaded read-only through live_monitor/run_strategy_adapter.py,
the same path the live monitor uses.

cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/make_mockup.py
"""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

RUN_DIR = Path(__file__).resolve().parent
PROJECT = RUN_DIR.parents[2]
sys.path.insert(0, str(PROJECT / "research-ui"))
sys.path.insert(0, str(PROJECT / "live_monitor"))
import data_adapter  # noqa: E402
import run_strategy_adapter as rsa  # noqa: E402
from model_review import card_id_for  # noqa: E402  (same card id the workbench uses, for the "open in workbench" links)

SH = timezone(timedelta(hours=8))
TF_SEC = rsa.TF_SECONDS
STATE = PROJECT / "live_monitor" / "state"
CFG = json.loads((PROJECT / "live_monitor" / "config.json").read_text(encoding="utf-8"))
ENG = CFG["strategy_engine"]
RUN_MOD, RUN_PATH = rsa.load_run_module(ENG["run"])
EXIT_MODE, HOLD_MAX = ENG["exit_mode"], int(ENG["hold_bars_max"])

# Display MAs = the workbench's MAS (static/app.js), computed from closes like the workbench does.
MAS = [(3, "#6D7C95"), (5, "#3699B5"), (10, "#000000"), (20, "#E52DB7"), (35, "#FF5400"), (50, "#C9DDC5"),
       (60, "#2D871B"), (120, "#D2D2F4"), (168, "#5252EA"), (300, "#DD0916"), (600, "#F0949A")]
MICRO_BEFORE, MICRO_AFTER, MACRO_BEFORE = 200, 60, 120
LIVE_DAYS = 3          # live cards embedded with charts (stats use the whole ledger)
REFERENCE_TF = {"5m": ["30m", "15m"], "10m": ["60m", "30m"], "15m": ["60m", "120m"], "30m": ["120m", "240m"],
                "60m": ["240m", "1d"], "120m": ["1d", "240m"], "240m": ["1d"]}
GATES = [
    ("env", "Macro trend", "大周期环境", "MA20 vs MA35 on the trade side, MA35 not turning back (3 bars)"),
    ("f0", "Macro slope / curvature", "大周期斜率曲率", "MA20 slope > 0.05 ATR, curvature ≥ −0.15, fan ≤ 3.5, accel ≤ 1.2"),
    ("f1", "MA20/35/60 order", "三线顺序", "MA20 > MA35 > MA60 (mirror for shorts), MA60 5-bar slope ≥ −0.05"),
    ("f2", "Anti-chop", "防横盘", "fan |MA20−MA60| ≥ 0.45 ATR and MA10/MA20 crosses in 15 bars ≤ 1"),
    ("s1", "Bounded pullback zone", "有界回踩带", "touches macro MA5/10/20 band, close on the trend side of macro MA35, ≤ 0.5 ATR past it"),
    ("s3", "Sweet spot", "甜区", "signed (close−MA20)/ATR in [−0.3, 1.2] and (close−MA10)/ATR ≤ 1.0"),
    ("conv", "MA3/5/10 converged", "均线收敛", "max−min of MA3/5/10 ≤ 0.8 ATR"),
    ("sync", "Multi-MA sync turn", "多均线同步拐头", "≥ 2 of MA3/5/10/20 bend up from a trough within 3 bars, MA3 rising, MA5 not falling"),
    ("kbar", "Trigger bar", "触发K", "close beyond open and beyond MA5 in the trade direction"),
]
EXIT_CN = {"sl_normal": ["Stop hit", "触及止损/锁利线"], "sl_gap": ["Gap stop", "跳空止损"],
           "sl_intrabar_retrace": ["Same-bar pullback exit", "柱内回撤平仓"], "mfe_decel_exit": ["MFE stall exit", "MFE 峰值减速止盈"],
           "trailing_profit_stop": ["Trailing profit stop", "移动锁利"], "time": ["Held max bars", "持满最长根数"],
           "open": ["Still open", "持仓中"]}
TICKS = {sym: tick for sym, _n, tick in RUN_MOD.UNIVERSE_INSTRUMENTS}

_cache: dict = {}


def fmt(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M")  # bar times are Beijing wall-clock stored as UTC


def load(symbol, tf, contract_id=None):
    key = (symbol, tf)
    if key not in _cache:
        try:
            raw = data_adapter.bars(PROJECT, symbol, tf, contract_id=contract_id or "tianqin:" + symbol, copy_result=False)["bars"]
        except Exception:
            raw = []
        rows = [b for b in raw if b.get("is_complete", True)]
        closes = [float(b["close"]) for b in rows]
        mas = {}
        for p, _c in MAS:
            out, s = [], 0.0
            for k, c in enumerate(closes):
                s += c
                if k >= p:
                    s -= closes[k - p]
                out.append(round(s / p, 4) if k >= p - 1 else None)
            mas[p] = out
        _cache[key] = {"rows": rows, "ma": mas, "times": [int(b["time"]) for b in rows]}
    return _cache[key]


def index_at(times, t):
    lo, hi = 0, len(times) - 1
    while lo <= hi:
        m = (lo + hi) // 2
        if times[m] == t:
            return m
        if times[m] < t:
            lo = m + 1
        else:
            hi = m - 1
    return None


def last_closed(times, sec, decision):
    j = None
    for k in range(len(times) - 1, -1, -1):
        if times[k] + sec <= decision:
            j = k
            break
    return j


def pack(series, lo, hi):
    rows = series["rows"][lo:hi]
    return {"bars": [[int(b["time"]), b["open"], b["high"], b["low"], b["close"]] for b in rows],
            "ma": {str(p): series["ma"][p][lo:hi] for p, _c in MAS}}


class Engine:
    """run 43 prep for one (macro, micro) pair, the way run_strategy_adapter builds it."""

    def __init__(self, symbol, macro_tf, micro_tf):
        self.micro = load(symbol, micro_tf)
        self.macro = load(symbol, macro_tf)
        self.exec_macro, self.map = rsa.build_macro_to_micro_map(self.macro["rows"], self.micro["rows"], macro_tf)
        self.pM = RUN_MOD.prepare_series(self.exec_macro)
        self.pm = RUN_MOD.prepare_series(self.micro["rows"])
        self.T_of = {}
        for T, idxs in self.map.items():
            for i in idxs:
                self.T_of[i] = T - 1          # micro bars inside macro bar T use macro values at T-1
        self.tick = TICKS.get(symbol.replace("KQ.i@", ""), 1.0)

    def gates(self, i, side):
        M, A = self.pM["M"], self.pM["A"]
        Mm, Am = self.pm["M"], self.pm["A"]
        O, H, L, C = self.pm["O"], self.pm["H"], self.pm["L"], self.pm["C"]
        T = self.T_of.get(i)
        g = {k: None for k, *_ in GATES}
        raw = {}
        if T is None or T < 60 or not A[T] or A[T] <= 0 or any(M[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            return g, raw
        at = A[T]
        m5, m10, m20, m35, m60 = M[5][T], M[10][T], M[20][T], M[35][T], M[60][T]
        g["env"] = bool((m20 < m35 and m35 <= M[35][T - 3]) if side < 0 else (m20 > m35 and m35 >= M[35][T - 3]))
        slope = (m20 - M[20][T - 2]) / at
        curv = slope - (M[20][T - 2] - M[20][T - 4]) / at
        fan = abs(m20 - m60) / at
        d5r = (m20 - M[20][T - 5]) / at if T >= 10 and M[20][T - 5] is not None else slope
        d5p = (M[20][T - 5] - M[20][T - 10]) / at if T >= 10 and M[20][T - 10] is not None else slope
        accel = abs(d5r - d5p)
        if side > 0:
            g["f0"] = not (slope <= 0.05 or curv < -0.15 or fan > 3.5 or accel > 1.2)
        else:
            g["f0"] = not (slope >= -0.05 or curv > 0.15 or fan > 3.5 or accel > 1.2)
        raw.update(macro_slope=round(slope, 3), macro_curv=round(curv, 3), fan=round(fan, 3), accel=round(accel, 3))
        if M[60][T - 5] is not None:
            s60 = side * (m60 - M[60][T - 5]) / at
            order = (m20 > m35 > m60) if side > 0 else (m20 < m35 < m60)
            g["f1"] = bool(order and s60 >= -0.05)
            raw.update(ma_order=order, ma60_slope=round(s60, 3))
        cross = 0
        for k in range(max(1, T - 14), T + 1):
            dc, dp = M[10][k] - M[20][k], M[10][k - 1] - M[20][k - 1]
            if dc * dp <= 0 and (abs(dc) > 1e-9 or abs(dp) > 1e-9):
                cross += 1
        g["f2"] = bool(fan >= 0.45 and cross < 2)
        raw.update(crosses_15=cross)
        am = Am[i]
        if not self.pm["valid"][i] or i < 25 or not am or am <= 0 or any(Mm[p][i] is None for p in (3, 5, 10, 20)):
            return g, raw
        om, hm, lm, cm = O[i], H[i], L[i], C[i]
        if hm - lm <= 0:
            return g, raw
        m3m, m5m, m10m, m20m = Mm[3][i], Mm[5][i], Mm[10][i], Mm[20][i]
        if side < 0:
            touch = (hm >= m5 - 0.2 * at) or (hm >= m10 - 0.2 * at) or (hm >= m20 - 0.4 * at)
            g["s1"] = bool(touch and cm <= m35 and hm <= m35 + 0.5 * at)
        else:
            touch = (lm <= m5 + 0.2 * at) or (lm <= m10 + 0.2 * at) or (lm <= m20 + 0.4 * at)
            g["s1"] = bool(touch and cm >= m35 and lm >= m35 - 0.5 * at)
        d20, d10 = side * (cm - m20m) / am, side * (cm - m10m) / am
        g["s3"] = bool(-0.3 <= d20 <= 1.2 and d10 <= 1.0)
        spread = (max(m3m, m5m, m10m) - min(m3m, m5m, m10m)) / am
        g["conv"] = bool(spread <= 0.8)
        g["sync"] = bool(RUN_MOD.check_true_turn_sync(Mm, i, side))
        g["kbar"] = bool((cm < om and cm < m5m) if side < 0 else (cm > om and cm > m5m))
        raw.update(sweet_m20=round(d20, 3), sweet_m10=round(d10, 3), spread_ma3_10=round(spread, 3))
        return g, raw

    def entry_risk(self, i, side):
        H, L, C, A = self.pm["H"], self.pm["L"], self.pm["C"], self.pm["A"]
        sl = (max(H[i], H[i - 1]) + self.tick) if side < 0 else (min(L[i], L[i - 1]) - self.tick)
        risk = abs(C[i] - sl)
        if A[i] and risk < 0.5 * A[i]:
            risk = 0.5 * A[i]
        return C[i], risk

    def simulate(self, i, side):
        entry, risk = self.entry_risk(i, side)
        tr = {"side": side, "entry_idx": i, "entry_ts": self.micro["times"][i], "entry_p": entry, "risk": risk}
        st = RUN_MOD.simulate_single_exit_trajectory(tr, self.pm, HOLD_MAX, EXIT_MODE)
        return entry, risk, st


def build_card(source, symbol, name, micro_tf, macro_list, side, i, extra):
    """macro_list: [(tf, role)] — role 'trigger' (a pair that fired) or 'reference'."""
    eng = Engine(symbol, macro_list[0][0], micro_tf)
    mic = eng.micro
    n = len(mic["rows"])
    lo, hi = max(0, i - MICRO_BEFORE + 1), min(n, i + 1 + MICRO_AFTER)
    t_i = mic["times"][i]
    decision = t_i + TF_SEC[micro_tf]
    gates = {k: [] for k, *_ in GATES}
    for k in range(lo, i + 1):
        g, _r = eng.gates(k, side)
        for key in gates:
            gates[key].append(None if g[key] is None else int(g[key]))
    g_at, raw_at = eng.gates(i, side)
    # Re-marked entry lookup: run 43 exits for an entry at every bar from lo+2 to the window end.
    remark = []
    for k in range(lo, hi):
        if k < 2 or k >= n - 1:
            remark.append(None)
            continue
        e, risk, st = eng.simulate(k, side)
        # [exit index in window, exit price, R, reason, initial stop, risk] (single-leg X1: exit = entry + side * pnl)
        remark.append([st["exit_idx"] - lo, round(e + side * st["pnl"], 4), round(st["ret_r"], 3), st["exit_reason"],
                       round(e - side * risk, 4), round(risk, 4)])
    macros = []
    last_micro_close = mic["times"][hi - 1] + TF_SEC[micro_tf]
    for tf, role in macro_list:
        ser = load(symbol, tf)
        if not ser["rows"]:
            continue
        j = last_closed(ser["times"], TF_SEC[tf], decision)
        if j is None or j < 30:
            continue
        mlo = max(0, j - MACRO_BEFORE + 1)
        mhi = j + 1
        while mhi < len(ser["times"]) and ser["times"][mhi] < last_micro_close:
            mhi += 1
        macros.append({"tf": tf, "sec": TF_SEC[tf], "role": role, "last_closed": j - mlo, **pack(ser, mlo, mhi)})
    card = {
        "id": f"{source}:{symbol}:{micro_tf}:{t_i}:{side}", "source": source, "symbol": symbol, "name": name,
        "direction": side, "micro_tf": micro_tf, "tick": eng.tick, "decision_time": decision,
        "trigger_label": fmt(t_i), "date": fmt(t_i)[:10],
        "micro": {"tf": micro_tf, "sec": TF_SEC[micro_tf], "trig": i - lo, **pack(mic, lo, hi)},
        "macros": macros, "gate_macro": macro_list[0][0], "gates": gates, "gates_at": g_at, "raw_at": raw_at, "remark": remark,
    }
    card.update(extra(eng, lo, hi) if callable(extra) else extra)
    return card, eng, lo


def ledger_rows():
    pos = json.loads((STATE / "positions.json").read_text(encoding="utf-8"))
    raw_open = pos.get("open_positions") or []
    rows = list(raw_open.values()) if isinstance(raw_open, dict) else list(raw_open)
    rows += list(pos.get("closed_positions") or [])
    return rows


def live_cards(ledger):
    sigs = json.loads((STATE / "signals_index.json").read_text(encoding="utf-8"))["signals"]
    by_sig = {p["signal_id"]: p for p in ledger}
    events = defaultdict(list)
    for s in sigs:
        side = 1 if s["direction"] == "long" else -1
        events[(s["symbol"], s["micro_tf"], int(s["signal_time"]), side)].append(s)
    dates = sorted({fmt(k[2])[:10] for k in events}, reverse=True)[:LIVE_DAYS]
    cards, checks = [], {"compared": 0, "same_R": 0, "diffs": []}
    for (symbol, micro_tf, t, side), group in sorted(events.items(), key=lambda kv: -kv[0][2]):
        if fmt(t)[:10] not in dates:
            continue
        mic = load(symbol, micro_tf)
        i = index_at(mic["times"], t)
        if i is None:
            print("live: bar not in local data", symbol, micro_tf, fmt(t))
            continue
        group = sorted(group, key=lambda s: TF_SEC[s["macro_tf"]])
        macro_list = [(s["macro_tf"], "trigger") for s in group]
        pairs = []
        for s in group:
            p = by_sig.get(s["signal_id"])
            pairs.append({"macro_tf": s["macro_tf"], "role_cn": s.get("pair_role", ""), "signal_id": s["signal_id"],
                          "in_ledger": p is not None})
        led = next((by_sig[s["signal_id"]] for s in group if s["signal_id"] in by_sig), None)

        def extra(eng, lo, hi, led=led, side=side, i=i, symbol=symbol, pairs=pairs, group=group):
            out = {"pairs": pairs, "machine_pens": [], "ledger_id": led["position_id"] if led else None,
                   "wb_id": card_id_for(symbol, micro_tf, eng.micro["times"][i], "long" if side > 0 else "short")}
            hl = group[0].get("highlight_mas") or {}
            st_i, bg_i = max(lo, i - 8), max(lo, i - 25)
            for p in hl.get("sync_turning", []):
                out["machine_pens"].append({"chart": "micro", "period": p, "a": eng.micro["times"][st_i], "b": eng.micro["times"][i], "role": "pullback_end_evidence"})
            for p in hl.get("trend_backbone", []):
                out["machine_pens"].append({"chart": "micro", "period": p, "a": eng.micro["times"][bg_i], "b": eng.micro["times"][i], "role": "trend_context"})
            if led:
                open_ = str(led.get("status")).upper() == "OPEN"
                exit_t = led.get("exit_time") if not open_ else led.get("last_bar_time")
                xi = index_at(eng.micro["times"], int(exit_t)) if exit_t else None
                out["model"] = {"entry": led["entry_price"], "stop0": led["sl_price"], "risk": led["risk_points"],
                                "exit_i": (xi - lo) if xi is not None else None, "exit_p": led.get("exit_price") if not open_ else led.get("current_price"),
                                "R": led.get("ret_r"), "reason": "open" if open_ else led.get("exit_reason"), "held": led.get("bars_held"),
                                "status": "open" if open_ else "closed", "source": "ledger"}
                e, risk, st = eng.simulate(i, side)
                checks["compared"] += 1
                if not open_ and abs(st["ret_r"] - float(led.get("ret_r") or 0)) < 0.02:
                    checks["same_R"] += 1
                elif not open_:
                    checks["diffs"].append(f"{symbol} {micro_tf} {fmt(i and eng.micro['times'][i])} ledger {led.get('ret_r')} vs resim {round(st['ret_r'], 3)}")
            else:
                e, risk, st = eng.simulate(i, side)
                out["model"] = {"entry": e, "stop0": e - side * risk, "risk": risk, "exit_i": st["exit_idx"] - lo, "exit_p": None,
                                "R": round(st["ret_r"], 3), "reason": st["exit_reason"], "held": st["exit_idx"] - i, "status": "closed",
                                "source": "resim (not in ledger: Safe_Pyramiding rejected)"}
            return out

        card, _eng, _lo = build_card("live", symbol, group[0].get("name", symbol), micro_tf, macro_list, side, i, extra)
        cards.append(card)
    return cards, checks


def history_cards(cutoff_ts):
    picks = [("KQ.i@DCE.p", "棕榈油加权指数", "60m", "10m"), ("KQ.i@CZCE.SA", "纯碱加权指数", "60m", "15m"),
             ("KQ.i@GFEX.lc", "碳酸锂加权指数", "120m", "30m"), ("KQ.i@SHFE.ni", "沪镍加权指数", "120m", "10m")]
    rng = random.Random(43)
    cards = []
    for symbol, name, mtf, utf in picks:
        eng = Engine(symbol, mtf, utf)
        sigs = RUN_MOD.generate_clean_signals(eng.pM, eng.pm, eng.exec_macro, eng.micro["rows"], eng.map,
                                              ENG["entry_mode"], ENG["sideways_filter"], eng.tick)
        sigs = [s for s in sigs if s["entry_ts"] < cutoff_ts and MICRO_BEFORE < s["entry_idx"] < len(eng.micro["rows"]) - MICRO_AFTER]
        for s in rng.sample(sigs, min(2, len(sigs))):
            i, side = s["entry_idx"], s["side"]

            def extra(eng, lo, hi, i=i, side=side):
                e, risk, st = eng.simulate(i, side)
                return {"pairs": [{"macro_tf": mtf, "role_cn": "", "signal_id": None, "in_ledger": False}], "machine_pens": [],
                        "model": {"entry": e, "stop0": e - side * risk, "risk": risk, "exit_i": st["exit_idx"] - lo, "exit_p": None,
                                  "R": round(st["ret_r"], 3), "reason": st["exit_reason"], "held": st["exit_idx"] - i,
                                  "status": "closed", "source": "run engine (from live_monitor config), raw signal (no position filter)"}}

            card, _e, _l = build_card("hist", symbol, name, utf, [(mtf, "trigger")], side, i, extra)
            cards.append(card)
    return cards


def batch_cards():
    root = PROJECT / "strategy-research-v2"
    sdir = next(root.glob("STR-V2-0012*")) / "系统记录" / "samples"
    samples = []
    for f in sorted(sdir.glob("S-*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("deleted") or not d.get("main_judgment_time") or d.get("timeframe") not in REFERENCE_TF:
            continue
        if not str(d.get("contract_id", "")).startswith("tianqin:KQ.i@"):
            continue
        samples.append(d)
    rng = random.Random(12)
    cards = []
    for d in rng.sample(samples, min(12, len(samples))):
        if len(cards) >= 3:
            break
        symbol, tf = d["contract_id"].split(":", 1)[1], d["timeframe"]
        mic = load(symbol, tf)
        i = index_at(mic["times"], int(d["main_judgment_time"]))
        if i is None or i < MICRO_BEFORE or i > len(mic["times"]) - 10:
            continue
        side = 1 if d.get("direction") == "long" else -1
        refs = [(t, "reference") for t in REFERENCE_TF[tf] if load(symbol, t)["rows"]]
        if not refs:
            continue

        def extra(eng, lo, hi, i=i, side=side, d=d):
            e, risk, st = eng.simulate(i, side)
            old = [{"chart": "micro", "period": s["period"], "a": s["start_time"], "b": s["end_time"], "role": s.get("semantic_role")}
                   for s in d.get("ma_segments") or []]
            return {"pairs": [], "machine_pens": [], "your_old_pens": old, "sample_id": d["id"],
                    "model": {"entry": e, "stop0": e - side * risk, "risk": risk, "exit_i": st["exit_idx"] - lo, "exit_p": None,
                              "R": round(st["ret_r"], 3), "reason": st["exit_reason"], "held": st["exit_idx"] - i,
                              "status": "closed", "source": "run engine exits from your 回调结束点 bar"}}

        name = d["contract_id"].split("@")[-1]
        card, _e, _l = build_card("batch", symbol, f"STR-V2-0012 {d['id']} · {name}", tf, refs, side, i, extra)
        cards.append(card)
    return cards


def main():
    ledger = ledger_rows()
    live, checks = live_cards(ledger)
    first_live = min(int(p["signal_time"]) for p in ledger)
    hist = history_cards(first_live)
    batch = batch_cards()
    led_rows = []
    for p in ledger:
        side = 1 if p["direction"] == "long" else -1
        ev = f"live:{p['symbol']}:{p['timeframe']}:{int(p['signal_time'])}:{side}"
        open_ = str(p.get("status")).upper() == "OPEN"
        led_rows.append({"id": p["position_id"], "card": ev, "wb_id": card_id_for(p["symbol"], p["timeframe"], int(p["signal_time"]), p["direction"]),
                         "symbol": p["symbol"], "name": p.get("name", ""),
                         "tf": p["timeframe"], "macro_tf": p.get("macro_tf"), "pair": f"{p.get('macro_tf')}→{p['timeframe']}",
                         "dir": side, "entry_t": int(p["signal_time"]), "exit_t": int(p.get("exit_time") or 0) or None,
                         "R": p.get("ret_r"), "reason": "open" if open_ else p.get("exit_reason"), "status": "open" if open_ else "closed",
                         "held": p.get("bars_held")})
    hb = json.loads((STATE / "heartbeat.json").read_text(encoding="utf-8"))
    n_open = sum(1 for c in live if c.get("model", {}).get("status") == "open")
    data = {
        "generated": datetime.now(SH).strftime("%Y-%m-%d %H:%M"),
        "colors": {str(p): c for p, c in MAS},
        "gates": [list(g) for g in GATES],
        "exit_names": EXIT_CN,
        "version": {"id": "run43_live", "label": f"{RUN_PATH.parent.name} · {ENG['entry_mode']} + {ENG['sideways_filter']} + {ENG['exit_mode']} + {ENG['position_mode']}"},
        "live_meta": {"updated": str(hb.get("updated_at", ""))[:16].replace("T", " "), "total_signals": len(json.loads((STATE / "signals_index.json").read_text(encoding="utf-8"))["signals"]),
                      "embedded_days": LIVE_DAYS, "ledger_check": {"closed": checks["compared"] - n_open, "same_R": checks["same_R"]}},
        "cards": live + hist + batch,
        "ledger": led_rows,
    }
    template = (RUN_DIR / "template.html").read_text(encoding="utf-8")
    html = template.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    (RUN_DIR / "model_review_mockup.html").write_text(html, encoding="utf-8")
    print(f"live cards {len(live)} · history {len(hist)} · batch {len(batch)} · ledger rows {len(led_rows)}")
    print(f"ledger check: {checks['same_R']}/{checks['compared'] - n_open} closed live trades match a re-simulation with the same engine within 0.02R ({n_open} still open)")
    for line in checks["diffs"][:10]:
        print("  diff:", line)
    for src in ("live", "hist"):
        cs = [c for c in data["cards"] if c["source"] == src]
        ok = sum(1 for c in cs if all(c["gates_at"].get(k) for k, *_ in GATES))
        print(f"gate check {src}: {ok}/{len(cs)} trigger bars pass all {len(GATES)} gates")
    print("wrote", RUN_DIR / "model_review_mockup.html", f"({len(html) // 1024} KB)")


if __name__ == "__main__":
    main()
