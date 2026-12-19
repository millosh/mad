from pathlib import Path
import tempfile
import unittest
from certified import new_key,public,digest,sign
from dual import issue,select,validate,WANT,PROFILES
from population15 import run
from site15 import check_bundle


class Cases(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.keys={s:Path(tmp.name)/s for s in 'ABC'}
        for p in self.keys.values():
            new_key(p)
        self.root=dict(keys={s:public(p) for s,p in self.keys.items()})

    def test_selection(self):
        self.assertEqual(select(WANT,PROFILES['C']),WANT[0])
        self.assertEqual(select(WANT[1:],PROFILES['C']),WANT[1])
        self.assertIsNone(select(WANT,PROFILES['E']))
        self.assertIsNone(select(WANT,[[1,True,1,'compute']]))
        self.assertIsNone(select(WANT,[[1,1,0,'compute']]))

    def test_route_and_downgrade(self):
        def ask(n):
            return issue(self.root,self.keys['A'],'A','query',[n*32,['B','D'],WANT])
        q=ask('a')
        def answer(choice):
            return issue(self.root,self.keys['C'],'C','offer',
                         [digest(q),'B',PROFILES['C'],choice])
        offer=answer(WANT[0])
        self.assertEqual(validate(self.root,q,offer,'B'),('C',WANT[0]))
        for request,reply,via in [(ask('b'),offer,'B'),(q,offer,'D'),(q,answer(WANT[1]),'B')]:
            with self.assertRaises(ValueError):
                validate(self.root,request,reply,via)

    def test_replay_scope(self):
        plan=dict(root=digest(self.root),target='C',start=29,end=60,effect='pure-reverse',snapshot='test')
        def votes(p):
            return {s:sign(self.keys[s],'replay15',[s,digest(p)]) for s in 'AB'}
        sigs=votes(plan)
        self.assertEqual(check_bundle(self.root,[plan,sigs]),plan)
        for invalid in [dict(plan,end=61),dict(plan,effect='write'),dict(plan,target='A')]:
            with self.assertRaises(ValueError):
                check_bundle(self.root,[invalid,votes(invalid)])
        for data in [[plan,{'A':sigs['A']}],[dict(plan,snapshot='changed'),sigs]]:
            with self.assertRaises(ValueError):
                check_bundle(self.root,data)

    def test_capacity(self):
        row=run(1000,'inbox')
        self.assertEqual((row['reviews'],row['merged'],row['unresolved']),(24,20,6))
        self.assertEqual(row['trace'],run(1000,'delegate',split=False)['trace'])
        self.assertEqual(run(1000,'delegate')['unresolved'],13)
        self.assertEqual(run(1000,'inbox',4)['unresolved'],0)
        for groups in (1,10,100):
            for rate in (1,2,4):
                first=min(groups,4*rate)
                second=min(groups,12*rate-max(0,first-2*rate))
                third=min(groups,12*rate)
                row=run(100*groups,"inbox",rate)
                self.assertEqual(row["unresolved"],3*groups-first-second-third)
