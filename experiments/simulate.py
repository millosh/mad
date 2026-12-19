"""Integer ticks. Two independent capacity owners. No network or processes."""
from collections import deque
from heapq import heappop, heappush
from contract import Mock, ROOT, check
import json, csv

POLICIES=('fixed','central','peer','local')
SIZES=(10,100,1000,10000)
def simulate(n,policy,trace):
    half=n//2
    initial=max(1,half//2)
    active=[initial]*2
    pending=[0,0]
    generation=[0,0]
    queues=[deque(),deque()]
    hot=[0,0]
    idle=[0,0]
    cooldown=[0,0]
    events=[]
    seq=0
    def schedule(t,kind,h=-1):
        nonlocal seq
        seq+=1
        heappush(events,(t,seq,kind,h,generation[h] if h>=0 else 0))
    for t in range(120):
        schedule(t,'step')
    lat=[]
    admitted=expired=starts=stops=denied=peak=cost=0
    lost=0
    restored=None
    decisions=Mock(json.loads((ROOT/'fixtures.json').read_text())['bundle'])
    prompts=0
    while events:
        t,e,kind,h,g=heappop(events)
        if kind=='ready':
            if generation[h]==g:
                active[h]+=pending[h]
                starts+=pending[h]
                pending[h]=0
            trace.append([t,e,kind,h,g,active[:],pending[:]])
            continue
        split=30<=t<46
        if t==35:
            lost=active[1]
            active[1]=pending[1]=0
            generation[1]+=1
        if t==43:
            active[1]=initial
            starts+=initial
        if t==47:
            for i in range(10):
                q=dict(id=str(i),operation='invoke',service='decision',version=1,
                       remaining_ms=100,input='disk')
                r=decisions.invoke(q,{'decision'})
                if i==0: # lose receipt, reconcile using original id
                    check(r==decisions.invoke(q,{'decision'}),'retry')
                prompts+=int(r['output'])
            # Operator unavailable. Expire the pending action without executing.
        if t==52:
            r=decisions.invoke(dict(id='write',operation='invoke',service='resource',
              version=1,remaining_ms=100,input=1),set())
            check(r['status']=='denied' and decisions.used==0,'authority')
            denied+=1
        for h in range(2):
            q=queues[h]
            demand=initial if t<15 else (half if t<50 else (0 if t<80 else
                    (half if t<95 else 0)))
            if 15<=t<30 and h==1: demand=1
            admitted+=demand
            q.extend([t]*demand)
            while q and t-q[0]>=8:
                expired+=1
                q.popleft()
        # Central and peer policies can route jobs between hosts only while connected.
        if policy in ('central','peer') and not split:
            for h in range(2):
                for _ in range(min(max(0,active[h]-len(queues[h])),
                                   max(0,len(queues[1-h])-active[1-h]))):
                    queues[h].append(queues[1-h].popleft())
        for h,q in enumerate(queues):
            cap=max(1,half//4) if 80<=t<95 else half
            quiet=not q
            for _ in range(min(len(q),active[h],cap)):
                lat.append(t-q.popleft()+1)
            if h==1 and t>=43 and not q and restored is None:
                restored=t-35
            hot[h]=hot[h]+1 if q else 0
            idle[h]=idle[h]+1 if quiet else 0
            if policy=='fixed' or (policy=='central' and split) or not active[h]:
                continue
            if t<cooldown[h] or pending[h]: continue
            if hot[h]>=3 and active[h]<cap:
                pending[h]=min(cap-active[h],max(1,initial))
                schedule(t+(6 if t<40 else 2),'ready',h)
                cooldown[h]=t+5
            elif idle[h]>=10 and active[h]>1:
                retiring=min(initial,active[h]-1)
                active[h]-=retiring
                stops+=retiring
                cooldown[h]=t+5
        check(all(0<=a+p<=half for a,p in zip(active,pending)),'overspend')
        peak=max(peak,sum(active)+sum(pending))
        cost+=sum(active)+sum(pending)
        trace.append([t,e,kind,active[:],pending[:],list(map(len,queues)),expired,prompts])
    check(len(lat)+expired+sum(map(len,queues))==admitted,'conservation')
    check(prompts==1,'attention')
    return dict(slots=n,policy=policy,requests=admitted,completed=len(lat),
        expired=expired,unfinished=sum(map(len,queues)),p95=sorted(lat)[(95*len(lat)-1)//100],
        peak=peak,slot_ticks=cost,starts=starts,retired=stops,lost=lost,
        recovery_ticks=restored,denied=denied,decisions=len(decisions.decisions),prompts=prompts)

def replay(n,p):
    a,b=[],[]
    try:
        row=simulate(n,p,a)
        check(row==simulate(n,p,b) and a==b,'replay')
        return row
    except Exception:
        (ROOT/'failure.json').write_text(json.dumps([n,p,a,b]))
        raise

if __name__=='__main__':
    rows=[replay(n,p) for n in SIZES for p in POLICIES]
    with (ROOT/'results.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
