"""Two disjoint relay guests. Negotiate a signed, nonce-bound affine8 profile."""
from pathlib import Path
import json
import secrets
import socket
import subprocess
import time
from certified import canonical, digest, sign, verify, require
from evolution import Variant, compatible, execute, frame

LINKS=('AB','AD','BC','DC','BE','DE')
PORT=41415
# schema, implementation, charge, right. E has no acceptable common profile.
PROFILES={'C':[[1,0,1,'compute'],[1,1,1,'compute']],
          'E':[[2,1,1,'compute'],[1,0,1,'device']]}
WANT=[[1,1,1,'compute'],[1,0,1,'compute']]


def select(want,available):
    require(type(want) is list and type(available) is list and
            0<len(want)<=8 and 0<len(available)<=8)
    allowed={canonical(p) for p in WANT}
    offered={canonical(p) for p in available}
    for p in want:
        if canonical(p) in allowed & offered:
            require(compatible(Variant(),Variant(mode=p[1]))=='equivalent')
            return p
    return None


def issue(root,key,who,kind,data):
    body=[digest(root),who,kind,data]
    return [body,sign(key,'dual15',body)]


def check(root,packet,who,kind):
    body,sig=packet
    require(body[:3]==[digest(root),who,kind] and len(body)==4)
    verify(root['keys'][who],'dual15',body,sig)
    return body[3]


def validate(root,query,reply,path):
    nonce,paths,want=check(root,query,'A','query')
    require(path in paths)
    seller=reply[0][1]
    require(seller in ('C','E'))
    ref,via,options,chosen=check(root,reply,seller,'offer')
    require(ref==digest(query) and via==path and chosen==select(want,options))
    return seller,chosen


def serve(root,role,via,msg):
    # Stateless proof carries the original negotiation on each use.
    if msg[0][2]=='query':
        nonce,paths,want=check(root,msg,'A','query')
        require(via in paths and len(nonce)==32)
        options=PROFILES[role]
        return issue(root,'key.pem',role,'offer',
                     [digest(msg),via,options,select(want,options)])
    query,offer,x=check(root,msg,'A','use')
    seller,choice=validate(root,query,offer,via)
    require(role==seller and choice and type(x) is int and 0<=x<=255)
    v=Variant(mode=choice[1])
    result=execute(v,frame(v,x,0))[4]
    return issue(root,'key.pem',role,'result',[digest(msg),result])


def bindings(answers):
    # Keep the first compatible response per path. Negative replies never gate progress.
    ready={}
    for (path,_),binding in answers.items():
        if binding[2] is not None:
            ready.setdefault(path,binding)
    return ready


def buyer(sock,root,peers,partial=False):
    def ask(paths,want,required):
        query=issue(root,'key.pem','A','query',[secrets.token_hex(16),paths,want])
        answers={}
        for _ in range(10):
            for path in paths:
                missing=(path not in bindings(answers) if partial else
                         any((path,s) not in answers for s in 'CE'))
                if missing:
                    sock.sendto(canonical(query),peers[path])
            until=time.monotonic()+3
            while time.monotonic()<until:
                sock.settimeout(max(.01,until-time.monotonic()))
                try:
                    raw,src=sock.recvfrom(8192)
                except TimeoutError:
                    break
                path=next((k for k in paths if peers[k]==src),None)
                if not path:
                    continue
                try:
                    offer=json.loads(raw)
                    site,choice=validate(root,query,offer,path)
                    answers[path,site]=(query,offer,choice)
                except (ValueError,TypeError,KeyError,IndexError):
                    continue
                if partial:
                    ready=bindings(answers)
                    if len(ready)>=required:
                        return ready
                    continue
                ready=[p for p in paths if all((p,s) in answers for s in 'CE')]
                if len(ready)>=required:
                    for p in ready:
                        require(answers[p,'E'][2] is None and answers[p,'C'][2]==want[0])
                    return {p:answers[p,'C'] for p in ready}
        raise TimeoutError('discovery')

    def use(path,binding,x):
        query,offer,_=binding
        msg=issue(root,'key.pem','A','use',[query,offer,x])
        sock.sendto(canonical(msg),peers[path])
        end=time.monotonic()+4
        while time.monotonic()<end:
            sock.settimeout(max(.01,end-time.monotonic()))
            raw,src=sock.recvfrom(8192)
            if src!=peers[path]:
                continue
            reply=json.loads(raw)
            if reply[0][2]!='result':
                continue
            ref,result=check(root,reply,offer[0][1],'result')
            require(ref==digest(msg) and result==(13*x+17)%256)
            return result
        raise TimeoutError('use')

    cache=ask(['B','D'],WANT,2)
    print('initial',use('B',cache['B'],7),use('D',cache['D'],7))
    print('BOTH PATHS',cache['D'][2])
    time.sleep(2)
    live={}
    for path in cache:
        try:
            live[path]=use(path,cache[path],8)
        except OSError:
            continue
    require(list(live.values())==[121])
    print('cached alternate',live)
    cache.clear()
    fresh=ask(['B','D'],WANT[1:],1)
    require(fresh.keys()==live.keys())
    path=next(iter(fresh))
    print('FRESH BINDING',path,fresh[path][2],use(path,fresh[path],9))


def run():
    role=Path('/proc/cmdline').read_text().split('role=')[1][0]
    root=json.loads(Path('/trust.json').read_text())
    peers={}
    links=[]
    for i,edge in enumerate(LINKS):
        if role not in edge:
            continue
        j=edge.index(role)
        ip='192.0.2.'+str(4*i+1+j)
        dev='eth'+str(len(peers))
        peers[edge[1-j]]=('192.0.2.'+str(4*i+2-j),PORT)
        if j==0:
            links.append(('192.0.2.'+str(4*i+3),PORT))
        subprocess.run(['ip','addr','add',ip+'/30','brd','+','dev',dev],check=True)
        subprocess.run(['ip','link','set',dev,'up'],check=True)
    sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
    sock.bind(('',PORT))
    if role=='A':
        buyer(sock,root,peers,'partial=1' in Path('/proc/cmdline').read_text())
        time.sleep(120)
        return
    print('ready',role)
    known={}
    for _ in range(120):
        raw,src=sock.recvfrom(8192)
        try:
            msg=json.loads(raw)
            via=next((k for k,v in peers.items() if v==src),None)
            require(via is not None)
            if role in 'CE':
                sock.sendto(canonical(serve(root,role,via,msg)),src)
            elif via=='A':
                if msg[0][2]=='query':
                    _,paths,_=check(root,msg,'A','query')
                    require(role in paths)
                    for dest in links:
                        sock.sendto(raw,dest)
                else:
                    query,offer,_=check(root,msg,'A','use')
                    seller,choice=validate(root,query,offer,role)
                    require(choice and known[digest(offer)]==seller)
                    sock.sendto(raw,peers[seller])
            else:
                kind=msg[0][2]
                require(kind in ('offer','result'))
                check(root,msg,via,kind)
                if kind=='offer':
                    known[digest(msg)]=via
                sock.sendto(raw,peers['A'])
        except (TypeError,ValueError,KeyError,IndexError):
            continue


if __name__=='__main__':
    run()
