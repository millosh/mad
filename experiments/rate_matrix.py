"""Simulated time. Verify every contiguous tick interval against parent and leaf envelopes."""
import csv,sqlite3
from pathlib import Path
from budget import S,setup,debit

def simulate(peers,rate,mode):
    db=sqlite3.connect(':memory:')
    setup(db)
    parent={'bytes':[rate,48],'ops':[9,4]}
    leaf={'bytes':[16,16],'ops':[4,2]}
    totals={k:[] for k in ['root']+list(range(peers))}
    wins=[0]*peers
    trials=0
    cursor=0
    for tick in range(80):
        order=list(range(peers))
        if mode in ('rotate','cursor'):
            j=tick%peers if mode=='rotate' else cursor
            order=order[j:]+order[:j]
        costs=[(0,0)]*peers
        if not 25<=tick<40:
            for i in order:
                trials+=1
                size=(4,8,16)[(tick+i)%3]
                with db:
                    outcome,_=debit(db,{'root':parent,i:leaf},size,tick*S//10,'sim')
                if outcome=='admitted':
                    wins[i]+=1
                    cursor=(i+1)%peers
                    costs[i]=(size,1)
        totals['root'].append(tuple(map(sum,zip(*costs))))
        for i in range(peers): totals[i].append(costs[i])
    db.close()
    for scope,costs in totals.items():
        for k,(rate_per_sec,burst) in enumerate((parent if scope=='root' else leaf).values()):
            for start in range(len(costs)):
                cumulative=0
                for end in range(start,len(costs)):
                    cumulative+=costs[end][k]
                    if 10*cumulative>10*burst+rate_per_sec*(end-start):
                        raise ValueError((scope,start,end))
    return [peers,rate,mode,trials,sum(wins),min(wins),max(wins),sum(x[0] for x in totals['root'])]

if __name__=='__main__':
    rows=[simulate(p,r,m) for p in (2,4,16,64) for r in (16,48,128) for m in ('fixed','rotate','cursor')]
    with Path(__file__).with_suffix('.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(['peers','parent_Bps','order','attempts','admitted','min_per_peer','max_per_peer','bytes'])
        w.writerows(rows)
