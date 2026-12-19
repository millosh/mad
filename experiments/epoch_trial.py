"""Run with roles A, B and C on a trusted isolated network. A exits with code 73."""
import json
import os
from pathlib import Path
from functools import partial
import random
import secrets
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from epochs import Journal, decide, install, read, record, Unavailable
import vm_node as state


def wait(fn,seconds=100):
    deadline = time.monotonic()+seconds
    while time.monotonic()<deadline:
        try:
            value = fn()
            if value:
                return value
        except (OSError,EOFError):
            pass
        time.sleep(.1)
    raise TimeoutError('condition')


def wire(value):
    return json.dumps(value).encode()+b'\n'


class Endpoint(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class Handler(socketserver.StreamRequestHandler):
    timeout = 5
    def handle(self):
        node = self.server.node
        if self.client_address[0] not in node.hosts.values():
            return
        token, sender, target, args = json.loads(self.rfile.readline(750000))
        if (not secrets.compare_digest(node.token,token) or target!=node.name
                or node.hosts.get(sender)!=self.client_address[0]):
            return
        self.wfile.write(wire(node.reply(sender,*args)))


class Node:
    def __init__(self,name,hosts,port,home):
        self.name,self.hosts,self.port,self.home = name,hosts,port,home
        self.token = os.environ['MAD_TRIAL_TOKEN']
        self.lock = threading.Lock()
        self.split = self.done = False
        self.winner = None
        self.path = home/'journal.db'
        self.db = threading.local()
        self.server = Endpoint(self.address(name),Handler)
        self.server.node = self
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def address(self,k):
        return self.hosts[k], self.port + int(k=='D')

    def reply(self,sender,method,*args):
        with self.lock:
            if not hasattr(self.db,'log'):
                self.db.log = Journal(self.path,self.name)
            log = self.db.log
            if method=='ping':
                return True
            if method=='gate':
                self.split = args[0]
                return True
            if method=='minority':
                # The coordinator can observe the test but cannot cast C's votes.
                pass
            elif self.split and sender != self.name:
                return None
            elif method=='finish':
                self.done = True
                return True
            elif method=='elected':
                return self.winner
            elif method in ('get','seed','stage','activate','vote'):
                return getattr(log,method)(*args)
            else:
                raise ValueError(method)
        try:
            decide(self.call,args[0],2,args[1])
        except Unavailable:
            return 'held'
        raise AssertionError('minority committed')

    def call(self,k,*args):
        if k == self.name:
            return self.reply(k,*args)
        if self.split and args[0] in ('get','stage','vote','activate'):
            raise OSError('test partition')
        with socket.create_connection(self.address(k),timeout=4,
                                       source_address=(self.hosts[self.name],0)) as sock:
            sock.sendall(wire([self.token,self.name,k,args]))
            raw = sock.makefile('rb').readline(750000)
            if not raw:
                raise EOFError
            return json.loads(raw)

    def failed(self):
        try:
            return not self.call('A','ping')
        except (OSError,EOFError):
            return True

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


def resume(base,start,end,group):
    n,_,snapshot = read(base)
    q = state.queue(snapshot)
    state.check(q,start)
    state.work(q,start,end)
    state.check(q,end)
    result = record(n+1,group,state.pack(q.db))
    q.close()
    return result


def initial(node,cut):
    call = node.call
    group = {k:k for k in 'ABC'}
    wait(lambda: all(call(k,'ping') for k in group))
    q = state.queue()
    for leaf in 'xyz':
        for i in range(48):
            q.enqueue(leaf+str(i),leaf,os.urandom(32))
    genesis = record(0,group,state.pack(q.db))
    q.close()
    assert all(call(k,'seed',genesis) for k in group)
    # C had prepared with A, but persisted only its own acceptance before the split.
    losing = resume(genesis,0,1,group)
    for k in 'AC':
        assert call(k,'vote',0,'next',1,None) == [0,None]
    assert call('C','vote',0,'next',1,losing) == [1,losing]
    call('C','gate',True)
    assert call('C','minority',genesis,losing) == 'held'
    chosen,acks = decide(call,genesis,3,resume(genesis,0,7,group))
    assert acks==['A','B'] and chosen!=losing
    assert install(call,genesis,chosen,acks)==['A','B']
    call('C','gate',False)
    # Query a different majority and repair C's unchosen tail.
    recovered,proof = decide(call,genesis,4,subset='BC')
    assert recovered==chosen
    assert len(install(call,genesis,recovered,proof))==3
    assert all(call(k,'get',1)==chosen for k in group)
    print('minority held, divergent proposal reconciled',flush=True)
    smaller = {k:k for k in 'BC'}
    decision,acks = decide(call,chosen,1,resume(chosen,7,29,smaller))
    def fail(count):
        if count == cut:
            print('coordinator exiting after staged copies',count,flush=True)
            os._exit(73)
    fail(0)
    install(call,chosen,decision,acks,fail)
    raise AssertionError('missing failure')


def compete(node,base):
    for i in range(30):
        time.sleep(random.uniform(.02,.20)*min(4,i+1))
        try:
            name,_ = decide(node.call,base,10+2*i+int(node.name=='C'),node.name,'elect','BC')
            return name
        except Unavailable:
            continue
    raise TimeoutError('election')


def recover(node,cut):
    call = node.call
    base = wait(lambda:call(node.name,'get',1))
    wait(node.failed)
    node.winner = compete(node,base)
    partner = 'C' if node.name=='B' else 'B'
    print('elected',node.winner,flush=True)
    if node.name != node.winner:
        wait(lambda:node.done)
        return
    wait(lambda:call(partner,'elected')==node.name)
    held = [k for k in 'BC' if call(k,'get',2,False)]
    assert len(held)==cut and not any(call(k,'get',2) for k in 'BC')
    chosen,proof = decide(call,base,100,subset='BC')
    assert install(call,base,chosen,proof)==['B','C']
    assert install(call,base,chosen,proof)==['B','C']
    print('resumed chosen plan from',len(held),'staged, 0 active',flush=True)
    # Provision a fresh logical voter on the winning site, never on A.
    node.hosts['D'] = node.hosts[node.name]
    child = subprocess.Popen([sys.executable,__file__,'D',str(node.port),str(cut),
                              *(node.hosts[k] for k in 'ABCD')])
    try:
        wait(lambda:call('D','ping'),10)
        assert call('D','vote',3,'next',1,None) is None
        group = {'B':'B','C':'C','D':node.name}
        larger,proof = decide(call,chosen,1,resume(chosen,29,45,group),subset='BC')
        assert len(install(call,chosen,larger,proof))==3
        final = resume(larger,45,60,{'B':'B','C':'C'})
        try:
            decide(call,larger,2,final,subset=[node.name,'D'])
        except Unavailable:
            print('colocated majority held',flush=True)
        else:
            raise AssertionError('single site authorized')
        result,proof = decide(call,larger,3,final,subset=[partner,'D'])
        assert len(proof)==2 and 'D' in proof
        assert install(call,larger,result,proof)==['B','C']
        assert all(call(k,'get',4)==final for k in 'BC')
        assert call('D','vote',4,'next',4,None) is None
        q = state.queue(read(result)[2])
        print('membership 3/2/3/2, matching snapshots',state.check(q,60),flush=True)
        q.close()
        call('D','finish')
        assert child.wait(8)==0
        call(partner,'finish')
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    _,name,port,cut,*ips=sys.argv
    assert len(set(ips[:3]))==3 and int(cut) in (0,1,2)
    hosts = dict(zip('ABCD' if name=='D' else 'ABC',ips,strict=True))
    with tempfile.TemporaryDirectory(dir='.') as work:
        state.STORE = str(Path(work)/'state.db')
        node = Node(name,hosts,int(port),Path(work))
        try:
            if name=='A':
                initial(node,int(cut))
            elif name=='D':
                wait(lambda:node.done)
            else:
                recover(node,int(cut))
        finally:
            node.stop()
