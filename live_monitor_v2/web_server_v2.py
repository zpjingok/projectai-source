"""Independent loopback HTTP workbench and frozen-evidence export for V2.

No import of the production server, no production daemon control, no network data
fetches. The Store is loaded lazily only for an explicit export request.
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse
import copy
import hashlib
import json
import math
import re
import secrets
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit, parse_qs

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from live_monitor_v2.paper_ledger_v2 import PaperLedger, read_json
from live_monitor_v2.active_state import active_state
from live_monitor_v2.strategy_policy_v3 import POLICY_VERSION

API = "/api/live-monitor-v2"
ALLOWED_ORIGINS = {"http://127.0.0.1:8780", "http://localhost:8780"}
IDENT = re.compile(r"[A-Za-z0-9_-]{1,180}\Z")
STRATEGY = re.compile(r"STR-V2-\d{4,}\Z")
MA_META = [
    {"key": f"MA{p}", "period": p, "color": c, "width": w}
    for p, c, w in [(3,"#6D7C95",1),(5,"#3699B5",2),(10,"#000000",2),
                     (20,"#E52DB7",4),(35,"#FF5400",3),(50,"#C9DDC5",3),
                     (60,"#2D871B",4),(120,"#D2D2F4",2),(168,"#5252EA",2)]
]


def _research_modules(project: Path):
    # Avoid importing server.py: it owns production startup/runtime behavior.
    source = project / "research-ui"
    if str(source) not in sys.path:
        sys.path.insert(0, str(source))
    from store import Store
    from ma_annotations import enrich_ma_segments
    return Store, enrich_ma_segments


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class ExportConflict(ValueError):
    def __init__(self, message, *, sample_id=None, strategy_id=None):
        super().__init__(message)
        self.sample_id=sample_id
        self.strategy_id=strategy_id


class Workbench:
    def __init__(self, project_root=PROJECT_ROOT, state_dir=None, *, store_factory=None):
        self.project = Path(project_root).resolve()
        selected,self.selection=active_state(self.project) if state_dir is None else (Path(state_dir),{})
        self.state_dir = Path(selected).resolve()
        self._default_active=state_dir is None
        if self._default_active:
            manifest=read_json(self.state_dir/"strategy_manifest.json",{})
            if self.selection.get("policy_version")!=POLICY_VERSION or manifest.get("policy_version")!=POLICY_VERSION:
                raise RuntimeError("active API pointer, ledger and code policies must match")
        self.ledger = PaperLedger(self.state_dir)
        self.store_factory = store_factory
        self.csrf_token = secrets.token_urlsafe(32)

    def assert_active_write(self):
        """An API from a previous selection cannot keep writing after cutover."""
        control=self.project/"live_monitor_v2/state"
        if self._default_active or self.state_dir.is_relative_to(control):
            selected,selection=active_state(self.project)
            manifest=read_json(self.state_dir/"strategy_manifest.json",{})
            if selected!=self.state_dir or selection!=self.selection or selection.get("policy_version")!=POLICY_VERSION or manifest.get("policy_version")!=POLICY_VERSION:
                raise RuntimeError("active strategy changed; reload the current API before writing")

    @staticmethod
    def present_signal(signal, *, brief=False):
        fields=("signal_id","signal_time","signal_source_time","signal_close_time","symbol","name","timeframe","contract_id",
                "dataset_id","direction","engine_source","tier","veto_reasons","reviewed","saved_sample_id","saved_strategy_id","position_status","policy_version","primary_engine","raw_a_action","raw_b_action")
        result={k:signal[k] for k in fields if k in signal} if brief else copy.deepcopy(signal)
        result.update(signal_dt=signal.get("signal_source_time") or datetime.fromtimestamp(signal["signal_time"],timezone.utc).isoformat(),
                      entry_price=signal.get("signal_close"),depth_mode=(signal.get("e08_metrics") or {}).get("depth_mode"),
                      reason="；".join(signal.get("veto_reasons") or []) or "已配置护栏通过；研究信号，非实盘建议",
                      backend_version="v2",entry_reference_kind="signal_bar_close_research_only")
        if brief:result["aesthetic_metrics"]={k:v for k,v in signal.get("aesthetic_metrics",{}).items() if k in ("raw_score","v5_score")}
        return result

    @staticmethod
    def present_position(position):
        p=copy.deepcopy(position)
        actual=lambda value:datetime.fromtimestamp(value,timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
        wall=lambda value:datetime.fromtimestamp(value,timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        entry=p.get("entry_source_time") or (actual(p["entry_utc_time"]) if p.get("entry_utc_time") else wall(p["entry_time"]) if p.get("entry_time") else "未成交")
        interval=p.get("exit_time_interval") or []
        exit_dt=actual(p["exit_time"]) if p.get("exit_time") is not None else (
            actual(interval[0])+" — "+actual(interval[1])+" 区间内（精确时刻未知）" if len(interval)==2 and all(_finite(t) for t in interval) else None)
        p.update(entry_dt=entry,exit_dt=exit_dt,last_price=p.get("current_price"),
                 unrealized_pnl_pct=100*p.get("unrealized_return_pct",0),pnl_pct=100*p.get("return_pct",0),bars_held=p.get("hold_bars",0))
        return p

    def summary(self, page=1, page_size=40, filter_name="all"):
        if page<1 or not 1<=page_size<=100:raise ValueError("invalid pagination")
        with self.ledger.locked():
            signals=self.ledger.load_signals();positions=self.ledger.load_positions()
            heartbeat=read_json(self.ledger.heartbeat_path,{"status":"not_started","mode":"unknown"})
        counts={k:sum(s.get("engine_source")==k for s in signals) for k in ("double_resonance","e08_adaptive","aesthetic_sweet")}
        counts.update({k:sum(s.get("tier")==k for s in signals) for k in ("tier1_action","tier2_watch")})
        counts.update(total_signals=len(signals),tier1_count=counts["tier1_action"],tier2_count=counts["tier2_watch"],
                      unreviewed_count=sum(not s.get("reviewed") for s in signals),open_positions_count=len(positions.get("open_positions",[])),
                      closed_positions_count=len(positions.get("closed_positions",[])),pending_positions_count=len(positions.get("pending_positions",[])))
        filters={"all":lambda s:True,"positions":lambda s:False,"tier1":lambda s:s.get("tier")=="tier1_action",
                 "tier2":lambda s:s.get("tier")=="tier2_watch","unreviewed":lambda s:not s.get("reviewed"),
                 **{k:lambda s,k=k:s.get("engine_source")==k for k in ("double_resonance","e08_adaptive","aesthetic_sweet")}}
        if filter_name not in filters:raise ValueError("invalid signal filter")
        selected=[s for s in signals if filters[filter_name](s)];pages=max(1,math.ceil(len(selected)/page_size));page=min(page,pages)
        returns=[p["return_pct"] for p in positions.get("closed_positions",[]) if _finite(p.get("return_pct"))]
        config=read_json(self.project/"live_monitor_v2"/"config_v2.json",{})
        return {"schema":"live-monitor-v2/summary","heartbeat":heartbeat,"active_strategy":self.selection,
                "signals":[self.present_signal(s,brief=True) for s in selected[(page-1)*page_size:page*page_size]],
                "pagination":{"page":page,"page_size":page_size,"pages":pages,"total":len(selected)},"counts":counts,
                "pending_positions":[self.present_position(p) for p in positions.get("pending_positions",[])],
                "open_positions":[self.present_position(p) for p in positions.get("open_positions",[])],
                "closed_positions":[self.present_position(p) for p in positions.get("closed_positions",[])[-50:][::-1]],
                "target_strategy_id":config.get("target_strategy_id_for_review","STR-V2-0012"),
                "closed_statistics":{"count":len(returns),"wins":sum(r>0 for r in returns),"mean_return_pct":sum(returns)/len(returns) if returns else None,
                                     "sum_return_pct":sum(returns),"note":"逐笔虚拟收益之和，非账户收益；不含手续费和滑点。"},"csrf_token":self.csrf_token}

    def detail(self, signal_id, *, require_exportable=False):
        if not IDENT.fullmatch(signal_id):
            raise KeyError("signal not found")
        with self.ledger.locked():
            signal = next((s for s in self.ledger.load_signals() if s["signal_id"] == signal_id), None)
            if signal is None:
                raise KeyError("signal not found")
            target = (self.state_dir / signal.get("snapshot_path", f"snapshots/{signal_id}.json")).resolve()
            if target.parent != self.ledger.snapshots_dir.resolve() or target.suffix != ".json":
                raise ValueError("invalid snapshot path")
            dataset = read_json(target, None)
        if not isinstance(dataset, dict) or not isinstance(dataset.get("bars"), list):
            raise ValueError("frozen snapshot unavailable")
        rows = dataset["bars"]
        if not rows or len(rows) > 300 or (require_exportable and len(rows) != 300):
            raise ValueError("export requires exactly 300 frozen completed bars" if require_exportable else "invalid snapshot bar count")
        last = None
        for b in rows:
            if not isinstance(b, dict) or b.get("is_complete") is not True or not _finite(b.get("time")):
                raise ValueError("snapshot requires completed bars with numeric plotting times")
            if last is not None and b["time"] <= last:
                raise ValueError("snapshot bars are not strictly ordered")
            if not all(_finite(b.get(k)) for k in ("open", "high", "low", "close")):
                raise ValueError("snapshot has invalid OHLC values")
            if b["low"] > min(b["open"], b["close"]) or b["high"] < max(b["open"], b["close"]) or b["low"] > b["high"]:
                raise ValueError("snapshot OHLC range is invalid")
            last = b["time"]
        if rows[-1]["time"] != signal["signal_time"]:
            raise ValueError("snapshot must end at signal confirmation bar")
        for key in ("contract_id", "timeframe", "dataset_id"):
            if not dataset.get(key) or dataset[key] != signal.get(key):
                raise ValueError(f"frozen snapshot {key} does not match signal")
        # Verify the same canonical bar digest used by build_snapshot_dataset.
        # Equality between two persisted IDs alone cannot detect OHLC edits.
        if dataset.get("signal_id") != signal_id:
            raise ValueError("frozen snapshot signal_id does not match request")
        digest = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":"),
                                           allow_nan=False).encode()).hexdigest()[:24]
        expected_id = f"live_snapshot_v2:{signal_id}:{digest}"
        if dataset["dataset_id"] != expected_id:
            raise ValueError("frozen snapshot dataset_id does not match canonical bars and signal_id")
        _, enrich = _research_modules(self.project)
        draft = copy.deepcopy(signal.get("prefilled_sample_draft") or {})
        # Research chart entry anchors the signal close. Paper fills live only
        # in the separate ledger and must never be inferred from this marker.
        draft.update(purpose="entry", research_object="ma", contract_id=dataset["contract_id"],
                     timeframe=dataset["timeframe"], dataset_id=dataset["dataset_id"],
                     direction=signal["direction"], main_judgment_time=signal["signal_time"],
                     entry_time=signal["signal_time"], exit_time=None, category="pending", outcome="pending",
                     entry_reference_kind="signal_bar_close_research_only",
                     entry_price=rows[-1]["close"], exit_price=None,
                     entry_price_mode="close", exit_price_mode="close",
                     decision_time=signal["signal_time"], entry_feature_cutoff="decision_bar_close",
                     exit_feature_cutoff=None, feature_cutoff="decision_bar_close",
                     ma_config={"periods": [m["period"] for m in MA_META]})
        from live_monitor_v2.sample_export_v2 import enrich_frozen_ma_segments
        draft["ma_segments"]=enrich_frozen_ma_segments(draft.get("ma_segments",[]),dataset,main_judgment_time=draft["main_judgment_time"])
        # Use the frozen arrays (their warmup may predate the visible 300 bars).
        return {"signal": self.present_signal(signal), "dataset": dataset, "bars": rows, "ma": dataset.get("ma", {}),
                "ma_meta": MA_META, "enriched_draft": draft,
                "snapshot_bar_count": len(rows), "exportable": len(rows) == 300}

    def mark_reviewed(self, signal_id, body):
        self.assert_active_write()
        if set(body) - {"reviewed", "review_note"}:
            raise ValueError("only reviewed and review_note may be submitted")
        reviewed = body.get("reviewed", True)
        note = body.get("review_note", "")
        if type(reviewed) is not bool or not isinstance(note, str) or len(note) > 10000:
            raise ValueError("invalid reviewed flag or note")
        return {"signal": self.present_signal(self.ledger.update_signal(signal_id, {
            "reviewed": reviewed, "review_note": note,
            "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}))}

    def export(self, signal_id, body, *, manual=False):
        self.assert_active_write()
        if set(body) - ({"strategy_id", "sample"} if manual else {"strategy_id", "note"}):
            raise ValueError("only strategy_id and note may be submitted; frozen evidence is server-owned")
        config = read_json(self.project / "live_monitor_v2" / "config_v2.json", {})
        sid = body.get("strategy_id", config.get("target_strategy_id_for_review", "STR-V2-0012"))
        if not isinstance(sid, str) or not STRATEGY.fullmatch(sid):
            raise ValueError("invalid strategy_id")
        note = body.get("note")
        if note is not None and (not isinstance(note, str) or len(note) > 10000):
            raise ValueError("invalid note")
        with self.ledger.locked():
            detail = self.detail(signal_id, require_exportable=True)
            signal, dataset = detail["signal"], detail["dataset"]
            Store, _ = _research_modules(self.project)
            store = self.store_factory(self.project) if self.store_factory else Store(self.project)
            strategy = next((s for s in store.list() if s["id"] == sid), None)
            if strategy is None:
                raise ValueError("requested target strategy does not exist; no fallback or automatic creation")
            if strategy.get("purpose", "entry") != "entry" or strategy.get("research_object", "ma") != "ma":
                raise ValueError("target must be an entry MA research strategy")
            draft = detail["enriched_draft"]
            # Do not carry forward any stale server-derived annotations.
            payload = {k: copy.deepcopy(draft[k]) for k in ("contract_id", "timeframe", "dataset_id", "direction", "main_judgment_time", "ma_segments")}
            payload.update(purpose="entry", research_object="ma", focus_ma_periods=strategy.get("focus_ma_periods", []),
                           category="pending", outcome="pending", entry_time=signal["signal_time"], exit_time=None,
                           entry_price=dataset["bars"][-1]["close"], exit_price=None, entry_price_mode="close", exit_price_mode="close",
                           decision_time=signal["signal_time"], entry_feature_cutoff="decision_bar_close", exit_feature_cutoff=None, feature_cutoff="decision_bar_close",
                           entry_reference_kind="signal_bar_close_research_only",
                           ma_config={"periods": [m["period"] for m in MA_META]},
                           note=note if note is not None else draft.get("note", ""),
                           dataset_snapshot=copy.deepcopy(dataset))
            for key in ("source", "source_manifest", "source_paths", "time_basis", "aggregation_policy", "review_flags", "status", "warning", "conflicts"):
                if key in dataset:
                    payload[key] = copy.deepcopy(dataset[key])
            if manual:
                from live_monitor_v2.sample_export_v2 import enrich_manual_sample
                payload=enrich_manual_sample(payload,body.get("sample"),dataset)
            from live_monitor_v2.sample_export_v2 import annotation_content
            # One source identity per signal and target, shared by automatic
            # and manual export. Annotation changes never allocate a new ID.
            raw=json.dumps({"schema":"live-monitor-v2-export-identity/v2","signal_id":signal_id,"strategy_id":sid},sort_keys=True,separators=(",",":")).encode()
            fingerprint=hashlib.sha256(raw).hexdigest()
            source={"fingerprint":fingerprint,"run_id":"live-monitor-v2","match_id":signal_id,
                    "rule_id":"dual-engine-v2","rule_version":"2"}
            with store._lock():
                existing=store.samples(sid,include_deleted=True)
            associated=[]
            for candidate in existing:
                match=candidate.get("source_match") or {}
                source_link=(match.get("match_id")==signal_id and match.get("run_id")=="live-monitor-v2" and match.get("rule_id")=="dual-engine-v2")
                frozen_link=str(candidate.get("dataset_id","")).startswith(f"live_snapshot_v2:{signal_id}:")
                pointer_link=signal.get("saved_strategy_id")==sid and signal.get("saved_sample_id")==candidate.get("id")
                if source_link or frozen_link or pointer_link:associated.append(candidate)
            if len(associated)>1:
                raise ExportConflict("此信号已有多份来源关联样本；请在已存样本中核对，未新建或覆盖。",strategy_id=sid)
            if associated:
                sample=associated[0]
                def conflict(message):
                    return ExportConflict(message,sample_id=sample.get("id"),strategy_id=sid)
                if sample.get("deleted"):
                    raise conflict("此信号的关联样本已删除；未自动重建，请先核对已有来源记录。")
                from snapshot_resolver import load_verified_snapshot
                try:
                    _,prior_snapshot=load_verified_snapshot(store.project,store._folder_path(store._item(sid)),sample)
                except (OSError,ValueError,RuntimeError,KeyError) as exc:
                    raise conflict("已有样本的冻结来源无法核验；未新建或覆盖，请检查已存样本。") from exc
                if prior_snapshot!=dataset or any(sample.get(k)!=dataset[k] for k in ("dataset_id","contract_id","timeframe")):
                    raise conflict("已有样本的冻结来源与此信号不一致；未新建或覆盖，请检查已存样本。")
                if annotation_content(sample)!=annotation_content(payload):
                    raise conflict("此信号已存入样本库，当前注释与已存内容不同；请编辑已保存样本，不会追加或覆盖。")
                result={"sample":sample,"already_exists":True}
            else:
                result=store.add_sample(sid,payload,idempotent=True,source_match=source,render_chart=False)
                sample=result["sample"]
                if annotation_content(sample)!=annotation_content(payload):
                    raise ExportConflict("此信号已存入样本库，当前注释不同；请编辑已保存样本。",sample_id=sample.get("id"),strategy_id=sid)
            updated = self.ledger.update_signal(signal_id, {"saved_strategy_id": sid, "saved_sample_id": sample["id"],
                                                          "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            return {"sample": sample, "strategy":strategy,"strategy_id": sid, "signal": self.present_signal(updated), "already_exists": result["already_exists"]}

    def update_saved(self,sid,sample_id,body):
        self.assert_active_write()
        if not STRATEGY.fullmatch(sid) or not re.fullmatch(r"S-\d{4,}",sample_id):raise ValueError("invalid saved sample identity")
        if set(body)-{"sample","expected_revision","correction"}:raise ValueError("unsupported saved sample update fields")
        revision=body.get("expected_revision")
        if type(revision) is not int or revision<1:raise ValueError("expected_revision is required")
        correction=body.get("correction")
        if correction is not None and (not isinstance(correction,dict) or set(correction)!={"reason","source"} or any(not isinstance(correction[k],str) or not correction[k].strip() for k in correction)):
            raise ValueError("correction requires reason and source")
        Store,_=_research_modules(self.project)
        store=self.store_factory(self.project) if self.store_factory else Store(self.project)
        strategy=next((x for x in store.list() if x["id"]==sid),None)
        if strategy is None or strategy.get("purpose")!="entry" or strategy.get("research_object")!="ma":raise ValueError("target must be entry MA research")
        with store._lock():old=next((x for x in store.samples(sid,include_deleted=True) if x["id"]==sample_id),None)
        if old is None or old.get("deleted"):raise KeyError("saved sample not found")
        def conflict(message):return ExportConflict(message,sample_id=sample_id,strategy_id=sid)
        if old.get("revision",1)!=revision:raise conflict("revision_conflict：样本已更新，请重新载入后编辑。")
        match=old.get("source_match") or {};signal_id=match.get("match_id")
        if old.get("strategy_id")!=sid or not isinstance(signal_id,str) or not IDENT.fullmatch(signal_id) or match.get("strategy_id")!=sid or match.get("run_id")!="live-monitor-v2" or match.get("rule_id")!="dual-engine-v2":
            raise conflict("样本没有可验证的 V2 信号/目标来源关联，未写入。")
        from snapshot_resolver import load_verified_snapshot
        _,dataset=load_verified_snapshot(store.project,store._folder_path(store._item(sid)),old)
        bars=dataset.get("bars",[])
        digest=hashlib.sha256(json.dumps(bars,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()[:24]
        if len(bars)!=300 or any(b.get("is_complete") is not True for b in bars) or dataset.get("signal_id")!=signal_id or dataset.get("dataset_id")!=f"live_snapshot_v2:{signal_id}:{digest}" or any(dataset.get(k)!=old.get(k) for k in ("dataset_id","contract_id","timeframe")):
            raise conflict("已存样本的 V2 冻结信号身份无法核验，未写入。")
        from live_monitor_v2.sample_export_v2 import annotation_content,enrich_manual_sample
        identity={"schema":"live-monitor-v2-export-identity/v2","signal_id":signal_id,"strategy_id":sid}
        valid={hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(",",":")).encode()).hexdigest()}
        legacy={"schema":"live-monitor-v2-export/v1","signal_id":signal_id,"snapshot":dataset}
        encode=lambda value:json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        valid.add(hashlib.sha256(encode(legacy)).hexdigest())
        # Earlier manual exports encoded annotations in the source fingerprint.
        # Verify against the immutable first revision, never the current edits.
        original_path=store._machine_dir(store._item(sid),"samples")/"revisions"/f"{sample_id}.r000001.json"
        original=read_json(original_path,None)
        if isinstance(original,dict) and original.get("source_match")==match:
            owned={"id","strategy_id","revision","deleted","created_at","updated_at","source_match","source_annotation","snapshot_path","snapshot_status","chart_snapshot_status","snapshot_image_status","strategy_context","storage_generation"}
            original_payload={k:v for k,v in original.items() if k not in owned}
            valid.add(hashlib.sha256(encode({**legacy,"annotations":original_payload})).hexdigest())
        if match.get("fingerprint") not in valid:raise conflict("V2 来源指纹校验失败，原样本保持不变。")
        payload=enrich_manual_sample(old,body.get("sample"),dataset)
        # Editing preserves prior evaluation and every server-owned provenance.
        payload.update(category=old.get("category","pending"),outcome=old.get("outcome","pending"))
        if annotation_content(payload)==annotation_content(old):return {"sample":old,"strategy":strategy,"already_exists":True}
        try:saved=store.update_sample(sid,sample_id,payload,expected_revision=revision,correction=correction,render_chart=False)
        except ValueError as exc:
            if "revision_conflict" in str(exc):raise conflict("revision_conflict：样本已更新，请重新载入后编辑。") from exc
            raise
        return {"sample":saved,"strategy":strategy,"already_exists":False}


class MonitorHTTPServer(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, workbench):
        if address[0] not in ("127.0.0.1", "localhost"):
            raise ValueError("V2 service binds only to loopback")
        self.workbench = workbench
        super().__init__(address, MonitorHandler)


class MonitorHandler(BaseHTTPRequestHandler):
    server_version = "LiveMonitorV2/1"

    def log_message(self, fmt, *args):
        # Suppress request paths/bodies in routine logs.
        pass

    def _reply(self, status, data, content_type="application/json; charset=utf-8"):
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        origin=self.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin",origin)
            self.send_header("Vary","Origin")
            self.send_header("Access-Control-Allow-Methods","GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers","Content-Type, X-Live-Monitor-V2-Token")
        if status==302:self.send_header("Location","http://127.0.0.1:8780/")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(raw)

    def _host_ok(self):
        host = self.headers.get("Host", "")
        port = self.server.server_address[1]
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _path(self):
        path = unquote(urlsplit(self.path).path)
        if "\\" in path or "\x00" in path or any(p in (".", "..") for p in path.split("/")):
            raise ValueError("invalid request path")
        return path

    def do_GET(self):
        if not self._host_ok():
            return self._reply(403, {"error": "invalid local Host"})
        try:
            path = self._path()
            origin=self.headers.get("Origin")
            if origin is not None and origin not in ALLOWED_ORIGINS:
                return self._reply(403,{"error":"origin is not an approved research workbench"})
            if path in ("/","/index.html"):
                return self._reply(302,b"","text/plain")
            if path == API + "/summary":
                query=parse_qs(urlsplit(self.path).query)
                return self._reply(200,self.server.workbench.summary(int(query.get("page",["1"])[0]),int(query.get("page_size",["40"])[0]),query.get("filter",["all"])[0]))
            prefix = API + "/signals/"
            if path.startswith(prefix) and "/" not in path[len(prefix):]:
                return self._reply(200, self.server.workbench.detail(path[len(prefix):]))
            return self._reply(404, {"error": "route not found"})
        except KeyError:
            self._reply(404, {"error": "signal not found"})
        except (ValueError, TypeError) as exc:
            self._reply(422, {"error": str(exc)})
        except (OSError, RuntimeError):
            self._reply(503, {"error": "local state or dependency unavailable"})

    def do_OPTIONS(self):
        if not self._host_ok() or self.headers.get("Origin") not in ALLOWED_ORIGINS:
            return self._reply(403,{"error":"invalid host or origin"})
        try:path=self._path()
        except ValueError:return self._reply(422,{"error":"invalid request path"})
        if not path.startswith(API+"/"):return self._reply(404,{"error":"route not found"})
        requested={h.strip().lower() for h in self.headers.get("Access-Control-Request-Headers","").split(",") if h.strip()}
        if self.headers.get("Access-Control-Request-Method") not in {"GET","POST"} or requested-{"content-type","x-live-monitor-v2-token"}:
            return self._reply(403,{"error":"unsupported preflight"})
        return self._reply(204,b"","text/plain")

    def do_POST(self):
        if not self._host_ok():
            return self._reply(403, {"error": "invalid local Host"})
        origin = self.headers.get("Origin")
        if origin is not None and origin not in ALLOWED_ORIGINS:
            return self._reply(403, {"error": "same-origin request required"})
        token = self.headers.get("X-Live-Monitor-V2-Token", "")
        if not secrets.compare_digest(token, self.server.workbench.csrf_token):
            return self._reply(403, {"error": "valid workbench token required"})
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            return self._reply(415, {"error": "application/json required"})
        try:
            if self.headers.get("Transfer-Encoding"):
                raise ValueError("chunked requests are not accepted")
            size = int(self.headers.get("Content-Length", "0"))
            if size < 0 or size > 262144:
                return self._reply(413, {"error": "request body too large"})
            body = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("JSON object required")
            path = self._path()
            saved_match=re.fullmatch(re.escape(API)+r"/strategies/(STR-V2-\d{4,})/samples/(S-\d{4,})/update-reviewed-sample",path)
            if saved_match:
                return self._reply(200,self.server.workbench.update_saved(*saved_match.groups(),body))
            match = re.fullmatch(re.escape(API) + r"/signals/([A-Za-z0-9_-]{1,180})/(mark-reviewed|export-to-strategy|save-reviewed-sample)", path)
            if not match:
                return self._reply(404, {"error": "route not found"})
            ident, action = match.groups()
            value = self.server.workbench.mark_reviewed(ident, body) if action == "mark-reviewed" else self.server.workbench.export(ident, body, manual=action=="save-reviewed-sample")
            self._reply(200, value)
        except KeyError:
            self._reply(404, {"error": "signal not found"})
        except ExportConflict as exc:
            self._reply(409,{"error":str(exc),"code":"signal_already_exported","sample_id":exc.sample_id,"strategy_id":exc.strategy_id})
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            self._reply(422, {"error": str(exc)})
        except (OSError, RuntimeError):
            self._reply(503, {"error": "local state or strategy store unavailable"})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=("127.0.0.1", "localhost"), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8781)
    parser.add_argument("--state-dir", type=Path)
    args = parser.parse_args(argv)
    server = MonitorHTTPServer((args.host, args.port), Workbench(state_dir=args.state_dir))
    print(f"V2 workbench: http://127.0.0.1:{server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
