"""Integer token buckets. Call debit inside the single writer's intent transaction."""
import time
from pathlib import Path
S=10**9
BOOT=Path('/proc/sys/kernel/random/boot_id').read_text().strip() if Path('/proc/sys/kernel/random/boot_id').exists() else 'test'

def validate(policy):
    if type(policy)!=dict or set(policy)!={'bytes','ops'}: raise ValueError('policy')
    for pair in policy.values():
        if type(pair)!=list or len(pair)!=2 or any(type(x)!=int or not 0<x<2**31 for x in pair):
            raise ValueError('rate or burst')

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS buckets(scope,kind,boot,tick,credit,PRIMARY KEY(scope,kind))')

def debit(db,limits,size,now=None,boot=BOOT):
    if now is None: now=time.monotonic_ns()
    if type(size)!=int or size<=0: raise ValueError('size')
    rows=[]
    wait=0
    for scope,policy in limits.items():
        validate(policy)
        for kind,cost in [('bytes',size),('ops',1)]:
            rate,burst=policy[kind]
            if cost>burst: return 'oversize',0
            old=db.execute('SELECT boot,tick,credit FROM buckets WHERE scope=? AND kind=?',(scope,kind)).fetchone()
            if old is None: available=burst*S
            elif old[0]!=boot or old[1]>now: return 'clock_hold',0
            else: available=min(burst*S,old[2]+(now-old[1])*rate)
            remaining=available-cost*S
            if remaining<0: wait=max(wait,(-remaining+rate-1)//rate)
            rows.append((scope,kind,boot,now,remaining))
    if wait: return 'throttled',wait
    db.executemany('INSERT OR REPLACE INTO buckets VALUES(?,?,?,?,?)',rows)
    return 'admitted',0
