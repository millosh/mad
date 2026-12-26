"""Versioned review evidence, signed roster changes and a local effect fence."""
import json
import sqlite3
from contextlib import contextmanager
from certified import canonical, digest, require, verify, sign
from evidence16 import check_scope


class Review:
    def __init__(self,path,root,scope):
        check_scope(scope)
        keys=root['keys']
        require({'operator','registrar'}<=set(keys) and len(set(keys.values()))==len(keys))
        self.keys=dict(keys)
        self.ref=digest(['review17',root,scope])
        self.eligible=set(keys)-{'operator','registrar'}
        self.roster(root['members'])
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS review(id PRIMARY KEY,state)')
        initial=dict(id=self.ref,epoch=scope[3],members=root['members'],reports={},
                     approval=None,effect=None,history=[],blocked=False)
        self.db.execute('INSERT OR IGNORE INTO review VALUES(1,?)',(canonical(initial),))
        self.read()

    def roster(self,members):
        require(type(members) is list and all(type(k) is str for k in members)
                and 2<=len(members)<=16 and sorted(set(members))==members
                and set(members)<=self.eligible)

    def read(self):
        state=json.loads(self.db.execute('SELECT state FROM review WHERE id=1').fetchone()[0])
        require(state['id']==self.ref)
        return state

    @contextmanager
    def edit(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            s=self.read()
            yield s
            self.db.execute('UPDATE review SET state=? WHERE id=1',(canonical(s),))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    @staticmethod
    def view(s):
        return [s['id'],s['epoch'],s['members'],s['reports']]

    @staticmethod
    def clear(s):
        return not s['blocked'] and all(k in s['reports'] and s['reports'][k][0][4]=='clear' for k in s['members'])

    def late_report(self,s,packet):
        raise ValueError('stale witness or epoch')

    def report(self,packet):
        body,sig=packet
        ref,epoch,author,prev,vote,note=body
        require(ref==self.ref and type(epoch) is int and author in self.eligible
                and vote in ('clear','object') and type(note) is str and 0<len(note)<=256)
        verify(self.keys[author],'witness17',body,sig)
        with self.edit() as s:
            require(s['effect'] is None)
            if s['epoch']!=epoch or author not in s['members']:
                return self.late_report(s,packet)
            old=s['reports'].get(author)
            if ['report',packet] in s['history'] or ['gap',packet] in s['history']:
                return False
            if prev!=digest(old):
                s['blocked']=True
                s['approval']=None
                s['history'].append(['gap',packet])
                return False
            s['reports'][author]=packet
            s['history'].append(['report',packet])
            s['approval']=None
            return True

    def change(self,packet):
        body,sig=packet
        prior,members=body
        self.roster(members)
        verify(self.keys['registrar'],'roster17',body,sig)
        with self.edit() as s:
            require(not s['blocked'] and prior==digest(self.view(s)) and s['effect'] is None and members!=s['members'])
            # Removing a party requires its current clearance. Additions cannot erase vetoes.
            for k in set(s['members'])-set(members):
                require(k in s['reports'] and s['reports'][k][0][4]=='clear')
            s['history'].append(['change',packet])
            carried={k:p for k,p in s['reports'].items() if p[0][4]=='object'}
            s.update(epoch=s['epoch']+1,members=members,reports=carried,approval=None)

    def approve(self,packet):
        body,sig=packet
        verify(self.keys['operator'],'approve17',body,sig)
        with self.edit() as s:
            require(body==[digest(self.view(s)),'approve'] and self.clear(s)
                    and s['effect'] is None)
            if s['approval'] is None:
                s['approval']=packet
                s['history'].append(['approve',packet])

    def apply(self,packet):
        # The effect is ONLY this durable marker. No external device transaction.
        with self.edit() as s:
            require(s['approval']==packet and packet is not None
                    and packet[0]==[digest(self.view(s)),'approve'] and self.clear(s))
            if s['effect'] is None:
                s['effect']=digest([self.ref,packet])
                s['history'].append(['effect',s['effect']])
            return s['effect']

    def close(self):
        self.db.close()


def packet(path,purpose,body):
    require(purpose in ('approve','witness','roster'))
    return [body,sign(path,purpose+'17',body)]
