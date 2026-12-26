"""Matched review budgets. Only currently visible demand enters the scheduler."""
import csv
from itertools import product
from certified import require
from cognitive17 import simulate


def adaptive(ready,tick,budget,capacity):
    candidates=[]
    for k,expiry,remaining,conflict in ready:
        # An objection takes effect immediately. Approval waits two ticks.
        last=expiry-1-(0 if conflict else 2)
        slots=budget+capacity*(last-tick)
        if last<tick or remaining>slots:
            continue
        # Serve known conflicts first. Within each class use earliest deadline,
        # then shortest remaining work. Use incident ID on ties.
        candidates.append((not conflict,last,remaining,k))
    return min(candidates)[-1] if candidates else None


def paired(groups,capacity,delay,penalty,offset):
    args=(groups,capacity,delay,penalty,'reuse',offset)
    base=simulate(*args)
    new=simulate(*args,allocate=adaptive)
    require(new==simulate(*args,allocate=adaptive))
    require(new['units']<=capacity*28)
    row=dict(groups=groups,capacity=capacity,delay=delay,penalty=penalty,offset=offset)
    for name,data in [('fifo',base),('adaptive',new)]:
        for key in ('units','discarded','apply','hold','expired','post_effect_objections','trace'):
            row[name+'_'+key]=data[key]
    return row


if __name__=='__main__':
    rows=[paired(*args) for args in product((1,10,100),(2,4,8),(1,4,8),(1,3),range(5))]
    with open('adaptive18.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    with open('window18.csv','w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        keys=('units','revoked','apply','hold','expired','post_effect_objections')
        w.writerow(['groups','capacity','delay','penalty','offset','policy','window',*keys])
        for args in product((1,10,100),(2,4,8),(1,4,8,10),(1,3),range(5)):
            groups,capacity,delay,penalty,offset=args
            for name,allocate in [('fifo',None),('adaptive',adaptive)]:
                for window in (0,8):
                    data=simulate(groups,capacity,delay,penalty,'reuse',offset,allocate,window)
                    require(data==simulate(groups,capacity,delay,penalty,'reuse',offset,allocate,window))
                    w.writerow([*args,name,window,*(data[k] for k in keys)])
