"""One serialized owner per device. No paths, driver loading or arbitrary ioctls from clients."""
from dataclasses import dataclass
from threading import Lock
from uuid import uuid4

@dataclass(frozen=True)
class Session:
    device: str
    incarnation: str
    generation: int
    actor: str

class Device:
    def __init__(self, device, backend, *, incarnation=None):
        self.device=device
        self.backend=backend
        self.incarnation=incarnation or uuid4().hex
        self.generation=0
        self.active=None
        self.seen={}
        self.lock=Lock()
        self.online=True
        self.uncertain=False

    def acquire(self,actor,allowed):
        with self.lock:
            if not allowed: return 'denied'
            if not self.online: return 'offline'
            if self.uncertain: return 'reconcile'
            if self.active is not None: return 'busy'
            self.generation+=1
            self.active=Session(self.device,self.incarnation,self.generation,actor)
            return self.active

    def release(self,actor,session):
        with self.lock:
            if not self.valid(actor,session): return 'stale'
            self.active=None
            return 'released'

    def valid(self,actor,session):
        return isinstance(session,Session) and session==self.active and actor==session.actor

    def send(self,actor,session,rid,payload,allowed):
        with self.lock:
            if not allowed: return 'denied'
            if not self.online: return 'offline'
            if not self.valid(actor,session): return 'stale'
            if type(rid)!=str or not 1<=len(rid)<=64 or type(payload)!=bytes or not 1<=len(payload)<=256:
                return 'invalid'
            key=(actor,rid)
            if key in self.seen:
                old,status=self.seen[key]
                return status if old==payload else 'conflict'
            if self.uncertain: return 'reconcile'
            try:
                self.backend.write(payload)
                status='sent'
            except OSError:
                self.uncertain=True
                status='unknown'
            self.seen[key]=(payload,status)
            return status

    def detach(self):
        with self.lock:
            self.online=False
            self.active=None

    def attach(self):
        with self.lock:
            self.online=True

class Synthetic:
    def __init__(self):
        self.writes=[]
        self.fail_after=False

    def write(self,data):
        self.writes.append(data)
        if self.fail_after: raise OSError('lost confirmation')

class LinuxPTY:
    """Private new Linux PTY only. No user terminal or external device."""
    def __init__(self):
        import pty,tty,sys,os
        if not sys.platform.startswith('linux'): raise RuntimeError('Linux only')
        self.master,self.slave=pty.openpty()
        try: tty.setraw(self.slave)
        except BaseException:
            self.close()
            raise

    def write(self,data):
        import os
        if os.write(self.master,data)!=len(data): raise OSError('partial write')

    def read(self,n):
        import select,os
        buf=b''
        while len(buf)<n:
            if not select.select([self.slave],[],[],1)[0]: raise TimeoutError()
            part=os.read(self.slave,n-len(buf))
            if not part: raise EOFError()
            buf+=part
        return buf

    def close(self):
        import os
        os.close(self.master)
        os.close(self.slave)
