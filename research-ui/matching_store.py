"""Immutable rule versions, frozen datasets, scan manifests and human review."""
from __future__ import annotations
import copy, hashlib, json, math, os, re, threading, uuid, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from rule_engine import ENGINE_VERSION, scan_dataset, validate_rule
from process_rule_engine import ENGINE_VERSION as PROCESS_ENGINE_VERSION
from evolution_rule_engine import ENGINE_VERSION as EVOLUTION_ENGINE_VERSION
from quality import valid_row, new_diagnostics, parse_flag, research_admission, RESEARCH_ADMISSION_POLICY, row_quality, window_quality
from frozen_datasets import assert_default_research_root, canonical_json_bytes, compression_enabled, read_dataset_file, write_reference_file

def _now(): return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
def _safe_id(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", value): raise ValueError(f"invalid {label}")
    return value
def _box(rows, signal_index, spec, default=None, *, include_ma=False, research_context=False):
    spec=spec or default
    if not spec: return None
    a=max(0,signal_index-int(spec.get("bars_before",0))); z=min(len(rows)-1,signal_index+int(spec.get("bars_after",0)))
    if a>z: return None
    window=rows[a:z+1]
    lows=[float(x["low"]) for x in window if row_quality(x,research_context=research_context)[0]]
    highs=[float(x["high"]) for x in window if row_quality(x,research_context=research_context)[0]]
    if include_ma:
        # Raw adapter bars do not carry indicator columns, so derive the same
        # completed-close SMA overlays here. Warmup may begin before the box.
        for idx in range(a,z+1):
            for period in (3,5,10,20,35,50,60):
                first=idx-period+1
                if first<0: continue
                sample=rows[first:idx+1]
                if len(sample)!=period or not window_quality(rows,first,idx,research_context=research_context)[0]: continue
                if any(not row_quality(r,research_context=research_context)[0] for r in sample): continue
                value=sum(float(r["close"]) for r in sample)/period; lows.append(value); highs.append(value)
    return {"start_time":window[0].get("time",window[0].get("source_time")),"end_time":window[-1].get("time",window[-1].get("source_time")),"low":min(lows) if lows else None,"high":max(highs) if highs else None}
def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp=path.with_name("."+path.name+"."+uuid.uuid4().hex+".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    for attempt in range(8):
        try:
            os.replace(tmp,path)
            return
        except PermissionError:
            if attempt==7:
                try: tmp.unlink(missing_ok=True)
                finally: raise
            time.sleep(0.02*(attempt+1))
def _read(path):
    for attempt in range(5):
        try: return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:
            if attempt==4: raise
            time.sleep(.01*(attempt+1))
def _in_range(value,start,end):
    try: x=float(value)
    except (TypeError,ValueError): return False
    return (start is None or x>=start) and (end is None or x<=end)

def _canonical(value): return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
def _fingerprint(strategy_id, rule, engine_version, dataset_digest, target, hit):
    identity={"strategy_id":strategy_id,"rule":rule,"engine_version":engine_version,"dataset_digest":dataset_digest,"contract_id":target.get("contract_id"),"timeframe":target.get("timeframe"),"direction":hit.get("direction"),"orientation":hit.get("orientation"),"signal_time":hit.get("signal_time",hit.get("time",hit.get("confirmation_time",hit.get("start_time")))),"signal":{k:hit.get(k) for k in ("signal","signal_value","confirmation_time","start_time","end_time","overall_range","context","stages","entry_ma","entry_candles","exit_ma","exit_candles") if k in hit}}
    return hashlib.sha256(_canonical(identity).encode("utf-8")).hexdigest()

def _is_reviewed_feedback(row):
    """An axis-specific explicit latest judgment makes a hit reviewed."""
    return bool(row) and (
        row.get("pattern_fit") in ("match", "mismatch", "uncertain")
        or row.get("outcome") in ("success", "failure", "pending")
    )

def _effective_review_events(events):
    """Apply append-only undo events to recover the complete current review state."""
    effective=[]
    for event in events:
        if event.get("action")=="undo":
            if effective: effective.pop()
        else: effective.append(event)
    return effective

def _current_feedback(events):
    """Return feedback active after the most recent explicit restore barrier."""
    effective=_effective_review_events(events)
    last_restore=max((i for i,event in enumerate(effective) if event.get("action")=="restore"),default=-1)
    return next((x for x in reversed(effective[last_restore+1:]) if not x.get("action")),None)

def _matching_locked(method):
    """Serialize a matching API operation from path lookup through its final write."""
    def wrapped(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    wrapped.__name__ = method.__name__
    wrapped.__doc__ = method.__doc__
    return wrapped

class ActiveScanConflict(RuntimeError):
    pass

class MatchingStore:
    MAX_TARGETS=64; MATCH_LIMIT=5000; MAX_JOBS=2
    def __init__(self, store, dataset_loader: Callable, *, recover=True):
        self.store=store; self.dataset_loader=dataset_loader; self._lock=threading.RLock(); self._active=0; self._active_sids={}
        if recover:
            for item in store.list(): self._recover(item["id"])
    def _root(self,sid):
        item=self.store._item(sid); root=(self.store._machine_dir(item,"rules")).resolve()
        if not root.is_relative_to(self.store._folder_path(item).resolve()): raise ValueError("invalid strategy rules path")
        (root/"inbox").mkdir(parents=True,exist_ok=True); return root
    def _check_purpose(self, sid, rule):
        purpose = self.store._item(sid).get("purpose")
        if rule.get("purpose") != purpose:
            raise ValueError(f"rule purpose {rule.get('purpose')} does not match strategy purpose {purpose}")
    def _validate_path(self,path,root):
        p=path.resolve()
        if not p.is_relative_to(root.resolve()): raise ValueError("path escapes strategy rules folder")
        return p
    def _read_dataset(self, path):
        return read_dataset_file(self.store.project, path, self.store.root)
    def _rule_path(self,sid,rid,version): return self._root(sid)/rid/(version+".json")
    def _recover(self,sid):
        root=self._scan_root(sid)
        if not root.exists(): return
        for manifest in root.glob("*/manifest.json"):
            try:
                obj=_read(manifest)
                if obj.get("status") in ("queued","running"):
                    obj["status"]="failed"; obj["completed_at"]=_now(); obj.setdefault("errors",[]).append({"type":"interrupted","message":"server restarted before scan finished"}); _write(manifest,obj)
            except (OSError,ValueError): continue
    @_matching_locked
    def list_rules(self,sid):
        root=self._root(sid); rules=[]
        for p in sorted(root.glob("*/*.json")):
            if p.parent.name=="inbox": continue
            self._validate_path(p,root)
            try:
                r=_read(p); rules.append({**r,"imported_at":r.get("imported_at")})
            except (OSError,ValueError): continue
        candidate_status={"state":"missing","error":None,"current_rule_id":None,"current_rule_version":None}
        item=self.store._item(sid)
        if item.get("storage_layout")=="continuous/v1":
            candidate_path=self.store._folder_path(item)/"当前研究"/"候选规则.json"
            try:
                envelope=_read(candidate_path)
                if not isinstance(envelope,dict) or set(envelope)!={"strategy_id","rule"}: raise ValueError("candidate envelope must contain strategy_id and rule")
                if envelope["strategy_id"]!=sid: raise ValueError("candidate belongs to another strategy")
                if envelope["rule"] is None: candidate_status["state"]="empty"
                else:
                    candidate=validate_rule(envelope["rule"]); candidate_status.update(current_rule_id=candidate["rule_id"],current_rule_version=candidate["version"])
                    self._check_purpose(sid,candidate)
                    imported=next((r for r in rules if (r.get("rule_id"),r.get("version"))==(candidate["rule_id"],candidate["version"])),None)
                    if imported is None:
                        imported=self.put_rule(sid,candidate); rules.append(imported); candidate_status["state"]="current"
                    elif {k:v for k,v in imported.items() if k!="imported_at"}==candidate: candidate_status["state"]="current"
                    else: candidate_status.update(state="invalid",error="current imported rule content differs")
            except Exception as exc: candidate_status.update(state="invalid",error=str(exc)[:500])
        purpose=self.store._item(sid).get("purpose")
        doc="EVOLUTION_RULE_FORMAT.md" if purpose=="evolution" else "PROCESS_RULE_FORMAT.md" if purpose in ("entry","exit") else "RULE_FORMAT.md"
        return {"rules":rules,"candidate_status":candidate_status,"inbox_path":str(root/"inbox"),"format_path":str(Path(__file__).with_name(doc))}
    @_matching_locked
    def put_rule(self,sid,rule):
        r=validate_rule(rule); self._check_purpose(sid,r); root=self._root(sid); path=self._rule_path(sid,r["rule_id"],r["version"]); self._validate_path(path,root)
        with self._lock:
            if path.exists():
                old=_read(path)
                comparable={k:v for k,v in old.items() if k!="imported_at"}
                if comparable==r: return {**old,"imported_at":old.get("imported_at")}
                raise ValueError("rule version already exists with different content")
            saved={**r,"imported_at":_now()}; _write(path,saved); return saved
    @_matching_locked
    def reload_rules(self,sid):
        root=self._root(sid); imported=[]; errors=[]
        for p in sorted((root/"inbox").glob("*.json")):
            try:
                self._validate_path(p,root); r=validate_rule(_read(p)); imported.append(self.put_rule(sid,r))
            except Exception as exc: errors.append({"file":p.name,"error":str(exc)[:500]})
        return {"imported":imported,"errors":errors}
    def _scan_root(self,sid): return self.store._machine_dir(self.store._item(sid),"scans")
    @_matching_locked
    def start_scan(self,sid,body):
        if set(body)-{"rule_id","rule_version","targets","from_time","to_time"}: raise ValueError("unknown scan fields")
        rid=_safe_id(body.get("rule_id"),"rule_id"); version=_safe_id(body.get("rule_version"),"rule_version")
        rule_path=self._rule_path(sid,rid,version)
        if not rule_path.is_file(): raise KeyError("rule version not found")
        stored_rule=_read(rule_path); rule=validate_rule({k:v for k,v in stored_rule.items() if k!="imported_at"}); self._check_purpose(sid,rule); targets=body.get("targets")
        if not isinstance(targets,list) or not targets or len(targets)>self.MAX_TARGETS: raise ValueError(f"targets must contain 1..{self.MAX_TARGETS} items")
        if any(not isinstance(t,dict) or set(t)!={"contract_id","timeframe"} or not isinstance(t["contract_id"],str) or not isinstance(t["timeframe"],str) for t in targets): raise ValueError("each target requires contract_id and timeframe")
        if len({(t["contract_id"],t["timeframe"]) for t in targets})!=len(targets): raise ValueError("duplicate targets are not allowed")
        start,end=body.get("from_time"),body.get("to_time")
        for x,k in ((start,"from_time"),(end,"to_time")):
            if x is not None and (isinstance(x,bool) or not isinstance(x,(int,float))): raise ValueError(f"{k} must be epoch seconds")
        if start is not None and end is not None and start>end: raise ValueError("from_time must be <= to_time")
        with self._lock:
            if self._active>=self.MAX_JOBS: raise ValueError("maximum simultaneous scan jobs reached")
            run_id="R-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")+"-"+uuid.uuid4().hex[:8]
            folder=self._scan_root(sid)/run_id
            self._active+=1; self._active_sids[sid]=self._active_sids.get(sid,0)+1
            try:
                folder.mkdir(parents=True,exist_ok=False)
                _write(folder/"rule.json",rule)
                schema=rule.get("schema"); evolution=schema=="research.evolution-rule/v1"; process=schema=="research.process-rule/v1"
                engine=EVOLUTION_ENGINE_VERSION if evolution else PROCESS_ENGINE_VERSION if process else ENGINE_VERSION
                manifest={"run_id":run_id,"strategy_id":sid,"rule_id":rid,"rule_version":version,"engine_version":engine,"formula_version":"stage-window/v2" if evolution else "process-contiguous/v2" if process else "sma-fd/v2","quality_policy_version":RESEARCH_ADMISSION_POLICY,"status":"queued","created_at":_now(),"completed_at":None,"progress":{"done":0,"total":len(targets)},"errors":[],"target_count":len(targets),"dataset_ids":[],"coverage":[],"target_outcomes":{"matched":0,"zero_match":0,"skipped":0,"failed":0,"unprocessed":0},"diagnostics":new_diagnostics(),"performance_evaluated":False,"match_count":0,"match_limit":self.MATCH_LIMIT,"from_time":start,"to_time":end,"targets":targets,"unscanned_targets":[]}
                _write(folder/"manifest.json",manifest); _write(folder/"matches.json",[]); _write(folder/"feedback.json",[])
                threading.Thread(target=self._run,args=(sid,run_id,targets,rule,start,end),daemon=True,name="rule-scan-"+run_id).start()
                return manifest
            except Exception:
                self._active=max(0,self._active-1)
                remaining=self._active_sids.get(sid,0)-1
                if remaining>0: self._active_sids[sid]=remaining
                else: self._active_sids.pop(sid,None)
                raise
    def _run(self,sid,run_id,targets,rule,start,end):
        folder=None; all_matches=[]; errors=[]; coverage=[]; dataset_ids=[]; run_diag=new_diagnostics(); frozen_count=0; successful_count=0; done_targets=0; stopped_at=None; outcomes={"matched":0,"zero_match":0,"skipped":0,"failed":0,"unprocessed":0}
        try:
            folder=self._scan_root(sid)/run_id; m=_read(folder/"manifest.json"); m["status"]="running"; _write(folder/"manifest.json",m)
            for i,target in enumerate(targets):
                try:
                    cid=target["contract_id"]; ds=self.dataset_loader(cid.split(":")[-1],target["timeframe"],cid)
                    if ds.get("contract_id") and ds["contract_id"]!=cid: raise ValueError("loaded dataset contract_id mismatch")
                    if ds.get("timeframe") and ds["timeframe"]!=target["timeframe"]: raise ValueError("loaded dataset timeframe mismatch")
                    if not isinstance(ds.get("dataset_id"),str) or not ds["dataset_id"]: raise ValueError("dataset has no stable dataset_id")
                    ds=copy.deepcopy(ds); dataset_digest=hashlib.sha256(_canonical(ds).encode("utf-8")).hexdigest(); ds_path=folder/"datasets"/(f"D-{i+1:03d}.json")
                    if compression_enabled():
                        assert_default_research_root(self.store.project, self.store.root)
                        ds_path.parent.mkdir(parents=True, exist_ok=True)
                        write_reference_file(self.store.project, ds_path, canonical_json_bytes(ds))
                    else: _write(ds_path,ds)
                    frozen_count+=1; dataset_ids.append(ds["dataset_id"])
                    rows=ds.get("bars",[])
                    admission=research_admission(ds)
                    if not admission["allowed"]:
                        reason="; ".join(admission["blocking_reasons"])
                        scan_diag=new_diagnostics(len(rows) if isinstance(rows,list) else 0)
                        coverage.append({"contract_id":ds.get("contract_id"),"timeframe":ds.get("timeframe"),"dataset_id":ds.get("dataset_id"),"row_count":len(rows) if isinstance(rows,list) else 0,"scanned_row_count":0,"diagnostics":scan_diag,"source":ds.get("source"),"source_manifest":ds.get("source_manifest"),"source_paths":ds.get("source_paths"),"time_basis":ds.get("time_basis"),"aggregation_policy":ds.get("aggregation_policy"),"review_flags":ds.get("review_flags"),"status":ds.get("status"),"warning":ds.get("warning"),"research_admission":admission,"target_outcome":"skipped","match_count":0,"evaluated_candidates":0,"excluded_candidates":0,"error":reason})
                        errors.append({"type":"research_admission_blocked","target":target,"dataset_id":ds.get("dataset_id"),"status":ds.get("status"),"message":reason})
                        outcomes["skipped"]+=1
                        done_targets=i+1; m=_read(folder/"manifest.json"); m.update(progress={"done":done_targets,"total":len(targets)},coverage=coverage,target_outcomes=dict(outcomes)); _write(folder/"manifest.json",m); continue
                    # Compute features against the complete frozen history, then
                    # apply the requested epoch range only to emitted signals.
                    scan_diag=new_diagnostics(len(rows))
                    hits,errs=scan_dataset(rule,ds,match_limit=max(0,self.MATCH_LIMIT-len(all_matches)),from_time=start,to_time=end,diagnostics=scan_diag,quality_context={"admitted":True,"policy_version":RESEARCH_ADMISSION_POLICY})
                except Exception as exc:
                    errors.append({"type":"dataset_error","target":target,"message":str(exc)[:500]})
                    coverage.append({"contract_id":target.get("contract_id"),"timeframe":target.get("timeframe"),"dataset_id":None,"row_count":0,"scanned_row_count":0,"diagnostics":new_diagnostics(),"target_outcome":"failed","match_count":0,"evaluated_candidates":0,"excluded_candidates":0,"error":str(exc)[:500]})
                    outcomes["failed"]+=1
                    done_targets=i+1; m=_read(folder/"manifest.json"); m["progress"]={"done":done_targets,"total":len(targets)}; m["coverage"]=coverage; m["target_outcomes"]=dict(outcomes); _write(folder/"manifest.json",m)
                    continue
                derived_warmup=rule.get("quality",{}).get("require_warmup_sufficient") is True and any(not isinstance(x,dict) or parse_flag(x.get("warmup_sufficient")) is None for x in rows)
                scan_quality_flags=list(ds.get("review_flags") or [])+(["source_conflicts_present"] if ds.get("conflicts") else [])+(["warmup_derived_from_rule_dependencies"] if derived_warmup else [])
                for hit in hits:
                    mid=f"M-{len(all_matches)+1:06d}"
                    if rule.get("schema") in ("research.evolution-rule/v1","research.process-rule/v1"):
                        hit.pop("confirmation_index",None)
                        hit.update({"match_id":mid,"run_id":run_id,"rule_id":rule["rule_id"],"rule_version":rule["version"],"context":hit.get("overall_range"),"entry_ma":None,"entry_candles":None,"exit_ma":None,"exit_candles":None,"quality_flags":scan_quality_flags})
                    else:
                        annotation="entry" if rule["purpose"]=="entry" else "exit"
                        signal_index=hit.pop("signal_index")
                        boxes=rule.get("boxes",{}); bspec=boxes.get("context",{}); ma=boxes.get(annotation+"_ma",{}); candles=boxes.get(annotation+"_candles",{})
                        ctx=_box(rows,signal_index,bspec,default={"bars_before":0,"bars_after":0},research_context=True)
                        hit.update({"match_id":mid,"run_id":run_id,"rule_id":rule["rule_id"],"rule_version":rule["version"],"context":ctx,"entry_ma":_box(rows,signal_index,ma,include_ma=True,research_context=True) if annotation=="entry" else None,"entry_candles":_box(rows,signal_index,candles,research_context=True) if annotation=="entry" else None,"exit_ma":_box(rows,signal_index,ma,include_ma=True,research_context=True) if annotation=="exit" else None,"exit_candles":_box(rows,signal_index,candles,research_context=True) if annotation=="exit" else None,"quality_flags":scan_quality_flags})
                    engine=EVOLUTION_ENGINE_VERSION if rule.get("schema")=="research.evolution-rule/v1" else PROCESS_ENGINE_VERSION if rule.get("schema")=="research.process-rule/v1" else ENGINE_VERSION
                    hit["fingerprint"]=_fingerprint(sid,rule,engine,dataset_digest,target,hit)
                    all_matches.append(hit)
                errors.extend(errs)
                for key in ("total_rows","in_range_rows","evaluated_candidates","matched_candidates","nonmatching_candidates","excluded_candidates","unprocessed_candidates"):
                    run_diag[key]=run_diag.get(key,0)+scan_diag.get(key,0)
                run_diag["direction_count"]=max(run_diag.get("direction_count",0),scan_diag.get("direction_count",0))
                for key,value in scan_diag.get("reasons",{}).items(): run_diag["reasons"][key]=run_diag["reasons"].get(key,0)+value
                successful_count+=1
                time_values=[r.get("source_time",r.get("time")) for r in rows]
                last_evaluated_index=next((e["last_evaluated_index"] for e in errs if e.get("type")=="match_limit" and "last_evaluated_index" in e),len(rows)-1)
                scanned_rows=sum(1 for row in rows[:last_evaluated_index+1] if _in_range(row.get("time"),start,end))
                quality_gate=None
                if rule.get("quality",{}).get("require_warmup_sufficient") is True:
                    missing_warmup=sum(1 for x in rows if not isinstance(x,dict) or parse_flag(x.get("warmup_sufficient")) is None)
                    invalid_warmup=sum(1 for x in rows if isinstance(x,dict) and x.get("warmup_sufficient") is not None and parse_flag(x.get("warmup_sufficient")) is None)
                    quality_gate={"field":"warmup_sufficient","required_value":True,"true_count":sum(1 for x in rows if isinstance(x,dict) and parse_flag(x.get("warmup_sufficient")) is True),"false_count":sum(1 for x in rows if isinstance(x,dict) and parse_flag(x.get("warmup_sufficient")) is False),"unknown_count":missing_warmup,"invalid_explicit_count":invalid_warmup,"warmup_basis":"derived_from_rule_dependencies" if missing_warmup else "source_flags_plus_rule_dependencies","policy_version":RESEARCH_ADMISSION_POLICY}
                target_matches=len(hits); interrupted=any(e.get("type")=="match_limit" for e in errs); target_outcome="unprocessed" if interrupted else "matched" if target_matches else "zero_match" if scan_diag.get("evaluated_candidates",0)>0 else "skipped"
                outcomes[target_outcome]+=1
                coverage.append({"contract_id":ds.get("contract_id"),"timeframe":ds.get("timeframe"),"dataset_id":ds.get("dataset_id"),"row_count":len(rows),"scanned_row_count":scanned_rows,"diagnostics":scan_diag,"first_source_time":next((x for x in time_values if x is not None),None),"last_source_time":next((x for x in reversed(time_values) if x is not None),None),"source":ds.get("source"),"source_manifest":ds.get("source_manifest"),"source_paths":ds.get("source_paths"),"time_basis":ds.get("time_basis"),"aggregation_policy":ds.get("aggregation_policy"),"review_flags":ds.get("review_flags"),"status":ds.get("status"),"warning":ds.get("warning"),"conflicts":ds.get("conflicts"),"active_eligible":ds.get("active_eligible"),"entry_allowed":ds.get("entry_allowed"),"quality_gate":quality_gate,"research_admission":admission,"target_outcome":target_outcome,"match_count":target_matches,"evaluated_candidates":scan_diag.get("evaluated_candidates",0),"excluded_candidates":scan_diag.get("excluded_candidates",0)})
                done_targets=i+1; m=_read(folder/"manifest.json"); m["progress"]={"done":done_targets,"total":len(targets)}; m["coverage"]=coverage; m["target_outcomes"]=dict(outcomes); _write(folder/"manifest.json",m)
                if interrupted: stopped_at=i+1; break
            _write(folder/"matches.json",all_matches)
            if stopped_at is not None:
                for pending_target in targets[stopped_at:]:
                    outcomes["unprocessed"]+=1
                    coverage.append({"contract_id":pending_target.get("contract_id"),"timeframe":pending_target.get("timeframe"),"dataset_id":None,"row_count":0,"scanned_row_count":0,"diagnostics":new_diagnostics(),"target_outcome":"unprocessed","match_count":0,"evaluated_candidates":0,"excluded_candidates":0,"error":"scan stopped at configured match cap"})
            actual_targets=outcomes["matched"]+outcomes["zero_match"]
            final_status="failed" if successful_count==0 and (outcomes["skipped"]==0 or errors) else "partial" if outcomes["failed"] or outcomes["unprocessed"] or (errors and actual_targets) else "completed"
            m=_read(folder/"manifest.json"); m.update(status=final_status,completed_at=_now(),errors=errors,coverage=coverage,diagnostics=run_diag,target_outcomes=outcomes,match_count=len(all_matches),dataset_ids=dataset_ids,progress={"done":done_targets,"total":len(targets)},unscanned_targets=targets[stopped_at:] if stopped_at is not None else []); _write(folder/"manifest.json",m)
        except Exception as exc:
            if folder is None or not (folder/"manifest.json").is_file():
                return
            m=_read(folder/"manifest.json"); m.update(status="partial" if frozen_count or all_matches else "failed",completed_at=_now(),errors=errors+[{"type":"scan_error","message":str(exc)[:500]}],coverage=coverage,target_outcomes=outcomes,match_count=len(all_matches),dataset_ids=dataset_ids); _write(folder/"matches.json",all_matches); _write(folder/"manifest.json",m)
        finally:
            with self._lock:
                self._active=max(0,self._active-1)
                remaining=self._active_sids.get(sid,0)-1
                if remaining>0: self._active_sids[sid]=remaining
                else: self._active_sids.pop(sid,None)
    @_matching_locked
    def delete_strategy(self,sid,*,delete_folder=False,expected_folder_path=None):
        if sid in self._active_sids:
            raise ActiveScanConflict("strategy has an active scan; wait for it to finish before deleting")
        return self.store.delete_strategy(sid,delete_folder=delete_folder,expected_folder_path=expected_folder_path)
    @_matching_locked
    def list_runs(self,sid):
        root=self._scan_root(sid); result=[]
        if root.exists():
            for p in sorted(root.glob("*/manifest.json"),reverse=True):
                try: result.append(_read(p))
                except (OSError,ValueError): pass
        return result
    @_matching_locked
    def _run_folder(self,sid,rid):
        rid=_safe_id(rid,"run_id"); root=self._scan_root(sid); p=(root/rid).resolve()
        if not p.is_relative_to(root.resolve()) or not (p/"manifest.json").is_file(): raise KeyError("scan not found")
        return p
    def _fingerprint_events(self,sid,fingerprint,legacy_match_id=None):
        index=self._review_event_index(sid)
        return list(index.get(f"fp:{fingerprint}" if fingerprint else f"mid:{legacy_match_id}",[]))
    def _review_event_index(self,sid):
        events={}
        try: root=self._scan_root(sid)
        except KeyError: return events
        if root.exists():
            for run in root.iterdir():
                if not run.is_dir() or not (run/"feedback.json").is_file(): continue
                try: rows=_read(run/"feedback.json")
                except (OSError,ValueError): continue
                matches={x.get("match_id"):x for x in _read(run/"matches.json")} if (run/"matches.json").is_file() else {}
                for row in rows:
                    match=matches.get(row.get("match_id"),{})
                    key=f"fp:{match.get('fingerprint')}" if match.get("fingerprint") else f"mid:{row.get('match_id')}"
                    events.setdefault(key,[]).append(row)
        for rows in events.values(): rows.sort(key=lambda x:(int(x.get("revision",0)),x.get("created_at","")))
        return events
    @staticmethod
    def _queue_state(events):
        effective=_effective_review_events(events); latest=effective[-1] if effective else None
        if latest and latest.get("action")=="skip": state="skipped"
        elif latest and latest.get("action")=="restore": state="pending"
        elif latest and _is_reviewed_feedback(latest): state="reviewed"
        else: state="pending"
        revision=max((int(x.get("revision",0)) for x in events),default=0)
        return state,revision
    @_matching_locked
    def get_run(self,sid,rid,event_index=None):
        p=self._run_folder(sid,rid); m=_read(p/"manifest.json"); matches=_read(p/"matches.json"); feedback=_read(p/"feedback.json"); latest={}
        stored_rule=_read(p/"rule.json") if (p/"rule.json").is_file() else {}
        frozen_datasets={}
        missing_fingerprints=[match for match in matches if not match.get("fingerprint")]
        if missing_fingerprints:
            needed_dataset_ids={match.get("dataset_id") for match in missing_fingerprints if match.get("dataset_id")}
            for dataset_path in (p/"datasets").glob("*.json"):
                try:
                    data=self._read_dataset(dataset_path)
                    if data.get("dataset_id") in needed_dataset_ids:
                        frozen_datasets[data.get("dataset_id")]=data
                except (OSError,ValueError): continue
        for match in missing_fingerprints:
            dataset=frozen_datasets.get(match.get("dataset_id"))
            if dataset is not None:
                target={"contract_id":match.get("contract_id",dataset.get("contract_id")),"timeframe":match.get("timeframe",dataset.get("timeframe"))}
                data_digest=hashlib.sha256(_canonical(dataset).encode("utf-8")).hexdigest()
                match["fingerprint"]=_fingerprint(sid,stored_rule,m.get("engine_version"),data_digest,target,match)
        queue_counts={"pending":0,"reviewed":0,"skipped":0}; decorated=[]; event_index=event_index if event_index is not None else self._review_event_index(sid)
        for original in matches:
            match=dict(original); event_key=f"fp:{match.get('fingerprint')}" if match.get("fingerprint") else f"mid:{match.get('match_id')}"; events=event_index.get(event_key) or event_index.get(f"mid:{match.get('match_id')}",[]); state,revision=self._queue_state(events)
            latest_review=_current_feedback(events); review_view=None
            if latest_review:
                latest[match.get("match_id")]=latest_review
                review_view={**latest_review,"pattern_fit":latest_review.get("pattern_fit","pending"),"outcome":latest_review.get("outcome")}
            match.update(queue_state=state,review_revision=revision,latest_feedback=review_view); decorated.append(match); queue_counts[state]+=1
        reviewed=[latest[x["match_id"]].get("pattern_fit","pending") for x in matches if x["match_id"] in latest and latest[x["match_id"]].get("pattern_fit","pending")!="pending"]
        counts={x:sum(1 for y in reviewed if y==x) for x in ("match","mismatch","uncertain")}; total=len(matches); reviewed_count=len(reviewed)
        outcome_counts={"unreviewed":0,"success":0,"failure":0,"pending":0}
        for match in matches:
            row=latest.get(match.get("match_id")); outcome=row.get("outcome") if row else None
            outcome_counts[outcome if outcome in ("success","failure","pending") else "unreviewed"]+=1
        reviewed_count=sum(1 for match in matches if _is_reviewed_feedback(latest.get(match.get("match_id"))))
        summary={"pending":total-sum(counts.values()),**counts,"reviewed":sum(counts.values()),"reviewed_count":reviewed_count,"unreviewed_count":total-reviewed_count,"total":total,"agreement_rate":(counts["match"]/(counts["match"]+counts["mismatch"])) if counts["match"]+counts["mismatch"] else None,"outcome_counts":outcome_counts,"outcome_reviewed_count":total-outcome_counts["unreviewed"]}
        summary["queue_counts"]=queue_counts
        return {"run":m,"matches":decorated,"feedback":feedback,"summary":summary}
    @_matching_locked
    def dataset_for_match(self,sid,rid,mid):
        p=self._run_folder(sid,rid); match=next((x for x in _read(p/"matches.json") if x["match_id"]==mid),None)
        if match is None: raise KeyError("match not found")
        datasets=list((p/"datasets").glob("*.json")); dataset=None
        for f in datasets:
            obj=self._read_dataset(f)
            if obj.get("dataset_id")==match.get("dataset_id"): dataset=obj; break
        if dataset is None: raise KeyError("frozen dataset not found")
        events=self._fingerprint_events(sid,match.get("fingerprint"),mid); feedback=_current_feedback(events)
        return {"dataset":dataset,"match":match,"feedback":feedback}
    @_matching_locked
    def add_feedback(self,sid,rid,mid,body):
        if not isinstance(body,dict): raise ValueError("feedback body must be an object")
        allowed_fields={"expected_revision","outcome","pattern_fit","note","box_notes"}
        if set(body)-allowed_fields: raise ValueError("feedback contains unknown fields")
        editable_fields=set(body)-{"expected_revision"}
        if "expected_revision" not in body or not editable_fields: raise ValueError("feedback requires expected_revision and at least one editable field")
        if "outcome" in body and body["outcome"] not in ("success","failure","pending"): raise ValueError("invalid outcome")
        if "pattern_fit" in body and body["pattern_fit"] not in ("pending","match","mismatch","uncertain"): raise ValueError("invalid pattern_fit")
        if "note" in body and not isinstance(body["note"],str): raise ValueError("note must be text")
        if "box_notes" in body and not isinstance(body["box_notes"],dict): raise ValueError("box_notes must be an object")
        p=self._run_folder(sid,rid); stored_rule=_read(p/"rule.json")
        allowed_notes={"context","entry_ma","entry_candles","exit_ma","exit_candles"}
        if stored_rule.get("schema")=="research.evolution-rule/v1": allowed_notes={"overall_range",*("stage:"+x["id"] for x in stored_rule.get("stages",[]))}
        elif stored_rule.get("schema")=="research.process-rule/v1": allowed_notes|={"overall_range",*("stage:"+x["id"] for x in stored_rule.get("stages",[]))}
        if "box_notes" in body and (set(body["box_notes"])-allowed_notes or any(not isinstance(v,str) for v in body["box_notes"].values())): raise ValueError("box_notes requires known box keys and text values")
        if isinstance(body["expected_revision"],bool) or not isinstance(body["expected_revision"],int) or body["expected_revision"]<0: raise ValueError("expected_revision must be a nonnegative integer")
        matches=_read(p/"matches.json")
        if not any(x["match_id"]==mid for x in matches): raise KeyError("match not found")
        match=next(x for x in matches if x["match_id"]==mid); fingerprint=match.get("fingerprint")
        with self._lock:
            all_fb=_read(p/"feedback.json"); history=self._fingerprint_events(sid,fingerprint,mid); latest=_current_feedback(history); revision=max((int(x.get("revision",0)) for x in history),default=0)
            if revision!=body["expected_revision"]: raise ValueError(f"revision_conflict: expected {revision}")
            row={"feedback_id":"F-"+uuid.uuid4().hex[:12],"match_id":mid,"run_id":rid,"revision":revision+1,"pattern_fit":(latest or {}).get("pattern_fit","pending"),"note":(latest or {}).get("note",""),"box_notes":(latest or {}).get("box_notes",{}),"created_at":_now()}
            if latest is not None and "outcome" in latest: row["outcome"]=latest["outcome"]
            for key in editable_fields:
                if key!="expected_revision": row[key]=body[key]
            all_fb.append(row); _write(p/"feedback.json",all_fb)
        return {"feedback":row,"summary":self.get_run(sid,rid)["summary"]}
    @_matching_locked
    def set_disposition(self,sid,rid,mid,body):
        if not isinstance(body,dict) or set(body)!={"action","expected_revision"}: raise ValueError("disposition requires action and expected_revision")
        if body["action"] not in ("skip","restore","undo"): raise ValueError("action must be skip, restore, or undo")
        revision=body["expected_revision"]
        if isinstance(revision,bool) or not isinstance(revision,int) or revision<0: raise ValueError("expected_revision must be a nonnegative integer")
        folder=self._run_folder(sid,rid); matches=_read(folder/"matches.json"); match=next((x for x in matches if x.get("match_id")==mid),None)
        if match is None: raise KeyError("match not found")
        fingerprint=match.get("fingerprint")
        with self._lock:
            events=self._fingerprint_events(sid,fingerprint,mid); current=max((int(x.get("revision",0)) for x in events),default=0)
            if revision!=current: raise ValueError(f"revision_conflict: expected {current}")
            if body["action"]=="undo" and not _effective_review_events(events): raise ValueError("nothing to undo")
            row={"feedback_id":"F-"+uuid.uuid4().hex[:12],"match_id":mid,"run_id":rid,"fingerprint":fingerprint,"action":body["action"],"revision":current+1,"created_at":_now()}
            local=_read(folder/"feedback.json"); local.append(row); _write(folder/"feedback.json",local)
        result=self.get_run(sid,rid); updated=next(x for x in result["matches"] if x["match_id"]==mid)
        return {"disposition":row,"match":{k:updated.get(k) for k in ("match_id","fingerprint","queue_state","review_revision")},"summary":result["summary"]}
    @_matching_locked
    def immutable_evidence(self,sid):
        """Copy finalized rule/run/match/latest-review evidence for a new batch."""
        root=self._root(sid); rules=self.list_rules(sid)["rules"]; runs=[]
        all_manifests=self.list_runs(sid); active_runs=[{"run_id":m.get("run_id"),"status":m.get("status"),"progress":m.get("progress")} for m in all_manifests if m.get("status") in ("queued","running")]
        for m in all_manifests:
            if m.get("status") not in ("completed","partial","failed"): continue
            result=self.get_run(sid,m["run_id"]); latest={}
            for f in result["feedback"]:
                if f.get("action"): continue
                if f["match_id"] not in latest or f["revision"]>latest[f["match_id"]]["revision"]: latest[f["match_id"]]=f
            run_folder=self._run_folder(sid,m["run_id"])
            dataset_files=sorted((run_folder/"datasets").glob("*.json"))
            strategy_folder=self.store._folder_path(self.store._item(sid))
            runs.append({"manifest":result["run"],"manifest_path":str((run_folder/"manifest.json").relative_to(strategy_folder)).replace("\\","/"),"rule_path":str((run_folder/"rule.json").relative_to(strategy_folder)).replace("\\","/"),"matches_path":str((run_folder/"matches.json").relative_to(strategy_folder)).replace("\\","/"),"feedback_path":str((run_folder/"feedback.json").relative_to(strategy_folder)).replace("\\","/"),"rule":_read(run_folder/"rule.json"),"dataset_refs":[str(x.relative_to(strategy_folder)).replace("\\","/") for x in dataset_files],"dataset_metadata":[{k:v for k,v in self._read_dataset(x).items() if k!="bars"} for x in dataset_files],"matches":result["matches"],"feedback_history":result["feedback"],"latest_feedback":list(latest.values()),"summary":result["summary"]})
        return {"schema_version":"matching-evidence/v1","rules":rules,"runs":runs,"active_runs":active_runs}

    def _reviewed_evidence_source(self,sid):
        """Build the projection input without loading unrelated frozen bars.

        The reviewed projection needs full match and feedback records for every
        completed run, but only dataset JSON for reviewed matches.  Manifest
        coverage rows retain the one-based target position used by the scanner
        to write D-NNN.json, allowing exact path selection with an ID check.
        """
        root=self._root(sid); rules=self.list_rules(sid)["rules"]; all_manifests=self.list_runs(sid)
        event_index=self._review_event_index(sid)
        active_runs=[{"run_id":m.get("run_id"),"status":m.get("status"),"progress":m.get("progress")} for m in all_manifests if m.get("status") in ("queued","running")]
        runs=[]; seen_review_keys=set()
        for manifest in all_manifests:
            if manifest.get("status") not in ("completed","partial","failed"): continue
            run_id=manifest["run_id"]; run_folder=self._run_folder(sid,run_id)
            result=self.get_run(sid,run_id,event_index=event_index); latest={}
            for feedback in result["feedback"]:
                if feedback.get("action"): continue
                if feedback["match_id"] not in latest or feedback["revision"]>latest[feedback["match_id"]]["revision"]:
                    latest[feedback["match_id"]]=feedback
            selected_dataset_ids=set()
            for match in result["matches"]:
                fingerprint=match.get("fingerprint"); event_key=f"fp:{fingerprint}" if fingerprint else f"mid:{match.get('match_id')}"
                events=event_index.get(event_key) or event_index.get(f"mid:{match.get('match_id')}",[])
                state,_=self._queue_state(events)
                if not events and _is_reviewed_feedback(latest.get(match.get("match_id"))): state="reviewed"
                key=fingerprint or f"{run_id}:{match.get('match_id')}"
                if state=="reviewed" and key not in seen_review_keys:
                    seen_review_keys.add(key)
                    if match.get("dataset_id"): selected_dataset_ids.add(match["dataset_id"])
            dataset_dir=run_folder/"datasets"; dataset_files=sorted(dataset_dir.glob("*.json"))
            refs=[]; metadata=[]; found=set()
            coverage=manifest.get("coverage")
            if isinstance(coverage,list):
                for target_index,row in enumerate(coverage):
                    if not isinstance(row,dict): continue
                    dataset_id=row.get("dataset_id")
                    if dataset_id not in selected_dataset_ids: continue
                    expected=dataset_dir/f"D-{target_index+1:03d}.json"
                    if not expected.is_file(): continue
                    data=self._read_dataset(expected)
                    if data.get("dataset_id") != dataset_id:
                        raise ValueError(f"reviewed frozen dataset id mismatch for {run_id}/{expected.name}")
                    rel=str(expected.relative_to(self.store._folder_path(self.store._item(sid)))).replace("\\","/")
                    refs.append(rel); metadata.append({k:v for k,v in data.items() if k!="bars"}); found.add(dataset_id)
            else:
                # Legacy manifests without positional coverage cannot be
                # mapped safely. Read candidates to establish exact IDs.
                for dataset_path in dataset_files:
                    try: data=self._read_dataset(dataset_path)
                    except (OSError,ValueError): continue
                    dataset_id=data.get("dataset_id")
                    if dataset_id not in selected_dataset_ids: continue
                    rel=str(dataset_path.relative_to(self.store._folder_path(self.store._item(sid)))).replace("\\","/")
                    refs.append(rel); metadata.append({k:v for k,v in data.items() if k!="bars"}); found.add(dataset_id)
            missing=selected_dataset_ids-found
            if missing:
                raise ValueError("已评价命中缺少可核验冻结行情元数据，无法生成可复现递归文件："+", ".join(sorted(str(x) for x in missing)))
            stored_rule=_read(run_folder/"rule.json") if (run_folder/"rule.json").is_file() else {}
            strategy_folder=self.store._folder_path(self.store._item(sid))
            runs.append({"manifest":result["run"],"manifest_path":str((run_folder/"manifest.json").relative_to(strategy_folder)).replace("\\","/"),"rule_path":str((run_folder/"rule.json").relative_to(strategy_folder)).replace("\\","/"),"matches_path":str((run_folder/"matches.json").relative_to(strategy_folder)).replace("\\","/"),"feedback_path":str((run_folder/"feedback.json").relative_to(strategy_folder)).replace("\\","/"),"rule":stored_rule,"dataset_refs":refs,"dataset_metadata":metadata,"matches":result["matches"],"feedback_history":result["feedback"],"latest_feedback":list(latest.values()),"summary":result["summary"]})
        return {"schema_version":"matching-evidence/v1","rules":rules,"runs":runs,"active_runs":active_runs,"_event_index":event_index}

    @_matching_locked
    def reviewed_evidence(self,sid,source=None):
        """Freeze a reviewed-only projection from one full evidence snapshot."""
        source=source if source is not None else self._reviewed_evidence_source(sid)
        projected=[]; rule_keys=set(); reviewed_count=unreviewed_count=0; seen_fingerprints=set(); event_index=source.get("_event_index") or self._review_event_index(sid)
        for pack in source.get("runs",[]):
            all_matches=pack.get("matches",[]); latest_by_id={x.get("match_id"):x for x in pack.get("latest_feedback",[]) if x.get("match_id")}
            selected=[]; latest_selected={}
            for match in all_matches:
                fingerprint=match.get("fingerprint"); event_key=f"fp:{fingerprint}" if fingerprint else f"mid:{match.get('match_id')}"; events=event_index.get(event_key) or event_index.get(f"mid:{match.get('match_id')}",[]); state,_=self._queue_state(events)
                if not events and _is_reviewed_feedback(latest_by_id.get(match.get("match_id"))): state="reviewed"
                key=fingerprint or f"{pack.get('manifest',{}).get('run_id')}:{match.get('match_id')}"
                if state=="reviewed" and key not in seen_fingerprints:
                    selected.append(match); seen_fingerprints.add(key)
                    latest_review=_current_feedback(events)
                    if latest_review is None: latest_review=latest_by_id.get(match.get("match_id"))
                    if latest_review:
                        projected_feedback={**latest_review,"fingerprint":fingerprint or key,"source_run_id":latest_review.get("run_id"),"source_match_id":latest_review.get("match_id"),"run_id":pack.get("manifest",{}).get("run_id"),"match_id":match.get("match_id")}
                        latest_selected[match.get("match_id")]=projected_feedback
                else: unreviewed_count+=1
            reviewed_count+=len(selected)
            if not selected: continue
            match_ids={m.get("match_id") for m in selected}; dataset_ids={m.get("dataset_id") for m in selected if m.get("dataset_id")}
            missing_dataset_matches=[m.get("match_id") for m in selected if not m.get("dataset_id")]
            if missing_dataset_matches:
                raise ValueError("已评价命中缺少 dataset_id，无法定位冻结行情："+", ".join(str(value) for value in missing_dataset_matches))
            history=[x for x in pack.get("feedback_history",[]) if x.get("match_id") in match_ids]
            latest=list(latest_selected.values())
            metadata=[x for x in pack.get("dataset_metadata",[]) if x.get("dataset_id") in dataset_ids]
            refs=[ref for ref,meta in zip(pack.get("dataset_refs",[]),pack.get("dataset_metadata",[])) if meta.get("dataset_id") in dataset_ids]
            available_dataset_ids={meta.get("dataset_id") for meta in metadata}
            if dataset_ids-available_dataset_ids:
                missing=sorted(str(value) for value in dataset_ids-available_dataset_ids)
                raise ValueError("已评价命中缺少冻结行情元数据，无法生成可复现递归文件："+", ".join(missing))
            referenced_ids={meta.get("dataset_id") for ref,meta in zip(pack.get("dataset_refs",[]),pack.get("dataset_metadata",[])) if ref and meta.get("dataset_id") in dataset_ids}
            if dataset_ids-referenced_ids:
                missing=sorted(str(value) for value in dataset_ids-referenced_ids)
                raise ValueError("已评价命中缺少冻结行情文件引用，无法生成可复现递归文件："+", ".join(missing))
            rule=pack.get("rule",{}); rule_keys.add((rule.get("rule_id"),rule.get("version")))
            raw_manifest=pack.get("manifest",{})
            manifest={key:raw_manifest[key] for key in ("run_id","strategy_id","rule_id","rule_version","engine_version","formula_version","quality_policy_version","status","created_at","completed_at","progress","target_count","target_outcomes","diagnostics","match_limit","from_time","to_time") if key in raw_manifest}
            manifest["dataset_ids"]=sorted(dataset_ids)
            projected.append({"manifest":manifest,"manifest_path":pack.get("manifest_path"),"rule_path":pack.get("rule_path"),"rule":rule,"dataset_refs":refs,"dataset_metadata":metadata,"matches":selected,"feedback_history":history,"latest_feedback":latest,"summary":{"reviewed_count":len(selected),"source_match_count":len(all_matches),"unreviewed_count":len(all_matches)-len(selected)}})
        rules=[r for r in source.get("rules",[]) if (r.get("rule_id"),r.get("version")) in rule_keys]
        return {"schema_version":"matching-evidence-reviewed/v1","review_policy":"latest-pattern-fit-or-explicit-outcome/v1","reviewed_count":reviewed_count,"unreviewed_count":unreviewed_count,"rules":rules,"runs":projected,"active_runs":source.get("active_runs",[])}
