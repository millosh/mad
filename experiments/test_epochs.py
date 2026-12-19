import tempfile
from pathlib import Path
import unittest
from epochs import Journal, majority, record, decide, Unavailable
from interrupted import Receiver, frame, retry_policy
from handoff_matrix import attempt


class Epochs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.old = dict(zip('ABC','ABC'))
        self.new = dict(zip('BCD','BCB'))

    def test_cut(self):
        for live in ['BC','AB','AC','ABC','BD','BCD','AD']:
            for copied in ['','B','BC','BCD']:
                result = attempt(self.old,self.new,'AC',copied,live)
                self.assertEqual(result,'resumed' if set('BC')<=set(live) else 'held')

    def test_hosts(self):
        self.assertFalse(majority(self.new,'BBD'))
        self.assertTrue(majority(self.new,'CD'))
        self.assertFalse(majority(self.new,['D','D','Q']))

    def test_stage(self):
        base = record(0,self.old,'seed')
        plan = record(1,self.new,'state')
        path = self.home/'member'
        j = Journal(path,'B')
        j.seed(base)
        self.assertFalse(j.stage(base,plan,'A'))
        self.assertTrue(j.stage(base,plan,'AC'))
        j.db.close()
        j = Journal(path,'B')
        self.addCleanup(j.db.close)
        self.assertFalse(j.stage(base,record(1,self.new,'fork'),'AC'))
        self.assertFalse(j.activate(plan,'BD'))
        self.assertIsNone(j.vote(1,'next',1,None))
        self.assertTrue(j.activate(plan,'CD'))
        self.assertEqual(j.get(1),plan)
        self.assertFalse(j.stage(plan,record(3,self.new,'skip'),'BC'))

    def test_partition(self):
        base = record(0,self.old,'first')
        values = [record(1,self.old,k) for k in ('pending','chosen')]
        nodes = {k:Journal(':memory:',k) for k in self.old}
        for n in nodes.values():
            self.addCleanup(n.db.close)
            n.seed(base)
        def call(k,m,*a):
            return getattr(nodes[k],m)(*a)
        for k in 'AC':
            call(k,'vote',0,'next',1,None)
        call('C','vote',0,'next',1,values[0])
        with self.assertRaises(Unavailable):
            decide(call,base,2,values[0],subset='C')
        self.assertEqual(decide(call,base,3,values[1],subset='AB')[0],values[1])
        self.assertEqual(decide(call,base,4,subset='BC')[0],values[1])
        self.assertIsNone(call('C','vote',0,'next',1,values[0]))

    def test_interruptions(self):
        cmd = frame(b'abcdefgh',bytes(range(32)))
        for cut in range(len(cmd)+1):
            path = self.home/str(cut)
            target = Receiver(path)
            done = cut==len(cmd)
            self.assertEqual(target.receive(cmd[:cut]),'applied' if done else 'partial')
            target.db.close()
            target = Receiver(path)
            self.assertEqual(target.receive(cmd),'duplicate' if done else 'applied')
            self.assertEqual(target.total(),32)
            with self.assertRaises(ValueError):
                target.receive(frame(b'abcdefgh',b'other'))
            self.assertEqual(target.total(),32)
            target.db.close()
        self.assertEqual(retry_policy(False),'hold for reconciliation')
