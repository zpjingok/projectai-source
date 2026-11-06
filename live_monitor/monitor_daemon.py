"""Persistent 5-minute Tianqin bar-close signal monitor & local replay seed tool.

Usage:
1. Seed / verify from local curated Tianqin data (no network needed):
   .venv/bin/python live_monitor/monitor_daemon.py --replay-local --lookback-bars 600

2. Run one live Tianqin poll cycle:
   runtime/venvs/collectors/bin/python live_monitor/monitor_daemon.py --once

3. Run persistent 5-minute aligned live monitor (Scheme A):
   runtime/venvs/collectors/bin/python live_monitor/monitor_daemon.py
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for p in (HERE, PROJECT_ROOT / "e08_backtest", PROJECT_ROOT / "research-ui", PROJECT_ROOT / "data-collection-route" / "tianqin"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from paper_ledger import PaperLedger
from signal_detector import epoch_shanghai_wall_clock, evaluate_bar_index, normalize_completed_bars
from fractal_detector import evaluate_fractal_penetration, FRACTAL_TOP5_PAIRS

BJ = timezone(timedelta(hours=8))
TF_SECONDS = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400,
}


def load_monitor_config(config_path: Path | None = None) -> dict[str, Any]:
    path = Path(config_path or (HERE / "config.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def serial_df_to_completed_bars(df: Any, max_bars: int = 300) -> list[dict[str, Any]]:
    """Convert TqSdk kline serial DataFrame into completed bar dicts, strictly dropping `iloc[-1]`."""
    import pandas as pd

    valid = df[(df["id"] >= 0) & (df["datetime"] > 0)].copy()
    if len(valid) <= 1:
        return []
    # Strictly drop the last forming bar `iloc[-1]` to guarantee zero lookahead
    completed = valid.iloc[:-1].copy()
    if len(completed) > max_bars:
        completed = completed.iloc[-max_bars:].copy()

    ts_series = (
        pd.to_datetime(completed["datetime"].astype("int64"), unit="ns", utc=True)
        .dt.tz_convert("Asia/Shanghai")
    )
    bars: list[dict[str, Any]] = []
    for (_, row), dt_sh in zip(completed.iterrows(), ts_series):
        iso_str = dt_sh.isoformat()
        bars.append({
            "time": epoch_shanghai_wall_clock(iso_str),
            "source_time": iso_str,
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row.get("volume", 0.0)),
            "open_interest": float(row.get("close_oi", row.get("open_interest", 0.0))),
            "is_complete": True,
            "gap_before": False,
        })
    return normalize_completed_bars(bars, max_bars=max_bars)


def run_local_replay(
    config: dict[str, Any],
    ledger: PaperLedger,
    *,
    lookback_bars: int = 500,
    reset_state: bool = True,
) -> dict[str, Any]:
    """Simulate 5-minute bar-by-bar live monitoring over the last `lookback_bars` of local Tianqin data."""
    import data_adapter

    if reset_state:
        for f in ledger.snapshots_dir.glob("*.json"):
            f.unlink(missing_ok=True)
        for f in (ledger.signals_path, ledger.positions_path, ledger.heartbeat_path):
            f.unlink(missing_ok=True)

    symbols = config["symbols"]
    timeframes = config["timeframes"]
    kline_len = int(config.get("kline_length", 300))

    slot_states: list[dict[str, Any]] = []
    total_tier1 = 0
    total_tier2 = 0
    total_fractal = 0
    all_bars_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for item in symbols:
        sym = item["symbol"]
        cid = item["contract_id"]
        name = item["name"]
        for tf in timeframes:
            try:
                ds = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=max(1000, lookback_bars + kline_len), contract_id=cid, copy_result=False)
                all_bars = normalize_completed_bars(ds.get("bars", []), max_bars=lookback_bars + kline_len)
                all_bars_cache[(sym, tf)] = all_bars
            except Exception as exc:
                slot_states.append({"symbol": sym, "timeframe": tf, "status": f"error:{type(exc).__name__}"})
                continue

            n = len(all_bars)
            if n < 130:
                slot_states.append({"symbol": sym, "timeframe": tf, "status": "insufficient_bars", "bars": n})
                continue

            start_eval = max(125, n - lookback_bars)
            for idx in range(start_eval, n):
                win_start = max(0, idx - kline_len + 1)
                window_bars = all_bars[win_start : idx + 1]
                # 1. Update open positions for this slot up to `idx`
                ledger.update_open_positions_for_slot(sym, tf, window_bars)
                # 2. Evaluate latest completed bar in `window_bars`
                sigs = evaluate_bar_index(
                    window_bars,
                    len(window_bars) - 1,
                    symbol=sym,
                    contract_id=cid,
                    name=name,
                    timeframe=tf,
                )
                for sig in sigs:
                    # Keep all Tier 1 signals, and keep Tier 2 signals from the most recent 120 bars so list isn't flooded
                    if sig["tier"] == "tier1_action" or (n - 1 - idx) <= 80:
                        ledger.register_signal_and_snapshot(sig, window_bars)
                        if sig["tier"] == "tier1_action":
                            total_tier1 += 1
                        else:
                            total_tier2 += 1

            # Refresh snapshots of any signal on this (sym, tf) with [sig_idx - 240 : sig_idx + 80]
            signals = ledger.load_signals()
            time_to_idx = {int(b["time"]): i for i, b in enumerate(all_bars)}
            for s in signals:
                if s["symbol"] == sym and s["timeframe"] == tf:
                    s_idx = time_to_idx.get(int(s["signal_time"]))
                    if s_idx is not None:
                        from paper_ledger import _atomic_write_json
                        from signal_detector import build_snapshot_dataset

                        snap_bars = all_bars[max(0, s_idx - 240) : min(n, s_idx + 80)]
                        snap = build_snapshot_dataset(
                            snap_bars,
                            symbol=sym,
                            contract_id=cid,
                            name=name,
                            timeframe=tf,
                            signal_id=s["signal_id"],
                        )
                        _atomic_write_json(ledger.snapshots_dir / f"{s['signal_id']}.json", snap)

            slot_states.append({
                "symbol": sym,
                "name": name,
                "timeframe": tf,
                "status": "ok",
                "last_completed_bar": all_bars[-1]["source_time"],
                "last_close": all_bars[-1]["close"],
            })

    # 2. Multi-timeframe Fractal Penetration evaluation (Top 5 Cross-timeframe Pairs)
    fractal_pairs = config.get("fractal_pairs", FRACTAL_TOP5_PAIRS)
    for item in symbols:
        sym = item["symbol"]
        cid = item["contract_id"]
        name = item["name"]
        for pair in fractal_pairs:
            macro_tf = pair["macro"]
            micro_tf = pair["micro"]
            role = pair["role"]
            tag = pair["tag"]

            macro_bars = all_bars_cache.get((sym, macro_tf))
            micro_bars = all_bars_cache.get((sym, micro_tf))
            if not macro_bars or not micro_bars or len(macro_bars) < 60 or len(micro_bars) < 60:
                continue

            n_m = len(micro_bars)
            start_eval_m = max(30, n_m - lookback_bars)
            for idx in range(start_eval_m, n_m):
                sigs = evaluate_fractal_penetration(
                    macro_bars,
                    micro_bars[:idx + 1],
                    symbol=sym,
                    contract_id=cid,
                    name=name,
                    macro_tf=macro_tf,
                    micro_tf=micro_tf,
                    pair_role=role,
                    pair_tag=tag,
                    eval_micro_idx=idx,
                )
                for sig in sigs:
                    win_start = max(0, idx - kline_len + 1)
                    ledger.register_signal_and_snapshot(sig, micro_bars[win_start : idx + 1])
                    total_fractal += 1

    heartbeat = {
        "schema": "e08_live_heartbeat/v1",
        "mode": f"replay_local (最近 {lookback_bars} 根已完成柱回放巡检)",
        "updated_at": datetime.now(BJ).isoformat(timespec="seconds"),
        "slots_count": len(slot_states),
        "tier1_signals_detected": total_tier1,
        "tier2_signals_detected": total_tier2,
        "fractal_signals_detected": total_fractal,
        "slots": slot_states,
    }
    ledger.write_heartbeat_and_dashboard(heartbeat)
    return heartbeat


def resolve_tq_credentials() -> tuple[str, str]:
    try:
        import credentials
        return credentials.resolve_credentials()
    except Exception:
        user = os.environ.get("TQ_AUTH_USERNAME") or input("请输入天勤账号 (手机号/邮箱/用户名): ").strip()
        pwd = os.environ.get("TQ_AUTH_PASSWORD") or getpass.getpass("请输入天勤密码 (输入隐藏): ")
        if not user or not pwd:
            raise RuntimeError("未提供完整天勤账号与密码")
        return user, pwd


def seconds_until_next_5m_boundary(align_offset_sec: int = 5) -> float:
    now = time.time()
    period = 300.0
    next_boundary = (int(now // period) + 1) * period + align_offset_sec
    return max(1.0, next_boundary - now)


def run_live_tq_monitor(config: dict[str, Any], ledger: PaperLedger, *, once: bool = False) -> None:
    """Connect to Tianqin once and evaluate completed 5m/15m/30m bars every 5 minutes."""
    from tqsdk import TqApi, TqAuth, TqSim

    username, password = resolve_tq_credentials()
    symbols = config["symbols"]
    timeframes = config["timeframes"]
    kline_len = int(config.get("kline_length", 300))
    align_sec = int(config.get("poll_align_seconds", 5))

    print(f"[LiveMonitor] 正在连接天勤服务器 (监控 {len(symbols)} 个标的 × {len(timeframes)} 个周期)...", flush=True)
    api = TqApi(TqSim(), auth=TqAuth(username, password), disable_print=True)
    password = None

    serial_map: dict[tuple[str, str], Any] = {}
    last_eval_bar_time: dict[tuple[str, str], int] = {}

    try:
        for item in symbols:
            sym = item["symbol"]
            for tf in timeframes:
                sec = TF_SECONDS[tf]
                serial_map[(sym, tf)] = api.get_kline_serial(sym, sec, data_length=kline_len + 5)

        deadline = time.time() + 45
        while not all(api.is_serial_ready(sr) for sr in serial_map.values()):
            if not api.wait_update(deadline=deadline):
                break
        print("[LiveMonitor] 全部 K 线序列初始化就绪！", flush=True)

        cycle = 0
        while True:
            cycle += 1
            t0 = time.perf_counter()
            slot_states: list[dict[str, Any]] = []
            new_tier1 = 0
            new_tier2 = 0
            new_fractal = 0
            cycle_bars: dict[tuple[str, str], list[dict[str, Any]]] = {}

            for item in symbols:
                sym = item["symbol"]
                cid = item["contract_id"]
                name = item["name"]
                for tf in timeframes:
                    sr = serial_map[(sym, tf)]
                    bars = serial_df_to_completed_bars(sr, max_bars=kline_len)
                    cycle_bars[(sym, tf)] = bars
                    if len(bars) < 130:
                        slot_states.append({"symbol": sym, "name": name, "timeframe": tf, "status": "warming_up", "bars": len(bars)})
                        continue

                    latest_bar = bars[-1]
                    b_time = int(latest_bar["time"])
                    prev_time = last_eval_bar_time.get((sym, tf))

                    if prev_time != b_time:
                        last_eval_bar_time[(sym, tf)] = b_time
                        ledger.update_open_positions_for_slot(sym, tf, bars)
                        sigs = evaluate_bar_index(
                            bars,
                            len(bars) - 1,
                            symbol=sym,
                            contract_id=cid,
                            name=name,
                            timeframe=tf,
                        )
                        for sig in sigs:
                            ledger.register_signal_and_snapshot(sig, bars)
                            if sig["tier"] == "tier1_action":
                                new_tier1 += 1
                                print(
                                    f"  🔔 [Tier 1 信号] {name} ({sym}) {tf} {sig['direction_cn']} | "
                                    f"{sig['branch_cn']} + {sig['k_tag']} @ {sig['signal_close']} ({sig['signal_source_time'][:16]})",
                                    flush=True,
                                )
                            else:
                                new_tier2 += 1

                    slot_states.append({
                        "symbol": sym,
                        "name": name,
                        "timeframe": tf,
                        "status": "ok",
                        "last_completed_bar": latest_bar["source_time"],
                        "last_close": latest_bar["close"],
                    })

            # 2. Evaluate fractal penetration pairs on live cycle
            fractal_pairs = config.get("fractal_pairs", FRACTAL_TOP5_PAIRS)
            for item in symbols:
                sym = item["symbol"]
                cid = item["contract_id"]
                name = item["name"]
                for pair in fractal_pairs:
                    macro_tf = pair["macro"]
                    micro_tf = pair["micro"]
                    macro_bars = cycle_bars.get((sym, macro_tf))
                    micro_bars = cycle_bars.get((sym, micro_tf))
                    if not macro_bars or not micro_bars or len(macro_bars) < 60 or len(micro_bars) < 60:
                        continue
                    if last_eval_bar_time.get((sym, micro_tf)) == int(micro_bars[-1]["time"]):
                        sigs = evaluate_fractal_penetration(
                            macro_bars,
                            micro_bars,
                            symbol=sym,
                            contract_id=cid,
                            name=name,
                            macro_tf=macro_tf,
                            micro_tf=micro_tf,
                            pair_role=pair["role"],
                            pair_tag=pair["tag"],
                            eval_micro_idx=len(micro_bars) - 1,
                        )
                        for sig in sigs:
                            ledger.register_signal_and_snapshot(sig, micro_bars)
                            new_fractal += 1
                            print(
                                f"  🔥 [跨周期穿透] {name} ({sym}) {macro_tf}->{micro_tf} {sig['direction_cn']} | "
                                f"{pair['role']} @ {sig['signal_close']} | 极窄止损 {sig['sl_price']} (风险 {sig['risk_points']} 点)",
                                flush=True,
                            )

            elapsed = round(time.perf_counter() - t0, 3)
            heartbeat = {
                "schema": "e08_live_heartbeat/v1",
                "mode": "live_tianqin_once" if once else "live_tianqin_5m_daemon",
                "updated_at": datetime.now(BJ).isoformat(timespec="seconds"),
                "cycle": cycle,
                "poll_elapsed_seconds": elapsed,
                "slots_count": len(slot_states),
                "new_tier1_this_cycle": new_tier1,
                "new_tier2_this_cycle": new_tier2,
                "new_fractal_this_cycle": new_fractal,
                "slots": slot_states,
            }
            ledger.write_heartbeat_and_dashboard(heartbeat)
            print(
                f"[LiveMonitor] 第 {cycle} 轮巡检完成 (耗时 {elapsed:.2f}s) | "
                f"本轮新增 Tier1={new_tier1}, Tier2={new_tier2}, 穿透={new_fractal} | 看板已更新: {ledger.dashboard_path}",
                flush=True,
            )

            if once:
                break

            wait_sec = seconds_until_next_5m_boundary(align_sec)
            wake_deadline = time.time() + wait_sec
            while time.time() < wake_deadline:
                api.wait_update(deadline=min(wake_deadline, time.time() + 1.0))
    finally:
        api.close()


def run_local_live_monitor(config: dict[str, Any], ledger: PaperLedger, *, once: bool = False, poll_interval_sec: float = 5.0) -> dict[str, Any]:
    """Evaluate signals from local live market data without connecting to Tianqin network."""
    symbols = config["symbols"]
    timeframes = config["timeframes"]
    kline_len = int(config.get("kline_length", 300))
    align_sec = int(config.get("poll_align_seconds", 5))

    print(f"[LiveMonitor Local] 启动纯本地监控守护进程 (监控 {len(symbols)} 个标的 × {len(timeframes)} 个周期)...", flush=True)
    last_eval_bar_time: dict[tuple[str, str], int] = {}
    cycle = 0

    while True:
        cycle += 1
        t0 = time.perf_counter()
        slot_states: list[dict[str, Any]] = []
        new_tier1 = 0
        new_tier2 = 0

        for item in symbols:
            sym = item["symbol"]
            cid = item["contract_id"]
            name = item["name"]
            for tf in timeframes:
                try:
                    ds = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=kline_len + 50, contract_id=cid, copy_result=False)
                    bars = normalize_completed_bars(ds.get("bars", []), max_bars=kline_len)
                except Exception as exc:
                    slot_states.append({"symbol": sym, "timeframe": tf, "status": f"error:{type(exc).__name__}"})
                    continue

                if len(bars) < 130:
                    slot_states.append({"symbol": sym, "name": name, "timeframe": tf, "status": "warming_up", "bars": len(bars)})
                    continue

                latest_bar = bars[-1]
                b_time = int(latest_bar["time"])
                prev_time = last_eval_bar_time.get((sym, tf))

                if prev_time != b_time:
                    last_eval_bar_time[(sym, tf)] = b_time
                    ledger.update_open_positions_for_slot(sym, tf, bars)
                    sigs = evaluate_bar_index(
                        bars,
                        len(bars) - 1,
                        symbol=sym,
                        contract_id=cid,
                        name=name,
                        timeframe=tf,
                    )
                    for sig in sigs:
                        ledger.register_signal_and_snapshot(sig, bars)
                        if sig["tier"] == "tier1_action":
                            new_tier1 += 1
                            print(
                                f"  🔔 [Tier 1 信号] {name} ({sym}) {tf} {sig['direction_cn']} | "
                                f"{sig['branch_cn']} + {sig['k_tag']} @ {sig['signal_close']} ({sig['signal_source_time'][:16]})",
                                flush=True,
                            )
                        else:
                            new_tier2 += 1

                slot_states.append({
                    "symbol": sym,
                    "name": name,
                    "timeframe": tf,
                    "status": "ok",
                    "bars": len(bars),
                    "last_completed_bar": latest_bar["source_time"],
                    "last_close": latest_bar["close"],
                })

        elapsed = time.perf_counter() - t0
        now_dt = datetime.now(BJ)
        heartbeat = {
            "schema": "e08_live_heartbeat/v1",
            "mode": "local_live_once" if once else "local_live_daemon",
            "cycle": cycle,
            "updated_at": now_dt.isoformat(timespec="seconds"),
            "poll_elapsed_seconds": round(elapsed, 2),
            "slots_count": len(slot_states),
            "tier1_signals_detected": len([s for s in ledger.load_signals() if s.get("tier") == "tier1_action"]),
            "tier2_signals_detected": len([s for s in ledger.load_signals() if s.get("tier") == "tier2_watch"]),
            "open_positions_count": len(ledger.load_positions().get("open_positions", {})),
            "slots": slot_states,
        }
        ledger.write_heartbeat_and_dashboard(heartbeat)
        print(
            f"[LiveMonitor Local] 第 {cycle} 轮巡检完成 (耗时 {elapsed:.2f}s) | "
            f"本轮新增 Tier1={new_tier1}, Tier2={new_tier2} | 看板已更新: {ledger.dashboard_path}",
            flush=True,
        )

        if once:
            return heartbeat

        wait_sec = min(poll_interval_sec, seconds_until_next_5m_boundary(align_sec))
        time.sleep(wait_sec)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="STR-LIB-0002 (e08 Adaptive) 5-Minute Live Signal Monitor")
    parser.add_argument("--config", type=Path, default=HERE / "config.json", help="Path to monitor config.json")
    parser.add_argument("--state-dir", type=Path, default=HERE / "state", help="Path to state output folder")
    parser.add_argument("--replay-local", action="store_true", help="Replay recent local Tianqin bars to populate signals & snapshots")
    parser.add_argument("--lookback-bars", type=int, default=450, help="Number of recent bars per slot to scan in --replay-local mode")
    parser.add_argument("--once", action="store_true", help="Run 1 poll cycle and exit")
    parser.add_argument("--source", choices=["local", "tq"], default="local", help="Data source: local (read local live bars, default) or tq (direct Tianqin API)")
    args = parser.parse_args(argv)

    config = load_monitor_config(args.config)
    ledger = PaperLedger(args.state_dir)

    if args.replay_local:
        hb = run_local_replay(config, ledger, lookback_bars=args.lookback_bars, reset_state=True)
        pos = ledger.load_positions()
        sigs = ledger.load_signals()
        print(
            f"[ReplayLocal] 完成 27 个槽位回放巡检！共生成信号 {len(sigs)} 条 "
            f"(Tier1={hb['tier1_signals_detected']}, Tier2={hb['tier2_signals_detected']}) | "
            f"当前虚拟持仓={len(pos['open_positions'])} 笔, 历史已平仓={len(pos['closed_positions'])} 笔。"
        )
        return

    if args.source == "local":
        run_local_live_monitor(config, ledger, once=args.once)
    else:
        run_live_tq_monitor(config, ledger, once=args.once)


if __name__ == "__main__":
    main()
