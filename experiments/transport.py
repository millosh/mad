"""Bounded sockets for TCP streams and connected UDP on an isolated rump bus."""
from pathlib import Path
import os,subprocess,uuid,time
from network import read_exact

class Stack:
    def __init__(self,bus,address,peers):
        self.host=address
        self.peers=frozenset(peers)
        self.handles={}
        self.proc=subprocess.Popen([str(Path(__file__).resolve().with_name('transport')),
            str(bus),f'192.0.2.{address}',str(os.getpid())],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
        try:
            if read_exact(self.proc.stdout,6)!=b'ready\n':raise OSError('startup')
        except BaseException:
            self.stop()
            raise

    def stop(self):
        if self.proc.poll() is None:self.proc.kill()
        self.proc.wait()
        self.handles.clear()
        self.proc.stdin.close()
        self.proc.stdout.close()

    def call(self,op,h=None,host=1,port=1,data=b'',n=0):
        if op in (1,2,6) and len(self.handles)>=64:raise BufferError('socket limit')
        fd=-1 if h is None else self.handles[h][0]
        if not 0<=n<=32768:raise ValueError('size')
        if op in (3,4) and ((host,port) not in self.peers or (op==3 and host!=self.host)):
            raise PermissionError('endpoint')
        if op in (7,8) and not n: raise ValueError('empty')
        try:
            self.proc.stdin.write(f'{op} {fd} {host} {port} {n}\n'.encode())
            while data:
                count=self.proc.stdin.write(data)
                if not count: raise EOFError
                data=data[count:]
            line=b''
            while not line.endswith(b'\n'):
                line+=read_exact(self.proc.stdout,1)
            value,err=map(int,line.split())
            if op==8 and value>=0:return read_exact(self.proc.stdout,value)
        except (OSError,EOFError):
            self.stop()
            raise
        if value<0:raise OSError(err,'rump operation failed')
        if op in (1,2,6):
            key=uuid.uuid4().hex
            self.handles[key]=(value,'udp' if op==2 else 'tcp')
            return key
        if op==9:del self.handles[h]
        return value

    def open(self,protocol):return self.call({'tcp':1,'udp':2}[protocol])
    def bind(self,h,port):return self.call(3,h,self.host,port)
    def connect(self,h,host,port):return self.call(4,h,host,port)
    def listen(self,h):return self.call(5,h)
    def accept(self,h):return self.call(6,h)
    def send(self,h,data):
        if type(data)!=bytes:raise TypeError
        return self.call(7,h,data=data,n=len(data))
    def receive(self,h,n):return self.call(8,h,n=n)
    def close(self,h):return self.call(9,h)
    def shutdown_write(self,h):return self.call(10,h)
