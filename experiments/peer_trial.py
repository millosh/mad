from run_network import wait,query,launch
from network import provision
import sqlite3,signal,os,tempfile,time,json,select
from pathlib import Path

def run():
    with tempfile.TemporaryDirectory() as tmp:
        a,b,c=[Path(tmp)/i for i in 'ABC']
        peers=[a,b,c]
        cfg=[provision(d,byte_rate=1) for d in peers]
        handles=[]
        try:
            for d in peers: handles.append(os.pidfd_open(launch(d)))
            first,x,y=map(wait,peers)
            for d in (b,c): (d/'peers.json').write_text(json.dumps({'A':cfg[0]['module']}))
            payload=b'peer-run'.hex()
            def echo(g,k):return query(a,id=k,generation=g,payload=payload)
            assert echo(1,'first')==['ok',payload]
            signal.pidfd_send_signal(handles[0],signal.SIGSTOP)
            time.sleep(.7)
            assert not select.select([handles[0]],[],[],0)[0]
            signal.pidfd_send_signal(handles[0],signal.SIGCONT)
            assert query(a,op='describe')==first
            print('paused owner held its lock; no takeover')
            start=time.monotonic()
            signal.pidfd_send_signal(handles[0],signal.SIGKILL)
            replacement=wait(a,first['instance'])
            elapsed=time.monotonic()-start
            handles.append(os.pidfd_open(replacement['pid']))
            assert replacement['module']==first['module'] and replacement['device']==first['device']
            assert replacement['generation']==2
            assert echo(1,'first')=='stale'
            assert echo(2,'first')==['cached',payload]
            assert echo(2,'next')[0]=='throttled'
            assert query(b,op='describe')==x and query(c,op='describe')==y
            with sqlite3.connect(a/'state.db') as db:
                rows=db.execute('SELECT previous,peer FROM recoveries').fetchall()
                assert len(rows)==1 and rows[0] in [(1,'B'),(1,'C')]
            print('winner',rows[0][1],'seconds',round(elapsed,3),'generation 2, receipts and debit preserved')
            signal.pidfd_send_signal(handles[-1],signal.SIGKILL)
            time.sleep(1)
            with sqlite3.connect(a/'state.db') as db:
                assert db.execute('SELECT generation FROM config').fetchone()[0]==2
            print('second loss did not exceed recovery budget')
        finally:
            for d in (b,c): (d/'peers.json').unlink(missing_ok=True)
            for fd in handles:
                try:signal.pidfd_send_signal(fd,signal.SIGTERM)
                except ProcessLookupError:pass
                os.close(fd)
            time.sleep(.25)
if __name__=='__main__':
    if not __debug__:raise RuntimeError
    run()
