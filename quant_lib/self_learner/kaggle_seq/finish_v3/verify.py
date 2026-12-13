"""Only read-only/synthetic tests; never call old verify/report writers."""
import unittest
from .common import OUT,save,snapshot

def main():
    before=snapshot();results={}
    with (OUT/'tests.log').open('x') as log:
        for name in ('quant_lib.self_learner.kaggle_seq.finish_v2.test_finish','quant_lib.self_learner.kaggle_seq.test_batch0','quant_lib.self_learner.kaggle_seq.finish_v3.test_repair'):
            suite=unittest.defaultTestLoader.loadTestsFromName(name);r=unittest.TextTestRunner(stream=log,verbosity=2).run(suite);results[name]={'run':r.testsRun,'passed':r.testsRun-len(r.failures)-len(r.errors)-len(r.skipped),'failed':len(r.failures),'errors':len(r.errors),'skipped':len(r.skipped)}
    save('tests.json',results);assert snapshot()==before
    if any(v['failed'] or v['errors'] for v in results.values()):raise SystemExit(1)
if __name__=='__main__':main()
