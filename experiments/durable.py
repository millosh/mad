"""One SQLite file per hierarchy. Small queues, single transaction per decision."""
import base64
import json
import sqlite3
import time
from budget import BOOT, S
from fractions import Fraction

from fair import Fair


class Durable:
    def __init__(self, path, root, groups, leaves, limit=64):
        self.config = json.dumps([root, groups, leaves, limit], sort_keys=True)
        self.db = sqlite3.connect(path, isolation_level=None)
        try:
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("BEGIN IMMEDIATE")
            q = Fair(self.db, *json.loads(self.config))
            self.db.execute("CREATE TABLE IF NOT EXISTS scheduler(id INTEGER PRIMARY KEY, config, state)")
            self.db.execute("CREATE TABLE IF NOT EXISTS receipts(op TEXT PRIMARY KEY, args, reply)")
            self.db.execute("INSERT OR IGNORE INTO scheduler VALUES(1,?,?)",
                            (self.config, self.dump(q)))
            self.restore()
            self.db.commit()
        except BaseException:
            self.db.close()
            raise

    @staticmethod
    def dump(q):
        return json.dumps([{k: str(v) for k, v in q.service.items()}, str(q.floor),
                           {k: str(v) for k, v in q.group_floor.items()},
                           {k: list(v) for k, v in q.q.items()}], sort_keys=True)

    def restore(self):
        config, state = self.db.execute("SELECT config,state FROM scheduler WHERE id=1").fetchone()
        if config != self.config:
            raise ValueError("hierarchy changed")
        q = Fair(self.db, *json.loads(config))
        service, floor, groups, pending = json.loads(state)
        q.service = {k: Fraction(v) for k, v in service.items()}
        q.floor = Fraction(floor)
        q.group_floor = {k: Fraction(v) for k, v in groups.items()}
        for k, items in pending.items():
            q.q[k].extend(items)
        return q

    def apply(self, op, args, now=None):
        if not isinstance(op, str) or not op:
            raise ValueError("operation ID")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            encoded = json.dumps(args)
            old = self.db.execute("SELECT args,reply FROM receipts WHERE op=?", (op,)).fetchone()
            if old:
                if old[0] != encoded:
                    raise ValueError("conflicting operation")
                reply = json.loads(old[1])
            else:
                q = self.restore()
                # A different boot has an unrelated monotonic epoch. Carry
                # balances unchanged and earn no refill for unobserved time.
                if not args and BOOT != 'test':
                    if now is None:
                        now = time.monotonic_ns()
                    self.db.execute("UPDATE buckets SET boot=?,tick=? WHERE boot<>?",
                                    (BOOT, now, BOOT))
                reply = q.enqueue(*args) if args else q._pop(now)
                self.db.execute("UPDATE scheduler SET state=? WHERE id=1", (self.dump(q),))
                self.db.execute("INSERT INTO receipts VALUES(?,?,?)", (op, encoded, json.dumps(reply)))
            self.db.commit()
            return reply
        except BaseException:
            self.db.rollback()
            raise

    def checkpoint(self, now=None):
        """Persist earned refill, even if no packet fits. Never credit a boot gap."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if now is None:
                now = time.monotonic_ns()
            q = self.restore()
            policies = {'root': q.root}
            for leaf in q.leaves:
                policies.update(q.path(leaf))
            rows = self.db.execute("SELECT scope,kind,boot,tick,credit FROM buckets").fetchall()
            for scope, kind, boot, tick, credit in rows:
                if boot == BOOT:
                    if now < tick:
                        raise ValueError("clock regression")
                    rate, burst = policies[scope][kind]
                    credit = min(burst*S, credit + rate*(now-tick))
                elif BOOT == 'test':
                    raise ValueError("unknown boot")
                self.db.execute("UPDATE buckets SET credit=?,boot=?,tick=? WHERE scope=? AND kind=?",
                                (credit, BOOT, now, scope, kind))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def enqueue(self, op, leaf, data):
        return self.apply(op, [leaf, len(data), base64.b64encode(data).decode()])

    def pop(self, op, now=None):
        # A poll, including an empty one, is immutable. Use a fresh ID for a new poll.
        reply = self.apply(op, [], now)
        return None if reply is None else (reply[0], base64.b64decode(reply[1]))

    def close(self):
        self.db.close()
