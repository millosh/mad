"""Deterministic incident queues. All attention units are model assumptions."""
from collections import deque
import csv
from hashlib import sha256
from pathlib import Path
from certified import canonical, require

SIZES=(10,100,1000,10000)
POLICIES=('broadcast','group','delegate','inbox')
# A decision is scoped to incident, affected group, action and authority epoch.
EVENTS=((0,'repair'),(6,'expand'),(12,'repair'),(16,'expand'),(24,'repair'),(30,'expand'))


def run(n,policy,capacity=1,absence=True,split=True):
    require(policy in POLICIES and n in SIZES and capacity in (1,2,4))
    trace=sha256()
    def record(*args):
        trace.update(canonical(args)+b'\n')
    groups=(n+99)//100
    queue=deque()
    seen=set()
    inbox=set()
    merged=0
    incidents={}
    resolved={}
    prompts=automatic=expired=interventions=peak=reports=duplicates=0
    for tick in range(48):
        for start,action in EVENTS:
            if tick!=start:
                continue
            for i in range(n):
                group=i//100
                key=(start,group,action,1)
                incidents[key]=min(100,n-100*group)
                reports+=1
                if policy in ('delegate','inbox') and action=='repair':
                    if key not in resolved:
                        automatic+=1
                        resolved[key]=tick
                        record(tick,'prior grant',key)
                    continue
                # Two disconnected partitions can each submit a prompt.
                partition=i%2 if split and 6<=tick<18 else 0
                prompt=(key,i if policy=='broadcast' else partition)
                if prompt in seen:
                    continue
                seen.add(prompt)
                if policy=='inbox':
                    if key in inbox:
                        merged+=1
                        continue
                    inbox.add(key)
                queue.append(key)
                prompts+=1
                record(tick,'prompt',prompt)
        peak=max(peak,len(queue))
        # FIFO order implies nondecreasing deadlines. Each report expires at +12.
        while queue and tick-queue[0][0]>=12:
            expired+=1
            queue.popleft()
        if absence and 6<=tick<14:
            continue
        for _ in range(min(capacity,len(queue))):
            key=queue.popleft()
            interventions+=1
            if key in resolved:
                duplicates+=1
                record(tick,'duplicate review',key)
                continue
            resolved[key]=tick
            record(tick,'decision',key)
    require(not queue and interventions+expired==prompts)
    require(len(resolved)==interventions-duplicates+automatic)
    require(all(t-k[0]<12 for k,t in resolved.items()))
    require(reports==sum(incidents.values()) and len(incidents)==groups*len(EVENTS))
    # One group decision releases every blocked member in that group.
    wait=sum(size*(resolved.get(k,k[0]+12)-k[0]) for k,size in incidents.items())
    blocked=sum(size for k,size in incidents.items() if k not in resolved)
    return dict(modules=n,policy=policy,capacity=capacity,absence=int(absence),split=int(split),
                reports=reports,incidents=len(incidents),prompts=prompts,merged=merged,peak=peak,
                reviews=interventions,duplicate_reviews=duplicates,automatic=automatic,
                expired_prompts=expired,unresolved=len(incidents)-len(resolved),
                unserved=blocked,module_wait_ticks=wait,trace=trace.hexdigest())


def matrix():
    for n in SIZES:
        for policy in POLICIES:
            for capacity in (1,2,4):
                for absence in (False,True):
                    for split in (False,True):
                        result=run(n,policy,capacity,absence,split)
                        require(result==run(n,policy,capacity,absence,split))
                        yield result


if __name__=='__main__':
    rows=list(matrix())
    with Path('attention.csv').open('w',newline='') as output:
        writer=csv.DictWriter(output,fieldnames=rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
