"""One-seed discovery, signed handoff and simultaneous loss on isolated lab links."""
import json
import os
from pathlib import Path
import secrets
import socket
import socketserver
import subprocess
import sys
import threading
import time
from certified import (Ledger, challenge, digest, inspect, invitation, new_key, public,
                       require, sign, verify)
from scale12 import Pool
import vm_node as state


def wait(fn,limit=100):
    end=time.monotonic()+limit
    while time.monotonic()<end:
        try:
            out=fn()
            if out:
                return out
        except (OSError,EOFError):
            pass
        time.sleep(.15)
    raise TimeoutError('phase deadline')


def wire(x):
    return json.dumps(x).encode()+b'\n'


def call(ip,new,*args):
    with socket.create_connection((ip,port+int(new)),timeout=8,source_address=(own,0)) as sock:
        sock.sendall(wire([token,*args]))
        data=sock.makefile('rb').readline(400000)
        if not data:
            raise EOFError
        return json.loads(data)


def resume(snapshot):
    state.STORE='restored.db'
    q=state.queue(snapshot)
    state.check(q,7)
    pool=Pool(4,live=True)
    trace=[]
    i=7
    try:
        for tick in range(32):
            cpu=0 if tick==2 else 4
            memory=2 if 3<=tick<=4 else 8
            n=pool.resize(60-i,cpu,memory)
            trace.append(n)
            for _ in range(2):
                batch=[q.pop('p'+str(j),0) for j in range(i,min(i+n,60))]
                answers=pool.batch([v for _,v in batch])
                for (leaf,_),answer in zip(batch,answers):
                    q.db.execute('INSERT INTO results VALUES(?,?,?)',(i,leaf,answer.hex()))
                    i+=1
            if i==60 and not n:
                break
        require(i==60 and not n and pool.starts==pool.stops)
        counts=state.check(q,60)
        print('replay',counts,'slots',trace,'starts',pool.starts,'stops',pool.stops,flush=True)
        return digest(q.db.execute('SELECT * FROM results ORDER BY seq').fetchall())
    finally:
        pool.close()
        q.close()


class Server(socketserver.ThreadingTCPServer):
    daemon_threads=True
    allow_reuse_address=True


class Handler(socketserver.StreamRequestHandler):
    timeout=10
    def handle(self):
        raw=json.loads(self.rfile.readline(400000))
        if not secrets.compare_digest(token,raw[0]):
            return
        self.wfile.write(wire(request(*raw[1:])))


def request(method,*args):
    global deadline,package,receipt,finished
    with lock:
        allowed = ('hello','seal') if mode=='old' else ('prove','carry','package','receipt','result','done')
        require(method in (*allowed,'ping','stop','ready'))
        if method=='ready':
            return bool(discovered)
        if method=='ping':
            return True
        if method=='stop':
            require(not deadline and time.time()<args[0]<time.time()+45)
            deadline=args[0]
            return True
        if method=='hello':
            message=[digest(root),site,own,seed,card,args[0]]
            return [message,sign('old.pem','hello',message)]
        if method=='prove':
            return sign('next.pem','presence',[digest(card),args[0]])
        if method=='seal':
            plan=args[0]
            require(plan['members']==discovered)
            ledger=Ledger('old.db',root,site)
            try:
                return ledger.seal(plan,'old.pem',int(time.time()))
            finally:
                ledger.close()
        if method=='carry':
            require(site=='B' and package is None)
            inspect(root,args[0])
            Path('portable.json').write_bytes(wire(args[0]))
            package=args[0]
            return True
        if method=='package':
            return package
        if method=='receipt':
            return receipt
        if method=='result':
            return finished
        if method=='done':
            complete.set()
            return True
    raise ValueError('unknown request')


def discover():
    cards={}
    links={}
    ip=own
    for _ in range(3):
        nonce=secrets.token_hex(16)
        msg,sig=wait(lambda:call(ip,False,'hello',nonce))
        anchor,identity,endpoint,referral,offered,returned=msg
        require(anchor==digest(root) and returned==nonce and ip==endpoint)
        require(identity in root['keys'] and identity not in cards)
        verify(root['keys'][identity],'hello',msg,sig)
        proof=wait(lambda:call(ip,True,'prove',nonce))
        require(challenge(root,offered,nonce,proof,int(time.time()))==identity)
        cards[identity]=offered
        links[identity]=ip
        ip=referral
    require(ip==own and len(set(links.values()))==3)
    return links,cards


def old():
    links,cards=discover()
    discovered.update(cards)
    print('discovered',sorted(cards),flush=True)
    if site=='A':
        wait(lambda:all(call(ip,new,'ready') for ip in links.values() for new in (False,True)))
        state.STORE='original.db'
        q=state.queue()
        for leaf in 'xyz':
            for i in range(48):
                q.enqueue(leaf+str(i),leaf,os.urandom(32))
        state.work(q,0,7)
        plan=dict(epoch=1,root=digest(root),members=cards,snapshot=state.pack(q.db))
        q.close()
        votes={k:call(ip,False,'seal',plan) for k,ip in links.items()}
        require(call(links['B'],True,'carry',[plan,votes]))
        end=int(time.time())+12
        for ip in links.values():
            for new in (True,False):
                require(call(ip,new,'stop',end))
    wait(lambda:deadline)
    time.sleep(max(0,deadline-time.time()))
    os._exit(73)


def gone(ip,new):
    try:
        call(ip,new,'ping')
        return False
    except (OSError,EOFError):
        return True


def successor():
    global receipt,finished,package
    links,cards=discover()
    discovered.update(cards)
    end=wait(lambda:deadline)
    if site=='A':
        time.sleep(max(0,end-time.time()))
        os._exit(74)
    time.sleep(max(0,end-time.time()+1))
    wait(lambda:all(gone(ip,False) for ip in links.values()) and gone(links['A'],True))
    peer=links['C' if site=='B' else 'B']
    if site=='B':
        package=json.loads(Path('portable.json').read_text())
    else:
        require(package is None)
        package=wait(lambda:call(peer,True,'package'))
    require(package[0]['members']==cards)
    log=Ledger('new.db',root,site)
    receipt=log.stage(package,'next.pem')
    other='C' if site=='B' else 'B'
    receipts={site:receipt,other:wait(lambda:call(peer,True,'receipt'))}
    snapshot=log.activate(package,receipts)
    log.close()
    print('old offline, successor quorum verified',flush=True)
    finished=resume(snapshot)
    require(wait(lambda:call(peer,True,'result'))==finished)
    require(call(peer,True,'done'))
    require(complete.wait(15))
    print('matching results',flush=True)


def start():
    new_key('next.pem')
    require(public('old.pem')==root['keys'][site])
    Path('offer').write_bytes(wire(invitation(root,site,'old.pem','next.pem',int(time.time())+360)))
    children=[subprocess.Popen([sys.executable,__file__,mode,*sys.argv[2:]]) for mode in ('old','new')]
    try:
        codes=[p.wait(160) for p in children]
        require(codes==[73,74 if site=='A' else 0])
        print(site,'process exits',codes,flush=True)
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait()


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    _,mode,site,own,seed,number=sys.argv
    port=int(number)
    root=json.loads(Path('root.json').read_text())
    token=os.environ['MAD_TRIAL_TOKEN']
    discovered={}
    deadline=0
    package=receipt=finished=None
    lock=threading.Lock()
    complete=threading.Event()
    if mode=='start':
        start()
    else:
        card=json.loads(Path('offer').read_text())
        with Server((own,port+int(mode=='new')),Handler) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            (old if mode=='old' else successor)()
