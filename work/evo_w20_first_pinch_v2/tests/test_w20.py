import os
import sys
import unittest

HERE=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,HERE)
from src.pinch import Rolling, State, speed, SPEED, LO, HI, mirror, diagnostics, coverage, position_left, unique


def step(roll,i,row):
    return roll.push(LO+i*3600, **dict(zip(('open','high','low','close'),row)))


def replay(bars,side=1,scale=1):
    roll=Rolling()
    state=State()
    out=[]
    prev=None
    for i,b in enumerate(bars):
        cur=step(roll,i,tuple(scale*x for x in b))
        if cur:
            if state.step(side*cur[0],side*cur[1])[0]=='trigger':
                out.append((i,diagnostics(prev,cur,side)))
        prev=cur
    return out


def example():
    close=[100000+i*i for i in range(80)]+[105000]*5
    return [(x-1,x+3,x-2,x) for x in close]


class W20(unittest.TestCase):
    def test_transition(self):
        def run(g, broken=False, gap=False):
            st=State()
            hits=[]
            for i,x in enumerate(g,1):
                if gap and i==4:
                    self.assertEqual(st.reset(),1)
                what,_=st.step(x,0 if broken and i==4 else 1)
                if what in ('arm','trigger','break_cancel'):
                    hits.append((i,what))
            return hits
        self.assertEqual(run([1,2,3,3,2,4,5,4]),[(3,'arm'),(5,'trigger')])
        self.assertEqual(run([1,2,3,2,0,1,2,3,2]),[(3,'arm'),(4,'trigger'),(8,'arm'),(9,'trigger')])
        self.assertEqual(run([1,2,3,2],True),[(3,'arm'),(4,'break_cancel')])
        self.assertEqual(run([1,2,3,2],False,True),[(3,'arm')])
        pairs=[(1,1),(2,1),(3,1),(3,2),(4,2)]
        self.assertLess(pairs[3][0]/pairs[3][1],pairs[2][0]/pairs[2][1])
        self.assertEqual(run([g for g,a in pairs]),[(3,'arm')])
        for pair,want in zip(((1,2),(-2,-1),(0,1)),SPEED):
            self.assertLess(pair[0],pair[1])
            self.assertEqual(speed(*pair),want)

    def test_prefix(self):
        bars=example()
        r=Rolling()
        cs=[]
        trs=[]
        for i,b in enumerate(bars):
            o,h,l,c=b
            if cs:
                trs.append(max(h-l,abs(h-cs[-1]),abs(l-cs[-1])))
            cs.append(c)
            val=step(r,i,b)
            if i<34:
                self.assertIsNone(val)
                continue
            x,y,z=(sum(cs[-n:]) for n in (10,20,35))
            dx=[c-cs[-n-1] if i>=n else None for n in (10,20,35)]
            self.assertEqual(val,(2*x-y,7*y-4*z,*dx,sum(trs[-60:]) if i>=60 else None))
        self.assertEqual(x,105000*5+sum(100000+i*i for i in range(75,80)))

    def test_future_mirror_and_position(self):
        bars=example()
        base=replay(bars)
        self.assertTrue(base)
        j=base[0][0]
        bars=bars[:j+1]
        reference=replay(bars)
        self.assertEqual(reference,replay([mirror(b,bars[-1][-1]) for b in bars],-1))
        self.assertEqual(reference,replay(bars,1,10))
        for x in [200000,50000]:
            suffix=[(x,x,x,x)]*36
            self.assertEqual(reference,[item for item in replay(bars+suffix) if item[0]<=j])
        ts=[LO+i*3600 for i in range(j+37)]
        self.assertEqual(coverage(ts,j,HI),(True,True))
        self.assertEqual(coverage(ts,j,ts[j+36]),(True,False))
        self.assertEqual(coverage(ts[:j+1],j,HI),(False,False))
        for key in [(j,1),(j,-1)]:
            events=[(key,ts[j])]
            for val in ['FLAT','OPEN','UNKNOWN']:
                snapshots={} if val=='UNKNOWN' else {(key,ts[j]):val}
                snapshots[key,ts[j+1]]='FUTURE'
                self.assertEqual(position_left(events,snapshots),[(key,val)])

    def test_reject(self):
        r=Rolling()
        row=dict(open=1,high=2,low=1,close=2)
        with self.assertRaises(ValueError):
            r.push(HI,**row)
        with self.assertRaises(ValueError):
            r.push(LO,**row,future_return=1)
        with self.assertRaises(ValueError):
            unique({'key'},'key')
        with self.assertRaises(ValueError):
            State().step(0.1,1)
        with self.assertRaises(ValueError):
            mirror((5,8,4,5),3)

    def test_causal_rows(self):
        from src.census import Census
        bars=example()
        def feed(active):
            rows=[]
            c=Census(['TEST'],{'source_hash':'synthetic','model_version':'fixture'},rows.append)
            c.symbol('TEST')
            c.segment('C1',None)
            for i,row in enumerate(bars):
                t=LO+i*3600
                c.advance(t,t+3600,row,i>=active,'id')
            c.end_symbol()
            return rows
        rows=feed(0)
        self.assertEqual(len(rows),2)
        self.assertIsNone(rows[0]['t_confirm'])
        self.assertEqual(rows[1]['parent_event_id'],rows[0]['event_id'])
        self.assertGreater(rows[1]['available_at'],rows[0]['available_at'])
        self.assertEqual(feed(79),[])

    def test_types(self):
        from src.checks import semantic_diff, normalized, decode
        self.assertTrue(semantic_diff(True,1))
        self.assertTrue(semantic_diff(False,0))
        self.assertTrue(semantic_diff(1.0,1))
        self.assertTrue(semantic_diff([0.0],[2e-12]))
        self.assertFalse(semantic_diff(0.0,1e-12))
        self.assertEqual(normalized(-0.0),b'0.000000000000\n')
        for bad in [float('nan'), float('inf'),float('-inf')]:
            with self.assertRaises(ValueError):
                normalized(bad)
        with self.assertRaises(ValueError):
            decode(b'{"a":1,"a":2}')

    def test_offline_policy(self):
        from src.guard import SandboxAuditGuard
        # Exercise policy without installing an irreversible second process hook.
        g=object.__new__(SandboxAuditGuard)
        g.repo=None
        g.box=os.path.realpath('/tmp/nested/replay')
        g.strict=False
        g.counts={}
        g.files=set()
        g.rejected=[]
        g.no_read=set()
        g.phase='test'
        g.check(g.box+'/REPORT.md')
        with self.assertRaisesRegex(PermissionError,'HOST_TMP_BLOCKED'):
            g.check('/tmp/forbidden')
        with self.assertRaisesRegex(PermissionError,'UNLISTED'):
            g.check('/W20_UNKNOWN')
        with self.assertRaises(PermissionError):
            g.check(g.box+'/../escape')
        with self.assertRaises(PermissionError):
            g.audit('subprocess.Popen',())

    def test_boundaries(self):
        from src.folds import classify,eligible
        from src.summary import scenario
        self.assertEqual(scenario(199)['feasible'],[])
        self.assertEqual(scenario(200)['feasible'],[0.5,0.5])
        b=classify(True,LO,LO+366*86400,'roll',2016,'train')
        self.assertEqual(b,'buffer_cross_year')
        self.assertTrue(eligible(b,'validation'))
        self.assertFalse(eligible(b,'train'))
