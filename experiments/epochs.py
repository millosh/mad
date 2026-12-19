"""Trusted crash-fault prototype. Each epoch has exactly one successor decision."""
import json
from quorum import Voter, Unavailable


def majority(group, voters):
    """Require a strict majority of identities AND of their distinct hosts."""
    present = set(group).intersection(voters)
    sites = {group[k] for k in present}
    return (2*len(present) > len(group) and
            2*len(sites) > len(set(group.values())))


def record(number, group, snapshot):
    if (type(number) is not int or number < 0 or not isinstance(group,dict)
            or len(set(group.values())) < 2 or not isinstance(snapshot,str)):
        raise ValueError('invalid configuration')
    if any(type(s) is not str or not s.isalnum() for s in [*group,*group.values()]):
        raise ValueError('invalid name')
    return json.dumps([number,group,snapshot],sort_keys=True,separators=(',',':'))


def read(text):
    n,group,snapshot = json.loads(text)
    if record(n,group,snapshot) != text:
        raise ValueError('noncanonical record')
    return n,group,snapshot


class Journal:
    """Requests serialized by the site. Evidence is supplied by cooperative proposers."""
    def __init__(self, path, name):
        self.name = name
        self.voter = Voter(path)
        self.db = self.voter.db
        self.db.execute('CREATE TABLE IF NOT EXISTS history(n INTEGER PRIMARY KEY,entry,active)')

    def get(self,n,active=True):
        row = self.db.execute('SELECT entry,active FROM history WHERE n=?',(n,)).fetchone()
        return row[0] if row and (not active or row[1]) else None

    def seed(self,entry):
        n,group,_ = read(entry)
        if n != 0 or self.name not in group:
            raise ValueError('genesis')
        self.db.execute('INSERT OR IGNORE INTO history VALUES(0,?,1)',(entry,))
        return self.get(0) == entry

    def stage(self,base,entry,witnesses):
        n,group,_ = read(base)
        m,new,_ = read(entry)
        if (m != n+1 or self.name not in new or not majority(group,witnesses)
                or any(new[k]!=group[k] for k in new.keys() & group.keys())):
            return False
        if self.name in group and self.get(n) != base:
            return False
        self.db.execute('INSERT OR IGNORE INTO history VALUES(?,?,0)',(m,entry))
        return self.get(m,False) == entry

    def activate(self,entry,installed):
        m,new,_ = read(entry)
        if not majority(new,installed) or self.get(m,False) != entry:
            return False
        self.db.execute('UPDATE history SET active=1 WHERE n=?',(m,))
        return True

    def vote(self,n,kind,ballot,value):
        base = self.get(n)
        if not base or kind not in ('next','elect'):
            return None
        if value is not None:
            if kind == 'next' and read(value)[0] != n+1:
                return None
            if kind == 'elect' and value not in read(base)[1]:
                return None
        # Reopening an old decision can only recover its chosen value.
        return self.voter.vote(2*n + int(kind == 'elect'),ballot,value)


def decide(call,base,ballot,proposal=None,kind='next',subset=None):
    n,group,_ = read(base)
    contacts = set(group) if subset is None else set(group).intersection(subset)
    def phase(value):
        replies = {}
        for k in sorted(contacts):
            try:
                response = call(k,'vote',n,kind,ballot,value)
            except (OSError,EOFError):
                continue
            if response is not None:
                replies[k] = response
        if not majority(group,replies):
            raise Unavailable('hold for quorum')
        return replies
    accepted,data = max(phase(None).values(),key=lambda x:x[0])
    if not accepted:
        data = proposal
    if data is None:
        raise Unavailable('no recoverable value')
    return data,sorted(phase(data))


def install(call,base,entry,witnesses,after_stage=None):
    _,group,_ = read(entry)
    def collect(method,*args):
        ok = []
        for key in sorted(group):
            try:
                if call(key,method,*args):
                    ok.append(key)
                    if method=='stage' and after_stage:
                        after_stage(len(ok))
            except (OSError,EOFError):
                continue
        if not majority(group,ok):
            raise Unavailable('incomplete '+method)
        return ok
    copied = collect('stage',base,entry,witnesses)
    return collect('activate',entry,copied)
