"""Cold replay after loss of every worker and the local work directory."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import time

from certified import Ledger, digest, public, require
import site15 as net
from site16 import listen, saved, store
from site17 import worker, trial


def persist(bundle):
    net.check_bundle(net.root,bundle)
    db=Ledger('archive.db',net.root,net.site)
    db.once('grant',bundle)
    db.close()


def produce():
    if net.site=='A':
        plan=net.make()
        with listen() as sock:
            net.serve(sock,'B',[plan,{'A':net.endorse(plan)}])
        net.pull('B',persist)
    else:
        def replicate(msg):
            bundle=net.second(msg)
            persist(bundle)
            return bundle
        bundle=net.pull('A',replicate)
        with listen() as sock:
            net.serve(sock,'A',bundle)


def archive():
    # No application worker from the production phase remains on this host.
    db=Ledger('archive.db',net.root,net.site)
    bundle=saved(db,'grant')
    db.close()
    net.check_bundle(net.root,bundle)
    print('archive',net.site,digest(bundle),flush=True)
    with listen() as sock:
        net.serve(sock,'C',bundle)


def start(site,mode,**kwargs):
    return subprocess.Popen([sys.executable,'-u',str(Path(__file__).resolve()),site,mode],**kwargs)


def load_from(peers):
    db=Ledger('remote.db',net.root,'C')
    def stage(bundle):
        store(db,net.root,bundle)
        return digest(bundle)
    end=net.deadline
    while time.monotonic()<end:
        for peer in peers:
            net.deadline=min(end,time.monotonic()+1.2)
            try:
                ref=net.pull(peer,stage)
                break
            except TimeoutError:
                pass
        else:
            continue
        break
    else:
        raise TimeoutError('no archive')
    db.db.execute('CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY,pid)')
    db.close()
    print('staged',peer,ref,flush=True)


def lose_workers():
    load_from('A')
    env=dict(os.environ,TRIAL_FAULTS='before31,after36,before40,after44')
    children=[start('C','worker',env=env) for _ in range(4)]
    try:
        codes=sorted(p.wait(timeout=30) for p in children)
        require(codes==[71,71,72,72])
        print('all workers stopped',codes,flush=True)
    finally:
        for p in children:
            if p.poll() is None:
                p.kill()
            p.wait()


def monitor():
    # This test harness has no queue state. A host boot facility is required.
    with tempfile.TemporaryDirectory() as folder:
        require(start('C','outage',cwd=folder).wait(timeout=170)==0)
    require(not Path(folder).exists())
    with tempfile.TemporaryDirectory() as fresh:
        require(start('C','boot',cwd=fresh).wait(timeout=170)==0)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    base=Path(__file__).resolve().parent
    net.site=sys.argv[1]
    net.root=json.loads((base/'trust.json').read_text())
    net.ips,net.port=net.root['addresses'],net.root['port']
    net.deadline=time.monotonic()+140
    require(public(base/'key.pem')==net.root['keys'][net.site])
    mode=sys.argv[2] if len(sys.argv)==3 else 'host'
    if net.site in ('A','B'):
        if mode=='host':
            require(start(net.site,'produce').wait(timeout=160)==0)
            archive()
        else:
            produce()
    elif mode=='host':
        monitor()
    elif mode=='worker':
        worker(net.root)
    else:
        # Only preinstalled identity, code and trust configuration survive.
        require(not list(Path.cwd().iterdir()))
        Path('key.pem').symlink_to(base/'key.pem')
        Path('trust.json').symlink_to(base/'trust.json')
        if mode=='outage':
            lose_workers()
        elif mode=='boot':
            load_from('AB')
            os.environ.pop('TRIAL_FAULTS',None)
            trial(net.root)
