import budget
"""Trusted fixture provisions this manifest. Client messages never select the principal."""
import json,uuid
from pathlib import Path

def new_id():
    return str(uuid.uuid4())

def provision(folder,limits=((16,2),(16,2),(16,2)),total=48):
    path=Path(folder)/'bindings.json'
    ports=[dict(module=new_id(),device=new_id(),channel=i,bytes=b,ops=n)
           for i,(b,n) in enumerate(limits)]
    manifest=dict(owner=new_id(),backend=new_id(),ports=ports,total=total,
                  order=[p['module'] for p in ports])
    with path.open('x') as f: json.dump(manifest,f)
    return manifest

class Registry:
    def __init__(self,db,config,count):
        self.db=db
        self.instance=new_id()
        self.config=config
        ports=config['ports']
        order=config['order']
        ids=[config['owner'],config['backend']]
        for p in ports:
            ids.extend((p['module'],p['device']))
        if len(ids)!=len(set(ids)) or any(str(uuid.UUID(x))!=x for x in ids):
            raise ValueError('identity')
        if (count!=len(ports)+1 or len(order)!=len(ports) or
            set(order)!={p['module'] for p in ports} or not 1<=len(ports)<=4 or
            any(type(p['channel'])!=int for p in ports) or
            sorted(p['channel'] for p in ports)!=list(range(len(ports)))):
            raise ValueError('bindings')
        values=[config['total']]+[p[k] for p in ports for k in ('bytes','ops')]
        if any(type(x)!=int or not 0<x<2**31 for x in values) or sum(p['bytes'] for p in ports)>config['total']:
            raise ValueError('capacity')
        self.renew=config.get('renew')
        if self.renew is not None:
            if set(self.renew)!={'parent','device'}: raise ValueError('renew')
            for policy in self.renew.values(): budget.validate(policy)
            budget.setup(db)
        self.by_module={p['module']:p for p in ports}
        self.by_device={p['device']:p for p in ports}
        self.slots=[self.by_module[m] for m in order]
        canonical=json.dumps({k:v for k,v in config.items() if k!='order'},sort_keys=True)
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS identity(k INTEGER PRIMARY KEY,manifest TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS lifecycle(device PRIMARY KEY,phase,generation)')
            old=db.execute('SELECT manifest FROM identity WHERE k=1').fetchone()
            if old:
                if old[0]!=canonical: raise ValueError('manifest mismatch')
            else:
                db.execute('INSERT INTO identity VALUES(1,?)',(canonical,))
                for p in ports:
                    db.execute("INSERT INTO lifecycle VALUES(?,'running',1)",(p['device'],))
        self.admin=len(ports)

    def state(self,p):
        phase,g=self.db.execute('SELECT phase,generation FROM lifecycle WHERE device=?',(p['device'],)).fetchone()
        used,n=self.db.execute('SELECT coalesce(sum(length(payload)),0),count(*) FROM log WHERE actor=?',
                               (p['device'],)).fetchone()
        return dict(phase=phase,generation=g,used=used,operations=n,**p)

    def control(self,q):
        if type(q)!=dict or type(q.get('device'))!=str: return 'invalid'
        p=self.by_device.get(q['device'])
        if p is None: return 'missing'
        state=self.state(p)
        op=q.get('op')
        if op=='status': return state
        if type(q.get('generation'))!=int or state['generation']!=q['generation']: return 'stale'
        target={('running','pause'):'paused',('paused','resume'):'running',
                ('paused','stop'):'stopped',('running','stop'):'stopped',
                ('stopped','start'):'running',('running','restart'):'running',
                ('paused','restart'):'running',('stopped','retire'):'retired'}.get((state['phase'],op)) if type(op)==str else None
        if not target: return 'invalid'
        with self.db:
            self.db.execute('UPDATE lifecycle SET phase=?, generation=generation+1 WHERE device=?',
                            (target,p['device']))
        return self.state(p)
