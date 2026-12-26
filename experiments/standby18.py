"""Preauthorized standby witnesses for a bounded, local decision journal."""
from certified import digest, require, verify
from witness17 import Review


class Standby(Review):
    def __init__(self,path,root,scope):
        keys=root['keys']
        policy=root['standby']
        self.routes=dict(policy['pairs'])
        self.observers=dict(policy['observers'])
        self.delay=policy['delay']
        require(type(self.delay) is int and self.delay>0 and len(self.observers)==3)
        require(not set(keys).intersection(self.observers))
        all_keys=list(keys.values())+list(self.observers.values())
        require(len(set(all_keys))==len(all_keys))
        require(set(self.routes)<=set(root['members']))
        require(set(self.routes.values())<=set(keys)-set(root['members'])-{'operator','registrar'})
        super().__init__(path,root,scope)

    def change(self,packet):
        # Only the scoped replacement path can change a roster in this fixture.
        raise ValueError('use the standby policy')

    def replace(self,request,proofs,accept,now):
        body,sig=request
        view,old,new,start,end,expiry=body
        require(all(type(t) is int for t in (start,end,expiry,now)))
        require(0<=start and start+self.delay<=end<=now<expiry<=end+self.delay)
        require(old in self.routes and self.routes[old]==new)
        verify(self.keys['registrar'],'replace18',body,sig)
        require(type(proofs) is dict and len(proofs)>=2 and set(proofs)<=set(self.observers))
        for who,proof in proofs.items():
            verify(self.observers[who],'absent18',body,proof)
        verify(self.keys[new],'accept18',body,accept)
        with self.edit() as s:
            require(not s['blocked'] and s['effect'] is None and view==digest(self.view(s)))
            require(old in s['members'] and new not in s['members'])
            require(old not in s['reports'] or s['reports'][old][0][4]=='clear')
            s.setdefault('retired',[]).append([old,s['epoch']])
            s['history'].append(['replace',[request,proofs,accept]])
            members=sorted((set(s['members'])-{old})|{new})
            self.roster(members)
            carried={k:p for k,p in s['reports'].items() if p[0][4]=='object'}
            s.update(epoch=s['epoch']+1,members=members,reports=carried,approval=None)

    def late_report(self,s,packet):
        # Called after signature verification inside the same write transaction.
        _,epoch,author,_,vote,_=packet[0]
        require(vote=='object' and [author,epoch] in s.get('retired',[]))
        if ['late objection',packet] not in s['history']:
            s['history'].append(['late objection',packet])
        s.update(blocked=True,approval=None)
        return False
