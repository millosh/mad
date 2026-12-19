"""M1 independent clients with stale offers. Two resource owners, discrete integer ticks."""
from dataclasses import dataclass
from heapq import heappush,heappop
from owner import Owner
import csv, hashlib, json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
@dataclass
class Peer:
    id:int
    view:tuple=(0,0)
    done:bool=False

def run(n,delay,split,policy,trace):
    peers=[Peer(i) for i in range(n)]
    cap=max(1,n//5)
    owners=[Owner(':memory:',cap) for _ in range(2)]
    for p in peers:
        for o in owners:
            o.grant(str(p.id),1,4 if p.id%7==0 else 25)
    events=[]
    seq=0
    def schedule(t,kind,i,h=-1,data=()):
        nonlocal seq
        seq+=1
        heappush(events,(t,seq,kind,i,h,data))
    for p in peers: schedule(p.id%3,'look',p.id)
    counts=dict(completed=0,busy=0,expired=0,denied=0,blocked=0,stale=0,remote=0,peak=0)
    tick=-1
    try:
        while events:
            t,e,kind,i,h,data=heappop(events)
            if t!=tick:
                tick=t
                for o in owners:
                    o.request(t,'observer',dict(schema=2,op='status',id='clock',slots=1,deadline=24))
            p=peers[i]
            home=int(i%5==4)
            if kind=='look':
                view=tuple(cap-o.used() for o in owners)
                if split and 3<=t<9:
                    view=tuple(v if j==home else 0 for j,v in enumerate(view))
                schedule(t+delay,'ask',i,data=view)
                result=view
            elif kind=='ask':
                p.view=data
                h=home if policy in ('home','spill') or data[home]>=data[1-home] else 1-home
                remote=h!=home
                if remote and split and 3<=t<9:
                    counts['blocked']+=1
                    result='blocked'
                else:
                    counts['remote']+=int(remote)
                    schedule(t+int(remote),'reserve',i,h)
                    result='sent'
            else:
                o=owners[h]
                msg=dict(schema=2,op=kind,id='start',slots=1,deadline=24)
                if kind=='reserve':
                    counts['stale']+=int(p.view[h]!=cap-o.used())
                result=o.request(t,str(i),msg)
                if result=='pending':
                    schedule(t+3,'commit',i,h)
                elif result=='active':
                    schedule(t+2,'release',i,h)
                elif result=='released':
                    assert not p.done
                    p.done=True
                    counts['completed']+=1
                elif result=='busy' and policy=='spill' and h==home:
                    if split and 3<=t<9:
                        counts['blocked']+=1
                    else:
                        counts['remote']+=1
                        schedule(t+1,'reserve',i,1-home)
                else: counts[result]+=1
                counts['peak']=max(counts['peak'],sum(x.used() for x in owners))
            trace.append((t,e,kind,i,h,result))
        assert sum(counts[k] for k in ('completed','blocked','denied','expired','busy'))==n
        assert all(o.used()==0 for o in owners)
    finally:
        for o in owners: o.close()
    return dict(peers=n,delay=delay,split=split,policy=policy,**counts,
                digest=hashlib.sha256(json.dumps(trace).encode()).hexdigest())

def replay(*args):
    a,b=[],[]
    try:
        row=run(*args,a)
        if row!=run(*args,b) or a!=b: raise ValueError('replay')
        return row
    except Exception:
        (ROOT/'mesh_failure.json').write_text(json.dumps([args,a,b]))
        raise

if __name__=='__main__':
    rows=[replay(n,d,s,p) for n in (10,100,1000) for d in (0,1,3)
          for s in (False,True) for p in ('home','offers','spill')]
    with (ROOT/'mesh.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
