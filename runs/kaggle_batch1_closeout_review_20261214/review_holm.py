import json, pathlib, sys
sys.path.insert(0,".")
from quant_lib.self_learner.kaggle_seq.batch1.finetune_and_holm90_r4 import load_reference, aggregate_seeds, validate_pair, FT_ROOT, ROOT
from quant_lib.self_learner.kaggle_seq.foundation_r3.gate import evaluate_family
import pandas as pd
ref=load_reference(); candidates={}; ts=None; mirror_max=0; cohorts=set()
for lvl in ("M0","M1","M3"):
 for arm in ("B1","B2"):
  frames=[]
  for sd in (17,43,89):
   rec=json.load(open(FT_ROOT/f"{lvl}_{arm}_seed{sd}/finetune_result.json"))
   assert rec["status"]=="PASS" and not rec["hard_failures"]
   cohorts.add((rec["finetune_cohort"]["n_events"],rec["finetune_cohort"]["steps"]))
   mirror_max=max(mirror_max,max(f["e2e_prob_mirror_max_error"] for f in rec["folds"].values()))
   df=pd.read_parquet(ROOT/rec["oof_file"]); validate_pair(df,ref); frames.append(df)
   ts=rec["training_summary_for_gate"] if ts is None else ts
   assert ts==rec["training_summary_for_gate"]
  agg=aggregate_seeds(pd.concat(frames,ignore_index=True))
  merged=ref[["event_index","event_id","wave_id","fold","label"]].merge(agg[["event_id","fold","probability"]],on=["event_id","fold"],how="left",validate="one_to_one")
  candidates[f"{arm}_{lvl}_W128"]=merged
out=evaluate_family(candidates,ts)
h=json.load(open("runs/kaggle_batch1_20261213/HOLM90_FINAL_SETTLEMENT.json"))
res={k:v for k,v in out["results"].items() if v["status"]=="EVALUATED"}
print("cohorts",cohorts,"mirror_max",mirror_max)
print("matrix",out.get("matrix_sha256"),"match",out.get("matrix_sha256")==h["final_full_family_result"]["matrix_sha256"])
for k in sorted(res): print(k,round(res[k]["observed"],6),round(res[k]["ci_low"],6),round(res[k]["ci_high"],6),round(res[k]["p_raw"],6),res[k]["p_holm"])
pathlib.Path("runs/kaggle_batch1_closeout_review_20261214/holm_recompute.json").write_text(json.dumps({"matrix_sha256":out.get("matrix_sha256"),"mirror_max":mirror_max,"results":{k:{x:res[k][x] for x in ["observed","ci_low","ci_high","p_raw","p_holm"]} for k in res}},indent=1))
