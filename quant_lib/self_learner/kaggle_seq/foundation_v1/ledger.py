"""Append-only canonical-family ledger; aliases cannot reset semantic revision limits."""
import json,hashlib,datetime
FAMILIES={'baseline_engineering':'WO04 same-cohort B0 replay','representation_increment':'MA expression adds downstream information beyond OHLC','event_schema_engineering':'causal common-trigger complete risk set','ablation_engineering':'feature-level shape and causality smoke','validation_engineering':'nested time separation mechanics'}
class TrialLedger:
    def __init__(self,path,global_path=None):self.path=path;self.global_path=global_path
    def records(self):return [json.loads(x) for x in self.path.read_text().splitlines()] if self.path.exists() else []
    def append(self,*,family,alias,config,status,kind='candidate',reason=None,candidate=None):
        if family not in FAMILIES:raise ValueError('unregistered canonical family; aliases cannot create a new hypothesis')
        records=self.records()
        if self.global_path and self.global_path.exists(): records += [json.loads(line) for line in self.global_path.read_text().splitlines() if line.strip()]
        signature=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
        configs=list(dict.fromkeys(r['signature'] for r in records if r.get('family')==family and r.get('status')!='BLOCKED_REVISION_LIMIT'))
        revision=configs.index(signature) if signature in configs else len(configs)
        blocked=revision>3
        row={'trial_id':len(records)+1,'timestamp':datetime.datetime.now(datetime.timezone.utc).isoformat(),'family':family,'alias':alias,'signature':signature,'revision':revision,'config':config,'status':'BLOCKED_REVISION_LIMIT' if blocked else status,'source_run':'kaggle_foundation_v1','kind':kind,'reason':reason,'candidate':candidate}
        with self.path.open('a') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
        if self.global_path:
            with self.global_path.open('a') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
        if blocked:raise ValueError('maximum 3 semantic revisions; rejected attempt recorded; aliases do not reset family count')
        return row
