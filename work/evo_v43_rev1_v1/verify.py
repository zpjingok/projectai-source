"""The verifier and its pins must be authenticated against the issued commit."""
import os
import sys
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(ROOT,'src'))
import audit_hook as g
guard = g.install()
import ast
import hashlib
import re

PINS = {
    "SCOPE.json": "0c04cf347dc76c0d27181b08b3915d0b1cf1a48f7b8662717f9c83cd9f577357",
    "commands.txt": "d8b1673250f097ba327b9e2ca214d12af7b7c54dd409a9b5ffde64df19e0561d",
    "contract/D1_2_1_ANTIGRAVITY.md": "7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7",
    "contract/D1_2_1_CLOSE.md": "1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775",
    "evidence/audit.json": "375b4443ba39f6261a71daa593df6777e1f9d798a0770a9ce8befe8d46647402",
    "evidence/checks.json": "8daa84d3539b8bce51165c42f691e93496649606e34619539243de5f7872267b",
    "src/audit_hook.py": "68577b681b733b130b73756fe1c7c2b822566bbf0d1c5ef64f27e59a0ec957f2",
    "src/checks.py": "57688a3205ae92e9496d3e9a109804c51dc454371622e0e8d886ab30e786fac4",
    "src/fixtures.py": "c0d4e6966040c2c75288797ae10217c6c888f9f66b4dfe04d058e883198f6e26",
    "src/frozen.py": "7c35c8677164b5ba715f5ff1df6d46b2f3ea6a83ebdc0a10e3ca9e4316bffa78",
    "src/run_v43_rev1.py": "aba84d70c6d704727b816706a0747ea84bf52fcbce4ec5abd4487d0beaa04fd2",
    "src/v43_spa_adapter_v2.py": "19ef6f378afdb2bdad9af3f951e7d8305dd44ee48a9722bb7e6b66be60684afb",
    "tests/test_v43.py": "7926353c29970d7671c3c49bdb344311ebbb892d439462ecd4e8dc3550d56664"
}
ALLOWED = set('os sys ast re hashlib datetime math random struct copy json decimal time '
              'resource unittest audit_hook frozen fixtures v43_spa_adapter_v2 checks'.split())


def ensure(ok,reason):
    if not ok:
        raise ValueError(reason)


def scan(path,data):
    text=data.decode('utf-8')
    pattern=(r'/(?:Users|home|private|tmp|Volumes)/|[A-Za-z]:\\|'
             r'-----BEGIN [A-Z ]+KEY-----|(?:gh[pousr]_|github_pat_|sk-)[\w-]{18,}|'
             r'(?i:password|access_token|api_key)\s*[:=]|S-\d{4}\b|'
             r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|\x00')
    ensure(not re.search(pattern,text),'redaction '+path)
    if path.endswith('.py'):
        for node in ast.walk(ast.parse(text,filename=path,feature_version=9)):
            if isinstance(node,ast.Import):
                ensure(all(n.name in ALLOWED for n in node.names),'imports')
            if isinstance(node,ast.ImportFrom):
                ensure(not node.level and node.module in ALLOWED,'imports')
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name):
                ensure(node.func.id not in ('eval','exec','compile','__import__'),'dynamic')


def read_public():
    files={}
    for sub in ('src','contract','tests','evidence'):
        folder=os.path.join(ROOT,sub)
        ensure(not os.path.islink(folder),'directory link')
        ensure({sub+'/'+n for n in os.listdir(folder)}==
               {k for k in g.FILES if k.startswith(sub+'/')},'directory inventory')
    expected={n.split('/')[0] for n in g.FILES}|{g.MANIFEST}
    # The original workspace keeps private controls and delivery objects as siblings.
    if ROOT.endswith(os.path.join('work','evo_v43_rev1_v1')):
        expected.update(('private_local','tmp','AUTHORIZATION.md','PROTOCOL.json',
                         'INPUT_MANIFEST.json','PROTECTED_BEFORE.json','PROTECTED_AFTER.json',
                         'PROTECTED_RECONCILE.json','BUDGET.json','EXPOSURE.json',
                         'FOLD_PROOF.json','INCIDENT.md','ATTEMPT_LEDGER.jsonl',
                         'V43-REV1_REVIEW.zip','REDTEAM_PRIOR_SEAL.json',
                         'INDEPENDENT_REVIEW_LOCAL.md','DELIVERY.json'))
    ensure(set(os.listdir(ROOT))<=expected,'unlisted file')
    for name in g.FILES+(g.MANIFEST,):
        path=os.path.join(ROOT,name)
        ensure(os.path.isfile(path) and not os.path.islink(path),'regular files')
        with open(path,'rb') as f:
            files[name]=f.read()
        scan(name,files[name])
    ensure({k:hashlib.sha256(files[k]).hexdigest() for k in PINS}==PINS,'frozen pins')
    return files


def replay():
    ensure(sys.argv[1:] in (['--public'],['--tamper-test']),'mode')
    files=read_public()
    import checks as c
    import frozen
    index=c.parse(files.pop(g.MANIFEST))
    want={'files':[dict(path=k,**v) for k,v in sorted(c.manifest(files).items())]}
    ensure(not c.semantic_diff(want,index),'inventory mismatch')
    scope=c.parse(files['SCOPE.json'])
    ensure(c.sha(files['SCOPE.json'])==frozen.SCOPE_SHA and scope['parent']==frozen.PARENT
           and [scope['inputs'][os.path.basename(p)] for p in g.EXTERNAL]==frozen.SOURCES
           and all(c.sha(files[p])==h for p,h in scope['contracts'].items()),'scope')
    s=c.parse(files['evidence/summary.json'])
    rebuilt=c.summary(s['mapping_audit']['extraction'])
    c.compare(files,{item['path']:dict(bytes=item['bytes'],sha256=item['sha256'])
                     for item in index['files']},rebuilt)
    ensure(not c.semantic_diff(c.checks(rebuilt),c.parse(files['evidence/checks.json'])),
           'checks')
    a=c.parse(files['evidence/audit.json'])
    ensure(a['inputs']==frozen.SOURCES and a['projection']==frozen.EV_ROOT and
           a['expected_sentinel']==c.sentinel() and not a['science_tickets'] and
           a['protected']['core']==11 and a['protected']['lines']==345 and
           a['protected_equal'] and not a['exceptions'],'audit')
    # Real output bytes, refreshed hashes, unchanged trusted recomputation.
    for path in ('evidence/summary.json','REPORT.md'):
        edited=files.copy()
        if path.endswith('.json'):
            altered=c.parse(files[path])
            altered['spa_regression']['S2']['K']+=1
            edited[path]=c.encode(altered)
        else:
            edited[path]+=b'EDIT'
        c.blocked(lambda:c.compare(edited,c.manifest(edited),rebuilt))
    print('PASS V43-REV1',sys.argv[1],len(rebuilt['tamper_results']),
          'attacks | synthetic only | EV37 HOLD | NEXT_NONE')


if __name__=='__main__':
    replay()
