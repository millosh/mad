"""Run only in the isolated Linux rump build; no system services or host TCP."""
import os,signal,socket,subprocess,sys,tempfile,time,json
from pathlib import Path
from network import bootstrap,provision,recv,send

def query(d,**q):
    with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as s:
        s.settimeout(7)
        s.connect(str(d/'endpoint'))
        send(s,**q)
        return recv(s)['result']

def wait(d,old=None):
    for i in range(150):
        try:
            info=query(d,op='describe')
            if info['instance']!=old:return info
        except (OSError,EOFError):pass
        time.sleep(.05)
    raise TimeoutError('no provider')

def launch(d):
    # Only the one-shot bootstrapper owns the Popen handle.
    code="import sys;from network import bootstrap,Path; print(bootstrap(Path(sys.argv[1])).pid)"
    return int(subprocess.check_output([sys.executable,'-c',code,str(d)],timeout=6))

def run():
    with tempfile.TemporaryDirectory(dir='/tmp') as base:
        a,b=[Path(base)/v for v in 'AB']
        ac=provision(a,4,1)
        provision(b,32,2)
        owners=set()
        try:
            for d in (a,b):
                pid=os.pidfd_open(launch(d))
                owners.add(pid)
                if d==a: firstfd=pid
            first,other=wait(a),wait(b)
            assert first['module']==ac['module'] and other['device']!=first['device']
            assert bootstrap(a).wait(timeout=4)==73
            print('launchers exited; two owners ready; duplicate refused')
            payload=bytes(range(8)).hex()
            def echo(d,g,k):
                return query(d,generation=g,id=k,payload=payload)
            assert echo(a,1,'once')==['ok',payload]
            assert echo(a,1,'once')==['cached',payload]
            assert echo(a,1,'next')[0]=='throttled'
            assert echo(b,1,'once')==['ok',payload]
            os.kill(first['workers'][0],signal.SIGKILL)
            next_=wait(a,first['instance'])
            assert query(b,op='describe')['instance']==other['instance']
            print('backend failure isolated; A independently re-executed; sibling still running')
            assert next_['generation']==2
            for k in ('module','device'):assert first[k]==next_[k]
            assert echo(a,1,'old')=='stale'
            assert echo(a,2,'once')==['cached',payload]
            status,delay=echo(a,2,'next')
            assert status=='throttled' and 0<delay<=4000000000
            print('replacement generation=2; stale rejected; receipt and debit retained; retry_ns',delay)
            time.sleep(delay/1e9+.03)
            assert echo(a,2,'next')==['ok',payload]
            assert echo(b,1,'next')==['ok',payload]
            print('refill verified; both stacks delivered fresh payloads')
            signal.pidfd_send_signal(firstfd,signal.SIGKILL)
            import select
            assert select.select([firstfd],[],[],3)[0]
            owners.add(os.pidfd_open(launch(a)))
            third=wait(a,next_['instance'])
            assert third['generation']==3 and third['device']==first['device']
            assert echo(a,3,'next')==['cached',payload]
            assert echo(a,3,'last')[0]=='throttled'
            assert other==query(b,op='describe')
            print('cold owner replacement generation=3; replay and budget preserved')
        finally:
            for pid in owners:
                try:signal.pidfd_send_signal(pid,signal.SIGTERM)
                except ProcessLookupError:pass
                finally:os.close(pid)
            time.sleep(.25)
if __name__=='__main__':
    if not __debug__: raise RuntimeError('assertions required')
    run()
