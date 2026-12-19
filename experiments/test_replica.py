from itertools import combinations
from pathlib import Path
import tempfile
import unittest

from budget import BOOT, S
from durable import Durable
from quorum import Voter, choose, Unavailable
from test_durable import params


class Recovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def peers(self, names):
        result = {}
        for name in names:
            node = Voter(self.home / name)
            self.addCleanup(node.db.close)
            result[name] = node.vote
        return result

    def test_intersection(self):
        slot = 0
        for old in combinations('ABC', 2):
            for new in combinations('ABC', 2):
                slot += 1
                first = self.peers(old)
                self.assertEqual(choose(first,slot,1,'first'),'first')
                self.assertEqual(choose(self.peers(new),slot,2,'other'),'first')
                with self.assertRaises(Unavailable):
                    choose(first,slot,1,'other')

    def test_interrupted_vote(self):
        a,b,c = self.peers('ABC').values()
        self.assertEqual(a(1,1),[0,None])
        self.assertEqual(b(1,1),[0,None])
        self.assertEqual(a(1,1,'original'),[1,'original'])
        self.assertIsNone(a(1,1,'conflict'))
        self.assertEqual(choose({'B':b,'C':c},1,2,'replacement'),'replacement')
        self.assertIsNone(b(1,1,'original'))
        self.assertEqual(choose(self.peers('AC'),1,3),'replacement')

    def test_hold(self):
        with self.assertRaises(Unavailable):
            choose(self.peers('A'),1,1,'a')
        with self.assertRaises(Unavailable):
            choose(self.peers('BC'),1,2)
        def offline(*args):
            raise TimeoutError
        with self.assertRaises(Unavailable):
            choose(dict(self.peers('A'),B=offline),2,1,'a')

    def test_boot_no_free_refill(self):
        q = Durable(self.home/'queue', *params)
        self.addCleanup(q.close)
        q.enqueue('a','x',bytes(128))
        q.enqueue('b','y',bytes(128))
        self.assertEqual(q.pop('first',100*S)[0],'x')
        q.db.execute("UPDATE buckets SET boot='previous'")
        self.assertIsNone(q.pop('blocked',0))
        self.assertEqual(q.db.execute('SELECT DISTINCT boot FROM buckets').fetchall(),[(BOOT,)])
        self.assertIsNone(q.pop('early',S//4-1))
        self.assertEqual(q.pop('next',S//4)[0],'y')
        self.assertEqual(q.pop('first',0)[0],'x')

    def test_partial_refill(self):
        from reboot_matrix import run
        self.assertEqual(run(100,False),[])
        self.assertEqual(run(100,True),[3,6,9,12,15,18])

    def test_no_backward_checkpoint(self):
        q = Durable(self.home/'q', *params)
        self.addCleanup(q.close)
        q.enqueue('a','x',bytes(128))
        q.pop('p',10)
        with self.assertRaises(ValueError):
            q.checkpoint(9)
        q.checkpoint(20)
        self.assertEqual(q.db.execute('SELECT DISTINCT tick FROM buckets').fetchall(),[(20,)])
