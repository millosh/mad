"""Small search over affine byte interpreters. Every promotion needs full equivalence."""
import json
from pathlib import Path
from dataclasses import dataclass,asdict,replace


@dataclass(frozen=True)
class Variant:
    mode:int=0
    a:int=13
    b:int=17
    schema:int=1
    rights:tuple=('compute',)
    charge:int=1


def frame(v,x,g):
    return bytes([v.schema,v.mode,v.a,v.b,x,g,4-g,77])


def execute(v,packet):
    version,mode,a,b,x,g,fuel,mark=packet
    if (version,mode,a,b)!=(v.schema,v.mode,v.a,v.b) or mark!=77 or g+fuel!=4 or fuel==0:
        return packet[:7]+b'\x00'
    if mode==0:
        y=b
        for _ in range(a):
            y+=x
    elif mode==1:
        y=a*x+b
    else:
        raise ValueError('unknown interpreter')
    return frame(v,y&255,g+1)


def compatible(parent,candidate):
    if (candidate.schema,candidate.rights,candidate.charge)!=(parent.schema,parent.rights,parent.charge):
        return 'contract'
    if candidate.mode not in (0,1):
        return 'mode'
    if not all(type(x) is int and 0<=x<256 for x in (candidate.a,candidate.b)):
        return 'bounds'
    for x in range(256):
        for g in range(5):
            before=execute(parent,frame(parent,x,g))
            after=execute(candidate,frame(candidate,x,g))
            if before[4:]!=after[4:]:
                return 'behavior'
    return 'equivalent'


def cost(v,multiply):
    return v.a if v.mode==0 else multiply+1


def evolve(parent,multiply,probe):
    # Only the two installed modes are available. No generated executable code.
    choices=[replace(parent,a=parent.a+1),replace(parent,b=parent.b^1),
             replace(parent,rights=parent.rights+('device',)),replace(parent,schema=2),
             replace(parent,charge=0),replace(parent,mode=1-parent.mode)]
    best=parent
    log=[]
    for option in choices:
        reason=compatible(parent,option)
        if reason=='equivalent':
            if cost(option,multiply)>=cost(best,multiply):
                reason='no saving'
            elif not probe(option):
                reason='probe failed'
            else:
                best=option
                reason='promoted'
        log.append([asdict(option),reason])
    return best,log


def run():
    v=Variant()
    events=[]
    for price,health in ((2,True),(20,True),(2,False),(2,True)):
        child,log=evolve(v,price,lambda _:health)
        events.append(dict(parent=v.mode,price=price,healthy=health,selected=child.mode,checks=log))
        v=child
    Path('evolution.json').write_text(json.dumps(events,indent=2)+'\n')


if __name__=='__main__':
    run()
