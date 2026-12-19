"""Two-level weighted fair queue, with a token bucket at every resource owner."""
from collections import deque
from fractions import Fraction
from budget import setup, debit, validate

class Fair:
    def __init__(self,db,root,groups,leaves,limit=64):
        # groups[g]=(weight,policy), leaves[l]=(parent,weight,policy)
        self.db,self.root,self.groups,self.leaves=db,root,groups,leaves
        self.limit=limit
        validate(root)
        setup(db)
        self.service={}
        self.floor=Fraction()
        self.group_floor={g:Fraction() for g in groups}
        for g,(w,p) in groups.items():
            self.check(g,w,p)
            self.service['g:'+g]=Fraction()
        self.q={}
        for l,(g,w,p) in leaves.items():
            self.check(l,w,p)
            if g not in groups: raise ValueError('unknown parent')
            self.q[l]=deque()
            self.service['l:'+l]=Fraction()
        if not leaves or type(limit)!=int or limit<1: raise ValueError('queue limit')

    @staticmethod
    def check(name,w,p):
        if not isinstance(name,str) or not name or type(w)!=int or w<1: raise ValueError('weight or name')
        validate(p)

    def path(self,l):
        g,_,p=self.leaves[l]
        return {'l:'+l:p,'g:'+g:self.groups[g][1],'root':self.root}

    def enqueue(self,l,size,item):
        if type(size)!=int or size<1: raise ValueError('size')
        if any(size>p['bytes'][1] for p in self.path(l).values()): return 'oversize'
        q=self.q[l]
        if len(q)>=self.limit: return 'busy'
        g=self.leaves[l][0]
        if not q:
            self.service['l:'+l]=max(self.service['l:'+l],self.group_floor[g])
            if not any(v and self.leaves[i][0]==g for i,v in self.q.items()):
                self.service['g:'+g]=max(self.service['g:'+g],self.floor)
        q.append((size,item))
        return 'queued'

    def pop(self,now):
        # Freeze the fairest eligible packet while waiting on a shared parent.
        # Never let a small request continually steal a large request's refill.
        def score(l):
            g,w,_=self.leaves[l]
            return self.service['g:'+g],g,self.service['l:'+l],l
        choices=sorted((l for l,v in self.q.items() if v),key=score)
        blocked=set()
        for l in choices:
            g,w,p=self.leaves[l]
            if g in blocked: continue
            n,item=self.q[l][0]
            with self.db:
                path=self.path(l)
                status,_=debit(self.db,path,n,now)
                if status=='throttled':
                    # Probe narrower limits in a savepoint without consuming credit.
                    for scope in ('l:'+l,'g:'+g,'root'):
                        self.db.execute('SAVEPOINT probe')
                        state,_=debit(self.db,{scope:path[scope]},n,now)
                        self.db.execute('ROLLBACK TO probe')
                        self.db.execute('RELEASE probe')
                        if state!='admitted': break
                    if scope=='root': return None
                    if scope=='g:'+g: blocked.add(g)
                    continue
                if status!='admitted': raise RuntimeError(status)
            # Advance floors using the active set before removing a head.
            self.floor=max(self.floor,min(self.service['g:'+self.leaves[i][0]] for i in choices))
            self.group_floor[g]=max(self.group_floor[g],min(self.service['l:'+i] for i in choices if self.leaves[i][0]==g))
            self.service['l:'+l]+=Fraction(n,w)
            self.service['g:'+g]+=Fraction(n,self.groups[g][0])
            self.q[l].popleft()
            return l,item
        return None
