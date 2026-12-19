"""Guest program. Two isolated point-to-point links A--B and B--C."""
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time
from collections import Counter

from budget import BOOT
from durable import Durable
from quorum import Voter, choose, Unavailable

RULE = {'bytes': [65536, 65536], 'ops': [500, 500]}
CONFIG = (RULE, {'A': (1, RULE), 'B': (2, RULE)},
          {'x': ('A', 1, RULE), 'y': ('A', 1, RULE), 'z': ('B', 1, RULE)})
TABLES = ('scheduler', 'receipts', 'buckets', 'results')
STORE = '/state/queue.db'


def pack(db):
    return json.dumps([db.execute('SELECT * FROM '+t+' ORDER BY rowid').fetchall()
                       for t in TABLES], separators=(',', ':'))


def queue(snapshot=None):
    q = Durable(STORE, *CONFIG)
    q.db.execute('CREATE TABLE IF NOT EXISTS results(seq INTEGER PRIMARY KEY,leaf,payload)')
    if snapshot is not None:
        q.db.execute('BEGIN IMMEDIATE')
        for table, rows in zip(TABLES, json.loads(snapshot), strict=True):
            q.db.execute('DELETE FROM '+table)
            if rows:
                marks = ','.join('?'*len(rows[0]))
                q.db.executemany('INSERT INTO '+table+' VALUES('+marks+')', rows)
        q.restore()
        q.db.commit()
    return q


def work(q, start, end):
    for i in range(start, end):
        leaf, packet = q.pop('p'+str(i), 0)
        q.db.execute('INSERT INTO results VALUES(?,?,?)', (i, leaf, packet[::-1].hex()))


def check(q, end):
    trace = []
    for i, leaf, data in q.db.execute('SELECT * FROM results ORDER BY seq'):
        assert q.pop('p'+str(i), 0) == (leaf, bytes.fromhex(data)[::-1])
        trace.append(leaf)
    assert ''.join(trace) == ('xzzyzz'*10)[:end]
    return dict(Counter(trace))


def call(addr, *args):
    with socket.create_connection((addr, 8063), timeout=4) as sock:
        sock.sendall(json.dumps(args).encode()+b'\n')
        raw = sock.makefile('rb').readline(500000)
        if not raw:
            raise EOFError
        return json.loads(raw)


def serve(ready):
    voter = Voter('/state/votes.db')
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(('', 8063))
        server.listen()
        ready.set()
        while True:
            link, addr = server.accept()
            with link:
                link.settimeout(5)
                try:
                    args = json.loads(link.makefile('rb').readline(500000))
                    if args == ['ping']:
                        result = 'alive'
                    elif args == ['status']:
                        result = voter.db.execute('SELECT slot,ballot FROM votes ORDER BY slot').fetchall()
                    else:
                        result = voter.vote(*args)
                    link.sendall(json.dumps(result).encode()+b'\n')
                except (ValueError, OSError):
                    continue


def wait_for(addr):
    for _ in range(50):
        try:
            if call(addr,'ping') == 'alive':
                return
        except (OSError, EOFError):
            time.sleep(.3)
    raise TimeoutError(addr)


def network(role):
    addresses = {'A':['192.0.2.1'], 'B':['192.0.2.2','198.51.100.1'], 'C':['198.51.100.2']}
    for n, ip in enumerate(addresses[role]):
        dev = 'eth'+str(n)
        subprocess.run(['ip','addr','add',ip+'/30','dev',dev],check=True)
        subprocess.run(['ip','link','set',dev,'up'],check=True)
    event = threading.Event()
    threading.Thread(target=serve,args=(event,),daemon=True).start()
    event.wait()
    print('READY',role)


def run():
    role = Path('/proc/cmdline').read_text().split('role=')[1][0]
    cut = int(Path('/proc/cmdline').read_text().split('cut=')[1].split()[0])
    network(role)
    local = Voter('/state/votes.db')
    if role == 'A':
        q = queue()
        for leaf in 'xyz':
            for i in range(48):
                q.enqueue(leaf+str(i),leaf,os.urandom(32))
        work(q,0,cut)
        wait_for('192.0.2.2')
        peers = {'A':local.vote,'B':lambda *a:call('192.0.2.2',*a)}
        choose(peers,1,1,pack(q.db))
        print('CHOSEN',check(q,cut))
    elif role == 'B':
        stamp = Path('/state/boot')
        addr = '198.51.100.2'
        wait_for(addr)
        peers = {'B':local.vote,'C':lambda *a:call(addr,*a)}
        if not stamp.exists():
            while not local.db.execute('SELECT 1 FROM votes WHERE slot=1 AND value IS NOT NULL').fetchone():
                time.sleep(.2)
            while True:
                try:
                    call('192.0.2.1','ping')
                    time.sleep(.2)
                except (OSError, EOFError):
                    break
            assert call(addr,'status') == []
            try:
                choose({'B':local.vote},1,2)
            except Unavailable:
                print('MINORITY HELD')
            else:
                raise AssertionError('unsafe minority')
            q = queue(choose(peers,1,5))
            print('RESTORED',check(q,cut))
            work(q,cut,60)
            snapshot = choose(peers,2,5,pack(q.db))
            assert snapshot == pack(q.db)
            print('RECOVERED',check(q,60),call(addr,'status'))
            q.close()
            stamp.write_text(BOOT)
            os.sync()
            print('REBOOTING')
            subprocess.run(['reboot','-f'],check=True)
        else:
            assert stamp.read_text() != BOOT
            q = queue()
            snapshot = choose(peers,2,8)
            assert snapshot == pack(q.db)
            assert check(q,60) == {'x':10,'y':10,'z':40}
            before = q.db.execute("SELECT credit FROM buckets WHERE scope='root' AND kind='bytes'").fetchone()[0]
            assert before == (65536-60*32)*10**9
            assert q.pop('p60',0)[0] == 'x'
            after = q.db.execute("SELECT credit FROM buckets WHERE scope='root' AND kind='bytes'").fetchone()[0]
            assert before-after == 32*10**9
            assert q.db.execute('SELECT DISTINCT boot FROM buckets').fetchall() == [(BOOT,)]
            # Publish the post-reboot admission as a successor checkpoint.
            assert choose(peers,3,8,pack(q.db)) == pack(q.db)
            print('REBOOT VERIFIED',before,after,call(addr,'status'))
    while True:
        time.sleep(10)


if __name__ == '__main__':
    run()
