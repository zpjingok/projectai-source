"""Plugin-based forward incubator runner (D-73).

Discovers candidate strategy plugins under `live_monitor/incubator/strategies/*.py`,
evaluates them causally on completed bars using `simulate_shadow_exit`, applies per-(sym, tf)
un-breakeven K=1 filtering, and atomically writes per-strategy state + unified
`live_monitor/state/incubator/signals_index.json` for Workbench visualization.

Does NOT touch formal shadow ledgers (`shadow_strategy_ledger.py`) and does NOT emit
any Markdown dashboards.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
LIVE_MONITOR_DIR = HERE.parent
PROJECT_ROOT = LIVE_MONITOR_DIR.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"

for _p in (LIVE_MONITOR_DIR, PROJECT_ROOT, RESEARCH_UI_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from paper_ledger import _atomic_write_json  # noqa: E402
from shadow_exit_ledger import simulate_shadow_exit  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402

BJ = dt.timezone(dt.timedelta(hours=8))
STRATEGIES_DIR = HERE / "strategies"
SUPPORTED_EXIT_SCHEMES: frozenset[str] = frozenset(("X-CH3_StepBE", "X-CH3_Wait3R", "X-CH3", "X-0", "EXIT_ALERT", "PATTERN_BOX"))
_VALID_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
TF_SECONDS: dict[str, int] = {
    **core.TF_SECONDS,
    "s30m": 1800,
    "s60m": 3600,
    "s120m": 7200,
}


def _strict_close_ts(bar: dict[str, Any], tf: str) -> int:
    """Zero-lookahead bar close timestamp matching `shadow_strategy_ledger._strict_bar_close_ts`."""
    t_open = int(bar["time"])
    t_base = t_open + int(TF_SECONDS.get(tf, 3600))
    if tf != "2d":
        return t_base
    cands = [t_base]
    td = bar.get("trading_date")
    if isinstance(td, str) and len(td) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(f"{td[:10]}T00:00:00+08:00") + 86400)
    be = bar.get("bar_end")
    if isinstance(be, str) and len(be) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(be))
    return max(cands)


def _safe_tick_size(symbol: str) -> float:
    try:
        return float(core.get_symbol_tick(symbol))
    except KeyError:
        return 1.0


def _parse_start_date_ts(start_date: str) -> int:
    return int(dt.datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def discover_strategies(strategies_dir: Path | None = None) -> list[dict[str, Any]]:
    """Scan `strategies_dir` for active `*.py` plugins (skipping `_*` files and subdirectories)."""
    target_dir = Path(strategies_dir or STRATEGIES_DIR)
    if not target_dir.is_dir():
        return []

    discovered: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for path in sorted(target_dir.glob("*.py")):
        if path.name.startswith("_"):
            continue
        try:
            raw_bytes = path.read_bytes()
            code_sha12 = hashlib.sha256(raw_bytes).hexdigest()[:12]
            mod_name = f"live_monitor.incubator.strategies.{path.stem}_{code_sha12}"
            spec = importlib.util.spec_from_file_location(mod_name, path)
            if spec is None or spec.loader is None:
                print(f"[Incubator] Warning: unable to build import spec for {path}", flush=True)
                continue
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            strategy_id = getattr(mod, "STRATEGY_ID", None)
            label = getattr(mod, "LABEL", None)
            start_date = getattr(mod, "START_DATE", None)
            timeframes = getattr(mod, "TIMEFRAMES", None)
            regime_fn = getattr(mod, "REGIME_FN", None) or getattr(mod, "evaluate_regime", None)
            regime_gate_fn = getattr(mod, "REGIME_GATE_FN", None) or getattr(mod, "filter_signal_by_regime", None)
            detect_fn = getattr(mod, "detect_signals", None) or getattr(mod, "ENTRY_FN", None)
            exit_fn = getattr(mod, "EXIT_FN", None) or getattr(mod, "simulate_exit", None)
            default_scheme = "CUSTOM" if callable(exit_fn) else "X-CH3_StepBE"
            exit_scheme = getattr(mod, "EXIT_SCHEME", default_scheme)

            if not isinstance(strategy_id, str) or not _VALID_ID_RE.match(strategy_id):
                print(f"[Incubator] Warning: invalid STRATEGY_ID in {path.name}: {strategy_id!r}", flush=True)
                continue
            if strategy_id in seen_ids:
                print(f"[Incubator] Warning: duplicate STRATEGY_ID '{strategy_id}' in {path.name}, skipping", flush=True)
                continue
            if not isinstance(label, str) or not label.strip():
                label = strategy_id
            if not isinstance(start_date, str):
                print(f"[Incubator] Warning: invalid START_DATE in {path.name}: {start_date!r}", flush=True)
                continue
            try:
                start_ts = _parse_start_date_ts(start_date)
            except ValueError:
                print(f"[Incubator] Warning: START_DATE must be YYYY-MM-DD in {path.name}: {start_date!r}", flush=True)
                continue
            if not isinstance(timeframes, (tuple, list)) or not timeframes or not all(
                isinstance(tf, str) and tf.strip() for tf in timeframes
            ):
                print(f"[Incubator] Warning: invalid TIMEFRAMES in {path.name}: {timeframes!r}", flush=True)
                continue
            if exit_fn is not None:
                if not callable(exit_fn):
                    print(f"[Incubator] Warning: EXIT_FN/simulate_exit in {path.name} is not callable", flush=True)
                    continue
                if not isinstance(exit_scheme, str) or not exit_scheme.strip():
                    exit_scheme = "CUSTOM"
            elif not isinstance(exit_scheme, str) or exit_scheme not in SUPPORTED_EXIT_SCHEMES:
                print(
                    f"[Incubator] Warning: unsupported EXIT_SCHEME '{exit_scheme}' in {path.name}; "
                    f"expected one of {sorted(SUPPORTED_EXIT_SCHEMES)}",
                    flush=True,
                )
                continue
            if not callable(detect_fn):
                print(f"[Incubator] Warning: missing callable detect_signals/ENTRY_FN in {path.name}", flush=True)
                continue

            seen_ids.add(strategy_id)
            discovered.append({
                "strategy_id": strategy_id,
                "label": label.strip(),
                "start_date": start_date,
                "start_ts": start_ts,
                "timeframes": tuple(dict.fromkeys(str(tf).strip() for tf in timeframes)),
                "exit_scheme": exit_scheme.strip(),
                "detect_signals": detect_fn,
                "regime_fn": regime_fn if callable(regime_fn) else None,
                "regime_gate_fn": regime_gate_fn if callable(regime_gate_fn) else None,
                "exit_fn": exit_fn if callable(exit_fn) else None,
                "code_sha12": code_sha12,
                "path": str(path),
                "module": mod,
            })
        except Exception as exc:
            print(f"[Incubator] Warning: failed loading plugin {path.name}: {exc}", flush=True)
    return discovered


def _filter_single_slot_k1(cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply causal un-breakeven K=1 filter within a single (strategy, symbol, tf) stream."""
    ordered = sorted(cands, key=lambda c: (int(c["_sig_idx"]), int(c["_entry_idx"]), int(c["_side"])))
    accepted: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    for cand in ordered:
        c_entry = int(cand["_entry_idx"])
        next_active: list[dict[str, Any]] = []
        for t in active:
            be_idx = t.get("_breakeven_idx")
            if be_idx is not None and int(be_idx) < c_entry:
                continue
            if (not t.get("_still_open")) and int(t["_exit_idx"]) < c_entry:
                continue
            next_active.append(t)
        active = next_active
        if not active:
            accepted.append(cand)
            active.append(cand)
    return accepted


def _build_signal_record(
    *,
    strategy_id: str,
    label: str,
    start_date: str,
    symbol: str,
    tf: str,
    sig_time: int,
    direction: str,
    is_forward: bool,
    note: str,
    entry: dict[str, Any],
    model: dict[str, Any],
    result: dict[str, Any],
    signal_kind: str = "entry",
    box: dict[str, Any] | None = None,
) -> dict[str, Any]:
    trigger_dt = dt.datetime.fromtimestamp(sig_time, dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
    rec = {
        "id": f"inc:{strategy_id}:{symbol}:{tf}:{sig_time}:{direction}",
        "strategy_id": strategy_id,
        "label": label,
        "signal_kind": signal_kind,
        "start_date": start_date,
        "symbol": symbol,
        "micro_tf": tf,
        "direction": direction,
        "signal_time": sig_time,
        "trigger_dt": trigger_dt,
        "is_forward": is_forward,
        "note": note,
        "entry": entry,
        "model": model,
        "result": result,
    }
    if box is not None:
        rec["box"] = box
    return rec


def _evaluate_strategy(
    strat: dict[str, Any],
    symbols: list[dict[str, Any]],
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]],
    prep_cache: dict[tuple[str, str], dict[str, Any]],
    strict_close_cache: dict[tuple[str, str], list[int]],
    *,
    lookback_bars: int,
    prior_file: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    strategy_id = strat["strategy_id"]
    label = strat["label"]
    start_date = strat["start_date"]
    start_ts = strat["start_ts"]
    timeframes = strat["timeframes"]
    exit_scheme = strat["exit_scheme"]
    detect_fn = strat["detect_signals"]
    regime_fn = strat.get("regime_fn")
    regime_gate_fn = strat.get("regime_gate_fn")
    exit_fn = strat.get("exit_fn")
    code_sha12 = strat["code_sha12"]

    records: list[dict[str, Any]] = []
    min_scanned_sig_time_by_slot: dict[tuple[str, str], int] = {}

    for item in symbols:
        sym = str(item["symbol"])
        name = str(item.get("name") or sym)
        tick_size = _safe_tick_size(sym)
        sym_bars_by_tf = {
            tf_k: b_list
            for (s_k, tf_k), b_list in bars_cache.items()
            if s_k == sym and b_list
        }
        for tf in timeframes:
            bars = sym_bars_by_tf.get(tf)
            if not bars:
                continue
            n_bars = len(bars)
            strict_close_list = strict_close_cache.get((sym, tf))
            if strict_close_list is None:
                tf_sec = int(TF_SECONDS.get(tf, 3600))
                strict_close_list = [int(b["time"]) + tf_sec for b in bars]
                strict_close_cache[(sym, tf)] = strict_close_list

            roll_start = max(0, n_bars - (min(lookback_bars, 250) if exit_scheme == "PATTERN_BOX" else lookback_bars))
            start_idx_by_ts = next((i for i, ts in enumerate(strict_close_list) if ts >= start_ts), n_bars)
            min_sig_idx = roll_start if exit_scheme == "PATTERN_BOX" else min(roll_start, start_idx_by_ts)
            if min_sig_idx < n_bars:
                min_scanned_sig_time_by_slot[(sym, tf)] = int(bars[min_sig_idx]["time"])

            regime_ctx = None
            if callable(regime_fn):
                try:
                    regime_ctx = regime_fn(sym, tf, bars, sym_bars_by_tf)
                except Exception as exc:
                    print(
                        f"[Incubator] Warning: {strategy_id} regime_fn failed on ({sym}, {tf}): {exc}",
                        flush=True,
                    )
                    continue

            try:
                raw_signals = detect_fn(sym, tf, bars, sym_bars_by_tf) or []
            except Exception as exc:
                print(
                    f"[Incubator] Warning: {strategy_id} failed on ({sym}, {tf}): {exc}",
                    flush=True,
                )
                continue

            if not isinstance(raw_signals, list):
                continue
            if callable(regime_gate_fn):
                raw_signals = [
                    r for r in raw_signals
                    if isinstance(r, dict) and regime_gate_fn(r, regime_ctx)
                ]

            prep_micro = prep_cache.get((sym, tf))
            if prep_micro is None:
                prep_micro = core.prepare_series(bars, include_long_mas=False)
                prep_cache[(sym, tf)] = prep_micro
            m2m = list(range(n_bars))

            if exit_scheme == "PATTERN_BOX":
                for raw in raw_signals:
                    if not isinstance(raw, dict):
                        continue
                    try:
                        sig_idx = int(raw["sig_idx"])
                        side = int(raw["side"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if side not in (1, -1) or not (0 <= sig_idx < n_bars):
                        continue
                    if sig_idx < min_sig_idx and strict_close_list[sig_idx] < start_ts:
                        continue

                    start_idx = int(raw.get("start_idx", sig_idx))
                    if start_idx < 0 or start_idx > sig_idx:
                        start_idx = sig_idx
                    start_time = int(bars[start_idx]["time"])
                    sig_time = int(bars[sig_idx]["time"])
                    close_p = float(bars[sig_idx]["close"])
                    try:
                        box_low = float(raw["box_low"]) if raw.get("box_low") is not None else min(
                            float(bars[k]["low"]) for k in range(start_idx, sig_idx + 1)
                        )
                        box_high = float(raw["box_high"]) if raw.get("box_high") is not None else max(
                            float(bars[k]["high"]) for k in range(start_idx, sig_idx + 1)
                        )
                    except (TypeError, ValueError):
                        continue
                    if not (math.isfinite(box_low) and math.isfinite(box_high) and box_high >= box_low):
                        continue

                    raw_ref = raw.get("ref_price") if raw.get("ref_price") is not None else raw.get("sl_price")
                    ref_price = float(raw_ref) if raw_ref is not None else (box_low if side == 1 else box_high)
                    direction = "long" if side == 1 else "short"
                    trig = str(raw.get("trig") or "pattern_box")
                    note = str(raw.get("note") or "")
                    box_label = str(raw.get("box_label") or label)
                    is_forward = strict_close_list[sig_idx] >= start_ts
                    span_bars = sig_idx - start_idx + 1

                    records.append(_build_signal_record(
                        strategy_id=strategy_id,
                        label=label,
                        signal_kind="pattern_box",
                        start_date=start_date,
                        symbol=sym,
                        tf=tf,
                        sig_time=sig_time,
                        direction=direction,
                        is_forward=is_forward,
                        note=note,
                        box={
                            "start_time": start_time,
                            "end_time": sig_time,
                            "low": round(box_low, 6),
                            "high": round(box_high, 6),
                            "bars": span_bars,
                            "label": box_label,
                        },
                        entry={
                            "time": sig_time,
                            "price": round(close_p, 4),
                            "stop0": round(ref_price, 4),
                            "risk": round(abs(ref_price - close_p), 4),
                        },
                        model={
                            "status": "observed",
                            "reason": trig,
                            "R": None,
                            "net_2t_r": None,
                            "bars_held": span_bars,
                        },
                        result={
                            "status": "observed",
                            "R": None,
                            "net_2t_r": None,
                        },
                    ))
                continue

            if exit_scheme == "EXIT_ALERT":
                for raw in raw_signals:
                    if not isinstance(raw, dict):
                        continue
                    try:
                        sig_idx = int(raw["sig_idx"])
                        side = int(raw["side"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if side not in (1, -1) or not (0 <= sig_idx < n_bars):
                        continue
                    if sig_idx < min_sig_idx and strict_close_list[sig_idx] < start_ts:
                        continue

                    close_p = float(bars[sig_idx]["close"])
                    raw_ref = raw.get("ref_price") if raw.get("ref_price") is not None else raw.get("sl_price")
                    if raw_ref is not None:
                        try:
                            ref_price = float(raw_ref)
                        except (TypeError, ValueError):
                            continue
                    else:
                        ref_price = float(bars[sig_idx]["high"] if side == 1 else bars[sig_idx]["low"])
                    if not (math.isfinite(close_p) and close_p > 0 and math.isfinite(ref_price) and ref_price > 0):
                        continue

                    sig_time = int(bars[sig_idx]["time"])
                    direction = "long" if side == 1 else "short"
                    trig = str(raw.get("trig") or "exit_alert")
                    note = str(raw.get("note") or "")
                    is_forward = strict_close_list[sig_idx] >= start_ts

                    after_bars = bars[sig_idx + 1 : min(n_bars, sig_idx + 6)]
                    bars_after = len(after_bars)
                    atr_v = prep_micro["A"][sig_idx]
                    if bars_after > 0 and atr_v is not None and math.isfinite(float(atr_v)) and float(atr_v) > 0:
                        aj = float(atr_v)
                        min_l = min(float(b["low"]) for b in after_bars)
                        max_h = max(float(b["high"]) for b in after_bars)
                        if side == 1:
                            post_rev_atr = round((close_p - min_l) / aj, 2)
                            post_cont_atr = round((max_h - close_p) / aj, 2)
                        else:
                            post_rev_atr = round((max_h - close_p) / aj, 2)
                            post_cont_atr = round((close_p - min_l) / aj, 2)
                    else:
                        post_rev_atr = None
                        post_cont_atr = None

                    alert_status = "active" if bars_after == 0 else ("observing" if bars_after < 5 else "verified")
                    records.append(_build_signal_record(
                        strategy_id=strategy_id,
                        label=label,
                        signal_kind="exit_alert",
                        start_date=start_date,
                        symbol=sym,
                        tf=tf,
                        sig_time=sig_time,
                        direction=direction,
                        is_forward=is_forward,
                        note=note,
                        entry={
                            "time": sig_time,
                            "price": round(close_p, 4),
                            "stop0": round(ref_price, 4),
                            "risk": round(abs(ref_price - close_p), 4),
                        },
                        model={
                            "status": alert_status,
                            "exit_time": sig_time,
                            "exit_price": round(close_p, 4),
                            "reason": trig,
                            "R": None,
                            "net_2t_r": None,
                            "bars_held": bars_after,
                            "post_rev_atr": post_rev_atr,
                            "post_cont_atr": post_cont_atr,
                        },
                        result={
                            "status": alert_status,
                            "R": None,
                            "net_2t_r": None,
                            "post_rev_atr": post_rev_atr,
                            "post_cont_atr": post_cont_atr,
                        },
                    ))
                continue

            slot_cands: list[dict[str, Any]] = []
            for raw in raw_signals:
                if not isinstance(raw, dict):
                    continue
                try:
                    sig_idx = int(raw["sig_idx"])
                    side = int(raw["side"])
                    sl_price = float(raw["sl_price"])
                except (KeyError, TypeError, ValueError):
                    continue
                if side not in (1, -1) or not (0 <= sig_idx < n_bars) or not math.isfinite(sl_price) or sl_price <= 0:
                    continue
                if sig_idx < min_sig_idx and strict_close_list[sig_idx] < start_ts:
                    continue

                entry_idx = int(raw["entry_idx"]) if raw.get("entry_idx") is not None else (sig_idx + 1)
                if entry_idx < sig_idx:
                    continue

                if entry_idx >= n_bars:
                    entry_p = float(raw["entry_p"]) if raw.get("entry_p") is not None else float(bars[sig_idx]["close"])
                elif raw.get("entry_p") is not None:
                    entry_p = float(raw["entry_p"])
                elif entry_idx == sig_idx:
                    entry_p = float(bars[sig_idx]["close"])
                else:
                    entry_p = float(bars[entry_idx]["open"])

                if not math.isfinite(entry_p) or entry_p <= 0:
                    continue
                if (side == 1 and entry_p <= sl_price) or (side == -1 and entry_p >= sl_price):
                    continue
                risk = abs(entry_p - sl_price)
                if risk <= 0:
                    continue

                sig_time = int(bars[sig_idx]["time"])
                direction = "long" if side == 1 else "short"
                note = str(raw.get("note") or "")
                is_forward = strict_close_list[sig_idx] >= start_ts

                if entry_idx >= n_bars:
                    rec = _build_signal_record(
                        strategy_id=strategy_id,
                        label=label,
                        start_date=start_date,
                        symbol=sym,
                        tf=tf,
                        sig_time=sig_time,
                        direction=direction,
                        is_forward=is_forward,
                        note=note,
                        entry={
                            "time": sig_time,
                            "price": round(entry_p, 4),
                            "stop0": round(sl_price, 4),
                            "risk": round(risk, 4),
                        },
                        model={
                            "status": "open",
                            "exit_time": None,
                            "exit_price": None,
                            "reason": "pending_open",
                            "R": None,
                            "net_2t_r": None,
                            "bars_held": 0,
                        },
                        result={
                            "status": "open",
                            "R": None,
                            "net_2t_r": None,
                        },
                    )
                    slot_cands.append({
                        "_sig_idx": sig_idx,
                        "_entry_idx": entry_idx,
                        "_side": side,
                        "_breakeven_idx": None,
                        "_exit_idx": entry_idx,
                        "_still_open": True,
                        "record": rec,
                    })
                    continue

                tr = {
                    "signal_id": f"inc:{strategy_id}:{sym}:{tf}:{sig_time}:{direction}",
                    "sym": sym,
                    "symbol": sym,
                    "name": name,
                    "pair": f"Inc:{tf}",
                    "macro_tf": tf,
                    "micro_tf": tf,
                    "side": side,
                    "entry_idx": entry_idx,
                    "entry_p": entry_p,
                    "sl_p": sl_price,
                    "risk": risk,
                    "tick_size": tick_size,
                    "sim_start_idx": entry_idx if entry_idx > sig_idx else (entry_idx + 1),
                    "_strict_close_ts": strict_close_list,
                }
                if callable(exit_fn):
                    sim = exit_fn(tr, bars, prep_micro, sym_bars_by_tf, regime_ctx)
                else:
                    sim = simulate_shadow_exit(
                        tr,
                        exit_scheme,
                        prep_micro,
                        bars,
                        prep_micro,
                        m2m,
                        enable_live_tail=True,
                    )
                is_open = bool(sim.get("still_open") or sim.get("status") == "OPEN")
                entry_time = int(bars[entry_idx]["time"])
                rec = _build_signal_record(
                    strategy_id=strategy_id,
                    label=label,
                    start_date=start_date,
                    symbol=sym,
                    tf=tf,
                    sig_time=sig_time,
                    direction=direction,
                    is_forward=is_forward,
                    note=note,
                    entry={
                        "time": entry_time,
                        "price": round(entry_p, 4),
                        "stop0": round(sl_price, 4),
                        "risk": round(risk, 4),
                    },
                    model={
                        "status": "open" if is_open else "closed",
                        "exit_time": None if is_open else sim.get("exit_time"),
                        "exit_price": None if is_open else sim.get("exit_price"),
                        "reason": "open" if is_open else sim.get("exit_reason"),
                        "R": sim.get("ret_r"),
                        "net_2t_r": sim.get("net_2t_r"),
                        "bars_held": sim.get("bars_held"),
                    },
                    result={
                        "status": "open" if is_open else "closed",
                        "R": sim.get("ret_r"),
                        "net_2t_r": sim.get("net_2t_r"),
                    },
                )
                slot_cands.append({
                    "_sig_idx": sig_idx,
                    "_entry_idx": entry_idx,
                    "_side": side,
                    "_breakeven_idx": sim.get("breakeven_idx"),
                    "_exit_idx": int(sim.get("exit_idx", entry_idx)),
                    "_still_open": is_open,
                    "record": rec,
                })

            for kept in _filter_single_slot_k1(slot_cands):
                records.append(kept["record"])

    # Preserve closed forward trades that aged past the left edge of the scanned window
    # ONLY when strategy code, start_date, and exit_scheme are unchanged.
    by_id: dict[str, dict[str, Any]] = {r["id"]: r for r in records}
    if prior_file.is_file():
        try:
            prior = json.loads(prior_file.read_text(encoding="utf-8"))
            if (
                isinstance(prior, dict)
                and prior.get("strategy_id") == strategy_id
                and prior.get("start_date") == start_date
                and prior.get("exit_scheme") == exit_scheme
                and prior.get("code_sha12") == code_sha12
            ):
                for old_r in prior.get("signals") or []:
                    if not isinstance(old_r, dict) or not old_r.get("is_forward"):
                        continue
                    old_status = (old_r.get("model") or {}).get("status")
                    done_status = (
                        "verified"
                        if exit_scheme == "EXIT_ALERT"
                        else ("observed" if exit_scheme == "PATTERN_BOX" else "closed")
                    )
                    if old_status != done_status:
                        continue
                    rid = old_r.get("id")
                    if not rid or rid in by_id:
                        continue
                    slot_min = min_scanned_sig_time_by_slot.get((old_r.get("symbol", ""), old_r.get("micro_tf", "")))
                    if slot_min is not None and int(old_r.get("signal_time") or 0) < slot_min:
                        by_id[rid] = old_r
        except Exception:
            pass

    merged = sorted(by_id.values(), key=lambda r: (-int(r["signal_time"]), r["symbol"], r["micro_tf"], r["id"]))
    if exit_scheme == "EXIT_ALERT":
        fwd_alerts = [r for r in merged if r.get("is_forward")]
        fwd_closed = [r for r in fwd_alerts if (r.get("model") or {}).get("status") == "verified"]
        fwd_open = [r for r in fwd_alerts if (r.get("model") or {}).get("status") in ("active", "observing")]
    elif exit_scheme == "PATTERN_BOX":
        fwd_alerts = [r for r in merged if r.get("is_forward")]
        fwd_closed = fwd_alerts
        fwd_open = []
    else:
        fwd_alerts = []
        fwd_closed = [r for r in merged if r.get("is_forward") and (r.get("model") or {}).get("status") == "closed"]
        fwd_open = [r for r in merged if r.get("is_forward") and (r.get("model") or {}).get("status") == "open"]

    summary = {
        "id": strategy_id,
        "label": label,
        "signal_kind": (
            "exit_alert"
            if exit_scheme == "EXIT_ALERT"
            else ("pattern_box" if exit_scheme == "PATTERN_BOX" else "entry")
        ),
        "start_date": start_date,
        "exit_scheme": exit_scheme,
        "timeframes": list(timeframes),
        "forward_alerts": len(fwd_alerts),
        "forward_closed": len(fwd_closed),
        "forward_open": len(fwd_open),
        "forward_net_r": round(sum(float((r.get("result") or {}).get("R") or 0.0) for r in fwd_closed), 2),
        "forward_net_2t_r": round(sum(float((r.get("result") or {}).get("net_2t_r") or 0.0) for r in fwd_closed), 2),
    }
    strat_payload = {
        "schema": "incubator_strategy_ledger/v1",
        "updated_at": dt.datetime.now(BJ).isoformat(timespec="seconds"),
        "strategy_id": strategy_id,
        "label": label,
        "start_date": start_date,
        "exit_scheme": exit_scheme,
        "code_sha12": code_sha12,
        "summary": summary,
        "signals": merged,
    }
    return strat_payload, merged


def update_incubator_ledgers(
    config: dict[str, Any],
    state_dir: Path,
    all_bars_cache: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
    *,
    lookback_bars: int | None = None,
    strategies_dir: Path | None = None,
    active_strategy_ids: set[str] | list[str] | None = None,
) -> dict[str, Any]:
    """Discover active incubator plugins, evaluate on completed bars, and atomically update index JSON."""
    state_dir = Path(state_dir)
    inc_dir = state_dir / "incubator"
    inc_dir.mkdir(parents=True, exist_ok=True)

    plugins = discover_strategies(strategies_dir)
    if active_strategy_ids is not None:
        target_set = set(active_strategy_ids)
        plugins = [p for p in plugins if p["strategy_id"] in target_set]
    symbols = list(config.get("symbols") or [])
    lb = int(lookback_bars if lookback_bars is not None else config.get("lookback_bars", 900))
    kline_len = int(config.get("kline_length", 300))
    max_load_bars = max(3000, lb + kline_len)

    bars_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}
    strict_close_cache: dict[tuple[str, str], list[int]] = {}
    if all_bars_cache:
        for key, raw_list in all_bars_cache.items():
            if raw_list:
                bars_cache[key] = normalize_completed_bars(raw_list, max_bars=max(len(raw_list), max_load_bars))

    needed_tfs: set[str] = set()
    for pl in plugins:
        needed_tfs.update(pl["timeframes"])
    if plugins:
        needed_tfs.update(config.get("timeframes") or [])

    if plugins and needed_tfs:
        for item in symbols:
            sym = str(item["symbol"])
            cid = str(item.get("contract_id") or f"tianqin:{sym}")
            for tf in sorted(needed_tfs):
                if (sym, tf) in bars_cache:
                    continue
                try:
                    ds = data_adapter.bars(
                        PROJECT_ROOT, sym, tf, limit=max_load_bars, contract_id=cid, copy_result=False
                    )
                    raw_list = ds.get("bars") or []
                except Exception as exc:
                    print(f"[Incubator] Warning: failed loading bars ({sym}, {tf}): {exc}", flush=True)
                    continue
                norm = normalize_completed_bars(raw_list, max_bars=max_load_bars)
                if norm:
                    bars_cache[(sym, tf)] = norm
                    if tf == "2d":
                        strict_by_open = {
                            int(b["time"]): _strict_close_ts(b, "2d")
                            for b in raw_list
                            if isinstance(b, dict) and b.get("time") is not None and b.get("is_complete") is not False
                        }
                        strict_close_cache[(sym, tf)] = [
                            strict_by_open.get(int(b["time"]), int(b["time"]) + TF_SECONDS["2d"]) for b in norm
                        ]

    prep_cache: dict[tuple[str, str], dict[str, Any]] = {}
    strategy_summaries: list[dict[str, Any]] = []
    all_signals: list[dict[str, Any]] = []

    for pl in plugins:
        sid = pl["strategy_id"]
        strat_file = inc_dir / f"{sid}.json"
        try:
            strat_payload, strat_signals = _evaluate_strategy(
                pl,
                symbols,
                bars_cache,
                prep_cache,
                strict_close_cache,
                lookback_bars=lb,
                prior_file=strat_file,
            )
            _atomic_write_json(strat_file, strat_payload)
            strategy_summaries.append(strat_payload["summary"])
            all_signals.extend(strat_signals)
        except Exception as exc:
            print(f"[Incubator] Warning: strategy '{sid}' evaluation failed: {exc}", flush=True)

    all_signals.sort(key=lambda s: (-int(s["signal_time"]), s["strategy_id"], s["symbol"], s["micro_tf"]))
    index_payload = {
        "schema": "incubator_signals_index/v1",
        "updated_at": dt.datetime.now(BJ).isoformat(timespec="seconds"),
        "strategies": strategy_summaries,
        "signals": all_signals,
    }
    _atomic_write_json(inc_dir / "signals_index.json", index_payload)
    return index_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run forward incubator strategies on local market bars.")
    parser.add_argument("--once", action="store_true", help="Run a single evaluation pass and exit.")
    parser.add_argument("--config", type=Path, default=LIVE_MONITOR_DIR / "config.json")
    parser.add_argument("--state-dir", type=Path, default=LIVE_MONITOR_DIR / "state")
    parser.add_argument("--strategies-dir", type=Path, default=STRATEGIES_DIR)
    parser.add_argument("--lookback-bars", type=int, default=None)
    args = parser.parse_args(argv)

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    res = update_incubator_ledgers(
        cfg,
        Path(args.state_dir),
        None,
        lookback_bars=args.lookback_bars,
        strategies_dir=Path(args.strategies_dir),
    )
    print(
        f"[Incubator] 完成: active_strategies={len(res['strategies'])}, total_signals={len(res['signals'])} "
        f"-> {Path(args.state_dir) / 'incubator' / 'signals_index.json'}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
