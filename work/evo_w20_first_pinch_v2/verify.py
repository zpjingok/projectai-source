"""Standalone signed-scope replay. Current-directory independent."""
import os
import sys

BOX=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,BOX)
from src.guard import SandboxAuditGuard
GUARD=SandboxAuditGuard(BOX,local=False)
GUARD.probes()
import io
import unittest
from src.pinch import require
from src.checks import decode, normalized, validate, tamper

FILES=('SCOPE.json','REPORT.md','commands.txt','verify.py',
       'contract/D1_2_1_CLOSE.md','contract/D1_2_1_ANTIGRAVITY.md',
       'src/guard.py','src/pinch.py','src/census.py','src/folds.py','src/summary.py',
       'src/checks.py','src/binding.py','tests/test_w20.py','tests/test_canonical.py',
       'evidence/summary.json','evidence/checks.json','evidence/audit.json')
LISTING='ARTIFACT_MANIFEST.json'


def main():
    require(sys.argv[1:] in (['--public'],['--tamper-test']),'mode')
    require(GUARD.repo is None and len([a for a in GUARD.rejected if a[0]=='sentinel'])==7,'guard')
    def full(k):
        return os.path.join(BOX,k)
    GUARD.read={full(k) for k in FILES+(LISTING,)}
    GUARD.dirs={BOX,full('src'),full('contract'),full('evidence'),full('tests')}
    GUARD.strict=True
    GUARD.phase='replay'
    for folder in GUARD.dirs:
        require(os.path.realpath(folder)==folder,'link')
        names={os.path.basename(p) for p in GUARD.read|GUARD.dirs if os.path.dirname(p)==folder}
        actual=set(os.listdir(folder))
        if folder==BOX and os.path.basename(BOX)=='evo_w20_first_pinch_v2':
            # Allow only known companions outside the archive in the in-place tree.
            extras={'W20-REV1_REVIEW.zip','REDTEAM_PRIOR_SEAL.json','DELIVERY.json',
                    'INDEPENDENT_REVIEW_LOCAL.md'}
            if 'private_local' in actual:
                extras.update({'private_local','tmp','AUTHORIZATION.md','PROTOCOL.json',
                    'INPUT_MANIFEST.json','PROTECTED_BEFORE.json','PROTECTED_AFTER.json',
                    'PROTECTED_RECONCILE.json','ATTEMPT_LEDGER.jsonl','BUDGET.json',
                    'EXPOSURE.json','FOLD_PROOF.json','INCIDENT.md'})
            require(names<=actual<=names|extras,'missing or unexpected files')
        else:
            require(names==actual,'unexpected files')
    def load(k):
        with open(full(k),'rb') as file:
            return file.read()
    blobs={k:load(k) for k in FILES}
    listing=load(LISTING)
    validate(blobs,decode(listing))
    require(normalized(decode(listing))==listing,'noncanonical manifest')
    suite=unittest.defaultTestLoader.discover(full('tests'))
    out=io.StringIO()
    result=unittest.TextTestRunner(stream=out).run(suite)
    if not result.wasSuccessful():
        raise AssertionError(out.getvalue())
    require(result.testsRun==12,'test count')
    tamper(blobs)
    require(not [entry for entry in GUARD.rejected[7:] if '__pycache__' not in entry[2] and entry[2]!='/dev/urandom'],'unexpected denial')
    print('W20-REV1',sys.argv[1],'PASS | 12 synthetic tests | 8 rebuilt-manifest attacks blocked | NEXT_NONE')


if __name__=='__main__':
    main()
