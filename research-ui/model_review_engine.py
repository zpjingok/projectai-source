"""Run-engine helpers for Model Review (模型复盘): per-bar entry gates and exits for re-marked entries.

The live monitor's run module is loaded read-only through live_monitor/run_strategy_adapter.py,
exactly as the monitor itself does, so a card's gate strips and re-marked-entry results come from
the same code that produced the signal. Nothing here writes files.

The gate evaluator mirrors run 43's generate_clean_signals layer by layer (same thresholds). It was
checked against the engine in e08_backtest/runs/2026-11-06_43_model_review_mockup_claude: every live
and history trigger bar passed all layers, and every closed ledger trade matched a re-simulation.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import data_adapter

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


def _adapter(project: Path):
    live_dir = Path(project) / "live_monitor"
    if str(live_dir) not in sys.path:
        sys.path.insert(0, str(live_dir))
    import run_strategy_adapter
    return run_strategy_adapter


def engine_config(project: Path) -> dict[str, Any]:
    """The monitor's current engine settings (used only when a signal does not record its own)."""
    cfg_path = Path(project) / "live_monitor" / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    eng = dict(cfg.get("strategy_engine") or {})
    eng.setdefault("run", "43")
    eng.setdefault("entry_mode", "S4B_pure_sync")
    eng.setdefault("sideways_filter", "F2_anti_chop")
    eng.setdefault("exit_mode", "X1_mfe_decel")
    eng.setdefault("position_mode", "Safe_Pyramiding")
    eng.setdefault("hold_bars_max", 48)
    return eng


def signal_engine(project: Path, signal: dict) -> dict[str, Any]:
    """The engine that produced this signal, from the signal's own metrics; config fills only what is missing.

    The monitor's config can move on to a newer run while older signals stay in the ledger, so the version
    must come from the signal, not from the current config.
    """
    eng = engine_config(project)
    m = signal.get("metrics") or {}
    if m.get("strategy_run"):
        eng["run"] = m["strategy_run"]
    for key in ("entry_mode", "sideways_filter", "exit_mode", "position_mode"):
        if m.get(key):
            eng[key] = m[key]
    return eng


def complete_bars(project: Path, symbol: str, timeframe: str, contract_id: str) -> dict[str, Any]:
    """The adapter dataset with only completed bars (what the run engine sees)."""
    ds = data_adapter.bars(Path(project), symbol, timeframe, 0, contract_id, copy_result=False)
    rows = [b for b in ds.get("bars") or [] if b.get("is_complete", True)]
    return {**ds, "bars": rows}


class PairEngine:
    """Run-engine state for one (macro, micro) pair, prepared the way run_strategy_adapter does."""

    def __init__(self, project: Path, symbol: str, contract_id: str, macro_rows: list[dict], micro_rows: list[dict], macro_tf: str,
                 eng: dict[str, Any] | None = None):
        rsa = _adapter(project)
        self.eng = eng or engine_config(project)
        self.run_mod, _path = rsa.load_run_module(self.eng["run"])
        self.tick = rsa.get_instrument_tick_size(self.run_mod, symbol)
        self.micro_rows = micro_rows
        self.exec_macro, self.map = rsa.build_macro_to_micro_map(macro_rows, micro_rows, macro_tf)
        self.pM = self.run_mod.prepare_series(self.exec_macro)
        self.pm = self.run_mod.prepare_series(micro_rows)
        self.T_of: dict[int, int] = {}
        for T, idxs in self.map.items():
            for i in idxs:
                self.T_of[i] = T - 1          # micro bars inside macro bar T use macro values at T-1

    def gates(self, i: int, side: int) -> tuple[dict[str, bool | None], dict[str, Any]]:
        M, A = self.pM["M"], self.pM["A"]
        Mm, Am = self.pm["M"], self.pm["A"]
        O, H, L, C = self.pm["O"], self.pm["H"], self.pm["L"], self.pm["C"]
        T = self.T_of.get(i)
        g: dict[str, bool | None] = {k: None for k, *_ in GATES}
        raw: dict[str, Any] = {}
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
            raw.update(ma60_slope=round(s60, 3))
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
        g["sync"] = bool(self.run_mod.check_true_turn_sync(Mm, i, side))
        g["kbar"] = bool((cm < om and cm < m5m) if side < 0 else (cm > om and cm > m5m))
        raw.update(sweet_m20=round(d20, 3), sweet_m10=round(d10, 3), spread_ma3_10=round(spread, 3))
        return g, raw

    def simulate(self, i: int, side: int) -> dict[str, Any]:
        """The run's own exit path for an entry at the close of micro bar i (stop and 1R as the run sets them)."""
        H, L, C, A = self.pm["H"], self.pm["L"], self.pm["C"], self.pm["A"]
        sl = (max(H[i], H[i - 1]) + self.tick) if side < 0 else (min(L[i], L[i - 1]) - self.tick)
        entry = C[i]
        risk = abs(entry - sl)
        if A[i] and risk < 0.5 * A[i]:
            risk = 0.5 * A[i]
        tr = {"side": side, "entry_idx": i, "entry_ts": int(self.micro_rows[i]["time"]), "entry_p": entry, "risk": risk}
        st = self.run_mod.simulate_single_exit_trajectory(tr, self.pm, int(self.eng["hold_bars_max"]), self.eng["exit_mode"])
        return {"entry": entry, "stop0": entry - side * risk, "risk": risk, "exit_idx": st["exit_idx"],
                "exit_time": int(self.micro_rows[st["exit_idx"]]["time"]), "exit_price": entry + side * st["pnl"],
                "R": round(float(st["ret_r"]), 4), "reason": st["exit_reason"],
                "still_open": st["exit_reason"] == "time" and st["exit_idx"] >= len(self.micro_rows) - 1}
