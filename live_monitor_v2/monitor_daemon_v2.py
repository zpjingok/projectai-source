"""Independent V2 local replay and real TqSdk polling; never places orders."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
from pathlib import Path
HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for path in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "e08_backtest"):
    if str(path) not in sys.path: sys.path.insert(0, str(path))
import argparse
import json
import math
import os
import signal
import fcntl
import time
from datetime import datetime, timezone
from live_monitor_v2.paper_ledger_v2 import PaperLedger, now
from live_monitor_v2.strategy_policy_v3 import POLICY_VERSION, MTF_POLICY
from live_monitor_v2.active_state import active_state, bind_ledger
from live_monitor_v2.frozen_resources import load_policy_resources

TF_SECONDS = {"5m":300,"10m":600,"15m":900,"30m":1800,"60m":3600,"120m":7200,"240m":14400,"1d":86400}

def load_monitor_config(path: Path | None = None) -> dict:
    cfg = json.loads(Path(path or HERE/"config_v2.json").read_text(encoding="utf-8"))
    if not cfg.get("symbols") or not cfg.get("timeframes"): raise ValueError("empty monitor scope")
    if any(tf not in TF_SECONDS for tf in cfg["timeframes"]): raise ValueError("unsupported timeframe")
    if cfg.get("mtf_policy") != MTF_POLICY: raise ValueError("monitor must use the frozen versioned MTF policy")
    if cfg.get("policy_version") != POLICY_VERSION: raise ValueError("monitor policy version mismatch")
    return cfg

def serial_df_to_completed_bars(df, timeframe: str = "5m", max_bars: int = 1800) -> list[dict]:
    """Drop active tail even during a closed market. Actual next open bounds completion."""
    import pandas as pd
    valid = df[(df["id"] >= 0) & (df["datetime"] > 0)].copy()
    if len(valid) < 2: return []
    valid = valid.sort_values("datetime").drop_duplicates("datetime", keep="last")
    out=[]
    for i in range(max(0, len(valid)-max_bars-1), len(valid)-1):
        row, nxt = valid.iloc[i], valid.iloc[i+1]
        op = int(row["datetime"])/1e9
        next_open = int(nxt["datetime"])/1e9
        close = op+TF_SECONDS[timeframe]
        dt = pd.Timestamp(int(row["datetime"]), unit="ns", tz="UTC").tz_convert("Asia/Shanghai")
        values={key:float(row[key]) for key in ("open","high","low","close")}
        if not all(math.isfinite(v) for v in values.values()): continue
        if min(values.values()) <= 0 or values['high'] < max(values.values()) or values['low'] > min(values.values()): continue
        if close > time.time(): continue
        out.append({**values,"time":int(dt.tz_localize(None).value//1_000_000_000),"source_time":dt.isoformat(),
                    "volume":float(row.get("volume",0)),"open_interest":float(row.get("close_oi",0)),
                    "is_complete":True,"gap_before":False,"bar_open_time":op,"bar_close_time":close,
                    "bar_close_method":"native_start_plus_duration_conservative","sdk_id":int(row["id"])})
    # Missing serial rows mean we cannot safely simulate uninterrupted price paths.
    for i in range(1,len(out)):
        out[i]["gap_before"] = out[i]["sdk_id"] != out[i-1]["sdk_id"]+1
    return out

def _dataset_from_serial(df, item: dict, timeframe: str, max_bars: int) -> dict:
    bars=serial_df_to_completed_bars(df,timeframe,max_bars)
    return {"bars":bars,"contract_id":item["contract_id"],"symbol":item["symbol"],"name":item["name"],"timeframe":timeframe,
            "dataset_id":f"tq-live-v2:{item['symbol']}:{timeframe}","source":"Tianqin"}

def process_frames(config: dict, ledger: PaperLedger, frames: dict, *, lookback_bars: int | None = None, mode: str) -> dict:
    from live_monitor_v2.dual_signal_detector import signals_from_frame,prepare_snapshot_ma,build_snapshot_dataset
    slots=[]
    new_counts={"tier1_action":0,"tier2_watch":0}
    initial_cursors=ledger.load_positions().get("slot_cursors",{})
    for item in config["symbols"]:
        sym=item["symbol"]
        for tf in config["timeframes"]:
            frame=frames.get((sym,tf))
            if not isinstance(frame,dict) or "dataset" not in frame:
                slots.append({"symbol":sym,"timeframe":tf,"status":"unavailable","error_type":str(frame or "missing")})
                continue
            bars=frame["dataset"].get("bars",[])
            if not bars:
                slots.append({"symbol":sym,"timeframe":tf,"status":"no_completed_bars"});continue
            htf=config.get("htf_mapping",{}).get(tf)
            prior_cursor=initial_cursors.get(f"{sym}|{tf}")
            if mode.startswith("live_") and prior_cursor is not None and prior_cursor>=int(bars[-1]["time"]):
                slots.append({"symbol":sym,"name":item["name"],"timeframe":tf,"status":"ok","completed_bars":len(bars),
                              "last_completed_bar":bars[-1].get("source_time"),"last_close_time":bars[-1].get("bar_close_time"),"last_close":bars[-1]["close"],"closed_bar_unchanged":True})
                continue
            effective_lookback=lookback_bars
            if mode.startswith("live_") and prior_cursor is not None:effective_lookback=None
            if mode.startswith("live_") and prior_cursor is None and config.get("live_start_utc") is not None:effective_lookback=None
            candidates=signals_from_frame(frame,frames.get((sym,htf)) if htf else None,item=item,timeframe=tf,lookback_bars=effective_lookback)
            if mode.startswith("live_") and config.get("live_start_utc") is not None:
                candidates=[x for x in candidates if x["signal_close_time"]>float(config["live_start_utc"])]
            if mode.startswith("live_") and prior_cursor is not None:
                candidates=[x for x in candidates if x["signal_time"]>prior_cursor]
                if int(bars[0]["time"])>prior_cursor:
                    # A finite SDK window cannot prove an uninterrupted missing path.
                    frame["dataset"]["bars"][0]={**bars[0],"gap_before":True}
                    bars=frame["dataset"]["bars"]
                    frame["prep"]={**frame["prep"],"resets":[True]+frame["prep"]["resets"][1:]}
            by_time={}
            for sig in candidates: by_time.setdefault(sig["signal_time"],[]).append(sig)
            for group in by_time.values():
                if len({x["direction"] for x in group if x["tier"]=="tier1_action"})>1:
                    for sig in group:
                        sig["tier"]="tier2_watch"
                        sig["veto_reasons"].append("simultaneous_direction_conflict")
            ma_cache=prepare_snapshot_ma(bars)
            with ledger.batch():
                known={x["signal_id"] for x in ledger.load_signals()}
                for i,bar in enumerate(bars):
                    if bar["time"] not in by_time: continue
                    ledger.update_open_positions_for_slot(sym,tf,bars[:i+1],prepared=frame["prep"])
                    for sig in by_time[bar["time"]]:
                        snapshot=build_snapshot_dataset(bars[:i+1],symbol=sym,contract_id=item["contract_id"],name=item["name"],timeframe=tf,signal_id=sig["signal_id"],ma_cache=ma_cache)
                        ledger.register_signal_and_snapshot(sig,bars[:i+1],snapshot=snapshot)
                        if sig["signal_id"] not in known:
                            new_counts[sig["tier"]]+=1;known.add(sig["signal_id"])
                ledger.update_open_positions_for_slot(sym,tf,bars,prepared=frame["prep"])
            slots.append({"symbol":sym,"name":item["name"],"timeframe":tf,"status":"ok","completed_bars":len(bars),
                          "last_completed_bar":bars[-1].get("source_time"),"last_close_time":bars[-1].get("bar_close_time"),"last_close":bars[-1]["close"]})
    heartbeat={"schema":"dual-live-heartbeat/v2","mode":mode,"updated_at":now(),"slots_count":len(slots),"slots":slots,"new_signals":new_counts,
               "status":"in_progress" if mode.endswith("in_progress") else "ok" if all(x["status"]=="ok" for x in slots) else "partial","expected_slots_count":config.get("expected_slots_count",len(slots)),"mtf_policy":MTF_POLICY,"policy_version":POLICY_VERSION,"live_start_utc":config.get("live_start_utc"),"resource_identity":config.get("resource_identity"),"execution":"paper_next_executable_open"}
    ledger.write_heartbeat_and_dashboard(heartbeat)
    return heartbeat

def run_local_replay(config: dict, ledger: PaperLedger, *, lookback_bars: int = 400, resources: dict | None = None) -> dict:
    from e08_backtest.dual_engine import load_dataset
    from live_monitor_v2.strategy_policy_v3 import detect_frame
    resources=resources or load_policy_resources(PROJECT_ROOT,config)
    config={**config,"resource_identity":resources.get("resource_identity")}
    slots=[];counts={"tier1_action":0,"tier2_watch":0}
    ledger.write_heartbeat_and_dashboard({"schema":"dual-live-heartbeat/v2","updated_at":now(),"mode":"replay_local_in_progress","status":"in_progress","expected_slots_count":len(config["symbols"])*len(config["timeframes"]),"completed_slots_count":0,"slots_count":0,"slots":[]})
    for item in config["symbols"]:
        frames={}
        for tf in sorted(set(config["timeframes"])|set(config.get("htf_mapping",{}).values()),key=lambda x:TF_SECONDS[x]):
            try:
                ds=load_dataset(PROJECT_ROOT,item["symbol"],tf,contract_id=item["contract_id"])
                ds["model_provenance"]={**{k:resources[k] for k in ("model_path","model_sha256")},**resources.get("resource_identity",{})}
                frames[(item["symbol"],tf)]=detect_frame(ds,resources,include_watch=True)
            except Exception as exc:
                frames[(item["symbol"],tf)]=type(exc).__name__
            print(f"[V2 replay] {item['symbol']} {tf}",flush=True)
        heartbeat=process_frames({**config,"symbols":[item],"expected_slots_count":len(config["symbols"])*len(config["timeframes"])},ledger,frames,lookback_bars=lookback_bars,mode="replay_local_in_progress")
        slots.extend(heartbeat["slots"])
        heartbeat.update(status="in_progress",expected_slots_count=len(config["symbols"])*len(config["timeframes"]),completed_slots_count=len(slots))
        ledger.write_heartbeat_and_dashboard(heartbeat)
        for k in counts:counts[k]+=heartbeat["new_signals"][k]
        # Bound memory to one symbol; read-only adapter cache has a separate budget.
        frames.clear()
        import data_adapter
        data_adapter.clear_caches()
    heartbeat.update(mode="replay_local",slots=slots,slots_count=len(slots),new_signals=counts,status="ok" if all(x["status"]=="ok" for x in slots) else "partial")
    ledger.write_heartbeat_and_dashboard(heartbeat)
    return heartbeat

def seconds_until_next_5m_boundary(align_offset_sec: int = 5, current: float | None = None) -> float:
    stamp=time.time() if current is None else current
    return max(1.,(int(stamp//300)+1)*300+align_offset_sec-stamp)

def run_live_tq_monitor(config: dict, ledger: PaperLedger, *, once: bool = False, init_timeout: float = 60) -> dict:
    from tqsdk import TqApi, TqAuth, TqSim
    from live_monitor_v2.strategy_policy_v3 import detect_frame
    sys.path.insert(0,str(PROJECT_ROOT/"data-collection-route"/"tianqin"))
    from credentials import resolve_credentials
    # Reuse the existing complete environment first, then the explicitly
    # authorized local collector-route file; never copy or log either value.
    if os.environ.get("TQ_AUTH_USERNAME", "").strip() and os.environ.get("TQ_AUTH_PASSWORD", ""):
        user,password=resolve_credentials()
    else:
        credential_path=Path(os.environ.get("TQ_CREDENTIALS_FILE") or PROJECT_ROOT/"data-collection-route"/"新建文本文档.txt")
        user,password=resolve_credentials(credentials_file=credential_path)
    resources=load_policy_resources(PROJECT_ROOT,config)
    config={**config,"resource_identity":resources["resource_identity"]}
    api=None
    try:
        api=TqApi(TqSim(),auth=TqAuth(user,password),disable_print=True,debug=False)
        password=None;user=None
        serials={};failures={}; seen={}
        all_tfs=set(config["timeframes"])|set(config.get("htf_mapping",{}).values())
        for item in config["symbols"]:
            for tf in sorted(all_tfs,key=lambda x:TF_SECONDS[x]):
                key=(item["symbol"],tf)
                try: serials[key]=api.get_kline_serial(item["symbol"],TF_SECONDS[tf],data_length=int(config.get("kline_length",1800))+1)
                except Exception as exc: failures[key]=type(exc).__name__
        deadline=time.time()+init_timeout
        while not all(api.is_serial_ready(sr) for sr in serials.values()):
            if not api.wait_update(deadline=deadline): break
        cycle=0
        while True:
            cycle+=1
            poll_started=time.time()
            frames={**failures}
            for item in config["symbols"]:
                for tf in sorted(all_tfs,key=lambda x:TF_SECONDS[x]):
                    key=(item["symbol"],tf)
                    if key not in serials:continue
                    if not api.is_serial_ready(serials[key]): frames[key]="serial_not_ready";continue
                    try:
                        ds=_dataset_from_serial(serials[key],item,tf,int(config.get("kline_length",1800)))
                        ds["model_provenance"]={**{k:resources[k] for k in ("model_path","model_sha256")},**resources["resource_identity"]}
                        latest=ds["bars"][-1]["time"] if ds["bars"] else None
                        cached=seen.get(key)
                        if cached is not None and cached[0]==latest:frames[key]=cached[1]
                        else:
                            frames[key]=detect_frame(ds,resources,include_watch=True)
                            seen[key]=(latest,frames[key])
                    except Exception as exc:frames[key]=type(exc).__name__
            heartbeat=process_frames(config,ledger,frames,lookback_bars=1,mode="live_tianqin_once" if once else "live_tianqin_5m_daemon")
            wake=time.time()+seconds_until_next_5m_boundary(int(config.get("poll_align_seconds",5)))
            heartbeat.update(cycle=cycle,poll_started_at=datetime.fromtimestamp(poll_started,timezone.utc).isoformat(timespec="seconds"),poll_elapsed_seconds=round(time.time()-poll_started,3),next_poll_due_utc=datetime.fromtimestamp(wake,timezone.utc).isoformat(timespec="seconds"))
            ledger.write_heartbeat_and_dashboard(heartbeat)
            print(json.dumps({"mode":heartbeat["mode"],"status":heartbeat["status"],"slots":heartbeat["slots_count"],"new_signals":heartbeat["new_signals"]}),flush=True)
            if once:return heartbeat
            while time.time()<wake:api.wait_update(deadline=min(wake,time.time()+1))
    except Exception as exc:
        heartbeat={"schema":"dual-live-heartbeat/v2","mode":"live_tianqin_once" if once else "live_tianqin_5m_daemon","status":"error","error_type":type(exc).__name__,"updated_at":now(),"policy_version":POLICY_VERSION}
        ledger.write_heartbeat_and_dashboard(heartbeat)
        raise RuntimeError(f"Tianqin poll failed ({type(exc).__name__}); no credential content logged") from None
    finally:
        if api is not None:api.close()

def run_local_live_monitor(config: dict, ledger: PaperLedger, *, once: bool = False, poll_interval_sec: float = 5.0) -> dict:
    from e08_backtest.dual_engine import load_dataset
    from live_monitor_v2.strategy_policy_v3 import detect_frame
    resources=load_policy_resources(PROJECT_ROOT,config)
    config={**config,"resource_identity":resources["resource_identity"]}
    seen={}
    all_tfs=set(config["timeframes"])|set(config.get("htf_mapping",{}).values())
    cycle=0
    try:
        while True:
            cycle+=1
            poll_started=time.time()
            frames={}
            for item in config["symbols"]:
                for tf in sorted(all_tfs,key=lambda x:TF_SECONDS[x]):
                    key=(item["symbol"],tf)
                    try:
                        ds=load_dataset(PROJECT_ROOT,item["symbol"],tf,contract_id=item["contract_id"])
                        ds["model_provenance"]={**{k:resources[k] for k in ("model_path","model_sha256")},**resources["resource_identity"]}
                        completed_bars=[b for b in ds.get("bars",[]) if b.get("is_complete") is not False]
                        latest_time=completed_bars[-1]["time"] if completed_bars else None
                        cached=seen.get(key)
                        if cached is not None and cached[0]==latest_time:
                            frames[key]=cached[1]
                        else:
                            frames[key]=detect_frame(ds,resources,include_watch=True)
                            seen[key]=(latest_time,frames[key])
                    except Exception as exc:
                        frames[key]=type(exc).__name__
            heartbeat=process_frames(config,ledger,frames,lookback_bars=1,mode="local_live_once" if once else "local_live_5m_daemon")
            wake=time.time()+min(poll_interval_sec,seconds_until_next_5m_boundary(int(config.get("poll_align_seconds",5))))
            heartbeat.update(
                cycle=cycle,
                poll_started_at=datetime.fromtimestamp(poll_started,timezone.utc).isoformat(timespec="seconds"),
                poll_elapsed_seconds=round(time.time()-poll_started,3),
                next_poll_due_utc=datetime.fromtimestamp(wake,timezone.utc).isoformat(timespec="seconds")
            )
            ledger.write_heartbeat_and_dashboard(heartbeat)
            print(json.dumps({"mode":heartbeat["mode"],"status":heartbeat["status"],"slots":heartbeat["slots_count"],"new_signals":heartbeat["new_signals"]}),flush=True)
            if once:
                return heartbeat
            while time.time()<wake:
                time.sleep(min(1.0,max(0.1,wake-time.time())))
    except Exception as exc:
        heartbeat={"schema":"dual-live-heartbeat/v2","mode":"local_live_once" if once else "local_live_5m_daemon","status":"error","error_type":type(exc).__name__,"updated_at":now(),"policy_version":POLICY_VERSION}
        ledger.write_heartbeat_and_dashboard(heartbeat)
        raise RuntimeError(f"Local live monitor failed ({type(exc).__name__})") from exc

def main(argv=None):
    parser=argparse.ArgumentParser(description="Independent research-only dual-engine monitor V2")
    parser.add_argument("--config",type=Path,default=HERE/"config_v2.json")
    parser.add_argument("--state-dir",type=Path)
    parser.add_argument("--replay-local",action="store_true")
    parser.add_argument("--lookback-bars",type=int,default=400)
    parser.add_argument("--once",action="store_true")
    parser.add_argument("--init-timeout",type=float,default=60)
    parser.add_argument("--source",choices=["local","tq"],default="local",help="数据源: local (默认读本地采集数据) 或 tq (直连天勤)")
    args=parser.parse_args(argv)
    selected,selection=active_state()
    state_dir=(args.state_dir or selected).resolve()
    if state_dir==(HERE/"state").resolve():
        raise RuntimeError("legacy V2 state is preserved; choose an isolated version ledger")
    if state_dir==selected:
        if selection.get("policy_version")!=POLICY_VERSION:raise RuntimeError("active strategy policy mismatch")
        if args.replay_local:raise RuntimeError("historical replay requires an isolated state directory")
        if not isinstance(selection.get("live_start_utc"),(int,float)) or not math.isfinite(selection["live_start_utc"]):
            raise RuntimeError("active live ledger requires an explicit finite cutover time")
        from live_monitor_v2.manage_live_monitor_v2 import read,alive,WORKER_FILE
        worker=read(WORKER_FILE)
        if worker.get("pid")!=os.getpid() and alive(worker,"worker"):
            raise RuntimeError("V2正式状态已有实时写入进程；请先用管理器安全停止，或使用隔离state")
    cfg=load_monitor_config(args.config)
    resource_identity=load_policy_resources(PROJECT_ROOT,cfg)["resource_identity"]
    state_dir.mkdir(parents=True,exist_ok=True)
    writer_lock=(state_dir/".monitor-writer.lock").open("a+")
    try:fcntl.flock(writer_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        writer_lock.close()
        raise RuntimeError("V2状态已有写入进程；请勿同时运行回放、单轮采集与实时轮询") from None
    ledger=PaperLedger(state_dir)
    bind_ledger(state_dir,POLICY_VERSION,resource_identity)
    if state_dir==selected:
        cfg={**cfg,"live_start_utc":selection.get("live_start_utc")}
    def stop_requested(signum, frame):raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM,stop_requested)
    if args.replay_local: hb=run_local_replay(cfg,ledger,lookback_bars=args.lookback_bars)
    elif args.source=="local":
        try:hb=run_local_live_monitor(cfg,ledger,once=args.once)
        except KeyboardInterrupt:
            from live_monitor_v2.paper_ledger_v2 import read_json
            hb=read_json(ledger.heartbeat_path,{})
            hb.update(status="stopped",mode="local_live_stopped",updated_at=now())
            ledger.write_heartbeat_and_dashboard(hb)
            return
    else:
        try:hb=run_live_tq_monitor(cfg,ledger,once=args.once,init_timeout=args.init_timeout)
        except KeyboardInterrupt:
            from live_monitor_v2.paper_ledger_v2 import read_json
            hb=read_json(ledger.heartbeat_path,{})
            hb.update(status="stopped",mode="live_tianqin_stopped",updated_at=now())
            ledger.write_heartbeat_and_dashboard(hb)
            return
    print(json.dumps({k:v for k,v in hb.items() if k!="slots"},ensure_ascii=False))

if __name__=="__main__":main()
