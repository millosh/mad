"""Unprivileged QEMU host-loss trial. Create the lab initramfs with vm_build.sh."""
import os
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time


from domain_node import LINKS


def set_link(path,up):
    with socket.socket(socket.AF_UNIX) as qmp:
        qmp.settimeout(5)
        qmp.connect(str(path))
        stream=qmp.makefile('rb')
        assert 'QMP' in json.loads(stream.readline())
        for cmd in (dict(execute='qmp_capabilities'),
                    dict(execute='set_link',arguments=dict(name='edge0',up=up))):
            qmp.sendall(json.dumps(cmd).encode()+b'\n')
            while True:
                reply=json.loads(stream.readline())
                if 'error' in reply:
                    raise RuntimeError(reply)
                if 'return' in reply:
                    break


def trial(folder, lost, split=False, market=False, dual=False, partial=False):
    monitor=Path(folder)/'control'
    wires={k:[] for k in 'ABCDE'}
    for a,b in (('AB','AD','BC','DC','BE','DE') if dual else LINKS):
        x,y=socket.socketpair()
        wires[a].append(x)
        wires[b].append(y)
    guests = {}
    logs = {key: Path(folder)/key for key in wires}

    def wait(role, marker):
        end = time.monotonic()+85
        while not logs[role].exists() or marker not in logs[role].read_text(errors='replace'):
            if guests[role].poll() is not None or time.monotonic()>end:
                raise TimeoutError(marker)
            time.sleep(.2)

    try:
        for key, links in reversed(list(wires.items())):
            disk = Path(folder)/(key+'.img')
            subprocess.run(['/usr/sbin/mkfs.ext4','-q','-F',str(disk),'48M'],check=True)
            args = ['qemu-system-x86_64','-display','none','-accel','tcg','-cpu','max',
                    '-m','320','-monitor','none','-serial','file:'+str(logs[key]),
                    '-kernel','/boot/vmlinuz-'+os.uname().release,'-initrd',('route'+key+'.gz' if market or dual else 'domain.cpio.gz'),
                    '-drive',f'file={disk},format=raw,if=virtio',
                    '-append','console=ttyS0 quiet random.trust_cpu=on role='+key+(' partial=1' if partial else '')]
            if split and key=='E':
                args+=['-qmp',f'unix:{monitor},server=on,wait=off']
            for i, link in enumerate(links):
                args += ['-netdev',f'socket,id=l{i},fd={link.fileno()}','-device',
                         f'e1000,id=edge{i},netdev=l{i},mac=52:54:00:00:0{ord(key)-64}:0{i}']
            guests[key] = subprocess.Popen(args,pass_fds=tuple(s.fileno() for s in links))
            for link in links:
                link.close()
        if dual:
            wait('A','BOTH PATHS')
            if partial:
                guests['E'].kill()
                guests['E'].wait()
            guests[dual].kill()
            guests[dual].wait()
            wait('A','FRESH BINDING')
            return
        if market:
            wait('A','PAIR ACTIVE')
            for key in 'CD':
                guests[key].kill()
                guests[key].wait()
            wait('A','SURVIVOR VERIFIED')
            return
        wait('A','CHOSEN')
        for key in wires:
            wait(key,'READY')
        if split:
            set_link(monitor,False)
        for key in lost:
            guests[key].kill()
        if split:
            set_link(monitor,False)
        for key in lost:
            guests[key].wait()
            (Path(folder)/(key+'.img')).unlink()
        print('removed guests and disks',lost,flush=True)
        if split:
            wait('B','HELD without quorum')
            if 'RECOVERED' in logs['B'].read_text(errors='replace'):
                raise AssertionError('premature progress')
            print('restoring edge after hold',flush=True)
            set_link(monitor,True)
        wait('B','RECOVERED' if len(lost)==2 else 'HELD without quorum')
    finally:
        for p in guests.values():
            if p.poll() is None:
                p.kill()
            p.wait()
        for k, path in logs.items():
            if path.exists():
                print(k, path.read_text(errors='replace')[-1100:])


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('enable assertions')
    for lost in ('AD','ADE'):
        with tempfile.TemporaryDirectory() as temp:
            trial(temp,lost)
