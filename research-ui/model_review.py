"""Model Review (模型复盘) backend: cards from the live monitor, frozen review datasets, judgments, filing.

Layout (one folder per model version, so each evolved version keeps its own record):
    strategy-research-v2/MR-模型复盘/<version_id>/
        cards/<card_id>.json   frozen card: dataset ids, trigger, gate strips, re-mark table, model trade
        judgments.jsonl        append-only events: label / reasons / note / re-marked entry (latest wins)
        filings.jsonl          append-only events: samples filed from a card

Rules:
- A card is one event: same symbol + micro bar + side; several TF pairs that fired together are merged.
- Bars after the decision bar, the model trade and the re-mark table are only returned once the card is judged.
- Review datasets are immutable content-addressed snapshots (live_market_snapshots), so filed samples point
  at exactly the bars that were reviewed and go through the normal sample save path.
- The model trade is the paper ledger's own numbers; only signals the ledger never accepted are re-simulated.
"""
from __future__ import annotations

import json
import re
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import live_market_snapshots
import model_review_engine as mre

MR_DIRNAME = "MR-模型复盘"
LABELS = ("good", "bad", "soso")
TF_SECONDS = {"1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
              "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400}
MICRO_BEFORE = 1200      # enough history for the workbench's MA600 on the review window
MICRO_AFTER = 60         # run 43 holds at most 48 bars
MACRO_BEFORE = 600
GATE_BARS = 300          # gate strips cover this many bars up to the trigger
REMARK_BEFORE, REMARK_AFTER = 100, 48
_SH = timezone(timedelta(hours=8))
_ID = re.compile(r"^live_[A-Za-z0-9_]+_(?:\d+m|1d)_\d{9,11}_(?:long|short)$")
_LOCK = threading.Lock()


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _atomic_write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _append(path: Path, event: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def _events(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _now() -> str:
    return datetime.now(_SH).isoformat(timespec="seconds")


def version_from_engine(eng: dict[str, Any]) -> dict[str, Any]:
    """Model version = the engine that produced a signal (run + entry + filter + exit + position modes)."""
    run = str(eng.get("run") or "")
    m = re.search(r"_(\d+)_", run)
    run_no = m.group(1) if m else run.lower().replace("run", "").strip("_ -") or run
    vid = f"run{run_no}_{eng.get('entry_mode')}_{eng.get('sideways_filter')}_{eng.get('exit_mode')}_{eng.get('position_mode')}"
    return {"id": re.sub(r"[^A-Za-z0-9_]", "_", vid), "engine": eng,
            "label": f"run {run_no} · {eng.get('entry_mode')} + {eng.get('sideways_filter')} + {eng.get('exit_mode')} + {eng.get('position_mode')}"}


def version(project: Path) -> dict[str, Any]:
    """The monitor's current version (from its config)."""
    return version_from_engine(mre.engine_config(project))


def version_dir(project: Path, research_root: Path, version_id: str) -> Path:
    return Path(research_root) / MR_DIRNAME / version_id


def card_id_for(symbol: str, micro_tf: str, signal_time: int, direction: str) -> str:
    return f"live_{re.sub(r'[^A-Za-z0-9]', '_', symbol)}_{micro_tf}_{int(signal_time)}_{direction}"


def _ledger_by_signal(project: Path) -> dict[str, dict]:
    pos = _read_json(Path(project) / "live_monitor" / "state" / "positions.json", {})
    raw_open = pos.get("open_positions") or []
    rows = list(raw_open.values()) if isinstance(raw_open, dict) else list(raw_open)
    out = {}
    for p in rows:
        out[p.get("signal_id")] = {**p, "_status": "open"}
    for p in pos.get("closed_positions") or []:
        out[p.get("signal_id")] = {**p, "_status": "closed"}
    return out


def live_events(project: Path) -> list[dict]:
    """Live monitor signals merged into events (same symbol + micro bar + side), newest first."""
    sigs = _read_json(Path(project) / "live_monitor" / "state" / "signals_index.json", {}).get("signals", [])
    ledger = _ledger_by_signal(project)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for s in sigs:
        micro_tf = s.get("micro_tf") or s.get("timeframe")
        if not s.get("symbol") or micro_tf not in TF_SECONDS or s.get("signal_time") is None:
            continue
        groups[(s["symbol"], micro_tf, int(s["signal_time"]), s.get("direction"))].append(s)
    events = []
    for (symbol, micro_tf, t, direction), group in groups.items():
        group.sort(key=lambda s: TF_SECONDS.get(s.get("macro_tf"), 0))
        pairs = [{"macro_tf": s.get("macro_tf"), "signal_id": s.get("signal_id"), "pair_role": s.get("pair_role") or "",
                  "in_ledger": s.get("signal_id") in ledger} for s in group]
        v = version_from_engine(mre.signal_engine(project, group[0]))
        events.append({
            "version_id": v["id"], "version_label": v["label"], "engine": v["engine"],
            "id": card_id_for(symbol, micro_tf, t, direction), "source": "live", "symbol": symbol,
            "contract_id": group[0].get("contract_id") or "tianqin:" + symbol, "name": group[0].get("name") or symbol,
            "micro_tf": micro_tf, "direction": direction, "signal_time": t,
            "decision_time": t + TF_SECONDS[micro_tf], "trigger_dt": datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M"),  # bar times are Beijing wall-clock stored as UTC
            "pairs": pairs, "highlight_mas": group[0].get("highlight_mas") or {},
            # The model's own MA highlights (the signal's prefilled draft); shown dashed, never counted as the reviewer's pens.
            "machine_pens": [{"period": s.get("period"), "start_time": s.get("start_time"), "end_time": s.get("end_time"),
                              "role": s.get("semantic_role")}
                             for s in (group[0].get("prefilled_sample_draft") or {}).get("ma_segments") or []
                             if s.get("period") and s.get("start_time") is not None and s.get("end_time") is not None],
        })
    events.sort(key=lambda e: -e["signal_time"])
    return events


def _latest(events: list[dict], card_id: str) -> dict | None:
    hit = [e for e in events if e.get("card_id") == card_id]
    return hit[-1] if hit else None


def _model_from_ledger(event: dict, ledger: dict[str, dict]) -> dict | None:
    for p in event["pairs"]:
        led = ledger.get(p["signal_id"])
        if not led:
            continue
        is_open = led["_status"] == "open"
        return {"source": "ledger", "signal_id": p["signal_id"], "status": "open" if is_open else "closed",
                "entry": led.get("entry_price"), "stop0": led.get("sl_price"), "risk": led.get("risk_points"),
                "exit_time": None if is_open else led.get("exit_time"), "exit_price": None if is_open else led.get("exit_price"),
                "last_time": led.get("last_bar_time"), "last_price": led.get("current_price"),
                "R": led.get("ret_r"), "reason": "open" if is_open else led.get("exit_reason"),
                "bars_held": led.get("bars_held") if led.get("bars_held") is not None else led.get("hold_bars")}
    return None


def _freeze(project: Path, rows_ds: dict, lo: int, hi: int) -> str:
    """Immutable review dataset for bars[lo:hi]; returns its dataset id."""
    ds = {k: v for k, v in rows_ds.items() if k not in ("dataset_id", "bars")}
    ds["bars"] = rows_ds["bars"][lo:hi]
    return live_market_snapshots.put_snapshot(Path(project), ds)["dataset_id"]


def _last_closed(rows: list[dict], sec: int, decision: int) -> int | None:
    for k in range(len(rows) - 1, -1, -1):
        if int(rows[k]["time"]) + sec <= decision:
            return k
    return None


def build_card(project: Path, event: dict) -> dict:
    """Freeze one event: review datasets for the micro and each macro TF, gate strips, re-mark table, model trade."""
    side = 1 if event["direction"] == "long" else -1
    micro_ds = mre.complete_bars(project, event["symbol"], event["micro_tf"], event["contract_id"])
    micro = micro_ds["bars"]
    times = [int(b["time"]) for b in micro]
    if event["signal_time"] not in times:
        raise ValueError("signal bar not in local market data")
    i = times.index(event["signal_time"])
    lo, hi = max(0, i - MICRO_BEFORE + 1), min(len(micro), i + 1 + MICRO_AFTER)
    macros, engine = [], None
    last_micro_close = times[hi - 1] + TF_SECONDS[event["micro_tf"]]
    for p in event["pairs"]:
        tf = p["macro_tf"]
        if tf not in TF_SECONDS or any(m["tf"] == tf for m in macros):
            continue
        mds = mre.complete_bars(project, event["symbol"], tf, event["contract_id"])
        mrows = mds["bars"]
        j = _last_closed(mrows, TF_SECONDS[tf], event["decision_time"])
        if j is None:
            continue
        mlo, mhi = max(0, j - MACRO_BEFORE + 1), j + 1
        while mhi < len(mrows) and int(mrows[mhi]["time"]) < last_micro_close:
            mhi += 1
        macros.append({"tf": tf, "role": "trigger", "dataset_id": _freeze(project, mds, mlo, mhi),
                       "last_closed_time": int(mrows[j]["time"])})
        if engine is None:
            engine = mre.PairEngine(project, event["symbol"], event["contract_id"], mrows, micro, tf, eng=event["engine"])
    if engine is None:
        raise ValueError("no macro timeframe data for this event")
    g_lo = max(lo, i - GATE_BARS + 1)
    gates = {k: [] for k, *_ in mre.GATES}
    for k in range(g_lo, i + 1):
        g, _raw = engine.gates(k, side)
        for key in gates:
            gates[key].append(None if g[key] is None else int(g[key]))
    gates_at, raw_at = engine.gates(i, side)
    remark = []
    r_lo, r_hi = max(lo + 2, i - REMARK_BEFORE), min(hi - 1, i + REMARK_AFTER + 1)
    for k in range(r_lo, r_hi):
        sim = engine.simulate(k, side)
        remark.append([times[k], sim["exit_time"], round(sim["exit_price"], 6), sim["R"], sim["reason"],
                       round(sim["stop0"], 6), round(sim["risk"], 6), sim["still_open"]])
    model = _model_from_ledger(event, _ledger_by_signal(project))
    if model is None:
        sim = engine.simulate(i, side)
        model = {"source": "resim (not in ledger)", "signal_id": None, "status": "open" if sim["still_open"] else "closed",
                 "entry": sim["entry"], "stop0": sim["stop0"], "risk": sim["risk"], "exit_time": sim["exit_time"],
                 "exit_price": sim["exit_price"], "R": sim["R"], "reason": sim["reason"], "bars_held": sim["exit_idx"] - i}
    return {
        "card_id": event["id"], "event": event, "frozen_at": _now(),
        "micro": {"tf": event["micro_tf"], "dataset_id": _freeze(project, micro_ds, lo, hi), "trigger_time": event["signal_time"],
                  "gate_start_time": times[g_lo], "gates": gates, "gates_at": gates_at, "raw_at": raw_at, "gate_macro": macros[0]["tf"],
                  # The strips are run 43's base entry layers; a later run may add layers of its own on top.
                  "gate_scope": "run43_base_layers", "gates_verified": all(v is True for v in gates_at.values())},
        "macros": macros,
        "remark": {"columns": ["entry_time", "exit_time", "exit_price", "R", "reason", "stop0", "risk", "still_open"], "rows": remark},
        "model": model,
    }


class ModelReview:
    def __init__(self, project: Path, research_root: Path):
        self.project = Path(project)
        self.research_root = Path(research_root)

    # -- storage (one folder per model version; a card lives under the version that produced its signal) --
    def _vdir(self, version_id: str) -> Path:
        return version_dir(self.project, self.research_root, version_id)

    def _card_path(self, d: Path, card_id: str) -> Path:
        if not _ID.fullmatch(card_id):
            raise ValueError("invalid card id")
        return d / "cards" / f"{card_id}.json"

    def _event(self, card_id: str) -> dict:
        if not _ID.fullmatch(card_id):
            raise ValueError("invalid card id")
        hit = next((e for e in live_events(self.project) if e["id"] == card_id), None)
        if hit is None:
            raise KeyError("card not found")
        return hit

    def _frozen(self, card_id: str) -> tuple[dict, Path, dict]:
        """The card's frozen record; refreezes a card whose ledger trade was open when frozen and has closed since."""
        event = self._event(card_id)
        v = version_from_engine(event["engine"])
        d = self._vdir(v["id"])
        path = self._card_path(d, card_id)
        with _LOCK:
            card = _read_json(path, None)
            if card is not None and card.get("model", {}).get("status") == "open" and card["model"].get("source") == "ledger":
                led = _ledger_by_signal(self.project).get(card["model"].get("signal_id"))
                if led and led["_status"] == "closed" and not self._filed(d, card_id):
                    card = None
            if card is None:
                card = build_card(self.project, event)
                card["version_id"] = v["id"]
                _atomic_write(path, card)
        return v, d, card

    def _filed(self, d: Path, card_id: str) -> list[dict]:
        return [e for e in _events(d / "filings.jsonl") if e.get("card_id") == card_id]

    # -- API -----------------------------------------------------------
    def list_cards(self) -> dict:
        logs: dict[str, tuple[list[dict], set]] = {}
        versions: dict[str, dict] = {}
        ledger = _ledger_by_signal(self.project)
        cards = []
        for e in live_events(self.project):
            if e["version_id"] not in logs:
                d = self._vdir(e["version_id"])
                logs[e["version_id"]] = (_events(d / "judgments.jsonl"), {x.get("card_id") for x in _events(d / "filings.jsonl")})
                versions[e["version_id"]] = {"id": e["version_id"], "label": e["version_label"], "engine": e["engine"]}
            judgments, filed_ids = logs[e["version_id"]]
            j = _latest(judgments, e["id"])
            row = {k: e[k] for k in ("id", "source", "version_id", "symbol", "name", "micro_tf", "direction", "signal_time", "decision_time", "trigger_dt", "pairs")}
            row["status"] = "filed" if e["id"] in filed_ids else ("judged" if j else "todo")
            row["label"] = j.get("label") if j else None
            if j:  # results only after judging
                m = _model_from_ledger(e, ledger)
                row["result"] = {"status": m["status"], "R": m["R"], "reason": m["reason"]} if m else None
            cards.append(row)
        return {"current_version": version(self.project), "versions": list(versions.values()), "cards": cards}

    def card(self, card_id: str) -> dict:
        v, d, card = self._frozen(card_id)
        j = _latest(_events(d / "judgments.jsonl"), card_id)
        datasets = self._datasets(card, revealed=bool(j))
        event = card["event"]
        if "machine_pens" not in event:  # cards frozen before machine pens were recorded
            event = {**event, "machine_pens": next((e.get("machine_pens", []) for e in live_events(self.project) if e["id"] == card_id), [])}
        m = card["model"]
        # Known at the decision bar (entry at the trigger close, initial stop / 1R), so shown before judging too.
        entry = {"time": card["micro"]["trigger_time"], "price": m.get("entry"), "stop0": m.get("stop0"), "risk": m.get("risk")}
        out = {"version": v, "card_id": card_id, "event": event, "frozen_at": card["frozen_at"], "entry": entry,
               "micro": {k: card["micro"].get(k) for k in ("tf", "dataset_id", "trigger_time", "gate_start_time", "gates", "gates_at", "raw_at",
                                                           "gate_macro", "gate_scope", "gates_verified")},
               "macros": card["macros"], "datasets": datasets, "judgment": j, "revealed": bool(j),
               "filings": self._filed(d, card_id), "gate_names": [list(g) for g in mre.GATES]}
        if j:
            out["model"] = card["model"]
            out["remark"] = card["remark"]
        return out

    def _datasets(self, card: dict, *, revealed: bool) -> dict:
        """The frozen datasets; before judging, bars after the decision bar are cut off."""
        ev = card["event"]

        def load(dataset_id: str, tf: str, visible_until: int | None) -> dict:
            ds = live_market_snapshots.get_snapshot(self.project, dataset_id, ev["contract_id"], tf)
            if visible_until is not None:
                ds = {**ds, "bars": [b for b in ds["bars"] if int(b["time"]) <= visible_until], "visible_until": visible_until}
            return ds

        micro = load(card["micro"]["dataset_id"], card["micro"]["tf"], None if revealed else card["micro"]["trigger_time"])
        macros = [load(m["dataset_id"], m["tf"], None if revealed else m["last_closed_time"]) for m in card["macros"]]
        return {"micro": micro, "macros": macros}

    def judge(self, card_id: str, body: dict) -> dict:
        label = body.get("label")
        if label not in LABELS:
            raise ValueError("label must be good, bad or soso")
        reasons = body.get("reasons") or []
        if not isinstance(reasons, list) or len(reasons) > 30 or not all(isinstance(r, str) and 0 < len(r) <= 60 for r in reasons):
            raise ValueError("reasons must be a list of short strings")
        note = body.get("note") or ""
        if not isinstance(note, str) or len(note) > 2000:
            raise ValueError("note must be a string up to 2000 characters")
        v, d, card = self._frozen(card_id)
        remark_time = body.get("remark_entry_time")
        if remark_time is not None:
            allowed = {row[0] for row in card["remark"]["rows"]}
            if remark_time not in allowed:
                raise ValueError("remark_entry_time is not a bar in this card's re-mark range")
        prev = _latest(_events(d / "judgments.jsonl"), card_id)
        event = {"card_id": card_id, "at": _now(), "label": label, "reasons": reasons, "note": note,
                 "remark_entry_time": remark_time, "changed_after_reveal": bool(prev and prev.get("label") != label) or bool(prev and prev.get("changed_after_reveal")),
                 "signal_ids": [p["signal_id"] for p in card["event"]["pairs"]]}
        with _LOCK:
            _append(d / "judgments.jsonl", event)
        return self.card(card_id)

    def file(self, card_id: str, body: dict, store: Any, bind_strategy_context_fn: Callable, enrich_sample_fn: Callable,
             dataset_for_sample_fn: Callable) -> dict:
        """Save samples drawn on this card's frozen datasets into strategies; each one carries model_review provenance."""
        v, d, card = self._frozen(card_id)
        j = _latest(_events(d / "judgments.jsonl"), card_id)
        if not j:
            raise ValueError("judge the card before filing")
        items = body.get("items")
        if not isinstance(items, list) or not items or len(items) > 8:
            raise ValueError("items must list 1 to 8 samples")
        allowed = {card["micro"]["dataset_id"]: card["micro"]["tf"], **{m["dataset_id"]: m["tf"] for m in card["macros"]}}
        strategies = {s["id"]: s for s in store.list()}
        prepared = []
        for item in items:
            sid, sample = item.get("strategy_id"), item.get("sample")
            if sid not in strategies:
                raise ValueError(f"unknown strategy: {sid}")
            if j["label"] == "bad" and j.get("remark_entry_time") is None and strategies[sid].get("purpose") == "entry":
                raise ValueError("judged Bad with no better entry: kept as a negative, not filed into an entry strategy")
            if not isinstance(sample, dict):
                raise ValueError("sample must be an object")
            ds_id = sample.get("dataset_id")
            if ds_id not in allowed or sample.get("timeframe") != allowed[ds_id] or sample.get("contract_id") != card["event"]["contract_id"]:
                raise ValueError("sample must be drawn on one of this card's frozen review datasets")
            payload = {k: val for k, val in sample.items() if k not in ("model_review", "strategy_id", "manual_capture_source", "source_match_capture")}
            payload.setdefault("outcome", "pending")
            payload.setdefault("ma_config", {"periods": list(strategies[sid].get("focus_ma_periods") or [3, 5, 10, 20, 35, 50, 60])})
            payload["model_review"] = {"card_id": card_id, "version_id": v["id"], "signal_ids": [p["signal_id"] for p in card["event"]["pairs"]],
                                       "label": j["label"], "filed_at": _now()}
            prepared.append((sid, payload))
        saved = []
        for sid, payload in prepared:
            data = dataset_for_sample_fn(payload)
            bound = bind_strategy_context_fn(store, sid, payload)
            enriched = enrich_sample_fn(bound, data)
            sample = store.add_sample(sid, enriched, render_chart=False)
            saved.append({"strategy_id": sid, "sample_id": sample["id"], "timeframe": sample.get("timeframe")})
        with _LOCK:
            _append(d / "filings.jsonl", {"card_id": card_id, "at": _now(), "items": saved})
        return {"saved": saved, "card": self.card(card_id)}

    def negatives(self) -> dict:
        """Latest judgment is Bad with no better entry marked: kept as lookalike-false negatives, per model version."""
        root = Path(self.research_root) / MR_DIRNAME
        out = []
        for d in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
            latest: dict[str, dict] = {}
            for e in _events(d / "judgments.jsonl"):
                latest[e.get("card_id")] = e
            out += [{**e, "version_id": d.name} for e in latest.values() if e.get("label") == "bad" and e.get("remark_entry_time") is None]
        return {"negatives": out}
