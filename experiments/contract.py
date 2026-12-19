"""Executable v1 schema for the local mock profile. No plugin loading."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVICES = dict(zip(('text.echo','queue','compute','decision','resource'),
                    ('echo','enqueue','square','deduplicate','reserve')))
PARTS = {'P','C','T','K','B'}
STATUS = {'ok','unsupported','denied','busy','expired','failed'}

def check(condition, reason):
    if not condition:
        raise ValueError(reason)

def keys(obj, names):
    check(type(obj) is dict and set(obj)==set(names.split()), 'fields')

def name(x):
    return type(x) is str and bool(x.strip())

def positive(x):
    return type(x) is int and x > 0

def closure(seed, rules):
    known=set(seed)
    while True:
        more={out for out,options in rules.items()
              if any(set(req)<=known for req in options)}-known
        if not more:
            return known
        known.update(more)

def validate(bundle):
    keys(bundle,'schema seeds modules')
    check(type(bundle['schema']) is int and bundle['schema']==1,'schema')
    seeds=bundle['seeds']
    check(type(seeds) is list and all(map(name,seeds)), 'seeds')
    mods=bundle['modules']
    check(type(mods) is list and mods,'modules')
    rules={}
    for m in mods:
        keys(m,'id version parts requires provides state_schema budget')
        s=m['provides']
        check(name(s) and s in SERVICES and m['id']==s and s not in rules,'identity')
        check(positive(m['version']) and m['version']==1,'version')
        check(type(m['parts']) is dict and set(m['parts'])==PARTS and
              all(map(name,m['parts'].values())) and m['parts']['K']==SERVICES[s],'parts')
        check(m['state_schema']==s+'/1','state')
        keys(m['budget'],'slots')
        check(positive(m['budget']['slots']),'budget')
        opts=m['requires']
        check(type(opts) is list and opts and all(type(a) is list and a and
              all(map(name,a)) for a in opts),'alternatives')
        rules[s]=opts
    check(set(seeds).isdisjoint(rules),'shadow')
    check(all(x in rules or x in seeds for opts in rules.values()
              for a in opts for x in a),'unknown')
    check(set(rules)<=closure(seeds,rules),'cycle')
    return rules

class Mock:
    def __init__(self, bundle):
        validate(bundle)
        self.limits={m['provides']:m['budget']['slots'] for m in bundle['modules']}
        self.cache={}
        self.items=[]
        self.decisions=set()
        self.used=0

    def invoke(self,q,allowed):
        keys(q,'id operation service version remaining_ms input')
        s,x=q['service'],q['input']
        check(name(q['id']) and name(s) and q['operation']=='invoke'
              and type(q['remaining_ms']) is int and type(q['version']) is int,'request')
        def result(status, value=None):
            r=dict(id=q['id'],instance='worker2',status=status)
            if status=='ok':
                r['output']=value
            return r
        if q['remaining_ms']<=0: return result('expired')
        if s not in allowed: return result('denied')
        if s not in self.limits or q['version']!=1: return result('unsupported')
        if q['id'] in self.cache:
            old,r=self.cache[q['id']]
            return r.copy() if (s,x)==old and type(x)==type(old[1]) else result('failed')
        if s in ('resource','compute'):
            if not positive(x): return result('failed')
        elif not name(x): return result('failed')
        if s=='resource':
            if self.used+x>self.limits[s]: return result('busy')
            self.used+=x
            value=self.used
        elif s=='decision':
            value=x not in self.decisions
            self.decisions.add(x)
        elif s=='queue':
            if len(self.items)>=self.limits[s]: return result('busy')
            self.items.append(x)
            value=len(self.items)
        elif s=='compute': value=x*x
        else: value=x
        r=result('ok',value)
        self.cache[q['id']]=((s,x),r.copy())
        return r
