"""Regenerate public evidence, never import a historical adapter."""
import ast
import copy
import json
import math
import os
import re
from decimal import Decimal, localcontext
import audit_hook as guard
import frozen
from fixtures import fixture
from v43_spa_adapter_v2 import (sha, digest, require, verify_manifest, variance,
                                evaluate_wrc_spa)


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), 'duplicate JSON key')
    return dict(pairs)


def parse(data):
    return json.loads(data, object_pairs_hook=unique)


def semantic_diff(x, y, path='$'):
    if type(x) is not type(y):
        return path
    if isinstance(x, dict):
        if x.keys() != y.keys():
            return path
        for k in x:
            err = semantic_diff(x[k], y[k], path+'.'+k)
            if err:
                return err
    elif isinstance(x, list):
        if len(x) != len(y):
            return path
        for i,(a,b) in enumerate(zip(x,y)):
            err = semantic_diff(a,b,path+'[%d]'%i)
            if err:
                return err
    elif isinstance(x,float):
        if not (math.isfinite(x) and math.isfinite(y) and abs(x-y) <= 1e-12):
            return path
    elif x != y:
        return path
    return None


def partition(data):
    require(digest(data) == frozen.EV_ROOT, 'EV37 extraction')
    cards, groups, families = data
    ids = [i for i,_ in cards]
    grouped = [i for code,members in groups for i in members]
    require(sorted(grouped) == ids == sorted(set(ids)), 'EV37 conservation')
    labels = {i: code for code,members in groups for i in members}
    slots = {'EV34_EV35':['EV34','EV35'],
             'SEC10_6_3_4':['SEC10_6_3','SEC10_6_4'],
             'SEC10_6_1_2':['SEC10_6_1','SEC10_6_2']}
    rows = []
    for card,why in cards:
        for slot in slots.get(card,[card]):
            rows.append(dict(card=card,slot=slot,category=labels[card],basis=why,
                             families=[k for k,v in families if slot in v]))
    names = {r['slot'] for r in rows}
    require(len(names)==len(rows) and all(set(v)<=names for _,v in families),
            'slot overlap or unknown')
    return dict(source_sha256=frozen.SOURCES[:2], extraction=data,
                extraction_sha256=frozen.EV_ROOT, card_count=len(ids),
                slot_count=len(names), slots=rows,
                rule='Split compound card names. Shared Holm slots count once. '
                     'Card exclusion categories do not establish arm completeness.',
                K=None, status='HOLD_MISSING_TRIAL_ARM_INVENTORY')


def reference(x,q):
    # Decimal circular products, independent of the kernel implementation.
    with localcontext() as ctx:
        ctx.prec=45
        n=len(x)
        mu=sum(map(Decimal,x))/n
        a=[Decimal(v)-mu for v in x]
        z=1-Decimal(str(q))
        total=sum(v*v for v in a)/n
        for j in range(1,n):
            circ=sum(v*a[(i+j)%n] for i,v in enumerate(a))
            total+=2*(n-j)*z**j*circ/(n*n)
        return float(total)


def benchmarks():
    results={}
    for case,x,q,target in [
        ('A',[1.]+[0.]*498+[-1.],.1,.0004072),
        ('B',[1.]+[-2./498]*498+[1.],.1,.007353268495669425),
        ('short',[1,2,3,4,5],.1,None),
        ('even',[1,0,0,-1,0,0],.3,None),
        ('iid',[1,2,-2,0],1.,None)]:
        r=variance(x,q)
        ref=reference(x,q)
        require(r['status']=='OK' and abs(r['kernel']-ref)<1e-12
                and abs(r['paired']-ref)<1e-12
                and (target is None or abs(ref-target)<1e-12),case)
        if q==1:
            require(r['kernel']==r['paired']==r['gamma0'],'iid')
        results[case]=dict(r,reference=ref,q=q,T=len(x),target=target)
    for key,x,expected,budget in [
        ('flat',[0.,0.],'OK',1), ('loss',[-1.,-1.],'OK',1),
        ('gain',[1.,1.],'BLOCK_CONSTANT_POSITIVE',1),
        ('near',[1.,1.+1e-14],'HOLD_NEAR_DEGENERATE_VARIANCE',1),
        ('budget',[1.,2.,3.],'HOLD_LAG_BUDGET_INSUFFICIENT',1)]:
        r=variance(x,.1,lag_budget=budget)
        require(r['status']==expected and (expected!='OK' or r['t']==0.),key)
        results[key]=r
    return results


def blocked(call):
    try:
        call()
    except ValueError as exc:
        return 'REJECTED '+str(exc)
    raise RuntimeError('attack admitted')


def attacks():
    results={}
    for name in ('delete_loser','same_count','replace_stream','duplicate_stream',
                 'duplicate_arm','wrong_day','wrong_calendar','arm_count',
                 'trial_count','benchmark','cost','version','disguise_loser',
                 'nan','infinite','length','unknown_trial','caller_root','order'):
        d=fixture('mini')
        s,r=d['streams'],d['mapping']
        if name=='delete_loser':
            del s[1]
            del r[1]
            d['expected_arms']-=1
        elif name=='same_count':
            s[1]['values'][0]=math.nextafter(-2.,0.)
        elif name=='replace_stream':
            s[1]['values']=s[0]['values']
        elif name=='duplicate_stream':
            s[1]['stream_id']=s[0]['stream_id']
        elif name=='duplicate_arm':
            r[1]['arm_id']=r[0]['arm_id']
        elif name=='wrong_day':
            s[0]['dates'].reverse()
        elif name=='wrong_calendar':
            d['calendar'][0]='1999-12-31'
            for t in s:
                t['dates']=d['calendar']
        elif name=='arm_count':
            d['expected_arms']+=1
        elif name=='trial_count':
            d['expected_trials']+=1
        elif name=='benchmark':
            d['benchmark']='other'
        elif name in ('version','cost'):
            s[0][name]='changed'
        elif name=='disguise_loser':
            del s[1]
            r[1].update(stream_id=None,reason=r[-1]['reason'])
        elif name in ('nan','infinite'):
            s[1]['values'][0]=math.nan if name=='nan' else math.inf
        elif name=='length':
            s[1]['values'].pop()
        elif name=='unknown_trial':
            r[-1]['trial_id']='trialY'
        elif name=='caller_root':
            d['root']='forged'
        elif name=='order':
            s.reverse()
        results[name]=blocked(lambda: verify_manifest(d))
    incomplete=fixture('S4a')
    incomplete['mapping']=[]
    results['empty_unproved']=blocked(lambda: evaluate_wrc_spa(incomplete))
    return results


def regression():
    null,edge=fixture('S1'),fixture('S2')
    a=evaluate_wrc_spa(null)
    require(a['max_naive_t']>2.5 and min(a['p_wrc_unstudentized'],
            a['p_wrc_studentized'],a['p_spa_c'])>.1,'S1')
    b=evaluate_wrc_spa(edge)
    u=evaluate_wrc_spa(edge,studentized=False)
    require(b['best']=='true_dominant_edge_00' and b['p_spa_c']<.01
            and b['p_spa_c']<=min(b['p_wrc_studentized'],b['p_wrc_unstudentized'])
            and b['recentered']>=20 and u['p_spa_c']<=u['p_wrc_unstudentized'],'S2')
    null['streams']=[null['streams'][a['best_naive']]]
    deletion=blocked(lambda: evaluate_wrc_spa(null))
    zero=evaluate_wrc_spa(fixture('S4a'))
    positive=evaluate_wrc_spa(fixture('S4b'))
    mini=evaluate_wrc_spa(fixture('mini'))
    require(zero==dict(status='NO_CANDIDATE_SHORT_CIRCUIT',K=0)
            and positive['status']=='BLOCK_CONSTANT_POSITIVE'
            and mini['K']==4 and mini['zero_contributions']==2,'S4')
    return dict(S1=a,S2=b,S2_raw=u,S3=deletion,S4a=zero,S4b=positive,mini=mini,
                static_source=frozen.SOURCES[2],
                change='P55 lag cap loses A tail (0.004). Count-only gate admits '
                       'same-size substitution. Full lags and frozen roots replace both. '
                       'No surrogate p for empty or blocked input. Gaussian draws '
                       'rounded to nine decimals before AR recursion for portable vectors.')


def render(s):
    r=s['spa_regression']
    a=s['mapping_audit']
    v=s['variance_reference']
    return (f"""# V43-REV1 | Synthetic engineering checks only

EV37 covers {a['card_count']} cards and {a['slot_count']} named slots after splitting compound IDs.
The metadata cannot prove complete trial and arm coverage. {a['status']}. K unknown.
No trade series were read. No real inference or promotion is authorized.

|Full lag check|Kernel|Paired|Decimal reference|
|---|---:|---:|---:|
""" + ''.join(f"|{k}|{d['kernel']:.16g}|{d['paired']:.16g}|{d['reference']:.16g}|\n"
             for k,d in sorted(v.items()) if 'reference' in d) +
            f"""
{r['change']}
The zero-mean tail example documents variance error alone.

S1 SPA-c {r['S1']['p_spa_c']:.6f}. S2 SPA-c {r['S2']['p_spa_c']:.6f}.
S3 {r['S3']}. S4 synthetic empty list {r['S4a']['status']}.
S4 positive constant {r['S4b']['status']}. Adversarial cases rejected {len(s['tamper_results'])}.

Public replay verifies the frozen projection and synthetic results. Original source bytes,
private reconciliation, host resources and platform portability require separate review.
NEXT_NONE
""").encode()


def manifest(files):
    return {k:dict(bytes=len(v),sha256=sha(v)) for k,v in files.items()}


def compare(files,index,expected):
    require(not semantic_diff(manifest(files),index),'file manifest')
    actual=parse(files['evidence/summary.json'])
    require(not semantic_diff(expected,actual),'summary mismatch')
    require(render(actual)==files['REPORT.md'],'report mismatch')


def refreshed():
    # Same semantic gates as package replay, with the expected object kept separate.
    original=dict(spa_regression={},marker=0)
    # Use a minimal renderable summary to avoid recursively launching regression.
    original.update(mapping_audit=dict(card_count=1,slot_count=1,status='HOLD'),
                    variance_reference={},tamper_results={},
                    spa_regression=dict(change='',S1=dict(p_spa_c=.2),S2=dict(p_spa_c=.3),
                                        S3='',S4a=dict(status=''),S4b=dict(status='')))
    out={}
    for name in ('summary','report'):
        mutant=copy.deepcopy(original)
        if name=='summary':
            mutant['spa_regression']['S1']['p_spa_c']=.9
        files={'evidence/summary.json':encode(mutant),
               'REPORT.md':render(mutant)+(b'edit' if name=='report' else b'')}
        out['rehash_'+name]=blocked(lambda:compare(files,manifest(files),original))
    return out


def summary(projection):
    return dict(variance_reference=benchmarks(), mapping_audit=partition(projection),
                stream_manifest={n:verify_manifest(fixture(n)) for n in frozen.ROOTS},
                spa_regression=regression(),tamper_results=dict(attacks(),**refreshed()))


def sentinel():
    box=os.path.join(guard.HOSTS[0],'repo','box')
    g=guard.SandboxAuditGuard(box,os.path.dirname(box),True)
    answer=[]
    for path in (os.path.join(box,'REPORT.md'),os.path.join(g.repo,'other'),
                 os.path.join(guard.HOSTS[0],'outside')):
        answer.append(g.classify(path,True))
    require(answer==['ALLOW_OUTPUT','WRITE_OUTSIDE_SANDBOX','HOST_TMP_BLOCKED'],
            'priority')
    return answer


def checks(s):
    return dict(attacks=len(s['tamper_results']),sentinel=sentinel(),
                cards=sum(len(g[1]) for g in s['mapping_audit']['extraction'][1]),
                T500_lags=s['variance_reference']['A']['lags'],
                regression=['S1','S2','S3','S4'],stop='NEXT_NONE')
