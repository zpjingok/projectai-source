import sys, runpy, numpy as np
sys.argv=['x']
sys.path.insert(0,'/Users/zpjing/.gemini/antigravity/brain/79ccf69c-db06-4665-bb80-90a0fcf60485/scratch/verify282')
import importlib.util, calendar
from pathlib import Path
ROOT=Path('/Users/zpjing/Downloads/ProjectAI/S_Research'); sys.path.insert(0,str(ROOT))
spec=importlib.util.spec_from_file_location('r282',ROOT/'quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/run282_feature_lift.py')
r=importlib.util.module_from_spec(spec); spec.loader.exec_module(r)
t,o,h,l,c,y=r.load_symbol('INE.sc'); assert t.min()>=calendar.timegm((2025,1,1,0,0,0))
atr_p=r.compute_causal_atr(h,l,c,14)
# my atr
n=len(c); tr=np.r_[h[0]-l[0], np.maximum(h[1:]-l[1:],np.maximum(abs(h[1:]-c[:-1]),abs(l[1:]-c[:-1])))]
cs=np.cumsum(tr); atr_m=np.full(n,np.nan); atr_m[13:]=(cs[13:]-np.r_[0,cs[:-14]])/14
for sd in (1,-1):
  A=r.label_side(o,h,l,c,atr_p,sd,0,0)['yA']; B=r.label_side(o,h,l,c,atr_m,sd,0,0)['yA']
  f=np.isfinite(A)&np.isfinite(B); print('side',sd,'yA mismatch run-label w/ pandas ATR vs cumsum ATR:',int((A[f]!=B[f]).sum()), 'max atr rel diff', np.nanmax(abs(atr_p-atr_m)/atr_p))
