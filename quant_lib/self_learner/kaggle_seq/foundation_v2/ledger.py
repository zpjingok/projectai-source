"""New globally unique contiguous IDs; preserve historical gaps. Local/global append only."""
import fcntl,json,hashlib
from .common import OUT,ROOT,utcnow
class Ledger:
    def __init__(self,local=None,global_path=None):
        self.local=local or OUT/'ATTEMPT_LEDGER.jsonl';self.global_path=global_path or ROOT/'runs/evolution_ledger.jsonl'
    def append(self,kind,status,detail,family='validation_engineering',config=None):
        with self.global_path.open('a+') as global_file:
            fcntl.flock(global_file,fcntl.LOCK_EX);global_file.seek(0);records=[json.loads(line) for line in global_file if line.strip()]
            trial_id=max((r.get('trial_id',0) for r in records),default=0)+1
            signature=hashlib.sha256(json.dumps(config or {},sort_keys=True).encode()).hexdigest();seen=list(dict.fromkeys(r['signature'] for r in records if r.get('family')==family and 'signature' in r and r.get('status')!='BLOCKED_REVISION_LIMIT'))
            revision=seen.index(signature) if signature in seen else len(seen)
            row={'trial_id':trial_id,'timestamp':utcnow(),'source_run':'kaggle_foundation_v2','family':family,'signature':signature,'revision':revision,'kind':kind,'status':status,'detail':detail,'config':config or {}}
            if revision>3:row['status']='BLOCKED_REVISION_LIMIT'
            line=json.dumps(row,ensure_ascii=False)+'\n';global_file.write(line);global_file.flush()
            with self.local.open('a') as local_file:local_file.write(line)
            fcntl.flock(global_file,fcntl.LOCK_UN)
        if revision>3:raise ValueError('revision limit; blocked attempt recorded')
        return row
