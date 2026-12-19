"""Saturated byte shares in an unthrottled and a rate-limited hierarchy."""
import sqlite3,csv
from fair import Fair
from budget import S
from pathlib import Path

def measure(rate,sizes):
    db=sqlite3.connect(':memory:')
    rule={'bytes':[1000000,1000000],'ops':[100000,100000]}
    q=Fair(db,{'bytes':[rate,128],'ops':[100000,100000]},
        {'A':(1,rule),'B':(2,rule)},
        {'x':('A',1,rule),'y':('A',1,rule),'z':('B',1,rule)})
    totals=dict.fromkeys(sizes,0)
    for l,n in sizes.items():q.enqueue(l,n,None)
    for i in range(10000):
        result=q.pop(i*S//1000)
        if result:
            l,_=result
            totals[l]+=sizes[l]
            q.enqueue(l,sizes[l],None)
    db.close()
    x,y,z=totals.values()
    assert x+y+z<=128+10*rate
    assert abs(x-y)<=max(sizes.values())
    assert abs(z-2*(x+y))<=2*max(sizes.values())
    return [rate,*sizes.values(),x,y,z]

if __name__=='__main__':
    if not __debug__:raise RuntimeError
    with Path(__file__).with_suffix('.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(['root_Bps','x_packet','y_packet','z_packet','x_bytes','y_bytes','z_bytes'])
        for r in (128,512,4096,1000000):
            for lengths in [(32,32,32),(8,16,32),(64,16,8)]:
                w.writerow(measure(r,dict(zip('xyz',lengths))))
