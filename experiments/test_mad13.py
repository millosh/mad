import copy
import tempfile
import unittest
from pathlib import Path
from ancestry import View,produce,verify_chain
from market import Provider,Wallet,validate_offer
from portable import step
from fault_domains import cases


class Ancestry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.home=Path(tmp.name)
        cls.anchor,cls.chain,cls.keys=produce(cls.home,4)
        cls.root=verify_chain(cls.anchor,cls.chain)[0]

    def test_lineage(self):
        v=View(self.home/'tip',self.anchor)
        v.learn(self.chain[:1])
        v.close()
        v=View(self.home/'tip',self.anchor)
        self.addCleanup(v.close)
        self.assertEqual(v.learn(self.chain),self.root)
        with self.assertRaises(ValueError):
            v.learn(self.chain[:-1])
        with self.assertRaises(ValueError):
            View(self.home/'tip',dict(self.anchor,run='other'))
        other=copy.deepcopy(self.chain)
        for package,acks in other:
            del package[1]['A']
            del acks['C']
        self.assertEqual(v.learn(other),self.root)

    def test_wrong_history(self):
        for chain in (self.chain[1:],self.chain[:1]+self.chain[2:],self.chain+self.chain[-1:]):
            with self.assertRaises(ValueError):
                verify_chain(self.anchor,chain)
        broken=copy.deepcopy(self.chain)
        broken[1][0][0]['snapshot']='unrelated'
        with self.assertRaises(ValueError):
            verify_chain(self.anchor,broken)
        broken=copy.deepcopy(self.chain)
        broken[-1][1].pop('A')
        broken[-1][1].pop('B')
        with self.assertRaises(ValueError):
            verify_chain(self.anchor,broken)

    def books(self):
        a=Provider(':memory:',self.root,'A',self.keys['A'],1,3)
        c=Wallet(':memory:',self.root,'C',self.keys['C'],12)
        self.addCleanup(a.close)
        self.addCleanup(c.close)
        return a,c,a.offer('one',['127.0.0.1',5000],5)

    def test_reserve_expire(self):
        a,c,offer=self.books()
        x=c.bid('x',offer,1,2,3,1)
        y=c.bid('y',offer,1,2,3,1)
        with self.assertRaises(ValueError):
            c.bid('z',offer,1,1,3,1)
        r=a.admit(x,1)
        self.assertEqual(c.settle('y',a.admit(y,1)),'refused')
        self.assertEqual(c.available(),6)
        self.assertEqual(c.settle('x',a.admit(x,3)),'granted')
        self.assertEqual(r,a.admit(x,3))
        self.assertEqual(c.settle('x',r),'granted')
        z=c.bid('z',offer,1,2,3,3)
        self.assertEqual(c.settle('z',a.admit(z,3)),'granted')
        self.assertEqual(c.available(),0)

    def test_offer(self):
        a,c,offer=self.books()
        with self.assertRaises(ValueError):
            c.bid('limit',offer,1,1,2,1)
        with self.assertRaises(ValueError):
            c.bid('expired',offer,1,1,4,5)
        with self.assertRaises(ValueError):
            validate_offer(self.anchor,offer)
        x=c.bid('x',offer,1,2,3,1)
        with self.assertRaises(ValueError):
            c.bid('x',offer,1,1,3,1)
        reply=a.admit(x,5)
        self.assertEqual(c.settle('x',reply),'refused')
        reply[0][1]='granted'
        with self.assertRaises(ValueError):
            c.settle('x',reply)
        offer[0]['price']=1
        with self.assertRaises(ValueError):
            validate_offer(self.root,offer)

    def test_domain(self):
        index={(layout,f):r for layout,f,_,r in cases()}
        self.assertEqual(index['shared','P1'],'held')
        self.assertEqual(index['spread','P1'],'resumed')
        self.assertEqual(index['spread','P1+W4'],'held')

    def test_fuel(self):
        m=dict(program='affine8',a=13,b=17,state=0,number=0,fuel=4)
        with self.assertRaises(ValueError):
            step(dict(m,fuel=5))
        for _ in range(4):
            m=step(m)
        with self.assertRaises(ValueError):
            step(m)

    def test_use(self):
        a,c,offer=self.books()
        req=c.bid('x',offer,1,2,3,1)
        with self.assertRaises(ValueError):
            c.invocation('x',1,'job')
        c.settle('x',a.admit(req,1))
        first=c.invocation('x',1,'job')
        self.assertEqual(a.invoke(first,1)[0][1],'boj')
        self.assertEqual(a.invoke(first,1),a.invoke(first,1))
        with self.assertRaises(ValueError):
            a.invoke(c.invocation('x',1,'other'),1)
        self.assertEqual(a.invoke(c.invocation('x',2,'new'),2)[0][1],'wen')
        with self.assertRaises(ValueError):
            c.invocation('x',3,'late')
