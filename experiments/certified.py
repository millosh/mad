"""One certified terminal transition per pinned three-site lab. OpenSSL 3 Ed25519."""
import base64
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile

from epochs import majority


def require(condition):
    if not condition:
        raise ValueError("invalid enrollment or transition")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def encode(raw):
    return base64.b64encode(raw).decode()


def decode(value):
    raw = base64.b64decode(value, validate=True)
    require(encode(raw) == value)
    return raw


def openssl(*args):
    return subprocess.run(['openssl', *args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=5).stdout


def new_key(path):
    with Path(path).open('xb') as stream:
        Path(path).chmod(0o600)
        stream.write(openssl('genpkey','-algorithm','ED25519'))


def public(path):
    return encode(openssl('pkey','-in',path,'-pubout','-outform','DER'))


def sign(path, purpose, obj):
    with tempfile.TemporaryDirectory() as d:
        data = Path(d)/'body'
        data.write_bytes(canonical(['mad12',purpose,obj]))
        return encode(openssl('pkeyutl','-sign','-rawin','-inkey',path,'-in',data))


def verify(key, purpose, obj, signature):
    with tempfile.TemporaryDirectory() as d:
        data, pub, sig = [Path(d)/name for name in ('body','public','sig')]
        data.write_bytes(canonical(['mad12',purpose,obj]))
        der = decode(key)
        require(len(der)==44 and der.startswith(bytes.fromhex('302a300506032b6570032100')))
        pub.write_bytes(der)
        sig.write_bytes(decode(signature))
        require(sig.stat().st_size == 64)
        try:
            openssl('pkeyutl','-verify','-rawin','-pubin','-inkey',pub,
                    '-keyform','DER','-in',data,'-sigfile',sig)
        except subprocess.CalledProcessError as exc:
            raise ValueError('invalid signature') from exc


def invitation(root,site,old,new,expires):
    body = [digest(root),site,public(new),expires]
    return [body,sign(old,'invite',body)]


def check_card(root,card,now=None):
    body,sig = card
    rid,site,key,expiry = body
    require(rid==digest(root) and site in root['keys'] and type(expiry) is int)
    require(now is None or now < expiry)
    require(key not in root['keys'].values())
    verify(root['keys'][site],'invite',body,sig)
    return site,key


def challenge(root,card,nonce,proof,now):
    site,key = check_card(root,card,now)
    verify(key,'presence',[digest(card),nonce],proof)
    return site


def validate(root,plan,now=None):
    require(set(root['keys'])==set('ABC') and len(set(root['keys'].values()))==3)
    require(set(plan)=={'root','epoch','members','snapshot'} and plan['root']==digest(root))
    require(type(plan['epoch']) is int and plan['epoch']==root['epoch']+1)
    require(set(plan['members'])==set(root['keys']) and isinstance(plan['snapshot'],str))
    keys={}
    for site,card in plan['members'].items():
        who,key=check_card(root,card,now)
        require(site==who)
        keys[site]=key
    require(len(set(keys.values()))==len(keys))
    return keys


def verify_votes(keys, purpose, plan, votes):
    require(set(votes)<=set(keys) and majority({k:k for k in keys},votes))
    for site,sig in votes.items():
        verify(keys[site],purpose,[site,digest(plan)],sig)


def inspect(root,package):
    plan,votes=package
    keys=validate(root,plan)
    verify_votes(root['keys'],'seal',plan,votes)
    return keys


class Ledger:
    """A sign-once journal and a durable successor checkpoint."""
    def __init__(self,path,root,site):
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS ledger(kind TEXT PRIMARY KEY,body BLOB)')
        self.site,self.root=site,root
        self.once('anchor',[root,site])

    def once(self,kind,obj):
        data=canonical(obj)
        self.db.execute('INSERT OR IGNORE INTO ledger VALUES(?,?)',(kind,data))
        require(self.db.execute('SELECT body FROM ledger WHERE kind=?',(kind,)).fetchone()==(data,))

    def seal(self,plan,path,now):
        validate(self.root,plan,now)
        require(public(path)==self.root['keys'][self.site])
        self.once('terminal',plan)
        return sign(path,'seal',[self.site,digest(plan)])

    def stage(self,package,path):
        keys=inspect(self.root,package)
        require(keys[self.site]==public(path))
        plan=package[0]
        self.once('copy',plan)
        return sign(path,'installed',[self.site,digest(plan)])

    def activate(self,package,receipts):
        keys=inspect(self.root,package)
        plan=package[0]
        verify_votes(keys,'installed',plan,receipts)
        require(self.db.execute("SELECT body FROM ledger WHERE kind='copy'").fetchone()==(canonical(plan),))
        self.once('active',digest(plan))
        return plan['snapshot']

    def close(self):
        self.db.close()
