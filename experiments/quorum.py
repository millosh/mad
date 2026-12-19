"""Single-decree voting per log slot for a fixed three-peer crash-only lab."""
import sqlite3


class Unavailable(Exception):
    pass


class Voter:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS votes(slot INTEGER PRIMARY KEY, promise, ballot, value)')

    def vote(self, slot, ballot, value=None):
        # Proposers reserve distinct ballot numbers. None denotes prepare.
        self.db.execute('BEGIN IMMEDIATE')
        try:
            prior = self.db.execute('SELECT promise,ballot,value FROM votes WHERE slot=?',
                                    (slot,)).fetchone()
            promise, old, data = prior or (0, 0, None)
            if ballot < promise or (value is not None and old == ballot and value != data):
                self.db.rollback()
                return None
            if value is not None:
                old, data = ballot, value
            self.db.execute('INSERT OR REPLACE INTO votes VALUES(?,?,?,?)',
                            (slot, ballot, old, data))
            self.db.commit()
            return [old, data]
        except BaseException:
            self.db.rollback()
            raise


def choose(peers, slot, ballot, proposed=None):
    """Each key identifies one distinct provisioned voter. Only return after phase two."""
    if not set(peers) <= set('ABC'):
        raise ValueError('membership')
    def phase(value):
        replies = []
        for vote in peers.values():
            try:
                reply = vote(slot, ballot, value)
            except (OSError, EOFError):
                continue
            if reply is not None:
                replies.append(reply)
        if len(replies) < 2:
            raise Unavailable('insufficient votes')
        return replies
    accepted, data = max(phase(None), key=lambda r: r[0])
    if not accepted:
        data = proposed
    if data is None:
        raise Unavailable('no value to recover')
    phase(data)
    return data
