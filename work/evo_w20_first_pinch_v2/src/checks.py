"""Byte bindings plus independent semantic checks. No local dependencies."""
import gzip
import hashlib
import io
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
    def finite(token):
        value=float(token)
        require(math.isfinite(value),'nonfinite number')
        return value
    return json.loads(data,object_pairs_hook=obj,parse_constant=reject,parse_float=finite)


DOCUMENTS=('calendar.json','causal_seal.json','coverage.json','flow.json','footer.json',
           'join_seal.json','pilot.json','provenance.json','timing.json')
STREAMS=('clock.jsonl.gz','events.jsonl.gz','map.jsonl.gz','reads.jsonl.gz')
POLICY={
    'algorithm':'SHA-256',
    'document':'Strict JSON, sorted keys, compact UTF-8, one final LF.',
    'stream':'Decode gzip. Apply document rule to each JSONL row in order. Hash concatenated bytes.',
    'numbers':'Binary64 finite .12f, rounded negative zero to positive. Integers and booleans stay distinct.',
    'history':'Retain all fields verbatim in meaning, including historical seal references to v1 originals.',
    'integrity':'Original byte hashes identify v1 files only. They are not v2 semantic digests.',
}


def canonical_records(name,raw):
    """No file access. Each yielded value is one complete semantic hash input record."""
    if name in DOCUMENTS:
        yield normalized(decode(raw.decode('utf-8')))
        return
    require(name in STREAMS,'unknown table')
    count=0
    with gzip.GzipFile(fileobj=io.BytesIO(raw),mode='rb') as stream:
        for line in stream:
            yield normalized(decode(line.decode('utf-8')))
            count+=1
    require(count>0,'empty stream')


def commitment(name,raw):
    digest=hashlib.sha256()
    for record in canonical_records(name,raw):
        digest.update(record)
    return digest.hexdigest()


def check_commitments(values):
    require(type(values) is dict and set(values)==set(DOCUMENTS+STREAMS),'table names')
    for value in values.values():
        require(type(value) is str and len(value)==64 and
                all(c in '0123456789abcdef' for c in value),'digest')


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
    check_commitments(s['commitments'])
    check_commitments(audit['v1_integrity_only'])
    for name in ('timing.json','events.jsonl.gz'):
        require(audit['v1_integrity_only'][name]!=s['commitments'][name],'legacy digest reused')
    require(audit['commitment_policy']==POLICY,'commitment policy')
    require(not semantic_diff([audit['market_reads'],audit['unauthorized_granted']],[0,0]),'no source access')
    for table,key in [('flow.json','annual_cells'),('coverage.json','coverage')]:
        require(sha(normalized(s[key]))==s['commitments'][table],'public component commitment')
    stable=sha(normalized({k:v for k,v in s.items() if k!='commitments'}))
    require(stable==audit['invariants']['summary_excluding_commitments_sha256'],'v1 totals')
    require(not semantic_diff(audit['folds'],s['funnel']),'audit folds')
    scope=decode(blobs['SCOPE.json'])
    require(scope['id']=='W20-REV1' and scope['denied_permissions']['market_reads'] is False,'repair scope')
    require(all(v is False for v in scope['denied_permissions'].values()),'authority')
    require(scope['stop']=='NEXT_NONE' and audit['ledger_changed'] is False,'stop')
    for name,blob in blobs.items():
        if name.endswith('.json'):
            require(normalized(decode(blob))==blob,'noncanonical public document')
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
    # Simultaneously change both private maps, then refresh the byte manifest.
    for name in ('timing.json','events.jsonl.gz'):
        s=decode(blobs['evidence/summary.json'])
        a=decode(blobs['evidence/audit.json'])
        original=a['v1_integrity_only'][name]
        require(original!=s['commitments'][name],'legacy digest reused')
        s['commitments'][name]=a['private_commitments'][name]=original
        rejected({**blobs,'evidence/summary.json':normalized(s),'evidence/audit.json':normalized(a)})
    s=decode(blobs['evidence/summary.json'])
    s['planning']['SE_max']['15']+=2e-12
    rejected({**blobs,'evidence/summary.json':normalized(s)})
