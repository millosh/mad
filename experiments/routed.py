"""Disposable guest lab. One authenticated fan-out, direct routed service calls."""
from itertools import combinations
from pathlib import Path
import json
import secrets
import socket
import subprocess
import time
from certified import canonical, digest, sign, verify, require
from market import Provider, Wallet, validate_offer, integer
from domain_node import addresses

PORT=41310
DEPS={'C':{'west','gateway'},'D':{'west','gateway'},'E':{'east','gateway'}}


def select_pair(prices,deps,failures,budget):
    require(integer(budget) and all(integer(x) for x in prices.values()))
    choices=[]
    for a,b in combinations(sorted(prices),2):
        if not deps.get(a) or not deps.get(b):
            continue
        cost=2*(prices[a]+prices[b])
        if cost<=budget and all(deps[a].isdisjoint(f) or deps[b].isdisjoint(f)
                                for f in failures):
            choices.append((cost,a,b))
    return min(choices,default=None)


def challenge(root,msg):
    body,sig=msg
    rid,nonce=body
    require(rid==digest(root) and isinstance(nonce,str) and len(nonce)==32)
    verify(root['keys']['A'],'discover',body,sig)
    return nonce


def accept(root,offer,nonce,source):
    body=validate_offer(root,offer)
    require(body['nonce']==nonce and body['endpoint']==list(source)
            and body['seller'] in DEPS and body['until']>1)
    return body['seller']


def trade(sock,endpoint,msg):
    sock.sendto(canonical(msg),endpoint)
    end=time.monotonic()+10
    while time.monotonic()<end:
        sock.settimeout(max(.01,end-time.monotonic()))
        data,source=sock.recvfrom(4096)
        if source==endpoint:
            reply=json.loads(data)
            if not isinstance(reply[0],dict):
                return reply
    raise TimeoutError


def buy(sock,root,gateway):
    wallet=Wallet('/state/buyer.db',root,'A','/key.pem',14)
    nonce=secrets.token_hex(16)
    body=[digest(root),nonce]
    query=canonical([body,sign('/key.pem','discover',body)])
    offers={}
    sock.settimeout(2)
    for _ in range(12):
        sock.sendto(query,(gateway,PORT))
        for _ in range(3):
            try:
                data,addr=sock.recvfrom(4096)
                offer=json.loads(data)
                seller=accept(root,offer,nonce,addr)
                offers[seller]=offer
            except TimeoutError:
                break
            except (ValueError,TypeError,KeyError):
                continue
            if len(offers)==3:
                break
        if len(offers)==3:
            break
    prices={s:o[0]['price'] for s,o in offers.items()}
    print('discovered',prices)
    faults=[{'west'},{'east'}]
    assert select_pair(prices,DEPS,[],14)==(10,'C','D')
    assert select_pair(prices,DEPS,faults+[{'gateway'}],14) is None
    pair=select_pair(prices,DEPS,faults,14)
    assert pair==(14,'C','E')
    def use(site,tick):
        msg=wallet.invocation(site,tick,'proof')
        result,sig=trade(sock,tuple(offers[site][0]['endpoint']),['use',msg])
        verify(root['keys'][site],'output',result,sig)
        require(result==[digest(msg[0]),'foorp'])
    for s in pair[1:]:
        bid=wallet.bid(s,offers[s],1,2,5,1)
        receipt=trade(sock,tuple(offers[s][0]['endpoint']),['bid',bid])
        require(wallet.settle(s,receipt)=='granted')
        use(s,1)
    require(wallet.available()==0)
    print('PAIR ACTIVE',pair)
    time.sleep(2)
    try:
        use('C',2)
    except (TimeoutError,OSError):
        use('E',2)
        print('SURVIVOR VERIFIED')
    else:
        raise AssertionError('expected loss')


def run():
    role=Path('/proc/cmdline').read_text().split('role=')[1][0]
    root=json.loads(Path('/trust.json').read_text())
    peers=addresses(role)
    for i,(ip,_) in enumerate(peers.values()):
        dev=f'eth{i}'
        subprocess.run(['ip','addr','add',ip+'/30','brd','+','dev',dev],check=True)
        subprocess.run(['ip','link','set',dev,'up'],check=True)
    buyer=addresses('A')['B'][0],PORT
    sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    sock.bind(('',PORT))
    if role=='B':
        Path('/proc/sys/net/ipv4/ip_forward').write_text('1')
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
    else:
        local,gw=peers['B']
        subprocess.run(['ip','route','add','default','via',gw],check=True)
        if role=='A':
            buy(sock,root,gw)
            time.sleep(120)
            return
        provider=Provider('/state/site.db',root,role,'/key.pem',1,dict(C=2,D=3,E=5)[role])
    print('READY',role)
    for _ in range(60):
        data,src=sock.recvfrom(4096)
        try:
            msg=json.loads(data)
            if role=='B':
                require(src==buyer)
                challenge(root,msg)
                for name,(ip,_) in peers.items():
                    if name!='A':
                        broadcast=ip.rsplit('.',1)[0]+'.'+str(int(ip.split('.')[-1])|3)
                        sock.sendto(data,(broadcast,PORT))
            elif src==(gw,PORT):
                nonce=challenge(root,msg)
                sock.sendto(canonical(provider.offer(nonce,[local,PORT],10)),buyer)
            elif src==buyer:
                kind,request=msg
                require(kind in ('bid','use'))
                answer=(provider.admit(request,1) if kind=='bid' else
                        provider.invoke(request,request[0][3]))
                sock.sendto(canonical(answer),buyer)
        except (TypeError,ValueError,IndexError,KeyError):
            continue


if __name__=='__main__':
    run()
