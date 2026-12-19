import sys,unittest,threading
from concurrent.futures import ThreadPoolExecutor
from device import Device,Session,LinuxPTY,Synthetic

class DeviceTest(unittest.TestCase):
    def setUp(self):
        self.b=Synthetic()
        self.d=Device('port',self.b)
        self.a=self.d.acquire('A',True)

    def test_revoke(self):
        self.assertEqual(self.d.acquire('B',False),'denied')
        self.assertEqual(self.d.send('A',self.a,'x',b'a',False),'denied')
        self.assertEqual(self.d.send('B',self.a,'x',b'a',True),'stale')
        self.assertEqual(self.d.send('A',self.a,'x',b'a'*257,True),'invalid')
        self.assertEqual(self.b.writes,[])

    def test_reset(self):
        other=Device('port',self.b)
        s=other.acquire('A',True)
        self.assertEqual(s.generation,self.a.generation)
        self.assertEqual(other.send('A',self.a,'x',b'a',True),'stale')

    def test_concurrent(self):
        self.d.release('A',self.a)
        barrier=threading.Barrier(8,timeout=5)
        def attempt(i):
            barrier.wait()
            return self.d.acquire(str(i),True)
        with ThreadPoolExecutor(8) as p:
            results=list(p.map(attempt,range(8)))
        self.assertEqual(results.count('busy'),7)
        self.assertEqual(sum(isinstance(x,Session) for x in results),1)

    def test_uncertain(self):
        self.b.fail_after=True
        for rid,status in [('r','unknown'),('r','unknown'),('s','reconcile')]:
            self.assertEqual(self.d.send('A',self.a,rid,b'x',True),status)
        self.d.detach()
        self.d.attach()
        self.assertEqual(self.d.acquire('B',True),'reconcile')
        self.assertEqual(self.b.writes,[b'x'])

    def test_detach(self):
        self.d.detach()
        self.assertEqual(self.d.send('A',self.a,'x',b'a',True),'offline')
        self.d.attach()
        b=self.d.acquire('B',True)
        self.assertEqual(self.d.release('A',self.a),'stale')
        self.assertEqual(self.d.send('A',self.a,'x',b'a',True),'stale')
        self.assertEqual(self.d.send('B',b,'x',b'b',True),'sent')
        self.assertEqual(self.b.writes,[b'b'])

    @unittest.skipUnless(sys.platform.startswith('linux'),'Linux PTY required')
    def test_real_linux_pty(self):
        port=LinuxPTY()
        self.addCleanup(port.close)
        d=Device('private-pty',port)
        a=d.acquire('A',True)
        self.assertEqual(d.acquire('B',True),'busy')
        data=bytes(range(256))
        for _ in range(2):
            self.assertEqual(d.send('A',a,'1',data,True),'sent')
        self.assertEqual(d.send('A',a,'1',b'z',True),'conflict')
        self.assertEqual(d.release('A',a),'released')
        b=d.acquire('B',True)
        self.assertEqual(d.send('A',a,'2',b'late',True),'stale')
        self.assertEqual(d.send('B',b,'1',b'end',True),'sent')
        self.assertEqual(port.read(259),data+b'end')
