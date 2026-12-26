"""Prepare separate disposable directories. Pass three private lab IPs and port."""
from pathlib import Path
from ipaddress import IPv4Address
import sys
import shutil
import secrets
from certified import new_key, public, canonical, require

if __name__=='__main__':
    _,a,b,c,p=sys.argv
    addrs=dict(zip('ABC',[a,b,c]))
    require(len(set(addrs.values()))==3 and 1024<int(p)<65536)
    require(all(IPv4Address(ip).is_private for ip in addrs.values()))
    root=dict(addresses=addrs,port=int(p),trial=secrets.token_hex(16),keys={})
    for name in addrs:
        folder=Path(name)
        folder.mkdir(mode=0o700)
        key=folder/'key.pem'
        new_key(key)
        root['keys'][name]=public(key)
    for name in addrs:
        (Path(name)/'trust.json').write_bytes(canonical(root))
        for module in 'site18 site17 site16 site15 certified epochs vm_node quorum budget fair durable'.split():
            shutil.copy(module+'.py',name)
