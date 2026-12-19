import unittest,time,json,sys,os
from pathlib import Path
from test_process import Fixture,recv,send
from identity import provision,new_id
from virtual_port import frame

def rpc(s,**q):
    send(s,**q)
    r=recv(s)['status']
    return recv(s)['status'] if r=='queued' else r

def write(s,rid='a',data=b'hi',g=1):
    return rpc(s,id=rid,hex=data.hex(),generation=g,until_ns=time.monotonic_ns()+5000000000)

def control(x,p,op='status',g=1):
    return rpc(x[-1],device=p['device'],op=op,generation=g)

@unittest.skipUnless(sys.platform.startswith('linux'),'private PTY')
class Managed(unittest.TestCase):
    def setUp(self):
        self.f=Fixture(self)
        self.cfg=provision(self.f.folder,((4,2),(6,1),(6,3)),16)
        self.a,self.b,self.c=self.cfg['ports']

    def save(self):
        Path(self.f.folder,'bindings.json').write_text(json.dumps(self.cfg))

    def test_reorder(self):
        p,_,x=self.f.start()
        old=self.f.instance
        self.assertEqual(write(x[0]),'sent')
        self.assertEqual(control(x,self.a,'pause')['phase'],'paused')
        p.kill(); p.wait()
        self.cfg['order'].reverse()
        self.save()
        _,_,y=self.f.start()
        self.assertNotEqual(self.f.instance,old)
        self.assertEqual(control(y,self.a)['used'],2)
        self.assertEqual(write(y[2],g=2),'paused')
        self.assertEqual(write(y[0],data=b'new'),'sent')
        self.assertEqual(control(y,self.a,'resume',2)['generation'],3)
        self.assertEqual(write(y[2],g=3),'sent')
        self.assertEqual(control(y,self.a)['operations'],1)
        self.f.verify(frame(0,b'hi')+frame(2,b'new'))

    def test_budget(self):
        _,_,x=self.f.start()
        self.assertEqual(write(x[0],data=b'1234'),'sent')
        self.assertEqual(write(x[0],data=b'1234'),'sent')
        self.assertEqual(write(x[0],'two',b'x'),'quota')
        self.assertEqual(write(x[1]),'sent')
        self.assertEqual(write(x[1],'two'),'quota')
        self.assertEqual(control(x,self.b,'restart')['generation'],2)
        self.assertEqual(write(x[1],'two',g=2),'quota')
        self.assertEqual(write(x[2]),'sent')
        self.f.verify(frame(0,b'1234')+frame(1,b'hi')+frame(2,b'hi'))

    def test_independent(self):
        p,_,x=self.f.start()
        self.assertEqual(control(x,self.a,'stop')['phase'],'stopped')
        self.assertEqual(control(x,self.a,'start',1),'stale')
        self.assertEqual(write(x[0],g=2),'stopped')
        self.assertEqual(write(x[1]),'sent')
        self.assertEqual(control(x,self.a,'start',2)['generation'],3)
        self.assertEqual(write(x[0]),'stale')
        self.assertEqual(write(x[0],g=3),'sent')
        self.assertEqual(control(x,self.a,'stop',3)['generation'],4)
        self.assertEqual(control(x,self.a,'retire',4)['phase'],'retired')
        self.assertEqual(control(x,self.a,'start',5),'invalid')
        self.assertEqual(write(x[2]),'sent')
        self.assertIsNone(p.poll())
        self.f.verify(frame(1,b'hi')+frame(0,b'hi')+frame(2,b'hi'))

    def test_rebinding(self):
        p,_,x=self.f.start()
        p.kill(); p.wait()
        for k in ('owner','backend'):
            old=self.cfg[k]
            self.cfg[k]=new_id()
            self.save()
            self.f.start(expected='incompatible')
            self.cfg[k]=old
        self.a['device']=new_id()
        self.save()
        self.f.start(expected='incompatible')

    def test_unknown(self):
        p,_,x=self.f.start('after')
        with self.assertRaises(EOFError): write(x[0])
        self.assertEqual(p.wait(),75)
        _,_,y=self.f.start()
        self.assertEqual(control(y,self.a)['used'],2)
        self.assertEqual(write(y[0]),'unknown')
        self.assertEqual(write(y[1]),'reconcile')
        self.f.verify(frame(0,b'hi'))

    def test_oversubscription(self):
        self.cfg['total']=15
        self.save()
        self.f.start(expected='incompatible')

    def test_shared_journal(self):
        self.f.start()
        other=Fixture(self)
        other.folder=self.f.folder
        other.start(expected='owned')

    def test_control_separation(self):
        _,_,x=self.f.start()
        self.assertEqual(rpc(x[0],op='stop',device=self.b['device'],generation=1),'invalid')
        self.assertEqual(control(x,self.b)['phase'],'running')
        self.assertEqual(write(x[-1]),'invalid')
        self.assertEqual(control(x,self.a)['used'],0)
