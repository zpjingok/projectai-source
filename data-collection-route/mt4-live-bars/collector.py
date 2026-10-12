"""Validate and persist completed bars exported by ProjectAI_ClosedBars.mq4."""
from __future__ import annotations
import argparse, csv, hashlib, io, json, math, os, sqlite3, time
from datetime import datetime, timezone
from pathlib import Path
from canonical import ensure_schema

SCHEMA=("schema_version","source","run_id","symbol","timeframe","period_seconds",
 "bar_time_server_epoch","bar_time_server_text","open","high","low","close","tick_volume",
 "captured_server_epoch","captured_server_text","captured_local_epoch","captured_local_text","is_closed")
# MN1 is calendar-based, so its duration is intentionally represented as zero
# in the EA export rather than an incorrect fixed number of seconds.
PERIODS={"M1":60,"M5":300,"M15":900,"M30":1800,"H1":3600,"H4":14400,
         "D1":86400,"W1":604800,"MN1":0}
def now(): return datetime.now(timezone.utc).isoformat()
def default_source(): return Path(os.environ["APPDATA"])/"MetaQuotes/Terminal/Common/Files/ProjectAI_MT4/closed_bars.csv"
def project_root(): return Path(__file__).resolve().parents[2]
def excluded_symbols():
    path=project_root()/"market-data/catalog/excluded_symbols.json"
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or not isinstance(data.get("symbols"),list):
        raise ValueError("excluded-symbol policy has an invalid shape")
    result=set()
    for item in data["symbols"]:
        if not isinstance(item,dict) or not isinstance(item.get("symbol"),str) or item.get("status") not in {"excluded","allowed"}:
            raise ValueError("excluded-symbol policy contains an invalid entry")
        if item["status"]=="excluded": result.add(item["symbol"].strip().upper())
    return result
def default_output_root(): return project_root()/"market-data/curated/mt4/live-bars"
def default_raw_root(): return project_root()/"market-data/raw/mt4/live-bars"
def recovery_due(last_attempt, current_time, interval):
    return last_attempt is None or current_time-last_attempt>=max(1.0,interval)

def validate(row):
    if tuple(row)!=SCHEMA: raise ValueError("unexpected columns")
    if row["schema_version"]!="1" or row["source"]!="mt4_ea": raise ValueError("unsupported schema/source")
    symbol=row["symbol"].strip(); tf=row["timeframe"].strip()
    if not symbol or tf not in PERIODS: raise ValueError("invalid symbol/timeframe")
    seconds=int(row["period_seconds"])
    if seconds!=PERIODS[tf] or row["is_closed"]!="1": raise ValueError("period mismatch or unfinished bar")
    bar=int(row["bar_time_server_epoch"]); captured=int(row["captured_server_epoch"]); local=int(row["captured_local_epoch"])
    # MN1 has variable length. Its closure is guaranteed by EA shift=1, while
    # fixed periods can also be checked arithmetically against capture time.
    if min(bar,captured,local)<=0 or (seconds>0 and bar+seconds>captured+5): raise ValueError("bar was not closed when captured")
    prices={k:float(row[k]) for k in ("open","high","low","close")}
    if not all(math.isfinite(v) and v>0 for v in prices.values()): raise ValueError("invalid prices")
    if prices["high"]<max(prices.values()) or prices["low"]>min(prices.values()): raise ValueError("invalid OHLC bounds")
    volume=int(row["tick_volume"])
    if volume<0: raise ValueError("negative tick volume")
    return dict(source="mt4_ea",source_run_id=row["run_id"],symbol=symbol,timeframe=tf,
      period_seconds=seconds,bar_time_server_epoch=bar,bar_time_server_text=row["bar_time_server_text"],
      **prices,tick_volume=volume,captured_server_epoch=captured,
      captured_server_text=row["captured_server_text"],captured_local_epoch=local,
      captured_local_text=row["captured_local_text"],received_at_utc=now(),is_closed=True)

class Collector:
    def __init__(self,source,output,raw_root=None):
        self.source,self.output=source,output; self.raw_root=raw_root or output/"raw"
        self.run_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        self.run=self.raw_root/"runs"/self.run_id
        self.run.mkdir(parents=True); output.mkdir(parents=True,exist_ok=True)
        (self.raw_root/"current").mkdir(parents=True,exist_ok=True)
        self.raw=self.run/"bars.jsonl"; self.summary_path=self.run/"summary.json"
        self.mirror_path=self.raw_root/"current"/"closed_bars.csv"
        self.db=sqlite3.connect(output/"closed_bars.sqlite3"); self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS completed_bars(id INTEGER PRIMARY KEY,source TEXT,
          source_run_id TEXT,symbol TEXT,timeframe TEXT,period_seconds INTEGER,bar_time_server_epoch INTEGER,
          bar_time_server_text TEXT,open REAL,high REAL,low REAL,close REAL,tick_volume INTEGER,
          captured_server_epoch INTEGER,captured_server_text TEXT,captured_local_epoch INTEGER,
          captured_local_text TEXT,received_at_utc TEXT,is_closed INTEGER,
          UNIQUE(source,symbol,timeframe,bar_time_server_epoch))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS collector_scan_state(
          source_key TEXT PRIMARY KEY, offset INTEGER NOT NULL, line_number INTEGER NOT NULL,
          file_identity TEXT NOT NULL, header_fingerprint TEXT NOT NULL, boundary_fingerprint TEXT NOT NULL,
          prefix_fingerprint TEXT NOT NULL DEFAULT '',
          scanned_rows INTEGER NOT NULL, inserted_rows INTEGER NOT NULL, duplicate_rows INTEGER NOT NULL,
          invalid_rows INTEGER NOT NULL, excluded_rows INTEGER NOT NULL, source_resets INTEGER NOT NULL)""")
        state_columns={r[1] for r in self.db.execute("PRAGMA table_info(collector_scan_state)")}
        if "prefix_fingerprint" not in state_columns:
            self.db.execute("ALTER TABLE collector_scan_state ADD COLUMN prefix_fingerprint TEXT NOT NULL DEFAULT ''")
        self.db.execute("""CREATE TABLE IF NOT EXISTS collector_audit_outbox(
          id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, payload TEXT NOT NULL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS collector_quarantine(
          source_key TEXT NOT NULL, file_identity TEXT NOT NULL, line_number INTEGER NOT NULL,
          row_fingerprint TEXT NOT NULL, payload TEXT NOT NULL,
          PRIMARY KEY(source_key,file_identity,line_number,row_fingerprint))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS mt4_ea_canonical_conflicts(
          id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
          bar_time_server_epoch INTEGER NOT NULL, existing_source TEXT NOT NULL,
          existing_source_run_id TEXT, existing_ohlcv_json TEXT NOT NULL,
          incoming_source TEXT NOT NULL, incoming_source_run_id TEXT,
          incoming_ohlcv_json TEXT NOT NULL, existing_fingerprint TEXT NOT NULL,
          incoming_fingerprint TEXT NOT NULL, detected_at_utc TEXT NOT NULL,
          UNIQUE(symbol,timeframe,bar_time_server_epoch,existing_fingerprint,incoming_fingerprint))""")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_ea_conflicts_bar ON mt4_ea_canonical_conflicts(symbol,timeframe,bar_time_server_epoch)")
        self.db.execute("""CREATE TABLE IF NOT EXISTS collector_audit_export_state(
          run_id TEXT PRIMARY KEY, exported_count INTEGER NOT NULL)""")
        ensure_schema(self.db); self.db.commit()
        self.source_key=str(source.resolve())
        self._state=self._load_state()
        self.summary=dict(run_id=self.run_id,source_file=str(source.resolve()),raw_mirror_file=str(self.mirror_path.resolve()),
          curated_db=str((output/"closed_bars.sqlite3").resolve()),started_at_utc=now(),status="starting",
          scanned_rows=self._state["scanned_rows"],inserted_rows=self._state["inserted_rows"],duplicate_rows=self._state["duplicate_rows"],invalid_rows=self._state["invalid_rows"],
          excluded_rows=self._state["excluded_rows"],source_resets=self._state["source_resets"],last_error=None,timeframes=list(PERIODS))
        try: self._lock_handle=self._acquire_lock()
        except Exception:
            self.db.close(); raise
    def _load_state(self):
        row=self.db.execute("SELECT offset,line_number,file_identity,header_fingerprint,boundary_fingerprint,prefix_fingerprint,scanned_rows,inserted_rows,duplicate_rows,invalid_rows,excluded_rows,source_resets FROM collector_scan_state WHERE source_key=?",(str(self.source.resolve()),)).fetchone()
        keys=("offset","line_number","file_identity","header_fingerprint","boundary_fingerprint","prefix_fingerprint","scanned_rows","inserted_rows","duplicate_rows","invalid_rows","excluded_rows","source_resets")
        return dict(zip(keys,row)) if row else dict(offset=0,line_number=0,file_identity="",header_fingerprint="",boundary_fingerprint="",prefix_fingerprint="",scanned_rows=0,inserted_rows=0,duplicate_rows=0,invalid_rows=0,excluded_rows=0,source_resets=0)
    def _acquire_lock(self):
        lock_path=self.output/"collector.lock"; handle=lock_path.open("a+b")
        try:
            if os.name=="nt":
                import msvcrt
                handle.seek(0); handle.write(b"0"); handle.flush(); handle.seek(0)
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except (OSError,BlockingIOError):
            handle.close(); raise RuntimeError(f"collector already active for {self.output}")
        return handle
    @staticmethod
    def _fingerprint(data): return hashlib.sha256(data).hexdigest()
    @staticmethod
    def _identity(stat): return f"{stat.st_dev}:{stat.st_ino}"
    def _sync_audit(self):
        run_ids=[r[0] for r in self.db.execute("SELECT DISTINCT run_id FROM collector_audit_outbox ORDER BY run_id")]
        if self.run_id not in run_ids: run_ids.append(self.run_id)
        for run_id in run_ids:
            path=self.raw_root/"runs"/run_id/"bars.jsonl"
            count=self.db.execute("SELECT COUNT(*) FROM collector_audit_outbox WHERE run_id=?",(run_id,)).fetchone()[0]
            exported=self.db.execute("SELECT exported_count FROM collector_audit_export_state WHERE run_id=?",(run_id,)).fetchone()
            if exported and exported[0]==count and (path.is_file() or count==0): continue
            path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix(".jsonl.tmp")
            rows=self.db.execute("SELECT payload FROM collector_audit_outbox WHERE run_id=? ORDER BY id",(run_id,)).fetchall()
            with tmp.open("w",encoding="utf-8",newline="\n") as f:
                for (payload,) in rows: f.write(payload+"\n")
                f.flush(); os.fsync(f.fileno())
            tmp.replace(path)
            self.db.execute("INSERT INTO collector_audit_export_state(run_id,exported_count) VALUES(?,?) ON CONFLICT(run_id) DO UPDATE SET exported_count=excluded.exported_count",(run_id,count)); self.db.commit()
        quarantine=self.db.execute("SELECT COUNT(*) FROM collector_quarantine").fetchone()[0]
        qpath=self.raw_root/"runs"/self.run_id/"quarantine.jsonl"
        qstate=self.db.execute("SELECT exported_count FROM collector_audit_export_state WHERE run_id=?",(self.run_id+":quarantine",)).fetchone()
        if quarantine and (not qstate or qstate[0]!=quarantine or not qpath.is_file()):
            qpath.parent.mkdir(parents=True,exist_ok=True); tmp=qpath.with_suffix(".jsonl.tmp")
            with tmp.open("w",encoding="utf-8",newline="\n") as f:
                for (payload,) in self.db.execute("SELECT payload FROM collector_quarantine ORDER BY source_key,file_identity,line_number,row_fingerprint"):
                    f.write(payload+"\n")
                f.flush(); os.fsync(f.fileno())
            tmp.replace(qpath)
            self.db.execute("INSERT INTO collector_audit_export_state(run_id,exported_count) VALUES(?,?) ON CONFLICT(run_id) DO UPDATE SET exported_count=excluded.exported_count",(self.run_id+":quarantine",quarantine)); self.db.commit()
    def _record_ea_conflict(self,rec,canonical_row):
        if canonical_row is None or rec["source"]!="mt4_ea": return
        existing=dict(source=canonical_row[0],source_run_id=canonical_row[1],open=canonical_row[2],high=canonical_row[3],low=canonical_row[4],close=canonical_row[5],tick_volume=canonical_row[6])
        incoming={k:rec[k] for k in ("source","source_run_id","open","high","low","close","tick_volume")}
        fields=("open","high","low","close","tick_volume")
        if all(existing[k]==incoming[k] for k in fields): return
        existing_json=json.dumps(existing,ensure_ascii=False,separators=(",",":"))
        incoming_json=json.dumps(incoming,ensure_ascii=False,separators=(",",":"))
        existing_fp=self._fingerprint(json.dumps([existing[k] for k in fields],separators=(",",":")).encode("utf-8"))
        incoming_fp=self._fingerprint(json.dumps([incoming[k] for k in fields],separators=(",",":")).encode("utf-8"))
        self.db.execute("""INSERT OR IGNORE INTO mt4_ea_canonical_conflicts(
          symbol,timeframe,bar_time_server_epoch,existing_source,existing_source_run_id,existing_ohlcv_json,
          incoming_source,incoming_source_run_id,incoming_ohlcv_json,existing_fingerprint,incoming_fingerprint,detected_at_utc)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
          (rec["symbol"],rec["timeframe"],rec["bar_time_server_epoch"],existing["source"],existing["source_run_id"],existing_json,
           incoming["source"],incoming["source_run_id"],incoming_json,existing_fp,incoming_fp,now()))
    def save_summary(self):
        self.summary["updated_at_utc"]=now(); tmp=self.summary_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.summary,ensure_ascii=False,indent=2),encoding="utf-8"); tmp.replace(self.summary_path)
    def scan(self):
        if not self.source.is_file():
            self.summary.update(status="waiting_for_ea_output",last_error=f"source not found: {self.source}"); self.save_summary(); return
        # Read one stable-enough byte snapshot and publish that exact snapshot
        # atomically. A torn final CSV record remains behind the committed cursor.
        data=self.source.read_bytes(); stat=self.source.stat()
        mirror_tmp=self.mirror_path.with_suffix(".csv.tmp"); mirror_tmp.write_bytes(data); mirror_tmp.replace(self.mirror_path)
        state=dict(self._state); identity=self._identity(stat)
        complete_header=data.splitlines(keepends=True)[0] if data else b""
        header_fp=self._fingerprint(complete_header)
        boundary=self._fingerprint(data[max(0,state["offset"]-256):state["offset"]])
        prefix=self._fingerprint(data[:state["offset"]])
        reset=bool(state["offset"] and (len(data)<state["offset"] or identity!=state["file_identity"] or header_fp!=state["header_fingerprint"] or boundary!=state["boundary_fingerprint"] or prefix!=state["prefix_fingerprint"]))
        if reset:
            state["offset"]=0; state["line_number"]=0; state["source_resets"]+=1
        chunk=data[state["offset"]:]
        # A missing, unreadable, or malformed policy blocks ingestion. Continuing
        # with an empty exclusion set could admit a prohibited symbol.
        excluded_set=excluded_symbols()
        complete_end=chunk.rfind(b"\n")+1
        if not complete_end:
            self._sync_audit(); self.summary.update(status="source_read_no_new_bars",last_error=None); self.save_summary(); return

        # Do not advance beyond a line that is still being written.  It will be
        # read on the next poll after the EA terminates it with a newline.
        text=chunk[:complete_end].decode("utf-8-sig")
        scanned=inserted=duplicates=invalid=excluded=0; last_error=None
        added=[]; base_line=state["line_number"]
        reader=csv.reader(io.StringIO(text))
        physical_lines=chunk[:complete_end].splitlines()
        try:
            self.db.execute("BEGIN IMMEDIATE")
            for fields in reader:
                line=base_line+reader.line_num
                if state["offset"]==0 and reader.line_num==1:
                    if tuple(fields)!=SCHEMA: raise ValueError("unexpected CSV header")
                    continue
                scanned+=1
                try:
                    if len(fields)!=len(SCHEMA): raise ValueError("unexpected columns")
                    row=dict(zip(SCHEMA,fields))
                    if row["symbol"].strip().upper() in excluded_set:
                        excluded+=1; continue
                    rec=validate(row); cols=tuple(rec); vals=tuple(int(v) if isinstance(v,bool) else v for v in rec.values())
                    canonical_row=self.db.execute("""SELECT origin_source,origin_run_id,open,high,low,close,tick_volume
                      FROM canonical_bars WHERE symbol=? AND timeframe=? AND bar_time_server_epoch=?""",
                      (rec["symbol"],rec["timeframe"],rec["bar_time_server_epoch"])).fetchone()
                    self._record_ea_conflict(rec,canonical_row)
                    cur=self.db.execute(f"INSERT OR IGNORE INTO completed_bars({','.join(cols)}) VALUES({','.join('?'*len(cols))})",vals)
                    if cur.rowcount==1:
                        rec["source_line"]=line; added.append(rec); inserted+=1
                        payload=json.dumps(rec,ensure_ascii=False,separators=(",",":"))
                        self.db.execute("INSERT INTO collector_audit_outbox(run_id,payload) VALUES(?,?)",(self.run_id,payload))
                    else: duplicates+=1
                except (ValueError,TypeError,OverflowError) as exc:
                    raw_bytes=physical_lines[reader.line_num-1] if reader.line_num-1<len(physical_lines) else b""
                    raw_line=raw_bytes.decode("utf-8",errors="replace")
                    fingerprint=self._fingerprint(raw_bytes)
                    payload=json.dumps(dict(source=str(self.source),source_identity=identity,line=line,raw_line=raw_line,error=str(exc)),ensure_ascii=False,separators=(",",":"))
                    cur=self.db.execute("INSERT OR IGNORE INTO collector_quarantine(source_key,file_identity,line_number,row_fingerprint,payload) VALUES(?,?,?,?,?)",(self.source_key,identity,line,fingerprint,payload))
                    if cur.rowcount: invalid+=1
                    last_error=f"line {line}: {exc}"
            state.update(offset=state["offset"]+complete_end,line_number=base_line+reader.line_num,file_identity=identity,header_fingerprint=header_fp,
                         boundary_fingerprint=self._fingerprint(data[max(0,state["offset"]+complete_end-256):state["offset"]+complete_end]),
                         prefix_fingerprint=self._fingerprint(data[:state["offset"]+complete_end]),
                         scanned_rows=state["scanned_rows"]+scanned,inserted_rows=state["inserted_rows"]+inserted,
                         duplicate_rows=state["duplicate_rows"]+duplicates,invalid_rows=state["invalid_rows"]+invalid,
                         excluded_rows=state["excluded_rows"]+excluded)
            self.db.execute("""INSERT INTO collector_scan_state(source_key,offset,line_number,file_identity,header_fingerprint,boundary_fingerprint,prefix_fingerprint,scanned_rows,inserted_rows,duplicate_rows,invalid_rows,excluded_rows,source_resets) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(source_key) DO UPDATE SET offset=excluded.offset,line_number=excluded.line_number,
              file_identity=excluded.file_identity,header_fingerprint=excluded.header_fingerprint,
              boundary_fingerprint=excluded.boundary_fingerprint,prefix_fingerprint=excluded.prefix_fingerprint,scanned_rows=excluded.scanned_rows,
              inserted_rows=excluded.inserted_rows,duplicate_rows=excluded.duplicate_rows,invalid_rows=excluded.invalid_rows,
              excluded_rows=excluded.excluded_rows,source_resets=excluded.source_resets""",
              (self.source_key,state["offset"],state["line_number"],state["file_identity"],state["header_fingerprint"],state["boundary_fingerprint"],state["prefix_fingerprint"],state["scanned_rows"],state["inserted_rows"],state["duplicate_rows"],state["invalid_rows"],state["excluded_rows"],state["source_resets"]))
            self.db.commit()
        except Exception:
            self.db.rollback(); raise
        self._state=state
        self._sync_audit()
        self.summary.update(scanned_rows=state["scanned_rows"],inserted_rows=state["inserted_rows"],duplicate_rows=state["duplicate_rows"],invalid_rows=state["invalid_rows"],excluded_rows=state["excluded_rows"],source_resets=state["source_resets"],last_error=last_error,
                            status="collecting" if inserted else "source_read_no_new_bars")
        self.save_summary()
    def close(self):
        self.summary["stopped_at_utc"]=now(); self.save_summary()
        if self._lock_handle:
            try:
                if os.name=="nt":
                    import msvcrt
                    self._lock_handle.seek(0); msvcrt.locking(self._lock_handle.fileno(),msvcrt.LK_UNLCK,1)
                else:
                    import fcntl
                    fcntl.flock(self._lock_handle.fileno(),fcntl.LOCK_UN)
            finally: self._lock_handle.close(); self._lock_handle=None
        self.db.close()

def main():
    p=argparse.ArgumentParser(); p.add_argument("--source",type=Path,default=default_source())
    p.add_argument("--output-root",type=Path,default=default_output_root())
    p.add_argument("--raw-root",type=Path,default=default_raw_root())
    p.add_argument("--watch",action="store_true")
    p.add_argument("--poll-seconds",type=float,default=2)
    p.add_argument("--no-history-recovery",action="store_true",help="disable default HST cache recovery")
    p.add_argument("--history-root",type=Path,default=None,help="override the MT4 HST cache directory")
    p.add_argument("--recovery-seconds",type=float,default=300,help="interval between bounded recent HST recovery scans")
    a=p.parse_args(); c=Collector(a.source,a.output_root,a.raw_root)
    recovery=None; recovery_first=True; recovery_last=None
    if not a.no_history_recovery:
        try:
            from recovery import RecoveryManager
            recovery=RecoveryManager(c.output/"closed_bars.sqlite3",history_root=a.history_root,report_root=c.raw_root/"history-recovery")
        except Exception as exc:
            c.summary["history_recovery"]={"status":"initialization_error","error":str(exc)}; c.save_summary()
    try:
        while True:
            collector_failed=False
            try: c.scan()
            except Exception as exc:
                collector_failed=True
                c.summary.update(status="error",last_error=str(exc)); c.save_summary()
            if recovery is not None and recovery_due(recovery_last,time.monotonic(),a.recovery_seconds):
                try:
                    result=recovery.run_once(full=recovery_first,recent_seconds=max(1.0,a.recovery_seconds),apply=True)
                    report_path=str(recovery.report_root/"runs"/result["run_id"]/"report.json")
                    c.summary["history_recovery"]={"status":result.get("status"),"run_id":result.get("run_id"),
                        "inserted_rows":result.get("inserted_rows",0),"file_count":len(result.get("files",[])),
                        "error_count":len(result.get("errors",[])),"report":report_path}
                    c.save_summary(); recovery_last=time.monotonic()
                    if result.get("status")=="complete": recovery_first=False
                except Exception as exc:
                    c.summary["history_recovery"]={"status":"error","error":str(exc)}; c.save_summary()
                    recovery_last=time.monotonic()
                    # A failed recovery is retried after the configured interval;
                    # it does not block the independent EA CSV ingestion path.
            if not a.watch: return 2 if collector_failed or (c.summary.get("history_recovery",{}).get("status") not in {None,"complete"}) else 0
            time.sleep(max(.5,a.poll_seconds))
    except KeyboardInterrupt: return 0
    finally: c.close()
if __name__=="__main__": raise SystemExit(main())
