"""M0 v2 local capacity owner. Caller identity and integer clock supplied by trusted harness."""
import sqlite3
from contract import check,keys,name,positive

class Owner:
    def __init__(self,path,capacity):
        check(positive(capacity),'capacity')
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, capacity INTEGER, tick INTEGER);
        CREATE TABLE IF NOT EXISTS grants(who TEXT PRIMARY KEY, quota INTEGER, expires INTEGER);
        CREATE INDEX IF NOT EXISTS grant_expiry ON grants(expires);
        CREATE TABLE IF NOT EXISTS leases(who TEXT, rid TEXT, slots INTEGER, deadline INTEGER,
          phase TEXT, PRIMARY KEY(who,rid));
        """)
        self.db.execute('INSERT OR IGNORE INTO config VALUES(1,?,0)',(capacity,))
        if self.db.execute('SELECT capacity FROM config').fetchone()[0]!=capacity:
            self.db.close()
            raise ValueError('capacity mismatch')

    def close(self):
        self.db.close()

    def grant(self,who,quota,expires):
        check(name(who) and positive(quota) and positive(expires),'grant')
        self.db.execute('INSERT INTO grants VALUES(?,?,?)',(who,quota,expires))

    def used(self,who=None):
        sql="SELECT coalesce(sum(slots),0) FROM leases WHERE phase IN ('pending','active')"
        if who is None: return self.db.execute(sql).fetchone()[0]
        return self.db.execute(sql+' AND who=?',(who,)).fetchone()[0]

    def request(self,t,who,msg):
        keys(msg,'schema op id slots deadline')
        op,rid,k,d=(msg[x] for x in ('op','id','slots','deadline'))
        check(type(msg['schema']) is int and msg['schema']==2 and
              name(who) and name(rid) and positive(k) and positive(d)
              and type(t) is int and 0<=t<2**63 and max(k,d)<2**63
              and op in ('reserve','commit','release','status'),'request')
        db=self.db
        db.execute('BEGIN IMMEDIATE')
        try:
            cap,last=db.execute('SELECT capacity,tick FROM config').fetchone()
            check(t>=last,'clock rollback')
            if t>last:
                db.execute('UPDATE config SET tick=?',(t,))
                db.execute("""UPDATE leases SET phase='expired' WHERE phase IN ('pending','active')
                    AND (deadline<=? OR who IN (SELECT who FROM grants WHERE expires<=?))""",(t,t))
            result=self.apply(t,who,op,rid,k,d,cap)
            check(self.used()<=cap,'capacity exceeded')
            db.commit()
            return result
        except BaseException:
            db.rollback()
            raise

    def apply(self,t,who,op,rid,k,d,cap):
        db=self.db
        row=db.execute('SELECT slots,deadline,phase FROM leases WHERE who=? AND rid=?',(who,rid)).fetchone()
        if row:
            if row[:2]!=(k,d): return 'conflict'
            phase=row[2]
            if phase not in ('pending','active') or op in ('reserve','status'): return phase
            phase='released' if op=='release' else 'active'
            db.execute('UPDATE leases SET phase=? WHERE who=? AND rid=?',(phase,who,rid))
            return phase
        if op!='reserve': return 'missing'
        grant=db.execute('SELECT quota,expires FROM grants WHERE who=?',(who,)).fetchone()
        if not grant or grant[1]<=t: phase='denied'
        elif d<=t: phase='expired'
        elif k>grant[0]-self.used(who): phase='denied'
        elif k>cap-self.used(): phase='busy'
        else: phase='pending'
        db.execute('INSERT INTO leases VALUES(?,?,?,?,?)',(who,rid,k,d,phase))
        return phase
