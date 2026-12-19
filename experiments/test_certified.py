import copy
from pathlib import Path
import tempfile
import unittest
from certified import (Ledger, challenge, digest, inspect, invitation, new_key, public,
                       sign)
from failure12 import outcomes
from scale12 import Pool, simulate


class Certified(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.old={k:Path(cls.tmp.name)/('old'+k) for k in 'ABC'}
        cls.new={k:Path(cls.tmp.name)/('new'+k) for k in 'ABC'}
        for path in [*cls.old.values(),*cls.new.values()]:
            new_key(path)
        cls.root=dict(epoch=0,run='trial',keys={k:public(p) for k,p in cls.old.items()})
        cards={k:invitation(cls.root,k,cls.old[k],cls.new[k],9) for k in 'ABC'}
        cls.plan=dict(epoch=1,root=digest(cls.root),members=cards,snapshot='verified copy')
        cls.seals={}
        for k in 'AB':
            db=Ledger(':memory:',cls.root,k)
            cls.seals[k]=db.seal(cls.plan,cls.old[k],1)
            db.close()
        cls.package=[cls.plan,cls.seals]

    def test_recover(self):
        receipts={}
        for k in 'BC':
            db=Ledger(':memory:',self.root,k)
            self.addCleanup(db.close)
            receipts[k]=db.stage(self.package,self.new[k])
        with self.assertRaises(ValueError):
            db.activate(self.package,{'C':receipts['C']})
        self.assertEqual(db.activate(self.package,receipts),'verified copy')
        self.assertEqual(db.activate(self.package,receipts),'verified copy')
        with self.assertRaises(ValueError):
            db.activate(self.package,self.seals)
        other=Ledger(':memory:',self.root,'A')
        self.addCleanup(other.close)
        with self.assertRaises(ValueError):
            other.activate(self.package,receipts)

    def test_tamper(self):
        for key,value in [('snapshot','altered'),('epoch',2),('root','other')]:
            with self.assertRaises(ValueError):
                inspect(self.root,[dict(self.plan,**{key:value}),self.seals])
        with self.assertRaises(ValueError):
            inspect(dict(self.root,run='other'),self.package)
        with self.assertRaises(ValueError):
            inspect(self.root,[self.plan,{'A':self.seals['A']}])
        with self.assertRaises(ValueError):
            inspect(self.root,[self.plan,dict.fromkeys('AB',self.seals['A'])])
        bad=copy.deepcopy(self.package)
        bad[0]['members']['C'][0][2]=public(self.new['A'])
        with self.assertRaises(ValueError):
            inspect(self.root,bad)

    def test_persistent_lock(self):
        path=Path(self.tmp.name)/'journal'
        db=Ledger(path,self.root,'A')
        db.seal(self.plan,self.old['A'],1)
        db.close()
        db=Ledger(path,self.root,'A')
        self.addCleanup(db.close)
        with self.assertRaises(ValueError):
            db.seal(dict(self.plan,snapshot='competing'),self.old['A'],2)
        with self.assertRaises(ValueError):
            db.seal(self.plan,self.old['A'],9)

    def test_discovery(self):
        card=self.plan['members']['A']
        sig=sign(self.new['A'],'presence',[digest(card),'fresh'])
        self.assertEqual(challenge(self.root,card,'fresh',sig,8),'A')
        for nonce,t in [('again',8),('fresh',9)]:
            with self.assertRaises(ValueError):
                challenge(self.root,card,nonce,sig,t)
        wrong=sign(self.new['B'],'presence',[digest(card),'fresh'])
        with self.assertRaises(ValueError):
            challenge(self.root,card,'fresh',wrong,8)

    def test_matrix(self):
        rows=list(outcomes())
        self.assertEqual(len(rows),2048)
        self.assertEqual(sum(r[8] and not r[4] for r in rows),400)
        self.assertEqual(sum(r[8] and not r[4] and r[9] for r in rows),0)
        self.assertFalse(any(r[8] and not (r[5] and r[6]) for r in rows))

    def test_pressure(self):
        pool=Pool(4)
        self.assertEqual(pool.resize(10,4,8),4)
        self.assertEqual(pool.resize(10,4,2),1)
        self.assertEqual(pool.resize(10,0,8),0)
        self.assertEqual(pool.resize(10,4,8),4)
        self.assertEqual(pool.resize(0,4,8),4)
        self.assertEqual(pool.resize(0,4,8),0)
        self.assertEqual(pool.starts,pool.stops)
        with self.assertRaises(ValueError):
            pool.batch([b'over'])
        for n in (10,100,1000,10000):
            for profile in ('burst','steady','pressure','loss'):
                a=simulate(n,'fixed',profile)
                b=simulate(n,'elastic',profile)
                self.assertEqual(a[3:7],b[3:7])
                self.assertLessEqual(b[7],a[7])

    def test_two_signature_handoffs_across_failures(self):
        # All old signing pairs, all successor pairs. No old voter is open at activation.
        from itertools import combinations
        seals=dict(self.seals)
        source=Ledger(':memory:',self.root,'C')
        seals['C']=source.seal(self.plan,self.old['C'],1)
        source.close()
        for old_pair in combinations('ABC',2):
            package=[self.plan,{k:seals[k] for k in old_pair}]
            for pair in combinations('ABC',2):
                dest={k:Ledger(':memory:',self.root,k) for k in pair}
                try:
                    receipts={k:db.stage(package,self.new[k]) for k,db in dest.items()}
                    for db in dest.values():
                        self.assertEqual(db.activate(package,receipts),self.plan['snapshot'])
                finally:
                    for db in dest.values():
                        db.close()
