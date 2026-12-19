"""Three provisioned lab peers. Separate old-site replicas and remote replay."""
from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import time
from certified import (Ledger, public, canonical, digest, verify_votes, sign,
                       require, verify)
import vm_node as state
from quorum import Voter, choose, Unavailable


def check_plan(root,plan):
    require(set(plan)=={'root','target','start','end','snapshot','effect'})
    require(plan['root']==digest(root) and plan['target']=='C'
            and plan['start']==29 and plan['end']==60 and plan['effect']=='pure-reverse')


def check_bundle(root,bundle):
    plan,sigs=bundle
    check_plan(root,plan)
    require(set(sigs)=={'A','B'})
    verify_votes(root['keys'],'replay15',plan,sigs)
    return plan


def make():
    state.STORE='work.db'
    q=state.queue()
    for leaf in 'xyz':
        for i in range(48):
            q.enqueue(leaf+str(i),leaf,os.urandom(32))
    state.work(q,0,29)
    print('source',state.check(q,29),flush=True)
    snap=state.pack(q.db)
    q.close()
    return dict(root=digest(root),target='C',start=29,end=60,snapshot=snap,effect='pure-reverse')


def endorse(plan):
    check_plan(root,plan)
    log=Ledger('seal.db',root,site)
    log.once('replay15',plan)
    log.close()
    return sign('key.pem','replay15',[site,digest(plan)])


def send(sock,msg):
    sock.sendall(canonical(msg)+b'\n')


def read(sock):
    data=sock.makefile('rb').readline(400000)
    if not data:
        raise EOFError
    return json.loads(data)


def connect(name):
    return socket.create_connection((ips[name],port),timeout=6,source_address=(ips[site],0))


def serve(listener,peer,msg):
    while time.monotonic()<deadline:
        try:
            with listener.accept()[0] as sock:
                sock.settimeout(6)
                require(sock.getpeername()[0]==ips[peer])
                ch,sig=read(sock)
                require(ch[:3]==[digest(root),peer,site] and len(ch)==4)
                verify(root['keys'][peer],'pull15',ch,sig)
                send(sock,[msg,sign('key.pem','reply15',[ch,digest(msg)])])
                require(read(sock)==digest(msg))
                return
        except (OSError,EOFError,ValueError,TypeError):
            continue
    raise TimeoutError(peer)


def pull(name,stage):
    nonce=os.urandom(16).hex()
    challenge=[digest(root),site,name,nonce]
    proof=sign('key.pem','pull15',challenge)
    while time.monotonic()<deadline:
        try:
            with connect(name) as sock:
                send(sock,[challenge,proof])
                msg,sig=read(sock)
                verify(root['keys'][name],'reply15',[challenge,digest(msg)],sig)
                result=stage(msg)
                send(sock,digest(msg))
                return result
        except (OSError,EOFError):
            time.sleep(.4)
    raise TimeoutError(name)


def second(msg):
    plan,sigs=msg
    check_plan(root,plan)
    require(set(sigs)=={'A'})
    verify(root['keys']['A'],'replay15',['A',digest(plan)],sigs['A'])
    state.STORE='work.db'
    q=state.queue(plan['snapshot'])
    print('replica',state.check(q,29),flush=True)
    q.close()
    return [plan,dict(A=sigs['A'],B=endorse(plan))]


def stage(msg):
    check_bundle(root,msg)
    log=Ledger('remote.db',root,'C')
    log.once('bundle',msg)
    log.close()


def restore():
    log=Ledger('remote.db',root,'C')
    plan=check_bundle(root,json.loads(log.db.execute(
        "SELECT body FROM ledger WHERE kind='bundle'").fetchone()[0]))
    voter=Voter('minority.db')
    try:
        choose({'C':voter.vote},2,4,'new')
    except Unavailable:
        print('minority write held',flush=True)
    else:
        raise AssertionError
    state.STORE='remote-work.db'
    q=state.queue(plan['snapshot'])
    before=state.check(q,29)
    state.work(q,29,60)
    after=state.check(q,60)
    rows=q.db.execute('SELECT * FROM results ORDER BY seq').fetchall()
    log.once('output',rows)
    print('remote replay',before,after,digest(rows),flush=True)
    q.close()
    log.close()


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    root=json.loads(Path('trust.json').read_text())
    site=sys.argv[1]
    ips,port=root['addresses'],root['port']
    require(public('key.pem')==root['keys'][site])
    deadline=time.monotonic()+135
    if site in 'AB':
        with socket.socket() as listener:
            listener.bind((ips[site],port))
            listener.listen(2)
            listener.settimeout(3)
            if site=='A':
                plan=make()
                serve(listener,'B',[plan,{'A':endorse(plan)}])
            else:
                serve(listener,'C',pull('A',second))
        print(site,'closed',flush=True)
    elif len(sys.argv)==2:
        pull('B',stage)
        for peer in 'AB':
            while time.monotonic()<deadline:
                try:
                    with connect(peer):
                        time.sleep(.25)
                except OSError:
                    break
            else:
                raise TimeoutError(peer)
        print('both endpoints offline',flush=True)
        os.execv(sys.executable,[sys.executable,__file__,'C','restore'])
    else:
        restore()
