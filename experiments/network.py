"""Local MAD echo provider. Linux host, two isolated NetBSD stacks per incarnation."""
import fcntl,json,os,select,socket,sqlite3,subprocess,sys,time,uuid
from pathlib import Path
from recovery import Recovery
from budget import setup,debit,validate
from driver_owner import recv,send

ROOT=Path(__file__).resolve().parent
def provision(path,byte_rate=16,op_rate=4):
    path.mkdir(mode=0o700)
    cfg=dict(module=str(uuid.uuid4()),device=str(uuid.uuid4()),service='net.echo8',
             policy={'bytes':[byte_rate,16],'ops':[op_rate,2]})
    (path/'manifest.json').write_text(json.dumps(cfg))
    return cfg

def read_exact(pipe,n):
    data=b''
    until=time.monotonic()+5
    while len(data)<n:
        if not select.select([pipe],[],[],max(0,until-time.monotonic()))[0]: raise TimeoutError
        v=os.read(pipe.fileno(),n-len(data))
        if not v: raise EOFError
        data+=v
    return data

def echo(client,data):
    if client.stdin.write(data)!=8: raise OSError
    return read_exact(client.stdout,8)

def request(db,cfg,g,client,q):
    if not isinstance(q,dict) or set(q)!={'id','generation','payload'}: return 'invalid'
    key=q['id']
    if type(q['generation'])!=int or q['generation']!=g: return 'stale'
    if type(key)!=str or not 1<=len(key)<=64 or type(q['payload'])!=str: return 'invalid'
    try: data=bytes.fromhex(q['payload'])
    except ValueError: return 'invalid'
    if len(data)!=8:return 'invalid'
    old=db.execute('SELECT data,result FROM receipts WHERE id=?',(key,)).fetchone()
    if old:
        if old[0]!=data:return 'conflict'
        return ('cached',old[1].hex()) if old[1] else 'unknown'
    with db:
        status,wait=debit(db,{cfg['device']:cfg['policy']},16)
        if status!='admitted':return (status,wait)
        db.execute('INSERT INTO receipts VALUES(?,?,NULL)',(key,data))
    out=echo(client,data)
    if out!=data: raise OSError('invalid echo')
    with db: db.execute('UPDATE receipts SET result=? WHERE id=?',(out,key))
    return ('ok',out.hex())

def bootstrap(path):
    # exec replaces the launcher. No service depends on its original caller.
    return subprocess.Popen([sys.executable,str(ROOT/'network.py'),str(path.absolute())],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,start_new_session=True)

def owner(path):
    os.umask(0o077)
    oldfd=os.environ.pop('MAD6_REEXEC_LOCK',None)
    inherited=os.environ.pop('MAD7_HANDOFF',oldfd)
    lock=open(path/'lock','a') if inherited is None else os.fdopen(int(inherited),'a')
    if not os.path.samestat(os.stat(path/'lock'),os.fstat(lock.fileno())): return 73
    os.set_inheritable(lock.fileno(),False)
    try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return 73
    cfg=json.loads((path/'manifest.json').read_text())
    validate(cfg['policy'])
    db=sqlite3.connect(path/'state.db')
    db.execute('PRAGMA synchronous=FULL')
    setup(db)
    db.execute('CREATE TABLE IF NOT EXISTS receipts(id PRIMARY KEY,data,result)')
    db.execute('CREATE TABLE IF NOT EXISTS config(k PRIMARY KEY,cfg,generation)')
    canon=json.dumps(cfg,sort_keys=True)
    with db:
        db.execute('INSERT OR IGNORE INTO config VALUES(1,?,0)',(canon,))
        if db.execute('SELECT cfg FROM config').fetchone()[0]!=canon: return 74
        db.execute('UPDATE config SET generation=generation+1')
        g=db.execute('SELECT generation FROM config').fetchone()[0]
    endpoint=path/'endpoint'
    endpoint.unlink(missing_ok=True)
    instance=str(uuid.uuid4())
    bus='bus-'+instance
    children=[]
    try:
        for role in ['server','client']:
            p=subprocess.Popen([str(ROOT/'net6'),role,bus,str(os.getpid())],cwd=path,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
            children.append(p)
            if read_exact(p.stdout,6)!=b'ready\n': raise OSError('bootstrap failed')
        if echo(p,b'MADprobe')!=b'MADprobe': raise OSError('probe failed')
        with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as listener:
            listener.bind(str(endpoint))
            listener.listen(8)
            listener.settimeout(.3)
            recovery=Recovery(path)
            while all(c.poll() is None for c in children):
                recovery.tick()
                try: conn,_=listener.accept()
                except socket.timeout: continue
                with conn:
                    conn.settimeout(1)
                    try: q=recv(conn)
                    except (OSError,EOFError,ValueError,RecursionError): continue
                    if q=={'op':'describe'}:
                        result=dict(**cfg,pid=os.getpid(),generation=g,instance=instance,workers=[c.pid for c in children])
                    else: result=request(db,cfg,g,p,q)
                    try: send(conn,result=result)
                    except OSError: pass
    except (OSError,EOFError) as exc:
        print('backend unavailable:',repr(exc),file=sys.stderr)
    finally:
        endpoint.unlink(missing_ok=True)
        for c in children:
            if c.poll() is None:c.terminate()
            c.wait()
        (path/bus).unlink(missing_ok=True)
        db.close()
    # One automatic replacement after backend loss. Retain the same kernel lock.
    if oldfd is None:
        os.set_inheritable(lock.fileno(),True)
        os.environ['MAD6_REEXEC_LOCK']=str(lock.fileno())
        os.execv(sys.executable,[sys.executable,str(ROOT/'network.py'),str(path)])
    return 75

if __name__=='__main__':sys.exit(owner(Path(sys.argv[1])))
