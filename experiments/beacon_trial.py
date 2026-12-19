"""Loopback multicast discovery. No endpoint roster, broadcast or peer probing."""
from pathlib import Path
import json
import multiprocessing as mp
import secrets
import socket
import tempfile
import time
from ancestry import View,produce
from certified import canonical,digest,require,verify
from market import Provider, Wallet, validate_offer

GROUP='239.255.13.37'
LOOP='127.0.0.1'


def seller(home,site,key,root,port,ready,stop):
    provider=Provider(home/(site+'.db'),root,site,key,1,2 if site=='A' else 5)
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as group, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as inbox:
        group.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        group.bind((GROUP,port))
        group.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(GROUP)+socket.inet_aton(LOOP))
        inbox.bind((LOOP,0))
        import select
        ready.set()
        while not stop.is_set():
            for sock in select.select([group,inbox],[],[],.2)[0]:
                data,source=sock.recvfrom(4096)
                if source[0]!=LOOP:
                    continue
                try:
                    msg=json.loads(data)
                    if sock is group:
                        if msg[0]!=digest(root) or len(msg[1])!=32:
                            continue
                        answer=provider.offer(msg[1],list(inbox.getsockname()),10)
                    else:
                        answer=provider.invoke(msg[1],1) if msg[0]=="invoke" else provider.admit(msg,1)
                    inbox.sendto(canonical(answer),source)
                except (TypeError,ValueError,KeyError,IndexError):
                    continue
    provider.close()


def discover(sock,root,port):
    nonce=secrets.token_hex(16)
    offers={}
    sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(LOOP))
    sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,0)
    sock.sendto(canonical([digest(root),nonce]),(GROUP,port))
    end=time.monotonic()+1
    while time.monotonic()<end:
        sock.settimeout(end-time.monotonic())
        try:
            raw,addr=sock.recvfrom(4096)
            offer=json.loads(raw)
            body=validate_offer(root,offer)
            require(body['nonce']==nonce and body['endpoint']==list(addr)
                    and addr[0]==LOOP and body['until']>1)
            offers[body['seller']]=offer
        except TimeoutError:
            break
        except (ValueError,TypeError,KeyError):
            continue
    return sorted(offers.values(),key=lambda x:(x[0]['price'],x[0]['seller']))


def run(home):
    anchor,chain,keys=produce(home)
    v=View(home/'view',anchor)
    v.learn(chain[:2])
    v.close()
    v=View(home/'view',anchor)
    root=v.learn(chain)
    v.close()
    w=Wallet(home/'wallet',root,'C',keys['C'],15)
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.bind((LOOP,0))
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as tmp:
            tmp.bind((LOOP,0))
            port=tmp.getsockname()[1]
        stop=mp.Event()
        children=[]
        try:
            for name in 'AB':
                ready=mp.Event()
                p=mp.Process(target=seller,args=(home,name,keys[name],root,port,ready,stop))
                p.start()
                children.append(p)
                require(ready.wait(5))
            offers=discover(sock,root,port)
            require(len(offers)==2)
            print('epoch',root['epoch'],'discovered',[(x[0]['seller'],x[0]['price']) for x in offers])
            sock.settimeout(3)
            for op,index in [('first',0),('busy',0),('fallback',1)]:
                offer=offers[index]
                endpoint=tuple(offer[0]['endpoint'])
                req=w.bid(op,offer,1,2,5,1)
                sock.sendto(canonical(req),endpoint)
                raw,source=sock.recvfrom(4096)
                require(source==endpoint)
                if op=='first':
                    # Lose the first reply. The local reservation survives a wallet restart.
                    w.close()
                    w=Wallet(home/'wallet',root,'C',keys['C'],15)
                    require(w.available()==11)
                    sock.sendto(canonical(req),endpoint)
                    repeated,source=sock.recvfrom(4096)
                    require(repeated==raw and source==endpoint)
                    raw=repeated
                result=w.settle(op,json.loads(raw))
                require(result==('refused' if op=='busy' else 'granted'))
                if result=='granted':
                    command=w.invocation(op,1,'sample-'+op)
                    sock.sendto(canonical(['invoke',command]),endpoint)
                    data,addr=sock.recvfrom(4096)
                    output,sig=json.loads(data)
                    verify(root['keys'][offer[0]['seller']],'output',output,sig)
                    require(addr==endpoint and output==[digest(command[0]),('sample-'+op)[::-1]])
                print(op,result,'available',w.available(),'service verified' if result=='granted' else '')
            require(w.available()==1)
        finally:
            w.close()
            stop.set()
            for p in children:
                p.join(4)
                if p.is_alive():
                    p.kill()
                    p.join()
            require(all(p.exitcode==0 for p in children))


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
