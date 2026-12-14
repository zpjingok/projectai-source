"""Single r4 feature entry: unchanged feature formulas, explicit common invalid domain.
No rows are removed. No forward fill. Only role transitions propagate invalidity.
"""
import numpy as np
import pandas as pd
from ..foundation_v2.adapter import features89 as raw_features89,contract
from ..dataset import MA_POOL
TRANSITION=(72,77,82)

def floors():
    result=[13]*5
    for p in MA_POOL:result.extend([max(13,p-1),max(13,p),max(13,p+1)])
    for b in MA_POOL[1:]:result.extend([max(13,b-1),max(13,b),max(13,b-1)])
    for _ in range(3):result.extend([13,13,13,13,14])
    result.extend([13]*6)
    assert len(result)==89
    return np.array(result)

def invalid_domain(frame):
    if not np.isfinite(frame[['open','high','low','close']].to_numpy(float)).all():raise ValueError('nonfinite OHLC')
    c=frame.close.to_numpy(float);prev=np.r_[c[0],c[:-1]];tr=np.maximum(frame.high-frame.low,np.maximum(abs(frame.high-prev),abs(frame.low-prev)));atr=pd.Series(tr).rolling(14).mean().to_numpy();warmed=np.arange(len(c))>=13
    zero=warmed&(atr==0);ratio=np.divide(abs(c),atr,out=np.full(len(c),np.nan),where=atr>0);over=warmed&(ratio>1e5);bad=zero|over
    edges=np.diff(np.r_[False,bad,False].astype('int8'));starts=np.flatnonzero(edges==1);stops=np.flatnonzero(edges==-1);longest=int(np.max(stops-starts)) if len(starts) else 0
    report={'rows':len(c),'zero_atr':int(zero.sum()),'price_atr_over':int(over.sum()),'invalid':int(bad.sum()),'invalid_fraction':float(bad.mean()),'longest_invalid_run':longest}
    if bad.mean()>.02 or longest>=128:raise ValueError('r4 invalid-domain sequence fuse: '+str(report))
    return bad,report

def features89(frame,return_report=False):
    bad,report=invalid_domain(frame)
    x,original=raw_features89(frame)
    propagated=np.broadcast_to(bad[:,None],x.shape).copy()
    previous=np.r_[False,bad[:-1]]
    for c in TRANSITION:propagated[:,c]|=previous
    valid=(np.arange(len(x))[:,None]>=floors()[None,:])&~propagated
    # Under finite OHLC, every non-domain validity gap must be explained by the floor.
    raw_expected=(np.arange(len(x))[:,None]>=floors()[None,:])&~bad[:,None]
    nontrans=np.ones(89,bool);nontrans[list(TRANSITION)]=False
    if not np.array_equal(original[:,nontrans]&~bad[:,None],raw_expected[:,nontrans]):raise ValueError('unexpected raw feature validity outside floor/domain')
    x=np.where(valid,x,0).astype('float32')
    if not np.isfinite(x).all():raise ValueError('nonfinite feature after r4 masking')
    if return_report:return x,valid,report
    return x,valid
