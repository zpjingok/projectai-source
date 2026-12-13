import contextlib,unittest
from .common import OUT,save

def main():
    outputs={}
    with (OUT/'tests.log').open('w') as log:
        for name in ('quant_lib.self_learner.kaggle_seq.finish_v2.test_finish','quant_lib.self_learner.kaggle_seq.test_batch0'):
            suite=unittest.defaultTestLoader.loadTestsFromName(name);result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
            outputs[name]={'run':result.testsRun,'passed':result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),'failures':[str(t) for t,_ in result.failures],'errors':[str(t) for t,_ in result.errors],'skipped':len(result.skipped)}
    save('tests.json',outputs)
    if any(r['errors'] or r['failures'] for r in outputs.values()):raise SystemExit(1)
if __name__=='__main__':main()
