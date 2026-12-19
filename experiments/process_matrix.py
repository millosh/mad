"""Real subprocess experiments. Reuse the private fixture and no external devices."""
from test_process import Fixture,submit,call,recv
import csv,unittest,os
from pathlib import Path

def experiment(mode,size):
    case=unittest.TestCase()
    try:
        f=Fixture(case)
        p,_,x=f.start(mode)
        body=bytes(range(size))
        case.assertEqual(submit(x[0],'one',body),'queued')
        if mode=='normal':
            case.assertEqual(recv(x[0])['status'],'sent')
            p.kill()
        case.assertEqual(p.wait(timeout=4),dict(normal=-9,before=74,after=75,receipt=76)[mode])
        _,_,y=f.start()
        replay=call(y[0],'one',body)
        nextop=call(y[1],'two',b'!')
        committed=mode in ('normal','receipt')
        case.assertEqual(replay,'sent' if committed else 'unknown')
        case.assertEqual(nextop,'sent' if committed else 'reconcile')
        expected=(b'' if mode=='before' else body)+(b'!' if committed else b'')
        f.verify(expected)
        return [mode,size,replay,nextop,len(expected)]
    finally:
        case.doCleanups()

if __name__=='__main__':
    rows=[]
    for mode in ('normal','before','after','receipt'):
        for size in (1,64,256):
            a=experiment(mode,size)
            unittest.TestCase().assertEqual(a,experiment(mode,size))
            rows.append(a)
    with Path(__file__).with_suffix('.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(['stop','payload_bytes','retry','new_write','verified_total_bytes'])
        w.writerows(rows)
