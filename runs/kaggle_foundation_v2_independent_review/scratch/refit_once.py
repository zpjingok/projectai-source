import numpy as np, pandas as pd, warnings, sys
warnings.filterwarnings("ignore")
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
e=pd.read_parquet("runs/kaggle_foundation_v2/event_library_features.parquet")
X=e[[f"x{i}" for i in range(102)]].to_numpy(float)
def wall(y): return int(pd.Timestamp(f"{y}-01-01").value//10**9)
year=2024; bnd=wall(year)
cal=(e.decision_ts>=bnd)&(e.decision_ts<wall(year+1)); tw=set(e.loc[cal,"wave_id"])
train=((e.decision_ts>=wall(2016))&(e.decision_ts<bnd)&(e.outcome_end_ts<bnd)&(e.available_at<=e.decision_ts)&e.outcome_end_ts.notna()&~e.wave_id.isin(tw)&e.resolved_label.notna()).to_numpy()
test=(cal&(e.outcome_end_ts<wall(year+1))&(e.available_at<=e.decision_ts)&e.outcome_end_ts.notna()&e.resolved_label.notna()).to_numpy()
tr,te=np.flatnonzero(train),np.flatnonzero(test); ytr=e.resolved_label.to_numpy()[tr].astype(int); yte=e.resolved_label.to_numpy()[te].astype(int)
if len(sys.argv)>1 and sys.argv[1]=="seq":
    for cols in (list(range(18)),list(range(18,102))):
        c=make_pipeline(SimpleImputer(strategy="median",keep_empty_features=True),StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=42)); c.fit(X[tr][:,cols],ytr)
clf=make_pipeline(SimpleImputer(strategy="median",keep_empty_features=True),StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=42))
clf.fit(X[tr],ytr); p=clf.predict_proba(X[te])[:,1]
print(f"auc={roc_auc_score(yte,p):.12f} niter={clf[-1].n_iter_[0]} coef0={clf[-1].coef_[0,0]:.12f}")
