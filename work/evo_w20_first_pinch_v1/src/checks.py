"""Byte bindings plus independent semantic checks. No local dependencies."""
import hashlib
import json
import math
from .pinch import require
from .summary import reduce, render


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    if type(value) is float:
        require(math.isfinite(value),'nonfinite number')
        rounded=format(value,'.12f')
        if rounded=='-0.000000000000':
            rounded='0.000000000000'
        return rounded
    if type(value) is list:
        return '['+','.join(canonical(v) for v in value)+']'
    if type(value) is dict:
        require(all(type(k) is str for k in value),'keys')
        return '{'+','.join(canonical(k)+':'+canonical(value[k]) for k in sorted(value))+'}'
    require(type(value) in (str,int,bool,type(None)),'scalar')
    return json.dumps(value,ensure_ascii=False,allow_nan=False)


def normalized(value):
    return (canonical(value)+'\n').encode('utf8')


def decode(data):
    def obj(pairs):
        result=dict(pairs)
        require(len(result)==len(pairs),'duplicate key')
        return result
    def reject(v):
        raise ValueError(v)
    return json.loads(data,object_pairs_hook=obj,parse_constant=reject)


def semantic_diff(x,y):
    if type(x) is not type(y):
        return True
    if type(x) is dict:
        return x.keys()!=y.keys() or any(semantic_diff(x[k],y[k]) for k in x)
    if type(x) is list:
        return len(x)!=len(y) or any(semantic_diff(a,b) for a,b in zip(x,y))
    if type(x) is float:
        return not (math.isfinite(x) and math.isfinite(y) and abs(x-y)<=1e-12)
    return x!=y


def validate_summary(summary):
    expected=reduce(summary['annual_cells'],summary['coverage'],summary['commitments'])
    require(not semantic_diff(expected,summary),'summary differs from component totals')


def manifest(blobs):
    return {'files':[dict(path=k,bytes=len(v),sha256=sha(v)) for k,v in sorted(blobs.items())]}


def validate(blobs,listing):
    from .binding import DIGESTS
    require(not semantic_diff(listing,manifest(blobs)),'manifest')
    s=decode(blobs['evidence/summary.json'])
    validate_summary(s)
    require(blobs['REPORT.md']==render(s),'report rendering')
    audit=decode(blobs['evidence/audit.json'])
    require(not semantic_diff(audit['private_commitments'],s['commitments']),'private seal')
    require(not semantic_diff(audit['folds'],s['funnel']),'audit folds')
    scope=decode(blobs['SCOPE.json'])
    require(all(v is False for v in scope['denied_permissions'].values()),'authority')
    require(scope['stop']=='NEXT_NONE' and audit['ledger_changed'] is False,'stop')
    require(not semantic_diff({k:sha(blobs[k]) for k in DIGESTS},DIGESTS),'fixed evidence binding')
    return s


def tamper(blobs):
    def rejected(copy):
        try:
            validate(copy,manifest(copy))
        except ValueError:
            return
        raise AssertionError('rebuilt manifest bypass')
    for branch,field,val in [('funnel','N_fold',-1),('counts','arm',100),
                             ('counts','repeat',False),('diagnostics','both_positive',123)]:
        s=decode(blobs['evidence/summary.json'])
        if branch=='funnel':
            s[branch]['inventory']['directions'][field]=val
        elif branch=='counts':
            s['w20_state_counts']['inventory'][branch][field]=val
        else:
            s['annual_cells']['CZCE.OI|+1|2016'][branch][field]=val
        rejected({**blobs,'evidence/summary.json':normalized(s)})
    rejected({**blobs,'REPORT.md':blobs['REPORT.md']+b'!'})
