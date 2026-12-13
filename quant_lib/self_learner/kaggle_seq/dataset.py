"""Causal dimensionless channels; feature history is separate from sequence length."""
import numpy as np
import pandas as pd
MA_POOL = (3,5,10,20,35,50,60,120,168,300,600)
WINDOWS = (64,128,200,256,300,384)

def channels(frame):
    o,h,l,c = [frame[k].to_numpy(float) for k in ('open','high','low','close')]
    prev = np.r_[c[0],c[:-1]]
    tr = np.maximum(h-l,np.maximum(abs(h-prev),abs(l-prev)))
    atr = pd.Series(tr).rolling(14,min_periods=14).mean().to_numpy()
    atr = np.where(atr>0,atr,np.nan)
    cols = [(c-prev)/atr,(c-o)/atr,(h-np.maximum(o,c))/atr,(np.minimum(o,c)-l)/atr,(h-l)/atr]
    for p in MA_POOL:
        ma = pd.Series(c).rolling(p,min_periods=p).mean().to_numpy()
        slope = np.r_[np.nan,np.diff(ma)]/atr*p
        cols.extend([(c-ma)/atr,slope])
        if p in (5,10,20,35,60,120):
            cols.append(np.r_[np.nan,np.diff(slope)])
    x=np.stack(cols,axis=-1); mask=np.isfinite(x)
    return np.arcsinh(np.nan_to_num(x,nan=0,posinf=0,neginf=0)).astype('float32'),mask

def window(x,mask,end,length):
    if length not in WINDOWS or end+1<length: raise ValueError('Incomplete/unsupported window')
    return x[end-length+1:end+1].copy(),mask[end-length+1:end+1].copy()

def masked_view(x,valid,rng,rate=.15):
    # Entire time rows, including every derived MA channel, are hidden together.
    hidden=rng.random(x.shape[:-1])<rate
    view=x.copy(); view[hidden]=0
    visible=valid.copy(); visible[hidden]=False
    return view,visible,hidden[...,None]&valid

def mirror(frame):
    out=frame.copy(); anchor=2*float(frame.close.iloc[0])
    out['open']=anchor-frame.open; out['close']=anchor-frame.close
    out['high']=anchor-frame.low; out['low']=anchor-frame.high
    return out
