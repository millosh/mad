"""Compare review policies on a fixed trace of paired reports. No external actions."""
import csv
from collections import deque
from itertools import product
from certified import require,digest
from evidence16 import summary

POLICIES=('first','visible','complete','separate')


def simulate(n,rate,lag,period,policy,offset=0):
    require(policy in POLICIES and n>0 and rate>0 and lag>=0 and period>0)
    # n groups. Three incident waves. One immutable report from each side.
    start={w*n+i:t for w,t in enumerate((6,16,30)) for i in range(n)}
    adverse={k for k in start if k%period==offset}
    reports={}
    for k,t in start.items():
        reports.setdefault(t,[]).append((k,'L','clear'))
        reports.setdefault(t+lag,[]).append((k,'R','object' if k in adverse else 'clear'))
    queue=deque()
    seen={k:[] for k in start}
    reviewed={k:[] for k in start}
    decisions={}
    trace=[]
    reviews=0
    for tick in range(43+lag):
        for k,side,vote in reports.get(tick,[]):
            seen[k].append((side,vote))
            if tick>=start[k]+12 or k in decisions:
                continue
            if policy=='separate':
                queue.append((k,(side,vote)))
            elif policy=='complete':
                if len(seen[k])==2:
                    queue.append((k,None))
            elif side=='L':
                queue.append((k,None))
        if 6<=tick<14:
            continue
        left=rate
        while queue and left:
            k,item=queue.popleft()
            if tick>=start[k]+12:
                continue
            left-=1
            reviews+=1
            if item is not None:
                reviewed[k].append(item)
            else:
                reviewed[k]=seen[k][:1] if policy=='first' else seen[k][:]
            outcome=summary(reviewed[k],('L','R'))
            trace.append([tick,k,outcome])
            if policy=='separate' and outcome=='incomplete':
                continue
            decisions[k]='hold' if any(r[1]=='object' for r in reviewed[k]) else 'approve'
    unsafe=sum(k in adverse and choice=='approve' for k,choice in decisions.items())
    served=sum(k not in adverse and choice=='approve' for k,choice in decisions.items())
    held=sum(c=='hold' for c in decisions.values())
    missing=len(start)-len(decisions)
    require(unsafe+served+held+missing==len(start))
    require(policy not in ('complete','separate') or unsafe==0)
    return dict(groups=n,capacity=rate,lag=lag,period=period,policy=policy,
                incidents=len(start),objections=len(adverse),reviews=reviews,
                safe_approvals=served,unsafe_approvals=unsafe,explicit_holds=held,
                unresolved=missing,trace=digest(trace))


def matrix():
    for args in product((1,10,100),(1,2,4),(0,2,8,12),(2,5,10),POLICIES):
        row=simulate(*args)
        require(row==simulate(*args))
        yield row


if __name__=='__main__':
    rows=list(matrix())
    with open('conflict16.csv','w',newline='') as output:
        writer=csv.DictWriter(output,fieldnames=rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    # Rotate which group objects, preserving one objection per five incidents.
    with open('phase16.csv','w',newline='') as output:
        writer=csv.writer(output,lineterminator='\n')
        writer.writerow(['offset','policy','capacity','unsafe','holds','unresolved'])
        for offset,policy,rate in product(range(5),('visible','complete'),(1,2,4)):
            row=simulate(10,rate,2,5,policy,offset)
            writer.writerow([offset,policy,rate,row['unsafe_approvals'],
                             row['explicit_holds'],row['unresolved']])
