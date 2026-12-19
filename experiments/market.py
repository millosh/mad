"""Posted prices for nontransferable slot leases. Separate cooperative wallets."""
import json
import sqlite3
from contextlib import contextmanager
from certified import require, canonical, digest, sign, verify


@contextmanager
def transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def integer(x):
    return type(x) is int and 0 < x <= 1000000


def validate_offer(root,offer):
    body,sig=offer
    require(set(body)==set('root seller price until service nonce endpoint'.split()))
    require(body['root']==digest(root) and body['seller'] in root['keys'])
    require(integer(body['price']) and integer(body['until']) and body['service']=='compute')
    verify(root['keys'][body['seller']],'offer',body,sig)
    return body


class Book:
    def __init__(self,path,root,name,key,limit,role):
        require(integer(limit) and name in root['keys'])
        self.db=sqlite3.connect(path,isolation_level=None)
        self.root,self.name,self.key,self.limit=root,name,key,limit
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, body, tick)')
        config=canonical([digest(root),name,limit,role])
        self.db.execute('INSERT OR IGNORE INTO config VALUES(1,?,0)',(config,))
        require(self.db.execute('SELECT body FROM config').fetchone()[0]==config)
        self.db.execute('CREATE TABLE IF NOT EXISTS trades(id TEXT PRIMARY KEY, bid, status, cost, units, end)')
    def tick(self,t):
        require(type(t) is int and self.db.execute(
            'UPDATE config SET tick=? WHERE tick<=?',(t,t)).rowcount==1)
    def close(self):
        self.db.close()


class Wallet(Book):
    def __init__(self,path,root,name,key,limit):
        super().__init__(path,root,name,key,limit,'buyer')

    def available(self):
        return self.limit-self.db.execute(
            "SELECT coalesce(sum(cost),0) FROM trades WHERE status!='refused'").fetchone()[0]

    def bid(self,op,offer,units,duration,ceiling,now):
        body=validate_offer(self.root,offer)
        require(isinstance(op,str) and op and integer(units) and integer(duration))
        require(integer(ceiling) and body['price']<=ceiling)
        bid=[op,self.name,offer,units,duration]
        cost=units*duration*body['price']
        with transaction(self.db):
            self.tick(now)
            old=self.db.execute('SELECT bid FROM trades WHERE id=?',(op,)).fetchone()
            if old:
                require(old[0]==canonical(bid))
            else:
                require(now<body['until'] and self.available()>=cost)
                self.db.execute("INSERT INTO trades VALUES(?,?,'pending',?,?,NULL)",
                                (op,canonical(bid),cost,units))
        return [bid,sign(self.key,'bid',bid)]

    def invocation(self,op,tick,job):
        row=self.db.execute("SELECT bid,status,end FROM trades WHERE id=?",(op,)).fetchone()
        require(row and row[1]=='granted' and type(tick) is int)
        duration=json.loads(row[0])[4]
        require(row[2]-duration<=tick<row[2] and isinstance(job,str) and len(job)<=64)
        body=[digest(json.loads(row[0])),self.name,op,tick,job]
        return [body,sign(self.key,'invoke',body)]

    def settle(self,op,receipt):
        reply,sig=receipt
        with transaction(self.db):
            bid,status,end=self.db.execute('SELECT bid,status,end FROM trades WHERE id=?',(op,)).fetchone()
            data=json.loads(bid)
            seller=data[2][0]['seller']
            verify(self.root['keys'][seller],'lease',reply,sig)
            ref,result,until=reply
            require(ref==digest(data) and result in ('granted','refused'))
            require(status=='pending' or (result==status and end==until))
            self.db.execute('UPDATE trades SET status=?,end=? WHERE id=?',(result,until,op))
        return result


class Provider(Book):
    def __init__(self,path,root,name,key,limit,price):
        require(integer(price))
        self.price=price
        super().__init__(path,root,name,key,limit,'seller')
        self.db.execute('CREATE TABLE IF NOT EXISTS uses(lease,tick,job,PRIMARY KEY(lease,tick,job))')

    def offer(self,nonce,endpoint,until):
        body=dict(root=digest(self.root),seller=self.name,service='compute',
                  nonce=nonce,endpoint=endpoint,price=self.price,until=until)
        return [body,sign(self.key,'offer',body)]

    def admit(self,request,now):
        bid,sig=request
        op,buyer,offer,units,duration=bid
        require(buyer in self.root['keys'] and isinstance(op,str) and op)
        verify(self.root['keys'][buyer],'bid',bid,sig)
        body=validate_offer(self.root,offer)
        require(body['seller']==self.name and integer(units) and integer(duration))
        tid=digest([buyer,op])
        with transaction(self.db):
            self.tick(now)
            old=self.db.execute('SELECT bid,status,end FROM trades WHERE id=?',(tid,)).fetchone()
            if old:
                require(old[0]==canonical(bid))
                _,result,end=old
            else:
                used=self.db.execute("SELECT coalesce(sum(units),0) FROM trades WHERE status='granted' AND end>?",(now,)).fetchone()[0]
                ok=now<body['until'] and used+units<=self.limit
                result='granted' if ok else 'refused'
                end=now+duration if ok else now
                self.db.execute('INSERT INTO trades VALUES(?,?,?,?,?,?)',
                                (tid,canonical(bid),result,units*duration*body['price'] if ok else 0,units,end))
        reply=[digest(bid),result,end]
        return [reply,sign(self.key,'lease',reply)]

    def invoke(self,request,now):
        body,signature=request
        ref,buyer,op,tick,job=body
        require(buyer in self.root['keys'] and type(tick) is int and tick==now)
        require(isinstance(job,str) and len(job)<=64)
        verify(self.root['keys'][buyer],'invoke',body,signature)
        tid=digest([buyer,op])
        with transaction(self.db):
            self.tick(now)
            row=self.db.execute('SELECT bid,status,units,end FROM trades WHERE id=?',(tid,)).fetchone()
            require(row and row[1]=='granted' and digest(json.loads(row[0]))==ref)
            require(row[3]-json.loads(row[0])[4]<=now<row[3])
            self.db.execute('INSERT OR IGNORE INTO uses VALUES(?,?,?)',(tid,tick,job))
            used=self.db.execute('SELECT count(*) FROM uses WHERE lease=? AND tick=?',(tid,tick)).fetchone()[0]
            require(used<=row[2])
        result=[digest(body),job[::-1]]
        return [result,sign(self.key,'output',result)]
