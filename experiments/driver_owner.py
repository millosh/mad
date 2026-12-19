import budget
"""Linux private PTY owner. Start via the test fixture, never a privileged daemon."""
import fcntl, json, os, queue, re, socket, sqlite3, sys, threading, time, tty
from pathlib import Path
from virtual_port import frame
from identity import Registry

def send(s, **obj):
    s.send(json.dumps(obj).encode())

def recv(s):
    data, _, flags, _ = s.recvmsg(2048)
    if not data:
        raise EOFError
    if flags & socket.MSG_TRUNC:
        raise ValueError('oversize')
    return json.loads(data)

def decode(q):
    if type(q)!=dict or set(q)!={'id','hex','until_ns'}:
        raise ValueError
    rid,raw,until=q['id'],q['hex'],q['until_ns']
    if type(rid)!=str or not re.fullmatch('[A-Za-z0-9_.-]{1,64}',rid):
        raise ValueError
    if type(raw)!=str or not re.fullmatch('(?:[0-9a-f]{2}){1,256}',raw):
        raise ValueError
    if type(until)!=int or not 0<until<2**63:
        raise ValueError
    return rid,bytes.fromhex(raw),until

def client(s,actor,bus,registry):
    # One request per endpoint until terminal outcome. Close to cancel queued work.
    try:
        while True:
            try:
                q=recv(s)
                if registry and actor==registry.admin:
                    item=q
                elif registry:
                    if type(q)!=dict or type(q.get('generation'))!=int: raise ValueError
                    item=(q.pop('generation'),decode(q))
                else: item=decode(q)
            except (ValueError,RecursionError):
                send(s,status='invalid')
                continue
            reply=queue.Queue(1)
            try:
                bus.put_nowait((s,actor,item,reply))
            except queue.Full:
                send(s,status='busy')
                continue
            send(s,status='queued')
            send(s,status=reply.get())
    except (EOFError,OSError):
        pass
    finally:
        s.close()

def disconnected(s):
    try:
        return not s.recv(1,socket.MSG_PEEK|socket.MSG_DONTWAIT)
    except BlockingIOError:
        return False
    except OSError:
        return True

def perform(db,fd,s,actor,item,fault,registry):
    channel=actor
    if registry:
        if actor==registry.admin: return registry.control(item)
        generation,item=item
        state=registry.state(registry.slots[actor])
        if generation!=state['generation']: return 'stale'
        if state['phase']!='running': return state['phase']
        actor=state['device']
        channel=state['channel']
    rid,data,until=item
    if disconnected(s): return 'cancelled'
    prev=db.execute('SELECT payload,status FROM log WHERE actor=? AND id=?',(actor,rid)).fetchone()
    if prev:
        if prev[0]!=data: return 'conflict'
        return 'sent' if prev[1]=='sent' else 'unknown'
    if registry and registry.renew is None and (state['used']+len(data)>state['bytes'] or state['operations']>=state['ops']):
        return 'quota'
    if db.execute("SELECT 1 FROM log WHERE status='intent' LIMIT 1").fetchone():
        return 'reconcile'
    if time.monotonic_ns()>=until: return 'expired'
    with db:
        if registry and registry.renew:
            policy=registry.renew
            status,_=budget.debit(db,{'parent':policy['parent'],actor:policy['device']},len(data)+4)
            if status!='admitted': return status
        db.execute("INSERT INTO log VALUES(?,?,?,'intent')",(actor,rid,data))
    # The only writer. A live request can still be cancelled before the write.
    if disconnected(s) or time.monotonic_ns()>=until:
        with db:
            db.execute('DELETE FROM log WHERE actor=? AND id=?',(actor,rid))
        return 'expired' if time.monotonic_ns()>=until else 'cancelled'
    wire=frame(channel,data) if registry or fault=="framed" else data
    if fault=='before': os._exit(74)
    try:
        if os.write(fd,wire)!=len(wire): return 'unknown'
    except OSError:
        return 'unknown'
    if fault=='after': os._exit(75)
    with db:
        db.execute("UPDATE log SET status='sent' WHERE actor=? AND id=?",(actor,rid))
    if fault=='receipt': os._exit(76)
    return 'sent'

def main(folder,path,control,fault,width,*channels):
    ctl=socket.socket(fileno=int(control))
    if not re.fullmatch('/dev/pts/[0-9]+',path): raise ValueError('private PTY required')
    fd=os.open(path,os.O_RDWR|os.O_NOCTTY|os.O_NONBLOCK|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        send(ctl,status='owned')
        return
    lock=os.open(Path(folder)/'owner.lock', os.O_CREAT|os.O_RDWR,0o600)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        send(ctl,status='owned')
        return
    tty.setraw(fd,tty.TCSANOW)
    db=sqlite3.connect(Path(folder)/'owner.db')
    db.execute('PRAGMA synchronous=FULL')
    db.execute('CREATE TABLE IF NOT EXISTS log(actor,id,payload,status,PRIMARY KEY(actor,id))')
    manifest=Path(folder)/'bindings.json'
    profile='managed' if manifest.exists() else 'framed' if fault=='framed' else 'raw'
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY,profile)')
        db.execute('INSERT OR IGNORE INTO config VALUES(1,?)',(profile,))
        if db.execute('SELECT profile FROM config WHERE id=1').fetchone()[0]!=profile:
            send(ctl,status='incompatible')
            return
    registry=None
    if profile=='managed':
        try: registry=Registry(db,json.loads(manifest.read_text()),len(channels))
        except (ValueError,TypeError,KeyError):
            send(ctl,status='incompatible')
            return
    bus=queue.Queue(int(width))
    workers=[]
    for actor,ch in enumerate(channels):
        worker=threading.Thread(target=client,args=(socket.socket(fileno=int(ch)),actor,bus,registry),daemon=True)
        workers.append(worker)
        worker.start()
    send(ctl,status='ready',pid=os.getpid(),instance=registry.instance if registry else None)
    # Test-only entry gate for deterministic queue pressure.
    if fault=='gate': ctl.recv(1)
    ctl.close()
    while True:
        try:
            s,actor,item,reply=bus.get(timeout=.05)
        except queue.Empty:
            if not any(w.is_alive() for w in workers): break
            continue
        reply.put(perform(db,fd,s,actor,item,fault,registry))
    db.close()
    os.close(fd)
    os.close(lock)

if __name__=='__main__': main(*sys.argv[1:])
