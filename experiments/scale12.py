"""Integer-tick scaling controller. A slot reserves one CPU unit and two memory units."""
from collections import deque
import csv
import math
import subprocess
import sys


class Pool:
    def __init__(self,limit,live=False):
        self.limit=limit
        self.live=live
        self.workers=[]
        self.quiet=0
        self.starts=self.stops=self.peak=self.denied=0

    def resize(self,waiting,cpu,memory,policy='elastic'):
        cap=min(self.limit,cpu,memory//2)
        target=self.limit if policy=='fixed' else math.ceil(waiting/2)
        if target>cap:
            self.denied+=target-cap
        target=min(target,cap)
        self.quiet=self.quiet+1 if target<len(self.workers) else 0
        if self.quiet<2:
            target=max(target,min(cap,len(self.workers)))
        while len(self.workers)>target:
            p=self.workers.pop()
            if p:
                p.stdin.close()
                p.wait(timeout=5)
                p.stdout.close()
            self.stops+=1
        while len(self.workers)<target:
            p=None
            if self.live:
                p=subprocess.Popen([sys.executable,__file__,'worker'],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE)
            self.workers.append(p)
            self.starts+=1
        assert len(self.workers)<=cap
        self.peak=max(self.peak,len(self.workers))
        return len(self.workers)

    def batch(self,items):
        if len(items)>len(self.workers):
            raise ValueError('over budget')
        if not self.live:
            return [x[::-1] for x in items]
        for p,item in zip(self.workers,items):
            p.stdin.write(item.hex().encode()+b'\n')
            p.stdin.flush()
        result=[bytes.fromhex(p.stdout.readline().decode()) for p in self.workers[:len(items)]]
        if result!=[x[::-1] for x in items]:
            raise RuntimeError('wrong result')
        return result

    def close(self):
        self.resize(0,0,0)


def simulate(n,policy,profile):
    limit=max(2,n//10)
    pool=Pool(limit)
    jobs=deque()
    spent=expired=arrivals=0
    delays=[]
    for t in range(120):
        rate=limit//2 if t<15 else (limit*2 if 15<=t<35 or 60<=t<75 else 0)
        if profile=='steady':
            rate=max(1,limit//2) if t<100 else 0
        jobs.extend([t]*rate)
        arrivals+=rate
        while jobs and t-jobs[0]>=10:
            jobs.popleft()
            expired+=1
        cpu,mem=limit,limit*2
        if profile=='loss' and 19<=t<27:
            cpu=0
        if profile=='pressure' and 15<=t<32:
            mem=2*max(1,limit//4)
        if profile=='loss' and 60<=t<75:
            cpu=mem=0
        k=pool.resize(len(jobs),cpu,mem,policy)
        spent+=k
        for _ in range(min(2*k,len(jobs))):
            delays.append(t-jobs.popleft())
    assert arrivals==len(delays)+expired+len(jobs) and not jobs
    return [n,policy,profile,arrivals,len(delays),expired,sorted(delays)[math.ceil(.95*len(delays))-1],
            spent,pool.peak,pool.starts,pool.stops,pool.denied]


if __name__=='__main__':
    if sys.argv[1:]==['worker']:
        for line in sys.stdin.buffer:
            print(bytes.fromhex(line.decode())[::-1].hex(),flush=True)
    else:
        with open('scaling.csv','w',newline='') as f:
            w=csv.writer(f,lineterminator='\n')
            w.writerow('population policy profile offered completed expired p95_wait worker_ticks peak starts stops denied_slot_ticks'.split())
            for n in (10,100,1000,10000):
                for profile in ('steady','burst','pressure','loss'):
                    for policy in ('fixed','elastic'):
                        w.writerow(simulate(n,policy,profile))
