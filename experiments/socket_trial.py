import tempfile,sqlite3,time
from pathlib import Path
from transport import Stack
from fair import Fair

def exact(stack,key,size):
    out=b''
    while len(out)<size:
        part=stack.receive(key,size-len(out))
        if not part:raise EOFError
        out+=part
    return out

def trial():
    with tempfile.TemporaryDirectory() as folder:
        bus=Path(folder)/'bus'
        nodes=[]
        routes={(1,6001),(2,6002),(1,6003)}
        try:
            for addr in (1,2):nodes.append(Stack(bus,addr,routes))
            a,b=nodes
            listener=a.open('tcp')
            try:a.bind(listener,5999)
            except PermissionError:pass
            else:raise AssertionError('policy bypass')
            a.bind(listener,6001)
            a.listen(listener)
            c=b.open('tcp')
            b.connect(c,1,6001)
            s=a.accept(listener)
            payload=bytes(range(256))*16
            assert b.send(c,payload)==len(payload)
            assert exact(a,s,len(payload))==payload
            b.shutdown_write(c)
            assert a.receive(s,1)==b''
            assert a.send(s,b'confirmed')==9
            assert exact(b,c,9)==b'confirmed'
            for node,h in [(a,s),(a,listener),(b,c)]:node.close(h)
            try:a.send(s,b'late')
            except KeyError:pass
            else:raise AssertionError
            print('TCP 4096 bytes, half-close, reply, invalid handle and denied endpoint verified')
            u=a.open('udp')
            v=b.open('udp')
            a.bind(u,6003)
            b.bind(v,6002)
            a.connect(u,2,6002)
            b.connect(v,1,6003)
            rule={'bytes':[65536,65536],'ops':[200,200]}
            db=sqlite3.connect(':memory:')
            sched=Fair(db,rule,{'A':(1,rule),'B':(2,rule)},
                       {'x':('A',1,rule),'y':('A',1,rule),'z':('B',1,rule)})
            wins=dict.fromkeys('xyz',0)
            for l in wins:
                for i in range(48):sched.enqueue(l,32,l.encode()+bytes([i])*31)
            for i in range(60):
                l,data=sched.pop(time.monotonic_ns())
                assert a.send(u,data)==len(data)
                assert b.receive(v,64)==data
                wins[l]+=1
            assert wins==dict(x=10,y=10,z=40)
            assert b.send(v,b'back')==4 and a.receive(u,32)==b'back'
            print('UDP 60 datagrams and return verified, weighted shares',wins)
            a.close(u);b.close(v)
            db.close()
        finally:
            for n in nodes:n.stop()
if __name__=='__main__':
    if not __debug__:raise RuntimeError
    trial()
