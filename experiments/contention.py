"""Compare two ways to share a serialized resource. All actors always want work."""
from collections import deque,Counter
from device import Device,Synthetic,Session
if not __debug__: raise RuntimeError("assertions required")
import csv
from pathlib import Path

def trial(n,policy,outage):
    b=Synthetic()
    d=Device('port',b,incarnation='test')
    ready=deque(str(i) for i in range(n))
    wins=Counter()
    late=[]
    stats=Counter()
    events=[]
    for t in range(3*n):
        if outage and t==n:
            d.detach()
            stats['offline_ticks']+=2
        if outage and t==n+2: d.attach()
        for who,old in late:
            status=d.send(who,old,'late',b'!',True)
            assert status in ('offline','stale')
            stats['rejected_late']+=1
        late=[]
        candidates=ready if policy=='retry' else [ready[0]]
        holder=None
        for who in candidates:
            session=d.acquire(who,True)
            if isinstance(session,Session):
                assert holder is None
                holder=who,session
            else:
                assert session in ('busy','offline')
                stats[session]+=1
        if not holder: continue
        who,session=holder
        data=str(t).encode()
        for _ in range(2):
            assert d.send(who,session,str(t),data,True)=='sent'
        events.append(data)
        wins[who]+=1
        assert d.release(who,session)=='released'
        late.append(holder)
        if policy=='fifo': ready.rotate(-1)
    assert b.writes==events and len(events)==3*n-stats['offline_ticks']
    if policy=='fifo': assert len(wins)==n and max(wins.values())-min(wins.values())<=1
    return dict(peers=n,policy=policy,outage=outage,writes=len(events),
                served=len(wins),busy=stats['busy'],offline=stats['offline'],
                rejected_late=stats['rejected_late'],max_wins=max(wins.values()))

if __name__=='__main__':
    rows=[]
    for n in (4,16,64,256):
        for p in ('retry','fifo'):
            for outage in (False,True):
                a=trial(n,p,outage)
                assert a==trial(n,p,outage)
                rows.append(a)
    with Path(__file__).with_suffix('.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
