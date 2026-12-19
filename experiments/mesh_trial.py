"""Three trusted hosts, isolated per-run ports, one terminal handoff per workload."""
import json
import os
import random
import secrets
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from pathlib import Path

from quorum import Voter, choose, Unavailable
import vm_node as state


def voter(path):
    db = Voter(path)
    for line in sys.stdin:
        args = json.loads(line)
        if args[0] == 'read':
            row = db.db.execute('SELECT value FROM votes WHERE slot=?', (args[1],)).fetchone()
            reply = row[0] if row else None
        else:
            reply = db.vote(*args)
        print(json.dumps(reply), flush=True)


class Replica:
    def __init__(self, home, identity):
        self.identity = identity
        self.child = subprocess.Popen([sys.executable, __file__, 'voter', str(home/identity)],
                                      text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def ask(self, *args):
        print(json.dumps(args), file=self.child.stdin, flush=True)
        return json.loads(self.child.stdout.readline())

    def stop(self):
        self.child.kill()
        self.child.wait()
        self.child.stdin.close()
        self.child.stdout.close()


class Site:
    def __init__(self, home, name):
        self.home, self.name = home, name
        self.lock = threading.Lock()
        self.old = Replica(home, name)
        self.new = None
        self.stage = 'live'
        self.plan = None

    def request(self, method, *args):
        with self.lock:
            if self.old and self.old.child.poll() is not None:
                self.old.stop()
                self.old = None
                self.stage = 'down'
            if method == 'stage':
                return self.stage
            if method == 'read':
                return self.old.ask('read',args[0]) if self.old else None
            if method == 'old':
                slot, ballot, value = args
                if not self.old or slot not in (1,2):
                    return None
                if slot == 1 and self.old.ask('read',2) is not None:
                    return None
                if slot == 2 and self.old.ask('read',1) is None:
                    return None
                return self.old.ask(*args)
            if method == 'install':
                plan, snapshot = args
                if self.plan:
                    return self.new.identity if self.plan == plan and self.new.ask('read',1) == snapshot else False
                winner, lost, fresh = json.loads(plan)
                if (self.name == lost) != (self.old is None):
                    return False
                if self.old and [self.old.ask('read',i) for i in (1,2)] != [snapshot,plan]:
                    return False
                # Install the checkpoint before participating in epoch two.
                if (winner not in ('A','B','C') or winner == lost or lost not in ('A','B','C')
                    or not isinstance(fresh,str) or not fresh.startswith(lost+'-')
                    or len(fresh) != 18 or any(c not in '0123456789abcdef' for c in fresh[2:])):
                    return False
                identity = fresh if self.old is None else self.name+'-next'
                new = Replica(self.home, identity)
                if new.ask(1,1,snapshot) != [1,snapshot] or new.ask('read',1) != snapshot:
                    new.stop()
                    raise IOError('copy failed')
                self.new, self.plan = new, plan
                self.stage = 'installed'
                return identity
            if method == 'next':
                plan, slot, ballot, value = args
                if self.new is None or self.plan != plan or slot != 2:
                    return None
                return self.new.ask(slot,ballot,value)
            if method == 'verify':
                return bool(self.new and self.new.ask('read',2) == args[0])
            if method == 'finished':
                if not self.new or not self.new.ask('read',2):
                    return False
                self.stage = 'done'
                return True
            raise ValueError(method)

    def crash(self):
        with self.lock:
            self.old.child.kill()

    def close(self):
        for rep in (self.old,self.new):
            if rep:
                rep.stop()


def encode(x):
    return json.dumps(x).encode()+b'\n'


class Handler(socketserver.StreamRequestHandler):
    timeout = 6
    def handle(self):
        if self.client_address[0] not in self.server.addresses.values():
            return
        data = json.loads(self.rfile.readline(500000))
        if not secrets.compare_digest(self.server.token,data[0]):
            return
        self.wfile.write(encode(self.server.site.request(*data[1:])))


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def wait(test, timeout=100):
    until = time.monotonic()+timeout
    while time.monotonic()<until:
        try:
            if test():
                return
        except (OSError, EOFError):
            pass
        time.sleep(.08)
    raise TimeoutError('phase deadline')


def elect(name, peers, lost):
    # Both survivors may start immediately. Each has a disjoint ballot sequence.
    candidate = json.dumps([name,lost,lost+'-'+secrets.token_hex(8)])
    for attempt in range(1,26):
        time.sleep(random.uniform(.01,.12)*min(5,attempt))
        ballot = 4*attempt + ord(name)-ord('A')
        try:
            return choose(peers,2,ballot,candidate)
        except Unavailable:
            continue
    raise Unavailable('election stalled')


def complete(name, call, plan, members, cut, home):
    winner, lost, fresh = json.loads(plan)
    assert winner == name
    snapshots = [call(k,'read',1) for k in members if k != lost]
    assert snapshots[0] and snapshots[0] == snapshots[1]
    assert all(call(k,'read',2) == plan for k in members if k != lost)
    # No old majority may extend the old checkpoint after the terminal slot.
    for k in members:
        assert call(k,'old',1,999,None) is None
        assert call(k,'next',plan,2,2,None) is None
    identities = {k:call(k,'install',plan,snapshots[0]) for k in members}
    assert identities[lost] == fresh and len(set(identities.values())) == 3
    state.STORE = str(home/'resumed.db')
    q = state.queue(snapshots[0])
    state.check(q,cut)
    state.work(q,cut,60)
    counts = state.check(q,60)
    result = state.pack(q.db)
    q.close()
    # Require the replacement in a two-vote decision. Then teach the third.
    pair = {k:partial(call,k,'next',plan) for k in (name,lost)}
    assert choose(pair,2,2,result) == result
    all_new = {k:partial(call,k,'next',plan) for k in members}
    assert choose(all_new,2,3) == result
    assert all(call(k,'verify',result) for k in members)
    print('RECOVER',lost,'winner',name,'cut',cut,'final',counts,
          'new voter required, 3 copies matched, stale and premature votes refused',flush=True)
    for k in members:
        assert call(k,'finished')


def trial(name, addresses, port, lost, cut, home, token):
    site = Site(home,name)
    with Server((addresses[name],port),Handler) as srv:
        srv.site,srv.token,srv.addresses = site,token,addresses
        threading.Thread(target=srv.serve_forever,daemon=True).start()

        def call(k,*args):
            if k == name:
                return site.request(*args)
            with socket.create_connection((addresses[k],port),timeout=6,
                                          source_address=(addresses[name],0)) as sock:
                sock.sendall(encode([token,*args]))
                line = sock.makefile('rb').readline(500000)
                if not line:
                    raise EOFError
                return json.loads(line)
        try:
            if name == lost:
                wait(lambda: all(call(k,'stage') == 'live' for k in addresses))
                state.STORE = str(home/'initial.db')
                q = state.queue()
                for leaf in 'xyz':
                    for i in range(48):
                        q.enqueue(leaf+str(i),leaf,os.urandom(32))
                state.work(q,0,cut)
                data = state.pack(q.db)
                q.close()
                peers = {k:partial(call,k,'old') for k in addresses}
                assert choose(peers,1,1,data) == data
                assert all(call(k,'read',1) == data for k in addresses)
                site.crash()
                print('STOPPED',name,cut,flush=True)
            else:
                wait(lambda: call(lost,'stage') == 'down')
                peers = {k:partial(call,k,'old') for k in addresses if k!=lost}
                plan = elect(name,peers,lost)
                print('AGREED',lost,json.loads(plan)[0],flush=True)
                with site.lock:
                    site.stage = 'agreed'
                if json.loads(plan)[0] == name:
                    wait(lambda: all(call(k,'stage') == 'agreed' for k in peers))
                    complete(name,call,plan,addresses,cut,home)
            wait(lambda: site.request('stage') == 'done')
        finally:
            srv.shutdown()
            site.close()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    if sys.argv[1] == 'voter':
        voter(sys.argv[2])
    else:
        _,name,port,*ips = sys.argv
        addresses = dict(zip('ABC',ips,strict=True))
        if len(set(ips)) != 3 or name not in addresses:
            raise ValueError('membership')
        for i,lost in enumerate('ABCABC'):
            with tempfile.TemporaryDirectory() as root:
                trial(name,addresses,int(port)+i,lost,(7,29,59,59,7,29)[i],
                      Path(root),os.environ['MAD_TRIAL_TOKEN']+str(i))
