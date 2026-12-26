import tempfile
from pathlib import Path
import unittest
from certified import digest,new_key,public,sign
from witness17 import packet
from standby18 import Standby
from cognitive17 import simulate
from adaptive18 import adaptive
import site15
import site18
from unittest.mock import patch


class Replacement(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.keys={k:self.home/k for k in ['operator','registrar','A','B','C','D','X','Y','Z']}
        for key in self.keys.values():
            new_key(key)
        self.root={'members':['A','B'],
                   'keys':{k:public(p) for k,p in self.keys.items() if k not in 'XYZ'},
                   'standby':{'pairs':{'B':'C'},'delay':5,
                              'observers':{k:public(self.keys[k]) for k in 'XYZ'}}}
        self.r=self.open()

    def open(self):
        r=Standby(self.home/'review.db',self.root,['incident','group','restart',1])
        self.addCleanup(r.close)
        return r

    def request(self,new='C',observers='XY',start=1,end=6):
        body=[digest(self.r.view(self.r.read())),'B',new,start,end,end+4]
        return ([body,sign(self.keys['registrar'],'replace18',body)],
                {k:sign(self.keys[k],'absent18',body) for k in observers},
                sign(self.keys[new],'accept18',body))

    def report(self,k,vote='clear'):
        s=self.r.read()
        return packet(self.keys[k],'witness',[s['id'],s['epoch'],k,
                      digest(s['reports'].get(k)),vote,'check'])

    def approve(self):
        decision=packet(self.keys['operator'],'approve',[digest(self.r.view(self.r.read())),'approve'])
        self.r.approve(decision)
        return decision

    def test_missing(self):
        self.r.report(self.report('A'))
        request=self.request()
        self.r.replace(*request,now=7)
        self.assertEqual(self.open().read()['members'],['A','C'])
        with self.assertRaises(ValueError): self.r.replace(*request,now=7)
        self.r.report(self.report('C'))
        with self.assertRaises(ValueError): self.approve()
        self.r.report(self.report('A'))
        self.assertTrue(self.r.apply(self.approve()))

    def test_evidence(self):
        for proposal,now in [(self.request('D'),7),(self.request(observers='Z'),7),
                             (self.request(start=2),7),(self.request(),5),
                             (self.request(),10),(self.request(),True)]:
            with self.assertRaises(ValueError): self.r.replace(*proposal,now)
        req,proofs,accept=self.request()
        proofs['Y']=proofs['X']
        with self.assertRaises(ValueError): self.r.replace(req,proofs,accept,7)
        req,proofs,accept=self.request()
        with self.assertRaises(ValueError): self.r.replace(req,proofs,proofs['X'],7)
        self.assertEqual(self.r.read()['epoch'],1)

    def test_objection(self):
        stale=self.request()
        self.r.report(self.report('B','object'))
        for req in [stale,self.request()]:
            with self.assertRaises(ValueError): self.r.replace(*req,7)

    def test_retained(self):
        self.r.report(self.report('A','object'))
        self.r.replace(*self.request(),7)
        self.assertEqual(self.r.read()['reports']['A'][0][4],'object')
        self.r.report(self.report('C'))
        with self.assertRaises(ValueError): self.approve()

    def test_late_veto(self):
        late=self.report('B','object')
        stale=self.report('B')
        self.r.replace(*self.request(),7)
        for k in 'AC':
            self.r.report(self.report(k))
        proof=self.approve()
        with self.assertRaises(ValueError): self.r.report(stale)
        self.open().report(late)
        with self.assertRaises(ValueError): self.r.apply(proof)
        self.assertTrue(self.r.read()['blocked'])


class Scheduling(unittest.TestCase):
    def test_feasibility(self):
        queue=[(1,12,1,False),(2,12,2,True)]
        self.assertEqual(adaptive(queue,9,2,2),2)
        self.assertIsNone(adaptive(queue,11,1,2))
        self.assertEqual(adaptive(queue,11,2,2),2)
        self.assertEqual(adaptive([(0,8,4,False),(1,8,1,False)],1,4,4),1)

    def test_window(self):
        for policy in [None,adaptive]:
            for lag in (1,4,8,10):
                r=simulate(10,8,lag,1,'reuse',0,policy,8)
                self.assertEqual(r['apply']+r['hold']+r['expired'],30)
                self.assertEqual(r['post_effect_objections']>0,lag>8)

    def test_negative_control(self):
        self.assertEqual(simulate(10,2,4,1,'reuse')['post_effect_objections'],1)
        self.assertEqual(simulate(10,2,4,1,'reuse',0,adaptive)['post_effect_objections'],2)


class Cold(unittest.TestCase):
    def test_no_archive(self):
        with patch.object(site15,'deadline',0,create=True),patch.object(site15,'root',{},create=True),\
             patch.object(site18,'Ledger'),patch.object(site15,'pull') as pull:
            with self.assertRaises(TimeoutError): site18.load_from('AB')
            pull.assert_not_called()

    def test_invalid_package(self):
        with patch.object(site15,'root',{'keys':{}},create=True):
            with self.assertRaises(ValueError): site18.persist([{},{}])
