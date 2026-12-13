"""Read-only original29 and new r3 tests; logs only in newrun."""
import unittest
from .common import OUT,save
from .ledger import append

def main():
    result={}
    with (OUT/'tests.log').open('w') as log:
        for module in ('quant_lib.self_learner.kaggle_seq.foundation_v2.test_repair','quant_lib.self_learner.kaggle_seq.foundation_r3.test_amendment'):
            suite=unittest.defaultTestLoader.loadTestsFromName(module);r=unittest.TextTestRunner(stream=log,verbosity=2).run(suite);result[module]={'run':r.testsRun,'passed':r.testsRun-len(r.failures)-len(r.errors)-len(r.skipped),'failures':[(str(t),s) for t,s in r.failures],'errors':[(str(t),s) for t,s in r.errors],'skipped':len(r.skipped)}
    save('TESTS.json',result);okay=all(not r['failures'] and not r['errors'] for r in result.values());append('ORIGINAL29_AND_R3_TESTS','PASS' if okay else 'FAIL',{'groups':{k:{'run':v['run'],'passed':v['passed']} for k,v in result.items()}})
    if not okay:raise SystemExit(1)
if __name__=='__main__':main()
