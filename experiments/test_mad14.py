import itertools
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from certified import new_key, public, sign, digest
from market import Provider
from routed import select_pair, DEPS, accept, challenge
from evolution import Variant, evolve, execute, compatible, frame


class Contract(unittest.TestCase):
    def test_generation(self):
        v=Variant()
        for state in range(256):
            p=frame(v,state,0)
            for i in range(4):
                p=execute(v,p)
                state=(13*state+17)%256
                self.assertEqual(p,frame(v,state,i+1))
            self.assertEqual(execute(v,p)[7],0)
        self.assertEqual(execute(v,bytes([1,0,13,17,0,2,4,77]))[7],0)

    def test_promotion(self):
        v=Variant()
        for price,healthy,expected in [(2,False,0),(2,True,1),(20,True,0),(12,True,0)]:
            v,log=evolve(v,price,lambda _:healthy)
            self.assertEqual(v.mode,expected)
            self.assertEqual([r for _,r in log[:5]],['behavior']*2+['contract']*3)
        self.assertEqual(compatible(v,replace(v,a=256)),'bounds')
        self.assertEqual(compatible(v,replace(v,mode=2)),'mode')

    def test_price_matrix(self):
        for c,d,e in itertools.product(range(1,6),repeat=3):
            prices=dict(C=c,D=d,E=e)
            total=2*(min(c,d)+e)
            for budget in range(1,21):
                actual=select_pair(prices,DEPS,[{'east'},{'west'}],budget)
                self.assertEqual(actual,(total,'C' if c<=d else 'D','E') if budget>=total else None)

    def test_shared(self):
        prices=dict(C=2,D=3,E=5)
        for fault in ({'gateway'},{'west','east'}):
            self.assertIsNone(select_pair(prices,DEPS,[fault],100))
        self.assertIsNone(select_pair(prices,{'C':{'west'}},[],100))

    def test_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            keys={i:Path(tmp)/i for i in 'AC'}
            for path in keys.values():
                new_key(path)
            root=dict(keys={i:public(k) for i,k in keys.items()})
            n='a'*32
            body=[digest(root),n]
            sig=sign(keys['A'],'discover',body)
            self.assertEqual(challenge(root,[body,sig]),n)
            with self.assertRaises(ValueError):
                challenge(root,[body,sign(keys['C'],'discover',body)])
            provider=Provider(':memory:',root,'C',keys['C'],1,2)
            self.addCleanup(provider.close)
            ep=('192.0.2.14',41310)
            offer=provider.offer(n,list(ep),10)
            self.assertEqual(accept(root,offer,n,ep),'C')
            for nonce,addr in [('x'*32,ep),(n,(ep[0],9999))]:
                with self.assertRaises(ValueError):
                    accept(root,offer,nonce,addr)
            offer[0]['price']=1
            with self.assertRaises(ValueError):
                accept(root,offer,n,ep)
