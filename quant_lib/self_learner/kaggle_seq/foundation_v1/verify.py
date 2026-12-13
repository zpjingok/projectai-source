import unittest
from .common import OUT,save

def main():
    from . import test_foundation
    with (OUT/'tests.log').open('w') as log:
        result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_foundation))
    save('TESTS.json',{'run':result.testsRun,'passed':result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),'failures':[(str(t),message) for t,message in result.failures],'errors':[(str(t),message) for t,message in result.errors],'skipped':len(result.skipped)})
    if not result.wasSuccessful():raise SystemExit(1)
if __name__=='__main__':main()
