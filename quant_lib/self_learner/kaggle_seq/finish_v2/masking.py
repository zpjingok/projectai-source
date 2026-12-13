"""v2: transitive OHLC dependency closure, including ATR and previous close."""
import numpy as np
from ..dataset import MA_POOL
VERSION='ohlc_dependency_closure_v2'

def horizons():
    # Base channels share ATR14; TR at t-13 also depends on close at t-14.
    result=[15]*5
    for p in MA_POOL:
        result.extend([max(p,15),max(p+1,15)])
        if p in (5,10,20,35,60,120): result.append(max(p+2,16))
    return np.array(result)

def dependency_mask(hidden,valid):
    hidden=np.asarray(hidden,bool); result=np.zeros_like(valid,bool)
    for col,history in enumerate(horizons()):
        for lag in range(min(int(history),hidden.shape[-1])):
            if lag==0: result[...,col]|=hidden
            else: result[...,lag:,col]|=hidden[...,:-lag]
    return result

def apply_mask(x,valid,hidden,version='v2'):
    blocked=dependency_mask(hidden,valid) if version=='v2' else np.broadcast_to(hidden[...,None],valid.shape)
    visible=valid & ~blocked
    return np.where(visible,x,0).astype('float32'),visible,hidden[...,None]&valid

def block_mask(shape,rng,rate=.15):
    hidden=np.zeros(shape,bool); length=shape[-1]; width=max(1,int(round(length*rate)))
    for row in hidden.reshape(-1,length):
        start=int(rng.integers(0,length-width+1)); row[start:start+width]=True
    return hidden
