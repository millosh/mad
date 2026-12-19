"""A single initially empty bucket. Simulate a new boot after each short interval."""
import csv
from budget import S
from durable import Durable


def run(period_ms, persist):
    rule = {'bytes': [128, 32], 'ops': [1000, 1000]}
    q = Durable(':memory:', rule, {'a':(1,rule)}, {'x':('a',1,rule)})
    try:
        q.enqueue('initial','x',bytes(32))
        assert q.pop('drain',0)
        delivered = []
        for i in range(1, 21):
            q.db.execute("UPDATE buckets SET boot='old'")
            if i == 1 or (delivered and delivered[-1] == i-1):
                q.enqueue('e'+str(i),'x',bytes(32))
            assert q.pop('start'+str(i),0) is None
            t = period_ms*10**6
            if q.pop('end'+str(i),t):
                delivered.append(i)
            if persist:
                q.checkpoint(t)
        return delivered
    finally:
        q.close()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('enable assertions')
    with open('reboot_matrix.csv','w',newline='') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow(['uptime_ms','checkpoint','delivered','intervals'])
        for ms in (50,100,125,200,249,250,300):
            for enabled in (False,True):
                output = run(ms,enabled)
                stride = (250+ms-1)//ms if enabled or ms >= 250 else 21
                assert output == list(range(stride,21,stride))
                writer.writerow([ms,int(enabled),len(output),' '.join(map(str,output))])
