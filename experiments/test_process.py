import os,sys,subprocess,select,socket,time,tempfile,unittest
from pathlib import Path
from driver_owner import recv,send

def pair():
    a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    a.settimeout(4)
    return a,b

def submit(s,rid,data,seconds=5):
    send(s,id=rid,hex=data.hex(),until_ns=time.monotonic_ns()+int(seconds*1e9))
    return recv(s)['status']

def call(s,*args):
    status=submit(s,*args)
    return recv(s)['status'] if status=='queued' else status

class Fixture:
    def __init__(self,case):
        self.case=case
        d=tempfile.TemporaryDirectory()
        case.addCleanup(d.cleanup)
        self.folder=d.name
        self.master,slave=os.openpty()
        case.addCleanup(os.close,self.master)
        self.path=os.ttyname(slave)
        os.close(slave)

    def start(self,mode='normal',width=8,expected='ready'):
        ends=[pair() for _ in range(5)]
        left,right=zip(*ends)
        for s in left: self.case.addCleanup(s.close)
        fds=[s.fileno() for s in right]
        proc=subprocess.Popen([sys.executable,str(Path(__file__).with_name('driver_owner.py')),
              self.folder,self.path,str(fds[0]),mode,str(width),*map(str,fds[1:])],pass_fds=fds)
        for s in right: s.close()
        def stop():
            if proc.poll() is None:
                for endpoint in left: endpoint.close()
                try: proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        self.case.addCleanup(stop)
        info=recv(left[0])
        self.instance=info.get("instance")
        self.case.assertEqual(info['status'],expected)
        if expected=='ready': self.case.assertEqual(info['pid'],proc.pid)
        return proc,left[0],left[1:]

    def verify(self,data):
        got=b''
        while len(got)<len(data):
            self.case.assertTrue(select.select([self.master],[],[],2)[0])
            got+=os.read(self.master,4096)
        self.case.assertEqual(got,data)
        self.case.assertFalse(select.select([self.master],[],[],.03)[0])

@unittest.skipUnless(sys.platform.startswith('linux'),'Linux private PTY')
class Processes(unittest.TestCase):
    def test_independent(self):
        a,b=Fixture(self),Fixture(self)
        p,_,x=a.start()
        q,_,y=b.start()
        self.assertNotEqual(p.pid,q.pid)
        a.start(expected='owned')
        # The client operates in another interpreter without a device descriptor.
        code="""import socket,sys
from test_process import call
s=socket.socket(fileno=int(sys.argv[1]))
s.settimeout(4)
print(call(s,'r',b'client'))
"""
        result=subprocess.check_output([sys.executable,'-c',code,str(x[0].fileno())],
                  cwd=Path(__file__).parent,pass_fds=(x[0].fileno(),))
        self.assertEqual(result,b'sent\n')
        a.verify(b'client')
        p.kill()
        p.wait(timeout=3)
        self.assertEqual(call(y[0],'r',b'survivor'),'sent')
        b.verify(b'survivor')
        _,_,z=a.start()
        self.assertEqual(call(z[0],'r',b'client'),'sent')
        self.assertEqual(call(z[0],'r',b'changed'),'conflict')
        self.assertEqual(call(z[1],'r',b'other'),'sent')
        a.verify(b'other')

    def test_launcher_channel_gone(self):
        f=Fixture(self)
        p,ctl,x=f.start()
        ctl.close()
        time.sleep(.12)
        self.assertEqual(call(x[2],'r',b'alive'),'sent')
        f.verify(b'alive')
        for endpoint in x: endpoint.close()
        self.assertEqual(p.wait(timeout=3),0)

    def test_queue(self):
        f=Fixture(self)
        _,gate,clients=f.start('gate',3)
        a,b,c,d=clients
        self.assertEqual(submit(a,'a',b'a'),'queued')
        self.assertEqual(submit(b,'b',b'b'),'queued')
        self.assertEqual(submit(c,'c',b'c',-1),'queued')
        self.assertEqual(submit(d,'d',b'd'),'busy')
        b.close()
        gate.send(b'1')
        self.assertEqual(recv(a)['status'],'sent')
        self.assertEqual(recv(c)['status'],'expired')
        self.assertEqual(call(d,'d',b'd'),'sent')
        f.verify(b'ad')

    def test_fifo(self):
        f=Fixture(self)
        _,gate,clients=f.start('gate')
        for i in [3,1,2,0]:
            self.assertEqual(submit(clients[i],'a',bytes([i])),'queued')
        gate.send(b'1')
        for s in clients: self.assertEqual(recv(s)['status'],'sent')
        f.verify(bytes([3,1,2,0]))

    def test_crash_boundaries(self):
        for mode,exitcode in [('before',74),('after',75),('receipt',76)]:
            with self.subTest(mode=mode):
                f=Fixture(self)
                p,_,x=f.start(mode)
                self.assertEqual(submit(x[0],'r',b'x'),'queued')
                self.assertEqual(p.wait(timeout=3),exitcode)
                _,_,y=f.start()
                committed=mode=='receipt'
                self.assertEqual(call(y[0],'r',b'x'),'sent' if committed else 'unknown')
                self.assertEqual(call(y[1],'s',b'y'),'sent' if committed else 'reconcile')
                f.verify({'before':b'','after':b'x','receipt':b'xy'}[mode])

    def test_virtual_ports(self):
        from virtual_port import Receiver,frame
        f=Fixture(self)
        p,_,x=f.start('framed')
        # Header-shaped payload on port zero must remain opaque.
        a,b=frame(1,b'not-from-one'),bytes(range(256))
        self.assertEqual(call(x[0],'same',a),'sent')
        self.assertEqual(call(x[1],'same',b),'sent')
        self.assertEqual(call(x[0],'same',a),'sent')
        x[0].close()
        self.assertEqual(call(x[1],'later',b'ok'),'sent')
        r=Receiver()
        n=len(a)+len(b)+2+12
        while n:
            self.assertTrue(select.select([f.master],[],[],2)[0])
            data=os.read(f.master,min(n,3))
            self.assertTrue(data)
            n-=len(data)
            r.feed(data)
        self.assertEqual(r.outputs,[[a],[b,b'ok'],[],[]])
        self.assertFalse(r.pending)
        f.verify(b'')
        p.kill()
        p.wait(timeout=3)
        f.start(expected='incompatible')

    def test_invalid_frame(self):
        from virtual_port import Receiver
        for data in (b'\x00\x04\x00\x01',b'\x00\x01\x00\x00'):
            with self.assertRaises(ValueError): Receiver().feed(data)
