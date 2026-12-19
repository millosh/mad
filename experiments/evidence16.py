"""Two required witnesses, one operator. Signed immutable final reports only."""
import json
import sqlite3
from certified import canonical, digest, require, sign, verify


def check_scope(scope):
    require(type(scope) is list and len(scope)==4)
    incident,group,action,epoch=scope
    require(all(type(x) is str and 0<len(x)<=64 for x in (incident,group)))
    require(action=='restart' and type(epoch) is int and epoch>0)


def summary(records,required):
    """A summary can expose disagreement even if the review is deferred."""
    states={r[1] for r in records}
    authors={r[0] for r in records}
    if len(records)!=len(authors):
        return 'equivocation'
    if authors!=set(required):
        return 'incomplete'
    if len(states)>1:
        return 'conflict'
    return 'hold' if 'object' in states else 'ready'


class Inbox:
    def __init__(self,path,root,scope):
        check_scope(scope)
        require(set(root['keys'])=={'L','R','operator'} and
                len(set(root['keys'].values()))==3)
        self.keys=dict(root['keys'])
        self.id=digest(['review16',root,scope])
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS reports(scope,src,body,sig,PRIMARY KEY(scope,src,body))')
        self.db.execute('CREATE TABLE IF NOT EXISTS decisions(scope PRIMARY KEY,body,sig)')

    def add(self,packet):
        body,sig=packet
        ref,who,vote,note=body
        require(ref==self.id and who in ('L','R') and vote in ('clear','object'))
        require(type(note) is str and 0<len(note)<=256)
        verify(self.keys[who],'report16',body,sig)
        return self.db.execute('INSERT OR IGNORE INTO reports VALUES(?,?,?,?)',
                               (self.id,who,canonical(body),sig)).rowcount==1

    def view(self):
        rows=[json.loads(body)[1:] for body, in self.db.execute(
            'SELECT body FROM reports WHERE scope=? ORDER BY src,body',(self.id,))]
        return [self.id,summary(rows,('L','R')),rows]

    def decide(self,packet):
        # A signature over an old display must never commit against a new display.
        body,sig=packet
        verify(self.keys['operator'],'decision16',body,sig)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            view=self.view()
            require(body[0]==digest(view) and len(body)==2)
            require(body[1]=='hold' or (body[1]=='approve' and view[1]=='ready'))
            self.db.execute('INSERT OR IGNORE INTO decisions VALUES(?,?,?)',
                            (self.id,canonical(body),sig))
            require(self.db.execute('SELECT body FROM decisions WHERE scope=?',
                                    (self.id,)).fetchone()==(canonical(body),))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def status(self):
        # Read both tables in one snapshot. No external effect is dispatched.
        self.db.execute('BEGIN')
        try:
            view=self.view()
            row=self.db.execute('SELECT body FROM decisions WHERE scope=?',(self.id,)).fetchone()
            if not row:
                return view[1]
            ref,choice=json.loads(row[0])
            return choice if ref==digest(view) else 'review required'
        finally:
            self.db.rollback()

    def close(self):
        self.db.close()


def packet(path,purpose,body):
    return [body,sign(path,purpose+'16',body)]
