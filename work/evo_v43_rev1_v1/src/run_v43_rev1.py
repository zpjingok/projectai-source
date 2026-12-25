"""Local construction only. No external paths used by public replay."""
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import audit_hook

if __name__ == '__main__':
    guard=audit_hook.install(local=True)
    import time
    import resource
    start=time.monotonic()
    import checks as c
    import frozen

    def read(path):
        with open(path,'rb') as f:
            return f.read()

    def save(name,data):
        with open(os.path.join(audit_hook.ROOT,name),'xb') as f:
            f.write(data)

    inputs=[read(os.path.join(audit_hook.BASE,f)) for f in audit_hook.EXTERNAL]
    c.require([c.sha(raw) for raw in inputs]==frozen.SOURCES,'source drift')
    a,b=map(c.parse,inputs[:2])
    c.require(a['protocol_id']==b['protocol_id'] and
              len(a['cards'])==a['master_card_registry_count'] and
              b['statutory_exclusion_invariants']['all_non_equity_cards_accounted']
              and all(label.encode() in inputs[2] for label in ('S1','S2','S3','S4')),
              'metadata versions or static spec')
    projection=[sorted([[x['card_id'],x['disposition_code']] for x in a['cards']]),
                sorted([[x['category_id'],sorted(x['cards'])]
                        for x in b['statutory_exclusion_categories']]),
                sorted([[k,sorted(v['slots'])] for k,v in a['reconciled_holm_families'].items()])]
    s=c.summary(projection)
    checks=c.checks(s)
    save('evidence/summary.json',c.encode(s))
    save('evidence/checks.json',c.encode(checks))
    save('REPORT.md',c.render(c.parse(read(os.path.join(audit_hook.ROOT,'evidence/summary.json')))))
    audit=dict(inputs=frozen.SOURCES, environment=sys.version.split()[0],
               folds='N/A synthetic only', science_tickets=0, gpu=0,
               projection=frozen.EV_ROOT, expected_sentinel=checks['sentinel'],
               stage_access_before_audit_write=dict(freeze=frozen.FREEZE_COUNTS,
                   pilot=dict(ALLOW_PACKAGE=3,ALLOW_STDLIB=14,DENY_CACHE=3,DENY_ENTROPY=1),
                   construction=guard.counts.copy()),
               optional_runtime_denials='cache and entropy fallback, no data read',
               wall_ms=int((time.monotonic()-start)*1000),
               cpu_ms=int(time.process_time()*1000),
               peak_rss_native=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               system=sys.platform, exceptions=[],
               unverified=['real stream wiring','Linux temp replay','real trial arm completeness'])
    print(c.encode(audit).decode())
    save('evidence/audit.json',c.encode(audit))
