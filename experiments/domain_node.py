"""Five guests, private links, durable initial majority A/B/D."""
import os
from pathlib import Path
import subprocess
import threading
import time
from vm_node import queue, pack, work, check, call, wait_for, serve
from quorum import Voter, Unavailable

LINKS = ('AB','AD','BD','BC','BE')


def addresses(role):
    return {edge[1-edge.index(role)]: (f'192.0.2.{4*i+1+edge.index(role)}',
                                      f'192.0.2.{4*i+2-edge.index(role)}')
            for i, edge in enumerate(LINKS) if role in edge}


def decide(voters,slot,ballot,value=None):
    if not set(voters)<=set('ABCDE'):
        raise ValueError('unknown voter')
    def phase(body):
        replies=[]
        for vote in voters.values():
            try:
                r=vote(slot,ballot,body)
            except (OSError,EOFError):
                continue
            if r is not None:
                replies.append(r)
        if len(replies)<3:
            raise Unavailable
        return replies
    prior,data=max(phase(None),key=lambda x:x[0])
    if prior:
        value=data
    if value is None:
        raise Unavailable
    phase(value)
    return value


def run():
    role=Path('/proc/cmdline').read_text().split('role=')[1][0]
    peers=addresses(role)
    for i,(ip,_) in enumerate(peers.values()):
        dev=f'eth{i}'
        subprocess.run(['ip','addr','add',ip+'/30','dev',dev],check=True)
        subprocess.run(['ip','link','set',dev,'up'],check=True)
    ready=threading.Event()
    threading.Thread(target=serve,args=(ready,),daemon=True).start()
    ready.wait()
    local=Voter('/state/votes.db')
    def voters(names):
        return {k:(local.vote if k==role else
                   lambda *args,k=k:call(peers[k][1],*args)) for k in names}
    for _,addr in peers.values():
        wait_for(addr)
    print('READY',role)
    if role=='A':
        q=queue()
        for leaf in 'xyz':
            for i in range(48):
                q.enqueue(leaf+str(i),leaf,os.urandom(32))
        work(q,0,29)
        decide(voters('ABD'),1,1,pack(q.db))
        print('CHOSEN',check(q,29))
    if role=='B':
        while not local.db.execute('SELECT 1 FROM votes WHERE value IS NOT NULL').fetchone():
            time.sleep(.2)
        while True:
            try:
                call(peers['A'][1],'ping')
            except (OSError,EOFError):
                break
            time.sleep(.2)
        time.sleep(.5)
        for ballot in range(2,10):
            try:
                snap=decide(voters('BCE'),1,ballot)
            except Unavailable:
                print('HELD without quorum',ballot)
                time.sleep(1)
                continue
            q=queue(snap)
            print('RESTORED',check(q,29))
            work(q,29,60)
            assert decide(voters('BCE'),2,2,pack(q.db))==pack(q.db)
            print('RECOVERED',check(q,60),'ballot',ballot)
            break
    while True:
        time.sleep(10)


if __name__=='__main__':
    run()
