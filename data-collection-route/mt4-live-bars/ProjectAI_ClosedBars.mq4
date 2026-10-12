#property strict
#property version "2.00"
#property description "Read-only completed-bar exporter; contains no trading calls."

input string InpSymbols = "OILUSD,XAUUSD";
input int InpPollSeconds = 1;
input int InpBatchBars = 256;
input int InpFirstRunRecentBars = 128;
input int InpReplayBars = 32;
input int InpReplaySeconds = 60;
input int InpLeaseSeconds = 45;

struct WatchState {
   string symbol;
   int timeframe;
   string timeframe_name;
   string cursor_key;
   string lease_key;
   datetime highwater;
   datetime replay_after;
   int replay_shift;
   double lease_until;
   bool has_cursor;
   bool locked;
};

WatchState states[];
#define PERIOD_COUNT 9
int periods[PERIOD_COUNT];
string period_names[PERIOD_COUNT];
string run_id;

int SecondsFor(int tf) {
   if(tf==PERIOD_M1) return 60; if(tf==PERIOD_M5) return 300;
   if(tf==PERIOD_M15) return 900; if(tf==PERIOD_M30) return 1800;
   if(tf==PERIOD_H1) return 3600; if(tf==PERIOD_H4) return 14400;
   if(tf==PERIOD_D1) return 86400; if(tf==PERIOD_W1) return 604800;
   if(tf==PERIOD_MN1) return 0;
   return 0;
}

uint HashText(string value) {
   uint hash=2166136261;
   for(int i=0;i<StringLen(value);i++) hash=(hash ^ (uint)StringGetCharacter(value,i))*16777619;
   return hash;
}

string KeyFor(string symbol,int tf,string suffix) {
   // Terminal global-variable names are limited to 63 characters. Hash the
   // stable broker and symbol identity while keeping account and period visible.
   return "PAB2_"+IntegerToString(AccountNumber())+"_"+
      IntegerToString((int)HashText(AccountServer()))+"_"+
      IntegerToString((int)HashText(symbol))+"_"+IntegerToString(tf)+"_"+suffix;
}

bool SaveCursor(string key,datetime value) {
   ResetLastError();
   datetime stored=GlobalVariableSet(key,(double)value);
   if(stored==0 || GetLastError()!=0) {
      Print("CURSOR_SAVE_ERROR key=",key," error=",GetLastError());
      return false;
   }
   ResetLastError(); GlobalVariablesFlush();
   int flush_error=GetLastError();
   if(flush_error!=0) {
      Print("CURSOR_FLUSH_ERROR key=",key," error=",flush_error);
      return false;
   }
   return true;
}

bool AcquireLease(int i) {
   string key=states[i].lease_key;
   if(!GlobalVariableCheck(key)) GlobalVariableTemp(key);
   for(int attempt=0;attempt<4;attempt++) {
      if(!GlobalVariableCheck(key)) return false;
      double old_value=GlobalVariableGet(key);
      double now_value=(double)TimeLocal();
      if(old_value>now_value) return false;
      double new_value=now_value+MathMax(15,InpLeaseSeconds);
      if(GlobalVariableSetOnCondition(key,new_value,old_value)) {
         states[i].lease_until=new_value; states[i].locked=true;
         GlobalVariablesFlush(); return true;
      }
   }
   return false;
}

bool RenewLease(int i) {
   if(!states[i].locked) return false;
   double now_value=(double)TimeLocal();
   if(states[i].lease_until<=now_value) return false;
   double new_value=now_value+MathMax(15,InpLeaseSeconds);
   if(!GlobalVariableSetOnCondition(states[i].lease_key,new_value,states[i].lease_until)) return false;
   states[i].lease_until=new_value;
   return true;
}

void ReleaseLease(int i) {
   if(!states[i].locked) return;
   GlobalVariableSetOnCondition(states[i].lease_key,0.0,states[i].lease_until);
   states[i].locked=false;
}

bool WriteBar(string symbol,int tf,string tf_name,datetime bar_time) {
   int shift=iBarShift(symbol,tf,bar_time,true);
   if(shift<1) return false;
   double o=iOpen(symbol,tf,shift), h=iHigh(symbol,tf,shift);
   double l=iLow(symbol,tf,shift), c=iClose(symbol,tf,shift);
   long volume=iVolume(symbol,tf,shift);
   if(o<=0 || h<=0 || l<=0 || c<=0 || h<MathMax(o,c) || l>MathMin(o,c)) return false;

   FolderCreate("ProjectAI_MT4",FILE_COMMON);
   // A single-writer lease plus no FILE_SHARE_WRITE prevents concurrent CSV
   // appenders from interleaving a header or physical records.
   int flags=FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI|FILE_SHARE_READ|FILE_COMMON;
   int file=FileOpen("ProjectAI_MT4\\closed_bars.csv",flags,',');
   if(file==INVALID_HANDLE) { Print("FILE_OPEN_ERROR code=",GetLastError()); return false; }
   if(FileSize(file)==0) {
      ResetLastError();
      uint header_result=FileWrite(file,"schema_version","source","run_id","symbol","timeframe",
         "period_seconds","bar_time_server_epoch","bar_time_server_text","open","high","low","close",
         "tick_volume","captured_server_epoch","captured_server_text","captured_local_epoch",
         "captured_local_text","is_closed");
      int header_error=GetLastError();
      if(header_result==0 || header_error!=0) {
         Print("HEADER_WRITE_ERROR code=",header_error); FileClose(file); return false;
      }
      ResetLastError(); FileFlush(file); header_error=GetLastError();
      if(header_error!=0) { Print("HEADER_FLUSH_ERROR code=",header_error); FileClose(file); return false; }
   }
   datetime server_now=TimeCurrent(), local_now=TimeLocal();
   int digits=(int)MarketInfo(symbol,MODE_DIGITS);
   FileSeek(file,0,SEEK_END); ResetLastError();
   uint result=FileWrite(file,"1","mt4_ea",run_id,symbol,tf_name,SecondsFor(tf),(long)bar_time,
      TimeToString(bar_time,TIME_DATE|TIME_SECONDS),DoubleToString(o,digits),DoubleToString(h,digits),
      DoubleToString(l,digits),DoubleToString(c,digits),volume,(long)server_now,
      TimeToString(server_now,TIME_DATE|TIME_SECONDS),(long)local_now,
      TimeToString(local_now,TIME_DATE|TIME_SECONDS),"1");
   int write_error=GetLastError();
   if(result==0 || write_error!=0) {
      Print("BAR_WRITE_ERROR symbol=",symbol," tf=",tf_name," time=",(long)bar_time," code=",write_error);
      FileClose(file); return false;
   }
   ResetLastError(); FileFlush(file); int flush_error=GetLastError(); FileClose(file);
   if(flush_error!=0) {
      Print("BAR_FLUSH_ERROR symbol=",symbol," tf=",tf_name," time=",(long)bar_time," code=",flush_error);
      return false;
   }
   return true;
}

bool ExportAndAdvance(int i,datetime bar_time) {
   if(!RenewLease(i)) return false;
   if(!WriteBar(states[i].symbol,states[i].timeframe,states[i].timeframe_name,bar_time)) return false;
   if(!RenewLease(i)) return false;
   if(!SaveCursor(states[i].cursor_key,bar_time)) return false;
   states[i].highwater=bar_time; states[i].has_cursor=true;
   return true;
}

void ExportForward(int i,int bars) {
   if(bars<2) return;
   // Shifts are reverse chronological: shift 1 is newest and bars-1 oldest.
   // Find the largest shift whose epoch is strictly greater than high-water.
   // This also handles a cursor earlier than the oldest currently available
   // bar without skipping that oldest bar or guessing a nearest shift.
   int newest_shift=1, oldest_shift=bars-1;
   datetime newest_time=iTime(states[i].symbol,states[i].timeframe,newest_shift);
   if(newest_time<=states[i].highwater) return;
   int start_shift=0;
   datetime oldest_time=iTime(states[i].symbol,states[i].timeframe,oldest_shift);
   if(oldest_time>states[i].highwater) start_shift=oldest_shift;
   else {
      int low=newest_shift, high=oldest_shift;
      while(low<=high) {
         int mid=(low+high)/2;
         datetime mid_time=iTime(states[i].symbol,states[i].timeframe,mid);
         if(mid_time>states[i].highwater) { start_shift=mid; low=mid+1; }
         else high=mid-1;
      }
   }
   if(start_shift<1) return;
   int done=0;
   // Larger shifts are older. Walk toward shift 1 so persisted progress always
   // records a contiguous, successfully flushed high-water mark.
   for(int shift=start_shift;shift>=1 && done<MathMax(1,InpBatchBars);shift--) {
      datetime bar_time=iTime(states[i].symbol,states[i].timeframe,shift);
      if(bar_time<=states[i].highwater) return;
      if(!ExportAndAdvance(i,bar_time)) return;
      done++;
   }
}

void ReplayRecent(int i,int bars) {
   if(bars<2) return;
   if(states[i].replay_shift<0 && TimeLocal()>=states[i].replay_after)
      states[i].replay_shift=(int)MathMin(MathMax(1,InpReplayBars),bars-1);
   int steps=0;
   while(states[i].replay_shift>0 && steps<MathMax(1,InpReplayBars)) {
      int shift=states[i].replay_shift;
      datetime bar_time=iTime(states[i].symbol,states[i].timeframe,shift);
      if(bar_time<=0 || !RenewLease(i) || !WriteBar(states[i].symbol,states[i].timeframe,states[i].timeframe_name,bar_time) || !RenewLease(i)) return;
      states[i].replay_shift--; steps++;
   }
   if(states[i].replay_shift==0) {
      states[i].replay_shift=-1;
      states[i].replay_after=TimeLocal()+MathMax(1,InpReplaySeconds);
   }
}

void Check(int i) {
   if(!RenewLease(i)) {
      Print("WRITER_LEASE_LOST symbol=",states[i].symbol," tf=",states[i].timeframe_name);
      ExpertRemove(); return;
   }
   int bars=iBars(states[i].symbol,states[i].timeframe);
   if(bars<2) return;

   if(!states[i].has_cursor) {
      int oldest=(int)MathMin(MathMax(1,InpFirstRunRecentBars),bars-1);
      Print("NO_CURSOR_RECENT_EXPORT symbol=",states[i].symbol," tf=",states[i].timeframe_name,
            " bars=",oldest,"; older history belongs to HST recovery");
      for(int shift=oldest;shift>=1;shift--) {
         datetime bar_time=iTime(states[i].symbol,states[i].timeframe,shift);
         if(bar_time<=0 || !ExportAndAdvance(i,bar_time)) return;
      }
   } else {
      ExportForward(i,bars);
   }
   ReplayRecent(i,bars);
}

int OnInit() {
   periods[0]=PERIOD_M1; periods[1]=PERIOD_M5; periods[2]=PERIOD_M15;
   periods[3]=PERIOD_M30; periods[4]=PERIOD_H1; periods[5]=PERIOD_H4;
   periods[6]=PERIOD_D1; periods[7]=PERIOD_W1; periods[8]=PERIOD_MN1;
   period_names[0]="M1"; period_names[1]="M5"; period_names[2]="M15";
   period_names[3]="M30"; period_names[4]="H1"; period_names[5]="H4";
   period_names[6]="D1"; period_names[7]="W1"; period_names[8]="MN1";
   string configured=InpSymbols, symbols[]; StringReplace(configured," ","");
   int count;
   if(StringLen(configured)==0) { ArrayResize(symbols,1); symbols[0]=Symbol(); count=1; }
   else count=StringSplit(configured,StringGetCharacter(",",0),symbols);
   if(count<=0) return INIT_PARAMETERS_INCORRECT;
   ArrayResize(states,count*PERIOD_COUNT); int n=0;
   for(int s=0;s<count;s++) {
      if(StringLen(symbols[s])==0) continue;
      if(!SymbolSelect(symbols[s],true)) Print("SYMBOL_SELECT_WARNING symbol=",symbols[s]," code=",GetLastError());
      for(int t=0;t<PERIOD_COUNT;t++) {
         states[n].symbol=symbols[s]; states[n].timeframe=periods[t]; states[n].timeframe_name=period_names[t];
         states[n].cursor_key=KeyFor(symbols[s],periods[t],"HW");
         states[n].lease_key=KeyFor(symbols[s],periods[t],"LEASE");
         states[n].has_cursor=GlobalVariableCheck(states[n].cursor_key);
         states[n].highwater=states[n].has_cursor ? (datetime)GlobalVariableGet(states[n].cursor_key) : 0;
         states[n].replay_after=TimeLocal()+MathMax(1,InpReplaySeconds); states[n].replay_shift=-1;
         states[n].locked=false; states[n].lease_until=0;
         if(!AcquireLease(n)) {
            Print("WRITER_LEASE_BUSY symbol=",symbols[s]," tf=",period_names[t],"; refusing duplicate collector");
            for(int j=0;j<n;j++) ReleaseLease(j);
            return INIT_FAILED;
         }
         n++;
      }
   }
   ArrayResize(states,n); run_id=IntegerToString((int)TimeLocal())+"_"+IntegerToString(GetTickCount());
   Print("RUN_START version=2.00 run_id=",run_id," mode=read_only symbols=",configured);
   EventSetTimer(MathMax(1,InpPollSeconds));
   OnTimer();
   Print("RUN_READY run_id=",run_id," states=",ArraySize(states)," output=Common\\Files\\ProjectAI_MT4\\closed_bars.csv");
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason) {
   EventKillTimer();
   for(int i=0;i<ArraySize(states);i++) ReleaseLease(i);
}

void OnTimer() {
   for(int i=0;i<ArraySize(states);i++) {
      Check(i);
      if(IsStopped()) return;
   }
}

void OnTick() { }
