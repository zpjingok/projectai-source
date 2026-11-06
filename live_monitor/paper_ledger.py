"""Paper-position tracker and Markdown dashboard generator for /live_monitor/.

Implements:
- Single active position lock per `(symbol, timeframe)`.
- Bar-by-bar mark-to-market (`unrealized_return_pct`, `mfe_pct`, `mae_pct`, `breakeven_armed`).
- Exit rule `default_plus_ma3x5`:
  1. Hard stop `-5%`
  2. Once MFE >= `+2%`, breakeven (`0%`) and `50%` profit retracement stop
  3. Completed bar `MA3` reverse cross `MA5` (`MA3 < MA5` for long, `MA3 > MA5` for short)
- Auto-renders `state/实时监控看板.md`.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from signal_detector import build_snapshot_dataset

BJ = timezone(timedelta(hours=8))


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


class PaperLedger:
    def __init__(self, state_dir: Path) -> None:
        self.state_dir = Path(state_dir)
        self.snapshots_dir = self.state_dir / "snapshots"
        self.signals_path = self.state_dir / "signals_index.json"
        self.positions_path = self.state_dir / "positions.json"
        self.heartbeat_path = self.state_dir / "heartbeat.json"
        self.dashboard_path = self.state_dir / "实时监控看板.md"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

    def load_signals(self) -> list[dict[str, Any]]:
        if not self.signals_path.is_file():
            return []
        try:
            data = json.loads(self.signals_path.read_text(encoding="utf-8"))
            return data.get("signals", []) if isinstance(data, dict) else []
        except Exception:
            return []

    def save_signals(self, signals: list[dict[str, Any]]) -> None:
        signals_sorted = sorted(signals, key=lambda x: (int(x.get("signal_time") or 0), x.get("signal_id", "")), reverse=True)
        _atomic_write_json(
            self.signals_path,
            {
                "schema": "e08_live_signals_index/v1",
                "updated_at": datetime.now(BJ).isoformat(timespec="seconds"),
                "count": len(signals_sorted),
                "signals": signals_sorted,
            },
        )

    def load_positions(self) -> dict[str, list[dict[str, Any]]]:
        if not self.positions_path.is_file():
            return {"open_positions": [], "closed_positions": []}
        try:
            data = json.loads(self.positions_path.read_text(encoding="utf-8"))
            return {
                "open_positions": list(data.get("open_positions", [])),
                "closed_positions": list(data.get("closed_positions", [])),
            }
        except Exception:
            return {"open_positions": [], "closed_positions": []}

    def save_positions(self, pos_data: dict[str, list[dict[str, Any]]]) -> None:
        _atomic_write_json(
            self.positions_path,
            {
                "schema": "e08_live_positions/v1",
                "updated_at": datetime.now(BJ).isoformat(timespec="seconds"),
                "open_positions": pos_data["open_positions"],
                "closed_positions": pos_data["closed_positions"],
            },
        )

    def register_signal_and_snapshot(
        self,
        sig: dict[str, Any],
        bars: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Save snapshot and register signal in signals_index.json & positions.json (if Tier 1)."""
        signals = self.load_signals()
        by_id = {item["signal_id"]: item for item in signals}
        sig_id = sig["signal_id"]

        # Always write/refresh snapshot
        snap = build_snapshot_dataset(
            bars,
            symbol=sig["symbol"],
            contract_id=sig["contract_id"],
            name=sig["name"],
            timeframe=sig["timeframe"],
            signal_id=sig_id,
        )
        _atomic_write_json(self.snapshots_dir / f"{sig_id}.json", snap)

        if sig_id in by_id:
            return by_id[sig_id]

        pos_data = self.load_positions()
        open_pos = pos_data["open_positions"]

        # Same-wave cooldown deduplication:
        # 1) If a virtual position is already open on (symbol, timeframe), do not emit duplicate cards.
        # 2) If a signal of the same (symbol, timeframe, direction) was emitted within 6 bars
        #    (unless upgrading from tier2_watch to tier1_action), suppress the duplicate card.
        tf_sec = {"1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200, "1d": 86400}.get(sig["timeframe"], 300)
        cooldown_sec = tf_sec * 6
        if any(p["symbol"] == sig["symbol"] and p["timeframe"] == sig["timeframe"] for p in open_pos):
            return sig
        recent_same_wave = [
            s for s in signals
            if s["symbol"] == sig["symbol"]
            and s["timeframe"] == sig["timeframe"]
            and s["direction"] == sig["direction"]
            and 0 < abs(int(sig["signal_time"]) - int(s["signal_time"])) <= cooldown_sec
        ]
        if recent_same_wave:
            if sig["tier"] == "tier2_watch" or any(s["tier"] == "tier1_action" for s in recent_same_wave):
                return recent_same_wave[0]

        if sig["tier"] == "tier1_action":
            already_open = any(
                p["symbol"] == sig["symbol"] and p["timeframe"] == sig["timeframe"]
                for p in open_pos
            )
            if already_open:
                sig["position_status"] = "SKIPPED_ALREADY_OPEN"
                sig["position_status_cn"] = "同周期已有持仓（未叠加）"
            else:
                entry_price = float(sig["signal_close"])
                s_mult = 1.0 if sig["direction"] == "long" else -1.0
                struct_stop = sig.get("sl_price") or sig.get("metrics", {}).get("combo_stop_price")
                if struct_stop is not None and float(struct_stop) > 0:
                    init_sl = float(struct_stop)
                    risk_pts = round(abs(entry_price - init_sl), 2)
                else:
                    init_sl = round(entry_price * (1.0 - 0.05 * s_mult), 2)
                    risk_pts = round(0.5 * float(sig.get("atr14") or 1.0), 2)

                pos_record = {
                    "position_id": f"pos_{sig_id}",
                    "signal_id": sig_id,
                    "symbol": sig["symbol"],
                    "contract_id": sig["contract_id"],
                    "name": sig["name"],
                    "timeframe": sig["timeframe"],
                    "direction": sig["direction"],
                    "direction_cn": sig["direction_cn"],
                    "branch_cn": sig["branch_cn"],
                    "k_tag": sig["k_tag"],
                    "signal_type": sig.get("signal_type", "single_tf"),
                    "macro_tf": sig.get("macro_tf"),
                    "pair_role": sig.get("pair_role"),
                    "sl_price": init_sl,
                    "risk_points": risk_pts,
                    "best_price": entry_price,
                    "signal_time": sig["signal_time"],
                    "signal_source_time": sig["signal_source_time"],
                    "entry_price": entry_price,
                    "atr_at_entry": sig["atr14"],
                    "current_price": entry_price,
                    "last_bar_time": sig["signal_time"],
                    "last_bar_source_time": sig["signal_source_time"],
                    "hold_bars": 0,
                    "unrealized_return_pct": 0.0,
                    "unrealized_return_atr": 0.0,
                    "mfe_pct": 0.0,
                    "mae_pct": 0.0,
                    "breakeven_armed": False,
                    "active_stop_price": init_sl,
                    "combo_stop_price": sig["metrics"]["combo_stop_price"],
                    "status": "OPEN",
                    "exit_time": None,
                    "exit_source_time": None,
                    "exit_price": None,
                    "exit_reason": None,
                    "exit_reason_cn": None,
                }
                open_pos.append(pos_record)
                self.save_positions(pos_data)
                sig["position_status"] = "OPEN"
                sig["position_status_cn"] = "虚拟持仓中 (0.00%)"
        else:
            sig["position_status"] = "WATCH_ONLY"
            sig["position_status_cn"] = "观察哨（不建仓）"

        signals.append(sig)
        self.save_signals(signals)
        return sig

    def update_open_positions_for_slot(
        self,
        symbol: str,
        timeframe: str,
        bars: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Mark to market and check exits on all new completed bars."""
        if not bars:
            return []
        pos_data = self.load_positions()
        open_pos = pos_data["open_positions"]
        matching = [p for p in open_pos if p["symbol"] == symbol and p["timeframe"] == timeframe]
        if not matching:
            return []

        signals = self.load_signals()
        sig_by_id = {s["signal_id"]: s for s in signals}
        closed_now: list[dict[str, Any]] = []

        # Precompute simple MA3 and MA5 on completed bars
        closes = [float(b["close"]) for b in bars]
        ma3 = [
            sum(closes[i - 2 : i + 1]) / 3.0 if i >= 2 else None
            for i in range(len(bars))
        ]
        ma5 = [
            sum(closes[i - 4 : i + 1]) / 5.0 if i >= 4 else None
            for i in range(len(bars))
        ]

        remaining_open: list[dict[str, Any]] = []
        for pos in open_pos:
            if pos["symbol"] != symbol or pos["timeframe"] != timeframe:
                remaining_open.append(pos)
                continue

            s_mult = 1.0 if pos["direction"] == "long" else -1.0
            entry_price = float(pos["entry_price"])
            atr_entry = float(pos.get("atr_at_entry") or 1.0)
            last_seen = int(pos.get("last_bar_time") or pos["signal_time"])

            # Process every completed bar strictly after `last_seen`
            exited = False
            for idx, b in enumerate(bars):
                b_time = int(b["time"])
                if b_time <= last_seen:
                    continue

                pos["hold_bars"] = int(pos.get("hold_bars", 0)) + 1
                pos["last_bar_time"] = b_time
                pos["last_bar_source_time"] = str(b["source_time"])
                pos["current_price"] = float(b["close"])

                # Favorable and adverse excursion on bar `b`
                fav_price = float(b["high"]) if s_mult > 0 else float(b["low"])
                adv_price = float(b["low"]) if s_mult > 0 else float(b["high"])
                bar_best_ret = s_mult * (fav_price - entry_price) / entry_price
                bar_worst_ret = s_mult * (adv_price - entry_price) / entry_price
                close_ret = s_mult * (float(b["close"]) - entry_price) / entry_price

                prev_mfe = float(pos.get("mfe_pct", 0.0))
                prev_mae = float(pos.get("mae_pct", 0.0))

                om = float(b["open"])
                hm = float(b["high"])
                lm = float(b["low"])
                cm = float(b["close"])
                active_sl = float(pos.get("active_stop_price") or (entry_price * (1.0 - 0.05 * s_mult)))
                risk = float(pos.get("risk_points") or max(1.0, 0.5 * atr_entry))
                best_p = float(pos.get("best_price") or entry_price)

                # 1. 严格跳空穿透与结构止损 (Zero Gap Slip Concealment from Run 35)
                if s_mult > 0:  # Long
                    if om <= active_sl:
                        exit_px = om
                        exit_ret = (exit_px - entry_price) / entry_price
                        self._close_position(
                            pos, b, exit_px, exit_ret, atr_entry,
                            "sl_gap", f"开盘跳空跌破止损点 {active_sl}，以开盘价 {exit_px} 真实穿透强平"
                        )
                        exited = True
                        break
                    if lm <= active_sl:
                        exit_px = active_sl
                        exit_ret = (exit_px - entry_price) / entry_price
                        self._close_position(
                            pos, b, exit_px, exit_ret, atr_entry,
                            "structural_stop", f"触及结构止损点 {exit_px} 离场"
                        )
                        exited = True
                        break
                else:  # Short
                    if om >= active_sl:
                        exit_px = om
                        exit_ret = (entry_price - exit_px) / entry_price
                        self._close_position(
                            pos, b, exit_px, exit_ret, atr_entry,
                            "sl_gap", f"开盘跳空涨破止损点 {active_sl}，以开盘价 {exit_px} 真实穿透强平"
                        )
                        exited = True
                        break
                    if hm >= active_sl:
                        exit_px = active_sl
                        exit_ret = (entry_price - exit_px) / entry_price
                        self._close_position(
                            pos, b, exit_px, exit_ret, atr_entry,
                            "structural_stop", f"触及结构止损点 {exit_px} 离场"
                        )
                        exited = True
                        break

                # 2. Hard -5% stop check fallback
                if bar_worst_ret <= -0.05:
                    exit_ret = -0.05
                    exit_px = round(entry_price * (1.0 + s_mult * exit_ret), 2)
                    self._close_position(
                        pos, b, exit_px, exit_ret, atr_entry,
                        "stop_-5pct", "触及 -5% 硬止损离场"
                    )
                    exited = True
                    break

                # 3. Dynamic R-Multiple Trailing & Breakeven Protection (Run 35/36 validated)
                if s_mult > 0:
                    fav_pts = hm - entry_price
                    best_p = max(best_p, hm)
                    pos["best_price"] = best_p
                    if fav_pts >= 2.0 * risk:
                        active_sl = max(active_sl, entry_price)
                        pos["breakeven_armed"] = True
                    if fav_pts >= 3.0 * risk:
                        trail_sl = round(best_p - 1.2 * risk, 2)
                        active_sl = max(active_sl, trail_sl)
                else:
                    fav_pts = entry_price - lm
                    best_p = min(best_p, lm)
                    pos["best_price"] = best_p
                    if fav_pts >= 2.0 * risk:
                        active_sl = min(active_sl, entry_price)
                        pos["breakeven_armed"] = True
                    if fav_pts >= 3.0 * risk:
                        trail_sl = round(best_p + 1.2 * risk, 2)
                        active_sl = min(active_sl, trail_sl)

                pos["active_stop_price"] = active_sl

                # 4. Profit retracement 50% fallback (if +2% reached)
                new_mfe = max(prev_mfe, bar_best_ret)
                new_mae = min(prev_mae, bar_worst_ret)
                pos["mfe_pct"] = round(new_mfe, 6)
                pos["mae_pct"] = round(new_mae, 6)

                if prev_mfe >= 0.02:
                    retrace_stop_ret = 0.5 * prev_mfe
                    if bar_worst_ret <= retrace_stop_ret:
                        exit_px = round(entry_price * (1.0 + s_mult * retrace_stop_ret), 2)
                        self._close_position(
                            pos, b, exit_px, retrace_stop_ret, atr_entry,
                            "profit_retrace_50pct", f"浮盈达 +{prev_mfe*100:.2f}% 后利润回撤 50% 离场"
                        )
                        exited = True
                        break

                # 5. Completed bar MA3 reverse cross MA5
                m3_v, m5_v = ma3[idx], ma5[idx]
                if m3_v is not None and m5_v is not None and pos["hold_bars"] >= 3:
                    cross_against = (m3_v < m5_v) if s_mult > 0 else (m3_v > m5_v)
                    if cross_against:
                        exit_px = float(b["close"])
                        self._close_position(
                            pos, b, exit_px, close_ret, atr_entry,
                            "ma3_cross_ma5", "MA3 反向交叉 MA5 离场"
                        )
                        exited = True
                        break

                pos["unrealized_return_pct"] = round(close_ret, 6)
                pos["unrealized_return_atr"] = round(
                    s_mult * (float(b["close"]) - entry_price) / atr_entry if atr_entry > 0 else 0.0, 3
                )

            # Refresh the snapshot file so post-entry bars are visible while preserving pre-signal warmup
            sig_id = pos["signal_id"]
            sig_obj = sig_by_id.get(sig_id)
            if sig_obj is not None:
                sig_time = int(pos["signal_time"])
                sig_bar_idx = next((i for i, b in enumerate(bars) if int(b["time"]) == sig_time), None)
                if sig_bar_idx is not None and sig_bar_idx >= 120:
                    snap_bars = bars[max(0, sig_bar_idx - 240) : min(len(bars), sig_bar_idx + 80)]
                    snap = build_snapshot_dataset(
                        snap_bars,
                        symbol=pos["symbol"],
                        contract_id=pos["contract_id"],
                        name=pos["name"],
                        timeframe=pos["timeframe"],
                        signal_id=sig_id,
                    )
                    _atomic_write_json(self.snapshots_dir / f"{sig_id}.json", snap)

            if exited:
                pos_data["closed_positions"].insert(0, pos)
                closed_now.append(pos)
                if sig_obj is not None:
                    ret_pct = pos["realized_return_pct"] * 100
                    sig_obj["position_status"] = "CLOSED"
                    sig_obj["position_status_cn"] = f"已平仓 ({ret_pct:+.2f}% | {pos['exit_reason_cn']})"
                    sig_obj["exit_marker"] = {
                        "exit_time": pos["exit_time"],
                        "exit_source_time": pos["exit_source_time"],
                        "exit_price": pos["exit_price"],
                        "exit_reason": pos["exit_reason"],
                        "exit_reason_cn": pos["exit_reason_cn"],
                        "realized_return_pct": pos["realized_return_pct"],
                        "pnl_pct": round(ret_pct, 2),
                        "realized_return_atr": pos["realized_return_atr"],
                        "hold_bars": pos["hold_bars"],
                        "bars_held": pos["hold_bars"],
                    }
            else:
                remaining_open.append(pos)
                if sig_obj is not None:
                    ur_pct = pos["unrealized_return_pct"] * 100
                    sig_obj["position_status"] = "OPEN"
                    sig_obj["position_status_cn"] = f"持仓中 ({ur_pct:+.2f}% | 持 {pos['hold_bars']} 根)"

        pos_data["open_positions"] = remaining_open
        self.save_positions(pos_data)
        self.save_signals(signals)
        return closed_now

    @staticmethod
    def _close_position(
        pos: dict[str, Any],
        bar: dict[str, Any],
        exit_price: float,
        exit_ret: float,
        atr_entry: float,
        reason_code: str,
        reason_cn: str,
    ) -> None:
        s_mult = 1.0 if pos["direction"] == "long" else -1.0
        pos["status"] = "CLOSED"
        pos["exit_time"] = int(bar["time"])
        pos["exit_source_time"] = str(bar["source_time"])
        pos["exit_price"] = float(exit_price)
        pos["exit_reason"] = reason_code
        pos["exit_reason_cn"] = reason_cn
        pos["realized_return_pct"] = round(float(exit_ret), 6)
        pos["pnl_pct"] = round(float(exit_ret) * 100, 2)
        pos["realized_return_atr"] = round(
            s_mult * (float(exit_price) - float(pos["entry_price"])) / atr_entry if atr_entry > 0 else 0.0, 3
        )
        pos["unrealized_return_pct"] = pos["realized_return_pct"]

    def write_heartbeat_and_dashboard(self, heartbeat: dict[str, Any]) -> None:
        _atomic_write_json(self.heartbeat_path, heartbeat)
        pos_data = self.load_positions()
        signals = self.load_signals()
        open_pos = pos_data["open_positions"]
        closed_pos = pos_data["closed_positions"]

        wins = [p for p in closed_pos if float(p.get("realized_return_pct", 0.0)) > 0]
        total_closed = len(closed_pos)
        win_rate = (len(wins) / total_closed * 100.0) if total_closed else 0.0
        sum_ret = sum(float(p.get("realized_return_pct", 0.0)) * 100.0 for p in closed_pos)

        lines = [
            "# 📡 天勤实时信号监控与虚拟持仓看板（`STR-LIB-0002`）",
            "",
            f"> **最后更新时间**：`{heartbeat.get('updated_at', '-')}` ｜ **运行模式**：`{heartbeat.get('mode', '-')}` ｜ **监控槽位数**：`{heartbeat.get('slots_count', 27)}`（9 标的 × `5m / 15m / 30m`）  ",
            f"> **离场规则**：`default_plus_ma3x5`（`-5%` 硬止损 / `+2%` 保本并启动 `50%` 利润回撤止盈 / `MA3` 反向交叉 `MA5` 离场）  ",
            f"> **研究台可视化复盘**：打开研究台 `http://127.0.0.1:8780/` 点击顶部 **「📡 实时信号复盘」** 即可一键跳图、查看高亮均线与补画线修正。",
            "",
            "---",
            "",
            f"## 一、 当前虚拟持仓（Active Positions：{len(open_pos)} 笔）",
            "",
        ]
        if not open_pos:
            lines.append("*当前无持仓中信号。*")
        else:
            lines.extend([
                "| 品种合约 | 周期 | 方向 | 信号时间 | 入场价 | 最新价 | 持仓根数 | 当前浮盈 | 最大浮盈(MFE) | 当前保护止损 | 共振分支与关键K |",
                "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
            ])
            for p in open_pos:
                ur = float(p.get("unrealized_return_pct", 0.0)) * 100.0
                mfe = float(p.get("mfe_pct", 0.0)) * 100.0
                be = " (已保本)" if p.get("breakeven_armed") else ""
                lines.append(
                    f"| `{p['symbol']}` ({p['name']}) | `{p['timeframe']}` | **{p['direction_cn']}** | "
                    f"`{p['signal_source_time'][:16]}` | `{p['entry_price']:.1f}` | `{p['current_price']:.1f}` | "
                    f"{p['hold_bars']} | **{ur:+.2f}%** | +{mfe:.2f}% | `{p['active_stop_price']:.1f}`{be} | "
                    f"{p['branch_cn']} + `{p['k_tag']}` |"
                )

        lines.extend([
            "",
            "---",
            "",
            f"## 二、 历史已平仓虚拟交易（Closed Trades：{total_closed} 笔｜胜率 `{win_rate:.1f}%`｜累计单利 `{sum_ret:+.2f}%`）",
            "",
        ])
        if not closed_pos:
            lines.append("*暂无已结清虚拟交易。*")
        else:
            lines.extend([
                "| 品种合约 | 周期 | 方向 | 开仓时间 | 平仓时间 | 入场价 | 平仓价 | 持仓 | 净收益率 | ATR收益 | 平仓原因 |",
                "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
            ])
            for p in closed_pos[:30]:
                ret = float(p.get("realized_return_pct", 0.0)) * 100.0
                ratr = float(p.get("realized_return_atr", 0.0))
                lines.append(
                    f"| `{p['symbol']}` ({p['name']}) | `{p['timeframe']}` | **{p['direction_cn']}** | "
                    f"`{p['signal_source_time'][:16]}` | `{str(p.get('exit_source_time') or '')[:16]}` | "
                    f"`{p['entry_price']:.1f}` | `{float(p.get('exit_price') or 0):.1f}` | {p['hold_bars']}根 | "
                    f"**{ret:+.2f}%** | `{ratr:+.2f} ATR` | {p.get('exit_reason_cn', '-')} |"
                )

        lines.extend([
            "",
            "---",
            "",
            f"## 三、 最近信号流水（含 Tier 1 正式建仓 + Tier 2 观察哨，共 {len(signals)} 条）",
            "",
            "| 级别 | 品种合约 | 周期 | 方向 | 信号时间 | 信号收盘价 | 形态与关键K | 状态 | 人工复盘 |",
            "|---|---|---|---|---:|---:|---|---|---|",
        ])
        for s in signals[:40]:
            tier_badge = "🟢 **Tier 1 建仓**" if s["tier"] == "tier1_action" else "🟡 Tier 2 观察"
            rev_badge = f"✅ 已存 (`{s['saved_sample_id']}`)" if s.get("reviewed") else "⏳ 待复盘"
            lines.append(
                f"| {tier_badge} | `{s['symbol']}` ({s['name']}) | `{s['timeframe']}` | **{s['direction_cn']}** | "
                f"`{s['signal_source_time'][:16]}` | `{s['signal_close']:.1f}` | "
                f"{s['branch_cn']} · `{s['k_tag']}` | {s.get('position_status_cn', '-')} | {rev_badge} |"
            )

        self.dashboard_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
