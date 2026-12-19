"""Exhaust all old quorums, pre-crash stages and reachable sets for small transitions."""
import csv
from itertools import combinations
from epochs import Journal, Unavailable, record, decide, install, majority


def subsets(keys):
    for size in range(len(keys)+1):
        yield from combinations(sorted(keys),size)


def attempt(old,new,votes,copies,live):
    nodes = {k:Journal(':memory:',k) for k in old.keys()|new.keys()}
    base = record(0,old,'first')
    selected = record(1,new,'chosen')
    def call(k,method,*args):
        if k not in live:
            raise ConnectionError
        return getattr(nodes[k],method)(*args)
    try:
        for key in old:
            nodes[key].seed(base)
        for key in votes:
            assert nodes[key].vote(0,'next',1,None)==[0,None]
            assert nodes[key].vote(0,'next',1,selected)==[1,selected]
        for key in copies:
            assert nodes[key].stage(base,selected,votes)
            assert nodes[key].vote(1,'next',1,None) is None
        try:
            entry,witnesses = decide(call,base,2)
            assert entry==selected
            success = install(call,base,entry,witnesses)
            assert majority(new,success)
            assert all(nodes[k].get(1)==selected for k in success)
            assert install(call,base,entry,witnesses)==success
            return 'resumed'
        except Unavailable:
            assert all(not n.get(1) for n in nodes.values())
            return 'held'
    finally:
        for n in nodes.values():
            n.db.close()


def cases():
    old = dict(zip('ABC','ABC'))
    for ids,sites in [('BC','BC'),('BCD','BCD'),('BCD','BCB'),('ABCD','ABCD')]:
        new = dict(zip(ids,sites))
        for votes in subsets(old):
            if not majority(old,votes):
                continue
            for copies in subsets(new):
                for live in subsets(old.keys()|new.keys()):
                    outcome = attempt(old,new,votes,copies,live)
                    expected = majority(old,live) and majority(new,live)
                    assert (outcome=='resumed')==expected
                    yield ids,sites,''.join(votes),''.join(copies),''.join(live),outcome


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    with open('handoff_matrix.csv','w',newline='') as output:
        w = csv.writer(output,lineterminator='\n')
        w.writerow(['new','sites','accepted','staged','reachable','outcome'])
        w.writerows(cases())
