"""Locked, idempotent paper ledger. Signals confirm at close; fills use next open."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import contextlib
import fcntl
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from e08_backtest.dual_simulation import HARD_STOP_PCT, PROFIT_ACTIVATION_PCT, PROFIT_RETAIN_FRACTION

_LOCKS: dict[str, threading.RLock] = {}

def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    # Corruption must be visible; never silently overwrite a damaged ledger.
    return json.loads(path.read_text(encoding="utf-8"))

def _atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with tmp.open("x", encoding="utf-8") as fh:
            json.dump(value, fh, ensure_ascii=False, indent=2, allow_nan=False)
            fh.flush()
            os.fsync(fh.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

class PaperLedger:
    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir).resolve()
        self.snapshots_dir = self.state_dir / "snapshots"
        self.signals_path = self.state_dir / "signals_index.json"
        self.positions_path = self.state_dir / "positions.json"
        self.heartbeat_path = self.state_dir / "heartbeat.json"
        self.dashboard_path = self.state_dir / "LIVE_DASHBOARD_V2.md"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(exist_ok=True)
        self._mutex = _LOCKS.setdefault(str(self.state_dir), threading.RLock())
        self._local = threading.local()

    @contextlib.contextmanager
    def locked(self):
        with self._mutex:
            if getattr(self._local, "depth", 0):
                self._local.depth += 1
                try: yield
                finally: self._local.depth -= 1
                return
            with (self.state_dir / ".ledger.lock").open("a+") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                self._local.depth = 1
                try:
                    self._recover_transaction()
                    yield
                finally:
                    self._local.depth = 0
                    fcntl.flock(fh, fcntl.LOCK_UN)

    def _recover_transaction(self):
        journal = self.state_dir / "ledger_transaction.json"
        if not journal.exists(): return
        value = read_json(journal, None)
        if not isinstance(value, dict) or set(value)!={"signals", "positions"}:
            raise ValueError("invalid ledger transaction; manual review required")
        if value["signals"] is not None:
            _atomic_write_json(self.signals_path, value["signals"])
        _atomic_write_json(self.positions_path, value["positions"])
        self._sync_directory()
        journal.unlink()
        self._sync_directory()

    def _sync_directory(self):
        fd=os.open(self.state_dir, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)

    def _commit(self, signals, positions, *, signals_changed=True):
        rows=sorted(signals,key=lambda x:(x["signal_time"],x["signal_id"]),reverse=True)
        stamp=now()
        value={"signals":{"schema":"dual-live-signals/v2","updated_at":stamp,"count":len(rows),"signals":rows},
               "positions":{**positions,"schema":"dual-paper-ledger/v2","updated_at":stamp}}
        if not signals_changed:value["signals"]=None
        # The durable journal is authoritative until both projections exist.
        _atomic_write_json(self.state_dir / "ledger_transaction.json", value)
        self._sync_directory()
        self._recover_transaction()

    def load_signals(self) -> list[dict]:
        if getattr(self._local, "batch", None) is not None: return self._local.batch["signals"]
        with self.locked():
            return read_json(self.signals_path, {"signals": []})["signals"]

    def save_signals(self, signals: list[dict]) -> None:
        with self.locked():
            if getattr(self._local, "batch", None) is not None:
                self._local.batch["signals"] = signals
                return
            rows = sorted(signals, key=lambda x: (x["signal_time"], x["signal_id"]), reverse=True)
            _atomic_write_json(self.signals_path, {"schema": "dual-live-signals/v2", "updated_at": now(), "count": len(rows), "signals": rows})

    def load_positions(self) -> dict:
        if getattr(self._local, "batch", None) is not None: return self._local.batch["positions"]
        with self.locked():
            return read_json(self.positions_path, {"pending_positions": [], "open_positions": [], "closed_positions": [], "slot_cursors": {}})

    def save_positions(self, value: dict) -> None:
        with self.locked():
            if getattr(self._local, "batch", None) is not None:
                self._local.batch["positions"] = value
                return
            _atomic_write_json(self.positions_path, {**value, "schema": "dual-paper-ledger/v2", "updated_at": now()})

    @contextlib.contextmanager
    def batch(self):
        """One slot transaction in memory; avoid whole-index writes per candle."""
        with self.locked():
            if getattr(self._local, "batch", None) is not None:
                yield
                return
            self._local.batch = {"signals": self.load_signals(), "positions": self.load_positions()}
            initial_signals=json.dumps(self._local.batch["signals"],sort_keys=True,separators=(",",":"),allow_nan=False)
            try:
                yield
                value = self._local.batch
            except BaseException:
                self._local.batch = None
                raise
            self._local.batch = None
            signals_changed=not self.signals_path.exists() or initial_signals!=json.dumps(value["signals"],sort_keys=True,separators=(",",":"),allow_nan=False)
            self._commit(value["signals"], value["positions"],signals_changed=signals_changed)

    def update_signal(self, signal_id: str, patch: dict) -> dict:
        with self.locked():
            rows = self.load_signals()
            signal = next((x for x in rows if x["signal_id"] == signal_id), None)
            if signal is None: raise KeyError(signal_id)
            signal.update(patch)
            self.save_signals(rows)
            return signal

    def register_signal_and_snapshot(self, sig: dict, bars: list[dict], snapshot: dict | None = None) -> dict:
        from live_monitor_v2.dual_signal_detector import build_snapshot_dataset
        with self.batch():
            manifest=read_json(self.state_dir/"strategy_manifest.json",{})
            if manifest and sig.get("policy_version")!=manifest.get("policy_version"):
                raise ValueError("signal policy version does not match ledger")
            rows = self.load_signals()
            existing = next((x for x in rows if x["signal_id"] == sig["signal_id"]), None)
            if existing is not None:
                return existing  # frozen means immutable, including replay repeats
            snap = snapshot or build_snapshot_dataset(bars, symbol=sig["symbol"], contract_id=sig["contract_id"], name=sig["name"], timeframe=sig["timeframe"], signal_id=sig["signal_id"])
            snap={**sig.get("snapshot_provenance",{}),**snap}
            if manifest and snap.get("policy_version")!=manifest.get("policy_version"):
                raise ValueError("snapshot policy version does not match signal and ledger")
            if any(int(b["time"]) > int(sig["signal_time"]) for b in snap["bars"]):
                raise ValueError("snapshot contains a bar after signal confirmation")
            rel = f"snapshots/{sig['signal_id']}.json"
            target = (self.state_dir / rel).resolve()
            if not target.is_relative_to(self.snapshots_dir): raise ValueError("invalid signal id")
            if target.exists():
                if read_json(target, None) != snap: raise ValueError("frozen snapshot already exists with different content")
            else: _atomic_write_json(target, snap)
            sig = {**sig, "snapshot_path": rel, "dataset_id": snap["dataset_id"], "reviewed": False, "saved_sample_id": None}
            pos = self.load_positions()
            slot_busy = any(p["symbol"] == sig["symbol"] and p["timeframe"] == sig["timeframe"] for group in ("pending_positions", "open_positions") for p in pos.get(group, []))
            sig["position_status"] = "WATCH_ONLY"
            if sig["tier"] == "tier1_action":
                sig["position_status"] = "SKIPPED_ALREADY_OPEN" if slot_busy else "PENDING_NEXT_OPEN"
                if not slot_busy:
                    pos.setdefault("pending_positions", []).append({
                        "position_id": f"pos_{sig['signal_id']}", "signal_id": sig["signal_id"], "symbol": sig["symbol"],
                        "timeframe": sig["timeframe"], "direction": sig["direction"], "signal_time": sig["signal_time"],
                        "signal_close_time": sig.get("signal_close_time"), "status": "PENDING_NEXT_OPEN", "name": sig["name"],
                        "policy_version":sig.get("policy_version"),
                    })
            rows.append(sig)
            self.save_signals(rows)
            self.save_positions(pos)
            return sig

    def update_open_positions_for_slot(self, symbol: str, timeframe: str, bars: list[dict], *, prepared: dict | None = None) -> list[dict]:
        """Process unseen closed bars, with previous-bar MFE stops and next-open cross exits."""
        from e08_backtest.engine import prepare_series
        prep = prepared if prepared is not None else prepare_series(bars)
        closed = []
        with self.batch():
            state = self.load_positions()
            rows = self.load_signals()
            by_id = {r["signal_id"]: r for r in rows}
            slot = f"{symbol}|{timeframe}"
            cursor = state.setdefault("slot_cursors", {}).get(slot, -1)
            for i, bar in enumerate(bars):
                tm = int(bar["time"])
                if tm <= cursor: continue
                if not prep["valid"][i] or prep["resets"][i]:
                    for p in list(state.get("pending_positions", [])):
                        if p["symbol"] == symbol and p["timeframe"] == timeframe:
                            p.update(status="CANCELLED_DATA_GAP", cancellation_reason="gap_before_executable_entry", cancellation_time=tm)
                            state["pending_positions"].remove(p)
                            state.setdefault("cancelled_positions", []).append(p)
                            if p["signal_id"] in by_id: by_id[p["signal_id"]]["position_status"] = p["status"]
                    for p in state.get("open_positions", []):
                        if p["symbol"] == symbol and p["timeframe"] == timeframe:
                            p.update(data_gap_review_required=True, status="UNRESOLVED_DATA_GAP", unresolved_reason="gap_or_invalid_while_open")
                            if p["signal_id"] in by_id: by_id[p["signal_id"]]["position_status"] = p["status"]
                    cursor = tm
                    continue
                for p in list(state.get("pending_positions", [])):
                    if p["symbol"] != symbol or p["timeframe"] != timeframe or tm <= p["signal_time"]: continue
                    if p.get("data_gap_review_required"): continue
                    if p.get("signal_close_time") is not None and (bar.get("bar_open_time") is None or float(bar["bar_open_time"]) < float(p["signal_close_time"])): continue
                    p.update(status="OPEN", entry_time=tm, entry_utc_time=bar.get("bar_open_time"), entry_source_time=bar.get("source_time"), entry_price=float(bar["open"]),
                             last_bar_time=p["signal_time"], mfe_pct=0.0, mae_pct=0.0, hold_bars=0)
                    state["pending_positions"].remove(p)
                    state["open_positions"].append(p)
                for p in list(state.get("open_positions", [])):
                    if p["symbol"] != symbol or p["timeframe"] != timeframe or tm <= p["last_bar_time"]: continue
                    if p.get("data_gap_review_required"): continue
                    side = 1 if p["direction"] == "long" else -1
                    entry = p["entry_price"]
                    px = reason = None
                    out_kind = None
                    if p.get("pending_exit_reason") and bar.get("bar_open_time") is not None and float(bar["bar_open_time"]) >= float(p.get("pending_exit_known_time", 0)):
                        px, reason = float(bar["open"]), p.pop("pending_exit_reason")
                        out_kind = "bar_open"
                    stop_ret = max(-HARD_STOP_PCT, PROFIT_RETAIN_FRACTION*p["mfe_pct"] if p["mfe_pct"] >= PROFIT_ACTIVATION_PCT else -HARD_STOP_PCT)
                    stop = entry * (1 + side*stop_ret)
                    if px is None and ((side == 1 and bar["low"] <= stop) or (side == -1 and bar["high"] >= stop)):
                        px = min(float(bar["open"]), stop) if side == 1 else max(float(bar["open"]), stop)
                        reason = "profit_retrace_50pct" if stop_ret >= 0 else "stop_-5pct"
                        out_kind = "bar_open" if px == float(bar["open"]) else "intrabar_stop_interval"
                    p.update(last_bar_time=tm, current_price=float(bar["close"]), hold_bars=p["hold_bars"]+1,
                             unrealized_return_pct=side*(float(bar["close"])-entry)/entry)
                    if px is not None:
                        p.update(status="CLOSED", exit_time=bar.get("bar_open_time") if out_kind=="bar_open" else None, exit_time_kind=out_kind,
                                 exit_time_interval=[bar.get("bar_open_time"),bar.get("bar_close_time")],exit_bar_time=tm, exit_price=px, exit_reason=reason, return_pct=side*(px-entry)/entry)
                        state["open_positions"].remove(p)
                        state["closed_positions"].append(p)
                        closed.append(dict(p))
                    else:
                        p["mfe_pct"] = max(p["mfe_pct"], side*((bar["high"] if side == 1 else bar["low"])-entry)/entry)
                        p["mae_pct"] = min(p["mae_pct"], side*((bar["low"] if side == 1 else bar["high"])-entry)/entry)
                        p["active_stop_price"] = stop
                        if p["mfe_pct"] >= PROFIT_ACTIVATION_PCT and p["unrealized_return_pct"] <= PROFIT_RETAIN_FRACTION*p["mfe_pct"]:
                            if not p.get("pending_exit_reason"):
                                p["pending_exit_reason"] = "profit_retrace_50pct"
                                p["pending_exit_known_time"] = bar.get("bar_close_time") or float("inf")
                        m3, m5 = prep["M"][3], prep["M"][5]
                        if i > 0 and all(x is not None for x in (m3[i], m5[i], m3[i-1], m5[i-1])):
                            if side*(m3[i-1]-m5[i-1]) >= 0 and side*(m3[i]-m5[i]) < 0:
                                if not p.get("pending_exit_reason"):
                                    p["pending_exit_reason"] = "ma3_cross_ma5"
                                    p["pending_exit_known_time"] = bar.get("bar_close_time") or float("inf")
                    if p["signal_id"] in by_id: by_id[p["signal_id"]]["position_status"] = p["status"]
                cursor = tm
            state["slot_cursors"][slot] = cursor
            self.save_positions(state)
            self.save_signals(rows)
        return closed

    def write_heartbeat_and_dashboard(self, heartbeat: dict) -> None:
        with self.locked():
            _atomic_write_json(self.heartbeat_path, heartbeat)
            if not self.signals_path.exists(): self.save_signals([])
            if not self.positions_path.exists(): self.save_positions(self.load_positions())
            rows = self.load_signals()
            pos = self.load_positions()
            lines = ["# 双引擎实时研究监控 V2", "", "仅研究与虚拟成交；不执行真实订单。", "", f"更新时间：{heartbeat.get('updated_at', now())}", f"模式：{heartbeat.get('mode', 'unknown')}", f"信号：{len(rows)}；待成交：{len(pos.get('pending_positions', []))}；持仓：{len(pos['open_positions'])}；已平：{len(pos['closed_positions'])}", "", "|时间|品种|周期|引擎|级别|护栏|", "|---|---|---|---|---|---|"]
            lines += [f"|{x.get('signal_source_time','')}|{x['symbol']}|{x['timeframe']}|{x['engine_source']}|{x['tier']}|{', '.join(x.get('veto_reasons', []))}|" for x in rows[:100]]
            self.dashboard_path.write_text("\n".join(lines)+"\n", encoding="utf-8")

    def mark_reviewed(self, signal_id: str, reviewed: bool = True, review_note: str | None = None) -> dict:
        patch = {"reviewed": bool(reviewed)}
        if review_note is not None: patch["review_note"] = str(review_note)
        return self.update_signal(signal_id, patch)

    def record_export(self, signal_id: str, strategy_id: str, sample_id: str) -> dict:
        return self.update_signal(signal_id, {"reviewed": True, "saved_strategy_id": strategy_id, "saved_sample_id": sample_id})

PaperLedgerV2 = PaperLedger
