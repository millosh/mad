"""Loopback replica of the three-site trial."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from certified import new_key,public


def run(port):
    with tempfile.TemporaryDirectory() as temp:
        homes={k:Path(temp)/k for k in 'ABC'}
        keys={}
        for k,home in homes.items():
            home.mkdir()
            new_key(home/'old.pem')
            keys[k]=public(home/'old.pem')
        root=dict(epoch=0,run=secrets.token_hex(16),keys=keys)
        env=dict(os.environ,MAD_TRIAL_TOKEN=secrets.token_hex(24))
        jobs=[]
        for i,(k,home) in enumerate(homes.items()):
            (home/'root.json').write_text(json.dumps(root))
            jobs.append(subprocess.Popen([sys.executable,str(Path(__file__).with_name('live12.py').resolve()),
                'start',k,'127.0.0.'+str(i+1),'127.0.0.'+str((i+1)%3+1),port],cwd=home,env=env))
        if any([p.wait() for p in jobs]):
            raise RuntimeError('site failed')


if __name__=='__main__':
    run(sys.argv[1])
