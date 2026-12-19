"""Validate complete membership histories from a locally pinned starting record."""
import json
from pathlib import Path
import sqlite3
from certified import (Ledger, digest, inspect, invitation, new_key, public,
                       require, verify_votes)


def verify_chain(anchor, chain):
    current=anchor
    used=set(anchor['keys'].values())
    history=[digest(anchor)]
    for package,receipts in chain:
        keys=inspect(current,package)
        plan=package[0]
        verify_votes(keys,'installed',plan,receipts)
        require(used.isdisjoint(keys.values()))
        used.update(keys.values())
        # Different valid witness subsets for the same decision share one identity.
        current=dict(run=anchor['run'],epoch=plan['epoch'],keys=keys,parent=digest(plan))
        history.append(digest(current))
    return current,history


class View:
    """Record all verified tips atomically. A stale branch cannot replace one."""
    def __init__(self,path,anchor):
        self.anchor=anchor
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS tips(n INTEGER PRIMARY KEY,tip TEXT)')
        self.db.execute('INSERT OR IGNORE INTO tips VALUES(0,?)',(digest(anchor),))
        if self.db.execute('SELECT tip FROM tips WHERE n=0').fetchone()[0]!=digest(anchor):
            self.db.close()
            raise ValueError('anchor changed')

    def learn(self,chain):
        current,history=verify_chain(self.anchor,chain)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old=[r[0] for r in self.db.execute('SELECT tip FROM tips ORDER BY n')]
            require(old==history[:len(old)])
            self.db.executemany('INSERT INTO tips VALUES(?,?)',enumerate(history[len(old):],len(old)))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        return current

    def close(self):
        self.db.close()


def cohort(home,n):
    paths={k:Path(home)/f'{n}-{k}.pem' for k in 'ABC'}
    for p in paths.values():
        new_key(p)
    return paths


def produce(home,depth=4):
    # The fixture owns all disposable identities. Verification uses only public data.
    old=cohort(home,0)
    anchor=dict(epoch=0,run='lineage-trial',keys={k:public(p) for k,p in old.items()})
    current=anchor
    chain=[]
    for n in range(1,depth+1):
        new=cohort(home,n)
        cards={k:invitation(current,k,old[k],new[k],100) for k in old}
        plan=dict(epoch=n,root=digest(current),members=cards,
                  snapshot=json.dumps(dict(service='compute',sequence=n)))
        votes={}
        for k in old:
            db=Ledger(Path(home)/f'seal-{n}-{k}',current,k)
            votes[k]=db.seal(plan,old[k],n)
            db.close()
        package=[plan,votes]
        nodes={k:Ledger(Path(home)/f'stage-{n}-{k}',current,k) for k in new}
        receipts={k:node.stage(package,new[k]) for k,node in nodes.items()}
        for node in nodes.values():
            node.activate(package,receipts)
            node.close()
        chain.append([package,receipts])
        current,history=verify_chain(anchor,chain)
        old=new
    return anchor,chain,old
