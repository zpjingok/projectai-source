"""Shared read-only helpers for Run 109 scripts (never writes to live_monitor/)."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LM = ROOT / "live_monitor"
for p in (LM, ROOT, ROOT / "e08_backtest", ROOT / "research-ui", ROOT / "data-collection-route" / "tianqin"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import data_adapter  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402

STATE = LM / "state"
cfg = json.loads((LM / "config.json").read_text(encoding="utf-8"))
LB, KL = int(cfg["lookback_bars"]), int(cfg["kline_length"])
NEEDED = list(dict.fromkeys(list(cfg.get("timeframes", [])) + ["120m", "60m", "30m", "15m", "10m", "1d", "2d"]))
MAXB = max(5000, LB + KL)


def wall(t) -> str:
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def fresh_cache() -> dict:
    cache = {}
    for item in cfg["symbols"]:
        for tf in NEEDED:
            ds = data_adapter.bars(ROOT, item["symbol"], tf, limit=MAXB, contract_id=item["contract_id"], copy_result=False)
            cache[(item["symbol"], tf)] = normalize_completed_bars(ds.get("bars", []), max_bars=MAXB)
    return cache


def state_payload() -> dict:
    return json.loads((STATE / "shadow_strategy_ledgers.json").read_text(encoding="utf-8"))


def state_mtime() -> str:
    return dt.datetime.fromtimestamp((STATE / "shadow_strategy_ledgers.json").stat().st_mtime).isoformat(timespec="seconds")


def trades(payload: dict) -> dict:
    out = {}
    for scope in ("forward_since_2026_11_09", "rolling_window"):
        for code, v in payload["standalone_strategies"][scope].items():
            for t in v.get("closed_positions", []) + v.get("open_positions", []):
                out[(scope, code, str(t["signal_id"]))] = t
        for code, v in payload["portfolio_ledgers"][scope].items():
            for t in (v.get("closed_positions") or []) + (v.get("open_positions") or []):
                if isinstance(t, dict):
                    out[(scope, "P:" + code, str(t["signal_id"]), str(t.get("strategy") or t.get("strategy_code") or ""))] = t
    return out
