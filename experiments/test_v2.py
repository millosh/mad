import tempfile, unittest, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from attention import Interface
from owner import Owner
from mesh import replay

def msg(op='reserve',rid='r',k=1,d=10):
    return dict(schema=2,op=op,id=rid,slots=k,deadline=d)

class ContractTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'state.db'
        self.o=Owner(self.path,2)
        self.addCleanup(lambda:self.o.close())
        self.o.grant('A',2,5)
        self.o.grant('B',2,20)

    def restart(self):
        self.o.close()
        self.o=Owner(self.path,2)

    def test_lost_receipts(self):
        self.o.request(1,'A',msg())
        self.restart()
        self.assertEqual(self.o.request(1,'A',msg()),'pending')
        self.assertEqual(self.o.request(2,'A',msg('commit')),'active')
        self.restart()
        self.assertEqual(self.o.request(2,'A',msg('commit')),'active')
        self.assertEqual(self.o.request(2,'A',msg(k=2)),'conflict')
        self.assertEqual(self.o.request(2,'B',msg('status')),'missing')
        self.assertEqual(self.o.request(2,'B',msg()),'pending')
        self.assertEqual(self.o.used(),2)
        self.assertEqual(self.o.request(5,'A',msg('status')),'expired')
        self.assertEqual(self.o.used(),1)
        self.assertEqual(self.o.request(6,'B',msg('release')),'released')
        self.assertEqual(self.o.request(7,'B',msg('commit')),'released')
        self.assertEqual(self.o.used(),0)

    def test_expiry(self):
        self.assertEqual(self.o.request(1,'A',msg()),'pending')
        self.assertEqual(self.o.request(5,'A',msg('commit')),'expired')
        self.assertEqual(self.o.request(5,'A',msg(rid='new')),'denied')
        self.assertEqual(self.o.request(5,'B',msg(d=5)),'expired')
        self.assertEqual(self.o.request(6,'B',msg(k=3,rid='x')),'denied')
        self.assertEqual(self.o.used(),0)
        self.restart()
        with self.assertRaisesRegex(ValueError,'rollback'):
            self.o.request(4,'A',msg())

    def test_concurrent(self):
        barrier=threading.Barrier(2,timeout=5)
        def client(who):
            owner=Owner(self.path,2)
            try:
                barrier.wait()
                return owner.request(1,who,msg(k=2))
            finally: owner.close()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(client,'AB')),['busy','pending'])
        self.assertEqual(self.o.used(),2)

    def test_attention(self):
        key=('operator','disk:42','restore')
        args=dict(reachable=True,available=True,authorized=False,deadline=8)
        ui=Interface(self.path)
        for flag in ['available','reachable']:
            self.assertEqual(ui.report(key,1,**{**args,flag:False}),'deferred')
        self.assertEqual(ui.report(key,2,**{**args,'authorized':True}),'covered')
        self.assertEqual(ui.count(),0)
        self.assertEqual(ui.report(key,3,**args),'prompt')
        ui.close()
        ui=Interface(self.path)
        try:
            for _ in range(9):
                self.assertEqual(ui.report(key,4,**args),'duplicate')
            self.assertEqual(ui.effort(2,5),(2,5))
            self.assertEqual(ui.report(('operator','disk:42','replace'),5,**args),'prompt')
            self.assertEqual(ui.report(key,8,**args),'expired')
            self.assertEqual(ui.count(),2)
        finally: ui.close()

    def test_mesh(self):
        for d in (0,1,3):
            for split in (True,False):
                r=replay(100,d,split,'offers')
                self.assertLessEqual(r['peak'],40)
                self.assertGreater(r['stale'],0)
        self.assertGreater(replay(100,1,True,'offers')['blocked'],0)
        a,b=[replay(1000,0,False,p) for p in ('home','offers')]
        self.assertEqual(a['completed'],b['completed'])
        self.assertEqual(b['remote'],533)

    def test_spill(self):
        a=replay(100,1,False,'spill')
        b=replay(100,1,True,'spill')
        self.assertGreater(a['remote'],0)
        self.assertGreater(b['blocked'],0)
        self.assertEqual(a['peak'],40)
