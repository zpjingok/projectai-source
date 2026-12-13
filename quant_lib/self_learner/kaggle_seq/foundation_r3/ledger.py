import json,fcntl,hashlib
from .common import OUT,ROOT,now

def append(kind,status,detail,*,freeze=False):
    global_path=ROOT/'runs/evolution_ledger.jsonl'
    with global_path.open('a+') as g:
        fcntl.flock(g,fcntl.LOCK_EX);g.seek(0);old=[json.loads(s) for s in g if s.strip()];i=max((r.get('trial_id',0) for r in old),default=0)+1
        r={'trial_id':i,'timestamp':now(),'source_run':'kaggle_foundation_r3','family':'representation_increment' if freeze else 'r3_engineering','revision':3 if freeze else 0,'kind':kind,'status':status,'detail':detail}
        if freeze:
            config={'version':'foundation_protocol_r3','protocol_sha256':detail['sha256_json'],'task':'same-cohort barrier delta AUC'}
            r['config']=config;r['signature']=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
        line=json.dumps(r,ensure_ascii=False)+'\n';g.write(line);g.flush()
        with (OUT/'ATTEMPT_LEDGER.jsonl').open('a') as f:f.write(line)
        fcntl.flock(g,fcntl.LOCK_UN)
    return r
