import os
import tempfile
import unittest
from pathlib import Path

from durable import Durable
from fair import Fair
import sqlite3

rule = {'bytes': [100000, 100000], 'ops': [10000, 10000]}
params = ({'bytes': [512, 128], 'ops': [1000, 1000]},
          {'A': (1, rule), 'B': (2, rule)},
          {'x': ('A', 1, rule), 'y': ('A', 1, rule), 'z': ('B', 1, rule)})


class Persistence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'q.db'

    def test_every_poll(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        baseline = Fair(db, *params)
        q = Durable(self.path, *params)
        for leaf, size in zip('xyz', (8, 16, 32)):
            for i in range(48):
                payload = bytes([i])*size
                baseline.enqueue(leaf, size, payload)
                q.enqueue(leaf+str(i), leaf, payload)
        for i in range(200):
            now = i * 20_000_000
            want = baseline.pop(now)
            op = 'pop'+str(i)
            self.assertEqual(q.pop(op, now), want)
            q.close()
            q = Durable(self.path, *params)
            self.assertEqual(q.pop(op, now), want)
            self.assertEqual(q.dump(q.restore()), self.encoded(baseline))
            self.assertEqual(q.db.execute('SELECT * FROM buckets ORDER BY scope,kind').fetchall(),
                             db.execute('SELECT * FROM buckets ORDER BY scope,kind').fetchall())
        q.close()

    def encoded(self, baseline):
        import base64
        from copy import copy
        clone = copy(baseline)
        clone.q = {k: [(s, base64.b64encode(x).decode()) for s,x in queue]
                   for k,queue in baseline.q.items()}
        return Durable.dump(clone)

    def test_conflicts(self):
        q = Durable(self.path, *params)
        self.addCleanup(q.close)
        for _ in range(2):
            self.assertEqual(q.enqueue('a', 'x', b'one'), 'queued')
        with self.assertRaises(ValueError):
            q.enqueue('a', 'x', b'two')
        with self.assertRaises(ValueError):
            Durable(self.path, *params, limit=3)
        self.assertEqual(q.pop('b', 0), ('x', b'one'))
        self.assertIsNone(q.pop('c', 0))

    def test_crash(self):
        q = Durable(self.path, *params)
        q.enqueue('a', 'x', bytes(128))
        q.enqueue('b', 'y', bytes(128))
        q.close()
        for commit in (False, True):
            pid = os.fork()
            if not pid:
                child = Durable(self.path, *params)
                if not commit:
                    child.db.execute('BEGIN IMMEDIATE')
                    child.restore()._pop(0)
                else:
                    child.pop('poll', 0)
                os._exit(9)
            self.assertEqual(os.waitpid(pid, 0)[1], 9 << 8)
            q = Durable(self.path, *params)
            self.assertEqual(q.db.execute('SELECT count(*) FROM buckets').fetchone()[0],
                             6 if commit else 0)
            if commit:
                self.assertEqual(q.pop('poll', 0), ('x', bytes(128)))
                self.assertIsNone(q.pop('next', 0))
                self.assertEqual(q.pop('later', 250000000), ('y', bytes(128)))
            q.close()
