"""Count conflicting quorum pairs under replacement of r out of 2f+1 voters."""
from itertools import combinations
from math import comb
import csv


def counts(f,r):
    n = 2*f+1
    q = f+1
    old = range(n)
    new = range(r,n+r)
    pairs = comb(n,q)**2
    ways = 0
    for k in range(min(q,r)+1):
        # Choose k retired members, then q-k common members of the first quorum.
        # The second quorum must avoid these q-k common members.
        ways += comb(r,k)*comb(n-r,q-k)*comb(n-q+k,q)
    if n <= 9:
        direct = sum(not set(a).intersection(b) for a in combinations(old,q)
                     for b in combinations(new,q))
        if ways != direct:
            raise AssertionError((f,r))
    return pairs,ways


if __name__ == '__main__':
    with open('transition_matrix.csv','w',newline='') as output:
        w = csv.writer(output,lineterminator='\n')
        w.writerow(['voters','replaced','majority_pairs','disjoint_pairs'])
        for f in range(1,6):
            for r in range(2*f+2):
                w.writerow([2*f+1,r,*counts(f,r)])
