"""Price-free left join and expanding fold map. No training."""
from datetime import datetime
from .pinch import require, clock, LO, HI, unique
from .census import cell, YEARS, SIDES

BLOCK=30*86400
BLOCKS=(HI-LO+BLOCK-1)//BLOCK


def design():
    out={'inventory':(2016,2023,'inventory')}
    for v in range(2020,2024):
        for tag,y in [('outer%d'%v,v)]+[('outer%d.inner%d'%(v,j),j) for j in range(2018,v)]:
            out[tag+'.train']=(2016,y-1,'train')
            out[tag+'.validation']=(y,y,'validation')
    return out


def year(t):
    return datetime.utcfromtimestamp(clock(t)).year


def classify(a, t32, t36, end, last_year, role):
    if not a:
        return 'A_missing'
    if t32 is None:
        return 'no_H32_'+end
    if year(t32)>last_year:
        return 'H32_cross_year'
    if t36 is None:
        return 'no_buffer_'+end
    if year(t36)>last_year:
        return 'buffer_cross_year'
    return 'complete'


REASONS=('A_missing','no_H32_roll','no_H32_gap','no_H32_cutoff','H32_cross_year',
         'no_buffer_roll','no_buffer_gap','no_buffer_cutoff','buffer_cross_year','complete')


def eligible(reason,role):
    return reason=='complete' or (role!='train' and reason in REASONS[5:9])


def merge(events,clocks,symbols,emit):
    plans=design()
    locks={}
    seen=set()
    previous={}
    result={}
    for key,(first,last,role) in plans.items():
        result[key]=dict(cells={cell(k,s,y):dict.fromkeys(REASONS,0)
                               for k in symbols for s in SIDES for y in YEARS if first<=y<=last},
                         sync30=[0]*BLOCKS,disjoint30=[0]*BLOCKS,
                         disjoint_by_symbol=dict.fromkeys(symbols,0))
    for c in clocks.values():
        require(set(c)=={'times','symbol','contract','end','clock_id'},'index schema')
        require(all(clock(a)<clock(b) for a,b in zip(c['times'],c['times'][1:])),'index order')
    for e in events:
        unique(seen,e['event_id'])
        k,t,j=e['symbol'],e['available_at'],e['bar']
        y=year(t)
        c=clocks[e['clock_id']]
        times=c['times']
        require(c['contract']==e['contract'] and c['symbol']==k and times[j]==t,'left key')
        if e['event_type']=='arm':
            require(e['t_confirm'] is None and e['t_observe']==t,'observe')
            continue
        require(e['event_type']=='trigger' and e['t_confirm']==t and e['parent_event_id'] in seen
                and e['t_observe']<t,'release')
        require(t>=previous.get(k,0),'order')
        previous[k]=t
        key=cell(k,e['side'],y)
        t32=times[j+32] if j+32<len(times) else None
        t36=times[j+36] if j+36<len(times) else None
        a=e['availability_mask']['A']
        for fold,(first,last,role) in plans.items():
            if not first<=y<=last:
                continue
            reason=classify(a,t32,t36,c['end'],last,role)
            ok=eligible(reason,role)
            table=result[fold]
            table['cells'][key][reason]+=1
            keep=ok and t>locks.get((fold,k),0)
            if ok:
                block=(t-LO)//BLOCK
                table['sync30'][block]+=1
                if keep:
                    locks[fold,k]=t32
                    table['disjoint30'][block]+=1
                    table['disjoint_by_symbol'][k]+=1
            emit(dict(fold=fold,event_id=e['event_id'],cell=key,H32=t32,H36=t36,reason=reason,
                      eligible=ok,nonoverlap=keep,cross_year_32=bool(t32 and year(t32)>y),
                      cross_year_36=bool(t36 and year(t36)>y)))
    return result
