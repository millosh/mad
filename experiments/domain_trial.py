"""Unprivileged QEMU host-loss trial. Create the lab initramfs with vm_build.sh."""
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time


from domain_node import LINKS


def trial(folder, lost):
    wires={k:[] for k in 'ABCDE'}
    for a,b in LINKS:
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
                    '-kernel','/boot/vmlinuz-'+os.uname().release,'-initrd','domain.cpio.gz',
                    '-drive',f'file={disk},format=raw,if=virtio',
                    '-append','console=ttyS0 quiet random.trust_cpu=on role='+key]
            for i, link in enumerate(links):
                args += ['-netdev',f'socket,id=l{i},fd={link.fileno()}','-device',
                         f'e1000,netdev=l{i},mac=52:54:00:00:0{ord(key)-64}:0{i}']
            guests[key] = subprocess.Popen(args,pass_fds=tuple(s.fileno() for s in links))
            for link in links:
                link.close()
        wait('A','CHOSEN')
        for key in wires:
            wait(key,'READY')
        for key in lost:
            guests[key].kill()
        for key in lost:
            guests[key].wait()
            (Path(folder)/(key+'.img')).unlink()
        print('removed guests and disks',lost,flush=True)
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
