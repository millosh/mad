import tempfile
from pathlib import Path
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from certified import digest, new_key, public, Ledger
from witness17 import Review, packet
from cognitive17 import simulate
from site17 import advance, saved
import vm_node as state


class Roster(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.keys={name:self.path/name for name in ['operator','registrar','A','B','C']}
        for k in self.keys.values():
            new_key(k)
        self.root=dict(keys={k:public(p) for k,p in self.keys.items()},members=['A','B'])
        self.r=self.open()
        self.addCleanup(self.r.close)

    def open(self):
        return Review(self.path/'log.db',self.root,['incident','site','restart',1])

    def report(self,k,vote='clear',note='checked'):
        s=self.r.read()
        return packet(self.keys[k],'witness',[s['id'],s['epoch'],k,
                      digest(s['reports'].get(k)),vote,note])

    def change(self,members,who='registrar'):
        return packet(self.keys[who],'roster',[digest(self.r.view(self.r.read())),members])

    def decision(self):
        return packet(self.keys['operator'],'approve',[digest(self.r.view(self.r.read())),'approve'])

    def ready(self):
        for k in self.r.read()['members']:
            self.r.report(self.report(k))
        proof=self.decision()
        self.r.approve(proof)
        return proof

    def test_replace(self):
        proof=self.ready()
        late=self.report('B')
        roster=self.change(['A','C'])
        self.r.change(roster)
        self.assertEqual(self.r.read()['epoch'],2)
        with self.assertRaises(ValueError): self.r.apply(proof)
        with self.assertRaises(ValueError): self.r.change(roster)
        with self.assertRaises(ValueError): self.r.report(late)
        with self.assertRaises(ValueError): self.r.report(self.report('B'))
        with self.assertRaises(ValueError): self.r.approve(self.decision())
        p=self.ready()
        mark=self.r.apply(p)
        other=self.open()
        self.addCleanup(other.close)
        self.assertEqual(other.apply(p),mark)
        self.assertEqual(len([e for e in other.read()['history'] if e[0]=='effect']),1)

    def test_preserve(self):
        with self.assertRaises(ValueError): self.r.change(self.change(['A','C']))
        self.r.report(self.report('B','object'))
        with self.assertRaises(ValueError): self.r.change(self.change(['A','C']))
        self.r.change(self.change(['A','B','C']))
        self.assertEqual(self.r.read()['reports']['B'][0][4],'object')
        self.r.report(self.report('A'))
        self.r.report(self.report('C'))
        with self.assertRaises(ValueError): self.r.approve(self.decision())
        self.r.report(self.report('B','clear','condition resolved'))
        self.r.approve(self.decision())

    def test_unauthorized(self):
        self.ready()
        for members in [['C'],['A','B','B'],['A','D'],['A','operator']]:
            with self.assertRaises(ValueError): self.r.change(self.change(members))
        with self.assertRaises(ValueError): self.r.change(self.change(['A','C'],'operator'))

    def test_revision(self):
        proof=self.ready()
        self.r.report(self.report('A','object'))
        with self.assertRaises(ValueError): self.r.apply(proof)
        self.r.report(self.report('A','clear','resolved'))
        with self.assertRaises(ValueError): self.r.approve(proof)
        self.r.approve(self.decision())

    def test_fork(self):
        obj=self.report('A','object')
        proof=self.ready()
        self.assertFalse(self.r.report(obj))
        self.assertTrue(self.r.read()['blocked'])
        with self.assertRaises(ValueError): self.r.apply(proof)
        with self.assertRaises(ValueError): self.r.change(self.change(['A','C']))

    def test_race(self):
        proof=self.ready()
        obj=self.report('B','object')
        barrier=Barrier(2)
        def write(action,p):
            r=self.open()
            try:
                barrier.wait(5)
                getattr(r,action)(p)
                return True
            except ValueError:
                return False
            finally:
                r.close()
        with ThreadPoolExecutor(2) as pool:
            a,b=pool.submit(write,'report',obj),pool.submit(write,'apply',proof)
            self.assertNotEqual(a.result(),b.result())
            self.assertEqual(b.result(),bool(self.r.read()['effect']))


class Recovery(unittest.TestCase):
    def test_rollback(self):
        state.STORE=':memory:'
        q=state.queue()
        for group in 'xyz':
            for i in range(48):
                q.enqueue(group+str(i),group,b'input')
        state.work(q,0,29)
        plan=dict(snapshot=state.pack(q.db),start=29,end=60)
        q.close()
        log=Ledger(':memory:',{},'C')
        self.addCleanup(log.close)
        log.db.execute('CREATE TABLE audit(seq PRIMARY KEY,pid)')
        def crash(point,index):
            if point=='before':
                raise RuntimeError
        with self.assertRaises(RuntimeError): advance(log,plan,crash)
        self.assertIsNone(saved(log,'progress'))
        self.assertEqual(advance(log,plan),29)
        with self.assertRaises(ValueError): advance(log,dict(plan,end=61))
        for i in range(30,60):
            self.assertEqual(advance(log,plan),i)
        self.assertIsNone(advance(log,plan))
        self.assertEqual(len(saved(log,'output')),60)


class Attention(unittest.TestCase):
    def test_variable(self):
        full=simulate(10,4,4,3,'reread')
        reuse=simulate(10,4,4,3,'reuse')
        self.assertEqual((full['units'],reuse['units']),(79,77))
        self.assertEqual(full['expired'],10)
        self.assertEqual(full['post_effect_objections'],1)

    def test_no_early_effect(self):
        for policy in ('flat','reread','reuse'):
            row=simulate(10,8,1,1,policy)
            self.assertEqual(row['post_effect_objections'],0)
            self.assertEqual(row['apply']+row['hold']+row['expired'],30)
