"""Shared physical dependencies and routing. Exact fault sets, no probabilities."""
import csv
from itertools import combinations
from domain_node import decide
from quorum import Voter, Unavailable

# In the first placement the proposed independent voter D shares A's upstreams
# while B shares A's power. The alternative moves B to independent upstreams.
LAYOUTS={
    'shared':dict(A='P1 R1 W1',B='P1 R2 W2',C='P2 R3 W2',D='P1 R1 W1',E='P3 R4 W3'),
    'spread':dict(A='P1 R1 W1',B='P4 R2 W4',C='P2 R3 W2',D='P1 R1 W1',E='P3 R4 W3')}


def cases():
    universe=sorted({x for group in LAYOUTS.values() for deps in group.values() for x in deps.split()})
    for name,layout in LAYOUTS.items():
        for n in (1,2):
            for fault in combinations(universe,n):
                remaining={k for k,deps in layout.items() if set(deps.split()).isdisjoint(fault)}
                replicas={k:Voter(':memory:') for k in layout}
                try:
                    decide({k:replicas[k].vote for k in 'ABD'},1,1,'checkpoint')
                    contacts={k:replicas[k].vote for k in remaining}
                    try:
                        restored=decide(contacts,1,2)
                        if restored!='checkpoint' or decide(contacts,2,2,'next')!='next':
                            raise AssertionError('wrong state')
                        outcome='resumed'
                    except Unavailable:
                        outcome='held'
                    if (len(remaining)>=3)!=(outcome=='resumed'):
                        raise AssertionError('quorum')
                    yield name,'+'.join(fault),''.join(sorted(remaining)),outcome
                finally:
                    for v in replicas.values():
                        v.db.close()


if __name__=='__main__':
    with open('fault_domains.csv','w',newline='') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['layout','faults','reachable','outcome'])
        writer.writerows(cases())
