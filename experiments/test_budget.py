import json,sqlite3,unittest,time,sys
from pathlib import Path
from budget import setup,debit,S,validate

class Budget(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        setup(self.db)

    def test_exact(self):
        p={'d':{'bytes':[3,5],'ops':[2,2]}}
        self.assertEqual(debit(self.db,p,5,0),('admitted',0))
        self.assertEqual(debit(self.db,p,1,333333333),('throttled',1))
        self.assertEqual(debit(self.db,p,1,333333334),('admitted',0))
        self.assertEqual(debit(self.db,p,6,S),('oversize',0))
        self.assertEqual(debit(self.db,p,5,100*S),('admitted',0))
        self.assertEqual(debit(self.db,p,1,100*S),('throttled',333333334))
        self.assertEqual(debit(self.db,p,1,0)[0],'clock_hold')
        self.assertEqual(debit(self.db,p,1,101*S,'different')[0],'clock_hold')

    def test_parent(self):
        root={'bytes':[3,6],'ops':[1,1]}
        leaf={'bytes':[2,5],'ops':[2,2]}
        a={'a':leaf,'root':root}
        b={'b':leaf,'root':root}
        self.assertEqual(debit(self.db,a,3,0)[0],'admitted')
        self.assertEqual(debit(self.db,b,3,0),('throttled',S))
        self.assertEqual(self.db.execute("select count(*) from buckets where scope='b'").fetchone()[0],0)
        self.assertEqual(debit(self.db,b,5,S)[0],'admitted')
        self.assertEqual(debit(self.db,a,4,2*S)[0],'admitted')

    def test_invalid(self):
        for v in (True,0,-1,1.1,2**31):
            with self.assertRaises(ValueError):validate({'bytes':[v,8],'ops':[1,2]})

    def test_rollback(self):
        with self.assertRaises(RuntimeError):
            with self.db:
                debit(self.db,{'dev':{'bytes':[2,2],'ops':[1,1]}},2,0)
                raise RuntimeError
        self.assertEqual(self.db.execute('select count(*) from buckets').fetchone()[0],0)

@unittest.skipUnless(sys.platform.startswith('linux'),'PTY')
class LiveBudget(unittest.TestCase):
    def test_replacement(self):
        from test_managed import Fixture,provision,write,frame,control
        f=Fixture(self)
        cfg=provision(f.folder)
        cfg['renew']=dict(parent=dict(bytes=[8,16],ops=[4,4]),device=dict(bytes=[4,8],ops=[1,1]))
        Path(f.folder,'bindings.json').write_text(json.dumps(cfg))
        p,_,x=f.start()
        body=b'abcd'
        self.assertEqual(write(x[0],'first',body),'sent')
        self.assertEqual(write(x[0],'first',body),'sent')
        self.assertEqual(write(x[0],'second',body),'throttled')
        self.assertEqual(write(x[1],'first',body),'sent')
        self.assertEqual(write(x[2],'first',body),'throttled')
        p.kill();p.wait()
        _,_,x=f.start()
        self.assertEqual(write(x[0],'second',body),'throttled')
        time.sleep(2.05)
        self.assertEqual(write(x[0],'second',body),'sent')
        self.assertEqual(control(x,cfg['ports'][0])['operations'],2)
        f.verify(frame(0,body)+frame(1,body)+frame(0,body))
