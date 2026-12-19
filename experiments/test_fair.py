import sqlite3,unittest
from fair import Fair
from budget import S

def cap(rate=1000000,burst=1000000):
    return {'bytes':[rate,burst],'ops':[100000,100000]}

class FairTests(unittest.TestCase):
    def make(self,root=None,a=None,x=None):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        return Fair(db,root or cap(),{'A':(1,a or cap()),'B':(2,cap())},
                    {'x':('A',1,x or cap()),'y':('A',2,cap()),'z':('B',1,cap())},limit=128)

    def test_weighted_bytes(self):
        q=self.make()
        sizes={'x':5,'y':10,'z':15}
        for l,n in sizes.items():
            for i in range(128): self.assertEqual(q.enqueue(l,n,i),'queued')
        totals=dict.fromkeys(sizes,0)
        for _ in range(120):
            l,i=q.pop(0)
            self.assertEqual(i*sizes[l],totals[l])
            totals[l]+=sizes[l]
        self.assertEqual(totals,dict(x=150,y=300,z=900))

    def test_borrow(self):
        q=self.make(a=cap(1,4))
        for _ in range(4):
            for l in 'xyz': q.enqueue(l,4,0)
        self.assertEqual([q.pop(0)[0] for _ in range(5)],['x','z','z','z','z'])
        self.assertIsNone(q.pop(S))
        self.assertEqual(q.pop(4*S)[0],'y')

    def test_blocked_leaf(self):
        q=self.make(x=cap(1,2))
        for _ in range(3):
            for l in 'xy': q.enqueue(l,2,0)
        self.assertEqual([q.pop(0)[0] for _ in range(4)],['x','y','y','y'])
        self.assertIsNone(q.pop(0))
        self.assertEqual(q.pop(2*S)[0],'x')

    def test_large_packet(self):
        q=self.make(root=cap(1,8))
        q.enqueue('x',8,'first')
        q.enqueue('z',8,'waiting')
        self.assertEqual(q.pop(0)[0],'x')
        q.enqueue('x',1,'small')
        for i in range(1,8): self.assertIsNone(q.pop(i*S))
        self.assertEqual(q.pop(8*S)[0],'z')

    def test_bounds(self):
        q=self.make(root=cap(1,10))
        self.assertEqual(q.enqueue('z',11,None),'oversize')
        for i in range(128):self.assertEqual(q.enqueue('x',1,i),'queued')
        self.assertEqual(q.enqueue('x',1,129),'busy')
