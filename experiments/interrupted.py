"""Host ledger for framed commands crossing an instrumented Genode echo path."""
import sqlite3


class Receiver:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS effects(op BLOB PRIMARY KEY,payload BLOB)')
        self.db.execute('CREATE TABLE IF NOT EXISTS total(id INTEGER PRIMARY KEY,amount)')
        self.db.execute('INSERT OR IGNORE INTO total VALUES(1,0)')
        self.reconnect()

    def reconnect(self):
        self.pending = bytearray()

    def receive(self, fragment):
        self.pending.extend(fragment)
        if len(self.pending) < 12:
            return 'partial'
        op = bytes(self.pending[:8])
        size = int.from_bytes(self.pending[8:12], 'big')
        if size > 4096 or len(self.pending) > size+12:
            raise ValueError('invalid length')
        if len(self.pending) < size+12:
            return 'partial'
        data = bytes(self.pending[12:])
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.db.execute('SELECT payload FROM effects WHERE op=?',(op,)).fetchone()
            if row and row[0] != data:
                raise ValueError('conflicting operation')
            if not row:
                self.db.execute('INSERT INTO effects VALUES(?,?)',(op,data))
                self.db.execute('UPDATE total SET amount=amount+? WHERE id=1',(size,))
            self.db.commit()
            self.reconnect()
            return 'duplicate' if row else 'applied'
        except BaseException:
            self.db.rollback()
            raise

    def total(self):
        return self.db.execute('SELECT amount FROM total').fetchone()[0]


def frame(op, data):
    if len(op) != 8 or len(data)>4096:
        raise ValueError('frame')
    return op + len(data).to_bytes(4,'big') + data


def retry_policy(receiver_has_atomic_receipts):
    return 'repeat same ID' if receiver_has_atomic_receipts else 'hold for reconciliation'
