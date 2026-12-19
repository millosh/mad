"""Restart after k admissions with saturated queues. Compare full and partial state."""
import csv
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path
from durable import Durable
from fair import Fair
from peer_pair import CONFIG


def run(period, full):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'test.db'
        counts = Counter()
        trace = []
        if full:
            q = Durable(path, *CONFIG)
        else:
            db = sqlite3.connect(path)
            q = Fair(db, *CONFIG)
        for leaf in 'xyz':
            if full:
                q.enqueue(leaf, leaf, bytes(32))
            else:
                q.enqueue(leaf, 32, bytes(32))
        for i in range(120):
            if i and period and i % period == 0:
                if full:
                    q.close()
                    q = Durable(path, *CONFIG)
                else:
                    # Replay one pending item per queue, retain meters only.
                    db.close()
                    db = sqlite3.connect(path)
                    q = Fair(db, *CONFIG)
                    for leaf in 'xyz':
                        q.enqueue(leaf, 32, bytes(32))
            if full:
                leaf, data = q.pop('p'+str(i), 0)
                q.enqueue('e'+str(i), leaf, data)
            else:
                leaf, data = q.pop(0)
                q.enqueue(leaf, 32, data)
            counts[leaf] += 1
            trace.append(leaf)
        q.db.close()
        return [counts[k] for k in 'xyz'], trace


if __name__ == '__main__':
    baseline = run(0, False)[1]
    with open('restart_matrix.csv', 'w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['period', 'state', 'x', 'y', 'z', 'different_positions'])
        for period in (0, 1, 2, 3, 4, 5, 6, 7, 10, 12, 30):
            for full in (False, True):
                totals, trace = run(period, full)
                diff = sum(a != b for a, b in zip(baseline, trace, strict=True))
                if full and diff:
                    raise AssertionError(period)
                writer.writerow([period, 'full' if full else 'meters', *totals, diff])
