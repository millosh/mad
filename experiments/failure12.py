"""Enumerate logical role losses separately from correlated physical outages."""
from itertools import combinations
import csv
from epochs import majority


def subsets():
    for n in range(4):
        for keys in combinations('ABC',n):
            yield ''.join(keys)


def outcomes():
    sites=dict(zip('ABC','ABC'))
    for signed in subsets():
        if not majority(sites,signed):
            continue
        for carriers in subsets():
            for old in subsets():
                for new in subsets():
                    source=majority(sites,old)
                    target=majority(sites,new)
                    evidence=bool(set(carriers)&set(new))
                    # A previously assembled complete package is required on one live carrier.
                    yield (signed,carriers,old,new,int(source),int(target),int(evidence),
                           int(source and target),int(evidence and target),
                           int(old==new))


if __name__=='__main__':
    with open('failure12.csv','w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('signed carriers old_alive new_alive old_quorum new_quorum accessible live_rule certificate_rule matched_sites'.split())
        w.writerows(outcomes())
