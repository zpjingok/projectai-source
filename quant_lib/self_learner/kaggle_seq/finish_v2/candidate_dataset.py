"""Consume compact candidate tensors and apply v2 masking without raw OHLC."""
from pathlib import Path
import numpy as np
from ..dataset import WINDOWS
from .masking import apply_mask,block_mask

def read_window(path,end,length):
    if length not in WINDOWS or end+1<length: raise ValueError('unsupported/incomplete window')
    with np.load(Path(path),allow_pickle=False) as d:
        if int(end) not in d['window_ends']: raise ValueError('endpoint not registered')
        features=d['features'][end-length+1:end+1].astype('float32')
        mask=np.unpackbits(d['valid_bits'][end-length+1:end+1],axis=-1,count=int(d['feature_count'])).astype(bool)
    return features,mask

def training_view(path,end,length,rng):
    x,valid=read_window(path,end,length); hidden=block_mask((length,),rng)
    view,visible,target_mask=apply_mask(x,valid,hidden,'v2')
    return {'input':view,'visible':visible,'target':x,'target_mask':target_mask}
