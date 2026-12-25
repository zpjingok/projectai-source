"""One pass over active bars. No maturity or position inputs."""
from datetime import datetime
from hashlib import sha256
import json
from .pinch import Rolling, State, diagnostics, SPEED, unique, require, clock, LO

SIDES = (1,-1)
YEARS = tuple(range(2016,2024))
STATES = ('arm','trigger','break_cancel','wait','idle','locked','disordered')
METRICS = STATES + ('opening','ending','segment_cancel','prefix_missing','a_valid',
    'no_expansion_proxy','slopes_not_all_positive','break_and_shrink','repeat',
    'history_240_missing','gap_resets','roll_resets','bars')
DIAG = SPEED + ('dh_positive','dh_zero','dh_negative','slow_positive','slow_zero','slow_negative',
    'denominator_positive','denominator_negative','denominator_zero','denominator_unavailable',
    'geometry_negative','geometry_unavailable','prior_two_rises','no_immediate_two_rises',
    'a_missing','a_zero')


def cell(symbol, side, year):
    return '%s|%+d|%d' % (symbol,side,year)


def identifier(*fields):
    return sha256(json.dumps(fields,separators=(',',':')).encode()).hexdigest()


def empty():
    return dict(counts=dict.fromkeys(METRICS,0),diagnostics=dict.fromkeys(DIAG,0),months=[0]*12)


class Census:
    def __init__(self, symbols, header, emit):
        self.cells={cell(k,s,y):empty() for k in symbols for s in SIDES for y in YEARS}
        self.emit=emit
        self.header=header
        self.seen=set()
        self.seq=0

    def symbol(self,k):
        self.symbol_id=k
        self.dirs={s:State() for s in SIDES}
        self.last_year=2016
        self.last_t=0
        self.last_contract=None
        self.pending={}
        self.expanded={s:0 for s in SIDES}

    def bucket(self,s,y):
        return self.cells[cell(self.symbol_id,s,y)]

    def segment(self,contract,reason):
        self.reason=reason
        self.contract=contract
        self.roll=Rolling()
        self.prev=None
        self.start=None
        self.active_i=-1

    def advance(self,opening,t,prices,active,clock_id):
        require(clock(opening)<clock(t),'nonpositive bar')
        if self.start is None:
            self.start=opening
        cur=self.roll.push(t,**dict(zip(('open','high','low','close'),prices)))
        if not active:
            require(self.active_i<0,'post-active prefix')
            self.prev=cur
            return
        self.active_i+=1
        require(self.last_t<t,'active order')
        self.last_t=t
        stamp=datetime.utcfromtimestamp(t)
        y=stamp.year
        for s in SIDES:
            state=self.dirs[s]
            for new_year in range(self.last_year+1,y+1):
                self.bucket(s,new_year)['counts']['opening']=int(state.armed)
                self.bucket(s,new_year-1)['counts']['ending']=int(state.armed)
            bucket=self.bucket(s,y)
            counts=bucket['counts']
            counts['bars']+=1
            if self.active_i==0:
                if self.reason:
                    counts[self.reason+'_resets']+=1
                    counts['segment_cancel']+=state.reset()
                self.expanded[s]=0
                self.pending.pop(s,None)
            if cur is None:
                counts['prefix_missing']+=1
                continue
            g,h=s*cur[0],s*cur[1]
            rising=state.last is not None and g>state.last
            recent=self.expanded[s]
            what,shrink=state.step(g,h)
            self.expanded[s]=recent+1 if rising and min(g,h)>0 else 0
            counts[what]+=1
            if what in ('break_cancel','disordered'):
                counts['break_and_shrink']+=int(shrink)
                self.pending.pop(s,None)
            if what=='idle' and shrink:
                counts['no_expansion_proxy']+=1
            if what not in ('arm','trigger'):
                continue
            trigger=what=='trigger'
            if trigger:
                dep,parent,wave=self.pending.pop(s)
            else:
                dep=t
                parent=None
                wave=identifier(self.symbol_id,self.contract,s,dep)
            market=identifier(self.header['source_hash'],self.symbol_id,self.contract,'60m',t,s)
            eid=identifier(market,self.header['model_version'],'W20',what,dep)
            unique(self.seen,eid)
            if not trigger:
                self.pending[s]=(dep,eid,wave)
            self.seq+=1
            row=dict(self.header,market_event_id=market,event_id=eid,symbol=self.symbol_id,
                     contract=self.contract,tf='60m',side=s,clock_id=clock_id,bar=self.active_i,
                     t_observe=dep,t_confirm=t if trigger else None,available_at=t,release_seq=self.seq,
                     causal_wave_key=wave,event_type=what,state_age=state.age,parent_event_id=parent,
                     dependency_interval=[self.start,t],availability_mask={
                       'A':bool(cur[5]),'history240':self.roll.count>=241,
                       'history_bars':self.roll.count,'clock':True},reject_reason=None)
            if trigger:
                d=diagnostics(self.prev,cur,s)
                row['change']=d
                row['immediate_two_rises']=recent>=2
                counts['a_valid']+=int(bool(cur[5]))
                counts['history_240_missing']+=int(self.roll.count<241)
                counts['slopes_not_all_positive']+=int(not d['slopes_aligned'])
                bucket['months'][stamp.month-1]+=1
                details=bucket['diagnostics']
                details[d['speed']]+=1
                for key in ('slow','dh'):
                    details[key+'_'+('zero','positive','negative')[d[key+'_sign']]]+=1
                if not cur[5]:
                    details['a_missing' if self.roll.count<61 else 'a_zero']+=1
                details['geometry_negative' if cur[5] else 'geometry_unavailable']+=1
                den=d.get('denominator')
                details['denominator_'+('unavailable' if den is None else 'positive' if den>0 else
                                        'negative' if den<0 else 'zero')]+=1
                details['prior_two_rises' if recent>=2 else 'no_immediate_two_rises']+=1
            self.emit(row)
        self.prev=cur
        self.last_year=y
        self.last_contract=self.contract

    def end_symbol(self):
        for s in SIDES:
            armed=int(self.dirs[s].armed)
            for y in range(self.last_year,2024):
                self.bucket(s,y)['counts']['ending']=armed
                if y>self.last_year:
                    self.bucket(s,y)['counts']['opening']=armed
