"""Fault injection at the durable handoff boundary of the 0.15 three-site lab."""
from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import time

from certified import Ledger, canonical, digest, public, require, sign, verify
import site15 as base


def saved(log, name):
    row=log.db.execute('SELECT body FROM ledger WHERE kind=?',(name,)).fetchone()
    return None if row is None else json.loads(row[0])


def receipt(root, bundle):
    return [digest(root),'C',digest(bundle),'staged']


def verify_receipt(root,bundle,proof):
    verify(root['keys']['C'],'stage16',receipt(root,bundle),proof)


def store(log,root,bundle,interrupt=False):
    base.check_bundle(root,bundle)
    log.db.execute('BEGIN IMMEDIATE')
    try:
        log.once('bundle',bundle)
        log.once('receipt',receipt(root,bundle))
        if interrupt:
            os._exit(71)
        log.db.commit()
    except BaseException:
        log.db.rollback()
        raise


def staged(log,root):
    bundle=saved(log,'bundle')
    marker=saved(log,'receipt')
    if bundle is None:
        require(marker is None)
        return None
    base.check_bundle(root,bundle)
    require(marker==receipt(root,bundle))
    return bundle


def listen():
    sock=socket.socket()
    sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    sock.bind((base.ips[base.site],base.port))
    sock.listen(2)
    sock.settimeout(2)
    return sock


def deliver(log):
    bundle=saved(log,'outbox')
    base.check_bundle(base.root,bundle)
    with listen() as listener:
        while time.monotonic()<base.deadline:
            try:
                with listener.accept()[0] as sock:
                    sock.settimeout(6)
                    require(sock.getpeername()[0]==base.ips['C'])
                    req,sig=base.read(sock)
                    require(req[:3]==[digest(base.root),'C','B'] and len(req)==4)
                    verify(base.root['keys']['C'],'pull16',req,sig)
                    base.send(sock,[bundle,sign('key.pem','reply16',[req,digest(bundle)])])
                    proof=base.read(sock)
                    verify_receipt(base.root,bundle,proof)
                    log.once('confirmed',proof)
                    base.send(sock,sign('key.pem','confirmed16',proof))
                    print('confirmed',digest(bundle),flush=True)
                    return
            except EOFError:
                if saved(log,'retry') is None:
                    log.once('retry',True)
                    print('outbox retained, restart sender',flush=True)
                    os._exit(73)
                print('missing receipt, keep pending',flush=True)
            except (OSError,ValueError,TypeError,IndexError):
                continue
    raise TimeoutError('delivery')


def remote(mode):
    log=Ledger('remote.db',base.root,'C')
    prior=staged(log,base.root)
    if mode=='after':
        require(prior is None and saved(log,'output') is None)
        print('no committed package, replay held',flush=True)
    if mode=='ack':
        require(prior is not None)
        print('package survives lost receipt',flush=True)
    while time.monotonic()<base.deadline:
        try:
            with base.connect('B') as sock:
                req=[digest(base.root),'C','B',os.urandom(16).hex()]
                base.send(sock,[req,sign('key.pem','pull16',req)])
                bundle,sig=base.read(sock)
                verify(base.root['keys']['B'],'reply16',[req,digest(bundle)],sig)
                store(log,base.root,bundle,interrupt=mode=='before')
                if mode=='after':
                    os._exit(72)
                require(staged(log,base.root)==prior==bundle)
                proof=sign('key.pem','stage16',receipt(base.root,bundle))
                base.send(sock,proof)
                verify(base.root['keys']['B'],'confirmed16',proof,base.read(sock))
                print('acknowledged',digest(bundle),flush=True)
                log.close()
                return
        except (OSError,EOFError):
            time.sleep(.3)
    raise TimeoutError('receiver')


def execute(site,mode):
    base.site=site
    base.root=json.loads(Path('trust.json').read_text())
    base.ips,base.port=base.root['addresses'],base.root['port']
    base.deadline=time.monotonic()+125
    require(public('key.pem')==base.root['keys'][site])
    if site=='A':
        with listen() as listener:
            plan=base.make()
            base.serve(listener,'B',[plan,{'A':base.endorse(plan)}])
        print('source closed',flush=True)
    elif site=='B':
        log=Ledger('sender.db',base.root,'B')
        if mode=='send':
            def save(msg):
                log.once('outbox',base.second(msg))
            base.pull('A',save)
        else:
            require(saved(log,'confirmed') is None and saved(log,'retry'))
        deliver(log)
        log.close()
    elif mode=='replay':
        log=Ledger('remote.db',base.root,'C')
        require(staged(log,base.root) is not None)
        log.close()
        base.restore()
    else:
        remote(mode)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    site=sys.argv[1]
    if len(sys.argv)>2:
        execute(site,sys.argv[2])
    else:
        steps={'A':[('source',0)],'B':[('send',73),('restart',0)],
               'C':[('before',71),('after',72),('ack',0),('replay',0),('replay',0)]}
        for mode,expected in steps[site]:
            result=subprocess.run([sys.executable,'-u',__file__,site,mode],timeout=140)
            require(result.returncode==expected)
            print(site,mode,expected,flush=True)
