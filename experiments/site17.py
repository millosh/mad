"""One signed remote grant, competing resident workers, no restart list."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from certified import Ledger, digest, public, require, sign, verify
import site15 as base
from site16 import saved, staged, store, receipt
import vm_node as state


def receive(log):
    root=base.root
    while time.monotonic()<base.deadline:
        try:
            with base.connect('B') as sock:
                req=[digest(root),'C','B',os.urandom(16).hex()]
                base.send(sock,[req,sign('key.pem','pull16',req)])
                msg,sig=base.read(sock)
                verify(root['keys']['B'],'reply16',[req,digest(msg)],sig)
                store(log,root,msg)
                proof=sign('key.pem','stage16',receipt(root,msg))
                base.send(sock,proof)
                verify(root['keys']['B'],'confirmed16',proof,base.read(sock))
                return
        except (OSError,EOFError):
            if staged(log,root) is not None:
                # Receipt delivery is separate from the prior right to replay.
                print('sender confirmation unknown')
                return
            time.sleep(.3)
    raise TimeoutError('staging')


def advance(log,plan,hook=lambda point,index: None):
    """Commit result, queue and progress as one durable record."""
    db=log.db
    db.execute('BEGIN IMMEDIATE')
    try:
        progress=saved(log,'progress')
        ref=digest(plan)
        if progress is None:
            pos,snapshot=plan['start'],plan['snapshot']
        else:
            old,pos,snapshot=progress
            require(old==ref and plan['start']<pos<=plan['end'])
        if pos==plan['end']:
            require(saved(log,'output') is not None)
            db.commit()
            return None
        state.STORE=':memory:'
        q=state.queue(snapshot)
        try:
            state.check(q,pos)
            state.work(q,pos,pos+1)
            snapshot=state.pack(q.db)
            if pos+1==plan['end']:
                state.check(q,plan['end'])
                log.once('output',q.db.execute('SELECT * FROM results ORDER BY seq').fetchall())
        finally:
            q.close()
        db.execute("INSERT OR REPLACE INTO ledger VALUES('progress',?)",
                   (json.dumps([ref,pos+1,snapshot]).encode(),))
        db.execute('INSERT INTO audit VALUES(?,?)',(pos,os.getpid()))
        hook('before',pos)
        db.commit()
        hook('after',pos)
        return pos
    except BaseException:
        db.rollback()
        raise


def worker(root):
    log=Ledger('remote.db',root,'C')
    bundle=staged(log,root)
    require(bundle is not None)
    def fault(point,pos):
        # At most one crash per requested point, whichever worker holds the lock.
        if point+str(pos) in os.environ.get('TRIAL_FAULTS','').split(','):
            try:
                Path(point+str(pos)).touch(exist_ok=False)
            except FileExistsError:
                return
            print('injected',point,pos,os.getpid(),flush=True)
            os._exit(71 if point=='before' else 72)
    while advance(log,bundle[0],fault) is not None:
        time.sleep(.005)
    log.close()


def trial(root):
    log=Ledger('remote.db',root,'C')
    if staged(log,root) is None:
        receive(log)
    plan=staged(log,root)[0]
    log.db.execute('CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY,pid)')
    # Start all workers once. Observe exits without assigning responsibility.
    children=[subprocess.Popen([sys.executable,'-u',__file__,'C','worker']) for _ in range(4)]
    try:
        codes=[p.wait(timeout=35) for p in children]
        require(0 in codes and set(codes)<={0,71,72})
    finally:
        for p in children:
            if p.poll() is None:
                p.kill()
            p.wait()
    audit=log.db.execute('SELECT seq FROM audit ORDER BY seq').fetchall()
    require(audit==[(i,) for i in range(plan['start'],plan['end'])])
    state.STORE=':memory:'
    q=state.queue(plan['snapshot'])
    state.work(q,plan['start'],plan['end'])
    rows=q.db.execute('SELECT * FROM results ORDER BY seq').fetchall()
    require(digest(rows)==digest(saved(log,'output')))
    print('exits',sorted(codes),'commits',len(audit),'results',state.check(q,60),digest(rows))
    q.close()
    log.close()


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    base.site=sys.argv[1]
    base.root=json.loads(Path('trust.json').read_text())
    base.ips,base.port=base.root['addresses'],base.root['port']
    base.deadline=time.monotonic()+125
    require(public('key.pem')==base.root['keys'][base.site])
    if base.site in ('A','B'):
        from site16 import execute
        execute(base.site,'source' if base.site=='A' else 'send')
    elif len(sys.argv)==3:
        worker(base.root)
    else:
        trial(base.root)
