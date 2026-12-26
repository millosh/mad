"""Deterministic single-reviewer simulation with a two-tick delay to effect."""
from collections import deque
from itertools import product
import csv
from certified import digest,require

POLICIES=('flat','reread','reuse')


def simulate(groups,capacity,delay,penalty,policy,offset=0,allocate=None,window=0):
    require(policy in POLICIES and capacity>0 and penalty>=0 and delay>=0)
    events={}
    cases={}
    for wave,start in enumerate((6,16,30)):
        for i in range(groups):
            k=wave*groups+i
            change=(k+offset)%5
            # Four reports in an expanded roster, two otherwise.
            initial=2
            cases[k]=dict(start=start,n=initial,version=0,conflict=False,read=0,
                          remaining=0,spent=0,due=None,outcome=None,queued=False)
            events.setdefault(start,[]).append((k,'open'))
            if change in (0,1):
                events.setdefault(start+delay,[]).append((k,'objection' if change==0 else 'expand'))
    queue=deque()
    trace=[]
    used=lost=revoked=reviews=late=0
    for t in range(43+delay):
        for k,event in events.get(t,[]):
            x=cases[k]
            if x['outcome'] is not None or t>=x['start']+12:
                if x['outcome']=='apply' and event=='objection':
                    late+=1
                continue
            if event!='open':
                x['version']+=1
                revoked+=int(x['due'] is not None)
                x['due']=None
                x['conflict']=event=='objection'
                x['n']=2 if x['conflict'] else 4
            # Only completed reading of an unchanged account can be reused.
            # Expansion changes the epoch, so every report must be read anew.
            credit=int(policy=='reuse' and x['conflict'] and x['read']>=1)
            lost+=x['spent']-credit
            x['spent']=credit
            x['read']=credit
            x['remaining']=1 if policy=='flat' else x['n']-credit+penalty*int(x['conflict'])
            if not x['queued']:
                queue.append(k)
                x['queued']=True
            trace.append((t,k,event,credit))
        for k,x in cases.items():
            if x['outcome'] is not None:
                continue
            if t>=x['start']+12:
                x['outcome']='expired'
            elif x['due']==t:
                require(not x['conflict'])
                x['outcome']='apply'
                trace.append((t,k,'apply',x['version']))
        budget=0 if 6<=t<14 else capacity
        while budget and queue:
            if allocate is not None:
                # Give the policy only current demand, deadlines and known conflict.
                ready=[(i,cases[i]['start']+12,cases[i]['remaining'],cases[i]['conflict'])
                       for i in queue if cases[i]['outcome'] is None]
                if not ready:
                    break
                pick=allocate(ready,t,budget,capacity)
                if pick is None:
                    break
                require(any(r[0]==pick for r in ready))
                queue.remove(pick)
                queue.appendleft(pick)
            k=queue[0]
            x=cases[k]
            if x['outcome'] is not None:
                queue.popleft()
                continue
            n=min(x['remaining'],budget)
            x['remaining']-=n
            budget-=n
            used+=n
            x['spent']+=n
            x['read']=min(x['n'],x['spent'])
            if x['remaining']==0:
                queue.popleft()
                x['queued']=False
                reviews+=1
                if x['conflict']:
                    x['outcome']='hold'
                else:
                    x["due"]=max(t+2,x["start"]+window)
                trace.append((t,k,'review',x['version']))
    totals={s:sum(x['outcome']==s for x in cases.values()) for s in ('apply','hold','expired')}
    require(sum(totals.values())==3*groups and used==lost+sum(x['spent'] for x in cases.values()))
    return dict(groups=groups,capacity=capacity,delay=delay,penalty=penalty,policy=policy,
                offset=offset,units=used,discarded=lost,reviews=reviews,revoked=revoked,
                **totals,post_effect_objections=late,trace=digest(trace))


def matrix():
    for args in product((1,10,100),(2,4,8),(1,4,8),(1,3),POLICIES,range(5)):
        result=simulate(*args)
        require(result==simulate(*args))
        yield result


if __name__=='__main__':
    rows=list(matrix())
    with open('cognitive17.csv','w',newline='') as f:
        out=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        out.writeheader()
        out.writerows(rows)
