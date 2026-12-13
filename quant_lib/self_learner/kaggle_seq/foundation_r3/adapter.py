"""Explicit engineering numerical-domain guard; v2 adapter/backbone untouched."""
import numpy as np
import pandas as pd
from ..foundation_v2.adapter import features89 as previous_features,Encoder89,mirror89,masked_view,contract
LIMIT=100000.

def numerical_domain(frame):
    c=frame.close.to_numpy(float);prev=np.r_[c[0],c[:-1]];tr=np.maximum(frame.high-frame.low,np.maximum(abs(frame.high-prev),abs(frame.low-prev)));atr=pd.Series(tr).rolling(14).mean().to_numpy();warmed=np.arange(len(c))>=13;zero=warmed&(atr<=0)
    ratio=np.divide(abs(c),atr,out=np.full(len(c),np.nan),where=atr>0);over=warmed&(ratio>LIMIT)
    if zero.any():raise ValueError('zeroATR afterwarmup: numerical domain undefined; explicit rejection')
    if over.any():raise ValueError('price/ATR exceeds1e5 supported numerical domain; scale invariance not guaranteed')
    return {'assessed_rows':int(warmed.sum()),'max_price_atr':float(np.nanmax(ratio)) if np.isfinite(ratio).any() else None,'limit':LIMIT,'warmup_missing':int((~warmed).sum()),'scope':'engineering domain, not universal invariance guarantee'}

def features89(frame):
    numerical_domain(frame);return previous_features(frame)
