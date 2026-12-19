"""Two-host experiment over a trusted private link. No public listener or remote code."""
import json
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import tempfile
import time

from durable import Durable

RULE = {'bytes': [65536, 65536], 'ops': [500, 500]}
CONFIG = (RULE, {'A': (1, RULE), 'B': (2, RULE)},
          {'x': ('A', 1, RULE), 'y': ('A', 1, RULE), 'z': ('B', 1, RULE)})


def transform(job):
    service, generation, seq, leaf, data = job
    return [service, generation, seq, leaf, bytes.fromhex(data)[::-1].hex()]


def send(channel, item):
    channel.sendall(json.dumps(item).encode() + b'\n')


def receive(channel):
    packet = bytearray()
    end = time.monotonic() + 4
    while len(packet) < 2048:
        channel.settimeout(max(.001, end-time.monotonic()))
        byte = channel.recv(1)
        if not byte:
            raise EOFError
        if byte == b'\n':
            return json.loads(packet)
        packet.extend(byte)
        if time.monotonic() >= end:
            raise TimeoutError
    raise ValueError('oversized frame')


def remote(address, port, token):
    with socket.create_connection((address, port), 8) as link:
        send(link, token)
        for i in range(8):
            job = receive(link)
            reply = transform(job)
            if i == 7:
                if job[0].endswith('exit'):
                    os._exit(23)
                time.sleep(3)
            send(link, reply)
            expected = 'stale' if i == 7 else 'ok'
            if receive(link) != expected:
                raise AssertionError('unexpected receipt')
        print('delayed result rejected')


def commit(db, result):
    # This resource is the only place a worker can publish an effect.
    service, epoch, seq, leaf, output = result
    db.execute('BEGIN IMMEDIATE')
    try:
        n = db.execute("""INSERT INTO effects SELECT ?,?, ?,?
            FROM owner WHERE name=? AND epoch=?""",
            (seq, epoch, leaf, output, service, epoch)).rowcount
        db.commit()
        return 'ok' if n else 'stale'
    except BaseException:
        db.rollback()
        raise


def trial(conn, path, mode):
    service = secrets.token_hex(8) + '-' + mode
    q = Durable(path, *CONFIG)
    db = q.db
    db.execute("CREATE TABLE owner(name PRIMARY KEY,epoch,credit)")
    db.execute("INSERT INTO owner VALUES(?,1,1)", (service,))
    db.execute("CREATE TABLE effects(seq INTEGER PRIMARY KEY,epoch,leaf,output)")
    for leaf in 'xyz':
        for i in range(48):
            q.enqueue(leaf+str(i), leaf, bytes([i])+os.urandom(31))
    def job(epoch, i):
        leaf, data = q.pop('dispatch-'+str(i))
        return [service, epoch, i, leaf, data.hex()]
    try:
        for i in range(60):
            request = job(1, i)
            send(conn, request)
            if not select.select([conn], [], [], 1.5)[0]:
                raise TimeoutError
            reply = receive(conn)
            if reply != transform(request):
                raise ValueError('wrong result')
            send(conn, commit(db, reply))
    except (EOFError, OSError):
        detected = time.monotonic()
    else:
        raise AssertionError('no fault')
    # Fence the previous worker before starting its replacement.
    if db.execute("""UPDATE owner SET epoch=epoch+1,credit=credit-1
                     WHERE name=? AND epoch=1 AND credit>0""", (service,)).rowcount != 1:
        raise RuntimeError('no recovery credit')
    q.close()
    q = Durable(path, *CONFIG)
    db = q.db
    start = db.execute("SELECT count(*) FROM effects").fetchone()[0]
    with subprocess.Popen([sys.executable, __file__, 'worker'], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as child:
        try:
            for seq in range(start, 60):
                task = job(2, seq)
                print(json.dumps(task), file=child.stdin, flush=True)
                answer = json.loads(child.stdout.readline())
                if answer != transform(task) or commit(db, answer) != 'ok':
                    raise AssertionError('replacement failed')
                if seq == start:
                    delay = round(1000*(time.monotonic()-detected))
        finally:
            child.stdin.close()
    if mode == 'delay':
        late = receive(conn)
        if late != transform(request) or commit(db, late) != 'stale':
            raise AssertionError('stale commit')
        send(conn, 'stale')
    counts = dict(db.execute("SELECT leaf,count(*) FROM effects GROUP BY leaf"))
    if start != 7 or counts != dict(x=10, y=10, z=40):
        raise AssertionError((start, counts))
    print(mode, 'remote', start, 'local', 60-start, 'first replacement ms', delay,
          'effects', counts, flush=True)
    q.close()


def survive(address, peer, port, token):
    with socket.socket() as listener, tempfile.TemporaryDirectory() as directory:
        listener.bind((address, port))
        listener.listen(2)
        listener.settimeout(90)
        for mode in ('exit', 'delay'):
            conn, addr = listener.accept()
            with conn:
                if addr[0] != peer or not secrets.compare_digest(receive(conn), token):
                    raise PermissionError
                trial(conn, Path(directory)/mode, mode)


if __name__ == '__main__':
    if sys.argv[1] == 'worker':
        for line in sys.stdin:
            print(json.dumps(transform(json.loads(line))), flush=True)
    elif sys.argv[1] == 'survive':
        survive(sys.argv[2], sys.argv[3], int(sys.argv[4]), os.environ['PAIR_TOKEN'])
    elif sys.argv[1] == 'remote':
        remote(sys.argv[2], int(sys.argv[3]), os.environ['PAIR_TOKEN'])
