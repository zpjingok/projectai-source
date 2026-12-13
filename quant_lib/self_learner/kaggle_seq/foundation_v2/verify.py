import json,unittest
from .common import OUT,save
from .ledger import Ledger

def main():
    from . import test_repair
    with (OUT/'tests.log').open('w') as log:
        r=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_repair))
    summary={'run':r.testsRun,'passed':r.testsRun-len(r.failures)-len(r.errors)-len(r.skipped),'failures':[(str(t),s) for t,s in r.failures],'errors':[(str(t),s) for t,s in r.errors],'skipped':len(r.skipped)};save('TESTS.json',summary)
    freeze=json.loads((OUT/'protocol_r2/FREEZE.json').read_text());Ledger().append('REPAIR_TESTS','PASS' if r.wasSuccessful() else 'FAIL',{'run':r.testsRun,'passed':summary['passed']},config={'protocol_sha256':freeze['sha256_json'],'task':'v2_statistics_and_adapter_validation'})
    if not r.wasSuccessful():raise SystemExit(1)
if __name__=='__main__':main()
