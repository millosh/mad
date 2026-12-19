from pathlib import Path
import tempfile
import unittest
from certified import digest, new_key, public, sign
from evidence16 import Inbox, packet
from conflict16 import simulate
from dual import bindings
from site16 import receipt, verify_receipt


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.keys={k:self.path/k for k in ('L','R','operator')}
        for key in self.keys.values():
            new_key(key)
        self.root={'keys':{k:public(p) for k,p in self.keys.items()}}
        self.scope=['incident','team','restart',1]
        self.box=self.open()

    def open(self):
        box=Inbox(self.path/'review.db',self.root,self.scope)
        self.addCleanup(box.close)
        return box

    def report(self,who,vote='clear'):
        return packet(self.keys[who],'report',[self.box.id,who,vote,'evidence '+vote])

    def choice(self,action='approve'):
        return packet(self.keys['operator'],'decision',[digest(self.box.view()),action])

    def test_conflict(self):
        msg=self.report('L')
        self.assertTrue(self.box.add(msg))
        self.assertFalse(self.open().add(msg))
        self.assertEqual(self.box.status(),'incomplete')
        with self.assertRaises(ValueError):
            self.box.decide(self.choice())
        self.box.add(self.report('R','object'))
        self.assertEqual(self.open().status(),'conflict')
        with self.assertRaises(ValueError):
            self.box.decide(self.choice())
        self.box.decide(self.choice('hold'))
        self.assertEqual(self.open().status(),'hold')

    def test_stale(self):
        self.box.add(self.report('L'))
        old=self.choice()
        self.box.add(self.report('R'))
        with self.assertRaises(ValueError):
            self.box.decide(old)
        good=self.choice()
        self.box.decide(good)
        self.open().decide(good)
        self.assertEqual(self.box.status(),'approve')
        with self.assertRaises(ValueError):
            self.box.decide(self.choice('hold'))
        self.open().add(self.report('R','object'))
        self.assertEqual(self.box.view()[1],'equivocation')
        self.assertEqual(self.box.status(),'review required')
        self.assertEqual(len(self.box.view()[2]),3)

    def test_scope_and_signer(self):
        msg=self.report('L')
        msg[0][1]='R'
        with self.assertRaises(ValueError):
            self.box.add(msg)
        self.scope[3]+=1
        with self.assertRaises(ValueError):
            self.open().add(self.report('R'))

    def test_receipt(self):
        root={'keys':{'C':public(self.keys['R'])}}
        proof=sign(self.keys['R'],'stage16',receipt(root,['original']))
        verify_receipt(root,['original'],proof)
        with self.assertRaises(ValueError):
            verify_receipt(root,['changed'],proof)

    def test_sparse(self):
        no=(1,2,None)
        ok=(1,3,[1,1,1,'compute'])
        self.assertEqual(bindings({('B','E'):no,('D','C'):ok}),{'D':ok})
        self.assertEqual(bindings({('B','E'):no}),{})


class Population(unittest.TestCase):
    def test_timing(self):
        for lag,unsafe in [(0,0),(2,1),(8,4),(12,6)]:
            self.assertEqual(simulate(10,2,lag,5,'visible')['unsafe_approvals'],unsafe)
            result=simulate(10,2,lag,5,'complete')
            self.assertEqual(result['unsafe_approvals'],0)
            if lag==12:
                self.assertEqual(result['unresolved'],30)

    def test_first_objection(self):
        for policy in ('separate','complete'):
            row=simulate(1,4,0,1,policy)
            self.assertEqual(row['explicit_holds'],3)
            self.assertEqual(row['reviews'],6 if policy=='separate' else 3)

    def test_order_control(self):
        def unsafe(policy,rate):
            return [simulate(10,rate,2,5,policy,offset)['unsafe_approvals']
                    for offset in range(5)]
        self.assertEqual(unsafe('visible',2),[1,1,1,1,0])
        self.assertEqual(unsafe('visible',4),[4,3,3,2,2])
        self.assertEqual(unsafe('complete',4),[0]*5)
