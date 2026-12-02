"""Persistent 5-minute Tianqin bar-close signal monitor & local replay seed tool.

Architecture (v3 — Direct Strategy Adapter):
- Zero manual strategy re-implementation: directly loads the target `run.py` (e.g. Run 43, Run 44, Run 45)
  via `run_strategy_adapter.py` and executes its native `generate_clean_signals`,
  `simulate_single_exit_trajectory`, and `Safe_Pyramiding` portfolio filter.
- Supports both historical chart replay (`--replay-local`) and real-time 5-minute monitoring
  (`--source local` / `--source tq`).

Usage:
1. Replay from local Tianqin data using default Run (Run 43) or a specific Run:
   python3 live_monitor/monitor_daemon.py --replay-local --run 43

2. Run one live poll cycle (local live files or direct Tianqin):
   python3 live_monitor/monitor_daemon.py --once --source local
   runtime/venvs/collectors/bin/python live_monitor/monitor_daemon.py --once --source tq

3. Run persistent 5-minute aligned live monitor:
   python3 live_monitor/monitor_daemon.py --source local
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
import time
from datetime import datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for p in (HERE, PROJECT_ROOT, PROJECT_ROOT / "e08_backtest", PROJECT_ROOT / "research-ui", PROJECT_ROOT / "data-collection-route" / "tianqin"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core
from paper_ledger import PaperLedger, _atomic_write_json
from signal_detector import (
    build_snapshot_dataset,
    epoch_shanghai_wall_clock,
    evaluate_bar_index,
    normalize_completed_bars,
)
from fractal_detector import FRACTAL_TOP5_PAIRS
from run_strategy_adapter import evaluate_pair_with_run_module, resolve_run_script
from shadow_exit_ledger import update_shadow_exit_ledgers
from shadow_strategy_ledger import (
    PINNED_SCAN_START_TS,
    _pinned_min_sig_idx,
    _trim_bars_keeping_pinned_warmup,
    update_shadow_strategy_ledgers,
)
from incubator.runner import update_incubator_ledgers
from telegram_notifier import notify_strategy_events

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


def sync_all_pairs_with_run_engine(
    config: dict[str, Any],
    ledger: PaperLedger,
    all_bars_cache: dict[tuple[str, str], list[dict[str, Any]]],
    *,
    lookback_bars: int | None = None,
    enable_live_tail: bool = True,
    sync_shadow_ledgers: bool = True,
    sync_incubator: bool = False,
    active_incubator_ids: set[str] | list[str] | None = None,
) -> dict[str, Any]:
    """Execute the configured `run.py` strategy engine directly across all symbols and fractal pairs,
    preserving user review marks and writing snapshots, signals_index.json, and positions.json.
    """
    eng_cfg = config.get("strategy_engine") or {}
    run_spec = str(eng_cfg.get("run", "43"))
    entry_mode = str(eng_cfg.get("entry_mode", "S4B_pure_sync"))
    sideways_filter = str(eng_cfg.get("sideways_filter", "F2_anti_chop"))
    exit_mode = str(eng_cfg.get("exit_mode", "X1_mfe_decel"))
    position_mode = str(eng_cfg.get("position_mode", "Safe_Pyramiding"))
    hold_bars_max = int(eng_cfg.get("hold_bars_max", 48))
    exclude_counter_river = bool(eng_cfg.get("exclude_counter_river", True))
    small_min_stop_ticks = float(eng_cfg.get("small_min_stop_ticks", 0.0))

    existing_signals = {s["signal_id"]: s for s in ledger.load_signals()}
    old_pos_state = ledger.load_positions()
    raw_old_closed = old_pos_state.get("closed_positions") or []
    existing_closed = {
        p["signal_id"]: p for p in raw_old_closed if isinstance(p, dict) and p.get("signal_id")
    }
    symbols = config["symbols"]
    fractal_pairs = config.get("fractal_pairs", FRACTAL_TOP5_PAIRS)

    all_signals: list[dict[str, Any]] = []
    all_open_positions: list[dict[str, Any]] = []
    all_closed_positions: list[dict[str, Any]] = []
    new_signals: list[dict[str, Any]] = []
    pending_snaps: dict[str, tuple[dict[str, Any], list[dict[str, Any]], str, str, str, str]] = {}
    window_start_by_slot: dict[tuple[str, str, str], int] = {}
    resolved_script = str(resolve_run_script(run_spec).parent.name)
    pair_eval_pos_mode = "Blind_Overlap" if position_mode == "Safe_Pyramiding" else position_mode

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
            if not macro_bars or not micro_bars or len(macro_bars) < 65 or len(micro_bars) < 65:
                continue

            min_sig_idx = _pinned_min_sig_idx(micro_bars, lookback_bars)
            window_start_by_slot[(sym, macro_tf, micro_tf)] = int(micro_bars[min_sig_idx]["time"])
            res = evaluate_pair_with_run_module(
                macro_bars,
                micro_bars,
                symbol=sym,
                contract_id=cid,
                name=name,
                macro_tf=macro_tf,
                micro_tf=micro_tf,
                pair_role=role,
                pair_tag=tag,
                run_spec=run_spec,
                entry_mode=entry_mode,
                sideways_filter=sideways_filter,
                exit_mode=exit_mode,
                position_mode=pair_eval_pos_mode,
                hold_bars_max=hold_bars_max,
                min_signal_idx=min_sig_idx,
                enable_live_tail=enable_live_tail,
                exclude_counter_river=exclude_counter_river,
                small_min_stop_ticks=small_min_stop_ticks,
            )

            for sig in res["signals"]:
                sig_id = sig["signal_id"]
                sig["metrics"]["position_mode"] = position_mode
                if sig_id in existing_signals:
                    old = existing_signals[sig_id]
                    sig["reviewed"] = bool(old.get("reviewed", False))
                    if old.get("review_note") is not None:
                        sig["review_note"] = old["review_note"]
                    if old.get("saved_sample_id") is not None:
                        sig["saved_sample_id"] = old["saved_sample_id"]
                    if old.get("saved_strategy_id") is not None:
                        sig["saved_strategy_id"] = old["saved_strategy_id"]
                pending_snaps[sig_id] = (sig, micro_bars, sym, cid, name, micro_tf)
                all_signals.append(sig)

            for p_rec in res["open_positions"]:
                p_rec["position_mode"] = position_mode
                all_open_positions.append(p_rec)
            for p_rec in res["closed_positions"]:
                p_rec["position_mode"] = position_mode
                all_closed_positions.append(p_rec)

    # Preserve historical signals & closed positions generated by the EXACT SAME engine (Run 48)
    # that slid off the left edge of the current rolling window over 1~6 months, while automatically
    # purging any stale records from a different strategy run.
    current_sig_ids = {s["signal_id"] for s in all_signals}
    for old_id, old_sig in existing_signals.items():
        if old_id in current_sig_ids:
            continue
        m = old_sig.get("metrics") or {}
        if m.get("strategy_run") != resolved_script or m.get("exit_mode") != exit_mode:
            continue
        if exclude_counter_river and m.get("river_state") == "counter_river_headwind":
            continue
        old_micro_tf = old_sig.get("micro_tf") or old_sig.get("timeframe")
        old_stop_ticks = float(
            m.get("stop_ticks")
            or (
                float(m.get("risk_points") or old_sig.get("risk_points") or 0.0) / float(m.get("tick_size") or 1.0)
                if float(m.get("tick_size") or 0.0) > 0
                else 999.0
            )
        )
        if small_min_stop_ticks > 0 and old_micro_tf in ("30m", "15m", "10m", "5m") and old_stop_ticks < small_min_stop_ticks - 1e-9:
            continue
        slot_key = (old_sig.get("symbol"), old_sig.get("macro_tf"), old_sig.get("micro_tf") or old_sig.get("timeframe"))
        win_start = window_start_by_slot.get(slot_key)
        sig_t = int(old_sig.get("signal_time") or 0)
        if win_start is not None and sig_t > 0 and sig_t < win_start and old_sig.get("position_status") == "CLOSED":
            all_signals.append(old_sig)
            current_sig_ids.add(old_id)
            if old_id in existing_closed:
                all_closed_positions.append(existing_closed[old_id])

    # Apply validated Run 48 per-symbol K=1 across all 5 fractal pairs (core.filter_risk_budget_portfolio A0_K1_1R)
    if position_mode == "Safe_Pyramiding":
        k1_cands: list[dict[str, Any]] = []
        for p_rec in all_open_positions + all_closed_positions:
            is_open = p_rec.get("status") == "OPEN"
            k1_cands.append({
                **p_rec,
                "sym": p_rec["symbol"],
                "pair": p_rec.get("branch_cn") or f"{p_rec.get('macro_tf')}->{p_rec.get('timeframe')}",
                "micro_tf": p_rec["timeframe"],
                "sector": core.get_symbol_sector(p_rec["symbol"]),
                "exit_close_ts": int(p_rec["exit_close_ts"]) + (86400 * 365 if is_open else 0),
            })
        acc_k1, _ = core.filter_risk_budget_portfolio(
            k1_cands,
            scheme="A0_K1_1R",
            small_min_stop_ticks=0.0,
            skip_counter_river="none",
        )
        accepted_sig_ids = {str(p_rec["signal_id"]) for p_rec in acc_k1}
        all_signals = [s for s in all_signals if str(s["signal_id"]) in accepted_sig_ids]
        all_open_positions = [p_rec for p_rec in all_open_positions if str(p_rec["signal_id"]) in accepted_sig_ids]
        all_closed_positions = [p_rec for p_rec in all_closed_positions if str(p_rec["signal_id"]) in accepted_sig_ids]

    for sig in all_signals:
        sig_id = sig["signal_id"]
        if sig_id not in pending_snaps:
            continue
        _sig_obj, micro_bars, sym, cid, name, micro_tf = pending_snaps[sig_id]
        if sig_id not in existing_signals:
            new_signals.append(sig)
        n_m = len(micro_bars)
        s_idx = int(sig["bar_index"])
        snap_path = ledger.snapshots_dir / f"{sig_id}.json"
        needs_snap_write = (
            (sig_id not in existing_signals)
            or (not snap_path.is_file())
            or (sig.get("position_status") == "OPEN")
            or ((n_m - 1 - s_idx) <= 85)
        )
        if needs_snap_write:
            snap_bars = micro_bars[max(0, s_idx - 240) : min(n_m, s_idx + 80)]
            snap = build_snapshot_dataset(
                snap_bars,
                symbol=sym,
                contract_id=cid,
                name=name,
                timeframe=micro_tf,
                signal_id=sig_id,
            )
            _atomic_write_json(snap_path, snap)

    all_open_positions.sort(key=lambda x: int(x.get("signal_time") or 0), reverse=True)
    all_closed_positions.sort(key=lambda x: int(x.get("exit_time") or x.get("signal_time") or 0), reverse=True)

    ledger.save_signals(all_signals)
    ledger.save_positions({
        "strategy_engine": {
            "strategy_run": resolved_script,
            "entry_mode": entry_mode,
            "sideways_filter": sideways_filter,
            "exit_mode": exit_mode,
            "position_mode": position_mode,
            "exclude_counter_river": exclude_counter_river,
            "small_min_stop_ticks": small_min_stop_ticks,
            "forward_freeze_date": eng_cfg.get("forward_freeze_date", "2026-11-09"),
        },
        "open_positions": all_open_positions,
        "closed_positions": all_closed_positions,
    })

    # Clean up any stale snapshot files no longer in all_signals
    valid_ids = {s["signal_id"] for s in all_signals}
    for snap_file in ledger.snapshots_dir.glob("*.json"):
        if snap_file.stem not in valid_ids:
            snap_file.unlink(missing_ok=True)

    # Update D-19 shadow exit paper ledgers (X-CH3 primary, X-M20 secondary) alongside X-0
    try:
        update_shadow_exit_ledgers(
            config, ledger.state_dir, all_bars_cache, lookback_bars=lookback_bars
        )
    except Exception as exc:
        print(f"[ShadowLedger] Warning: shadow exit ledger sync failed: {exc}", flush=True)

    # Update D-20 shadow strategy paper ledgers (P-G120 primary, P-H05, P-DRL + Cap-7 portfolios)
    if sync_shadow_ledgers:
        try:
            update_shadow_strategy_ledgers(
                config, ledger.state_dir, all_bars_cache, lookback_bars=lookback_bars
            )
        except Exception as exc:
            print(f"[ShadowStrategyLedger] Warning: shadow strategy ledger sync failed: {exc}", flush=True)

    # Update D-73 forward incubator plugin signals (isolated under state/incubator/)
    if sync_incubator:
        try:
            update_incubator_ledgers(
                config,
                ledger.state_dir,
                all_bars_cache,
                lookback_bars=lookback_bars,
                active_strategy_ids=active_incubator_ids,
            )
        except Exception as exc:
            print(f"[Incubator] Warning: incubator ledger sync failed: {exc}", flush=True)

    return {
        "run_folder": resolved_script,
        "entry_mode": entry_mode,
        "sideways_filter": sideways_filter,
        "exit_mode": exit_mode,
        "position_mode": position_mode,
        "total_signals": len(all_signals),
        "new_signals": new_signals,
        "open_positions": all_open_positions,
        "closed_positions": all_closed_positions,
    }


def run_local_replay(
    config: dict[str, Any],
    ledger: PaperLedger,
    *,
    lookback_bars: int = 450,
    reset_state: bool = True,
) -> dict[str, Any]:
    """Replay recent local Tianqin bars directly through the configured `run.py` strategy module."""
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
    all_bars_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}

    max_load_bars = max(3000, lookback_bars + kline_len)
    for item in symbols:
        sym = item["symbol"]
        cid = item["contract_id"]
        name = item["name"]
        for tf in timeframes:
            try:
                ds = data_adapter.bars(
                    PROJECT_ROOT, sym, tf, limit=max(3000, max_load_bars), contract_id=cid, copy_result=False
                )
                norm_b = normalize_completed_bars(ds.get("bars", []), max_bars=max(3000, max_load_bars))
                all_bars = _trim_bars_keeping_pinned_warmup(norm_b, max_load_bars, warmup_before_pin=650)
                all_bars_cache[(sym, tf)] = all_bars
            except Exception as exc:
                slot_states.append({"symbol": sym, "timeframe": tf, "status": f"error:{type(exc).__name__}"})
                continue

            if len(all_bars) < 65:
                slot_states.append({"symbol": sym, "timeframe": tf, "status": "insufficient_bars", "bars": len(all_bars)})
                continue

            slot_states.append({
                "symbol": sym,
                "name": name,
                "timeframe": tf,
                "status": "ok",
                "last_completed_bar": all_bars[-1]["source_time"],
                "last_close": all_bars[-1]["close"],
            })

    sync_res = sync_all_pairs_with_run_engine(
        config, ledger, all_bars_cache, lookback_bars=lookback_bars, enable_live_tail=True
    )

    heartbeat = {
        "schema": "e08_live_heartbeat/v2",
        "mode": (
            f"replay_local [{sync_res['run_folder']} | {sync_res['entry_mode']} + "
            f"{sync_res['sideways_filter']} + {sync_res['exit_mode']} + {sync_res['position_mode']}]"
        ),
        "strategy_run": sync_res["run_folder"],
        "updated_at": datetime.now(BJ).isoformat(timespec="seconds"),
        "slots_count": len(slot_states),
        "tier1_signals_detected": sync_res["total_signals"],
        "tier2_signals_detected": 0,
        "fractal_signals_detected": sync_res["total_signals"],
        "open_positions_count": len(sync_res["open_positions"]),
        "closed_positions_count": len(sync_res["closed_positions"]),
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


def is_market_trading_now(now_dt: Optional[datetime] = None) -> bool:
    """判断当前时间是否处于国内期货/股指日常交易时段（含准备缓冲期）。"""
    if now_dt is None:
        now_dt = datetime.now(BJ)
    w = now_dt.weekday()  # 0=周一, 6=周日
    t = now_dt.time()

    # 周六 02:35 之后到周日全天：彻底闭市
    if w == 5 and t >= dt_time(2, 35):
        return False
    if w == 6:
        return False
    if w == 0 and t < dt_time(8, 50):
        return False

    # 工作日日盘: 08:50 ~ 11:35 (商品9:00/股指9:30), 12:55 ~ 15:20 (股指13:00/商品13:30/收盘15:00~15:15)
    if dt_time(8, 50) <= t <= dt_time(11, 35) or dt_time(12, 55) <= t <= dt_time(15, 20):
        if w in (0, 1, 2, 3, 4):
            return True

    # 工作日夜盘: 周一至周五晚 20:50 ~ 23:59:59，或周二至周六凌晨 00:00:00 ~ 02:35
    if (w in (0, 1, 2, 3, 4) and t >= dt_time(20, 50)) or (w in (1, 2, 3, 4, 5) and t <= dt_time(2, 35)):
        return True

    return False


def seconds_until_next_5m_boundary(align_offset_sec: int = 5) -> float:
    now = time.time()
    period = 300.0
    next_boundary = (int(now // period) + 1) * period + align_offset_sec
    return max(1.0, next_boundary - now)


def sleep_seconds_for_next_cycle(align_offset_sec: int = 5) -> float:
    """计算下一次轮询休眠时间：盘中等待至下一个 5m 边界（整 5 分钟），闭市期间长休眠 60s。"""
    if is_market_trading_now():
        return seconds_until_next_5m_boundary(align_offset_sec)
    return 60.0


def _dispatch_telegram_alerts(
    sync_res: dict[str, Any],
    state_dir: Path,
    cycle_bars: dict[tuple[str, str], list[dict[str, Any]]],
    config: dict[str, Any] | None = None,
) -> None:
    """Safely send Telegram chart alerts for selected strategies without blocking."""
    # Read user-selected strategy filter from config (defaults to A2 ★ P-G10m_StepBE_W25)
    allowed_list = (config or {}).get("telegram_alert_strategies", ["P-G10m_StepBE_W25"])
    allowed_set = {str(x).strip() for x in allowed_list}

    targets: list[tuple[str, list[dict[str, Any]], list[dict[str, Any]]]] = []

    # Check if live Run48 is explicitly requested
    if any(k in allowed_set for k in ("Run48", "实盘·Run48", "Run48_Base", "all", "*")):
        targets.append(("实盘·Run48", sync_res["open_positions"], sync_res["closed_positions"]))

    shadow_path = Path(state_dir) / "shadow_strategy_ledgers.json"
    if shadow_path.is_file():
        try:
            shadow_data = json.loads(shadow_path.read_text(encoding="utf-8"))
            fw = ((shadow_data.get("standalone_strategies") or {}).get("forward_since_2026_11_09")) or {}
            for key, strat in fw.items():
                if key == "Run48_Base" or not isinstance(strat, dict):
                    continue
                match = (
                    "all" in allowed_set
                    or "*" in allowed_set
                    or key in allowed_set
                    or f"影子·{key}" in allowed_set
                    or (key == "P-G10m_StepBE_W25" and any("P-G10m_StepBE_W25" in a or "A2" in a for a in allowed_set))
                )
                if not match:
                    continue
                label = "A2 ★ P-G10m_StepBE_W25" if key == "P-G10m_StepBE_W25" else f"影子·{key}"
                targets.append((
                    label,
                    list(strat.get("open_positions") or []),
                    list(strat.get("closed_positions") or []),
                ))
            pf_fw = ((shadow_data.get("portfolio_ledgers") or {}).get("forward_since_2026_11_09")) or {}
            for pkey, pstrat in pf_fw.items():
                if not isinstance(pstrat, dict):
                    continue
                match = (
                    "all" in allowed_set
                    or "*" in allowed_set
                    or pkey in allowed_set
                    or f"组合·{pkey}" in allowed_set
                    or (pkey == "PORT_Core3_XCH3_Cap7" and any(k in allowed_set for k in ("Cap7", "组合·Cap7_XCH3")))
                )
                if not match:
                    continue
                label = f"组合·{pkey}"
                targets.append((
                    label,
                    list(pstrat.get("open_positions") or []),
                    list(pstrat.get("closed_positions") or []),
                ))
        except Exception as exc:
            print(f"[TelegramNotifier] Warning: load shadow ledgers failed: {exc}", flush=True)

    # D-73 forward incubator candidates alerting (e.g. cand_scurve_evo2_full_routed, cand_scurve_evo2_gold_ait_5m_2d)
    incubator_allowed = (config or {}).get("telegram_incubator_strategies", [])
    if incubator_allowed:
        sym_map = {str(s.get("symbol")): str(s.get("name") or s.get("symbol")) for s in (config or {}).get("symbols", [])}
        inc_dir = Path(state_dir) / "incubator"
        for inc_sid in incubator_allowed:
            inc_file = inc_dir / f"{inc_sid}.json"
            if not inc_file.is_file():
                continue
            try:
                inc_data = json.loads(inc_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            raw_label = str(inc_data.get("label") or inc_sid)
            if "Evo2·全双核" in raw_label or "full_routed" in inc_sid:
                inc_label = "🌱 预备役·Evo2全核路由"
            elif "Evo2·纯趋势" in raw_label or "gold_ait" in inc_sid:
                inc_label = "🌱 预备役·Evo2单核趋势"
            else:
                inc_label = f"🌱 预备役·{raw_label}"

            open_list: list[dict[str, Any]] = []
            closed_list: list[dict[str, Any]] = []
            for sig in inc_data.get("signals", []):
                if not sig.get("is_forward"):
                    continue
                m = sig.get("model") or {}
                entry = sig.get("entry") or {}
                res = sig.get("result") or {}
                sym = str(sig.get("symbol") or "")
                tf = str(sig.get("micro_tf") or "")
                status = str(m.get("status") or "open").upper()
                pos = {
                    "symbol": sym,
                    "name": sym_map.get(sym, sym),
                    "micro_tf": tf,
                    "macro_tf": tf,
                    "direction": str(sig.get("direction") or "long"),
                    "signal_id": str(sig.get("id") or ""),
                    "signal_time": int(sig.get("signal_time") or 0),
                    "entry_time": str(sig.get("trigger_dt") or ""),
                    "signal_source_time": str(sig.get("trigger_dt") or ""),
                    "entry_price": float(entry.get("price") or 0.0),
                    "sl_price": float(entry.get("stop0") or 0.0),
                    "risk_points": float(entry.get("risk") or 0.0),
                    "exit_price": float(m["exit_price"]) if m.get("exit_price") is not None else None,
                    "exit_time": int(m["exit_time"]) if m.get("exit_time") is not None else None,
                    "exit_reason": str(m.get("reason") or "exit"),
                    "exit_reason_cn": "吊灯保护离场" if "sl" in str(m.get("reason") or "") else str(m.get("reason") or "已平仓"),
                    "bars_held": int(m.get("bars_held") or 0),
                    "net_ret_r": float(res.get("net_2t_r") if res.get("net_2t_r") is not None else m.get("net_2t_r") or 0.0),
                    "status": status,
                }
                if status == "CLOSED":
                    closed_list.append(pos)
                else:
                    open_list.append(pos)
            targets.append((inc_label, open_list, closed_list))

    for label, open_list, closed_list in targets:
        try:
            notify_res = notify_strategy_events(
                label,
                open_list,
                closed_list,
                state_dir,
                max_age_minutes=20.0,
                bars_cache=cycle_bars,
            )
            if notify_res["sent_open"] or notify_res["sent_closed"]:
                print(
                    f"[TelegramNotifier] {label} 已推送开仓={len(notify_res['sent_open'])} 笔, "
                    f"平仓={len(notify_res['sent_closed'])} 笔",
                    flush=True,
                )
            for err in notify_res["errors"]:
                print(f"[TelegramNotifier] Warning ({label}): {err}", flush=True)
        except Exception as exc:
            print(f"[TelegramNotifier] Warning ({label}): notify failed: {exc}", flush=True)


def run_live_tq_monitor(config: dict[str, Any], ledger: PaperLedger, *, once: bool = False, lookback_bars: int = 450) -> None:
    """Connect to Tianqin once and evaluate completed bars every 5 minutes using the configured `run.py`."""
    from tqsdk import TqApi, TqAuth, TqSim

    username, password = resolve_tq_credentials()
    symbols = config["symbols"]
    timeframes = config["timeframes"]
    kline_len = max(int(config.get("kline_length", 300)), lookback_bars + 200)
    align_sec = int(config.get("poll_align_seconds", 5))

    print(f"[LiveMonitor] 正在连接天勤服务器 (监控 {len(symbols)} 个标的 × {len(timeframes)} 个周期)...", flush=True)
    api = TqApi(TqSim(), auth=TqAuth(username, password), disable_print=True)
    password = None

    serial_map: dict[tuple[str, str], Any] = {}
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
        last_signatures: dict[tuple[str, str], tuple[str, float, int]] = {}
        cached_sync_res: dict[str, Any] | None = None
        shadow_interval = int(config.get("shadow_sync_interval_seconds", 900))
        incubator_interval = int(config.get("incubator_sync_interval_seconds", 0))
        last_shadow_sync_ts = 0.0
        last_incubator_sync_ts = 0.0
        while True:
            cycle += 1
            t0 = time.perf_counter()
            slot_states: list[dict[str, Any]] = []
            cycle_bars: dict[tuple[str, str], list[dict[str, Any]]] = {}

            current_signatures: dict[tuple[str, str], tuple[str, float, int]] = {}
            for item in symbols:
                sym = item["symbol"]
                name = item["name"]
                for tf in timeframes:
                    sr = serial_map[(sym, tf)]
                    bars = serial_df_to_completed_bars(sr, max_bars=kline_len)
                    cycle_bars[(sym, tf)] = bars
                    if len(bars) < 65:
                        slot_states.append({"symbol": sym, "name": name, "timeframe": tf, "status": "warming_up", "bars": len(bars)})
                        continue
                    latest_bar = bars[-1]
                    slot_states.append({
                        "symbol": sym,
                        "name": name,
                        "timeframe": tf,
                        "status": "ok",
                        "last_completed_bar": latest_bar["source_time"],
                        "last_close": latest_bar["close"],
                    })
                    current_signatures[(sym, tf)] = (
                        str(latest_bar.get("source_time")),
                        round(float(latest_bar.get("close", 0.0)), 4),
                        len(bars),
                    )

            # 核心防发热优化：若所有监控标的最新收盘 Bar 均无推进变化，跳过耗时数分钟的重复计算
            if not once and last_signatures and current_signatures == last_signatures and cached_sync_res is not None:
                elapsed = round(time.perf_counter() - t0, 3)
                heartbeat = {
                    "schema": "e08_live_heartbeat/v2",
                    "mode": f"{'live_tianqin_once' if once else 'live_tianqin_5m_daemon'} [{cached_sync_res['run_folder']}]",
                    "strategy_run": cached_sync_res["run_folder"],
                    "updated_at": datetime.now(BJ).isoformat(timespec="seconds"),
                    "cycle": cycle,
                    "poll_elapsed_seconds": elapsed,
                    "slots_count": len(slot_states),
                    "tier1_signals_detected": cached_sync_res["total_signals"],
                    "tier2_signals_detected": 0,
                    "new_fractal_this_cycle": 0,
                    "open_positions_count": len(cached_sync_res["open_positions"]),
                    "slots": slot_states,
                    "status": "idle_waiting_bars",
                }
                ledger.write_heartbeat_and_dashboard(heartbeat)
                print(
                    f"[LiveMonitor] 第 {cycle} 轮检查: 行情 Bar 未推进，跳过重算 (耗时 {elapsed:.2f}s) | 维持持仓={len(cached_sync_res['open_positions'])}",
                    flush=True,
                )
                wait_sec = sleep_seconds_for_next_cycle(align_sec)
                wake_deadline = time.time() + wait_sec
                while time.time() < wake_deadline:
                    api.wait_update(deadline=min(wake_deadline, time.time() + 1.0))
                continue

            now_ts = time.time()
            active_incubator_list = list((config or {}).get("telegram_incubator_strategies") or [])
            if active_incubator_list:
                active_incubator_list.extend((config or {}).get("incubator_forward_additions") or [])
            should_sync_shadow = (cycle == 1) or (shadow_interval > 0 and (now_ts - last_shadow_sync_ts >= shadow_interval))
            should_sync_incubator = (cycle == 1 and incubator_interval > 0) or (incubator_interval > 0 and (now_ts - last_incubator_sync_ts >= incubator_interval))

            sync_res = sync_all_pairs_with_run_engine(
                config,
                ledger,
                cycle_bars,
                lookback_bars=lookback_bars,
                enable_live_tail=True,
                sync_shadow_ledgers=should_sync_shadow,
                sync_incubator=should_sync_incubator,
                active_incubator_ids=active_incubator_list if active_incubator_list else None,
            )
            if should_sync_shadow:
                last_shadow_sync_ts = time.time()
            if should_sync_incubator:
                last_incubator_sync_ts = time.time()
            last_signatures = current_signatures
            cached_sync_res = sync_res
            for sig in sync_res["new_signals"]:
                print(
                    f"  🔥 [实时新信号 · {sync_res['run_folder']}] {sig['name']} ({sig['symbol']}) "
                    f"{sig['pair_name']} {sig['direction_cn']} @ {sig['entry_price']} | "
                    f"止损 {sig['sl_price']} (1R={sig['risk_points']}点) | {sig['signal_source_time'][:16]}",
                    flush=True,
                )

            elapsed = round(time.perf_counter() - t0, 3)
            heartbeat = {
                "schema": "e08_live_heartbeat/v2",
                "mode": f"{'live_tianqin_once' if once else 'live_tianqin_5m_daemon'} [{sync_res['run_folder']}]",
                "strategy_run": sync_res["run_folder"],
                "updated_at": datetime.now(BJ).isoformat(timespec="seconds"),
                "cycle": cycle,
                "poll_elapsed_seconds": elapsed,
                "slots_count": len(slot_states),
                "tier1_signals_detected": sync_res["total_signals"],
                "tier2_signals_detected": 0,
                "new_fractal_this_cycle": len(sync_res["new_signals"]),
                "open_positions_count": len(sync_res["open_positions"]),
                "slots": slot_states,
            }
            ledger.write_heartbeat_and_dashboard(heartbeat)
            _dispatch_telegram_alerts(sync_res, ledger.state_dir, cycle_bars, config=config)
            print(
                f"[LiveMonitor] 第 {cycle} 轮巡检完成 (耗时 {elapsed:.2f}s) | "
                f"策略源={sync_res['run_folder']} | 本轮新增={len(sync_res['new_signals'])}, "
                f"当前持仓={len(sync_res['open_positions'])}, 历史平仓={len(sync_res['closed_positions'])}",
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


def is_futures_trading_time(dt: datetime) -> bool:
    """Check if China domestic futures market is open at dt (Asia/Shanghai timezone).
    Standard sessions (Mon-Fri):
      - Morning: 08:55 ~ 11:35
      - Afternoon: 13:25 ~ 15:05
      - Night: 20:55 ~ 23:59:59 (Mon-Fri)
      - Overnight: 00:00 ~ 02:35 (Tue-Sat)
    """
    weekday = dt.weekday()  # 0=Mon, 1=Tue, ..., 4=Fri, 5=Sat, 6=Sun
    cur_time = dt.time()

    if 0 <= weekday <= 4:
        if dt_time(8, 55) <= cur_time <= dt_time(11, 35):
            return True
        if dt_time(13, 25) <= cur_time <= dt_time(15, 5):
            return True
        if dt_time(20, 55) <= cur_time <= dt_time(23, 59, 59):
            return True

    if 1 <= weekday <= 5:
        if dt_time(0, 0) <= cur_time <= dt_time(2, 35):
            return True

    return False


def check_and_revive_collector_if_needed(project_root: Path) -> None:
    """Watchdog: during trading hours, auto-revive Tianqin collector if stopped or dead."""
    now_bj = datetime.now(BJ)
    if not is_futures_trading_time(now_bj):
        return

    state_dir = project_root / "runtime" / "state" / "tianqin-live-market"
    hb_file = state_dir / "heartbeat.json"

    collector_alive = False
    if hb_file.exists():
        try:
            hb = json.loads(hb_file.read_text(encoding="utf-8"))
            status = hb.get("status")
            pid = hb.get("pid")
            if status != "stopped" and pid:
                try:
                    os.kill(int(pid), 0)
                    collector_alive = True
                except (OSError, ValueError):
                    collector_alive = False
        except Exception:
            collector_alive = False

    if not collector_alive:
        try:
            res = subprocess.run(["pgrep", "-f", "data-collection-route/tianqin/live_collector.py"], capture_output=True, text=True)
            if res.returncode == 0 and res.stdout.strip():
                collector_alive = True
        except Exception:
            pass

    if not collector_alive:
        print("[LiveMonitor Watchdog] ⚠️ 盘中检测到天勤实时采集器未运行，正在自动拉起采集器守护进程...", flush=True)
        start_script = project_root / "start-tianqin-live-collector.sh"
        if start_script.is_file() and os.access(start_script, os.X_OK):
            try:
                subprocess.Popen(
                    [str(start_script), "--no-monitor"],
                    cwd=str(project_root),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception as e:
                print(f"[LiveMonitor Watchdog] 自动拉起采集器失败: {e}", flush=True)


def run_local_live_monitor(
    config: dict[str, Any],
    ledger: PaperLedger,
    *,
    once: bool = False,
    poll_interval_sec: float = 5.0,
    lookback_bars: int = 450,
) -> dict[str, Any]:
    """Evaluate signals from local live market data every 5 minutes using the configured `run.py`."""
    import data_adapter

    symbols = config["symbols"]
    timeframes = config["timeframes"]
    kline_len = int(config.get("kline_length", 300))
    align_sec = int(config.get("poll_align_seconds", 5))

    print(f"[LiveMonitor Local] 启动纯本地监控守护进程 (监控 {len(symbols)} 个标的 × {len(timeframes)} 个周期)...", flush=True)
    cycle = 0
    last_signatures: dict[tuple[str, str], tuple[str, float, int]] = {}
    cached_sync_res: dict[str, Any] | None = None
    shadow_interval = int(config.get("shadow_sync_interval_seconds", 900))
    incubator_interval = int(config.get("incubator_sync_interval_seconds", 0))
    last_shadow_sync_ts = 0.0
    last_incubator_sync_ts = 0.0

    while True:
        cycle += 1
        check_and_revive_collector_if_needed(PROJECT_ROOT)
        t0 = time.perf_counter()
        slot_states: list[dict[str, Any]] = []
        cycle_bars: dict[tuple[str, str], list[dict[str, Any]]] = {}
        current_signatures: dict[tuple[str, str], tuple[str, float, int]] = {}

        max_load_bars = max(3000, lookback_bars + kline_len)
        for item in symbols:
            sym = item["symbol"]
            cid = item["contract_id"]
            name = item["name"]
            for tf in timeframes:
                try:
                    ds = data_adapter.bars(
                        PROJECT_ROOT, sym, tf, limit=max(3000, max_load_bars), contract_id=cid, copy_result=False
                    )
                    norm_b = normalize_completed_bars(ds.get("bars", []), max_bars=max(3000, max_load_bars))
                    bars = _trim_bars_keeping_pinned_warmup(norm_b, max_load_bars, warmup_before_pin=650)
                    cycle_bars[(sym, tf)] = bars
                except Exception as exc:
                    slot_states.append({"symbol": sym, "timeframe": tf, "status": f"error:{type(exc).__name__}"})
                    continue

                if len(bars) < 65:
                    slot_states.append({"symbol": sym, "name": name, "timeframe": tf, "status": "warming_up", "bars": len(bars)})
                    continue

                latest_bar = bars[-1]
                slot_states.append({
                    "symbol": sym,
                    "name": name,
                    "timeframe": tf,
                    "status": "ok",
                    "bars": len(bars),
                    "last_completed_bar": latest_bar["source_time"],
                    "last_close": latest_bar["close"],
                })
                current_signatures[(sym, tf)] = (
                    str(latest_bar.get("source_time")),
                    round(float(latest_bar.get("close", 0.0)), 4),
                    len(bars),
                )

        # 核心防发热优化：若所有监控标的最新收盘 Bar 均无推进变化，跳过耗时数分钟的重复计算
        if not once and last_signatures and current_signatures == last_signatures and cached_sync_res is not None:
            elapsed = time.perf_counter() - t0
            now_dt = datetime.now(BJ)
            heartbeat = {
                "schema": "e08_live_heartbeat/v2",
                "mode": f"{'local_live_once' if once else 'local_live_daemon'} [{cached_sync_res['run_folder']}]",
                "strategy_run": cached_sync_res["run_folder"],
                "cycle": cycle,
                "updated_at": now_dt.isoformat(timespec="seconds"),
                "poll_elapsed_seconds": round(elapsed, 3),
                "slots_count": len(slot_states),
                "tier1_signals_detected": cached_sync_res["total_signals"],
                "tier2_signals_detected": 0,
                "open_positions_count": len(cached_sync_res["open_positions"]),
                "closed_positions_count": len(cached_sync_res["closed_positions"]),
                "slots": slot_states,
                "status": "idle_waiting_bars",
            }
            ledger.write_heartbeat_and_dashboard(heartbeat)
            print(
                f"[LiveMonitor Local] 第 {cycle} 轮检查: 行情 Bar 未推进，跳过重算 (耗时 {elapsed:.2f}s) | 维持持仓={len(cached_sync_res['open_positions'])}",
                flush=True,
            )
            wait_sec = sleep_seconds_for_next_cycle(align_sec)
            time.sleep(wait_sec)
            continue

        try:
            now_ts = time.time()
            active_incubator_list = list((config or {}).get("telegram_incubator_strategies") or [])
            if active_incubator_list:
                active_incubator_list.extend((config or {}).get("incubator_forward_additions") or [])
            should_sync_shadow = (cycle == 1) or (shadow_interval > 0 and (now_ts - last_shadow_sync_ts >= shadow_interval))
            should_sync_incubator = (cycle == 1 and incubator_interval > 0) or (incubator_interval > 0 and (now_ts - last_incubator_sync_ts >= incubator_interval))

            sync_res = sync_all_pairs_with_run_engine(
                config,
                ledger,
                cycle_bars,
                lookback_bars=lookback_bars,
                enable_live_tail=True,
                sync_shadow_ledgers=should_sync_shadow,
                sync_incubator=should_sync_incubator,
                active_incubator_ids=active_incubator_list if active_incubator_list else None,
            )
            if should_sync_shadow:
                last_shadow_sync_ts = time.time()
            if should_sync_incubator:
                last_incubator_sync_ts = time.time()
            last_signatures = current_signatures
            cached_sync_res = sync_res
            for sig in sync_res["new_signals"]:
                print(
                    f"  🔥 [实时新信号 · {sync_res['run_folder']}] {sig['name']} ({sig['symbol']}) "
                    f"{sig['pair_name']} {sig['direction_cn']} @ {sig['entry_price']} | "
                    f"止损 {sig['sl_price']} (1R={sig['risk_points']}点) | {sig['signal_source_time'][:16]}",
                    flush=True,
                )

            elapsed = time.perf_counter() - t0
            now_dt = datetime.now(BJ)
            heartbeat = {
                "schema": "e08_live_heartbeat/v2",
                "mode": f"{'local_live_once' if once else 'local_live_daemon'} [{sync_res['run_folder']}]",
                "strategy_run": sync_res["run_folder"],
                "cycle": cycle,
                "updated_at": now_dt.isoformat(timespec="seconds"),
                "poll_elapsed_seconds": round(elapsed, 2),
                "slots_count": len(slot_states),
                "tier1_signals_detected": sync_res["total_signals"],
                "tier2_signals_detected": 0,
                "open_positions_count": len(sync_res["open_positions"]),
                "closed_positions_count": len(sync_res["closed_positions"]),
                "slots": slot_states,
            }
            ledger.write_heartbeat_and_dashboard(heartbeat)
            _dispatch_telegram_alerts(sync_res, ledger.state_dir, cycle_bars, config=config)
            print(
                f"[LiveMonitor Local] 第 {cycle} 轮巡检完成 (耗时 {elapsed:.2f}s) | "
                f"策略源={sync_res['run_folder']} | 本轮新增={len(sync_res['new_signals'])}, "
                f"当前持仓={len(sync_res['open_positions'])}, 历史平仓={len(sync_res['closed_positions'])}",
                flush=True,
            )
            if once:
                return heartbeat
        except Exception as exc:
            import traceback
            traceback.print_exc()
            print(f"[LiveMonitor Local] 异常拦截: 本轮巡检发生错误: {exc}，进程保持常驻，将在下轮重试", flush=True)
            if once:
                raise

        wait_sec = sleep_seconds_for_next_cycle(align_sec)
        time.sleep(wait_sec)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Direct Strategy Adapter Live Signal Monitor (Run 43 / Run 44+)")
    parser.add_argument("--config", type=Path, default=HERE / "config.json", help="Path to monitor config.json")
    parser.add_argument("--state-dir", type=Path, default=HERE / "state", help="Path to state output folder")
    parser.add_argument("--replay-local", action="store_true", help="Replay recent local Tianqin bars to populate signals & snapshots")
    parser.add_argument("--lookback-bars", type=int, default=None, help="Number of recent micro bars per slot to scan (0 = full history)")
    parser.add_argument("--once", action="store_true", help="Run 1 poll cycle and exit")
    parser.add_argument("--source", choices=["local", "tq"], default="local", help="Data source: local (read local live bars) or tq (direct Tianqin API)")
    parser.add_argument("--run", type=str, default=None, help="Override strategy run (e.g. '43', '44', 'latest', or folder name)")
    parser.add_argument("--entry-mode", type=str, default=None, help="Override entry_mode (e.g. 'S4B_pure_sync' or 'S5_dual_union')")
    parser.add_argument("--sideways-filter", type=str, default=None, help="Override sideways_filter (e.g. 'F2_anti_chop')")
    parser.add_argument("--exit-mode", type=str, default=None, help="Override exit_mode (e.g. 'X1_mfe_decel')")
    parser.add_argument("--position-mode", type=str, default=None, help="Override position_mode (e.g. 'Safe_Pyramiding' or 'Single_Pos')")
    parser.add_argument("--shadow-sync-interval", type=int, default=None, help="Seconds between full shadow strategy ledger syncs (default: 900s / 15m)")
    parser.add_argument("--sync-incubator", action="store_true", help="Enable candidate incubator ledger evaluation in monitor loop")
    args = parser.parse_args(argv)

    config = load_monitor_config(args.config)
    if args.shadow_sync_interval is not None:
        config["shadow_sync_interval_seconds"] = args.shadow_sync_interval
    if args.sync_incubator:
        config["incubator_sync_interval_seconds"] = 3600
    lookback = int(args.lookback_bars if args.lookback_bars is not None else config.get("lookback_bars", 900))
    eng = config.setdefault("strategy_engine", {})
    if args.run:
        eng["run"] = args.run
    if args.entry_mode:
        eng["entry_mode"] = args.entry_mode
    if args.sideways_filter:
        eng["sideways_filter"] = args.sideways_filter
    if args.exit_mode:
        eng["exit_mode"] = args.exit_mode
    if args.position_mode:
        eng["position_mode"] = args.position_mode

    ledger = PaperLedger(args.state_dir)

    if args.replay_local:
        hb = run_local_replay(config, ledger, lookback_bars=lookback, reset_state=True)
        pos = ledger.load_positions()
        sigs = ledger.load_signals()
        print(
            f"[ReplayLocal] 策略源={hb.get('strategy_run')} | 完成 {hb['slots_count']} 个槽位直通回放！"
            f"共生成信号 {len(sigs)} 条 | 当前虚拟持仓={len(pos['open_positions'])} 笔, "
            f"历史已平仓={len(pos['closed_positions'])} 笔。"
        )
        return

    if args.source == "local":
        run_local_live_monitor(config, ledger, once=args.once, lookback_bars=lookback)
    else:
        run_live_tq_monitor(config, ledger, once=args.once, lookback_bars=lookback)


if __name__ == "__main__":
    main()
